"""앱 데이터 폴더와 동봉 도구(ffmpeg 등) 위치."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from bangju import APP_ID


def app_data_dir() -> Path:
    """설정·캐시·기록이 저장되는 폴더. 윈도우에서는 %APPDATA%\\Bangju."""
    override = os.environ.get("BANGJU_DATA_DIR")
    if override:
        base = Path(override)
    elif os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / APP_ID
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / APP_ID
    base.mkdir(parents=True, exist_ok=True)
    return base


def is_frozen() -> bool:
    """exe로 빌드해서 실행 중인지 (Nuitka·PyInstaller)."""
    return bool(getattr(sys, "frozen", False) or "__compiled__" in globals())


def app_dir() -> Path:
    """앱 파일이 있는 폴더 (exe로 빌드했을 때는 exe가 있는 폴더)."""
    if is_frozen():
        return Path(sys.argv[0]).resolve().parent
    return Path(__file__).resolve().parent.parent


def data_file(name: str) -> Path:
    """앱에 같이 들어 있는 데이터 파일 (내장 사전 등)."""
    return Path(__file__).resolve().parent / "data" / name


_tool_cache: dict[str, str | None] = {}


def _tool_candidates(exe: str) -> list[Path]:
    out = [app_dir() / "bin" / exe]
    if os.name == "nt":
        local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        winget = local / "Microsoft" / "WinGet"
        # winget으로 설치하면 PATH는 새로 켠 프로그램에만 반영되므로 설치 위치를 직접 본다
        out.append(winget / "Links" / exe)
        out.extend(sorted(winget.glob(f"Packages/Gyan.FFmpeg*/*/bin/{exe}"), reverse=True))
        out.extend(sorted(winget.glob(f"Packages/BtbN.FFmpeg*/*/bin/{exe}"), reverse=True))
        for base in (Path("C:/ffmpeg"), Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "ffmpeg"):
            out.append(base / "bin" / exe)
    return out


def find_tool(name: str) -> str | None:
    """bin 폴더 → PATH → winget 설치 위치 순서로 ffmpeg 같은 도구를 찾는다."""
    if name in _tool_cache:
        return _tool_cache[name]
    exe = name + (".exe" if os.name == "nt" else "")
    found = None
    candidates = _tool_candidates(exe)
    if candidates[0].exists():
        found = str(candidates[0])
    else:
        found = shutil.which(name)
        if not found:
            found = next((str(p) for p in candidates[1:] if p.exists()), None)
    _tool_cache[name] = found
    return found


def refresh_tools() -> None:
    """ffmpeg를 새로 설치한 뒤 다시 찾게 한다."""
    _tool_cache.clear()
