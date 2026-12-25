"""1.1.4: 최대화하면 메뉴 열기, 파일 찾기에서 압축파일 안 보기, 뒤로·앞으로."""

import os
import time
import zipfile

from bangju.core import archive_view


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _wait(app, cond, secs=15):
    t = time.time()
    while time.time() - t < secs and not cond():
        app.processEvents()
        time.sleep(0.02)
    return cond()


def _window(w=1100, h=750):
    app = _app()
    from bangju.ui.main_window import MainWindow

    win = MainWindow()
    win.resize(w, h)
    win.show()
    for _ in range(5):
        app.processEvents()
    return app, win


def _cp949_zip(path, names):
    """이름을 CP949로 쓰고 UTF-8 표시를 뺀 zip (한국어 윈도우의 옛 압축 프로그램이 만든 것처럼)."""
    with zipfile.ZipFile(path, "w") as z:
        for n in names:
            z.writestr(n, b"a" * 5)
    data = bytearray(open(path, "rb").read())
    for n in names:
        u, k = n.encode("utf-8"), n.encode("cp949")
        data = bytearray(bytes(data).replace(u, k + b"_" * (len(u) - len(k))))
    for sig, off in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        i = 0
        while (i := data.find(sig, i)) >= 0:
            data[i + off:i + off + 2] = b"\0\0"
            i += 4
    open(path, "wb").write(bytes(data))


def test_archive_listing_tree_and_encoding(tmp_path):
    p = tmp_path / "a.zip"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("사진/여행/1.jpg", b"x" * 100)
        z.writestr("사진/2.jpg", b"y" * 10)
        z.writestr("맨위.txt", b"z")
    lst = archive_view.read(str(p))
    assert lst.total_files == 3 and lst.total_size == 111 and not lst.note
    top = {e.name: e for e in lst.children[""]}
    assert top["사진"].is_dir and top["사진"].files == 2 and top["사진"].size == 110
    assert [e.name for e in lst.children["사진"]] == ["여행", "2.jpg"]  # 폴더 먼저
    k = tmp_path / "k.zip"
    _cp949_zip(str(k), ["한글폴더/사진.jpg"])
    lk = archive_view.read(str(k))
    assert lk.encoding == "cp949" and [e.name for e in lk.children[""]] == ["한글폴더"]
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"not a zip")
    assert "열 수 없어요" in archive_view.read(str(bad)).note
    assert archive_view.is_archive("x.7Z") and archive_view.is_archive("a.tar.gz") and not archive_view.is_archive("a.txt")


def test_search_expands_zip_and_goes_back(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    root = tmp_path / "찾을곳"
    (root / "A" / "B").mkdir(parents=True)
    with zipfile.ZipFile(root / "A" / "묶음.zip", "w") as z:
        z.writestr("사진/1.jpg", b"x" * 1000)
        z.writestr("글.txt", b"z")
    app, win = _window()
    try:
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        from bangju.ui.search_tab import ARC_ROLE, INNER_ROLE

        st = win.search
        win.show_page(st)
        opened = []
        st._open = lambda ps: opened.append(ps)
        st.browse(str(root / "A"))
        assert _wait(app, lambda: st.tree.topLevelItemCount() == 2)
        z = next(st.tree.topLevelItem(i) for i in range(2) if st.tree.topLevelItem(i).data(0, ARC_ROLE))
        st._on_double(z, 0)
        assert opened == []  # 압축파일은 두 번 눌러도 열지 않고 펼친다
        z.setExpanded(True)
        assert _wait(app, lambda: z.childCount() == 2 and "읽는 중" not in z.child(0).text(0))
        folder = z.child(0)
        assert folder.text(0) == "사진" and folder.data(0, INNER_ROLE) == "사진"
        folder.setExpanded(True)
        app.processEvents()
        assert folder.childCount() == 1 and folder.child(0).text(0) == "1.jpg"
        monkeypatch.setattr(st, "_extract", lambda items, open_after=False, dest="": opened.append(("x", len(items))))
        st._on_double(folder.child(0), 0)
        assert opened == [("x", 1)]  # 1.1.5: 압축 안의 파일은 꺼내서 연다
        # 뒤로·앞으로: 위 폴더 → 다른 폴더 → 마우스 뒤로 버튼 → Alt+→
        st._scope_up()
        st.browse(str(root / "A" / "B"))
        app.processEvents()
        QTest.mouseClick(st.tree.viewport(), Qt.MouseButton.BackButton, pos=QPoint(5, 5))
        assert os.path.normcase(st.scope) == os.path.normcase(str(root))
        st.go_back()
        assert os.path.normcase(st.scope) == os.path.normcase(str(root / "A"))
        QTest.keyClick(st.tree, Qt.Key.Key_Right, Qt.KeyboardModifier.AltModifier)
        assert os.path.normcase(st.scope) == os.path.normcase(str(root))
        assert st.btn_back.isEnabled() and st.btn_fwd.isEnabled()
    finally:
        win.close()


def test_maximize_opens_menu(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    app, win = _window(600, 700)
    try:
        assert win.tabs.compact and not win.tabs.isVisible()
        win.resize(1100, 700)
        app.processEvents()
        assert not win.tabs.isVisible()  # 끌어서 늘리면 그대로 닫힘
        win.showMaximized()
        assert _wait(app, lambda: win.tabs.isVisible(), 5)  # 최대화하면 열림
    finally:
        win.close()
