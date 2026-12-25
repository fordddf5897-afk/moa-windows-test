"""1.7.0: 남은 레지스트리 찾기·지우기, 게임 표지를 탐색기 폴더 그림으로, 정보 찾기 기록·골라 보기."""

import io
import os
import pathlib
import sys

import pytest

from bangju.core import foldericon as fi
from bangju.core import gameinfo as gi
from bangju.core import regclean as rc
from bangju.core import regtool, winfs
from test_130 import Client, counter  # noqa: F401
from test_140 import _pump, world  # noqa: F401
from test_150 import _done, _mv_game, env, gworld, needs_7z  # noqa: F401
from test_160 import FakeSites, _client, _nogap
from test_programs import FakeRegTool

WIN = os.name == "nt"
U = "HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall"
CODE = "{12345678-ABCD-4321-9876-0123456789AB}"


# ------------------------------------------------------------ 지워도 되는 자리
def test_protection_lets_one_program_go_but_keeps_windows(monkeypatch):
    """1.1.0부터 있던 [설치 목록에서 이름만 지우기]가 진짜 윈도우에서는 보호 규칙에 걸려 늘 실패했다."""
    sent = []
    monkeypatch.setattr(regtool, "_reg_exe", lambda *a: sent.append(a))
    p = rc.packed_guid(CODE)
    assert p == "87654321DCBA123489671032547698BA"
    ok = [U + "\\Foo", U + "\\" + CODE, "HKLM\\SOFTWARE\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Foo_is1",
          "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Foo",
          "HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths\\foo.exe",
          f"HKLM\\SOFTWARE\\Classes\\Installer\\Products\\{p}", f"HKCU\\Software\\Microsoft\\Installer\\Features\\{p}",
          f"{rc.USERDATA}\\S-1-5-18\\Products\\{p}", rc.VSTORE + "\\WOW6432Node\\Foo", rc.VSTORE + "\\Foo\\Bar",
          "HKCU\\Software\\Foo", "HKLM\\SOFTWARE\\Foo\\Bar"]
    for k in ok:
        regtool.delete_key(k)
    assert len(sent) == len(ok)
    for k in [U, U + "\\Foo\\Sub", "HKLM\\SOFTWARE", "HKLM\\SOFTWARE\\Microsoft", "HKCU\\Software\\Microsoft\\Windows",
              "HKLM\\SOFTWARE\\Classes\\Installer\\Products", "HKLM\\SOFTWARE\\Classes\\Installer\\Products\\ABC",
              "HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths", rc.USERDATA + "\\S-1-5-18\\Products",
              rc.USERDATA + "\\S-1-5-18\\Components\\" + p, rc.VSTORE, rc.VSTORE + "\\WOW6432Node", rc.VSTORE + "\\Microsoft",
              rc.VSTORE + "\\WOW6432Node\\Microsoft", rc.VSTORE + "\\Classes\\Foo", "HKLM\\SYSTEM\\CurrentControlSet\\Services\\Foo",
              "HKLM\\SOFTWARE\\WOW6432Node\\Classes", "HKLM\\SOFTWARE\\WOW6432Node\\Classes\\Foo", "HKLM\\SOFTWARE\\Clients"]:
        with pytest.raises(regtool.RegError):
            regtool.delete_key(k)
    assert len(sent) == len(ok)


# ------------------------------------------------------------ 흔적 찾기
def _reg(tmp_path):
    """잘못 깔린 '별빛 편집기': 폴더는 이미 없는데 레지스트리에 온통 남아 있다."""
    gone = "Q:\\없는 폴더\\Starlight Editor"
    p, other = rc.packed_guid(CODE), rc.packed_guid("{AAAAAAAA-0000-0000-0000-000000000001}")
    alive = tmp_path / "PF" / "Moon Player"
    alive.mkdir(parents=True, exist_ok=True)
    (alive / "unins000.exe").write_bytes(b"x")
    return regtool.FakeRegistry({
        U + "\\" + CODE: {"DisplayName": "Starlight Editor 2.1 (x64)", "InstallLocation": gone, "Publisher": "Nova Works",
                          "UninstallString": f"MsiExec.exe /X{CODE}", "WindowsInstaller": 1},
        U + "\\Moon Player": {"DisplayName": "Moon Player", "InstallLocation": str(alive), "Publisher": "Nova Works",
                              "UninstallString": f'"{alive / "unins000.exe"}"'},
        "HKCU\\Software\\Nova Works\\Starlight Editor": {"InstallPath": gone},
        "HKCU\\Software\\Nova Works\\Moon Player": {"InstallPath": str(alive)},
        "HKLM\\SOFTWARE\\WOW6432Node\\Starlight Editor": {"Lang": "ko"},
        "HKLM\\SOFTWARE\\Starlight Editor Tools": {"a": "1"},
        "HKLM\\SOFTWARE\\Microsoft\\Starlight Editor": {"x": "1"},
        "HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths\\starlighteditor.exe": {"": gone + "\\starlighteditor.exe"},
        "HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths\\moon.exe": {"": str(alive / "moon.exe")},
        "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run": {"Starlight Editor": f'"{gone}\\tray.exe" /s', "Other": "C:\\o.exe"},
        f"HKLM\\SOFTWARE\\Classes\\Installer\\Products\\{p}": {"ProductName": "Starlight Editor"},
        f"HKLM\\SOFTWARE\\Classes\\Installer\\Products\\{other}": {"ProductName": "Moon Runtime"},
        f"HKLM\\SOFTWARE\\Classes\\Installer\\Features\\{p}": {"Main": ""},
        "HKLM\\SOFTWARE\\Classes\\Installer\\UpgradeCodes\\00000000000000000000000000000001": {p: "", other: ""},
        f"{rc.USERDATA}\\S-1-5-18\\Products\\{p}": {},
        f"{rc.USERDATA}\\S-1-5-18\\Products\\{p}\\InstallProperties": {
            "DisplayName": "Starlight Editor", "LocalPackage": "Q:\\Windows\\Installer\\1a2b.msi", "InstallLocation": gone},
        rc.VSTORE + "\\WOW6432Node\\Starlight Editor": {"Path": gone},
    })


def test_find_traces(tmp_path):
    reg = _reg(tmp_path)
    r = rc.find(["starlight editor"], reg)
    by = {t.key.split("\\")[0] + "|" + t.what: t for t in r.traces}
    assert not r.alive and by["HKLM|uninstall"].confidence == "high"
    assert by["HKLM|apppath"].confidence == "high" and by["HKCU|run"].parts[0].value == "Starlight Editor"
    m = by["HKLM|msi"]
    assert m.confidence == "high" and len(m.parts) == 4 and "다시 깔 때" in m.reason  # Products·UserData·Features·UpgradeCodes 값
    assert {(p.key.split("\\")[-1], p.value) for p in m.parts if p.value} == {("0" * 31 + "1", rc.packed_guid(CODE))}
    assert by["HKCU|vstore"].confidence == "high"
    soft = {t.key: t for t in r.traces if t.what == "software"}
    assert soft["HKCU\\Software\\Nova Works\\Starlight Editor"].confidence == "high"
    assert soft["HKLM\\SOFTWARE\\WOW6432Node\\Starlight Editor"].confidence == "medium"  # 이름만 같음: 미리 고르지 않는다
    assert soft["HKLM\\SOFTWARE\\Starlight Editor Tools"].confidence == "low"
    text = "\n".join(p.key for t in r.traces for p in t.parts)
    assert "Moon" not in text and "HKLM\\SOFTWARE\\Microsoft\\Starlight Editor" not in text
    assert not any(regtool.is_protected(p.key) for t in r.traces for p in t.parts if p.value is None)
    # 회사 키 전체나 다른 프로그램과 겹치는 이름은 내밀지 않는다
    r = rc.find(["Nova Works"], reg)
    assert not [t for t in r.traces if t.key.lower().endswith("nova works")] and r.skipped
    # 아직 깔려 있으면 알려 준다
    r = rc.find(["Moon Player"], reg)
    assert [p.name for p in r.alive] == ["Moon Player"]
    # 폴더만 알아도 (이름이 전혀 다른 게임)
    r = rc.find(["전혀 다른 이름"], reg, folders=["Q:\\없는 폴더\\Starlight Editor"])
    assert any(t.what == "uninstall" for t in r.traces) and any(t.key.endswith("Nova Works\\Starlight Editor") for t in r.traces)


def test_same_program_listed_twice_is_found_twice():
    """설치 목록 화면은 같은 것을 한 줄로 보여 주지만, 흔적은 내 것(HKCU)·모든 사용자 것(HKLM)을 다 찾는다 (윈도우 시험에서 걸림)."""
    from bangju.core import programs

    v = {"DisplayName": "Starlight Editor", "InstallLocation": "Q:\\없는 폴더\\별빛"}
    reg = regtool.FakeRegistry({U + "\\Starlight": v, U.replace("HKLM\\SOFTWARE", "HKCU\\Software") + "\\Starlight": v})
    assert len(programs.read_programs(reg)) == 1
    assert {t.key.split("\\")[0] for t in rc.find(["Starlight Editor"], reg).traces} == {"HKLM", "HKCU"}


def test_unity_settings_are_never_picked(tmp_path):
    """유니티 게임은 설정·세이브를 HKCU\\Software\\회사\\게임 에 둔다 → 옛 폴더가 적혀 있어도 '확실'로 올리지 않는다."""
    reg = regtool.FakeRegistry({"HKCU\\Software\\Nova Works\\Winter Tale": {
        "Screenmanager Resolution Width_h182942802": 1920, "save_slot1_h2720113446": b"abc", "last_h193429": "Q:\\없는\\폴더"}})
    t = rc.find(["Winter Tale"], reg).traces
    assert len(t) == 1 and t[0].save and t[0].confidence == "medium" and "세이브" in t[0].reason


def test_too_wide_names_are_refused(tmp_path):
    for bad in ("", "a", "12", "Microsoft", "windows", "게임", "NVIDIA Corporation"):
        assert rc.usable(bad), bad
        assert not rc.find([bad], _reg(tmp_path)).traces
    for good in ("한글", "夏空", "7-Zip", "KakaoTalk"):
        assert not rc.usable(good), good


def test_delete_and_restore_through_the_records(tmp_path):
    from bangju.core import journal

    reg = _reg(tmp_path)
    j = journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "root"))
    j.reg = FakeRegTool(reg)
    before = {k: dict(v) for k, v in reg.data.items()}
    r = rc.find(["starlight editor"], reg)
    sel = [t for t in r.traces if t.confidence == "high"]
    items = rc.moves(sel)
    assert items[0].reg_value is not None or all(i.reg_value is None for i in items[:1])
    bid, res = j.move_files("programs", "레지스트리 흔적 지우기: 별빛", items)
    assert res.ok == len(items) and not res.failed
    left = rc.find(["starlight editor"], reg).traces
    assert not [t for t in left if t.confidence == "high"] and "HKLM\\SOFTWARE\\Microsoft\\Starlight Editor".lower() in reg.data
    assert reg.exists("HKLM\\SOFTWARE\\Classes\\Installer\\UpgradeCodes\\00000000000000000000000000000001")  # 다른 제품도 쓰는 키는 남는다
    back = j.restore_moves(j.moves(bid))
    assert back.ok == len(items)
    assert {k: v for k, v in reg.data.items() if v} == {k: v for k, v in before.items() if v}
    j.close()


def test_registry_screen(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QMessageBox

    from bangju.core import journal
    from bangju.settings import Settings
    from bangju.ui import reg_view, util

    app = QApplication.instance() or QApplication([])
    reg = _reg(tmp_path)
    tool = FakeRegTool(reg)
    j_db = str(tmp_path / "j.db")

    def journal_with_fake(*a, **k):
        j = journal.Journal(j_db, root_override=str(tmp_path / "root"))
        j.reg = tool
        return j

    from bangju.ui import workers

    monkeypatch.setattr(workers, "open_journal", journal_with_fake)
    v = reg_view.RegView(Settings.load(), reg)
    v.show()

    def wait():
        for _ in range(500):
            _pump(app, 0.02)
            if not v.is_busy():
                _pump(app, 0.05)
                return

    v.name.setText("게임")
    v.btn.click()
    assert "걸려서" in v.status.text() and v.tree.topLevelItemCount() == 0
    v.look_for(["별빛 편집기", "Starlight Editor"], ["Nova Works"])
    wait()
    rows = v._items()
    assert len(rows) >= 7 and v.btn_del.isEnabled()
    assert {it.data(0, Qt.ItemDataRole.UserRole).confidence for it in rows if it.checkState(0) == Qt.CheckState.Checked} == {"high"}
    v._check({"high", "medium"})
    n = len(v._checked())
    # 확인 창의 기본 버튼은 취소
    seen = []
    monkeypatch.setattr(QMessageBox, "exec", lambda b: seen.append((b.text(), b.defaultButton().text())))
    monkeypatch.setattr(util, "clicked_is", lambda b, x: False)
    v.btn_del.click()
    assert seen and seen[0][1] == "취소" and "백업" in seen[0][0] and len(v._items()) == len(rows)
    monkeypatch.setattr(util, "clicked_is", lambda b, x: True)
    told = []
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: told.append(a[2])))
    v.btn_del.click()
    wait()
    assert "지웠어요" in told[0] and "다시 깔아" in told[0] and len(v._items()) == len(rows) - n
    # 아직 깔려 있는 프로그램이면 하나도 미리 고르지 않는다
    v.look_for(["Moon Player"])
    wait()
    assert "아직 깔려" in v.status.text() and not v._checked()
    v.hide()


# ------------------------------------------------------------ 폴더 그림
def _pic(path, color=(200, 40, 90), size=(560, 420)):
    from PIL import Image

    Image.new("RGB", size, color).save(path)
    return str(path)


@pytest.fixture()
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "Roaming" / "Bangju"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    (tmp_path / "Roaming" / "Bangju").mkdir(parents=True)
    fi._fake.clear()
    return tmp_path


def test_icon_file_has_every_size(data):
    from PIL import Image

    name = fi.make_ico(_pic(data / "a.png"))
    p = pathlib.Path(fi.icons_dir()) / name
    raw = p.read_bytes()
    n = int.from_bytes(raw[4:6], "little")
    assert n == 8
    for i in range(n):  # 디렉터리의 자리·크기가 맞는지
        e = raw[6 + 16 * i:22 + 16 * i]
        size, off = int.from_bytes(e[8:12], "little"), int.from_bytes(e[12:16], "little")
        assert off + size <= len(raw)
        assert raw[off:off + 4] == (b"\x89PNG" if (e[0] or 256) >= 64 else (40).to_bytes(4, "little"))
    with Image.open(p) as im:
        assert im.info["sizes"] == {(x, x) for x in (16, 24, 32, 48, 64, 96, 128, 256)}
        for s in (16, 48, 256):
            im.size = (s, s)
            px = im.convert("RGBA").getpixel((s // 2, s // 2))
            assert abs(px[0] - 200) < 6 and abs(px[2] - 90) < 6 and px[3] == 255
        assert im.convert("RGBA").getpixel((128, 2))[3] == 0  # 큰 그림은 표지 전체 + 투명한 위아래
    assert fi.make_ico(str(data / "a.png")) == name  # 다시 만들지 않는다


def test_apply_and_revert_leave_no_mark(data):
    f = data / "게임 폴더"
    f.mkdir()
    pic = _pic(data / "a.png")
    assert fi.apply(str(f), pic) == "ok" and fi.apply(str(f), pic) == "same"
    ini = f / "desktop.ini"
    text = ini.read_bytes().decode("ascii")
    assert "[.ShellClassInfo]" in text and "covers" in text and str(data) not in text.replace("%APPDATA%", "") or not WIN
    assert fi._attrs(str(f)) & fi.R and fi._attrs(str(ini)) & (fi.H | fi.S) == fi.H | fi.S
    # 표지가 바뀌면 다른 그림 파일로
    old = text
    assert fi.apply(str(f), _pic(data / "b.png", (10, 200, 10))) == "ok" and ini.read_bytes().decode("ascii") != old
    assert fi.revert(str(f)) and not ini.exists() and not fi._attrs(str(f)) & fi.R
    assert not fi.revert(str(f))


def test_existing_desktop_ini_is_kept_and_foreign_icons_untouched(data):
    pic = _pic(data / "a.png")
    # 다른 설정이 든 desktop.ini (UTF-16, 한글): 그림 줄만 더했다가 그대로 돌려놓는다
    a = data / "A"
    a.mkdir()
    raw = b"\xff\xfe" + "[.ShellClassInfo]\r\nInfoTip=내 설명\r\n[ViewState]\r\nMode=4\r\n".encode("utf-16-le")
    (a / "desktop.ini").write_bytes(raw)
    assert fi.apply(str(a), pic) == "ok"
    t = (a / "desktop.ini").read_bytes()[2:].decode("utf-16-le")
    assert t.startswith("[.ShellClassInfo]\r\nIconResource=") and "InfoTip=내 설명" in t and "Mode=4" in t
    assert fi.revert(str(a)) and (a / "desktop.ini").read_bytes() == raw
    # 사용자가 따로 정한 그림은 건드리지 않는다
    b = data / "B"
    b.mkdir()
    mine = b"[.ShellClassInfo]\r\nIconFile=D:\\my.ico\r\nIconIndex=0\r\n"
    (b / "desktop.ini").write_bytes(mine)
    assert fi.apply(str(b), pic) == "own" and (b / "desktop.ini").read_bytes() == mine
    # 우리가 바꾼 뒤 사용자가 다른 그림으로 바꾸면, 되돌리기가 그것을 지우지 않는다
    c = data / "C"
    c.mkdir()
    fi.apply(str(c), pic)
    fi._set_attrs(str(c / "desktop.ini"), fi.NORMAL)
    (c / "desktop.ini").write_bytes(mine)
    assert not fi.revert(str(c)) and (c / "desktop.ini").read_bytes() == mine


def test_targets_include_the_numbered_folder_above(data):
    recs = [{"path": str(data / "RJ01234567 용사" / "Game")}, {"path": str(data / "RJ01111111 모음" / "가")},
            {"path": str(data / "RJ01111111 모음" / "나")}, {"path": str(data / "RJ02222222 별")}, {"path": str(data / "그냥" / "겨울")}]
    got = [os.path.relpath(p, data).replace("\\", "/") for p, _r in fi.targets(recs)]
    assert got == ["RJ01234567 용사/Game", "RJ01234567 용사", "RJ01111111 모음/가", "RJ01111111 모음/나", "RJ02222222 별", "그냥/겨울"]


def test_folder_picture_orders(gworld, monkeypatch):
    """켜기 → 찾은 표지가 폴더 그림으로, 아니에요 → 그 폴더만 원래대로, 끄기 → 모두 원래대로."""
    app, c, make, jr, gdir, store = gworld
    from bangju.engine.menu import gameinfo as gm

    _nogap(monkeypatch)
    import test_160 as t160

    b = io.BytesIO()
    from PIL import Image

    Image.new("RGB", (560, 420), (1, 90, 200)).save(b, "JPEG")
    monkeypatch.setattr(t160, "JPG", b.getvalue())
    fi._fake.clear()
    monkeypatch.setattr(gm, "_test_client", _client(FakeSites()))
    for n in ("RJ01234567 용사", "별의 마을", "겨울 이야기"):
        _mv_game(gdir, n)
    a, star, none = (gdir / n / "desktop.ini" for n in ("RJ01234567 용사", "별의 마을", "겨울 이야기"))
    cl = Client(app, c.test_name)
    card = {m["cmd"]: m for m in cl.ask("hello", {"client": "moa"})["result"]["menu"]}
    assert card["games.icons.sync"]["changes"] == "files" and "net" not in card["games.icons.sync"]
    assert _done(cl, cl.ask("games.scan", {"roots": [str(gdir)]}))["event"] == "job.done"
    assert cl.ask("games.icons.sync", {"on": True})["error"]["code"] == "needs_confirm"
    # 폴더 그림을 안 켰으면 찾아도 폴더는 그대로
    cl.ask("games.info.setup", {"on": True, "adult": True, "confirmed": True})
    end = _done(cl, cl.ask("games.info.find"))
    assert end["result"]["found"] == 1 and end["result"]["icons"] is None and not a.exists()
    end = _done(cl, cl.ask("games.icons.sync", {"on": True, "confirmed": True}))
    assert end["result"]["changed"] == 2 and a.exists() and star.exists() and not none.exists()
    row = {g["folder"]: g for g in cl.ask("games.list")["result"]["games"]}
    assert cl.ask("games.list")["result"]["info"]["folder"] is True
    log = row["별의 마을"]["info_log"]
    assert log["when"] and any("별의 마을" in x for x in log["asked"]) and any(x.startswith("DLsite 번호 RJ01234567")
                                                                          for x in row["RJ01234567 용사"]["info_log"]["asked"])
    assert row["겨울 이야기"]["info_log"]["asked"]
    # 틀린 작품을 떼면 그 폴더만 돌아온다
    _done(cl, cl.ask("games.info.set", {"path": str(star.parent), "clear": True}))
    assert not star.exists() and a.exists()
    # 내 그림을 표지로 하면 그 폴더도
    cl.ask("games.info.cover", {"path": str(none.parent), "image": _pic(gdir.parent / "내.png")})
    assert none.exists()
    end = _done(cl, cl.ask("games.icons.sync", {"on": False, "confirmed": True}))
    assert end["result"]["reverted"] == 2 and not a.exists() and not none.exists() and not gi.options()["folder"]


@needs_7z
def test_unpacked_game_gets_its_picture_again(gworld, monkeypatch):
    """압축 보관했다가 풀면 폴더의 '그림 있음' 표시가 빠진다 → 풀기가 끝나면 다시 켠다."""
    app, c, make, jr, gdir, store = gworld
    fi._fake.clear()
    d = _mv_game(gdir, "겨울 이야기")
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    _done(cl, cl.ask("games.scan", {"roots": [str(gdir)]}))
    cl.ask("games.info.cover", {"path": str(d), "image": _pic(gdir.parent / "내.png")})
    _done(cl, cl.ask("games.icons.sync", {"on": True, "confirmed": True}))
    assert (d / "desktop.ini").exists() and fi._attrs(str(d)) & fi.R
    end = _done(cl, cl.ask("games.archive", {"path": str(d), "dest": str(store), "confirmed": True}))
    assert end["event"] == "job.done" and not d.exists(), end
    fi._fake.clear()  # 압축에는 맨 위 폴더의 표시가 안 들어간다
    end = _done(cl, cl.ask("games.unpack", {"archive": end["result"]["archive"], "confirmed": True}))
    assert end["event"] == "job.done" and (d / "desktop.ini").exists() and fi._attrs(str(d)) & fi.R
    assert fi.revert(str(d)) and not (d / "desktop.ini").exists()  # 원래 없던 것이니 지우고 끝


# ------------------------------------------------------------ 더 잘 찾기 · 골라 보기 · 도구 빼기
def test_titles_split_and_brackets():
    t = gi.titles_for({"name": "CampAtTheLake", "folder": "[Circle] Camp At The Lake v1.0"})
    assert t["en"] == ["Camp At The Lake"]
    t = gi.titles_for({"name": "별이와 달이 (Star & Moon) v1.10 (25.11.09) (한글패치)", "folder": "x1"})
    assert "Star & Moon" in t["en"] and not any("25" in x or "패치" in x for v in t.values() for x in v)
    assert gi.similarity("Star And Moon", "Star & Moon") == 1.0
    assert gi.titles_for({"name": "HOSHI 호시 - 별의 소녀", "folder": ""})["en"] == ["HOSHI"]


def test_demo_is_not_the_game(monkeypatch):
    monkeypatch.setattr(gi, "steam_search", lambda c, q, lang: [{"site": "steam", "id": str(i), "title": t} for i, t in
                                                             enumerate(("Star Town Demo", "Star Town Soundtrack", "Star Town 외전"))])
    for f in ("vndb_search", "dlsite_search"):
        monkeypatch.setattr(gi, f, lambda c, q: [])
    asked = []
    got = gi.search(gi.Client(), {"en": ["Star Town"]}, asked=asked)
    assert [x["title"] for x in got] == ["Star Town 외전"] and asked == ["Steam 제목 'Star Town'", "VNDB 제목 'Star Town'", "DLsite 제목 'Star Town'"]


def test_old_tools_leave_the_list(gworld):
    """1.5.0 때 게임으로 적힌 도구가, 지금은 게임 폴더 목록에 없는 곳이라 계속 남아 있던 것."""
    from bangju.core import gamecache, gamemarks

    app, c, make, jr, gdir, store = gworld
    game = _mv_game(gdir, "겨울 이야기")
    tool = gdir.parent / "다른 드라이브" / "ffmpeg"
    kept = gdir.parent / "다른 드라이브" / "내가 넣은 도구"
    real = _mv_game(gdir.parent / "다른 드라이브", "봄 이야기")
    for d, exe in ((tool, "ffmpeg.exe"), (kept, "ffprobe.exe")):
        d.mkdir(parents=True)
        (d / exe).write_bytes(b"MZ")
        (d / "readme.txt").write_text("x")
    rec = lambda p: {"path": str(p), "name": pathlib.Path(p).name}  # noqa: E731
    gamecache.save([rec(tool), rec(kept), rec(real)], [str(gdir.parent / "다른 드라이브")])
    gamemarks.set_mark(str(kept), True)
    gamecache.save_merged([rec(game)], [str(gdir)], [])
    d = gamecache.load()
    assert {pathlib.Path(g["path"]).name for g in d["games"]} == {"겨울 이야기", "봄 이야기", "내가 넣은 도구"}
    assert [pathlib.Path(u["path"]).name for u in d["unsure"]] == ["ffmpeg"] and "도구" in d["unsure"][0]["why"]


def test_filter_number_and_address_in_the_window(gworld, monkeypatch):
    from PySide6.QtCore import QUrl
    from PySide6.QtWidgets import QApplication

    app, c, make, jr, gdir, store = gworld
    from bangju.engine.menu import gameinfo as gm
    from bangju.settings import Settings
    from bangju.ui import games_info as gin
    from bangju.ui import games_tab as gt

    _nogap(monkeypatch)
    monkeypatch.setattr(gm, "_test_client", _client(FakeSites()))
    for n in ("RJ01234567 용사", "별의 마을", "겨울 이야기"):
        _mv_game(gdir, n)
    gi.set_options(on=True, adult=True)
    s = Settings.load()
    s.game_folders = [str(gdir)]
    tab, panel = gt.GamesTab(s), gt.GamePanel()
    tab.gameSelected.connect(panel.show_game)
    tab.show()

    def wait(cond):
        for _ in range(1500):
            _pump(app, 0.02)
            if cond():
                return
        raise AssertionError("기다리다 끝")

    tab.start_scan()
    wait(lambda: not tab._scan_job)
    tab.find_info()
    wait(lambda: not tab._info_job)
    assert "모두 보기" in tab.status.text()
    rows = [tab.game_list.topLevelItem(i) for i in range(3)]
    it = next(r for r in rows if "RJ01234567" in r.text(5))
    assert it.text(9) == "RJ01234567" and it.text(10) == "찾음"
    assert [tab.info_filter.itemText(i).split("(")[-1] for i in range(4)] == ["3)", "1)", "1)", "2)"]
    for i, want in ((1, {"별의 마을"}), (2, {"겨울 이야기"}), (0, None)):
        tab.info_filter.setCurrentIndex(i)
        shown = {pathlib.Path(r.data(0, gt.ROLE).path).name for r in rows if not r.isHidden()}
        assert shown == want if want else len(shown) == 3
    tab.game_list.setCurrentItem(it)
    text = panel.body.toPlainText()
    assert "작품 번호" in text and "작품 주소" in text and "https://www.dlsite.com" in text and "찾은 기록" in text
    panel._on_link(QUrl("copy:RJ01234567"))
    assert QApplication.clipboard().text() == "RJ01234567"
    # 게임에서 바로 레지스트리 흔적 찾기로: 지금 이름과 원래 제목을 같이 넘긴다
    got = []
    tab.tracesRequested.connect(got.append)
    tab.tracesRequested.emit(tab.trace_names(it.data(0, gt.ROLE)))
    assert got and got[0][0][0] == "勇者の夏" and got[0][1] == ["夏空工房"]
    # 설정 창에서 폴더 그림을 켜고 끄면 바로 바꾼다
    for on in (True, False):
        monkeypatch.setattr(gin.SetupDialog, "exec", lambda d, on=on: (d.folder.setChecked(on), gin.QDialog.DialogCode.Accepted)[1])
        tab.setup_info()
        wait(lambda: not tab._info_job)
        assert gi.options()["folder"] is on and ("바꿨어요" if on else "원래대로") in tab.status.text()
    tab.hide()


# ------------------------------------------------------------ 진짜 윈도우
@pytest.mark.skipif(not WIN, reason="진짜 윈도우 레지스트리")
def test_windows_real_registry_round_trip(tmp_path):
    """시험기 레지스트리에 지어낸 프로그램 흔적을 만들고 → 찾기 → 백업하고 지우기 → 되돌리기."""
    import winreg

    from bangju.core import journal, uninstall

    name = "Bangju Selftest Starlight"
    admin = uninstall.is_admin()
    p = rc.packed_guid(CODE)
    keys = [("HKCU", rf"Software\{name}"), ("HKCU", rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{name}"),
            ("HKCU", rf"Software\Classes\VirtualStore\MACHINE\SOFTWARE\WOW6432Node\{name}")]
    if admin:
        keys += [("HKLM", rf"SOFTWARE\WOW6432Node\{name}"), ("HKLM", rf"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{name}"),
                 ("HKLM", rf"SOFTWARE\Classes\Installer\Products\{p}"),
                 ("HKLM", rf"SOFTWARE\Classes\Installer\UpgradeCodes\0000000000000000000000000000BA17")]
    root = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE}
    acc = winreg.KEY_ALL_ACCESS | winreg.KEY_WOW64_64KEY
    reg = regtool.default_reader()
    try:
        for h, k in keys:
            with winreg.CreateKeyEx(root[h], k, 0, acc) as x:
                if "UpgradeCodes" in k:
                    winreg.SetValueEx(x, p, 0, winreg.REG_SZ, "")
                    continue
                winreg.SetValueEx(x, "ProductName" if "Products" in k else "DisplayName", 0, winreg.REG_SZ, name)
                winreg.SetValueEx(x, "InstallLocation", 0, winreg.REG_SZ, "Q:\\없는 폴더\\별빛")
                winreg.SetValueEx(x, "숫자", 0, winreg.REG_DWORD, 7)
        r = rc.find([name], reg)
        found = {q.key.lower() for t in r.traces for q in t.parts}
        assert {f"{h}\\{k}".lower() for h, k in keys} <= found, r.traces
        j = journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "root"))
        bid, res = j.move_files("programs", "레지스트리 흔적 지우기: 시험", rc.moves(r.traces))
        assert not res.failed and res.ok == len(rc.moves(r.traces)), res.failed
        assert not rc.find([name], reg).traces
        back = j.restore_moves(j.moves(bid))
        assert not back.failed
        for h, k in keys:
            v = reg.values(f"{h}\\{k}")
            assert (v == {p: ""}) if "UpgradeCodes" in k else (v["숫자"] == 7 and v["InstallLocation"] == "Q:\\없는 폴더\\별빛"), (k, v)
        j.close()
    finally:
        for h, k in keys:
            try:
                winreg.DeleteKeyEx(root[h], k, winreg.KEY_WOW64_64KEY)
            except OSError:
                pass


@pytest.mark.skipif(not WIN, reason="진짜 윈도우 탐색기")
def test_windows_explorer_sees_the_picture(tmp_path, monkeypatch):
    """윈도우에 직접 물어본다: 이 폴더의 그림이 우리 .ico 인지, 되돌리면 보통 폴더 그림인지."""
    import ctypes
    from ctypes import wintypes

    monkeypatch.setenv("BANGJU_DATA_DIR", str(pathlib.Path(os.environ["APPDATA"]) / "Bangju-selftest"))

    class INFO(ctypes.Structure):
        _fields_ = [("hIcon", wintypes.HANDLE), ("iIcon", ctypes.c_int), ("attrs", wintypes.DWORD),
                    ("name", ctypes.c_wchar * 260), ("type", ctypes.c_wchar * 80)]

    sh = ctypes.WinDLL("shell32")
    ctypes.WinDLL("ole32").CoInitializeEx(None, 2)
    sh.SHGetFileInfoW.argtypes = [ctypes.c_wchar_p, wintypes.DWORD, ctypes.POINTER(INFO), wintypes.UINT, wintypes.UINT]
    sh.SHGetFileInfoW.restype = ctypes.c_size_t

    def where(p):
        i = INFO()
        sh.SHGetFileInfoW(str(p), 0, ctypes.byref(i), ctypes.sizeof(i), 0x1000)  # SHGFI_ICONLOCATION
        return i.name

    f = tmp_path / "게임 폴더 (한글)"
    f.mkdir()
    (f / "Game.exe").write_bytes(b"MZ")
    plain = where(f)
    assert fi.apply(str(f), _pic(tmp_path / "a.png")) == "ok"
    print("그림 자리:", plain, "→", where(f), file=sys.stderr)
    name = fi.make_ico(str(tmp_path / "a.png"))
    assert where(f).lower().endswith(name.lower()), where(f)
    assert fi._attrs(str(f / "desktop.ini")) & 6 == 6
    # 폴더에 '읽기 전용' 표시가 있어도 게임이 파일을 쓰고, 이름 바꾸기·옮기기가 된다
    (f / "save.dat").write_text("x")
    g = tmp_path / "옮긴 폴더"
    os.rename(f, g)
    os.rename(g, f)
    # 다른 표지로 바꾸고(숨김 파일 다시 쓰기) 되돌리기
    assert fi.apply(str(f), _pic(tmp_path / "b.png", (1, 2, 200))) == "ok"
    assert fi.revert(str(f)) and not (f / "desktop.ini").exists() and not fi._attrs(str(f)) & 1
    assert name.lower() not in where(f).lower()
    assert winfs.norm(str(f)) not in fi.jsonfile.read(fi._state_path())
