"""끌어다 놓기 도우미 (0.12)."""

import os

from bangju.ui import dnd


def test_short_names():
    assert dnd.short(os.path.join("D:", "사진", "제주")) == "제주"
    assert dnd.short("D:\\") == "D:"
    assert dnd.short("/") == "/" or dnd.short("/") == ""


def test_dirs_files(tmp_path):
    d = tmp_path / "폴더"
    d.mkdir()
    f = tmp_path / "a.txt"
    f.write_text("x")
    ps = [str(d), str(f), str(tmp_path / "없음")]
    assert dnd.dirs(ps) == [str(d)]
    assert dnd.files(ps) == [str(f)]


def test_local_paths_only_local(tmp_path):
    from PySide6.QtCore import QMimeData, QUrl

    f = tmp_path / "b.jpg"
    f.write_bytes(b"x")
    m = QMimeData()
    m.setUrls([QUrl.fromLocalFile(str(f)), QUrl("https://example.com/c.jpg")])
    assert dnd.local_paths(m) == [os.path.normpath(str(f))]
    m2 = QMimeData()
    m2.setText("그냥 글")
    assert dnd.local_paths(m2) == []
    assert dnd.local_paths(None) == []
