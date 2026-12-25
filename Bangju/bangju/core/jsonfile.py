"""작은 저장 파일(JSON) 읽고 쓰기 — 1.6.0.

윈도우에서는 누가 파일을 열고 있는 동안 '새 파일로 바꿔치기'가 거절된다(WinError 5). 방주 창이 목록을 그리며
읽는 순간에 계산대 일이 저장하면 그 일이 통째로 실패했다(윈도우 시험에서 찾음). 백신이 잠깐 잡고 있을 때도 같다.
- 방주 안에서는 읽기와 바꿔치기를 한 줄로 세우고(LOCK), 바깥이 잡고 있으면 조금씩 쉬며 다시 해 본다.
- 고치려고 읽을 때(read)는 '못 읽음'을 '비어 있음'으로 보지 않는다. 그러면 빈 것으로 덮어써서 적어 둔 것을 잃는다.
"""

from __future__ import annotations

import json
import os
import threading
import time

LOCK = threading.RLock()
TRIES = 30
WAIT = 0.1


def _again(fn):
    for i in range(TRIES):
        try:
            return fn()
        except PermissionError:
            if i + 1 == TRIES:
                raise
        time.sleep(WAIT)
    return None


def read(path: str) -> dict:
    """없으면 {}. 끝내 못 읽으면 OSError. 깨져 있으면 '이름.broken'으로 남겨 두고 {}."""
    def once():
        with open(path, encoding="utf-8") as f:
            return f.read()

    with LOCK:
        try:
            text = _again(once)
        except FileNotFoundError:
            return {}
        try:
            d = json.loads(text)
        except ValueError:
            try:
                os.replace(path, path + ".broken")
            except OSError:
                pass
            return {}
    return d if isinstance(d, dict) else {}


def peek(path: str) -> dict:
    """보여 주기만 할 때: 못 읽어도 {}."""
    try:
        return read(path)
    except OSError:
        return {}


def swap(tmp: str, path: str) -> None:
    """새로 만든 것(파일·폴더)을 제 이름으로. 백신이 방금 만든 것을 잠깐 보고 있으면 기다렸다 다시."""
    _again(lambda: os.replace(tmp, path))


def write(path: str, data: dict) -> None:
    with LOCK:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        swap(tmp, path)
