import os
import time

from bangju.core import folders, journal, winfs


def _write(path, data: bytes = b"x" * 100, age_days: float = 30):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    t = time.time() - age_days * 86400
    os.utime(path, (t, t))


def _snapshot(root):
    out = set()
    for d, _dirs, files in os.walk(root):
        for f in files:
            out.add(os.path.relpath(os.path.join(d, f), root))
    return out


def _journal(tmp_path):
    return journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "drive"))


def test_unwrap_one_level_with_name_clash_and_restore(tmp_path):
    p = tmp_path / "다운로드"
    _write(str(p / "a.txt"), b"old")  # 이미 있는 이름
    _write(str(p / "영화A" / "a.txt"), b"AAAA")
    _write(str(p / "영화A" / "자막" / "s.srt"), b"sub")
    _write(str(p / "영화A" / "desktop.ini"), b"[.ShellClassInfo]")
    _write(str(p / "영화B" / "a.txt"), b"BB")
    _write(str(p / "영화B" / "b.mkv"), b"video")
    before = _snapshot(p)

    lst = folders.list_subfolders(str(p))
    assert [f.name for f in lst.folders] == ["영화A", "영화B"]
    fa = lst.folders[0]
    assert fa.files == 2 and fa.dirs == 1  # desktop.ini는 세지 않음
    assert {c.name for c in fa.top} == {"a.txt", "자막"}  # desktop.ini는 꺼내지 않음
    assert next(c for c in fa.top if c.name == "자막").size == 3

    names = folders.plan_names(str(p), lst.folders, "one")
    j = _journal(tmp_path)
    out = folders.run_unwrap(j, str(p), lst.folders, "one")
    assert not out.res.failed, out.res.failed
    assert out.folders_done == 2
    after = _snapshot(p)
    assert after == {"a.txt", "a (1).txt", "a (2).txt", os.path.join("자막", "s.srt"), "b.mkv"}
    # 미리 계산한 이름과 실제 이름이 같다
    assert {pl.final for pl in names.values()} == {"a (1).txt", "a (2).txt", "자막", "b.mkv"}
    assert (p / "a (1).txt").read_bytes() == b"AAAA"
    assert not (p / "영화A").exists() and not (p / "영화B").exists()

    j.restore_batch(out.batch_id)
    assert _snapshot(p) == before
    j.close()


def test_unwrap_double_folder_keeps_name(tmp_path):
    p = tmp_path / "게임모음"
    _write(str(p / "MyGame" / "MyGame" / "readme.txt"), b"hi")
    _write(str(p / "MyGame" / "MyGame" / "data" / "x.dat"), b"d")
    before = _snapshot(p)
    lst = folders.list_subfolders(str(p))
    names = folders.plan_names(str(p), lst.folders, "one")
    assert list(names.values())[0].final == "MyGame"
    j = _journal(tmp_path)
    out = folders.run_unwrap(j, str(p), lst.folders, "one")
    assert not out.res.failed
    assert _snapshot(p) == {os.path.join("MyGame", "readme.txt"), os.path.join("MyGame", "data", "x.dat")}
    assert out.renamed == 0
    j.restore_batch(out.batch_id)
    assert _snapshot(p) == before
    assert (p / "MyGame" / "MyGame" / "readme.txt").exists()
    j.close()


def test_unwrap_flat_takes_deep_files(tmp_path):
    p = tmp_path / "사진"
    _write(str(p / "모음" / "2024" / "봄" / "a.jpg"))
    _write(str(p / "모음" / "2024" / "b.jpg"))
    _write(str(p / "모음" / "c.jpg"))
    _write(str(p / "모음" / "2024" / "Thumbs.db"))
    lst = folders.list_subfolders(str(p))
    assert len(lst.folders[0].deep) == 3 and len(lst.folders[0].top) == 2
    j = _journal(tmp_path)
    out = folders.run_unwrap(j, str(p), lst.folders, "flat")
    assert not out.res.failed
    assert _snapshot(p) == {"a.jpg", "b.jpg", "c.jpg"}
    assert out.folders_done == 1  # 빈 폴더 + Thumbs.db만 남은 폴더는 _정리대기로
    j.restore_batch(out.batch_id)
    assert (p / "모음" / "2024" / "봄" / "a.jpg").exists()
    assert (p / "모음" / "2024" / "Thumbs.db").exists()
    j.close()


def test_game_folder_warns_and_skips_by_default(tmp_path):
    p = tmp_path / "게임"
    _write(str(p / "쯔꾸르" / "Game.exe"), b"MZ")
    os.makedirs(p / "쯔꾸르" / "www", exist_ok=True)
    _write(str(p / "그냥폴더" / "a.txt"))
    lst = folders.list_subfolders(str(p))
    by = {f.name: f for f in lst.folders}
    assert by["쯔꾸르"].engine
    assert not by["쯔꾸르"].default_on("one") and "게임" in by["쯔꾸르"].warning("one")
    assert by["그냥폴더"].default_on("one")


def test_skips_quarantine_and_refuses_excluded(tmp_path):
    p = tmp_path / "d"
    _write(str(p / "_정리대기" / "x" / "a.txt"))
    _write(str(p / "keep" / "a.txt"))
    lst = folders.list_subfolders(str(p))
    assert [f.name for f in lst.folders] == ["keep"]
    try:
        folders.list_subfolders(str(p), excluded_folders=[str(tmp_path)])
        raise AssertionError("제외 폴더 안에서는 거절해야 함")
    except folders.UnwrapError:
        pass


def test_only_if_empty_keeps_folder_with_files(tmp_path):
    d = tmp_path / "x" / "sub"
    _write(str(d / "a.txt"))
    j = _journal(tmp_path)
    bid, label = j.begin_batch("junk", "t")
    err, dst = j.move_one(bid, label, journal.MoveItem(str(tmp_path / "x"), 0, only_if_empty=True))
    assert err and dst is None and (d / "a.txt").exists()
    os.remove(d / "a.txt")
    _write(str(d / "desktop.ini"))
    err, dst = j.move_one(bid, label, journal.MoveItem(str(tmp_path / "x"), 0, only_if_empty=True))
    assert err is None and not (tmp_path / "x").exists()
    j.finish_batch(bid)
    j.close()
    assert winfs.is_effectively_empty(dst)
