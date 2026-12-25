"""레지스트리에 남은 프로그램 흔적 찾기 (1.7.0) — '잘못 깔린 상태가 다시 깔아도 되풀이될 때'.

설치 프로그램은 레지스트리를 보고 '이미 깔려 있다'고 여길 때가 많다. 폴더를 지워도 그 흔적이 남아 있으면
다시 깔 때 예전 자리·예전 상태로 이어진다. 여기서는 이름(과 회사·폴더)으로 그 흔적만 찾아 보여 준다.

- 찾기는 읽기만 한다. 지우기는 journal(MoveItem reg_key)로: .reg 백업 → 지우기 → [기록]에서 되돌리기.
- 보는 곳: 설치 목록(Uninstall) · 프로그램 키(HKCU/HKLM Software, 회사\\프로그램) · App Paths · 시작 프로그램(Run) ·
  MSI 설치 등록(Products·Features·UserData·UpgradeCodes) · VirtualStore(옛 게임이 관리자 권한 없이 적은 것).
- 윈도우가 쓰는 곳(HKLM\\SYSTEM, Microsoft, Classes …)은 regtool 이 막는다. 회사 키 전체는 내밀지 않는다.
- 확실한 정도: high = 가리키는 폴더·파일이 이미 없다 / medium = 이름이 똑같다 / low = 이름 일부만 겹친다.
  아직 깔려 있어 보이는 프로그램(alive)이면 아무것도 미리 고르지 않는다.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Callable, Iterable

from bangju.core import programs, regtool
from bangju.core.scanner import Cancelled

APP_PATHS = [
    "HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths",
    "HKLM\\SOFTWARE\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\App Paths",
    "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\App Paths",
]
VSTORE = "HKCU\\Software\\Classes\\VirtualStore\\MACHINE\\SOFTWARE"
SOFTWARE = [*programs.SOFTWARE_ROOTS, VSTORE, VSTORE + "\\WOW6432Node"]
MSI_ROOTS = [("HKLM\\SOFTWARE\\Classes\\Installer", "HKLM\\SOFTWARE\\Classes\\Installer\\UpgradeCodes"),
             ("HKCU\\Software\\Microsoft\\Installer", "HKCU\\Software\\Microsoft\\Installer\\UpgradeCodes")]
USERDATA = "HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Installer\\UserData"
MSI_UPGRADE = "HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Installer\\UpgradeCodes"
# 이런 말로는 찾지 않는다 (윈도우·드라이버 것까지 걸린다)
TOO_WIDE = {"microsoft", "windows", "classes", "policies", "wow6432node", "intel", "nvidia", "nvidiacorporation", "amd",
            "realtek", "clients", "odbc", "registeredapplications", "software", "program", "game", "setup", "install",
            "launcher", "common", "system", "driver", "드라이버", "프로그램", "게임", "설치"}
_CJK = re.compile(r"[가-힣ぁ-ゖァ-ヺ一-鿿]")
_UNITY = re.compile(r"_h\d{6,10}$")  # 유니티 게임이 설정·세이브(PlayerPrefs)를 적는 값 이름
_PATH = re.compile(r'"?([A-Za-z]:\\[^"<>|?*\r\n]+)')
WHAT = {"uninstall": "설치 목록 (제어판·설정의 앱)", "software": "프로그램 설정·설치 정보", "vstore": "옛 프로그램이 적은 설정 (VirtualStore)",
        "apppath": "실행 파일 경로 (App Paths)", "run": "윈도우 시작 때 켜기", "msi": "MSI 설치 등록"}


@dataclass
class Part:
    key: str
    value: str | None = None  # None 이면 키 전체


@dataclass
class Trace:
    what: str  # WHAT 의 이름
    key: str  # 보여 줄 대표 키
    name: str  # 어떤 프로그램 것인지
    confidence: str  # high | medium | low
    reason: str
    parts: list[Part] = field(default_factory=list)
    save: bool = False  # 게임 설정·세이브가 들어 있어 보임 (유니티)

    @property
    def admin(self) -> bool:
        return any(regtool.short(p.key).upper().startswith("HKLM") for p in self.parts)

    @property
    def display(self) -> str:
        v = next((p.value for p in self.parts if p.key == self.key and p.value is not None), None)
        more = f"  (모두 {len(self.parts)}곳)" if len(self.parts) > 1 else ""
        return self.key + (f" → {v}" if v is not None else "") + more


@dataclass
class Result:
    traces: list[Trace] = field(default_factory=list)
    alive: list[programs.Program] = field(default_factory=list)  # 아직 깔려 있어 보이는 것
    skipped: list[str] = field(default_factory=list)  # 뺀 것과 까닭


def usable(name: str) -> str:
    """찾을 수 있는 이름이면 "" 아니면 까닭."""
    k = programs.name_key(name)
    if not k or (len(k) < 2 if _CJK.search(k) else len(k) < 3) or k.isdigit():
        return "이름이 너무 짧아요. 프로그램 이름을 조금 더 길게 넣어 주세요."
    if k in TOO_WIDE:
        return "그 이름으로 찾으면 윈도우나 다른 프로그램 것까지 걸려서 찾지 않아요. 프로그램 이름을 정확히 넣어 주세요."
    return ""


def packed_guid(guid: str) -> str:
    """{12345678-ABCD-…} → 윈도우 설치 관리자가 키 이름으로 쓰는 32글자."""
    h = re.sub(r"[^0-9A-Fa-f]", "", guid).upper()
    if len(h) != 32:
        return ""
    a, b, c, rest = h[:8], h[8:12], h[12:16], h[16:]
    return a[::-1] + b[::-1] + c[::-1] + "".join(rest[i + 1] + rest[i] for i in range(0, 16, 2))


def _paths(values: dict[str, object]) -> list[str]:
    out = []
    for v in values.values():
        if isinstance(v, str) and (m := _PATH.match(v.strip())):
            out.append(m.group(1).strip().rstrip("\\"))
    return out


def _exists(path: str) -> bool:
    return os.path.exists(programs.winfs.long_path(path))


def find(names: Iterable[str], reg: regtool.RegistryReader, *, publishers: Iterable[str] = (), folders: Iterable[str] = (),
         installed: list[programs.Program] | None = None, cancel: Callable[[], bool] = lambda: False,
         progress: Callable[[str], None] = lambda s: None) -> Result:
    """names: 프로그램 이름들(원래 제목 등 여럿). folders: 깔려 있던 폴더(알면)."""
    res = Result()
    keys = {programs.name_key(n) for n in names if n and not usable(n)}
    pubs = {k for p in publishers if (k := programs.publisher_key(p)) and k not in TOO_WIDE and len(k) >= 2}
    folders = [f.rstrip("\\/") for f in folders if f]
    if not keys and not folders:
        return res

    def check():
        if cancel():
            raise Cancelled()

    def match(text: str) -> str:
        """medium(똑같음) · low(일부만) · 빈 글(아님)."""
        k = programs.name_key(text)
        if not k or k in TOO_WIDE:
            return ""
        if k in keys:
            return "medium"
        if len(k) >= 5 and any(len(x) >= 5 and (x in k or k in x) for x in keys):
            return "low"
        return ""

    def inside(paths: list[str]) -> bool:
        return any(programs.winfs.is_under(p, f) for p in paths for f in folders)

    # ----- 설치 목록
    progress("설치 목록을 보는 중…")
    items = installed if installed is not None else programs.read_programs(reg, every=True)
    mine, others = [], []
    for p in items:
        how = match(p.name)
        d = programs.install_dir_listed(p) or p.location
        if not how and d and any(programs.winfs.is_under(d, f) for f in folders):
            how = "medium"
        (mine if how else others).append((p, how, d))
    other_names = {programs.name_key(p.name) for p, _h, _d in others}
    other_pubs = {programs.publisher_key(p.publisher) for p, _h, _d in others} - {""}
    msi_guids = set()
    for p, how, d in mine:
        exe = programs.exe_from_command(p.uninstall or p.quiet_uninstall)
        tool = bool(exe) and os.path.isabs(exe) and _exists(exe) and "msiexec" not in exe.lower()
        have_dir = bool(d) and _exists(d)
        gone = (bool(d) and not have_dir) or (bool(exe) and os.path.isabs(exe) and "msiexec" not in exe.lower() and not _exists(exe))
        if (have_dir or tool) and how == "medium":
            res.alive.append(p)
        if p.msi_code:
            msi_guids.add(packed_guid(p.msi_code))
        reason = ("깔렸던 폴더나 제거 프로그램이 이미 없는데 설치 목록에 이름만 남았어요" if gone and not have_dir
                  else "설치 목록에 있어요" + (" (폴더가 아직 있어요)" if have_dir else ""))
        res.traces.append(Trace("uninstall", p.key, p.name, "high" if gone and not have_dir and how == "medium" else how, reason,
                                [Part(p.key)]))

    # ----- Software 아래: 이름이 같은 키, 회사\이름, 값이 그 폴더를 가리키는 키
    for root in SOFTWARE:
        check()
        progress(f"{root} 을 보는 중…")
        kind = "vstore" if "VirtualStore" in root else "software"
        for sub in reg.subkeys(root):
            check()
            key = f"{root}\\{sub}"
            if regtool.is_protected(key) or programs.name_key(sub) in TOO_WIDE:
                continue
            how = match(sub)
            if how == "medium" and (programs.name_key(sub) in other_names or programs.publisher_key(sub) in other_pubs):
                res.skipped.append(f"{key} — 다른 프로그램도 쓰는 이름이라 뺐어요")
                how = ""
            if how:
                res.traces.append(_software(reg, key, sub, how, kind, _exists))
                continue
            deep = programs.publisher_key(sub) in pubs or bool(folders)
            for sub2 in reg.subkeys(key):
                key2 = f"{key}\\{sub2}"
                how2 = match(sub2)
                if regtool.is_protected(key2) or programs.name_key(sub2) in other_names:
                    continue
                if how2 == "low" and programs.publisher_key(sub) not in pubs:
                    how2 = ""  # 회사도 모르고 이름도 일부만: 너무 넓다
                if not how2 and deep and folders and inside(_paths(reg.values(key2))):
                    how2 = "medium"
                if how2:
                    res.traces.append(_software(reg, key2, f"{sub}\\{sub2}", how2, kind, _exists))

    # ----- App Paths · 시작 프로그램
    progress("실행 파일 경로·시작 프로그램을 보는 중…")
    for root in APP_PATHS:
        check()
        for sub in reg.subkeys(root):
            key = f"{root}\\{sub}"
            ps = _paths(reg.values(key))
            how = match(os.path.splitext(sub)[0])
            if inside(ps):
                how = "medium"
            if how != "medium" or not regtool.is_one_program(key):
                continue
            dead = bool(ps) and not any(_exists(p) for p in ps)
            res.traces.append(Trace("apppath", key, sub, "high" if dead else "medium",
                                    "가리키는 실행 파일이 이미 없어요" if dead else "이름이 같은 실행 파일 경로예요", [Part(key)]))
    for run in programs.RUN_KEYS:
        for vname, data in reg.values(run).items():
            exe = programs.exe_from_command(str(data) if isinstance(data, str) else "")
            how = "medium" if inside([exe] if exe else []) else match(vname)
            if how != "medium":
                continue
            dead = bool(exe) and os.path.isabs(exe) and not _exists(exe)
            res.traces.append(Trace("run", run, vname, "high" if dead else "medium",
                                    "윈도우를 켤 때 실행하도록 남은 등록이에요" + (" (실행 파일은 없어요)" if dead else ""), [Part(run, vname)]))

    # ----- MSI 설치 등록 (제품마다 한 줄로 묶는다: 일부만 지우면 오히려 꼬인다)
    progress("MSI 설치 등록을 보는 중…")
    check()
    res.traces += _msi(reg, match, msi_guids, check)

    # 겹치는 것 하나로, 확실한 것부터
    seen, out = set(), []
    order = {"high": 0, "medium": 1, "low": 2}
    for t in sorted(res.traces, key=lambda t: (order[t.confidence], t.what, t.key.lower())):
        k = (t.key.lower(), tuple((p.value or "").lower() for p in t.parts))
        if k not in seen:
            seen.add(k)
            out.append(t)
    res.traces = out
    return res


def _software(reg, key: str, name: str, how: str, kind: str, exists) -> Trace:
    vals = [reg.values(key)] + [reg.values(f"{key}\\{s}") for s in reg.subkeys(key)[:20]]
    ps = [p for v in vals for p in _paths(v)]
    dead = bool(ps) and not any(exists(p) for p in ps)
    if any(_UNITY.search(str(n)) for v in vals for n in v):  # 저절로 고르지 않는다
        return Trace(kind, key, name, how, "⚠ 유니티 게임의 설정이에요. 세이브가 여기 들어 있는 게임도 있어요", [Part(key)], save=True)
    if how == "medium" and dead:
        return Trace(kind, key, name, "high", "적혀 있는 폴더·파일이 이미 없어요 (예전 설치 위치)", [Part(key)])
    text = {"medium": "이름이 똑같은 설정이에요", "low": "이름 일부가 겹쳐요. 다른 프로그램 것일 수 있어요"}[how]
    if ps and not dead:
        text += " · 적혀 있는 폴더가 아직 있어요"
    return Trace(kind, key, name, how, text, [Part(key)])


def _msi(reg, match, guids: set[str], check) -> list[Trace]:
    found: dict[str, dict] = {}

    def put(code: str, name: str, how: str, part: Part, package: str = "", where: str = ""):
        d = found.setdefault(code.upper(), {"name": name, "how": how, "parts": [], "package": "", "where": ""})
        d["name"] = d["name"] or name
        d["how"] = "medium" if "medium" in (d["how"], how) else how
        d["parts"].append(part)
        d["package"] = d["package"] or package
        d["where"] = d["where"] or where

    for base, _up in MSI_ROOTS:
        for code in reg.subkeys(base + "\\Products"):
            check()
            key = f"{base}\\Products\\{code}"
            name = str(reg.values(key).get("ProductName") or "")
            how = "medium" if code.upper() in guids else match(name)
            if how and regtool.is_one_program(key):
                put(code, name, how, Part(key))
    for sid in reg.subkeys(USERDATA):
        for code in reg.subkeys(f"{USERDATA}\\{sid}\\Products"):
            check()
            key = f"{USERDATA}\\{sid}\\Products\\{code}"
            v = reg.values(key + "\\InstallProperties")
            name = str(v.get("DisplayName") or "")
            how = "medium" if code.upper() in guids or code.upper() in found else match(name)
            if how and regtool.is_one_program(key):
                put(code, name, how, Part(key), str(v.get("LocalPackage") or ""), str(v.get("InstallLocation") or ""))
    if not found:
        return []
    for base, up in MSI_ROOTS:
        for code, d in found.items():
            if reg.exists(f"{base}\\Features\\{code}"):
                d["parts"].append(Part(f"{base}\\Features\\{code}"))
        for u in reg.subkeys(up):
            for v in reg.values(f"{up}\\{u}"):
                if v.upper() in found:
                    found[v.upper()]["parts"].append(Part(f"{up}\\{u}", v))
    for u in reg.subkeys(MSI_UPGRADE):
        for v in reg.values(f"{MSI_UPGRADE}\\{u}"):
            if v.upper() in found:
                found[v.upper()]["parts"].append(Part(f"{MSI_UPGRADE}\\{u}", v))
    out = []
    for _code, d in found.items():
        # 설치 파일 사본(C:\Windows\Installer\*.msi)이나 깔린 폴더가 없으면 윈도우도 못 지우는 '고장 난 등록'
        no_pkg = bool(d["package"]) and not _exists(d["package"])
        no_dir = bool(d["where"]) and not _exists(d["where"])
        broken = d["how"] == "medium" and (no_dir or no_pkg)
        why = ("윈도우가 깔려 있다고 기억하지만 " + ("깔린 폴더가" if no_dir else "지우는 데 쓸 설치 파일이") + " 없어요. 다시 깔 때 걸리는 가장 흔한 이유예요"
               if broken else "윈도우 설치 관리자가 기억하는 설치 정보예요" if d["how"] == "medium" else "이름 일부가 겹쳐요. 다른 프로그램 것일 수 있어요")
        out.append(Trace("msi", d["parts"][0].key, d["name"], "high" if broken else d["how"], why, d["parts"]))
    return out


def moves(traces: Iterable[Trace]) -> list:
    """journal 에 넘길 것. 값(UpgradeCodes)부터 지우고 키를 지운다."""
    from bangju.core.journal import MoveItem

    out, seen = [], set()
    for t in traces:
        for p in sorted(t.parts, key=lambda p: p.value is None):
            k = (p.key.lower(), p.value)
            if k in seen:
                continue
            seen.add(k)
            out.append(MoveItem(src=p.key, size=0, reason=f"{t.name}: {WHAT[t.what]}", reg_key=p.key, reg_value=p.value))
    return out
