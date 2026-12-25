"""1.13.0: [이름 바꾸기] 메뉴 — 모아 안의 이름 바꾸기가 쓴다. 방주 창과 같은 core/renamer.py 가 일한다.

- rename.collect : 고른 파일·폴더를 목록에 넣을 줄로 (폴더 안의 파일로 풀기도)
- rename.preview : 새 이름 미리 보기 (파일은 안 건드림)
- rename.apply   : 이름 바꾸기 — 미리 본 것과 같을 때만. [기록]에서 되돌린다

목록은 손님(모아)이 들고 있고 물을 때마다 다 보낸다. 방주는 쓰지 않으면 꺼지기 때문에 여기에 두면 목록이 사라진다.
"""

from __future__ import annotations

import os
import threading

from bangju.core import renamer
from bangju.engine import MenuError
from bangju.engine.menu import menu

MAX_FILES = 10_000  # 한 번에 (주문서 한 줄 4MB 안에 들어오게)
MAX_FAILED = 200
DATE_SECONDS = 1.5  # 미리 보기 한 번에 사진 날짜를 읽는 시간 (넘으면 다음 물음에서 이어서)

_dates = renamer.TakenDates()
_dates_lock = threading.Lock()  # 짧은 일은 여러 스레드에서 돈다


def _settings():
    from bangju.settings import Settings

    return Settings.load()


def _guard() -> renamer.Guard:
    from bangju.core import gamecache

    return renamer.Guard(_settings().quarantine_name, gamecache.folders())


def _paths_args(args: dict) -> dict:
    paths = args.get("paths")
    if not isinstance(paths, list) or not paths or not all(isinstance(p, str) and p.strip() for p in paths):
        raise MenuError("bad_args", "이름을 바꿀 파일이나 폴더(paths)를 골라 주세요.")
    if len(paths) > MAX_FILES:
        raise MenuError("bad_args", f"한 번에 {MAX_FILES:,}개까지 할 수 있어요.", "too_many")
    if not all(os.path.isabs(p) for p in paths):
        raise MenuError("bad_args", "경로는 드라이브부터 다 적어 주세요.")
    return {**args, "paths": [os.path.normpath(p) for p in paths]}


def _plan_args(args: dict) -> dict:
    a = _paths_args(args)
    a["order"] = str(args.get("order") or "added")
    if a["order"] not in renamer.ORDERS:
        raise MenuError("bad_args", f"순서(order)는 {' · '.join(renamer.ORDERS)} 중 하나예요.")
    opts = args.get("options")
    opts = {} if opts is None else opts
    if not isinstance(opts, dict):
        raise MenuError("bad_args", "방법(options)은 {…} 모양이어야 해요.")
    try:
        a["options"] = renamer.Options.from_dict(opts)
    except ValueError as e:
        raise MenuError("bad_args", str(e)) from None
    return a


@menu("rename.collect", "이름 바꿀 파일 모으기", pre=_paths_args,
      args={"paths": "파일·폴더 경로 목록", "inside": "폴더는 어떻게: 비우면 폴더 이름을 바꿀 줄로 · files 바로 안의 파일로 · "
                                             "deep 하위 폴더까지 안의 파일로"})
def collect(args, ctx):
    """{rows: [{path, dir}], missing: 없는 것 수, cut: 너무 많아서 앞의 것만 넣었는지}."""
    from bangju.core import winfs

    inside = str(args.get("inside") or "")
    if inside not in ("", "files", "deep"):
        raise MenuError("bad_args", "inside 는 files 나 deep 이에요.")
    rows, seen, missing, cut = [], set(), 0, False

    def put(path: str, is_dir: bool) -> bool:
        k = winfs.norm(path)
        if k not in seen:
            if len(rows) >= MAX_FILES:
                return False
            seen.add(k)
            rows.append({"path": path, "dir": is_dir})
        return True

    for p in args["paths"]:
        ctx.check()
        lp = winfs.long_path(p)
        if not os.path.lexists(lp):
            missing += 1
        elif not os.path.isdir(lp) or not inside:
            cut = not put(p, os.path.isdir(lp)) or cut
        else:
            for f in renamer.files_in(p, subfolders=inside == "deep", limit=MAX_FILES + 1):
                if not put(f, False):
                    cut = True
                    break
    return {"rows": rows, "missing": missing, "cut": cut}


def _make(a: dict, progress=None, seconds: float | None = None):
    """(순서대로 새 이름, 사진 날짜를 어디까지 읽었는지). 다 못 읽었으면 새 이름은 None."""
    o: renamer.Options = a["options"]
    if a["order"] == "taken" or o.date_mode == "taken":
        with _dates_lock:
            got, total = _dates.warm(a["paths"], seconds, progress)
        if got < total:
            return None, (got, total)
    return renamer.plan(renamer.ordered(a["paths"], a["order"], _dates), o, _dates, _guard().block), None


_ARGS = {"paths": f"파일·폴더 경로 목록 (최대 {MAX_FILES:,}개)", "order": "번호를 매기는 순서: " + " · ".join(renamer.ORDERS),
         "options": "바꾸는 방법 {find, replace, regex, match_case, cut_front, cut_back, strip_brackets, tidy_spaces, case, "
                    "date_mode, date_format, date_pos, date_sep, number, number_pos, number_start, number_step, number_digits, "
                    "number_sep, prefix, suffix, ext_mode, ext_value} — 쓰는 것만"}


@menu("rename.preview", "새 이름 미리 보기", pre=_plan_args, args=_ARGS)
def preview(args, ctx):
    """{rows: [[paths 에서 몇 번째, 새 이름, 상태, 메모, 폴더인지, 알려 줄 것]], counts, digest}.
    상태: ok 바뀜 · same 그대로 · conflict 겹침 · bad 쓸 수 없음.
    사진 날짜를 아직 다 못 읽었으면 {reading: [읽은 것, 모두]} 만 — 한 번 더 물으면 이어서 읽는다."""
    plans, reading = _make(args, seconds=DATE_SECONDS)
    if plans is None:
        return {"reading": list(reading)}
    at = {}
    for i, p in enumerate(args["paths"]):
        at.setdefault(p, i)
    g = _guard()
    rows, counts, warned = [], {"ok": 0, "same": 0, "conflict": 0, "bad": 0}, 0
    for pl in plans:
        counts[pl.status] += 1
        warn = g.warn(pl.src) if pl.status == "ok" else ""
        warned += bool(warn)
        rows.append([at[pl.src], pl.new_name, pl.status, pl.note, pl.is_dir, warn])
    return {"rows": rows, "counts": counts, "warned": warned, "digest": renamer.digest(plans)}


@menu("rename.apply", "이름 바꾸기", long=True, changes="files", group="rename", cancel=False, pre=_plan_args,
      args={**_ARGS, "digest": "미리 보기가 준 표시 — 그 사이 파일이 바뀌어 새 이름이 달라졌으면 바꾸지 않는다",
            "confirmed": "사람이 확인했으면 true"})
def apply(args, job):
    """미리 본 것 중 '바뀜'인 것만 바꾼다. 결과의 paths = 보낸 순서 그대로 지금 경로 (목록을 이어서 쓰게)."""
    from bangju.core import actlog
    from bangju.engine.menu.history import _journal

    job.progress(0, 0, "새 이름을 확인하는 중…")
    plans, _ = _make(args, lambda d, t: job.progress(d, t, f"사진 날짜를 읽는 중… {d:,} / {t:,}"))
    todo = [p for p in plans if p.status == "ok"]
    if str(args.get("digest") or "") != renamer.digest(plans):
        raise MenuError("bad_args", "그 사이 파일이 바뀌어서 새 이름이 달라졌어요. 다시 확인해 주세요.", "stale")
    if not todo:
        raise MenuError("bad_args", "이름이 바뀌는 파일이 없어요.")
    j = _journal()
    try:
        res = renamer.apply(plans, j, renamer.batch_title(plans),
                            lambda d, t: job.progress(d, t, f"이름을 바꾸는 중… {d:,} / {t:,}"))
    finally:
        j.close()
    if res.failed:
        actlog.write(f"(계산대) 이름 바꾸기: {len(todo)}개 중 {res.ok}개, 실패 {len(res.failed)}개 "
                     + "; ".join(f"{p} ({why})" for p, why in res.failed[:5]))
    return {"batch": res.batch_id if res.ok else "", "ok": res.ok, "asked": len(todo),
            "failed": [{"path": p, "why": w} for p, w in res.failed[:MAX_FAILED]], "failed_count": len(res.failed),
            "paths": renamer.after(args["paths"], plans, res)}
