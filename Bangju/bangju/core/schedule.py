"""윈도우 작업 스케줄러에 '규칙 정리 하루 한 번'을 등록·해제한다.

평소에는 아무것도 상주하지 않고, 정해진 시간에 앱이 '--run-rules'로 잠깐 켜져서
규칙대로 정리한 뒤 바로 끝난다. 그 시간에 PC가 꺼져 있었으면 다음에 켰을 때 실행된다.
"""

from __future__ import annotations

import locale
import os
import subprocess
import sys
import tempfile
from datetime import date
from xml.sax.saxutils import escape

from bangju.paths import app_dir, is_frozen

TASK_NAME = "방주 정리기 규칙 정리"
_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def autorun_command() -> tuple[str, str, str]:
    """(실행 파일, 인자, 작업 폴더)"""
    if is_frozen():
        exe = os.path.abspath(sys.argv[0])
        return exe, "--run-rules", os.path.dirname(exe)
    py = sys.executable
    pyw = os.path.join(os.path.dirname(py), "pythonw.exe")
    if os.name == "nt" and os.path.exists(pyw):
        py = pyw  # 실행될 때 검은 창이 뜨지 않게
    script = str(app_dir() / "main.py")
    return py, f'"{script}" --run-rules', str(app_dir())


def task_xml(hhmm: str) -> str:
    cmd, args, wd = autorun_command()
    start = f"{date.today().isoformat()}T{hhmm}:00"
    user = ""
    if os.environ.get("USERNAME"):
        dom = os.environ.get("USERDOMAIN", "")
        user = f"<UserId>{escape((dom + chr(92) if dom else '') + os.environ['USERNAME'])}</UserId>"
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>방주: 규칙 정리를 하루 한 번 실행합니다. 앱의 [규칙 정리] 탭에서 해제할 수 있습니다.</Description>
  </RegistrationInfo>
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>{start}</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>
    </CalendarTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      {user}
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT1H</ExecutionTimeLimit>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{escape(cmd)}</Command>
      <Arguments>{escape(args)}</Arguments>
      <WorkingDirectory>{escape(wd)}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def _schtasks(args: list[str]) -> tuple[int, str]:
    if os.name != "nt":
        return 1, "작업 스케줄러는 윈도우에서만 쓸 수 있어요."
    try:
        cp = subprocess.run(["schtasks", *args], capture_output=True, creationflags=_NO_WINDOW, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)
    enc = locale.getpreferredencoding(False) or "mbcs"
    out = (cp.stdout + cp.stderr).decode(enc, "replace").strip()
    return cp.returncode, out


def register(hhmm: str) -> tuple[bool, str]:
    xml = task_xml(hhmm)
    fd, tmp = tempfile.mkstemp(suffix=".xml")
    os.close(fd)
    try:
        with open(tmp, "w", encoding="utf-16") as f:
            f.write(xml)
        rc, out = _schtasks(["/Create", "/TN", TASK_NAME, "/XML", tmp, "/F"])
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    return rc == 0, out


def unregister() -> tuple[bool, str]:
    rc, out = _schtasks(["/Delete", "/TN", TASK_NAME, "/F"])
    return rc == 0, out


def is_registered() -> bool:
    rc, _ = _schtasks(["/Query", "/TN", TASK_NAME])
    return rc == 0


def registered_command() -> tuple[str, str] | None:
    """등록된 작업의 (실행 파일, 인자). 없거나 읽지 못하면 None."""
    import re
    from xml.sax.saxutils import unescape

    rc, out = _schtasks(["/Query", "/TN", TASK_NAME, "/XML"])
    if rc != 0:
        return None
    cmd = re.search(r"<Command>(.*?)</Command>", out, re.S)
    args = re.search(r"<Arguments>(.*?)</Arguments>", out, re.S)
    if not cmd:
        return None
    return unescape(cmd.group(1).strip()), unescape(args.group(1).strip()) if args else ""


def refresh_if_moved(hhmm: str) -> bool:
    """등록돼 있는데 방주 폴더를 옮겼으면(또는 exe로 바꿨으면) 새 경로로 다시 등록한다."""
    have = registered_command()
    if have is None:
        return False
    cmd, args, _wd = autorun_command()
    if os.path.normcase(have[0]) == os.path.normcase(cmd) and have[1] == args:
        return False
    ok, _out = register(hhmm)
    return ok
