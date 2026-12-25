"""보관 기간이 지난 보관함 파일을 휴지통으로 저절로 보내기."""

import os
import time

import pytest

from bangju.core import autorecycle, journal


@pytest.fixture()
def env(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("BANGJU_DATA_DIR", str(data))
    # 테스트에서는 진짜 휴지통 대신 기록만 남긴다
    sent: list[str] = []

    def fake_send(paths, silent=False):
        for p in paths:
            sent.append(p)
            os.remove(p)

    monkeypatch.setattr(journal.recycle, "send_to_recycle_bin", fake_send)
    j = journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "drive"))
    yield tmp_path, j, sent, data
    j.close()


def _batch(tmp_path, j, name, age_days):
    src = tmp_path / "src" / name
    src.parent.mkdir(exist_ok=True)
    src.write_bytes(b"x" * 10)
    bid, r = j.move_files("duplicates", f"정리 {name}", [journal.MoveItem(str(src), 10)])
    assert r.ok == 1
    j.conn.execute("UPDATE batches SET created=? WHERE id=?", (time.time() - age_days * 86400, bid))
    j.conn.commit()
    return bid


def test_old_batches_go_to_recycle_bin(env):
    tmp_path, j, sent, data = env
    old = _batch(tmp_path, j, "old.mp4", 31)
    young = _batch(tmp_path, j, "young.mp4", 5)
    r = autorecycle.run(j, 30)
    assert r and r.ok == 1 and r.batches == 1 and not r.kept and not r.failed
    status = {b.id: b.status for b in j.batches()}
    assert status[old] == "emptied" and status[young] == "active"
    assert len(sent) == 1 and sent[0].endswith("old.mp4")
    assert "휴지통으로 보냈어요" in r.summary(30)
    assert (data / autorecycle.STATE_NAME).exists()
    assert not (data / autorecycle.LOCK_NAME).exists()  # 끝나면 잠금을 푼다


def test_files_that_cannot_be_recycled_stay(env):
    tmp_path, j, sent, _data = env
    bid = _batch(tmp_path, j, "usb.mp4", 40)
    r = autorecycle.run(j, 30, check=lambda _p, _s: (False, "휴지통이 없는 드라이브"))
    assert r.ok == 0 and len(r.kept) == 1 and not sent
    b = [b for b in j.batches() if b.id == bid][0]
    assert b.status == "active" and b.held_count == 1  # 보관함에 그대로
    assert os.path.exists(j.moves(bid)[0].dst)
    assert "그대로 뒀어요" in r.summary(30)


def test_lock_prevents_double_run(env):
    tmp_path, j, sent, data = env
    _batch(tmp_path, j, "a.mp4", 31)
    (data / autorecycle.LOCK_NAME).write_text("123")
    assert autorecycle.run(j, 30) is None
    assert not sent
    # 오래된 잠금 파일(앱이 갑자기 꺼진 경우)은 무시한다
    old = time.time() - autorecycle.STALE_LOCK_SECONDS - 10
    os.utime(data / autorecycle.LOCK_NAME, (old, old))
    r = autorecycle.run(j, 30)
    assert r and r.ok == 1


def test_setting_off_does_nothing(env, monkeypatch):
    from bangju.settings import Settings

    s = Settings()
    s.auto_recycle = False
    assert autorecycle.run_with_settings(s) is None
