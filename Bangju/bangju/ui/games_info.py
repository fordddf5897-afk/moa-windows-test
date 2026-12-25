"""[게임 관리] 인터넷에서 게임 정보 찾기 화면 (1.6.0). 일은 계산대 주문(games.info.*)이 하고 여기는 묻고 보여 주기만.

- SetupDialog: 켜기 전에 무엇이 나가는지 보여 주고 고르게 한다 (기본 꺼짐)
- PickDialog: 후보에서 고르기 · 번호나 주소로 정하기 · 브라우저로 검색 · 내 그림을 표지로
- GameInfoMixin: GamesTab 에 붙는 부분 (버튼·칸·오른쪽 패널의 링크)
"""

from __future__ import annotations

import html

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QTreeWidget, QVBoxLayout,
)

from bangju.core import gameinfo
from bangju.ui import util

ROLE = Qt.ItemDataRole.UserRole
INTRO = (
    "게임의 원래 제목·만든 곳·장르·나온 날·표지를 인터넷에서 찾아와요.<br><br>"
    "• <b>묻는 곳</b>: DLsite · Steam · VNDB 세 곳뿐이에요.<br>"
    "• <b>나가는 것</b>: 작품 번호(RJ…)나 제목뿐이에요. 폴더 경로·파일 목록은 보내지 않아요.<br>"
    "• <b>언제</b>: [정보 찾기]를 누를 때만요. 자동으로 묻지 않아요.<br>"
    "• <b>받는 것</b>: 글과 표지 그림뿐이에요. 게임 파일은 건드리지 않아요.<br>"
    "• 사이트에 부담을 주지 않게 천천히 물어요 (100개면 5~10분)."
)
AGE_TEXT = {"all": "전체 이용가", "15": "15세", "18": "성인"}
SURE_TEXT = {"number": "번호로 찾음", "title": "제목으로 찾음 — 맞는지 봐 주세요", "person": "직접 고름"}


class SetupDialog(QDialog):
    def __init__(self, opt: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("인터넷에서 게임 정보 찾기")
        self.resize(540, 430)
        lay = QVBoxLayout(self)
        t = QLabel(INTRO)
        t.setTextFormat(Qt.TextFormat.RichText)
        t.setWordWrap(True)
        lay.addWidget(t)
        self.on = QCheckBox("켜기")
        self.on.setChecked(True)
        lay.addWidget(self.on)
        if not opt["on"]:  # 처음에는 아래 [켜기] 버튼으로
            self.on.hide()
        self.cover = QCheckBox("표지 그림도 받기")
        self.cover.setChecked(opt["cover"])
        lay.addWidget(self.cover)
        self.adult = QCheckBox("성인 작품 정보도 받기 (19세 이상이에요)")
        self.adult.setChecked(opt["adult"])
        self.adult.setToolTip("체크하지 않으면 성인 작품은 찾지 않고 건너뛰어요.")
        lay.addWidget(self.adult)
        self.folder = QCheckBox("표지를 윈도우 탐색기의 폴더 그림으로도 쓰기")
        self.folder.setChecked(bool(opt.get("folder")))
        lay.addWidget(self.folder)
        note = QLabel("게임 폴더마다 숨김 파일(desktop.ini) 하나를 넣어요. 탐색기에서 폴더 아이콘을 직접 바꿀 때와 같은 방법이에요. "
                      "체크를 끄고 저장하면 원래대로 돌려놓고, 이미 다른 그림을 정해 둔 폴더는 건드리지 않아요.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#57606a; margin-left:20px")
        lay.addWidget(note)
        lay.addStretch(1)
        box = QDialogButtonBox()
        self.ok = box.addButton("저장" if opt["on"] else "켜기", QDialogButtonBox.ButtonRole.AcceptRole)
        box.addButton("취소", QDialogButtonBox.ButtonRole.RejectRole)
        util.primary(self.ok)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay.addWidget(box)

    def values(self) -> dict:
        return {"on": self.on.isChecked(), "adult": self.adult.isChecked(), "cover": self.cover.isChecked(),
                "folder": self.folder.isChecked()}


class PickDialog(QDialog):
    """작품 고르기. 찾기는 tab.start_info 로 계산대에 맡기고, 끝나면 tab 이 show_candidates 를 부른다."""

    def __init__(self, tab, rec: dict, parent=None):
        super().__init__(parent)
        self.tab, self.rec = tab, rec
        self.choice: dict | None = None
        self.setWindowTitle("작품 고르기")
        self.resize(760, 460)
        lay = QVBoxLayout(self)
        head = QLabel(f"<b>{html.escape(rec.get('name') or rec.get('folder', ''))}</b>에 맞는 작품을 골라 주세요. "
                      "제목을 고쳐서 다시 찾거나, 작품 번호·주소를 붙여 넣어도 돼요.")
        head.setWordWrap(True)
        lay.addWidget(head)
        row = QHBoxLayout()
        self.q = QLineEdit()
        self.q.setPlaceholderText("제목, 또는 작품 번호(RJ…)·DLsite·Steam·VNDB 주소")
        titles = gameinfo.titles_for(rec)
        self.q.setText(next((t[0] for t in (titles["ja"], titles["en"], titles["ko"]) if t), ""))
        self.q.returnPressed.connect(self.search)
        row.addWidget(self.q, 1)
        self.btn_find = QPushButton("찾기")
        self.btn_find.setAutoDefault(False)
        self.btn_find.clicked.connect(self.search)
        row.addWidget(self.btn_find)
        lay.addLayout(row)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["제목", "만든 곳", "나온 날", "사이트", "번호"])
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.sorter = util.setup_tree(self.tree, {0: 320, 1: 140, 2: 90, 3: 70})
        util.no_delete_key(self.tree, "후보를 고르는 목록")
        util.no_drag_select(self.tree, "작품 하나만 고르는 목록")
        self.tree.itemSelectionChanged.connect(self._sync)
        self.tree.itemDoubleClicked.connect(lambda *_: self._take())
        lay.addWidget(self.tree, 1)
        self.note = QLabel("")
        self.note.setStyleSheet("color:#57606a")
        util.fluid(self.note)
        lay.addWidget(self.note)
        wrow = util.FlowLayout()
        wrow.addWidget(QLabel("브라우저로 검색:"))
        for w in gameinfo.web_searches(rec):
            b = QPushButton(w["label"])
            b.setAutoDefault(False)
            b.setToolTip("기본 브라우저로 검색 결과만 열어요. 방주는 그 내용을 읽지 않아요.")
            b.clicked.connect(lambda _=False, u=w["url"]: QDesktopServices.openUrl(QUrl(u)))
            wrow.addWidget(b)
        lay.addLayout(wrow)
        box = util.FlowLayout()
        self.btn_page = QPushButton("작품 페이지 보기")
        self.btn_page.clicked.connect(self._page)
        self.btn_image = QPushButton("내 그림을 표지로…")
        self.btn_image.clicked.connect(self._image)
        self.btn_ok = QPushButton("이 작품으로")
        util.primary(self.btn_ok)
        self.btn_ok.clicked.connect(self._take)
        close = QPushButton("닫기")
        close.clicked.connect(self.reject)
        for b in (self.btn_page, self.btn_image, self.btn_ok, close):
            b.setAutoDefault(False)
            box.addWidget(b)
        lay.addLayout(box)
        self.show_candidates(rec.get("candidates") or [])
        self._sync()

    def show_candidates(self, cands: list[dict], note: str = ""):
        self.btn_find.setEnabled(True)
        self.tree.clear()
        for x in cands:
            it = util.SortItem([x.get("title", ""), x.get("maker", ""), x.get("date", ""),
                                gameinfo.SITE_NAME.get(x.get("site", ""), ""), x.get("id", "")])
            it.setData(0, ROLE, x)
            it.setToolTip(0, x.get("title", ""))
            self.tree.addTopLevelItem(it)
        self.note.setText(note or (f"후보 {len(cands):,}개예요. 두 번 눌러도 골라져요." if cands else
                                   "후보가 없어요. 제목을 고쳐서 찾거나, 브라우저로 찾은 뒤 주소를 붙여 넣어 주세요."))
        self._sync()

    def current(self) -> dict | None:
        it = self.tree.selectedItems()
        return it[0].data(0, ROLE) if it else None

    def _sync(self):
        on = self.current() is not None
        self.btn_ok.setEnabled(on)
        self.btn_page.setEnabled(on)

    def _page(self):
        x = self.current()
        if x and str(x.get("url", "")).startswith("https://"):
            QDesktopServices.openUrl(QUrl(x["url"]))

    def search(self):
        self.btn_find.setEnabled(False)
        self.note.setText("찾는 중이에요… (사이트마다 몇 초씩 걸려요)")
        if not self.tab.start_info("games.info.search", {"path": self.rec["path"], "q": self.q.text().strip()}, self._found):
            self.show_candidates([], "지금은 찾을 수 없어요. 다른 정보 찾기가 끝난 뒤에 다시 해 주세요.")

    def _found(self, ev: dict):
        if ev.get("event") == "job.done":
            res = ev.get("result") or {}
            self.show_candidates(res.get("candidates") or [], " · ".join(res.get("blocked") or []))
        else:
            self.show_candidates([], (ev.get("error") or {}).get("message") or "찾지 못했어요.")

    def _take(self):
        x = self.current()
        if x:
            self.choice = {"path": self.rec["path"], "site": x["site"], "id": x["id"]}
            self.accept()

    def _image(self):
        f, _ = QFileDialog.getOpenFileName(self, "표지로 쓸 그림 고르기", "", "그림 (*.jpg *.jpeg *.png *.webp *.gif)")
        if f:
            self.choice = {"path": self.rec["path"], "image": f}
            self.accept()


def _log_html(d: dict, path: str) -> str:
    """언제, 어디에 무엇이라고 물어봤는지 (1.7.0)."""
    log = gameinfo.log_of(d, path)
    if not log["when"]:
        return ""
    asked = " · ".join(html.escape(a) for a in log["asked"]) or "물어본 말은 1.7.0부터 적어요"
    return (f"<p style='color:#57606a'>찾은 기록: {log['when'].replace('T', ' ')[:16]}<br>{asked}</p>")


def number_of(info: dict) -> str:
    """보여 줄 작품 번호: RJ… / Steam 번호 / VNDB 번호."""
    if info.get("site") == "own":
        return ""
    return info["id"] if info.get("site") == "dlsite" else f"{info.get('site_name', '')} {info.get('id', '')}".strip()


def info_html(g_path: str, rec: dict) -> str:
    """오른쪽 패널의 작품 정보 (표지·제목·만든 곳·장르…와 링크)."""
    e = html.escape
    d = gameinfo.load()
    info, st = gameinfo.view(d, g_path), gameinfo.state(d, g_path)
    if info is None:
        if not d["options"]["on"]:
            return ("<h4>작품 정보</h4><p style='color:#57606a'>인터넷에서 원래 제목·만든 곳·표지를 찾아올 수 있어요. "
                    "<a href='info:setup'>켜기…</a></p>")
        n = len(d["tries"].get(gameinfo.key_of(g_path), {}).get("candidates", []))
        text = {"pick": f"비슷한 작품이 {n}개 있어요.", "none": "작품을 찾지 못했어요.", "": "아직 안 찾아봤어요."}[st]
        web = " · ".join(f"<a href='web:{w['lang']}'>{w['label']}</a>" for w in gameinfo.web_searches(rec))
        return (f"<h4>작품 정보</h4><p>{text} <a href='info:find'>찾기</a> · <a href='info:pick'>직접 고르기…</a><br>"
                f"<span style='color:#57606a'>브라우저로 검색: {web}</span></p>" + _log_html(d, g_path))
    parts = ["<h4>작품 정보</h4>"]
    if info["cover"]:
        parts.append(f"<p><img src='{e(QUrl.fromLocalFile(info['cover']).toString())}' width='220'></p>")
    rows = [("원래 제목", info["title"]), ("만든 곳", info["maker"]), ("장르", " · ".join(info["genres"][:8])),
            ("나온 날", info["date"]), ("나이", AGE_TEXT.get(info["age"], "")),
            ("찾은 곳", f"{info['site_name']} · {SURE_TEXT.get(info['sure'], '')}")]
    parts.append("<table cellspacing='0' cellpadding='2'>" + "".join(
        f"<tr><td style='color:#57606a;padding-right:10px' valign='top'>{e(k)}</td><td>{e(v)}</td></tr>"
        for k, v in rows if v))
    # 1.7.0: 나중에 직접 찾아볼 수 있게 번호와 주소를 글자로도 보여 주고, 복사도 된다
    for k, v, href in (("작품 번호", number_of(info), ""), ("작품 주소", info["url"], f"page:{info['url']}")):
        if v:
            shown = f"<a href='{e(href)}'>{e(v)}</a>" if href else e(v)
            raw = info["id"] if k == "작품 번호" else v
            parts.append(f"<tr><td style='color:#57606a;padding-right:10px' valign='top'>{k}</td>"
                         f"<td>{shown} <a href='copy:{e(raw)}'>복사</a></td></tr>")
    parts.append("</table>")
    links = [f"<a href='page:{e(info['url'])}'>작품 페이지</a>"] if info["url"] else []
    if info["sure"] == gameinfo.MAYBE:
        links.append("<a href='info:ok'>맞아요</a>")
    links += ["<a href='info:clear'>아니에요</a>", "<a href='info:pick'>다른 작품 고르기…</a>"]
    return "".join(parts) + "<p>" + " · ".join(links) + "</p>" + _log_html(d, g_path)


class GameInfoMixin:
    """GamesTab 에 붙는 부분. self.s, self.result, self.status, self._refresh_views 를 쓴다."""

    INFO_COLS = ("만든 곳", "장르", "나온 날", "작품 번호", "작품 정보")
    STATE_TEXT = {"found": "찾음", "maybe": "제목으로 찾음 (확인)", "pick": "후보만 있음", "none": "못 찾음", "": "아직 안 찾아봄"}
    FILTERS = (("모두 보기", None), ("제목으로 찾음 — 맞는지 확인", ("maybe",)), ("작품 정보가 없는 게임만", ("pick", "none", "")),
               ("작품 정보가 있는 게임만", ("found", "maybe")))

    def _init_info(self):
        self._info_job: str | None = None
        self._info_shown = None
        self._info_done = None  # 끝나면 부를 함수 (끝 알림 ev)
        self.btn_info = QPushButton("정보 찾기")
        self.btn_info.setToolTip("인터넷(DLsite·Steam·VNDB)에서 원래 제목·만든 곳·장르·표지를 찾아요.\n"
                                 "켜기 전에는 아무것도 묻지 않아요. 한 번 찾은 것은 다시 묻지 않아요.")
        self.btn_info.clicked.connect(self.find_info)
        self.btn_info_opt = QPushButton("⚙")
        self.btn_info_opt.setFixedWidth(30)
        self.btn_info_opt.setToolTip("정보 찾기 켜고 끄기 · 표지 · 성인 작품")
        self.btn_info_opt.clicked.connect(self.setup_info)
        self.info_filter = QComboBox()  # 1.7.0: 작품 정보 상태로 골라 보기
        self.info_filter.addItems([t for t, _s in self.FILTERS])
        self.info_filter.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.info_filter.setToolTip("작품 정보를 찾았는지로 게임 목록을 골라 봐요.")
        self.info_filter.currentIndexChanged.connect(lambda _i: self._apply_find())

    # ---------- 주문 ----------
    def start_info(self, cmd: str, args: dict, done) -> bool:
        from bangju.engine import MenuError, counter, menu

        if self._info_job:
            return False
        item = menu.items()[cmd]
        try:
            job = counter.instance().jobs.start(item, item.pre(args) if item.pre else args)
        except MenuError as e:
            self.status.setText(e.message)
            return False
        self._info_job, self._info_done = job.id, done
        self._sync_info_button()
        return True

    def _on_info_event(self, ev: dict):
        if not self._info_job or ev.get("job") != self._info_job:
            return
        if ev.get("event") == "job.progress":
            if ev.get("text"):
                self.status.setText(ev["text"])
            return
        if ev.get("event") in ("job.done", "job.failed"):
            done, self._info_job, self._info_done = self._info_done, None, None
            self._sync_info_button()
            if done:
                done(ev)

    def _sync_info_button(self):
        self.btn_info.setText("그만 찾기" if self._info_job else "정보 찾기")

    # ---------- 버튼 ----------
    def setup_info(self) -> bool:
        """켜고 끄기. 켜져 있으면 True."""
        from bangju.engine import counter

        opt = gameinfo.options()
        dlg = SetupDialog(opt, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return opt["on"]
        v = dlg.values()
        gameinfo.set_options(**v)
        counter.instance().notify_changed_later("games")
        self._info_changed()
        if v["folder"] != bool(opt.get("folder")) and (opt["on"] or not v["folder"]):
            # 1.7.0: 폴더 그림을 켜거나 끔 (처음 켤 때는 정보 찾기가 끝나면서 같이 바꾼다)
            self.start_info("games.icons.sync", {"on": v["folder"]}, self._on_icons)
        return v["on"]

    def _on_icons(self, ev: dict):
        if ev.get("event") == "job.failed":
            self.status.setText((ev.get("error") or {}).get("message") or "폴더 그림을 바꾸지 못했어요.")
        else:
            self.status.setText(icons_summary(ev.get("result") or {}))

    def find_info(self, paths: list[str] | None = None):
        from bangju.engine import MenuError, counter

        if self._info_job:
            try:
                counter.instance().jobs.cancel(self._info_job)
            except MenuError:
                pass
            return
        if not gameinfo.options()["on"] and not self.setup_info():
            return
        args = {}
        if isinstance(paths, list):
            args = {"paths": paths}
        else:
            c = self.info_counts()
            if not c[""] and (c["pick"] or c["none"]):
                if QMessageBox.question(self, "정보 찾기", f"새로 찾을 게임은 없어요. 전에 못 찾은 {c['pick'] + c['none']:,}개를 "
                                        "다시 찾아볼까요?") != QMessageBox.StandardButton.Yes:
                    return
                args = {"again": True}
        if self.start_info("games.info.find", args, self._on_info_found):
            self.status.setText("인터넷에서 게임 정보를 찾는 중…")

    def info_counts(self) -> dict[str, int]:
        d = gameinfo.load()
        out = {"found": 0, "maybe": 0, "pick": 0, "none": 0, "": 0}
        for g in self.result.lib.games if self.result else []:
            out[gameinfo.state(d, g.path)] += 1
        return out

    def _on_info_found(self, ev: dict):
        self._info_changed()
        if ev.get("event") == "job.failed":
            err = ev.get("error") or {}
            self.status.setText("그만뒀어요. 그때까지 찾은 것은 남아 있어요." if err.get("code") == "cancelled"
                                else (err.get("message") or "찾지 못했어요."))
            return
        self.status.setText(summary(ev.get("result") or {}))

    def _info_changed(self):
        """작품 정보가 바뀌었다: 목록 칸과 오른쪽 패널을 다시 그린다 (고른 줄은 그대로)."""
        it = self.game_list.currentItem()
        cur = it.data(0, ROLE) if it else None
        d = gameinfo.load()
        self.game_list.setSortingEnabled(False)  # 칸을 바꾸는 동안 줄이 자리를 옮기면 빠뜨리는 줄이 생긴다
        for i in range(self.game_list.topLevelItemCount()):
            self._info_cells(self.game_list.topLevelItem(i), d)
        self.game_list.setSortingEnabled(True)
        self.fill_info_filter()
        self._apply_find()
        if cur is not None and self.result:
            now = (cur.path, d["options"]["on"], repr(gameinfo.view(d, cur.path)), gameinfo.state(d, cur.path))
            if now != self._info_shown:  # 이 게임의 정보가 그대로면 패널을 다시 그리지 않는다 (읽던 자리가 튀지 않게)
                self._info_shown = now
                self.gameSelected.emit(cur, self.result)

    def _info_cells(self, it, d: dict):
        g = it.data(0, ROLE)
        info = gameinfo.view(d, g.path) or {}
        for k, v in enumerate((info.get("maker", ""), " · ".join(info.get("genres", [])[:4]), info.get("date", ""),
                               number_of(info) if info else gameinfo.code_of(self.rec_of(g, d)),
                               self.STATE_TEXT[gameinfo.state(d, g.path)])):
            it.setText(6 + k, v)
        t = info.get("title", "")
        it.setToolTip(0, g.path + (f"\n원래 제목: {t}" if t else ""))

    # ---------- 오른쪽 패널의 링크 ----------
    def info_hidden(self, it, d: dict) -> bool:
        """'작품 정보' 고르기에 안 맞는 줄인지."""
        want = self.FILTERS[self.info_filter.currentIndex()][1]
        return want is not None and gameinfo.state(d, it.data(0, ROLE).path) not in want

    def fill_info_filter(self):
        """고르기 글에 개수를 붙인다."""
        c = self.info_counts()
        for i, (text, want) in enumerate(self.FILTERS):
            n = sum(c.values()) if want is None else sum(c[s] for s in want)
            self.info_filter.setItemText(i, f"{text} ({n:,})")

    def rec_of(self, g, d: dict | None = None) -> dict:
        d = d or gameinfo.load()
        return {"path": g.path, "name": g.name, "folder": g.folder_name, "exe": g.exe or "", "steam_appid": g.steam_appid or "",
                "candidates": d["tries"].get(gameinfo.key_of(g.path), {}).get("candidates", [])}

    def info_action(self, what: str, g):
        if what == "setup":
            self.setup_info()
        elif what == "find":
            self.find_info([g.path])
        elif what == "pick":
            self.pick_info(g)
        elif what in ("ok", "clear"):
            self.start_info("games.info.set", {"path": g.path, what: True}, lambda _ev: self._info_changed())

    def pick_info(self, g):
        if not gameinfo.options()["on"] and not self.setup_info():
            return
        dlg = PickDialog(self, self.rec_of(g), self)
        if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.choice:
            return
        if "image" in dlg.choice:
            try:
                gameinfo.set_own_cover(g.path, dlg.choice["image"])
            except (ValueError, OSError) as e:
                QMessageBox.warning(self, "표지", str(e))
                return
            from bangju.engine import counter

            counter.instance().notify_changed_later("games")
            self._info_changed()
            return

        def done(ev):
            self._info_changed()
            err = ev.get("error") or {}
            self.status.setText(err.get("message") or f"'{g.name}'의 작품을 정했어요.")

        self.start_info("games.info.set", dlg.choice, done)


def icons_summary(r: dict) -> str:
    """폴더 그림 바꾸기 결과 한 줄 (1.7.0)."""
    if not r.get("on"):
        text = f"폴더 그림 {r.get('reverted', 0):,}개를 원래대로 돌려놨어요."
    else:
        text = f"탐색기 폴더 그림을 {r.get('changed', 0):,}개 바꿨어요."
        if r.get("own"):
            text += f" 이미 다른 그림을 정해 둔 폴더 {len(r['own']):,}개는 그대로 뒀어요."
    if r.get("failed"):
        text += f" 못 바꾼 폴더 {len(r['failed']):,}개: {r['failed'][0]['why']}"
    return text + (" (중간에 멈췄어요)" if r.get("cancelled") else "")


def summary(r: dict) -> str:
    """정보 찾기 결과 한 줄. 자세한 것은 목록의 '작품 정보' 칸과 고르기에서 본다."""
    parts = []
    for k, text in (("found", "번호로 찾음"), ("maybe", "제목으로 찾음(맞는지 봐 주세요)"), ("pick", "후보만 있음"), ("none", "못 찾음"),
                    ("adult", "성인 작품이라 건너뜀(⚙에서 켤 수 있어요)"), ("later", "다음에 다시")):
        if r.get(k):
            parts.append(f"{text} {r[k]:,}개")
    text = "정보 찾기 끝: " + (" · ".join(parts) if parts else "새로 찾을 게임이 없어요")
    if r.get("covers"):
        text += f" · 표지 {r['covers']:,}장"
    if parts:
        text += " — 아래 목록 위의 '모두 보기'에서 골라 볼 수 있어요"
    if (r.get("icons") or {}).get("changed"):
        text += f" · 폴더 그림 {r['icons']['changed']:,}개"
    if r.get("blocked"):
        text += " · " + " · ".join(r["blocked"])
    return text


def open_link(t: str, rec: dict) -> bool:
    """패널의 'page:'·'web:' 링크를 기본 브라우저로 연다. 'copy:'는 복사."""
    if t.startswith("copy:"):
        QApplication.clipboard().setText(QUrl.fromPercentEncoding(t[5:].encode("utf-8")))
        return True
    if t.startswith("page:https://"):
        QDesktopServices.openUrl(QUrl(t[5:]))
        return True
    if t.startswith("web:"):
        for w in gameinfo.web_searches(rec):
            if w["lang"] == t[4:]:
                QDesktopServices.openUrl(QUrl(w["url"]))
        return True
    return False
