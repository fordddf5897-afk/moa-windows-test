"""1.3.0: 계산대 — 누가 주문하든(방주 창, 모아, 나중에 AI 비서, 시험기) 같은 주문서로 받아 주방(core)에 넘긴다.

주문서 모양은 프로젝트 문서 '전체 계획/연결 규칙.md' (v1).

- counter.py: 파이프로 주문 받기·답·진동벨(알림). 옛 한 줄 명령(ping·show·settings·open)도 그대로 받는다.
- jobs.py: 일 관리 한 벌 — 시작·진행·중지·결과. 같은 묶음(group)의 긴 일은 하나씩.
- menu/: 분야별 메뉴 등록 (파일 하나에 분야 하나). hello 메뉴판은 이 등록에서 저절로 만든다.

계산대는 요리하지 않는다: 메뉴 함수는 core를 부르는 얇은 겉면만. 화면 부품(QtWidgets)도 여기서 부르지 않는다
— 창이 필요한 일(show 등)은 counter가 방주 창(MainWindow)에 맡긴다.
"""

from __future__ import annotations

PROTOCOL = 1  # 주문서 모양 번호. 뜻이 바뀔 때만 올린다 (필드를 더하는 것은 그대로)
PAGE_SIZE = 500  # 결과 목록(items)이 이보다 길면 나눠 받는다 (job.page)
RESULT_KEEP_SECONDS = 30 * 60  # 나눠 받을 결과를 들고 있는 시간
PROGRESS_EVERY = 0.2  # 진행 알림은 이 간격(초)보다 자주 보내지 않는다


class MenuError(Exception):
    """손님에게 그대로 보여 줄 수 있는 실패 (code는 연결 규칙 3장의 이름, message는 한국어)."""

    def __init__(self, code: str, message: str, reason: str = ""):
        super().__init__(message)
        self.code = code
        self.message = message
        self.reason = reason  # 1.5.0: 손님이 다음 할 일을 고르게 붙이는 짧은 까닭 (예: exists·no_7zip) — 없으면 안 보냄

    def as_dict(self) -> dict:
        d = {"code": self.code, "message": self.message}
        if self.reason:
            d["reason"] = self.reason
        return d


def eul(word: str) -> str:
    """받침에 맞는 '을/를' (화면 말 규칙: 받침에 맞는 조사)."""
    ch = word.strip()[-1:] if word.strip() else ""
    code = ord(ch) - 0xAC00 if ch else -1
    if 0 <= code < 11172:
        return word + ("을" if code % 28 else "를")
    return word + "을(를)"
