"""완전 중복(바이트까지 같은 파일) 찾기.

크기가 같은 파일끼리 → 부분 해시가 같은 파일끼리 → 전체 해시가 같은 파일끼리 묶는다.
"""

from __future__ import annotations

import threading
from collections import defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from typing import Callable

from bangju.core import hashing, keeper
from bangju.core.scanner import Cancelled, FileEntry

ProgressFn = Callable[[str, int, int], None]  # (단계, 완료, 전체)


@dataclass
class DuplicateGroup:
    gid: int
    size: int
    digest: str
    files: list[FileEntry]
    keeper: int = 0
    keep_reason: str = ""
    # 비슷한 파일 그룹(similar)일 때만 쓰는 값
    kind: str = "exact"  # exact | similar
    sims: dict[str, float] = field(default_factory=dict)  # 경로 → 남길 파일과 유사도 (0~1)
    reps: dict[str, str] = field(default_factory=dict)  # 경로 → 대표 경로 (내용이 똑같은 파일끼리 같은 대표)
    features: dict = field(default_factory=dict)  # 대표 경로 → similar.MediaFeatures
    audio: dict = field(default_factory=dict)  # 1.1: 경로 → audiocheck.AudioInfo (비슷한 영상만)
    fine: dict = field(default_factory=dict)  # 1.1.11: 경로 → audiofine.FineResult (소리를 끝까지 맞댄 결과)
    split_from: int = 0  # 1.1.11: 같은 녹음끼리 나눈 묶음이면 나뉜 수
    fine_checked: bool = False  # 1.1.12: 소리 정밀 검사를 끝까지 마친 묶음

    @property
    def reclaimable(self) -> int:
        return sum(f.size for i, f in enumerate(self.files) if i != self.keeper)

    def same_as_keeper(self, path: str) -> bool:
        """남길 파일과 바이트까지 같은 파일인지."""
        if self.kind == "exact":
            return True
        k = self.files[self.keeper].path
        return self.reps.get(path, path) == self.reps.get(k, k)

    def feature(self, path: str):
        return self.features.get(self.reps.get(path, path))


@dataclass
class DupResult:
    groups: list[DuplicateGroup] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    hardlinks_merged: int = 0
    stopped: bool = False  # 1.1: 중간에 멈춰서 확인한 파일까지만 묶었음
    cached: int = 0  # 저장된 검사 정보를 그대로 쓴 파일 수


def _run_parallel(items, fn, workers, cancel, on_tick=None):
    """fn(item)을 병렬로 돌리고 (item, 결과 또는 예외)를 차례로 돌려준다."""
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        pending = {}
        it = iter(items)
        limit = max(1, workers) * 4

        def fill():
            while len(pending) < limit:
                try:
                    item = next(it)
                except StopIteration:
                    return
                pending[pool.submit(fn, item)] = item

        fill()
        while pending:
            if cancel():
                for fut in pending:
                    fut.cancel()
                raise Cancelled()
            done, _ = wait(list(pending), timeout=0.25, return_when=FIRST_COMPLETED)
            if on_tick:
                on_tick()
            for fut in done:
                item = pending.pop(fut)
                try:
                    yield item, fut.result(), None
                except Cancelled:
                    raise
                except Exception as e:  # noqa: BLE001 - 파일 하나 실패는 기록만 하고 계속
                    yield item, None, e
            fill()


def find_exact_duplicates(
    entries: list[FileEntry],
    cache: hashing.HashCache | None,
    workers: int = 2,
    preferred: list[str] | None = None,
    progress: ProgressFn | None = None,
    cancel: Callable[[], bool] = lambda: False,
    current: Callable[[str], None] | None = None,
    partial_ok: bool = False,
) -> DupResult:
    """partial_ok=True면 멈춰도(cancel) 예외를 내지 않고, 그때까지 내용을 확인한 파일끼리만 묶어 돌려준다(1.1).
    current(경로): 지금 읽는 파일 (화면에 보여 주기용)."""
    result = DupResult()
    preferred = preferred or []

    def tracked(fn):
        if current is None:
            return fn

        def run(x):
            current(x.path)
            return fn(x)
        return run

    # 1) 크기가 같은 파일끼리
    by_size: dict[int, list[FileEntry]] = defaultdict(list)
    for e in entries:
        by_size[e.size].append(e)
    candidates = [e for group in by_size.values() if len(group) > 1 for e in group]

    # 하드링크(같은 파일을 가리키는 두 경로)는 하나로 친다
    seen_ids: dict[tuple[int, int], FileEntry] = {}
    unique: list[FileEntry] = []
    for e in candidates:
        ident = hashing.file_identity(e.path)
        if ident and ident in seen_ids:
            result.hardlinks_merged += 1
            continue
        if ident:
            seen_ids[ident] = e
        unique.append(e)

    # 2) 부분 해시
    partial: dict[str, str] = {}
    todo = []
    for e in unique:
        cached_p, _ = cache.get(e.path, e.size, e.mtime) if cache else (None, None)
        if cached_p:
            partial[e.path] = cached_p
        else:
            todo.append(e)
    total = len(unique)
    done_count = total - len(todo)
    result.cached = done_count
    if progress:
        progress("partial", done_count, total)
    try:
        for e, digest, err in _run_parallel(
            todo, tracked(lambda x: hashing.partial_hash(x.path, x.size)), workers, cancel
        ):
            done_count += 1
            if err:
                result.errors.append(f"읽을 수 없음: {e.path} ({err})")
            else:
                partial[e.path] = digest
                if cache:
                    cache.put(e.path, e.size, e.mtime, partial=digest)
            if progress and (done_count % 20 == 0 or done_count == total):
                progress("partial", done_count, total)
    except Cancelled:
        if not partial_ok:
            raise
        result.stopped = True
    finally:
        if cache:
            cache.commit()

    by_partial: dict[tuple[int, str], list[FileEntry]] = defaultdict(list)
    for e in unique:
        if e.path in partial:
            by_partial[(e.size, partial[e.path])].append(e)
    stage2 = [g for g in by_partial.values() if len(g) > 1]

    # 3) 전체 해시 (3MB 이하는 부분 해시가 곧 전체 해시)
    full: dict[str, str] = {}
    todo = []
    for group in stage2:
        for e in group:
            if e.size <= hashing.SMALL_LIMIT:
                full[e.path] = "p:" + partial[e.path]
                continue
            _, cached_f = cache.get(e.path, e.size, e.mtime) if cache else (None, None)
            if cached_f:
                full[e.path] = cached_f
            else:
                todo.append(e)
    total_bytes = sum(e.size for e in todo)
    lock = threading.Lock()
    counter = [0]

    def add_bytes(n):
        with lock:
            counter[0] += n

    def tick():
        if progress:
            progress("full", counter[0], total_bytes)

    tick()
    if result.stopped:
        todo = []  # 이미 멈췄으면 더 읽지 않고, 저장된 것·작은 파일만으로 묶는다
    try:
        for e, digest, err in _run_parallel(
            todo, tracked(lambda x: hashing.full_hash(x.path, add_bytes, cancel)), workers, cancel, tick
        ):
            if err:
                if isinstance(err, Cancelled):
                    continue
                result.errors.append(f"읽을 수 없음: {e.path} ({err})")
            else:
                full[e.path] = digest
                if cache:
                    cache.put(e.path, e.size, e.mtime, full=digest)
    except Cancelled:
        if not partial_ok:
            raise
        result.stopped = True
    finally:
        if cache:
            cache.commit()
    tick()

    # 4) 그룹 만들기
    by_full: dict[tuple[int, str], list[FileEntry]] = defaultdict(list)
    for group in stage2:
        for e in group:
            if e.path in full:
                by_full[(e.size, full[e.path])].append(e)
    groups = [g for g in by_full.items() if len(g[1]) > 1]
    groups.sort(key=lambda kv: kv[0][0] * (len(kv[1]) - 1), reverse=True)
    for i, ((size, digest), files) in enumerate(groups, start=1):
        files = sorted(files, key=lambda f: f.path.lower())
        k, reason = keeper.choose_keeper(files, preferred)
        result.groups.append(DuplicateGroup(i, size, digest, files, k, reason))
    return result
