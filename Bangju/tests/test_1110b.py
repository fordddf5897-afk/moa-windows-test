"""1.11.0: 켤 때 작은 창이 안 뜨는 것, Core Temp 읽기와 웹 서버 오류 줄이기, 모든 목록에서 끌어서 여러 줄 고르기,
[용량 보기]에서 보관함으로 옮기기(usage.hold)."""

import os
import re
import struct
import time

import pytest

from bangju.core import coretemp, health, journal, programs, usage, usagehold, winfs
from bangju.settings import Settings

from test_130 import Client, _app, _wait, counter  # noqa: F401 — counter 는 고정 장치
from test_160 import UI, _answers
from test_1100 import _scan, _w
from test_programs import build_world

WIN = os.name == "nt"


# ------------------------------------------------------------ 켤 때 작은 창
def test_no_other_window_flashes(tmp_path, monkeypatch):
    """창을 만드는 동안 버튼 같은 부품이 따로 창으로 뜨지 않는다 (1.10까지 [웹에서 찾기] 버튼 네 개가 잠깐 떴다)."""
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtWidgets import QWidget

    app = _app()
    seen = []

    class Watch(QObject):
        def eventFilter(self, o, e):
            if e.type() == QEvent.Type.Show and isinstance(o, QWidget) and o.isWindow():
                seen.append(type(o).__name__)
            return False

    w = Watch()
    app.installEventFilter(w)
    try:
        from bangju.ui.main_window import MainWindow

        win = MainWindow()
        assert seen == []
        win.show()
        for _ in range(10):
            app.processEvents()
        assert seen == ["MainWindow"]
        win.close()
    finally:
        app.removeEventFilter(w)


def test_nothing_is_shown_before_it_is_placed():
    """만드는 함수에서 레이아웃에 넣기 전에 setVisible(True일 수 있는 것)·show()를 부르지 않는다.
    윈도우에서만 보이는 버튼(ffmpeg 설치하기)도 이렇게 떴다 — 리눅스 시험에서는 안 보여서 글로도 본다."""
    import ast

    bad = []
    for p in sorted(UI.glob("*.py")):
        for fn in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            if not isinstance(fn, ast.FunctionDef) or not fn.name.startswith(("__init__", "_build", "_make", "_page")):
                continue
            made, placed, shown = {}, {}, {}
            for n in ast.walk(fn):
                if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call):
                    for a in n.targets:
                        made.setdefault(ast.unparse(a), (n.lineno, ast.unparse(n.value.func)))
                elif isinstance(n, ast.Call):
                    for a in n.args:
                        placed.setdefault(ast.unparse(a), n.lineno)
                    f = n.func
                    if isinstance(f, ast.Attribute) and (f.attr == "show" or f.attr == "setVisible" and not (
                            isinstance(n.args[0], ast.Constant) and n.args[0].value is False)):
                        shown.setdefault(ast.unparse(f.value), n.lineno)
            bad += [f"{p.name}:{line} {w}" for w, line in shown.items()
                    if w in made and made[w][0] < line < placed.get(w, 10 ** 9) and made[w][1].startswith("Q")
                    and made[w][1] != "QSystemTrayIcon"]
    assert not bad, bad


# ------------------------------------------------------------ CPU 온도
def _shared(temps, *, cores=None, cpus=1, tj=100, f=0, delta=0, name=b"Test CPU"):
    d = coretemp.Shared()
    d.cores, d.cpus = cores or len(temps) // cpus, cpus
    for i, t in enumerate(temps):
        d.temp[i] = t
    for i in range(cpus):
        d.tjmax[i] = tj
    d.name, d.fahrenheit, d.delta = name, f, delta
    return bytes(d)


def test_coretemp_layout_and_values():
    import ctypes

    assert ctypes.sizeof(coretemp.Shared) == 2688
    raw = _shared([51.0, 63.5, 40.0, 0.0])
    # 개발자 안내의 자리 순서: 부하 256 · 한계 온도 128 · 코어 수 · CPU 수 · 온도 256
    assert struct.unpack_from("<I", raw, 256 * 4 + 128 * 4)[0] == 4
    assert struct.unpack_from("<f", raw, 256 * 4 + 128 * 4 + 8 + 4)[0] == 63.5
    assert coretemp.parse(raw) == ("Test CPU", 63.5)
    assert coretemp.parse(_shared([40.0, 25.0], delta=1)) == ("Test CPU", 75.0), "한계까지 남은 도수로 적는 CPU"
    assert round(coretemp.parse(_shared([122.0, 140.0], f=1))[1], 1) == 60.0
    assert coretemp.parse(_shared([0.0, 0.0])) is None
    assert coretemp.parse(_shared([50.0], cores=9999)) is None and coretemp.parse(b"") is None


@pytest.mark.skipif(not WIN, reason="윈도우 공유 메모리")
def test_coretemp_read_on_windows():
    """Core Temp가 하듯 같은 이름의 자리에 적어 두고 진짜로 읽어 본다."""
    import mmap

    if coretemp.read()[1] != "none":
        pytest.skip("이 PC에 Core Temp가 켜져 있음")
    raw = _shared([48.0, 57.0])
    m = mmap.mmap(-1, len(raw), tagname="CoreTempMappingObjectEx")
    try:
        m.write(raw)
        assert coretemp.temperature() == (("Test CPU", 57.0), "ok")
    finally:
        m.close()
    assert coretemp.temperature() == (None, "none")


@pytest.fixture
def temps(monkeypatch):
    for k, v in (("_lhm_retry", 0.0), ("_lhm_fails", 0), ("_last", None), ("lhm_state", "server_off"), ("ct_state", "none")):
        monkeypatch.setattr(health, k, v)
    box = {"ct": (None, "none"), "lhm": None, "asked": 0, "now": 1000.0}
    monkeypatch.setattr(coretemp, "temperature", lambda: box["ct"])

    def ask():
        box["asked"] += 1
        return box["lhm"]

    monkeypatch.setattr(health, "_ask_lhm", ask)
    monkeypatch.setattr(health.time, "time", lambda: box["now"])
    return box


LHM = {"Text": "S", "Children": [{"Text": "CPU X", "ImageURL": "cpu.png", "Children": [
    {"Text": "CPU Package", "Value": "55.0 °C", "SensorId": "/intelcpu/0/temperature/0"}]}]}


def test_coretemp_first(temps):
    temps["ct"] = (("CPU A", 61.0), "ok")
    t = health.cpu_temp(True)
    assert (t.name, t.temp, t.source) == ("CPU A", 61.0, "Core Temp") and temps["asked"] == 0
    assert health.lhm_hint(True, True) == ""
    # Core Temp를 끄면 LibreHardwareMonitor로
    temps["ct"], temps["lhm"] = (None, "none"), LHM
    assert health.cpu_temp(True).source == "LibreHardwareMonitor"


def test_short_lhm_errors_are_hidden(temps):
    """한두 번 늦게 답하는 것은 마지막 값으로 넘기고, 세 번 이어서 안 될 때만 '안 닿아요'."""
    temps["lhm"] = LHM
    assert health.cpu_temp(True).temp == 55.0
    temps["lhm"] = None
    for i in (1, 2):
        temps["now"] += 6
        assert health.cpu_temp(True).temp == 55.0 and health.lhm_state == "retry"
        assert health.cpu_temp(True).temp == 55.0 and temps["asked"] == 1 + i, "곧바로 다시 묻지는 않는다"
    temps["now"] += 6
    health.cpu_temp(True)
    assert health.lhm_state == "server_off" and "Core Temp" in health.lhm_hint(True)
    temps["now"] += 61
    assert health.cpu_temp(True) is None, "오래된 값은 보여 주지 않는다"
    temps["lhm"] = LHM
    temps["now"] += 31
    assert health.cpu_temp(True).temp == 55.0 and health.lhm_state == "ok"


def test_lhm_not_asked_when_off(temps):
    temps["lhm"] = LHM
    assert health.cpu_temp(False) is None and temps["asked"] == 0
    assert health.cpu_temp(None).temp == 55.0, "켜져 있는지 모르면(프로그램 목록을 안 읽었으면) 물어본다"


def test_temperature_hints(temps, monkeypatch):
    assert "Core Temp" in health.lhm_hint(False) and "Run On Windows Startup" in health.lhm_hint(False)
    monkeypatch.setattr(health, "ct_state", "denied")
    assert "global shared memory" in health.lhm_hint(False, True)
    monkeypatch.setattr(health, "ct_state", "no_cpu")
    assert "온도가 없어요" in health.lhm_hint(False, True)
    from types import SimpleNamespace as N

    snap = health.take(N(sample=lambda d: [N(exe_name="Core Temp.exe")]))
    assert snap.coretemp_running and not snap.lhm_running and temps["asked"] == 0


# ------------------------------------------------------------ 끌어서 고르기
def test_every_list_decides_drag_select():
    """목록을 새로 만들면 drag_select 나 no_drag_select 를 꼭 부른다 (빠뜨리면 여기서 걸린다)."""
    made = re.compile(r"^\s*((?:self\.)?\w+) = (?:QTreeWidget|QListWidget|QTableWidget|DropTree|FileDragTree)\(", re.M)
    missing = []
    for p in sorted(UI.glob("*.py")):
        text = p.read_text(encoding="utf-8")
        assert "SelectionMode.SingleSelection" not in text and (
            p.name == "pickrows.py" or "SelectionMode.ExtendedSelection" not in text), f"{p.name}: util.drag_select 로"
        for m in made.finditer(text):
            end = re.compile(r"^class ", re.M).search(text, m.end())
            part = text[m.end():end.start() if end else len(text)]
            if not re.search(rf"drag_select\({re.escape(m.group(1))}\b", part) and p.name != "nav.py":
                missing.append(f"{p.name}: {m.group(1)}")
    assert not missing, missing


def test_lists_in_window_allow_many(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    from PySide6.QtWidgets import QAbstractItemView

    from test_111 import _window

    app, win = _window()
    try:
        n = 0
        for page in [*win.pages, win.usage_panel, win.game_panel, win.program_panel, win.task_panel, win.panel]:
            for w in page.findChildren(QAbstractItemView):
                if type(w).__name__ not in ("QTreeWidget", "QListWidget", "DropTree", "FileDragTree", "GalleryView"):
                    continue
                k = w.property("dragSelect")
                assert k, (type(page).__name__, type(w).__name__)
                if k == "yes":
                    n += 1
                    assert w.selectionMode() == QAbstractItemView.SelectionMode.ExtendedSelection
        assert n >= 25
    finally:
        win.close()


def _tree(n=6, icon=False):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem

    app = _app()
    t = QTreeWidget()
    t.setColumnCount(2)
    t.setRootIsDecorated(False)
    for i in range(n):
        it = QTreeWidgetItem([f"줄 {i}", "x"])
        it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        it.setCheckState(0, Qt.CheckState.Unchecked)
        t.addTopLevelItem(it)
    t.resize(400, 300)
    t.show()
    app.processEvents()
    return app, t


def _drag(w, a, b):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    def send(kind, p, btn, btns):
        g = QPointF(w.mapToGlobal(p))
        QApplication.sendEvent(w, QMouseEvent(kind, QPointF(p), g, btn, btns, Qt.KeyboardModifier.NoModifier))

    left, no = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    send(QEvent.Type.MouseButtonPress, a, left, left)
    for i in range(1, 6):
        send(QEvent.Type.MouseMove, a + (b - a) * i / 5, no, left)
    send(QEvent.Type.MouseButtonRelease, b, left, no)


def test_drag_then_check_together():
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    from bangju.ui import util

    app, t = _tree()
    heard = []
    t.itemChanged.connect(lambda it, c: heard.append(it.text(0)))
    util.drag_select(t)
    mid = [t.visualItemRect(t.topLevelItem(i)).center() for i in range(6)]
    vp = t.viewport()
    _drag(vp, QPoint(200, mid[1].y()), QPoint(200, mid[4].y()))
    assert [it.text(0) for it in t.selectedItems()] == ["줄 1", "줄 2", "줄 3", "줄 4"], "끌면 지나간 줄이 모두 골라진다"
    checked = lambda: [i for i in range(6) if t.topLevelItem(i).checkState(0) == Qt.CheckState.Checked]  # noqa: E731
    # 체크 칸 자리: 줄 안에서 찾는다
    box = next(QPoint(x, mid[2].y()) for x in range(0, 40) if t._check_together._on_box(QPoint(x, mid[2].y())))
    box.setX(box.x() + 6)
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, box)
    assert checked() == [1, 2, 3, 4] and len(heard) == 1, "고른 줄 모두, 알림은 한 번만"
    assert len(t.selectedItems()) == 4, "고른 것은 그대로"
    QTest.keyClick(t, Qt.Key.Key_Space)
    assert checked() == []
    # 고르지 않은 줄의 체크 칸은 그 줄만
    QTest.mouseClick(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(box.x(), mid[5].y()))
    assert checked() == [5]
    t.close()


def test_file_list_drags_files_only_from_name(tmp_path):
    """파일 찾기: 이름을 끌면 파일 끌어내기(예전 그대로), 다른 칸을 끌면 여러 줄 고르기."""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtWidgets import QTreeWidgetItem

    from bangju.ui import util
    from bangju.ui.dnd import FileDragTree

    app = _app()
    t = FileDragTree(Qt.ItemDataRole.UserRole)
    util.drag_select(t)
    t.setColumnCount(2)
    t.setRootIsDecorated(False)
    for i in range(5):
        p = tmp_path / f"{i}.txt"
        p.write_text("x")
        it = QTreeWidgetItem([p.name, "폴더"])
        it.setData(0, Qt.ItemDataRole.UserRole, str(p))
        t.addTopLevelItem(it)
    t.setColumnWidth(0, 200)
    t.resize(400, 300)
    t.show()
    app.processEvents()
    out = []
    t.startDrag = lambda a: out.append([it.text(0) for it in t.selectedItems()])
    y = [t.visualItemRect(t.topLevelItem(i)).center().y() for i in range(5)]
    _drag(t.viewport(), QPoint(260, y[0]), QPoint(260, y[2]))
    assert [it.text(0) for it in t.selectedItems()] == ["0.txt", "1.txt", "2.txt"] and not out
    _drag(t.viewport(), QPoint(260, y[1]), QPoint(260, y[4]))
    assert t.dragEnabled(), "이미 고른 줄을 끌면 고른 파일 모두 끌어내기"
    t.clearSelection()
    _drag(t.viewport(), QPoint(8, y[3]), QPoint(8, y[4]))
    assert t.dragEnabled(), "이름을 끌면 파일 끌어내기"
    t.close()


def test_rules_delete_and_toggle_many(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    from test_111 import _window

    app, win = _window()
    try:
        r = win.rules
        n = len(r.rs.rules)
        assert n >= 3
        names = [x.name for x in r.rs.rules]
        for i in (0, 1):
            r.rule_list.topLevelItem(i).setSelected(True)
        r._rules_on(r.rule_list.selectedItems(), False)
        assert [x.enabled for x in r.rs.rules][:2] == [False, False]
        for i in (0, 2):
            r.rule_list.topLevelItem(i).setSelected(True)
        r.rule_list.topLevelItem(1).setSelected(False)
        asked = _answers(monkeypatch)
        r._delete_rule()
        assert [x.name for x in r.rs.rules] == [names[1], *names[3:]] and "2개" in asked[0][2]
    finally:
        win.close()


def test_delete_many_games(tmp_path, monkeypatch):
    """게임 여러 개: 확인 한 번으로 차례대로, Steam 게임은 빼고. 한 묶음의 두 쪽을 다 고르면 막는다."""
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    from PySide6.QtWidgets import QDialog

    from bangju.core import gamelib
    from bangju.ui import games_tab, workers
    from test_111 import _window

    db = str(tmp_path / "j.db")
    monkeypatch.setattr(workers, "open_journal", lambda s: journal.Journal(db, "_정리대기", root_override=str(tmp_path / "drive")))
    gs = []
    for n in ("가", "나", "다"):
        _w(str(tmp_path / "g" / n / "Game.exe"), 50)
        g = gamelib.game_at(str(tmp_path / "g" / n))
        assert g is not None
        gs.append(g)
    gs[2].steam_managed, gs[2].steam_appid = True, "1"
    app, win = _window()
    try:
        asked = _answers(monkeypatch)
        t = win.games
        seen = []

        def fake(self):
            seen.append([self.tree.topLevelItem(i).text(0) for i in range(self.tree.topLevelItemCount())])
            return QDialog.DialogCode.Accepted

        monkeypatch.setattr(games_tab.DeleteGamesDialog, "exec", fake)
        monkeypatch.setattr(games_tab, "shortcut_dirs", lambda: [])
        t.delete_games(gs)
        assert _wait(app, lambda: any("보관함으로 옮겼어요" in a[2] for a in asked), 20)
        assert sorted(seen[0]) == ["가", "나"]
        assert not os.path.exists(gs[0].path) and not os.path.exists(gs[1].path) and os.path.isdir(gs[2].path)
        j = journal.Journal(db, "_정리대기", root_override=str(tmp_path / "drive"))
        assert len(j.batches()) == 2 and all(not j.restore_moves(j.moves(b.id)).failed for b in j.batches())
        j.close()
        # 두 벌: 한 묶음에서 두 쪽을 다 고르면 지우지 않는다
        from PySide6.QtWidgets import QTreeWidgetItem

        top = QTreeWidgetItem(["묶음"])
        t.pair_list.addTopLevelItem(top)
        for g in gs[:2]:
            it = QTreeWidgetItem([g.name])
            it.setData(0, games_tab.ROLE, g)
            top.addChild(it)
            it.setSelected(True)
        del asked[:]
        t._delete_pair_side()
        assert len(seen) == 1 and "하나만" in asked[0][2] and os.path.isdir(gs[0].path)
    finally:
        win.close()


# ------------------------------------------------------------ 용량 보기 → 보관함
@pytest.fixture
def disk(counter, tmp_path, monkeypatch):
    """tmp/pc 가 드라이브인 척하는 작은 PC. home·Windows·Program Files 는 test_programs 의 것."""
    app, c = counter
    pc = tmp_path / "pc"
    env, reg, inst, upd = build_world(str(pc / "Users/me"))
    old = time.time() - 90 * 86400
    for p, n in (("자료/영상/a.mp4", 9000), ("자료/영상/b.mp4", 4000), ("자료/영상/더/c.mkv", 2000), ("자료/메모.txt", 10),
                 ("게임/RPG/Game.exe", 700), ("게임/RPG/www/data.bin", 300), ("새것/x.bin", 50), ("도구/my.exe", 60),
                 ("Users/me/Docs/문서.txt", 20), ("Users/me/Docs/세이브/My Games/s.dat", 5), ("Users/me/Windows/System32/a.dll", 800),
                 ("Users/me/PF/앱/app.exe", 90), ("Users/me/AD/Local/캐시/c.bin", 400), ("steam/steamapps/common/겜/g.exe", 80),
                 ("_정리대기/옛것/z.bin", 30), ("지킴/k.bin", 40)):
        f = str(pc / p)
        _w(f, n, old if "새것" not in p else 0)
    os.makedirs(pc / "게임/RPG/www", exist_ok=True)
    Settings.load()
    s = Settings.load()
    s.protected_folders = [str(pc / "지킴")]
    s.save()
    from bangju.engine.menu import programs as pmenu, usage as umenu

    drive = str(tmp_path / "drive")
    monkeypatch.setattr(umenu, "_journal", lambda s: journal.Journal(str(tmp_path / "j.db"), "_정리대기", root_override=drive))
    monkeypatch.setattr(pmenu, "_reader", lambda: reg)
    # 윈도우 시험기의 임시 폴더는 AppData 안이라, 그 줄 하나만 빼고 진짜 사전으로
    from bangju.core.explain import Knowledge

    monkeypatch.setattr(umenu, "_kb", Knowledge([e for e in Knowledge.load().entries if e.pattern != "*/appdata/*"]))
    monkeypatch.setattr(usagehold, "running_exes", lambda: [str(pc / "도구/my.exe")])
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    assert _scan(cl, str(pc))["event"] == "job.done"
    yield app, c, cl, pc, lambda: journal.Journal(str(tmp_path / "j.db"), "_정리대기", root_override=drive)
    cl.close()
    programs.set_env(None)


def _check(cl, pc, *names):
    r = cl.ask("usage.hold_check", {"path": str(pc), "items": [str(pc / n) for n in names]})
    assert r["ok"], r
    return {os.path.relpath(x["path"], pc).replace("\\", "/"): (x["level"], " ".join(x["reasons"])) for x in r["result"]["items"]}


def test_hold_check_levels(disk):
    app, c, cl, pc, jr = disk
    v = _check(cl, pc, "자료/영상", "게임/RPG", "게임", "게임/RPG/www", "새것", "Users/me/Docs/세이브/My Games", "Users/me/AD/Local/캐시")
    assert v["자료/영상"] == ("ok", "")
    assert v["게임"][0] == "caution" and "게임 폴더가 1개" in v["게임"][1], v
    assert "게임/RPG" not in v and "게임/RPG/www" not in v, "바깥 폴더를 골랐으면 그 하나로"
    assert v["새것"][0] == "caution" and "최근 7일" in v["새것"][1]
    assert v["Users/me/Docs/세이브/My Games"][0] == "danger"
    v = _check(cl, pc, "게임/RPG/www", "자료/메모.txt")
    assert v["게임/RPG/www"][0] == "danger" and v["자료/메모.txt"][0] == "ok"
    v = _check(cl, pc, "Users/me/Windows/System32", "Users/me/PF/앱", "Users/me/Docs", "Users", "도구", "steam/steamapps/common/겜", "steam",
               "_정리대기/옛것", "지킴")
    assert set(v) == {"Users", "도구", "steam", "_정리대기/옛것", "지킴"} and all(x[0] == "block" for x in v.values()), v
    v = _check(cl, pc, "Users/me/Windows/System32", "Users/me/PF/앱", "Users/me/Docs", "Users/me/AD/Local", "steam/steamapps/common/겜")
    assert len(v) == 5 and all(x[0] == "block" for x in v.values()), v
    assert "프로그램 지우기" in v["Users/me/PF/앱"][1] and "Steam" in v["steam/steamapps/common/겜"][1]
    assert _check(cl, pc, "도구")["도구"][1].count("my.exe") == 1
    r = cl.ask("usage.hold_check", {"path": str(pc), "items": [str(pc), str(pc / "없는것")]})["result"]
    assert r["items"][0]["level"] == "block" and r["missing"] == [], "맨 위를 고르면 그 하나로 모인다"
    assert cl.ask("usage.hold_check", {"path": str(pc), "items": []})["error"]["code"] == "bad_args"


def _hold(cl, pc, names, **kw):
    r = cl.ask("usage.hold", {"path": str(pc), "items": [str(pc / n) for n in names], "confirmed": True, **kw})
    assert r["ok"], r
    jid = r["result"]["job"]
    return cl.wait_for(lambda m: m.get("job") == jid and m.get("event") in ("job.done", "job.failed"), 20)


def test_hold_moves_updates_result_and_restores(disk):
    app, c, cl, pc, jr = disk
    assert cl.ask("usage.hold", {"path": str(pc), "items": [str(pc / "자료/영상")]})["error"]["code"] == "needs_confirm"
    before = cl.ask("usage.dir", {"path": str(pc)})["result"]
    ev = _hold(cl, pc, ["자료/영상/더", "자료/영상/a.mp4", "Users/me/Windows/System32", "게임/RPG/www"])
    r = ev["result"]
    assert ev["event"] == "job.done" and r["ok"] == 2 and r["bytes"] == 11000 and not r["failed"] and not r["stopped"]
    assert {os.path.basename(x["path"]) for x in r["skipped"]} == {"System32", "www"}, "못 옮기는 것·위험한 것은 건너뛴다"
    assert not (pc / "자료/영상/더").exists() and (pc / "자료/영상/b.mp4").exists() and (pc / "게임/RPG/www").exists()
    after = cl.ask("usage.dir", {"path": str(pc), "stamp": before["stamp"]})["result"]
    assert after["dir"]["size"] == before["dir"]["size"] - 11000 and after["dir"]["files"] == before["dir"]["files"] - 2
    assert after["dir"]["dirs"] == before["dir"]["dirs"] - 1 and after["held"] == {"count": 2, "size": 11000}
    d = cl.ask("usage.dir", {"path": str(pc), "at": str(pc / "자료/영상")})["result"]
    assert [x["name"] for x in d["rows"]] == ["b.mp4"] and d["dir"]["size"] == 4000 and d["dir"]["kinds"] == [["video", 4000, 1]]
    assert all(f["name"] not in ("a.mp4", "c.mkv") for f in cl.ask("usage.big", {"path": str(pc)})["result"]["files"])
    # 다시 센 것과 똑같아야 한다
    assert _scan(cl, str(pc))["event"] == "job.done"
    again = cl.ask("usage.dir", {"path": str(pc), "at": str(pc / "자료")})["result"]
    root = cl.ask("usage.dir", {"path": str(pc)})["result"]
    assert root["dir"]["size"] == after["dir"]["size"] and root["dir"]["dirs"] == after["dir"]["dirs"] and root["held"]["count"] == 0
    assert again["dir"]["size"] == 4010
    # 위험한 것은 따로 정해야만
    assert _hold(cl, pc, ["게임/RPG/www"])["error"]["reason"] == "blocked"
    assert _hold(cl, pc, ["게임/RPG/www"], danger=True)["result"]["ok"] == 1
    j = jr()
    b = j.batches()
    assert b[0].kind == "usage" and journal.screen_of("usage") == "용량 보기" and "외 1개" in b[1].title
    assert not j.restore_moves(j.moves(b[1].id)).failed
    j.close()
    assert (pc / "자료/영상/더/c.mkv").stat().st_size == 2000 and (pc / "자료/영상/a.mp4").exists()


def test_outermost_is_fast():
    base = os.path.join(os.path.abspath(os.sep), "자료")
    a = [os.path.join(base, "가"), os.path.join(base, "가", "나", "다.txt"), os.path.join(base, "가나"), os.path.join(base, "가")]
    assert usagehold.outermost(a) == [a[0], a[2]]
    assert usagehold.outermost([os.path.abspath(os.sep), base]) == [os.path.abspath(os.sep)]
    many = [os.path.join(base, f"{i % 50}", f"{i}.bin") for i in range(5000)]
    t = time.perf_counter()
    assert len(usagehold.outermost(many)) == 5000 and usagehold.outermost([base, *many]) == [base]
    assert time.perf_counter() - t < 1.5


def test_system_names_at_drive_top(tmp_path, monkeypatch):
    """드라이브 맨 위의 윈도우 것(페이지 파일·휴지통·Windows.old)은 이름으로도 막는다."""
    env, *_ = build_world(str(tmp_path / "Users/me"))
    try:
        for n in ("pagefile.sys", "$Recycle.Bin/a", "Windows.old/b", "자료/c"):
            _w(str(tmp_path / n) if "." in n and "/" not in n else str(tmp_path / n / "f"), 5)
        db_path = str(tmp_path / "u.db")
        usage.scan(str(tmp_path), db_path, use_everything=False)
        db = usage.UsageDB(db_path)
        try:
            j = usagehold.Judge(db, quarantine_name="_정리대기")
            real = usagehold.Judge._drive
            monkeypatch.setattr(usagehold.Judge, "_drive", staticmethod(lambda p: winfs.norm(p) == winfs.norm(str(tmp_path)) or real(p)))
            lv = {n: j.verdict(db.find(str(tmp_path / n))) for n in ("pagefile.sys", "$Recycle.Bin", "Windows.old", "자료")}
            assert [lv[n].level for n in ("pagefile.sys", "$Recycle.Bin", "Windows.old")] == ["block"] * 3
            assert "저장소" in lv["Windows.old"].reasons[0] and lv["자료"].level != "block"
        finally:
            db.close()
    finally:
        programs.set_env(None)


def test_window_hold(disk, monkeypatch):
    """방주 창: 여러 줄을 골라 Delete → 확인 창 → 옮기면 그 줄만 빠지고 펼친 모습은 그대로."""
    app, c, cl, pc, jr = disk
    from PySide6.QtWidgets import QDialog

    from bangju.ui import hold_dialog
    from bangju.ui.usage_tab import ROLE, UsageTab

    s = Settings.load()
    tab = UsageTab(s)
    try:
        asked = _answers(monkeypatch)
        tab.resize(900, 600)
        tab.show()
        assert tab.db is not None and tab.current_root() == str(pc)
        top = tab.tree.topLevelItem(0)

        def child(it, name):
            it.setExpanded(True)
            app.processEvents()
            return next(it.child(i) for i in range(it.childCount()) if it.child(i).data(0, ROLE)[1].name == name)

        data = child(top, "자료")
        vid = child(data, "영상")
        size0 = data.data(0, ROLE)[1].size
        a, more = child(vid, "a.mp4"), child(vid, "더")
        for it in (a, more):
            it.setSelected(True)
        top.setSelected(False)
        assert tab.btn_hold.isEnabled() and tab.picked.text().startswith("고른 것: 2개")
        shown = []

        def fake(self):
            shown.append((len(self.chosen()), self.ok.text()))
            return QDialog.DialogCode.Accepted

        monkeypatch.setattr(hold_dialog.HoldDialog, "exec", fake)
        tab.hold_selected()
        assert _wait(app, lambda: "보관함으로 옮겼어요" in tab.status.text(), 20), (tab.status.text(), asked)
        assert shown == [(2, "2개 보관함으로 옮기기")] and not asked
        assert vid.childCount() == 1 and vid.isExpanded() and vid.data(0, ROLE)[1].size == 4000
        assert data.data(0, ROLE)[1].size == size0 - 11000 and vid.child(0).data(0, ROLE)[1].name == "b.mp4"
        assert not tab.is_busy() and not tab.btn_hold.isEnabled()
        # 모아가 시킨 것도 이 창에서 줄이 빠진다
        assert _hold(cl, pc, ["자료/영상/b.mp4"])["result"]["ok"] == 1
        assert _wait(app, lambda: vid.childCount() == 0, 10)
    finally:
        tab.close()
        tab.shutdown()
        c.jobs.event.disconnect(tab._on_job_event)
        c.changed.disconnect(tab._on_counter_changed)
        tab.deleteLater()


def test_hold_dialog_defaults():
    from PySide6.QtCore import Qt

    from bangju.ui.hold_dialog import HoldDialog

    _app()
    base = {"type": "file", "size": 10, "files": 1, "reasons": ["이유"]}
    d = HoldDialog({"items": [{**base, "name": n, "path": "/" + n, "level": n} for n in ("ok", "caution", "danger", "block")],
                    "quarantine": ["D:\\_정리대기"]})
    assert [x["name"] for x in d.chosen()] == ["ok", "caution"], "위험한 것은 처음에 빼 둔다"
    it = next(d.tree.topLevelItem(i) for i in range(4) if d.tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole)["name"] == "danger")
    it.setCheckState(0, Qt.CheckState.Checked)
    assert len(d.chosen()) == 3 and "위험한 것 1개" in d.head.text()
    d.deleteLater()
