"""여러 줄 고르기 (1.11.0 공통 규칙, 사용자 결정 12-23): 모든 목록에서 마우스로 끌어 여러 줄을 고른다.

목록을 만들면 꼭 둘 중 하나를 부른다 (빠뜨리면 tests/test_1110b.py 가 잡는다):
  drag_select(목록)              끌어서·Ctrl·Shift+클릭·Ctrl+A 로 여러 줄 고르기
  no_drag_select(목록, "까닭")   한 줄만 고르는 게 맞는 목록 (메뉴, 후보 하나 고르기, 보기만 하는 표)

체크 칸이 있는 목록은 여러 줄을 고른 채로 그중 하나의 체크 칸을 누르거나 스페이스를 누르면 고른 줄이 한꺼번에 바뀐다.
  many(줄들, 켤지) — 한꺼번에 바꾸는 일을 화면이 직접 할 때 (묻는 창이 있거나, 바꿀 때마다 목록을 다시 채우는 화면).
  "each" — 한 줄씩 평소처럼 (줄마다 따로 하는 일이 가벼운 화면).
  안 주면 신호를 막고 바꾼 뒤 마지막 한 번만 알린다 (줄이 수천 개여도 합계를 한 번만 다시 센다).
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QAbstractItemView, QListWidget, QStyle, QStyleOptionViewItem, QTreeWidget

PICK_TIP = "마우스로 끌거나 Ctrl·Shift를 누른 채 눌러서 여러 줄을 고를 수 있어요."


def drag_select(view, many=None, check_col: int = 0) -> None:
    view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
    view.setProperty("dragSelect", "yes")
    if isinstance(view, (QTreeWidget, QListWidget)):
        view._check_together = _CheckTogether(view, many, check_col)


def no_drag_select(view, why: str) -> None:
    view.setProperty("dragSelect", f"no: {why}")


def set_checks(view, items: list, on: bool, col: int = 0) -> None:
    """여러 줄의 체크를 바꾸고 itemChanged 는 한 번만 (마지막 줄로) 알린다."""
    want = Qt.CheckState.Checked if on else Qt.CheckState.Unchecked
    tree = isinstance(view, QTreeWidget)
    change = [it for it in items if (it.checkState(col) if tree else it.checkState()) != want]
    if not change:
        return
    was = view.blockSignals(True)
    try:
        for it in change[:-1]:
            it.setCheckState(col, want) if tree else it.setCheckState(want)
    finally:
        view.blockSignals(was)
    it = change[-1]
    it.setCheckState(col, want) if tree else it.setCheckState(want)
    view.viewport().update()


class _CheckTogether(QObject):
    """고른 줄이 여럿일 때 체크 칸 누르기·스페이스 = 고른 줄 모두. 한 줄이면 Qt가 하던 그대로."""

    def __init__(self, view, many, col: int):
        super().__init__(view)
        self.view, self.many, self.col = view, many, col
        self._armed = None
        view.installEventFilter(self)
        view.viewport().installEventFilter(self)

    # ---------- 줄 ----------
    def _state(self, it):
        return it.checkState(self.col) if isinstance(self.view, QTreeWidget) else it.checkState()

    def _checkable(self, it) -> bool:
        data = it.data(self.col, Qt.ItemDataRole.CheckStateRole) if isinstance(self.view, QTreeWidget) \
            else it.data(Qt.ItemDataRole.CheckStateRole)
        f = it.flags()
        return data is not None and bool(f & Qt.ItemFlag.ItemIsUserCheckable) and bool(f & Qt.ItemFlag.ItemIsEnabled) \
            and not it.isHidden()

    def picked(self) -> list:
        return [it for it in self.view.selectedItems() if self._checkable(it)]

    def _on_box(self, pos):
        """pos 가 체크 칸 위면 그 줄 (아니면 None)."""
        it = self.view.itemAt(pos)
        if it is None or not self._checkable(it):
            return None
        idx = self.view.indexFromItem(it, self.col) if isinstance(self.view, QTreeWidget) else self.view.indexFromItem(it)
        opt = QStyleOptionViewItem()
        opt.initFrom(self.view)
        opt.rect = self.view.visualRect(idx)
        opt.font = self.view.font()
        opt.decorationSize = self.view.iconSize() if self.view.iconSize().isValid() else opt.decorationSize
        self.view.itemDelegateForIndex(idx).initStyleOption(opt, idx)
        if isinstance(self.view, QListWidget) and self.view.viewMode() == QListWidget.ViewMode.IconMode:
            opt.decorationPosition = QStyleOptionViewItem.Position.Top
            opt.displayAlignment = Qt.AlignmentFlag.AlignCenter
        box = self.view.style().subElementRect(QStyle.SubElement.SE_ItemViewItemCheckIndicator, opt, self.view)
        return it if box.adjusted(-2, -2, 2, 2).contains(pos) else None

    def toggle(self, items: list, on: bool) -> None:
        if self.many == "each":
            for it in items:
                it.setCheckState(self.col, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        elif self.many is not None:
            self.many(items, on)
        else:
            set_checks(self.view, items, on, self.col)

    # ---------- 마우스·키 ----------
    def eventFilter(self, obj, ev):
        t = ev.type()
        if t in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick) and obj is self.view.viewport():
            self._armed = None
            if ev.button() == Qt.MouseButton.LeftButton and ev.modifiers() == Qt.KeyboardModifier.NoModifier:
                it = self._on_box(ev.position().toPoint())
                if it is not None and it.isSelected() and len(self.picked()) > 1:
                    self._armed = it  # 여기서 넘기면 고른 줄이 이 한 줄로 바뀌어 버린다
                    self.view.setFocus(Qt.FocusReason.MouseFocusReason)
                    return True
        elif t == QEvent.Type.MouseMove and self._armed is not None:
            return True
        elif t == QEvent.Type.MouseButtonRelease and self._armed is not None:
            it, self._armed = self._armed, None
            if self._on_box(ev.position().toPoint()) is it:
                self.toggle(self.picked(), self._state(it) != Qt.CheckState.Checked)
            return True
        elif t == QEvent.Type.KeyPress and obj is self.view and ev.key() == Qt.Key.Key_Space \
                and ev.modifiers() == Qt.KeyboardModifier.NoModifier:
            items = self.picked()
            if len(items) > 1:
                if not ev.isAutoRepeat():
                    self.toggle(items, any(self._state(it) != Qt.CheckState.Checked for it in items))
                return True
        return False
