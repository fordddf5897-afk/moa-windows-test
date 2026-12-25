"""1.1.6: 암호가 걸린 압축 — 암호 창, 목록·꺼내기·썸네일, 암호는 메모리에만."""

import os
import shutil
import subprocess
import time
import zipfile

import pytest

from bangju.core import archive_view

SEVEN = shutil.which("7z") or shutil.which("7zz") or shutil.which("7za")
needs_7z = pytest.mark.skipif(not SEVEN, reason="7-Zip 없음")
PW = "비번 1"  # 한글과 빈칸이 든 암호


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _wait(app, cond, secs=20):
    t = time.time()
    while time.time() - t < secs and not cond():
        app.processEvents()
        time.sleep(0.02)
    return cond()


@pytest.fixture(autouse=True)
def _forget():
    archive_view.forget_passwords()
    yield
    archive_view.forget_passwords()


@pytest.fixture()
def arcs(tmp_path):
    """암호 걸린 압축 4가지: 7z(이름은 보임), 7z(이름까지 감춤), zip 옛 암호, zip AES."""
    if not SEVEN:
        pytest.skip("7-Zip 없음")
    _app()
    from PySide6.QtGui import QColor, QImage

    src = tmp_path / "src"
    (src / "사진").mkdir(parents=True)
    img = QImage(320, 200, QImage.Format.Format_RGB32)
    img.fill(QColor("#3a7"))
    assert img.save(str(src / "사진" / "고양이.png"))
    (src / "글 하나.txt").write_bytes(b"hello secret")
    out = {}
    for name, extra, pw in (("enc.7z", [], PW), ("hdr.7z", ["-mhe=on"], PW),
                            ("zc.zip", ["-tzip", "-mem=ZipCrypto"], "pw1"), ("aes.zip", ["-tzip", "-mem=AES256"], "pw1")):
        p = tmp_path / name
        subprocess.run([SEVEN, "a", *extra, f"-p{pw}", str(p), str(src / "사진"), str(src / "글 하나.txt")],
                       check=True, capture_output=True)
        out[name] = (str(p), pw)
    return out


def test_arg_quoting_and_password_not_in_errors(monkeypatch):
    assert archive_view._arg7("a b") == '"a b"'
    assert archive_view._arg7(r"C:\x\y") == r"C:\x\y"  # 역슬래시는 그대로 (7-Zip은 풀지 않음)
    assert archive_view._arg7("") == '""'
    with pytest.raises(OSError, match="따옴표"):
        archive_view._run7("7z", "l", [], "a.7z", [], 'ab"c', 5)

    def boom(*a, **k):
        raise subprocess.TimeoutExpired(a[0], 5)

    monkeypatch.setattr(subprocess, "run", boom)
    with pytest.raises(OSError) as ei:
        archive_view._run7("7z", "l", [], "a.7z", [], "TopSecret", 5)
    assert "TopSecret" not in str(ei.value) and ei.value.__cause__ is None and ei.value.__suppress_context__


@needs_7z
def test_listing_marks_locked_files(arcs):
    for name in ("enc.7z", "zc.zip", "aes.zip"):
        lst = archive_view.read(arcs[name][0])
        assert not lst.need_password and lst.encrypted == 2, name
        assert all(e.encrypted for e in lst.files_under(""))
    # 이름까지 감춘 7z: 암호 없이는 목록도 못 봄 → 암호를 넣으면 보임
    p, pw = arcs["hdr.7z"]
    lst = archive_view.read(p)
    assert lst.need_password and not lst.wrong_password and "암호" in lst.note
    assert archive_view.read(p, password="틀림").wrong_password
    lst = archive_view.read(p, password=pw)
    assert not lst.need_password and lst.total_files == 2 and lst.encrypted == 2


@needs_7z
@pytest.mark.parametrize("name", ["enc.7z", "hdr.7z", "zc.zip", "aes.zip"])
def test_read_and_extract_with_password(arcs, tmp_path, name):
    p, pw = arcs[name]
    lst = archive_view.read(p, password=pw)
    e = next(e for e in lst.files_under("") if e.name == "글 하나.txt")
    with pytest.raises(archive_view.NeedPassword) as ei:
        archive_view.read_member(p, e.raw, lst.encoding)
    assert not ei.value.wrong
    with pytest.raises(archive_view.NeedPassword) as ei:
        archive_view.read_member(p, e.raw, lst.encoding, password="틀린암호")
    assert ei.value.wrong
    archive_view.set_password(p, pw)
    assert archive_view.read_member(p, e.raw, lst.encoding) == b"hello secret"
    out = archive_view.extract_member(p, e.raw, lst.encoding, str(tmp_path / f"x-{name}"))
    assert open(out, "rb").read() == b"hello secret"
    assert os.listdir(tmp_path / f"x-{name}") == ["글 하나.txt"]  # 임시 폴더는 남지 않음


@needs_7z
def test_zip_without_7zip_uses_python_for_old_password(arcs, monkeypatch, tmp_path):
    monkeypatch.setattr(archive_view, "seven_zip", lambda: None)
    p, pw = arcs["zc.zip"]
    lst = archive_view.read(p)
    e = next(e for e in lst.files_under("") if e.name == "글 하나.txt")
    with pytest.raises(archive_view.NeedPassword):
        archive_view.read_member(p, e.raw, lst.encoding, password="nope")
    assert archive_view.read_member(p, e.raw, lst.encoding, password=pw) == b"hello secret"
    out = archive_view.extract_member(p, e.raw, lst.encoding, str(tmp_path / "py"), password=pw)
    assert open(out, "rb").read() == b"hello secret"
    # AES zip은 7-Zip이 있어야 한다
    p2, pw2 = arcs["aes.zip"]
    lst2 = archive_view.read(p2)
    e2 = next(e for e in lst2.files_under("") if e.name == "글 하나.txt")
    with pytest.raises(OSError, match="7-Zip"):
        archive_view.read_member(p2, e2.raw, lst2.encoding, password=pw2)


def test_locked_previews_marked_and_cleaned(tmp_path, monkeypatch):
    import json
    import tempfile

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    z = tmp_path / "a.zip"
    with zipfile.ZipFile(z, "w") as zz:
        zz.writestr("x.txt", b"1")
        zz.writestr("y.txt", b"2")
    lst = archive_view.read(str(z))
    a = archive_view.extract_for_preview(str(z), "x.txt", lst.encoding, locked=True)
    b = archive_view.extract_for_preview(str(z), "y.txt", lst.encoding)
    marks = [os.path.join(os.path.dirname(p), archive_view.MARK) for p in (a, b)]
    assert json.load(open(marks[0], encoding="utf-8"))["locked"] is True
    os.utime(marks[0], (time.time() - 2 * 3600,) * 2)  # 2시간 전에 꺼낸 것 / 방금 꺼낸 것
    assert archive_view.clean_previews() == 1  # 1.1.7: 30분 지난 것만 (암호 걸렸든 아니든)
    assert not os.path.exists(a) and os.path.exists(b)


@needs_7z
def test_locked_thumbnail_stays_in_memory(arcs, tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    app = _app()
    from bangju.ui import thumbs

    p, pw = arcs["aes.zip"]
    lst = archive_view.read(p)
    e = next(e for e in lst.files_under("") if e.name == "고양이.png")
    path = thumbs.archive_member_path(p, lst.encoding, e.raw, locked=True)
    assert thumbs.is_locked_member(path) and not thumbs.is_locked_member(path[:-7])
    svc = thumbs.ThumbnailService()
    svc.request("k1", path, "image")  # 암호를 모름 → 실패
    assert _wait(app, lambda: svc.failed("k1"))
    archive_view.set_password(p, pw)
    svc.forget_failures()
    svc.request("k1", path, "image")
    assert _wait(app, lambda: svc.icon("k1") is not None)
    assert svc.memory_image("k1") is not None and svc.memory_image("k1").width() == 320
    thumb_dir = tmp_path / "appdata" / "thumbs"
    assert not thumb_dir.exists() or not any(thumb_dir.iterdir())  # 디스크에는 안 남김
    svc.wait()


@needs_7z
def test_password_dialog_flow(arcs, tmp_path, monkeypatch):
    """이름까지 감춘 7z로 들어가면 암호를 묻고, 틀리면 다시 묻고, 맞으면 안이 보이고 열린다."""
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    import tempfile

    (tmp_path / "tmp").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "tmp"))
    app = _app()
    from bangju.ui import search_archive, util
    from bangju.ui.main_window import MainWindow

    p, pw = arcs["hdr.7z"]
    answers = [None, "틀린 암호", pw]
    asked = []

    def fake_ask(parent, arc, wrong=False):
        asked.append(wrong)
        return answers.pop(0)

    monkeypatch.setattr(search_archive.PasswordDialog, "ask", staticmethod(fake_ask))
    opened = []
    monkeypatch.setattr(util, "open_path", lambda x: opened.append(x))
    win = MainWindow()
    win.resize(1100, 750)
    win.show()
    try:
        st = win.search
        win.show_page(st)
        st.scope_deep.setChecked(False)
        st.browse_archive(p)
        # 처음엔 취소 → '암호 넣기' 줄만
        assert _wait(app, lambda: asked == [False])
        rows = [st.tree.topLevelItem(i) for i in range(st.tree.topLevelItemCount())]
        assert len(rows) == 1 and rows[0].data(0, search_archive.PW_ROLE) == p
        assert "🔒" in rows[0].text(0)
        # 그 줄을 두 번 누르기 → 틀린 암호 → 다시 물음(틀렸다고) → 맞는 암호
        st._on_double(rows[0], 0)
        assert _wait(app, lambda: asked == [False, False, True])
        assert _wait(app, lambda: st.tree.topLevelItemCount() == 2)
        names = sorted(st.tree.topLevelItem(i).text(0) for i in range(2))
        assert names == ["글 하나.txt  🔒", "사진"]
        assert archive_view.password_for(p) == pw
        f = next(st.tree.topLevelItem(i) for i in range(2) if st.tree.topLevelItem(i).data(0, search_archive.MEMBER_ROLE))
        st._on_double(f, 0)  # 꺼내서 열기 (이미 암호를 앎 → 묻지 않음)
        assert _wait(app, lambda: opened)
        assert open(opened[0], "rb").read() == b"hello secret" and len(asked) == 3
        # 암호는 어디에도 저장하지 않는다
        for root, _d, files in os.walk(tmp_path / "appdata"):
            for name in files:
                data = open(os.path.join(root, name), "rb").read()
                assert pw.encode("utf-8") not in data, name
    finally:
        win.close()


@needs_7z
def test_open_locked_file_asks_first(arcs, tmp_path, monkeypatch):
    """이름이 보이는 암호 압축: 들어갈 때 취소해도, 파일을 열 때 다시 묻는다."""
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    import tempfile

    (tmp_path / "tmp").mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "tmp"))
    app = _app()
    from bangju.ui import search_archive, util
    from bangju.ui.main_window import MainWindow

    p, pw = arcs["zc.zip"]
    answers = [None, pw]
    asked = []

    def fake_ask(parent, arc, wrong=False):
        asked.append(wrong)
        return answers.pop(0)

    monkeypatch.setattr(search_archive.PasswordDialog, "ask", staticmethod(fake_ask))
    opened = []
    monkeypatch.setattr(util, "open_path", lambda x: opened.append(x))
    win = MainWindow()
    win.resize(1100, 750)
    win.show()
    try:
        st = win.search
        win.show_page(st)
        st.scope_deep.setChecked(True)
        st.browse_archive(p)
        assert _wait(app, lambda: asked == [False])  # 들어갈 때 한 번 물음 → 취소
        assert _wait(app, lambda: st.tree.topLevelItemCount() == 2)
        assert "열 때 암호를 물어요" in st.status.text() or "암호를 넣지 않았어요" in st.status.text()
        st._search()  # 안에서 다시 그려도(다른 폴더로 갔다 와도) 다시 묻지 않음
        for _ in range(20):
            app.processEvents()
        assert asked == [False]
        txt = next(st.tree.topLevelItem(i) for i in range(2) if "글 하나" in st.tree.topLevelItem(i).text(0))
        st._on_double(txt, 0)
        assert _wait(app, lambda: opened)
        assert open(opened[0], "rb").read() == b"hello secret" and asked == [False, False]
    finally:
        win.close()
