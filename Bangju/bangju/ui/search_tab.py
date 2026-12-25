"""파일 찾기 화면: Everything에 물어서 드라이브 전체에서 이름으로 바로 찾기.

Everything은 드라이브 색인을 늘 최신으로 들고 있는 상주 프로그램이라, 꺼져 있으면 찾을 수 없다.
그래서 [파일 찾기]를 열 때 설치된 Everything을 조용히(트레이로) 켜고, 방주가 켠 것이면 닫을 때 같이 끈다
(설정 → 탐색기 연동). Everything이 없으면 고른 폴더를 직접 훑어서 찾는다(느림).
찾은 파일은 열기·폴더에서 보기·경로 복사·[이름 바꾸기]·[파일 변환]으로 보내기·지우기(보관함)를 할 수 있다.
"""

from __future__ import annotations

import os

from PySide6.QtCore import QEvent, QObject, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton,
    QStackedWidget, QToolButton, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from bangju.core import archive_view, everything, fmt, winfs
from bangju.settings import Settings
from bangju.ui import util
from bangju.ui.search_archive import (  # 1.1.6에서 나눈 압축 보기 (줄에 붙이는 값도 거기 것을 쓴다)
    ARC_ROLE, DIR_ROLE, INNER_ROLE, LOADED_ROLE, MAX_CHILDREN, MAX_RESULTS, MEMBER_ROLE, PATH_ROLE, PW_ROLE,
    ArchiveMixin,
)

KINDS = [("", "전체"), ("file", "파일만"), ("folder", "폴더만"), ("video", "영상"), ("pic", "사진·그림"),
         ("audio", "음악·소리"), ("doc", "문서"), ("zip", "압축파일"), ("exe", "프로그램")]  # core/everything.FIND_KINDS


class HealthThread(QThread):
    """Everything이 드라이브 목록을 갖고 있는지(전체 개수), 관리자 권한으로 도는지, 서비스가 있는지 한 번 본다."""
    counted = Signal(int, object)  # 전체 개수(모르면 -1), 그 밖의 상태 dict

    def run(self):
        total = -1
        for _ in range(4):
            try:
                total = everything.query("", 1, timeout=4).total
            except Exception:  # noqa: BLE001
                total = -1
            if total > 0 or self.isInterruptionRequested():
                break
            self.msleep(2000)
        extra = {}
        try:
            extra = {"admin": everything.is_admin(), "service": everything.service_state()}
        except Exception:  # noqa: BLE001
            pass
        self.counted.emit(total, extra)


class SearchThread(QThread):
    answered = Signal(int, object, str)  # 번호, Answer, 오류

    def __init__(self, seq: int, text: str, flags: int, folder: str = "", recursive: bool = True):
        super().__init__()
        self.seq, self.text, self.flags, self.folder = seq, text, flags, folder
        self.recursive = recursive

    def run(self):
        try:
            if self.folder:
                ans = everything.walk_search(self.folder, self.text, MAX_RESULTS, self.isInterruptionRequested,
                                             self.recursive)
            else:
                ans = everything.query(self.text, MAX_RESULTS, self.flags)
            self.answered.emit(self.seq, ans, "")
        except everything.EverythingError as e:
            self.answered.emit(self.seq, None, str(e))
        except Exception as e:  # noqa: BLE001
            self.answered.emit(self.seq, None, f"찾는 중 오류가 났어요: {e}")


class _NavMouse(QObject):
    """마우스 옆의 뒤로·앞으로 버튼 (1.1.4)."""

    def __init__(self, tab):
        super().__init__(tab)
        self.tab = tab

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonDblClick):
            b = ev.button()
            if b in (Qt.MouseButton.BackButton, Qt.MouseButton.ForwardButton):
                if t == QEvent.Type.MouseButtonPress:
                    (self.tab.go_back if b == Qt.MouseButton.BackButton else self.tab.go_forward)()
                return True
        return False


class SearchTab(ArchiveMixin, QWidget):
    send_to = Signal(str, list)  # ('rename' | 'convert', 경로들)

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.s = settings
        self._seq = 0
        self._threads: list[SearchThread] = []
        self._hold_job: str | None = None  # 1.12.0: 이 창에서 시킨 '지우기(보관함으로)'
        self._asking = False
        self._watching = False
        self._wait_tries = 0
        self._health: HealthThread | None = None
        self._health_total: int | None = None
        self._wait_timer = QTimer(self)
        self._wait_timer.setInterval(500)
        self._wait_timer.timeout.connect(self._wait_engine)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._search)

        lay = QVBoxLayout(self)
        row = QHBoxLayout()
        # 1.1.4: 뒤로·앞으로 (마우스 옆 버튼, Alt+←/→도) — 찾을 곳을 옮겨 다닌 기록
        self._hist: list[tuple[str, str | None]] = [("", None)]
        self.scope_inner: str | None = None
        self._hist_i = 0
        self.btn_back = QToolButton()
        self.btn_back.setText("◀")
        self.btn_back.setToolTip("뒤로 (마우스 뒤로 버튼 · Alt+←)")
        self.btn_back.clicked.connect(self.go_back)
        self.btn_fwd = QToolButton()
        self.btn_fwd.setText("▶")
        self.btn_fwd.setToolTip("앞으로 (마우스 앞으로 버튼 · Alt+→)")
        self.btn_fwd.clicked.connect(self.go_forward)
        row.addWidget(self.btn_back)
        row.addWidget(self.btn_fwd)
        self.box = QLineEdit()
        self.box.setPlaceholderText("찾을 이름 (예: 제주 *.mp4   ·   ext:jpg;png   ·   size:>1gb   ·   dm:thisweek)")
        self.box.setClearButtonEnabled(True)
        f = self.box.font()
        f.setPointSizeF(f.pointSizeF() * 1.15)
        self.box.setFont(f)
        self.box.textChanged.connect(lambda _t: self._timer.start())
        self.box.returnPressed.connect(self._search)
        row.addWidget(self.box, 1)
        self.kind = QComboBox()
        for key, label in KINDS:
            self.kind.addItem(label, key)
        self.kind.currentIndexChanged.connect(self._search)
        row.addWidget(self.kind)
        lay.addLayout(row)
        row = util.Responsive(spacing=10)  # 1.1.2: 좁으면 체크 상자 아래로 엔진 안내
        self.match_case = QCheckBox("대소문자 구별")
        self.match_path = QCheckBox("경로까지 보기")
        self.match_path.setToolTip("폴더 이름에 든 글자로도 찾아요 (예: '여행 jpg'로 여행 폴더 안의 jpg)")
        self.regex = QCheckBox("정규식")
        for c in (self.match_case, self.match_path, self.regex):
            c.toggled.connect(self._search)
        row.add(util.flow(self.match_case, self.match_path, self.regex, spacing=10))
        self.engine = QLabel("")
        self.engine.setStyleSheet("color:#57606a")
        row.add(util.fluid(self.engine), 1)  # 1.1.1: 글이 길어도 화면 폭을 넓히지 않게
        lay.addWidget(row)

        # Everything이 없을 때
        self.offline = QWidget()
        ol = QHBoxLayout(self.offline)
        ol.setContentsMargins(0, 0, 0, 0)
        self.offline_text = QLabel("")
        self.offline_text.setWordWrap(True)
        self.offline_text.setStyleSheet("color:#9a6700")
        ol.addWidget(self.offline_text, 1)
        self.btn_start_ev = QPushButton("Everything 켜기")
        self.btn_start_ev.clicked.connect(lambda: self._start_everything())
        ol.addWidget(self.btn_start_ev)
        self.folder = QLineEdit()
        self.folder.setPlaceholderText("직접 검색할 폴더")
        self.folder.setMaximumWidth(260)
        ol.addWidget(self.folder)
        pick = QPushButton("폴더 고르기…")
        pick.clicked.connect(self._pick_folder)
        ol.addWidget(pick)
        lay.addWidget(self.offline)
        # 끌어다 놓은 폴더 안에서만 찾기
        self.scope = ""
        self.scope_row = QWidget()
        srow = QHBoxLayout(self.scope_row)
        srow.setContentsMargins(0, 0, 0, 0)
        self.scope_label = QLabel("")
        self.scope_label.setStyleSheet("color:#0969da")
        srow.addWidget(self.scope_label)
        self.scope_deep = QCheckBox("하위 폴더까지")
        self.scope_deep.setChecked(self.s.search_deep)  # 1.1.5: 사용자가 정한 대로 (뒤로 가도 그대로)
        self.scope_deep.setToolTip("끄면 이 폴더 바로 안에 있는 것만 보여요")
        self.scope_deep.toggled.connect(self._on_deep)
        srow.addWidget(self.scope_deep)
        self.btn_up = QPushButton("⬆ 위 폴더")
        self.btn_up.setToolTip("검색 위치를 한 단계 위 폴더로 바꿔요")
        self.btn_up.clicked.connect(self._scope_up)
        srow.addWidget(self.btn_up)
        b = QPushButton("✕ 드라이브 전체에서 찾기")
        b.setToolTip("다시 드라이브 전체에서 찾아요")
        b.clicked.connect(lambda: self.set_scope(""))
        srow.addWidget(b)
        srow.addStretch(1)
        self.scope_row.setVisible(False)
        lay.addWidget(self.scope_row)
        self.ev_warn = QLabel("")
        self.ev_warn.setWordWrap(True)
        self.ev_warn.setTextFormat(Qt.TextFormat.RichText)
        self.ev_warn.setStyleSheet("color:#9a6700; background:#fff8c5; padding:6px; border-radius:4px")
        self.ev_warn.setVisible(False)
        lay.addWidget(self.ev_warn)

        from bangju.ui.dnd import FileDragTree

        self.tree = FileDragTree(PATH_ROLE)  # 찾은 파일을 탐색기·다른 프로그램으로 끌어낼 수 있다 (복사로만)
        self.tree.setHeaderLabels(["이름", "폴더", "크기", "수정한 날짜"])
        self.tree.setRootIsDecorated(True)  # 1.1.3: 폴더 줄은 펼쳐서 안을 본다 (용량 보기처럼)
        util.drag_select(self.tree)  # 이름을 끌면 파일 끌어내기, 다른 곳을 끌면 여러 줄 고르기 (FileDragTree)
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)
        self.sorter = util.setup_tree(self.tree, {0: 300, 1: 420, 2: 90}, first_desc={2, 3})
        self.tree.itemDoubleClicked.connect(self._on_double)
        self.tree.itemExpanded.connect(self._load_children)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        # 1.1: 큰 아이콘으로 보기
        from bangju.ui import thumbs
        from bangju.ui.gallery import GalleryView, ViewSwitch

        self.thumb_service = thumbs.ThumbnailService(self)
        self.gallery = GalleryView(self.tree, self.thumb_service, self._gallery_info, self._gallery_label)
        self.gallery.activated.connect(self._on_gallery_open)
        self.gallery.menuRequested.connect(self._menu_for)
        self.views = QStackedWidget()
        self.views.addWidget(self.tree)
        self.views.addWidget(self.gallery)
        util.delete_key((self.tree, self.gallery), self._delete_pressed, util.FILES_TIP)  # 1.6.0
        lay.addWidget(self.views, 1)

        row = util.Responsive(spacing=6)  # 1.1.2: 좁으면 상태 글 아래로 버튼 줄
        self.status = QLabel("")
        row.add(util.fluid(self.status), 1)
        self.view_mode = ViewSwitch(self.s, "search")
        self.view_mode.changed.connect(self._set_view)
        self._set_view(self.view_mode.mode())
        btns = [self.view_mode]
        for text, slot in (("폴더에서 보기", lambda: self._reveal(self._selected()[:1])),
                           ("이름 바꾸기로 보내기", lambda: self._send("rename")),
                           ("파일 변환으로 보내기", lambda: self._send("convert"))):
            b = QPushButton(text)
            b.clicked.connect(slot)
            btns.append(b)
        row.add(util.flow(*btns))
        lay.addWidget(row)
        sc = QShortcut(QKeySequence("Ctrl+L"), self)
        sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        sc.activated.connect(lambda: (self.box.setFocus(), self.box.selectAll()))
        # 1.1.4: 뒤로·앞으로 — Alt+←/→, 키보드·마우스의 '뒤로/앞으로' 키, 마우스 옆 버튼(아래 _NavMouse)
        for seq, fn in (("Alt+Left", self.go_back), ("Alt+Right", self.go_forward),
                        (QKeySequence(Qt.Key.Key_Back), self.go_back), (QKeySequence(Qt.Key.Key_Forward), self.go_forward)):
            sc = QShortcut(QKeySequence(seq) if isinstance(seq, str) else seq, self)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)
        self._nav_mouse = _NavMouse(self)
        for w in (self, self.tree.viewport(), self.gallery.viewport()):
            w.installEventFilter(self._nav_mouse)
        self._init_archive()  # 압축파일 안 보기 (search_archive.py)
        self._sync_nav()
        self.refresh_engine()

    # ---------- Everything ----------
    def refresh_engine(self):
        running = everything.is_running()
        if running:
            v = everything.version()
            n = f" · {self._health_total:,}개" if self._health_total and self._health_total > 0 else ""
            self.engine.setText((f"Everything {v} 색인으로 찾아요" if v else "Everything 색인으로 찾아요") + n)
            self.offline.setVisible(False)
            if self._health_total is None and (self._health is None or not self._health.isRunning()):
                self._health = HealthThread()
                self._health.counted.connect(self._on_health)
                self._health.start()
        elif self._wait_timer.isActive():
            self.engine.setText("Everything 켜는 중…")
            self.offline.setVisible(True)
        else:
            self.engine.setText("")
            exe = everything.find_exe()
            if os.name != "nt":
                self.offline_text.setText("Everything은 윈도우에서만 돼요. 오른쪽에서 폴더를 선택하면 그 폴더 안을 검색해요.")
            elif exe:
                self.offline_text.setText("Everything이 꺼져 있어요. [Everything 켜기]를 누르면 드라이브 전체에서 바로 찾을 수 있어요"
                                          "(설정 → 탐색기 연동에서 '조용히 켜기'를 체크하면 다음부터 자동으로 켜요). "
                                          "아니면 폴더를 선택해서 그 안만 검색할 수도 있어요(조금 느려요).")
            else:
                self.offline_text.setText("Everything을 찾지 못했어요. voidtools.com에서 설치하면 드라이브 전체에서 바로 찾을 수 있어요. "
                                          "없어도 폴더를 선택하면 그 안은 검색할 수 있어요(조금 느려요).")
            self.btn_start_ev.setVisible(bool(exe))
            self.offline.setVisible(True)
        return running

    def _on_health(self, total: int, extra=None):
        extra = extra or {}
        self._health_total = total if total >= 0 else None
        if total != 0 and extra.get("admin") and extra.get("service") != "running":
            self.ev_warn.setText(
                "<b>Everything이 관리자 권한으로 돌고 있어요.</b> 이대로면 윈도우 확인 창(사용자 계정 컨트롤)을 기본값으로 "
                "두었을 때 Everything을 켤 때마다 확인 창이 떠요. <b>설정 → 탐색기 연동 → [Everything 상태 확인]</b>에서 "
                "확인 창 없이 쓰는 법을 볼 수 있어요.")
            self.ev_warn.setVisible(True)
        elif total == 0:
            # 켜져 있는데 목록이 비었다: 보통 '관리자로 실행'을 끄고 'Everything 서비스'를 안 켠 경우
            self.ev_warn.setText(
                "<b>Everything이 켜져 있지만 드라이브 목록이 비어 있어요.</b> 확인 창(관리자 권한)을 끄려고 "
                "'관리자로 실행'만 껐다면 이렇게 돼요. Everything에서 <b>도구(Tools) → 옵션(Options) → 일반(General)</b>으로 가서 "
                "<b>'Everything 서비스(Everything Service)'</b>를 체크하고 '관리자로 실행(Run as administrator)'은 끈 채로 "
                "[확인]을 누르세요. 서비스를 깔 때 확인 창이 한 번만 뜨고, 그 뒤로는 켜고 끌 때 안 떠요.")
            self.ev_warn.setVisible(True)
        else:
            self.ev_warn.setVisible(False)
        if everything.is_running():
            self.refresh_engine()

    def ensure_engine(self):
        """[파일 찾기]를 열 때: Everything이 꺼져 있으면 (설정에 따라) 조용히 켠다."""
        if self.refresh_engine() or self._wait_timer.isActive():
            return
        if self.s.everything_auto and everything.find_exe():
            self._start_everything(auto=True)

    def _start_everything(self, auto: bool = False):
        exe = everything.find_exe()
        if not exe or self._wait_timer.isActive():
            return
        if not everything.start_ours(exe):
            if not auto:
                QMessageBox.warning(self, "Everything", "Everything을 켜지 못했어요.")
            return
        self.offline_text.setText("Everything을 켜는 중이에요… (방주가 켠 것은 닫을 때 같이 꺼요)")
        self.btn_start_ev.setVisible(False)
        self.engine.setText("Everything 켜는 중…")
        self._wait_tries = 0
        self._wait_timer.start()

    def _wait_engine(self):
        self._wait_tries += 1
        if everything.is_running():
            self._wait_timer.stop()
            self.refresh_engine()
            if self.box.text().strip():
                self._search()
        elif self._wait_tries > 30:  # 15초
            self._wait_timer.stop()
            everything.forget_ours()
            self.refresh_engine()
            self.offline_text.setText("Everything이 켜지지 않았어요. 관리자 권한을 묻는 창이 떠 있으면 허락해 주세요. "
                                      "아니면 폴더를 선택해서 그 안만 검색할 수도 있어요(조금 느려요).")

    def shutdown(self):
        """앱을 닫을 때: 찾기를 멈추고, 방주가 켠 Everything이면 같이 끈다."""
        self._wait_timer.stop()
        if self._health and self._health.isRunning():
            self._health.requestInterruption()
            self._health.wait(3000)
        for t in list(self._threads):
            t.requestInterruption()
        for t in list(self._threads):
            t.wait(2000)
        from bangju.engine import counter

        c = counter.current()
        if self.s.everything_stop and not (c is not None and c.window is self.window() and c.will_stay()):
            everything.stop_ours()  # 1.12.0: 모아가 붙어 있으면 방주가 다 꺼질 때 (counter.quit_engine)
        self._archive_shutdown()  # 1.1.7: 압축에서 꺼낸 임시 사본 정리

    def _pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, "검색할 폴더 선택")
        if d:
            self.folder.setText(os.path.normpath(d))
            self._search()

    # ---------- 찾기 ----------
    def look(self, text: str, folder: str = ""):
        """1.12.0: 모아에서 찾던 그대로 이어서 본다."""
        self.box.blockSignals(True)
        self.box.setText(text)
        self.box.blockSignals(False)
        self.set_scope(folder)
        self.box.setFocus()

    def _search(self, *_):
        text = self.box.text().strip()
        self._seq += 1
        if self.scope and getattr(self, "scope_inner", None) is not None:
            self._show_archive_scope()  # 1.1.5: 압축파일 안
            return
        if not text and not self.scope:
            self.tree.clear()
            self._sync_gallery()
            self.status.setText("")
            return
        deep = self.scope_deep.isChecked()
        running = self.refresh_engine()
        folder, flags = "", 0
        if not running and not self.folder.text().strip():
            if not self._wait_timer.isActive() and self.s.everything_auto and everything.find_exe():
                self._start_everything(auto=True)
            if self._wait_timer.isActive():
                self.status.setText("Everything을 켜는 중이에요. 켜지면 바로 찾아요.")
                return
        if not running:
            folder = self.folder.text().strip()
            if not folder or not os.path.isdir(folder):
                self.status.setText("Everything이 꺼져 있어요. 켜거나, 검색할 폴더를 선택해 주세요.")
                return
            q = text  # 직접 훑을 때는 종류 고르기를 쓰지 않는다
            if self.scope and os.path.normcase(os.path.normpath(folder)) != os.path.normcase(self.scope):
                deep = True  # 다른 폴더를 직접 고르면 그 폴더 전체
        else:
            q, flags = everything.build_search(
                text, self.kind.currentData() or "", self.scope, deep, case=self.match_case.isChecked(),
                path=self.match_path.isChecked(), regex=self.regex.isChecked())
        for t in self._threads:
            t.requestInterruption()
        t = SearchThread(self._seq, q, flags, folder, deep)
        t.answered.connect(self._on_answer)
        t.finished.connect(lambda t=t: self._threads.remove(t) if t in self._threads else None)
        self._threads.append(t)
        self.status.setText("찾는 중…" if running else f"{folder} 안을 검색하는 중…")
        t.start()

    def _on_answer(self, seq: int, ans, err: str):
        if seq != self._seq:
            return  # 그사이에 새로 친 검색어가 있음
        if err:
            self.status.setText(err)
            if "켜져 있지 않아요" in err:
                self.refresh_engine()
            return
        self.tree.setUpdatesEnabled(False)
        self.tree.clear()
        items = []
        for h in ans.hits:
            it = util.SortItem()
            it.setText(0, h.name)
            it.setText(1, h.folder)
            it.setText(2, "" if h.is_folder or h.size is None else fmt.size(h.size))
            it.setText(3, fmt.when(h.mtime) if h.mtime else "")
            util.set_sort_keys(it, {2: -1 if h.size is None else h.size, 3: h.mtime or 0})
            it.setData(0, PATH_ROLE, h.path)
            it.setToolTip(0, h.path)
            if h.is_folder:
                self._mark_folder(it)
            elif archive_view.is_archive(h.path):
                self._mark_archive(it, h.path)
            items.append(it)
        self.tree.addTopLevelItems(items)
        self.sorter.apply()
        self.tree.setUpdatesEnabled(True)
        self._sync_gallery()
        shown = len(ans.hits)
        more = f" (앞의 {shown:,}개만 보여요)" if ans.total > shown else ""
        if self.scope and not self.box.text().strip():
            where = "안 전체" if self.scope_deep.isChecked() else "바로 안"
            self.status.setText(f"‘{os.path.basename(self.scope) or self.scope}’ {where} {ans.total:,}개{more} · "
                                f"{ans.seconds:.2f}초 · 위 칸에 단어를 치면 그 안에서 좁혀 찾아요")
        else:
            self.status.setText(f"{ans.total:,}개 찾음{more} · {ans.seconds:.2f}초")

    # ---------- 찾은 것으로 하기 ----------
    def _selected(self) -> list[str]:
        return [it.data(0, PATH_ROLE) for it in self.tree.selectedItems() if it.data(0, PATH_ROLE)]

    def _open(self, paths):
        for p in paths[:10]:
            if p and os.path.exists(p):
                util.open_path(p)

    def _reveal(self, paths):
        if paths and os.path.exists(paths[0]):
            util.reveal(paths[0])

    def _copy(self, paths):
        QGuiApplication.clipboard().setText("\n".join(paths))
        self.status.setText(f"경로 {len(paths):,}개를 복사했어요.")

    def _send(self, where: str):
        paths = self._selected()
        if not paths:
            QMessageBox.information(self, "파일 찾기", "목록에서 파일을 골라 주세요.")
            return
        self.send_to.emit(where, paths)

    def _delete_pressed(self):
        """Delete 키 (1.6.0): 고른 파일·폴더. 압축파일 안의 줄은 지우지 않는다."""
        paths = self._selected()
        if paths:
            self._delete(paths)
        elif self.tree.selectedItems():
            self.status.setText("압축파일 안의 파일은 여기서 지울 수 없어요.")

    def _delete(self, paths):
        paths = [p for p in paths if os.path.exists(winfs.long_path(p))]
        if not paths:
            return
        if self._asking or self._hold_job:
            return
        # 1.12.0: [용량 보기]의 '보관함으로'와 같은 확인 (윈도우·프로그램 폴더는 막고, 위험한 것은 따로 고른다)
        from bangju.engine import MenuError, counter, menu

        item = menu.items()["search.hold_check"]
        try:
            args = item.pre({"items": paths})
        except MenuError as e:
            QMessageBox.information(self, "지우기", e.message)
            return
        c = counter.instance()
        if not self._watching:
            self._watching = True
            c.jobs.event.connect(self._on_job_event)
        self._asking = True
        self.status.setText("옮겨도 되는지 확인하는 중…")
        c.jobs.quick(item, args, self._on_checked)

    def _on_checked(self, ok: bool, res):
        from bangju.engine import MenuError, counter, menu
        from bangju.ui.hold_dialog import HoldDialog

        self._asking = False
        self.status.setText("")
        if not ok:
            QMessageBox.information(self, "지우기", (res or {}).get("message") or "확인하지 못했어요.")
            return
        dlg = HoldDialog(res, self)
        if dlg.exec() != HoldDialog.DialogCode.Accepted:
            return
        chosen = dlg.chosen()
        item = menu.items()["search.hold"]
        try:
            job = counter.instance().jobs.start(item, item.pre({
                "items": [x["path"] for x in chosen], "confirmed": True,
                "danger": any(x["level"] == "danger" for x in chosen)}))
        except MenuError as e:
            QMessageBox.information(self, "지우기", e.message)
            return
        self._hold_job = job.id
        self.status.setText("보관함으로 옮기는 중…")

    def is_busy(self) -> bool:
        return bool(self._hold_job)

    def _on_job_event(self, ev: dict):
        if not self._hold_job or ev.get("job") != self._hold_job:
            return  # 모아가 시킨 것
        if ev.get("event") == "job.progress":
            self.status.setText(ev.get("text") or "보관함으로 옮기는 중…")
            return
        self._hold_job = None
        if ev.get("event") == "job.failed":
            self.status.setText("")
            QMessageBox.warning(self, "지우기", (ev.get("error") or {}).get("message") or "옮기지 못했어요.")
            return
        r = ev.get("result") or {}
        self._drop_rows(r.get("moved") or [])
        self.status.setText(f"{r.get('ok', 0):,}개를 지웠어요(보관함으로 옮김). [기록]에서 되돌릴 수 있어요.")
        bad = [*(r.get("failed") or []), *(r.get("skipped") or [])]
        if bad:
            QMessageBox.information(self, "지우기", f"옮기지 못한 것 {len(bad):,}개:\n" + "\n".join(
                f"• {x['path']}\n   {x['why']}" for x in bad[:10]) + (f"\n… 외 {len(bad) - 10:,}개" if len(bad) > 10 else ""))

    def _drop_rows(self, paths: list[str]):
        """옮긴 것의 줄을 목록에서 뺀다 (그 폴더 안에 있던 줄도)."""
        gone = {winfs.norm(p) for p in paths}
        from PySide6.QtWidgets import QTreeWidgetItemIterator

        drop = []
        itr = QTreeWidgetItemIterator(self.tree)
        while itr.value():
            it = itr.value()
            p = it.data(0, PATH_ROLE)
            if p and not os.path.exists(winfs.long_path(p)) and (
                    winfs.norm(p) in gone or any(winfs.is_under(p, g) for g in paths)):
                drop.append(it)
            itr += 1
        for it in reversed(drop):  # 안쪽 줄부터 (1.1.3: 펼친 폴더 안의 줄도)
            parent = it.parent()
            if parent is not None:
                parent.removeChild(it)
            else:
                self.tree.takeTopLevelItem(self.tree.indexOfTopLevelItem(it))
        self._sync_gallery()

    # ---------- 큰 아이콘 (1.1) ----------
    def _set_view(self, mode: str):
        if mode == "details":
            self.views.setCurrentWidget(self.tree)
            return
        self.gallery.set_mode(mode)
        self.gallery.sync()
        self.views.setCurrentWidget(self.gallery)

    def _sync_gallery(self):
        if self.views.currentWidget() is self.gallery:
            self.gallery.sync()

    def _gallery_info(self, item):
        from bangju.core import filetypes
        from bangju.ui import thumbs

        p = item.data(0, PATH_ROLE)
        arc = item.data(0, ARC_ROLE)
        if item.data(0, PW_ROLE):  # 1.1.6: '암호 넣기' 줄 → 압축파일 아이콘으로
            return item.data(0, PW_ROLE), "other", None
        if not p and arc is not None:  # 1.1.5: 압축 안의 줄
            if item.data(0, INNER_ROLE) is not None:
                return arc, "folder", None
            mem = item.data(0, MEMBER_ROLE)
            if not mem:
                return None
            raw, enc, size, mtime = mem[:4]
            locked = bool(mem[4]) if len(mem) > 4 else False
            kind = filetypes.kind_of(raw)
            if kind == "video" and size > thumbs.VIDEO_IN_ARCHIVE_LIMIT:
                kind = "other"
            key = thumbs.key_for(f"arc|{arc}|{raw}|{size}|{mtime}")
            return thumbs.archive_member_path(arc, enc, raw, locked), kind, key
        if not p:
            return None
        is_dir = bool(item.data(0, DIR_ROLE))
        return p, "folder" if is_dir else filetypes.kind_of(p), None

    def _gallery_label(self, item) -> str:
        return " · ".join(x for x in (item.text(2), item.text(3)[:10]) if x)

    # ---------- 폴더 안 보기 (1.1.3) ----------
    @staticmethod
    def _mark_folder(it):
        f = it.font(0)
        f.setBold(True)
        it.setFont(0, f)
        it.setData(0, DIR_ROLE, True)
        it.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)

    def _on_double(self, it, _col):
        # 폴더·압축파일·압축 안 폴더는 두 번 누르면 목록 안에서 펼친다 (Qt가 펼침 → _load_children).
        if it.data(0, PW_ROLE):
            self._ask_password(it.data(0, PW_ROLE))  # 1.1.6
            return
        if it.data(0, DIR_ROLE):
            return
        if it.data(0, ARC_ROLE) is not None:
            if it.data(0, MEMBER_ROLE):  # 1.1.5: 압축 안의 파일은 꺼내서 연다
                self._extract([it], open_after=True)
            return
        if not it.data(0, PATH_ROLE):
            return
        self._open([it.data(0, PATH_ROLE)])

    def _on_gallery_open(self, it):
        p = it.data(0, PATH_ROLE)
        arc = it.data(0, ARC_ROLE)
        if it.data(0, PW_ROLE):
            self._ask_password(it.data(0, PW_ROLE))  # 1.1.6
        elif it.data(0, DIR_ROLE) and p:
            self.browse(p)  # 큰 아이콘으로 볼 때는 그 폴더로 들어간다
        elif arc is not None and it.data(0, INNER_ROLE) is not None:
            self.browse_archive(arc, it.data(0, INNER_ROLE))  # 1.1.5: 압축파일·압축 안 폴더로 들어간다
        elif arc is not None and it.data(0, MEMBER_ROLE):
            self._extract([it], open_after=True)
        elif p:
            self._open([p])

    def browse(self, folder: str):
        """그 폴더 안을 보여 준다 (찾을 곳 = 그 폴더). '하위 폴더까지'는 사용자가 정한 대로 둔다 (1.1.5)."""
        self.box.blockSignals(True)
        self.box.clear()
        self.box.blockSignals(False)
        self.set_scope(folder)

    def browse_archive(self, arc: str, inner: str = ""):
        """압축파일 안을 폴더처럼 보여 준다 (풀지 않음, 1.1.5)."""
        self.box.blockSignals(True)
        self.box.clear()
        self.box.blockSignals(False)
        self.set_scope(arc, inner=inner)

    def _scope_up(self):
        if not self.scope:
            return
        if self.scope_inner is not None:  # 압축파일 안: 한 단계 위 → 맨 위면 압축파일이 있는 폴더로
            if self.scope_inner:
                self.set_scope(self.scope, inner=self.scope_inner.rpartition("/")[0])
            else:
                self.set_scope(os.path.dirname(self.scope))
            return
        parent = os.path.dirname(self.scope.rstrip("\\/")) or self.scope
        if parent and os.path.normcase(parent) != os.path.normcase(self.scope):
            self.set_scope(parent if not parent.endswith(":") else parent + "\\")

    def _load_children(self, item):
        if item.data(0, LOADED_ROLE):
            return
        if item.data(0, ARC_ROLE) is not None and item.data(0, INNER_ROLE) is not None:
            self._load_archive(item)
            return
        if not item.data(0, DIR_ROLE):
            return
        item.setData(0, LOADED_ROLE, True)
        folder = item.data(0, PATH_ROLE)
        kids, more, err = [], 0, ""
        try:
            with os.scandir(winfs.long_path(folder)) as it:
                entries = []
                for e in it:
                    entries.append(e)
                    if len(entries) > MAX_CHILDREN * 4:
                        break
        except OSError as e:
            entries, err = [], (e.strerror or str(e))

        def is_dir(e):
            try:
                return e.is_dir(follow_symlinks=False)
            except OSError:
                return False

        entries.sort(key=lambda e: (not is_dir(e), e.name.casefold()))
        if len(entries) > MAX_CHILDREN:
            more = len(entries) - MAX_CHILDREN
            entries = entries[:MAX_CHILDREN]
        for e in entries:
            d = is_dir(e)
            try:
                st = e.stat(follow_symlinks=False)
                size, mtime = (None if d else st.st_size), st.st_mtime
            except OSError:
                size, mtime = None, 0
            ch = util.SortItem()
            ch.setText(0, e.name)
            ch.setText(1, folder)
            ch.setText(2, "" if size is None else fmt.size(size))
            ch.setText(3, fmt.when(mtime) if mtime else "")
            util.set_sort_keys(ch, {2: -1 if size is None else size, 3: mtime or 0})
            path = os.path.join(folder, e.name)
            ch.setData(0, PATH_ROLE, path)
            ch.setToolTip(0, path)
            if d:
                self._mark_folder(ch)
            elif archive_view.is_archive(e.name):
                self._mark_archive(ch, path)
            kids.append(ch)
        note = ""
        if err:
            note = f"열 수 없어요 ({err})"
        elif not kids:
            note = "(비어 있어요)"
        elif more:
            note = f"… {more:,}개 더 있어요. 오른쪽 클릭 → '폴더 열기'를 누르면 다 볼 수 있어요"
        if note:
            kids.append(self._note_item(note, bool(err)))
        item.addChildren(kids)
        if not kids:
            item.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.DontShowIndicatorWhenChildless)

    # ---------- 뒤로·앞으로 (1.1.4) ----------
    def _record(self):
        entry = (self.scope, self.scope_inner)
        if self._hist and self._hist[self._hist_i] == entry:
            return
        del self._hist[self._hist_i + 1:]
        self._hist.append(entry)
        if len(self._hist) > 100:
            del self._hist[0]
        self._hist_i = len(self._hist) - 1
        self._sync_nav()

    def _sync_nav(self):
        self.btn_back.setEnabled(self._hist_i > 0)
        self.btn_fwd.setEnabled(self._hist_i < len(self._hist) - 1)

    def _go(self, i: int):
        # 1.1.5: '하위 폴더까지'는 사용자가 정한 대로 두고, 찾을 곳만 옮긴다
        if not 0 <= i < len(self._hist) or i == self._hist_i:
            return
        self._hist_i = i
        scope, inner = self._hist[i]
        self.set_scope(scope, record=False, inner=inner)
        self._sync_nav()

    def go_back(self):
        self._go(self._hist_i - 1)

    def go_forward(self):
        self._go(self._hist_i + 1)

    def _on_deep(self, on: bool):
        self.s.search_deep = on  # 1.1.5: 다음에 켤 때도
        self.s.save()
        self._search()

    def _menu(self, pos):
        item = self.tree.itemAt(pos)
        if item is not None:
            self._menu_for(item, self.tree.viewport().mapToGlobal(pos))

    def _menu_for(self, item, global_pos):
        if not item:
            return
        if not item.isSelected():
            self.tree.clearSelection()
            item.setSelected(True)
        if item.data(0, PW_ROLE):  # 1.1.6: '암호 넣기' 줄
            m = QMenu(self)
            m.addAction("🔒 암호 넣기…", lambda a=item.data(0, PW_ROLE): self._ask_password(a))
            m.exec(global_pos)
            return
        if item.data(0, ARC_ROLE) is not None and not item.data(0, PATH_ROLE):  # 압축 안의 줄
            arc = item.data(0, ARC_ROLE)
            sel = [it for it in self.tree.selectedItems() if it.data(0, MEMBER_ROLE)]
            m = QMenu(self)
            if item.data(0, MEMBER_ROLE):
                m.addAction("꺼내서 열기", lambda: self._extract(sel or [item], open_after=True))
                m.addAction(f"꺼내기… ({len(sel or [item]):,}개, 폴더 고르기)", lambda: self._extract_to(sel or [item]))
                m.addSeparator()
            elif item.data(0, INNER_ROLE) is not None:
                inner = item.data(0, INNER_ROLE)
                m.addAction("폴더 열기", lambda: self.browse_archive(arc, inner))
                m.addSeparator()
            self._archive_menu(m, arc)  # 1.1.6: 🔒 암호 넣기…
            m.addAction("압축파일을 폴더에서 보기", lambda: self._reveal([arc]))
            m.addAction("압축파일 열기", lambda: self._open([arc]))
            m.exec(global_pos)
            return
        paths = self._selected()
        m = QMenu(self)
        if item.data(0, DIR_ROLE) and item.data(0, PATH_ROLE):
            folder = item.data(0, PATH_ROLE)
            m.addAction("폴더 열기", lambda: self.browse(folder))
            m.addSeparator()
        elif item.data(0, ARC_ROLE) is not None and item.data(0, PATH_ROLE):
            arc = item.data(0, PATH_ROLE)
            m.addAction("압축파일 내용 보기", lambda: self.browse_archive(arc, ""))
            self._archive_menu(m, arc)  # 1.1.6: 🔒 암호 넣기…
            m.addSeparator()
        m.addAction("열기", lambda: self._open(paths))
        m.addAction("폴더에서 보기", lambda: self._reveal(paths))
        m.addAction("경로 복사", lambda: self._copy(paths))
        m.addSeparator()
        m.addAction("이름 바꾸기로 보내기", lambda: self.send_to.emit("rename", paths))
        m.addAction("파일 변환으로 보내기", lambda: self.send_to.emit("convert", paths))
        m.addSeparator()
        m.addAction("지우기 (보관함으로)…", lambda: self._delete(paths))
        m.exec(global_pos)

    def set_scope(self, folder: str, record: bool = True, inner: str | None = None):
        """끌어다 놓은 폴더 안에서만 찾는다. ''이면 드라이브 전체. record: 뒤로 가기 기록에 남김.
        inner가 None이 아니면 folder는 압축파일이고, 그 안의 inner 폴더('' = 맨 위)를 본다 (1.1.5)."""
        self.scope = os.path.normpath(folder) if folder else ""
        self.scope_inner = inner if self.scope else None
        if record:
            self._record()
        self.scope_row.setVisible(bool(self.scope))
        if self.scope_inner is not None:
            self.btn_up.setEnabled(True)
            shown = self.scope + (f" › {self.scope_inner}" if self.scope_inner else "") + "  (압축파일 안)"
        else:
            if self.scope:
                base = self.scope.rstrip("\\/")
                self.btn_up.setEnabled(bool(os.path.dirname(base)) and os.path.dirname(base) != base)
                self.folder.setText(self.scope)  # Everything이 꺼져 있으면 이 폴더를 직접 훑는다
            shown = self.scope
        self.scope_label.setText(f"검색 위치: {shown}" if self.scope else "")
        self._search()

    def find_name(self, name: str):
        """끌어다 놓은 파일 이름으로 찾는다."""
        self.box.setText(f'"{name}"')
        self.box.setFocus()

    def focus_box(self):
        self.box.setFocus()
        self.box.selectAll()
