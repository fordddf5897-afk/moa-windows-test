"""윈도우 바로가기(.lnk)가 가리키는 파일 경로 읽기 — COM 없이 파일 형식(MS-SHLLINK)만 읽는다.

[프로그램 지우기]에 바탕화면 바로가기를 끌어다 놓으면 그 프로그램을 목록에서 찾는 데 쓴다.
읽기만 하고 아무것도 바꾸지 않는다. 설치 관리자형·스토어 앱 바로가기(경로가 없는 것)는 None.

경로를 찾는 차례 (1.1.9): ① LinkInfo(만들 때 풀어 둔 전체 경로) ② 환경 변수 경로 블록(%windir%\… — 윈도우 기본
바로가기가 흔히 이것만 가짐) ③ 셸 항목 목록(IDList: 내 PC → 드라이브 → 폴더 → 파일, 긴 이름) ④ 상대 경로.
"""

from __future__ import annotations

import ntpath
import os
import struct

HEADER_SIZE = 0x4C
LINK_CLSID = bytes.fromhex("0114020000000000c000000000000046")

HAS_ID_LIST = 0x01
HAS_LINK_INFO = 0x02
HAS_NAME = 0x04
HAS_RELATIVE_PATH = 0x08
HAS_WORKING_DIR = 0x10
HAS_ARGUMENTS = 0x20
HAS_ICON_LOCATION = 0x40
IS_UNICODE = 0x80
ENV_BLOCK = 0xA0000001
MY_COMPUTER = bytes.fromhex("e04fd020ea3a6910a2d808002b30309d")  # {20D04FE0-3AEA-1069-A2D8-08002B30309D}


def _cstr(data: bytes, at: int, wide: bool) -> str:
    if wide:
        end = at
        while end + 1 < len(data) and data[end:end + 2] != b"\0\0":
            end += 2
        return data[at:end].decode("utf-16-le", "replace")
    end = data.find(b"\0", at)
    raw = data[at:end if end >= 0 else len(data)]
    try:
        return raw.decode("mbcs")  # 윈도우: 이 PC의 코드 페이지
    except LookupError:
        return raw.decode("cp949", "replace")


def _id_list_path(data: bytes, pos: int, end: int) -> str | None:
    """셸 항목 목록에서 '내 PC → 드라이브 → 폴더… → 파일' 꼴만 경로로 바꾼다 (그 밖의 꼴은 None)."""
    parts: list[str] = []
    drive = ""
    while pos + 2 <= end:
        size = struct.unpack_from("<H", data, pos)[0]
        if size == 0:
            break
        if size < 3 or pos + size > end:
            return None
        item = data[pos:pos + size]
        kind = item[2]
        if kind == 0x1F:  # 뿌리 폴더: 내 PC만
            if len(item) < 20 or item[4:20] != MY_COMPUTER:
                return None
        elif kind & 0x70 == 0x20:  # 드라이브 "C:\"
            raw = item[3:].split(b"\0", 1)[0]
            try:
                drive = raw.decode("ascii")
            except UnicodeDecodeError:
                return None
            if len(drive) < 2 or drive[1] != ":":
                return None
        elif kind & 0x70 == 0x30 and drive:  # 폴더·파일
            name = _file_entry_name(item)
            if not name:
                return None
            parts.append(name)
        else:
            return None
        pos += size
    if not drive or not parts:
        return None
    return ntpath.join(drive if drive.endswith("\\") else drive + "\\", *parts)  # 윈도우 경로 (어디서 돌든)


def _file_entry_name(item: bytes) -> str | None:
    """폴더·파일 항목의 이름: 확장 블록(0xBEEF0004)의 긴 이름, 없으면 8.3 짧은 이름."""
    if len(item) < 15:
        return None
    unicode_short = bool(item[2] & 0x04)
    at = 14
    if unicode_short:
        short = _cstr(item, at, True)
        at += (len(short) + 1) * 2
    else:
        end = item.find(b"\0", at)
        if end < 0:
            return None
        short = item[at:end].decode("cp1252", "replace")
        at = end + 1
    if at % 2:
        at += 1
    # 확장 블록: 크기(2) 버전(2) 표시 BEEF0004(4) … 16바이트 자리에 긴 이름이 시작하는 곳
    sig = item.find(b"\x04\x00\xef\xbe", at)
    if sig >= 4:
        b = sig - 4
        bsize, version = struct.unpack_from("<HH", item, b)
        if bsize >= 20 and b + bsize <= len(item) + 2 and version >= 3:
            off = struct.unpack_from("<H", item, b + 16)[0]
            if not 18 <= off < bsize:
                off = {3: 20, 7: 38, 8: 42}.get(version, 46)
            if b + off < len(item):
                long = _cstr(item, b + off, True)
                if long:
                    return long
    return short or None


def _env_block_path(data: bytes, pos: int) -> str | None:
    """끝의 추가 데이터 블록 중 환경 변수 경로(%windir%\\notepad.exe 같은 것)."""
    while pos + 8 <= len(data):
        size, sig = struct.unpack_from("<II", data, pos)
        if size < 8:
            break
        if sig == ENV_BLOCK and size >= 8 + 260 + 520 and pos + size <= len(data):
            wide = _cstr(data, pos + 8 + 260, True)
            raw = wide or _cstr(data, pos + 8, False)
            if raw:
                return ntpath.expandvars(raw)
        pos += size
    return None


def target(path: str) -> str | None:
    try:
        with open(path, "rb") as f:
            data = f.read(1 << 20)
    except OSError:
        return None
    if len(data) < HEADER_SIZE or struct.unpack_from("<I", data, 0)[0] != HEADER_SIZE \
            or data[4:20] != LINK_CLSID:
        return None
    flags = struct.unpack_from("<I", data, 0x14)[0]
    pos = HEADER_SIZE
    id_list = None
    if flags & HAS_ID_LIST:
        n = struct.unpack_from("<H", data, pos)[0]
        id_list = (pos + 2, min(len(data), pos + 2 + n))
        pos += 2 + n
    result = None
    if flags & HAS_LINK_INFO and pos + 28 <= len(data):
        size, head, li_flags, _vol, base_off, _net, suffix_off = struct.unpack_from("<7I", data, pos)
        base = suffix = ""
        if head >= 0x24 and pos + 36 <= len(data):
            base_u, suffix_u = struct.unpack_from("<2I", data, pos + 28)
            if li_flags & 1 and base_u:
                base = _cstr(data, pos + base_u, True)
            if suffix_u:
                suffix = _cstr(data, pos + suffix_u, True)
        if li_flags & 1 and not base and base_off:
            base = _cstr(data, pos + base_off, False)
        if not suffix and suffix_off:
            suffix = _cstr(data, pos + suffix_off, False)
        if base:
            result = base + suffix if (not suffix or base.endswith("\\")) else os.path.join(base, suffix)
        pos += size
    # 이름·상대 경로·작업 폴더·인수·아이콘 글을 지나 끝의 추가 데이터 블록까지
    wide = bool(flags & IS_UNICODE)
    strings = {}
    for flag in (HAS_NAME, HAS_RELATIVE_PATH, HAS_WORKING_DIR, HAS_ARGUMENTS, HAS_ICON_LOCATION):
        if flags & flag and pos + 2 <= len(data):
            n = struct.unpack_from("<H", data, pos)[0]
            pos += 2
            raw = data[pos:pos + n * (2 if wide else 1)]
            strings[flag] = raw.decode("utf-16-le", "replace") if wide else raw.decode("cp949", "replace")
            pos += len(raw)
    if result is None:
        result = _env_block_path(data, pos)
    if result is None and id_list:
        result = _id_list_path(data, *id_list)
    if result is None:
        rel = strings.get(HAS_RELATIVE_PATH)  # 바로가기 옆 기준
        if rel:
            result = os.path.normpath(os.path.join(os.path.dirname(path), rel))
    return os.path.normpath(result) if result else None
