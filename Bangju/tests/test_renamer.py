"""이름 한꺼번에 바꾸기."""

import os
from datetime import datetime

from bangju.core import journal, renamer


def _mk(tmp_path, names):
    d = tmp_path / "files"
    d.mkdir(exist_ok=True)
    out = []
    for n in names:
        p = d / n
        p.write_bytes(b"x")
        out.append(str(p))
    return out


def _names(plans):
    return [p.new_name for p in plans]


def test_steps(tmp_path):
    paths = _mk(tmp_path, ["IMG_0001 (복사본).JPG", "IMG_0002 [HD].jpg"])
    o = renamer.Options(find="img_", replace="여행 ", strip_brackets=True, ext_mode="lower")
    assert _names(renamer.plan(paths, o)) == ["여행 0001.jpg", "여행 0002.jpg"]
    o = renamer.Options(number=True, number_pos="replace", number_start=1, number_digits=3, prefix="제주_")
    assert _names(renamer.plan(paths, o)) == ["제주_001.JPG", "제주_002.jpg"]
    o = renamer.Options(cut_front=4, case="lower", suffix="_{폴더}")
    assert _names(renamer.plan(paths, o)) == ["0001 (복사본)_files.JPG", "0002 [hd]_files.jpg"]
    o = renamer.Options(find=r"IMG_(\d+).*", replace=r"사진\1", regex=True, match_case=True, ext_mode="set", ext_value="png")
    assert _names(renamer.plan(paths, o)) == ["사진0001.png", "사진0002.png"]


def test_dates(tmp_path):
    paths = _mk(tmp_path, ["a.jpg", "b.txt"])
    ts = datetime(2024, 5, 3, 14, 22, 10).timestamp()
    for p in paths:
        os.utime(p, (ts, ts))
    taken = {paths[0]: datetime(2023, 1, 2, 3, 4, 5)}
    o = renamer.Options(date_mode="taken", date_format="%Y%m%d", date_pos="front")
    assert _names(renamer.plan(paths, o, taken.get)) == ["20230102_a.jpg", "20240503_b.txt"]


def test_conflicts_and_bad(tmp_path):
    paths = _mk(tmp_path, ["a.txt", "b.txt", "keep.txt"])
    o = renamer.Options(number=True, number_pos="replace", number_start=1, number_digits=1)
    plans = renamer.plan(paths[:2], renamer.Options(find="a", replace="b"))
    # a → b 인데 b는 바꾸지 않는 파일 → 겹침
    assert plans[0].status == "conflict" and plans[1].status == "same"
    plans = renamer.plan(paths[:2], o)
    assert [p.status for p in plans] == ["ok", "ok"]
    bad = renamer.plan([paths[0]], renamer.Options(find="a", replace="CON", match_case=True))
    assert bad[0].status == "bad"
    fixed = renamer.plan([paths[0]], renamer.Options(suffix=":?"))
    assert fixed[0].status == "ok" and ":" not in fixed[0].new_name and fixed[0].note


def test_apply_chain_and_undo(tmp_path):
    # 1→2, 2→3 처럼 이어지는 번호 바꾸기
    paths = _mk(tmp_path, ["1.txt", "2.txt"])
    j = journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "drive"))
    o = renamer.Options(number=True, number_pos="replace", number_start=2, number_digits=1)
    plans = renamer.plan(paths, o)
    assert [p.status for p in plans] == ["ok", "ok"]
    res = renamer.apply(plans, j, "이름 바꾸기")
    assert res.ok == 2 and not res.failed
    assert sorted(os.listdir(tmp_path / "files")) == ["2.txt", "3.txt"]
    # [기록]에서 되돌리기
    r = j.restore_batch(res.batch_id)
    assert r.ok == 2
    assert sorted(os.listdir(tmp_path / "files")) == ["1.txt", "2.txt"]
    j.close()


def test_swap_is_refused(tmp_path):
    paths = _mk(tmp_path, ["a.txt", "b.txt"])
    j = journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "drive"))
    plans = [renamer.Plan(paths[0], "b.txt"), renamer.Plan(paths[1], "a.txt")]
    res = renamer.apply(plans, j, "맞바꾸기")
    assert res.ok == 0 and len(res.failed) == 2
    assert sorted(os.listdir(tmp_path / "files")) == ["a.txt", "b.txt"]
    j.close()
