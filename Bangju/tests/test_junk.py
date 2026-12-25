import os
import time

from bangju.core import journal, junk


def _write(path, data: bytes = b"x", age_days: float = 30):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    _age(path, age_days)


def _age(path, days):
    t = time.time() - days * 86400
    os.utime(path, (t, t))


def _tree(tmp_path):
    r = tmp_path / "root"
    os.makedirs(r / "empty1")
    os.makedirs(r / "empty2" / "sub")
    _write(str(r / "empty2" / "sub" / "Thumbs.db"))
    os.makedirs(r / "recent_empty")
    _write(str(r / "keep" / "a.txt"))
    _write(str(r / "zero.mp4"), b"")
    _write(str(r / "zero.cfg"), b"")
    _write(str(r / ".hidden"), b"")
    _write(str(r / "x.mp4.crdownload"), b"part", age_days=5)
    _write(str(r / "y.mkv.!qB"), b"part", age_days=5)
    _write(str(r / "z.zip.crdownload"), b"part", age_days=1)  # 아직 며칠 안 됨
    _write(str(r / "broken.mp4"), b"not a video")
    _write(str(r / "good.mp4"), b"pretend video")
    # 게임 폴더 안의 빈 폴더는 건드리지 않는다
    _write(str(r / "game" / "Game.exe"), b"MZ")
    os.makedirs(r / "game" / "www" / "save")
    # _정리대기 안은 보지 않는다
    os.makedirs(r / "_정리대기" / "old")
    for d in ("empty1", "empty2", os.path.join("empty2", "sub")):
        _age(str(r / d), 30)
    return r


def test_find_junk_categories(tmp_path):
    r = _tree(tmp_path)
    opts = junk.JunkOptions(roots=[str(r)], kinds=set(junk.KINDS))
    res = junk.find_junk(opts, probe=lambda p: not p.endswith("broken.mp4"))
    by = {os.path.relpath(i.path, r): i for i in res.items}
    assert set(by) == {"empty1", "empty2", "recent_empty", "zero.mp4", "zero.cfg", "x.mp4.crdownload",
                       "y.mkv.!qB", "broken.mp4"}
    assert by["empty1"].sure and by["empty2"].sure
    assert not by["recent_empty"].sure  # 방금 만든 폴더는 주의
    assert by["zero.mp4"].sure and not by["zero.cfg"].sure
    assert by["x.mp4.crdownload"].sure and not by["y.mkv.!qB"].sure
    assert not by["broken.mp4"].sure and by["broken.mp4"].kind == "broken_video"
    assert res.skipped_games == 1


def test_find_junk_kinds_filter_and_quarantine(tmp_path):
    r = _tree(tmp_path)
    res = junk.find_junk(junk.JunkOptions(roots=[str(r)], kinds={"empty_dir"}))
    assert {i.kind for i in res.items} == {"empty_dir"}
    j = journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "drive"))
    items = [journal.MoveItem(i.path, i.size, "", "빈 폴더", only_if_empty=True) for i in res.items if i.sure]
    _bid, out = j.move_files("junk", "빈 폴더 정리", items)
    assert out.ok == 2 and not (r / "empty1").exists() and not (r / "empty2").exists()
    assert (r / "keep" / "a.txt").exists()
    j.close()


def test_video_check_cache(tmp_path):
    r = tmp_path / "v"
    _write(str(r / "a.mp4"), b"aaaa")
    _write(str(r / "b.mp4"), b"bbbb")
    calls = []

    def probe(p):
        calls.append(p)
        return p.endswith("a.mp4")

    cache = junk.VideoCheckCache(str(tmp_path / "cache.db"))
    opts = junk.JunkOptions(roots=[str(r)], kinds={"broken_video"})
    res1 = junk.find_junk(opts, probe=probe, video_cache=cache)
    res2 = junk.find_junk(opts, probe=probe, video_cache=cache)
    cache.close()
    assert len(calls) == 2  # 두 번째는 저장해 둔 결과를 쓴다
    assert [i.name for i in res1.items] == [i.name for i in res2.items] == ["b.mp4"]


def test_junk_skips_program_and_dev_folders(tmp_path):
    r = tmp_path / "root"
    _write(str(r / "app" / "tool.exe"), b"MZ")
    os.makedirs(r / "app" / "logs")  # 프로그램 폴더 안의 빈 폴더는 건드리지 않는다
    _write(str(r / "proj" / "pyvenv.cfg"), b"home=x")
    _write(str(r / "proj" / "empty.txt"), b"")
    os.makedirs(r / "그냥빈폴더")
    _age(str(r / "그냥빈폴더"), 30)
    res = junk.find_junk(junk.JunkOptions(roots=[str(r)], kinds=set(junk.KINDS)), probe=lambda p: True)
    assert [os.path.relpath(i.path, r) for i in res.items] == ["그냥빈폴더"]
    assert {os.path.basename(p) for p, _w in res.skipped_dirs} == {"app", "proj"}
