"""1.3.0: 일 관리 한 벌 (푸드코트의 주문 관리).

주문 하나 = Job. 메뉴 함수(주방)는 다른 스레드에서 돌고, 진행·결과는 화면 스레드로 넘어와서
- 긴 일(long): 진동벨 event 로 나간다 (job.progress · job.done · job.failed)
- 짧은 일: 주문한 손님에게 답으로 바로 간다
같은 group 의 긴 일이 이미 돌고 있으면 새로 시작하지 않는다(busy).

스레드 규칙: 주방 함수는 다른 스레드, 계산대·파이프는 화면 스레드에서만 만진다.
그래서 _Runner 의 신호는 JobManager(화면 스레드의 QObject) 메서드에 QueuedConnection 으로만 잇는다.
"""

from __future__ import annotations

import itertools
import threading
import time
from datetime import datetime
from typing import Callable

from PySide6.QtCore import QObject, Qt, QThread, Signal

from bangju.engine import PAGE_SIZE, PROGRESS_EVERY, RESULT_KEEP_SECONDS, MenuError, eul


class Cancelled(Exception):
    """메뉴 함수가 중지 요청을 받고 멈췄다."""


def _is_cancel(e: BaseException) -> bool:
    if isinstance(e, Cancelled):
        return True
    try:
        from bangju.core.scanner import Cancelled as ScanCancelled

        return isinstance(e, ScanCancelled)
    except Exception:  # noqa: BLE001
        return False


class Job:
    """메뉴 함수에 넘기는 ctx 도 이것 (progress · cancelled · check · counter)."""

    def __init__(self, jid: str, item, args: dict, counter=None, quiet: bool = False):
        self.id = jid
        self.item = item
        self.args = args
        self.counter = counter
        self.quiet = quiet  # 짧은 일: 진행 알림을 밖으로 보내지 않는다
        self.started = time.time()
        self.done = 0
        self.total = 0
        self.text = ""
        self.phase = ""  # 1.9.0: 일의 단계 (예: 프로그램 제거의 ask·run·left) — 손님이 버튼을 고르게
        self._cancel = threading.Event()
        self._last = 0.0
        self.runner: _Runner | None = None

    @property
    def cmd(self) -> str:
        return self.item.cmd

    # ---- 주방(다른 스레드)에서 부르는 것 ----
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def check(self) -> None:
        if self._cancel.is_set():
            raise Cancelled()

    def progress(self, done: int = 0, total: int = 0, text: str = "", phase: str | None = None) -> None:
        """phase 를 주면(단계가 바뀔 때) 간격과 상관없이 꼭 알린다 — 드문드문 오는 안내 글이 빠지지 않게."""
        self.done, self.total, self.text = int(done or 0), int(total or 0), str(text or "")
        if phase is not None:
            self.phase = phase
        if self.quiet or self.runner is None:
            return
        now = time.monotonic()
        if phase is not None or now - self._last >= PROGRESS_EVERY or (self.total and self.done >= self.total):
            self._last = now
            self.runner.progressed.emit(self.info())

    # ---- 화면 스레드 ----
    def cancel(self) -> None:
        self._cancel.set()

    def info(self) -> dict:
        d = {"job": self.id, "cmd": self.cmd, "title": self.item.title, "done": self.done, "total": self.total,
             "text": self.text, "started": datetime.fromtimestamp(self.started).isoformat(timespec="seconds")}
        if self.phase:
            d["phase"] = self.phase
        if self.item.about:
            d["about"] = self.args.get(self.item.about)  # 1.10.0
        return d


class _Runner(QThread):
    progressed = Signal(object)  # info dict
    ok = Signal(str, object)  # job id, 결과
    err = Signal(str, object)  # job id, {"code", "message"}

    def __init__(self, job: Job):
        super().__init__()
        self.job = job

    def run(self):
        job = self.job
        try:
            result = job.item.func(job.args, job)
            if job.cancelled() and not job.quiet:
                self.err.emit(job.id, {"code": "cancelled", "message": "중지했어요."})
            else:
                self.ok.emit(job.id, result)
        except MenuError as e:
            self.err.emit(job.id, e.as_dict())
        except Exception as e:  # noqa: BLE001 — 주방에서 난 오류도 손님에게 한 줄로 알린다
            if _is_cancel(e) or job.cancelled():
                self.err.emit(job.id, {"code": "cancelled", "message": "중지했어요."})
            else:
                self.err.emit(job.id, {"code": "failed",
                                       "message": f"'{job.item.title}' 중에 오류가 났어요: {e}"})


class JobManager(QObject):
    event = Signal(object)  # 진동벨 dict — 계산대가 hello 한 손님에게 보낸다

    def __init__(self, counter=None):
        super().__init__(counter)
        self.counter = counter
        self._ids = itertools.count(1)
        self._jobs: dict[str, Job] = {}  # 도는 중인 긴 일
        self._quick: dict[str, tuple[Job, Callable[[bool, object], None]]] = {}  # 도는 중인 짧은 일 → 답할 곳
        self._runners: dict[str, _Runner] = {}
        self._results: dict[str, tuple[float, dict]] = {}  # 나눠 받을 결과: id → (버릴 시각, 결과 전체)

    # ---------- 시작 ----------
    def start(self, item, args: dict) -> Job:
        """긴 일 시작. 같은 group 이 돌고 있으면 MenuError('busy')."""
        if item.group:
            for j in self._jobs.values():
                if j.item.group == item.group:
                    after = "끝나거나 중지한 뒤에" if j.item.cancel else "끝난 뒤에"
                    raise MenuError("busy", f"이미 {eul(j.item.title)} 하는 중이에요. {after} 다시 해 주세요.")
        job = Job(f"j{next(self._ids)}", item, args, self.counter)
        self._jobs[job.id] = job
        self._run(job)
        return job

    def quick(self, item, args: dict, reply: Callable[[bool, object], None]) -> None:
        """짧은 일: 다른 스레드에서 돌리고, 끝나면 화면 스레드에서 reply(ok, 결과 또는 오류) 를 부른다."""
        job = Job(f"q{next(self._ids)}", item, args, self.counter, quiet=True)
        self._quick[job.id] = (job, reply)
        self._run(job)

    def _run(self, job: Job) -> None:
        self._purge()
        r = _Runner(job)
        job.runner = r
        r.progressed.connect(self._on_progress, Qt.ConnectionType.QueuedConnection)
        r.ok.connect(self._on_ok, Qt.ConnectionType.QueuedConnection)
        r.err.connect(self._on_err, Qt.ConnectionType.QueuedConnection)
        self._runners[job.id] = r  # 스레드가 완전히 끝날 때까지 붙잡아 둔다 (돌고 있는 QThread 를 버리면 꺼진다)
        r.start()

    def _purge(self) -> None:
        """다 끝난 스레드만 놓아준다 (화면 스레드에서만)."""
        for jid in [k for k, r in self._runners.items() if r.isFinished()]:
            self._runners.pop(jid, None)

    # ---------- 결과 (화면 스레드) ----------
    def _on_progress(self, info: dict):
        if info.get("job") in self._jobs:
            self.event.emit({"event": "job.progress", **info})

    def _on_ok(self, jid: str, result):
        if jid in self._quick:
            _job, reply = self._quick.pop(jid)
            reply(True, self.pageable(result))
            return
        job = self._jobs.pop(jid, None)
        if job is not None:
            self.event.emit({"event": "job.done", "job": jid, "cmd": job.cmd, "result": self.pageable(result)})

    def _on_err(self, jid: str, error: dict):
        if jid in self._quick:
            _job, reply = self._quick.pop(jid)
            reply(False, error)
            return
        job = self._jobs.pop(jid, None)
        if job is not None:
            self.event.emit({"event": "job.failed", "job": jid, "cmd": job.cmd, "error": error})

    # ---------- 손님 주문 ----------
    def cancel(self, jid: str) -> bool:
        job = self._jobs.get(jid)
        if job is None:
            return False
        if not job.item.cancel:  # 1.4.0: 중간에 멈추면 기록과 파일이 어긋나는 일
            raise MenuError("busy", f"{eul(job.item.title)} 중간에 멈출 수는 없어요. 곧 끝나요.")
        job.cancel()
        return True

    def running(self, group: str) -> Job | None:
        """1.4.0: 이 group 의 긴 일이 돌고 있으면 그 일 (방주 창이 같은 일을 겹쳐 하지 않게)."""
        return next((j for j in self._jobs.values() if j.item.group == group), None)

    def listing(self) -> list[dict]:
        return [j.info() for j in self._jobs.values()]

    def busy(self) -> bool:
        return bool(self._jobs) or bool(self._quick)

    def pageable(self, result):
        """결과의 items 목록이 길면 앞부분만 넣고 나머지는 job.page 로 받게 한다."""
        if not isinstance(result, dict) or not isinstance(result.get("items"), list):
            return result
        items = result["items"]
        out = dict(result)
        out["total_items"] = len(items)
        if len(items) > PAGE_SIZE:
            self._forget_old()
            rid = f"r{next(self._ids)}"
            self._results[rid] = (time.time() + RESULT_KEEP_SECONDS, result)
            out["items"] = items[:PAGE_SIZE]
            out["result_id"] = rid
        return out

    def page(self, rid: str, offset: int, limit: int) -> dict:
        self._forget_old()
        kept = self._results.get(rid)
        if kept is None:
            raise MenuError("not_found", "그 결과는 오래돼서 지웠어요. 다시 해 주세요.")
        items = kept[1]["items"]
        offset = max(0, offset)
        limit = max(1, min(limit, PAGE_SIZE))
        return {"result_id": rid, "offset": offset, "items": items[offset:offset + limit], "total_items": len(items)}

    def _forget_old(self):
        now = time.time()
        for rid in [k for k, (until, _r) in self._results.items() if until < now]:
            self._results.pop(rid, None)

    def shutdown(self, wait_ms: int = 5000) -> None:
        """끝낼 때: 도는 일에 중지를 걸고 잠깐 기다린다."""
        for j in list(self._jobs.values()):
            j.cancel()
        for job, _reply in list(self._quick.values()):
            job.cancel()
        for r in list(self._runners.values()):
            r.wait(wait_ms)
