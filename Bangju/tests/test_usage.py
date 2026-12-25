import os

from bangju.core import usage


def _w(path, n):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"x" * n)


def test_usage_scan(tmp_path):
    root = tmp_path / "r"
    _w(str(root / "영상" / "a.mp4"), 5000)
    _w(str(root / "영상" / "여행" / "b.mkv"), 7000)
    _w(str(root / "영상" / "여행" / "c.jpg"), 300)
    _w(str(root / "사진" / "d.png"), 1000)
    _w(str(root / "메모.txt"), 10)
    # 게임 폴더: 안의 파일은 모두 '게임'
    _w(str(root / "게임" / "RPG" / "Game.exe"), 400)
    os.makedirs(root / "게임" / "RPG" / "www", exist_ok=True)
    _w(str(root / "게임" / "RPG" / "www" / "img" / "x.png"), 600)
    # 심볼릭 링크 폴더는 따라가지 않는다
    os.symlink(root / "영상", root / "링크", target_is_directory=True)

    db = str(tmp_path / "u.db")
    seen = []
    meta = usage.scan(str(root), db, progress=lambda p: seen.append(p.files))
    assert meta["errors"] == 0
    u = usage.UsageDB(db)
    r = u.root()
    assert r.size == 5000 + 7000 + 300 + 1000 + 10 + 400 + 600
    assert r.files == 7
    assert r.kinds["video"] == [12000, 2]
    assert r.kinds["game"] == [1000, 2]
    assert r.kinds["image"] == [1300, 2]
    assert r.dirs_total == 7  # 영상, 여행, 사진, 게임, RPG, www, img

    ch = u.children(r)
    assert [d.name for d in ch.dirs] == ["영상", "사진", "게임"] or [d.name for d in ch.dirs][0] == "영상"
    assert ch.dirs[0].size == 12300
    assert [f.name for f in ch.files] == ["메모.txt"]

    rpg = next(d for d in u.children(next(d for d in ch.dirs if d.name == "게임")).dirs)
    assert rpg.engine == "쯔구르 MV"

    video = ch.dirs[0]
    top = u.largest_files(video)
    assert [f.name for f in top] == ["b.mkv", "a.mp4", "c.jpg"]
    assert top[0].path.endswith(os.path.join("영상", "여행", "b.mkv"))
    trip = u.children(video).dirs[0]
    assert trip.is_leaf and [f.name for f in u.own_files(trip)] == ["b.mkv", "c.jpg"]
    # 전체에서 가장 큰 파일
    assert u.largest_files(r, 2)[0].name == "b.mkv"
    # 작은 항목 묶기
    few = u.children(r, limit=2)
    assert len(few.dirs) + len(few.files) == 2 and few.hidden_count == 2
    assert few.hidden_size == r.size - sum(d.size for d in few.dirs) - sum(f.size for f in few.files)
    u.close()


def test_usage_cancel_keeps_old(tmp_path):
    root = tmp_path / "r"
    _w(str(root / "a" / "x.bin"), 10)
    db = str(tmp_path / "u.db")
    usage.scan(str(root), db)
    before = os.path.getmtime(db)
    try:
        usage.scan(str(root), db, cancel=lambda: True)
    except usage.Cancelled:
        pass
    assert os.path.exists(db) and os.path.getmtime(db) == before
    assert not os.path.exists(db + ".tmp")
