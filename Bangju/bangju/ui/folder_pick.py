"""폴더 열기: 폴더 안에서 목록에 넣을 파일·하위 폴더를 골라 고르는 창 (0.12.1).

이름 바꾸기 목록에 폴더를 넣으면 폴더 자체가 한 줄로 들어간다. 그 폴더를 두 번 누르거나 [폴더 열기…]를 누르면
이 창이 떠서, 안의 파일·하위 폴더에 체크해 골라 넣는다. 하위 폴더는 ▶를 눌러 펼칠 때 읽는다(큰 폴더도 바로 뜨게).
체크 = '이것의 이름을 바꿀 목록에 넣기'. 폴더에 체크하면 그 폴더 이름 자체를 넣는다.
"""

from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QPushButton, QStyle, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)

from bangju.core import fmt
from bangju.ui import util
from bangju.ui.filelist import files_in

PATH = Qt.ItemDataRole.UserRole
IS_DIR = Qt.ItemDataRole.UserRole + 1
LOADED = Qt.ItemDataRole.UserRole + 2
LIMIT = 20000


def _skip(name: str) -> bool:
    return name.startswith((".", "$", "_정리대기"))


def list_dir(folder: str) -> tuple[list[str], list[str]]:
    """(하위 폴더들, 파일들) — 이름순, 숨김·보관함 폴더 빼고."""
    dirs, files = [], []
    try:
        with os.scandir(folder) as it:
            for e in it:
                try:
                    if e.is_dir(follow_symlinks=False):
                        if not _skip(e.name):
                            dirs.append(e.path)
                    elif e.is_file():
                        files.append(e.path)
                except OSError:
                    continue
    except OSError:
        pass
    key = lambda p: os.path.basename(p).lower()  # noqa: E731
    return sorted(dirs, key=key), sorted(files, key=key)


def walk_order(paths) -> list[str]:
    """고른 것을 폴더 순서(위 폴더의 것 먼저, 이름순)로."""
    return sorted(paths, key=lambda p: (os.path.dirname(p).lower(), os.path.basename(p).lower()))


class FolderPickDialog(QDialog):
    def __init__(self, folder: str, parent=None):
        super().__init__(parent)
        self.folder = folder
        self.chosen: set[str] = set()
        self._busy = False
        self.setWindowTitle(f"폴더 열기 - {os.path.basename(folder) or folder}")
        self.resize(720, 560)
        lay = QVBoxLayout(self)
        note = QLabel("이름을 바꿀 것에 체크하세요. 폴더 옆 ▶를 누르면 안이 보여요. "
                      "폴더에 체크하면 그 <b>폴더 이름</b>을 바꿔요.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#57606a")
        lay.addWidget(note)

        row = QHBoxLayout()
        for text, tip, fn in (
            ("바로 안의 파일 모두", "이 폴더 바로 안에 있는 파일에 모두 체크해요", self.pick_files_here),
            ("하위 폴더까지 파일 모두", "하위 폴더 속 파일까지 모두 체크해요", self.pick_all_files),
            ("하위 폴더 이름 모두", "바로 안의 하위 폴더 이름에 모두 체크해요", self.pick_subfolders),
            ("모두 해제", "체크를 모두 지워요", self.pick_none),
        ):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)

        self.tree = QTreeWidget()
        util.no_delete_key(self.tree, "폴더를 고르는 목록")
        util.drag_select(self.tree, many="each")
        self.tree.setHeaderLabels(["이름", "크기", "수정한 날짜"])
        self.tree.setColumnWidth(0, 380)
        self.tree.setColumnWidth(1, 90)
        self.tree.itemExpanded.connect(self._load)
        self.tree.itemChanged.connect(self._changed)
        self.tree.itemDoubleClicked.connect(self._toggle)
        lay.addWidget(self.tree, 1)

        bottom = QHBoxLayout()
        self.count = QLabel("")
        bottom.addWidget(self.count, 1)
        self.buttons = QDialogButtonBox()
        self.ok = self.buttons.addButton("목록에 넣기", QDialogButtonBox.ButtonRole.AcceptRole)
        self.buttons.addButton("취소", QDialogButtonBox.ButtonRole.RejectRole)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        bottom.addWidget(self.buttons)
        lay.addLayout(bottom)

        self.root = self._item(None, folder, True, label=f"{os.path.basename(folder) or folder}  (이 폴더 이름 자체)")
        self.root.setExpanded(True)
        self.pick_files_here()

    # ---------- 목록 ----------
    def _item(self, parent, path: str, is_dir: bool, label: str = "") -> QTreeWidgetItem:
        it = QTreeWidgetItem(self.tree if parent is None else parent)
        self._busy = True
        it.setText(0, label or os.path.basename(path))
        it.setData(0, PATH, path)
        it.setData(0, IS_DIR, is_dir)
        it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        it.setCheckState(0, Qt.CheckState.Checked if path in self.chosen else Qt.CheckState.Unchecked)
        it.setToolTip(0, path)
        icon = QStyle.StandardPixmap.SP_DirIcon if is_dir else QStyle.StandardPixmap.SP_FileIcon
        it.setIcon(0, self.style().standardIcon(icon))
        try:
            st = os.stat(path)
            if not is_dir:
                it.setText(1, fmt.size(st.st_size))
            it.setText(2, fmt.when(st.st_mtime))
        except OSError:
            pass
        if is_dir:
            it.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
        self._busy = False
        return it

    def _load(self, it: QTreeWidgetItem):
        if it.data(0, LOADED):
            return
        it.setData(0, LOADED, True)
        dirs, files = list_dir(it.data(0, PATH))
        for d in dirs:
            self._item(it, d, True)
        for f in files:
            self._item(it, f, False)
        if not dirs and not files:
            it.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.DontShowIndicator)

    def _changed(self, it: QTreeWidgetItem, col: int):
        if self._busy or col != 0:
            return
        p = it.data(0, PATH)
        if it.checkState(0) == Qt.CheckState.Checked:
            self.chosen.add(p)
        else:
            self.chosen.discard(p)
        self._update_count()

    def _toggle(self, it: QTreeWidgetItem, _col: int):
        if not it.data(0, IS_DIR):
            on = it.checkState(0) != Qt.CheckState.Checked
            it.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

    def _sync(self):
        """고른 것(chosen)에 맞춰 읽어 둔 줄의 체크를 다시 맞춘다."""
        self._busy = True

        def walk(it):
            it.setCheckState(0, Qt.CheckState.Checked if it.data(0, PATH) in self.chosen else Qt.CheckState.Unchecked)
            for i in range(it.childCount()):
                walk(it.child(i))

        walk(self.root)
        self._busy = False
        self._update_count()

    def _update_count(self):
        files = sum(1 for p in self.chosen if not os.path.isdir(p))
        dirs = len(self.chosen) - files
        parts = [f"파일 {files:,}개" if files else "", f"폴더 {dirs:,}개" if dirs else ""]
        text = " · ".join(x for x in parts if x)
        self.count.setText(f"고른 것: {text}" if text else "아무것도 고르지 않았어요.")
        self.ok.setEnabled(bool(self.chosen))
        self.ok.setText(f"목록에 넣기 ({len(self.chosen):,}개)" if self.chosen else "목록에 넣기")

    # ---------- 한꺼번에 고르기 ----------
    def pick_files_here(self):
        self._load(self.root)
        _dirs, files = list_dir(self.folder)
        self.chosen.update(files)
        self._sync()

    def pick_all_files(self):
        files = files_in(self.folder, limit=LIMIT)
        self.chosen.update(files)
        self._sync()
        if len(files) >= LIMIT:
            self.count.setText(self.count.text() + f" (너무 많아서 앞의 {LIMIT:,}개까지만)")

    def pick_subfolders(self):
        self._load(self.root)
        dirs, _files = list_dir(self.folder)
        self.chosen.update(dirs)
        self._sync()

    def pick_none(self):
        self.chosen.clear()
        self._sync()

    def result_paths(self) -> list[str]:
        """고른 것: 폴더 자체가 있으면 맨 앞, 나머지는 폴더 순서."""
        rest = walk_order(p for p in self.chosen if p != self.folder)
        return ([self.folder] if self.folder in self.chosen else []) + rest
