"""1.2.1: 'artist:' 없이 쓴 작가 알아보기(배움·단부루·직접), 그림체(작가+LoRA)·캐릭터·작품 묶기, 그림 속 글(text:), NAI V5 키."""

import json
import os
import time

from PIL import Image, PngImagePlugin

from bangju.core import aiimage
from test_120 import _app, _wait, make_nai  # noqa: E402 - 같은 폴더의 시험 도구


def test_split_texts():
    rest, texts = aiimage.split_texts("1girl, smile, text: (Hello, world!), speech bubble")
    assert texts == ["Hello, world!"] and "speech bubble" in rest and "Hello" not in rest
    assert aiimage.split_texts("1girl, Text: こんにちは、世界")[1] == ["こんにちは、世界"]
    assert aiimage.split_texts("{text: (a (b) c)}, 1girl")[1] == ["a (b) c"]
    tags, _ = aiimage.split_prompt("1girl, text: (Hi, there), artist:wlop")
    assert tags == ["1girl", "artist:wlop"]  # 그림 속 글은 태그가 아님


def test_analyze_artists_characters_series():
    info = aiimage.AiInfo("NovelAI", prompt="1girl, wlop, ningen_mame, garnet, hatsune miku, vocaloid, "
                                            "by mika pikazo, zzzart, wang ling, text: (안녕), <lora:abc:0.5>")
    t = aiimage.analyze(info, learned={"zzzart"})
    assert t.artists == ["wlop", "ningen mame", "mika pikazo", "zzzart"]  # garnet은 흔한 낱말이라 앞말 없이는 아님
    assert t.artist_src == {"wlop": "단부루", "ningen mame": "단부루", "mika pikazo": "by", "zzzart": "배움"}
    assert t.characters == ["hatsune miku"] and t.series == ["vocaloid"]
    assert t.loras == ["abc"] and t.texts == ["안녕"]
    t2 = aiimage.analyze(aiimage.AiInfo("NovelAI", prompt="artist:garnet, wlop, smile"), add={"smile"}, remove={"wlop"})
    assert t2.artists == ["garnet", "smile"] and t2.artist_src["smile"] == "직접"
    assert aiimage.prefixed_artists(aiimage.AiInfo("NovelAI", prompt="artist:wang_ling, x")) == ["wlop"]  # 다른 이름


def test_nai_v5_style_keys(tmp_path):
    """V5가 v5_prompt 같은 새 키를 쓰더라도 가장 새 버전 키를 읽는다."""
    comment = {"prompt": "old", "uc": "x", "v4_prompt": {"caption": {"base_caption": "v4 prompt", "char_captions": []}},
               "v5_prompt": {"caption": {"base_caption": "1girl, artist:wlop, text: (안녕)",
                                         "char_captions": [{"char_caption": "girl, red hair"}]}},
               "v5_negative_prompt": {"caption": {"base_caption": "lowres"}}}
    pi = PngImagePlugin.PngInfo()
    for k, v in {"Software": "NovelAI", "Source": "NovelAI Diffusion V5 Full 1A2B3C4D",
                 "Comment": json.dumps(comment)}.items():
        pi.add_text(k, v)
    p = str(tmp_path / "v5.png")
    Image.new("RGB", (64, 64)).save(p, pnginfo=pi)
    a = aiimage.read_file(p)
    assert a.model == "NovelAI Diffusion V5 Full" and a.prompt.startswith("1girl, artist:wlop")
    assert a.negative == "lowres" and a.characters == ["girl, red hair"]
    assert aiimage.analyze(a).texts == ["안녕"]


def test_photos_tab_style_and_fix(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    app = _app()
    from bangju.settings import Settings
    from bangju.ui import photos_tab as PT

    d = tmp_path / "AI"
    # 한 장은 artist:로, 다른 두 장은 앞말 없이 (하나는 단부루 작가, 하나는 내가 쓴 이름)
    make_nai(str(d / "a.png"), "1girl, artist:myartist, wlop, hatsune miku, vocaloid", seed=1)
    make_nai(str(d / "b.png"), "1girl, myartist, wlop, hatsune miku, smile", seed=2, color=(10, 200, 10))
    make_nai(str(d / "c.png"), "1girl, wlop, <lora:inkstyle:0.7>, kagamine rin, vocaloid", seed=3, color=(200, 10, 10))
    old = time.time() - 86400
    for f in os.listdir(d):
        os.utime(d / f, (old, old))
    s = Settings.load()
    tab = PT.PhotosTab(s)
    tab.show()
    try:
        tab.root_edit.setText(str(d))
        tab.start()
        assert _wait(app, lambda: tab.result is not None and not tab.is_busy())
        tab.mode.setCurrentIndex(tab.mode.findData("ai"))
        tab.ai_sim.setValue(50)

        def titles(by):
            tab.ai_by.setCurrentIndex(tab.ai_by.findData(by))
            tab._regroup()
            return sorted(tab.tree.topLevelItem(i).text(0).split(" · ")[0] for i in range(tab.tree.topLevelItemCount()))

        assert titles("artist") == ["작가: wlop, myartist"]  # b의 myartist는 a에서 배움, c(wlop만)도 같은 묶음
        assert "myartist" in s.ai_artist_learned
        tab.ai_singles.setChecked(True)
        assert titles("style") == ["그림체: LoRA inkstyle, wlop", "그림체: myartist, wlop"]
        assert titles("character") == ["캐릭터: hatsune miku", "캐릭터: kagamine rin"]
        assert titles("series") == ["작품 태그 없음", "작품: vocaloid"]
        # 작가 태그 고치기: c 그림에서 wlop을 작가에서 빼기 → 다른 그림에도
        tab.ai_by.setCurrentIndex(tab.ai_by.findData("artist"))
        tab._regroup()
        pc = next(p for p in tab.result.photos if p.name == "c.png")

        class FakeDialog:
            def __init__(self, t, parent=None):
                self.t = t

            def exec(self):
                return PT.QDialog.DialogCode.Accepted

            def result_marks(self):
                return [("wlop", False)]

        monkeypatch.setattr(PT, "ArtistDialog", FakeDialog)
        tab._fix_artists(pc)
        assert s.ai_artist_remove == ["wlop"]
        assert "wlop" not in tab.view.tagged[pc.path].artists
        assert "작가: myartist" in [tab.tree.topLevelItem(i).text(0).split(" · ")[0]
                                   for i in range(tab.tree.topLevelItemCount())]
        tab.tree.setCurrentItem(tab.tree.topLevelItem(0).child(0))
        assert "작가" in tab.details.toPlainText()
    finally:
        tab.stop()
        tab.close()
