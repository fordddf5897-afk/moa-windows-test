"""폴더를 돌며 중복 검사 대상 파일을 모은다."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Callable

from bangju.core import appdirs, filetypes, games, winfs


class Cancelled(Exception):
    pass


@dataclass
class FileEntry:
    path: str
    size: int
    mtime: float
    ctime: float
    kind: str

    @property
    def name(self) -> str:
        return os.path.basename(self.path)

    @property
    def folder(self) -> str:
        return os.path.dirname(self.path)


@dataclass
class ScanOptions:
    roots: list[str]
    kinds: set[str] | None  # None = 모든 종류
    min_size: int
    excluded_folders: list[str] = field(default_factory=list)
    excluded_names: list[str] = field(default_factory=list)
    protected_folders: list[str] = field(default_factory=list)
    quarantine_name: str = "_정리대기"


@dataclass
class ScanStats:
    files_seen: int = 0
    files_matched: int = 0
    skipped_small: int = 0
    skipped_cloud: int = 0
    skipped_dirs: int = 0
    game_dirs: list[tuple[str, str]] = field(default_factory=list)  # (경로, 엔진)
    errors: list[str] = field(default_factory=list)


def _dedupe_roots(roots: list[str]) -> list[str]:
    """겹치는 폴더(D:\\ 와 D:\\영상)는 한 번만 훑는다."""
    cleaned = []
    for r in sorted({os.path.abspath(r) for r in roots if r}, key=lambda p: len(winfs.norm(p))):
        if not any(winfs.is_under(r, c) for c in cleaned):
            cleaned.append(r)
    return cleaned


def collect_files(
    opts: ScanOptions,
    cancel: Callable[[], bool] = lambda: False,
    progress: Callable[[int, str], None] | None = None,
) -> tuple[list[FileEntry], ScanStats]:
    stats = ScanStats()
    out: list[FileEntry] = []
    excluded_names = {n.casefold() for n in opts.excluded_names}
    excluded_names.add(opts.quarantine_name.casefold())
    visited: set[str] = set()

    stack = list(reversed(_dedupe_roots(opts.roots)))
    while stack:
        if cancel():
            raise Cancelled()
        d = stack.pop()
        key = winfs.norm(d)
        if key in visited:
            continue
        visited.add(key)
        if winfs.under_any(d, opts.protected_folders) or appdirs.is_self(d):
            stats.skipped_dirs += 1  # 보호 폴더와 방주 자신의 폴더
            continue
        if winfs.under_any(d, opts.excluded_folders):
            stats.skipped_dirs += 1
            continue
        try:
            with os.scandir(winfs.long_path(d)) as it:
                entries = list(it)
        except OSError as e:
            stats.errors.append(f"폴더를 열 수 없음: {d} ({e.strerror or e})")
            continue
        if progress:
            progress(stats.files_seen, d)  # 1.1: 지금 보는 폴더를 화면에 (받는 쪽에서 자주 안 그리게 거른다)

        files_lower = set()
        dirs_lower = set()
        for e in entries:
            try:
                if e.is_dir(follow_symlinks=False):
                    dirs_lower.add(e.name.lower())
                else:
                    files_lower.add(e.name.lower())
            except OSError:
                pass
        engine = games.detect_engine(d, files_lower, dirs_lower)
        if engine:
            stats.game_dirs.append((d, engine))
            continue

        subdirs = []
        for e in entries:
            # 윈도우의 긴 경로 접두어를 떼고 원래 경로로 다룬다
            path = os.path.join(d, e.name)
            try:
                if winfs.is_link_or_junction(e):
                    continue
                if e.is_dir(follow_symlinks=False):
                    if e.name.casefold() in excluded_names:
                        stats.skipped_dirs += 1
                        continue
                    subdirs.append(path)
                    continue
                st = e.stat(follow_symlinks=False)
            except OSError as err:
                stats.errors.append(f"읽을 수 없음: {path} ({err.strerror or err})")
                continue
            if not winfs.is_regular(st) or winfs.is_system(st):
                continue
            stats.files_seen += 1
            if progress and stats.files_seen % 500 == 0:
                progress(stats.files_seen, path)
            kind = filetypes.kind_of(path)
            if opts.kinds is not None and kind not in opts.kinds:
                continue
            if st.st_size < max(opts.min_size, 1):
                stats.skipped_small += 1
                continue
            if winfs.is_cloud_only(st):
                stats.skipped_cloud += 1
                continue
            out.append(FileEntry(path, st.st_size, st.st_mtime, winfs.creation_time(st), kind))
            stats.files_matched += 1
        stack.extend(reversed(sorted(subdirs)))

    if progress:
        progress(stats.files_seen, "")
    return out, stats
