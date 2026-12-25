"""오른쪽 패널의 "AI에게 묻기" 칸.

정보(이름·경로·크기·날짜 등)만 보내고, 파일 내용은 보내지 않는다. 받은 답은 저장해 두고 다시 묻지 않는다.
"""

from __future__ import annotations

from urllib.parse import quote

from PySide6.QtCore import QObject, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget

from bangju.core import ai
from bangju.paths import app_data_dir
from bangju.settings import Settings
from bangju.ui import util


class AIService(QObject):
    """설정과 답 캐시를 모든 패널이 같이 쓴다."""

    openSettings = Signal()

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.s = settings
        self._cache: ai.AnswerCache | None = None
        self.transport = None  # 테스트용

    @property
    def ready(self) -> bool:
        return bool(self.s.ai_enabled and self.s.ai_key)

    def cache(self) -> ai.AnswerCache:
        if self._cache is None:
            self._cache = ai.AnswerCache(str(app_data_dir() / "ai_cache.db"))
        return self._cache

    def cached(self, kind: str, info: dict) -> str | None:
        if not self.ready:
            return None
        return self.cache().get(self.s.ai_model or ai.DEFAULT_MODEL, ai.build_prompt(kind, info))

    def ask(self, kind: str, info: dict, refresh: bool = False) -> ai.Answer:
        return ai.ask(ai.unprotect(self.s.ai_key), self.s.ai_model, kind, info, self.cache(),
                      transport=self.transport, refresh=refresh)

    def close(self):
        if self._cache:
            self._cache.close()
            self._cache = None


class _AskThread(QThread):
    done = Signal(int, object)
    failed = Signal(int, str)

    def __init__(self, service: AIService, token: int, kind: str, info: dict, refresh: bool):
        super().__init__()
        self.service, self.token, self.kind, self.info, self.refresh = service, token, kind, info, refresh

    def run(self):
        try:
            self.done.emit(self.token, self.service.ask(self.kind, self.info, self.refresh))
        except ai.AIError as e:
            self.failed.emit(self.token, str(e))
        except Exception as e:  # noqa: BLE001 - 네트워크 라이브러리의 예상 못 한 오류도 화면에 알린다
            self.failed.emit(self.token, f"AI에게 묻지 못했어요 ({e})")


class AskAIBox(QWidget):
    def __init__(self, service: AIService | None = None, web: bool = True, parent=None):
        super().__init__(parent)
        self.service = service
        self._kind = ""
        self._info: dict = {}
        self._search = ""
        self._token = 0
        self._threads: list[_AskThread] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 0)
        row = util.FlowLayout()
        self.btn_ask = QPushButton("AI에게 묻기")
        self.btn_ask.setToolTip("이름·경로·크기·날짜 같은 정보만 보내요. 파일 내용은 보내지 않아요.")
        self.btn_ask.clicked.connect(lambda: self.ask())
        row.addWidget(self.btn_ask)
        self.btn_again = QPushButton("다시 묻기")
        self.btn_again.clicked.connect(lambda: self.ask(refresh=True))
        self.btn_again.hide()
        row.addWidget(self.btn_again)
        self.btn_web = QPushButton("웹에서 찾기")
        self.btn_web.clicked.connect(self._web)
        if not web:  # 1.11.0: setVisible(True)를 부르면 아직 자리를 못 잡은 버튼이 작은 창으로 잠깐 떴다
            self.btn_web.hide()
        row.addWidget(self.btn_web)
        lay.addLayout(row)
        self.answer = QLabel()
        self.answer.setWordWrap(True)
        self.answer.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.answer.setStyleSheet("background:#f6f8fa; border:1px solid #d0d7de; border-radius:6px; padding:6px;")
        self.answer.hide()
        lay.addWidget(self.answer)
        self.clear()

    def _fit(self):
        """1.1.3: 패널 안 경계선 칸에 들어 있으면 답이 다 보이게 칸을 넓힌다 (나머지는 끌어서 조절)."""
        from PySide6.QtCore import QTimer

        from bangju.ui import util

        QTimer.singleShot(0, self, lambda: util.fit_in_splitter(self))

    def set_service(self, service: AIService):
        self.service = service

    def clear(self):
        self._token += 1
        self._kind, self._info, self._search = "", {}, ""
        self.answer.hide()
        self.btn_again.hide()
        self.btn_ask.setEnabled(False)
        self.btn_web.setEnabled(False)

    def set_subject(self, kind: str, info: dict, search: str = ""):
        self._token += 1
        self._kind, self._info, self._search = kind, dict(info), search
        self.btn_ask.setEnabled(True)
        self.btn_web.setEnabled(bool(search))
        self.btn_again.hide()
        self.answer.hide()
        hit = self.service.cached(kind, self._info) if self.service else None
        if hit:
            self._show(hit, "저장해 둔 AI 설명")

    def _show(self, text: str, label: str):
        self.answer.setText(f"{label}\n\n{text}")
        self.answer.show()
        self._fit()
        self.btn_again.setVisible(label != "물어보는 중…")

    def ask(self, refresh: bool = False):
        if not self._kind or not self.service:
            return
        if not self.service.ready:
            ans = QMessageBox.question(
                self, "AI 설명",
                "AI 설명이 꺼져 있어요.\n\n설정에서 켜고 Claude API 키를 넣으면 쓸 수 있어요. "
                "이름·경로·크기 같은 정보만 보내고, 쓴 만큼 API 요금이 나와요.\n\n설정을 열까요?")
            if ans == QMessageBox.StandardButton.Yes:
                self.service.openSettings.emit()
            return
        self._token += 1
        self._show("", "물어보는 중…")
        self.btn_ask.setEnabled(False)
        t = _AskThread(self.service, self._token, self._kind, self._info, refresh)
        t.done.connect(self._on_done)
        t.failed.connect(self._on_failed)
        t.finished.connect(lambda: self._threads.remove(t) if t in self._threads else None)
        self._threads.append(t)
        t.start()

    def _on_done(self, token: int, answer: ai.Answer):
        if token != self._token:
            return
        self.btn_ask.setEnabled(True)
        self._show(answer.text, "저장해 둔 AI 설명" if answer.cached else f"AI 설명 ({answer.model})")

    def _on_failed(self, token: int, msg: str):
        if token != self._token:
            return
        self.btn_ask.setEnabled(True)
        self.answer.setText(msg)
        self.answer.show()
        self._fit()
        self.btn_again.hide()

    def _web(self):
        if self._search:
            QDesktopServices.openUrl(QUrl("https://www.google.com/search?q=" + quote(self._search)))

    def wait(self, ms: int = 2000):
        for t in list(self._threads):
            t.wait(ms)
