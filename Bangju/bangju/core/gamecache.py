"""게임 목록 기억하기 (1.5.0) — %APPDATA%\\Bangju\\games_cache.json.

[게임 찾기](방주 창이든 모아 주문이든)가 끝나면 찾은 게임을 여기에 적는다. 모아 게임 탭은 이것(games.list)을 보고
엔진·세이브 위치·압축 보관 가능 여부를 보여 준다. 게임을 다시 훑지 않아도 되게(빠르게) 하려는 것이라,
실행 중인지·폴더가 아직 있는지는 games.list 를 부를 때마다 새로 본다.
"""

from __future__ import annotations

import threading
from datetime import datetime

from bangju.core import gamelib, gamemarks, gamesaves, jsonfile, winfs

VERSION = 1
_LOCK = threading.RLock()


def _path() -> str:
    from bangju.paths import app_data_dir

    return str(app_data_dir() / "games_cache.json")


def _when(ts: float) -> str | None:
    return datetime.fromtimestamp(ts).isoformat(timespec="seconds") if ts else None


def record(g: gamelib.Game, places: list[gamesaves.SavePlace], block: str | None) -> dict:
    return {
        "path": g.path, "name": g.name, "folder": g.folder_name, "engine": g.engine, "platform": g.platform,
        "exe": g.exe or "", "size": g.size, "files": g.files, "mtime": _when(g.mtime),
        "last_save": _when(g.last_save), "save_files": len(g.saves), "installer": g.installer or "",
        "steam_appid": g.steam_appid or "", "steam_managed": g.steam_managed,
        "saves": [p.as_dict() for p in places], "block": block or "",
    }


def build(games: list[gamelib.Game], cancel=lambda: False) -> list[dict]:
    """찾은 게임마다 세이브 위치·압축 보관이 안 되는 까닭(실행 중 빼고)을 붙인다."""
    from bangju.core import gamearchive

    idx = gamesaves.Index()
    out = []
    for g in games:
        if cancel():
            break
        try:
            places = gamesaves.save_places(g, idx)
        except OSError:
            places = []
        out.append(record(g, places, gamearchive.block_reason(g, check_running=False)))
    return out


def save(records: list[dict], roots: list[str], unsure: list[dict] | None = None, scanned: str | None = None) -> None:
    data = {"version": VERSION, "scanned": scanned or datetime.now().isoformat(timespec="seconds"), "roots": roots,
            "games": records, "unsure": unsure if unsure is not None else load().get("unsure", [])}
    with _LOCK:
        jsonfile.write(_path(), data)


def save_merged(records: list[dict], roots: list[str], unsure: list[dict] | None = None) -> None:
    """이번에 찾은 폴더(roots) 안의 게임은 새 결과로 바꾸고, 그 밖의 게임(다른 곳에서 찾은 것)은 남긴다.
    방주 창은 방주 게임 폴더만, 모아는 모아의 게임 폴더까지 찾으니 서로 지우지 않게."""
    with _LOCK:
        old = load(strict=True)
        keep = [r for r in old["games"] if not winfs.under_any(r.get("path", ""), roots)]
        seen, all_roots = set(), []
        for r in list(old.get("roots", [])) + list(roots):
            k = winfs.norm(r)
            if k not in seen:
                seen.add(k)
                all_roots.append(r)
        have = {winfs.norm(r.get("path", "")) for r in records}  # 손으로 넣은 폴더는 roots 밖일 수도 있다
        keep = [r for r in keep if winfs.norm(r.get("path", "")) not in have]
        # 1.7.0: 이번에 안 본 곳의 게임도 지금 규칙으로 다시 본다. 1.5.1에서 도구를 빼는 규칙을 넣었지만,
        # 게임 폴더 목록에서 빠진 드라이브에 적혀 있던 도구(ffmpeg 등)는 다시 찾지 않아서 계속 남아 있었다.
        marks = gamemarks.load()
        yes, no = ({winfs.norm(p) for p in marks[k]} for k in ("yes", "no"))
        unsure, still = list(unsure or []), []
        for r in keep:
            k = winfs.norm(r.get("path", ""))
            if k in no:
                continue
            why, exe = ("", "") if k in yes else gamelib.why_not_game(
                r.get("path", ""), next((x for x in all_roots if winfs.is_under(r.get("path", ""), x)), ""))
            if why:
                unsure.append({"path": r.get("path", ""), "exe": exe, "why": why})
            else:
                still.append(r)
        keep = still
        skipped = list(unsure or []) + [u for u in old.get("unsure", []) if not winfs.under_any(u.get("path", ""), roots)]
        save(records + keep, all_roots, skipped)


def load(strict: bool = False) -> dict:
    d = jsonfile.read(_path()) if strict else jsonfile.peek(_path())
    if d.get("version") == VERSION and isinstance(d.get("games"), list):
        return d
    return {"version": VERSION, "scanned": None, "roots": [], "games": [], "unsure": []}


def folders() -> list[str]:
    """[게임 찾기]로 찾아 둔 게임 폴더 (압축 보관해서 지금은 없는 것은 빼고)."""
    return [g["path"] for g in load()["games"] if g.get("path") and g.get("state") != "archived"]


def forget(path: str) -> None:
    """게임 하나를 목록에서 뺀다 (지운 게임 — 다음 게임 찾기까지 기다리지 않게)."""
    with _LOCK:
        d = load(strict=True)
        k = winfs.norm(path)
        n = len(d["games"])
        d["games"] = [r for r in d["games"] if winfs.norm(r.get("path", "")) != k]
        if len(d["games"]) != n:
            save(d["games"], d.get("roots", []), scanned=d.get("scanned"))


def put(rec: dict) -> None:
    """게임 하나를 넣거나 바꾼다 (손으로 '게임으로 넣기', 1.5.1). '모르는 폴더' 목록에서는 뺀다."""
    with _LOCK:
        d = load(strict=True)
        k = winfs.norm(rec.get("path", ""))
        rest = [r for r in d["games"] if winfs.norm(r.get("path", "")) != k]
        unsure = [u for u in d.get("unsure", []) if winfs.norm(u.get("path", "")) != k]
        save([*rest, rec], d.get("roots", []), unsure, d.get("scanned"))


def running_exes() -> list[str] | None:
    """지금 돌고 있는 프로그램의 실행 파일 경로 (읽지 못하는 것은 뺀다). psutil 이 없으면 None (모름)."""
    try:
        import psutil
    except ImportError:
        return None
    out = []
    for p in psutil.process_iter(["exe"]):
        try:
            exe = p.info.get("exe")
        except Exception:  # noqa: BLE001
            continue
        if exe:
            out.append(exe)
    return out
