"""1.1.7: 큰 아이콘에서 지워진 줄을 가리켜 앱이 꺼지던 것, 압축에서 꺼낸 임시 사본 정리, 꺼질 때 기록."""

import os
import time
import zipfile

import pytest

from bangju.core import archive_view


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _pump(app, n=10):
    for _ in range(n):
        app.processEvents()
        time.sleep(0.01)


def test_gallery_forgets_rows_cleared_without_sync(tmp_path, monkeypatch):
    """화면이 sync를 안 불러도, tree 줄이 지워지기 전에 비춘 칸을 비운다 (예전: 다시 그릴 때 앱이 꺼짐)."""
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path))
    app = _app()
    from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItem

    from bangju.ui import thumbs
    from bangju.ui.gallery import GalleryView

    tree = QTreeWidget()
    svc = thumbs.ThumbnailService()
    gal = GalleryView(tree, svc, info=lambda t: (t.text(0), "other", None))
    gal.resize(600, 400)
    gal.show()

    def fill(n):
        tree.addTopLevelItems([QTreeWidgetItem([f"f{i}.txt"]) for i in range(n)])

    fill(30)
    gal.sync()
    assert gal.count() == 30
    tree.clear()  # sync 없이 지움
    assert gal.count() == 0
    gal.resize(500, 300)
    _pump(app)
    fill(5)
    tree.takeTopLevelItem(0)  # 줄 하나를 빼도 → 비우고 다음 차례에 스스로 다시 비춤
    assert gal.count() == 0
    _pump(app)
    assert gal.count() == 4 and gal.item(0).text().startswith("f1")
    gal.hide()
    tree.clear()  # 숨어 있을 때도 비움 (나중에 보일 때 그 화면이 sync)
    assert gal.count() == 0
    svc.wait()


def test_back_to_start_in_big_icons_does_not_crash(tmp_path, monkeypatch):
    """파일 찾기: 폴더를 넣고 큰 아이콘에서 맨 처음(드라이브 전체)으로 뒤로 → 앱이 꺼지지 않음."""
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    app = _app()
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    from bangju.ui.main_window import MainWindow

    root = tmp_path / "f"
    for i in range(20):
        (root / f"d{i}").mkdir(parents=True)
        (root / f"x{i}.txt").write_text("1")
    win = MainWindow()
    win.resize(1000, 700)
    win.show()
    try:
        st = win.search
        win.show_page(st)
        for mode in (1, 2):
            st.view_mode.setCurrentIndex(mode)
            st.set_scope(str(root))
            t = time.time()
            while time.time() - t < 10 and st.gallery.count() < 40:
                _pump(app, 1)
            assert st.gallery.count() == 40
            vp = st.gallery.viewport()
            for typ, held in ((QEvent.Type.MouseButtonPress, Qt.MouseButton.BackButton),
                              (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)):
                app.sendEvent(vp, QMouseEvent(typ, QPointF(40, 40), QPointF(40, 40), Qt.MouseButton.BackButton,
                                              held, Qt.KeyboardModifier.NoModifier))
            assert st.scope == "" and st.tree.topLevelItemCount() == 0 and st.gallery.count() == 0
            win.resize(900 + 50 * mode, 650)  # 예전에는 여기서(다시 그릴 때) 꺼짐
            _pump(app, 20)
            st.gallery._request_visible()
            st.go_forward()  # 앞으로 가면 다시 보임
            t = time.time()
            while time.time() - t < 10 and st.gallery.count() < 40:
                _pump(app, 1)
            assert st.gallery.count() == 40
            st.go_back()
    finally:
        win.close()


def _previews(tmp_path, monkeypatch, names):
    import tempfile

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    z = tmp_path / "a.zip"
    with zipfile.ZipFile(z, "w") as zz:
        for n in names:
            zz.writestr(n, b"x" * 1000)
    lst = archive_view.read(str(z))
    return [archive_view.extract_for_preview(str(z), n, lst.encoding) for n in names]


def _age(p, secs):
    m = os.path.join(os.path.dirname(p), archive_view.MARK)
    os.utime(m, (time.time() - secs,) * 2)


def test_clean_temp_rules(tmp_path, monkeypatch):
    old, young, edited, busy, saved = _previews(tmp_path, monkeypatch, ["a.mp4", "b.mp4", "c.ass", "d.mp4", "e.png"])
    for p in (old, edited, busy, saved):
        _age(p, 2 * 3600)
    _age(young, 60)
    with open(edited, "a") as f:  # 꺼낸 뒤 사용자가 고쳐 저장
        f.write("edit")
    open(os.path.join(os.path.dirname(saved), "내 메모.txt"), "w").write("mine")  # 그 폴더에 다른 것을 저장
    # 꺼내다 만 것(표시 파일 없음): 오래된 것 / 방금 것
    root = archive_view.preview_root()
    stale = os.path.join(root, "0000stale", ".x")
    fresh = os.path.join(root, "0000fresh")
    os.makedirs(stale)
    os.makedirs(fresh)
    open(os.path.join(stale, "eye.png"), "w").close()
    for p in (stale, os.path.dirname(stale), os.path.join(stale, "eye.png")):
        os.utime(p, (time.time() - 3 * 3600,) * 2)
    # 썸네일 작업 폴더 남은 것 (1.1.7 위치, 예전 위치)
    w_old = archive_view.make_work_dir("thumb")
    w_new = archive_view.make_work_dir("x")
    legacy = os.path.join(str(tmp_path), "bangju-thumb-abc")
    other = os.path.join(str(tmp_path), "someone-else")
    for d in (legacy, other):
        os.makedirs(d)
    for d in (w_old, legacy, other):
        os.utime(d, (time.time() - 2 * 3600,) * 2)

    real_remove = os.remove

    def remove(p, *a, **k):  # 다른 프로그램이 열고 있는 것처럼
        if os.path.basename(p) == "d.mp4":
            raise PermissionError(32, "used by another process")
        return real_remove(p, *a, **k)

    monkeypatch.setattr(os, "remove", remove)
    dry = archive_view.clean_temp(dry_run=True)
    assert os.path.exists(old) and dry.removed == 2  # 세기만
    st = archive_view.clean_temp()
    assert st.removed == 1 and st.busy == 1 and st.edited == 2 and st.young == 1 and st.leftovers == 3
    assert not os.path.exists(os.path.dirname(old))
    for p in (young, edited, busy, saved):
        assert os.path.exists(p)
    assert not os.path.exists(os.path.dirname(stale)) and os.path.exists(fresh)
    assert not os.path.exists(w_old) and os.path.exists(w_new) and not os.path.exists(legacy)
    assert os.path.exists(other)  # 방주 것이 아닌 것은 안 건드림
    # 닫을 때(min_age=0): 방금 꺼낸 것도 지움, 고친 것·열려 있는 것은 그대로
    st = archive_view.clean_temp(min_age=0)
    assert st.removed == 1 and not os.path.exists(young) and os.path.exists(edited) and os.path.exists(busy)
    copies, size, n_edited = archive_view.temp_usage()
    assert copies == 3 and n_edited == 2 and size > 0


def test_closing_cleans_extracted_copies(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    _app()
    p, q = _previews(tmp_path, monkeypatch, ["v.mp4", "s.ass"])
    with open(q, "a") as f:
        f.write("edit")
    from bangju.settings import Settings
    from bangju.ui.search_tab import SearchTab

    st = SearchTab(Settings.load())
    st.shutdown()
    assert not os.path.exists(p) and os.path.exists(q)


def test_video_thumbnail_work_folder_is_removed(tmp_path, monkeypatch):
    import shutil
    import subprocess
    import tempfile

    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg 없음")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "tmp"))
    (tmp_path / "tmp").mkdir()
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    _app()
    from bangju.ui import thumbs

    vid = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=25", "-t", "2",
                    "-pix_fmt", "yuv420p", str(vid)], check=True)
    z = tmp_path / "v.zip"
    with zipfile.ZipFile(z, "w") as zz:
        zz.write(vid, "폴더/v.mp4")
    lst = archive_view.read(str(z))
    out = tmp_path / "t.jpg"
    assert thumbs._make_from_archive(thumbs.archive_member_path(str(z), lst.encoding, "폴더/v.mp4"), "video", str(out))
    assert out.exists()
    assert os.listdir(archive_view.work_root()) == []  # 잠깐 꺼낸 영상은 바로 지움
    assert [n for n in os.listdir(tmp_path / "tmp") if n.startswith("bangju-")] == []


def test_crash_log_keeps_last_crash(tmp_path):
    import subprocess
    import sys

    code = (
        "import os, sys\n"
        f"sys.path.insert(0, {os.path.dirname(os.path.dirname(os.path.abspath(__file__)))!r})\n"
        "os.environ['BANGJU_DATA_DIR'] = sys.argv[1]\n"
        "from bangju import app\n"
        "app._install_crash_log()\n"
        "if sys.argv[2] == 'crash':\n"
        "    import faulthandler; faulthandler._sigsegv()\n"  # 윈도우에서는 ctypes 접근 위반이 파이썬 오류로 잡혀서
    )
    r = subprocess.run([sys.executable, "-c", code, str(tmp_path), "crash"], capture_output=True)
    assert r.returncode != 0
    text = (tmp_path / "crash.log").read_text(encoding="utf-8")
    assert ("Fatal Python error" in text or "fatal exception" in text) and "정상 종료" not in text
    subprocess.run([sys.executable, "-c", code, str(tmp_path), "ok"], check=True, capture_output=True)
    assert "정상 종료" in (tmp_path / "crash.log").read_text(encoding="utf-8")
    old = (tmp_path / "crash.old.log").read_text(encoding="utf-8")
    assert "Fatal Python error" in old or "fatal exception" in old


def test_edit_with_same_timestamp_is_still_kept(tmp_path, monkeypatch):
    """윈도우는 꺼내자마자 고치면 수정 시각이 같을 수 있다 → 크기로도 '고친 것'을 알아본다."""
    (p,) = _previews(tmp_path, monkeypatch, ["s.ass"])
    before = os.stat(p).st_mtime_ns
    with open(p, "a") as f:
        f.write("edit")
    os.utime(p, ns=(before, before))  # 시각은 꺼낼 때와 같게
    _age(p, 2 * 3600)
    st = archive_view.clean_temp(min_age=0)
    assert st.edited == 1 and st.removed == 0 and os.path.exists(p)
