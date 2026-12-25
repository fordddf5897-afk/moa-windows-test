"""파일 변환 화면: 사진 형식(JPG·PNG·WebP…), 영상·소리(H.264·H.265·MP3…), 크기 축소·확대, 오디오 트랙.

원본은 그대로 두고 새 파일을 만든다. 원하면 다 바꾼 뒤 원본을 보관함으로 옮긴다(지우기, [기록]에서 되돌림).
목록에 넣으면 '형식' 칸(코덱·해상도·비트레이트·소리 개수)을 뒤에서 읽어 채운다.
아래 '자세히' 칸: 고른 파일의 원본 ↔ 새 파일을 항목별로 나란히 보여 주고(다른 값은 파란 글씨),
영상이면 오디오 트랙을 이 파일만 따로 고를 수 있다(체크 = 담기, 맨 위 = 기본 소리).
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QProgressBar, QPushButton, QRadioButton, QSpinBox, QSplitter, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
    QWidget,
)

from bangju.core import convert, convertjob, fmt, winfs
from bangju.core.convertjob import KIND_LABEL
from bangju.settings import Settings
from bangju.ui import util
from bangju.ui.filelist import AddButtons, DropTree, expand
from bangju.ui.workers import open_journal

BLUE, GRAY, GREEN, RED = "#0969da", "#57606a", "#1a7f37", "#cf222e"


def _combo(items) -> QComboBox:
    c = QComboBox()
    for key, label, *_ in items:
        c.addItem(label, key)
    return c


class ConvertThread(QThread):
    """차례로 바꾸는 일은 core/convertjob.run (모아 안의 파일 변환과 같은 코드)."""
    file_progress = Signal(int, float)  # 줄 번호, 0~1
    file_done = Signal(int, bool, str, str, str)  # 줄 번호, 성공, 새 파일, 메모, 결과 칸 글 (원본을 옮기기 전에 만든다)
    dst_details = Signal(str, object)  # 원본 경로, 새 파일의 (항목, 값) 줄 — 비교 칸에 씀
    finished_all = Signal(int, int, str)  # 성공, 실패, 보관함 메모

    def __init__(self, settings: Settings, jobs: list[tuple[int, str, str]], plan: convertjob.Plan):
        super().__init__()
        self.s = settings
        self.jobs = jobs  # (줄 번호, 경로, 종류)
        self.plan = plan

    def run(self):
        from bangju.engine.menu.convert import originals_that_stay

        rows = [j[0] for j in self.jobs]
        paths = [j[1] for j in self.jobs]

        def done(i: int, ok: bool, dst: str, note: str):
            self.file_done.emit(rows[i], ok, dst, note, convertjob.result_text(paths[i], dst, note) if ok else note)
            if ok:
                try:
                    self.dst_details.emit(paths[i], convert.details(dst))
                except Exception:  # noqa: BLE001 - 비교 정보는 없어도 된다
                    pass

        try:
            r = convertjob.run(paths, self.plan, journal=lambda: open_journal(self.s),
                               stay=lambda ps: originals_that_stay(self.s, ps),
                               on_progress=lambda i, f: self.file_progress.emit(rows[i], f), on_done=done,
                               cancelled=self.isInterruptionRequested)
        except convertjob.Busy:
            self.finished_all.emit(0, 0, "모아에서 시킨 파일 변환이 끝난 뒤에 다시 해 주세요")
            return
        self.finished_all.emit(r.ok, r.bad, r.note)


class InfoThread(QThread):
    """목록의 '형식' 칸을 채운다 (ffmpeg·Pillow로 읽기만 한다). 영상·소리는 MediaInfo도 넘긴다(오디오 트랙)."""
    found = Signal(str, str, object)

    def __init__(self, paths: list[str]):
        super().__init__()
        self.paths = paths

    def run(self):
        for p in self.paths:
            if self.isInterruptionRequested():
                return
            try:
                if convert.kind_of(p) == "image":
                    self.found.emit(p, convert.image_info(p), None)
                else:
                    ff = convert.find_ffmpeg()
                    info = convert.probe_info(ff, p) if ff else None
                    self.found.emit(p, (info.describe() or "읽지 못함") if info else
                                    os.path.splitext(p)[1].lstrip(".").upper(), info)
            except Exception:  # noqa: BLE001
                self.found.emit(p, "", None)


class ConvertTab(QWidget):
    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.s = settings
        self.paths: list[str] = []
        self._thread: ConvertThread | None = None
        self._info_threads: list[InfoThread] = []
        self.infos: dict[str, convert.MediaInfo] = {}  # 원본 영상·소리 정보 (오디오 트랙)
        self.descs: dict[str, str] = {}  # '형식' 칸 글
        self.dst_rows: dict[str, list] = {}  # 바꾼 새 파일의 자세한 정보
        self.dst_paths: dict[str, str] = {}
        self.track_plan: dict[str, list[int]] = {}  # 이 파일만 따로 고른 오디오 트랙
        self._shown = ""  # 자세히 칸에 보이는 파일 (norm)
        self._filling = False

        lay = QVBoxLayout(self)
        hint = QLabel("파일을 목록에 끌어다 놓거나 [파일 추가…]로 넣고(탐색기에서 파일을 골라 오른쪽 클릭해도 돼요), "
                      "오른쪽에서 형식·크기·소리를 고르세요. 원본은 그대로 두고 같은 폴더에 새 파일을 만들어요"
                      "(같은 이름이 있으면 '이름 (1)'). 목록에서 파일을 누르면 아래에 원본과 새 파일을 나란히 보여 줘요.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#57606a")
        lay.addWidget(hint)
        # 1.1.2: 좁으면 목록을 위, 방법을 아래로 쌓는다 (가로 스크롤 없이)
        body = util.Responsive(spacing=8, need=760, on_change=self._body_mode)
        lay.addWidget(body, 1)

        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        self.adds = AddButtons(folder_mode="files")
        self.adds.added.connect(self.add_paths)
        self.adds.remove_selected.connect(self._remove_selected)
        self.adds.clear_all.connect(self._clear)
        left.addWidget(self.adds)
        self.tree = DropTree()
        self.tree.setHeaderLabels(["파일", "종류", "형식", "크기", "결과", "폴더"])
        self.tree.setRootIsDecorated(False)
        util.drag_select(self.tree)
        self.tree.setAlternatingRowColors(True)
        util.setup_tree(self.tree, {0: 240, 1: 50, 2: 230, 3: 75, 4: 220}, sort=False)
        self.tree.dropped.connect(self.add_paths)
        self.tree.itemDoubleClicked.connect(self._open_result)
        util.delete_key(self.tree, self._remove_selected)  # 1.1: 목록에서만 빼기 (파일은 그대로)
        self.tree.currentItemChanged.connect(lambda *_: self._show_details())
        split = QSplitter(Qt.Orientation.Vertical)
        split.setChildrenCollapsible(False)
        split.addWidget(self.tree)
        split.addWidget(self._build_details())
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        left.addWidget(split, 1)
        self.status = QLabel("파일을 넣어 주세요.")
        left.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setVisible(False)
        left.addWidget(self.bar)
        body.add(left, 1)

        # ---------- 오른쪽: 방법 ----------
        opts = QWidget()
        ol = QVBoxLayout(opts)
        ol.setContentsMargins(6, 0, 0, 0)
        g = QGroupBox("사진")
        f = QFormLayout(g)
        self.img_fmt = _combo(convert.IMAGE_FORMATS)
        self.img_quality = QSpinBox()
        self.img_quality.setRange(10, 100)
        self.img_quality.setValue(90)
        self.img_quality.setToolTip("JPG·WebP만. 높을수록 깨끗하고 용량이 커요. 보통 85~92.")
        self.img_side = _combo(convertjob.IMAGE_SIZES)
        self.img_exif = QCheckBox("찍은 날짜·카메라 정보(EXIF) 남기기")
        self.img_exif.setChecked(True)
        f.addRow("바꿀 형식", self.img_fmt)
        f.addRow("압축 화질 (JPG·WebP)", self.img_quality)
        f.addRow("크기", self.img_side)
        f.addRow(self.img_exif)
        self.img_side.currentIndexChanged.connect(self._sync_upscale)
        ol.addWidget(g)

        g = QGroupBox("영상·소리")
        f = QFormLayout(g)
        self.media_preset = _combo(convert.MEDIA_PRESETS)
        self.media_preset.setToolTip(
            "H.264: 어디서나 잘 열려요.\n"
            "H.265: 같은 화질이면 보통 H.264보다 작아요. 다만 화질에 맞춰 압축하는 방식이라, 이미 잘 압축된 영상"
            "(폰 영상, 인터넷 영상)은 원래 크기 그대로 바꿔도 원본보다 커질 수 있어요(고장 아님).\n"
            "형식만 바꾸기: 영상·소리를 다시 압축하지 않고 파일 형식(MP4·MKV)만 바꿔요.")
        self.media_quality = _combo(convertjob.QUALITIES)
        self.media_quality.setCurrentIndex(0)  # 코덱 바꾸기가 목적이라 화질을 지키는 쪽이 기본
        self.media_quality.setToolTip(
            "다시 압축할 때 얼마나 촘촘하게 담을지예요. 해상도(가로×세로)는 바뀌지 않아요.\n"
            "H.264·H.265로 바꿀 때는 늘 다시 압축하니까 하나를 꼭 골라요. '형식만 바꾸기'는 다시 압축하지 않아서 꺼져요.")
        self.media_height = _combo(convertjob.VIDEO_SIZES)
        self.media_gpu = QCheckBox("그래픽카드로 빠르게 (NVIDIA, 안 되면 CPU로)")
        f.addRow("바꿀 형식", self.media_preset)
        f.addRow("압축 화질", self.media_quality)
        f.addRow("화면 크기", self.media_height)
        size_note = QLabel("해상도는 '화면 크기'를 바꿀 때만 바뀌어요. '원래 크기'면 코덱만 바꿔요.")
        size_note.setWordWrap(True)
        size_note.setStyleSheet(f"color:{GRAY}")
        f.addRow(size_note)
        f.addRow(self.media_gpu)
        self.audio_rule = _combo(convertjob.AUDIO_RULES)
        self.audio_rule.setToolTip(
            "애니처럼 소리(더빙)가 여러 개 든 영상에서 기본 소리를 바꾸거나 필요 없는 소리를 빼요.\n"
            "화질 그대로 빨리 하려면 바꿀 형식을 'MKV로 형식만 바꾸기'(또는 MP4)로 고르세요.\n"
            "파일마다 따로 고르려면 목록에서 파일을 누르고 아래 '오디오 트랙'에서 고르세요(그게 먼저예요).\n"
            "MP3 같은 소리만 형식은 소리를 하나만 넣어요: 규칙으로 남는 것 중 맨 앞.")
        self.audio_lang = QComboBox()
        self.audio_rule.currentIndexChanged.connect(self._sync_audio)
        self.audio_lang.currentIndexChanged.connect(lambda *_: self._show_details())
        f.addRow("오디오 트랙", self.audio_rule)
        f.addRow("언어", self.audio_lang)
        self.media_denoise = _combo(convertjob.DENOISES)
        self.media_denoise.setToolTip(
            "'쉬' 소리, 바람 소리, 에어컨·컴퓨터 소리처럼 계속 깔리는 잡음을 줄여요.\n"
            "말소리가 뭉개지면 한 단계 약하게 하세요. '세게'는 아주 낮은 웅웅 소리도 잘라서 음악의 낮은 음이 줄 수 있어요.\n"
            "'형식만 바꾸기'를 골라도 영상은 그대로 두고 소리만 다시 만들어요. AI로 더 깨끗하게 하는 건 나중에(AI 올인원).")
        f.addRow("잡음 줄이기", self.media_denoise)
        self.media_height.currentIndexChanged.connect(self._sync_upscale)
        self.ffmpeg_note = QLabel("")
        self.ffmpeg_note.setWordWrap(True)
        self.ffmpeg_note.setStyleSheet("color:#57606a")
        f.addRow(self.ffmpeg_note)
        self.media_preset.currentIndexChanged.connect(self._sync_media)
        ol.addWidget(g)

        g = QGroupBox("확대 방식 (업스케일)")
        gl = QVBoxLayout(g)
        self.up_method = _combo(convertjob.UPSCALERS)
        self.up_method.currentIndexChanged.connect(self._sync_upscale)
        gl.addWidget(self.up_method)
        self.ai_note = QLabel("")
        self.ai_note.setWordWrap(True)
        self.ai_note.setStyleSheet("color:#57606a")
        gl.addWidget(self.ai_note)
        row = QHBoxLayout()
        self.btn_ai_page = QPushButton("받는 곳 열기")
        self.btn_ai_page.setToolTip(convert.AI_PAGE)
        self.btn_ai_page.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(convert.AI_PAGE)))
        self.btn_ai_dir = QPushButton("bin 폴더 열기")
        self.btn_ai_dir.clicked.connect(self._open_ai_dir)
        self.btn_ai_find = QPushButton("다시 찾기")
        self.btn_ai_find.clicked.connect(self._sync_upscale)
        row.addWidget(self.btn_ai_page)
        row.addWidget(self.btn_ai_dir)
        row.addWidget(self.btn_ai_find)
        row.addStretch(1)
        gl.addLayout(row)
        self.up_group = g
        ol.addWidget(g)

        g = QGroupBox("저장")
        gl = QVBoxLayout(g)
        self.out_same = QRadioButton("원본과 같은 폴더")
        self.out_same.setChecked(True)
        self.out_other = QRadioButton("다른 폴더:")
        row = QHBoxLayout()
        self.out_dir = QLineEdit()
        self.out_dir.setPlaceholderText("폴더 고르기…")
        pick = QPushButton("고르기…")
        pick.clicked.connect(self._pick_out)
        row.addWidget(self.out_other)
        row.addWidget(self.out_dir, 1)
        row.addWidget(pick)
        gl.addWidget(self.out_same)
        gl.addLayout(row)
        self.move_originals = QCheckBox("다 바꾼 뒤 원본은 보관함으로 (지우기, [기록]에서 되돌림)")
        gl.addWidget(self.move_originals)
        ol.addWidget(g)
        ol.addStretch(1)
        brow = QHBoxLayout()
        self.btn_start = QPushButton("변환 시작")
        util.primary(self.btn_start)
        self.btn_start.clicked.connect(self._start)
        self.btn_stop = QPushButton("멈추기")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self._stop)
        brow.addWidget(self.btn_start)
        brow.addWidget(self.btn_stop)
        scroll = util.scrollable(opts)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(360)
        scroll.setMaximumWidth(430)
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.addWidget(scroll, 1)
        brow.setContentsMargins(6, 0, 0, 0)
        right.addLayout(brow)  # 변환 시작은 스크롤 밖에 늘 보이게
        self._opts, self._opts_scroll = opts, scroll
        body.add(right)
        self._sync_media()
        self._sync_upscale()
        self._refresh_langs()

    # ---------- 자세히: 원본 ↔ 새 파일, 오디오 트랙 ----------
    def _build_details(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 4, 0, 0)
        self.det_title = QLabel("자세히: 목록에서 파일을 누르면 원본과 새 파일을 나란히 보여 줘요.")
        self.det_title.setStyleSheet(f"color:{GRAY}")
        v.addWidget(self.det_title)
        h = QHBoxLayout()
        v.addLayout(h, 1)
        self.cmp = QTreeWidget()
        util.no_delete_key(self.cmp, "원본과 새 파일을 견줘 보는 표")
        util.no_drag_select(self.cmp, "보기만 하는 표")
        self.cmp.setHeaderLabels(["항목", "원본", "새 파일"])
        self.cmp.setRootIsDecorated(False)
        self.cmp.setAlternatingRowColors(True)
        util.setup_tree(self.cmp, {0: 105, 1: 215}, sort=False)
        h.addWidget(self.cmp, 5)
        self.track_box = QGroupBox("오디오 트랙 (이 파일만)")
        tv = QVBoxLayout(self.track_box)
        self.tracks = QTreeWidget()
        util.no_delete_key(self.tracks, "오디오 트랙을 고르는 표")
        util.drag_select(self.tracks)
        self.tracks.setHeaderHidden(True)
        self.tracks.setRootIsDecorated(False)
        self.tracks.itemChanged.connect(lambda *_: self._tracks_edited())
        tv.addWidget(self.tracks, 1)
        row = QHBoxLayout()
        b_up = QPushButton("▲ 위로")
        b_up.clicked.connect(lambda: self._move_track(-1))
        b_down = QPushButton("▼ 아래로")
        b_down.clicked.connect(lambda: self._move_track(1))
        b_reset = QPushButton("규칙대로")
        b_reset.setToolTip("이 파일만 따로 고른 것을 지우고 오른쪽 '오디오 트랙' 규칙을 따라요.")
        b_reset.clicked.connect(self._reset_tracks)
        for b in (b_up, b_down, b_reset):
            row.addWidget(b)
        row.addStretch(1)
        tv.addLayout(row)
        self.track_note = QLabel("")
        self.track_note.setWordWrap(True)
        self.track_note.setStyleSheet(f"color:{GRAY}")
        tv.addWidget(self.track_note)
        h.addWidget(self.track_box, 3)
        self.track_box.setVisible(False)
        return w

    def _current_path(self) -> str:
        it = self.tree.currentItem()
        if not it:
            return ""
        i = self.tree.indexOfTopLevelItem(it)
        return self.paths[i] if 0 <= i < len(self.paths) else ""

    def _rule_options(self) -> convert.MediaOptions:
        return convert.MediaOptions(audio=self.audio_rule.currentData() or "all",
                                    audio_lang=self.audio_lang.currentData() or "")

    def _show_details(self):
        p = self._current_path()
        k = winfs.norm(p) if p else ""
        self._shown = k
        self.cmp.clear()
        if not p:
            self.det_title.setText("자세히: 목록에서 파일을 누르면 원본과 새 파일을 나란히 보여 줘요.")
            self.track_box.setVisible(False)
            return
        info = self.infos.get(k)
        if convert.kind_of(p) == "image":
            src_rows = convert.image_details(p)
        elif info is not None:
            src_rows = convert.media_details(info, p)
        else:
            src_rows = [("형식", "읽는 중…")]
        dst = self.dst_paths.get(k, "")
        dst_rows = self.dst_rows.get(k, [])
        self.det_title.setText(f"자세히: {os.path.basename(p)}" + (f"  →  {os.path.basename(dst)}" if dst else
                                                                    "  (아직 안 바꿈)"))
        bold = QFont()
        bold.setBold(True)
        for lab, a, b, differs in convertjob.compare(p, src_rows, dst, dst_rows):
            it = QTreeWidgetItem([lab, a, b])
            it.setToolTip(1, a)
            it.setToolTip(2, b)
            if differs:
                it.setForeground(2, QColor(BLUE))
                it.setFont(2, bold)
            self.cmp.addTopLevelItem(it)
        self._fill_tracks(p, info)

    def _fill_tracks(self, path: str, info: convert.MediaInfo | None):
        k = winfs.norm(path)
        show = bool(info and info.audio) and self.media_preset.currentData() not in ("mp3", "m4a", "flac", "wav")
        self.track_box.setVisible(show)
        if not show:
            return
        self._filling = True
        self.tracks.clear()
        plan = self.track_plan.get(k)
        # 따로 고른 게 없으면 오른쪽 규칙대로 했을 때 모습을 보여 준다
        o = self._rule_options() if plan is None else convert.MediaOptions(tracks=plan)
        plan_view, rest = convertjob.tracks_view(o, info)
        for i in plan_view + rest:
            t = info.audio[i]
            it = QTreeWidgetItem([t.label(default_text="원래 기본")])
            it.setData(0, Qt.ItemDataRole.UserRole, i)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(0, Qt.CheckState.Checked if i in plan_view else Qt.CheckState.Unchecked)
            it.setToolTip(0, t.label())
            self.tracks.addTopLevelItem(it)
        self._filling = False
        self._bold_first()
        self._update_track_note(path, info)

    def _bold_first(self):
        """체크된 것 중 맨 위(= 새 파일의 기본 소리)를 굵게."""
        first = True
        for n in range(self.tracks.topLevelItemCount()):
            it = self.tracks.topLevelItem(n)
            f = it.font(0)
            on = first and it.checkState(0) == Qt.CheckState.Checked
            f.setBold(on)
            self._filling = True
            it.setFont(0, f)
            it.setToolTip(0, it.text(0) + ("\n→ 새 파일의 기본 소리" if on else ""))
            self._filling = False
            if on:
                first = False

    def _plan_from_list(self) -> list[int]:
        out = []
        for n in range(self.tracks.topLevelItemCount()):
            it = self.tracks.topLevelItem(n)
            if it.checkState(0) == Qt.CheckState.Checked:
                out.append(int(it.data(0, Qt.ItemDataRole.UserRole)))
        return out

    def _tracks_edited(self):
        if self._filling:
            return
        p = self._current_path()
        if not p:
            return
        k = winfs.norm(p)
        info = self.infos.get(k)
        order = self._plan_from_list()
        listed = [int(self.tracks.topLevelItem(n).data(0, Qt.ItemDataRole.UserRole))
                  for n in range(self.tracks.topLevelItemCount())]
        if info and order == list(range(len(info.audio))) and listed == order:
            self.track_plan.pop(k, None)  # 원래 그대로면 따로 고른 게 아님
        else:
            self.track_plan[k] = order
        self._mark_plan(p)
        self._bold_first()
        self._update_track_note(p, info)

    def _move_track(self, step: int):
        it = self.tracks.currentItem()
        if not it:
            return
        i = self.tracks.indexOfTopLevelItem(it)
        j = i + step
        if not 0 <= j < self.tracks.topLevelItemCount():
            return
        self._filling = True
        item = self.tracks.takeTopLevelItem(i)
        self.tracks.insertTopLevelItem(j, item)
        self.tracks.setCurrentItem(item)
        self._filling = False
        self._tracks_edited()

    def _reset_tracks(self):
        p = self._current_path()
        if not p:
            return
        self.track_plan.pop(winfs.norm(p), None)
        self._mark_plan(p)
        self._fill_tracks(p, self.infos.get(winfs.norm(p)))

    def _update_track_note(self, path: str, info: convert.MediaInfo | None):
        if not info:
            return
        k = winfs.norm(path)
        if k in self.track_plan:
            o = convert.MediaOptions(tracks=self.track_plan[k])
            head = "이 파일은 따로 고른 대로 넣어요."
        else:
            o = self._rule_options()
            head = f"지금은 오른쪽 규칙('{self.audio_rule.currentText()}')대로 넣어요. 체크·순서를 바꾸면 이 파일만 따로 해요."
        self.track_note.setText(f"{head}\n→ {convertjob.tracks_text(o, info)} 체크된 것 중 맨 위(굵은 글씨)가 기본 소리예요.")

    def _mark_plan(self, path: str):
        k = winfs.norm(path)
        for i, p in enumerate(self.paths):
            if winfs.norm(p) == k:
                it = self.tree.topLevelItem(i)
                if it:
                    base = self.descs.get(k, it.text(2))
                    it.setText(2, base + ("  · 소리 따로 고름" if k in self.track_plan else ""))
                    it.setForeground(2, QColor(BLUE if k in self.track_plan else "#1f2328"))
                break

    def _refresh_langs(self):
        """목록의 영상들에 든 소리 언어로 '언어' 고르기를 채운다."""
        counts: dict[str, int] = {}
        for p in self.paths:
            info = self.infos.get(winfs.norm(p))
            if not info:
                continue
            for code in dict.fromkeys((a.lang or "").lower() for a in info.audio):
                if convert.lang_name(code):
                    counts[code] = counts.get(code, 0) + 1
        cur = self.audio_lang.currentData()
        self.audio_lang.blockSignals(True)
        self.audio_lang.clear()
        for code, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
            self.audio_lang.addItem(f"{convert.lang_name(code)} ({code}) · 파일 {n}개", code)
        if not counts:
            self.audio_lang.addItem("(목록의 영상에 언어 표시가 없어요)", "")
        i = self.audio_lang.findData(cur)
        self.audio_lang.setCurrentIndex(max(0, i))
        self.audio_lang.blockSignals(False)
        self._sync_audio()

    def _sync_audio(self, *_):
        need = self.audio_rule.currentData() in ("lang_first", "lang_only")
        self.audio_lang.setEnabled(need and bool(self.audio_lang.currentData()))
        if self._current_path():
            self._show_details()  # 규칙이 바뀌면 오디오 트랙 모습도 다시

    def _sync_media(self, *_):
        p = self.media_preset.currentData()
        enc = p in ("h264", "h265")
        self.media_quality.setEnabled(enc)
        self.media_height.setEnabled(enc)
        self.media_gpu.setEnabled(enc)
        if hasattr(self, "up_method"):
            self._sync_upscale()
        if hasattr(self, "track_box"):
            self._show_details()
        ff = convert.find_ffmpeg()
        if ff:
            where = "PC에 깔린 ffmpeg" if os.path.basename(os.path.dirname(ff)) != "binaries" else "방주에 든 ffmpeg"
            self.ffmpeg_note.setText(f"영상·소리 변환: ffmpeg 있음 ({where})")
        else:
            self.ffmpeg_note.setText("영상·소리 변환에 필요한 ffmpeg가 없어요. 방주를 닫고 run.bat을 다시 "
                                     "실행하면 파일 변환에 필요한 ffmpeg를 설치해요. 사진 변환은 지금도 돼요.")

    def _upscaling(self) -> tuple[bool, bool]:
        """(사진 확대, 영상 확대)를 골랐는지."""
        return (convertjob.image_upscaling(str(self.img_side.currentData())),
                convertjob.media_upscaling(str(self.media_preset.currentData()), str(self.media_height.currentData())))

    def _sync_upscale(self, *_):
        img, vid = self._upscaling()
        self.up_method.setEnabled(img or vid)
        ai = bool(self.up_method.currentData())
        tool = convert.find_ai_tool()
        for b in (self.btn_ai_page, self.btn_ai_dir, self.btn_ai_find):
            b.setVisible(ai and not tool)
        if not (img or vid):
            self.ai_note.setText("사진 '크기'나 영상 '화면 크기'에서 '확대'를 고르면 써요.")
        elif not ai:
            self.ai_note.setText("픽셀 사이를 부드럽게 메워서 늘려요. 빠르지만 흐린 곳이 선명해지지는 않아요.")
        elif tool:
            self.ai_note.setText("AI(Real-ESRGAN)가 그래픽카드로 세부를 그려 넣어요. 사진은 몇 초, "
                                 "영상은 아주 오래 걸려요(장면을 한 장씩 확대해서 1분 영상 = 약 1,800장). "
                                 f"프로그램: {tool}")
        else:
            self.ai_note.setText(
                "AI 확대 프로그램(Real-ESRGAN, 약 40MB)이 아직 없어요. [받는 곳 열기]에서 "
                "'realesrgan-ncnn-vulkan-…-windows.zip'을 받아 [bin 폴더 열기]로 연 폴더에 압축을 풀고 "
                "[다시 찾기]를 눌러 주세요. 없으면 일반 방법으로 해요.")

    def _open_ai_dir(self):
        d = convert.ai_folder()
        os.makedirs(d, exist_ok=True)
        util.open_path(d)

    def _pick_out(self):
        d = QFileDialog.getExistingDirectory(self, "저장할 폴더 고르기")
        if d:
            self.out_dir.setText(os.path.normpath(d))
            self.out_other.setChecked(True)

    # ---------- 목록 ----------
    def _body_mode(self, horizontal: bool):
        """1.1.2: 나란히 놓을 때는 방법 칸 폭을 정하고 그 안에서 스크롤. 위아래로 쌓으면 폭은 화면 폭에 맞추고
        높이는 다 보이게 (화면 전체가 한 번에 스크롤되게)."""
        sc = self._opts_scroll
        if horizontal:
            sc.setMinimumWidth(360)
            sc.setMaximumWidth(430)
            sc.setMinimumHeight(1)
        else:
            sc.setMinimumWidth(1)
            sc.setMaximumWidth(16777215)
            sc.setMinimumHeight(self._opts.sizeHint().height() + 4)

    def add_paths(self, paths: list[str]) -> int:
        new = expand(paths, want=lambda p: bool(convert.kind_of(p)))
        have = {winfs.norm(p) for p in self.paths}
        added = 0
        fresh: list[str] = []
        for p in new:
            if os.path.isdir(p) or not convert.kind_of(p):
                continue
            k = winfs.norm(p)
            if k in have:
                continue
            have.add(k)
            self.paths.append(p)
            it = util.SortItem(self.tree)
            it.setText(0, os.path.basename(p))
            it.setText(1, KIND_LABEL[convert.kind_of(p)])
            it.setText(2, "읽는 중…")
            it.setForeground(2, QColor("#57606a"))
            try:
                it.setText(3, fmt.size(os.path.getsize(winfs.long_path(p))))
            except OSError:
                pass
            it.setText(5, os.path.dirname(p))
            it.setToolTip(0, p)
            added += 1
            fresh.append(p)
        skipped = sum(1 for p in paths if os.path.isfile(p) and not convert.kind_of(p))
        self._update_status(skipped)
        if fresh:
            t = InfoThread(fresh)
            t.found.connect(self._on_info)
            t.finished.connect(lambda t=t: self._info_threads.remove(t) if t in self._info_threads else None)
            self._info_threads.append(t)
            t.start()
        return added

    def _on_info(self, path: str, text: str, info=None):
        k = winfs.norm(path)
        self.descs[k] = text
        if info is not None:
            self.infos[k] = info
        for i, p in enumerate(self.paths):
            if winfs.norm(p) == k:
                it = self.tree.topLevelItem(i)
                if it:
                    it.setText(2, text)
                    it.setToolTip(2, text + ("\n" + "\n".join(a.label() for a in info.audio)
                                             if info is not None and len(info.audio) > 1 else ""))
                    it.setForeground(2, QColor("#1f2328"))
                break
        if info is not None and info.audio:
            self._refresh_langs()
        if k == self._shown:
            self._show_details()

    def _update_status(self, skipped: int = 0):
        kinds = [convert.kind_of(p) for p in self.paths]
        if not kinds:
            self.status.setText("파일을 끌어다 놓거나 [파일 추가…]로 넣어 주세요.")
        else:
            parts = [f"{KIND_LABEL[k]} {kinds.count(k):,}개" for k in ("image", "video", "audio") if kinds.count(k)]
            self.status.setText(" · ".join(parts) + (f" · 바꿀 수 없는 파일 {skipped:,}개는 뺐어요" if skipped else ""))

    def _remove_selected(self):
        if self._busy():
            return
        for it in self.tree.selectedItems():
            i = self.tree.indexOfTopLevelItem(it)
            self.tree.takeTopLevelItem(i)
            k = winfs.norm(self.paths[i])
            for d in (self.infos, self.descs, self.dst_rows, self.dst_paths, self.track_plan):
                d.pop(k, None)
            del self.paths[i]
        self._update_status()
        self._refresh_langs()
        self._show_details()

    def _clear(self):
        if self._busy():
            return
        self.paths = []
        self.tree.clear()
        for d in (self.infos, self.descs, self.dst_rows, self.dst_paths, self.track_plan):
            d.clear()
        self._update_status()
        self._refresh_langs()
        self._show_details()

    def _busy(self) -> bool:
        return bool(self._thread and self._thread.isRunning())

    def _open_result(self, item, _col):
        p = item.data(4, util.SORT_ROLE + 10)
        if p and os.path.exists(p):
            util.reveal(p)

    # ---------- 변환 ----------
    def _start(self):
        if self._busy() or not self.paths:
            return
        if convertjob.busy():  # 1.14.0: 모아 안의 파일 변환과 겹치지 않게
            QMessageBox.information(self, "파일 변환", "모아에서 시킨 파일 변환을 하는 중이에요. 끝난 뒤에 다시 해 주세요.")
            return
        out_dir = ""
        if self.out_other.isChecked():
            out_dir = self.out_dir.text().strip()
            if not out_dir or not os.path.isdir(out_dir):
                QMessageBox.information(self, "파일 변환", "저장할 폴더를 골라 주세요.")
                return
        jobs = [(i, p, convert.kind_of(p)) for i, p in enumerate(self.paths)]
        media = [j for j in jobs if j[2] != "image"]
        if media and not convert.find_ffmpeg():
            QMessageBox.information(self, "파일 변환",
                                    "영상·소리를 바꾸려면 ffmpeg가 필요해요.\n방주를 닫고 run.bat을 다시 실행하면 "
                                    "파일 변환에 필요한 ffmpeg를 설치해요.\n\n이번에는 사진만 바꿀게요.")
            jobs = [j for j in jobs if j[2] == "image"]
            if not jobs:
                return
        preset = self.media_preset.currentData()
        if media and preset in convert.AUDIO_ONLY and any(j[2] == "video" for j in jobs):
            if QMessageBox.question(self, "파일 변환", "영상에서 소리만 뽑아요. 계속할까요?") \
                    != QMessageBox.StandardButton.Yes:
                return
        ai = self.up_method.currentData() or ""
        up_img, up_vid = self._upscaling()
        if ai and (up_img or up_vid) and not convert.find_ai_tool():
            if QMessageBox.question(self, "파일 변환",
                                    "AI 확대 프로그램(Real-ESRGAN)이 아직 없어요.\n일반 방법(부드럽게 늘림)으로 확대할까요?") \
                    != QMessageBox.StandardButton.Yes:
                return
            ai = ""
        if ai and up_vid and any(j[2] == "video" for j in jobs):
            if QMessageBox.question(self, "파일 변환",
                                    "영상을 AI로 확대하면 아주 오래 걸리고, 잠깐 쓰는 공간도 많이 필요해요"
                                    "(장면을 사진으로 모두 뽑아서 확대한 뒤 다시 영상으로 만들어요).\n"
                                    "짧은 영상으로 먼저 해 보는 걸 권해요. 계속할까요?") != QMessageBox.StandardButton.Yes:
                return
        img = convertjob.image_options({
            "format": self.img_fmt.currentData(), "quality": self.img_quality.value(), "size": self.img_side.currentData(),
            "exif": self.img_exif.isChecked(), "ai": ai})
        med = convertjob.media_options({
            "preset": preset, "quality": self.media_quality.currentData(), "size": self.media_height.currentData(),
            "gpu": self.media_gpu.isChecked(), "audio": self.audio_rule.currentData() or "all",
            "audio_lang": self.audio_lang.currentData() or "", "denoise": self.media_denoise.currentData() or "", "ai": ai})
        if med.audio in ("lang_first", "lang_only") and not med.audio_lang and media:
            QMessageBox.information(self, "파일 변환", "목록의 영상에 언어 표시가 없어서 언어로 고를 수 없어요.\n"
                                    "파일을 누르고 아래 '오디오 트랙'에서 직접 골라 주세요.")
            return
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            it.setText(4, "기다리는 중")
            it.setForeground(4, QColor("#57606a"))
        self._total = len(jobs)
        self._done = 0
        self.bar.setRange(0, self._total * 100)
        self.bar.setValue(0)
        self.bar.setVisible(True)
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        for k in [k for k in self.dst_rows]:
            self.dst_rows.pop(k, None)
            self.dst_paths.pop(k, None)
        self._thread = ConvertThread(self.s, jobs, convertjob.Plan(
            image=img, media=med, out_dir=out_dir, move_originals=self.move_originals.isChecked(),
            tracks=dict(self.track_plan)))
        self._thread.dst_details.connect(self._on_dst_details)
        self._thread.file_progress.connect(self._on_progress)
        self._thread.file_done.connect(self._on_done)
        self._thread.finished_all.connect(self._on_finished)
        self._thread.start()

    def _stop(self):
        if self._thread:
            self._thread.requestInterruption()
            self.btn_stop.setEnabled(False)

    def _on_progress(self, row: int, frac: float):
        it = self.tree.topLevelItem(row)
        if it:
            it.setText(4, f"바꾸는 중 {frac * 100:.0f}%")
            it.setForeground(4, QColor("#0969da"))
        self.bar.setValue(self._done * 100 + int(frac * 100))

    def _on_done(self, row: int, ok: bool, dst: str, note: str, text: str):
        self._done += 1
        self.bar.setValue(self._done * 100)
        it = self.tree.topLevelItem(row)
        if not it:
            return
        if ok:
            src = self.paths[row] if row < len(self.paths) else ""
            it.setText(4, text)
            it.setForeground(4, QColor("#1a7f37"))
            it.setData(4, util.SORT_ROLE + 10, dst)
            if src:
                self.dst_paths[winfs.norm(src)] = dst
            it.setToolTip(4, dst + (f"\n{note}" if note else "") + "\n(두 번 누르면 폴더에서 보여 줘요)")
        else:
            it.setText(4, note or "실패")
            it.setForeground(4, QColor("#cf222e"))
            it.setToolTip(4, note)

    def _on_dst_details(self, src: str, rows):
        k = winfs.norm(src)
        self.dst_rows[k] = list(rows or [])
        if k == self._shown:
            self._show_details()

    def _on_finished(self, ok: int, bad: int, note: str):
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.bar.setVisible(False)
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            if it.text(4) == "기다리는 중" or it.text(4).startswith("바꾸는 중"):
                it.setText(4, "멈춤")
        msg = f"{ok:,}개를 바꿨어요." + (f" 못 바꾼 것 {bad:,}개." if bad else "") + (f" {note}." if note else "")
        self.status.setText(msg)
        win = self.window()
        if hasattr(win, "statusBar"):
            win.statusBar().showMessage(msg, 8000)

    def is_busy(self) -> bool:
        return self._busy()

    def shutdown(self):
        """앱을 닫을 때: 변환(ffmpeg·AI 부품)을 멈추고 기다린다. 만들다 만 새 파일은 지운다."""
        for t in [self._thread, *self._info_threads]:
            if t and t.isRunning():
                t.requestInterruption()
        for t in [self._thread, *self._info_threads]:
            if t and t.isRunning():
                t.wait(8000)
