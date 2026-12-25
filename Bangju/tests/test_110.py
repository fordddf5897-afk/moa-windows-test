"""1.1에서 늘어난 것: 멈춰도 결과, 소리 비교, 저장 정보 정리, 장면 한 번에 뽑기, 설치 목록 진단."""

import os
import shutil
import sqlite3
import subprocess
import time

import pytest

from bangju.core import audiocheck, cachedb, dupes, hashing, mediainfo, scanner, similar, uninstall, winfs
from bangju.core.programs import Program


def _write(path, data: bytes):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def _entries(root):
    opts = scanner.ScanOptions(roots=[str(root)], kinds=None, min_size=1)
    return scanner.collect_files(opts)[0]


# ---------- 멈춰도 그때까지 찾은 것 ----------
def test_stop_returns_partial_groups(tmp_path):
    root = tmp_path / "s"
    small = os.urandom(50 * 1024)
    big = os.urandom(4 * 1024 * 1024)  # 3MB가 넘어서 전체 해시가 따로 필요
    _write(str(root / "a" / "1.bin"), small)
    _write(str(root / "b" / "1.bin"), small)
    _write(str(root / "a" / "big.bin"), big)
    _write(str(root / "b" / "big.bin"), big)
    entries = _entries(root)
    calls = {"n": 0}

    def cancel():  # 부분 해시가 다 끝난 뒤(전체 해시 단계에서) 멈춤
        calls["n"] += 1
        return calls["n"] > 6

    cache = hashing.HashCache(str(tmp_path / "cache.db"))
    with pytest.raises(scanner.Cancelled):
        dupes.find_exact_duplicates(entries, cache, 1, cancel=lambda: True)
    res = dupes.find_exact_duplicates(entries, cache, 1, cancel=lambda: True, partial_ok=True)
    assert res.stopped and res.groups == []  # 시작하자마자 멈추면 확인한 것이 없다
    seen = []
    res = dupes.find_exact_duplicates(entries, cache, 1, cancel=cancel, partial_ok=True, current=seen.append)
    cache.close()
    sizes = sorted(g.size for g in res.groups)
    assert res.stopped
    assert len(small) in sizes  # 작은 파일은 부분 해시가 곧 전체 해시라 묶인다
    assert seen and all(os.path.isabs(p) for p in seen)


def test_cached_count_reported(tmp_path):
    root = tmp_path / "s"
    data = os.urandom(10 * 1024)
    _write(str(root / "x" / "a.bin"), data)
    _write(str(root / "y" / "a.bin"), data)
    entries = _entries(root)
    cache = hashing.HashCache(str(tmp_path / "cache.db"))
    first = dupes.find_exact_duplicates(entries, cache)
    second = dupes.find_exact_duplicates(entries, cache)
    cache.close()
    assert first.cached == 0 and second.cached == 2 and len(second.groups) == 1


# ---------- 저장 정보 정리 ----------
def test_prune_removes_missing_files_only(tmp_path):
    root = tmp_path / "s"
    keep, gone, other = root / "keep.bin", root / "gone.bin", tmp_path / "elsewhere" / "x.bin"
    for p in (keep, gone, other):
        _write(str(p), b"abc")
    db = str(tmp_path / "cache.db")
    c = hashing.HashCache(db)
    for p in (keep, gone, other):
        c.put(str(p), 3, os.path.getmtime(p), partial="p")
    c.close()
    fc = similar.FeatureCache(db)
    e = scanner.FileEntry(str(gone), 3, os.path.getmtime(gone), 0, "image")
    fc.put(e, similar.MediaFeatures("image", 1, 1, hashes=[1]), True)
    fc.close()
    os.remove(gone)
    os.remove(other)
    st = cachedb.stats(db)
    assert st.files == 3
    # 검사한 폴더 안만 본다: 다른 곳(elsewhere)의 없어진 파일은 그대로
    assert cachedb.prune(db, [str(root)], {winfs.norm(str(keep))}) == 2  # hashes + features 에서 gone
    conn = sqlite3.connect(db)
    keys = {k for (k,) in conn.execute("SELECT key FROM hashes")}
    conn.close()
    assert winfs.norm(str(keep)) in keys and winfs.norm(str(other)) in keys
    assert cachedb.prune(db) == 1  # 전체 확인: elsewhere도 정리
    cachedb.clear(db)
    assert cachedb.stats(db).files == 0


def test_prune_thumbs_by_age(tmp_path):
    d = tmp_path / "thumbs"
    d.mkdir()
    old, new = d / "g-old.jpg", d / "g-new.jpg"
    old.write_bytes(b"x" * 10)
    new.write_bytes(b"y" * 10)
    t = time.time() - 90 * 86400
    os.utime(old, (t, t))
    assert cachedb.prune_thumbs(str(d)) == (1, 10)
    assert new.exists() and not old.exists()
    cachedb.touch_thumb(new)  # 하루 안이면 그대로
    assert cachedb.prune_thumbs(str(d), everything=True)[0] == 1


# ---------- 소리 비교 (판단 규칙) ----------
def _info(n_tracks=1, hashes=None, langs=None):
    langs = langs or [""] * n_tracks
    return audiocheck.AudioInfo([audiocheck.Track(lang, "aac", 2) for lang in langs], hashes or [])


def test_audio_relation_rules():
    h = [0x0F0F0F0F0F0F0F0F, 0x00FF00FF00FF00FF, 0x123456789ABCDEF0, None, 0xFFFF0000FFFF0000]
    same = audiocheck.relate(_info(hashes=h), _info(hashes=h))
    assert same.verdict == "same" and not same.caution and same.short == ""
    flipped = [x ^ 0xFFFFFFFF if x is not None else None for x in h]  # 32비트 다름 → 50%
    diff = audiocheck.relate(_info(hashes=flipped), _info(hashes=h))
    assert diff.verdict == "diff" and diff.caution and diff.short == "소리 다름"
    slight = [x ^ 0x3FFFFF if x is not None else None for x in h]  # 22비트 다름 → 66%
    assert audiocheck.relate(_info(hashes=slight), _info(hashes=h)).verdict in ("slight", "diff")
    # 이 파일에 오디오 트랙이 더 많으면(일본어·영어 둘 다) 지우기 전에 확인하게
    dual = audiocheck.relate(_info(2, h, ["jpn", "eng"]), _info(1, h, ["eng"]))
    assert dual.caution and "트랙" in dual.caution
    # 이 파일만 소리가 없으면 지워도 괜찮다 (주의 아님)
    silent = audiocheck.relate(_info(0), _info(1, h))
    assert silent.short == "이 파일은 소리 없음" and not silent.caution
    keeper_silent = audiocheck.relate(_info(1, h), _info(0))
    assert keeper_silent.caution
    assert audiocheck.relate(None, _info()).verdict == "unknown"


def test_audio_marks_caution_in_risk(tmp_path):
    from bangju.core import explain

    a = scanner.FileEntry(str(tmp_path / "a.mp4"), 100, time.time() - 99 * 86400, 0, "video")
    b = scanner.FileEntry(str(tmp_path / "b.mp4"), 90, time.time() - 99 * 86400, 0, "video")
    f = similar.MediaFeatures("video", 1920, 1080, 60, 5000)
    g = dupes.DuplicateGroup(1, 0, "", [a, b], 0, "", kind="similar", sims={b.path: 0.99},
                             features={a.path: f, b.path: similar.MediaFeatures("video", 1280, 720, 60, 2000)})
    kb = explain.Knowledge.load()
    assert explain.assess(b, g, False, kb).level == "safe"
    h = [0x0F0F0F0F0F0F0F0F, 0x00FF00FF00FF00FF, 0x123456789ABCDEF0]
    g.audio = {a.path: _info(hashes=h), b.path: _info(hashes=[x ^ 0xFFFFFFFF for x in h])}
    r = explain.assess(b, g, False, kb)
    assert r.level == "caution" and any("소리" in x for x in r.reasons)


# ---------- ffmpeg가 있을 때: 장면 한 번에 뽑기·소리 읽기 ----------
needs_ffmpeg = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg 없음")


@needs_ffmpeg
def test_multi_frames_match_single(tmp_path):
    v = str(tmp_path / "v.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=25", "-t", "8",
                    "-c:v", "libx264", "-preset", "veryfast", "-g", "50", v], check=True)
    times = [8 * q for q in similar.POSITIONS]
    multi = mediainfo.video_gray32_multi(v, times, gpu=False)
    single = [mediainfo.video_gray32(v, t) for t in times]
    assert multi == single and all(m and len(m) == 1024 for m in multi)
    out = str(tmp_path / "s.jpg")
    assert mediainfo.video_scene_jpg(v, 2.0, out, 120) and os.path.getsize(out) > 0


@needs_ffmpeg
def test_audio_read_and_compare(tmp_path):
    def make(name, expr, extra=()):
        p = str(tmp_path / name)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=gray:size=64x64:rate=10",
                        "-f", "lavfi", "-i", f"aevalsrc='{expr}':s=22050:d=30", "-t", "30", "-shortest",
                        "-c:v", "libx264", "-preset", "veryfast", *extra, p], check=True)
        return p
    tone_a = "0.4*sin(2*PI*(300+200*sin(2*PI*0.3*t))*t)*gt(mod(t,1.3),0.5)"
    tone_b = "0.4*sin(2*PI*(900+300*sin(2*PI*0.9*t))*t)*gt(mod(t,0.7),0.3)"
    a = make("a.mp4", tone_a, ("-c:a", "aac", "-b:a", "128k"))
    a2 = make("a2.mkv", tone_a, ("-c:a", "libmp3lame", "-b:a", "64k"))
    b = make("b.mp4", tone_b, ("-c:a", "aac"))
    ia, ia2, ib = (audiocheck.read_audio(p, 30.0) for p in (a, a2, b))
    assert ia.tracks and ia.informative() >= 3
    assert audiocheck.relate(ia2, ia).verdict == "same"
    assert audiocheck.relate(ib, ia).verdict in ("diff", "slight")
    cache = audiocheck.AudioCache(str(tmp_path / "cache.db"))
    st = os.stat(a)
    cache.put(a, st.st_size, st.st_mtime, ia)
    got = cache.get(a, st.st_size, st.st_mtime)
    cache.close()
    assert got.hashes == ia.hashes and got.tracks[0].codec == "aac"


# ---------- 설치 목록 진단 ----------
def test_uninstall_diagnose(tmp_path):
    key = "HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Gone"
    assert uninstall.is_uninstall_entry(key)
    assert not uninstall.is_uninstall_entry("HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall")
    assert not uninstall.is_uninstall_entry("HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Run\\X")
    missing = str(tmp_path / "Gone" / "unins000.exe")
    p = Program(key=key, scope="64", name="Gone", uninstall=f'"{missing}"', location=str(tmp_path / "Gone"))
    d = uninstall.diagnose(p, admin=False)
    assert d.stale and d.needs_admin and any("제거 프로그램 파일이 없어요" in r for r in d.reasons)
    alive_dir = tmp_path / "Alive"
    alive_dir.mkdir()
    exe = alive_dir / "unins000.exe"
    exe.write_bytes(b"MZ")
    q = Program(key=key.replace("Gone", "Alive"), scope="user", name="Alive", uninstall=f'"{exe}"',
                location=str(alive_dir))
    d2 = uninstall.diagnose(q, admin=False)
    assert not d2.stale and not d2.needs_admin and d2.reasons
