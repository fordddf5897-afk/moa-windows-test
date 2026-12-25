"""기록 탭: 고른 파일만 되돌리기·휴지통·영구 삭제, 휴지통 확인."""

import os
import shutil
import time

import pytest

from bangju.core import autorecycle, journal, recycle


def _info_bytes(orig: str, size: int) -> bytes:
    """윈도우 10 형식($I, 버전 2)."""
    path = orig.encode("utf-16-le") + b"\x00\x00"
    return (2).to_bytes(8, "little") + size.to_bytes(8, "little") + (0).to_bytes(8, "little") \
        + (len(path) // 2).to_bytes(4, "little") + path


@pytest.fixture()
def env(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("BANGJU_DATA_DIR", str(data))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    counter = [0]

    def fake_send(paths, silent=False):
        # 진짜 휴지통처럼 $R(내용)·$I(원래 경로)로 옮긴다
        for p in paths:
            counter[0] += 1
            name = f"ABC{counter[0]:03d}{os.path.splitext(p)[1]}"
            size = os.path.getsize(p) if os.path.isfile(p) else 0
            (bin_dir / f"$I{name}").write_bytes(_info_bytes(os.path.abspath(p), size))
            shutil.move(p, bin_dir / f"$R{name}")

    monkeypatch.setattr(journal.recycle, "send_to_recycle_bin", fake_send)
    j = journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "drive"))
    j.bin_index = lambda _root: recycle.read_bin_folder(str(bin_dir))
    yield tmp_path, j, bin_dir
    j.close()


def _files(tmp_path, j, names, age=0):
    items = []
    for n in names:
        p = tmp_path / "src" / n
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x" * 10)
        items.append(journal.MoveItem(str(p), 10))
    bid, r = j.move_files("duplicates", "정리", items)
    assert r.ok == len(names)
    if age:
        j.conn.execute("UPDATE batches SET created=? WHERE id=?", (time.time() - age * 86400, bid))
        j.conn.commit()
    return bid


def _state(j, bid):
    return {os.path.basename(m.src): m.state for m in j.moves(bid)}


def test_parse_info_file_v1_and_v2():
    assert recycle.parse_info_file(_info_bytes(r"C:\a\b.txt", 3)) == r"C:\a\b.txt"
    v1 = (1).to_bytes(8, "little") + b"\0" * 16 + r"D:\x.mp4".encode("utf-16-le") + b"\0" * 400
    assert recycle.parse_info_file(v1) == r"D:\x.mp4"
    assert recycle.parse_info_file(b"junk") is None


def test_only_selected_files(env):
    tmp_path, j, _bin = env
    bid = _files(tmp_path, j, ["a.mp4", "b.mp4", "c.mp4"])
    rows = {os.path.basename(m.src): m for m in j.moves(bid)}
    r = j.restore_moves([rows["a.mp4"]])
    assert r.ok == 1 and (tmp_path / "src" / "a.mp4").exists()
    r = j.recycle_moves([rows["b.mp4"]])
    assert r.ok == 1
    assert _state(j, bid) == {"a.mp4": "restored", "b.mp4": "emptied", "c.mp4": "moved"}
    assert [b.status for b in j.batches()] == ["partial"]


def test_purge_from_holding_and_bin(env):
    tmp_path, j, bin_dir = env
    bid = _files(tmp_path, j, ["a.mp4", "b.mp4", "c.mp4"])
    rows = {os.path.basename(m.src): m for m in j.moves(bid)}
    j.recycle_moves([rows["b.mp4"]])
    rows = {os.path.basename(m.src): m for m in j.moves(bid)}
    r = j.purge_moves([rows["a.mp4"], rows["b.mp4"]])
    assert r.ok == 2 and not r.failed
    assert not os.path.exists(rows["a.mp4"].dst)  # 보관함에서 지움
    assert not list(bin_dir.iterdir())  # 휴지통의 $R·$I도 지움
    st = _state(j, bid)
    assert st == {"a.mp4": "purged", "b.mp4": "purged", "c.mp4": "moved"}
    # 기록은 그대로 남는다
    assert len(j.moves(bid)) == 3


def test_purge_skips_rule_moves(env):
    tmp_path, j, _bin = env
    p = tmp_path / "src" / "r.jpg"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"y")
    dest = tmp_path / "사진" / "r.jpg"
    bid, _r = j.move_files("rules", "규칙", [journal.MoveItem(str(p), 1, dest=str(dest))])
    r = j.purge_moves(j.moves(bid))
    assert r.ok == 0 and dest.exists()


def test_refresh_sees_emptied_bin_and_restore_from_bin(env):
    tmp_path, j, bin_dir = env
    bid = _files(tmp_path, j, ["a.mp4", "b.mp4"], age=40)
    j.recycle_moves(j.moves(bid))
    assert set(_state(j, bid).values()) == {"emptied"}
    assert j.verify() == 0  # 아직 휴지통에 있음
    rows = {os.path.basename(m.src): m for m in j.moves(bid)}
    # a: 사용자가 휴지통을 비움 / b: 휴지통에서 [복원] → 보관함으로 돌아옴
    by_orig = recycle.read_bin_folder(str(bin_dir))
    (ia, ra), = recycle.find_in_bin(by_orig, rows["a.mp4"].dst)
    os.remove(ra)
    os.remove(ia)
    (ib, rb), = recycle.find_in_bin(by_orig, rows["b.mp4"].dst)
    os.makedirs(os.path.dirname(rows["b.mp4"].dst), exist_ok=True)
    shutil.move(rb, rows["b.mp4"].dst)
    os.remove(ib)
    assert j.verify() == 2
    assert _state(j, bid) == {"a.mp4": "purged", "b.mp4": "moved"}
    b_row = [m for m in j.moves(bid) if m.src.endswith("b.mp4")][0]
    assert b_row.keep == 1
    # 꺼낸 파일은 보관 기간이 지났어도 저절로 다시 휴지통으로 보내지 않는다
    res = autorecycle.run(j, 30)
    assert res is not None and res.ok == 0 and not res.kept
    assert _state(j, bid)["b.mp4"] == "moved"


def test_unknown_bin_changes_nothing(env):
    tmp_path, j, _bin = env
    bid = _files(tmp_path, j, ["a.mp4"])
    j.recycle_moves(j.moves(bid))
    j.bin_index = lambda _root: None  # 휴지통을 못 읽음
    assert j.verify() == 0
    assert _state(j, bid) == {"a.mp4": "emptied"}
    r = j.purge_moves(j.moves(bid))
    assert r.ok == 0 and r.failed


def test_mark_missing_as_purged_and_forget(env):
    tmp_path, j, _bin = env
    bid = _files(tmp_path, j, ["a.mp4", "b.mp4", "c.mp4"])
    rows = {os.path.basename(m.src): m for m in j.moves(bid)}
    os.remove(rows["a.mp4"].dst)  # 탐색기에서 직접 지움 → 찾을 수 없음
    j.restore_moves([rows["b.mp4"]])
    j.verify()
    assert _state(j, bid) == {"a.mp4": "missing", "b.mp4": "restored", "c.mp4": "moved"}
    assert j.mark_purged(j.moves(bid)) == 1
    assert _state(j, bid)["a.mp4"] == "purged"
    # 보관함에 있는 c는 기록을 지우지 않는다
    assert j.forget(j.moves(bid)) == 2
    assert _state(j, bid) == {"c.mp4": "moved"}
    # c도 끝나면 작업 줄까지 사라진다
    j.purge_moves(j.moves(bid))
    assert j.forget(j.moves(bid)) == 1
    assert not [b for b in j.batches() if b.id == bid]
