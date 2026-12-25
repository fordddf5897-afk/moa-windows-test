"""1.6.0 [게임 관리] 인터넷에서 게임 정보 찾기 (core/gameinfo.py) — 방주 창과 모아가 같은 주문을 쓴다.

- games.info.setup: 켜고 끄기·성인 작품·표지 (사람이 확인한 뒤에만 — confirmed)
- games.info.find: 아직 정보가 없는 게임 찾기 (긴 일, 천천히)
- games.info.search: 한 게임의 후보 다시 찾기 (사람이 적은 제목으로)
- games.info.set: 이 작품으로 정하기 (번호·주소·후보) / 맞아요(ok) / 아니에요(clear)
- games.info.cover: 내 그림을 표지로
- games.icons.sync (1.7.0): 표지를 윈도우 탐색기 폴더 그림으로 / 원래대로 (core/foldericon.py, 사람이 켠 뒤에만)
정보는 방주 데이터 폴더에만 적고, 게임 파일은 건드리지 않는다.
"""

from __future__ import annotations

import os

from bangju.engine import MenuError
from bangju.engine.menu import menu

OFF = "인터넷에서 게임 정보 찾기가 꺼져 있어요. 먼저 켜 주세요."


def _changed(job) -> None:
    from bangju.engine.menu.games import _games_changed

    _games_changed(job)


def _records() -> list[dict]:
    """기억한 게임 + 압축 보관한 게임 (목록과 같은 것)."""
    from bangju.engine.menu.games import games_list

    return games_list({"running": False}, None)["games"]


def _icons_after(paths: list[str] | None, job=None) -> dict | None:
    """폴더 그림을 켜 둔 사람: 표지가 바뀐 게임의 폴더 그림도 맞춘다. 꺼져 있으면 아무것도 안 한다."""
    from bangju.core import foldericon, gameinfo, winfs
    from bangju.settings import Settings

    if not gameinfo.options().get("folder"):
        return None
    return foldericon.sync(_records(), True, only=None if paths is None else {winfs.norm(p) for p in paths},
                           protected=Settings.load().protected_folders,
                           progress=(lambda d, t, s: job.progress(d, t, s)) if job else (lambda d, t, s: None),
                           cancel=job.cancelled if job else (lambda: False))


def _need_on() -> dict:
    from bangju.core import gameinfo

    opt = gameinfo.options()
    if not opt["on"]:
        raise MenuError("bad_args", OFF, "net_off")
    return opt


def _path_arg(args: dict) -> str:
    p = args.get("path")
    if not isinstance(p, str) or not os.path.isabs(p):
        raise MenuError("bad_args", "path 는 게임 폴더의 전체 경로여야 해요.")
    return os.path.normpath(p)


@menu("games.info.setup", "게임 정보 찾기 켜고 끄기", changes="system",
      args={"on": "켜기/끄기", "adult": "성인 작품 정보도 받기 (19세 이상인 사람만)", "cover": "표지 그림도 받기",
            "folder": "표지를 탐색기 폴더 그림으로도 (바꾼 뒤 games.icons.sync 를 보낸다)"})
def info_setup(args, ctx):
    from bangju.core import gameinfo

    for k in ("on", "adult", "cover", "folder"):
        if args.get(k) is not None and not isinstance(args[k], bool):
            raise MenuError("bad_args", f"{k} 는 true·false 여야 해요.")
    out = gameinfo.set_options(on=args.get("on"), adult=args.get("adult"), cover=args.get("cover"), folder=args.get("folder"))
    _changed(ctx)
    return out


@menu("games.icons.sync", "탐색기 폴더 그림을 표지로", long=True, group="gameinfo", changes="files",
      args={"on": "true 표지로 / false 원래대로"})
def icons_sync(args, job):
    from bangju.core import foldericon, gameinfo
    from bangju.settings import Settings

    on = args.get("on")
    if not isinstance(on, bool):
        raise MenuError("bad_args", "on 은 true·false 여야 해요.")
    gameinfo.set_options(folder=on)
    out = foldericon.sync(_records(), on, protected=Settings.load().protected_folders,
                          progress=lambda d, t, s: job.progress(d, t, s), cancel=job.cancelled)
    _changed(job)
    return out


def _find_args(args: dict) -> dict:
    _need_on()
    paths = args.get("paths")
    if paths is not None and (not isinstance(paths, list) or not all(isinstance(p, str) for p in paths)):
        raise MenuError("bad_args", "paths 는 게임 폴더 목록이어야 해요.")
    return {"paths": paths, "again": bool(args.get("again"))}


@menu("games.info.find", "인터넷에서 게임 정보 찾기", long=True, group="gameinfo", net=True, pre=_find_args,
      args={"paths": "이 게임들만 (비우면 정보가 없는 것 모두)", "again": "전에 못 찾은 것도 다시"})
def info_find(args, job):
    from bangju.core import gameinfo, winfs

    recs = _records()
    if args.get("paths") is not None:
        want = {winfs.norm(p) for p in args["paths"]}
        recs = [r for r in recs if winfs.norm(r["path"]) in want]
    def progress(done, total, text):
        job.progress(done, total, text)
        if done and done % 10 == 0:
            _changed(job)  # 오래 걸리니 찾은 만큼 먼저 보이게

    out = gameinfo.find_many(recs, again=args.get("again") or args.get("paths") is not None, client=_client(job),
                             progress=progress, cancel=job.cancelled)
    if not job.cancelled():
        out["icons"] = _icons_after(None, job)
    _changed(job)
    if out["offline"]:
        raise MenuError("failed", "인터넷에 연결하지 못했어요. 그때까지 찾은 것은 저장했어요.\n" + out["offline"], "offline")
    return out


_test_client = None  # 시험에서 가짜 창구로 바꿔 끼운다


def _client(job):
    from bangju.core import gameinfo

    if _test_client is not None:
        return _test_client
    return gameinfo.Client(adult=gameinfo.options()["adult"], cancel=job.cancelled)


def _search_args(args: dict) -> dict:
    _need_on()
    q = args.get("q")
    if q is not None and (not isinstance(q, str) or len(q) > 200):
        raise MenuError("bad_args", "q 는 찾을 제목이에요 (200자까지).")
    return {"path": _path_arg(args), "q": (q or "").strip()}


@menu("games.info.search", "게임 정보 후보 찾기", long=True, group="gameinfo", net=True, pre=_search_args,
      args={"path": "게임 폴더", "q": "찾을 제목 (비우면 게임에 남아 있는 제목들로)"})
def info_search(args, job):
    from bangju.core import gameinfo

    rec = next((r for r in _records() if gameinfo.key_of(r["path"]) == gameinfo.key_of(args["path"])), None)
    if rec is None:
        raise MenuError("not_found", "목록에 없는 게임이에요. [게임 찾기]를 먼저 해 주세요.")
    c = _client(job)
    q = args["q"]
    job.progress(0, 0, "후보를 찾는 중…")
    try:
        ref = gameinfo.parse_ref(q) if q else None
        if ref:
            w = gameinfo.fetch_work(c, *ref)
            found = [{**w, "score": 1.0}] if w else []
        elif q:
            lang = gameinfo.lang_of(q) or "en"
            found = gameinfo.search(c, {lang: [q]})
        else:
            found = gameinfo.search(c, gameinfo.titles_for(rec), limit=3)
    except gameinfo.SiteBlocked as e:
        raise MenuError("failed", e.why, "blocked") from None
    except gameinfo.Offline as e:
        raise MenuError("failed", str(e), "offline") from None
    job.check()
    return {"path": args["path"], "candidates": [gameinfo.slim(x) for x in found[:20]],
            "blocked": list(dict.fromkeys(c.blocked.values()))}


def _set_args(args: dict) -> dict:
    from bangju.core import gameinfo

    out = {"path": _path_arg(args)}
    if args.get("ok") or args.get("clear"):
        return {**out, "ok": bool(args.get("ok")), "clear": bool(args.get("clear"))}
    _need_on()
    site, no = args.get("site"), args.get("id")
    if args.get("ref"):
        ref = gameinfo.parse_ref(str(args["ref"]))
        if not ref:
            raise MenuError("bad_args", "작품 번호(RJ…)나 DLsite·Steam·VNDB 주소를 넣어 주세요.")
        site, no = ref
    if site not in ("dlsite", "steam", "vndb") or not isinstance(no, str) or not no.isalnum():
        raise MenuError("bad_args", "site 와 id, 또는 ref 를 넣어 주세요.")
    return {**out, "site": site, "id": no}


@menu("games.info.set", "이 작품으로 정하기", long=True, group="gameinfo", net=True, pre=_set_args,
      args={"path": "게임 폴더", "site": "dlsite·steam·vndb", "id": "작품 번호", "ref": "번호나 주소 (site·id 대신)",
            "ok": "짐작한 것이 맞아요", "clear": "아니에요 — 정보를 떼고 다시 내밀지 않기"})
def info_set(args, job):
    from bangju.core import gameinfo

    path = args["path"]
    if args.get("ok"):
        if not gameinfo.confirm(path):
            raise MenuError("not_found", "이 게임에는 아직 정보가 없어요.")
    elif args.get("clear"):
        gameinfo.unlink(path)
    else:
        c = _client(job)
        job.progress(0, 0, "작품 정보를 받는 중…")
        try:
            w = gameinfo.fetch_work(c, args["site"], args["id"])
            if w is None:
                raise MenuError("not_found", "그 번호의 작품을 찾지 못했어요. 번호를 다시 봐 주세요.")
            cover = ""
            if gameinfo.options()["cover"]:
                try:
                    cover = gameinfo.get_cover(c, w)
                except (gameinfo.SiteBlocked, ValueError):
                    pass
        except gameinfo.SiteBlocked as e:
            raise MenuError("failed", e.why, "blocked") from None
        except gameinfo.Offline as e:
            raise MenuError("failed", str(e), "offline") from None
        gameinfo.link(path, w, gameinfo.PERSON, cover)
    _icons_after([path])
    _changed(job)
    return {"path": path, "info": gameinfo.view(gameinfo.load(), path)}


@menu("games.info.cover", "내 그림을 표지로", args={"path": "게임 폴더", "image": "그림 파일"})
def info_cover(args, ctx):
    from bangju.core import gameinfo

    path, image = _path_arg(args), args.get("image")
    if not isinstance(image, str) or not os.path.isfile(image):
        raise MenuError("not_found", "그림 파일을 찾을 수 없어요.")
    try:
        gameinfo.set_own_cover(path, image)
    except (ValueError, OSError) as e:
        raise MenuError("bad_args", str(e)) from None
    _icons_after([path])
    _changed(ctx)
    return {"path": path, "info": gameinfo.view(gameinfo.load(), path)}


def decorate(rows: list[dict]) -> dict:
    """games.list 줄마다 작품 정보를 붙이고, 목록 전체의 요약을 돌려준다."""
    from bangju.core import gameinfo

    d = gameinfo.load()
    count = {"found": 0, "maybe": 0, "pick": 0, "none": 0, "": 0}
    for r in rows:
        s = gameinfo.state(d, r["path"])
        count[s] += 1
        r["info"], r["info_state"] = gameinfo.view(d, r["path"]), s
        r["code"] = gameinfo.code_of(r)
        r["info_log"] = gameinfo.log_of(d, r["path"])  # 1.7.0: 언제·무엇이라고 물어봤는지
        if s not in ("found",):
            r["web"] = gameinfo.web_searches(r)
            r["candidates"] = d["tries"].get(gameinfo.key_of(r["path"]), {}).get("candidates", [])
    return {**d["options"], "found": count["found"], "maybe": count["maybe"], "pick": count["pick"], "none": count["none"],
            "todo": count[""]}
