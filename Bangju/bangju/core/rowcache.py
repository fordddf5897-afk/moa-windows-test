"""cache.db 에 파일마다 한 줄씩 기억하는 표 (1.16.0).

cache.db 하나를 여러 화면과 트레이(다른 프로그램)가 같이 쓴다. sqlite 는 한 번에 한 곳만 쓸 수 있어서, 1.15까지처럼
쓰기를 열어 둔 채로 다음 파일을 재고 있으면 그동안 다른 곳은 못 쓰고 'database is locked' 로 멈췄다. 그래서:

- 적을 줄은 메모리에 모아 두었다가 한 번에 쓰고 바로 놓는다 (쓰기를 열어 두는 시간은 몇 ms).
- 못 쓰거나 못 읽어도 하던 일은 멈추지 않는다. 기억은 다음에 빨리 하려는 것일 뿐이라, 없으면 다시 재면 된다.
"""

from __future__ import annotations

import sqlite3
import threading
import time


class RowCache:
    TABLE = ""
    COLS: tuple[str, ...] = ()  # 앞의 KEYS 개가 열쇠
    KEYS = 1
    SCHEMA = ""

    FLUSH_ROWS = 200
    FLUSH_SECONDS = 2.0
    RETRY_SECONDS = 30.0  # 다른 곳이 오래 쓰고 있으면 이만큼 지나서 다시

    def __init__(self, db_path: str):
        self._lock = threading.RLock()
        self._wait: dict[tuple, tuple] = {}  # 아직 안 쓴 줄
        self._next = time.monotonic() + self.FLUSH_SECONDS
        self._made = False
        self.conn: sqlite3.Connection | None = None
        try:
            self.conn = sqlite3.connect(db_path, timeout=10, check_same_thread=False)
            self._create()
            self.conn.commit()
        except sqlite3.Error:
            self._rollback()

    def _create(self) -> None:
        if not self._made:
            self.conn.execute(f"CREATE TABLE IF NOT EXISTS {self.TABLE} ({self.SCHEMA})")
            self._ready()
            self._made = True

    def _ready(self) -> None:
        """표를 만든 뒤에 할 일 (예전 버전이 적은 것 고치기)."""

    def _rollback(self) -> None:
        try:
            if self.conn is not None:
                self.conn.rollback()
        except sqlite3.Error:
            pass

    # ---------- 읽기 · 적기 ----------
    def row(self, *key) -> tuple | None:
        """COLS 차례대로 한 줄. 없거나 읽지 못하면 None."""
        with self._lock:
            got = self._wait.get(key)
            if got is not None or self.conn is None:
                return got
            where = " AND ".join(f"{c}=?" for c in self.COLS[:self.KEYS])
            try:
                return self.conn.execute(f"SELECT {', '.join(self.COLS)} FROM {self.TABLE} WHERE {where}", key).fetchone()
            except sqlite3.Error:
                return None

    def rows(self, sql: str, args: tuple = ()) -> list[tuple]:
        """조건으로 여러 줄 (모아 둔 것부터 쓰고 읽는다)."""
        with self._lock:
            self.commit()
            try:
                return self.conn.execute(sql, args).fetchall() if self.conn is not None else []
            except sqlite3.Error:
                return []

    def keep(self, *values) -> None:
        """한 줄 적기 (COLS 차례). 모아서 쓴다."""
        with self._lock:
            self._wait[values[:self.KEYS]] = values
            if len(self._wait) % self.FLUSH_ROWS == 0 or time.monotonic() >= self._next:
                self.commit(1.0)

    def commit(self, wait: float = 10.0) -> bool:
        """모아 둔 줄을 쓴다. 다른 곳이 쓰는 중이면 wait 초까지 기다리고, 그래도 안 되면 나중에 다시."""
        with self._lock:
            if self.conn is None or not self._wait:
                return self.conn is not None
            try:
                self.conn.execute(f"PRAGMA busy_timeout={int(wait * 1000)}")
                self._create()
                marks = ",".join("?" * len(self.COLS))
                self.conn.executemany(f"INSERT OR REPLACE INTO {self.TABLE} ({', '.join(self.COLS)}) VALUES ({marks})",
                                      list(self._wait.values()))
                self.conn.commit()
            except sqlite3.Error:
                self._rollback()
                self._next = time.monotonic() + self.RETRY_SECONDS
                return False
            self._wait.clear()
            self._next = time.monotonic() + self.FLUSH_SECONDS
            return True

    def close(self) -> None:
        with self._lock:
            self.commit()
            if self.conn is not None:
                self.conn.close()
                self.conn = None
