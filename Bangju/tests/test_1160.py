"""1.16.0: cache.db 를 여러 곳이 같이 써도 멈추지 않기, 작업 관리 주문."""

import os
import sqlite3
import time

import pytest

from bangju.core import audiocheck, audiofine, cachedb, filecheck, hashing, junk, photos, similar
from bangju.core.rowcache import RowCache

from test_130 import Client, counter  # noqa: F401 — counter 는 고정 장치
from test_1110b import disk  # noqa: F401 — 작은 PC
from test_1150 import HTML, _img, _put

ALL = [hashing.HashCache, similar.FeatureCache, audiocheck.AudioCache, audiofine.FineCache, photos.PhotoCache,
       junk.VideoCheckCache, filecheck.Cache]


def _write_one(c, i=0):
    from bangju.core.scanner import FileEntry

    e = FileEntry(f"/x/{i}.bin", 10, 1.0, 1.0, "video")
    if isinstance(c, hashing.HashCache):
        c.put(e.path, 10, 1.0, partial="p")
        return c.get(e.path, 10, 1.0) == ("p", None)
    if isinstance(c, similar.FeatureCache):
        c.put(e, similar.MediaFeatures("video", 1, 1, 60.0, 1, [1, 2]), True)
        return c.get(e)[0] is not None and c.get(e)[1]
    if isinstance(c, audiocheck.AudioCache):
        c.put(e.path, 10, 1.0, audiocheck.AudioInfo([audiocheck.Track("kor", "aac", 2)], [1]))
        return c.get(e.path, 10, 1.0).tracks[0].lang == "kor"
    if isinstance(c, audiofine.FineCache):
        k = FileEntry("/x/kept.bin", 20, 2.0, 2.0, "audio")
        import dataclasses

        r = audiofine.FineResult(**{f.name: {"str": "", "int": 0, "float": 0.0, "bool": True}.get(str(f.type), [])
                                    for f in dataclasses.fields(audiofine.FineResult)})
        c.put(k, e, r)
        return c.get(k, e) is not None
    if isinstance(c, photos.PhotoCache):
        c.put(photos.PhotoInfo(path=e.path, size=10, mtime=1.0))
        return c.get(e.path, 10, 1.0).size == 10
    if isinstance(c, junk.VideoCheckCache):
        c.put(e.path, 10, 1.0, False)
        return c.get(e.path, 10, 1.0) is False
    c.put(e.path, 10, 1.0, "broken", "메모")
    return c.get(e.path, 10, 1.0) == ("broken", "메모")


# ---------------------------------------------------------------- 'database is locked'
def test_all_caches_can_write_together(tmp_path):
    """사용자가 본 오류: 사진 확인을 적는 동안 영상 확인을 적으면 'database is locked' (1.15.0)."""
    db = str(tmp_path / "cache.db")
    opened = [k(db) for k in ALL]
    t = time.monotonic()
    for i in range(3):
        for c in opened:
            assert _write_one(c, i), type(c).__name__
            assert not c.conn.in_transaction, "적은 뒤에 쓰기를 열어 두지 않는다"
    for c in opened:
        c.close()
    assert time.monotonic() - t < 5, "서로 기다리지 않는다"
    have = {r[0]: r[1] for r in ((t, sqlite3.connect(db).execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]) for t in cachedb.TABLES)}
    assert set(have) == {k.TABLE for k in ALL} and set(have.values()) == {3}, "설정의 정리도 모든 표를 본다"


@pytest.mark.parametrize("kind", ALL, ids=lambda k: k.__name__)
def test_a_busy_db_never_stops_the_work(tmp_path, monkeypatch, kind):
    """다른 프로그램이 내내 쓰고 있어도 하던 일은 계속되고, 놓으면 그때 적힌다."""
    monkeypatch.setattr(RowCache, "FLUSH_SECONDS", 0.0)
    db = str(tmp_path / "cache.db")
    kind(db).close()
    c = kind(db)
    other = sqlite3.connect(db)
    other.execute("BEGIN IMMEDIATE")  # 다른 곳이 쓰는 중
    try:
        t = time.monotonic()
        for i in range(5):
            assert _write_one(c, i), "적지 못해도 방금 잰 것은 기억한다"
        assert time.monotonic() - t < 4, "파일마다 기다리지 않는다"
    finally:
        other.rollback()
        other.close()
    c.close()
    assert sqlite3.connect(db).execute(f"SELECT COUNT(*) FROM {kind.TABLE}").fetchone()[0] == 5


def test_broken_or_missing_db_is_just_no_memory(tmp_path):
    bad = tmp_path / "cache.db"
    bad.write_bytes(b"this is not a database at all" * 100)
    for db in (str(bad), str(tmp_path / "없는 폴더" / "cache.db")):
        c = filecheck.Cache(db)
        assert c.get("/a", 1, 1.0) is None and c.rows("SELECT 1 FROM file_check") == []
        c.put("/a", 1, 1.0, "ok", "")
        assert c.get("/a", 1, 1.0) == ("ok", "")
        c.close()


def test_scan_pictures_and_videos_at_once(tmp_path, monkeypatch, counter):
    """모아에서 고른 그대로: 사진·압축파일·영상을 한 번에. 그동안 다른 화면도 cache.db 를 쓴다."""
    from bangju.paths import app_data_dir

    d = tmp_path / "받은 것"
    jpg = _img("JPEG")
    for i in range(3):
        _put(d / f"{i}.jpg", jpg)
        _put(d / f"{i}.mp4", b"\0\0\0\x18ftypisom" + bytes([i]) * 100)
    _put(d / "잘림.jpg", jpg[:4000])
    _put(d / "페이지.jpg", HTML)
    monkeypatch.setattr(junk, "video_readable", lambda p: not p.endswith("1.mp4"))
    monkeypatch.setattr("bangju.paths.find_tool", lambda n: n)
    other = photos.PhotoCache(str(app_data_dir() / "cache.db"))
    other.put(photos.PhotoInfo(path="/b.jpg", size=1, mtime=1.0))
    app, c = counter
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    for _again in range(2):
        r = cl.ask("junk.scan", {"folders": [str(d)], "kinds": list(junk.KINDS)})["result"]
        ev = cl.wait_for(lambda m, j=r["job"]: m.get("job") == j and m.get("event") in ("job.done", "job.failed"))
        assert ev["event"] == "job.done", ev
        rows = cl.ask("junk.result")["result"]["rows"]
        assert sorted(os.path.basename(x[2]) for x in rows if x[1].startswith("broken")) == ["1.mp4", "잘림.jpg"]
    other.close()
    cl.close()


# ---------------------------------------------------------------- 작업 관리
import shutil  # noqa: E402
import subprocess  # noqa: E402

from bangju.core import startup, tasks  # noqa: E402
from bangju.settings import Settings  # noqa: E402

needs_ps = pytest.mark.skipif(not tasks.available(), reason="psutil 이 없다")
OK = {"confirmed": True}


@pytest.fixture
def cl(counter):
    app, c = counter
    client = Client(app, c.test_name)
    client.ask("hello", {"client": "moa"})
    yield client
    client.close()


@pytest.fixture
def sleeper(tmp_path):
    """이름이 하나뿐인 작은 프로그램 (같은 exe 끼리 묶이니까, 시험을 돌리는 python 이 끼지 않게 복사본으로)."""
    procs = []

    def start(name="moa_test_sleeper"):
        if os.name == "nt":
            exe = str(tmp_path / f"{name}.exe")
            if not os.path.exists(exe):
                shutil.copy(os.path.join(os.environ["SystemRoot"], "System32", "PING.EXE"), exe)
            p = subprocess.Popen([exe, "-n", "120", "127.0.0.1"], stdout=subprocess.DEVNULL, creationflags=0x08000000)
        else:
            exe = str(tmp_path / name)
            if not os.path.exists(exe):
                shutil.copy(shutil.which("sleep"), exe)
            p = subprocess.Popen([exe, "120"])
        procs.append(p)
        return p, exe

    yield start
    for p in procs:
        if p.poll() is None:
            p.kill()
        p.wait()


def _job(cl, cmd, args):
    r = cl.ask(cmd, args)
    if not r["ok"]:
        return r
    return cl.wait_for(lambda m: m.get("job") == r["result"]["job"] and m.get("event") in ("job.done", "job.failed"))


def _row(cl, exe):
    rows = cl.ask("tasks.list")["result"]["rows"]
    return next((r for r in rows if os.path.normcase(r["path"]) == os.path.normcase(os.path.realpath(exe))
                 or os.path.basename(r["path"]).lower() == os.path.basename(exe).lower()), None)


@needs_ps
def test_task_orders_card_and_list(cl):
    card = {m["cmd"]: m for m in cl.ask("hello", {"client": "moa"})["result"]["menu"]}
    assert card["tasks.end"]["changes"] == card["tasks.kill"]["changes"] == card["tasks.startup_set"]["changes"] == "system"
    assert card["tasks.kill"]["who"] == "person" and "who" not in card["tasks.end"]
    r = cl.ask("tasks.list")["result"]
    assert r["memory"]["total"] > 0 and 0 <= r["memory"]["cpu_pct"] <= 100 and len(r["rows"]) > 0
    mine = next(x for x in r["rows"] if x["key"] == tasks.SELF_KEY)
    assert mine["safety"] == "self" and mine["lock"] and r["safety"]["core"][0] == "윈도우 핵심"
    for bad in ({}, {"items": []}, {"items": "x"}, {"items": [1]}):
        assert cl.ask("tasks.end", {**bad, **OK})["error"]["code"] == "bad_args", bad
    assert cl.ask("tasks.end", {"items": [tasks.SELF_KEY]})["error"]["code"] == "needs_confirm"
    ev = _job(cl, "tasks.end", {"items": [tasks.SELF_KEY], **OK})
    assert ev["event"] == "job.failed" and ev["error"]["reason"] == "locked", "방주 자신은 끝내지 않는다"
    assert cl.ask("tasks.info", {"key": "없는 것"})["error"]["code"] == "not_found"


@needs_ps
def test_end_windowless(cl, sleeper):
    (a, exe), (b, _e) = sleeper(), sleeper()
    row = _row(cl, exe)
    assert row["count"] == 2 and row["windows"] == 0 and row["lock"] == "" and row["safety"] in ("app", "unknown")
    info = cl.ask("tasks.info", {"key": row["key"]})["result"]
    assert {p["pid"] for p in info["procs"]} == {a.pid, b.pid} and "120" in info["procs"][0]["cmd"]
    ev = _job(cl, "tasks.end", {"items": [row["key"], "이미 꺼진 것"], **OK})
    r = ev["result"]
    assert r["closed"] == [row["name"]] and r["failed"] == r["again"] == r["left"] == [] and a.wait(5) is not None and b.wait(5) is not None
    assert _row(cl, exe) is None


@needs_ps
def test_end_asks_the_window_first_then_kill(cl, sleeper, monkeypatch):
    """창이 있으면 닫기만 보내고, 안 꺼지면 left 로 돌려준다. 강제로 끝내기는 그런 것만 받는다."""
    from bangju.engine.menu import tasks as tmenu

    p, exe = sleeper()
    asked = []
    monkeypatch.setattr(tasks, "windows_by_pid", lambda: {p.pid: [(1, "저장할까요?", False)]})
    monkeypatch.setattr(tasks, "close_windows", lambda pids: asked.extend(pids) or 1)
    monkeypatch.setattr(tmenu, "CLOSE_SECONDS", 0.5)
    key = _row(cl, exe)["key"]
    assert cl.ask("tasks.kill", {"items": [key], **OK})["error"]["reason"] == "not_asked"
    r = _job(cl, "tasks.end", {"items": [key], **OK})["result"]
    assert asked == [p.pid] and p.poll() is None, "강제로 끝내지 않는다"
    assert [x["key"] for x in r["left"]] == [key] and r["closed"] == []
    assert cl.ask("tasks.kill", {"items": [key]})["error"]["code"] == "needs_confirm"
    r = _job(cl, "tasks.kill", {"items": [key], **OK})["result"]
    assert len(r["closed"]) == 1 and p.wait(5) is not None
    assert cl.ask("tasks.kill", {"items": [key], **OK})["error"]["reason"] == "not_asked", "한 번 물은 것은 한 번만"


@needs_ps
def test_end_tells_what_came_back(cl, sleeper, monkeypatch):
    """서비스처럼 닫아도 스스로 다시 켜지는 것."""
    p, exe = sleeper()
    key = _row(cl, exe)["key"]
    real = tasks.terminate

    def and_back(pids, protect=None):
        out = real(pids, protect)
        sleeper()
        return out

    monkeypatch.setattr(tasks, "terminate", and_back)
    r = _job(cl, "tasks.end", {"items": [key], **OK})["result"]
    assert len(r["again"]) == 1 and r["closed"] == [] and "스스로 다시" in r["again_text"]


def _g(name, *pids, ppid=0, safety=tasks.APP):
    return tasks.Group(key=name, name=name, desc="", safety=safety, exe=f"C:\\x\\{name}",
                       procs=[tasks.Proc(pid, name, ppid=ppid) for pid in pids])


def test_moa_and_its_webview_are_kept(monkeypatch):
    """모아에서 끝내면 모아가 꺼지는 것은 막는다. 모아가 켠 다른 프로그램은 막지 않는다."""
    from bangju.engine.menu.tasks import _locks

    monkeypatch.setattr(tasks.Group, "exe_name", property(lambda g: g.name))
    gs = [_g("Moa Launcher.exe", 10), _g("msedgewebview2.exe", 11, 12, ppid=10), _g("chrome.exe", 13, ppid=10),
          _g("svchost.exe", 1, safety=tasks.CORE)]
    assert set(_locks(gs)) == {"Moa Launcher.exe", "msedgewebview2.exe", "svchost.exe"}
    gs[1] = _g("msedgewebview2.exe", 11, ppid=99)
    assert "msedgewebview2.exe" not in _locks(gs), "다른 프로그램의 WebView2 만 있으면 끝낼 수 있다"


@needs_ps
def test_mark_unneeded(cl, sleeper):
    _p, exe = sleeper()
    name = _row(cl, exe)["exe"]
    for bad in ({}, {"exes": [name]}, {"exes": [], "on": True}, {"exes": [name], "on": 1}):
        assert cl.ask("tasks.mark", bad)["error"]["code"] == "bad_args", bad
    assert cl.ask("tasks.mark", {"exes": [name.upper(), "other.exe"], "on": True})["result"]["unneeded"] == 2
    assert _row(cl, exe)["unneeded"] is True and Settings.load().task_unneeded == sorted([name.lower(), "other.exe"])
    cl.ask("tasks.mark", {"exes": [name], "on": False})
    assert _row(cl, exe)["unneeded"] is False and Settings.load().task_unneeded == ["other.exe"]


# ---------------------------------------------------------------- 시작할 때 켜지는 프로그램
@pytest.fixture
def boot(monkeypatch):
    E = startup.Entry
    es = [E("Alpha", "a.exe", "a.exe", "user_run", True), E("Beta", "b.exe", "b.exe", "user_run", False),
          E("모두용", "c.exe", "c.exe", "machine_run", True), E("1.Store_x\\T", "", "", "store", True, policy=True),
          E("고집", "d.exe", "d.exe", "user_run", True)]
    state = {e.ident: e.enabled for e in es}

    def set_enabled(e, on):
        if e.name != "고집":  # 바로 스스로 되돌리는 프로그램
            state[e.ident] = on
        return None

    import dataclasses

    monkeypatch.setattr(startup, "list_entries", lambda: [dataclasses.replace(e, enabled=state[e.ident]) for e in es])
    monkeypatch.setattr(startup, "set_enabled", set_enabled)
    return state


def test_startup_orders(cl, boot, monkeypatch):
    from bangju.core import uninstall

    monkeypatch.setattr(uninstall, "is_admin", lambda: False)  # 시험기는 관리자 권한으로 돈다
    r = cl.ask("tasks.startup")["result"]
    rows = {x["name"]: x for x in r["rows"]}
    assert r["admin"] is False and rows["모두용"]["lock"] == "admin" and rows["Store"]["lock"] == "policy" and rows["Alpha"]["lock"] == ""
    a, b, c, d = (rows[n]["id"] for n in ("Alpha", "Beta", "모두용", "고집"))
    assert cl.ask("tasks.startup_set", {"items": [a], "on": False})["error"]["code"] == "needs_confirm"
    assert cl.ask("tasks.startup_set", {"items": [a], "on": "x", **OK})["error"]["code"] == "bad_args"
    r = cl.ask("tasks.startup_set", {"items": [a, b, c, d, "user_run|없음"], "on": False, **OK})["result"]
    assert r["changed"] == 1 and boot[a] is False and boot[c] is True, "이미 꺼진 것은 그대로, 관리자 것은 건드리지 않는다"
    assert {x["name"] for x in r["failed"]} == {"모두용", "없음", "고집"}
    assert "그대로예요" in next(x["why"] for x in r["failed"] if x["name"] == "고집")
    assert Settings.load().startup_off == sorted([a, d])
    boot[a] = True  # 그 프로그램이 스스로 다시 켬
    rows = {x["name"]: x for x in cl.ask("tasks.startup")["result"]["rows"]}
    assert rows["Alpha"]["again"] is True and rows["Beta"]["again"] is False
    assert cl.ask("tasks.startup_set", {"items": [b], "on": True, **OK})["result"] == {"changed": 1, "failed": []}
    assert boot[b] is True
    monkeypatch.setattr(uninstall, "is_admin", lambda: True)  # 방주를 관리자 권한으로 켰을 때는 모든 사용자용도 바꾼다 (정책은 그대로)
    r = cl.ask("tasks.startup")["result"]
    assert r["admin"] is True and {x["name"]: x["lock"] for x in r["rows"]}["모두용"] == ""
    r = cl.ask("tasks.startup_set", {"items": [c, rows["Store"]["id"]], "on": False, **OK})["result"]
    assert r["changed"] == 1 and boot[c] is False and "정책" in r["failed"][0]["why"]


def test_window_startup_page_uses_the_same_code(counter, boot, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QMessageBox

    from bangju.ui.tasks_tab import TaskPanel, TasksTab

    said = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: said.append(a[2]))
    s = Settings.load()
    panel = TaskPanel()
    tab = TasksTab(s, panel)
    if not tab.ok:
        pytest.skip("psutil 이 없다")
    tab.load_startup()
    for i in range(tab.st_tree.topLevelItemCount()):
        it = tab.st_tree.topLevelItem(i)
        if it.text(1) in ("Alpha", "고집"):
            it.setCheckState(0, Qt.CheckState.Unchecked)
    tab._apply_startup()
    assert boot["user_run|Alpha"] is False and s.startup_off == ["user_run|Alpha", "user_run|고집"]
    assert "1개는 바꿨어요" in said[0] and "고집: 써 넣었는데" in said[0]
    tab.deleteLater()
    panel.deleteLater()


@pytest.mark.skipif(os.name != "nt", reason="진짜 레지스트리")
def test_startup_with_the_real_registry(cl):
    import winreg

    name = "MoaBangjuTest1160"
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, startup.RUN) as h:
        winreg.SetValueEx(h, name, 0, winreg.REG_SZ, '"C:\\Windows\\notepad.exe"')
    try:
        row = next(r for r in cl.ask("tasks.startup")["result"]["rows"] if r["name"] == name)
        assert row["on"] and row["lock"] == ""
        for on in (False, True):
            assert cl.ask("tasks.startup_set", {"items": [row["id"]], "on": on, **OK})["result"] == {"changed": 1, "failed": []}
            now = next(r for r in cl.ask("tasks.startup")["result"]["rows"] if r["name"] == name)
            assert now["on"] is on and now["again"] is False
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, startup.RUN) as h:
            assert winreg.QueryValueEx(h, name)[0].endswith('notepad.exe"'), "등록은 그대로"
    finally:
        for path in (startup.RUN, startup.APPROVED + "\\Run"):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as h:
                    winreg.DeleteValue(h, name)
            except OSError:
                pass
