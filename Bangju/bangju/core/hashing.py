"""파일 해시와 해시 캐시.

- 부분 해시: 앞·중간·뒤 1MB씩만 읽는다. 크기가 같은 후보를 빠르게 걸러낸다.
- 전체 해시: 파일 전체를 읽는다. 부분 해시까지 같은 파일만 계산한다.
- 3MB 이하 파일은 부분 해시가 곧 파일 전체를 읽은 것이므로 전체 해시로 그대로 쓴다.
"""

from __future__ import annotations

import os
import time
from typing import Callable

import xxhash

from bangju.core import winfs
from bangju.core.rowcache import RowCache
from bangju.core.scanner import Cancelled

PART = 1024 * 1024
SMALL_LIMIT = 3 * PART
READ_CHUNK = 4 * 1024 * 1024


def partial_hash(path: str, size: int) -> str:
    h = xxhash.xxh3_128()
    h.update(size.to_bytes(8, "little"))
    with open(winfs.long_path(path), "rb") as f:
        if size <= SMALL_LIMIT:
            h.update(f.read())
        else:
            for offset in (0, size // 2 - PART // 2, size - PART):
                f.seek(offset)
                h.update(f.read(PART))
    return h.hexdigest()


def full_hash(
    path: str,
    on_bytes: Callable[[int], None] | None = None,
    cancel: Callable[[], bool] = lambda: False,
) -> str:
    h = xxhash.xxh3_128()
    with open(winfs.long_path(path), "rb") as f:
        while True:
            if cancel():
                raise Cancelled()
            chunk = f.read(READ_CHUNK)
            if not chunk:
                break
            h.update(chunk)
            if on_bytes:
                on_bytes(len(chunk))
    return h.hexdigest()


class HashCache(RowCache):
    """경로·크기·수정 시각이 그대로면 저장해 둔 해시를 다시 쓴다."""

    TABLE = "hashes"
    COLS = ("key", "size", "mtime", "partial", "full", "updated")
    SCHEMA = "key TEXT PRIMARY KEY, size INTEGER, mtime REAL, partial TEXT, full TEXT, updated REAL"

    def get(self, path: str, size: int, mtime: float) -> tuple[str | None, str | None]:
        row = self.row(winfs.norm(path))
        if row and row[1] == size and abs(row[2] - mtime) < 1e-6:
            return row[3], row[4]
        return None, None

    def put(self, path: str, size: int, mtime: float, partial: str | None = None, full: str | None = None):
        old_p, old_f = self.get(path, size, mtime)
        self.keep(winfs.norm(path), size, mtime, partial or old_p, full or old_f, time.time())


def file_identity(path: str) -> tuple[int, int] | None:
    """하드링크(같은 파일을 가리키는 두 경로)를 알아보기 위한 (장치, 아이노드)."""
    try:
        st = os.stat(winfs.long_path(path))
    except OSError:
        return None
    if not st.st_ino:
        return None
    return st.st_dev, st.st_ino
