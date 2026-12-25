"""1.14.0: 파일 변환 주문 (convert.*) — 모아 안의 파일 변환과 방주 창이 같은 함수로."""

import os
import subprocess
import time

import pytest
from PIL import Image

from bangju.core import convert, convertjob, gamecache, journal, winfs

from test_130 import Client, _wait, counter  # noqa: F401 — counter 는 고정 장치
from test_1130 import _job

ffmpeg = convert.find_ffmpeg()
need_ffmpeg = pytest.mark.skipif(not ffmpeg, reason="ffmpeg 없음")


def _pic(path, size=(64, 48), color=(200, 30, 30)):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.new("RGB", size, color).save(path)
    os.utime(path, (1_700_000_000, 1_700_000_000))
    return str(path)


def _video(path, secs=1, langs=("eng", "jpn")):
    args = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=10"]
    for i, _ in enumerate(langs):
        args += ["-f", "lavfi", "-i", f"sine=f={440 + 200 * i}"]
    args += ["-t", str(secs)]
    for i in range(len(langs) + 1):
        args += ["-map", str(i)]
    for i, lang in enumerate(langs):
        args += [f"-metadata:s:a:{i}", f"language={lang}", f"-disposition:a:{i}", "default" if i == 0 else "0"]
    subprocess.run([*args, "-c:v", "libx264", "-c:a", "aac", str(path)], check=True)
    os.utime(path, (1_700_000_000, 1_700_000_000))
    return str(path)


@pytest.fixture
def world(counter, tmp_path, monkeypatch):
    """보관함은 tmp/drive 에, 방주 창·계산대가 같은 기록을 쓴다."""
    from bangju.core import usagehold
    from bangju.engine.menu import history, programs as pmenu
    from bangju.engine.menu import usage as umenu
    from bangju.core.explain import Knowledge

    app, c = counter
    make = lambda *_a: journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "drive"))  # noqa: E731
    monkeypatch.setattr(history, "_journal", make)
    monkeypatch.setattr(usagehold, "running_exes", lambda: [])
    monkeypatch.setattr(pmenu, "_reader", lambda: (_ for _ in ()).throw(OSError()))
    # 윈도우 시험기의 임시 폴더는 AppData 안이라, 그 줄 하나만 빼고 진짜 사전으로
    monkeypatch.setattr(umenu, "_kb", Knowledge([e for e in Knowledge.load().entries if e.pattern != "*/appdata/*"]))
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    yield cl, tmp_path, make
    cl.close()


# ------------------------------------------------------------ 고른 값
def test_options_mean_the_same_as_before():
    """1.13.0 방주 창이 하던 것과 같은 옵션이 나온다."""
    I, M = convertjob.image_options, convertjob.media_options
    assert I(None) == convert.ImageOptions(fmt="jpg", quality=90)
    assert I({"format": "webp", "quality": 5, "size": "side:1920", "exif": False, "ai": "photo"}) == \
        convert.ImageOptions(fmt="webp", quality=10, max_side=1920, keep_exif=False), "축소에는 AI 를 안 쓴다"
    assert I({"size": "scale:0.5"}).scale == 0.5 and I({"size": "scale:3", "ai": "anime"}).ai == "anime"
    assert M(None) == convert.MediaOptions(preset="h264", quality="good")
    assert M({"preset": "h265", "size": "down:720", "gpu": True, "ai": "photo"}) == \
        convert.MediaOptions(preset="h265", quality="good", height=720, gpu=True)
    assert M({"size": "up:2160", "ai": "photo"}) == convert.MediaOptions(quality="good", height=2160, upscale=True, ai="photo")
    assert M({"size": "x2"}).factor == 2 and M({"preset": "copy_mkv", "size": "x2", "ai": "photo"}).ai == ""
    assert M({"audio": "lang_first", "audio_lang": "jpn", "denoise": "light"}) == \
        convert.MediaOptions(quality="good", audio="lang_first", audio_lang="jpn", denoise="light")
    for f, bad in ((I, {"nope": 1}), (I, {"format": "exe"}), (I, {"quality": "90"}), (I, {"quality": True}), (I, {"exif": 1}),
                   (I, []), (M, {"preset": "rm"}), (M, {"size": "side:800"}), (M, {"audio": "x"}), (M, {"gpu": "yes"})):
        with pytest.raises(ValueError):
            f(bad)
    c = convertjob.choices()
    assert {k for k, _ in c["media_presets"]} >= set(c["encodes"]) | set(c["audio_only"])
    assert set(convertjob.convert.QUALITY) == {k for k, _ in c["qualities"]}
    assert set(convert.AUDIO_MODES) == {k for k, _ in c["audio_rules"]} and set(convert.DENOISE) | {""} == {k for k, _ in c["denoises"]}


def test_card_and_bad_args(world):
    cl, tmp, _j = world
    card = {m["cmd"]: m for m in cl.ask("hello", {"client": "moa"})["result"]["menu"]}
    assert card["convert.run"]["changes"] == "files" and card["convert.run"]["cancel"] and card["convert.run"]["long"]
    assert all(card["convert." + k]["changes"] == "none" for k in ("tools", "collect", "info", "details", "status"))
    p = _pic(tmp / "a.png")
    (tmp / "메모.txt").write_text("x")
    assert cl.ask("convert.run", {"paths": [p]})["error"]["code"] == "needs_confirm"
    for bad in ({}, {"paths": []}, {"paths": ["a.png"]}, {"paths": [str(tmp / "메모.txt")]}, {"paths": [p], "image": {"format": "x"}},
                {"paths": [p], "media": {"nope": 1}}, {"paths": [p], "tracks": []}, {"paths": [p], "tracks": {p: ["0"]}},
                {"paths": [p], "tracks": {p: [-1]}}):
        assert cl.ask("convert.run", {**bad, "confirmed": True})["error"]["code"] == "bad_args", bad
    assert cl.ask("convert.run", {"paths": [p], "out_dir": str(tmp / "없음"), "confirmed": True})["error"]["reason"] == "no_dir"
    assert cl.ask("convert.collect", {"paths": [p] * 5001})["error"]["reason"] == "too_many"
    assert cl.ask("convert.details", {"path": str(tmp / "없음.png")})["error"]["code"] == "not_found"
    assert cl.ask("convert.details", {"path": p, "tracks": "0"})["error"]["code"] == "bad_args"
    assert sorted(os.listdir(tmp)).count("a.jpg") == 0


def test_ai_part_missing(world, monkeypatch):
    cl, tmp, _j = world
    monkeypatch.setattr(convert, "find_ai_tool", lambda extra="": None)
    p = _pic(tmp / "a.png")
    r = cl.ask("convert.run", {"paths": [p], "image": {"size": "scale:2", "ai": "photo"}, "confirmed": True})
    assert r["error"]["reason"] == "no_ai"
    assert cl.ask("convert.tools")["result"]["ai"] == ""


# ------------------------------------------------------------ 목록
def test_collect_and_info(world):
    cl, tmp, _j = world
    a = _pic(tmp / "모음" / "가.png")
    b = _pic(tmp / "모음" / "안" / "나.jpg", (30, 20))
    _pic(tmp / "모음" / "_정리대기" / "뺄 것.png")
    (tmp / "모음" / "메모.txt").write_text("x")
    (tmp / "모음" / "깨짐.webp").write_bytes(b"nope")
    r = cl.ask("convert.collect", {"paths": [str(tmp / "모음"), a, str(tmp / "모음" / "메모.txt"), str(tmp / "없음.png")]})["result"]
    assert [os.path.basename(x["path"]) for x in r["rows"]] == ["가.png", "깨짐.webp", "나.jpg"], "하위 폴더까지, 한 번씩"
    assert (r["skipped"], r["missing"], r["cut"]) == (1, 1, False) and all(x["kind"] == "image" and x["size"] for x in r["rows"])
    r = cl.ask("convert.info", {"paths": [a, str(tmp / "모음" / "깨짐.webp"), b]})["result"]
    assert [x["desc"] for x in r["rows"]] == ["PNG · 64×48", "WEBP · 읽지 못함", "JPG · 30×20"] and r["lang_names"] == {}


def test_info_stops_in_time_and_goes_on(world, monkeypatch):
    from bangju.engine.menu import convert as menu

    cl, tmp, _j = world
    ps = [_pic(tmp / "p" / f"{i}.png") for i in range(5)]
    monkeypatch.setattr(convert, "image_info", lambda p: time.sleep(0.04) or os.path.basename(p))
    monkeypatch.setattr(menu, "INFO_SECONDS", 0.05)
    got = []
    for _ in range(10):
        if len(got) == 5:
            break
        rows = cl.ask("convert.info", {"paths": ps[len(got):]})["result"]["rows"]
        assert rows, "한 번에 하나는 꼭 읽는다"
        got += [x["desc"] for x in rows]
    assert got == [f"{i}.png" for i in range(5)]


# ------------------------------------------------------------ 변환
def test_run_images_originals_and_undo(world, monkeypatch):
    cl, tmp, _j = world
    monkeypatch.setattr(gamecache, "folders", lambda: [str(tmp / "게임")])
    ps = [_pic(tmp / "사진" / "가.png"), _pic(tmp / "사진" / "나.png"), _pic(tmp / "게임" / "www" / "그림.png")]
    bad = str(tmp / "사진" / "깨짐.png")
    open(bad, "wb").write(b"nope")
    os.utime(bad, (1_700_000_000, 1_700_000_000))
    _pic(tmp / "사진" / "나.jpg")  # 같은 이름이 이미 있다
    seen = []
    r = cl.ask("convert.run", {"paths": [*ps, bad, ps[0]], "image": {"format": "jpg", "size": "scale:0.5"}, "move_originals": True, "confirmed": True})
    job = r["result"]["job"]
    ev = cl.wait_for(lambda m: m.get("job") == job and (seen.append(m) or m["event"] in ("job.done", "job.failed")))
    assert ev["event"] == "job.done" and (ev["result"]["ok"], ev["result"]["bad"]) == (3, 1), ev
    assert seen[0]["event"] == "job.progress" and seen[0]["total"] == 400, "같은 파일은 한 번만"
    st = cl.ask("convert.status", {"paths": True})["result"]
    assert st["job"] == job and st["state"] == "done" and st["total"] == 4 and st["paths"] == [*ps, bad]
    assert [(x[0], x[1], os.path.basename(x[2])) for x in st["rows"]] == \
        [(0, True, "가.jpg"), (1, True, "나 (1).jpg"), (2, True, "그림.jpg"), (3, False, "")]
    assert st["rows"][0][3] == os.path.getsize(st["rows"][0][2]) and st["rows"][0][4] and "열지 못했어요" in st["rows"][3][5]
    with Image.open(st["rows"][0][2]) as im:
        assert im.size == (32, 24) and im.format == "JPEG"
    # 원본: 바꾼 것만 보관함으로, 게임 폴더 안의 것은 그대로
    assert not os.path.exists(ps[0]) and not os.path.exists(ps[1]) and os.path.exists(ps[2]) and os.path.exists(bad)
    assert st["moved"] == [0, 1] and "원본 2개를 보관함으로 옮겼어요" in st["note"] and "1개는 그대로" in st["note"] and "게임" in st["note"]
    assert cl.ask("convert.status", {"after": 3})["result"]["rows"] == st["rows"][3:]
    d = cl.ask("convert.details", {"path": ps[0], "dst": st["rows"][0][2]})["result"]
    rows = {x[0]: x[1:] for x in d["rows"]}
    assert rows["해상도"] == ["64×48", "32×24", True] and f"({st['rows'][0][4]}%)" in rows["용량"][1], "원본을 옮긴 뒤에도 비교"
    b = cl.ask("history.list")["result"]["items"][0]
    assert b["id"] == st["batch"] and b["kind"] == "convert"
    assert _job(cl, "history.restore", {"batches": [st["batch"]], "confirmed": True})["result"]["ok"] == 2
    assert all(os.path.exists(p) for p in ps)
    # 비교: 원본·새 파일
    d = cl.ask("convert.details", {"path": ps[0], "dst": st["rows"][0][2]})["result"]
    rows = {x[0]: x[1:] for x in d["rows"]}
    assert rows["해상도"] == ["64×48", "32×24", True] and rows["형식"] == ["PNG", "JPG", True] and rows["색"][2] is False and "%" in rows["용량"][1]
    assert d["tracks"] == []


def test_run_keeps_originals_by_default_and_other_folder(world):
    cl, tmp, _j = world
    p = _pic(tmp / "a.png")
    os.makedirs(tmp / "모을 곳")
    ev = _job(cl, "convert.run", {"paths": [p], "image": {"format": "webp"}, "out_dir": str(tmp / "모을 곳"), "confirmed": True})
    assert ev["result"] == {"ok": 1, "bad": 0, "note": "", "batch": ""}
    assert os.path.exists(p) and os.listdir(tmp / "모을 곳") == ["a.webp"]


def test_stop_and_busy(world, monkeypatch):
    """중지하면 하던 파일까지만. 결과는 convert.status 에 남는다. 방주 창이 하는 중이면 시작하지 않는다."""
    cl, tmp, _j = world
    ps = [_pic(tmp / "p" / f"{i}.png") for i in range(6)]
    real = convert.convert_image

    def slow(*a):
        time.sleep(0.15)
        return real(*a)

    monkeypatch.setattr(convert, "convert_image", slow)
    args = {"paths": ps, "move_originals": True, "confirmed": True}
    job = cl.ask("convert.run", args)["result"]["job"]
    assert cl.ask("convert.run", args)["error"]["code"] == "busy"
    assert cl.wait_for(lambda m: m.get("job") == job and m.get("done", 0) >= 100)
    assert convertjob.busy() and cl.ask("job.cancel", {"job": job})["result"]["cancelled"]
    ev = cl.wait_for(lambda m: m.get("job") == job and m["event"] == "job.failed")
    assert ev["error"]["code"] == "cancelled"
    st = cl.ask("convert.status")["result"]
    assert st["state"] == "stopped" and 1 <= len(st["rows"]) < 6 and not convertjob.busy()
    n = len(st["rows"])
    assert [os.path.exists(p) for p in ps] == [False] * n + [True] * (6 - n), "바꾼 것의 원본만 옮긴다"
    # 방주 창이 하는 중
    convertjob._running.acquire()
    try:
        r = cl.ask("convert.run", {"paths": [ps[-1]], "confirmed": True})
        assert r["error"]["code"] == "busy" and "방주 창" in r["error"]["message"]
    finally:
        convertjob._running.release()


@need_ffmpeg
def test_video_tracks_and_stop(world):
    cl, tmp, _j = world
    a, b = _video(tmp / "1화.mkv"), _video(tmp / "2화.mkv", langs=("eng",))
    r = cl.ask("convert.info", {"paths": [a, b]})["result"]
    assert r["rows"][0]["sounds"] == 2 and r["rows"][0]["langs"] == ["eng", "jpn"] and "160×120" in r["rows"][0]["desc"]
    assert r["lang_names"] == {"eng": "영어", "jpn": "일본어"}
    # 규칙대로 했을 때 → 이 파일만 따로
    d = cl.ask("convert.details", {"path": a, "audio": "lang_first", "audio_lang": "jpn"})["result"]
    assert [t["index"] for t in d["tracks"]] == [1, 0] and d["keep"] == 2 and "일본어(2번)" in d["text"]
    d = cl.ask("convert.details", {"path": a, "tracks": [1]})["result"]
    assert [t["index"] for t in d["tracks"]] == [1, 0] and d["keep"] == 1 and "1개를 담고" in d["text"]
    ev = _job(cl, "convert.run", {"paths": [a, b], "media": {"preset": "copy_mkv", "audio": "lang_first", "audio_lang": "jpn"},
                                  "tracks": {a: [1]}, "confirmed": True})
    assert ev["result"]["ok"] == 2
    rows = cl.ask("convert.status")["result"]["rows"]
    assert [x.lang for x in convert.probe_info(ffmpeg, rows[0][2]).audio] == ["jpn"] and "1개만" in rows[0][5]
    assert [x.lang for x in convert.probe_info(ffmpeg, rows[1][2]).audio] == ["eng"] and "일본어 소리가 없어서" in rows[1][5]
    d = cl.ask("convert.details", {"path": a, "dst": rows[0][2]})["result"]
    assert next(x for x in d["rows"] if x[0] == "소리 2")[3] is True
    # 하다가 중지: 만들다 만 새 파일은 지우고 원본은 그대로
    long = _video(tmp / "긴 것.mkv", secs=40)
    before = sorted(os.listdir(tmp))
    job = cl.ask("convert.run", {"paths": [long], "media": {"preset": "h265", "size": "up:2160"}, "move_originals": True, "confirmed": True})["result"]["job"]
    assert cl.wait_for(lambda m: m.get("job") == job)
    time.sleep(0.6)
    cl.ask("job.cancel", {"job": job})
    assert cl.wait_for(lambda m: m.get("job") == job and m["event"] == "job.failed")["error"]["code"] == "cancelled"
    st = cl.ask("convert.status")["result"]
    assert st["state"] == "stopped" and st["rows"][0][5] == convert.STOPPED
    assert sorted(os.listdir(tmp)) == before


@need_ffmpeg
@pytest.mark.skipif(os.name == "nt", reason="윈도우 시험기의 ffmpeg(choco)가 바로 이런 프로그램이라 위 시험이 본다")
def test_stop_ends_what_ffmpeg_started(tmp_path, monkeypatch):
    """진짜 ffmpeg 를 대신 켜 주는 작은 프로그램이어도, 중지하면 진짜 ffmpeg 까지 끝나고 만들다 만 파일이 안 남는다."""
    shim = tmp_path / "ffmpeg"
    shim.write_text(f'#!/bin/sh\n"{ffmpeg}" "$@" &\nwait $!\n')
    shim.chmod(0o755)
    src = _video(tmp_path / "긴 것.mkv", secs=40)
    monkeypatch.setattr(convert, "find_ffmpeg", lambda: str(shim))
    dst = str(tmp_path / "긴 것.mp4")
    n = [0]

    def cancelled():
        n[0] += 1
        return n[0] > 8

    with pytest.raises(convert.ConvertError, match=convert.STOPPED):
        convert.convert_media(src, dst, convert.MediaOptions(preset="h265", height=2160, upscale=True), cancelled=cancelled)
    time.sleep(0.8)
    assert not os.path.exists(dst)
    ps = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True).stdout
    assert dst not in ps, "뒤에서 계속 도는 것이 없다"


# ------------------------------------------------------------ 방주 창도 같은 것으로
def test_window_and_order_make_the_same_files(world, monkeypatch):
    from bangju.settings import Settings
    from bangju.ui import convert_tab

    cl, tmp, make = world
    monkeypatch.setattr(convert_tab, "open_journal", make)
    monkeypatch.setattr(gamecache, "folders", lambda: [str(tmp / "창" / "게임"), str(tmp / "모아" / "게임")])
    out = {}
    for who in ("창", "모아"):
        ps = [_pic(tmp / who / "가.png", (80, 40)), _pic(tmp / who / "게임" / "나.png")]
        bad = tmp / who / "깨짐.png"
        bad.write_bytes(b"nope")
        ps.append(str(bad))
        if who == "창":
            w = convert_tab.ConvertTab(Settings())
            w.add_paths(ps)
            w.img_fmt.setCurrentIndex(w.img_fmt.findData("webp"))
            w.img_side.setCurrentIndex(w.img_side.findData("scale:0.25"))
            w.move_originals.setChecked(True)
            w._start()
            assert _wait(cl.app, lambda: not w._busy() and w.btn_start.isEnabled())
            assert w.tree.topLevelItem(0).text(4).startswith("→ 가.webp (") and "원본의" in w.tree.topLevelItem(0).text(4)
            assert "2개를 바꿨어요. 못 바꾼 것 1개. 원본 1개를 보관함으로" in w.status.text() and "1개는 그대로" in w.status.text()
            w.tree.setCurrentItem(w.tree.topLevelItem(1))
            _wait(cl.app, lambda: bool(w.dst_rows.get(winfs.norm(ps[1]))))
            w._show_details()
            cells = {w.cmp.topLevelItem(i).text(0): w.cmp.topLevelItem(i).text(2) for i in range(w.cmp.topLevelItemCount())}
            assert cells["해상도"] == "16×12" and cells["형식"] == "WEBP"
            w.shutdown()
            w.deleteLater()
        else:
            _job(cl, "convert.run", {"paths": ps, "image": {"format": "webp", "size": "scale:0.25"}, "move_originals": True, "confirmed": True})
        out[who] = {os.path.relpath(os.path.join(d, f), tmp / who): os.path.getsize(os.path.join(d, f))
                    for d, _s, fs in os.walk(tmp / who) for f in fs}
    assert out["창"] == out["모아"] and set(out["창"]) == {"가.webp", os.path.join("게임", "나.webp"), os.path.join("게임", "나.png"), "깨짐.png"}


def test_window_waits_for_moa(world, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from bangju.settings import Settings
    from bangju.ui.convert_tab import ConvertTab

    cl, tmp, _j = world
    said = []
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda _p, _t, text, *a: said.append(text)))
    w = ConvertTab(Settings())
    w.add_paths([_pic(tmp / "a.png")])
    convertjob._running.acquire()
    try:
        w._start()
        assert "모아에서" in said[0] and not w._busy() and not os.path.exists(tmp / "a.jpg")
    finally:
        convertjob._running.release()
    w.shutdown()
    w.deleteLater()
