"""중복 찾기: 두 파일 나란히 비교 (1.1).

왼쪽 = 고른 파일, 오른쪽 = 비교할 파일(보통 ★ 남길 파일).
 - 사진은 그림 한 장씩, 영상은 10·30·50·70·90% 장면을 한 줄에 둘씩 나란히.
 - 아래 표: 크기·해상도·길이·비트레이트·코덱·소리·날짜·위치. 다른 값은 파란 굵은 글씨.
장면 그림은 thumbs 폴더에 jpg로 저장해서 다음에는 바로 나온다(60일 안 보면 저절로 지움).
"""

from __future__ import annotations

import html
import re

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (
    QComboBox, QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QTextBrowser, QVBoxLayout,
    QWidget,
)

from bangju.core import cachedb, dupjob, mediainfo
from bangju.ui import thumbs, util

POSITIONS = (0.1, 0.3, 0.5, 0.7, 0.9)


def scene_file(path: str, size: int, mtime: float, pos: float, width: int):
    key = thumbs.key_for(f"{path}|{size}|{mtime}|scene|{pos:.2f}|{width}")
    return thumbs.cache_file(key).with_name(f"s-{key}.jpg")


class _Sig(QObject):
    image = Signal(int, str, str)  # 순번, 칸 이름, jpg 경로
    info = Signal(int, str, object)  # 순번, 'a'|'b', 정보 [(항목, 값)]


class _SceneTask(QRunnable):
    def __init__(self, token, cell, entry, pos, duration, width, sig):
        super().__init__()
        self.token, self.cell, self.entry, self.pos, self.duration, self.width, self.sig = (
            token, cell, entry, pos, duration, width, sig)

    def run(self):
        e = self.entry
        try:
            if e.kind == "image":
                key = thumbs.key_for(f"{e.path}|{e.size}|{e.mtime}")
                out = thumbs.cache_file(key)
                ok = thumbs._make_large(e.path, "image", out)  # noqa: SLF001 - 같은 썸네일 규칙을 쓴다
            else:
                out = scene_file(e.path, e.size, e.mtime, self.pos, self.width)
                ok = out.exists() or mediainfo.video_scene_jpg(e.path, self.duration * self.pos, str(out), self.width)
            if ok:
                cachedb.touch_thumb(out)
                self.sig.image.emit(self.token, self.cell, str(out))
        except Exception:  # noqa: BLE001 - 그림 하나 실패는 빈칸으로 둔다
            pass


class _InfoTask(QRunnable):
    def __init__(self, token, side, entry, sig):
        super().__init__()
        self.token, self.side, self.entry, self.sig = token, side, entry, sig

    def run(self):
        try:
            info = mediainfo.probe(self.entry.path, self.entry.kind)
        except Exception:  # noqa: BLE001
            info = []
        self.sig.info.emit(self.token, self.side, info)


class CompareView(QWidget):
    """두 파일 나란히. set_pair(고른 파일, 그룹)로 채운다."""

    def __init__(self, width: int = 150, parent=None):
        super().__init__(parent)
        self.width_px = width
        self._token = 0
        self._group = None
        self._a = None
        self._b = None
        self._info = {"a": [], "b": []}
        self._sig = _Sig()
        self._sig.image.connect(self._on_image)
        self._sig.info.connect(self._on_info)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(2)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.addWidget(QLabel("비교할 파일"))
        self.other = QComboBox()
        self.other.setToolTip("오른쪽에 놓을 파일. 처음에는 ★ 남길 파일이에요.")
        self.other.activated.connect(self._on_other)
        row.addWidget(self.other, 1)
        lay.addLayout(row)
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(6)
        self.grid.setVerticalSpacing(4)
        lay.addWidget(self.grid_host)
        self.table = QTextBrowser()
        self.table.setMinimumHeight(160)
        lay.addWidget(self.table, 1)
        self.cells: dict[str, util.ScaledImageLabel] = {}
        self.empty()

    def empty(self, text: str = "중복 찾기 결과에서 파일을 누르면, 그 파일과 남길 파일을 나란히 보여 줘요."):
        self._token += 1
        self._group = self._a = self._b = None
        self.other.clear()
        self.other.setEnabled(False)
        self._clear_grid()
        self.table.setHtml(f"<p style='color:#57606a'>{html.escape(text)}</p>")

    def _clear_grid(self):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.cells = {}

    def set_pair(self, entry, group, other=None):
        """entry를 왼쪽에. other가 없으면 남길 파일(entry가 남길 파일이면 다음 파일)을 오른쪽에."""
        self._group = group
        self._a = entry
        keeper = group.files[group.keeper]
        if other is None:
            other = keeper if entry.path != keeper.path else next((f for f in group.files if f.path != entry.path), None)
        self._b = other
        self.other.blockSignals(True)
        self.other.clear()
        for f in group.files:
            if f.path == entry.path:
                continue
            star = "★ " if f.path == keeper.path else ""
            self.other.addItem(f"{star}{f.name}  ({f.folder})", f.path)
            if other is not None and f.path == other.path:
                self.other.setCurrentIndex(self.other.count() - 1)
        self.other.setEnabled(self.other.count() > 1)
        self.other.blockSignals(False)
        self._build()

    def _on_other(self, _i):
        path = self.other.currentData()
        f = next((x for x in self._group.files if x.path == path), None) if self._group else None
        if f is not None:
            self._b = f
            self._build()

    def _duration(self, f) -> float:
        feat = self._group.feature(f.path) if self._group else None
        return float(feat.duration) if feat and feat.duration else 0.0

    def _build(self):
        self._token += 1
        tok = self._token
        self._clear_grid()
        self._info = {"a": [], "b": []}
        a, b = self._a, self._b
        if a is None or b is None:
            self.table.setHtml("")
            return
        keeper = self._group.files[self._group.keeper].path
        for col, f, who in ((1, a, "이 파일"), (2, b, "비교할 파일")):
            star = "★ " if f.path == keeper else ""
            lab = QLabel(f"<b>{html.escape(star + who)}</b><br><span style='color:#57606a'>{html.escape(f.name)}</span>")
            lab.setWordWrap(True)
            lab.setToolTip(f.path)
            self.grid.addWidget(lab, 0, col)
        rows = [None] if a.kind == "image" else list(POSITIONS) if a.kind == "video" else []  # 소리 파일은 표만
        h = int(self.width_px * 0.66)
        for r, pos in enumerate(rows, start=1):
            if pos is not None:
                t = QLabel(f"{int(pos * 100)}%")
                t.setStyleSheet("color:#57606a")
                self.grid.addWidget(t, r, 0, Qt.AlignmentFlag.AlignTop)
            for col, f, side in ((1, a, "a"), (2, b, "b")):
                cell = util.ScaledImageLabel(h if a.kind == "video" else self.width_px)
                cell.setMinimumWidth(60)
                name = f"{side}{r}"
                self.cells[name] = cell
                self.grid.addWidget(cell, r, col)
                if f.kind in ("image", "video"):
                    self._pool.start(_SceneTask(tok, name, f, pos or 0.0, self._duration(f), self.width_px * 2, self._sig))
        self.grid.setColumnStretch(1, 1)
        self.grid.setColumnStretch(2, 1)
        for side, f in (("a", a), ("b", b)):
            if f.kind in ("image", "video", "audio"):
                self._pool.start(_InfoTask(tok, side, f, self._sig))
        self._render()

    def _on_image(self, tok: int, cell: str, path: str):
        if tok != self._token or cell not in self.cells:
            return
        img = QImage(path)
        if not img.isNull():
            self.cells[cell].set_image(img)

    def _on_info(self, tok: int, side: str, info):
        if tok != self._token:
            return
        self._info[side] = list(info or [])
        self._render()

    def _render(self):
        a, b, g = self._a, self._b, self._group
        if a is None or b is None or g is None:
            return
        blue = "#0969da"
        out = []
        for k, va, vb, diff in dupjob.compare_rows(g, a, b, self._info["a"], self._info["b"]):  # 1.19.1: 모아와 같은 표
            style = f"color:{blue}; font-weight:bold" if diff else ""
            out.append(f"<tr><td style='color:#57606a; padding-right:8px; white-space:nowrap' valign='top'>{html.escape(k)}</td>"
                       f"<td style='{style}; padding-right:8px'>{html.escape(va)}</td><td style='{style}'>{html.escape(vb)}</td></tr>")
        same = "".join(f"<p>{re.sub(r'^(남길 파일과 유사도: )(.+)$', r'\1<b>\2</b>', html.escape(t))}</p>"
                       for t in dupjob.compare_lines(g, a, b))
        self.table.setHtml(
            f"{same}<table cellspacing='0' cellpadding='2'><tr><td></td><td><b>이 파일</b></td><td><b>비교할 파일</b></td></tr>"
            + "".join(out) + "</table>"
            "<p style='color:#57606a'>파란 굵은 글씨는 두 파일이 다른 곳이에요.</p>")


class CompareDialog(QDialog):
    """[크게 보기]: 장면을 크게 나란히."""

    def __init__(self, entry, group, other=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("나란히 비교")
        self.resize(900, 820)
        lay = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.view = CompareView(320)
        scroll.setWidget(self.view)
        lay.addWidget(scroll, 1)
        row = QHBoxLayout()
        b_open_a = QPushButton("이 파일 열기")
        b_open_a.clicked.connect(lambda: self.view._a and util.open_path(self.view._a.path))  # noqa: SLF001
        b_open_b = QPushButton("비교할 파일 열기")
        b_open_b.clicked.connect(lambda: self.view._b and util.open_path(self.view._b.path))  # noqa: SLF001
        close = QPushButton("닫기")
        close.clicked.connect(self.accept)
        row.addWidget(b_open_a)
        row.addWidget(b_open_b)
        row.addStretch(1)
        row.addWidget(close)
        lay.addLayout(row)
        self.view.set_pair(entry, group, other)
