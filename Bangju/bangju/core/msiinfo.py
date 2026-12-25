"""MSI로 설치한 프로그램의 설치 폴더 찾기 (1.1.10, 읽기만).

설치 목록(레지스트리)에 설치 폴더(InstallLocation)가 비어 있는 MSI 프로그램이 많다. 그러면 [프로그램 지우기]가
지운 뒤 남은 폴더를 찾지 못하고, 그 폴더가 '남은 폴더'로 잘못 보일 수 있다.
그래서 윈도우 설치 관리자(msi.dll)에 읽기만 하는 질문을 해서 찾는다.

 1) MsiGetProductInfoW(제품 코드, "InstallLocation") — 있으면 그것.
 2) 윈도우가 보관해 둔 설치 파일(LocalPackage, C:\\Windows\\Installer\\*.msi)을 읽기 전용으로 열어
    Component 표의 구성요소 ID를 읽는다.
 3) MsiGetComponentPathW로 구성요소마다 실제로 설치된 파일 경로를 받는다. (고치기·설치는 하지 않는 함수)
 4) 윈도우 폴더·공용 폴더(Common Files)·시작 메뉴·바탕화면에 깔린 것은 빼고, 파일이 가장 많이 모인
    프로그램 폴더 안에서 모든 파일을 담는 가장 깊은 폴더를 설치 폴더로 본다.

msi.dll은 윈도우에 들어 있고, 여기서 쓰는 함수는 모두 읽기만 한다. 결과는 프로그램을 켜 있는 동안 기억한다.
"""

from __future__ import annotations

import ctypes
import os
import re
import threading
from collections import Counter

from bangju.core import winfs

SAMPLE = 80  # 구성요소가 많으면 고르게 이만큼만 물어본다 (윈도우 점검: 다 물으면 하나에 0.5초)
_REG_PATH = re.compile(r"^\d\d:")  # 레지스트리 구성요소 ("01:\Software\...")
_memo: dict[str, str] = {}
_lock = threading.Lock()

ERROR_SUCCESS = 0
ERROR_MORE_DATA = 234
ERROR_NO_MORE_ITEMS = 259
INSTALLSTATE_LOCAL = 3
INSTALLSTATE_MOREDATA = -3
MSI_NULL_INTEGER = -0x80000000


class _Msi:
    def __init__(self):
        from ctypes import wintypes as w

        dll = ctypes.WinDLL("msi.dll")
        self.dll = dll
        H = w.ULONG  # MSIHANDLE
        self.H = H
        dll.MsiGetProductInfoW.argtypes = [w.LPCWSTR, w.LPCWSTR, w.LPWSTR, ctypes.POINTER(w.DWORD)]
        dll.MsiGetProductInfoW.restype = w.UINT
        dll.MsiOpenDatabaseW.argtypes = [w.LPCWSTR, w.LPCWSTR, ctypes.POINTER(H)]
        dll.MsiOpenDatabaseW.restype = w.UINT
        dll.MsiDatabaseOpenViewW.argtypes = [H, w.LPCWSTR, ctypes.POINTER(H)]
        dll.MsiDatabaseOpenViewW.restype = w.UINT
        dll.MsiViewExecute.argtypes = [H, H]
        dll.MsiViewExecute.restype = w.UINT
        dll.MsiViewFetch.argtypes = [H, ctypes.POINTER(H)]
        dll.MsiViewFetch.restype = w.UINT
        dll.MsiRecordGetStringW.argtypes = [H, w.UINT, w.LPWSTR, ctypes.POINTER(w.DWORD)]
        dll.MsiRecordGetStringW.restype = w.UINT
        dll.MsiRecordGetInteger.argtypes = [H, w.UINT]
        dll.MsiRecordGetInteger.restype = ctypes.c_int
        dll.MsiCloseHandle.argtypes = [H]
        dll.MsiCloseHandle.restype = w.UINT
        dll.MsiGetComponentPathW.argtypes = [w.LPCWSTR, w.LPCWSTR, w.LPWSTR, ctypes.POINTER(w.DWORD)]
        dll.MsiGetComponentPathW.restype = ctypes.c_int

    def product_info(self, code: str, prop: str) -> str:
        from ctypes import wintypes as w

        n = w.DWORD(260)
        for _ in range(3):
            buf = ctypes.create_unicode_buffer(n.value + 1)
            n.value = len(buf)
            r = self.dll.MsiGetProductInfoW(code, prop, buf, ctypes.byref(n))
            if r == ERROR_SUCCESS:
                return buf.value
            if r != ERROR_MORE_DATA:
                return ""
            n.value += 1
        return ""

    def component_ids(self, package: str) -> list[str]:
        """설치 파일을 읽기 전용(MSIDBOPEN_READONLY = 0)으로 열어 Component 표의 ComponentId를 읽는다."""
        from ctypes import wintypes as w

        db, view, rec = self.H(0), self.H(0), self.H(0)
        out: list[str] = []
        if self.dll.MsiOpenDatabaseW(package, None, ctypes.byref(db)) != ERROR_SUCCESS:
            return out
        try:
            # 레지스트리 키가 기준인 구성요소(Attributes 4)·키 경로가 없는 것은 빼고 파일이 기준인 것만
            q = "SELECT `ComponentId`, `Attributes` FROM `Component` WHERE `KeyPath` <> ''"
            if self.dll.MsiDatabaseOpenViewW(db, q, ctypes.byref(view)):
                return out
            try:
                if self.dll.MsiViewExecute(view, 0):
                    return out
                while len(out) < 20000:
                    if self.dll.MsiViewFetch(view, ctypes.byref(rec)) != ERROR_SUCCESS:
                        break
                    try:
                        buf = ctypes.create_unicode_buffer(64)
                        n = w.DWORD(len(buf))
                        attrs = self.dll.MsiRecordGetInteger(rec, 2)
                        if attrs != MSI_NULL_INTEGER and attrs & 0x4:
                            continue
                        if self.dll.MsiRecordGetStringW(rec, 1, buf, ctypes.byref(n)) == ERROR_SUCCESS and buf.value:
                            out.append(buf.value)
                    finally:
                        self.dll.MsiCloseHandle(rec)
            finally:
                self.dll.MsiCloseHandle(view)
        finally:
            self.dll.MsiCloseHandle(db)
        return out

    def component_path(self, code: str, comp: str) -> str:
        from ctypes import wintypes as w

        n = w.DWORD(520)
        for _ in range(3):
            buf = ctypes.create_unicode_buffer(n.value + 1)
            n.value = len(buf)
            st = self.dll.MsiGetComponentPathW(code, comp, buf, ctypes.byref(n))
            if st == INSTALLSTATE_LOCAL:
                return buf.value
            if st != INSTALLSTATE_MOREDATA:
                return ""
            n.value += 1
        return ""


_api: _Msi | None = None


def _msi() -> _Msi | None:
    global _api
    if os.name != "nt":
        return None
    if _api is None:
        try:
            _api = _Msi()
        except (OSError, AttributeError):
            return None
    return _api


def _excluded(d: str, env) -> bool:
    """설치 폴더로 볼 수 없는 곳: 윈도우 폴더, 공용 폴더, 시작 메뉴·바탕화면."""
    bad = [env.windir, *[os.path.join(pf, "Common Files") for pf in env.program_files], *env.desktops,
           os.path.join(env.program_data, "Microsoft", "Windows", "Start Menu"),
           os.path.join(env.appdata, "Microsoft", "Windows", "Start Menu"),
           os.path.join(env.program_data, "Package Cache")]
    return any(b and winfs.is_under(d, b) for b in bad)


def pick_dir(paths: list[str], env=None) -> str:
    """구성요소 경로들 → 설치 폴더. 파일이 가장 많이 모인 프로그램 폴더(윈도우·공용 폴더 아래 아님)를 고르고,
    그 안의 파일을 모두 담는 가장 깊은 폴더를 돌려준다. 못 고르면 ''."""
    from bangju.core import programs

    env = env or programs.Env.current()
    dirs = []
    for p in paths:
        if not p or _REG_PATH.match(p) or not os.path.isabs(p):
            continue
        d = p.rstrip("\\/") if p.endswith(("\\", "/")) else os.path.dirname(p)
        if d and not _excluded(d, env) and not programs.too_general(d, env):
            dirs.append(os.path.normpath(d))
    if not dirs:
        return ""

    def anchor(d: str) -> str:
        """d를 담은 폴더 가운데 Program Files 같은 '너무 넓은 곳' 바로 아래 폴더."""
        cur = d
        while True:
            parent = os.path.dirname(cur)
            if parent == cur or programs.too_general(parent, env):
                return cur
            cur = parent

    groups = Counter(winfs.norm(anchor(d)) for d in dirs)
    best = groups.most_common(1)[0][0]
    mine = [d for d in dirs if winfs.norm(anchor(d)) == best]
    common = os.path.commonpath(mine)
    return "" if programs.too_general(common, env) else common


def install_dir(code: str) -> str:
    """MSI 제품 코드({GUID}) → 설치 폴더 ('' = 모름). 윈도우가 아니면 늘 ''."""
    if not code:
        return ""
    with _lock:
        if code in _memo:
            return _memo[code]
    api = _msi()
    found = ""
    if api is not None:
        try:
            loc = api.product_info(code, "InstallLocation").strip().strip('"')
            from bangju.core import programs

            if loc and os.path.isabs(loc) and not programs.too_general(loc.rstrip("\\/")):
                found = loc.rstrip("\\/")
            else:
                found = components_dir(code)
        except OSError:
            found = ""
    with _lock:
        _memo[code] = found
    return found


def components_dir(code: str) -> str:
    """보관된 설치 파일의 구성요소가 실제로 깔린 곳으로 설치 폴더를 고른다 (기억하지 않음)."""
    api = _msi()
    if api is None:
        return ""
    pkg = api.product_info(code, "LocalPackage")
    if not pkg or not os.path.isfile(pkg):
        return ""
    return pick_dir([api.component_path(code, c) for c in sample(api.component_ids(pkg))])


def sample(items: list, n: int = SAMPLE) -> list:
    """앞·중간·뒤에서 고르게 n개."""
    if len(items) <= n:
        return items
    step = len(items) / n
    return [items[int(i * step)] for i in range(n)]


def known(code: str) -> str | None:
    """이미 찾아 둔 결과 (아직 안 찾았으면 None)."""
    with _lock:
        return _memo.get(code)
