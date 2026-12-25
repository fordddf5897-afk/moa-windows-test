"""1.2.0: 사진 — 비슷한 사진(시간 안 같은 장면), 실패 사진, 여행·날짜별(도시 이름), AI 그림(NAI·SD·ComfyUI)."""

import gzip
import json
import os
import random
import time

from PIL import Image, ImageFilter, PngImagePlugin

from bangju.core import aiimage, photos, trips


def _scene(seed: int, size=(400, 300)) -> Image.Image:
    rnd = random.Random(seed)
    im = Image.new("L", (40, 30))
    im.putdata([rnd.randrange(256) for _ in range(40 * 30)])
    return im.resize(size, Image.Resampling.NEAREST).convert("RGB")


def _gps(v: float):
    d = int(v)
    m = int((v - d) * 60)
    s = round(((v - d) * 60 - m) * 60, 2)
    return (float(d), float(m), s)


def _save(path, im, when: str | None, model="iPhone 15", gps=None, blur=0):
    if blur:
        im = im.filter(ImageFilter.GaussianBlur(blur))
    ex = Image.Exif()
    ex[0x010F] = "Apple"
    ex[0x0110] = model
    if when:
        sub = ex.get_ifd(0x8769)
        sub[0x9003] = when
        sub[0x9011] = "+09:00"
    if gps:
        g = ex.get_ifd(0x8825)
        g[1], g[2], g[3], g[4] = "N", _gps(gps[0]), "E", _gps(gps[1])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    im.save(path, exif=ex, quality=92)


SEOUL, OSAKA, KYOTO = (37.5665, 126.978), (34.6687, 135.5013), (35.0116, 135.7681)


# ---------- AI 그림 만들기 (NAI·SD·ComfyUI가 남기는 꼴 그대로) ----------
def _stealth(img: Image.Image, payload: bytes, magic=b"stealth_pngcomp") -> Image.Image:
    img = img.convert("RGBA")
    data = magic + (len(payload) * 8).to_bytes(4, "big") + payload
    bits = [(b >> k) & 1 for b in data for k in range(7, -1, -1)]
    a = img.getchannel("A").transpose(Image.Transpose.TRANSPOSE)
    ab = bytearray(a.tobytes())
    for i, b in enumerate(bits):
        ab[i] = (ab[i] & 0xFE) | b
    img.putalpha(Image.frombytes("L", a.size, bytes(ab)).transpose(Image.Transpose.TRANSPOSE))
    return img


def _nai_texts(prompt: str, chars=(), seed=1):
    comment = {"prompt": prompt, "steps": 28, "scale": 5.0, "seed": seed, "sampler": "k_euler_ancestral",
               "uc": "lowres, bad anatomy",
               "v4_prompt": {"caption": {"base_caption": prompt,
                                         "char_captions": [{"char_caption": c, "centers": []} for c in chars]}},
               "v4_negative_prompt": {"caption": {"base_caption": "lowres, bad anatomy", "char_captions": []}}}
    return {"Title": "NovelAI generated image", "Description": prompt, "Software": "NovelAI",
            "Source": "NovelAI Diffusion V4.5 4BDE2A90", "Generation time": "3.2", "Comment": json.dumps(comment)}


def make_nai(path, prompt, chars=(), stealth=False, seed=1, color=(120, 140, 160)):
    texts = _nai_texts(prompt, chars, seed)
    base = Image.new("RGB", (416, 608), color)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if stealth:  # 글 조각 없이 알파에만
        _stealth(base, gzip.compress(json.dumps(texts).encode())).save(path)
        return
    pi = PngImagePlugin.PngInfo()
    for k, v in texts.items():
        pi.add_text(k, v)
    base.convert("RGBA").save(path, pnginfo=pi)


SD_PARAMS = ("masterpiece, best quality, 1girl, (artist:wlop:1.2), <lora:detail_tweaker:0.6>, smile\n"
             "Negative prompt: lowres, bad hands\n"
             "Steps: 25, Sampler: DPM++ 2M Karras, CFG scale: 7, Seed: 99, Size: 512x768, Model hash: abc123, "
             'Model: animagineXL, Lora hashes: "detail_tweaker: 1234abcd", Version: v1.9.4')


def make_sd(path, jpeg=False):
    im = Image.new("RGB", (256, 384), (90, 90, 90))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if jpeg:
        ex = im.getexif()
        ex.get_ifd(0x8769)[0x9286] = b"UNICODE\x00" + SD_PARAMS.encode("utf-16-be")
        im.save(path, exif=ex.tobytes())
        return
    pi = PngImagePlugin.PngInfo()
    pi.add_text("parameters", SD_PARAMS)
    im.save(path, pnginfo=pi)


def make_comfy(path):
    prompt = {"3": {"class_type": "KSampler", "inputs": {"seed": 777, "steps": 20, "cfg": 6.5, "sampler_name": "euler",
                                                          "positive": ["6", 0], "negative": ["7", 0], "model": ["10", 0]}},
              "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "illustrious\\noobaiXL.safetensors"}},
              "10": {"class_type": "LoraLoader", "inputs": {"lora_name": "style_x.safetensors", "model": ["4", 0]}},
              "6": {"class_type": "CLIPTextEncode", "inputs": {"text": ["12", 0], "clip": ["4", 1]}},
              "12": {"class_type": "PrimitiveString", "inputs": {"value": "1girl, artist:mika pikazo, cat ears, night city"}},
              "7": {"class_type": "CLIPTextEncode", "inputs": {"text": "worst quality, blurry", "clip": ["4", 1]}}}
    pi = PngImagePlugin.PngInfo()
    pi.add_text("prompt", json.dumps(prompt))
    pi.add_text("workflow", json.dumps({"nodes": []}))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.new("RGB", (320, 320), (30, 60, 90)).save(path, pnginfo=pi)


# ---------- AI 정보 ----------
def test_read_nai_text_and_stealth(tmp_path):
    p1, p2 = str(tmp_path / "a.png"), str(tmp_path / "b.png")
    prompt = "1girl, {artist:wlop}, [[artist:ask \\(askzy\\)]], 1.2::smile::, solo, best quality, very aesthetic"
    make_nai(p1, prompt, chars=["girl, blue hair"])
    make_nai(p2, prompt, chars=["girl, blue hair"], stealth=True)
    for p, src in ((p1, "PNG 글"), (p2, "숨은 정보")):
        a = aiimage.read_file(p)
        assert a.tool == "NovelAI" and a.model == "NovelAI Diffusion V4.5" and a.source == src
        assert a.artists == ["wlop", "ask (askzy)"]
        assert "smile" in a.tags and "blue hair" in a.tags and a.characters == ["girl, blue hair"]
        assert a.negative == "lowres, bad anatomy" and a.seed == "1" and a.steps == "28"
    assert "best quality" not in aiimage.content_tags(aiimage.read_file(p1).tags)


def test_read_sd_and_comfy(tmp_path):
    make_sd(str(tmp_path / "sd.png"))
    make_sd(str(tmp_path / "sd.jpg"), jpeg=True)
    make_comfy(str(tmp_path / "c.png"))
    for name, src in (("sd.png", "PNG 글"), ("sd.jpg", "EXIF")):
        a = aiimage.read_file(str(tmp_path / name))
        assert a.tool == "Stable Diffusion" and a.model == "animagineXL" and a.source == src
        assert a.artists == ["wlop"] and a.loras == ["detail_tweaker"] and a.negative == "lowres, bad hands"
        assert a.seed == "99" and a.sampler == "DPM++ 2M Karras" and a.cfg == "7"
    c = aiimage.read_file(str(tmp_path / "c.png"))
    assert c.tool == "ComfyUI" and c.model == "noobaiXL" and c.artists == ["mika pikazo"]
    assert c.prompt == "1girl, artist:mika pikazo, cat ears, night city" and c.negative == "worst quality, blurry"
    assert c.loras == ["style_x"] and c.seed == "777"
    plain = tmp_path / "plain.png"
    Image.new("RGB", (64, 64)).save(plain)
    assert aiimage.read_file(str(plain)) is None  # 정보가 없으면 '모름'


def _png_with_chunk(path, kind: bytes, data: bytes):
    import struct
    import zlib

    Image.new("RGB", (64, 64), (10, 20, 30)).save(path)
    raw = open(path, "rb").read()
    i = raw.index(b"IDAT") - 4
    chunk = struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    open(path, "wb").write(raw[:i] + chunk + raw[i:])


def test_read_c2pa_and_xmp(tmp_path):
    p = str(tmp_path / "chatgpt.png")
    _png_with_chunk(p, b"caBX", b"\x00\x00\x00\x20jumb\x00\x00c2pa claim_generator ChatGPT"
                    b" digitalSourceType trainedAlgorithmicMedia")
    a = aiimage.read_file(p)
    assert a and a.tool == "ChatGPT" and a.source == "C2PA"
    j = str(tmp_path / "x.jpg")
    xmp = (b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
           b'<rdf:Description Iptc4xmpExt:DigitalSourceType='
           b'"http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia"/></rdf:RDF></x:xmpmeta>')
    Image.new("RGB", (64, 64)).save(j, xmp=xmp)
    a = aiimage.read_file(j)
    assert a and a.tool == "AI" and a.source == "XMP"
    q = str(tmp_path / "plain.png")
    _png_with_chunk(q, b"tIME", b"\x07\xe8\x05\x03\x0e\x16\x0a")
    assert aiimage.read_file(q) is None


def test_split_prompt_weights():
    tags, loras = aiimage.split_prompt("{{artist:a_b}}, [blush], (smile:1.3), 0.8::sad::, hatsune miku \\(cosplay\\),"
                                       " <lora:x:0.5> BREAK 1girl")
    assert tags == ["artist:a b", "blush", "smile", "sad", "hatsune miku (cosplay)", "1girl"] and loras == ["x"]


def test_cluster_artists_and_prompts():
    sets = [frozenset(x) for x in (
        {"wlop", "ask"}, {"wlop", "ask"}, {"wlop"}, {"mika pikazo"}, {"mika pikazo", "redjuice"}, {"zzz"}, set())]
    groups = aiimage.cluster(sets, 0.5)
    got = sorted(sorted(g.members) for g in groups)
    assert got == [[0, 1, 2], [3, 4], [5]]  # 빈 묶음(6)은 빠짐
    # 대표와만 견주므로 줄줄이 이어 붙지 않는다: {a,b} ~ {b,c} ~ {c,d}
    chain = [frozenset({"a", "b"}), frozenset({"a", "b"}), frozenset({"b", "c"}), frozenset({"c", "d"})]
    assert len(aiimage.cluster(chain, 0.3)) == 2


# ---------- 사진 ----------
def _make_library(root):
    a, b = _scene(1), _scene(2)
    home = root / "휴대폰"
    _save(str(home / "IMG_100.jpg"), _scene(10), "2024:04:20 10:00:00", gps=SEOUL)
    _save(str(home / "IMG_101.jpg"), _scene(11), "2024:04:21 10:00:00", gps=SEOUL)
    # 오사카·교토 여행 (5/3~5/5): 같은 장면 A를 3분 사이에 두 번 (사이에 다른 사진 B)
    _save(str(home / "IMG_200.jpg"), a, "2024:05:03 14:00:00", gps=OSAKA, blur=1.6)
    _save(str(home / "IMG_201.jpg"), b, "2024:05:03 14:01:00", gps=OSAKA)
    _save(str(home / "IMG_202.jpg"), a, "2024:05:03 14:03:00", gps=OSAKA)
    _save(str(home / "IMG_203.jpg"), _scene(3), "2024:05:04 11:00:00", gps=KYOTO)
    _save(str(home / "IMG_204.jpg"), _scene(4), "2024:05:05 18:00:00", gps=OSAKA)
    # 실패 사진
    _save(str(home / "IMG_300.jpg"), Image.new("RGB", (400, 300), (6, 6, 8)), "2024:05:10 21:00:00", gps=SEOUL)
    _save(str(home / "IMG_301.jpg"), _scene(5, (800, 600)), "2024:05:10 21:01:00", gps=SEOUL, blur=4)
    _save(str(home / "IMG_302.jpg"), Image.new("RGB", (400, 300), (128, 120, 110)), "2024:05:10 21:02:00")
    # EXIF 날짜 없는 사진 (이름으로 짐작)
    _scene(6).save(str(home / "KakaoTalk_20240504_120000123.jpg"))
    ai = root / "AI"
    make_nai(str(ai / "nai1.png"), "1girl, artist:wlop, artist:ask, smile, best quality", seed=1)
    make_nai(str(ai / "nai2.png"), "1girl, artist:wlop, artist:ask, crying, best quality", seed=2, stealth=True,
             color=(200, 100, 100))
    make_sd(str(ai / "sd.png"))
    make_comfy(str(ai / "comfy.png"))
    old = time.time() - 30 * 86400
    for d, _ds, fs in os.walk(root):
        for f in fs:
            os.utime(os.path.join(d, f), (old, old))


def test_similar_fail_trips_and_export(tmp_path):
    root = tmp_path / "사진"
    _make_library(root)
    res = photos.scan(str(root))
    assert not res.errors
    by = {p.name: p for p in res.photos}
    assert by["nai2.png"].ai["tool"] == "NovelAI" and by["IMG_200.jpg"].ai is None
    assert by["KakaoTalk_20240504_120000123.jpg"].name_date == "2024-05-04T12:00:00"
    # 비슷한 사진: 사이에 다른 사진이 있어도 3분 안의 같은 장면
    sim = photos.find_similar(res.photos, 300, 0.8)
    assert [[p.name for p in b.photos] for b in sim] == [["IMG_200.jpg", "IMG_202.jpg"]]
    assert sim[0].photos[sim[0].best].name == "IMG_202.jpg"  # 흐리게 한 것은 남기지 않음
    assert photos.find_similar(res.photos, 30, 0.8) == []  # 30초 안이면 안 묶임
    # 실패 사진
    fails = {p.name: [r for r, _c in photos.failure(p)] for p in res.photos if photos.failure(p)}
    assert fails["IMG_300.jpg"] == ["거의 한 색"] or "거의 검정" in fails["IMG_300.jpg"]
    assert "흐림·흔들림" in fails["IMG_301.jpg"]
    assert fails["IMG_302.jpg"] == ["거의 한 색"]
    assert "nai1.png" not in fails and "IMG_202.jpg" not in fails
    # 여행·날짜별
    res.where = trips.locate(res.photos)
    assert res.where[by["IMG_203.jpg"].path][:2] == ("교토", "JP")
    tl, meta = trips.make_trips(res.photos, 24, {}, res.where)
    assert meta["home"] == ("서울", "KR")
    away = [t for t in tl if t.away]
    assert len(away) == 1 and away[0].name == "2024-05-03~05 오사카(일본)·교토(일본)"
    assert "KakaoTalk_20240504_120000123.jpg" in [p.name for p in away[0].photos]  # 이름 날짜로 들어감
    # 사진기 시계 맞추기: 이 기종을 하루 앞으로 → 4/20·4/21 서울 사진이 4/21·4/22로
    tl2, _m = trips.make_trips(res.photos, 24, {"apple iphone 15": 24 * 60}, res.where)
    assert tl2[0].start.day == 21
    # 내보내기 (필드만 더함, version 1 그대로)
    out = tmp_path / "bangju-photos.json"
    photos.export_json(str(out), res, sim, tl, {}, res.where)
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["version"] == 1 and any(t["away"] for t in data["trips"])
    rows = {r["file"].split("/")[-1]: r for r in data["photos"]}
    assert rows["IMG_203.jpg"]["place"] == "교토" and rows["IMG_203.jpg"]["trip"] == away[0].id
    assert rows["KakaoTalk_20240504_120000123.jpg"]["taken_source"] == "name"
    assert rows["IMG_302.jpg"]["fail"] and rows["nai1.png"]["ai"] == "NovelAI"


def test_name_dates():
    cases = {"IMG_20240503_142210.jpg": "2024-05-03T14:22:10", "KakaoTalk_20240503_142210123.jpg": "2024-05-03T14:22:10",
             "Screenshot_2024-05-03-14-22-10-123_com.app.png": "2024-05-03T14:22:10",
             "photo_2024-05-03.jpg": "2024-05-03T00:00:00", "IMG_1234.JPG": "", "a20241399.jpg": ""}
    for name, want in cases.items():
        assert photos.date_from_name(name) == want, name


def test_places():
    pl = trips.Places.get()
    assert pl.nearest(37.4979, 127.0276)[:2] == ("서울", "KR")  # 강남도 '서울'
    assert pl.nearest(33.2541, 126.56)[:2] == ("서귀포", "KR")
    assert pl.nearest(0.0, -160.0) is None  # 바다 한가운데


# ---------- 화면 ----------
def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _wait(app, cond, secs=60):
    t = time.perf_counter()
    while time.perf_counter() - t < secs:
        app.processEvents()
        if cond():
            for _ in range(5):
                app.processEvents()
            return True
        time.sleep(0.02)
    return False


def test_photos_tab_modes_and_collect(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    app = _app()
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    from bangju.settings import Settings
    from bangju.ui.photos_tab import PhotosTab

    root = tmp_path / "사진"
    _make_library(root)
    s = Settings.load()
    tab = PhotosTab(s)
    tab.resize(1100, 800)
    tab.show()
    try:
        tab.root_edit.setText(str(root))
        tab.start()
        assert _wait(app, lambda: tab.result is not None and not tab.is_busy())

        def titles():
            return [tab.tree.topLevelItem(i).text(0) for i in range(tab.tree.topLevelItemCount())]

        tab.mode.setCurrentIndex(tab.mode.findData("similar"))
        assert len(titles()) == 1 and "2장" in titles()[0]
        tab.mode.setCurrentIndex(tab.mode.findData("fail"))
        assert any(t.startswith("거의 한 색") for t in titles()) and any(t.startswith("흐림") for t in titles())
        tab.mode.setCurrentIndex(tab.mode.findData("trips"))
        assert any("오사카(일본)·교토(일본)" in t and t.startswith("✈") for t in titles())
        tab.trips_only.setChecked(True)
        tab._regroup()
        assert len(titles()) == 1
        tab.mode.setCurrentIndex(tab.mode.findData("ai"))
        tab.ai_by.setCurrentIndex(tab.ai_by.findData("artist"))
        tab.ai_sim.setValue(50)
        tab._regroup()
        assert any(t.startswith("작가: wlop, ask") and "3장" in t for t in titles()), titles()
        # 자세히: AI 프롬프트
        gi = tab.tree.topLevelItem(0)
        tab.tree.setCurrentItem(gi.child(0))
        assert "프롬프트" in tab.details.toPlainText() and "작가" in tab.details.toPlainText()
        # 묶음을 체크하고 폴더로 모으기 (기록으로 되돌릴 수 있는 옮기기)
        gi.setCheckState(0, Qt.CheckState.Checked)
        assert len(tab._checked()) == 3 and tab.btn_folders.isEnabled()
        dest = tmp_path / "모음"
        dest.mkdir()
        monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: str(dest)))
        monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))
        tab._confirm_and_collect()
        assert _wait(app, lambda: tab._move is not None and not tab._move.isRunning() and not tab.is_busy())
        moved = sorted(os.listdir(dest / "작가 wlop, ask"))
        assert moved == ["nai1.png", "nai2.png", "sd.png"]
        from bangju.ui.workers import open_journal

        j = open_journal(s)
        try:
            b = j.batches()[0]
            assert b.kind == "photos_collect"
            j.restore_batch(b.id)
        finally:
            j.close()
        assert os.path.exists(root / "AI" / "nai1.png") and not os.listdir(dest)
    finally:
        tab.stop()
        tab.close()
