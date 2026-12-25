"""다운로드 중복 알림: 트레이에 머무는 작은 프로그램 ('방주 --watch').

- 창 없이 트레이 아이콘만 있다. 아이콘 메뉴로 최근 알림 보기·잠깐 멈추기·끄기를 한다.
- 다운로드 폴더가 바뀌면(윈도우 파일 변경 알림) 새 파일을 확인한다. 기다리는 파일이 있을 때만 2초마다,
  평소에는 30초마다 한 번 폴더 목록을 본다.
- 해시 계산·기준 목록 만들기는 낮은 우선순위의 스레드 하나에서 차례로 한다.
- 파일은 자동으로 옮기지 않는다. 알림 창에서 사용자가 누를 때만 보관함으로 옮긴다 ([기록]에서 되돌리기 가능).
- 같은 사용자에게 하나만 뜬다. 앱과는 로컬 소켓(이 PC 안에서만)으로 켜짐 확인·끄기·설정 다시 읽기를 주고받는다.
- 보관함에 보관 기간(기본 30일)이 지난 파일은 윈도우 휴지통으로 보낸다 (core.autorecycle, 설정에서 끌 수 있음).
  알리기만 하고 비우지는 않는다. 누르면 방주 [기록] 탭이 열린다.
"""

from __future__ import annotations

import html
import json
import os
import queue
import sys
import traceback
from datetime import datetime

from PySide6.QtCore import QFileSystemWatcher, QObject, QStandardPaths, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QApplication, QDialog, QHBoxLayout, QLabel, QMenu, QMessageBox, QPushButton, QSystemTrayIcon,
    QTreeWidget, QVBoxLayout,
)

from bangju import APP_ID, APP_NAME, VERSION
from bangju.core import fmt, hashing, journal, similar, watch, watchctl, winfs
from bangju.core.scanner import Cancelled
from bangju.paths import app_data_dir
from bangju.settings import Settings
from bangju.ui import ipc, util

MAX_RECENT = 30
OLD_NOTICE_DAYS = 7  # 보관함 알림(휴지통에 못 넣은 파일 등)은 일주일에 한 번까지
REMINDER_FILE = "reminder.json"


def old_notice_due(now: float, days: int = OLD_NOTICE_DAYS) -> bool:
    try:
        data = json.loads((app_data_dir() / REMINDER_FILE).read_text(encoding="utf-8"))
        last = float(data.get("last_old_notice", 0))
    except (OSError, ValueError, TypeError):
        last = 0.0
    return now - last >= days * 86400


def mark_old_notice(now: float) -> None:
    try:
        (app_data_dir() / REMINDER_FILE).write_text(json.dumps({"last_old_notice": now}), encoding="utf-8")
    except OSError:
        pass


def default_watch_folders() -> list[str]:
    d = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
    return [os.path.normpath(d)] if d else [os.path.join(os.path.expanduser("~"), "Downloads")]


def watch_folders(s: Settings) -> list[str]:
    return [f for f in (s.watch_folders or default_watch_folders()) if f]


def compare_folders(s: Settings) -> list[str]:
    base = s.watch_compare_folders or s.scan_folders
    out = []
    for f in list(base) + watch_folders(s):
        if f and winfs.norm(f) not in {winfs.norm(x) for x in out}:
            out.append(f)
    return out


def tray_icon() -> QIcon:
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor("#1f6feb"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(2, 2, 60, 60, 14, 14)
    f = QFont()
    f.setPixelSize(38)
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor("white"))
    p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, "방")
    p.end()
    return QIcon(pm)


# ---------- 앱 쪽에서 쓰는 것 ----------
def send_command(cmd: str, timeout_ms: int = 800) -> dict | None:
    """돌고 있는 알림 프로그램에 명령을 보낸다. 안 돌고 있으면 None."""
    return ipc.send(watchctl.server_name(), cmd, timeout_ms)


def is_running() -> bool:
    return send_command("ping", 500) is not None


# ---------- 일하는 스레드 ----------
class Worker(QThread):
    """기준 목록 만들기와 새 파일 확인을 차례로 한다 (DB 연결은 이 스레드에서만 쓴다)."""

    found = Signal(object)  # watch.Finding
    status = Signal(str)
    indexed = Signal(int)

    def __init__(self):
        super().__init__()
        self.q: queue.Queue = queue.Queue()
        self.stop_flag = False
        self.cfg: dict = {}

    def run(self):
        data = app_data_dir()
        index = watch.RefIndex(str(data / "watch_index.db"))
        cache = hashing.HashCache(str(data / "cache.db"))
        feats = similar.FeatureCache(str(data / "cache.db"))
        self.indexed.emit(index.count())
        try:
            while not self.stop_flag:
                try:
                    job = self.q.get(timeout=0.5)
                except queue.Empty:
                    continue
                if job is None:
                    break
                kind, arg = job
                try:
                    if kind == "config":
                        self.cfg = arg
                        if index.needs_rebuild(arg["roots"]):
                            self._rebuild(index)
                        else:
                            self.indexed.emit(index.count())
                    elif kind == "rebuild":
                        self._rebuild(index)
                    elif kind == "check":
                        self._check(arg, index, cache, feats)
                except Cancelled:
                    pass
                except Exception as e:  # noqa: BLE001 - 한 파일에서 오류가 나도 알림은 계속한다
                    _log(f"{kind} {arg!r}: {e}\n{traceback.format_exc()}")
        finally:
            for c in (index, cache, feats):
                try:
                    c.close()
                except Exception:  # noqa: BLE001
                    pass

    def _rebuild(self, index: watch.RefIndex):
        c = self.cfg
        self.status.emit("비교할 폴더의 파일 목록을 만드는 중…")
        n = index.rebuild(c["roots"], c["excluded_folders"], c["excluded_names"], c["quarantine"], c["min_size"],
                          progress=lambda k: self.status.emit(f"비교할 파일 목록을 만드는 중… {k:,}개"),
                          cancel=lambda: self.stop_flag)
        self.indexed.emit(n)
        self.status.emit("")

    def _check(self, path: str, index: watch.RefIndex, cache, feats):
        if not os.path.isfile(path):
            return
        st = os.stat(path)
        if st.st_size < self.cfg.get("min_size", 0):
            _log(f"건너뜀: {os.path.basename(path)} ({st.st_size:,} B, 기준 {self.cfg.get('min_size', 0):,} B보다 작음)")
            return
        self.status.emit(f"확인 중: {os.path.basename(path)}")
        cancel = lambda: self.stop_flag  # noqa: E731
        f = watch.check_exact(path, index, cache, cancel)
        if f is None and self.cfg.get("similar"):
            f = watch.check_similar(path, feats, self.cfg.get("threshold", 0.95), cancel)
        index.add(path, st.st_size, st.st_mtime)
        self.indexed.emit(index.count())
        self.status.emit("")
        _log(f"확인: {os.path.basename(path)} ({st.st_size:,} B) → "
             + (f"{'같은' if f.kind == 'exact' else '비슷한'} 파일 있음: {f.matches[0][0]}" if f else "같은 파일 없음"))
        if f:
            self.found.emit(f)


def _log(text: str):
    try:
        with open(app_data_dir() / "watch.log", "a", encoding="utf-8") as fh:
            fh.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {text}\n")
    except OSError:
        pass


# ---------- 알림 창 ----------
class AlertsDialog(QDialog):
    """최근 알림 목록. 체크한 것을 한꺼번에 정리하거나 목록에서 뺀다.

    기본 체크: '완전히 같음'은 체크, '비슷함'은 체크 안 함 (화질이 다를 수 있어서 직접 고른다).
    """

    def __init__(self, svc: "WatchService"):
        super().__init__()
        self.svc = svc
        self.checked: dict[int, bool] = {}  # id(Finding) → 체크 (목록을 새로 그려도 유지)
        self.moved_any = False
        self.setWindowTitle(f"{APP_NAME} · 다운로드 중복 알림")
        self.setWindowIcon(tray_icon())
        self.resize(900, 460)
        lay = QVBoxLayout(self)
        self.title = QLabel()
        self.title.setWordWrap(True)
        lay.addWidget(self.title)
        srow = QHBoxLayout()
        self.scope = QLabel()
        self.scope.setWordWrap(True)
        self.scope.setStyleSheet("color:#57606a")
        srow.addWidget(self.scope, 1)
        b = QPushButton("비교할 폴더 바꾸기")
        b.setToolTip(f"{APP_NAME}의 [설정 → 다운로드 알림]을 열어요.")
        b.clicked.connect(lambda: self.svc.open_main(settings=True))
        srow.addWidget(b)
        lay.addLayout(srow)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["새로 받은 파일", "비교 결과", "크기", "이미 있는 파일", "받은 시각"])
        self.tree.setRootIsDecorated(False)
        self.sorter = util.setup_tree(self.tree, {0: 250, 1: 90, 2: 75, 3: 300}, first_desc={2, 4})
        self.tree.currentItemChanged.connect(lambda *_: self._update_note())
        self.tree.itemChanged.connect(self._on_item_changed)
        self.tree.itemDoubleClicked.connect(lambda it, _c: self._reveal(new=True))
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        lay.addWidget(self.tree, 1)
        from PySide6.QtGui import QKeySequence, QShortcut

        util.delete_key(self.tree, self._delete_pressed, util.FILES_TIP)
        util.drag_select(self.tree, many="each")
        sc = QShortcut(QKeySequence(QKeySequence.StandardKey.Refresh), self)
        sc.activated.connect(self._reload)

        crow = QHBoxLayout()
        for text, how in (("모두 선택", "all"), ("완전히 같은 것만", "exact"), ("모두 해제", "none")):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, h=how: self.check(h))
            crow.addWidget(b)
        self.sel = QLabel()
        crow.addWidget(self.sel)
        crow.addStretch(1)
        lay.addLayout(crow)

        self.note = QLabel()
        self.note.setTextFormat(Qt.TextFormat.RichText)
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color:#57606a")
        lay.addWidget(self.note)

        row = QHBoxLayout()
        self.btn_move = QPushButton("고른 것 지우기")
        util.primary(self.btn_move)
        self.btn_move.setToolTip("체크한 새 파일(새로 받은 쪽만)을 지워요. Delete 키로도 돼요.\n"
                                 "바로 지우지 않고 보관함으로 옮겨서, [기록] 탭에서 되돌릴 수 있어요.")
        self.btn_move.clicked.connect(lambda: self._move())
        self.btn_reload = QPushButton("새로 고침")
        self.btn_reload.setToolTip("탐색기에서 직접 지우거나 옮긴 파일을 목록에서 빼요 (F5).")
        self.btn_reload.clicked.connect(self._reload)
        self.btn_keep = QPushButton("고른 것 그냥 두기")
        self.btn_keep.setToolTip("목록에서만 빼요. 파일은 그대로예요.")
        self.btn_keep.clicked.connect(self._dismiss)
        self.btn_new = QPushButton("새 파일 위치 보기")
        self.btn_new.clicked.connect(lambda: self._reveal(new=True))
        self.btn_old = QPushButton("이미 있는 파일 위치 보기")
        self.btn_old.clicked.connect(lambda: self._reveal(new=False))
        self.btn_main = QPushButton(f"{APP_NAME} 열기")
        self.btn_main.setToolTip("방주 창을 열어요. 정리한 게 있으면 [기록] 탭으로 열어서 바로 되돌릴 수 있어요.")
        self.btn_main.clicked.connect(self._open_main)
        close = QPushButton("닫기")
        close.clicked.connect(self.hide)
        for b in (self.btn_move, self.btn_keep, self.btn_new, self.btn_old):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(self.btn_reload)
        row.addWidget(self.btn_main)
        row.addWidget(close)
        lay.addLayout(row)
        self.refresh()

    # ----- 목록 -----
    def _scope_text(self) -> str:
        s = self.svc.s
        watched = watch_folders(s)
        others = [f for f in compare_folders(s) if winfs.norm(f) not in {winfs.norm(w) for w in watched}]
        w = ", ".join(watched)
        if not others:
            return (f"지켜보는 폴더: {w}\n지금은 이 폴더 안의 파일끼리만 비교해요. 다른 폴더(예: 영상 폴더, D 드라이브 전체)에 "
                    "있는 것과도 비교하려면 [비교할 폴더 바꾸기]에서 넣어 주세요.")
        return (f"지켜보는 폴더: {w}\n비교하는 곳: 이 폴더 + " + ", ".join(others)
                + f" (파일 {self.svc.indexed:,}개)")

    def refresh(self, select_first: bool = True):
        self.scope.setText(self._scope_text())
        alive = {id(f) for f in self.svc.recent}
        self.checked = {k: v for k, v in self.checked.items() if k in alive}
        t = self.tree
        t.blockSignals(True)
        t.clear()
        items = list(reversed(self.svc.recent))
        for f in items:
            what = "완전히 같음" if f.kind == "exact" else f"비슷함 {f.matches[0][2] * 100:.0f}%"
            others = f.matches[0][0] + (f" 외 {len(f.matches) - 1}개" if len(f.matches) > 1 else "")
            it = util.SortItem([f.name, what, fmt.size(f.size), others,
                                datetime.fromtimestamp(f.found_at).strftime("%m-%d %H:%M")])
            util.set_sort_keys(it, {2: f.size, 4: f.found_at})
            it.setData(0, Qt.ItemDataRole.UserRole, f)
            it.setToolTip(0, f.path)
            it.setToolTip(3, "\n".join(m[0] for m in f.matches))
            it.setForeground(1, QColor("#1a7f37" if f.kind == "exact" else "#9a6700"))
            it.setTextAlignment(2, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            on = self.checked.setdefault(id(f), f.kind == "exact")
            it.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            t.addTopLevelItem(it)
        self.sorter.apply()
        t.blockSignals(False)
        if items and select_first:
            t.setCurrentItem(t.topLevelItem(0))
        self.title.setText(f"<b>이미 있는 파일을 또 받은 것 {len(items)}개</b>" if items else
                           "아직 알림이 없어요. 다운로드 폴더에 이미 있는 파일과 같은 파일이 생기면 알려 줘요.")
        self._update_note()
        self._update_sel()

    def _items(self):
        for i in range(self.tree.topLevelItemCount()):
            yield self.tree.topLevelItem(i)

    def chosen(self) -> list[watch.Finding]:
        return [it.data(0, Qt.ItemDataRole.UserRole) for it in self._items()
                if it.checkState(0) == Qt.CheckState.Checked]

    def check(self, how: str):
        self.tree.blockSignals(True)
        for it in self._items():
            f: watch.Finding = it.data(0, Qt.ItemDataRole.UserRole)
            on = how == "all" or (how == "exact" and f.kind == "exact")
            self.checked[id(f)] = on
            it.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.tree.blockSignals(False)
        self._update_sel()

    def _on_item_changed(self, it, col):
        if col == 0:
            f = it.data(0, Qt.ItemDataRole.UserRole)
            self.checked[id(f)] = it.checkState(0) == Qt.CheckState.Checked
            self._update_sel()

    def _update_sel(self):
        sel = self.chosen()
        self.sel.setText(f"{len(sel)}개 고름 · {fmt.size(sum(f.size for f in sel))}" if sel else "")
        self.btn_move.setEnabled(bool(sel))
        self.btn_keep.setEnabled(bool(sel))
        self.btn_move.setText(f"고른 {len(sel)}개 지우기" if sel else "고른 것 지우기")

    def current(self) -> watch.Finding | None:
        it = self.tree.currentItem()
        return it.data(0, Qt.ItemDataRole.UserRole) if it else None

    def _update_note(self):
        f = self.current()
        self.btn_new.setEnabled(f is not None)
        self.btn_old.setEnabled(f is not None)
        if f:
            lines = [f"<b>{html.escape(f.name)}</b> · {html.escape(f.detail)} · {fmt.size(f.size)}"]
            for p, size, score in f.matches[:5]:
                lines.append(f"• {html.escape(p)} ({fmt.size(size)}" + (f", {score * 100:.0f}% 닮음)" if f.kind != "exact" else ")"))
            if f.kind == "similar":
                lines.append("비슷한 파일은 화질·길이가 다를 수 있어요. 어느 쪽을 남길지 확인한 뒤 지우세요.")
            self.note.setText("<br>".join(lines))
        else:
            self.note.setText("")

    # ----- 동작 -----
    def _reveal(self, new: bool):
        f = self.current()
        if not f:
            return
        from bangju.ui import util

        util.reveal(f.path if new else f.matches[0][0])

    def _dismiss(self, use_current: bool = False):
        sel = self.chosen()
        if use_current:
            cur = self.current()
            sel = [cur] if cur is not None else []
        for f in sel:
            self.svc.forget(f)
        self.refresh()
        if sel:
            self.note.setText(f"{len(sel)}개를 목록에서 뺐어요. 파일은 그대로예요.")

    def _reload(self):
        n = self.svc.prune()
        self.refresh(select_first=False)
        self.note.setText(f"직접 지우거나 옮긴 {n}개를 목록에서 뺐어요." if n else "목록이 최신이에요.")

    def _menu(self, pos):
        it = self.tree.itemAt(pos)
        if not it:
            return
        self.tree.setCurrentItem(it)
        from PySide6.QtWidgets import QMenu as _Menu

        m = _Menu(self)
        m.addAction("이 파일 지우기 (보관함으로)", lambda: self._move(use_current=True))
        m.addAction("새 파일 위치 보기", lambda: self._reveal(new=True))
        m.addAction("이미 있는 파일 위치 보기", lambda: self._reveal(new=False))
        m.addSeparator()
        m.addAction("목록에서만 빼기", lambda: self._dismiss(use_current=True))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    def _delete_pressed(self):
        """Delete 키: 체크한 것 또는 파란 줄 (다르면 어느 쪽인지 묻는다, 1.6.0)."""
        from bangju.ui import util

        chosen, cur = self.chosen(), self.current()
        sel = util.pick_for_delete(self, chosen, [cur] if cur is not None else [], "개", "다운로드 중복 지우기")
        if sel:
            self._move(use_current=len(sel) == 1 and sel[0] is cur)

    def _move(self, use_current: bool = False):
        self.svc.prune()
        sel = self.chosen()
        if use_current or not sel:
            cur = self.current()
            sel = [cur] if cur is not None and cur in self.svc.recent else []
        if not sel:
            self.refresh(select_first=False)
            return
        # 남길 원본이 없어지는 경우는 건너뛴다: 이미 있는 파일이 모두 없어졌거나 같이 고른 경우
        moving = {winfs.norm(f.path) for f in sel}
        keep_less = [f for f in sel if not any(os.path.exists(p) and winfs.norm(p) not in moving
                                               for p, _s, _sc in f.matches)]
        sel = [f for f in sel if f not in keep_less]
        if keep_less and not sel:
            self.note.setText("고른 파일을 옮기면 남는 원본이 없어서 옮기지 않았어요. "
                              "이미 있던 파일이 지워졌거나 함께 골라졌는지 확인해 주세요.")
            return
        similar_n = sum(1 for f in sel if f.kind == "similar")
        msg = (f"새로 받은 파일 {len(sel)}개({fmt.size(sum(f.size for f in sel))})를 지울까요?\n"
               + ("\n".join(f"• {f.name}" for f in sel[:8]) + (f"\n… 외 {len(sel) - 8}개" if len(sel) > 8 else "") + "\n"))
        if similar_n:
            msg += f"\n그중 {similar_n}개는 완전히 같은 파일이 아니라 '비슷한' 파일이에요(화질·길이가 다를 수 있어요).\n"
        msg += ("\n이미 있던 파일은 그대로 두고, 새로 받은 쪽만 지워요. 바로 지우지 않고 보관함으로 옮겨서 "
                "[기록] 탭에서 되돌릴 수 있어요.")
        if QMessageBox.question(self, "다운로드 중복 지우기", msg) != QMessageBox.StandardButton.Yes:
            return
        text = self.svc.move_new(sel)
        if keep_less:
            text += f"\n{len(keep_less)}개는 옮기면 남는 원본이 없어서 건너뛰었어요: " + ", ".join(f.name for f in keep_less[:3])
        self.refresh()
        if "옮겼어요" in text or "지웠어요" in text:
            self.moved_any = True
            text += f" [{APP_NAME} 열기]를 누르면 [기록] 탭이 바로 열려요."
        self.note.setText(html.escape(text).replace("\n", "<br>"))

    def _open_main(self):
        self.svc.open_main("history" if self.moved_any else "")
        self.moved_any = False


# ---------- 서비스 ----------
class WatchService(QObject):
    def __init__(self, app: QApplication):
        super().__init__()
        self.app = app
        self.s = Settings.load()
        self.recent: list[watch.Finding] = []
        self.paused = False
        self.indexed = 0
        self.work_status = ""
        self.trackers: dict[str, watch.NewFileTracker] = {}
        self.dialog: AlertsDialog | None = None
        st = watchctl.load_state()
        self.download_on = st["enabled"]  # 0.13: 다운로드 알림과 PC 상태 알림은 따로 켜고 끈다(트레이는 하나)
        self.health_on = False
        self.monitor = None
        self._health_gate = None  # 언제 알릴지 (종류별 간격, 다시 켜도 기억)
        self._health_alerts: list = []

        self.worker = Worker()
        self.worker.found.connect(self._on_found)
        self.worker.status.connect(self._on_status)
        self.worker.indexed.connect(self._on_indexed)
        self.worker.start(QThread.Priority.LowestPriority)

        self.fs = QFileSystemWatcher(self)
        self.fs.directoryChanged.connect(self._on_dir_changed)
        self.fast = QTimer(self)  # 받는 중인 파일이 있을 때만
        self.fast.setInterval(700)
        self.fast.timeout.connect(self.poll_all)
        self.slow = QTimer(self)  # 혹시 놓친 변경을 위해
        self.slow.setInterval(30_000)
        self.slow.timeout.connect(self.poll_all)
        self.slow.start()
        self.daily = QTimer(self)  # 비교할 폴더 목록을 가끔 새로
        self.daily.setInterval(12 * 3600 * 1000)
        self.daily.timeout.connect(lambda: self.download_on and self.worker.q.put(("rebuild", None)))
        self.daily.start()
        self.trim = QTimer(self)  # 일이 끝나고 조용해지면 메모리를 돌려준다
        self.trim.setSingleShot(True)
        self.trim.setInterval(8000)
        self.trim.timeout.connect(self._trim)
        self.idle_trim = QTimer(self)
        self.idle_trim.setInterval(10 * 60 * 1000)
        self.idle_trim.timeout.connect(self._trim)
        self.idle_trim.start()

        self.old_timer = QTimer(self)  # 보관 기간 지난 보관함 파일 → 휴지통
        self.old_timer.setInterval(6 * 3600 * 1000)
        self.old_timer.timeout.connect(self.check_old)
        self.old_timer.start()
        QTimer.singleShot(90_000, self.check_old)  # 켜고 조금 뒤 (윈도우 시작 직후를 피해서)
        self._msg_kind = "alert"  # 마지막으로 띄운 알림 종류: 누르면 무엇을 열지

        self.tray = QSystemTrayIcon(tray_icon(), self)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.messageClicked.connect(self._on_message_clicked)
        self.menu = QMenu()
        self.act_head = QAction("다운로드 중복 알림 켜짐", self.menu)
        self.act_head.setEnabled(False)
        self.menu.addAction(self.act_head)
        self.act_health = QAction("PC 상태 알림 켜짐", self.menu)
        self.act_health.setEnabled(False)
        self.menu.addAction(self.act_health)
        self.act_health_open = QAction("PC 상태 보기 (작업 관리)", self.menu)
        self.act_health_open.triggered.connect(lambda: self.open_main("tasks"))
        self.menu.addAction(self.act_health_open)
        self.act_info = QAction("", self.menu)
        self.act_info.setEnabled(False)
        self.menu.addAction(self.act_info)
        self.menu.addSeparator()
        self.act_recent = QAction("최근 알림 보기", self.menu)
        self.act_recent.triggered.connect(self.show_alerts)
        self.menu.addAction(self.act_recent)
        self.act_pause = QAction("잠깐 멈추기", self.menu)
        self.act_pause.setCheckable(True)
        self.act_pause.toggled.connect(self.set_paused)
        self.menu.addAction(self.act_pause)
        self.act_rebuild = QAction("비교할 파일 목록 다시 만들기", self.menu)
        self.act_rebuild.triggered.connect(lambda: self.download_on and self.worker.q.put(("rebuild", None)))
        self.menu.addAction(self.act_rebuild)
        act = QAction(f"{APP_NAME} 열기", self.menu)
        act.triggered.connect(lambda: self.open_main())
        self.menu.addAction(act)
        self.act_old = QAction("", self.menu)
        self.act_old.triggered.connect(lambda: self.open_main("history"))
        self.act_old.setVisible(False)
        self.menu.addAction(self.act_old)
        self.menu.addSeparator()
        self.act_off_download = QAction("다운로드 알림 끄기", self.menu)
        self.act_off_download.triggered.connect(self.turn_off)
        self.menu.addAction(self.act_off_download)
        self.act_off_health = QAction("PC 상태 알림 끄기", self.menu)
        self.act_off_health.triggered.connect(self.turn_off_health)
        self.menu.addAction(self.act_off_health)
        self.tray.setContextMenu(self.menu)
        self.tray.show()

        self.server = QLocalServer(self)
        self.server.newConnection.connect(self._on_connection)
        self.apply_settings()
        self.set_health(st["health"])
        self._update_tooltip()

    # ----- 설정 -----
    def apply_settings(self):
        self.s = Settings.load()
        folders = [f for f in watch_folders(self.s) if os.path.isdir(f)] if self.download_on else []
        old = set(self.trackers)
        for f in folders:
            if f not in self.trackers:
                self.trackers[f] = watch.NewFileTracker(f)
        for f in old - set(folders):
            self.trackers.pop(f, None)
        if self.fs.directories():
            self.fs.removePaths(self.fs.directories())
        if folders:
            self.fs.addPaths(folders)
        if not self.download_on:
            self._update_tooltip()
            return
        self.worker.q.put(("config", {
            "roots": compare_folders(self.s),
            "excluded_folders": self.s.excluded_folders,
            "excluded_names": self.s.excluded_names,
            "quarantine": self.s.quarantine_name,
            "min_size": max(1, self.s.watch_min_kb) * 1024,
            "similar": self.s.watch_similar,
            "threshold": max(self.s.similar_threshold, 95) / 100,
        }))
        self._update_tooltip()

    # ----- 폴더 감시 -----
    def _on_dir_changed(self, path: str):
        t = self.trackers.get(path)
        if t:
            self._handle(t.poll())
        self._schedule()
        self.prune()  # 탐색기에서 직접 지운 파일은 알림 목록에서 뺀다

    def poll_all(self):
        for t in list(self.trackers.values()):
            self._handle(t.poll())
        self._schedule()
        self.prune()

    def prune(self) -> int:
        """새 파일이 없어졌거나(직접 지움·옮김), 이미 있던 파일이 모두 없어진 알림은 목록에서 뺀다."""
        keep = []
        for f in self.recent:
            if not os.path.exists(f.path):
                continue
            alive = [m for m in f.matches if os.path.exists(m[0])]
            if not alive:
                continue  # 더는 중복이 아니다
            f.matches = alive
            keep.append(f)
        removed = len(self.recent) - len(keep)
        if removed:
            self.recent = keep
            self._update_tooltip()
            if self.dialog and self.dialog.isVisible():
                self.dialog.refresh(select_first=False)
        return removed

    def _schedule(self):
        if any(t.waiting for t in self.trackers.values()):
            if not self.fast.isActive():
                self.fast.start()
        elif self.fast.isActive():
            self.fast.stop()

    def _handle(self, ready: list[str]):
        if self.paused:
            return  # 멈춘 동안 받은 파일은 확인하지 않는다
        for p in ready:
            self.worker.q.put(("check", p))

    def set_paused(self, on: bool):
        self.paused = on
        self._update_tooltip()

    # ----- 알림 -----
    def _on_found(self, f: watch.Finding):
        self.recent.append(f)
        del self.recent[:-MAX_RECENT]
        where = f.matches[0][0]
        if f.kind == "exact":
            title = "이미 있는 파일을 또 받았어요"
            text = f"{f.name}\n이미 있음: {where}"
        else:
            title = f"비슷한 파일이 이미 있어요 ({f.matches[0][2] * 100:.0f}%)"
            text = f"{f.name}\n비슷한 파일: {where}"
        if len(f.matches) > 1:
            text += f" 외 {len(f.matches) - 1}개"
        self._msg_kind = "alert"
        self.tray.showMessage(title, text + "\n(눌러서 지우기)", QSystemTrayIcon.MessageIcon.Information, 10_000)
        _log(f"알림 {f.kind}: {f.path} = {where}")
        if self.dialog and self.dialog.isVisible():
            self.dialog.refresh()
        self._update_tooltip()

    def _on_status(self, text: str):
        self.work_status = text
        self._update_tooltip()
        if not text:
            self.trim.start()

    def _trim(self):
        if self.work_status or (self.dialog and self.dialog.isVisible()):
            return
        watchctl.trim_memory()

    def _on_indexed(self, n: int):
        self.indexed = n
        self._update_tooltip()

    def _update_tooltip(self):
        folders = ", ".join(os.path.basename(f.rstrip("\\/")) or f for f in self.trackers) or "없음"
        state = "멈춤" if self.paused else "켜짐"
        info = f"지켜보는 폴더: {folders} · 비교할 파일 {self.indexed:,}개"
        if not self.download_on:
            state = "꺼짐"
        self.act_head.setText(f"다운로드 중복 알림 {state}")
        self.act_info.setText(self.work_status or info)
        self.act_info.setVisible(self.download_on)
        self.act_recent.setText(f"최근 알림 보기 ({len(self.recent)})")
        self.act_recent.setVisible(self.download_on)
        self.act_pause.setVisible(self.download_on)
        self.act_rebuild.setVisible(self.download_on)
        self.act_head.setVisible(self.download_on)
        self.act_off_download.setVisible(self.download_on)
        self.act_off_health.setVisible(self.health_on)
        self.act_health.setVisible(self.health_on)
        self.act_health_open.setVisible(self.health_on)
        n = len(self._health_alerts)
        self.act_health.setText("PC 상태 알림 켜짐" + (f" · 경고 {n}개" if n else " · 괜찮음"))
        lines = [APP_NAME]
        if self.download_on:
            lines.append(f"다운로드 중복 알림 {state}")
        if self.health_on:
            lines.append("PC 상태: " + (self._health_alerts[0].title if n else "괜찮음"))
        if self.download_on:
            lines.append(self.work_status or info)
        self.tray.setToolTip("\n".join(lines)[:127])

    def show_alerts(self):
        self.prune()
        if self.dialog is None:
            self.dialog = AlertsDialog(self)
        self.dialog.refresh()
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def forget(self, f: watch.Finding):
        if f in self.recent:
            self.recent.remove(f)
        self._update_tooltip()

    def move_new(self, findings: list[watch.Finding]) -> str:
        """고른 새 파일들을 한 작업(되돌리기 한 번)으로 보관함에 옮긴다."""
        items = []
        for f in findings:
            reason = ("이미 있는 파일과 같음: " if f.kind == "exact" else
                      f"이미 있는 파일과 비슷함({f.matches[0][2] * 100:.0f}%): ") + f.matches[0][0]
            items.append(journal.MoveItem(src=f.path, size=f.size, reason=reason))
        j = journal.Journal(str(app_data_dir() / "journal.db"), self.s.quarantine_name)
        try:
            _bid, res = j.move_files("watch", "다운로드 중복", items)
        finally:
            j.close()
        failed = {winfs.norm(p) for p, _w in res.failed}
        gone = [f for f in findings if winfs.norm(f.path) not in failed]
        missing = [f for f in findings if winfs.norm(f.path) in failed and not os.path.exists(f.path)]
        for f in gone + missing:  # 옮겼거나 이미 없어진 것은 목록에서 뺀다
            self.forget(f)
        parts = []
        if res.ok:
            parts.append(f"{res.ok}개({fmt.size(res.bytes)})를 지웠어요(보관함으로 옮김). 방주 [기록] 탭에서 되돌릴 수 있어요.")
        if res.failed:
            parts.append(f"{len(res.failed)}개는 옮기지 못했어요: " + res.failed[0][1])
        return "\n".join(parts) or "옮길 파일이 없어요."

    # ----- 보관 기간 지난 보관함 -----
    def check_old(self):
        """보관 기간이 지난 보관함 파일: 설정이 켜져 있으면 휴지통으로 보내고 알린다. 꺼져 있으면 알리기만."""
        import time

        days = self.s.retention_days
        now = time.time()
        if self.s.auto_recycle:
            from bangju.core import autorecycle

            r = autorecycle.run_with_settings(self.s)
            self.act_old.setVisible(False)
            if not r:
                return
            if r.ok:
                self._msg_kind = "old"
                self.tray.showMessage(
                    "보관함 파일을 휴지통으로 보냈어요",
                    f"{days}일 넘게 보관함에 있던 파일 {r.ok:,}개 · {fmt.size(r.bytes)}\n"
                    "윈도우 휴지통에서 [복원]으로 꺼낼 수 있어요. 눌러서 [기록] 보기",
                    QSystemTrayIcon.MessageIcon.Information, 15_000)
                _log(f"보관함 → 휴지통: {r.ok}개 {r.bytes}")
            elif (r.kept or r.failed) and old_notice_due(now):
                self._msg_kind = "old"
                self.tray.showMessage(
                    "보관함에 남은 파일이 있어요",
                    f"휴지통에 넣을 수 없는 파일 {len(r.kept) + len(r.failed):,}개를 보관함에 그대로 뒀어요.\n"
                    "눌러서 [기록] 탭에서 확인해 주세요.",
                    QSystemTrayIcon.MessageIcon.Information, 15_000)
                mark_old_notice(now)
            return
        try:
            j = journal.Journal(str(app_data_dir() / "journal.db"), self.s.quarantine_name)
            try:
                n, size = j.old_held(days)
            finally:
                j.close()
        except Exception as e:  # noqa: BLE001 - 알림일 뿐이라 실패해도 넘어간다
            _log(f"보관 기간 확인 실패: {e}")
            return
        self.act_old.setText(f"보관함에 {days}일 넘은 파일 보기… ({fmt.size(size)})")
        self.act_old.setVisible(n > 0)
        if n and self.s.empty_reminder and old_notice_due(now):
            self._msg_kind = "old"
            self.tray.showMessage(
                f"보관함에 {days}일 넘은 파일이 있어요",
                f"작업 {n}개 · {fmt.size(size)}\n눌러서 [기록] 탭에서 확인하고 휴지통으로 보낼 수 있어요.",
                QSystemTrayIcon.MessageIcon.Information, 15_000)
            mark_old_notice(now)
            _log(f"보관 기간 지난 보관함 알림: {n}개 {size}")

    def _on_message_clicked(self):
        if self._msg_kind == "old":
            self.open_main("history")
        elif self._msg_kind == "health":
            self.open_main("tasks")
        else:
            self.show_alerts()

    def _on_tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            if self.download_on:
                self.show_alerts()
            else:
                self.open_main("tasks")  # PC 상태 알림만 켜져 있을 때

    def open_main(self, tab: str = "", settings: bool = False):
        """본 앱이 켜져 있으면 그 창을 앞으로, 꺼져 있으면 새로 켠다. settings=True면 다운로드 알림 설정을 연다."""
        import subprocess

        ipc.allow_foreground()
        cmd_text = "settings watch" if settings else f"show {tab}".strip()
        if ipc.send(ipc.main_server_name(), cmd_text, 1500) is not None:
            return
        cmd, cwd = watchctl.launch_command()
        cmd = [c for c in cmd if c != "--watch"] + (["--tab", tab] if tab else []) + (
            ["--settings", "watch"] if settings else [])
        try:
            subprocess.Popen(cmd, cwd=cwd, close_fds=True)
        except OSError as e:
            QMessageBox.warning(None, APP_NAME, f"방주를 열지 못했어요 ({e}).")

    # ----- 끄기 -----
    def turn_off(self):
        st = watchctl.save_state(enabled=False)
        watchctl.apply_autostart(st)
        if st["health"]:
            self.set_download(False)
        else:
            self.quit()

    def turn_off_health(self):
        st = watchctl.save_state(health=False)
        watchctl.apply_autostart(st)
        if st["enabled"]:
            self.set_health(False)
        else:
            self.quit()

    def set_download(self, on: bool):
        if on == self.download_on:
            return
        self.download_on = on
        if not on:
            self.recent.clear()
        self.apply_settings()

    # ----- PC 상태 알림 (0.13) -----
    def set_health(self, on: bool):
        from bangju.core import tasks

        on = bool(on) and tasks.available()
        self.health_on = on
        if on and self.monitor is None:
            from bangju.ui.monitor import MonitorThread

            self.monitor = MonitorThread(self)
            self.monitor.sampled.connect(self._on_health)
            self.monitor.start(QThread.Priority.LowPriority)
        elif not on and self.monitor is not None:
            self.monitor.stop()
            self.monitor = None
            self._health_alerts = []
        self._update_tooltip()

    def _on_health(self, _snap, alerts):
        from bangju.core import health

        self._health_alerts = alerts
        if self._health_gate is None:
            self._health_gate = health.NotifyGate(app_data_dir() / "health_seen.json")
        try:
            muted = Settings.load().health_muted  # 본 창에서 끈 종류를 바로 따른다
        except Exception:  # noqa: BLE001
            muted = []
        fresh = self._health_gate.pick(alerts, muted)
        if fresh:
            a = fresh[0]  # 가장 급한 것 하나만 (위험이 먼저 오게 정렬돼 있음)
            self._msg_kind = "health"
            icon = QSystemTrayIcon.MessageIcon.Critical if a.level == "danger" else QSystemTrayIcon.MessageIcon.Warning
            more = f"\n(경고 {len(alerts)}개)" if len(alerts) > 1 else ""
            self.tray.showMessage(a.title, a.text[:200] + more + "\n눌러서 [작업 관리] 보기", icon, 15_000)
            _log(f"PC 상태 알림: {a.key} {a.title}")
        self._update_tooltip()

    def quit(self):
        if self.monitor is not None:
            self.monitor.stop()
        self.worker.stop_flag = True
        self.worker.q.put(None)
        self.worker.wait(5000)
        self.tray.hide()
        self.server.close()
        self.app.quit()

    # ----- 앱과 주고받기 -----
    def listen(self) -> bool:
        QLocalServer.removeServer(watchctl.server_name())
        return self.server.listen(watchctl.server_name())

    def _on_connection(self):
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            sock.readyRead.connect(lambda s=sock: self._on_command(s))

    def _on_command(self, sock: QLocalSocket):
        if not sock.canReadLine():
            return
        cmd = bytes(sock.readLine().data()).decode("utf-8", "replace").strip()
        reply: dict = {"ok": True}
        if cmd == "status":
            reply.update({
                "paused": self.paused, "folders": list(self.trackers), "indexed": self.indexed,
                "recent": len(self.recent), "memory_mb": round(watchctl.memory_mb(), 1),
                "working": self.work_status, "version": VERSION,
                "download": self.download_on, "health": self.health_on,
            })
        elif cmd == "reload":
            self.apply_settings()
            self.check_old()
        elif cmd == "show":
            self.show_alerts()
        elif cmd == "quit":
            QTimer.singleShot(100, self.quit)
        elif cmd in ("download on", "download off"):
            self.set_download(cmd.endswith("on"))
        elif cmd in ("health on", "health off"):
            self.set_health(cmd.endswith("on"))
        sock.write((json.dumps(reply, ensure_ascii=False) + "\n").encode("utf-8"))
        sock.flush()


def run() -> int:
    """'--watch'로 켰을 때의 시작점."""
    app = QApplication(sys.argv)
    app.setApplicationName(f"{APP_ID}-watch")
    app.setQuitOnLastWindowClosed(False)
    from bangju.app import _apply_theme

    _apply_theme()
    if send_command("show", 500) is not None:
        return 0  # 이미 켜져 있다: 알림 창만 띄우고 끝낸다
    if not watchctl.needed(watchctl.load_state()):
        watchctl.save_state(enabled=True)  # 직접 켰으면(둘 다 꺼진 채로) 다운로드 알림 켜짐으로 기억한다
    svc = WatchService(app)
    if not svc.listen():
        _log("로컬 소켓을 열지 못했어요: " + svc.server.errorString())
    _log(f"시작 {VERSION}: {list(svc.trackers)}")
    return app.exec()
