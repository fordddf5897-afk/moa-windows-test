"""1.3.0: 계산대(engine) — 주문서(JSON 한 줄)·hello 메뉴판·진동벨·긴 일(진행·중지·busy)·확인 필요·나눠 받기,
옛 한 줄 명령, 창을 닫아도 손님이 있으면 계산대가 남는 것, 창 없는 방주(--engine) 프로세스."""

import json
import os
import subprocess
import sys
import time
import uuid

import pytest


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _wait(app, cond, secs=20.0):
    t = time.time()
    while time.time() - t < secs and not cond():
        app.processEvents()
        time.sleep(0.01)
    return cond()


class Client:
    """시험용 손님: 줄을 보내고, 받은 줄(JSON)을 모은다."""

    def __init__(self, app, name):
        from PySide6.QtNetwork import QLocalSocket

        self.app = app
        self.sock = QLocalSocket()
        self.sock.connectToServer(name)
        assert self.sock.waitForConnected(3000), self.sock.errorString()
        self.buf = b""
        self.got: list[dict] = []
        self.next_id = 1

    def pump(self):
        self.app.processEvents()
        if self.sock.bytesAvailable() or self.sock.waitForReadyRead(10):
            self.buf += bytes(self.sock.readAll().data())
        while b"\n" in self.buf:
            line, self.buf = self.buf.split(b"\n", 1)
            if line.strip():
                self.got.append(json.loads(line.decode("utf-8")))

    def send_raw(self, text):
        self.sock.write((text + "\n").encode("utf-8"))
        self.sock.flush()

    def ask(self, cmd, args=None, secs=20.0):
        rid = self.next_id
        self.next_id += 1
        self.send_raw(json.dumps({"id": rid, "cmd": cmd, "args": args or {}}, ensure_ascii=False))
        return self.wait_for(lambda m: m.get("id") == rid, secs)

    def wait_for(self, pred, secs=20.0):
        t = time.time()
        while time.time() - t < secs:
            for m in self.got:
                if pred(m):
                    self.got.remove(m)
                    return m
            self.pump()
            time.sleep(0.005)
        raise AssertionError(f"답이 오지 않았어요. 받은 것: {self.got}")

    def close(self):
        self.sock.abort()


@pytest.fixture
def counter(monkeypatch, tmp_path):
    """다른 시험이 만든 계산대를 닫고, 이 시험만의 파이프 이름으로 새 계산대를 연다."""
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    app = _app()
    from bangju.engine import counter as cmod

    old = cmod.current()
    if old is not None:
        try:
            old.close()
        except RuntimeError:
            pass
    cmod._instance = None
    name = "Bangju-test-" + uuid.uuid4().hex[:10]
    monkeypatch.setattr(cmod, "server_name", lambda: name)
    c = cmod.instance()
    assert c.start()
    c.test_name = name
    yield app, c
    c.jobs.shutdown(3000)
    c.close()
    cmod._instance = None


def _add_menu(cmd, **kw):
    """시험용 메뉴를 잠깐 등록한다 (끝나면 _forget 으로 뺀다)."""
    from bangju.engine import menu

    def deco(fn):
        menu.items()  # 진짜 메뉴를 먼저 불러 둔다
        menu.menu(cmd, kw.pop("title", cmd), **kw)(fn)
        return fn

    return deco


def _forget(*cmds):
    from bangju.engine import menu

    for c in cmds:
        menu._items.pop(c, None)


# ---------------------------------------------------------------- 주문서·메뉴판
def test_hello_menu_card(counter):
    app, c = counter
    from bangju import VERSION

    cl = Client(app, c.test_name)
    r = cl.ask("hello", {"client": "시험", "protocol": 1})
    assert r["ok"] is True
    card = r["result"]
    assert card["app"] == "bangju" and card["name"] == "방주" and card["version"] == VERSION
    assert card["protocol"] == 1 and card["window"] is False and card["pid"] == os.getpid()
    cmds = {m["cmd"]: m for m in card["menu"]}
    for need in ("ping", "show", "job.list", "job.cancel", "job.page", "engine.quit", "history.list",
                 "health.status", "games.scan"):
        assert need in cmds, need
    assert cmds["games.scan"]["long"] is True and cmds["games.scan"]["changes"] == "none"
    assert all(m["changes"] in ("none", "files", "system") for m in card["menu"])
    assert [m["cmd"] for m in card["menu"]] == sorted(cmds)  # 이름 순, 등록에서 저절로
    assert c.clients[next(iter(c.clients))].client == "시험"
    cl.close()


def test_bad_orders(counter):
    app, c = counter
    cl = Client(app, c.test_name)
    cl.send_raw("{이건 JSON 아님")
    r = cl.wait_for(lambda m: m.get("id") is None)
    assert r["ok"] is False and r["error"]["code"] == "bad_args"
    r = cl.ask("없는.주문")
    assert r["error"]["code"] == "unknown_cmd" and "없는.주문" in r["error"]["message"]
    cl.send_raw(json.dumps({"id": 9, "cmd": "history.list", "args": [1, 2]}))
    r = cl.wait_for(lambda m: m.get("id") == 9)
    assert r["error"]["code"] == "bad_args"
    r = cl.ask("history.list", {"limit": "많이"})
    assert r["error"]["code"] == "bad_args"
    # 한 번에 여러 줄을 보내도 다 답한다 (1.1.9 와 같은 규칙)
    cl.send_raw('{"id": 21, "cmd": "ping"}\n{"id": 22, "cmd": "ping"}\n{"id": 23, "cmd": "job.list"}')
    for rid in (21, 22, 23):
        assert cl.wait_for(lambda m, rid=rid: m.get("id") == rid)["ok"] is True
    cl.close()


def test_legacy_lines_same_answers(counter):
    """옛 한 줄 명령: 창이 없으면 {"ok": true, "tab": ""}, 창이 있으면 창이 1.2까지와 같이 처리한다."""
    app, c = counter
    cl = Client(app, c.test_name)
    cl.send_raw("ping")
    assert cl.wait_for(lambda m: "tab" in m) == {"ok": True, "tab": ""}

    calls = []

    class FakeWin:
        def handle_legacy(self, cmd, rest):
            calls.append((cmd, rest))
            return {"ok": True, "tab": "history"}

        def isVisible(self):
            return True

    c.attach_window(FakeWin())
    for line in ("ping", "show dup", "settings watch", "open rename D:\\폴더 이름 있음\\a b"):
        cl.send_raw(line)
        assert cl.wait_for(lambda m: "tab" in m) == {"ok": True, "tab": "history"}
    assert calls == [("ping", ""), ("show", "dup"), ("settings", "watch"), ("open", "rename D:\\폴더 이름 있음\\a b")]
    # 옛 줄은 진동벨을 받지 않는다 (hello 를 안 했으므로)
    assert not c.clients[next(iter(c.clients))].hello
    c.window = None
    cl.close()


def test_legacy_show_makes_window_when_engine(counter):
    app, c = counter
    made = []

    class FakeWin:
        def __init__(self, tab):
            self.tab = tab

        def handle_legacy(self, cmd, rest):
            return {"ok": True, "tab": rest or self.tab or ""}

        def isVisible(self):
            return True

    def factory(tab):
        w = FakeWin(tab)
        made.append(w)
        c.attach_window(w)
        return w

    c.window_factory = factory
    c.engine_mode = True
    cl = Client(app, c.test_name)
    cl.send_raw("ping")  # ping 으로는 창을 안 만든다
    assert cl.wait_for(lambda m: "tab" in m) == {"ok": True, "tab": ""} and not made
    cl.send_raw("show games")
    assert cl.wait_for(lambda m: "tab" in m) == {"ok": True, "tab": "games"}
    assert len(made) == 1 and made[0].tab == "games" and c.engine_mode is False
    r = cl.ask("show", {"tab": "history"})
    assert r["ok"] and r["result"] == {"tab": "history", "window": True} and len(made) == 1
    r = cl.ask("show", {"tab": "없는화면"})
    assert r["error"]["code"] == "bad_args"
    c.window = None
    cl.close()


# ---------------------------------------------------------------- 긴 일
def test_long_job_progress_done_busy_cancel(counter):
    app, c = counter
    from bangju.engine import MenuError  # noqa: F401

    @_add_menu("test.slow", title="천천히 세기", long=True)
    def slow(args, job):
        n = int(args.get("n", 30))
        for i in range(n):
            job.check()
            job.progress(i + 1, n, f"{i + 1}번째")
            time.sleep(args.get("sleep", 0.02))
        return {"counted": n}

    try:
        cl = Client(app, c.test_name)
        cl.ask("hello")
        r = cl.ask("test.slow", {"n": 30, "sleep": 0.02})
        jid = r["result"]["job"]
        # 같은 묶음(test)은 하나씩
        busy = cl.ask("test.slow", {"n": 1})
        assert busy["error"]["code"] == "busy" and "천천히 세기를 하는 중" in busy["error"]["message"]
        lst = cl.ask("job.list")["result"]["jobs"]
        assert [j["job"] for j in lst] == [jid] and lst[0]["title"] == "천천히 세기"
        done = cl.wait_for(lambda m: m.get("event") == "job.done" and m.get("job") == jid)
        assert done["result"] == {"counted": 30} and done["cmd"] == "test.slow"
        progs = [m for m in cl.got if m.get("event") == "job.progress" and m.get("job") == jid]
        cl.got = [m for m in cl.got if m not in progs]
        assert progs and progs[-1]["total"] == 30 and progs[-1]["done"] == 30  # 마지막 진행은 꼭 간다
        assert len(progs) < 30  # 0.2초보다 자주 보내지 않는다

        # 중지
        jid2 = cl.ask("test.slow", {"n": 500, "sleep": 0.01})["result"]["job"]
        cl.wait_for(lambda m: m.get("event") == "job.progress" and m.get("job") == jid2)
        r = cl.ask("job.cancel", {"job": jid2})
        assert r["result"] == {"job": jid2, "cancelled": True}
        failed = cl.wait_for(lambda m: m.get("event") == "job.failed" and m.get("job") == jid2)
        assert failed["error"]["code"] == "cancelled"
        assert cl.ask("job.cancel", {"job": jid2})["result"]["cancelled"] is False  # 이미 끝남
        assert _wait(app, lambda: not c.jobs.busy())
        cl.close()
    finally:
        _forget("test.slow")


def test_events_only_to_hello_clients(counter):
    app, c = counter

    @_add_menu("test.quick_long", long=True)
    def ql(args, job):
        job.progress(1, 1, "끝")
        return {"ok": 1}

    try:
        a = Client(app, c.test_name)
        b = Client(app, c.test_name)
        a.ask("hello")
        jid = b.ask("test.quick_long")["result"]["job"]  # b 는 hello 안 함
        a.wait_for(lambda m: m.get("event") == "job.done" and m.get("job") == jid)
        for _ in range(20):
            b.pump()
        assert not [m for m in b.got if "event" in m]
        c.notify_changed("history")
        assert a.wait_for(lambda m: m.get("event") == "changed")["what"] == "history"
        a.close()
        b.close()
    finally:
        _forget("test.quick_long")


def test_menu_errors_and_crashes_become_answers(counter):
    app, c = counter
    from bangju.engine import MenuError

    @_add_menu("test.bad")
    def bad(args, ctx):
        raise MenuError("not_found", "그런 건 없어요.")

    @_add_menu("test.boom", title="터지기")
    def boom(args, ctx):
        raise ValueError("일부러")

    @_add_menu("test.boom_long", title="길게 터지기", long=True)
    def boom_long(args, job):
        raise ValueError("일부러")

    try:
        cl = Client(app, c.test_name)
        cl.ask("hello")
        assert cl.ask("test.bad")["error"] == {"code": "not_found", "message": "그런 건 없어요."}
        r = cl.ask("test.boom")["error"]
        assert r["code"] == "failed" and "터지기" in r["message"] and "일부러" in r["message"]
        jid = cl.ask("test.boom_long")["result"]["job"]
        f = cl.wait_for(lambda m: m.get("event") == "job.failed" and m.get("job") == jid)
        assert f["error"]["code"] == "failed"
        assert cl.ask("ping")["ok"]  # 계산대는 계속 돈다
        cl.close()
    finally:
        _forget("test.bad", "test.boom", "test.boom_long")


def test_needs_confirm_for_changes(counter):
    app, c = counter
    ran = []

    @_add_menu("test.move", title="옮기기", changes="files")
    def mv(args, ctx):
        ran.append(args)
        return {"moved": 1}

    try:
        cl = Client(app, c.test_name)
        r = cl.ask("test.move", {"what": 1})
        assert r["error"]["code"] == "needs_confirm" and not ran
        r = cl.ask("test.move", {"what": 1, "confirmed": "yes"})  # true 가 아니면 안 된다
        assert r["error"]["code"] == "needs_confirm" and not ran
        r = cl.ask("test.move", {"what": 1, "confirmed": True})
        assert r["result"] == {"moved": 1} and ran
        cl.close()
    finally:
        _forget("test.move")


def test_big_result_paged(counter):
    app, c = counter

    @_add_menu("test.many", long=True)
    def many(args, job):
        return {"items": list(range(1234)), "note": "많음"}

    try:
        cl = Client(app, c.test_name)
        cl.ask("hello")
        jid = cl.ask("test.many")["result"]["job"]
        done = cl.wait_for(lambda m: m.get("event") == "job.done" and m.get("job") == jid)["result"]
        assert done["total_items"] == 1234 and done["items"] == list(range(500)) and done["note"] == "많음"
        rid = done["result_id"]
        p = cl.ask("job.page", {"result_id": rid, "offset": 500, "limit": 500})["result"]
        assert p["items"] == list(range(500, 1000)) and p["total_items"] == 1234
        p = cl.ask("job.page", {"result_id": rid, "offset": 1200, "limit": 9999})["result"]
        assert p["items"] == list(range(1200, 1234))
        assert cl.ask("job.page", {"result_id": "r없음"})["error"]["code"] == "not_found"
        cl.close()
    finally:
        _forget("test.many")


# ---------------------------------------------------------------- 진짜 메뉴
def test_history_list_reads_journal(counter, tmp_path):
    app, c = counter
    from bangju.core.journal import Journal, MoveItem
    from bangju.paths import app_data_dir

    f = tmp_path / "버릴 파일.txt"
    f.write_text("안녕", encoding="utf-8")
    j = Journal(str(app_data_dir() / "journal.db"), "_정리대기", root_override=str(tmp_path / "보관"))
    bid, res = j.move_files("duplicates", "시험 지우기", [MoveItem(str(f), f.stat().st_size, "")])
    j.close()
    assert res.ok == 1
    cl = Client(app, c.test_name)
    r = cl.ask("history.list", {"limit": 10})["result"]
    assert r["total_batches"] == 1
    item = r["items"][0]
    assert item["id"] == bid and item["title"] == "시험 지우기" and item["kind"] == "duplicates"
    assert item["files"] == 1 and item["active"] == 1 and item["size"] == len("안녕".encode("utf-8"))
    assert r["total_items"] == 1
    cl.close()


def test_health_status_answers(counter):
    app, c = counter
    cl = Client(app, c.test_name)
    r = cl.ask("health.status", secs=30)
    assert r["ok"], r
    h = r["result"]
    assert h["memory"]["total"] >= 0 and "cpu_pct" in h and isinstance(h["alerts"], list)
    assert h["disk"]["total"] > 0
    cl.close()


def _make_game(root, name="쯔구르 게임"):
    g = root / name
    g.mkdir(parents=True)
    (g / "RPG_RT.exe").write_bytes(b"MZ" + b"\0" * 100)
    (g / "RPG_RT.ldb").write_bytes(b"\0" * 10)
    (g / "Save01.lsd").write_bytes(b"\0" * 10)
    return g


def test_games_scan_real(counter, tmp_path):
    app, c = counter
    root = tmp_path / "게임들"
    _make_game(root)
    cl = Client(app, c.test_name)
    cl.ask("hello")
    # 게임 폴더를 안 정했으면 알려 준다
    r = cl.ask("games.scan")
    assert r["error"]["code"] == "bad_args" and "게임 폴더" in r["error"]["message"]
    jid = cl.ask("games.scan", {"roots": [str(root), str(tmp_path / "없는 폴더")]})["result"]["job"]
    done = cl.wait_for(lambda m: m.get("event") == "job.done" and m.get("job") == jid, 30)["result"]
    assert done["total_items"] == 1
    g = done["items"][0]
    assert g["path"].endswith("쯔구르 게임") and "쯔구르" in g["engine"], g
    assert done["missing_roots"] == [str(tmp_path / "없는 폴더")]
    cl.close()


# ---------------------------------------------------------------- 창을 닫을 때
def test_window_close_keeps_engine_only_with_hello_client(counter, tmp_path):
    app, c = counter
    from bangju.ui.main_window import MainWindow

    win = MainWindow()
    win.show()
    app.processEvents()
    assert c.window is win and win.server is c and c.is_listening()
    assert win.handle_legacy("ping", "")["ok"] is True

    # 손님이 없으면 1.2까지처럼 같이 끝난다
    win.close()
    app.processEvents()
    assert c.window is None and c.engine_mode is False and app.quitOnLastWindowClosed() is True

    # hello 한 손님(모아)이 붙어 있으면 창만 닫고 계산대는 남는다
    made = []

    def factory(tab):
        w = MainWindow(initial_tab=tab)
        w.show()
        made.append(w)
        return w

    c.window_factory = factory
    cl = Client(app, c.test_name)
    cl.ask("hello")
    r = cl.ask("show", {"tab": "history"}, secs=30)
    assert r["ok"] and r["result"]["tab"] == "history" and len(made) == 1 and c.window is made[0]
    assert cl.ask("hello")["result"]["window"] is True
    assert cl.ask("engine.quit")["error"]["code"] == "busy"  # 창이 열려 있으면 안 끈다
    made[0].close()
    app.processEvents()
    assert c.window is None and c.engine_mode is True and c.closed_window is made[0]
    assert app.quitOnLastWindowClosed() is False
    assert cl.ask("ping")["result"] == {"tab": "", "window": False}

    # 다시 show → 새 창 (닫은 창은 놓아준다)
    r = cl.ask("show", {"tab": "games"}, secs=30)
    assert r["result"]["tab"] == "games" and len(made) == 2 and c.closed_window is None
    cl.close()
    assert _wait(app, lambda: not c.clients)
    made[1].close()  # 이제 손님이 없다 → 같이 끝나는 쪽
    app.processEvents()
    assert app.quitOnLastWindowClosed() is True
    app.setQuitOnLastWindowClosed(True)


def test_server_close_drops_clients_so_restart_quits(counter):
    """다시 켜기·관리자 권한(self.server.close()) 뒤에 창을 닫으면 손님이 있어도 같이 끝난다."""
    app, c = counter

    class FakeWin:
        def isVisible(self):
            return True

    w = FakeWin()
    c.attach_window(w)
    cl = Client(app, c.test_name)
    cl.ask("hello")
    c.close()
    assert not c.clients and not c.is_listening()
    assert c.window_closing(w) is False
    assert c.start()  # 실패했을 때처럼 다시 열 수 있다
    cl.close()


def test_idle_engine_quits_by_itself(counter, monkeypatch):
    app, c = counter
    from bangju.engine import counter as cmod

    quits = []
    monkeypatch.setattr(c, "quit_engine", lambda: quits.append(1))
    monkeypatch.setattr(cmod, "IDLE_QUIT_SECONDS", 0)
    c._check_idle()
    assert not quits  # 엔진으로 도는 중이 아니면 안 끝남
    c.engine_mode = True
    cl = Client(app, c.test_name)
    assert _wait(app, lambda: bool(c.clients))
    c._check_idle()
    assert not quits  # 손님이 있으면 안 끝남
    cl.close()
    assert _wait(app, lambda: not c.clients)
    c._idle_since = 0
    c._check_idle()
    assert quits == [1]


def test_eul():
    from bangju.engine import eul

    assert eul("게임 찾기") == "게임 찾기를" and eul("기록") == "기록을" and eul("ABC") == "ABC을(를)"


# ---------------------------------------------------------------- 창 없는 방주 프로세스
def test_engine_process_end_to_end(tmp_path):
    """python -m bangju --engine: 창 없이 켜져서 hello·게임 찾기에 답하고, 두 번째 --engine 은 바로 끝나고,
    engine.quit 으로 꺼진다. 윈도우 시험에서는 진짜 이름 있는 파이프(현재 사용자만)로 돈다."""
    app = _app()
    user = "bangjutest" + uuid.uuid4().hex[:8]
    env = dict(os.environ, BANGJU_DATA_DIR=str(tmp_path / "appdata"), QT_QPA_PLATFORM="offscreen",
               LOGNAME=user, USER=user, LNAME=user, USERNAME=user, PYTHONUTF8="1")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    games = tmp_path / "게임"
    _make_game(games)
    p = subprocess.Popen([sys.executable, "-m", "bangju", "--engine"], cwd=root, env=env)
    name = "Bangju-main-" + user
    try:
        cl = None
        t = time.time()
        while time.time() - t < 30 and cl is None:
            try:
                cl = Client(app, name)
            except AssertionError:
                time.sleep(0.3)
        assert cl is not None, "엔진이 30초 안에 안 켜졌어요"
        card = cl.ask("hello", {"client": "시험"})["result"]
        assert card["window"] is False and card["pid"] == p.pid
        # 두 번째 --engine 은 이미 켜진 것을 보고 바로 끝난다
        p2 = subprocess.run([sys.executable, "-m", "bangju", "--engine"], cwd=root, env=env, timeout=60)
        assert p2.returncode == 0
        jid = cl.ask("games.scan", {"roots": [str(games)]})["result"]["job"]
        done = cl.wait_for(lambda m: m.get("event") == "job.done" and m.get("job") == jid, 60)
        assert done["result"]["total_items"] == 1
        cl.send_raw("ping")  # 옛 줄도
        assert cl.wait_for(lambda m: "tab" in m) == {"ok": True, "tab": ""}
        assert cl.ask("engine.quit")["result"] == {"quitting": True}
        assert p.wait(30) == 0
        cl.close()
    finally:
        if p.poll() is None:
            p.kill()
            p.wait(10)
