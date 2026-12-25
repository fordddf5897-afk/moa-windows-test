"""폴더 정리 탭: 하위 폴더 풀기 · 찌꺼기·깨진 파일 찾기."""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QMenu, QMessageBox, QProgressBar, QProgressDialog, QPushButton, QRadioButton, QSpinBox,
    QTabWidget, QTreeWidget, QVBoxLayout, QWidget,
)

from bangju.core import fmt, folders, junk, winfs
from bangju.core.journal import MoveItem
from bangju.core.scanner import Cancelled
from bangju.engine.menu.junk import downloads_folder, find as find_junk, options_of
from bangju.engine.menu.unwrap import CHILD_LIMIT, judge, read as read_subfolders
from bangju.settings import Settings
from bangju.ui import util
from bangju.ui.workers import MoveThread, open_journal

ROLE = Qt.ItemDataRole.UserRole


def _grey(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setWordWrap(True)
    lab.setStyleSheet("color:#57606a")
    return lab


# ---------- 스레드 ----------
class ListThread(QThread):
    progress = Signal(str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, s: Settings, parent_dir: str, mode: str):
        super().__init__()
        self.s = s
        self.parent_dir = parent_dir
        self.mode = mode

    def run(self):
        try:
            res = read_subfolders(self.s, self.parent_dir, self.mode, self.isInterruptionRequested,
                                  lambda name: self.progress.emit(f"'{name}' 안을 살펴보는 중…"))  # 1.21.0: 모아와 같은 것
            self.done.emit(res)
        except Cancelled:
            self.failed.emit("중지했어요.")
        except folders.UnwrapError as e:
            self.failed.emit(str(e))
        except Exception as e:  # noqa: BLE001
            self.failed.emit(f"폴더를 살펴보는 중 오류가 났어요: {e}")


class UnwrapThread(QThread):
    progress = Signal(int, int)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, s: Settings, parent_dir: str, subs: list, mode: str):
        super().__init__()
        self.s = s
        self.parent_dir = parent_dir
        self.subs = subs
        self.mode = mode

    def run(self):
        try:
            folders.judge_all(self.subs, judge(self.s), (self.mode,))  # 불러온 뒤에 프로그램을 켰을 수도 있다 (1.21.0)
            stay = [(sf.path, sf.warning(self.mode)) for sf in self.subs if sf.level(self.mode) == "block"]
            self.subs = [sf for sf in self.subs if sf.level(self.mode) != "block"]
            j = open_journal(self.s)
            try:
                out = folders.run_unwrap(j, self.parent_dir, self.subs, self.mode,
                                         lambda d, t: self.progress.emit(d, t), self.isInterruptionRequested)
            finally:
                j.close()
            out.folders_left += stay
            self.done.emit(out)
        except Exception as e:  # noqa: BLE001
            self.failed.emit(f"폴더를 푸는 중 오류가 났어요: {e}")


class JunkThread(QThread):
    progress = Signal(str, int, int)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, opts: junk.JunkOptions):
        super().__init__()
        self.opts = opts

    def run(self):
        try:
            self.done.emit(find_junk(self.opts, self.isInterruptionRequested, lambda t, d, m: self.progress.emit(t, d, m)))
        except Cancelled:
            self.failed.emit("중지했어요.")
        except Exception as e:  # noqa: BLE001
            self.failed.emit(f"찾는 중 오류가 났어요: {e}")


class FixThread(QThread):
    """확장자 고치기 (1.15.0)."""

    progress = Signal(int, int)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, s: Settings, items: list):
        super().__init__()
        self.s = s
        self.items = items

    def run(self):
        from bangju.core import gamecache, renamer

        try:
            j = open_journal(self.s)
            try:
                guard = renamer.Guard(self.s.quarantine_name, gamecache.folders())
                _plans, res = junk.fix_ext(self.items, j, guard.block, lambda d, t: self.progress.emit(d, t))
            finally:
                j.close()
            self.done.emit(res)
        except Exception as e:  # noqa: BLE001
            self.failed.emit(f"확장자를 고치는 중 오류가 났어요: {e}")


# ---------- 하위 폴더 풀기 ----------
class UnwrapPage(QWidget):
    moved = Signal()

    def __init__(self, s: Settings, parent=None):
        super().__init__(parent)
        self.s = s
        self.result: folders.ListResult | None = None
        self._list: ListThread | None = None
        self._run: UnwrapThread | None = None
        self._preselect: set[str] | None = None
        self._closed = False  # 창을 닫은 뒤에는 다시 읽지 않는다 (1.21.0)
        self._checking = False  # 지워도 되는지 확인하는 중 (1.21.0)
        self._hold_job: str | None = None
        self._watching = False
        lay = QVBoxLayout(self)

        lay.addWidget(_grey(
            "여러 하위 폴더 안에 든 것을 <b>한 번에 바깥(한 칸 위)으로</b> 꺼내요. "
            "예: 다운로드\\영화A\\영화A.mkv → 다운로드\\영화A.mkv. "
            "다 꺼내서 빈 하위 폴더는 보관함으로 옮기고, 이름이 겹치면 덮어쓰지 않고 '이름 (1)'로 바꿔요. "
            "[기록] 탭에서 한 번에 되돌릴 수 있어요. "
            "필요 없는 하위 폴더는 [선택한 폴더 지우기…]로 통째로 보관함에 옮길 수도 있어요."))

        top = util.Responsive(spacing=6)  # 1.1.2: 좁으면 이름표를 위 줄로
        top.add(QLabel("하위 폴더가 들어 있는 폴더"))
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        self.parent_edit = QLineEdit()
        self.parent_edit.setPlaceholderText(f"예: {downloads_folder()}")
        self.parent_edit.setText(self.s.unwrap_folder)  # 1.21.0: 마지막에 본 폴더 (모아와 같이 쓴다)
        self.parent_edit.returnPressed.connect(lambda: self.load())
        row.addWidget(self.parent_edit, 1)
        b = QPushButton("찾아보기…")
        b.clicked.connect(self._browse)
        row.addWidget(b)
        self.btn_load = QPushButton("불러오기")
        util.primary(self.btn_load)
        self.btn_load.clicked.connect(lambda: self.load())
        row.addWidget(self.btn_load)
        self.btn_stop = QPushButton("중지")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(lambda: self._list and self._list.requestInterruption())
        row.addWidget(self.btn_stop)
        top.add(row, 1)
        lay.addWidget(top)

        mrow = util.FlowLayout(spacing=12)  # 1.1.1: 좁으면 다음 줄로
        # 1.1.2: 버튼 글은 짧게, 설명은 아래 줄(좁으면 줄을 바꿈)로
        self.mode_one = QRadioButton("한 단계만 풀기")
        self.mode_one.setToolTip("바로 안의 파일·폴더를 그대로 꺼내요")
        self.mode_flat = QRadioButton("파일만 모두 꺼내기")
        self.mode_flat.setToolTip("안쪽 깊은 곳의 파일까지 꺼내고, 폴더 구조는 없애요")
        grp = QButtonGroup(self)
        grp.addButton(self.mode_one)
        grp.addButton(self.mode_flat)
        (self.mode_flat if self.s.unwrap_mode == "flat" else self.mode_one).setChecked(True)
        self.mode_one.toggled.connect(self._on_mode)
        mrow.addWidget(self.mode_one)
        mrow.addWidget(self.mode_flat)
        lay.addLayout(mrow)
        lay.addWidget(util.fluid(_grey("한 단계만 풀기: 바로 안의 파일·폴더를 그대로 꺼내요. · "
                                       "파일만 모두 꺼내기: 안쪽 깊은 곳의 파일까지 꺼내고, 폴더 구조는 없애요.")))

        srow = QHBoxLayout()
        self.status = _grey("폴더를 고르고 [불러오기]를 누르면 하위 폴더와 그 안에서 꺼낼 파일을 먼저 보여 줘요. 이때는 아무것도 옮기지 않아요.")
        srow.addWidget(self.status, 1)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setMaximumWidth(160)
        self.progress.setMaximumHeight(10)
        self.progress.setTextVisible(False)
        self.progress.hide()
        srow.addWidget(self.progress)
        lay.addLayout(srow)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["하위 폴더 / 안에 든 것", "파일", "크기", "수정한 날짜", "꺼낸 뒤 이름 · 참고"])
        self.tree.setAlternatingRowColors(True)
        self.tree.setMinimumHeight(220)
        self.sorter = util.setup_tree(self.tree, {0: 320, 1: 70, 2: 80, 3: 125}, first_desc={1, 2, 3})
        self.tree.itemChanged.connect(self._on_item_changed)
        self.tree.itemDoubleClicked.connect(self._on_double)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        util.delete_key(self.tree, self._delete_pressed, util.FILES_TIP)  # 1.6.0
        util.drag_select(self.tree)
        lay.addWidget(self.tree, 1)

        left = []
        for text, on in (("모두 선택", True), ("모두 해제", False)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, v=on: self._check_all(v))
            left.append(b)
        self.sel_label = QLabel("")
        self.btn_del = QPushButton("선택한 폴더 지우기…")
        self.btn_del.setToolTip("고른 하위 폴더를 통째로 보관함으로 옮겨요. [기록] 탭에서 되돌릴 수 있어요.")
        self.btn_del.setEnabled(False)
        self.btn_del.clicked.connect(lambda: self._confirm_delete())
        self.btn_run = QPushButton("선택한 폴더 풀기…")
        util.primary(self.btn_run)
        self.btn_run.setEnabled(False)
        self.btn_run.clicked.connect(self._confirm_and_run)
        lay.addWidget(util.action_row(left, self.sel_label, [self.btn_del, self.btn_run]))

    # ----- 바깥에서 부르기 -----
    def open(self, parent_dir: str, preselect: list[str] | None = None):
        """parent_dir를 불러온다. preselect가 있으면 그 하위 폴더만 체크한다.

        탐색기에서 폴더 여러 개를 골라 '이 폴더 풀기'를 누르면 폴더마다 따로 불린다:
        같은 곳을 이미 불러왔으면 체크만 더한다.
        """
        parent_dir = os.path.normpath(parent_dir)
        same = self.result and winfs.norm(self.result.parent) == winfs.norm(parent_dir)
        loading = self._list and self._list.isRunning() and winfs.norm(self._list.parent_dir) == winfs.norm(parent_dir)
        if preselect and (same or loading) and not self.is_busy_running():
            keys = {winfs.norm(p) for p in preselect}
            if loading:
                self._preselect = (self._preselect or set()) | keys
                return
            self.tree.blockSignals(True)
            for it in self._folder_items():
                if self._can(it) and winfs.norm(it.data(0, ROLE).path) in keys:
                    it.setCheckState(0, Qt.CheckState.Checked)
            self.tree.blockSignals(False)
            self._refresh_names()
            return
        if self.is_busy():
            QMessageBox.information(self, "하위 폴더 풀기", "진행 중인 작업이 끝난 뒤에 다시 해 주세요.")
            return
        self.parent_edit.setText(parent_dir)
        self._preselect = {winfs.norm(p) for p in preselect} if preselect else None
        self.load(keep_preselect=True)

    def is_busy_running(self) -> bool:
        return bool(self._run and self._run.isRunning()) or self._checking or bool(self._hold_job)

    def is_busy(self) -> bool:
        return bool(self._list and self._list.isRunning()) or self.is_busy_running()

    def stop(self):
        self._closed = True
        for t in (self._list, self._run):
            if t and t.isRunning():
                t.requestInterruption()
                t.wait(5000)

    # ----- 불러오기 -----
    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "하위 폴더가 들어 있는 폴더 고르기",
                                             self.parent_edit.text() or downloads_folder())
        if d:
            self.parent_edit.setText(os.path.normpath(d))
            self.load()

    def mode(self) -> str:
        return "flat" if self.mode_flat.isChecked() else "one"

    def load(self, keep_preselect: bool = False):
        if self.is_busy() or self._closed:
            return
        if not keep_preselect:
            self._preselect = None
        path = self.parent_edit.text().strip().strip('"')
        if not path:
            QMessageBox.information(self, "하위 폴더 풀기", "먼저 하위 폴더가 들어 있는 폴더를 골라 주세요.")
            return
        path = os.path.normpath(path)
        self.parent_edit.setText(path)
        self.tree.clear()
        self.result = None
        self._update_sel()
        self.progress.show()
        self.status.setText("하위 폴더를 살펴보는 중…")
        self.btn_load.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self._list = ListThread(self.s, path, self.mode())
        self._list.progress.connect(self.status.setText)
        self._list.done.connect(self._on_listed)
        self._list.failed.connect(self._on_list_failed)
        self._list.finished.connect(self._on_list_finished)
        self._list.start()

    def _on_list_finished(self):
        self.progress.hide()
        self.btn_load.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self._update_sel()

    def _on_list_failed(self, msg: str):
        self.status.setText(msg)

    def _on_listed(self, res: folders.ListResult):
        self.result = res
        if self.s.unwrap_folder != res.parent:
            self.s.unwrap_folder = res.parent
            self.s.save()
        if self.mode() == "flat" and res.mode != "flat":  # 읽는 동안 방식을 바꿨으면 다시 읽는다
            from PySide6.QtCore import QTimer

            QTimer.singleShot(0, self, lambda: self.load(keep_preselect=True))
            return
        self._fill()
        parts = [f"하위 폴더 {len(res.folders):,}개"]
        if res.skipped:
            parts.append(f"건너뛴 폴더 {len(res.skipped)}개 (바로가기·숨김·손대지 않을 폴더 등)")
        if res.errors:
            parts.append(f"읽지 못한 곳 {len(res.errors)}개")
        if not res.folders:
            parts = ["풀 하위 폴더가 없어요"] + parts[1:]
        self.status.setText(" · ".join(parts))

    @util.bulk_fill("tree")  # 1.1.3: 큰 목록도 멈추지 않게
    def _fill(self):
        mode = self.mode()
        self.tree.blockSignals(True)
        self.tree.clear()
        bold = QFont(self.tree.font())
        bold.setBold(True)
        pre = self._preselect
        for sf in self.result.folders if self.result else []:
            it = util.SortItem(self.tree)
            util.set_sort_keys(it, {1: sf.files, 2: sf.size, 3: sf.mtime})
            it.setText(0, sf.name)
            it.setFont(0, bold)
            it.setText(1, f"{sf.files:,}")
            it.setText(2, fmt.size(sf.size))
            it.setText(3, fmt.when(sf.mtime))
            it.setToolTip(0, sf.path)
            it.setData(0, ROLE, sf)
            can = sf.level(mode) != "block"  # 못 푸는 폴더는 체크 칸이 없고 이유만 보여 준다 (1.21.0)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable if can else it.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
            # 처음에는 아무것도 체크하지 않는다 (풀기·지우기 둘 다 하는 목록이라 조심). 탐색기에서 고른 폴더만 체크
            on = (winfs.norm(sf.path) in pre) if pre is not None else False
            if can:
                it.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            kids = sf.children(mode)
            for c in kids[:CHILD_LIMIT]:
                ci = util.SortItem(it)
                util.set_sort_keys(ci, {2: c.size})
                ci.setText(0, c.rel + (os.sep if c.is_dir else ""))
                ci.setText(2, fmt.size(c.size) if (c.size or not c.is_dir) else "")
                ci.setToolTip(0, c.src)
                ci.setData(0, ROLE, c)
            if len(kids) > CHILD_LIMIT:
                more = util.SortItem(it)
                more.setText(0, f"… 외 {len(kids) - CHILD_LIMIT:,}개")
                more.setForeground(0, util.risk_color(""))
        self.sorter.apply()
        self.tree.blockSignals(False)
        self._refresh_names()

    def _on_mode(self, _checked: bool):
        self.s.unwrap_mode = self.mode()
        self.s.save()
        if self.result and not self.is_busy():
            # 체크 상태는 그대로 두고 꺼낼 것만 바꿔 보여 준다
            self._preselect = {winfs.norm(sf.path) for sf in self._checked()}
            if self.mode() == "flat" and self.result.mode != "flat":
                self.load(keep_preselect=True)  # 깊은 곳 파일 목록을 새로 읽는다
            else:
                self._fill()

    # ----- 선택·이름 -----
    def _folder_items(self):
        for i in range(self.tree.topLevelItemCount()):
            yield self.tree.topLevelItem(i)

    @staticmethod
    def _can(it) -> bool:
        """체크할 수 있는 줄인지 (못 푸는 폴더는 체크 칸이 없다)."""
        return bool(it.flags() & Qt.ItemFlag.ItemIsUserCheckable)

    def _checked(self) -> list[folders.SubFolder]:
        return [it.data(0, ROLE) for it in self._folder_items()
                if self._can(it) and it.checkState(0) == Qt.CheckState.Checked]

    def _on_item_changed(self, item, col):
        if col == 0 and item.parent() is None:
            self._refresh_names()

    def _refresh_names(self):
        if not self.result:
            return
        mode = self.mode()
        chosen = self._checked()
        names = folders.plan_names(self.result.parent, chosen, mode) if chosen else {}
        self.tree.blockSignals(True)
        for it in self._folder_items():
            sf: folders.SubFolder = it.data(0, ROLE)
            on = self._can(it) and it.checkState(0) == Qt.CheckState.Checked
            warn = sf.warning(mode)
            if not sf.children(mode):
                note = "비어 있어요 → 폴더만 보관함으로 옮겨요"
            else:
                note = ""
            it.setText(4, " · ".join(x for x in (warn, note) if x))
            it.setToolTip(4, warn)
            it.setForeground(4, util.risk_color({"danger": "danger", "caution": "caution"}.get(sf.level(mode), "")))
            for j in range(it.childCount()):
                ci = it.child(j)
                c = ci.data(0, ROLE)
                if not isinstance(c, folders.Child):
                    continue
                pl = names.get(c.src) if on else None
                if pl is None:
                    ci.setText(4, "")
                elif pl.temp:
                    ci.setText(4, f"→ {pl.final}  (하위 폴더와 이름이 같아요: 폴더를 치운 뒤 이 이름을 그대로 써요)")
                    ci.setForeground(4, util.risk_color(""))
                elif pl.final != c.name:
                    ci.setText(4, f"→ {pl.final}  (이름이 겹쳐서 바꿔요)")
                    ci.setForeground(4, util.risk_color("caution"))
                else:
                    ci.setText(4, f"→ {pl.final}")
                    ci.setForeground(4, util.risk_color(""))
        self.tree.blockSignals(False)
        self._names = names
        self._update_sel()

    def _update_sel(self):
        chosen = self._checked()
        mode = self.mode()
        n = sum(len(sf.children(mode)) for sf in chosen)
        size = sum(sf.size for sf in chosen)
        self.sel_label.setText(f"고른 것: 폴더 {len(chosen):,}개 · 꺼낼 것 {n:,}개 · {fmt.size(size)}" if chosen else "")
        self.btn_run.setEnabled(bool(chosen) and not self.is_busy())
        self.btn_del.setEnabled(bool(chosen) and not self.is_busy())

    def _check_all(self, on: bool):
        self.tree.blockSignals(True)
        mode = self.mode()
        for it in self._folder_items():
            if self._can(it) and (not on or it.data(0, ROLE).level(mode) != "danger"):  # 위험한 폴더는 하나씩 (1.21.0)
                it.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.tree.blockSignals(False)
        self._refresh_names()

    def _on_double(self, item, _col):
        x = item.data(0, ROLE)
        if isinstance(x, folders.SubFolder):
            util.open_path(x.path)
        elif isinstance(x, folders.Child):
            util.open_path(x.src) if x.is_dir else util.reveal(x.src)

    def _menu(self, pos):
        item = self.tree.itemAt(pos)
        x = item.data(0, ROLE) if item else None
        if x is None:
            return
        path = x.path if isinstance(x, folders.SubFolder) else x.src
        m = QMenu(self)
        m.addAction("탐색기에서 열기" if os.path.isdir(path) else "폴더에서 보기",
                    lambda: util.open_path(path) if os.path.isdir(path) else util.reveal(path))
        if isinstance(x, folders.SubFolder):
            m.addSeparator()
            many = [y for it in self.tree.selectedItems() if isinstance(y := it.data(0, ROLE), folders.SubFolder)]
            if item.isSelected() and len(many) > 1:  # 1.11.0: 여러 줄을 골랐으면 고른 것 모두
                m.addAction(f"고른 폴더 {len(many):,}개 지우기 (보관함으로)…", lambda: self._confirm_delete(many))
            m.addAction("이 폴더 지우기 (보관함으로)…", lambda: self._confirm_delete([x]))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    # ----- 지우기 -----
    def _delete_pressed(self):
        """Delete 키 (1.6.0): 체크한 하위 폴더 또는 파란 줄로 고른 하위 폴더."""
        picked = [x for it in self.tree.selectedItems() if isinstance(x := it.data(0, ROLE), folders.SubFolder)]
        if self.result and not self.is_busy():
            sel = util.pick_for_delete(self, self._checked(), picked, "개", "폴더 지우기", key=lambda x: x.path)
            if sel:
                self._confirm_delete(sel)

    def _confirm_delete(self, chosen: list | None = None):
        """통째로 지우기. 1.21.0: [파일 찾기]·[용량 보기]와 같은 확인 창 (못 옮기는 곳은 막고, 위험한 것은 따로 고른다)."""
        chosen = chosen or self._checked()
        if not chosen or not self.result or self.is_busy():
            return
        from bangju.engine import MenuError, counter, menu

        item = menu.items()["search.hold_check"]
        try:
            args = item.pre({"items": [sf.path for sf in chosen]})
        except MenuError as e:
            QMessageBox.information(self, "폴더 지우기", e.message)
            return
        c = counter.instance()
        if not self._watching:
            self._watching = True
            c.jobs.event.connect(self._on_job_event)
        self._checking = True
        self._update_sel()
        self.status.setText("지워도 되는지 확인하는 중…")
        c.jobs.quick(item, args, self._on_hold_checked)

    def _on_hold_checked(self, ok: bool, res):
        from bangju.engine import MenuError, counter, menu
        from bangju.ui.hold_dialog import HoldDialog

        self._checking = False
        self.status.setText("")
        self._update_sel()
        if not ok:
            QMessageBox.information(self, "폴더 지우기", (res or {}).get("message") or "확인하지 못했어요.")
            return
        dlg = HoldDialog(res, self)
        if dlg.exec() != HoldDialog.DialogCode.Accepted:
            return
        chosen = dlg.chosen()
        item = menu.items()["search.hold"]
        try:
            job = counter.instance().jobs.start(item, item.pre({
                "items": [x["path"] for x in chosen], "place": "folders", "confirmed": True,
                "danger": any(x["level"] == "danger" for x in chosen)}))
        except MenuError as e:
            QMessageBox.information(self, "폴더 지우기", e.message)
            return
        self._hold_job = job.id
        self._update_sel()
        self.status.setText("보관함으로 옮기는 중…")

    def _on_job_event(self, ev: dict):
        if not self._hold_job or ev.get("job") != self._hold_job:
            return  # 모아가 시킨 것
        if ev.get("event") == "job.progress":
            self.status.setText(ev.get("text") or "보관함으로 옮기는 중…")
            return
        self._hold_job = None
        if ev.get("event") == "job.failed":
            self.status.setText("")
            self._update_sel()
            QMessageBox.warning(self, "폴더 지우기", (ev.get("error") or {}).get("message") or "옮기지 못했어요.")
            return
        r = ev.get("result") or {}
        bad = [*(r.get("failed") or []), *(r.get("skipped") or [])]
        msg = (f"폴더 {r['ok']:,}개({fmt.size(r.get('bytes') or 0)})를 보관함으로 옮겼어요.\n[기록] 탭에서 되돌릴 수 있어요."
               if r.get("ok") else "폴더를 지우지 못했어요. 아무것도 옮기지 않았어요.")
        if bad:
            msg += f"\n\n옮기지 못한 폴더 {len(bad):,}개:\n" + "\n".join(
                f"• {os.path.basename(x['path'])}\n   {x['why']}" for x in bad[:10])
        (QMessageBox.information if r.get("ok") else QMessageBox.warning)(self, "폴더 지우기", msg)
        if r.get("ok"):
            self.moved.emit()
        self._reload_after_run()

    # ----- 풀기 -----
    def _confirm_and_run(self):
        chosen = self._checked()
        if not chosen or not self.result:
            return
        mode = self.mode()
        if mode == "flat" and self.result.mode != "flat":
            self._preselect = {winfs.norm(sf.path) for sf in chosen}
            self.load(keep_preselect=True)
            return
        names = folders.plan_names(self.result.parent, chosen, mode)
        renamed = folders.renamed(chosen, mode, names)
        n = sum(len(sf.children(mode)) for sf in chosen)
        warned = [f"{sf.name} ({sf.warning(mode)})" for sf in chosen if sf.warning(mode)]
        msg = (f"하위 폴더 {len(chosen):,}개 안의 {n:,}개를\n{self.result.parent}\n로 꺼낼까요?\n\n"
               + ("안쪽 폴더 구조는 그대로 두고 한 단계만 꺼내요.\n" if mode == "one"
                  else "안쪽 깊은 곳의 파일까지 모두 꺼내고, 폴더 구조는 없어져요.\n")
               + (f"이름이 겹치는 {renamed:,}개는 '이름 (1)'처럼 바꿔요.\n" if renamed else "")
               + "다 꺼낸 하위 폴더는 보관함으로 옮겨요.\n")
        if warned:
            msg += "\n주의할 폴더:\n" + "\n".join(f"• {w}" for w in warned[:5]) + (f"\n… 외 {len(warned) - 5}개" if len(warned) > 5 else "") + "\n"
        msg += "\n[기록] 탭에서 한 번에 되돌릴 수 있어요."
        if QMessageBox.question(self, "하위 폴더 풀기", msg) != QMessageBox.StandardButton.Yes:
            return
        total = n + len(chosen)
        self._dlg = QProgressDialog("하위 폴더에서 꺼내는 중…", "중지", 0, max(total, 1), self)
        self._dlg.setWindowTitle("하위 폴더 풀기")
        self._dlg.setWindowModality(Qt.WindowModality.WindowModal)
        self._dlg.setMinimumDuration(300)
        self._run = UnwrapThread(self.s, self.result.parent, chosen, mode)
        self._run.progress.connect(lambda d, _t: self._dlg.setValue(min(d, self._dlg.maximum())))
        self._dlg.canceled.connect(self._run.requestInterruption)
        self._run.done.connect(self._on_done)
        self._run.failed.connect(lambda m: QMessageBox.critical(self, "오류", m))
        self._run.finished.connect(self._dlg.close)
        self._run.finished.connect(self._reload_after_run)
        self.btn_run.setEnabled(False)
        self._run.start()

    def _reload_after_run(self):
        self._preselect = set()  # 남은 하위 폴더는 체크하지 않은 채로 다시 보여 준다
        self.load(keep_preselect=True)

    def _on_done(self, out: folders.UnwrapOutcome):
        res = out.res
        msg = ("중지했어요. " if out.stopped else "") + f"{res.ok:,}개({fmt.size(res.bytes)})를 바깥으로 꺼냈어요."
        if out.folders_done:
            msg += f"\n비워진 하위 폴더 {out.folders_done:,}개는 보관함으로 옮겼어요."
        if out.renamed:
            msg += f"\n이름이 겹쳐서 바꾼 것: {out.renamed:,}개"
        msg += "\n[기록] 탭에서 한 번에 되돌릴 수 있어요."
        if res.failed:
            msg += f"\n\n꺼내지 못한 것 {len(res.failed):,}개:\n" + "\n".join(
                f"• {p}\n   {why}" for p, why in res.failed[:10])
        if out.folders_left:
            msg += f"\n\n남겨 둔 하위 폴더 {len(out.folders_left):,}개:\n" + "\n".join(
                f"• {os.path.basename(p)}: {why}" for p, why in out.folders_left[:10])
        QMessageBox.information(self, "하위 폴더 풀기 완료", msg)
        if res.ok:
            self.moved.emit()


# ---------- 찌꺼기·깨진 파일 찾기 ----------
class JunkPage(QWidget):
    moved = Signal()

    def __init__(self, s: Settings, parent=None):
        super().__init__(parent)
        self.s = s
        self._closed = False
        self._scan: JunkThread | None = None
        self._move: MoveThread | None = None
        self._fix: FixThread | None = None
        self.result: junk.JunkResult | None = None
        lay = QVBoxLayout(self)
        lay.addWidget(_grey(
            "빈 폴더, 받다 만 파일, 확장자가 안 맞는 파일, 깨진 사진·압축파일·영상을 찾아요. "
            "확실한 것만 처음부터 체크하고, 애매한 것은 '주의'로 보여 줘요. "
            "확장자가 안 맞는 파일은 지우지 않고 이름을 고쳐요. 지운 것은 바로 없어지지 않고 보관함으로 옮겨요. 게임 폴더와 손대지 않을 폴더·검사 안 할 폴더는 건드리지 않아요."))

        top = util.Responsive(spacing=12, need=560)  # 1.1.2: 좁으면 '찾을 것'을 아래로
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.addWidget(QLabel("찾을 폴더 (하위 폴더까지)"))
        self.folder_list = QListWidget()
        util.drag_select(self.folder_list)
        self.folder_list.setMaximumHeight(110)
        self.folder_list.addItems(self.s.junk_folders or [downloads_folder()])
        left.addWidget(self.folder_list)
        frow = QHBoxLayout()
        b = QPushButton("폴더 추가…")
        b.clicked.connect(self._add_folder)
        frow.addWidget(b)
        b = QPushButton("빼기")
        b.clicked.connect(lambda: [self.folder_list.takeItem(self.folder_list.row(i))
                                   for i in self.folder_list.selectedItems()])
        util.delete_key(self.folder_list, b.click)  # 1.1
        frow.addWidget(b)
        frow.addStretch(1)
        left.addLayout(frow)
        top.add(left, 2)

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.addWidget(QLabel("찾을 것"))
        kinds = set(self.s.junk_kinds)
        self.k_empty = QCheckBox("빈 폴더")
        # 1.1.7: 윈도우 글꼴에서는 긴 체크 상자 글이 400px 가까이 돼서 좁은 창에 가로 스크롤이 생겼다 → 짧게, 설명은 풍선 도움말
        self.k_zero = QCheckBox("0바이트 파일")
        self.k_zero.setToolTip("내용이 비어 있는(크기 0) 파일이에요.")
        prow = util.FlowLayout(spacing=4)  # 1.1.2: 좁으면 날짜 칸을 다음 줄로
        self.k_partial = QCheckBox("받다 만 파일")
        self.k_partial.setToolTip("받다가 멈춘 파일(.crdownload·.part 등) 중 오른쪽 날짜만큼 그대로인 것이에요.")
        self.partial_days = QSpinBox()
        self.partial_days.setRange(0, 365)
        self.partial_days.setValue(self.s.junk_partial_days)
        self.partial_days.setSuffix(" 일 넘게 그대로인 것")
        prow.addWidget(self.k_partial)
        prow.addWidget(self.partial_days)
        self.k_video = QCheckBox("깨진 영상")
        self.k_video.setToolTip("영상을 끝까지 열어 봐서 깨진 것을 찾아요. 영상이 많으면 오래 걸리고, ffmpeg가 있어야 해요.")
        self.k_ext = QCheckBox("확장자가 안 맞는 파일")
        self.k_ext.setToolTip("이름은 png인데 실제로는 jpg 사진인 것처럼, 확장자와 실제 형식이 다른 파일이에요.\n"
                              "지우지 않고 확장자만 고칠 수 있어요.")
        self.k_image = QCheckBox("깨진 사진")
        self.k_image.setToolTip("사진을 끝까지 열어 봐서 잘렸거나 깨진 것을 찾아요.")
        self.k_archive = QCheckBox("깨진 압축파일")
        self.k_archive.setToolTip("압축파일 안의 내용이 멀쩡한지 7-Zip으로 시험해요. 압축을 풀지는 않아요.\n"
                                  "암호가 걸린 것은 확인할 수 없어요.")
        self._kind_boxes = ((self.k_empty, "empty_dir"), (self.k_zero, "zero"), (self.k_partial, "partial"),
                            (self.k_ext, "wrong_ext"), (self.k_image, "broken_image"), (self.k_archive, "broken_archive"),
                            (self.k_video, "broken_video"))
        for cb, k in self._kind_boxes:
            cb.setChecked(k in kinds)
        plain = util.FlowLayout(spacing=8)
        plain.addWidget(self.k_empty)
        plain.addWidget(self.k_zero)
        plain.addWidget(self.k_ext)
        right.addLayout(plain)
        right.addLayout(prow)
        right.addWidget(_grey("파일을 끝까지 읽어서 오래 걸리는 것"))
        slow = util.FlowLayout(spacing=8)
        slow.addWidget(self.k_image)
        slow.addWidget(self.k_archive)
        slow.addWidget(self.k_video)
        right.addLayout(slow)
        right.addStretch(1)
        top.add(right, 3)
        lay.addWidget(top)

        srow = QHBoxLayout()
        self.btn_find = QPushButton("찾기")
        util.primary(self.btn_find)
        self.btn_find.clicked.connect(self.start)
        srow.addWidget(self.btn_find)
        self.btn_stop = QPushButton("중지")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(lambda: self._scan and self._scan.requestInterruption())
        srow.addWidget(self.btn_stop)
        self.status = _grey("[찾기]를 누르면 찾은 것을 먼저 보여 줘요. 이때는 아무것도 옮기지 않아요.")
        srow.addWidget(self.status, 1)
        self.progress = QProgressBar()
        self.progress.setMaximumWidth(160)
        self.progress.setMaximumHeight(10)
        self.progress.setTextVisible(False)
        self.progress.hide()
        srow.addWidget(self.progress)
        lay.addLayout(srow)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["이름", "크기", "수정한 날짜", "위치", "참고"])
        self.tree.setAlternatingRowColors(True)
        self.tree.setMinimumHeight(200)
        self.sorter = util.setup_tree(self.tree, {0: 260, 1: 80, 2: 125, 3: 260}, first_desc={1, 2}, groups=True)
        self.tree.itemChanged.connect(lambda *_: self._update_sel())
        self.tree.itemDoubleClicked.connect(self._on_double)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        util.delete_key(self.tree, self._delete_pressed, util.FILES_TIP)  # 1.6.0
        util.drag_select(self.tree)
        lay.addWidget(self.tree, 1)

        left = []
        for text, how in (("모두 선택", "all"), ("확실한 것만", "sure"), ("모두 해제", "none")):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, w=how: self._check(w))
            left.append(b)
        self.sel_label = QLabel("")
        self.btn_run = QPushButton("고른 것 지우기…")
        util.primary(self.btn_run)
        self.btn_run.setEnabled(False)
        self.btn_run.clicked.connect(lambda: self._confirm_and_run())
        self.btn_fix = QPushButton("확장자 고치기…")
        self.btn_fix.setToolTip("체크한 것 중 확장자가 안 맞는 파일의 이름을 실제 형식에 맞게 고쳐요.")
        self.btn_fix.setEnabled(False)
        self.btn_fix.clicked.connect(self._confirm_and_fix)
        lay.addWidget(util.action_row(left, self.sel_label, [self.btn_fix, self.btn_run]))

    # ----- 바깥에서 부르기 -----
    def open(self, folder: str):
        if self.is_busy():
            QMessageBox.information(self, "찌꺼기·깨진 파일 찾기", "진행 중인 작업이 끝난 뒤에 다시 해 주세요.")
            return
        self.folder_list.clear()
        self.folder_list.addItem(os.path.normpath(folder))
        self.start()

    def is_busy(self) -> bool:
        return any(t and t.isRunning() for t in (self._scan, self._move, self._fix))

    def stop(self):
        self._closed = True
        for t in (self._scan, self._move, self._fix):
            if t and t.isRunning():
                t.requestInterruption()
                t.wait(5000)

    def _add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "찾을 폴더 고르기")
        if d:
            d = os.path.normpath(d)
            if d not in self.folders():
                self.folder_list.addItem(d)

    def folders(self) -> list[str]:
        return [self.folder_list.item(i).text() for i in range(self.folder_list.count())]

    def add_folders(self, paths: list[str]) -> int:
        have = {os.path.normcase(p) for p in self.folders()}
        n = 0
        for p in paths:
            if os.path.isdir(p) and os.path.normcase(p) not in have:
                self.folder_list.addItem(os.path.normpath(p))
                have.add(os.path.normcase(p))
                n += 1
        return n

    def kinds(self) -> set[str]:
        return {k for cb, k in self._kind_boxes if cb.isChecked()}

    # ----- 찾기 -----
    def start(self):
        if self.is_busy() or self._closed:
            return
        roots, kinds = self.folders(), self.kinds()
        if not roots:
            QMessageBox.information(self, "찌꺼기·깨진 파일 찾기", "먼저 [폴더 추가…]로 찾을 폴더를 넣어 주세요.")
            return
        if not kinds:
            QMessageBox.information(self, "찌꺼기·깨진 파일 찾기", "찾을 것을 하나 이상 체크해 주세요.")
            return
        self.s.junk_folders = roots
        self.s.junk_kinds = sorted(kinds)
        self.s.junk_partial_days = self.partial_days.value()
        self.s.save()
        opts = options_of(self.s, roots, kinds, self.partial_days.value())
        self.tree.clear()
        self.result = None
        self._update_sel()
        self.btn_find.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.progress.setRange(0, 0)
        self.progress.show()
        self.status.setText("찾는 중…")
        self._scan = JunkThread(opts)
        self._scan.progress.connect(self._on_progress)
        self._scan.done.connect(self._on_found)
        self._scan.failed.connect(self.status.setText)
        self._scan.finished.connect(self._on_finished)
        self._scan.start()

    def _on_progress(self, text: str, value: int, maximum: int):
        self.status.setText(text)
        if maximum <= 0:
            self.progress.setRange(0, 0)
        else:
            self.progress.setRange(0, maximum)
            self.progress.setValue(min(value, maximum))

    def _on_finished(self):
        self.btn_find.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.progress.hide()
        self._update_sel()

    @util.bulk_fill("tree")  # 1.1.3: 큰 목록도 멈추지 않게
    def _on_found(self, res: junk.JunkResult):
        self.result = res
        self.tree.blockSignals(True)
        self.tree.clear()
        bold = QFont(self.tree.font())
        bold.setBold(True)
        groups: dict[str, list[junk.JunkItem]] = {}
        for i in res.items:
            groups.setdefault(i.kind, []).append(i)
        for kind in junk.KINDS:
            items = groups.get(kind)
            if not items:
                continue
            gi = util.SortItem(self.tree)
            gi.setText(0, f"{junk.KIND_LABEL[kind]} · {len(items):,}개"
                          + (f" · {fmt.size(sum(i.size for i in items))}" if kind != "empty_dir" else ""))
            gi.setFont(0, bold)
            gi.setFirstColumnSpanned(True)
            for i in items:
                it = util.SortItem(gi)
                util.set_sort_keys(it, {1: i.size, 2: i.mtime})
                it.setText(0, i.name + (os.sep if i.is_dir else ""))
                it.setText(1, "" if i.is_dir else fmt.size(i.size))
                it.setText(2, fmt.when(i.mtime))
                it.setText(3, os.path.dirname(i.path))
                it.setText(4, ("" if i.sure else "주의: ") + i.note + (f" → {i.fix}" if i.fix else ""))
                it.setForeground(4, util.risk_color("safe" if i.sure else "caution"))
                it.setToolTip(0, i.path)
                it.setToolTip(4, it.text(4))
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(0, Qt.CheckState.Checked if i.sure else Qt.CheckState.Unchecked)
                it.setData(0, ROLE, i)
            gi.setExpanded(len(items) <= 300)
        self.sorter.apply()
        self.tree.blockSignals(False)
        parts = [f"폴더 {res.dirs_seen:,}개 · 파일 {res.files_seen:,}개를 봤어요",
                 f"찾은 것 {len(res.items):,}개" if res.items else "정리할 것을 찾지 못했어요"]
        if res.skipped_games:
            parts.append(f"게임·프로그램·개발 폴더 {res.skipped_games:,}개는 건드리지 않음")
        self.status.setToolTip("건드리지 않은 폴더:\n" + "\n".join(f"{p} ({why})" for p, why in res.skipped_dirs[:50])
                               if res.skipped_dirs else "")
        if res.videos_checked:
            parts.append(f"영상 {res.videos_checked:,}개 확인")
        if res.images_checked:
            parts.append(f"사진 {res.images_checked:,}개 확인")
        if res.archives_checked:
            parts.append(f"압축파일 {res.archives_checked:,}개 확인"
                         + (f" (암호가 걸려 확인하지 못한 것 {res.locked:,}개)" if res.locked else ""))
        parts += res.notes
        if res.errors:
            parts.append(f"읽지 못한 곳 {len(res.errors):,}개")
        self.status.setText(" · ".join(parts))
        self._update_sel()

    # ----- 선택 -----
    def _items(self):
        for i in range(self.tree.topLevelItemCount()):
            gi = self.tree.topLevelItem(i)
            for j in range(gi.childCount()):
                yield gi.child(j)

    def _checked(self) -> list[junk.JunkItem]:
        return [it.data(0, ROLE) for it in self._items() if it.checkState(0) == Qt.CheckState.Checked]

    def _check(self, how: str):
        self.tree.blockSignals(True)
        for it in self._items():
            i: junk.JunkItem = it.data(0, ROLE)
            on = how == "all" or (how == "sure" and i.sure)
            it.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.tree.blockSignals(False)
        self._update_sel()

    def _update_sel(self):
        sel = self._checked()
        self.sel_label.setText(f"고른 것: {len(sel):,}개 · {fmt.size(sum(i.size for i in sel))}" if sel else "")
        n_fix = sum(1 for i in sel if i.fix)
        self.btn_fix.setText(f"확장자 고치기… ({n_fix:,})" if n_fix else "확장자 고치기…")
        self.btn_fix.setEnabled(bool(n_fix) and not self.is_busy())
        self.btn_run.setText(f"고른 것 지우기… ({len(sel) - n_fix:,})" if n_fix and len(sel) > n_fix else "고른 것 지우기…")
        self.btn_run.setEnabled(len(sel) > n_fix and not self.is_busy())

    def _on_double(self, item, _col):
        i = item.data(0, ROLE)
        if isinstance(i, junk.JunkItem):
            util.open_path(i.path) if i.is_dir else util.reveal(i.path)

    def _menu(self, pos):
        item = self.tree.itemAt(pos)
        i = item.data(0, ROLE) if item else None
        if not isinstance(i, junk.JunkItem):
            return
        m = QMenu(self)
        m.addAction("탐색기에서 열기" if i.is_dir else "폴더에서 보기",
                    lambda: util.open_path(i.path) if i.is_dir else util.reveal(i.path))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    # ----- 정리 -----
    def _delete_pressed(self):
        """Delete 키 (1.6.0): 체크한 것 또는 파란 줄로 고른 것."""
        if self.is_busy():
            return
        picked = [x for it in self.tree.selectedItems() if isinstance(x := it.data(0, ROLE), junk.JunkItem)]
        sel = util.pick_for_delete(self, self._checked(), picked, "개", "찌꺼기·깨진 파일 지우기", key=lambda x: x.path)
        if sel:
            self._confirm_and_run(sel)

    def _confirm_and_run(self, chosen: list | None = None):
        sel = [i for i in chosen or self._checked() if not i.fix]  # 확장자만 안 맞는 멀쩡한 파일은 지우지 않는다
        if not sel:
            if chosen:
                QMessageBox.information(self, "찌꺼기·깨진 파일 지우기", "확장자가 안 맞는 파일은 [확장자 고치기…]로 고쳐 주세요.")
            return
        n_dirs = sum(1 for i in sel if i.is_dir)
        n_caution = sum(1 for i in sel if not i.sure)
        msg = f"{len(sel):,}개({fmt.size(sum(i.size for i in sel))})를 보관함으로 옮길까요?\n"
        if n_dirs:
            msg += f"그중 빈 폴더가 {n_dirs:,}개예요 (그사이 파일이 생긴 폴더는 건너뛰어요).\n"
        if n_caution:
            msg += f"'주의'로 표시된 것 {n_caution:,}개가 들어 있어요.\n"
        msg += "\n[기록] 탭에서 언제든 원래 위치로 되돌릴 수 있어요."
        if QMessageBox.question(self, "찌꺼기·깨진 파일 지우기", msg) != QMessageBox.StandardButton.Yes:
            return
        items = [MoveItem(i.path, i.size, "", f"{junk.KIND_LABEL[i.kind]}: {i.note}", only_if_empty=i.is_dir)
                 for i in sel]
        self._dlg = QProgressDialog("보관함으로 옮기는 중…", "중지", 0, len(items), self)
        self._dlg.setWindowTitle("찌꺼기·깨진 파일 지우기")
        self._dlg.setWindowModality(Qt.WindowModality.WindowModal)
        self._dlg.setMinimumDuration(300)
        self._move = MoveThread(self.s, "찌꺼기·깨진 파일 지우기", items, kind="junk")
        self._move.progress.connect(lambda d, _t: self._dlg.setValue(d))
        self._dlg.canceled.connect(self._move.requestInterruption)
        self._move.done.connect(self._on_moved)
        self._move.failed.connect(lambda m: QMessageBox.critical(self, "오류", m))
        self._move.finished.connect(self._dlg.close)
        self._move.finished.connect(self.start)
        self.btn_run.setEnabled(False)
        self._move.start()

    def _confirm_and_fix(self):
        """확장자 고치기 (1.15.0): 이름만 바꾼다. [기록]에서 되돌린다."""
        sel = [i for i in self._checked() if i.fix]
        if not sel or self.is_busy():
            return
        msg = f"{len(sel):,}개의 확장자를 실제 형식에 맞게 고칠까요?\n\n"
        msg += "\n".join(f"• {i.name}\n   → {i.fix}" for i in sel[:8])
        if len(sel) > 8:
            msg += f"\n… 외 {len(sel) - 8:,}개"
        msg += "\n\n파일 내용은 그대로예요. [기록] 탭에서 언제든 되돌릴 수 있어요."
        if QMessageBox.question(self, "확장자 고치기", msg) != QMessageBox.StandardButton.Yes:
            return
        self.status.setText("확장자를 고치는 중…")
        self._fix = FixThread(self.s, sel)
        self._fix.progress.connect(lambda d, t: self._on_progress(f"확장자를 고치는 중… {d:,} / {t:,}", d, t))
        self._fix.done.connect(self._on_fixed)
        self._fix.failed.connect(lambda m: QMessageBox.critical(self, "오류", m))
        self._fix.finished.connect(self.start)
        self.btn_find.setEnabled(False)
        self._update_sel()
        self._fix.start()

    def _on_fixed(self, res):
        self._tell("확장자 고치기 끝", f"{res.ok:,}개의 확장자를 고쳤어요.\n[기록] 탭에서 되돌릴 수 있어요.", "고치지 못한 것", res)

    def _on_moved(self, _bid, res):
        self._tell("찌꺼기·깨진 파일 지우기 끝",
                   f"{res.ok:,}개({fmt.size(res.bytes)})를 보관함으로 옮겼어요.\n[기록] 탭에서 되돌릴 수 있어요.", "옮기지 못한 것", res)

    def _tell(self, title: str, msg: str, failed: str, res):
        if res.failed:
            msg += f"\n\n{failed} {len(res.failed):,}개:\n" + "\n".join(f"• {p}\n   {why}" for p, why in res.failed[:15])
        QMessageBox.information(self, title, msg)
        if res.ok:
            self.moved.emit()


class FoldersTab(QWidget):
    moved = Signal()

    def __init__(self, s: Settings, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.inner = QTabWidget()
        self.unwrap = UnwrapPage(s)
        self.junk = JunkPage(s)
        self.inner.addTab(self.unwrap, "하위 폴더 풀기·지우기")
        self.inner.addTab(self.junk, "찌꺼기·깨진 파일 찾기")
        lay.addWidget(self.inner)
        self.unwrap.moved.connect(self.moved)
        self.junk.moved.connect(self.moved)

    def open_unwrap(self, parent_dir: str, preselect: list[str] | None = None):
        self.inner.setCurrentWidget(self.unwrap)
        self.unwrap.open(parent_dir, preselect)

    def open_junk(self, folder: str):
        self.inner.setCurrentWidget(self.junk)
        self.junk.open(folder)

    def on_junk_page(self) -> bool:
        return self.inner.currentWidget() is self.junk

    def is_busy(self) -> bool:
        return self.unwrap.is_busy() or self.junk.is_busy()

    def stop(self):
        self.unwrap.stop()
        self.junk.stop()
