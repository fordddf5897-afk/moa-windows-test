"""1.9.0 (로드맵 A 4단계): [프로그램 지우기] 메뉴 — 모아의 '컴퓨터에서 지우기'. 1.17.0: 모아 안의 [프로그램 지우기] 화면.

- programs.list  : 설치된 프로그램 모두 (읽기만). programs.info: 하나 자세히
- programs.dirs  : 설치 목록에 폴더가 없는 MSI 프로그램의 폴더를 윈도우 설치 관리자에 물어 채우기 (읽기만, 몇 초~몇십 초)
- programs.find  : 타일의 실행 파일·이름이 설치 목록의 어느 프로그램인지 (읽기만)
- programs.remove: 방주가 직접 띄우는 확인 창에서 사람이 [제거]를 눌러야만 그 프로그램의 제거 프로그램을 연다
  (사용자 결정 12-23, 영구 삭제와 같은 규칙: confirmed 를 붙여도 창은 꼭 뜬다. who: person — AI 비서의 도구 목록에서는 뺀다).
  끝나면 남은 찌꺼기를 찾아 목록을 돌려준다. 드라이버·백신·공용 구성 요소는 여기서 지우지 않고 방주 창으로 보낸다.
  keys 로 여러 개를 주면 확인 창은 한 번, 제거는 차례로 (1.17.0).
- programs.skip  : 제거 창이 끝났는데 계속 기다릴 때 '그만 기다리기' (제거 프로그램을 끄지는 않는다). all 이면 나머지도 하지 않는다
- programs.forget: 프로그램은 이미 없고 설치 목록에 이름만 남은 것의 이름 지우기 (.reg 백업)
- programs.orphans: 남은 폴더 찾기 · programs.traces: 남은 레지스트리 찾기 (둘 다 읽기만)
- programs.clean : 방금 찾은 것(찌꺼기·남은 폴더·남은 레지스트리) 중 고른 것을 보관함·.reg 백업으로 ([기록]에서 되돌림).
  번호로만 고른다 — 주문으로 아무 경로나 레지스트리 키를 지울 수 없게.
"""

from __future__ import annotations

import itertools
import os
import threading
import time
from typing import Callable

from bangju.engine import MenuError, eul
from bangju.engine.menu import menu

KEEP_FOUND = 8  # 찾아 둔 찌꺼기 목록은 최근 이만큼만
MAX_FAILED = 200
MAX_KEYS = 50  # 한 번에 제거할 수 있는 프로그램 수
STALE_SECONDS = 3600  # 남은 폴더·남은 레지스트리는 이보다 오래된 결과로 지우지 않는다 (그 사이 다시 깔았을 수 있다)


class _Kept(list):
    """찾아 둔 것. kind: leftovers(제거 뒤 찌꺼기) · orphans(남은 폴더) · traces(남은 레지스트리). 치운 자리는 None."""

    def __init__(self, items, kind: str = "leftovers", danger: set[int] | None = None):
        super().__init__(items)
        self.kind, self.at, self.danger = kind, time.monotonic(), danger or set()


_found: dict[str, _Kept] = {}  # 표 → 찾아 둔 것
_tokens = itertools.count(1)
_skips: dict[str, "_Skip"] = {}  # 도는 제거 일 → 그만 기다리기
_lock = threading.Lock()


class _Skip:
    """run_uninstaller 에 넘기는 '그만 기다리기' 표시. 방주를 끄는 중이어도(일 중지) 기다리지 않는다."""

    def __init__(self, job):
        self._job = job
        self._ev = threading.Event()
        self.all = False  # 나머지 프로그램도 하지 않기

    def set(self):
        self._ev.set()

    def next(self):
        self._ev.clear()

    def is_set(self) -> bool:
        return self._ev.is_set() or self._job.cancelled()


def _reader():
    from bangju.core import regtool

    return regtool.default_reader()


def _settings():
    from bangju.settings import Settings

    return Settings.load()


def _journal():
    from bangju.core.journal import Journal
    from bangju.paths import app_data_dir

    return Journal(str(app_data_dir() / "journal.db"), _settings().quarantine_name)


def _game_paths() -> list[str]:
    from bangju.core import gamecache

    return [g.get("path", "") for g in gamecache.load().get("games", []) if g.get("path")]


def _row(p, how: str = "", sure: bool = False) -> dict:
    return {"key": p.key, "name": p.name, "version": p.version, "publisher": p.publisher, "install_dir": p.install_dir,
            "size": p.size, "install_date": p.install_date, "scope": p.scope, "tags": list(p.tags),
            "notes": list(p.notes), "protect": p.protect, "can_remove": bool(p.uninstall or p.quiet_uninstall),
            "how": how, "sure": sure}


# ---------------------------------------------------------------- 설치된 프로그램 (1.17.0)
def _read(reg):
    from bangju.core import programs

    items = programs.read_programs(reg)
    programs.fill_msi_dirs(items, compute=False)  # 전에 물어 둔 것만
    programs.classify(items, _game_paths())
    return items


@menu("programs.list", "설치된 프로그램 보기")
def programs_list(args, ctx):
    """{rows: [programs.find 의 줄 + hidden(업데이트·구성요소), icon(아이콘이 든 파일), stale(이름만 남은 듯), game], admin, show_hidden,
    more: programs.dirs 를 부르면 설치 폴더를 더 알 수 있음}. '이름만 남은 듯'은 제거 프로그램이나 설치 폴더가 정말 없을 때."""
    from bangju.core import programs, uninstall

    reg = _reader()
    items, admin = _read(reg), uninstall.is_admin()
    rows = [{**_row(p), "hidden": p.hidden, "icon": programs.icon_path(p, reg), "game": bool(p.game_paths),
             "stale": p.protect != "block" and uninstall.diagnose(p, admin).stale} for p in items]
    return {"rows": rows, "admin": admin, "show_hidden": _settings().show_hidden_programs,
            "more": programs.needs_msi_lookup(items)}


@menu("programs.info", "프로그램 하나 자세히", args={"key": "programs.list 의 key"})
def programs_info(args, ctx):
    from bangju.core import uninstall

    p = next((x for x in _read(_reader()) if x.key.lower() == str(args.get("key") or "").lower()), None)
    if p is None:
        raise MenuError("not_found", "설치 목록에 없는 프로그램이에요. 이미 제거했을 수 있어요.")
    d = uninstall.diagnose(p)
    return {**_row(p), "scope_label": p.scope_label, "msi": p.msi, "command": p.uninstall or p.quiet_uninstall,
            "hidden": p.hidden, "games": p.game_paths[:20], "dir_exists": bool(p.install_dir) and os.path.isdir(p.install_dir),
            "stale": p.protect != "block" and d.stale, "stale_why": d.reasons if d.stale else []}


@menu("programs.dirs", "설치 폴더 더 알아보기", long=True, group="programs.dirs")
def programs_dirs(args, job):
    """설치 목록에 폴더가 안 적힌 MSI 프로그램의 폴더를 윈도우 설치 관리자에 묻는다 (읽기만). 끝나면 programs.list 를 다시 부른다."""
    from bangju.core import programs

    job.progress(0, 0, "설치 폴더를 알아보는 중…")
    return {"filled": programs.fill_msi_dirs(programs.read_programs(_reader()), cancel=job.cancelled)}


# ---------------------------------------------------------------- 찾기
def _find_args(args: dict) -> dict:
    paths = args.get("paths") or []
    names = args.get("names") or []
    for v, n in ((paths, "paths"), (names, "names")):
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            raise MenuError("bad_args", f"{n} 는 글 목록([…])이어야 해요.")
    paths = [x.strip().strip('"') for x in paths if x.strip()][:8]
    names = [x.strip() for x in names if x.strip()][:8]
    if not paths and not names:
        raise MenuError("bad_args", "실행 파일(paths)이나 이름(names)을 알려 주세요.")
    return {"paths": paths, "names": names}


@menu("programs.find", "설치 목록에서 찾기", pre=_find_args,
      args={"paths": "실행 파일·바로가기 경로 목록", "names": "이름 목록 (경로로 못 찾을 때 똑같은 이름을 찾음)"})
def programs_find(args, ctx):
    """found: 맞는 프로그램(가까운 것), reason: ""(찾음) · windows(윈도우에 들어 있는 것) · none(못 찾음)."""
    from bangju.core import programs, uninstall, winfs

    paths = []
    for p in args["paths"]:
        if p.lower().endswith(".lnk"):
            t = programs.lnk_target(p)
            if t:
                paths.append(t)
        else:
            paths.append(p)
    items = programs.read_programs(_reader())
    programs.fill_msi_dirs(items, compute=False)  # 전에 물어 둔 것만
    win = programs.Env.current().windir
    windows = any(winfs.is_under(p, win) and not winfs.is_under(p, os.path.join(win, "Installer")) for p in paths)
    # 윈도우 폴더의 것(메모장 등)이면 설치 관리자에 하나하나 묻지 않는다 (MSI 가 많은 PC에서 몇 초 걸린다)
    found = programs.match_programs(items, paths, args["names"], msi=not windows, cancel=ctx.cancelled)
    programs.classify([m.program for m in found], _game_paths())
    reason = "" if found else "windows" if windows else "none"
    return {"found": [_row(m.program, m.how, m.sure) for m in found], "reason": reason,
            "admin": uninstall.is_admin()}


# ---------------------------------------------------------------- 제거
def _keys_of(args: dict, limit: int = MAX_KEYS) -> list[str]:
    """key 하나 또는 keys 여러 개 → 설치 목록의 자리들 (겹치면 하나로)."""
    from bangju.core import uninstall

    keys = args["keys"] if "keys" in args else [args.get("key")]
    if not isinstance(keys, list) or not keys or not all(isinstance(k, str) and uninstall.is_uninstall_entry(k) for k in keys):
        raise MenuError("bad_args", "key 는 programs.find·programs.list 가 알려 준 설치 목록의 위치여야 해요.")
    keys = list({k.lower(): k for k in keys}.values())
    if len(keys) > limit:
        raise MenuError("bad_args", f"한 번에 {limit}개까지 할 수 있어요.")
    return keys


def _remove_args(args: dict) -> dict:
    return {"keys": _keys_of(args), "caution": args.get("caution") is True}


def _ask_text(p, admin: bool, restore: bool) -> str:
    """방주 확인 창 글. 무엇을 지우는지, 되돌릴 수 있는지, 다음에 무슨 창이 뜨는지."""
    head = f"'{p.name}'{eul(p.name)[len(p.name):]} 이 PC에서 제거할까요?"
    sub = " · ".join(x for x in (p.publisher, p.version and f"버전 {p.version}") if x)
    lines = [head]
    if sub:
        lines.append(f"({sub})")
    if p.install_dir:
        lines.append(p.install_dir)
    lines.append("")
    lines += [f"• {n}" for n in p.notes]
    if p.game_paths:
        lines.append("• 방주가 찾은 게임이에요. 세이브가 필요하면 [게임 관리]에서 먼저 백업해 두세요.")
    if len(lines) > 1 and lines[-1] != "":
        lines.append("")
    return "\n".join(lines + _ask_tail(admin, restore, "이 프로그램의 제거 창이 열려요"))


def _ask_tail(admin: bool, restore: bool, opens: str) -> list[str]:
    lines = ["먼저 시스템 복원 지점을 만들어요(1~2분)."] if restore else []
    lines.append(f"[제거]를 누르면 {opens}. 거기서 안내대로 진행해 주세요." + ("" if admin else " 관리자 확인 창이 뜰 수도 있어요."))
    lines.append("")
    lines.append("제거한 프로그램은 되돌릴 수 없어요. 다시 쓰려면 새로 설치해야 해요. "
                 "끝나면 남은 찌꺼기를 찾아 주고, 찌꺼기는 [기록]에서 되돌릴 수 있어요.")
    return lines


def _ask_many(ps: list, admin: bool, restore: bool) -> str:
    """여러 개를 한꺼번에 (1.17.0): 무엇을 지우는지 이름을 다 보여 주고, 조심할 것은 따로."""
    lines = [f"프로그램 {len(ps)}개를 이 PC에서 제거할까요?", ""]
    lines += [f"• {p.name}" + (f" ({p.publisher})" if p.publisher else "") for p in ps[:20]]
    if len(ps) > 20:
        lines.append(f"… 외 {len(ps) - 20}개")
    lines.append("")
    care = [p for p in ps if p.protect]
    if care:
        lines += [f"⚠ {p.name}: {' '.join(p.notes)}" for p in care[:5]]
        if len(care) > 5:
            lines.append(f"⚠ 그 밖에 조심할 것 {len(care) - 5}개")
        lines.append("")
    games = [p.name for p in ps if p.game_paths]
    if games:
        lines += [f"게임이 들어 있어요: {', '.join(games[:5])}. 세이브가 필요하면 [게임 관리]에서 먼저 백업해 두세요.", ""]
    return "\n".join(lines + _ask_tail(admin, restore, "하나씩 차례로 제거 창이 열려요"))


def _leftover_row(i: int, lo, admin: bool) -> dict:
    from bangju.core import winfs
    from bangju.core.programs import CONF_LABEL

    if lo.kind in ("regkey", "regvalue"):
        need = not admin and not lo.path.upper().startswith("HKCU")
    else:
        need = not admin and winfs.can_delete(lo.path) is False
    return {"id": i, "kind": lo.kind, "path": lo.display, "confidence": lo.confidence,
            "confidence_label": CONF_LABEL[lo.confidence], "reason": lo.reason, "size": lo.size,
            "save_hint": lo.save_hint, "needs_admin": need, "checked": lo.checked_default and not need,
            "program": lo.program}


def _keep(items: list, kind: str = "leftovers", danger: set[int] | None = None) -> str:
    with _lock:
        token = f"left{next(_tokens)}"
        _found[token] = _Kept(items, kind, danger)
        while len(_found) > KEEP_FOUND:
            _found.pop(next(iter(_found)))
    return token


def _check(p, caution: bool) -> None:
    if p.protect and not (caution and p.protect == "caution"):
        raise MenuError("bad_args", " ".join(p.notes) or "여기서는 지울 수 없는 프로그램이에요.", "protected")
    if not (p.uninstall or p.quiet_uninstall):
        raise MenuError("bad_args", "제거 프로그램이 등록되어 있지 않아요. 방주 창 [프로그램 지우기]에서 볼 수 있어요.", "no_uninstaller")


@menu("programs.remove", "프로그램 제거", long=True, changes="system", group="programs", cancel=False, who="person",
      pre=_remove_args,
      args={"key": "programs.find·programs.list 의 key", "keys": "여러 개를 차례로 제거할 때 key 목록",
            "caution": "백신·공용 구성 요소처럼 조심할 것(protect: caution)도 사람이 설명을 보고 골랐으면 true",
            "confirmed": "사람이 확인했으면 true",
            "확인 창": "방주가 직접 확인 창을 띄운다 — 사람이 [제거]를 눌러야만 제거 프로그램을 연다"})
def programs_remove(args, job):
    """진행 알림의 phase: ask(방주 확인 창) → run(제거 창에서 진행 중 — programs.skip 으로 그만 기다리기) → left(찌꺼기 찾기).

    결과 status: removed · still(아직 설치 목록에 있음) · skipped · failed. declined 면 사람이 [취소]한 것.
    programs: 프로그램마다 {key, name, status, message, still}. 하나만 시켰으면 key·name·message·still 이 그 프로그램의 것."""
    from bangju.core import actlog, programs, uninstall

    reg = _reader()
    by_key = {x.key.lower(): x for x in programs.read_programs(reg, every=True)}
    ps = [by_key[k.lower()] for k in args["keys"] if k.lower() in by_key]
    if not ps:
        raise MenuError("not_found", "설치 목록에 없는 프로그램이에요. 이미 제거했을 수 있어요.")
    programs.classify(ps, _game_paths())
    for p in ps:
        _check(p, args["caution"])
    admin = uninstall.is_admin()
    s = _settings()
    restore = admin and s.uninstall_restore_point
    one = len(ps) == 1
    name = ps[0].name if one else f"{ps[0].name} 외 {len(ps) - 1}개"
    out = {"key": ps[0].key if one else "", "name": name, "status": "", "message": "", "declined": False, "admin": admin,
           "restore": "", "token": "", "leftovers": [], "still": None, "programs": []}
    job.progress(0, 0, "방주 확인 창에서 골라 주세요", phase="ask")
    counter = getattr(job, "counter", None)
    ans = counter.ask_person({
        "title": "프로그램 제거", "text": _ask_text(ps[0], admin, restore) if one else _ask_many(ps, admin, restore),
        "yes": "제거", "no": "취소",
        "check": {"text": "가능하면 확인 창 없이 조용히 제거하기", "on": s.uninstall_quiet,
                  "tip": "조용히 제거하는 방법을 아는 제거 프로그램만 그렇게 해요. 나머지는 창이 떠요."},
    }) if counter is not None else {"answer": False, "error": "no_ui"}
    if not ans.get("answer"):
        actlog.write(f"(계산대) 프로그램 제거: {name} — 하지 않음 "
                     f"({'확인 창을 띄울 수 없음: ' + ans['error'] if ans.get('error') else '사람이 취소'})")
        out.update(declined=True, status="declined",
                   message="방주 확인 창을 띄울 수 없어서 제거하지 않았어요." if ans.get("error")
                   else "취소해서 아무것도 지우지 않았어요.")
        return out
    actlog.write(f"(계산대) 프로그램 제거 시작: {name} (사람이 방주 확인 창에서 [제거])")
    if restore:
        job.progress(0, 0, "시스템 복원 지점을 만드는 중… (1~2분 걸릴 수 있어요)", phase="restore")
        out["restore"] = uninstall.create_restore_point("방주: 프로그램 제거 전").message
    try:  # MSI 프로그램은 지우고 나면 설치 폴더를 물어볼 수 없어서 미리 찾아 둔다 (남은 것 찾기용)
        programs.fill_msi_dirs(ps)
    except Exception:  # noqa: BLE001 - 못 찾아도 지우기는 그대로
        pass
    skip = _skips[job.id] = _Skip(job)
    results = []
    try:
        for i, p in enumerate(ps):
            if skip.all or job.cancelled():
                results.append((p, uninstall.UninstallResult("skipped", "앞에서 그만해서 제거하지 않았어요.")))
                continue
            skip.next()
            head = "" if one else f"({i + 1}/{len(ps)}) {p.name} — "

            def say(text, head=head, i=i):
                job.progress(0 if one else i, 0 if one else len(ps), head + text, phase="run")

            say("제거 프로그램을 여는 중…")
            res = uninstall.run_uninstaller(p, bool(ans.get("checked")), lambda p=p: reg.exists(p.key), skip, say)
            results.append((p, res))
    finally:
        _skips.pop(job.id, None)
    left: list = []
    gone = [p for p, res in results if uninstall.counts_as_removed(p, res.status)]
    if gone:
        job.progress(0, 0, "남은 찌꺼기를 찾는 중…", phase="left")
        left = programs.leftovers_after(gone, reg, cancel=job.cancelled)
    for p, res in reversed(results):
        still = None
        if res.status != "removed":
            d = uninstall.diagnose(p, admin)
            still = {"reasons": d.reasons, "stale": d.stale, "needs_admin": d.needs_admin}
            if d.stale and not any(lo.kind == "regkey" and lo.path.lower() == p.key.lower() for lo in left):
                left.insert(0, programs.Leftover("regkey", p.key, "high", "프로그램은 이미 없고 설치 목록에 이름만 남아 있어요", p.name))
        out["programs"].insert(0, {"key": p.key, "name": p.name, "status": res.status, "message": res.message, "still": still})
    if one:
        first = out["programs"][0]
        out.update(status=first["status"], message=first["message"], still=first["still"])
    else:
        ok = sum(x["status"] == "removed" for x in out["programs"])
        out.update(status="removed" if ok == len(ps) else "still",
                   message=f"{ok}개를 제거했어요." if ok == len(ps) else f"{len(ps)}개 중 {ok}개를 제거했어요.")
    if left:
        out["token"] = _keep(left)
        out["leftovers"] = [_leftover_row(i, lo, admin) for i, lo in enumerate(left)]
    for x in out["programs"]:
        actlog.write(f"(계산대) 프로그램 제거: {x['name']} → {x['status']} ({x['message']})")
    actlog.write(f"(계산대) 프로그램 제거: 남은 것 {len(left)}개")
    return out


@menu("programs.skip", "제거 창 그만 기다리기", main=True,
      args={"job": "programs.remove 의 job", "all": "true 면 아직 시작하지 않은 나머지 프로그램도 제거하지 않는다"})
def programs_skip(args, ctx):
    s = _skips.get(str(args.get("job") or ""))
    if s is None:
        raise MenuError("not_found", "지금 기다리고 있는 제거 창이 없어요.")
    s.all = s.all or args.get("all") is True
    s.set()
    return {"job": args.get("job"), "skipped": True}


@menu("programs.forget", "설치 목록에서 이름만 지우기", long=True, changes="system", group="programs", cancel=False,
      pre=lambda args: {"keys": _keys_of(args, 500)},
      args={"keys": "programs.list 에서 stale 인 것의 key 목록", "confirmed": "사람이 확인했으면 true"})
def programs_forget(args, job):
    """프로그램 파일은 건드리지 않고 설치 목록의 항목만 .reg 로 백업한 뒤 지운다. 이름만 남은 것이 아니면 거절한다."""
    from bangju.core import actlog, programs, uninstall
    from bangju.core.journal import MoveItem

    by_key = {x.key.lower(): x for x in programs.read_programs(_reader(), every=True)}
    ps = [by_key[k.lower()] for k in args["keys"] if k.lower() in by_key]
    programs.classify(ps, _game_paths())
    ps = [p for p in ps if p.protect != "block" and uninstall.diagnose(p).stale]
    if not ps:
        raise MenuError("bad_args", "프로그램이 아직 있어 보여요. 이름만 지우지 않고 [제거]로 지워 주세요.", "not_stale")
    items = [MoveItem(src=p.key, size=0, reason=f"{p.name}: 설치 목록에 이름만 남음", reg_key=p.key) for p in ps]
    j = _journal()
    try:
        batch, res = j.move_files("programs", "설치 목록에서 이름 지우기", items, lambda d, t: job.progress(d, t, "이름을 지우는 중"))
    finally:
        j.close()
    actlog.write(f"(계산대) 설치 목록에서 이름만 지우기: {res.ok}개, 실패 {len(res.failed)}개")
    names = {p.key: p.name for p in ps}
    return {"batch": batch, "ok": res.ok, "admin": uninstall.is_admin(),
            "failed": [{"path": names.get(k, k), "why": w} for k, w in res.failed[:MAX_FAILED]], "failed_count": len(res.failed)}


# ---------------------------------------------------------------- 남은 폴더 · 남은 레지스트리 (1.17.0)
def _orphan_judge():
    from bangju.core import gamecache, usagehold
    from bangju.engine.menu import usage

    return usagehold.Judge(None, games=gamecache.folders(), orphans=True, **usage.judge_facts(_settings()))


def _orphan_verdict(judge, o):
    from bangju.core import usagehold

    return judge.verdict(usagehold.Found(o.path, True, o.size, o.files, o.mtime))


@menu("programs.orphans", "남은 폴더 찾기", long=True, group="programs.orphans")
def programs_orphans(args, job):
    """이미 지운 프로그램이 남긴 폴더 (Program Files·ProgramData·AppData). 읽기만. 하나도 미리 고르지 않는다.

    {token, admin, items: [{id, name, path, area, size, files, mtime, has_exe, save_hint, notes, level, reasons, needs_admin}]}"""
    from bangju.core import programs, uninstall, winfs

    job.progress(0, 0, "설치 목록·바로 가기·서비스를 모으는 중…")
    reg = _reader()
    found = programs.find_orphans(programs.read_programs(reg), reg, game_paths=_game_paths(), running=uninstall.running_exe_paths(),
                                  progress=lambda i, n, p: job.progress(i, n, os.path.basename(p)), cancel=job.cancelled)
    judge, admin = _orphan_judge(), uninstall.is_admin()
    vs = [_orphan_verdict(judge, o) for o in found]
    token = _keep(found, "orphans", {i for i, v in enumerate(vs) if v.level == "danger"})
    return {"token": token, "admin": admin, "items": [
        {"id": i, "name": o.name, "path": o.path, "area": o.area, "size": o.size, "files": o.files, "mtime": o.mtime,
         "has_exe": o.has_exe, "save_hint": o.save_hint, "notes": o.notes, "level": v.level,
         "reasons": v.reasons if v.level in ("danger", "block") else [],
         "needs_admin": not admin and winfs.can_delete(o.path) is False} for i, (o, v) in enumerate(zip(found, vs))]}


def _traces_args(args: dict) -> dict:
    from bangju.core import regclean

    out = {}
    for k in ("names", "publishers", "folders"):
        v = args.get(k) or []
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            raise MenuError("bad_args", f"{k} 는 글 목록([…])이어야 해요.")
        out[k] = list(dict.fromkeys(x.strip() for x in v if x.strip()))[:20]
    if out["names"]:
        good = [n for n in out["names"] if not regclean.usable(n)]
        if not good:
            raise MenuError("bad_args", regclean.usable(out["names"][0]), "name")
        out["names"] = good
    return out


@menu("programs.traces", "남은 레지스트리 찾기", long=True, group="programs.traces", pre=_traces_args,
      args={"names": "프로그램 이름 목록 (비우면 전체에서 — 가리키는 폴더나 파일이 이미 없는 것만)",
            "publishers": "회사 이름 목록 (이름으로 찾을 때)", "folders": "설치돼 있던 폴더 목록 (이름으로 찾을 때)"})
def programs_traces(args, job):
    """읽기만. {token, admin, whole, alive: 아직 깔려 있어 보이는 이름, skipped, items: [{id, path, keys, what, name, confidence, …}]}"""
    from bangju.core import regclean, regsweep, uninstall
    from bangju.core.programs import CONF_LABEL

    reg, whole = _reader(), not args["names"]
    say = lambda text: job.progress(0, 0, text)  # noqa: E731
    say("레지스트리를 보는 중…")
    r = regsweep.find_all(reg, cancel=job.cancelled, progress=say) if whole else \
        regclean.find(args["names"], reg, publishers=args["publishers"], folders=args["folders"], cancel=job.cancelled, progress=say)
    admin = uninstall.is_admin()
    return {"token": _keep(r.traces, "traces"), "admin": admin, "whole": whole, "alive": [p.name for p in r.alive[:10]],
            "skipped": r.skipped[:50], "items": [
        {"id": i, "path": t.display, "keys": [p.key + (f" → {p.value}" if p.value is not None else "") for p in t.parts[:20]],
         "what": t.what, "what_label": regclean.WHAT[t.what], "name": t.name, "confidence": t.confidence,
         "confidence_label": CONF_LABEL[t.confidence], "reason": t.reason, "save": t.save,
         "needs_admin": t.admin and not admin,
         "checked": t.confidence == "high" and not r.alive and not (t.admin and not admin)} for i, t in enumerate(r.traces)]}


# ---------------------------------------------------------------- 남은 찌꺼기
def _clean_args(args: dict) -> dict:
    token = str(args.get("token") or "")
    ids = args.get("ids")
    if not isinstance(ids, list) or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
        raise MenuError("bad_args", "ids 는 찌꺼기 번호(숫자) 목록이어야 해요.")
    with _lock:
        items = _found.get(token)
    if items is None:
        raise MenuError("not_found", "찾아 둔 목록이 없어졌어요 (방주를 껐다 켰어요). 방주 창 [프로그램 지우기]의 "
                                     "[남은 폴더]·[남은 레지스트리]에서 다시 찾을 수 있어요.", "forgotten")
    if items.kind != "leftovers" and time.monotonic() - items.at > STALE_SECONDS:
        raise MenuError("not_found", "찾은 지 오래돼서 그 사이 바뀌었을 수 있어요. 다시 찾은 뒤에 골라 주세요.", "stale")
    ids = [i for i in dict.fromkeys(ids) if 0 <= i < len(items) and items[i] is not None]
    if not ids:
        raise MenuError("bad_args", "고른 것이 없어요.")
    return {"token": token, "ids": ids}


def _clean_plan(kept: _Kept, chosen: list) -> tuple[str, str, list, list, Callable]:
    """고른 것 → (기록의 분야, 제목, 옮길 것, 옮기지 않을 것 [(경로, 이유)], 이 줄이 다 됐는지 보는 함수(줄, 못 한 경로))."""
    from bangju.core import programs, regclean
    from bangju.core.journal import MoveItem

    if kept.kind == "traces":
        first = chosen[0][1].name
        title = f"레지스트리 흔적 지우기: {first}" + (f" 외 {len(chosen) - 1}개" if len(chosen) > 1 else "")
        return ("programs", title, regclean.moves(t for _i, t in chosen), [],
                lambda t, bad: not any(p.key.lower() in bad for p in t.parts))
    if kept.kind == "orphans":  # 찾은 뒤에 달라졌을 수 있어서 옮기기 직전에 한 번 더 본다
        judge, items, no = _orphan_judge(), [], []
        for i, o in chosen:
            v = _orphan_verdict(judge, o)
            if v.level == "block":
                no.append((o.path, " ".join(v.reasons)))
            elif v.level == "danger" and i not in kept.danger:
                no.append((o.path, "찾은 뒤에 바뀌었어요. " + " ".join(v.reasons)))
            else:
                items.append(MoveItem(src=o.path, size=o.size, reason="남은 폴더"))
        return "orphans", "남은 폴더", items, no, lambda o, bad: o.path.lower() not in bad
    return ("programs", "프로그램 잔여물", programs.clean_items(lo for _i, lo in chosen), [],
            lambda lo, bad: lo.path.lower() not in bad)


@menu("programs.clean", "찾은 것 치우기", long=True, changes="system", group="programs", cancel=False,
      pre=_clean_args,
      args={"token": "programs.remove·programs.orphans·programs.traces 결과의 token", "ids": "치울 것의 번호 목록 (id)",
            "confirmed": "사람이 확인했으면 true"})
def programs_clean(args, job):
    """고른 것만: 파일·폴더는 보관함으로, 레지스트리는 .reg 로 백업한 뒤 지운다 (방주 창과 같은 주방 함수)."""
    from bangju.core import actlog, uninstall

    with _lock:
        kept = _found.get(args["token"]) or _Kept([])
    chosen = [(i, kept[i]) for i in args["ids"] if i < len(kept) and kept[i] is not None]
    if not chosen:
        raise MenuError("bad_args", "고른 것이 없어요.")
    kind, title, items, refused, clean = _clean_plan(kept, chosen)
    text = "남은 레지스트리를 백업하고 지우는 중" if kept.kind == "traces" else "남은 찌꺼기를 보관함으로 옮기는 중" \
        if kept.kind == "leftovers" else "고른 폴더를 보관함으로 옮기는 중"
    job.progress(0, len(items), text)
    batch, ok, size, failed = "", 0, 0, list(refused)
    if items:
        j = _journal()
        try:
            batch, res = j.move_files(kind, title, items, lambda d, t: job.progress(d, t, text))
        finally:
            j.close()
        ok, size, failed = res.ok, res.bytes, failed + res.failed
    bad = {p.lower() for p, _w in failed}
    done = [i for i, x in chosen if clean(x, bad)]
    for i in done:
        kept[i] = None  # 치운 것은 다시 고를 수 없다
    actlog.write(f"(계산대) {title}: {len(items)}개 중 {ok}개, 실패 {len(failed)}개 "
                 + "; ".join(f"{p} ({w})" for p, w in failed[:5]))
    return {"batch": batch, "ok": ok, "bytes": size, "done": done,
            "failed": [{"path": p, "why": w} for p, w in failed[:MAX_FAILED]], "failed_count": len(failed),
            "admin": uninstall.is_admin()}
