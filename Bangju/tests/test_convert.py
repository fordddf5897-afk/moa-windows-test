"""파일 변환: 사진(Pillow), 영상·소리(ffmpeg가 있을 때만)."""

import os
import subprocess

import pytest
from PIL import Image

from bangju.core import convert


def _img(path, mode="RGBA", size=(64, 48)):
    im = Image.new(mode, size, (255, 0, 0, 128) if mode == "RGBA" else (255, 0, 0))
    im.save(path)
    return str(path)


def test_image_formats(tmp_path):
    src = _img(tmp_path / "그림.png")
    dst = convert.output_path(src, ".jpg")
    assert dst.endswith("그림.jpg")
    convert.convert_image(src, dst, convert.ImageOptions(fmt="jpg", quality=80))
    with Image.open(dst) as im:
        assert im.format == "JPEG" and im.mode == "RGB" and im.size == (64, 48)
    # 같은 이름이 있으면 (1)
    assert convert.output_path(src, ".jpg").endswith("그림 (1).jpg")
    dst2 = convert.output_path(src, ".webp", str(tmp_path / "out"))
    os.makedirs(tmp_path / "out")
    convert.convert_image(src, dst2, convert.ImageOptions(fmt="webp", max_side=32))
    with Image.open(dst2) as im:
        assert im.format == "WEBP" and max(im.size) == 32
    assert os.path.exists(src)  # 원본은 그대로


def test_exif_orientation(tmp_path):
    src = str(tmp_path / "rot.jpg")
    im = Image.new("RGB", (40, 20), (0, 255, 0))
    ex = im.getexif()
    ex[0x0112] = 6  # 90도 돌려 찍음
    im.save(src, exif=ex.tobytes())
    dst = convert.output_path(src, ".png")
    convert.convert_image(src, dst, convert.ImageOptions(fmt="png"))
    with Image.open(dst) as out:
        assert out.size == (20, 40)  # 바로 세움
        assert out.getexif().get(0x0112) in (None, 1)


def test_bad_image(tmp_path):
    src = tmp_path / "깨짐.jpg"
    src.write_bytes(b"not an image")
    with pytest.raises(convert.ConvertError):
        convert.convert_image(str(src), str(tmp_path / "x.png"), convert.ImageOptions(fmt="png"))
    assert not (tmp_path / "x.png").exists()


def test_args():
    a = convert.media_args(convert.MediaOptions(preset="h264", quality="good", height=720))
    assert "libx264" in a and "20" in a and any("min(720" in x for x in a)
    assert "-vn" in convert.media_args(convert.MediaOptions(preset="mp3"))
    assert "copy" in convert.media_args(convert.MediaOptions(preset="copy_mkv"))
    assert convert.kind_of("a.MKV") == "video" and convert.kind_of("b.flac") == "audio" and convert.kind_of("c.heic") == "image"


ffmpeg = convert.find_ffmpeg()


@pytest.mark.skipif(not ffmpeg, reason="ffmpeg 없음")
def test_video_and_audio(tmp_path):
    src = str(tmp_path / "영상.mkv")
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10",
                    "-f", "lavfi", "-i", "sine=frequency=440", "-t", "2", "-c:v", "libx264", "-c:a", "aac", src],
                   check=True)
    seen = []
    dst = convert.output_path(src, ".mp4")
    note = convert.convert_media(src, dst, convert.MediaOptions(preset="h264", quality="small", height=120),
                                 progress=seen.append)
    assert os.path.getsize(dst) > 0 and seen and seen[-1] == 1.0
    dur, has_video = convert.probe(ffmpeg, dst)
    assert has_video and dur and 1.5 < dur < 2.5
    assert note == "" or "CPU" in note
    mp3 = convert.output_path(src, ".mp3")
    convert.convert_media(src, mp3, convert.MediaOptions(preset="mp3"))
    assert convert.probe(ffmpeg, mp3)[1] is False
    remux = convert.output_path(src, ".mp4")
    assert remux.endswith("영상 (1).mp4")
    convert.convert_media(src, remux, convert.MediaOptions(preset="copy_mp4"))
    # 멈추면 만들다 만 파일을 지운다
    stop = convert.output_path(src, ".mp4")
    with pytest.raises(convert.ConvertError):
        convert.convert_media(src, stop, convert.MediaOptions(preset="h265"), cancelled=lambda: True)
    assert not os.path.exists(stop)
