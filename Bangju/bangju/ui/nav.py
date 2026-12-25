"""왼쪽 메뉴: 탭 줄 대신 묶음별로 나눈 메뉴와 아래쪽 설정 버튼.

QTabWidget에서 쓰던 이름(setCurrentIndex, currentIndex, count, currentChanged)을 그대로 쓸 수 있게 했다.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QSizePolicy,
    QStackedWidget, QToolButton, QVBoxLayout, QWidget,
)

PAGE_ROLE = Qt.ItemDataRole.UserRole

STYLE = """
#navColumn { background: #f6f8fa; border-right: 1px solid #d8dee4; }
#navTitle { color: #24292f; font-weight: 600; padding: 12px 16px 4px 16px; }
#navList { background: transparent; border: none; outline: 0; }
#navList::item { padding: 6px 10px; margin: 1px 8px; border-radius: 6px; color: #24292f; }
#navList::item:selected { background: #dbeafe; color: #0550ae; }
#navList::item:hover:!selected { background: #eaeef2; }
#navList::item:disabled { color: #6e7781; background: transparent; padding: 12px 10px 2px 10px; }
#navButton { text-align: left; padding: 6px 12px; margin: 0 8px; border: none; border-radius: 6px;
             background: transparent; color: #24292f; }
#navButton:hover { background: #eaeef2; }
#navCheck { padding: 3px 12px 3px 18px; color: #24292f; }
#navLine { color: #d8dee4; }
#navTheme QToolButton { border: none; border-radius: 5px; padding: 3px; background: transparent; }
#navTheme QToolButton:hover { background: #eaeef2; }
#navTheme QToolButton:checked { background: #dbeafe; }
"""

# 0.13.3: 화면 이름·설명 색은 두 글자에만 직접 준다. 예전처럼 오른쪽 내용 칸 전체(위젯 950여 개)에 스타일을 걸면
# 밝기를 바꿀 때마다 그 아래 전부를 다시 꾸며서 느렸다(밝기 바꾸기 시간의 대부분).
TITLE_STYLE = "color: #24292f; font-weight: 600;"
DESC_STYLE = "color: #57606a;"


class SideNav(QWidget):
    currentChanged = Signal(int)
    openChanged = Signal(bool)  # 1.1.3: 사용자가 ☰로 메뉴를 열고 닫음 (설정에 기억)

    def __init__(self, title: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("navColumn")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(STYLE)
        self.setFixedWidth(184)
        self.stack = QStackedWidget()
        self._rows: list[int] = []  # 페이지 번호 → 목록 줄 번호
        self._heads: list[tuple[str, str]] = []  # 페이지 번호 → (이름, 설명)
        # 오른쪽 내용 칸: 맨 위에 지금 페이지 이름과 한 줄 설명
        self.content = QWidget()
        cl = QVBoxLayout(self.content)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        head = QHBoxLayout()
        head.setContentsMargins(10, 8, 10, 6)
        # 1.1.2: 창이 좁으면 왼쪽 메뉴를 접고 이 버튼으로 연다 (윈도우 설정 앱처럼)
        self.menu_btn = QToolButton()
        self.menu_btn.setText("☰")
        self.menu_btn.setAutoRaise(True)
        self.menu_btn.setToolTip("메뉴 열기·닫기")
        self.menu_btn.setAccessibleName("메뉴")
        mf = self.menu_btn.font()
        mf.setPointSizeF(mf.pointSizeF() * 1.4)
        self.menu_btn.setFont(mf)
        self.menu_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.menu_btn.clicked.connect(self._menu_clicked)
        self.compact = False
        self.open = True
        self._extra: list[tuple] = []  # 아래쪽 설정 버튼들 (접었을 때 메뉴에 같이 넣는다)
        head.addWidget(self.menu_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        self.page_title = QLabel("")
        self.page_title.setObjectName("pageTitle")
        self.page_title.setStyleSheet(TITLE_STYLE)
        tf = self.page_title.font()
        tf.setPointSizeF(tf.pointSizeF() * 1.35)
        self.page_title.setFont(tf)
        from bangju.ui import util

        self.page_desc = util.ElidedLabel("", Qt.TextElideMode.ElideRight)  # 1.1.1: 좁으면 끝을 '…'로 (전체는 풍선 도움말)
        self.page_desc.setObjectName("pageDesc")
        self.page_desc.setStyleSheet(DESC_STYLE)
        head.addWidget(self.page_title)
        head.addSpacing(10)
        head.addWidget(self.page_desc, 1, Qt.AlignmentFlag.AlignBottom)
        cl.addLayout(head)
        cl.addWidget(self.stack, 1)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 10)
        lay.setSpacing(2)
        if title:
            t = QLabel(title)
            t.setObjectName("navTitle")
            lay.addWidget(t)
        self.list = QListWidget()
        self.list.setProperty("dragSelect", "no: 화면을 고르는 메뉴")  # util.no_drag_select(self.list, …) 와 같음
        util.no_delete_key(self.list, "왼쪽 메뉴")
        self.list.setObjectName("navList")
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        f = self.list.font()
        f.setPointSizeF(f.pointSizeF() * 1.08)
        self.list.setFont(f)
        self.list.currentRowChanged.connect(self._on_row)
        lay.addWidget(self.list, 1)
        line = QFrame()
        line.setObjectName("navLine")
        line.setFrameShape(QFrame.Shape.HLine)
        lay.addWidget(line)
        self.footer = QVBoxLayout()
        self.footer.setSpacing(1)
        lay.addLayout(self.footer)

    # ---------- 메뉴 만들기 ----------
    def add_section(self, title: str):
        it = QListWidgetItem(title)
        it.setFlags(Qt.ItemFlag.NoItemFlags)
        f = self.list.font()
        f.setPointSizeF(f.pointSizeF() * 0.86)
        f.setBold(True)
        it.setFont(f)
        self.list.addItem(it)

    def add_page(self, widget: QWidget, name: str, tooltip: str = "") -> int:
        index = self.stack.addWidget(widget)
        self._heads.append((name, tooltip))
        if index == 0:
            self._show_head(0)
        it = QListWidgetItem(name)
        it.setData(PAGE_ROLE, index)
        it.setSizeHint(QSize(0, 32))
        if tooltip:
            it.setToolTip(tooltip)
        self.list.addItem(it)
        self._rows.append(self.list.count() - 1)
        return index

    def add_button(self, text: str, slot, tooltip: str = "") -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("navButton")
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        if tooltip:
            b.setToolTip(tooltip)
        b.clicked.connect(slot)
        self.footer.addWidget(b)
        self._extra.append(("button", text.strip(), slot))
        return b

    def add_toggle(self, action: QAction, text: str) -> QCheckBox:
        """켜고 끄는 메뉴(QAction)를 체크 상자로 보여 준다. 둘은 늘 같은 상태."""
        cb = QCheckBox(text)
        cb.setObjectName("navCheck")
        cb.setToolTip(action.toolTip())
        cb.setChecked(action.isChecked())
        action.toggled.connect(cb.setChecked)
        cb.toggled.connect(action.setChecked)
        self.footer.addWidget(cb)
        self._extra.append(("toggle", action, text))
        return cb

    def add_theme_buttons(self, current: str, on_pick) -> None:
        """화면 밝기: 작은 그림 버튼 셋(윈도우 따라가기 ◐ · 밝게 ☀ · 어둡게 ☾)."""
        from bangju.ui import theme

        box = QWidget()
        box.setObjectName("navTheme")
        row = QHBoxLayout(box)
        row.setContentsMargins(16, 2, 8, 0)
        row.setSpacing(2)
        self.theme_group = QButtonGroup(box)
        self.theme_group.setExclusive(True)
        self._theme_buttons: dict[str, QToolButton] = {}
        for key in theme.MODES:
            b = QToolButton()
            b.setCheckable(True)
            b.setAutoRaise(True)
            b.setIconSize(QSize(16, 16))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(f"화면 밝기: {theme.MODE_NAMES[key]}")
            b.setAccessibleName(f"화면 밝기 {theme.MODE_NAMES[key]}")
            b.setChecked(key == current)
            b.clicked.connect(lambda _=False, k=key: on_pick(k))
            self.theme_group.addButton(b)
            self._theme_buttons[key] = b
            row.addWidget(b)
        row.addStretch(1)
        self.footer.addWidget(box)
        self._extra.append(("theme", on_pick))
        self.refresh_theme_icons()

    def refresh_theme_icons(self, current: str | None = None):
        from bangju.ui import theme

        for key, b in getattr(self, "_theme_buttons", {}).items():
            on = (current or theme.mode()) == key
            b.setIcon(theme.mode_icon(key, theme.col("#0550ae" if on else "#57606a")))
            if current is not None:
                b.setChecked(on)

    # ---------- 메뉴 열고 닫기 (1.1.3, Claude 앱처럼) ----------
    # ☰ 버튼은 늘 화면 이름 왼쪽에 있다. 창이 넓으면 ☰가 왼쪽 메뉴 칸을 열고 닫는다.
    # 창이 좁아지면(compact) 메뉴 칸을 닫고, 다시 넓어져도 저절로 열지 않는다 (사용자가 ☰로 연다).
    # 좁을 때 ☰는 같은 내용의 팝업 메뉴를 띄운다.
    def set_open(self, on: bool, notify: bool = True):
        self.open = bool(on)
        self.setVisible(self.open and not self.compact)
        self._tip()
        self.set_menu_mark(getattr(self, "_mark", ""))
        if notify:
            self.openChanged.emit(self.open)

    def set_compact(self, on: bool):
        if on == self.compact:
            return
        self.compact = on
        if on and self.open:
            self.set_open(False)  # 좁아지면 닫는다 (넓어져도 저절로 다시 열지 않게)
        else:
            self.setVisible(self.open and not self.compact)
            self._tip()
            self.set_menu_mark(getattr(self, "_mark", ""))

    def _tip(self):
        if self.compact:
            self.menu_btn.setToolTip("메뉴 (창이 좁아서 목록으로 보여요)")
        else:
            self.menu_btn.setToolTip("왼쪽 메뉴 닫기" if self.open else "왼쪽 메뉴 열기")

    def set_menu_mark(self, mark: str):
        """메뉴 칸이 닫혀 있을 때 ☰ 옆에 하는 중(⏳)·끝남(✓) 표시 (1.1.3)."""
        self._mark = mark
        show = mark if (self.compact or not self.open) else ""
        self.menu_btn.setText("☰" + (f" {show}" if show else ""))

    def _menu_clicked(self):
        if self.compact:
            self._popup_menu()
        else:
            self.set_open(not self.open)

    def build_menu(self, parent=None):
        """왼쪽 메뉴와 같은 내용의 팝업 메뉴 (묶음 이름·화면·설정·켜고 끄기·화면 밝기·정보)."""
        from PySide6.QtWidgets import QMenu

        from bangju.ui import theme

        m = QMenu(parent or self.menu_btn)
        cur = self.currentIndex()
        for row in range(self.list.count()):
            it = self.list.item(row)
            index = it.data(PAGE_ROLE)
            if index is None:
                a = m.addAction(it.text())
                a.setEnabled(False)
                f = a.font()
                f.setBold(True)
                a.setFont(f)
                continue
            a = m.addAction("    " + it.text())
            if index == cur:  # 지금 화면은 굵게 (체크 상자는 켜고 끄는 것에만 쓴다)
                f = a.font()
                f.setBold(True)
                a.setFont(f)
            if it.toolTip():
                a.setToolTip(it.toolTip())
            a.triggered.connect(lambda _=False, i=index: self.setCurrentIndex(i))
        m.addSeparator()
        for entry in self._extra:
            kind = entry[0]
            if kind == "button":
                m.addAction(entry[1], entry[2])
            elif kind == "toggle":
                action, text = entry[1], entry[2]
                a = m.addAction(text)
                a.setCheckable(True)
                a.setChecked(action.isChecked())
                a.setToolTip(action.toolTip())
                a.toggled.connect(action.setChecked)
            elif kind == "theme":
                on_pick = entry[1]
                sub = m.addMenu("화면 밝기")
                for key in theme.MODES:
                    a = sub.addAction(theme.MODE_NAMES[key])
                    a.setCheckable(True)
                    a.setChecked(theme.mode() == key)
                    a.triggered.connect(lambda _=False, k=key: on_pick(k))
        m.setToolTipsVisible(True)
        return m

    def _popup_menu(self):
        m = self.build_menu()
        m.exec(self.menu_btn.mapToGlobal(self.menu_btn.rect().bottomLeft()))
        m.deleteLater()

    # ---------- 끌어다 놓기: 메뉴 이름 위에 놓으면 그 화면으로 ----------
    def enable_drops(self, can, drop):
        """can(페이지 번호, 경로들) → 안내 글 | None, drop(페이지 번호, 경로들)."""
        from PySide6.QtCore import QEvent, QObject, QTimer
        from PySide6.QtWidgets import QFrame, QLabel

        from bangju.ui import dnd, theme

        nav = self
        hint = QLabel()
        hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        hint.hide()
        # 놓을 메뉴 이름을 점선 상자로 표시 (목록 글꼴 스타일이 배경색을 덮어서 따로 그린다)
        mark = QFrame(self.list.viewport())
        mark.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        mark.hide()

        class Filter(QObject):
            def __init__(self):
                super().__init__(nav)
                self.paths: list[str] = []
                self.row = -1

            def _clear(self):
                self.row = -1
                mark.hide()
                hint.hide()

            def _target(self, pos):
                it = nav.list.itemAt(pos)
                if it is None or it.data(PAGE_ROLE) is None:
                    return None, None
                index = it.data(PAGE_ROLE)
                return it, (can(index, self.paths) if self.paths else None)

            def eventFilter(self, obj, ev):
                t = ev.type()
                if t == QEvent.Type.DragEnter:
                    self.paths = dnd.local_paths(ev.mimeData())
                    if not self.paths or not any(can(i, self.paths) for i in range(nav.count())):
                        return False
                    ev.setDropAction(Qt.DropAction.CopyAction)
                    ev.accept()
                    return True
                if t == QEvent.Type.DragMove and self.paths:
                    it, text = self._target(ev.position().toPoint())
                    row = nav.list.row(it) if it is not None else -1
                    if row != self.row:
                        self._clear()
                    if not text:
                        ev.ignore()
                        return True
                    self.row = row
                    r = nav.list.visualItemRect(it)
                    mark.setStyleSheet(theme.css("border:2px dashed #0969da; border-radius:6px;"
                                                 " background: rgba(9,105,218,40);"))
                    mark.setGeometry(r.adjusted(1, 0, -1, 0))
                    mark.raise_()
                    mark.show()
                    win = nav.window()
                    hint.setParent(win)
                    hint.setStyleSheet(theme.css("background:#0969da; color:white; border-radius:6px; padding:5px 9px;"))
                    hint.setText(f"여기에 놓으면 · {text}")
                    hint.adjustSize()
                    pt = nav.list.viewport().mapTo(win, r.topRight())
                    hint.move(pt.x() + 10, pt.y() + (r.height() - hint.height()) // 2)
                    hint.raise_()
                    hint.show()
                    ev.setDropAction(Qt.DropAction.CopyAction)
                    ev.accept()
                    return True
                if t == QEvent.Type.DragLeave:
                    self._clear()
                    return False
                if t == QEvent.Type.Drop and self.paths:
                    it, text = self._target(ev.position().toPoint())
                    self._clear()
                    if not text:
                        ev.ignore()
                        return True
                    ev.setDropAction(Qt.DropAction.CopyAction)
                    ev.accept()
                    index, paths = it.data(PAGE_ROLE), list(self.paths)
                    QTimer.singleShot(0, self, lambda: drop(index, paths))
                    return True
                return False

        f = Filter()
        self.list.setAcceptDrops(True)
        self.list.viewport().setAcceptDrops(True)
        self.list.viewport().installEventFilter(f)
        self._drop_filter = f
        self._drop_hint = hint

    def set_badge(self, index: int, badge: str = "", tooltip: str | None = None):
        """메뉴 이름 뒤에 작은 표시(예: ' ⚠ 2')를 붙이거나 뗀다."""
        if not 0 <= index < len(self._rows):
            return
        it = self.list.item(self._rows[index])
        name = self._heads[index][0]
        it.setText(f"{name}  {badge}" if badge else name)
        if tooltip is not None:
            it.setToolTip(tooltip or self._heads[index][1])

    # ---------- QTabWidget과 같은 이름 ----------
    def count(self) -> int:
        return self.stack.count()

    def tabText(self, index: int) -> str:
        return self._heads[index][0] if 0 <= index < len(self._heads) else ""

    def currentIndex(self) -> int:
        return self.stack.currentIndex()

    def setCurrentIndex(self, index: int):
        if not 0 <= index < len(self._rows):
            return
        if self.list.currentRow() != self._rows[index]:
            self.list.setCurrentRow(self._rows[index])  # → _on_row
        elif self.stack.currentIndex() != index:
            self._on_row(self._rows[index])

    def _on_row(self, row: int):
        it = self.list.item(row)
        if it is None:
            return
        index = it.data(PAGE_ROLE)
        if index is None:
            return
        if self.stack.currentIndex() != index:
            self.stack.setCurrentIndex(index)
            self._show_head(index)
            self.currentChanged.emit(index)

    def _show_head(self, index: int):
        name, desc = self._heads[index]
        self.page_title.setText(name)
        self.page_desc.setText(desc)
