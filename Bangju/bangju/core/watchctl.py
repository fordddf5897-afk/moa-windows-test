"""다운로드 알림 프로그램 켜기·끄기, 윈도우 시작 때 자동으로 켜기, 메모리 확인.

백신 오탐을 줄이려고 고른 방식:
- 따로 만든 실행 파일·서비스·드라이버 없이, 같은 앱을 '--watch'로 한 번 더 켠다. 트레이 아이콘이 늘 보인다.
- 윈도우 시작 때 켜기는 기본으로 꺼져 있다. 켜면 윈도우 표준 위치(HKCU ...\\Run) 한 곳에만 등록하고,
  작업 관리자 → 시작 앱에서도 보이고 끌 수 있다. 작업 스케줄러·PowerShell·시작 폴더 스크립트는 쓰지 않는다.
- 켜짐 여부는 watch.json에 둔다: 앱과 트레이 프로그램이 서로 덮어쓰지 않게 settings.json과 나눴다.
"""

from __future__ import annotations

import getpass
import json
import os
import re
import subprocess
import sys

from bangju.paths import app_data_dir, app_dir, is_frozen

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "BangjuDownloadAlert"


def server_name() -> str:
    user = re.sub(r"[^0-9A-Za-z_-]", "_", getpass.getuser() or "user")
    return f"Bangju-watch-{user}"


# ---------- 켜짐 상태 ----------
def _state_path():
    return app_data_dir() / "watch.json"


def load_state() -> dict:
    try:
        data = json.loads(_state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    return {"enabled": bool(data.get("enabled", False)), "autostart": bool(data.get("autostart", False)),
            "health": bool(data.get("health", False))}  # 0.13: PC 상태 알림 (같은 트레이 프로그램)


def save_state(**kw) -> dict:
    st = load_state()
    st.update({k: bool(v) for k, v in kw.items() if k in ("enabled", "autostart", "health")})
    p = _state_path()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(st), encoding="utf-8")
    os.replace(tmp, p)
    return st


def needed(st: dict) -> bool:
    """트레이 프로그램이 떠 있어야 하나: 다운로드 알림이나 PC 상태 알림 중 하나라도 켜져 있으면."""
    return bool(st.get("enabled") or st.get("health"))


# ---------- 실행 ----------
def launch_command() -> tuple[list[str], str]:
    """(명령, 작업 폴더). 개발 실행이면 pythonw로 main.py를 켠다 (작업 폴더와 상관없이 동작)."""
    if is_frozen():
        exe = os.path.abspath(sys.argv[0])
        return [exe, "--watch"], os.path.dirname(exe)
    py = sys.executable
    pyw = os.path.join(os.path.dirname(py), "pythonw.exe")
    if os.name == "nt" and os.path.exists(pyw):
        py = pyw
    return [py, str(app_dir() / "main.py"), "--watch"], str(app_dir())


def launch() -> bool:
    cmd, cwd = launch_command()
    try:
        flags = 0x00000200 if os.name == "nt" else 0  # CREATE_NEW_PROCESS_GROUP: 앱을 닫아도 같이 꺼지지 않게
        subprocess.Popen(cmd, cwd=cwd, close_fds=True, creationflags=flags,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False


# ---------- 윈도우 시작 때 켜기 ----------
def autostart_command() -> str:
    cmd, _cwd = launch_command()
    return subprocess.list2cmdline(cmd)


def autostart_registered() -> str | None:
    """등록된 명령 (없으면 None)."""
    if os.name != "nt":
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as h:
            return str(winreg.QueryValueEx(h, RUN_NAME)[0])
    except OSError:
        return None


def set_autostart(on: bool) -> str | None:
    """켜거나 끈다. 문제가 있으면 오류 문장."""
    if os.name != "nt":
        return None if not on else "윈도우에서만 쓸 수 있어요."
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as h:
            if on:
                winreg.SetValueEx(h, RUN_NAME, 0, winreg.REG_SZ, autostart_command())
            else:
                try:
                    winreg.DeleteValue(h, RUN_NAME)
                except FileNotFoundError:
                    pass
        return None
    except OSError as e:
        return f"윈도우 시작 설정을 바꾸지 못했어요 ({e.strerror or e}). 백신이 막았을 수 있어요."


def apply_autostart(state: dict | None = None) -> str | None:
    """켜짐·자동 시작 상태에 맞게 등록을 맞춘다 (앱 폴더를 옮겼으면 경로도 새로 쓴다)."""
    st = state or load_state()
    want = needed(st) and st["autostart"]
    have = autostart_registered()
    if want and have != autostart_command():
        return set_autostart(True)
    if not want and have is not None:
        return set_autostart(False)
    return None


# ---------- 메모리 ----------
def trim_memory() -> None:
    """쉬는 동안 쓰지 않는 메모리 쪽(대부분 화면 라이브러리)을 윈도우에 돌려준다.

    윈도우의 SetProcessWorkingSetSize(-1, -1): 많은 트레이 프로그램이 쓰는 표준 방법이다.
    필요해지면 윈도우가 다시 읽어 들인다.
    """
    import gc

    gc.collect()
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            k32 = ctypes.WinDLL("kernel32")
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            k32.SetProcessWorkingSetSize.argtypes = [wintypes.HANDLE, ctypes.c_size_t, ctypes.c_size_t]
            k32.SetProcessWorkingSetSize.restype = wintypes.BOOL
            k32.SetProcessWorkingSetSize(k32.GetCurrentProcess(), ctypes.c_size_t(-1).value, ctypes.c_size_t(-1).value)
        except Exception:  # noqa: BLE001
            pass
    else:
        try:
            import ctypes

            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except Exception:  # noqa: BLE001
            pass


def memory_mb() -> float:
    """이 프로세스가 쓰는 메모리(작업 집합). 모르면 0."""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            class PMC(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]

            k32 = ctypes.WinDLL("kernel32")
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            k32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
            k32.K32GetProcessMemoryInfo.restype = wintypes.BOOL
            pmc = PMC()
            pmc.cb = ctypes.sizeof(pmc)
            if k32.K32GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
                return pmc.WorkingSetSize / (1024 * 1024)
        except Exception:  # noqa: BLE001
            return 0.0
        return 0.0
    try:
        with open("/proc/self/status", encoding="ascii") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024
    except OSError:
        pass
    return 0.0
