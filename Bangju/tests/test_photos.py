import json
import os
import random

from PIL import Image, ImageFilter

from bangju.core import photos


def _scene(seed: int) -> Image.Image:
    rnd = random.Random(seed)
    im = Image.new("L", (40, 30))
    im.putdata([rnd.randrange(256) for _ in range(40 * 30)])
    return im.resize((400, 300), Image.Resampling.NEAREST).convert("RGB")


def _save(path, im, when: str, model="iPhone 15", gps=None, blur=0):
    if blur:
        im = im.filter(ImageFilter.GaussianBlur(blur))
    ex = Image.Exif()
    ex[0x010F] = "Apple"
    ex[0x0110] = model
    sub = ex.get_ifd(0x8769)
    sec, _, ms = when.partition(".")
    sub[0x9003] = sec
    if ms:
        sub[0x9291] = ms
    sub[0x9011] = "+09:00"
    if gps:
        g = ex.get_ifd(0x8825)
        g[1], g[2], g[3], g[4] = "N", gps[0], "E", gps[1]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    im.save(path, exif=ex, quality=92)




def test_bursts_best_and_export(tmp_path):
    root = tmp_path / "여행"
    a = _scene(1)
    _save(str(root / "IMG_1.jpg"), a, "2024:05:03 14:22:10.000", blur=2)
    _save(str(root / "IMG_2.jpg"), a, "2024:05:03 14:22:10.500", gps=((34.0, 40.0, 7.32), (135.0, 30.0, 4.68)))
    _save(str(root / "IMG_3.jpg"), a, "2024:05:03 14:22:11.200", blur=1)
    _save(str(root / "IMG_4.jpg"), _scene(2), "2024:05:03 14:22:12")  # 다른 장면: 묶지 않음
    _save(str(root / "IMG_5.jpg"), a, "2024:05:03 14:22:40")  # 30초 뒤: 묶지 않음
    _save(str(root / "sub" / "IMG_6.jpg"), _scene(3), "2024:05:04 09:00:00")
    (root / "memo.txt").write_text("x")
    cache = photos.PhotoCache(str(tmp_path / "cache.db"))
    res = photos.scan(str(root), cache=cache)
    assert len(res.photos) == 6 and not res.errors
    p2 = next(p for p in res.photos if p.name == "IMG_2.jpg")
    assert p2.taken_iso == "2024-05-03T14:22:10.500+09:00"
    assert (p2.lat, p2.lon) == (34.6687, 135.5013) and p2.camera == "Apple iPhone 15"
    bursts = photos.find_bursts(res.photos, gap_seconds=3, min_similarity=0.8)
    assert len(bursts) == 1
    b = bursts[0]
    assert [p.name for p in b.photos] == ["IMG_1.jpg", "IMG_2.jpg", "IMG_3.jpg"]
    assert b.photos[b.best].name == "IMG_2.jpg"  # 흐리게 하지 않은 것이 가장 선명
    # 다시 읽으면 캐시를 쓴다
    res2 = photos.scan(str(root), cache=cache)
    assert {p.sharpness for p in res2.photos} == {p.sharpness for p in res.photos}
    cache.close()
    out = tmp_path / "bangju-photos.json"
    n = photos.export_json(str(out), res, bursts)
    data = json.loads(out.read_text(encoding="utf-8"))
    assert n == 6 and data["format"] == "bangju-photos" and data["version"] == 1
    by = {p["file"]: p for p in data["photos"]}
    assert by["IMG_2.jpg"]["best"] and by["IMG_2.jpg"]["burst"] == "b1"
    assert by["sub/IMG_6.jpg"]["burst"] is None and by["sub/IMG_6.jpg"]["taken_local"] == "2024-05-04T09:00:00"
    assert data["bursts"][0]["files"] == ["IMG_1.jpg", "IMG_2.jpg", "IMG_3.jpg"]


def test_skips_program_folders(tmp_path):
    root = tmp_path / "사진"
    _save(str(root / "a.jpg"), _scene(5), "2024:01:01 10:00:00")
    _save(str(root / "앱" / "icon.png".replace(".png", ".jpg")), _scene(6), "2024:01:01 10:00:00")
    (root / "앱" / "app.exe").write_bytes(b"MZ")
    paths, skipped = photos.collect(str(root))
    assert [os.path.basename(p) for p in paths] == ["a.jpg"]
    assert skipped and skipped[0][1] == "프로그램 폴더"
