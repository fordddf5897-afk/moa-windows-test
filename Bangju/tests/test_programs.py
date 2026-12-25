import os
import struct

import pytest

from bangju.core import journal, programs, regtool
from bangju.core.programs import Env, Program

U = "HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall"
U32 = "HKLM\\SOFTWARE\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\Uninstall"
UCU = "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall"
RUN = "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run"


def _w(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode("utf-8"))


def make_lnk(path, target):
    """LinkInfo(LocalBasePath)만 있는 최소한의 .lnk"""
    clsid = bytes.fromhex("0114020000000000c000000000000046")
    header = struct.pack("<I", 0x4C) + clsid + struct.pack("<I", 0x2) + b"\0" * (76 - 24)
    volume = struct.pack("<IIII", 0x11, 3, 0, 0x10) + b"\0"
    base = target.encode("cp949") + b"\0"
    hdr = 0x1C
    vol_off = hdr
    base_off = vol_off + len(volume)
    suffix_off = base_off + len(base)
    body = volume + base + b"\0"
    li = struct.pack("<IIIIIII", hdr + len(body), hdr, 1, vol_off, base_off, 0, suffix_off) + body
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(header + li)


def build_world(t: str):
    env = Env(
        program_files=[os.path.join(t, "PF"), os.path.join(t, "PF86")],
        program_data=os.path.join(t, "PD"),
        appdata=os.path.join(t, "AD", "Roaming"),
        local_appdata=os.path.join(t, "AD", "Local"),
        local_low=os.path.join(t, "AD", "LocalLow"),
        documents=os.path.join(t, "Docs"),
        start_menus=[os.path.join(t, "SM", "Programs")],
        desktops=[os.path.join(t, "Desk")],
        windir=os.path.join(t, "Windows"),
        home=t,
        taskbar=os.path.join(t, "TB"),
    )
    for d in [*env.program_files, env.program_data, env.appdata, env.local_appdata, env.local_low, env.documents,
              *env.start_menus, *env.desktops, env.windir]:
        os.makedirs(d, exist_ok=True)
    programs.set_env(env)
    inst = os.path.join(env.program_files[0], "Foo Soft", "Foo Editor")
    upd = os.path.join(env.program_files[0], "Foo Soft", "Updater")
    _w(os.path.join(inst, "config", "user.ini"), "left")  # 제거 뒤에 남은 설정 파일
    _w(os.path.join(upd, "updater.exe"), "u")
    reg = regtool.FakeRegistry({
        f"{U}\\FooEditor": {"DisplayName": "Foo Editor 1.2 (x64)", "Publisher": "Foo Soft Inc.",
                            "InstallLocation": inst, "UninstallString": '"' + os.path.join(inst, "unins000.exe") + '"',
                            "DisplayVersion": "1.2", "EstimatedSize": 2048, "InstallDate": "20240301"},
        f"{U}\\FooUpdater": {"DisplayName": "Foo Soft Updater", "Publisher": "Foo Soft Inc.",
                             "InstallLocation": upd, "UninstallString": '"' + os.path.join(upd, "uninst.exe") + '"'},
        f"{U}\\{{11111111-2222-3333-4444-555555555555}}": {
            "DisplayName": "Microsoft Visual C++ 2015-2022 Redistributable (x64) - 14.38",
            "Publisher": "Microsoft Corporation", "UninstallString": "MsiExec.exe /I{11111111-2222-3333-4444-555555555555}",
            "WindowsInstaller": 1},
        f"{U}\\Edge": {"DisplayName": "Microsoft Edge", "UninstallString": "setup.exe --uninstall"},
        f"{U}\\NV": {"DisplayName": "NVIDIA Graphics Driver 551.23", "Publisher": "NVIDIA Corporation",
                     "UninstallString": "rundll32 nvi"},
        f"{U32}\\RTP": {"DisplayName": "RPG Maker VX Ace RTP", "Publisher": "Enterbrain",
                        "UninstallString": '"C:\\RTP\\unins000.exe"'},
        f"{U}\\BD": {"DisplayName": "Bitdefender Total Security", "Publisher": "Bitdefender",
                     "UninstallString": '"C:\\BD\\uninst.exe"'},
        f"{UCU}\\DMMGamePlayer": {"DisplayName": "DMM GAME PLAYER", "Publisher": "DMM GAMES",
                                  "UninstallString": '"C:\\DMM\\uninst.exe"'},
        f"{U}\\KB5000001": {"DisplayName": "Security Update for Windows (KB5000001)", "ParentKeyName": "Windows",
                            "UninstallString": "x"},
        f"{U}\\Hidden": {"DisplayName": "Some Component", "SystemComponent": 1, "UninstallString": "x"},
        f"{U}\\Steam App 12345": {"DisplayName": "Some Visual Novel", "UninstallString": "steam://uninstall/12345"},
        "HKCU\\Software\\Foo Soft\\Foo Editor": {"Theme": "dark"},
        "HKCU\\Software\\Foo Soft\\Updater": {"Last": 1},
        "HKCU\\Software\\FooEditor": {"x": 1},
        "HKCU\\Software\\Microsoft\\FooEditor": {"x": 1},  # 보호하는 곳: 후보에서 빠져야 함
        RUN: {"FooEditorTray": '"' + os.path.join(inst, "tray.exe") + '" /min', "Other": '"C:\\Other\\other.exe"'},
    })
    return env, reg, inst, upd


@pytest.fixture()
def world(tmp_path):
    yield build_world(str(tmp_path))
    programs.set_env(None)


def test_read_and_classify(world):
    env, reg, inst, upd = world
    progs = programs.read_programs(reg)
    names = [p.name for p in progs]
    assert "Foo Editor 1.2 (x64)" in names and len(progs) == 11
    programs.classify(progs, game_paths=[])
    by = {p.name: p for p in progs}
    foo = by["Foo Editor 1.2 (x64)"]
    assert foo.install_date == "2024-03-01" and foo.size == 2048 * 1024 and foo.install_dir == inst
    assert foo.protect == "" and not foo.hidden
    vc = by["Microsoft Visual C++ 2015-2022 Redistributable (x64) - 14.38"]
    assert vc.msi and vc.msi_code.startswith("{") and "공용 런타임" in vc.tags and vc.protect == "caution"
    assert by["Microsoft Edge"].protect == "block"
    assert by["NVIDIA Graphics Driver 551.23"].protect == "block"
    rtp = by["RPG Maker VX Ace RTP"]
    assert rtp.rtp == "VXAce" and "쯔구르 RTP" in rtp.tags and rtp.scope == "32"
    assert "백신" in by["Bitdefender Total Security"].tags
    assert "인증 해제" in by["DMM GAME PLAYER"].tags and by["DMM GAME PLAYER"].scope == "user"
    assert by["Security Update for Windows (KB5000001)"].hidden
    assert by["Some Component"].hidden
    assert "Steam" in by["Some Visual Novel"].tags


def test_build_command(world, tmp_path):
    from bangju.core import uninstall

    env, reg, inst, upd = world
    progs = {p.name: p for p in programs.read_programs(reg)}
    vc = progs["Microsoft Visual C++ 2015-2022 Redistributable (x64) - 14.38"]
    assert uninstall.build_command(vc, False).text == "msiexec.exe /x {11111111-2222-3333-4444-555555555555}"
    assert uninstall.build_command(vc, True).text.endswith("/qb /norestart")
    foo = progs["Foo Editor 1.2 (x64)"]
    c = uninstall.build_command(foo, True)
    assert c.quiet and "/VERYSILENT" in c.text
    steam = uninstall.build_command(progs["Some Visual Novel"], False)
    assert steam.kind == "url" and steam.text == "steam://uninstall/12345"
    p = Program(key="k", scope="64", name="x", uninstall="C:\\Program Files\\My App\\uninst.exe /S")
    assert uninstall.build_command(p, False).text == '"C:\\Program Files\\My App\\uninst.exe" /S'


def test_leftovers(world):
    env, reg, inst, upd = world
    progs = programs.read_programs(reg)
    foo = next(p for p in progs if p.name.startswith("Foo Editor"))
    # 제거 프로그램이 돌고 난 뒤: 설치 항목은 지워졌고 일부 파일이 남았다
    reg.delete_key(foo.key)
    appdata_dir = os.path.join(env.appdata, "Foo Soft", "Foo Editor")
    _w(os.path.join(appdata_dir, "settings.json"), "{}")
    _w(os.path.join(env.appdata, "FooEditor", "cache.bin"), b"c" * 100)
    _w(os.path.join(env.appdata, "Foo Soft", "Updater", "state.json"), "{}")  # 남은 프로그램 것
    _w(os.path.join(env.local_low, "Foo Soft", "Foo Editor", "save01.sav"), "s")
    _w(os.path.join(env.documents, "Foo Editor", "my work.txt"), "mine")
    _w(os.path.join(env.appdata, "FooEditorPlugins", "p.dll"), "p")  # 이름 일부만 겹침
    make_lnk(os.path.join(env.desktops[0], "Foo Editor.lnk"), os.path.join(inst, "foo.exe"))  # 대상 없음
    make_lnk(os.path.join(env.desktops[0], "Updater.lnk"), os.path.join(upd, "updater.exe"))  # 살아 있음
    remaining = [p for p in progs if p is not foo]
    lo = programs.find_leftovers([foo], remaining, reg, env)
    got = {(x.kind, x.display, x.confidence) for x in lo}
    assert ("dir", inst, "high") in got
    assert ("dir", appdata_dir, "medium") in got
    assert ("dir", os.path.join(env.appdata, "FooEditor"), "medium") in got
    assert ("dir", os.path.join(env.local_low, "Foo Soft", "Foo Editor"), "medium") in got
    assert ("dir", os.path.join(env.documents, "Foo Editor"), "low") in got
    assert ("dir", os.path.join(env.appdata, "FooEditorPlugins"), "low") in got
    assert ("shortcut", os.path.join(env.desktops[0], "Foo Editor.lnk"), "high") in got
    assert ("regkey", "HKCU\\Software\\Foo Soft\\Foo Editor", "medium") in got
    assert ("regkey", "HKCU\\Software\\FooEditor", "medium") in got
    assert ("regvalue", f"{RUN} → FooEditorTray", "high") in got
    paths = {x.path for x in lo}
    # 남은 프로그램(Updater)의 것, 게시자 폴더 통째, 보호하는 키는 후보가 아니다
    assert os.path.join(env.appdata, "Foo Soft") not in paths
    assert os.path.join(env.appdata, "Foo Soft", "Updater") not in paths
    assert not any("Updater" in p for p in paths)
    assert "HKCU\\Software\\Microsoft\\FooEditor" not in paths
    low_save = next(x for x in lo if x.path.endswith(os.path.join("LocalLow", "Foo Soft", "Foo Editor")))
    assert low_save.save_hint and not low_save.checked_default
    assert next(x for x in lo if x.path == inst).checked_default


def test_orphans(world):
    env, reg, inst, upd = world
    progs = programs.read_programs(reg)
    _w(os.path.join(env.appdata, "OldTool", "settings.ini"), "x")
    _w(os.path.join(env.appdata, "Foo Soft", "Updater", "state.json"), "{}")
    _w(os.path.join(env.appdata, "Microsoft", "x.dat"), "x")
    _w(os.path.join(env.local_low, "IndieDev", "CoolGame", "save1.dat"), "s")
    _w(os.path.join(env.program_files[1], "PortableThing", "thing.exe"), "e")
    _w(os.path.join(env.program_files[1], "Linked", "linked.exe"), "e")
    make_lnk(os.path.join(env.start_menus[0], "Linked.lnk"), os.path.join(env.program_files[1], "Linked", "linked.exe"))
    _w(os.path.join(env.program_data, "GameDir", "game.exe"), "g")
    orphans = programs.find_orphans(progs, reg, env, game_paths=[os.path.join(env.program_data, "GameDir")])
    by = {o.name: o for o in orphans}
    assert "OldTool" in by and "IndieDev" in by and "PortableThing" in by
    assert "Foo Soft" not in by and "Microsoft" not in by and "Linked" not in by and "GameDir" not in by
    assert "세이브" in by["IndieDev"].save_hint
    assert any("실행 파일" in n for n in by["PortableThing"].notes)


class FakeRegTool:
    """journal이 쓰는 regtool 대신: FakeRegistry 위에서 내보내기·지우기·가져오기"""

    RegError = regtool.RegError

    def __init__(self, fake: regtool.FakeRegistry):
        self.fake = fake
        self.saved: dict[str, tuple] = {}

    def export_key(self, key, path):
        keys = {k: v for k, v in self.fake.data.items() if k == key.lower() or k.startswith(key.lower() + "\\")}
        with open(path, "w", encoding="utf-16") as f:
            f.write(repr(keys))
        self.saved[path] = ("key", key, keys)

    def delete_key(self, key):
        self.fake.delete_key(key)

    def export_value(self, key, name, path):
        with open(path, "w", encoding="utf-16") as f:
            f.write(regtool.value_reg_text(key, name, self.fake.values(key)[name], 1))
        self.saved[path] = ("value", key, name, self.fake.values(key)[name])

    def delete_value(self, key, name):
        del self.fake.data[regtool.short(key).lower()][name]

    def import_file(self, path):
        info = self.saved[path]
        if info[0] == "key":
            for k, v in info[2].items():
                self.fake.data[k] = dict(v)
        else:
            self.fake.data[regtool.short(info[1]).lower()][info[2]] = info[3]


def test_journal_registry(tmp_path, world):
    env, reg, inst, upd = world
    j = journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "root"))
    j.reg = FakeRegTool(reg)
    items = [
        journal.MoveItem(src="HKCU\\Software\\FooEditor", size=0, reg_key="HKCU\\Software\\FooEditor", reason="잔여물"),
        journal.MoveItem(src=RUN, size=0, reg_key=RUN, reg_value="FooEditorTray", reason="시작프로그램"),
        journal.MoveItem(src=inst, size=4, reason="설치 폴더"),
    ]
    bid, res = j.move_files("programs", "프로그램 잔여물", items)
    assert res.ok == 3, res.failed
    assert not reg.exists("HKCU\\Software\\FooEditor")
    assert "FooEditorTray" not in reg.values(RUN) and "Other" in reg.values(RUN)
    assert not os.path.exists(inst)
    rows = j.moves(bid)
    assert {r.action for r in rows} == {"regkey", "regvalue", "quarantine"}
    assert all(os.path.exists(r.dst) for r in rows)
    b = j.batches()[0]
    assert b.held_count == 3
    res = j.restore_batch(bid)
    assert res.ok == 3, res.failed
    assert reg.exists("HKCU\\Software\\FooEditor") and reg.values("HKCU\\Software\\FooEditor") == {"x": 1}
    assert reg.values(RUN)["FooEditorTray"].endswith("/min")
    assert os.path.exists(os.path.join(inst, "config", "user.ini"))
    j.close()
