"""[프로그램 지우기] → '남은 레지스트리' 칸 (1.7.0). 찾기는 core/regclean.py(이름으로)·core/regsweep.py(전체, 1.8.0),
지우기는 기록(journal)을 거친다.

폴더는 지웠는데 다시 깔면 예전 상태로 되풀이될 때: 이름으로 흔적을 찾아 보여 주고, 고른 것만 .reg 로 백업한 뒤 지운다.
"""

from __future__ import annotations

import html
import os

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QTreeWidget, QVBoxLayout, QWidget,
)

from bangju.core import regclean, regsweep, regtool, uninstall
from bangju.core.programs import CONF_LABEL
from bangju.core.scanner import Cancelled
from bangju.settings import Settings
from bangju.ui import util
from bangju.ui.workers import MoveThread

ROLE = Qt.ItemDataRole.UserRole
COLOR = {"high": "#1a7f37", "medium": "#9a6700", "low": "#57606a"}


class FindThread(QThread):
    progress = Signal(str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, names: list[str] | None, publishers: list[str], folders: list[str], reg):
        super().__init__()  # names 가 None 이면 전체에서
        self.names, self.publishers, self.folders, self.reg = names, publishers, folders, reg

    def run(self):
        try:
            if self.names is None:
                self.done.emit(regsweep.find_all(self.reg, cancel=self.isInterruptionRequested, progress=self.progress.emit))
                return
            self.done.emit(regclean.find(self.names, self.reg, publishers=self.publishers, folders=self.folders,
                                         cancel=self.isInterruptionRequested, progress=self.progress.emit))
        except Cancelled:
            self.done.emit(None)
        except Exception as e:  # noqa: BLE001
            self.failed.emit(f"레지스트리를 보다가 오류가 났어요: {e}")


class RegView(QWidget):
    moved = Signal()

    def __init__(self, settings: Settings, reg: regtool.RegistryReader, parent=None):
        super().__init__(parent)
        self.s, self.reg = settings, reg
        self.result: regclean.Result | None = None
        self._thread: FindThread | None = None
        self._move: MoveThread | None = None
        self._extra: tuple[list[str], list[str], list[str]] = ([], [], [])  # 다른 이름들 · 회사 · 폴더
        self.whole = False  # 지금 목록이 [전체에서 찾기] 결과인지
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 0)
        hint = QLabel("프로그램이나 게임을 <b>다시 깔아도 잘못된 상태가 되풀이될 때</b> 써요. <b>[전체에서 찾기]</b>는 이름 없이, 적혀 있는 폴더나 파일이 "
                      "이미 없는 것만 모아요. 이름을 넣으면 그 프로그램의 흔적만 더 꼼꼼히 찾아요. "
                      "찾기만 해서는 아무것도 바뀌지 않고, 지울 때는 하나씩 백업(.reg)해서 [기록]에서 되돌릴 수 있어요.")
        hint.setWordWrap(True)
        hint.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(hint)
        row = QHBoxLayout()
        self.name = QLineEdit()
        self.name.setPlaceholderText("프로그램 이름 (영어·일본어 원래 이름도 돼요)")
        self.name.setClearButtonEnabled(True)
        self.name.returnPressed.connect(self._typed)
        self.name.textEdited.connect(lambda _t: setattr(self, "_extra", ([], [], [])))
        row.addWidget(self.name, 1)
        self.btn = QPushButton("흔적 찾기")
        util.primary(self.btn)
        self.btn.clicked.connect(self._typed)
        row.addWidget(self.btn)
        self.btn_all = QPushButton("전체에서 찾기")
        self.btn_all.setToolTip("이름을 넣지 않아도 돼요. 설치 목록·MSI 등록·실행 파일 경로·시작 프로그램·프로그램 설정에서\n"
                                "가리키는 폴더나 파일이 이미 없는 것을 모아요. 빼 둔 드라이브의 것은 건너뛰어요.")
        util.primary(self.btn_all)
        self.btn_all.clicked.connect(self.sweep)
        row.addWidget(self.btn_all)
        lay.addLayout(row)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.status)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["레지스트리", "확실한 정도", "무엇", "이름", "왜 찾았나"])
        self.tree.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setMinimumHeight(160)
        self.sorter = util.setup_tree(self.tree, {0: 380, 1: 90, 2: 190, 3: 160})
        self.tree.itemChanged.connect(lambda *_: self._sync())
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        util.delete_key(self.tree, self._delete_pressed, util.LIST_TIP)
        util.drag_select(self.tree)
        lay.addWidget(self.tree, 1)
        bar = util.FlowLayout()
        for text, confs in (("확실한 것만 고르기", {"high"}), ("가능성 높은 것까지", {"high", "medium"}), ("모두 해제", set())):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, c=confs: self._check(c))
            bar.addWidget(b)
        self.sel = QLabel("")
        bar.addWidget(self.sel)
        self.btn_del = QPushButton("고른 레지스트리 지우기…")
        util.primary(self.btn_del)
        self.btn_del.clicked.connect(lambda: self._delete(self._checked()))
        bar.addWidget(self.btn_del)
        lay.addLayout(bar)
        self._sync()

    def is_busy(self) -> bool:
        return any(t and t.isRunning() for t in (self._thread, self._move))

    def stop(self):
        for t in (self._thread, self._move):
            if t and t.isRunning():
                t.requestInterruption()
                t.wait(5000)

    # ---------- 찾기 ----------
    def look_for(self, names: list[str], publishers: list[str] = (), folders: list[str] = ()):
        """다른 화면(설치된 프로그램·게임 관리)에서 넘어옴. 이름이 여럿이면(원래 제목 등) 모두로 찾는다."""
        names = list(dict.fromkeys(n.strip() for n in names if n and n.strip()))
        if not names:
            return
        self.name.setText(names[0])
        self._extra = (names[1:], list(publishers), list(folders))
        self._typed()

    def sweep(self):
        """이름 없이 전체에서 (1.8.0)."""
        if self._busy_or_stop():
            return
        self._extra = ([], [], [])
        self._start(None, [], [])

    def _busy_or_stop(self) -> bool:
        if self.is_busy():
            if self._thread and self._thread.isRunning():
                self._thread.requestInterruption()
            return True
        return False

    def _typed(self):
        if self._busy_or_stop():
            return
        more, pubs, folders = self._extra
        names = [n for n in (self.name.text().strip(), *more) if n]
        why = regclean.usable(names[0]) if names else "프로그램 이름을 넣어 주세요."
        good = [n for n in names if not regclean.usable(n)]
        if not good:
            self.status.setText(html.escape(why))
            return
        self._start(good, pubs, folders)

    def _start(self, names: list[str] | None, pubs: list[str], folders: list[str]):
        self.whole = names is None
        self.tree.clear()
        self.result = None
        self._sync()
        b, idle = (self.btn_all, "전체에서 찾기") if self.whole else (self.btn, "흔적 찾기")
        b.setText("중지")
        self._thread = FindThread(names, pubs, folders, self.reg)
        self._thread.progress.connect(self.status.setText)
        self._thread.done.connect(self._found)
        self._thread.failed.connect(lambda m: self.status.setText(html.escape(m)))
        self._thread.finished.connect(lambda: b.setText(idle))
        self._thread.start()

    def _found(self, r: regclean.Result | None):
        if r is None:
            self.status.setText("멈췄어요.")
            return
        self.result = r
        self._fill()
        e = html.escape
        if self.whole:
            self._found_all(r)
            return
        if not r.traces:
            text = "남은 흔적을 찾지 못했어요. 이름을 다르게(영어·일본어 원래 이름, 회사 이름) 넣어서도 찾아보세요."
        else:
            text = f"{len(r.traces)}개를 찾았어요. 체크한 것만 지워요."
        if r.alive:
            names = " · ".join(e(p.name) for p in r.alive[:3])
            text += (f"<br><span style='color:#9a6700'>⚠ <b>{names}</b>은(는) 아직 깔려 있어 보여요. 먼저 [설치된 프로그램]에서 제거하고, "
                     "그래도 안 되면 여기서 지우세요. 그래서 하나도 미리 고르지 않았어요.</span>")
        if r.skipped:
            text += f"<br><span style='color:#57606a'>다른 프로그램도 쓰는 곳 {len(r.skipped)}개는 뺐어요.</span>"
        self.status.setText(text)
        self.status.setToolTip("\n".join(r.skipped[:15]))

    def _found_all(self, r: regclean.Result):
        sure = sum(t.confidence == "high" for t in r.traces)
        if not r.traces:
            text = "가리키는 폴더나 파일이 없는 흔적은 하나도 없어요. 깨끗해요."
        else:
            text = (f"{len(r.traces):,}개를 찾았어요. 그중 확실한 {sure:,}개만 미리 체크했어요. 나머지는 '왜 찾았나'를 보고 고르세요."
                    if sure else f"{len(r.traces):,}개를 찾았는데 확실한 것은 없어요. '왜 찾았나'를 보고 필요한 것만 고르세요.")
            text += "<br><span style='color:#57606a'>지워도 PC가 빨라지지는 않아요. 다시 깔 때 꼬이는 것을 막는 용도예요.</span>"
        if r.skipped:
            text += "<br><span style='color:#57606a'>" + html.escape(" · ".join(r.skipped)) + ".</span>"
        self.status.setText(text)
        self.status.setToolTip("")

    def _fill(self):
        self.tree.blockSignals(True)
        self.tree.clear()
        r = self.result
        for t in r.traces if r else []:
            it = util.SortItem([t.display, CONF_LABEL[t.confidence], regclean.WHAT[t.what], t.name, t.reason])
            util.set_sort_keys(it, {1: {"high": 0, "medium": 1, "low": 2}[t.confidence]})
            it.setData(0, ROLE, t)
            it.setToolTip(0, "\n".join(p.key + (f" → {p.value}" if p.value is not None else "") for p in t.parts))
            it.setToolTip(4, t.reason)
            it.setForeground(1, QColor(COLOR[t.confidence]))
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            on = t.confidence == "high" and not r.alive
            it.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            self.tree.addTopLevelItem(it)
        self.tree.blockSignals(False)
        self._sync()

    # ---------- 고르기 ----------
    def _items(self):
        return [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]

    def _checked(self) -> list[regclean.Trace]:
        return [it.data(0, ROLE) for it in self._items() if it.checkState(0) == Qt.CheckState.Checked]

    def _check(self, confs: set[str]):
        for it in self._items():
            it.setCheckState(0, Qt.CheckState.Checked if it.data(0, ROLE).confidence in confs else Qt.CheckState.Unchecked)

    def _sync(self):
        n = len(self._checked())
        self.sel.setText(f"{n}개 고름" if n else "")
        self.btn_del.setEnabled(n > 0 and not self.is_busy())

    def _menu(self, pos):
        it = self.tree.itemAt(pos)
        if it is None:
            return
        t: regclean.Trace = it.data(0, ROLE)
        m = QMenu(self)
        name = t.name.rsplit("\\", 1)[-1]
        if self.whole and t.what in ("uninstall", "msi", "software", "vstore") and not regclean.usable(name):
            m.addAction(f"'{name}' 이름으로 더 찾기", lambda: self.look_for([name]))
        m.addAction("경로 복사", lambda: QApplication.clipboard().setText("\n".join(p.key for p in t.parts)))
        many = [i.data(0, ROLE) for i in self.tree.selectedItems()]
        if it.isSelected() and len(many) > 1:  # 1.11.0
            m.addAction(f"고른 {len(many):,}줄 지우기…\tDelete", lambda: self._delete(many))
            m.addAction("이것만 지우기…", lambda: self._delete([t]))
        else:
            m.addAction("이것만 지우기…\tDelete", lambda: self._delete([t]))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    # ---------- 지우기 ----------
    def _delete_pressed(self):
        if self.is_busy():
            return
        picked = [it.data(0, ROLE) for it in self.tree.selectedItems()]
        sel = util.pick_for_delete(self, self._checked(), picked, "개", "레지스트리 지우기")
        if sel:
            self._delete(sel)

    def _delete(self, sel: list[regclean.Trace]):
        if not sel or self.is_busy():
            return
        unsure = [t for t in sel if t.confidence == "low"]
        text = f"레지스트리 {len(sel)}개를 지울까요?\n\n" + "\n".join(f"• {t.name} — {regclean.WHAT[t.what]}" for t in sel[:10])
        if len(sel) > 10:
            text += f"\n… 외 {len(sel) - 10}개"
        text += "\n\n하나씩 백업(.reg)한 뒤 지우고, [기록]에서 되돌릴 수 있어요. 프로그램 파일과 폴더는 건드리지 않아요."
        if self.result and self.result.alive:
            text += "\n\n⚠ 아직 깔려 있어 보이는 프로그램이에요. 지우면 그 프로그램이 안 켜지거나 제거가 안 될 수 있어요."
        if unsure:
            text += f"\n\n⚠ {len(unsure)}개는 이름 일부만 겹쳐서 다른 프로그램 것일 수 있어요."
        saves = [t for t in sel if t.save]
        if saves:
            text += f"\n\n⚠ {len(saves)}개는 게임 설정이에요. 게임에 따라 세이브도 여기 있어서 처음부터 다시 하게 될 수 있어요."
        if any(t.admin for t in sel) and os.name == "nt" and not uninstall.is_admin():
            text += "\n\n모든 사용자용(HKLM)은 관리자 권한이 있어야 지워져요. 위의 [관리자 권한으로 다시 열기]를 먼저 누르는 게 좋아요."
        box = QMessageBox(QMessageBox.Icon.Question, "레지스트리 지우기", text, parent=self)
        yes = box.addButton("백업하고 지우기", QMessageBox.ButtonRole.AcceptRole)
        no = box.addButton("취소", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(no)
        box.exec()
        if not util.clicked_is(box, yes):
            return
        self._sent = sel
        self._move = MoveThread(self.s, f"레지스트리 흔적 지우기: {sel[0].name}" + (f" 외 {len(sel) - 1}개" if len(sel) > 1 else ""), regclean.moves(sel), kind="programs")
        self._move.done.connect(self._deleted)
        self._move.failed.connect(lambda m: QMessageBox.critical(self, "오류", m))
        self._move.finished.connect(self._sync)
        self._move.start()
        self._sync()

    def _deleted(self, _bid, res):
        lines = [f"레지스트리 {res.ok}곳을 지웠어요. [기록]에서 되돌릴 수 있어요."] if res.ok else ["아무것도 지우지 못했어요."]
        if res.failed:
            lines.append("지우지 못한 것:\n" + "\n".join(f"• {p}\n   {why}" for p, why in res.failed[:8]))
            if os.name == "nt" and not uninstall.is_admin():
                lines.append("모든 사용자용(HKLM)은 관리자 권한이 있어야 지울 수 있어요. [관리자 권한으로 다시 열기] 뒤 다시 해 보세요.")
        elif res.ok and not self.whole:
            lines.append("이제 프로그램을 다시 깔아 보세요. PC를 한 번 껐다 켠 뒤에 깔면 더 확실해요.")
        QMessageBox.information(self, "레지스트리 지우기", "\n\n".join(lines))
        bad = {p.lower() for p, _w in res.failed}
        gone = {id(t) for t in self._sent if not any(p.key.lower() in bad for p in t.parts)}
        if self.result:
            self.result.traces = [t for t in self.result.traces if id(t) not in gone]
            self._fill()
        self.moved.emit()
