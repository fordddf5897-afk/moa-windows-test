"""파일 변환: 사진 형식 바꾸기(Pillow), 영상·소리 다시 만들기(ffmpeg).

- 원본은 그대로 두고 같은 폴더(또는 고른 폴더)에 새 파일을 만든다. 같은 이름이 있으면 '이름 (1).확장자'.
- 영상·소리는 ffmpeg가 필요하다. PC에 깔린 ffmpeg(PATH)를 먼저 쓰고, 없으면 선택 부품
  imageio-ffmpeg(requirements-optional.txt, run.bat이 설치)에 들어 있는 ffmpeg를 쓴다.
- ffmpeg는 창 없이 실행하고(CREATE_NO_WINDOW), 진행률은 '-progress pipe:1'로 읽는다.
  실패하거나 멈추면 만들다 만 새 파일만 지운다(원본은 건드리지 않는다).
- 영상 코덱 바꾸기(H.264·H.265)는 '화질'을 맞추는 방식(CRF)이라 용량은 영상마다 다르다. 이미 잘 눌린 영상은
  원본보다 커질 수도 있는데, 코덱을 바꾸는 게 목적이라 막지 않는다(0.11.1: 상한·버리기 없앰, 결과에 비율만 보임).
  소리가 AAC·MP3 등이면 다시 압축하지 않고 그대로 담는다(잡음 줄이기를 켜면 소리만 다시 만든다).
- 오디오 트랙(0.11.2): 소리 빼기, 첫 번째만, 고른 언어를 기본(첫 번째)으로, 고른 언어만, 또는 파일마다 직접 고르기
  (MediaOptions.tracks = 남길 소리 번호, 맨 앞이 기본). '형식만 바꾸기'와 같이 쓰면 다시 압축하지 않고 트랙만 바뀐다.
- 원본과 새 파일 비교(0.11.2): details()가 용량·형식·길이·코덱·해상도·초당 프레임·비트레이트·오디오 트랙·자막
  (사진은 형식·해상도·색·찍은 날짜·카메라)을 (항목, 값) 줄로 준다. 화면이 두 줄을 나란히 보여 준다.
- 잡음 줄이기(0.11.1): ffmpeg 기본 필터 afftdn(일정한 '쉬'·바람·웅웅 소리). afftdn은 잡음 바닥(nf)을 맞게
  줘야 효과가 있어서, 먼저 소리를 한 번 훑어 가장 조용한 쪽(50ms 창 RMS의 하위 10%)을 잡음 크기로 보고 그 위로
  nf를 잡는다(noise_floor). AI 잡음 제거는 로드맵 B(AI 올인원)에서.
- 키우기(업스케일): 일반(Lanczos) 또는 AI(Real-ESRGAN ncnn-vulkan, 그래픽카드). AI 부품은 사용자가 받아서
  방주의 bin 폴더에 풀면 찾는다(앱이 직접 내려받지 않는다).
"""

from __future__ import annotations

import glob
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from typing import Callable

from bangju.core import proctree, winfs

IMAGE_IN = {".jpg", ".jpeg", ".jfif", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".heic", ".heif",
            ".ico", ".avif", ".tga"}
VIDEO_IN = {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v", ".ts", ".m2ts", ".mts", ".mpg",
            ".mpeg", ".3gp", ".ogv", ".vob"}
AUDIO_IN = {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".opus", ".wma", ".ape", ".alac", ".aiff", ".aif"}

# (키, 보이는 이름, 확장자)
IMAGE_FORMATS = [
    ("jpg", "JPG (사진, 작은 용량)", ".jpg"),
    ("png", "PNG (깨끗함, 투명 배경)", ".png"),
    ("webp", "WebP (웹용, 아주 작은 용량)", ".webp"),
    ("bmp", "BMP", ".bmp"),
    ("tiff", "TIFF", ".tif"),
    ("gif", "GIF", ".gif"),
]
MEDIA_PRESETS = [
    ("h264", "MP4 · H.264 (어디서나 잘 열림)", ".mp4"),
    ("h265", "MP4 · H.265 (HEVC, 새 코덱)", ".mp4"),
    ("copy_mp4", "MP4로 형식만 바꾸기 (다시 압축 안 함, 아주 빠름)", ".mp4"),
    ("copy_mkv", "MKV로 형식만 바꾸기 (다시 압축 안 함, 아주 빠름)", ".mkv"),
    ("mp3", "MP3 (소리만)", ".mp3"),
    ("m4a", "M4A · AAC (소리만)", ".m4a"),
    ("flac", "FLAC (소리만, 손실 없음)", ".flac"),
    ("wav", "WAV (소리만, 압축 없음)", ".wav"),
]
QUALITY = {  # (H.264 CRF, H.265 CRF, NVENC CQ)
    "good": (20, 24, 21),
    "normal": (23, 27, 25),
    "small": (27, 31, 30),
}
AUDIO_ONLY = {"mp3", "m4a", "flac", "wav"}
# 소리 잡음 줄이기 (ffmpeg 기본 필터 afftdn): (줄이는 정도 dB, 잰 잡음 크기 위로 띄울 dB, 앞에 붙일 필터)
# 잰 잡음 크기 + 띄울 값을 nf(잡음 바닥)로 주면 잡음이 대략 '줄이는 정도'만큼 작아지고 말·음악은 거의 그대로다.
# (시험: 분홍 잡음 -65/-55/-45dB + 소리 → 약하게 -9~-10dB, 보통 -18~-20dB, 세게 -28~-30dB, 소리 손실 0.2~2.6dB)
DENOISE = {
    "light": (12, 15, ""),
    "normal": (20, 20, ""),
    "strong": (28, 25, "highpass=f=70,"),  # 70Hz 아래(웅웅·바닥 울림)도 자름
}


STOPPED = "멈췄어요"  # 사용자가 중지한 파일의 메모


class ConvertError(Exception):
    pass


@dataclass
class ImageOptions:
    fmt: str = "jpg"
    quality: int = 90  # JPG·WebP
    max_side: int = 0  # 줄이기: 긴 변 최대 픽셀 (0 = 원래 크기)
    keep_exif: bool = True
    scale: float = 1.0  # 배율: 0.5·0.25 = 줄이기, 2·3·4 = 키우기
    ai: str = ""  # 키울 때: "" = 일반(Lanczos), "photo" = AI 실사, "anime" = AI 그림·애니
    ai_tool: str = ""  # realesrgan-ncnn-vulkan.exe 경로


@dataclass
class MediaOptions:
    preset: str = "h264"
    quality: str = "normal"  # good | normal | small
    height: int = 0  # 0 = 원래 크기. 줄이기: 1080 / 720 / 480 (원래가 더 작으면 그대로)
    gpu: bool = False  # NVIDIA 그래픽카드 인코더 (안 되면 CPU로 다시)
    upscale: bool = False  # True면 height까지 키운다 (1440p·2160p)
    factor: int = 0  # 2 = 가로세로 2배로 키우기
    ai: str = ""  # 키울 때: "" = 일반(Lanczos), "photo"·"anime" = AI (Real-ESRGAN)
    ai_tool: str = ""
    denoise: str = ""  # 소리 잡음 줄이기: "" | light | normal | strong
    audio: str = "all"  # 오디오 트랙: all | none(빼기) | first | lang_first | lang_only
    audio_lang: str = ""  # lang_first·lang_only에서 고른 언어 (jpn, eng, kor …)
    tracks: list[int] | None = None  # 이 파일만 직접 고른 소리 번호(0:a:N), 맨 앞이 기본. None = audio 규칙대로


@dataclass
class AudioTrack:
    """영상·소리 파일 안의 소리 하나 (ffmpeg 0:a:N의 N = index)."""
    index: int
    codec: str = ""
    lang: str = ""
    title: str = ""
    channels: str = ""
    rate: int = 0
    kbps: int | None = None
    default: bool = False

    def label(self, with_index: bool = True, default_text: str = "기본") -> str:
        parts = []
        lang = lang_name(self.lang)
        if lang:
            parts.append(lang)
        if self.title and self.title.strip().lower() not in (self.lang or "", lang.lower()):
            parts.append(f"‘{self.title.strip()}’")
        parts.append(CODEC_NAMES.get(self.codec, self.codec.upper() or "?"))
        if self.channels:
            parts.append(CHANNEL_NAMES.get(self.channels, self.channels))
        if self.kbps:
            parts.append(f"{self.kbps}kbps")
        if self.default and default_text:
            parts.append(default_text)
        text = " · ".join(parts)
        return f"{self.index + 1}. {text}" if with_index else text


LANG_NAMES = {"kor": "한국어", "ko": "한국어", "jpn": "일본어", "ja": "일본어", "eng": "영어", "en": "영어",
              "chi": "중국어", "zho": "중국어", "zh": "중국어", "cmn": "중국어", "yue": "광둥어",
              "spa": "스페인어", "fre": "프랑스어", "fra": "프랑스어", "ger": "독일어", "deu": "독일어",
              "ita": "이탈리아어", "rus": "러시아어", "por": "포르투갈어", "tha": "태국어", "vie": "베트남어",
              "ind": "인도네시아어", "ara": "아랍어", "hin": "힌디어"}
CHANNEL_NAMES = {"mono": "모노", "stereo": "스테레오", "5.1": "5.1채널", "5.1(side)": "5.1채널",
                 "7.1": "7.1채널", "7.1(wide)": "7.1채널", "2.1": "2.1채널", "quad": "4채널"}


def lang_name(code: str) -> str:
    """'jpn' → '일본어'. 표시가 없으면 ''."""
    c = (code or "").lower()
    if not c or c in ("und", "unk", "mis", "zxx"):
        return ""
    return LANG_NAMES.get(c, c)


@dataclass
class MediaInfo:
    """ffmpeg가 읽은 영상·소리 정보."""
    duration: float | None = None
    bitrate: int | None = None  # 전체 kb/s
    vcodec: str = ""
    width: int = 0
    height: int = 0
    fps: float | None = None
    vbitrate: int | None = None  # 영상 kb/s
    acodecs: list[str] = field(default_factory=list)
    abitrate: int | None = None
    noise_floor: float | None = None  # 잡음 줄이기를 켰을 때만 잰다 (dBFS)
    audio: list[AudioTrack] = field(default_factory=list)
    subs: list[str] = field(default_factory=list)  # 자막 (언어 이름)
    pix_fmt: str = ""

    @property
    def has_video(self) -> bool:
        return bool(self.vcodec)

    def describe(self) -> str:
        parts = []
        if self.vcodec:
            parts.append(CODEC_NAMES.get(self.vcodec, self.vcodec.upper()))
            if self.width and self.height:
                parts.append(f"{self.width}×{self.height}")
            if self.fps:
                parts.append(f"{self.fps:g}fps")
        kbps = self.vbitrate or self.bitrate
        if kbps:
            parts.append(f"{kbps / 1000:.1f}Mbps" if kbps >= 1000 else f"{kbps}kbps")
        if self.acodecs:
            parts.append(CODEC_NAMES.get(self.acodecs[0], self.acodecs[0].upper())
                         + (f" {self.abitrate}k" if self.abitrate and not self.vcodec else ""))
        if len(self.audio) > 1:
            langs = [lang_name(a.lang) for a in self.audio]
            parts.append(f"소리 {len(self.audio)}개" + (f"({', '.join(x for x in langs if x)})" if any(langs) else ""))
        return " · ".join(parts)


CODEC_NAMES = {"h264": "H.264", "hevc": "H.265", "av1": "AV1", "vp9": "VP9", "vp8": "VP8", "mpeg4": "MPEG-4",
               "mpeg2video": "MPEG-2", "mpeg1video": "MPEG-1", "wmv3": "WMV", "wmv2": "WMV", "vc1": "VC-1",
               "mjpeg": "MJPEG", "prores": "ProRes", "theora": "Theora", "flv1": "FLV",
               "aac": "AAC", "mp3": "MP3", "ac3": "AC3", "eac3": "E-AC3", "opus": "Opus", "vorbis": "Vorbis",
               "flac": "FLAC", "alac": "ALAC", "wmav2": "WMA", "dts": "DTS", "truehd": "TrueHD"}
AUDIO_COPY_MP4 = {"aac", "mp3", "ac3", "eac3", "alac"}  # MP4에 그대로 담을 수 있는 소리


def kind_of(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext in IMAGE_IN:
        return "image"
    if ext in VIDEO_IN:
        return "video"
    if ext in AUDIO_IN:
        return "audio"
    return ""


def out_ext(kind: str, key: str) -> str:
    table = IMAGE_FORMATS if kind == "image" else MEDIA_PRESETS
    for k, _label, ext in table:
        if k == key:
            return ext
    raise ValueError(key)


def output_path(src: str, ext: str, out_dir: str = "") -> str:
    stem = os.path.splitext(os.path.basename(src))[0]
    folder = out_dir or os.path.dirname(src)
    return winfs.unique_path(os.path.join(folder, stem + ext))


# ---------- 사진 ----------
def convert_image(src: str, dst: str, o: ImageOptions) -> str:
    """사진 하나를 바꾼다. 메모(움직이는 그림은 첫 장만 등)를 돌려준다."""
    from PIL import Image, ImageOps

    from bangju.core import photos

    if os.path.splitext(src)[1].lower() in (".heic", ".heif") and not photos.enable_heif():
        raise ConvertError("HEIC 구성 요소(pillow-heif)가 없어서 읽지 못해요")
    note = ""
    try:
        with Image.open(winfs.long_path(src)) as im0:
            if getattr(im0, "n_frames", 1) > 1 and o.fmt != "gif":
                note = "움직이는 그림이라 첫 장만 바꿨어요"
            im = ImageOps.exif_transpose(im0)  # 돌려 찍은 사진을 바로 세움 (방향 정보는 지움)
            im.load()
    except (OSError, ValueError) as e:
        raise ConvertError(f"사진을 열지 못했어요 ({e})") from e
    exif = b""
    if o.keep_exif:
        try:
            ex = im.getexif()
            exif = ex.tobytes() if len(ex) else b""
        except Exception:  # noqa: BLE001
            exif = b""
    if o.scale and o.scale != 1 and im.mode in ("1", "P"):
        im = im.convert("RGBA" if "transparency" in im.info else "RGB")  # 팔레트 그림도 부드럽게 늘이고 줄이게
    if o.scale and o.scale > 1:
        w, h = im.size
        tw, th = max(1, round(w * o.scale)), max(1, round(h * o.scale))
        if o.ai:
            with tempfile.TemporaryDirectory(prefix="bangju_ai_") as tmp:
                big = ai_image(im, o, tmp)
            if big.size != (tw, th):
                big = big.resize((tw, th), Image.Resampling.LANCZOS)
            note = (note + " · " if note else "") + f"AI로 {o.scale:g}배 확대했어요"
            im = big
        else:
            im = im.resize((tw, th), Image.Resampling.LANCZOS)
    elif o.scale and o.scale < 1:
        w, h = im.size
        im = im.resize((max(1, round(w * o.scale)), max(1, round(h * o.scale))), Image.Resampling.LANCZOS)
    if o.max_side and max(im.size) > o.max_side:
        im.thumbnail((o.max_side, o.max_side), Image.Resampling.LANCZOS)
    if o.fmt in ("jpg", "bmp") and im.mode not in ("RGB", "L"):
        rgba = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))  # 투명한 곳은 흰색으로
        bg.paste(rgba, mask=rgba.getchannel("A"))
        im = bg
    elif o.fmt in ("png", "webp", "tiff") and im.mode not in ("RGB", "RGBA", "L", "LA"):
        im = im.convert("RGBA")
    kw: dict = {}
    pil_fmt = {"jpg": "JPEG", "png": "PNG", "webp": "WEBP", "bmp": "BMP", "tiff": "TIFF", "gif": "GIF"}[o.fmt]
    if o.fmt == "jpg":
        kw.update(quality=max(1, min(100, o.quality)))
    elif o.fmt == "webp":
        kw.update(quality=max(1, min(100, o.quality)), method=4)
    elif o.fmt == "tiff":
        kw.update(compression="tiff_lzw")
    if exif and o.fmt in ("jpg", "webp", "png", "tiff"):
        kw["exif"] = exif
    os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
    try:
        im.save(winfs.long_path(dst), pil_fmt, **kw)
    except (OSError, ValueError) as e:
        _remove_partial(dst)
        raise ConvertError(f"저장하지 못했어요 ({e})") from e
    return note


# ---------- 영상·소리 (ffmpeg) ----------
_ffmpeg_cache: list[str | None] = []
_encoders_cache: dict[str, set[str]] = {}


def find_ffmpeg() -> str | None:
    if _ffmpeg_cache:
        return _ffmpeg_cache[0]
    path = shutil.which("ffmpeg")
    if not path:
        try:
            import imageio_ffmpeg

            path = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:  # noqa: BLE001 - 부품이 없으면 None
            path = None
    _ffmpeg_cache.append(path)
    return path


def _no_window() -> int:
    return 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW: 검은 창이 번쩍이지 않게


def _run(args: list[str], timeout: float = 30) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, timeout=timeout, creationflags=_no_window(),  # noqa: S603
                          stdin=subprocess.DEVNULL)


_filters_cache: dict[str, set[str]] = {}


def filters(ffmpeg: str) -> set[str]:
    if ffmpeg not in _filters_cache:
        try:
            out = _run([ffmpeg, "-hide_banner", "-filters"]).stdout.decode("utf-8", "replace")
            _filters_cache[ffmpeg] = {m.group(1) for m in re.finditer(r"^\s*[T.][S.][C.]?\s+(\w+)\s", out, re.M)}
        except (OSError, subprocess.SubprocessError):
            _filters_cache[ffmpeg] = set()
    return _filters_cache[ffmpeg]


def noise_floor(ffmpeg: str, src: str, seconds: int = 600) -> float | None:
    """늘 깔린 잡음 크기(dBFS): 앞 10분 소리를 50ms씩 나눠 잰 RMS 중 하위 10%. 소리가 없으면 None."""
    args = [ffmpeg, "-hide_banner", "-nostdin", "-nostats", "-t", str(seconds), "-i", src, "-map", "0:a:0",
            "-af", "asetnsamples=n=2205,astats=metadata=1:reset=1,"
                   "ametadata=print:key=lavfi.astats.Overall.RMS_level", "-f", "null", "-"]
    try:
        err = _run(args, timeout=600).stderr.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return None
    vals = sorted(float(v) for v in re.findall(r"RMS_level=(-?\d+(?:\.\d+)?)", err) if float(v) > -110)
    if len(vals) < 5:
        return None
    return vals[len(vals) // 10]


def denoise_filter(level: str, ffmpeg: str | None = None, floor: float | None = None) -> str:
    """잡음 줄이기 필터 글. 고르지 않았거나 이 ffmpeg에 없으면 ''."""
    if level not in DENOISE or (ffmpeg and "afftdn" not in filters(ffmpeg)):
        return ""
    nr, above, pre = DENOISE[level]
    nf = -50 if floor is None else max(-80, min(-20, round(floor + above)))
    return f"{pre}afftdn=nr={nr}:nf={nf}"


AUDIO_MODES = ("all", "none", "first", "lang_first", "lang_only")


def pick_tracks(o: MediaOptions, info: MediaInfo | None) -> list[int] | None:
    """남길 소리 번호(맨 앞이 기본). None = 손대지 않음(모두 원래 순서), [] = 소리 빼기."""
    n = len(info.audio) if info else 0
    if o.tracks is not None:
        if not info:
            return list(o.tracks)
        order = [i for i in dict.fromkeys(o.tracks) if 0 <= i < n]
        return None if n and order == list(range(n)) and _defaults_ok(info, order) else order
    mode = o.audio if o.audio in AUDIO_MODES else "all"
    if mode == "none":
        return []
    if not info or not n or mode == "all":
        return None
    if mode == "first":
        return [0] if n > 1 else None
    want = (o.audio_lang or "").lower()
    hit = [a.index for a in info.audio if want and (a.lang or "").lower() == want]
    if not hit:
        return None  # 그 언어가 없으면 그대로
    if mode == "lang_only":
        return hit
    rest = [a.index for a in info.audio if a.index not in hit]
    order = hit + rest
    return None if order == list(range(n)) and _defaults_ok(info, order) else order


def _defaults_ok(info: MediaInfo, order: list[int]) -> bool:
    """맨 앞 소리가 이미 기본이고 나머지는 기본이 아니면 표시를 바꿀 필요가 없다."""
    flags = [info.audio[i].default for i in order]
    return bool(flags) and flags[0] and not any(flags[1:])


def _audio_maps(order: list[int] | None, inp: int = 0) -> list[str]:
    if order is None:
        return ["-map", f"{inp}:a?"]
    out: list[str] = []
    for i in order:
        out += ["-map", f"{inp}:a:{i}"]
    for k in range(len(order)):  # 맨 앞을 기본 소리로
        out += [f"-disposition:a:{k}", "default" if k == 0 else "0"]
    return out


def tracks_note(o: MediaOptions, info: MediaInfo | None) -> str:
    """결과 칸에 붙일 오디오 트랙 메모."""
    if not info or not info.audio:
        return ""
    order = pick_tracks(o, info)
    if order is None:
        if o.audio in ("lang_first", "lang_only") and o.tracks is None and o.audio_lang and \
                not any((a.lang or "").lower() == o.audio_lang.lower() for a in info.audio):
            return f"{lang_name(o.audio_lang) or o.audio_lang} 소리가 없어서 소리는 그대로예요"
        return ""
    if not order:
        return "소리를 뺐어요"
    first = info.audio[order[0]]
    name = lang_name(first.lang) or f"{first.index + 1}번"
    if len(order) < len(info.audio):
        return f"소리 {len(info.audio)}개 중 {len(order)}개만 담았어요(기본: {name})"
    return f"{name} 소리를 기본(첫 번째)으로 했어요"


def _audio_args(o: MediaOptions, info: MediaInfo | None, ffmpeg: str | None, copy_ok: bool) -> list[str]:
    """영상과 같이 담는 소리: 잡음 줄이기를 켜면 다시 만들고, 아니면 가능한 한 그대로."""
    order = pick_tracks(o, info)
    if order == []:
        return ["-an"]
    af = denoise_filter(o.denoise, ffmpeg, info.noise_floor if info else None)
    if af:
        return ["-af", af, "-c:a", "aac", "-b:a", "192k"]
    kept = [info.audio[i].codec for i in order] if info and order is not None else (info.acodecs if info else [])
    if copy_ok and kept and all(a in AUDIO_COPY_MP4 for a in kept):
        return ["-c:a", "copy"]  # 소리는 다시 압축하지 않는다 (용량·음질 그대로)
    return ["-c:a", "aac", "-b:a", "192k"]


def encoders(ffmpeg: str) -> set[str]:
    if ffmpeg not in _encoders_cache:
        try:
            out = _run([ffmpeg, "-hide_banner", "-encoders"]).stdout.decode("utf-8", "replace")
            _encoders_cache[ffmpeg] = {m.group(1) for m in re.finditer(r"^\s*[VAS][\w.]{5}\s+(\S+)", out, re.M)}
        except (OSError, subprocess.SubprocessError):
            _encoders_cache[ffmpeg] = set()
    return _encoders_cache[ffmpeg]


_STREAM_RE = re.compile(r"^\s*Stream #\d+:\d+(?:\[[^\]]*\])?(?:\((\w+)\))?:\s*(Video|Audio|Subtitle|Attachment|Data):\s*(.*)$")


def probe_info(ffmpeg: str, src: str) -> MediaInfo:
    info = MediaInfo()
    try:
        err = _run([ffmpeg, "-hide_banner", "-nostdin", "-i", src]).stderr.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return info
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", err)
    if m:
        info.duration = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    m = re.search(r"Duration:.*?bitrate:\s*(\d+)\s*kb/s", err)
    if m:
        info.bitrate = int(m.group(1))
    lines = err.splitlines()
    for n, line in enumerate(lines):
        sm = _STREAM_RE.match(line)
        if not sm:
            continue
        lang, kind, rest = sm.group(1) or "", sm.group(2), sm.group(3)
        title = ""
        for nxt in lines[n + 1:n + 12]:  # 바로 아래 'Metadata:' 묶음에서 title
            if _STREAM_RE.match(nxt) or not nxt.startswith("    "):
                break
            tm = re.match(r"^\s+title\s*:\s*(.*)$", nxt)
            if tm:
                title = tm.group(1).strip()
                break
        kb = re.search(r"(\d+)\s*kb/s", rest)
        if kind == "Video" and "attached pic" not in rest and not info.vcodec:
            m = re.match(r"([\w-]+)", rest)
            info.vcodec = m.group(1) if m else "?"
            m = re.search(r"\b(\d{2,5})x(\d{2,5})\b", rest)
            if m:
                info.width, info.height = int(m.group(1)), int(m.group(2))
            m = re.search(r"([\d.]+)\s*fps", rest)
            if m:
                info.fps = float(m.group(1))
            m = re.search(r"\),\s*(yuv\w+|rgb\w+|gbr\w+|nv12|p010\w*|gray\w*)", rest) or \
                re.search(r",\s*(yuv\w+|rgb\w+|gbr\w+|nv12|p010\w*|gray\w*)", rest)
            if m:
                info.pix_fmt = m.group(1)
            if kb:
                info.vbitrate = int(kb.group(1))
        elif kind == "Audio":
            m = re.match(r"([\w-]+)", rest)
            codec = m.group(1) if m else "?"
            parts = [x.strip() for x in re.sub(r"\([^)]*\)\s*\(\w+ / 0x[0-9A-Fa-f]+\)", "", rest).split(",")]
            rate, ch = 0, ""
            for i, x in enumerate(parts):
                hm = re.match(r"(\d+)\s*Hz", x)
                if hm:
                    rate = int(hm.group(1))
                    if i + 1 < len(parts):
                        ch = parts[i + 1].strip()
                    break
            t = AudioTrack(index=len(info.audio), codec=codec, lang=lang, title=title, channels=ch, rate=rate,
                           kbps=int(kb.group(1)) if kb else None, default="(default)" in rest)
            info.audio.append(t)
            info.acodecs.append(codec)
            if kb and info.abitrate is None:
                info.abitrate = int(kb.group(1))
        elif kind == "Subtitle":
            info.subs.append(lang_name(lang) or title or "표시 없음")
    if info.vcodec and not info.vbitrate and info.bitrate:
        info.vbitrate = max(1, info.bitrate - sum(a.kbps or 0 for a in info.audio))
    return info


def probe(ffmpeg: str, src: str) -> tuple[float | None, bool]:
    """(길이 초, 영상이 있는지)."""
    i = probe_info(ffmpeg, src)
    return i.duration, i.has_video


def image_info(path: str) -> str:
    """'JPG · 4032×3024' 같은 한 줄."""
    from PIL import Image

    from bangju.core import photos

    if os.path.splitext(path)[1].lower() in (".heic", ".heif"):
        photos.enable_heif()
    try:
        with Image.open(winfs.long_path(path)) as im:
            fmt_name = {"JPEG": "JPG", "MPO": "JPG"}.get(im.format or "", im.format or "?")
            extra = f" · {im.n_frames}장" if getattr(im, "n_frames", 1) > 1 else ""
            return f"{fmt_name} · {im.width}×{im.height}{extra}"
    except Exception:  # noqa: BLE001
        return os.path.splitext(path)[1].lstrip(".").upper() + " · 읽지 못함"


def _kbps(v: int | None) -> str:
    if not v:
        return ""
    return f"{v / 1000:.1f} Mbps" if v >= 1000 else f"{v} kbps"


def _duration(sec: float | None) -> str:
    if not sec:
        return ""
    sec = int(round(sec))
    h, m, s_ = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02d}:{s_:02d}" if h else f"{m}:{s_:02d}"


COLOR_MODES = {"RGB": "컬러", "RGBA": "컬러 · 투명 있음", "LA": "흑백 · 투명 있음", "L": "흑백", "1": "흑백(점)",
               "P": "팔레트 색", "CMYK": "인쇄용(CMYK)", "I;16": "흑백 16비트", "I": "흑백 32비트", "YCbCr": "컬러"}


def image_details(path: str) -> list[tuple[str, str]]:
    from PIL import ExifTags, Image

    from bangju.core import fmt, photos

    rows: list[tuple[str, str]] = []
    try:
        rows.append(("용량", fmt.size(os.path.getsize(winfs.long_path(path)))))
    except OSError:
        pass
    if os.path.splitext(path)[1].lower() in (".heic", ".heif"):
        photos.enable_heif()
    try:
        with Image.open(winfs.long_path(path)) as im:
            rows.append(("형식", {"JPEG": "JPG", "MPO": "JPG"}.get(im.format or "", im.format or "?")))
            rows.append(("해상도", f"{im.width}×{im.height}"))
            mode = "P" if im.mode == "P" and "transparency" not in im.info else im.mode
            rows.append(("색", COLOR_MODES.get(mode, im.mode) + (" · 투명 있음" if im.mode == "P" and "transparency" in im.info else "")))
            if getattr(im, "n_frames", 1) > 1:
                rows.append(("장 수", f"{im.n_frames}장"))
            ex = im.getexif()
            sub = ex.get_ifd(ExifTags.IFD.Exif) if ex else {}
            taken = sub.get(ExifTags.Base.DateTimeOriginal) or ex.get(ExifTags.Base.DateTime) if ex else None
            rows.append(("찍은 날짜", str(taken).replace(":", "-", 2) if taken else "없음"))
            cam = " ".join(str(x).strip() for x in (ex.get(ExifTags.Base.Make), ex.get(ExifTags.Base.Model)) if x) \
                if ex else ""
            rows.append(("카메라", cam or "없음"))
            if im.info.get("icc_profile"):
                rows.append(("색 정보(ICC)", "있음"))
    except Exception:  # noqa: BLE001
        rows.append(("형식", "읽지 못함"))
    return rows


def media_details(info: MediaInfo, path: str = "") -> list[tuple[str, str]]:
    from bangju.core import fmt

    rows: list[tuple[str, str]] = []
    if path:
        try:
            rows.append(("용량", fmt.size(os.path.getsize(winfs.long_path(path)))))
        except OSError:
            pass
        rows.append(("형식", os.path.splitext(path)[1].lstrip(".").upper()))
    rows.append(("길이", _duration(info.duration)))
    if info.vcodec:
        rows.append(("영상 코덱", CODEC_NAMES.get(info.vcodec, info.vcodec.upper())))
        rows.append(("해상도", f"{info.width}×{info.height}" if info.width else ""))
        rows.append(("초당 프레임", f"{info.fps:g}" if info.fps else ""))
        rows.append(("영상 비트레이트", _kbps(info.vbitrate)))
        if info.pix_fmt:
            bits = "10비트" if "10" in info.pix_fmt else "12비트" if "12" in info.pix_fmt else "8비트"
            rows.append(("색 깊이", f"{bits} ({info.pix_fmt})"))
    rows.append(("전체 비트레이트", _kbps(info.bitrate)))
    if not info.audio:
        rows.append(("소리", "없음"))
    for a in info.audio:
        rows.append((f"소리 {a.index + 1}", a.label(with_index=False)))
    if info.vcodec:
        rows.append(("자막", f"{len(info.subs)}개 ({', '.join(info.subs)})" if info.subs else "없음"))
    return rows


def details(path: str) -> list[tuple[str, str]]:
    """원본·새 파일 비교용 (항목, 값) 줄."""
    if kind_of(path) == "image":
        return image_details(path)
    ff = find_ffmpeg()
    if not ff:
        return [("형식", os.path.splitext(path)[1].lstrip(".").upper())]
    return media_details(probe_info(ff, path), path)


def describe(path: str) -> str:
    """목록의 '형식' 칸."""
    k = kind_of(path)
    if k == "image":
        return image_info(path)
    ff = find_ffmpeg()
    if not ff:
        return os.path.splitext(path)[1].lstrip(".").upper()
    return probe_info(ff, path).describe() or "읽지 못함"


def _scale_filter(o: MediaOptions, info: MediaInfo | None) -> tuple[str, int | None]:
    """(ffmpeg scale 필터, 결과 높이)."""
    if o.factor:
        return f"scale=iw*{o.factor}:-2:flags=lanczos", (info.height * o.factor if info and info.height else None)
    if o.height and o.upscale:
        h = max(o.height, info.height) if info and info.height else o.height
        return f"scale=-2:'max({o.height},ih)':flags=lanczos", h  # 키우기: 원래가 더 크면 그대로
    if o.height:
        h = min(o.height, info.height) if info and info.height else o.height
        return f"scale=-2:'min({o.height},ih)':flags=lanczos", h
    return "", (info.height if info else None)


def _venc(preset: str, quality: str, nv: bool) -> list[str]:
    """영상 인코더 옵션. NVENC는 '일정한 화질(VBR+CQ, 목표 비트레이트 없음)'로."""
    crf264, crf265, cq = QUALITY.get(quality, QUALITY["normal"])
    if preset == "h264":
        return (["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", str(cq), "-b:v", "0"] if nv
                else ["-c:v", "libx264", "-preset", "fast", "-crf", str(crf264)])
    return (["-c:v", "hevc_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", str(cq + 2), "-b:v", "0"] if nv
            else ["-c:v", "libx265", "-preset", "fast", "-crf", str(crf265)]) + ["-tag:v", "hvc1"]


def media_args(o: MediaOptions, ffmpeg: str | None = None, gpu: bool | None = None,
               info: MediaInfo | None = None) -> list[str]:
    """출력 옵션 (입력·출력 경로 사이에 들어가는 것)."""
    p = o.preset
    use_gpu = o.gpu if gpu is None else gpu
    af = denoise_filter(o.denoise, ffmpeg, info.noise_floor if info else None)
    order = pick_tracks(o, info)
    if p in AUDIO_ONLY:
        if order == []:
            raise ConvertError("소리를 빼면 남는 게 없어서 건너뛰었어요")
        if order is None and info and len(info.audio) > 1:  # 소리만 형식은 한 개만: 기본 소리(없으면 첫 번째)
            order = [next((a.index for a in info.audio if a.default), 0)]
        pick = ["-map", f"0:a:{order[0]}"] if order else []
        return ["-vn", *pick, *(["-af", af] if af else []),
                *{"mp3": ["-c:a", "libmp3lame", "-q:a", "2"],
                  "m4a": ["-c:a", "aac", "-b:a", "192k"],
                  "flac": ["-c:a", "flac"],
                  "wav": ["-c:a", "pcm_s16le"]}[p]]
    if p in ("copy_mp4", "copy_mkv"):
        if p == "copy_mkv" and order is None:
            args = ["-map", "0", "-c", "copy"]
        elif p == "copy_mkv":  # 자막·글꼴(첨부)은 그대로 두고 소리만 고른 대로
            args = ["-map", "0:v?", *_audio_maps(order), "-map", "0:s?", "-map", "0:t?", "-c", "copy"]
        else:
            args = ["-map", "0:v?", *_audio_maps(order), "-c", "copy"]
        if order == []:
            args += ["-an"]
        elif af:  # 영상은 그대로, 소리만 잡음을 줄여 다시 만든다
            args += ["-af", af, "-c:a", "aac", "-b:a", "192k"]
        if p == "copy_mp4":
            args += ["-movflags", "+faststart"]
        return args
    args = ["-map", "0:v:0?", *(_audio_maps(order) if order != [] else [])]
    vf, _out_h = _scale_filter(o, info)
    if vf:
        args += ["-vf", vf]
    nv = use_gpu and ffmpeg is not None and ("h264_nvenc" if p == "h264" else "hevc_nvenc") in encoders(ffmpeg)
    args += _venc(p, o.quality, nv)
    args += ["-pix_fmt", "yuv420p", *_audio_args(o, info, ffmpeg, copy_ok=True), "-movflags", "+faststart"]
    return args


def convert_media(src: str, dst: str, o: MediaOptions,
                  progress: Callable[[float], None] | None = None,
                  cancelled: Callable[[], bool] | None = None) -> str:
    """영상·소리 하나를 바꾼다. 메모를 돌려준다. 실패하면 ConvertError."""
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise ConvertError("ffmpeg가 없어요. run.bat을 다시 실행하면 파일 변환에 필요한 ffmpeg를 설치해요.")
    info = probe_info(ffmpeg, src)
    dur, has_video = info.duration, info.has_video
    if o.denoise and info.acodecs and denoise_filter(o.denoise, ffmpeg):
        if progress:
            progress(0.0)
        info.noise_floor = noise_floor(ffmpeg, src)  # 잡음 크기를 먼저 잰다 (소리만 읽어서 빠름)
    if o.ai and o.preset in ("h264", "h265") and has_video and info.height and \
            (o.factor or (o.upscale and o.height > info.height)):
        return _ai_video(ffmpeg, src, dst, o, info, progress, cancelled)
    note = ""
    tries = [o.gpu] if not o.gpu else [True, False]
    if o.gpu and ("h264_nvenc" if o.preset == "h264" else "hevc_nvenc") not in encoders(ffmpeg):
        tries = [False]
        if o.preset in ("h264", "h265"):
            note = "그래픽카드 인코더를 못 찾아서 CPU로 바꿨어요"
    last_err = ""
    for gpu in tries:
        if o.preset in AUDIO_ONLY or o.preset.startswith("copy"):
            gpu = False
        args = [ffmpeg, "-hide_banner", "-nostdin", "-n", "-i", src,
                *media_args(o, ffmpeg, gpu, info), "-progress", "pipe:1", "-nostats", dst]
        ok, last_err = _run_ffmpeg(args, dur, progress, cancelled)
        if ok:
            if gpu is False and o.gpu and len(tries) == 2:
                note = "그래픽카드로는 안 돼서 CPU로 바꿨어요"
            if not has_video and o.preset in ("h264", "h265"):
                note = (note + " · " if note else "") + "영상이 없는 파일이라 소리만 담았어요"
            if o.preset in AUDIO_ONLY:
                tn = ""
                if len(info.audio) > 1:
                    order = pick_tracks(o, info) or [next((a.index for a in info.audio if a.default), 0)]
                    t = info.audio[order[0]]
                    tn = f"소리 {len(info.audio)}개 중 {t.index + 1}번({lang_name(t.lang) or t.codec.upper()})으로 만들었어요"
            else:
                tn = tracks_note(o, info)
            if tn:
                note = (note + " · " if note else "") + tn
            if o.denoise and not denoise_filter(o.denoise, ffmpeg):
                note = (note + " · " if note else "") + "이 ffmpeg에는 잡음 줄이기가 없어서 소리는 그대로예요"
            return note
        _remove_partial(dst)
        if cancelled and cancelled():
            raise ConvertError(STOPPED)
    raise ConvertError(last_err or "변환하지 못했어요")


def _run_ffmpeg(args: list[str], dur: float | None, progress, cancelled) -> tuple[bool, str]:
    with tempfile.TemporaryFile() as errf:
        try:
            proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=errf, stdin=subprocess.DEVNULL,  # noqa: S603
                                    creationflags=_no_window(), **proctree.popen_args())
        except OSError as e:
            return False, f"ffmpeg를 실행하지 못했어요 ({e})"
        assert proc.stdout is not None
        tree = proctree.Tree(proc)
        try:
            for raw in proc.stdout:
                if cancelled and cancelled():
                    tree.kill()  # 1.14.0: ffmpeg 가 또 켠 것까지 (choco·scoop 으로 깐 ffmpeg)
                    break
                line = raw.decode("ascii", "replace").strip()
                if line.startswith(("out_time_us=", "out_time_ms=")) and dur and progress:
                    try:
                        us = int(line.split("=", 1)[1])
                        progress(max(0.0, min(1.0, us / 1e6 / dur)))
                    except ValueError:
                        pass
            proc.wait()
        finally:
            tree.close()
        if proc.returncode == 0 and not (cancelled and cancelled()):
            if progress:
                progress(1.0)
            return True, ""
        errf.seek(0)
        tail = errf.read().decode("utf-8", "replace").strip().splitlines()[-3:]
        return False, "ffmpeg 오류: " + " / ".join(t.strip() for t in tail if t.strip())[:300]


def _remove_partial(path: str) -> None:
    """만들다 만 새 파일만 지운다 (방금 이 앱이 만든 파일)."""
    if os.path.isfile(winfs.long_path(path)):
        winfs.remove_made(path)


# ---------- AI 키우기 (Real-ESRGAN ncnn-vulkan) ----------
AI_EXE = "realesrgan-ncnn-vulkan.exe" if os.name == "nt" else "realesrgan-ncnn-vulkan"
AI_PAGE = "https://github.com/xinntao/Real-ESRGAN/releases"


def ai_folder() -> str:
    from bangju.paths import app_dir

    return str(app_dir() / "bin")


def find_ai_tool(extra: str = "") -> str | None:
    """realesrgan-ncnn-vulkan 실행 파일. 따로 적은 곳 → 방주 bin 폴더(압축 푼 폴더째 넣어도 됨) → PATH."""
    cands = []
    if extra:
        cands += [extra, os.path.join(extra, AI_EXE)]
    base = ai_folder()
    cands += [os.path.join(base, AI_EXE)] + sorted(glob.glob(os.path.join(base, "*", AI_EXE)), reverse=True) \
        + sorted(glob.glob(os.path.join(base, "*", "*", AI_EXE)), reverse=True)
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return shutil.which(AI_EXE)


def _ai_model(kind: str, scale: int) -> tuple[str, int]:
    """(모델 이름, 그 모델로 키우는 배율)."""
    if kind == "anime":
        return "realesr-animevideov3", max(2, min(4, scale))  # 2·3·4배를 바로 지원, 빠름
    return "realesrgan-x4plus", 4  # 실사: 4배로 키운 뒤 원하는 크기로 줄인다


def _run_ai(tool: str, src: str, dst: str, model: str, scale: int, fmt: str = "png",
            count_dir: str = "", total: int = 0, progress=None, cancelled=None) -> None:
    args = [tool, "-i", src, "-o", dst, "-n", model, "-s", str(scale), "-f", fmt]
    try:
        proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,  # noqa: S603
                                stdin=subprocess.DEVNULL, creationflags=_no_window(),
                                cwd=os.path.dirname(tool) or None)
    except OSError as e:
        raise ConvertError(f"AI 확대 프로그램을 실행하지 못했어요 ({e})") from e
    while proc.poll() is None:
        if cancelled and cancelled():
            proc.kill()
            proc.wait()
            raise ConvertError(STOPPED)
        if progress and count_dir and total:
            try:
                progress(min(1.0, len(os.listdir(count_dir)) / total))
            except OSError:
                pass
        time.sleep(0.4)
    err = proc.stderr.read().decode("utf-8", "replace") if proc.stderr else ""
    if proc.returncode != 0:
        tail = " / ".join(x.strip() for x in err.strip().splitlines()[-2:] if x.strip())
        raise ConvertError("AI 확대 실패" + (f": {tail[:200]}" if tail else "") +
                           " (그래픽카드 드라이버가 Vulkan을 지원해야 해요)")


def ai_image(src_img, o: ImageOptions, tmp_dir: str):
    """Pillow 그림을 AI로 키워서 새 Pillow 그림으로 돌려준다."""
    from PIL import Image

    tool = find_ai_tool(o.ai_tool)
    if not tool:
        raise ConvertError("AI 확대 프로그램(Real-ESRGAN)이 없어요")
    model, s = _ai_model(o.ai, int(round(o.scale)))
    a = os.path.join(tmp_dir, "in.png")
    b = os.path.join(tmp_dir, "out.png")
    src_img.convert("RGBA" if "A" in src_img.getbands() else "RGB").save(a)
    _run_ai(tool, a, b, model, s)
    with Image.open(b) as out:
        out.load()
        return out.copy()


def _ai_video(ffmpeg: str, src: str, dst: str, o: MediaOptions, info: MediaInfo, progress, cancelled) -> str:
    """영상 AI 키우기: 장면을 사진으로 뽑기(15%) → AI로 키우기(70%) → 다시 영상으로(15%)."""
    tool = find_ai_tool(o.ai_tool)
    if not tool:
        raise ConvertError("AI 확대 프로그램(Real-ESRGAN)이 없어요")
    if not info.duration or not info.fps or not info.height:
        raise ConvertError("영상 길이·초당 프레임 수를 읽지 못해서 AI로 확대할 수 없어요")
    want_h = info.height * o.factor if o.factor else o.height
    scale = max(2, min(4, math.ceil(want_h / info.height)))
    model, s = _ai_model(o.ai, scale)
    frames = int(info.duration * info.fps) + 1
    # 임시 공간: 뽑은 장면(JPG) + 키운 장면(JPG)
    per = info.width * info.height * 0.35
    need = frames * per * (1 + s * s)
    work = tempfile.mkdtemp(prefix=".bangju_ai_", dir=os.path.dirname(dst) or None)
    try:
        free = shutil.disk_usage(work).free
        if free < need * 1.2:
            raise ConvertError(f"임시 공간이 모자라요: 약 {need / 1e9:.1f}GB가 필요한데 {free / 1e9:.1f}GB 남았어요. "
                               "짧은 영상으로 하거나 저장할 곳을 다른 드라이브로 바꿔 주세요.")
        d_in, d_out = os.path.join(work, "in"), os.path.join(work, "out")
        os.makedirs(d_in)
        os.makedirs(d_out)

        def part(a, b):
            return (lambda f: progress(a + (b - a) * f)) if progress else None

        ok, err = _run_ffmpeg([ffmpeg, "-hide_banner", "-nostdin", "-i", src, "-map", "0:v:0", "-vsync", "0",
                               "-q:v", "2", "-progress", "pipe:1", "-nostats",
                               os.path.join(d_in, "%08d.jpg")], info.duration, part(0, 0.15), cancelled)
        if not ok:
            raise ConvertError(STOPPED if cancelled and cancelled() else err)
        total = len(os.listdir(d_in))
        _run_ai(tool, d_in, d_out, model, s, "jpg", d_out, total, part(0.15, 0.85), cancelled)
        vf = f"scale=-2:{want_h}:flags=lanczos" if info.height * s != want_h else ""
        nv = o.gpu and ("h264_nvenc" if o.preset == "h264" else "hevc_nvenc") in encoders(ffmpeg)
        venc = _venc(o.preset, o.quality, nv)
        acodec = _audio_args(o, info, ffmpeg, copy_ok=True)
        args = [ffmpeg, "-hide_banner", "-nostdin", "-n", "-framerate", f"{info.fps:g}",
                "-i", os.path.join(d_out, "%08d.jpg"), "-i", src, "-map", "0:v:0",
                *(_audio_maps(pick_tracks(o, info), 1) if pick_tracks(o, info) != [] else []),
                *(["-vf", vf] if vf else []), *venc, "-pix_fmt", "yuv420p", *acodec, "-shortest",
                "-movflags", "+faststart", "-progress", "pipe:1", "-nostats", dst]
        ok, err = _run_ffmpeg(args, info.duration, part(0.85, 1.0), cancelled)
        if not ok:
            _remove_partial(dst)
            raise ConvertError(STOPPED if cancelled and cancelled() else err)
        return f"AI로 {s}배 확대했어요" + ("" if not vf else f" (→ {want_h}p)")
    finally:
        shutil.rmtree(work, ignore_errors=True)  # 이 앱이 만든 임시 장면만
