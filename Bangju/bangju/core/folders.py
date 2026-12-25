"""하위 폴더 풀기: 고른 하위 폴더 안의 내용을 한 칸 위(그 폴더가 들어 있는 폴더)로 한꺼번에 꺼낸다.

예) 다운로드\\영화A\\영화A.mkv, 다운로드\\영화B\\영화B.mkv  →  다운로드\\영화A.mkv, 다운로드\\영화B.mkv

- 두 가지 방식
  - one(한 단계만): 하위 폴더 바로 안의 파일·폴더를 그대로 한 칸 위로 옮긴다. 안쪽 폴더 구조는 그대로 남는다.
  - flat(파일만 모두): 하위 폴더 안 깊은 곳의 파일까지 전부 한 칸 위로 꺼낸다. 폴더 구조는 없어진다.
- 이름이 겹치면 덮어쓰지 않고 '이름 (1)'로 바꾼다.
- 꺼내고 나서 빈 하위 폴더는 지우지 않고 _정리대기로 옮긴다. desktop.ini·Thumbs.db만 남은 폴더도 빈 폴더로 본다
  (이 둘은 폴더 모양 설정·썸네일 캐시라 바깥으로 꺼내지 않는다).
- 하위 폴더 안에 그 폴더와 같은 이름의 폴더·파일이 있으면(압축을 풀 때 흔한 '이중 폴더'),
  잠깐 다른 이름으로 꺼냈다가 빈 하위 폴더를 치운 뒤 원래 이름으로 되돌린다.
- 모든 이동은 한 작업으로 기록되어 [기록] 탭에서 한 번에 되돌릴 수 있다.
- 1.21.0: 방주 창 [폴더 다듬기]와 모아 안의 [하위 폴더 풀기](engine/menu/unwrap.py)가 같은 함수를 쓴다.
  풀어도 되는 폴더인지는 judge_all 이 정한다 (못 푸는 곳은 usagehold 와 같은 판단: 윈도우·기본 폴더·켜져 있는 프로그램 등).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Callable

from bangju.core import appdirs, games, usagehold, winfs
from bangju.core.journal import Journal, MoveItem, OpResult
from bangju.core.scanner import Cancelled

MODES = ("one", "flat")
MODE_TEXT = {
    "one": ("한 단계만 풀기", "바로 안의 파일·폴더를 그대로 꺼내요"),
    "flat": ("파일만 모두 꺼내기", "안쪽 깊은 곳의 파일까지 꺼내고, 폴더 구조는 없애요"),
}


@dataclass
class Child:
    """하위 폴더에서 꺼낼 것 하나."""

    src: str
    rel: str  # 하위 폴더 안에서의 경로 (표시용)
    name: str  # 꺼낼 때 쓰는 원래 이름
    size: int
    is_dir: bool


@dataclass
class SubFolder:
    path: str
    name: str
    files: int = 0  # 안에 든 파일 (모든 깊이, desktop.ini 등 제외)
    dirs: int = 0
    size: int = 0
    mtime: float = 0.0
    top: list[Child] = field(default_factory=list)  # 바로 안의 것 (한 단계만)
    deep: list[Child] = field(default_factory=list)  # 깊은 곳의 파일까지 (파일만 모두)
    links: list[str] = field(default_factory=list)  # 따라가지 않는 바로가기 폴더 (꺼내지 않음)
    engine: str = ""  # 게임 폴더면 엔진 이름
    has_exe: bool = False  # 실행 파일이 들어 있음 (프로그램 폴더일 수 있음)
    # 1.21.0: 방식마다 (등급, 이유들). 등급은 usagehold 와 같다: ok · caution(주의) · danger(위험, 하나씩 골라야) · block(못 풂)
    verdicts: dict[str, tuple[str, list[str]]] = field(default_factory=dict)

    def level(self, mode: str) -> str:
        return self.verdicts.get(mode, ("ok", []))[0]

    def children(self, mode: str) -> list[Child]:
        return self.deep if mode == "flat" else self.top

    def warning(self, mode: str) -> str:
        if mode in self.verdicts:
            return " ".join(self.verdicts[mode][1])
        if self.engine:
            return f"게임 폴더({self.engine})예요. 풀면 게임이 켜지지 않을 수 있어요"
        if self.links:
            return "바로가기 폴더(정션)가 들어 있어요. 그건 꺼내지 않아서 이 폴더는 남아요"
        if mode == "flat" and self.has_exe:
            return "실행 파일이 있어요. 폴더 구조가 없어지면 프로그램이 안 켜질 수 있어요"
        return ""

    def default_on(self, mode: str) -> bool:
        return not self.engine and not (mode == "flat" and self.has_exe)


# ---------- 풀어도 되는 폴더인지 (1.21.0) ----------
def app_data_dirs() -> list[str]:
    from bangju.core import programs

    e = programs.Env.current()
    return [p for p in (e.appdata, e.local_appdata, e.local_low, e.program_data) if p]


def verdict(sf: SubFolder, mode: str, judge: usagehold.Judge, app_data: list[str]) -> tuple[str, list[str]]:
    """이 하위 폴더를 이 방식으로 풀어도 되는지. 풀면 안의 것은 한 칸 위로, 빈 폴더는 보관함으로 간다
    → 옮기면 안 되는 폴더는 풀지도 않는다."""
    why = judge.block(sf.path)
    if why:
        return "block", [why]
    out: list[tuple[str, str]] = []
    flat = mode == "flat"
    if sf.engine:
        out.append(("danger", f"게임 폴더({sf.engine})예요. 풀면 게임이 켜지지 않을 수 있어요."))
    mine = winfs.norm(sf.path)
    above = next((g for g in judge.games if winfs.norm(g) != mine and winfs.is_under(sf.path, g)), None)
    if above:
        out.append(("danger", f"게임 '{os.path.basename(above)}' 폴더 안에 있어요. 풀면 게임이 켜지지 않을 수 있어요."))
    elif not sf.engine:
        n = sum(1 for g in judge.games if winfs.norm(g) != mine and winfs.is_under(g, sf.path))
        if any(winfs.norm(g) == mine for g in judge.games):
            out.append(("danger", "게임 폴더예요. 풀면 게임이 켜지지 않을 수 있어요."))
        if n:
            out.append(("danger", f"안에 게임 폴더가 {n:,}개 있어요. 폴더 구조가 없어지면 게임이 켜지지 않아요.") if flat else
                       ("caution", f"안에 게임 폴더가 {n:,}개 있어요. 위치가 바뀌니 바로 가기를 다시 만들고 [게임 찾기]도 다시 해야 해요."))
    hit = next((name for d, name in judge.installed if winfs.is_under(sf.path, d) or winfs.is_under(d, sf.path)), None)
    if hit:
        out.append(("danger", f"'{hit}'이(가) 깔려 있는 폴더예요. 풀면 그 프로그램이 켜지지 않을 수 있어요."))
    elif winfs.under_any(sf.path, app_data):
        out.append(("danger", "프로그램이 쓰는 자료 폴더(AppData 등) 안에 있어요. 풀면 그 프로그램이 설정이나 세이브를 못 찾을 수 있어요."))
    what = "" if sf.engine else appdirs.classify_dir(sf.path)
    if what == "개발·코드 폴더":
        out.append(("danger" if flat else "caution", "개발·코드 폴더예요. 풀면 그 프로젝트가 안 돌아갈 수 있어요."))
    elif what == "프로그램 폴더":
        out.append(("danger" if flat else "caution", "프로그램이 든 폴더예요. 쓰는 프로그램이면 켜지지 않을 수 있어요."))
    elif flat and sf.has_exe and not sf.engine:
        out.append(("caution", "실행 파일이 있어요. 폴더 구조가 없어지면 프로그램이 안 켜질 수 있어요."))
    if sf.links:
        out.append(("caution", "바로가기 폴더(정션)가 들어 있어요. 그건 꺼내지 않아서 이 폴더는 남아요."))
    level = max((lv for lv, _w in out), key=usagehold.RANK.__getitem__, default="ok")
    out.sort(key=lambda x: -usagehold.RANK[x[0]])
    return level, [w for _lv, w in out]


def judge_all(folders: list[SubFolder], judge: usagehold.Judge, modes=MODES) -> None:
    app_data = app_data_dirs()
    for sf in folders:
        for m in modes:
            sf.verdicts[m] = verdict(sf, m, judge, app_data)


@dataclass
class ListResult:
    parent: str
    folders: list[SubFolder]
    skipped: list[tuple[str, str]]  # (경로, 이유): 목록에 넣지 않은 하위 폴더
    errors: list[str]
    mode: str = "flat"  # 'one'으로 읽었으면 deep(깊은 곳 파일 목록)은 비어 있다


class UnwrapError(Exception):
    pass


def check_parent(parent: str, excluded_folders: list[str], protected: list[str], quarantine_name: str = "") -> None:
    if not os.path.isdir(parent):
        raise UnwrapError(f"폴더를 찾을 수 없어요: {parent}")
    if quarantine_name and quarantine_name.casefold() in parent.casefold().replace("\\", "/").split("/"):
        raise UnwrapError("보관함 안에서는 폴더를 풀지 않아요. 옮기면 [기록]에서 되돌릴 수 없게 돼요.")
    if winfs.under_any(parent, excluded_folders):
        raise UnwrapError("윈도우·Program Files 같은 검사 안 할 폴더 안에서는 폴더를 풀지 않아요.")
    if winfs.under_any(parent, protected):
        raise UnwrapError("손대지 않을 폴더(설정) 안에서는 폴더를 풀지 않아요.")
    if appdirs.is_self(parent):
        raise UnwrapError("방주 자신의 폴더 안에서는 폴더를 풀지 않아요.")


def list_subfolders(
    parent: str,
    excluded_folders: list[str] | None = None,
    excluded_names: list[str] | None = None,
    protected: list[str] | None = None,
    quarantine_name: str = "_정리대기",
    cancel: Callable[[], bool] = lambda: False,
    progress: Callable[[str], None] | None = None,
    mode: str = "flat",
) -> ListResult:
    """parent 바로 아래 하위 폴더들과 그 안에서 꺼낼 것을 모은다. 아무것도 옮기지 않는다.

    mode='one'이면 깊은 곳 파일 목록(deep)은 모으지 않는다 (파일이 아주 많은 폴더에서 메모리를 아끼려고).
    """
    excluded_folders = excluded_folders or []
    protected = protected or []
    check_parent(parent, excluded_folders, protected, quarantine_name)
    skip_names = {n.casefold() for n in (excluded_names or [])} | {quarantine_name.casefold()}
    out: list[SubFolder] = []
    skipped: list[tuple[str, str]] = []
    errors: list[str] = []
    try:
        with os.scandir(winfs.long_path(parent)) as it:
            entries = sorted(it, key=lambda e: e.name.casefold())
    except OSError as e:
        raise UnwrapError(f"폴더를 열 수 없어요 ({e.strerror or e})") from e
    for e in entries:
        if cancel():
            raise Cancelled()
        path = os.path.join(parent, e.name)
        try:
            if not e.is_dir(follow_symlinks=False):
                continue
            if winfs.is_link_or_junction(e):
                skipped.append((path, "바로가기 폴더(정션·링크)"))
                continue
            st = e.stat(follow_symlinks=False)
        except OSError as err:
            errors.append(f"읽을 수 없음: {path} ({err.strerror or err})")
            continue
        if e.name.casefold() in skip_names:
            skipped.append((path, "건너뛰는 폴더 이름"))
            continue
        if winfs.is_system(st) or (winfs.attrs(st) & winfs.FILE_ATTRIBUTE_HIDDEN):
            skipped.append((path, "숨김·시스템 폴더"))
            continue
        if winfs.under_any(path, protected) or winfs.under_any(path, excluded_folders):
            skipped.append((path, "손대지 않을 폴더·검사 안 할 폴더"))
            continue
        if appdirs.is_self(path):
            skipped.append((path, "방주 폴더"))
            continue
        if progress:
            progress(e.name)
        out.append(_read_subfolder(path, st.st_mtime, cancel, errors, want_deep=mode == "flat"))
    return ListResult(parent, out, skipped, errors, mode)


def _read_subfolder(path: str, mtime: float, cancel, errors: list[str], want_deep: bool = True) -> SubFolder:
    sf = SubFolder(path=path, name=os.path.basename(path), mtime=mtime)
    top_dirs: dict[str, Child] = {}  # 바로 안 폴더 (크기를 더해 간다)
    stack = [path]
    while stack:
        if cancel():
            raise Cancelled()
        d = stack.pop()
        first = d == path
        try:
            with os.scandir(winfs.long_path(d)) as it:
                entries = sorted(it, key=lambda e: e.name.casefold())
        except OSError as err:
            errors.append(f"폴더를 열 수 없음: {d} ({err.strerror or err})")
            continue
        if first:
            files_lower, dirs_lower = set(), set()
            for e in entries:
                try:
                    (dirs_lower if e.is_dir(follow_symlinks=False) else files_lower).add(e.name.lower())
                except OSError:
                    pass
            sf.engine = games.detect_engine(d, files_lower, dirs_lower) or ""
        owner = None if first else top_dirs.get(os.path.relpath(d, path).split(os.sep)[0])
        for e in entries:
            p = os.path.join(d, e.name)
            rel = os.path.relpath(p, path)
            try:
                if winfs.is_link_or_junction(e):
                    sf.links.append(p)
                    continue
                if e.is_dir(follow_symlinks=False):
                    sf.dirs += 1
                    stack.append(p)
                    if first:
                        c = Child(p, rel, e.name, 0, True)
                        sf.top.append(c)
                        top_dirs[e.name] = c
                    continue
                st = e.stat(follow_symlinks=False)
            except OSError as err:
                errors.append(f"읽을 수 없음: {p} ({err.strerror or err})")
                continue
            if e.name.lower() in winfs.JUNK_NAMES:
                continue  # 폴더 모양 설정·썸네일 캐시: 꺼내지 않는다 (빈 폴더와 같이 _정리대기로)
            sf.files += 1
            sf.size += st.st_size
            if e.name.lower().endswith((".exe", ".bat", ".cmd")):
                sf.has_exe = True
            if want_deep:
                sf.deep.append(Child(p, rel, e.name, st.st_size, False))
            if first:
                sf.top.append(Child(p, rel, e.name, st.st_size, False))
            elif owner is not None:
                owner.size += st.st_size
    return sf


# ---------- 이름 정하기 ----------
def _unique_name(name: str, taken: set[str]) -> str:
    """winfs.unique_path와 같은 규칙: '이름 (1).확장자'"""
    if name.casefold() not in taken:
        return name
    base, ext = os.path.splitext(name)
    i = 1
    while True:
        cand = f"{base} ({i}){ext}"
        if cand.casefold() not in taken:
            return cand
        i += 1


@dataclass
class Placement:
    final: str  # 다 끝난 뒤의 이름
    temp: str = ""  # 하위 폴더와 이름이 같아 잠깐 쓰는 이름 (빈 하위 폴더를 치운 뒤 final로 바꾼다)


def _ordered(sf: SubFolder, mode: str) -> list[Child]:
    """하위 폴더와 같은 이름인 것은 맨 뒤로 (실제로 옮기는 순서와 이름 계산 순서를 맞춘다)."""
    kids = sf.children(mode)
    key = sf.name.casefold()
    return [c for c in kids if c.name.casefold() != key] + [c for c in kids if c.name.casefold() == key]


def plan_names(parent: str, folders: list[SubFolder], mode: str) -> dict[str, Placement]:
    """고른 하위 폴더들을 차례로 풀 때 각 항목이 갖게 될 이름. {원래 경로: Placement}

    실제로 옮길 때와 같은 순서·규칙으로 계산한다 (하위 폴더 하나를 다 꺼내고 치운 뒤 다음 폴더).
    """
    try:
        taken = {n.casefold() for n in os.listdir(winfs.long_path(parent))}
    except OSError:
        taken = set()
    out: dict[str, Placement] = {}
    for sf in folders:
        key = sf.name.casefold()
        first_same = True
        for c in _ordered(sf, mode):
            if c.name.casefold() == key and first_same:
                # 하위 폴더 자신과 같은 이름: 잠깐 다른 이름으로 꺼내고, 하위 폴더를 치운 뒤 원래 이름으로 바꾼다.
                # 하위 폴더가 쓰던 이름 자리를 그대로 이어받으므로 taken은 그대로다.
                first_same = False
                temp = _unique_name(c.name, taken)
                out[c.src] = Placement(sf.name, temp)
                taken.add(temp.casefold())
                continue
            new = _unique_name(c.name, taken)
            taken.add(new.casefold())
            out[c.src] = Placement(new)
        for pl in out.values():
            if pl.temp:
                taken.discard(pl.temp.casefold())  # 잠깐 쓴 이름은 원래 이름으로 바뀌며 빈다
        if first_same:
            taken.discard(key)  # 빈 하위 폴더를 치우면 그 이름 자리가 빈다
    return out


def renamed(folders: list[SubFolder], mode: str, names: dict[str, Placement]) -> int:
    """이름이 겹쳐서 바뀔 것의 수 (하위 폴더와 이름이 같은 것은 나중에 원래 이름으로 돌아오니 빼고)."""
    return sum(1 for sf in folders for c in sf.children(mode) if (pl := names.get(c.src)) and not pl.temp and pl.final != c.name)


# ---------- 풀기 ----------
@dataclass
class UnwrapOutcome:
    batch_id: str
    res: OpResult
    folders_done: int = 0  # 다 꺼내서 _정리대기로 옮긴 하위 폴더
    folders_left: list[tuple[str, str]] = field(default_factory=list)  # (하위 폴더, 남은 이유)
    renamed: int = 0  # 이름이 겹쳐 바뀐 것
    stopped: bool = False  # 중간에 [중지]


def run_unwrap(
    journal: Journal,
    parent: str,
    folders: list[SubFolder],
    mode: str,
    progress: Callable[[int, int], None] | None = None,
    cancel: Callable[[], bool] = lambda: False,
) -> UnwrapOutcome:
    if mode not in MODES:
        raise ValueError(mode)
    title = f"하위 폴더 풀기: {os.path.basename(parent.rstrip(os.sep)) or parent}"
    batch_id, label = journal.begin_batch("unwrap", title, [sf.path for sf in folders])
    res = OpResult()
    out = UnwrapOutcome(batch_id, res)
    total = sum(len(sf.children(mode)) + 1 for sf in folders)
    done = 0
    for sf in folders:
        if cancel():
            out.stopped = True
            break
        names = plan_names(parent, [sf], mode)  # 바로 앞 폴더를 푼 결과까지 보고 다시 정한다
        pending_final: list[tuple[str, str]] = []  # (잠깐 쓴 경로, 원래 이름)
        failed_here = 0
        stopped = False
        for c in _ordered(sf, mode):
            if cancel():
                stopped = True
                break
            pl = names.get(c.src) or Placement(c.name)
            target = pl.temp or pl.final
            reason = f"하위 폴더 풀기: {sf.name}{os.sep}{c.rel}"
            err, dst = journal.move_one(batch_id, label, MoveItem(c.src, c.size, "", reason,
                                                                   dest=os.path.join(parent, target)))
            done += 1
            if progress:
                progress(done, total)
            if err:
                res.failed.append((c.src, err))
                failed_here += 1
                continue
            res.ok += 1
            res.bytes += c.size
            if dst and os.path.basename(dst) != c.name and not pl.temp:
                out.renamed += 1
            if pl.temp and dst:
                pending_final.append((dst, pl.final))
        if stopped:
            out.stopped = True
            break  # 다 꺼낸 폴더는 중지를 눌렀어도 마무리한다 (빈 폴더 치우기·원래 이름으로, 1.21.0)
        # 다 꺼냈으면 빈 하위 폴더를 _정리대기로 (안에 남은 게 있으면 그대로 둔다)
        err, _dst = journal.move_one(batch_id, label, MoveItem(
            sf.path, 0, "", "하위 폴더 풀기: 비워진 폴더", only_if_empty=True))
        done += 1
        if progress:
            progress(done, total)
        if err:
            if failed_here:
                err = f"꺼내지 못한 것이 {failed_here}개 있어서 폴더는 그대로 뒀어요"
            out.folders_left.append((sf.path, err))
        else:
            out.folders_done += 1
        # 이중 폴더: 잠깐 다른 이름으로 꺼낸 것을 원래 이름으로
        for tmp_path, final in pending_final:
            final_path = os.path.join(parent, final)
            err, _dst = journal.move_one(batch_id, label, MoveItem(
                tmp_path, _size_of(tmp_path), "", "하위 폴더 풀기: 원래 이름으로", dest=final_path, exact=True))
            if err:
                out.renamed += 1  # 하위 폴더가 남아 있어 '이름 (1)'로 남음
    journal.finish_batch(batch_id)
    return out


def _size_of(path: str) -> int:
    try:
        return 0 if os.path.isdir(winfs.long_path(path)) else os.path.getsize(winfs.long_path(path))
    except OSError:
        return 0
