"""1.14.0: 방주가 켠 도구(ffmpeg)를 중지할 때, 그 도구가 또 켠 것까지 같이 끝낸다.

choco·scoop 으로 깐 ffmpeg 는 진짜 ffmpeg 를 대신 켜 주는 작은 프로그램이다. 그것만 끝내면 진짜 ffmpeg 는
뒤에서 계속 돌며 새 파일을 쓰고, 방주는 만들다 만 파일을 지우지 못한다 (윈도우 시험기에서 찾음).

윈도우의 '작업 개체'에 넣어 두면 거기서 켜진 것까지 한 번에 끝낼 수 있다. 방주가 갑자기 꺼져도 같이 끝난다.
방주가 직접 켠 프로그램에만 쓴다.
"""

from __future__ import annotations

import os
import signal
import subprocess

NT = os.name == "nt"


def popen_args() -> dict:
    """subprocess.Popen 에 더할 것 (리눅스에서는 묶음으로 끝낼 수 있게 따로 켠다)."""
    return {} if NT else {"start_new_session": True}


class Tree:
    """방금 켠 프로그램 하나와 그것이 켠 것들."""

    def __init__(self, proc: subprocess.Popen):
        self.proc = proc
        self._job = _make_job(proc) if NT else None

    def kill(self) -> None:
        if NT:
            if self._job and _kernel().TerminateJobObject(self._job, 1):
                return
        else:
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
                return
            except OSError:
                pass
        try:
            self.proc.kill()
        except OSError:
            pass

    def close(self) -> None:
        """다 끝난 뒤에. 남은 것이 있으면 같이 끝난다."""
        if self._job:
            _kernel().CloseHandle(self._job)
            self._job = None


def _kernel():
    import ctypes
    from ctypes import wintypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = wintypes.HANDLE
    k.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    k.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    return k


def _make_job(proc: subprocess.Popen):
    """작업 개체를 만들어 넣는다. 안 되면 None (그때는 켠 것 하나만 끝낸다)."""
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("Basic", Basic), ("IoInfo", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    k = _kernel()
    job = k.CreateJobObjectW(None, None)
    if not job:
        return None
    x = Extended()
    x.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    ok = k.SetInformationJobObject(job, 9, ctypes.byref(x), ctypes.sizeof(x)) and \
        k.AssignProcessToJobObject(job, int(proc._handle))  # noqa: SLF001 - Popen 이 가진 핸들
    if not ok:
        k.CloseHandle(job)
        return None
    return job
