"""1.14.0: 파일 변환 한 벌 — 방주 창 [파일 변환]과 모아 안의 [파일 변환](convert.* 주문)이 같이 쓴다.

- 고르는 것(형식·크기·소리 …)의 이름과 뜻, 고른 값 → ImageOptions·MediaOptions
- 여러 파일을 차례로 바꾸고, 원하면 원본을 보관함으로 (run)
- 원본 ↔ 새 파일 비교 줄, 오디오 트랙 안내 글

파일 하나를 바꾸는 일은 core/convert.py. 여기에는 Qt 가 없다.
"""

from __future__ import annotations

import dataclasses
import os
import threading
from dataclasses import dataclass, field
from typing import Callable

from bangju.core import convert, fmt, winfs

KIND_LABEL = {"image": "사진", "video": "영상", "audio": "소리"}
IMAGE_SIZES = [("keep", "원래 크기"),
               ("side:3840", "축소: 긴 변 3840 (4K)"), ("side:2560", "축소: 긴 변 2560"),
               ("side:1920", "축소: 긴 변 1920 (FHD)"), ("side:1280", "축소: 긴 변 1280"), ("side:800", "축소: 긴 변 800"),
               ("scale:0.5", "축소: 절반 (50%)"), ("scale:0.25", "축소: 4분의 1 (25%)"),
               ("scale:2", "확대: 2배"), ("scale:3", "확대: 3배"), ("scale:4", "확대: 4배")]
VIDEO_SIZES = [("keep", "원래 크기"), ("down:1080", "축소: 1080p"), ("down:720", "축소: 720p"),
               ("down:480", "축소: 480p"), ("up:1440", "확대: 1440p (QHD)"), ("up:2160", "확대: 2160p (4K)"),
               ("x2", "확대: 2배")]
QUALITIES = [("good", "좋게 (원본에 가깝게)"), ("normal", "보통"), ("small", "작게 (용량 줄이기)")]
UPSCALERS = [("", "일반 (빠름, 부드럽게 늘림)"), ("photo", "AI · 실사용 (사진·실사 영상)"),
             ("anime", "AI · 그림·애니용 (빠름)")]
AUDIO_RULES = [("all", "모두 그대로"), ("first", "첫 번째 소리만"), ("lang_first", "고른 언어를 기본으로 (맨 앞으로)"),
               ("lang_only", "고른 언어만 남기기"), ("none", "소리 빼기 (무음)")]
DENOISES = [("", "안 함"), ("light", "약하게"), ("normal", "보통"), ("strong", "세게 (웅웅 소리도)")]
ENCODES = ("h264", "h265")  # 다시 압축하는 형식 (화질·화면 크기·그래픽카드를 고를 수 있다)


def choices() -> dict:
    """모아가 고르는 칸을 그릴 때 쓰는 것 (이름을 두 군데에 적지 않게)."""
    two = lambda rows: [[r[0], r[1]] for r in rows]  # noqa: E731
    return {"image_formats": two(convert.IMAGE_FORMATS), "image_sizes": two(IMAGE_SIZES),
            "media_presets": two(convert.MEDIA_PRESETS), "media_sizes": two(VIDEO_SIZES), "qualities": two(QUALITIES),
            "upscalers": two(UPSCALERS), "audio_rules": two(AUDIO_RULES), "denoises": two(DENOISES),
            "encodes": list(ENCODES), "audio_only": sorted(convert.AUDIO_ONLY)}


# ---------------------------------------------------------------- 고른 값 → 옵션
def image_upscaling(size: str) -> bool:
    return size.startswith("scale:") and float(size[6:]) > 1


def media_upscaling(preset: str, size: str) -> bool:
    return preset in ENCODES and size.startswith(("up:", "x"))


def _take(d: dict | None, names: dict) -> dict:
    """{이름: (기본값, 고를 수 있는 것 또는 None)}. 모르는 이름·엉뚱한 값은 ValueError (조용히 다르게 하지 않게)."""
    d = {} if d is None else d
    if not isinstance(d, dict):
        raise ValueError("고른 값은 {…} 모양이어야 해요.")
    out = {k: v[0] for k, v in names.items()}
    for k, v in d.items():
        if k not in names:
            raise ValueError(f"'{k}'은(는) 모르는 이름이에요.")
        default, allowed = names[k]
        if type(v) is not type(default):
            raise ValueError(f"'{k}' 값이 잘못됐어요.")
        if allowed is not None and v not in [a[0] for a in allowed]:
            raise ValueError(f"'{k}'에 '{v}'은(는) 쓸 수 없어요.")
        out[k] = v
    return out


def image_options(d: dict | None) -> convert.ImageOptions:
    """{format, quality, size, exif, ai} → ImageOptions."""
    v = _take(d, {"format": ("jpg", convert.IMAGE_FORMATS), "quality": (90, None), "size": ("keep", IMAGE_SIZES),
                  "exif": (True, None), "ai": ("", UPSCALERS)})
    size = v["size"]
    return convert.ImageOptions(fmt=v["format"], quality=max(10, min(100, v["quality"])),
                                max_side=int(size[5:]) if size.startswith("side:") else 0,
                                scale=float(size[6:]) if size.startswith("scale:") else 1.0,
                                keep_exif=v["exif"], ai=v["ai"] if image_upscaling(size) else "")


def media_options(d: dict | None) -> convert.MediaOptions:
    """{preset, quality, size, gpu, audio, audio_lang, denoise, ai} → MediaOptions."""
    v = _take(d, {"preset": ("h264", convert.MEDIA_PRESETS), "quality": ("good", QUALITIES), "size": ("keep", VIDEO_SIZES),
                  "gpu": (False, None), "audio": ("all", AUDIO_RULES), "audio_lang": ("", None), "denoise": ("", DENOISES),
                  "ai": ("", UPSCALERS)})
    size = v["size"]
    return convert.MediaOptions(preset=v["preset"], quality=v["quality"],
                                height=int(size.split(":")[1]) if ":" in size else 0,
                                upscale=size.startswith("up:"), factor=2 if size == "x2" else 0, gpu=v["gpu"],
                                ai=v["ai"] if media_upscaling(v["preset"], size) else "", denoise=v["denoise"],
                                audio=v["audio"], audio_lang=v["audio_lang"][:20])


# ---------------------------------------------------------------- 자세히: 비교 · 오디오 트랙
def compare(src: str, src_rows, dst: str = "", dst_rows=(), percent: int | None = None) -> list[tuple[str, str, str, bool]]:
    """(항목, 원본, 새 파일, 다른지). 새 파일이 없으면 셋째는 ''. percent = 원본이 이제 없을 때 전에 재 둔 비율."""
    sv, dv = dict(src_rows), dict(dst_rows or ())
    labels = [a for a, _ in src_rows] + [a for a, _ in dst_rows or () if a not in sv]
    out = []
    for lab in labels:
        a, b = sv.get(lab, ""), dv.get(lab, "")
        differs = bool(dst_rows) and a != b
        if lab == "용량" and dst:
            r = percent if percent is not None else ratio(src, dst)
            b = f"{b} ({r}%)" if r is not None else b
        out.append((lab, a or "—", (b or "—") if dst_rows else "", differs))
    return out


def ratio(src: str, dst: str) -> int | None:
    """새 파일이 원본의 몇 %인지."""
    try:
        old, new = os.path.getsize(winfs.long_path(src)), os.path.getsize(winfs.long_path(dst))
    except OSError:
        return None
    return new * 100 // old if old else None


def tracks_text(o: convert.MediaOptions, info: convert.MediaInfo) -> str:
    """이 파일의 소리를 어떻게 담는지 한 줄."""
    order = convert.pick_tracks(o, info)
    if order is None:
        return "소리를 모두 원래대로 넣어요."
    if not order:
        return "소리를 모두 빼요."
    first = info.audio[order[0]]
    return f"{len(order)}개를 담고, 기본은 {first.label(with_index=False).split(' · ')[0]}({order[0] + 1}번)이에요."


def tracks_view(o: convert.MediaOptions, info: convert.MediaInfo) -> tuple[list[int], list[int]]:
    """(담을 소리 번호 순서대로, 안 담을 소리 번호)."""
    order = o.tracks if o.tracks is not None else convert.pick_tracks(o, info)
    n = len(info.audio)
    keep = list(range(n)) if order is None else [i for i in dict.fromkeys(order) if 0 <= i < n]
    return keep, [i for i in range(n) if i not in keep]


# ---------------------------------------------------------------- 차례로 바꾸기
@dataclass
class Plan:
    image: convert.ImageOptions = field(default_factory=convert.ImageOptions)
    media: convert.MediaOptions = field(default_factory=convert.MediaOptions)
    out_dir: str = ""  # 비우면 원본과 같은 폴더
    move_originals: bool = False  # 다 바꾼 뒤 원본은 보관함으로
    tracks: dict[str, list[int]] = field(default_factory=dict)  # 파일마다 따로 고른 소리 {winfs.norm(경로): 번호들}


@dataclass
class Result:
    ok: int = 0
    bad: int = 0
    note: str = ""  # 원본을 어떻게 했는지
    batch: str = ""  # 원본을 옮긴 작업 ([기록])
    moved: list[str] = field(default_factory=list)  # 보관함으로 옮긴 원본


_running = threading.Lock()


class Busy(Exception):
    """방주 창이나 모아에서 이미 변환하는 중."""


def busy() -> bool:
    return _running.locked()


def run(paths: list[str], plan: Plan, *, journal: Callable, stay: Callable[[list[str]], dict[str, str]],
        on_start: Callable[[int], None] | None = None, on_progress: Callable[[int, float], None] | None = None,
        on_done: Callable[[int, bool, str, str], None] | None = None, on_moving: Callable[[], None] | None = None,
        cancelled: Callable[[], bool] = lambda: False) -> Result:
    """차례로 바꾼다. 하나가 실패해도 나머지는 계속. on_done(몇 번째, 성공, 새 파일, 메모).

    journal() = 기록(Journal)을 여는 함수, stay(원본들) = {옮기면 안 되는 원본: 이유}.
    한 번에 한 곳에서만 돈다 (방주 창과 모아가 같이 시작하면 Busy)."""
    if not _running.acquire(blocking=False):
        raise Busy()
    try:
        return _run(paths, plan, journal, stay, on_start, on_progress, on_done, on_moving, cancelled)
    finally:
        _running.release()


def _run(paths, plan: Plan, journal, stay, on_start, on_progress, on_done, on_moving, cancelled) -> Result:
    res = Result()
    done: list[str] = []
    for i, src in enumerate(paths):
        if cancelled():
            break
        if on_start:
            on_start(i)
        try:
            if convert.kind_of(src) == "image":
                dst = convert.output_path(src, convert.out_ext("image", plan.image.fmt), plan.out_dir)
                note = convert.convert_image(src, dst, plan.image)
            else:
                dst = convert.output_path(src, convert.out_ext("video", plan.media.preset), plan.out_dir)
                o = dataclasses.replace(plan.media, tracks=plan.tracks.get(winfs.norm(src)))
                note = convert.convert_media(src, dst, o, cancelled=cancelled,
                                             progress=(lambda f, n=i: on_progress(n, f)) if on_progress else None)
        except convert.ConvertError as e:
            res.bad += 1
            if on_done:
                on_done(i, False, "", str(e))
            continue
        except Exception as e:  # noqa: BLE001 - 하나가 실패해도 나머지는 계속
            res.bad += 1
            if on_done:
                on_done(i, False, "", f"오류: {e}")
            continue
        res.ok += 1
        done.append(src)
        if on_done:
            on_done(i, True, dst, note)
    if plan.move_originals and done:
        if on_moving:
            on_moving()
        _move(done, res, journal, stay)
    return res


def _move(done: list[str], res: Result, journal, stay) -> None:
    """바꾼 원본을 보관함으로 (지우기 = 보관함으로 옮기기, [기록]에서 되돌린다)."""
    from bangju.core.journal import MoveItem

    try:
        keep = stay(done)
        items = []
        for p in done:
            if p in keep:
                continue
            try:
                items.append(MoveItem(p, os.path.getsize(winfs.long_path(p)), "", "변환한 뒤 원본"))
            except OSError:
                pass
        said = []
        if items:
            j = journal()
            try:
                batch, r = j.move_files("convert", "변환한 원본 지우기", items)
            finally:
                j.close()
            bad = {p for p, _why in r.failed}
            res.batch = batch if r.ok else ""
            res.moved = [i.src for i in items if i.src not in bad]
            said.append(f"원본 {r.ok:,}개를 보관함으로 옮겼어요")
            if bad:
                said.append(f"{len(bad):,}개는 옮기지 못했어요")
        if keep:
            why = next(iter(keep.values()))
            said.append(f"원본 {len(keep):,}개는 그대로 뒀어요 ({why.rstrip('.')})")
        res.note = " · ".join(said)
    except Exception as e:  # noqa: BLE001
        res.note = f"원본을 보관함으로 옮기지 못했어요 ({e})"


def result_text(src: str, dst: str, note: str) -> str:
    """결과 칸: → 새이름 (용량, 원본의 64%) · 메모"""
    try:
        size = fmt.size(os.path.getsize(winfs.long_path(dst)))
        r = ratio(src, dst)
        size += f", 원본의 {r}%" if r is not None else ""
    except OSError:
        size = ""
    return f"→ {os.path.basename(dst)} ({size})" + (f" · {note}" if note else "")
