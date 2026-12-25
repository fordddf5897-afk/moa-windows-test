"""휴지통으로 보내기.

윈도우에서는 SHFileOperationW를 직접 불러 FOF_WANTNUKEWARNING을 켠다.
휴지통 용량보다 큰 파일처럼 '휴지통에 못 넣고 바로 영구 삭제'되는 경우에
윈도우가 경고 창을 띄워 사용자가 멈출 수 있게 하기 위해서다.
윈도우가 아니면(테스트 환경) send2trash를 쓴다.
"""

from __future__ import annotations

import os


class RecycleError(Exception):
    pass


def send_to_recycle_bin(paths: list[str], silent: bool = False) -> None:
    """silent=True: 진행 창을 띄우지 않는다 (보관 기간이 지나 저절로 보낼 때).
    휴지통에 못 넣는 파일이면 윈도우가 '영구 삭제' 경고를 띄우는 건 silent여도 그대로다."""
    paths = [os.path.abspath(p) for p in paths]
    if not paths:
        return
    if os.name == "nt":
        _windows_recycle(paths, silent)
    else:
        from send2trash import send2trash

        try:
            send2trash(paths)
        except Exception as e:  # noqa: BLE001
            raise RecycleError(f"휴지통으로 보내지 못했어요 ({e})") from e


def _sh_delete(paths: list[str], flags: int, title: str) -> tuple[int, bool]:
    """SHFileOperationW(FO_DELETE). (윈도우 결과 코드, 중간에 취소됨)."""
    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("wFunc", wintypes.UINT),
            ("pFrom", ctypes.c_void_p),
            ("pTo", ctypes.c_void_p),
            ("fFlags", ctypes.c_ushort),
            ("fAnyOperationsAborted", wintypes.BOOL),
            ("hNameMappings", ctypes.c_void_p),
            ("lpszProgressTitle", wintypes.LPCWSTR),
        ]

    FO_DELETE = 0x0003
    # 경로 목록은 \0으로 구분하고 \0\0으로 끝나야 한다 (버퍼가 마지막 \0을 하나 더 붙인다)
    buf = ctypes.create_unicode_buffer("\0".join(paths) + "\0")
    op = SHFILEOPSTRUCTW()
    op.hwnd = None
    op.wFunc = FO_DELETE
    op.pFrom = ctypes.addressof(buf)
    op.pTo = None
    op.fFlags = flags
    op.lpszProgressTitle = title

    shell32 = ctypes.windll.shell32
    shell32.SHFileOperationW.argtypes = [ctypes.POINTER(SHFILEOPSTRUCTW)]
    shell32.SHFileOperationW.restype = ctypes.c_int
    rc = shell32.SHFileOperationW(ctypes.byref(op))
    return rc, bool(op.fAnyOperationsAborted)


FOF_SILENT = 0x0004
FOF_NOCONFIRMATION = 0x0010
FOF_ALLOWUNDO = 0x0040
FOF_NOERRORUI = 0x0400
FOF_WANTNUKEWARNING = 0x4000


# 1.1.9 (윈도우 점검에서 찾음): 휴지통(SHFileOperation)은 260자 가까운 경로를 휴지통에 못 넣는데, 그럴 때
# '보냈다'고 하고 영구 삭제해 버린다(경고도 없이). 방주는 이런 경로를 절대 넘기지 않는다 → 보관함 안의 짧은
# 곳으로 먼저 옮기고(journal.recycle_moves), 그래도 길면 보관함에 그대로 둔다.
MAX_PATH_SAFE = 250


BIN_PREFIX = 80  # 휴지통 안 경로 앞부분 'C:\\$Recycle.Bin\\S-1-5-21-…\\$R??????' 쯤


def too_long_for_bin(path: str) -> bool:
    return len(os.path.abspath(path)) >= MAX_PATH_SAFE


def deep_inside(folder: str, limit: int = 200_000) -> str | None:
    """폴더 안에 휴지통에 못 들어갈 만큼 긴 경로가 있으면 그 경로 (지금 경로나 휴지통 안 경로 기준). 없으면 None.
    이런 폴더를 보내면 윈도우가 '영구 삭제할까요?'를 묻는다(사용자가 없을 때 저절로 보낼 때도) → 안 보낸다."""
    from bangju.core import winfs

    base = os.path.abspath(folder)
    n = 0
    for dp, dns, fns in os.walk(winfs.long_path(base)):
        for name in dns + fns:
            full = os.path.join(dp, name)
            if full.startswith("\\\\?\\"):
                full = full[4:]
            rel = len(full) - len(base)
            if len(full) >= MAX_PATH_SAFE or BIN_PREFIX + rel >= MAX_PATH_SAFE:
                return full
            n += 1
            if n >= limit:
                return None
    return None


def _windows_recycle(paths: list[str], silent: bool = False) -> None:
    long = [p for p in paths if too_long_for_bin(p)]
    if long:  # 마지막 안전장치: 여기까지 오면 안 되지만, 와도 윈도우에 넘기지 않는다
        raise RecycleError(f"경로가 너무 길어 휴지통에 넣으면 윈도우가 영구 삭제해요 ({len(long[0])}자) — 보관함에 그대로 뒀어요")
    deep = next((d for d in (deep_inside(p) for p in paths if os.path.isdir(p)) if d), None)
    if deep:
        raise RecycleError(f"폴더 안에 경로가 너무 긴 파일이 있어 휴지통에 넣으면 윈도우가 영구 삭제하려 해요 ({len(deep)}자) "
                           "— 보관함에 그대로 뒀어요")
    flags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_WANTNUKEWARNING | (FOF_SILENT if silent else 0)
    rc, aborted = _sh_delete(paths, flags, "방주: 휴지통으로 보내는 중")
    if aborted:
        raise RecycleError("휴지통으로 보내는 작업을 중간에 취소했어요")
    if rc != 0:
        raise RecycleError(f"휴지통으로 보내지 못했어요 (윈도우 오류 코드 {rc:#x})")


# ---------- 휴지통에 들어갈 수 있는지 미리 보기 ----------
# 보관 기간이 지나 저절로 보낼 때는 사용자가 앞에 없을 수 있다.
# 휴지통이 없는 드라이브(USB 메모리·네트워크 드라이브)나 휴지통보다 큰 파일은
# 윈도우가 '영구 삭제할까요?' 경고를 띄우므로, 그런 파일은 미리 빼고 보관함에 그대로 둔다.

_BITBUCKET = r"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket\Volume"
_DRIVE_FIXED = 3
_cap_cache: dict[str, tuple[bool, int, str]] = {}


def can_recycle(path: str, size: int) -> tuple[bool, str]:
    """(휴지통에 넣을 수 있음, 못 넣으면 이유). 윈도우가 아니면 늘 된다고 본다."""
    if os.name != "nt":
        return True, ""
    root = os.path.splitdrive(os.path.abspath(path))[0] + "\\"
    if root not in _cap_cache:
        try:
            _cap_cache[root] = _drive_recycle_info(root)
        except Exception as e:  # noqa: BLE001 - 모르면 보내지 않는 쪽이 안전하다
            _cap_cache[root] = (False, 0, f"휴지통 정보를 읽지 못했어요 ({e})")
    ok, cap, why = _cap_cache[root]
    if not ok:
        return False, why
    if cap and size > cap * 0.9:
        return False, "휴지통보다 큰 파일이라 그대로 뒀어요"
    return True, ""


def clear_cache() -> None:
    _cap_cache.clear()


def _drive_recycle_info(root: str) -> tuple[bool, int, str]:
    """(휴지통 있음, 휴지통 최대 크기(바이트, 0 = 모름), 이유)."""
    import ctypes
    import winreg

    k32 = ctypes.windll.kernel32
    if k32.GetDriveTypeW(ctypes.c_wchar_p(root)) != _DRIVE_FIXED:
        return False, 0, "휴지통이 없는 드라이브(USB 메모리·네트워크 등)라서 그대로 뒀어요"
    buf = ctypes.create_unicode_buffer(64)
    guid = ""
    if k32.GetVolumeNameForVolumeMountPointW(ctypes.c_wchar_p(root), buf, 64):
        v = buf.value  # \\?\Volume{...}\
        if "{" in v and "}" in v:
            guid = v[v.index("{"): v.index("}") + 1]
    cap_mb = 0
    if guid:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _BITBUCKET + "\\" + guid) as k:
                try:
                    if int(winreg.QueryValueEx(k, "NukeOnDelete")[0]) == 1:
                        return False, 0, "이 드라이브는 휴지통을 쓰지 않게 설정돼 있어서 그대로 뒀어요"
                except OSError:
                    pass
                try:
                    cap_mb = int(winreg.QueryValueEx(k, "MaxCapacity")[0])
                except OSError:
                    pass
        except OSError:
            pass
    if cap_mb:
        return True, cap_mb * 1024 * 1024, ""
    # 설정을 못 읽으면 윈도우 기본값(드라이브의 약 5%)으로 본다
    total = ctypes.c_ulonglong(0)
    if k32.GetDiskFreeSpaceExW(ctypes.c_wchar_p(root), None, ctypes.byref(total), None):
        return True, int(total.value * 0.05), ""
    return True, 0, ""


# ---------- 휴지통 안 들여다보기 ($Recycle.Bin) ----------
# 휴지통으로 보낸 파일이 아직 휴지통에 있는지 알아보려고 쓴다 ([기록] 탭 새로 고침).
# 휴지통의 파일마다 $I…(원래 경로·크기·지운 시각)와 $R…(내용)이 짝으로 있다. 읽기만 한다.

def _key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def parse_info_file(data: bytes) -> str | None:
    """$I 파일에서 원래 경로를 읽는다. 버전 1(윈도우 비스타~8.1), 2(윈도우 10 이후)."""
    if len(data) < 24:
        return None
    ver = int.from_bytes(data[0:8], "little")
    if ver == 2:
        if len(data) < 28:
            return None
        n = int.from_bytes(data[24:28], "little")
        raw = data[28:28 + n * 2]
    elif ver == 1:
        raw = data[24:24 + 520]
    else:
        return None
    text = raw.decode("utf-16-le", errors="ignore").split("\x00")[0]
    return text or None


def read_bin_folder(folder: str) -> dict[str, list[tuple[str, str]]]:
    """한 사용자 휴지통 폴더({드라이브}\\$Recycle.Bin\\{SID})를 읽는다. {원래 경로: [($I, $R)…]}"""
    out: dict[str, list[tuple[str, str]]] = {}
    for name in os.listdir(folder):
        if not name.upper().startswith("$I"):
            continue
        ipath = os.path.join(folder, name)
        try:
            with open(ipath, "rb") as f:
                orig = parse_info_file(f.read(4096))
        except OSError:
            continue
        if orig:
            rpath = os.path.join(folder, "$R" + name[2:])
            out.setdefault(_key(orig), []).append((ipath, rpath))
    return out


def current_user_sid() -> str | None:
    """지금 사용자의 SID 문자열(S-1-5-21-…). 휴지통에서 내 폴더를 찾을 때 쓴다."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        adv = ctypes.WinDLL("advapi32", use_last_error=True)
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.LocalFree.argtypes = [ctypes.c_void_p]
        adv.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
        adv.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                            wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
        adv.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)]
        token = wintypes.HANDLE()
        if not adv.OpenProcessToken(k32.GetCurrentProcess(), 0x0008, ctypes.byref(token)):  # TOKEN_QUERY
            return None
        try:
            need = wintypes.DWORD(0)
            adv.GetTokenInformation(token, 1, None, 0, ctypes.byref(need))  # TokenUser
            if not need.value:
                return None
            buf = ctypes.create_string_buffer(need.value)
            if not adv.GetTokenInformation(token, 1, buf, need, ctypes.byref(need)):
                return None
            psid = ctypes.c_void_p.from_buffer(buf).value  # TOKEN_USER의 첫 칸이 SID 주소
            text = wintypes.LPWSTR()
            if not adv.ConvertSidToStringSidW(psid, ctypes.byref(text)):
                return None
            try:
                return text.value
            finally:
                k32.LocalFree(ctypes.cast(text, ctypes.c_void_p))
        finally:
            k32.CloseHandle(token)
    except Exception:  # noqa: BLE001
        return None


def recycle_bin_index(drive_root: str) -> dict[str, list[tuple[str, str]]] | None:
    """그 드라이브 휴지통에 있는 내 파일 {원래 경로: [($I, $R)…]}. 알 수 없으면 None (그때는 상태를 바꾸지 않는다)."""
    if os.name != "nt" or not os.path.isdir(drive_root):
        return None
    base = os.path.join(drive_root, "$Recycle.Bin")
    if not os.path.isdir(base):
        return {}  # 이 드라이브에서 휴지통을 한 번도 안 씀
    sid = current_user_sid()
    if sid:
        mine = os.path.join(base, sid)
        if not os.path.isdir(mine):
            return {}
        try:
            return read_bin_folder(mine)
        except OSError:
            return None
    # SID를 못 읽으면 열 수 있는 폴더를 모두 읽는다 (다른 사용자 폴더는 열리지 않는다)
    out: dict[str, list[tuple[str, str]]] = {}
    opened = False
    try:
        names = os.listdir(base)
    except OSError:
        return None
    for name in names:
        p = os.path.join(base, name)
        try:
            part = read_bin_folder(p)
        except OSError:
            continue
        opened = True
        for k, v in part.items():
            out.setdefault(k, []).extend(v)
    return out if opened else None


def find_in_bin(index: dict[str, list[tuple[str, str]]], path: str) -> list[tuple[str, str]]:
    """휴지통 목록에서 '원래 경로'가 path인 것 ($R가 실제로 있는 것만)."""
    return [(i, r) for i, r in index.get(_key(path), []) if os.path.lexists(r)]


# ---------- 영구 삭제 ([기록] 탭에서 사용자가 Shift+Delete로 고르고 확인했을 때만) ----------

def delete_permanently(path: str) -> None:
    """파일이나 폴더를 영구 삭제한다. 읽기 전용 표시가 있어도 지운다. 실패하면 OSError.

    1.1.2: 파이썬으로 못 지우면 윈도우 셸(SHFileOperation, 휴지통을 거치지 않는 지우기)로 한 번 더 해 본다.
    """
    import shutil
    import stat

    from bangju.core import winfs

    lp = winfs.long_path(path)

    def _writable_retry(func, p, _exc):
        os.chmod(p, stat.S_IWRITE)
        func(p)

    try:
        if os.path.isdir(lp) and not os.path.islink(lp):
            try:
                shutil.rmtree(lp, onexc=_writable_retry)
            except TypeError:  # Python 3.11 이하
                shutil.rmtree(lp, onerror=_writable_retry)
        else:
            try:
                os.remove(lp)
            except PermissionError:
                os.chmod(lp, stat.S_IWRITE)
                os.remove(lp)
    except OSError as first:
        if os.name != "nt" or not os.path.lexists(lp):
            raise
        plain = os.path.abspath(path)
        rc, aborted = _sh_delete([plain], FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI, "방주: 영구 삭제")
        if rc == 0 and not aborted and not os.path.lexists(lp):
            return
        raise OSError(first.errno, f"{first.strerror or first} · 윈도우 셸로도 실패 (코드 {rc:#x})") from first
