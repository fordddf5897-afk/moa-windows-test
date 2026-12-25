"""1.1.12: 소리 정밀 검사 고치기 — 긴 VBR MP3, 혼자 남은 파일 지키기, 켜고 끄기, 고른 줄만 정밀 검사."""

import os
import shutil
import subprocess
import time

import pytest

from bangju.core import audiofine
from test_1111 import _ff, _make_sources  # noqa: E402 - 같은 폴더의 시험 도구

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg 없음")


def _dur(p):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                         capture_output=True, text=True).stdout
    return float(out.strip() or 0)


@needs_ffmpeg
def test_vbr_mp3_without_header_matches(tmp_path, monkeypatch):
    """VBR MP3는 건너뛰어 읽으면(-ss) 자리가 밀려 '다름'이 됐다 (1.1.11: 긴 곡이 목록에서 사라짐).
    1.1.12는 처음부터 이어서 풀어 그리므로, 길이 정보 머리가 없는 VBR MP3도 같은 녹음으로 본다."""
    monkeypatch.setattr(audiofine, "CHUNK", 15.0)  # 여러 조각으로 나눠 그리는 길도 지나게
    base, se = _make_sources(str(tmp_path), secs=60)
    vbr = str(tmp_path / "vbr.mp3")
    noxing = str(tmp_path / "noxing.mp3")
    _ff("-i", base, "-c:a", "libmp3lame", "-q:a", "4", vbr)
    _ff("-i", base, "-c:a", "libmp3lame", "-q:a", "4", "-write_xing", "0", noxing)
    sp = audiofine.spectrum(noxing)
    assert abs(sp.cols - 60 * audiofine.COLS) <= 3  # 길이 정보가 틀려도 실제로 푼 길이만큼
    for p in (vbr, noxing):
        r = audiofine.compare_files(base, 60, p, _dur(p))
        assert r.verdict == "same", (p, r)
    # 머리 없는 MP3는 앞에 인코더 지연(1105샘플 = 0.025초)이 붙는다 → 0.001초 단위로 맞춘다
    assert abs(audiofine.align(base, noxing, 60, _dur(noxing)) - 0.025) <= 0.003
    se_mp3 = str(tmp_path / "se.mp3")
    _ff("-i", se, "-c:a", "libmp3lame", "-q:a", "4", "-write_xing", "0", se_mp3)
    r = audiofine.compare_files(base, 60, se_mp3, _dur(se_mp3))
    assert r.verdict == "partial" and len(r.regions) >= 4


@needs_ffmpeg
def test_first_stage_groups_vbr_mp3_without_header(tmp_path):
    """길이 머리 없는 VBR MP3: 길이를 프레임을 세어 재고, 지문은 건너뛰지 않고 만들어서 원본과 묶인다."""
    from bangju.core import audiocheck

    src = tmp_path / "_src"
    src.mkdir()
    base, _se = _make_sources(str(src), secs=200)
    d = tmp_path / "소리"
    d.mkdir()
    shutil.copy(base, d / "원본.wav")
    _ff("-i", base, "-c:a", "libmp3lame", "-q:a", "4", str(d / "머리있음.mp3"))
    _ff("-i", base, "-c:a", "libmp3lame", "-q:a", "4", "-write_xing", "0", str(d / "머리없음.mp3"))
    _ff("-i", base, "-c:a", "libmp3lame", "-b:a", "128k", "-write_xing", "0", str(d / "고정.mp3"))
    assert audiocheck.mp3_vbr_without_header(str(d / "머리없음.mp3"))
    assert not audiocheck.mp3_vbr_without_header(str(d / "머리있음.mp3"))
    assert not audiocheck.mp3_vbr_without_header(str(d / "고정.mp3"))  # 고정 비트레이트는 건너뛰어도 맞다
    assert not audiocheck.mp3_vbr_without_header(str(d / "원본.wav"))
    assert abs(audiocheck.probe_audio(str(d / "머리없음.mp3")).duration - 200) < 0.2
    _old(d)
    groups = _groups(d, threshold=0.9)
    assert [sorted(os.path.basename(f.path) for f in g.files) for g in groups] == [
        ["고정.mp3", "머리없음.mp3", "머리있음.mp3", "원본.wav"]]


def test_feature_cache_rereads_mp3_once(tmp_path):
    from bangju.core import similar
    from bangju.core.scanner import FileEntry

    db = str(tmp_path / "cache.db")
    c = similar.FeatureCache(db)
    mp3 = FileEntry(str(tmp_path / "a.mp3"), 10, 1.0, 1.0, "audio")
    wav = FileEntry(str(tmp_path / "a.wav"), 10, 1.0, 1.0, "audio")
    for e in (mp3, wav):
        c.put(e, similar.MediaFeatures("audio", 0, 0, 60.0, 128000, [1, 2, 3, 4, 5]), True)
    c.commit()
    c.conn.execute("DELETE FROM feature_meta")  # 1.1.11 때 만든 cache.db처럼
    c.conn.commit()
    c.conn.close()
    c = similar.FeatureCache(db)
    assert c.get(mp3)[0] is None and c.get(wav)[0] is not None  # MP3만 한 번 다시 읽는다
    c.put(mp3, similar.MediaFeatures("audio", 0, 0, 60.0, 128000, [1, 2, 3, 4, 5]), True)
    c.commit()
    c.conn.close()
    c = similar.FeatureCache(db)
    assert c.get(mp3)[0] is not None  # 두 번째부터는 그대로
    c.conn.close()


def _groups(d, kinds=("audio",), threshold=0.8):
    from bangju.core import dupes, scanner, similar

    entries = scanner.collect_files(scanner.ScanOptions(roots=[str(d)], kinds=set(kinds), min_size=1))[0]
    res = dupes.find_exact_duplicates(entries, None)
    feats, _ = similar.compute_features(similar.representatives(res.groups, entries), None, 2)
    return similar.build_groups(res.groups, entries, feats, threshold)


def _old(d):
    old = 1_600_000_000
    for f in d.iterdir():
        os.utime(f, (old, old))


@needs_ffmpeg
def test_lone_version_stays_in_list(tmp_path):
    """같은 녹음 둘(WAV·MP3) + 효과음 판 하나 → 효과음 판은 빠지지 않고 '주의'로 같은 묶음에 남는다."""
    from bangju.core import audiocheck, explain

    src = tmp_path / "_src"
    src.mkdir()
    base, se = _make_sources(str(src))
    d = tmp_path / "소리"
    d.mkdir()
    _ff("-i", base, "-c:a", "pcm_s16le", str(d / "원본.wav"))
    _ff("-i", base, "-c:a", "libmp3lame", "-b:a", "128k", str(d / "원본.mp3"))
    _ff("-i", se, "-c:a", "libmp3lame", "-b:a", "128k", str(d / "효과음판.mp3"))
    _old(d)
    groups = _groups(d)
    assert len(groups) == 1 and len(groups[0].files) == 3
    groups, split = audiofine.refine_groups(groups, audiofine.Comparer(), [], 2)
    assert split == 0 and len(groups) == 1
    g = groups[0]
    by = {os.path.basename(f.path): f for f in g.files}
    assert sorted(by) == ["원본.mp3", "원본.wav", "효과음판.mp3"]
    assert g.files[g.keeper] is by["원본.wav"] and g.fine_checked
    assert g.fine[by["효과음판.mp3"].path].verdict in ("partial", "diff")
    assert audiocheck.relation_for(g, by["효과음판.mp3"].path).caution
    kb = explain.Knowledge.load()
    assert explain.assess(by["효과음판.mp3"], g, False, kb, 7).level == "caution"
    assert explain.assess(by["원본.mp3"], g, False, kb, 7).level == "safe"


@needs_ffmpeg
def test_all_different_group_is_kept(tmp_path):
    """둘이 서로 다른 녹음이면 묶음을 지우지 않고 그대로 둔 채 '주의'로 표시한다 (1.1.11: 묶음이 통째로 사라짐)."""
    from bangju.core import explain

    src = tmp_path / "_src"
    src.mkdir()
    base, se = _make_sources(str(src))
    d = tmp_path / "소리"
    d.mkdir()
    _ff("-i", base, "-c:a", "pcm_s16le", str(d / "원본.wav"))
    _ff("-i", se, "-c:a", "pcm_s16le", str(d / "효과음판.wav"))
    _old(d)
    groups = _groups(d)
    assert len(groups) == 1 and len(groups[0].files) == 2
    groups, split = audiofine.refine_groups(groups, audiofine.Comparer(), [], 2)
    assert split == 0 and len(groups) == 1 and len(groups[0].files) == 2 and groups[0].fine_checked
    g = groups[0]
    other = next(f for i, f in enumerate(g.files) if i != g.keeper)
    assert g.fine[other.path].verdict in ("partial", "diff")
    assert explain.assess(other, g, False, explain.Knowledge.load(), 7).level == "caution"


def test_can_refine():
    from bangju.core.dupes import DuplicateGroup
    from bangju.core.scanner import FileEntry

    def fe(name, kind):
        return FileEntry(path="/x/" + name, size=10, mtime=0, ctime=0, kind=kind)

    assert audiofine.can_refine(DuplicateGroup(1, 10, "", [fe("a.mp3", "audio"), fe("b.mp3", "audio")], kind="similar"))
    assert audiofine.can_refine(DuplicateGroup(1, 10, "", [fe("a.mp4", "video"), fe("b.mp4", "video")], kind="similar"))
    assert not audiofine.can_refine(DuplicateGroup(1, 10, "", [fe("a.jpg", "image"), fe("b.jpg", "image")],
                                                   kind="similar"))
    assert not audiofine.can_refine(DuplicateGroup(1, 10, "", [fe("a.mp3", "audio"), fe("b.mp3", "audio")]))


# ---------- 화면: 켜고 끄기 · 여러 줄 고르기 · 고른 줄 정밀 검사 ----------
def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _wait(app, cond, secs=300):
    t = time.perf_counter()
    while time.perf_counter() - t < secs:
        app.processEvents()
        if cond():
            for _ in range(10):
                app.processEvents()
            return True
        time.sleep(0.02)
    return False


def _names(dup):
    return sorted(sorted(os.path.basename(f.path) for f in g.files) for g in dup.groups)


@needs_ffmpeg
def test_fine_option_and_check_selected(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    app = _app()
    from PySide6.QtCore import Qt

    from bangju.ui.main_window import MainWindow

    src = tmp_path / "_src"
    src.mkdir()
    base, se = _make_sources(str(src))
    d = tmp_path / "소리"
    d.mkdir()
    for name, s in (("SE없음", base), ("SE있음", se)):
        _ff("-i", s, "-c:a", "pcm_s16le", str(d / f"{name}.wav"))
        _ff("-i", s, "-c:a", "libmp3lame", "-b:a", "128k", str(d / f"{name}.mp3"))
    _old(d)
    win = MainWindow()
    win.resize(1280, 760)
    win.show()
    try:
        dup = win.dup
        win.show_page(dup)
        dup.add_folders([str(d)])
        dup.kind.setCurrentIndex(dup.kind.findData("all"))
        dup.compare.setCurrentIndex(dup.compare.findData("similar"))
        dup.threshold.setValue(80)  # 지문 비교만으로는 효과음 판도 같이 묶이게
        dup.min_size.setValue(0)
        dup.audio.setChecked(True)
        assert not dup.fine_audio.isChecked()  # 기본 꺼짐
        assert dup.fine_audio.isEnabled()
        dup.audio.setChecked(False)
        assert not dup.fine_audio.isEnabled()  # '소리도 비교'를 끄면 같이 못 씀
        dup.audio.setChecked(True)

        # 1) 꺼 두고 검사: 빠르게, 넷이 한 묶음 (정밀 검사 안 함)
        dup.start_scan()
        assert _wait(app, lambda: not dup.is_busy() and dup._scan is None)
        assert _names(dup) == [["SE없음.mp3", "SE없음.wav", "SE있음.mp3", "SE있음.wav"]]
        assert not dup.groups[0].fine_checked
        dup.view_filter.setCurrentIndex(dup.view_filter.findData("unfine"))
        assert not dup.tree.topLevelItem(0).isHidden()
        dup.view_filter.setCurrentIndex(dup.view_filter.findData("k:image"))
        assert dup.tree.topLevelItem(0).isHidden()
        dup.view_filter.setCurrentIndex(dup.view_filter.findData("k:audio"))
        assert not dup.tree.topLevelItem(0).isHidden()

        # 2) 여러 줄 고르기: 보이는 줄만 (Ctrl+A와 같은 일)
        dup.view_filter.setCurrentIndex(dup.view_filter.findData("all"))
        dup.pick_visible()
        assert len(dup.tree.selectedItems()) == 5  # 묶음 머리 줄 + 파일 넷
        assert [g.gid for g in dup.picked_groups()] == [dup.groups[0].gid]
        gi = dup.tree.topLevelItem(0)
        dup.tree.clearSelection()
        gi.child(1).setSelected(True)
        gi.child(2).setSelected(True)
        assert len(dup.tree.selectedItems()) == 2  # 하나씩만 고르던 1.1.11과 달리 여러 줄

        # 3) 고른 줄 정밀 검사 → 그 묶음만 같은 녹음끼리 나뉜다
        dup.fine_check_selected()
        assert dup._fine is not None
        assert _wait(app, lambda: not dup.is_busy() and dup._fine is None)
        assert _names(dup) == [["SE없음.mp3", "SE없음.wav"], ["SE있음.mp3", "SE있음.wav"]], dup.status.text()
        assert all(g.fine_checked for g in dup.groups)
        assert "정밀 검사" in dup.status.text()
        dup.view_filter.setCurrentIndex(dup.view_filter.findData("unfine"))
        assert all(dup.tree.topLevelItem(i).isHidden() for i in range(dup.tree.topLevelItemCount()))
        dup.view_filter.setCurrentIndex(dup.view_filter.findData("all"))
        for i in range(dup.tree.topLevelItemCount()):  # MP3는 각자 묶음에서 '안전'이라 체크
            gi = dup.tree.topLevelItem(i)
            for j in range(gi.childCount()):
                it = gi.child(j)
                if it.text(0).endswith(".mp3"):
                    assert it.checkState(0) == Qt.CheckState.Checked

        # 4) 기준을 바꿔 다시 묶어도 잰 결과로 그대로 나눈다
        dup.threshold.setValue(79)
        dup._regroup()
        assert _names(dup) == [["SE없음.mp3", "SE없음.wav"], ["SE있음.mp3", "SE있음.wav"]]

        # 5) 꺼 둔 채 다시 검사해도 저장해 둔 결과(cache.db)를 쓴다
        dup.start_scan()
        assert _wait(app, lambda: not dup.is_busy() and dup._scan is None)
        assert _names(dup) == [["SE없음.mp3", "SE없음.wav"], ["SE있음.mp3", "SE있음.wav"]]
    finally:
        win.close()
