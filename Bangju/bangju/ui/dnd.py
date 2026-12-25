"""끌어다 놓기 (0.12).

- install(대상, 받을지, 놓았을 때): 파일·폴더를 끌고 대상 위로 오면 '여기에 놓으면 …' 안내를 덮어 보여 주고,
  놓으면 경로 목록을 넘긴다. 받을지(paths)가 안내 글(str)을 돌려주면 받고, None이면 안 받는다
  (그러면 부모 쪽, 끝내는 창 전체의 '어디로 보낼까요?'가 받는다).
- 탐색기에서 끌어온 파일은 늘 '복사'로 받는다: 원래 파일은 그대로 있고(이동으로 받으면 탐색기가 원본을 지울
  수 있다), 방주는 경로만 쓴다.
- FileDragTree: 목록의 파일을 탐색기·다른 프로그램으로 끌어낼 수 있다(복사로만).
"""

from __future__ import annotations

import os
from collections.abc import Callable

from PySide6.QtCore import QEvent, QMimeData, QObject, QPoint, QRect, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDrag, QFont, QPainter, QPen
from PySide6.QtWidgets import QAbstractScrollArea, QTreeWidget, QWidget

from bangju.ui import theme

Accept = Callable[[list[str]], "str | None"]
Drop = Callable[[list[str]], None]


def local_paths(mime) -> list[str]:
    """끌어온 것 중 이 PC의 파일·폴더 경로만."""
    if mime is None or not mime.hasUrls():
        return []
    out = []
    for u in mime.urls():
        p = u.toLocalFile()
        if p:
            out.append(os.path.normpath(p))
    return out


def dirs(paths: list[str]) -> list[str]:
    return [p for p in paths if os.path.isdir(p)]


def files(paths: list[str]) -> list[str]:
    return [p for p in paths if os.path.isfile(p)]


def short(p: str) -> str:
    """안내에 쓸 짧은 이름: 'D:\\사진\\제주' → '제주', 'D:\\' → 'D:'."""
    name = os.path.basename(p.rstrip("\\/"))
    return name or p.rstrip("\\/")


class DropHint(QWidget):
    """끌고 오는 동안 대상 위에 덮는 안내 (마우스·끌기는 그대로 통과)."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.text = ""
        self.hide()

    def show_text(self, text: str, area: QRect | None = None):
        self.text = text
        self.setGeometry(area or self.parentWidget().rect())
        self.raise_()
        self.show()
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        blue = QColor(theme.col("#0969da"))
        fill = QColor(blue)
        fill.setAlpha(28)
        r = self.rect().adjusted(3, 3, -3, -3)
        p.setBrush(fill)
        pen = QPen(blue, 2, Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.drawRoundedRect(r, 8, 8)
        # 가운데 안내 상자
        f = QFont(self.font())
        f.setPointSizeF(f.pointSizeF() * 1.1)
        f.setBold(True)
        p.setFont(f)
        lines = ["여기에 놓으면", self.text]
        fm = p.fontMetrics()
        w = min(r.width() - 24, max(fm.horizontalAdvance(x) for x in lines) + 36)
        h = fm.height() * len(lines) + 24
        box = QRect(0, 0, max(120, w), h)
        box.moveCenter(r.center())
        bg = self.palette().color(self.palette().ColorRole.Window)
        bg.setAlpha(235)
        p.setPen(QPen(blue, 1.5))
        p.setBrush(bg)
        p.drawRoundedRect(box, 8, 8)
        p.setPen(QColor(theme.col("#57606a")))
        top = box.adjusted(12, 10, -12, -10)
        p.drawText(QRect(top.left(), top.top(), top.width(), fm.height()), Qt.AlignmentFlag.AlignCenter, lines[0])
        p.setPen(blue)
        p.drawText(QRect(top.left(), top.top() + fm.height(), top.width(), fm.height()),
                   Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextSingleLine,
                   fm.elidedText(lines[1], Qt.TextElideMode.ElideMiddle, top.width()))
        p.end()


class _DropFilter(QObject):
    def __init__(self, target: QWidget, accept: Accept, on_drop: Drop, fallback=None):
        super().__init__(target)
        self.target = target
        self.accept = accept
        self.on_drop = on_drop
        self.fallback = fallback  # (받을지, 놓았을 때): 이 화면이 안 받으면 대신 (예: '어디로 보낼까요?')
        self.hint = DropHint(target)
        self._paths: list[str] = []
        self._active = False
        self._drop = on_drop

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.Type.DragEnter:
            paths = local_paths(ev.mimeData())
            text = None
            self._drop = self.on_drop
            if paths:
                try:
                    text = self.accept(paths)
                    if not text and self.fallback:
                        text = self.fallback[0](paths)
                        self._drop = self.fallback[1]
                except Exception:  # noqa: BLE001 - 안내를 못 만들면 그냥 안 받는다
                    text = None
            if not text:
                self._active = False
                return False
            self._paths, self._active = paths, True
            ev.setDropAction(Qt.DropAction.CopyAction)
            ev.accept()
            self.hint.show_text(text)
            return True
        if t == QEvent.Type.DragMove and self._active:
            ev.setDropAction(Qt.DropAction.CopyAction)
            ev.accept()
            return True
        if t == QEvent.Type.DragLeave and self._active:
            self._active = False
            self.hint.hide()
            return False
        if t == QEvent.Type.Drop and self._active:
            self._active = False
            self.hint.hide()
            ev.setDropAction(Qt.DropAction.CopyAction)
            ev.accept()
            paths, fn = list(self._paths), self._drop
            # 탐색기가 끌기를 끝낸 뒤에 일을 한다(대화상자를 띄워도 탐색기가 멈추지 않게)
            QTimer.singleShot(0, self, lambda: fn(paths))
            return True
        return False


def install(target: QWidget, accept: Accept, on_drop: Drop, fallback=None,
            claim_text_fields: bool = False) -> _DropFilter:
    """대상 위젯이 파일·폴더 끌어다 놓기를 받게 한다 (안내 포함).

    claim_text_fields: 화면 안의 글 칸(검색 칸 등)이 끌기를 가로채지 않게 해서 화면 어디에 놓아도 되게 한다.
    """
    f = _DropFilter(target, accept, on_drop, fallback)
    if claim_text_fields:
        from PySide6.QtWidgets import QLineEdit, QPlainTextEdit, QTextEdit

        for w in target.findChildren(QLineEdit) + target.findChildren(QTextEdit) + target.findChildren(QPlainTextEdit):
            if not hasattr(w, "_bangju_drop"):
                w.setAcceptDrops(False)
    target.setAcceptDrops(True)
    target.installEventFilter(f)
    if isinstance(target, QAbstractScrollArea):
        target.viewport().setAcceptDrops(True)
        target.viewport().installEventFilter(f)
    target._bangju_drop = f  # 붙잡아 둔다
    return f


class FileDragTree(QTreeWidget):
    """고른 줄의 파일을 탐색기·다른 프로그램으로 끌어낼 수 있는 목록 (복사로만: 원본은 그대로)."""

    def __init__(self, path_role, parent=None):
        super().__init__(parent)
        self._path_role = path_role
        self.setDragEnabled(True)
        self.setDragDropMode(QTreeWidget.DragDropMode.DragOnly)

    def drag_mime(self) -> QMimeData | None:
        paths = []
        for it in self.selectedItems():
            p = it.data(0, self._path_role)
            if p and os.path.exists(p):
                paths.append(p)
        if not paths:
            return None
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(p) for p in paths])
        return md

    def mousePressEvent(self, ev):
        """1.11.0: 탐색기처럼 — 이미 고른 줄이나 이름 글자를 끌면 파일 끌어내기, 다른 곳을 끌면 여러 줄 고르기."""
        it = self.itemAt(ev.position().toPoint())
        self.setDragEnabled(it is not None and (it.isSelected() or self._on_name(it, ev.position().toPoint())))
        super().mousePressEvent(ev)

    def _on_name(self, it, pos) -> bool:
        r = self.visualRect(self.indexFromItem(it, 0))
        icon = 0 if it.icon(0).isNull() else self.iconSize().width() if self.iconSize().isValid() else 20
        w = icon + self.fontMetrics().horizontalAdvance(it.text(0)) + 14
        return r.left() <= pos.x() <= min(r.right(), r.left() + w)

    def startDrag(self, _actions):
        md = self.drag_mime()
        if md is None:
            return
        drag = QDrag(self)
        drag.setMimeData(md)
        drag.setHotSpot(QPoint(-8, -8))
        drag.exec(Qt.DropAction.CopyAction, Qt.DropAction.CopyAction)
