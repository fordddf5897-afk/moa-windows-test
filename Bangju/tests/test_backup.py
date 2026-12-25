import json
import os
import zipfile

import pytest

from bangju.core import backup, rules, shellmenu, watchctl
from bangju.settings import Settings


@pytest.fixture()
def data_dir(tmp_path, monkeypatch):
    d = tmp_path / "appdata"
    d.mkdir()
    monkeypatch.setenv("BANGJU_DATA_DIR", str(d))
    return d


def test_export_import_roundtrip(tmp_path, data_dir):
    keep = tmp_path / "영상"
    keep.mkdir()
    s = Settings()
    s.scan_folders = [str(keep), str(tmp_path / "없는폴더")]
    s.similar_threshold = 93
    s.ai_key = "secret"
    s.window_geometry = "abcd"
    s.save()
    rs = rules.default_ruleset(str(tmp_path / "dl"), str(tmp_path / "p"), str(tmp_path / "v"), str(tmp_path / "d"))
    rules.save(rs)
    z = str(tmp_path / backup.default_name())
    put = backup.export_settings(z, s)
    assert put == ["설정", "자동 분류 기준"]
    with zipfile.ZipFile(z) as zf:
        data = json.loads(zf.read("settings.json"))
    assert "ai_key" not in data and "window_geometry" not in data

    # 다른 PC라고 치고: 설정을 바꿔 둔 뒤 가져오기
    s2 = Settings.load()
    s2.similar_threshold = 80
    s2.scan_folders = []
    s2.ai_key = "this-pc-key"
    s2.save()
    os.remove(rules.rules_path())
    pkg = backup.read_package(z)
    res = backup.apply_package(pkg, s2)
    assert s2.similar_threshold == 93 and s2.scan_folders[0] == str(keep)
    assert s2.ai_key == "this-pc-key"  # 이 PC의 키는 그대로
    assert Settings.load().similar_threshold == 93
    assert str(tmp_path / "없는폴더") in res.missing_folders
    assert os.path.exists(rules.rules_path())
    assert os.path.exists(os.path.join(res.backup_dir, "settings.json"))


def test_read_package_rejects_other_zip(tmp_path, data_dir):
    z = tmp_path / "x.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("hello.txt", "hi")
    with pytest.raises(backup.BackupError):
        backup.read_package(str(z))


def test_shell_menu_commands_quote_placeholder(monkeypatch):
    monkeypatch.setattr(watchctl, "launch_command",
                        lambda: ([r"C:\방주 정리기\.venv\Scripts\pythonw.exe", r"C:\방주 정리기\main.py", "--watch"],
                                 r"C:\방주 정리기"))
    e = shellmenu.entries()
    folder = e[shellmenu.BASES[0] + "\\Bangju"]["items"]
    bg = e[shellmenu.BASES[1] + "\\Bangju"]["items"]
    assert folder[0][1] == r'"C:\방주 정리기\.venv\Scripts\pythonw.exe" "C:\방주 정리기\main.py" --unwrap "%1"'
    assert bg[0][1].endswith('--unwrap-in "%V"')
    assert all("--watch" not in cmd for _k, cmd, _l in folder + bg)
    files = e[shellmenu.BASES[2] + "\\Bangju"]
    assert files["multi"] and [c.rsplit(" ", 2)[-2] for _k, c, _l in files["items"]] == ["--rename", "--convert"]
    assert files["items"][0][1].endswith('--rename "%1"')
