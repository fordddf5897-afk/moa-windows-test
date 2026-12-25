"""1.1.3: 큰 결과 목록이 멈추지 않기, 메뉴 열고 닫기·하는 중 표시, 경계선 기억, 파일 찾기 폴더 안 보기, 멈춤 기록."""

import os
import time


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _window(w=1300, h=800):
    app = _app()
    from bangju.ui.main_window import MainWindow

    win = MainWindow()
    win.resize(w, h)
    win.show()
    for _ in range(5):
        app.processEvents()
    return app, win


def _wait(app, cond, secs=60):
    t = time.time()
    while time.time() - t < secs and not cond():
        app.processEvents()
        time.sleep(0.02)
    return cond()


def test_big_duplicate_list_fills_fast_on_visible_page(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    data = tmp_path / "data"
    for i in range(500):
        d = data / f"폴더{i % 10}"
        d.mkdir(parents=True, exist_ok=True)
        b = os.urandom(32) + str(i).encode()
        for k in range(2):
            (d / f"f{i}_{k}.bin").write_bytes(b * 10)
    app, win = _window(680, 900)
    try:
        dup = win.dup
        win.show_page(dup)
        dup.folders.clear()
        dup._add_folder_item(str(data))
        dup.min_size.setValue(0)
        dup.kind.setCurrentIndex(dup.kind.findData("all"))
        dup.compare.setCurrentIndex(dup.compare.findData("exact"))
        took = {}
        orig = dup._populate

        def timed():
            t = time.perf_counter()
            orig()
            took["s"] = time.perf_counter() - t

        dup._populate = timed
        dup.start_scan()
        assert _wait(app, lambda: "s" in took)
        assert len(dup.groups) == 500
        # 1.1.2까지는 보이는 목록에 한 줄씩 넣어 그룹 600개에 50초 가까이 걸렸다
        assert took["s"] < 5, took
        assert dup.tree.topLevelItemCount() == 500 and dup.tree.topLevelItem(0).isExpanded()
        assert dup.tree.isVisible()
    finally:
        win.close()


def test_busy_badges_and_menu_mark(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    app, win = _window()
    try:
        i = win.pages.index(win.dup)
        busy = {"on": True}
        win.dup.is_busy = lambda: busy["on"]
        win.show_page(win.usage)
        win._update_busy_badges()
        item = win.tabs.list.item(win.tabs._rows[i])
        assert item.text().endswith("⏳")
        busy["on"] = False
        win._update_busy_badges()
        assert item.text().endswith("✓")
        win.tabs.set_open(False)
        win._update_busy_badges()
        assert win.tabs.menu_btn.text() == "☰ ✓"  # 메뉴를 닫아 두면 ☰ 옆에 표시
        win.show_page(win.dup)
        win._update_busy_badges()
        assert item.text() == "중복 찾기" and win.tabs.menu_btn.text() == "☰"
    finally:
        win.close()


def test_vsplit_remembers_sizes(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    app = _app()
    from PySide6.QtWidgets import QLabel

    from bangju.settings import Settings
    from bangju.ui import util

    s = Settings.load()
    sp = util.vsplit(s, "t", QLabel("a"), QLabel("b"))
    sp.resize(200, 400)
    sp.show()
    app.processEvents()
    sp.setSizes([100, 293])
    sp.splitterMoved.emit(100, 1)
    assert _wait(app, lambda: (Settings.load().splits or {}).get("t") == [100, 293], 5)
    sp2 = util.vsplit(Settings.load(), "t", QLabel("a"), QLabel("b"))
    sp2.resize(200, 400)
    sp2.show()
    app.processEvents()
    assert sp2.sizes()[0] < sp2.sizes()[1]
    sp.close()
    sp2.close()


def test_search_browses_folders_in_place(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    root = tmp_path / "찾을곳"
    (root / "안쪽" / "더안쪽").mkdir(parents=True)
    (root / "안쪽" / "그림.jpg").write_bytes(b"x" * 10)
    (root / "글.txt").write_bytes(b"y")
    app, win = _window()
    try:
        from bangju.ui.search_tab import DIR_ROLE, PATH_ROLE

        st = win.search
        win.show_page(st)
        opened = []
        st._open = lambda ps: opened.append(ps)
        st.scope_deep.setChecked(False)  # 1.1.5: '하위 폴더까지'는 사용자가 정한 대로
        st.browse(str(root))
        assert _wait(app, lambda: st.tree.topLevelItemCount() == 2, 15)
        folder = next(st.tree.topLevelItem(i) for i in range(2) if st.tree.topLevelItem(i).data(0, DIR_ROLE))
        folder.setExpanded(True)
        app.processEvents()
        names = sorted(folder.child(j).text(0) for j in range(folder.childCount()))
        assert names == ["그림.jpg", "더안쪽"]
        inner = next(folder.child(j) for j in range(folder.childCount()) if folder.child(j).data(0, DIR_ROLE))
        inner.setExpanded(True)
        app.processEvents()
        assert inner.childCount() == 1 and "비어" in inner.child(0).text(0)
        st._on_double(folder, 0)  # 폴더는 열지 않고 목록 안에서 펼친다
        pic = next(folder.child(j) for j in range(folder.childCount()) if not folder.child(j).data(0, DIR_ROLE))
        st._on_double(pic, 0)
        assert opened == [[pic.data(0, PATH_ROLE)]]
        st._scope_up()
        assert os.path.normcase(st.scope) == os.path.normcase(str(tmp_path))
    finally:
        win.close()


def test_watchdog_writes_hang_log(tmp_path):
    app = _app()
    from PySide6.QtCore import QTimer

    from bangju.ui.watchdog import Watchdog

    log = tmp_path / "hang.log"
    w = Watchdog(str(log), "시험", stall=1.5)

    def stuck_here():
        time.sleep(3)

    QTimer.singleShot(100, stuck_here)
    _wait(app, lambda: log.exists() and "다시 움직임" in log.read_text(encoding="utf-8"), 10)
    w.stop()
    text = log.read_text(encoding="utf-8")
    assert "화면 스레드" in text and "stuck_here" in text and "다시 움직임" in text


def test_memory_names_match_task_manager():
    from bangju.core import health

    gb = 1024 ** 3
    m = health.Memory(total=32 * gb, used=11 * gb, cache=15 * gb, free=6 * gb, modified=1 * gb,
                      commit=14 * gb, commit_limit=34 * gb)
    assert m.available == 20 * gb  # 작업 관리자 '사용 가능' = 대기 중 + 비어 있음
