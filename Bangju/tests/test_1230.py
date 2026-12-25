"""1.23.0: 게임 관리 한 벌(core/gamejob.py) — 방주 창 [게임 관리]와 모아(games.*)가 같은 것을 쓴다."""

import os
import shutil
import zipfile

import pytest

from bangju.core import gamecache, gamejob, gamelib, journal, programs, usagehold, winfs
from bangju.settings import Settings

from test_130 import Client, _wait, counter  # noqa: F401 — counter 는 고정 장치
from test_1150 import _job
from test_games import _w, lib  # noqa: F401 — lib 는 고정 장치 (지어낸 게임 다섯 개와 압축파일 세 개)
from test_programs import build_world

OK = {"confirmed": True}
MV, VX, KO = "RJ01234567 용사 이야기", "勇者の物語", "勇者の物語 (한글패치)"


@pytest.fixture
def order(counter, lib, monkeypatch, tmp_path):
    from bangju.engine.menu import games, programs as pmenu

    app, c = counter
    _tmp, root = lib
    env, reg, _inst, _upd = build_world(str(tmp_path / "me"))
    monkeypatch.setattr(programs, "_ENV", env)
    monkeypatch.setattr(pmenu, "_reader", lambda: reg)
    monkeypatch.setattr(usagehold, "running_exes", lambda: [])
    monkeypatch.setattr(games, "_compare", None)
    monkeypatch.setattr(games, "_backup_dir", lambda: str(tmp_path / "백업"))
    jr = lambda: journal.Journal(str(tmp_path / "j.db"), "_정리대기", root_override=str(tmp_path / "drive"))  # noqa: E731
    monkeypatch.setattr(games, "_journal", jr)
    s = Settings.load()
    s.game_folders = [str(root)]
    s.save()
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    yield app, c, cl, root, jr
    cl.close()
    programs.set_env(None)


def _scan(cl, **args):
    ev = _job(cl, "games.scan", {"full": True, **args})
    assert ev["event"] == "job.done", ev
    return ev["result"], cl.ask("games.compare")["result"]


def _by(c):
    return {os.path.basename(a["path"]): a for a in c["archives"]}


# ------------------------------------------------------------ 게임 폴더
def test_folders(order, tmp_path):
    _app, _c, cl, root, _jr = order
    o = cl.ask("games.options")["result"]
    assert o["folders"] == [{"path": str(root), "there": True}] and o["compare"] == ""
    new = [str(root), str(tmp_path / "없는 곳"), str(root) + os.sep]
    o = cl.ask("games.folders", {"folders": new})["result"]
    assert [(f["there"]) for f in o["folders"]] == [True, False], "같은 폴더는 하나로"
    assert Settings.load().game_folders == [str(root), str(tmp_path / "없는 곳")]
    for bad in (None, ["그냥"], "x", [1]):
        assert not cl.ask("games.folders", {"folders": bad})["ok"], bad


# ------------------------------------------------------------ 비교
def test_compare_same_as_window(order):
    _app, _c, cl, root, _jr = order
    assert cl.ask("games.compare")["result"]["scan"] == ""
    r, c = _scan(cl)
    assert r["compared"] and len(r["items"]) == 5 and c["scan"] and c["total"] == 3 and c["next"] == 0
    lib = gamelib.scan_library([str(root)])
    want, _notes = gamelib.match_archives(lib)
    got = _by(c)
    for m in want:
        a = got[os.path.basename(m.archive.path)]
        assert (a["status"], a["matched"], a["total"], a["folder"], a["game"], a["missing"]) == \
            (m.status, m.matched_files, m.total_files, m.folder or "", m.game, m.missing)
    assert [a["status"] for a in c["archives"]] == ["full", "almost", "none"], "치워도 되는 것부터"
    assert got["勇者の物語 v1.0.zip"]["encoding"].startswith("일본어")
    p = c["pairs"][0]
    assert len(c["pairs"]) == 1 and {s["folder"] for s in p["sides"]} == {VX, KO} and p["changed"] == 1
    # 비교하지 않는 게임 찾기(모아 게임 탭)는 앞의 비교를 지우지 않는다
    assert _job(cl, "games.scan", {})["event"] == "job.done"
    assert cl.ask("games.compare")["result"]["scan"] == c["scan"]
    assert cl.ask("games.compare", {"offset": 1, "scan": "옛것"})["error"]["reason"] == "stale"


def test_pages(order, monkeypatch):
    from bangju.engine.menu import games

    _app, _c, cl, _root, _jr = order
    monkeypatch.setattr(games, "PAGE", 2)
    _r, c = _scan(cl)
    assert (len(c["archives"]), c["total"], c["next"]) == (2, 3, 2)
    d = cl.ask("games.compare", {"offset": 2, "scan": c["scan"]})["result"]
    assert (len(d["archives"]), d["next"], d["pairs"]) == (1, 0, [])


# ------------------------------------------------------------ 압축파일 지우기
def test_hold_archives_and_undo(order):
    _app, _c, cl, root, jr = order
    _r, c = _scan(cl)
    n = {k: a["n"] for k, a in _by(c).items()}
    ids = list(n.values())
    assert cl.ask("games.hold_archives", {"scan": c["scan"], "items": ids})["error"]["code"] == "needs_confirm"
    assert cl.ask("games.hold_archives", {"scan": "x", "items": ids, **OK})["error"]["reason"] == "stale"
    assert not cl.ask("games.hold_archives", {"scan": c["scan"], "items": [99], **OK})["ok"]
    ev = _job(cl, "games.hold_archives", {"scan": c["scan"], "items": ids, **OK})
    r = ev["result"]
    assert (r["ok"], r["asked"], r["failed_count"]) == (2, 3, 1) and "상관없는" in r["failed"][0]["path"], r
    assert (root / "상관없는 자료.zip").exists() and not (root / "勇者の物語 v1.0.zip").exists() and (root / VX / "Game.exe").exists()
    assert list(_by(cl.ask("games.compare")["result"])) == ["상관없는 자료.zip"]
    j = jr()
    j.restore_batch(r["batch"])
    j.close()
    assert cl.ask("games.compare")["result"]["total"] == 3, "되돌리면 목록에도 돌아온다"
    ev = _job(cl, "games.hold_archives", {"scan": c["scan"], "items": [n["상관없는 자료.zip"]], "danger": True, **OK})
    assert ev["result"]["ok"] == 1


def test_archive_stays_when_the_folder_lost_files(order):
    """비교한 뒤에 풀린 폴더가 바뀌었으면 압축파일이 마지막 하나일 수 있다."""
    _app, _c, cl, root, _jr = order
    _r, c = _scan(cl)
    n = {k: a["n"] for k, a in _by(c).items()}
    mv, vx = "[RJ01234567] 용사 이야기.zip", "勇者の物語 v1.0.zip"
    os.remove(root / VX / "Game.exe")
    shutil.rmtree(root / MV)
    ev = _job(cl, "games.hold_archives", {"scan": c["scan"], "items": [n[mv], n[vx]], **OK})
    assert ev["event"] == "job.failed" and ev["error"]["reason"] == "blocked", ev
    assert (root / mv).exists() and (root / vx).exists()
    go, stay = gamejob.check_archives([gamelib.ArchiveMatch(gamelib.ArchiveInfo(str(root / mv), 1, 0.0))])
    assert not go and "바뀌어서" in stay[0][1]


# ------------------------------------------------------------ 게임 지우기
def test_remove_info_for_many(order, tmp_path):
    _app, _c, cl, root, _jr = order
    _scan(cl)
    paths = [str(root / MV), str(root / VX), str(tmp_path / "모르는 폴더")]
    r = cl.ask("games.remove_info", {"paths": paths})["result"]
    by = {os.path.basename(x["path"]): x for x in r["items"]}
    assert by[MV]["block"] is None and by[MV]["save_files"] == 1 and by["모르는 폴더"]["block"]["reason"] == "unknown"
    from bangju.core import gamearchive

    old = gamearchive.running
    gamearchive.running = lambda: [(str(root / VX / "Game.exe"), "Game.exe")]
    try:
        r = cl.ask("games.remove_info", {"paths": paths})["result"]
        assert [(x["block"] or {}).get("reason") for x in r["items"]] == [None, "running", "unknown"]
    finally:
        gamearchive.running = old
    one = cl.ask("games.remove_info", {"path": paths[0]})["result"]
    assert one["block"] is None and len(one["shortcuts"]) == by[MV]["shortcuts"]


def test_remove_many_and_undo(order, tmp_path):
    _app, _c, cl, root, jr = order
    _scan(cl)
    items = [{"path": str(root / MV)}, {"path": str(root / "분류" / "Ren 게임")}, {"path": str(tmp_path)}]
    assert cl.ask("games.remove_many", {"items": items})["error"]["code"] == "needs_confirm"
    ev = _job(cl, "games.remove_many", {"items": items, **OK})
    r = ev["result"]
    assert ev["event"] == "job.done" and r["ok"] == 2 and r["failed_count"] == 1 and "모르는" in r["failed"][0]["why"], r
    assert len(r["batches"]) == 2 and r["saves"] >= 2 and len(os.listdir(tmp_path / "백업")) == 2
    assert not (root / MV).exists() and not (root / "분류" / "Ren 게임").exists() and tmp_path.exists()
    names = {g["folder"] for g in cl.ask("games.list")["result"]["games"]}
    assert MV not in names and VX in names
    j = jr()
    for b in r["batches"]:
        j.restore_batch(b)
    j.close()
    assert (root / MV / "Game.exe").exists() and (root / "분류" / "Ren 게임").exists()


def test_stop_between_games(order):
    """중지하면 하던 게임까지만 하고, 옮긴 것은 알려 준다."""
    from bangju.engine.menu import games

    _app, _c, cl, root, _jr = order
    _scan(cl)

    class Job:
        counter = None
        seen: list = []

        def progress(self, d, _t, text):
            self.seen.append((d, text))

        def cancelled(self):
            return any(d == 0 and "보관함으로" in t for d, t in self.seen)

    out = games.games_remove_many({"items": [(str(root / MV), []), (str(root / VX), [])], "backup": False, "shortcuts": False}, Job())
    assert (out["ok"], out["stopped"], len(out["batches"])) == (1, True, 1) and not (root / MV).exists() and (root / VX).exists()


def test_twins_keep_one_side(order):
    """같은 게임 두 벌: 두 쪽을 다 골랐거나 남길 쪽이 없으면 지우지 않는다."""
    _app, _c, cl, root, _jr = order
    _scan(cl)
    a, b = str(root / VX), str(root / KO)
    r = _job(cl, "games.remove_many", {"items": [{"path": a, "keep": b}, {"path": b, "keep": a}], **OK})["result"]
    assert r["ok"] == 0 and all("두 쪽" in f["why"] for f in r["failed"]) and os.path.isdir(a) and os.path.isdir(b)
    os.rename(b, b + " 옮김")
    r = _job(cl, "games.remove_many", {"items": [{"path": a, "keep": b}], **OK})["result"]
    assert r["ok"] == 0 and "남길 쪽" in r["failed"][0]["why"] and os.path.isdir(a)
    os.rename(b + " 옮김", b)
    r = _job(cl, "games.remove_many", {"items": [{"path": a, "keep": b}], "backup": False, **OK})["result"]
    assert r["ok"] == 1 and r["saves"] == 0 and not os.path.isdir(a) and os.path.isdir(b)
    assert cl.ask("games.compare")["result"]["pairs"] == []


def test_protected_folder_is_not_touched(order):
    _app, _c, cl, root, _jr = order
    _scan(cl)
    s = Settings.load()
    s.protected_folders = [str(root)]
    s.save()
    r = _job(cl, "games.remove_many", {"items": [{"path": str(root / MV)}], **OK})["result"]
    assert r["ok"] == 0 and "손대지 않음" in r["failed"][0]["why"]
    ev = _job(cl, "games.remove", {"path": str(root / MV), **OK})
    assert ev["event"] == "job.failed" and ev["error"]["reason"] == "blocked"
    # 방주 창에서도
    from PySide6.QtCore import QCoreApplication

    from bangju.ui.workers import GameDeleteThread

    got = []
    t = GameDeleteThread(s, gamelib.game_at(str(root / MV)), None, [])
    t.failed.connect(got.append)
    t.start()
    assert t.wait(10000)
    QCoreApplication.processEvents()
    assert got and "손대지 않음" in got[0] and (root / MV).exists()


# ------------------------------------------------------------ 세이브 백업 · 레지스트리 이름
def test_backup_and_trace_names(order, tmp_path):
    _app, _c, cl, root, _jr = order
    _scan(cl)
    paths = [str(root / MV), str(tmp_path)]
    assert cl.ask("games.backup", {"paths": paths})["error"]["code"] == "needs_confirm"
    r = _job(cl, "games.backup", {"paths": paths, **OK})["result"]
    a, b = r["items"]
    assert a["saves"] == 1 and zipfile.is_zipfile(a["zip"]) and b["zip"] == "" and b["why"]
    assert (root / MV / "www" / "save" / "file1.rpgsave").exists(), "원래 세이브는 그대로"
    t = cl.ask("games.trace_names", {"path": paths[0]})["result"]
    assert t["names"][0] == "용사 이야기" and t["folders"] == [paths[0]]
    assert cl.ask("games.trace_names", {"path": paths[1]})["error"]["reason"] == "not_game"


# ------------------------------------------------------------ 방주 창
def test_window_uses_the_same_checks(order, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from bangju.ui import games_tab as gt, workers

    app, c, cl, root, jr = order
    monkeypatch.setattr(workers, "open_journal", lambda s: jr())
    said = []
    monkeypatch.setattr(gt.QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(gt.QMessageBox, "information", lambda *a, **k: said.append(a[2]))
    monkeypatch.setattr(gt.QMessageBox, "warning", lambda *a, **k: said.append(a[2]))
    tab = gt.GamesTab(Settings.load())
    try:
        tab.start_scan()
        assert _wait(app, lambda: not tab._scan_job and tab.result is not None, 30)
        assert cl.ask("games.compare")["result"]["total"] == 3, "방주 창에서 찾은 것도 모아에서 보인다"
        os.remove(root / VX / "Game.exe")
        sel = [m for m in tab.result.matches if m.status in ("full", "almost")]
        tab._clean_archives(sel)
        assert _wait(app, lambda: bool(said), 30)
        assert "1개" in said[0] and "줄어서" in said[0] and (root / "勇者の物語 v1.0.zip").exists()
        # 두 벌: 남길 쪽이 없어졌으면
        said.clear()
        top = tab.pair_list.topLevelItem(0)
        side = top.child(0)
        shutil.move(top.child(1).data(0, gt.ROLE).path, str(root.parent / "치움"))
        tab.pair_list.clearSelection()
        side.setSelected(True)
        tab._delete_pair_side()
        assert said and "남길 쪽" in said[0] and os.path.isdir(side.data(0, gt.ROLE).path)
        # 모아에서 게임 폴더를 바꾸면 창의 목록도
        tab.s.game_folders = [str(root), str(root.parent)]
        tab.show_folders()
        assert tab.folder_list() == tab.s.game_folders
    finally:
        _wait(app, lambda: not tab.is_busy(), 10)
        tab.deleteLater()


def test_shortcuts_read_once(tmp_path):
    d = tmp_path / "바탕"
    _w(str(d / "게임.url"), f"[InternetShortcut]\nURL=file:///{tmp_path}/게임A/a.exe\n")
    _w(str(d / "안" / "다른.lnk"), b"L\0" + f"{tmp_path}{os.sep}게임B{os.sep}b.exe".encode("utf-16-le"))
    _w(str(d / "한글.url"), f"[InternetShortcut]\nURL=file:///{tmp_path}/게임A (한글 패치)/a.exe")
    _w(str(d / "폴더.url"), f"[InternetShortcut]\nURL=file:///{tmp_path}/게임A (한글 패치)")
    read = gamelib.read_shortcuts([str(d), str(tmp_path / "없음")])
    for g in ("게임A", "게임B", "게임C"):
        t = str(tmp_path / g)
        assert gamelib.find_shortcuts(t, [], read=read) == gamelib.find_shortcuts(t, [str(d)])
    name = lambda t: sorted(os.path.basename(p) for p in gamelib.find_shortcuts(str(tmp_path / t), [], read=read))  # noqa: E731
    assert name("게임A") == ["게임.url"] and name("게임B") == ["다른.lnk"], "이름이 앞부분만 같은 폴더의 바로가기는 건드리지 않는다"
    assert name("게임A (한글 패치)") == ["폴더.url", "한글.url"]


def test_known_games_only(order, tmp_path):
    _app, _c, cl, root, _jr = order
    assert gamecache.load()["games"] == []
    r = _job(cl, "games.remove_many", {"items": [{"path": str(root / MV)}], **OK})["result"]
    assert r["ok"] == 0 and (root / MV).exists(), "게임 찾기를 한 적이 없으면 아무 폴더나 옮길 수 없다"
    assert winfs.norm(str(root / MV))
    for bad in ([], [{"path": "그냥"}], ["x"], [{"path": str(root / MV), "keep": "그냥"}], None):
        assert not cl.ask("games.remove_many", {"items": bad, **OK})["ok"], bad
