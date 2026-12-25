"""용량 보기 탭: 드라이브·폴더를 살펴서 폴더·파일별 용량을 큰 순서로 보여준다.

1.11.0: 고른 폴더·파일을 보관함으로 옮길 수 있다 (계산대의 usage.hold — 모아의 용량 보기와 같은 주문)."""

from __future__ import annotations

import os

from PySide6.QtCore import QFileInfo, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFileIconProvider, QHBoxLayout, QLabel, QMenu,
    QMessageBox, QProgressBar, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from bangju.core import fmt, usage, usagehold, winfs
from bangju.settings import Settings
from bangju.ui import kinds, util

ROLE = Qt.ItemDataRole.UserRole
COLS = ["이름", "용량", "비율", "파일 수", "들어 있는 종류", "마지막 수정"]
OTHER = "__other__"


def drive_choices() -> list[tuple[str, str]]:
    """(보여줄 이름, 경로) 목록: 연결된 드라이브."""
    from bangju.engine.menu import usage as orders  # 1.10.0: 모아와 같은 목록

    return [(f"{d['path']}  {d['label']}  ({fmt.size(d['used'])} / {fmt.size(d['total'])} 사용)".replace("    ", "  "),
             d["path"]) for d in orders.drives()]


class UsageTab(QWidget):
    dirSelected = Signal(object, object)  # UsageDB, DirInfo
    fileSelected = Signal(object, object)  # UsageDB, FileInfo
    cleared = Signal(str)
    findDuplicates = Signal(str)
    unwrapIn = Signal(str)  # 이 폴더의 하위 폴더 풀기
    findJunk = Signal(str)  # 이 폴더에서 찌꺼기·깨진 파일 찾기
    findPhotos = Signal(str)  # 이 폴더 사진 정리
    moved = Signal()  # 1.11.0: 보관함으로 옮겼다 → [기록] 새로 고침

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.s = settings
        self.db: usage.UsageDB | None = None
        self._job: str | None = None  # 1.10.0: 도는 용량 계산 (계산대의 일 번호) — 모아가 시킨 것일 수도 있다
        self._job_root = ""
        self._mine = False  # 이 창에서 시킨 계산인지
        self._hold_job: str | None = None  # 1.11.0: 이 창에서 시킨 '보관함으로'
        self._asking = False
        self._loaded: set[int] = set()
        self._icons = QFileIconProvider()
        self._folder_icon = self._icons.icon(QFileIconProvider.IconType.Folder)
        self._drive_icon = self._icons.icon(QFileIconProvider.IconType.Drive)

        lay = QVBoxLayout(self)
        # 1.1.2: 좁으면 '볼 곳'과 버튼 줄을 위아래로
        top = util.Responsive(spacing=6)
        target_row = QHBoxLayout()
        target_row.setContentsMargins(0, 0, 0, 0)
        target_row.addWidget(QLabel("볼 곳"))
        self.target = QComboBox()
        self.target.setMinimumWidth(160)
        # 1.1.9: 긴 폴더 경로가 목록에 있으면 칸의 최소 폭이 그 길이가 되어 좁은 창에서 글이 잘렸다(윈도우 점검)
        self.target.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.target.setMinimumContentsLength(14)
        target_row.addWidget(self.target, 1)
        top.add(target_row, 1)
        self.btn_forget = QPushButton("목록에서 빼기")
        self.btn_forget.setToolTip("고른 폴더를 '볼 곳' 목록에서 빼고, 저장해 둔 계산 결과도 지워요. 폴더와 파일은 그대로예요.")
        self.btn_forget.clicked.connect(self._forget_target)
        self.btn_scan = QPushButton("용량 계산")
        util.primary(self.btn_scan)
        self.btn_stop = QPushButton("중지")
        self.btn_stop.setEnabled(False)
        self.btn_scan.clicked.connect(self.start_scan)
        self.btn_stop.clicked.connect(self.stop_scan)
        top.add(util.flow(self.btn_forget, self.btn_scan, self.btn_stop))
        lay.addWidget(top)

        srow = QHBoxLayout()
        self.status = QLabel("")
        self.status.setStyleSheet("color:#57606a")
        srow.addWidget(self.status, 1)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setMaximumHeight(12)
        self.progress.setMaximumWidth(260)
        self.progress.hide()
        srow.addWidget(self.progress)
        lay.addLayout(srow)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(COLS)
        self.tree.setAlternatingRowColors(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setMinimumHeight(200)
        util.drag_select(self.tree)
        self.tree.setItemDelegateForColumn(2, kinds.FracDelegate(self.tree))
        self.tree.setItemDelegateForColumn(4, kinds.KindsDelegate(self.tree))
        # 구성(막대) 열은 정렬하지 않는다. 처음에는 큰 것부터(저장된 순서)
        self.sorter = util.setup_tree(self.tree, {0: 300, 1: 80, 2: 130, 3: 80, 4: 140},
                                      first_desc={1, 2, 3, 5}, unsortable={4})
        self.tree.itemExpanded.connect(self._on_expanded)
        self.tree.currentItemChanged.connect(self._on_current)
        self.tree.itemDoubleClicked.connect(self._on_double_click)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._context_menu)
        util.delete_key(self.tree, self.hold_selected, util.FILES_TIP)  # 1.11.0: 보관함으로 (1.10까지는 목록에서만 빼기)
        self.tree.itemSelectionChanged.connect(self._update_picked)
        lay.addWidget(self.tree, 1)
        self.btn_hold = QPushButton("고른 것 보관함으로…")
        self.btn_hold.setToolTip("고른 폴더·파일을 보관함으로 옮겨요. 먼저 확인 창이 떠요. [기록]에서 되돌릴 수 있어요.\n"
                                 + util.PICK_TIP)
        self.btn_hold.clicked.connect(self.hold_selected)
        self.picked = QLabel("")
        self.picked.setStyleSheet("color:#57606a")
        lay.addWidget(util.flow(self.btn_hold, self.picked))

        self._fill_targets()
        self.target.activated.connect(self._on_target_activated)
        self._last_index = self.target.currentIndex()
        self.load_saved()

        from bangju.engine import counter

        c = counter.instance()
        c.jobs.event.connect(self._on_job_event)
        c.changed.connect(self._on_counter_changed)
        self._update_picked()
        now = c.jobs.running("usage")
        if now is not None and now.cmd == "usage.scan":  # 창을 열기 전부터 모아가 시킨 계산이 돌고 있다
            self._attach(now.id, str(now.args.get("path") or ""))
            self._on_progress(now.info())

    # ---------- 고를 곳 ----------
    def _fill_targets(self, select: str | None = None):
        self.target.blockSignals(True)
        self.target.clear()
        seen = set()
        for label, path in drive_choices():
            self.target.addItem(self._drive_icon, label, path)
            seen.add(winfs.norm(path))
        for path in self.s.usage_roots:
            if winfs.norm(path) not in seen and os.path.isdir(path):
                self.target.addItem(self._folder_icon, path, path)
                seen.add(winfs.norm(path))
        self.target.addItem("다른 폴더 고르기…", OTHER)
        view = self.target.view()  # 펼친 목록은 가장 긴 글만큼 (칸보다 넓어도 됨)
        view.setMinimumWidth(min(900, view.sizeHintForColumn(0) + 40))
        for i in range(self.target.count()):
            self.target.setItemData(i, self.target.itemText(i), Qt.ItemDataRole.ToolTipRole)
        want = select or (self.s.usage_roots[0] if self.s.usage_roots else None)
        if want:
            for i in range(self.target.count()):
                if self.target.itemData(i) != OTHER and winfs.norm(self.target.itemData(i)) == winfs.norm(want):
                    self.target.setCurrentIndex(i)
                    break
        self.target.blockSignals(False)

    def _update_forget(self):
        root = self.current_root()
        is_drive = bool(root) and os.path.dirname(root) == root
        self.btn_forget.setEnabled(bool(root) and not is_drive and not self._job
                                   and any(winfs.norm(r) == winfs.norm(root) for r in self.s.usage_roots))

    def _forget_target(self):
        """'볼 곳' 목록에서 폴더 하나를 뺀다 (1.1). 드라이브는 늘 목록에 있다."""
        root = self.current_root()
        if not root or self._job:
            return
        ans = QMessageBox.question(
            self, "목록에서 빼기",
            f"'{root}'를 '볼 곳' 목록에서 뺄까요?\n\n저장해 둔 계산 결과도 지워요. 폴더와 파일은 그대로예요.")
        if ans != QMessageBox.StandardButton.Yes:
            return
        self._close_db()
        self.tree.clear()
        self.s.usage_roots = [r for r in self.s.usage_roots if winfs.norm(r) != winfs.norm(root)]
        self.s.save()
        try:
            os.remove(usage.db_path_for(root))  # 방주가 만든 계산 결과 파일 (사용자 파일 아님)
        except OSError:
            pass
        self._fill_targets()
        self._last_index = self.target.currentIndex()
        self.load_saved()
        from bangju.engine import counter

        counter.instance().notify_changed("usage")  # 모아의 '볼 곳'도 같이 맞춘다
        self.status.setText(f"'{root}'를 목록에서 뺐어요.")

    def _hide_selected(self):
        """고른 줄을 목록(트리)에서만 뺀다 (1.1). 파일·폴더와 저장된 결과는 그대로라 [다시 계산]하거나 다시 열면 다시 나온다."""
        items = [it for it in self.tree.selectedItems() if it.parent() is not None]
        if not items:
            return
        for it in items:
            it.parent().removeChild(it)
        self.status.setText(f"{len(items):,}줄을 목록에서만 뺐어요. 파일은 그대로예요 (다시 열면 다시 나와요).")

    def _on_target_activated(self, index: int):
        if self.target.itemData(index) == OTHER:
            d = QFileDialog.getExistingDirectory(self, "볼 폴더 고르기")
            if not d:
                self.target.setCurrentIndex(self._last_index)
                return
            d = os.path.normpath(d)
            self._remember(d)
            self._fill_targets(select=d)
        self._last_index = self.target.currentIndex()
        self.load_saved()

    def open_root(self, path: str):
        """탐색기 오른쪽 클릭 메뉴 등에서: 이 폴더를 고르고, 아직 계산한 적이 없으면 바로 계산한다."""
        if self._job:
            self.status.setText("지금 용량을 계산하고 있어요. 끝나거나 [중지]한 뒤에 다시 골라 주세요.")
            return
        path = os.path.normpath(path)
        self._remember(path)
        self._fill_targets(select=path)
        self._last_index = self.target.currentIndex()
        self.load_saved()
        if not self.db:
            self.start_scan()

    def current_root(self) -> str | None:
        v = self.target.currentData()
        return None if v in (None, OTHER) else v

    def _remember(self, root: str):
        from bangju.engine.menu import usage as orders

        orders.remember(self.s, root)

    # ---------- 저장된 결과 ----------
    def _close_db(self):
        if self.db:
            self.db.close()
            self.db = None

    def load_saved(self):
        self._close_db()
        self.tree.clear()
        self._loaded.clear()
        self._update_forget()
        root = self.current_root()
        if not root:
            return
        self.db = usage.open_saved(root)
        if not self.db:
            self.btn_scan.setText("용량 계산")
            self.status.setText("아직 계산하지 않았어요. [용량 계산]을 누르세요.")
            self.cleared.emit("[용량 계산]을 누르면 폴더별 용량을 계산해요. 파일은 건드리지 않아요.")
            return
        self.btn_scan.setText("다시 계산")
        self._status_saved()
        self._show_root()

    def _status_saved(self):
        if not self.db:
            self.status.setText("아직 계산하지 않았어요. [용량 계산]을 누르세요.")
            return
        m = self.db.meta
        how = (f" Everything이 가진 목록으로 {m.get('seconds', 0):.0f}초 만에 셌어요."
               if m.get("engine") == "everything" else "")
        held = (f" 보관함으로 옮긴 {m['held_count']:,}개({fmt.size(m.get('held_bytes', 0))})는 뺐어요."
                if m.get("held_count") else "")
        self.status.setText(
            f"{fmt.when(m.get('scanned_at', 0))}에 계산한 결과예요.{how}{held} 그 뒤로 바뀐 내용은 [다시 계산]을 누르면 반영돼요."
        )

    def _show_root(self):
        r = self.db.root()
        it = self._dir_item(None, r, r.size)
        it.setIcon(0, self._drive_icon if os.path.dirname(r.path) == r.path else self._folder_icon)
        it.setExpanded(True)
        self.tree.setCurrentItem(it)

    # ---------- 용량 계산 ----------
    # 1.10.0: 계산은 계산대의 usage.scan 주문으로 돈다. 모아가 시킨 계산과 같은 줄이라 겹치지 않고,
    # 모아가 시킨 것도 여기서 진행이 보인다.
    def start_scan(self):
        root = self.current_root()
        if not root or not os.path.isdir(root):
            QMessageBox.information(self, "용량 보기", "용량을 볼 드라이브나 폴더를 먼저 골라 주세요.")
            return
        from bangju.engine import MenuError, counter, menu

        item = menu.items()["usage.scan"]
        jobs = counter.instance().jobs
        try:
            if jobs.running("usage") is None:
                self._remember(root)
                self.release(root)  # 결과 파일을 새로 바꿔 넣을 수 있게 닫아 둔다
            job = jobs.start(item, item.pre({"path": root}))
        except MenuError as e:
            QMessageBox.information(self, "용량 보기", e.message)
            return
        self._attach(job.id, root, mine=True)

    def release(self, root: str):
        """이 폴더의 계산 결과를 열어 두고 있으면 놓는다 (곧 새 결과로 바뀌거나 지워진다)."""
        now = self.current_root()
        if now and winfs.norm(now) == winfs.norm(root):
            self._close_db()
            self.tree.clear()
            self._loaded.clear()

    def _shows(self, root: str) -> bool:
        now = self.current_root()
        return bool(now and root) and winfs.norm(now) == winfs.norm(root)

    def _attach(self, jid: str, root: str, mine: bool = False):
        self._job, self._job_root, self._mine = jid, root, mine
        self.btn_forget.setEnabled(False)
        self.btn_scan.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.target.setEnabled(False)
        self.progress.setRange(0, 0)
        self.progress.show()
        if self._shows(root):
            self.release(root)
            self.cleared.emit("용량을 계산하는 중이에요…")
        self.status.setText("용량 계산을 시작해요…")

    def stop_scan(self):
        if self._job:
            from bangju.engine import MenuError, counter

            try:
                counter.instance().jobs.cancel(self._job)
            except MenuError:
                pass
            self.status.setText("중지하는 중…")

    def is_busy(self) -> bool:
        """이 창이 시킨 계산이 도는지 (모아가 시킨 것은 창을 닫아도 계속 돈다)."""
        return (bool(self._job) and self._mine) or bool(self._hold_job)

    def _on_job_event(self, ev: dict):
        if ev.get("cmd") == "usage.hold":
            self._on_hold_event(ev)
            return
        if ev.get("cmd") != "usage.scan":
            return
        kind, jid = ev.get("event"), ev.get("job")
        if kind == "job.progress":
            if not self._job:
                self._attach(jid, str(ev.get("about") or ""))
            if jid == self._job:
                self._on_progress(ev)
        elif jid == self._job and kind in ("job.done", "job.failed"):
            self._on_finished(ev)

    def _on_progress(self, ev: dict):
        done, total = int(ev.get("done") or 0), int(ev.get("total") or 0)
        self.progress.setRange(0, total)
        if total:
            self.progress.setValue(done)
        text = ev.get("text") or ""
        self.status.setText(text if self._mine or self._shows(self._job_root)
                            else f"모아에서 '{self._job_root}'의 용량을 계산하고 있어요 · {text}")

    def _on_finished(self, ev: dict):
        root, self._job, self._job_root = self._job_root, None, ""
        self._mine = False
        self.btn_scan.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.target.setEnabled(True)
        self.progress.hide()
        shown = self.current_root()
        if not self._shows(root):  # 다른 폴더를 모아가 계산했다: 보던 것은 그대로, 목록만 맞춘다
            self._fill_targets(select=shown)
            self._last_index = self.target.currentIndex()
            self._status_saved()
            self._update_forget()
            return
        self.load_saved()  # 실패·중지면 이전 결과가 있으면 다시 보여준다
        if ev.get("event") == "job.failed":
            err = ev.get("error") or {}
            msg = "중지했어요." if err.get("code") == "cancelled" else (err.get("message") or "용량을 계산하는 중 오류가 났어요.")
            self.status.setText(msg + (" 이전 결과를 보여 줘요." if self.db else ""))

    def _on_counter_changed(self, what: str):
        """모아에서 '볼 곳' 목록을 바꿨을 때."""
        if what != "usage" or self._job:
            return
        shown = self.current_root()
        self._fill_targets(select=shown)
        self._last_index = self.target.currentIndex()
        if self.db is None or not self._shows(shown or ""):
            self.load_saved()
        else:
            self._reread()  # 1.11.0: 보관함으로 옮긴 것이 있으면 그 줄만 빠지고 합계가 줄어든다

    # ---------- 1.11.0: 보관함으로 ----------
    def _selected(self) -> list:
        """고른 줄의 폴더·파일 (맨 위 줄과 '작은 것' 줄은 빼고)."""
        return [d[1] for it in self.tree.selectedItems() if it.parent() is not None and (d := it.data(0, ROLE))]

    def _update_picked(self):
        sel = self._selected()
        self.btn_hold.setEnabled(bool(sel) and not self._hold_job and not self._asking and not self._job)
        sizes = {x.path: x.size for x in sel}
        outer = usagehold.outermost(sizes)  # 폴더와 그 안의 것을 같이 골랐으면 한 번만 센다
        self.picked.setText(f"고른 것: {len(outer):,}개 · {fmt.size(sum(sizes[p] for p in outer))}" if sel
                            else "마우스로 끌어서 여러 줄을 고를 수 있어요")

    def hold_selected(self):
        self.hold([x.path for x in self._selected()])

    def hold(self, paths: list[str]):
        """고른 것을 보관함으로 옮겨도 되는지 보고 → 확인 창 → 옮기기."""
        from bangju.engine import MenuError, counter, menu

        root = self.current_root()
        if not paths or not root or not self.db or self._asking or self._hold_job:
            return
        if self._job:
            QMessageBox.information(self, "보관함으로", "용량 계산이 끝난 뒤에 해 주세요.")
            return
        args = {"path": root, "items": paths, "stamp": self.db.stamp}
        item = menu.items()["usage.hold_check"]
        try:
            args = item.pre(args)
        except MenuError as e:
            QMessageBox.information(self, "보관함으로", e.message)
            return
        self._asking = True
        self._update_picked()
        self.status.setText("옮겨도 되는지 확인하는 중…")
        counter.instance().jobs.quick(item, args, lambda ok, res: self._on_checked(args, ok, res))

    def _on_checked(self, args: dict, ok: bool, res):
        from bangju.engine import MenuError, counter, menu
        from bangju.ui.hold_dialog import HoldDialog

        self._asking = False
        self._status_saved()
        self._update_picked()
        if not ok:
            QMessageBox.information(self, "보관함으로", (res or {}).get("message") or "확인하지 못했어요.")
            return
        if not res["items"]:
            QMessageBox.information(self, "보관함으로", "계산 결과에 없는 것이에요. [다시 계산]을 눌러 주세요.")
            return
        dlg = HoldDialog(res, self)
        if dlg.exec() != HoldDialog.DialogCode.Accepted:
            return
        chosen = dlg.chosen()
        item = menu.items()["usage.hold"]
        try:
            job = counter.instance().jobs.start(item, item.pre({
                **args, "items": [x["path"] for x in chosen], "confirmed": True,
                "danger": any(x["level"] == "danger" for x in chosen)}))
        except MenuError as e:
            QMessageBox.information(self, "보관함으로", e.message)
            return
        self._hold_job = job.id
        self._update_picked()
        self.status.setText("보관함으로 옮기는 중…")

    def _on_hold_event(self, ev: dict):
        if ev.get("job") != self._hold_job:
            return  # 모아가 시킨 것: 목록은 'usage' 알림이 오면 맞춘다
        if ev.get("event") == "job.progress":
            self.status.setText(ev.get("text") or "보관함으로 옮기는 중…")
            return
        self._hold_job = None
        self._reread()
        self._update_picked()
        if ev.get("event") == "job.failed":
            QMessageBox.warning(self, "보관함으로", (ev.get("error") or {}).get("message") or "옮기지 못했어요.")
            return
        r = ev.get("result") or {}
        self.moved.emit()
        self.status.setText(f"{r.get('ok', 0):,}개({fmt.size(r.get('bytes', 0))})를 보관함으로 옮겼어요. "
                            "[기록]에서 되돌리거나 휴지통으로 보낼 수 있어요.")
        bad = [*(r.get("failed") or []), *(r.get("skipped") or [])]
        if bad:
            QMessageBox.warning(self, "보관함으로", f"옮기지 못한 것 {len(bad):,}개:\n" + "\n".join(
                f"• {x['path']}\n   {x['why']}" for x in bad[:10]) + (f"\n… 외 {len(bad) - 10:,}개" if len(bad) > 10 else ""))

    def _reread(self):
        """저장된 결과가 바뀌었다(보관함으로 옮긴 것이 빠짐): 펼쳐 둔 모습 그대로 줄과 합계만 맞춘다."""
        if not self.db or not self.tree.topLevelItemCount():
            return
        self.db.reload_meta()
        gone: list = []

        def walk(it, parent_size: int):
            data = it.data(0, ROLE)
            if not data:
                return
            kind, x = data
            new = self.db.find_id(kind, x.id)
            if new is None:
                gone.append(it)
                return
            if kind == "dir":
                self._paint_dir(it, new, parent_size)
                for i in range(it.childCount()):
                    walk(it.child(i), new.size)
            else:
                frac = x.size / parent_size if parent_size else 0.0
                it.setData(2, kinds.ROLE_FRAC, frac)

        top = self.tree.topLevelItem(0)
        self.tree.setUpdatesEnabled(False)
        try:
            walk(top, (top.data(0, ROLE)[1]).size)
            for it in gone:
                if it.parent() is not None:
                    it.parent().removeChild(it)
        finally:
            self.tree.setUpdatesEnabled(True)
        self._status_saved()
        if gone:
            self._on_current(self.tree.currentItem(), None)

    # ---------- 트리 ----------
    def _dir_item(self, parent, d: usage.DirInfo, parent_size: int) -> QTreeWidgetItem:
        it = util.SortItem(parent) if parent is not None else util.SortItem(self.tree)
        it.setIcon(0, self._folder_icon)
        self._paint_dir(it, d, parent_size)
        if d.subdirs or d.own_files:
            it.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
        return it

    def _paint_dir(self, it, d: usage.DirInfo, parent_size: int) -> None:
        util.set_sort_keys(it, {1: d.size, 2: d.size / parent_size if parent_size else 0.0, 3: d.files,
                                5: d.mtime or 0.0})
        name = d.name + (f"   [{d.engine} 게임]" if d.engine else "")
        it.setText(0, name)
        it.setText(1, fmt.size(d.size))
        it.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        it.setData(2, kinds.ROLE_FRAC, d.size / parent_size if parent_size else 0.0)
        it.setText(3, f"{d.files:,}")
        it.setTextAlignment(3, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        it.setData(4, kinds.ROLE_KINDS, [(k, b) for k, b, _c in kinds.ordered(d.kinds)])
        it.setText(5, fmt.when(d.mtime) if d.mtime else "")
        it.setData(0, ROLE, ("dir", d))
        it.setToolTip(0, d.path + (f"\n{d.err}" if d.err else ""))
        if d.err:
            it.setForeground(0, QColor("#8c959f"))
        if d.engine:
            it.setForeground(0, QColor("#bc4c00"))

    def _file_item(self, parent, f: usage.FileInfo, parent_size: int) -> QTreeWidgetItem:
        it = util.SortItem(parent)
        util.set_sort_keys(it, {1: f.size, 2: f.size / parent_size if parent_size else 0.0, 3: 0, 5: f.mtime})
        it.setText(0, f.name)
        it.setIcon(0, self._icons.icon(QFileInfo(f.path)))
        it.setText(1, fmt.size(f.size))
        it.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        it.setData(2, kinds.ROLE_FRAC, f.size / parent_size if parent_size else 0.0)
        it.setText(3, "")
        it.setData(4, kinds.ROLE_KINDS, [(f.kind, max(f.size, 1))])
        it.setToolTip(4, kinds.label(f.kind))
        it.setText(5, fmt.when(f.mtime))
        it.setData(0, ROLE, ("file", f))
        it.setToolTip(0, f.path)
        return it

    def _on_expanded(self, item: QTreeWidgetItem):
        data = item.data(0, ROLE)
        if not data or data[0] != "dir" or not self.db:
            return
        d: usage.DirInfo = data[1]
        if d.id in self._loaded:
            return
        self._loaded.add(d.id)
        ch = self.db.children(d)
        rows = [(x.size, 0, x) for x in ch.dirs] + [(x.size, 1, x) for x in ch.files]
        rows.sort(key=lambda t: (-t[0], t[1]))
        for _s, t, x in rows:
            if t == 0:
                self._dir_item(item, x, d.size)
            else:
                self._file_item(item, x, d.size)
        if ch.hidden_count:
            more = util.SortItem(item)
            util.set_sort_keys(more, {1: -1, 2: -1.0, 3: -1, 5: -1.0})  # 크기순이면 맨 아래
            more.setText(0, f"… 작은 것 {ch.hidden_count:,}개")
            more.setText(1, fmt.size(ch.hidden_size))
            more.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            more.setForeground(0, QColor("#8c959f"))
        if not rows and not ch.hidden_count:
            item.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.DontShowIndicator)
        self.sorter.apply_to(item)  # 머리글로 정렬해 둔 기준에 맞춘다

    def _on_current(self, item, _prev):
        data = item.data(0, ROLE) if item else None
        if not data or not self.db:
            return
        if data[0] == "dir":
            self.dirSelected.emit(self.db, data[1])
        else:
            self.fileSelected.emit(self.db, data[1])

    def _on_double_click(self, item, _col):
        data = item.data(0, ROLE)
        if data and data[0] == "file":
            util.open_path(data[1].path)

    def _context_menu(self, pos):
        item = self.tree.itemAt(pos)
        data = item.data(0, ROLE) if item else None
        if not data:
            return
        menu = QMenu(self)
        x = data[1]
        if data[0] == "dir":
            menu.addAction("탐색기에서 열기", lambda: util.open_path(x.path))
            menu.addAction("이 폴더에서 중복 찾기", lambda: self.findDuplicates.emit(x.path))
            menu.addAction("이 폴더의 하위 폴더 풀기…", lambda: self.unwrapIn.emit(x.path))
            menu.addAction("이 폴더에서 찌꺼기·깨진 파일 찾기", lambda: self.findJunk.emit(x.path))
            menu.addAction("이 폴더 사진 고르기 (연사)", lambda: self.findPhotos.emit(x.path))
        else:
            menu.addAction("열기", lambda: util.open_path(x.path))
            menu.addAction("폴더에서 보기", lambda: util.reveal(x.path))
        if item.parent() is not None:
            n = len(self._selected()) if item.isSelected() else 1
            menu.addSeparator()
            act = menu.addAction((f"고른 {n:,}개 보관함으로…" if n > 1 else "보관함으로…") + "\tDelete",
                                 self.hold_selected if n > 1 else lambda: self.hold([x.path]))
            act.setEnabled(self.btn_hold.isEnabled() or not item.isSelected())
            menu.addAction("목록에서 빼기 (파일은 그대로)", self._hide_selected)
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def shutdown(self):
        if self._job and self._mine:
            self.stop_scan()
        self._close_db()
