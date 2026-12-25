"""'건드리면 안 되는 폴더' 알아보기: 방주 자신, 게임, 프로그램, 개발(코드) 폴더.

규칙 정리·빈 폴더 찾기가 하위 폴더까지 볼 때, 이런 폴더 안의 파일을 하나씩 옮기면 그 프로그램이 깨진다.
(예: 다운로드\\Bangju 안의 requirements.txt가 '문서' 규칙에 걸려 옮겨지면 방주가 켜지지 않는다.)
그래서 이런 폴더는 통째로 건너뛴다. 맨 위 폴더(다운로드 자체)에는 설치 파일(.exe)이 흔하므로
프로그램 판정은 하위 폴더에만 쓴다.
"""

from __future__ import annotations

import os

from bangju.core import games, winfs

PROGRAM_EXT = (".exe", ".dll", ".bat", ".cmd", ".sys")
DEV_FILES = {"pyvenv.cfg", "package.json", "pyproject.toml", "setup.py", "cargo.toml", "cmakelists.txt", "go.mod",
             "pom.xml", "build.gradle", "makefile", "requirements.txt"}
DEV_DIRS = {".git", ".svn", ".hg", "node_modules", ".venv", "venv", "__pycache__", "site-packages"}


_self_cache: dict[str, list[str]] = {}


def self_folders() -> list[str]:
    """방주 자신의 폴더와 데이터 폴더. (폴더를 훑는 동안 자주 불려서 한 번만 계산한다)"""
    key = os.environ.get("BANGJU_DATA_DIR", "")
    if key not in _self_cache:
        from bangju.paths import app_data_dir, app_dir

        _self_cache[key] = [str(app_dir()), str(app_data_dir())]
    return _self_cache[key]


def is_self(path: str) -> bool:
    return winfs.under_any(path, self_folders())


def classify(path: str, files_lower: set[str], dirs_lower: set[str]) -> str | None:
    """건드리면 안 되는 폴더면 그 이유(짧은 말), 아니면 None. files/dirs는 폴더 바로 안 이름(소문자)."""
    if is_self(path):
        return "방주 폴더"
    engine = games.detect_engine(path, files_lower, dirs_lower)
    if engine:
        return f"게임 폴더({engine})"
    if files_lower & DEV_FILES or dirs_lower & DEV_DIRS:
        return "개발·코드 폴더"
    if any(f.endswith(PROGRAM_EXT) for f in files_lower):
        return "프로그램 폴더"
    return None


def classify_dir(path: str) -> str | None:
    """폴더를 직접 열어서 classify (이미 목록이 없을 때)."""
    files, dirs = set(), set()
    try:
        with os.scandir(winfs.long_path(path)) as it:
            for e in it:
                try:
                    (dirs if e.is_dir(follow_symlinks=False) else files).add(e.name.lower())
                except OSError:
                    pass
    except OSError:
        return None
    return classify(path, files, dirs)
