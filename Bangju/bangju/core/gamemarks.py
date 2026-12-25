"""사용자가 손으로 정한 '게임이에요 / 게임이 아니에요' (1.5.1) — %APPDATA%\\Bangju\\game_marks.json.

게임 찾기는 표식으로 짐작하므로 틀릴 수 있다. 손으로 정한 것이 늘 먼저다. 파일은 건드리지 않는다.
{"yes": [폴더…], "no": [폴더…]}
"""

from __future__ import annotations

import os
import threading

from bangju.core import jsonfile, winfs

_LOCK = threading.RLock()


def _path() -> str:
    from bangju.paths import app_data_dir

    return str(app_data_dir() / "game_marks.json")


def load(strict: bool = False) -> dict[str, list[str]]:
    d = jsonfile.read(_path()) if strict else jsonfile.peek(_path())
    return {k: [p for p in d.get(k, []) if isinstance(p, str) and p] for k in ("yes", "no")}


def set_mark(path: str, game: bool | None) -> None:
    """game: True 게임이에요 · False 게임이 아니에요 · None 정한 것 지우기(다시 짐작에 맡김)."""
    k = winfs.norm(path)
    with _LOCK:
        d = {name: [p for p in ps if winfs.norm(p) != k] for name, ps in load(strict=True).items()}
        if game is not None:
            d["yes" if game else "no"].append(os.path.normpath(path))
        jsonfile.write(_path(), d)
