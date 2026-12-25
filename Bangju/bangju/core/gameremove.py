"""게임 지우기 (1.9.0에 화면에서 떼어 냄) — 세이브 백업 → 게임 폴더·바로가기를 보관함으로. 영구 삭제는 하지 않는다.

방주 창 [게임 관리]의 지우기와 모아의 '컴퓨터에서 지우기'(계산대 games.remove)가 같은 이 함수를 쓴다.
모두 보관함으로 옮기는 일이라 [기록]에서 되돌린다. 게임 폴더 밖(AppData)의 세이브는 백업만 하고 그대로 둔다.
"""

from __future__ import annotations

import os
from typing import Callable, Iterable

from bangju.core import gamelib, programs, winfs
from bangju.core.journal import MoveItem


def remove_game(g: gamelib.Game, open_journal: Callable, backup_dir: str | None, shortcuts: Iterable[str],
                extra: Iterable[str] = ()) -> dict:
    """{"zip": 세이브 백업, "saves": 파일 수, "res": OpResult, "batch": 작업 번호}. extra: 같이 옮길 파일(압축본)."""
    out: dict = {"zip": None, "saves": 0, "res": None, "batch": None}
    if backup_dir:
        out["zip"], out["saves"] = gamelib.backup_saves(g, backup_dir)
    items = [MoveItem(g.path, g.size, "", f"게임 지우기 · {g.engine}")]
    items += [MoveItem(p, os.path.getsize(p), "", f"게임 바로가기 · {g.name}") for p in shortcuts if os.path.exists(p)]
    items += _archive_items(extra, g.name)
    j = open_journal()
    try:
        out["batch"], out["res"] = j.move_files("games", f"게임 지우기: {g.name}", items)
    finally:
        j.close()
    return out


def _archive_items(paths: Iterable[str], name: str) -> list[MoveItem]:
    return [MoveItem(p, os.path.getsize(winfs.long_path(p)), "", f"게임 압축본 · {name}") for p in paths
            if os.path.isfile(winfs.long_path(p))]


def remove_archive(archive: str, info: str, name: str, open_journal: Callable, shortcuts: Iterable[str] = ()) -> dict:
    """📦 압축 보관한 게임(폴더는 이미 없음): 압축본과 정보 파일을 보관함으로."""
    items = _archive_items([archive, info], name)
    items += [MoveItem(p, os.path.getsize(p), "", f"게임 바로가기 · {name}") for p in shortcuts if os.path.exists(p)]
    j = open_journal()
    try:
        batch, res = j.move_files("games", f"게임 지우기: {name} (압축본)", items)
    finally:
        j.close()
    return {"zip": None, "saves": 0, "res": res, "batch": batch}


def installed_program(path: str, items: Iterable[programs.Program], other_games: Iterable[str] = ()):
    """이 게임 폴더를 설치한 프로그램(설치 목록) — 있으면 폴더만 옮기지 말고 제거 프로그램으로 지워야 한다.

    설치 폴더가 게임 폴더보다 위일 때는, 그 안에 다른 게임도 들어 있으면 게임이 아니라 런처·묶음이라서 뺀다."""
    others = [o for o in other_games if o and not winfs.is_under(o, path)]
    best, depth = None, 0
    for p in items:
        if p.hidden:
            continue
        d = programs.install_dir_listed(p)
        if not d:
            continue
        inside = winfs.is_under(d, path)
        if not inside and (not winfs.is_under(path, d) or any(winfs.is_under(o, d) for o in others)):
            continue
        n = len(winfs.norm(d))
        if n > depth:
            best, depth = p, n
    return best


def shortcut_dirs() -> list[str]:
    """바로가기를 찾아볼 곳: 내 바탕화면·내 시작 메뉴 (방주 창 [게임 관리]와 같은 두 곳)."""
    env = programs.Env.current()
    return [d for d in (env.desktops[:1] + env.start_menus[:1]) if d]
