"""1.5.1 (사용자 확인 12-22): 보관함을 화면별·날짜별로, 게임이 아닌 것 안 잡기·손으로 정하기, 게임 압축파일만,
목록에서 찾기, 압축 보관 뒤 원래 폴더를 바로 휴지통으로."""

import json
import os
import pathlib
import re
import zipfile

from bangju.core import gamecache, gamelib, gamemarks, games, journal, textfind, winfs
from bangju.core.journal import MoveItem

from test_130 import Client, counter  # noqa: F401 — counter 는 고정 장치 (fixture)
from test_140 import _pump, world  # noqa: F401 — world 는 고정 장치
from test_150 import _done, _mv_game, _w, env, gworld, needs_7z  # noqa: F401

MB = 2 ** 20


def _big(path, size):
    """크기만 큰 파일 (내용 없이)."""
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.truncate(size)


# ------------------------------------------------------------ 보관함: 화면 → 날짜 → 작업
def _jr(tmp_path):
    return journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "drive"))


def test_quarantine_is_split_by_screen_and_date(tmp_path):
    src = tmp_path / "drive" / "모음" / "a.zip"
    _w(src, "zip")
    j = _jr(tmp_path)
    bid, res = j.move_files("games", "압축파일 지우기", [MoveItem(str(src), 3)])
    assert res.ok == 1
    m = j.moves(bid)[0]
    rel = os.path.relpath(m.dst, tmp_path / "drive" / "_정리대기").split(os.sep)
    assert rel[0] == "게임 관리" and re.fullmatch(r"\d{4}-\d{2}-\d{2}", rel[1])
    assert re.fullmatch(r"\d{6} 압축파일 지우기", rel[2]) and rel[3:] == ["a.zip"]  # 1.6.0: 하나면 바로 안에
    assert bid.replace("-", "").startswith(rel[1].replace("-", ""))
    # 되돌리면 빈 작업·날짜·화면 폴더도 치운다 (안내 파일은 남음)
    j.restore_batch(bid)
    assert src.read_text() == "zip"
    assert os.listdir(tmp_path / "drive" / "_정리대기") == ["_보관함 안내.txt"]
    j.close()


def test_every_kind_has_a_screen(tmp_path):
    """작업을 만드는 코드가 쓰는 종류마다 화면 이름이 있어야 한다 ('그 밖'으로 새지 않게)."""
    root = pathlib.Path(gamelib.__file__).parents[1]
    text = "\n".join(p.read_text(encoding="utf-8") for p in root.rglob("*.py"))
    kinds = set(re.findall(r'(?:move_files|begin_batch)\(\s*"(\w+)"', text)) | set(re.findall(r'MoveThread\([^)]*kind="(\w+)"', text))
    kinds |= set(re.findall(r'hold_verdicts\([^@]*?kind="(\w+)"', text))  # 1.12.0: [용량 보기]·[파일 찾기]가 같이 쓰는 옮기기
    assert {"games", "rules", "watch", "search", "unwrap", "rename", "convert", "usage"} <= kinds
    assert not {k for k in kinds if journal.screen_of(k) == journal.OTHER_SCREEN}
    for name in journal.SCREENS:
        assert winfs.safe_component(name) == name


def test_other_batches_and_empty_folders_are_left_alone(tmp_path):
    """같은 화면·날짜의 다른 작업이나, 보관함에 옮겨 둔 '빈 폴더'는 치우지 않는다."""
    drive = tmp_path / "drive"
    j = _jr(tmp_path)
    for n in ("빈1", "빈2", "빈3"):
        (drive / "모음" / n).mkdir(parents=True)
    a, ra = j.move_files("junk", "빈 폴더 치우기", [MoveItem(str(drive / "모음" / n), 0) for n in ("빈1", "빈2")])
    b, rb = j.move_files("junk", "빈 폴더 치우기", [MoveItem(str(drive / "모음" / "빈3"), 0)])
    assert ra.ok == 2 and rb.ok == 1
    ma, mb = j.moves(a), j.moves(b)
    j.restore_moves([ma[0]])
    assert (drive / "모음" / "빈1").is_dir()
    assert os.path.isdir(ma[1].dst), "같은 작업의 다른 빈 폴더"
    assert os.path.isdir(mb[0].dst), "다른 작업의 빈 폴더"
    j.restore_moves([ma[1]])
    j.restore_moves([mb[0]])
    assert all((drive / "모음" / n).is_dir() for n in ("빈1", "빈2", "빈3"))
    assert os.listdir(drive / "_정리대기") == ["_보관함 안내.txt"]
    j.close()


def test_old_layout_still_restores_and_readme_is_renewed(tmp_path):
    """1.5.0까지의 보관함(맨 위에 날짜-시각 폴더)도 그대로 되돌려지고, 안내 글은 새 글로 바뀐다 (사용자가 고친 글은 그대로)."""
    drive = tmp_path / "drive"
    q = drive / "_정리대기"
    old = q / "20261220-151212 게임 지우기" / "모음" / "b.txt"
    _w(old, "old")
    _w(q / "_보관함 안내.txt", journal.OLD_README_TEXT)
    j = _jr(tmp_path)
    j.conn.execute("INSERT INTO batches VALUES ('20261220-151212', 1, 'games', '게임 지우기', 'active')")
    j.conn.execute("INSERT INTO moves (batch_id, src, dst, size, digest, reason, state, note, moved_at, action, made_dirs)"
                   " VALUES ('20261220-151212', ?, ?, 3, '', '', 'moved', '', 1, 'quarantine', '')",
                   (str(drive / "모음" / "b.txt"), str(old)))
    j.conn.commit()
    _w(drive / "c.txt", "c")
    j.move_files("search", "파일 찾기에서 지우기", [MoveItem(str(drive / "c.txt"), 1)])
    assert (q / "_보관함 안내.txt").read_text(encoding="utf-8") == journal.README_TEXT
    r = j.restore_moves(j.moves("20261220-151212"))
    assert r.ok == 1 and (drive / "모음" / "b.txt").read_text() == "old"
    assert not (q / "20261220-151212 게임 지우기").exists() and (q / "파일 찾기").is_dir()
    j.close()


def test_history_screen_filter(world):
    app, c, make, sent, jr = world
    make("중복 지우기", 2)
    j = jr()
    base = pathlib.Path(j.root_override)
    _w(base / "g.zip", "g")
    j.move_files("games", "압축파일 지우기", [MoveItem(str(base / "g.zip"), 1)])
    kinds = {b.kind for b in j.batches()}
    j.close()
    from bangju.settings import Settings
    from bangju.ui.history_tab import HistoryTab

    tab = HistoryTab(Settings.load())
    names = [tab.screen.itemText(i) for i in range(tab.screen.count())]
    assert names[0] == "모든 화면" and set(names[1:]) == {journal.screen_of(k) for k in kinds}
    assert tab.tree.topLevelItemCount() == 2
    tab.screen.setCurrentIndex(tab.screen.findData("게임 관리"))
    assert [tab.tree.topLevelItem(i).text(1) for i in range(tab.tree.topLevelItemCount())] == ["압축파일 지우기"]
    # '보기'도 바로 걸러진다 (1.1.3부터 이 칸을 바꾸면 오류가 나서 목록이 안 바뀌던 것)
    tab.view.setCurrentIndex(tab.view.findData("bin"))
    assert tab.tree.topLevelItemCount() == 0
    tab.view.setCurrentIndex(0)
    tab.refresh()
    assert tab.screen.currentData() == "게임 관리" and tab.tree.topLevelItemCount() == 1
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    assert {b["screen"] for b in cl.ask("history.list")["result"]["items"]} == set(names[1:])


# ------------------------------------------------------------ 게임인지 알아보기
def _library(root: pathlib.Path):
    """사용자 PC에서 본 모양을 이름만 바꿔 만든 것."""
    _w(root / "LibreHardwareMonitor" / "LibreHardwareMonitor.exe", b"M" * 100)
    _w(root / "LibreHardwareMonitor" / "a.dll", "d")
    _w(root / "BepInEx" / "plugins" / "VideoExport" / "ffmpeg" / "ffmpeg-64.exe", "f")
    _w(root / "BepInEx" / "plugins" / "VideoExport" / "ffmpeg" / "LICENSE.txt", "l")
    _w(root / "BepInEx" / "plugins" / "VideoExport" / "gifski" / "gifski.exe", "g")
    _w(root / "BepInEx" / "plugins" / "VideoExport" / "gifski" / "LICENSE", "l")
    _w(root / "BepInEx" / "plugins" / "AutoTranslator" / "Translators" / "FullNET" / "Lec.exe", "x")
    _w(root / "BepInEx" / "plugins" / "AutoTranslator" / "Translators" / "FullNET" / "b.dll", "x")
    _w(root / "카드 변환기" / "Conv.exe", "x")
    _w(root / "카드 변환기" / "readme.txt", "x")
    _w(root / "춤 모음" / "DoubleKiller.exe", "x")
    _w(root / "춤 모음" / "노래" / "a.vmd", "x")
    _w(root / "전자 메모장" / "Memo.exe", "x")  # Electron 으로 만든 도구
    _w(root / "전자 메모장" / "ffmpeg.dll", "x")
    _big(root / "전자 메모장" / "resources.pak", 30 * MB)
    _w(root / "전자 메모장" / "resources" / "app.asar", "x")
    # 진짜 게임 (엔진 모름 포함)
    _big(root / "묶음 게임" / "cg.pak", 25 * MB)
    _w(root / "묶음 게임" / "mother.exe", "x")
    _w(root / "번호 게임 모음" / "RJ01234567 어떤 게임" / "Play.exe", "x")
    _w(root / "번호 게임 모음" / "RJ01234567 어떤 게임" / "a.txt", "x")
    _w(root / "세이브 게임" / "kano.exe", "x")
    _w(root / "세이브 게임" / "save" / "1", "x")
    _w(root / "데이터 게임" / "app.exe", "x")
    _big(root / "데이터 게임" / "data" / "voice.arc", 21 * MB)
    _w(root / "SR" / "SR.exe", "x")
    _w(root / "SR" / "ExHIBIT.ini", "x")
    _w(root / "전자 게임" / "Game.exe", "x")
    _w(root / "전자 게임" / "ffmpeg.dll", "x")
    _w(root / "전자 게임" / "resources" / "app.asar", "x")


def test_tools_are_not_games(tmp_path):
    root = tmp_path / "라이브러리"
    _library(root)
    lib = gamelib.scan_library([str(root)])
    got = {g.folder_name: g.engine for g in lib.games}
    assert got == {"묶음 게임": "엔진 모름", "RJ01234567 어떤 게임": "엔진 모름", "세이브 게임": "엔진 모름",
                   "데이터 게임": "엔진 모름", "SR": "ExHIBIT", "전자 게임": "Electron (웹 게임)"}
    why = {os.path.basename(u.path): u.why for u in lib.unsure}
    assert set(why) == {"LibreHardwareMonitor", "ffmpeg", "gifski", "FullNET", "카드 변환기", "춤 모음", "전자 메모장"}
    assert "도구" in why["ffmpeg"] and "모드" in why["FullNET"] and "게임 엔진" in why["카드 변환기"]


def test_marks_win_over_guess(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "data"))
    (tmp_path / "data").mkdir()
    root = tmp_path / "라이브러리"
    _library(root)
    out = tmp_path / "다른 곳" / "손으로 넣은 게임"
    _w(out / "x.exe", "x")
    gamemarks.set_mark(str(root / "카드 변환기"), True)
    gamemarks.set_mark(str(out), True)
    gamemarks.set_mark(str(root / "묶음 게임"), False)
    lib = gamelib.scan_library([str(root)], marks=gamemarks.load())
    names = {g.folder_name for g in lib.games}
    assert {"카드 변환기", "손으로 넣은 게임"} <= names and "묶음 게임" not in names
    assert not any(u.path.endswith(("카드 변환기", "묶음 게임")) for u in lib.unsure)
    gamemarks.set_mark(str(root / "카드 변환기"), False)
    m = gamemarks.load()
    assert [os.path.basename(p) for p in m["yes"]] == ["손으로 넣은 게임"] and len(m["no"]) == 2
    gamemarks.set_mark(str(root / "카드 변환기"), None)
    assert len(gamemarks.load()["no"]) == 1


# ------------------------------------------------------------ 게임 압축파일만
def test_only_game_archives(tmp_path):
    root = tmp_path / "압축"
    root.mkdir()

    def z(name, files):
        with zipfile.ZipFile(root / name, "w", zipfile.ZIP_DEFLATED) as f:
            for n, size in files.items():
                f.writestr(n, b"\0" * size)

    z("쯔구르.zip", {"게임/Game.exe": 9, "게임/www/js/rpg_core.js": 1, "게임/www/data/System.json": 2})
    z("유니티 깊이.zip", {"a/b/Play.exe": 9, "a/b/UnityPlayer.dll": 9})
    z("데이터 게임.zip", {"g/x.exe": 9, "g/data/voice.arc": 21 * MB})
    z("RJ01234567.zip", {"본편.zip": 99, "읽어 주세요.txt": 3})
    z("RJ07654321 음성.zip", {"01.wav": 99, "표지.jpg": 3})
    z("춤 모션.zip", {"a.vmd": 9, "readme.txt": 1})
    z("ffmpeg-7.zip", {"ffmpeg/bin/ffmpeg.exe": 9, "ffmpeg/bin/ffplay.exe": 9, "ffmpeg/README.txt": 1})
    z("도구.zip", {"tool/Tool.exe": 9, "tool/a.dll": 9})
    z("세이브 백업.zip", {"file1.rpgsave": 9})
    _w(root / "RJ01111111 손상.zip", "zip 아님")
    _w(root / "그냥 손상.zip", "zip 아님")
    lib = gamelib.scan_library([str(root)])
    matches, _notes = gamelib.match_archives(lib)
    got = {os.path.basename(m.archive.path): (m.game, m.engine) for m in matches}
    assert {k for k, v in got.items() if v[0]} == {"쯔구르.zip", "유니티 깊이.zip", "데이터 게임.zip", "RJ01234567.zip",
                                                  "RJ01111111 손상.zip"}
    assert got["쯔구르.zip"][1] == "쯔구르 MV" and got["유니티 깊이.zip"][1] == "Unity"


def test_window_find_archives_and_marks(gworld, monkeypatch):
    app, c, make, jr, gdir, store = gworld
    _library(gdir)
    mv = _mv_game(gdir)  # 용사 이야기
    with zipfile.ZipFile(gdir / "용사 이야기.zip", "w") as z:
        for root, _d, files in os.walk(mv):
            for f in files:
                if f.endswith(".rpgsave"):
                    continue  # 세이브는 비교하지 않는다
                p = os.path.join(root, f)
                z.write(p, os.path.relpath(p, gdir))
    note = gdir / "문서 모음"
    _w(note / "메모.txt", "memo" * 10)
    with zipfile.ZipFile(gdir / "문서 모음.zip", "w") as z:
        z.write(note / "메모.txt", "메모.txt")
    from bangju.settings import Settings
    from bangju.ui import games_tab as gt

    s = Settings.load()
    s.game_folders = [str(gdir)]
    tab = gt.GamesTab(s)
    tab.show()

    def wait(cond):
        for _ in range(1500):
            _pump(app, 0.02)
            if cond():
                return
        raise AssertionError("기다리다 끝")

    tab.start_scan()
    wait(lambda: not tab._scan_job)
    # 게임 압축파일만, 체크하면 나머지도 (게임이 아닌 것은 다 풀려 있어도 저절로 고르지 않는다)
    arcs = lambda: {tab.arc_list.topLevelItem(i).text(0): tab.arc_list.topLevelItem(i)  # noqa: E731
                    for i in range(tab.arc_list.topLevelItemCount())}
    assert set(arcs()) == {"용사 이야기.zip"} and "(1개)" in tab.arc_all.text()
    assert [os.path.basename(m.archive.path) for m in tab._checked_arcs()] == ["용사 이야기.zip"]
    tab.arc_all.setChecked(True)
    assert set(arcs()) == {"용사 이야기.zip", "문서 모음.zip"}
    assert [os.path.basename(m.archive.path) for m in tab._checked_arcs()] == ["용사 이야기.zip"]
    # 목록에서 찾기: 이름·폴더·엔진·첫소리·작품 번호
    shown = lambda t: [t.topLevelItem(i).text(0) for i in range(t.topLevelItemCount()) if not t.topLevelItem(i).isHidden()]  # noqa: E731
    total = tab.game_list.topLevelItemCount()
    tab.find.setText("용사")
    assert shown(tab.game_list) == ["용사 이야기"] and tab.find_count.text() == f"{total}개 중 1개"
    tab.find.setText("ㅇㅅㅇㅇㄱ")
    assert shown(tab.game_list) == ["용사 이야기"]
    tab.find.setText("rj01234567")
    assert shown(tab.game_list) == ["RJ01234567 어떤 게임"]
    # 걸러져 안 보이는 압축파일은 고른 것으로 치지 않는다 (안 보이는 것이 지워지지 않게)
    assert tab._checked_arcs() == [] and not tab.btn_arc.isEnabled()
    tab.find.clear()
    assert len(shown(tab.game_list)) == total and len(tab._checked_arcs()) == 1
    # 모르는 폴더 → 손으로 넣기 / 빼기
    assert tab.unsure_row.isVisibleTo(tab) and "7개" in tab.unsure_label.text()
    dlg = gt.UnsureDialog(tab.result.lib.unsure, tab)
    items = {dlg.tree.topLevelItem(i).text(0): dlg.tree.topLevelItem(i) for i in range(dlg.tree.topLevelItemCount())}
    from PySide6.QtCore import Qt

    items["카드 변환기"].setCheckState(0, Qt.CheckState.Checked)
    assert dlg.ok.isEnabled() and [os.path.basename(p) for p in dlg.picked()] == ["카드 변환기"]
    tab.mark([(p, True) for p in dlg.picked()] + [(str(gdir / "SR"), False)])
    wait(lambda: not tab._mark_job)
    names = set(shown(tab.game_list))
    assert "카드 변환기" in names and "SR" not in names and "6개" in tab.unsure_label.text()
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    r = cl.ask("games.list")["result"]
    assert {"카드 변환기"} <= {g["name"] for g in r["games"]} and "SR" not in {g["name"] for g in r["games"]}
    assert r["unsure_count"] == 6 and (gdir / "SR" / "SR.exe").is_file()
    # 다시 찾아도 기억한다
    tab.start_scan()
    wait(lambda: not tab._scan_job)
    names = set(shown(tab.game_list))
    assert "카드 변환기" in names and "SR" not in names
    # 모아에서도
    end = _done(cl, cl.ask("games.mark", {"path": str(gdir / "SR"), "game": True}))
    assert end["event"] == "job.done" and "SR" in {g["name"] for g in cl.ask("games.list")["result"]["games"]}
    assert cl.ask("games.mark", {"path": "상대", "game": True})["error"]["code"] == "bad_args"
    end = _done(cl, cl.ask("games.mark", {"path": str(note), "game": True}))
    assert end["event"] == "job.failed" and "실행 파일" in end["error"]["message"]
    tab.hide()


def test_textfind():
    m = lambda q, t: textfind.match(textfind.words(q), t)  # noqa: E731
    assert m("", "아무거나") and m("용사 MV", "용사 이야기 쯔구르 mv") and not m("용사 mz", "용사 이야기 쯔구르 MV")
    assert m("ㅇㅅ", "용사 이야기") and m("용사이야기", "용사 이야기") and not m("ㅋㅋ", "용사 이야기")
    assert m("ＲＪ０１", "rj01234") and m("レディ", "レディ騎士")


# ------------------------------------------------------------ 압축 보관 뒤 바로 휴지통
@needs_7z
def test_archive_then_bin(gworld):
    app, c, make, jr, games_dir, store = gworld
    gdir = _mv_game(games_dir)
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    assert cl.ask("games.list")["result"]["archive_after"] == "hold"
    assert cl.ask("games.archive", {"path": str(gdir), "dest": str(store), "after": "없앰", "confirmed": True})["error"]["code"] == "bad_args"
    end = _done(cl, cl.ask("games.archive", {"path": str(gdir), "dest": str(store), "after": "bin", "confirmed": True}))
    res = end["result"]
    assert end["event"] == "job.done" and res["moved"] and res["binned"] and res["after"] == "bin", end
    assert not gdir.exists() and os.path.isfile(res["archive"])
    j = jr()
    assert [journal.place_of(m) for m in j.moves(res["batch"])] == ["bin"]
    j.close()
    assert cl.ask("games.list")["result"]["archive_after"] == "bin", "마지막으로 고른 것을 기억"
    # 풀고, 이번에는 휴지통에 못 넣는 경우 → 보관함에 남기고 까닭
    _done(cl, cl.ask("games.unpack", {"archive": res["archive"], "confirmed": True}))
    from bangju.core import recycle

    old = recycle.can_recycle
    recycle.can_recycle = lambda p, s: (False, "휴지통보다 큰 파일이라 그대로 뒀어요")
    try:
        end = _done(cl, cl.ask("games.archive", {"path": str(gdir), "confirmed": True}))
    finally:
        recycle.can_recycle = old
    res = end["result"]
    assert res["moved"] and not res["binned"] and "휴지통보다 큰" in res["bin_why"]
    j = jr()
    m = j.moves(res["batch"])[0]
    assert journal.place_of(m) == "held" and os.path.isdir(m.dst) and os.sep + "게임 관리" + os.sep in m.dst
    j.close()


def test_cache_from_1_5_0_still_loads(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path))
    (tmp_path / "games_cache.json").write_text(json.dumps(
        {"version": 1, "scanned": "2026-12-22T13:15:33", "roots": [str(tmp_path / "g")],
         "games": [{"path": str(tmp_path / "g" / "도구"), "name": "도구"}, {"path": str(tmp_path / "h" / "게임"), "name": "게임"}]},
        ensure_ascii=False), encoding="utf-8")
    d = gamecache.load()
    assert len(d["games"]) == 2 and d.get("unsure", []) == []
    gamecache.save_merged([], [str(tmp_path / "g")], [{"path": str(tmp_path / "g" / "도구"), "exe": "a.exe", "why": "도구"}])
    d = gamecache.load()
    assert [g["name"] for g in d["games"]] == ["게임"] and len(d["unsure"]) == 1


def test_known_tools_and_signs():
    assert games.is_tool_exe("ffmpeg-64.exe") and games.is_tool_exe("obs64.exe") and games.is_tool_exe("CrystalDiskInfo64.exe")
    assert not games.is_tool_exe("obstacle.exe") and not games.is_tool_exe("codename.exe") and not games.is_tool_exe("Game.exe")
    assert games.PRODUCT_CODE.search("[RJ123456] x") and games.PRODUCT_CODE.search("VJ01234567 x")
    assert not games.PRODUCT_CODE.search("XRJ123456") and not games.PRODUCT_CODE.search("RJ12345")
