"""프로그램 제거 실행 (윈도우 전용).

- 시스템 복원 지점: 윈도우 PowerShell의 Checkpoint-Computer. 관리자 권한이 필요하고,
  윈도우는 기본으로 24시간에 하나만 만든다(그 안에 또 만들면 조용히 건너뜀). 만들었는지는 전후 번호로 확인한다.
- 제거 프로그램은 한 번에 하나씩 실행한다. 많은 제거 프로그램이 자기 복사본을 임시 폴더에 만들어 실행하고
  바로 끝나기 때문에, 실행한 프로세스가 끝나도 그 '자식' 프로세스가 끝날 때까지 기다린다.
  (제거 뒤에 브라우저로 설문 페이지를 여는 경우가 있어 브라우저·메모장은 기다리지 않는다.)
- 다 끝났는지는 레지스트리의 설치 항목이 없어졌는지로 확인한다.
- 사용자가 [다음으로 넘어가기]를 누르면 더 기다리지 않는다.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable

from bangju.core.programs import Program, exe_from_command

IS_WIN = os.name == "nt"
_NO_WINDOW = 0x08000000 if IS_WIN else 0
DONT_WAIT_FOR = {"chrome.exe", "msedge.exe", "firefox.exe", "iexplore.exe", "whale.exe", "opera.exe", "brave.exe",
                 "explorer.exe", "notepad.exe", "conhost.exe", "msedgewebview2.exe"}


# ---------- 관리자 권한 ----------
def is_admin() -> bool:
    if not IS_WIN:
        return False
    try:
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin(extra_args: list[str]) -> bool:
    """같은 앱을 관리자 권한으로 다시 연다 (UAC 확인 창). 열렸으면 True."""
    if not IS_WIN:
        return False
    import ctypes

    from bangju.paths import app_dir, is_frozen

    if is_frozen():
        exe = os.path.abspath(sys.argv[0])
        params = subprocess.list2cmdline(extra_args)
    else:
        exe = sys.executable
        pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")
        if os.path.exists(pyw):
            exe = pyw
        params = subprocess.list2cmdline(["-m", "bangju", *extra_args])
    ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, str(app_dir()), 1)
    return int(ret) > 32


# ---------- 복원 지점 ----------
@dataclass
class RestoreResult:
    status: str  # created | skipped | failed
    message: str


def create_restore_point(description: str) -> RestoreResult:
    if not IS_WIN:
        return RestoreResult("failed", "윈도우에서만 만들 수 있어요.")
    if not is_admin():
        return RestoreResult("failed", "복원 지점은 관리자 권한이 있어야 만들 수 있어요.")
    desc = description.replace("'", "''")[:200]
    script = (
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
        "try { "
        "$b = (Get-ComputerRestorePoint -ErrorAction SilentlyContinue | Sort-Object SequenceNumber | Select-Object -Last 1).SequenceNumber; "
        f"Checkpoint-Computer -Description '{desc}' -RestorePointType 'APPLICATION_UNINSTALL' -WarningAction SilentlyContinue -ErrorAction Stop; "
        "$a = (Get-ComputerRestorePoint -ErrorAction SilentlyContinue | Sort-Object SequenceNumber | Select-Object -Last 1).SequenceNumber; "
        "if ($a -and $a -ne $b) { 'CREATED' } else { 'SKIPPED' } "
        "} catch { 'FAILED: ' + $_.Exception.Message }"
    )
    ps = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0",
                      "powershell.exe")
    try:
        r = subprocess.run([ps, "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                           creationflags=_NO_WINDOW, timeout=300)
    except (OSError, subprocess.SubprocessError) as e:
        return RestoreResult("failed", f"복원 지점을 만들지 못했어요 ({e}).")
    out = r.stdout.decode("utf-8", "replace").strip()
    if "CREATED" in out:
        return RestoreResult("created", "시스템 복원 지점을 만들었어요.")
    if "SKIPPED" in out:
        return RestoreResult("skipped", "최근 24시간 안에 만든 복원 지점이 있어서 윈도우가 새로 만들지 않았어요. "
                                        "필요하면 그 복원 지점으로 되돌릴 수 있어요.")
    msg = out.replace("FAILED:", "").strip() or r.stderr.decode("utf-8", "replace").strip()
    return RestoreResult("failed", "복원 지점을 만들지 못했어요. 시스템 보호가 꺼져 있을 수 있어요 "
                                   f"(시스템 속성 → 시스템 보호).\n{msg[:300]}")


# ---------- 프로세스 ----------
_K32 = None


def _k32():
    """kernel32 함수에 인자·반환 형식을 정해 둔다 (64비트 핸들이 잘리지 않게)."""
    global _K32
    if _K32 is None:
        import ctypes
        from ctypes import wintypes

        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        k.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
        k.Process32FirstW.restype = wintypes.BOOL
        k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
        k.Process32NextW.restype = wintypes.BOOL
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.OpenProcess.restype = wintypes.HANDLE
        k.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.c_void_p] * 4
        k.GetProcessTimes.restype = wintypes.BOOL
        k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                 ctypes.POINTER(wintypes.DWORD)]
        k.QueryFullProcessImageNameW.restype = wintypes.BOOL
        k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k.WaitForSingleObject.restype = wintypes.DWORD
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.CloseHandle.restype = wintypes.BOOL
        k.GetProcessId.argtypes = [wintypes.HANDLE]
        k.GetProcessId.restype = wintypes.DWORD
        _K32 = k
    return _K32


def _snapshot() -> list[tuple[int, int, str]]:
    """[(pid, 부모 pid, 실행 파일 이름)]"""
    if not IS_WIN:
        return []
    import ctypes
    from ctypes import wintypes

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]

    k32 = _k32()
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)
    if not snap or snap == ctypes.c_void_p(-1).value:
        return []
    out = []
    try:
        e = PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(e)
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            out.append((e.th32ProcessID, e.th32ParentProcessID, e.szExeFile))
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    return out


def _open_query(pid: int):
    return _k32().OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION


def _start_time(pid: int) -> float | None:
    if not IS_WIN:
        return None
    import ctypes
    from ctypes import wintypes

    h = _open_query(pid)
    if not h:
        return None
    try:
        c, e, k, u = (wintypes.FILETIME() for _ in range(4))
        if not _k32().GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(k), ctypes.byref(u)):
            return None
        ft = (c.dwHighDateTime << 32) | c.dwLowDateTime
        return ft / 10_000_000 - 11644473600
    finally:
        _k32().CloseHandle(h)


def running_exe_paths() -> list[str]:
    """지금 실행 중인 프로그램들의 실행 파일 경로 (읽을 수 있는 것만)."""
    if not IS_WIN:
        return []
    import ctypes
    from ctypes import wintypes

    out = []
    for pid, _ppid, _name in _snapshot():
        if pid <= 4:
            continue
        h = _open_query(pid)
        if not h:
            continue
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(1024)
            if _k32().QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                out.append(buf.value)
        finally:
            _k32().CloseHandle(h)
    return out


def _shell_execute_runas(exe: str, params: str) -> tuple[int, int] | None:
    """관리자 권한이 필요한 제거 프로그램을 UAC로 실행. (프로세스 핸들, pid)"""
    import ctypes
    from ctypes import wintypes

    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG), ("hwnd", wintypes.HWND),
                    ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                    ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                    ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                    ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]

    info = SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = 0x40  # SEE_MASK_NOCLOSEPROCESS
    info.lpVerb = "runas"
    info.lpFile = exe
    info.lpParameters = params
    info.lpDirectory = os.path.dirname(exe) or None
    info.nShow = 1
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info)) or not info.hProcess:
        return None
    pid = _k32().GetProcessId(info.hProcess)
    return int(info.hProcess), int(pid)


def _handle_done(handle: int) -> bool:
    return _k32().WaitForSingleObject(handle, 0) == 0


def _close_handle(handle: int):
    _k32().CloseHandle(handle)


# ---------- 제거 명령 ----------
@dataclass
class Command:
    kind: str  # process | url
    text: str
    quiet: bool = False


def _is_nsis(exe: str) -> bool:
    try:
        with open(exe, "rb") as f:
            data = f.read(2 * 1024 * 1024)
        return b"Nullsoft" in data or b"NullsoftInst" in data
    except OSError:
        return False


def build_command(p: Program, quiet: bool) -> Command | None:
    raw = p.uninstall or p.quiet_uninstall
    if re.match(r"^[a-z][a-z0-9+.-]*://", raw.strip(), re.IGNORECASE):  # steam://uninstall/123 같은 주소
        return Command("url", raw.strip())
    if quiet and p.quiet_uninstall:
        return Command("process", p.quiet_uninstall, True)
    if p.msi and p.msi_code:
        return Command("process", f"msiexec.exe /x {p.msi_code}" + (" /qb /norestart" if quiet else ""), quiet)
    if not p.uninstall:
        return None
    cmd = p.uninstall.strip()
    exe = exe_from_command(cmd)
    if not cmd.startswith('"') and " " in exe:  # 따옴표 없이 공백이 든 경로
        cmd = f'"{exe}"' + cmd[len(exe):]
    is_quiet = False
    if quiet:
        base = os.path.basename(exe).lower()
        if re.match(r"unins\d{3}\.exe$", base):  # Inno Setup
            cmd += " /VERYSILENT /SUPPRESSMSGBOXES /NORESTART"
            is_quiet = True
        elif _is_nsis(exe) and " /s" not in cmd.lower():
            cmd += " /S"
            is_quiet = True
    return Command("process", cmd, is_quiet)


# ---------- 제거 실행 ----------
@dataclass
class UninstallResult:
    status: str  # removed | still | failed | skipped
    message: str


def counts_as_removed(p: Program, status: str) -> bool:
    """제거됐거나, 목록에는 남았지만 설치 폴더가 없어진 것(제거 프로그램이 항목을 못 지운 경우) → 찌꺼기를 찾아도 되나."""
    if status == "removed":
        return True
    inst = p.install_dir
    return status in ("still", "skipped") and bool(inst) and not os.path.isdir(inst)


_one_at_a_time = threading.Lock()  # 1.9.0: 방주 창과 모아 주문이 제거 프로그램을 동시에 돌리지 않게 (서로 충돌한다)


def run_uninstaller(
    p: Program,
    quiet: bool,
    still_installed: Callable[[], bool],
    skip: threading.Event,
    on_status: Callable[[str], None] = lambda s: None,
) -> UninstallResult:
    if not _one_at_a_time.acquire(blocking=False):
        return UninstallResult("failed", "다른 프로그램을 제거하는 중이에요. 그것이 끝난 뒤에 다시 해 주세요.")
    try:
        return _run_uninstaller(p, quiet, still_installed, skip, on_status)
    finally:
        _one_at_a_time.release()


def _run_uninstaller(
    p: Program,
    quiet: bool,
    still_installed: Callable[[], bool],
    skip: threading.Event,
    on_status: Callable[[str], None] = lambda s: None,
) -> UninstallResult:
    cmd = build_command(p, quiet)
    if cmd is None:
        return UninstallResult("failed", "제거 프로그램이 등록되어 있지 않아요.")
    if not IS_WIN:
        return UninstallResult("failed", "윈도우에서만 제거할 수 있어요.")
    if cmd.kind == "url":
        try:
            os.startfile(cmd.text)  # type: ignore[attr-defined]
        except OSError as e:
            return UninstallResult("failed", f"제거를 시작하지 못했어요 ({e.strerror or e}).")
        on_status("Steam(또는 다른 런처)의 제거 창에서 진행해 주세요…")
        deadline = time.time() + 30 * 60
        while time.time() < deadline and not skip.is_set():
            if not still_installed():
                return UninstallResult("removed", "제거했어요.")
            time.sleep(1.0)
        return UninstallResult("skipped" if skip.is_set() else "still", "아직 설치 목록에 남아 있어요.")

    started = time.time() - 2
    handle: int | None = None
    proc: subprocess.Popen | None = None
    try:
        proc = subprocess.Popen(cmd.text)
        root_pid = proc.pid
    except OSError as e:
        if getattr(e, "winerror", None) != 740:  # 740 = 관리자 권한 필요
            return UninstallResult("failed", f"제거 프로그램을 실행하지 못했어요 ({e.strerror or e}).")
        exe = exe_from_command(cmd.text)
        params = cmd.text.strip()
        params = params[len(exe) + 2:] if params.startswith('"') else params[len(exe):]
        got = _shell_execute_runas(exe, params.strip())
        if not got:
            return UninstallResult("failed", "관리자 권한 확인 창에서 취소했거나 실행하지 못했어요.")
        handle, root_pid = got
    on_status("제거 프로그램 창에서 진행해 주세요…" if not cmd.quiet else "조용히 제거하는 중…")

    tracked = {root_pid}
    idle_polls = 0
    gone_since: float | None = None
    try:
        while not skip.is_set():
            root_done = (proc.poll() is not None) if proc else _handle_done(handle)
            procs = _snapshot()
            alive_pids = {pid for pid, _pp, _n in procs}
            names = {pid: n.lower() for pid, _pp, n in procs}
            for pid, ppid, _n in procs:
                if ppid in tracked and pid not in tracked:
                    t = _start_time(pid)
                    if t is None or t >= started:
                        tracked.add(pid)
            waiting = [pid for pid in tracked if pid in alive_pids and names.get(pid) not in DONT_WAIT_FOR
                       and not (pid == root_pid and root_done)]
            if not waiting:
                idle_polls += 1
                if idle_polls >= 2:
                    break
            else:
                idle_polls = 0
            # 설치 항목이 없어진 지 20초가 지났는데도 창이 남아 있으면(재시작 안내 등) 더 기다리지 않는다
            if root_done and not still_installed():
                gone_since = gone_since or time.time()
                if time.time() - gone_since > 20:
                    break
            time.sleep(0.5)
    finally:
        if handle:
            _close_handle(handle)
    # 레지스트리 정리가 조금 늦게 끝나는 제거 프로그램이 있다
    for _ in range(12):
        if not still_installed():
            return UninstallResult("removed", "제거했어요.")
        if skip.is_set():
            break
        time.sleep(0.5)
    if skip.is_set():
        return UninstallResult("skipped", "기다리지 않고 넘어갔어요. 아직 설치 목록에 남아 있어요.")
    code = proc.returncode if proc else None
    if code in (1602, 1223):  # 사용자가 취소 (MSI / UAC)
        return UninstallResult("still", "제거를 취소했어요.")
    return UninstallResult("still", "제거 프로그램이 끝났지만 아직 설치 목록에 남아 있어요. "
                                    "취소했거나, 재시작해야 끝나는 프로그램일 수 있어요.")


# ---------- 다 끝났는데 남은 것 (1.1) ----------
@dataclass
class Diagnosis:
    reasons: list[str]
    stale: bool  # 프로그램은 이미 없고 설치 목록에 이름만 남은 것으로 보임 → '목록에서 이름만 지우기'를 권함
    needs_admin: bool


def is_uninstall_entry(key: str) -> bool:
    """윈도우 설치 목록(Uninstall 키) 바로 아래 항목인지. 이 항목만 '이름만 지우기'로 지울 수 있다."""
    from bangju.core import programs, regtool

    k = regtool.short(key).rstrip("\\")
    parent, _, name = k.rpartition("\\")
    return bool(name) and any(parent.lower() == root.lower() for root, _s in programs.UNINSTALL_ROOTS)


def _missing(path: str) -> bool:
    """정말 없나. 드라이브가 빠져 있으면(USB·외장·네트워크) 없어진 것이 아니라 알 수 없는 것이다 (1.17.0)."""
    if os.path.exists(path):
        return False
    drive = os.path.splitdrive(path)[0]
    return not drive or os.path.exists(drive + os.sep)


def diagnose(p: Program, admin: bool | None = None) -> Diagnosis:
    """제거했는데도 설치 목록에 남은 프로그램을 왜 못 지웠을지 짐작한다."""
    admin = is_admin() if admin is None else admin
    reasons: list[str] = []
    stale = False
    cmd = build_command(p, False)
    raw = p.uninstall or p.quiet_uninstall
    exe = exe_from_command(raw) if raw else ""
    if cmd is None:
        reasons.append("제거 프로그램이 등록돼 있지 않아요.")
    elif cmd.kind == "process" and exe and os.path.isabs(exe) and _missing(exe):
        reasons.append(f"제거 프로그램 파일이 없어요 ({exe}). 프로그램이 이미 지워졌는데 목록에 이름만 남았을 수 있어요.")
        stale = True
    inst = p.install_dir
    if inst and _missing(inst):
        reasons.append(f"설치 폴더가 이미 없어요 ({inst}).")
        stale = True
    needs_admin = p.scope in ("64", "32") and not admin
    if needs_admin:
        reasons.append("모든 사용자용으로 설치된 프로그램이라 관리자 권한이 있어야 지워질 수 있어요.")
    if p.msi and not stale:
        reasons.append("MSI로 설치된 프로그램이에요. 윈도우 설정 → 앱에서 지우면 될 때가 있어요.")
    if not reasons:
        reasons.append("제거 창에서 취소했거나, PC를 다시 시작해야 끝나는 프로그램일 수 있어요. "
                       "제거 프로그램이 따로 확인 창·설문 창을 띄웠는지도 봐 주세요.")
    return Diagnosis(reasons, stale and is_uninstall_entry(p.key), needs_admin)
