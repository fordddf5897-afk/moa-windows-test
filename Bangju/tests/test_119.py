"""1.1.9: 윈도우 점검에서 찾은 것 — 긴 경로를 휴지통으로 보내면 윈도우가 영구 삭제해 버리던 것 등."""

import os

import pytest

from bangju.core import journal, recycle


@pytest.fixture()
def env(tmp_path, monkeypatch):
    sent: list[str] = []

    def fake_send(paths, silent=False):  # 진짜 휴지통 대신: 넘겨받은 경로를 적고 파일을 치운다
        for p in paths:
            assert not recycle.too_long_for_bin(p), f"긴 경로를 휴지통에 넘김 ({len(p)}자)"
            sent.append(p)
            os.remove(p)

    monkeypatch.setattr(journal.recycle, "send_to_recycle_bin", fake_send)
    drive = tmp_path / "drive"
    drive.mkdir()
    j = journal.Journal(str(tmp_path / "j.db"), root_override=str(drive))
    yield tmp_path, j, sent
    j.close()


def _long_file(tmp_path, name: str, depth: int = 9) -> str:
    d = tmp_path / "src"
    for i in range(depth):
        d = d / f"아주_긴_폴더_이름_{i:02d}_가나다라"
    d.mkdir(parents=True)
    p = d / name
    p.write_bytes(b"x" * 10)
    return str(p)


def _with_shallow(j, tmp_path, kind: str, title: str, src: str):
    """얕은 곳의 파일과 같이 지운다 — 1.6.0부터 보관함 경로는 '같이 지운 것들의 공통 앞 폴더'를 빼서,
    하나만 지우면 경로가 짧다. 서로 먼 곳을 같이 지울 때는 여전히 길 수 있다."""
    near = tmp_path / "src" / "얕은.txt"
    near.write_bytes(b"y")
    bid, _ = j.move_files(kind, title, [journal.MoveItem(str(near), 1), journal.MoveItem(src, 10)])
    j.recycle_moves([m for m in j.moves(bid) if m.src == str(near)])
    return bid


def test_single_deep_file_gets_a_short_path(env):
    """1.6.0: 깊은 곳의 파일 하나만 지우면 처음부터 경로가 짧다 (옮길 것도 없이 휴지통으로 갈 수 있다)."""
    tmp_path, j, sent = env
    src = _long_file(tmp_path, "긴 경로 안의 영상.mp4", depth=13)
    bid, _ = j.move_files("duplicates", "긴 경로", [journal.MoveItem(src, 10)])
    row = j.moves(bid)[0]
    assert recycle.too_long_for_bin(src) and not recycle.too_long_for_bin(row.dst)
    assert j.recycle_moves(j.moves(bid)).ok == 1 and sent == [row.dst]


def test_long_quarantine_path_is_shortened_before_recycling(env):
    tmp_path, j, sent = env
    src = _long_file(tmp_path, "긴 경로 안의 영상.mp4")
    bid = _with_shallow(j, tmp_path, "duplicates", "긴 경로", src)
    sent.clear()
    row = next(m for m in j.moves(bid) if m.src == src)
    assert recycle.too_long_for_bin(row.dst)  # 보관함 경로가 정말 길다
    res = j.recycle_moves([row])
    row = next(m for m in j.moves(bid) if m.src == src)
    assert res.ok == 1 and row.state == "emptied" and not res.notes
    assert len(sent) == 1 and sent[0] == row.dst and not recycle.too_long_for_bin(row.dst)
    assert os.path.basename(row.dst) == "긴 경로 안의 영상.mp4"  # 이름은 그대로 (짧으면)
    assert journal.Journal.SHORT_DIR in row.dst
    assert not os.path.exists(os.path.dirname(row.dst))  # 잠깐 옮겨 둔 곳은 치움


def test_very_long_name_is_cut_but_keeps_extension(env):
    tmp_path, j, sent = env
    src = _long_file(tmp_path, "a" * 200 + ".mkv", depth=2)  # 리눅스는 이름이 255바이트까지라 영문으로
    bid, _ = j.move_files("duplicates", "긴 이름", [journal.MoveItem(src, 10)])
    res = j.recycle_moves(j.moves(bid))
    row = j.moves(bid)[0]
    assert res.ok == 1 and row.dst.endswith(".mkv") and not recycle.too_long_for_bin(row.dst)


def test_cannot_shorten_keeps_file_in_quarantine(env, monkeypatch):
    tmp_path, j, sent = env
    src = _long_file(tmp_path, "못 옮기는 파일.txt")
    bid = _with_shallow(j, tmp_path, "duplicates", "못 옮김", src)
    sent.clear()
    monkeypatch.setattr(journal.Journal, "_shorten_for_bin", lambda self, m: None)
    res = j.recycle_moves([m for m in j.moves(bid) if m.src == src])
    row = next(m for m in j.moves(bid) if m.src == src)
    assert res.ok == 0 and row.state == "moved" and os.path.exists(row.dst) and not sent
    assert res.notes and "영구 삭제" in res.notes[0][1]


def test_windows_recycle_refuses_long_paths():
    """마지막 안전장치: 윈도우 휴지통 함수에는 긴 경로가 아예 안 넘어간다 (ctypes를 부르기 전에 막음)."""
    with pytest.raises(recycle.RecycleError, match="영구 삭제"):
        recycle._windows_recycle(["C:\\" + "가" * 260 + ".txt"])


def test_short_paths_unchanged(env):
    tmp_path, j, sent = env
    src = tmp_path / "src" / "짧은.txt"
    src.parent.mkdir()
    src.write_bytes(b"x" * 10)
    bid, _ = j.move_files("duplicates", "짧음", [journal.MoveItem(str(src), 10)])
    before = j.moves(bid)[0].dst
    res = j.recycle_moves(j.moves(bid))
    assert res.ok == 1 and sent == [before]


def test_folder_with_deep_file_stays_in_quarantine(env):
    """폴더 경로는 짧아도 안에 아주 깊은 파일이 있으면 윈도우가 '영구 삭제할까요?'를 묻는다 → 보내지 않는다."""
    tmp_path, j, sent = env
    fold = tmp_path / "src" / "폴더째"
    d = fold
    for i in range(9):
        d = d / f"안쪽_긴_폴더_{i:02d}_가나다라마바사"
    d.mkdir(parents=True)
    (d / "깊은 파일.txt").write_bytes(b"x")
    bid, _ = j.move_files("folders", "폴더째", [journal.MoveItem(str(fold), 1)])
    row = j.moves(bid)[0]
    assert not recycle.too_long_for_bin(row.dst) and recycle.deep_inside(row.dst)
    res = j.recycle_moves(j.moves(bid))
    row = j.moves(bid)[0]
    assert res.ok == 0 and row.state == "moved" and os.path.isdir(row.dst) and not sent
    assert "영구 삭제" in res.notes[0][1]
    with pytest.raises(recycle.RecycleError, match="폴더 안에"):
        recycle._windows_recycle([row.dst])


def test_shallow_folder_still_goes(env):
    tmp_path, j, sent = env
    fold = tmp_path / "src" / "얕은 폴더"
    (fold / "안").mkdir(parents=True)
    (fold / "안" / "a.txt").write_bytes(b"x")
    bid, _ = j.move_files("folders", "얕음", [journal.MoveItem(str(fold), 1)])
    assert recycle.deep_inside(j.moves(bid)[0].dst) is None
