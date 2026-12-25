"""레지스트리 읽기·백업·삭제·복구.

- 읽기는 winreg(64비트 보기)로 한다. 경로는 'HKLM\\SOFTWARE\\...' 'HKCU\\Software\\...' 꼴.
- 지우기 전에는 항상 .reg 파일로 백업한다. 되돌리기는 그 .reg를 가져오기(reg import)로 한다.
- 키 백업·삭제·가져오기는 윈도우에 들어 있는 reg.exe를 쓴다 (/reg:64: 32비트 키도 실제 경로로 다룬다).
- 값 하나(시작프로그램 등록 등)는 reg.exe가 따로 내보내지 못해서, .reg 파일을 직접 써서 백업한다.
- 윈도우가 아닌 곳(테스트)에서는 RegistryReader를 바꿔 끼워 쓴다.
"""

from __future__ import annotations

import os
import re
import subprocess
from typing import Protocol

IS_WIN = os.name == "nt"
_NO_WINDOW = 0x08000000 if IS_WIN else 0

HIVES = {
    "HKLM": "HKEY_LOCAL_MACHINE",
    "HKCU": "HKEY_CURRENT_USER",
    "HKCR": "HKEY_CLASSES_ROOT",
    "HKU": "HKEY_USERS",
}

# 이 아래는 절대 지우지 않는다 (잔여물 찾기에서도 후보로 올리지 않는다)
PROTECTED_KEYS = [
    "HKLM\\SOFTWARE",
    "HKLM\\SOFTWARE\\WOW6432Node",
    "HKCU\\Software",
    "HKLM\\SOFTWARE\\Microsoft",
    "HKLM\\SOFTWARE\\WOW6432Node\\Microsoft",
    "HKCU\\Software\\Microsoft",
    "HKLM\\SOFTWARE\\Classes",
    "HKCU\\Software\\Classes",
    "HKLM\\SOFTWARE\\Policies",
    "HKCU\\Software\\Policies",
    "HKLM\\SYSTEM",
    # 1.7.0: 여러 프로그램이 같이 쓰는 자리
    "HKLM\\SOFTWARE\\WOW6432Node\\Classes",
    "HKLM\\SOFTWARE\\WOW6432Node\\Policies",
    "HKLM\\SOFTWARE\\Clients",
    "HKLM\\SOFTWARE\\WOW6432Node\\Clients",
    "HKLM\\SOFTWARE\\RegisteredApplications",
    "HKLM\\SOFTWARE\\WOW6432Node\\RegisteredApplications",
    "HKLM\\SOFTWARE\\ODBC",
    "HKLM\\SOFTWARE\\WOW6432Node\\ODBC",
    "HKCU\\Software\\RegisteredApplications",
    "HKCU\\Software\\ODBC",
]


class RegError(Exception):
    pass


def short(key: str) -> str:
    """'HKEY_LOCAL_MACHINE\\...' → 'HKLM\\...'"""
    head, _, rest = key.partition("\\")
    for k, v in HIVES.items():
        if head.upper() == v:
            head = k
    return f"{head.upper()}\\{rest}" if rest else head.upper()


# 보호 구역 안이지만 '프로그램 하나의 등록'이라 지워도 되는 키 (정확히 이 자리의 것만, 1.7.0).
# 전에는 이것까지 막혀서 [설치 목록에서 이름만 지우기]가 윈도우에서 늘 실패했다.
_SYS = r"(?!(?:Microsoft|Windows|Classes|Policies|WOW6432Node|Clients|ODBC|RegisteredApplications)(?:\\|$))"
_ONE_PROGRAM = [re.compile(p, re.IGNORECASE) for p in (
    r"HK(?:LM|CU)\\SOFTWARE\\(?:WOW6432Node\\)?Microsoft\\Windows\\CurrentVersion\\Uninstall\\[^\\]+",
    r"HK(?:LM|CU)\\SOFTWARE\\(?:WOW6432Node\\)?Microsoft\\Windows\\CurrentVersion\\App Paths\\[^\\]+\.exe",
    r"HKLM\\SOFTWARE\\Classes\\Installer\\(?:Products|Features)\\[0-9A-F]{32}",
    r"HKCU\\Software\\Microsoft\\Installer\\(?:Products|Features)\\[0-9A-F]{32}",
    r"HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Installer\\UserData\\S-[0-9-]+\\Products\\[0-9A-F]{32}",
    r"HKCU\\Software\\Classes\\VirtualStore\\MACHINE\\SOFTWARE\\(?:WOW6432Node\\)?" + _SYS + r"[^\\]+(?:\\[^\\]+)?",
)]


def is_one_program(key: str) -> bool:
    """설치 목록·App Paths·MSI 등록·VirtualStore 안의 '프로그램 하나' 자리인지."""
    k = short(key).rstrip("\\")
    return any(p.fullmatch(k) for p in _ONE_PROGRAM)


def is_protected(key: str) -> bool:
    if is_one_program(key):
        return False
    k = short(key).rstrip("\\").lower()
    return any(k == p.lower() for p in PROTECTED_KEYS) or k.startswith(("hklm\\system\\", "hklm\\software\\microsoft\\",
                                                                         "hkcu\\software\\microsoft\\",
                                                                         "hklm\\software\\wow6432node\\microsoft\\",
                                                                         "hklm\\software\\classes\\",
                                                                         "hklm\\software\\wow6432node\\classes\\",
                                                                         "hkcu\\software\\classes\\"))


# ---------- 읽기 ----------
class RegistryReader(Protocol):
    def subkeys(self, key: str) -> list[str]: ...
    def values(self, key: str) -> dict[str, object]: ...
    def exists(self, key: str) -> bool: ...
    def modified(self, key: str) -> float: ...


class WinRegistry:
    """실제 윈도우 레지스트리 (64비트 보기로 읽는다)."""

    def __init__(self):
        import winreg

        self.w = winreg
        self.roots = {"HKLM": winreg.HKEY_LOCAL_MACHINE, "HKCU": winreg.HKEY_CURRENT_USER,
                      "HKCR": winreg.HKEY_CLASSES_ROOT, "HKU": winreg.HKEY_USERS}

    def _open(self, key: str):
        head, _, rest = short(key).partition("\\")
        return self.w.OpenKey(self.roots[head], rest, 0, self.w.KEY_READ | self.w.KEY_WOW64_64KEY)

    def subkeys(self, key: str) -> list[str]:
        out = []
        try:
            with self._open(key) as h:
                i = 0
                while True:
                    try:
                        out.append(self.w.EnumKey(h, i))
                    except OSError:
                        break
                    i += 1
        except OSError:
            pass
        return out

    def values(self, key: str) -> dict[str, object]:
        out: dict[str, object] = {}
        try:
            with self._open(key) as h:
                i = 0
                while True:
                    try:
                        name, data, _typ = self.w.EnumValue(h, i)
                    except OSError:
                        break
                    out[name] = data
                    i += 1
        except OSError:
            pass
        return out

    def value_types(self, key: str) -> dict[str, tuple[object, int]]:
        out: dict[str, tuple[object, int]] = {}
        try:
            with self._open(key) as h:
                i = 0
                while True:
                    try:
                        name, data, typ = self.w.EnumValue(h, i)
                    except OSError:
                        break
                    out[name] = (data, typ)
                    i += 1
        except OSError:
            pass
        return out

    def exists(self, key: str) -> bool:
        try:
            with self._open(key):
                return True
        except OSError:
            return False

    def modified(self, key: str) -> float:
        try:
            with self._open(key) as h:
                ft = self.w.QueryInfoKey(h)[2]  # 1601-01-01부터 100ns 단위
            return ft / 10_000_000 - 11644473600
        except OSError:
            return 0.0


class FakeRegistry:
    """테스트용: {'HKLM\\SOFTWARE\\...': {'값 이름': 값}}"""

    def __init__(self, data: dict[str, dict[str, object]] | None = None):
        self.data: dict[str, dict[str, object]] = {}
        self._names: dict[str, str] = {}
        for k, v in (data or {}).items():
            self.set_key(k, v)

    def set_key(self, key: str, values: dict[str, object] | None = None):
        parts = short(key).split("\\")
        for i in range(1, len(parts) + 1):
            p = "\\".join(parts[:i]).lower()
            self._names[p] = parts[i - 1]
            self.data.setdefault(p, {})
        self.data[short(key).lower()] = dict(values or {})

    def delete_key(self, key: str):
        k = short(key).lower()
        for name in [n for n in self.data if n == k or n.startswith(k + "\\")]:
            del self.data[name]

    def subkeys(self, key: str) -> list[str]:
        k = short(key).lower()
        depth = k.count("\\") + 1
        return [self._names[n] for n in self.data if n.startswith(k + "\\") and n.count("\\") == depth]

    def values(self, key: str) -> dict[str, object]:
        return dict(self.data.get(short(key).lower(), {}))

    def value_types(self, key: str) -> dict[str, tuple[object, int]]:
        return {n: (v, 4 if isinstance(v, int) else 1) for n, v in self.values(key).items()}

    def exists(self, key: str) -> bool:
        return short(key).lower() in self.data

    def modified(self, key: str) -> float:
        return 0.0


def default_reader() -> RegistryReader:
    if IS_WIN:
        return WinRegistry()
    return FakeRegistry()


# ---------- 백업·삭제·복구 ----------
def _reg_exe(*args: str) -> None:
    if not IS_WIN:
        raise RegError("레지스트리는 윈도우에서만 고칠 수 있어요")
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "reg.exe")
    try:
        r = subprocess.run([exe, *args, "/reg:64"], capture_output=True, creationflags=_NO_WINDOW, timeout=120)
    except (OSError, subprocess.SubprocessError) as e:
        raise RegError(f"reg.exe를 실행하지 못했어요 ({e})") from e
    if r.returncode != 0:
        msg = (r.stderr or r.stdout).decode("mbcs" if IS_WIN else "utf-8", "replace").strip()
        raise RegError(msg or f"reg.exe 오류 ({r.returncode})")


def export_key(key: str, reg_file: str) -> None:
    _reg_exe("export", short(key), reg_file, "/y")


def delete_key(key: str) -> None:
    if is_protected(key):
        raise RegError("보호하는 레지스트리 키라서 지우지 않았어요")
    _reg_exe("delete", short(key), "/f")


def import_file(reg_file: str) -> None:
    _reg_exe("import", reg_file)


def _reg_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def value_reg_text(key: str, name: str, data: object, typ: int) -> str:
    """값 하나를 되살리는 .reg 내용. REG_SZ(1)·REG_EXPAND_SZ(2)·REG_DWORD(4)·그 밖(16진수)."""
    full = HIVES.get(short(key).split("\\")[0], short(key).split("\\")[0]) + "\\" + short(key).partition("\\")[2]
    lhs = "@" if name == "" else f'"{_reg_escape(name)}"'
    if typ == 1:
        rhs = f'"{_reg_escape(str(data))}"'
    elif typ == 4:
        rhs = f"dword:{int(data) & 0xFFFFFFFF:08x}"
    else:
        if isinstance(data, str):
            raw = (data + "\0").encode("utf-16-le")
        elif isinstance(data, list):
            raw = ("\0".join(data) + "\0\0").encode("utf-16-le")
        elif isinstance(data, int):
            raw = data.to_bytes(8, "little")
        else:
            raw = bytes(data or b"")
        rhs = f"hex({typ:x}):" + ",".join(f"{b:02x}" for b in raw)
    return f"Windows Registry Editor Version 5.00\r\n\r\n[{full}]\r\n{lhs}={rhs}\r\n"


def export_value(key: str, name: str, reg_file: str, reader=None) -> None:
    reader = reader or default_reader()
    if not hasattr(reader, "value_types"):
        raise RegError("값을 읽을 수 없어요")
    found = reader.value_types(key).get(name)
    if found is None:
        raise RegError("값이 이미 없어요")
    data, typ = found
    with open(reg_file, "w", encoding="utf-16") as f:  # BOM이 붙은 UTF-16 (reg.exe가 쓰는 형식)
        f.write(value_reg_text(key, name, data, typ))


def delete_value(key: str, name: str) -> None:
    if not IS_WIN:
        raise RegError("레지스트리는 윈도우에서만 고칠 수 있어요")
    import winreg

    head, _, rest = short(key).partition("\\")
    root = {"HKLM": winreg.HKEY_LOCAL_MACHINE, "HKCU": winreg.HKEY_CURRENT_USER}[head]
    try:
        with winreg.OpenKey(root, rest, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as h:
            winreg.DeleteValue(h, name)
    except OSError as e:
        raise RegError(f"값을 지우지 못했어요 ({e.strerror or e})") from e
