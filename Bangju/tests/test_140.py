"""1.4.0: 로드맵 A 2단계 — 기록 주문(목록·파일·맞추기·되돌리기·휴지통으로), changed 알림(기록·창),
닫은 창 놓아주기와 창이 없어진 뒤에 도는 예약(1.3.0 error.log 의 GalleryView 오류),
방주 창 [되돌리기]를 계산대 주문으로 옮겨도 결과가 그대로인지(옮기기 전후 비교)."""

import os
import pathlib
import re
import shutil
import sys
import time

import pytest

from test_130 import Client, _app, _wait, counter  # noqa: F401 — counter 는 고정 장치

HERE = pathlib.Path(__file__).resolve().parent


def _errors(monkeypatch):
    """Qt 가 부른 파이썬 함수에서 난 오류 (방주는 이것을 error.log 에 적는다)."""
    errs: list[str] = []
    monkeypatch.setattr(sys, "excepthook", lambda t, v, tb: errs.append(f"{t.__name__}: {v}"))
    return errs


def _pump(app, secs):
    t = time.time()
    while time.time() - t < secs:
        app.processEvents()
        time.sleep(0.01)


@pytest.fixture
def world(counter, tmp_path, monkeypatch):
    """보관함을 tmp 아래에 두는 기록 + 가짜 휴지통 (보낸 것은 지우고 적어 둔다)."""
    app, c = counter
    from bangju.core import journal
    from bangju.engine.menu import history
    from bangju.paths import app_data_dir

    drive = tmp_path / "drive"
    db = str(app_data_dir() / "journal.db")
    monkeypatch.setattr(history, "_journal",
                        lambda s=None: journal.Journal(db, "_정리대기", root_override=str(drive)))
    sent: list[str] = []

    def fake_send(paths, silent=False):
        for p in paths:
            sent.append(p)
            (shutil.rmtree if os.path.isdir(p) else os.remove)(p)

    monkeypatch.setattr(journal.recycle, "send_to_recycle_bin", fake_send)
    # 가짜 휴지통에 보낸 것은 진짜 휴지통에 없다 → 윈도우에서 맞추기가 '영구 삭제'로 바꾸지 않게 휴지통은 '못 읽음'으로
    monkeypatch.setattr(journal.recycle, "recycle_bin_index", lambda root: None)

    def make(name, n=2, dest=None, reason="시험"):
        srcs = []
        for i in range(n):
            p = tmp_path / "src" / name / f"파일 {i}.txt"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"x" * (10 + i))
            srcs.append(p)
        j = journal.Journal(db, "_정리대기", root_override=str(drive))
        items = [journal.MoveItem(str(p), p.stat().st_size, reason,
                                  dest=str(pathlib.Path(dest) / p.name) if dest else None) for p in srcs]
        bid, r = j.move_files("duplicates", f"지우기 {name}", items)
        ids = [m.id for m in j.moves(bid)]
        j.close()
        assert r.ok == n
        return bid, srcs, ids

    def jr():
        return journal.Journal(db, "_정리대기", root_override=str(drive))

    return app, c, make, sent, jr


def _job_end(cl, job_id, secs=20.0):
    return cl.wait_for(lambda m: m.get("job") == job_id and m.get("event") in ("job.done", "job.failed"), secs)


# ---------------------------------------------------------------- 기록이 바뀌면 알림
def test_journal_change_hook_only_when_something_changed(tmp_path):
    from bangju.core import journal

    calls = []

    def fn():
        calls.append(1)

    journal.add_change_hook(fn)
    try:
        j = journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "d"))
        assert calls == []  # 처음 열 때(표 만들기)는 알리지 않는다
        f = tmp_path / "a.txt"
        f.write_text("x")
        bid, _r = j.move_files("duplicates", "t", [journal.MoveItem(str(f), 1)])
        n = len(calls)
        assert n >= 1
        assert j.verify() == 0 and len(calls) == n  # 바뀐 것이 없으면 알리지 않는다 (모아↔방주가 서로 부르며 돌지 않게)
        os.remove(j.moves(bid)[0].dst)
        assert j.verify() == 1 and len(calls) > n
        j.close()
    finally:
        journal.remove_change_hook(fn)


def test_place_of_moved_to_core_same_answers():
    from bangju.core.journal import MoveRow, place_of
    from bangju.ui import history_tab

    assert history_tab.place_of is place_of  # 방주 창과 모아 기록 화면이 같은 판단
    row = lambda state, action="quarantine", reason="": MoveRow(1, "b", "s", "d", 1, reason, state, "", action)  # noqa: E731
    assert place_of(row("moved")) == "held"
    assert place_of(row("moved", "move")) == "moved_out"
    assert place_of(row("moved", "move", "이름 바꾸기")) == "renamed"
    assert [place_of(row(s)) for s in ("emptied", "purged", "restored", "missing", "failed")] == \
        ["bin", "purged", "restored", "missing", "failed"]


# ---------------------------------------------------------------- 읽기 주문
def test_history_list_places_items_and_verify(world, tmp_path):
    app, c, make, sent, jr = world
    a, a_src, a_ids = make("가", 3)
    b, _b_src, _b_ids = make("나", 1, dest=tmp_path / "옮긴 곳")
    j = jr()
    j.restore_moves(j.moves_by_ids([a_ids[0]]))
    j.recycle_moves(j.moves_by_ids([a_ids[1]]))
    j.close()

    cl = Client(app, c.test_name)
    r = cl.ask("history.list", {"limit": 10})["result"]
    by = {it["id"]: it for it in r["items"]}
    assert by[a]["places"] == {"restored": {"count": 1, "size": 10}, "bin": {"count": 1, "size": 11},
                               "held": {"count": 1, "size": 12}}
    assert by[b]["places"] == {"moved_out": {"count": 1, "size": 10}}
    assert by[a]["kept"] == 0 and 0 <= by[a]["age_days"] < 1
    assert r["retention_days"] >= 1 and isinstance(r["auto_recycle"], bool) and r["quarantine_name"]

    it = cl.ask("history.items", {"batch": a})["result"]
    assert it["total"] == 3 and [x["place"] for x in it["items"]] == ["restored", "bin", "held"]
    assert it["items"][2]["name"] == "파일 2.txt" and it["items"][2]["src"] == str(a_src[2])
    held = cl.ask("history.items", {"batch": a, "place": "held"})["result"]
    assert held["total"] == 1 and held["items"][0]["id"] == a_ids[2]
    page = cl.ask("history.items", {"batch": a, "offset": 1, "limit": 1})["result"]
    assert page["offset"] == 1 and len(page["items"]) == 1 and page["items"][0]["id"] == a_ids[1]
    assert cl.ask("history.items", {})["error"]["code"] == "bad_args"
    assert cl.ask("history.items", {"batch": a, "place": "어딘가"})["error"]["code"] == "bad_args"

    # 탐색기에서 직접 지운 것 → 맞추기
    os.remove(held["items"][0]["dst"])
    assert cl.ask("history.verify")["result"] == {"changed": 1}
    assert cl.ask("history.verify")["result"] == {"changed": 0}
    r = cl.ask("history.list")["result"]
    assert {it["id"]: it for it in r["items"]}[a]["places"]["missing"]["count"] == 1
    cl.close()


# ---------------------------------------------------------------- 되돌리기·휴지통으로 (모아가 주문)
def test_restore_needs_confirm_runs_as_job_and_tells_changed(world):
    app, c, make, sent, jr = world
    bid, srcs, ids = make("다", 2)
    assert not any(p.exists() for p in srcs)
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "시험"})
    assert cl.ask("history.restore", {"batches": [bid]})["error"]["code"] == "needs_confirm"
    assert cl.ask("history.restore", {"confirmed": True})["error"]["code"] == "bad_args"  # 고른 것 없음 → 바로 답
    r = cl.ask("history.restore", {"batches": [bid], "confirmed": True})
    job = r["result"]["job"]
    prog = cl.wait_for(lambda m: m.get("event") == "job.progress" and m.get("job") == job)
    assert prog["total"] == 2 and prog["text"] == "원래 위치로 되돌리는 중"
    done = _job_end(cl, job)
    assert done["event"] == "job.done", done
    res = done["result"]
    assert res["asked"] == 2 and res["ok"] == 2 and res["bytes"] == 21 and res["failed"] == [] and res["failed_count"] == 0
    assert all(p.exists() for p in srcs)
    ch = cl.wait_for(lambda m: m.get("event") == "changed" and m.get("what") == "history")
    assert ch == {"event": "changed", "what": "history"}
    # 되돌릴 게 없으면 일이 실패로 끝나며 까닭을 알려 준다
    r = cl.ask("history.restore", {"moves": ids, "confirmed": True})
    end = _job_end(cl, r["result"]["job"])
    assert end["event"] == "job.failed" and end["error"]["code"] == "bad_args" and "되돌릴 파일이 없어요" in end["error"]["message"]
    cl.close()


def test_recycle_only_held_with_places_and_reasons(world, tmp_path):
    app, c, make, sent, jr = world
    a, _a_src, a_ids = make("라", 3)
    b, _b_src, _b_ids = make("마", 1, dest=tmp_path / "옮긴 곳")
    j = jr()
    j.restore_moves(j.moves_by_ids([a_ids[0]]))
    j.close()
    cl = Client(app, c.test_name)
    cl.ask("hello")
    assert cl.ask("history.recycle", {"batches": [a]})["error"]["code"] == "needs_confirm"
    r = cl.ask("history.recycle", {"batches": [a], "places": ["held"], "confirmed": True})
    done = _job_end(cl, r["result"]["job"])
    assert done["event"] == "job.done" and done["result"]["ok"] == 2 and done["result"]["asked"] == 2
    assert len(sent) == 2 and all("_정리대기" in p for p in sent)
    r = cl.ask("history.list")["result"]
    assert {it["id"]: it for it in r["items"]}[a]["places"] == {"restored": {"count": 1, "size": 10},
                                                                "bin": {"count": 2, "size": 23}}
    # 이미 휴지통 → 까닭, 다른 폴더로 옮긴 것 → 까닭, 영구 삭제는 하지 않는다
    end = _job_end(cl, cl.ask("history.recycle", {"moves": a_ids[1:], "confirmed": True})["result"]["job"])
    # (1.5.0부터 모아에도 영구 삭제가 있어서 '방주 창에서' 대신 Shift+Delete 안내)
    assert end["event"] == "job.failed" and "이미 휴지통" in end["error"]["message"] and "영구 삭제" in end["error"]["message"]
    end = _job_end(cl, cl.ask("history.recycle", {"batches": [b], "confirmed": True})["result"]["job"])
    assert end["event"] == "job.failed" and "자동 분류로 옮기거나" in end["error"]["message"]
    assert len(sent) == 2
    assert cl.ask("history.recycle", {"moves": ["둘"], "confirmed": True})["error"]["code"] == "bad_args"
    assert cl.ask("history.recycle", {"moves": [1], "places": ["어딘가"], "confirmed": True})["error"]["code"] == "bad_args"
    cl.close()


def test_history_jobs_do_not_overlap_and_cannot_be_cancelled(world, monkeypatch):
    app, c, make, sent, jr = world
    from bangju.engine import menu

    bid, _srcs, _ids = make("바", 1)
    item = menu.items()["history.restore"]
    monkeypatch.setattr(item, "func", lambda args, ctx: (time.sleep(1.0), {"ok": 0})[1])
    cl = Client(app, c.test_name)
    cl.ask("hello")
    job = cl.ask("history.restore", {"batches": [bid], "confirmed": True})["result"]["job"]
    busy = cl.ask("history.recycle", {"batches": [bid], "confirmed": True})["error"]
    assert busy["code"] == "busy" and "끝난 뒤에" in busy["message"] and "중지" not in busy["message"]
    stop = cl.ask("job.cancel", {"job": job})["error"]
    assert stop["code"] == "busy" and "멈출 수는 없어요" in stop["message"]
    card = {m["cmd"]: m for m in cl.ask("hello")["result"]["menu"]}
    assert card["history.restore"]["cancel"] is False and card["games.scan"]["cancel"] is True
    assert card["history.restore"]["changes"] == "files" and card["history.items"]["changes"] == "none"
    assert _job_end(cl, job)["event"] == "job.done"
    cl.close()


# ---------------------------------------------------------------- 창 알림 · 닫은 창 놓아주기
def test_gallery_deleted_before_its_redraw_is_quiet(monkeypatch):
    """1.3.0 사용자 error.log: 'Internal C++ object (GalleryView) already deleted' (_resync).
    목록이 지워져 다시 그리기를 예약한 뒤, 그 전에 큰 아이콘 칸이 없어져도 오류가 없어야 한다."""
    import shiboken6
    from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem

    from bangju.ui import thumbs
    from bangju.ui.gallery import GalleryView

    app = _app()
    errs = _errors(monkeypatch)
    t = QTreeWidget()
    for i in range(3):
        QTreeWidgetItem(t, [f"줄 {i}"])
    g = GalleryView(t, thumbs.ThumbnailService(), lambda it: None)
    g.sync()
    t.clear()  # → _drop → 다시 그리기 예약
    shiboken6.delete(g)  # 예약이 돌기 전에 없어짐 (방주가 닫은 창을 치울 때와 같은 차례)
    _pump(app, 0.3)
    assert errs == []


def test_deferred_calls_are_tied_to_their_widget():
    """창이 없어진 뒤에 예약이 돌지 않게: QTimer.singleShot 은 모두 기준 객체(context)를 준다 (트레이 앱 빼고)."""
    bad = []
    for p in sorted((HERE.parent / "bangju").rglob("*.py")):
        if p.name == "watch_app.py":
            continue
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if "QTimer.singleShot(" in line and not re.search(r"QTimer\.singleShot\(\s*[0-9_]+\s*,\s*\w+\s*,", line):
                bad.append(f"{p.name}:{i}: {line.strip()}")
    assert not bad, bad


def test_window_events_and_closed_window_dropped_quietly(counter, monkeypatch):
    app, c = counter
    errs = _errors(monkeypatch)
    from PySide6.QtWidgets import QTreeWidgetItem

    from bangju.engine import counter as cmod
    from bangju.ui.gallery import GalleryView
    from bangju.ui.main_window import MainWindow

    made = []

    def factory(tab):
        w = MainWindow(initial_tab=tab)
        w.show()
        made.append(w)
        return w

    c.window_factory = factory
    cl = Client(app, c.test_name)
    cl.ask("hello")
    cl.ask("show", {"tab": "dup"}, secs=30)
    ev = cl.wait_for(lambda m: m.get("event") == "changed" and m.get("what") == "window")
    assert ev["window"] is True
    win = made[0]
    for g in win.findChildren(GalleryView):  # 큰 아이콘 칸이 비추는 목록에 줄을 넣어 둔다 (지울 때 다시 그리기 예약)
        for i in range(3):
            QTreeWidgetItem(g.tree, [f"묶음 {i}"])
        g.sync()
    win.close()
    app.processEvents()
    ev = cl.wait_for(lambda m: m.get("event") == "changed" and m.get("what") == "window")
    assert ev["window"] is False and c.closed_window is win and c.engine_mode is True

    c._check_idle()  # 10초가 안 지났으면 그대로 둔다
    assert c.closed_window is win
    monkeypatch.setattr(cmod, "CLOSED_DROP_SECONDS", 0)
    c._check_idle()
    assert c.closed_window is None
    _pump(app, 1.0)
    assert errs == [], errs
    assert cl.ask("ping")["result"] == {"tab": "", "window": False}

    # 다시 열기도 그대로
    r = cl.ask("show", {"tab": "history"}, secs=30)
    assert r["result"]["tab"] == "history" and len(made) == 2
    cl.close()
    assert _wait(app, lambda: not c.clients)
    made[1].close()
    app.processEvents()
    app.setQuitOnLastWindowClosed(True)
    assert errs == [], errs


def test_closed_window_with_running_job_is_kept(counter, monkeypatch):
    app, c = counter
    from bangju.engine import counter as cmod

    class Win:
        busy = True

        def is_busy(self):
            return self.busy

        def deleteLater(self):
            self.deleted = True

    w = Win()
    c.closed_window = w
    c._closed_at = 0
    monkeypatch.setattr(cmod, "CLOSED_DROP_SECONDS", 0)
    c._drop_quiet_closed_window()
    assert c.closed_window is w  # 그 창이 맡긴 일이 끝날 때까지 기다린다
    w.busy = False
    c._drop_quiet_closed_window()
    assert c.closed_window is None and w.deleted


# ---------------------------------------------------------------- 방주 창 [기록] (옮기기 전후 비교)
def _snapshot(root: pathlib.Path, db: str) -> dict:
    """파일 트리(상대 경로·내용)와 기록(상대 경로·상태·메모)."""
    import sqlite3

    def norm(text: str) -> str:  # 판마다 다른 곳(폴더 이름·작업 시각)은 같은 이름으로
        # 보관함 안에는 원래 경로가 드라이브 글자만 바뀌어 들어간다 (리눅스 /tmp/… → tmp/…, 윈도우 D:\\a\\… → D\\a\\…)
        for v in (str(root), str(root).replace(":", "").lstrip("/\\")):
            text = text.replace(v, "<판>")
        text = re.sub(r"\d{4}-\d{2}-\d{2}([\\/])\d{6}(-\d+)? ", r"<날짜>\1<시각> ", text)  # 1.5.1부터의 보관함 폴더 이름
        return re.sub(r"\d{8}-\d{6}(-\d+)?", "<작업>", text)

    files = {}
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.suffix != ".db" and not p.name.endswith("-journal"):
            files[norm(str(p))] = p.read_bytes()
    con = sqlite3.connect(db)
    rows = [(norm(s), norm(d), st, norm(note))
            for s, d, st, note in con.execute("SELECT src, dst, state, note FROM moves ORDER BY id")]
    con.close()
    return {"files": files, "rows": rows}


def _setup_restore_world(root: pathlib.Path):
    """되돌리기 전후 비교용: 보통 파일 2개, 원래 위치에 같은 이름이 새로 생긴 파일, 보관함에서 없어진 파일,
    폴더 하나, 다른 폴더로 옮긴 파일."""
    from bangju.core import journal

    data = root / "data"
    data.mkdir(parents=True)
    os.environ["BANGJU_DATA_DIR"] = str(data)
    src = root / "src"
    (src / "폴더" / "안").mkdir(parents=True)
    names = ["보통 1.txt", "보통 2.txt", "같은 이름.txt", "없어질 것.txt"]
    for i, n in enumerate(names):
        (src / n).write_bytes(b"a" * (5 + i))
    (src / "폴더" / "안" / "속.txt").write_bytes(b"in")
    (src / "옮길 것.txt").write_bytes(b"move")
    j = journal.Journal(str(data / "journal.db"), "_정리대기", root_override=str(root / "drive"))
    items = [journal.MoveItem(str(src / n), (src / n).stat().st_size, "시험") for n in names]
    items.append(journal.MoveItem(str(src / "폴더"), 2, "시험"))
    bid, r = j.move_files("duplicates", "비교", items)
    bid2, r2 = j.move_files("rules", "옮기기", [journal.MoveItem(str(src / "옮길 것.txt"), 4, "규칙",
                                                              dest=str(root / "옮긴 곳" / "옮길 것.txt"))])
    assert r.ok == 5 and r2.ok == 1
    (src / "같은 이름.txt").write_bytes(b"new one")  # 원래 위치에 새 파일 → 되돌리면 (1)
    rows = j.moves(bid) + j.moves(bid2)
    os.remove([m.dst for m in rows if m.src.endswith("없어질 것.txt")][0])  # 보관함에서 없어짐 → 실패
    ids = [m.id for m in rows]
    j.close()
    return ids, str(data / "journal.db")


def test_restore_same_result_as_before_move(counter, tmp_path, monkeypatch):
    """옮기기 전(RestoreThread)과 옮긴 뒤(계산대 history.restore)를 같은 판으로 돌려 결과·파일·기록이 같은지."""
    app, c = counter
    from bangju.engine import menu
    from bangju.settings import Settings
    from bangju.ui.workers import RestoreThread

    old_env = os.environ.get("BANGJU_DATA_DIR")
    try:
        # 전: 1.3.0 의 웨이터
        a = tmp_path / "전"
        ids_a, db_a = _setup_restore_world(a)
        t = RestoreThread(Settings.load(), ids_a)
        got = []
        t.done.connect(got.append)
        t.run()
        old = got[0]
        snap_a = _snapshot(a, db_a)

        # 뒤: 계산대 주문 (방주 창도 모아도 이 길)
        b = tmp_path / "뒤"
        ids_b, db_b = _setup_restore_world(b)
        item = menu.items()["history.restore"]
        ends = []
        c.jobs.event.connect(lambda ev: ev.get("event") in ("job.done", "job.failed") and ends.append(ev))
        job = c.jobs.start(item, item.pre({"moves": ids_b, "confirmed": True}))
        assert _wait(app, lambda: ends)
        assert ends[0]["job"] == job.id and ends[0]["event"] == "job.done", ends
        new = ends[0]["result"]
        snap_b = _snapshot(b, db_b)
    finally:
        if old_env is None:
            os.environ.pop("BANGJU_DATA_DIR", None)
        else:
            os.environ["BANGJU_DATA_DIR"] = old_env

    def rel(p, root):
        return p.replace(str(root), "<판>")

    assert (old.ok, old.bytes) == (new["ok"], new["bytes"]) and old.ok == 5
    assert [(rel(p, a), w) for p, w in old.failed] == [(rel(f["path"], b), f["why"]) for f in new["failed"]]
    assert [(rel(p, a), w) for p, w in old.notes] == [(rel(n["path"], b), n["why"]) for n in new["notes"]]
    assert len(old.failed) == 1 and len(old.notes) == 1  # 없어진 것 하나 실패, 같은 이름 하나 (1)
    assert snap_a == snap_b
    assert os.path.join("<판>", "src", "같은 이름 (1).txt") in snap_b["files"]
    assert os.path.join("<판>", "옮긴 곳", "옮길 것.txt") not in snap_b["files"]
    assert [r[2] for r in snap_b["rows"]].count("restored") == 5


def test_history_tab_restore_uses_counter_and_guards(world, monkeypatch):
    app, c, make, sent, jr = world
    from PySide6.QtWidgets import QMessageBox

    from bangju.engine import menu
    from bangju.settings import Settings
    from bangju.ui.history_tab import HistoryTab

    bid, srcs, ids = make("사", 2)
    tab = HistoryTab(Settings.load())
    tab.resize(900, 500)
    tab.show()
    app.processEvents()
    shown = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QMessageBox, "information", lambda _p, title, text, *a, **k: shown.append((title, text)))
    monkeypatch.setattr(QMessageBox, "critical", lambda _p, title, text, *a, **k: shown.append((title, text)))

    tab.tree.selectAll()
    tab._restore_selected()
    assert tab.is_busy()
    assert _wait(app, lambda: not tab.is_busy())
    assert shown[-1][0] == "되돌리기 끝", shown
    assert shown[-1][1].startswith("파일 2개(") and shown[-1][1].endswith("를 원래 위치로 되돌렸어요.")
    assert all(p.exists() for p in srcs)
    assert {m.state for m in tab.moves[bid]} == {"restored"}  # 끝나면 새로 고침

    # 모아가 시킨 기록 일이 돌고 있으면 방주 창은 겹쳐 하지 않는다
    bid2, _s2, _i2 = make("아", 1)
    tab.refresh()
    item = menu.items()["history.recycle"]
    monkeypatch.setattr(item, "func", lambda args, ctx: (time.sleep(0.8), {"ok": 0})[1])
    c.jobs.start(item, item.pre({"batches": [bid2], "confirmed": True}))
    tab.tree.selectAll()
    shown.clear()
    tab._recycle_selected()
    assert shown and "지금 기록 일(휴지통으로 보내기)" in shown[0][1] and sent == []
    shown.clear()
    tab._restore_selected()
    assert shown and "이미 휴지통으로 보내기를 하는 중이에요" in shown[0][1]
    assert _wait(app, lambda: not c.jobs.busy())
    tab.close()


def test_history_tab_refreshes_when_moa_changes_history(world):
    app, c, make, sent, jr = world
    from bangju.settings import Settings
    from bangju.ui.history_tab import HistoryTab

    bid, srcs, _ids = make("자", 2)
    tab = HistoryTab(Settings.load())
    tab.show()
    app.processEvents()
    assert {m.state for m in tab.moves[bid]} == {"moved"}
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    job = cl.ask("history.restore", {"batches": [bid], "confirmed": True})["result"]["job"]
    assert _job_end(cl, job)["event"] == "job.done"
    assert _wait(app, lambda: {m.state for m in tab.moves[bid]} == {"restored"}, 5)
    seen = tab._seen_stat
    _pump(app, 0.6)  # 같은 알림이 또 와도 기록 파일이 안 바뀌었으면 다시 읽지 않는다
    assert tab._seen_stat == seen
    cl.close()
    tab.close()
