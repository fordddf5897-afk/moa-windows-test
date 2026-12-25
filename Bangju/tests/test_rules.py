import os
import sqlite3
import time
from datetime import datetime

import pytest

from bangju.core import journal, rules


def _w(path, data=b"x" * 100, age_days=0.0):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    t = time.time() - age_days * 86400
    os.utime(path, (t, t))
    return t


@pytest.fixture()
def home(tmp_path):
    h = tmp_path / "home"
    d = h / "Downloads"
    t_photo = _w(str(d / "여행사진.jpg"), age_days=50)
    _w(str(d / "스크린샷 2026-12-01.png"), age_days=5)
    _w(str(d / "영상.mp4"), age_days=1)
    _w(str(d / "보고서.pdf"), age_days=1)
    _w(str(d / "계약서.pdf"), age_days=1)
    _w(str(d / "setup_old.exe"), age_days=40)
    _w(str(d / "setup_new.exe"), age_days=2)
    _w(str(d / "자료_old.zip"), age_days=20)
    _w(str(d / "자료_new.zip"), age_days=3)
    _w(str(d / "받는중.mp4.crdownload"), age_days=1)
    _w(str(d / "방금받음.jpg"), age_days=0)
    _w(str(d / "desktop.ini"), age_days=10)
    _w(str(d / "바로가기.lnk"), age_days=10)
    _w(str(d / "게임폴더" / "Game.exe"), age_days=60)  # 하위 폴더는 보지 않는다
    rs = rules.default_ruleset(str(d), str(h / "Pictures"), str(h / "Videos"), str(h / "Documents"))
    return h, d, rs, t_photo


def test_plan(home):
    h, d, rs, t_photo = home
    planned, st = rules.plan(rs)
    got = {p.name: (p.rule_name, p.action, p.dest) for p in planned}
    ym = datetime.fromtimestamp(t_photo).strftime("%Y-%m")
    assert got["여행사진.jpg"][2] == str(h / "Pictures" / "다운로드 정리" / ym / "여행사진.jpg")
    assert got["스크린샷 2026-12-01.png"][0] == "스크린샷"
    assert got["영상.mp4"][0] == "동영상"
    assert got["보고서.pdf"][2] == str(h / "Documents" / "받은 문서" / "보고서.pdf")
    assert got["setup_old.exe"][1] == "quarantine" and got["setup_old.exe"][2] is None
    assert got["자료_old.zip"][0] == "오래된 압축파일"
    assert set(got) == {"여행사진.jpg", "스크린샷 2026-12-01.png", "영상.mp4", "보고서.pdf", "계약서.pdf", "setup_old.exe", "자료_old.zip"}
    assert st.unmatched == 2  # setup_new.exe, 자료_new.zip
    assert st.skipped_busy == 2  # .crdownload, 방금 받은 파일
    assert st.skipped_hidden == 2  # desktop.ini, .lnk


def test_run_and_undo(home, tmp_path):
    h, d, rs, _ = home
    planned, _ = rules.plan(rs)
    j = journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "drive"))
    items = [journal.MoveItem(p.path, p.size, "", f"규칙: {p.rule_name}", dest=p.dest) for p in planned]
    bid, res = j.move_files("rules", "규칙 정리", items)
    assert res.ok == 7 and not res.failed
    assert os.path.exists(h / "Documents" / "받은 문서" / "보고서.pdf")
    b = j.batches()[0]
    assert b.active_count == 7 and b.held_count == 1  # 설치파일 하나만 _정리대기
    assert list(j.held_by_drive().values()) == [100]
    # 비우기는 _정리대기 파일만
    # 되돌리기
    r = j.restore_batch(bid)
    assert r.ok == 7 and not r.failed
    assert os.path.exists(d / "보고서.pdf") and os.path.exists(d / "setup_old.exe")
    assert not os.path.exists(h / "Documents" / "받은 문서" / "보고서.pdf")
    # 옮기면서 새로 만든 폴더는 되돌리면 지운다
    assert not os.path.exists(h / "Documents") and not os.path.exists(d / "압축파일")
    # 같은 이름이 있으면 (1)
    _w(str(h / "Documents" / "받은 문서" / "보고서.pdf"), b"other")
    planned, _ = rules.plan(rs)
    items = [journal.MoveItem(p.path, p.size, "", "", dest=p.dest) for p in planned if p.name == "보고서.pdf"]
    _, res = j.move_files("rules", "규칙 정리", items)
    assert res.ok == 1 and os.path.exists(h / "Documents" / "받은 문서" / "보고서 (1).pdf")
    j.close()


def test_save_load_and_errors(tmp_path, home):
    _h, _d, rs, _ = home
    p = str(tmp_path / "r.yaml")
    rules.save(rs, p)
    text = open(p, encoding="utf-8").read()
    assert text.startswith("# 방주 규칙 파일") and "다운로드 정리" in text
    back = rules.load(p)
    assert [r.name for r in back.rules] == [r.name for r in rs.rules]
    assert back.rules[0].action == "quarantine" and back.rules[0].ext == ["exe", "msi"]
    with open(p, "w", encoding="utf-8") as f:
        f.write("sources:\n  - path: x\nrules:\n  - name: a\n    ext: [jpg\n")
    with pytest.raises(rules.RuleError, match="줄"):
        rules.load(p)
    with open(p, "w", encoding="utf-8") as f:
        f.write("sources: []\nrules:\n  - name: 빈 규칙\n    action: move\n")
    with pytest.raises(rules.RuleError, match="옮길 폴더"):
        rules.load(p)
    with open(p, "w", encoding="utf-8") as f:
        f.write("sources: [~/x]\nrules:\n  - name: a\n    ext: '.JPG, png'\n    move_to: ~/y\n")
    r = rules.load(p)
    assert r.rules[0].ext == ["jpg", "png"] and not r.sources[0].path.startswith("~")


def test_journal_migration(tmp_path):
    db = str(tmp_path / "old.db")
    c = sqlite3.connect(db)
    c.executescript(
        "CREATE TABLE batches (id TEXT PRIMARY KEY, created REAL, kind TEXT, title TEXT, status TEXT);"
        "CREATE TABLE moves (id INTEGER PRIMARY KEY AUTOINCREMENT, batch_id TEXT, src TEXT, dst TEXT,"
        " size INTEGER, digest TEXT, reason TEXT, state TEXT, note TEXT, moved_at REAL, done_at REAL);"
        "INSERT INTO batches VALUES ('b1', 0, 'duplicates', 't', 'active');"
        "INSERT INTO moves (batch_id, src, dst, size, state) VALUES ('b1', '/a', '/q/a', 5, 'moved');"
    )
    c.commit()
    c.close()
    j = journal.Journal(db)
    b = j.batches()[0]
    assert b.held_count == 1 and j.moves("b1")[0].action == "quarantine"
    j.close()


def test_subfolders_skip_program_game_dev_and_self(tmp_path, monkeypatch):
    """하위 폴더까지 볼 때 프로그램·게임·개발 폴더와 방주 정리기 자신은 통째로 건너뛴다."""
    from bangju.core import appdirs

    h = tmp_path / "home"
    d = h / "Downloads"
    _w(str(d / "설치.exe"), age_days=40)  # 맨 위 폴더의 설치 파일은 그대로 정리 대상
    _w(str(d / "모음" / "사진.jpg"), age_days=40)  # 평범한 하위 폴더는 정리 대상
    _w(str(d / "Bangju" / "requirements.txt"), age_days=40)  # 방주 정리기 자신
    _w(str(d / "Bangju" / "README.md"), age_days=40)
    _w(str(d / "포터블앱" / "app.exe"), age_days=40)  # 프로그램 폴더
    _w(str(d / "포터블앱" / "manual.pdf"), age_days=40)
    _w(str(d / "쯔꾸르게임" / "Game.exe"), age_days=40)  # 게임 폴더
    os.makedirs(d / "쯔꾸르게임" / "www" / "img", exist_ok=True)
    _w(str(d / "쯔꾸르게임" / "www" / "img" / "face.png"), age_days=40)
    _w(str(d / "코드" / "package.json"), age_days=40)  # 개발 폴더
    _w(str(d / "코드" / "logo.png"), age_days=40)
    _w(str(d / "node_modules" / "x.png"), age_days=40)  # 제외 이름
    monkeypatch.setattr(appdirs, "self_folders", lambda: [str(d / "Bangju")])
    rs = rules.default_ruleset(str(d), str(h / "Pictures"), str(h / "Videos"), str(h / "Documents"))
    rs.sources[0].subfolders = True
    planned, st = rules.plan(rs, excluded_names=["node_modules"])
    names = {p.name for p in planned}
    assert names == {"설치.exe", "사진.jpg"}, names
    reasons = {os.path.basename(p): why for p, why in st.skipped_dirs}
    assert reasons["Bangju"] == "방주 폴더"
    assert reasons["포터블앱"] == "프로그램 폴더"
    assert reasons["쯔꾸르게임"].startswith("게임")
    assert reasons["코드"] == "개발·코드 폴더"


def test_auto_run_stops_when_too_many(tmp_path, monkeypatch):
    from bangju.core import autorun, programs
    from bangju.settings import Settings
    from test_programs import build_world

    monkeypatch.setattr(programs, "_ENV", None)
    build_world(str(tmp_path / "me"))  # 1.22.0: AppData 안은 건너뛰는데, 윈도우 시험기의 임시 폴더가 AppData 안이라 작은 PC로

    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "data"))
    os.makedirs(tmp_path / "data", exist_ok=True)
    h = tmp_path / "home"
    d = h / "Downloads"
    for i in range(5):
        _w(str(d / f"문서{i}.pdf"), age_days=3)
    rs = rules.default_ruleset(str(d), str(h / "Pictures"), str(h / "Videos"), str(h / "Documents"))
    rules.save(rs)
    s = Settings()
    s.rules_auto_max = 3
    s.save()
    rec = autorun.run_rules_once()
    assert rec["held"] and rec["ok"] == 0 and rec["planned"] == 5
    assert len(os.listdir(d)) == 5  # 하나도 옮기지 않음
    s.rules_auto_max = 10
    s.save()
    rec = autorun.run_rules_once()
    assert not rec.get("held") and rec["ok"] == 5


def test_by_taken_uses_exif_date(tmp_path):
    from PIL import Image

    h = tmp_path / "home"
    d = h / "Downloads"
    d.mkdir(parents=True)
    ex = Image.Exif()
    ex.get_ifd(0x8769)[0x9003] = "2019:07:21 10:00:00"
    Image.new("RGB", (8, 8), "red").save(d / "여행.jpg", exif=ex)
    Image.new("RGB", (8, 8), "red").save(d / "캡처.png")  # 찍은 날짜 없음 → 수정한 날짜
    for p in (d / "여행.jpg", d / "캡처.png"):
        t = time.time() - 3 * 86400
        os.utime(p, (t, t))
    rs = rules.RuleSet([rules.Source(str(d))], [rules.Rule(
        name="사진", kind="image", move_to=str(h / "사진" / "{year}-{month}"), by_taken=True)])
    planned, st = rules.plan(rs)
    by = {p.name: os.path.basename(os.path.dirname(p.dest)) for p in planned}
    assert by["여행.jpg"] == "2019-07"
    assert by["캡처.png"] == time.strftime("%Y-%m", time.localtime(time.time() - 3 * 86400))
    assert (st.by_taken, st.no_taken) == (1, 1)
    # YAML로 저장·읽기
    assert rules.from_dict(rules.to_dict(rs)).rules[0].by_taken
