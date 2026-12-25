"""프로그램 정리 탭: 설치 목록 → 여러 개 골라 차례로 제거 → 잔여물 정리, 그리고 남은 폴더 찾기.

- 제거는 각 프로그램의 공식 제거 프로그램으로 한다. 시작 전에 시스템 복원 지점을 만든다(관리자 권한일 때).
- 잔여물은 파일은 보관함으로, 레지스트리는 .reg로 백업한 뒤 지운다. 모두 [기록] 탭에서 되돌릴 수 있다.
- 남은 폴더는 게임 세이브가 섞여 있을 수 있어 하나도 자동으로 고르지 않는다.
"""

from __future__ import annotations

import html
import os
import threading
from typing import Callable

from PySide6.QtCore import QFileInfo, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QFileIconProvider, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QMenu, QMessageBox, QProgressBar, QPushButton, QStackedWidget, QTabWidget, QTextBrowser,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from bangju.core import fmt, programs, regtool, uninstall, winfs
from bangju.core.journal import MoveItem
from bangju.core.programs import CONF_LABEL, Leftover, Orphan, Program
from bangju.core.scanner import Cancelled
from bangju.settings import Settings
from bangju.ui import util
from bangju.ui.ai_box import AIService, AskAIBox
from bangju.ui.reg_view import RegView
from bangju.ui.workers import MoveThread

ROLE = Qt.ItemDataRole.UserRole
SORT = Qt.ItemDataRole.UserRole + 5
CONF_COLOR = {"high": "#1a7f37", "medium": "#9a6700", "low": "#57606a"}
STATUS_LABEL = {"wait": "기다리는 중", "run": "제거 중", "removed": "제거됨", "still": "남아 있음",
                "failed": "실패", "skipped": "넘어감", "stopped": "멈춤"}
STATUS_COLOR = {"removed": "#1a7f37", "still": "#9a6700", "failed": "#cf222e", "skipped": "#9a6700",
                "stopped": "#57606a"}


class SortItem(QTreeWidgetItem):
    def __lt__(self, other):
        tree = self.treeWidget()
        col = tree.sortColumn() if tree else 0
        a, b = self.data(col, SORT), other.data(col, SORT)
        if a is not None and b is not None:
            return a < b
        return self.text(col).lower() < other.text(col).lower()


# ---------- 스레드 ----------
class UninstallThread(QThread):
    restore = Signal(str, str)  # 상태, 문구
    status = Signal(int, str, str)  # 순번, 상태(wait|run|removed|...), 문구
    def __init__(self, items: list[Program], quiet: bool, restore_point: bool, reg: regtool.RegistryReader):
        super().__init__()
        self.items = items
        self.quiet = quiet
        self.restore_point = restore_point
        self.reg = reg
        self.skip = threading.Event()
        self.stop = threading.Event()
        self.results: list[tuple[str, str]] = [("wait", "")] * len(items)

    def run(self):
        if self.restore_point:
            self.restore.emit("run", "시스템 복원 지점을 만드는 중… (1~2분 걸릴 수 있어요)")
            r = uninstall.create_restore_point("방주: 프로그램 제거 전")
            self.restore.emit(r.status, r.message)
        try:  # 1.1.10: MSI 프로그램은 지우고 나면 설치 폴더를 물어볼 수 없어서 미리 찾아 둔다 (남은 것 찾기용)
            programs.fill_msi_dirs(self.items)
        except Exception:  # noqa: BLE001 - 못 찾아도 지우기는 그대로
            pass
        for i, p in enumerate(self.items):
            if self.stop.is_set():
                for j in range(i, len(self.items)):
                    self.results[j] = ("stopped", "멈춰서 실행하지 않았어요")
                    self.status.emit(j, "stopped", "멈춰서 실행하지 않았어요")
                break
            self.skip.clear()
            self.status.emit(i, "run", "제거 프로그램을 여는 중…")
            try:
                res = uninstall.run_uninstaller(
                    p, self.quiet, lambda p=p: self.reg.exists(p.key), self.skip,
                    lambda text, i=i: self.status.emit(i, "run", text))
                out = (res.status, res.message)
            except Exception as e:  # noqa: BLE001 - 한 프로그램이 실패해도 다음으로 넘어간다
                out = ("failed", f"오류: {e}")
            self.results[i] = out
            self.status.emit(i, *out)


class MsiDirThread(QThread):
    """1.1.10: 설치 폴더가 없는 MSI 프로그램의 폴더를 윈도우 설치 관리자에 물어 찾는다 (읽기만)."""
    done = Signal(int)

    def __init__(self, items: list[Program]):
        super().__init__()
        self.items = items

    def run(self):
        try:
            n = programs.fill_msi_dirs(self.items, cancel=self.isInterruptionRequested)
        except Exception:  # noqa: BLE001 - 못 찾으면 예전처럼 빈칸
            n = 0
        self.done.emit(n)


class LeftoverThread(QThread):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, removed: list[Program], reg: regtool.RegistryReader):
        super().__init__()
        self.removed = removed
        self.reg = reg

    def run(self):
        try:
            self.done.emit(programs.leftovers_after(self.removed, self.reg, cancel=self.isInterruptionRequested))
        except Cancelled:
            self.done.emit([])
        except Exception as e:  # noqa: BLE001
            self.failed.emit(f"잔여물을 찾다가 오류가 났어요: {e}")


class OrphanThread(QThread):
    progress = Signal(int, int, str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, items: list[Program], reg: regtool.RegistryReader, game_paths: list[str]):
        super().__init__()
        self.items = items
        self.reg = reg
        self.game_paths = game_paths

    def run(self):
        try:
            running = uninstall.running_exe_paths()
            self.done.emit(programs.find_orphans(
                self.items, self.reg, game_paths=self.game_paths, running=running,
                progress=lambda i, n, p: self.progress.emit(i, n, p), cancel=self.isInterruptionRequested))
        except Cancelled:
            self.done.emit(None)
        except Exception as e:  # noqa: BLE001
            self.failed.emit(f"남은 폴더를 찾다가 오류가 났어요: {e}")


# ---------- 제거 창 ----------
class UninstallDialog(QDialog):
    """1) 확인 → 2) 차례로 제거 → 3) 잔여물 고르기·정리"""

    moved = Signal()

    def __init__(self, settings: Settings, items: list[Program], reg: regtool.RegistryReader,
                 games: list, ai: AIService | None, parent=None):
        super().__init__(parent)
        self.s = settings
        self.items = items
        self.reg = reg
        self.games = games
        self.setWindowTitle("프로그램 제거")
        self.resize(820, 600)
        self._thread: UninstallThread | None = None
        self._left: LeftoverThread | None = None
        self._move: MoveThread | None = None
        self.leftovers: list[Leftover] = []
        lay = QVBoxLayout(self)
        self.pages = QStackedWidget()
        lay.addWidget(self.pages, 1)
        self.pages.addWidget(self._confirm_page())
        self.pages.addWidget(self._run_page())
        self.pages.addWidget(self._left_page(ai))

    # ----- 1. 확인 -----
    def _confirm_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        title = QLabel(f"<b>프로그램 {len(self.items)}개를 차례로 제거해요</b>")
        lay.addWidget(title)
        body = QTextBrowser()
        parts = []
        for p in self.items:
            notes = list(p.notes)
            if p.rtp:
                users = programs.rtp_games(self.games, p.rtp)
                if users:
                    names = ", ".join(g.name for g in users[:5]) + (" 등" if len(users) > 5 else "")
                    notes.insert(0, f"이 RTP를 쓰는 게임 {len(users)}개: {names}")
                elif not self.games:
                    notes.insert(0, "[게임 관리]에서 [게임 찾기]를 하면 이 RTP를 쓰는 게임 수를 알려 줘요.")
            if p.game_paths:
                notes.append("[게임 관리]에서 찾은 게임이에요. 세이브는 [게임 관리]에서 먼저 백업해 두세요.")
            tag = f" <span style='color:#9a6700'>[{html.escape(' · '.join(p.tags))}]</span>" if p.tags else ""
            items = "".join(f"<li>{html.escape(n)}</li>" for n in notes)
            parts.append(f"<p><b>{html.escape(p.name)}</b>{tag}<br><span style='color:#57606a'>"
                         f"{html.escape(p.publisher)}</span></p>" + (f"<ul>{items}</ul>" if items else ""))
        body.setHtml("".join(parts))
        lay.addWidget(body, 1)
        admin = uninstall.is_admin()
        self.chk_restore = QCheckBox("시작 전에 시스템 복원 지점 만들기 (추천)")
        self.chk_restore.setChecked(self.s.uninstall_restore_point and admin)
        self.chk_restore.setEnabled(admin)
        lay.addWidget(self.chk_restore)
        if not admin:
            note = QLabel("관리자 권한이 아니라서 복원 지점을 만들 수 없어요. 제거 프로그램마다 관리자 확인 창이 뜰 수 있어요.")
            note.setStyleSheet("color:#9a6700")
            note.setWordWrap(True)
            lay.addWidget(note)
        self.chk_quiet = QCheckBox("가능하면 확인 창 없이 조용히 제거하기")
        self.chk_quiet.setChecked(self.s.uninstall_quiet)
        self.chk_quiet.setToolTip("조용히 제거하는 방법을 아는 제거 프로그램만 그렇게 해요. 나머지는 창이 떠요.")
        lay.addWidget(self.chk_quiet)
        hint = QLabel("제거 프로그램은 한 번에 하나씩 실행돼요(동시에 돌리면 충돌해요). 창이 뜨면 안내대로 진행해 주세요. "
                      "다 끝나면 남은 파일·레지스트리를 찾아서 보여 줘요.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#57606a")
        lay.addWidget(hint)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton("취소")
        cancel.clicked.connect(self.reject)
        start = QPushButton("제거 시작")
        util.primary(start)
        start.clicked.connect(self._start)
        row.addWidget(cancel)
        row.addWidget(start)
        lay.addLayout(row)
        return page

    # ----- 2. 진행 -----
    def _run_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        self.run_title = QLabel("<b>제거하는 중</b>")
        lay.addWidget(self.run_title)
        self.restore_label = QLabel("")
        self.restore_label.setWordWrap(True)
        lay.addWidget(self.restore_label)
        self.run_list = QTreeWidget()
        util.no_delete_key(self.run_list, "제거하는 동안 진행을 보는 목록")
        util.no_drag_select(self.run_list, "보기만 하는 목록")
        self.run_list.setHeaderLabels(["프로그램", "상태", "메모"])
        self.run_list.setRootIsDecorated(False)
        util.setup_tree(self.run_list, {0: 280, 1: 110}, sort=False)  # 제거하는 차례대로 보여 줘서 정렬하지 않음
        for p in self.items:
            self.run_list.addTopLevelItem(QTreeWidgetItem([p.name, STATUS_LABEL["wait"], ""]))
        lay.addWidget(self.run_list, 1)
        row = util.FlowLayout()
        self.btn_skip = QPushButton("다음으로 넘어가기")
        self.btn_skip.setToolTip("제거 창이 다 끝났는데도 계속 기다리고 있으면 눌러 주세요.")
        self.btn_skip.clicked.connect(lambda: self._thread and self._thread.skip.set())
        self.btn_stop = QPushButton("남은 것 멈추기")
        self.btn_stop.clicked.connect(self._stop)
        row.addWidget(self.btn_skip)
        row.addWidget(self.btn_stop)
        lay.addLayout(row)
        return page

    def _start(self):
        self.s.uninstall_quiet = self.chk_quiet.isChecked()
        if self.chk_restore.isEnabled():
            self.s.uninstall_restore_point = self.chk_restore.isChecked()
        self.s.save()
        self.pages.setCurrentIndex(1)
        self._thread = UninstallThread(self.items, self.chk_quiet.isChecked(), self.chk_restore.isChecked(), self.reg)
        self._thread.restore.connect(self._on_restore)
        self._thread.status.connect(self._on_status)
        self._thread.finished.connect(self._on_all_done)
        self._thread.start()

    def _stop(self):
        if self._thread:
            self._thread.stop.set()
            self.btn_stop.setEnabled(False)
            self.btn_stop.setText("지금 것이 끝나면 멈춰요")

    def _on_restore(self, status: str, msg: str):
        color = {"created": "#1a7f37", "skipped": "#9a6700", "failed": "#cf222e"}.get(status, "#57606a")
        self.restore_label.setText(f"<span style='color:{color}'>{html.escape(msg)}</span>")
        if status == "failed":
            ans = QMessageBox.question(
                self, "복원 지점", msg + "\n\n복원 지점 없이 계속 제거할까요?\n(남은 찌꺼기 지우기는 [기록]에서 되돌릴 수 있어요)")
            if ans != QMessageBox.StandardButton.Yes and self._thread:
                self._thread.stop.set()

    def _on_status(self, i: int, status: str, msg: str):
        it = self.run_list.topLevelItem(i)
        it.setText(1, STATUS_LABEL.get(status, status))
        it.setText(2, msg)
        it.setToolTip(2, msg)
        if status in STATUS_COLOR:
            it.setForeground(1, QColor(STATUS_COLOR[status]))
        if status == "run":
            self.run_list.setCurrentItem(it)

    def _on_all_done(self):
        self.btn_skip.setEnabled(False)
        self.btn_stop.setEnabled(False)
        res = self._thread.results if self._thread else []
        removed = [p for p, (status, _m) in zip(self.items, res) if uninstall.counts_as_removed(p, status)]
        n_ok = sum(1 for st, _m in res if st == "removed")
        self.run_title.setText(f"<b>제거 끝: {n_ok}/{len(self.items)}개 제거됨</b>")
        self.pages.setCurrentIndex(2)
        self._show_still([p for p, (st, _m) in zip(self.items, res) if st != "removed"])
        if not removed:
            self.left_title.setText("제거된 프로그램이 없어서 잔여물을 찾지 않았어요.")
            self.btn_clean.setEnabled(False)
            return
        self.left_title.setText(f"제거한 {len(removed)}개 프로그램의 남은 파일·레지스트리를 찾는 중…")
        self._left = LeftoverThread(removed, self.reg)
        self._left.done.connect(self._on_leftovers)
        self._left.failed.connect(lambda m: self.left_title.setText(m))
        self._left.start()

    # ----- 3. 잔여물 -----
    def _left_page(self, ai: AIService | None) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        # 1.1: 제거 프로그램이 끝났는데 아직 설치 목록에 남은 것 — 이유와 할 수 있는 것
        self.still_box = QFrame()
        self.still_box.setObjectName("stillBox")
        self.still_box.setStyleSheet("#stillBox { border:1px solid #d4a72c; border-radius:6px; background:#fff8c5; }")
        sl = QVBoxLayout(self.still_box)
        self.still_title = QLabel("")
        self.still_title.setWordWrap(True)
        sl.addWidget(self.still_title)
        self.still_list = QTreeWidget()
        self.still_list.setHeaderLabels(["프로그램", "왜 남았을까요"])
        self.still_list.setRootIsDecorated(False)
        self.still_list.setWordWrap(True)
        self.still_list.setMaximumHeight(150)
        util.setup_tree(self.still_list, {0: 240})
        self.still_list.itemChanged.connect(lambda *_: self._update_still_sel())
        util.delete_key(self.still_list, self._forget_names, "Delete 키 = [목록에서 이름만 지우기…]")  # 1.6.0
        util.drag_select(self.still_list)
        sl.addWidget(self.still_list)
        srow = util.FlowLayout()
        self.btn_forget_name = QPushButton("목록에서 이름만 지우기…")
        self.btn_forget_name.setToolTip("프로그램이 이미 없는데 설치 목록에 이름만 남은 것(제거 프로그램·설치 폴더가 없음)의 "
                                        "목록 항목(레지스트리)을 지워요. .reg로 백업해서 [기록]에서 되돌릴 수 있어요.")
        self.btn_forget_name.clicked.connect(self._forget_names)
        srow.addWidget(self.btn_forget_name)
        b = QPushButton("윈도우 설정 → 앱 열기")
        b.setToolTip("윈도우의 '설치된 앱'에서 직접 지워 볼 수 있어요.")
        b.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("ms-settings:appsfeatures")))
        srow.addWidget(b)
        sl.addLayout(srow)
        self.still_box.hide()
        lay.addWidget(self.still_box)
        self.left_title = QLabel("")
        self.left_title.setWordWrap(True)
        lay.addWidget(self.left_title)
        legend = QLabel("<span style='color:#1a7f37'>확실</span>: 설치 폴더·없어진 파일을 가리키는 바로가기 등 (자동 선택) · "
                        "<span style='color:#9a6700'>가능성 높음</span>: 프로그램 이름과 똑같은 AppData 폴더·레지스트리 · "
                        "<span style='color:#57606a'>애매</span>: 이름 일부만 겹침. "
                        "세이브로 보이는 것은 자동으로 고르지 않아요.")
        legend.setWordWrap(True)
        lay.addWidget(legend)
        self.left_list = QTreeWidget()
        self.left_list.setHeaderLabels(["남은 것", "확실한 정도", "크기", "이유"])
        self.left_list.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.left_sorter = util.setup_tree(self.left_list, {0: 360, 1: 90, 2: 80}, first_desc={2}, groups=True)
        self.left_list.itemChanged.connect(lambda *_: self._update_left_sel())
        self.left_list.currentItemChanged.connect(self._on_left_current)
        self.left_list.itemDoubleClicked.connect(self._reveal_left)
        util.delete_key(self.left_list, self._left_delete_pressed, util.FILES_TIP)  # 1.6.0
        util.drag_select(self.left_list)
        lay.addWidget(self.left_list, 1)
        self.left_ai = AskAIBox(ai)
        lay.addWidget(self.left_ai)
        row = util.FlowLayout()
        b = QPushButton("확실한 것만 선택")
        b.clicked.connect(lambda: self._check_left({"high"}))
        row.addWidget(b)
        b = QPushButton("모두 해제")
        b.clicked.connect(lambda: self._check_left(set()))
        row.addWidget(b)
        self.left_sel = QLabel("")
        row.addWidget(self.left_sel)
        self.btn_clean = QPushButton("고른 찌꺼기 지우기")
        util.primary(self.btn_clean)
        self.btn_clean.clicked.connect(lambda: self._clean())
        row.addWidget(self.btn_clean)
        close = QPushButton("닫기")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        lay.addLayout(row)
        return page

    def _show_still(self, still: list[Program]):
        self.still_list.clear()
        if not still:
            self.still_box.hide()
            return
        admin = uninstall.is_admin()
        need_admin = False
        for p in still:
            d = uninstall.diagnose(p, admin)
            need_admin |= d.needs_admin
            it = QTreeWidgetItem([p.name, " ".join(d.reasons)])
            it.setToolTip(1, "\n".join(d.reasons))
            it.setData(0, ROLE, p)
            if d.stale:
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(0, Qt.CheckState.Checked)
            else:
                it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
            self.still_list.addTopLevelItem(it)
        text = (f"<b>아직 설치 목록에 남은 프로그램 {len(still)}개</b> — 제거 프로그램은 끝났지만 목록에서 없어지지 않았어요.")
        if need_admin:
            text += (" 관리자 권한이 필요한 것이 있어요: 이 창을 닫고 [프로그램 지우기] 위쪽의 "
                     "[관리자 권한으로 다시 열기]를 누른 뒤 다시 제거해 보세요.")
        self.still_title.setText(text)
        self.still_box.show()
        self._update_still_sel()

    def _still_checked(self) -> list[Program]:
        out = []
        for i in range(self.still_list.topLevelItemCount()):
            it = self.still_list.topLevelItem(i)
            if it.flags() & Qt.ItemFlag.ItemIsUserCheckable and it.checkState(0) == Qt.CheckState.Checked:
                out.append(it.data(0, ROLE))
        return out

    def _update_still_sel(self):
        n = len(self._still_checked())
        self.btn_forget_name.setText(f"목록에서 이름만 지우기 ({n})…" if n else "목록에서 이름만 지우기…")
        self.btn_forget_name.setEnabled(bool(n))

    def _forget_names(self):
        sel = self._still_checked()
        if not sel or not forget_program_names(self, self.s, sel, self._on_names_forgotten):
            return
        self.btn_forget_name.setEnabled(False)

    def _on_names_forgotten(self, done: set[str]):
        for i in reversed(range(self.still_list.topLevelItemCount())):
            it = self.still_list.topLevelItem(i)
            if it.data(0, ROLE).key in done:
                self.still_list.takeTopLevelItem(i)
        if not self.still_list.topLevelItemCount():
            self.still_box.hide()
        self._update_still_sel()
        self.moved.emit()

    def _on_leftovers(self, found: list[Leftover]):
        self.leftovers = found
        tree = self.left_list
        tree.blockSignals(True)
        tree.clear()
        groups: dict[str, QTreeWidgetItem] = {}
        for lo in found:
            parent = groups.get(lo.program)
            if parent is None:
                parent = util.SortItem([lo.program])
                f = parent.font(0)
                f.setBold(True)
                parent.setFont(0, f)
                parent.setFlags(parent.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
                tree.addTopLevelItem(parent)
                groups[lo.program] = parent
            kind = {"dir": "폴더", "file": "파일", "shortcut": "바로가기", "regkey": "레지스트리", "regvalue": "시작 프로그램"}[lo.kind]
            it = util.SortItem([f"[{kind}] {lo.display}", CONF_LABEL[lo.confidence],
                                  fmt.size(lo.size) if lo.kind in ("dir", "file", "shortcut") else "",
                                  lo.reason + (" · 세이브 주의" if lo.save_hint and "세이브" not in lo.reason else "")])
            it.setData(0, ROLE, lo)
            util.set_sort_keys(it, {1: {"high": 0, "medium": 1, "low": 2}.get(lo.confidence, 3),
                                    2: lo.size if lo.kind in ("dir", "file", "shortcut") else -1})
            it.setToolTip(0, lo.display)
            it.setToolTip(3, lo.reason)
            it.setForeground(1, QColor(CONF_COLOR[lo.confidence]))
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(0, Qt.CheckState.Checked if lo.checked_default else Qt.CheckState.Unchecked)
            parent.addChild(it)
        tree.expandAll()
        self.left_sorter.apply()
        tree.blockSignals(False)
        if found:
            self.left_title.setText(f"남은 것 {len(found)}개를 찾았어요. 고른 것만 지워요 "
                                    "(파일은 보관함으로, 레지스트리는 .reg로 백업한 뒤 지워요).")
        else:
            self.left_title.setText("남은 파일·레지스트리를 찾지 못했어요. 깨끗하게 제거됐어요.")
            self.btn_clean.setEnabled(False)
        self._update_left_sel()

    def _left_items(self):
        for i in range(self.left_list.topLevelItemCount()):
            top = self.left_list.topLevelItem(i)
            for j in range(top.childCount()):
                yield top.child(j)

    def _checked_left(self) -> list[Leftover]:
        return [it.data(0, ROLE) for it in self._left_items() if it.checkState(0) == Qt.CheckState.Checked]

    def _check_left(self, confs: set[str]):
        self.left_list.blockSignals(True)
        for it in self._left_items():
            lo: Leftover = it.data(0, ROLE)
            on = lo.confidence in confs and not lo.save_hint
            it.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.left_list.blockSignals(False)
        self._update_left_sel()

    def _update_left_sel(self):
        sel = self._checked_left()
        size = sum(lo.size for lo in sel)
        self.left_sel.setText(f"{len(sel)}개 고름 · {fmt.size(size)}" if sel else "")
        self.btn_clean.setEnabled(bool(sel) and not (self._move and self._move.isRunning()))

    def _on_left_current(self, item, _prev):
        lo = item.data(0, ROLE) if item else None
        if not isinstance(lo, Leftover):
            self.left_ai.clear()
            return
        self.left_ai.set_subject("leftover" if lo.kind not in ("regkey", "regvalue") else "registry", {
            "경로": lo.display, "제거한 프로그램": lo.program, "찾은 이유": lo.reason, "크기": fmt.size(lo.size),
        }, search=os.path.basename(lo.path.rstrip("\\/")))

    def _reveal_left(self, item, _col):
        lo = item.data(0, ROLE)
        if isinstance(lo, Leftover) and lo.kind in ("dir", "file", "shortcut"):
            util.reveal(lo.path)

    def _left_delete_pressed(self):
        """Delete 키 (1.6.0): 체크한 찌꺼기 또는 파란 줄. 버튼과 달리 늘 한 번 묻는다."""
        if self._move and self._move.isRunning():
            return
        picked = [x for it in self.left_list.selectedItems() if isinstance(x := it.data(0, ROLE), Leftover)]
        sel = util.pick_for_delete(self, self._checked_left(), picked, "개", "남은 찌꺼기 지우기")
        if sel:
            self._clean(sel, ask=True)

    def _clean(self, chosen: list | None = None, ask: bool = False):
        sel = chosen or self._checked_left()
        if not sel:
            return
        risky = [lo for lo in sel if lo.save_hint or lo.confidence == "low"]
        if ask and not risky:
            names = "\n".join(f"• {lo.display}" for lo in sel[:10]) + (f"\n… 외 {len(sel) - 10}개" if len(sel) > 10 else "")
            if QMessageBox.question(self, "남은 찌꺼기 지우기", f"{len(sel):,}개를 지울까요?\n\n{names}\n\n"
                                    "[기록] 탭에서 되돌릴 수 있어요.") != QMessageBox.StandardButton.Yes:
                return
        if risky:
            ans = QMessageBox.question(
                self, "남은 찌꺼기 지우기",
                f"고른 것 중 {len(risky)}개는 세이브가 있을 수 있거나 확실하지 않은 것이에요.\n"
                "그래도 지울까요? ([기록] 탭에서 되돌릴 수 있어요)")
            if ans != QMessageBox.StandardButton.Yes:
                return
        items = programs.clean_items(sel)
        self.btn_clean.setEnabled(False)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self._move = MoveThread(self.s, "프로그램 잔여물", items, kind="programs")
        self._move.done.connect(self._on_cleaned)
        self._move.failed.connect(lambda m: QMessageBox.critical(self, "오류", m))
        self._move.finished.connect(QApplication.restoreOverrideCursor)
        self._move.start()

    def _on_cleaned(self, _bid, res):
        lines = [f"{res.ok}개를 지웠어요. [기록]에서 되돌릴 수 있어요."] if res.ok else ["아무것도 지우지 못했어요."]
        if res.failed:
            lines.append("지우지 못한 것:\n" + "\n".join(f"• {p}\n   {why}" for p, why in res.failed[:10]))
            if not uninstall.is_admin():
                lines.append("Program Files·ProgramData·레지스트리(HKLM)는 관리자 권한이 있어야 지울 수 있어요.")
        QMessageBox.information(self, "남은 찌꺼기 지우기", "\n\n".join(lines))
        failed = {p for p, _w in res.failed}
        done = {id(lo) for lo in self._checked_left() if lo.path not in failed}
        self.leftovers = [lo for lo in self.leftovers if id(lo) not in done]
        self._on_leftovers(self.leftovers)
        self.moved.emit()

    def closeEvent(self, event):
        if self._thread and self._thread.isRunning():
            QMessageBox.information(self, "프로그램 제거", "제거가 진행 중이에요. [남은 것 멈추기]를 누르고 지금 것이 끝나면 닫아 주세요.")
            event.ignore()
            return
        for t in (self._left, self._move):
            if t and t.isRunning():
                t.requestInterruption()
                t.wait(5000)
        self.left_ai.wait()
        event.accept()

    def reject(self):
        if self._thread and self._thread.isRunning():
            self.close()
            return
        super().reject()


_forget_threads: list = []


def forget_program_names(parent, settings: Settings, items: list[Program], on_done: Callable[[set], None]) -> bool:
    """설치 목록에 이름만 남은 프로그램의 목록 항목(레지스트리)을 .reg로 백업하고 지운다 (1.1). [기록]에서 되돌린다."""
    items = [p for p in items if uninstall.is_uninstall_entry(p.key)]
    if not items:
        return False
    names = "\n".join(f"• {p.name}" for p in items[:15]) + (f"\n… 외 {len(items) - 15}개" if len(items) > 15 else "")
    ans = QMessageBox.question(
        parent, "목록에서 이름만 지우기",
        f"설치 목록에서 이름만 지울까요?\n\n{names}\n\n"
        "프로그램 파일은 건드리지 않고, 윈도우 설치 목록의 항목(레지스트리)만 .reg로 백업한 뒤 지워요. "
        "[기록]에서 되돌릴 수 있어요.")
    if ans != QMessageBox.StandardButton.Yes:
        return False
    moves = [MoveItem(src=p.key, size=0, reason=f"{p.name}: 설치 목록에 이름만 남음", reg_key=p.key) for p in items]
    t = MoveThread(settings, "설치 목록에서 이름 지우기", moves, kind="programs")

    def finished(_bid, res):
        failed = {p for p, _w in res.failed}
        lines = [f"{res.ok}개를 설치 목록에서 지웠어요. [기록]에서 되돌릴 수 있어요."] if res.ok else ["아무것도 지우지 못했어요."]
        if res.failed:
            lines.append("지우지 못한 것:\n" + "\n".join(f"• {p}\n   {why}" for p, why in res.failed[:10]))
            if not uninstall.is_admin():
                lines.append("모든 사용자용(HKLM) 항목은 관리자 권한이 있어야 지울 수 있어요. "
                             "[관리자 권한으로 다시 열기] 뒤 다시 해 보세요.")
        QMessageBox.information(parent, "목록에서 이름만 지우기", "\n\n".join(lines))
        on_done({p.key for p in items if p.key not in failed})

    t.done.connect(finished)
    t.failed.connect(lambda m: QMessageBox.critical(parent, "오류", m))
    t.finished.connect(lambda: _forget_threads.remove(t) if t in _forget_threads else None)
    _forget_threads.append(t)
    t.start()
    return True


# ---------- 탭 ----------
class ProgramsTab(QWidget):
    programSelected = Signal(object)
    orphanSelected = Signal(object)
    cleared = Signal(str)
    moved = Signal()
    relaunchAdmin = Signal()

    def __init__(self, settings: Settings, reg: regtool.RegistryReader | None = None,
                 games_provider: Callable[[], list] = lambda: [], ai: AIService | None = None, parent=None):
        super().__init__(parent)
        self.s = settings
        self.reg = reg or regtool.default_reader()
        self.games_provider = games_provider
        self.ai = ai
        self.items: list[Program] = []
        self.orphans: list[Orphan] = []
        self._orphan_thread: OrphanThread | None = None
        self._msi_thread: MsiDirThread | None = None
        self._move: MoveThread | None = None
        self._icons = QFileIconProvider()
        self._loaded = False

        lay = QVBoxLayout(self)
        self.banner = QWidget()
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(8, 6, 8, 6)
        self.banner.setStyleSheet("background:#fff8c5; border-radius:6px;")
        self.banner_text = QLabel()
        self.banner_text.setWordWrap(True)
        bl.addWidget(self.banner_text, 1)
        self.btn_admin = QPushButton("관리자 권한으로 다시 열기")
        self.btn_admin.clicked.connect(self.relaunchAdmin.emit)
        bl.addWidget(self.btn_admin)
        lay.addWidget(self.banner)

        top = util.FlowLayout(spacing=10)
        self.btn_reload = QPushButton("목록 새로 읽기")
        self.btn_reload.clicked.connect(self.reload)
        top.addWidget(self.btn_reload)
        self.search = QLineEdit()
        self.search.setPlaceholderText("이름·게시자로 찾기")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(200)
        self.search.textChanged.connect(lambda _t: self._apply_filter())
        top.addWidget(self.search)
        self.chk_hidden = QCheckBox("업데이트·윈도우 구성요소도 보기")
        self.chk_hidden.setChecked(self.s.show_hidden_programs)
        self.chk_hidden.toggled.connect(self._toggle_hidden)
        top.addWidget(self.chk_hidden)
        lay.addLayout(top)

        self.views = QTabWidget()
        lay.addWidget(self.views, 1)

        # 설치된 프로그램
        page = QWidget()
        pl = QVBoxLayout(page)
        pl.setContentsMargins(0, 4, 0, 0)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["이름", "분류", "게시자", "크기", "설치일", "버전", "위치"])
        self.tree.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setSortingEnabled(True)
        self.tree.setMinimumHeight(200)
        util.drag_select(self.tree)
        # 이 목록은 Qt 정렬을 이미 쓴다: 폭만 조절 가능하게
        util.setup_tree(self.tree, {0: 300, 1: 120, 2: 160, 3: 80, 4: 95, 5: 110}, sort=False)
        self.tree.currentItemChanged.connect(self._on_current)
        self.tree.itemChanged.connect(lambda *_: self._update_sel())
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        util.delete_key(self.tree, self._delete_pressed, "Delete 키 = [고른 프로그램 제거…] (확인 창이 먼저 떠요)")  # 1.6.0
        pl.addWidget(self.tree, 1)
        bar = util.FlowLayout()
        b = QPushButton("모두 해제")
        b.clicked.connect(self._uncheck_all)
        bar.addWidget(b)
        self.sel_label = QLabel("")
        bar.addWidget(self.sel_label)
        self.btn_uninstall = QPushButton("고른 프로그램 제거…")
        util.primary(self.btn_uninstall)
        self.btn_uninstall.setEnabled(False)
        self.btn_uninstall.clicked.connect(lambda: self.uninstall(self.checked()))
        bar.addWidget(self.btn_uninstall)
        pl.addLayout(bar)
        self.views.addTab(page, "설치된 프로그램")

        # 남은 폴더
        opage = QWidget()
        ol = QVBoxLayout(opage)
        ol.setContentsMargins(0, 4, 0, 0)
        hint = QLabel("이미 지운 프로그램이 남긴 폴더를 찾아요(Program Files·ProgramData·AppData). "
                      "<b>게임 세이브가 이런 곳에 많아서 하나도 자동으로 고르지 않아요.</b> "
                      "오른쪽 패널의 설명과 [AI에게 묻기]·[웹에서 찾기]로 확인한 뒤 직접 골라 주세요.")
        hint.setWordWrap(True)
        hint.setTextFormat(Qt.TextFormat.RichText)
        ol.addWidget(hint)
        orow = util.FlowLayout(spacing=10)
        self.btn_orphan = QPushButton("남은 폴더 찾기")
        util.primary(self.btn_orphan)
        self.btn_orphan.clicked.connect(self.find_orphans)
        orow.addWidget(self.btn_orphan)
        self.btn_orphan_stop = QPushButton("중지")
        self.btn_orphan_stop.setEnabled(False)
        self.btn_orphan_stop.clicked.connect(lambda: self._orphan_thread and self._orphan_thread.requestInterruption())
        orow.addWidget(self.btn_orphan_stop)
        self.orphan_progress = QProgressBar()
        self.orphan_progress.setFixedSize(200, 12)
        self.orphan_progress.setTextVisible(False)
        self.orphan_progress.hide()
        orow.addWidget(self.orphan_progress)
        self.orphan_status = QLabel("")
        self.orphan_status.setStyleSheet("color:#57606a")
        orow.addWidget(self.orphan_status)
        ol.addLayout(orow)
        self.otree = QTreeWidget()
        self.otree.setHeaderLabels(["폴더", "크기", "마지막 수정", "세이브", "메모", "위치"])
        self.otree.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.otree.setRootIsDecorated(False)
        self.otree.setAlternatingRowColors(True)
        self.otree.setSortingEnabled(True)
        self.otree.setMinimumHeight(180)
        util.setup_tree(self.otree, {0: 240, 1: 80, 2: 125, 3: 70, 4: 260}, sort=False)
        self.otree.currentItemChanged.connect(self._on_orphan_current)
        self.otree.itemChanged.connect(lambda *_: self._update_orphan_sel())
        self.otree.itemDoubleClicked.connect(lambda it, _c: util.open_path(it.data(0, ROLE).path))
        util.delete_key(self.otree, self._orphan_delete_pressed, util.FILES_TIP)  # 1.6.0
        util.drag_select(self.otree)
        ol.addWidget(self.otree, 1)
        obar = util.FlowLayout()
        b = QPushButton("모두 해제")
        b.clicked.connect(self._uncheck_orphans)
        obar.addWidget(b)
        self.orphan_sel = QLabel("")
        obar.addWidget(self.orphan_sel)
        self.btn_orphan_clean = QPushButton("고른 폴더 지우기…")
        util.primary(self.btn_orphan_clean)
        self.btn_orphan_clean.setEnabled(False)
        self.btn_orphan_clean.clicked.connect(lambda: self._clean_orphans())
        obar.addWidget(self.btn_orphan_clean)
        ol.addLayout(obar)
        self.views.addTab(opage, "남은 폴더")

        # 1.7.0: 남은 레지스트리 (다시 깔아도 잘못된 상태가 되풀이될 때)
        self.reg_view = RegView(self.s, self.reg)
        self.reg_view.moved.connect(self.moved.emit)
        self.views.addTab(self.reg_view, "남은 레지스트리")
        self.views.currentChanged.connect(lambda _i: self.cleared.emit("왼쪽 목록에서 하나를 누르면 여기에 자세한 정보가 나와요."))
        self._update_banner()

    # ---------- 상태 ----------
    def _update_banner(self):
        if os.name != "nt":
            self.banner_text.setText("프로그램 지우기는 윈도우에서만 돼요. (지금은 목록 보기만 시험할 수 있어요)")
            self.btn_admin.hide()
        elif uninstall.is_admin():
            self.banner_text.setText("관리자 권한으로 열려 있어요. 제거와 남은 찌꺼기 지우기를 모두 할 수 있어요. "
                                     "다른 탭은 평소처럼 일반 권한으로 쓰는 게 좋아요.")
            self.banner.setStyleSheet("background:#dafbe1; border-radius:6px;")
            self.btn_admin.hide()
        else:
            self.banner_text.setText("지금은 일반 권한이에요. 목록 보기와 제거는 되지만, 시스템 복원 지점 만들기와 "
                                     "Program Files·ProgramData·레지스트리(모든 사용자) 잔여물 정리에는 관리자 권한이 필요해요.")
            self.btn_admin.show()

    def is_busy(self) -> bool:
        return any(t and t.isRunning() for t in (self._orphan_thread, self._move)) or self.reg_view.is_busy()

    def ensure_loaded(self):
        if not self._loaded:
            self.reload()

    def reload(self):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.items = programs.read_programs(self.reg)
            programs.fill_msi_dirs(self.items, compute=False)  # 1.1.10: 전에 찾아 둔 MSI 설치 폴더
            programs.classify(self.items, [g.path for g in self._games()])
        finally:
            QApplication.restoreOverrideCursor()
        self._loaded = True
        self._fill()
        if programs.needs_msi_lookup(self.items) and not (self._msi_thread and self._msi_thread.isRunning()):
            self._msi_thread = MsiDirThread(self.items)
            self._msi_thread.done.connect(self._on_msi_dirs)
            self._msi_thread.start()

    def _on_msi_dirs(self, n: int):
        if n and self._msi_thread and self._msi_thread.items is self.items:
            programs.classify(self.items, [g.path for g in self._games()])
            self._fill()

    def _games(self) -> list:
        try:
            return list(self.games_provider() or [])
        except Exception:  # noqa: BLE001
            return []

    def _toggle_hidden(self, on: bool):
        self.s.show_hidden_programs = on
        self.s.save()
        self._fill()

    def _fill(self):
        checked = {p.key for p in self.checked()}
        t = self.tree
        t.blockSignals(True)
        t.setSortingEnabled(False)
        t.clear()
        shown = 0
        for p in self.items:
            if p.hidden and not self.chk_hidden.isChecked():
                continue
            inst = p.install_dir
            it = SortItem([p.name, " · ".join(p.tags), p.publisher, fmt.size(p.size) if p.size else "",
                           p.install_date, p.version, inst])
            it.setData(0, ROLE, p)
            it.setData(3, SORT, p.size)
            it.setData(4, SORT, p.install_date)
            it.setToolTip(0, p.name)
            it.setTextAlignment(3, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            icon = self._icon_for(p)
            if icon is not None:
                it.setIcon(0, icon)
            if p.protect == "block" or not (p.uninstall or p.quiet_uninstall):
                it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
                for c in range(7):
                    it.setForeground(c, QColor("#8c959f"))
                it.setToolTip(1, " ".join(p.notes) or "제거 프로그램이 없어요")
            else:
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(0, Qt.CheckState.Checked if p.key in checked else Qt.CheckState.Unchecked)
                if p.protect == "caution":
                    it.setForeground(1, QColor("#9a6700"))
                    it.setToolTip(1, " ".join(p.notes))
            if p.hidden:
                f = QFont(it.font(0))
                f.setItalic(True)
                it.setFont(0, f)
            t.addTopLevelItem(it)
            shown += 1
        t.setSortingEnabled(True)
        t.sortItems(0, Qt.SortOrder.AscendingOrder)
        t.blockSignals(False)
        self.views.setTabText(0, f"설치된 프로그램 ({shown:,})")
        self._apply_filter()
        self._update_sel()

    def _icon_for(self, p: Program):
        src = programs.icon_path(p, self.reg)  # 1.17.0: 모아와 같은 방법 (MSI·설치 폴더의 실행 파일까지)
        if not src:
            return None
        try:
            return self._icons.icon(QFileInfo(src))
        except Exception:  # noqa: BLE001
            return None

    def _apply_filter(self):
        q = self.search.text().strip().lower()
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            p: Program = it.data(0, ROLE)
            it.setHidden(bool(q) and q not in f"{p.name} {p.publisher} {' '.join(p.tags)}".lower())

    def _all_items(self):
        for i in range(self.tree.topLevelItemCount()):
            yield self.tree.topLevelItem(i)

    def checked(self) -> list[Program]:
        return [it.data(0, ROLE) for it in self._all_items()
                if it.flags() & Qt.ItemFlag.ItemIsUserCheckable and it.checkState(0) == Qt.CheckState.Checked]

    def _uncheck_all(self):
        self.tree.blockSignals(True)
        for it in self._all_items():
            if it.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                it.setCheckState(0, Qt.CheckState.Unchecked)
        self.tree.blockSignals(False)
        self._update_sel()

    def _update_sel(self):
        sel = self.checked()
        size = sum(p.size for p in sel)
        self.sel_label.setText(f"{len(sel)}개 고름" + (f" · 약 {fmt.size(size)}" if size else "") if sel else "")
        self.btn_uninstall.setEnabled(bool(sel))

    def _on_current(self, item, _prev):
        p = item.data(0, ROLE) if item else None
        if p:
            self.programSelected.emit(p)

    def _menu(self, pos):
        item = self.tree.itemAt(pos)
        p: Program | None = item.data(0, ROLE) if item else None
        if not p:
            return
        m = QMenu(self)
        if p.install_dir and os.path.isdir(p.install_dir):
            m.addAction("설치 폴더 열기", lambda: util.open_path(p.install_dir))
        if p.protect != "block" and (p.uninstall or p.quiet_uninstall):
            many = [q for i in self.tree.selectedItems() if (q := i.data(0, ROLE)) is not None
                    and q.protect != "block" and (q.uninstall or q.quiet_uninstall)]
            if item.isSelected() and len(many) > 1:  # 1.11.0: 여러 줄을 골랐으면 차례대로
                m.addAction(f"고른 프로그램 {len(many):,}개 제거…", lambda: self.uninstall(many))
            m.addAction("이것만 제거…", lambda: self.uninstall([p]))
        if p.protect != "block" and uninstall.diagnose(p).stale:
            m.addAction("설치 목록에서 이름만 지우기… (프로그램이 이미 없어 보여요)",
                        lambda: forget_program_names(self, self.s, [p], lambda _d: self.reload()))
        m.addAction("레지스트리 흔적 찾기…", lambda: self.look_for_traces([p.name], [p.publisher], [p.install_dir]))  # 1.7.0
        m.addAction("이름 복사", lambda: QApplication.clipboard().setText(p.name))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    def look_for_traces(self, names: list[str], publishers: list[str] = (), folders: list[str] = ()):
        """1.7.0: '남은 레지스트리' 칸을 열고 이 이름으로 찾는다."""
        self.views.setCurrentWidget(self.reg_view)
        self.reg_view.look_for(names, [p for p in publishers if p], [f for f in folders if f])

    def select_for_path(self, path: str) -> Program | None:
        """게임 정리 탭에서 넘어온 설치형 게임: 그 폴더를 쓰는 프로그램을 찾아 고른다."""
        self.ensure_loaded()
        self.views.setCurrentIndex(0)
        best = None
        for it in self._all_items():
            p: Program = it.data(0, ROLE)
            d = p.install_dir
            if d and (winfs.is_under(path, d) or winfs.is_under(d, path)):
                best = it
                break
        if best is None:
            return None
        self.search.clear()
        self.tree.setCurrentItem(best)
        self.tree.scrollToItem(best)
        if best.flags() & Qt.ItemFlag.ItemIsUserCheckable:
            best.setCheckState(0, Qt.CheckState.Checked)
        return best.data(0, ROLE)

    def show_program(self, key: str) -> bool:
        """1.9.0: 모아에서 '방주 창에서 보기' — 이 프로그램 줄을 골라 보여 준다 (체크는 하지 않는다)."""
        self.ensure_loaded()
        self.views.setCurrentIndex(0)
        it = next((i for i in self._all_items() if i.data(0, ROLE).key.lower() == key.lower()), None)
        if it is None:
            return False
        self.search.clear()
        self.tree.setCurrentItem(it)
        self.tree.scrollToItem(it)
        return True

    # ---------- 제거 ----------
    def _delete_pressed(self):
        """Delete 키 (1.6.0): 체크한 프로그램 또는 파란 줄. 지울 수 없는(보호) 것은 뺀다."""
        picked = [p for it in self.tree.selectedItems() if (p := it.data(0, ROLE)) is not None
                  and it.flags() & Qt.ItemFlag.ItemIsUserCheckable]
        sel = util.pick_for_delete(self, self.checked(), picked, "개", "프로그램 제거", key=lambda p: p.key)
        if sel:
            self.uninstall(sel)

    def uninstall(self, items: list[Program]):
        if not items:
            return
        if os.name != "nt":
            QMessageBox.information(self, "프로그램 제거", "프로그램 제거는 윈도우에서만 할 수 있어요.")
            return
        dlg = UninstallDialog(self.s, items, self.reg, self._games(), self.ai, self)
        dlg.moved.connect(self.moved.emit)
        dlg.exec()
        self.reload()

    # ---------- 남은 폴더 ----------
    def find_orphans(self):
        if self._orphan_thread and self._orphan_thread.isRunning():
            return
        self.ensure_loaded()
        self.btn_orphan.setEnabled(False)
        self.btn_orphan_stop.setEnabled(True)
        self.orphan_progress.setRange(0, 0)
        self.orphan_progress.show()
        self.orphan_status.setText("설치 목록·바로가기·서비스를 모으는 중…")
        self._orphan_thread = OrphanThread(self.items, self.reg, [g.path for g in self._games()])
        self._orphan_thread.progress.connect(self._on_orphan_progress)
        self._orphan_thread.done.connect(self._on_orphans)
        self._orphan_thread.failed.connect(lambda m: QMessageBox.critical(self, "오류", m))
        self._orphan_thread.finished.connect(self._on_orphan_finished)
        self._orphan_thread.start()

    def _on_orphan_progress(self, i: int, n: int, path: str):
        self.orphan_progress.setRange(0, max(1, n))
        self.orphan_progress.setValue(i)
        self.orphan_status.setText(f"{i}/{n} 확인 중 · {os.path.basename(path)}")

    def _on_orphan_finished(self):
        self.btn_orphan.setEnabled(True)
        self.btn_orphan_stop.setEnabled(False)
        self.orphan_progress.hide()

    def _on_orphans(self, found):
        if found is None:
            self.orphan_status.setText("중지했어요.")
            return
        self.orphans = found
        total = sum(o.size for o in found)
        self.orphan_status.setText(f"{len(found)}개 · 합계 {fmt.size(total)}" if found else
                                   "남은 폴더를 찾지 못했어요.")
        t = self.otree
        t.blockSignals(True)
        t.setSortingEnabled(False)
        t.clear()
        for o in found:
            it = SortItem([o.name, fmt.size(o.size), fmt.when(o.mtime) if o.mtime else "",
                           "있을 수 있음" if o.save_hint else "", " · ".join(o.notes), o.area])
            it.setData(0, ROLE, o)
            it.setData(1, SORT, o.size)
            it.setData(2, SORT, o.mtime)
            it.setToolTip(0, o.path)
            it.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if o.save_hint:
                it.setForeground(3, QColor("#cf222e"))
                it.setToolTip(3, o.save_hint)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(0, Qt.CheckState.Unchecked)
            t.addTopLevelItem(it)
        t.setSortingEnabled(True)
        t.sortItems(1, Qt.SortOrder.DescendingOrder)
        t.blockSignals(False)
        self.views.setTabText(1, f"남은 폴더 ({len(found):,})")
        self._update_orphan_sel()

    def _orphan_items(self):
        for i in range(self.otree.topLevelItemCount()):
            yield self.otree.topLevelItem(i)

    def _checked_orphans(self) -> list[Orphan]:
        return [it.data(0, ROLE) for it in self._orphan_items() if it.checkState(0) == Qt.CheckState.Checked]

    def _uncheck_orphans(self):
        self.otree.blockSignals(True)
        for it in self._orphan_items():
            it.setCheckState(0, Qt.CheckState.Unchecked)
        self.otree.blockSignals(False)
        self._update_orphan_sel()

    def _update_orphan_sel(self):
        sel = self._checked_orphans()
        self.orphan_sel.setText(f"{len(sel)}개 고름 · {fmt.size(sum(o.size for o in sel))}" if sel else "")
        self.btn_orphan_clean.setEnabled(bool(sel) and not (self._move and self._move.isRunning()))

    def _on_orphan_current(self, item, _prev):
        o = item.data(0, ROLE) if item else None
        if o:
            self.orphanSelected.emit(o)

    def _orphan_delete_pressed(self):
        if self.is_busy():
            return
        picked = [o for it in self.otree.selectedItems() if (o := it.data(0, ROLE)) is not None]
        sel = util.pick_for_delete(self, self._checked_orphans(), picked, "개", "남은 폴더 지우기", key=lambda o: o.path)
        if sel:
            self._clean_orphans(sel)

    def _clean_orphans(self, chosen: list | None = None):
        sel = chosen or self._checked_orphans()
        if not sel:
            return
        saves = [o for o in sel if o.save_hint]
        recent = [o for o in sel if any("최근" in n for n in o.notes)]
        msg = (f"고른 폴더 {len(sel)}개({fmt.size(sum(o.size for o in sel))})를 보관함으로 옮겨요. "
               "[기록] 탭에서 되돌릴 수 있어요.")
        if saves:
            msg += f"\n\n⚠ {len(saves)}개는 게임 세이브가 있을 수 있어요: " + ", ".join(o.name for o in saves[:5])
        if recent:
            msg += f"\n⚠ {len(recent)}개는 최근 30일 안에 바뀐 파일이 있어요 (아직 쓰는 프로그램일 수 있어요)."
        if QMessageBox.question(self, "남은 폴더 지우기", msg + "\n\n지울까요?") != QMessageBox.StandardButton.Yes:
            return
        items = [MoveItem(src=o.path, size=o.size, reason="남은 폴더") for o in sel]
        self.btn_orphan_clean.setEnabled(False)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self._move = MoveThread(self.s, "남은 폴더", items, kind="orphans")
        self._move.done.connect(lambda _b, res: self._on_orphans_moved(sel, res))
        self._move.failed.connect(lambda m: QMessageBox.critical(self, "오류", m))
        self._move.finished.connect(QApplication.restoreOverrideCursor)
        self._move.start()

    def _on_orphans_moved(self, sel: list[Orphan], res):
        failed = {winfs.norm(p) for p, _w in res.failed}
        moved = {winfs.norm(o.path) for o in sel} - failed
        lines = [f"{res.ok}개 폴더를 보관함으로 옮겼어요 ({fmt.size(res.bytes)}). [기록] 탭에서 되돌릴 수 있어요."] \
            if res.ok else ["아무것도 옮기지 못했어요."]
        if res.failed:
            lines.append("옮기지 못한 것:\n" + "\n".join(f"• {p}\n   {why}" for p, why in res.failed[:10]))
            if not uninstall.is_admin():
                lines.append("Program Files·ProgramData 안의 폴더는 관리자 권한이 있어야 옮길 수 있어요.")
        QMessageBox.information(self, "남은 폴더 지우기", "\n\n".join(lines))
        self._on_orphans([o for o in self.orphans if winfs.norm(o.path) not in moved])
        self.cleared.emit("지운 폴더는 [기록]에서 되돌릴 수 있어요.")
        self.moved.emit()

    def stop(self):
        for t in (self._orphan_thread, self._move, self._msi_thread):
            if t and t.isRunning():
                t.requestInterruption()
                t.wait(5000)
        self.reg_view.stop()


# ---------- 오른쪽 패널 ----------
class ProgramPanel(QWidget):
    uninstallOne = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(200)
        self._program: Program | None = None
        self._orphan: Orphan | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        self.heading = QLabel("프로그램 지우기")
        f = self.heading.font()
        f.setPointSizeF(f.pointSizeF() * 1.2)
        f.setBold(True)
        self.heading.setFont(f)
        self.heading.setWordWrap(True)
        lay.addWidget(self.heading)
        self.body = QTextBrowser()
        # 1.1.3: 본문과 아래(버튼·AI) 사이 경계선을 끌어 높이를 바꾼다
        lower = QWidget()
        lower_l = QVBoxLayout(lower)
        lower_l.setContentsMargins(0, 0, 0, 0)
        row = util.FlowLayout()
        self.btn_open = QPushButton("폴더 열기")
        self.btn_open.clicked.connect(self._open)
        self.btn_remove = QPushButton("이것만 제거…")
        self.btn_remove.clicked.connect(lambda: self._program and self.uninstallOne.emit(self._program))
        row.addWidget(self.btn_open)
        row.addWidget(self.btn_remove)
        lower_l.addLayout(row)
        self.ai = AskAIBox()
        lower_l.addWidget(self.ai)
        lower_area = util.scrollable(lower)
        lower_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        lower_area.setMinimumHeight(40)
        self.split = util.vsplit(None, "", self.body, lower_area, stretch=(1, 0))
        lay.addWidget(self.split, 1)
        self.show_empty()

    def show_empty(self, text: str = "왼쪽 목록에서 프로그램이나 폴더를 누르면 여기에 자세한 정보가 나와요."):
        self._program = self._orphan = None
        self.heading.setText("프로그램 지우기")
        self.body.setHtml(f"<p style='color:#57606a'>{html.escape(text)}</p>")
        self.btn_open.hide()
        self.btn_remove.hide()
        self.ai.clear()

    @staticmethod
    def _table(rows) -> str:
        e = html.escape
        return "<table cellspacing='0' cellpadding='2'>" + "".join(
            f"<tr><td style='color:#57606a;padding-right:10px;white-space:nowrap' valign='top'>{e(k)}</td>"
            f"<td>{e(str(v))}</td></tr>" for k, v in rows if v) + "</table>"

    def show_program(self, p: Program):
        self._program, self._orphan = p, None
        e = html.escape
        self.heading.setText(p.name)
        inst = p.install_dir
        rows = [("게시자", p.publisher), ("버전", p.version), ("크기", fmt.size(p.size) if p.size else ""),
                ("설치일", p.install_date), ("설치 위치", inst or "알 수 없음"), ("설치 범위", p.scope_label),
                ("설치 방식", "Windows Installer (MSI)" if p.msi else ""),
                ("제거 명령", p.quiet_uninstall if not p.uninstall else p.uninstall), ("레지스트리", p.key)]
        parts = [self._table(rows)]
        if p.tags:
            parts.append(f"<p><b style='color:#9a6700'>{e(' · '.join(p.tags))}</b></p>")
        if p.notes:
            parts.append("<ul>" + "".join(f"<li>{e(n)}</li>" for n in p.notes) + "</ul>")
        if p.game_paths:
            parts.append("<p>[게임 관리]에서 찾은 게임이 이 폴더에 있어요. 지우기 전에 [게임 관리]에서 세이브를 백업해 두세요.</p>")
        if p.hidden:
            parts.append("<p style='color:#57606a'>윈도우 업데이트·구성요소라서 기본 목록에서는 숨겨요.</p>")
        self.body.setHtml("".join(parts))
        self.btn_open.setText("설치 폴더 열기")
        self.btn_open.setVisible(bool(inst) and os.path.isdir(inst))
        self.btn_remove.setVisible(p.protect != "block" and bool(p.uninstall or p.quiet_uninstall))
        self.ai.set_subject("program", {
            "이름": p.name, "게시자": p.publisher, "버전": p.version, "설치 위치": inst, "설치일": p.install_date,
            "크기": fmt.size(p.size) if p.size else "", "분류": p.tags,
        }, search=f"{p.name} {p.publisher}".strip())

    def show_orphan(self, o: Orphan):
        self._program, self._orphan = None, o
        e = html.escape
        self.heading.setText(o.name)
        rows = [("위치", o.path), ("종류", o.area), ("크기", f"{fmt.size(o.size)} · 파일 {o.files:,}개"),
                ("마지막 수정", fmt.when(o.mtime) if o.mtime else "")]
        parts = [self._table(rows)]
        parts.append("<p>지금 설치된 프로그램·게임·바로가기·서비스 어디에도 이어지지 않는 폴더예요. "
                     "이미 지운 프로그램이 남긴 것일 수 있지만, 설치 없이 쓰는 프로그램이나 게임 세이브일 수도 있어요.</p>")
        if o.save_hint:
            parts.append(f"<p style='color:#cf222e'><b>세이브 주의:</b> {e(o.save_hint)}</p>")
        if o.notes:
            parts.append("<ul>" + "".join(f"<li>{e(n)}</li>" for n in o.notes) + "</ul>")
        self.body.setHtml("".join(parts))
        self.btn_open.setText("폴더 열기")
        self.btn_open.show()
        self.btn_remove.hide()
        self.ai.set_subject("orphan", {
            "폴더 이름": o.name, "경로": o.path, "크기": fmt.size(o.size), "파일 수": f"{o.files:,}",
            "마지막 수정": fmt.when(o.mtime) if o.mtime else "", "실행 파일": "있음" if o.has_exe else "없음",
            "세이브로 보이는 파일": "있음" if o.save_hint else "",
        }, search=f"{o.name} {o.area.split(chr(92))[-1]}")

    def _open(self):
        if self._program and self._program.install_dir:
            util.open_path(self._program.install_dir)
        elif self._orphan:
            util.open_path(self._orphan.path)
