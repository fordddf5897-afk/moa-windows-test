"""1.19.0: 중복 찾기 한 벌(core/dupjob.py) — 방주 창과 모아(dups.*)가 같은 것을 쓴다."""

import os
import shutil
import time

import pytest
from PIL import Image

from bangju.core import dupjob, explain
from bangju.settings import Settings

from test_130 import Client, counter  # noqa: F401 — counter 는 고정 장치
from test_1110b import disk  # noqa: F401 — 작은 PC
from test_1150 import _job, _put


def _photo(seed: int, size=(640, 480)) -> Image.Image:
    """서로 다른 그림 (큰 무늬가 있어서 크기를 줄여도 비슷하게 나온다)."""
    small = Image.new("L", (8, 6))
    small.putdata([(seed * 37 + i * i * 13 + i * seed * 7) % 256 for i in range(48)])
    return small.resize(size, Image.Resampling.BICUBIC).convert("RGB")


def _save(im: Image.Image, p, days=30, **kw) -> str:
    p.parent.mkdir(parents=True, exist_ok=True)
    im.save(p, **kw)
    t = time.time() - days * 86400
    os.utime(p, (t, t))
    return str(p)


@pytest.fixture
def photos(tmp_path):
    d = tmp_path / "사진"
    a = _photo(3)
    _save(a, d / "원본.png")
    _put(d / "모음" / "원본 - 복사본.png", (d / "원본.png").read_bytes(), 30)
    _save(a.resize((320, 240)), d / "작은 것.jpg", quality=85)
    _save(_photo(90), d / "다른 것.png")
    _put(d / "메모.txt", b"hello" * 100, 30)
    _put(d / "메모 (1).txt", b"hello" * 100, 30)
    return d


def _names(groups):
    return sorted(sorted(os.path.basename(f.path) for f in g.files) for g in groups)


def _scan(s, d, kind="image", compare="similar", **kw):
    return dupjob.scan(s, [str(d)], kind, 0, explain.Knowledge.load(), compare, 0.9, **kw)


def test_scan_like_the_window(counter, photos):
    """방주 창의 ScanThread 가 주는 것 == dupjob.scan 이 주는 것."""
    from bangju.ui.workers import ScanThread

    s = Settings.load()
    got = []
    t = ScanThread(s, [str(photos)], "image", 0, explain.Knowledge.load(), "similar", 0.9)
    t.done.connect(got.append)
    t.run()
    out = _scan(s, photos)
    a, b = got[0], out
    assert _names(a.groups) == _names(b.groups) == [["원본 - 복사본.png", "원본.png", "작은 것.jpg"]]
    assert [g.files[g.keeper].path for g in a.groups] == [g.files[g.keeper].path for g in b.groups]
    assert {p: (r.level, r.reasons) for p, r in a.risks.items()} == {p: (r.level, r.reasons) for p, r in b.risks.items()}
    assert dupjob.about_text(b).startswith("파일 ") and "4개 비교" in dupjob.about_text(b)
    # 똑같은 파일만 + 모든 파일
    assert _names(_scan(s, photos, "all", "exact").groups) == [["메모 (1).txt", "메모.txt"], ["원본 - 복사본.png", "원본.png"]]


def test_window_thread_says_why_it_stopped(counter, photos):
    from bangju.ui.workers import ScanThread

    said = []
    t = ScanThread(Settings.load(), [str(photos)], "image", 0, explain.Knowledge.load())
    t.isInterruptionRequested = lambda: True
    t.failed.connect(said.append)
    t.run()
    assert said == [dupjob.STOPPED_EARLY]


def test_only_this_file(counter, photos):
    s = Settings.load()
    me = str(photos / "원본.png")
    assert _names(_scan(s, photos, compare="exact", only=me).groups) == [["원본 - 복사본.png", "원본.png"]]
    assert _names(_scan(s, photos, only=me).groups) == [["원본 - 복사본.png", "원본.png", "작은 것.jpg"]]
    assert _scan(s, photos, only=str(photos / "다른 것.png")).groups == []
    # 파일 종류·최소 크기를 골라 둔 것과 상관없이 그 파일은 본다
    assert _names(dupjob.scan(s, [str(photos)], "video", 10 * dupjob.MB, explain.Knowledge.load(), "exact", 0.9,
                              only=str(photos / "메모.txt")).groups) == [["메모 (1).txt", "메모.txt"]]


def test_check_before_moving(counter, photos):
    """남길 파일이 없어졌거나 바뀌었으면 나머지를 옮기지 않는다."""
    s = Settings.load()
    out = _scan(s, photos, compare="exact")
    g = out.groups[0]
    keep, other = g.files[g.keeper], next(f for i, f in enumerate(g.files) if i != g.keeper)
    go, stay = dupjob.check([(g, other), (g, keep)])
    assert [f.path for _g, f in go] == [other.path] and stay == [(keep.path, "남길 파일이라 그대로 뒀어요.")]
    data = open(keep.path, "rb").read()
    open(keep.path, "ab").write(b"x")
    go, stay = dupjob.check([(g, other)])
    assert not go and "바뀌어서" in stay[0][1]
    os.unlink(keep.path)
    go, stay = dupjob.check([(g, other)])
    assert not go and "없어져서" in stay[0][1]
    _put(__import__("pathlib").Path(keep.path), data, 30)
    os.utime(keep.path, (keep.mtime, keep.mtime))
    assert dupjob.check([(g, other)])[0]
    os.unlink(other.path)
    assert dupjob.check([(g, other)])[1][0][1] == "이미 없는 파일이에요."


def test_window_moves_only_when_the_keeper_is_there(counter, photos, disk, monkeypatch):
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QDialog, QMessageBox

    from bangju.ui import dup_tab, thumbs

    s = Settings.load()
    said = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: said.append(a[2]))
    monkeypatch.setattr(dup_tab, "ConfirmDialog", lambda *a: type("D", (), {"exec": lambda _s: QDialog.DialogCode.Accepted})())

    tab = dup_tab.DupTab(s, explain.Knowledge.load(), thumbs.ThumbnailService())
    tab._on_scan_done(_scan(s, photos, "all", "exact"))
    assert len(tab.groups) == 2 and len(tab.checked_files()) == 2

    def wait():
        loop = QEventLoop()
        t = QTimer()
        t.timeout.connect(lambda: said and not tab.is_busy() and loop.quit())
        t.start(30)
        QTimer.singleShot(15000, loop.quit)
        loop.exec()

    gone = next(g for g in tab.groups if g.files[0].path.endswith(".txt"))
    os.unlink(gone.files[gone.keeper].path)
    tab._confirm_and_move()
    wait()
    assert "1개" in said[0] and "남길 파일이 없어져서" in said[0]
    left = next(f.path for i, f in enumerate(gone.files) if i != gone.keeper)
    assert os.path.exists(left), "하나 남은 것은 지우지 않는다"
    assert [os.path.basename(f.path) for g in tab.groups for f in g.files if not f.path.endswith(".txt")] == []
    tab.deleteLater()


# ---------------------------------------------------------------- 주문
def test_orders(counter, photos, disk):
    app, c = counter
    cl = Client(app, c.test_name)
    card = {m["cmd"]: m for m in cl.ask("hello", {"client": "moa"})["result"]["menu"]}
    assert card["dups.hold"]["changes"] == "files" and card["dups.scan"]["changes"] == card["dups.keep"]["changes"] == "none"
    d = str(photos)
    o = cl.ask("dups.options")["result"]
    assert o["folders"] == [] and o["kind"] == "video" and [k for k, _t in o["kinds"]] == ["video", "image", "media", "audio", "all"]
    for bad in ({}, {"folders": []}, {"folders": ["a"]}, {"folders": [d], "kind": "x"}, {"folders": [d], "compare": "x"},
                {"folders": [d], "threshold": 10}, {"folders": [d], "min_mb": "x"}, {"folders": [d], "min_mb": -1},
                {"folders": [d], "keep": "x"}, {"folders": [d], "only": "a.png"}):
        assert cl.ask("dups.scan", bad)["error"]["code"] == "bad_args", bad
    assert cl.ask("dups.scan", {"folders": [d + "없음"]})["error"]["code"] == "not_found"
    assert cl.ask("dups.scan", {"folders": [d], "only": d + "/없음.png"})["error"]["code"] == "not_found"

    ev = _job(cl, "dups.scan", {"folders": [d], "keep": [d], "kind": "image", "compare": "similar", "min_mb": 0, "threshold": 88})
    assert ev["event"] == "job.done" and ev["result"]["total"] == 1 and ev["result"]["stopped"] is False, ev
    o = cl.ask("dups.options")["result"]
    assert (o["folders"], o["keep"], o["kind"], o["min_mb"], o["threshold"]) == ([d], [d], "image", 0, 88), "다음에도 그대로"
    r = cl.ask("dups.result")["result"]
    scan = r["scan"]
    assert r["state"] == "done" and r["total"] == 1 and r["next"] == 0 and r["threshold"] == 88
    g = r["groups"][0]
    assert g["what"] == "비슷한 이미지" and g["kind"] == "image" and g["similar"] is True and len(g["files"]) == 3
    assert [f[4] for f in g["files"]].count("keep") == 1 and g["files"][0][4] == "keep", "남길 것이 맨 앞"
    by = {os.path.basename(f[1]): f for f in g["files"]}
    assert by["작은 것.jpg"][6] == "320×240" and by["작은 것.jpg"][5].endswith("%")
    assert {by["원본.png"][5], by["원본 - 복사본.png"][5]} == {"기준", "완전 같음"}
    assert g["files"][0][3] == int(os.stat(g["files"][0][1]).st_mtime * 1000)
    assert g["free"] == sum(f[2] for f in g["files"][1:])

    # 1.19.1: 자세한 이유와 남길 파일과의 비교
    i = cl.ask("dups.info", {"scan": scan, "item": by["작은 것.jpg"][0]})["result"]
    kept = g["files"][0]
    assert i["other"] == kept[0] and "유사도가" in i["why"] and i["keep"] and i["reasons"] == by["작은 것.jpg"][7]
    assert "[기록]에서 언제든 되돌릴 수 있어요" in i["impact"]
    rows = {x[0]: x[1:] for x in i["rows"]}
    assert rows["해상도"] == ["320×240", "640×480", True] and rows["위치"][2] is False and list(rows)[-1] == "위치"
    i = cl.ask("dups.info", {"scan": scan, "item": kept[0]})["result"]
    assert i["other"] != kept[0] and i["reasons"] == [] and i["impact"].startswith("남길 파일이라") and "남길 파일로 골랐어요" in i["why"]
    for bad in ({"scan": scan}, {"scan": scan, "item": 99}, {"scan": "옛것", "item": kept[0]}):
        assert cl.ask("dups.info", bad)["error"]["code"] == "bad_args", bad

    # 남길 파일 바꾸기 → 안전도를 다시 본다. 번호는 그대로
    n = by["작은 것.jpg"][0]
    new = cl.ask("dups.keep", {"scan": scan, "items": [n, g["files"][0][0]]})["result"]["groups"]
    assert len(new) == 1, "한 묶음에 여럿이면 앞의 것"
    new = new[0]
    assert new["files"][0][0] == n and new["files"][0][4] == "keep" and new["files"][0][7] == ["직접 골랐어요."]
    assert {f[0] for f in new["files"]} == {f[0] for f in g["files"]}
    assert all(f[4] == "caution" and "해상도가 높아요" in " ".join(f[7]) for f in new["files"][1:])
    assert cl.ask("dups.result")["result"]["groups"][0]["files"][0][0] == n
    for bad in ({"scan": scan}, {"scan": scan, "items": []}, {"scan": scan, "items": [n, 99]}, {"scan": scan, "items": [True]},
                {"scan": "옛것", "items": [n]}):
        assert cl.ask("dups.keep", bad)["error"]["code"] == "bad_args", bad
    keep = by["원본.png"][0]
    cl.ask("dups.keep", {"scan": scan, "items": [keep]})

    # 기준만 바꿔 다시 묶기 (번호는 그대로)
    assert cl.ask("dups.regroup", {"scan": scan, "threshold": 100})["result"]["total"] >= 1
    assert cl.ask("dups.regroup", {"scan": scan, "threshold": 5})["error"]["code"] == "bad_args"
    assert cl.ask("dups.regroup", {"scan": scan, "threshold": 88})["result"]["total"] == 1
    g = cl.ask("dups.result")["result"]["groups"][0]
    assert {os.path.basename(f[1]): f[0] for f in g["files"]} == {k: f[0] for k, f in by.items()}
    cl.ask("dups.keep", {"scan": scan, "items": [keep]})

    # 번호로만, 사람이 확인한 뒤에만, 지금 목록의 것만, 남길 것은 옮기지 않는다
    others = [f[0] for f in g["files"] if f[0] != keep]
    assert cl.ask("dups.hold", {"scan": scan, "items": others})["error"]["code"] == "needs_confirm"
    ok = {"confirmed": True}
    assert cl.ask("dups.hold", {"scan": "옛것", "items": others, **ok})["error"]["reason"] == "stale"
    for ids in ([], ["1"], [99], [-1], [True], d):
        assert cl.ask("dups.hold", {"scan": scan, "items": ids, **ok})["error"]["code"] == "bad_args", ids
    ev = _job(cl, "dups.hold", {"scan": scan, "items": [keep], **ok})
    assert ev["event"] == "job.failed" and ev["error"]["reason"] == "blocked" and "남길 파일" in ev["error"]["message"]
    ev = _job(cl, "dups.hold", {"scan": scan, "items": [keep, others[0]], **ok})
    assert ev["event"] == "job.done" and ev["result"]["ok"] == 1 and ev["result"]["failed_count"] == 1, ev
    assert os.path.exists(photos / "원본.png")
    assert len(cl.ask("dups.result")["result"]["groups"][0]["files"]) == 2, "옮긴 것은 목록에서 빠진다"
    ev2 = _job(cl, "dups.hold", {"scan": scan, "items": [others[1]], **ok})
    assert ev2["result"]["ok"] == 1 and cl.ask("dups.result")["result"]["groups"] == []
    from bangju.engine.menu import history

    j = history._journal(Settings.load())
    try:
        kinds = {b.id: (b.kind, b.title) for b in j.batches()}
    finally:
        j.close()
    assert kinds[ev["result"]["batch"]] == ("duplicates", "중복 지우기"), "방주 창에서 한 것과 같은 기록"
    for b in (ev, ev2):
        assert _job(cl, "history.restore", {"batches": [b["result"]["batch"]], **ok})["event"] == "job.done"
    assert len(cl.ask("dups.result")["result"]["groups"][0]["files"]) == 3, "되돌리면 다시 나온다"

    # 다른 화면에서 한 폴더만 볼 때는 기억하지 않는다
    assert _job(cl, "dups.scan", {"folders": [str(photos / "모음")], "kind": "all", "remember": False})["event"] == "job.done"
    assert cl.ask("dups.options")["result"]["folders"] == [d]
    # 한 파일과 같은 것만 (설정은 그대로)
    ev = _job(cl, "dups.scan", {"folders": [d], "only": str(photos / "메모.txt")})
    r = cl.ask("dups.result")["result"]
    assert r["args"]["only"].endswith("메모.txt") and r["groups"][0]["what"] == "그룹" and len(r["groups"][0]["files"]) == 2
    assert cl.ask("dups.regroup", {"scan": r["scan"], "threshold": 90})["error"]["code"] == "bad_args"
    o = cl.ask("dups.options")["result"]
    assert o["kind"] == "image" and o["last"] == {"scan": r["scan"], "state": "done", "only": r["args"]["only"]}
    cl.close()


def test_hold_leaves_dangerous_places(counter, photos, disk, monkeypatch):
    """'위험'은 사람이 따로 확인했을 때만, 옮기면 안 되는 곳은 언제나 건너뛴다."""
    from bangju.engine.menu import dups, search

    app, c = counter
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    r = _job(cl, "dups.scan", {"folders": [str(photos)], "kind": "all", "compare": "exact", "min_mb": 0})["result"]
    t = dups._last.table
    go = [f for g in t.groups for i, f in enumerate(g.files) if i != g.keeper]
    ids = [t.ids[f.path] for f in go]
    t.risks[go[0].path] = explain.RiskAssessment("danger", ["게임 세이브 파일로 보여요."])
    real = search._judge

    def judge(s, items):
        vs = real(s, items)
        for v in vs:
            if v.path == go[1].path:
                v.level, v.reasons = "block", ["지금 쓰는 파일이에요."]
        return vs

    monkeypatch.setattr(search, "_judge", judge)
    ev = _job(cl, "dups.hold", {"scan": r["scan"], "items": ids, "confirmed": True})
    assert ev["event"] == "job.failed" and ev["error"]["reason"] == "blocked"
    ev = _job(cl, "dups.hold", {"scan": r["scan"], "items": ids, "confirmed": True, "danger": True})
    assert ev["result"]["ok"] == 1 and ev["result"]["failed"][0]["why"] == "지금 쓰는 파일이에요."
    assert not os.path.exists(go[0].path) and os.path.exists(go[1].path)
    cl.close()


def test_stopped_keeps_what_was_found(counter, photos, disk, monkeypatch):
    """중지하면 거기까지 찾은 것을 볼 수 있다."""
    from bangju.core import similar
    from bangju.engine.menu import dups

    app, c = counter
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    real = similar.compute_features

    def slow(reps, cache, workers, progress, cancel, **kw):
        dups_job = next(iter(c.jobs._jobs.values()))
        dups_job.cancel()
        return real(reps, cache, workers, progress, cancel, **kw)

    monkeypatch.setattr(similar, "compute_features", slow)
    ev = _job(cl, "dups.scan", {"folders": [str(photos)], "kind": "image", "compare": "similar", "min_mb": 0})
    assert ev["event"] == "job.failed" and ev["error"]["code"] == "cancelled"
    r = cl.ask("dups.result")["result"]
    assert r["state"] == "stopped" and r["about"].startswith("중간에 멈춰서") and len(r["groups"]) == 1, r
    assert dups._last.table.out.stopped
    cl.close()


def test_big_lists_come_in_pages(counter, tmp_path, disk, monkeypatch):
    from bangju.engine.menu import dups

    d = tmp_path / "많은 것"
    for i in range(7):
        _put(d / f"{i}.bin", bytes([i]) * (100 + i))
        shutil.copy2(d / f"{i}.bin", d / f"{i} (1).bin")
    app, c = counter
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    monkeypatch.setattr(dups, "MAX_FILES", 5)
    _job(cl, "dups.scan", {"folders": [str(d)], "kind": "all", "compare": "exact", "min_mb": 0})
    got, at = [], 0
    while True:
        r = cl.ask("dups.result", {"offset": at})["result"]
        got += r["groups"]
        at = r["next"]
        if not at:
            break
    assert len(got) == r["total"] == 7 and len({f[0] for g in got for f in g["files"]}) == 14
    cl.close()


def test_window_compares_the_same_way(counter, photos):
    """1.19.1: 방주 창 [나란히 비교]의 표를 core 로 옮겼다 — 창에 나오는 글이 그대로인지."""
    from bangju.ui.compare_view import CompareView

    out = _scan(Settings.load(), photos)
    g = out.groups[0]
    keep, small = g.files[g.keeper], next(f for f in g.files if f.name == "작은 것.jpg")
    twin = next(f for f in g.files if f.path not in (keep.path, small.path))
    v = CompareView()
    v.set_pair(small, g)
    text = v.table.toPlainText()
    assert "남길 파일과 유사도:" in text and "320×240" in text and "640×480" in text and "파란 굵은 글씨" in text
    v.set_pair(twin, g)
    assert "두 파일은 바이트까지 똑같아요." in v.table.toPlainText()
    v.set_pair(small, g, twin)
    assert "유사도" not in v.table.toPlainText(), "남길 파일이 아닌 것과 비교할 때는 유사도를 모른다"
    v._pool.waitForDone(5000)
    v.deleteLater()
