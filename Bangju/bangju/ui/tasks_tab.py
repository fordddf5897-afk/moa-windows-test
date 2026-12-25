"""작업 관리 화면 (0.13): 실행 중인 프로그램 · 시작할 때 켜지는 프로그램 · 메모리 상태와 경고.

- 위: 메모리를 '사용 중 / 캐시됨 / 비어 있음'으로 나눈 막대(이름은 1.1.3부터 작업 관리자와 같게), CPU·드라이브·그래픽카드 한 줄, 지금 경고.
- 실행 중: 앱별로 묶은 목록(쉬운 이름·하는 일·안전도·메모리·CPU). 끝내기는 창에 '닫기'를 먼저 보낸다.
  '필요 없음'에 체크해 둔 것은 [필요 없음 표시한 것 닫기]로 한꺼번에 닫는다(체크는 저장됨, 기본은 아무것도 없음).
- 시작할 때: 윈도우 작업 관리자 '시작 앱'과 같은 켜기·끄기. 기본으로는 아무것도 바꾸지 않고, 체크를 바꾼 뒤
  [바꾼 것 적용]을 눌러야 바뀐다.
"""

from __future__ import annotations

import html
import os
import time

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSizePolicy, QTabWidget,
    QTextBrowser, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from bangju.core import fmt, health, startup, tasks
from bangju.settings import Settings
from bangju.ui import theme, util
from bangju.ui.ai_box import AskAIBox

KEY = Qt.ItemDataRole.UserRole + 10
PID = Qt.ItemDataRole.UserRole + 11
SAFETY_COLOR = {tasks.CORE: "#cf222e", tasks.WINDOWS: "#9a6700", tasks.APP: "#1a7f37", tasks.SELF: "#0969da",
                tasks.UNKNOWN: "#57606a"}
C_NAME, C_SAFE, C_MEM, C_CPU, C_N, C_UNNEEDED, C_START, C_DESC, C_PATH = range(9)


def _gb(n: int) -> str:
    return f"{n / health.GB:.1f}GB"


# ---------- 메모리 막대 ----------
class MemoryBar(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.mem = health.Memory()
        self.setMinimumHeight(22)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_memory(self, m: health.Memory):
        self.mem = m
        self.setToolTip(
            "이름은 윈도우 작업 관리자 → 성능 → 메모리와 같아요.\n"
            f"사용 중 {_gb(m.used)} (파랑): 프로그램과 윈도우가 지금 쓰는 램\n"
            f"캐시됨 {_gb(m.cache)} (회색): 최근에 연 파일 등을 램에 남겨 둔 것. 다시 열 때 빨라지고, 프로그램이 램을 "
            "필요로 하면 바로 비워 줘요\n"
            f"사용 가능 {_gb(m.available)}: 프로그램이 지금 바로 가져다 쓸 수 있는 램 (캐시됨 대부분 + 비어 있음)\n"
            f"비어 있음 {_gb(m.free)} (막대의 빈 곳): 아무것도 안 든 램\n"
            f"커밋됨 {_gb(m.commit)} / {_gb(m.commit_limit)}: 프로그램들이 '이만큼 쓸게요' 하고 받아 둔 양과 한도. "
            "한도 = 램 + 페이지 파일(램이 모자랄 때 디스크를 램처럼 쓰는 곳). 다 차면 프로그램이 튕겨요\n"
            "작업 관리자는 1초마다, 여기는 3초마다 새로 재서 잠깐 다를 수 있어요. "
            "작업 관리자 '프로세스' 탭 맨 위의 '메모리 N%'는 램만 센 것(= 여기 '램 N%')이에요")
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QColor(theme.col("#d0d7de")))
        p.setBrush(QColor(theme.col("#f6f8fa")))
        p.drawRoundedRect(r, 5, 5)
        m = self.mem
        if not m.total:
            return
        x = r.left()
        pct = m.used_pct
        used_col = "#cf222e" if pct >= 93 else "#9a6700" if pct >= 85 else "#0969da"
        for size, colr in ((m.used, used_col), (m.cache, "#8c959f")):
            w = r.width() * size / m.total
            if w <= 0:
                continue
            c = QColor(theme.col(colr))
            if colr == "#8c959f":
                c.setAlpha(110)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(QRectF(x, r.top(), w, r.height()), 5, 5)
            x += w


# ---------- 오른쪽 설명 ----------
class TaskPanel(QWidget):
    endRequested = Signal(object)  # tasks.Group

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(200)
        self.group: tasks.Group | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        self.heading = QLabel("작업 관리")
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
        self.btn_open.clicked.connect(lambda: self.group and self.group.exe and util.reveal(self.group.exe))
        self.btn_end = QPushButton("끝내기…")
        self.btn_end.clicked.connect(lambda: self.group and self.endRequested.emit(self.group))
        row.addWidget(self.btn_open)
        row.addWidget(self.btn_end)
        lower_l.addLayout(row)
        self.ai = AskAIBox()
        lower_l.addWidget(self.ai)
        lower_area = util.scrollable(lower)
        lower_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        lower_area.setMinimumHeight(40)
        self.split = util.vsplit(None, "", self.body, lower_area, stretch=(1, 0))
        lay.addWidget(self.split, 1)
        self.show_empty()

    def show_empty(self):
        self.group = None
        self.heading.setText("작업 관리")
        self.body.setHtml("<p style='color:#57606a'>왼쪽 목록에서 프로그램을 누르면 무엇인지, 끝내도 되는지 여기에 나와요.</p>")
        self.btn_open.hide()
        self.btn_end.hide()
        self.ai.clear()

    def show_group(self, g: tasks.Group, entry: startup.Entry | None = None):
        same = self.group is not None and self.group.key == g.key
        self.group = g
        e = html.escape
        self.heading.setText(g.name)
        colr = SAFETY_COLOR.get(g.safety, "#57606a")
        rows = [("하는 일", g.desc), ("파일 설명", g.file_desc), ("만든 회사", g.company),
                ("실행 파일", g.exe or (g.procs[0].name if g.procs else "")),
                ("메모리", _gb(g.mem) if g.mem >= health.GB else fmt.size(g.mem)), ("CPU", f"{g.cpu:.1f}%"),
                ("프로세스", f"{g.count}개"), ("창", ", ".join(p.title for p in g.procs if p.title)[:300]),
                ("시작할 때", ("켜짐" if entry.enabled else "꺼 둠") + f" · {entry.where}" if entry else ""),
                ("명령줄", next((p.cmdline for p in g.procs if p.cmdline), "")),
                ("사용자", next((p.user for p in g.procs if p.user), ""))]
        table = "<table cellspacing='0' cellpadding='2'>" + "".join(
            f"<tr><td style='color:#57606a;padding-right:10px;white-space:nowrap' valign='top'>{e(k)}</td>"
            f"<td>{e(str(v))}</td></tr>" for k, v in rows if v) + "</table>"
        safety = (f"<p><b style='color:{colr}'>{e(tasks.SAFETY_NAMES[g.safety])}</b> — "
                  f"{e(tasks.SAFETY_TEXT[g.safety])}</p>")
        hung = "<p><b style='color:#cf222e'>응답 없음</b> — 창이 응답하지 않아요.</p>" if g.hung else ""
        self.body.setHtml(safety + hung + table)
        self.btn_open.setVisible(bool(g.exe))
        self.btn_end.setVisible(g.can_end)
        if not same:
            self.ai.set_subject("process", {"이름": g.exe_name, "쉬운 이름": g.name, "경로": g.exe,
                                            "파일 설명": g.file_desc, "회사": g.company, "프로세스 수": g.count},
                                search=f"{g.exe_name} 프로세스")


# ---------- 화면 ----------
class TasksTab(QWidget):
    adminRequested = Signal()
    openPage = Signal(str)  # 'usage' 등
    healthToggled = Signal(bool)
    refreshRequested = Signal()

    def __init__(self, settings: Settings, panel: TaskPanel, parent=None):
        super().__init__(parent)
        self.s = settings
        self.panel = panel
        self.panel.endRequested.connect(lambda g: self.end_groups([g]))
        self.groups: list[tasks.Group] = []
        self.alerts: list[health.Alert] = []
        self.items: dict[str, QTreeWidgetItem] = {}
        self.entries: list[startup.Entry] = []
        self._pending: dict[int, bool] = {}
        self._filling = False
        self._paused = False

        lay = QVBoxLayout(self)
        if not tasks.available():
            msg = QLabel("작업 관리에 필요한 구성 요소(psutil)가 아직 설치되지 않았어요. 방주를 닫고 run.bat을 다시 실행하면 "
                         "설치돼요(인터넷 필요, 약 0.3MB). 설치가 안 되면 .venv\\optional.installed 파일을 지우고 다시 실행해 보세요.")
            msg.setWordWrap(True)
            lay.addWidget(msg)
            lay.addStretch(1)
            self.ok = False
            return
        self.ok = True

        # ----- 위: 상태 ----- (1.1.3: 아래 목록과의 경계선을 끌어 높이를 바꾼다)
        head = QWidget()
        hl = QVBoxLayout(head)
        hl.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        top.addWidget(QLabel("메모리"))
        self.bar = MemoryBar()
        top.addWidget(self.bar, 1)
        self.mem_text = QLabel("")
        hl.addLayout(top)
        hl.addWidget(self.mem_text)  # 1.1.1: 막대 아래 한 줄 (막대 옆에 두면 글이 길 때 화면이 넓어짐)
        self.info = QLabel("")
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color:#57606a")
        hl.addWidget(self.info)
        self.warn = QLabel("")
        self.warn.setWordWrap(True)
        self.warn.setTextFormat(Qt.TextFormat.RichText)
        self.warn.linkActivated.connect(self._on_link)
        hl.addWidget(self.warn)
        trow = QHBoxLayout()
        self.chk_health = QCheckBox("PC 상태 알림 (닫아도 트레이에서)")  # 1.1.7: 짧게
        self.chk_health.setToolTip("방주를 닫아도 트레이에서 위험할 때 알려 줘요.\n메모리가 거의 다 참·프로그램이 튕길 위험·CPU가 오래 바쁨·응답 없음·드라이브 남은 용량 부족·"
                                   "그래픽카드 온도와 메모리(·CPU 온도)를 15초마다 봐요. 같은 알림은 30분에 한 번"
                                   "(드라이브는 하루에 한 번), 더 위험해지면 바로 알려요. 경고마다 [알림 끄기]로 끌 수 있어요.")
        self.chk_health.toggled.connect(self.healthToggled.emit)
        trow.addWidget(self.chk_health)
        trow.addStretch(1)
        hl.addLayout(trow)

        self.tabs = QTabWidget()
        head_area = util.scrollable(head)
        head_area.setMinimumHeight(60)
        self.split = util.vsplit(settings, "tasks_page", head_area, self.tabs, stretch=(0, 1), fit=(0,))
        lay.addWidget(self.split, 1)
        self.tabs.addTab(self._running_page(), "실행 중인 프로그램")
        self.tabs.addTab(self._startup_page(), "시작할 때 켜지는 프로그램")
        self.tabs.currentChanged.connect(lambda i: i == 1 and not self.entries and self.load_startup())

    # ---------- 실행 중 ----------
    def _running_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        row = util.Responsive(spacing=6)  # 1.1.2: 좁으면 [필요 없음 표시한 것 닫기]를 아래 줄로
        vrow = QHBoxLayout()
        vrow.setContentsMargins(0, 0, 0, 0)
        vrow.addWidget(QLabel("보기"))
        self.view = QComboBox()
        for key, label in (("all", "모두"), ("windowed", "창이 있는 것"), ("background", "창 없이 도는 것"),
                           ("apps", "설치한 프로그램만"), ("unneeded", "필요 없음 표시한 것")):
            self.view.addItem(label, key)
        self.view.currentIndexChanged.connect(lambda *_: self._fill(force=True))
        vrow.addWidget(self.view)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("이름으로 거르기")
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(lambda *_: self._fill(force=True))
        vrow.addWidget(self.filter, 1)
        row.add(vrow, 1)
        self.btn_unneeded = QPushButton("필요 없음 표시한 것 닫기")
        self.btn_unneeded.setToolTip("'필요 없음'에 체크해 둔 프로그램 중 지금 켜져 있는 것을 한꺼번에 닫아요")
        self.btn_unneeded.clicked.connect(self._close_unneeded)
        row.add(self.btn_unneeded)
        lay.addWidget(row)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["이름", "안전도", "메모리", "CPU", "개수", "필요 없음", "시작할 때", "하는 일", "위치"])
        util.drag_select(self.tree, many=self._mark_unneeded, check_col=C_UNNEEDED)
        self.tree.setAlternatingRowColors(True)
        self.sorter = util.setup_tree(self.tree, {C_NAME: 220, C_SAFE: 118, C_MEM: 80, C_CPU: 60, C_N: 50,
                                                  C_UNNEEDED: 70, C_START: 70, C_DESC: 320},
                                      first_desc={C_MEM, C_CPU, C_N})
        self.sorter.col, self.sorter.order = C_MEM, Qt.SortOrder.DescendingOrder
        self.tree.itemSelectionChanged.connect(self._on_select)
        self.tree.itemChanged.connect(self._on_item_changed)
        util.delete_key(self.tree, lambda: self.end_groups(self._selected_groups()),
                        "Delete 키 = [끝내기…] (작업 관리자처럼, 먼저 물어봐요)")  # 1.6.0
        lay.addWidget(self.tree, 1)

        bottom = QHBoxLayout()
        self.btn_end = QPushButton("끝내기…")
        self.btn_end.clicked.connect(lambda: self.end_groups(self._selected_groups()))
        bottom.addWidget(self.btn_end)
        self.btn_folder = QPushButton("폴더 열기")
        self.btn_folder.clicked.connect(self._reveal)
        bottom.addWidget(self.btn_folder)
        self.btn_pause = QPushButton("새로 고침 멈추기")
        self.btn_pause.setCheckable(True)
        self.btn_pause.setToolTip("목록이 계속 바뀌어서 고르기 어려우면 잠깐 멈춰요")
        self.btn_pause.toggled.connect(self._set_paused)
        bottom.addWidget(self.btn_pause)
        self.count = QLabel("")
        self.count.setStyleSheet("color:#57606a")
        bottom.addWidget(self.count, 1)
        lay.addLayout(bottom)
        return w

    def _want(self, g: tasks.Group, view: str, text: str) -> bool:
        if text and text not in g.name.lower() and text not in g.exe_name.lower() and text not in g.desc.lower():
            return False
        if view == "windowed":
            return g.windows > 0
        if view == "background":
            return g.windows == 0
        if view == "apps":
            return g.safety in (tasks.APP, tasks.SELF)
        if view == "unneeded":
            return g.exe_name.lower() in self._unneeded()
        return True

    def _unneeded(self) -> set[str]:
        return {x.lower() for x in self.s.task_unneeded}

    def _startup_by_exe(self) -> dict[str, startup.Entry]:
        return {os.path.normcase(e.exe): e for e in self.entries if e.exe}

    def _fill(self, force: bool = False):
        if not self.ok or (self._paused and not force):
            return
        view, text = self.view.currentData(), self.filter.text().strip().lower()
        shown = [g for g in self.groups if self._want(g, view, text)]
        st = self._startup_by_exe()
        unneeded = self._unneeded()
        tree = self.tree
        self._filling = True
        tree.setUpdatesEnabled(False)
        keys = {g.key for g in shown}
        for k in list(self.items):
            if k not in keys:
                it = self.items.pop(k)
                tree.takeTopLevelItem(tree.indexOfTopLevelItem(it))
        for g in shown:
            it = self.items.get(g.key)
            if it is None:
                it = util.SortItem(tree)
                it.setData(0, KEY, g.key)
                self.items[g.key] = it
            it.setText(C_NAME, g.name + ("  (응답 없음)" if g.hung else ""))
            it.setToolTip(C_NAME, f"{g.exe_name}\n{g.desc}")
            it.setText(C_SAFE, tasks.SAFETY_NAMES[g.safety])
            it.setForeground(C_SAFE, QColor(SAFETY_COLOR.get(g.safety, "#57606a")))
            it.setToolTip(C_SAFE, tasks.SAFETY_TEXT[g.safety])
            it.setText(C_MEM, fmt.size(g.mem))
            it.setText(C_CPU, f"{g.cpu:.1f}%" if g.cpu >= 0.05 else "")
            it.setText(C_N, str(g.count))
            e = st.get(os.path.normcase(g.exe)) if g.exe else None
            it.setText(C_START, ("켜짐" if e.enabled else "꺼 둠") if e else "")
            it.setText(C_DESC, g.desc)
            it.setText(C_PATH, g.exe)
            it.setToolTip(C_PATH, g.exe)
            util.set_sort_keys(it, {C_MEM: g.mem, C_CPU: g.cpu, C_N: g.count})
            if g.can_end:
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                want = Qt.CheckState.Checked if g.exe_name.lower() in unneeded else Qt.CheckState.Unchecked
                if it.data(C_UNNEEDED, Qt.ItemDataRole.CheckStateRole) is None or it.checkState(C_UNNEEDED) != want:
                    it.setCheckState(C_UNNEEDED, want)
            if g.hung:
                it.setForeground(C_NAME, QColor("#cf222e"))
            else:
                it.setData(C_NAME, Qt.ItemDataRole.ForegroundRole, None)
            self._fill_children(it, g)
        self.sorter.apply()
        tree.setUpdatesEnabled(True)
        self._filling = False
        n_procs = sum(g.count for g in self.groups)
        running_unneeded = sum(1 for g in self.groups if g.can_end and g.exe_name.lower() in unneeded)
        self.btn_unneeded.setText(f"필요 없음 표시한 것 닫기 ({running_unneeded})")
        self.btn_unneeded.setEnabled(running_unneeded > 0)
        paused = " · 새로 고침 멈춤" if self._paused else ""
        self.count.setText(f"프로그램 {len(self.groups):,}개 · 프로세스 {n_procs:,}개 · 보이는 것 {len(shown):,}개{paused}")
        self._on_select(refresh_only=True)

    def _fill_children(self, it: QTreeWidgetItem, g: tasks.Group):
        if g.count <= 1:
            while it.childCount():
                it.removeChild(it.child(0))
            return
        have = {it.child(i).data(0, PID): it.child(i) for i in range(it.childCount())}
        pids = {p.pid for p in g.procs}
        for pid, ch in have.items():
            if pid not in pids:
                it.removeChild(ch)
        for p in g.procs:
            ch = have.get(p.pid)
            if ch is None:
                ch = util.SortItem(it)
                ch.setData(0, PID, p.pid)
            ch.setText(C_NAME, f"{p.title or p.name}  (번호 {p.pid})")
            ch.setText(C_MEM, fmt.size(p.mem))
            ch.setText(C_CPU, f"{p.cpu:.1f}%" if p.cpu >= 0.05 else "")
            ch.setText(C_DESC, p.cmdline[:200])
            ch.setToolTip(C_DESC, p.cmdline)
            util.set_sort_keys(ch, {C_MEM: p.mem, C_CPU: p.cpu, C_N: 1})

    def _on_item_changed(self, it: QTreeWidgetItem, col: int):
        if self._filling or col != C_UNNEEDED or it.parent() is not None:
            return
        g = self._group(it.data(0, KEY))
        if g is None:
            return
        name = g.exe_name.lower()
        cur = [x for x in self.s.task_unneeded if x.lower() != name]
        if it.checkState(C_UNNEEDED) == Qt.CheckState.Checked:
            cur.append(name)
        self.s.task_unneeded = cur
        self.s.save()
        self._fill(force=True)

    def _mark_unneeded(self, items, on: bool):
        """1.11.0: 고른 줄 모두 '필요 없음' 표시를 켜거나 끈다 (목록은 한 번만 다시 채운다)."""
        names = {g.exe_name.lower() for it in items if it.parent() is None and (g := self._group(it.data(0, KEY)))}
        cur = [x for x in self.s.task_unneeded if x.lower() not in names]
        self.s.task_unneeded = cur + sorted(names) if on else cur
        self.s.save()
        self._fill(force=True)

    def _group(self, key) -> tasks.Group | None:
        return next((g for g in self.groups if g.key == key), None)

    def _selected_groups(self) -> list[tasks.Group]:
        keys = []
        for it in self.tree.selectedItems():
            top = it.parent() or it
            k = top.data(0, KEY)
            if k not in keys:
                keys.append(k)
        return [g for g in (self._group(k) for k in keys) if g]

    def _on_select(self, refresh_only: bool = False):
        gs = self._selected_groups()
        if not gs:
            if not refresh_only:
                self.panel.show_empty()
            return
        g = gs[0]
        if refresh_only and (self.panel.group is None or self.panel.group.key != g.key):
            return
        e = self._startup_by_exe().get(os.path.normcase(g.exe)) if g.exe else None
        self.panel.show_group(g, e)

    def _reveal(self):
        gs = self._selected_groups()
        if gs and gs[0].exe:
            util.reveal(gs[0].exe)

    def _set_paused(self, on: bool):
        self._paused = on
        self.btn_pause.setText("다시 새로 고침" if on else "새로 고침 멈추기")
        if not on:
            self._fill(force=True)

    # ---------- 끝내기 ----------
    def _protect(self) -> set[int]:
        return tasks.protected_pids(self.groups) | tasks.self_pids()

    def end_groups(self, groups: list[tasks.Group], title: str = "끝내기"):
        can = [g for g in groups if g.can_end]
        blocked = [g for g in groups if not g.can_end]
        if not can:
            if blocked:
                QMessageBox.information(self, title, f"‘{blocked[0].name}’은(는) {tasks.SAFETY_NAMES[blocked[0].safety]}라서 "
                                                     "끝내지 않아요.")
            return
        names = "\n".join(f"• {g.name} ({g.count}개, {fmt.size(g.mem)})" for g in can[:12])
        if len(can) > 12:
            names += f"\n… 외 {len(can) - 12}개"
        win = [g for g in can if g.windows > 0]
        text = f"이것을 닫을까요?\n\n{names}\n\n"
        if win:
            text += ("창이 있는 프로그램에는 먼저 '닫기'를 보내요(X 버튼을 누른 것과 같아요). 저장할지 물으면 답해 주세요. "
                     "몇 초 뒤에도 안 꺼지면 강제로 끝낼지 다시 물어요.\n")
        if any(g.windows == 0 for g in can):
            text += "창이 없는 것은 바로 끝내요.\n"
        if any(g.safety == tasks.WINDOWS for g in can):
            text += "\n윈도우 기능이 들어 있어요: 끝내면 그 기능이 잠깐 안 될 수 있어요(대부분 윈도우가 다시 켜요)."
        if blocked:
            text += f"\n\n윈도우 핵심·방주 {len(blocked)}개는 빼고 닫아요."
        if QMessageBox.question(self, title, text) != QMessageBox.StandardButton.Yes:
            return
        # 0.13.1: 프로그램마다 결과(닫음·못 닫음·다시 켜짐)를 모아서 끝에 한 번에 알려 준다
        job = {"title": title, "groups": can, "started": time.time(), "why": {}}
        protect = self._protect()
        no_win = [p.pid for g in can if g.windows == 0 for p in g.procs]
        with_win = [p.pid for g in win for p in g.procs]
        if no_win:
            _ok, failed = tasks.terminate(no_win, protect)
            job["why"].update({pid: why for pid, why in failed})
        if with_win:
            n = tasks.close_windows(with_win)
            self._say(f"창 {n}개에 '닫기'를 보냈어요. 잠깐 기다려요…")
            QTimer.singleShot(5000, self, lambda: self._check_closed(job, win, with_win))
        else:
            QTimer.singleShot(3000, self, lambda: self._finish_end(job))
        self.refreshRequested.emit()

    def _check_closed(self, job: dict, groups: list[tasks.Group], pids: list[int]):
        left = tasks.alive(pids)
        if left:
            names = ", ".join(g.name for g in groups if any(p.pid in left for p in g.procs))
            r = QMessageBox.question(
                self, job["title"], f"아직 안 꺼진 것이 있어요: {names}\n\n저장할지 묻는 창이 떠 있을 수 있어요. "
                                    "그래도 강제로 끝낼까요?\n강제로 끝내면 저장하지 않은 작업은 사라져요.")
            if r == QMessageBox.StandardButton.Yes:
                _ok, failed = tasks.terminate(left, self._protect())
                job["why"].update({pid: why for pid, why in failed})
            else:
                job["why"].update({pid: "닫지 않고 두기로 했어요" for pid in left})
        QTimer.singleShot(3000, self, lambda: self._finish_end(job))

    def _finish_end(self, job: dict):
        """닫은 뒤 몇 초 지나서: 남은 것·다시 켜진 것을 찾아 알려 준다."""
        closed, failed, again = tasks.outcome(job["groups"], job["started"], job["why"])
        self.refreshRequested.emit()
        if not failed and not again:
            self._say(f"{len(closed)}개를 닫았어요: " + ", ".join(g.name for g in closed[:6]))
            return
        lines = []
        if closed:
            lines.append("닫음: " + ", ".join(g.name for g in closed))
        need_admin = False
        for g, why in failed:
            lines.append(f"못 닫음: {g.name} — {why}")
            need_admin = need_admin or "권한" in why
        if again:
            lines.append("다시 켜짐: " + ", ".join(g.name for g in again) + " — " + tasks.AGAIN_TEXT)
        if need_admin:
            lines.append("\n관리자 권한으로 도는 프로그램은 방주를 관리자 권한으로 다시 열어야 닫을 수 있어요.")
        box = QMessageBox(QMessageBox.Icon.Information, job["title"], "\n".join(lines), parent=self)
        admin = box.addButton("관리자 권한으로 다시 열기", QMessageBox.ButtonRole.ActionRole) if need_admin else None
        box.addButton("확인", QMessageBox.ButtonRole.AcceptRole)
        util.mark_clicks(admin)
        box.exec()
        if admin is not None and util.clicked_is(box, admin):
            self.adminRequested.emit()

    def _close_unneeded(self):
        un = self._unneeded()
        gs = [g for g in self.groups if g.can_end and g.exe_name.lower() in un]
        if gs:
            self.end_groups(gs, "필요 없음 표시한 것 닫기")

    def _say(self, msg: str):
        win = self.window()
        if hasattr(win, "statusBar"):
            win.statusBar().showMessage(msg, 8000)

    # ---------- 재기 결과 ----------
    def set_snapshot(self, snap: health.Snapshot, alerts: list[health.Alert]):
        if not self.ok:
            return
        self.alerts = alerts
        m = snap.mem
        self.bar.set_memory(m)
        self.mem_text.setText(f"램 {m.used_pct:.0f}% · 사용 중 {_gb(m.used)} · 사용 가능 {_gb(m.available)} · "
                              f"캐시됨 {_gb(m.cache)} · 전체 {_gb(m.total)}")
        cpu = f"CPU {snap.cpu:.0f}%"
        if snap.cpu_temp is not None:
            cpu += f" {snap.cpu_temp.temp:.0f}°C"
        parts = [cpu, f"커밋됨 {m.commit_pct:.0f}% ({_gb(m.commit)} / {_gb(m.commit_limit)})"]
        if snap.disk_total:
            parts.append(f"{health.system_drive().rstrip(chr(92))} 남은 용량 {_gb(snap.disk_free)}")
        for g in snap.gpus:
            t = f"{g.name}"
            if g.temp is not None:
                t += f" {g.temp}°C"
            if g.mem_total:
                t += f" · 그래픽 메모리 {_gb(g.mem_used)} / {_gb(g.mem_total)}"
            if g.load is not None:
                t += f" · 사용 {g.load}%"
            parts.append(t)
        if not snap.gpus:
            parts.append("그래픽카드 온도: NVIDIA만 읽어요")
        hint = health.lhm_hint(snap.lhm_running, snap.coretemp_running) if snap.cpu_temp is None else ""
        tail = f" · {hint}" if hint else ""
        self.info.setText(" · ".join(parts) + tail)
        self.info.setToolTip("커밋됨: 램과 가상 메모리(페이지 파일)를 합친 한도 중 프로그램들이 쓰기로 잡아 둔 양이에요. "
                             "윈도우 작업 관리자 → 성능 → 메모리의 '커밋됨'과 같은 값이에요(같은 윈도우 기능으로 읽어요). "
                             "100%가 되면 프로그램이 튕겨요.\n"
                             "작업 관리자 '프로세스' 탭 맨 위의 '메모리 N%'는 램만 센 것이라 이 %와 달라요. "
                             "램만 센 %는 위 막대에 마우스를 올리면 보여요."
                             + (f"\nCPU 온도: {snap.cpu_temp.source}에서 읽어요 ({snap.cpu_temp.name})."
                                if snap.cpu_temp is not None else ""))
        self._show_alerts(alerts)
        if snap.groups:
            self.groups = snap.groups
            if self.isVisible():
                self._fill()

    def _show_alerts(self, alerts: list[health.Alert]):
        muted = set(self.s.health_muted)
        e = html.escape
        if not alerts:
            text = "<span style='color:#1a7f37'>✓ 지금은 걱정할 곳이 없어요.</span>"
            if muted:
                names = ", ".join(health.KIND_NAMES.get(k, k) for k in sorted(muted))
                text += (f" <span style='color:#57606a'>(트레이 알림 꺼 둔 것: {e(names)} "
                         "<a href='unmute:*'>[모두 다시 켜기]</a>)</span>")
            self.warn.setText(theme.css(text))
            return
        lines = []
        for a in alerts[:6]:
            colr = "#cf222e" if a.level == health.DANGER else "#9a6700"
            link = ""
            if a.action.startswith("end:"):
                link = f" <a href='{e(a.action)}'>[보기]</a>"
            elif a.action == "usage":
                link = " <a href='usage'>[용량 보기]</a>"
            k = health.kind(a.key)
            if k in muted:
                link += f" <span style='color:#57606a'>(트레이 알림 꺼 둠)</span> <a href='unmute:{k}'>[알림 켜기]</a>"
            else:
                link += f" <a href='mute:{k}'>[알림 끄기]</a>"
            lines.append(f"<b style='color:{colr}'>⚠ {e(a.title)}</b> — {e(a.text)}{link}")
        self.warn.setText(theme.css("<br>".join(lines)))

    def _on_link(self, href: str):
        if href.startswith(("mute:", "unmute:")):
            k = href.split(":", 1)[1]
            cur = [x for x in self.s.health_muted if x != k]
            if href.startswith("mute:"):
                cur.append(k)
                self._say(f"‘{health.KIND_NAMES.get(k, k)}’ 경고는 이제 트레이 알림으로 띄우지 않아요. 이 화면에는 계속 보여요.")
            elif k == "*":
                cur = []
            self.s.health_muted = cur
            self.s.save()
            self._show_alerts(self.alerts)
            return
        if href.startswith("end:"):
            it = self.items.get(href[4:])
            if it is None:
                self.view.setCurrentIndex(0)
                self.filter.clear()
                self._fill(force=True)
                it = self.items.get(href[4:])
            if it is not None:
                self.tabs.setCurrentIndex(0)
                self.tree.clearSelection()
                it.setSelected(True)
                self.tree.scrollToItem(it)
        else:
            self.openPage.emit(href)

    # ---------- 시작할 때 ----------
    def _startup_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        note = QLabel("체크 = 윈도우에 로그인할 때 자동으로 켜져요. 체크를 바꾸고 [바꾼 것 적용]을 눌러야 바뀌어요. "
                      "지우는 게 아니라 윈도우 작업 관리자의 '시작 앱'처럼 켜짐·꺼짐 표시만 바꿔서, 언제든 다시 켤 수 있어요. "
                      "작업 스케줄러로 켜지는 프로그램(예: 바탕화면 변경기)은 여기 나오지 않아요.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#57606a")
        lay.addWidget(note)
        self.st_tree = QTreeWidget()
        util.no_delete_key(self.st_tree, "시작 프로그램은 지우지 않고 켜고 끄기만 한다")
        util.drag_select(self.st_tree, many="each")
        self.st_tree.setHeaderLabels(["켜기", "이름", "하는 일", "실행 파일", "등록된 곳", "지금"])
        self.st_tree.setRootIsDecorated(False)
        self.st_tree.setAlternatingRowColors(True)
        self.st_sorter = util.setup_tree(self.st_tree, {0: 50, 1: 200, 2: 260, 3: 280, 4: 170})
        self.st_tree.itemChanged.connect(self._on_startup_changed)
        lay.addWidget(self.st_tree, 1)
        # 1.1.7: 버튼 셋을 한 줄에 묶어 두어서 윈도우 글꼴·좁은 창에서 화면이 넓어졌다 → 좁으면 다음 줄로, 안내 글은 아래 줄에
        self.btn_apply = QPushButton("바꾼 것 적용")
        util.primary(self.btn_apply)
        self.btn_apply.clicked.connect(self._apply_startup)
        self.btn_revert = QPushButton("처음대로")
        self.btn_revert.clicked.connect(self.load_startup)
        self.btn_admin = QPushButton("관리자 권한으로 다시 열기")
        self.btn_admin.setToolTip("모든 사용자용 항목을 바꾸려면 관리자 권한이 필요해요")
        self.btn_admin.clicked.connect(self.adminRequested.emit)
        lay.addWidget(util.action_row([self.btn_apply, self.btn_revert], None, [self.btn_admin]))
        self.st_note = QLabel("")
        self.st_note.setStyleSheet("color:#57606a")
        util.fluid(self.st_note)
        lay.addWidget(self.st_note)
        return w

    def load_startup(self):
        if not self.ok:
            return
        from bangju.core.uninstall import is_admin

        admin = os.name == "nt" and is_admin()
        self.entries = startup.list_entries()
        self._pending.clear()
        running = {os.path.normcase(g.exe) for g in self.groups if g.exe}
        self._filling = True
        self.st_tree.clear()
        need_admin = 0
        mine_off = set(self.s.startup_off)
        self._again = []
        for i, e in enumerate(self.entries):
            it = util.SortItem(self.st_tree)
            it.setData(0, KEY, i)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(0, Qt.CheckState.Checked if e.enabled else Qt.CheckState.Unchecked)
            it.setText(1, e.display)
            it.setToolTip(1, f"{e.display}\n{e.command}")
            it.setText(2, startup.about(e))
            it.setText(3, e.exe)
            it.setToolTip(3, e.command)
            where = e.where
            now_txt = "실행 중" if e.exe and os.path.normcase(e.exe) in running else ""
            if e.ident in mine_off and e.enabled:
                # 방주가 껐는데 다시 켜져 있음 → 그 프로그램이 스스로 되돌린 것
                self._again.append(e)
                now_txt = "다시 켜짐"
                it.setForeground(5, QColor("#cf222e"))
                it.setToolTip(5, "방주가 껐는데 이 프로그램이 스스로 다시 켰어요. 그 프로그램의 설정에서 "
                                 "'윈도우 시작 때 실행'을 꺼야 해요.")
            it.setText(5, now_txt)
            if (e.machine and not admin) or e.policy:
                need_admin += 0 if e.policy else 1
                where += " · 정책으로 정해짐" if e.policy else " · 관리자 권한 필요"
                it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEnabled)
                it.setToolTip(0, "회사·학교 정책으로 정해져 있어요" if e.policy
                              else "모든 사용자용이라 관리자 권한이 있어야 바꿀 수 있어요 → 아래 [관리자 권한으로 다시 열기]")
            it.setText(4, where)
        self._filling = False
        self.btn_admin.setVisible(need_admin > 0)
        on = sum(1 for e in self.entries if e.enabled)
        note = f"{len(self.entries)}개 중 {on}개 켜짐"
        if need_admin:
            note += f" · 회색 {need_admin}개는 모든 사용자용이라 관리자 권한이 있어야 바꿀 수 있어요"
        if self._again:
            note += f" · 끈 뒤 스스로 다시 켜진 것 {len(self._again)}개(빨강): 그 프로그램 설정에서 꺼야 해요"
        self.st_note.setText(note)
        self._update_apply()

    def _on_startup_changed(self, it: QTreeWidgetItem, col: int):
        if self._filling or col != 0:
            return
        i = it.data(0, KEY)
        on = it.checkState(0) == Qt.CheckState.Checked
        if on == self.entries[i].enabled:
            self._pending.pop(i, None)
        else:
            self._pending[i] = on
        self._update_apply()

    def _update_apply(self):
        n = len(self._pending)
        self.btn_apply.setText(f"바꾼 것 적용 ({n}개)" if n else "바꾼 것 적용")
        self.btn_apply.setEnabled(n > 0)
        self.btn_revert.setEnabled(n > 0)

    def _apply_startup(self):
        if not self._pending:
            return
        off = [self.entries[i].display for i, on in self._pending.items() if not on]
        on = [self.entries[i].display for i, v in self._pending.items() if v]
        text = ""
        if off:
            text += "시작할 때 안 켜지게: " + ", ".join(off) + "\n"
        if on:
            text += "시작할 때 다시 켜지게: " + ", ".join(on) + "\n"
        text += "\n다음에 로그인할 때부터 적용돼요. 지금 켜져 있는 것은 그대로예요. 언제든 여기서 다시 바꿀 수 있어요."
        if QMessageBox.question(self, "시작할 때 켜지는 프로그램", text) != QMessageBox.StandardButton.Yes:
            return
        want = [(self.entries[i], v) for i, v in self._pending.items()]
        failed, self.s.startup_off = startup.apply(want, self.s.startup_off)  # 다시 읽어서 정말 바뀌었는지도 본다
        errors = [f"{e.display}: {why}" for e, why in failed]
        self.s.save()
        self.load_startup()
        self._fill(force=True)
        if errors:
            QMessageBox.warning(self, "시작할 때 켜지는 프로그램",
                                f"{len(want) - len(errors)}개는 바꿨어요.\n\n못 바꾼 것:\n" + "\n".join(errors[:12]))
        else:
            self._say(f"{len(want)}개를 바꿨어요. 다음 로그인부터 적용돼요. 윈도우 작업 관리자 → 시작 앱에도 똑같이 보여요.")
