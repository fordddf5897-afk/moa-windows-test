"""1.15.0: 확장자가 안 맞는 파일 · 깨진 사진 · 깨진 압축파일 찾기, junk.* 주문."""

import io
import os
import subprocess
import time
import zipfile

import pytest
from PIL import Image

from bangju.core import filecheck, gamecache, gamelib, journal, junk, sniff

from test_130 import Client, counter  # noqa: F401 — counter 는 고정 장치
from test_1110b import disk  # noqa: F401 — 작은 PC

needs7z = pytest.mark.skipif(not gamelib.seven_zip(), reason="7-Zip 이 없다")


def _img(fmt: str, size=(640, 480), **kw) -> bytes:
    """압축이 잘 안 되는 그림 (잘라 볼 수 있게)."""
    b = io.BytesIO()
    im = Image.effect_noise(size, 60).convert("RGB")
    im.save(b, fmt, **kw)
    return b.getvalue()


def _put(p, data: bytes, days: float = 30) -> str:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    t = time.time() - days * 86400
    os.utime(p, (t, t))
    return str(p)


def _zip(**files) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in files.items():
            z.writestr(n.replace("_", "."), d)
    return b.getvalue()


HTML = b"\xef\xbb\xbf\r\n<!DOCTYPE html><html><head><title>404</title></head></html>"
EXE = b"MZ" + b"\0" * 58 + (128).to_bytes(4, "little") + b"\0" * 64 + b"PE\0\0" + b"\0" * 100
MP4 = b"\0\0\0\x18ftypisom\0\0\2\0isommp42" + b"\0" * 64


# ---------------------------------------------------------------- 형식 알아보기
@pytest.mark.parametrize("fmt, key", [("JPEG", "jpg"), ("PNG", "png"), ("GIF", "gif"), ("BMP", "bmp"), ("WEBP", "webp"), ("TIFF", "tif")])
def test_sniff_images(fmt, key):
    assert sniff.real_type(_img(fmt, (32, 32))[:4096]).key == key


def test_sniff_others():
    ts188 = (b"\x47" + b"\0" * 187) * 6
    ts192 = (b"\0\0\0\0\x47" + b"\0" * 187) * 6
    for head, key in ((_zip(a="1"), "zip"), (b"7z\xbc\xaf\x27\x1c" + b"\0" * 20, "7z"), (b"Rar!\x1a\x07\x01\0" + b"\0" * 9, "rar"),
                      (MP4, "mp4"), (MP4.replace(b"isom", b"qt  ", 1), "mov"), (MP4.replace(b"isom", b"M4A ", 1), "m4a"),
                      (MP4.replace(b"isom", b"heic", 1), "heic"), (MP4.replace(b"isom", b"avif", 1), "avif"),
                      (b"\x1aE\xdf\xa3\x9fB\x86\x81\1B\xf7\x81\1B\x82\x84webm", "webm"),
                      (b"\x1aE\xdf\xa3\xa3B\x86\x81\1B\x82\x88matroska", "mkv"),
                      (b"RIFF\0\0\0\0AVI LIST", "avi"), (b"RIFF\0\0\0\0WAVEfmt ", "wav"), (b"ID3\x03\0\0\0\0\0\0", "mp3"),
                      (b"fLaC\0\0\0\x22", "flac"), (b"OggS\0\2\0\0", "ogg"), (b"%PDF-1.7\n", "pdf"), (HTML, "html"), (EXE, "exe"),
                      (ts188, "ts"), (ts192, "ts"), (b"FLV\x01\5\0\0\0\x09", "flv"), (b"8BPS\0\1\0\0", "psd")):
        real = sniff.real_type(head)
        assert real and real.key == key, key
    # 모르는 것·애매한 것은 답하지 않는다
    for head in (b"", b"hello world, just text", b"BM not a bitmap at all.....", b"MZ" + b"\0" * 100, b"\0" * 4096,
                 b"\x47" + b"a" * 4000, b"<?xml version='1.0'?><svg/>", MP4.replace(b"isom", b"mif1", 1).replace(b"isom", b"abcd")):
        assert sniff.real_type(head) is None, head[:12]


def test_mismatch_only_when_sure():
    jpg, png = _img("JPEG", (16, 16)), _img("PNG", (16, 16))
    bad = lambda name, head: (r := sniff.mismatch(name, head)) and r.key  # noqa: E731
    assert bad("a.png", jpg) == "jpg" and bad("a.jpg", png) == "png" and bad("a.zip", b"Rar!\x1a\x07\0" + b"\0" * 9) == "rar"
    assert bad("a.mp4", b"\x1aE\xdf\xa3\xa3B\x86\x81\1B\x82\x88matroska") == "mkv" and bad("a.jpg", HTML) == "html" and bad("a.mp4", EXE) == "exe"
    # 서로 섞어 쓰는 확장자, 보지 않는 확장자, 확장자 없는 파일
    for name, head in (("a.jpeg", jpg), ("a.JFIF", jpg), ("a.mov", MP4), ("a.m4a", MP4), ("a.3gp", MP4), ("a.cbz", _zip(a="1")),
                       ("a.docx", _zip(a="1")), ("a.apk", _zip(a="1")), ("a.jar", _zip(a="1")), ("a.dat", jpg), ("a", jpg), ("a.rpgmvp", png),
                       ("a.txt", HTML), ("a.jpg", b"garbage garbage garbage"), ("a.aac", b"ID3\x03\0\0\0\0\0\0")):
        assert bad(name, head) is None, name


def test_fixed_name():
    f = lambda name, key: sniff.fixed_name(name, sniff.TYPES[key])  # noqa: E731
    assert f("사진.png", "jpg") == "사진.jpg" and f("휴가.2024.PNG", "jpg") == "휴가.2024.jpg"
    assert f("photo.jpg.png", "jpg") == "photo.jpg" and f("photo.jpeg.webp", "jpg") == "photo.jpeg"
    assert f("만화.cbz", "rar") == "만화.cbr" and f("만화.zip", "rar") == "만화.rar"
    assert f("그림.jpg", "html") == "" and f("그림.jpg", "exe") == ""
    assert sniff.is_a("JPG 사진") == "JPG 사진이에요" and sniff.is_a("MP3 소리") == "MP3 소리예요" and sniff.is_a("포토샵 파일(PSD)") == "포토샵 파일(PSD)이에요"


# ---------------------------------------------------------------- 깨진 사진
@pytest.mark.parametrize("ext, fmt", [("jpg", "JPEG"), ("png", "PNG"), ("gif", "GIF"), ("webp", "WEBP"), ("bmp", "BMP"), ("tif", "TIFF")])
def test_image_state(tmp_path, ext, fmt):
    data = _img(fmt)
    assert filecheck.image_state(_put(tmp_path / f"ok.{ext}", data)) == ("ok", "")
    st, note = filecheck.image_state(_put(tmp_path / f"cut.{ext}", data[:len(data) // 2]))
    assert (st, bool(note)) == ("broken", True), ext


def test_image_state_odd(tmp_path):
    jpg = _img("JPEG")
    cut = len(jpg) // 2
    st = lambda name, data: filecheck.image_state(_put(tmp_path / name, data))[0]  # noqa: E731
    assert st("zeros.jpg", b"\0" * 5000) == "broken"
    assert st("half.jpg", jpg[:cut] + b"\0" * (len(jpg) - cut)) == "broken", "자리만 잡아 두고 받다 만 것"
    assert st("padded.jpg", jpg + b"\0" * 20000) == "ok", "카메라가 끝에 0을 붙인 것은 멀쩡하다"
    assert st("extra.jpg", jpg + b"hidden data" * 1000) == "ok"
    assert st("junk.png", b"not a picture at all") == "broken"
    assert st("prog.jpg", _img("JPEG", progressive=True)) == "ok"
    frames = [Image.effect_noise((60, 60), 50 + i).convert("P") for i in range(5)]
    b = io.BytesIO()
    frames[0].save(b, "GIF", save_all=True, append_images=frames[1:])
    assert st("move.gif", b.getvalue()) == "ok"
    assert filecheck.image_state(str(tmp_path / "없음.jpg")) == ("unknown", "")


def test_heic(tmp_path):
    from bangju.core import photos

    if not photos.enable_heif():
        pytest.skip("pillow-heif 가 없다")
    b = io.BytesIO()
    try:
        Image.effect_noise((320, 240), 60).convert("RGB").save(b, "HEIF")
    except Exception:  # noqa: BLE001 — HEIC 를 만들지 못하는 판
        pytest.skip("HEIC 를 만들 수 없다")
    data = b.getvalue()
    assert sniff.real_type(data[:4096]).key == "heic"
    assert filecheck.image_state(_put(tmp_path / "ok.heic", data))[0] == "ok"
    assert filecheck.image_state(_put(tmp_path / "cut.heic", data[:len(data) // 2]))[0] != "ok"


# ---------------------------------------------------------------- 깨진 압축파일
def test_read_test_words():
    """7-Zip 이 하는 말 → 판단 (실제로 받아 본 글)."""
    r = lambda code, text: filecheck.read_test(code, text)[0]  # noqa: E731
    assert r(0, "") == r(1, "WARNINGS:\nThere are data after the end of archive") == "ok"
    assert r(2, "ERROR: Wrong password : a.txt") == r(2, "ERROR: x.7z\nCannot open encrypted archive. Wrong password?\n\nERRORS:\nHeaders Error\n  0%") == "locked"
    assert r(2, "ERROR: CRC Failed in encrypted file. Wrong password? : a.txt") == "locked"
    assert r(2, "ERROR: Data Error in encrypted file. Wrong password? : a.txt") == "locked"
    assert r(2, "ERROR: CRC Failed : a.txt") == r(2, "ERRORS:\nUnexpected end of archive") == r(2, "ERROR: x\nIs not archive") == "broken"
    assert r(2, "  0%    ERROR: CRC Failed : a.txt\n 97% T a.txt") == r(2, "ERROR: CRC Failed : password in encrypted.txt") == "broken"
    assert r(2, "ERROR: Unsupported Method : a.txt") == r(7, "") == r(8, "ERROR: Can't allocate required memory!") == "unknown"
    assert not filecheck.is_later_volume("a.part1.rar") and not filecheck.is_later_volume("a.part01.rar")
    assert filecheck.is_later_volume("a.part2.rar") and filecheck.is_later_volume("a.part10.rar") and filecheck.is_later_volume("A.PART003.RAR")


@needs7z
def test_archive_state(tmp_path):
    body = os.urandom(200_000)
    whole = _zip(a_txt=body, b_txt=b"hello" * 1000)
    st = lambda name, data: filecheck.archive_state(_put(tmp_path / name, data))[0]  # noqa: E731
    assert st("ok.zip", whole) == "ok" and st("-이상한 이름 & (1).zip", whole) == "ok"
    assert st("cut.zip", whole[:len(whole) // 2]) == "broken"
    flip = bytearray(whole)
    flip[1000] ^= 0xFF
    assert st("flip.zip", bytes(flip)) == "broken" and st("page.zip", HTML) == "broken"
    src = tmp_path / "src.bin"
    src.write_bytes(body)
    for name, extra in (("ok.7z", []), ("lock.7z", ["-psecret"]), ("lock2.7z", ["-psecret", "-mhe=on"]), ("lock.zip", ["-psecret"])):
        subprocess.run([gamelib.seven_zip(), "a", *extra, str(tmp_path / name), str(src)], check=True, stdout=subprocess.DEVNULL)
        assert filecheck.archive_state(str(tmp_path / name))[0] == ("locked" if extra else "ok"), name


@needs7z
def test_short_broken_zip(tmp_path):
    p = _put(tmp_path / "잘린 압축.zip", b"PK\x03\x04\x14\0\0\0\x08\0 cut here")
    assert sniff.mismatch(p) is None and filecheck.archive_state(p)[0] == "broken"


def test_locked_archive_words():
    said = "ERROR: 다른 프로세스가 파일을 사용 중이기 때문에 프로세스가 액세스 할 수 없습니다. : D:\\a.zip\n\nCan't open as archive: 1"
    assert filecheck.read_test(2, said)[0] == "unknown"
    assert filecheck.read_test(2, "ERROR: a.zip : The process cannot access the file because it is being used by another process.")[0] == "unknown"


@pytest.mark.skipif(os.name != "nt", reason="윈도우에서만 (다른 프로그램이 잡고 있는 파일)")
def test_files_in_use_are_not_broken(tmp_path):
    import ctypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = ctypes.c_void_p
    z, i = _put(tmp_path / "a.zip", _zip(a="1")), _put(tmp_path / "a.jpg", _img("JPEG", (32, 32)))
    w = _put(tmp_path / "쓰는 중.zip", _zip(a="1"))
    hs = [k32.CreateFileW(p, 0x80000000, 0, None, 3, 0, None) for p in (z, i)]  # 혼자 쓰기
    hs.append(k32.CreateFileW(w, 0xC0000000, 3, None, 3, 0, None))  # 쓰기로 열어 둠 (내려받는 프로그램 등)
    try:
        assert filecheck.image_state(i) == ("unknown", "")
        if gamelib.seven_zip():
            assert filecheck.archive_state(z)[0] == filecheck.archive_state(w)[0] == "unknown"
        r = junk.find_junk(junk.JunkOptions(roots=[str(tmp_path)], kinds={"wrong_ext", "broken_image", "broken_archive"}))
        assert r.items == []
    finally:
        for h in hs:
            k32.CloseHandle(ctypes.c_void_p(h))
    if gamelib.seven_zip():
        assert filecheck.archive_state(z)[0] == filecheck.archive_state(w)[0] == "ok", "놓으면 다시 확인된다"


# ---------------------------------------------------------------- 찾기
def _mess(d) -> dict[str, str]:
    jpg, png = _img("JPEG"), _img("PNG", (200, 200))
    z = _zip(a_bin=os.urandom(50_000))
    return {k: _put(d / k, v) for k, v in {
        "멀쩡.jpg": jpg, "멀쩡.zip": z, "이름만.png": jpg, "잘림.jpg": jpg[:len(jpg) // 2], "페이지.jpg": HTML, "가짜.mp4": EXE,
        "잘린 압축.zip": z[:len(z) // 2], "사실은 집.rar": z, "둘 다.webp": png[:len(png) // 2], "문서.docx": z,
    }.items()}


def _find(d, kinds, **kw):
    r = junk.find_junk(junk.JunkOptions(roots=[str(d)], kinds=set(kinds), **kw), probe=lambda p: False, check_cache=kw.pop("cache", None))
    return {i.name: i for i in r.items}, r


@needs7z
def test_find_new_kinds(tmp_path):
    d = tmp_path / "받은 것"
    _mess(d)
    got, r = _find(d, ["wrong_ext"])
    assert {n: (i.kind, i.fix, i.sure) for n, i in got.items()} == {
        "이름만.png": ("wrong_ext", "이름만.jpg", True), "사실은 집.rar": ("wrong_ext", "사실은 집.zip", False),
        "둘 다.webp": ("wrong_ext", "둘 다.png", True), "페이지.jpg": ("wrong_ext", "", False), "가짜.mp4": ("wrong_ext", "", False)}
    assert "JPG 사진이에요" in got["이름만.png"].note and "웹페이지" in got["페이지.jpg"].note and "프로그램" in got["가짜.mp4"].note
    assert r.images_checked == r.archives_checked == 0

    got, r = _find(d, ["broken_image", "broken_archive"])
    assert {n: i.kind for n, i in got.items()} == {"잘림.jpg": "broken_image", "페이지.jpg": "broken_image", "둘 다.webp": "broken_image",
                                                   "잘린 압축.zip": "broken_archive"}
    assert not any(i.sure or i.fix for i in got.values()), "깨진 것은 처음에 체크하지 않는다"
    assert r.images_checked == 4 and r.archives_checked == 3

    # 다 켜면: 한 파일은 한 번만 (깨졌으면 깨진 것으로), 웹페이지·프로그램은 깨진 영상으로 또 나오지 않는다
    got, r = _find(d, junk.KINDS)
    assert len(got) == len(r.items) and got["둘 다.webp"].kind == "broken_image" and got["이름만.png"].kind == "wrong_ext"
    assert got["가짜.mp4"].kind == "wrong_ext" and got["페이지.jpg"].kind == "wrong_ext" and "멀쩡.jpg" not in got and "문서.docx" not in got


def test_cache_and_cancel(tmp_path, monkeypatch):
    d = tmp_path / "사진"
    jpg = _img("JPEG")
    _put(d / "a.jpg", jpg)
    p = _put(d / "b.jpg", jpg[:3000])
    asked = []
    real = filecheck.image_state
    monkeypatch.setattr(filecheck, "image_state", lambda q: asked.append(os.path.basename(q)) or real(q))

    def go(**kw):
        c = filecheck.Cache(str(tmp_path / "cache.db"))
        try:
            return [i.name for i in junk.find_junk(junk.JunkOptions(roots=[str(d)], kinds={"broken_image"}), check_cache=c, **kw).items]
        finally:
            c.close()

    assert go() == ["b.jpg"] and sorted(asked) == ["a.jpg", "b.jpg"]
    asked.clear()
    assert go() == ["b.jpg"] and asked == [], "그대로면 다시 열어 보지 않는다"
    _put(d / "b.jpg", jpg, days=2)
    assert go() == [] and asked == ["b.jpg"], "바뀌면 다시 본다"
    from bangju.core.scanner import Cancelled

    with pytest.raises(Cancelled):
        go(cancel=lambda: True)
    assert os.path.exists(p)


def test_skips_games_and_windows_folders(tmp_path, disk, monkeypatch):
    """방주가 아는 게임 폴더는 엔진을 몰라도 건너뛴다. 윈도우가 정해 둔 폴더는 비어 있어도 빈 폴더가 아니다."""
    root = tmp_path / "자료"  # disk 의 'pc' 폴더와 겹치지 않게 (윈도우는 대소문자를 안 가린다)
    g = root / "내 게임"
    _put(g / "pic.png", _img("JPEG", (20, 20)))
    _put(root / "밖.png", _img("JPEG", (20, 20)))
    (root / "집" / "Music").mkdir(parents=True)
    (root / "집" / "빈 것").mkdir()
    monkeypatch.setattr(junk, "_windows_folders", lambda _q: {junk.winfs.norm(str(root / "집" / "Music"))})
    got, r = _find(root, ["wrong_ext", "empty_dir"], games=[str(g)])
    assert set(got) == {"밖.png", "빈 것"} and (str(g), "게임 폴더") in r.skipped_dirs


def test_known_game_chosen_as_folder(tmp_path):
    g = tmp_path / "내 게임"
    _put(g / "그림" / "a.png", _img("JPEG", (8, 8)))
    for root in (g, g / "그림"):
        r = junk.find_junk(junk.JunkOptions(roots=[str(root)], kinds={"wrong_ext"}, games=[str(g)]))
        assert not r.items and any("게임 폴더라서" in n for n in r.notes)


def test_cloud_only_files_are_not_opened(tmp_path, monkeypatch):
    """OneDrive '온라인 전용' 파일을 열면 내려받게 된다 → 열지 않고 몇 개인지만 알린다."""
    _put(tmp_path / "a.png", _img("JPEG", (8, 8)))
    monkeypatch.setattr(junk.winfs, "is_cloud_only", lambda st: True)
    monkeypatch.setattr(sniff, "read_head", lambda p: pytest.fail("열면 안 된다"))
    got, r = _find(tmp_path, junk.KINDS)
    assert not got and r.cloud == 1 and any("OneDrive" in n for n in r.notes)


def test_windows_folders_are_the_hold_list():
    from bangju.core import programs, winfs

    assert winfs.norm(os.path.join(programs.Env.current().home, "Music")) in junk._windows_folders("_정리대기")


# ---------------------------------------------------------------- 고치기
def test_fix_ext_and_undo(tmp_path):
    d = tmp_path / "사진"
    jpg = _img("JPEG", (32, 32))
    a, b, c = _put(d / "가.png", jpg), _put(d / "나.png", jpg), _put(d / "다.jpg.png", jpg)
    _put(d / "나.jpg", jpg)
    _put(d / "나.webp", jpg)
    got, _r = _find(d, ["wrong_ext"])
    _put(d / "바뀜.png", jpg)
    late = _find(d, ["wrong_ext"])[0]["바뀜.png"]
    _put(d / "바뀜.png", _img("PNG", (8, 8)))  # 찾은 뒤에 멀쩡한 PNG 로 바뀜
    j = journal.Journal(str(tmp_path / "j.db"), "_정리대기")
    plans, res = junk.fix_ext([*got.values(), late], j)
    assert res.ok == 4 and [(os.path.basename(p), w) for p, w in res.failed] == [("바뀜.png", "그 사이 바뀌었거나 없어졌어요")]
    assert sorted(os.listdir(d)) == sorted(["가.jpg", "나.jpg", "나 (1).jpg", "나 (2).jpg", "다.jpg", "바뀜.png"])
    b0 = next(x for x in j.batches() if x.id == res.batch_id)
    assert b0.kind == "rename" and b0.title == "확장자 고치기 - 사진"
    j.restore_batch(res.batch_id)
    assert sorted(os.listdir(d)) == sorted(["가.png", "나.png", "나.jpg", "나.webp", "다.jpg.png", "바뀜.png"])
    j.close()
    assert os.path.exists(a) and os.path.exists(b) and os.path.exists(c)


def test_fix_ext_respects_guard(tmp_path):
    p = _put(tmp_path / "a.png", _img("JPEG", (8, 8)))
    got, _r = _find(tmp_path, ["wrong_ext"])
    j = journal.Journal(str(tmp_path / "x" / "j.db") if (tmp_path / "x").mkdir() is None else "", "_정리대기")
    _plans, res = junk.fix_ext(list(got.values()), j, block=lambda _p: "막힌 곳이에요")
    assert res.ok == 0 and res.failed == [(p, "막힌 곳이에요")] and os.path.exists(p) and not j.batches()
    j.close()


# ---------------------------------------------------------------- 주문
def _job(cl, cmd, args):
    r = cl.ask(cmd, args)
    if not r["ok"]:
        return r
    return cl.wait_for(lambda m: m.get("job") == r["result"]["job"] and m.get("event") in ("job.done", "job.failed"))


def test_orders(counter, tmp_path, disk):
    app, c = counter
    cl = Client(app, c.test_name)
    card = {m["cmd"]: m for m in cl.ask("hello", {"client": "moa"})["result"]["menu"]}
    assert card["junk.hold"]["changes"] == card["junk.fix"]["changes"] == "files" and card["junk.scan"]["changes"] == "none"
    assert card["junk.fix"]["cancel"] is False and card["junk.scan"]["cancel"] is True
    d = tmp_path / "받은 것"
    jpg = _img("JPEG")
    _put(d / "이름만.png", jpg)
    _put(d / "잘림.jpg", jpg[:4000])
    _put(d / "페이지.jpg", HTML)
    (d / "빈 것").mkdir()
    o = cl.ask("junk.options")["result"]
    assert o["kinds"] == ["empty_dir", "zero", "partial"] and len(o["folders"]) == 1 and [x[0] for x in o["choices"]] == list(junk.KINDS)
    assert [x[0] for x in o["choices"] if x[2]] == list(junk.SLOW)
    for bad in ({}, {"folders": []}, {"folders": ["a"], "kinds": ["zero"]}, {"folders": [str(d)]}, {"folders": [str(d)], "kinds": ["x"]},
                {"folders": [str(d)], "kinds": ["zero"], "partial_days": "3"}):
        assert cl.ask("junk.scan", bad)["error"]["code"] == "bad_args", bad
    assert cl.ask("junk.scan", {"folders": [str(d / "없음")], "kinds": ["zero"]})["error"]["code"] == "not_found"

    ev = _job(cl, "junk.scan", {"folders": [str(d)], "kinds": ["empty_dir", "wrong_ext", "broken_image"], "partial_days": 5})
    assert ev["event"] == "job.done" and ev["result"]["total"] == 4
    scan = ev["result"]["scan"]
    r = cl.ask("junk.result")["result"]
    assert r["state"] == "done" and r["scan"] == scan and r["about"]["images"] == 2 and r["folders"] == [str(d)]
    rows = {os.path.basename(x[2]): x for x in r["rows"]}
    assert rows["이름만.png"][1] == "wrong_ext" and rows["이름만.png"][7:] == [True, "이름만.jpg"] and rows["빈 것"][3] is True
    o = cl.ask("junk.options")["result"]
    assert o["folders"] == [str(d)] and set(o["kinds"]) == {"empty_dir", "wrong_ext", "broken_image"} and o["partial_days"] == 5, "다음에도 그대로"

    # 번호로만, 사람이 확인한 뒤에만, 지금 목록의 것만
    n = rows["잘림.jpg"][0]
    assert cl.ask("junk.hold", {"scan": scan, "items": [n]})["error"]["code"] == "needs_confirm"
    ok = {"confirmed": True}
    assert cl.ask("junk.hold", {"scan": "옛것", "items": [n], **ok})["error"]["reason"] == "stale"
    for ids in ([], ["1"], [99], [-1], [True], str(d)):
        assert cl.ask("junk.hold", {"scan": scan, "items": ids, **ok})["error"]["code"] == "bad_args", ids
    ev = _job(cl, "junk.hold", {"scan": scan, "items": [rows["이름만.png"][0]], **ok})
    assert ev["event"] == "job.failed" and ev["error"]["reason"] == "fixable" and (d / "이름만.png").exists(), "확장자만 안 맞는 것은 지우지 않는다"
    ev = _job(cl, "junk.fix", {"scan": scan, "items": [n], **ok})
    assert ev["event"] == "job.failed"

    ev = _job(cl, "junk.hold", {"scan": scan, "items": [n, rows["빈 것"][0], rows["페이지.jpg"][0]], **ok})
    assert ev["event"] == "job.done" and ev["result"]["ok"] == 3 and ev["result"]["failed"] == [], ev
    held = ev["result"]["batch"]
    ev = _job(cl, "junk.fix", {"scan": scan, "items": [rows["이름만.png"][0]], **ok})
    assert ev["result"]["ok"] == 1 and os.listdir(d) == ["이름만.jpg"]
    assert cl.ask("junk.result")["result"]["rows"] == [], "옮기거나 고친 것은 목록에서 빠진다"
    for b in (held, ev["result"]["batch"]):
        assert _job(cl, "history.restore", {"batches": [b], **ok})["event"] == "job.done"
    assert sorted(os.listdir(d)) == sorted(["이름만.png", "잘림.jpg", "페이지.jpg", "빈 것"])
    assert len(cl.ask("junk.result")["result"]["rows"]) == 4
    cl.close()


def test_hold_leaves_blocked_places(counter, tmp_path, disk):
    """목록에 있어도 옮기면 안 되는 곳의 것은 건너뛴다 (설정에서 '손대지 않음'으로 나중에 정한 폴더)."""
    from bangju.settings import Settings

    app, c = counter
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    d = tmp_path / "받은 것"
    _put(d / "a.mp4", b"")
    _put(d / "지킴" / "b.mp4", b"")
    scan = _job(cl, "junk.scan", {"folders": [str(d)], "kinds": ["zero"]})["result"]["scan"]
    s = Settings.load()
    s.protected_folders = [str(d / "지킴")]
    s.save()
    r = _job(cl, "junk.hold", {"scan": scan, "items": [0, 1], "confirmed": True})["result"]
    assert r["ok"] == 1 and r["failed_count"] == 1 and (d / "지킴" / "b.mp4").exists() and not (d / "a.mp4").exists()
    cl.close()


# ---------------------------------------------------------------- 방주 창
def test_window_page(counter, tmp_path, disk, monkeypatch):
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QMessageBox

    from bangju.settings import Settings
    from bangju.ui.folders_tab import JunkPage

    d = tmp_path / "받은 것"
    jpg = _img("JPEG")
    _put(d / "이름만.png", jpg)
    _put(d / "잘림.jpg", jpg[:4000])
    s = Settings.load()
    s.junk_folders, s.junk_kinds = [str(d)], ["wrong_ext", "broken_image"]
    said = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: said.append(a[2]) or QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: said.append(a[2]))
    page = JunkPage(s)

    def wait(names):
        """목록이 이렇게 될 때까지 (스레드가 끝난 뒤 화면이 받는 데 조금 걸린다)."""
        loop = QEventLoop()
        t = QTimer()
        t.timeout.connect(lambda: page.is_busy() or page.result is None or [i.name for i in page.result.items] != names or loop.quit())
        t.start(50)
        QTimer.singleShot(15000, loop.quit)
        loop.exec()

    assert page.k_ext.isChecked() and page.k_image.isChecked() and not page.k_archive.isChecked()
    page.start()
    wait(["이름만.png", "잘림.jpg"])
    assert [i.name for i in page._checked()] == ["이름만.png"]
    assert page.btn_fix.isEnabled() and not page.btn_run.isEnabled(), "고칠 것만 골랐으면 [지우기]는 꺼 둔다"
    page._check("all")
    assert page.btn_fix.isEnabled() and page.btn_run.isEnabled() and "(1)" in page.btn_run.text()
    page._confirm_and_fix()
    wait(["잘림.jpg"])
    assert (d / "이름만.jpg").exists() and "이름만.jpg" in said[0] and "1개의 확장자를 고쳤어요" in said[1]
    assert [i.name for i in page.result.items] == ["잘림.jpg"], "고친 뒤 다시 찾는다"
    page._check("all")
    page._confirm_and_run()
    wait([])
    assert os.listdir(d) == ["이름만.jpg"]
    page.stop()
    page.deleteLater()


def test_games_come_from_the_known_list(monkeypatch):
    from bangju.engine.menu.junk import options_of
    from bangju.settings import Settings

    monkeypatch.setattr(gamecache, "folders", lambda: ["X"])
    assert options_of(Settings(), ["a"], {"zero"}, 3).games == ["X"]
