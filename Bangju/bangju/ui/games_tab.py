"""게임 정리 탭: 게임 목록 · 압축파일↔풀린 폴더 · 같은 게임 두 벌 · 압축 보관한 게임(1.5.0).
게임 지우기는 세이브 백업 후 보관함으로.

1.5.0(로드맵 A 3단계): 게임 찾기·압축 보관·풀기는 계산대 주문(games.scan·games.archive·games.unpack)으로 돈다
— 모아가 시킨 것과 같은 줄에 서서 겹치지 않고, 결과도 같다. 세이브 위치는 gamesaves(게임 폴더 밖까지).
1.23.0: 압축파일·두 벌을 치우기 직전에 한 번 더 보기는 core/gamejob (모아 안의 [게임 관리]와 같은 것).
"""

from __future__ import annotations

import html
import os

from PySide6.QtCore import QEvent, QStandardPaths, Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QMenu, QMessageBox, QProgressBar, QProgressDialog, QPushButton,
    QRadioButton,
    QTabWidget, QTextBrowser, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from bangju.core import fmt, gamearchive, gamejob, gamelib, gamesaves, textfind, winfs
from bangju.core.journal import MoveItem
from bangju.settings import Settings
from bangju.ui import util
from bangju.ui import games_info
from bangju.ui.workers import GameDeleteThread, GameScanResult, MoveThread
from bangju.ui.ai_box import AskAIBox

ROLE = Qt.ItemDataRole.UserRole
SORT = Qt.ItemDataRole.UserRole + 5
STATUS_TEXT = gamejob.STATUS_TEXT
STATUS_COLOR = {"full": "#1a7f37", "almost": "#9a6700", "partial": "#57606a", "none": "#8c959f"}


class SortItem(QTreeWidgetItem):
    """숫자(용량·날짜)는 숫자로 정렬한다."""

    def __lt__(self, other):
        col = self.treeWidget().sortColumn() if self.treeWidget() else 0
        a, b = self.data(col, SORT), other.data(col, SORT)
        if a is not None and b is not None:
            return a < b
        return self.text(col).lower() < other.text(col).lower()


def backup_dir(settings: Settings) -> str:
    if settings.save_backup_dir:
        return settings.save_backup_dir
    docs = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
    return os.path.join(os.path.normpath(docs or os.path.expanduser("~/Documents")), "방주 정리기 세이브 보관함")


_index_cache: list = [0.0, None]


def _save_index() -> gamesaves.Index:
    """세이브 위치 찾기에 쓰는 흔한 자리 목록 — 게임을 이것저것 누를 때 30초 동안은 다시 읽지 않는다."""
    import time

    if _index_cache[1] is None or time.monotonic() - _index_cache[0] > 30:
        _index_cache[0], _index_cache[1] = time.monotonic(), gamesaves.Index()
    return _index_cache[1]


def shortcut_dirs() -> list[str]:
    L = QStandardPaths.StandardLocation
    return [os.path.normpath(p) for p in (QStandardPaths.writableLocation(L.DesktopLocation),
                                           QStandardPaths.writableLocation(L.ApplicationsLocation)) if p]


class DeleteGameDialog(QDialog):
    def __init__(self, g: gamelib.Game, shortcuts: list[str], bdir: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("게임 지우기")
        self.resize(560, 0)
        lay = QVBoxLayout(self)
        text = (
            f"<b>{html.escape(g.name)}</b> ({html.escape(g.engine)}, {fmt.size(g.size)})<br>"
            f"<span style='color:#57606a'>{html.escape(g.path)}</span><br><br>"
            "게임 폴더를 지우지 않고 그 드라이브의 <b>보관함</b>으로 옮겨요. [기록] 탭에서 언제든 되돌릴 수 있어요."
        )
        label = QLabel(text)
        label.setWordWrap(True)
        lay.addWidget(label)
        self.backup = QCheckBox(
            f"세이브 {len(g.saves)}개를 먼저 백업하기 (추천)" if g.saves else "세이브를 찾지 못했어요"
        )
        self.backup.setChecked(bool(g.saves))
        self.backup.setEnabled(bool(g.saves))
        lay.addWidget(self.backup)
        if g.saves:
            where = QLabel(f"백업 위치: {bdir}")
            where.setStyleSheet("color:#57606a")
            where.setWordWrap(True)
            lay.addWidget(where)
            if any(not winfs.is_under(s, g.path) for s in g.saves):
                note = QLabel("게임 폴더 밖(AppData)에 있는 세이브는 백업만 하고 그대로 둬요.")
                note.setStyleSheet("color:#57606a")
                note.setWordWrap(True)
                lay.addWidget(note)
        self.shortcuts = QCheckBox(f"바탕화면·시작 메뉴의 바로가기 {len(shortcuts)}개도 같이 지우기")
        self.shortcuts.setChecked(bool(shortcuts))
        if not shortcuts:
            self.shortcuts.hide()
        self.shortcuts.setToolTip("\n".join(shortcuts))
        lay.addWidget(self.shortcuts)
        buttons = QDialogButtonBox()
        ok = buttons.addButton("지우기 (보관함으로)", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("취소", QDialogButtonBox.ButtonRole.RejectRole)
        util.primary(ok)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)


class DeleteGamesDialog(QDialog):
    """1.11.0: 고른 게임 여러 개 지우기 확인."""

    def __init__(self, games: list[gamelib.Game], skip: list, bdir: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("게임 여러 개 지우기")
        self.resize(620, 420)
        lay = QVBoxLayout(self)
        total = sum(g.size for g in games)
        head = QLabel(f"<b>게임 {len(games):,}개</b>({fmt.size(total)})를 그 드라이브의 <b>보관함</b>으로 옮겨요. "
                      "바로 지우지 않아서 [기록] 탭에서 언제든 되돌릴 수 있어요.")
        head.setWordWrap(True)
        lay.addWidget(head)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["게임", "용량", "위치"])
        self.tree.setRootIsDecorated(False)
        util.setup_tree(self.tree, {0: 240, 1: 80}, first_desc={1})
        util.no_delete_key(self.tree, "지우기 전에 확인하는 목록")
        util.no_drag_select(self.tree, "보기만 하는 목록")
        for g in games:
            it = util.SortItem([g.name, fmt.size(g.size), g.path])
            util.set_sort_keys(it, {1: g.size})
            self.tree.addTopLevelItem(it)
        lay.addWidget(self.tree, 1)
        if skip:
            note = QLabel(f"아래 {len(skip):,}개는 빼고 지워요 (하나씩 골라 Delete를 누르면 맞는 방법을 알려 드려요):<br>"
                          + "<br>".join(f"• {html.escape(g.name)} — {why}" for g, why in skip[:6])
                          + (f"<br>… 외 {len(skip) - 6:,}개" if len(skip) > 6 else ""))
            note.setWordWrap(True)
            note.setStyleSheet("color:#9a6700")
            lay.addWidget(note)
        saves = sum(1 for g in games if g.saves)
        self.backup = QCheckBox(f"세이브가 있는 게임 {saves:,}개는 세이브를 먼저 백업하기 (추천)" if saves else "세이브를 찾지 못했어요")
        self.backup.setChecked(bool(saves))
        self.backup.setEnabled(bool(saves))
        self.backup.setToolTip(f"백업 위치: {bdir}")
        lay.addWidget(self.backup)
        self.shortcuts = QCheckBox("바탕화면·시작 메뉴의 바로가기도 같이 지우기")
        self.shortcuts.setChecked(True)
        lay.addWidget(self.shortcuts)
        buttons = QDialogButtonBox()
        ok = buttons.addButton(f"{len(games):,}개 지우기 (보관함으로)", QDialogButtonBox.ButtonRole.AcceptRole)
        no = buttons.addButton("취소", QDialogButtonBox.ButtonRole.RejectRole)
        no.setDefault(True)
        util.primary(ok)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)


class UnsureDialog(QDialog):
    """1.5.1: 게임인지 몰라서 뺀 폴더 — 보고 게임이면 고른다."""

    def __init__(self, unsure: list[gamelib.NotSure], parent=None):
        super().__init__(parent)
        self.setWindowTitle("게임인지 모르는 폴더")
        self.resize(860, 480)
        lay = QVBoxLayout(self)
        hint = QLabel("실행 파일은 있지만 게임 엔진·세이브·작품 번호 같은 것이 없거나, 잘 알려진 도구라서 뺐어요. "
                      "게임이면 체크하고 [게임으로 넣기]를 누르세요. 다음 게임 찾기에서도 기억해요. 두 번 누르면 폴더를 열어요.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#57606a")
        lay.addWidget(hint)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["폴더", "실행 파일", "제외한 이유", "위치"])
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        for u in unsure:
            it = util.SortItem([os.path.basename(u.path.rstrip("\\/")), u.exe, u.why, u.path])
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(0, Qt.CheckState.Unchecked)
            it.setData(0, ROLE, u.path)
            it.setToolTip(3, u.path)
            self.tree.addTopLevelItem(it)
        self.sorter = util.setup_tree(self.tree, {0: 220, 1: 170, 2: 260})
        util.no_delete_key(self.tree, "게임으로 넣을지 고르는 목록")
        util.drag_select(self.tree)
        self.tree.itemDoubleClicked.connect(lambda it, _c: util.open_path(it.data(0, ROLE)))
        self.tree.itemChanged.connect(lambda *_: self._sync())
        lay.addWidget(self.tree, 1)
        buttons = QDialogButtonBox()
        self.ok = buttons.addButton("게임으로 넣기", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("닫기", QDialogButtonBox.ButtonRole.RejectRole)
        util.primary(self.ok)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self._sync()

    def picked(self) -> list[str]:
        items = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        return [it.data(0, ROLE) for it in items if it.checkState(0) == Qt.CheckState.Checked]

    def _sync(self):
        n = len(self.picked())
        self.ok.setEnabled(n > 0)
        self.ok.setText("게임으로 넣기" + (f" ({n:,})" if n else ""))


class ArchiveGameDialog(QDialog):
    """1.5.0: 압축 보관 확인 (모아 확인 창과 같은 내용)."""

    def __init__(self, g: gamelib.Game, dest: str, bdir: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("압축 보관")
        self.resize(580, 0)
        lay = QVBoxLayout(self)
        e = html.escape
        old = gamearchive.find_for_folder(g.path, [dest])
        free = gamearchive._free(dest)
        text = (f"<b>{e(g.name)}</b> ({e(g.engine)}, {fmt.size(g.size)} · 파일 {g.files:,}개)<br>"
                f"<span style='color:#57606a'>{e(g.path)}</span><br><br>")
        if old:
            text += (f"이미 압축본이 있어요: <b>{e(os.path.basename(old.archive))}</b><br>"
                     "<b>바뀐 파일(세이브 등)만</b> 압축본에 넣고, 시험한 뒤 원래 폴더를 치워요.")
        else:
            text += ("7-Zip으로 압축본을 만들고, 압축본을 시험해서 파일이 하나도 빠지지 않았을 때만 "
                     "원래 폴더를 치워요. [기록]에서 되돌릴 수 있어요.")
        text += (f"<br><br>압축본 둘 곳: {e(dest)}"
                 + (f" (남은 공간 {fmt.size(free)})" if free >= 0 else "")
                 + "<br><span style='color:#57606a'>다시 할 때는 [압축 보관한 게임]에서 [풀기] — 원래 위치로 돌아와요."
                 "</span>")
        label = QLabel(text)
        label.setWordWrap(True)
        lay.addWidget(label)
        # 1.5.1: 압축이 끝난 뒤 원래 폴더를 어디로 (마지막으로 고른 것을 기억)
        lay.addWidget(QLabel("압축이 끝나면 원래 폴더는:"))
        self.to_hold = QRadioButton("보관함에 두기 (보관 기간이 지나면 자동으로 휴지통으로)")
        self.to_bin = QRadioButton("바로 휴지통으로 (휴지통을 비우면 공간이 생겨요)")
        self.to_bin.setToolTip("압축본 시험이 다 맞았을 때만 보내요. 휴지통보다 큰 게임은 윈도우가 영구 삭제해 버려서, "
                               "보내지 않고 보관함에 둬요.")
        (self.to_bin if gamearchive.archive_after() == "bin" else self.to_hold).setChecked(True)
        lay.addWidget(self.to_hold)
        lay.addWidget(self.to_bin)
        self.backup = QCheckBox(f"세이브 {len(g.saves)}개를 따로 백업하기 (추천)" if g.saves else "세이브를 찾지 못했어요")
        self.backup.setChecked(bool(g.saves))
        self.backup.setEnabled(bool(g.saves))
        lay.addWidget(self.backup)
        if g.saves:
            where = QLabel(f"백업 위치: {bdir}")
            where.setStyleSheet("color:#57606a")
            where.setWordWrap(True)
            lay.addWidget(where)
        outside = [p for p in gamesaves.save_places(g) if not winfs.is_under(p.path, g.path)]
        if outside:
            note = QLabel("게임 폴더 밖 세이브는 건드리지 않고 그대로 둬요:\n"
                          + "\n".join(f"• {p.path}" for p in outside[:5]))
            note.setStyleSheet("color:#57606a")
            note.setWordWrap(True)
            lay.addWidget(note)
        buttons = QDialogButtonBox()
        ok = buttons.addButton("압축 보관", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("취소", QDialogButtonBox.ButtonRole.RejectRole)
        util.primary(ok)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)


class GamesTab(games_info.GameInfoMixin, QWidget):
    gameSelected = Signal(object, object)  # Game, GameScanResult
    archiveSelected = Signal(object)  # ArchiveMatch
    pairSelected = Signal(object)  # GamePair
    cleared = Signal(str)
    moved = Signal()
    tracesRequested = Signal(object)  # 1.7.0: (이름들, 회사, 폴더) → [프로그램 지우기] '남은 레지스트리'
    uninstallRequested = Signal(str)  # 설치형 게임: 프로그램 정리 탭에서 지우기 (게임 폴더 경로)

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.s = settings
        self.result: GameScanResult | None = None
        self._scan = None  # 1.4까지의 게임 찾기 스레드 — 1.5.0부터 계산대 일(_scan_job). 닫을 때 기다리는 코드와 맞추려고 둔다
        self._scan_job: str | None = None  # 1.5.0: 계산대에 맡긴 게임 찾기
        self._arc_job: str | None = None  # 1.5.0: 계산대에 맡긴 압축 보관·풀기
        self._arc_cmd = ""
        self._arc_args: dict = {}
        self._arc_dlg: QProgressDialog | None = None
        self._job = None  # 지우기·정리 스레드
        self._arc_seen: set[str] = set()  # 1.5.1: 압축파일 칸에 보이던 것 (다시 그릴 때 체크를 지키려고)
        self._mark_job: str | None = None  # 1.5.1: 게임이에요/아니에요
        self._mark_queue: list[tuple[str, bool]] = []

        lay = QVBoxLayout(self)
        box = QGroupBox("게임 폴더 (게임을 모아 둔 폴더)")
        bl = QVBoxLayout(box)
        row = QHBoxLayout()
        self.folders = QListWidget()
        self.folders.setMaximumHeight(80)
        util.drag_select(self.folders)
        self.folders.addItems(self.s.game_folders)
        row.addWidget(self.folders, 1)
        col = QVBoxLayout()
        b = QPushButton("폴더 추가…")
        b.clicked.connect(self._add_folder)
        col.addWidget(b)
        b = QPushButton("빼기")
        b.clicked.connect(self._remove_folder)
        util.delete_key(self.folders, self._remove_folder)  # 1.1
        col.addWidget(b)
        col.addStretch(1)
        row.addLayout(col)
        bl.addLayout(row)
        srow = util.FlowLayout(spacing=10)
        self.btn_scan = QPushButton("게임 찾기")
        util.primary(self.btn_scan)
        self.btn_stop = QPushButton("중지")
        self.btn_stop.setEnabled(False)
        self.btn_scan.clicked.connect(self.start_scan)
        self.btn_stop.clicked.connect(self.stop_scan)
        srow.addWidget(self.btn_scan)
        srow.addWidget(self.btn_stop)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedSize(200, 12)
        self.progress.hide()
        srow.addWidget(self.progress)
        bl.addLayout(srow)
        self.status = QLabel("게임을 모아 둔 폴더를 넣고 [게임 찾기]를 누르세요. 파일은 건드리지 않아요.")
        self.status.setStyleSheet("color:#57606a")
        self.status.setWordWrap(True)
        bl.addWidget(self.status)
        lay.addWidget(box)

        # 1.5.1: 목록에서 찾기 (네 칸 모두)
        frow = QHBoxLayout()
        self.find = QLineEdit()
        self.find.setPlaceholderText("목록에서 찾기 — 이름·원래 제목·만든 곳·장르·번호")
        self.find.setToolTip("띄어 쓴 단어가 모두 든 줄만 보여요. 한글 첫소리(ㅇㅅㅇㅇㄱ)로도 찾아요. Esc: 지우기")
        self.find.setClearButtonEnabled(True)
        self.find.textChanged.connect(self._apply_find)
        self.find.installEventFilter(self)
        frow.addWidget(self.find, 1)
        self.find_count = QLabel("")
        self.find_count.setStyleSheet("color:#57606a")
        self.find_count.setMaximumWidth(140)  # 늘 짧은 글 ('1,204개 중 12개')
        frow.addWidget(self.find_count)
        self._init_info()  # 1.6.0: 인터넷에서 게임 정보 찾기
        frow.addWidget(self.btn_info)
        frow.addWidget(self.btn_info_opt)
        lay.addLayout(frow)

        self.views = QTabWidget()
        lay.addWidget(self.views, 1)

        # 게임 목록
        self.game_list = QTreeWidget()
        self.game_list.setHeaderLabels(["이름", "엔진", "용량", "마지막 세이브", "특징", "위치", *self.INFO_COLS])
        self.game_list.setRootIsDecorated(False)
        self.game_list.setAlternatingRowColors(True)
        self.game_list.setSortingEnabled(True)
        self.game_list.setMinimumHeight(180)
        # 이 목록은 Qt 정렬을 이미 쓴다: 폭만 조절 가능하게
        util.setup_tree(self.game_list, {0: 260, 1: 120, 2: 80, 3: 125, 4: 90, 5: 220, 6: 120, 7: 180}, sort=False)
        self.game_list.currentItemChanged.connect(self._on_game_current)
        self.game_list.itemDoubleClicked.connect(lambda it, _c: util.open_path(it.data(0, ROLE).path))
        self.game_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.game_list.customContextMenuRequested.connect(self._game_menu)
        util.delete_key(self.game_list, self._game_delete_pressed, util.FILES_TIP)  # 1.6.0
        util.drag_select(self.game_list)
        list_page = QWidget()
        ll = QVBoxLayout(list_page)
        ll.setContentsMargins(0, 4, 0, 0)
        ll.addWidget(self.info_filter, 0, Qt.AlignmentFlag.AlignLeft)  # 1.7.0
        ll.addWidget(self.game_list, 1)
        # 1.5.1: 실행 파일은 있지만 게임 엔진이나 세이브가 없어서 뺀 폴더
        self.unsure_row = QWidget()
        ul = QHBoxLayout(self.unsure_row)
        ul.setContentsMargins(4, 0, 4, 2)
        self.unsure_label = QLabel("")
        self.unsure_label.setStyleSheet("color:#57606a")
        self.unsure_label.setWordWrap(True)
        ul.addWidget(self.unsure_label, 1)
        b = QPushButton("보기…")
        b.setToolTip("뺀 폴더를 보고, 게임이면 목록에 넣을 수 있어요.")
        b.clicked.connect(self.show_unsure)
        ul.addWidget(b)
        self.unsure_row.hide()
        ll.addWidget(self.unsure_row)
        self.views.addTab(list_page, "게임 목록")

        # 압축파일 ↔ 풀린 폴더
        arc_page = QWidget()
        al = QVBoxLayout(arc_page)
        hint = QLabel("압축파일을 풀지 않고 목록만 비교해서, 이미 다 풀려 있는 게임 압축 원본을 찾아요.")
        hint.setStyleSheet("color:#57606a")
        hint.setWordWrap(True)
        al.addWidget(hint)
        self.arc_all = QCheckBox("게임이 아닌 압축파일도 보기")  # 1.5.1: 기본은 게임만
        self.arc_all.setToolTip("압축 안의 파일 목록으로 게임인지 봐요. 게임이 아닌 것으로 보인 압축파일은 숨겨요.")
        self.arc_all.toggled.connect(lambda _on: self._fill_arcs())
        al.addWidget(self.arc_all)
        self.arc_list = QTreeWidget()
        self.arc_list.setHeaderLabels(["압축파일", "크기", "상태", "풀린 정도", "풀린 폴더"])
        self.arc_list.setRootIsDecorated(False)
        self.arc_list.setAlternatingRowColors(True)
        self.arc_list.setMinimumHeight(160)
        self.arc_sorter = util.setup_tree(self.arc_list, {0: 280, 1: 80, 2: 100, 3: 110}, first_desc={1})
        self.arc_list.currentItemChanged.connect(self._on_arc_current)
        self.arc_list.itemChanged.connect(lambda *_: self._update_arc_selection())
        self.arc_list.itemDoubleClicked.connect(lambda it, _c: util.reveal(it.data(0, ROLE).archive.path))
        util.delete_key(self.arc_list, self._arc_delete_pressed, util.FILES_TIP)  # 1.6.0
        util.drag_select(self.arc_list)
        al.addWidget(self.arc_list, 1)
        abar = util.FlowLayout()
        b = QPushButton("다 풀린 것 모두 선택")
        b.clicked.connect(lambda: self._check_arcs({"full"}))
        abar.addWidget(b)
        b = QPushButton("모두 해제")
        b.clicked.connect(lambda: self._check_arcs(set()))
        abar.addWidget(b)
        self.arc_sel = QLabel("")
        abar.addWidget(self.arc_sel)
        self.btn_arc = QPushButton("고른 압축파일 지우기…")
        util.primary(self.btn_arc)
        self.btn_arc.setEnabled(False)
        self.btn_arc.clicked.connect(lambda: self._clean_archives())
        abar.addWidget(self.btn_arc)
        al.addLayout(abar)
        self.views.addTab(arc_page, "압축파일 ↔ 풀린 폴더")

        # 같은 게임 두 벌
        pair_page = QWidget()
        pl = QVBoxLayout(pair_page)
        hint = QLabel("들어 있는 파일이 거의 같은 게임 폴더예요. 한글패치본·다른 버전일 수 있으니 자동으로 고르지 않아요. "
                      "세이브가 더 최근인 쪽을 남기는 게 좋아요.")
        hint.setStyleSheet("color:#57606a")
        hint.setWordWrap(True)
        pl.addWidget(hint)
        self.pair_list = QTreeWidget()
        self.pair_list.setHeaderLabels(["게임", "용량", "마지막 세이브", "위치"])
        self.pair_list.setAlternatingRowColors(True)
        self.pair_list.setMinimumHeight(160)
        self.pair_sorter = util.setup_tree(self.pair_list, {0: 300, 1: 80, 2: 125}, first_desc={1, 2}, groups=True)
        self.pair_list.currentItemChanged.connect(self._on_pair_current)
        util.delete_key(self.pair_list, self._delete_pair_side, util.FILES_TIP)  # 1.6.0
        util.drag_select(self.pair_list)
        pl.addWidget(self.pair_list, 1)
        pbar = util.FlowLayout()
        b = QPushButton("고른 쪽 게임 지우기…")
        b.clicked.connect(self._delete_pair_side)
        pbar.addWidget(b)
        pl.addLayout(pbar)
        self.views.addTab(pair_page, "같은 게임 두 벌")

        # 1.5.0: 압축 보관한 게임
        packed_page = QWidget()
        kl = QVBoxLayout(packed_page)
        hint = QLabel("7-Zip으로 묶어 둔 게임이에요. [풀기]를 누르면 원래 위치로 돌아오고, 압축본은 그대로 남아요. "
                      "모아 게임 탭에서는 📦 표시로 보이고, 누르면 풀고 켜요.")
        hint.setStyleSheet("color:#57606a")
        hint.setWordWrap(True)
        kl.addWidget(hint)
        drow = QHBoxLayout()
        self.packed_dir = QLabel("")
        self.packed_dir.setWordWrap(True)
        drow.addWidget(self.packed_dir, 1)
        b = QPushButton("바꾸기…")
        b.setToolTip("압축본을 둘 폴더를 바꿔요. 이미 만든 압축본은 옮기지 않아요(예전 폴더의 것도 목록에 그대로 보여요).")
        b.clicked.connect(self.change_archive_dir)
        drow.addWidget(b)
        b = QPushButton("폴더 열기")
        b.clicked.connect(lambda: gamearchive.archive_dir() and util.open_path(gamearchive.archive_dir()))
        drow.addWidget(b)
        kl.addLayout(drow)
        self.packed_list = QTreeWidget()
        self.packed_list.setHeaderLabels(["이름", "엔진", "원래 크기", "압축본 크기", "상태", "압축 보관한 때", "원래 위치"])
        self.packed_list.setRootIsDecorated(False)
        self.packed_list.setAlternatingRowColors(True)
        self.packed_list.setMinimumHeight(160)
        self.packed_sorter = util.setup_tree(self.packed_list, {0: 240, 1: 110, 2: 80, 3: 90, 4: 90, 5: 125},
                                             first_desc={2, 3, 5})
        self.packed_list.itemDoubleClicked.connect(lambda it, _c: self.unpack_archived(it.data(0, ROLE)))
        self.packed_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.packed_list.customContextMenuRequested.connect(self._packed_menu)
        util.delete_key(self.packed_list, lambda: self.delete_packed(self._selected_packed()), util.FILES_TIP)  # 1.6.0
        util.drag_select(self.packed_list)
        kl.addWidget(self.packed_list, 1)
        kbar = util.FlowLayout()
        self.btn_unpack = QPushButton("풀기…")
        util.primary(self.btn_unpack)
        self.btn_unpack.clicked.connect(lambda: self.unpack_archived(self._current_packed()))
        kbar.addWidget(self.btn_unpack)
        b = QPushButton("압축본 위치 열기")
        b.clicked.connect(lambda: self._current_packed() and util.reveal(self._current_packed().archive))
        kbar.addWidget(b)
        b = QPushButton("새로 고침")
        b.clicked.connect(self.refresh_packed)
        kbar.addWidget(b)
        kl.addLayout(kbar)
        self.views.addTab(packed_page, "압축 보관한 게임")
        self.views.currentChanged.connect(lambda _i: self.cleared.emit("왼쪽 목록에서 하나를 누르면 여기에 자세한 정보가 나와요."))
        self.views.currentChanged.connect(lambda _i: self.find.text() and self._apply_find())
        self.refresh_packed()

        from bangju.engine import counter

        c = counter.instance()
        c.jobs.event.connect(self._on_job_event)
        c.jobs.event.connect(self._on_info_event)
        c.changed.connect(self._on_counter_changed)

    # ---------- 폴더 ----------
    def _add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "게임을 모아 둔 폴더 고르기")
        if d:
            d = os.path.normpath(d)
            if d not in self.folder_list():
                self.folders.addItem(d)
                self._save_folders()

    def _remove_folder(self):
        for it in self.folders.selectedItems():
            self.folders.takeItem(self.folders.row(it))
        self._save_folders()

    def show_folders(self):
        """1.23.0: 모아에서 게임 폴더를 바꿨을 때 — 설정에 있는 대로 다시 보여 준다."""
        self.folders.clear()
        self.folders.addItems(self.s.game_folders)

    def folder_list(self) -> list[str]:
        return [self.folders.item(i).text() for i in range(self.folders.count())]

    def add_folders(self, paths: list[str]) -> int:
        """끌어다 놓은 폴더를 게임 폴더 목록에 넣는다."""
        have = {os.path.normcase(p) for p in self.folder_list()}
        n = 0
        for p in paths:
            if os.path.isdir(p) and os.path.normcase(p) not in have:
                self.folders.addItem(os.path.normpath(p))
                have.add(os.path.normcase(p))
                n += 1
        if n:
            self._save_folders()
        return n

    def _save_folders(self):
        self.s.game_folders = self.folder_list()
        self.s.save()

    # ---------- 게임 찾기 ----------
    def is_busy(self) -> bool:
        return bool(self._scan_job) or bool(self._arc_job) or bool(self._mark_job) \
            or bool(self._job and self._job.isRunning())

    def start_scan(self):
        roots = self.folder_list()
        if not roots:
            QMessageBox.information(self, "게임 관리", "먼저 [폴더 추가…]로 게임을 모아 둔 폴더를 넣어 주세요.")
            return
        missing = [r for r in roots if not os.path.isdir(r)]
        if missing:
            QMessageBox.warning(self, "폴더를 찾을 수 없어요", "\n".join(missing))
            return
        self._save_folders()
        # 1.5.0: 계산대 주문으로 (모아가 시킨 게임 찾기·압축 보관과 같은 줄 — 겹치면 기다리라고 알려 준다)
        from bangju.engine import MenuError, counter, menu

        item = menu.items()["games.scan"]
        try:
            job = counter.instance().jobs.start(item, item.pre({"roots": roots, "full": True}))
        except MenuError as e:
            QMessageBox.information(self, "게임 찾기", e.message)
            return
        self._scan_job = job.id
        self.btn_scan.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.progress.setRange(0, 0)
        self.progress.show()
        self.cleared.emit("게임을 찾는 중이에요…")

    def stop_scan(self):
        from bangju.engine import MenuError, counter

        for jid in (self._scan_job, self._arc_job):
            if jid:
                try:
                    counter.instance().jobs.cancel(jid)
                except MenuError:
                    pass

    def _on_progress(self, text, value, maximum):
        self.status.setText(text)
        if maximum <= 0:
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, maximum)
            self.progress.setValue(value)

    def _on_finished(self):
        self._scan_job = None
        self.btn_scan.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.progress.hide()

    def _on_done(self, result: GameScanResult):
        self.result = result
        self._refresh_views()
        lib = result.lib
        parts = [f"게임 {len(lib.games):,}개 ({fmt.size(sum(g.size for g in lib.games))})"]
        if result.matches:
            only = [m for m in result.matches if m.game]
            full = sum(1 for m in only if m.status == "full")
            parts.append(f"게임 압축파일 {len(only):,}개 중 다 풀린 것 {full:,}개")
        if result.pairs:
            parts.append(f"두 벌 있는 게임 {len(result.pairs):,}쌍")
        parts += result.notes
        self.status.setText(" · ".join(parts))

    # ---------- 목록 채우기 ----------
    def label(self, g: gamelib.Game) -> str:
        """제목이 같은 게임이 여럿이면(한글패치본 등) 폴더 이름을 붙여 구분한다."""
        if self.result and sum(1 for x in self.result.lib.games if x.name == g.name) > 1 and g.name != g.folder_name:
            return f"{g.name} — {g.folder_name}"
        return g.name

    def _flags(self, g: gamelib.Game) -> list[str]:
        r = self.result
        out = []
        k = winfs.norm(g.path)
        if any(m.folder and winfs.norm(m.folder) == k for m in r.matches):
            out.append("압축파일 있음")
        if any(winfs.norm(p.a.path) == k or winfs.norm(p.b.path) == k for p in r.pairs):
            out.append("두 벌")
        if g.installer:
            out.append("설치형")
        if g.steam_managed:
            out.append("Steam 설치")
        return out

    def _refresh_views(self):
        r = self.result
        if not r:
            return
        gl = self.game_list
        gl.setSortingEnabled(False)
        gl.clear()
        info = games_info.gameinfo.load()
        for g in r.lib.games:
            it = SortItem([self.label(g), g.engine_label, fmt.size(g.size),
                           fmt.when(g.last_save) if g.last_save else "없음", " · ".join(self._flags(g)), g.path])
            it.setData(0, ROLE, g)
            it.setData(2, SORT, g.size)
            it.setData(3, SORT, g.last_save)
            it.setTextAlignment(2, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            it.setToolTip(0, g.path)
            if g.installer:
                it.setForeground(4, QColor("#9a6700"))
            self._info_cells(it, info)
            gl.addTopLevelItem(it)
        gl.setSortingEnabled(True)
        gl.sortItems(0, Qt.SortOrder.AscendingOrder)
        self.views.setTabText(0, f"게임 목록 ({len(r.lib.games):,})")
        self.fill_info_filter()

        n = len(r.lib.unsure)
        self.unsure_label.setText(f"게임인지 모르는 폴더 {n:,}개는 뺐어요 (실행 파일은 있지만 게임 엔진이나 세이브가 없어요).")
        self.unsure_row.setVisible(n > 0)
        self._fill_arcs()
        self._fill_pairs()
        self._apply_find()

    def _fill_arcs(self):
        """압축파일 칸. 1.5.1: 게임 압축파일만 보이고, 체크하면 나머지도. 숨은 줄은 고를 수 없으니 지워지지도 않는다."""
        r = self.result
        if not r:
            return
        checked = {winfs.norm(m.archive.path) for m in self._checked_arcs(hidden=True)}
        hidden = sum(1 for m in r.matches if not m.game)
        self.arc_all.setText("게임이 아닌 압축파일도 보기" + (f" ({hidden:,}개)" if hidden else ""))
        self.arc_all.setEnabled(hidden > 0)
        shown = [m for m in r.matches if m.game or self.arc_all.isChecked()]
        self.arc_list.blockSignals(True)
        self.arc_list.clear()
        order = {"full": 0, "almost": 1, "partial": 2, "none": 3}
        for m in sorted(shown, key=lambda m: (order[m.status], -m.archive.size)):
            it = util.SortItem([os.path.basename(m.archive.path), fmt.size(m.archive.size), STATUS_TEXT[m.status],
                                f"파일 {m.matched_files:,}/{m.total_files:,}" if m.folder else "",
                                m.folder or (m.note or "")])
            util.set_sort_keys(it, {1: m.archive.size, 2: order[m.status]})
            it.setData(0, ROLE, m)
            it.setToolTip(0, m.archive.path)
            it.setForeground(2, QColor(STATUS_COLOR[m.status]))
            if m.status in ("full", "almost"):
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                on = m.status == "full" and m.game
                if winfs.norm(m.archive.path) in self._arc_seen:
                    on = winfs.norm(m.archive.path) in checked  # 다시 그릴 때는 사용자가 체크한 그대로
                it.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            else:
                for c in range(5):
                    it.setForeground(c, QColor("#8c959f"))
            self.arc_list.addTopLevelItem(it)
        self.arc_sorter.apply()
        self.arc_list.blockSignals(False)
        self._arc_seen = {winfs.norm(m.archive.path) for m in shown}
        self._update_arc_selection()
        self.views.setTabText(1, f"압축파일 ↔ 풀린 폴더 ({sum(1 for m in shown if m.folder):,})")
        if self.find.text():
            self._apply_find()

    def _fill_pairs(self):
        r = self.result
        self.pair_list.clear()
        bold = QFont(self.pair_list.font())
        bold.setBold(True)
        for p in r.pairs:
            top = util.SortItem([f"{p.similarity * 100:.0f}% 같음 · 다른 파일 {p.changed:,}개 · "
                                   f"한쪽에만 {p.only_a + p.only_b:,}개"])
            top.setFirstColumnSpanned(True)
            top.setFont(0, bold)
            top.setData(0, ROLE, p)
            for g in (p.a, p.b):
                ch = util.SortItem(top, [self.label(g), fmt.size(g.size),
                                         fmt.when(g.last_save) if g.last_save else "없음", g.path])
                util.set_sort_keys(ch, {1: g.size, 2: g.last_save or 0.0})
                ch.setData(0, ROLE, g)
                ch.setToolTip(3, g.path)
            self.pair_list.addTopLevelItem(top)
            top.setExpanded(True)
        self.pair_sorter.apply()
        self.views.setTabText(2, f"같은 게임 두 벌 ({len(r.pairs):,})")

    # ---------- 선택 ----------
    def _on_game_current(self, item, _prev):
        if item and self.result:
            self.gameSelected.emit(item.data(0, ROLE), self.result)

    def _on_arc_current(self, item, _prev):
        if item:
            self.archiveSelected.emit(item.data(0, ROLE))

    def _on_pair_current(self, item, _prev):
        if not item or not self.result:
            return
        data = item.data(0, ROLE)
        if isinstance(data, gamelib.GamePair):
            self.pairSelected.emit(data)
        else:
            self.gameSelected.emit(data, self.result)

    def trace_names(self, g) -> tuple[list[str], list[str], list[str]]:
        """레지스트리에서 찾을 이름: 지금 이름 · 폴더 이름 · 원래 제목."""
        return gamejob.trace_names(g.path, g.name, g.folder_name)

    def _game_menu(self, pos):
        item = self.game_list.itemAt(pos)
        g = item.data(0, ROLE) if item else None
        if not g:
            return
        m = QMenu(self)
        many = self._selected_games() if item.isSelected() else [g]
        if len(many) > 1:  # 1.11.0: 여러 줄을 골랐으면 고른 것 모두에
            paths = [x.path for x in many]
            m.addAction(f"고른 게임 {len(many):,}개 작품 정보 찾기",
                        lambda: self.find_info(paths)).setEnabled(not self._info_job)
            m.addAction(f"고른 게임 {len(many):,}개 지우기…\tDelete", lambda: self.delete_games(many))
            m.addAction(f"고른 {len(many):,}개는 게임이 아니에요 (목록에서 빼기)",
                        lambda: self.mark([(p, False) for p in paths]))
            m.exec(self.game_list.viewport().mapToGlobal(pos))
            return
        m.addAction("폴더 열기", lambda: util.open_path(g.path))
        if g.exe:
            m.addAction("게임 실행", lambda: util.open_path(g.exe))
        m.addAction("세이브 백업", lambda: self.backup_game(g))
        m.addSeparator()
        m.addAction("작품 정보 찾기", lambda: self.find_info([g.path])).setEnabled(not self._info_job)  # 1.6.0
        m.addAction("작품 직접 고르기 · 표지 바꾸기…", lambda: self.pick_info(g))
        m.addAction("레지스트리 흔적 찾기… (다시 깔아도 이상할 때)", lambda: self.tracesRequested.emit(self.trace_names(g)))  # 1.7.0
        m.addSeparator()
        m.addAction("압축 보관…", lambda: self.archive_game(g))  # 1.5.0
        m.addAction("게임 지우기…\tDelete", lambda: self.delete_game(g))
        m.addSeparator()
        m.addAction("게임이 아니에요 (목록에서 빼기)", lambda: self.mark([(g.path, False)]))  # 1.5.1
        m.exec(self.game_list.viewport().mapToGlobal(pos))

    # ---------- 1.5.1: 목록에서 찾기 ----------
    def eventFilter(self, obj, ev):
        if obj is self.find and ev.type() == QEvent.Type.KeyPress and ev.key() == Qt.Key.Key_Escape and self.find.text():
            self.find.clear()
            return True
        return super().eventFilter(obj, ev)

    def _apply_find(self, *_):
        """찾는 말이 든 줄만 보인다 (고른 것·체크는 그대로). 네 칸에 모두 건다."""
        words = textfind.words(self.find.text())
        info = games_info.gameinfo.load() if self.info_filter.currentIndex() else None  # 1.7.0
        hits = total = 0
        view = self.views.currentIndex()
        for i, tree in enumerate((self.game_list, self.arc_list, self.pair_list, self.packed_list)):
            for r in range(tree.topLevelItemCount()):
                it = tree.topLevelItem(r)
                texts = [it.text(c) for c in range(tree.columnCount())] + [it.toolTip(0)]
                for k in range(it.childCount()):
                    texts += [it.child(k).text(c) for c in range(tree.columnCount())]
                ok = textfind.match(words, " ".join(texts)) and not (i == 0 and info and self.info_hidden(it, info))
                it.setHidden(not ok)
                if i == view:
                    total += 1
                    hits += ok
        self.find_count.setText(f"{total:,}개 중 {hits:,}개" if words or (info and view == 0) else "")
        self._update_arc_selection()

    # ---------- 1.5.1: 게임이에요 / 게임이 아니에요 ----------
    def show_unsure(self):
        if not self.result:
            return
        dlg = UnsureDialog(self.result.lib.unsure, self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.picked():
            self.mark([(p, True) for p in dlg.picked()])

    def mark(self, items: list[tuple[str, bool]]):
        """손으로 정한 것을 하나씩 계산대에 맡긴다 (모아 게임 탭도 같이 바뀐다). 파일은 건드리지 않는다."""
        if self._mark_job or self._scan_job or self._arc_job:
            QMessageBox.information(self, "게임 관리", "다른 작업이 끝난 뒤에 다시 눌러 주세요.")
            return
        self._mark_queue = list(items)
        self._next_mark()

    def _next_mark(self):
        from bangju.engine import MenuError, counter, menu

        if not self._mark_queue:
            self._refresh_views()
            return
        path, game = self._mark_queue.pop(0)
        item = menu.items()["games.mark"]
        try:
            self._mark_job = counter.instance().jobs.start(item, item.pre({"path": path, "game": game})).id
        except MenuError as e:
            self._mark_queue.clear()
            QMessageBox.information(self, "게임 관리", e.message)

    def _on_marked(self, ev: dict):
        from bangju.engine.menu import games as games_menu

        jid, self._mark_job = self._mark_job, None
        if ev.get("event") != "job.done":
            self.status.setText((ev.get("error") or {}).get("message") or "바꾸지 못했어요.")
            self._next_mark()
            return
        res = ev.get("result") or {}
        g = games_menu.take_scan_result(jid)
        k = winfs.norm(res.get("path", ""))
        if self.result:
            lib = self.result.lib
            lib.games = [x for x in lib.games if winfs.norm(x.path) != k]
            lib.unsure = [u for u in lib.unsure if winfs.norm(u.path) != k]
            if g is not None:
                lib.games.append(g)
            self.result.pairs = [p for p in self.result.pairs if k not in (winfs.norm(p.a.path), winfs.norm(p.b.path))]
        name = os.path.basename(res.get("path", ""))
        self.status.setText(f"'{name}'을(를) 게임 목록에 넣었어요." if res.get("game")
                            else f"'{name}'을(를) 게임 목록에서 뺐어요. 다음 게임 찾기에서도 빼요 (파일은 그대로예요).")
        self._next_mark()

    # ---------- 1.5.0: 계산대 일 (게임 찾기·압축 보관·풀기) ----------
    def _on_job_event(self, ev: dict):
        jid = ev.get("job")
        if not jid:
            return
        kind = ev.get("event")
        if jid == self._mark_job:
            if kind in ("job.done", "job.failed"):
                self._on_marked(ev)
            return
        if jid == self._scan_job:
            if kind == "job.progress":
                self._on_progress(ev.get("text") or "", int(ev.get("done") or 0), int(ev.get("total") or 0))
                return
            if kind not in ("job.done", "job.failed"):
                return
            from bangju.engine.menu import games as games_menu

            if kind == "job.done":
                result = games_menu.take_scan_result(jid)
                if result is not None:
                    self._on_done(result)
            else:
                err = ev.get("error") or {}
                self.status.setText("중지했어요." if err.get("code") == "cancelled"
                                    else (err.get("message") or "게임을 찾는 중 오류가 났어요."))
            self._on_finished()
            return
        if jid != self._arc_job:
            return
        dlg = self._arc_dlg
        if kind == "job.progress":
            if dlg is not None:
                dlg.setLabelText(ev.get("text") or dlg.labelText())
                total = int(ev.get("total") or 0)
                dlg.setMaximum(total if total > 0 else 0)
                dlg.setValue(int(ev.get("done") or 0))
            return
        if kind not in ("job.done", "job.failed"):
            return
        cmd, args = self._arc_cmd, self._arc_args
        self._arc_job, self._arc_dlg = None, None
        if dlg is not None:
            dlg.close()
        self.refresh_packed()
        if not self.window().isVisible():
            return  # 창을 닫은 뒤에 끝났다 — 알림 창은 띄우지 않는다
        if kind == "job.done":
            (self._on_archived if cmd == "games.archive" else self._on_unpacked)(ev.get("result") or {})
        else:
            self._on_arc_failed(cmd, args, ev.get("error") or {})

    def _on_counter_changed(self, what: str):
        """모아가 압축 보관·풀기를 했을 때: 목록을 맞춘다 (창이 시킨 일은 끝날 때 따로 맞춘다)."""
        if what != "games" or self._arc_job:
            return
        self.refresh_packed()
        self._info_changed()  # 1.6.0: 모아에서 정보를 찾거나 고른 것도
        if self.result and any(not os.path.isdir(g.path) for g in self.result.lib.games):
            r = self.result
            gone = {winfs.norm(g.path) for g in r.lib.games if not os.path.isdir(g.path)}
            r.lib.games = [g for g in r.lib.games if winfs.norm(g.path) not in gone]
            r.pairs = [p for p in r.pairs if winfs.norm(p.a.path) not in gone and winfs.norm(p.b.path) not in gone]
            self._refresh_views()

    def _start_arc_job(self, cmd: str, args: dict, title: str) -> bool:
        from bangju.engine import MenuError, counter, menu

        if self._arc_job or self._scan_job or (self._job and self._job.isRunning()):
            QMessageBox.information(self, title, "다른 작업이 끝난 뒤에 다시 눌러 주세요.")
            return False
        item = menu.items()[cmd]
        try:
            job = counter.instance().jobs.start(item, item.pre(args) or args)
        except MenuError as e:
            QMessageBox.information(self, title, e.message)
            return False
        self._arc_job, self._arc_cmd, self._arc_args = job.id, cmd, args
        dlg = QProgressDialog(title, "중지", 0, 0, self)
        dlg.setWindowTitle(title)
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.setAutoClose(False)
        dlg.setAutoReset(False)
        dlg.canceled.connect(self.stop_scan)
        dlg.show()
        self._arc_dlg = dlg
        return True

    def archive_game(self, g: gamelib.Game):
        title = "압축 보관"
        why = gamearchive.block_reason(g)
        if why:
            QMessageBox.information(self, title, why)
            return
        if not gamelib.seven_zip():
            QMessageBox.information(self, title, "7-Zip이 없어서 압축 보관을 할 수 없어요.\n"
                                                 "7-Zip(7-zip.org)을 설치한 뒤 다시 해 주세요.")
            return
        dest = gamearchive.archive_dir()
        if not dest:
            QMessageBox.information(self, title, "압축본(.7z)을 둘 폴더를 골라 주세요.\n"
                                                 "한 번 고르면 기억하고, [압축 보관한 게임]에서 언제든 바꿀 수 있어요.\n"
                                                 "게임이 있는 드라이브와 다른 드라이브(외장 하드 등)도 돼요.")
            dest = QFileDialog.getExistingDirectory(self, "압축본을 둘 폴더 고르기")
            if not dest:
                return
            dest = os.path.normpath(dest)
        if winfs.is_under(dest, g.path):
            QMessageBox.warning(self, title, "압축본 폴더가 게임 폴더 안에 있어요. 게임 폴더 밖을 골라 주세요.")
            return
        dlg = ArchiveGameDialog(g, dest, backup_dir(self.s), self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self._start_arc_job("games.archive", {"path": g.path, "dest": dest, "confirmed": True,
                                              "backup_saves": dlg.backup.isChecked(),
                                              "after": "bin" if dlg.to_bin.isChecked() else "hold"},
                            f"압축 보관 · {g.name}")

    def _on_archived(self, res: dict):
        lines = [f"'{res.get('name', '')}'을(를) 압축 보관했어요."]
        if res.get("updated"):
            lines.append("이미 있던 압축본에 바뀐 파일만 넣었어요.")
        lines.append(f"압축본: {res.get('archive', '')}\n원래 {fmt.size(res.get('size', 0))} → 압축본 "
                     f"{fmt.size(res.get('archive_size', 0))}")
        if res.get("saves_zip"):
            lines.append(f"세이브 {res.get('saves', 0)}개를 따로 백업했어요:\n{res['saves_zip']}")
        if res.get("moved"):
            if res.get("binned"):
                where = "원래 게임 폴더는 휴지통으로 보냈어요. 휴지통을 비우면 공간이 생겨요."
            elif res.get("after") == "bin":
                where = ("원래 게임 폴더는 휴지통에 넣을 수 없어서 보관함에 뒀어요"
                         f" ({res.get('bin_why') or '이유를 알 수 없어요'}).")
            else:
                where = "원래 게임 폴더는 보관함으로 옮겼어요. [기록]에서 되돌릴 수 있어요."
            lines.append(where + "\n다시 할 때는 [압축 보관한 게임]에서 [풀기]를 누르거나, 모아에서 📦 게임을 눌러요.")
            path = self._arc_args.get("path", "")
            g = next((x for x in (self.result.lib.games if self.result else []) if winfs.norm(x.path) == winfs.norm(path)), None)
            if g is not None:
                self._forget_game(g)
        else:
            lines.append("게임 폴더를 보관함으로 옮기지 못했어요 (압축본은 만들었어요):\n"
                         + "\n".join(f"• {f['path']}\n   {f['why']}" for f in res.get("failed", [])[:5]))
        (QMessageBox.information if res.get("moved") else QMessageBox.warning)(self, "압축 보관", "\n\n".join(lines))
        self.moved.emit()

    def _on_unpacked(self, res: dict):
        path = res.get("path", "")
        g = gamelib.game_at(path) if path else None
        if g is not None and self.result is not None:
            k = winfs.norm(path)
            if not any(winfs.norm(x.path) == k for x in self.result.lib.games):
                self.result.lib.games.append(g)
                self._refresh_views()
        box = QMessageBox(QMessageBox.Icon.Information, "풀기",
                          f"'{res.get('name', '')}'을(를) 풀었어요.\n{path}\n\n압축본은 그대로 두었어요. "
                          "다 하고 다시 압축 보관하면 바뀐 파일(세이브 등)만 넣어요.", parent=self)
        run = box.addButton("게임 실행", QMessageBox.ButtonRole.AcceptRole) if res.get("exe") else None
        box.addButton("닫기", QMessageBox.ButtonRole.RejectRole)
        util.mark_clicks(run)
        box.exec()
        if run is not None and util.clicked_is(box, run):
            util.open_path(res["exe"])

    def _on_arc_failed(self, cmd: str, args: dict, err: dict):
        title = "압축 보관" if cmd == "games.archive" else "풀기"
        if err.get("code") == "cancelled":
            self.status.setText("중지했어요. 원래 폴더는 그대로예요." if cmd == "games.archive"
                                else "중지했어요. 풀다 만 임시 폴더는 지웠어요.")
            return
        if cmd == "games.unpack" and err.get("reason") == "exists":
            box = QMessageBox(QMessageBox.Icon.Question, title, err.get("message", ""), parent=self)
            other = box.addButton("다른 이름으로 풀기", QMessageBox.ButtonRole.AcceptRole)
            box.addButton("그만두기", QMessageBox.ButtonRole.RejectRole)
            util.mark_clicks(other)
            box.exec()
            if util.clicked_is(box, other):
                a = next((x for x in gamearchive.list_archived() if winfs.norm(x.archive) == winfs.norm(args["archive"])), None)
                base = a.path if a else ""
                if base:
                    self._start_arc_job("games.unpack", {**args, "target": gamearchive.other_folder_name(base)},
                                        f"풀기 · {a.info.get('name', '')}")
            return
        (QMessageBox.information if err.get("code") == "bad_args" else QMessageBox.warning)(
            self, title, err.get("message") or "오류가 났어요.")

    # ---------- 1.5.0: 압축 보관한 게임 ----------
    def refresh_packed(self):
        d = gamearchive.archive_dir()
        self.packed_dir.setText(f"압축본 폴더: {d}" if d else "압축본 폴더: 아직 안 골랐어요 (처음 압축 보관할 때 물어요)")
        arcs = gamearchive.list_archived([d] if d else [])
        self.packed_list.clear()
        for a in arcs:
            v = a.as_dict()
            state = "풀려 있음" if v["unpacked"] else "압축 보관됨"
            when = v["archived"].replace("T", " ")[:16] if v["archived"] else ""
            it = util.SortItem([("" if v["unpacked"] else "📦 ") + v["name"], v["engine"], fmt.size(v["size"]),
                                fmt.size(v["archive_size"]), state, when, v["path"]])
            util.set_sort_keys(it, {2: v["size"], 3: v["archive_size"]})
            it.setData(0, ROLE, a)
            it.setToolTip(0, a.archive)
            if v["unpacked"]:
                it.setForeground(4, QColor("#1a7f37"))
            self.packed_list.addTopLevelItem(it)
        self.packed_sorter.apply()
        self.views.setTabText(3, f"압축 보관한 게임 ({len(arcs):,})")
        if self.find.text():
            self._apply_find()

    def _current_packed(self):
        it = self.packed_list.currentItem()
        return it.data(0, ROLE) if it else None

    def _selected_packed(self) -> list:
        return [it.data(0, ROLE) for it in self.packed_list.selectedItems() if not it.isHidden() and it.data(0, ROLE)]

    def _packed_menu(self, pos):
        it = self.packed_list.itemAt(pos)
        a = it.data(0, ROLE) if it else None
        if not a:
            return
        m = QMenu(self)
        if a.unpacked:
            m.addAction("게임 폴더 열기", lambda: util.open_path(a.path))
        else:
            m.addAction("풀기…", lambda: self.unpack_archived(a))
        m.addAction("압축본 위치 열기", lambda: util.reveal(a.archive))
        m.addSeparator()
        many = self._selected_packed() if it.isSelected() else [a]
        m.addAction(f"고른 압축본 {len(many):,}개 지우기…\tDelete" if len(many) > 1 else "압축본 지우기…\tDelete",
                    lambda: self.delete_packed(many))  # 1.6.0
        m.exec(self.packed_list.viewport().mapToGlobal(pos))

    def delete_packed(self, arcs: list):
        """압축본을 보관함으로 (1.6.0, 여러 개는 1.11.0). 게임 폴더가 없으면 압축본에만 있다는 것을 먼저 알린다."""
        if not arcs or self.is_busy():
            return

        def size_of(a) -> int:
            return int(a.info.get("archive_size") or 0) or os.path.getsize(winfs.long_path(a.archive))

        only = [a for a in arcs if not a.unpacked]  # 압축본에만 있는 게임
        if len(arcs) == 1:
            a = arcs[0]
            name = a.info.get("name", "")
            text = f"'{name}'의 압축본({fmt.size(size_of(a))})을 지울까요?\n{a.archive}\n\n"
            text += ("⚠ 이 게임은 지금 압축본에만 있어요. 지우면 게임도 같이 없어져요.\n" if only
                     else "게임 폴더는 풀려 있어서 그대로 남아요.\n")
        else:
            name = f"{len(arcs):,}개"
            text = (f"압축본 {len(arcs):,}개({fmt.size(sum(size_of(a) for a in arcs))})를 지울까요?\n\n"
                    + "\n".join(f"• {a.info.get('name', '')}" for a in arcs[:12])
                    + (f"\n… 외 {len(arcs) - 12:,}개" if len(arcs) > 12 else "") + "\n\n")
            text += (f"⚠ 이 가운데 {len(only):,}개는 압축본에만 있는 게임이에요. 지우면 게임도 같이 없어져요.\n" if only
                     else "게임 폴더는 모두 풀려 있어서 그대로 남아요.\n")
        text += "바로 지우지 않고 보관함으로 옮겨요. [기록] 탭에서 되돌릴 수 있어요."
        ask = QMessageBox.warning if only else QMessageBox.question
        if ask(self, "압축본 지우기", text, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
               QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        items = [MoveItem(p, os.path.getsize(winfs.long_path(p)), "", "압축 보관한 게임의 압축본")
                 for a in arcs for p in (a.archive, gamearchive.info_path(a.archive))
                 if os.path.isfile(winfs.long_path(p))]
        self._job = MoveThread(self.s, f"압축본 지우기: {name}", items, kind="games")
        self._job.done.connect(lambda _b, res: self._on_packed_deleted(name, res))
        self._job.failed.connect(lambda m: QMessageBox.critical(self, "오류", m))
        self._job.start()

    def _on_packed_deleted(self, name: str, res):
        from bangju.engine import counter

        self.refresh_packed()
        counter.instance().notify_changed_later("games")  # 모아 게임 탭의 📦 도 같이 맞춘다
        if res.failed:
            QMessageBox.warning(self, "압축본 지우기", "옮기지 못한 것:\n" + "\n".join(f"• {p}\n   {w}" for p, w in res.failed))
        else:
            self.status.setText(f"'{name}' 압축본을 보관함으로 옮겼어요. [기록]에서 되돌릴 수 있어요.")
        self.moved.emit()

    def unpack_archived(self, a):
        if a is None:
            QMessageBox.information(self, "풀기", "목록에서 풀 게임을 골라 주세요.")
            return
        if a.unpacked:
            QMessageBox.information(self, "풀기", f"이미 풀려 있어요:\n{a.path}")
            return
        need = int(a.info.get("size", 0))
        free = gamearchive._free(os.path.dirname(a.path.rstrip("\\/")))
        text = (f"'{a.info.get('name', '')}'을(를) 원래 위치에 풀까요?\n{a.path}\n\n"
                f"풀면 {fmt.size(need)}" + (f" · 남은 공간 {fmt.size(free)}" if free >= 0 else "")
                + "\n압축본은 그대로 둬요.")
        if QMessageBox.question(self, "풀기", text) != QMessageBox.StandardButton.Yes:
            return
        self._start_arc_job("games.unpack", {"archive": a.archive, "confirmed": True},
                            f"풀기 · {a.info.get('name', '')}")

    def change_archive_dir(self):
        d = QFileDialog.getExistingDirectory(self, "압축본을 둘 폴더 고르기", gamearchive.archive_dir())
        if not d:
            return
        try:
            gamearchive.set_archive_dir(d)
        except gamearchive.Refused as e:
            QMessageBox.warning(self, "압축본 폴더", e.message)
            return
        self.refresh_packed()

    # ---------- 세이브 백업·게임 지우기 ----------
    def backup_game(self, g: gamelib.Game):
        bdir = backup_dir(self.s)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            out, n = gamelib.backup_saves(g, bdir)
        except OSError as e:
            out, n = None, -1
            err = str(e)
        finally:
            QApplication.restoreOverrideCursor()
        if n < 0:
            QMessageBox.warning(self, "세이브 백업", f"백업하지 못했어요: {err}")
        elif not out:
            QMessageBox.information(self, "세이브 백업", "이 게임에서 세이브를 찾지 못했어요.")
        else:
            QMessageBox.information(self, "세이브 백업", f"세이브 {n}개를 백업했어요.\n{out}")

    def _selected_games(self) -> list[gamelib.Game]:
        return [g for it in self.game_list.selectedItems() if not it.isHidden() and (g := it.data(0, ROLE))]

    def _game_delete_pressed(self):
        games = self._selected_games()
        if len(games) == 1:
            self.delete_game(games[0])
        elif games:
            self.delete_games(games)

    @staticmethod
    def _needs_uninstaller(g: gamelib.Game) -> str:
        """폴더만 옮기면 안 되는 게임이면 까닭 (Steam·설치형). 하나씩 지울 때는 그 자리에서 안내한다."""
        if g.steam_managed and g.steam_appid:
            return "Steam이 설치한 게임"
        pf = [os.environ.get("ProgramFiles", "C:\\Program Files"), os.environ.get("ProgramFiles(x86)", "")]
        return "설치형 게임" if g.installer or winfs.under_any(g.path, pf) else ""

    def delete_games(self, games: list[gamelib.Game]):
        """1.11.0: 고른 게임 여러 개를 확인 한 번으로 차례대로. Steam·설치형은 빼고 따로 알려 준다."""
        if self.is_busy():
            QMessageBox.information(self, "게임 지우기", "다른 작업이 끝난 뒤에 다시 눌러 주세요.")
            return
        ok = [g for g in games if not self._needs_uninstaller(g)]
        skip = [(g, why) for g in games if (why := self._needs_uninstaller(g))]
        if not ok:
            QMessageBox.information(self, "게임 지우기", "고른 게임은 모두 Steam이나 설치 프로그램으로 깐 게임이에요.\n"
                                    "하나씩 골라 Delete를 누르면 맞는 방법을 알려 드려요.")
            return
        bdir = backup_dir(self.s)
        dlg = DeleteGamesDialog(ok, skip, bdir, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self._del_queue = list(ok)
        self._del_out = {"ok": 0, "bytes": 0, "saves": 0, "failed": []}
        self._del_opts = (bdir if dlg.backup.isChecked() else None, dlg.shortcuts.isChecked())
        self._del_total = len(ok)
        self._next_delete()

    def _next_delete(self):
        if not self._del_queue:
            o = self._del_out
            lines = [f"게임 {o['ok']:,}개를 보관함으로 옮겼어요 ({fmt.size(o['bytes'])}). [기록] 탭에서 되돌릴 수 있어요."]
            if o["saves"]:
                lines.append(f"세이브 {o['saves']:,}개를 백업했어요:\n{self._del_opts[0]}")
            if o["failed"]:
                lines.append("옮기지 못한 것:\n" + "\n".join(f"• {p}\n   {w}" for p, w in o["failed"][:10]))
            self.status.setText(lines[0])
            QMessageBox.information(self, "게임 지우기", "\n\n".join(lines))
            self.moved.emit()
            return
        g = self._del_queue.pop(0)
        bdir, cuts = self._del_opts
        self.status.setText(f"게임 지우는 중… {self._del_total - len(self._del_queue):,} / {self._del_total:,} · {g.name}")
        job = GameDeleteThread(self.s, g, bdir, gamelib.find_shortcuts(g.path, shortcut_dirs()) if cuts else [])
        got: list = []
        job.done.connect(got.append)
        job.failed.connect(lambda m: self._del_out["failed"].append((g.path, m)))
        job.finished.connect(lambda: self._one_deleted(g, got[0] if got else None))
        self._job = job
        job.start()

    def _one_deleted(self, g: gamelib.Game, out: dict | None):
        res = out["res"] if out else None
        if out:
            self._del_out["saves"] += out["saves"] or 0
        if res:
            self._del_out["failed"] += res.failed
            if not any(winfs.norm(p) == winfs.norm(g.path) for p, _w in res.failed):
                self._del_out["ok"] += 1
                self._del_out["bytes"] += res.bytes
                self._forget_game(g)
        self._done_job, self._job = self._job, None  # 끝나는 중인 스레드가 바로 지워지지 않게 잠깐 들고 있는다
        self._next_delete()

    def delete_game(self, g: gamelib.Game):
        if self.is_busy():
            QMessageBox.information(self, "게임 지우기", "다른 작업이 끝난 뒤에 다시 눌러 주세요.")
            return
        if g.steam_managed and g.steam_appid:
            box = QMessageBox(self)
            box.setWindowTitle("Steam 게임이에요")
            box.setIcon(QMessageBox.Icon.Information)
            box.setText(f"'{g.name}'은(는) Steam이 설치한 게임이에요.\n\n"
                        "폴더만 옮기면 Steam은 아직 설치된 줄 알아요. Steam에서 지워야 기록이 맞아요.\n"
                        "세이브가 Steam 클라우드에 없을 수도 있으니, 필요하면 [세이브 백업]을 먼저 해 두세요.")
            go = box.addButton("Steam에서 제거", QMessageBox.ButtonRole.AcceptRole)
            box.addButton("취소", QMessageBox.ButtonRole.RejectRole)
            util.mark_clicks(go)
            box.exec()
            if util.clicked_is(box, go):
                util.open_path(f"steam://uninstall/{g.steam_appid}")
            return
        pf = [os.environ.get("ProgramFiles", "C:\\Program Files"), os.environ.get("ProgramFiles(x86)", "")]
        if g.installer or winfs.under_any(g.path, pf):
            box = QMessageBox(self)
            box.setWindowTitle("설치형 게임이에요")
            box.setIcon(QMessageBox.Icon.Information)
            why = (f"'{g.name}'에는 제거 프로그램({os.path.basename(g.installer)})이 있어요."
                   if g.installer else f"'{g.name}'은(는) Program Files에 설치된 게임이에요.")
            box.setText(why + "\n\n설치형 게임은 폴더만 옮기면 레지스트리·시작 메뉴 등이 남아서, "
                        "[프로그램 지우기]에서 제거 프로그램으로 지우는 게 좋아요.\n"
                        "세이브는 [세이브 백업]으로 먼저 챙겨 둘 수 있어요.")
            go = box.addButton("[프로그램 지우기]에서 지우기", QMessageBox.ButtonRole.AcceptRole)
            box.addButton("닫기", QMessageBox.ButtonRole.RejectRole)
            util.mark_clicks(go)
            box.exec()
            if util.clicked_is(box, go):
                self.uninstallRequested.emit(g.path)
            return
        shortcuts = gamelib.find_shortcuts(g.path, shortcut_dirs())
        bdir = backup_dir(self.s)
        dlg = DeleteGameDialog(g, shortcuts, bdir, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self._job = GameDeleteThread(
            self.s, g, bdir if dlg.backup.isChecked() else None,
            shortcuts if dlg.shortcuts.isChecked() else [],
        )
        self._job.done.connect(lambda out: self._on_deleted(g, out))
        self._job.failed.connect(lambda m: QMessageBox.critical(self, "오류", m))
        self._job.finished.connect(QApplication.restoreOverrideCursor)
        self._job.start()

    def _on_deleted(self, g: gamelib.Game, out: dict):
        res = out["res"]
        lines = []
        if out["zip"]:
            lines.append(f"세이브 {out['saves']}개를 백업했어요:\n{out['zip']}")
        if res and res.ok:
            lines.append(f"게임 폴더{'와 바로가기' if res.ok > 1 else ''}를 보관함으로 옮겼어요 ({fmt.size(res.bytes)}). "
                         "[기록] 탭에서 되돌릴 수 있어요.")
            self._forget_game(g)
        if res and res.failed:
            lines.append("옮기지 못한 것:\n" + "\n".join(f"• {p}\n   {why}" for p, why in res.failed[:10]))
        QMessageBox.information(self, "게임 지우기", "\n\n".join(lines) or "아무것도 옮기지 않았어요.")
        self.moved.emit()

    def _forget_game(self, g: gamelib.Game):
        r = self.result
        if not r:
            return
        k = winfs.norm(g.path)
        r.lib.games = [x for x in r.lib.games if winfs.norm(x.path) != k]
        r.pairs = [p for p in r.pairs if k not in (winfs.norm(p.a.path), winfs.norm(p.b.path))]
        for m in r.matches:
            if m.folder and winfs.norm(m.folder) == k:
                m.folder, m.coverage, m.count_coverage = None, 0.0, 0.0
        self._refresh_views()
        self.cleared.emit("지운 게임은 [기록] 탭에서 되돌릴 수 있어요.")

    def _delete_pair_side(self):
        rows = [it for it in self.pair_list.selectedItems()
                if isinstance(it.data(0, ROLE), gamelib.Game) and not it.isHidden()]
        if not rows:
            QMessageBox.information(self, "게임 지우기", "목록에서 지울 쪽 게임(아래 두 줄 중 하나)을 골라 주세요.")
            return
        # 1.11.0: 끌어서 고르면 두 쪽이 같이 골라지기 쉽다 → 한 묶음에서 다 지우는 일은 막는다
        both = {id(it.parent()) for i, it in enumerate(rows) if any(o.parent() is it.parent() for o in rows[:i])}
        if both:
            QMessageBox.warning(self, "게임 지우기", f"두 쪽을 모두 고른 묶음이 {len(both):,}개 있어요.\n"
                                "그대로 지우면 그 게임이 하나도 안 남아요. 한 묶음에서 지울 쪽 하나만 골라 주세요.\n"
                                "(Ctrl을 누른 채 눌러서 하나씩 고를 수 있어요)")
            return
        games = list({winfs.norm(g.path): g for g in (it.data(0, ROLE) for it in rows)}.values())
        # 1.23.0: 남길 쪽이 그 자리에 게임으로 있을 때만 (찾은 뒤에 지웠거나 옮겼을 수 있다)
        going = [g.path for g in games]
        for it in rows:
            top, g = it.parent(), it.data(0, ROLE)
            keep = next(o for i in range(top.childCount()) if (o := top.child(i).data(0, ROLE)) is not g)
            why = gamejob.other_side(g.path, keep.path, going)
            if why:
                QMessageBox.warning(self, "게임 지우기", f"'{g.name}': {why}.\n{keep.path}")
                return
        if len(games) == 1:
            self.delete_game(games[0])
        else:
            self.delete_games(games)

    # ---------- 압축파일 정리 ----------
    def _arc_items(self):
        for i in range(self.arc_list.topLevelItemCount()):
            yield self.arc_list.topLevelItem(i)

    def _checked_arcs(self, hidden: bool = False) -> list[gamelib.ArchiveMatch]:
        """체크한 압축파일. 찾기 칸에 걸러져 안 보이는 줄은 빼서, 안 보이는 것이 지워지지 않게 한다 (1.5.1)."""
        return [it.data(0, ROLE) for it in self._arc_items()
                if it.flags() & Qt.ItemFlag.ItemIsUserCheckable and it.checkState(0) == Qt.CheckState.Checked
                and (hidden or not it.isHidden())]

    def _check_arcs(self, statuses: set[str]):
        self.arc_list.blockSignals(True)
        for it in self._arc_items():
            if it.flags() & Qt.ItemFlag.ItemIsUserCheckable and not it.isHidden():
                on = it.data(0, ROLE).status in statuses
                it.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.arc_list.blockSignals(False)
        self._update_arc_selection()

    def _update_arc_selection(self):
        sel = self._checked_arcs()
        self.arc_sel.setText(f"고른 것: {len(sel):,}개 · {fmt.size(sum(m.archive.size for m in sel))}" if sel else "")
        self.btn_arc.setEnabled(bool(sel) and not self.is_busy())

    def _arc_delete_pressed(self):
        """Delete 키 (1.6.0): 체크한 압축파일 또는 파란 줄 (덜 풀린 것도 고를 수 있고, 그때는 주의를 보여 준다)."""
        if self.is_busy():
            return
        picked = [it.data(0, ROLE) for it in self.arc_list.selectedItems() if not it.isHidden()]
        sel = util.pick_for_delete(self, self._checked_arcs(), picked, "개", "압축파일 지우기",
                                   key=lambda m: m.archive.path)
        if sel:
            self._clean_archives(sel)

    def _clean_archives(self, chosen: list | None = None):
        sel = chosen or self._checked_arcs()
        if not sel:
            return
        almost = sum(1 for m in sel if m.status in ("almost", "partial"))
        only = [m for m in sel if m.status == "none"]
        msg = (f"압축파일 {len(sel):,}개({fmt.size(sum(m.archive.size for m in sel))})를 보관함으로 옮길까요?\n"
               "풀린 폴더는 그대로 둬요. [기록] 탭에서 되돌릴 수 있어요.")
        if almost:
            msg += f"\n\n그중 {almost}개는 다 풀린 게 아니에요 (폴더에 없는 파일이 있어요)."
        if only:
            msg += (f"\n\n⚠ {len(only):,}개는 풀린 폴더를 찾지 못했어요. 압축파일에만 있는 것일 수 있어요:\n"
                    + "\n".join(f"• {os.path.basename(m.archive.path)}" for m in only[:8]))
        if QMessageBox.question(self, "압축파일 지우기", msg) != QMessageBox.StandardButton.Yes:
            return

        def check():  # 옮기기 직전에 풀린 폴더가 그대로인지 다시 본다 (1.23.0)
            from bangju.engine.menu.games import _hold_block

            go, stay = gamejob.check_archives(sel, blocked=_hold_block)
            return gamejob.archive_items(go), stay

        self._job = MoveThread(self.s, "압축파일 지우기", [], kind="games", check=check)
        self._job.done.connect(lambda _b, res: self._on_archives_moved(sel, res))
        self._job.failed.connect(lambda m: QMessageBox.critical(self, "오류", m))
        self._job.finished.connect(self._update_arc_selection)
        self.btn_arc.setEnabled(False)
        self._job.start()

    def _on_archives_moved(self, sel, res):
        failed = {p for p, _ in res.failed}
        moved = {winfs.norm(m.archive.path) for m in sel if m.archive.path not in failed}
        if self.result:
            self.result.matches = [m for m in self.result.matches if winfs.norm(m.archive.path) not in moved]
            self.result.lib.archives = [a for a in self.result.lib.archives if winfs.norm(a.path) not in moved]
        self._refresh_views()
        msg = f"압축파일 {res.ok:,}개({fmt.size(res.bytes)})를 보관함으로 옮겼어요. [기록] 탭에서 되돌릴 수 있어요."
        if res.failed:
            msg += "\n\n옮기지 못한 파일:\n" + "\n".join(f"• {p}\n   {why}" for p, why in res.failed[:10])
        QMessageBox.information(self, "압축파일 지우기", msg)
        self.moved.emit()


class GamePanel(QWidget):
    """오른쪽 패널: 고른 게임·압축파일·두 벌의 자세한 정보와 버튼."""

    deleteGame = Signal(object)
    backupGame = Signal(object)
    archiveGame = Signal(object)  # 1.5.0
    infoAction = Signal(str, object)  # 1.6.0: setup·find·pick·ok·clear

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(200)
        self._game: gamelib.Game | None = None
        self._match = None
        self._pair = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        self.heading = QLabel("게임 관리")
        f = self.heading.font()
        f.setPointSizeF(f.pointSizeF() * 1.2)
        f.setBold(True)
        self.heading.setFont(f)
        self.heading.setWordWrap(True)
        lay.addWidget(self.heading)
        self.body = QTextBrowser()
        self.body.setOpenLinks(False)  # 1.5.0: 세이브 위치 [열기] 링크는 직접 처리
        self.body.anchorClicked.connect(self._on_link)
        self._places: list = []
        # 1.1.3: 본문과 아래(버튼·AI) 사이 경계선을 끌어 높이를 바꾼다
        lower = QWidget()
        lower_l = QVBoxLayout(lower)
        lower_l.setContentsMargins(0, 0, 0, 0)
        row = util.FlowLayout()
        self.btns = {}
        for key, text in (("open", "폴더 열기"), ("run", "게임 실행"), ("backup", "세이브 백업"),
                          ("archive", "압축 보관…"), ("delete", "게임 지우기…"), ("reveal", "폴더에서 보기"),
                          ("del_a", "위 게임 지우기…"), ("del_b", "아래 게임 지우기…")):
            b = QPushButton(text)
            b.clicked.connect(lambda _c=False, k=key: self._click(k))
            row.addWidget(b)
            self.btns[key] = b
        lower_l.addLayout(row)
        self.ai = AskAIBox()
        lower_l.addWidget(self.ai)
        lower_area = util.scrollable(lower)
        lower_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        lower_area.setMinimumHeight(40)
        self.split = util.vsplit(None, "", self.body, lower_area, stretch=(1, 0))
        lay.addWidget(self.split, 1)
        self.show_empty()

    def _buttons(self, *keys):
        for k, b in self.btns.items():
            b.setVisible(k in keys)

    def show_empty(self, text: str = "왼쪽 목록에서 게임을 누르면 여기에 자세한 정보가 나와요."):
        self._game = self._match = self._pair = None
        self.heading.setText("게임 관리")
        self.body.setHtml(f"<p style='color:#57606a'>{html.escape(text)}</p>")
        self._buttons()
        self.ai.clear()

    def show_game(self, g: gamelib.Game, result: GameScanResult):
        self._game, self._match, self._pair = g, None, None
        self.heading.setText(g.name)
        e = html.escape
        rows = [("엔진", g.engine), ("받은 곳", g.platform + (f" (앱 {g.steam_appid})" if g.steam_appid else "")), ("용량", f"{fmt.size(g.size)} · 파일 {g.files:,}개"),
                ("마지막 세이브", fmt.when(g.last_save) if g.last_save else "세이브를 찾지 못했어요"),
                ("마지막으로 바뀐 날", fmt.when(g.mtime) if g.mtime else ""), ("위치", g.path)]
        if g.name != g.folder_name:
            rows.insert(0, ("폴더 이름", g.folder_name))
        table = "".join(f"<tr><td style='color:#57606a;padding-right:10px' valign='top'>{e(k)}</td>"
                        f"<td>{e(v)}</td></tr>" for k, v in rows if v)
        parts = [f"<table cellspacing='0' cellpadding='2'>{table}</table>"]
        self._rec = {"path": g.path, "name": g.name, "folder": g.folder_name, "exe": g.exe or ""}
        parts.append(games_info.info_html(g.path, self._rec))
        parts.append(self._saves_html(g))
        parts.append(self._archive_html(g))
        k = winfs.norm(g.path)
        arcs = [m for m in result.matches if m.folder and winfs.norm(m.folder) == k]
        if arcs:
            parts.append("<h4>이 게임의 압축파일</h4><ul>" + "".join(
                f"<li>{e(os.path.basename(m.archive.path))} ({fmt.size(m.archive.size)}) — "
                f"{STATUS_TEXT[m.status]}</li>" for m in arcs) + "</ul>")
        pairs = [p for p in result.pairs if k in (winfs.norm(p.a.path), winfs.norm(p.b.path))]
        if pairs:
            items = []
            for p in pairs:
                other = p.b if winfs.norm(p.a.path) == k else p.a
                items.append(f"<li>{e(other.path)} ({p.similarity * 100:.0f}% 같음)</li>")
            parts.append("<h4>거의 같은 게임 폴더가 또 있어요</h4><ul>" + "".join(items) + "</ul>")
        if g.installer:
            parts.append("<p style='color:#9a6700'><b>설치형 게임이에요.</b> 제거 프로그램이 있어서, "
                         "[프로그램 지우기]에서 지우는 게 좋아요.</p>")
        if g.steam_managed:
            parts.append("<p style='color:#9a6700'><b>Steam이 설치한 게임이에요.</b> 지울 때는 Steam에서 제거해요.</p>")
        if g.notable:
            parts.append("<h4>엔진을 알아보지 못했어요</h4><p style='color:#57606a'>폴더 안 대표 파일: "
                         + e(", ".join(g.notable)) + "<br>이 파일 이름을 알려 주면 다음 버전에서 엔진을 알아보게 할 수 있어요.</p>")
        self.body.setHtml("".join(parts))
        self.ai.set_subject("game", {
            "제목": g.name, "폴더 이름": g.folder_name, "경로": g.path, "엔진": g.engine_label, "용량": fmt.size(g.size),
            "파일 수": f"{g.files:,}", "세이브 파일 수": len(g.saves), "대표 파일": g.notable,
        }, search=g.name)
        keys = ["open", "backup", "archive", "delete"] + (["run"] if g.exe else [])
        self._buttons(*keys)
        self.btns["backup"].setEnabled(bool(g.saves))

    def _saves_html(self, g: gamelib.Game) -> str:
        """1.5.0: 세이브가 있는 자리 (게임 폴더 밖까지) — 곳마다 크기·바뀐 때·확실한 정도·[열기]."""
        e = html.escape
        try:
            self._places = gamesaves.save_places(g, _save_index())
        except OSError:
            self._places = []
        if not self._places:
            return "<h4>세이브 위치</h4><p style='color:#57606a'>세이브 위치를 찾지 못했어요.</p>"
        rows = []
        for i, p in enumerate(self._places):
            sure = ("<span style='color:#1a7f37'>확실</span>" if p.sure == gamesaves.SURE
                    else "<span style='color:#9a6700'>아마</span>")
            info = "레지스트리" if p.registry else f"{fmt.size(p.size)} · 파일 {p.files:,}개"
            if p.mtime:
                info += f" · {fmt.when(p.mtime)}"
            link = "" if p.registry else f" <a href='save:{i}'>열기</a>"
            rows.append(f"<li><b>{e(p.where)}</b> {sure}{link}<br><span style='color:#57606a'>{e(p.path)}<br>"
                        f"{e(info)} — {e(p.how)}</span></li>")
        return f"<h4>세이브 위치 {len(self._places)}곳</h4><ul>" + "".join(rows) + "</ul>"

    def _archive_html(self, g: gamelib.Game) -> str:
        e = html.escape
        a = gamearchive.find_for_folder(g.path, [gamearchive.archive_dir()] if gamearchive.archive_dir() else [])
        if a is not None:
            return (f"<h4>압축본이 있어요</h4><p>{e(a.archive)}<br><span style='color:#57606a'>"
                    "다시 압축 보관하면 바뀐 파일(세이브 등)만 넣고 게임 폴더는 보관함으로 옮겨요.</span></p>")
        why = gamearchive.block_reason(g, check_running=False)
        if why:
            return f"<p style='color:#57606a'><b>압축 보관이 안 돼요.</b> {e(why)}</p>"
        return ""

    def _on_link(self, url):
        t = url.toString()
        if t.startswith("info:") and self._game:
            self.infoAction.emit(t[5:], self._game)
        elif self._game and games_info.open_link(t, self._rec):
            return
        elif t.startswith("save:"):
            try:
                p = self._places[int(t[5:])]
            except (ValueError, IndexError):
                return
            util.open_path(p.path)

    def show_archive(self, m: gamelib.ArchiveMatch):
        self._game, self._match, self._pair = None, m, None
        e = html.escape
        self.heading.setText(os.path.basename(m.archive.path))
        rows = [("크기", fmt.size(m.archive.size)), ("상태", STATUS_TEXT[m.status]), ("위치", m.archive.path)]
        if m.folder:
            pct = int(m.coverage * 1000) / 10  # 반올림하면 99.95%가 100%로 보이므로 내림
            rows += [("풀린 폴더", m.folder),
                     ("풀린 정도", f"파일 {m.matched_files:,} / {m.total_files:,}개 · 용량 {pct:.1f}%")]
            if m.encoding and m.encoding != "utf-8":
                rows.append(("파일 이름", {"cp932": "일본어(Shift-JIS)", "cp949": "한국어(CP949)"}.get(m.encoding, m.encoding)))
        table = "".join(f"<tr><td style='color:#57606a;padding-right:10px' valign='top'>{e(k)}</td>"
                        f"<td>{e(v)}</td></tr>" for k, v in rows)
        parts = [f"<table cellspacing='0' cellpadding='2'>{table}</table>"]
        if m.status == "full":
            parts.append("<p>압축 안의 파일이 모두 풀린 폴더에 똑같이 있어요. 압축파일을 지워도 게임은 그대로예요.</p>")
        elif m.missing:
            parts.append("<h4>풀린 폴더에 없거나 크기가 다른 파일</h4><ul>"
                         + "".join(f"<li>{e(x)}</li>" for x in m.missing[:15]) + "</ul>"
                         + "<p style='color:#57606a'>패치를 덮어썼거나 일부만 풀었을 수 있어요.</p>")
        if m.note:
            parts.append(f"<p style='color:#9a6700'>{e(m.note)}</p>")
        self.body.setHtml("".join(parts))
        self._buttons("reveal")
        self.ai.clear()

    def show_pair(self, p: gamelib.GamePair):
        self._game, self._match, self._pair = None, None, p
        e = html.escape
        self.heading.setText(f"{p.similarity * 100:.0f}% 같은 게임 폴더 두 개")

        def side(label, g):
            save = fmt.when(g.last_save) if g.last_save else "세이브 없음"
            return (f"<h4>{label}: {e(g.name)}</h4><p>{fmt.size(g.size)} · 마지막 세이브 {e(save)}<br>"
                    f"<span style='color:#57606a'>{e(g.path)}</span></p>")

        newer = p.a if p.a.last_save >= p.b.last_save else p.b
        tip = (f"<p><b>세이브가 더 최근인 쪽은 '{e(newer.name)}'</b>({e(newer.path)})이에요.</p>"
               if (p.a.last_save or p.b.last_save) else "")
        diff = (f"<p>같은 파일 {p.same:,}개 · 이름은 같고 내용이 다른 파일 {p.changed:,}개 · "
                f"위에만 {p.only_a:,}개 · 아래에만 {p.only_b:,}개</p>")
        ex = ("<h4>다른 파일 예</h4><ul>" + "".join(f"<li>{e(x)}</li>" for x in p.examples) + "</ul>") if p.examples else ""
        self.body.setHtml(side("위", p.a) + side("아래", p.b) + diff + tip + ex)
        self._buttons("del_a", "del_b")
        self.ai.clear()

    def _click(self, key: str):
        g = self._game
        if key == "open" and g:
            util.open_path(g.path)
        elif key == "run" and g and g.exe:
            util.open_path(g.exe)
        elif key == "backup" and g:
            self.backupGame.emit(g)
        elif key == "delete" and g:
            self.deleteGame.emit(g)
        elif key == "archive" and g:
            self.archiveGame.emit(g)
        elif key == "reveal" and self._match:
            util.reveal(self._match.archive.path)
        elif key in ("del_a", "del_b") and self._pair:
            self.deleteGame.emit(self._pair.a if key == "del_a" else self._pair.b)
