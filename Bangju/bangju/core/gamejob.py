"""게임 관리 한 벌 (1.23.0): 방주 창 [게임 관리]와 모아 안의 [게임 관리](engine/menu/games)가 같이 쓴다.

- Compare       : 게임 찾기(full)로 비교한 것 — 압축파일 ↔ 풀린 폴더, 같은 게임 두 벌 — 에 번호를 붙인 표
- check_archives: 압축파일을 치우기 직전에 한 번 더 보기 (풀린 폴더가 그대로 있는지)
- other_side    : 같은 게임 두 벌에서 한쪽을 치우기 직전에 남는 쪽이 있는지
- trace_names   : 이 게임이 레지스트리에 남겼을 이름들
"""

from __future__ import annotations

import os
from datetime import datetime
from typing import Callable, Iterable

from bangju.core import gameinfo, gamelib, winfs
from bangju.core.journal import MoveItem
from bangju.core.scanner import Cancelled

RANK = {"full": 0, "almost": 1, "partial": 2, "none": 3}
STATUS_TEXT = {"full": "다 풀려 있음", "almost": "거의 다 풀림", "partial": "일부만 풀림", "none": "풀린 폴더 없음"}
ENCODING = {"cp932": "일본어(Shift-JIS)", "cp949": "한국어(CP949)"}


class Compare:
    """번호는 만든 때 그대로다. 그 뒤에 치운 것은 보여 줄 때 뺀다 (방주 창에서 치워도, [기록]에서 되돌려도 맞는다)."""

    def __init__(self, scan: str, result: gamelib.ScanResult):
        self.scan = scan
        self.when = datetime.now().isoformat(timespec="seconds")
        self.notes = list(result.notes)
        self.matches: list[gamelib.ArchiveMatch] = sorted(result.matches, key=lambda m: (RANK[m.status], -m.archive.size))
        self.pairs: list[gamelib.GamePair] = list(result.pairs)

    def archives(self) -> list[tuple[int, gamelib.ArchiveMatch]]:
        return [(n, m) for n, m in enumerate(self.matches) if os.path.isfile(winfs.long_path(m.archive.path))]

    def twins(self) -> list[tuple[int, gamelib.GamePair]]:
        return [(n, p) for n, p in enumerate(self.pairs) if os.path.isdir(p.a.path) and os.path.isdir(p.b.path)]

    def find(self, n: int) -> gamelib.ArchiveMatch | None:
        return self.matches[n] if 0 <= n < len(self.matches) else None


# ---------- 압축파일 ----------
def check_archives(picked: Iterable[gamelib.ArchiveMatch], cancel: Callable[[], bool] = lambda: False,
                   progress: Callable[[int], None] = lambda n: None,
                   blocked: Callable[[list[str]], dict[str, str]] = lambda _paths: {},
                   ) -> tuple[list[gamelib.ArchiveMatch], list[tuple[str, str]]]:
    """(옮길 것, [(경로, 그대로 두는 이유)]). 비교한 뒤에 압축파일이 바뀌었거나 풀린 폴더의 파일이 없어졌으면 옮기지 않는다
    — 압축파일이 마지막 하나일 수 있다. blocked: 옮기면 안 되는 곳 {경로: 이유} (core/usagehold 판단)."""
    picked = list(picked)
    bad = blocked([m.archive.path for m in picked]) if picked else {}
    maps: dict[str, dict[str, int]] = {}
    go, stay = [], []
    for i, m in enumerate(picked):
        if cancel():
            raise Cancelled()
        progress(i)
        path = m.archive.path
        why = bad.get(path, "")
        if not why:
            same = winfs.unchanged(path, m.archive.size, m.archive.mtime)
            why = "파일이 이미 없어요" if same is None else "" if same else "비교한 뒤에 압축파일이 바뀌어서 그대로 뒀어요"
        if not why and m.folder:
            why = _folder_changed(m, maps)
        if why:
            stay.append((path, why))
        else:
            go.append(m)
    return go, stay


def _folder_changed(m: gamelib.ArchiveMatch, maps: dict[str, dict[str, int]]) -> str:
    k = winfs.norm(m.folder)
    if not os.path.isdir(winfs.long_path(m.folder)):
        return "풀린 폴더가 없어져서 그대로 뒀어요"
    if k not in maps:
        maps[k] = gamelib.folder_map(m.folder)
    variants, note = gamelib.list_archive(m.archive.path)
    best = gamelib.best_in_folder(variants, maps[k], m.folder)
    if best is None:
        return note or "압축파일을 다시 읽지 못해서 그대로 뒀어요"
    now = gamelib.ArchiveMatch(m.archive, folder=m.folder, coverage=best[0], count_coverage=best[1])
    return "" if RANK[now.status] <= RANK[m.status] else "비교한 뒤에 풀린 폴더의 파일이 줄어서 그대로 뒀어요"


def archive_items(picked: Iterable[gamelib.ArchiveMatch]) -> list[MoveItem]:
    return [MoveItem(m.archive.path, m.archive.size, "",
                     f"이미 풀린 압축파일 · 풀린 폴더: {m.folder}" if m.folder else "압축파일 지우기") for m in picked]


# ---------- 같은 게임 두 벌 ----------
def other_side(path: str, keep: str, going: Iterable[str] = ()) -> str:
    """path 를 치워도 되는지 ("" = 됨). 남길 쪽(keep)이 그 자리에 게임으로 있어야 하고, 같이 치우는 것이 아니어야 한다."""
    k = winfs.norm(keep)
    if k == winfs.norm(path) or k in {winfs.norm(p) for p in going}:
        return "두 쪽을 모두 골라서 그대로 뒀어요. 한쪽만 골라 주세요"
    if not os.path.isdir(keep) or gamelib.game_at(keep) is None:
        return "남길 쪽 게임을 찾지 못해서 그대로 뒀어요"
    return ""


# ---------- 레지스트리 흔적 ----------
def trace_names(path: str, name: str, folder: str = "") -> tuple[list[str], list[str], list[str]]:
    """(이름들, 회사, 폴더): 지금 이름 · 폴더 이름 · 원래 제목."""
    info = gameinfo.view(gameinfo.load(), path) or {}
    clean = gameinfo.clean_title
    folder = folder or os.path.basename(path.rstrip("\\/"))
    return [info.get("title", "") or clean(name), name, clean(folder)], [info.get("maker", "")], [path]
