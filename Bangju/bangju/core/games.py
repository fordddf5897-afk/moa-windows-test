"""게임 폴더 알아보기.

중복 찾기·용량 보기·게임 정리가 함께 쓴다. 게임 정리의 자세한 기능(제목, 세이브 위치 등)은 gamelib.py.

엔진은 폴더 안의 파일 이름으로 알아본다. 확실한 표시(전용 압축파일 확장자, 엔진 DLL 등)만 쓰고,
흔한 이름(data.pak 같은)만으로는 정하지 않는다. 모르는 엔진은 '엔진 모름'으로 두고,
폴더 안 대표 파일을 보여줘서 사용자가 알려줄 수 있게 한다.
"""

from __future__ import annotations

import os
import re


def _subdir_names(dirpath: str, name_lower: str, limit: int = 400) -> set[str]:
    """dirpath 안의 하위 폴더(이름 대소문자 무관) 안에 있는 이름들(소문자)."""
    try:
        with os.scandir(dirpath) as it:
            actual = next((e.name for e in it if e.name.lower() == name_lower and e.is_dir(follow_symlinks=False)), None)
        if not actual:
            return set()
        out = set()
        with os.scandir(os.path.join(dirpath, actual)) as it:
            for i, e in enumerate(it):
                if i >= limit:
                    break
                out.add(e.name.lower())
        return out
    except OSError:
        return set()


def _ext_count(files: set[str], *exts: str) -> int:
    return sum(1 for f in files if f.endswith(exts))


def detect_engine(dirpath: str, files: set[str], dirs: set[str], sub=None) -> str | None:
    """폴더 안의 파일 이름(소문자)으로 게임 엔진을 추정한다. 게임이 아니면 None.
    sub(dirpath, 하위 폴더 이름, limit): 하위 폴더 안 이름들 — 1.5.1: 압축파일 안 목록으로도 볼 수 있게 바꿔 끼운다."""
    _subdir_names = sub or globals()["_subdir_names"]
    has_exe = any(f.endswith(".exe") for f in files)

    # ---- 쯔구르 ----
    if "rpg_rt.exe" in files or "rpg_rt.ldb" in files:
        return "쯔구르 2000/2003"
    if any(f.endswith((".rgssad", ".rgss2a", ".rgss3a")) for f in files):
        return "쯔구르 XP/VX/VX Ace"

    # ---- 울프 RPG (쯔구르 XP/VX 규칙보다 먼저: Game.exe + Data 폴더 구성이 같다) ----
    if any(f.endswith(".wolf") for f in files):
        return "울프 RPG"
    if "data" in dirs and has_exe:
        inside = _subdir_names(dirpath, "data")
        if any(n.endswith(".wolf") for n in inside) or {"basicdata", "mapdata"} <= inside:
            return "울프 RPG"
    if any(f.startswith("guruguru") and f.endswith(".dll") for f in files) and "game.exe" in files:
        return "울프 RPG"

    if "game.ini" in files and "game.exe" in files and "data" in dirs:
        return "쯔구르 XP/VX/VX Ace"
    if "www" in dirs and ("game.exe" in files or "nw.dll" in files):
        return "쯔구르 MV"
    if "js" in dirs and ("game.exe" in files or "nw.dll" in files):
        if "rmmz_core.js" in _subdir_names(dirpath, "js"):
            return "쯔구르 MZ"
        if "rpg_core.js" in _subdir_names(dirpath, "js"):
            return "쯔구르 MV"

    # ---- ADV(비주얼 노벨) 엔진 ----
    if any(f.endswith(".xp3") for f in files):
        return "키리키리"
    if "renpy" in dirs and "game" in dirs:
        return "Ren'Py"
    if "siglusengine.exe" in files or "scene.pck" in files or "gameexe.dat" in files:
        return "시글루스"
    if "gameexe.ini" in files and ("seen.txt" in files or "reallive.exe" in files):
        return "RealLive"
    if "arc.nsa" in files or "nscript.dat" in files or ("0.txt" in files and "arc.sar" in files) \
            or _ext_count(files, ".nsa") >= 1:
        return "NScripter"
    if "tyrano" in dirs or "tyrano.dll" in files:
        return "티라노스크립트"
    if any(f.endswith(".pfs") or re.search(r"\.pfs\.\d+$", f) for f in files):
        return "Artemis"
    if "bgi.exe" in files or "bgi.gdb" in files or "sysprg.arc" in files:
        return "BGI (Ethornell)"
    if "rio.arc" in files or "advhd.exe" in files:
        return "AdvHD (윌플러스)"
    if _ext_count(files, ".int") >= 2 and ("config" in dirs or "scene.int" in files or "cs2.exe" in files):
        return "CatSystem2"
    if _ext_count(files, ".ypf") or ("pac" in dirs and any(n.endswith(".ypf") for n in _subdir_names(dirpath, "pac"))):
        return "YU-RIS"
    if "gamedata" in dirs and any(n.endswith(".pack") for n in _subdir_names(dirpath, "gamedata")):
        return "QLIE"
    if "scenario.arc" in files and "rio.arc" not in files:
        return "Majiro"
    if "pal.dll" in files and _ext_count(files, ".pac"):
        return "Softpal"
    if _ext_count(files, ".noa"):
        return "EntisGLS"
    if _ext_count(files, ".paz"):
        return "Musica"
    if "system40.ini" in files or _ext_count(files, ".ain", ".afa", ".ald"):
        return "AliceSoft System4"
    if _ext_count(files, ".hcb"):
        return "FVP"
    if _ext_count(files, ".npa"):
        return "Nitroplus"
    if "malie.ini" in files or ("data" in dirs and "malie.ini" in _subdir_names(dirpath, "data")):
        return "Malie"
    if "live.dll" in files:
        return "LiveMaker"
    if _ext_count(files, ".vndat"):
        return "Light.vn"
    # 1.5.1
    if "exhibit.ini" in files or ("resident.dll" in files and "rld" in dirs):
        return "ExHIBIT"
    if _ext_count(files, ".bsa") and ("bsxx.dat" in files or "bsxx.ini" in files):
        return "BSXx (BISHOP)"
    if "advdata" in dirs and has_exe:
        return "CIRCUS"

    # ---- 그 밖의 엔진 ----
    if "unityplayer.dll" in files:
        return "Unity"
    for d in dirs:
        if d.endswith("_data") and has_exe:
            inside = _subdir_names(dirpath, d, limit=200)
            if "managed" in inside or "il2cpp_data" in inside or "globalgamemanagers" in inside:
                return "Unity"
    if "data.dts" in files:
        return "SRPG Studio"
    if "data.win" in files:
        return "GameMaker"
    if "engine" in dirs and has_exe:
        for d in dirs:
            if d != "engine" and "content" in _subdir_names(dirpath, d, limit=100):
                return "Unreal"
    exes = {f[:-4] for f in files if f.endswith(".exe")}
    if any(f.endswith(".pck") and f[:-4] in exes for f in files):
        return "Godot"
    if "nw.dll" in files and ("package.nw" in files or "package.json" in files):
        return "NW.js (웹 게임)"
    if "resources" in dirs and has_exe and ("ffmpeg.dll" in files or "libegl.dll" in files):
        inside = _subdir_names(dirpath, "resources", limit=100)
        if "app.asar" in inside or "app" in inside:
            return "Electron (웹 게임)"

    # ---- 1.5.0: 더 넓게 (엔진 전용 DLL·확장자만) ----
    if has_exe and ("gameassembly.dll" in files or "monobleedingedge" in dirs):
        return "Unity"
    if "love.dll" in files and has_exe:
        return "LÖVE"
    if "monogame.framework.dll" in files:
        return "MonoGame"
    if "fna.dll" in files:
        return "FNA"
    if "microsoft.xna.framework.dll" in files or "microsoft.xna.framework.game.dll" in files:
        return "XNA"
    if _ext_count(files, ".mfx") or "mmfs2.dll" in files or ("modules" in dirs and has_exe and any(
            n.endswith(".mfx") for n in _subdir_names(dirpath, "modules", limit=200))):
        return "Clickteam Fusion"
    if _ext_count(files, ".dpm") or "hspdx.dll" in files or "hsp3dish.dll" in files or "hsp3.exe" in files:
        return "HSP"
    if "libcocos2d.dll" in files:
        return "Cocos2d-x"
    if "dosbox.exe" in files or "dosbox.conf" in files or (has_exe and "dosbox" in dirs):
        return "DOSBox (도스 게임)"
    if "scummvm.exe" in files:
        return "ScummVM"
    if has_exe and "bin" in dirs and "engine.dll" in _subdir_names(dirpath, "bin", limit=400):
        return "Source"
    if "meta-inf" in dirs and has_exe and "air" in _subdir_names(dirpath, "meta-inf", limit=50):
        return "Adobe AIR"
    if _ext_count(files, ".swf") and has_exe:
        return "Flash"
    return None


# 실행 파일이 하위 폴더에만 있는 게임 (Game\bin\x64\game.exe 같은): 이 이름의 폴더 안 실행 파일을 위 폴더의 것으로 본다
BIN_DIRS = ("bin", "binaries", "x64", "x86", "win64", "win32", "bin64", "bin32", "bin_x64", "win_x64")


def exe_in_bin(dirpath: str, dirs: set[str], not_game: re.Pattern | None = None, depth: int = 3) -> str | None:
    """dirpath 에 실행 파일이 없을 때, bin·x64 같은 폴더(3단계까지) 안의 게임 실행 파일 (상대 경로)."""
    stack = [("", dirpath, d) for d in dirs if d in BIN_DIRS]
    while stack:
        rel, base, name = stack.pop()
        try:
            with os.scandir(base) as it:
                actual = next((e.name for e in it if e.name.lower() == name and e.is_dir(follow_symlinks=False)), None)
            if not actual:
                continue
            full = os.path.join(base, actual)
            with os.scandir(full) as it:
                entries = list(it)
        except OSError:
            continue
        here = os.path.join(rel, actual) if rel else actual
        exes = [e.name for e in entries if e.is_file(follow_symlinks=False) and e.name.lower().endswith(".exe")
                and not (not_game and not_game.search(e.name.lower()))]
        if exes:
            best = max(exes, key=lambda n: os.path.getsize(os.path.join(full, n)))
            return os.path.join(here, best)
        if here.count(os.sep) + 1 < depth:
            stack += [(here, full, e.name.lower()) for e in entries if e.is_dir(follow_symlinks=False)
                      and e.name.lower() in BIN_DIRS]
    return None


# ---------- 엔진을 모를 때: 게임인지 (1.5.1) ----------
# 1.5.0까지는 실행 파일만 있으면 '엔진 모름' 게임으로 봐서 ffmpeg·LibreHardwareMonitor 같은 도구도 잡혔다.
# 이제는 아래 표식이 하나라도 있어야 게임으로 본다. 표식이 없으면 '게임인지 모르는 폴더'로 따로 보여 준다(손으로 넣을 수 있음).
PRODUCT_CODE = re.compile(r"(?<![A-Za-z0-9])(RJ|VJ|BJ|RE)[ _-]?(\d{8}|\d{6})(?!\d)", re.IGNORECASE)
_PACK_EXT = (".arc", ".pak", ".pac", ".pack", ".bsa", ".xp3", ".npa", ".cpz", ".int", ".gxp", ".ypf", ".afs", ".ald",
             ".afa", ".noa", ".mbl", ".alf", ".gpk", ".wolf", ".vpk", ".rpa", ".paz", ".iga", ".hxp", ".mpk", ".lpk",
             ".dxa", ".bdt", ".sar", ".nsa", ".pck", ".wad", ".ucas", ".g00", ".pk3", ".pk4", ".pfs", ".dpm")
_PACK_NAME = re.compile(r"^(dat|data|arc|pack|cg|bgm|voice|se|graphic|graphics|sound|movie|scenario)[_-]?\d*(\.(dat|bin))?$")
_NOT_PACK = re.compile(r"^(resources|locales|icudtl|chrome_\d+_percent|.*_percent|v8_context_snapshot|snapshot_blob)\b")
_GAME_DIRS = {"bgm", "se", "voice", "cg", "scenario", "savedata", "bgimage", "fgimage", "chara", "charas", "character",
              "characters", "stand", "evcg", "event_cg", "ボイス", "セーブデータ", "gamedata", "rld"}
_GAME_EXE = {"game", "rpg_rt", "start_game", "gamestart", "startgame"}
# 게임이 아닌 것으로 잘 알려진 프로그램 (실행 파일 이름, .exe 빼고 소문자)
_TOOL_EXE = re.compile(
    r"^(ffmpeg|ffprobe|ffplay|gifski|gifsicle|magick|cwebp|avifenc|libre ?hardware ?monitor|open ?hardware ?monitor|hwinfo|"
    r"hwmonitor|cpu-?z|gpu-?z|crystaldisk.*|mikumikudance.*|mikumikumoving.*|pmxeditor.*|pmdeditor.*|doublekiller|everything|7z|7zfm|"
    r"bandizip|winrar|unrar|handbrake|obs|vlc|mpc-[hb][ce]|mpv|potplayer|kmplayer|yt-dlp|youtube-dl|aria2c|python|pythonw|node|git|"
    r"blender|gimp|krita|sai|rufus|ventoy|putty|winscp|filezilla|notepad\+\+|sublime|code|locale ?emulator|leproc|leconfig|"
    r"ntlea|hf ?patch|assetstudio|uabe|assetsbundleextractor|garbro|crass|unity ?ex|translator\+\+|mtool|textractor|"
    r"xunity.*|reipatcher.*|setuptranslator.*|cheat ?engine|x64dbg|x32dbg|dnspy|ilspy|procexp|autoruns|gallery-dl|"
    r"chromedriver|geckodriver|adb|fastboot|scrcpy|lm ?studio|ollama|comfyui|koboldcpp)([ _.\-]?(gui|cli|win|x?64|x?86|\d).*)?$",
    re.IGNORECASE)
MOD_DIRS = {"bepinex", "plugins", "plugin", "mods", "mod", "translators", "ui plugin", "addons", "sideloader"}


def is_tool_exe(name: str) -> bool:
    """잘 알려진 도구의 실행 파일인지 (ffmpeg.exe·LibreHardwareMonitor.exe …)."""
    stem = name.rsplit(".", 1)[0] if name.lower().endswith(".exe") else name
    return bool(_TOOL_EXE.match(stem.strip()))


def game_signs(path: str, sizes: dict[str, int], dirs: set[str], root: str = "", save_dirs: set[str] = frozenset()) -> list[str]:
    """엔진을 모르는 폴더에서 찾은 게임 표식 (사람이 읽는 말). 없으면 빈 목록.
    sizes: 파일 이름(소문자, 데이터 폴더 안은 'data/이름') → 크기, dirs: 하위 폴더 이름(소문자), root: 여기까지의 위 폴더 이름만 본다."""
    out = []
    names = _below(path, root)
    if any(PRODUCT_CODE.search(n) for n in names[-3:]):
        out.append("폴더 이름에 작품 번호")
    if dirs & save_dirs or any(n.startswith("save") and n.endswith((".lsd", ".rxdata", ".rvdata", ".rvdata2")) for n in sizes):
        out.append("세이브 폴더")
    packs = [s for n, s in ((k.rsplit("/", 1)[-1], v) for k, v in sizes.items())
             if (n.endswith(_PACK_EXT) or _PACK_NAME.match(n)) and not _NOT_PACK.match(n)]
    if sum(packs) >= 20 * 1024 * 1024:
        out.append("게임 데이터 파일")
    if len(dirs & _GAME_DIRS) >= 2:
        out.append("게임 폴더 구성")
    if any(n[:-4] in _GAME_EXE for n in sizes if n.endswith(".exe")):
        out.append("Game.exe")
    if set(sizes) & STEAM_FILES or "\\steamapps\\common\\" in path.replace("/", "\\").lower():
        out.append("Steam 파일")
    return out


def _below(path: str, root: str) -> list[str]:
    p = path.replace("/", "\\").rstrip("\\")
    r = root.replace("/", "\\").rstrip("\\")
    if r and p.lower().startswith(r.lower()):
        tail = p[len(r):].strip("\\")
        return tail.split("\\") if tail else [p.rsplit("\\", 1)[-1]]
    return p.split("\\")


def not_game_why(path: str, main_exe: str, signs: list[str], root: str = "") -> str | None:
    """엔진을 모르는 폴더가 게임이 아니라고 볼 까닭 (게임으로 볼 만하면 None)."""
    names = [n.lower() for n in _below(path, root)]
    mod = next((n for n in names[:-1] if n in MOD_DIRS), None)
    if is_tool_exe(main_exe):
        return f"잘 알려진 도구예요 ({main_exe})"
    if mod:
        return f"다른 게임의 모드·플러그인 폴더 안이에요 ({mod})"
    if not signs:
        return "게임 엔진·세이브·작품 번호 같은 것이 없어요"
    return None


# ---------- 어디서 받은 게임인지 ----------
STEAM_FILES = {"steam_api.dll", "steam_api64.dll", "steam_appid.txt"}


def detect_platform(path: str, files: set[str]) -> str:
    p = path.replace("/", "\\").lower()
    if "\\steamapps\\common\\" in p:
        return "스팀"
    if files & STEAM_FILES:
        return "스팀"
    return ""


def notable_files(files: dict[str, str] | set[str], limit: int = 8) -> list[str]:
    """엔진을 모를 때 보여줄 대표 파일: 큰 데이터 파일 확장자 위주. (이름만)"""
    skip_ext = (".txt", ".ini", ".url", ".lnk", ".log", ".html", ".htm", ".pdf", ".md", ".jpg", ".png", ".ico", ".cfg")
    names = sorted(files.values() if isinstance(files, dict) else files, key=str.lower)
    picked = [n for n in names if n.lower().endswith((".exe", ".dll")) is False and not n.lower().endswith(skip_ext)]
    dlls = [n for n in names if n.lower().endswith(".dll")]
    return (picked + dlls)[:limit]
