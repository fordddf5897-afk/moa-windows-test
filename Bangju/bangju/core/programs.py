"""프로그램 정리: 설치 목록 읽기, 분류(배지·보호), 잔여물 찾기, 남은 폴더 찾기.

- 설치 목록은 레지스트리 Uninstall 키 세 곳(64비트, 32비트, 현재 사용자)에서 읽는다.
- 공용 런타임·드라이버·백신·자기 자신은 배지를 붙이고, 일부는 아예 고를 수 없게 막는다.
- 잔여물은 제거가 끝난 프로그램의 이름·게시자·설치 폴더로 찾고, 신뢰도 3단계로 나눈다.
    high(확실)   : 설치 폴더가 그대로 남음, 가리키는 파일이 없는 바로가기·시작프로그램 등록, 목록에만 남은 제거 항목
    medium(가능성 높음): AppData·ProgramData·레지스트리의 '게시자\\프로그램명' 또는 프로그램명과 똑같은 폴더·키
    low(애매)    : 이름 일부만 겹치는 폴더, 문서 폴더 안의 폴더
  기본으로 체크하는 건 high뿐이다. 다른 프로그램이 쓰는 이름·폴더는 후보에서 뺀다.
- 남은 폴더는 현재 설치된 어느 프로그램·게임·바로가기·서비스와도 이어지지 않는 폴더다.
  게임 세이브가 이런 곳에 많아서 전부 기본 체크 해제이고, 세이브로 보이면 표시한다.
"""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass, field
from typing import Callable, Iterable

from bangju.core import regtool, winfs
from bangju.core.scanner import Cancelled

UNINSTALL_ROOTS = [
    ("HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall", "64"),
    ("HKLM\\SOFTWARE\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\Uninstall", "32"),
    ("HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall", "user"),
]
SOFTWARE_ROOTS = ["HKCU\\Software", "HKLM\\SOFTWARE", "HKLM\\SOFTWARE\\WOW6432Node"]
RUN_KEYS = [
    "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run",
    "HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Run",
    "HKLM\\SOFTWARE\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\Run",
]
SERVICES_KEY = "HKLM\\SYSTEM\\CurrentControlSet\\Services"

CONF_LABEL = {"high": "확실", "medium": "가능성 높음", "low": "애매"}
_GUID = re.compile(r"^\{?[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\}?$", re.IGNORECASE)


# ---------- 이름 비교 ----------
_ARCH = re.compile(r"\b(x64|x86|x86_64|64[- ]?bit|32[- ]?bit|amd64|arm64|win64|win32)\b|64비트|32비트", re.IGNORECASE)
_VER = re.compile(r"\bv?\d+(?:[._]\d+)+[a-z]?\b|\bversion\b|\bver\.?\b|\bbuild\s*\d+\b", re.IGNORECASE)
_CORP = re.compile(
    r"\b(inc|ltd|llc|l\.l\.c|corp|corporation|co|company|gmbh|ag|limited|software|technologies|technology|"
    r"games|studio|studios|entertainment|interactive|labs|group|holdings)\b\.?|주식회사|\(주\)|株式会社|有限会社",
    re.IGNORECASE)
_NON_WORD = re.compile(r"[^0-9a-z\u00c0-\u024f\uac00-\ud7a3\u3040-\u30ff\u4e00-\u9fff]+")


def name_key(s: str) -> str:
    """'7-Zip 23.01 (x64)' → '7zip' 처럼 비교용으로 줄인 이름."""
    s = (s or "").lower()
    s = re.sub(r"\(.*?\)|\[.*?\]", " ", s)
    s = _ARCH.sub(" ", s)
    s = _VER.sub(" ", s)
    return _NON_WORD.sub("", s)


def publisher_key(s: str) -> str:
    s = _CORP.sub(" ", (s or "").lower())
    return _NON_WORD.sub("", s)


def _keys_ok(k: str) -> bool:
    return len(k) >= 3 and not k.isdigit()


# ---------- 설치 목록 ----------
@dataclass
class Program:
    key: str
    scope: str  # "64" | "32" | "user"
    name: str
    version: str = ""
    publisher: str = ""
    install_date: str = ""  # YYYY-MM-DD
    location: str = ""
    icon: str = ""
    uninstall: str = ""
    quiet_uninstall: str = ""
    size: int = 0
    msi: bool = False
    msi_code: str = ""
    system_component: bool = False
    parent: str = ""
    release_type: str = ""
    no_remove: bool = False
    tags: list[str] = field(default_factory=list)
    protect: str = ""  # "" | "caution" | "block"
    notes: list[str] = field(default_factory=list)
    rtp: str = ""  # 쯔구르 RTP 종류 (XP·VX·VXAce·2000/2003)
    game_paths: list[str] = field(default_factory=list)  # 게임 정리 탭이 찾은 게임 중 이 프로그램 폴더에 있는 것
    msi_dir: str = ""  # 1.1.10: 설치 목록에 폴더가 없는 MSI 프로그램을 윈도우 설치 관리자에 물어 찾은 폴더

    @property
    def is_update(self) -> bool:
        if self.parent or self.release_type.lower() in ("update", "hotfix", "security update", "service pack"):
            return True
        return bool(re.match(r"^(security )?update for |^hotfix for |.*\(kb\d{6,}\)", self.name, re.IGNORECASE))

    @property
    def hidden(self) -> bool:
        """기본 목록에서 숨기는 항목: 윈도우 구성요소·업데이트·제거 방법이 없는 것."""
        return self.system_component or self.is_update or not (self.uninstall or self.quiet_uninstall)

    @property
    def scope_label(self) -> str:
        return {"64": "모든 사용자", "32": "모든 사용자 (32비트)", "user": "현재 사용자"}[self.scope]

    @property
    def install_dir(self) -> str:
        return install_dir_of(self)


def _as_str(v) -> str:
    return v.strip() if isinstance(v, str) else ("" if v is None else str(v))


def _as_int(v) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def _fmt_date(raw: str, fallback_ts: float) -> str:
    raw = re.sub(r"\D", "", raw or "")
    if len(raw) == 8 and raw.startswith(("19", "20")):
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    if fallback_ts > 0:
        return time.strftime("%Y-%m-%d", time.localtime(fallback_ts))
    return ""


def read_programs(reg: regtool.RegistryReader, every: bool = False) -> list[Program]:
    """every: 같은 프로그램이 두 곳(내 것·모든 사용자 것)에 적혀 있어도 둘 다 (흔적 지우기용)."""
    out: list[Program] = []
    seen: set[tuple[str, str, str]] = set()
    for root, scope in UNINSTALL_ROOTS:
        for sub in reg.subkeys(root):
            key = f"{root}\\{sub}"
            v = reg.values(key)
            name = _as_str(v.get("DisplayName"))
            if not name:
                continue
            p = Program(
                key=key, scope=scope, name=name,
                version=_as_str(v.get("DisplayVersion")),
                publisher=_as_str(v.get("Publisher")),
                location=_as_str(v.get("InstallLocation")).strip('"'),
                icon=_as_str(v.get("DisplayIcon")),
                uninstall=_as_str(v.get("UninstallString")),
                quiet_uninstall=_as_str(v.get("QuietUninstallString")),
                size=_as_int(v.get("EstimatedSize")) * 1024,
                msi=_as_int(v.get("WindowsInstaller")) == 1,
                system_component=_as_int(v.get("SystemComponent")) == 1,
                parent=_as_str(v.get("ParentKeyName")),
                release_type=_as_str(v.get("ReleaseType")),
                no_remove=_as_int(v.get("NoRemove")) == 1,
            )
            p.install_date = _fmt_date(_as_str(v.get("InstallDate")), reg.modified(key))
            if _GUID.match(sub):
                p.msi_code = sub if sub.startswith("{") else "{" + sub + "}"
                if "msiexec" in p.uninstall.lower():
                    p.msi = True
            ident = (name.lower(), p.version.lower(), p.uninstall.lower())
            if ident in seen and not every:
                continue
            seen.add(ident)
            out.append(p)
    out.sort(key=lambda p: p.name.lower())
    return out


def still_installed(reg: regtool.RegistryReader, p: Program) -> bool:
    return reg.exists(p.key)


# ---------- 명령줄에서 실행 파일 꺼내기 ----------
def exe_from_command(cmd: str) -> str:
    """'"C:\\A B\\unins000.exe" /x' 또는 'C:\\A B\\uninst.exe /S' → 실행 파일 경로."""
    cmd = (cmd or "").strip()
    if not cmd:
        return ""
    if cmd.startswith('"'):
        end = cmd.find('"', 1)
        return cmd[1:end] if end > 0 else cmd[1:]
    m = re.match(r"^(.+?\.(?:exe|com|bat|cmd))(?:\s|,|$)", cmd, re.IGNORECASE)
    if m:
        return m.group(1)
    return cmd.split(",")[0].split(" ")[0]


def _windir() -> str:
    return os.environ.get("WINDIR", "C:\\Windows")


def too_general(path: str, env: "Env | None" = None) -> bool:
    """드라이브 루트, Program Files 자체, 사용자 폴더처럼 통째로 다루면 안 되는 폴더."""
    if not path:
        return True
    p = winfs.norm(path)
    if os.path.dirname(p.rstrip("\\/")) == p.rstrip("\\/") or len(p.rstrip("\\/")) <= 3:
        return True
    env = env or Env.current()
    general = [env.windir, env.program_data, env.appdata, env.local_appdata, env.local_low, env.documents,
               env.home, os.path.join(env.local_appdata, "Programs"), *env.program_files, *env.desktops]
    return any(g and winfs.norm(g) == p for g in general)


def install_dir_of(p: Program, env: "Env | None" = None) -> str:
    """설치 폴더: 설치 목록에 적힌 것 → 아이콘·제거 프로그램 위치 → (1.1.10) MSI 설치 관리자에 물어 찾은 것."""
    env = env or Env.current()
    d = install_dir_listed(p, env)
    if d:
        return d
    if p.msi_dir and not too_general(p.msi_dir, env):
        return p.msi_dir
    return ""


def msi_guessed(p: Program, env: "Env | None" = None) -> bool:
    """설치 폴더를 MSI 구성요소로 짐작했나 (여러 프로그램이 같이 쓰는 회사 폴더일 수 있다)."""
    return bool(p.msi_dir) and not install_dir_listed(p, env)


def install_dir_listed(p: Program, env: "Env | None" = None) -> str:
    """설치 목록(레지스트리)의 설치 위치·아이콘·제거 프로그램 경로로 알 수 있는 설치 폴더."""
    env = env or Env.current()
    loc = p.location.strip().strip('"').rstrip("\\/")
    if loc and not too_general(loc, env) and os.path.isabs(loc):
        return loc
    for src in (p.icon, p.uninstall, p.quiet_uninstall):
        exe = exe_from_command(src)
        if not exe or not os.path.isabs(exe):
            continue
        low = exe.lower()
        if "msiexec" in low or winfs.is_under(exe, env.windir) or "\\package cache\\" in low \
                or "\\installshield installation information\\" in low or "\\installer\\" in low:
            continue
        d = os.path.dirname(exe)
        if os.path.basename(d).lower() in ("uninstall", "uninst", "_uninst", "uninstaller"):
            d = os.path.dirname(d)
        if not too_general(d, env):
            return d
    return ""


def fill_msi_dirs(programs: Iterable[Program], compute: bool = True,
                  cancel: Callable[[], bool] = lambda: False) -> int:
    """설치 폴더를 못 찾은 MSI 프로그램의 폴더를 윈도우 설치 관리자에 물어 채운다 (1.1.10, 읽기만).

    compute=False면 이미 찾아 둔 것만 채운다(바로 끝남). 돌려주는 값: 새로 채운 수."""
    from bangju.core import msiinfo

    n = 0
    for p in programs:
        if cancel():
            break
        if not (p.msi and p.msi_code) or p.msi_dir or p.hidden:  # 목록에 보이는 것만 (숨은 구성요소는 수백 개)
            continue
        if install_dir_listed(p):
            continue
        d = msiinfo.install_dir(p.msi_code) if compute else (msiinfo.known(p.msi_code) or "")
        if d:
            p.msi_dir = d
            n += 1
    return n


def needs_msi_lookup(programs: Iterable[Program]) -> bool:
    from bangju.core import msiinfo

    return any(p.msi and p.msi_code and not p.hidden and not p.msi_dir and msiinfo.known(p.msi_code) is None
               and not install_dir_listed(p) for p in programs)


def _installer_icon(p: Program, reg) -> str:
    """MSI 프로그램은 아이콘을 설치 목록이 아니라 설치 관리자 쪽(ProductIcon)에 적어 둔다."""
    from bangju.core.regclean import packed_guid

    code = packed_guid(p.msi_code) if p.msi_code else ""
    if not code or reg is None:
        return ""
    for root in ("HKLM\\Software\\Classes\\Installer\\Products", "HKCU\\Software\\Microsoft\\Installer\\Products"):
        v = _as_str(reg.values(f"{root}\\{code}").get("ProductIcon")).strip('"')
        if v:
            return os.path.expandvars(v)
    return ""


def _main_exe(p: Program) -> str:
    """설치 폴더 바로 안의 실행 파일 중 프로그램 이름과 이어지는 것 (하나뿐이면 그것)."""
    d = p.install_dir
    if not d:
        return ""
    try:
        exes = [n for n in os.listdir(d) if n.lower().endswith(".exe")
                and not re.match(r"(?i)^(unins|uninst|setup|install|update|crash|helper|vc_?redist)", n)]
    except OSError:
        return ""
    want = name_key(p.name)
    near = [n for n in exes if (k := name_key(n[:-4])) and (k in want or want in k)]
    pick = min(near, key=len) if near else exes[0] if len(exes) == 1 else ""
    return os.path.join(d, pick) if pick else ""


def icon_path(p: Program, reg=None) -> str:
    """이 프로그램의 아이콘이 든 파일(.exe·.ico) — 1.17.0. 설치 목록에 적힌 것 → MSI → 설치 폴더의 실행 파일. 없으면 ''."""
    def ok(path: str) -> bool:
        return bool(path) and path.lower().endswith((".exe", ".ico")) and os.path.isfile(path)

    listed = os.path.expandvars(p.icon.strip())
    m = re.match(r'^"?(.+?\.(?:exe|ico))"?\s*(?:,.*)?$', listed, re.IGNORECASE)
    for path in (m.group(1) if m else "", _installer_icon(p, reg), _main_exe(p)):
        if ok(path):
            return path
    return ""


# ---------- 분류 ----------
RUNTIME_PATTERNS = [
    (r"visual c\+\+.*(redistributable|runtime)|vc_?redist|vcredist", "VC++ 재배포 패키지"),
    (r"\.net (framework|runtime|desktop runtime|core)|asp\.net core|windows desktop runtime|microsoft \.net", ".NET"),
    (r"directx", "DirectX"),
    (r"xna framework", "XNA"),
    (r"\bopenal\b", "OpenAL"),
    (r"physx", "PhysX"),
    (r"\bjava\b|\bjre\b|openjdk|temurin|zulu", "Java"),
    (r"tools for office runtime|\bvsto\b", "Office 런타임"),
    (r"windows app runtime|windowsappruntime|universal crt", "Windows 런타임"),
    (r"vulkan run ?time", "Vulkan"),
]
BLOCK_PATTERNS = [
    (r"^microsoft edge\b|webview2", "윈도우와 다른 프로그램이 쓰는 웹 화면 구성요소예요."),
    (r"^windows (software development kit|sdk|driver kit)|^microsoft update health tools$|^windows subsystem for",
     "윈도우 구성요소예요."),
    (r"방주 ?정리기|^bangju$", "이 프로그램 자신이에요."),
]
DRIVER_PAT = r"\bdriver\b|드라이버"
CORE_DRIVER_PAT = (r"chipset|management engine|serial io|rapid storage|high definition audio|\bhd audio\b|"
                   r"graphics driver|display driver|audio driver")
HW_VENDORS = r"nvidia|intel|advanced micro devices|\bamd\b|realtek|qualcomm|mediatek|broadcom|synaptics|\belan\b"
SECURITY_PATTERNS = (r"bitdefender|ahnlab|v3 lite|v3 365|알약|alyac|avast|\bavg\b|kaspersky|\beset\b|norton|mcafee|"
                     r"malwarebytes|trend ?micro|sophos|webroot|f-secure|360 total|windows defender|\bnprotect\b|"
                     r"ahnlab safe transaction|touchen|veraport|astx|ipinside|crossex|magicline|keysharp|delfino|"
                     r"anysign|unisign|wizvera")
BANKING_PATTERNS = (r"ahnlab safe transaction|touchen|veraport|astx|ipinside|crossex|magicline|keysharp|delfino|"
                    r"anysign|unisign|wizvera|\bnprotect\b|interezen|kings online|i-?pin")
ACTIVATION_PATTERNS = r"\bdmm\b|fanza|dlsite|getchu|認証|ライセンス|\bdenuvo\b"
RTP_PATTERNS = [
    (r"(vx ?ace|vxace)", "VXAce"),
    (r"\bvx\b|rpgvx", "VX"),
    (r"\bxp\b|rpgxp", "XP"),
    (r"200[03]", "2000/2003"),
]


def rtp_kind(name: str) -> str:
    low = name.lower()
    if "rtp" not in low and "run time package" not in low and "runtime package" not in low:
        return ""
    if not re.search(r"rpg|ツクール|쯔구르|maker", low):
        return ""
    for pat, kind in RTP_PATTERNS:
        if re.search(pat, low):
            return kind
    return "기타"


def classify(programs: list[Program], game_paths: Iterable[str] = ()) -> None:
    """배지·보호 수준·알림을 채운다 (programs를 직접 고친다)."""
    games = list(game_paths)
    for p in programs:
        p.tags, p.notes, p.protect = [], [], ""
        low = f"{p.name} {p.publisher}".lower()
        nlow = p.name.lower()
        for pat, why in BLOCK_PATTERNS:
            if re.search(pat, nlow, re.IGNORECASE):
                p.protect = "block"
                p.tags.append("건드리지 않음")
                p.notes.append(why)
                break
        if not p.protect:
            if re.search(CORE_DRIVER_PAT, nlow) or (re.search(DRIVER_PAT, nlow) and re.search(HW_VENDORS, low)):
                p.protect = "block"
                p.tags.append("건드리지 않음")
                p.notes.append("장치 드라이버예요. 지우면 화면·소리·네트워크가 멈출 수 있어서 여기서는 고를 수 없어요. "
                               "장치 관리자나 제조사 도구로 관리해요.")
            elif re.search(DRIVER_PAT, nlow):
                p.tags.append("드라이버")
                p.protect = "caution"
                p.notes.append("장치 드라이버일 수 있어요. 지우면 그 장치(프린터 등)가 동작하지 않을 수 있어요.")
        p.rtp = rtp_kind(p.name)
        if p.rtp:
            p.tags.append("쯔구르 RTP")
            p.protect = p.protect or "caution"
            p.notes.append("옛날 쯔구르 게임들이 같이 쓰는 공용 런타임이에요. 지우면 이 RTP를 쓰는 게임이 실행되지 않아요.")
        for pat, label in RUNTIME_PATTERNS:
            if not p.rtp and re.search(pat, nlow, re.IGNORECASE):
                p.tags.append("공용 런타임")
                p.protect = p.protect or "caution"
                p.notes.append(f"{label}: 여러 프로그램·게임이 같이 쓰는 구성요소예요. 지우면 다른 프로그램이 실행되지 않을 수 있어요.")
                break
        if re.search(SECURITY_PATTERNS, low, re.IGNORECASE):
            if re.search(BANKING_PATTERNS, low, re.IGNORECASE):
                p.tags.append("보안 모듈")
                p.notes.append("은행·관공서 사이트가 설치한 보안 프로그램이에요. 지워도 그 사이트에 다시 가면 또 설치하라고 나와요.")
            else:
                p.tags.append("백신")
                p.protect = p.protect or "caution"
                p.notes.append("백신은 회사가 주는 전용 제거 도구로 지우는 게 안전해요. 지운 뒤에는 재시작이 필요해요.")
        if re.search(ACTIVATION_PATTERNS, low, re.IGNORECASE):
            p.tags.append("인증 해제")
            p.notes.append("DMM·DLsite 같은 곳의 상용 게임은 지우기 전에 인증을 해제(PC 등록 해제)해야 인증 횟수가 돌아와요.")
        if p.uninstall.lower().startswith("steam://") or p.key.rsplit("\\", 1)[-1].lower().startswith("steam app "):
            p.tags.append("Steam")
            p.notes.append("Steam 게임이에요. 제거하면 Steam이 제거 창을 띄워요.")
        inst = p.install_dir
        p.game_paths = [g for g in games if inst and (winfs.is_under(g, inst) or winfs.is_under(inst, g))] if inst else []
        if p.game_paths and "게임" not in p.tags:
            p.tags.append("게임")
        if p.no_remove and not (p.uninstall or p.quiet_uninstall):
            p.notes.append("제거 프로그램이 등록되어 있지 않아요.")


def rtp_games(games: list, kind: str) -> list:
    """이 RTP 종류를 쓰는 게임 (gamelib.Game 목록에서)."""
    from bangju.core import gamelib

    return [g for g in games if gamelib.rtp_needed(g) == kind] if kind else []


# ---------- 환경 (폴더 위치) ----------
@dataclass
class Env:
    program_files: list[str]
    program_data: str
    appdata: str
    local_appdata: str
    local_low: str
    documents: str
    start_menus: list[str]
    desktops: list[str]
    windir: str
    home: str
    taskbar: str = ""

    @classmethod
    def current(cls) -> "Env":
        global _ENV
        if _ENV is None:
            e = os.environ
            home = os.path.expanduser("~")
            appdata = e.get("APPDATA", os.path.join(home, "AppData", "Roaming"))
            local = e.get("LOCALAPPDATA", os.path.join(home, "AppData", "Local"))
            pdata = e.get("ProgramData", "C:\\ProgramData")
            pf = [e.get("ProgramFiles", "C:\\Program Files"), e.get("ProgramFiles(x86)", "C:\\Program Files (x86)")]
            pf += [e.get("ProgramW6432", "")]
            pf = list(dict.fromkeys(x for x in pf if x))
            public = e.get("PUBLIC", "C:\\Users\\Public")
            _ENV = cls(
                program_files=pf, program_data=pdata, appdata=appdata, local_appdata=local,
                local_low=os.path.join(home, "AppData", "LocalLow"),
                documents=_documents_dir(home),
                start_menus=[os.path.join(appdata, "Microsoft", "Windows", "Start Menu", "Programs"),
                             os.path.join(pdata, "Microsoft", "Windows", "Start Menu", "Programs")],
                desktops=[_desktop_dir(home), os.path.join(public, "Desktop")],
                windir=_windir(), home=home,
                taskbar=os.path.join(appdata, "Microsoft", "Internet Explorer", "Quick Launch", "User Pinned", "TaskBar"),
            )
        return _ENV


_ENV: Env | None = None


def set_env(env: Env | None):
    """테스트용."""
    global _ENV
    _ENV = env


def _known_folder(fid: str, fallback: str) -> str:
    if os.name != "nt":
        return fallback
    try:
        import ctypes
        from ctypes import wintypes
        import uuid

        class GUID(ctypes.Structure):
            _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                        ("Data4", ctypes.c_ubyte * 8)]

        u = uuid.UUID(fid)
        g = GUID(u.fields[0], u.fields[1], u.fields[2], (ctypes.c_ubyte * 8)(*u.bytes[8:]))
        out = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(out)) == 0:
            path = out.value
            ctypes.windll.ole32.CoTaskMemFree(out)
            return path or fallback
    except Exception:
        pass
    return fallback


def _documents_dir(home: str) -> str:
    return _known_folder("FDD39AD0-238F-46AF-ADB4-6C85480369C7", os.path.join(home, "Documents"))


def _desktop_dir(home: str) -> str:
    return _known_folder("B4BFCC3A-DB2C-424C-B029-7FE99A87C641", os.path.join(home, "Desktop"))


# ---------- 바로가기 ----------
def _u32(b: bytes, off: int) -> int:
    return int.from_bytes(b[off:off + 4], "little") if off + 4 <= len(b) else 0


def _cstr(b: bytes, off: int) -> str:
    if off <= 0 or off >= len(b):
        return ""
    end = b.find(b"\0", off)
    raw = b[off:end if end >= 0 else len(b)]
    try:
        return raw.decode("mbcs" if os.name == "nt" else "cp949")
    except (UnicodeDecodeError, LookupError):
        return raw.decode("latin-1")


def _wstr(b: bytes, off: int) -> str:
    if off <= 0 or off >= len(b):
        return ""
    i = off
    while i + 1 < len(b) and b[i:i + 2] != b"\0\0":
        i += 2
    return b[off:i].decode("utf-16-le", "ignore")


def lnk_target(path: str) -> str | None:
    """.lnk 바로가기가 가리키는 파일 경로 (LinkInfo의 로컬 경로). 모르면 None."""
    try:
        with open(path, "rb") as f:
            data = f.read(256 * 1024)
    except OSError:
        return None
    if len(data) < 76 or data[:4] != b"\x4c\x00\x00\x00":
        return None
    flags = _u32(data, 20)
    pos = 76
    if flags & 0x1:  # HasLinkTargetIDList
        pos += 2 + int.from_bytes(data[pos:pos + 2], "little")
    if not flags & 0x2:  # HasLinkInfo
        return None
    li = data[pos:]
    header = _u32(li, 4)
    li_flags = _u32(li, 8)
    if not li_flags & 0x1:
        return None
    if header >= 0x24:
        base, suffix = _wstr(li, _u32(li, 28)), _wstr(li, _u32(li, 32))
    else:
        base, suffix = _cstr(li, _u32(li, 16)), _cstr(li, _u32(li, 24))
    if not base:
        return None
    if suffix and not base.endswith("\\"):
        base += "\\"
    return base + suffix


def list_shortcuts(dirs: list[str], max_depth: int = 4) -> list[tuple[str, str | None]]:
    """[(바로가기 경로, 대상 경로 또는 None)]"""
    out = []
    for base in dirs:
        if not base or not os.path.isdir(base):
            continue
        depth0 = base.rstrip("\\/").count(os.sep)
        for root, sub, files in os.walk(base):
            if root.count(os.sep) - depth0 >= max_depth:
                sub[:] = []
            for f in files:
                if f.lower().endswith(".lnk"):
                    p = os.path.join(root, f)
                    out.append((p, lnk_target(p)))
    return out


# ---------- 폴더 정보 ----------
_SAVE_NAME = re.compile(r"(^|[^a-z])(save|saves|savedata|savegame|セーブ|세이브)([^a-z]|$)|\.(sav|save|rpgsave|rmmzsave|"
                        r"rvdata2|rxdata|lsd|ess|sl2)$|^persistent$|^slot\d+|^file\d+\.(rpgsave|dat)$", re.IGNORECASE)


@dataclass
class DirStats:
    size: int = 0
    files: int = 0
    mtime: float = 0.0
    has_exe: bool = False
    save_files: int = 0
    truncated: bool = False


def dir_stats(path: str, cancel: Callable[[], bool] = lambda: False, limit: int = 200_000) -> DirStats:
    st = DirStats()
    stack = [path]
    while stack:
        if cancel():
            raise Cancelled()
        d = stack.pop()
        try:
            with os.scandir(winfs.long_path(d)) as it:
                entries = list(it)
        except OSError:
            continue
        for e in entries:
            try:
                if winfs.is_link_or_junction(e):
                    continue
                if e.is_dir(follow_symlinks=False):
                    stack.append(os.path.join(d, e.name))
                    if _SAVE_NAME.search(e.name):
                        st.save_files += 1
                    continue
                s = e.stat(follow_symlinks=False)
            except OSError:
                continue
            st.files += 1
            if not winfs.is_cloud_only(s):
                st.size += s.st_size
            st.mtime = max(st.mtime, s.st_mtime)
            low = e.name.lower()
            if low.endswith(".exe"):
                st.has_exe = True
            if _SAVE_NAME.search(low):
                st.save_files += 1
            if st.files >= limit:
                st.truncated = True
                return st
    return st


# ---------- 잔여물 ----------
@dataclass
class Leftover:
    kind: str  # dir | file | shortcut | regkey | regvalue
    path: str  # 파일·폴더 경로 또는 레지스트리 키
    confidence: str  # high | medium | low
    reason: str
    program: str = ""
    value: str = ""  # regvalue일 때 값 이름
    size: int = 0
    save_hint: bool = False

    @property
    def checked_default(self) -> bool:
        return self.confidence == "high" and not self.save_hint

    @property
    def display(self) -> str:
        if self.kind == "regvalue":
            return f"{self.path} → {self.value}"
        return self.path


class _Claims:
    """다른(지우지 않는) 프로그램이 쓰는 이름·폴더. 잔여물·남은 폴더 판단에 쓴다."""

    def __init__(self, programs: Iterable[Program], env: Env, extra_dirs: Iterable[str] = ()):
        self.names: set[str] = set()
        self.publishers: set[str] = set()
        self.dirs: list[str] = []
        for p in programs:
            k = name_key(p.name)
            if _keys_ok(k):
                self.names.add(k)
            pk = publisher_key(p.publisher)
            if _keys_ok(pk):
                self.publishers.add(pk)
            d = install_dir_of(p, env)
            if d:
                self.dirs.append(d)
                bk = name_key(os.path.basename(d))
                if _keys_ok(bk):
                    self.names.add(bk)
        self.dirs += [d for d in extra_dirs if d]

    def owns_dir(self, path: str) -> bool:
        return any(winfs.is_under(d, path) or winfs.is_under(path, d) for d in self.dirs)

    def owns_name(self, key: str, partial: bool = False) -> bool:
        if key in self.names or key in self.publishers:
            return True
        if partial and len(key) >= 4:
            return any((len(n) >= 4 and (n in key or key in n)) for n in self.names | self.publishers)
        return False


def _program_keys(p: Program, env: Env) -> set[str]:
    keys = {name_key(p.name)}
    d = install_dir_listed(p, env)  # 1.1.10: MSI로 짐작한 폴더 이름(회사 폴더일 수 있음)은 넣지 않는다
    if d:
        keys.add(name_key(os.path.basename(d)))
    pk = publisher_key(p.publisher)
    if pk and name_key(p.name).startswith(pk):
        keys.add(name_key(p.name)[len(pk):])  # 'Mozilla Firefox' → 'firefox'
    return {k for k in keys if _keys_ok(k)}


def _children(path: str) -> list[str]:
    try:
        with os.scandir(winfs.long_path(path)) as it:
            return [e.name for e in it if e.is_dir(follow_symlinks=False) and not winfs.is_link_or_junction(e)]
    except OSError:
        return []


def find_leftovers(
    removed: list[Program],
    remaining: list[Program],
    reg: regtool.RegistryReader,
    env: Env | None = None,
    cancel: Callable[[], bool] = lambda: False,
    extra_owned: Iterable[str] = (),
) -> list[Leftover]:
    """제거가 끝난 프로그램들의 남은 파일·폴더·바로가기·레지스트리."""
    env = env or Env.current()
    fill_msi_dirs(removed, compute=False)  # 1.1.10: 지우기 전에 찾아 둔 MSI 설치 폴더 (지운 뒤엔 물어볼 수 없다)
    fill_msi_dirs(remaining, cancel=cancel)
    claims = _Claims(remaining, env, extra_owned)
    out: list[Leftover] = []
    seen: set[str] = set()

    def add(lo: Leftover):
        k = (lo.kind + "|" + (winfs.norm(lo.path) if lo.kind in ("dir", "file", "shortcut") else lo.path.lower())
             + "|" + lo.value.lower())
        if k in seen:
            return
        # 이미 넣은 폴더 안에 있는 것은 따로 넣지 않는다
        if lo.kind in ("dir", "file", "shortcut") and any(
                o.kind == "dir" and winfs.is_under(lo.path, o.path) for o in out):
            return
        seen.add(k)
        out.append(lo)

    shortcuts = list_shortcuts(env.start_menus + env.desktops + [env.taskbar])

    for p in removed:
        if cancel():
            raise Cancelled()
        keys = _program_keys(p, env)
        pkey = publisher_key(p.publisher)
        inst = install_dir_of(p, env)

        # 1) 설치 폴더가 그대로 남았나
        if inst and os.path.isdir(winfs.long_path(inst)) and not too_general(inst, env) \
                and not any(winfs.is_under(d, inst) or winfs.is_under(inst, d) for d in claims.dirs):
            if not msi_guessed(p, env):
                add(Leftover("dir", inst, "high", "제거한 프로그램의 설치 폴더가 그대로 남아 있어요", p.name))
            elif name_key(os.path.basename(inst)) in keys:  # 이름이 똑같을 때만 (회사 공용 폴더를 내밀지 않게)
                # 1.1.10: MSI 구성요소로 짐작한 폴더는 이름이 프로그램과 맞을 때만, 한 단계 낮춰서
                add(Leftover("dir", inst, "medium", "윈도우 설치 정보로 찾은 설치 폴더가 남아 있어요", p.name))

        # 2) 이름이 같은 폴더 (Program Files·AppData·ProgramData·문서)
        areas = [(b, "pf") for b in env.program_files] + [
            (env.program_data, "data"), (env.appdata, "data"), (env.local_appdata, "data"),
            (os.path.join(env.local_appdata, "Programs"), "pf"), (env.local_low, "low"), (env.documents, "docs"),
            (os.path.join(env.documents, "My Games"), "docs")]
        for base, area in areas:
            if not base or not os.path.isdir(base):
                continue
            for child in _children(base):
                ck = name_key(child)
                full = os.path.join(base, child)
                if not _keys_ok(ck) or (inst and winfs.norm(full) == winfs.norm(inst)):
                    continue
                if ck not in keys and pkey and _keys_ok(pkey) and ck == pkey and area != "docs":
                    # 게시자 폴더: 통째로는 건드리지 않고 안의 '게시자\프로그램명'만 본다
                    for sub in _children(full):
                        sk = name_key(sub)
                        sfull = os.path.join(full, sub)
                        if sk in keys and not claims.owns_name(sk) and not claims.owns_dir(sfull):
                            add(Leftover("dir", sfull, "medium", "게시자\\프로그램명 폴더예요", p.name,
                                         save_hint=area == "low"))
                    continue
                if claims.owns_dir(full):
                    continue
                if ck in keys and not claims.owns_name(ck):
                    if area == "docs":
                        add(Leftover("dir", full, "low", "문서 폴더 안의 같은 이름 폴더예요. 직접 만든 파일이나 세이브가 있을 수 있어요",
                                     p.name, save_hint=True))
                    else:
                        add(Leftover("dir", full, "medium", "프로그램 이름과 똑같은 폴더예요", p.name,
                                     save_hint=area == "low"))
                elif area in ("data", "low") and len(ck) >= 5 and any(len(k) >= 5 and (k in ck or ck in k) for k in keys) \
                        and not claims.owns_name(ck, partial=True):
                    add(Leftover("dir", full, "low", "이름 일부가 프로그램 이름과 겹치는 폴더예요", p.name,
                                 save_hint=area == "low"))

        # 3) 바로가기: 설치 폴더 안을 가리키는데 대상이 없어진 것, 시작 메뉴의 같은 이름 폴더
        if inst:
            for lnk, target in shortcuts:
                if target and winfs.is_under(target, inst) and not os.path.exists(target):
                    add(Leftover("shortcut", lnk, "high", "가리키는 파일이 없어진 바로가기예요", p.name))
        for sm in env.start_menus:
            for child in _children(sm):
                full = os.path.join(sm, child)
                if name_key(child) in keys and not claims.owns_name(name_key(child)):
                    links = [(lnk, t) for lnk, t in shortcuts if winfs.is_under(lnk, full)]
                    dead = all(t is not None and not os.path.exists(t) for _l, t in links)
                    add(Leftover("dir", full, "high" if dead else "medium",
                                 "시작 메뉴 폴더예요" + (" (안의 바로가기가 모두 가리키는 파일이 없어요)" if links and dead else ""),
                                 p.name))

        # 4) 레지스트리
        if reg.exists(p.key):
            gone = bool(inst) and not os.path.isdir(winfs.long_path(inst))
            add(Leftover("regkey", p.key, "high" if gone else "medium",
                         "설치 목록(제어판)에만 이름이 남아 있어요" if gone else "설치 목록에 아직 이름이 남아 있어요", p.name))
        for root in SOFTWARE_ROOTS:
            for sub in reg.subkeys(root):
                sk = name_key(sub)
                key = f"{root}\\{sub}"
                if regtool.is_protected(key) or not _keys_ok(sk):
                    continue
                if sk in keys and not claims.owns_name(sk):
                    add(Leftover("regkey", key, "medium", "프로그램 이름과 똑같은 레지스트리 키예요", p.name))
                elif pkey and _keys_ok(pkey) and sk == pkey:
                    for sub2 in reg.subkeys(key):
                        if name_key(sub2) in keys and not claims.owns_name(name_key(sub2)):
                            add(Leftover("regkey", f"{key}\\{sub2}", "medium", "게시자\\프로그램명 레지스트리 키예요", p.name))
        if inst:
            for run in RUN_KEYS:
                for vname, data in reg.values(run).items():
                    exe = exe_from_command(_as_str(data))
                    if exe and winfs.is_under(exe, inst) and not os.path.exists(exe):
                        add(Leftover("regvalue", run, "high", "윈도우 시작 때 실행되도록 남은 등록이에요 (실행 파일은 없어졌어요)",
                                     p.name, value=vname))

    for lo in out:
        if cancel():
            raise Cancelled()
        if lo.kind == "dir":
            st = dir_stats(lo.path, cancel)
            lo.size = st.size
            if st.save_files and not lo.save_hint:
                lo.save_hint = True
                lo.reason += " · 세이브로 보이는 파일이 있어요"
        elif lo.kind in ("file", "shortcut"):
            try:
                lo.size = os.path.getsize(lo.path)
            except OSError:
                pass
    order = {"high": 0, "medium": 1, "low": 2}
    out.sort(key=lambda lo: (lo.program.lower(), order[lo.confidence], lo.kind, lo.path.lower()))
    return out


def leftovers_after(removed: list[Program], reg: regtool.RegistryReader,
                    cancel: Callable[[], bool] = lambda: False) -> list[Leftover]:
    """제거가 끝난 뒤 남은 것 (1.9.0: 제거 창과 계산대 주문이 같이 쓴다). 설치 목록을 다시 읽어 남은 프로그램 것은 뺀다."""
    remaining = read_programs(reg)
    gone = {p.key.lower() for p in removed}
    remaining = [p for p in remaining if p.key.lower() not in gone]
    return find_leftovers(removed, remaining, reg, cancel=cancel)


def size_now(path: str) -> int:
    try:
        if os.path.isdir(path):
            return dir_stats(path).size
        return os.path.getsize(path)
    except (OSError, Cancelled):
        return 0


def clean_items(chosen: Iterable[Leftover]) -> list:
    """고른 찌꺼기 → 보관함으로 옮길 것 (레지스트리는 .reg 로 백업한 뒤 지움). 제거 창과 계산대 주문이 같이 쓴다."""
    from bangju.core.journal import MoveItem

    items = []
    for lo in chosen:
        if lo.kind == "regkey":
            items.append(MoveItem(src=lo.path, size=0, reason=f"{lo.program} 잔여물", reg_key=lo.path))
        elif lo.kind == "regvalue":
            items.append(MoveItem(src=lo.path, size=0, reason=f"{lo.program} 시작 프로그램 등록",
                                  reg_key=lo.path, reg_value=lo.value))
        else:
            items.append(MoveItem(src=lo.path, size=size_now(lo.path), reason=f"{lo.program} 잔여물"))
    return items


# ---------- 실행 파일 → 설치한 프로그램 (1.9.0, 모아의 '컴퓨터에서 지우기') ----------
@dataclass
class Match:
    program: Program
    how: str  # folder(설치 폴더 안의 파일) | name(이름이 같음) | msi(윈도우 설치 정보로 짐작한 폴더)
    sure: bool  # False 면 사람이 맞는지 골라야 한다


def _plain(s: str) -> str:
    return _NON_WORD.sub(" ", (s or "").lower()).strip()


def _alike(name: str, others: Iterable[str]) -> bool:
    """이름이 이어지나 ('Foo' ↔ 'Foo Editor 1.2'). 설치 폴더 하나에 여러 프로그램이 들어 있을 때(런처·묶음) 가리려고."""
    k = name_key(name)
    if not _keys_ok(k):
        return False
    return any(_keys_ok(o) and (o in k or k in o) for o in (name_key(x) for x in others))


def match_programs(items: Iterable[Program], paths: Iterable[str], names: Iterable[str] = (),
                   env: "Env | None" = None, msi: bool = True,
                   cancel: Callable[[], bool] = lambda: False) -> list[Match]:
    """이 실행 파일(paths)·이름(names)이 설치 목록의 어느 프로그램인지. 이름이 일부만 같은 것으로는 정하지 않는다.

    1) 설치 폴더 안의 파일 — 가장 가까운(깊은) 폴더의 것. 이름도 이어지고 하나뿐이면 확실.
    2) 이름이 같은 것 — 글자까지 똑같고 하나뿐이면 확실, 판 번호만 다르면 사람이 고른다.
    3) 설치 폴더가 안 적힌 MSI 프로그램 — 윈도우 설치 관리자에 물어 찾은 폴더. 늘 사람이 고른다."""
    env = env or Env.current()
    usable = [p for p in items if not p.hidden]
    paths = [p for p in paths if p and os.path.isabs(p)]
    names = [n for n in names if n and n.strip()]
    stems = [os.path.splitext(re.split(r"[\\/]", p)[-1])[0] for p in paths]

    def by_folder(dir_of) -> list[Program]:
        best: list[Program] = []
        depth = 0
        for p in usable:
            d = dir_of(p)
            if not d or not any(winfs.is_under(x, d) for x in paths):
                continue
            n = len(winfs.norm(d))
            if n > depth:
                best, depth = [p], n
            elif n == depth:
                best.append(p)
        return best

    found = by_folder(lambda p: install_dir_listed(p, env))
    if found:
        return [Match(p, "folder", len(found) == 1 and _alike(p.name, names + stems)) for p in found]
    keys = {k for k in map(name_key, names) if _keys_ok(k)}
    same = [p for p in usable if name_key(p.name) in keys]
    if same:
        plain = {_plain(n) for n in names}
        return [Match(p, "name", len(same) == 1 and _plain(p.name) in plain) for p in same]
    if msi and paths and needs_msi_lookup(usable):
        fill_msi_dirs(usable, cancel=cancel)
    found = by_folder(lambda p: p.msi_dir if p.msi_dir and not too_general(p.msi_dir, env) else "")
    return [Match(p, "msi", False) for p in found]


# ---------- 남은 폴더 ----------
SKIP_ORPHAN = {n.casefold() for n in [
    "microsoft", "windows", "packages", "temp", "tmp", "crashdumps", "d3dscache", "connecteddevicesplatform", "comms",
    "placeholdertilelogofolder", "publishers", "virtualstore", "programs", "package cache", "ssh", "usoprivate",
    "usoshared", "softwaredistribution", "windowsholographicdevices", "common files", "windowsapps",
    "windows defender", "windows defender advanced threat protection", "windows mail", "windows media player",
    "windows multimedia platform", "windows nt", "windows photo viewer", "windows portable devices",
    "windows security", "windows sidebar", "windowspowershell", "internet explorer", "modifiablewindowsapps",
    "reference assemblies", "msbuild", "dotnet", "microsoft.net", "uninstall information", "microsoft office",
    "microsoft office 15", "microsoft update health tools", "application data", "history", "temporary internet files",
    "iconcache", "microsoft_corporation", "desktop", "documents", "start menu", "templates", "favorites",
    "nvidia", "nvidia corporation", "intel", "intel corporation", "amd", "ati", "ati technologies", "realtek",
    "synaptics", "elan", "dolby", "dts", "waves", "nahimic", "conexant", "qualcomm", "mediatek", "broadcom",
    "renpy", "godot", "unity", "unreal engine", "epicgameslauncher", "steam", "riot games", "battle.net",
    "blizzard entertainment", "origin", "ea desktop", "electronic arts", "ubisoft", "gog.com", "galaxyclient",
    "dmmgameplayer", "dmm game player", "dlsite", "dlsiteplay", "kakaotalk", "kakao", "naver", "google", "mozilla",
    "apple", "apple computer", "adobe", "oracle", "java", "python", "pip", "npm", "npm-cache", "node-gyp", "yarn",
    "jetbrains", "code", "visual studio code", "github desktop", "git", "docker", "wsl", "lxss", "squirreltemp",
    "regid.1991-06.com.microsoft", "sxs", "boot", "drivers", "driverstore", "msmpeng", "ssh", "openssh",
    "fontcache", "bangju", "_정리대기", "$recycle.bin", "system volume information", "recovery", "mozillamaintenance",
    "bitdefender", "bitdefender agent", "ahnlab", "estsoft", "kaspersky lab", "avast software", "avg", "eset",
    "malwarebytes", "norton", "mcafee",
    # 1.1.9 (윈도우 점검): 윈도우 기능·구성요소 폴더
    "hyper-v", "packagemanagement", "iis", "iis express", "windows kits", "windows identity foundation",
    "windows journal", "windowsupdate", "microsoft sdks", "microsoft visual studio", "windows mobile",
]}
SHARED_SAVE_ROOTS = {"renpy", "godot", "unity"}  # 여러 게임의 세이브를 모아 두는 곳: 통째로 건드리지 않는다


@dataclass
class Orphan:
    path: str
    area: str
    size: int = 0
    files: int = 0
    mtime: float = 0.0
    has_exe: bool = False
    save_hint: str = ""
    notes: list[str] = field(default_factory=list)

    @property
    def name(self) -> str:
        return os.path.basename(self.path.rstrip("\\/"))


def _service_dirs(reg: regtool.RegistryReader) -> list[str]:
    out = []
    for sub in reg.subkeys(SERVICES_KEY):
        img = _as_str(reg.values(f"{SERVICES_KEY}\\{sub}").get("ImagePath"))
        exe = exe_from_command(os.path.expandvars(img))
        if exe and os.path.isabs(exe):
            out.append(os.path.dirname(exe))
    return out


def find_orphans(
    programs: list[Program],
    reg: regtool.RegistryReader,
    env: Env | None = None,
    game_paths: Iterable[str] = (),
    running: Iterable[str] = (),
    progress: Callable[[int, int, str], None] | None = None,
    cancel: Callable[[], bool] = lambda: False,
) -> list[Orphan]:
    env = env or Env.current()
    fill_msi_dirs(programs, cancel=cancel)  # 1.1.10: MSI 프로그램 폴더도 주인 있는 폴더로
    live_targets = [os.path.dirname(t) for _l, t in list_shortcuts(env.start_menus + env.desktops + [env.taskbar])
                    if t and os.path.exists(t)]
    owned_dirs = list(game_paths) + live_targets + [os.path.dirname(r) for r in running] + _service_dirs(reg)
    claims = _Claims(programs, env, owned_dirs)
    areas = [(b, os.path.basename(b.rstrip("\\/")) or b) for b in env.program_files] + [
        (env.program_data, "ProgramData"),
        (env.appdata, "AppData\\Roaming"),
        (env.local_appdata, "AppData\\Local"),
        (os.path.join(env.local_appdata, "Programs"), "AppData\\Local\\Programs"),
        (env.local_low, "AppData\\LocalLow"),
    ]
    candidates: list[tuple[str, str]] = []
    for base, label in areas:
        if not base or not os.path.isdir(base):
            continue
        for child in _children(base):
            cf = child.casefold()
            if cf in SKIP_ORPHAN or cf.startswith((".", "{", "regid.", "microsoft", "windows")) or _GUID.match(child):
                continue
            full = os.path.join(base, child)
            ck = name_key(child)
            if not _keys_ok(ck):
                continue
            if claims.owns_dir(full) or claims.owns_name(ck, partial=True):
                continue
            # 게시자 폴더라면 안의 하위 폴더가 다른 프로그램 이름과 맞는지도 본다
            subs = _children(full)
            if any(claims.owns_name(name_key(s)) for s in subs if _keys_ok(name_key(s))):
                continue
            candidates.append((full, label))
    out: list[Orphan] = []
    now = time.time()
    for i, (full, label) in enumerate(candidates, start=1):
        if cancel():
            raise Cancelled()
        if progress:
            progress(i, len(candidates), full)
        st = dir_stats(full, cancel)
        o = Orphan(full, label, st.size, st.files, st.mtime, st.has_exe)
        if label == "AppData\\LocalLow":
            o.save_hint = "Unity 게임은 이곳에 세이브를 저장해요"
        if st.save_files:
            o.save_hint = (o.save_hint + " · " if o.save_hint else "") + "세이브로 보이는 파일이 있어요"
        if st.files == 0:
            o.notes.append("빈 폴더예요")
        if st.has_exe:
            o.notes.append("실행 파일이 있어요. 설치 없이 쓰는 프로그램일 수 있어요")
        if st.mtime and now - st.mtime < 30 * 86400:
            o.notes.append("최근 30일 안에 바뀐 파일이 있어요 (아직 쓰는 중일 수 있어요)")
        if st.truncated:
            o.notes.append("파일이 너무 많아 일부만 셌어요")
        out.append(o)
    out.sort(key=lambda o: -o.size)
    return out
