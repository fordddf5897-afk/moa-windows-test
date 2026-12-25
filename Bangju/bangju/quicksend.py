"""탐색기 오른쪽 클릭 메뉴에서 켜졌을 때, 이미 떠 있는 방주 창에 '빠르게' 넘기기.

파일 여러 개를 골라 [이름 한꺼번에 바꾸기]·[파일 변환]을 누르면 윈도우는 파일마다 명령을 하나씩 실행한다
(100개면 100번). 그때마다 화면 부품(PySide6)까지 불러오면 느리고 메모리를 많이 쓰므로, 여기서는
파이썬 기본 기능만으로 본 창의 로컬 연결(ui.ipc와 같은 이름)에 'open <할 일> <경로>' 한 줄을 보내고 끝낸다.

- 본 창이 없으면: 처음 온 하나만 앱을 정상으로 켜고(launch_claim), 나머지는 창이 뜰 때까지 기다렸다가 넘긴다.
- 이 PC 안의 연결만 쓴다 (윈도우: 이름 있는 파이프 \\\\.\\pipe\\Bangju-main-<사용자>, 그 밖: 임시 폴더의 소켓).
- PySide6를 import하지 않는다 (main.py가 앱보다 먼저 부른다).
"""

from __future__ import annotations

import os
import re
import sys
import time

FOLDER_ACTIONS = ("unwrap", "unwrap-in", "usage", "dup", "junk", "photos", "rename", "rename-in", "convert")
CLAIM_NAME = "quicksend.lock"
CLAIM_STALE = 25.0  # 초: 앱을 켜던 것이 멈췄으면 이만큼 뒤 다른 것이 이어받는다
WAIT_FOR_WINDOW = 30.0


def folder_action(argv: list[str]) -> tuple[str, str] | None:
    """'--unwrap <폴더>' 같은 인자 → ('unwrap', 폴더)."""
    for a in FOLDER_ACTIONS:
        flag = "--" + a
        if flag in argv:
            i = argv.index(flag)
            if i + 1 < len(argv):
                return a, clean_path(argv[i + 1])
    return None


def clean_path(p: str) -> str:
    """탐색기가 넘긴 경로 다듬기. 드라이브 바탕("D:\\")은 끝의 \\" 때문에 'D:"'로 들어오는 일이 있다."""
    p = p.strip().strip('"').strip()
    if re.fullmatch(r"[A-Za-z]:", p):
        p += "\\"
    return os.path.normpath(p) if p else p


def server_name() -> str:
    from bangju.core import watchctl

    return watchctl.server_name().replace("Bangju-watch-", "Bangju-main-")


# ---------- 보내기 ----------
def _send_windows(name: str, line: str, timeout: float) -> bool | None:
    """True = 보냄, None = 받을 창이 없음(또는 연결할 수 없음)."""
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.WaitNamedPipeW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD]
    k32.WaitNamedPipeW.restype = wintypes.BOOL
    k32.WriteFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                              ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    k32.WriteFile.restype = wintypes.BOOL
    k32.ReadFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                             ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    k32.ReadFile.restype = wintypes.BOOL
    k32.PeekNamedPipe.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
                                  ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    k32.PeekNamedPipe.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    invalid = ctypes.c_void_p(-1).value

    path = "\\\\.\\pipe\\" + name
    end = time.monotonic() + timeout
    while True:
        h = k32.CreateFileW(path, 0x80000000 | 0x40000000, 0, None, 3, 0, None)  # 읽기·쓰기, OPEN_EXISTING
        if h and h != invalid:
            break
        err = ctypes.get_last_error()
        if err == 231 and time.monotonic() < end:  # ERROR_PIPE_BUSY: 창이 다른 것을 받는 중, 잠깐 기다림
            k32.WaitNamedPipeW(path, 200)
            continue
        return None  # 2 = 창 없음, 5 = 권한 다름(관리자로 켠 창 등) → 늘 하던 대로 앱을 켠다
    try:
        data = (line + "\n").encode("utf-8")
        done = wintypes.DWORD(0)
        if not k32.WriteFile(h, data, len(data), ctypes.byref(done), None) or done.value != len(data):
            return None
        # 답(한 줄)을 받을 때까지 기다린다 → 창이 확실히 읽은 뒤에 끊는다. 막히지 않게 엿본 만큼만 읽는다.
        got = b""
        stop = time.monotonic() + 2.0
        buf = ctypes.create_string_buffer(4096)
        while b"\n" not in got and time.monotonic() < stop:
            avail = wintypes.DWORD(0)
            if not k32.PeekNamedPipe(h, None, 0, None, ctypes.byref(avail), None):
                break
            if avail.value:
                n = wintypes.DWORD(0)
                if not k32.ReadFile(h, buf, min(avail.value, 4096), ctypes.byref(n), None):
                    break
                got += buf.raw[:n.value]
            else:
                time.sleep(0.01)
        return True
    finally:
        k32.CloseHandle(h)


def _send_unix(name: str, line: str, timeout: float) -> bool | None:
    import socket
    import tempfile

    path = name if os.path.isabs(name) else os.path.join(os.environ.get("TMPDIR") or tempfile.gettempdir(), name)
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(path)
    except OSError:
        s.close()
        return None
    try:
        s.sendall((line + "\n").encode("utf-8"))
        got = b""
        s.settimeout(2.0)
        while b"\n" not in got:
            part = s.recv(4096)
            if not part:
                break
            got += part
    except OSError:
        pass
    finally:
        s.close()
    return True


def send_line(line: str, timeout: float = 3.0) -> bool | None:
    name = server_name()
    return _send_windows(name, line, timeout) if os.name == "nt" else _send_unix(name, line, timeout)


# ---------- 처음 온 하나만 앱 켜기 ----------
def _claim_path() -> str:
    from bangju.paths import app_data_dir

    return str(app_data_dir() / CLAIM_NAME)


def launch_claim() -> bool:
    """True면 이 프로세스가 앱을 켠다. False면 다른 것이 이미 켜는 중."""
    p = _claim_path()
    for _ in range(2):
        try:
            fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode("ascii"))
            os.close(fd)
            return True
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(p) > CLAIM_STALE:
                    os.remove(p)  # 켜던 것이 멈춤: 이어받는다
                    continue
            except OSError:
                continue
            return False
        except OSError:
            return True  # 표시 파일을 못 만들면 그냥 정상으로 켠다 (앱이 QLockFile로 한 번 더 막는다)
    return False


def release_claim() -> None:
    """앱 창이 뜨고 연결을 받을 준비가 되면 부른다."""
    try:
        os.remove(_claim_path())
    except OSError:
        pass


def _allow_foreground() -> None:
    if os.name != "nt":
        return
    try:
        import ctypes

        ctypes.windll.user32.AllowSetForegroundWindow(-1)  # ASFW_ANY: 본 창이 앞으로 나올 수 있게
    except Exception:  # noqa: BLE001
        pass


def try_forward(argv: list[str] | None = None) -> bool:
    """이미 떠 있는(또는 곧 뜰) 창에 넘겼으면 True. False면 앱을 정상으로 켜야 한다."""
    argv = sys.argv if argv is None else argv
    if "--elevated" in argv:
        return False
    action = folder_action(argv)
    if not action:
        return False
    line = f"open {action[0]} {action[1]}"
    _allow_foreground()
    try:
        if send_line(line):
            return True
        if launch_claim():
            return False  # 이 프로세스가 앱을 켠다
        end = time.monotonic() + WAIT_FOR_WINDOW
        while time.monotonic() < end:  # 다른 것이 켜는 중: 창이 뜨면 넘긴다
            time.sleep(0.2)
            if send_line(line):
                return True
            if not os.path.exists(_claim_path()):
                # 켜던 것이 끝났는데 창이 없다(실패했거나 그 사이 닫힘): 한 번 더 보내 보고 안 되면 직접 켠다
                time.sleep(0.3)
                if send_line(line):
                    return True
                launch_claim()
                return False
            if launch_claim():  # 켜던 것이 오래 멈춤: 이어받는다
                return False
    except Exception:  # noqa: BLE001 - 빠른 길이 안 되면 늘 하던 대로 앱을 켠다
        return False
    return False
