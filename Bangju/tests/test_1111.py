"""1.1.11: 소리 정밀 비교 — 효과음(SE)만 다른 판, 더빙이 다른 영상 가려내기."""

import os
import shutil
import subprocess

import pytest

from bangju.core import audiofine

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg 없음")

MUSIC = ("0.25*sin(2*PI*220*pow(2,mod(floor(t*2)*7,12)/12)*t)*exp(-3*mod(t,0.5))"
         "+0.2*sin(2*PI*110*pow(2,mod(floor(t/4)*5,12)/12)*t)+0.06*(random(0)*2-1)*exp(-30*mod(t,0.25))")
# 말소리 비슷한 것: 띄엄띄엄(0.77초마다 0.5초) 나오는 기본음 + 포먼트 두 개, 느린 떨림, 음절마다 높이가 바뀜
VOICE = ("0.3*gt(mod(t*1.3,1),0.35)*(sin(2*PI*(160+40*mod(floor(t*1.3),5))*t+2*sin(2*PI*5*t))"
         "+0.5*sin(2*PI*(600+150*mod(floor(t*1.3),3))*t+3*sin(2*PI*4*t))"
         "+0.3*sin(2*PI*(2100+200*mod(floor(t*1.3),4))*t+4*sin(2*PI*6*t)))")
SE = ("(lt(mod(t,7.3),0.4))*0.5*(random(0)*2-1)*exp(-6*mod(t,7.3))"
      "+(lt(mod(t+3,11.1),0.6))*0.4*sin(2*PI*(1500+2000*mod(t+3,11.1))*t)")


def _ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def _make_sources(d, secs=40):
    base = os.path.join(d, "_base.wav")
    se = os.path.join(d, "_se.wav")
    _ff("-f", "lavfi", "-i", f"aevalsrc='0.4*({MUSIC})+{VOICE}':s=44100:d={secs}", "-ac", "2", base)
    _ff("-f", "lavfi", "-i", f"aevalsrc='0.4*({MUSIC})+{VOICE}+{SE}':s=44100:d={secs}", "-ac", "2", se)
    return base, se


# ---------- 그림끼리 맞대기 (ffmpeg 없이) ----------
def _spec(cols, value=100, bump=None, shift=0):
    data = bytearray([value] * (audiofine.BANDS * cols))
    for c in range(cols):  # 시간에 따라 바뀌는 무늬 (정렬을 찾을 수 있게)
        v = (c * 37) % 90 + 60
        for r in range(audiofine.BANDS):
            data[r * cols + c] = max(0, min(255, v + (r % 5) * 3 + shift))
    if bump:
        a, b = bump
        for c in range(a, b):
            for r in range(0, audiofine.BANDS, 2):
                data[r * cols + c] = 250
    return audiofine.Spectrum(cols, bytes(data))


def test_compare_same_level_shift_and_lag():
    a = _spec(800)
    assert audiofine.compare(a, _spec(800)).verdict == "same"
    r = audiofine.compare(a, _spec(800, shift=-30))  # 소리 크기만 작음
    assert r.verdict == "same" and r.level_db > 5
    lag, _ = audiofine.find_lag(audiofine.loudness(a), audiofine.loudness(_spec(820)), audiofine.COLS)
    assert lag == 0


def test_compare_partial_and_diff():
    a = _spec(1200)
    r = audiofine.compare(a, _spec(1200, bump=(400, 440)))  # 2초 동안 효과음
    assert r.verdict == "partial" and len(r.regions) == 1 and 19 <= r.regions[0][0] <= 21
    assert r.where() in ("0:19", "0:20")  # 이웃 칸을 합쳐 보므로 시작이 한 칸 당겨질 수 있다
    r = audiofine.compare(a, _spec(1200, bump=(0, 1100)))
    assert r.verdict == "diff"


def test_relation_text_for_partial():
    from bangju.core import audiocheck

    fr = audiofine.FineResult("partial", compared=60, diff_secs=4.2, regions=[(12.0, 13.0), (75.0, 76.5)])
    rel = audiocheck.with_fine(audiocheck.Relation("same", 0.95, "", "소리도 같아 보여요 (95%)."), fr)
    assert rel.short == "소리 일부 다름" and rel.fine == "partial" and "0:12, 1:15" in rel.text and rel.caution
    same = audiocheck.with_fine(audiocheck.Relation("same", None, "", ""),
                                audiofine.FineResult("same", lag=0.3, level_db=12))
    assert same.fine == "same" and not same.caution and "0.30초 늦게" in same.text and "12dB 작음" in same.text


# ---------- 진짜 파일로 ----------
@needs_ffmpeg
def test_fine_compare_files(tmp_path):
    base, se = _make_sources(str(tmp_path))
    mp3 = str(tmp_path / "b.mp3")
    _ff("-i", base, "-c:a", "libmp3lame", "-b:a", "128k", mp3)
    quiet = str(tmp_path / "q.m4a")
    _ff("-i", base, "-af", "volume=-12dB,adelay=300|300", "-c:a", "aac", "-b:a", "128k", quiet)
    assert audiofine.compare_files(base, 40, mp3, 40.05).verdict == "same"
    r = audiofine.compare_files(base, 40, quiet, 40.3)
    assert r.verdict == "same" and abs(r.lag - 0.3) < 0.06 and r.level_db > 8
    r = audiofine.compare_files(base, 40, se, 40)
    assert r.verdict == "partial" and len(r.regions) >= 4


@needs_ffmpeg
def test_se_versions_split_into_own_groups(tmp_path):
    """SE 있는 판·없는 판 × WAV·MP3 → 같은 녹음끼리 두 묶음, MP3는 각자 묶음에서 '안전'."""
    from bangju.core import dupes, explain, scanner, similar

    src = tmp_path / "_src"
    src.mkdir()
    base, se = _make_sources(str(src))
    d = tmp_path / "소리"
    d.mkdir()
    for name, s in (("SE없음", base), ("SE있음", se)):
        _ff("-i", s, "-c:a", "pcm_s16le", str(d / f"{name}.wav"))
        _ff("-i", s, "-c:a", "libmp3lame", "-b:a", "128k", str(d / f"{name}.mp3"))
    old = 1_600_000_000
    for f in d.iterdir():
        os.utime(f, (old, old))
    entries = scanner.collect_files(scanner.ScanOptions(roots=[str(d)], kinds={"audio"}, min_size=1))[0]
    res = dupes.find_exact_duplicates(entries, None)
    feats, _ = similar.compute_features(similar.representatives(res.groups, entries), None, 2)
    groups = similar.build_groups(res.groups, entries, feats, 0.9)
    comparer = audiofine.Comparer()
    groups, split = audiofine.refine_groups(groups, comparer, [], 2)
    names = sorted(sorted(os.path.basename(f.path) for f in g.files) for g in groups)
    assert names == [["SE없음.mp3", "SE없음.wav"], ["SE있음.mp3", "SE있음.wav"]]
    kb = explain.Knowledge.load()
    for g in groups:
        keeper = g.files[g.keeper]
        assert keeper.path.endswith(".wav")
        mp3 = next(f for f in g.files if f.path.endswith(".mp3"))
        assert g.fine[mp3.path].verdict == "same"
        assert explain.assess(mp3, g, False, kb, 7).level == "safe"
    # 다시 묶을 때(기준 바꾸기)는 저장해 둔 결과로 똑같이 나눈다
    again = similar.build_groups(res.groups, entries, feats, 0.9)
    again, _ = audiofine.refine_groups(again, audiofine.Comparer(known=comparer.known, compute=False), [], 1)
    assert sorted(sorted(os.path.basename(f.path) for f in g.files) for g in again) == names


@needs_ffmpeg
def test_video_with_different_se_is_caution(tmp_path):
    from bangju.core import audiocheck, dupes, explain, scanner, similar

    src = tmp_path / "_src"
    src.mkdir()
    base, se = _make_sources(str(src))
    d = tmp_path / "영상"
    d.mkdir()
    pic = ["-f", "lavfi", "-i", "testsrc2=size=320x240:rate=15"]
    _ff(*pic, "-i", base, "-map", "0:v", "-map", "1:a", "-t", "40", "-c:v", "libx264", "-preset", "ultrafast",
        "-crf", "18", "-c:a", "aac", "-b:a", "160k", str(d / "원본.mp4"))
    _ff(*pic, "-i", se, "-map", "0:v", "-map", "1:a", "-t", "40", "-c:v", "libx264", "-preset", "ultrafast",
        "-crf", "20", "-c:a", "aac", "-b:a", "128k", str(d / "효과음판.mp4"))
    _ff(*pic, "-i", base, "-map", "0:v", "-map", "1:a", "-t", "40", "-c:v", "libx264", "-preset", "ultrafast",
        "-crf", "20", "-c:a", "libmp3lame", "-b:a", "128k", str(d / "같은소리.mkv"))
    old = 1_600_000_000
    for f in d.iterdir():
        os.utime(f, (old, old))
    entries = scanner.collect_files(scanner.ScanOptions(roots=[str(d)], kinds={"video"}, min_size=1))[0]
    res = dupes.find_exact_duplicates(entries, None)
    feats, _ = similar.compute_features(similar.representatives(res.groups, entries), None, 2)
    groups = similar.build_groups(res.groups, entries, feats, 0.85)
    assert len(groups) == 1 and len(groups[0].files) == 3, [[os.path.basename(f.path) for f in g.files] for g in groups]
    audiocheck.check_groups(groups, None, 2)
    groups, split = audiofine.refine_groups(groups, audiofine.Comparer(), [], 2)
    g = groups[0]
    assert split == 0 and len(g.files) == 3  # 영상은 나누지 않고 표시만
    by = {os.path.basename(f.path): f for f in g.files}
    assert g.files[g.keeper] is by["원본.mp4"]
    kb = explain.Knowledge.load()
    rel = audiocheck.relation_for(g, by["효과음판.mp4"].path)
    assert rel.short in ("소리 일부 다름", "소리 다름", "소리 조금 다름")
    assert explain.assess(by["효과음판.mp4"], g, False, kb, 7).level == "caution"
    rel2 = audiocheck.relation_for(g, by["같은소리.mkv"].path)
    assert rel2.fine == "same" and not rel2.caution
