"""1.20.0: 사진 고르기 한 벌(core/photojob.py) — 방주 창과 모아(photos.*)가 같은 것을 쓴다."""

import json
import os
import pathlib
import time

import pytest

from bangju.core import photojob, photos as photo_core, winfs
from bangju.settings import Settings

from test_120 import _make_library, _save, _scene, _wait, make_nai
from test_130 import Client, counter  # noqa: F401 — counter 는 고정 장치
from test_1110b import disk  # noqa: F401 — 작은 PC
from test_1150 import _job

OK = {"confirmed": True}


@pytest.fixture
def lib(tmp_path):
    root = tmp_path / "사진"
    _make_library(root)
    old = time.time() - 30 * 86400
    a = _scene(77, (900, 700))
    for i, blur in enumerate((0, 1.2, 2.4)):
        p = str(root / "연사" / f"B{i}.jpg")
        _save(p, a, f"2024:06:01 10:00:0{i}", blur=blur, model="Pixel 8")
        os.utime(p, (old, old))
    return root


def _open(counter):
    app, c = counter
    cl = Client(app, c.test_name)
    return cl, {m["cmd"]: m for m in cl.ask("hello", {"client": "moa"})["result"]["menu"]}


def _names(r):
    return {os.path.basename(f[1]): f for g in r["groups"] for f in g["files"]}


def _scan(cl, lib, **opts):
    ev = _job(cl, "photos.scan", {"folder": str(lib)})
    assert ev["event"] == "job.done", ev
    scan = ev["result"]["scan"]
    return scan, cl.ask("photos.view", {"scan": scan, "opts": opts})["result"]


def test_options_and_scan(counter, lib, disk):
    cl, card = _open(counter)
    files = {k for k, m in card.items() if k.startswith("photos.") and m["changes"] != "none"}
    assert files == {"photos.hold", "photos.collect", "photos.export"}
    o = cl.ask("photos.options")["result"]
    assert o["folder"] == "" and o["last"] is None and o["opts"]["mode"] == "similar" and o["opts"]["gap"] == 300
    assert [k for k, _t in o["choices"]["mode"]] == ["all", "similar", "fail", "trips", "ai"]
    assert cl.ask("photos.result")["result"] == {"scan": ""}
    for bad in ({}, {"folder": "사진"}, {"folder": 3}):
        assert cl.ask("photos.scan", bad)["error"]["code"] == "bad_args", bad
    assert cl.ask("photos.scan", {"folder": str(lib) + "없음"})["error"]["code"] == "not_found"
    scan, r = _scan(cl, lib)
    o = cl.ask("photos.options")["result"]
    assert o["folder"] == str(lib) and o["last"] == {"scan": scan, "state": "done", "folder": str(lib)}, "다음에도 그대로"
    assert r["state"] == "done" and r["args"] == {"folder": str(lib), "subfolders": True} and r["next"] is None and not r["can_collect"]
    # 다른 화면에서 온 폴더는 기억하지 않는다
    assert _job(cl, "photos.scan", {"folder": str(lib / "AI"), "remember": False})["event"] == "job.done"
    assert cl.ask("photos.options")["result"]["folder"] == str(lib)
    cl.close()


def test_views_same_as_the_window(counter, lib, disk):
    """모아가 받는 묶음 == 방주 창에 나오는 묶음 (보기마다)."""
    app, _c = counter
    from bangju.ui.photos_tab import PhotosTab

    cl, _card = _open(counter)
    scan, _r = _scan(cl, lib)
    s = Settings.load()
    tab = PhotosTab(s)
    tab.show()
    try:
        tab.root_edit.setText(str(lib))
        tab.start()
        assert _wait(app, lambda: tab.result is not None and not tab.is_busy())
        from PySide6.QtCore import Qt

        from bangju.ui import util

        for mode, more in (("all", {"all_by": "folder"}), ("all", {"all_by": "month"}), ("all", {"all_by": "none"}), ("similar", {}),
                           ("similar", {"gap": 3, "similarity": 99}), ("fail", {"soft": True}), ("fail", {}), ("trips", {}),
                           ("trips", {"trips_only": True}), ("ai", {"ai_by": "artist", "ai_singles": True}), ("ai", {"ai_by": "tool"}),
                           ("ai", {"ai_by": "prompt", "ai_similarity": 30})):
            base = {"mode": mode, "gap": 300, "similarity": 80, "soft": False, "trips_only": False, "ai_singles": False,
                    "ai_similarity": 60, **more}
            r = cl.ask("photos.view", {"scan": scan, "opts": base})["result"]
            for w, v in ((tab.all_by, base.get("all_by")), (tab.gap, base["gap"]), (tab.ai_by, base.get("ai_by"))):
                if v is not None:
                    w.setCurrentIndex(w.findData(float(v) if isinstance(v, int) else v))
            tab.sim.setValue(base["similarity"])
            tab.soft.setChecked(base["soft"])
            tab.trips_only.setChecked(base["trips_only"])
            tab.ai_sim.setValue(base["ai_similarity"])
            tab.ai_singles.setChecked(base["ai_singles"])
            tab.mode.setCurrentIndex(tab.mode.findData(mode))
            tab._regroup()
            tree = tab.tree
            mine = []
            for i in range(tree.topLevelItemCount()):
                g = tree.topLevelItem(i)
                rows = [g.child(j) for j in range(g.childCount())]
                mine.append((g.text(0), sorted((os.path.basename(x.toolTip(5)), x.text(1), x.text(2), bool(x.data(0, util.PIN_ROLE)),
                                                x.checkState(0) == Qt.CheckState.Checked) for x in rows)))
            got = [(g["title"], sorted((os.path.basename(f[1]), f[6], f[8], f[4], f[5]) for f in g["files"])) for g in r["groups"]]
            assert sorted(got) == sorted(mine), (mode, more)
            assert r["ai"] == 4 and r["about"] == tab.status.text() and r["can_collect"] == (mode in ("trips", "ai"))
            assert r["opts"]["mode"] == mode and all(r["opts"][k] == v for k, v in base.items())
    finally:
        tab.stop()
        tab.close()
    for bad in ({"mode": "x"}, {"gap": 0}, {"similarity": "80"}, {"soft": 1}, {"없음": 1}, {"ai_by": None}, {"trip_gap": True}):
        assert cl.ask("photos.view", {"scan": scan, "opts": bad})["error"]["code"] == "bad_args", bad
    cl.close()


def test_keep_and_hold(counter, lib, disk):
    cl, _card = _open(counter)
    scan, r = _scan(cl, lib, mode="similar")
    f = _names(r)
    assert set(f) == {"IMG_200.jpg", "IMG_202.jpg", "B0.jpg", "B1.jpg", "B2.jpg"}
    assert f["B0.jpg"][4:6] == [True, False] and f["B1.jpg"][4:6] == [False, True]
    assert f["B0.jpg"][7] == "가장 선명해서 남겨요" and f["B2.jpg"][7] == "조금 흐려 보여요"
    assert f["B0.jpg"][10:12] == [900, 700] and f["B0.jpg"][8].startswith("2024-06-01 10:00:00")
    g = next(g for g in r["groups"] if len(g["files"]) == 3)
    assert g["free"] == f["B1.jpg"][2] + f["B2.jpg"][2] and g["folder"] == ""
    # 자세한 정보와 비교
    i = cl.ask("photos.info", {"scan": scan, "item": f["B1.jpg"][0]})["result"]
    assert i["other"] == f["B0.jpg"][0] and i["compare"][0][0] == "선명함" and i["compare"][0][3] is True and i["clock"]["minutes"] == 0
    assert cl.ask("photos.info", {"scan": scan, "item": f["B0.jpg"][0]})["result"]["other"] == f["B1.jpg"][0]
    # 남길 사진 바꾸기: 바뀐 묶음만 온다. 기준을 바꿔 다시 묶어도 그대로
    k = cl.ask("photos.keep", {"scan": scan, "items": [f["B1.jpg"][0]]})["result"]
    n = _names(k)
    assert len(k["groups"]) == 1 and k["groups"][0]["g"] == g["g"] and n["B1.jpg"][4:6] == [True, False] and n["B0.jpg"][5]
    assert n["B1.jpg"][7] == "직접 골라서 남겨요" and n["B0.jpg"][7] == "남길 사진보다 선명해요"
    r = cl.ask("photos.view", {"scan": scan, "opts": {"gap": 60}})["result"]
    assert _names(r)["B1.jpg"][4] and "IMG_200.jpg" not in _names(r)
    for bad in ([], [999], "x", [True]):
        assert cl.ask("photos.keep", {"scan": scan, "items": bad})["error"]["code"] == "bad_args", bad

    ask = {"scan": scan, "turn": r["turn"], "items": [f[x][0] for x in ("B0.jpg", "B1.jpg", "B2.jpg")]}
    assert cl.ask("photos.hold", ask)["error"]["code"] == "needs_confirm"
    assert cl.ask("photos.hold", {**ask, "turn": k["turn"], **OK})["error"]["reason"] == "stale", "그 사이 다시 묶였으면"
    assert cl.ask("photos.hold", {**ask, "scan": "옛것", **OK})["error"]["reason"] == "stale"
    for ids in ([], ["1"], [999], [True]):
        assert cl.ask("photos.hold", {**ask, "items": ids, **OK})["error"]["code"] == "bad_args", ids
    assert cl.ask("photos.hold", {**ask, "items": [f["IMG_200.jpg"][0]], **OK})["error"]["code"] == "bad_args", "지금 보기에 없는 사진"
    ev = _job(cl, "photos.hold", {**ask, **OK})
    assert ev["event"] == "job.done" and ev["result"]["ok"] == 2 and ev["result"]["failed_count"] == 1, ev
    assert "★ 남길 사진" in ev["result"]["failed"][0]["why"] and (lib / "연사" / "B1.jpg").exists() and not (lib / "연사" / "B0.jpg").exists()
    assert "B1.jpg" not in _names(cl.ask("photos.result")["result"]), "한 장만 남으면 묶음이 아니다"
    from bangju.engine.menu import history

    j = history._journal(Settings.load())
    try:
        b = next(b for b in j.batches() if b.id == ev["result"]["batch"])
        assert (b.kind, b.title) == ("photos", "비슷한 사진 지우기 - 사진"), "방주 창에서 한 것과 같은 기록"
        assert {m.reason for m in j.moves(b.id)} == {"비슷한 사진 지우기: ★ B1.jpg을(를) 남김"}
    finally:
        j.close()
    assert _job(cl, "history.restore", {"batches": [ev["result"]["batch"]], **OK})["event"] == "job.done"
    assert len([x for x in _names(cl.ask("photos.result")["result"]) if x.startswith("B")]) == 3, "되돌리면 다시 나온다"
    cl.close()


def test_hold_needs_the_star(counter, lib, disk):
    """★ 남길 사진이 없어졌거나 바뀌었으면 그 묶음은 한 장도 옮기지 않는다."""
    cl, _card = _open(counter)
    scan, r = _scan(cl, lib, mode="similar")
    f = _names(r)
    ask = {"scan": scan, "turn": r["turn"], "items": [f[x][0] for x in ("B1.jpg", "B2.jpg", "IMG_200.jpg")], **OK}
    star = lib / "연사" / "B0.jpg"
    data = star.read_bytes()
    star.unlink()
    ev = _job(cl, "photos.hold", ask)
    assert ev["result"]["ok"] == 1 and all("없어져서" in x["why"] for x in ev["result"]["failed"]) and (lib / "연사" / "B2.jpg").exists()
    star.write_bytes(data + b"x")
    r = cl.ask("photos.result")["result"]
    ev = _job(cl, "photos.hold", {**ask, "turn": r["turn"], "items": ask["items"][:2]})
    assert ev["event"] == "job.failed" and "바뀌어서" in ev["error"]["message"] and (lib / "연사" / "B1.jpg").exists()
    cl.close()


def test_window_checks_the_star_too(counter, lib, disk, monkeypatch):
    app, _c = counter
    from PySide6.QtWidgets import QMessageBox

    from bangju.ui import workers
    from bangju.ui.photos_tab import PhotosTab

    from bangju.engine.menu import history

    monkeypatch.setattr(workers, "open_journal", lambda s: history._journal(s))
    said = []
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    for how in ("information", "warning"):
        monkeypatch.setattr(QMessageBox, how, staticmethod(lambda *a, **k: said.append(a[2])))
    tab = PhotosTab(Settings.load())
    tab.show()
    try:
        tab.root_edit.setText(str(lib))
        tab.start()
        assert _wait(app, lambda: tab.result is not None and not tab.is_busy())
        assert len(tab._checked()) == 3
        (lib / "연사" / "B0.jpg").unlink()
        tab._confirm_and_run()
        assert _wait(app, lambda: said and not tab.is_busy())
        assert "사진 1장" in said[0] and "옮기지 못한 사진 2장" in said[0] and "없어져서" in said[0]
        assert (lib / "연사" / "B1.jpg").exists() and (lib / "연사" / "B2.jpg").exists() and not (lib / "휴대폰" / "IMG_200.jpg").exists()
    finally:
        tab.stop()
        tab.close()


def test_collect_into_folders(counter, lib, disk, tmp_path):
    cl, _card = _open(counter)
    scan, r = _scan(cl, lib, mode="ai", ai_by="artist", ai_similarity=50)
    g = r["groups"][0]
    assert r["can_collect"] and g["title"].startswith("작가: wlop, ask · 3장") and g["folder"] == "작가 wlop, ask" and not any(f[5] for f in g["files"])
    ids = [f[0] for f in g["files"]]
    base = tmp_path / "모음"
    base.mkdir()
    ask = {"scan": scan, "turn": r["turn"], "items": ids, "base": str(base)}
    assert cl.ask("photos.collect", ask)["error"]["code"] == "needs_confirm"
    c = cl.ask("photos.collect_check", ask)["result"]
    assert c["folders"] == [["작가 wlop, ask", 3, False]] and c["moves"] == 3 and c["same"] == 0 and c["bytes"] == sum(f[2] for f in g["files"])
    # 폴더 이름 바꾸기 (윈도우에서 못 쓰는 글자는 바꿔서)
    n = cl.ask("photos.name", {"scan": scan, "turn": r["turn"], "g": g["g"], "name": " 내 그림:1 "})["result"]
    assert n["folder"] == winfs.safe_component("내 그림:1") and ":" not in n["folder"]
    assert cl.ask("photos.name", {"scan": scan, "turn": r["turn"], "g": g["g"], "name": "  "})["error"]["code"] == "bad_args"
    assert cl.ask("photos.collect_check", ask)["result"]["folders"][0][0] == n["folder"]
    # 다시 묶어도 바꾼 이름 그대로
    r = cl.ask("photos.view", {"scan": scan, "opts": {"ai_similarity": 40}})["result"]
    assert r["groups"][0]["folder"] == n["folder"]
    ask["turn"] = r["turn"]
    # 만들면 안 되는 곳
    pc = tmp_path / "pc"
    for bad in (str(pc / "Users/me/Windows"), str(pc / "_정리대기")):
        assert cl.ask("photos.collect_check", {**ask, "base": bad})["error"]["reason"] == "blocked", bad
    for bad in ("모음", 3, None):
        assert cl.ask("photos.collect", {**ask, "base": bad, **OK})["error"]["code"] == "bad_args", bad
    assert cl.ask("photos.collect", {**ask, "base": str(base / "없음"), **OK})["error"]["code"] == "not_found"
    # 같은 이름이 있으면 덮어쓰지 않고 번호를 붙인다
    first = os.path.basename(g["files"][0][1])
    (base / n["folder"]).mkdir()
    (base / n["folder"] / first).write_bytes(b"mine")
    ev = _job(cl, "photos.collect", {**ask, **OK})
    assert ev["event"] == "job.done" and ev["result"]["ok"] == 3, ev
    there = sorted(os.listdir(base / n["folder"]))
    assert len(there) == 4 and (base / n["folder"] / first).read_bytes() == b"mine" and not (lib / "AI" / "nai1.png").exists()
    r = cl.ask("photos.result")["result"]
    assert "nai1.png" not in _names(r)
    assert _job(cl, "history.restore", {"batches": [ev["result"]["batch"]], **OK})["event"] == "job.done"
    assert (lib / "AI" / "nai1.png").exists() and os.listdir(base / n["folder"]) == [first]
    # 모으기는 여행·AI 에서만
    r = cl.ask("photos.view", {"scan": scan, "opts": {"mode": "similar"}})["result"]
    f = _names(r)
    assert cl.ask("photos.collect", {**ask, "turn": r["turn"], "items": [f["B0.jpg"][0]], **OK})["error"]["code"] == "bad_args"
    cl.close()


def test_clock_artists_and_export(counter, lib, disk):
    cl, _card = _open(counter)
    scan, r = _scan(cl, lib, mode="trips")
    f = _names(r)
    away = next(g for g in r["groups"] if g["away"])
    assert away["folder"] == "2024-05-03~05 오사카(일본)·교토(일본)" and f["IMG_203.jpg"][6].startswith("교토 (")
    d = cl.ask("photos.group", {"scan": scan, "turn": r["turn"], "g": away["g"]})["result"]
    assert d["lines"][0].startswith("2024-05-03 14:00 ~") and "오사카(일본)" in d["lines"][1] and d["artists"] == ""
    assert cl.ask("photos.group", {"scan": scan, "turn": r["turn"] - 1, "g": 0})["error"]["reason"] == "stale"
    # 사진기 시계: 같은 기종 모두. 파일은 그대로
    n = f["IMG_100.jpg"][0]
    before = (lib / "휴대폰" / "IMG_100.jpg").read_bytes()
    assert cl.ask("photos.clock", {"scan": scan, "item": n, "time": "2024-04-20T11:30:00"})["result"] == {"minutes": 90}
    f2 = _names(cl.ask("photos.result")["result"])
    assert f2["IMG_101.jpg"][8] == "2024-04-21 11:30:00 (맞춤)" and f2["KakaoTalk_20240504_120000123.jpg"][8].endswith("(이름)")
    assert Settings.load().photo_clock_offsets == {"apple iphone 15": 90} and (lib / "휴대폰" / "IMG_100.jpg").read_bytes() == before
    i = cl.ask("photos.info", {"scan": scan, "item": n})["result"]
    assert i["clock"] == {"camera": "Apple iPhone 15", "minutes": 90, "time": "2024-04-20T11:30:00"}
    assert any(k == "찍은 시각" and "+90분 맞춤" in v for k, v in i["rows"])
    # 내보내기: 사진 폴더에 정해진 이름으로만
    assert cl.ask("photos.export", {"scan": scan})["error"]["code"] == "needs_confirm"
    ev = _job(cl, "photos.export", {"scan": scan, **OK})
    data = json.loads(pathlib.Path(ev["result"]["path"]).read_text(encoding="utf-8"))
    assert ev["result"]["path"] == str(lib / "bangju-photos.json") and data["format"] == "bangju-photos" and len(data["photos"]) == ev["result"]["count"]
    assert next(p for p in data["photos"] if p["file"].endswith("IMG_100.jpg"))["clock_fix_minutes"] == 90
    assert cl.ask("photos.clock", {"scan": scan, "item": n})["result"] == {"minutes": 0} and Settings.load().photo_clock_offsets == {}
    assert cl.ask("photos.clock", {"scan": scan, "item": n, "time": "어제"})["error"]["code"] == "bad_args"
    # 작가 태그
    r = cl.ask("photos.view", {"scan": scan, "opts": {"mode": "ai", "ai_by": "artist", "ai_singles": True}})["result"]
    f = _names(r)
    i = cl.ask("photos.info", {"scan": scan, "item": f["nai1.png"][0]})["result"]
    assert i["copy"]["prompt"].startswith("1girl, artist:wlop") and i["copy"]["artists"] == "artist:wlop, artist:ask" and i["clock"] is None
    tags = {t: (on, fixed) for t, on, fixed in i["tags"]}
    assert tags["wlop"] == (True, True) and tags["smile"] == (False, False) and "best quality" not in tags
    assert cl.ask("photos.artists", {"scan": scan, "item": f["nai1.png"][0], "marks": {"smile": True}})["result"] == {"ok": True}
    assert "smile" in Settings.load().ai_artist_add
    assert "작가: wlop, ask, smile" in " ".join(g["title"] for g in cl.ask("photos.result")["result"]["groups"])
    for bad in ({"wlop": False}, {"없는 태그": True}, {"smile": 1}, None):
        assert cl.ask("photos.artists", {"scan": scan, "item": f["nai1.png"][0], "marks": bad})["error"]["code"] == "bad_args", bad
    cl.close()


def test_other_settings_are_not_overwritten(counter, lib, disk):
    """모아에서 사진을 보는 사이 다른 화면이 바꾼 설정을, 사진 고르기가 옛것으로 되돌리지 않는다."""
    cl, _card = _open(counter)
    scan, _r = _scan(cl, lib, mode="similar")
    s = Settings.load()
    s.scan_folders, s.ai_artist_learned = [str(lib)], []
    s.save()
    make_nai(str(lib / "AI" / "x.png"), "1girl, artist:someone", seed=9)
    cl.ask("photos.view", {"scan": scan, "opts": {"mode": "ai"}})
    cl.ask("photos.view", {"scan": scan, "opts": {"mode": "similar", "similarity": 85}})
    now = Settings.load()
    assert now.scan_folders == [str(lib)] and now.photo_similarity == 85 and "wlop" in now.ai_artist_learned
    # 오래 걸리는 찾기 사이에 바뀐 것도
    from bangju.engine.menu import photos as menu_photos

    old = menu_photos._Fixed(Settings.load())
    s = Settings.load()
    s.usage_roots = ["D:\\"]
    s.save()
    old.ai_artist_learned = ["a"]
    old.save()
    now = Settings.load()
    assert now.usage_roots == ["D:\\"] and now.ai_artist_learned == ["a"]
    cl.close()


def test_big_folders_come_in_pages(counter, lib, disk, monkeypatch):
    from bangju.engine.menu import photos as menu_photos

    monkeypatch.setattr(menu_photos, "MAX_FILES", 4)
    cl, _card = _open(counter)
    for by in ("none", "folder", "month"):
        scan, r = _scan(cl, lib, mode="all", all_by=by)
        got, n = {}, 0
        while True:
            assert sum(len(g["files"]) for g in r["groups"]) <= 4
            for g in r["groups"]:
                got.setdefault(g["g"], []).extend(f[0] for f in g["files"])
                assert g["count"] >= len(got[g["g"]])
            n += 1
            if r["next"] is None:
                break
            r = cl.ask("photos.result", {"at": r["next"], "turn": r["turn"]})["result"]
        ids = [i for x in got.values() for i in x]
        assert len(ids) == len(set(ids)) == 18 and n >= 5, (by, len(ids), n)
    first = cl.ask("photos.result")["result"]
    cl.ask("photos.view", {"scan": scan, "opts": {"all_by": "none"}})
    assert cl.ask("photos.result", {"at": first["next"], "turn": first["turn"]})["error"]["reason"] == "stale"
    assert cl.ask("photos.result", {"at": 3})["error"]["code"] == "bad_args"
    cl.close()


def test_stop_keeps_the_old_list(counter, lib, disk, monkeypatch):
    cl, _card = _open(counter)
    scan, _r = _scan(cl, lib, mode="similar")
    real = photo_core.read_photo
    monkeypatch.setattr(photo_core, "read_photo", lambda *a, **k: (time.sleep(0.2), real(*a, **k))[1])
    for i in range(30):
        _scene(500 + i, (60, 40)).save(str(lib / f"새것 {i}.jpg"))
    job = cl.ask("photos.scan", {"folder": str(lib)})["result"]["job"]
    time.sleep(0.6)
    cl.ask("job.cancel", {"job": job})
    ev = cl.wait_for(lambda m: m.get("job") == job and m.get("event") in ("job.done", "job.failed"))
    assert ev["error"]["code"] == "cancelled" and "이어서 읽어요" in ev["error"]["message"], ev
    r = cl.ask("photos.result")["result"]
    assert r["scan"] == scan and r["state"] == "done" and r["groups"], "보던 목록은 그대로"
    cl.close()
