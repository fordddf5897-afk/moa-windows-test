"""기록 탭: 작업별·파일별 되돌리기, 휴지통으로 보내기(Delete), 영구 삭제(Shift+Delete).

- 작업 줄 아래에 파일을 '지금 있는 곳'(보관함·휴지통·영구 삭제·되돌림·다른 폴더·찾을 수 없음)별로 나눠 보여 준다.
- 기록은 지우지 않는다. 휴지통으로 보내거나 영구 삭제해도 줄은 남고 상태만 바뀐다.
- [새로 고침](F5)은 실제 파일과 휴지통을 다시 읽는다: 휴지통을 비웠으면 '영구 삭제', 휴지통에서 꺼냈으면 '보관함'.
- 1.4.0: [되돌리기]는 계산대의 history.restore 주문(모아 기록 화면과 같은 주방 길)으로 한다. 모아가 기록을 바꾸면
  (계산대 changed 알림) 이 화면이 보일 때 새로 고친다. 모아가 시킨 기록 일이 돌 때는 겹쳐 하지 않는다.
"""

from __future__ import annotations

import math
import os
import time

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractSpinBox, QApplication, QComboBox, QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox, QPlainTextEdit,
    QProgressDialog, QPushButton, QTextEdit, QTreeWidget, QVBoxLayout, QWidget,
)

from bangju.core import actlog, fmt
from bangju.core.journal import PLACES, SCREENS, Batch, MoveRow, place_of, screen_of  # noqa: F401 (PLACES·place_of: 예전 이름 그대로)
from bangju.settings import Settings
from bangju.ui import util
from bangju.ui.workers import open_journal, journal_path

def _dlog(msg: str) -> None:
    """지우기 단계 기록 (%APPDATA%\\Bangju\\delete.log). 1.1.2."""
    actlog.write(msg)


KIND = Qt.ItemDataRole.UserRole  # "batch" | "group" | "move"
DATA = Qt.ItemDataRole.UserRole + 1  # 작업 ID | [파일 번호…] | 파일 번호
PATH = Qt.ItemDataRole.UserRole + 2  # 탐색기에서 보여 줄 경로

# 파일이 지금 있는 곳 (PLACES·place_of 는 1.4.0부터 core.journal 에 — 모아 기록 화면과 같이 씀)
PLACE_LABEL = {
    "held": "보관함",
    "bin": "휴지통",
    "purged": "영구 삭제",
    "moved_out": "다른 폴더로 옮김",
    "renamed": "이름 바꿈",
    "restored": "되돌림",
    "missing": "찾을 수 없음",
    "failed": "실패",
}
PLACE_HINT = {
    "held": "[되돌리기]로 원래 위치에 돌려놓을 수 있어요",
    "bin": "윈도우 휴지통에 있어요. 휴지통에서 [복원]하면 보관함으로 돌아와요",
    "purged": "영구 삭제해서 되돌릴 수 없어요",
    "moved_out": "자동 분류로 다른 폴더에 옮긴 파일이에요 (지운 게 아니에요)",
    "renamed": "이름만 바꿨어요. [되돌리기]로 원래 이름으로 돌아가요",
    "restored": "원래 위치에 돌려놓았어요",
    "missing": "직접 지우거나 옮긴 것 같아요. Shift+Delete로 '영구 삭제'로 바꾸거나 기록에서 지울 수 있어요",
    "failed": "처리하지 못했어요",
}
PLACE_COLOR = {
    "held": "#24292f",
    "bin": "#0969da",
    "purged": "#cf222e",
    "moved_out": "#57606a",
    "renamed": "#8250df",
    "restored": "#1a7f37",
    "missing": "#9a6700",
    "failed": "#cf222e",
}
VIEWS = [
    ("all", "전체"),
    ("held", "보관함에 있는 것"),
    ("bin", "휴지통에 있는 것"),
    ("purged", "영구 삭제한 것"),
    ("restored", "되돌린 것"),
    ("moved_out", "다른 폴더로 옮긴 것"),
    ("renamed", "이름 바꾼 것"),
]


class _HistoryKeys(QObject):
    """[기록]이 보이고 이 창에 포커스가 있을 때 Delete·Shift+Delete·F5를 직접 받는다 (1.1.1).

    단축키(QShortcut)를 거치지 않고 키 이벤트를 먼저 가로챈다: ShortcutOverride를 받아 두면 다른 단축키가 먹지 않고
    KeyPress가 그대로 오고, 그때 처리한다. 글을 쓰는 칸(검색 칸 등)에 포커스가 있으면 건드리지 않는다.
    """

    def __init__(self, tab):
        super().__init__(tab)
        self.tab = tab

    def _mine(self) -> bool:
        tab = self.tab
        if not tab.isVisible() or QApplication.activeModalWidget() is not None:
            return False
        fw = QApplication.focusWidget()
        win = tab.window()
        if fw is not None and fw.window() is not win:
            return False
        if fw is None and QApplication.activeWindow() is not win:
            return False
        if isinstance(fw, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox)):
            return False
        if isinstance(fw, QComboBox) and fw.isEditable():
            return False
        return True

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t not in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress):
            return False
        key = ev.key()
        if key not in (Qt.Key.Key_Delete, Qt.Key.Key_F5) or not obj.isWidgetType() or not self._mine():
            return False
        if t == QEvent.Type.ShortcutOverride:
            ev.accept()  # 다른 단축키보다 먼저: KeyPress로 받게
            return True
        if ev.isAutoRepeat():
            return True
        if key == Qt.Key.Key_F5:
            QTimer.singleShot(0, self, self.tab.refresh)
            return True
        shift = bool(ev.modifiers() & Qt.KeyboardModifier.ShiftModifier) or bool(
            QApplication.queryKeyboardModifiers() & Qt.KeyboardModifier.ShiftModifier)
        self.tab.status_key(("Shift+Delete" if shift else "Delete"))
        _dlog(f"키: {'Shift+Delete' if shift else 'Delete'} (고른 줄 {len(self.tab._selected_moves())}개)")  # noqa: SLF001
        QTimer.singleShot(0, self, self.tab._purge_selected if shift else self.tab._recycle_selected)  # noqa: SLF001
        return True


class HistoryTab(QWidget):
    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.s = settings
        self._restore = None  # 1.3.0까지의 웨이터 자리 (창을 닫을 때 보는 곳이 그대로 있게 None 으로 둔다)
        self._job: str | None = None  # 1.4.0: 이 화면이 계산대에 맡긴 되돌리기 일
        self._dlg: QProgressDialog | None = None
        self._seen_stat = None  # 마지막으로 읽은 journal.db (바뀐 시각, 크기)
        self.batches: dict[str, Batch] = {}
        self.moves: dict[str, list[MoveRow]] = {}
        self.move_rows: dict[int, MoveRow] = {}

        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.held = QLabel("")
        f = self.held.font()
        f.setBold(True)
        self.held.setFont(f)
        self.held.setWordWrap(True)
        top.addWidget(self.held, 1)
        top.addWidget(QLabel("보기:"))
        self.view = QComboBox()
        for key, label in VIEWS:
            self.view.addItem(label, key)
        self.view.setToolTip("지금 있는 곳에 따라 골라 볼 수 있어요.")
        self.view.currentIndexChanged.connect(lambda _i: self._fill())
        top.addWidget(self.view)
        # 1.5.1: 어느 화면(탭)에서 한 작업인지로 골라 보기 — 보관함 폴더도 같은 이름으로 나뉜다
        top.addWidget(QLabel("화면:"))
        self.screen = QComboBox()
        self.screen.addItem("모든 화면", "")
        self.screen.setToolTip("[게임 관리]·[중복 찾기]처럼 어느 화면에서 한 작업인지로 골라 봐요.\n"
                               "보관함 폴더도 화면별 → 날짜별로 나뉘어 있어요.")
        self.screen.currentIndexChanged.connect(lambda _i: self._fill())
        top.addWidget(self.screen)
        lay.addLayout(top)
        self.hint = QLabel("")
        self.hint.setStyleSheet("color:#57606a")
        self.hint.setWordWrap(True)
        lay.addWidget(self.hint)

        self.tree = QTreeWidget()
        util.no_delete_key(self.tree, "[기록]은 화면 전체가 Delete·Shift+Delete 를 받는다 (_HistoryKeys)")
        self.tree.setHeaderLabels(["날짜", "작업 / 파일", "파일 수", "용량", "지금 있는 곳", "보관 · 원래 위치"])
        util.drag_select(self.tree)
        self.tree.setAlternatingRowColors(True)
        self.tree.setMinimumHeight(200)
        self.sorter = util.setup_tree(self.tree, {0: 150, 1: 250, 2: 80, 3: 80, 4: 190}, first_desc={0, 2, 3})
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._context_menu)
        self.tree.itemDoubleClicked.connect(self._on_double_click)
        lay.addWidget(self.tree, 1)

        self.btn_all = QPushButton("모두 선택")
        self.btn_all.setToolTip("목록을 모두 골라요. Ctrl·Shift를 누른 채 클릭해도 여러 개를 고를 수 있어요.")
        self.btn_all.clicked.connect(self.tree.selectAll)
        self.btn_restore = QPushButton("되돌리기")
        self.btn_restore.setToolTip("고른 작업이나 파일을 원래 위치로 돌려놓아요.")
        self.btn_recycle = QPushButton("휴지통으로 (Delete)")
        self.btn_recycle.setToolTip("고른 것 중 보관함에 있는 파일을 바로 윈도우 휴지통으로 보내요.")
        self.btn_purge = QPushButton("영구 삭제 (Shift+Delete)")
        self.btn_purge.setStyleSheet("QPushButton { color:#cf222e; }")
        self.btn_purge.setToolTip("고른 것 중 보관함이나 휴지통에 있는 파일을 영구 삭제해요. 되돌릴 수 없어요.\n"
                                  "기록은 지우지 않고 '영구 삭제'로 남겨요.")
        self.btn_forget = QPushButton("기록에서 지우기…")
        self.btn_forget.setToolTip("되돌림·영구 삭제·찾을 수 없음처럼 끝난 기록 줄을 지워요. 파일은 건드리지 않아요.\n"
                                   "보관함·휴지통에 있는 파일의 기록은 지우지 않아요.")
        self.btn_forget.clicked.connect(self._forget_selected)
        self.btn_old = QPushButton("")
        self.btn_folder = QPushButton("보관함 폴더 열기")
        self.btn_folder.setToolTip(f"각 드라이브 맨 위의 {self.s.quarantine_name} 폴더예요.")
        self.btn_bin = QPushButton("휴지통 열기")
        self.btn_bin.setToolTip("윈도우 휴지통을 열어요.")
        self.btn_refresh = QPushButton("새로 고침 (F5)")
        self.btn_refresh.setToolTip("실제 파일과 휴지통을 다시 확인해요.\n"
                                    "휴지통을 비웠으면 '영구 삭제'로, 휴지통에서 꺼냈으면 '보관함'으로 바뀌어요.")
        util.primary(self.btn_restore)
        self.btn_restore.clicked.connect(self._restore_selected)
        self.btn_recycle.clicked.connect(self._recycle_selected)
        self.btn_purge.clicked.connect(self._purge_selected)
        self.btn_old.clicked.connect(self._recycle_old)
        self.btn_folder.clicked.connect(self._open_folder)
        self.btn_bin.clicked.connect(util.open_recycle_bin)
        self.btn_refresh.clicked.connect(self.refresh)
        row = util.FlowLayout(spacing=6)  # 1.1.1: 창이 좁으면 다음 줄로 (화면 폭을 넓히지 않게)
        for b in (self.btn_all, self.btn_restore, self.btn_recycle, self.btn_purge, self.btn_old,
                  self.btn_forget, self.btn_folder, self.btn_bin, self.btn_refresh):
            row.addWidget(b)
        lay.addLayout(row)
        if os.name != "nt":
            self.btn_bin.hide()

        # 키: Delete = 휴지통, Shift+Delete = 영구 삭제, F5 = 새로 고침 (이 화면이 보일 때만)
        # 1.1.1: QShortcut이 사용자 윈도우 PC에서 반응하지 않아서(리눅스 시험에서는 됨) 앱 전체 이벤트 거르개로 직접 받는다.
        self._keys = _HistoryKeys(self)
        QApplication.instance().installEventFilter(self._keys)
        from bangju.engine import counter

        c = counter.instance()
        c.changed.connect(self._on_counter_changed)
        c.jobs.event.connect(self._on_job_event)
        self.refresh()

    def status_key(self, name: str):
        """키를 받았다는 표시 (아래 상태 줄). 키가 안 먹는지 확인할 때 도움이 된다."""
        win = self.window()
        bar = win.statusBar() if hasattr(win, "statusBar") else None
        if bar is not None:
            n = len(self._selected_moves())
            bar.showMessage(f"[기록] {name} 키: 고른 파일 {n:,}개" if n else f"[기록] {name} 키: 먼저 목록에서 줄을 골라 주세요",
                            5000)

    # ---------- 목록 ----------
    def refresh(self):
        """기록을 다시 읽는다. 실제 파일·휴지통과 맞춘 뒤 목록을 채운다."""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            j = open_journal(self.s)
            try:
                self._verified = j.verify()  # 탐색기에서 직접 옮기거나 지운 것, 휴지통을 비운 것
                batches = j.batches()
                self.moves = {b.id: j.moves(b.id) for b in batches}
                held = j.held_by_drive()
            finally:
                j.close()
        finally:
            QApplication.restoreOverrideCursor()
        self._seen_stat = self._journal_stat()
        self.batches = {b.id: b for b in batches}
        self.move_rows = {m.id: m for ms in self.moves.values() for m in ms}
        days = self.s.retention_days
        keys = "고른 파일을 Delete 키로 휴지통에 보내고, Shift+Delete 키로 영구 삭제할 수 있어요. 기록은 지우지 않고 남겨요."
        if self.s.auto_recycle:
            self.hint.setText(
                f"지운 파일은 바로 없어지지 않고 각 드라이브의 보관함({self.s.quarantine_name} 폴더)에 {days}일 동안 있다가 "
                f"자동으로 윈도우 휴지통으로 가요. 그동안은 [되돌리기]로 원래 위치에 돌려놓을 수 있어요.\n" + keys
            )
        else:
            self.hint.setText(
                f"지운 파일은 바로 없어지지 않고 각 드라이브의 보관함({self.s.quarantine_name} 폴더)에 있어요. "
                "[되돌리기]로 원래 위치에 돌려놓을 수 있어요. 보관 기간이 지나도 그대로 둬요(설정에서 바꿀 수 있어요).\n" + keys
            )
        if held:
            text = "보관함에 있는 파일: " + " · ".join(f"{root} {fmt.size(size)}" for root, size in sorted(held.items()))
        else:
            text = "보관함이 비어 있어요."
        if self._verified:
            text += f"  (탐색기·휴지통에서 바뀐 {self._verified:,}개를 반영했어요)"
        self.held.setText(text)
        self._held_roots = sorted(held)
        self._fill_screens()
        self._fill()

    def _fill_screens(self):
        """기록이 있는 화면만 고를 수 있게 (고른 것은 그대로)."""
        have = {screen_of(b.kind) for b in self.batches.values()}
        now = self.screen.currentData() or ""
        self.screen.blockSignals(True)
        self.screen.clear()
        self.screen.addItem("모든 화면", "")
        for name in SCREENS:
            if name in have or name == now:
                self.screen.addItem(name, name)
        self.screen.setCurrentIndex(max(0, self.screen.findData(now)))
        self.screen.blockSignals(False)

    @util.bulk_fill("tree")  # 1.1.3: 큰 목록도 멈추지 않게
    def _fill(self):
        view = self.view.currentData() or "all"
        days = self.s.retention_days
        auto = self.s.auto_recycle
        now = time.time()
        bold = QFont(self.tree.font())
        bold.setBold(True)
        self.tree.clear()
        old = 0
        screen = self.screen.currentData() or ""
        for b in self.batches.values():
            if screen and screen_of(b.kind) != screen:
                continue
            ms = self.moves.get(b.id, [])
            groups: dict[str, list[MoveRow]] = {}
            for m in ms:
                groups.setdefault(place_of(m), []).append(m)
            if view != "all":
                if view not in groups:
                    continue
                groups = {view: groups[view]}
            shown = [m for g in groups.values() for m in g]
            it = util.SortItem(self.tree)
            size = sum(m.size for m in shown)
            util.set_sort_keys(it, {0: b.created, 2: len(shown), 3: size})
            it.setText(0, fmt.when(b.created))
            it.setText(1, b.title)
            it.setToolTip(1, f"[{screen_of(b.kind)}]에서 한 작업이에요.")
            it.setText(2, f"{len(shown):,}개")
            it.setText(3, fmt.size(size))
            order = [p for p in PLACES if p in groups]
            if len(order) == 1:
                it.setText(4, PLACE_LABEL[order[0]])
                it.setForeground(4, QColor(PLACE_COLOR[order[0]]))
            else:
                it.setText(4, " · ".join(f"{PLACE_LABEL[p]} {len(groups[p]):,}" for p in order))
            # 보관 기간: 보관함에 남은 파일 기준
            all_groups = {}
            for m in ms:
                all_groups.setdefault(place_of(m), []).append(m)
            held = [m for m in all_groups.get("held", []) if not m.keep]
            kept = [m for m in all_groups.get("held", []) if m.keep]
            age = b.age_days(now)
            if held:
                when = "오늘" if age < 1 else f"{int(age)}일째"
                if age >= days:
                    it.setText(5, f"{int(age)}일째 · {days}일 지남")
                    it.setForeground(5, util.risk_color("caution"))
                    it.setToolTip(5, "보관 기간이 지났는데 보관함에 남아 있어요.\n"
                                     + ("휴지통이 없는 드라이브(USB 메모리 등)이거나 휴지통보다 큰 파일이면 그대로 둬요.\n"
                                        if auto else "")
                                     + "Delete 키나 [휴지통으로]로 직접 보낼 수 있어요.")
                    old += 1
                elif auto:
                    left = max(1, math.ceil(days - age))
                    it.setText(5, f"{when} · {left}일 뒤 휴지통으로")
                else:
                    it.setText(5, when)
            elif kept:
                it.setText(5, "휴지통에서 꺼냄 · 자동으로 보내지 않아요")
            elif "moved_out" in all_groups:
                it.setText(5, "다른 폴더로 옮김 (보관함 아님)")
            elif "renamed" in all_groups:
                it.setText(5, "이름만 바꿈 (보관함 아님)")
            it.setData(0, KIND, "batch")
            it.setData(0, DATA, b.id)
            for c in (0, 1):
                it.setFont(c, bold)
            for p in order:
                self._add_group(it, p, groups[p])
        self.sorter.apply()
        self.btn_old.setVisible(not auto or old > 0)
        self.btn_old.setEnabled(old > 0)
        self.btn_old.setText(f"{days}일 넘은 것 휴지통으로" + (f" ({old}개)" if old else ""))

    def _add_group(self, parent, place: str, ms: list[MoveRow]):
        color = QColor(PLACE_COLOR[place])
        g = util.SortItem(parent)
        size = sum(m.size for m in ms)
        util.set_sort_keys(g, {2: len(ms), 3: size})
        g.setText(1, f"{PLACE_LABEL[place]} ({len(ms):,}개)")
        g.setText(2, f"{len(ms):,}개")
        g.setText(3, fmt.size(size))
        g.setText(4, PLACE_LABEL[place])
        g.setText(5, PLACE_HINT[place])
        for c in (1, 4):
            g.setForeground(c, color)
        g.setForeground(5, QColor("#57606a"))
        f = QFont(self.tree.font())
        f.setBold(True)
        g.setFont(1, f)
        g.setData(0, KIND, "group")
        g.setData(0, DATA, [m.id for m in ms])
        for m in ms:
            self._add_move(g, m, place, color)
        g.setExpanded(True)

    def _add_move(self, parent, m: MoveRow, place: str, color):
        ch = util.SortItem(parent)
        util.set_sort_keys(ch, {3: m.size})
        label = PLACE_LABEL[place]
        if place == "held" and m.keep:
            label = "보관함 (휴지통에서 꺼냄)"
        if m.is_registry:
            name = f"레지스트리: {m.src.rsplit(chr(92), 1)[-1]}" + (f" → {m.extra}" if m.action == "regvalue" else "")
            ch.setText(1, name)
            ch.setText(5, m.src + (f" → {m.extra}" if m.action == "regvalue" else ""))
            tip = f"레지스트리: {m.src}" + (f"\n값: {m.extra}" if m.extra else "") + f"\n백업(.reg): {m.dst}"
        else:
            ch.setText(1, os.path.basename(m.src))
            ch.setText(3, fmt.size(m.size))
            if place == "moved_out":
                ch.setText(5, f"→ {os.path.dirname(m.dst)}")
            elif place == "renamed":
                ch.setText(1, os.path.basename(m.dst))
                ch.setText(5, f"원래 이름: {os.path.basename(m.src)}  ·  {os.path.dirname(m.src)}")
            else:
                ch.setText(5, m.src)
            where = "옮긴 곳" if m.action == "move" else "보관함"
            tip = f"원래 위치: {m.src}\n{where}: {m.dst}"
        if m.note:
            tip += f"\n{m.note}"
        ch.setText(4, label)
        ch.setForeground(4, color)
        ch.setToolTip(1, tip)
        ch.setToolTip(5, tip)
        ch.setData(0, KIND, "move")
        ch.setData(0, DATA, m.id)
        ch.setData(0, PATH, m.dst if place in ("held", "moved_out", "renamed") else m.src)

    def _selected_moves(self) -> list[MoveRow]:
        """고른 줄을 파일로 풀어서 돌려준다 (작업 줄 = 보이는 파일 전부, 묶음 줄 = 그 묶음)."""
        ids: list[int] = []
        seen: set[int] = set()

        def add(i):
            if i not in seen:
                seen.add(i)
                ids.append(i)

        for it in self.tree.selectedItems():
            kind = it.data(0, KIND)
            if kind == "move":
                add(it.data(0, DATA))
            elif kind == "group":
                for i in it.data(0, DATA):
                    add(i)
            elif kind == "batch":
                for gi in range(it.childCount()):
                    for i in it.child(gi).data(0, DATA) or []:
                        add(i)
        return [self.move_rows[i] for i in ids if i in self.move_rows]

    # ---------- 모아·계산대와 같이 ----------
    @staticmethod
    def _journal_stat():
        try:
            st = os.stat(journal_path())
            return st.st_mtime_ns, st.st_size
        except OSError:
            return None

    def _on_counter_changed(self, what: str):
        """기록이 바뀌었다는 알림: 이 화면이 보이고, 마지막으로 읽은 뒤에 기록 파일이 바뀌었으면 새로 고친다
        (이 화면이 스스로 바꾸고 새로 고친 것은 건너뛴다. 안 보일 때는 화면을 열 때 새로 고친다)."""
        if what != "history" or self._job or not self.isVisible():
            return
        if self._journal_stat() != self._seen_stat:
            self.refresh()

    def _history_job_busy(self, title: str) -> bool:
        """계산대에서 기록 일(되돌리기·휴지통으로 — 모아가 시킨 것일 수 있음)이 돌고 있으면 알리고 True."""
        from bangju.engine import counter

        j = counter.instance().jobs.running("history")
        if j is None:
            return False
        QMessageBox.information(self, title, f"지금 기록 일({j.item.title})을 하는 중이에요. "
                                             "모아에서 시킨 일일 수도 있어요. 끝난 뒤에 다시 해 주세요.")
        return True

    # ---------- 되돌리기 ----------
    def _restore_selected(self):
        ms = [m for m in self._selected_moves() if m.state == "moved"]
        if not ms:
            QMessageBox.information(
                self, "되돌리기",
                "되돌릴 파일을 목록에서 골라 주세요. 보관함이나 다른 폴더에 있는 파일만 되돌릴 수 있어요.\n\n"
                "휴지통에 있는 파일은 윈도우 휴지통에서 [복원]하면 보관함으로 돌아와요. "
                "그다음 [새로 고침] → [되돌리기]를 누르면 원래 위치로 가요.")
            return
        size = sum(m.size for m in ms)
        ans = QMessageBox.question(
            self, "되돌리기",
            f"파일 {len(ms):,}개({fmt.size(size)})를 원래 위치로 되돌릴까요?\n"
            "원래 위치에 같은 이름의 파일이 생겼으면 이름 뒤에 (1)을 붙여 되돌려요.",
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        # 1.4.0: RestoreThread(이 화면만의 웨이터) 대신 계산대 주문 — 모아 기록 화면과 같은 주방 길, 같은 결과
        from bangju.engine import MenuError, counter, menu

        c = counter.instance()
        item = menu.items()["history.restore"]
        try:
            job = c.jobs.start(item, item.pre({"moves": [m.id for m in ms], "confirmed": True}))
        except MenuError as e:
            QMessageBox.information(self, "되돌리기", e.message)
            return
        self._job = job.id
        dlg = QProgressDialog("원래 위치로 되돌리는 중…", "", 0, max(len(ms), 1), self)
        dlg.setCancelButton(None)
        dlg.setWindowTitle("되돌리는 중")
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setMinimumDuration(300)
        self._dlg = dlg

    def _on_job_event(self, ev: dict):
        if not self._job or ev.get("job") != self._job:
            return
        kind = ev.get("event")
        dlg = self._dlg
        if kind == "job.progress":
            if dlg is not None:
                dlg.setMaximum(max(int(ev.get("total") or 0), 1))
                dlg.setValue(int(ev.get("done") or 0))
            return
        if kind not in ("job.done", "job.failed"):
            return
        self._job, self._dlg = None, None
        if dlg is not None:
            dlg.close()
        if not self.window().isVisible():
            return  # 창을 닫은 뒤에 끝났다 (계산대가 일을 마칠 때까지 남아 있던 것) — 알림 창은 띄우지 않는다
        self.refresh()
        if kind == "job.done":
            self._on_restored(ev.get("result"))
        else:
            err = ev.get("error") or {}
            if err.get("code") == "bad_args":
                QMessageBox.information(self, "되돌리기", err.get("message", ""))
            else:
                QMessageBox.critical(self, "오류", err.get("message") or "되돌리는 중 오류가 났어요.")

    def _on_restored(self, res):
        """res: history.restore 결과 {ok, bytes, failed:[{path, why}], failed_count, notes, notes_count}."""
        if not res:
            return
        msg = f"파일 {res['ok']:,}개({fmt.size(res['bytes'])})를 원래 위치로 되돌렸어요."
        if res.get("notes"):
            msg += "\n\n" + "\n".join(f"• {n['why']}" for n in res["notes"][:10])
        if res.get("failed"):
            msg += f"\n\n되돌리지 못한 파일 {res.get('failed_count', len(res['failed'])):,}개:\n" + "\n".join(
                f"• {f['path']}\n   {f['why']}" for f in res["failed"][:15]
            )
        QMessageBox.information(self, "되돌리기 끝", msg)

    # ---------- 휴지통으로 보내기 (Delete) ----------
    def _recycle(self, ms: list[MoveRow], title: str):
        if self._history_job_busy(title):
            return
        sel = ms
        ms = [m for m in sel if place_of(m) == "held"]
        if not ms:
            if any(place_of(m) == "bin" for m in sel):
                # 1.1: 휴지통에 있는 것에 Delete를 누르면 영구 삭제할지 묻는다 (Shift+Delete가 안 먹는 키보드도 있어서)
                ans = QMessageBox.question(
                    self, title, "고른 파일은 이미 휴지통에 있어요.\n\n휴지통에서 영구 삭제할까요? "
                    "(다음 창에서 한 번 더 확인해요)")
                if ans == QMessageBox.StandardButton.Yes:
                    self._purge_selected()
                return
            if any(place_of(m) in ("moved_out", "renamed") for m in sel):
                why = "자동 분류로 옮기거나 이름만 바꾼 파일은 지운 게 아니라서 휴지통으로 보내지 않아요."
            else:
                why = "보관함에 있는 파일을 목록에서 골라 주세요."
            QMessageBox.information(self, title, why)
            return
        size = sum(m.size for m in ms)
        ans = QMessageBox.question(
            self, title,
            f"보관함의 파일 {len(ms):,}개({fmt.size(size)})를 지금 윈도우 휴지통으로 보낼까요?\n\n"
            "휴지통에서는 [복원]으로 꺼낼 수 있어요. 꺼내면 보관함으로 돌아와요.\n"
            "휴지통에 들어가지 않는 큰 파일이면 윈도우가 '영구 삭제' 경고를 띄워요. "
            "그때 [아니요]를 누르면 그 파일은 보관함에 그대로 남아요.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        j = open_journal(self.s)
        try:
            r = j.recycle_moves(ms)
        finally:
            j.close()
            QApplication.restoreOverrideCursor()
        msg = f"파일 {r.ok:,}개({fmt.size(r.bytes)})를 휴지통으로 보냈어요."
        _dlog(f"휴지통으로 보내기: {len(ms)}개 중 {r.ok}개, 실패 {len(r.failed)}개 "
              + "; ".join(f"{p} ({why})" for p, why in r.failed[:5]))
        if r.failed:
            msg += f"\n\n보내지 못한 파일 {len(r.failed):,}개:\n" + "\n".join(
                f"• {p}\n   {why}" for p, why in r.failed[:15]
            )
            QMessageBox.information(self, title, msg)
        self.refresh()
        self._status(msg.split("\n")[0])

    def _recycle_selected(self):
        # 1.1: Shift를 누른 채인데 Delete로 들어오는 경우(숫자 키패드의 Del 등)도 영구 삭제로
        if QApplication.queryKeyboardModifiers() & Qt.KeyboardModifier.ShiftModifier:
            self._purge_selected()
            return
        self._recycle(self._selected_moves(), "휴지통으로 보내기")

    def _recycle_old(self):
        now = time.time()
        screen = self.screen.currentData() or ""  # 1.5.1: 화면을 골라 두었으면 보이는 것만
        ms = [
            m for b in self.batches.values()
            if b.age_days(now) >= self.s.retention_days and (not screen or screen_of(b.kind) == screen)
            for m in self.moves.get(b.id, []) if place_of(m) == "held" and not m.keep
        ]
        self._recycle(ms, "휴지통으로 보내기")

    # ---------- 영구 삭제 (Shift+Delete) ----------
    def _purge_selected(self):
        if self._history_job_busy("영구 삭제"):
            return
        sel = self._selected_moves()
        ms = [m for m in sel if place_of(m) in ("held", "bin")]
        lost = [m for m in sel if place_of(m) == "missing"]
        _dlog(f"영구 삭제 시작: 고른 줄 {len(sel)}개 (보관함·휴지통 {len(ms)}개, 찾을 수 없음 {len(lost)}개) "
              + "; ".join(f"#{m.id} {place_of(m)}" for m in sel[:20]))
        if lost and not ms:
            self._mark_lost(lost)
            return
        if not ms:
            if any(place_of(m) in ("moved_out", "renamed") for m in sel):
                why = "자동 분류로 옮기거나 이름만 바꾼 파일은 지운 게 아니라서 영구 삭제하지 않아요."
            elif any(place_of(m) == "purged" for m in sel):
                why = "고른 파일은 이미 영구 삭제했어요."
            else:
                why = "보관함이나 휴지통에 있는 파일을 목록에서 골라 주세요."
            QMessageBox.information(self, "영구 삭제", why)
            return
        n_held = sum(1 for m in ms if place_of(m) == "held")
        n_bin = len(ms) - n_held
        size = sum(m.size for m in ms)
        where = " · ".join(t for t in (f"보관함에서 {n_held:,}개" if n_held else "",
                                       f"휴지통에서 {n_bin:,}개" if n_bin else "") if t)
        text = (f"파일 {len(ms):,}개({fmt.size(size)})를 영구 삭제할까요?\n({where})\n\n"
                "영구 삭제한 파일은 휴지통에도 남지 않아서 되돌릴 수 없어요.\n"
                "기록은 지우지 않고 '영구 삭제'로 남겨요.")
        if any(m.is_registry for m in ms):
            text += "\n\n레지스트리 백업(.reg)도 지워져서, 그 레지스트리는 더 이상 되돌릴 수 없어요."
        if lost:
            text += f"\n\n'찾을 수 없음' {len(lost):,}개는 파일이 이미 없어서 기록만 '영구 삭제'로 바꿔요."
        box = QMessageBox(QMessageBox.Icon.Warning, "영구 삭제", text, parent=self)
        yes = box.addButton("영구 삭제", QMessageBox.ButtonRole.DestructiveRole)
        no = box.addButton("취소", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(no)
        util.mark_clicks(yes)
        box.exec()
        confirmed = util.clicked_is(box, yes)
        _dlog(f"확인 창: {'영구 삭제' if confirmed else '취소'} (누른 버튼: {box.clickedButton().text() if box.clickedButton() else '없음'})")
        if not confirmed:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        j = open_journal(self.s)
        j.log = _dlog
        try:
            r = j.purge_moves(ms)
            if lost:
                j.mark_purged(lost)
        except Exception as e:  # noqa: BLE001 - 무슨 일인지 기록에 남기고 알린다
            _dlog(f"  오류: {e!r}")
            raise
        finally:
            j.close()
            QApplication.restoreOverrideCursor()
        msg = f"파일 {r.ok:,}개({fmt.size(r.bytes)})를 영구 삭제했어요."
        if r.failed:
            msg += f"\n\n지우지 못한 파일 {len(r.failed):,}개:\n" + "\n".join(
                f"• {p}\n   {why}" for p, why in r.failed[:15]
            )
        if r.notes:
            msg += "\n\n" + "\n".join(f"• {why}" for _p, why in r.notes[:10])
        if r.failed or r.notes or not r.ok:
            msg += f"\n\n자세한 과정은 이 파일에 남겼어요:\n{actlog.log_path()}"
        # 1.1.2: 된 것도 안 된 것도 창으로 알려 준다 (예전에는 된 것은 아래 상태 줄에만 나와서 놓치기 쉬웠다)
        (QMessageBox.warning if r.failed or not r.ok else QMessageBox.information)(self, "영구 삭제", msg)
        self.refresh()
        self._status(msg.split("\n")[0])

    def _mark_lost(self, lost: list[MoveRow]):
        if self._history_job_busy("영구 삭제로 바꾸기"):
            return
        ans = QMessageBox.question(
            self, "영구 삭제로 바꾸기",
            f"'찾을 수 없음' 파일 {len(lost):,}개를 '영구 삭제'로 바꿀까요?\n\n"
            "탐색기에서 직접 지웠거나 예전에 비운 파일이라 이미 없어요. 기록만 바뀌어요.",
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        j = open_journal(self.s)
        try:
            n = j.mark_purged(lost)
        finally:
            j.close()
        self.refresh()
        self._status(f"{n:,}개를 '영구 삭제'로 바꿨어요.")

    # ---------- 기록 지우기 ----------
    def _forget_selected(self):
        if self._history_job_busy("기록에서 지우기"):
            return
        sel = self._selected_moves()
        if not sel:
            QMessageBox.information(self, "기록에서 지우기", "지울 기록을 목록에서 골라 주세요.")
            return
        keep = [m for m in sel if place_of(m) in ("held", "bin")]
        ok = [m for m in sel if place_of(m) not in ("held", "bin")]
        if not ok:
            QMessageBox.information(
                self, "기록에서 지우기",
                "보관함이나 휴지통에 있는 파일은 기록을 지울 수 없어요. 기록이 없으면 되돌릴 길이 없어지거든요.\n"
                "먼저 Delete(휴지통)나 Shift+Delete(영구 삭제)로 처리하거나 [되돌리기]를 해 주세요.")
            return
        text = (f"고른 기록 {len(ok):,}줄을 지울까요?\n\n"
                "기록만 지우고 파일은 건드리지 않아요. 지운 기록은 다시 살릴 수 없어요.")
        moved_out = sum(1 for m in ok if place_of(m) in ("moved_out", "renamed"))
        if moved_out:
            text += (f"\n\n옮기거나 이름을 바꾼 파일 {moved_out:,}개는 기록을 지우면 "
                     "앱에서 되돌릴 수 없어요 (파일은 그대로 있어요).")
        if keep:
            text += f"\n\n보관함·휴지통에 있는 {len(keep):,}개는 기록을 남겨 둬요."
        box = QMessageBox(QMessageBox.Icon.Question, "기록에서 지우기", text, parent=self)
        yes = box.addButton("기록 지우기", QMessageBox.ButtonRole.AcceptRole)
        no = box.addButton("취소", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(no)
        util.mark_clicks(yes)
        box.exec()
        if not util.clicked_is(box, yes):
            return
        j = open_journal(self.s)
        try:
            n = j.forget(ok)
        finally:
            j.close()
        self.refresh()
        self._status(f"기록 {n:,}줄을 지웠어요.")

    # ---------- 기타 ----------
    def _status(self, text: str):
        win = self.window()
        if hasattr(win, "statusBar"):
            win.statusBar().showMessage(text, 8000)

    def _open_folder(self):
        roots = getattr(self, "_held_roots", [])
        paths = [os.path.join(r, self.s.quarantine_name) for r in roots]
        paths = [p for p in paths if os.path.isdir(p)]
        screen = self.screen.currentData() or ""  # 1.5.1: 화면을 골라 두었으면 그 화면 폴더로
        if screen:
            paths = [os.path.join(p, screen) if os.path.isdir(os.path.join(p, screen)) else p for p in paths]
        if not paths:
            QMessageBox.information(self, "보관함", "아직 보관함 폴더가 없어요.")
            return
        if len(paths) == 1:
            util.open_path(paths[0])
            return
        menu = QMenu(self)
        for p in paths:
            menu.addAction(p, lambda p=p: util.open_path(p))
        menu.exec(self.btn_folder.mapToGlobal(self.btn_folder.rect().bottomLeft()))

    def _context_menu(self, pos):
        item = self.tree.itemAt(pos)
        if not item:
            return
        if not item.isSelected():
            self.tree.clearSelection()
            item.setSelected(True)
        ms = self._selected_moves()
        places = {place_of(m) for m in ms}
        menu = QMenu(self)
        a = menu.addAction("되돌리기", self._restore_selected)
        a.setEnabled(bool(places & {"held", "moved_out", "renamed"}))
        a = menu.addAction("휴지통으로 보내기\tDelete", self._recycle_selected)
        a.setEnabled("held" in places)
        a = menu.addAction("영구 삭제…\tShift+Delete", self._purge_selected)
        a.setEnabled(bool(places & {"held", "bin"}))
        if "missing" in places:
            menu.addAction("'영구 삭제'로 바꾸기 (찾을 수 없는 파일)…", lambda: self._mark_lost(
                [m for m in ms if place_of(m) == "missing"]))
        a = menu.addAction("기록에서 지우기…", self._forget_selected)
        a.setEnabled(bool(places - {"held", "bin"}))
        menu.addSeparator()
        path = item.data(0, PATH)
        if path and os.path.exists(path):
            menu.addAction("폴더에서 보기", lambda: util.reveal(path))
        if "bin" in places and os.name == "nt":
            menu.addAction("윈도우 휴지통 열기", util.open_recycle_bin)
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _on_double_click(self, item, _column):
        """파일 줄을 더블클릭하면 지금 있는 위치를 탐색기에서 보여 준다 (휴지통에 있으면 휴지통을 연다)."""
        if item.data(0, KIND) != "move":
            return  # 작업·묶음 줄은 펼치기/접기만
        m = self.move_rows.get(item.data(0, DATA))
        if m and place_of(m) == "bin":
            util.open_recycle_bin()
            return
        path = item.data(0, PATH)
        if path:
            util.reveal(path)

    def is_busy(self) -> bool:
        return bool(self._job)
