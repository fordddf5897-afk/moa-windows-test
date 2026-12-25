"""[게임 관리] 메뉴.

1.3.0 games.scan(게임 찾기, 읽기만). 1.5.0(로드맵 A 3단계):
- games.scan: 찾은 게임을 games_cache.json 에 적고(세이브 위치·압축 보관이 안 되는 까닭 포함), 방주 창의 게임 찾기도
  이 주문으로 돈다(full: 압축파일 비교·두 벌 찾기까지). extra: 모아의 게임 폴더처럼 더 찾을 곳.
- games.list: 모아 게임 탭용 — 기억한 게임 + 압축 보관된 게임, 실행 중·압축 보관 가능 여부와 까닭, 세이브 위치.
- games.archive / games.unpack: 압축 보관하기·풀기 (파일을 옮기므로 확인 필요). 같은 group 이라 하나씩.
- games.archive_dir: 압축본 폴더 고르기·바꾸기 (처음 압축 보관할 때 손님이 묻고 보낸다).

1.23.0: 모아 안의 [게임 관리]. 방주 창과 같은 core/gamejob.py 를 쓴다.
- games.options·games.folders: 게임 폴더 보기·바꾸기 (방주 창 목록도 같이 바뀐다)
- games.compare: 마지막 게임 찾기(full)로 비교한 것 — 압축파일 ↔ 풀린 폴더, 같은 게임 두 벌
- games.hold_archives: 고른 압축파일을 보관함으로 (번호로만, 옮기기 직전에 풀린 폴더가 그대로인지 다시 본다)
- games.remove_many: 게임 여러 개를 차례대로 보관함으로 (두 벌에서 한쪽을 치울 때는 남길 쪽이 있는지 먼저 본다)
- games.backup: 세이브 백업 · games.trace_names: 레지스트리에서 찾을 이름
"""

from __future__ import annotations

import os
import threading
from datetime import datetime

from bangju.engine import MenuError
from bangju.engine.menu import menu

_last_lock = threading.Lock()
_last: tuple[str, object] | None = None  # (일 번호, ScanResult) — 방주 창이 자기가 맡긴 게임 찾기 결과를 가져간다
_compare = None  # 1.23.0: 마지막으로 비교한 것 (core/gamejob.Compare)
MAX_GAMES = 500  # 한 번에 지우거나 백업할 수 있는 게임 수
PAGE = 400  # games.compare 가 한 번에 주는 압축파일 수


def take_scan_result(job_id: str):
    """방주 창용: 이 일의 게임 찾기 결과(파이썬 객체). 다른 일이면 None."""
    global _last
    with _last_lock:
        if _last and _last[0] == job_id:
            r, _last = _last[1], None
            return r
    return None


def _when(ts: float):
    return datetime.fromtimestamp(ts).isoformat(timespec="seconds") if ts else None


def _settings():
    from bangju.settings import Settings

    return Settings.load()


def _paths(v, name: str) -> list[str]:
    if v is None:
        return []
    if not isinstance(v, list) or not all(isinstance(r, str) for r in v):
        raise MenuError("bad_args", f"{name} 는 폴더 경로 목록이어야 해요.")
    return [r for r in v if r.strip()]


def _scan_args(args: dict) -> dict:
    """시작 전에(화면 스레드) 찾을 폴더를 정한다. 틀리면 바로 답한다."""
    s = _settings()
    roots = args.get("roots")
    roots = list(s.game_folders) if roots is None else _paths(roots, "roots")
    extra = _paths(args.get("extra"), "extra")
    seen, all_roots = set(), []
    for r in roots + extra:
        k = os.path.normcase(os.path.normpath(r))
        if k not in seen:
            seen.add(k)
            all_roots.append(r)
    if not all_roots:
        raise MenuError("bad_args", "게임 폴더가 없어요. 방주 [게임 관리]에서 게임 폴더를 넣어 주세요.")
    return {"roots": all_roots, "skip": list(s.excluded_names), "full": bool(args.get("full"))}


@menu("games.scan", "게임 찾기", long=True, pre=_scan_args,
      args={"roots": "찾을 폴더 목록 (비우면 방주 [게임 관리]의 게임 폴더)",
            "extra": "더 찾을 폴더 목록 (모아의 게임 폴더 등, 1.5.0)",
            "full": "압축파일 비교·같은 게임 두 벌 찾기까지 (방주 창, 1.5.0)"})
def games_scan(args, job):
    global _last
    from bangju.core import gamecache, gamelib, gamemarks

    roots = args["roots"]
    missing = [r for r in roots if not os.path.isdir(r)]
    lib = gamelib.scan_library(
        roots,
        lambda d, g, cur: job.progress(d, 0, f"폴더 {d:,}개 확인 · 게임 {g:,}개 찾음"),
        job.cancelled,
        set(args["skip"]),  # [게임 관리]의 게임 찾기와 같은 건너뛸 이름
        gamemarks.load(),  # 1.5.1: 손으로 정한 '게임이에요 / 아니에요'
    )
    job.check()
    matches, notes, pairs = [], [], []
    if args.get("full"):
        matches, notes = gamelib.match_archives(
            lib, lambda i, n: job.progress(i, max(n, 1), f"압축파일 비교 중… {i:,} / {n:,}"), job.cancelled)
        job.progress(0, 0, "같은 게임 두 벌 찾는 중…")
        pairs = gamelib.find_duplicate_games(lib)
    job.progress(0, 0, "세이브 위치 찾는 중…")
    recs = gamecache.build(lib.games, job.cancelled)
    job.check()
    unsure = [{"path": u.path, "exe": u.exe, "why": u.why} for u in lib.unsure]
    gamecache.save_merged(recs, [r for r in roots if r not in missing], unsure)
    result = gamelib.ScanResult(lib, matches, pairs, notes + lib.errors[:5])
    with _last_lock:
        _last = (job.id, result)
    if args.get("full"):
        from bangju.core import gamejob

        global _compare
        _compare = gamejob.Compare(job.id, result)
    _games_changed(job)
    items = [{
        "name": g.name, "engine": g.engine, "path": g.path, "size": g.size, "files": g.files,
        "last_save": _when(g.last_save), "saves": len(g.saves), "exe": g.exe, "platform": g.platform,
        "steam_appid": g.steam_appid or None,
    } for g in lib.games]
    return {"items": items, "roots": roots, "missing_roots": missing, "errors": lib.errors[:20],
            "unsure_count": len(unsure), "compared": bool(args.get("full"))}


def _games_changed(job) -> None:
    c = getattr(job, "counter", None)
    if c is not None:
        try:
            c.notify_changed_later("games")
        except (AttributeError, RuntimeError):
            pass


# ---------------------------------------------------------------- 목록 (모아 게임 탭)
@menu("games.list", "게임 목록", args={"running": "실행 중인지도 볼지 (기본 예)"})
def games_list(args, ctx):
    """기억한 게임(games_cache.json) + 압축 보관된 게임. 파일을 만지지 않는다."""
    from bangju.core import gamearchive, gamecache, gamelib, gamemarks, winfs

    cache = gamecache.load()
    adir = gamearchive.archive_dir()
    arcs = gamearchive.list_archived([adir] if adir else [])
    arc_by = {winfs.norm(a.path): a for a in arcs if a.path}
    exes = gamecache.running_exes() if args.get("running", True) else None
    checked = exes is not None
    exes = exes or []
    has7 = bool(gamelib.seven_zip())
    out, seen = [], set()

    def running_in(path: str) -> bool:
        return any(winfs.is_under(e, path) for e in exes)

    for r in cache["games"]:
        path = r.get("path", "")
        k = winfs.norm(path)
        if not path or k in seen:
            continue
        a = arc_by.get(k)
        exists = os.path.isdir(path)
        if not exists and a is None:
            continue  # 지웠거나 옮긴 게임
        seen.add(k)
        out.append(_row(r, a, exists, running_in(path) if exists else False, has7))
    for a in arcs:
        k = winfs.norm(a.path)
        if not a.path or k in seen:
            continue
        seen.add(k)
        i = a.info
        r = {"path": a.path, "name": i.get("name", ""), "folder": os.path.basename(a.path.rstrip("\\/")),
             "engine": i.get("engine", ""), "platform": i.get("platform", ""),
             "exe": os.path.join(a.path, i["exe"]) if i.get("exe") else "", "size": i.get("size", 0),
             "files": i.get("files", 0), "mtime": None, "last_save": None, "save_files": 0, "installer": "",
             "steam_appid": "", "steam_managed": False,
             "saves": [{"path": p, "where": "게임 폴더 밖", "how": "압축 보관할 때 적어 둔 위치", "sure": "확실",
                        "size": 0, "files": 0, "mtime": 0, "registry": False} for p in i.get("saves_outside", [])],
             "block": ""}
        exists = os.path.isdir(a.path)
        out.append(_row(r, a, exists, running_in(a.path) if exists else False, has7))
    out.sort(key=lambda r: (r.get("name") or "").lower())
    from bangju.engine.menu.gameinfo import decorate

    info = decorate(out)  # 1.6.0: 작품 정보·표지
    marks = gamemarks.load()
    no = {winfs.norm(p) for p in marks["no"]}  # 1.9.0: 모아에서 '게임이 아니에요'로 정한 것은 바로 빠지게
    unsure = [u for u in cache.get("unsure", []) if winfs.norm(u.get("path", "")) not in seen | no]
    return {"games": out, "info": info, "scanned": cache.get("scanned"), "roots": cache.get("roots", []),
            "unsure": unsure[:500], "unsure_count": len(unsure), "not_games": marks["no"],
            "archive_dir": adir, "archive_free": gamearchive._free(adir) if adir else -1,
            "archive_level": gamearchive.archive_level(), "archive_after": gamearchive.archive_after(),
            "seven_zip": has7, "running_checked": checked}


def _row(r: dict, a, exists: bool, running: bool, has7: bool) -> dict:
    d = dict(r)
    d["running"] = running
    d["archive"] = a.as_dict() if a is not None else None
    d["state"] = ("unpacked" if a is not None else "folder") if exists else "archived"
    why = ""
    if exists:
        if r.get("block"):
            why = r["block"]
        elif running:
            why = "지금 실행 중이에요. 게임을 끈 뒤에 압축 보관할 수 있어요."
        elif not has7:
            why = "7-Zip이 없어서 압축 보관을 할 수 없어요. 7-Zip(7-zip.org)을 설치한 뒤 다시 해 주세요."
    d["can_archive"] = exists and not why
    d["why"] = why
    d["can_unpack"] = a is not None and not exists and has7
    return d


# ---------------------------------------------------------------- 게임이에요 / 게임이 아니에요 (1.5.1)
def _mark_args(args: dict) -> dict:
    path = args.get("path")
    game = args.get("game")
    if not isinstance(path, str) or not os.path.isabs(path):
        raise MenuError("bad_args", "path 는 폴더의 전체 경로여야 해요.")
    if game not in (True, False, None):
        raise MenuError("bad_args", "game 은 true(게임이에요)·false(아니에요)·null(정한 것 지우기)이어야 해요.")
    if game and not os.path.isdir(path):
        raise MenuError("not_found", f"폴더를 찾을 수 없어요: {path}")
    return {"path": os.path.normpath(path), "game": game}


@menu("games.mark", "게임인지 정하기", long=True, pre=_mark_args,
      args={"path": "폴더", "game": "true 게임이에요(목록에 넣기) · false 게임이 아니에요(목록에서 빼기) · null 정한 것 지우기"})
def games_mark(args, job):
    """손으로 정한 것을 기억하고(game_marks.json) 목록을 바로 맞춘다. 파일은 건드리지 않는다."""
    global _last
    from bangju.core import gamearchive, gamecache, gamelib, gamemarks, gamesaves

    path, game = args["path"], args["game"]
    g = None
    if game:
        job.progress(0, 0, "폴더 읽는 중…")
        g = gamelib.game_at(path, job.cancelled)
        job.check()
        if g is None:
            raise MenuError("bad_args", "실행 파일(.exe)이 없는 폴더라서 게임으로 넣을 수 없어요.", "not_game")
        gamecache.put(gamecache.record(g, gamesaves.save_places(g), gamearchive.block_reason(g, check_running=False)))
    elif game is False:
        gamecache.forget(path)
    gamemarks.set_mark(path, game)
    with _last_lock:
        _last = (job.id, g)
    _games_changed(job)
    return {"path": path, "game": game, "name": g.name if g else ""}


# ---------------------------------------------------------------- 압축본 폴더
@menu("games.archive_dir", "압축본 폴더 고르기", args={"path": "압축본을 둘 폴더 (전체 경로)"})
def games_archive_dir(args, ctx):
    from bangju.core import gamearchive

    p = args.get("path")
    if not isinstance(p, str):
        raise MenuError("bad_args", "path 는 폴더 경로여야 해요.")
    try:
        return {"archive_dir": gamearchive.set_archive_dir(p)}
    except gamearchive.Refused as e:
        raise MenuError("bad_args", e.message, e.code) from None


# ---------------------------------------------------------------- 압축 보관·풀기
_CODES = {"bad_args": "bad_args", "not_game": "not_found", "blocked": "bad_args", "running": "bad_args",
          "no_7zip": "failed", "no_space": "failed", "exists": "failed", "failed": "failed"}


def _refused(e) -> MenuError:
    if e.code == "cancelled":
        from bangju.engine.jobs import Cancelled

        return Cancelled()
    return MenuError(_CODES.get(e.code, "failed"), e.message, e.code)


def _archive_args(args: dict) -> dict:
    path = args.get("path")
    if not isinstance(path, str) or not path.strip():
        raise MenuError("bad_args", "path 는 게임 폴더 경로여야 해요.")
    if not os.path.isdir(path):
        raise MenuError("not_found", f"게임 폴더를 찾을 수 없어요: {path}")
    dest = args.get("dest")
    if dest is not None and (not isinstance(dest, str) or not os.path.isabs(dest)):
        raise MenuError("bad_args", "dest 는 압축본 폴더의 전체 경로여야 해요.")
    from bangju.core import gamearchive

    after = args.get("after")
    if after is not None and after not in gamearchive.AFTER:
        raise MenuError("bad_args", "after 는 hold(보관함)나 bin(휴지통)이어야 해요.")
    if not dest and not gamearchive.archive_dir():
        raise MenuError("bad_args", "압축본을 둘 폴더를 먼저 골라 주세요.", "no_dir")
    return {**args, "path": os.path.normpath(path), "dest": os.path.normpath(dest) if dest else "",
            "backup_saves": args.get("backup_saves", True) is not False,
            "after": after or gamearchive.archive_after()}


def _journal():
    from bangju.core.journal import Journal
    from bangju.paths import app_data_dir

    return Journal(str(app_data_dir() / "journal.db"), _settings().quarantine_name)


def _backup_dir() -> str:
    s = _settings()
    if s.save_backup_dir:
        return s.save_backup_dir
    from bangju.core import gamesaves

    return os.path.join(gamesaves.documents_dir(), "방주 정리기 세이브 보관함")


@menu("games.archive", "게임 압축 보관", long=True, changes="files", group="games", pre=_archive_args,
      args={"path": "게임 폴더", "dest": "압축본 폴더 (처음에 한 번, 비우면 기억한 곳)",
            "backup_saves": "세이브 백업 zip 도 만들지 (기본 예)",
            "after": "압축이 끝난 뒤 원래 폴더: hold 보관함 · bin 바로 휴지통 (비우면 지난번에 고른 것, 1.5.1)"})
def games_archive(args, job):
    from bangju.core import gamearchive, gamelib

    if args["dest"]:
        try:
            gamearchive.set_archive_dir(args["dest"])
        except gamearchive.Refused as e:
            raise _refused(e) from None
    dest = gamearchive.archive_dir()
    job.progress(0, 100, "게임 폴더 읽는 중…")
    g = gamelib.game_at(args["path"], job.cancelled)
    job.check()
    if g is None:
        raise MenuError("not_found", "게임 폴더로 보이지 않아요 (실행 파일이 없어요).", "not_game")
    try:
        res = gamearchive.archive_game(
            g, dest, open_journal=_journal, level=gamearchive.archive_level(),
            backup_dir=_backup_dir() if args["backup_saves"] else None,
            progress=lambda d, t, s: job.progress(d, t, s), cancel=job.cancelled)
        gamearchive.set_archive_after(args["after"])
        res.update(after=args["after"], binned=False, bin_why="")
        if args["after"] == "bin" and res.get("moved"):
            from bangju.engine.menu.history import _com_thread

            job.progress(100, 100, f"원래 폴더를 휴지통으로 보내는 중 · {res['name']}")
            try:
                with _com_thread():
                    res.update(gamearchive.send_to_bin(res["batch"], _journal))
            except Exception as e:  # noqa: BLE001 — 압축 보관은 이미 끝났다: 원래 폴더는 보관함에 남는다
                res["bin_why"] = f"휴지통으로 보내지 못했어요 ({e})"
    except gamearchive.Refused as e:
        raise _refused(e) from None
    finally:
        _games_changed(job)
    return res


def _unpack_args(args: dict) -> dict:
    arc = args.get("archive")
    if not isinstance(arc, str) or not arc.lower().endswith(".7z"):
        raise MenuError("bad_args", "archive 는 압축본(.7z) 경로여야 해요.")
    if not os.path.isfile(arc):
        raise MenuError("not_found", f"압축본을 찾을 수 없어요: {arc}")
    target = args.get("target")
    if target is not None and (not isinstance(target, str) or not os.path.isabs(target)):
        raise MenuError("bad_args", "target 은 풀 자리의 전체 경로여야 해요.")
    if not target and args.get("other_name"):
        # 같은 이름 폴더가 있을 때 '다른 이름으로 풀기': 원래 위치 옆에 '이름 (2)' 처럼
        from bangju.core import gamearchive

        info = gamearchive.read_info(gamearchive.info_path(arc)) or {}
        if info.get("path"):
            target = gamearchive.other_folder_name(info["path"])
    return {**args, "archive": os.path.normpath(arc), "target": os.path.normpath(target) if target else ""}


def _icons_again(path: str) -> None:
    """1.7.0: 압축을 풀면 폴더의 '그림 있음' 표시가 빠지므로 다시 켠다. 실패해도 풀기는 된 것이다."""
    from bangju.engine.menu.gameinfo import _icons_after

    try:
        _icons_after([path])
    except (OSError, ValueError):
        pass


@menu("games.unpack", "게임 풀기", long=True, changes="files", group="games", pre=_unpack_args,
      args={"archive": "압축본(.7z)", "target": "압축을 풀 위치 (비우면 원래 위치, 같은 이름이 있으면 reason exists)",
            "other_name": "true 면 원래 위치 옆에 다른 이름으로 ('이름 (2)')"})
def games_unpack(args, job):
    from bangju.core import gamearchive

    try:
        out = gamearchive.unpack(args["archive"], target=args["target"] or None,
                                 progress=lambda d, t, s: job.progress(d, t, s), cancel=job.cancelled)
        _icons_again(out["path"])
        return out
    except gamearchive.Refused as e:
        raise _refused(e) from None
    finally:
        _games_changed(job)


# ---------------------------------------------------------------- 게임 지우기 (1.9.0, 모아의 '컴퓨터에서 지우기')
def _known(path: str):
    """방주가 아는 게임인지: (기억한 게임 줄, 압축본). 모르는 폴더는 이 주문으로 옮기지 않는다."""
    from bangju.core import gamearchive, gamecache, winfs

    k = winfs.norm(path)
    rec = next((r for r in gamecache.load()["games"] if winfs.norm(r.get("path", "")) == k), None)
    adir = gamearchive.archive_dir()
    arc = gamearchive.find_for_folder(path, [adir] if adir else [])
    return rec, arc


def _remove_block(path: str, items: list | None = None, now: list | None = None) -> dict | None:
    """폴더를 보관함으로 옮기면 안 되는 까닭: steam · epic · installed(제거 프로그램으로 지워야 함) · running.
    items · now: 읽어 둔 설치 목록과 켜져 있는 프로그램 (게임 여러 개를 볼 때)."""
    from bangju.core import gamearchive, gamecache, gameremove, programs, winfs
    from bangju.engine.menu.programs import _reader

    rec, _arc = _known(path)
    rec = rec or {}
    if rec.get("steam_managed"):
        return {"reason": "steam", "appid": rec.get("steam_appid", ""),
                "text": "Steam이 설치한 게임이에요. 폴더만 옮기면 Steam은 아직 설치된 줄 알아서, Steam에서 지워야 해요."}
    if os.path.isdir(os.path.join(path, ".egstore")):
        return {"reason": "epic", "text": "Epic이 설치한 게임이에요. Epic Games에서 지워야 기록이 맞아요."}
    p = gameremove.installed_program(path, programs.read_programs(_reader()) if items is None else items,
                                     [r.get("path", "") for r in gamecache.load()["games"]])
    if p is not None:
        return {"reason": "installed", "key": p.key, "name": p.name,
                "text": f"설치한 게임이에요. 폴더만 옮기면 레지스트리·시작 메뉴가 남아서, 제거 프로그램('{p.name}')으로 지우는 게 좋아요."}
    if winfs.under_any(path, [d for d in programs.Env.current().program_files if d]):
        return {"reason": "installed", "key": "", "name": "",
                "text": "Program Files에 설치된 게임이에요. 방주 창 [프로그램 지우기]에서 지워 주세요."}
    run = gamearchive._running_in(path) if now is None else gamearchive._running_in(path, now)
    if run:
        return {"reason": "running",
                "text": f"지금 실행 중이에요({', '.join(sorted(set(run))[:3])}). 게임을 끈 뒤에 해 주세요."}
    return None


def _game_path(args: dict) -> dict:
    path = args.get("path")
    if not isinstance(path, str) or not os.path.isabs(path):
        raise MenuError("bad_args", "path 는 게임 폴더의 전체 경로여야 해요.")
    return {**args, "path": os.path.normpath(path)}


def _paths_arg(args: dict, key: str = "paths") -> list[str]:
    ps = args.get(key)
    if not isinstance(ps, list) or not ps or not all(isinstance(p, str) and os.path.isabs(p) for p in ps):
        raise MenuError("bad_args", f"{key} 는 게임 폴더의 전체 경로 목록이어야 해요.")
    if len(ps) > MAX_GAMES:
        raise MenuError("bad_args", f"한 번에 {MAX_GAMES:,}개까지 할 수 있어요.", "too_many")
    return list({os.path.normcase(os.path.normpath(p)): os.path.normpath(p) for p in ps}.values())


def _info_args(args: dict) -> dict:
    return {"paths": _paths_arg(args)} if args.get("paths") is not None else _game_path(args)


@menu("games.remove_info", "게임을 지우면 무엇이 옮겨지는지 보기", pre=_info_args,
      args={"path": "게임 폴더", "paths": "여러 개를 한꺼번에 볼 때 (1.23.0, 답은 items)"})
def games_remove_info(args, ctx):
    """읽기만. block 이 있으면 폴더를 옮기지 말고 그 길로 (Steam·Epic·제거 프로그램)."""
    from bangju.core import gamearchive, gamelib, gameremove

    if "paths" in args:
        from bangju.core import programs
        from bangju.engine.menu.programs import _reader

        installed, links, now = programs.read_programs(_reader()), gamelib.read_shortcuts(gameremove.shortcut_dirs()), gamearchive.running()
        out = []
        for p in args["paths"]:
            rec, arc = _known(p)
            there = os.path.isdir(p)
            block = {"reason": "unknown", "text": "방주가 모르는 게임 폴더예요. [게임 찾기]를 한 뒤에 다시 해 주세요."} \
                if rec is None and arc is None else _remove_block(p, installed, now) if there else \
                {"reason": "gone", "text": "게임 폴더가 없어요."}
            out.append({"path": p, "name": (rec or {}).get("name") or (arc.info.get("name", "") if arc else "") or os.path.basename(p),
                        "size": (rec or {}).get("size", 0), "save_files": (rec or {}).get("save_files", 0), "block": block,
                        "installer": (rec or {}).get("installer", ""), "archive": arc.archive if arc is not None else "",
                        "shortcuts": len(gamelib.find_shortcuts(p, [], read=links))})
        return {"items": out, "backup_dir": _backup_dir()}
    path = args["path"]
    rec, arc = _known(path)
    if rec is None and arc is None:
        raise MenuError("not_found", "방주가 모르는 게임 폴더예요. [게임 찾기]를 한 뒤에 다시 해 주세요.", "not_game")
    exists = os.path.isdir(path)
    return {"path": path, "exists": exists, "block": _remove_block(path) if exists else None,
            "shortcuts": gamelib.find_shortcuts(path, gameremove.shortcut_dirs()), "backup_dir": _backup_dir(),
            "archive": arc.archive if arc is not None else "",
            "archive_size": arc.as_dict()["archive_size"] if arc is not None else 0}


def _remove_args(args: dict) -> dict:
    args = _game_path(args)
    what = args.get("what") or "folder"
    if what not in ("folder", "archive", "both"):
        raise MenuError("bad_args", "what 은 folder(게임 폴더)·archive(압축본)·both(둘 다) 중 하나여야 해요.")
    return {"path": args["path"], "what": what, "backup": args.get("backup", True) is not False,
            "shortcuts": args.get("shortcuts", True) is not False}


@menu("games.remove", "게임 지우기 (보관함으로)", long=True, changes="files", group="games", cancel=False,
      pre=_remove_args,
      args={"path": "게임 폴더 (방주가 아는 게임만)", "what": "folder 게임 폴더 · archive 압축본 · both 둘 다 (비우면 folder)",
            "backup": "세이브를 먼저 백업할지 (기본 예)", "shortcuts": "바탕화면·시작 메뉴 바로가기도 같이 (기본 예)",
            "confirmed": "사람이 확인했으면 true"})
def games_remove(args, job):
    """방주 창 [게임 관리]의 [지우기]와 같은 주방 함수. 보관함으로 옮길 뿐이라 [기록]에서 되돌린다."""
    from bangju.core import actlog, gamearchive, gamelib, gameremove

    path, what = args["path"], args["what"]
    rec, arc = _known(path)
    if rec is None and arc is None:
        raise MenuError("not_found", "방주가 모르는 게임 폴더예요. [게임 찾기]를 한 뒤에 다시 해 주세요.", "not_game")
    name = (rec or {}).get("name") or (arc.info.get("name") if arc is not None else "") or os.path.basename(path)
    if what != "folder" and arc is None:
        raise MenuError("not_found", "이 게임의 압축본을 찾지 못했어요.", "no_archive")
    shortcuts = gamelib.find_shortcuts(path, gameremove.shortcut_dirs()) if args["shortcuts"] else []
    extra = [arc.archive, gamearchive.info_path(arc.archive)] if what != "folder" else []
    try:
        if what == "archive":
            if os.path.isdir(path):
                shortcuts = []  # 풀어 둔 게임은 남으니 바로가기도 그대로
            job.progress(0, 0, "압축본을 보관함으로 옮기는 중…")
            out = gameremove.remove_archive(extra[0], extra[1], name, _journal, shortcuts)
        else:
            if not os.path.isdir(path):
                raise MenuError("not_found", f"게임 폴더를 찾을 수 없어요: {path}")
            block = _remove_block(path)
            if block:
                raise MenuError("bad_args", block["text"], block["reason"])
            job.progress(0, 0, "게임 폴더 읽는 중…")
            g = gamelib.game_at(path)
            if g is None:
                raise MenuError("not_found", "게임 폴더로 보이지 않아요 (실행 파일이 없어요).", "not_game")
            why = _hold_block([path]).get(path, "")  # 1.23.0: 옮기면 안 되는 곳은 다른 화면과 같은 판단으로
            if why:
                raise MenuError("bad_args", why, "blocked")
            job.progress(0, 0, "세이브를 백업하고 보관함으로 옮기는 중…" if args["backup"] else "보관함으로 옮기는 중…")
            out = gameremove.remove_game(g, _journal, _backup_dir() if args["backup"] else None, shortcuts, extra)
    finally:
        _games_changed(job)
    res = out["res"]
    main = extra[0] if what == "archive" else path
    moved = res.ok > 0 and main not in {p for p, _w in res.failed}
    actlog.write(f"(계산대) 게임 지우기({what}): {res.ok}개 옮김, 실패 {len(res.failed)}개 "
                 + "; ".join(f"{p} ({w})" for p, w in res.failed[:5]))
    return {"path": path, "name": name, "what": what, "moved": moved, "ok": res.ok, "bytes": res.bytes,
            "batch": out["batch"], "saves_zip": out["zip"] or "", "saves": out["saves"],
            "failed": [{"path": p, "why": w} for p, w in res.failed[:50]], "failed_count": len(res.failed)}


# ---------------------------------------------------------------- 1.23.0: 모아 안의 [게임 관리]
def _hold_block(paths: list[str]) -> dict[str, str]:
    """옮기면 안 되는 곳 {경로: 이유} — 방주의 다른 화면과 같은 판단 (core/usagehold)."""
    from bangju.core import gamecache, usagehold, winfs
    from bangju.engine.menu import usage

    j = usagehold.Judge(None, games=gamecache.folders(), **usage.judge_facts(_settings()))
    return {p: why for p in paths if (why := j.block(p, os.path.isdir(winfs.long_path(p))))}


def _options() -> dict:
    s = _settings()
    c = _compare
    return {"folders": [{"path": p, "there": os.path.isdir(p)} for p in s.game_folders], "backup_dir": _backup_dir(),
            "compare": c.scan if c is not None else ""}


@menu("games.options", "게임 관리: 게임 폴더")
def games_options(args, ctx):
    """{folders: [{path, there}], backup_dir: 세이브 백업을 두는 곳, compare: 비교해 둔 것의 번호 ("" = 없음)}."""
    return _options()


def _folders_args(args: dict) -> dict:
    ps = args.get("folders")
    if not isinstance(ps, list) or len(ps) > 200 or not all(isinstance(p, str) and os.path.isabs(p) for p in ps):
        raise MenuError("bad_args", "folders 는 폴더의 전체 경로 목록이어야 해요.")
    return {"folders": list({os.path.normcase(os.path.normpath(p)): os.path.normpath(p) for p in ps}.values())}


@menu("games.folders", "게임 폴더 정하기", main=True, pre=_folders_args, args={"folders": "게임을 모아 둔 폴더 모두 (지금 것을 통째로 바꾼다)"})
def games_folders(args, ctx):
    """방주 설정만 바뀐다 (폴더와 게임은 그대로). 답은 games.options."""
    from bangju.engine.menu import usage

    s = usage._settings()
    s.game_folders = args["folders"]
    s.save()
    tab = getattr(getattr(ctx.counter, "window", None), "games", None)
    if tab is not None:
        try:
            tab.show_folders()
        except RuntimeError:  # 지워진 창
            pass
    return _options()


def _compare_args(args: dict) -> dict:
    offset = args.get("offset", 0)
    if type(offset) is not int or offset < 0:
        raise MenuError("bad_args", "offset 은 0 이상의 숫자예요.")
    return {"offset": offset, "scan": args.get("scan")}


@menu("games.compare", "압축파일 비교와 두 벌 있는 게임 보기", pre=_compare_args,
      args={"offset": "압축파일을 여기부터 (앞의 답이 준 next)", "scan": "이어서 받을 때: 앞의 답이 준 scan"})
def games_compare(args, ctx):
    """마지막 게임 찾기(full)의 결과. 파일을 만지지 않는다. {scan: "" = 아직 안 함, when, notes, total,
    archives: [{n, path, size, mtime, status(full·almost·partial·none), matched, total, percent, folder, game, engine, note, encoding, missing}],
    next: 다음에 받을 자리 (0 = 끝), pairs: [{n, similarity, same, changed, only_a, only_b, examples, sides: [{path, name, size, last_save, exe}]}]}."""
    from bangju.core import gamejob

    c = _compare
    if c is None:
        return {"scan": "", "when": None, "notes": [], "total": 0, "archives": [], "next": 0, "pairs": []}
    if args["offset"] and args["scan"] != c.scan:
        raise MenuError("bad_args", "그 사이 다시 찾았어요. 처음부터 다시 받아 주세요.", "stale")
    rows = c.archives()
    at = args["offset"]
    out = [{"n": n, "path": m.archive.path, "size": m.archive.size, "mtime": _when(m.archive.mtime), "status": m.status,
            "matched": m.matched_files, "total": m.total_files, "percent": int(m.coverage * 1000) / 10,  # 99.95%가 100%로 보이지 않게 내림
            "folder": m.folder or "", "game": m.game, "engine": m.engine, "note": m.note or "",
            "encoding": gamejob.ENCODING.get(m.encoding or "", ""), "missing": m.missing[:15]} for n, m in rows[at:at + PAGE]]
    side = lambda g: {"path": g.path, "name": g.name, "folder": g.folder_name, "size": g.size, "last_save": _when(g.last_save),  # noqa: E731
                      "exe": g.exe or ""}
    pairs = [] if at else [{"n": n, "similarity": p.similarity, "same": p.same, "changed": p.changed, "only_a": p.only_a, "only_b": p.only_b,
                            "examples": p.examples[:10], "sides": [side(p.a), side(p.b)]} for n, p in c.twins()]
    return {"scan": c.scan, "when": c.when, "notes": c.notes[:10], "total": len(rows), "archives": out,
            "next": at + PAGE if at + PAGE < len(rows) else 0, "pairs": pairs}


def _hold_archives_args(args: dict) -> dict:
    ids = args.get("items")
    if not isinstance(ids, list) or not ids or not all(type(i) is int for i in ids):
        raise MenuError("bad_args", "고른 압축파일의 번호(items)를 보내 주세요.")
    c = _compare
    if c is None or args.get("scan") != c.scan:
        raise MenuError("bad_args", "그 사이 다시 찾았거나 방주가 꺼졌다 켜졌어요. 목록을 새로 보고 골라 주세요.", "stale")
    picked = [c.find(i) for i in dict.fromkeys(ids)]
    if None in picked:
        raise MenuError("bad_args", "목록에 없는 번호예요.")
    return {**args, "picked": picked}


@menu("games.hold_archives", "압축파일을 보관함으로", long=True, changes="files", group="games", pre=_hold_archives_args,
      args={"scan": "어느 비교의 목록인지 (games.compare 의 scan)", "items": "고른 압축파일의 번호",
            "danger": "'일부만 풀림'·'풀린 폴더 없음'도 옮기려면 true (아니면 건너뜀)", "confirmed": "사람이 확인했으면 true"})
def games_hold_archives(args, job):
    """풀린 폴더는 그대로 두고 압축파일만 옮긴다 ([기록]에서 되돌린다). {batch, ok, bytes, asked, failed, failed_count}."""
    from bangju.core import actlog, gamejob

    picked = args["picked"]
    stay = [] if args.get("danger") else [(m.archive.path, f"{gamejob.STATUS_TEXT[m.status]} — 압축파일에만 있는 것일 수 있어요")
                                          for m in picked if m.status in ("partial", "none")]
    skip = {p for p, _w in stay}
    todo = [m for m in picked if m.archive.path not in skip]
    go, more = gamejob.check_archives(todo, job.cancelled, lambda i: job.progress(i, len(todo), f"풀린 폴더가 그대로인지 확인하는 중… {i:,} / {len(todo):,}"),
                                      _hold_block)
    stay += more
    if not go:
        raise MenuError("bad_args", "옮길 수 있는 압축파일이 없어요. " + stay[0][1], "blocked")
    j = _journal()
    try:
        batch, r = j.move_files("games", "압축파일 지우기", gamejob.archive_items(go),
                                lambda d, t: job.progress(d, t, f"보관함으로 옮기는 중… {d:,} / {t:,}"), job.cancelled)
    finally:
        j.close()
    if r.failed:
        actlog.write(f"(계산대) 압축파일 지우기: {len(go)}개 중 {r.ok}개, 실패 {len(r.failed)}개 "
                     + "; ".join(f"{p} ({w})" for p, w in r.failed[:5]))
    return {"batch": batch if r.ok else "", "ok": r.ok, "bytes": r.bytes, "asked": len(picked),
            "failed": [{"path": p, "why": w} for p, w in [*r.failed, *stay][:200]], "failed_count": len(r.failed) + len(stay)}


def _many_args(args: dict) -> dict:
    items = args.get("items")
    if not isinstance(items, list) or not items or not all(isinstance(x, dict) for x in items):
        raise MenuError("bad_args", "items 는 [{path, keep}] 목록이어야 해요.")
    _paths_arg({"paths": [x.get("path") for x in items]})
    out = {}
    for x in items:
        keep = x.get("keep")
        if keep is not None and (not isinstance(keep, str) or not os.path.isabs(keep)):
            raise MenuError("bad_args", "keep 은 남길 쪽 게임 폴더의 전체 경로여야 해요.")
        p = os.path.normpath(x["path"])
        out.setdefault(os.path.normcase(p), (p, []))[1].extend([os.path.normpath(keep)] if keep else [])
    return {"items": list(out.values()), "backup": args.get("backup", True) is not False, "shortcuts": args.get("shortcuts", True) is not False}


@menu("games.remove_many", "게임 여러 개 지우기 (보관함으로)", long=True, changes="files", group="games", pre=_many_args,
      args={"items": "[{path: 게임 폴더 (방주가 아는 게임만), keep: 같은 게임 두 벌에서 한쪽을 지울 때 남길 쪽}]",
            "backup": "세이브를 먼저 백업할지 (기본 예)", "shortcuts": "바탕화면·시작 메뉴 바로가기도 같이 (기본 예)",
            "confirmed": "사람이 확인했으면 true"})
def games_remove_many(args, job):
    """하나씩 차례로 (게임마다 [기록]에 따로 남는다). 중지하면 하던 게임까지만. 안 되는 게임은 이유를 적고 건너뛴다.
    {batches, ok, bytes, saves, backup_dir, asked, failed, failed_count, stopped, moved: 옮긴 게임 폴더들}."""
    from bangju.core import actlog, gamejob, gamelib, gameremove, programs
    from bangju.engine.menu.programs import _reader

    todo = args["items"]
    going = [p for p, _k in todo]
    job.progress(0, len(todo), "지워도 되는 게임인지 보는 중…")
    installed = programs.read_programs(_reader())
    links = gamelib.read_shortcuts(gameremove.shortcut_dirs()) if args["shortcuts"] else []
    out = {"batches": [], "ok": 0, "bytes": 0, "saves": 0, "backup_dir": _backup_dir(), "asked": len(todo), "stopped": False, "moved": []}
    failed: list[tuple[str, str]] = []
    try:
        for i, (path, keeps) in enumerate(todo):
            if job.cancelled():
                out["stopped"] = True
                break
            rec, arc = _known(path)
            name = (rec or {}).get("name") or os.path.basename(path)
            job.progress(i, len(todo), f"보관함으로 옮기는 중… {i + 1:,} / {len(todo):,} · {name}")
            why = ""
            if rec is None and arc is None:
                why = "방주가 모르는 게임 폴더예요"
            elif not os.path.isdir(path):
                why = "게임 폴더가 이미 없어요"
            else:
                block = _remove_block(path, installed)
                why = block["text"] if block else next((w for k in keeps if (w := gamejob.other_side(path, k, going))), "") \
                    or _hold_block([path]).get(path, "")
            g = None if why else gamelib.game_at(path)
            if g is None:
                failed.append((path, why or "게임 폴더로 보이지 않아요 (실행 파일이 없어요)"))
                continue
            try:
                one = gameremove.remove_game(g, _journal, _backup_dir() if args["backup"] else None, gamelib.find_shortcuts(path, [], read=links))
            except OSError as e:  # 세이브 백업을 못 했다 → 게임은 옮기지 않았다
                failed.append((path, f"세이브를 백업하지 못해서 그대로 뒀어요 ({e})"))
                continue
            res = one["res"]
            failed += res.failed
            out["saves"] += one["saves"] or 0
            if res.ok:
                out["batches"].append(one["batch"])
            if path not in {p for p, _w in res.failed}:
                out["ok"] += 1
                out["bytes"] += g.size
                out["moved"].append(path)
    finally:
        _games_changed(job)
    actlog.write(f"(계산대) 게임 여러 개 지우기: {len(todo)}개 중 {out['ok']}개, 못 옮긴 것 {len(failed)}개 "
                 + "; ".join(f"{p} ({w})" for p, w in failed[:5]))
    return {**out, "failed": [{"path": p, "why": w} for p, w in failed[:200]], "failed_count": len(failed)}


@menu("games.backup", "게임 세이브 백업", long=True, changes="files", group="games.backup",
      pre=lambda args: {"paths": _paths_arg(args)},
      args={"paths": "게임 폴더 목록 (방주가 아는 게임만)", "confirmed": "사람이 눌렀으면 true"})
def games_backup(args, job):
    """세이브를 zip 으로 묶어 둔다 (원래 세이브는 그대로). {dir, items: [{path, name, zip: "" = 세이브 없음, saves, why}]}."""
    from bangju.core import gamelib

    out = []
    for i, p in enumerate(args["paths"]):
        job.check()
        job.progress(i, len(args["paths"]), f"세이브를 백업하는 중… {i + 1:,} / {len(args['paths']):,}")
        rec, _arc = _known(p)
        g = gamelib.game_at(p, job.cancelled) if rec is not None and os.path.isdir(p) else None
        name = g.name if g is not None else (rec or {}).get("name") or os.path.basename(p)
        if g is None:
            out.append({"path": p, "name": name, "zip": "", "saves": 0, "why": "방주가 아는 게임 폴더가 아니에요"})
            continue
        try:
            z, n = gamelib.backup_saves(g, _backup_dir())
            out.append({"path": p, "name": name, "zip": z or "", "saves": n, "why": "" if z else "세이브를 찾지 못했어요"})
        except OSError as e:
            out.append({"path": p, "name": name, "zip": "", "saves": 0, "why": f"백업하지 못했어요: {e}"})
    return {"dir": _backup_dir(), "items": out}


@menu("games.trace_names", "레지스트리에서 찾을 게임 이름", pre=_game_path, args={"path": "게임 폴더"})
def games_trace_names(args, ctx):
    """programs.traces 에 그대로 보낼 것 {names, publishers, folders}."""
    from bangju.core import gamejob

    rec, arc = _known(args["path"])
    if rec is None and arc is None:
        raise MenuError("not_found", "방주가 모르는 게임 폴더예요. [게임 찾기]를 한 뒤에 다시 해 주세요.", "not_game")
    name = (rec or {}).get("name") or arc.info.get("name", "")
    names, pubs, folders = gamejob.trace_names(args["path"], name)
    return {"names": list(dict.fromkeys(n for n in names if n)), "publishers": [p for p in pubs if p], "folders": folders}
