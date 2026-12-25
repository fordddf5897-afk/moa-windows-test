"""1.5.0: 방주가 직접 띄우는 확인 창 — 계산대 주문(모아·나중에 AI 비서) 중 되돌릴 수 없는 일(영구 삭제, 1.9.0부터 프로그램 제거도)을 사람에게 묻는다.

- 누가 주문하든, confirmed 를 붙였든 이 창은 꼭 뜬다. 기본 버튼·Esc·창 닫기 = [취소].
- 다른 창을 막지 않는다(모달 아님). 맨 위에 뜨고, 기다리는 시간이 지나면 [취소]로 닫힌다.
- 손님(모아)이 앞 창 허락(AllowSetForegroundWindow)을 주고 주문하므로 윈도우에서도 앞으로 나온다.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QCheckBox, QMessageBox

from bangju.ui import util

_open: set = set()  # 떠 있는 확인 창 (파이썬이 치우지 않게 붙잡아 둔다)


def ask(req: dict, done, timeout: float) -> QMessageBox:
    box = QMessageBox(QMessageBox.Icon.Warning, req.get("title") or "방주", req.get("text") or "")
    box.setObjectName("bangju-person-ask")
    box.setTextFormat(Qt.TextFormat.PlainText)  # 1.9.0: 프로그램 이름은 남이 적은 글이라 꾸밈(HTML)으로 읽지 않는다
    yes = box.addButton(req.get("yes") or "예", QMessageBox.ButtonRole.DestructiveRole)
    no = box.addButton(req.get("no") or "취소", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(no)
    box.setEscapeButton(no)
    util.mark_clicks(yes)
    chk = None
    if isinstance(req.get("check"), dict):  # 1.9.0: 체크 칸 하나 (예: 조용히 제거하기)
        chk = QCheckBox(str(req["check"].get("text") or ""))
        chk.setChecked(bool(req["check"].get("on")))
        chk.setToolTip(str(req["check"].get("tip") or ""))
        box.setCheckBox(chk)
    box.setWindowModality(Qt.WindowModality.NonModal)
    box.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
    box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
    timer = QTimer(box)
    timer.setSingleShot(True)
    timer.timeout.connect(box.reject)

    def finished(_code: int) -> None:
        timer.stop()
        _open.discard(box)
        go = util.clicked_is(box, yes)
        if chk is None:
            done(go)
        else:
            done(go, chk.isChecked())

    box.finished.connect(finished)
    _open.add(box)
    timer.start(int(max(timeout, 1) * 1000))
    box.show()
    try:  # 보이게 한 뒤에는 버튼을 만지지 않는다 (기본 버튼이 이미 [취소])
        box.raise_()
        box.activateWindow()
    except RuntimeError:
        pass
    return box


def open_boxes() -> list[QMessageBox]:
    """시험용: 지금 떠 있는 확인 창."""
    return list(_open)
