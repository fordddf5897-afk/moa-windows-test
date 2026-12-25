"""1.12.0: 파일 찾기 주문 (search.*), 방주가 켠 Everything 끄기, 모아에서 방주 창으로 보내기."""

import os
import pathlib
import re
import time

import pytest

from bangju.core import everything as ev
from bangju.core import gamecache, journal, usagehold

from test_130 import Client, _wait, counter  # noqa: F401 — counter 는 고정 장치
from test_1110b import disk  # noqa: F401 — 작은 PC (보관함·설치 목록·켜져 있는 프로그램까지)

BS = chr(92)


# ------------------------------------------------------------ 찾는 말
def test_build_search_words():
    b = ev.build_search
    assert b(" 제주 *.mp4 ") == ("제주 *.mp4", 0)
    q, f = b("제주", "video")
    assert f == 0 and q.startswith("file: ext:") and q.endswith(" 제주") and "mp4" in q.split(" ")[1].split(";")
    assert b("제주", "folder") == ("folder: 제주", 0)
    assert b("a", case=True, path=True) == ("a", ev.MATCH_CASE | ev.MATCH_PATH)
    d = "D:" + BS + "사진"
    assert b("a", folder=d) == (f'"{d}{BS}" a', 0)
    assert b("a", "file", d, False) == (f'parent:"{d}" file: a', 0)
    assert b("", folder="C:" + BS)[0] == f'"C:{BS}"'
    assert b("", folder="C:" + BS, deep=False)[0] == f'parent:"C:{BS}"'
    # 정규식만 쓸 때는 깃발, 찾을 곳·종류와 같이 쓰면 그 부분만 정규식 (1.11까지는 찾을 곳을 못 알아들었다)
    assert b("^a.*b$", regex=True) == ("^a.*b$", ev.REGEX)
    assert b("^a b$", "file", d, regex=True) == (f'"{d}{BS}" file: regex:"^a b$"', 0)
    assert b("", folder=d, regex=True) == (f'"{d}{BS}"', 0)


def test_kinds_are_the_same_everywhere():
    from bangju.ui.search_tab import KINDS

    assert tuple(k for k, _n in KINDS) == ev.FIND_KINDS
    ts = pathlib.Path(__file__).parents[2] / "src/lib/find.ts"
    if ts.exists():
        assert tuple(re.findall(r'\{ key: "(\w*)", label:', ts.read_text(encoding="utf-8"))) == ev.FIND_KINDS
    for kind, name, yes in (("doc", "보고서.HWP", True), ("exe", "a.dll", False), ("zip", "만화.cbz", True), ("pic", "a.mp4", False),
                            ("file", "a", True), ("folder", "a", False), ("", "a", True)):
        assert ev.kind_accepts(kind, name, False) is yes, (kind, name)
    assert not ev.kind_accepts("video", "폴더.mp4", True) and ev.kind_accepts("folder", "x", True)
    assert all(e == e.lower() and "." not in e for x in ev.FIND_EXT.values() for e in x)


# ------------------------------------------------------------ 가짜 Everything
class FakeEverything:
    def __init__(self, monkeypatch, root):
        self.on, self.loaded, self.asked, self.stops, self.exe = False, True, [], 0, "C:/ev/Everything.exe"
        self.root, self.total = str(root), 1234
        m = monkeypatch
        m.setattr(ev, "is_running", lambda: self.on)
        m.setattr(ev, "find_exe", lambda: self.exe)
        m.setattr(ev, "is_db_loaded", lambda: self.loaded if self.on else None)
        m.setattr(ev, "version", lambda: "1.4.1")
        m.setattr(ev, "is_admin", lambda: False)
        m.setattr(ev, "service_state", lambda: "running")
        m.setattr(ev, "start", self._start)
        m.setattr(ev, "stop", self._stop)
        m.setattr(ev, "query", self._query)
        m.setattr(ev, "_ours", [False])

    def _start(self, exe=None):
        self.on = True
        return True

    def _stop(self, exe=None):
        self.on = False
        self.stops += 1
        return True

    def _query(self, search, max_results=1000, flags=0, sort=1, timeout=8.0, offset=0, request=0):
        if not self.on:
            raise ev.EverythingError("Everything이 켜져 있지 않아요")
        self.asked.append((search, max_results, flags, sort, offset))
        if not search:
            return ev.Answer(self.total, [], 0.0)
        word = search.split(" ")[-1].lower()
        hits = []
        for d, ds, fs in os.walk(self.root):
            for n in ds + fs:
                if word in n.lower():
                    st = os.stat(os.path.join(d, n))
                    hits.append(ev.Hit(n, d, None if n in ds else st.st_size, st.st_mtime, n in ds))
        hits.sort(key=lambda h: h.name)
        return ev.Answer(len(hits), hits[offset:offset + max_results], 0.01)


@pytest.fixture
def fake(monkeypatch, tmp_path):
    return FakeEverything(monkeypatch, tmp_path / "pc")


def test_status_and_start(counter, fake):
    app, c = counter
    cl = Client(app, c.test_name)
    card = {m["cmd"]: m for m in cl.ask("hello", {"client": "moa"})["result"]["menu"]}
    assert card["search.hold"]["changes"] == "files" and card["search.walk"]["long"]
    assert all(card[k]["changes"] == "none" for k in card if k.startswith("search.") and k != "search.hold")
    st = cl.ask("search.status")["result"]
    assert st["installed"] and not st["running"] and not st["ours"] and st["auto"] and st["deep"]
    r = cl.ask("search.find", {"text": "a"})["result"]
    assert r["engine"] == "off" and r["installed"] and r["auto"] and r["rows"] == []
    st = cl.ask("search.start")["result"]
    assert st["ready"] and st["ours"] and st["total"] == 1234 and st["warn"] == ""
    fake.total = 0
    assert cl.ask("search.status")["result"]["warn"] == "empty"
    fake.loaded = False  # 목록을 읽는 중에는 '비어 있다'고 하지 않는다
    st = cl.ask("search.status")["result"]
    assert st["running"] and not st["ready"] and st["warn"] == ""
    fake.on, fake.exe = False, None
    assert cl.ask("search.start")["error"]["reason"] == "no_everything"
    cl.close()


def test_everything_started_by_someone_else_is_left_alone(counter, fake, monkeypatch):
    app, c = counter
    cl = Client(app, c.test_name)
    fake.on = True
    assert cl.ask("search.start")["result"]["ours"] is False
    cl.close()
    from PySide6.QtCore import QCoreApplication

    monkeypatch.setattr(QCoreApplication, "quit", staticmethod(lambda: None))
    c.quit_engine()
    assert fake.on and fake.stops == 0


def test_everything_we_started_stops_with_the_engine(counter, fake, monkeypatch):
    app, c = counter
    cl = Client(app, c.test_name)
    assert cl.ask("search.start")["result"]["ours"]
    cl.close()
    from PySide6.QtCore import QCoreApplication

    monkeypatch.setattr(QCoreApplication, "quit", staticmethod(lambda: None))
    c.quit_engine()
    assert not fake.on and fake.stops == 1 and not ev.is_ours()


def test_window_close_keeps_everything_while_moa_is_linked(counter, fake):
    app, c = counter
    from bangju.ui.main_window import MainWindow

    win = MainWindow()
    c.attach_window(win)
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    win.search._start_everything()
    assert fake.on and ev.is_ours()
    win.close()
    assert fake.on, "모아가 붙어 있으면 방주가 다 꺼질 때까지 둔다"
    win2 = MainWindow()
    c.attach_window(win2)
    cl.close()
    assert _wait(app, lambda: not c.clients)
    win2.close()
    assert not fake.on and fake.stops == 1
    app.setQuitOnLastWindowClosed(True)


# ------------------------------------------------------------ 찾기
def test_find_pages_and_words(disk, fake, monkeypatch):
    app, c, cl, pc, jr = disk
    fake.on = True
    r = cl.ask("search.find", {"text": ".mp4", "sort": "size", "desc": True, "limit": 1})["result"]
    assert r["engine"] == "everything" and r["total"] == 2 and len(r["rows"]) == 1 and r["indexed"]
    row = r["rows"][0]
    assert row["type"] == "file" and row["kind"] == "video" and row["path"] == os.path.join(row["folder"], row["name"])
    assert fake.asked[-1] == (".mp4", 1, 0, 6, 0)
    r2 = cl.ask("search.find", {"text": ".mp4", "limit": 1, "offset": 1, "kind": "video", "path": True})["result"]
    assert r2["offset"] == 1 and r2["rows"][0]["name"] != row["name"]
    q = fake.asked[-1]
    assert q[0].startswith("file: ext:") and q[0].endswith(" .mp4") and q[1:] == (1, ev.MATCH_PATH, 1, 1)
    f = str(pc / "자료")
    cl.ask("search.find", {"text": "메모", "folder": f, "deep": False})
    assert fake.asked[-1][0] == f'parent:"{f}" 메모'
    # 드라이브를 Everything이 안 보고 있으면 알려 준다
    monkeypatch.setattr(ev, "query", lambda s, *a, **k: ev.Answer(0, [], 0.0))
    r = cl.ask("search.find", {"text": "메모", "folder": f})["result"]
    assert r["total"] == 0 and r["indexed"] is False
    for bad in ({}, {"text": "a", "kind": "x"}, {"text": "a", "sort": "x"}, {"text": "a", "limit": "x"}):
        assert cl.ask("search.find", bad)["error"]["code"] == "bad_args", bad
    assert cl.ask("search.find", {"text": "a", "folder": str(pc / "없는 곳")})["error"]["code"] == "not_found"


def test_folder_listing_needs_no_everything(disk, fake):
    app, c, cl, pc, jr = disk
    f = pc / "자료"
    (f / "가.zip").write_bytes(b"z" * 5)
    (f / "나.cbz").write_bytes(b"z" * 6)
    r = cl.ask("search.find", {"folder": str(f)})["result"]
    assert not fake.asked and r["engine"] == "folder" and r["total"] == 4
    assert [x["name"] for x in r["rows"]] == ["영상", "가.zip", "나.cbz", "메모.txt"], "폴더 먼저, 이름 순"
    assert r["rows"][0]["size"] is None and [x["kind"] for x in r["rows"]] == ["", "archive", "archive", "document"]
    r = cl.ask("search.find", {"folder": str(f), "sort": "size", "desc": True, "offset": 1, "limit": 2})["result"]
    assert r["total"] == 4 and [x["name"] for x in r["rows"]] == ["메모.txt", "나.cbz"]
    r = cl.ask("search.find", {"folder": str(f), "kind": "zip"})["result"]
    assert [x["name"] for x in r["rows"]] == ["가.zip", "나.cbz"]


def test_walk_without_everything(disk, fake):
    app, c, cl, pc, jr = disk
    r = cl.ask("search.walk", {"folder": str(pc), "text": "C", "kind": "video"})
    ev_ = cl.wait_for(lambda m: m.get("job") == r["result"]["job"] and m.get("event") == "job.done")
    assert [x["name"] for x in ev_["result"]["rows"]] == ["c.mkv"] and ev_["result"]["engine"] == "walk"
    r = cl.ask("search.walk", {"folder": str(pc / "자료"), "deep": False})
    ev_ = cl.wait_for(lambda m: m.get("job") == r["result"]["job"] and m.get("event") == "job.done")
    assert ev_["result"]["total"] == 2
    assert cl.ask("search.walk", {"text": "a"})["error"]["code"] == "bad_args"


# ------------------------------------------------------------ 보관함으로
def _check(cl, pc, *names):
    r = cl.ask("search.hold_check", {"items": [str(pc / n) for n in names]})
    assert r["ok"], r
    return {os.path.relpath(x["path"], pc).replace(BS, "/"): x for x in r["result"]["items"]}


def test_hold_check_same_rules_as_usage(disk):
    app, c, cl, pc, jr = disk
    names = ["자료/영상", "새것", "Users/me/Docs/세이브/My Games", "Users/me/Windows/System32", "Users/me/PF/앱", "Users/me/Docs",
             "steam/steamapps/common/겜", "steam", "_정리대기/옛것", "지킴", "도구", "자료/메모.txt"]
    for n in names:
        mine = _check(cl, pc, n)[n]
        theirs = cl.ask("usage.hold_check", {"path": str(pc), "items": [str(pc / n)]})["result"]["items"][0]
        assert (mine["level"], mine["reasons"]) == (theirs["level"], theirs["reasons"]), n
        if mine["level"] != "block":
            assert (mine["size"], mine["files"]) == (theirs["size"], theirs["files"]), n
    v = _check(cl, pc, "없는것", "Users/me/AD/Local/캐시/c.bin", "게임/RPG/Game.exe")
    assert v["없는것"]["level"] == "block" and "지금은 없어요" in v["없는것"]["reasons"][0]
    assert v["게임/RPG/Game.exe"]["level"] == "caution" and "프로그램 파일" in v["게임/RPG/Game.exe"]["reasons"][0]
    assert cl.ask("search.hold_check", {"items": ["a.txt"]})["error"]["code"] == "bad_args", "드라이브부터 적은 경로만"


def test_known_games_are_watched(disk):
    app, c, cl, pc, jr = disk
    gamecache.save([{"path": str(pc / "게임/RPG"), "name": "RPG", "state": "ok"}], [str(pc / "게임")])
    v = _check(cl, pc, "게임/RPG/www", "게임/RPG/Game.exe")
    assert all(x["level"] == "danger" and "게임 'RPG'" in x["reasons"][0] for x in v.values()), v
    assert _check(cl, pc, "게임/RPG")["게임/RPG"]["level"] == "caution"
    assert "게임 폴더가 1개" in _check(cl, pc, "게임")["게임"]["reasons"][0]


def test_hold_moves_and_restores(disk):
    app, c, cl, pc, jr = disk
    items = [str(pc / n) for n in ("자료/영상", "자료/영상/a.mp4", "자료/메모.txt", "Users/me/Windows/System32")]
    assert cl.ask("search.hold", {"items": items})["error"]["code"] == "needs_confirm"
    r = cl.ask("search.hold", {"items": items, "confirmed": True})
    e = cl.wait_for(lambda m: m.get("job") == r["result"]["job"] and m.get("event") in ("job.done", "job.failed"))
    res = e["result"]
    assert res["ok"] == 2 and res["bytes"] == 15010 and [os.path.basename(x["path"]) for x in res["skipped"]] == ["System32"]
    assert not (pc / "자료/영상").exists() and (pc / "Users/me/Windows/System32/a.dll").exists()
    j = jr()
    b = j.batches()[0]
    assert b.kind == "search" and journal.screen_of(b.kind) == "파일 찾기" and b.title.startswith("파일 찾기에서 지우기: ")
    assert not j.restore_batch(b.id).failed and (pc / "자료/영상/더/c.mkv").stat().st_size == 2000
    j.close()


def test_measure_stops_in_time(tmp_path):
    for i in range(30):
        (tmp_path / f"d{i}").mkdir()
        (tmp_path / f"d{i}" / "a").write_bytes(b"x")
    t = time.monotonic()
    x = usagehold.measure([str(tmp_path)], seconds=0)[0]
    assert x.partial and time.monotonic() - t < 1
    x = usagehold.measure([str(tmp_path)], [str(tmp_path)])[0]
    assert (x.partial, x.files, x.size, x.engine) == (False, 30, 30, "game")


# ------------------------------------------------------------ 방주 창으로
def test_show_sends_files_and_search(counter, fake, tmp_path):
    app, c = counter
    from bangju.ui.main_window import MainWindow

    c.window_factory = lambda tab: MainWindow(tab)
    a, b = tmp_path / "가.txt", tmp_path / "나.txt"
    for f in (a, b):
        f.write_text("x")
    import zipfile

    with zipfile.ZipFile(tmp_path / "묶음.zip", "w") as z:
        z.writestr("안/글.txt", "x")
    cl = Client(app, c.test_name)
    fake.on = True
    try:
        r = cl.ask("show", {"action": "rename", "paths": [str(a), str(b), str(tmp_path / "없음.txt")]})["result"]
        assert r["tab"] == "rename" and r["count"] == 2
        win = c.window
        assert _wait(app, lambda: "2개를 넣었어요" in win.statusBar().currentMessage())
        assert cl.ask("show", {"action": "convert", "paths": [str(tmp_path / "없음")]})["error"]["code"] == "not_found"
        assert cl.ask("show", {"action": "rename"})["error"]["code"] == "bad_args"
        r = cl.ask("show", {"action": "archive", "path": str(tmp_path / "묶음.zip")})["result"]
        assert r["tab"] == "search"
        assert _wait(app, lambda: win.search.scope_inner == "" and win.search.scope.endswith("묶음.zip"))
        assert cl.ask("show", {"action": "archive", "path": str(a)})["error"]["code"] == "not_found"
        cl.ask("show", {"action": "search", "text": "여행", "path": str(tmp_path)})
        assert _wait(app, lambda: win.search.box.text() == "여행" and win.search.scope == str(tmp_path))
    finally:
        cl.close()
        c.window.close()
        app.setQuitOnLastWindowClosed(True)
