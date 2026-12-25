"""게임 폴더의 탐색기 그림을 표지로 (1.7.0).

윈도우가 정한 방법 그대로: 폴더 안에 숨김 파일 desktop.ini 하나(IconResource)를 두고 폴더에 '읽기 전용' 표시를 켠다.
(탐색기의 폴더 속성 → 사용자 지정 → 아이콘 바꾸기가 하는 일과 같다. 이 표시는 폴더 안 파일 쓰기와 상관없다.)
그림(.ico)은 게임 폴더가 아니라 %APPDATA%\\Bangju\\covers\\icons 에 둔다 — 게임 폴더에 넣는 것은 desktop.ini 하나뿐.

- 사용자가 설정에서 켤 때만. 끄면 원래대로 돌려놓는다 (전에 있던 desktop.ini 내용과 폴더 표시를 기억해 둔다).
- 이미 다른 그림을 정해 둔 폴더(남이 만든 IconResource·IconFile)는 건드리지 않는다.
- 기억: folder_icons.json {폴더: {path, before(원래 desktop.ini, base64 또는 null), attrs(폴더의 원래 표시)}}
"""

from __future__ import annotations

import base64
import hashlib
import io
import os
import re
import struct
from typing import Callable, Iterable

from bangju.core import jsonfile, winfs

R, H, S, NORMAL = 0x1, 0x2, 0x4, 0x80
INI = "desktop.ini"
SMALL, BIG = (16, 24, 32, 48), (64, 96, 128, 256)
_OURS = re.compile(r"covers[\\/]icons[\\/]f-[0-9a-f]{20}\.ico", re.IGNORECASE)
_SECTION = re.compile(r"^[ \t]*\[\.ShellClassInfo\][ \t]*(?=\r?\n|\r?\Z)", re.IGNORECASE | re.MULTILINE)
_ICON = re.compile(r"^[ \t]*(?:IconResource|IconFile)[ \t]*=[ \t]*([^\r\n]*)", re.IGNORECASE | re.MULTILINE)


def _state_path() -> str:
    from bangju.paths import app_data_dir

    return str(app_data_dir() / "folder_icons.json")


def icons_dir() -> str:
    from bangju.core.gameinfo import covers_dir

    d = os.path.join(covers_dir(), "icons")
    os.makedirs(d, exist_ok=True)
    return d


# ---------------------------------------------------------------- 그림 → .ico
def make_ico(cover: str) -> str:
    """표지로 아이콘 파일을 만들고 이름을 돌려준다. 이름에 그림 내용이 들어가서, 표지가 바뀌면 탐색기도 새로 읽는다."""
    with open(winfs.long_path(cover), "rb") as f:
        raw = f.read()
    name = "f-" + hashlib.sha1(b"1" + raw).hexdigest()[:20] + ".ico"
    out = os.path.join(icons_dir(), name)
    if os.path.isfile(out):
        return name
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(raw)) as im:
        im.load()
        im = ImageOps.exif_transpose(im).convert("RGBA")
    frames = []
    for n in (*SMALL, *BIG):
        if n in SMALL:  # 작은 아이콘은 가운데를 잘라 꽉 차게 (작을 때 여백이 있으면 무엇인지 안 보인다)
            pic = ImageOps.fit(im, (n, n), Image.Resampling.LANCZOS, centering=(0.5, 0.35))
        else:  # 큰 아이콘은 표지 전체가 보이게
            pic = Image.new("RGBA", (n, n), (0, 0, 0, 0))
            fit = ImageOps.contain(im, (n, n), Image.Resampling.LANCZOS)
            pic.alpha_composite(fit, ((n - fit.width) // 2, (n - fit.height) // 2))
        frames.append((n, _png(pic) if n >= 64 else _dib(pic)))
    head = struct.pack("<HHH", 0, 1, len(frames))
    off = len(head) + 16 * len(frames)
    entries, body = b"", b""
    for n, data in frames:
        entries += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(data), off + len(body))
        body += data
    tmp = out + ".tmp"
    with open(tmp, "wb") as f:
        f.write(head + entries + body)
    jsonfile.swap(tmp, out)
    return name


def _png(im) -> bytes:
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def _dib(im) -> bytes:
    """32비트 BMP 프레임 (작은 크기는 옛 프로그램도 읽게 PNG 가 아니라 이것으로)."""
    n = im.width
    rows = im.transpose(1).tobytes("raw", "BGRA")  # 1 = 위아래 뒤집기 (BMP 는 아래 줄부터)
    mask = b"\0" * (((n + 31) // 32) * 4 * n)
    return struct.pack("<IiiHHIIiiII", 40, n, n * 2, 1, 32, 0, len(rows) + len(mask), 0, 0, 0, 0) + rows + mask


# ---------------------------------------------------------------- 윈도우 표시
def _attrs(path: str) -> int:
    if os.name != "nt":
        return _fake.get(winfs.norm(path), 0)
    import ctypes

    k = ctypes.WinDLL("kernel32")
    k.GetFileAttributesW.restype = ctypes.c_uint32
    v = k.GetFileAttributesW(ctypes.c_wchar_p(winfs.long_path(path)))
    if v == 0xFFFFFFFF:
        raise OSError(f"폴더 표시를 읽지 못했어요: {path}")
    return v


def _set_attrs(path: str, v: int) -> None:
    if os.name != "nt":
        _fake[winfs.norm(path)] = v
        return
    import ctypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    if not k.SetFileAttributesW(ctypes.c_wchar_p(winfs.long_path(path)), ctypes.c_uint32((v & 0x31A7) or NORMAL)):
        raise ctypes.WinError(ctypes.get_last_error())


_fake: dict[str, int] = {}  # 시험(리눅스)용


def _notify(paths: Iterable[str]) -> None:
    """탐색기에 '이 폴더의 그림이 바뀌었다'고 알린다."""
    if os.name != "nt":
        return
    import ctypes

    sh = ctypes.WinDLL("shell32")
    ups = set()
    for p in paths:
        sh.SHChangeNotify(0x00002000, 0x0005, ctypes.c_wchar_p(p), None)  # SHCNE_UPDATEITEM · SHCNF_PATHW
        ups.add(os.path.dirname(p))
    for p in ups:
        sh.SHChangeNotify(0x00001000, 0x0005, ctypes.c_wchar_p(p), None)  # SHCNE_UPDATEDIR


# ---------------------------------------------------------------- desktop.ini
def _decode(raw: bytes) -> tuple[str, str]:
    for bom, enc in ((b"\xff\xfe", "utf-16-le"), (b"\xef\xbb\xbf", "utf-8")):
        if raw.startswith(bom):
            return raw[len(bom):].decode(enc, "replace"), enc
    return raw.decode("latin-1"), "latin-1"  # 옛 방식(ANSI): 바이트를 그대로 지키려고 latin-1 로만 오간다


def _encode(text: str, enc: str) -> bytes:
    bom = {"utf-16-le": b"\xff\xfe", "utf-8": b"\xef\xbb\xbf"}.get(enc, b"")
    return bom + text.encode(enc)


def _icon_ref(name: str) -> str:
    """desktop.ini 에 적을 자리. 사용자 이름이 한글이어도 깨지지 않게 %APPDATA% 로 적는다."""
    full = os.path.join(icons_dir(), name)
    base = os.environ.get("APPDATA", "")
    if base and winfs.is_under(full, base):
        return "%APPDATA%\\" + os.path.relpath(full, base)
    return full


def _merged(raw: bytes | None, ref: str) -> bytes | None:
    """원래 desktop.ini 에 우리 그림만 더한 것. 남이 정한 그림이 있으면 None (건드리지 않음)."""
    line = f"IconResource={ref},0"
    if not raw:
        text = f"[.ShellClassInfo]\r\n{line}\r\n"
        return _encode(text, "latin-1" if text.isascii() else "utf-16-le")
    text, enc = _decode(raw)
    m = _ICON.search(text)
    if m and not _OURS.search(m.group(1)) and ref not in m.group(1):
        return None
    if enc == "latin-1" and not line.isascii():
        return None  # 옛 글자 방식 파일에 한글 경로를 섞지 않는다
    if m:
        text = text[:m.start()] + line + text[m.end():]
    elif (sec := _SECTION.search(text)):
        text = text[:sec.end()] + "\r\n" + line + text[sec.end():]
    else:
        text = text.rstrip("\r\n") + f"\r\n[.ShellClassInfo]\r\n{line}\r\n"
    return _encode(text, enc)


def _read(path: str) -> bytes | None:
    try:
        with open(winfs.long_path(path), "rb") as f:
            return f.read(200_000)
    except FileNotFoundError:
        return None


def _write_ini(folder: str, data: bytes) -> None:
    ini = os.path.join(folder, INI)
    if os.path.exists(winfs.long_path(ini)):
        _set_attrs(ini, NORMAL)  # 숨김·시스템 파일은 그대로는 다시 쓸 수 없다
    with open(winfs.long_path(ini), "wb") as f:
        f.write(data)
    _set_attrs(ini, H | S)


# ---------------------------------------------------------------- 하나씩
def apply(folder: str, cover: str) -> str:
    """ok 바꿈 · same 이미 그 그림 · own 남이 정한 그림이 있어 그대로 둠."""
    ref = _icon_ref(make_ico(cover))
    ini = os.path.join(folder, INI)
    old = _read(ini)
    new = _merged(old, ref)
    if new is None:
        return "own"
    k = winfs.norm(folder)
    attrs = _attrs(folder)
    if new == old and attrs & R:
        return "same"
    st = jsonfile.read(_state_path())
    ours = bool(old) and bool(_OURS.search(_decode(old)[0]))
    if k not in st:
        # 원래 모습을 먼저 적어 두고 나서 바꾼다. 우리 것이 이미 있으면(압축을 풀었을 때 등) 원래는 '없음'으로 본다
        st[k] = {"path": folder, "before": None if old is None or ours else base64.b64encode(old).decode("ascii"),
                 "attrs": attrs & (R | S)}
        jsonfile.write(_state_path(), st)
    if new != old:
        _write_ini(folder, new)
    _set_attrs(folder, attrs | R)
    return "ok"


def revert(folder: str) -> bool:
    """우리가 바꾼 폴더만 원래대로. 그 사이 사용자가 다른 그림으로 바꿨으면 그대로 둔다."""
    k = winfs.norm(folder)
    st = jsonfile.read(_state_path())
    ini = os.path.join(folder, INI)
    now = _read(ini)
    if now is None or not _OURS.search(_decode(now)[0]):
        if k in st:
            st.pop(k)
            jsonfile.write(_state_path(), st)
        return False
    rec = st.get(k, {})
    if rec.get("before"):
        _write_ini(folder, base64.b64decode(rec["before"]))
    else:
        _set_attrs(ini, NORMAL)
        winfs.remove_made(ini)  # 방주가 만든 파일
    cur = _attrs(folder)
    if not rec.get("attrs", 0) & R:
        _set_attrs(folder, cur & ~R)
    if k in st:
        st.pop(k)
        jsonfile.write(_state_path(), st)
    return True


# ---------------------------------------------------------------- 여럿
def targets(recs: list[dict]) -> list[tuple[str, dict]]:
    """그림을 바꿀 폴더와 그 게임. 작품 번호가 위 폴더 이름에 있고 그 안에 게임이 하나뿐이면 위 폴더도
    (탐색기에서 먼저 보이는 것은 '[RJ…] 제목' 같은 위 폴더라서)."""
    from bangju.core.gameinfo import CODE

    paths = [r["path"] for r in recs]
    out = []
    for r in recs:
        p = r["path"].rstrip("\\/")
        out.append((p, r))
        up = os.path.dirname(p)
        if CODE.search(os.path.basename(up)) and not CODE.search(os.path.basename(p)) \
                and sum(1 for x in paths if winfs.is_under(x, up)) == 1:
            out.append((up, r))
    return out


def sync(recs: list[dict], on: bool, *, only: set[str] | None = None, protected: Iterable[str] = (),
         progress: Callable[[int, int, str], None] = lambda d, t, s: None, cancel: Callable[[], bool] = lambda: False) -> dict:
    """recs: games.list 의 줄(info.cover 가 붙은 것). on 이면 표지가 있는 폴더에 그림을, 아니면 모두 원래대로."""
    out = {"on": on, "changed": 0, "same": 0, "own": [], "reverted": 0, "failed": [], "cancelled": False}
    done: list[str] = []
    want: dict[str, tuple[str, str]] = {}
    if on:
        for folder, r in targets(recs):
            if (only is None or winfs.norm(r["path"]) in only) and (r.get("info") or {}).get("cover"):
                want[winfs.norm(folder)] = (folder, r["info"]["cover"])
    st = jsonfile.peek(_state_path())
    if only is None:
        back = [v.get("path", k) for k, v in st.items() if k not in want]
    else:  # 이 게임들 가운데 표지가 없어진 것
        mine = {winfs.norm(f) for f, r in targets(recs) if winfs.norm(r["path"]) in only}
        back = [v.get("path", k) for k, v in st.items() if k in mine and k not in want]
    total = len(want) + len(back)
    for i, (folder, cover) in enumerate(want.values()):
        if cancel():
            out["cancelled"] = True
            break
        progress(i, total, f"폴더 그림 바꾸는 중 · {os.path.basename(folder)}")
        if not os.path.isdir(winfs.long_path(folder)) or winfs.under_any(folder, list(protected)):
            continue
        try:
            how = apply(folder, cover)
        except (OSError, ValueError) as e:
            out["failed"].append({"path": folder, "why": getattr(e, "strerror", None) or str(e)})
            continue
        if how == "own":
            out["own"].append(folder)
        else:
            out["changed" if how == "ok" else "same"] += 1
            if how == "ok":
                done.append(folder)
    for i, folder in enumerate(back):
        if cancel():
            out["cancelled"] = True
            break
        progress(len(want) + i, total, f"폴더 그림 되돌리는 중 · {os.path.basename(folder)}")
        if not os.path.isdir(winfs.long_path(folder)):
            continue  # 보관함에 있거나 드라이브가 빠짐: 기억은 남겨 둔다
        try:
            if revert(folder):
                out["reverted"] += 1
                done.append(folder)
        except OSError as e:
            out["failed"].append({"path": folder, "why": e.strerror or str(e)})
    _notify(done)
    return out
