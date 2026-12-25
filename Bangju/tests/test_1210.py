"""1.21.0: 하위 폴더 풀기 한 벌(core/folders.py) — 방주 창 [폴더 다듬기]와 모아(unwrap.*)가 같은 것을 쓴다."""

import os

import pytest

from bangju.core import folders, gamecache, journal, usagehold, winfs
from bangju.settings import Settings

from test_130 import Client, _wait, counter  # noqa: F401 — counter 는 고정 장치
from test_1110b import disk  # noqa: F401 — 작은 PC
from test_1150 import _job
from test_folders import _snapshot, _write

OK = {"confirmed": True}


@pytest.fixture
def down(tmp_path):
    p = tmp_path / "받은 것"
    _write(str(p / "a.txt"), b"old")
    _write(str(p / "영화A" / "a.txt"), b"AAAA")
    _write(str(p / "영화A" / "자막" / "s.srt"), b"sub")
    _write(str(p / "영화A" / "desktop.ini"), b"[.ShellClassInfo]")
    _write(str(p / "영화B" / "a.txt"), b"BB")
    _write(str(p / "영화B" / "b.mkv"), b"video")
    _write(str(p / "겹친" / "겹친" / "c.txt"), b"c")
    os.makedirs(p / "빈 것")
    return p


def _open(counter):
    app, c = counter
    cl = Client(app, c.test_name)
    return cl, {m["cmd"]: m for m in cl.ask("hello", {"client": "moa"})["result"]["menu"]}


def _scan(cl, folder, mode="one", **more):
    ev = _job(cl, "unwrap.scan", {"folder": str(folder), "mode": mode, **more})
    assert ev["event"] == "job.done", ev
    r = ev["result"]
    return r, {row[1]: row for row in r["items"]}


# ------------------------------------------------------------ 풀어도 되는지
def test_verdicts(disk, monkeypatch):
    """옮기면 안 되는 폴더는 풀지도 않는다. 풀면 안의 것은 한 칸 위로, 폴더는 보관함으로 가니까."""
    _app, _c, _cl, pc, _j = disk
    monkeypatch.setattr(gamecache, "folders", lambda: [str(pc / "게임/RPG")])
    from bangju.engine.menu import unwrap

    s = Settings.load()

    def look(where, mode="one"):
        r = unwrap.read(s, str(pc / where), "flat", lambda: False, lambda _t: None)
        return {f.name: (f.level(mode), f.warning(mode)) for f in r.folders}, [os.path.basename(p) for p, _w in r.skipped]

    top, skipped = look("")
    assert set(skipped) == {"_정리대기", "지킴"}  # 보관함과 '손대지 않음'은 목록에도 없다
    assert top["Users"][0] == "block" and top["steam"][0] == "block" and "Steam" in top["steam"][1]
    assert top["도구"][0] == "block" and "켜져 있는 프로그램" in top["도구"][1]
    assert top["자료"][0] == "ok" and top["새것"][0] == "ok", "최근에 바뀐 것은 주의가 아니다 (받은 것을 푸는 일이 많다)"
    assert top["게임"][0] == "caution" and "게임 폴더가 1개" in top["게임"][1]
    assert look("", "flat")[0]["게임"][0] == "danger"
    assert look("게임")[0]["RPG"][0] == "danger"
    inside = look("게임/RPG")[0]["www"]
    assert inside[0] == "danger" and "'RPG' 폴더 안" in inside[1]
    me = look("Users/me")[0]
    assert me["AD"][0] == "block" and me["Docs"][0] == "block"  # AppData·문서
    assert look("Users/me/AD/Local")[0]["캐시"][0] == "danger"


def test_dev_and_program_folders(tmp_path):
    p = tmp_path / "d"
    _write(str(p / "코드" / "package.json"))
    _write(str(p / "코드" / "src" / "a.js"))
    _write(str(p / "설치" / "setup.exe"))
    _write(str(p / "깊은 실행" / "bin" / "x.exe"))
    r = folders.list_subfolders(str(p))
    j = usagehold.Judge(None, quarantine_name="_정리대기")
    j.base, j.whole, j.users = [], [], ""  # 시험 폴더가 윈도우 임시 폴더(AppData) 안이라
    for sf in r.folders:
        for m in folders.MODES:
            sf.verdicts[m] = folders.verdict(sf, m, j, [])
    by = {f.name: (f.level("one"), f.level("flat")) for f in r.folders}
    assert by == {"코드": ("caution", "danger"), "설치": ("caution", "danger"), "깊은 실행": ("ok", "caution")}


def test_refuses_quarantine(tmp_path):
    _write(str(tmp_path / "_정리대기" / "x" / "y" / "a.txt"))
    with pytest.raises(folders.UnwrapError, match="보관함"):
        folders.list_subfolders(str(tmp_path / "_정리대기" / "x"))


def test_stop_finishes_the_folder_it_emptied(tmp_path):
    """다 꺼낸 순간에 [중지]를 눌러도 '이름 (1)'로 남거나 빈 폴더가 남지 않는다."""
    p = tmp_path / "d"
    _write(str(p / "A" / "A" / "x.txt"))
    _write(str(p / "B" / "y.txt"))
    r = folders.list_subfolders(str(p))
    j = journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "drive"))
    seen = []
    out = folders.run_unwrap(j, str(p), r.folders, "one", lambda d, _t: seen.append(d), lambda: bool(seen))
    assert out.stopped and out.folders_done == 1 and not out.folders_left
    assert _snapshot(p) == {os.path.join("A", "x.txt"), os.path.join("B", "y.txt")}
    j.restore_batch(out.batch_id)
    assert _snapshot(p) == {os.path.join("A", "A", "x.txt"), os.path.join("B", "y.txt")}
    j.close()


# ------------------------------------------------------------ 주문
def test_orders(counter, down, disk):
    cl, card = _open(counter)
    assert {k: (m["changes"], m["long"]) for k, m in card.items() if k.startswith("unwrap.")} == {
        "unwrap.options": ("none", False), "unwrap.scan": ("none", True),
        "unwrap.preview": ("none", False), "unwrap.run": ("files", True)}
    o = cl.ask("unwrap.options")["result"]
    assert o["folder"] == "" and o["mode"] == "one" and [m[0] for m in o["modes"]] == ["one", "flat"]
    assert cl.ask("unwrap.preview", {"scan": "", "mode": "one"})["result"] == {"again": "stale"}
    for bad in ({}, {"folder": "a", "mode": "one"}, {"folder": str(down)}, {"folder": str(down), "mode": "x"}):
        assert cl.ask("unwrap.scan", bad)["error"]["code"] == "bad_args", bad
    assert cl.ask("unwrap.scan", {"folder": str(down / "없음"), "mode": "one"})["error"]["code"] == "not_found"

    before = _snapshot(down)
    r, by = _scan(cl, down)
    assert r["folder"] == str(down) and r["skipped_count"] == 0 and r["errors"] == 0
    assert by["영화A"][3:6] == [2, 1, 7] and by["영화A"][7:9] == [2, -1], "desktop.ini 는 세지 않고, 깊은 곳은 아직 안 읽음"
    assert by["영화A"][9]["one"] == ["ok", []]
    o = cl.ask("unwrap.options")["result"]
    assert (o["folder"], o["mode"]) == (str(down), "one")

    ids = [by[n][0] for n in ("영화B", "영화A", "겹친", "빈 것")]  # 고른 차례대로 이름을 정한다
    ask = {"scan": r["scan"], "mode": "one", "items": ids, "open": [by["영화A"][0], by["겹친"][0]]}
    v = cl.ask("unwrap.preview", ask)["result"]
    assert (v["folders"], v["moves"], v["renamed"]) == (4, 5, 2)
    a = v["open"][str(by["영화A"][0])]
    assert a["total"] == 2 and [x[0] for x in a["rows"]] == ["a.txt", "자막"] and a["rows"][0][3:] == ["a (2).txt", "new"]
    assert v["open"][str(by["겹친"][0])]["rows"][0][3:] == ["겹친", "same"]
    none = cl.ask("unwrap.preview", {**ask, "items": []})["result"]
    assert none["moves"] == 0 and none["open"][str(by["영화A"][0])]["rows"][0][3:] == ["", ""]

    assert cl.ask("unwrap.preview", {**ask, "mode": "flat"})["result"] == {"again": "deep"}
    assert cl.ask("unwrap.preview", {**ask, "scan": "옛것"})["result"] == {"again": "stale"}
    assert cl.ask("unwrap.run", {**ask, "scan": "옛것", **OK})["error"]["reason"] == "stale"
    assert cl.ask("unwrap.preview", {**ask, "items": [99]})["error"]["code"] == "bad_args"
    assert cl.ask("unwrap.run", {"scan": r["scan"], "mode": "one", "items": ids})["error"]["code"] == "needs_confirm"
    assert cl.ask("unwrap.run", {"scan": r["scan"], "mode": "one", "items": [], **OK})["error"]["code"] == "bad_args"
    assert _snapshot(down) == before

    ev = _job(cl, "unwrap.run", {"scan": r["scan"], "mode": "one", "items": ids, **OK})
    d = ev["result"]
    assert (d["ok"], d["folders"], d["renamed"], d["failed_count"], d["left_count"]) == (5, 4, 2, 0, 0), d
    assert _snapshot(down) == {"a.txt", "a (1).txt", "a (2).txt", "b.mkv", os.path.join("자막", "s.srt"), os.path.join("겹친", "c.txt")}
    assert (down / "a (2).txt").read_bytes() == b"AAAA", "미리 보여 준 이름 그대로"
    assert not (down / "빈 것").exists()
    ev = _job(cl, "history.restore", {"batches": [d["batch"]], **OK})
    assert ev["event"] == "job.done" and _snapshot(down) == before and (down / "빈 것").is_dir()
    b = next(x for x in cl.ask("history.list")["result"]["items"] if x["id"] == d["batch"])
    assert b["screen"] == "폴더 다듬기"

    r, by = _scan(cl, down, "flat")
    assert by["영화A"][7:9] == [2, 2]
    ev = _job(cl, "unwrap.run", {"scan": r["scan"], "mode": "flat", "items": [by["영화A"][0]], **OK})
    assert ev["result"]["ok"] == 2 and (down / "s.srt").exists() and not (down / "영화A").exists()
    cl.close()


def test_run_judges_again(counter, disk, down, monkeypatch):
    """읽은 뒤에 프로그램을 켰거나 위험한 폴더면 풀지 않고 이유를 준다."""
    cl, _card = _open(counter)
    _write(str(down / "쯔꾸르" / "Game.exe"), b"MZ")
    os.makedirs(down / "쯔꾸르" / "www")
    r, by = _scan(cl, down)
    assert by["쯔꾸르"][9]["one"][0] == "danger"
    ask = {"scan": r["scan"], "mode": "one", **OK}
    e = cl.ask("unwrap.run", {**ask, "items": [by["쯔꾸르"][0]]})
    ev = cl.wait_for(lambda m: m.get("job") == e["result"]["job"] and m.get("event") == "job.failed")
    assert ev["error"]["reason"] == "blocked" and (down / "쯔꾸르" / "Game.exe").exists()
    monkeypatch.setattr(usagehold, "running_exes", lambda: [str(down / "영화A" / "x.exe")])
    ev = _job(cl, "unwrap.run", {**ask, "items": [by["영화A"][0], by["영화B"][0], by["쯔꾸르"][0]]})
    d = ev["result"]
    assert d["folders"] == 1 and d["left_count"] == 2 and {os.path.basename(x["path"]) for x in d["left"]} == {"영화A", "쯔꾸르"}
    assert (down / "영화A" / "a.txt").exists() and not (down / "영화B").exists()
    ev = _job(cl, "unwrap.run", {**ask, "items": [by["쯔꾸르"][0]], "danger": True})
    assert ev["result"]["folders"] == 1 and (down / "Game.exe").exists()
    cl.close()


def test_delete_whole_folders(counter, disk, down, monkeypatch):
    from bangju.engine.menu import history, usage

    monkeypatch.setattr(usage, "_journal", history._journal)
    cl, _card = _open(counter)
    p = str(down / "영화A")
    ev = _job(cl, "search.hold", {"items": [p], "place": "folders", **OK})
    assert ev["result"]["ok"] == 1 and not os.path.exists(p)
    b = cl.ask("history.list")["result"]["items"][0]
    assert b["screen"] == "폴더 다듬기" and b["title"].startswith("폴더 지우기")
    cl.close()


# ------------------------------------------------------------ 방주 창
def test_window_shows_the_same(counter, disk, down, monkeypatch):
    app, _c = counter
    cl, _card = _open(counter)
    _write(str(down / "쯔꾸르" / "Game.exe"), b"MZ")
    os.makedirs(down / "쯔꾸르" / "www")
    monkeypatch.setattr(usagehold, "running_exes", lambda: [str(down / "영화B" / "x.exe")])
    from bangju.ui.folders_tab import FoldersTab, ROLE

    s = Settings.load()
    tab = FoldersTab(s)
    page = tab.unwrap
    try:
        for mode in folders.MODES:
            r, by = _scan(cl, down, mode, remember=False)
            if mode == "one":
                tab.open_unwrap(str(down))
            else:
                page.mode_flat.setChecked(True)  # 깊은 곳을 안 읽었으니 다시 읽는다
            _wait(app, lambda: not page.is_busy() and page.result and page.result.mode == mode)
            page._check_all(True)
            its = {it.data(0, ROLE).name: it for it in page._folder_items()}
            assert set(its) == set(by)
            on = [f.name for f in page._checked()]
            assert on == [row[1] for row in r["items"] if row[9][mode][0] in ("ok", "caution")], "못 푸는 것과 위험한 것은 빼고"
            assert not page._can(its["영화B"]) and "켜져 있는 프로그램" in its["영화B"].text(4)
            v = cl.ask("unwrap.preview", {"scan": r["scan"], "mode": mode, "items": [by[n][0] for n in on], "open": [by["영화A"][0]]})["result"]
            mine = {its["영화A"].child(i).data(0, ROLE).name: its["영화A"].child(i).text(4) for i in range(its["영화A"].childCount())}
            for rel, _d, _s, name, _how in v["open"][str(by["영화A"][0])]["rows"]:
                assert name and name in mine[os.path.basename(rel)], (rel, name, mine)
            assert f"꺼낼 것 {v['moves']:,}개" in page.sel_label.text()
        assert Settings.load().unwrap_folder == str(down)
    finally:
        tab.stop()
    page._reload_after_run()
    assert not page.is_busy(), "닫은 뒤에는 다시 읽지 않는다"
    tab.close()
    cl.close()


def test_window_unwrap_and_delete(counter, disk, down, monkeypatch):
    app, _c = counter
    from PySide6.QtCore import Qt

    from bangju.engine.menu import usage
    from bangju.ui import folders_tab, hold_dialog

    said = []
    monkeypatch.setattr(folders_tab.QMessageBox, "question", lambda *a, **k: folders_tab.QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(folders_tab.QMessageBox, "information", lambda *a, **k: said.append(a[2]))
    monkeypatch.setattr(folders_tab, "open_journal", usage._journal)
    monkeypatch.setattr(hold_dialog.HoldDialog, "exec", lambda self: hold_dialog.HoldDialog.DialogCode.Accepted)
    tab = folders_tab.FoldersTab(Settings.load())
    page = tab.unwrap
    try:
        tab.open_unwrap(str(down), [str(down / "영화A")])
        _wait(app, lambda: not page.is_busy() and page.result)
        assert [f.name for f in page._checked()] == ["영화A"]
        page._confirm_and_run()
        _wait(app, lambda: said and not page.is_busy())
        assert "2개" in said[0] and (down / "a (1).txt").exists() and not (down / "영화A").exists()
        said.clear()
        _wait(app, lambda: not page.is_busy() and page.tree.topLevelItemCount() == 4)  # 겹친 · 빈 것 · 영화B · 자막
        it = next(x for x in page._folder_items() if x.text(0) == "영화B")
        it.setCheckState(0, Qt.CheckState.Checked)
        page._confirm_delete()
        _wait(app, lambda: said and not page.is_busy())
        assert "보관함으로 옮겼어요" in said[0] and not (down / "영화B").exists()
    finally:
        tab.stop()
        tab.close()
