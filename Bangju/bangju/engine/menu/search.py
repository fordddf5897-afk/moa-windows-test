"""1.12.0: [파일 찾기] 메뉴 — 모아 안의 파일 찾기와 모아 검색 칸의 '파일에서도 찾기'가 쓴다.

- search.status : Everything이 설치돼 있는지·켜져 있는지
- search.start  : Everything 켜기 (트레이로). 방주가 켠 것은 방주가 꺼질 때 같이 끈다
- search.find   : 찾기 (드라이브 전체 또는 폴더 안). 찾는 말 없이 폴더만 주면 그 폴더에 든 것
- search.walk   : Everything 없이 폴더 하나를 직접 훑어 찾기 (긴 일)
- search.hold_check / search.hold : 고른 것을 보관함으로 옮겨도 되는지 보기 / 옮기기

영구 삭제 주문은 여기 없다. 옮기기 전 판단은 [용량 보기]와 같은 core/usagehold.py 가 한다
(윈도우·프로그램·기본 폴더·Steam·켜져 있는 프로그램은 막고, 위험한 것은 따로 골라야 옮긴다).
압축파일 안을 보고 꺼내는 것은 방주 창에서 한다 (암호·임시 사본 때문에 — show 의 action 'archive').
"""

from __future__ import annotations

import os
import time

from bangju.core.everything import FIND_KINDS, kind_accepts
from bangju.engine import MenuError
from bangju.engine.menu import menu
from bangju.engine.menu.usage import _when

MAX_ROWS = 1000  # 한 번에 주는 줄
MAX_HOLD = 2000
START_WAIT = 20.0  # Everything을 켜고 목록을 다 읽을 때까지 기다리는 시간

def _row(name: str, folder: str, is_dir: bool, size, mtime) -> dict:
    from bangju.core import archive_view, filetypes

    kind = "" if is_dir else filetypes.kind_of(name)
    if kind == "other" and archive_view.is_archive(name):
        kind = "archive"
    return {"type": "dir" if is_dir else "file", "name": name, "folder": folder,
            "path": os.path.join(folder, name) if folder else name,
            "size": None if is_dir else size, "mtime": _when(mtime) if mtime and mtime > 0 else None, "kind": kind}


# ---------------------------------------------------------------- Everything
def _status(s) -> dict:
    from bangju.core import everything as ev

    out = {"supported": os.name == "nt", "installed": bool(ev.find_exe()), "running": ev.is_running(), "ready": False,
           "version": "", "total": None, "ours": ev.is_ours(), "auto": bool(s.everything_auto),
           "deep": bool(s.search_deep), "warn": "", "warn_text": ""}
    if not out["running"]:
        return out
    out["version"] = ev.version()
    if ev.is_db_loaded() is False:
        return out  # 켜졌지만 아직 목록을 읽는 중
    out["ready"] = True
    try:
        out["total"] = ev.query("", 1, timeout=4).total
    except ev.EverythingError:
        out["ready"] = False
        return out
    if out["total"] == 0:
        out["warn"] = "empty"
        out["warn_text"] = ("Everything이 켜져 있지만 드라이브 목록이 비어 있어요. Everything에서 도구(Tools) → 옵션(Options) → "
                            "일반(General)으로 가서 'Everything 서비스(Everything Service)'를 체크하고 [확인]을 누르세요.")
    elif ev.is_admin() and ev.service_state() != "running":
        out["warn"] = "admin"
        out["warn_text"] = ("Everything이 관리자 권한으로 돌고 있어서, 켤 때마다 윈도우 확인 창이 뜰 수 있어요. "
                            "방주 창 → 설정 → 탐색기 연동 → [Everything 상태 확인]에서 확인 창 없이 쓰는 법을 볼 수 있어요.")
    return out


def _load():
    from bangju.settings import Settings

    return Settings.load()


@menu("search.status", "Everything 상태 보기")
def status(args, ctx):
    return _status(_load())


@menu("search.start", "Everything 켜기")
def start(args, ctx):
    """방주 창 [파일 찾기]가 하는 것과 같다: 설치된 Everything을 창 없이(트레이로) 켜고, 다 읽을 때까지 기다린다."""
    from bangju.core import everything as ev

    s = _load()
    if not ev.is_running():
        exe = ev.find_exe()
        if not exe:
            raise MenuError("not_found", "Everything을 찾지 못했어요. voidtools.com에서 설치하면 드라이브 전체에서 바로 찾을 수 있어요.",
                            "no_everything")
        if not ev.start_ours(exe):
            raise MenuError("failed", "Everything을 켜지 못했어요.")
    end = time.monotonic() + START_WAIT
    while time.monotonic() < end and not ctx.cancelled():
        st = _status(s)
        if st["ready"]:
            return st
        time.sleep(0.3)
    if not ev.is_running():
        ev.forget_ours()
        raise MenuError("failed", "Everything이 켜지지 않았어요. 관리자 권한을 묻는 창이 떠 있으면 허락해 주세요.")
    return _status(s)  # 켜졌지만 아직 목록을 만드는 중 (ready=False)


# ---------------------------------------------------------------- 찾기
def _num(args: dict, name: str, default: int, top: int) -> int:
    try:
        v = int(args.get(name, default))
    except (TypeError, ValueError):
        raise MenuError("bad_args", f"{name} 은 숫자여야 해요.") from None
    return max(0, min(v, top))


def _find_args(args: dict) -> dict:
    """인자 확인 (화면 스레드에서, 바로 답)."""
    a = dict(args)
    a["text"] = str(args.get("text") or "").replace("\r", " ").replace("\n", " ").strip()[:500]
    a["kind"] = str(args.get("kind") or "")
    if a["kind"] not in FIND_KINDS:
        raise MenuError("bad_args", f"'{a['kind']}' 종류는 없어요.")
    a["folder"] = folder = str(args.get("folder") or "").strip()
    if folder:
        a["folder"] = folder = os.path.normpath(folder + os.sep if len(folder) == 2 and folder[1] == ":" else folder)
        if not os.path.isabs(folder) or not os.path.isdir(folder):
            raise MenuError("not_found", "그 폴더를 찾을 수 없어요. 옮겼거나 지웠을 수 있어요.")
    elif not a["text"]:
        raise MenuError("bad_args", "찾을 이름(text)이나 폴더(folder)를 알려 주세요.")
    a["sort"] = str(args.get("sort") or "name")
    if a["sort"] not in ("name", "path", "size", "mtime"):
        raise MenuError("bad_args", "정렬(sort)은 name·path·size·mtime 중 하나예요.")
    a["offset"] = _num(args, "offset", 0, 10_000_000)
    a["limit"] = max(1, _num(args, "limit", 200, MAX_ROWS))
    return a


def _list_folder(a: dict, ctx) -> dict:
    """폴더 바로 안에 든 것 (탐색기처럼 폴더 먼저). Everything이 없어도 된다."""
    from bangju.core import winfs

    began = time.monotonic()
    got = []
    try:
        with os.scandir(winfs.long_path(a["folder"])) as it:
            for e in it:
                ctx.check()
                try:
                    is_dir = e.is_dir()
                except OSError:
                    is_dir = False
                if not kind_accepts(a["kind"], e.name, is_dir):
                    continue
                try:
                    st = e.stat(follow_symlinks=False)
                    got.append((e.name, is_dir, 0 if is_dir else st.st_size, st.st_mtime))
                except OSError:
                    got.append((e.name, is_dir, 0, 0.0))
    except PermissionError:
        raise MenuError("failed", "이 폴더는 권한이 없어서 볼 수 없어요.") from None
    except OSError as e:
        raise MenuError("failed", f"이 폴더를 열 수 없어요 ({e.strerror or e}).") from None
    got.sort(key=lambda x: x[0].casefold())
    if a["sort"] in ("size", "mtime"):
        got.sort(key=lambda x: x[2 if a["sort"] == "size" else 3], reverse=a.get("desc") is True)
    elif a.get("desc") is True:
        got.reverse()
    got.sort(key=lambda x: not x[1])  # 폴더 먼저
    page = got[a["offset"]:a["offset"] + a["limit"]]
    return {"engine": "folder", "total": len(got), "offset": a["offset"], "seconds": round(time.monotonic() - began, 3),
            "rows": [_row(n, a["folder"], d, s, m) for n, d, s, m in page]}


@menu("search.find", "파일 찾기", pre=_find_args,
      args={"text": "찾을 이름 (Everything 문법 그대로: *.mp4 · size:>1gb · dm:thisweek)",
            "kind": f"종류: {' · '.join(k for k in FIND_KINDS if k)} (비우면 전체)",
            "folder": "찾을 곳 (비우면 드라이브 전체). text 없이 folder 만 주면 그 폴더에 든 것",
            "deep": "folder 의 하위 폴더까지 (기본 true)", "sort": "name · path · size · mtime", "desc": "거꾸로면 true",
            "offset": "몇 번째부터", "limit": f"몇 개 (기본 200, 최대 {MAX_ROWS})",
            "case": "대소문자 구별", "path": "경로까지 보기", "regex": "정규식"})
def find(args, ctx):
    """{total, offset, rows, seconds, engine, indexed}. engine: everything · folder(폴더 안 보기) · off(Everything이 꺼져 있어서
    못 찾음 — installed·auto 를 보고 search.start 를 하거나 search.walk 로 폴더를 직접 훑는다)."""
    from bangju.core import everything as ev

    a = args
    if a["folder"] and not a["text"]:
        return _list_folder(a, ctx)
    if not ev.is_running():
        return _off()
    deep = a.get("deep") is not False
    q, flags = ev.build_search(a["text"], a["kind"], a["folder"], deep, case=a.get("case") is True,
                               path=a.get("path") is True, regex=a.get("regex") is True)
    sort = ev.SORTS[a["sort"]] + (1 if a.get("desc") is True else 0)
    try:
        ans = ev.query(q, a["limit"], flags, sort=sort, offset=a["offset"], timeout=20.0)
        indexed = True
        if not ans.total and a["folder"]:  # 그 드라이브를 Everything이 안 보고 있을 수도 있다 (USB·네트워크 드라이브)
            indexed = ev.query(ev.build_search("", "", a["folder"])[0], 1).total > 0 or not _has_any(a["folder"])
    except ev.EverythingError as e:
        if not ev.is_running():
            return _off()
        raise MenuError("failed", str(e)) from None
    return {"engine": "everything", "total": ans.total, "offset": a["offset"], "seconds": round(ans.seconds, 3),
            "indexed": indexed, "rows": [_row(h.name, h.folder, h.is_folder, h.size, h.mtime) for h in ans.hits]}


def _off() -> dict:
    from bangju.core import everything as ev

    return {"engine": "off", "total": 0, "offset": 0, "seconds": 0.0, "rows": [], "indexed": True,
            "installed": bool(ev.find_exe()), "auto": bool(_load().everything_auto)}


def _has_any(folder: str) -> bool:
    from bangju.core import winfs

    try:
        with os.scandir(winfs.long_path(folder)) as it:
            return next(iter(it), None) is not None
    except OSError:
        return False


def _walk_args(args: dict) -> dict:
    a = _find_args(args)
    if not a["folder"]:
        raise MenuError("bad_args", "검색할 폴더(folder)를 알려 주세요.")
    return a


@menu("search.walk", "폴더 하나를 직접 검색하기", long=True, group="search.walk", pre=_walk_args, about="folder",
      args={"folder": "검색할 폴더", "text": "이름에 든 단어 (*·? 쓸 수 있음)", "kind": "종류", "deep": "하위 폴더까지 (기본 true)"})
def walk(args, job):
    """Everything이 없을 때. 폴더가 크면 오래 걸린다. 앞에서 찾은 것 1,000개까지 준다."""
    from bangju.core import everything as ev

    a = args
    job.progress(0, 0, "검색하는 중…")
    ans = ev.walk_search(a["folder"], a["text"], MAX_ROWS, job.cancelled, a.get("deep") is not False,
                         lambda name, is_dir: kind_accepts(a["kind"], name, is_dir),
                         lambda dirs, n: dirs % 50 == 0 and job.progress(0, 0, f"폴더 {dirs:,}개를 확인했고 {n:,}개 찾았어요…"))
    job.check()
    return {"engine": "walk", "total": ans.total, "offset": 0, "seconds": round(ans.seconds, 3), "indexed": True,
            "rows": [_row(h.name, h.folder, h.is_folder, h.size, h.mtime) for h in ans.hits]}


# ---------------------------------------------------------------- 보관함으로
def _hold_args(args: dict) -> dict:
    items = args.get("items")
    if not isinstance(items, list) or not items or not all(isinstance(p, str) and p.strip() for p in items):
        raise MenuError("bad_args", "옮길 파일이나 폴더(items)를 골라 주세요.")
    if len(items) > MAX_HOLD:
        raise MenuError("bad_args", f"한 번에 {MAX_HOLD:,}개까지 고를 수 있어요.")
    if not all(os.path.isabs(p) for p in items):
        raise MenuError("bad_args", "경로는 드라이브부터 다 적어 주세요.")
    return {**args, "items": [os.path.normpath(p) for p in items]}


def _judge(settings, items: list[str]):
    from bangju.core import gamecache, usagehold
    from bangju.engine.menu import usage

    games = gamecache.folders()
    j = usagehold.Judge(None, games=games, **usage.judge_facts(settings))
    return [j.verdict(x) for x in usagehold.measure(items, games)]


@menu("search.hold_check", "찾은 것을 보관함으로 옮겨도 되는지 보기", pre=_hold_args, args={"items": "고른 파일·폴더 경로 목록"})
def hold_check(args, ctx):
    """읽기만. usage.hold_check 와 같은 모양 (partial = 폴더가 커서 다 세지 못했다: size 이상)."""
    from bangju.engine.menu import usage

    s = _load()
    vs = _judge(s, args["items"])
    return {"items": [{**usage.verdict_row(v), "partial": v.partial} for v in vs], "missing": [],
            "quarantine": usage.quarantine_places(vs, s), "retention_days": s.retention_days}


@menu("search.hold", "찾은 것을 보관함으로", long=True, changes="files", group="search.hold", pre=_hold_args,
      args={"items": "옮길 파일·폴더 경로 목록", "danger": "'위험'으로 나온 것도 옮기려면 true (아니면 건너뜀)",
            "place": "'gallery' 면 모아 갤러리에서, 'folders' 면 하위 폴더 풀기에서 고른 것 ([기록]에 그 이름으로 남는다)",
            "confirmed": "사람이 확인했으면 true"})
def hold(args, job):
    """영구 삭제가 아니라 보관함으로 옮기기 ([기록]에서 되돌린다). 못 옮기는 것은 다시 확인해서 건너뛴다."""
    from bangju.engine.menu import usage

    s = _load()
    job.progress(0, 0, "옮겨도 되는지 확인하는 중…")
    vs, danger = _judge(s, args["items"]), args.get("danger") is True
    if args.get("place") == "gallery":  # 1.18.0: 모아 갤러리
        return usage.hold_verdicts(None, vs, [], s, danger, job, kind="gallery", title="갤러리에서 지우기", why="모아 갤러리에서 지움")
    if args.get("place") == "folders":  # 1.21.0: 하위 폴더 풀기에서 폴더째 지우기 (방주 창과 모아)
        return usage.hold_verdicts(None, vs, [], s, danger, job, kind="folders", title="폴더 지우기", why="폴더 지우기")
    return usage.hold_verdicts(None, vs, [], s, danger, job, kind="search", title="파일 찾기에서 지우기", why="파일 찾기에서 지움")
