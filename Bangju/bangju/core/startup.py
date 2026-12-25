"""시작할 때 켜지는 프로그램 (0.13): 보기와 켜기·끄기.

윈도우 작업 관리자의 '시작 앱'과 같은 방법을 쓴다:
- 목록: 레지스트리 Run 키(현재 사용자 · 모든 사용자 · 32비트)와 시작 프로그램 폴더(현재 사용자 · 모든 사용자).
- 끄기·켜기: 등록은 그대로 두고 StartupApproved 키에 '사용 안 함/사용' 표시만 쓴다. 그래서 언제든 다시 켤 수 있고,
  윈도우 작업 관리자·설정 → 앱 → 시작 프로그램에도 똑같이 보인다. 지우거나 새로 등록하지 않는다.
- 모든 사용자용(HKLM·공용 시작 폴더)은 관리자 권한이 있어야 바꿀 수 있다.
- 0.13.1: 스토어(MSIX) 앱의 '시작 작업'도 읽고 바꾼다(작업 관리자와 같은 State 값: 1=사용자가 끔, 2=켬).
- 작업 스케줄러로 켜지는 것(예: 바탕화면 변경기)은 여기 나오지 않는다.
"""

from __future__ import annotations

import os
import re
import struct
import time
from dataclasses import dataclass

RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN32 = r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run"
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"
APPX = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\SystemAppData"


@dataclass
class Entry:
    name: str  # 레지스트리 값 이름 또는 시작 폴더의 파일 이름
    command: str
    exe: str
    source: str  # 'user_run' | 'machine_run' | 'machine_run32' | 'user_folder' | 'common_folder' | 'store'
    enabled: bool
    file: str = ""  # 시작 폴더 항목의 전체 경로 · 스토어 앱이면 '패키지\\작업' 키
    policy: bool = False  # 회사·학교 정책으로 정해져서 못 바꿈 (스토어 앱 State 3·4)

    @property
    def ident(self) -> str:
        """다시 읽어도 같은 항목을 찾는 이름."""
        return f"{self.source}|{self.name}"

    @property
    def machine(self) -> bool:
        return self.source.startswith(("machine", "common"))

    @property
    def where(self) -> str:
        return SOURCE_NAMES.get(self.source, self.source)

    @property
    def approved(self) -> tuple[str, str]:
        """(HKCU|HKLM, StartupApproved 아래 키 이름)."""
        sub = {"user_run": "Run", "machine_run": "Run", "machine_run32": "Run32",
               "user_folder": "StartupFolder", "common_folder": "StartupFolder", "store": ""}[self.source]
        return ("HKLM" if self.machine else "HKCU"), sub

    @property
    def display(self) -> str:
        if self.source == "store":
            return store_display(self.name)
        base = os.path.splitext(self.name)[0] if self.source.endswith("folder") else self.name
        return base or os.path.basename(self.exe)


SOURCE_NAMES = {
    "user_run": "레지스트리 (나만)", "machine_run": "레지스트리 (모든 사용자)",
    "machine_run32": "레지스트리 (모든 사용자, 32비트)", "user_folder": "시작 프로그램 폴더 (나만)",
    "common_folder": "시작 프로그램 폴더 (모든 사용자)", "store": "스토어 앱 (나만)",
}


def store_display(name: str) -> str:
    """'5319275A.WhatsAppDesktop_cv1g1gvanyjgm\\WhatsAppStartupTask' → 'WhatsAppDesktop'."""
    fam = name.split("\\", 1)[0]
    base = fam.split("_", 1)[0]
    return base.split(".", 1)[1] if "." in base else base


# ---------- 명령 → exe ----------
WRAPPERS = ("rundll32.exe", "rundll32", "cmd.exe", "cmd")


def exe_from_command(cmd: str) -> str:
    """'"C:\\a b\\x.exe" --tray' → C:\\a b\\x.exe. rundll32·cmd 같은 그릇이면 그 뒤의 파일."""
    c = os.path.expandvars((cmd or "").strip())
    if not c:
        return ""
    if c.startswith('"'):
        end = c.find('"', 1)
        first, rest = (c[1:end], c[end + 1:]) if end > 0 else (c[1:], "")
    else:
        tokens = c.split(" ")
        first, rest = tokens[0], " ".join(tokens[1:])
        if first.lower() not in WRAPPERS:
            # 따옴표 없는 빈칸 든 경로: 'C:\Program Files\x.exe -a' → 확장자가 나올 때까지 이어 붙인다
            for i in range(1, len(tokens) + 1):
                cand = " ".join(tokens[:i])
                if re.search(r"\.(exe|com|bat|cmd|lnk)$", cand, re.IGNORECASE):
                    first, rest = cand, " ".join(tokens[i:])
                    break
    if os.path.basename(first).lower() in WRAPPERS and rest.strip():
        inner = exe_from_command(re.sub(r"^/[ck]\s+", "", rest.strip(), flags=re.IGNORECASE))
        return inner or first
    return first


# ---------- StartupApproved 값 ----------
def approved_value(enabled: bool, now: float | None = None) -> bytes:
    """작업 관리자가 쓰는 12바이트: 앞 4바이트 2=사용, 3=사용 안 함 + 끈 시각(FILETIME)."""
    if enabled:
        return struct.pack("<I", 2) + b"\0" * 8
    ft = int(((now or time.time()) + 11644473600) * 10_000_000)
    return struct.pack("<IQ", 3, ft)


def is_enabled_value(data) -> bool:
    """값이 없거나 첫 바이트가 짝수면 켜짐(2·6), 홀수면 꺼짐(3·7)."""
    if not data:
        return True
    try:
        return (bytes(data)[0] & 1) == 0
    except Exception:  # noqa: BLE001
        return True


# ---------- 읽기 ----------
def _hive(name: str):
    import winreg

    return winreg.HKEY_LOCAL_MACHINE if name == "HKLM" else winreg.HKEY_CURRENT_USER


def _values(hive, path: str) -> dict[str, object]:
    import winreg

    out: dict[str, object] = {}
    try:
        with winreg.OpenKey(hive, path) as h:
            i = 0
            while True:
                try:
                    name, data, _t = winreg.EnumValue(h, i)
                except OSError:
                    break
                out[name] = data
                i += 1
    except OSError:
        pass
    return out


def _startup_folders() -> list[tuple[str, str]]:
    appdata = os.environ.get("APPDATA", "")
    progdata = os.environ.get("ProgramData", r"C:\ProgramData")
    tail = os.path.join("Microsoft", "Windows", "Start Menu", "Programs", "Startup")
    return [("user_folder", os.path.join(appdata, tail)), ("common_folder", os.path.join(progdata, tail))]


def list_entries() -> list[Entry]:
    if os.name != "nt":
        return []
    import winreg

    from bangju.core import lnk

    out: list[Entry] = []
    for source, hive, path in (("user_run", winreg.HKEY_CURRENT_USER, RUN),
                               ("machine_run", winreg.HKEY_LOCAL_MACHINE, RUN),
                               ("machine_run32", winreg.HKEY_LOCAL_MACHINE, RUN32)):
        vals = _values(hive, path)
        e0 = Entry("", "", "", source, True)
        appr = _values(_hive(e0.approved[0]), APPROVED + "\\" + e0.approved[1])
        for name, cmd in vals.items():
            if not name or not isinstance(cmd, str):
                continue
            out.append(Entry(name, cmd, exe_from_command(cmd), source, is_enabled_value(appr.get(name))))
    for source, folder in _startup_folders():
        e0 = Entry("", "", "", source, True)
        appr = _values(_hive(e0.approved[0]), APPROVED + "\\" + e0.approved[1])
        try:
            names = sorted(os.listdir(folder), key=str.lower)
        except OSError:
            continue
        for fn in names:
            if fn.lower() == "desktop.ini":
                continue
            full = os.path.join(folder, fn)
            if not os.path.isfile(full):
                continue
            target = lnk.target(full) if fn.lower().endswith(".lnk") else full
            out.append(Entry(fn, full, target or full, source, is_enabled_value(appr.get(fn)), file=full))
    out += _store_entries()
    return out


def _store_entries() -> list[Entry]:
    """스토어(MSIX) 앱의 시작 작업: SystemAppData\\<패키지>\\<작업 이름>의 State."""
    import winreg

    out = []
    try:
        root = winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPX)
    except OSError:
        return out
    with root:
        i = 0
        while True:
            try:
                fam = winreg.EnumKey(root, i)
            except OSError:
                break
            i += 1
            try:
                with winreg.OpenKey(root, fam) as fk:
                    j = 0
                    while True:
                        try:
                            task = winreg.EnumKey(fk, j)
                        except OSError:
                            break
                        j += 1
                        try:
                            with winreg.OpenKey(fk, task) as tk:
                                state, _t = winreg.QueryValueEx(tk, "State")
                        except OSError:
                            continue
                        if not isinstance(state, int):
                            continue
                        name = f"{fam}\\{task}"
                        out.append(Entry(name, name, "", "store", state in (2, 4), file=name, policy=state in (3, 4)))
            except OSError:
                continue
    return out


# ---------- 켜기·끄기 ----------
def set_enabled(e: Entry, on: bool) -> str | None:
    """켜거나 끈다(표시만 바꿈). 문제가 있으면 오류 문장."""
    if os.name != "nt":
        return "윈도우에서만 쓸 수 있어요."
    import winreg

    if e.source == "store":
        if e.policy:
            return "회사·학교 정책으로 정해져 있어서 바꿀 수 없어요."
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPX + "\\" + e.name, 0,
                                winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as h:
                winreg.SetValueEx(h, "State", 0, winreg.REG_DWORD, 2 if on else 1)
            e.enabled = on
            return None
        except OSError as ex:
            return f"바꾸지 못했어요 ({ex.strerror or ex})."
    hive_name, sub = e.approved
    try:
        with winreg.CreateKeyEx(_hive(hive_name), APPROVED + "\\" + sub, 0,
                                winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as h:
            winreg.SetValueEx(h, e.name, 0, winreg.REG_BINARY, approved_value(on))
        e.enabled = on
        return None
    except PermissionError:
        return "모든 사용자용이라 관리자 권한이 있어야 바꿀 수 있어요."
    except OSError as ex:
        return f"바꾸지 못했어요 ({ex.strerror or ex})."


def apply(changes: list[tuple[Entry, bool]], off) -> tuple[list[tuple[Entry, str]], list[str]]:
    """여러 개를 켜거나 끄고, 다시 읽어서 정말 바뀌었는지 본다. → ([(못 바꾼 것, 이유)], 방주가 꺼 둔 것의 ident 목록).
    방주 창과 모아가 같이 쓴다 (1.16.0). off = 지금까지 방주가 꺼 둔 것 (settings.startup_off)."""
    failed, mine = [], set(off)
    for e, on in changes:
        why = set_enabled(e, on)
        if why:
            failed.append((e, why))
        elif on:
            mine.discard(e.ident)
        else:
            mine.add(e.ident)
    now = {e.ident: e.enabled for e in list_entries()}
    bad = {e.ident for e, _why in failed}
    failed += [(e, "써 넣었는데 다시 읽어 보니 그대로예요(그 프로그램이 바로 되돌렸을 수 있어요).")
               for e, on in changes if e.ident not in bad and now.get(e.ident, on) != on]
    return failed, sorted(mine)


def about(e: Entry) -> str:
    """하는 일 한 줄 (쉬운 이름이 등록된 이름과 다르면 앞에 붙인다)."""
    from bangju.core import tasks

    if e.source == "store":
        return "Microsoft Store 앱의 '시작할 때 켜기' 작업이에요."
    fdesc, company = tasks.exe_details(e.exe) if e.exe and os.path.exists(e.exe) else ("", "")
    nice, desc, _safety = tasks.classify(os.path.basename(e.exe) if e.exe else e.name, e.exe, fdesc, company)
    return desc if nice.lower() == e.display.lower() else f"{nice} — {desc}"
