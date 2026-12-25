"""1.19.0: [중복 찾기] 메뉴 — 모아 안의 화면이 쓴다. 방주 창 [중복 찾기]와 같은 core/dupjob.py 가 일한다.

- dups.options : 찾을 폴더·찾을 것·기준 (방주 창에서 쓰던 것 그대로)
- dups.scan    : 찾기 (긴 일, 읽기만, 중지하면 거기까지 찾은 것을 준다). only = 이 파일과 같은 것만
- dups.result  : 찾은 묶음 (나눠 받기)
- dups.info    : 파일 하나의 자세한 이유와 남길 파일과의 비교 (1.19.1)
- dups.keep    : 이 묶음에서 남길 파일 바꾸기
- dups.regroup : 유사도 기준만 바꿔서 다시 묶기 (파일을 다시 읽지 않는다)
- dups.hold    : 고른 것을 보관함으로 — [기록]에서 되돌린다

옮길 것은 경로가 아니라 방금 찾은 목록의 번호로 받는다. 남길 파일은 옮기지 않고, 남길 파일이 그대로 있는지 옮기기 직전에 다시 본다.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from bangju.core import dupjob, explain, filetypes, winfs
from bangju.engine import MenuError
from bangju.engine.menu import menu, usage

MAX_FILES = 1500  # 한 번에 주는 파일 수 (묶음 하나가 이보다 커도 그 묶음은 다 준다)
MAX_PICK = 50_000


def _settings():
    from bangju.settings import Settings

    return Settings.load()


@dataclass
class _Last:
    scan: str
    args: dict
    state: str = "run"  # run · done · stopped(거기까지는 있음) · failed
    table: dupjob.Table | None = None


_last: _Last | None = None


def _norm(p: str) -> str:
    return winfs.norm(p)


@menu("dups.options", "중복 찾기: 찾을 곳과 기준")
def options(args, ctx):
    """{folders, keep: 이쪽을 남길 폴더, kind, kinds: [[이름, 보이는 글]], min_mb, compare, threshold, audio, fine, ffmpeg, last}."""
    from bangju.core import similar

    s = _settings()
    keep = {_norm(p) for p in s.preferred_folders}
    return {"folders": s.scan_folders, "keep": [p for p in s.scan_folders if _norm(p) in keep], "kind": s.scan_kind,
            "kinds": [[k, v[0]] for k, v in filetypes.SCAN_KINDS.items()], "min_mb": s.min_size_mb,
            "compare": s.compare_level, "threshold": s.similar_threshold, "audio": s.compare_audio, "fine": s.fine_audio,
            "ffmpeg": bool(similar.ffmpeg_available()),
            "last": {"scan": _last.scan, "state": _last.state, "only": _last.args["only"]} if _last else None}


def _scan_args(args: dict) -> dict:
    folders = args.get("folders")
    if not isinstance(folders, list) or not folders or not all(isinstance(p, str) and os.path.isabs(p) for p in folders):
        raise MenuError("bad_args", "찾을 폴더(folders)를 넣어 주세요.")
    folders = list(dict.fromkeys(os.path.normpath(p) for p in folders))
    if not any(os.path.isdir(p) for p in folders):
        raise MenuError("not_found", "그 폴더를 찾을 수 없어요. 옮겼거나 지웠을 수 있어요.")
    s = usage._settings()
    only = args.get("only") or ""
    if not isinstance(only, str) or (only and not os.path.isabs(only)):
        raise MenuError("bad_args", "only 는 파일 하나의 경로예요.")
    if only and not os.path.isfile(winfs.long_path(only)):
        raise MenuError("not_found", "그 파일을 찾을 수 없어요. 옮겼거나 지웠을 수 있어요.")
    kind, compare = args.get("kind", s.scan_kind), args.get("compare", "exact" if only else s.compare_level)
    if kind not in filetypes.SCAN_KINDS:
        raise MenuError("bad_args", f"찾을 것(kind)은 {' · '.join(filetypes.SCAN_KINDS)} 중에서 하나예요.")
    if compare not in ("exact", "similar"):
        raise MenuError("bad_args", "compare 는 exact · similar 중에서 하나예요.")
    try:
        min_mb, threshold = float(args.get("min_mb", s.min_size_mb)), int(args.get("threshold", s.similar_threshold))
    except (TypeError, ValueError):
        raise MenuError("bad_args", "min_mb·threshold 는 숫자여야 해요.") from None
    if not 0 <= min_mb <= 1_000_000 or not 50 <= threshold <= 100:
        raise MenuError("bad_args", "min_mb 는 0 이상, threshold 는 50~100 이에요.")
    keep = args.get("keep", None)
    if keep is not None and not (isinstance(keep, list) and all(isinstance(p, str) for p in keep)):
        raise MenuError("bad_args", "keep 은 폴더 목록이에요.")
    out = {"folders": folders, "only": os.path.normpath(only) if only else "", "kind": kind, "compare": compare,
           "min_mb": min_mb, "threshold": threshold, "audio": bool(args.get("audio", s.compare_audio)),
           "fine": bool(args.get("fine", s.fine_audio))}
    from bangju.engine import counter

    c = counter.current()
    if not only and args.get("remember", True) and c is not None and c.jobs.running("dups") is None:  # 다음에도 그대로 (방주 창과 같은 설정)
        s.scan_folders, s.scan_kind, s.min_size_mb, s.compare_level = folders, kind, min_mb, compare
        s.similar_threshold, s.compare_audio, s.fine_audio = threshold, out["audio"], out["fine"]
        if keep is not None:  # 여기 있는 폴더만 고친다. 다른 폴더에 정해 둔 것은 그대로
            here = {_norm(p) for p in folders}
            s.preferred_folders = [p for p in s.preferred_folders if _norm(p) not in here] + [
                p for p in folders if _norm(p) in {_norm(k) for k in keep}]
        s.save()
    return out


@menu("dups.scan", "중복 찾기", long=True, group="dups", pre=_scan_args,
      args={"folders": "찾을 폴더 (하위 폴더까지)", "keep": "그중 '이쪽을 남김' 폴더", "kind": " · ".join(filetypes.SCAN_KINDS),
            "min_mb": "이보다 작은 파일은 뺌 (MB)", "compare": "exact(똑같은 파일) · similar(비슷한 영상·이미지·소리도)",
            "threshold": "비슷하다고 볼 기준 (50~100%)", "audio": "비슷한 영상은 소리도 비교", "fine": "소리 정밀 검사 (느림)",
            "only": "이 파일과 같은 것만 찾기 (경로 하나)",
            "remember": "false 면 고른 폴더와 기준을 다음을 위해 기억하지 않는다 (다른 화면에서 한 폴더만 볼 때)"})
def scan(args, job):
    """읽기만. 찾은 것은 dups.result 로 받는다. 중지해도 거기까지 찾은 것이 있으면 state = stopped 로 남는다."""
    global _last
    from bangju.core.scanner import Cancelled

    s = _settings()
    s.compare_audio, s.fine_audio = args["audio"], args["fine"]  # 저장하지 않는다
    last = _last = _Last(job.id, args)
    kb = explain.Knowledge.load()
    job.progress(0, 0, "파일 목록을 모으는 중…")
    here = [""]
    try:
        out = dupjob.scan(s, args["folders"], args["kind"], int(args["min_mb"] * dupjob.MB), kb, args["compare"],
                          args["threshold"] / 100, job.cancelled, lambda text, v, m: job.progress(v, m, text),
                          lambda p: here.__setitem__(0, p), args["only"])
    except Cancelled as e:
        last.state = "failed"
        raise MenuError("cancelled", str(e) or "찾기를 중지했어요.") from None
    except BaseException:
        last.state = "failed"
        raise
    last.table = dupjob.Table(out, kb, s.recent_days, args["threshold"] / 100)
    last.state = "stopped" if out.stopped else "done"
    return {"scan": last.scan, "total": len(out.groups), "stopped": out.stopped}


def _table(args: dict) -> dupjob.Table:
    if _last is None or _last.table is None or args.get("scan") != _last.scan:
        raise MenuError("bad_args", "그 사이 다시 찾았어요. 목록을 새로 보고 골라 주세요.", "stale")
    return _last.table


def _group_row(t: dupjob.Table, g) -> dict:
    order = [g.keeper] + [i for i in range(len(g.files)) if i != g.keeper]
    files = []
    for i in order:
        f, me = g.files[i], i == g.keeper
        risk, feat = t.risks[f.path], g.feature(f.path)
        files.append([t.ids[f.path], f.path, f.size, int(f.mtime * 1000), risk.level, dupjob.sim_text(g, f, me),
                      feat.describe() if feat else "", [g.keep_reason or "남길 파일이에요."] if me else risk.reasons])
    return {"g": g.gid, "what": dupjob.what_text(g), "kind": g.files[g.keeper].kind, "similar": g.kind == "similar",
            "free": g.reclaimable, "files": files}


@menu("dups.result", "찾은 중복 보기", args={"offset": "몇 번째 묶음부터"})
def result(args, ctx):
    """{scan, state, args, about, tip, threshold, total, next, groups: [{g, what, kind, similar, free,
    files: [[번호, 경로, 크기, 바뀐 때(1970년부터 밀리초), 안전도, 유사도, 해상도·길이, 이유들]]}]}. 묶음의 첫 파일이 남길 것이다. next 0 = 끝."""
    last = _last
    if last is None:
        return {"scan": ""}
    head = {"scan": last.scan, "state": last.state, "args": last.args}
    if last.table is None:
        return head
    try:
        offset = max(0, int(args.get("offset") or 0))
    except (TypeError, ValueError):
        raise MenuError("bad_args", "offset 은 숫자여야 해요.") from None
    t = last.table
    groups = t.live()
    rows, n, at = [], 0, offset
    while at < len(groups) and (not rows or n + len(groups[at].files) <= MAX_FILES):
        rows.append(_group_row(t, groups[at]))
        n += len(groups[at].files)
        at += 1
    st = t.out.stats
    errors = st.errors + t.out.result.errors
    return {**head, "about": dupjob.about_text(t.out), "tip": [*errors[:30], *(f"{p} ({e})" for p, e in st.game_dirs[:30])],
            "threshold": round(t.threshold * 100), "total": len(groups), "next": at if at < len(groups) else 0, "groups": rows}


@menu("dups.info", "이 파일을 왜 중복으로 봤는지 자세히", args={"scan": "어느 찾기의 목록인지", "item": "파일의 번호"})
def info(args, ctx):
    """1.19.1, 읽기만. {item, other: 비교한 파일의 번호, why, keep: 저 파일을 남기는 이유, reasons: 안전도의 이유들, impact: 지우면,
    places: 아는 위치, rows: [[항목, 이 파일, 비교한 파일, 다른지]]}. 비교하는 것은 남길 파일 (남길 파일이면 묶음의 다음 파일)."""
    t = _table(args)
    n = args.get("item")
    hit = t.find(n) if type(n) is int else None
    if hit is None:
        raise MenuError("bad_args", "목록에 없는 번호예요.")
    g, f = hit
    g = next((x for x in t.live() if x.gid == g.gid), g)
    d = dupjob.details(g, f, t.risks[f.path], _settings().quarantine_name)
    return {**d, "item": n, "other": t.ids.get(d["other"], -1)}


@menu("dups.keep", "남길 파일 바꾸기", args={"scan": "어느 찾기의 목록인지", "items": "남길 파일의 번호 목록 (묶음마다 하나)"})
def keep(args, ctx):
    """목록만 바꾼다 (파일은 그대로). 바뀐 묶음들을 준다. 한 묶음의 것이 여럿이면 앞의 것."""
    t = _table(args)
    ids = args.get("items")
    if not isinstance(ids, list) or not ids or len(ids) > MAX_PICK or not all(type(n) is int and t.find(n) for n in ids):
        raise MenuError("bad_args", "목록에 없는 번호예요.")
    done = {}
    for n in ids:
        g = t.find(n)[0]
        if g.gid not in done:
            done[g.gid] = t.set_keeper(n)
    return {"scan": args["scan"], "groups": [_group_row(t, g) for g in t.live() if g.gid in done]}


@menu("dups.regroup", "유사도 기준만 바꿔서 다시 묶기", args={"scan": "어느 찾기의 목록인지", "threshold": "50~100"})
def regroup(args, ctx):
    """파일을 다시 읽지 않는다. 목록은 dups.result 로 다시 받는다."""
    t = _table(args)
    v = args.get("threshold")
    if type(v) is not int or not 50 <= v <= 100:
        raise MenuError("bad_args", "threshold 는 50~100 이에요.")
    if t.out.compare != "similar":
        raise MenuError("bad_args", "똑같은 파일만 찾은 목록이에요. '비슷한 것도'로 다시 찾아 주세요.")
    t.regroup(v / 100, _settings().preferred_folders)
    return {"total": len(t.groups)}


def _hold_args(args: dict) -> dict:
    ids = args.get("items")
    if not isinstance(ids, list) or not ids or not all(type(i) is int for i in ids):
        raise MenuError("bad_args", "고른 것의 번호(items)를 보내 주세요.")
    if len(ids) > MAX_PICK:
        raise MenuError("bad_args", f"한 번에 {MAX_PICK:,}개까지 할 수 있어요.", "too_many")
    t = _table(args)
    picked = [t.find(i) for i in dict.fromkeys(ids)]
    if None in picked:
        raise MenuError("bad_args", "목록에 없는 번호예요.")
    return {**args, "picked": picked, "table": t}


@menu("dups.hold", "중복 파일을 보관함으로", long=True, changes="files", group="dups", pre=_hold_args,
      args={"scan": "어느 찾기의 목록인지 (dups.result 의 scan)", "items": "고른 파일의 번호 목록 (남길 파일은 옮기지 않는다)",
            "danger": "'위험'으로 나온 것도 옮기려면 true (아니면 건너뜀)", "confirmed": "사람이 확인했으면 true"})
def hold(args, job):
    """보관함으로 옮긴다 ([기록]에서 되돌린다). 남길 파일이 없어졌거나 바뀌었으면 그 묶음은 옮기지 않는다."""
    from bangju.core import actlog
    from bangju.core.journal import MoveItem
    from bangju.engine.menu import history, search

    s, t = _settings(), args["table"]
    job.progress(0, 0, "남길 파일이 그대로 있는지 확인하는 중…")
    picked, stay = dupjob.check(args["picked"])
    # 옮기면 안 되는 곳은 방주의 다른 화면과 같은 판단으로 (윈도우·프로그램 폴더, 켜져 있는 프로그램, 게임 폴더 안 등)
    seen = {v.path: v for v in search._judge(s, [f.path for _g, f in picked])} if picked else {}
    go = []
    for g, f in picked:
        risk, v = t.risks[f.path], seen.get(f.path)
        if v is not None and v.level == "block":
            stay.append((f.path, (v.reasons or ["옮기면 안 되는 곳이에요."])[0]))
        elif not args.get("danger") and risk.level == "danger":
            stay.append((f.path, risk.reasons[0]))
        elif not args.get("danger") and v is not None and v.level == "danger":
            stay.append((f.path, v.reasons[0]))
        else:
            go.append((g, f))
    if not go:
        raise MenuError("bad_args", "옮길 수 있는 것이 없어요. " + (stay[0][1] if stay else ""), "blocked")
    j = history._journal(s)
    try:
        batch, r = j.move_files("duplicates", "중복 지우기",
                                [MoveItem(f.path, f.size, g.digest, dupjob.move_reason(g, f)) for g, f in go],
                                lambda d, n: job.progress(d, n, f"보관함으로 옮기는 중… {d:,} / {n:,}"), job.cancelled)
    finally:
        j.close()
    with t.lock:  # 그 자리에 아직 있는 것(중지·실패)은 Table.live 가 다시 넣는다
        t.moved |= {f.path for _g, f in args["picked"]}
    if r.failed:
        actlog.write(f"(계산대) 중복 지우기: {len(go)}개 중 {r.ok}개, 실패 {len(r.failed)}개 "
                     + "; ".join(f"{p} ({why})" for p, why in r.failed[:5]))
    return {"batch": batch if r.ok else "", "ok": r.ok, "bytes": r.bytes, "asked": len(args["picked"]),
            "failed": [{"path": p, "why": w} for p, w in [*r.failed, *stay][:200]], "failed_count": len(r.failed) + len(stay)}
