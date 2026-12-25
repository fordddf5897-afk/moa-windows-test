"""1.1.2: [기록] 영구 삭제(확인 창·기록 파일), 창 크기에 따라 바뀌는 배치."""

import os
import shutil

import pytest

from bangju.core import journal, recycle


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _info_bytes(orig: str, size: int) -> bytes:
    path = orig.encode("utf-16-le") + b"\x00\x00"
    return (2).to_bytes(8, "little") + size.to_bytes(8, "little") + (0).to_bytes(8, "little") \
        + (len(path) // 2).to_bytes(4, "little") + path


@pytest.fixture()
def hist(tmp_path, monkeypatch):
    """[기록] 탭 + 가짜 휴지통. 영구 삭제 확인 창은 answer에 따라 자동으로 누른다."""
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("BANGJU_DATA_DIR", str(data))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    counter = [0]

    def fake_send(paths, silent=False):
        for p in paths:
            counter[0] += 1
            name = f"QZ{counter[0]:03d}{os.path.splitext(p)[1]}"
            (bin_dir / f"$I{name}").write_bytes(_info_bytes(os.path.abspath(p), os.path.getsize(p)))
            shutil.move(p, bin_dir / f"$R{name}")

    monkeypatch.setattr(journal.recycle, "send_to_recycle_bin", fake_send)
    monkeypatch.setattr(recycle, "recycle_bin_index", lambda _root: recycle.read_bin_folder(str(bin_dir)))
    app = _app()
    from bangju.settings import Settings
    from bangju.ui import history_tab

    def make_journal(_s):
        return journal.Journal(str(data / "j.db"), root_override=str(tmp_path / "drive"))

    monkeypatch.setattr(history_tab, "open_journal", make_journal)
    j = make_journal(None)
    items = []
    for n in ("바탕화면 GIF 480px 6초_1.gif", "b.gif"):
        p = tmp_path / "src" / n
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x" * 100)
        items.append(journal.MoveItem(str(p), 100))
    bid, _r = j.move_files("watch", "다운로드 중복", items)
    rows = j.moves(bid)
    j.recycle_moves([rows[0]])
    rows = j.moves(bid)
    j.close()
    tab = history_tab.HistoryTab(Settings.load())
    tab.refresh()
    yield app, tab, rows, bin_dir, data, make_journal


def _auto_answer(app, answer: str, seen: list):
    """뜨는 메시지 창마다 글을 적어 두고, 확인 창이면 answer 버튼을, 결과 창이면 첫 버튼을 누른다."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QMessageBox

    t = QTimer()
    t.setInterval(20)

    def tick():
        box = app.activeModalWidget()
        if isinstance(box, QMessageBox) and box.isVisible():
            seen.append(box.text())
            want = [b for b in box.buttons() if b.text() == answer]
            (want[0] if want else box.buttons()[0]).click()

    t.timeout.connect(tick)
    t.start()
    return t


def test_purge_from_history_tab(hist):
    app, tab, rows, bin_dir, data, make_journal = hist
    in_bin = rows[0]
    assert in_bin.state == "emptied"
    tab._selected_moves = lambda: [in_bin]
    seen: list = []
    t = _auto_answer(app, "영구 삭제", seen)
    tab._purge_selected()
    t.stop()
    assert not list(bin_dir.iterdir())  # $R·$I 모두 지움
    j = make_journal(None)
    try:
        assert {m.id: m.state for m in j.moves(in_bin.batch_id)}[in_bin.id] == "purged"
    finally:
        j.close()
    # 확인 창 + 결과 창 (1.1.2: 잘 돼도 창으로 알려 준다)
    assert len(seen) == 2 and "영구 삭제할까요" in seen[0] and "1개" in seen[1]
    log = (data / "delete.log").read_text(encoding="utf-8")
    assert "영구 삭제 시작" in log and "확인 창: 영구 삭제" in log and "휴지통에서 영구 삭제함" in log


def test_purge_cancel_changes_nothing(hist):
    app, tab, rows, bin_dir, data, make_journal = hist
    tab._selected_moves = lambda: [rows[0]]
    seen: list = []
    t = _auto_answer(app, "취소", seen)
    tab._purge_selected()
    t.stop()
    assert len(list(bin_dir.iterdir())) == 2
    assert len(seen) == 1
    assert "확인 창: 취소" in (data / "delete.log").read_text(encoding="utf-8")


def test_purge_reports_failure(hist, monkeypatch):
    app, tab, rows, bin_dir, data, _mj = hist

    def deny(_path):
        raise PermissionError(13, "액세스가 거부되었습니다")

    monkeypatch.setattr(recycle, "delete_permanently", deny)
    tab._selected_moves = lambda: [rows[0]]
    seen: list = []
    t = _auto_answer(app, "영구 삭제", seen)
    tab._purge_selected()
    t.stop()
    assert len(seen) == 2 and "지우지 못한 파일 1개" in seen[1] and "delete.log" in seen[1]
    assert "휴지통에서 지우기 실패" in (data / "delete.log").read_text(encoding="utf-8")


def test_clicked_is_compares_real_buttons():
    app = _app()
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QMessageBox

    from bangju.ui import util

    box = QMessageBox(QMessageBox.Icon.Warning, "t", "x")
    yes = box.addButton("예", QMessageBox.ButtonRole.DestructiveRole)
    no = box.addButton("아니요", QMessageBox.ButtonRole.RejectRole)
    util.mark_clicks(yes, no)
    QTimer.singleShot(30, yes.click)
    box.exec()
    assert util.clicked_is(box, yes) and not util.clicked_is(box, no)
    assert app is not None


def test_responsive_switches_by_width():
    app = _app()
    from PySide6.QtWidgets import QPushButton, QVBoxLayout, QWidget

    from bangju.ui import util

    outer = QWidget()
    v = QVBoxLayout(outer)
    r = util.Responsive(spacing=6)
    r.add(QPushButton("가" * 20), 1)
    r.add(QPushButton("나" * 20))
    v.addWidget(r)
    min_w = r.minimumSizeHint().width()
    outer.resize(1200, 200)
    outer.show()
    app.processEvents()
    assert r.is_horizontal()
    outer.resize(min_w + 30, 300)
    app.processEvents()
    assert not r.is_horizontal()
    assert r.minimumSizeHint().width() == min_w  # 방향이 바뀌어도 최소 폭은 그대로 (왔다 갔다 하지 않게)
    outer.close()


def _widest(page, n=6):
    """윈도우 글꼴에서만 넓어지는 칸을 찾으려고: 최소 폭이 큰 것부터. 숨은 탭 안 것까지 보고,
    자세한 목록은 print로(자동 시험 실패 글의 'Captured stdout'에 나온다)."""
    from PySide6.QtWidgets import QWidget

    rows = []
    for c in page.findChildren(QWidget):
        if c.isHidden():
            continue
        text = c.text() if hasattr(c, "text") and callable(c.text) else ""
        chain, w = [], c
        while w is not None and w is not page and len(chain) < 4:
            chain.append(type(w).__name__)
            w = w.parentWidget()
        rows.append((c.minimumSizeHint().width(), c.sizeHint().width(), "<".join(chain), str(text)[:60]))
    rows.sort(reverse=True)
    print(f"--- {type(page).__name__} 넓은 칸 (최소 폭, 원래 폭, 종류<부모, 글) ---")
    for r in rows[:40]:
        print("  ", r)
    return [r[0] for r in rows[:n]]


def _window(w=1320, h=800):
    app = _app()
    from bangju.ui.main_window import MainWindow

    win = MainWindow()
    win.resize(w, h)
    win.show()
    for _ in range(5):
        app.processEvents()
    return app, win


def test_layout_never_overlaps_or_scrolls_sideways(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    from PySide6.QtWidgets import QScrollArea

    app, win = _window()
    try:
        for (w, h) in ((1320, 800), (1130, 669), (900, 669), (640, 669), (440, 600), (440, 360)):
            win.resize(w, h)
            for _ in range(4):
                app.processEvents()
            for i, page in enumerate(win.pages):
                win.tabs.setCurrentIndex(i)
                for _ in range(3):
                    app.processEvents()
                area = win.tabs.stack.currentWidget()
                assert isinstance(area, QScrollArea)
                assert area.horizontalScrollBar().maximum() == 0, (w, h, type(page).__name__, _widest(page))
                if win.side.isVisible():
                    assert not win.tabs.content.geometry().intersects(win.side.geometry()), (w, h, type(page).__name__)
            win.show_page(win.dup)
            for _ in range(3):
                app.processEvents()
            expect = {(1320, 800): "right", (1130, 669): "right", (640, 669): "bottom", (440, 360): "hidden"}
            if (w, h) in expect:
                assert win.split.mode == expect[(w, h)], (w, h)
            assert win.tabs.compact == (win.width() < 700)
        assert win.minimumWidth() >= 440
    finally:
        win.close()


def test_compact_menu_has_every_page(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    app, win = _window(600, 669)
    try:
        assert win.tabs.compact and win.tabs.menu_btn.isVisible() and not win.tabs.isVisible()
        m = win.tabs.build_menu()
        texts = [a.text().strip() for a in m.actions()]
        for i in range(win.tabs.count()):
            assert win.tabs.tabText(i) in texts
        assert "⚙  설정".strip() in texts and "설명 패널" in texts
        act = [a for a in m.actions() if a.text().strip() == "파일 변환"][0]
        act.trigger()
        app.processEvents()
        assert win.current_page() is win.convert
        win.resize(1200, 700)
        app.processEvents()
        # 1.1.3: 넓어져도 저절로 열지 않는다 (Claude 앱처럼 ☰로 연다)
        assert not win.tabs.compact and not win.tabs.isVisible()
        win.tabs.menu_btn.click()
        app.processEvents()
        assert win.tabs.isVisible() and win.settings.nav_open
        win.tabs.menu_btn.click()
        app.processEvents()
        assert not win.tabs.isVisible() and not win.settings.nav_open
    finally:
        win.close()


def test_pages_fit_narrow_window_with_long_texts(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    from PySide6.QtWidgets import QLabel

    app, win = _window()
    long_text = "가나다라마바사 아자차카타파하 " * 12 + r"C:\Users\user\Desktop\아주긴폴더\파일이름이아주긴영상_1080p.mp4"
    bounded = {"sel_label", "filter_info"}
    try:
        for page in win.pages:
            for name, obj in vars(page).items():
                if isinstance(obj, QLabel) and name not in bounded:
                    obj.setText(long_text)
            page.layout().invalidate()
            page.layout().activate()
            assert page.minimumSizeHint().width() <= 400, (type(page).__name__, _widest(page))
    finally:
        win.close()
