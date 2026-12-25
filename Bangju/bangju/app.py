"""앱 시작점."""

from __future__ import annotations

import sys
import traceback
from datetime import datetime

from PySide6.QtWidgets import QApplication, QMessageBox

from bangju import APP_ID, APP_NAME, VERSION, quicksend
from bangju.quicksend import folder_action
from bangju.paths import app_data_dir


def _install_error_log() -> None:
    """예상 못 한 오류를 error.log에 남기고 알려준다 (창 없이 실행하면 콘솔이 없어서)."""
    log = app_data_dir() / "error.log"

    def hook(exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        try:
            with open(log, "a", encoding="utf-8") as f:
                f.write(f"\n===== {datetime.now():%Y-%m-%d %H:%M:%S} · {APP_NAME} {VERSION} =====\n{text}")
        except OSError:
            pass
        if QApplication.instance():
            QMessageBox.critical(
                None, f"{APP_NAME} 오류",
                f"예상하지 못한 오류가 났어요.\n\n{exc}\n\n자세한 내용은 아래 파일에 저장했어요:\n{log}",
            )

    sys.excepthook = hook

    def unraisable(u):  # 1.1.2: 화면 콜백 등에서 '처리 못 한 오류'로 넘어오는 것도 같은 파일에 남긴다
        try:
            hook(type(u.exc_value), u.exc_value, u.exc_traceback)
        except Exception:  # noqa: BLE001
            pass

    sys.unraisablehook = unraisable


_crash_file = None


def _install_crash_log(name: str = "crash.log") -> None:
    """1.1.7: 파이썬이 잡지 못하고 앱이 통째로 꺼질 때(Qt 안쪽 오류 등) 그 순간의 코드 위치를 남긴다.
    켤 때마다 새로 쓰고, 지난번에 정상 종료 없이 꺼진 기록은 crash.old.log로 옮겨 둔다."""
    global _crash_file
    import atexit
    import faulthandler

    log = app_data_dir() / name
    try:
        if log.exists() and log.stat().st_size:
            text = log.read_text(encoding="utf-8", errors="replace")
            if "== 정상 종료" not in text and ("Fatal" in text or "fatal exception" in text):
                log.with_name(log.stem + ".old.log").write_text(text, encoding="utf-8")
        f = open(log, "w", encoding="utf-8")
        f.write(f"== {APP_NAME} {VERSION} 켬 {datetime.now():%Y-%m-%d %H:%M:%S} ==\n")
        f.flush()
        faulthandler.enable(file=f, all_threads=True)
        _crash_file = f

        def done():
            try:
                f.write(f"== 정상 종료 {datetime.now():%Y-%m-%d %H:%M:%S} ==\n")
                f.flush()
            except (OSError, ValueError):
                pass

        atexit.register(done)
    except OSError:
        pass


def _apply_theme() -> None:
    """설정의 화면 밝기(윈도우 따라가기·밝게·어둡게)를 창을 만들기 전에 맞춘다."""
    try:
        from bangju.settings import Settings
        from bangju.ui import theme

        theme.install()
        theme.apply(Settings.load().theme)
    except Exception:  # noqa: BLE001 - 밝기 때문에 앱이 안 켜지면 안 된다
        pass


_watchdog = None


def _start_watchdog() -> None:
    """1.1.3: 화면이 멈추면 hang.log. 1.3.0: 창마다가 아니라 프로그램에 하나 (창 없이 엔진으로 돌 때도)."""
    global _watchdog
    if _watchdog is None:
        from bangju.ui.watchdog import Watchdog

        _watchdog = Watchdog(str(app_data_dir() / "hang.log"), VERSION)


def _make_window(tab: str | None = None, action: tuple[str, str] | None = None):
    """방주 창을 만들어 띄운다. 계산대(engine.counter)가 창 없이 돌다가 show·open 이 오면 이것을 부른다."""
    from bangju.ui.main_window import MainWindow

    win = MainWindow(initial_tab=tab, initial_action=action)
    win.show()
    return win


def _person_ask(req, done, timeout):
    """1.5.0: 계산대가 사람에게 직접 물을 때 (영구 삭제) — 방주가 띄우는 확인 창."""
    from bangju.ui import person_ask

    return person_ask.ask(req, done, timeout)


def _run_engine(app) -> int:
    """1.3.0: 창 없는 방주 (`--engine`, 모아가 켬). 주문은 계산대가 받고, show 가 오면 그때 창을 띄운다.
    이미 방주가 켜져 있으면(창이 있든 없든) 그냥 끝난다 — 모아는 그 방주의 계산대에 붙는다."""
    from PySide6.QtCore import QLockFile

    from bangju.engine import counter
    from bangju.ui import ipc

    lock = QLockFile(str(app_data_dir() / "launch.lock"))
    lock.setStaleLockTime(20000)
    lock.tryLock(15000)
    try:
        if ipc.send(ipc.main_server_name(), "ping", 1500) is not None:
            return 0
        _install_crash_log("crash.log")
        app.setQuitOnLastWindowClosed(False)  # 창이 없어도 계속 (창을 닫을 때 다시 정한다)
        c = counter.instance()
        c.window_factory = _make_window
        c.person_ask = _person_ask
        c.engine_mode = True
        c.start()
        _start_watchdog()
    finally:
        if lock.isLocked():
            lock.unlock()
    return app.exec()


def main() -> int:
    if "--run-rules" in sys.argv:  # 작업 스케줄러가 켠 자동 실행: 창 없이 정리하고 끝낸다
        from bangju.core.autorun import run_rules_once

        run_rules_once()
        return 0
    _install_error_log()
    if "--watch" in sys.argv:  # 다운로드 중복 알림: 트레이에만 머무는 작은 프로그램
        from bangju.ui.watch_app import run

        _install_crash_log("crash-watch.log")
        return run()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_ID)
    _apply_theme()
    if "--engine" in sys.argv:
        return _run_engine(app)

    tab = None
    if "--tab" in sys.argv:  # 관리자 권한으로 다시 열 때(프로그램 정리), 다운로드 알림에서 열 때(기록)
        i = sys.argv.index("--tab")
        tab = sys.argv[i + 1] if i + 1 < len(sys.argv) else None
    action = folder_action(sys.argv)  # 탐색기 오른쪽 클릭 메뉴
    lock = None
    if "--elevated" not in sys.argv:
        from PySide6.QtCore import QLockFile

        from bangju.ui import ipc

        # 탐색기에서 폴더 여러 개를 골라 메뉴를 누르면 폴더마다 동시에 켜진다:
        # 한 번에 하나씩 확인해서 창은 하나만 뜨고, 나머지는 그 창에 폴더를 넘기고 끝나게 한다.
        lock = QLockFile(str(app_data_dir() / "launch.lock"))
        lock.setStaleLockTime(20000)
        lock.tryLock(15000)
        # 이미 켜져 있으면 새 창을 띄우지 않고 그 창을 앞으로 가져온다
        ipc.allow_foreground()
        if action:
            first = f"open {action[0]} {action[1]}"
        else:
            first = "settings watch" if "--settings" in sys.argv else f"show {tab or ''}".strip()
        if ipc.send(ipc.main_server_name(), first, 1500) is not None:
            if lock.isLocked():
                lock.unlock()
            quicksend.release_claim()
            return 0

    # 1.1.7: 이 창이 실제로 뜰 때만 (이미 켜진 창에 넘기고 끝나는 것은 기록을 덮어쓰지 않게)
    _install_crash_log("crash-admin.log" if "--elevated" in sys.argv else "crash.log")
    from bangju.engine import counter

    # 1.3.0: 창을 닫아도 모아가 붙어 있으면 계산대는 남고, 그 뒤 show 가 오면 창을 다시 만든다
    counter.instance().window_factory = _make_window
    counter.instance().person_ask = _person_ask
    win = _make_window(tab, action)
    _start_watchdog()  # 1.1.3: 멈추면 hang.log
    if lock is not None and lock.isLocked():
        lock.unlock()  # 창과 로컬 소켓이 준비됐다: 뒤이어 켜진 것들은 이 창에 넘긴다
    quicksend.release_claim()  # 탐색기에서 여러 개를 한꺼번에 보낸 것들도 이제 이 창에 넘긴다
    if "--settings" in sys.argv:  # 다운로드 알림 창의 [비교할 폴더 바꾸기]
        from PySide6.QtCore import QTimer

        i = sys.argv.index("--settings")
        page = sys.argv[i + 1] if i + 1 < len(sys.argv) else ""
        QTimer.singleShot(300, win, lambda: win._open_settings(page))
    return app.exec()

