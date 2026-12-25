"""큰 아이콘으로 보기 (갤러리). 1.1.

탐색기의 '큰 아이콘·아주 큰 아이콘'처럼 썸네일을 크게 늘어놓는다. 따로 목록을 들고 있지 않고,
화면의 '자세히' 목록(QTreeWidget)을 그대로 비춰 준다:
 - 맨 위 줄에 아래 줄이 있으면 그 줄은 묶음 제목(중복 그룹·연사 묶음)으로 한 줄을 차지하고, 아래 줄들이 그림이 된다.
 - 숨긴 줄(걸러 보기)은 안 보인다. 체크·고르기는 자세히 목록과 같이 움직인다(어느 쪽에서 바꿔도 같음).
 - 썸네일은 화면에 보이는 것부터 만든다(설명 패널과 같은 thumbs 폴더의 jpg를 크게 씀).
"""

from __future__ import annotations

import os

import shiboken6
from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileIconProvider, QListView, QListWidget, QListWidgetItem, QTreeWidget,
)

from bangju.core import filetypes
from bangju.ui import thumbs, util

TREE_ROLE = Qt.ItemDataRole.UserRole + 40
KEY_ROLE = Qt.ItemDataRole.UserRole + 41
SIZES = {"large": QSize(160, 112), "huge": QSize(300, 200)}
MODES = (("details", "자세히"), ("large", "큰 아이콘"), ("huge", "아주 큰 아이콘"))


class ViewSwitch(QComboBox):
    """보는 방식 고르기: 자세히 · 큰 아이콘 · 아주 큰 아이콘. 화면마다 따로 기억한다(settings.view_modes)."""

    changed = Signal(str)

    def __init__(self, settings, name: str, parent=None):
        super().__init__(parent)
        self.s = settings
        self.name = name
        for key, label in MODES:
            self.addItem(label, key)
        mode = (settings.view_modes or {}).get(name, "details")
        self.setCurrentIndex(max(0, self.findData(mode)))
        self.setToolTip("목록을 보는 방식: 자세히(표) · 큰 아이콘 · 아주 큰 아이콘(썸네일을 크게)")
        self.currentIndexChanged.connect(self._on)

    def mode(self) -> str:
        return self.currentData() or "details"

    def _on(self, _i):
        modes = dict(self.s.view_modes or {})
        modes[self.name] = self.mode()
        self.s.view_modes = modes
        self.s.save()
        self.changed.emit(self.mode())


class GalleryView(QListWidget):
    """tree를 큰 아이콘으로 비춰 보여 준다.

    info(tree_item) → (경로, 종류, 썸네일 키 또는 None) 또는 None(묶음 제목 줄·파일 아닌 줄)
    label(tree_item) → 그림 아래 두 번째 줄 글 (없으면 크기 칸 등 tree의 글을 씀)
    """

    activated = Signal(object)  # tree 줄 (두 번 눌렀을 때)
    menuRequested = Signal(object, QPoint)  # tree 줄, 화면 좌표

    def __init__(self, tree: QTreeWidget, service: thumbs.ThumbnailService, info, label=None, parent=None):
        super().__init__(parent)
        self.tree = tree
        self.service = service
        self.info = info
        self.label = label
        self.mode = "large"
        self._sync = False
        self._by_tree: dict[int, QListWidgetItem] = {}
        self._by_key: dict[str, list[QListWidgetItem]] = {}
        self._pix: dict[tuple[str, int], QIcon] = {}
        self._type_icons: dict[str, QIcon] = {}
        self._icons = QFileIconProvider()
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setWrapping(True)
        self.setSpacing(6)
        self.setUniformItemSizes(False)
        self.setWordWrap(False)
        self.setTextElideMode(Qt.TextElideMode.ElideNone)
        util.drag_select(self, many=self._check_many)  # 빈 곳에서 끌면 네모로 고르기
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        self.itemChanged.connect(self._on_changed)
        self.currentItemChanged.connect(self._on_current)
        self.itemSelectionChanged.connect(self._on_selection)
        self.itemDoubleClicked.connect(lambda it: self._tree_of(it) and self.activated.emit(self._tree_of(it)))
        tree.itemChanged.connect(self._from_tree)
        # 1.1.7: tree 줄이 지워지기 '직전'에 비춘 칸을 비운다. 예전에는 화면이 sync를 안 부르면 지워진 줄을
        # 계속 가리키다가 다시 그릴 때 앱이 통째로 꺼졌다(파일 찾기에서 맨 처음으로 뒤로 가기).
        m = tree.model()
        m.modelAboutToBeReset.connect(self._drop)
        m.rowsAboutToBeRemoved.connect(self._drop)
        self._dirty = False
        self._resync_queued = False
        service.ready.connect(self._on_thumb)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self._request_visible)
        self.verticalScrollBar().valueChanged.connect(lambda _v: self._timer.start())
        self.set_mode("large")

    # ---------- 모양 ----------
    def set_mode(self, mode: str):
        self.mode = mode if mode in SIZES else "large"
        sz = SIZES[self.mode]
        self.setIconSize(sz)
        self._pix = {}
        if self.count():
            self.sync()

    def _cell(self) -> QSize:
        sz = SIZES[self.mode]
        return QSize(sz.width() + 18, sz.height() + 2 * self.fontMetrics().height() + 16)

    def _header_width(self) -> int:
        return max(200, self.viewport().width() - 2 * self.spacing() - 4)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        w = self._header_width()
        for i in range(self.count()):
            it = self.item(i)
            if it.data(TREE_ROLE) is None or it.data(KEY_ROLE) == "__header__":
                it.setSizeHint(QSize(w, self.fontMetrics().height() + 14))
        self._timer.start()

    # ---------- 채우기 ----------
    def _drop(self, *_):
        """tree 줄이 곧 지워짐 → 그 줄을 가리키는 칸을 모두 비우고, 화면이 다시 비추지 않으면 잠시 뒤 스스로."""
        if self.count():
            self._sync = True
            try:
                self.clear()
            finally:
                self._sync = False
        self._by_tree, self._by_key = {}, {}
        self._dirty = True
        if not self._resync_queued:
            self._resync_queued = True
            # 1.4.0: 이 칸을 기준(context)으로 걸어 둔다 → 칸이 먼저 없어지면(1.3.0부터 방주가 닫은 창을 치울 때)
            # 예약도 같이 사라진다. 예전 모양은 칸이 없어진 뒤에 돌아 error.log에 오류를 남겼다.
            QTimer.singleShot(0, self, self._resync)

    def _resync(self):
        self._resync_queued = False
        if not shiboken6.isValid(self):
            return
        if self._dirty and self.isVisible():
            self.sync()

    def sync(self):
        """tree를 다시 비춘다 (목록을 새로 채우거나 걸러 보기를 바꿨을 때)."""
        self._dirty = False
        self._sync = True
        cur = self.tree.currentItem()
        self.setUpdatesEnabled(False)
        try:
            self.clear()
            self._by_tree, self._by_key = {}, {}
            bold = QFont(self.font())
            bold.setBold(True)
            hw = self._header_width()
            for i in range(self.tree.topLevelItemCount()):
                top = self.tree.topLevelItem(i)
                if top.isHidden():
                    continue
                if top.childCount():
                    h = QListWidgetItem(top.text(0))
                    h.setFont(bold)
                    h.setFlags(Qt.ItemFlag.ItemIsEnabled)
                    h.setData(KEY_ROLE, "__header__")
                    h.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                    h.setSizeHint(QSize(hw, self.fontMetrics().height() + 14))
                    self.addItem(h)
                    for j in range(top.childCount()):
                        ch = top.child(j)
                        if not ch.isHidden():
                            self._add_file(ch)
                else:
                    self._add_file(top)
        finally:
            self.setUpdatesEnabled(True)
            self._sync = False
        if cur is not None and id(cur) in self._by_tree:
            self._sync = True
            self.setCurrentItem(self._by_tree[id(cur)])
            self._sync = False
        self._timer.start()

    def _add_file(self, t):
        got = self.info(t)
        if not got:
            return
        path, kind, key = got
        it = QListWidgetItem()
        it.setData(TREE_ROLE, t)
        it.setData(KEY_ROLE, key or "")
        it.setText(self._text(t, path))
        # 1.1.6: 압축 안 파일("압축\0인코딩\0이름")은 경로 대신 자세히 목록 줄의 설명을
        it.setToolTip((t.toolTip(0) or path.split("\x00")[0]) if "\x00" in path else path)
        it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        it.setSizeHint(self._cell())
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        # 체크 상자는 자세히 목록에 실제로 체크 칸이 있는 줄만 (QTreeWidgetItem은 기본 플래그에 체크 가능이 들어 있다)
        if t.flags() & Qt.ItemFlag.ItemIsUserCheckable and t.data(0, Qt.ItemDataRole.CheckStateRole) is not None:
            flags |= Qt.ItemFlag.ItemIsUserCheckable
            it.setFlags(flags)
            it.setCheckState(t.checkState(0))
        else:
            it.setFlags(flags)
        fg = t.foreground(1)
        if fg.style() != Qt.BrushStyle.NoBrush:
            it.setForeground(fg)
        icon = self._ready_icon(key) if key else None
        if icon is None and kind == "folder":
            icon = self._icons.icon(QFileIconProvider.IconType.Folder)
        it.setIcon(icon or self._type_icon(path))
        self.addItem(it)
        self._by_tree[id(t)] = it
        if key:
            self._by_key.setdefault(key, []).append(it)

    def _text(self, t, path: str) -> str:
        fm = self.fontMetrics()
        w = SIZES[self.mode].width() + 10
        name = fm.elidedText(t.text(0) or os.path.basename(path), Qt.TextElideMode.ElideMiddle, w)
        second = self.label(t) if self.label else ""
        return name + ("\n" + fm.elidedText(second, Qt.TextElideMode.ElideRight, w) if second else "")

    def _tree_of(self, it):
        return it.data(TREE_ROLE) if it is not None else None

    # ---------- 같이 움직이기 ----------
    def _on_changed(self, it: QListWidgetItem):
        t = self._tree_of(it)
        if self._sync or t is None or not (it.flags() & Qt.ItemFlag.ItemIsUserCheckable):
            return
        if t.checkState(0) != it.checkState():
            t.setCheckState(0, it.checkState())  # 자세히 목록 쪽 처리(위험 확인 창 등)를 그대로 탄다
            if t.checkState(0) != it.checkState():  # 거기서 되돌렸으면 여기도
                self._sync = True
                it.setCheckState(t.checkState(0))
                self._sync = False

    def _check_many(self, items, on: bool):
        """1.11.0: 고른 그림의 체크를 한꺼번에. 실제 일은 자세히 목록 쪽 규칙(위험 확인 창 등)대로."""
        trees = [t for it in items if (t := self._tree_of(it)) is not None]
        self.tree._check_together.toggle(trees, on)
        self._sync = True
        try:
            for it in items:
                t = self._tree_of(it)
                if t is not None and it.checkState() != t.checkState(0):
                    it.setCheckState(t.checkState(0))
        finally:
            self._sync = False

    def _from_tree(self, t, column: int):
        if column != 0 or self._sync:
            return
        it = self._by_tree.get(id(t))
        if it is not None and (it.flags() & Qt.ItemFlag.ItemIsUserCheckable) and it.checkState() != t.checkState(0):
            self._sync = True
            it.setCheckState(t.checkState(0))
            self._sync = False

    def _on_current(self, it, _prev):
        t = self._tree_of(it)
        if t is not None and not self._sync:
            self.tree.setCurrentItem(t)

    def _on_selection(self):
        if self._sync:
            return
        self.tree.blockSignals(True)
        try:
            self.tree.clearSelection()
            for it in self.selectedItems():
                t = self._tree_of(it)
                if t is not None:
                    t.setSelected(True)
        finally:
            self.tree.blockSignals(False)

    def _menu(self, pos):
        it = self.itemAt(pos)
        t = self._tree_of(it)
        if t is None:
            return
        if not it.isSelected():
            self.setCurrentItem(it)
        self.menuRequested.emit(t, self.viewport().mapToGlobal(pos))

    # ---------- 썸네일 ----------
    def _type_icon(self, path: str) -> QIcon:
        # 1.1.5: 압축 안 파일("압축\0인코딩\0이름[\0locked]")은 안쪽 이름의 확장자로
        ext = filetypes.ext_of(path.split("\x00")[2] if path.count("\x00") >= 2 else path)
        if ext not in self._type_icons:
            from PySide6.QtCore import QFileInfo

            icon = self._icons.icon(QFileInfo("파일." + ext if "\x00" in path else path))
            if icon.isNull():
                icon = self._icons.icon(QFileIconProvider.IconType.File)
            self._type_icons[ext] = icon
        return self._type_icons[ext]

    def _ready_icon(self, key: str) -> QIcon | None:
        sz = SIZES[self.mode]
        k = (key, sz.width())
        if k in self._pix:
            return self._pix[k]
        img = self.service.memory_image(key)  # 1.1.6: 암호 걸린 압축 안의 것은 메모리에만
        if img is None:
            f = thumbs.cache_file(key)
            if not f.exists():
                return None
            img = QImage(str(f))
        if img.isNull():
            return None
        scaled = img.scaled(sz, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        icon = QIcon(QPixmap.fromImage(scaled))
        self._pix[k] = icon
        return icon

    def _request_visible(self):
        if not self.isVisible() or not self.count():
            return
        area = self.viewport().rect().adjusted(0, -100, 0, 400)
        n = 0
        for i in range(self.count()):
            it = self.item(i)
            t = self._tree_of(it)
            if t is None:
                continue
            r: QRect = self.visualItemRect(it)
            if r.bottom() < area.top():
                continue
            if r.top() > area.bottom():
                break
            got = self.info(t)
            if not got:
                continue
            path, kind, key = got
            if kind not in ("image", "video"):
                continue
            if not key:
                key = _file_key(path)
                if not key:
                    continue
                it.setData(KEY_ROLE, key)
                self._by_key.setdefault(key, []).append(it)
            icon = self._ready_icon(key)
            if icon is not None:
                it.setIcon(icon)
            elif not self.service.failed(key):
                self.service.request(key, path, kind)
            n += 1
            if n > 300:
                break

    def _on_thumb(self, key: str):
        items = self._by_key.get(key)
        if not items:
            return
        icon = self._ready_icon(key)
        if icon is None:
            return
        for it in items:
            try:
                it.setIcon(icon)
            except RuntimeError:
                pass

    def showEvent(self, e):
        super().showEvent(e)
        self._timer.start()

    def event(self, e):
        if e.type() == QEvent.Type.PaletteChange:  # 화면 밝기를 바꾸면 글자 색이 따라가게
            self.viewport().update()
        return super().event(e)


def _file_key(path: str) -> str | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return thumbs.key_for(f"{path}|{st.st_size}|{st.st_mtime}")
