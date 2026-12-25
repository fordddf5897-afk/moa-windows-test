"""1.15.0: [찌꺼기·깨진 파일] 메뉴 — 모아 안의 화면이 쓴다. 방주 창 [폴더 다듬기]와 같은 core/junk.py 가 일한다.

- junk.options : 찾을 폴더·찾을 것 (방주 창에서 쓰던 것 그대로)과 7-Zip·ffmpeg 가 있는지
- junk.scan    : 찾기 (긴 일, 읽기만, 중지할 수 있음)
- junk.result  : 찾은 것 (나눠 받기)
- junk.hold    : 고른 것을 보관함으로 — [기록]에서 되돌린다
- junk.fix     : 확장자를 실제 형식에 맞게 고치기 — [기록]에서 되돌린다

옮기거나 고칠 것은 경로가 아니라 방금 찾은 목록의 번호로 받는다 (찾지 않은 파일을 건드릴 길이 없게).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from bangju.core import junk
from bangju.engine import MenuError
from bangju.engine.menu import menu, usage

MAX_ROWS = 1000
MAX_PICK = 20_000


def _settings():
    from bangju.settings import Settings

    return Settings.load()


def downloads_folder() -> str:
    from PySide6.QtCore import QStandardPaths

    p = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
    return os.path.normpath(p) if p else os.path.expanduser("~/Downloads")


def options_of(s, roots: list[str], kinds: set[str], partial_days: int) -> junk.JunkOptions:
    """방주 창과 모아가 같은 설정으로 찾게."""
    from bangju.core import gamecache

    return junk.JunkOptions(roots=roots, kinds=kinds, partial_days=partial_days, recent_days=s.recent_days,
                            excluded_folders=s.excluded_folders, excluded_names=s.excluded_names,
                            protected_folders=s.protected_folders, quarantine_name=s.quarantine_name, workers=s.workers,
                            games=gamecache.folders())


def find(opts: junk.JunkOptions, cancel, progress) -> junk.JunkResult:
    """찾기 + 확인한 결과 기억 (방주 창과 모아가 같이 쓴다)."""
    from bangju.core import filecheck
    from bangju.paths import app_data_dir

    db = str(app_data_dir() / "cache.db")
    video = junk.VideoCheckCache(db) if "broken_video" in opts.kinds else None
    check = filecheck.Cache(db) if opts.kinds & {"broken_image", "broken_archive"} else None
    try:
        return junk.find_junk(opts, cancel, progress, video_cache=video, check_cache=check)
    finally:
        for c in (video, check):
            if c:
                c.close()


@dataclass
class _Last:
    scan: str
    folders: list[str]
    kinds: list[str]
    state: str = "run"  # run · done · stopped · failed
    items: list[junk.JunkItem] = field(default_factory=list)
    about: dict = field(default_factory=dict)


_last: _Last | None = None


@menu("junk.options", "찌꺼기·깨진 파일: 찾을 곳과 찾을 것")
def options(args, ctx):
    """{folders, kinds, partial_days, choices: [[이름, 보이는 글, 오래 걸리는지]], seven_zip, ffmpeg, last: 마지막으로 찾은 것}."""
    from bangju.core import gamelib
    from bangju.paths import find_tool

    s = _settings()
    return {"folders": s.junk_folders or [downloads_folder()], "kinds": [k for k in junk.KINDS if k in s.junk_kinds],
            "partial_days": s.junk_partial_days, "choices": [[k, junk.KIND_LABEL[k], k in junk.SLOW] for k in junk.KINDS],
            "seven_zip": bool(gamelib.seven_zip()), "ffmpeg": bool(find_tool("ffprobe")),
            "last": {"scan": _last.scan, "state": _last.state} if _last else None}


def _scan_args(args: dict) -> dict:
    folders = args.get("folders")
    if not isinstance(folders, list) or not folders or not all(isinstance(p, str) and os.path.isabs(p) for p in folders):
        raise MenuError("bad_args", "찾을 폴더(folders)를 넣어 주세요.")
    folders = list(dict.fromkeys(os.path.normpath(p) for p in folders))
    if not any(os.path.isdir(p) for p in folders):
        raise MenuError("not_found", "그 폴더를 찾을 수 없어요. 옮겼거나 지웠을 수 있어요.")
    kinds = args.get("kinds")
    if not isinstance(kinds, list) or not kinds or not all(k in junk.KINDS for k in kinds):
        raise MenuError("bad_args", f"찾을 것(kinds)은 {' · '.join(junk.KINDS)} 중에서 하나 이상이에요.")
    days = args.get("partial_days", 3)
    if type(days) is not int or not 0 <= days <= 365:
        raise MenuError("bad_args", "partial_days 는 0~365 사이 숫자예요.")
    kinds = [k for k in junk.KINDS if k in kinds]
    from bangju.engine import counter

    c = counter.current()
    if c is not None and c.jobs.running("junk") is None:  # 다음에도 그대로 (방주 창과 같은 설정)
        s = usage._settings()
        s.junk_folders, s.junk_kinds, s.junk_partial_days = folders, sorted(kinds), days
        s.save()
    return {"folders": folders, "kinds": kinds, "partial_days": days}


@menu("junk.scan", "찌꺼기·깨진 파일 찾기", long=True, group="junk", pre=_scan_args,
      args={"folders": "찾을 폴더 (하위 폴더까지)", "kinds": "찾을 것: " + " · ".join(junk.KINDS),
            "partial_days": "받다 만 파일은 이 일수 넘게 그대로인 것만 (기본 3)"})
def scan(args, job):
    """읽기만. 찾은 것은 junk.result 로 받는다. 고른 폴더와 찾을 것은 다음을 위해 기억한다."""
    global _last
    from bangju.core.scanner import Cancelled

    s = _settings()
    last = _last = _Last(job.id, args["folders"], args["kinds"])
    job.progress(0, 0, "찾는 중…")
    try:
        r = find(options_of(s, args["folders"], set(args["kinds"]), args["partial_days"]), job.cancelled,
                 lambda text, done, total: job.progress(done, total, text))
    except Cancelled:
        last.state = "stopped"
        raise
    except BaseException:
        last.state = "failed"
        raise
    last.items, last.state = r.items, "done"
    last.about = {"dirs": r.dirs_seen, "files": r.files_seen, "images": r.images_checked, "archives": r.archives_checked,
                  "videos": r.videos_checked, "locked": r.locked, "skipped": r.skipped_games,
                  "skipped_dirs": [{"path": p, "why": w} for p, w in r.skipped_dirs[:50]], "notes": r.notes,
                  "errors": len(r.errors)}
    return {"scan": last.scan, "total": len(r.items)}


@menu("junk.result", "찾은 찌꺼기·깨진 파일 보기",
      args={"offset": "몇 번째부터", "limit": f"몇 개 (최대 {MAX_ROWS})"})
def result(args, ctx):
    """{scan, state, folders, kinds, about, total, rows: [[번호, 종류, 경로, 폴더인지, 크기, 바뀐 때, 메모, 확실한지, 고친 이름]]}.
    그 사이 없어진 것(옮겼거나 고친 것)은 뺀다."""
    last = _last
    if last is None:
        return {"scan": ""}
    from bangju.core import winfs

    try:
        offset, limit = max(0, int(args.get("offset") or 0)), max(1, min(MAX_ROWS, int(args.get("limit") or MAX_ROWS)))
    except (TypeError, ValueError):
        raise MenuError("bad_args", "offset·limit 은 숫자여야 해요.") from None
    rows = [[n, i.kind, i.path, i.is_dir, i.size, usage._when(i.mtime), i.note, i.sure, i.fix]
            for n, i in enumerate(last.items[offset:offset + limit], offset) if os.path.lexists(winfs.long_path(i.path))]
    return {"scan": last.scan, "state": last.state, "folders": last.folders, "kinds": last.kinds, "about": last.about,
            "total": len(last.items), "rows": rows}


def _pick_args(args: dict) -> dict:
    ids = args.get("items")
    if not isinstance(ids, list) or not ids or not all(type(i) is int for i in ids):
        raise MenuError("bad_args", "고른 것의 번호(items)를 보내 주세요.")
    if len(ids) > MAX_PICK:
        raise MenuError("bad_args", f"한 번에 {MAX_PICK:,}개까지 할 수 있어요.", "too_many")
    if _last is None or args.get("scan") != _last.scan:
        raise MenuError("bad_args", "그 사이 다시 찾았어요. 목록을 새로 보고 골라 주세요.", "stale")
    if not all(0 <= i < len(_last.items) for i in ids):
        raise MenuError("bad_args", "목록에 없는 번호예요.")
    return {**args, "picked": [_last.items[i] for i in dict.fromkeys(ids)]}


_PICK = {"scan": "어느 찾기의 목록인지 (junk.result 의 scan)", "items": "고른 것의 번호 목록", "confirmed": "사람이 확인했으면 true"}


@menu("junk.hold", "찌꺼기·깨진 파일을 보관함으로", long=True, changes="files", group="junk", pre=_pick_args, args=_PICK)
def hold(args, job):
    """보관함으로 옮긴다 ([기록]에서 되돌린다). 옮기면 안 되는 곳의 것은 건너뛰고 이유를 준다."""
    from bangju.core import actlog
    from bangju.core.journal import MoveItem
    from bangju.engine.menu import history, search

    s = _settings()
    picked = [i for i in args["picked"] if not i.fix]  # 확장자만 안 맞는 멀쩡한 파일은 지우지 않고 고친다
    if not picked:
        raise MenuError("bad_args", "확장자가 안 맞는 파일은 [확장자 고치기]로 고쳐 주세요.", "fixable")
    job.progress(0, 0, "옮겨도 되는지 확인하는 중…")
    stay = {v.path: (v.reasons or ["옮기면 안 되는 곳이에요."])[0] for v in search._judge(s, [i.path for i in picked])
            if v.level in ("block", "danger")}
    go = [i for i in picked if i.path not in stay]
    if not go:
        raise MenuError("bad_args", "옮길 수 있는 것이 없어요. " + next(iter(stay.values())), "blocked")
    items = [MoveItem(i.path, i.size, "", f"{junk.KIND_LABEL[i.kind]}: {i.note}", only_if_empty=i.is_dir) for i in go]
    j = history._journal(s)
    try:
        batch, r = j.move_files("junk", "찌꺼기·깨진 파일 지우기", items,
                                lambda d, t: job.progress(d, t, f"보관함으로 옮기는 중… {d:,} / {t:,}"), job.cancelled)
    finally:
        j.close()
    if r.failed:
        actlog.write(f"(계산대) 찌꺼기 지우기: {len(go)}개 중 {r.ok}개, 실패 {len(r.failed)}개 "
                     + "; ".join(f"{p} ({why})" for p, why in r.failed[:5]))
    return {"batch": batch if r.ok else "", "ok": r.ok, "bytes": r.bytes, "asked": len(picked),
            "failed": [{"path": p, "why": w} for p, w in [*r.failed, *stay.items()][:200]],
            "failed_count": len(r.failed) + len(stay)}


@menu("junk.fix", "확장자 고치기", long=True, changes="files", group="junk", cancel=False, pre=_pick_args, args=_PICK)
def fix(args, job):
    """확장자를 실제 형식에 맞게 고친다. 같은 이름이 있으면 '이름 (1)'. 이름 바꾸기와 같은 곳은 막는다."""
    from bangju.core import actlog
    from bangju.engine.menu import history, rename

    picked = [i for i in args["picked"] if i.fix]
    if not picked:
        raise MenuError("bad_args", "확장자를 고칠 수 있는 것이 없어요.")
    j = history._journal(_settings())
    try:
        _plans, r = junk.fix_ext(picked, j, rename._guard().block,
                                 lambda d, t: job.progress(d, t, f"확장자를 고치는 중… {d:,} / {t:,}"))
    finally:
        j.close()
    if r.failed:
        actlog.write(f"(계산대) 확장자 고치기: {len(picked)}개 중 {r.ok}개, 실패 {len(r.failed)}개 "
                     + "; ".join(f"{p} ({why})" for p, why in r.failed[:5]))
    return {"batch": r.batch_id if r.ok else "", "ok": r.ok, "asked": len(picked),
            "failed": [{"path": p, "why": w} for p, w in r.failed[:200]], "failed_count": len(r.failed)}
