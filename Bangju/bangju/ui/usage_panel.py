"""용량 보기의 오른쪽 패널: 고른 폴더(또는 파일)의 정보."""

from __future__ import annotations

import html
import os

from PySide6.QtCore import QFileInfo, QObject, QRunnable, QSize, QStorageInfo, Qt, QThreadPool, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (
    QFileIconProvider, QHBoxLayout, QLabel, QMenu, QPushButton, QTreeWidget,
    QVBoxLayout, QWidget,
)

from bangju.core import filetypes, fmt, usage
from bangju.core.explain import Knowledge
from bangju.ui import kinds, thumbs, util
from bangju.ui.ai_box import AskAIBox

ROLE = Qt.ItemDataRole.UserRole
LIST_ICON = QSize(64, 36)


def file_key(f: usage.FileInfo) -> str:
    return thumbs.key_for(f"{f.path}|{f.size}|{f.mtime}")


def media_kind(f: usage.FileInfo) -> str | None:
    k = filetypes.kind_of(f.name)
    return k if k in ("image", "video") else None


class _Signals(QObject):
    largest = Signal(int, object)


class _LargestTask(QRunnable):
    def __init__(self, token: int, db_path: str, d: usage.DirInfo, signals: _Signals):
        super().__init__()
        self.token, self.db_path, self.d, self.signals = token, db_path, d, signals

    def run(self):
        try:
            db = usage.UsageDB(self.db_path)
            try:
                rows = db.largest_files(self.d, 10)
            finally:
                db.close()
        except Exception:  # noqa: BLE001
            rows = []
        self.signals.largest.emit(self.token, rows)


class UsagePanel(QWidget):
    findDuplicates = Signal(str)
    holdRequested = Signal(list)  # 1.11.0: 이 파일들을 보관함으로 (경로 목록)

    def __init__(self, thumb_service: thumbs.ThumbnailService, kb: Knowledge, parent=None, settings=None):
        super().__init__(parent)
        self.thumbs = thumb_service
        self.kb = kb
        self.setMinimumWidth(200)
        self._token = 0
        self._dir: usage.DirInfo | None = None
        self._file: usage.FileInfo | None = None
        self._big_key: str | None = None
        self._icons = QFileIconProvider()
        self._signals = _Signals()
        self._signals.largest.connect(self._on_largest)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self.thumbs.ready.connect(self._on_thumb)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        # 1.1.3: 위(정보·종류 막대) / 종류 표 / 파일 목록 사이 경계선을 끌어 크기를 바꾼다
        info = QWidget()
        top = QVBoxLayout(info)
        top.setContentsMargins(0, 0, 0, 0)
        self.heading = QLabel("용량 보기")
        f = self.heading.font()
        f.setPointSizeF(f.pointSizeF() * 1.2)
        f.setBold(True)
        self.heading.setFont(f)
        self.heading.setWordWrap(True)
        top.addWidget(self.heading)
        self.path = QLabel()
        self.path.setWordWrap(True)
        self.path.setStyleSheet("color:#57606a")
        self.path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        top.addWidget(self.path)

        brow = QHBoxLayout()
        self.badge = QLabel()
        self.badge.setStyleSheet(
            "background:#fff1e5; color:#bc4c00; border-radius:6px; padding:3px 6px; font-weight:bold;"
        )
        self.badge.hide()
        brow.addWidget(self.badge)
        brow.addStretch(1)
        top.addLayout(brow)

        self.stats = QLabel()
        self.stats.setWordWrap(True)
        self.stats.setTextFormat(Qt.TextFormat.RichText)
        top.addWidget(self.stats)

        self.thumb = util.ScaledImageLabel(thumbs.LARGE.height())
        self.thumb.hide()
        top.addWidget(self.thumb)

        self.bar = kinds.KindBar()
        top.addWidget(self.bar)
        top.addStretch(1)
        self.legend = QTreeWidget()
        util.no_delete_key(self.legend, "종류별 용량을 보는 표")
        util.no_drag_select(self.legend, "보기만 하는 표")
        self.legend.setHeaderLabels(["종류", "용량", "비율", "파일"])
        self.legend.setRootIsDecorated(False)
        self.legend.setSelectionMode(QTreeWidget.SelectionMode.NoSelection)
        self.legend.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.legend_sorter = util.setup_tree(self.legend, {0: 90, 1: 75, 2: 55}, first_desc={1, 2, 3})
        self.legend.setMinimumHeight(60)

        self.files_box = QWidget()
        fl = QVBoxLayout(self.files_box)
        fl.setContentsMargins(0, 4, 0, 0)
        self.files_title = QLabel()
        ft = self.files_title.font()
        ft.setBold(True)
        self.files_title.setFont(ft)
        fl.addWidget(self.files_title)
        self.files = QTreeWidget()
        util.delete_key(self.files, self._hold_listed, util.FILES_TIP)  # 1.11.0: 보관함으로 (용량 보기 탭이 묻고 옮긴다)
        util.drag_select(self.files)
        self.files.setHeaderLabels(["이름", "용량", "위치"])
        self.files.setRootIsDecorated(False)
        self.files.setIconSize(LIST_ICON)
        self.files_sorter = util.setup_tree(self.files, {0: 220, 1: 75}, first_desc={1})
        self.files.itemDoubleClicked.connect(self._open_listed)
        self.files.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.files.customContextMenuRequested.connect(self._files_menu)
        self.files.setMinimumHeight(60)
        fl.addWidget(self.files, 1)
        self.list_thumbs = thumbs.TreeThumbs(self.files, self.thumbs, self._thumb_info)

        lower = QWidget()
        lower_l = QVBoxLayout(lower)
        lower_l.setContentsMargins(0, 0, 0, 0)
        row = util.FlowLayout()
        self.btn_a = QPushButton()
        self.btn_b = QPushButton()
        self.btn_a.clicked.connect(self._button_a)
        self.btn_b.clicked.connect(self._button_b)
        row.addWidget(self.btn_a)
        row.addWidget(self.btn_b)
        lower_l.addLayout(row)
        self.ai = AskAIBox()
        lower_l.addWidget(self.ai)
        info_area = util.scrollable(info)
        info_area.setMinimumHeight(50)
        self.split = util.vsplit(settings, "usage_panel2", info_area, self.legend, self.files_box,
                                 stretch=(0, 0, 1), fit=(0, 1))
        lay.addWidget(self.split, 1)
        lay.addWidget(lower)  # 버튼·AI는 경계선 밖 맨 아래 (빈 화면일 때 가운데 떠 있지 않게)
        self.show_empty()

    # ---------- 공통 ----------
    def _set_visible(self, *, folder: bool, file: bool):
        for w in (self.bar, self.legend, self.files_box):
            w.setVisible(folder)
        self.thumb.setVisible(False)
        self.btn_a.setVisible(folder or file)
        self.btn_b.setVisible(folder or file)

    def show_empty(self, text: str = "드라이브나 폴더를 고르고 [용량 계산]을 누르면 여기에 정보가 나와요."):
        self._token += 1
        self._dir = self._file = None
        self._big_key = None
        self.heading.setText("용량 보기")
        self.path.setText(text)
        self.badge.hide()
        self.stats.setText("")
        self._set_visible(folder=False, file=False)
        self.ai.clear()

    # ---------- 폴더 ----------
    def show_dir(self, db: usage.UsageDB, d: usage.DirInfo):
        self._token += 1
        self._dir, self._file, self._big_key = d, None, None
        self._db_path = db.path
        self._set_visible(folder=True, file=False)
        self.heading.setText(d.name)
        self.path.setText(d.path)
        badges = []
        if d.engine:
            badges.append(f"{d.engine} 게임")
        places = self.kb.match(os.path.join(d.path, "x"))
        if places:
            badges.append(places[0].title)
        self.badge.setText("  ·  ".join(badges))
        self.badge.setVisible(bool(badges))

        lines = [
            f"<b>{fmt.size(d.size)}</b> · 파일 {d.files:,}개 · 폴더 {d.dirs_total:,}개"
            + (f" · 마지막 수정 {fmt.when(d.mtime)}" if d.mtime else "")
        ]
        if places:
            lines.append(f"<span style='color:#57606a'>{html.escape(places[0].desc)}</span>")
        if d.err:
            lines.append(f"<span style='color:#cf222e'>{html.escape(d.err)}</span>")
        if d.parent is None:
            lines += self._root_notes(db, d)
        self.stats.setText("<br>".join(lines))

        rows = kinds.ordered(d.kinds)
        self.ai.set_subject("folder", {
            "이름": d.name, "경로": d.path, "용량": fmt.size(d.size), "파일 수": f"{d.files:,}",
            "하위 폴더 수": f"{d.dirs_total:,}", "마지막 수정": fmt.when(d.mtime) if d.mtime else "",
            "들어 있는 종류": [f"{kinds.label(k)} {fmt.size(b)}" for k, b, _c in rows[:5]],
            "게임 엔진": d.engine or "",
        }, search=d.name)
        self.bar.set_parts([(k, b) for k, b, _c in rows])
        self.legend.clear()
        for k, b, c in rows:
            it = util.SortItem([kinds.label(k), fmt.size(b), f"{b / d.size * 100:.1f}%" if d.size else "", f"{c:,}"])
            util.set_sort_keys(it, {1: b, 2: b, 3: c})
            it.setIcon(0, kinds.swatch(k))
            self.legend.addTopLevelItem(it)
        self.legend_sorter.apply()
        # 종류 수만큼만 높이를 잡는다
        row_h = self.legend.sizeHintForRow(0) if rows else 20
        self.legend.setFixedHeight(self.legend.header().sizeHint().height() + max(1, len(rows)) * row_h + 6)

        self.files.clear()
        self.list_thumbs.reset()
        self.btn_a.setText("탐색기에서 열기")
        self.btn_b.setText("이 폴더에서 중복 찾기")
        if d.is_leaf:
            listed = db.own_files(d, 1000)
            more = d.own_files - len(listed)
            self.files_title.setText(
                f"이 폴더의 파일 {d.own_files:,}개" + (f" (큰 순서로 {len(listed):,}개만 보여요)" if more > 0 else "")
            )
            self._fill_files(listed, show_folder=False)
        else:
            self.files_title.setText("가장 큰 파일 10개 (하위 폴더 포함) · 찾는 중…")
            self._pool.start(_LargestTask(self._token, db.path, d, self._signals))

    def _root_notes(self, db: usage.UsageDB, d: usage.DirInfo) -> list[str]:
        out = []
        m = db.meta
        out.append(
            f"<span style='color:#57606a'>{fmt.when(m.get('scanned_at', 0))}에 계산한 결과 "
            f"({m.get('seconds', 0)}초 걸림)</span>"
        )
        if os.path.dirname(d.path) == d.path:  # 드라이브 전체
            info = QStorageInfo(d.path)
            if info.isValid() and info.bytesTotal() > 0:
                used = info.bytesTotal() - info.bytesFree()
                out.append(
                    f"드라이브 {fmt.size(info.bytesTotal())} 중 {fmt.size(used)} 사용 중. "
                    f"이 중 {fmt.size(d.size)}를 파일로 셌어요"
                    + (" (나머지는 권한이 없어 못 읽은 폴더나 윈도우가 쓰는 공간이에요)" if used > d.size else "")
                    + "."
                )
        if m.get("errors"):
            out.append(f"읽지 못한 폴더·파일 {m['errors']:,}개 (권한이 없는 곳)")
        if m.get("cloud_files"):
            out.append(
                f"OneDrive 온라인 전용 파일 {m['cloud_files']:,}개({fmt.size(m.get('cloud_bytes', 0))})는 "
                "디스크를 쓰지 않아 빼고 계산했어요"
            )
        return out

    def _on_largest(self, token: int, rows):
        if token != self._token:
            return
        self.files_title.setText("가장 큰 파일 10개 (하위 폴더 포함)")
        self._fill_files(rows, show_folder=True)

    def _fill_files(self, rows: list[usage.FileInfo], show_folder: bool):
        self.files.setColumnHidden(2, not show_folder)
        self.files.clear()
        self.list_thumbs.reset()
        base = self._dir.path if self._dir else ""
        for f in rows:
            folder = os.path.dirname(f.path)
            rel = os.path.relpath(folder, base) if show_folder and base else ""
            it = util.SortItem([f.name, fmt.size(f.size), "" if rel in ("", ".") else rel])
            util.set_sort_keys(it, {1: f.size})
            it.setToolTip(0, f.path)
            it.setData(0, ROLE, f)
            it.setIcon(0, self._icons.icon(QFileInfo(f.path)))
            self.files.addTopLevelItem(it)
            if media_kind(f):
                self.list_thumbs.register(it, file_key(f))
        self.files_sorter.apply()
        self.list_thumbs.schedule()

    def _thumb_info(self, item):
        f = item.data(0, ROLE)
        if not f:
            return None
        k = media_kind(f)
        return (file_key(f), f.path, k) if k else None

    # ---------- 파일 ----------
    def show_file(self, db: usage.UsageDB, f: usage.FileInfo):
        self._token += 1
        self._dir, self._file = None, f
        self._set_visible(folder=False, file=True)
        self.heading.setText(f.name)
        self.path.setText(f.path)
        self.badge.hide()
        lines = [
            f"<b>{fmt.size(f.size)}</b> · {html.escape(kinds.label(f.kind))} · 수정 {fmt.when(f.mtime)}",
        ]
        places = self.kb.match(f.path)
        if places:
            lines.append(f"<span style='color:#57606a'>{html.escape(places[0].title)} — "
                         f"{html.escape(places[0].desc)}</span>")
        self.stats.setText("<br>".join(lines))
        self.btn_a.setText("파일 열기")
        self.btn_b.setText("폴더에서 보기")
        self.ai.set_subject("file", {"이름": f.name, "경로": f.path, "크기": fmt.size(f.size),
                                     "종류": kinds.label(f.kind), "수정한 날짜": fmt.when(f.mtime)},
                            search=os.path.splitext(f.name)[0])
        k = media_kind(f)
        self._big_key = file_key(f) if k else None
        if self._big_key and not self._show_big(self._big_key):
            self.thumbs.request(self._big_key, f.path, k)

    def _show_big(self, key: str) -> bool:
        p = thumbs.cache_file(key)
        if not p.exists():
            return False
        img = QImage(str(p))
        if img.isNull():
            return False
        self.thumb.set_image(img)
        self.thumb.show()
        return True

    def _on_thumb(self, key: str):
        if key == self._big_key:
            self._show_big(key)

    # ---------- 버튼 ----------
    def _button_a(self):
        if self._dir:
            util.open_path(self._dir.path)
        elif self._file:
            util.open_path(self._file.path)

    def _button_b(self):
        if self._dir:
            self.findDuplicates.emit(self._dir.path)
        elif self._file:
            util.reveal(self._file.path)

    def _open_listed(self, item, _col):
        f = item.data(0, ROLE)
        if f:
            util.open_path(f.path)

    def _listed_paths(self) -> list[str]:
        return [f.path for it in self.files.selectedItems() if (f := it.data(0, ROLE))]

    def _hold_listed(self):
        paths = self._listed_paths()
        if paths:
            self.holdRequested.emit(paths)

    def _files_menu(self, pos):
        item = self.files.itemAt(pos)
        f = item.data(0, ROLE) if item else None
        if not f:
            return
        menu = QMenu(self)
        menu.addAction("열기", lambda: util.open_path(f.path))
        menu.addAction("폴더에서 보기", lambda: util.reveal(f.path))
        many = self._listed_paths() if item.isSelected() else [f.path]
        menu.addSeparator()
        menu.addAction((f"고른 {len(many):,}개 보관함으로…" if len(many) > 1 else "보관함으로…") + "\tDelete",
                       lambda: self.holdRequested.emit(many))
        menu.exec(self.files.viewport().mapToGlobal(pos))

    def wait(self, ms: int = 2000):
        self._pool.clear()
        self._pool.waitForDone(ms)

