"""1.1.1: 비슷한 소리 파일, 화면 폭(긴 글이 화면을 넓히지 않게), [기록] 키."""

import os
import shutil
import subprocess

import pytest

from bangju.core import dupes, explain, scanner, similar

needs_ffmpeg = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg 없음")


@needs_ffmpeg
def test_similar_sound_files(tmp_path):
    song = "0.3*sin(2*PI*(220+110*floor(mod(t*2,4)))*t)+0.2*sin(2*PI*(660+200*sin(2*PI*0.25*t))*t)*gt(mod(t,1.7),0.6)"
    other = "0.3*sin(2*PI*(330+90*floor(mod(t*3,5)))*t)*gt(mod(t,0.9),0.3)+0.1*sin(2*PI*1500*t)"
    wav = str(tmp_path / "곡.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"aevalsrc='{song}':s=44100:d=40", "-ac", "2",
                    wav], check=True)
    for name, args in (("곡_320.mp3", ["-c:a", "libmp3lame", "-b:a", "320k"]),
                       ("곡_128.mp3", ["-c:a", "libmp3lame", "-b:a", "128k"])):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", wav, *args, str(tmp_path / name)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"aevalsrc='{other}':s=44100:d=40",
                    "-ac", "2", "-c:a", "libmp3lame", "-b:a", "320k", str(tmp_path / "다른곡.mp3")], check=True)
    entries = scanner.collect_files(scanner.ScanOptions(roots=[str(tmp_path)], kinds={"audio"}, min_size=1))[0]
    res = dupes.find_exact_duplicates(entries, None)
    cache = similar.FeatureCache(str(tmp_path / "cache.db"))
    flags: dict = {}
    feats, _notes = similar.compute_features(similar.representatives(res.groups, entries), cache, 2, flags=flags)
    groups = similar.build_groups(res.groups, entries, feats, 0.90)
    assert len(groups) == 1
    g = groups[0]
    names = sorted(os.path.basename(f.path) for f in g.files)
    assert names == ["곡.wav", "곡_128.mp3", "곡_320.mp3"]
    assert os.path.basename(g.files[g.keeper].path) == "곡.wav"  # 무손실이 남는다
    assert "kbps" in feats[g.files[g.keeper].path].describe()
    kb = explain.Knowledge.load()
    mp3 = next(f for f in g.files if f.path.endswith("_320.mp3"))
    assert g.sims[mp3.path] >= 0.85
    why = explain.explain(mp3, g, False, explain.assess(mp3, g, False, kb, 0), "_정리대기").why
    assert "소리 파일" in why
    # 두 번째는 저장된 지문을 그대로 쓴다
    flags2: dict = {}
    similar.compute_features(similar.representatives(res.groups, entries), cache, 2, flags=flags2)
    cache.close()
    assert flags2["cached"]["audio_fp"] == 4 and flags2["cached"]["audio_probe"] == 4


def _window():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from bangju.ui.main_window import MainWindow

    win = MainWindow()
    win.resize(1130, 669)
    win.show()
    for _ in range(5):
        app.processEvents()
    return app, win


def test_long_texts_do_not_widen_pages(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    from PySide6.QtWidgets import QLabel

    app, win = _window()
    long_text = "가나다라마바사 아자차카타파하 " * 12 + r"C:\Users\user\Desktop\아주긴폴더\파일이름이아주긴영상_1080p.mp4"
    bounded = {"sel_label", "filter_info"}  # '고른 것: N개 · 크기'처럼 늘 짧은 글
    try:
        for page in win.pages:
            for name, obj in vars(page).items():
                if isinstance(obj, QLabel) and name not in bounded:
                    obj.setText(long_text)
            page.layout().invalidate()
            page.layout().activate()
            assert page.minimumSizeHint().width() <= 650, type(page).__name__
    finally:
        win.close()


def test_history_keys_without_shortcuts(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    app, win = _window()
    try:
        h = win.history
        win.show_page(h)
        app.processEvents()
        calls = []
        h._recycle_selected = lambda: calls.append("recycle")
        h._purge_selected = lambda: calls.append("purge")
        h.tree.setFocus()
        app.processEvents()
        QTest.keyClick(h.tree, Qt.Key.Key_Delete)
        QTest.keyClick(h.tree, Qt.Key.Key_Delete, Qt.KeyboardModifier.ShiftModifier)
        # 포커스가 왼쪽 메뉴에 있어도 [기록]이 보이면 받는다
        win.tabs.list.setFocus()
        app.processEvents()
        QTest.keyClick(win.tabs.list, Qt.Key.Key_Delete, Qt.KeyboardModifier.ShiftModifier)
        for _ in range(5):
            app.processEvents()
        assert calls == ["recycle", "purge", "purge"]
        # 다른 화면이 보이면 받지 않는다
        win.show_page(win.dup)
        app.processEvents()
        win.dup.tree.setFocus()
        QTest.keyClick(win.dup.tree, Qt.Key.Key_Delete)
        for _ in range(3):
            app.processEvents()
        assert calls == ["recycle", "purge", "purge"]
    finally:
        win.close()
