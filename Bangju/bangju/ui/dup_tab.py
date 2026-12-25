"""중복 찾기 탭."""

from __future__ import annotations

import os
import subprocess

from PySide6.QtCore import QEvent, QFileInfo, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtCore import QItemSelection, QItemSelectionModel
from PySide6.QtGui import QAction, QFont, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFileDialog, QFileIconProvider, QFrame, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
    QListWidget, QListWidgetItem, QMenu, QMessageBox, QProgressBar, QProgressDialog, QPushButton, QSpinBox,
    QStackedWidget, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from bangju.core import audiocheck, audiofine, dupjob, explain, filetypes, fmt, similar, winfs
from bangju.core.dupes import DuplicateGroup
from bangju.core.journal import MoveItem
from bangju.paths import find_tool, refresh_tools
from bangju.settings import Settings
from bangju.ui import thumbs, util
from bangju.ui.gallery import GalleryView, ViewSwitch
from bangju.ui.workers import FineThread, MoveThread, ScanOutcome, ScanThread, assess_all

ROLE = Qt.ItemDataRole.UserRole
COLS = ["파일", "안전도", "유사도", "크기", "해상도·길이", "수정한 날짜", "위치"]


class ConfirmDialog(QDialog):
    """정리하기 전 마지막 확인. 머리글을 누르면 정렬하고, 열 폭은 경계선을 끌어 바꾼다."""

    def __init__(self, rows: list[tuple[str, int, str, str]], quarantine_name: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("지우기 전에 확인")
        self.resize(920, 520)
        lay = QVBoxLayout(self)
        total = sum(r[1] for r in rows)
        roots = sorted({os.path.join(r[3], quarantine_name) for r in rows})
        danger = sum(1 for r in rows if r[2] == "danger")
        caution = sum(1 for r in rows if r[2] == "caution")
        msg = (
            f"<b>파일 {len(rows):,}개 ({fmt.size(total)})</b>를 아래 폴더로 옮겨요.<br>"
            f"{'<br>'.join(roots)}<br><br>"
            "바로 지우지 않고 보관함으로 옮겨요. [기록] 탭에서 언제든 되돌릴 수 있어요."
        )
        if danger:
            msg += f"<br><br><span style='color:#cf222e'><b>위험한 파일 {danger}개</b>가 들어 있어요.</span>"
        if caution:
            msg += f"<br><span style='color:#9a6700'>'주의' 파일 {caution}개가 들어 있어요.</span>"
        label = QLabel(msg)
        label.setWordWrap(True)
        lay.addWidget(label)
        hint = QLabel("머리글(파일 이름·크기·안전도·위치)을 누르면 정렬돼요. 열 사이 경계선을 끌면 폭이 바뀌어요. "
                      "두 번 누르면 탐색기에서 그 파일을 보여 줘요.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#57606a")
        lay.addWidget(hint)
        tree = QTreeWidget()
        util.no_delete_key(tree, "지우기 전에 확인하는 목록")
        util.no_drag_select(tree, "보기만 하는 목록")
        tree.setHeaderLabels(["파일 이름", "크기", "안전도", "위치"])
        tree.setRootIsDecorated(False)
        tree.setAlternatingRowColors(True)
        tree.setTextElideMode(Qt.TextElideMode.ElideMiddle)  # 잘려도 앞뒤(확장자)가 보이게
        for path, size, level, _root in rows:
            it = util.SortItem([os.path.basename(path), fmt.size(size), explain.RISK_LABEL[level],
                                os.path.dirname(path)])
            it.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            it.setForeground(2, util.risk_color(level))
            it.setToolTip(0, path)
            it.setToolTip(3, path)
            it.setData(0, ROLE, path)
            util.set_sort_keys(it, {0: os.path.basename(path).casefold(), 1: size,
                                    2: util.RISK_RANK.get(level, 9), 3: os.path.dirname(path).casefold()})
            tree.addTopLevelItem(it)
        h = tree.header()
        h.setStretchLastSection(True)
        for c in range(4):
            h.setSectionResizeMode(c, QHeaderView.ResizeMode.Interactive)
        h.resizeSection(0, 340)
        h.resizeSection(1, 90)
        h.resizeSection(2, 60)
        self.sorter = util.HeaderSorter(tree, first_desc={1})
        tree.itemDoubleClicked.connect(lambda it, _c: util.reveal(it.data(0, ROLE)))
        lay.addWidget(tree, 1)
        buttons = QDialogButtonBox()
        ok = buttons.addButton("지우기", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("취소", QDialogButtonBox.ButtonRole.RejectRole)
        util.primary(ok)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)


class DupTab(QWidget):
    fileSelected = Signal(object, object, bool, object)  # FileEntry, 그룹, 남길 파일 여부, 위험도
    selectionCleared = Signal(str)
    moved = Signal()

    def __init__(self, settings: Settings, kb: explain.Knowledge,
                 thumb_service: thumbs.ThumbnailService, parent=None):
        super().__init__(parent)
        self.s = settings
        self.kb = kb
        self.thumbs = thumb_service
        self.thumbs.ready.connect(self._on_thumb_ready)
        self._thumb_items: dict[str, list[QTreeWidgetItem]] = {}
        self._type_icons: dict[str, object] = {}
        self._icon_provider = QFileIconProvider()
        self._thumb_timer = QTimer(self)
        self._thumb_timer.setSingleShot(True)
        self._thumb_timer.setInterval(120)
        self._thumb_timer.timeout.connect(self._request_visible_thumbs)
        self.groups: list[DuplicateGroup] = []
        self.by_id: dict[int, DuplicateGroup] = {}
        self.risks: dict[str, explain.RiskAssessment] = {}
        self._updating = False
        self._scan: ScanThread | None = None
        self._move: MoveThread | None = None
        self._fine: FineThread | None = None  # 1.1.12: 고른 것 정밀 검사
        self._outcome: ScanOutcome | None = None  # 기준을 바꿔 다시 묶을 때 쓴다
        self._moved: set[str] = set()
        self._regroup_timer = QTimer(self)
        self._regroup_timer.setSingleShot(True)
        self._regroup_timer.setInterval(400)
        self._regroup_timer.timeout.connect(self._regroup)

        lay = QVBoxLayout(self)

        # ----- 검사 설정 -----
        box = QGroupBox("검사할 폴더")
        bl = QVBoxLayout(box)
        row = QHBoxLayout()
        self.folders = QListWidget()
        util.drag_select(self.folders)
        self.folders.setMaximumHeight(90)
        self.folders.setToolTip(
            "여러 폴더를 넣으면 폴더끼리도 비교해요.\n"
            "오른쪽 클릭 → '이 폴더 파일을 남기기'로 정하면, 같은 파일이 다른 폴더에 있을 때 이 폴더 쪽을 남겨요."
        )
        self.folders.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.folders.customContextMenuRequested.connect(self._folder_menu)
        for path in self.s.scan_folders:
            self._add_folder_item(path)
        row.addWidget(self.folders, 1)
        col = QVBoxLayout()
        b_add = QPushButton("폴더 추가…")
        b_del = QPushButton("빼기")
        b_add.clicked.connect(self._add_folder)
        b_del.clicked.connect(self._remove_folder)
        util.delete_key(self.folders, self._remove_folder)  # 1.1
        col.addWidget(b_add)
        col.addWidget(b_del)
        col.addStretch(1)
        row.addLayout(col)
        bl.addLayout(row)

        # 창이 좁으면 다음 줄로 넘어가도록 묶음 단위로 배치한다
        opts = util.FlowLayout(spacing=12)

        def pair(*widgets):
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            for x in widgets:
                h.addWidget(x)
            return w

        self.kind = QComboBox()
        for key, (label, _k) in filetypes.SCAN_KINDS.items():
            self.kind.addItem(label, key)
        idx = self.kind.findData(self.s.scan_kind)
        self.kind.setCurrentIndex(max(idx, 0))
        opts.addWidget(pair(QLabel("찾을 파일"), self.kind))
        self.min_size = QDoubleSpinBox()
        self.min_size.setRange(0, 1_000_000)
        self.min_size.setDecimals(1)
        self.min_size.setSuffix(" MB")
        self.min_size.setValue(self.s.min_size_mb)
        opts.addWidget(pair(QLabel("최소 크기"), self.min_size))
        self.compare = QComboBox()
        self.compare.addItem("완전 중복만", "exact")
        self.compare.addItem("비슷한 것까지", "similar")
        self.compare.setCurrentIndex(max(self.compare.findData(self.s.compare_level), 0))
        self.compare.setToolTip("비슷한 것까지: 해상도·화질·형식만 다른 같은 영상·이미지·소리 파일도 찾아요.\n"
                                "소리 파일(mp3·wav·flac 등)은 '찾을 파일'을 '음악·소리'나 '모든 파일'로 고르세요.")
        opts.addWidget(pair(QLabel("비교"), self.compare))
        self.th_label = QLabel("유사도 기준")
        self.threshold = QSpinBox()
        self.threshold.setRange(70, 100)
        self.threshold.setSuffix(" %")
        self.threshold.setValue(self.s.similar_threshold)
        self.threshold.setToolTip(
            "이 값 이상 닮으면 같은 내용으로 묶어요. 검사가 끝난 뒤 바꾸면 다시 검사하지 않고 바로 다시 묶어요."
        )
        self.threshold.valueChanged.connect(self._on_threshold)
        self.compare.currentIndexChanged.connect(self._on_compare_changed)
        opts.addWidget(pair(self.th_label, self.threshold))
        self.audio = QCheckBox("소리도 비교")
        self.audio.setChecked(self.s.compare_audio)
        self.audio.setToolTip("비슷한 영상으로 묶인 것은 소리도 들어 봐요(오디오 트랙 수·언어·내용).\n"
                              "더빙·해설이 다른 버전이나 오디오 트랙이 더 많은 버전이면 '주의'로 두고 자동으로 고르지 않아요.\n"
                              "묶인 짝은 소리를 처음부터 끝까지 맞대 봐서, 효과음·대사가 다른 버전을 가려내요.\n"
                              "정밀 검사(처음부터 끝까지 맞대 보기)는 옆의 '소리 정밀 검사'를 켜거나, 결과에서 고른 줄만 할 수 있어요.")
        opts.addWidget(self.audio)
        self.fine_audio = QCheckBox("소리 정밀 검사")  # 1.1.12: 기본 꺼짐
        self.fine_audio.setChecked(self.s.fine_audio)
        self.fine_audio.setToolTip(
            "켜면 검사할 때 비슷한 소리·영상으로 묶인 짝의 소리를 처음부터 끝까지 맞대 봐요.\n"
            "효과음·대사가 다른 버전을 가려내요(소리 파일은 같은 녹음끼리 다시 나누고, 영상은 '소리 일부 다름'으로 표시).\n"
            "느려요(30분짜리 한 쌍에 몇 초). 꺼 두고, 결과에서 줄을 고른 뒤 [고른 줄 정밀 검사]로 필요한 것만 해도 돼요.\n"
            "한 번 잰 결과는 저장해 둬서 다음 검사 때 그대로 써요.")
        opts.addWidget(self.fine_audio)
        self.audio.toggled.connect(lambda _on: self._on_compare_changed())
        self._on_compare_changed()
        self.btn_scan = QPushButton("검사 시작")
        util.primary(self.btn_scan)
        self.btn_stop = QPushButton("중지")
        self.btn_stop.setEnabled(False)
        self.btn_scan.clicked.connect(self.start_scan)
        self.btn_stop.clicked.connect(self.stop_scan)
        opts.addWidget(pair(self.btn_scan, self.btn_stop))
        bl.addLayout(opts)

        prow = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setMaximumHeight(10)
        self.progress.hide()
        self.status = QLabel("폴더를 추가하고 [검사 시작]을 누르세요.")
        self.status.setStyleSheet("color:#57606a")
        prow.addWidget(self.status, 1)
        prow.addWidget(self.progress, 1)
        bl.addLayout(prow)
        self.where = util.ElidedLabel("")  # 1.1: 지금 보고 있는 폴더·파일 (1.1.1: 길면 가운데를 줄임, 화면 폭은 그대로)
        self.where.setStyleSheet("color:#57606a")
        self.where.hide()
        bl.addWidget(self.where)
        lay.addWidget(box)

        # ----- ffmpeg 안내 -----
        self.ff_banner = QFrame()
        self.ff_banner.setObjectName("ffBanner")
        self.ff_banner.setStyleSheet(
            "#ffBanner { background:#fff8c5; border:1px solid #d4a72c; border-radius:6px; }"
        )
        fb = QHBoxLayout(self.ff_banner)
        fb.setContentsMargins(10, 6, 10, 6)
        self.ff_label = QLabel(
            "영상 썸네일·길이·해상도와 비슷한 영상 찾기에는 ffmpeg가 필요해요. 완전 중복 찾기는 ffmpeg 없이도 돼요."
        )
        self.ff_label.setWordWrap(True)
        fb.addWidget(self.ff_label, 1)
        self.btn_ff_install = QPushButton("ffmpeg 설치하기")
        if os.name != "nt":  # 1.11.0: 자리를 잡기 전에 setVisible(True)를 부르면 작은 창으로 잠깐 뜬다
            self.btn_ff_install.hide()
        self.btn_ff_install.clicked.connect(self._install_ffmpeg)
        btn_ff_check = QPushButton("다시 확인")
        btn_ff_check.clicked.connect(self._recheck_ffmpeg)
        fb.addWidget(self.btn_ff_install)
        fb.addWidget(btn_ff_check)
        lay.addWidget(self.ff_banner)
        self.ff_banner.setVisible(not self._has_ffmpeg())

        # ----- 결과 -----
        self.summary = QLabel("")
        f = self.summary.font()
        f.setBold(True)
        self.summary.setFont(f)
        lay.addWidget(self.summary)  # 1.1.1: 요약은 한 줄 전체, 아래 칸들은 좁으면 다음 줄로
        srow = util.FlowLayout(spacing=10)
        self.view_filter = QComboBox()
        for label, key in (("전체", "all"), ("주의만", "caution"), ("위험만", "danger"), ("안전만", "safe"),
                           ("체크한 것만", "checked"), ("체크 안 한 것만", "unchecked"),
                           ("소리 묶음만", "k:audio"), ("영상 묶음만", "k:video"), ("이미지 묶음만", "k:image"),
                           ("정밀 검사 안 한 것만", "unfine")):
            self.view_filter.addItem(label, key)
        self.view_filter.setToolTip("고른 것만 목록에 보여 줘요. 체크(선택)는 그대로 남아요.\n"
                                    "'소리·영상·이미지 묶음만'은 남길 파일(★)의 종류로 묶음째 걸러요.\n"
                                    "'정밀 검사 안 한 것만'은 소리 정밀 검사를 아직 안 한 비슷한 소리·영상 묶음이에요.")
        self.view_filter.currentIndexChanged.connect(lambda _i: self._apply_filter())
        srow.addWidget(util.pair(QLabel("보기"), self.view_filter))
        # 1.1.12: 줄 고르기(파란색, Ctrl·Shift+클릭) — 체크(지울 것)와는 따로
        self.btn_pick_all = QPushButton("보이는 줄 모두 고르기")
        self.btn_pick_all.setToolTip("지금 목록에 보이는 줄을 모두 파란색으로 골라요 (Ctrl+A). 체크(지울 것)는 바뀌지 않아요.\n"
                                     "[보기]로 먼저 걸러 두면 그 줄만 골라요.")
        self.btn_pick_all.clicked.connect(self.pick_visible)
        self.btn_fine = QPushButton("고른 줄 정밀 검사")
        self.btn_fine.setToolTip("파란색으로 고른 줄이 든 비슷한 소리·영상 묶음의 소리를 처음부터 끝까지 맞대 봐요.\n"
                                 "여러 줄은 Ctrl·Shift+클릭이나 [보이는 줄 모두 고르기]로 골라요. 끝나면 그 묶음만 다시 그려요.")
        self.btn_fine.clicked.connect(lambda: self.fine_check_selected())
        srow.addWidget(util.pair(self.btn_pick_all, self.btn_fine))
        self.show_keeper = QCheckBox("★ 남길 파일도 같이")
        self.show_keeper.setChecked(True)
        self.show_keeper.setToolTip("걸러 볼 때도 그룹마다 남길 파일(★)을 같이 보여 줘서 비교할 수 있게 해요.")
        self.show_keeper.toggled.connect(lambda _on: self._apply_filter())
        srow.addWidget(self.show_keeper)
        self.show_thumbs = QCheckBox("썸네일 보기")
        self.show_thumbs.setChecked(self.s.show_thumbs)
        self.show_thumbs.toggled.connect(self._toggle_thumbs)
        srow.addWidget(self.show_thumbs)
        self.view_mode = ViewSwitch(self.s, "dup")
        srow.addWidget(util.pair(QLabel("보는 방식"), self.view_mode))
        # 1.1.2: 걸러 본 개수 글은 맨 끝에 (글이 바뀌어도 다른 칸이 움직이지 않게)
        self.filter_info = QLabel("")
        self.filter_info.setStyleSheet("color:#9a6700")
        srow.addWidget(self.filter_info)
        lay.addLayout(srow)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(COLS)
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(False)
        self.tree.setMinimumHeight(200)
        self.tree.setIconSize(thumbs.SMALL if self.s.show_thumbs else QSize(16, 16))
        self.tree.setToolTip("")
        util.drag_select(self.tree, many=self._check_many)  # 1.1.12 여러 줄 고르기, 1.11.0 체크 한꺼번에
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._context_menu)
        self.tree.itemChanged.connect(self._on_item_changed)
        self.tree.currentItemChanged.connect(self._on_current)
        self.tree.itemDoubleClicked.connect(self._on_double_click)
        self.tree.itemExpanded.connect(lambda _i: self._thumb_timer.start())
        self.tree.verticalScrollBar().valueChanged.connect(lambda _v: self._thumb_timer.start())
        self.tree.viewport().installEventFilter(self)
        self.tree.installEventFilter(self)  # 1.1.12: Ctrl+A는 보이는 줄만
        # 머리글을 누르면 정렬: 그룹끼리, 그룹 안의 파일끼리 (남길 파일 ★은 늘 그룹 맨 위). 열 폭은 끌어서 바꾼다
        self.sorter = util.setup_tree(self.tree, {0: 320, 1: 56, 2: 150, 3: 80, 4: 130, 5: 125}, first_desc={3, 4, 5})
        self.tree.header().setToolTip("머리글을 누르면 정렬해요. 한 번 더 누르면 반대로.\n"
                                      "안전도: 위험 → 주의 → 안전 순, 크기·날짜: 큰 것·최근 것부터")
        # 1.1: 큰 아이콘으로 보기 (자세히 목록을 그대로 비춰 줌)
        self.gallery = GalleryView(self.tree, self.thumbs, self._gallery_info, self._gallery_label)
        self.gallery.activated.connect(lambda it: self._on_double_click(it, 0))
        self.gallery.menuRequested.connect(self._menu_for)
        self.views = QStackedWidget()
        self.views.addWidget(self.tree)
        self.views.addWidget(self.gallery)
        self.view_mode.changed.connect(self._set_view)
        util.delete_key((self.tree, self.gallery), self._delete_pressed, util.FILES_TIP)  # 1.6.0
        lay.addWidget(self.views, 1)
        self._set_view(self.view_mode.mode())

        b_safe = QPushButton("안전한 것 모두 선택")
        b_caution = QPushButton("주의도 같이 선택")
        b_none = QPushButton("모두 해제")
        b_safe.clicked.connect(lambda: self._select_levels({"safe"}))
        b_caution.clicked.connect(lambda: self._select_levels({"safe", "caution"}, keep_others=True))
        b_none.clicked.connect(lambda: self._select_levels(set()))
        self.sel_label = QLabel("")
        self.btn_move = QPushButton("고른 파일 지우기…")
        util.primary(self.btn_move)
        self.btn_move.setEnabled(False)
        self.btn_move.clicked.connect(lambda: self._confirm_and_move())
        # 1.1.2: 고른 개수 글이 바뀌어도 [고른 파일 지우기…] 자리는 그대로
        lay.addWidget(util.action_row([b_safe, b_caution, b_none], self.sel_label, [self.btn_move]))

    # ---------- 폴더 ----------
    def _add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "검사할 폴더 고르기")
        if d:
            d = os.path.normpath(d)
            if d not in self.folder_list():
                self._add_folder_item(d)

    def _add_folder_item(self, path: str):
        it = QListWidgetItem()
        it.setData(ROLE, path)
        self.folders.addItem(it)
        self._label_folder(it)

    def _is_keep_side(self, path: str) -> bool:
        return any(winfs.norm(path) == winfs.norm(p) for p in self.s.preferred_folders)

    def _label_folder(self, it):
        path = it.data(ROLE)
        keep = self._is_keep_side(path)
        it.setText(f"{path}    ★ 이 폴더 파일을 남겨요" if keep else path)
        f = it.font()
        f.setBold(keep)
        it.setFont(f)

    def _folder_menu(self, pos):
        it = self.folders.itemAt(pos)
        if not it:
            return
        path = it.data(ROLE)
        menu = QMenu(self)
        if self._is_keep_side(path):
            act = menu.addAction("남길 폴더로 정한 것 풀기")
        else:
            act = menu.addAction("이 폴더 파일을 남기기 (다른 폴더의 같은 파일을 지움)")
        act.triggered.connect(lambda: self._toggle_keep_side(it))
        menu.addAction("탐색기에서 열기", lambda: util.open_path(path))
        menu.exec(self.folders.viewport().mapToGlobal(pos))

    def _toggle_keep_side(self, it):
        path = it.data(ROLE)
        if self._is_keep_side(path):
            self.s.preferred_folders = [p for p in self.s.preferred_folders if winfs.norm(p) != winfs.norm(path)]
        else:
            self.s.preferred_folders = self.s.preferred_folders + [path]
        self.s.save()
        for i in range(self.folders.count()):
            self._label_folder(self.folders.item(i))
        if self.groups:
            self.status.setText("남길 폴더를 바꿨어요. 다시 검사하면 적용돼요.")

    def _remove_folder(self):
        for it in self.folders.selectedItems():
            self.folders.takeItem(self.folders.row(it))

    def folder_list(self) -> list[str]:
        return [self.folders.item(i).data(ROLE) for i in range(self.folders.count())]

    def add_folders(self, paths: list[str]) -> int:
        """끌어다 놓은 폴더를 찾을 곳에 넣는다(검사는 사용자가 시작)."""
        have = {os.path.normcase(p) for p in self.folder_list()}
        n = 0
        for p in paths:
            if os.path.isdir(p) and os.path.normcase(p) not in have:
                self._add_folder_item(os.path.normpath(p))
                have.add(os.path.normcase(p))
                n += 1
        if n:
            self.status.setText(f"찾을 곳에 폴더 {n}개를 넣었어요. [검사 시작]을 누르세요.")
        return n

    # ---------- 검사 ----------
    def start_scan(self):
        roots = self.folder_list()
        if not roots:
            QMessageBox.information(self, "폴더가 없어요", "먼저 [폴더 추가…]로 검사할 폴더를 넣어 주세요.")
            return
        missing = [r for r in roots if not os.path.isdir(r)]
        if missing:
            QMessageBox.warning(self, "폴더를 찾을 수 없어요", "\n".join(missing))
            return
        self.s.scan_folders = roots
        self.s.scan_kind = self.kind.currentData()
        self.s.min_size_mb = self.min_size.value()
        self.s.compare_level = self.compare.currentData()
        self.s.similar_threshold = self.threshold.value()
        self.s.compare_audio = self.audio.isChecked()
        self.s.fine_audio = self.fine_audio.isChecked()
        self.s.save()

        self.clear_results()
        self.where.setText("")
        self.where.show()
        self.thumbs.cancel_pending()
        self.btn_scan.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.progress.setRange(0, 0)
        self.progress.show()
        self._outcome = None
        self._moved = set()
        self._scan = ScanThread(
            self.s, roots, self.s.scan_kind, self.s.min_size_mb, self.kb,
            self.s.compare_level, self.s.similar_threshold / 100,
        )
        self._scan.progress.connect(self._on_progress)
        self._scan.where.connect(self._on_where)
        self._scan.done.connect(self._on_scan_done)
        self._scan.failed.connect(self._on_scan_failed)
        self._scan.finished.connect(self._on_scan_finished)
        self._scan.start()

    def scan_folder(self, path: str):
        """용량 보기에서 '이 폴더에서 중복 찾기'를 눌렀을 때: 그 폴더만 넣고 바로 검사한다."""
        self.folders.clear()
        self._add_folder_item(path)
        self.start_scan()

    def stop_scan(self):
        if self._scan:
            self._scan.requestInterruption()
            self.status.setText("중지하는 중… 여기까지 찾은 것을 정리해서 보여 줄게요")
        if self._fine:
            self._fine.requestInterruption()
            self.status.setText("정밀 검사를 멈추는 중… 끝난 묶음만 결과에 넣을게요")

    def _on_where(self, path: str):
        self.where.setText("지금: " + path)
        self.where.setToolTip(path)

    def is_busy(self) -> bool:
        return (bool(self._scan and self._scan.isRunning()) or bool(self._move and self._move.isRunning())
                or bool(self._fine and self._fine.isRunning()))

    def _on_progress(self, text: str, value: int, maximum: int):
        self.status.setText(text)
        if maximum <= 0:
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, maximum)
            self.progress.setValue(min(value, maximum))

    def _on_scan_finished(self):
        self.btn_scan.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.progress.hide()
        self.where.hide()
        if self._scan:
            self._scan.wait()
        self._scan = None

    def _on_scan_failed(self, msg: str):
        self.status.setText(msg)

    def _on_scan_done(self, out: ScanOutcome):
        self._outcome = out
        self.groups = out.groups
        self.by_id = {g.gid: g for g in self.groups}
        self.risks = out.risks
        st = out.stats
        errors = st.errors + out.result.errors
        text = dupjob.about_text(out)
        self.status.setStyleSheet("color:#9a6700" if out.stopped else "color:#57606a")
        self.status.setText(text)
        self.status.setToolTip("\n".join(errors[:50]) if errors else "")
        if st.game_dirs:
            self.status.setToolTip(
                (self.status.toolTip() + "\n\n" if errors else "")
                + "건너뛴 게임 폴더:\n" + "\n".join(f"{p} ({e})" for p, e in st.game_dirs[:50])
            )
        self._populate()

    # ---------- 비슷한 것 기준 ----------
    def _on_compare_changed(self, *_):
        on = self.compare.currentData() == "similar"
        self.th_label.setEnabled(on)
        self.threshold.setEnabled(on)
        if hasattr(self, "audio"):
            self.audio.setEnabled(on)
        if hasattr(self, "fine_audio"):
            self.fine_audio.setEnabled(on and self.audio.isChecked())

    def _on_threshold(self, value: int):
        self.s.similar_threshold = value
        self.s.save()
        if self._outcome and self._outcome.compare == "similar" and not self.is_busy():
            self._regroup_timer.start()

    def _regroup(self):
        """저장해 둔 특징으로 새 기준에 맞춰 다시 묶는다 (파일을 다시 읽지 않는다)."""
        out = self._outcome
        if not out or self.is_busy():
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.groups = dupjob.regroup(out, self._moved, self.threshold.value() / 100, self.s.preferred_folders)
            self.by_id = {g.gid: g for g in self.groups}
            self.risks = assess_all(self.groups, self.kb, self.s.recent_days)
            self._populate()
        finally:
            QApplication.restoreOverrideCursor()
        self.selectionCleared.emit(f"유사도 기준 {self.threshold.value()}%로 다시 묶었어요.")

    # ---------- 결과 목록 ----------
    def clear_results(self):
        self.groups, self.by_id, self.risks = [], {}, {}
        self._thumb_items = {}
        self.tree.clear()
        self.summary.setText("")
        self.sel_label.setText("")
        self.btn_move.setEnabled(False)
        self.selectionCleared.emit("왼쪽 목록에서 파일을 누르면 여기에 설명이 나와요.")

    @util.bulk_fill("tree")  # 1.1.3: 큰 목록도 멈추지 않게
    def _populate(self):
        # 1.1.3: 줄을 목록 밖에서 다 만든 뒤 한 번에 넣는다. 예전처럼 보이는 목록에 한 줄씩 넣고 펼치면
        # 줄을 바꿀 때마다 목록이 줄 높이를 다시 재서(그룹 수의 제곱만큼) 그룹 5천 개에 수십 분 멈췄다.
        self._updating = True
        self.tree.setUpdatesEnabled(False)
        self.tree.clear()
        self._thumb_items = {}
        bold = QFont(self.tree.font())
        bold.setBold(True)
        items = []
        for g in self.groups:
            gi = util.SortItem()
            gi.setText(0, self._group_title(g))
            gi.setFont(0, bold)
            gi.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            self._fill_group(gi, g)
            items.append(gi)
        self.tree.addTopLevelItems(items)
        for gi in items:
            gi.setFirstColumnSpanned(True)
        self.tree.expandAll()
        self.sorter.apply()
        self.tree.setUpdatesEnabled(True)
        self._updating = False
        self._apply_filter()
        total = sum(g.reclaimable for g in self.groups)
        if self.groups:
            n_sim = sum(1 for g in self.groups if g.kind == "similar")
            kinds_txt = f" (완전 중복 {len(self.groups) - n_sim:,} · 비슷한 것 {n_sim:,})" if n_sim else ""
            self.summary.setText(
                f"중복 그룹 {len(self.groups):,}개{kinds_txt} · 지울 수 있는 파일 "
                f"{sum(len(g.files) - 1 for g in self.groups):,}개 · 늘어날 공간 {fmt.size(total)}"
            )
        else:
            self.summary.setText("중복 파일을 찾지 못했어요.")
        self._update_selection()
        self._thumb_timer.start()

    def _fill_group(self, gi: QTreeWidgetItem, g: DuplicateGroup):
        order = [g.keeper] + [i for i in range(len(g.files)) if i != g.keeper]
        for idx in order:
            f = g.files[idx]
            is_keeper = idx == g.keeper
            risk = self.risks[f.path]
            it = util.SortItem(gi)
            it.setText(0, ("★ " if is_keeper else "") + f.name)
            it.setText(1, explain.RISK_LABEL[risk.level])
            it.setForeground(1, util.risk_color(risk.level))
            it.setText(2, self._sim_text(g, f, is_keeper))
            rel = audiocheck.relation_for(g, f.path) if not is_keeper else None
            if rel and rel.verdict not in ("unknown",):
                it.setToolTip(2, rel.text)
            it.setText(3, fmt.size(f.size))
            it.setTextAlignment(3, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            feat = g.feature(f.path)
            it.setText(4, feat.describe() if feat else "")
            it.setText(5, fmt.when(f.mtime))
            it.setText(6, f.folder)
            it.setToolTip(0, f.path)
            it.setToolTip(6, f.path)
            it.setData(0, ROLE, (g.gid, idx))
            it.setData(0, util.PIN_ROLE, is_keeper)
            util.set_sort_keys(it, {
                0: f.name.casefold(), 1: util.RISK_RANK.get(risk.level, 9), 2: self._sim_value(g, f, is_keeper),
                3: f.size, 4: self._media_value(feat), 5: f.mtime, 6: f.folder.casefold()})
            key = thumbs.key_for_file(g, f)
            self._thumb_items.setdefault(key, []).append(it)
            self._apply_icon(it, key, f.path)
            if is_keeper:
                it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            else:
                it.setFlags(
                    Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable
                )
                it.setCheckState(
                    0, Qt.CheckState.Checked if risk.level == "safe" else Qt.CheckState.Unchecked
                )
        self._set_group_keys(gi, g)

    def _set_group_keys(self, gi: QTreeWidgetItem, g: DuplicateGroup):
        """그룹끼리 정렬할 때 쓰는 값: 판정은 그룹 안에서 가장 눈여겨볼 것(위험 > 주의 > 안전) 기준."""
        keeper = g.files[g.keeper]
        others = [f for i, f in enumerate(g.files) if i != g.keeper] or [keeper]
        util.set_sort_keys(gi, {
            0: keeper.name.casefold(),
            1: min(util.RISK_RANK.get(self.risks[f.path].level, 9) for f in others),
            2: min(self._sim_value(g, f, False) for f in others),
            3: g.reclaimable,
            4: self._media_value(g.feature(keeper.path)),
            5: max(f.mtime for f in others),
            6: keeper.folder.casefold(),
        })

    @staticmethod
    def _sim_value(g: DuplicateGroup, f, is_keeper: bool) -> float:
        if is_keeper:
            return 2.0
        if g.same_as_keeper(f.path):
            return 1.0
        return float(g.sims.get(f.path, 0))

    @staticmethod
    def _media_value(feat) -> float:
        if not feat:
            return 0.0
        return float(feat.width * feat.height) or float(feat.duration)

    # ---------- 걸러 보기 ----------
    def _apply_filter(self):
        """[보기]에서 고른 것만 보여 준다. 숨겨도 체크는 그대로다."""
        mode = self.view_filter.currentData() if hasattr(self, "view_filter") else "all"
        show_keeper = self.show_keeper.isChecked() if hasattr(self, "show_keeper") else True
        shown_groups = 0
        shown_files = 0
        for i in range(self.tree.topLevelItemCount()):
            gi = self.tree.topLevelItem(i)
            any_match = False
            keepers = []
            group_match = None  # 1.1.12: 묶음째 거르는 보기
            for j in range(gi.childCount()):
                it = gi.child(j)
                found = self._lookup(it)
                if not found:
                    continue
                g, idx, f = found
                if group_match is None:
                    group_match = self._group_matches(g, mode)
                if idx == g.keeper:
                    keepers.append(it)
                    continue
                if mode == "all":
                    match = True
                elif mode.startswith("k:") or mode == "unfine":
                    match = bool(group_match)
                elif mode == "checked":
                    match = it.checkState(0) == Qt.CheckState.Checked
                elif mode == "unchecked":
                    match = it.checkState(0) != Qt.CheckState.Checked
                else:
                    match = self.risks[f.path].level == mode
                it.setHidden(not match)
                any_match |= match
                shown_files += int(match)
            for it in keepers:
                it.setHidden(mode != "all" and not show_keeper)
            gi.setHidden(not any_match)
            shown_groups += int(any_match)
        if hasattr(self, "filter_info"):
            self.filter_info.setText(f"→ 그룹 {shown_groups:,}개 · 파일 {shown_files:,}개"
                                     if mode != "all" and self.groups else "")
        self._thumb_timer.start()
        if hasattr(self, "views") and self.views.currentWidget() is self.gallery:
            self.gallery.sync()

    @staticmethod
    def _group_matches(g: DuplicateGroup, mode: str):
        """묶음째 거르는 보기면 True/False, 아니면 "" (파일마다 따로 본다)."""
        if mode.startswith("k:"):
            return g.files[g.keeper].kind == mode[2:]
        if mode == "unfine":
            return audiofine.can_refine(g) and not g.fine_checked
        return ""

    _group_title = staticmethod(dupjob.group_title)  # 1.19.0: 모아와 같은 글
    _sim_text = staticmethod(dupjob.sim_text)

    def _file_items(self):
        for i in range(self.tree.topLevelItemCount()):
            gi = self.tree.topLevelItem(i)
            for j in range(gi.childCount()):
                yield gi.child(j)

    def _lookup(self, item: QTreeWidgetItem):
        data = item.data(0, ROLE) if item else None
        if not data:
            return None
        gid, idx = data
        g = self.by_id[gid]
        return g, idx, g.files[idx]

    def _on_current(self, item, _prev):
        found = self._lookup(item)
        if not found:
            return
        g, idx, f = found
        self.fileSelected.emit(f, g, idx == g.keeper, self.risks[f.path])

    def _on_item_changed(self, item: QTreeWidgetItem, column: int):
        if self._updating or column != 0:
            return
        found = self._lookup(item)
        if not found:
            return
        g, idx, f = found
        risk = self.risks[f.path]
        if item.checkState(0) == Qt.CheckState.Checked and risk.level == "danger":
            reasons = "\n".join(f"• {r}" for r in risk.reasons)
            ans = QMessageBox.warning(
                self,
                "위험한 파일이에요",
                f"{f.path}\n\n{reasons}\n\n그래도 지울 파일에 넣을까요? (보관함으로 옮기기만 해서 되돌릴 수 있어요)",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                self._updating = True
                item.setCheckState(0, Qt.CheckState.Unchecked)
                self._updating = False
        self._update_selection()
        if self.view_filter.currentData() in ("checked", "unchecked"):
            QTimer.singleShot(0, self, self._apply_filter)  # 바로 숨기면 클릭 중인 줄이 사라져 헷갈리지 않게 한 박자 늦게

    def _check_many(self, items, on: bool):
        """1.11.0: 고른 줄의 체크를 한꺼번에. 위험한 파일이 섞여 있으면 한 번만 묻는다 (기본: 위험한 것은 빼고)."""
        rows = [(it, f) for it in items if (f := self._lookup(it))]
        danger = [it for it, f in rows if on and it.checkState(0) != Qt.CheckState.Checked
                  and self.risks[f[2].path].level == "danger"]
        if danger:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle("위험한 파일이 있어요")
            box.setText(f"고른 {len(rows):,}개 가운데 위험한 파일이 {len(danger):,}개 있어요 (게임 세이브·프로그램 파일 등).\n\n"
                        "그것도 지울 파일에 넣을까요? (보관함으로 옮기기만 해서 되돌릴 수 있어요)")
            without = box.addButton("위험한 것은 빼고", QMessageBox.ButtonRole.AcceptRole)
            every = box.addButton("모두 넣기", QMessageBox.ButtonRole.DestructiveRole)
            box.addButton("취소", QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(without)
            util.mark_clicks(without, every)
            box.exec()
            if util.clicked_is(box, without):
                skip = {id(it) for it in danger}
                rows = [r for r in rows if id(r[0]) not in skip]
            elif not util.clicked_is(box, every):
                return
        self._updating = True
        for it, _f in rows:
            it.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self._updating = False
        self._update_selection()
        if self.view_filter.currentData() in ("checked", "unchecked"):
            QTimer.singleShot(0, self, self._apply_filter)

    def _select_levels(self, levels: set[str], keep_others: bool = False):
        self._updating = True
        for it in self._file_items():
            found = self._lookup(it)
            if not found or not (it.flags() & Qt.ItemFlag.ItemIsUserCheckable):
                continue
            level = self.risks[found[2].path].level
            if level in levels:
                it.setCheckState(0, Qt.CheckState.Checked)
            elif not keep_others:
                it.setCheckState(0, Qt.CheckState.Unchecked)
        self._updating = False
        self._update_selection()
        self._apply_filter()

    def checked_files(self):
        out = []
        for it in self._file_items():
            if it.flags() & Qt.ItemFlag.ItemIsUserCheckable and it.checkState(0) == Qt.CheckState.Checked:
                found = self._lookup(it)
                if found:
                    out.append(found)
        return out

    def _update_selection(self):
        sel = self.checked_files()
        total = sum(f.size for _g, _i, f in sel)
        self.sel_label.setText(f"고른 것: {len(sel):,}개 · {fmt.size(total)}" if sel else "")
        self.btn_move.setEnabled(bool(sel) and not (self._move and self._move.isRunning())
                                 and not (self._fine and self._fine.isRunning()))

    def _on_double_click(self, item: QTreeWidgetItem, _column: int):
        found = self._lookup(item)
        if found:
            util.open_path(found[2].path)

    # ---------- 썸네일 ----------
    def _type_icon(self, path: str):
        ext = filetypes.ext_of(path)
        if ext not in self._type_icons:
            self._type_icons[ext] = self._icon_provider.icon(QFileInfo(path))
        return self._type_icons[ext]

    def _apply_icon(self, it: QTreeWidgetItem, key: str, path: str):
        icon = self.thumbs.icon(key) if self.show_thumbs.isChecked() else None
        it.setIcon(0, icon if icon is not None else self._type_icon(path))

    def _on_thumb_ready(self, key: str):
        icon = self.thumbs.icon(key)
        if icon is None or not self.show_thumbs.isChecked():
            return
        for it in self._thumb_items.get(key, []):
            try:
                it.setIcon(0, icon)
            except RuntimeError:  # 목록을 다시 그리는 사이 지워진 줄
                pass

    def _request_visible_thumbs(self):
        """화면에 보이는 줄(과 조금 아래)의 썸네일부터 만든다."""
        if not self.show_thumbs.isChecked() or not self.groups:
            return
        limit = self.tree.viewport().height() + 300
        item = self.tree.itemAt(QPoint(10, 2))
        count = 0
        while item is not None and count < 300:
            if self.tree.visualItemRect(item).top() > limit:
                break
            found = self._lookup(item)
            if found:
                g, _idx, f = found
                self.thumbs.request(thumbs.key_for_file(g, f), f.path, f.kind)
            item = self.tree.itemBelow(item)
            count += 1

    def _toggle_thumbs(self, on: bool):
        self.s.show_thumbs = on
        self.s.save()
        self.tree.setIconSize(thumbs.SMALL if on else QSize(16, 16))
        for key, items in self._thumb_items.items():
            for it in items:
                found = self._lookup(it)
                if found:
                    self._apply_icon(it, key, found[2].path)
        self._thumb_timer.start()

    def eventFilter(self, obj, event):
        if obj is self.tree.viewport() and event.type() == QEvent.Type.Resize:
            self._thumb_timer.start()
        if obj is self.tree and event.type() == QEvent.Type.KeyPress and event.matches(QKeySequence.StandardKey.SelectAll):
            self.pick_visible()
            return True
        return super().eventFilter(obj, event)

    # ---------- ffmpeg ----------
    @staticmethod
    def _has_ffmpeg() -> bool:
        return bool(find_tool("ffmpeg") and find_tool("ffprobe"))

    def _install_ffmpeg(self):
        if os.name != "nt":
            return
        try:
            subprocess.Popen(  # noqa: S603,S607 - 사용자가 버튼을 눌러 직접 여는 설치 창
                ["cmd.exe", "/k", "winget install --id Gyan.FFmpeg -e"],
                creationflags=subprocess.CREATE_NEW_CONSOLE,
            )
        except OSError as e:
            QMessageBox.warning(self, "ffmpeg 설치", f"설치 창을 열지 못했어요: {e}")
            return
        self.ff_label.setText(
            "새 창에서 설치가 진행돼요. 약관 동의를 물으면 Y를 누르세요. "
            "설치가 끝나면 [다시 확인]을 눌러 주세요."
        )

    def _recheck_ffmpeg(self):
        refresh_tools()
        if self._has_ffmpeg():
            self.ff_banner.hide()
            self.thumbs.forget_failures()
            self._thumb_timer.start()
        else:
            self.ff_banner.show()
            self.ff_label.setText(
                "아직 ffmpeg를 찾지 못했어요. 설치가 끝났는지 확인하거나, ffmpeg.exe와 ffprobe.exe를 "
                "앱 폴더 안의 bin 폴더에 넣어 주세요."
            )

    # ---------- 오른쪽 클릭 ----------
    def _context_menu(self, pos):
        item = self.tree.itemAt(pos)
        if item is not None:
            self._menu_for(item, self.tree.viewport().mapToGlobal(pos))

    def _menu_for(self, item, global_pos):
        found = self._lookup(item)
        if not found:
            return
        g, idx, f = found
        menu = QMenu(self)
        act_keep = QAction("이 파일 남기기", menu)
        act_keep.setEnabled(idx != g.keeper)
        act_keep.triggered.connect(lambda: self.set_keeper(g, idx))
        act_open = QAction("파일 열기", menu)
        act_open.triggered.connect(lambda: util.open_path(f.path))
        act_reveal = QAction("폴더에서 보기", menu)
        act_reveal.triggered.connect(lambda: util.reveal(f.path))
        menu.addAction(act_keep)
        if len(g.files) > 1:
            menu.addAction("남길 파일과 나란히 비교…", lambda: self._compare_big(g, f))
        menu.addSeparator()
        menu.addAction(act_open)
        menu.addAction(act_reveal)
        picked = self.picked_groups()
        if all(x is not g for x in picked):  # 고른 줄 밖을 눌렀으면 그 묶음만
            picked = [g]
        can = [x for x in picked if audiofine.can_refine(x)]
        menu.addSeparator()
        act_fine = QAction(f"소리 정밀 검사 (고른 묶음 {len(can):,}개)" if len(can) > 1 else "소리 정밀 검사", menu)
        act_fine.setEnabled(bool(can) and not self.is_busy())
        act_fine.setToolTip("소리를 처음부터 끝까지 맞대 봐요. 비슷한 소리·영상 묶음만 돼요.")
        act_fine.triggered.connect(lambda: self.fine_check_selected(can))
        menu.addAction(act_fine)
        menu.exec(global_pos)

    # ---------- 1.1.12: 여러 줄 고르기 · 고른 것 정밀 검사 ----------
    def pick_visible(self):
        """지금 보이는 줄(묶음 머리 줄과 파일 줄)을 모두 고른다. 숨긴 줄은 고르지 않는다."""
        if self.views.currentWidget() is self.gallery:
            self.gallery.selectAll()
            return
        model = self.tree.model()
        sel = QItemSelection()
        last = model.columnCount() - 1
        for i in range(self.tree.topLevelItemCount()):
            gi = self.tree.topLevelItem(i)
            if gi.isHidden():
                continue
            gidx = self.tree.indexFromItem(gi)
            sel.select(gidx, gidx.siblingAtColumn(last))
            for j in range(gi.childCount()):
                it = gi.child(j)
                if not it.isHidden():
                    idx = self.tree.indexFromItem(it)
                    sel.select(idx, idx.siblingAtColumn(last))
        self.tree.selectionModel().select(sel, QItemSelectionModel.SelectionFlag.ClearAndSelect)

    def picked_groups(self) -> list[DuplicateGroup]:
        """파란색으로 고른 줄이 든 묶음 (순서대로, 한 번씩)."""
        out, seen = [], set()
        for it in self.tree.selectedItems():
            if it.isHidden():
                continue
            row = it if it.data(0, ROLE) else (it.child(0) if it.childCount() else None)
            found = self._lookup(row) if row is not None else None
            if found and found[0].gid not in seen:
                seen.add(found[0].gid)
                out.append(found[0])
        return out

    def fine_check_selected(self, groups: list[DuplicateGroup] | None = None):
        if self.is_busy() or not self._outcome:
            return
        groups = groups if groups is not None else [g for g in self.picked_groups() if audiofine.can_refine(g)]
        if not groups:
            QMessageBox.information(
                self, "소리 정밀 검사",
                "정밀 검사할 묶음이 없어요.\n\n목록에서 비슷한 소리·영상 묶음의 줄을 파란색으로 고른 뒤 눌러 주세요.\n"
                "(Ctrl·Shift+클릭으로 여러 줄, Ctrl+A나 [보이는 줄 모두 고르기]로 보이는 줄 모두)")
            return
        if not self._has_ffmpeg():
            QMessageBox.warning(self, "소리 정밀 검사", "소리를 맞대 보려면 ffmpeg가 필요해요.")
            return
        self.btn_scan.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.btn_fine.setEnabled(False)
        self.btn_move.setEnabled(False)
        self.progress.setRange(0, 0)
        self.progress.show()
        self.where.setText("")
        self.where.show()
        self.status.setStyleSheet("color:#57606a")
        self.status.setText(f"고른 묶음 {len(groups):,}개를 소리 정밀 검사하는 중…")
        self._fine = FineThread(self.s, groups, self._outcome.fine)
        self._fine.progress.connect(self._on_progress)
        self._fine.where.connect(self._on_where)
        self._fine.done.connect(self._on_fine_done)
        self._fine.failed.connect(self._on_scan_failed)
        self._fine.finished.connect(self._on_fine_finished)
        self._fine.start()

    def _on_fine_finished(self):
        self.btn_scan.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.btn_fine.setEnabled(True)
        self.progress.hide()
        self.where.hide()
        if self._fine:
            self._fine.wait()
        self._fine = None
        self._update_selection()

    def _on_fine_done(self, replaced: dict, known: dict, extra: int):
        """정밀 검사한 묶음만 바꿔 넣고 다시 그린다. 다른 묶음의 체크는 그대로 둔다."""
        out = self._outcome
        if out is None:
            return
        stopped = bool(self._fine and self._fine.isInterruptionRequested())
        if out.fine is None:
            out.fine = {}
        out.fine.update(known)
        checks, was_safe = {}, {}
        for it in self._file_items():
            found = self._lookup(it)
            if found and it.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                checks[found[2].path] = it.checkState(0) == Qt.CheckState.Checked
                was_safe[found[2].path] = self.risks[found[2].path].level == "safe"
        changed_paths = set()
        new_groups = []
        for g in self.groups:
            got = replaced.get(g.gid)
            if got is None:
                new_groups.append(g)
                continue
            for ng in got:
                ng.files = [f for f in ng.files if f.path not in self._moved]
                if len(ng.files) >= 2:
                    new_groups.append(ng)
                    changed_paths.update(f.path for f in ng.files)
        for i, g in enumerate(new_groups, start=1):
            g.gid = i
        self.groups = new_groups
        self.by_id = {g.gid: g for g in self.groups}
        for g in self.groups:
            if any(f.path in changed_paths for f in g.files):
                for i, f in enumerate(g.files):
                    self.risks[f.path] = explain.assess(f, g, i == g.keeper, self.kb, self.s.recent_days)
        self._populate()
        # 체크 되살리기: 다른 묶음은 예전 그대로. 바뀐 묶음에서 손대지 않은 체크는 새 판정대로('안전'만 체크),
        # 직접 바꾼 체크는 그대로 두되 '안전'이 아니게 되면 푼다
        self._updating = True
        for it in self._file_items():
            found = self._lookup(it)
            if not found or not (it.flags() & Qt.ItemFlag.ItemIsUserCheckable):
                continue
            path = found[2].path
            if path not in checks:
                continue
            safe_now = self.risks[path].level == "safe"
            if path not in changed_paths:
                on = checks[path]
            elif checks[path] == was_safe[path]:
                on = safe_now
            else:
                on = checks[path] and safe_now
            it.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self._updating = False
        self._update_selection()
        self._apply_filter()
        n = len(replaced)
        caution = sum(1 for p in changed_paths if self.risks.get(p) and self.risks[p].level != "safe")
        text = f"고른 묶음 {n:,}개를 소리 정밀 검사했어요"
        if stopped:
            text = f"중간에 멈춰서 고른 묶음 {n:,}개 가운데 끝난 것만 결과에 넣었어요"
        if extra:
            text += f" · 다른 녹음을 나눠 묶음 {extra:,}개가 늘었어요"
        if caution:
            text += f" · 주의·위험 {caution:,}개 (체크는 풀어 뒀어요)"
        self.status.setText(text)
        self.selectionCleared.emit(text + ".")

    def _compare_big(self, g, f):
        from bangju.ui.compare_view import CompareDialog

        CompareDialog(f, g, None, self).exec()

    # ---------- 큰 아이콘 ----------
    def _set_view(self, mode: str):
        if mode == "details":
            self.views.setCurrentWidget(self.tree)
            return
        self.gallery.set_mode(mode)
        self.gallery.sync()
        self.views.setCurrentWidget(self.gallery)

    def _gallery_info(self, item):
        found = self._lookup(item)
        if not found:
            return None
        g, _idx, f = found
        return f.path, f.kind, thumbs.key_for_file(g, f)

    def _gallery_label(self, item) -> str:
        found = self._lookup(item)
        if not found:
            return ""
        g, idx, f = found
        parts = [fmt.size(f.size)]
        feat = g.feature(f.path)
        if feat and feat.describe():
            parts.append(feat.describe())
        if idx != g.keeper:
            parts.append(self._sim_text(g, f, False))
        return " · ".join(parts)

    def set_keeper(self, g: DuplicateGroup, idx: int):
        g.keeper = idx
        g.keep_reason = "직접 골랐어요."
        if g.kind == "similar":
            similar.recompute_sims(g)
        for i, f in enumerate(g.files):
            self.risks[f.path] = explain.assess(f, g, i == g.keeper, self.kb, self.s.recent_days)
        for i in range(self.tree.topLevelItemCount()):
            gi = self.tree.topLevelItem(i)
            if gi.childCount() and gi.child(0).data(0, ROLE)[0] == g.gid:
                self._updating = True
                for f in g.files:
                    self._thumb_items[thumbs.key_for_file(g, f)] = []
                gi.takeChildren()
                self._fill_group(gi, g)
                self.sorter.apply_to(gi)
                self._updating = False
                self.tree.setCurrentItem(gi.child(0))
                break
        self._update_selection()
        self._apply_filter()

    # ---------- 정리하기 ----------
    def _delete_pressed(self):
        """Delete 키 (1.6.0): 체크한 파일 또는 파란 줄로 고른 파일. ★ 남길 파일은 고를 수 없다."""
        if self.is_busy():
            return
        picked = []
        for it in self.tree.selectedItems():
            found = self._lookup(it) if it.data(0, ROLE) and not it.isHidden() else None
            if found and it.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                picked.append(found)
        sel = util.pick_for_delete(self, self.checked_files(), picked, "개", "중복 지우기", key=lambda t: t[2].path)
        if sel:
            self._confirm_and_move(sel)
        elif self.tree.selectedItems() and not picked and not self.checked_files():
            self.status.setText("★ 남길 파일이나 묶음 줄은 지우지 않아요. 지울 파일 줄을 골라 주세요.")

    def _confirm_and_move(self, chosen: list | None = None):
        sel = chosen or self.checked_files()
        if not sel:
            return
        rows = [(f.path, f.size, self.risks[f.path].level, winfs.drive_root(f.path)) for _g, _i, f in sel]
        dlg = ConfirmDialog(rows, self.s.quarantine_name, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        items = [
            MoveItem(f.path, f.size, g.digest, dupjob.move_reason(g, f))
            for g, _i, f in sel
        ]
        by_path = {it.src: it for it in items}

        def check():  # 1.19.0: 남길 파일이 그대로 있을 때만 (찾은 뒤에 바뀌었거나 없어졌을 수 있다)
            go, stay = dupjob.check([(g, f) for g, _i, f in sel])
            return [by_path[f.path] for _g, f in go], stay

        self._progress_dlg = QProgressDialog("보관함으로 옮기는 중…", "중지", 0, len(items), self)
        self._progress_dlg.setWindowTitle("지우는 중")
        self._progress_dlg.setWindowModality(Qt.WindowModality.WindowModal)
        self._progress_dlg.setMinimumDuration(300)
        self._move = MoveThread(self.s, "중복 지우기", items, check=check)
        self._move.progress.connect(lambda d, _t: self._progress_dlg.setValue(d))
        self._progress_dlg.canceled.connect(self._move.requestInterruption)
        self._move.done.connect(lambda bid, res: self._on_moved(items, res))
        self._move.failed.connect(lambda msg: QMessageBox.critical(self, "오류", msg))
        self._move.finished.connect(self._progress_dlg.close)
        self._move.finished.connect(self._update_selection)
        self.btn_move.setEnabled(False)
        self._move.start()

    def _on_moved(self, items: list[MoveItem], res):
        failed_paths = {p for p, _ in res.failed}
        moved = {it.src for it in items if it.src not in failed_paths and not os.path.lexists(winfs.long_path(it.src))}
        self._moved |= moved
        # 결과 목록에서 옮긴 파일을 뺀다
        kept_groups = []
        for g in self.groups:
            keeper_path = g.files[g.keeper].path
            g.files = [f for f in g.files if f.path not in moved]
            if len(g.files) >= 2:
                g.keeper = next(i for i, f in enumerate(g.files) if f.path == keeper_path)
                kept_groups.append(g)
        self.groups = kept_groups
        self.by_id = {g.gid: g for g in self.groups}
        self._populate()
        self.selectionCleared.emit("다 지웠어요. [기록]에서 되돌릴 수 있어요.")
        msg = f"파일 {res.ok:,}개({fmt.size(res.bytes)})를 보관함으로 옮겼어요.\n[기록] 탭에서 되돌릴 수 있어요."
        if res.failed:
            msg += f"\n\n옮기지 못한 파일 {len(res.failed):,}개:\n" + "\n".join(
                f"• {p}\n   {why}" for p, why in res.failed[:15]
            )
            if len(res.failed) > 15:
                msg += f"\n… 외 {len(res.failed) - 15}개"
        QMessageBox.information(self, "지우기 끝", msg)
        self.moved.emit()
