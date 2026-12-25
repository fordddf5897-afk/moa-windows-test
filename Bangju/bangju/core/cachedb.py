"""저장된 검사 정보(cache.db)와 썸네일 폴더 관리 (1.1).

cache.db에는 파일 내용 그 자체가 아니라 '지문'만 들어 있다: 해시(파일마다 수십 바이트),
영상 장면·사진·소리의 지각 해시(64비트 몇 개). 그래서 파일이 수만 개여도 몇 MB 정도다.
썸네일(thumbs 폴더)은 그림이라 이보다 크다(장당 10~20KB).

- 없어진 파일 정리(prune): 검사한 폴더 안에서 이번에 보지 못했고 실제로도 없는 파일의 정보를 지운다.
  보관함으로 옮긴 파일·직접 지운 파일·지운 폴더의 정보가 저절로 빠진다.
- 썸네일은 60일 넘게 쓰지 않은 것을 지운다(쓸 때마다 하루 한 번 날짜를 고쳐 둔다).
"""

from __future__ import annotations

import os
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from bangju.core import winfs

TABLES = ("hashes", "features", "video_check", "photo_info", "audio_check", "audio_fine", "file_check")
THUMB_DAYS = 60


@dataclass
class Stats:
    files: int = 0  # 정보가 저장된 파일 수 (표마다 따로 센 것 중 가장 큰 값)
    rows: int = 0
    db_bytes: int = 0
    thumbs: int = 0
    thumb_bytes: int = 0


def _tables(conn) -> list[str]:
    have = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    return [t for t in TABLES if t in have]


def stats(db_path: str, thumbs_dir: str | None = None) -> Stats:
    st = Stats()
    if os.path.exists(db_path):
        st.db_bytes = sum(os.path.getsize(p) for p in (db_path, db_path + "-wal") if os.path.exists(p))
        try:
            conn = sqlite3.connect(db_path, timeout=10)
            try:
                for t in _tables(conn):
                    n = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]  # noqa: S608 - 정해진 표 이름
                    st.rows += n
                    st.files = max(st.files, n)
            finally:
                conn.close()
        except sqlite3.Error:
            pass
    if thumbs_dir and os.path.isdir(thumbs_dir):
        with os.scandir(thumbs_dir) as it:
            for e in it:
                if e.is_file():
                    st.thumbs += 1
                    try:
                        st.thumb_bytes += e.stat().st_size
                    except OSError:
                        pass
    return st


def _prefix_range(root: str) -> tuple[str, str]:
    p = winfs.norm(root).rstrip("\\/")
    sep = "\\" if os.name == "nt" else "/"
    return p + sep, p + sep + "￿"


def prune(db_path: str, roots: list[str] | None = None, seen: set[str] | None = None,
          cancel: Callable[[], bool] = lambda: False) -> int:
    """없어진 파일의 정보를 지운다. 돌려주는 값: 지운 줄 수.

    roots를 주면 그 폴더 안의 정보만 보고, seen(이번 검사에서 본 파일의 정규화 경로)에 있는 것은 바로 남긴다.
    roots가 없으면 모든 줄을 확인한다(설정의 [없어진 파일 것만 지우기]).
    """
    if not os.path.exists(db_path):
        return 0
    seen = seen or set()
    removed = 0
    conn = sqlite3.connect(db_path, timeout=10)
    try:
        exists_cache: dict[str, bool] = {}
        for t in _tables(conn):
            if roots:
                keys = []
                for r in roots:
                    lo, hi = _prefix_range(r)
                    keys += [k for (k,) in conn.execute(f"SELECT key FROM {t} WHERE key >= ? AND key < ?",  # noqa: S608
                                                        (lo, hi))]
            else:
                keys = [k for (k,) in conn.execute(f"SELECT key FROM {t}")]  # noqa: S608
            gone = []
            for k in keys:
                if cancel():
                    break
                if k in seen:
                    continue
                if k not in exists_cache:
                    exists_cache[k] = os.path.exists(winfs.long_path(k))
                if not exists_cache[k]:
                    gone.append((k,))
            if gone:
                conn.executemany(f"DELETE FROM {t} WHERE key=?", gone)  # noqa: S608
                removed += len(gone)
        conn.commit()
    finally:
        conn.close()
    return removed


def clear(db_path: str) -> None:
    """모두 지우기 (설정의 [저장된 검사 정보 모두 지우기])."""
    if not os.path.exists(db_path):
        return
    conn = sqlite3.connect(db_path, timeout=10)
    try:
        for t in _tables(conn):
            conn.execute(f"DELETE FROM {t}")  # noqa: S608
        conn.commit()
        conn.execute("VACUUM")
    finally:
        conn.close()


def touch_thumb(path: Path) -> None:
    """썸네일을 썼다고 표시 (하루에 한 번만 날짜를 고친다)."""
    try:
        if time.time() - path.stat().st_mtime > 86400:
            os.utime(path, None)
    except OSError:
        pass


def prune_thumbs(thumbs_dir: str, days: int = THUMB_DAYS, everything: bool = False) -> tuple[int, int]:
    """오래 안 쓴 썸네일을 지운다(everything=True면 모두). 돌려주는 값: (지운 개수, 바이트)."""
    if not os.path.isdir(thumbs_dir):
        return 0, 0
    limit = time.time() - days * 86400
    n = size = 0
    with os.scandir(thumbs_dir) as it:
        for e in it:
            try:
                if not e.is_file():
                    continue
                st = e.stat()
                if everything or st.st_mtime < limit:
                    os.remove(e.path)
                    n += 1
                    size += st.st_size
            except OSError:
                pass
    return n, size
