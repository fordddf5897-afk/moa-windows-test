"""Core Temp가 메모리에 적어 두는 CPU 온도 읽기 (1.11.0). 읽기만 한다.

Core Temp(https://www.alcpu.com/CoreTemp/)는 켜져 있는 동안 온도를 '공유 메모리'라는 자리에 적어 둔다.
LibreHardwareMonitor처럼 웹 서버를 거치지 않아서, 웹 서버 오류로 온도가 끊기는 일이 없다.
모양은 그 프로그램 누리집의 개발자 안내(CoreTempSharedDataEx)를 따른다. Core Temp가 꺼지면 이 자리도 없어진다.
"""

from __future__ import annotations

import ctypes
import os

NAMES = (r"CoreTempMappingObjectEx", r"Global\CoreTempMappingObjectEx",
         r"CoreTempMappingObject", r"Global\CoreTempMappingObject")
EXES = ("core temp.exe", "coretemp.exe")
FILE_MAP_READ = 0x4
ERROR_ACCESS_DENIED = 5


class Shared(ctypes.Structure):
    """옛 이름(CoreTempMappingObject)에도 있는 앞부분. 온도는 여기에 다 있다."""

    _pack_ = 4
    _layout_ = "ms"
    _fields_ = [("load", ctypes.c_uint32 * 256), ("tjmax", ctypes.c_uint32 * 128), ("cores", ctypes.c_uint32),
                ("cpus", ctypes.c_uint32), ("temp", ctypes.c_float * 256), ("vid", ctypes.c_float),
                ("speed", ctypes.c_float), ("fsb", ctypes.c_float), ("multiplier", ctypes.c_float),
                ("name", ctypes.c_char * 100), ("fahrenheit", ctypes.c_uint8), ("delta", ctypes.c_uint8)]


def parse(raw: bytes) -> tuple[str, float] | None:
    """(CPU 이름, 가장 뜨거운 코어의 섭씨 온도). 값이 이상하면 None."""
    if len(raw) < ctypes.sizeof(Shared):
        return None
    d = Shared.from_buffer_copy(raw[:ctypes.sizeof(Shared)])
    cpus, cores = d.cpus, d.cores
    if not (1 <= cpus <= 128 and 1 <= cores <= 256):
        return None
    best = None
    for i in range(min(cpus * cores, 256)):
        v = float(d.temp[i])
        if d.delta:  # '한계 온도까지 남은 도수'로 적는 CPU
            v = float(d.tjmax[min(i // cores, 127)]) - v
        if d.fahrenheit:
            v = (v - 32.0) * 5.0 / 9.0
        if 0.0 < v < 130.0 and (best is None or v > best):
            best = v
    if best is None:
        return None
    name = d.name.decode("ascii", "replace").strip()
    return name or "CPU", best


def read() -> tuple[bytes | None, str]:
    """(적혀 있는 내용, 상태). 상태: ok | none(그 자리가 없음 = 꺼져 있음) | denied(있는데 못 읽음)."""
    if os.name != "nt":
        return None, "none"
    from ctypes import wintypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenFileMappingW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    k.OpenFileMappingW.restype = wintypes.HANDLE
    k.MapViewOfFile.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
    k.MapViewOfFile.restype = ctypes.c_void_p
    k.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    state = "none"
    for name in NAMES:
        h = k.OpenFileMappingW(FILE_MAP_READ, False, name)
        if not h:
            if ctypes.get_last_error() == ERROR_ACCESS_DENIED:
                state = "denied"
            continue
        try:
            # 0 = 통째로. 자리는 늘 한 쪽(4096바이트)씩 잡히고 우리가 읽는 앞부분은 그보다 작다(2688바이트)
            p = k.MapViewOfFile(h, FILE_MAP_READ, 0, 0, 0)
            if not p:
                state = "denied"
                continue
            try:
                return ctypes.string_at(p, ctypes.sizeof(Shared)), "ok"
            finally:
                k.UnmapViewOfFile(p)
        finally:
            k.CloseHandle(h)
    return None, state


def temperature() -> tuple[tuple[str, float] | None, str]:
    """((CPU 이름, 온도) 또는 None, 상태). 상태: ok | none | denied | no_cpu(적혀 있는데 온도가 없음)."""
    raw, state = read()
    if raw is None:
        return None, state
    t = parse(raw)
    return t, "ok" if t else "no_cpu"
