"""이름 바꾸기 화면: 여러 파일 이름을 한꺼번에 (배치네이머처럼).

왼쪽에서 방법을 켜고 고치면 오른쪽 목록에 새 이름이 바로 보인다. [이름 바꾸기]를 눌러야 실제로 바뀐다.
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QSpinBox, QStyle, QVBoxLayout, QWidget,
)

from bangju.core import renamer, winfs
from bangju.settings import Settings
from bangju.ui import util
from bangju.ui.filelist import AddButtons, DropTree, expand, files_in
from bangju.ui.workers import open_journal

STATUS = {"ok": ("바뀜", "#0969da"), "same": ("그대로", "#57606a"), "conflict": ("겹침", "#cf222e"),
          "bad": ("쓸 수 없음", "#cf222e")}
ORDERS = [("added", "넣은 순서"), ("name", "이름순"), ("mtime", "수정한 날짜순"), ("taken", "찍은 날짜순 (사진)"),
          ("size", "크기순")]


def _combo(items: list[tuple[str, str]]) -> QComboBox:
    c = QComboBox()
    for key, label in items:
        c.addItem(label, key)
    return c


class RenameTab(QWidget):
    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.s = settings
        self.paths: list[str] = []
        self._taken = renamer.TakenDates()
        self._guard: renamer.Guard | None = None  # 1.13.0: 윈도우가 쓰는 폴더는 막는다 (모아와 같은 판단)
        self.plans: list[renamer.Plan] = []
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self._preview)

        lay = QVBoxLayout(self)
        hint = QLabel("파일을 목록에 끌어다 놓거나 [파일 추가…]로 넣고, 왼쪽에서 바꾸는 방법을 켜세요. "
                      "새 이름이 바로 보이고, [이름 바꾸기]를 눌러야 실제로 바뀌어요. [기록]에서 되돌릴 수 있어요. "
                      "폴더를 넣으면 폴더 이름이 바뀌어요 — 안의 파일은 폴더를 두 번 누르거나 [폴더 열기…]로 골라요.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#57606a")
        lay.addWidget(hint)
        # 1.1.2: 좁으면 목록을 위, 방법을 아래로 쌓는다 (가로 스크롤 없이)
        body = util.Responsive(spacing=8, need=700, reverse_vertical=True, on_change=self._body_mode)
        lay.addWidget(body, 1)

        # ---------- 왼쪽: 방법 ----------
        opts = QWidget()
        ol = QVBoxLayout(opts)
        ol.setContentsMargins(0, 0, 6, 0)
        self.g_replace = self._group("글자 바꾸기", ol)
        f = QFormLayout(self.g_replace)
        self.find = QLineEdit()
        self.find.setPlaceholderText("찾을 글자")
        self.replace = QLineEdit()
        self.replace.setPlaceholderText("바꿀 글자 (비우면 지워요)")
        self.match_case = QCheckBox("대소문자 구별")
        self.regex = QCheckBox("정규식")
        self.regex.setToolTip("예: 찾을 글자 '(\\d+)화' → 바꿀 글자 'EP\\1'")
        row = QHBoxLayout()
        row.addWidget(self.match_case)
        row.addWidget(self.regex)
        row.addStretch(1)
        f.addRow("찾기", self.find)
        f.addRow("바꾸기", self.replace)
        f.addRow("", row)

        self.g_cut = self._group("글자 지우기", ol)
        f = QFormLayout(self.g_cut)
        self.cut_front = QSpinBox()
        self.cut_front.setRange(0, 200)
        self.cut_front.setSuffix(" 글자")
        self.cut_back = QSpinBox()
        self.cut_back.setRange(0, 200)
        self.cut_back.setSuffix(" 글자")
        self.brackets = QCheckBox("괄호 안 글자 지우기  ( ) [ ] { } 【 】")
        self.spaces = QCheckBox("공백 정리 (겹친 공백, 앞뒤 공백·밑줄)")
        f.addRow("앞에서", self.cut_front)
        f.addRow("뒤에서", self.cut_back)
        f.addRow(self.brackets)
        f.addRow(self.spaces)

        self.g_case = self._group("대소문자 (영어)", ol)
        f = QFormLayout(self.g_case)
        self.case = _combo([("lower", "모두 소문자"), ("upper", "모두 대문자"), ("title", "단어 첫 글자만 대문자")])
        f.addRow("바꾸기", self.case)

        self.g_date = self._group("날짜 붙이기", ol)
        f = QFormLayout(self.g_date)
        self.date_mode = _combo([("modified", "수정한 날짜"), ("taken", "찍은 날짜 (사진, 없으면 수정한 날짜)")])
        self.date_fmt = _combo([(k, v) for k, v in renamer.DATE_FORMATS])
        self.date_pos = _combo([("front", "앞에"), ("back", "뒤에"), ("replace", "이름 대신")])
        self.date_sep = QLineEdit("_")
        self.date_sep.setMaximumWidth(60)
        f.addRow("어떤 날짜", self.date_mode)
        f.addRow("모양", self.date_fmt)
        f.addRow("위치", self.date_pos)
        f.addRow("사이 글자", self.date_sep)

        self.g_num = self._group("번호 붙이기", ol)
        f = QFormLayout(self.g_num)
        self.num_pos = _combo([("back", "뒤에"), ("front", "앞에"), ("replace", "이름 대신")])
        self.num_start = QSpinBox()
        self.num_start.setRange(0, 999999)
        self.num_start.setValue(1)
        self.num_step = QSpinBox()
        self.num_step.setRange(1, 1000)
        self.num_digits = QSpinBox()
        self.num_digits.setRange(1, 8)
        self.num_digits.setValue(3)
        self.num_digits.setSuffix(" 자리")
        self.num_sep = QLineEdit("_")
        self.num_sep.setMaximumWidth(60)
        f.addRow("위치", self.num_pos)
        f.addRow("시작", self.num_start)
        f.addRow("간격", self.num_step)
        f.addRow("자릿수", self.num_digits)
        f.addRow("사이 글자", self.num_sep)

        self.g_add = self._group("앞·뒤에 넣기", ol)
        f = QFormLayout(self.g_add)
        self.prefix = QLineEdit()
        self.suffix = QLineEdit()
        for e in (self.prefix, self.suffix):
            e.setPlaceholderText("{폴더} = 들어 있는 폴더 이름")
        f.addRow("앞에", self.prefix)
        f.addRow("뒤에", self.suffix)

        self.g_ext = self._group("확장자", ol)
        f = QFormLayout(self.g_ext)
        self.ext_mode = _combo([("lower", "소문자로 (.JPG → .jpg)"), ("upper", "대문자로"), ("set", "바꾸기"),
                                ("remove", "없애기")])
        self.ext_value = QLineEdit()
        self.ext_value.setPlaceholderText("새 확장자 (예: jpg)")
        f.addRow("어떻게", self.ext_mode)
        f.addRow("새 확장자", self.ext_value)
        note = QLabel("확장자만 바꿔도 파일 내용은 그대로예요. 형식을 바꾸려면 [파일 변환]을 쓰세요.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#57606a")
        f.addRow(note)
        ol.addStretch(1)
        reset = QPushButton("방법 모두 끄기")
        reset.clicked.connect(self._reset)
        ol.addWidget(reset)
        scroll = util.scrollable(opts)
        scroll.setMinimumWidth(330)
        scroll.setMaximumWidth(400)
        self._opts, self._opts_scroll = opts, scroll
        body.add(scroll)

        # ---------- 오른쪽: 목록 ----------
        right = QVBoxLayout()
        top = QHBoxLayout()
        self.adds = AddButtons(folder_mode="folder")
        self.adds.added.connect(self.add_paths)
        self.adds.remove_selected.connect(self._remove_selected)
        self.adds.clear_all.connect(self._clear)
        top.addWidget(self.adds, 1)  # 1.1.1: 버튼 칸은 좁으면 다음 줄로
        self.order = _combo(ORDERS)
        self.order.currentIndexChanged.connect(self._schedule)
        top.addWidget(util.pair(QLabel("번호 순서:"), self.order), 0, Qt.AlignmentFlag.AlignTop)
        right.addLayout(top)
        # 목록에 든 폴더 → 안의 파일·하위 폴더로 바꾸기 (0.12.1)
        frow = QHBoxLayout()
        self.btn_open = QPushButton("폴더 열기…")
        self.btn_open.setToolTip("고른 폴더(없으면 첫 폴더) 안에서 이름을 바꿀 파일·하위 폴더를 체크해 골라요")
        self.btn_open.clicked.connect(self._open_folder)
        frow.addWidget(self.btn_open)
        self.btn_deep = QPushButton("하위 폴더까지 파일 모두 넣기")
        self.btn_deep.setToolTip("고른 폴더(없으면 목록의 모든 폴더)를 그 안의 파일 전부(하위 폴더 속까지)로 바꿔 넣어요")
        self.btn_deep.clicked.connect(self._expand_deep)
        frow.addWidget(self.btn_deep)
        self.folder_note = QLabel("")
        self.folder_note.setStyleSheet("color:#57606a")
        frow.addWidget(self.folder_note, 1)
        right.addLayout(frow)
        self.tree = DropTree()
        self.tree.setHeaderLabels(["지금 이름", "새 이름", "상태", "폴더"])
        self.tree.setRootIsDecorated(False)
        util.drag_select(self.tree)
        self.tree.setAlternatingRowColors(True)
        util.setup_tree(self.tree, {0: 260, 1: 260, 2: 90}, sort=False)
        self.tree.dropped.connect(self.add_paths)
        self.tree.itemDoubleClicked.connect(lambda it, _c: self._open_folder(it))
        util.delete_key(self.tree, self._remove_selected)  # 1.1: 목록에서만 빼기 (파일은 그대로)
        right.addWidget(self.tree, 1)
        bottom = QHBoxLayout()
        self.status = QLabel("파일을 넣어 주세요.")
        bottom.addWidget(self.status, 1)
        self.btn_apply = QPushButton("이름 바꾸기")
        util.primary(self.btn_apply)
        self.btn_apply.clicked.connect(self._apply)
        bottom.addWidget(self.btn_apply)
        right.addLayout(bottom)
        body.add(right, 1)

        # 고칠 때마다 미리보기
        for w in (self.find, self.replace, self.prefix, self.suffix, self.ext_value, self.date_sep, self.num_sep):
            w.textChanged.connect(self._schedule)
        for w in (self.match_case, self.regex, self.brackets, self.spaces):
            w.toggled.connect(self._schedule)
        for w in (self.cut_front, self.cut_back, self.num_start, self.num_step, self.num_digits):
            w.valueChanged.connect(self._schedule)
        for w in (self.case, self.date_mode, self.date_fmt, self.date_pos, self.num_pos, self.ext_mode):
            w.currentIndexChanged.connect(self._schedule)
        self._preview()

    def _body_mode(self, horizontal: bool):
        """1.1.2: 나란히 놓을 때는 방법 칸 폭을 정하고 그 안에서 스크롤. 위아래로 쌓으면 폭은 화면 폭에 맞추고
        높이는 다 보이게 (화면 전체가 한 번에 스크롤되게)."""
        sc = self._opts_scroll
        if horizontal:
            sc.setMinimumWidth(330)
            sc.setMaximumWidth(400)
            sc.setMinimumHeight(1)
        else:
            sc.setMinimumWidth(1)
            sc.setMaximumWidth(16777215)
            sc.setMinimumHeight(self._opts.sizeHint().height() + 4)

    def _group(self, title: str, lay) -> QGroupBox:
        g = QGroupBox(title)
        g.setCheckable(True)
        g.setChecked(False)
        g.toggled.connect(self._schedule)
        lay.addWidget(g)
        return g

    def _reset(self):
        for g in (self.g_replace, self.g_cut, self.g_case, self.g_date, self.g_num, self.g_add, self.g_ext):
            g.setChecked(False)

    def _schedule(self, *_):
        self._timer.start()

    # ---------- 목록 ----------
    def add_paths(self, paths: list[str]):
        new = expand(paths)
        have = {winfs.norm(p) for p in self.paths}
        added = 0
        for p in new:
            k = winfs.norm(p)
            if k not in have:
                have.add(k)
                self.paths.append(p)
                added += 1
        if added:
            self._preview()
        return added

    # ---------- 목록 속 폴더 열기 ----------
    def _folder_rows(self, only_selected: bool) -> list[str]:
        ordered = self._ordered()
        rows = sorted({self.tree.indexOfTopLevelItem(it) for it in self.tree.selectedItems()})
        picked = [ordered[r] for r in rows if 0 <= r < len(ordered)] if only_selected else []
        pool = picked or ordered
        return [p for p in pool if os.path.isdir(winfs.long_path(p))]

    def _replace(self, folder: str, new: list[str]):
        """목록에서 폴더 한 줄을 고른 것들로 바꾼다(같은 자리에, 이미 있는 것은 빼고)."""
        k = winfs.norm(folder)
        idx = next((i for i, p in enumerate(self.paths) if winfs.norm(p) == k), len(self.paths))
        rest = [p for p in self.paths if winfs.norm(p) != k]
        have = {winfs.norm(p) for p in rest}
        add = []
        for p in new:
            n = winfs.norm(p)
            if n not in have:
                have.add(n)
                add.append(p)
        idx = min(idx, len(rest))
        self.paths = rest[:idx] + add + rest[idx:]
        return len(add)

    def _open_folder(self, item=None):
        if item is not None and not isinstance(item, bool):
            r = self.tree.indexOfTopLevelItem(item)
            ordered = self._ordered()
            folders = [ordered[r]] if 0 <= r < len(ordered) and os.path.isdir(winfs.long_path(ordered[r])) else []
            if not folders:
                return
        else:
            folders = self._folder_rows(only_selected=True)
        if not folders:
            QMessageBox.information(self, "폴더 열기", "목록에 폴더가 없어요. 폴더를 끌어다 놓거나 [폴더 추가…]로 넣어 주세요.")
            return
        from bangju.ui.folder_pick import FolderPickDialog

        dlg = FolderPickDialog(folders[0], self)
        if not dlg.exec():
            return
        n = self._replace(folders[0], dlg.result_paths())
        self._preview()
        self._say(f"‘{os.path.basename(folders[0])}’ 폴더 대신 고른 {n:,}개를 넣었어요.")

    def _expand_deep(self):
        folders = self._folder_rows(only_selected=True)
        if not folders:
            QMessageBox.information(self, "하위 폴더까지 파일 모두 넣기", "목록에 폴더가 없어요.")
            return
        total = 0
        for f in folders:
            total += self._replace(f, files_in(f))
        self._preview()
        self._say(f"폴더 {len(folders):,}개를 안의 파일 {total:,}개로 바꿔 넣었어요 (하위 폴더 속까지).")

    def _say(self, msg: str):
        win = self.window()
        if hasattr(win, "statusBar"):
            win.statusBar().showMessage(msg, 6000)

    def _remove_selected(self):
        rows = {self.tree.indexOfTopLevelItem(it) for it in self.tree.selectedItems()}
        ordered = self._ordered()
        drop = {winfs.norm(ordered[r]) for r in rows if 0 <= r < len(ordered)}
        self.paths = [p for p in self.paths if winfs.norm(p) not in drop]
        self._preview()

    def _clear(self):
        self.paths = []
        self._guard = None
        self._preview()

    def _ordered(self) -> list[str]:
        return renamer.ordered(self.paths, self.order.currentData(), self._taken)

    def _guard_now(self) -> renamer.Guard:
        """화면을 보일 때마다 새로 만들지 않고 목록을 비우면 버린다 (게임 목록·설정이 바뀌었을 수 있어서)."""
        if self._guard is None:
            from bangju.core import gamecache

            self._guard = renamer.Guard(self.s.quarantine_name, gamecache.folders())
        return self._guard

    def options(self) -> renamer.Options:
        o = renamer.Options()
        if self.g_replace.isChecked():
            o.find, o.replace = self.find.text(), self.replace.text()
            o.match_case, o.regex = self.match_case.isChecked(), self.regex.isChecked()
        if self.g_cut.isChecked():
            o.cut_front, o.cut_back = self.cut_front.value(), self.cut_back.value()
            o.strip_brackets, o.tidy_spaces = self.brackets.isChecked(), self.spaces.isChecked()
        if self.g_case.isChecked():
            o.case = self.case.currentData()
        if self.g_date.isChecked():
            o.date_mode = self.date_mode.currentData()
            o.date_format = self.date_fmt.currentData()
            o.date_pos = self.date_pos.currentData()
            o.date_sep = self.date_sep.text()
        if self.g_num.isChecked():
            o.number = True
            o.number_pos = self.num_pos.currentData()
            o.number_start, o.number_step = self.num_start.value(), self.num_step.value()
            o.number_digits, o.number_sep = self.num_digits.value(), self.num_sep.text()
        if self.g_add.isChecked():
            o.prefix, o.suffix = self.prefix.text(), self.suffix.text()
        if self.g_ext.isChecked():
            o.ext_mode, o.ext_value = self.ext_mode.currentData(), self.ext_value.text()
        return o

    def _preview(self):
        self.tree.clear()
        ordered = self._ordered()
        taken = self._taken if self.g_date.isChecked() and self.date_mode.currentData() == "taken" else None
        self.plans = renamer.plan(ordered, self.options(), taken, self._guard_now().block)
        counts = {"ok": 0, "same": 0, "conflict": 0, "bad": 0}
        folder_icon = self.style().standardIcon(QStyle.StandardPixmap.SP_DirIcon)
        n_dirs = 0
        for pl in self.plans:
            counts[pl.status] = counts.get(pl.status, 0) + 1
            it = util.SortItem(self.tree)
            it.setText(0, os.path.basename(pl.src))
            if os.path.isdir(winfs.long_path(pl.src)):
                n_dirs += 1
                it.setIcon(0, folder_icon)
            it.setText(1, pl.new_name)
            label, color = STATUS[pl.status]
            it.setText(2, label)
            it.setForeground(2, QColor(color))
            if pl.status == "ok":
                it.setForeground(1, QColor("#0969da"))
            it.setText(3, os.path.dirname(pl.src))
            tip = pl.src + (f"\n→ {pl.new_name}" if pl.status != "same" else "") + (f"\n{pl.note}" if pl.note else "")
            if it.icon(0) and not it.icon(0).isNull():
                tip += "\n(폴더 — 두 번 누르면 안의 파일을 골라요)"
            for c in range(4):
                it.setToolTip(c, tip)
        if not self.plans:
            self.status.setText("파일을 끌어다 놓거나 [파일 추가…]로 넣어 주세요.")
        else:
            parts = [f"파일 {len(self.plans):,}개", f"바뀔 것 {counts['ok']:,}개"]
            if counts["conflict"]:
                parts.append(f"겹침 {counts['conflict']:,}개 (바꾸지 않아요)")
            if counts["bad"]:
                parts.append(f"쓸 수 없음 {counts['bad']:,}개")
            self.status.setText(" · ".join(parts))
        self.btn_apply.setEnabled(counts["ok"] > 0)
        self.btn_open.setEnabled(n_dirs > 0)
        self.btn_deep.setEnabled(n_dirs > 0)
        self.folder_note.setText(f"목록에 폴더 {n_dirs:,}개 (폴더 이름이 바뀌어요)" if n_dirs else "")

    def _apply(self):
        todo = [p for p in self.plans if p.status == "ok"]
        if not todo:
            return
        skipped = len(self.plans) - len(todo) - sum(1 for p in self.plans if p.status == "same")
        text = f"파일 {len(todo):,}개의 이름을 바꿀까요?\n[기록]에서 되돌릴 수 있어요."
        risky = sum(1 for p in todo if self._guard_now().warn(p.src))
        if risky:
            text += f"\n\n⚠ 프로그램이나 게임의 것 {risky:,}개가 들어 있어요. 이름을 바꾸면 안 켜질 수 있어요."
        if skipped:
            text += f"\n\n겹치거나 쓸 수 없는 {skipped:,}개는 그대로 둬요."
        if QMessageBox.question(self, "이름 바꾸기", text) != QMessageBox.StandardButton.Yes:
            return
        j = open_journal(self.s)
        try:
            res = renamer.apply(self.plans, j, renamer.batch_title(self.plans))
        finally:
            j.close()
        # 목록을 새 이름으로 바꿔 둔다 (이어서 다른 방법을 써 볼 수 있게)
        self.paths = renamer.after(self.paths, self.plans, res)
        self._guard = None
        self._reset()
        self._preview()
        msg = f"{res.ok:,}개 이름을 바꿨어요. [기록]에서 되돌릴 수 있어요."
        if res.failed:
            msg += f"\n\n못 바꾼 것 {len(res.failed):,}개:\n" + "\n".join(
                f"• {os.path.basename(p)}: {why}" for p, why in res.failed[:15])
            QMessageBox.information(self, "이름 바꾸기", msg)
        win = self.window()
        if hasattr(win, "statusBar"):
            win.statusBar().showMessage(msg.split("\n")[0], 8000)
