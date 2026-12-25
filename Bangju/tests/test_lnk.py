"""바로가기(.lnk) 경로 읽기 (0.12)."""

import struct

from bangju.core import lnk


def _header(flags: int) -> bytes:
    h = bytearray(0x4C)
    struct.pack_into("<I", h, 0, 0x4C)
    h[4:20] = lnk.LINK_CLSID
    struct.pack_into("<I", h, 0x14, flags)
    return bytes(h)


def _link_info_ansi(base: str, suffix: str = "") -> bytes:
    vol = struct.pack("<4I", 0x11, 3, 0x1234, 0x10) + b"\0"  # VolumeID + 빈 이름
    head = 0x1C
    vol_off = head
    base_off = vol_off + len(vol)
    b = base.encode("ascii") + b"\0"
    suf_off = base_off + len(b)
    s = suffix.encode("ascii") + b"\0"
    size = suf_off + len(s)
    return struct.pack("<7I", size, head, 1, vol_off, base_off, 0, suf_off) + vol + b + s


def _link_info_unicode(base: str, suffix: str = "") -> bytes:
    vol = struct.pack("<4I", 0x11, 3, 0x1234, 0x10) + b"\0"
    head = 0x24
    vol_off = head
    base_off = vol_off + len(vol)
    ab = b"\0"  # ANSI 칸은 비워 둔다
    suf_off = base_off + len(ab)
    asuf = b"\0"
    ub_off = suf_off + len(asuf)
    ub = base.encode("utf-16-le") + b"\0\0"
    us_off = ub_off + len(ub)
    us = suffix.encode("utf-16-le") + b"\0\0"
    size = us_off + len(us)
    return (struct.pack("<7I", size, head, 1, vol_off, base_off, 0, suf_off)
            + struct.pack("<2I", ub_off, us_off) + vol + ab + asuf + ub + us)


def test_ansi_local_path(tmp_path):
    p = tmp_path / "a.lnk"
    p.write_bytes(_header(lnk.HAS_LINK_INFO) + _link_info_ansi(r"C:\Program Files\Foo\foo.exe"))
    assert lnk.target(str(p)).replace("/", "\\").endswith(r"C:\Program Files\Foo\foo.exe")


def test_unicode_path_with_id_list_and_suffix(tmp_path):
    p = tmp_path / "b.lnk"
    idlist = struct.pack("<H", 6) + b"\x04\x00ab\0\0"
    data = _header(lnk.HAS_ID_LIST | lnk.HAS_LINK_INFO | lnk.IS_UNICODE) + idlist \
        + _link_info_unicode("D:\\게임\\", "놀이.exe")
    p.write_bytes(data)
    assert lnk.target(str(p)).replace("/", "\\").endswith("D:\\게임\\놀이.exe")


def test_relative_path_fallback(tmp_path):
    p = tmp_path / "c.lnk"
    rel = "..\\app\\run.exe"
    body = struct.pack("<H", len(rel)) + rel.encode("utf-16-le")
    p.write_bytes(_header(lnk.HAS_RELATIVE_PATH | lnk.IS_UNICODE) + body)
    got = lnk.target(str(p))
    assert got is not None and got.replace("\\", "/").endswith("app/run.exe")


def test_not_a_link(tmp_path):
    p = tmp_path / "x.lnk"
    p.write_bytes(b"MZ" + b"\0" * 100)
    assert lnk.target(str(p)) is None
    assert lnk.target(str(tmp_path / "없음.lnk")) is None
    (tmp_path / "short.lnk").write_bytes(b"\x4c\0\0\0")
    assert lnk.target(str(tmp_path / "short.lnk")) is None


# ---------- 1.1.9: 환경 변수 경로 블록·셸 항목 목록 (윈도우 기본 바로가기 꼴) ----------
def _str_data(*texts: str) -> bytes:
    out = b""
    for t in texts:
        out += struct.pack("<H", len(t)) + t.encode("utf-16-le")
    return out


def _env_block(target: str) -> bytes:
    ansi = target.encode("ascii", "replace")[:259].ljust(260, b"\0")
    uni = target.encode("utf-16-le")[:518].ljust(520, b"\0")
    body = ansi + uni
    return struct.pack("<II", 8 + len(body), lnk.ENV_BLOCK) + body


def _idlist(*names: str, drive: str = "C:\\", root=lnk.MY_COMPUTER) -> bytes:
    items = [struct.pack("<H", 20) + b"\x1f\x50" + root]
    d = b"\x2f" + drive.encode("ascii") + b"\0"
    d = d.ljust(23, b"\0")
    items.append(struct.pack("<H", 2 + len(d)) + d)
    for i, name in enumerate(names):
        kind = 0x32 if i == len(names) - 1 else 0x31
        short = (name[:6].encode("ascii", "replace").upper() + b"~1") + b"\0"
        if len(short) % 2:
            short += b"\0"
        long = name.encode("utf-16-le") + b"\0\0"
        ext = bytearray(46)  # 버전 9: 16바이트 자리에 긴 이름 시작(46)
        struct.pack_into("<HHI", ext, 0, 0, 9, 0xBEEF0004)
        struct.pack_into("<H", ext, 16, 46)
        ext = bytes(ext) + long + struct.pack("<H", 14 + len(short))
        ext = struct.pack("<H", len(ext)) + ext[2:]
        body = bytes([kind, 0]) + struct.pack("<IIH", 1234, 0, 0x20) + short + ext
        items.append(struct.pack("<H", 2 + len(body)) + body)
    data = b"".join(items) + b"\0\0"
    return struct.pack("<H", len(data)) + data


def test_env_block_target(tmp_path, monkeypatch):
    monkeypatch.setenv("windir", r"C:\Windows")
    p = tmp_path / "Notepad.lnk"
    flags = lnk.HAS_ID_LIST | lnk.HAS_RELATIVE_PATH * 0 | lnk.IS_UNICODE | 0x20 | 0x40 | 0x200
    data = _header(flags) + _idlist("Windows", "System32", "notepad.exe") + _str_data("-x", r"%windir%\system32\notepad.exe")
    data += _env_block(r"%windir%\system32\notepad.exe") + b"\0\0\0\0"
    p.write_bytes(data)
    got = lnk.target(str(p))
    assert got is not None and got.replace("/", "\\").lower().endswith(r"\system32\notepad.exe")
    assert "%" not in got  # 환경 변수를 풀었음


def test_id_list_only_target(tmp_path):
    p = tmp_path / "Game.lnk"
    p.write_bytes(_header(lnk.HAS_ID_LIST | lnk.IS_UNICODE) + _idlist("게임 폴더", "긴 이름의 게임.exe", drive="D:\\") + b"\0\0\0\0")
    got = lnk.target(str(p))
    assert got is not None and got.replace("/", "\\") == "D:\\게임 폴더\\긴 이름의 게임.exe"


def test_store_app_or_other_root_gives_none(tmp_path):
    p = tmp_path / "Calc.lnk"
    other = bytes(range(16))  # 내 PC가 아닌 뿌리 (스토어 앱·특수 폴더)
    p.write_bytes(_header(lnk.HAS_ID_LIST) + _idlist("x.exe", root=other) + b"\0\0\0\0")
    assert lnk.target(str(p)) is None
