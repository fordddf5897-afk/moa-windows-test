"""다운로드 중복 실시간 알림 (7단계)의 핵심 로직. 화면(트레이)은 ui/watch_app.py.

- 다운로드 폴더(맨 위 폴더만)를 지켜보다가 새 파일이 '다 받아지면' 이미 있는 파일과 같은지 확인한다.
- 받는 중인 파일(.crdownload, .part 등)과 크기가 아직 바뀌는 파일은 기다린다.
- 비교 대상은 '기준 목록'(watch_index.db): 비교할 폴더의 파일 경로·크기만 적어 둔 것이다.
  크기가 같은 파일만 후보로 꺼내 부분 해시 → 전체 해시로 확인하므로, 평소에는 메모리·디스크를 거의 쓰지 않는다.
- 비슷한 영상·이미지는 중복 찾기에서 이미 계산해 둔 특징(cache.db)과만 비교한다 (새 파일 하나만 계산).
- 파일은 절대 자동으로 옮기지 않는다. 알리기만 하고, 사용자가 누를 때만 _정리대기로 옮긴다.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from dataclasses import dataclass, field
from typing import Callable

from bangju.core import filetypes, hashing, scanner, similar, winfs
from bangju.core.scanner import Cancelled

# 받는 중인 파일 (브라우저·토렌트·다운로드 관리자)
TEMP_EXT = (".crdownload", ".part", ".partial", ".download", ".opdownload", ".tmp", ".!qb", ".!ut", ".bc!",
            ".aria2", ".xltd", ".td", ".td.cfg", ".downloading", ".dlpart", ".filepart", ".unconfirmed")
SETTLE_SECONDS = 1.5  # 크기·수정 시각이 이만큼 그대로면 다 받은 것으로 본다


def is_temp_name(name: str) -> bool:
    low = name.lower()
    return low.endswith(TEMP_EXT) or low.startswith(("~$", ".~", "unconfirmed ")) or low in ("desktop.ini", "thumbs.db")


# ---------- 새 파일 알아차리기 ----------
@dataclass
class _Pending:
    size: int
    mtime: float
    since: float  # 이 크기·시각을 처음 본 때


class NewFileTracker:
    """폴더 하나의 '새로 생긴, 다 받아진 파일'을 알려준다.

    poll()을 폴더가 바뀔 때마다(그리고 기다리는 파일이 있으면 몇 초마다) 부른다.
    처음 만들 때 있던 파일은 새 파일로 보지 않는다.
    """

    def __init__(self, folder: str, clock: Callable[[], float] = time.time):
        self.folder = folder
        self.clock = clock
        self.known: set[str] = set()
        self.pending: dict[str, _Pending] = {}
        for name, _st in self._list():
            self.known.add(name)

    def _list(self) -> list[tuple[str, os.stat_result]]:
        out = []
        try:
            with os.scandir(winfs.long_path(self.folder)) as it:
                for e in it:
                    try:
                        if e.is_file(follow_symlinks=False):
                            out.append((e.name, e.stat(follow_symlinks=False)))
                    except OSError:
                        continue
        except OSError:
            pass
        return out

    @property
    def waiting(self) -> bool:
        return bool(self.pending)

    def poll(self) -> list[str]:
        now = self.clock()
        listing = self._list()
        names = {n for n, _ in listing}
        ready: list[str] = []
        # 없어진 파일은 잊는다 (이름이 바뀐 받는 중 파일 등)
        self.known &= names
        for n in list(self.pending):
            if n not in names:
                del self.pending[n]
        for name, st in listing:
            if name in self.known:
                continue
            if is_temp_name(name) or (name + ".aria2") in names:
                continue
            if winfs.is_cloud_only(st):
                self.known.add(name)
                continue
            p = self.pending.get(name)
            if p is None or p.size != st.st_size or abs(p.mtime - st.st_mtime) > 1e-6:
                self.pending[name] = _Pending(st.st_size, st.st_mtime, now)
                continue
            if now - p.since < SETTLE_SECONDS or now - st.st_mtime < SETTLE_SECONDS:
                continue
            path = os.path.join(self.folder, name)
            if not _can_read(path):  # 다른 프로그램이 아직 쓰는 중
                continue
            del self.pending[name]
            self.known.add(name)
            ready.append(path)
        return ready


def _can_read(path: str) -> bool:
    try:
        with open(winfs.long_path(path), "rb") as f:
            f.read(1)
        return True
    except OSError:
        return False


# ---------- 기준 목록 ----------
class RefIndex:
    """비교할 폴더에 있는 파일의 경로·크기·수정 시각 (해시는 hashing.HashCache가 따로 기억)."""

    def __init__(self, db_path: str):
        self.path = db_path
        self.conn = sqlite3.connect(db_path, timeout=10)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS files (key TEXT PRIMARY KEY, path TEXT, size INTEGER, mtime REAL);
            CREATE INDEX IF NOT EXISTS files_size ON files(size);
            CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
            """
        )
        self.conn.commit()

    def close(self):
        self.conn.close()

    def meta(self, k: str, default=None):
        row = self.conn.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return json.loads(row[0]) if row else default

    def set_meta(self, k: str, v):
        self.conn.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (k, json.dumps(v, ensure_ascii=False)))
        self.conn.commit()

    def count(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]

    def add(self, path: str, size: int, mtime: float):
        self.conn.execute("INSERT OR REPLACE INTO files VALUES (?,?,?,?)", (winfs.norm(path), path, size, mtime))
        self.conn.commit()

    def remove(self, path: str):
        self.conn.execute("DELETE FROM files WHERE key=?", (winfs.norm(path),))
        self.conn.commit()

    def same_size(self, size: int, exclude: str = "") -> list[tuple[str, int, float]]:
        ex = winfs.norm(exclude) if exclude else ""
        rows = self.conn.execute("SELECT key, path, size, mtime FROM files WHERE size=?", (size,)).fetchall()
        return [(p, s, m) for k, p, s, m in rows if k != ex]

    def rebuild(self, roots: list[str], excluded_folders: list[str], excluded_names: list[str],
                quarantine_name: str, min_size: int,
                progress: Callable[[int], None] | None = None, cancel: Callable[[], bool] = lambda: False) -> int:
        """비교할 폴더를 훑어 목록을 새로 만든다 (파일 내용은 읽지 않는다). 돌려주는 값: 파일 수."""
        opts = scanner.ScanOptions(roots=[r for r in roots if os.path.isdir(r)], kinds=None, min_size=min_size,
                                   excluded_folders=excluded_folders, excluded_names=excluded_names,
                                   protected_folders=[], quarantine_name=quarantine_name)
        last = [-1]

        def on_progress(n: int, _d: str):
            if progress and n // 500 != last[0]:  # 1.1: 폴더마다 오는 알림은 500개마다 한 번만 넘긴다
                last[0] = n // 500
                progress(n)

        entries, _stats = scanner.collect_files(opts, cancel, on_progress)
        with self.conn:
            self.conn.execute("DELETE FROM files")
            self.conn.executemany("INSERT OR REPLACE INTO files VALUES (?,?,?,?)",
                                  [(winfs.norm(e.path), e.path, e.size, e.mtime) for e in entries])
        self.set_meta("built_at", time.time())
        self.set_meta("roots", sorted(winfs.norm(r) for r in roots))
        return len(entries)

    def needs_rebuild(self, roots: list[str], max_age: float = 12 * 3600) -> bool:
        built = self.meta("built_at", 0) or 0
        return (time.time() - built > max_age) or self.meta("roots", []) != sorted(winfs.norm(r) for r in roots)


# ---------- 중복 확인 ----------
@dataclass
class Finding:
    kind: str  # exact | similar
    path: str  # 새로 받은 파일
    size: int
    matches: list[tuple[str, int, float]] = field(default_factory=list)  # (이미 있는 파일, 크기, 유사도 0~1)
    found_at: float = field(default_factory=time.time)
    detail: str = ""

    @property
    def name(self) -> str:
        return os.path.basename(self.path)


def _display_path(p: str) -> str:
    """캐시 키(소문자로 바뀐 경로)를 실제 대소문자로 돌려 보여준다."""
    try:
        return os.path.realpath(p)
    except OSError:
        return p


def _hashes(path: str, size: int, mtime: float, cache: hashing.HashCache | None, full: bool) -> tuple[str, str | None]:
    part, whole = cache.get(path, size, mtime) if cache else (None, None)
    if not part:
        part = hashing.partial_hash(path, size)
        if size <= hashing.SMALL_LIMIT:
            whole = part
    if full and not whole:
        whole = hashing.full_hash(path)
    if cache:
        cache.put(path, size, mtime, part, whole)
        cache.commit()
    return part, whole


def same_size_here(path: str, size: int) -> list[str]:
    """새 파일과 같은 폴더(맨 위만)에서 크기가 같은 다른 파일.

    기준 목록(watch_index.db)은 12시간마다 새로 만들어서, 알림이 꺼져 있을 때 들어온 파일이나
    맨 위 폴더가 게임 폴더처럼 보여 건너뛴 경우에는 빠질 수 있다. 같은 폴더는 늘 직접 본다.
    """
    out = []
    me = winfs.norm(path)
    try:
        with os.scandir(winfs.long_path(os.path.dirname(path))) as it:
            for e in it:
                try:
                    if e.is_file(follow_symlinks=False) and not is_temp_name(e.name):
                        if e.stat(follow_symlinks=False).st_size == size:
                            p = os.path.join(os.path.dirname(path), e.name)
                            if winfs.norm(p) != me:
                                out.append(p)
                except OSError:
                    continue
    except OSError:
        pass
    return out


def check_exact(path: str, index: RefIndex, cache: hashing.HashCache | None,
                cancel: Callable[[], bool] = lambda: False) -> Finding | None:
    st = os.stat(winfs.long_path(path))
    if st.st_size <= 0:
        return None
    cands = []
    seen = {winfs.norm(path)}
    listed = [p for p, _s, _m in index.same_size(st.st_size, exclude=path)]
    for p in listed + same_size_here(path, st.st_size):
        key = winfs.norm(p)
        if key in seen:
            continue
        seen.add(key)
        try:
            cst = os.stat(winfs.long_path(p))
        except OSError:
            index.remove(p)  # 이미 없어진 파일
            continue
        if cst.st_size != st.st_size:
            continue
        cands.append((p, cst.st_size, cst.st_mtime))
    if not cands:
        return None
    if cancel():
        raise Cancelled()
    part, whole = _hashes(path, st.st_size, st.st_mtime, cache, full=False)
    same_part = []
    for p, size, mtime in cands:
        try:
            cp, _cw = _hashes(p, size, mtime, cache, full=False)
        except OSError:
            continue
        if cp == part:
            same_part.append((p, size, mtime))
    if not same_part:
        return None
    if cancel():
        raise Cancelled()
    _p, whole = _hashes(path, st.st_size, st.st_mtime, cache, full=True)
    matches = []
    for p, size, mtime in same_part:
        try:
            _cp, cw = _hashes(p, size, mtime, cache, full=True)
        except OSError:
            continue
        if cw == whole:
            matches.append((p, size, 1.0))
    if not matches:
        return None
    return Finding("exact", path, st.st_size, matches, detail="내용까지 완전히 같은 파일")


def check_similar(path: str, features: similar.FeatureCache, threshold: float,
                  cancel: Callable[[], bool] = lambda: False) -> Finding | None:
    """중복 찾기에서 계산해 둔 영상·이미지 특징과 비교한다. 새 파일 하나만 계산한다."""
    kind = filetypes.kind_of(path)
    if kind not in ("video", "image"):
        return None
    st = os.stat(winfs.long_path(path))
    if kind == "image":
        f = similar.image_features(path)
    else:
        if not similar.ffmpeg_available():
            return None
        f = similar.video_probe(path)
        if f:
            if cancel():
                raise Cancelled()
            f = similar.video_frames(path, f)
    if not f or not f.informative():
        return None
    try:
        rows = features.near(f)
    except sqlite3.Error:
        return None
    matches = []
    me = winfs.norm(path)
    for key, size, mtime, other in rows:
        if key == me:
            continue
        ok, m = similar.is_match(f, other, threshold)
        if not ok:
            continue
        try:
            cst = os.stat(winfs.long_path(key))
        except OSError:
            continue
        if cst.st_size != size or abs(cst.st_mtime - mtime) > 1e-6:
            continue  # 계산한 뒤에 바뀐 파일
        matches.append((_display_path(key), size, m.score))
    if not matches:
        return None
    matches.sort(key=lambda x: -x[2])
    desc = f.describe()
    return Finding("similar", path, st.st_size, matches[:5],
                   detail=f"비슷한 {'영상' if kind == 'video' else '이미지'}" + (f" ({desc})" if desc else ""))
