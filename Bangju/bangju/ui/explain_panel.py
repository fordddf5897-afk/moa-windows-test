"""오른쪽 설명 패널: 무엇인지 · 왜 지울 후보인지 · 지우면 · 안전도. 1.1부터 [나란히 비교] 칸."""

from __future__ import annotations

import html
import os
from urllib.parse import quote

from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QImage
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QTabWidget, QTextBrowser, QVBoxLayout, QWidget,
)

from bangju.core import explain, fmt, mediainfo
from bangju.core.dupes import DuplicateGroup
from bangju.core.scanner import FileEntry
from bangju.ui import thumbs, util
from bangju.ui.ai_box import AskAIBox
from bangju.ui.compare_view import CompareView

THUMB = QSize(320, 200)


class _Signals(QObject):
    ready = Signal(int, object)  # 순번, 정보 목록


class _InfoTask(QRunnable):
    """영상 길이·해상도, exe 버전 같은 파일 정보를 뒤에서 읽는다."""

    def __init__(self, token: int, entry: FileEntry, signals: _Signals):
        super().__init__()
        self.token = token
        self.entry = entry
        self.signals = signals

    def run(self):
        try:
            info = mediainfo.probe(self.entry.path, self.entry.kind)
        except Exception:  # noqa: BLE001 - 정보를 못 읽어도 설명은 보여준다
            info = []
        self.signals.ready.emit(self.token, info)


class ExplainPanel(QWidget):
    def __init__(self, quarantine_name: str, thumb_service: thumbs.ThumbnailService, parent=None):
        super().__init__(parent)
        self.quarantine_name = quarantine_name
        self.thumbs = thumb_service
        self.thumbs.ready.connect(self._on_thumb)
        self._thumb_key: str | None = None
        self.setMinimumWidth(200)
        self._token = 0
        self._current: explain.Explanation | None = None
        self._entry: FileEntry | None = None
        self._extra: list[tuple[str, str]] = []
        self._signals = _Signals()
        self._signals.ready.connect(self._on_info)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(2)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        self.heading = QLabel("설명")
        f = self.heading.font()
        f.setPointSizeF(f.pointSizeF() * 1.2)
        f.setBold(True)
        self.heading.setFont(f)
        self.heading.setWordWrap(True)
        lay.addWidget(self.heading)

        self.badge = QLabel()
        self.badge.hide()
        badge_row = QHBoxLayout()
        badge_row.addWidget(self.badge)
        badge_row.addStretch(1)
        lay.addLayout(badge_row)

        # 1.1: [설명] · [나란히 비교] 두 칸. 비교 칸을 보고 있으면 다른 파일을 눌러도 비교 칸 그대로
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        info_page = QWidget()
        il = QVBoxLayout(info_page)
        il.setContentsMargins(0, 4, 0, 0)
        self.thumb = util.ScaledImageLabel(THUMB.height())
        self.thumb.hide()
        il.addWidget(self.thumb)
        self.body = QTextBrowser()
        self.body.setOpenExternalLinks(False)
        il.addWidget(self.body, 1)
        self.tabs.addTab(info_page, "설명")
        cmp_page = QWidget()
        cl = QVBoxLayout(cmp_page)
        cl.setContentsMargins(0, 4, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.compare = CompareView(150)
        scroll.setWidget(self.compare)
        cl.addWidget(scroll, 1)
        big = QPushButton("크게 보기…")
        big.setToolTip("장면을 큰 창에서 나란히 봐요.")
        big.clicked.connect(self._compare_big)
        cl.addWidget(big, 0, Qt.AlignmentFlag.AlignRight)
        self.tabs.addTab(cmp_page, "나란히 비교")
        self.tabs.setTabToolTip(1, "고른 파일과 ★ 남길 파일을 장면·정보까지 나란히 비교해요.")
        self.tabs.currentChanged.connect(self._on_tab)
        # 1.1.3: 본문과 아래(버튼·AI) 사이 경계선을 끌어 높이를 바꾼다
        self._group = None

        lower = QWidget()
        lower_l = QVBoxLayout(lower)
        lower_l.setContentsMargins(0, 0, 0, 0)
        row = util.FlowLayout()
        self.btn_open = QPushButton("파일 열기")
        self.btn_reveal = QPushButton("폴더에서 보기")
        self.btn_web = QPushButton("웹에서 찾기")
        for b in (self.btn_open, self.btn_reveal, self.btn_web):
            b.setEnabled(False)
            row.addWidget(b)
        lower_l.addLayout(row)
        self.btn_open.clicked.connect(lambda: self._entry and util.open_path(self._entry.path))
        self.btn_reveal.clicked.connect(lambda: self._entry and util.reveal(self._entry.path))
        self.btn_web.clicked.connect(self._search_web)
        self.ai = AskAIBox(web=False)
        lower_l.addWidget(self.ai)
        lower_area = util.scrollable(lower)
        lower_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        lower_area.setMinimumHeight(40)
        self.split = util.vsplit(None, "", self.tabs, lower_area, stretch=(1, 0))
        lay.addWidget(self.split, 1)

        self.show_empty()

    def _on_tab(self, i: int):
        if i == 1 and self._entry is not None and self._group is not None:
            self.compare.set_pair(self._entry, self._group)

    def _compare_big(self):
        if self._entry is None or self._group is None:
            return
        from bangju.ui.compare_view import CompareDialog

        dlg = CompareDialog(self._entry, self._group, self.compare._b, self)  # noqa: SLF001
        dlg.exec()

    def show_empty(self, text: str = "왼쪽 목록에서 파일을 누르면 여기에 설명이 나와요."):
        self._token += 1
        self._current = None
        self._entry = None
        self._group = None
        self.compare.empty()
        self.tabs.setTabEnabled(1, False)
        self._thumb_key = None
        self.heading.setText("설명")
        self.badge.hide()
        self.thumb.hide()
        self.body.setHtml(f"<p style='color:#57606a'>{html.escape(text)}</p>")
        for b in (self.btn_open, self.btn_reveal, self.btn_web):
            b.setEnabled(False)
        self.ai.clear()

    def show_file(self, entry: FileEntry, group: DuplicateGroup, is_keeper: bool,
                  risk: explain.RiskAssessment):
        self._token += 1
        self._entry = entry
        self._group = group
        self.tabs.setTabEnabled(1, True)
        if self.tabs.currentIndex() == 1:
            self.compare.set_pair(entry, group)
        self._extra = []
        self._current = explain.explain(entry, group, is_keeper, risk, self.quarantine_name)
        self.heading.setText(entry.name)
        level = risk.level
        self.badge.setText(f"  {explain.RISK_LABEL[level]}  ")
        self.badge.setStyleSheet(
            f"background:{util.RISK_BG[level]}; color:{util.RISK_COLOR[level]};"
            "border-radius:6px; padding:3px 6px; font-weight:bold;"
        )
        self.badge.show()
        self.thumb.hide()
        for b in (self.btn_open, self.btn_reveal, self.btn_web):
            b.setEnabled(True)
        self._render()
        others = [f.path for f in group.files if f.path != entry.path][:5]
        self.ai.set_subject("file", {
            "이름": entry.name, "경로": entry.path, "크기": fmt.size(entry.size), "수정한 날짜": fmt.when(entry.mtime),
            "중복 찾기 결과": ("남길 파일" if is_keeper else "지울 파일") + (" · 완전히 같은 파일" if group.kind == "exact" else " · 비슷한 파일"),
            "같은 그룹의 다른 파일": others,
        }, search=os.path.splitext(entry.name)[0])
        if entry.kind in ("image", "video", "program"):
            self._pool.start(_InfoTask(self._token, entry, self._signals))
        self._thumb_key = thumbs.key_for_file(group, entry) if entry.kind in ("image", "video") else None
        if self._thumb_key:
            if not self._show_thumb_file(self._thumb_key):
                self.thumbs.request(self._thumb_key, entry.path, entry.kind)

    def _show_thumb_file(self, key: str) -> bool:
        f = thumbs.cache_file(key)
        if not f.exists():
            return False
        img = QImage(str(f))
        if img.isNull():
            return False
        self.thumb.set_image(img)
        self.thumb.show()
        return True

    def _on_thumb(self, key: str):
        if key == self._thumb_key:
            self._show_thumb_file(key)

    def _on_info(self, token: int, info):
        if token != self._token or self._current is None:
            return
        self._extra = list(info or [])
        self._render()

    def _render(self):
        ex = self._current
        if not ex:
            return
        rows = ex.what[:2] + self._extra + ex.what[2:]
        table = "".join(
            f"<tr><td style='color:#57606a; padding-right:10px; white-space:nowrap' valign='top'>"
            f"{html.escape(k)}</td><td>{html.escape(v)}</td></tr>"
            for k, v in rows
        )
        reasons = "".join(f"<li>{html.escape(r)}</li>" for r in ex.risk.reasons)
        color = util.RISK_COLOR[ex.risk.level]
        self.body.setHtml(
            f"""
            <h4 style='margin-bottom:4px'>무엇인지</h4>
            <table cellspacing='0' cellpadding='2'>{table}</table>
            <h4 style='margin-bottom:4px'>왜 지울 후보인지</h4>
            <p>{html.escape(ex.why)}</p>
            <h4 style='margin-bottom:4px'>지우면</h4>
            <p>{html.escape(ex.impact)}</p>
            <h4 style='margin-bottom:4px'>안전도: <span style='color:{color}'>{explain.RISK_LABEL[ex.risk.level]}</span></h4>
            <ul style='margin-top:0'>{reasons}</ul>
            """
        )

    def _search_web(self):
        if not self._entry:
            return
        name = os.path.splitext(self._entry.name)[0]
        QDesktopServices.openUrl(QUrl("https://www.google.com/search?q=" + quote(name)))
