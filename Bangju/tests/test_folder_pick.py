"""폴더 열기 (0.12.1): 순서·건너뛰는 폴더."""

import os

from bangju.ui.folder_pick import list_dir, walk_order


def test_list_dir_and_order(tmp_path):
    (tmp_path / "b").mkdir()
    (tmp_path / "A").mkdir()
    (tmp_path / "_정리대기").mkdir()
    (tmp_path / ".git").mkdir()
    (tmp_path / "z.txt").write_text("x")
    (tmp_path / "a.txt").write_text("x")
    (tmp_path / "b" / "c.txt").write_text("x")
    dirs, files = list_dir(str(tmp_path))
    assert [os.path.basename(d) for d in dirs] == ["A", "b"]
    assert [os.path.basename(f) for f in files] == ["a.txt", "z.txt"]
    order = walk_order([str(tmp_path / "b" / "c.txt"), str(tmp_path / "z.txt"), str(tmp_path / "a.txt")])
    assert [os.path.basename(p) for p in order] == ["a.txt", "z.txt", "c.txt"]
    assert list_dir(str(tmp_path / "없음")) == ([], [])
