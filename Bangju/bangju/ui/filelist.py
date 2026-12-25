"""파일 목록 공통: 탐색기에서 끌어다 놓기, [파일 추가…]/[폴더 추가…] 버튼.

이름 바꾸기·파일 변환 화면이 같이 쓴다.
"""

from __future__ import annotations

import os

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFileDialog, QMessageBox, QPushButton, QTreeWidget, QWidget

from bangju.core import winfs
from bangju.core.renamer import files_in
from bangju.ui import util


class DropTree(QTreeWidget):
    """파일 목록. 끌어다 놓기는 화면 전체(main_window → dnd.install)가 받아서 안내와 함께 넣는다.

    dropped 신호는 예전 이름 그대로 남겨 둔다(다른 곳에서 직접 이을 수 있게)."""

    dropped = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(False)  # 부모 화면이 받게


class AddButtons(QWidget):
    """[파일 추가…] [폴더 추가…] [빼기] [모두 빼기] 한 줄. added(경로 목록)."""

    added = Signal(list)
    remove_selected = Signal()
    clear_all = Signal()

    def __init__(self, folder_mode: str = "files", file_filter: str = "", parent=None):
        """folder_mode: 'files' = 폴더를 고르면 안의 파일을 넣음, 'folder' = 폴더 자체를 넣을지 묻기."""
        super().__init__(parent)
        self.folder_mode = folder_mode
        self.file_filter = file_filter
        from bangju.ui import util

        lay = util.FlowLayout(self, spacing=6)  # 1.1.1: 좁으면 다음 줄로
        for text, slot in (("파일 추가…", self._add_files), ("폴더 추가…", self._add_folder),
                           ("빼기", self.remove_selected.emit), ("모두 빼기", self.clear_all.emit)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            lay.addWidget(b)

    def _add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "파일 고르기", "", self.file_filter)
        if paths:
            self.added.emit([os.path.normpath(p) for p in paths])

    def _add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "폴더 고르기")
        if not d:
            return
        d = os.path.normpath(d)
        if self.folder_mode == "folder":
            box = QMessageBox(QMessageBox.Icon.Question, "폴더 추가",
                              f"{d}\n\n폴더 이름을 바꿀까요, 안에 있는 파일 이름을 바꿀까요?", parent=self)
            b_in = box.addButton("안에 있는 파일", QMessageBox.ButtonRole.AcceptRole)
            b_self = box.addButton("이 폴더 자체", QMessageBox.ButtonRole.AcceptRole)
            box.addButton("취소", QMessageBox.ButtonRole.RejectRole)
            util.mark_clicks(b_in, b_self)
            box.exec()
            if util.clicked_is(box, b_self):
                self.added.emit([d])
                return
            if not util.clicked_is(box, b_in):
                return
        self.added.emit([d + os.sep + "*"])  # '*' = 안의 파일 (받는 쪽에서 풀어 씀)


def expand(paths: list[str], want=None, subfolders: bool = True) -> list[str]:
    """'폴더\\*'는 안의 파일로, 폴더는 그대로(이름 바꾸기용) 또는 안의 파일로(want가 있으면)."""
    out: list[str] = []
    for p in paths:
        if p.endswith(os.sep + "*"):
            out += files_in(p[:-2], want, subfolders)
        elif os.path.isdir(winfs.long_path(p)) and want is not None:
            out += files_in(p, want, subfolders)
        elif os.path.exists(winfs.long_path(p)):
            if want is None or os.path.isdir(p) or want(p):
                out.append(p)
    return out
