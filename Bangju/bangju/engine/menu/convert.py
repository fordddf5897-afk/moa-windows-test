"""1.14.0: [파일 변환] 메뉴 — 모아 안의 파일 변환이 쓴다. 방주 창과 같은 core/convertjob.py·convert.py 가 일한다.

- convert.tools   : 고를 수 있는 것(형식·크기·소리 …)과 ffmpeg·AI 부품이 있는지
- convert.collect : 고른 파일·폴더에서 바꿀 수 있는 파일만
- convert.info    : 목록의 '형식' 칸 (코덱·해상도·소리 언어) — 오래 걸리면 읽은 데까지만
- convert.details : 원본 ↔ 새 파일 비교, 오디오 트랙
- convert.run     : 변환 시작 (긴 일, 중지할 수 있음)
- convert.status  : 지금 하는(마지막으로 한) 변환의 파일마다 결과

원본은 그대로 두고 새 파일을 만든다. 원본을 보관함으로 옮기는 것은 골랐을 때만이고 [기록]에서 되돌린다.
목록은 손님(모아)이 들고 있다. 결과는 진행 알림에 다 싣지 않고 convert.status 로 받아 간다 (화면을 나갔다 와도 이어서 보이게).
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field

from bangju.core import convert, convertjob, winfs
from bangju.engine import MenuError
from bangju.engine.menu import menu

MAX_FILES = 5000
INFO_SECONDS = 1.5  # 한 번 물을 때 형식을 읽는 시간


def _settings():
    from bangju.settings import Settings

    return Settings.load()


def _paths_args(args: dict) -> dict:
    paths = args.get("paths")
    if not isinstance(paths, list) or not paths or not all(isinstance(p, str) and p.strip() for p in paths):
        raise MenuError("bad_args", "변환할 파일(paths)을 골라 주세요.")
    if len(paths) > MAX_FILES:
        raise MenuError("bad_args", f"한 번에 {MAX_FILES:,}개까지 할 수 있어요.", "too_many")
    if not all(os.path.isabs(p) for p in paths):
        raise MenuError("bad_args", "경로는 드라이브부터 다 적어 주세요.")
    return {**args, "paths": [os.path.normpath(p) for p in paths]}


# ---------------------------------------------------------------- 고를 수 있는 것
@menu("convert.tools", "파일 변환에 쓰는 프로그램 보기")
def tools(args, ctx):
    """{choices, ffmpeg: '' 없음 · pc PC에 깔린 것 · part 방주 부품, nvenc, ai: 부품 경로, ai_dir, ai_page}."""
    ff = convert.find_ffmpeg()
    where = "" if not ff else "part" if os.path.basename(os.path.dirname(ff)) == "binaries" else "pc"
    return {"choices": convertjob.choices(), "ffmpeg": where,
            "nvenc": bool(ff) and "h264_nvenc" in convert.encoders(ff),
            "ai": convert.find_ai_tool() or "", "ai_dir": convert.ai_folder(), "ai_page": convert.AI_PAGE}


# ---------------------------------------------------------------- 목록
@menu("convert.collect", "변환할 파일 모으기", pre=_paths_args,
      args={"paths": "파일·폴더 경로 목록 (폴더는 하위 폴더까지 안의 파일로)"})
def collect(args, ctx):
    """{rows: [{path, kind: image·video·audio, size}], skipped: 바꿀 수 없는 파일 수, missing, cut}."""
    from bangju.core import renamer

    rows, seen, skipped, missing, cut = [], set(), 0, 0, False

    def put(path: str) -> bool:
        k = winfs.norm(path)
        if k not in seen:
            if len(rows) >= MAX_FILES:
                return False
            seen.add(k)
            try:
                size = os.path.getsize(winfs.long_path(path))
            except OSError:
                size = 0
            rows.append({"path": path, "kind": convert.kind_of(path), "size": size})
        return True

    for p in args["paths"]:
        ctx.check()
        lp = winfs.long_path(p)
        if os.path.isdir(lp):
            for f in renamer.files_in(p, lambda x: bool(convert.kind_of(x)), True, MAX_FILES + 1):
                if not put(f):
                    cut = True
                    break
        elif not os.path.isfile(lp):
            missing += 1
        elif not convert.kind_of(p):
            skipped += 1
        else:
            cut = not put(p) or cut
    return {"rows": rows, "skipped": skipped, "missing": missing, "cut": cut}


_infos: dict[tuple, convert.MediaInfo] = {}  # 읽은 영상·소리 정보 (크기·수정한 때가 같으면 다시 안 읽는다)
_infos_lock = threading.Lock()


def _info(ff: str, path: str) -> convert.MediaInfo:
    try:
        st = os.stat(winfs.long_path(path))
        key = (winfs.norm(path), st.st_size, st.st_mtime_ns)
    except OSError:
        return convert.MediaInfo()
    with _infos_lock:
        got = _infos.get(key)
    if got is None:
        got = convert.probe_info(ff, path)
        with _infos_lock:
            if len(_infos) > 2 * MAX_FILES:
                _infos.clear()
            _infos[key] = got
    return got


@menu("convert.info", "파일 형식 읽기", pre=_paths_args, args={"paths": "파일 경로 목록"})
def info(args, ctx):
    """{rows: [{desc, sounds: 소리 수, langs: [언어 코드]}]}. 1.5초 동안 읽은 데까지만 — 나머지는 이어서 묻는다."""
    ff = convert.find_ffmpeg()
    end = time.monotonic() + INFO_SECONDS
    rows = []
    for p in args["paths"]:
        ctx.check()
        if rows and time.monotonic() > end:
            break
        r = {"desc": "", "sounds": 0, "langs": []}
        try:
            if convert.kind_of(p) == "image":
                r["desc"] = convert.image_info(p)
            elif ff:
                m = _info(ff, p)
                r = {"desc": m.describe() or "읽지 못함", "sounds": len(m.audio),
                     "langs": [c for c in dict.fromkeys((a.lang or "").lower() for a in m.audio) if convert.lang_name(c)]}
            else:
                r["desc"] = os.path.splitext(p)[1].lstrip(".").upper()
        except Exception:  # noqa: BLE001 - 못 읽는 파일이 하나 있어도 나머지는 보여 준다
            r["desc"] = "읽지 못함"
        rows.append(r)
    return {"rows": rows, "lang_names": {c: convert.lang_name(c) for r in rows for c in r["langs"]}}


def _details_args(args: dict) -> dict:
    p = args.get("path")
    if not isinstance(p, str) or not os.path.isabs(p):
        raise MenuError("bad_args", "파일(path)을 골라 주세요.")
    dst = args.get("dst") or ""
    if not isinstance(dst, str) or (dst and not os.path.isabs(dst)):
        raise MenuError("bad_args", "새 파일(dst) 경로가 잘못됐어요.")
    try:
        o = convertjob.media_options({k: args[k] for k in ("audio", "audio_lang") if k in args})
        o.tracks = _tracks_of(args.get("tracks"))
    except ValueError as e:
        raise MenuError("bad_args", str(e)) from None
    return {"path": os.path.normpath(p), "dst": os.path.normpath(dst) if dst else "", "media": o}


def _tracks_of(v) -> list[int] | None:
    if v is None:
        return None
    if not isinstance(v, list) or len(v) > 200 or not all(type(i) is int and i >= 0 for i in v):
        raise ValueError("소리 번호(tracks)는 0부터 세는 숫자 목록이에요.")
    return list(v)


@menu("convert.details", "원본과 새 파일 비교", pre=_details_args,
      args={"path": "원본", "dst": "새 파일 (아직 없으면 비움)", "audio": "오디오 트랙 규칙", "audio_lang": "규칙에서 고른 언어",
            "tracks": "이 파일만 따로 고른 소리 번호 (순서대로, 맨 앞이 기본)"})
def details(args, ctx):
    """{rows: [[항목, 원본, 새 파일, 다른지]], tracks: [{index, label}] 담을 것 먼저, keep: 담을 소리 수, text}."""
    p, dst = args["path"], args["dst"]
    there = os.path.isfile(winfs.long_path(p))
    if dst and not os.path.isfile(winfs.long_path(dst)):
        dst = ""
    kept, percent = (_last.sources.get(winfs.norm(p)) if _last and not there and dst else None) or (None, None)
    if not there and kept is None:
        raise MenuError("not_found", "그 파일을 찾을 수 없어요. 옮겼거나 지웠을 수 있어요.")
    ff = convert.find_ffmpeg()
    m = _info(ff, p) if there and ff and convert.kind_of(p) != "image" else None
    src_rows = kept if kept is not None else convert.media_details(m, p) if m is not None else convert.details(p)
    if not dst:
        dst_rows = []
    elif ff and convert.kind_of(dst) != "image":
        dst_rows = convert.media_details(_info(ff, dst), dst)
    else:
        dst_rows = convert.details(dst)
    out = {"rows": [list(r) for r in convertjob.compare(p, src_rows, dst, dst_rows, percent)], "tracks": [], "keep": 0, "text": ""}
    if m is not None and m.audio:
        keep, rest = convertjob.tracks_view(args["media"], m)
        out["tracks"] = [{"index": i, "label": m.audio[i].label(default_text="원래 기본")} for i in keep + rest]
        out["keep"] = len(keep)
        out["text"] = convertjob.tracks_text(args["media"], m)
    return out


# ---------------------------------------------------------------- 변환
@dataclass
class _Last:
    """지금 하는(마지막으로 한) 변환. 화면을 나갔다 와도, 중지해도 어디까지 했는지 보이게."""
    job: str
    paths: list[str]
    rows: list = field(default_factory=list)  # [몇 번째, 성공, 새 파일, 용량, 원본의 %, 메모]
    at: int = 0
    frac: float = 0.0
    state: str = "run"  # run · done · stopped · failed
    note: str = ""
    batch: str = ""
    moved: list[int] = field(default_factory=list)
    sources: dict[str, tuple[list, int | None]] = field(default_factory=dict)  # 보관함으로 갈 원본의 자세한 정보 (옮긴 뒤에도 비교하게)


_last: _Last | None = None


def originals_that_stay(settings, paths: list[str]) -> dict[str, str]:
    """보관함으로 옮기면 안 되는 원본과 이유 — 못 옮기는 곳과 '위험'(게임 폴더 안·세이브 등). 판단은 usagehold 한 곳."""
    from bangju.engine.menu import search

    return {v.path: (v.reasons or ["옮기면 안 되는 곳이에요."])[0] for v in search._judge(settings, paths)
            if v.level in ("block", "danger")}


def _run_args(args: dict) -> dict:
    a = _paths_args(args)
    a["paths"] = list({winfs.norm(p): p for p in a["paths"]}.values())
    if not all(convert.kind_of(p) for p in a["paths"]):
        raise MenuError("bad_args", "바꿀 수 없는 파일이 들어 있어요.")
    out_dir = args.get("out_dir") or ""
    if not isinstance(out_dir, str) or (out_dir and not (os.path.isabs(out_dir) and os.path.isdir(out_dir))):
        raise MenuError("bad_args", "저장할 폴더를 찾을 수 없어요. 다시 골라 주세요.", "no_dir")
    tracks = {} if args.get("tracks") is None else args["tracks"]
    try:
        if not isinstance(tracks, dict):
            raise ValueError("파일마다 고른 소리(tracks)는 {경로: [번호]} 모양이에요.")
        plan = convertjob.Plan(image=convertjob.image_options(args.get("image")),
                               media=convertjob.media_options(args.get("media")),
                               out_dir=os.path.normpath(out_dir) if out_dir else "",
                               move_originals=args.get("move_originals") is True,
                               tracks={winfs.norm(os.path.normpath(k)): _tracks_of(v) for k, v in tracks.items() if v is not None})
    except ValueError as e:
        raise MenuError("bad_args", str(e)) from None
    if (plan.image.ai or plan.media.ai) and not convert.find_ai_tool():
        raise MenuError("bad_args", "AI 확대 프로그램(Real-ESRGAN)이 아직 없어요. 일반 방법으로 골라 주세요.", "no_ai")
    if convertjob.busy():
        raise MenuError("busy", "방주 창에서 파일 변환을 하는 중이에요. 끝난 뒤에 다시 해 주세요.")
    a["plan"] = plan
    return a


@menu("convert.run", "파일 변환", long=True, changes="files", group="convert", pre=_run_args,
      args={"paths": f"파일 경로 목록 (최대 {MAX_FILES:,}개)", "image": "사진 {format, quality, size, exif, ai}",
            "media": "영상·소리 {preset, quality, size, gpu, audio, audio_lang, denoise, ai} — 고를 수 있는 값은 convert.tools",
            "out_dir": "저장할 폴더 (비우면 원본과 같은 폴더)", "move_originals": "다 바꾼 뒤 원본을 보관함으로 (기본 false)",
            "tracks": "파일마다 따로 고른 소리 {경로: [번호]}", "confirmed": "사람이 확인했으면 true"})
def run(args, job):
    """새 파일을 만든다 (원본은 그대로). 진행의 done·total 은 파일 하나를 100으로 센 것. 파일마다 결과는 convert.status."""
    global _last
    paths, plan = args["paths"], args["plan"]
    n = len(paths)
    last = _last = _Last(job.id, paths)
    s = _settings()

    def say(i: int, f: float = 0.0):
        last.at, last.frac = i, f
        pct = f" {f * 100:.0f}%" if f else ""
        job.progress(int((i + f) * 100), n * 100, f"{i + 1:,} / {n:,} · {os.path.basename(paths[i])}{pct}")

    def done(i: int, ok: bool, dst: str, note: str):
        size = None
        if ok:
            try:
                size = os.path.getsize(winfs.long_path(dst))
            except OSError:
                pass
        percent = convertjob.ratio(paths[i], dst) if ok else None
        if ok and plan.move_originals:
            try:
                last.sources[winfs.norm(paths[i])] = (convert.details(paths[i]), percent)
            except Exception:  # noqa: BLE001 - 비교 정보는 없어도 된다
                pass
        last.rows.append([i, ok, dst, size, percent, note])
        job.progress((i + 1) * 100, n * 100, f"{i + 1:,} / {n:,} · {os.path.basename(paths[i])}")

    def journal():
        from bangju.engine.menu.history import _journal

        return _journal(s)

    try:
        res = convertjob.run(paths, plan, journal=journal, stay=lambda ps: originals_that_stay(s, ps), on_start=say,
                             on_progress=say, on_done=done, cancelled=job.cancelled,
                             on_moving=lambda: job.progress(n * 100, n * 100, "원본을 보관함으로 옮기는 중…", phase="move"))
    except convertjob.Busy:
        last.state = "failed"
        raise MenuError("busy", "방주 창에서 파일 변환을 하는 중이에요. 끝난 뒤에 다시 해 주세요.") from None
    except BaseException:
        last.state = "failed"
        raise
    at = {p: i for i, p in enumerate(paths)}
    last.note, last.batch, last.moved = res.note, res.batch, [at[p] for p in res.moved]
    halted = bool(last.rows) and last.rows[-1][5] == convert.STOPPED  # 마지막 파일을 하다가 중지했다
    last.state = "stopped" if halted or (job.cancelled() and len(last.rows) < n) else "done"
    return {"ok": res.ok, "bad": res.bad, "note": res.note, "batch": res.batch}


@menu("convert.status", "파일 변환 결과 보기",
      args={"after": "이미 받은 줄 수 (그다음 것만 준다)", "paths": "true 면 바꾸는 파일 목록도"})
def status(args, ctx):
    """{job, state: run·done·stopped·failed, total, at, frac, rows: [[몇 번째, 성공, 새 파일, 용량, 원본의 %, 메모]], note, batch, moved}."""
    last = _last
    if last is None:
        return {"job": ""}
    try:
        after = max(0, int(args.get("after") or 0))
    except (TypeError, ValueError):
        raise MenuError("bad_args", "after 는 숫자예요.") from None
    out = {"job": last.job, "state": last.state, "total": len(last.paths), "at": last.at, "frac": last.frac,
           "rows": last.rows[after:], "note": last.note, "batch": last.batch, "moved": last.moved}
    if args.get("paths") is True:
        out["paths"] = last.paths
    return out
