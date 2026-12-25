"""1.17.0: 모아 안의 [프로그램 지우기] (programs.list·info·forget·orphans·traces, 여러 개 제거), 작업 관리의 앱·백그라운드 나누기."""

import os
import time

import pytest

from bangju.core import programs, regsweep, regtool, tasks, uninstall
from bangju.engine.menu import programs as menu

from test_130 import counter  # noqa: F401 — 고정 장치
from test_190 import _box, _done, _fake_run, _job_end, pworld, world  # noqa: F401 — 고정 장치
from test_programs import U, UCU, _w

OK = {"confirmed": True}
VC = U + "\\{11111111-2222-3333-4444-555555555555}"


def _rows(cl):
    r = cl.ask("programs.list")["result"]
    return {x["name"]: x for x in r["rows"]}, r


# ------------------------------------------------------------ 목록
def test_list_rows_icon_and_stale(pworld):
    app, c, cl, reg, inst, jr, env = pworld
    card = {m["cmd"]: m for m in cl.ask("hello", {"client": "moa"})["result"]["menu"]}
    assert all(card[k]["changes"] == "none" for k in ("programs.list", "programs.info", "programs.dirs", "programs.orphans", "programs.traces"))
    assert card["programs.forget"]["changes"] == card["programs.clean"]["changes"] == "system"
    _w(os.path.join(inst, "Foo Editor.exe"))
    _w(os.path.join(inst, "unins000.exe"))
    rows, r = _rows(cl)
    foo = rows["Foo Editor 1.2 (x64)"]
    assert r["admin"] is False and len(r["rows"]) == 11 and foo["install_dir"] == inst and not foo["hidden"] and not foo["stale"]
    assert foo["icon"] == os.path.join(inst, "Foo Editor.exe"), "설치 목록에 아이콘이 없으면 설치 폴더에서 이름이 이어지는 실행 파일"
    assert rows["Some Component"]["hidden"] and rows["Microsoft Edge"]["protect"] == "block" and not rows["Microsoft Edge"]["stale"]
    # 설치 폴더가 없어졌으면 '이름만 남은 듯'
    os.rename(inst, inst + " 옮김")
    assert _rows(cl)[0]["Foo Editor 1.2 (x64)"]["stale"]
    i = cl.ask("programs.info", {"key": f"{U}\\FooEditor"})["result"]
    assert i["stale"] and i["stale_why"] and not i["dir_exists"] and i["scope_label"] == "모든 사용자"
    assert cl.ask("programs.info", {"key": "없는 것"})["error"]["code"] == "not_found"


def test_icon_sources(tmp_path):
    a, b = tmp_path / "a b.exe", tmp_path / "x.ico"
    a.write_bytes(b"MZ")
    b.write_bytes(b"ico")
    P = lambda **k: programs.Program(key="k", scope="user", name="무엇", **k)  # noqa: E731
    for text in (f"{a},0", f'"{a}",-101', str(a), f'"{a}"'):
        assert programs.icon_path(P(icon=text)) == str(a), text
    assert programs.icon_path(P(icon=str(b))) == str(b)
    assert programs.icon_path(P(icon=str(tmp_path / "없는 곳" / "없음.exe"))) == "" and programs.icon_path(P(icon="C:\\x\\y.dll,3")) == ""
    code = "{11111111-2222-3333-4444-555555555555}"
    from bangju.core.regclean import packed_guid

    reg = regtool.FakeRegistry({f"HKLM\\Software\\Classes\\Installer\\Products\\{packed_guid(code)}": {"ProductIcon": str(b)}})
    assert programs.icon_path(P(msi=True, msi_code=code), reg) == str(b)


def test_unplugged_drive_is_not_gone(monkeypatch):
    """드라이브가 빠져 있으면 '이미 없어졌다'고 하지 않는다."""
    p = programs.Program(key=f"{U}\\X", scope="user", name="여행 게임", location="Q:\\놀이\\여행", uninstall='"Q:\\놀이\\여행\\un.exe"')
    monkeypatch.setattr(uninstall.os.path, "splitdrive", lambda x: (x[:2], x[2:]) if x[1:2] == ":" else ("", x))
    monkeypatch.setattr(uninstall.os.path, "isabs", lambda x: x[1:2] == ":" or x.startswith("/"))
    assert not uninstall.diagnose(p, True).stale
    real = os.path.exists
    monkeypatch.setattr(uninstall.os.path, "exists", lambda x: str(x).startswith("Q:") and len(str(x)) == 3 or real(x))
    assert uninstall._missing("Q:\\놀이\\여행"), "드라이브는 있는데 폴더가 없으면 없어진 것"


# ------------------------------------------------------------ 여러 개 제거
def test_remove_many_one_question(pworld, monkeypatch):
    app, c, cl, reg, inst, jr, env = pworld
    keys = [f"{U}\\FooEditor", f"{U}\\FooUpdater", f"{UCU}\\DMMGamePlayer"]
    ran = []

    def go(p, still, skip):
        ran.append(p.name)
        if "Updater" in p.name:
            return uninstall.UninstallResult("still", "아직 목록에 있어요.")
        reg.delete_key(p.key)
        return uninstall.UninstallResult("removed", "제거했어요.")

    _fake_run(monkeypatch, go)
    for bad in ({"keys": []}, {"keys": "x"}, {"keys": [keys[0], "HKLM\\SOFTWARE\\Microsoft"]}, {"keys": [f"{U}\\k{i}" for i in range(51)]}):
        assert cl.ask("programs.remove", {**bad, **OK})["error"]["code"] == "bad_args", bad
    # 하나라도 건드리면 안 되는 것이 있으면 아무것도 하지 않는다
    assert _done(cl, cl.ask("programs.remove", {"keys": [keys[0], U + "\\Edge"], "caution": True, **OK}))["error"]["reason"] == "protected"
    assert _done(cl, cl.ask("programs.remove", {"keys": [keys[0], VC], **OK}))["error"]["reason"] == "protected"
    jid = cl.ask("programs.remove", {"keys": keys + [keys[0].lower()], **OK})["result"]["job"]
    box = _box(app)
    assert "프로그램 3개를" in box.text() and all(n in box.text() for n in ("Foo Editor", "Foo Soft Updater", "DMM GAME PLAYER"))
    assert box.defaultButton().text() == "취소" and not ran
    next(b for b in box.buttons() if b.text() == "제거").click()
    r = _job_end(cl, jid)["result"]
    assert len(ran) == 3 and [x["status"] for x in r["programs"]] == ["removed", "still", "removed"]
    assert r["message"] == "3개 중 2개를 제거했어요." and r["status"] == "still" and r["programs"][1]["still"]["reasons"]
    assert inst in [x["path"] for x in r["leftovers"]] and r["token"]
    texts = [m["text"] for m in cl.got if m.get("job") == jid and m.get("phase") == "run"]
    assert any(t.startswith("(2/3) Foo Soft Updater") for t in texts), texts


def test_caution_needs_a_person_who_saw_the_note(pworld, monkeypatch):
    app, c, cl, reg, inst, jr, env = pworld
    _fake_run(monkeypatch, lambda p, still, skip: uninstall.UninstallResult("removed", "제거했어요."))
    assert _done(cl, cl.ask("programs.remove", {"key": VC, **OK}))["error"]["reason"] == "protected"
    jid = cl.ask("programs.remove", {"key": VC, "caution": True, **OK})["result"]["job"]
    box = _box(app)
    assert "다른 프로그램이 실행되지 않을 수 있어요" in box.text()
    box.defaultButton().click()
    assert _job_end(cl, jid)["result"]["declined"]


def test_skip_all_leaves_the_rest(pworld, monkeypatch):
    app, c, cl, reg, inst, jr, env = pworld
    ran = []

    def wait(p, still, skip):
        ran.append(p.name)
        while not skip.is_set():
            time.sleep(0.01)
        return uninstall.UninstallResult("skipped", "기다리지 않고 넘어갔어요.")

    _fake_run(monkeypatch, wait)
    jid = cl.ask("programs.remove", {"keys": [f"{U}\\FooEditor", f"{U}\\FooUpdater", f"{UCU}\\DMMGamePlayer"], **OK})["result"]["job"]
    next(b for b in _box(app).buttons() if b.text() == "제거").click()
    cl.wait_for(lambda m: m.get("job") == jid and "(1/3)" in m.get("text", ""), 10)
    while not ran:
        time.sleep(0.01)
    assert cl.ask("programs.skip", {"job": jid})["ok"]  # 하나만 넘기면 다음 것으로
    cl.wait_for(lambda m: m.get("job") == jid and "(2/3)" in m.get("text", ""), 10)
    while len(ran) < 2:
        time.sleep(0.01)
    assert cl.ask("programs.skip", {"job": jid, "all": True})["ok"]
    r = _job_end(cl, jid)["result"]
    assert len(ran) == 2 and [x["status"] for x in r["programs"]] == ["skipped"] * 3 and "앞에서 그만" in r["programs"][2]["message"]


# ------------------------------------------------------------ 이름만 지우기
def test_forget_only_when_it_is_really_gone(pworld):
    app, c, cl, reg, inst, jr, env = pworld
    key = f"{U}\\FooEditor"
    _w(os.path.join(inst, "unins000.exe"))
    assert cl.ask("programs.forget", {"keys": [key]})["error"]["code"] == "needs_confirm"
    assert _done(cl, cl.ask("programs.forget", {"keys": [key], **OK}))["error"]["reason"] == "not_stale" and reg.exists(key)
    os.rename(inst, inst + " 옮김")
    r = _done(cl, cl.ask("programs.forget", {"keys": [key, U + "\\Edge"], **OK}))["result"]
    assert r["ok"] == 1 and not reg.exists(key) and reg.exists(U + "\\Edge") and os.path.isdir(inst + " 옮김")
    j = jr()
    assert j.batches()[0].title == "설치 목록에서 이름 지우기"
    j.close()


# ------------------------------------------------------------ 남은 폴더
def test_orphans_find_clean_and_changed_since(pworld, monkeypatch):
    app, c, cl, reg, inst, jr, env = pworld
    monkeypatch.setattr(uninstall, "running_exe_paths", lambda: [])
    from bangju.core import usagehold

    running = []
    monkeypatch.setattr(usagehold, "running_exes", lambda: running)
    gone = os.path.join(env.program_files[0], "Vanished Tool")
    data = os.path.join(env.appdata, "Vanished Data")
    busy = os.path.join(env.local_appdata, "Portable Thing")
    _w(os.path.join(gone, "a", "left.dat"), b"x" * 5000)
    _w(os.path.join(data, "conf.ini"), b"x" * 100)
    _w(os.path.join(busy, "thing.exe"), b"MZ")
    r = _done(cl, cl.ask("programs.orphans"))["result"]
    rows = {x["path"]: x for x in r["items"]}
    assert set(rows) >= {gone, data, busy} and inst not in rows and os.path.dirname(inst) not in rows
    assert rows[gone]["area"] == "PF" and rows[gone]["size"] == 5000 and rows[gone]["level"] in ("ok", "caution") and rows[busy]["has_exe"]
    ids = [rows[p]["id"] for p in (gone, data, busy)]
    assert cl.ask("programs.clean", {"token": r["token"], "ids": ids})["error"]["code"] == "needs_confirm"
    # 찾은 뒤에: 하나는 켜졌고, 하나는 다시 깔렸다 → 그 둘은 옮기지 않는다
    running.append(os.path.join(busy, "thing.exe"))
    reg.set_key(f"{U}\\Back", {"DisplayName": "Vanished Data", "InstallLocation": data, "UninstallString": "x.exe"})
    end = _done(cl, cl.ask("programs.clean", {"token": r["token"], "ids": ids, **OK}))["result"]
    assert end["ok"] == 1 and end["done"] == [rows[gone]["id"]] and not os.path.exists(gone)
    why = {f["path"]: f["why"] for f in end["failed"]}
    assert "켜져 있는" in why[busy] and "바뀌었어요" in why[data] and os.path.isdir(data) and os.path.isdir(busy)
    j = jr()
    b = j.batches()[0]
    assert (b.kind, b.title) == ("orphans", "남은 폴더") and not j.restore_moves(j.moves(b.id)).failed
    j.close()
    assert os.path.isfile(os.path.join(gone, "a", "left.dat"))


def test_program_files_itself_never_moves(pworld):
    app, c, cl, reg, inst, jr, env = pworld
    judge = menu._orphan_judge()
    from bangju.core.programs import Orphan

    for p in (env.program_files[0], env.windir, os.path.join(env.windir, "x"), env.appdata, env.program_data, env.home):
        os.makedirs(p, exist_ok=True)
        assert menu._orphan_verdict(judge, Orphan(p, "x")).level == "block", p


# ------------------------------------------------------------ 남은 레지스트리
def test_traces_by_name_and_whole(pworld, monkeypatch):
    app, c, cl, reg, inst, jr, env = pworld
    assert cl.ask("programs.traces", {"names": ["a"]})["error"]["reason"] == "name"
    reg.set_key("HKCU\\Software\\Lost Game", {"InstallPath": "C:\\없는 곳\\Lost Game"})
    r = _done(cl, cl.ask("programs.traces", {"names": ["Lost Game", "x"]}))["result"]
    row = next(x for x in r["items"] if x["path"].startswith("HKCU\\Software\\Lost Game"))
    assert not r["whole"] and r["alive"] == [] and row["what"] == "software" and row["what_label"] and not row["needs_admin"]
    # 아직 깔려 있는 것이면 하나도 미리 고르지 않는다
    live = _done(cl, cl.ask("programs.traces", {"names": ["Foo Editor"]}))["result"]
    assert live["alive"] and live["items"] and not any(x["checked"] for x in live["items"])
    end = _done(cl, cl.ask("programs.clean", {"token": r["token"], "ids": [row["id"]], **OK}))["result"]
    assert end["ok"] == 1 and end["done"] == [row["id"]] and not reg.exists("HKCU\\Software\\Lost Game")
    j = jr()
    assert j.batches()[0].title.startswith("레지스트리 흔적 지우기: ")
    j.close()
    # 전체에서: 가리키는 곳이 없는 것만
    monkeypatch.setattr(regsweep.find_all, "__kwdefaults__", {**regsweep.find_all.__kwdefaults__, "look": lambda p: False if "없는 곳" in p else True})
    reg.set_key(f"{UCU}\\Ghost", {"DisplayName": "Ghost App", "InstallLocation": "C:\\없는 곳\\Ghost", "UninstallString": '"C:\\없는 곳\\Ghost\\un.exe"'})
    w = _done(cl, cl.ask("programs.traces"))["result"]
    ghost = next(x for x in w["items"] if x["name"] == "Ghost App")
    assert w["whole"] and [x["name"] for x in w["items"] if x["checked"]] == ["Ghost App"] and ghost["confidence"] == "high"
    # 오래된 결과로는 지우지 않는다
    menu._found[w["token"]].at -= menu.STALE_SECONDS + 1
    assert cl.ask("programs.clean", {"token": w["token"], "ids": [ghost["id"]], **OK})["error"]["reason"] == "stale"
    assert reg.exists(f"{UCU}\\Ghost")


def test_reading_and_removing_do_not_block_each_other(pworld):
    from bangju.engine.menu import items

    it = items()
    assert len({it[c].group for c in ("programs.orphans", "programs.traces", "programs.dirs", "programs.remove")}) == 4, "읽는 일끼리도 서로 막지 않는다"
    assert it["programs.remove"].group == it["programs.clean"].group == it["programs.forget"].group == "programs"
    assert it["programs.orphans"].cancel and not it["programs.forget"].cancel


# ------------------------------------------------------------ 작업 관리: 앱·백그라운드·윈도우 프로세스
def test_task_kinds():
    G = lambda safety, front=False: tasks.Group("k", "n", "d", safety, front=front).kind  # noqa: E731
    assert G(tasks.APP, True) == "app" and G(tasks.APP) == "back" and G(tasks.UNKNOWN) == "back" and G(tasks.SELF) == "back"
    assert G(tasks.CORE) == G(tasks.WINDOWS) == "windows" and G(tasks.WINDOWS, True) == "app", "메모장처럼 창을 띄운 윈도우 것은 앱"


@pytest.mark.skipif(not tasks.available(), reason="psutil 이 없다")
def test_front_window_goes_to_its_group(monkeypatch):
    me = os.getpid()
    monkeypatch.setattr(tasks, "self_pids", lambda: set())
    monkeypatch.setattr(tasks, "front_pids", lambda: {me})
    s = tasks.Sampler()
    by = {p.pid: g for g in s.sample(details=False) for p in g.procs}
    assert by[me].kind == "app" and any(g.kind != "app" for g in by.values())


@pytest.mark.skipif(os.name != "nt", reason="진짜 윈도우 창")
def test_front_pids_on_windows(tmp_path):
    import subprocess

    p = subprocess.Popen([os.path.join(os.environ["SystemRoot"], "System32", "charmap.exe")])
    try:
        end = time.time() + 20
        while p.pid not in tasks.front_pids() and time.time() < end:
            time.sleep(0.2)
        assert p.pid in tasks.front_pids(), "창을 띄운 프로그램은 앱"
        import psutil

        names = {psutil.Process(x).name().lower() for x in tasks.front_pids() if psutil.pid_exists(x)}
        assert "applicationframehost.exe" not in names and "textinputhost.exe" not in names, names
    finally:
        p.kill()
        p.wait()
    assert p.pid not in tasks.front_pids()
