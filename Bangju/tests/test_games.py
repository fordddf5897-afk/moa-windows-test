import json
import os
import zipfile

import pytest

from bangju.core import gamelib, journal


def _w(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode("utf-8"))


def _cp932_zip(zpath, top, files):
    """이름이 Shift-JIS(cp932)이고 UTF-8 표시가 없는 zip (일본 게임 압축파일처럼)."""
    placeholders = {}
    with zipfile.ZipFile(zpath, "w") as z:
        for i, (rel, data) in enumerate(files):
            real = f"{top}/{rel}".encode("cp932")
            ph = (f"P{i:03d}".encode() * 100)[: len(real)]
            placeholders[ph] = real
            z.writestr(ph.decode("ascii"), data)
    raw = open(zpath, "rb").read()
    for ph, real in placeholders.items():
        raw = raw.replace(ph, real)
    open(zpath, "wb").write(raw)


@pytest.fixture()
def lib(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    root = tmp_path / "games"
    mv = root / "RJ01234567 용사 이야기"
    _w(str(mv / "Game.exe"), b"MZ" * 1000)
    _w(str(mv / "www" / "js" / "rpg_core.js"), "core")
    _w(str(mv / "www" / "data" / "System.json"), json.dumps({"gameTitle": "용사 이야기"}))
    _w(str(mv / "www" / "img" / "a.png"), b"p" * 500)
    _w(str(mv / "www" / "save" / "file1.rpgsave"), "save1")
    vx = root / "勇者の物語"
    vx_files = [("Game.exe", b"E" * 300), ("Game.ini", "[Game]\nTitle=勇者の物語\n".encode("cp932")),
                ("Game.rgss3a", b"R" * 2000)]
    for rel, data in vx_files:
        _w(str(vx / rel), data)
    _w(str(vx / "Save01.rvdata2"), "s")
    patched = root / "勇者の物語 (한글패치)"
    for rel, data in vx_files:
        _w(str(patched / rel), data if rel != "Game.rgss3a" else b"K" * 2100)
    _w(str(patched / "한글패치 설명.txt"), "patch")
    for i in range(20):  # 실제 게임처럼 같은 파일이 많다
        _w(str(vx / "Audio" / f"bgm{i}.ogg"), b"a" * (100 + i))
        _w(str(patched / "Audio" / f"bgm{i}.ogg"), b"a" * (100 + i))
    ren = root / "분류" / "Ren 게임"
    _w(str(ren / "renpy" / "__init__.py"), "")
    _w(str(ren / "game" / "options.rpy"), 'define config.name = _("렌파이 게임")\ndefine config.save_directory = "RenGame-123"\n')
    _w(str(ren / "game" / "saves" / "1-1-LT1.save"), "rs")
    _w(str(tmp_path / "appdata" / "RenPy" / "RenGame-123" / "persistent"), "pp")
    _w(str(root / "분류" / "setup.exe"), "installer")  # 분류 폴더는 게임이 아님
    unk = root / "모르는 게임"
    _w(str(unk / "MyGame.exe"), b"M" * 800)
    _w(str(unk / "data" / "a.bin"), b"d" * 100)
    _w(str(unk / "savedata" / "1.sav"), b"s")  # 1.5.1: 엔진을 모르면 게임 표식(세이브 폴더 등)이 있어야 게임
    _w(str(unk / "unins000.exe"), "u")
    # 압축파일들
    _cp932_zip(str(root / "勇者の物語 v1.0.zip"), "勇者の物語", vx_files)
    with zipfile.ZipFile(root / "[RJ01234567] 용사 이야기.zip", "w") as z:
        z.writestr("용사 이야기/Game.exe", b"MZ" * 1000)
        z.writestr("용사 이야기/www/img/a.png", b"p" * 500)
        z.writestr("용사 이야기/www/img/추가.png", b"q" * 100)  # 폴더에 없는 파일
    with zipfile.ZipFile(root / "상관없는 자료.zip", "w") as z:
        z.writestr("readme.txt", "hello")
    return tmp_path, root


def test_scan_library(lib):
    tmp, root = lib
    seen = []
    L = gamelib.scan_library([str(root)], progress=lambda d, g, c: seen.append(g))
    by = {g.folder_name: g for g in L.games}
    assert set(by) == {"RJ01234567 용사 이야기", "勇者の物語", "勇者の物語 (한글패치)", "Ren 게임", "모르는 게임"}
    mv = by["RJ01234567 용사 이야기"]
    assert mv.engine == "쯔구르 MV" and mv.name == "용사 이야기"
    assert len(mv.saves) == 1 and mv.last_save > 0 and "www/save/file1.rpgsave" not in mv.files_map
    vx = by["勇者の物語"]
    assert vx.engine == "쯔구르 XP/VX/VX Ace" and vx.name == "勇者の物語" and len(vx.saves) == 1
    ren = by["Ren 게임"]
    assert ren.engine == "Ren'Py" and ren.name == "렌파이 게임"
    assert any("RenGame-123" in s for s in ren.saves) and any("saves" in s for s in ren.saves)
    unk = by["모르는 게임"]
    assert unk.engine == "엔진 모름" and unk.installer and unk.exe.endswith("MyGame.exe")
    assert len(L.archives) == 3


def test_archives_and_pairs(lib):
    tmp, root = lib
    L = gamelib.scan_library([str(root)])
    matches, notes = gamelib.match_archives(L)
    by = {os.path.basename(m.archive.path): m for m in matches}
    vx = by["勇者の物語 v1.0.zip"]
    assert vx.status == "full" and vx.encoding == "cp932" and vx.folder.endswith("勇者の物語")
    mv = by["[RJ01234567] 용사 이야기.zip"]
    assert mv.folder.endswith("RJ01234567 용사 이야기") and mv.status == "almost"
    assert mv.missing == ["www/img/추가.png"]
    assert by["상관없는 자료.zip"].status == "none"

    pairs = gamelib.find_duplicate_games(L)
    assert len(pairs) == 1
    p = pairs[0]
    assert {p.a.folder_name, p.b.folder_name} == {"勇者の物語", "勇者の物語 (한글패치)"}
    assert p.changed == 1 and p.same == 22 and p.only_a + p.only_b == 1
    assert "game.rgss3a" in p.examples


def test_backup_move_shortcuts(lib):
    tmp, root = lib
    L = gamelib.scan_library([str(root)])
    ren = next(g for g in L.games if g.engine == "Ren'Py")
    out, n = gamelib.backup_saves(ren, str(tmp / "백업"))
    assert n == 2 and os.path.exists(out)
    names = zipfile.ZipFile(out).namelist()
    assert any(x.startswith("game/saves/") for x in names) and any(x.startswith("_게임 폴더 밖") for x in names)

    desk = tmp / "Desktop"
    _w(str(desk / "렌파이.url"), f"[InternetShortcut]\nURL=file:///{ren.path}/game.exe\n")
    _w(str(desk / "렌파이.lnk"), b"L\x00\x00\x00" + (ren.path + "\\game.exe").encode("utf-16-le"))
    _w(str(desk / "다른거.lnk"), b"L\x00\x00\x00" + "C:\\Other\\x.exe".encode("utf-16-le"))
    found = gamelib.find_shortcuts(ren.path, [str(desk)])
    assert sorted(os.path.basename(f) for f in found) == ["렌파이.lnk", "렌파이.url"]

    j = journal.Journal(str(tmp / "j.db"), root_override=str(tmp / "drive"))
    items = [journal.MoveItem(ren.path, ren.size, "", "게임 삭제")] + [journal.MoveItem(f, os.path.getsize(f)) for f in found]
    bid, res = j.move_files("games", "게임 삭제: 렌파이 게임", items)
    assert res.ok == 3 and not os.path.exists(ren.path)
    r = j.restore_batch(bid)
    assert r.ok == 3 and os.path.exists(os.path.join(ren.path, "game", "options.rpy"))
    j.close()


def test_parse_7z():
    text = (
        "7-Zip 23.01\n\nListing archive: a.7z\n\n--\nPath = a.7z\nType = 7z\n\n----------\n"
        "Path = 게임\nSize = 0\nAttributes = D\n\n"
        "Path = 게임\\Game.exe\nSize = 1234\nAttributes = A\nCRC = 1\n\n"
        "Path = 게임\\www\\data\\System.json\nSize = 56\nFolder = -\n"
    )
    assert gamelib.parse_7z_slt(text) == [("게임\\Game.exe", 1234), ("게임\\www\\data\\System.json", 56)]


def test_name_similarity():
    assert gamelib.name_similarity("[RJ01234567] 이름.zip", "RJ01234567") == 1.0
    assert gamelib.name_similarity("My Game v1.02.zip", "My_Game") >= 0.8
    assert gamelib.name_similarity("전혀 다른 것.zip", "Some Game") < 0.45


def test_engine_signatures(tmp_path):
    from bangju.core import games

    def detect(spec):
        d = tmp_path / f"g{len(list(tmp_path.iterdir()))}"
        for rel in spec:
            _w(str(d / rel))
        files = {e.name.lower() for e in d.iterdir() if e.is_file()}
        dirs = {e.name.lower() for e in d.iterdir() if e.is_dir()}
        return games.detect_engine(str(d), files, dirs)

    # 울프: Data 폴더 안에 .wolf 파일만 있는 배포판 (Game.exe 옆에 Game.ini가 있어도 울프)
    assert detect(["Game.exe", "Game.ini", "Config.exe", "Data/BasicData.wolf", "Data/MapData.wolf"]) == "울프 RPG"
    assert detect(["Game.exe", "Data.wolf"]) == "울프 RPG"
    assert detect(["Game.exe", "Data/BasicData/Game.dat", "Data/MapData/Map001.mps"]) == "울프 RPG"
    assert detect(["Game.exe", "GuruguruSMF4.dll", "Save/SaveData01.sav"]) == "울프 RPG"
    # 쯔구르 VX Ace (암호화 안 한 배포)는 그대로
    assert detect(["Game.exe", "Game.ini", "Data/Scripts.rvdata2"]) == "쯔구르 XP/VX/VX Ace"
    # ADV 엔진들
    assert detect(["game.exe", "Rio.arc", "Chip.arc"]) == "AdvHD (윌플러스)"
    assert detect(["cs2.exe", "scene.int", "image.int", "config/startup.xml"]) == "CatSystem2"
    assert detect(["game.exe", "ysbin.ypf", "bn.ypf"]) == "YU-RIS"
    assert detect(["game.exe", "GameData/data0.pack"]) == "QLIE"
    assert detect(["game.exe", "data.hcb"]) == "FVP"
    assert detect(["game.exe", "BGI.gdb", "sysprg.arc"]) == "BGI (Ethornell)"
    assert detect(["Game.exe", "Game_Data/Managed/Assembly-CSharp.dll"]) == "Unity"
    assert detect(["Game.exe", "Engine/Binaries/x.dll", "Game/Content/Paks/a.pak"]) == "Unreal"
    assert detect(["Game.exe", "www/index.html", "nw.dll"]) == "쯔구르 MV"
    assert detect(["Game.exe", "js/rmmz_core.js", "nw.dll"]) == "쯔구르 MZ"
    assert detect(["readme.txt", "photo.jpg"]) is None
    # 흔한 이름(data.pak)만으로는 정하지 않는다
    assert detect(["game.exe", "data.pak"]) is None
    assert games.detect_platform("D:\\Games\\X", {"steam_api64.dll"}) == "스팀"
    assert games.detect_platform("D:\\Games\\X", {"game.exe"}) == ""


def test_steam_managed(tmp_path):
    steamapps = tmp_path / "Steam" / "steamapps"
    _w(str(steamapps / "appmanifest_12345.acf"),
       '"AppState"\n{\n\t"appid"\t\t"12345"\n\t"name"\t\t"Some Visual Novel"\n\t"installdir"\t\t"SomeVN"\n}\n')
    game = steamapps / "common" / "SomeVN"
    _w(str(game / "SomeVN.exe"), b"MZ" * 100)
    _w(str(game / "steam_api64.dll"), b"x")
    _w(str(game / "data" / "scenario.dat"), b"x" * 50)
    lib = gamelib.scan_library([str(steamapps / "common")])
    assert len(lib.games) == 1
    g = lib.games[0]
    assert g.engine == "엔진 모름" and g.platform == "스팀"
    assert g.steam_managed and g.steam_appid == "12345"
    assert g.name == "Some Visual Novel"
    assert g.engine_label == "엔진 모름 · 스팀"
    assert "steam_api64.dll" in g.notable
