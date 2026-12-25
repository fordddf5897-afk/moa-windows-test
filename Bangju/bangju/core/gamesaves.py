"""게임 세이브가 어디 있는지 찾기 (1.5.0, 사용자 추가 요청 3).

세이브는 게임마다 게임 폴더 안, 문서, 저장된 게임, AppData(Roaming·Local·LocalLow), Steam 클라우드 폴더 등
여기저기 흩어져 있다. 읽기만 한다(아무것도 옮기거나 지우지 않음).

찾는 순서
1. 게임 폴더 안 (엔진 규칙 + save·saves 같은 흔한 이름) — 확실
2. 엔진 규칙으로 정해지는 바깥 자리 — 확실
   Ren'Py(options.rpy save_directory), Unity(app.info 회사\\제품, LocalLow), Unreal(프로젝트\\Saved\\SaveGames),
   NW.js·Electron(package.json name), Godot(app_userdata\\이름)
3. Steam 클라우드 폴더(userdata\\<사용자>\\<appid>) — 확실
4. 흔한 자리에서 이름이 똑같은 폴더 — 아마
   문서\\My Games, 문서, 저장된 게임, AppData Roaming·Local·LocalLow(회사\\제품 두 단계까지)
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Iterable

from bangju.core import gamelib, winfs

SURE = "확실"
MAYBE = "아마"

# 이름 맞추기에 쓰면 안 되는 흔한 이름 (게임 이름이 이것뿐이면 맞추지 않는다)
_GENERIC = {"game", "games", "data", "save", "saves", "app", "nw", "bin", "win", "windows", "win64", "x64",
            "launcher", "client", "player", "setup", "unity", "godot", "renpy", "temp", "tmp", "cache",
            "config", "settings", "default", "user", "users", "program", "programs", "steam", "epic",
            "microsoft", "google", "mozilla", "nvidia", "amd", "intel", "packages", "local", "roaming",
            "locallow", "documents", "bangju", "moa", "rpg", "rpgmaker", "mv", "mz", "test"}


@dataclass
class SavePlace:
    path: str
    where: str  # 사람이 읽는 자리 이름: '게임 폴더 안', '문서\\My Games', 'AppData\\LocalLow' …
    how: str  # 어떻게 찾았는지
    sure: str  # 확실 | 아마
    size: int = 0
    files: int = 0
    mtime: float = 0.0
    registry: bool = False  # 레지스트리 자리(Unity PlayerPrefs) — 열기 대신 경로만 보여 준다

    def as_dict(self) -> dict:
        return {"path": self.path, "where": self.where, "how": self.how, "sure": self.sure, "size": self.size,
                "files": self.files, "mtime": self.mtime, "registry": self.registry}


def _env(name: str) -> str:
    return os.environ.get(name, "")


def _home() -> str:
    return _env("USERPROFILE") or os.path.expanduser("~")


def documents_dir() -> str:
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:  # CSIDL_PERSONAL
                return buf.value
        except Exception:  # noqa: BLE001
            pass
    return os.path.join(_home(), "Documents")


def bases() -> list[tuple[str, str, int]]:
    """이름 맞추기를 할 흔한 자리 (경로, 보이는 이름, 깊이)."""
    docs = documents_dir()
    appdata = _env("APPDATA") or os.path.join(_home(), "AppData", "Roaming")
    local = _env("LOCALAPPDATA") or os.path.join(_home(), "AppData", "Local")
    locallow = os.path.join(os.path.dirname(local), "LocalLow")
    return [
        (os.path.join(docs, "My Games"), "문서\\My Games", 1),
        (docs, "문서", 1),
        (os.path.join(_home(), "Saved Games"), "저장된 게임", 1),
        (appdata, "AppData\\Roaming", 1),
        (local, "AppData\\Local", 1),
        (locallow, "AppData\\LocalLow", 2),
    ]


def _norm(s: str) -> str:
    s = s.lower()
    return re.sub(r"[\s_\-.·・,'’()\[\]{}【】「」『』!?~]+", "", s)


class Index:
    """흔한 자리의 하위 폴더 이름 목록 — 게임 여러 개를 찾을 때 한 번만 읽는다."""

    def __init__(self, places: list[tuple[str, str, int]] | None = None):
        self.entries: list[tuple[str, str, str]] = []  # (정규화 이름, 전체 경로, 보이는 자리)
        for base, label, depth in (places if places is not None else bases()):
            self._add(base, label, depth)

    def _add(self, base: str, label: str, depth: int) -> None:
        try:
            with os.scandir(winfs.long_path(base)) as it:
                subs = [e.name for e in it if e.is_dir(follow_symlinks=False)]
        except OSError:
            return
        for name in subs:
            full = os.path.join(base, name)
            self.entries.append((_norm(name), full, label))
            if depth >= 2:
                try:
                    with os.scandir(winfs.long_path(full)) as it2:
                        for e in it2:
                            if e.is_dir(follow_symlinks=False):
                                self.entries.append((_norm(e.name), os.path.join(full, e.name),
                                                     label + "\\" + name))
                except OSError:
                    continue

    def match(self, names: Iterable[str]) -> list[tuple[str, str]]:
        want = {_norm(n) for n in names if n}
        want = {n for n in want if len(n) >= 3 and n not in _GENERIC}
        if not want:
            return []
        return [(full, label) for key, full, label in self.entries if key in want]


def _stat_tree(path: str, limit: int = 5000) -> tuple[int, int, float]:
    size = files = 0
    mtime = 0.0
    try:
        for root, dirs, names in os.walk(winfs.long_path(path)):
            for n in names:
                try:
                    st = os.stat(os.path.join(root, n))
                except OSError:
                    continue
                size += st.st_size
                files += 1
                mtime = max(mtime, st.st_mtime)
                if files >= limit:
                    return size, files, mtime
    except OSError:
        pass
    return size, files, mtime


def _package_name(path: str) -> str:
    for p in (os.path.join(path, "package.json"), os.path.join(path, "www", "package.json"),
              os.path.join(path, "resources", "app", "package.json")):
        try:
            with open(winfs.long_path(p), encoding="utf-8-sig") as f:
                d = json.load(f)
            n = d.get("name")
            if isinstance(n, str) and n.strip():
                return n.strip()
        except (OSError, ValueError, AttributeError):
            continue
    return ""


def _unreal_project(path: str) -> str:
    try:
        with os.scandir(winfs.long_path(path)) as it:
            dirs = [e.name for e in it if e.is_dir(follow_symlinks=False)]
    except OSError:
        return ""
    for d in dirs:
        if d.lower() == "engine":
            continue
        if os.path.isdir(os.path.join(path, d, "Content")) or os.path.isdir(os.path.join(path, d, "Binaries")):
            return d
    return ""


def steam_userdata_dirs() -> list[str]:
    roots = []
    if os.name == "nt":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                roots.append(winreg.QueryValueEx(k, "SteamPath")[0].replace("/", "\\"))
        except OSError:
            pass
        roots.append(os.path.join(_env("ProgramFiles(x86)") or r"C:\Program Files (x86)", "Steam"))
    out, seen = [], set()
    for r in roots:
        ud = os.path.join(r, "userdata")
        k = winfs.norm(ud)
        if k not in seen and os.path.isdir(ud):
            seen.add(k)
            out.append(ud)
    return out


def _unity_prefs_key(company: str, product: str) -> str | None:
    if os.name != "nt":
        return None
    try:
        import winreg

        sub = f"Software\\{company}\\{product}"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub):
            return "HKEY_CURRENT_USER\\" + sub
    except OSError:
        return None


def candidate_names(g: gamelib.Game) -> list[str]:
    names = [g.name, g.folder_name]
    if g.exe:
        names.append(os.path.splitext(os.path.basename(g.exe))[0])
    pkg = _package_name(g.path)
    if pkg:
        names.append(pkg)
    return [n for n in names if n]


def save_places(g: gamelib.Game, index: Index | None = None, *, guess: bool = True) -> list[SavePlace]:
    """이 게임의 세이브 위치 (있는 것만). 확실한 것 먼저."""
    out: list[SavePlace] = []
    seen: set[str] = set()

    def add(path: str, where: str, how: str, sure: str, registry: bool = False) -> None:
        if not path:
            return
        k = winfs.norm(path)
        if k in seen:
            return
        # 이미 넣은 자리 안쪽이면 뺀다
        if any(winfs.is_under(path, s.path) for s in out if not s.registry) and not registry:
            return
        if not registry and not os.path.isdir(winfs.long_path(path)):
            return
        seen.add(k)
        size, files, mtime = (0, 0, 0.0) if registry else _stat_tree(path)
        out.append(SavePlace(path, where, how, sure, size, files, mtime, registry))

    # 1. 게임 폴더 안
    for d in gamelib.save_locations(g.path, g.engine):
        if winfs.is_under(d, g.path):
            add(d, "게임 폴더 안", f"{g.engine} 세이브 위치", SURE)
    try:
        top = os.listdir(winfs.long_path(g.path))
    except OSError:
        top = []
    for name in top:
        full = os.path.join(g.path, name)
        if name.lower() in gamelib.SAVE_DIR_NAMES and os.path.isdir(full):
            add(full, "게임 폴더 안", "세이브 폴더 이름", SURE)
    loose = [n for n in top if gamelib._SAVE_FILE.match(n)]
    if loose and not any(s.path == g.path for s in out):
        seen.add(winfs.norm(g.path))
        size = sum(os.path.getsize(os.path.join(g.path, n)) for n in loose if os.path.isfile(os.path.join(g.path, n)))
        mtime = max((os.path.getmtime(os.path.join(g.path, n)) for n in loose), default=0.0)
        out.append(SavePlace(g.path, "게임 폴더 안", f"세이브 파일 {len(loose)}개 (Save*.…)", SURE, size,
                             len(loose), mtime))

    # 2. 엔진 규칙 (바깥)
    appdata = _env("APPDATA") or os.path.join(_home(), "AppData", "Roaming")
    local = _env("LOCALAPPDATA") or os.path.join(_home(), "AppData", "Local")
    locallow = os.path.join(os.path.dirname(local), "LocalLow")
    if g.engine == "Ren'Py":
        sd = gamelib._renpy_option(g.path, "save_directory")
        if sd:
            add(os.path.join(appdata, "RenPy", sd), "AppData\\Roaming\\RenPy", "Ren'Py save_directory", SURE)
    if g.engine == "Unity":
        info = gamelib._unity_info(g.path)
        if info:
            add(os.path.join(locallow, info[0], info[1]), "AppData\\LocalLow", "Unity 회사\\제품 이름", SURE)
            key = _unity_prefs_key(info[0], info[1])
            if key:
                add(key, "레지스트리", "Unity 설정(PlayerPrefs) — 세이브가 여기 있는 게임도 있어요", SURE, registry=True)
    if g.engine == "Unreal":
        proj = _unreal_project(g.path)
        if proj:
            add(os.path.join(local, proj, "Saved", "SaveGames"), "AppData\\Local", "Unreal 프로젝트 이름", SURE)
            add(os.path.join(documents_dir(), "My Games", proj), "문서\\My Games", "Unreal 프로젝트 이름", MAYBE)
    if g.engine in ("NW.js (웹 게임)", "Electron (웹 게임)", "티라노스크립트"):
        pkg = _package_name(g.path)
        if pkg and _norm(pkg) not in _GENERIC:
            add(os.path.join(local, pkg), "AppData\\Local", "package.json 이름 (웹 저장소)", SURE)
            add(os.path.join(appdata, pkg), "AppData\\Roaming", "package.json 이름 (웹 저장소)", SURE)
    if g.engine == "Godot":
        for n in candidate_names(g):
            add(os.path.join(appdata, "Godot", "app_userdata", n), "AppData\\Roaming\\Godot", "Godot 프로젝트 이름", SURE)

    # 3. Steam 클라우드
    if g.steam_appid:
        for ud in steam_userdata_dirs():
            try:
                users = os.listdir(ud)
            except OSError:
                continue
            for u in users:
                add(os.path.join(ud, u, g.steam_appid), "Steam userdata", f"Steam 앱 번호 {g.steam_appid}", SURE)

    # 4. 이름 맞추기
    if guess:
        idx = index or Index()
        for full, label in idx.match(candidate_names(g)):
            if winfs.is_under(full, g.path):
                continue
            add(full, label, "게임 이름과 같은 폴더", MAYBE)
    return out
