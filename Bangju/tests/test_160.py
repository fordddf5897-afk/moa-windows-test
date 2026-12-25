"""1.6.0 (사용자 요청 12-22 15:11): 보관함 경로 짧게, Delete 키 공통 규칙, 인터넷에서 게임 정보 찾기."""

import json
import os
import pathlib
import re

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from bangju.core import gamearchive, gamelib, journal
from bangju.core.journal import MoveItem

from test_130 import Client, _wait, counter  # noqa: F401 — counter 는 고정 장치 (fixture)
from test_140 import _pump, world  # noqa: F401
from test_150 import _done, _mv_game, _w, env, gworld, needs_7z  # noqa: F401


def _jr(tmp_path):
    return journal.Journal(str(tmp_path / "j.db"), root_override=str(tmp_path / "drive"))


def _rel(j, m):
    return os.path.relpath(m.dst, j.quarantine_root(m.src)).split(os.sep)[3:]


# ------------------------------------------------------------ 보관함 경로
def test_quarantine_path_drops_shared_parents(tmp_path):
    base = tmp_path / "drive" / "Users" / "나" / "Downloads"
    for n in ("게임/Game.exe", "게임/data/a.dat", "사진/여름/1.jpg", "사진/겨울/1.jpg", "사진/봄.jpg"):
        _w(base / n, n)
    j = _jr(tmp_path)
    # 하나: 작업 폴더를 열면 바로 그것
    b1, r = j.move_files("games", "게임 지우기: 게임", [MoveItem(str(base / "게임"), 0)])
    assert r.ok == 1 and _rel(j, j.moves(b1)[0]) == ["게임"]
    # 여러 폴더: 갈라지는 곳부터 — 이름이 같은 파일이 섞이지 않는다
    items = [MoveItem(str(base / "사진" / n), (base / "사진" / n).stat().st_size) for n in ("여름/1.jpg", "겨울/1.jpg", "봄.jpg")]
    b2, r = j.move_files("duplicates", "중복 지우기", items)
    assert r.ok == 3 and [_rel(j, m) for m in j.moves(b2)] == [["여름", "1.jpg"], ["겨울", "1.jpg"], ["봄.jpg"]]
    assert not list(base.glob("사진/*/*"))
    # 되돌리면 모두 원래 위치 · 빈 작업 폴더는 치워진다
    for b in (b1, b2):
        assert not j.restore_batch(b).failed
    assert (base / "게임" / "data" / "a.dat").read_text() == "게임/data/a.dat"
    assert (base / "사진" / "겨울" / "1.jpg").read_text() == "사진/겨울/1.jpg"
    assert os.listdir(tmp_path / "drive" / "_정리대기") == ["_보관함 안내.txt"]
    j.close()


def test_quarantine_path_far_apart_and_unlisted(tmp_path):
    """아주 다른 폴더에서 온 것은 갈라지는 곳부터, 미리 알려 주지 않은 것은 예전처럼 전체 구조로."""
    d = tmp_path / "drive"
    for n in ("a/b/c/x.txt", "z/y.txt", "q/w/e.txt"):
        _w(d / n, n)
    j = _jr(tmp_path)
    bid, label = j.begin_batch("search", "파일 찾기에서 지우기", [str(d / "a/b/c/x.txt"), str(d / "a/b/k.txt")])
    err, dst = j.move_one(bid, label, MoveItem(str(d / "a/b/c/x.txt"), 11))
    assert not err and dst.endswith(os.path.join("파일 찾기에서 지우기", "c", "x.txt"))
    err, dst = j.move_one(bid, label, MoveItem(str(d / "q/w/e.txt"), 9))
    assert not err and dst.endswith(os.path.join("파일 찾기에서 지우기", "q", "w", "e.txt"))
    j.finish_batch(bid)
    assert not j._bases and j.restore_batch(bid).ok == 2
    j.close()


def test_readme_of_1_5_1_is_renewed(tmp_path):
    q = tmp_path / "drive" / "_정리대기"
    _w(q / "_보관함 안내.txt", journal._README_151)
    _w(tmp_path / "drive" / "c.txt", "c")
    j = _jr(tmp_path)
    j.move_files("search", "파일 찾기에서 지우기", [MoveItem(str(tmp_path / "drive" / "c.txt"), 1)])
    assert (q / "_보관함 안내.txt").read_text(encoding="utf-8") == journal.README_TEXT
    j.close()


# ------------------------------------------------------------ Delete 키 공통 규칙
UI = pathlib.Path(gamelib.__file__).parents[1] / "ui"


def test_every_list_decides_delete_key():
    """목록을 새로 만들면 delete_key 나 no_delete_key 를 꼭 부른다 (빠뜨리면 여기서 걸린다)."""
    made = re.compile(r"^\s*((?:self\.)?\w+) = (?:QTreeWidget|QListWidget|QTableWidget|DropTree|FileDragTree)\(", re.M)
    missing = []
    for p in sorted(UI.glob("*.py")):
        text = p.read_text(encoding="utf-8")
        for m in made.finditer(text):
            # 그 목록을 만든 곳부터 다음 class 앞까지
            end = re.compile(r"^class ", re.M).search(text, m.end())
            part = text[m.end():end.start() if end else len(text)]
            name = re.escape(m.group(1))
            if not re.search(rf"delete_key\(\(?{name}\b", part):
                missing.append(f"{p.name}: {m.group(1)}")
    assert not missing, missing


def test_pages_have_the_key_installed(tmp_path, monkeypatch):
    """화면마다 실제로 달려 있는지 (지우기가 되는 화면은 yes)."""
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    from test_111 import _window

    app, win = _window()
    try:
        from PySide6.QtWidgets import QAbstractItemView, QHeaderView

        yes = {}
        for page in win.pages:
            for w in page.findChildren(QAbstractItemView):
                if isinstance(w, QHeaderView) or w.window() is not win or not w.objectName().startswith("qt_") and \
                        type(w).__name__ in ("QComboBoxListView", "QListView", "QCompleterListView"):
                    continue
                k = w.property("deleteKey")
                if k is None and type(w).__name__ in ("QTreeWidget", "QListWidget", "DropTree", "FileDragTree", "GalleryView"):
                    raise AssertionError((type(page).__name__, type(w).__name__))
                if k == "yes":
                    yes[type(page).__name__] = yes.get(type(page).__name__, 0) + 1
        assert yes["GamesTab"] == 5 and yes["DupTab"] == 3 and yes["PhotosTab"] == 2 and yes["SearchTab"] == 2
        assert yes["FoldersTab"] == 3 and yes["ProgramsTab"] == 3 and yes["RulesTab"] == 2 and yes["TasksTab"] == 1
    finally:
        win.close()


def _answers(monkeypatch, yes=True):
    """확인 창을 대신 눌러 주고, 물은 글을 모은다."""
    from PySide6.QtWidgets import QMessageBox

    asked = []
    btn = QMessageBox.StandardButton
    for name in ("question", "warning", "information"):
        def f(_p, title, text, *a, _n=name, **k):
            asked.append((_n, title, text))
            return btn.Yes if yes else btn.No
        monkeypatch.setattr(QMessageBox, name, staticmethod(f))
    return asked


def test_pick_for_delete(world, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from bangju.ui import util

    assert util.pick_for_delete(None, ["a", "b"], [], key=str) == ["a", "b"]
    assert util.pick_for_delete(None, [], ["c"], key=str) == ["c"]
    assert util.pick_for_delete(None, ["a"], ["a"], key=str) == ["a"]
    assert util.pick_for_delete(None, [], [], key=str) == []
    press = {}

    def fake(box):
        press["texts"] = [b.text() for b in box.buttons()]
        next(b for b in box.buttons() if press["want"] in b.text()).click()
        return 0

    monkeypatch.setattr(QMessageBox, "exec", fake)
    for want, out in (("고른 줄", ["c"]), ("체크한", ["a", "b"]), ("취소", [])):
        press["want"] = want
        assert util.pick_for_delete(None, ["a", "b"], ["c"], key=str) == out
    assert any("고른 줄 1개" in t for t in press["texts"]) and any("체크한 2개" in t for t in press["texts"])


def _press(app, widget, mods=Qt.KeyboardModifier.NoModifier):
    QTest.keyClick(widget, Qt.Key.Key_Delete, mods)
    _pump(app, 0.05)


def test_delete_key_in_search_and_photos(world, tmp_path, monkeypatch):
    app, c, make, sent, jr = world
    asked = _answers(monkeypatch)
    from bangju.settings import Settings
    from bangju.ui import search_tab as st

    s = Settings.load()
    tab = st.SearchTab(s)
    j = jr()
    base = pathlib.Path(j.root_override)
    j.close()
    f = base / "찾은 것" / "a.txt"
    _w(f, "aaa")
    from PySide6.QtWidgets import QTreeWidgetItem

    it = QTreeWidgetItem(["a.txt"])
    it.setData(0, st.PATH_ROLE, str(f))
    tab.tree.addTopLevelItem(it)
    it.setSelected(True)
    tab.show()
    _press(app, tab.tree, Qt.KeyboardModifier.ShiftModifier)  # Shift+Delete 는 여기서 아무 일도 안 한다
    assert f.exists() and not asked
    # 1.12.0: 확인은 [용량 보기]와 같은 창에서 (옮겨도 되는지 본 뒤에)
    from PySide6.QtWidgets import QDialog

    from bangju.engine.menu import usage as umenu
    from bangju.ui import hold_dialog

    monkeypatch.setattr(umenu, "_journal", lambda s: jr())
    shown = []

    def fake(self):
        shown.append([x["path"] for x in self.chosen()])
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(hold_dialog.HoldDialog, "exec", fake)
    _press(app, tab.tree)
    assert _wait(app, lambda: "지웠어요" in tab.status.text()), (tab.status.text(), asked)
    assert not f.exists() and shown == [[str(f)]] and not asked and not tab.is_busy()
    assert tab.tree.topLevelItemCount() == 0
    c.jobs.event.disconnect(tab._on_job_event)
    j = jr()
    m = j.moves(j.batches()[0].id)[0]
    assert journal.place_of(m) == "held" and pathlib.Path(m.dst).read_text() == "aaa"
    j.close()
    tab.hide()


def test_photo_delete_works_in_all_mode(world, tmp_path, monkeypatch):
    """1.2.2부터 '모든 사진' 보기에서 지우기를 누르면 KeyError 로 아무 일도 안 일어나던 것."""
    from bangju.core import photojob  # 1.20.0: 글은 모아와 같이 쓰는 곳으로 옮김
    from bangju.ui import photos_tab as pt

    assert all(k in photojob.HOLD_LABEL for _l, k in pt.MODES)


@needs_7z
def test_delete_key_in_games(gworld, monkeypatch):
    app, c, make, jr, gdir, store = gworld
    asked = _answers(monkeypatch)
    g1 = _mv_game(gdir)
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    end = _done(cl, cl.ask("games.archive", {"path": str(g1), "dest": str(store), "confirmed": True}))
    arc = end["result"]["archive"]
    from bangju.settings import Settings
    from bangju.ui import games_tab as gt

    s = Settings.load()
    s.game_folders = [str(gdir)]
    tab = gt.GamesTab(s)
    tab.show()
    tab.views.setCurrentIndex(3)
    tab.packed_list.setCurrentItem(tab.packed_list.topLevelItem(0))
    _press(app, tab.packed_list)
    for _ in range(200):
        _pump(app, 0.02)
        if not os.path.exists(arc):
            break
    _pump(app, 0.3)
    assert not os.path.exists(arc) and not os.path.exists(gamearchive.info_path(arc))
    assert "압축본에만 있어요" in next(t for _k, title, t in asked if title == "압축본 지우기")
    assert tab.packed_list.topLevelItemCount() == 0
    assert cl.ask("games.list")["result"]["games"] == []
    j = jr()
    b = j.batches()[0]
    assert {os.path.basename(m.dst) for m in j.moves(b.id)} == {os.path.basename(arc), os.path.basename(gamearchive.info_path(arc))}
    assert not j.restore_batch(b.id).failed and os.path.isfile(arc)
    j.close()
    tab.refresh_packed()
    assert tab.packed_list.topLevelItemCount() == 1
    tab.hide()


# ------------------------------------------------------------ 인터넷에서 게임 정보 찾기 (가짜 사이트, 지어낸 작품)
JPG = b"\xff\xd8\xff\xe0" + b"0" * 200


class FakeSites:
    """opener 를 대신한다: 물은 주소를 모두 적어 두고 지어낸 답을 준다."""

    def __init__(self):
        self.urls: list[str] = []
        self.sent: list[tuple[str, bytes | None, dict]] = []
        self.fail: dict[str, object] = {}  # 주소 조각 → HTTP 번호 또는 예외
        self.dl = {
            "RJ01234567": {"workno": "RJ01234567", "site_id": "maniax", "work_name": "勇者の夏", "maker_name": "夏空工房",
                           "age_category": 1, "regist_date": "2024-07-01 00:00:00", "work_type_string": "롤플레잉",
                           "genres": [{"name": "판타지", "id": 1}, {"name": "여름"}],
                           "image_main": {"url": "//img.dlsite.jp/modpub/images2/work/doujin/RJ01235000/RJ01234567_img_main.jpg"}},
            "RJ07654321": {"workno": "RJ07654321", "site_id": "maniax", "work_name": "夜の工房", "maker_name": "夜",
                           "age_category": 3, "regist_date": "2023-01-02 00:00:00", "genres": [], "image_main": None},
        }

    def __call__(self, url, data, headers, limit):
        import urllib.error
        import urllib.parse

        self.urls.append(url)
        self.sent.append((url, data, headers))
        for part, how in self.fail.items():
            if part in url:
                if isinstance(how, int):
                    raise urllib.error.HTTPError(url, how, "x", {}, None)
                if isinstance(how, bytes):
                    return how, "text/html"
                raise how
        u = urllib.parse.urlsplit(url)
        q = dict(urllib.parse.parse_qsl(u.query))
        js = lambda d: (json.dumps(d, ensure_ascii=False).encode(), "application/json")  # noqa: E731
        if u.path.endswith("/api/=/product.json"):
            x = self.dl.get(q["workno"])
            return js([x] if x else [])
        if "/fsr/ajax/" in u.path:
            kw = urllib.parse.unquote(u.path.split("/keyword/")[1].split("/")[0])
            li = "".join(
                f'<li><div data-product_id="{n}"><div class="work_thumb_inner"><img src="//img.dlsite.jp/x.jpg"></div>'
                f'<dt class="work_name"><div class="multiline_truncate"><a href="#" title="{x["work_name"]}">{x["work_name"]}</a></div></dt>'
                f'<dd class="maker_name"><a href="/maker/RG1.html">{x["maker_name"]}</a></dd></div></li>'
                for n, x in self.dl.items() if kw[:2] in x["work_name"])
            return js({"search_result": f'<ul id="search_result_img_box">{li}</ul>', "page_info": {"count": 1}})
        if u.path == "/api/appdetails":
            if q["appids"] != "123450":
                return js({q["appids"]: {"success": False}})
            return js({"123450": {"success": True, "data": {
                "type": "game", "name": "Hero Summer", "steam_appid": 123450, "required_age": 0, "developers": ["Natsu Soft"],
                "genres": [{"id": "23", "description": "인디"}], "release_date": {"coming_soon": False, "date": "2022년 8월 5일"},
                "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/123450/header.jpg"}}})
        if u.path == "/api/storesearch/":
            items = [{"type": "app", "name": n, "id": i} for n, i in (("Hero Summer", 123450), ("Hero Winter 2", 999990))
                     if q["term"].split()[0].lower() in n.lower()]
            return js({"total": len(items), "items": items})
        if u.netloc == "api.vndb.org":
            body = json.loads(data)
            vn = {"id": "v99999", "title": "Hoshi no Machi", "alttitle": "星の町", "titles": [{"lang": "ja", "title": "星の町"},
                  {"lang": "ko", "title": "별의 마을"}], "released": "2020-05-01", "developers": [{"name": "Hoshi", "original": "星"}],
                  "tags": [{"name": "Mystery", "category": "cont", "rating": 2.5, "spoiler": 0}, {"name": "Ending", "spoiler": 2}],
                  "image": {"url": "https://t.vndb.org/cv/99/99999.jpg", "sexual": 0, "violence": 0}}
            if u.path.endswith("/release"):
                return js({"results": [], "more": False})
            hit = body["filters"][0] == "id" or body["filters"][2] in ("星の町", "별의 마을")
            return js({"results": [vn] if hit else [], "more": False})
        if url.endswith(".jpg"):
            return JPG, "image/jpeg"
        raise AssertionError(url)


def _client(fake, **kw):
    from bangju.core import gameinfo

    return gameinfo.Client(opener=fake, sleep=lambda _s: None, **{"adult": True, **kw})


def _rec(path, name="", exe="", **kw):
    p = path.replace("/", "\\")
    return {"path": path, "name": name or p.split("\\")[-1], "folder": p.split("\\")[-1], "exe": exe, **kw}


def _nogap(monkeypatch):
    from bangju.core import gameinfo

    monkeypatch.setattr(gameinfo, "GAP", dict.fromkeys(gameinfo.GAP, 0.0))


def test_info_by_number_steam_and_title(tmp_path, monkeypatch):
    from bangju.core import gameinfo as gi

    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path))
    _nogap(monkeypatch)
    fake = FakeSites()
    root = str(tmp_path / "비밀 폴더")
    recs = [_rec(f"{root}/RJ01234567 용사의 여름/본편"), _rec(f"{root}/용사 사본 [RJ01234567]"),
            _rec(f"{root}/[123450] 여름"), _rec(f"{root}/별의 마을 한글판 v1.2"), _rec(f"{root}/아무도 모르는 게임"),
            _rec(f"{root}/겨울 이야기", exe=f"{root}/겨울 이야기/HeroWinter.exe")]
    gi.set_options(on=True, adult=True)
    seen = []
    out = gi.find_many(recs, client=_client(fake), progress=lambda d, t, s: seen.append((d, t, s)))
    assert (out["found"], out["maybe"], out["pick"], out["none"], out["later"]) == (3, 1, 1, 1, 0), out
    d = gi.load()
    a = gi.view(d, recs[0]["path"])
    assert (a["title"], a["maker"], a["date"], a["age"], a["sure"]) == ("勇者の夏", "夏空工房", "2024-07-01", "all", "number")
    assert a["genres"] == ["롤플레잉", "판타지", "여름"] and a["url"].endswith("/product_id/RJ01234567.html")
    assert os.path.isfile(a["cover"]) and a["cover"].endswith("dlsite-RJ01234567.jpg")
    # 같은 번호의 다른 폴더: 다시 묻지 않는다
    assert gi.view(d, recs[1]["path"])["title"] == "勇者の夏" and sum("RJ01234567" in u and "product.json" in u for u in fake.urls) == 1
    s = gi.view(d, recs[2]["path"])
    assert (s["title"], s["maker"], s["date"], s["genres"]) == ("Hero Summer", "Natsu Soft", "2022-08-05", ["인디"])
    v = gi.view(d, recs[3]["path"])  # 한글 제목이 VNDB 의 다른 나라 제목과 같다
    assert v["title"] == "星の町" and v["sure"] == "title" and gi.state(d, recs[3]["path"]) == "maybe" and v["genres"] == ["Mystery"]
    # 제목이 조금 다르면(뒤의 2) 저절로 잇지 않고 후보로
    c = d["tries"][gi.key_of(recs[5]["path"])]["candidates"]
    assert [x["title"] for x in c][:1] == ["Hero Winter 2"] and gi.state(d, recs[5]["path"]) == "pick"
    assert gi.state(d, recs[4]["path"]) == "none"
    assert seen[0][2].startswith("1/6 · 번호로") and seen[-1][:2] == (6, 6)
    # 한 번 더: 아무것도 다시 묻지 않는다. '다시'면 못 찾은 것만
    n = len(fake.urls)
    assert gi.find_many(recs, client=_client(fake))["asked"] == 0 and len(fake.urls) == n
    assert gi.find_many(recs, client=_client(fake), again=True)["asked"] == 2
    # 나가는 것은 번호·제목뿐: 폴더 경로·사용자 이름은 어디에도 없다
    import urllib.parse

    for u, data, headers in fake.sent:
        text = urllib.parse.unquote(u) + (data or b"").decode() + json.dumps(headers, ensure_ascii=False)
        assert "비밀 폴더" not in text and str(tmp_path) not in text and "본편" not in text
        assert u.startswith("https://")


def test_info_adult_off_blocked_offline(tmp_path, monkeypatch):
    from bangju.core import gameinfo as gi

    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path))
    _nogap(monkeypatch)
    adult, plain = _rec("/g/RJ07654321"), _rec("/g/RJ01234567 여름")
    # 성인 작품을 받지 않기로 하면: 쿠키도 안 보내고, 성인 작품이면 적지 않는다
    fake = FakeSites()
    out = gi.find_many([adult, plain], client=_client(fake, adult=False))
    assert out["adult"] == 1 and out["found"] == 1 and gi.state(gi.load(), adult["path"]) == ""
    assert all("Cookie" not in h for _u, _d, h in fake.sent) and all("/maniax/" not in u for u in fake.urls)
    fake = FakeSites()
    assert gi.find_many([adult], client=_client(fake))["found"] == 1
    assert fake.sent[0][2]["Cookie"] == "adultchecked=1" and "Mozilla" not in fake.sent[0][2]["User-Agent"]
    # 사이트가 막으면 그 사이트는 그만, '못 찾음'으로 적지 않는다
    fake = FakeSites()
    fake.fail = {"product.json": 403}
    more = [_rec(f"/g/RJ0111111{i}") for i in range(4)]
    out = gi.find_many(more, client=_client(fake))
    assert out["later"] == 4 and out["blocked"] == ["DLsite: 사이트가 막았어요 (403)"]
    assert sum("product.json" in u for u in fake.urls) == 1 and all(gi.state(gi.load(), r["path"]) == "" for r in more)
    # 답이 이상하면 앞부분을 남겨 둔다
    fake.fail = {"product.json": "<html>점검 중</html>".encode()}
    out = gi.find_many(more, client=_client(fake))
    assert "예상과 달라요" in out["blocked"][0] and "점검 중" in (tmp_path / "game_info_odd.txt").read_text(encoding="utf-8")
    # 인터넷이 안 됨
    import urllib.error

    fake.fail = {"https": urllib.error.URLError("getaddrinfo failed")}
    out = gi.find_many(more, client=_client(fake))
    assert "연결하지 못했어요" in out["offline"] and out["none"] == 0


def test_info_only_known_places_and_images(tmp_path, monkeypatch):
    import pytest

    from bangju.core import gameinfo as gi

    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path))
    fake = FakeSites()
    c = _client(fake)
    for bad in ("http://www.dlsite.com/x", "https://dlsite.com.evil.example/x", "https://example.com/", "file:///c:/x"):
        assert not gi._allowed(bad)
        with pytest.raises(ValueError):
            c.get("dlsite", bad)
    assert not fake.urls and gi._allowed("https://shared.akamai.steamstatic.com/a.jpg")
    # 그림이라고 하지만 그림이 아닌 것은 저장하지 않는다
    fake.fail = {".jpg": b"MZ\x90\x00 not an image"}
    assert gi.get_cover(c, {"site": "dlsite", "id": "RJ01234567", "cover_url": "https://img.dlsite.jp/a.jpg"}) == ""
    assert not (tmp_path / "covers").exists() or not os.listdir(tmp_path / "covers")
    assert [gi.image_ext(x) for x in (JPG, b"\x89PNG\r\n\x1a\n1", b"RIFF1234WEBPVP8", b"GIF89a", b"<svg")] == [".jpg", ".png", ".webp", ".gif", ""]


def test_info_titles():
    from bangju.core import gameinfo as gi

    for raw, want in (("[RJ01234567] 용사의 여름 v1.02 한글판", "용사의 여름"), ("RJ234567_ゆうしゃ_ver1.2", "ゆうしゃ"),
                      ("(夏空工房) 勇者の夏 DL版", "勇者の夏"), ("Final Quest VII", "Final Quest VII"), ("【体験版】星の町", "星の町")):
        assert gi.clean_title(raw) == want
    t = gi.titles_for(_rec("/g/여름 이야기 2 한글패치 완료", exe="/g/x/NatsuNoHanashi2.exe"))
    assert t == {"ja": [], "en": ["Natsu No Hanashi2"], "ko": ["여름 이야기 2"]}
    assert not any(gi.titles_for(_rec("/g/RJ01234567", exe="/g/RJ01234567/Game.exe")).values())
    assert gi.similarity("勇者の夏", "勇者の夏2") <= 0.8 and gi.similarity("용사의여름!", "용사의 여름") == 1.0
    assert gi.code_of(_rec("F:\\a\\RJ01234567 묶음\\VJ012345\\게임")) == "VJ012345"
    assert gi.parse_ref("https://www.dlsite.com/maniax/work/=/product_id/RJ01234567.html") == ("dlsite", "RJ01234567")
    assert gi.parse_ref("https://store.steampowered.com/app/123450/a/") == ("steam", "123450") and gi.parse_ref("아무 말") is None
    web = gi.web_searches(_rec("/g/별의 마을"))
    assert [w["label"] for w in web] == ["한국어", "일본어", "영어"] and all(w["url"].startswith("https://www.google.com/search?q=") for w in web)


def test_info_orders(gworld, monkeypatch, tmp_path):
    app, c, make, jr, gdir, store = gworld
    from bangju.core import gameinfo as gi
    from bangju.engine import menu
    from bangju.engine.menu import gameinfo as gm

    _nogap(monkeypatch)
    fake = FakeSites()
    monkeypatch.setattr(gm, "_test_client", _client(fake))
    g = _mv_game(gdir, "RJ01234567 용사") if _mv_game.__code__.co_argcount > 1 else _mv_game(gdir)
    if "RJ" not in g.name:
        g = g.rename(gdir / "RJ01234567 용사")
    cl = Client(app, c.test_name)
    cl.ask("hello", {"client": "moa"})
    _done(cl, cl.ask("games.scan", {"roots": [str(gdir)]}))
    # 기본은 꺼짐: 켜기 전에는 아무것도 묻지 않는다. 켜는 것은 사람이 확인한 뒤에만
    assert gi.options() == {"on": False, "adult": False, "cover": True, "folder": False}
    err = cl.ask("games.info.find")["error"]
    assert err["reason"] == "net_off" and not fake.urls
    assert cl.ask("games.info.setup", {"on": True})["error"]["code"] == "needs_confirm"
    assert cl.ask("games.info.setup", {"on": True, "adult": True, "confirmed": True})["result"]["on"]
    end = _done(cl, cl.ask("games.info.find"))
    assert end["event"] == "job.done" and end["result"]["found"] == 1, end
    r = cl.ask("games.list")["result"]
    row = r["games"][0]
    assert row["info"]["title"] == "勇者の夏" and os.path.isfile(row["info"]["cover"]) and row["info_state"] == "found"
    assert r["info"]["found"] == 1 and r["info"]["todo"] == 0 and row["code"] == "RJ01234567"
    # 아니에요 → 떼고, 다시 찾아도 그 작품은 내밀지 않는다
    p = row["path"]
    assert _done(cl, cl.ask("games.info.set", {"path": p, "clear": True}))["event"] == "job.done"
    assert cl.ask("games.list")["result"]["games"][0]["info"] is None
    end = _done(cl, cl.ask("games.info.find", {"paths": [p]}))
    assert end["result"]["found"] == 0 and cl.ask("games.list")["result"]["games"][0]["info"] is None
    # 후보 찾기 · 주소로 정하기 · 맞아요
    end = _done(cl, cl.ask("games.info.search", {"path": p, "q": "勇者の夏"}))
    assert end["result"]["candidates"][0]["id"] == "RJ01234567" and end["result"]["candidates"][0]["maker"] == "夏空工房"
    assert cl.ask("games.info.set", {"path": p, "ref": "아무 말"})["error"]["code"] == "bad_args"
    end = _done(cl, cl.ask("games.info.set", {"path": p, "ref": "https://store.steampowered.com/app/123450/"}))
    assert end["result"]["info"]["title"] == "Hero Summer" and end["result"]["info"]["sure"] == "person"
    end = _done(cl, cl.ask("games.info.set", {"path": p, "ref": "RJ09999999"}))
    assert end["error"]["code"] == "not_found"
    # 내 그림을 표지로 (원본은 그대로)
    mine = tmp_path / "내 그림.png"
    mine.write_bytes(b"\x89PNG\r\n\x1a\n" + b"1" * 50)
    res = cl.ask("games.info.cover", {"path": p, "image": str(mine)})["result"]
    assert res["info"]["cover"].endswith(".png") and mine.exists() and res["info"]["title"] == "Hero Summer"
    (tmp_path / "글.png").write_text("그림 아님", encoding="utf-8")
    assert cl.ask("games.info.cover", {"path": p, "image": str(tmp_path / "글.png")})["error"]["code"] == "bad_args"
    # 메뉴판: 인터넷에 묻는 주문 표시
    card = {x["cmd"]: x for x in menu.card()}
    assert card["games.info.find"]["net"] and "net" not in card["games.list"]
    assert {k for k, x in card.items() if x.get("net")} == {"games.info.find", "games.info.search", "games.info.set"}


def test_internet_is_used_only_in_two_places():
    """인터넷에 나가는 코드는 AI 설명과 게임 정보 찾기 둘뿐 (이 PC 안의 온도 읽기는 따로)."""
    root = UI.parent
    users = {p.relative_to(root).as_posix() for p in root.rglob("*.py")
             if re.search(r"urllib\.request|http\.client|import requests|QNetworkAccessManager|socket\.create_connection",
                          p.read_text(encoding="utf-8"))}
    assert users == {"core/ai.py", "core/gameinfo.py", "core/health.py"}, users


def test_info_in_the_window(gworld, monkeypatch):
    """방주 창: 처음 누르면 물어보고 켠다 → 찾기 → 칸·패널·찾기 칸 → 아니에요 → 후보에서 고르기."""
    app, c, make, jr, gdir, store = gworld
    from bangju.engine.menu import gameinfo as gm
    from bangju.settings import Settings
    from bangju.ui import games_info as gin
    from bangju.ui import games_tab as gt

    _nogap(monkeypatch)
    fake = FakeSites()
    monkeypatch.setattr(gm, "_test_client", _client(fake))
    for n in ("RJ01234567 용사", "별의 마을", "겨울 이야기"):
        _mv_game(gdir, n)
    s = Settings.load()
    s.game_folders = [str(gdir)]
    tab, panel = gt.GamesTab(s), gt.GamePanel()
    tab.gameSelected.connect(panel.show_game)
    panel.infoAction.connect(tab.info_action)
    tab.show()

    def wait(cond):
        for _ in range(1500):
            _pump(app, 0.02)
            if cond():
                return
        raise AssertionError("기다리다 끝")

    row = lambda name: next(it for i in range(tab.game_list.topLevelItemCount())  # noqa: E731
                            if name in (it := tab.game_list.topLevelItem(i)).text(5))
    tab.start_scan()
    wait(lambda: not tab._scan_job)
    tab.game_list.setCurrentItem(row("RJ01234567"))
    assert "켜기" in panel.body.toPlainText() and not fake.urls
    # 취소하면 켜지지 않고 아무것도 묻지 않는다
    monkeypatch.setattr(gin.SetupDialog, "exec", lambda d: gin.QDialog.DialogCode.Rejected)
    tab.btn_info.click()
    _pump(app, 0.2)
    assert not fake.urls and not gin.gameinfo.options()["on"]
    monkeypatch.setattr(gin.SetupDialog, "exec", lambda d: (d.adult.setChecked(True), gin.QDialog.DialogCode.Accepted)[1])
    tab.btn_info.click()
    wait(lambda: fake.urls and not tab._info_job)
    assert "번호로 찾음 1개" in tab.status.text() and "표지" in tab.status.text()
    it = row("RJ01234567")
    assert (it.text(6), it.text(8)) == ("夏空工房", "2024-07-01") and "판타지" in it.text(7)
    text = panel.body.toPlainText()
    assert "勇者の夏" in text and "夏空工房" in text and "번호로 찾음" in text and "<img" in panel.body.toHtml()
    # 찾기 칸은 원래 제목·만든 곳으로도
    tab.find.setText("夏空")
    assert [r for r in range(3) if not tab.game_list.topLevelItem(r).isHidden()] and tab.find_count.text() == "3개 중 1개"
    tab.find.setText("勇者")
    assert tab.find_count.text() == "3개 중 1개"
    tab.find.clear()
    # 제목으로 찾은 것: 맞아요
    tab.game_list.setCurrentItem(row("별의 마을"))
    assert "제목으로 찾음" in panel.body.toPlainText() and "맞아요" in panel.body.toPlainText()
    from PySide6.QtCore import QUrl

    panel._on_link(QUrl("info:ok"))
    wait(lambda: not tab._info_job)
    assert "직접 고름" in panel.body.toPlainText() and "맞아요" not in panel.body.toPlainText()
    # 못 찾은 것: 브라우저 검색 링크 (주소만 연다) · 직접 고르기
    opened = []
    monkeypatch.setattr(gin.QDesktopServices, "openUrl", staticmethod(lambda u: opened.append(u.toString())))
    tab.game_list.setCurrentItem(row("겨울"))
    n = len(fake.urls)
    assert "브라우저로 검색: 한국어 · 일본어 · 영어" in panel.body.toPlainText()
    panel._on_link(QUrl("web:ja"))
    assert opened and opened[0].startswith("https://www.google.com/search") and len(fake.urls) == n

    def pick(d):
        d.q.setText("Hero")
        d.search()
        wait(lambda: not tab._info_job)
        assert d.tree.topLevelItemCount() >= 1 and not d.btn_ok.isEnabled()
        d.tree.setCurrentItem(next(x for i in range(9) if (x := d.tree.topLevelItem(i)).text(4) == "123450"))
        d._take()
        return gin.QDialog.DialogCode.Accepted

    monkeypatch.setattr(gin.PickDialog, "exec", pick)
    panel._on_link(QUrl("info:pick"))
    wait(lambda: not tab._info_job)
    assert "Hero Summer" in panel.body.toPlainText() and row("겨울").text(6) == "Natsu Soft"
    tab.hide()


def test_half_made_file_goes_even_if_held_for_a_moment(tmp_path, monkeypatch):
    """윈도우에서 백신이 만들다 만 파일을 잠깐 잡고 있어도 (지우기가 두 번 거절돼도) 남지 않는다."""
    from bangju.core import convert, gamearchive, winfs

    real, n = os.remove, []

    def held(p, *a, **kw):
        n.append(p)
        if len(n) % 3:
            raise PermissionError(13, "다른 프로세스가 쓰는 중")
        return real(p, *a, **kw)

    monkeypatch.setattr(winfs.time, "sleep", lambda s: None)
    monkeypatch.setattr(winfs.os, "remove", held)
    for f in (convert._remove_partial, gamearchive._remove_quiet):
        p = tmp_path / "만들다 만 것.part"
        p.write_bytes(b"x")
        f(str(p))
        assert not p.exists()
        f(str(p))  # 이미 없어도 조용히


# ------------------------------------------------------------ 저장 파일 (윈도우 시험에서 찾은 것)
def test_store_survives_a_file_held_by_others(gworld, monkeypatch):
    """누가 저장 파일을 잠깐 잡고 있어도 기다렸다 저장하고, 끝내 못 읽으면 빈 것으로 덮어쓰지 않는다."""
    import builtins

    from bangju.core import gameinfo, gamemarks, jsonfile

    app, c, make, jr, gdir, store = gworld
    monkeypatch.setattr(jsonfile.time, "sleep", lambda s: None)
    gameinfo.set_options(on=True)
    gamemarks.set_mark(str(gdir / "도구"), False)
    real, n = os.replace, []

    def held(a, b):
        n.append(b)
        if len(n) % 4:
            raise PermissionError(13, "Access is denied")
        return real(a, b)

    monkeypatch.setattr(jsonfile.os, "replace", held)
    gameinfo.set_options(adult=True)
    assert len(n) == 4 and gameinfo.options() == {"on": True, "adult": True, "cover": True, "folder": False}
    monkeypatch.setattr(jsonfile.os, "replace", real)
    # 읽기가 계속 거절되면: 보여 주기는 기본값으로, 고치기는 그만두고 원래 것은 그대로
    ropen = builtins.open

    def locked(p, mode="r", *a, **kw):
        if str(p).endswith((".json",)) and "r" in mode:
            raise PermissionError(13, "Access is denied")
        return ropen(p, mode, *a, **kw)

    monkeypatch.setattr(builtins, "open", locked)
    assert gameinfo.options()["on"] is False and gamemarks.load()["no"] == []
    for fn in (lambda: gameinfo.set_options(cover=False), lambda: gamemarks.set_mark(str(gdir / "다른 것"), True)):
        try:
            fn()
        except PermissionError:
            pass
        else:
            raise AssertionError("못 읽었는데 저장했다")
    monkeypatch.setattr(builtins, "open", ropen)
    assert gameinfo.options() == {"on": True, "adult": True, "cover": True, "folder": False} and len(gamemarks.load()["no"]) == 1
    # 깨진 파일은 버리지 않고 옆에 남긴다
    p = pathlib.Path(gamemarks._path())
    p.write_text("{깨짐", encoding="utf-8")
    assert gamemarks.load() == {"yes": [], "no": []} and pathlib.Path(str(p) + ".broken").read_text(encoding="utf-8") == "{깨짐"


def test_store_read_and_write_from_two_threads(tmp_path):
    """읽는 스레드와 쓰는 스레드가 같이 돌아도 (방주 창이 그리는 동안 계산대가 저장) 둘 다 성공한다."""
    import threading

    from bangju.core import jsonfile

    p = str(tmp_path / "a.json")
    jsonfile.write(p, {"n": 0})
    bad, stop = [], threading.Event()

    def reader():
        while not stop.is_set():
            try:
                if "n" not in jsonfile.read(p):
                    bad.append("비었음")
            except OSError as e:
                bad.append(repr(e))

    ts = [threading.Thread(target=reader) for _ in range(3)]
    [t.start() for t in ts]
    try:
        for i in range(300):
            jsonfile.write(p, {"n": i, "x": "가" * 5000})
    finally:
        stop.set()
        [t.join() for t in ts]
    assert not bad and jsonfile.read(p)["n"] == 299
