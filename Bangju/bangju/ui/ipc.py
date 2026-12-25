"""앱끼리 주고받기 (이 PC 안의 로컬 소켓만 쓴다. 인터넷·다른 PC와는 연결하지 않는다).

- 본 앱: 'Bangju-main-<사용자>'  → 이미 켜져 있으면 새로 띄우지 않고 그 창을 앞으로 가져온다.
- 다운로드 알림: 'Bangju-watch-<사용자>'
"""

from __future__ import annotations

import json
import os
import time

from PySide6.QtNetwork import QLocalSocket

from bangju.core import watchctl


def main_server_name() -> str:
    return watchctl.server_name().replace("Bangju-watch-", "Bangju-main-")


def send(name: str, cmd: str, timeout_ms: int = 800) -> dict | None:
    """명령 한 줄을 보내고 답(JSON 한 줄)을 받는다. 상대가 꺼져 있으면 None."""
    sock = QLocalSocket()
    sock.connectToServer(name)
    if not sock.waitForConnected(timeout_ms):
        return None
    sock.write((cmd + "\n").encode("utf-8"))
    sock.flush()
    data = b""
    deadline = time.time() + timeout_ms / 1000
    while b"\n" not in data and time.time() < deadline:
        if sock.waitForReadyRead(100):
            data += bytes(sock.readAll().data())
    sock.disconnectFromServer()
    try:
        return json.loads(data.decode("utf-8").strip() or "{}")
    except ValueError:
        return {}


def allow_foreground() -> None:
    """지금 앞에 있는 이 프로그램이 다른 창(본 앱)을 앞으로 가져올 수 있게 허락한다 (윈도우 전용)."""
    if os.name != "nt":
        return
    try:
        import ctypes

        ctypes.windll.user32.AllowSetForegroundWindow(-1)  # ASFW_ANY
    except Exception:  # noqa: BLE001
        pass
