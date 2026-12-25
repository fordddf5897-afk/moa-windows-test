"""진짜 Everything 으로 [파일 찾기] 주문을 시험한다 (1.12.0). 윈도우 시험에서 따로 한 번:
Everything을 깐 뒤에 이 파일만 돌린다 — 다른 시험 도중에 Everything이 켜지지 않게."""

import os
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bangju.core import everything as ev  # noqa: E402

from test_130 import Client, counter  # noqa: E402,F401

pytestmark = pytest.mark.skipif(os.name != "nt" or not ev.find_exe(), reason="Everything이 깔린 윈도우에서만")


def _names(r):
    assert r["ok"], r
    return [x["name"] for x in r["result"]["rows"]]


def _gone() -> bool:
    t = time.time()
    while ev.is_running() and time.time() - t < 30:
        time.sleep(0.3)
    return not ev.is_running()


def test_find_with_real_everything(counter, tmp_path):
    app, c = counter
    base = tmp_path / "찾기 시험 폴더"
    for n, size in (("bjfind 하나.txt", 10), ("bjfind 둘.mp4", 3000), ("아래/bjfind 셋.mp4", 200), ("아래/딴것.txt", 5),
                    ("BJFIND넷.TXT", 40)):
        p = base / n
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x" * size)
    cl = Client(app, c.test_name)
    try:
        st = cl.ask("search.start", secs=60)
        assert st["ok"], st
        t = time.time()
        say = -99.0
        while not st["result"]["ready"] and time.time() - t < 300:  # 막 깔았으면 드라이브 목록을 처음부터 만든다
            if time.time() - say > 10:
                say = time.time()
                try:
                    direct = ev.query("", 1, timeout=4).total
                except ev.EverythingError as e:
                    direct = str(e)
                print(f"{time.time() - t:5.0f}초 읽음 {ev.is_db_loaded()} 관리자 {ev.is_admin()} 서비스 {ev.service_state()} 바로 물으면 {direct}")
            time.sleep(1)
            st = cl.ask("search.status")
        st = st["result"]
        print("Everything", st, f"{time.time() - t:.0f}초")
        assert st["ready"] and st["total"] > 1000
        ask = lambda **a: cl.ask("search.find", a)  # noqa: E731
        t = time.time()
        while len(_names(ask(text="bjfind"))) < 4 and time.time() - t < 30:  # 방금 만든 파일이 색인에 들어올 때까지
            time.sleep(0.5)
        f = str(base)
        assert sorted(_names(ask(text="bjfind"))) == sorted(["bjfind 하나.txt", "bjfind 둘.mp4", "bjfind 셋.mp4", "BJFIND넷.TXT"])
        assert _names(ask(text="bjfind", sort="size", desc=True)) == ["bjfind 둘.mp4", "bjfind 셋.mp4", "BJFIND넷.TXT", "bjfind 하나.txt"]
        r = ask(text="bjfind", sort="size", limit=1, offset=1)["result"]
        assert r["total"] == 4 and r["rows"][0]["name"] == "BJFIND넷.TXT" and r["rows"][0]["size"] == 40
        print("필터 단어 video: 로 물으면", ev.query("video: bjfind").total, "· ext: 로", ev.query("ext:mp4 bjfind").total)
        assert sorted(_names(ask(text="bjfind", kind="video"))) == sorted(["bjfind 둘.mp4", "bjfind 셋.mp4"])
        assert len(_names(ask(text="bjfind", folder=f))) == 4
        assert sorted(_names(ask(text="bjfind", folder=f, deep=False))) == sorted(["bjfind 하나.txt", "bjfind 둘.mp4", "BJFIND넷.TXT"])
        assert _names(ask(text="bjfind", folder=f + "\\아래", kind="video")) == ["bjfind 셋.mp4"]
        assert _names(ask(text="BJFIND", folder=f.upper() if f.upper() != f else f, case=True)) == ["BJFIND넷.TXT"]
        assert _names(ask(text="^bjfind [가-힣]\\.mp4$", regex=True, folder=f, deep=False)) == ["bjfind 둘.mp4"]
        assert sorted(_names(ask(text="^bjfind [가-힣]\\.mp4$", regex=True, kind="file"))) == sorted(["bjfind 둘.mp4", "bjfind 셋.mp4"])
        assert _names(ask(text="아래", kind="folder", folder=f)) == ["아래"]
        assert _names(ask(text="^bjfind 셋", regex=True, kind="video")) == ["bjfind 셋.mp4"]
        assert _names(ask(text="^bjfind 둘", regex=True)) == ["bjfind 둘.mp4"]
        assert _names(ask(text="아래 셋", folder=f, path=True)) == ["bjfind 셋.mp4"]
        r = ask(text="없는이름임", folder=f)["result"]
        assert r["total"] == 0 and r["indexed"] is True
        # 폴더 안 보기는 디스크에서
        r = ask(folder=f)["result"]
        assert r["engine"] == "folder" and r["rows"][0]["name"] == "아래" and r["total"] == 4
        # 끄고 → 꺼졌다고 알려 주고 → 방주가 켜면 방주 것
        ev.stop()
        assert _gone()
        assert ask(text="bjfind")["result"]["engine"] == "off"
        t = time.time()
        st = cl.ask("search.start", secs=60)
        while st["ok"] and not st["result"]["ready"] and time.time() - t < 120:
            time.sleep(1)
            st = cl.ask("search.status")
        print("다시 켜기", st, f"{time.time() - t:.1f}초")
        assert st["ok"] and st["result"]["ready"] and st["result"]["ours"]
        assert len(_names(ask(text="bjfind", folder=f))) == 4
    finally:
        cl.close()
        ev.stop_ours()
    assert _gone(), "방주가 켠 것은 같이 꺼진다"
