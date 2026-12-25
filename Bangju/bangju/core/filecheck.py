"""1.15.0: 사진과 압축파일이 끝까지 멀쩡한지 확인한다 (깨진 파일 찾기). 읽기만 한다.

- 사진: Pillow 로 끝까지 풀어 본다. 잘렸거나 깨지면 도중에 오류가 난다.
- 압축파일: 7-Zip 의 시험(7z t)으로 안의 파일이 모두 멀쩡한지 본다. 압축을 풀어 놓지는 않는다.
모르는 형식·못 읽는 방식·암호가 걸린 것은 깨졌다고 하지 않는다 (잘못 알려 주는 쪽이 더 나쁘다).
"""

from __future__ import annotations

import contextlib
import os
import re
import threading
import time
import warnings
from typing import Callable

from bangju.core import filetypes, winfs
from bangju.core.rowcache import RowCache

OK, BROKEN, LOCKED, UNKNOWN = "ok", "broken", "locked", "unknown"
MAX_PIXELS = 200_000_000  # 이보다 큰 사진은 메모리를 너무 써서 보지 않는다
BIG_PIXELS = 40_000_000  # 이보다 큰 사진은 한 번에 하나씩만 (메모리)
_big = threading.Semaphore(1)
MAX_FRAMES = 200
ARCHIVES = {"zip", "7z", "rar", "gz", "tgz", "bz2", "xz", "tar", "cbz", "cbr", "cb7"}
_PART = re.compile(r"\.part(\d+)\.rar$", re.I)


class Cache(RowCache):
    """확인한 결과 (cache.db). 크기·수정한 때가 그대로면 다시 확인하지 않는다."""

    TABLE = "file_check"
    COLS = ("key", "size", "mtime", "state", "note", "updated")
    SCHEMA = "key TEXT PRIMARY KEY, size INTEGER, mtime REAL, state TEXT, note TEXT, updated REAL"

    def get(self, path: str, size: int, mtime: float) -> tuple[str, str] | None:
        row = self.row(winfs.norm(path))
        if not row or row[1] != size or abs(row[2] - mtime) > 1e-6:
            return None
        return row[3], row[4]

    def put(self, path: str, size: int, mtime: float, state: str, note: str) -> None:
        if state != UNKNOWN:
            self.keep(winfs.norm(path), size, mtime, state, note, time.time())


# ---------------------------------------------------------------- 사진
_CUT = "끝부분이 잘렸거나 깨졌어요. 일부만 보일 수 있어요"
_BAD = "사진으로 열 수 없어요 (앞부분이 깨졌어요)"
_ZERO = "내용이 모두 비어 있어요 (0으로만 채워짐)"
_SKIP = ("unsupported", "not supported", "codec configuration", "out of memory", "cannot handle", "no decode delegate")
_HEIF_BAD = ("end of file", "invalid input", "corrupt", "truncat", "insufficient", "decoder plugin generated an error")


def _zero_tail(lp: str) -> bool:
    """JPG 의 끝이 0으로만 채워져 있고 그 앞에 끝 표시(FF D9)도 없는지 — 받다 만 파일에 흔한데, 풀어 보면 오류가 안 난다."""
    size = os.path.getsize(lp)
    with open(lp, "rb") as f:
        f.seek(max(0, size - 4096))
        if size < 8192 or f.read(4096).strip(b"\0"):
            return False
        at = size
        while at > 0:
            n = min(1 << 20, at)
            f.seek(at - n)
            left = f.read(n).rstrip(b"\0")
            if left:
                return not left.endswith(b"\xff\xd9")
            at -= n
    return True


def image_state(path: str) -> tuple[str, str]:
    from PIL import Image, UnidentifiedImageError

    from bangju.core import photos

    ext = filetypes.ext_of(path)
    heif = ext in ("heic", "heif", "avif")
    if ext in ("heic", "heif") and not photos.enable_heif():
        return UNKNOWN, ""
    lp = winfs.long_path(path)
    try:
        with open(lp, "rb") as f:
            head = f.read(65536)
        if head and not head.strip(b"\0"):
            return BROKEN, _ZERO
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with Image.open(lp) as im:
                if im.width * im.height > MAX_PIXELS:
                    return UNKNOWN, ""
                if im.format in ("JPEG", "MPO") and _zero_tail(lp):
                    return BROKEN, "뒷부분이 비어 있어요 (덜 받았을 수 있어요)"
                if im.format == "JPEG":
                    im.draft("RGB", (max(1, im.width // 8), max(1, im.height // 8)))  # 끝까지 읽되 작게 풀어서 빠르게
                with _big if im.width * im.height > BIG_PIXELS else contextlib.nullcontext():
                    im.load()
                    for i in range(1, min(getattr(im, "n_frames", 1), MAX_FRAMES) if im.format in ("GIF", "WEBP", "PNG") else 1):
                        im.seek(i)
                        im.load()
        return OK, ""
    except UnidentifiedImageError:
        return (UNKNOWN, "") if heif or ext in ("tif", "tiff") else (BROKEN, _BAD)
    except (FileNotFoundError, PermissionError, MemoryError, NotImplementedError, Image.DecompressionBombError):
        return UNKNOWN, ""
    except EOFError:
        return BROKEN, _CUT
    except Exception as e:  # noqa: BLE001 - 부품마다 오류 종류가 달라서 글로 가려낸다
        said = str(e).lower()
        if heif:
            return (BROKEN, _CUT) if any(x in said for x in _HEIF_BAD) else (UNKNOWN, "")
        if isinstance(e, OSError) and e.errno is not None or any(x in said for x in _SKIP):
            return UNKNOWN, ""
        return BROKEN, _CUT


# ---------------------------------------------------------------- 압축파일
def is_later_volume(name: str) -> bool:
    """나눠 압축한 것의 둘째 조각부터 (첫 조각을 볼 때 같이 본다)."""
    m = _PART.search(name)
    return bool(m) and int(m.group(1)) != 1


def in_use(path: str) -> bool:
    """7-Zip 이 열 수 없는 파일인지 (다른 프로그램이 쓰고 있거나 권한이 없음).
    7-Zip 은 다른 프로그램이 쓰기로 열어 둔 것도 못 여니까, 윈도우에서는 같은 방법(읽기만 같이)으로 열어 본다."""
    lp = winfs.long_path(path)
    if os.name != "nt":
        return not os.access(lp, os.R_OK)
    import ctypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = ctypes.c_void_p
    k32.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                                ctypes.c_uint32, ctypes.c_void_p]
    h = k32.CreateFileW(lp, 0x80000000, 1, None, 3, 0, None)  # GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING
    if h is None or h == ctypes.c_void_p(-1).value:
        return True
    k32.CloseHandle(ctypes.c_void_p(h))
    return False


def archive_state(path: str, progress: Callable[[int], None] | None = None,
                  cancel: Callable[[], bool] = lambda: False) -> tuple[str, str]:
    """압축파일 시험. 7-Zip 이 없으면 gamearchive.Refused('no_7zip'), 중지하면 Refused('cancelled')."""
    from bangju.core import gamearchive

    if in_use(path):
        return UNKNOWN, ""
    code, out = gamearchive.run7(["t", "-pBangjuNoPassword", "--", path], progress=progress, cancel=cancel)
    state, note = read_test(code, out)
    if state == BROKEN and in_use(path):  # 7-Zip 은 못 연 것과 깨진 것을 비슷하게 말한다
        return UNKNOWN, ""
    return state, note


_BAD_7Z = re.compile(r"error: (crc failed|data error|unexpected end of data|headers error)(?! in encrypted)"
                     r"|^\s*(unexpected end of archive|headers error)", re.M)
_LOCKED_7Z = re.compile(r"error: wrong password|failed in encrypted file|error in encrypted file|cannot open encrypted archive")


def read_test(code: int, out: str) -> tuple[str, str]:
    """7z t 의 종료 코드와 오류 글 → (상태, 메모)."""
    if code in (0, 1):
        return OK, ""  # 1 = 경고 (끝에 다른 것이 붙어 있음 등) — 풀 수 있다
    if code != 2:
        return UNKNOWN, ""
    low = out.lower()
    bad = _BAD_7Z.search(low)  # 진행률이 같은 줄 앞에 붙어 나올 수 있다 ("0%    ERROR: CRC Failed : …")
    if (not bad and _LOCKED_7Z.search(low)) or ("cannot open encrypted archive" in low and "unexpected end" not in low):
        return LOCKED, "암호가 걸려 있어서 확인하지 못했어요"
    if not bad and "unsupported method" in low:
        return UNKNOWN, ""
    if "missing volume" in low:
        return BROKEN, "나눠 압축한 파일의 조각이 모자라요"
    if "is not archive" in low:
        return BROKEN, "압축파일이 아니거나 앞부분이 깨졌어요"
    if "unexpected end" in low:
        return BROKEN, "끝부분이 잘렸어요 (덜 받았을 수 있어요)"
    if bad:
        return BROKEN, "안에 든 파일이 깨졌어요. 일부는 풀릴 수 있어요"
    if re.search(r"can ?not open the file as", low):  # 'can't open as archive' 만 있으면 잠긴 파일일 수 있다
        return BROKEN, "압축파일로 열 수 없어요"
    return UNKNOWN, ""


def testable(path: str) -> bool:
    return filetypes.ext_of(path) in ARCHIVES and not is_later_volume(os.path.basename(path))
