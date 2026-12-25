"""1.20.0: [사진 고르기] 메뉴 — 모아 안의 화면이 쓴다. 방주 창 [사진 고르기]와 같은 core/photojob.py 가 일한다.

- photos.options : 폴더와 보기·기준 (방주 창에서 쓰던 것 그대로)
- photos.scan    : 사진 읽기 (긴 일, 읽기만). 읽은 사진은 기억해 둬서 다음에는 새 사진만 읽는다
- photos.view    : 보기나 기준 바꾸기 — 파일을 다시 읽지 않고 다시 묶는다
- photos.result  : 묶은 것 (나눠 받기)
- photos.info · photos.group : 사진 한 장 · 묶음 하나의 자세한 정보
- photos.keep · photos.name  : 남길 사진(★) 바꾸기 · 묶음을 모을 폴더 이름 바꾸기
- photos.clock · photos.artists : 사진기 시계 맞추기 · 작가 태그 고치기 (방주 설정만 바꾼다. 사진 파일은 그대로)
- photos.hold    : 고른 것을 보관함으로
- photos.collect_check · photos.collect : 고른 것을 묶음 이름의 폴더로 모으기
- photos.export  : 사진 정보(bangju-photos.json) 저장

옮길 것은 경로가 아니라 방금 묶은 목록의 번호로 받는다. ★ 남길 사진은 옮기지 않고, 그대로 있는지 옮기기 직전에 다시 본다.
옮긴 것은 모두 [기록]에서 되돌린다.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime

from bangju.core import photojob, photos, trips, winfs
from bangju.engine import MenuError
from bangju.engine.menu import menu, usage

MAX_FILES = 1500  # 한 번에 주는 사진 수 (묶음이 이보다 크면 묶음도 나눠서 준다)
MAX_PICK = 50_000
EXPORT_NAME = "bangju-photos.json"
_OPTS = {  # 주문의 이름 → (설정 이름, 확인)
    "mode": ("photo_mode", [k for _l, k in photojob.MODES]), "all_by": ("photo_all_by", [k for _l, k in photojob.ALL_BY]),
    "gap": ("photo_scene_gap", (1, 86400)), "similarity": ("photo_similarity", (50, 99)), "soft": ("photo_soft_blur", bool),
    "trip_gap": ("photo_trip_gap", (3, 24 * 14)), "trips_only": ("photo_trips_only", bool),
    "ai_by": ("photo_ai_by", [k for _l, k in photojob.AI_BY]), "ai_similarity": ("photo_ai_similarity", (20, 100)),
    "ai_singles": ("photo_ai_singles", bool),
}


class _Fixed:
    """지금 보기의 기준은 묶을 때 그대로 두고(방주 창에서 바꿔도 모아가 보던 목록이 달라지지 않게), 나머지는 방주 설정에서 읽는다.
    저장할 때는 그 사이 다른 화면이 바꾼 것을 덮어쓰지 않게, 여기서 바꾼 것만 지금 설정에 적는다."""

    def __init__(self, s):
        self.__dict__.update({name: getattr(s, name) for name, _ok in _OPTS.values()}, _s=s, _mine=set())

    def __getattr__(self, name):
        return getattr(self.__dict__["_s"], name)

    def __setattr__(self, name, value):
        setattr(self._s, name, value)
        self._mine.add(name)

    def save(self):
        now = usage._settings()
        for name in self._mine if now is not self._s else ():
            setattr(now, name, getattr(self._s, name))
        self.__dict__.update(_s=now, _mine=set())
        now.save()


@dataclass
class _Last:
    scan: str
    args: dict
    state: str = "run"  # run · done · failed
    table: photojob.Table | None = None
    settings: _Fixed | None = None


_last: _Last | None = None


def _fresh():
    """바꾸기 전에: 지금 방주 설정 (화면 스레드에서만)."""
    s = usage._settings()
    _last.settings.__dict__["_s"] = s
    return s


def _opts(s) -> dict:
    return {k: getattr(s, name) for k, (name, _ok) in _OPTS.items()}


@menu("photos.options", "사진 고르기: 폴더와 보기")
def options(args, ctx):
    """{folder, subfolders, pictures: 윈도우 사진 폴더, opts, choices: {mode, all_by, gap, ai_by: [[값, 보이는 글]]}, last}."""
    from PySide6.QtCore import QStandardPaths

    from bangju.settings import Settings

    s = Settings.load()
    mine = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
    return {"folder": s.photo_root, "subfolders": s.photo_subfolders, "pictures": os.path.normpath(mine) if mine else "",
            "opts": _opts(s),
            "choices": {k: [[v, label] for label, v in pairs] for k, pairs in (
                ("mode", photojob.MODES), ("all_by", photojob.ALL_BY), ("gap", photojob.GAPS), ("ai_by", photojob.AI_BY))},
            "last": {"scan": _last.scan, "state": _last.state, "folder": _last.args["folder"]} if _last else None}


def _scan_args(args: dict) -> dict:
    folder = args.get("folder")
    if not isinstance(folder, str) or not os.path.isabs(folder):
        raise MenuError("bad_args", "사진이 든 폴더(folder)를 넣어 주세요.")
    folder = os.path.normpath(folder)
    if not os.path.isdir(winfs.long_path(folder)):
        raise MenuError("not_found", "그 폴더를 찾을 수 없어요. 옮겼거나 지웠을 수 있어요.")
    s = usage._settings()
    out = {"folder": folder, "subfolders": bool(args.get("subfolders", s.photo_subfolders))}
    from bangju.engine import counter

    c = counter.current()
    if args.get("remember", True) and c is not None and c.jobs.running("photos") is None:  # 다음에도 그대로 (방주 창과 같은 설정)
        s.photo_root, s.photo_subfolders = folder, out["subfolders"]
        s.save()
    return {**out, "settings": s}


@menu("photos.scan", "사진 고르기: 사진 읽기", long=True, group="photos", pre=_scan_args,
      args={"folder": "사진이 든 폴더", "subfolders": "하위 폴더까지", "remember": "false 면 이 폴더를 다음을 위해 기억하지 않는다"})
def scan(args, job):
    """읽기만. 묶은 것은 photos.result 로 받는다. 멈춰도 그때까지 읽은 사진은 기억해 둬서 다음에 이어서 읽는다."""
    global _last
    from bangju.core.scanner import Cancelled

    s = _Fixed(args["settings"])
    before, last = _last, _Last(job.id, {k: args[k] for k in ("folder", "subfolders")}, settings=s)
    _last = last
    job.progress(0, 0, "사진을 찾는 중…")
    try:
        res = photojob.scan(s, args["folder"], args["subfolders"], job.cancelled, lambda text, v, m: job.progress(v, m, text))
        job.progress(0, 0, "묶는 중…")
        last.table = photojob.Table(s, res)
    except Cancelled:
        _last = before if before is not None and before.table is not None else last  # 보던 목록이 있으면 그대로 둔다
        last.state = "failed"
        raise MenuError("cancelled", "중지했어요. 읽은 사진은 기억해 둬서, 다시 찾으면 이어서 읽어요.") from None
    except BaseException:
        last.state = "failed"
        raise
    last.state = "done"
    return {"scan": last.scan, "total": len(res.photos)}


# ---------------------------------------------------------------- 보기
def _table(args: dict) -> photojob.Table:
    if _last is None or _last.table is None or args.get("scan") != _last.scan:
        raise MenuError("bad_args", "그 사이 다시 찾았어요. 목록을 새로 보고 골라 주세요.", "stale")
    return _last.table


def _now(args: dict) -> photojob.Table:
    """지금 화면에 보이는 묶음 그대로일 때만 (그 사이 다시 묶였으면 묶음 번호가 달라진다)."""
    t = _table(args)
    if args.get("turn") != t.turn:
        raise MenuError("bad_args", "그 사이 목록이 바뀌었어요. 새로 보고 골라 주세요.", "stale")
    return t


def _head(last: _Last) -> dict:
    head = {"scan": last.scan, "state": last.state, "args": last.args}
    t = last.table
    if t is None:
        return head
    v = t.view
    return {**head, "turn": t.turn, "opts": {**_opts(last.settings), "mode": v.mode}, "about": " · ".join(v.parts), "tip": t.res.errors[:30],
            "can_collect": v.mode in photojob.FOLDER_MODES, "total": len(v.groups), "ai": t.ai}


def _row(t: photojob.Table, s, g: photojob.ViewGroup, i: int) -> list:
    p = g.photos[i]
    fails = [r for r, _c in photos.failure(p)]
    why = photojob.why(g, p, t.chosen) or (photojob.REASON_TIP.get(fails[0], "") if t.view.mode == "fail" and fails else "")
    return [t.ids[p.path], p.path, p.size, int(p.mtime * 1000), i == g.keep, bool(g.checks[i]), g.info[i], why,
            photojob.date_text(s, p), int(photojob.sort_time(s, p) * 1000), p.width, p.height, round(p.sharpness, 1)]


def _group(t: photojob.Table, s, n: int, start: int = 0, stop: int | None = None) -> dict:
    g = t.view.groups[n]
    ps = range(len(g.photos))[start:stop]
    away = bool(isinstance(g.obj, trips.Trip) and g.obj.away)
    return {"g": n, "title": g.title, "tip": g.tip, "folder": g.folder, "away": away, "count": len(g.photos),
            "free": g.sort[4], "files": [_row(t, s, g, i) for i in ps]}


def _page(last: _Last, at: int, inside: int) -> dict:
    """at 번째 묶음의 inside 번째 사진부터. next = [묶음, 사진] 또는 null."""
    t, s = last.table, last.settings
    with t.lock:
        groups, rows, room = t.view.groups, [], MAX_FILES
        while at < len(groups) and room > 0:
            left = len(groups[at].photos) - inside
            if rows and left > room and left <= MAX_FILES:
                break
            rows.append(_group(t, s, at, inside, inside + room))
            if left > room:
                inside += room
                room = 0
            else:
                room -= left
                at, inside = at + 1, 0
        return {**_head(last), "next": [at, inside] if at < len(groups) else None, "groups": rows}


@menu("photos.result", "묶은 사진 보기", args={"at": "[몇 번째 묶음, 그 안의 몇 번째 사진]부터", "turn": "나눠 받는 중이면 처음 받은 turn"})
def result(args, ctx):
    """{scan, state, args, turn, opts, about, tip, can_collect, total, ai: AI 그림 수, next, groups: [{g, title, tip, folder, away, count, free,
    files: [[번호, 경로, 크기, 바뀐 때(ms), ★ 남길 사진인지, 처음에 골라 둘지, 정보, 이유, 날짜 글, 날짜(ms), 너비, 높이, 선명함]]}]}.
    큰 묶음은 나눠서 온다 (같은 g 가 이어진다). next null = 끝."""
    last = _last
    if last is None:
        return {"scan": ""}
    if last.table is None:
        return _head(last)
    at = args.get("at") or [0, 0]
    if not (isinstance(at, list) and len(at) == 2 and all(type(x) is int and x >= 0 for x in at)):
        raise MenuError("bad_args", "at 은 [묶음, 사진] 번호예요.")
    if at != [0, 0]:
        _now({"scan": last.scan, "turn": args.get("turn")})
    else:
        last.table.refresh(last.settings)
    return _page(last, *at)


def _view_args(args: dict) -> dict:
    _table(args)
    s, new = _fresh(), {}
    for k, v in (args.get("opts") or {}).items():
        if k not in _OPTS:
            raise MenuError("bad_args", f"모르는 기준이에요: {k}")
        name, ok = _OPTS[k]
        if ok is bool:
            good = isinstance(v, bool)
        elif isinstance(ok, tuple):
            good = type(v) in (int, float) and ok[0] <= v <= ok[1]
        else:
            good = v in ok
        if not good:
            raise MenuError("bad_args", f"{k} 에 쓸 수 없는 값이에요.")
        new[name] = v
    for name, v in new.items():
        setattr(s, name, type(getattr(s, name))(v))
    if new:
        s.save()
    _last.settings = _Fixed(s)
    return args


@menu("photos.view", "사진 묶는 방법 바꾸기", pre=_view_args,
      args={"scan": "어느 찾기의 목록인지", "opts": "바꿀 것만 {" + ", ".join(_OPTS) + "} — photos.options 의 opts·choices 와 같다"})
def view(args, ctx):
    """다시 묶고 photos.result 의 첫 쪽을 준다. 파일은 그대로. 고른 기준은 방주 창과 같이 기억한다."""
    t = _table(args)
    t.show(_last.settings)
    return _page(_last, 0, 0)


def _one(args: dict, t: photojob.Table):
    hit = t.find(args.get("item"))
    if hit is None:
        raise MenuError("bad_args", "목록에 없는 번호예요.")
    return hit


@menu("photos.info", "사진 한 장의 자세한 정보", args={"scan": "어느 찾기의 목록인지", "item": "사진의 번호"})
def info(args, ctx):
    """읽기만. {item, rows: [[이름, 글]], why, other: 비교한 사진의 번호, compare: [[항목, 이 사진, 비교한 사진, 다른지]],
    copy: {prompt, negative, artists}, tags: [[태그, 작가인지, 못 바꾸는지]], clock: {camera, minutes, time} | null}."""
    t, s = _table(args), _last.settings
    g, p = _one(args, t)
    a, tg = p.ai_info, photojob.tags_of(s, p, t.view.tagged)
    out = {"item": args["item"], "rows": [list(r) for r in photojob.photo_rows(s, t.res, p, t.view.tagged)], "why": "", "other": -1,
           "compare": [], "copy": {}, "tags": [], "clock": None}
    if g is not None and g.keep is not None:
        k = g.photos[g.keep]
        other = k if k is not p else next(x for x in sorted(g.photos, key=lambda x: -x.sharpness) if x is not p)
        out.update(why=photojob.why(g, p, t.chosen), other=t.ids[other.path], compare=[list(r) for r in photojob.compare_rows(s, p, other)])
    if a is not None:
        out["copy"] = {"prompt": a.prompt, "negative": a.negative, "artists": ", ".join(f"artist:{x}" for x in tg.artists)}
        out["tags"] = [list(x) for x in photojob.artist_tags(tg)]
    if p.taken_local:
        cur, _src = trips.effective_time(p, s.photo_clock_offsets)
        out["clock"] = {"camera": p.camera or "기종 모름", "minutes": int((s.photo_clock_offsets or {}).get(trips.camera_key(p), 0)),
                        "time": cur.isoformat(timespec="seconds")}
    return out


def _group_args(args: dict) -> dict:
    t = _now(args)
    n = args.get("g")
    if type(n) is not int or not 0 <= n < len(t.view.groups):
        raise MenuError("bad_args", "목록에 없는 묶음이에요.")
    return args


@menu("photos.group", "묶음의 자세한 정보", pre=_group_args, args={"scan": "어느 찾기의 목록인지", "turn": "지금 보기의 turn", "g": "묶음의 번호"})
def group(args, ctx):
    """읽기만. {title, folder, lines, artists: 복사할 작가 태그}."""
    v = _table(args).view
    g = v.groups[args["g"]]
    arts = dict.fromkeys(a for p in g.photos if p.path in v.tagged for a in v.tagged[p.path].artists)
    return {"title": g.title, "folder": g.folder, "lines": photojob.group_lines(g, v), "artists": ", ".join(f"artist:{a}" for a in arts)}


# ---------------------------------------------------------------- 고르는 것 바꾸기 (파일은 그대로)
@menu("photos.keep", "남길 사진(★) 바꾸기", args={"scan": "어느 찾기의 목록인지", "items": "남길 사진의 번호 목록 (묶음마다 하나)"})
def keep(args, ctx):
    """목록만 바꾼다. photos.result 와 같은 머리 + 바뀐 묶음들만 (번호 g 는 그대로)."""
    t = _table(args)
    ids = args.get("items")
    if not isinstance(ids, list) or not ids or len(ids) > MAX_PICK or not all(t.find(n) for n in ids):
        raise MenuError("bad_args", "남길 사진의 번호(items)를 보내 주세요.")
    if t.view.mode != "similar":
        raise MenuError("bad_args", "남길 사진은 '비슷한 사진' 보기에서만 고를 수 있어요.")
    with t.lock:
        t.keep(_last.settings, ids)
        want = {t.every[n].path for n in ids}
        return {**_head(_last), "groups": [_group(t, _last.settings, i) for i, g in enumerate(t.view.groups)
                                           if any(p.path in want for p in g.photos)]}


def _name_args(args: dict) -> dict:
    _group_args(args)
    if not _last.table.view.groups[args["g"]].folder:
        raise MenuError("bad_args", "이 보기에서는 폴더로 모으지 않아요.")
    name = photojob.folder_name(args["name"]) if isinstance(args.get("name"), str) else ""
    if not name:
        raise MenuError("bad_args", "폴더 이름을 적어 주세요.")
    return {**args, "name": name}


@menu("photos.name", "묶음을 모을 폴더 이름 바꾸기", pre=_name_args,
      args={"scan": "어느 찾기의 목록인지", "turn": "지금 보기의 turn", "g": "묶음의 번호", "name": "새 이름"})
def name(args, ctx):
    """목록에만 적는다 (폴더는 모을 때 만든다). {g, folder}."""
    t = _table(args)
    with t.lock:
        g = t.view.groups[args["g"]]
        g.folder = args["name"]
        t.names[winfs.norm(g.photos[0].path)] = args["name"]
    return {"g": args["g"], "folder": g.folder}


def _clock_args(args: dict) -> dict:
    _g, p = _one(args, _table(args))
    if not p.taken_local:
        raise MenuError("bad_args", "찍은 시각이 적혀 있지 않은 사진이에요.")
    real = None
    if args.get("time"):
        try:
            real = datetime.fromisoformat(str(args["time"])).replace(tzinfo=None)
        except ValueError:
            raise MenuError("bad_args", "시각(time)은 2024-05-03T14:22:10 처럼 적어 주세요.") from None
    return {**args, "minutes": photojob.set_clock(_fresh(), p, real)}


@menu("photos.clock", "사진기 시계 맞추기", pre=_clock_args,
      args={"scan": "어느 찾기의 목록인지", "item": "사진의 번호", "time": "실제로 찍은 시각 (비우면 원래대로)"})
def clock(args, ctx):
    """같은 기종 사진의 시각을 모두 그만큼 옮겨서 묶는다. 방주 설정에만 적고 사진 파일은 고치지 않는다. {minutes}."""
    _table(args).show(_last.settings)
    return {"minutes": args["minutes"]}


def _artist_args(args: dict) -> dict:
    _g, p = _one(args, _table(args))
    s = _fresh()
    tg = photojob.tags_of(s, p, _last.table.view.tagged)
    marks = args.get("marks")
    if tg is None or not isinstance(marks, dict) or not all(isinstance(v, bool) for v in marks.values()):
        raise MenuError("bad_args", "작가인지 고친 태그(marks)를 보내 주세요.")
    can = {n for n, _on, fixed in photojob.artist_tags(tg) if not fixed}
    if not set(marks) <= can:
        raise MenuError("bad_args", "이 그림에 없는 태그예요.")
    photojob.mark_artists(s, tg, marks.items())
    return args


@menu("photos.artists", "작가 태그 고치기", pre=_artist_args,
      args={"scan": "어느 찾기의 목록인지", "item": "그림의 번호", "marks": "{태그: 작가이면 true}"})
def artists(args, ctx):
    """다른 그림에도 똑같이 쓰인다. 방주 설정에만 적고 그림 파일은 고치지 않는다."""
    _table(args).show(_last.settings)
    return {"ok": True}


# ---------------------------------------------------------------- 옮기기
def _pick_args(args: dict) -> dict:
    ids = args.get("items")
    if not isinstance(ids, list) or not ids or not all(type(i) is int for i in ids):
        raise MenuError("bad_args", "고른 사진의 번호(items)를 보내 주세요.")
    if len(ids) > MAX_PICK:
        raise MenuError("bad_args", f"한 번에 {MAX_PICK:,}장까지 할 수 있어요.", "too_many")
    t = _now(args)
    picked = [t.find(i) for i in dict.fromkeys(ids)]
    if any(x is None or x[0] is None for x in picked):
        raise MenuError("bad_args", "목록에 없는 번호예요.")
    return {**args, "picked": picked, "table": t, "mode": t.view.mode, "settings": _last.settings}


def _allowed(s, picked: list, danger: bool, keep: bool) -> tuple[list, list]:
    """(옮길 것, [(경로, 그대로 두는 이유)]). 옮기면 안 되는 곳은 방주의 다른 화면과 같은 판단으로 (usagehold)."""
    from bangju.engine.menu import search

    go, stay = photojob.check(picked, keep)
    seen = {v.path: v for v in search._judge(s, [p.path for _g, p in go])} if go else {}
    out = []
    for g, p in go:
        v = seen.get(p.path)
        if v is not None and (v.level == "block" or (v.level == "danger" and not danger)):
            stay.append((p.path, (v.reasons or ["옮기면 안 되는 곳이에요."])[0]))
        else:
            out.append((g, p))
    return out, stay


def _move(args, job, kind: str, label: str, items: list, stay: list, doing: str) -> dict:
    from bangju.core import actlog
    from bangju.engine.menu import history

    s, t = args["settings"], args["table"]
    if not items:
        raise MenuError("bad_args", "옮길 수 있는 사진이 없어요. " + (stay[0][1] if stay else ""), "blocked")
    j = history._journal(s)
    try:
        batch, r = j.move_files(kind, photojob.batch_title(label, t.res.root), items,
                                lambda d, n: job.progress(d, n, f"{doing} {d:,} / {n:,}"), job.cancelled)
    finally:
        j.close()
    t.moved |= {p.path for _g, p in args["picked"]}  # 그 자리에 아직 있는 것(중지·실패)은 show 가 다시 넣는다
    t.show(s)
    if r.failed:
        actlog.write(f"(계산대) {label}: {len(items)}장 중 {r.ok}장, 실패 {len(r.failed)}장 "
                     + "; ".join(f"{p} ({why})" for p, why in r.failed[:5]))
    return {"batch": batch if r.ok else "", "ok": r.ok, "bytes": r.bytes, "asked": len(args["picked"]),
            "failed": [{"path": p, "why": w} for p, w in [*r.failed, *stay][:200]], "failed_count": len(r.failed) + len(stay)}


_PICK = {"scan": "어느 찾기의 목록인지", "turn": "지금 보기의 turn", "items": "고른 사진의 번호 목록",
         "danger": "게임·프로그램 폴더 안처럼 위험한 곳의 것도 옮기려면 true (아니면 건너뜀)"}


@menu("photos.hold", "사진을 보관함으로", long=True, changes="files", group="photos", pre=_pick_args,
      args={**_PICK, "confirmed": "사람이 확인했으면 true"})
def hold(args, job):
    """보관함으로 옮긴다 ([기록]에서 되돌린다). ★ 남길 사진이 없어졌거나 바뀌었으면 그 묶음은 옮기지 않는다."""
    job.progress(0, 0, "옮겨도 되는지 확인하는 중…")
    go, stay = _allowed(args["settings"], args["picked"], args.get("danger") is True, True)
    return _move(args, job, "photos", photojob.HOLD_LABEL[args["mode"]], photojob.hold_items(args["mode"], go), stay, "보관함으로 옮기는 중…")


def _collect_args(args: dict) -> dict:
    out = _pick_args(args)
    if out["mode"] not in photojob.FOLDER_MODES:
        raise MenuError("bad_args", "폴더로 모으기는 '여행·날짜별'과 'AI 그림' 보기에서 할 수 있어요.")
    base = args.get("base")
    if not isinstance(base, str) or not os.path.isabs(base):
        raise MenuError("bad_args", "묶음 폴더를 만들 곳(base)을 골라 주세요.")
    base = os.path.normpath(base)
    if not os.path.isdir(winfs.long_path(base)):
        raise MenuError("not_found", "그 폴더를 찾을 수 없어요. 옮겼거나 지웠을 수 있어요.")
    from bangju.engine.menu import rename

    guard = rename._guard()  # 윈도우·방주·보관함 안에는 만들지 않는다
    for name in photojob.by_folder(out["picked"], base)[0]:
        why = guard.block(os.path.join(base, winfs.safe_component(name)))
        if why:
            raise MenuError("bad_args", f"여기에는 만들 수 없어요. {why}", "blocked")
    return {**out, "base": base}


@menu("photos.collect_check", "묶음 폴더로 모으기: 미리 보기", pre=_collect_args, args={**_PICK, "base": "묶음 폴더를 만들 곳"})
def collect_check(args, ctx):
    """읽기만. {base, folders: [[이름, 사진 수, 이미 있는 폴더인지]], same: 이미 그 폴더에 있어서 그대로 둘 사진 수, moves, bytes,
    other_drive: 다른 드라이브로 옮기는 사진이 있는지}."""
    by, same = photojob.by_folder(args["picked"], args["base"])
    items = photojob.collect_items(args["picked"], args["base"])
    root = winfs.norm(winfs.drive_root(args["base"]))
    return {"base": args["base"], "same": same, "moves": len(items), "bytes": sum(i.size for i in items),
            "folders": [[n, len(ps), os.path.isdir(winfs.long_path(os.path.join(args["base"], winfs.safe_component(n))))]
                        for n, ps in by.items()],
            "other_drive": any(winfs.norm(winfs.drive_root(i.src)) != root for i in items)}


@menu("photos.collect", "사진을 묶음 폴더로 모으기", long=True, changes="files", group="photos", pre=_collect_args,
      args={**_PICK, "base": "묶음 폴더를 만들 곳", "confirmed": "사람이 확인했으면 true"})
def collect(args, job):
    """묶음 이름의 폴더로 옮긴다 ([기록]에서 되돌린다). 같은 이름이 있으면 뒤에 번호를 붙인다 — 덮어쓰지 않는다."""
    job.progress(0, 0, "옮겨도 되는지 확인하는 중…")
    go, stay = _allowed(args["settings"], args["picked"], args.get("danger") is True, False)
    items = photojob.collect_items(go, args["base"])
    if go and not items:
        raise MenuError("bad_args", "고른 사진이 모두 이미 그 폴더에 있어요.", "same")
    return _move(args, job, "photos_collect", photojob.COLLECT_LABEL, items, stay, "폴더로 옮기는 중…")


def _export_args(args: dict) -> dict:
    t = _table(args)
    from bangju.engine.menu import rename

    path = os.path.join(t.res.root, EXPORT_NAME)
    why = rename._guard().block(path)
    if why:
        raise MenuError("bad_args", f"여기에는 저장할 수 없어요. {why}", "blocked")
    return {**args, "table": t, "path": path, "settings": _last.settings}


@menu("photos.export", "사진 정보 내보내기", long=True, changes="files", group="photos", cancel=False, pre=_export_args,
      args={"scan": "어느 찾기의 목록인지", "confirmed": "사람이 확인했으면 true (이미 있으면 새로 쓴다)"})
def export(args, job):
    """찾은 폴더에 bangju-photos.json 을 저장한다 (여행 플래너·바탕화면 변경기가 읽는다). 사진은 그대로. {path, count}."""
    job.progress(0, 0, "사진 정보를 저장하는 중…")
    t = args["table"]
    try:
        with t.lock:
            n = photojob.export(args["settings"], t.res, args["path"], t.chosen)
    except OSError as e:
        raise MenuError("failed", f"저장하지 못했어요 ({e.strerror or e}).") from None
    return {"path": args["path"], "count": n}
