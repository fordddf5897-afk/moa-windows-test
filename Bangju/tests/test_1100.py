"""1.10.0: 용량 보기 주문 (usage.places·scan·dir·big·forget) — 모아와 방주 창이 같은 계산을 쓰는 것,
서로 시킨 계산이 보이는 것, 결과 파일을 열어 둔 창이 새 결과로 바꾸는 걸 막지 않는 것, 폴더로 할 일 열기(show action)."""

import os
import time

import pytest

from bangju.core import usage, winfs
from bangju.settings import Settings

from test_130 import Client, _wait, counter  # noqa: F401 — counter 는 고정 장치
from test_140 import _pump


def _w(path, n, when=0):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"x" * n)
    if when:
        os.utime(path, (when, when))


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "자료"
    _w(str(root / "영상" / "a.mp4"), 5000)
    _w(str(root / "영상" / "여행 2026" / "b.mkv"), 7000, 1_700_000_000)
    _w(str(root / "사진" / "d.png"), 1000)
    _w(str(root / "메모.txt"), 10)
    _w(str(root / "게임" / "RPG" / "Game.exe"), 400)
    os.makedirs(root / "게임" / "RPG" / "www")
    return str(root)


def _scan(cl, path, secs=20):
    r = cl.ask("usage.scan", {"path": path})
    assert r["ok"], r
    jid = r["result"]["job"]
    return cl.wait_for(lambda m: m.get("job") == jid and m.get("event") in ("job.done", "job.failed"), secs)


def test_progress_state():
    P = usage.ScanProgress
    assert usage.progress_state(P(note="목록 받는 중"), 0, 1) == (None, "목록 받는 중")
    assert usage.progress_state(P(dirs=2, files=3, bytes=10), 0, 1)[0] is None
    f, t = usage.progress_state(P(dirs=2, files=3, bytes=50), 100, 10)
    assert f == 0.5 and t.startswith("약 50%") and t.endswith("곧 끝나요")
    assert usage.progress_state(P(bytes=10), 100, 60)[1].endswith("남은 시간 약 9분")
    assert usage.progress_state(P(bytes=500), 100, 1)[0] == 0.99, "어림보다 커도 100%라고 하지 않는다"
    assert usage.progress_state(P(top_done=1, top_total=4), 0, 1)[0] == 0.25


def test_orders(counter, tree):
    app, c = counter
    cl = Client(app, c.test_name)
    card = {m["cmd"]: m for m in cl.ask("hello", {"client": "moa"})["result"]["menu"]}
    assert card["usage.scan"]["long"] and card["usage.scan"]["cancel"] and card["usage.scan"]["changes"] == "none"

    r = cl.ask("usage.dir", {"path": tree})
    assert not r["ok"] and r["error"]["reason"] == "no_result"
    assert cl.ask("usage.scan", {"path": tree + "없음"})["error"]["code"] == "not_found"
    assert cl.ask("usage.scan", {})["error"]["code"] == "bad_args"

    ev = _scan(cl, tree)
    assert ev["event"] == "job.done" and ev["result"]["path"] == tree
    prog = [m for m in cl.got if m.get("event") == "job.progress"]
    assert prog and prog[0]["about"] == tree and prog[0]["phase"] == "scan", "첫 알림은 늘 간다"

    d = cl.ask("usage.dir", {"path": tree})["result"]
    assert d["root"] == tree and d["dir"]["size"] == 13410 and d["dir"]["files"] == 5 and d["drive"] is None
    assert [x["name"] for x in d["rows"]] == ["영상", "사진", "게임", "메모.txt"]
    assert [x["type"] for x in d["rows"]] == ["dir", "dir", "dir", "file"]
    assert d["rows"][3]["kind"] == "document" and d["hidden"] == {"count": 0, "size": 0}
    assert d["dir"]["kinds"][0] == ["video", 12000, 2] and [t["name"] for t in d["trail"]] == ["자료"]

    video = d["rows"][0]
    v = cl.ask("usage.dir", {"path": tree, "dir": video["id"], "stamp": d["stamp"]})["result"]
    assert [x["name"] for x in v["rows"]] == ["여행 2026", "a.mp4"]
    assert [t["name"] for t in v["trail"]] == ["자료", "영상"]
    deep = cl.ask("usage.dir", {"path": tree, "at": os.path.join(tree, "게임", "RPG")})["result"]
    assert deep["dir"]["engine"] == "쯔구르 MV" and [t["name"] for t in deep["trail"]] == ["자료", "게임", "RPG"]
    # 그 사이 지운 폴더면 남아 있는 가장 가까운 위 폴더
    near = cl.ask("usage.dir", {"path": tree, "at": os.path.join(tree, "영상", "옛날", "더 안")})["result"]
    assert near["dir"]["name"] == "영상"
    assert cl.ask("usage.dir", {"path": tree, "at": str(tree) + "2"})["result"]["dir"]["name"] == "자료"
    few = cl.ask("usage.dir", {"path": tree, "limit": 2})["result"]
    assert len(few["rows"]) == 2 and few["hidden"] == {"count": 2, "size": 410}

    big = cl.ask("usage.big", {"path": tree, "stamp": d["stamp"], "limit": 2})["result"]["files"]
    assert [(f["name"], f["folder"]) for f in big] == [("b.mkv", os.path.join("영상", "여행 2026")), ("a.mp4", "영상")]
    assert big[0]["mtime"].startswith("2023-11-1")
    here = cl.ask("usage.big", {"path": tree, "dir": video["id"], "stamp": d["stamp"]})["result"]["files"]
    assert [f["folder"] for f in here] == ["여행 2026", ""]

    # 다시 계산하면 번호가 바뀔 수 있다 → 옛 결과의 번호로 물으면 알려 준다
    time.sleep(0.01)
    assert _scan(cl, tree)["event"] == "job.done"
    for cmd in ("usage.dir", "usage.big"):
        r = cl.ask(cmd, {"path": tree, "dir": video["id"], "stamp": d["stamp"]})
        assert not r["ok"] and r["error"]["reason"] == "stale"
    assert cl.ask("usage.dir", {"path": tree, "dir": 99999})["error"]["reason"] == "stale"

    p = cl.ask("usage.places")["result"]
    assert p["last"] == tree and [f["path"] for f in p["folders"]] == [tree]
    assert p["folders"][0]["saved"]["size"] == 13410 and p["folders"][0]["saved"]["dirs"] == 6
    assert all(x["total"] >= x["used"] >= 0 and "saved" in x for x in p["drives"])

    assert cl.ask("usage.forget", {"path": os.path.abspath(os.sep)})["error"]["code"] == "bad_args"
    assert cl.ask("usage.forget", {"path": tree})["ok"]
    assert cl.ask("usage.places")["result"]["folders"] == [] and not os.path.exists(usage.db_path_for(tree))
    assert cl.wait_for(lambda m: m.get("event") == "changed" and m.get("what") == "usage")
    assert os.path.exists(os.path.join(tree, "영상", "a.mp4")), "폴더와 파일은 그대로"
    cl.close()


def test_one_at_a_time_cancel_and_reattach(counter, tree, tmp_path, monkeypatch):
    app, c = counter
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    assert _scan(cl, tree)["event"] == "job.done"
    other = str(tmp_path / "다른 곳")
    os.makedirs(other)
    real = usage._list_disk
    monkeypatch.setattr(usage, "_list_disk", lambda p: (time.sleep(0.15), real(p))[1])
    before = Settings.load().usage_roots
    jid = cl.ask("usage.scan", {"path": tree})["result"]["job"]
    r = cl.ask("usage.scan", {"path": other})
    assert r["error"]["code"] == "busy" and Settings.load().usage_roots == before, "시작하지 못한 곳은 기억하지 않는다"
    assert cl.ask("usage.forget", {"path": tree})["error"]["code"] == "busy"
    jobs = cl.ask("job.list")["result"]["jobs"]
    assert [(j["job"], j["about"]) for j in jobs] == [(jid, tree)], "화면을 다시 열어도 하던 계산을 찾아 붙는다"
    assert cl.ask("usage.dir", {"path": tree})["ok"], "계산하는 동안에도 앞 결과를 볼 수 있다"
    assert cl.ask("job.cancel", {"job": jid})["result"]["cancelled"]
    ev = cl.wait_for(lambda m: m.get("job") == jid and m.get("event") == "job.failed")
    assert ev["error"]["code"] == "cancelled"
    assert cl.ask("usage.dir", {"path": tree})["result"]["dir"]["size"] == 13410, "중지하면 앞 결과 그대로"
    assert not [f for f in os.listdir(usage.results_dir()) if f.endswith(".tmp")]
    cl.close()


def _window(app, c):
    from bangju.ui.main_window import MainWindow

    win = MainWindow()
    c.window_factory = lambda tab=None: win
    if c.window is not win:
        c.attach_window(win)
    return win


def _names(tab):
    top = tab.tree.topLevelItem(0)
    return [top.child(i).text(0) for i in range(top.childCount())] if top else []


def test_window_and_moa_share_one_scan(counter, tree, tmp_path):
    app, c = counter
    s = Settings()
    s.usage_roots = [tree]
    s.save()
    win = _window(app, c)
    tab = win.usage
    try:
        assert winfs.norm(tab.current_root()) == winfs.norm(tree) and tab.db is None
        tab.start_scan()
        assert tab.is_busy() and not tab.btn_scan.isEnabled() and tab.btn_stop.isEnabled()
        assert _wait(app, lambda: not tab._job) and tab.db is not None
        assert _names(tab) == ["영상", "사진", "게임", "메모.txt"] and "계산한 결과" in tab.status.text()
        assert tab.btn_scan.isEnabled() and not tab.btn_stop.isEnabled() and tab.progress.isHidden()

        # 모아가 같은 폴더를 다시 계산: 창은 열어 둔 결과를 놓고, 끝나면 새 결과를 보인다
        cl = Client(app, c.test_name)
        cl.ask("hello", {"client": "moa"})
        _w(os.path.join(tree, "새로", "z.zip"), 90000)
        ev = _scan(cl, tree)
        assert ev["event"] == "job.done", ev
        assert _wait(app, lambda: not tab._job) and _names(tab)[0] == "새로" and not tab.is_busy()

        # 모아가 다른 폴더를 계산: 보던 것은 그대로, '볼 곳'에만 늘어난다. 창을 닫을지 묻지도 않는다(내가 시킨 게 아님)
        other = str(tmp_path / "다른 곳")
        _w(os.path.join(other, "k.bin"), 5)
        seen = []
        c.jobs.event.connect(lambda e: seen.append((tab.status.text(), win.is_busy(), tab.btn_scan.isEnabled())))
        assert _scan(cl, other)["event"] == "job.done"
        assert _wait(app, lambda: not tab._job)
        assert any("모아에서" in t and other in t and not busy and not can for t, busy, can in seen), seen
        assert winfs.norm(tab.current_root()) == winfs.norm(tree) and _names(tab)[0] == "새로"
        texts = [tab.target.itemText(i) for i in range(tab.target.count())]
        assert other in texts and win.settings.usage_roots[:2] == [other, tree], "창이 들고 있는 설정에 적는다"

        # 모아에서 목록에서 빼면 창에서도 빠지고, 보던 것이면 결과를 놓는다
        assert cl.ask("usage.forget", {"path": other})["ok"]
        _pump(app, 0.1)
        assert other not in [tab.target.itemText(i) for i in range(tab.target.count())] and _names(tab)[0] == "새로"
        assert cl.ask("usage.forget", {"path": tree})["ok"]
        _pump(app, 0.1)
        assert not os.path.exists(usage.db_path_for(tree)) and _names(tab) == [] and win.settings.usage_roots == []
        cl.close()
    finally:
        win.close()  # 지켜보는 스레드까지 멈춘다


def test_window_opened_during_moa_scan(counter, tree, monkeypatch):
    app, c = counter
    real = usage._list_disk
    monkeypatch.setattr(usage, "_list_disk", lambda p: (time.sleep(0.4), real(p))[1])
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    jid = cl.ask("usage.scan", {"path": tree})["result"]["job"]
    win = _window(app, c)
    try:
        assert win.usage._job == jid and not win.usage.is_busy() and win.usage.btn_stop.isEnabled()
        assert _wait(app, lambda: not win.usage._job) and _names(win.usage)[0] == "영상"
        # 창에서 [중지]: 모아가 시킨 것도 멈춘다
        win.usage.start_scan()
        win.usage.stop_scan()
        assert _wait(app, lambda: not win.usage._job)
        assert "중지했어요" in win.usage.status.text() and _names(win.usage)[0] == "영상"
        cl.close()
    finally:
        win.close()


def test_show_folder_action(counter, tree):
    app, c = counter
    win = _window(app, c)
    did = []
    win.open_action = lambda a, p: did.append((a, p))
    cl = Client(app, c.test_name)
    try:
        path = os.path.join(tree, "영상", "여행 2026")
        r = cl.ask("show", {"action": "dup", "path": path})
        assert r["ok"] and r["result"] == {"tab": "dup", "window": True}
        assert _wait(app, lambda: did == [("dup", path)], 3), did
        assert cl.ask("show", {"action": "rm", "path": path})["error"]["code"] == "bad_args"
        assert cl.ask("show", {"action": "junk", "path": path + "x"})["error"]["code"] == "not_found"
        assert cl.ask("show", {"tab": "usage"})["result"]["tab"] == "usage"
    finally:
        cl.close()
        win.close()


def test_temperature_program_hint(monkeypatch):
    """꺼져 있을 때: 윈도우를 켤 때 저절로 켜는 방법까지. 이름이 조금 바뀐 새 판도 알아본다."""
    from types import SimpleNamespace as N

    from bangju.core import health

    monkeypatch.setattr(health, "lhm_state", "server_off")
    assert "Run On Windows Startup" in health.lhm_hint(False)
    monkeypatch.setattr(health, "cpu_temp", lambda _running=None: None)
    for exe, on in (("LibreHardwareMonitor.exe", True), ("LibreHardwareMonitor.Windows.Forms.exe", True), ("x.exe", False)):
        snap = health.take(N(sample=lambda d, e=exe: [N(exe_name=e)]))
        assert snap.lhm_running is on
