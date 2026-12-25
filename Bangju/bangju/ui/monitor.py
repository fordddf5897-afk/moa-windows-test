"""PC 상태를 몇 초마다 재는 스레드 (0.13). 본 창의 [작업 관리]와 트레이의 'PC 상태 알림'이 같이 쓴다."""

from __future__ import annotations

import time

from PySide6.QtCore import QThread, Signal

from bangju.core import health, tasks


class MonitorThread(QThread):
    """몇 초마다 한 번 재고 경고를 만든다. 화면을 보고 있을 때만 자주(3초), 아니면 15초."""
    # 우선순위를 낮게 두고 돌린다: start(QThread.Priority.LowPriority)

    sampled = Signal(object, object)  # health.Snapshot, list[health.Alert]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.interval = 15.0
        self.details = False
        self._stop = False
        self._poke = False

    def set_fast(self, on: bool):
        self.interval = 3.0 if on else 15.0
        self.details = on
        if on:
            self._poke = True

    def poke(self):
        self._poke = True

    def stop(self):
        self._stop = True
        self.wait(3000)

    def run(self):
        sampler = tasks.Sampler()
        checker = health.Checker()
        last = 0.0
        while not self._stop:
            if self._poke or time.monotonic() - last >= self.interval:
                self._poke = False
                last = time.monotonic()
                try:
                    snap = health.take(sampler, self.details)
                    alerts = checker.check(snap)
                    self.sampled.emit(snap, alerts)
                except Exception:  # noqa: BLE001 - 한 번 실패해도 다음에 다시
                    pass
            self.msleep(200)
