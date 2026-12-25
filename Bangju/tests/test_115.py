"""1.1.5: [파일 찾기] '하위 폴더까지'는 사용자가 정한 대로, 압축파일 안으로 들어가기·꺼내서 열기·썸네일."""

import os
import shutil
import subprocess
import time
import zipfile

import pytest

from bangju.core import archive_view

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg 없음")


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


def _window():
    app = _app()
    from bangju.ui.main_window import MainWindow

    win = MainWindow()
    win.resize(1100, 750)
    win.show()
    for _ in range(5):
        app.processEvents()
    return app, win


@pytest.fixture()
def tree(tmp_path):
    root = tmp_path / "찾을곳"
    (root / "A" / "B").mkdir(parents=True)
    (root / "A" / "B" / "깊은.txt").write_bytes(b"d")
    with zipfile.ZipFile(root / "A" / "묶음.zip", "w") as z:
        z.writestr("사진/1.jpg", b"x" * 1000)
        z.writestr("사진/안쪽/2.jpg", b"y" * 10)
        z.writestr("글.txt", b"hello")
    return root


def test_subfolder_choice_stays_when_going_back(tree, tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    app, win = _window()
    try:
        st = win.search
        win.show_page(st)
        st.set_scope(str(tree))
        st.scope_deep.setChecked(False)  # 사용자가 끔
        st.browse(str(tree / "A"))
        st.go_back()
        assert os.path.normcase(st.scope) == os.path.normcase(str(tree))
        assert not st.scope_deep.isChecked()  # 뒤로 가도 꺼진 채 (1.1.4에서는 처음 값인 켜짐으로 돌아갔다)
        assert _wait(app, lambda: st.tree.topLevelItemCount() == 1)  # 바로 안의 A만
        st.scope_deep.setChecked(True)  # 이번엔 켬
        st.browse(str(tree / "A"))
        assert st.scope_deep.isChecked()  # 들어가도 켜진 채
        st.go_back()
        assert st.scope_deep.isChecked()
        from bangju.settings import Settings

        assert Settings.load().search_deep is True
    finally:
        win.close()


def test_archive_as_folder_extract_and_up(tree, tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    monkeypatch.setenv("TMPDIR", str(tmp_path / "tmp"))
    (tmp_path / "tmp").mkdir()
    import tempfile

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "tmp"))
    app, win = _window()
    try:
        from bangju.ui import util
        from bangju.ui.search_tab import MEMBER_ROLE

        opened = []
        monkeypatch.setattr(util, "open_path", lambda p: opened.append(p))
        st = win.search
        win.show_page(st)
        st.scope_deep.setChecked(False)
        st.browse_archive(str(tree / "A" / "묶음.zip"))
        assert _wait(app, lambda: st.tree.topLevelItemCount() == 2)
        names = sorted(st.tree.topLevelItem(i).text(0) for i in range(2))
        assert names == ["글.txt", "사진"] and "압축파일 안" in st.scope_label.text()
        pic = next(st.tree.topLevelItem(i) for i in range(2) if st.tree.topLevelItem(i).text(0) == "사진")
        st._on_gallery_open(pic)  # 큰 아이콘에서 두 번 누르기 = 들어가기
        assert _wait(app, lambda: st.scope_inner == "사진" and st.tree.topLevelItemCount() == 2)
        f = next(st.tree.topLevelItem(i) for i in range(2) if st.tree.topLevelItem(i).data(0, MEMBER_ROLE))
        st._on_double(f, 0)  # 꺼내서 열기
        assert _wait(app, lambda: opened)
        assert open(opened[0], "rb").read() == b"x" * 1000
        assert archive_view.PREVIEW_DIR in opened[0]
        # 하위 폴더까지 켜면 압축 안 깊은 파일까지
        st.scope_deep.setChecked(True)
        assert _wait(app, lambda: sorted(st.tree.topLevelItem(i).text(0)
                                         for i in range(st.tree.topLevelItemCount())) == ["1.jpg", "2.jpg"])
        # 꺼내기… (폴더 고르기)
        dest = tmp_path / "꺼낸곳"
        dest.mkdir()
        st._extract([st.tree.topLevelItem(0), st.tree.topLevelItem(1)], dest=str(dest))
        assert _wait(app, lambda: len(os.listdir(dest)) == 2)
        # 위 폴더: 압축 안 → 압축 맨 위 → 압축파일이 있는 폴더
        st._scope_up()
        assert st.scope_inner == ""
        st._scope_up()
        assert st.scope_inner is None and os.path.normcase(st.scope) == os.path.normcase(str(tree / "A"))
        st.go_back()
        assert st.scope_inner == ""
    finally:
        win.close()


def test_preview_cleanup_keeps_edited_copies(tmp_path, monkeypatch):
    import tempfile

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    z = tmp_path / "a.zip"
    with zipfile.ZipFile(z, "w") as zz:
        zz.writestr("x.txt", b"1")
        zz.writestr("y.txt", b"2")
    lst = archive_view.read(str(z))
    a = archive_view.extract_for_preview(str(z), "x.txt", lst.encoding)
    b = archive_view.extract_for_preview(str(z), "y.txt", lst.encoding)
    with open(b, "a") as f:  # 사용자가 고쳐 저장한 것처럼
        f.write("changed")
    old = time.time() - 5 * 86400
    for p in (a, b):
        os.utime(os.path.join(os.path.dirname(p), archive_view.MARK), (old, old))
    assert archive_view.clean_previews() == 1  # 1.1.7: 30분 지난 것 (고친 것은 남김)
    assert not os.path.exists(a) and os.path.exists(b)


@needs_ffmpeg
def test_thumbnails_from_inside_archive(tmp_path):
    _app()
    from bangju.ui import thumbs

    img = tmp_path / "p.png"
    vid = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240", "-frames:v", "1",
                    str(img)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=25", "-t", "2",
                    "-pix_fmt", "yuv420p", str(vid)], check=True)
    z = tmp_path / "m.zip"
    with zipfile.ZipFile(z, "w") as zz:
        zz.write(img, "a/p.png")
        zz.write(vid, "a/v.mp4")
    lst = archive_view.read(str(z))
    for e, kind in zip(sorted(lst.files_under(""), key=lambda e: e.name), ("image", "video")):
        out = tmp_path / f"{e.name}.jpg"
        assert thumbs._make_from_archive(thumbs.archive_member_path(str(z), lst.encoding, e.raw), kind, str(out))
        assert out.stat().st_size > 500
