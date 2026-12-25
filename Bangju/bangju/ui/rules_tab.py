"""자동 분류 탭: 기준 편집 → 미리보기 → 정리, 하루 한 번 자동 실행 등록.

1.22.0: 옮길 것 고르기·마지막 확인·안내 글은 core/rulejob.py (모아 안의 [자동 분류]·매일 자동 분류와 같은 것)."""

from __future__ import annotations

import os
from PySide6.QtCore import QFileSystemWatcher, Qt, QThread, QTime, QTimer, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
    QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMenu, QMessageBox,
    QProgressDialog, QPushButton, QRadioButton, QSpinBox, QTimeEdit, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget,
)

from bangju.core import filetypes, fmt, rulejob, rules, schedule
from bangju.core.scanner import Cancelled
from bangju.engine.menu.rules import default_rules
from bangju.settings import Settings
from bangju.ui import util
from bangju.ui.workers import MoveThread

ROLE = Qt.ItemDataRole.UserRole


class PlanThread(QThread):
    """옮길 것 고르기 (1.22.0: 하위 폴더가 많으면 오래 걸려서 화면이 멈추지 않게 따로)."""

    progress = Signal(int, int)
    done = Signal(object, object)
    failed = Signal(str)

    def __init__(self, s: Settings, rs: rules.RuleSet):
        super().__init__()
        self.s = s
        self.rs = rs

    def run(self):
        try:
            self.done.emit(*rulejob.make_plan(self.s, self.rs, self.isInterruptionRequested,
                                              lambda n, m: self.progress.emit(n, m)))
        except Cancelled:
            self.failed.emit("중지했어요.")
        except Exception as e:  # noqa: BLE001
            self.failed.emit(f"살펴보는 중 오류가 났어요: {e}")


class RuleDialog(QDialog):
    """기준 하나 고치기."""

    def __init__(self, rule: rules.Rule | None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("기준 고치기" if rule else "기준 추가")
        self.resize(560, 0)
        r = rule or rules.Rule(name="새 기준")
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(r.name)
        form.addRow("이름", self.name)

        form.addRow(QLabel("<b>이런 파일이면</b> (비워 두면 상관없음)"))
        self.kind = QComboBox()
        self.kind.addItem("상관없음", "")
        for k in rules.KIND_CHOICES:
            self.kind.addItem(filetypes.LABEL[k], k)
        self.kind.setCurrentIndex(max(self.kind.findData(r.kind), 0))
        form.addRow("종류", self.kind)
        self.ext = QLineEdit(", ".join(r.ext))
        self.ext.setPlaceholderText("예: jpg, png")
        form.addRow("확장자", self.ext)
        self.contains = QLineEdit(", ".join(r.name_contains))
        self.contains.setPlaceholderText("예: 스크린샷, Screenshot  (하나라도 들어 있으면)")
        form.addRow("이름에 들어간 글자", self.contains)
        self.older = QSpinBox()
        self.older.setRange(0, 3650)
        self.older.setSuffix(" 일 넘게 안 고친 것")
        self.older.setSpecialValueText("상관없음")
        self.older.setValue(r.older_than_days)
        form.addRow("오래된 파일만", self.older)
        self.min_size = QDoubleSpinBox()
        self.min_size.setRange(0, 1_000_000)
        self.min_size.setSuffix(" MB")
        self.min_size.setSpecialValueText("상관없음")
        self.min_size.setValue(r.min_size_mb)
        form.addRow("최소 크기", self.min_size)

        form.addRow(QLabel("<b>이렇게 해요</b>"))
        self.rb_move = QRadioButton("이 폴더로 옮기기")
        self.rb_q = QRadioButton("보관함으로 옮기기 (지우기)")
        grp = QButtonGroup(self)
        grp.addButton(self.rb_move)
        grp.addButton(self.rb_q)
        (self.rb_q if r.action == "quarantine" else self.rb_move).setChecked(True)
        form.addRow(self.rb_move)
        prow = QHBoxLayout()
        self.move_to = QLineEdit(r.move_to)
        self.move_to.setPlaceholderText(r"예: C:\Users\나\Pictures\받은 사진\{year}-{month}")
        browse = QPushButton("찾아보기…")
        browse.clicked.connect(self._browse)
        prow.addWidget(self.move_to, 1)
        prow.addWidget(browse)
        form.addRow("옮길 폴더", prow)
        from bangju.ui import dnd

        dnd.install(self.move_to,
                    lambda ps: f"‘{dnd.short(dnd.dirs(ps)[0])}’ 폴더로 옮기게 해요" if dnd.dirs(ps) else None,
                    lambda ps: self.move_to.setText(dnd.dirs(ps)[0]) if dnd.dirs(ps) else None)
        hint = QLabel("{year} {month} {day}를 넣으면 파일을 수정한 날짜로 바뀌어요. 폴더가 없으면 만들어요.")
        hint.setStyleSheet("color:#57606a")
        form.addRow("", hint)
        self.by_taken = QCheckBox("사진은 찍은 날짜로 (사진 정보에 날짜가 없으면 수정한 날짜)")
        self.by_taken.setToolTip("휴대폰·카메라 사진에 저장된 촬영 날짜(EXIF)로 {year}·{month}·{day}를 채워요.\n"
                                 "받은 날짜가 아니라 찍은 날짜로 폴더가 나뉘어요. 아이폰 HEIC도 돼요.")
        self.by_taken.setChecked(r.by_taken)
        form.addRow("", self.by_taken)
        form.addRow(self.rb_q)
        self.enabled = QCheckBox("이 기준 켜기")
        self.enabled.setChecked(r.enabled)
        form.addRow("", self.enabled)
        lay.addLayout(form)
        self.rb_move.toggled.connect(lambda on: (self.move_to.setEnabled(on), browse.setEnabled(on),
                                                 self.by_taken.setEnabled(on)))
        self.by_taken.setEnabled(self.rb_move.isChecked())
        self.move_to.setEnabled(self.rb_move.isChecked())
        browse.setEnabled(self.rb_move.isChecked())

        buttons = QDialogButtonBox()
        ok = buttons.addButton("저장", QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton("취소", QDialogButtonBox.ButtonRole.RejectRole)
        util.primary(ok)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.result_rule: rules.Rule | None = None

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "옮길 폴더 고르기")
        if d:
            self.move_to.setText(os.path.normpath(d))

    def _accept(self):
        r = rules.Rule(
            name=self.name.text().strip() or "이름 없는 기준",
            enabled=self.enabled.isChecked(),
            kind=self.kind.currentData(),
            ext=[x.lower().lstrip(".") for x in rules._as_list(self.ext.text())],
            name_contains=rules._as_list(self.contains.text()),
            older_than_days=self.older.value(),
            min_size_mb=self.min_size.value(),
            action="quarantine" if self.rb_q.isChecked() else "move",
            move_to=self.move_to.text().strip() if self.rb_move.isChecked() else "",
            by_taken=self.by_taken.isChecked() and self.rb_move.isChecked(),
        )
        problem = rulejob.rule_problem(r, Settings.load())
        if problem:
            QMessageBox.warning(self, "기준 확인", problem.replace("(move_to)", ""))
            return
        if r.describe_condition() == "모든 파일":
            ans = QMessageBox.question(
                self, "조건이 없어요",
                "조건이 하나도 없어서 이 기준보다 아래에 있는 기준은 쓰이지 않고, 남은 파일이 모두 이 기준으로 옮겨져요.\n그대로 저장할까요?",
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
        self.result_rule = r
        self.accept()


class RulesTab(QWidget):
    moved = Signal()

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.s = settings
        self.rs = rules.RuleSet()
        self.planned: list[rules.Planned] = []
        self._move: MoveThread | None = None
        self._look: PlanThread | None = None
        self._then = None  # 다 살펴본 뒤 할 일 (자동 분류 등록)
        self._closed = False
        self._saving = False

        lay = QVBoxLayout(self)
        top = util.Responsive(spacing=8, need=620)  # 1.1.2: 좁으면 '하루 한 번 자동'을 아래로

        # ----- 적용할 폴더 -----
        src_box = QGroupBox("분류할 폴더")
        sl = QVBoxLayout(src_box)
        self.sources = QTreeWidget()
        self.sources.setHeaderLabels(["폴더", "하위 폴더도"])
        self.sources.setRootIsDecorated(False)
        self.sources.setMaximumHeight(110)
        # 순서가 곧 목록 번호라서 정렬은 하지 않고, 폭만 조절
        util.setup_tree(self.sources, {0: 420}, sort=False)
        self.sources.itemChanged.connect(self._source_changed)
        sl.addWidget(self.sources)
        srow = QHBoxLayout()
        b = QPushButton("폴더 추가…")
        b.clicked.connect(self._add_source)
        srow.addWidget(b)
        b = QPushButton("빼기")
        b.clicked.connect(self._remove_source)
        util.delete_key(self.sources, self._remove_source)  # 1.1
        util.drag_select(self.sources, many=self._sources_deep, check_col=1)
        srow.addWidget(b)
        srow.addStretch(1)
        sl.addLayout(srow)
        top.add(src_box, 2)

        # ----- 자동 실행 -----
        auto_box = QGroupBox("하루 한 번 자동 분류 (작업 스케줄러)")
        al = QVBoxLayout(auto_box)
        arow = QHBoxLayout()
        arow.addWidget(QLabel("매일"))
        self.auto_time = QTimeEdit(QTime.fromString(self.s.rules_auto_time or "12:00", "HH:mm"))
        self.auto_time.setDisplayFormat("HH:mm")
        arow.addWidget(self.auto_time)
        self.btn_reg = QPushButton("등록")
        self.btn_unreg = QPushButton("해제")
        self.btn_reg.clicked.connect(self._register)
        self.btn_unreg.clicked.connect(self._unregister)
        arow.addWidget(self.btn_reg)
        arow.addWidget(self.btn_unreg)
        arow.addStretch(1)
        al.addLayout(arow)
        mrow = util.FlowLayout(spacing=6)  # 1.1.2: 좁으면 다음 줄로
        max_label = QLabel("한 번에 최대")
        self.auto_max = QSpinBox()
        self.auto_max.setRange(0, 100_000)
        self.auto_max.setSingleStep(50)
        self.auto_max.setSuffix(" 개")
        self.auto_max.setSpecialValueText("제한 없음")
        self.auto_max.setValue(self.s.rules_auto_max)
        self.auto_max.setToolTip("자동 분류할 파일이 이보다 많으면, 기준이 엉뚱한 곳에 걸렸을 수 있어서\n"
                                 "하나도 옮기지 않고 멈춰요. 다음에 앱을 켜면 알려 줘요.")
        self.auto_max.valueChanged.connect(self._on_auto_max)
        mrow.addWidget(util.pair(max_label, self.auto_max))
        mrow.addWidget(QLabel("까지 (넘으면 멈추고 알려 줘요)"))
        al.addLayout(mrow)
        self.auto_status = QLabel("")
        self.auto_status.setWordWrap(True)
        self.auto_status.setStyleSheet("color:#57606a")
        al.addWidget(self.auto_status)
        top.add(auto_box, 1)
        lay.addWidget(top)

        # ----- 기준 -----
        rule_box = QGroupBox("분류 기준")
        rl = QVBoxLayout(rule_box)
        rule_hint = QLabel("위에서부터 차례로 보고, 처음 맞는 기준 하나만 써요.")
        rule_hint.setStyleSheet("color:#57606a")
        rl.addWidget(util.fluid(rule_hint))  # 1.1.2: 묶음 제목이 길면 화면 폭이 넓어져서 안내 글로 뺐다
        self.rule_list = QTreeWidget()
        self.rule_list.setHeaderLabels(["켜기", "이름", "이런 파일이면", "이렇게 해요"])
        self.rule_list.setRootIsDecorated(False)
        self.rule_list.setMinimumHeight(90)  # 1.1.3: 아래 미리보기와의 경계선을 끌어 높이를 바꾼다
        h = self.rule_list.header()
        for c in (0, 1, 2):
            h.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        h.setStretchLastSection(True)
        # 기준은 위에서부터 차례로 적용되므로 정렬하지 않고(순서 = 우선순위), 폭만 조절
        util.setup_tree(self.rule_list, {0: 44, 1: 150, 2: 280}, sort=False)
        self.rule_list.itemDoubleClicked.connect(lambda *_: self._edit_rule())
        self.rule_list.itemChanged.connect(self._rule_toggled)
        util.delete_key(self.rule_list, self._delete_rule, "Delete 키 = 고른 기준 지우기 (먼저 물어봐요)")  # 1.6.0
        util.drag_select(self.rule_list, many=self._rules_on)
        rl.addWidget(self.rule_list)
        rrow = util.FlowLayout(spacing=6)  # 1.1.1: 좁으면 다음 줄로
        for text, fn in (("추가…", self._add_rule), ("고치기…", self._edit_rule), ("지우기", self._delete_rule),
                         ("위로", lambda: self._move_rule(-1)), ("아래로", lambda: self._move_rule(1))):
            b = QPushButton(text)
            b.clicked.connect(fn)
            rrow.addWidget(b)
        b = QPushButton("기준 파일 직접 열기")
        b.setToolTip(rules.rules_path())
        b.clicked.connect(lambda: util.open_path(rules.rules_path()))
        rrow.addWidget(b)
        b = QPushButton("기본 기준으로 되돌리기")
        b.clicked.connect(self._reset_rules)
        rrow.addWidget(b)
        rl.addLayout(rrow)
        self.rule_error = QLabel("")
        self.rule_error.setStyleSheet("color:#cf222e")
        self.rule_error.setWordWrap(True)
        self.rule_error.hide()
        rl.addWidget(self.rule_error)
        preview = QWidget()
        pl = QVBoxLayout(preview)
        pl.setContentsMargins(0, 0, 0, 0)

        # ----- 미리보기 -----
        prow = QHBoxLayout()
        self.btn_preview = QPushButton("미리보기")
        util.primary(self.btn_preview)
        self.btn_preview.clicked.connect(self.preview)
        prow.addWidget(self.btn_preview)
        self.btn_stop = QPushButton("중지")
        self.btn_stop.clicked.connect(lambda: self._look and self._look.requestInterruption())
        self.btn_stop.hide()
        prow.addWidget(self.btn_stop)
        self.status = QLabel("[미리보기]를 누르면 기준대로 옮길 파일을 먼저 보여 줘요. 이때는 아무것도 옮기지 않아요.")
        self.status.setStyleSheet("color:#57606a")
        self.status.setWordWrap(True)
        prow.addWidget(self.status, 1)
        pl.addLayout(prow)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["파일", "크기", "수정한 날짜", "옮길 곳"])
        self.tree.setAlternatingRowColors(True)
        self.tree.setMinimumHeight(180)
        # 기준별 묶음 안에서 정렬 (묶음 순서 = 기준 순서는 그대로)
        self.sorter = util.setup_tree(self.tree, {0: 300, 1: 80, 2: 125}, first_desc={1, 2}, groups=True)
        self.tree.itemChanged.connect(lambda *_: self._update_selection())
        self.tree.itemDoubleClicked.connect(self._open_item)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        util.no_delete_key(self.tree, "지우는 게 아니라 옮길 파일을 미리 보는 목록")
        util.drag_select(self.tree)
        pl.addWidget(self.tree, 1)

        b_all = QPushButton("모두 선택")
        b_none = QPushButton("모두 해제")
        b_all.clicked.connect(lambda: self._check_all(True))
        b_none.clicked.connect(lambda: self._check_all(False))
        self.sel_label = QLabel("")
        self.btn_run = QPushButton("고른 파일 옮기기…")
        util.primary(self.btn_run)
        self.btn_run.setEnabled(False)
        self.btn_run.clicked.connect(self._confirm_and_run)
        pl.addWidget(util.action_row([b_all, b_none], self.sel_label, [self.btn_run]))
        self.split = util.vsplit(self.s, "rules_page", rule_box, preview, stretch=(0, 1), fit=(0,))
        lay.addWidget(self.split, 1)

        # 기준 파일을 메모장으로 고치면 자동으로 다시 읽는다
        self.watcher = QFileSystemWatcher(self)
        self.watcher.fileChanged.connect(lambda _p: QTimer.singleShot(300, self, self.reload))
        self.reload(create=True)
        self.refresh_auto_status()

    # ---------- 기준 파일 ----------
    def reload(self, create: bool = False):
        if self._saving:
            return
        try:
            self.rs = rules.load_or_create(default_rules()) if create else rules.load()
            self.rule_error.hide()
        except FileNotFoundError:
            self.rs = default_rules()
            rules.save(self.rs)
        except rules.RuleError as e:
            self.rule_error.setText(f"기준 파일을 읽지 못했어요: {e}  ([기준 파일 직접 열기]로 고치거나 [기본 기준으로 되돌리기])")
            self.rule_error.show()
        path = rules.rules_path()
        if path not in self.watcher.files() and os.path.exists(path):
            self.watcher.addPath(path)
        self._fill_sources()
        self._fill_rules()

    def _save(self):
        self._saving = True
        try:
            rules.save(self.rs)
        finally:
            QTimer.singleShot(600, self, self._done_saving)
        self._fill_rules()
        from bangju.engine import counter

        c = counter.current()
        if c is not None:
            c.notify_changed("rules")  # 모아가 [자동 분류]를 보고 있으면 거기도 (1.22.0)

    def _done_saving(self):
        self._saving = False
        path = rules.rules_path()
        if path not in self.watcher.files():
            self.watcher.addPath(path)  # 파일을 바꿔 쓰면 감시가 풀리는 경우가 있다

    def _fill_sources(self):
        self.sources.blockSignals(True)
        self.sources.clear()
        for s in self.rs.sources:
            it = QTreeWidgetItem([s.path, ""])
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(1, Qt.CheckState.Checked if s.subfolders else Qt.CheckState.Unchecked)
            if not os.path.isdir(s.path):
                it.setForeground(0, QColor("#cf222e"))
                it.setToolTip(0, "폴더를 찾을 수 없어요")
            self.sources.addTopLevelItem(it)
        self.sources.blockSignals(False)

    def _fill_rules(self):
        self.rule_list.blockSignals(True)
        self.rule_list.clear()
        for i, r in enumerate(self.rs.rules):
            it = QTreeWidgetItem(["", r.name, r.describe_condition(), r.describe_action()])
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(0, Qt.CheckState.Checked if r.enabled else Qt.CheckState.Unchecked)
            it.setData(0, ROLE, i)
            if not r.enabled:
                for c in (1, 2, 3):
                    it.setForeground(c, QColor("#8c959f"))
            self.rule_list.addTopLevelItem(it)
        self.rule_list.blockSignals(False)

    def _source_changed(self, item, column):
        i = self.sources.indexOfTopLevelItem(item)
        if column == 1 and 0 <= i < len(self.rs.sources):
            self.rs.sources[i].subfolders = item.checkState(1) == Qt.CheckState.Checked
            self._save()

    def _add_source(self):
        d = QFileDialog.getExistingDirectory(self, "분류할 폴더 고르기")
        if d:
            d = os.path.normpath(d)
            if all(os.path.normcase(s.path) != os.path.normcase(d) for s in self.rs.sources):
                self.rs.sources.append(rules.Source(d))
                self._save()
                self._fill_sources()

    def add_sources(self, paths: list[str]) -> int:
        """끌어다 놓은 폴더를 분류할 폴더에 넣는다."""
        n = 0
        for d in paths:
            d = os.path.normpath(d)
            if os.path.isdir(d) and all(os.path.normcase(s.path) != os.path.normcase(d) for s in self.rs.sources):
                self.rs.sources.append(rules.Source(d))
                n += 1
        if n:
            self._save()
            self._fill_sources()
        return n

    def _remove_source(self):
        rows = sorted({self.sources.indexOfTopLevelItem(it) for it in self.sources.selectedItems()}, reverse=True)
        for i in rows:
            if 0 <= i < len(self.rs.sources):
                del self.rs.sources[i]
        if rows:
            self._save()
            self._fill_sources()

    def _sources_deep(self, items, on: bool):
        for it in items:
            i = self.sources.indexOfTopLevelItem(it)
            if 0 <= i < len(self.rs.sources):
                self.rs.sources[i].subfolders = on
        self._save()
        self._fill_sources()

    def _rules_on(self, items, on: bool):
        for i in [it.data(0, ROLE) for it in items]:
            self.rs.rules[i].enabled = on
        self._save()

    def _current_rule(self) -> int:
        it = self.rule_list.currentItem()
        return it.data(0, ROLE) if it else -1

    def _rule_toggled(self, item, column):
        i = item.data(0, ROLE)
        if column == 0 and i is not None:
            self.rs.rules[i].enabled = item.checkState(0) == Qt.CheckState.Checked
            self._save()

    def _add_rule(self):
        dlg = RuleDialog(None, self)
        if dlg.exec() and dlg.result_rule:
            self.rs.rules.append(dlg.result_rule)
            self._save()

    def _edit_rule(self):
        i = self._current_rule()
        if i < 0:
            return
        dlg = RuleDialog(self.rs.rules[i], self)
        if dlg.exec() and dlg.result_rule:
            self.rs.rules[i] = dlg.result_rule
            self._save()
            self.rule_list.setCurrentItem(self.rule_list.topLevelItem(i))

    def _delete_rule(self):
        rows = sorted({it.data(0, ROLE) for it in self.rule_list.selectedItems()})  # 1.11.0: 고른 것 모두
        if not rows:
            return
        names = [self.rs.rules[i].name for i in rows]
        text = f"'{names[0]}' 기준을 지울까요?" if len(rows) == 1 else \
            f"고른 기준 {len(rows)}개를 지울까요?\n\n" + "\n".join(f"• {n}" for n in names[:15]) \
            + (f"\n… 외 {len(names) - 15}개" if len(names) > 15 else "")
        if QMessageBox.question(self, "기준 지우기", text) == QMessageBox.StandardButton.Yes:
            for i in reversed(rows):
                del self.rs.rules[i]
            self._save()

    def _move_rule(self, step: int):
        i = self._current_rule()
        j = i + step
        if i < 0 or not 0 <= j < len(self.rs.rules):
            return
        self.rs.rules[i], self.rs.rules[j] = self.rs.rules[j], self.rs.rules[i]
        self._save()
        self.rule_list.setCurrentItem(self.rule_list.topLevelItem(j))

    def _reset_rules(self):
        if QMessageBox.question(
            self, "기본 기준으로 되돌리기", "지금 기준을 지우고 처음 기본 기준(다운로드 폴더 나누기)으로 되돌릴까요?"
        ) == QMessageBox.StandardButton.Yes:
            rulejob.reset(default_rules())  # 지금 파일은 rules.yaml.bak 으로 남긴다
            self.rs = default_rules()
            self._save()
            self._fill_sources()
            self.rule_error.hide()

    # ---------- 미리보기 ----------
    def preview(self):
        if not self.rule_error.isHidden():
            QMessageBox.warning(self, "자동 분류", "기준 파일에 문제가 있어요. 먼저 고쳐 주세요.")
            return
        if not self.rs.sources:
            QMessageBox.information(self, "자동 분류", "먼저 [폴더 추가…]로 분류할 폴더를 넣어 주세요.")
            return
        self._start_look(self._on_preview)

    def _start_look(self, then):
        """기준대로 옮길 것을 따로 살펴보고 then(목록, 통계)."""
        if self.is_busy() or self._closed:
            return
        self._then = then
        self.btn_preview.setEnabled(False)
        self.btn_run.setEnabled(False)
        self.btn_reg.setEnabled(False)
        self.btn_stop.show()
        self.status.setText("분류할 폴더를 살펴보는 중…")
        self._look = PlanThread(self.s, rules.from_dict(rules.to_dict(self.rs)))  # 살펴보는 동안 기준을 고쳐도 되게 복사본으로
        self._look.progress.connect(lambda n, m: self.status.setText(f"파일 {n:,}개를 봤고 {m:,}개를 옮길 수 있어요…"))
        self._look.done.connect(lambda planned, st: self._then and self._then(planned, st))
        self._look.failed.connect(self.status.setText)
        self._look.finished.connect(self._look_finished)
        self._look.start()

    def _look_finished(self):
        self.btn_preview.setEnabled(True)
        self.btn_reg.setEnabled(os.name == "nt")
        self.btn_stop.hide()
        self._update_selection()

    def _on_preview(self, planned: list[rules.Planned], st: rules.PlanStats):
        self.planned = planned
        self._fill_preview()
        self.status.setText(rulejob.about(st, len(planned)))
        self.status.setToolTip(
            "통째로 건너뛴 폴더 (안의 파일을 옮기면 프로그램·게임이 깨질 수 있어요):\n"
            + "\n".join(f"{p} ({why})" for p, why in st.skipped_dirs[:60]) if st.skipped_dirs else "")
        limit = self.s.rules_auto_max
        if limit and len(self.planned) > limit and schedule.is_registered():
            self.status.setText(self.status.text() + f" · 자동 분류는 한 번에 {limit:,}개까지라서, 이만큼은 "
                                "여기서 직접 옮겨 주세요")

    @util.bulk_fill("tree")  # 1.1.3: 큰 목록도 멈추지 않게
    def _fill_preview(self):
        self.tree.blockSignals(True)
        self.tree.clear()
        bold = QFont(self.tree.font())
        bold.setBold(True)
        by_rule: dict[int, list[rules.Planned]] = {}
        for p in self.planned:
            by_rule.setdefault(p.rule_index, []).append(p)
        for ri in sorted(by_rule):
            ps = by_rule[ri]
            r = self.rs.rules[ri] if ri < len(self.rs.rules) else None  # 살펴보는 동안 기준을 지웠으면 이름만
            gi = util.SortItem(self.tree)
            gi.setText(0, f"{ps[0].rule_name} · {len(ps):,}개 · {fmt.size(sum(p.size for p in ps))}"
                          + (f"   {r.describe_action()}" if r and r.name == ps[0].rule_name else ""))
            gi.setFont(0, bold)
            gi.setFirstColumnSpanned(True)
            for p in sorted(ps, key=lambda x: x.name.lower()):
                it = util.SortItem(gi)
                util.set_sort_keys(it, {1: p.size, 2: p.mtime})
                it.setText(0, p.name)
                it.setText(1, fmt.size(p.size))
                it.setText(2, fmt.when(p.mtime))
                it.setText(3, (os.path.dirname(p.dest) + ("  (같은 이름이 있어서 번호가 붙어요)" if p.clash else ""))
                           if p.dest else "보관함으로 (지우기)")
                it.setToolTip(0, p.path)
                it.setToolTip(3, p.dest or "")
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(0, Qt.CheckState.Checked)
                it.setData(0, ROLE, p)
            gi.setExpanded(True)
        self.sorter.apply()
        self.tree.blockSignals(False)
        self._update_selection()

    def _items(self):
        for i in range(self.tree.topLevelItemCount()):
            gi = self.tree.topLevelItem(i)
            for j in range(gi.childCount()):
                yield gi.child(j)

    def _checked(self) -> list[rules.Planned]:
        return [it.data(0, ROLE) for it in self._items() if it.checkState(0) == Qt.CheckState.Checked]

    def _check_all(self, on: bool):
        self.tree.blockSignals(True)
        for it in self._items():
            it.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.tree.blockSignals(False)
        self._update_selection()

    def _update_selection(self):
        sel = self._checked()
        self.sel_label.setText(f"고른 것: {len(sel):,}개 · {fmt.size(sum(p.size for p in sel))}" if sel else "")
        self.btn_run.setEnabled(bool(sel) and not self.is_busy())

    def _open_item(self, item, _col):
        p = item.data(0, ROLE)
        if p:
            util.open_path(p.path)

    def _menu(self, pos):
        item = self.tree.itemAt(pos)
        p = item.data(0, ROLE) if item else None
        if not p:
            return
        m = QMenu(self)
        m.addAction("열기", lambda: util.open_path(p.path))
        m.addAction("폴더에서 보기", lambda: util.reveal(p.path))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    # ---------- 정리하기 ----------
    def is_busy(self) -> bool:
        return any(t and t.isRunning() for t in (self._move, self._look))

    def stop(self):
        self._closed = True
        for t in (self._look, self._move):
            if t and t.isRunning():
                t.requestInterruption()
                t.wait(5000)

    def _confirm_and_run(self):
        sel = self._checked()
        if not sel or self.is_busy():
            return
        n_q = sum(1 for p in sel if p.action == "quarantine")
        msg = f"파일 {len(sel):,}개({fmt.size(sum(p.size for p in sel))})를 기준대로 옮길까요?\n"
        if n_q:
            msg += f"그중 {n_q:,}개는 보관함으로 가요.\n"
        msg += "\n[기록] 탭에서 언제든 원래 위치로 되돌릴 수 있어요."
        if QMessageBox.question(self, "자동 분류", msg) != QMessageBox.StandardButton.Yes:
            return
        self._dlg = QProgressDialog("기준대로 옮기는 중…", "중지", 0, len(sel), self)
        self._dlg.setWindowTitle("자동 분류")
        self._dlg.setWindowModality(Qt.WindowModality.WindowModal)
        self._dlg.setMinimumDuration(300)

        def check():  # 옮기기 직전에 한 번 더 (미리 본 뒤에 바뀐 파일은 건너뛴다, 1.22.0)
            go, stay = rulejob.check(self.s, sel)
            return rulejob.items(go), stay

        self._move = MoveThread(self.s, rulejob.TITLE, [], kind="rules", check=check)
        self._move.progress.connect(lambda d, _t: self._dlg.setValue(d))
        self._dlg.canceled.connect(self._move.requestInterruption)
        self._move.done.connect(self._on_done)
        self._move.failed.connect(lambda m: QMessageBox.critical(self, "오류", m))
        self._move.finished.connect(self._dlg.close)
        self._move.finished.connect(self.preview)
        self.btn_run.setEnabled(False)
        self._move.start()

    def _on_done(self, _batch_id, res):
        msg = f"파일 {res.ok:,}개({fmt.size(res.bytes)})를 기준대로 옮겼어요.\n[기록] 탭에서 되돌릴 수 있어요."
        if res.failed:
            msg += f"\n\n옮기지 못한 파일 {len(res.failed):,}개:\n" + "\n".join(
                f"• {p}\n   {why}" for p, why in res.failed[:15]
            )
        QMessageBox.information(self, "자동 분류 끝", msg)
        self.moved.emit()

    # ---------- 자동 실행 ----------
    def refresh_auto_status(self):
        st = rulejob.auto_state(self.s)
        lines = []
        if not st["available"]:
            lines.append("자동 실행은 윈도우에서만 쓸 수 있어요.")
            self.btn_reg.setEnabled(False)
            self.btn_unreg.setEnabled(False)
        elif st["registered"]:
            lines.append(f"등록됨: 매일 {self.s.rules_auto_time or '?'}에 분류해요. PC가 꺼져 있었으면 다음에 켰을 때 해요.")
            self.btn_reg.setText("시간 바꾸기")
        else:
            lines.append("등록 안 됨. 등록하면 앱을 켜 두지 않아도 정해진 시간에 잠깐 실행돼서 분류해요.")
            self.btn_reg.setText("등록")
        last = st["last"]
        warn = bool(last and last["warn"])
        if last:
            lines.append(f"마지막 자동 실행 {last['time'][:16].replace('T', ' ')}: {last['text']}")
        self.auto_status.setText("\n".join(lines))
        self.auto_status.setStyleSheet("color:#9a6700" if warn else "color:#57606a")

    def _on_auto_max(self, value: int):
        self.s.rules_auto_max = value
        self.s.save()

    def auto_changed(self):
        """모아에서 자동 분류를 켜거나 끄거나 시간을 바꿨다 (1.22.0)."""
        self.auto_time.setTime(QTime.fromString(self.s.rules_auto_time or "12:00", "HH:mm"))
        self.auto_max.blockSignals(True)
        self.auto_max.setValue(self.s.rules_auto_max)
        self.auto_max.blockSignals(False)
        self.refresh_auto_status()

    def _register(self):
        self._start_look(self._ask_register)

    def _ask_register(self, planned: list[rules.Planned], st: rules.PlanStats):
        hhmm = self.auto_time.time().toString("HH:mm")
        self.status.setText(rulejob.about(st, len(planned)))
        limit = self.s.rules_auto_max
        extra = ""
        if limit and len(planned) > limit:
            extra = (f"\n\n주의: 지금은 {len(planned):,}개라서 한 번에 {limit:,}개를 넘어요. 이대로면 자동 분류가 "
                     "아무것도 옮기지 않고 멈춰요. 먼저 [미리보기]로 확인하고 직접 옮기해 두세요.")
        ans = QMessageBox.question(
            self, "자동 분류 등록",
            f"매일 {hhmm}에 지금 기준대로 분류하도록 윈도우 작업 스케줄러에 등록할까요?\n\n"
            f"지금 기준으로는 파일 {len(planned):,}개가 옮겨질 거예요. 자동 분류도 [기록] 탭에서 되돌릴 수 있어요."
            + extra,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        ok, out = schedule.register(hhmm)
        if ok:
            self.s.rules_auto_time = hhmm
            self.s.save()
            QMessageBox.information(self, "자동 분류", f"등록했어요. 매일 {hhmm}에 분류해요.")
        else:
            QMessageBox.warning(self, "자동 분류", f"등록하지 못했어요.\n\n{out}")
        self.refresh_auto_status()

    def _unregister(self):
        ok, out = schedule.unregister()
        if ok:
            QMessageBox.information(self, "자동 분류", "해제했어요. 이제 자동으로 분류하지 않아요.")
        else:
            QMessageBox.warning(self, "자동 분류", f"해제하지 못했어요 (등록돼 있지 않을 수 있어요).\n\n{out}")
        self.refresh_auto_status()
