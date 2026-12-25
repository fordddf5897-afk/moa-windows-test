"""종류별 색과 막대 그리기 (용량 보기)."""

from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QStyledItemDelegate, QWidget

from bangju.core.usage import KIND_LABEL, KINDS
from bangju.ui import theme

KIND_COLOR = {
    "video": "#d1495b",
    "image": "#2e9e6a",
    "audio": "#e0a030",
    "archive": "#7a5cc7",
    "document": "#3b82c4",
    "program": "#6e7781",
    "game": "#e07b39",
    "other": "#b0b7bf",
}

ROLE_FRAC = Qt.ItemDataRole.UserRole + 1
ROLE_KINDS = Qt.ItemDataRole.UserRole + 2


def ordered(kinds: dict[str, list[int]]) -> list[tuple[str, int, int]]:
    """(종류, 용량, 개수)를 큰 순서로."""
    rows = [(k, v[0], v[1]) for k, v in kinds.items() if v[0] > 0 or v[1] > 0]
    rows.sort(key=lambda r: (-r[1], KINDS.index(r[0]) if r[0] in KINDS else 99))
    return rows


def label(kind: str) -> str:
    return KIND_LABEL.get(kind, "기타")


def swatch(kind: str, size: int = 12) -> QIcon:
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(KIND_COLOR.get(kind, "#b0b7bf")))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(0, 0, size, size, 3, 3)
    p.end()
    return QIcon(pix)


def paint_segments(painter: QPainter, rect: QRect, parts: list[tuple[str, int]]):
    total = sum(b for _k, b in parts)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(rect), 3, 3)
    painter.setClipPath(path)
    painter.fillRect(rect, theme.qcol("#eaeef2"))
    if total > 0:
        x = float(rect.left())
        for kind, b in parts:
            w = rect.width() * b / total
            painter.fillRect(QRectF(x, rect.top(), w + 0.5, rect.height()), QColor(KIND_COLOR.get(kind, "#b0b7bf")))
            x += w
    painter.restore()


class KindBar(QWidget):
    """종류별 구성 막대."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.parts: list[tuple[str, int]] = []
        self.setMinimumHeight(16)
        self.setMaximumHeight(16)

    def set_parts(self, parts: list[tuple[str, int]]):
        self.parts = parts
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        paint_segments(p, self.rect().adjusted(0, 1, -1, -1), self.parts)
        p.end()


class FracDelegate(QStyledItemDelegate):
    """위 폴더 대비 비율: 막대 + 퍼센트."""

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        frac = index.data(ROLE_FRAC)
        if frac is None:
            return
        r = option.rect
        bar = QRect(r.left() + 4, r.top() + r.height() // 2 - 4, max(0, r.width() - 56), 8)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(theme.qcol("#eaeef2"))
        painter.drawRoundedRect(bar, 3, 3)
        if frac > 0:
            filled = QRect(bar.left(), bar.top(), max(2, int(bar.width() * min(frac, 1.0))), bar.height())
            painter.setBrush(QColor("#0969da"))
            painter.drawRoundedRect(filled, 3, 3)
        painter.setPen(option.palette.color(option.palette.ColorRole.Text))
        painter.drawText(r.adjusted(0, 0, -4, 0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                         f"{frac * 100:.1f}%")
        painter.restore()


class KindsDelegate(QStyledItemDelegate):
    """줄마다 종류 구성 막대."""

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        parts = index.data(ROLE_KINDS)
        if not parts:
            return
        r = option.rect
        paint_segments(painter, QRect(r.left() + 4, r.top() + r.height() // 2 - 5, r.width() - 8, 10), parts)
