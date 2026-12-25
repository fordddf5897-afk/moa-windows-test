"""창 크기에 맞춰 바뀌는 배치 (1.1.2).

- 가운데 화면 + 설명 패널: 넓으면 패널이 오른쪽, 좁으면 아래, 너무 작으면 잠깐 숨긴다.
  예전(1.1.1)에는 창을 좁히면 패널이 가운데 화면 위에 겹쳐 그려졌다 (두 칸의 최소 폭 합이 창보다 커서).
  이제는 두 칸이 들어갈 자리가 있을 때만 나란히 놓으므로 겹치지 않는다.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QSplitter, QWidget

RIGHT, BOTTOM, HIDDEN, NONE = "right", "bottom", "hidden", "none"


class ContentSplit(QSplitter):
    """가운데 화면(content)과 설명 패널(side)을 담는다. 창 크기에 따라 패널 자리를 정한다."""

    modeChanged = Signal(str)

    SIDE_MIN_W = 230  # 오른쪽에 놓을 때 패널 최소 폭
    SIDE_MIN_H = 200  # 아래에 놓을 때 패널 최소 높이
    CONTENT_MIN_H = 240  # 아래에 놓을 때 가운데 화면 최소 높이

    def __init__(self, content: QWidget, side: QWidget, need_fn, parent=None):
        """need_fn(): 지금 화면을 가로 스크롤 없이 보려면 필요한 폭."""
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.addWidget(content)
        self.addWidget(side)
        self.content, self.side = content, side
        self.need_fn = need_fn
        self.setChildrenCollapsible(False)
        self.setHandleWidth(6)
        self.setStretchFactor(0, 1)
        self.setStretchFactor(1, 0)
        self.side_w = 420  # 사용자가 정한 패널 폭 (오른쪽일 때)
        self.side_h = 250  # 사용자가 정한 패널 높이 (아래일 때)
        self.want = True  # 이 화면에 패널이 있고 사용자가 켜 둠
        self.mode = RIGHT
        self.splitterMoved.connect(self._moved)

    # ---------- 바깥에서 ----------
    def set_wanted(self, on: bool):
        self.want = on
        self.relayout()

    def relayout(self):
        self._apply(self.width(), self.height())

    def remember(self, side_w: int | None = None, side_h: int | None = None):
        if side_w:
            self.side_w = max(self.SIDE_MIN_W, int(side_w))
        if side_h:
            self.side_h = max(self.SIDE_MIN_H, int(side_h))

    # ---------- 정하기 ----------
    def _side_min(self) -> tuple[int, int]:
        hint = self.side.minimumSizeHint()
        return max(self.SIDE_MIN_W, hint.width()), max(self.SIDE_MIN_H, hint.height())

    def decide(self, w: int, h: int) -> str:
        if not self.want:
            return NONE
        side_w, side_h = self._side_min()
        need = int(self.need_fn())
        if w >= need + self.handleWidth() + side_w:
            return RIGHT
        content_h = max(self.CONTENT_MIN_H, self.content.minimumSizeHint().height())
        if h >= content_h + self.handleWidth() + side_h:
            return BOTTOM
        return HIDDEN

    def _apply(self, w: int, h: int):
        mode = self.decide(w, h)
        side_w, side_h = self._side_min()
        self.side.setVisible(mode in (RIGHT, BOTTOM))
        if mode == RIGHT:
            if self.orientation() != Qt.Orientation.Horizontal:
                self.setOrientation(Qt.Orientation.Horizontal)
            need = int(self.need_fn())
            avail = max(0, w - self.handleWidth())
            sw = max(side_w, min(self.side_w, avail - need))
            # 가운데 화면이 필요한 폭보다 좁아지게 끌 수 없게 (끌어도 겹치지 않게)
            self.content.setMinimumSize(min(need, max(0, avail - sw)), 0)
            self.setSizes([max(0, avail - sw), sw])
        elif mode == BOTTOM:
            if self.orientation() != Qt.Orientation.Vertical:
                self.setOrientation(Qt.Orientation.Vertical)
            avail = max(0, h - self.handleWidth())
            content_h = max(self.CONTENT_MIN_H, self.content.minimumSizeHint().height())
            sh = max(side_h, min(self.side_h, avail - content_h))
            self.content.setMinimumSize(0, min(content_h, max(0, avail - sh)))
            self.setSizes([max(0, avail - sh), sh])
        else:
            self.content.setMinimumSize(0, 0)
        if mode != self.mode:
            self.mode = mode
            self.modeChanged.emit(mode)

    def _moved(self, *_):
        sizes = self.sizes()
        if len(sizes) < 2 or sizes[1] <= 0:
            return
        if self.mode == RIGHT:
            self.side_w = sizes[1]
        elif self.mode == BOTTOM:
            self.side_h = sizes[1]

    def resizeEvent(self, e):
        self._apply(e.size().width(), e.size().height())
        super().resizeEvent(e)
