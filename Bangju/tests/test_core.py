import os
import time

import pytest

from bangju.core import dupes, explain, hashing, journal, keeper, scanner


def _write(path, data: bytes, age_days: float = 30):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    t = time.time() - age_days * 86400
    os.utime(path, (t, t))


@pytest.fixture()
def tree(tmp_path):
    big = os.urandom(5 * 1024 * 1024)
    other = bytearray(big)
    other[1536 * 1024] ^= 0xFF  # 앞·중간·뒤 부분 해시 범위 밖 1바이트만 다름 → 전체 해시에서만 갈림
    other = bytes(other)
    small = os.urandom(200 * 1024)
    root = tmp_path / "scan"
    _write(str(root / "영상" / "여행.mp4"), big, age_days=60)
    _write(str(root / "다운로드" / "여행 - 복사본.mp4"), big, age_days=40)
    _write(str(root / "다운로드" / "비슷하지만다름.mp4"), other)
    _write(str(root / "사진" / "a.jpg"), small)
    _write(str(root / "사진" / "a (1).jpg"), small)
    _write(str(root / "사진" / "Save01.rvdata2"), small)  # 확장자는 기타라 '동영상+이미지' 검사에선 빠짐
    # 게임 폴더 안의 중복은 건드리지 않는다
    _write(str(root / "게임" / "Game.exe"), b"MZ" + os.urandom(10))
    os.makedirs(root / "게임" / "www", exist_ok=True)
    _write(str(root / "게임" / "movies" / "op.mp4"), big)
    # 보호 폴더 안의 파일은 아예 보지 않는다
    _write(str(root / "백업" / "여행.mp4"), big)
    # _정리대기 폴더도 보지 않는다
    _write(str(root / "_정리대기" / "old" / "여행.mp4"), big)
    return tmp_path, root


def _scan(root, protected):
    opts = scanner.ScanOptions(
        roots=[str(root)], kinds={"video", "image"}, min_size=1024,
        protected_folders=[str(protected)], excluded_names=["$RECYCLE.BIN"],
    )
    return scanner.collect_files(opts)


def test_scan_and_find(tree):
    tmp, root = tree
    entries, stats = _scan(root, root / "백업")
    names = sorted(os.path.relpath(e.path, root) for e in entries)
    assert os.path.join("게임", "movies", "op.mp4") not in names
    assert os.path.join("백업", "여행.mp4") not in names
    assert not any(n.startswith("_정리대기") for n in names)
    assert stats.game_dirs and stats.game_dirs[0][1] == "쯔구르 MV"

    cache = hashing.HashCache(str(tmp / "cache.db"))
    res = dupes.find_exact_duplicates(entries, cache, workers=2)
    assert len(res.groups) == 2
    video = next(g for g in res.groups if g.size > 1024 * 1024)
    assert len(video.files) == 2  # '비슷하지만다름'은 전체 해시에서 빠져야 한다
    assert video.files[video.keeper].name == "여행.mp4"
    assert "복사본" in video.keep_reason or "원본" in video.keep_reason
    img = next(g for g in res.groups if g.size < 1024 * 1024)
    assert img.files[img.keeper].name == "a.jpg"
    assert res.groups[0] is video  # 확보 용량이 큰 그룹이 먼저

    # 두 번째 검사는 캐시를 쓴다: 해시 함수가 불리면 실패
    orig_p, orig_f = hashing.partial_hash, hashing.full_hash
    hashing.partial_hash = lambda *a, **k: (_ for _ in ()).throw(AssertionError("캐시 안 씀"))
    hashing.full_hash = lambda *a, **k: (_ for _ in ()).throw(AssertionError("캐시 안 씀"))
    try:
        res2 = dupes.find_exact_duplicates(entries, cache, workers=2)
    finally:
        hashing.partial_hash, hashing.full_hash = orig_p, orig_f
    assert [len(g.files) for g in res2.groups] == [len(g.files) for g in res.groups]
    cache.close()


def test_keeper_marks():
    assert keeper.has_copy_mark(r"C:\a\영상 - 복사본.mp4")
    assert keeper.has_copy_mark("/a/video (1).mp4")
    assert keeper.has_copy_mark("/a/Copy of video.mp4")
    assert not keeper.has_copy_mark("/a/copyright_intro.mp4")
    assert not keeper.has_copy_mark("/a/여행.mp4")


def test_risk(tree):
    tmp, root = tree
    entries, _ = _scan(root, root / "백업")
    res = dupes.find_exact_duplicates(entries, None)
    kb = explain.Knowledge.load()
    assert kb.entries, "내장 사전을 읽지 못함"
    g = res.groups[0]
    other = 1 - g.keeper
    r = explain.assess(g.files[other], g, False, kb)
    assert r.level == "safe"
    k = explain.assess(g.files[g.keeper], g, True, kb)
    assert k.level == "keep"
    # 최근에 수정된 파일은 '주의'
    os.utime(g.files[other].path, None)
    g.files[other].mtime = time.time()
    assert explain.assess(g.files[other], g, False, kb).level == "caution"
    ex = explain.explain(g.files[other], g, False, r, "_정리대기")
    assert "완전 중복" in ex.why and "되돌릴" in ex.impact
    # 사전: OneDrive는 주의, 세이브 폴더는 위험
    places = kb.match(r"C:\Users\me\OneDrive\사진\a.jpg".replace("\\", os.sep))
    assert places and places[0].risk == "caution"


def test_move_restore_empty(tree):
    tmp, root = tree
    entries, _ = _scan(root, root / "백업")
    res = dupes.find_exact_duplicates(entries, None)
    qroot = tmp / "drive"
    j = journal.Journal(str(tmp / "journal.db"), root_override=str(qroot))
    targets = [g.files[1 - g.keeper] for g in res.groups]
    items = [journal.MoveItem(f.path, f.size, "d", "완전 중복") for f in targets]
    batch_id, r = j.move_files("duplicates", "중복 정리", items)
    assert r.ok == 2 and not r.failed
    for f in targets:
        assert not os.path.exists(f.path)
    moved = j.moves(batch_id)
    assert all(os.path.exists(m.dst) and "_정리대기" in m.dst for m in moved)
    assert os.path.exists(qroot / "_정리대기" / journal.README_NAME)
    b = j.batches()[0]
    assert b.status == "active" and b.active_count == 2

    # 원래 위치에 새 파일이 생겼으면 이름을 바꿔 되돌린다
    _write(targets[0].path, b"new")
    r2 = j.restore_batch(batch_id)
    assert r2.ok == 2 and not r2.failed and len(r2.notes) == 1
    assert j.batches()[0].status == "restored"
    assert os.path.exists(targets[1].path)

    # 다시 옮긴 뒤 비우기(휴지통)
    items2 = [journal.MoveItem(targets[1].path, targets[1].size, "d", "완전 중복")]
    batch2, r3 = j.move_files("duplicates", "중복 정리", items2)
    assert r3.ok == 1
    r4 = j.empty_batch(batch2)
    assert r4.ok == 1, r4.failed
    assert j.batches()[0].status == "emptied"

    # 크기가 바뀐 파일은 옮기지 않는다
    _write(str(root / "x.mp4"), b"abc")
    _, r5 = j.move_files("duplicates", "중복 정리", [journal.MoveItem(str(root / "x.mp4"), 999)])
    assert r5.ok == 0 and "바뀌어서" in r5.failed[0][1]
    j.close()


def test_journal_verify_follows_real_files(tmp_path):
    src_dir = tmp_path / "d"
    src_dir.mkdir()
    a, b, c = src_dir / "a.bin", src_dir / "b.bin", src_dir / "c.bin"
    for p in (a, b, c):
        p.write_bytes(b"x" * 10)
    j = journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "drive"))
    bid, res = j.move_files("dup", "t", [journal.MoveItem(str(p), 10) for p in (a, b, c)])
    rows = {os.path.basename(m.src): m for m in j.moves(bid)}
    # a: 사용자가 탐색기로 원래 위치에 되돌림 / b: _정리대기에서 직접 지움 / c: 그대로
    os.rename(rows["a.bin"].dst, str(a))
    os.remove(rows["b.bin"].dst)
    assert j.verify() == 2
    st = {os.path.basename(m.src): m.state for m in j.moves(bid)}
    assert st == {"a.bin": "restored", "b.bin": "missing", "c.bin": "moved"}
    assert j.batches()[0].status == "partial"
    assert j.verify() == 0  # 다시 해도 그대로
    j.close()


def test_batch_folder_name_is_windows_safe(tmp_path):
    """작업 제목에 ':' 등이 있어도 _정리대기 안 폴더 이름에는 들어가지 않는다 (윈도우에서 옮기기가 실패했음)."""
    from bangju.core import winfs

    d = tmp_path / "x" / "삭제"
    d.mkdir(parents=True)
    (d / "a.txt").write_bytes(b"a")
    j = journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "drive"))
    bid, label = j.begin_batch("folders", '폴더 지우기: 시험 <1> "x"?*|/\\')
    # 1.5.1: 화면/날짜/시각 제목 — 폴더 이름마다 윈도우에서 만들 수 있어야 한다
    parts = label.split(os.sep)
    assert len(parts) == 3 and parts[0] == "폴더 다듬기", label
    assert not any(set(x) & set('<>:"/\\|?*') for x in parts), label
    err, dst = j.move_one(bid, label, journal.MoveItem(str(d), 1))
    assert err is None and os.path.isdir(dst)
    rel = os.path.relpath(dst, j.quarantine_root(str(d)))
    assert ":" not in rel
    j.finish_batch(bid)
    assert j.batches()[0].title.startswith("폴더 지우기: 시험")  # 화면에 보이는 제목은 그대로
    j.close()
    assert winfs.safe_component("게임 지우기: Re:Zero ") == "게임 지우기 - Re -Zero"


def test_old_readme_is_renamed(tmp_path):
    q = tmp_path / "drive" / "_정리대기"
    q.mkdir(parents=True)
    (q / "_이 폴더에 대해.txt").write_text("예전 안내", encoding="utf-8")
    src = tmp_path / "a.txt"
    src.write_bytes(b"abc")
    j = journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "drive"))
    _bid, r = j.move_files("duplicates", "정리", [journal.MoveItem(str(src), 3)])
    j.close()
    assert r.ok == 1
    assert not (q / "_이 폴더에 대해.txt").exists()
    assert "보관함" in (q / journal.README_NAME).read_text(encoding="utf-8")
