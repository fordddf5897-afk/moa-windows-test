import os
import time

from PIL import Image

from bangju.core import hashing, similar, watch
from bangju.core.scanner import FileEntry


def _w(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def _age(path, seconds):
    t = time.time() - seconds
    os.utime(path, (t, t))


def test_tracker(tmp_path):
    dl = tmp_path / "Downloads"
    _w(str(dl / "old.mp4"), b"o" * 100)
    offset = [0.0]
    tr = watch.NewFileTracker(str(dl), clock=lambda: time.time() + offset[0])
    assert tr.poll() == []  # 처음부터 있던 파일은 새 파일이 아니다
    _w(str(dl / "movie.mp4.crdownload"), b"m" * 50)
    assert tr.poll() == [] and not tr.waiting  # 받는 중
    os.rename(dl / "movie.mp4.crdownload", dl / "movie.mp4")
    _age(str(dl / "movie.mp4"), 10)
    assert tr.poll() == [] and tr.waiting  # 처음 본 순간에는 기다린다
    offset[0] = 3
    assert tr.poll() == [str(dl / "movie.mp4")]
    assert tr.poll() == []  # 한 번만 알린다
    # 크기가 계속 바뀌면 기다린다
    _w(str(dl / "grow.bin"), b"g" * 10)
    _age(str(dl / "grow.bin"), 10)
    assert tr.poll() == []
    _w(str(dl / "grow.bin"), b"g" * 20)
    _age(str(dl / "grow.bin"), 10)
    offset[0] = 6
    assert tr.poll() == []  # 크기가 바뀌어서 다시 기다림
    offset[0] = 9
    assert tr.poll() == [str(dl / "grow.bin")]
    # aria2처럼 제어 파일이 옆에 있으면 받는 중
    _w(str(dl / "big.iso"), b"i" * 30)
    _w(str(dl / "big.iso.aria2"), b"c")
    _age(str(dl / "big.iso"), 10)
    offset[0] = 20
    assert tr.poll() == []
    offset[0] = 30
    assert tr.poll() == []
    assert watch.is_temp_name("a.part") and watch.is_temp_name("x.!qB") and not watch.is_temp_name("a.mp4")


def test_exact(tmp_path):
    ref = tmp_path / "Videos"
    dl = tmp_path / "Downloads"
    data = os.urandom(5 * 1024 * 1024)
    _w(str(ref / "season1" / "ep01.mkv"), data)
    other = bytearray(data)
    other[len(other) // 2 + 10] ^= 0xFF  # 크기는 같고 내용이 다름 (부분 해시는 같을 수도 있는 위치)
    _w(str(ref / "ep01_other.mkv"), bytes(other))
    _w(str(dl / "ep01 (1).mkv"), data)
    _w(str(dl / "unique.bin"), os.urandom(4096))
    idx = watch.RefIndex(str(tmp_path / "idx.db"))
    n = idx.rebuild([str(ref), str(dl)], [], [], "_정리대기", min_size=1)
    assert n == 4 and idx.count() == 4
    assert not idx.needs_rebuild([str(ref), str(dl)]) and idx.needs_rebuild([str(ref)])
    cache = hashing.HashCache(str(tmp_path / "cache.db"))
    f = watch.check_exact(str(dl / "ep01 (1).mkv"), idx, cache)
    assert f and f.kind == "exact" and [m[0] for m in f.matches] == [str(ref / "season1" / "ep01.mkv")]
    assert watch.check_exact(str(dl / "unique.bin"), idx, cache) is None
    # 없어진 후보는 목록에서 빠진다
    os.remove(ref / "season1" / "ep01.mkv")
    assert watch.check_exact(str(dl / "ep01 (1).mkv"), idx, cache) is None
    assert idx.count() == 3
    cache.close()
    idx.close()


def test_similar_image(tmp_path):
    ref = tmp_path / "Pictures" / "cat.png"
    dl = tmp_path / "Downloads" / "cat_small.jpg"
    os.makedirs(ref.parent)
    os.makedirs(dl.parent)
    img = Image.new("RGB", (400, 300))
    px = img.load()
    for x in range(400):
        for y in range(300):
            px[x, y] = ((x * 7) % 256, (y * 5) % 256, ((x + y) * 3) % 256)
    img.save(ref)
    img.resize((200, 150)).save(dl, quality=80)
    st = os.stat(ref)
    fc = similar.FeatureCache(str(tmp_path / "cache.db"))
    feat = similar.image_features(str(ref))
    fc.put(FileEntry(str(ref), st.st_size, st.st_mtime, st.st_mtime, "image"), feat, True)
    fc.commit()
    f = watch.check_similar(str(dl), fc, 0.9)
    assert f and f.kind == "similar" and f.matches[0][0] == os.path.realpath(ref) and f.matches[0][2] >= 0.9
    assert "이미지" in f.detail
    fc.close()


def test_state_and_command(tmp_path, monkeypatch):
    from bangju.core import watchctl

    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path))
    assert watchctl.load_state() == {"enabled": False, "autostart": False, "health": False}
    assert watchctl.save_state(enabled=True) == {"enabled": True, "autostart": False, "health": False}
    assert watchctl.save_state(autostart=True, junk=1)["autostart"] is True
    assert watchctl.load_state() == {"enabled": True, "autostart": True, "health": False}
    cmd, cwd = watchctl.launch_command()
    assert cmd[-1] == "--watch" and cmd[-2].endswith("main.py") and os.path.isdir(cwd)
    assert watchctl.server_name().startswith("Bangju-watch-")
    assert watchctl.memory_mb() > 0


def test_check_exact_finds_same_folder_file_not_in_index(tmp_path):
    """기준 목록에 없는 파일(알림이 꺼져 있을 때 받은 것 등)도 같은 폴더면 찾는다 (복사·붙여넣기 시험)."""
    from bangju.core import hashing, watch

    d = tmp_path / "Downloads"
    d.mkdir()
    data = os.urandom(200 * 1024)
    (d / "영상.mp4").write_bytes(data)
    (d / "영상 - 복사본.mp4").write_bytes(data)
    index = watch.RefIndex(str(tmp_path / "idx.db"))  # 비어 있음
    cache = hashing.HashCache(str(tmp_path / "c.db"))
    f = watch.check_exact(str(d / "영상 - 복사본.mp4"), index, cache)
    assert f is not None and os.path.basename(f.matches[0][0]) == "영상.mp4"
    index.close()
    cache.close()
