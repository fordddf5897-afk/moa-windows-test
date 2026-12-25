"""화면이 멈췄을 때 무엇을 하고 있었는지 남긴다 (1.1.3, `%APPDATA%\\Bangju\\hang.log`).

화면 스레드가 0.5초마다 '살아 있음' 시각을 적고, 작은 감시 스레드가 1초마다 본다.
8초 넘게 안 바뀌면(윈도우가 '응답 없음'을 띄우는 때쯤) 모든 스레드가 지금 어느 코드에 있는지 한 번 적고,
다시 움직이면 몇 초 동안 멈췄는지 적는다. 파일만 쓰고 아무것도 바꾸지 않는다.
"""

from __future__ import annotations

import os
import sys
import threading
import time
import traceback

from PySide6.QtCore import QObject, QTimer

STALL_SECONDS = 8.0
LIMIT = 1024 * 1024


class Watchdog(QObject):
    def __init__(self, log_path: str, version: str = "", stall: float = STALL_SECONDS, parent=None):
        super().__init__(parent)
        self.log_path = log_path
        self.version = version
        self.stall = stall
        self.beat = time.monotonic()
        self.stalled_since: float | None = None
        self.dumps = 0
        self._stop = False
        self.timer = QTimer(self)
        self.timer.setInterval(500)
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        self.main_ident = threading.get_ident()
        self.thread = threading.Thread(target=self._watch, name="bangju-watchdog", daemon=True)
        self.thread.start()

    def stop(self):
        self._stop = True
        self.timer.stop()

    def _tick(self):
        self.beat = time.monotonic()

    def _watch(self):
        while not self._stop:
            time.sleep(1.0)
            gap = time.monotonic() - self.beat
            if gap >= self.stall and self.stalled_since is None:
                self.stalled_since = self.beat
                self._dump(gap)
            elif gap < 2.0 and self.stalled_since is not None:
                took = time.monotonic() - self.stalled_since
                self._write(f"===== {time.strftime('%Y-%m-%d %H:%M:%S')} 다시 움직임: 약 {took:.0f}초 동안 멈췄어요\n")
                self.stalled_since = None

    def _dump(self, gap: float):
        self.dumps += 1
        names = {t.ident: t.name for t in threading.enumerate()}
        lines = [f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} · 방주 {self.version} · "
                 f"화면이 {gap:.0f}초째 멈춤 (멈춘 동안 한 번만 적어요)\n"]
        frames = sys._current_frames()  # noqa: SLF001 - 진단용
        order = sorted(frames, key=lambda i: (i != self.main_ident, names.get(i, "")))
        for ident in order:
            if ident == threading.get_ident():
                continue
            label = "화면 스레드" if ident == self.main_ident else names.get(ident, "스레드")
            lines.append(f"--- {label} ({ident})\n")
            lines.extend(traceback.format_stack(frames[ident])[-30:])
        self._write("".join(lines))

    def _write(self, text: str):
        try:
            if os.path.exists(self.log_path) and os.path.getsize(self.log_path) > LIMIT:
                os.replace(self.log_path, self.log_path[:-4] + ".old.log")
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(text)
        except Exception:  # noqa: BLE001 - 기록 때문에 앱이 멈추면 안 된다
            pass
