"""파일 변환 0.11.2: 오디오 트랙(빼기·기본 바꾸기·언어 고르기·파일마다 따로), 원본↔새 파일 비교 정보."""

import subprocess

import pytest
from PIL import Image

from bangju.core import convert

ffmpeg = convert.find_ffmpeg()


def _info(*langs, default=0):
    return convert.MediaInfo(vcodec="h264", width=640, height=360, audio=[
        convert.AudioTrack(index=i, codec="aac", lang=lg, default=(i == default)) for i, lg in enumerate(langs)],
        acodecs=["aac"] * len(langs))


def test_pick_tracks_rules():
    info = _info("eng", "jpn", "")
    O = convert.MediaOptions
    assert convert.pick_tracks(O(), info) is None  # 손대지 않음
    assert convert.pick_tracks(O(audio="none"), info) == []
    assert convert.pick_tracks(O(audio="first"), info) == [0]
    assert convert.pick_tracks(O(audio="lang_first", audio_lang="jpn"), info) == [1, 0, 2]
    assert convert.pick_tracks(O(audio="lang_only", audio_lang="JPN"), info) == [1]
    assert convert.pick_tracks(O(audio="lang_only", audio_lang="kor"), info) is None  # 없으면 그대로
    assert convert.pick_tracks(O(audio="lang_first", audio_lang="eng"), info) is None  # 이미 맨 앞·기본
    assert convert.pick_tracks(O(audio="none", tracks=[2, 0]), info) == [2, 0]  # 파일마다 고른 게 먼저
    assert convert.pick_tracks(O(tracks=[0, 1, 2]), info) is None
    assert convert.pick_tracks(O(tracks=[]), info) == []
    assert convert.pick_tracks(O(tracks=[5, 1, 1]), info) == [1]
    assert convert.pick_tracks(O(audio="first"), _info("eng")) is None
    # 기본 표시가 2번에 있으면 순서가 같아도 표시를 고친다
    assert convert.pick_tracks(O(tracks=[0, 1]), _info("eng", "jpn", default=1)) == [0, 1]


def test_track_args():
    info = _info("eng", "jpn")
    a = convert.media_args(convert.MediaOptions(preset="copy_mkv", audio="lang_first", audio_lang="jpn"), info=info)
    assert a[:6] == ["-map", "0:v?", "-map", "0:a:1", "-map", "0:a:0"]
    assert "-disposition:a:0" in a and a[a.index("-disposition:a:0") + 1] == "default"
    assert "0:s?" in a and "0:t?" in a  # 자막·글꼴은 그대로
    a = convert.media_args(convert.MediaOptions(preset="copy_mkv"), info=info)
    assert a == ["-map", "0", "-c", "copy"]
    a = convert.media_args(convert.MediaOptions(preset="h265", audio="none"), info=info)
    assert "-an" in a and not any(x.startswith("0:a") for x in a)
    a = convert.media_args(convert.MediaOptions(preset="h264"), info=info)
    assert "0:a?" in a  # 그대로면 소리를 모두 담는다
    a = convert.media_args(convert.MediaOptions(preset="mp3", audio="lang_only", audio_lang="jpn"), info=info)
    assert a[a.index("-map") + 1] == "0:a:1"
    with pytest.raises(convert.ConvertError):
        convert.media_args(convert.MediaOptions(preset="flac", audio="none"), info=info)
    assert "1:a:0" in convert._audio_maps([0], 1)


@pytest.mark.skipif(not ffmpeg, reason="ffmpeg 없음")
def test_tracks_end_to_end(tmp_path):
    src = str(tmp_path / "애니 1화.mkv")
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=10",
                    "-f", "lavfi", "-i", "sine=f=440", "-f", "lavfi", "-i", "sine=f=660", "-t", "1",
                    "-map", "0", "-map", "1", "-map", "2", "-c:v", "libx264", "-c:a", "aac",
                    "-metadata:s:a:0", "language=eng", "-metadata:s:a:0", "title=English",
                    "-metadata:s:a:1", "language=jpn", "-disposition:a:0", "default", "-disposition:a:1", "0",
                    src], check=True)
    info = convert.probe_info(ffmpeg, src)
    assert [(a.lang, a.default) for a in info.audio] == [("eng", True), ("jpn", False)]
    assert info.audio[0].title == "English" and "소리 2개(영어, 일본어)" in info.describe()

    dst = convert.output_path(src, ".mkv")
    note = convert.convert_media(src, dst, convert.MediaOptions(preset="copy_mkv", audio="lang_first",
                                                                audio_lang="jpn"))
    out = convert.probe_info(ffmpeg, dst)
    assert [(a.lang, a.default) for a in out.audio] == [("jpn", True), ("eng", False)] and "일본어" in note

    dst = convert.output_path(src, ".mp4")
    note = convert.convert_media(src, dst, convert.MediaOptions(preset="copy_mp4", tracks=[1]))
    assert [a.lang for a in convert.probe_info(ffmpeg, dst).audio] == ["jpn"] and "1개만" in note

    dst = convert.output_path(src, ".mp4")
    note = convert.convert_media(src, dst, convert.MediaOptions(preset="h264", audio="none"))
    assert convert.probe_info(ffmpeg, dst).audio == [] and note.endswith("소리를 뺐어요")

    dst = convert.output_path(src, ".m4a")
    note = convert.convert_media(src, dst, convert.MediaOptions(preset="m4a"))
    assert "1번(영어)" in note  # 소리만 형식은 기본 소리 하나

    rows = dict(convert.details(src))
    assert rows["형식"] == "MKV" and rows["해상도"] == "160×120" and rows["소리 2"].startswith("일본어")
    assert rows["자막"] == "없음" and "용량" in rows and rows["길이"] == "0:01"


def test_image_details(tmp_path):
    p = str(tmp_path / "a.png")
    Image.new("RGBA", (30, 20)).save(p)
    rows = dict(convert.details(p))
    assert rows["형식"] == "PNG" and rows["해상도"] == "30×20" and "투명" in rows["색"] and rows["찍은 날짜"] == "없음"
    j = str(tmp_path / "b.jpg")
    im = Image.new("RGB", (8, 8))
    ex = im.getexif()
    ex[0x0110] = "TestPhone"
    ex[0x0132] = "2025:07:01 10:00:00"
    im.save(j, exif=ex.tobytes())
    rows = dict(convert.details(j))
    assert rows["카메라"] == "TestPhone" and rows["찍은 날짜"] == "2025-07-01 10:00:00"


def test_lang_names():
    assert convert.lang_name("jpn") == "일본어" and convert.lang_name("und") == "" and convert.lang_name("xyz") == "xyz"
    t = convert.AudioTrack(index=1, codec="opus", lang="jpn", title="日本語", channels="5.1(side)", default=True)
    assert t.label() == "2. 일본어 · ‘日本語’ · Opus · 5.1채널 · 기본"
