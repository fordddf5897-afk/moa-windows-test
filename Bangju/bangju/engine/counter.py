"""1.3.0: 계산대 — 파이프로 주문을 받아 메뉴(주방)로 넘기고, 답과 진동벨(알림)을 돌려준다.

주문서 (연결 규칙 v1):
  → {"id": 7, "cmd": "history.list", "args": {...}}
  ← {"id": 7, "ok": true, "result": {...}}  /  {"id": 7, "ok": false, "error": {"code", "message"}}
  ← {"event": "job.progress" | "job.done" | "job.failed" | "changed", ...}   (hello 한 연결에만)
'{'로 시작하지 않는 줄은 옛 명령(ping·show·settings·open) — 1.2까지 본 창이 받던 것과 같은 답을 한다.

예전에는 파이프 서버가 본 창(MainWindow) 안에 있어서 창이 없으면 계산대도 없었다. 이제 계산대는 프로그램에
하나(instance())이고, 창은 붙었다(attach_window) 떨어졌다(window_closing) 한다.
- 창 없는 방주(--engine, 모아가 켬): show 가 오면 window_factory 로 창을 만든다.
- 창을 닫을 때 hello 한 손님(모아)이 붙어 있거나 긴 일이 돌고 있으면 창만 닫고 계산대는 남는다(사용자 결정 12-19).
- 창도 손님도 일도 없이 IDLE_QUIT_SECONDS 가 지나면 스스로 끝난다(엔진으로 남은 경우만).
- 1.4.0: 기록(journal.db)이 바뀌면 hello 한 손님에게 {"event":"changed","what":"history"} (0.3초 모아서 한 번),
  방주 창이 열리고 닫히면 {"event":"changed","what":"window","window":true|false}.
  닫은 창은 CLOSED_DROP_SECONDS 뒤 하는 일이 없으면 놓아준다 (숨은 창의 타이머가 계속 돌지 않게).
"""

from __future__ import annotations

import json
import os
import threading
import time

from PySide6.QtCore import QCoreApplication, QObject, Qt, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from bangju import APP_NAME, VERSION
from bangju.engine import PROTOCOL, MenuError, menu
from bangju.engine.jobs import Job, JobManager

IDLE_QUIT_SECONDS = 60
CLOSED_DROP_SECONDS = 10  # 1.4.0: 닫은 창(엔진으로 남은 경우)을 놓아줄 때까지
CHANGED_GATHER_MS = 300  # 1.4.0: 기록이 연달아 바뀌면 모아서 한 번 알린다
MAX_LINE = 4 * 1024 * 1024  # 한 줄이 이보다 길면 받지 않는다 (잘못 보낸 것)
ASK_SECONDS = 600  # 1.5.0: 방주 확인 창이 답을 기다리는 시간 (넘으면 [취소]로)


def server_name() -> str:
    """'Bangju-main-<사용자 이름>' (트레이 이름과 같은 규칙, 연결 규칙 2장)."""
    from bangju.core import watchctl

    return watchctl.server_name().replace("Bangju-watch-", "Bangju-main-")


class _Client:
    def __init__(self):
        self.hello = False  # hello 를 보냈으면 진동벨을 받는다
        self.client = ""  # hello 의 client 이름 (moa 등)
        self.buf = b""


class Counter(QObject):
    changed = Signal(str)  # 1.4.0: 같은 프로그램 안(방주 창)에 알림 — 'history' · 'window'
    _journal_touched = Signal()  # 기록을 고친 스레드에서 → 화면 스레드로 넘겨 받기
    _changed_later = Signal(str)  # 1.5.0: 주방(다른 스레드)에서 '바뀜' 알림 → 화면 스레드에서 보낸다
    _ask = Signal(object)  # 1.5.0: 주방에서 사람에게 물을 것 → 화면 스레드에서 방주 확인 창

    def __init__(self, parent=None):
        super().__init__(parent)
        self.server: QLocalServer | None = None
        self.window = None  # 지금 떠 있는 방주 창 (MainWindow)
        self.closed_window = None  # 엔진으로 남을 때 닫은 창 (다음 창을 만들 때 놓아준다)
        self.window_factory = None  # 창이 없을 때 창을 만드는 함수 (app.py 가 넣음): f(tab) -> MainWindow
        self.person_ask = None  # 1.5.0: 방주가 직접 띄우는 확인 창 (app.py 가 넣음): f(req, done, timeout)
        self.engine_mode = False  # 창 없이 엔진으로 도는 중 → 할 일 없으면 스스로 끝남
        self.clients: dict[QLocalSocket, _Client] = {}
        self.jobs = JobManager(self)
        self.jobs.event.connect(self._broadcast)
        self._retry: QTimer | None = None
        self._idle_since = time.monotonic()
        self._idle = QTimer(self)
        self._idle.setInterval(5000)
        self._idle.timeout.connect(self._check_idle)
        self._idle.start()
        self._closed_at = 0.0
        self._gather = QTimer(self)
        self._gather.setSingleShot(True)
        self._gather.setInterval(CHANGED_GATHER_MS)
        self._gather.timeout.connect(lambda: self.notify_changed("history"))
        self._journal_touched.connect(self._gather.start)  # 다른 스레드에서 오면 Qt 가 화면 스레드로 넘긴다
        self._changed_later.connect(self.notify_changed, Qt.ConnectionType.QueuedConnection)
        self._ask.connect(self._on_ask, Qt.ConnectionType.QueuedConnection)
        from bangju.core import journal

        journal.add_change_hook(self._journal_hook)

    def _journal_hook(self) -> None:
        try:
            self._journal_touched.emit()
        except RuntimeError:  # 지워진 계산대 (시험에서 새로 만들 때)
            from bangju.core import journal

            journal.remove_change_hook(self._journal_hook)

    # ---------- 열고 닫기 ----------
    def start(self, tries: int = 0) -> bool:
        """파이프를 연다. 이름을 다른 방주가 쓰고 있으면 0.5초마다 10번까지 다시 해 본다
        (관리자 권한으로 다시 열 때 앞 창이 닫히기를 기다리는 것 — 1.2까지 본 창이 하던 것과 같음)."""
        if self.server is None:
            self.server = QLocalServer(self)
            # 이 PC의 이 사용자만 열 수 있게 (연결 규칙 2장). 1.2까지는 윈도우 기본값이었다.
            self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
            self.server.newConnection.connect(self._on_new)
        if self.server.isListening():
            return True
        name = server_name()
        if self.server.listen(name):
            return True
        if tries == 0:
            from bangju.ui import ipc  # QtNetwork 만 쓰는 작은 도우미 (화면 부품 없음)

            if ipc.send(name, "ping", 300) is None:
                QLocalServer.removeServer(name)  # 지난번에 비정상 종료해서 남은 이름
        if tries < 10:
            QTimer.singleShot(500, self, lambda: self.start(tries + 1))
        return False

    def is_listening(self) -> bool:
        return self.server is not None and self.server.isListening()

    def close(self) -> None:
        """파이프를 닫고 붙어 있던 손님도 끊는다 (새로 켜지는 방주가 이 이름을 이어받게)."""
        from bangju.core import journal

        journal.remove_change_hook(self._journal_hook)
        if self.server is not None:
            self.server.close()
        for sock in list(self.clients):
            sock.abort()
        self.clients.clear()

    # ---------- 방주 창 ----------
    def attach_window(self, win) -> None:
        self.window = win
        self.engine_mode = False

    def window_closing(self, win) -> bool:
        """창이 닫힐 때(closeEvent). True = 계산대는 남기고 엔진으로 계속, False = 지금처럼 같이 끝냄."""
        if self.window is not win:
            return False
        self.window = None
        keep = self.will_stay()
        if keep:
            self.engine_mode = True
            self.closed_window = win
            self._closed_at = self._idle_since = time.monotonic()
        self.notify_changed("window", window=False)
        return keep

    def will_stay(self) -> bool:
        """창을 닫아도 계산대가 남는지."""
        return self.is_listening() and self.keep_alive()

    def keep_alive(self) -> bool:
        return any(c.hello for c in self.clients.values()) or self.jobs.busy()

    def window_visible(self) -> bool:
        w = self.window
        try:
            return bool(w is not None and w.isVisible())
        except RuntimeError:  # 지워진 창
            return False

    def show_window(self, tab: str = "") -> dict:
        """창을 띄우고(없으면 만들고) 그 화면으로. 답은 옛 ping 과 같은 {"ok", "tab"}."""
        win = self.window
        if win is None:
            if self.window_factory is None:
                raise MenuError("failed", "방주 창을 열 수 없어요.")
            self._drop_closed_window()
            win = self.window_factory(tab or None)
        r = win.handle_legacy("show", tab or "")
        self.notify_changed("window", window=True)
        return r

    def _drop_quiet_closed_window(self):
        """1.4.0: 닫은 지 CLOSED_DROP_SECONDS 가 지났고 그 창이 하는 일이 없으면 놓아준다.
        1.3.0은 다음 창을 만들 때까지 숨은 창을 들고 있어서, 그 창의 타이머가 계속 돌고 메모리도 그대로였다."""
        old = self.closed_window
        if old is None or time.monotonic() - self._closed_at < CLOSED_DROP_SECONDS:
            return
        try:
            if old.is_busy():
                return
        except RuntimeError:
            pass
        self._drop_closed_window()

    def _drop_closed_window(self):
        old, self.closed_window = self.closed_window, None
        if old is not None:
            try:
                old.deleteLater()  # 닫은 지 한참 지났다: 그 창의 작업 스레드는 이미 끝났다
            except RuntimeError:
                pass

    def current_tab(self) -> str:
        w = self.window
        if w is None:
            return ""
        try:
            return next((k for k, v in w.page_names.items() if v is w.current_page()), "")
        except RuntimeError:
            return ""

    def notify_changed(self, what: str, **extra) -> None:
        """바뀐 것을 알린다 (예: 'history' — 기록이 바뀌었으니 새로 고치라). 손님에게 진동벨 + 방주 창에 신호."""
        self._broadcast({"event": "changed", "what": what, **extra})
        try:
            self.changed.emit(what)
        except RuntimeError:
            pass

    def notify_changed_later(self, what: str) -> None:
        """1.5.0: 어느 스레드에서 불러도 되는 notify_changed (주방에서 게임 목록이 바뀌었을 때)."""
        self._changed_later.emit(what)

    # ---------- 사람에게 직접 묻기 (1.5.0) ----------
    def ask_person(self, req: dict, timeout: float = ASK_SECONDS) -> dict:
        """주방(다른 스레드)에서 부른다: 방주가 직접 띄우는 확인 창으로 사람에게 묻고 답을 기다린다.
        {"answer": 사람이 '예' 버튼을 눌렀는지, "checked": 체크 칸(req["check"])을 켰는지, "error": 창을 띄울 수 없었으면
        까닭}. 기다리다 넘으면 아니오."""
        ev = threading.Event()
        box = {"answer": False, "error": ""}
        self._ask.emit({"req": req, "event": ev, "box": box, "timeout": timeout})
        if not ev.wait(timeout + 30):
            box["answer"] = False
        return dict(box)

    def _on_ask(self, p: dict) -> None:
        ev, box = p["event"], p["box"]

        def done(answer: bool, checked: bool | None = None) -> None:
            if not ev.is_set():
                box["answer"] = bool(answer)
                if checked is not None:
                    box["checked"] = bool(checked)
                ev.set()

        if self.person_ask is None:
            box["error"] = "no_ui"
            done(False)
            return
        try:
            self.person_ask(p["req"], done, p["timeout"])
        except Exception as e:  # noqa: BLE001 — 창을 못 띄우면 '아니오'
            box["error"] = repr(e)
            done(False)

    def hello_card(self) -> dict:
        return {"app": "bangju", "name": APP_NAME, "version": VERSION, "protocol": PROTOCOL,
                "window": self.window_visible(), "pid": os.getpid(), "menu": menu.card()}

    # ---------- 손님 ----------
    def _on_new(self):
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            self.clients[sock] = _Client()
            sock.readyRead.connect(lambda s=sock: self._on_lines(s))
            sock.disconnected.connect(lambda s=sock: self._on_gone(s))
            self._on_lines(sock)  # 1.1.9: 이어 붙자마자 이미 와 있던 줄도

    def _on_gone(self, sock):
        if self.clients.pop(sock, None) is not None:
            self._idle_since = time.monotonic()
        sock.deleteLater()

    def _on_lines(self, sock):
        c = self.clients.get(sock)
        if c is None:
            return
        c.buf += bytes(sock.readAll().data())
        if len(c.buf) > MAX_LINE and b"\n" not in c.buf:
            c.buf = b""
            self._send(sock, {"id": None, "ok": False, "error": {"code": "bad_args", "message": "주문이 너무 길어요."}})
            return
        while b"\n" in c.buf:  # 1.1.9: 한 번에 여러 줄이 와도 다 처리
            raw, c.buf = c.buf.split(b"\n", 1)
            line = raw.decode("utf-8", "replace").strip()
            if line:
                self._handle(sock, line)
            if sock not in self.clients:
                break

    def _send(self, sock, obj) -> None:
        if sock not in self.clients:
            return  # 그 사이 끊긴 손님
        try:
            sock.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
            sock.flush()
        except RuntimeError:
            self.clients.pop(sock, None)

    def _broadcast(self, event: dict) -> None:
        for sock, c in list(self.clients.items()):
            if c.hello:
                self._send(sock, event)

    # ---------- 주문 처리 ----------
    def _handle(self, sock, line: str) -> None:
        if not line.startswith("{"):
            self._send(sock, self._legacy(line))
            return
        try:
            msg = json.loads(line)
        except ValueError:
            self._send(sock, {"id": None, "ok": False, "error": {"code": "bad_args", "message": "주문서를 읽을 수 없어요 (JSON이 아니에요)."}})
            return
        if not isinstance(msg, dict):
            self._send(sock, {"id": None, "ok": False, "error": {"code": "bad_args", "message": "주문서 모양이 달라요."}})
            return
        rid = msg.get("id")
        cmd = str(msg.get("cmd") or "")
        args = msg.get("args") or {}

        def ok(result):
            self._send(sock, {"id": rid, "ok": True, "result": result})

        def fail(code, message, reason=""):
            err = {"code": code, "message": message}
            if reason:
                err["reason"] = reason
            self._send(sock, {"id": rid, "ok": False, "error": err})

        if not isinstance(args, dict):
            fail("bad_args", "args 는 {…} 모양이어야 해요.")
            return
        if cmd == "hello":
            c = self.clients.get(sock)
            if c is not None:
                c.hello = True
                c.client = str(args.get("client") or "")
            ok(self.hello_card())
            return
        item = menu.items().get(cmd)
        if item is None:
            fail("unknown_cmd", f"방주 {VERSION}에는 없는 기능이에요 ({cmd}). 방주를 새 버전으로 바꿔 주세요.")
            return
        if item.changes != "none" and args.get("confirmed") is not True:
            fail("needs_confirm", f"'{item.title}'은(는) 파일이나 설정을 바꾸는 일이에요. 사람이 확인한 뒤 confirmed 를 붙여 다시 보내 주세요.")
            return
        try:
            if item.pre is not None:  # 인자가 틀린 것은 일을 시작하기 전에 바로 답한다
                args = item.pre(args) or args
            if item.long:
                job = self.jobs.start(item, args)
                ok({"job": job.id})
            elif item.main:
                ok(item.func(args, Job("m0", item, args, self, quiet=True)))
            else:
                self.jobs.quick(item, args, lambda good, res: ok(res) if good else fail(
                    res["code"], res["message"], res.get("reason", "")))
        except MenuError as e:
            fail(e.code, e.message, e.reason)
        except Exception as e:  # noqa: BLE001 — 계산대가 오류로 멈추면 안 된다
            fail("failed", f"'{item.title}' 중에 오류가 났어요: {e}")

    def _legacy(self, line: str) -> dict:
        """옛 한 줄 명령: 창이 있으면 창이 처리한다(1.2까지와 같은 답). 창이 없으면 show·settings·open 은 창을 만든다."""
        cmd, _, rest = line.partition(" ")
        rest = rest.strip()
        win = self.window
        if win is None and cmd in ("show", "settings", "open") and self.window_factory is not None:
            self._drop_closed_window()
            win = self.window_factory(rest if cmd == "show" and rest else None)
        if win is None:
            return {"ok": True, "tab": ""}
        try:
            r = win.handle_legacy(cmd, rest)
        except RuntimeError:  # 지워진 창
            self.window = None
            return {"ok": True, "tab": ""}
        if cmd in ("show", "settings", "open"):
            self.notify_changed("window", window=True)  # 1.4.0: run.bat·탐색기 메뉴로 창이 떴을 때도 모아가 알게
        return r

    # ---------- 끝내기 ----------
    def quit_engine(self) -> None:
        self.jobs.shutdown(3000)
        self.close()
        if everything_stop():
            from bangju.core import everything

            everything.stop_ours()  # 1.12.0: 모아의 [파일 찾기]가 켠 것 (창이 켠 것은 창을 닫을 때)
        app = QCoreApplication.instance()
        if app is not None:
            app.quit()

    def _check_idle(self):
        self._drop_quiet_closed_window()
        if not self.engine_mode or self.window is not None:
            self._idle_since = time.monotonic()
            return
        if self.clients or self.jobs.busy():
            self._idle_since = time.monotonic()
            return
        if time.monotonic() - self._idle_since >= IDLE_QUIT_SECONDS:
            self.quit_engine()


def everything_stop() -> bool:
    """설정: 방주가 켠 Everything은 방주를 닫을 때 같이 끄기."""
    from bangju.settings import Settings

    try:
        return bool(Settings.load().everything_stop)
    except Exception:  # noqa: BLE001 — 끝내는 중에는 설정을 못 읽어도 멈추지 않는다
        return True


_instance: Counter | None = None


def instance() -> Counter:
    """프로그램에 계산대는 하나."""
    global _instance
    try:
        if _instance is not None:
            _instance.objectName()  # 지워졌는지 확인 (시험에서 QApplication 을 새로 만들 때)
            return _instance
    except RuntimeError:
        pass
    _instance = Counter()
    return _instance


def current() -> Counter | None:
    return _instance


def window_closing(win) -> bool:
    """MainWindow.closeEvent 에서: True 면 창만 닫고 계산대는 남긴다."""
    c = _instance
    if c is None:
        return False
    try:
        return c.window_closing(win)
    except RuntimeError:
        return False
