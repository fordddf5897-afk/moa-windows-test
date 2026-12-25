"""1.15.0: 파일의 앞부분을 읽어서 실제 형식을 알아본다 (확장자가 안 맞는 파일 찾기).

앞부분에 형식마다 정해진 표시가 있다 (JPG 는 FF D8 FF …). 확실히 아는 것만 답하고, 모르면 None.
서로 섞어 써도 되는 확장자(mp4·mov·m4v, mkv·webm …)는 안 맞는 것으로 보지 않는다.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from bangju.core import filetypes, winfs

HEAD = 4096


@dataclass(frozen=True)
class Real:
    key: str
    label: str  # 'JPG 사진'
    family: str  # image · video · audio · archive · document · web · program
    ext: str  # 고칠 때 쓸 확장자 ('' = 고치지 않는다)
    exts: frozenset  # 이 확장자면 맞는 것


def _r(key: str, label: str, family: str, exts: str, ext: str | None = None) -> Real:
    names = exts.split()
    return Real(key, label, family, names[0] if ext is None else ext, frozenset(names))


_MP4 = "mp4 m4v mov qt m4a m4b m4p m4r 3gp 3g2 f4v mj2 insv"
_ANY_AUDIO = "mp3 mp2 mpga aac flac tta ape wav aif aiff dsf"
TYPES = {r.key: r for r in (
    _r("jpg", "JPG 사진", "image", "jpg jpeg jfif jpe mpo"),
    _r("png", "PNG 사진", "image", "png apng"),
    _r("gif", "GIF 그림", "image", "gif"),
    _r("bmp", "BMP 그림", "image", "bmp dib"),
    _r("webp", "WebP 사진", "image", "webp"),
    _r("tif", "TIFF 사진", "image", "tif tiff"),
    _r("heic", "HEIC 사진", "image", "heic heif hif"),
    _r("avif", "AVIF 사진", "image", "avif avifs"),
    _r("psd", "포토샵 파일(PSD)", "document", "psd psb"),
    _r("mp4", "MP4 영상", "video", _MP4),
    _r("mov", "MOV 영상", "video", _MP4, "mov"),
    _r("m4a", "M4A 소리", "audio", _MP4, "m4a"),
    _r("mkv", "MKV 영상", "video", "mkv webm mka mks mk3d"),
    _r("webm", "WebM 영상", "video", "webm mkv mka weba"),
    _r("avi", "AVI 영상", "video", "avi divx"),
    _r("wmv", "WMV 영상·소리", "video", "wmv asf wma"),
    _r("flv", "FLV 영상", "video", "flv f4v"),
    _r("mpg", "MPG 영상", "video", "mpg mpeg vob mpe m2p m2v dat evo"),
    _r("ts", "TS 영상", "video", "ts mts m2ts m2t trp tp"),
    _r("rmvb", "RMVB 영상", "video", "rmvb rm ra"),
    _r("mp3", "MP3 소리", "audio", _ANY_AUDIO),
    _r("flac", "FLAC 소리", "audio", "flac"),
    _r("ogg", "OGG 소리", "audio", "ogg oga ogv opus ogm ogx spx"),
    _r("wav", "WAV 소리", "audio", "wav wave bwf"),
    _r("aiff", "AIFF 소리", "audio", "aiff aif aifc"),
    _r("ape", "APE 소리", "audio", "ape"),
    _r("zip", "ZIP 압축파일", "archive", "zip cbz"),
    _r("7z", "7Z 압축파일", "archive", "7z cb7"),
    _r("rar", "RAR 압축파일", "archive", "rar cbr"),
    _r("gz", "GZ 압축파일", "archive", "gz tgz"),
    _r("bz2", "BZ2 압축파일", "archive", "bz2 tbz tbz2"),
    _r("xz", "XZ 압축파일", "archive", "xz txz"),
    _r("tar", "TAR 묶음", "archive", "tar cbt"),
    _r("alz", "ALZ 압축파일", "archive", "alz"),
    _r("egg", "EGG 압축파일", "archive", "egg"),
    _r("pdf", "PDF 문서", "document", "pdf ai"),
    _r("html", "웹페이지", "web", "html htm xhtml mhtml", ""),
    _r("exe", "프로그램", "program", "exe dll scr sys ocx com cpl", ""),
)}
_COMIC = {"zip": "cbz", "rar": "cbr", "7z": "cb7", "tar": "cbt"}
# 이 확장자인 파일만 본다. 문서(docx·hwp …)와 프로그램이 자기 뜻대로 쓰는 확장자는 보지 않는다
CHECKED = frozenset(filetypes.IMAGE | (filetypes.VIDEO - {"asf"}) | filetypes.AUDIO | (filetypes.ARCHIVE - {"iso"})
                    | {"cbz", "cbr", "cb7", "tgz", "pdf"})


def real_type(head: bytes) -> Real | None:
    """앞부분(4KB) → 실제 형식."""
    k = _key(head)
    return TYPES[k] if k else None


def _key(h: bytes) -> str:
    if len(h) < 8:
        return ""
    if h[:3] == b"\xff\xd8\xff":
        return "jpg"
    if h[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if h[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if h[:4] == b"RIFF" and len(h) >= 12:
        return {b"WEBP": "webp", b"AVI ": "avi", b"WAVE": "wav"}.get(h[8:12], "")
    if h[:4] in (b"II*\0", b"MM\0*"):
        return "tif"
    if h[:2] == b"BM" and len(h) >= 18 and int.from_bytes(h[14:18], "little") in (12, 40, 52, 56, 64, 108, 124):
        return "bmp"
    if h[:4] == b"8BPS":
        return "psd"
    if h[4:8] == b"ftyp":
        return _ftyp(h)
    if h[4:8] in (b"moov", b"wide") or (h[4:8] == b"mdat" and h[:4] != b"\0\0\0\0"):
        return "mov"
    if h[:4] == b"\x1aE\xdf\xa3":
        return "webm" if b"webm" in h[:128] else "mkv" if b"matroska" in h[:128] else ""
    if h[:8] == b"\x30\x26\xb2\x75\x8e\x66\xcf\x11":
        return "wmv"
    if h[:4] == b"FLV\x01":
        return "flv"
    if h[:4] == b"\0\0\x01\xba":
        return "mpg"
    if h[:4] == b".RMF":
        return "rmvb"
    if h[:3] == b"ID3" and h[3] < 5:
        return "mp3"
    if h[:4] == b"fLaC":
        return "flac"
    if h[:4] == b"OggS":
        return "ogg"
    if h[:4] == b"FORM" and h[8:12] in (b"AIFF", b"AIFC"):
        return "aiff"
    if h[:4] == b"MAC " and len(h) >= 6 and 3000 <= int.from_bytes(h[4:6], "little") <= 5000:
        return "ape"
    if h[:4] in (b"PK\x03\x04", b"PK\x05\x06"):
        return "zip"
    if h[:6] == b"7z\xbc\xaf\x27\x1c":
        return "7z"
    if h[:6] == b"Rar!\x1a\x07":
        return "rar"
    if h[:3] == b"\x1f\x8b\x08":
        return "gz"
    if h[:3] == b"BZh" and h[4:10] in (b"1AY&SY", b"\x17rE8P\x90"):
        return "bz2"
    if h[:6] == b"\xfd7zXZ\0":
        return "xz"
    if h[:4] == b"ALZ\x01":
        return "alz"
    if h[:4] == b"EGGA":
        return "egg"
    if h[257:262] == b"ustar":
        return "tar"
    if h[:5] == b"%PDF-":
        return "pdf"
    for start, step in ((0, 188), (4, 192)):
        if len(h) > start + 4 * step and all(h[start + i * step] == 0x47 for i in range(5)):
            return "ts"
    if h[:2] == b"MZ" and len(h) >= 64:
        at = int.from_bytes(h[60:64], "little")
        return "exe" if h[at:at + 4] == b"PE\0\0" else ""
    text = h[:512].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if text.startswith((b"<!doctype html", b"<html")):
        return "html"
    return ""


def _ftyp(h: bytes) -> str:
    """ISO 상자(ftyp): 영상·소리·HEIC·AVIF 가 같은 틀을 쓴다 → 이름표(brand)로 나눈다."""
    size = min(int.from_bytes(h[:4], "big") or 16, len(h), 256)
    major = h[8:12]
    brands = {h[i:i + 4] for i in range(16, size - 3, 4)} | {major}
    if major in (b"avif", b"avis") or (major in (b"mif1", b"msf1") and b"avif" in brands):
        return "avif"
    if major in (b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx") or \
            (major in (b"mif1", b"msf1") and brands & {b"heic", b"heix"}):
        return "heic"
    if major in (b"mif1", b"msf1", b"crx ", b"jxl ", b"jp2 ", b"jpx "):
        return ""
    if major == b"qt  ":
        return "mov"
    if major in (b"M4A ", b"M4B ", b"M4P "):
        return "m4a"
    return "mp4"


def is_a(label: str) -> str:
    """'JPG 사진' → 'JPG 사진이에요', 'MP3 소리' → 'MP3 소리예요'."""
    c = ord(label[-1])
    return label + ("예요" if 0xAC00 <= c <= 0xD7A3 and (c - 0xAC00) % 28 == 0 else "이에요")


def read_head(path: str) -> bytes:
    with open(winfs.long_path(path), "rb") as f:
        return f.read(HEAD)


def mismatch(path: str, head: bytes | None = None) -> Real | None:
    """확장자가 실제 형식과 안 맞으면 실제 형식."""
    ext = filetypes.ext_of(path)
    if ext not in CHECKED:
        return None
    real = real_type(read_head(path) if head is None else head)
    return None if real is None or ext in real.exts else real


def fixed_name(name: str, real: Real) -> str:
    """'a.png' (실제로는 JPG) → 'a.jpg'. '사진.jpg.png' 처럼 맞는 확장자가 앞에 이미 있으면 뒤의 것만 뗀다."""
    if not real.ext:
        return ""
    stem, old = os.path.splitext(name)
    if filetypes.ext_of(stem) in real.exts and os.path.splitext(stem)[0]:
        return stem
    ext = _COMIC.get(real.key, real.ext) if old.lower() in (".cbz", ".cbr", ".cb7", ".cbt") else real.ext
    return f"{stem}.{ext}"
