"""파일 변환 0.11: 형식 읽기, 줄이기·키우기, 잡음 줄이기, AI 키우기(가짜 부품으로)."""

import os
import stat
import subprocess
import sys
import textwrap

import pytest
from PIL import Image

from bangju.core import convert

ffmpeg = convert.find_ffmpeg()


def _video(path, size="320x240", rate=10, secs=2, crf=None, codec="libx264"):
    args = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate={rate}",
            "-f", "lavfi", "-i", "sine=frequency=440", "-t", str(secs), "-c:v", codec]
    if crf is not None:
        args += ["-crf", str(crf)]
    subprocess.run(args + ["-c:a", "aac", "-b:a", "96k", str(path)], check=True)
    return str(path)


def test_image_scale(tmp_path):
    src = str(tmp_path / "a.png")
    Image.new("P", (40, 30)).save(src)
    up = convert.output_path(src, ".png")
    convert.convert_image(src, up, convert.ImageOptions(fmt="png", scale=2))
    with Image.open(up) as im:
        assert im.size == (80, 60)
    down = convert.output_path(src, ".jpg")
    convert.convert_image(src, down, convert.ImageOptions(fmt="jpg", scale=0.5))
    with Image.open(down) as im:
        assert im.size == (20, 15)
    assert convert.describe(src).startswith("PNG · 40×30")


def test_image_ai_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(convert, "ai_folder", lambda: str(tmp_path / "none"))
    monkeypatch.setattr(convert.shutil, "which", lambda *_: None)
    src = str(tmp_path / "a.png")
    Image.new("RGB", (8, 8)).save(src)
    with pytest.raises(convert.ConvertError, match="AI 확대 프로그램"):
        convert.convert_image(src, str(tmp_path / "b.png"), convert.ImageOptions(fmt="png", scale=2, ai="photo"))


def _fake_ai(tmp_path):
    """realesrgan-ncnn-vulkan 흉내: -i 파일·폴더 -o 파일·폴더 -s 배율."""
    d = tmp_path / "bin" / "realesrgan-ncnn-vulkan-20220424-windows"
    d.mkdir(parents=True)
    exe = d / convert.AI_EXE
    exe.write_text(textwrap.dedent(f"""\
        #!{sys.executable}
        import os, sys
        from PIL import Image
        a = sys.argv
        i, o, s = a[a.index('-i') + 1], a[a.index('-o') + 1], int(a[a.index('-s') + 1])
        assert a[a.index('-n') + 1] in ('realesrgan-x4plus', 'realesr-animevideov3')
        def one(x, y):
            with Image.open(x) as im:
                im.resize((im.width * s, im.height * s)).save(y)
        if os.path.isdir(i):
            for n in sorted(os.listdir(i)):
                one(os.path.join(i, n), os.path.join(o, n))
        else:
            one(i, o)
        """), encoding="utf-8")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return str(tmp_path / "bin")


@pytest.mark.skipif(os.name == "nt", reason="가짜 부품은 리눅스용")
def test_image_ai_fake(tmp_path, monkeypatch):
    folder = _fake_ai(tmp_path)
    monkeypatch.setattr(convert, "ai_folder", lambda: folder)
    assert convert.find_ai_tool().endswith(convert.AI_EXE)
    src = str(tmp_path / "a.jpg")
    Image.new("RGB", (30, 20), (0, 0, 255)).save(src)
    dst = str(tmp_path / "b.png")
    note = convert.convert_image(src, dst, convert.ImageOptions(fmt="png", scale=2, ai="photo"))
    with Image.open(dst) as im:
        assert im.size == (60, 40)  # 실사 모델은 4배로 키운 뒤 2배로 맞춘다
    assert "AI" in note


def test_scale_args():
    info = convert.MediaInfo(duration=2, vcodec="h264", width=1920, height=1080, vbitrate=8000, acodecs=["aac"])
    a = convert.media_args(convert.MediaOptions(preset="h265", height=720), info=info)
    assert any("min(720" in x for x in a) and "-maxrate" not in a and a[a.index("-c:a") + 1] == "copy"
    # 잡음 줄이기를 켜면 소리만 다시 만든다
    a = convert.media_args(convert.MediaOptions(preset="h265", denoise="normal"), info=info)
    assert a[a.index("-c:a") + 1] == "aac" and "afftdn" in a[a.index("-af") + 1]
    a = convert.media_args(convert.MediaOptions(preset="copy_mp4", denoise="light"), info=info)
    assert a[a.index("-c") + 1] == "copy" and a[a.index("-c:a") + 1] == "aac" and "-af" in a
    a = convert.media_args(convert.MediaOptions(preset="copy_mkv"), info=info)
    assert "-af" not in a and "-c:a" not in a
    a = convert.media_args(convert.MediaOptions(preset="mp3", denoise="strong"))
    assert a[0] == "-vn" and a[a.index("-af") + 1].startswith("highpass=f=70,afftdn")
    a = convert.media_args(convert.MediaOptions(preset="h264", height=2160, upscale=True), info=info)
    assert any("max(2160" in x and "lanczos" in x for x in a) and "-maxrate" not in a
    a = convert.media_args(convert.MediaOptions(preset="h264", factor=2), info=info)
    assert any("iw*2" in x for x in a)
    a = convert.media_args(convert.MediaOptions(preset="h264", gpu=True), ffmpeg=None, info=info)
    assert "libx264" in a
    opus = convert.MediaInfo(vcodec="vp9", width=640, height=360, acodecs=["opus"])
    a = convert.media_args(convert.MediaOptions(preset="h264"), info=opus)
    assert a[a.index("-c:a") + 1] == "aac"
    assert convert.MediaInfo(vcodec="hevc", width=3840, height=2160, fps=30, bitrate=20000).describe() \
        == "H.265 · 3840×2160 · 30fps · 20.0Mbps"


@pytest.mark.skipif(not ffmpeg, reason="ffmpeg 없음")
def test_probe_and_keep_bigger(tmp_path):
    src = _video(tmp_path / "작은.mp4", crf=40)  # 이미 아주 작게 눌린 영상
    info = convert.probe_info(ffmpeg, src)
    assert info.vcodec == "h264" and (info.width, info.height) == (320, 240) and info.acodecs == ["aac"]
    assert "H.264 · 320×240" in convert.describe(src)
    dst = convert.output_path(src, ".mp4")
    convert.convert_media(src, dst, convert.MediaOptions(preset="h265", quality="good"))
    assert os.path.exists(dst)  # 원본보다 커져도 버리지 않는다 (코덱 바꾸기가 목적)
    assert convert.probe_info(ffmpeg, dst).vcodec == "hevc"


@pytest.mark.skipif(not ffmpeg, reason="ffmpeg 없음")
def test_denoise(tmp_path):
    """잡음만 있는 소리에 잡음 줄이기 → 소리가 확실히 작아진다."""
    src = str(tmp_path / "잡음.wav")
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                    "anoisesrc=color=white:amplitude=0.05:duration=3", src], check=True)

    def mean_db(path):
        err = subprocess.run([ffmpeg, "-hide_banner", "-nostdin", "-i", path, "-af", "volumedetect", "-f", "null", "-"],
                             capture_output=True, text=True).stderr
        return float(err.split("mean_volume:")[1].split("dB")[0])

    out = convert.output_path(src, ".flac")
    note = convert.convert_media(src, out, convert.MediaOptions(preset="flac", denoise="strong"))
    assert note == "" and mean_db(out) < mean_db(src) - 10
    # 말·음악(여기선 0.5초마다 켜지는 소리) + 늘 깔린 잡음: 잡음은 크게 줄고 소리는 거의 그대로
    mix = str(tmp_path / "말과 잡음.wav")
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "sine=f=440:d=6,volume='if(lt(mod(t,1),0.5),0.2,0)':eval=frame",
                    "-f", "lavfi", "-i", "anoisesrc=color=pink:amplitude=0.01:duration=6",
                    "-filter_complex", "[0][1]amix=inputs=2:normalize=0", mix], check=True)

    def max_db(path):
        err = subprocess.run([ffmpeg, "-hide_banner", "-nostdin", "-i", path, "-af", "volumedetect", "-f", "null", "-"],
                             capture_output=True, text=True).stderr
        return float(err.split("max_volume:")[1].split("dB")[0])

    before = convert.noise_floor(ffmpeg, mix)
    assert before is not None and -60 < before < -50
    out3 = convert.output_path(mix, ".wav")
    convert.convert_media(mix, out3, convert.MediaOptions(preset="wav", denoise="normal"))
    assert convert.noise_floor(ffmpeg, out3) < before - 12
    assert abs(max_db(out3) - max_db(mix)) < 2
    vid = _video(tmp_path / "v.mp4", secs=1)
    out2 = convert.output_path(vid, ".mp4")
    convert.convert_media(vid, out2, convert.MediaOptions(preset="copy_mp4", denoise="normal"))
    i = convert.probe_info(ffmpeg, out2)
    assert i.vcodec == "h264" and i.acodecs == ["aac"]


@pytest.mark.skipif(not ffmpeg, reason="ffmpeg 없음")
def test_video_upscale(tmp_path):
    src = _video(tmp_path / "v.mkv", size="160x120")
    dst = convert.output_path(src, ".mp4")
    convert.convert_media(src, dst, convert.MediaOptions(preset="h264", factor=2))
    i = convert.probe_info(ffmpeg, dst)
    assert (i.width, i.height) == (320, 240)
    dst = convert.output_path(src, ".mp4")
    convert.convert_media(src, dst, convert.MediaOptions(preset="h264", height=480, upscale=True))
    assert convert.probe_info(ffmpeg, dst).height == 480


@pytest.mark.skipif(not ffmpeg or os.name == "nt", reason="ffmpeg 없음 / 가짜 부품은 리눅스용")
def test_video_ai_fake(tmp_path, monkeypatch):
    folder = _fake_ai(tmp_path)
    monkeypatch.setattr(convert, "ai_folder", lambda: folder)
    src = _video(tmp_path / "v.mp4", size="64x48", rate=5, secs=1)
    dst = convert.output_path(src, ".mp4")
    seen = []
    note = convert.convert_media(src, dst, convert.MediaOptions(preset="h264", factor=2, ai="anime"),
                                 progress=seen.append)
    i = convert.probe_info(ffmpeg, dst)
    assert (i.width, i.height) == (128, 96) and i.acodecs and "AI" in note
    assert seen and max(seen) <= 1.0
    assert not [n for n in os.listdir(tmp_path) if n.startswith(".bangju_ai_")]  # 임시 장면은 지웠다
