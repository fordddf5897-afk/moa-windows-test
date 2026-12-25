"""자동 분류 한 벌 (1.22.0): 방주 창 [자동 분류] · 매일 자동 분류(core/autorun) · 모아 안의 [자동 분류](engine/menu/rules)가 같이 쓴다.

- make_plan : 기준대로 옮길 것 고르기 (읽기만). core/rules.plan 에 '통째로 건너뛸 폴더'와 '옮기면 안 되는 곳'을 더한 것
- check     : 옮기기 직전에 한 번 더 보기 (미리 본 뒤에 시간이 지났을 수 있다)
- about     : 미리 본 결과를 한 줄로
- state·save·reset : 기준 파일 읽고 쓰기 (rev = 어느 때의 것인지)
- auto_state : 하루 한 번 자동 분류가 등록돼 있는지, 마지막에 어땠는지
"""

from __future__ import annotations

import hashlib
import os
import shutil
import threading
from datetime import datetime
from typing import Callable, Iterable

from bangju.core import appdirs, rules, winfs
from bangju.core.journal import MoveItem

TITLE = "자동 분류"
FILE_LOCK = threading.RLock()  # 기준 파일을 읽고 고쳐 쓰는 동안


# ---------- 통째로 건너뛸 폴더 ----------
class Fence:
    """안의 파일을 하나씩 옮기면 윈도우나 프로그램·게임이 깨지는 폴더. here: 바로 이 폴더인지 · over: 이 폴더나 그 위가 그런지.

    1.21.0까지는 모양(엔진·exe·package.json)으로만 알아봐서, 하위 폴더까지 보게 하면 AppData나 깔린 프로그램의 자료 폴더 속
    그림·문서가 옮겨질 수 있었다."""

    def __init__(self, places: Iterable[tuple[str, str]]):
        self.at: dict[str, str] = {}
        for p, why in places:
            if p:
                self.at.setdefault(winfs.norm(p), why)

    def here(self, path: str) -> str:
        k = winfs.norm(path)
        return self.at.get(k, "") or ("Steam 폴더" if os.path.basename(k) == "steamapps" else "")

    def over(self, path: str) -> str:
        k = winfs.norm(path)
        while True:
            why = self.here(k)
            up = os.path.dirname(k)
            if why or up == k:
                return why
            k = up


def fence(s) -> Fence:
    from bangju.core import gamecache, programs, regtool, usagehold

    try:
        installed = programs.read_programs(regtool.default_reader())
    except Exception:  # noqa: BLE001 - 설치 목록을 못 읽어도 폴더 자리로는 안다
        installed = []
    games = gamecache.folders()
    j = usagehold.Judge(None, quarantine_name=s.quarantine_name, installed=installed, games=games)
    e = programs.Env.current()
    app = [p for p in (e.appdata, e.local_appdata, e.local_low) if p]
    ups = {winfs.norm(os.path.dirname(p)) for p in app}
    places = [(e.windir, "윈도우 폴더")]
    places += [(p, "설치한 프로그램 폴더") for p in e.program_files]
    places += [(p, "프로그램이 쓰는 자료 폴더") for p in (e.program_data, *app)]
    if len(ups) == 1 and os.path.basename(next(iter(ups))) == "appdata":
        places.append((os.path.dirname(app[0]), "프로그램이 쓰는 자료 폴더"))
    places += [(p, "방주 폴더") for p in appdirs.self_folders()]
    places += [(g, "게임 폴더") for g in games]
    places += [(d, f"설치한 프로그램 폴더({name})") for d, name in j.installed]
    return Fence(places)


# ---------- 옮기면 안 되는 곳 ----------
class Dests:
    """옮길 폴더가 윈도우·보관함·방주 폴더 안이면 막는다 (폴더마다 한 번만 본다)."""

    def __init__(self, s):
        from bangju.core import renamer

        self.guard = renamer.Guard(s.quarantine_name)
        self.seen: dict[str, str] = {}

    def block(self, folder: str) -> str:
        k = winfs.norm(folder)
        if k not in self.seen:
            bad = self.guard._folder(folder)[0]  # 그 폴더 안에 넣는 것이라 폴더 자체가 문서·다운로드인 것은 괜찮다
            self.seen[k] = "옮길 폴더가 윈도우나 방주가 쓰는 폴더·보관함 안이에요" if bad else ""
        return self.seen[k]


def rule_problem(r: rules.Rule, s) -> str:
    """기준 하나가 쓸 수 있는 것인지 ("" = 괜찮음)."""
    why = r.problem()
    if why:
        return why
    if r.action == "move" and Dests(s).block(rules._template_root(r.move_to.strip())):
        return "옮길 폴더가 윈도우나 방주가 쓰는 폴더·보관함 안이에요. 다른 폴더를 골라 주세요."
    return ""


# ---------- 계획 ----------
def _clashes(planned: list[rules.Planned]) -> None:
    """옮길 곳에 같은 이름이 있거나 서로 같은 이름이면 표시 (뒤에 번호가 붙는다)."""
    there: dict[str, set[str]] = {}
    for p in planned:
        if not p.dest:
            continue
        d = os.path.dirname(p.dest)
        k = winfs.norm(d)
        if k not in there:
            try:
                there[k] = {n.casefold() for n in os.listdir(winfs.long_path(d))}
            except OSError:
                there[k] = set()
        n = os.path.basename(p.dest).casefold()
        p.clash = n in there[k]
        there[k].add(n)


def make_plan(s, rs: rules.RuleSet, cancel: Callable[[], bool] = lambda: False,
              progress: Callable[[int, int], None] | None = None) -> tuple[list[rules.Planned], rules.PlanStats]:
    planned, st = rules.plan(rs, s.protected_folders, s.quarantine_name, excluded_folders=s.excluded_folders,
                             excluded_names=s.excluded_names, fence=fence(s), cancel=cancel, progress=progress)
    dests, bad = Dests(s), {}
    out = []
    for p in planned:
        why = dests.block(os.path.dirname(p.dest)) if p.dest else ""
        if why:
            bad.setdefault(p.rule_name, why)
        else:
            out.append(p)
    st.bad_dests = list(bad.items())
    _clashes(out)
    return out, st


def about(st: rules.PlanStats, n: int) -> str:
    """미리 본 결과 한 줄 (방주 창과 모아가 같은 글)."""
    parts = [f"파일 {st.files:,}개 중 {n:,}개를 옮길 수 있어요"]
    if st.unmatched:
        parts.append(f"기준에 맞지 않는 {st.unmatched:,}개는 그대로 둬요")
    if st.skipped_busy:
        parts.append(f"받는 중이거나 방금 바뀐 파일 {st.skipped_busy:,}개는 건너뛰어요")
    if st.skipped_cloud:
        parts.append(f"인터넷에만 있는 OneDrive 파일 {st.skipped_cloud:,}개는 그대로 둬요")
    if st.already_there:
        parts.append(f"이미 제자리에 있는 {st.already_there:,}개")
    if st.skipped_dirs:
        parts.append(f"프로그램·게임·개발 폴더 {len(st.skipped_dirs):,}개는 통째로 건너뛰어요")
    if st.by_taken or st.no_taken:
        parts.append(f"찍은 날짜로 나눈 사진 {st.by_taken:,}장"
                     + (f" (날짜 정보가 없어 수정한 날짜를 쓴 사진 {st.no_taken:,}장)" if st.no_taken else ""))
    if st.bad_dests:
        parts.append("쓰지 않은 기준: " + ", ".join(f"{name} ({why})" for name, why in st.bad_dests))
    if st.missing_sources:
        parts.append("찾을 수 없는 폴더: " + ", ".join(st.missing_sources))
    return " · ".join(parts)


# ---------- 옮기기 ----------
def items(planned: Iterable[rules.Planned]) -> list[MoveItem]:
    return [MoveItem(p.path, p.size, "", f"기준: {p.rule_name}", dest=p.dest) for p in planned]


def check(s, planned: list[rules.Planned]) -> tuple[list[rules.Planned], list[tuple[str, str]]]:
    """옮기기 직전에: (옮길 것, [(경로, 그대로 두는 이유)]). 미리 본 뒤에 바뀐 파일, 그 사이 게임·프로그램이 된 폴더는 뺀다."""
    f, dests = fence(s), Dests(s)
    seen: dict[str, str] = {}
    go, stay = [], []
    for p in planned:
        d = os.path.dirname(p.path)
        if d not in seen:
            why = f.over(d)
            seen[d] = f"{why} 안에 있어서 그대로 뒀어요" if why else ""
        why = seen[d]
        if not why and p.dest and dests.block(os.path.dirname(p.dest)):
            why = "옮길 폴더가 윈도우나 방주가 쓰는 폴더·보관함 안이에요"
        if not why:
            same = winfs.unchanged(p.path, p.size, p.mtime)
            why = "파일이 이미 없어요" if same is None else "" if same else "미리 본 뒤에 파일이 바뀌어서 건너뛰었어요"
        if why:
            stay.append((p.path, why))
        else:
            go.append(p)
    return go, stay


# ---------- 기준 파일 ----------
def rev() -> str:
    """지금 기준 파일이 어느 때의 것인지 (고친 뒤에는 달라진다)."""
    try:
        with open(rules.rules_path(), "rb") as f:
            return hashlib.sha1(f.read()).hexdigest()[:16]
    except OSError:
        return ""


def reset(defaults: rules.RuleSet) -> None:
    """처음 기본 기준으로. 지금 파일은 옆에 rules.yaml.bak 으로 남긴다."""
    path = rules.rules_path()
    with FILE_LOCK:
        if os.path.exists(path):
            shutil.copy2(path, path + ".bak")
        rules.save(defaults, path)


# ---------- 하루 한 번 ----------
def auto_state(s) -> dict:
    """{available, registered, time, max, last: {time, text, warn} | None}."""
    from bangju.core import autorun, schedule

    out = {"available": os.name == "nt", "registered": schedule.is_registered(),
           "time": s.rules_auto_time or "12:00", "max": s.rules_auto_max, "last": None}
    last = autorun.last_result()
    if last:
        when = datetime.fromtimestamp(last.get("time", 0))
        if last.get("held"):
            text, warn = f"멈춤 — {last['error']}", True
        elif last.get("error"):
            text, warn = f"오류 — {last['error']}", True
        else:
            text, warn = f"{last.get('ok', 0):,}개 옮김, 실패 {last.get('failed', 0):,}개", False
        out["last"] = {"time": when.isoformat(timespec="seconds"), "text": text, "warn": warn}
    return out
