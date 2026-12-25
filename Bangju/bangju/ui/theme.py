"""화면 밝기: 윈도우 따라가기 · 밝게 · 어둡게 (0.12).

화면 곳곳의 글자·배경 색은 밝은 화면용 색(GitHub 색)으로 적혀 있다. 어두운 화면에서는 같은 자리의 색을
짝이 되는 어두운 화면용 색으로 바꿔 보여 준다(COLOR_PAIRS). 그래서 화면 코드를 하나하나 고치지 않고
- 새로 넣는 글·색(setStyleSheet, QLabel.setText, QTextEdit.setHtml, 목록 줄 글자·배경 색)은 넣을 때 바꾸고
- 이미 떠 있는 화면은 밝기를 바꿀 때 recolor()가 한 번 훑어서 바꾼다.
Qt 자체 부품(버튼·목록·스크롤바)은 Qt 6.8+의 setColorScheme으로, 안 되면 Fusion + 어두운 팔레트로.
"""

from __future__ import annotations

import time

import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QGuiApplication, QPalette

MODES = ("system", "light", "dark")
MODE_NAMES = {"system": "윈도우 따라가기", "light": "밝게", "dark": "어둡게"}

# 밝은 화면 색 → 어두운 화면 색 (서로 하나씩만 짝: 거꾸로도 바꿀 수 있게 겹치지 않게)
COLOR_PAIRS = {
    # 흐린 글자는 어두운 바탕(#22272e)에서도 대비 5.5 이상 (0.12.1: 더 밝게)
    "#57606a": "#b1bac4",  # 흐린 글자 (대비 7.6)
    "#6e7781": "#a3adb8",  # 메뉴 묶음 이름 (6.6)
    "#8c959f": "#98a1ab",  # 더 흐린 글자: 숨긴 프로그램·꺼진 줄·작은 것 (5.7)
    "#24292f": "#e6edf3",  # 글자
    "#1f2328": "#e6edf2",
    "#9a6700": "#d29922",  # 조심(노랑) 글자
    "#bc4c00": "#f0883e",  # 주황 글자
    "#cf222e": "#f85149",  # 빨강
    "#1a7f37": "#3fb950",  # 초록
    "#0969da": "#4493f8",  # 파랑
    "#0550ae": "#79c0ff",  # 메뉴 고른 글자
    "#f6f8fa": "#151b23",  # 옅은 바탕(메뉴·상자)
    "#eaeef2": "#262c36",  # 마우스 올림·빈 막대
    "#d8dee4": "#3d444d",  # 선
    "#d0d7de": "#3d444e",
    "#dbeafe": "#1f3b61",  # 메뉴 고른 바탕
    "#fff8c5": "#3a3000",  # 노랑 바탕
    "#fff1e5": "#331d0c",  # 주황 바탕
    "#ffebe9": "#3a1d1d",  # 빨강 바탕
    "#dafbe1": "#12261e",  # 초록 바탕
    "#ddf4ff": "#122339",  # 파랑 바탕
}
TO_DARK = dict(COLOR_PAIRS)
TO_LIGHT = {v: k for k, v in COLOR_PAIRS.items()}
assert len(TO_LIGHT) == len(TO_DARK), "어두운 색이 겹치면 거꾸로 못 바꾼다"
_HEX = re.compile(r"#[0-9a-fA-F]{6}\b")

_mode = "system"
_dark = False
_installed = False
_orig: dict[str, object] = {}
_custom_palette = False


# ---------- 지금 상태 ----------
def mode() -> str:
    return _mode


def is_dark() -> bool:
    return _dark


def col(hex_light: str) -> str:
    """밝은 화면용 색 → 지금 화면에 맞는 색."""
    h = hex_light.lower()
    return TO_DARK.get(h, h) if _dark else h


def qcol(hex_light: str) -> QColor:
    return QColor(col(hex_light))


def _swap(text: str, table: dict[str, str]) -> str:
    if not text or "#" not in text:
        return text
    return _HEX.sub(lambda m: table.get(m.group(0).lower(), m.group(0)), text)


def css(text: str) -> str:
    """스타일·HTML 글 안의 색을 지금 화면에 맞게."""
    return _swap(text, TO_DARK) if _dark else text


def _map_brush(b, table: dict[str, str]):
    if isinstance(b, QColor):
        m = table.get(b.name().lower())
        return QColor(m) if m else b
    if isinstance(b, QBrush) and b.style() != Qt.BrushStyle.NoBrush:
        m = table.get(b.color().name().lower())
        return QBrush(QColor(m), b.style()) if m else b
    return b


# ---------- 넣을 때 바꾸기 ----------
def install() -> None:
    """글·색을 넣는 함수들이 어두운 화면에서 짝 색을 쓰게 한다 (한 번만)."""
    global _installed
    if _installed:
        return
    from PySide6.QtWidgets import QLabel, QListWidgetItem, QTextEdit, QTreeWidgetItem, QWidget

    _orig["css"] = QWidget.setStyleSheet
    _orig["label"] = QLabel.setText
    _orig["html"] = QTextEdit.setHtml
    _orig["tfg"] = QTreeWidgetItem.setForeground
    _orig["tbg"] = QTreeWidgetItem.setBackground
    _orig["lfg"] = QListWidgetItem.setForeground
    _orig["lbg"] = QListWidgetItem.setBackground

    def set_style(self, text):
        _orig["css"](self, css(text) if _dark else text)

    def set_text(self, text):
        _orig["label"](self, css(text) if _dark else text)

    def set_html(self, text):
        _orig["html"](self, css(text) if _dark else text)

    # 0.13.4: 목록 줄 색은 늘 밝은 화면 색으로 저장하고, 어두울 때는 그릴 때 ThemeDelegate가 바꾼다.
    # (밝기를 바꿀 때 줄 수천 개를 하나하나 다시 칠하지 않게 — 하위 폴더가 많을수록 느렸던 원인)
    def tree_fg(self, column, brush):
        _orig["tfg"](self, column, _map_brush(brush, TO_LIGHT))

    def tree_bg(self, column, brush):
        _orig["tbg"](self, column, _map_brush(brush, TO_LIGHT))

    def list_fg(self, brush):
        _orig["lfg"](self, _map_brush(brush, TO_LIGHT))

    def list_bg(self, brush):
        _orig["lbg"](self, _map_brush(brush, TO_LIGHT))

    QWidget.setStyleSheet = set_style
    QLabel.setText = set_text
    QTextEdit.setHtml = set_html
    QTreeWidgetItem.setForeground = tree_fg
    QTreeWidgetItem.setBackground = tree_bg
    QListWidgetItem.setForeground = list_fg
    QListWidgetItem.setBackground = list_bg
    _installed = True
    app = QGuiApplication.instance()
    if app is not None:
        try:
            app.styleHints().colorSchemeChanged.connect(lambda *_: _on_system_changed())
        except (AttributeError, RuntimeError):
            pass
        global _watcher
        _watcher = _ShowWatcher()
        app.installEventFilter(_watcher)


def _make_delegate_class():
    from PySide6.QtGui import QPalette
    from PySide6.QtWidgets import QStyledItemDelegate

    class ThemeDelegate(QStyledItemDelegate):
        """목록 줄을 그릴 때만 글자·바탕 색을 지금 밝기에 맞춘다 (저장된 색은 늘 밝은 화면 색)."""

        def initStyleOption(self, option, index):
            super().initStyleOption(option, index)
            if not _dark:
                return
            fg = index.data(Qt.ItemDataRole.ForegroundRole)
            if fg is not None:
                c = fg.color() if isinstance(fg, QBrush) else fg if isinstance(fg, QColor) else None
                m = TO_DARK.get(c.name().lower()) if c is not None else None
                if m:
                    option.palette.setColor(QPalette.ColorRole.Text, QColor(m))
            bg = index.data(Qt.ItemDataRole.BackgroundRole)
            if bg is not None:
                c = bg.color() if isinstance(bg, QBrush) else bg if isinstance(bg, QColor) else None
                m = TO_DARK.get(c.name().lower()) if c is not None else None
                if m:
                    option.backgroundBrush = QBrush(QColor(m))

    return ThemeDelegate


_delegate_cls = None


def ensure_delegate(view) -> None:
    """기본 대리자를 쓰는 목록에 ThemeDelegate를 단다 (직접 만든 대리자를 쓰는 목록은 그대로)."""
    global _delegate_cls
    from PySide6.QtWidgets import QStyledItemDelegate

    if _delegate_cls is None:
        _delegate_cls = _make_delegate_class()
    d = view.itemDelegate()
    if type(d) is QStyledItemDelegate:
        view.setItemDelegate(_delegate_cls(view))


FIX_CHECK = True  # 1.1.13: 창이 비활성일 때 체크 상자 바탕 (윈도우 점검 A2에서 끄고 켜 보려고 둔 스위치)
_check_timer = None


def fix_check_palettes() -> bool:
    """1.1.13: 윈도우 11 모양·어두운 화면에서 창이 비활성이면(다른 모니터나 다른 창을 누름) 체크한 상자의
    바탕이 창 바탕색(#1e1e1e)으로 칠해져서 검은 체크 표시가 안 보였다. Qt(윈도우 테마)가 체크 상자·라디오 버튼
    팔레트에서 '비활성'일 때의 강조색(체크 바탕)을 창 바탕색으로 주기 때문이다(윈도우 점검 A2로 확인)
    → '비활성'에도 '활성'과 같은 강조색·버튼 색을 준다. 바꿨으면 True."""
    if not FIX_CHECK or not _dark:
        return False
    from PySide6.QtWidgets import QApplication

    if QApplication.instance() is None:
        return False
    changed = False
    for cls in ("QCheckBox", "QRadioButton"):
        p = QApplication.palette(cls)
        dirty = False
        for role in (QPalette.ColorRole.Accent, QPalette.ColorRole.Button):
            a = p.color(QPalette.ColorGroup.Active, role)
            if p.color(QPalette.ColorGroup.Inactive, role) != a:
                p.setColor(QPalette.ColorGroup.Inactive, role, a)
                dirty = True
        if dirty:
            QApplication.setPalette(p, cls)
            changed = True
    return changed


def _schedule_check_fix():
    """윈도우 테마가 바뀌면 Qt가 팔레트를 새로 깔아서, 잠깐 모았다가 다시 맞춘다."""
    global _check_timer
    if not FIX_CHECK or not _dark:
        return
    from PySide6.QtCore import QTimer

    if _check_timer is None:
        _check_timer = QTimer()
        _check_timer.setSingleShot(True)
        _check_timer.setInterval(0)
        _check_timer.timeout.connect(fix_check_palettes)
    _check_timer.start()


def _make_watcher():
    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtWidgets import QAbstractItemView

    class ShowWatcher(QObject):
        """위젯이 보일 때: 지금 밝기에 아직 안 맞춘 것이면(숨어 있던 화면·새 창) 그때 맞춘다.

        새 창은 만들 때 넣은 글(QLabel(글) 같은)의 색도 이때 맞춰진다. 이미 맞춘 것은 번호만 보고 지나간다.
        """

        def eventFilter(self, obj, event):
            t = event.type()
            if _dark and (t == QEvent.Type.ApplicationPaletteChange or t == QEvent.Type.ThemeChange):
                _schedule_check_fix()  # 1.1.13
            if t == QEvent.Type.Show:
                try:
                    if obj.isWidgetType():
                        if isinstance(obj, QAbstractItemView):
                            ensure_delegate(obj)
                        if (_gen or _dark) and obj.property("_tg") != _gen:
                            recolor(obj)
                except RuntimeError:
                    pass
            return False

    return ShowWatcher


_watcher = None


def _ShowWatcher():
    return _make_watcher()()


_sys_timer = None


def _on_system_changed():
    """윈도우 설정이 바뀜(또는 우리가 setColorScheme을 불러서 생긴 알림). 바꾸는 중이면 무시하고, 아니면 잠깐 모았다가 한 번만."""
    global _sys_timer
    if _mode != "system" or _applying:
        return
    from PySide6.QtCore import QTimer

    if _sys_timer is None:
        _sys_timer = QTimer()
        _sys_timer.setSingleShot(True)
        _sys_timer.setInterval(150)
        _sys_timer.timeout.connect(lambda: _mode == "system" and (system_is_dark() != _dark) and apply("system"))
    _sys_timer.start()


# ---------- 바꾸기 ----------
def system_is_dark() -> bool:
    app = QGuiApplication.instance()
    try:
        return app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except AttributeError:
        return False


def dark_palette() -> QPalette:
    p = QPalette()
    c = {
        QPalette.ColorRole.Window: "#1a1e23", QPalette.ColorRole.WindowText: "#e6edf3",
        QPalette.ColorRole.Base: "#22272e", QPalette.ColorRole.AlternateBase: "#272d35",
        QPalette.ColorRole.Text: "#e6edf3", QPalette.ColorRole.Button: "#2a3038",
        QPalette.ColorRole.ButtonText: "#e6edf3", QPalette.ColorRole.Highlight: "#1f6feb",
        QPalette.ColorRole.HighlightedText: "#ffffff", QPalette.ColorRole.ToolTipBase: "#262c33",
        QPalette.ColorRole.ToolTipText: "#e6edf3", QPalette.ColorRole.PlaceholderText: "#8f98a2",
        QPalette.ColorRole.Link: "#4493f8", QPalette.ColorRole.BrightText: "#ffffff",
        QPalette.ColorRole.Light: "#3d444d", QPalette.ColorRole.Midlight: "#30363d",
        QPalette.ColorRole.Mid: "#2b3138", QPalette.ColorRole.Dark: "#111418", QPalette.ColorRole.Shadow: "#000000",
    }
    for role, h in c.items():
        p.setColor(role, QColor(h))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, role, QColor("#7d8590"))
    return p


_applying = False  # apply 안에서 다시 apply가 불리지 않게 (테마 바뀜 알림이 되돌아오는 것)
_gen = 0  # 밝기(밝게/어둡게)가 바뀔 때마다 1씩. 위젯마다 '_tg' 속성에 마지막으로 맞춘 번호를 적어 둔다.
last_timing: dict = {}  # 마지막으로 바꾸는 데 걸린 시간 (초): qt·colors·total


def apply(new_mode: str, animate: bool = False) -> bool:
    """밝기를 바꾸고 떠 있는 화면 색을 맞춘다. 어두우면 True.

    0.13.3: 덮개·스르륵을 뺐다(움직이는 동안 창 전체를 여러 번 다시 그려서 오히려 버벅였음).
    바꾸는 동안 떠 있는 창의 그리기를 멈췄다가 끝나자마자 한 번에 그리고, 색 맞추기는 지금 보이는 것만 한다.
    숨어 있는 화면은 처음 보일 때 맞춘다(_gen). animate는 예전 호출을 위해 남겨 둔 것(쓰지 않음).
    """
    global _applying
    if _applying:
        return _dark
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    _applying = True
    frozen = []
    t0 = time.perf_counter()
    try:
        if app is not None:
            for w in app.topLevelWidgets():
                try:
                    if w.isVisible() and w.updatesEnabled():
                        w.setUpdatesEnabled(False)
                        frozen.append(w)
                except RuntimeError:
                    pass
        return _apply(new_mode, False, app)
    finally:
        for w in frozen:
            try:
                w.setUpdatesEnabled(True)
            except RuntimeError:
                pass
        last_timing["total"] = time.perf_counter() - t0
        _applying = False


def _apply(new_mode: str, _animate: bool, app) -> bool:
    global _mode, _dark, _custom_palette, _gen
    from PySide6.QtWidgets import QStyleFactory

    _mode = new_mode if new_mode in MODES else "system"
    t0 = time.perf_counter()
    want = {"system": Qt.ColorScheme.Unknown, "light": Qt.ColorScheme.Light, "dark": Qt.ColorScheme.Dark}[_mode]
    hints = app.styleHints() if app else None
    if hints is not None and hasattr(hints, "setColorScheme"):
        try:
            hints.setColorScheme(want)  # Qt 6.8+: 윈도우 11 모양 그대로 어둡게
        except (AttributeError, RuntimeError):
            pass
    dark = _mode == "dark" or (_mode == "system" and system_is_dark())
    if app is not None:
        style = app.style().objectName().lower()
        # 윈도우 11 모양 + Qt 6.8 이상이면 Qt가 알아서 어둡게 그린다. 아니면(윈도우 10 모양·옛 Qt·리눅스) 직접.
        native = hints is not None and hasattr(hints, "setColorScheme") and \
            QGuiApplication.platformName() == "windows" and style == "windows11"
        if dark and not native:
            if style in ("windowsvista", "windows"):
                _orig.setdefault("style", style)
                app.setStyle(QStyleFactory.create("Fusion"))  # 윈도우 10 모양은 어두운 화면을 못 그린다
            app.setPalette(dark_palette())
            _custom_palette = True
        elif not dark and _custom_palette:
            if _orig.get("style"):
                app.setStyle(QStyleFactory.create(str(_orig.pop("style"))))
            app.setPalette(app.style().standardPalette())
            _custom_palette = False
    changed = dark != _dark
    _dark = dark
    if dark:
        fix_check_palettes()  # 1.1.13
        _schedule_check_fix()  # 테마 바뀜 알림이 뒤늦게 와서 팔레트를 다시 깔 때를 위해 한 번 더
    t1 = time.perf_counter()
    last_timing["qt"] = t1 - t0
    if changed:
        _gen += 1
        if app is not None:
            recolor(visible_only=True)
    last_timing["colors"] = time.perf_counter() - t1
    return dark


def recolor(root=None, visible_only: bool = False) -> None:
    """떠 있는 화면(또는 root 아래)의 색을 지금 밝기에 맞게 바꾼다.

    visible_only: 지금 보이는 위젯만(숨은 화면은 보일 때 ShowWatcher가 맞춤). 맞춘 위젯에는 '_tg'에 번호를 적는다.
    """
    from PySide6.QtWidgets import QAbstractItemView, QApplication, QLabel, QTextBrowser, QWidget

    table = TO_DARK if _dark else TO_LIGHT
    if root is None:
        widgets = QApplication.allWidgets()
    else:
        widgets = [root, *root.findChildren(QWidget)]
    if visible_only:
        widgets = [w for w in widgets if w.isVisible()]
    set_css = _orig.get("css") or QWidget.setStyleSheet
    set_label = _orig.get("label") or QLabel.setText
    set_html = _orig.get("html")
    for w in widgets:
        try:
            if w.property("_tg") == _gen:
                continue  # 이미 이 밝기에 맞춤
            w.setProperty("_tg", _gen)
            s = w.styleSheet()
            if s and "#" in s:
                n = _swap(s, table)
                if n != s:
                    set_css(w, n)
            if isinstance(w, QLabel):
                t = w.text()
                if t and "#" in t:
                    n = _swap(t, table)
                    if n != t:
                        set_label(w, n)
            elif isinstance(w, QTextBrowser) and set_html:
                h = w.toHtml()
                n = _swap(h, table)
                if n != h:
                    set_html(w, n)
            elif isinstance(w, QAbstractItemView):
                ensure_delegate(w)  # 줄 색은 그릴 때 바뀐다 → 보이는 줄만 다시 그리면 끝
                w.viewport().update()
            w.update()
        except RuntimeError:  # 지워진 위젯
            continue


# ---------- 작은 그림 버튼 ----------
def mode_icon(kind: str, color: str = "#57606a", size: int = 16):
    """'system'(반쪽 원) · 'light'(해) · 'dark'(달) 그림."""
    import math

    from PySide6.QtCore import QPointF, QRectF
    from PySide6.QtGui import QIcon, QPainter, QPainterPath, QPen, QPixmap

    scale = 2
    pm = QPixmap(size * scale, size * scale)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(scale, scale)
    c = QColor(color)
    p.setPen(QPen(c, 1.4))
    cx = cy = size / 2
    if kind == "light":
        r = size * 0.2
        p.setBrush(c)
        p.drawEllipse(QPointF(cx, cy), r, r)
        for i in range(8):
            a = i * math.pi / 4
            p.drawLine(QPointF(cx + math.cos(a) * r * 1.6, cy + math.sin(a) * r * 1.6),
                       QPointF(cx + math.cos(a) * r * 2.3, cy + math.sin(a) * r * 2.3))
    elif kind == "dark":
        r = size * 0.36
        outer = QPainterPath()
        outer.addEllipse(QPointF(cx, cy), r, r)
        cut = QPainterPath()
        cut.addEllipse(QPointF(cx + r * 0.55, cy - r * 0.45), r * 0.85, r * 0.85)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawPath(outer.subtracted(cut))
    else:
        r = size * 0.36
        rect = QRectF(cx - r, cy - r, r * 2, r * 2)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(rect)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawPie(rect, 90 * 16, 180 * 16)
    p.end()
    pm.setDevicePixelRatio(scale)
    return QIcon(pm)
