"""지우기 기록 파일 (%APPDATA%\\Bangju\\delete.log). 1.1.2.

영구 삭제·휴지통으로 보내기가 사용자 PC에서 왜 안 되는지 알 수 있게, 단계마다 한 줄씩 남긴다.
파일 내용은 건드리지 않고 글만 쓴다. 512KB를 넘으면 예전 것은 delete.old.log로 한 번만 남긴다.
"""

from __future__ import annotations

import os
import time

LIMIT = 512 * 1024


def log_path() -> str:
    from bangju.paths import app_data_dir

    return str(app_data_dir() / "delete.log")


def write(msg: str) -> None:
    try:
        path = log_path()
        if os.path.exists(path) and os.path.getsize(path) > LIMIT:
            old = path[:-4] + ".old.log"
            try:
                os.replace(path, old)
            except OSError:
                pass
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")
    except Exception:  # noqa: BLE001 - 기록 때문에 지우기가 멈추면 안 된다
        pass
