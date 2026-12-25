"""사진 고르기 탭 (1.2.0): 보기 네 가지 — 비슷한 사진 · 실패 사진 · 여행·날짜별 · AI 그림.

한 번 [찾기]로 폴더의 사진을 다 읽어 두고(cache.db photo_info), 보기를 바꾸면 읽어 둔 정보로 바로 다시 묶는다.
  - 비슷한 사진: 정한 시간 안에 찍은 비슷한 사진 묶음에서 가장 선명한 한 장(★)만 남기기 (연사 포함).
  - 실패 사진: 흐림·흔들림, 너무 어두움·밝음, 거의 한 색(주머니 사진) — 사진기·휴대폰 사진만.
  - 여행·날짜별: 날짜·장소(인터넷 없이 도시 이름)로 묶고, 고른 묶음을 '날짜 장소' 폴더로 모으기. 사진기 시계 맞추기.
  - AI 그림: NovelAI·Stable Diffusion·ComfyUI 정보로 작가 태그·비슷한 프롬프트·도구별로 묶고, 폴더로 모으기.
지우기는 보관함으로, 폴더로 모으기도 [기록]에서 되돌린다. 파일 안의 정보(EXIF 등)는 고치지 않는다.
1.20.0: 묶기·글·옮길 목록은 core/photojob.py — 모아 안의 [사진 고르기](engine/menu/photos.py)와 같이 쓴다.
"""

from __future__ import annotations

import html
import os
from datetime import datetime

from PySide6.QtCore import QDateTime, QSize, QStandardPaths, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDateTimeEdit, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QInputDialog, QLabel,
    QLineEdit, QMenu, QMessageBox, QProgressBar, QProgressDialog, QPushButton, QSpinBox, QStackedWidget, QTextBrowser,
    QTreeWidget, QVBoxLayout, QWidget,
)

from bangju.core import fmt, photojob, photos, trips, winfs
from bangju.core.journal import MoveItem
from bangju.core.photojob import ALL_BY, GAPS, MODES, ViewGroup
from bangju.core.scanner import Cancelled
from bangju.settings import Settings
from bangju.ui import thumbs, util
from bangju.ui.workers import MoveThread

ROLE = Qt.ItemDataRole.UserRole
ICON = QSize(64, 36)
INFO_HEAD = {"all": "종류", "similar": "선명도", "fail": "이유", "trips": "찍은 곳", "ai": "도구·작가"}


def pictures_folder() -> str:
    p = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
    return os.path.normpath(p) if p else os.path.expanduser("~/Pictures")


def _grey(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setWordWrap(True)
    lab.setStyleSheet("color:#57606a")
    return lab


class PhotoScanThread(QThread):
    progress = Signal(str, int, int)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, s: Settings, root: str, subfolders: bool):
        super().__init__()
        self.s, self.root, self.subfolders = s, root, subfolders

    def run(self):
        try:
            self.done.emit(photojob.scan(self.s, self.root, self.subfolders, self.isInterruptionRequested,
                                         lambda t, d, m: self.progress.emit(t, d, m)))
        except Cancelled:
            self.failed.emit("중지했어요.")
        except Exception as e:  # noqa: BLE001
            self.failed.emit(f"사진을 읽는 중 오류가 났어요: {e}")


class ClockDialog(QDialog):
    """사진기 시계 맞추기: 이 사진을 실제로 찍은 시각을 넣으면 같은 기종 사진을 모두 그만큼 옮긴다."""

    def __init__(self, p: photos.PhotoInfo, current: datetime, minutes: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("사진기 시계 맞추기")
        self.reset = False
        lay = QVBoxLayout(self)
        cam = p.camera or "기종 모름"
        lab = QLabel(f"<b>{html.escape(cam)}</b>로 찍은 사진의 시각을 한꺼번에 옮겨요.<br>"
                     f"이 사진({html.escape(p.name)})을 실제로 찍은 시각을 넣어 주세요. 해외에서 시계를 안 바꿨거나 "
                     "사진기 시계가 틀렸을 때 써요.<br><span style='color:#57606a'>사진 파일은 고치지 않아요. "
                     "여행 묶기와 [사진 정보 내보내기]에만 써요.</span>")
        lab.setWordWrap(True)
        lay.addWidget(lab)
        if minutes:
            lay.addWidget(_grey(f"지금 {minutes:+,}분 옮겨 둔 상태예요."))
        self.edit = QDateTimeEdit(QDateTime(current))
        self.edit.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.edit.setCalendarPopup(True)
        lay.addWidget(self.edit)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        if minutes:
            b = bb.addButton("원래대로", QDialogButtonBox.ButtonRole.ResetRole)
            b.clicked.connect(self._reset)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _reset(self):
        self.reset = True
        self.accept()

    def value(self) -> datetime:
        return self.edit.dateTime().toPython()


class ArtistDialog(QDialog):
    """작가 태그 고치기: 이 그림의 태그마다 작가인지 체크 (1.2.1)."""

    def __init__(self, t, parent=None):
        from PySide6.QtWidgets import QListWidget, QListWidgetItem

        super().__init__(parent)
        self.setWindowTitle("작가 태그 고치기")
        self.resize(420, 520)
        lay = QVBoxLayout(self)
        lab = QLabel("이 그림의 태그 가운데 <b>작가 이름</b>을 체크해 주세요. 다른 그림에도 똑같이 써요.<br>"
                     "<span style='color:#57606a'>'artist:'를 붙여 쓴 태그는 늘 작가예요.</span>")
        lab.setWordWrap(True)
        lay.addWidget(lab)
        self.list = QListWidget()
        util.no_delete_key(self.list, "작가 태그를 고르는 목록")
        util.drag_select(self.list)
        for n, on, fixed in photojob.artist_tags(t):
            it = QListWidgetItem(n)
            it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                        | (Qt.ItemFlag.NoItemFlags if fixed else Qt.ItemFlag.ItemIsUserCheckable))
            it.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            self.list.addItem(it)
        lay.addWidget(self.list, 1)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def result_marks(self):
        for i in range(self.list.count()):
            it = self.list.item(i)
            yield it.text(), it.checkState() == Qt.CheckState.Checked


class PhotosTab(QWidget):
    moved = Signal()

    def __init__(self, s: Settings, parent=None):
        super().__init__(parent)
        self.s = s
        self.result: photos.ScanResult | None = None
        self.view = photojob.View("", [], [], {})
        self._scan: PhotoScanThread | None = None
        self._move: MoveThread | None = None
        self._closed = False
        self._chosen: list[str] = []  # 사용자가 ★로 고른 사진 경로 (나중에 고른 것이 뒤)
        self._folder_names: dict[str, str] = {}  # 묶음 첫 사진 경로 → 사용자가 바꾼 폴더 이름
        lay = QVBoxLayout(self)
        lay.addWidget(_grey(
            "폴더의 사진을 한 번 읽어 두고 <b>보기</b>를 바꿔 가며 골라요: 모든 사진 둘러보기, 비슷한 사진에서 가장 선명한 한 장(★)만 남기기, "
            "흐리거나 어두운 실패 사진, 여행·날짜별로 폴더 나누기, AI 그림(NovelAI·Stable Diffusion·ComfyUI)을 작가 태그·"
            "프롬프트로 묶기. 지운 사진은 보관함으로, 폴더로 모은 것도 [기록]에서 되돌릴 수 있어요."))

        row = util.Responsive(spacing=6)
        prow = QHBoxLayout()
        prow.setContentsMargins(0, 0, 0, 0)
        prow.addWidget(QLabel("사진 폴더"))
        self.root_edit = QLineEdit(self.s.photo_root)
        self.root_edit.setPlaceholderText(f"예: {pictures_folder()}")
        self.root_edit.returnPressed.connect(self.start)
        prow.addWidget(self.root_edit, 1)
        b = QPushButton("찾아보기…")
        b.clicked.connect(self._browse)
        prow.addWidget(b)
        row.add(prow, 1)
        self.sub = QCheckBox("하위 폴더까지")
        self.sub.setChecked(self.s.photo_subfolders)
        self.btn_find = QPushButton("찾기")
        util.primary(self.btn_find)
        self.btn_find.clicked.connect(self.start)
        self.btn_stop = QPushButton("중지")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(lambda: self._scan and self._scan.requestInterruption())
        row.add(util.flow(self.sub, self.btn_find, self.btn_stop))
        lay.addWidget(row)

        # ----- 보기와 보기마다의 기준 -----
        orow = util.FlowLayout(spacing=8)
        self.mode = QComboBox()
        for label, key in MODES:
            self.mode.addItem(label, key)
        self.mode.setCurrentIndex(max(0, self.mode.findData(self.s.photo_mode)))
        self.mode.setToolTip("읽어 둔 사진을 어떻게 묶어 볼지. 바꿔도 다시 읽지 않아요.")
        orow.addWidget(util.pair(QLabel("보기"), self.mode))
        self.opts = QStackedWidget()
        self.opts.addWidget(self._opts_all())
        self.opts.addWidget(self._opts_similar())
        self.opts.addWidget(self._opts_fail())
        self.opts.addWidget(self._opts_trips())
        self.opts.addWidget(self._opts_ai())
        orow.addWidget(self.opts)
        lay.addLayout(orow)
        self._regroup_timer = QTimer(self)
        self._regroup_timer.setSingleShot(True)
        self._regroup_timer.setInterval(250)
        self._regroup_timer.timeout.connect(self._regroup)
        self.mode.currentIndexChanged.connect(self._on_mode)

        srow = QHBoxLayout()
        self.status = _grey("사진 폴더를 고르고 [찾기]를 누르면 먼저 묶음만 보여 줘요. 이때는 아무것도 옮기지 않아요.")
        srow.addWidget(self.status, 1)
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(160)
        self.progress.setMaximumHeight(10)
        self.progress.setTextVisible(False)
        self.progress.hide()
        srow.addWidget(self.progress)
        lay.addLayout(srow)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["사진", "선명도", "날짜", "해상도", "크기", "위치"])
        self.tree.setAlternatingRowColors(True)
        self.tree.setIconSize(ICON)
        self.tree.setMinimumHeight(180)
        self.sorter = util.setup_tree(self.tree, {0: 300, 1: 150, 2: 150, 3: 95, 4: 80}, first_desc={3, 4})
        self.tree.itemChanged.connect(lambda *_: self._update_sel())
        self.tree.itemDoubleClicked.connect(self._on_double)
        self.tree.currentItemChanged.connect(lambda it, _p: self._show_details(it))
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        util.drag_select(self.tree)
        self.thumb_service = thumbs.ThumbnailService(self)
        self.thumbs = thumbs.TreeThumbs(self.tree, self.thumb_service, self._thumb_info)
        from bangju.ui.gallery import GalleryView, ViewSwitch

        self.gallery = GalleryView(self.tree, self.thumb_service, self._gallery_info, self._gallery_label)
        self.gallery.activated.connect(lambda it: self._on_double(it, 0))
        self.gallery.menuRequested.connect(self._menu_for)
        self.views = QStackedWidget()
        self.views.addWidget(self.tree)
        self.views.addWidget(self.gallery)
        self.view_mode = ViewSwitch(self.s, "photos")
        self.view_mode.changed.connect(self._set_view)
        util.delete_key((self.tree, self.gallery), self._delete_pressed, util.FILES_TIP)  # 1.6.0
        srow.addWidget(self.view_mode)
        self.details = QTextBrowser()  # 1.2.0: 고른 사진·묶음의 자세한 정보 (AI 프롬프트 등)
        self.details.setOpenLinks(False)
        self.details.setPlaceholderText("목록에서 사진이나 묶음을 누르면 자세한 정보(찍은 곳·이유·AI 프롬프트 등)가 여기에 나와요.")
        self.details.setMinimumHeight(60)
        lay.addWidget(util.vsplit(self.s, "photos_details", self.views, self.details, stretch=(4, 1)), 1)
        self._set_view(self.view_mode.mode())

        left = []
        for text, on in (("모두 선택", True), ("모두 해제", False)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, v=on: self._check_all(v))
            left.append(b)
        self.sel_label = QLabel("")
        self.btn_export = QPushButton("사진 정보 내보내기…")
        self.btn_export.setToolTip("여행 플래너·바탕화면 변경기용이에요.\n폴더 안 모든 사진의 찍은 날짜·위치·찍은 곳·기종·비슷한 사진 묶음·"
                                   "가장 선명한 사진·여행 묶음을\nJSON 파일 하나(bangju-photos.json)로 저장해요.")
        self.btn_export.setEnabled(False)
        self.btn_export.clicked.connect(self._export)
        self.btn_folders = QPushButton("고른 것 폴더로 모으기…")
        self.btn_folders.setToolTip("체크한 사진을 묶음마다 폴더(묶음 이름)에 모아요. [기록]에서 되돌릴 수 있어요.\n"
                                    "폴더 이름은 묶음을 오른쪽 클릭 → '폴더 이름 바꾸기'로 바꿔요.")
        self.btn_folders.setEnabled(False)
        self.btn_folders.clicked.connect(self._confirm_and_collect)
        self.btn_run = QPushButton("고른 사진 지우기…")
        util.primary(self.btn_run)
        self.btn_run.setEnabled(False)
        self.btn_run.clicked.connect(lambda: self._confirm_and_run())
        lay.addWidget(util.action_row(left, self.sel_label, [self.btn_export, self.btn_folders, self.btn_run]))
        self._on_mode(regroup=False)

    # ----- 보기마다 기준 칸 -----
    def _opts_all(self) -> QWidget:
        """1.2.2: 읽은 사진을 거르지 않고 모두 보기 (폴더별·찍은 달별·한 묶음)."""
        self.all_by = QComboBox()
        for label, key in ALL_BY:
            self.all_by.addItem(label, key)
        self.all_by.setCurrentIndex(max(0, self.all_by.findData(self.s.photo_all_by)))
        self.all_by.setToolTip("폴더별: 들어 있는 폴더마다 · 찍은 달별: 찍은 날짜(없으면 고친 날짜)의 달마다 · 한 묶음: 모두 함께")
        self.all_by.currentIndexChanged.connect(lambda _i: self._regroup_timer.start())
        return util.flow(util.pair(QLabel("묶기"), self.all_by), _grey("읽은 사진 모두 (체크 없이)"))

    def _opts_similar(self) -> QWidget:
        self.gap = QComboBox()
        for label, sec in GAPS:
            self.gap.addItem(label, sec)
        i = min(range(len(GAPS)), key=lambda k: abs(GAPS[k][1] - float(self.s.photo_scene_gap)))
        self.gap.setCurrentIndex(i)
        self.gap.setToolTip("이 시간 안에 같은 기기로 찍은 비슷한 사진을 한 묶음으로 봐요.\n"
                            "사이에 다른 사진이 끼어 있어도 묶어요(같은 장면을 몇 분 동안 여러 번 찍은 것).")
        self.sim = QSpinBox()
        self.sim.setRange(50, 99)
        self.sim.setSuffix(" % 이상")
        self.sim.setValue(self.s.photo_similarity)
        self.gap.currentIndexChanged.connect(lambda _i: self._regroup_timer.start())
        self.sim.valueChanged.connect(lambda _v: self._regroup_timer.start())
        return util.flow(util.pair(QLabel("같은 장면으로 볼 시간"), self.gap), util.pair(QLabel("유사도"), self.sim))

    def _opts_fail(self) -> QWidget:
        self.soft = QCheckBox("'조금 흐림'도 보기")
        self.soft.setChecked(self.s.photo_soft_blur)
        self.soft.setToolTip("선명도가 조금 낮은 사진도 보여 줘요(체크는 안 해 둬요). 원래 부드러운 사진(하늘·안개)이 섞일 수 있어요.")
        self.soft.toggled.connect(lambda _on: self._regroup_timer.start())
        return util.flow(self.soft, _grey("흐림·흔들림, 너무 어둡거나 밝음, 거의 한 색(주머니 사진). 사진기·휴대폰 사진만 봐요."))

    def _opts_trips(self) -> QWidget:
        self.trip_gap = QSpinBox()
        self.trip_gap.setRange(3, 24 * 14)
        self.trip_gap.setSuffix(" 시간 넘게 비면 나눔")
        self.trip_gap.setValue(int(self.s.photo_trip_gap))
        self.trips_only = QCheckBox("여행만 (집 근처 빼기)")
        self.trips_only.setChecked(self.s.photo_trips_only)
        self.trips_only.setToolTip("집(위치 있는 사진이 가장 많은 도시)에서 50km 넘게 떨어진 곳에서 찍은 묶음만 보여 줘요.")
        self.trip_gap.valueChanged.connect(lambda _v: self._regroup_timer.start())
        self.trips_only.toggled.connect(lambda _on: self._regroup_timer.start())
        return util.flow(util.pair(QLabel("묶기"), self.trip_gap), self.trips_only)

    def _opts_ai(self) -> QWidget:
        self.ai_by = QComboBox()
        for label, key in photojob.AI_BY:
            self.ai_by.addItem(label, key)
        self.ai_by.setCurrentIndex(max(0, self.ai_by.findData(self.s.photo_ai_by)))
        self.ai_by.setToolTip("작가 태그: 작가 조합이 비슷한 것끼리. 'artist:이름', 다른 그림에서 'artist:'로 쓴 이름,\n"
                              "  단부루 작가 이름(앞말 없이 써도), 직접 넣은 이름을 작가로 봐요.\n"
                              "그림체: 작가에 LoRA까지 (로컬 AI는 그림체를 LoRA로 많이 넣어요).\n"
                              "캐릭터·작품: 단부루 캐릭터·작품 태그가 비슷한 것끼리.\n"
                              "비슷한 프롬프트: 품질 태그를 뺀 태그가 비슷한 것끼리.\n만든 도구·모델: NovelAI·SD·ComfyUI와 모델별.")
        self.ai_sim = QSpinBox()
        self.ai_sim.setRange(20, 100)
        self.ai_sim.setSuffix(" % 이상")
        self.ai_sim.setValue(self.s.photo_ai_similarity)
        self.ai_sim.setToolTip("태그가 이만큼 겹치면 같은 묶음 (100% = 똑같은 조합만)")
        self.ai_singles = QCheckBox("한 장뿐인 묶음도")
        self.ai_singles.setChecked(self.s.photo_ai_singles)
        for w in (self.ai_by,):
            w.currentIndexChanged.connect(lambda _i: self._regroup_timer.start())
        self.ai_sim.valueChanged.connect(lambda _v: self._regroup_timer.start())
        self.ai_singles.toggled.connect(lambda _on: self._regroup_timer.start())
        return util.flow(util.pair(QLabel("묶는 기준"), self.ai_by), util.pair(QLabel("유사도"), self.ai_sim),
                         self.ai_singles)

    def mode_key(self) -> str:
        return self.mode.currentData() or "similar"

    def _on_mode(self, *_a, regroup: bool = True):
        key = self.mode_key()
        self.opts.setCurrentIndex([k for _l, k in MODES].index(key))
        self.btn_folders.setVisible(key in ("trips", "ai"))
        self.s.photo_mode = key
        if regroup:
            self.s.save()
            self._regroup()

    # ----- 바깥에서 -----
    def open(self, folder: str):
        if self.is_busy():
            QMessageBox.information(self, "사진 고르기", "진행 중인 작업이 끝난 뒤에 다시 해 주세요.")
            return
        self.root_edit.setText(os.path.normpath(folder))
        self.start()

    def is_busy(self) -> bool:
        return bool(self._scan and self._scan.isRunning()) or bool(self._move and self._move.isRunning())

    def stop(self):
        """창을 닫을 때. 1.20.0: 닫은 뒤에는 다시 읽거나 묶지 않는다 (설정을 옛것으로 덮어쓰지 않게)."""
        self._closed = True
        self._regroup_timer.stop()
        for t in (self._scan, self._move):
            if t and t.isRunning():
                t.requestInterruption()
                t.wait(5000)
        self.thumb_service.wait(1000)

    # ----- 찾기 -----
    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "사진 폴더 고르기", self.root_edit.text() or pictures_folder())
        if d:
            self.root_edit.setText(os.path.normpath(d))
            self.start()

    def start(self):
        if self.is_busy() or self._closed:
            return
        root = self.root_edit.text().strip().strip('"')
        if not root or not os.path.isdir(root):
            QMessageBox.information(self, "사진 고르기", "사진이 들어 있는 폴더를 먼저 골라 주세요.")
            return
        root = os.path.normpath(root)
        self.root_edit.setText(root)
        self.s.photo_root = root
        self.s.photo_subfolders = self.sub.isChecked()
        self.s.save()
        self.tree.clear()
        self.thumbs.reset()
        self.details.clear()
        self.result, self.view = None, photojob.View("", [], [], {})
        self._chosen, self._folder_names = [], {}
        self._update_sel()
        self.btn_find.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.btn_export.setEnabled(False)
        self.progress.setRange(0, 0)
        self.progress.show()
        self.status.setText("사진을 찾는 중…")
        self._scan = PhotoScanThread(self.s, root, self.sub.isChecked())
        self._scan.progress.connect(self._on_progress)
        self._scan.done.connect(self._on_done)
        self._scan.failed.connect(self.status.setText)
        self._scan.finished.connect(self._on_finished)
        self._scan.start()

    def _on_progress(self, text: str, value: int, maximum: int):
        self.status.setText(text)
        if maximum <= 0:
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, maximum)
            self.progress.setValue(min(value, maximum))

    def _on_finished(self):
        self.btn_find.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.progress.hide()
        self._update_sel()

    def _on_done(self, res: photos.ScanResult):
        self.result = res
        self.btn_export.setEnabled(bool(res.photos))
        self._regroup()

    # ----- 묶기 -----
    def _save_opts(self):
        self.s.photo_all_by = self.all_by.currentData() or "folder"
        self.s.photo_scene_gap = float(self.gap.currentData())
        self.s.photo_similarity = int(self.sim.value())
        self.s.photo_soft_blur = self.soft.isChecked()
        self.s.photo_trip_gap = float(self.trip_gap.value())
        self.s.photo_trips_only = self.trips_only.isChecked()
        self.s.photo_ai_by = self.ai_by.currentData()
        self.s.photo_ai_similarity = int(self.ai_sim.value())
        self.s.photo_ai_singles = self.ai_singles.isChecked()
        self.s.save()

    def _regroup(self):
        if self._closed:
            return
        self._save_opts()
        if not self.result:
            return
        self.view = photojob.build(self.s, self.result, self._chosen, self._folder_names)
        self._fill()
        self.status.setText(" · ".join(self.view.parts))
        self.status.setToolTip("\n".join(self.result.errors[:30]))

    @util.bulk_fill("tree")
    def _fill(self):
        key = self.mode_key()
        self.tree.blockSignals(True)
        self.tree.clear()
        self.thumbs.reset()
        self.details.clear()
        self.tree.setHeaderLabels(["사진", INFO_HEAD[key], "날짜", "해상도", "크기", "위치"])
        bold = QFont(self.tree.font())
        bold.setBold(True)
        group_check = key in ("trips", "ai")
        for g in self.view.groups:
            gi = util.SortItem(self.tree)
            gi.setText(0, g.title)
            gi.setFont(0, bold)
            gi.setFirstColumnSpanned(True)
            gi.setData(0, ROLE, g)
            if g.tip:
                gi.setToolTip(0, g.tip)
            if group_check:
                gi.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable
                            | Qt.ItemFlag.ItemIsAutoTristate)
            s0 = g.sort + (0,) * (5 - len(g.sort))
            util.set_sort_keys(gi, {0: s0[0], 1: s0[1], 2: s0[2], 3: s0[3], 4: s0[4],
                                    5: os.path.dirname(g.photos[0].path).casefold()})
            for i, p in enumerate(g.photos):
                best = g.keep is not None and i == g.keep
                it = util.SortItem(gi)
                it.setText(0, ("★ " if best else "") + p.name)
                it.setText(1, g.info[i] if i < len(g.info) else "")
                it.setText(2, photojob.date_text(self.s, p))
                it.setText(3, f"{p.width}×{p.height}" if p.width else "")
                it.setText(4, fmt.size(p.size))
                it.setText(5, os.path.dirname(p.path))
                it.setToolTip(0, p.path + ("\n가장 선명해서 남겨요" if best else ""))
                it.setToolTip(1, g.info[i] if i < len(g.info) else "")
                it.setToolTip(5, p.path)
                it.setData(0, ROLE, p)
                it.setData(0, util.PIN_ROLE, best)
                util.set_sort_keys(it, {1: p.sharpness if key == "similar" else (g.info[i] if i < len(g.info) else ""),
                                        2: photojob.sort_time(self.s, p), 3: p.width * p.height, 4: p.size})
                if best:
                    it.setForeground(0, util.risk_color("safe"))
                    it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                else:
                    it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                                | Qt.ItemFlag.ItemIsUserCheckable)
                    on = g.checks[i] if i < len(g.checks) else False
                    it.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
                self.thumbs.register(it, self._key(p))
            gi.setExpanded(len(self.view.groups) <= 200 and len(g.photos) <= (3000 if key == "all" else 300))
        self.sorter.apply()
        self.tree.blockSignals(False)
        self.thumbs.schedule()
        self._update_sel()
        self._sync_gallery()

    @staticmethod
    def _key(p: photos.PhotoInfo) -> str:
        return thumbs.key_for(f"{p.path}|{p.size}|{p.mtime}")

    def _thumb_info(self, item):
        p = item.data(0, ROLE)
        if isinstance(p, photos.PhotoInfo):
            return self._key(p), p.path, "image"
        return None

    # ----- 자세히 -----
    def _show_details(self, item):
        if item is None:
            self.details.clear()
            return
        obj = item.data(0, ROLE)
        if isinstance(obj, ViewGroup):
            self.details.setHtml(self._group_html(obj))
        elif isinstance(obj, photos.PhotoInfo):
            self.details.setHtml(self._photo_html(obj))

    def _group_html(self, g: ViewGroup) -> str:
        e = html.escape
        out = [f"<b>{e(g.title)}</b>"]
        if g.folder:
            out.append(f"<br>폴더로 모으면: <b>{e(g.folder)}</b> (오른쪽 클릭 → 폴더 이름 바꾸기)")
        return "".join(out + ["<br>" + e(t) for t in photojob.group_lines(g, self.view)])

    def _photo_html(self, p: photos.PhotoInfo) -> str:
        e = html.escape
        rows = photojob.photo_rows(self.s, self.result, p, self.view.tagged)
        return "<table cellspacing=2>" + "".join(
            f"<tr><td style='color:#57606a;padding-right:8px' valign=top>{e(k)}</td><td>{e(v)}</td></tr>"
            for k, v in rows) + "</table>"

    # ----- 선택 -----
    def _photo_items(self):
        for i in range(self.tree.topLevelItemCount()):
            gi = self.tree.topLevelItem(i)
            for j in range(gi.childCount()):
                yield gi, gi.child(j)

    def _checked(self) -> list[tuple[ViewGroup, photos.PhotoInfo]]:
        out = []
        for gi, it in self._photo_items():
            if it.checkState(0) == Qt.CheckState.Checked and not it.data(0, util.PIN_ROLE):
                out.append((gi.data(0, ROLE), it.data(0, ROLE)))
        return out

    def _check_all(self, on: bool):
        self.tree.blockSignals(True)
        for _gi, it in self._photo_items():
            if not it.data(0, util.PIN_ROLE):
                it.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.tree.blockSignals(False)
        self.tree.viewport().update()
        self._update_sel()
        self._sync_gallery()

    def _update_sel(self):
        sel = self._checked()
        self.sel_label.setText(f"고른 것: {len(sel):,}장 · {fmt.size(sum(p.size for _g, p in sel))}" if sel else "")
        busy = self.is_busy()
        self.btn_run.setEnabled(bool(sel) and not busy)
        self.btn_folders.setEnabled(bool(sel) and not busy and self.mode_key() in ("trips", "ai"))

    def _on_double(self, item, _col):
        p = item.data(0, ROLE)
        if isinstance(p, photos.PhotoInfo):
            util.open_path(p.path)

    # ----- 큰 아이콘 -----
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
        p = item.data(0, ROLE)
        if isinstance(p, photos.PhotoInfo):
            return p.path, "image", self._key(p)
        return None

    def _gallery_label(self, item) -> str:
        p = item.data(0, ROLE)
        if not isinstance(p, photos.PhotoInfo):
            return ""
        return f"{item.text(1)} · {fmt.size(p.size)}" if item.text(1) else fmt.size(p.size)

    # ----- 오른쪽 클릭 -----
    def _menu(self, pos):
        item = self.tree.itemAt(pos)
        if item is not None:
            self._menu_for(item, self.tree.viewport().mapToGlobal(pos))

    def _menu_for(self, item, global_pos):
        obj = item.data(0, ROLE) if item else None
        m = QMenu(self)
        if isinstance(obj, ViewGroup):
            if obj.folder:
                m.addAction("폴더 이름 바꾸기…", lambda: self._rename_folder(obj))
            if self.mode_key() == "ai":
                tagged = self.view.tagged
                arts = list(dict.fromkeys(a for p in obj.photos if p.path in tagged for a in tagged[p.path].artists))
                if arts:
                    m.addAction("작가 태그 복사", lambda: self._copy(", ".join(f"artist:{a}" for a in arts)))
            if m.actions():
                m.exec(global_pos)
            return
        if not isinstance(obj, photos.PhotoInfo):
            return
        p = obj
        g: ViewGroup = item.parent().data(0, ROLE)
        m.addAction("사진 열기", lambda: util.open_path(p.path))
        m.addAction("폴더에서 보기", lambda: util.reveal(p.path))
        a = p.ai_info
        if a:
            m.addSeparator()
            if a.prompt:
                m.addAction("프롬프트 복사", lambda: self._copy(a.prompt))
            if a.negative:
                m.addAction("네거티브 복사", lambda: self._copy(a.negative))
            t = self.view.tagged.get(p.path)
            arts = t.artists if t else a.artists
            if arts:
                m.addAction("작가 태그 복사", lambda: self._copy(", ".join(f"artist:{x}" for x in arts)))
            m.addAction("작가 태그 고치기…", lambda: self._fix_artists(p))
        if p.taken_local:
            m.addSeparator()
            m.addAction(f"이 사진기 시계 맞추기… ({p.camera or '기종 모름'})", lambda: self._fix_clock(p))
        if self.mode_key() == "similar" and not item.data(0, util.PIN_ROLE) and isinstance(g.obj, photos.Burst):
            m.addSeparator()
            m.addAction("이 사진을 남기기 (★으로)", lambda: self._set_best(p))
        m.exec(global_pos)

    def _fix_artists(self, p: photos.PhotoInfo):
        """이 그림의 태그 가운데 어느 것이 작가인지 직접 고른다 (다른 그림에도 똑같이 쓰임)."""
        t = self.view.tagged.get(p.path)
        if t is None:
            return
        dlg = ArtistDialog(t, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        photojob.mark_artists(self.s, t, dlg.result_marks())
        self._regroup()

    def _copy(self, text: str):
        QGuiApplication.clipboard().setText(text)
        self.status.setText("복사했어요.")

    def _set_best(self, p: photos.PhotoInfo):
        k = winfs.norm(p.path)
        self._chosen = [c for c in self._chosen if c != k] + [k]
        self._regroup()

    def _rename_folder(self, g: ViewGroup):
        name, ok = QInputDialog.getText(self, "폴더 이름 바꾸기", "이 묶음을 모을 폴더 이름:", text=g.folder)
        name = photojob.folder_name(name) if ok else ""
        if not name:
            return
        self._folder_names[winfs.norm(g.photos[0].path)] = name
        self._regroup()

    def _fix_clock(self, p: photos.PhotoInfo):
        offsets = self.s.photo_clock_offsets or {}
        cur, _src = trips.effective_time(p, offsets)
        dlg = ClockDialog(p, cur or p.taken_dt, int(offsets.get(trips.camera_key(p), 0)), self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        photojob.set_clock(self.s, p, None if dlg.reset else dlg.value())
        self._regroup()

    # ----- 지우기 -----
    def _delete_pressed(self):
        """Delete 키 (1.6.0): 체크한 사진 또는 파란 줄로 고른 사진 (★ 남길 사진은 뺌)."""
        if self.is_busy():
            return
        picked = [(it.parent().data(0, ROLE), it.data(0, ROLE)) for it in self.tree.selectedItems()
                  if it.parent() is not None and isinstance(it.data(0, ROLE), photos.PhotoInfo)
                  and not it.data(0, util.PIN_ROLE)]
        sel = util.pick_for_delete(self, self._checked(), picked, "장", "사진 지우기", key=lambda t: t[1].path)
        if sel:
            self._confirm_and_run(sel)

    def _confirm_and_run(self, chosen: list | None = None):
        sel = chosen or self._checked()
        if not sel:
            return
        groups = len({id(g) for g, _p in sel})
        key = self.mode_key()
        extra = "\n\n각 묶음의 ★ 사진(가장 선명한 것, 또는 직접 고른 것)은 그대로 둬요." if key == "similar" else ""
        msg = (f"묶음 {groups:,}개에서 사진 {len(sel):,}장({fmt.size(sum(p.size for _g, p in sel))})을 "
               f"보관함으로 옮길까요?{extra}\n[기록] 탭에서 되돌릴 수 있어요.")
        if QMessageBox.question(self, "사진 고르기", msg) != QMessageBox.StandardButton.Yes:
            return
        def check():  # 1.20.0: ★ 남길 사진이 그대로 있는지 옮기기 직전에 다시 본다
            go, stay = photojob.check(sel)
            return photojob.hold_items(key, go), stay

        self._run_move(photojob.hold_items(key, sel), photojob.HOLD_LABEL[key], check=check)

    # ----- 폴더로 모으기 -----
    def _confirm_and_collect(self):
        sel = self._checked()
        if not sel or not self.result:
            return
        base = QFileDialog.getExistingDirectory(self, "묶음 폴더를 만들 곳 고르기", self.result.root)
        if not base:
            return
        base = os.path.normpath(base)
        by_folder, same = photojob.by_folder(sel, base)
        lines = "\n".join(f"• {name} ← {len(ps):,}장" for name, ps in list(by_folder.items())[:15])
        more = f"\n… 외 {len(by_folder) - 15}개" if len(by_folder) > 15 else ""
        msg = (f"사진 {len(sel):,}장을 아래 폴더 {len(by_folder):,}개로 옮길까요?\n{base}\n\n{lines}{more}\n\n"
               "같은 이름이 있으면 이름 뒤에 번호를 붙여요. [기록] 탭에서 되돌릴 수 있어요.")
        if same:
            msg += f"\n(이미 그 폴더에 있는 {same:,}장은 그대로 둬요)"
        if QMessageBox.question(self, "폴더로 모으기", msg) != QMessageBox.StandardButton.Yes:
            return
        items = photojob.collect_items(sel, base)
        if items:
            self._run_move(items, photojob.COLLECT_LABEL, kind="photos_collect")

    def _run_move(self, items: list[MoveItem], label: str, kind: str = "photos", check=None):
        self._dlg = QProgressDialog("옮기는 중…", "중지", 0, len(items), self)
        self._dlg.setWindowTitle("사진 고르기")
        self._dlg.setWindowModality(Qt.WindowModality.WindowModal)
        self._dlg.setMinimumDuration(300)
        title = photojob.batch_title(label, self.result.root if self.result else "")
        self._move = MoveThread(self.s, title, items, kind=kind, check=check)
        self._move.progress.connect(lambda d, _t: self._dlg.setValue(d))
        self._dlg.canceled.connect(self._move.requestInterruption)
        self._move.done.connect(lambda _bid, res: self._on_moved(res, kind))
        self._move.failed.connect(lambda m: QMessageBox.critical(self, "오류", m))
        self._move.finished.connect(self._dlg.close)
        self._move.finished.connect(self.start)
        self.btn_run.setEnabled(False)
        self.btn_folders.setEnabled(False)
        self._move.start()

    def _on_moved(self, res, kind: str = "photos"):
        where = "폴더로" if kind == "photos_collect" else "보관함으로"
        msg = (f"사진 {res.ok:,}장({fmt.size(res.bytes)})을 {where} 옮겼어요.\n"
               "[기록] 탭에서 되돌릴 수 있어요.") if res.ok else "사진을 옮기지 못했어요."
        if res.failed:
            msg += f"\n\n옮기지 못한 사진 {len(res.failed):,}장:\n" + "\n".join(
                f"• {os.path.basename(p)}: {why}" for p, why in res.failed[:10])
        (QMessageBox.information if res.ok else QMessageBox.warning)(self, "사진 고르기", msg)
        if res.ok:
            self.moved.emit()

    # ----- 내보내기 -----
    def _export(self):
        if not self.result:
            return
        default = os.path.join(self.result.root, "bangju-photos.json")
        path, _ = QFileDialog.getSaveFileName(self, "사진 정보 내보내기 (여행 플래너용)", default, "JSON (*.json)")
        if not path:
            return
        self._save_opts()
        try:
            n = photojob.export(self.s, self.result, path, self._chosen)
        except OSError as e:
            QMessageBox.warning(self, "사진 정보 내보내기", f"저장하지 못했어요 ({e}).")
            return
        when = datetime.now().strftime("%H:%M")
        QMessageBox.information(
            self, "사진 정보 내보내기",
            f"사진 {n:,}장의 정보를 저장했어요 ({when}).\n{path}\n\n"
            "찍은 날짜·위치·찍은 곳·기종·비슷한 사진 묶음·가장 선명한 사진·여행 묶음이 들어 있어요. "
            "이 파일을 사진과 같이 NAS에 두면 여행 플래너가 읽을 수 있어요.")
