"""1.13.0: 이름 바꾸기 주문 (rename.*) — 모아 안의 이름 바꾸기와 방주 창이 같은 함수로."""

import os
import time
from datetime import datetime

import pytest

from bangju.core import gamecache, journal, renamer, winfs

from test_130 import Client, counter  # noqa: F401 — counter 는 고정 장치
from test_1110b import disk  # noqa: F401 — 작은 PC


def _files(d, names, t0=1_700_000_000):
    d.mkdir(parents=True, exist_ok=True)
    out = []
    for i, n in enumerate(names):
        (d / n).write_bytes(b"x" * (10 - i))
        os.utime(d / n, (t0 + i * 60, t0 + i * 60))
        out.append(str(d / n))
    return out


def _job(cl, cmd, args):
    r = cl.ask(cmd, args)
    if not r["ok"]:
        return r
    ev = cl.wait_for(lambda m: m.get("job") == r["result"]["job"] and m.get("event") in ("job.done", "job.failed"))
    return ev


def test_card_and_bad_args(counter, tmp_path):
    app, c = counter
    cl = Client(app, c.test_name)
    card = {m["cmd"]: m for m in cl.ask("hello", {"client": "moa"})["result"]["menu"]}
    a = card["rename.apply"]
    assert a["changes"] == "files" and a["long"] and a["cancel"] is False and "who" not in a
    assert card["rename.preview"]["changes"] == card["rename.collect"]["changes"] == "none"
    p = _files(tmp_path / "f", ["a.txt"])
    assert cl.ask("rename.apply", {"paths": p})["error"]["code"] == "needs_confirm"
    for bad in ({}, {"paths": []}, {"paths": ["a.txt"]}, {"paths": p, "order": "x"}, {"paths": p, "options": []},
                {"paths": p, "options": {"nope": 1}}, {"paths": p, "options": {"cut_front": "3"}},
                {"paths": p, "options": {"number": 1}}, {"paths": p, "options": {"case": "weird"}},
                {"paths": p, "options": {"date_format": "%s"}}):
        assert cl.ask("rename.preview", bad)["error"]["code"] == "bad_args", bad
    assert cl.ask("rename.preview", {"paths": p * 10_001})["error"]["reason"] == "too_many"
    cl.close()


def test_collect_folders(counter, tmp_path):
    app, c = counter
    cl = Client(app, c.test_name)
    d = tmp_path / "모음"
    top = _files(d, ["나.txt", "가.txt"])
    deep = _files(d / "안", ["다.txt"])
    _files(d / "_정리대기", ["뺄 것.txt"])
    ask = lambda **k: cl.ask("rename.collect", {"paths": [str(d), top[0], str(d / "없음")], **k})["result"]  # noqa: E731
    assert ask() == {"rows": [{"path": str(d), "dir": True}, {"path": top[0], "dir": False}], "missing": 1, "cut": False}
    r = ask(inside="files")
    assert [os.path.basename(x["path"]) for x in r["rows"]] == ["가.txt", "나.txt"] and not any(x["dir"] for x in r["rows"])
    r = ask(inside="deep")
    assert {x["path"] for x in r["rows"]} == {*top, *deep}, "같은 파일은 한 번만, 보관함은 빼고"
    cl.close()


def test_preview_apply_undo(counter, tmp_path):
    app, c = counter
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    d = tmp_path / "사진"
    paths = _files(d, ["b10.JPG", "b2.JPG", "그대로.png"])
    args = {"paths": paths, "order": "name", "options": {"find": "b", "replace": "제주 ", "number": True, "number_digits": 2, "ext_mode": "lower"}}
    r = cl.ask("rename.preview", args)["result"]
    # 이름순: 숫자는 숫자로 (b2 < b10)
    assert [(x[0], x[1], x[2]) for x in r["rows"]] == [(1, "제주 2_01.jpg", "ok"), (0, "제주 10_02.jpg", "ok"), (2, "그대로_03.png", "ok")]
    assert r["counts"] == {"ok": 3, "same": 0, "conflict": 0, "bad": 0} and r["warned"] == 0
    assert sorted(os.listdir(d)) == sorted(["b10.JPG", "b2.JPG", "그대로.png"]), "미리 보기는 파일을 안 건드린다"
    # 그 사이 바뀌었으면 하지 않는다
    os.remove(paths[1])
    ev = _job(cl, "rename.apply", {**args, "digest": r["digest"], "confirmed": True})
    assert ev["event"] == "job.failed" and ev["error"]["reason"] == "stale"
    assert "b10.JPG" in os.listdir(d)
    r = cl.ask("rename.preview", args)["result"]
    assert [x for x in r["rows"] if x[0] == 1][0][2] == "bad", "없어진 파일"
    ev = _job(cl, "rename.apply", {**args, "digest": r["digest"], "confirmed": True})
    res = ev["result"]
    assert ev["event"] == "job.done" and res["ok"] == 2 and not res["failed"]
    assert [os.path.basename(p) for p in res["paths"]][1] == "b2.JPG" and all(os.path.exists(p) for i, p in enumerate(res["paths"]) if i != 1)
    assert cl.wait_for(lambda m: m.get("event") == "changed" and m.get("what") == "history")
    # [기록]에서 (모아의 [되돌리기])
    b = cl.ask("history.list")["result"]["items"][0]
    assert b["id"] == res["batch"] and b["kind"] == "rename" and b["title"] == "이름 바꾸기 - 사진"
    ev = _job(cl, "history.restore", {"batches": [res["batch"]], "confirmed": True})
    assert ev["result"]["ok"] == 2 and sorted(os.listdir(d)) == sorted(["b10.JPG", "그대로.png"])
    # 바뀔 것이 없으면
    r = cl.ask("rename.preview", {"paths": [paths[0]]})["result"]
    assert r["counts"]["same"] == 1
    assert _job(cl, "rename.apply", {"paths": [paths[0]], "digest": r["digest"], "confirmed": True})["error"]["code"] == "bad_args"
    cl.close()


def test_folder_and_its_files_together(tmp_path):
    """폴더 이름과 그 안의 파일 이름을 같이 바꿔도 다 되고, 되돌리기도 된다."""
    d = tmp_path / "원본"
    f = _files(d / "하나" / "둘", ["a.txt", "b.txt"])
    paths = [str(d / "하나"), str(d / "하나" / "둘"), *f]
    plans = renamer.plan(paths, renamer.Options(prefix="새 "))
    assert [p.status for p in plans] == ["ok"] * 4 and [p.is_dir for p in plans] == [True, True, False, False]
    j = journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "drive"))
    res = renamer.apply(plans, j, "시험")
    assert res.ok == 4 and not res.failed, res.failed
    now = renamer.after([*paths, str(d / "하나" / "안 바꾼 것.txt")], plans, res)
    want = d / "새 하나" / "새 둘"
    assert now == [str(d / "새 하나"), str(want), str(want / "새 a.txt"), str(want / "새 b.txt"), str(d / "새 하나" / "안 바꾼 것.txt")]
    assert all(os.path.exists(p) for p in now[:4])
    assert j.restore_batch(res.batch_id).ok == 4 and all(os.path.exists(p) for p in paths)
    j.close()


def test_photo_dates_are_read_bit_by_bit(counter, tmp_path, monkeypatch):
    app, c = counter
    from bangju.core import photos
    from bangju.engine.menu import rename as menu

    paths = _files(tmp_path / "p", [f"{i}.jpg" for i in range(6)] + ["메모.txt"])
    read = []

    def slow(p):
        read.append(p)
        time.sleep(0.03)
        return datetime(2024, 5, int(os.path.basename(p)[0]) + 1)

    monkeypatch.setattr(photos, "taken_datetime", slow)
    monkeypatch.setattr(menu, "DATE_SECONDS", 0.05)
    monkeypatch.setattr(menu, "_dates", renamer.TakenDates())
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    args = {"paths": paths, "options": {"date_mode": "taken", "date_format": "%Y%m%d", "date_pos": "replace"}}
    seen = []
    for _ in range(20):
        r = cl.ask("rename.preview", args)["result"]
        if "reading" not in r:
            break
        assert r["reading"][1] == 6
        seen.append(r["reading"][0])
    assert seen and seen == sorted(seen), "이어서 읽는다"
    assert [x[1] for x in r["rows"]][:3] == ["20240501.jpg", "20240502.jpg", "20240503.jpg"] and len(read) == 6
    r = cl.ask("rename.preview", {**args, "order": "taken"})["result"]
    assert len(read) == 6, "읽은 것은 기억한다"
    ev = _job(cl, "rename.apply", {**args, "order": "taken", "digest": r["digest"], "confirmed": True})
    assert ev["result"]["ok"] == 7
    cl.close()


# ------------------------------------------------------------ 바꾸면 안 되는 자리
def test_guard(disk):
    from bangju.core import programs

    e = programs.Env.current()
    g = renamer.Guard("_정리대기", [os.path.join(e.home, "게임", "모험")])
    J = os.path.join
    for p in (J(e.windir, "notepad.exe"), J(e.windir, "System32", "a.dll"), e.windir, e.home, e.documents, e.program_files[0],
              J(e.program_data, "Microsoft", "x.txt"), J(e.home, "_정리대기", "a.txt"), os.path.dirname(e.home) , winfs.drive_root(e.home)):
        assert g.block(p), p
    for p in (J(e.documents, "보고서.txt"), J(e.home, "게임", "모험", "a.txt"), J(e.program_files[0], "앱", "a.txt"),
              J(e.start_menus[0], "앱.lnk"), J(e.desktops[0], "새 폴더"), J(e.home, "게임")):
        assert not g.block(p), (p, g.block(p))
    assert "게임" in g.warn(J(e.home, "게임", "모험", "www", "a.png")) and "게임" in g.warn(J(e.home, "게임", "모험"))
    assert "프로그램" in g.warn(J(e.program_files[0], "앱", "a.txt")) and "프로그램" in g.warn(J(e.documents, "설치.exe"))
    assert "Steam" in g.warn(J(e.home, "Lib", "steamapps", "common", "a", "b.txt")) and g.warn(J(e.documents, "a.txt")) == ""
    assert renamer.plan([e.windir], renamer.Options(prefix="x"), block=g.block)[0].status in ("bad",)


def test_warned_count_in_preview(counter, tmp_path, monkeypatch):
    app, c = counter
    cl = Client(app, c.test_name)
    a = _files(tmp_path / "게임" / "www", ["a.png"]) + _files(tmp_path / "보통", ["a.png"])
    monkeypatch.setattr(gamecache, "folders", lambda: [str(tmp_path / "게임")])
    r = cl.ask("rename.preview", {"paths": a, "options": {"prefix": "x"}})["result"]
    assert r["warned"] == 1 and [bool(x[5]) for x in r["rows"]] == [True, False]
    cl.close()


# ------------------------------------------------------------ 방주 창도 같은 것으로
@pytest.mark.parametrize("order", renamer.ORDERS)
def test_window_and_order_give_the_same_names(counter, tmp_path, order):
    from bangju.settings import Settings
    from bangju.ui.rename_tab import ORDERS, RenameTab

    app, c = counter
    assert tuple(k for k, _n in ORDERS) == renamer.ORDERS
    paths = _files(tmp_path / "f", ["b10.txt", "a2.TXT", "a10.txt", "12.3 MB.txt", "3분.txt", "IMG_1.jpg"])
    w = RenameTab(Settings())
    w.add_paths(paths)
    w.order.setCurrentIndex(w.order.findData(order))
    w.g_num.setChecked(True)
    w.g_add.setChecked(True)
    w.prefix.setText("{폴더} ")
    w.g_date.setChecked(True)
    w._preview()
    cl = Client(app, c.test_name)
    from dataclasses import asdict

    r = cl.ask("rename.preview", {"paths": paths, "order": order, "options": asdict(w.options())})["result"]
    assert [(paths[x[0]], x[1], x[2]) for x in r["rows"]] == [(p.src, p.new_name, p.status) for p in w.plans]
    assert r["digest"] == renamer.digest(w.plans)
    cl.close()
    w.deleteLater()


def test_window_blocks_and_keeps_list(counter, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from bangju.settings import Settings
    from bangju.ui import rename_tab

    said = []
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda _p, _t, text, *a: said.append(text) or QMessageBox.StandardButton.Yes))
    j = journal.Journal(str(tmp_path / "j2.db"), root_override=str(tmp_path / "drive"))
    monkeypatch.setattr(rename_tab, "open_journal", lambda _s: j)
    monkeypatch.setattr(gamecache, "folders", lambda: [str(tmp_path / "게임")])
    f = _files(tmp_path / "게임", ["a.txt"]) + _files(tmp_path / "_정리대기", ["b.txt"])
    w = rename_tab.RenameTab(Settings())
    w.add_paths(f)
    w.g_add.setChecked(True)
    w.prefix.setText("새 ")
    w._preview()
    assert [p.status for p in w.plans] == ["ok", "bad"]
    w._apply()
    assert "⚠" in said[0] and [os.path.basename(p) for p in w.paths] == ["새 a.txt", "b.txt"]
    assert os.path.exists(w.paths[0]) and os.path.exists(f[1])
    w.deleteLater()
