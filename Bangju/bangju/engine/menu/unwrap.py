"""1.21.0: [하위 폴더 풀기] 메뉴 — 모아 안의 화면이 쓴다. 방주 창 [폴더 다듬기]와 같은 core/folders.py 가 일한다.

- unwrap.options : 마지막에 본 폴더와 방식 (방주 창에서 쓰던 것 그대로)
- unwrap.scan    : 그 폴더의 하위 폴더와 안에 든 것 읽기 (긴 일, 읽기만, 중지할 수 있음). 결과가 목록이다
- unwrap.preview : 고른 것을 풀면 이름이 어떻게 되는지 (읽기만)
- unwrap.run     : 고른 하위 폴더 안의 것을 한 칸 위로 — [기록]에서 한 번에 되돌린다

풀 것은 경로가 아니라 방금 읽은 목록의 번호로 받는다 (읽지 않은 폴더를 건드릴 길이 없게). 하위 폴더를 통째로 지우는 것은 search.hold(place: folders).
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from bangju.core import folders, winfs
from bangju.engine import MenuError
from bangju.engine.menu import menu, usage

MAX_PICK = 5000
MAX_OPEN = 200  # 펼친 폴더 수
CHILD_LIMIT = 200  # 하위 폴더 하나에 보여 줄 '꺼낼 것' 수 (방주 창과 같음)


def _settings():
    from bangju.settings import Settings

    return Settings.load()


def judge(s):
    """풀어도 되는지 볼 때 쓰는 것 ([파일 찾기]의 '보관함으로'와 같은 자료)."""
    from bangju.core import gamecache, usagehold

    return usagehold.Judge(None, games=gamecache.folders(), **usage.judge_facts(s))


def read(s, folder: str, mode: str, cancel, progress) -> folders.ListResult:
    """하위 폴더 읽기 + 풀어도 되는지 (방주 창과 모아가 같이 쓴다)."""
    r = folders.list_subfolders(folder, s.excluded_folders, s.excluded_names, s.protected_folders, s.quarantine_name,
                                cancel, progress, mode)
    if r.folders:
        folders.judge_all(r.folders, judge(s))
    return r


@dataclass
class _Last:
    scan: str
    folder: str
    mode: str
    res: folders.ListResult
    rows: list[folders.SubFolder]


_last: _Last | None = None  # 마지막으로 읽은 것


@menu("unwrap.options", "하위 폴더 풀기: 볼 폴더와 방식")
def options(args, ctx):
    """{folder(마지막에 본 폴더, 없으면 ""), suggest(다운로드 폴더), mode, modes: [[이름, 보이는 글, 설명]]}."""
    from bangju.engine.menu.junk import downloads_folder

    s = _settings()
    return {"folder": s.unwrap_folder if os.path.isdir(s.unwrap_folder) else "", "suggest": downloads_folder(),
            "mode": s.unwrap_mode if s.unwrap_mode in folders.MODES else "one",
            "modes": [[m, *folders.MODE_TEXT[m]] for m in folders.MODES]}


def _mode(args: dict) -> str:
    m = args.get("mode")
    if m not in folders.MODES:
        raise MenuError("bad_args", f"방식(mode)은 {' · '.join(folders.MODES)} 중 하나예요.")
    return m


def _scan_args(args: dict) -> dict:
    p = args.get("folder")
    if not isinstance(p, str) or not os.path.isabs(p):
        raise MenuError("bad_args", "하위 폴더가 들어 있는 폴더(folder)를 알려 주세요.")
    p, mode = os.path.normpath(p), _mode(args)
    s = usage._settings()
    try:
        folders.check_parent(p, s.excluded_folders, s.protected_folders, s.quarantine_name)
    except folders.UnwrapError as e:
        raise MenuError("bad_args" if os.path.isdir(p) else "not_found", str(e)) from None
    from bangju.engine import counter

    c = counter.current()
    if args.get("remember") is not False and c is not None and c.jobs.running("unwrap") is None:
        s.unwrap_folder, s.unwrap_mode = p, mode  # 다음에도 그대로 (방주 창과 같은 설정)
        s.save()
    return {"folder": p, "mode": mode}


@menu("unwrap.scan", "하위 폴더와 안에 든 것 읽기", long=True, group="unwrap", pre=_scan_args, about="folder",
      args={"folder": "하위 폴더가 들어 있는 폴더", "mode": "one(한 단계만) · flat(파일만 모두)",
            "remember": "false 면 이 폴더와 방식을 기억하지 않는다"})
def scan(args, job):
    """읽기만. {scan, folder, mode, skipped: [{path, why}], skipped_count, errors, items: [[번호, 이름, 경로, 파일 수, 폴더 수, 크기, 바뀐 때,
    한 단계만 꺼낼 때 수, 파일만 꺼낼 때 수(-1 = 읽지 않음), {방식: [등급, [이유]]}]]}. 등급은 ok · caution · danger · block(못 풂).
    flat 으로 읽으면 one 으로도 볼 수 있다 (거꾸로는 다시 읽어야 한다)."""
    global _last
    job.progress(0, 0, "하위 폴더를 살펴보는 중…")
    try:
        r = read(_settings(), args["folder"], args["mode"], job.cancelled,
                 lambda name: job.progress(0, 0, f"'{name}' 안을 살펴보는 중…"))
    except folders.UnwrapError as e:
        raise MenuError("failed", str(e)) from None
    last = _last = _Last(job.id, args["folder"], args["mode"], r, r.folders)  # 다 읽은 뒤에만 바꾼다 (중지하면 앞의 목록 그대로)
    return _table_rows(last)


def _table_rows(last: _Last) -> dict:
    r, deep = last.res, last.mode == "flat"
    return {"scan": last.scan, "folder": last.folder, "mode": last.mode, "errors": len(r.errors), "skipped_count": len(r.skipped),
            "skipped": [{"path": p, "why": w} for p, w in r.skipped[:50]],
            "items": [[n, sf.name, sf.path, sf.files, sf.dirs, sf.size, usage._when(sf.mtime), len(sf.top), len(sf.deep) if deep else -1,
                       {m: [lv, why] for m, (lv, why) in sf.verdicts.items()}] for n, sf in enumerate(last.rows)]}


def _table(args: dict) -> tuple[_Last, str]:
    mode = _mode(args)
    if _last is None or args.get("scan") != _last.scan:
        raise MenuError("bad_args", "그 사이 다시 읽었어요. 목록을 새로 보고 골라 주세요.", "stale")
    if mode == "flat" and _last.mode != "flat":
        raise MenuError("bad_args", "안쪽 깊은 곳의 파일은 아직 읽지 않았어요. 다시 읽어 주세요.", "deep")
    return _last, mode


def _numbers(args: dict, name: str, most: int, need: bool) -> list[int]:
    ids = args.get(name)
    if ids is None and not need:
        return []
    if not isinstance(ids, list) or (need and not ids) or not all(type(i) is int for i in ids):
        raise MenuError("bad_args", f"고른 폴더의 번호({name})를 보내 주세요.")
    if len(ids) > most:
        raise MenuError("bad_args", f"한 번에 {most:,}개까지 할 수 있어요.", "too_many")
    if not all(0 <= i < len(_last.rows) for i in ids):
        raise MenuError("bad_args", "목록에 없는 번호예요.")
    return list(dict.fromkeys(ids))


def _preview_args(args: dict) -> dict:
    try:
        last, mode = _table(args)
    except MenuError as e:
        if e.reason in ("stale", "deep"):
            return {"again": e.reason}
        raise
    return {"last": last, "mode": mode, "ids": _numbers(args, "items", MAX_PICK, False), "open": _numbers(args, "open", MAX_OPEN, False)}


_PICK = {"scan": "어느 읽기의 목록인지 (unwrap.scan 의 답에 있는 scan)", "mode": "one · flat", "items": "고른 하위 폴더의 번호 (푸는 차례대로)"}


@menu("unwrap.preview", "풀면 이름이 어떻게 되는지 보기", pre=_preview_args, args={**_PICK, "open": "안에 든 것까지 볼 폴더의 번호"})
def preview(args, ctx):
    """읽기만. {folders, moves, bytes, renamed(이름이 겹쳐 바뀔 것), open: {번호: {total, rows: [[안에서의 경로, 폴더인지, 크기, 새 이름, 어떻게]]}}}.
    어떻게: "" 그대로 · same(하위 폴더와 이름이 같아서 폴더를 치운 뒤 그대로) · new(겹쳐서 바뀜). 고르지 않은 폴더는 새 이름이 "".
    다시 읽어야 하면 {again: stale(그 사이 다시 읽었거나 방주가 꺼졌다 켜짐) · deep(깊은 곳을 안 읽었음)}."""
    if args.get("again"):
        return {"again": args["again"]}
    last, mode = args["last"], args["mode"]
    chosen = [last.rows[i] for i in args["ids"]]
    names = folders.plan_names(last.folder, chosen, mode) if chosen else {}
    out = {}
    for i in args["open"]:
        kids = last.rows[i].children(mode)
        rows = []
        for c in kids[:CHILD_LIMIT]:
            pl = names.get(c.src)
            how = "" if pl is None else "same" if pl.temp else "new" if pl.final != c.name else ""
            rows.append([c.rel, c.is_dir, c.size, pl.final if pl else "", how])
        out[str(i)] = {"total": len(kids), "rows": rows}
    return {"folders": len(chosen), "moves": sum(len(sf.children(mode)) for sf in chosen), "bytes": sum(sf.size for sf in chosen),
            "renamed": folders.renamed(chosen, mode, names), "open": out}


def _run_args(args: dict) -> dict:
    last, mode = _table(args)
    s = usage._settings()
    if s.unwrap_mode != mode:  # 읽은 뒤에 방식을 바꿨으면 그것을 기억한다
        s.unwrap_mode = mode
        s.save()
    return {**args, "last": last, "mode": mode, "ids": _numbers(args, "items", MAX_PICK, True)}


@menu("unwrap.run", "하위 폴더 풀기", long=True, changes="files", group="unwrap", pre=_run_args,
      args={**_PICK, "danger": "'위험'으로 나온 폴더도 풀려면 true (아니면 건너뜀)", "confirmed": "사람이 확인했으면 true"})
def run(args, job):
    """안의 것을 한 칸 위로 꺼내고 빈 폴더는 보관함으로 ([기록]에서 한 번에 되돌린다). 덮어쓰지 않고 '이름 (1)'.
    못 푸는 곳은 풀기 직전에 다시 봐서 건너뛴다. {batch, ok, bytes, folders(다 푼 폴더 수), renamed, failed, failed_count, left, left_count}."""
    from bangju.core import actlog
    from bangju.engine.menu import history

    last, mode, s = args["last"], args["mode"], _settings()
    job.progress(0, 0, "풀어도 되는지 확인하는 중…")
    picked = [last.rows[i] for i in args["ids"]]
    now, app_data = judge(s), folders.app_data_dirs()
    go, left = [], []
    for sf in picked:
        level, why = folders.verdict(sf, mode, now, app_data)
        if level == "block" or (level == "danger" and args.get("danger") is not True):
            left.append((sf.path, why[0]))
        else:
            go.append(sf)
    if not go:
        raise MenuError("bad_args", "풀 수 있는 폴더가 없어요. " + left[0][1], "blocked")
    j = history._journal(s)
    try:
        out = folders.run_unwrap(j, last.folder, go, mode, lambda d, t: job.progress(d, t, f"꺼내는 중… {d:,} / {t:,}"), job.cancelled)
    finally:
        j.close()
    r = out.res
    left += out.folders_left
    if r.failed or out.folders_left:
        actlog.write(f"(계산대) 하위 폴더 풀기: 폴더 {len(go)}개 중 {out.folders_done}개, 꺼낸 것 {r.ok}개, 실패 {len(r.failed)}개 "
                     + "; ".join(f"{p} ({why})" for p, why in [*r.failed, *out.folders_left][:5]))
    did = r.ok or out.folders_done
    return {"batch": out.batch_id if did else "", "ok": r.ok, "bytes": r.bytes, "folders": out.folders_done, "asked": len(picked),
            "renamed": out.renamed, "failed": [{"path": p, "why": w} for p, w in r.failed[:200]],
            "failed_count": len(r.failed), "left": [{"path": p, "why": w} for p, w in left[:200]], "left_count": len(left)}
