"""게임 정리: 게임 폴더 찾기, 제목·세이브 읽기, 압축파일↔풀린 폴더 비교, 같은 게임 두 벌 찾기.

- 게임은 대부분 압축만 풀어 쓰는 포터블이라 제어판에 없다. 그래서 폴더 안의 파일 구성(엔진)으로 알아본다.
- 엔진을 모르는 게임도, 실행 파일(.exe)이 있는 폴더면 '엔진 모름' 게임으로 본다.
- 세이브는 엔진별로 알려진 위치에서 찾는다 (게임 폴더 안, Ren'Py·Unity는 AppData에도).
- 압축파일 목록은 압축을 풀지 않고 읽는다. 일본 게임 zip은 파일 이름이 Shift-JIS인 경우가 많아서
  UTF-8 · Shift-JIS(cp932) · CP949로 각각 읽어 보고, 풀린 폴더와 가장 잘 맞는 쪽을 쓴다.
- 7z·rar은 7-Zip(7z.exe)이 있어야 목록을 읽을 수 있다.
"""

from __future__ import annotations

import configparser
import difflib
import glob
import json
import os
import re
import subprocess
import time
import zipfile
from dataclasses import dataclass, field
from typing import Callable

from bangju.core import games, winfs
from bangju.core.scanner import Cancelled
from bangju.paths import find_tool

ARCHIVE_EXT = (".zip", ".7z", ".rar")
SAVE_DIR_NAMES = {"save", "saves", "savedata", "セーブ", "savefile", "savefiles"}
NOT_GAME_EXE = re.compile(r"(unins|uninst|setup|install|update|vc_?redist|dxsetup|directx|crashhandler|"
                          r"notification_helper|config|設定)", re.IGNORECASE)
_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


@dataclass
class Game:
    path: str
    name: str
    engine: str
    size: int = 0
    files: int = 0
    mtime: float = 0.0
    saves: list[str] = field(default_factory=list)
    last_save: float = 0.0
    installer: str | None = None
    exe: str | None = None
    files_map: dict[str, int] = field(default_factory=dict)  # 상대 경로(소문자) → 크기 (세이브 제외)
    platform: str = ""  # "스팀" 등
    steam_appid: str = ""
    steam_managed: bool = False  # Steam 라이브러리(steamapps\common)에 Steam이 설치한 게임
    notable: list[str] = field(default_factory=list)  # 엔진을 모를 때 보여줄 대표 파일

    @property
    def engine_label(self) -> str:
        return f"{self.engine} · {self.platform}" if self.platform else self.engine

    @property
    def folder_name(self) -> str:
        return os.path.basename(self.path.rstrip("\\/"))


@dataclass
class ScanResult:
    """[게임 관리]의 게임 찾기 결과 (1.5.0: 방주 창과 계산대 games.scan 이 같이 씀)."""

    lib: object  # Library
    matches: list
    pairs: list
    notes: list[str]


@dataclass
class ArchiveInfo:
    path: str
    size: int
    mtime: float


@dataclass
class ArchiveMatch:
    archive: ArchiveInfo
    folder: str | None = None
    coverage: float = 0.0  # 용량 기준으로 풀린 폴더에 똑같이 있는 비율
    count_coverage: float = 0.0
    total_files: int = 0
    matched_files: int = 0
    missing: list[str] = field(default_factory=list)  # 폴더에 없거나 크기가 다른 파일 (일부)
    encoding: str | None = None
    note: str | None = None
    game: bool = True  # 1.5.1: 게임 압축파일인지 (아니면 [게임 관리]에서 숨김, 체크하면 보임)
    engine: str = ""  # 압축 안 목록으로 알아본 엔진 (모르면 "")

    @property
    def status(self) -> str:
        if not self.folder:
            return "none"
        if self.coverage >= 0.99 and self.count_coverage >= 0.99:
            return "full"
        if self.coverage >= 0.9:
            return "almost"
        return "partial"


@dataclass
class GamePair:
    a: Game
    b: Game
    similarity: float
    same: int
    changed: int  # 이름은 같고 크기가 다른 파일
    only_a: int
    only_b: int
    examples: list[str] = field(default_factory=list)


@dataclass
class NotSure:
    """게임 찾기에서 뺀 폴더 — 사용자가 보고 '게임으로 넣기'를 할 수 있다 (1.5.1)."""

    path: str
    exe: str  # 대표 실행 파일 이름
    why: str


@dataclass
class Library:
    games: list[Game] = field(default_factory=list)
    archives: list[ArchiveInfo] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    unsure: list[NotSure] = field(default_factory=list)  # 1.5.1: 실행 파일은 있지만 게임 엔진이나 세이브가 없어서 뺀 폴더


# ---------- 이름·인코딩 ----------
def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp932", "cp949"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def _read_ini_value(path: str, section: str, key: str) -> str | None:
    try:
        with open(winfs.long_path(path), "rb") as f:
            text = _decode(f.read(64 * 1024))
    except OSError:
        return None
    cp = configparser.ConfigParser(strict=False, interpolation=None)
    try:
        cp.read_string(text)
        v = cp.get(section, key, fallback=None)
    except configparser.Error:
        m = re.search(rf"^\s*{key}\s*=\s*(.+)$", text, re.MULTILINE | re.IGNORECASE)
        v = m.group(1) if m else None
    return v.strip() if v and v.strip() else None


def _read_json_title(path: str, *keys: str) -> str | None:
    try:
        with open(winfs.long_path(path), "rb") as f:
            data = json.loads(_decode(f.read(4 * 1024 * 1024)))
    except (OSError, ValueError):
        return None
    for k in keys:
        cur = data
        for part in k.split("."):
            cur = cur.get(part) if isinstance(cur, dict) else None
        if isinstance(cur, str) and cur.strip():
            return cur.strip()
    return None


def _renpy_option(game_dir: str, key: str) -> str | None:
    p = os.path.join(game_dir, "game", "options.rpy")
    try:
        with open(winfs.long_path(p), "rb") as f:
            text = _decode(f.read(256 * 1024))
    except OSError:
        return None
    m = re.search(rf'config\.{key}\s*=\s*_?\(?\s*["\']([^"\']+)["\']', text)
    return m.group(1).strip() if m else None


def _unity_info(game_dir: str) -> tuple[str, str] | None:
    for d in glob.glob(os.path.join(glob.escape(game_dir), "*_Data")):
        try:
            with open(os.path.join(d, "app.info"), "rb") as f:
                lines = _decode(f.read(4096)).splitlines()
            if len(lines) >= 2:
                return lines[0].strip(), lines[1].strip()
        except OSError:
            continue
    return None


def read_title(path: str, engine: str) -> str | None:
    if engine == "쯔구르 XP/VX/VX Ace":
        return _read_ini_value(os.path.join(path, "Game.ini"), "Game", "Title")
    if engine == "쯔구르 2000/2003":
        return _read_ini_value(os.path.join(path, "RPG_RT.ini"), "RPG_RT", "GameTitle")
    if engine == "쯔구르 MV":
        return (_read_json_title(os.path.join(path, "www", "data", "System.json"), "gameTitle")
                or _read_json_title(os.path.join(path, "package.json"), "window.title", "name"))
    if engine == "쯔구르 MZ":
        return (_read_json_title(os.path.join(path, "data", "System.json"), "gameTitle")
                or _read_json_title(os.path.join(path, "package.json"), "window.title", "name"))
    if engine == "Ren'Py":
        return _renpy_option(path, "name")
    if engine == "Unity":
        info = _unity_info(path)
        return info[1] if info else None
    return None


# ---------- 세이브 ----------
def _files_in(d: str, limit: int = 5000) -> list[str]:
    out = []
    if not os.path.isdir(d):
        return out
    for root, _dirs, files in os.walk(d):
        for f in files:
            out.append(os.path.join(root, f))
            if len(out) >= limit:
                return out
    return out


def save_locations(path: str, engine: str) -> list[str]:
    """엔진별로 알려진 세이브 폴더·파일 패턴 (있는 것만)."""
    j = os.path.join
    locs: list[str] = []
    if engine == "쯔구르 MV":
        locs += [j(path, "www", "save"), j(path, "save")]
    elif engine == "쯔구르 MZ":
        locs += [j(path, "save")]
    elif engine == "울프 RPG":
        locs += [j(path, "Save"), j(path, "save")]
    elif engine == "키리키리":
        locs += [j(path, "savedata")]
    elif engine == "Ren'Py":
        locs += [j(path, "game", "saves")]
        sd = _renpy_option(path, "save_directory")
        appdata = os.environ.get("APPDATA")
        if sd and appdata:
            locs.append(j(appdata, "RenPy", sd))
    elif engine == "Unity":
        info = _unity_info(path)
        if info:
            locs.append(j(os.path.expanduser("~"), "AppData", "LocalLow", info[0], info[1]))
    return [p for p in locs if os.path.isdir(p)]


_SAVE_FILE = re.compile(r"^save.*\.(lsd|rxdata|rvdata|rvdata2|dat)$", re.IGNORECASE)


def find_saves(path: str, engine: str) -> list[str]:
    found: list[str] = []
    for d in save_locations(path, engine):
        found += _files_in(d)
    try:
        top = os.listdir(winfs.long_path(path))
    except OSError:
        top = []
    for name in top:
        full = os.path.join(path, name)
        if _SAVE_FILE.match(name) and os.path.isfile(full):
            found.append(full)
        elif name.lower() in SAVE_DIR_NAMES and os.path.isdir(full):
            found += _files_in(full)
    # 중복 제거, 순서 유지
    seen, out = set(), []
    for f in found:
        k = winfs.norm(f)
        if k not in seen:
            seen.add(k)
            out.append(f)
    return out


# ---------- 게임 폴더 찾기 ----------
def _walk_game(g: Game, save_set: set[str], cancel: Callable[[], bool]):
    stack = [g.path]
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
                    continue
                st = e.stat(follow_symlinks=False)
            except OSError:
                continue
            full = os.path.join(d, e.name)
            g.size += st.st_size
            g.files += 1
            if st.st_mtime > g.mtime:
                g.mtime = st.st_mtime
            if winfs.norm(full) in save_set:
                continue
            g.files_map[os.path.relpath(full, g.path).replace("\\", "/").lower()] = st.st_size


def _main_exe(path: str, files_lower: dict[str, str]) -> str | None:
    if "game.exe" in files_lower:
        return os.path.join(path, files_lower["game.exe"])
    exes = [(n, orig) for n, orig in files_lower.items() if n.endswith(".exe") and not NOT_GAME_EXE.search(n)]
    if not exes:
        return None
    best = max(exes, key=lambda x: os.path.getsize(os.path.join(path, x[1])) if os.path.exists(os.path.join(path, x[1])) else 0)
    return os.path.join(path, best[1])


# ---------- Steam ----------
_ACF_CACHE: dict[str, dict[str, tuple[str, str]]] = {}


def _steam_manifests(steamapps: str) -> dict[str, tuple[str, str]]:
    """steamapps 폴더의 appmanifest_*.acf → {installdir(소문자): (appid, 이름)}"""
    key = winfs.norm(steamapps)
    if key in _ACF_CACHE:
        return _ACF_CACHE[key]
    out: dict[str, tuple[str, str]] = {}
    for acf in glob.glob(os.path.join(glob.escape(steamapps), "appmanifest_*.acf")):
        try:
            with open(acf, "rb") as f:
                text = _decode(f.read(256 * 1024))
        except OSError:
            continue
        appid = re.search(r'"appid"\s+"(\d+)"', text)
        inst = re.search(r'"installdir"\s+"([^"]+)"', text)
        name = re.search(r'"name"\s+"([^"]+)"', text)
        if appid and inst:
            out[inst.group(1).lower()] = (appid.group(1), name.group(1) if name else "")
    _ACF_CACHE[key] = out
    return out


def steam_info(path: str) -> tuple[str, str, bool]:
    """(appid, Steam에 적힌 이름, Steam이 관리하는 설치인지)."""
    norm = path.replace("/", "\\")
    low = norm.lower()
    marker = "\\steamapps\\common\\"
    i = low.find(marker)
    if i >= 0:
        steamapps = path[: i + len("\\steamapps")]  # 바꾼 문자열과 길이가 같아서 위치가 맞다
        installdir = norm[i + len(marker):].split("\\")[0]
        found = _steam_manifests(steamapps).get(installdir.lower())
        if found:
            return found[0], found[1], True
    try:
        with open(os.path.join(path, "steam_appid.txt"), "rb") as f:
            m = re.match(rb"\s*(\d+)", f.read(64))
            if m:
                return m.group(1).decode(), "", False
    except OSError:
        pass
    return "", "", False


def clear_caches():
    _ACF_CACHE.clear()


def make_game(path: str, engine: str, files_lower: dict[str, str], cancel=lambda: False) -> Game:
    g = Game(path, "", engine)
    g.platform = games.detect_platform(path, set(files_lower))
    steam_name = ""
    if g.platform == "스팀":
        g.steam_appid, steam_name, g.steam_managed = steam_info(path)
    g.name = read_title(path, engine) or steam_name or g.folder_name
    if engine == "엔진 모름":
        g.notable = games.notable_files(files_lower)
        try:
            with os.scandir(winfs.long_path(path)) as it:
                subdirs = sorted((e.name for e in it if e.is_dir(follow_symlinks=False)), key=str.lower)
            g.notable += [d + "\\" for d in subdirs[:6]]
        except OSError:
            pass
    g.saves = find_saves(path, engine)
    g.last_save = max((os.path.getmtime(s) for s in g.saves if os.path.exists(s)), default=0.0)
    for n, orig in files_lower.items():
        if n.endswith(".exe") and (n.startswith("unins") or n.startswith("uninst")):
            g.installer = os.path.join(path, orig)
            break
    g.exe = _main_exe(path, files_lower)
    _walk_game(g, {winfs.norm(s) for s in g.saves}, cancel)
    return g


UNKNOWN = "엔진 모름"
_DATA_DIRS = {"data", "dat", "gamedata", "game", "pac", "pack", "arc", "archive", "res", "assets"}
_NEEDS_SIGN = {"Electron (웹 게임)"}  # 게임이 아닌 프로그램도 많이 쓰는 틀: 게임 표식이 있어야 게임으로 본다


def _judge(path: str, files_lower: dict[str, str], dirs_lower: set[str], root: str, *, forced: bool = False,
           is_root: bool = False) -> tuple[str, str | None, str, str]:
    """이 폴더가 게임인지. (엔진, bin 폴더 안 실행 파일, 게임에서 뺀 까닭, 대표 실행 파일 이름). 엔진이 ""면 게임 아님.
    forced: 사용자가 '게임이에요'로 정함 / 사용자가 고른 폴더. is_root: 게임 폴더로 넣은 폴더 자체(엔진이 확실할 때만 게임)."""
    engine = games.detect_engine(path, set(files_lower), dirs_lower)
    if engine and (forced or engine not in _NEEDS_SIGN):
        return engine, None, "", ""
    if is_root and not forced:
        return "", None, "", ""
    exes = [n for n in files_lower if n.endswith(".exe") and not NOT_GAME_EXE.search(n)]
    bin_exe = None
    if exes:
        if not forced and not (len(files_lower) > len(exes) or dirs_lower):
            return "", None, "", ""  # 실행 파일만 덩그러니: 내려받은 설치 파일 모음 등
    else:
        # 1.5.0: 실행 파일이 bin·x64 같은 하위 폴더에만 있는 게임
        bin_exe = games.exe_in_bin(path, dirs_lower, NOT_GAME_EXE)
        if not bin_exe:
            return "", None, "", ""
    if forced:
        return engine or UNKNOWN, bin_exe, "", ""
    sizes = {}
    for n, orig in files_lower.items():
        try:
            sizes[n] = os.path.getsize(winfs.long_path(os.path.join(path, orig)))
        except OSError:
            sizes[n] = 0
    main = bin_exe or files_lower[max(exes, key=lambda n: sizes.get(n, 0))]
    for sub in _DATA_DIRS & dirs_lower:  # 데이터를 data 같은 하위 폴더에 모아 둔 게임
        try:
            with os.scandir(winfs.long_path(os.path.join(path, sub))) as it:
                for e in it:
                    if e.is_file(follow_symlinks=False):
                        sizes.setdefault(f"{sub}/{e.name.lower()}", e.stat(follow_symlinks=False).st_size)
        except OSError:
            continue
    signs = games.game_signs(path, sizes, dirs_lower, root, SAVE_DIR_NAMES)
    why = games.not_game_why(path, os.path.basename(main.replace("\\", "/")), signs, root)
    if why:
        return "", None, why, os.path.basename(main.replace("\\", "/"))
    return engine or UNKNOWN, bin_exe, "", ""


def scan_library(
    roots: list[str],
    progress: Callable[[int, int, str], None] | None = None,  # (훑은 폴더, 찾은 게임, 현재 폴더)
    cancel: Callable[[], bool] = lambda: False,
    skip_names: set[str] | None = None,
    marks: dict[str, list[str]] | None = None,  # 1.5.1: 손으로 정한 것 {"yes": [...], "no": [...]} (gamemarks.load)
) -> Library:
    lib = Library()
    yes = {winfs.norm(p) for p in (marks or {}).get("yes", [])}
    no = {winfs.norm(p) for p in (marks or {}).get("no", [])}
    clear_caches()
    skip = {n.casefold() for n in (skip_names or set())} | {"_정리대기", "$recycle.bin", "system volume information"}
    root_set = {winfs.norm(r) for r in roots}
    # 손으로 넣은 폴더는 게임 폴더 밖에 있어도 본다
    stack = [r for r in reversed([*roots, *(marks or {}).get("yes", [])]) if os.path.isdir(r)]
    seen: set[str] = set()
    unsure_set: set[str] = set()
    dirs_done = 0
    last = 0.0
    while stack:
        if cancel():
            raise Cancelled()
        d = stack.pop()
        key = winfs.norm(d)
        if key in seen:
            continue
        seen.add(key)
        try:
            with os.scandir(winfs.long_path(d)) as it:
                entries = list(it)
        except OSError as e:
            lib.errors.append(f"폴더를 열 수 없음: {d} ({e.strerror or e})")
            continue
        dirs_done += 1
        files_lower: dict[str, str] = {}
        dirs_lower: set[str] = set()
        subdirs: list[str] = []
        archives: list[ArchiveInfo] = []
        for e in entries:
            try:
                if winfs.is_link_or_junction(e):
                    continue
                if e.is_dir(follow_symlinks=False):
                    dirs_lower.add(e.name.lower())
                    if e.name.casefold() not in skip and not e.name.startswith(".bangju-풀기-"):
                        subdirs.append(os.path.join(d, e.name))
                else:
                    files_lower[e.name.lower()] = e.name
                    if e.name.lower().endswith(ARCHIVE_EXT):
                        st = e.stat(follow_symlinks=False)
                        archives.append(ArchiveInfo(os.path.join(d, e.name), st.st_size, st.st_mtime))
            except OSError:
                continue
        engine, bin_exe = "", None
        if key not in no:
            root = next((r for r in roots if winfs.is_under(d, r)), "")
            engine, bin_exe, why, exe = _judge(d, files_lower, dirs_lower, root, forced=key in yes,
                                               is_root=key in root_set)
            if why:
                up = os.path.dirname(key)  # 이미 뺀 폴더 안쪽(bin 등)은 또 적지 않는다
                while up not in unsure_set and len(os.path.dirname(up)) < len(up):
                    up = os.path.dirname(up)
                if up not in unsure_set:
                    unsure_set.add(key)
                    lib.unsure.append(NotSure(d, exe, why))
        if engine:
            g = make_game(d, engine, files_lower, cancel)
            if bin_exe and not g.exe:
                g.exe = os.path.join(d, bin_exe)
            lib.games.append(g)
        else:
            lib.archives += archives
            stack.extend(sorted(subdirs, key=str.lower, reverse=True))
        now = time.time()
        if progress and now - last > 0.2:
            last = now
            progress(dirs_done, len(lib.games), d)
    if progress:
        progress(dirs_done, len(lib.games), "")
    lib.games.sort(key=lambda g: g.name.lower())
    lib.unsure.sort(key=lambda u: u.path.lower())
    return lib


def why_not_game(path: str, root: str = "") -> tuple[str, str]:
    """1.7.0: 전에 게임으로 적어 둔 폴더를 지금 규칙으로 다시 본다. (게임이 아닌 까닭 또는 "", 대표 실행 파일)"""
    files_lower: dict[str, str] = {}
    dirs_lower: set[str] = set()
    try:
        with os.scandir(winfs.long_path(path)) as it:
            for e in it:
                if e.is_dir(follow_symlinks=False):
                    dirs_lower.add(e.name.lower())
                else:
                    files_lower[e.name.lower()] = e.name
    except OSError:
        return "", ""  # 못 읽으면 판단하지 않는다
    _engine, _bin, why, exe = _judge(path, files_lower, dirs_lower, root)
    return why, exe


def game_at(path: str, cancel: Callable[[], bool] = lambda: False) -> Game | None:
    """폴더 하나를 게임으로 읽는다 (1.5.0: 압축 보관할 때 — 게임 찾기와 같은 판단). 게임이 아니면 None."""
    try:
        with os.scandir(winfs.long_path(path)) as it:
            entries = list(it)
    except OSError:
        return None
    clear_caches()
    files_lower: dict[str, str] = {}
    dirs_lower: set[str] = set()
    for e in entries:
        try:
            if winfs.is_link_or_junction(e):
                continue
            if e.is_dir(follow_symlinks=False):
                dirs_lower.add(e.name.lower())
            else:
                files_lower[e.name.lower()] = e.name
        except OSError:
            continue
    # 사람이 고른 폴더라 게임 표식까지는 따지지 않는다 (실행 파일은 있어야 함)
    engine, bin_exe, _why, _exe = _judge(path, files_lower, dirs_lower, "", forced=True)
    if not engine:
        return None
    g = make_game(path, engine, files_lower, cancel)
    if bin_exe and not g.exe:
        g.exe = os.path.join(path, bin_exe)
    return g


# ---------- 압축파일 목록 ----------
def seven_zip() -> str | None:
    found = find_tool("7z")
    if found:
        return found
    if os.name == "nt":
        for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                     os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")):
            p = os.path.join(base, "7-Zip", "7z.exe")
            if os.path.exists(p):
                return p
    return None


def parse_7z_slt(text: str) -> list[tuple[str, int]]:
    """'7z l -slt' 출력에서 (경로, 크기) 목록. 폴더는 뺀다."""
    out: list[tuple[str, int]] = []
    body = text.split("\n----------\n", 1)
    if len(body) < 2:
        return out
    for block in re.split(r"\n\s*\n", body[1]):
        info = {}
        for line in block.splitlines():
            if " = " in line:
                k, v = line.split(" = ", 1)
                info[k.strip()] = v.strip()
            elif line.endswith(" ="):
                info[line[:-2].strip()] = ""
        if "Path" not in info:
            continue
        if info.get("Folder") == "+" or info.get("Attributes", "").startswith("D"):
            continue
        try:
            size = int(info.get("Size") or 0)
        except ValueError:
            size = 0
        out.append((info["Path"], size))
    return out


def list_archive(path: str) -> tuple[dict[str, list[tuple[str, int]]], str | None]:
    """{인코딩: [(경로, 크기)]}와 알림 문구. 이름 인코딩을 모르는 zip은 후보를 여러 개 돌려준다."""
    low = path.lower()
    if low.endswith(".zip"):
        variants: dict[str, list[tuple[str, int]]] = {}
        try:
            with zipfile.ZipFile(winfs.long_path(path)) as z:
                infos = [i for i in z.infolist() if not i.is_dir()]
                if all(i.flag_bits & 0x800 for i in infos):
                    return {"utf-8": [(i.filename, i.file_size) for i in infos]}, None
            for enc in ("utf-8", "cp932", "cp949"):
                try:
                    with zipfile.ZipFile(winfs.long_path(path), metadata_encoding=enc) as z:
                        variants[enc] = [(i.filename, i.file_size) for i in z.infolist() if not i.is_dir()]
                except (UnicodeDecodeError, ValueError, TypeError):
                    continue
        except (OSError, zipfile.BadZipFile) as e:
            return {}, f"압축파일을 열 수 없어요 ({e})"
        if not variants:  # 예전 파이썬: cp437로 읽힌 이름을 다시 풀어 본다
            with zipfile.ZipFile(winfs.long_path(path)) as z:
                for enc in ("cp932", "cp949"):
                    try:
                        variants[enc] = [(i.filename.encode("cp437").decode(enc), i.file_size)
                                         for i in z.infolist() if not i.is_dir()]
                    except (UnicodeEncodeError, UnicodeDecodeError):
                        continue
        return variants, None
    seven = seven_zip()
    if not seven:
        return {}, "7-Zip이 없어서 7z·rar 압축파일은 비교하지 못했어요"
    try:
        cp = subprocess.run([seven, "l", "-slt", "-sccUTF-8", path], capture_output=True, timeout=120,
                            creationflags=_NO_WINDOW, check=False)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {}, f"압축파일 목록을 읽지 못했어요 ({e})"
    text = cp.stdout.decode("utf-8", "replace").replace("\r\n", "\n")
    entries = parse_7z_slt(text)
    if cp.returncode != 0 and not entries:
        return {}, "압축파일 목록을 읽지 못했어요 (암호가 걸렸거나 손상됐을 수 있어요)"
    return {"utf-8": entries}, None


# ---------- 압축파일 ↔ 풀린 폴더 ----------
_CODE = re.compile(r"\b((?:RJ|VJ|BJ|RE)\d{6,8})\b", re.IGNORECASE)


def _norm_name(s: str) -> str:
    s = os.path.splitext(s)[0] if s.lower().endswith(ARCHIVE_EXT) else s
    s = s.lower()
    s = re.sub(r"[\s_\-.·・,()\[\]{}【】「」『』]+", "", s)
    return s


def name_similarity(a: str, b: str) -> float:
    ca, cb = _CODE.search(a), _CODE.search(b)
    if ca and cb and ca.group(1).upper() == cb.group(1).upper():
        return 1.0
    na, nb = _norm_name(a), _norm_name(b)
    if not na or not nb:
        return 0.0
    r = difflib.SequenceMatcher(None, na, nb).ratio()
    if min(len(na), len(nb)) >= 3 and (na in nb or nb in na):
        r = max(r, 0.8)
    return r


def _strip_top(entries: list[tuple[str, int]]) -> tuple[list[tuple[str, int]], str | None]:
    norm = [(p.replace("\\", "/").lstrip("./"), s) for p, s in entries]
    tops = {p.split("/", 1)[0] for p, _ in norm if "/" in p}
    if len(tops) == 1 and all("/" in p for p, _ in norm):
        top = tops.pop()
        return [(p.split("/", 1)[1], s) for p, s in norm], top
    return norm, None


def folder_map(path: str, limit: int = 300_000) -> dict[str, int]:
    out: dict[str, int] = {}
    for root, dirs, files in os.walk(winfs.long_path(path)):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root, d))]
        for f in files:
            full = os.path.join(root, f)
            try:
                out[os.path.relpath(full, winfs.long_path(path)).replace("\\", "/").lower()] = os.path.getsize(full)
            except OSError:
                continue
            if len(out) >= limit:
                return out
    return out


def _coverage(entries: list[tuple[str, int]], fmap: dict[str, int]) -> tuple[float, float, int, list[str]]:
    total = sum(s for _p, s in entries) or 1
    matched_bytes = matched = 0
    missing = []
    for p, s in entries:
        if fmap.get(p.lower()) == s:
            matched += 1
            matched_bytes += s
        elif len(missing) < 20:
            missing.append(p)
    n = len(entries) or 1
    return matched_bytes / total, matched / n, matched, missing


_NESTED = (".zip", ".7z", ".rar", ".iso", ".mds", ".mdf", ".cue", ".exe", ".001")
_MEDIA = (".wav", ".mp3", ".flac", ".ogg", ".m4a", ".mp4", ".mkv", ".avi", ".wmv", ".jpg", ".jpeg", ".png", ".gif",
          ".webp", ".bmp", ".psd", ".pdf", ".txt", ".vmd", ".pmx", ".pmd", ".url", ".html", ".srt", ".ass", ".lrc")


def archive_is_game(path: str, variants: dict[str, list[tuple[str, int]]]) -> tuple[bool, str]:
    """압축을 풀지 않고 안의 목록만 보고 게임인지 (게임, 엔진). 1.5.1
    1. 안의 폴더(4단계까지)가 게임 엔진 모양이면 게임  2. 엔진은 몰라도 실행 파일 + 게임 표식이면 게임
    3. 이름에 작품 번호가 있고, 안을 못 읽거나 또 압축·디스크 이미지가 들어 있으면 게임으로 봄(그림·소리뿐이면 아님)."""
    name = os.path.basename(path)
    stem = os.path.splitext(name)[0]
    code = bool(games.PRODUCT_CODE.search(name))
    entries = next(iter(variants.values()), [])
    if not entries:
        return code, ""  # 목록을 못 읽음 (암호·손상·7-Zip 없음)
    tree: dict[str, tuple[dict[str, int], set[str]]] = {"": ({}, set())}
    for p, size in entries:
        parts = [x for x in p.replace("\\", "/").lower().split("/") if x not in ("", ".")]
        if not parts:
            continue
        for i in range(min(len(parts), 6)):
            d = "/".join(parts[:i])
            files, dirs = tree.setdefault(d, ({}, set()))
            if i == len(parts) - 1:
                files[parts[i]] = size
            else:
                dirs.add(parts[i])

    def sub(dirpath: str, name_lower: str, limit: int = 400) -> set[str]:
        node = tree.get(f"{dirpath}/{name_lower}" if dirpath else name_lower)
        return (set(node[0]) | node[1]) if node else set()

    for d in sorted((d for d in tree if d.count("/") < 4), key=lambda d: (d.count("/") if d else -1, d)):
        files, dirs = tree[d]
        exes = [f for f in files if f.endswith(".exe") and not NOT_GAME_EXE.search(f)]
        engine = games.detect_engine(d, set(files), dirs, sub)
        if engine and engine not in _NEEDS_SIGN:
            return True, engine
        if not exes:
            continue
        main = max(exes, key=lambda f: files[f])
        virtual = "\\".join([stem, *d.split("/")]) if d else stem
        sizes = dict(files)
        for x in _DATA_DIRS & dirs:
            sizes.update({f"{x}/{f}": s for f, s in tree.get(f"{d}/{x}" if d else x, ({}, set()))[0].items()})
        if games.not_game_why(virtual, main, games.game_signs(virtual, sizes, dirs, "", SAVE_DIR_NAMES)) is None:
            return True, engine or ""
    if code:
        only_media = all(f.endswith(_MEDIA) for files, _d in tree.values() for f in files)
        nested = any(f.endswith(_NESTED) for files, _d in tree.values() for f in files)
        return nested and not only_media, ""
    return False, ""


def best_in_folder(variants: dict[str, list[tuple[str, int]]], fm: dict[str, int], folder: str, best=None):
    """압축 안의 목록이 이 폴더에 얼마나 풀려 있는지: (용량 비율, 개수 비율, 같은 파일 수, 없는 파일들, 폴더, 인코딩, 전체 수).
    best(앞에서 본 것)보다 나을 때만 바꾼다."""
    for enc, entries in variants.items():
        stripped, top = _strip_top(entries)
        tries = [[(p.replace("\\", "/"), s) for p, s in entries], stripped]
        if top:  # 폴더 안에 압축 속 최상위 폴더째로 풀린 경우
            tries.append([(f"{top}/{p}", s) for p, s in stripped])
        for ents in tries:
            cov, ccov, matched, missing = _coverage(ents, fm)
            if best is None or cov > best[0]:
                best = (cov, ccov, matched, missing, folder, enc, len(ents))
    return best


def match_archives(
    lib: Library,
    progress: Callable[[int, int], None] | None = None,
    cancel: Callable[[], bool] = lambda: False,
) -> tuple[list[ArchiveMatch], list[str]]:
    notes: set[str] = set()
    out: list[ArchiveMatch] = []
    game_by_path = {winfs.norm(g.path): g for g in lib.games}
    maps: dict[str, dict[str, int]] = {}

    def fmap(folder: str) -> dict[str, int]:
        k = winfs.norm(folder)
        if k not in maps:
            g = game_by_path.get(k)
            maps[k] = g.files_map if g else folder_map(folder)
        return maps[k]

    for i, arc in enumerate(lib.archives, start=1):
        if cancel():
            raise Cancelled()
        m = ArchiveMatch(arc)
        variants, note = list_archive(arc.path)
        m.game, m.engine = archive_is_game(arc.path, variants)
        if note:
            notes.add(note)
            m.note = note
        if variants:
            parent = os.path.dirname(arc.path)
            try:
                siblings = [os.path.join(parent, n) for n in os.listdir(winfs.long_path(parent))
                            if os.path.isdir(os.path.join(parent, n))]
            except OSError:
                siblings = []
            candidates = {winfs.norm(p): p for p in siblings}
            for g in lib.games:
                candidates.setdefault(winfs.norm(g.path), g.path)
            stem = os.path.basename(arc.path)
            tops = {top for v in variants.values() for top in [_strip_top(v)[1]] if top}
            scored = []
            for folder in candidates.values():
                name = os.path.basename(folder.rstrip("\\/"))
                score = max([name_similarity(stem, name)] + [name_similarity(t, name) for t in tops])
                if score >= 0.45:
                    scored.append((score, folder))
            scored.sort(reverse=True)
            best = None
            for _score, folder in scored[:6]:
                best = best_in_folder(variants, fmap(folder), folder, best)
            if best and best[0] >= 0.5:
                m.coverage, m.count_coverage, m.matched_files, m.missing, m.folder, m.encoding, m.total_files = best
                if winfs.norm(m.folder) in game_by_path:
                    m.game = True  # 게임 폴더와 내용이 같은 압축파일
        out.append(m)
        if progress:
            progress(i, len(lib.archives))
    return out, sorted(notes)


# ---------- 같은 게임 두 벌 ----------
def compare_games(a: Game, b: Game) -> GamePair:
    same = changed = 0
    examples = []
    for p, s in a.files_map.items():
        t = b.files_map.get(p)
        if t is None:
            continue
        if t == s:
            same += 1
        else:
            changed += 1
            if len(examples) < 10:
                examples.append(p)
    only_a = len(a.files_map) - same - changed
    only_b = len(b.files_map) - same - changed
    total = same + changed + only_a + only_b or 1
    for p in a.files_map:
        if len(examples) >= 10:
            break
        if p not in b.files_map:
            examples.append(p)
    return GamePair(a, b, same / total, same, changed, only_a, only_b, examples)


def find_duplicate_games(lib: Library, threshold: float = 0.7) -> list[GamePair]:
    pairs = []
    gs = sorted(lib.games, key=lambda g: g.size)
    for i, a in enumerate(gs):
        for b in gs[i + 1:]:
            if b.size and a.size / b.size < 0.6:
                break  # 크기가 많이 다르면 같은 게임이 아니다 (정렬돼 있으니 뒤는 더 크다)
            if a.engine != b.engine:
                continue
            p = compare_games(a, b)
            if p.similarity >= threshold:
                pairs.append(p)
    pairs.sort(key=lambda p: p.similarity, reverse=True)
    return pairs


# ---------- 세이브 백업·바로가기 ----------
_BAD = re.compile(r'[\\/:*?"<>|]+')


def backup_saves(g: Game, dest_dir: str) -> tuple[str | None, int]:
    """세이브를 zip 하나로 묶는다. (zip 경로, 파일 수). 세이브가 없으면 (None, 0)."""
    saves = [s for s in find_saves(g.path, g.engine) if os.path.isfile(s)]
    if not saves:
        return None, 0
    os.makedirs(dest_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M")
    name = _BAD.sub("_", f"{g.name} ({g.engine}) {stamp}.zip")
    out = winfs.unique_path(os.path.join(dest_dir, name))
    home = os.path.expanduser("~")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for s in saves:
            if winfs.is_under(s, g.path):
                arc = os.path.relpath(s, g.path)
            elif winfs.is_under(s, home):
                arc = os.path.join("_게임 폴더 밖", os.path.relpath(s, home))
            else:
                arc = os.path.join("_게임 폴더 밖", _BAD.sub("_", s))
            z.write(winfs.long_path(s), arc)
        z.writestr("_세이브 백업 안내.txt",
                   f"게임: {g.name}\n엔진: {g.engine}\n게임 폴더: {g.path}\n세이브 {len(saves)}개\n"
                   "다시 쓰려면 같은 위치에 압축을 풀어 넣으세요. '_게임 폴더 밖'은 사용자 폴더 기준 위치예요.\n")
    return out, len(saves)


def read_shortcuts(search_dirs: list[str], max_depth: int = 3) -> list[tuple[str, str]]:
    """바탕화면·시작 메뉴의 바로가기(.lnk/.url)와 그 안의 글자 [(경로, 소문자 글자)] — 게임 여러 개를 볼 때 한 번만 읽으려고."""
    found = []
    for base in search_dirs:
        if not base or not os.path.isdir(base):
            continue
        base_depth = base.rstrip("\\/").count(os.sep)
        for root, dirs, files in os.walk(base):
            if root.count(os.sep) - base_depth >= max_depth:
                dirs[:] = []
            for f in files:
                if not f.lower().endswith((".lnk", ".url")):
                    continue
                p = os.path.join(root, f)
                try:
                    with open(p, "rb") as fh:
                        data = fh.read(64 * 1024)
                except OSError:
                    continue
                texts = [data.decode("utf-16-le", "ignore"), data.decode("utf-8", "ignore"),
                         data.decode("cp949", "ignore")]
                found.append((p, "\n".join(t.lower() for t in texts)))
    return found


def find_shortcuts(target: str, search_dirs: list[str], max_depth: int = 3, read: list[tuple[str, str]] | None = None) -> list[str]:
    """바탕화면·시작 메뉴에서 target 폴더 안을 가리키는 바로가기(.lnk/.url)를 찾는다. read: read_shortcuts 로 읽어 둔 것."""
    want = winfs.norm(target).lower().replace("\\", "/")
    # 1.23.0: 이름이 앞부분만 같은 폴더('게임' ↔ '게임 (한글 패치)')의 바로가기는 이 폴더의 것이 아니다
    hit = re.compile(re.escape(want) + r'(?=[/"\x00-\x1f]|$)')
    links = read_shortcuts(search_dirs, max_depth) if read is None else read
    return [p for p, low in links if hit.search(low.replace("\\", "/"))]


# ---------- 쯔구르 RTP ----------
def rtp_needed(g: Game) -> str:
    """이 게임이 설치된 RTP(공용 런타임)를 필요로 하면 종류(XP·VX·VXAce·2000/2003), 아니면 ''."""
    if g.engine == "쯔구르 2000/2003":
        flag = _read_ini_value(os.path.join(g.path, "RPG_RT.ini"), "RPG_RT", "FullPackageFlag")
        return "" if (flag or "").strip() == "1" else "2000/2003"
    if g.engine == "쯔구르 XP/VX/VX Ace":
        ini = os.path.join(g.path, "Game.ini")
        rtp = (_read_ini_value(ini, "Game", "RTP") or "").lower()
        if "vxace" in rtp:
            return "VXAce"
        if "vx" in rtp:
            return "VX"
        if (_read_ini_value(ini, "Game", "RTP1") or "").strip():
            return "XP"
    return ""
