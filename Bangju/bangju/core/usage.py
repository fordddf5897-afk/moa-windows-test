"""용량 보기: 폴더를 한 번 훑어서 폴더·파일별 용량과 종류별 구성을 계산하고 저장한다.

- 보기만 한다. 파일을 옮기거나 지우지 않는다. (1.11.0: 고른 것을 보관함으로 옮기는 일은 usagehold.py)
- 결과는 폴더마다 SQLite 파일(usage/<키>.db)에 저장해 두고, 다시 열면 바로 읽는다.
- 깊이 우선으로 훑으면서 파일에 번호를 매기므로, 한 폴더 아래(하위 폴더 포함) 파일들의
  번호가 연속된다. 그래서 '이 폴더 아래 가장 큰 파일'을 번호 범위로 바로 찾을 수 있다.
- OneDrive 온라인 전용 파일은 디스크를 쓰지 않으므로 용량에서 빼고 따로 센다.
- 바로가기 폴더(정션·심볼릭 링크)는 두 번 세지 않도록 따라가지 않는다.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from dataclasses import dataclass, field
from typing import Callable

import xxhash

from bangju.core import filetypes, fmt, games, winfs
from bangju.core.scanner import Cancelled
from bangju.paths import app_data_dir

KINDS = ["video", "image", "audio", "archive", "document", "program", "game", "other"]
KIND_LABEL = {**filetypes.LABEL, "game": "게임"}

SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE dirs (
    id INTEGER PRIMARY KEY, parent INTEGER, name TEXT, path TEXT,
    size INTEGER, files INTEGER, subdirs INTEGER, dirs_total INTEGER,
    own_size INTEGER, own_files INTEGER, kinds TEXT, engine TEXT, mtime REAL,
    flo INTEGER, fhi INTEGER, err TEXT
);
CREATE INDEX dirs_parent ON dirs(parent);
CREATE TABLE files (id INTEGER PRIMARY KEY, dir INTEGER, name TEXT, size INTEGER, kind TEXT, mtime REAL);
CREATE INDEX files_dir ON files(dir);
"""


def results_dir():
    d = app_data_dir() / "usage"
    d.mkdir(exist_ok=True)
    return d


def db_path_for(root: str) -> str:
    key = xxhash.xxh3_64_hexdigest(winfs.norm(root).encode("utf-8"))
    return str(results_dir() / f"{key}.db")


@dataclass
class ScanProgress:
    dirs: int = 0
    files: int = 0
    bytes: int = 0
    current: str = ""
    top_done: int = 0  # 다 훑은 맨 위 폴더 수 (전체 크기를 모를 때 진행률로 쓴다)
    top_total: int = 0
    note: str = ""  # 1.1.10: 지금 하는 일 (예: Everything에서 목록 받는 중)


class _Acc:
    """훑는 중인 폴더 하나의 합계 (하위 폴더까지 다 끝나면 저장하고 위 폴더에 더한다)."""

    __slots__ = (
        "id", "parent", "name", "path", "size", "files", "subdirs", "dirs_total", "own_size",
        "own_files", "kinds", "engine", "mtime", "flo", "err", "depth",
    )

    def __init__(self, id_, parent, name, path, flo):
        self.id, self.parent, self.name, self.path, self.flo = id_, parent, name, path, flo
        self.depth = 0 if parent is None else parent.depth + 1
        self.size = self.files = self.subdirs = self.dirs_total = self.own_size = self.own_files = 0
        self.kinds: dict[str, list[int]] = {}
        self.engine = None
        self.mtime = 0.0
        self.err = None


def _list_disk(path: str):
    """폴더 하나를 디스크에서 읽는다 → (하위 폴더 이름들, [(이름, 크기, 수정 시각, 온라인 전용)], 못 읽은 수)."""
    with os.scandir(winfs.long_path(path)) as it:
        entries = list(it)
    subdirs: list[str] = []
    files: list[tuple] = []
    errors = 0
    for e in entries:
        try:
            if winfs.is_link_or_junction(e):
                continue
            if e.is_dir(follow_symlinks=False):
                subdirs.append(e.name)
                continue
            st = e.stat(follow_symlinks=False)
        except OSError:
            errors += 1
            continue
        if winfs.is_regular(st):
            files.append((e.name, st.st_size, st.st_mtime, winfs.is_cloud_only(st)))
    return subdirs, files, errors


# ---------- 1.1.10: Everything으로 빠르게 ----------
FILE_ATTRIBUTE_REPARSE_POINT = 0x400
EVERYTHING_PAGE = 100_000


class EverythingListing:
    """Everything이 이미 갖고 있는 파일 목록으로 폴더마다 무엇이 있는지 바로 답한다 (디스크를 훑지 않음)."""

    def __init__(self, root: str):
        self.root = root
        self.items: dict[str, tuple[list[str], list[tuple]]] = {}
        self.total = 0
        self.seconds = 0.0

    def add(self, folder: str, name: str, is_folder: bool, size, mtime, attrs) -> None:
        subdirs, files = self.items.setdefault(self.key(folder), ([], []))
        if attrs is not None and attrs & FILE_ATTRIBUTE_REPARSE_POINT:
            return  # 바로가기 폴더(정션·심볼릭 링크)는 두 번 세지 않게 뺀다 (디스크로 셀 때와 같게)
        if is_folder:
            subdirs.append(name)
        else:
            cloud = bool(attrs and attrs & winfs._CLOUD_ONLY)
            files.append((name, size or 0, mtime or 0.0, cloud))

    @staticmethod
    def key(folder: str) -> str:
        return folder.rstrip("\\/").lower()  # 'C:\\' 와 Everything이 주는 'C:'를 같게

    def __call__(self, path: str):
        subdirs, files = self.items.get(self.key(path), ([], []))
        return subdirs, files, 0

    def names_in(self, path: str) -> set[str]:
        subdirs, files = self.items.get(self.key(path), ([], []))
        return {n.lower() for n in subdirs} | {f[0].lower() for f in files}


def everything_listing(root: str, progress: Callable[[ScanProgress], None] | None = None,
                       cancel: Callable[[], bool] = lambda: False) -> EverythingListing | None:
    """Everything이 켜져 있고 root를 색인하고 있으면 root 아래 전체 목록을 받는다. 못 쓰면 None.

    Everything이 일부 폴더를 빼고 색인하도록 설정됐을 수 있어서, root와 그 바로 아래 폴더들의 내용을
    디스크와 견주어 다르면 쓰지 않는다 (그때는 예전처럼 디스크를 훑는다)."""
    if os.name != "nt":
        return None
    from bangju.core import everything as ev

    try:
        if not ev.is_running() or not ev.is_db_loaded():
            return None
    except Exception:  # noqa: BLE001
        return None
    start = time.monotonic()
    base = root.rstrip("\\/")
    search = f'"{base}\\"'
    lst = EverythingListing(root)
    req = ev.REQ_NAME | ev.REQ_PATH | ev.REQ_SIZE | ev.REQ_DATE_MODIFIED | ev.REQ_ATTRIBUTES
    offset, total = 0, None
    prog = ScanProgress()
    try:
        while total is None or offset < total:
            if cancel():
                raise Cancelled()
            ans = ev.query(search, max_results=EVERYTHING_PAGE, flags=ev.MATCH_PATH, sort=ev.SORT_PATH_ASC,
                           timeout=60.0, offset=offset, request=req)
            total = ans.total
            if not ans.hits:
                break
            prefix = base.lower() + "\\"
            for h in ans.hits:
                if (h.folder.lower() + "\\").startswith(prefix):
                    lst.add(h.folder, h.name, h.is_folder, h.size, h.mtime, h.attrs)
            offset += len(ans.hits)
            if progress:
                prog.note = f"Everything에서 파일 목록을 받는 중… {offset:,} / {total:,}"
                progress(prog)
    except ev.EverythingError:
        return None
    if not total:
        return None  # 색인하지 않는 드라이브(USB·네트워크 등)이거나 빈 폴더 → 디스크로
    lst.total = total
    # 디스크와 견주기: root와 바로 아래 폴더들
    checks = [root] + [os.path.join(root, d) for d in lst(root)[0]][:60]
    for folder in checks:
        try:
            subdirs, files, _e = _list_disk(folder)
        except OSError:
            continue
        disk = {n.lower() for n in subdirs} | {f[0].lower() for f in files}
        missing = disk - lst.names_in(folder)
        if len(missing) > max(3, len(disk) // 50):
            return None
    lst.seconds = time.monotonic() - start
    return lst


def scan(
    root: str,
    db_path: str,
    progress: Callable[[ScanProgress], None] | None = None,
    cancel: Callable[[], bool] = lambda: False,
    use_everything: bool = True,
) -> dict:
    """root 아래를 훑어 db_path에 저장한다. 다 끝나야 db_path가 생긴다 (중간에 멈추면 이전 결과 유지).

    1.1.10: Everything이 켜져 있으면 Everything이 가진 목록으로 센다 (디스크를 훑는 것보다 훨씬 빠르다)."""
    root = os.path.abspath(root)
    listing = everything_listing(root, progress, cancel) if use_everything else None
    lister = listing or _list_disk
    tmp = db_path + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    conn = sqlite3.connect(tmp)
    conn.executescript("PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;" + SCHEMA)
    started = time.time()
    prog = ScanProgress()
    last_emit = 0.0
    next_dir = 1
    next_file = 1
    errors = 0
    cloud_files = 0
    cloud_bytes = 0
    pending_files: list[tuple] = []
    pending_dirs: list[tuple] = []

    def flush():
        if pending_files:
            conn.executemany("INSERT INTO files VALUES (?,?,?,?,?,?)", pending_files)
            pending_files.clear()
        if pending_dirs:
            conn.executemany("INSERT INTO dirs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", pending_dirs)
            pending_dirs.clear()

    root_name = root if os.path.dirname(root) == root else os.path.basename(root)
    stack: list[tuple] = [("enter", root, root_name, None, False)]
    try:
        while stack:
            op = stack.pop()
            if op[0] == "exit":
                a: _Acc = op[1]
                pending_dirs.append((
                    a.id, a.parent.id if a.parent else None, a.name, a.path, a.size, a.files,
                    a.subdirs, a.dirs_total, a.own_size, a.own_files,
                    json.dumps(a.kinds, separators=(",", ":")), a.engine, a.mtime,
                    a.flo, next_file - 1, a.err,
                ))
                p = a.parent
                if p is not None:
                    p.size += a.size
                    p.files += a.files
                    p.dirs_total += a.dirs_total + 1
                    if a.mtime > p.mtime:
                        p.mtime = a.mtime
                    for k, (b, c) in a.kinds.items():
                        slot = p.kinds.setdefault(k, [0, 0])
                        slot[0] += b
                        slot[1] += c
                prog.dirs += 1
                if a.depth == 1:
                    prog.top_done += 1
                continue

            if cancel():
                raise Cancelled()
            _, path, name, parent, in_game = op
            a = _Acc(next_dir, parent, name, path, next_file)
            next_dir += 1
            try:
                subdirs, files, errs = lister(path)
            except OSError as e:
                a.err = f"읽을 수 없음 ({e.strerror or e})"
                errors += 1
                stack.append(("exit", a))
                continue
            errors += errs
            if not in_game:
                a.engine = games.detect_engine(path, {f[0].lower() for f in files}, {d.lower() for d in subdirs})
            game = in_game or a.engine is not None

            for fname, size, mtime, cloud in files:
                if cloud:
                    cloud_files += 1
                    cloud_bytes += size
                    continue
                kind = "game" if game else filetypes.kind_of(fname)
                pending_files.append((next_file, a.id, fname, size, kind, mtime))
                next_file += 1
                a.own_files += 1
                a.own_size += size
                slot = a.kinds.setdefault(kind, [0, 0])
                slot[0] += size
                slot[1] += 1
                if mtime > a.mtime:
                    a.mtime = mtime
            a.size, a.files = a.own_size, a.own_files
            a.subdirs = len(subdirs)
            if a.depth == 0:
                prog.top_total = len(subdirs)
            prog.files += a.own_files
            prog.bytes += a.own_size

            stack.append(("exit", a))
            for sub in sorted(subdirs, key=str.lower, reverse=True):
                stack.append(("enter", os.path.join(path, sub), sub, a, game))

            if len(pending_files) > 20000:
                flush()
            now = time.time()
            if progress and now - last_emit > 0.25:
                last_emit = now
                prog.current = path
                progress(prog)
        flush()
        meta = {
            "root": root,
            "scanned_at": started,
            "seconds": round(time.time() - started + (listing.seconds if listing else 0.0), 1),
            "errors": errors,
            "cloud_files": cloud_files,
            "cloud_bytes": cloud_bytes,
            "engine": "everything" if listing else "disk",  # 1.1.10
        }
        conn.executemany("INSERT INTO meta VALUES (?,?)", [(k, json.dumps(v)) for k, v in meta.items()])
        conn.commit()
        conn.close()
        # 이전 결과 파일을 다른 곳에서 잠깐 열고 있으면 윈도우에서 바꿔치기가 실패할 수 있어 몇 번 다시 시도한다
        for attempt in range(10):
            try:
                os.replace(tmp, db_path)
                break
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(0.3)
        if progress:
            prog.current = ""
            progress(prog)
        return meta
    except BaseException:
        conn.close()
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


# ---------- 저장된 결과 읽기 ----------

@dataclass
class DirInfo:
    id: int
    parent: int | None
    name: str
    path: str
    size: int
    files: int
    subdirs: int
    dirs_total: int
    own_size: int
    own_files: int
    kinds: dict[str, list[int]]
    engine: str | None
    mtime: float
    flo: int
    fhi: int
    err: str | None

    @property
    def is_leaf(self) -> bool:
        return self.subdirs == 0


@dataclass
class FileInfo:
    id: int
    dir: int
    name: str
    size: int
    kind: str
    mtime: float
    path: str = ""


@dataclass
class Children:
    dirs: list[DirInfo] = field(default_factory=list)
    files: list[FileInfo] = field(default_factory=list)
    hidden_count: int = 0
    hidden_size: int = 0


_DIR_COLS = "id, parent, name, path, size, files, subdirs, dirs_total, own_size, own_files, kinds, engine, mtime, flo, fhi, err"


def _dir(row) -> DirInfo:
    r = list(row)
    r[10] = json.loads(r[10] or "{}")
    return DirInfo(*r)


class UsageDB:
    def __init__(self, db_path: str):
        self.path = db_path
        self.conn = sqlite3.connect(db_path, check_same_thread=False, timeout=10)
        self.meta = {k: json.loads(v) for k, v in self.conn.execute("SELECT key, value FROM meta")}

    def close(self):
        self.conn.close()

    def root(self) -> DirInfo:
        return _dir(self.conn.execute(f"SELECT {_DIR_COLS} FROM dirs WHERE parent IS NULL").fetchone())

    def dir(self, dir_id: int) -> DirInfo:
        return _dir(self.conn.execute(f"SELECT {_DIR_COLS} FROM dirs WHERE id=?", (dir_id,)).fetchone())

    @property
    def stamp(self) -> str:
        """1.10.0: 이 계산 결과의 표. 다시 계산하면 폴더 번호가 달라지므로, 번호로 물을 때 같은 결과인지 견준다."""
        return f"{float(self.meta.get('scanned_at') or 0):.3f}"

    def trail(self, d: DirInfo) -> list[DirInfo]:
        """1.10.0: 맨 위 폴더부터 d까지 (경로 줄)."""
        out = [d]
        while out[0].parent is not None:
            out.insert(0, self.dir(out[0].parent))
        return out

    def find_dir(self, path: str) -> DirInfo:
        """1.10.0: 경로로 폴더 찾기. 없으면(그 사이 지웠거나 옮겼으면) 남아 있는 가장 가까운 위 폴더."""
        d = self.root()
        base, want = winfs.norm(d.path), winfs.norm(path)
        if want == base or not want.startswith(base.rstrip("\\/") + os.sep):
            return d
        for part in want[len(base.rstrip("\\/")):].strip("\\/").split(os.sep):
            row = next((r for r in self.conn.execute("SELECT id, name FROM dirs WHERE parent=?", (d.id,))
                        if os.path.normcase(r[1]) == part), None)
            if row is None:
                break
            d = self.dir(row[0])
        return d

    def find(self, path: str) -> DirInfo | FileInfo | None:
        """1.11.0: 경로가 꼭 맞는 폴더나 파일 (결과에 없으면 None)."""
        d = self.find_dir(path)
        want = winfs.norm(path)
        if winfs.norm(d.path) == want:
            return d
        if winfs.norm(os.path.dirname(os.path.abspath(path))) != winfs.norm(d.path):
            return None
        cols = "SELECT id, dir, name, size, kind, mtime FROM files WHERE dir=?"
        row = self.conn.execute(cols + " AND name=?", (d.id, os.path.basename(path))).fetchone()
        if row is None:
            name = os.path.basename(want)
            row = next((r for r in self.conn.execute(cols, (d.id,)) if os.path.normcase(r[2]) == name), None)
        return FileInfo(*row, path=os.path.join(d.path, row[2])) if row else None

    def find_id(self, kind: str, id_: int):
        """번호로 다시 읽기 (그 사이 뺐으면 None)."""
        if kind == "dir":
            row = self.conn.execute(f"SELECT {_DIR_COLS} FROM dirs WHERE id=?", (id_,)).fetchone()
            return _dir(row) if row else None
        return self.conn.execute("SELECT id FROM files WHERE id=?", (id_,)).fetchone()

    def reload_meta(self) -> None:
        self.meta = {k: json.loads(v) for k, v in self.conn.execute("SELECT key, value FROM meta")}

    def remove(self, paths: list[str]) -> int:
        """1.11.0: 보관함으로 옮긴 것을 저장해 둔 결과에서 빼고, 위 폴더들의 합계도 줄인다 (디스크는 건드리지 않는다).
        번호는 그대로라 stamp 도 그대로다."""
        n = held = 0
        with self.conn:
            for p in paths:
                x = self.find(p)
                if x is None or (isinstance(x, DirInfo) and x.parent is None):
                    continue
                if isinstance(x, DirInfo):
                    self.conn.execute("DELETE FROM files WHERE id BETWEEN ? AND ?", (x.flo, x.fhi))
                    self.conn.execute(
                        "WITH RECURSIVE t(id) AS (SELECT ? UNION ALL SELECT d.id FROM dirs d JOIN t ON d.parent = t.id)"
                        " DELETE FROM dirs WHERE id IN (SELECT id FROM t)", (x.id,))
                    up, files, dirs, kinds = x.parent, x.files, x.dirs_total + 1, x.kinds
                else:
                    self.conn.execute("DELETE FROM files WHERE id=?", (x.id,))
                    up, files, dirs, kinds = x.dir, 1, 0, {x.kind: [x.size, 1]}
                for i, a in enumerate(reversed(self.trail(self.dir(up)))):
                    k = {name: [b - kinds.get(name, [0, 0])[0], c - kinds.get(name, [0, 0])[1]]
                         for name, (b, c) in a.kinds.items()}
                    own = i == 0 and isinstance(x, FileInfo)
                    self.conn.execute(
                        "UPDATE dirs SET size=size-?, files=files-?, dirs_total=dirs_total-?, subdirs=subdirs-?,"
                        " own_size=own_size-?, own_files=own_files-?, kinds=? WHERE id=?",
                        (x.size, files, dirs, 1 if i == 0 and not own else 0, x.size if own else 0, 1 if own else 0,
                         json.dumps({n_: v for n_, v in k.items() if v[1] > 0}, separators=(",", ":")), a.id))
                n += 1
                held += x.size
            if n:
                self.meta["held_count"] = int(self.meta.get("held_count") or 0) + n
                self.meta["held_bytes"] = int(self.meta.get("held_bytes") or 0) + held
                for key in ("held_count", "held_bytes"):
                    self.conn.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, json.dumps(self.meta[key])))
        return n

    def children(self, d: DirInfo, limit: int = 300) -> Children:
        """하위 폴더와 파일을 큰 순서로. limit을 넘는 작은 항목은 개수·용량만 센다."""
        dirs = [_dir(r) for r in self.conn.execute(
            f"SELECT {_DIR_COLS} FROM dirs WHERE parent=? ORDER BY size DESC", (d.id,))]
        files = [FileInfo(*r, path=os.path.join(d.path, r[2])) for r in self.conn.execute(
            "SELECT id, dir, name, size, kind, mtime FROM files WHERE dir=? ORDER BY size DESC LIMIT ?",
            (d.id, limit))]
        items = sorted([(x.size, 0, x) for x in dirs] + [(x.size, 1, x) for x in files],
                       key=lambda t: (-t[0], t[1]))
        shown = items[:limit]
        out = Children()
        out.dirs = [x for _s, t, x in shown if t == 0]
        out.files = [x for _s, t, x in shown if t == 1]
        shown_size = sum(s for s, _t, _x in shown)
        shown_count = len(shown)
        total_count = len(dirs) + d.own_files
        out.hidden_count = max(0, total_count - shown_count)
        out.hidden_size = max(0, d.size - shown_size)
        return out

    def own_files(self, d: DirInfo, limit: int = 1000) -> list[FileInfo]:
        return [FileInfo(*r, path=os.path.join(d.path, r[2])) for r in self.conn.execute(
            "SELECT id, dir, name, size, kind, mtime FROM files WHERE dir=? ORDER BY size DESC LIMIT ?",
            (d.id, limit))]

    def largest_files(self, d: DirInfo, limit: int = 10) -> list[FileInfo]:
        """d 아래(하위 폴더 포함) 가장 큰 파일. 파일 번호가 연속이라 범위로 찾는다."""
        rows = self.conn.execute(
            "SELECT f.id, f.dir, f.name, f.size, f.kind, f.mtime, d.path FROM files f"
            " JOIN dirs d ON d.id = f.dir WHERE f.id BETWEEN ? AND ? ORDER BY f.size DESC LIMIT ?",
            (d.flo, d.fhi, limit),
        )
        return [FileInfo(r[0], r[1], r[2], r[3], r[4], r[5], os.path.join(r[6], r[2])) for r in rows]


def progress_state(p: ScanProgress, estimate: int, elapsed: float) -> tuple[float | None, str]:
    """1.10.0: (얼마나 했는지 0~1 — 모르면 None, 상태 글). 방주 창과 모아가 같은 글을 보인다."""
    if p.note:  # Everything에서 목록 받는 중
        return None, p.note
    if estimate:
        frac = min(p.bytes / estimate, 0.99)
    elif p.top_total:
        frac = min(p.top_done / p.top_total, 0.99)
    else:
        frac = None
    parts = [] if frac is None else [f"약 {frac * 100:.0f}%"]
    parts.append(f"폴더 {p.dirs:,}개 · 파일 {p.files:,}개 · {fmt.size(p.bytes)} 셌어요")
    if frac and frac > 0.03 and elapsed > 3:
        left = elapsed * (1 - frac) / frac
        parts.append("곧 끝나요" if left < 60 else f"남은 시간 약 {round(left / 60)}분")
    return frac, " · ".join(parts)


def open_saved(root: str) -> UsageDB | None:
    path = db_path_for(root)
    if not os.path.exists(path):
        return None
    try:
        return UsageDB(path)
    except sqlite3.Error:
        return None
