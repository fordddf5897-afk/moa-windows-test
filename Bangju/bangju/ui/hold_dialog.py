"""[용량 보기]·[파일 찾기]에서 고른 것을 보관함으로 옮기기 전 확인 (1.11.0, 파일 찾기는 1.12.0).

위험한 것은 처음에 체크를 빼 두고, 못 옮기는 것은 까닭과 함께 흐리게 보여 준다.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QTreeWidget, QVBoxLayout

from bangju.core import fmt
from bangju.ui import util

LEVEL = {"ok": "괜찮음", "caution": "주의", "danger": "위험", "block": "못 옮김"}
RISK = {"ok": "safe", "caution": "caution", "danger": "danger"}
ROLE = Qt.ItemDataRole.UserRole


class HoldDialog(QDialog):
    def __init__(self, info: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("보관함으로 옮기기")
        self.resize(940, 520)
        lay = QVBoxLayout(self)
        self.head = QLabel("")
        self.head.setWordWrap(True)
        lay.addWidget(self.head)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["이름", "용량", "안전도", "참고", "위치"])
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setWordWrap(True)  # 까닭이 길면 다음 줄로
        self.sorter = util.setup_tree(self.tree, {0: 240, 1: 80, 2: 70, 3: 320}, first_desc={1, 2})
        util.no_delete_key(self.tree, "옮기기 전에 확인하는 목록")
        util.drag_select(self.tree)
        rank = {"ok": 0, "caution": 1, "danger": 2, "block": 3}
        for x in info["items"]:
            why = " ".join(x["reasons"])
            name = x["name"] + (f"  (파일 {x['files']:,}개)" if x["type"] == "dir" else "")
            size = fmt.size(x["size"]) + (" 이상" if x.get("partial") else "")
            it = util.SortItem([name, size, LEVEL[x["level"]], why, x["path"]])
            util.set_sort_keys(it, {1: x["size"], 2: rank[x["level"]]})
            it.setData(0, ROLE, x)
            for c in (0, 3, 4):
                it.setToolTip(c, it.text(c))
            if x["level"] == "block":
                it.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                for c in range(5):
                    it.setForeground(c, QColor("#8c959f"))
            else:
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(0, Qt.CheckState.Unchecked if x["level"] == "danger" else Qt.CheckState.Checked)
                it.setForeground(2, util.risk_color(RISK[x["level"]]))
            self.tree.addTopLevelItem(it)
        self.tree.itemChanged.connect(lambda *_: self._sync())
        lay.addWidget(self.tree, 1)
        where = ", ".join(info.get("quarantine") or [])
        note = QLabel(("보관함: " + where + "<br>" if where else "")
                      + "바로 지우지 않아서 [기록]에서 언제든 되돌릴 수 있어요. "
                      "<b>같은 드라이브 안의 보관함으로 옮기는 것이라, 휴지통까지 비워야 빈 공간이 늘어나요.</b>")
        note.setWordWrap(True)
        note.setStyleSheet("color:#57606a")
        lay.addWidget(note)
        buttons = QDialogButtonBox()
        self.ok = buttons.addButton("", QDialogButtonBox.ButtonRole.AcceptRole)
        no = buttons.addButton("취소", QDialogButtonBox.ButtonRole.RejectRole)
        util.primary(self.ok)
        no.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self._sync()

    def chosen(self) -> list[dict]:
        out = []
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            x = it.data(0, ROLE)
            if x["level"] != "block" and it.checkState(0) == Qt.CheckState.Checked:
                out.append(x)
        return out

    def _sync(self):
        sel = self.chosen()
        blocked = sum(1 for i in range(self.tree.topLevelItemCount())
                      if self.tree.topLevelItem(i).data(0, ROLE)["level"] == "block")
        danger = sum(1 for x in sel if x["level"] == "danger")
        more = " 이상" if any(x.get("partial") for x in sel) else ""
        text = f"<b>{len(sel):,}개 ({fmt.size(sum(x['size'] for x in sel))}{more})</b>를 보관함으로 옮길까요?"
        if danger:
            text += f"<br><span style='color:#cf222e'><b>위험한 것 {danger:,}개</b>가 들어 있어요. 이유를 꼭 읽어 주세요.</span>"
        if blocked:
            text += f"<br><span style='color:#57606a'>못 옮기는 것 {blocked:,}개는 빼고 옮겨요.</span>"
        self.head.setText(text)
        self.ok.setText(f"{len(sel):,}개 보관함으로 옮기기")
        self.ok.setEnabled(bool(sel))
