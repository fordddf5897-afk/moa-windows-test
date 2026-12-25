import os
import shutil
import subprocess
import time

import pytest

from bangju.core import dupes, similar
from bangju.core.scanner import FileEntry

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg 필요")


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def entry(path, kind):
    st = os.stat(path)
    return FileEntry(path, st.st_size, st.st_mtime, st.st_mtime - 100 if "원본" in path else st.st_mtime, kind)


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    d = tmp_path_factory.mktemp("m")
    src = str(d / "원본.mp4")
    ff("-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30", "-t", "12", "-pix_fmt", "yuv420p", "-b:v", "2M", src)
    ff("-i", src, "-vf", "scale=640:360", "-c:v", "libx264", "-crf", "32", str(d / "저화질.mp4"))
    ff("-i", src, "-c:v", "libx264", "-crf", "26", str(d / "다른형식.mkv"))
    ff("-f", "lavfi", "-i", "mandelbrot=size=1280x720:rate=30", "-t", "12", "-pix_fmt", "yuv420p", str(d / "다른영상.mp4"))
    ff("-f", "lavfi", "-i", "color=black:size=640x360:rate=30", "-t", "12", str(d / "검은화면1.mp4"))
    ff("-f", "lavfi", "-i", "color=c=0x101010:size=1280x720:rate=30", "-t", "12", str(d / "검은화면2.mp4"))
    shutil.copy(src, str(d / "원본 - 복사본.mp4"))
    ff("-f", "lavfi", "-i", "testsrc=size=1600x1000", "-frames:v", "1", str(d / "사진.png"))
    ff("-i", str(d / "사진.png"), "-vf", "scale=800:500", "-q:v", "8", str(d / "사진_작게.jpg"))
    ff("-f", "lavfi", "-i", "smptebars=size=1600x1000", "-frames:v", "1", str(d / "다른사진.png"))
    ff("-f", "lavfi", "-i", "color=white:size=800x600", "-frames:v", "1", str(d / "흰1.png"))
    ff("-f", "lavfi", "-i", "color=white:size=400x300", "-frames:v", "1", str(d / "흰2.png"))
    return d


def test_similar_groups(media, tmp_path):
    vids = [entry(str(p), "video") for p in sorted(media.glob("*.mp*")) + sorted(media.glob("*.mkv"))]
    imgs = [entry(str(p), "image") for p in sorted(media.glob("*.png")) + sorted(media.glob("*.jpg"))]
    entries = vids + imgs
    exact = dupes.find_exact_duplicates(entries, None).groups
    assert len(exact) == 1 and len(exact[0].files) == 2  # 원본과 복사본

    cache = similar.FeatureCache(str(tmp_path / "c.db"))
    reps = similar.representatives(exact, entries)
    assert len(reps) == len(entries) - 1
    feats, notes = similar.compute_features(reps, cache, workers=2)
    assert not notes
    groups = similar.build_groups(exact, entries, feats, 0.90)
    names = [sorted(os.path.basename(f.path) for f in g.files) for g in groups]
    video_group = next(n for n in names if "원본.mp4" in n)
    assert video_group == sorted(["원본.mp4", "원본 - 복사본.mp4", "저화질.mp4", "다른형식.mkv"])
    assert ["사진.png", "사진_작게.jpg"] in [sorted(n) for n in names]
    flat = [n for n in names if any(x.startswith(("검은", "흰")) for x in n)]
    assert not flat, "단색 영상·이미지끼리 묶이면 안 됨"
    assert not any("다른영상.mp4" in n or "다른사진.png" in n for n in names)

    vg = next(g for g in groups if g.kind == "similar" and any(f.name == "저화질.mp4" for f in g.files))
    keep = vg.files[vg.keeper]
    assert keep.name in ("원본.mp4", "다른형식.mkv", "원본 - 복사본.mp4") and vg.feature(keep.path).pixels == 1280 * 720
    low = next(f for f in vg.files if f.name == "저화질.mp4")
    assert 0.85 <= vg.sims[low.path] < 1.0
    print("유사도:", {os.path.basename(p): round(s, 3) for p, s in vg.sims.items()})

    # 기준을 아주 높이면 해상도를 낮춘 영상(유사도 약 0.99)은 빠진다
    strict = similar.build_groups(exact, entries, feats, 0.995)
    strict_video = next(g for g in strict if any(f.name == "원본.mp4" for f in g.files))
    assert not any(f.name == "저화질.mp4" for f in strict_video.files)
    # 남길 파일을 바꾸면 유사도를 다시 계산
    vg.keeper = vg.files.index(low)
    similar.recompute_sims(vg)
    assert vg.sims[low.path] == 1.0 and vg.same_as_keeper(low.path)

    # 캐시: 두 번째 계산은 ffmpeg를 부르지 않는다
    orig = similar.mediainfo.video_gray32
    similar.mediainfo.video_gray32 = lambda *a: (_ for _ in ()).throw(AssertionError("캐시 안 씀"))
    try:
        t = time.time()
        feats2, _ = similar.compute_features(reps, cache, workers=2)
    finally:
        similar.mediainfo.video_gray32 = orig
    assert feats2.keys() == feats.keys() and time.time() - t < 2
    cache.close()


def test_phash_flat():
    assert similar.phash32(bytes([128]) * 1024) is None
    assert similar.phash32(bytes(range(256)) * 4) is not None
