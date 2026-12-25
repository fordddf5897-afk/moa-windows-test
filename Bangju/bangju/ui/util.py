"""화면 공용 도우미."""

from __future__ import annotations

import os
import subprocess

from PySide6.QtCore import QUrl
from PySide6.QtGui import QColor, QDesktopServices

RISK_COLOR = {
    "keep": "#0969da",
    "safe": "#1a7f37",
    "caution": "#9a6700",
    "danger": "#cf222e",
}
RISK_BG = {
    "keep": "#ddf4ff",
    "safe": "#dafbe1",
    "caution": "#fff8c5",
    "danger": "#ffebe9",
}


def risk_color(level: str) -> QColor:
    return QColor(RISK_COLOR.get(level, "#57606a"))


def open_path(path: str) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(path))


# ---------- Delete 키 (1.6.0 공통 규칙, 사용자 결정 12-22) ----------
# 지울 수 있는 목록은 모두 Delete 키가 먹어야 한다. 목록을 만들면 꼭 둘 중 하나를 부른다:
#   delete_key(목록, 할 일, 말)      Delete = 그 화면의 [지우기]·[빼기] 버튼과 같은 일
#   no_delete_key(목록, "까닭")      지울 것이 없는 목록 (보기만 하는 표 등)
# 빠뜨리면 tests/test_160.py 의 test_every_list_decides_delete_key 가 잡는다.
FILES_TIP = "Delete 키로도 지울 수 있어요 (먼저 물어보고, 보관함으로 옮겨요)."
LIST_TIP = "고른 줄은 Delete 키로도 목록에서 뺄 수 있어요."


def _delete_filter():
    from PySide6.QtCore import QEvent, QObject, QTimer
    from PySide6.QtCore import Qt as _Qt

    class DeleteKey(QObject):
        """Delete 를 목록이 직접 받는다. 단축키(QShortcut)는 윈도우에서 안 먹을 때가 있었다(1.1.1 [기록])."""

        def __init__(self, widget, slot):
            super().__init__(widget)
            self.slot = slot
            widget.installEventFilter(self)

        def eventFilter(self, obj, ev):
            t = ev.type()
            if t not in (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride) or ev.key() != _Qt.Key.Key_Delete:
                return False
            if ev.modifiers() & ~_Qt.KeyboardModifier.KeypadModifier:
                return False  # Shift+Delete(영구 삭제)는 [기록]에서만
            ev.accept()
            if t == QEvent.Type.KeyPress and not ev.isAutoRepeat():
                QTimer.singleShot(0, self, self.slot)
            return True

    return DeleteKey


def delete_key(widgets, slot, tip: str = LIST_TIP) -> None:
    """목록(하나 또는 여럿)에 포커스가 있을 때 Delete 키 = slot. 1.1, 1.6.0에서 파일을 지우는 목록까지."""
    cls = _delete_filter()
    for w in widgets if isinstance(widgets, (list, tuple)) else (widgets,):
        cls(w, slot)
        w.setProperty("deleteKey", "yes")
        old = w.toolTip()
        w.setToolTip((old + "\n" if old else "") + tip)


def no_delete_key(widget, why: str) -> None:
    """지울 것이 없는 목록이라고 적어 둔다 (why: 읽는 사람을 위한 까닭)."""
    widget.setProperty("deleteKey", f"no: {why}")


# 1.11.0 공통 규칙: 모든 목록은 끌어서 여러 줄 고르기 (까닭이 있으면 no_drag_select)
from bangju.ui.pickrows import PICK_TIP, drag_select, no_drag_select, set_checks  # noqa: E402,F401


def pick_for_delete(parent, checked: list, selected: list, unit: str = "개", title: str = "지우기", key=id) -> list:
    """Delete 키로 지울 것 고르기: 체크한 것과 파란 줄(고른 줄)이 다르면 어느 쪽인지 묻는다.

    체크 칸이 있는 목록에서, 저절로 체크된 것이 많은데 한 줄만 지우려다 모두 지우는 일이 없게.
    """
    if not checked or not selected:
        return list(checked or selected)
    if {key(x) for x in checked} == {key(x) for x in selected}:
        return list(checked)
    from PySide6.QtWidgets import QMessageBox

    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle(title)
    box.setText(f"어느 것을 지울까요?\n\n체크한 것 {len(checked):,}{unit} · 파란 줄로 고른 것 {len(selected):,}{unit}")
    sel = box.addButton(f"고른 줄 {len(selected):,}{unit}", QMessageBox.ButtonRole.AcceptRole)
    chk = box.addButton(f"체크한 {len(checked):,}{unit}", QMessageBox.ButtonRole.AcceptRole)
    no = box.addButton("취소", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(no)
    mark_clicks(sel, chk)
    box.exec()
    if clicked_is(box, sel):
        return list(selected)
    if clicked_is(box, chk):
        return list(checked)
    return []


def clicked_is(box, button) -> bool:
    """QMessageBox에서 누른 버튼이 button인지 (1.1.2).

    파이썬 쪽 객체가 같은지(is)만 보면 환경에 따라 같은 버튼인데도 다르다고 나올 수 있어서,
    Qt 안쪽 주소까지 비교한다. 버튼을 눌렀을 때 붙여 둔 표시(_bangju_hit)도 함께 본다.
    """
    if button is None:
        return False
    if getattr(button, "_bangju_hit", False):
        return True
    c = box.clickedButton()
    if c is None:
        return False
    if c is button:
        return True
    try:
        import shiboken6

        return shiboken6.getCppPointer(c)[0] == shiboken6.getCppPointer(button)[0]
    except Exception:  # noqa: BLE001
        return False


def mark_clicks(*buttons) -> None:
    """버튼을 누르면 _bangju_hit 표시를 남긴다 (clicked_is와 같이 쓴다)."""
    for b in buttons:
        if b is None:
            continue
        b._bangju_hit = False
        b.clicked.connect(lambda _=False, x=b: setattr(x, "_bangju_hit", True))


def reveal(path: str) -> None:
    """탐색기에서 파일을 선택한 상태로 연다."""
    if os.name == "nt" and os.path.exists(path):
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])  # noqa: S603,S607
    else:
        open_path(os.path.dirname(path) if os.path.isfile(path) else path)


def open_recycle_bin() -> None:
    """윈도우 휴지통 창을 연다."""
    if os.name == "nt":
        subprocess.Popen(["explorer", "shell:RecycleBinFolder"])  # noqa: S603,S607


# ---------- 헤더를 눌러 정렬하기 ----------
from PySide6.QtCore import Qt as _Qt  # noqa: E402
from PySide6.QtWidgets import QTreeWidgetItem as _TWI  # noqa: E402

SORT_ROLE = _Qt.ItemDataRole.UserRole + 20  # 정렬에 쓸 값 (크기·날짜 같은 숫자)
PIN_ROLE = _Qt.ItemDataRole.UserRole + 21  # 켜면 정렬해도 늘 맨 위 (중복 그룹의 '남길 파일')
RISK_RANK = {"danger": 0, "caution": 1, "safe": 2, "keep": 3}  # 판정으로 정렬: 위험 → 주의 → 안전


from bangju.core.sortkey import text_key  # noqa: E402 — 1.13.0: 모아와 같은 순서로 쓰려고 core 로


class SortItem(_TWI):
    """머리글을 눌러 정렬할 때 SORT_ROLE 값이 있으면 그 값으로, 없으면 화면 글자(text_key)로 비교한다."""

    def __lt__(self, other):
        tw = self.treeWidget()
        col = tw.sortColumn() if tw is not None else 0
        desc = tw is not None and tw.header().sortIndicatorOrder() == _Qt.SortOrder.DescendingOrder
        sp, op = bool(self.data(0, PIN_ROLE)), bool(other.data(0, PIN_ROLE))
        if sp != op:
            return sp != desc  # 오름차순·내림차순 어느 쪽이든 맨 위에 오게
        a, b = self.data(col, SORT_ROLE), other.data(col, SORT_ROLE)
        if a is None or b is None:
            return text_key(self.text(col)) < text_key(other.text(col))
        try:
            return a < b
        except TypeError:
            return str(a) < str(b)


def set_sort_keys(item, keys: dict) -> None:
    for col, value in keys.items():
        item.setData(col, SORT_ROLE, value)


class HeaderSorter:
    """목록 머리글(헤더)을 누르면 정렬한다. 한 번 더 누르면 반대로.

    처음에는 정렬하지 않은 원래 순서이고, first_desc에 든 열(크기·날짜 등)은 처음 누를 때 큰 것부터.
    groups=True면 맨 위 줄(묶음 제목)은 그대로 두고 각 묶음 안의 줄만 정렬한다.
    """

    def __init__(self, tree, first_desc: set[int] | None = None, unsortable: set[int] | None = None,
                 groups: bool = False):
        self.tree = tree
        self.first_desc = first_desc or set()
        self.unsortable = unsortable or set()
        self.groups = groups
        self.col: int | None = None
        self.order = _Qt.SortOrder.AscendingOrder
        h = tree.header()
        h.setSectionsClickable(True)
        h.setSortIndicatorShown(False)
        h.sectionClicked.connect(self._clicked)

    def _clicked(self, col: int):
        if col in self.unsortable:
            return
        if self.col == col:
            self.order = (_Qt.SortOrder.DescendingOrder if self.order == _Qt.SortOrder.AscendingOrder
                          else _Qt.SortOrder.AscendingOrder)
        else:
            self.col = col
            self.order = _Qt.SortOrder.DescendingOrder if col in self.first_desc else _Qt.SortOrder.AscendingOrder
        self.apply()

    def apply(self):
        """지금 정렬 기준으로 다시 정렬한다 (목록을 새로 채운 뒤에 부른다)."""
        if self.col is None:
            return
        h = self.tree.header()
        h.setSortIndicatorShown(True)
        if self.groups:
            h.setSortIndicator(self.col, self.order)
            for i in range(self.tree.topLevelItemCount()):
                self.tree.topLevelItem(i).sortChildren(self.col, self.order)
        else:
            self.tree.sortItems(self.col, self.order)

    def apply_to(self, item):
        """한 줄 아래의 줄들만 다시 정렬한다 (펼칠 때 새로 채운 경우)."""
        if self.col is not None:
            item.sortChildren(self.col, self.order)


def _content_height(w) -> int:
    from PySide6.QtWidgets import QScrollArea

    inner = w.widget() if isinstance(w, QScrollArea) and w.widget() is not None else w
    lay = inner.layout()
    if lay is not None and lay.hasHeightForWidth() and w.width() > 50:
        return lay.totalHeightForWidth(max(50, w.width() - 20)) + 4
    return inner.sizeHint().height() + 4


def fit_parts(sp, indexes: tuple[int, ...]) -> None:
    """경계선 칸 중 indexes 칸을 내용 높이에 맞추고 남는 높이는 나머지 칸에 준다 (처음 한 번, 1.1.3)."""
    sizes = sp.sizes()
    total = sum(sizes)
    if total <= 0 or len(sizes) != sp.count():
        return
    for i in indexes:
        if 0 <= i < sp.count() and sp.widget(i).isVisible():
            sizes[i] = min(_content_height(sp.widget(i)), int(total * 0.6))
    rest = [i for i in range(sp.count()) if i not in indexes and sp.widget(i).isVisible()]
    left = total - sum(sizes[i] for i in range(sp.count()) if i not in rest)
    if rest and left > 0:
        for i in rest:
            sizes[i] = max(40, left // len(rest))
        sp.setSizes(sizes)


def vsplit(settings, key: str, *parts, stretch: tuple[int, ...] | None = None, fit: tuple[int, ...] = ()):
    """위아래로 놓은 칸들 사이에 끌 수 있는 경계선을 둔다 (1.1.3). 끈 크기는 settings.splits[key]에 기억한다.

    parts: 위젯들. stretch: 칸마다 늘어나는 비율 (창이 커질 때 어느 칸이 늘지). settings가 None이면 기억하지 않는다
    (나중에 remember_split으로 붙일 수 있다).
    """
    from PySide6.QtWidgets import QSplitter

    sp = QSplitter(_Qt.Orientation.Vertical)
    sp.setChildrenCollapsible(False)
    sp.setHandleWidth(7)
    for w in parts:
        sp.addWidget(w)
    for i, f in enumerate(stretch or ()):
        sp.setStretchFactor(i, f)
    for i in range(1, sp.count()):
        sp.handle(i).setToolTip("끌어서 위아래 크기를 바꿀 수 있어요")
    restored = False
    if settings is not None and key:
        restored = remember_split(sp, settings, key)
    if fit and not restored:
        from PySide6.QtCore import QTimer

        # 처음에는 fit 칸(위쪽 정보 등)을 내용 높이에 맞춘다. 화면이 처음 보일 때 한 번.
        state = {"done": False}

        def first_show():
            if (not state["done"] and sp.isVisible() and sum(sp.sizes()) > 0
                    and all(sp.widget(i).isVisible() for i in range(sp.count()))):
                state["done"] = True
                fit_parts(sp, fit)

        t = QTimer(sp)
        t.setInterval(300)
        t.timeout.connect(lambda: (first_show(), t.stop() if state["done"] else None))
        t.start()
    return sp


def remember_split(sp, settings, key: str) -> bool:
    """경계선 위치를 settings.splits[key]에서 되살리고, 끌면 0.6초 뒤 저장한다 (1.1.3). 되살렸으면 True."""
    from PySide6.QtCore import QTimer

    saved = (getattr(settings, "splits", None) or {}).get(key)
    restored = bool(saved and len(saved) == sp.count() and all(isinstance(x, int) and x >= 0 for x in saved)
                    and sum(saved) > 0)
    if restored:
        sp.setSizes(saved)
    timer = QTimer(sp)
    timer.setSingleShot(True)
    timer.setInterval(600)

    def save():
        splits = dict(getattr(settings, "splits", None) or {})
        splits[key] = [int(x) for x in sp.sizes()]
        settings.splits = splits
        settings.save()

    timer.timeout.connect(save)
    sp.splitterMoved.connect(lambda *_: timer.start())
    return restored


def fit_in_splitter(widget, share: float = 0.6) -> None:
    """widget이 든 경계선 칸이 내용보다 작으면 다른 칸에서 떼어 와 넓힌다 (AI 답이 나왔을 때 등, 1.1.3)."""
    from PySide6.QtWidgets import QSplitter

    w = widget
    while w is not None and not isinstance(w.parentWidget(), QSplitter):
        w = w.parentWidget()
    if w is None:
        return
    sp = w.parentWidget()
    i = sp.indexOf(w)
    sizes = sp.sizes()
    if len(sizes) < 2:
        return
    want_h = widget.heightForWidth(widget.width()) if widget.hasHeightForWidth() else widget.sizeHint().height()
    want = min(want_h + 12, int(sum(sizes) * share))
    if sizes[i] >= want:
        return
    j = max((k for k in range(len(sizes)) if k != i), key=lambda k: sizes[k])
    take = min(want - sizes[i], max(0, sizes[j] - 80))
    if take > 0:
        sizes[j] -= take
        sizes[i] += take
        sp.setSizes(sizes)


class _Bulk:
    """큰 목록을 채우는 동안 목록을 잠깐 숨긴다 (1.1.3).

    보이는 목록에 묶음(그룹) 줄과 그 아래 줄을 하나씩 넣으면 줄을 넣을 때마다 목록이 줄 높이를 다시 재서
    줄 수의 제곱만큼 느려진다(중복 그룹 600개에 49초, 5천 개면 수십 분 '응답 없음'). 숨긴 채 채우면 1초 남짓.
    숨겼다 보이는 사이 깜빡이지 않게 위 칸의 그리기도 잠깐 멈춘다.
    """

    def __init__(self, view):
        self.view = view
        self.active = False

    def __enter__(self):
        v = self.view
        if v is not None and v.isVisible():
            self.active = True
            self.focus = v.hasFocus()
            self.parent = v.parentWidget()
            if self.parent is not None:
                self.parent.setUpdatesEnabled(False)
            v.hide()
        return self

    def __exit__(self, *_exc):
        if self.active:
            v = self.view
            v.show()
            if self.parent is not None:
                self.parent.setUpdatesEnabled(True)
            if self.focus:
                v.setFocus()
        return False


def bulk(view) -> _Bulk:
    return _Bulk(view)


def bulk_fill(attr: str = "tree"):
    """목록을 채우는 함수에 붙인다: 채우는 동안 self.<attr> 목록을 잠깐 숨긴다 (1.1.3)."""
    import functools

    def deco(fn):
        @functools.wraps(fn)
        def wrapper(self, *a, **kw):
            with _Bulk(getattr(self, attr, None)):
                return fn(self, *a, **kw)
        return wrapper
    return deco


def setup_tree(tree, widths: dict[int, int] | None = None, first_desc: set[int] | None = None,
               unsortable: set[int] | None = None, groups: bool = False, sort: bool = True):
    """모든 목록의 기본: 열 폭은 경계선을 끌어 바꾸고, 머리글을 누르면 정렬하고, 긴 글자는 가운데를 줄인다.

    sort=False: 순서 자체가 의미 있는 목록(규칙 순서, 진행 순서)이나 이미 Qt 정렬을 쓰는 목록.
    돌려주는 값: HeaderSorter (sort=False면 None). 목록을 새로 채운 뒤 sorter.apply()를 부른다.
    """
    from PySide6.QtWidgets import QHeaderView

    h = tree.header()
    h.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    h.setStretchLastSection(True)
    h.setMinimumSectionSize(36)
    for c, w in (widths or {}).items():
        h.resizeSection(c, w)
    tree.setTextElideMode(_Qt.TextElideMode.ElideMiddle)
    return HeaderSorter(tree, first_desc, unsortable, groups) if sort else None


def primary(button) -> None:
    """주요 버튼 강조."""
    button.setDefault(True)
    font = button.font()
    font.setBold(True)
    button.setFont(font)


# ---------- 창 크기를 자유롭게 하기 위한 도우미 ----------
from PySide6.QtCore import QPoint, QRect, QSize, Qt  # noqa: E402
from PySide6.QtGui import QImage, QPixmap  # noqa: E402
from PySide6.QtWidgets import QFrame, QLabel, QLayout, QScrollArea, QSizePolicy, QWidget  # noqa: E402


def scrollable(widget: QWidget) -> QScrollArea:
    """창을 작게 줄였을 때 내용이 잘리지 않고 스크롤되게 감싼다."""
    area = QScrollArea()
    area.setWidget(widget)
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setMinimumSize(1, 1)
    return area


class ElidedLabel(QLabel):
    """한 줄 글 칸: 폭이 모자라면 가운데(또는 끝)를 '…'로 줄이고, 글이 길어져도 화면 폭을 넓히지 않는다. 1.1.1.

    전체 글은 풍선 도움말로 보인다. 경로처럼 띄어 쓰기가 없는 긴 글에 쓴다.
    """

    def __init__(self, text: str = "", mode=Qt.TextElideMode.ElideMiddle, parent=None):
        super().__init__(parent)
        self._full = ""
        self._mode = mode
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(1)
        self.setText(text)

    def setText(self, text: str):  # noqa: N802 - Qt 이름
        self._full = text or ""
        self.setToolTip(self._full if len(self._full) > 20 else "")
        self._refresh()

    def text(self) -> str:
        return self._full

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._refresh()

    def _refresh(self):
        w = max(10, self.width() - 4)
        QLabel.setText(self, self.fontMetrics().elidedText(self._full, self._mode, w))

    def minimumSizeHint(self):
        return QSize(1, super().minimumSizeHint().height())


def pair(*widgets) -> QWidget:
    """이름표와 칸을 한 덩어리로 (FlowLayout에서 같이 다음 줄로 넘어가게)."""
    from PySide6.QtWidgets import QHBoxLayout

    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    for x in widgets:
        h.addWidget(x)
    return w


def fluid(label: QLabel) -> QLabel:
    """글이 아무리 길어져도 화면(페이지) 폭을 넓히지 않는 글 칸으로 (줄을 바꿔 보여 줌). 1.1.1.

    길게 바뀌는 상태 글(검사 결과 요약 등)이 한 줄로 길어지면 화면 최소 폭이 그만큼 커져서, 오른쪽이 잘리고
    가로 스크롤이 생기고 버튼이 왔다 갔다 했다. 줄 바꿈 + 가로 크기 정책 Ignored로 받은 폭 안에서만 그린다.
    """
    label.setWordWrap(True)
    sp = label.sizePolicy()
    sp.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
    label.setSizePolicy(sp)
    label.setMinimumWidth(1)
    return label


def _find_in_layout(layout, widget):
    if layout is None:
        return None
    for i in range(layout.count()):
        it = layout.itemAt(i)
        if it.widget() is widget:
            return layout, i
        if it.layout() is not None:
            got = _find_in_layout(it.layout(), widget)
            if got:
                return got
    return None


def fluid_labels(page: QWidget) -> int:
    """화면 객체의 글 칸 속성(self.status 같은, 글이 바뀌는 것) 중 한 줄을 다 차지하거나 늘어나는 자리에 있는 것을
    fluid로 바꾼다. '찾을 파일'처럼 다른 칸 옆에 붙은 짧은 이름표는 건드리지 않는다. 바꾼 개수를 돌려준다."""
    from PySide6.QtWidgets import QBoxLayout, QGridLayout, QVBoxLayout

    n = 0
    for obj in list(vars(page).values()):
        if not isinstance(obj, QLabel) or isinstance(obj, (ElidedLabel, ScaledImageLabel)) or obj.pixmap() and not obj.pixmap().isNull():
            continue
        parent = obj.parentWidget()
        got = _find_in_layout(parent.layout() if parent else None, obj)
        if not got:
            continue
        lay, idx = got
        full_row = isinstance(lay, (QVBoxLayout, QGridLayout)) or (
            isinstance(lay, QBoxLayout) and lay.direction() in (QBoxLayout.Direction.TopToBottom,
                                                                QBoxLayout.Direction.BottomToTop))
        stretchy = isinstance(lay, QBoxLayout) and not full_row and lay.stretch(idx) > 0
        if full_row or stretchy:
            fluid(obj)
            n += 1
    return n


class FlowLayout(QLayout):
    """폭이 좁으면 다음 줄로 넘어가는 배치 (버튼 줄 등)."""

    def __init__(self, parent=None, spacing: int = 6):
        super().__init__(parent)
        self._items = []
        self._spacing = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QRect(0, 0, width, 0), test=True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, test=False)

    def sizeHint(self):
        """한 줄로 놓았을 때의 크기 (최소 크기는 가장 큰 칸 하나)."""
        w = h = 0
        for it in self._items:
            if it.widget() is not None and it.widget().isHidden():
                continue
            hint = it.sizeHint()
            w += hint.width() + (self._spacing if w else 0)
            h = max(h, hint.height())
        m = self.contentsMargins()
        return QSize(w + m.left() + m.right(), h + m.top() + m.bottom()).expandedTo(self.minimumSize())

    def minimumSize(self):
        size = QSize()
        for it in self._items:
            size = size.expandedTo(it.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _do_layout(self, rect, test: bool) -> int:
        x, y, line_h = rect.x(), rect.y(), 0
        for it in self._items:
            if it.widget() is not None and it.widget().isHidden():
                continue
            hint = it.sizeHint()
            # 1.1.2: 한 칸이 줄 폭보다 넓으면 줄 폭에 맞춘다 (최소 크기보다는 작게 하지 않음)
            hint = QSize(max(it.minimumSize().width(), min(hint.width(), max(1, rect.width()))), hint.height())
            nx = x + hint.width() + self._spacing
            if nx - self._spacing > rect.right() + 1 and line_h > 0:
                x = rect.x()
                y += line_h + self._spacing
                nx = x + hint.width() + self._spacing
                line_h = 0
            if not test:
                it.setGeometry(QRect(QPoint(x, y), hint))
            x = nx
            line_h = max(line_h, hint.height())
        return y + line_h - rect.y()


def flow(*widgets, spacing: int = 6) -> QWidget:
    """폭이 좁으면 다음 줄로 넘어가는 버튼 줄 (1.1.2)."""
    w = QWidget()
    lay = FlowLayout(w, spacing)
    for x in widgets:
        lay.addWidget(x)
    return w


class Responsive(QWidget):
    """넓으면 가로로 나란히, 좁으면 세로로 쌓는 칸 (1.1.2).

    최소 폭은 '세로로 쌓았을 때'(가장 넓은 칸 하나) 기준이라, 안에 든 것이 많아도 화면 폭을 넓히지 않는다.
    받은 폭이 가로로 놓기에 모자라면 세로로 바꾼다. 받은 폭만 보고 정하므로 왔다 갔다 하지 않는다.
    need: 가로로 놓을 최소 폭 (주지 않으면 칸들의 알맞은 폭을 더한 값).
    """

    def __init__(self, spacing: int = 8, need: int = 0, parent=None, reverse_vertical: bool = False,
                 on_change=None):
        """reverse_vertical: 세로로 쌓을 때 뒤의 칸을 위로 (오른쪽 목록을 위에 보이고 싶을 때).
        on_change(가로인지): 방향이 바뀐 뒤에 부른다 (칸 크기 제한을 바꾸는 데 쓴다)."""
        from PySide6.QtWidgets import QBoxLayout

        super().__init__(parent)
        self.box = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(spacing)
        self._need = need
        self._vdir = QBoxLayout.Direction.BottomToTop if reverse_vertical else QBoxLayout.Direction.TopToBottom
        self._on_change = on_change

    def add(self, item, stretch: int = 0, top: bool = False):
        if isinstance(item, QLayout):
            self.box.addLayout(item, stretch)
        else:
            self.box.addWidget(item, stretch)
            if top:
                self.box.setAlignment(item, Qt.AlignmentFlag.AlignTop)
        return item

    def _items(self, with_stretch: bool = False):
        out = []
        for i in range(self.box.count()):
            it = self.box.itemAt(i)
            if it.spacerItem() is not None:
                continue
            if it.widget() is not None and it.widget().isHidden():
                continue
            out.append((it, self.box.stretch(i)) if with_stretch else it)
        return out

    def horizontal_need(self) -> int:
        """늘어나는 칸(stretch)은 글 길이와 상관없이 160px로 셈한다: 상태 글이 길어졌다고 줄이 바뀌면
        버튼이 왔다 갔다 하니까."""
        if self._need:
            return self._need
        items = self._items(with_stretch=True)
        total = 0
        for it, stretch in items:
            mn = it.minimumSize().width()
            total += max(mn, 160) if stretch else max(mn, it.sizeHint().width())
        return total + self.box.spacing() * max(0, len(items) - 1)

    def is_horizontal(self) -> bool:
        from PySide6.QtWidgets import QBoxLayout

        return self.box.direction() == QBoxLayout.Direction.LeftToRight

    def minimumSizeHint(self):
        items = self._items()
        w = max((it.minimumSize().width() for it in items), default=0)
        return QSize(w, self.box.minimumSize().height())

    def resizeEvent(self, e):
        self._apply(e.size().width())
        super().resizeEvent(e)

    def _apply(self, width: int):
        from PySide6.QtWidgets import QBoxLayout

        want = QBoxLayout.Direction.LeftToRight if width >= self.horizontal_need() else self._vdir
        if self.box.direction() != want:
            self.box.setDirection(want)
            if self._on_change is not None:
                self._on_change(want == QBoxLayout.Direction.LeftToRight)
            self.updateGeometry()


def action_row(left: list, label: QLabel | None, right: list) -> QWidget:
    """[모두 선택][모두 해제] 고른 개수 …… [실행 버튼] 줄 (1.1.2).

    실행 버튼은 늘 오른쪽 끝에 그대로 있고, 왼쪽 버튼들만 좁으면 다음 줄로 넘어간다.
    고른 개수 글은 왼쪽 버튼들 맨 뒤에 있어서 글이 바뀌어도 다른 버튼이 움직이지 않는다.
    """
    from PySide6.QtWidgets import QHBoxLayout

    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(12)
    items = list(left) + ([label] if label is not None else [])
    h.addWidget(flow(*items), 1)
    if right:
        h.addWidget(flow(*right), 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)
    return w


class ScaledImageLabel(QLabel):
    """패널 폭에 맞춰 줄어드는 그림 (원래 크기보다 크게 늘리지는 않음)."""

    def __init__(self, max_height: int = 220, parent=None):
        super().__init__(parent)
        self._img: QImage | None = None
        self._max_h = max_height
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setMinimumSize(1, 1)

    def set_image(self, img: QImage | None):
        self._img = img if img is not None and not img.isNull() else None
        self._rescale()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._rescale()

    def _rescale(self):
        if self._img is None:
            self.clear()
            self.setFixedHeight(0)
            return
        w = max(1, self.width())
        pix = QPixmap.fromImage(self._img).scaled(
            QSize(min(w, self._img.width()), min(self._max_h, self._img.height())),
            Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation,
        )
        if self.height() != pix.height():
            self.setFixedHeight(pix.height())
        self.setPixmap(pix)
