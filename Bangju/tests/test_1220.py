"""1.22.0: 자동 분류 한 벌(core/rulejob.py) — 방주 창 [자동 분류]·매일 자동 분류·모아(rules.*)가 같은 것을 쓴다."""

import json
import os
import time

import pytest

from bangju.core import gamecache, journal, programs, regtool, rulejob, rules, schedule
from bangju.settings import Settings

from test_130 import Client, _wait, counter  # noqa: F401 — counter 는 고정 장치
from test_1150 import _job
from test_programs import build_world
from test_rules import _w

OK = {"confirmed": True}


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """작은 PC: me(사용자 폴더) 안에 Downloads·AD(AppData)·PF(Program Files)·Windows. 게임 폴더와 깔린 프로그램도 하나씩."""
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    monkeypatch.setattr(programs, "_ENV", None)
    me = tmp_path / "me"
    build_world(str(me))
    app = str(tmp_path / "me" / "Downloads" / "그림판")
    reg = regtool.FakeRegistry({r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Paint":
                                {"DisplayName": "그림판", "InstallLocation": app, "UninstallString": f'"{app}\\un.exe"'}})
    monkeypatch.setattr(regtool, "default_reader", lambda: reg)
    monkeypatch.setattr(gamecache, "folders", lambda: [str(me / "Downloads" / "받은 게임")])
    d = me / "Downloads"
    for name, age in (("보고서.pdf", 3), ("여행.jpg", 50), ("영상.mp4", 1), ("옛 설치.exe", 40), ("메모.xyz", 5)):
        _w(str(d / name), age_days=age)
    return me


def _rules(me, sub=False) -> rules.RuleSet:
    rs = rules.default_ruleset(str(me / "Downloads"), str(me / "Pictures"), str(me / "Videos"), str(me / "Documents"))
    rs.sources[0].subfolders = sub
    return rs


def _key(planned):
    return [(p.path, p.size, p.mtime, p.rule_index, p.rule_name, p.action, p.dest) for p in planned]


# ------------------------------------------------------------ 무엇을 옮기나
def test_plain_downloads_same_as_before(pc):
    """평소처럼 쓰는 다운로드 폴더는 1.21.0 과 똑같이 분류된다."""
    s = Settings.load()
    rs = _rules(pc)
    old, a = rules.plan(rs, s.protected_folders, s.quarantine_name, excluded_folders=s.excluded_folders, excluded_names=s.excluded_names)
    new, b = rulejob.make_plan(s, rs)
    assert _key(old) == _key(new) and len(new) == 4
    assert (a.files, a.unmatched, a.skipped_busy) == (b.files, b.unmatched, b.skipped_busy) and not b.bad_dests and not b.skipped_dirs


def test_folders_that_must_stay_whole(pc):
    """하위 폴더까지 볼 때: 모양으로는 알 수 없는 게임·프로그램·AppData 폴더도 통째로 건너뛴다."""
    d = pc / "Downloads"
    for p in ("평범/사진.jpg", "그림판/자료/견본.png", "받은 게임/그림/얼굴.png", "steamapps/workshop/a.jpg"):
        _w(str(d / p), age_days=40)
    s = Settings.load()
    s.excluded_names = []
    old = {p.name for p in rules.plan(_rules(pc, True))[0]}
    assert {"견본.png", "얼굴.png", "a.jpg"} <= old, "1.21.0까지는 옮겨졌다"
    planned, st = rulejob.make_plan(s, _rules(pc, True))
    names = {p.name for p in planned}
    assert "사진.jpg" in names and not {"견본.png", "얼굴.png", "a.jpg"} & names
    why = {os.path.basename(p): w for p, w in st.skipped_dirs}
    assert why == {"그림판": "설치한 프로그램 폴더(그림판)", "받은 게임": "게임 폴더", "steamapps": "Steam 폴더"}


def test_source_itself_inside_a_program_folder(pc):
    for p in ("AD/Local/앱/캐시/a.jpg", "PF/앱/설명서.pdf", "Windows/Web/b.jpg", "Downloads/받은 게임/그림/c.png"):
        _w(str(pc / p), age_days=40)
    rs = _rules(pc)
    rs.sources = [rules.Source(str(pc / x)) for x in ("AD/Local/앱/캐시", "PF/앱", "Windows/Web", "Downloads/받은 게임/그림")]
    planned, st = rulejob.make_plan(Settings.load(), rs)
    assert planned == [] and st.files == 0
    assert [w for _p, w in st.skipped_dirs] == ["프로그램이 쓰는 자료 폴더", "설치한 프로그램 폴더", "윈도우 폴더", "게임 폴더"]
    # 사용자 폴더 전체를 넣어도 AppData·Program Files·윈도우 안은 보지 않는다
    _w(str(pc / "모음" / "편지.pdf"), age_days=5)
    s = Settings.load()
    s.excluded_folders = s.excluded_names = []
    rs.sources = [rules.Source(str(pc), True)]
    planned, st = rulejob.make_plan(s, rs)
    assert {p.name for p in planned} == {"편지.pdf"}  # Downloads 는 하위 폴더로 보면 설치 파일이 있어 '프로그램 폴더' (예전과 같음)
    assert {"AD", "PF", "Windows"} <= {os.path.relpath(p, pc).split(os.sep)[0] for p, _w in st.skipped_dirs}


def test_bad_destinations(pc):
    s = Settings.load()
    rs = _rules(pc)
    rs.rules = [rules.Rule("윈도우로", ext=["pdf"], move_to=str(pc / "Windows" / "받은 것")),
                rules.Rule("보관함으로", ext=["jpg"], move_to=str(pc / s.quarantine_name / "{year}")),
                rules.Rule("괜찮은 곳", ext=["mp4"], move_to=str(pc / "Downloads" / "영상"))]
    planned, st = rulejob.make_plan(s, rs)
    assert [p.name for p in planned] == ["영상.mp4"]
    assert [n for n, _w in st.bad_dests] == ["보관함으로", "윈도우로"] or [n for n, _w in st.bad_dests] == ["윈도우로", "보관함으로"]
    assert "쓰지 않은 기준" in rulejob.about(st, 1)
    assert [bool(rulejob.rule_problem(r, s)) for r in rs.rules] == [True, True, False]
    # 드라이브가 없으면 방주 폴더 안에 생긴다
    r = rules.Rule("상대", ext=["pdf"], move_to="받은 문서")
    assert "드라이브부터" in r.problem()
    assert rules.Rule("보관", ext=["pdf"], action="quarantine").problem() is None or not rules.Rule("보관", ext=["pdf"], action="quarantine").problem()


def test_same_names_get_a_mark(pc):
    d = pc / "Downloads"
    _w(str(d / "a" / "보고서.pdf"), age_days=3)
    _w(str(pc / "Documents" / "받은 문서" / "영수증.PDF"))
    _w(str(d / "영수증.pdf"), age_days=3)
    planned, _st = rulejob.make_plan(Settings.load(), _rules(pc, True))
    by = {os.path.relpath(p.path, d): p.clash for p in planned if p.name.endswith("pdf")}
    assert by["영수증.pdf"] is True
    assert sorted([by["보고서.pdf"], by[os.path.join("a", "보고서.pdf")]]) == [False, True]


def test_last_look_before_moving(pc, monkeypatch):
    s = Settings.load()
    d = pc / "Downloads"
    planned, _st = rulejob.make_plan(s, _rules(pc))
    assert len(rulejob.check(s, planned)[0]) == 4
    os.remove(d / "영상.mp4")
    _w(str(d / "보고서.pdf"), b"more" * 100)
    go, stay = rulejob.check(s, planned)
    assert {p.name for p in go} == {"여행.jpg", "옛 설치.exe"}
    why = {os.path.basename(p): w for p, w in stay}
    assert "이미 없어요" in why["영상.mp4"] and "바뀌어서" in why["보고서.pdf"]
    monkeypatch.setattr(gamecache, "folders", lambda: [str(d)])
    go, stay = rulejob.check(s, planned)
    assert not go and all("게임 폴더" in w for _p, w in stay)


def test_stop_and_progress(pc):
    from bangju.core.scanner import Cancelled

    for i in range(450):
        _w(str(pc / "Downloads" / f"그림{i}.jpg"), age_days=3)
    seen = []
    rulejob.make_plan(Settings.load(), _rules(pc), progress=lambda n, m: seen.append((n, m)))
    assert [n for n, _m in seen] == [200, 400]
    with pytest.raises(Cancelled):
        rulejob.make_plan(Settings.load(), _rules(pc), cancel=lambda: True)


# ------------------------------------------------------------ 주문
@pytest.fixture
def order(counter, pc, monkeypatch, tmp_path):
    from bangju.engine.menu import history, rules as menu

    app, c = counter
    monkeypatch.setattr(menu, "default_rules", lambda: _rules(pc))
    monkeypatch.setattr(menu, "_last", None)
    monkeypatch.setattr(history, "_journal",
                        lambda s=None: journal.Journal(str(tmp_path / "j.db"), "_정리대기", root_override=str(tmp_path / "drive")))
    task = {"at": None, "calls": []}

    def fake(args):
        task["calls"].append(args[0])
        if args[0] == "/Create":
            task["at"] = open(args[args.index("/XML") + 1], encoding="utf-16").read()
            return 0, "성공"
        if args[0] == "/Delete":
            had, task["at"] = task["at"], None
            return (0, "성공") if had else (1, "없음")
        return (0, "") if task["at"] else (1, "없음")

    monkeypatch.setattr(schedule, "_schtasks", fake)
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    yield app, c, cl, pc, task
    cl.close()


def _plan(cl):
    ev = _job(cl, "rules.plan", {})
    assert ev["event"] == "job.done", ev
    return ev["result"]


def _down(pc):
    return sorted(e.name for e in os.scandir(pc / "Downloads") if e.is_file())


def test_plan_run_and_undo(order, tmp_path):
    _app, _c, cl, pc, _t = order
    before = _down(pc)
    st = cl.ask("rules.get")["result"]
    assert [r["name"] for r in st["rules"]][0] == "오래된 설치파일" and st["rules"][0]["does"] and st["sources"][0]["there"]
    assert st["error"] == "" and os.path.exists(st["file"]) and st["auto"]["registered"] is False and st["plan"] == ""
    r = _plan(cl)
    assert r["rev"] == st["rev"] and _down(pc) == before, "미리 보기는 읽기만"
    assert [i[0] for i in r["items"]] == list(range(4)) and sum(g["count"] for g in r["groups"]) == 4
    hold = [g for g in r["groups"] if g["hold"]]
    assert len(hold) == 1 and "파일 5개 중 4개" in r["about"]
    ids = [i[0] for i in r["items"] if not i[1].endswith("jpg")]
    no = cl.ask("rules.run", {"plan": r["plan"], "items": ids})
    assert no["error"]["code"] == "needs_confirm", no
    ev = _job(cl, "rules.run", {"plan": r["plan"], "items": ids, **OK})
    assert ev["event"] == "job.done", ev
    out = ev["result"]
    assert (out["ok"], out["asked"], out["held"], out["failed_count"]) == (3, 3, 1, 0)
    assert _down(pc) == ["메모.xyz", "여행.jpg"] and (pc / "Documents/받은 문서/보고서.pdf").exists()
    back = _job(cl, "history.restore", {"batches": [out["batch"]], **OK})
    assert back["event"] == "job.done", back
    assert _down(pc) == before and not (pc / "Documents").exists()


def test_run_refuses_old_lists_and_changed_files(order):
    _app, _c, cl, pc, _t = order
    a = _plan(cl)
    b = _plan(cl)
    e = cl.ask("rules.run", {"plan": a["plan"], "items": [0], **OK})["error"]
    assert e["reason"] == "stale"
    for bad in ([], ["0"], [99], [True], None):
        assert not cl.ask("rules.run", {"plan": b["plan"], "items": bad, **OK})["ok"], bad
    i = next(i for i in b["items"] if i[1].endswith("보고서.pdf"))
    _w(i[1], b"changed" * 50)
    ev = _job(cl, "rules.run", {"plan": b["plan"], "items": [i[0]], **OK})
    assert ev["event"] == "job.failed" and "바뀌어서" in ev["error"]["message"], ev
    assert os.path.exists(i[1])


def test_save_keeps_others_changes(order):
    app, _c, cl, pc, _t = order
    st = cl.ask("rules.get")["result"]
    new = {"rev": st["rev"], "sources": [*st["sources"], {"path": str(pc / "Desk"), "subfolders": True}, {"path": str(pc / "Desk")}],
           "rules": [{**r, "enabled": r["name"] != "문서"} for r in st["rules"]]}
    assert cl.ask("rules.save", new)["error"]["code"] == "needs_confirm"
    out = cl.ask("rules.save", {**new, **OK})["result"]
    assert out["rev"] != st["rev"] and len(out["sources"]) == 2 and out["sources"][1]["subfolders"] is True
    assert [r["name"] for r in out["rules"] if not r["enabled"]] == ["문서"]
    assert cl.wait_for(lambda m: m.get("event") == "changed" and m["what"] == "rules")
    back = rules.load()
    assert back.sources[1].path == str(pc / "Desk") and [r.name for r in back.rules] == [r["name"] for r in st["rules"]]
    # 그 사이 방주 창이나 메모장에서 바뀌었으면 덮어쓰지 않는다
    e = cl.ask("rules.save", {**new, **OK})["error"]
    assert e["reason"] == "stale" and rulejob.rev() == out["rev"]
    for bad in ({"sources": [{"path": "그냥"}]}, {"rules": [{"name": "a", "ext": ["pdf"], "move_to": "그냥"}]}, {"rules": ["x"]}, {"sources": None}):
        assert not cl.ask("rules.save", {**new, "rev": out["rev"], **OK, **bad})["ok"], bad
    assert rulejob.rev() == out["rev"]


def test_broken_file_and_reset(order):
    _app, _c, cl, pc, _t = order
    good = cl.ask("rules.get")["result"]
    for text in ("sources: [\n", "rules:\n  - name: a\n    ext: pdf\n    move_to: 그냥\n"):
        with open(rules.rules_path(), "w", encoding="utf-8") as f:
            f.write(text)
        st = cl.ask("rules.get")["result"]
        assert st["error"] and st["rules"] == []
    with open(rules.rules_path(), "wb") as f:
        f.write("# 규칙\n".encode("cp949"))
    st = cl.ask("rules.get")["result"]
    assert "UTF-8" in st["error"] and st["rev"]
    e = cl.ask("rules.save", {"rev": st["rev"], "sources": good["sources"], "rules": good["rules"], **OK})["error"]
    assert e["reason"] == "broken"
    assert cl.ask("rules.plan")["error"]["reason"] == "broken"
    out = cl.ask("rules.reset", OK)["result"]
    assert not out["error"] and len(out["rules"]) == len(good["rules"])
    assert open(rules.rules_path() + ".bak", "rb").read() == "# 규칙\n".encode("cp949")


def test_check_one_rule(order):
    _app, _c, cl, pc, _t = order

    def ask(**r):
        return cl.ask("rules.check", {"rule": {"name": "시험", "action": "move", "move_to": str(pc / "받은 것"), **r}})["result"]

    r = ask(ext=["pdf"], older_than_days=7)
    assert r["problem"] == "" and "pdf" in r["when"].lower() and r["does"] and r["all"] is False
    assert ask()["all"] is True
    assert "드라이브부터" in ask(ext=["pdf"], move_to="받은 것")["problem"]
    assert "(move_to)" not in ask(ext=["pdf"], move_to="")["problem"] and ask(ext=["pdf"], move_to="")["problem"]
    assert ask(ext=["pdf"], move_to=str(pc / "Windows" / "x"))["problem"]
    assert ask(ext=["pdf"], older_than_days="많이")["problem"]


def test_daily_run(order, monkeypatch):
    _app, c, cl, _pc, task = order
    assert cl.ask("rules.auto", {"on": True, "time": "07:30"})["error"]["code"] == "needs_confirm"
    for bad in ({"time": "25:00"}, {"max": -1}, {"max": True}, {"on": "네"}):
        assert not cl.ask("rules.auto", {**bad, **OK})["ok"], bad
    assert task["at"] is None
    r = cl.ask("rules.auto", {"on": True, "time": "07:30", "max": 40, **OK})["result"]
    assert r["registered"] and r["time"] == "07:30" and r["max"] == 40 and "T07:30:00" in task["at"]
    assert (Settings.load().rules_auto_time, Settings.load().rules_auto_max) == ("07:30", 40)
    r = cl.ask("rules.auto", {"max": 0, **OK})["result"]
    assert r["registered"] and r["max"] == 0, "개수만 바꾸면 켜고 끄기는 그대로"
    from bangju.core import autorun
    from bangju.paths import app_data_dir

    for rec, warn, word in (({"ok": 3, "failed": 0}, False, "3개 옮김"), ({"held": True, "error": "많아서"}, True, "멈춤"),
                            ({"error": "이상"}, True, "오류")):
        (app_data_dir() / autorun.LAST_FILE).write_text(json.dumps({"time": time.time(), **rec}), encoding="utf-8")
        last = cl.ask("rules.get")["result"]["auto"]["last"]
        assert last["warn"] is warn and word in last["text"]
    r = cl.ask("rules.auto", {"on": False, **OK})["result"]
    assert not r["registered"] and task["at"] is None
    assert cl.ask("rules.auto", {"on": False, **OK})["ok"], "이미 꺼져 있어도 괜찮다"


def test_auto_run_uses_the_same_plan(order, tmp_path, monkeypatch):
    from bangju.core import autorun

    _app, _c, _cl, pc, _t = order
    _w(str(pc / "Downloads" / "그림판" / "견본.png"), age_days=40)
    rs = _rules(pc, True)
    rs.rules.insert(0, rules.Rule("윈도우로", ext=["pdf"], move_to=str(pc / "Windows")))
    rules.save(rs)
    monkeypatch.setattr(autorun, "Journal", lambda *_a: journal.Journal(str(tmp_path / "a.db"), "_정리대기", root_override=str(tmp_path / "drive")))
    rec = autorun.run_rules_once()
    assert rec["ok"] == 3 and "윈도우로" in rec["skipped_rules"][0], rec
    assert (pc / "Downloads/그림판/견본.png").exists() and (pc / "Downloads/보고서.pdf").exists()


# ------------------------------------------------------------ 방주 창
def test_window_tab(order, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QMessageBox

    from bangju.ui import rules_tab, workers

    app, c, cl, pc, task = order
    monkeypatch.setattr(rules_tab, "default_rules", lambda: _rules(pc))
    monkeypatch.setattr(workers, "open_journal",
                        lambda s: journal.Journal(str(tmp_path / "j.db"), "_정리대기", root_override=str(tmp_path / "drive")))
    said = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: (said.append(a[2]), QMessageBox.StandardButton.Yes)[1])
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: said.append(a[2]))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: said.append(a[2]))
    tab = rules_tab.RulesTab(Settings.load())
    try:
        tab.preview()
        assert tab.is_busy() and not tab.btn_preview.isEnabled()
        assert _wait(app, lambda: not tab.is_busy() and tab.btn_preview.isEnabled(), 20)
        assert len(tab.planned) == 4 and "파일 5개 중 4개" in tab.status.text()
        # 미리 본 뒤에 바뀐 파일은 그대로 두고 알려 준다
        _w(str(pc / "Downloads" / "보고서.pdf"), b"new" * 90)
        tab._confirm_and_run()
        assert _wait(app, lambda: len(said) >= 2 and not tab.is_busy() and tab.btn_preview.isEnabled(), 20)
        assert "3개" in said[1] and "바뀌어서" in said[1]
        assert (pc / "Downloads" / "보고서.pdf").exists() and not (pc / "Downloads" / "영상.mp4").exists()
        # 모아에서 저장하면 따라온다
        assert _wait(app, lambda: not tab._saving, 5)
        st = cl.ask("rules.get")["result"]
        assert cl.ask("rules.save", {"rev": st["rev"], "sources": st["sources"], "rules": st["rules"][:2], **OK})["ok"]
        assert _wait(app, lambda: len(tab.rs.rules) == 2, 10)
        # 매일 자동 분류를 켤 때도 화면이 멈추지 않게 따로 살펴본 뒤에 묻는다
        said.clear()
        tab._register()
        assert _wait(app, lambda: len(said) >= 1 and not tab.is_busy(), 20)
        assert "등록할까요" in said[0]
        assert task["at"]
        # 닫는 중에는 더 하지 않는다
        tab.stop()
        tab.preview()
        assert not tab.is_busy()
    finally:
        tab.stop()
        tab.deleteLater()
