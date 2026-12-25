"""1.5.0: 로드맵 A 3단계 — 게임 압축 보관(7-Zip 압축·시험·풀기·바뀐 것만 넣기), 세이브 위치 찾기,
게임 인식 범위, 게임 목록 저장, 계산대 games.* 주문, 영구 삭제 확인 창."""

import json
import os
import pathlib

import pytest

from bangju.core import gamearchive, gamelib, gamesaves, journal, winfs

needs_7z = pytest.mark.skipif(not gamelib.seven_zip(), reason="7-Zip 없음")


def _w(path, data=b"x"):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))


def _mv_game(root: pathlib.Path, name="용사 이야기") -> pathlib.Path:
    g = root / name
    _w(g / "Game.exe", b"MZ" * 3000)
    _w(g / "nw.dll", b"N" * 100)
    _w(g / "www" / "js" / "rpg_core.js", "core")
    _w(g / "www" / "data" / "System.json", json.dumps({"gameTitle": name}))
    _w(g / "www" / "img" / "그림 1.png", os.urandom(3000))
    _w(g / "www" / "save" / "file1.rpgsave", "save1")
    _w(g / ".숨김" / "x.txt", "hidden")
    _w(g / "-dash.txt", "dash")
    (g / "빈 폴더").mkdir()
    return g


def _game(path) -> gamelib.Game:
    lib = gamelib.scan_library([str(pathlib.Path(path).parent)])
    found = [g for g in lib.games if winfs.norm(g.path) == winfs.norm(str(path))]
    assert found, [g.path for g in lib.games]
    return found[0]


@pytest.fixture
def env(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("BANGJU_DATA_DIR", str(data))
    monkeypatch.setenv("APPDATA", str(tmp_path / "home" / "AppData" / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "home" / "AppData" / "Local"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setattr(gamesaves, "documents_dir", lambda: str(tmp_path / "home" / "Documents"))
    monkeypatch.setattr(gamearchive, "_running_in", lambda folder: [])
    db = str(data / "journal.db")
    drive = tmp_path / "drive"

    def jr():
        return journal.Journal(db, "_정리대기", root_override=str(drive))

    games = tmp_path / "games"
    games.mkdir()
    store = tmp_path / "압축본"
    return {"tmp": tmp_path, "jr": jr, "games": games, "store": store, "drive": drive}


# ------------------------------------------------------------ 압축 보관·풀기
@needs_7z
def test_archive_then_unpack_round_trip(env):
    gdir = _mv_game(env["games"])
    want = gamearchive.folder_listing(str(gdir))
    g = _game(gdir)
    steps = []
    res = gamearchive.archive_game(g, str(env["store"]), open_journal=env["jr"],
                                   progress=lambda d, t, s: steps.append((d, s)))
    arc = res["archive"]
    assert os.path.isfile(arc) and arc.endswith("용사 이야기.7z")
    assert not os.path.exists(arc + ".part")
    assert res["moved"] and not gdir.exists(), "원래 폴더는 보관함으로"
    assert any("압축하는 중" in s for _, s in steps) and any("시험" in s for _, s in steps)
    # 압축본 = 원래 폴더 (숨김·'-' 이름·한글 포함), 빈 폴더도 들어 있다
    assert gamearchive.archive_listing(arc) == want
    info = gamearchive.read_info(gamearchive.info_path(arc))
    assert info["format"] == "bangju-game" and info["path"] == str(gdir) and info["exe"] == "Game.exe"
    assert info["engine"] == "쯔구르 MV" and info["files"] == len(want)
    # 보관함에 기록되어 [기록]에서 되돌릴 수 있다
    j = env["jr"]()
    b = j.batches()[0]
    assert b.kind == "games" and "게임 압축 보관" in b.title
    j.close()
    # 목록
    lst = gamearchive.list_archived()
    assert [a.archive for a in lst] == [arc] and not lst[0].unpacked
    # 풀기 → 원래 위치, 압축본은 그대로
    out = gamearchive.unpack(arc)
    assert out["path"] == str(gdir) and out["exe"] == str(gdir / "Game.exe")
    assert gamearchive.folder_listing(str(gdir)) == want
    assert (gdir / "빈 폴더").is_dir()
    assert os.path.isfile(arc)
    assert not [n for n in os.listdir(env["games"]) if n.startswith(gamearchive.TMP_PREFIX)]
    assert gamearchive.list_archived()[0].unpacked


@needs_7z
def test_archive_again_puts_only_changes(env):
    gdir = _mv_game(env["games"])
    g = _game(gdir)
    arc = gamearchive.archive_game(g, str(env["store"]), open_journal=env["jr"])["archive"]
    first = gamearchive.read_info(gamearchive.info_path(arc))
    gamearchive.unpack(arc)
    # 놀다가 세이브가 바뀌고 새로 생김, 파일 하나 지워짐
    _w(gdir / "www" / "save" / "file1.rpgsave", "save1 바뀜")
    _w(gdir / "www" / "save" / "file2.rpgsave", "save2")
    os.remove(gdir / "-dash.txt")
    want = gamearchive.folder_listing(str(gdir))
    res = gamearchive.archive_game(_game(gdir), str(env["store"]), open_journal=env["jr"])
    assert res["archive"] == arc and res["updated"]
    assert gamearchive.archive_listing(arc) == want
    info = gamearchive.read_info(gamearchive.info_path(arc))
    assert info["archived"] == first["archived"] and info["files"] == len(want)
    assert not gdir.exists()
    gamearchive.unpack(arc)
    assert (gdir / "www" / "save" / "file1.rpgsave").read_text(encoding="utf-8") == "save1 바뀜"
    assert not (gdir / "-dash.txt").exists()


@needs_7z
def test_cancel_and_mismatch_keep_original(env, monkeypatch):
    gdir = _mv_game(env["games"])
    g = _game(gdir)
    with pytest.raises(gamearchive.Refused) as e:
        gamearchive.archive_game(g, str(env["store"]), open_journal=env["jr"], cancel=lambda: True)
    assert e.value.code == "cancelled"
    assert gdir.is_dir() and not list(env["store"].glob("*.part")) and not list(env["store"].glob("*.7z"))

    real = gamearchive.archive_listing
    monkeypatch.setattr(gamearchive, "archive_listing",
                        lambda arc: {k: v for k, v in real(arc).items() if "rpg_core" not in k})
    with pytest.raises(gamearchive.Refused) as e:
        gamearchive.archive_game(g, str(env["store"]), open_journal=env["jr"])
    assert e.value.code == "failed" and "rpg_core.js" in e.value.message
    assert gdir.is_dir() and gamearchive.folder_listing(str(gdir))
    assert not list(env["store"].glob("*.part")) and not list(env["store"].glob("*.7z"))
    j = env["jr"]()
    assert j.batches() == []
    j.close()


@needs_7z
def test_unpack_refuses_existing_and_cleans_tmp(env, monkeypatch):
    gdir = _mv_game(env["games"])
    arc = gamearchive.archive_game(_game(gdir), str(env["store"]), open_journal=env["jr"])["archive"]
    gdir.mkdir()
    _w(gdir / "다른 것.txt", "keep")
    with pytest.raises(gamearchive.Refused) as e:
        gamearchive.unpack(arc)
    assert e.value.code == "exists"
    assert (gdir / "다른 것.txt").read_text(encoding="utf-8") == "keep"
    # 다른 자리로 풀기 + 풀다 중지하면 임시 폴더만 지운다
    other = env["games"] / "다른 자리"
    with pytest.raises(gamearchive.Refused) as e:
        gamearchive.unpack(arc, target=str(other), cancel=lambda: True)
    assert e.value.code == "cancelled" and not other.exists()
    assert not [n for n in os.listdir(env["games"]) if n.startswith(gamearchive.TMP_PREFIX)]
    out = gamearchive.unpack(arc, target=str(other))
    assert (other / "Game.exe").is_file() and out["exe"] == str(other / "Game.exe")


def test_blocked_reasons(env, monkeypatch):
    gdir = _mv_game(env["games"])
    g = _game(gdir)
    assert gamearchive.block_reason(g) is None
    g.steam_managed = True
    assert "Steam" in gamearchive.block_reason(g)
    g.steam_managed = False
    g.installer = str(gdir / "unins000.exe")
    assert "설치형" in gamearchive.block_reason(g)
    g.installer = None
    (gdir / ".egstore").mkdir()
    assert "Epic" in gamearchive.block_reason(g)
    (gdir / ".egstore").rmdir()
    monkeypatch.setattr(gamearchive, "_running_in", lambda folder: ["Game.exe"])
    assert "실행 중" in gamearchive.block_reason(g)
    assert gamearchive.block_reason(g, check_running=False) is None
    if gamelib.seven_zip():
        with pytest.raises(gamearchive.Refused) as e:
            gamearchive.archive_game(g, str(env["store"]), open_journal=env["jr"])
        assert e.value.code == "blocked" and gdir.is_dir()
        monkeypatch.setattr(gamearchive, "_running_in", lambda folder: [])
        with pytest.raises(gamearchive.Refused) as e:
            gamearchive.archive_game(g, str(gdir / "압축본"), open_journal=env["jr"])
        assert e.value.code == "bad_args"


def test_no_7zip_message(env, monkeypatch):
    monkeypatch.setattr(gamelib, "seven_zip", lambda: None)
    with pytest.raises(gamearchive.Refused) as e:
        gamearchive.seven()
    assert e.value.code == "no_7zip" and "7-Zip" in e.value.message


def test_archive_name_does_not_take_other_games_archive(env):
    store = env["store"]
    store.mkdir()
    (store / "용사 이야기.7z").write_bytes(b"other")
    gamearchive.write_info(gamearchive.info_path(str(store / "용사 이야기.7z")),
                           {"format": "bangju-game", "path": str(env["tmp"] / "딴 곳" / "용사 이야기")})
    gdir = _mv_game(env["games"])
    g = _game(gdir)
    assert gamearchive.archive_file_for(g, str(store)).endswith("용사 이야기 (2).7z")
    gamearchive.write_info(gamearchive.info_path(str(store / "용사 이야기 (2).7z")),
                           {"format": "bangju-game", "path": str(gdir)})
    (store / "용사 이야기 (2).7z").write_bytes(b"mine")
    assert gamearchive.archive_file_for(g, str(store)).endswith("용사 이야기 (2).7z")


def test_list_archived_drops_missing(env):
    store = env["store"]
    store.mkdir()
    a = store / "A.7z"
    a.write_bytes(b"a")
    gamearchive.write_info(gamearchive.info_path(str(a)), {"format": "bangju-game", "name": "A", "path": "x"})
    gamearchive.remember(str(a))
    b = store / "B.7z"  # 정보 파일 없음 → 방주 것이 아님
    b.write_bytes(b"b")
    assert [x.archive for x in gamearchive.list_archived([str(store)])] == [str(a)]
    os.remove(a)
    assert gamearchive.list_archived() == []
    assert gamearchive._read_index() == []


def test_clean_leftovers_only_own_old_tmp(env):
    root = env["games"]
    own = root / (gamearchive.TMP_PREFIX + "abcd")
    own.mkdir()
    _w(own / "f.txt", "x")
    other = root / "내 폴더"
    other.mkdir()
    old = 1_000_000_000
    os.utime(own, (old, old))
    os.utime(other, (old, old))
    assert gamearchive.clean_leftovers([str(root)]) == 1
    assert not own.exists() and other.exists()


# ------------------------------------------------------------ 세이브 위치
def test_save_places(env):
    home = env["tmp"] / "home"
    games = env["games"]
    # 쯔구르 MV: 게임 폴더 안
    mv = _game(_mv_game(games))
    places = gamesaves.save_places(mv)
    assert [(p.where, p.sure) for p in places] == [("게임 폴더 안", "확실")]
    assert places[0].path.endswith(os.path.join("www", "save")) and places[0].files == 1
    # Ren'Py: AppData\Roaming\RenPy\<save_directory>
    ren = games / "Ren 게임"
    _w(ren / "renpy" / "__init__.py", "")
    _w(ren / "game" / "options.rpy", 'define config.name = _("렌파이")\ndefine config.save_directory = "RenGame-1"\n')
    _w(home / "AppData" / "Roaming" / "RenPy" / "RenGame-1" / "1-1-LT1.save", "rs")
    p = {x.where: x for x in gamesaves.save_places(_game(ren))}
    assert p["AppData\\Roaming\\RenPy"].sure == "확실" and p["AppData\\Roaming\\RenPy"].files == 1
    # Unity: LocalLow\회사\제품
    un = games / "유니티 게임"
    _w(un / "UnityPlayer.dll", "u")
    _w(un / "Game.exe", "e")
    _w(un / "Game_Data" / "app.info", "My Studio\nSpace Cat\n")
    _w(home / "AppData" / "LocalLow" / "My Studio" / "Space Cat" / "save.dat", "s")
    p = gamesaves.save_places(_game(un))
    assert any(x.where == "AppData\\LocalLow" and x.path.endswith(os.path.join("My Studio", "Space Cat"))
               and x.sure == "확실" for x in p)
    # 이름 맞추기: 문서\My Games\<게임 이름> → 아마. 흔한 이름(Game)은 맞추지 않는다
    _w(home / "Documents" / "My Games" / "용사 이야기" / "s.sav", "s")
    _w(home / "AppData" / "Roaming" / "Game" / "x.dat", "x")
    p = gamesaves.save_places(mv)
    assert [(x.where, x.sure) for x in p] == [("게임 폴더 안", "확실"), ("문서\\My Games", "아마")]
    assert not any(x.path.endswith(os.path.join("Roaming", "Game")) for x in p)


def test_save_places_steam_userdata(env, monkeypatch):
    ud = env["tmp"] / "Steam" / "userdata"
    _w(ud / "12345" / "480" / "remote" / "save.bin", "s")
    monkeypatch.setattr(gamesaves, "steam_userdata_dirs", lambda: [str(ud)])
    gdir = _mv_game(env["games"], "스팀 게임")
    _w(gdir / "steam_appid.txt", "480")
    p = gamesaves.save_places(_game(gdir))
    assert any(x.where == "Steam userdata" and x.path == str(ud / "12345" / "480") for x in p)


# ------------------------------------------------------------ 계산대 주문 (모아가 보내는 것)
from test_130 import Client, counter  # noqa: E402,F401 — counter 는 고정 장치
from test_140 import _job_end, _pump, world  # noqa: E402,F401 — world 는 고정 장치


@pytest.fixture
def gworld(world, tmp_path, monkeypatch):
    """world(가짜 휴지통·보관함은 tmp) + 게임 폴더 + 압축 보관도 같은 기록으로."""
    app, c, make, sent, jr = world
    from bangju.engine.menu import games as gm

    monkeypatch.setattr(gm, "_journal", jr)
    monkeypatch.setattr(gamearchive, "_running_in", lambda folder: [])
    monkeypatch.setattr(gamesaves, "documents_dir", lambda: str(tmp_path / "home" / "Documents"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "home" / "AppData" / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "home" / "AppData" / "Local"))
    games = tmp_path / "games"
    games.mkdir()
    return app, c, make, jr, games, tmp_path / "압축본"


def _done(cl, rep, secs=60.0):
    assert rep["ok"], rep
    end = _job_end(cl, rep["result"]["job"], secs)
    return end


@needs_7z
def test_counter_games_list_archive_unpack(gworld, monkeypatch):
    app, c, make, jr, games, store = gworld
    gdir = _mv_game(games)
    steam = games / "스팀 게임"
    _w(steam / "Game.exe", b"MZ" * 10)
    _w(steam / "steam_api.dll", "s")
    _w(steam / "unins000.exe", "u")
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    card = {m["cmd"]: m for m in cl.ask("hello", {"client": "moa"})["result"]["menu"]}
    assert {"games.list", "games.archive", "games.unpack", "games.archive_dir", "history.purge"} <= set(card)
    assert card["history.purge"]["who"] == "person" and "who" not in card["games.archive"]
    assert card["games.archive"]["changes"] == "files" and card["games.archive"]["long"]
    # 찾기 → 기억 → 목록
    end = _done(cl, cl.ask("games.scan", {"roots": [str(games)]}))
    assert end["event"] == "job.done" and len(end["result"]["items"]) == 2
    assert cl.wait_for(lambda m: m.get("event") == "changed" and m.get("what") == "games", 5)
    r = cl.ask("games.list")["result"]
    rows = {g["name"]: g for g in r["games"]}
    mv = rows["용사 이야기"]
    assert mv["state"] == "folder" and mv["can_archive"] and mv["engine"] == "쯔구르 MV" and not mv["running"]
    assert mv["saves"][0]["where"] == "게임 폴더 안" and mv["exe"] == str(gdir / "Game.exe")
    st = rows["스팀 게임"]
    assert not st["can_archive"] and "설치형" in st["why"] and st["platform"] == "스팀"
    assert r["archive_dir"] == "" and r["seven_zip"]
    # 실행 중이면 안 됨 (까닭)
    monkeypatch.setattr("bangju.core.gamecache.running_exes", lambda: [str(gdir / "Game.exe")])
    mv2 = {g["name"]: g for g in cl.ask("games.list")["result"]["games"]}["용사 이야기"]
    assert mv2["running"] and not mv2["can_archive"] and "실행 중" in mv2["why"]
    monkeypatch.setattr("bangju.core.gamecache.running_exes", lambda: [])
    # 압축 보관: 확인 없으면 needs_confirm, 폴더를 안 골랐으면 reason no_dir
    assert cl.ask("games.archive", {"path": str(gdir)})["error"]["code"] == "needs_confirm"
    e = cl.ask("games.archive", {"path": str(gdir), "confirmed": True})["error"]
    assert e["code"] == "bad_args" and e["reason"] == "no_dir"
    e = cl.ask("games.archive", {"path": str(steam), "dest": str(store), "confirmed": True})
    end = _done(cl, e)
    assert end["event"] == "job.failed" and end["error"]["reason"] == "blocked" and steam.is_dir()
    end = _done(cl, cl.ask("games.archive", {"path": str(gdir), "dest": str(store), "confirmed": True}))
    assert end["event"] == "job.done", end
    res = end["result"]
    assert res["moved"] and res["saves"] == 1 and os.path.isfile(res["saves_zip"]) and not gdir.exists()
    r = cl.ask("games.list")["result"]
    assert r["archive_dir"] == str(store)
    mv = {g["name"]: g for g in r["games"]}["용사 이야기"]
    assert mv["state"] == "archived" and mv["can_unpack"] and not mv["can_archive"]
    assert mv["archive"]["archive"] == res["archive"] and mv["archive"]["archive_size"] > 0
    h = cl.ask("history.list")["result"]["items"][0]
    assert "게임 압축 보관: 용사 이야기" == h["title"] and h["places"]["held"]["count"] == 1
    # 풀기 → 풀려 있음, 같은 이름이 있으면 reason exists
    end = _done(cl, cl.ask("games.unpack", {"archive": res["archive"], "confirmed": True}))
    assert end["event"] == "job.done" and end["result"]["exe"] == str(gdir / "Game.exe")
    mv = {g["name"]: g for g in cl.ask("games.list")["result"]["games"]}["용사 이야기"]
    assert mv["state"] == "unpacked" and mv["can_archive"] and not mv["can_unpack"]
    end = _done(cl, cl.ask("games.unpack", {"archive": res["archive"], "confirmed": True}))
    assert end["event"] == "job.failed" and end["error"]["reason"] == "exists"
    # 다른 이름으로 풀기 → '이름 (2)', 이제 압축본은 그쪽 게임 것
    end = _done(cl, cl.ask("games.unpack", {"archive": res["archive"], "other_name": True, "confirmed": True}))
    assert end["event"] == "job.done" and end["result"]["path"] == str(gdir) + " (2)"
    rows = cl.ask("games.list")["result"]["games"]
    two = [g for g in rows if g["path"] == str(gdir) + " (2)"]
    assert two and two[0]["state"] == "unpacked" and r["archive_free"] != 0
    # 압축본 폴더 바꾸기
    other = store.parent / "다른 압축본"
    assert cl.ask("games.archive_dir", {"path": str(other)})["result"]["archive_dir"] == str(other)
    assert cl.ask("games.archive_dir", {"path": "상대 경로"})["error"]["code"] == "bad_args"


@needs_7z
def test_counter_games_busy_and_cancel(gworld, monkeypatch):
    app, c, make, jr, games, store = gworld
    gdir = _mv_game(games)
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    import threading as _t

    gate = _t.Event()
    real = gamearchive.run7

    def slow(args, **kw):
        gate.wait(10)
        return real(args, **kw)

    monkeypatch.setattr(gamearchive, "run7", slow)
    j1 = cl.ask("games.archive", {"path": str(gdir), "dest": str(store), "confirmed": True})["result"]["job"]
    busy = cl.ask("games.unpack", {"archive": str(store / "x.7z"), "confirmed": True})
    assert busy["error"]["code"] in ("not_found", "busy")
    _w(store / "x.7z", "x")
    busy = cl.ask("games.unpack", {"archive": str(store / "x.7z"), "confirmed": True})
    assert busy["error"]["code"] == "busy" and "게임 압축 보관" in busy["error"]["message"]
    assert cl.ask("job.cancel", {"job": j1})["ok"]
    gate.set()
    end = _job_end(cl, j1, 30)
    assert end["event"] == "job.failed" and end["error"]["code"] == "cancelled"
    assert gdir.is_dir() and not list(store.glob("*.part"))


@needs_7z
def test_cancel_while_checking_leaves_no_part_file(gworld, monkeypatch):
    """1.6.0: 압축은 끝나고 '압축본 시험 중'일 때 중지해도 만들다 만 .part 가 남지 않는다."""
    app, c, make, jr, games, store = gworld
    gdir = _mv_game(games)
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    import threading as _t

    real, at_test, gate = gamearchive.run7, _t.Event(), _t.Event()

    def run7(args, **kw):
        if args[0] == "t":
            at_test.set()
            gate.wait(10)
            if kw["cancel"]():  # 시험이 아주 빨리 끝나 버려도 늘 '시험하는 동안 중지'가 되게
                raise gamearchive.Refused("cancelled", "중지했어요.")
        return real(args, **kw)

    monkeypatch.setattr(gamearchive, "run7", run7)
    job = cl.ask("games.archive", {"path": str(gdir), "dest": str(store), "confirmed": True})["result"]["job"]
    assert at_test.wait(20) and list(store.glob("*.part"))
    assert cl.ask("job.cancel", {"job": job})["ok"]
    gate.set()
    end = _job_end(cl, job, 30)
    assert end["event"] == "job.failed" and end["error"]["code"] == "cancelled"
    assert gdir.is_dir() and not list(store.iterdir())


# ------------------------------------------------------------ 영구 삭제 (방주 확인 창)
def test_purge_needs_person_in_bangju_window(gworld):
    app, c, make, jr, games, store = gworld
    b, srcs, ids = make("영구", 3)
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    from bangju.core.journal import place_of

    def places():
        j = jr()
        try:
            return sorted(place_of(m) for m in j.moves(b))
        finally:
            j.close()

    # 확인 없이 → needs_confirm
    assert cl.ask("history.purge", {"moves": ids})["error"]["code"] == "needs_confirm"
    # 창을 띄울 수 없으면(confirmed 를 붙였어도) 지우지 않는다
    c.person_ask = None
    end = _done(cl, cl.ask("history.purge", {"moves": ids, "confirmed": True}))
    assert end["result"]["declined"] and end["result"]["ok"] == 0 and "띄울 수 없어서" in end["result"]["why"]
    assert places() == ["held"] * 3
    # 진짜 확인 창: [취소] → 그대로
    from bangju.ui import person_ask

    c.person_ask = person_ask.ask
    rep = cl.ask("history.purge", {"moves": ids[:2], "confirmed": True})
    jid = rep["result"]["job"]
    prog = cl.wait_for(lambda m: m.get("job") == jid and m.get("event") == "job.progress", 10)
    assert "방주 확인 창" in prog["text"]
    for _ in range(200):
        if person_ask.open_boxes():
            break
        _pump(app, 0.02)
    box = person_ask.open_boxes()[0]
    assert "파일 2개" in box.text() and "되돌릴 수 없어요" in box.text() and "보관함에서 2개" in box.text()
    assert box.defaultButton().text() == "취소"
    rep = cl.ask("job.cancel", {"job": jid})
    assert rep.get("error", {}).get("code") == "busy", (rep, c.jobs.listing(), person_ask.open_boxes())  # 창에서 골라야 한다
    box.defaultButton().click()
    end = _job_end(cl, jid, 10)
    assert end["event"] == "job.done" and end["result"]["declined"] and "취소" in end["result"]["why"]
    assert places() == ["held"] * 3 and all(p.exists() is False for p in srcs)
    # [영구 삭제] → 지워진다 (기록은 남고 '영구 삭제')
    jid = cl.ask("history.purge", {"moves": ids[:2], "confirmed": True})["result"]["job"]
    for _ in range(200):
        if person_ask.open_boxes():
            break
        _pump(app, 0.02)
    box = person_ask.open_boxes()[0]
    yes = next(b for b in box.buttons() if b.text() == "영구 삭제")
    yes.click()
    end = _job_end(cl, jid, 10)
    assert end["event"] == "job.done" and not end["result"]["declined"] and end["result"]["ok"] == 2
    assert places() == ["held", "purged", "purged"]
    # Esc(창 닫기)도 [취소]
    jid = cl.ask("history.purge", {"moves": ids[2:], "confirmed": True})["result"]["job"]
    for _ in range(200):
        if person_ask.open_boxes():
            break
        _pump(app, 0.02)
    person_ask.open_boxes()[0].reject()
    end = _job_end(cl, jid, 10)
    assert end["result"]["declined"] and places() == ["held", "purged", "purged"]
    # 영구 삭제한 것을 또 고르면 까닭
    end = _done(cl, cl.ask("history.purge", {"moves": ids[:2], "confirmed": True}))
    assert end["event"] == "job.failed" and "이미 영구 삭제" in end["error"]["message"]


def test_person_ask_times_out_as_cancel(counter):
    app, c = counter
    from bangju.ui import person_ask

    c.person_ask = person_ask.ask
    import threading as _t

    out = {}
    t = _t.Thread(target=lambda: out.update(c.ask_person({"title": "시험", "text": "?"}, timeout=0.3)))
    t.start()
    for _ in range(300):
        _pump(app, 0.01)
        if not t.is_alive():
            break
    t.join(5)
    assert out == {"answer": False, "error": ""} and not person_ask.open_boxes()


# ------------------------------------------------------------ 방주 창 [게임 관리] (계산대로 옮긴 게임 찾기)
from test_games import lib  # noqa: E402,F401 — lib 는 고정 장치


def _scan_key(r):
    games = sorted((g.path, g.name, g.engine, g.size, g.files, g.exe, sorted(g.saves), g.platform, g.installer,
                    g.steam_appid, g.steam_managed, round(g.last_save, 3), sorted(g.files_map.items()))
                   for g in r.lib.games)
    matches = sorted((m.archive.path, m.status, m.folder, m.matched_files, m.total_files, m.encoding)
                     for m in r.matches)
    pairs = sorted((p.a.path, p.b.path, round(p.similarity, 4), p.same, p.changed) for p in r.pairs)
    return games, matches, pairs, sorted(r.notes), sorted(a.path for a in r.lib.archives)


def test_window_scan_same_as_before(counter, lib, monkeypatch):
    """옮기기 전후 비교: 1.4 GameScanThread 결과 == 1.5 계산대 games.scan(full) 결과 (방주 창이 받는 것)."""
    app, c = counter
    tmp, root = lib
    from bangju.settings import Settings
    from bangju.ui.games_tab import GamesTab
    from bangju.ui.workers import GameScanThread

    s = Settings.load()
    s.game_folders = [str(root)]
    before = []
    t = GameScanThread(s, [str(root)])
    t.done.connect(before.append)
    t.run()  # 같은 스레드에서 바로
    assert before and before[0].matches and before[0].pairs
    tab = GamesTab(s)
    texts = []
    tab.status.setText = lambda x, _o=tab.status.setText: (texts.append(x), _o(x))
    tab.start_scan()
    assert tab.is_busy() and not tab.btn_scan.isEnabled()
    for _ in range(1000):
        _pump(app, 0.02)
        if not tab._scan_job:
            break
    assert tab.result is not None and not tab.is_busy() and tab.btn_scan.isEnabled()
    assert _scan_key(tab.result) == _scan_key(before[0])
    assert tab.game_list.topLevelItemCount() == len(before[0].lib.games)
    assert any(x.startswith("게임 ") for x in texts)
    # 계산대가 게임 목록을 기억했다 (모아 게임 탭이 이것을 본다)
    from bangju.core import gamecache

    assert len(gamecache.load()["games"]) == len(before[0].lib.games)
    # 모아가 게임 찾기를 하는 중이면 창은 기다리라고 알린다
    from bangju.engine import menu

    seen = []
    monkeypatch.setattr("bangju.ui.games_tab.QMessageBox.information", lambda *a: seen.append(a[-1]))
    import threading as _t

    gate = _t.Event()
    real = gamelib.scan_library
    monkeypatch.setattr(gamelib, "scan_library", lambda *a, **k: (gate.wait(10), real(*a, **k))[1])
    item = menu.items()["games.scan"]
    other = c.jobs.start(item, item.pre({"roots": [str(root)]}))
    tab.start_scan()
    assert seen and "게임 찾기" in seen[-1] and not tab._scan_job
    gate.set()
    for _ in range(500):
        _pump(app, 0.02)
        if not c.jobs.running("games"):
            break
    # 중지
    gate.clear()
    tab.start_scan()
    tab.stop_scan()
    gate.set()
    for _ in range(500):
        _pump(app, 0.02)
        if not tab._scan_job:
            break
    assert texts[-1] == "중지했어요." and tab.btn_scan.isEnabled()
    assert other.id


@needs_7z
def test_window_archive_and_unpack(gworld, monkeypatch):
    app, c, make, jr, games, store = gworld
    gdir = _mv_game(games)
    from PySide6.QtWidgets import QDialog, QMessageBox

    from bangju.settings import Settings
    from bangju.ui import games_tab as gt

    s = Settings.load()
    s.game_folders = [str(games)]
    tab = gt.GamesTab(s)
    tab.show()
    tab.start_scan()
    for _ in range(1000):
        _pump(app, 0.02)
        if not tab._scan_job:
            break
    g = tab.result.lib.games[0]
    shown = []
    monkeypatch.setattr(gt.QMessageBox, "information", lambda *a: shown.append(("info", a[2])))
    monkeypatch.setattr(gt.QMessageBox, "warning", lambda *a: shown.append(("warn", a[2])))
    monkeypatch.setattr(gt.QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(gt.QMessageBox, "exec", lambda self: shown.append(("box", self.text())) or 0)
    monkeypatch.setattr(gt.QFileDialog, "getExistingDirectory", lambda *a, **k: str(store))
    monkeypatch.setattr(gt.ArchiveGameDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    tab.archive_game(g)
    assert tab._arc_job and tab._arc_dlg is not None
    for _ in range(1500):
        _pump(app, 0.02)
        if not tab._arc_job:
            break
    assert not gdir.exists() and gamearchive.archive_dir() == str(store)
    assert any(k == "info" and "압축 보관했어요" in t and "보관함" in t for k, t in shown), shown
    assert tab.game_list.topLevelItemCount() == 0 and tab.packed_list.topLevelItemCount() == 1
    a = tab.packed_list.topLevelItem(0).data(0, gt.ROLE)
    assert tab.packed_list.topLevelItem(0).text(0).startswith("📦")
    # 풀기
    tab.unpack_archived(a)
    for _ in range(1500):
        _pump(app, 0.02)
        if not tab._arc_job:
            break
    assert (gdir / "Game.exe").is_file()
    assert any(k == "box" and "풀었어요" in t for k, t in shown)
    assert tab.packed_list.topLevelItem(0).text(4) == "풀려 있음" and tab.game_list.topLevelItemCount() == 1
    # 패널: 세이브 위치 + 압축본 있음
    panel = gt.GamePanel()
    g2 = tab.result.lib.games[0]
    panel.show_game(g2, tab.result)
    body = panel.body.toPlainText()
    assert "세이브 위치 1곳" in body and "게임 폴더 안" in body and "압축본이 있어요" in body
    assert panel.btns["archive"].isVisibleTo(panel)
    tab.hide()


# ------------------------------------------------------------ 알아보는 게임 늘림
def test_more_engines_and_bin_games(tmp_path):
    from bangju.core import games

    root = tmp_path / "g"
    cases = {
        "love": ([("game.exe", "e"), ("love.dll", "l"), ("lua51.dll", "l")], "LÖVE"),
        "mono": ([("Game.exe", "e"), ("MonoGame.Framework.dll", "m")], "MonoGame"),
        "fna": ([("Game.exe", "e"), ("FNA.dll", "f")], "FNA"),
        "xna": ([("Game.exe", "e"), ("Microsoft.Xna.Framework.dll", "x")], "XNA"),
        "ctf": ([("Game.exe", "e"), ("Modules/kcfile.mfx", "m")], "Clickteam Fusion"),
        "hsp": ([("start.exe", "e"), ("data.dpm", "d")], "HSP"),
        "cocos": ([("Game.exe", "e"), ("libcocos2d.dll", "c")], "Cocos2d-x"),
        "dos": ([("play.exe", "e"), ("dosbox.conf", "c")], "DOSBox (도스 게임)"),
        "scumm": ([("scummvm.exe", "e"), ("game.dat", "d")], "ScummVM"),
        "source": ([("hl2.exe", "e"), ("bin/engine.dll", "x")], "Source"),
        "air": ([("Game.exe", "e"), ("META-INF/AIR/application.xml", "a")], "Adobe AIR"),
        "flash": ([("Game.exe", "e"), ("game.swf", "f")], "Flash"),
        "il2cpp": ([("Game.exe", "e"), ("GameAssembly.dll", "g")], "Unity"),
    }
    for name, (files, _) in cases.items():
        for rel, data in files:
            _w(root / name / rel, data)
    # 실행 파일이 bin\x64 안에만 있는 게임 → 위 폴더가 게임
    _w(root / "빈 게임" / "bin" / "x64" / "Bin Game.exe", b"MZ" * 100)
    _w(root / "빈 게임" / "bin" / "x64" / "unins000.exe", "u")
    _w(root / "빈 게임" / "data" / "pack.dat", "d")
    _w(root / "빈 게임" / "save" / "1.sav", "s")  # 1.5.1: 엔진을 모르면 게임 표식이 있어야 게임
    lib = gamelib.scan_library([str(root)])
    by = {g.folder_name: g for g in lib.games}
    for name, (_files, engine) in cases.items():
        assert by[name].engine == engine, name
    bg = by["빈 게임"]
    assert bg.engine == "엔진 모름" and bg.exe == str(root / "빈 게임" / "bin" / "x64" / "Bin Game.exe")
    assert not any(n in by for n in ("bin", "x64"))
    # 한 폴더만 읽기 (압축 보관할 때)
    assert gamelib.game_at(str(root / "빈 게임")).exe.endswith("Bin Game.exe")
    assert gamelib.game_at(str(root / "빈 게임" / "data")) is None
    # 풀다 만 임시 폴더는 게임 찾기에서 건너뛴다
    _w(root / (gamearchive.TMP_PREFIX + "1234") / "Game.exe", "e")
    _w(root / (gamearchive.TMP_PREFIX + "1234") / "data.win", "w")
    assert not any(g.folder_name.startswith(gamearchive.TMP_PREFIX) for g in gamelib.scan_library([str(root)]).games)
    assert games.exe_in_bin(str(root / "love"), set()) is None
