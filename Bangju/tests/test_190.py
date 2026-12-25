"""1.9.0: 로드맵 A 4단계 — 모아의 '컴퓨터에서 지우기' (programs.find·remove·skip·clean, games.remove), PC 상태(health.status top),
방주 제거 창을 같은 주방으로 옮기기 전후 비교."""

import os
import pathlib
import subprocess
import sys
import threading
import time

import pytest

from bangju.core import gamearchive, gamecache, gamelib, journal, programs, regtool, uninstall, winfs
from bangju.core.programs import Leftover

from test_130 import Client, _app, _wait, counter  # noqa: F401 — counter 는 고정 장치
from test_140 import _pump
from test_150 import _mv_game, needs_7z
from test_programs import U, build_world, make_lnk

WIN = os.name == "nt"
UCU = "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall"


@pytest.fixture
def world(tmp_path):
    yield build_world(str(tmp_path / "w"))
    programs.set_env(None)


def _job_end(cl, jid, secs=20):
    return cl.wait_for(lambda m: m.get("job") == jid and m.get("event") in ("job.done", "job.failed"), secs)


def _done(cl, rep, secs=20):
    assert rep["ok"], rep
    return _job_end(cl, rep["result"]["job"], secs)


def _box(app):
    from bangju.ui import person_ask

    for _ in range(400):
        if person_ask.open_boxes():
            return person_ask.open_boxes()[0]
        _pump(app, 0.02)
    raise AssertionError("방주 확인 창이 뜨지 않았어요")


# ------------------------------------------------------------ 실행 파일 → 설치한 프로그램
def _find(reg, paths, names=()):
    return programs.match_programs(programs.read_programs(reg), [str(p) for p in paths], names)


def test_match_by_folder_and_name(world):
    env, reg, inst, upd = world
    m = _find(reg, [os.path.join(inst, "bin", "editor.exe")], ["Foo Editor"])
    assert [(x.program.name, x.how, x.sure) for x in m] == [("Foo Editor 1.2 (x64)", "folder", True)]
    # 이름이 이어지지 않으면(런처·묶음 안의 다른 프로그램) 사람이 고르게
    big = os.path.join(env.program_files[0], "Big Suite")
    reg.set_key(f"{U}\\Suite", {"DisplayName": "Big Suite 2026", "InstallLocation": big, "UninstallString": '"C:\\s\\u.exe"'})
    m = _find(reg, [os.path.join(big, "words", "writer.exe")], ["Writer"])
    assert [(x.program.name, x.sure) for x in m] == [("Big Suite 2026", False)]
    # 더 안쪽 폴더의 프로그램이 먼저
    reg.set_key(f"{U}\\Writer", {"DisplayName": "Writer", "InstallLocation": os.path.join(big, "words"),
                                 "UninstallString": '"C:\\s\\w.exe"'})
    m = _find(reg, [os.path.join(big, "words", "writer.exe")], ["Writer"])
    assert [(x.program.name, x.sure) for x in m] == [("Writer", True)]
    # 폴더를 모르면 이름이 똑같을 때만. 판 번호만 다르면 사람이 고른다
    assert [(x.program.name, x.how, x.sure) for x in _find(reg, [], ["DMM GAME PLAYER"])] == [("DMM GAME PLAYER", "name", True)]
    assert [(x.program.name, x.sure) for x in _find(reg, [], ["Foo Editor"])] == [("Foo Editor 1.2 (x64)", False)]
    # 이름 일부만 같은 것·숨은 구성요소·업데이트로는 정하지 않는다
    for n in ("Foo", "DMM", "Editor", "Some Component", "Security Update for Windows (KB5000001)"):
        assert _find(reg, [], [n]) == [], n
    assert _find(reg, [os.path.join(str(env.home), "내 도구", "a.exe")], ["내 도구"]) == []


def test_match_same_folder_twice_is_a_choice(world):
    env, reg, inst, _ = world
    reg.set_key(f"{U}\\FooHelp", {"DisplayName": "Foo Editor Help", "InstallLocation": inst, "UninstallString": "x.exe"})
    m = _find(reg, [os.path.join(inst, "editor.exe")], ["Foo Editor"])
    assert len(m) == 2 and not any(x.sure for x in m)


def test_match_asks_windows_installer_last(world, monkeypatch):
    env, reg, inst, _ = world
    from bangju.core import msiinfo

    d = os.path.join(env.program_files[0], "Msi Tool")
    code = "{22222222-3333-4444-5555-666666666666}"
    reg.set_key(f"{U}\\{code}", {"DisplayName": "Msi Tool Pro 3", "WindowsInstaller": 1, "UninstallString": f"MsiExec.exe /X{code}"})
    asked = []
    monkeypatch.setattr(msiinfo, "known", lambda c: None)
    monkeypatch.setattr(msiinfo, "install_dir", lambda c: asked.append(c) or (d if c == code else ""))
    _find(reg, [os.path.join(inst, "editor.exe")], ["Foo Editor"])
    assert not asked, "폴더로 찾으면 묻지 않는다"
    m = _find(reg, [os.path.join(d, "tool.exe")], ["도구"])
    assert asked and [(x.program.name, x.how, x.sure) for x in m] == [("Msi Tool Pro 3", "msi", False)]


# ------------------------------------------------------------ 방주 제거 창: 옮기기 전후 비교
def _old_removed(items, res):
    """1.8.0 UninstallDialog._on_all_done 의 판단 그대로."""
    removed = []
    for p, (status, _m) in zip(items, res):
        inst = p.install_dir
        if status == "removed" or (status in ("still", "skipped") and inst and not os.path.isdir(inst)):
            removed.append(p)
    return removed


def _old_items(sel):
    """1.8.0 UninstallDialog._clean 의 목록 그대로."""
    out = []
    for lo in sel:
        if lo.kind == "regkey":
            out.append(journal.MoveItem(src=lo.path, size=0, reason=f"{lo.program} 잔여물", reg_key=lo.path))
        elif lo.kind == "regvalue":
            out.append(journal.MoveItem(src=lo.path, size=0, reason=f"{lo.program} 시작 프로그램 등록",
                                        reg_key=lo.path, reg_value=lo.value))
        else:
            size = programs.dir_stats(lo.path).size if os.path.isdir(lo.path) else os.path.getsize(lo.path)
            out.append(journal.MoveItem(src=lo.path, size=size, reason=f"{lo.program} 잔여물"))
    return out


def test_uninstall_window_same_before_and_after(world):
    env, reg, inst, upd = world
    make_lnk(os.path.join(env.start_menus[0], "Foo Editor.lnk"), os.path.join(inst, "editor.exe"))
    items = [p for p in programs.read_programs(reg) if not p.hidden]
    for status in ("removed", "still", "skipped", "failed", "stopped"):
        res = [(status, "")] * len(items)
        assert [p.key for p in items if uninstall.counts_as_removed(p, status)] == [p.key for p in _old_removed(items, res)]
    foo = next(p for p in items if p.name.startswith("Foo Editor"))
    reg.delete_key(foo.key)
    # 1.8.0 LeftoverThread.run 그대로
    remaining = [p for p in programs.read_programs(reg) if p.key.lower() != foo.key.lower()]
    old = programs.find_leftovers([foo], remaining, reg)
    new = programs.leftovers_after([foo], reg)
    assert [vars(a) for a in new] == [vars(a) for a in old] and {"dir", "shortcut", "regkey", "regvalue"} <= {a.kind for a in new}
    assert programs.clean_items(new) == _old_items(old)


def test_game_delete_same_before_and_after(tmp_path, monkeypatch):
    """방주 창 [게임 관리]의 지우기(GameDeleteThread)가 옮긴 뒤에도 같은 기록을 남긴다."""
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "data"))
    app = _app()
    from bangju.settings import Settings
    from bangju.ui import workers

    g = gamelib.game_at(str(_mv_game(tmp_path / "games")))
    lnk = tmp_path / "Desk" / "용사.lnk"
    make_lnk(str(lnk), g.exe or g.path)
    monkeypatch.setattr(workers, "open_journal", lambda s: journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "d")))
    got = []
    t = workers.GameDeleteThread(Settings(), g, str(tmp_path / "세이브"), [str(lnk), str(tmp_path / "없음.lnk")])
    t.done.connect(got.append)
    t.failed.connect(lambda m: got.append(m))
    t.start()
    assert _wait(app, lambda: got) and t.wait(5000)
    out = got[0]
    assert out["saves"] == 1 and os.path.isfile(out["zip"]) and out["res"].ok == 2 and not out["res"].failed
    j = journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "d"))
    b = j.batches()[0]
    assert (b.kind, b.title) == ("games", "게임 지우기: 용사 이야기")
    assert {m.src for m in j.moves(b.id)} == {g.path, str(lnk)}
    assert not os.path.exists(g.path) and not lnk.exists()
    assert not j.restore_moves(j.moves(b.id)).failed and os.path.isfile(os.path.join(g.path, "Game.exe")) and lnk.exists()
    j.close()


# ------------------------------------------------------------ 계산대: 찾기 → 확인 창 → 제거 → 찌꺼기
@pytest.fixture
def pworld(counter, world, tmp_path, monkeypatch):
    app, c = counter
    env, reg, inst, upd = world
    from bangju.engine.menu import programs as menu
    from bangju.ui import person_ask

    db = str(tmp_path / "j.db")

    def jr():
        return journal.Journal(db, "_정리대기", root_override=str(tmp_path / "drive"))

    monkeypatch.setattr(menu, "_reader", lambda: reg)
    monkeypatch.setattr(menu, "_journal", jr)
    monkeypatch.setattr(uninstall, "is_admin", lambda: False)
    monkeypatch.setattr(regtool, "export_key", lambda k, f: pathlib.Path(f).write_text("REG " + k, encoding="utf-8"))
    monkeypatch.setattr(regtool, "delete_key", reg.delete_key)
    c.person_ask = person_ask.ask
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    yield app, c, cl, reg, inst, jr, env
    cl.close()


def _fake_run(monkeypatch, fn):
    seen = {}

    def run(p, quiet, still, skip, on_status):
        seen.update(name=p.name, quiet=quiet)
        on_status("제거 프로그램 창에서 진행해 주세요…")
        return fn(p, still, skip)

    monkeypatch.setattr(uninstall, "_run_uninstaller", run)
    return seen


def test_order_find(pworld, tmp_path, monkeypatch):
    app, c, cl, reg, inst, jr, env = pworld
    lnk = str(tmp_path / "Foo Editor.lnk")
    make_lnk(lnk, os.path.join(inst, "editor.exe"))
    r = cl.ask("programs.find", {"paths": [lnk], "names": ["Foo Editor"]})["result"]
    assert [f["name"] for f in r["found"]] == ["Foo Editor 1.2 (x64)"] and r["found"][0]["sure"] and r["reason"] == ""
    f = r["found"][0]
    assert f["key"] == f"{U}\\FooEditor" and f["can_remove"] and f["protect"] == "" and f["install_dir"] == inst
    from bangju.core import msiinfo

    asked = []
    code = "{22222222-3333-4444-5555-666666666666}"
    reg.set_key(f"{U}\\{code}", {"DisplayName": "Msi Tool", "WindowsInstaller": 1, "UninstallString": f"MsiExec.exe /X{code}"})
    monkeypatch.setattr(msiinfo, "known", lambda c: None)
    monkeypatch.setattr(msiinfo, "install_dir", lambda c: asked.append(c) or "")
    r = cl.ask("programs.find", {"paths": [os.path.join(env.windir, "notepad.exe")], "names": ["메모장"]})["result"]
    assert r == {"found": [], "reason": "windows", "admin": False} and not asked, "윈도우 것은 설치 관리자에 묻지 않는다"
    assert cl.ask("programs.find", {"paths": ["/x/y.exe"], "names": ["없는 것"]})["result"]["reason"] == "none"
    assert cl.ask("programs.find", {})["error"]["code"] == "bad_args"
    assert cl.ask("programs.find", {"paths": "x"})["error"]["code"] == "bad_args"
    card = {m["cmd"]: m for m in cl.ask("hello", {"client": "moa"})["result"]["menu"]}
    assert card["programs.remove"]["who"] == "person" and card["programs.remove"]["changes"] == "system"
    assert card["programs.remove"]["cancel"] is False and card["programs.clean"]["changes"] == "system"


def test_order_remove_asks_in_bangju_window(pworld, monkeypatch):
    app, c, cl, reg, inst, jr, env = pworld
    key = f"{U}\\FooEditor"
    ran = _fake_run(monkeypatch, lambda p, still, skip: uninstall.UninstallResult("removed", "제거했어요."))
    assert cl.ask("programs.remove", {"key": key})["error"]["code"] == "needs_confirm"
    # 설치 목록 자리가 아닌 키는 받지 않는다
    for bad in ("HKLM\\SOFTWARE\\Microsoft\\Windows", "HKCU\\Software\\FooEditor", "", None, U):
        assert cl.ask("programs.remove", {"key": bad, "confirmed": True})["error"]["code"] == "bad_args", bad
    end = _done(cl, cl.ask("programs.remove", {"key": U + "\\Nope", "confirmed": True}))
    assert end["error"]["code"] == "not_found"
    # 드라이버·백신·공용 구성 요소·윈도우 구성요소는 까닭과 함께 거절 (방주 창으로)
    for k in (U + "\\NV", U + "\\BD", U + "\\Edge", U + "\\{11111111-2222-3333-4444-555555555555}"):
        end = _done(cl, cl.ask("programs.remove", {"key": k, "confirmed": True}))
        assert end["error"]["reason"] == "protected" and end["error"]["message"], k
    # 창을 못 띄우면 하지 않는다
    ask, c.person_ask = c.person_ask, None
    end = _done(cl, cl.ask("programs.remove", {"key": key, "confirmed": True}))
    assert end["result"]["declined"] and "띄울 수 없어서" in end["result"]["message"] and not ran
    c.person_ask = ask
    # [취소]·Esc → 아무것도 안 함
    for press in ("cancel", "esc"):
        jid = cl.ask("programs.remove", {"key": key, "confirmed": True})["result"]["job"]
        prog = cl.wait_for(lambda m: m.get("job") == jid and m.get("event") == "job.progress", 10)
        assert prog["phase"] == "ask" and "방주 확인 창" in prog["text"]
        box = _box(app)
        assert "'Foo Editor 1.2 (x64)'을(를) 이 PC에서 제거할까요?" in box.text() and "되돌릴 수 없어요" in box.text()
        assert inst in box.text() and box.defaultButton().text() == "취소" and "조용히" in box.checkBox().text()
        box.defaultButton().click() if press == "cancel" else box.reject()
        end = _job_end(cl, jid)
        assert end["result"]["declined"] and end["result"]["leftovers"] == [] and not ran
    assert reg.exists(key) and os.path.isdir(inst)


def _press_remove(app, cl, key, quiet=False):
    jid = cl.ask("programs.remove", {"key": key, "confirmed": True})["result"]["job"]
    box = _box(app)
    if quiet:
        box.checkBox().setChecked(True)
    next(b for b in box.buttons() if b.text() == "제거").click()
    return jid


def test_order_remove_then_clean_then_restore(pworld, monkeypatch):
    app, c, cl, reg, inst, jr, env = pworld
    key = f"{U}\\FooEditor"
    make_lnk(os.path.join(env.start_menus[0], "Foo Editor.lnk"), os.path.join(inst, "editor.exe"))
    values = reg.values("HKCU\\Software\\FooEditor")

    def go(p, still, skip):
        assert still()
        reg.delete_key(key)
        return uninstall.UninstallResult("removed", "제거했어요.")

    ran = _fake_run(monkeypatch, go)
    jid = _press_remove(app, cl, key, quiet=True)
    end = _job_end(cl, jid)
    phases = [m["phase"] for m in cl.got if m.get("job") == jid and m.get("event") == "job.progress"]
    assert phases == ["ask", "run", "run", "left"], phases  # 드문드문 오는 안내도 빠지지 않는다
    r = end["result"]
    assert ran == {"name": "Foo Editor 1.2 (x64)", "quiet": True}
    assert r["status"] == "removed" and r["still"] is None and r["token"]
    rows = {x["path"]: x for x in r["leftovers"]}
    assert rows[inst]["kind"] == "dir" and rows[inst]["confidence_label"] == "확실" and rows[inst]["checked"]
    assert rows["HKCU\\Software\\FooEditor"]["checked"] is False and rows["HKCU\\Software\\FooEditor"]["needs_admin"] is False
    assert any(x["kind"] == "shortcut" and x["checked"] for x in r["leftovers"])
    # 확인 없이·모르는 번호·모르는 표는 거절
    ids = [rows[inst]["id"], rows["HKCU\\Software\\FooEditor"]["id"]]
    assert cl.ask("programs.clean", {"token": r["token"], "ids": ids})["error"]["code"] == "needs_confirm"
    assert cl.ask("programs.clean", {"token": r["token"], "ids": [999, -1], "confirmed": True})["error"]["code"] == "bad_args"
    assert cl.ask("programs.clean", {"token": "left0", "ids": ids, "confirmed": True})["error"]["reason"] == "forgotten"
    assert cl.ask("programs.clean", {"token": r["token"], "ids": ["C:\\"], "confirmed": True})["error"]["code"] == "bad_args"
    # 고른 두 개만
    end = _done(cl, cl.ask("programs.clean", {"token": r["token"], "ids": ids, "confirmed": True}))
    assert end["result"]["ok"] == 2 and end["result"]["failed"] == [] and end["result"]["done"] == ids
    assert not os.path.exists(inst) and not reg.exists("HKCU\\Software\\FooEditor")
    assert reg.exists("HKCU\\Software\\Foo Soft\\Foo Editor"), "안 고른 것은 그대로"
    # 치운 것은 다시 고를 수 없다
    assert cl.ask("programs.clean", {"token": r["token"], "ids": ids, "confirmed": True})["error"]["code"] == "bad_args"
    j = jr()
    b = j.batches()[0]
    assert (b.kind, b.title) == ("programs", "프로그램 잔여물")
    monkeypatch.setattr(regtool, "import_file", lambda f: reg.set_key("HKCU\\Software\\FooEditor", values))
    assert not j.restore_moves(j.moves(b.id)).failed
    j.close()
    assert os.path.isfile(os.path.join(inst, "config", "user.ini")) and reg.exists("HKCU\\Software\\FooEditor")


def test_order_remove_skip_and_stale(pworld, monkeypatch):
    app, c, cl, reg, inst, jr, env = pworld
    key = f"{U}\\FooEditor"
    waiting = threading.Event()

    def wait(p, still, skip):
        waiting.set()
        while not skip.is_set():
            time.sleep(0.01)
        return uninstall.UninstallResult("skipped", "기다리지 않고 넘어갔어요.")

    _fake_run(monkeypatch, wait)
    assert cl.ask("programs.skip", {"job": "j999"})["error"]["code"] == "not_found"
    jid = _press_remove(app, cl, key)
    assert _wait(app, waiting.is_set)
    assert cl.ask("programs.remove", {"key": key, "confirmed": True})["error"]["code"] == "busy"
    assert cl.ask("job.cancel", {"job": jid})["error"]["code"] == "busy"
    assert cl.ask("programs.skip", {"job": jid})["result"]["skipped"]
    r = _job_end(cl, jid)["result"]
    # 제거 프로그램 파일이 없는 것 → '이름만 남음'이라 그 줄을 고를 수 있게 (모든 사용자용이라 관리자 표시)
    assert r["status"] == "skipped" and r["still"]["stale"] and r["still"]["needs_admin"]
    assert [(x["kind"], x["path"], x["needs_admin"], x["checked"]) for x in r["leftovers"]] == [("regkey", key, True, False)]
    # 설치 폴더가 아직 있는데 찌꺼기로 내밀지 않는다
    assert inst not in [x["path"] for x in r["leftovers"]]


def test_uninstallers_never_run_together(world, monkeypatch):
    env, reg, inst, _ = world
    p = programs.read_programs(reg)[0]
    go, inside = threading.Event(), threading.Event()

    def run(*a, **k):
        inside.set()
        go.wait(5)
        return uninstall.UninstallResult("removed", "")

    monkeypatch.setattr(uninstall, "_run_uninstaller", run)
    first = []
    t = threading.Thread(target=lambda: first.append(uninstall.run_uninstaller(p, False, lambda: True, threading.Event())))
    t.start()
    assert inside.wait(5)
    r = uninstall.run_uninstaller(p, False, lambda: True, threading.Event())
    assert r.status == "failed" and "다른 프로그램을 제거하는 중" in r.message
    go.set()
    t.join(5)
    assert first[0].status == "removed"
    assert uninstall.run_uninstaller(p, False, lambda: True, threading.Event()).status == "removed"


def test_needs_admin_marks(tmp_path, monkeypatch):
    from bangju.engine.menu import programs as menu

    monkeypatch.setattr(winfs, "can_delete", lambda p: "막힘" not in p)
    d = tmp_path / "x"
    for path, kind, admin, want in ((str(d / "막힘"), "dir", False, True), (str(d / "내것"), "dir", False, False),
                                    (str(d / "막힘"), "dir", True, False), ("HKLM\\SOFTWARE\\A", "regkey", False, True),
                                    ("HKCU\\Software\\A", "regkey", False, False), ("HKLM\\SOFTWARE\\A", "regkey", True, False)):
        r = menu._leftover_row(0, Leftover(kind, path, "high", "이유", "A"), admin)
        assert (r["needs_admin"], r["checked"]) == (want, not want), (path, admin)


def test_show_program_in_window(counter, monkeypatch):
    app, c = counter
    reg = regtool.FakeRegistry({f"{UCU}\\Zed": {"DisplayName": "Zed Tool", "UninstallString": "z.exe"},
                                f"{UCU}\\Abc": {"DisplayName": "Abc Tool", "UninstallString": "a.exe"}})
    monkeypatch.setattr(regtool, "default_reader", lambda: reg)
    from bangju.app import _make_window

    c.window_factory = _make_window
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    r = cl.ask("show", {"program": f"{UCU}\\Zed"}, 60)["result"]
    assert r == {"tab": "programs", "window": True, "found": True}
    t = c.window.programs.tree
    assert t.currentItem().text(0) == "Zed Tool" and not c.window.programs.checked()
    assert cl.ask("show", {"program": f"{UCU}\\Nope"})["result"]["found"] is False
    assert "found" not in cl.ask("show", {"tab": "history"})["result"]
    c.window.close()
    cl.close()


# ------------------------------------------------------------ 게임 지우기
@pytest.fixture
def gworld(counter, tmp_path, monkeypatch):
    app, c = counter
    home = tmp_path / "home"
    env, reg, inst, upd = build_world(str(home))
    from bangju.engine.menu import games as menu, programs as pmenu

    db = str(tmp_path / "j.db")
    monkeypatch.setattr(menu, "_journal", lambda: journal.Journal(db, "_정리대기", root_override=str(tmp_path / "drive")))
    monkeypatch.setattr(menu, "_backup_dir", lambda: str(tmp_path / "세이브 보관함"))
    monkeypatch.setattr(pmenu, "_reader", lambda: reg)
    monkeypatch.setattr(gamearchive, "_running_in", lambda f: [])
    games = tmp_path / "games"
    gdir = _mv_game(games)
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    assert _done(cl, cl.ask("games.scan", {"roots": [str(games)]}))["event"] == "job.done"
    yield app, c, cl, reg, gdir, env, lambda: journal.Journal(db, "_정리대기", root_override=str(tmp_path / "drive"))
    cl.close()
    programs.set_env(None)


def test_order_game_remove_and_restore(gworld):
    app, c, cl, reg, gdir, env, jr = gworld
    lnk = os.path.join(env.desktops[0], "용사.lnk")
    make_lnk(lnk, str(gdir / "Game.exe"))
    r = cl.ask("games.remove_info", {"path": str(gdir)})["result"]
    assert r["exists"] and r["block"] is None and r["shortcuts"] == [lnk] and r["archive"] == ""
    assert cl.ask("games.remove", {"path": str(gdir)})["error"]["code"] == "needs_confirm"
    assert _done(cl, cl.ask("games.remove", {"path": str(gdir), "what": "both", "confirmed": True}))["error"]["reason"] == "no_archive"
    assert gdir.is_dir()
    r = _done(cl, cl.ask("games.remove", {"path": str(gdir), "confirmed": True}))["result"]
    assert r["moved"] and r["ok"] == 2 and r["saves"] == 1 and os.path.isfile(r["saves_zip"]) and not r["failed"]
    assert not gdir.exists() and not os.path.exists(lnk)
    assert cl.ask("games.list")["result"]["games"] == []
    j = jr()
    b = j.batches()[0]
    assert (b.kind, b.title) == ("games", "게임 지우기: 용사 이야기")
    assert not j.restore_moves(j.moves(b.id)).failed
    j.close()
    assert (gdir / "Game.exe").is_file() and os.path.exists(lnk)
    assert [g["name"] for g in cl.ask("games.list")["result"]["games"]] == ["용사 이야기"], "되돌리면 목록에도 돌아온다"
    # 바로가기·백업 없이
    r = _done(cl, cl.ask("games.remove", {"path": str(gdir), "backup": False, "shortcuts": False, "confirmed": True}))["result"]
    assert r["ok"] == 1 and r["saves_zip"] == "" and os.path.exists(lnk)


def test_order_game_remove_refuses(gworld, tmp_path, monkeypatch):
    app, c, cl, reg, gdir, env, jr = gworld
    other = tmp_path / "내 문서들"
    (other / "a").mkdir(parents=True)
    # 방주가 모르는 폴더는 옮기지 않는다
    assert cl.ask("games.remove_info", {"path": str(other)})["error"]["reason"] == "not_game"
    assert _done(cl, cl.ask("games.remove", {"path": str(other), "confirmed": True}))["error"]["reason"] == "not_game"
    assert cl.ask("games.remove", {"path": "games", "confirmed": True})["error"]["code"] == "bad_args"

    def why():
        a = cl.ask("games.remove_info", {"path": str(gdir)})["result"]["block"]
        b = _done(cl, cl.ask("games.remove", {"path": str(gdir), "confirmed": True}))["error"]
        assert a["reason"] == b["reason"] and gdir.is_dir()
        return a

    # 설치 목록에 있는 게임 → 제거 프로그램으로
    reg.set_key(f"{U}\\Hero", {"DisplayName": "용사 이야기", "InstallLocation": str(gdir), "UninstallString": "u.exe"})
    b = why()
    assert b["reason"] == "installed" and b["key"] == f"{U}\\Hero" and "용사 이야기" in b["text"]
    # 게임 여러 개가 든 폴더의 런처라면 이 게임을 설치한 것이 아니다
    _mv_game(gdir.parent, "다른 게임")
    _done(cl, cl.ask("games.scan", {"roots": [str(gdir.parent)]}))
    reg.set_key(f"{U}\\Hero", {"DisplayName": "런처", "InstallLocation": str(gdir.parent), "UninstallString": "u.exe"})
    assert cl.ask("games.remove_info", {"path": str(gdir)})["result"]["block"] is None
    reg.delete_key(f"{U}\\Hero")
    (gdir / ".egstore").mkdir()
    assert why()["reason"] == "epic"
    (gdir / ".egstore").rmdir()
    monkeypatch.setattr(gamearchive, "_running_in", lambda f: ["Game.exe"])
    assert why()["reason"] == "running"
    monkeypatch.setattr(gamearchive, "_running_in", lambda f: [])
    rec = next(r for r in gamecache.load()["games"] if r["path"] == str(gdir))
    gamecache.put({**rec, "steam_managed": True, "steam_appid": "123"})
    assert why()["appid"] == "123"


@needs_7z
def test_order_remove_packed_game(gworld, tmp_path):
    app, c, cl, reg, gdir, env, jr = gworld
    store = tmp_path / "압축본"
    _done(cl, cl.ask("games.archive", {"path": str(gdir), "dest": str(store), "backup_saves": False, "confirmed": True}), 60)
    assert not gdir.exists()
    r = cl.ask("games.remove_info", {"path": str(gdir)})["result"]
    assert not r["exists"] and r["block"] is None and r["archive"].endswith(".7z") and r["archive_size"] > 0
    arc = r["archive"]
    r = _done(cl, cl.ask("games.remove", {"path": str(gdir), "what": "archive", "confirmed": True}))["result"]
    assert r["moved"] and r["ok"] == 2 and not os.path.exists(arc) and os.listdir(store) == []
    assert cl.ask("games.list")["result"]["games"] == []
    j = jr()
    assert j.batches()[0].title == "게임 지우기: 용사 이야기 (압축본)"
    assert not j.restore_moves(j.moves(j.batches()[0].id)).failed
    j.close()
    assert [g["state"] for g in cl.ask("games.list")["result"]["games"]] == ["archived"], "되돌리면 📦 로 돌아온다"
    # 풀어 둔 게임: 폴더와 압축본을 같이
    _done(cl, cl.ask("games.unpack", {"archive": arc, "confirmed": True}), 60)
    r = _done(cl, cl.ask("games.remove", {"path": str(gdir), "what": "both", "backup": False, "confirmed": True}))["result"]
    assert r["moved"] and r["ok"] == 3 and not gdir.exists() and os.listdir(store) == []


def test_unsure_drops_what_the_person_refused(gworld, tmp_path):
    app, c, cl, reg, gdir, env, jr = gworld
    d = tmp_path / "tools" / "도구"
    d.mkdir(parents=True)
    rec = gamecache.load()
    gamecache.save(rec["games"], rec["roots"], [{"path": str(d), "exe": str(d / "t.exe"), "why": "게임 엔진이나 세이브가 없어요"}])
    assert [u["path"] for u in cl.ask("games.list")["result"]["unsure"]] == [str(d)]
    _done(cl, cl.ask("games.mark", {"path": str(d), "game": False}))
    r = cl.ask("games.list")["result"]
    assert r["unsure"] == [] and r["unsure_count"] == 0 and r["not_games"] == [str(d)]


# ------------------------------------------------------------ PC 상태
def test_health_top_and_quick_second_answer(counter, monkeypatch):
    app, c = counter
    from bangju.engine.menu import health as menu

    menu._watch.update(at=0.0, sampler=None, checker=None)
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    first = cl.ask("health.status", {"top": 5}, 30)["result"]
    assert 1 <= len(first["top"]) <= 5 and first["top"] == sorted(first["top"], key=lambda t: -t["mem"])
    assert {"name", "mem", "cpu", "count", "hung", "exe"} <= set(first["top"][0])
    sampler = menu._watch["sampler"]
    slept = []
    monkeypatch.setattr(menu.time, "sleep", lambda s: slept.append(s) if s >= 0.1 else None)  # 이 시험의 손님도 잠깐씩 쉰다
    second = cl.ask("health.status", {"top": 3}, 30)["result"]
    assert len(second["top"]) <= 3 and menu._watch["sampler"] is sampler and not slept, "이어서 보면 기다리지 않는다"
    assert "top" in cl.ask("health.status")["result"] and cl.ask("health.status")["result"]["top"] == []
    assert cl.ask("health.status", {"top": "많이"})["ok"]
    menu._watch["at"] = -1000.0  # 한참 쉬었으면 새로
    cl.ask("health.status", {"top": 1}, 30)
    assert menu._watch["sampler"] is not sampler and slept
    cl.close()


def test_cpu_is_measured_across_threads():
    """계산대 주문은 부를 때마다 다른 스레드에서 돈다 — 그래도 앞에 잰 값과 견준다 (1.9.0: 늘 0%로 나오던 것)."""
    from bangju.core import tasks

    if tasks.psutil is None:
        pytest.skip("psutil 없음")

    def ask():
        got = []
        t = threading.Thread(target=lambda: got.append(tasks.total_cpu()))
        t.start()
        t.join()
        return got[0]

    ask()
    end = time.time() + 0.6
    while time.time() < end:  # 바쁘게
        sum(range(1000))
    pct = ask()
    assert 0 < pct <= 100
    assert ask() == pct, "바로 다시 물으면 방금 값"


# ------------------------------------------------------------ 잠깐 잡혀 있는 파일 옮기기
class _Busy(PermissionError):
    winerror = 32


def test_move_waits_for_a_file_held_for_a_moment(tmp_path, monkeypatch):
    f = [tmp_path / f"사진 {i}.png" for i in range(3)]
    for p in f:
        p.write_bytes(b"x")
    j = journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "d"))
    real, held, slept = os.rename, {str(f[1]): 3}, []

    def rename(a, b):
        n = next((k for k in held if a.endswith(os.path.basename(k))), None)
        if n and held[n] > 0:
            held[n] -= 1
            raise _Busy(13, "쓰는 중")
        real(a, b)

    monkeypatch.setattr(journal.os, "rename", rename)
    monkeypatch.setattr(journal.time, "sleep", slept.append)
    items = [journal.MoveItem(str(p), 1, "") for p in f]
    bid, res = j.move_files("photos", "모으기", items)
    assert res.ok == 3 and not res.failed and slept == [0.2] * 3
    # 정말 쓰는 중이면 작업 하나에 3초까지만 기다리고 까닭을 말한다. 되돌리기도 같다
    held[str(f[0])] = held[str(f[2])] = 10**6
    slept.clear()
    back = j.restore_moves(j.moves(bid))
    assert back.ok == 1 and len(back.failed) == 2 and 14 <= len(slept) <= 16
    j.close()


# ------------------------------------------------------------ 진짜 윈도우
@pytest.mark.skipif(not WIN, reason="진짜 윈도우")
def test_windows_move_waits_for_open_file(tmp_path):
    f = tmp_path / "미리 보는 사진.png"
    f.write_bytes(b"x" * 100)
    h = open(f, "rb")  # 방주의 미리 보기·백신처럼 읽는 중
    with pytest.raises(PermissionError) as e:
        os.rename(f, tmp_path / "다른 이름.png")
    assert e.value.winerror == 32
    threading.Timer(0.6, h.close).start()
    j = journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "d"))
    _b, res = j.move_files("photos", "모으기", [journal.MoveItem(str(f), 100, "")])
    j.close()
    assert res.ok == 1 and not res.failed and not f.exists()


@pytest.mark.skipif(not WIN, reason="진짜 윈도우")
def test_windows_can_delete(tmp_path):
    f = tmp_path / "내 폴더"
    f.mkdir()
    assert winfs.can_delete(str(f)) is True and f.is_dir()
    assert winfs.can_delete(str(tmp_path / "없음")) is None
    user = os.environ["USERNAME"]
    try:  # 이 폴더의 지우기와, 윗폴더의 '안의 것 지우기'를 막는다 (Program Files 를 보통 권한으로 볼 때와 같음)
        for p, right in ((f, "(DE)"), (tmp_path, "(DC)")):
            subprocess.run(["icacls", str(p), "/deny", f"{user}:{right}"], check=True, capture_output=True)
        assert winfs.can_delete(str(f)) is False and f.is_dir()
    finally:
        for p in (f, tmp_path):
            subprocess.run(["icacls", str(p), "/remove:d", user], capture_output=True)
    assert winfs.can_delete(str(f)) is True


@pytest.mark.skipif(not WIN, reason="진짜 윈도우 설치 목록·제거 프로그램")
def test_windows_real_remove_clean_restore(counter, tmp_path, monkeypatch):
    """지어낸 프로그램을 진짜 설치 목록(현재 사용자)에 넣고: 찾기 → 방주 확인 창 [제거] → 제거 프로그램이 진짜로 돌고 →
    남은 설치 폴더·레지스트리를 찾아 치우고 → 되돌린다."""
    import winreg

    from bangju.engine.menu import programs as menu
    from bangju.ui import person_ask

    app, c = counter
    name = "Bangju Selftest Comet"
    sub = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{name}"
    inst = tmp_path / name
    (inst / "conf").mkdir(parents=True)
    (inst / "comet.exe").write_bytes(b"MZ")
    (inst / "conf" / "남은 설정.ini").write_text("x", encoding="utf-8")
    un = tmp_path / "comet uninstall.py"  # 제거 프로그램: 실행 파일과 설치 목록 줄만 지우고 설정은 남긴다
    un.write_text("import os, sys, winreg\n"
                  f"os.remove(r'{inst / 'comet.exe'}')\n"
                  f"winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER, r'{sub}', winreg.KEY_WOW64_64KEY)\n", encoding="utf-8")
    acc = winreg.KEY_ALL_ACCESS | winreg.KEY_WOW64_64KEY
    vals = {"DisplayName": name + " 1.0", "InstallLocation": str(inst), "UninstallString": f'"{sys.executable}" "{un}"',
            "Publisher": "Bangju Selftest"}
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, sub, 0, acc) as k:
        for n, v in vals.items():
            winreg.SetValueEx(k, n, 0, winreg.REG_SZ, v)
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, rf"Software\{name}", 0, acc) as k:
        winreg.SetValueEx(k, "테마", 0, winreg.REG_SZ, "밤")
    monkeypatch.setattr(menu, "_journal", lambda: journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "drive")))
    monkeypatch.setattr(uninstall, "create_restore_point", lambda d: uninstall.RestoreResult("skipped", "시험에서는 안 만듦"))
    c.person_ask = person_ask.ask
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    reg = regtool.default_reader()
    try:
        r = cl.ask("programs.find", {"paths": [str(inst / "comet.exe")], "names": [name]}, 60)["result"]
        assert [(f["name"], f["sure"]) for f in r["found"]] == [(name + " 1.0", True)], r
        key = r["found"][0]["key"]
        jid = _press_remove(app, cl, key)
        r = _job_end(cl, jid, 90)["result"]
        assert r["status"] == "removed" and not reg.exists(key) and not (inst / "comet.exe").exists(), r
        rows = {x["path"].lower(): x for x in r["leftovers"]}
        want = [str(inst).lower(), rf"hkcu\software\{name}".lower()]
        assert set(want) <= set(rows) and not any(rows[w]["needs_admin"] for w in want), rows
        end = _done(cl, cl.ask("programs.clean", {"token": r["token"], "ids": [rows[w]["id"] for w in want], "confirmed": True}), 60)
        assert end["result"]["ok"] == 2 and not end["result"]["failed"], end
        assert not inst.exists() and not reg.exists(rf"HKCU\Software\{name}")
        j = journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "drive"))
        assert not j.restore_moves(j.moves(j.batches()[0].id)).failed
        j.close()
        assert (inst / "conf" / "남은 설정.ini").is_file() and reg.values(rf"HKCU\Software\{name}")["테마"] == "밤"
    finally:
        cl.close()
        for s in (sub, rf"Software\{name}"):
            try:
                winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER, s, winreg.KEY_WOW64_64KEY)
            except OSError:
                pass
