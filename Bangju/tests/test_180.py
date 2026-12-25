"""1.8.0: 레지스트리 전체에서 '가리키는 폴더·파일이 없는' 흔적 찾기."""

import os
import time
import warnings

import pytest

from bangju.core import regclean as rc
from bangju.core import regsweep as rs
from bangju.core import regtool
from test_programs import FakeRegTool

WIN = os.name == "nt"
U = "HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall"
A, B, C = (f"{{0000000{i}-ABCD-4321-9876-0123456789AB}}" for i in (1, 2, 3))
UD = rc.USERDATA + "\\S-1-5-18\\Products\\"
HERE = {"c:\\apps\\moon", "c:\\apps\\moon\\moon.exe", "c:\\apps\\moon\\unins000.exe", "c:\\apps\\keeper\\unins.exe", "c:\\apps\\keeper",
        "c:\\windows\\installer\\ok.msi", "c:\\apps", "c:\\programdata\\package cache"}


def look(p):
    """가짜 PC: C: 만 있고, HERE 에 있는 것만 있다. E: 는 빼 둔 외장 드라이브."""
    p = p.strip().rstrip("\\").lower()
    if not rs._ABS.match(p):
        return None
    return None if not p.startswith("c:") else p in HERE


def world():
    pk = {k: rc.packed_guid(k) for k in (A, B, C)}
    lost = rc.packed_guid("{00000009-ABCD-4321-9876-0123456789AB}")
    un = lambda **k: k  # noqa: E731
    return regtool.FakeRegistry({
        # 깨끗하게 깔려 있는 것
        U + "\\Moon": un(DisplayName="Moon Player", InstallLocation="C:\\Apps\\Moon", Publisher="Nova Works", UninstallString='"C:\\Apps\\Moon\\unins000.exe"'),
        # 폴더도 제거 프로그램도 없음 → 확실
        U + "\\Star": un(DisplayName="Starlight", InstallLocation="C:\\Apps\\Star", UninstallString='"C:\\Apps\\Star\\unins000.exe"'),
        # 폴더는 없지만 제거 프로그램은 있음 (스팀 게임 등) → 가능성
        U + "\\Steam App 1": un(DisplayName="Keeper Tale", InstallLocation="C:\\Apps\\Tale", UninstallString='"C:\\Apps\\Keeper\\unins.exe" x://1'),
        # 자리는 안 적혀 있고 제거 프로그램만 없음: 폴더째 없으면 확실, 공용 자리면 애매
        U + "\\Old": un(DisplayName="Old Tool", UninstallString="C:\\Apps\\Old\\uninst.exe /S"),
        U + "\\Runtime": un(DisplayName="Nova Runtime", UninstallString='"C:\\ProgramData\\Package Cache\\{x}\\setup.exe" /uninstall'),
        # 빼 둔 드라이브 → 안 내민다
        U + "\\Ext": un(DisplayName="Travel Game", InstallLocation="E:\\Games\\Travel", UninstallString='"E:\\Games\\Travel\\un.exe"'),
        # 자리를 모르는 것 → 안 내민다
        U + "\\Unknown": un(DisplayName="Unknown Thing", UninstallString="rundll32 x.dll,Un"),
        # MSI: A 폴더도 설치 파일도 없음 / B 폴더는 없지만 설치 파일은 있음 / C 멀쩡
        U + "\\" + A: un(DisplayName="Msi Broken", InstallLocation="C:\\Apps\\MsiA\\", UninstallString=f"MsiExec.exe /X{A}", WindowsInstaller=1),
        U + "\\" + B: un(DisplayName="Msi Removable", InstallLocation="C:\\Apps\\MsiB", UninstallString=f"MsiExec.exe /X{B}", WindowsInstaller=1),
        U + "\\" + C: un(DisplayName="Moon Msi", InstallLocation="C:\\Apps\\Moon", UninstallString=f"MsiExec.exe /X{C}", WindowsInstaller=1),
        **{f"HKLM\\SOFTWARE\\Classes\\Installer\\Products\\{pk[k]}": {"ProductName": n} for k, n in ((A, "Msi Broken"), (B, "Msi Removable"), (C, "Moon Msi"))},
        f"HKLM\\SOFTWARE\\Classes\\Installer\\Products\\{lost}": {"ProductName": "Lost Product"},
        **{f"{UD}{pk[k]}\\InstallProperties": {"InstallLocation": d, "LocalPackage": m, "DisplayName": "x"} for k, d, m in (
            (A, "C:\\Apps\\MsiA\\", "C:\\Windows\\Installer\\no.msi"), (B, "C:\\Apps\\MsiB", "C:\\Windows\\Installer\\ok.msi"),
            (C, "C:\\Apps\\Moon", "C:\\Windows\\Installer\\ok.msi"))},
        "HKLM\\SOFTWARE\\Classes\\Installer\\UpgradeCodes\\00000000000000000000000000000001": {pk[A]: "", pk[C]: ""},
        # 실행 파일 경로 · 시작 프로그램
        rc.APP_PATHS[0] + "\\star.exe": {"": "C:\\Apps\\Star\\star.exe", "Path": "C:\\Apps\\Moon"},
        rc.APP_PATHS[0] + "\\moon.exe": {"": "C:\\Apps\\Moon\\moon.exe"},
        rc.APP_PATHS[0] + "\\empty.exe": {"Path": "C:\\Apps\\Star"},
        "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run": {"Star": '"C:\\Apps\\Star\\tray.exe" /s', "Moon": "C:\\Apps\\Moon\\moon.exe",
                                                                   "Ext": "E:\\t.exe"},
        # 프로그램 설정
        "HKCU\\Software\\Star Soft\\Starlight\\1.0": {"InstallPath": "C:\\Apps\\Star"},
        "HKCU\\Software\\Solo Tool": {"Install_Dir": "C:\\Apps\\Solo", "Lang": "ko"},
        "HKCU\\Software\\Versioned App\\3.2": {"InstallDir": "C:\\Apps\\V32\\app.exe"},
        "HKCU\\Software\\Recent Only": {"LastFile": "C:\\Docs\\gone.txt", "Lang": "ko"},  # 설치 자리가 아님
        "HKCU\\Software\\Nova Works\\Old Player": {"Path": "C:\\Apps\\OldPlayer"},  # 같은 회사 것은 아직 깔려 있음
        "HKCU\\Software\\Nova Works\\Moon Player": {"Path": "C:\\Apps\\WasHere"},  # 깔려 있는 프로그램의 옛 값
        "HKCU\\Software\\Mixed": {"InstallPath": "C:\\Apps\\Gone"}, "HKCU\\Software\\Mixed\\Now": {"Path": "C:\\Apps\\Moon"},
        "HKCU\\Software\\Ext Soft\\Game": {"Path": "E:\\Games\\Travel"},
        "HKCU\\Software\\Unity Co\\Winter": {"InstallPath": "C:\\Apps\\Winter", "slot_h2720113446": b"x"},
        "HKLM\\SOFTWARE\\Microsoft\\Thing": {"InstallPath": "C:\\Apps\\Gone"},
        rc.VSTORE + "\\WOW6432Node\\Olden\\Game": {"Path": "C:\\Apps\\Olden"},
    })


def test_only_what_points_nowhere():
    r = rs.find_all(world(), look=look)
    by = {t.name: t for t in r.traces}
    assert {n for n, t in by.items() if t.confidence == "high"} == {"Starlight", "Old Tool", "Msi Broken", "star.exe", "Star"}
    assert {n for n, t in by.items() if t.confidence == "medium"} == {
        "Keeper Tale", "Msi Removable", "Lost Product", "Star Soft\\Starlight", "Solo Tool", "Versioned App", "Olden\\Game"}
    assert {n for n, t in by.items() if t.confidence == "low"} == {"Nova Runtime", "Nova Works\\Old Player", "Unity Co\\Winter"}
    # MSI 는 설치 목록의 이름까지 한 줄로 (일부만 지우면 꼬인다), 같이 쓰는 UpgradeCodes 는 값만
    m = by["Msi Broken"]
    assert m.what == "msi" and m.parts[0].key == U + "\\" + A and [p.value for p in m.parts if p.value] == [rc.packed_guid(A)]
    assert "먼저" in by["Msi Removable"].reason and "먼저" in by["Keeper Tale"].reason and by["Unity Co\\Winter"].save
    # 빼 둔 드라이브는 건너뛰고 말해 준다
    assert len(r.skipped) == 1 and r.skipped[0].startswith("E: 드라이브") and not any("E:" in t.reason for t in r.traces)
    # 지울 수 없는 자리는 하나도 없다
    assert not any(regtool.is_protected(p.key) for t in r.traces for p in t.parts if p.value is None)


def test_sweep_can_stop_and_empty_registry():
    from bangju.core.scanner import Cancelled

    with pytest.raises(Cancelled):
        rs.find_all(world(), look=look, cancel=lambda: True)
    assert not rs.find_all(regtool.FakeRegistry({}), look=look).traces


def test_state_never_guesses(tmp_path):
    assert rs.state("") is None and rs.state("moon.exe") is None and rs.state("\\\\server\\x\\y.exe") is None
    assert rs.state("%없는변수%\\x") is None and rs.state("Z:\\") is None
    if WIN:
        drive = str(tmp_path)[:3]
        (tmp_path / "있음.exe").write_bytes(b"x")
        assert rs.state(str(tmp_path / "있음.exe")) is True and rs.state(f'"{tmp_path}"') is True
        assert rs.state(str(tmp_path / "없음" / "a.exe")) is False and rs.state(drive + "정말 없는 폴더 xyz") is False
        assert rs.state(str(tmp_path / "있음.exe" / "안쪽")) is False
        assert rs.state("C:\\Windows\\System32\\없는파일.exe") is None
        used = {f"{c}:" for c in "QRSTUVXYZ" if os.path.exists(f"{c}:\\")}
        free = next(c for c in "QRSTUVXYZ" if f"{c}:" not in used)
        assert rs.state(f"{free}:\\게임\\a.exe") is None  # 없는 드라이브


def test_sweep_on_the_screen(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QMessageBox

    from bangju.core import journal
    from bangju.settings import Settings
    from bangju.ui import reg_view, util, workers
    from test_140 import _pump

    app = QApplication.instance() or QApplication([])
    reg = world()
    tool = FakeRegTool(reg)

    def opened(*a, **k):
        j = journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "root"))
        j.reg = tool
        return j

    monkeypatch.setattr(workers, "open_journal", opened)
    real = rs.find_all
    monkeypatch.setattr(reg_view.regsweep, "find_all", lambda r, **k: real(r, look=look, **k))
    v = reg_view.RegView(Settings.load(), reg)
    v.show()

    def wait():
        for _ in range(500):
            _pump(app, 0.02)
            if not v.is_busy():
                _pump(app, 0.05)
                return

    v.btn_all.click()
    assert v.btn_all.text() == "중지"
    wait()
    assert v.btn_all.text() == "전체에서 찾기" and "확실한 5개만" in v.status.text() and "E: 드라이브" in v.status.text()
    assert {t.confidence for t in v._checked()} == {"high"} and len(v._items()) == 15
    before = {k: dict(x) for k, x in reg.data.items() if x}
    monkeypatch.setattr(QMessageBox, "exec", lambda b: None)
    monkeypatch.setattr(util, "clicked_is", lambda b, x: True)
    told = []
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: told.append(a[2])))
    v.btn_del.click()
    wait()
    assert "지웠어요" in told[0] and len(v._items()) == 10 and not reg.exists(U + "\\" + A) and reg.exists(U + "\\Moon")
    j = opened()
    bid = j.batches()[0].id if hasattr(j.batches()[0], "id") else j.batches()[0]["id"]
    assert not j.restore_moves(j.moves(bid)).failed
    assert {k: x for k, x in reg.data.items() if x} == before
    j.close()
    # 줄에서 바로 '이 이름으로 더 찾기' → 이름으로 찾기로 돌아간다
    v.look_for(["Starlight"])
    wait()
    assert not v.whole and any(t.key.endswith("\\Star") for t in (it.data(0, Qt.ItemDataRole.UserRole) for it in v._items()))
    v.hide()


@pytest.mark.skipif(not WIN, reason="진짜 윈도우 레지스트리")
def test_windows_sweep_is_quick_and_quiet():
    """시험기(프로그램이 잔뜩 깔린 진짜 윈도우)에서 읽기만: 빨리 끝나고, 멀쩡한 것을 '확실'이라고 하지 않는지 눈으로 본다."""
    t0 = time.monotonic()
    r = rs.find_all(regtool.default_reader())
    took = time.monotonic() - t0
    lines = [f"{t.confidence} {t.what} | {t.name} | {t.reason} | {t.key}" for t in r.traces]
    warnings.warn(f"전체 찾기 {took:.1f}초 · {len(lines)}개 · {r.skipped}\n" + "\n".join(lines[:60]), stacklevel=1)
    assert took < 90
    assert not any(regtool.is_protected(p.key) for t in r.traces for p in t.parts if p.value is None)
