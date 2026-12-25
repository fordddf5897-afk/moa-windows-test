"""화면 밝기 색 짝 (0.12)."""

import os

import pytest

from bangju.ui import theme


def test_pairs_are_one_to_one_and_idempotent():
    dark = set(theme.TO_DARK.values())
    light = set(theme.TO_DARK.keys())
    assert len(dark) == len(light)
    # 이미 바꾼 색을 또 바꿔도 그대로(두 번 넣어도 안전)
    assert not (dark & light)
    for k, v in theme.COLOR_PAIRS.items():
        assert k == k.lower() and v == v.lower() and len(k) == len(v) == 7


def test_col_and_css(monkeypatch):
    monkeypatch.setattr(theme, "_dark", False)
    assert theme.col("#1A7F37") == "#1a7f37"
    assert theme.css("color:#1a7f37;") == "color:#1a7f37;"
    monkeypatch.setattr(theme, "_dark", True)
    assert theme.col("#1A7F37") == "#3fb950"
    assert theme.col("#123456") == "#123456"  # 짝 없는 색은 그대로
    s = "QLabel { color:#57606A; background:#f6f8fa; border:1px solid #d0d7de; } #0969da11"
    out = theme.css(s)
    assert "#b1bac4" in out and "#151b23" in out and "#3d444e" in out
    assert "#0969da11" in out  # 8자리(투명도)는 건드리지 않음
    assert theme.css(out) == out
    assert theme._swap(out, theme.TO_LIGHT) == s.replace("#57606A", "#57606a")


def test_settings_keep_theme(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path))
    from bangju.settings import Settings

    s = Settings.load()
    assert s.theme == "system"
    s.theme = "dark"
    s.save()
    assert Settings.load().theme == "dark"


@pytest.mark.skipif(not os.environ.get("QT_QPA_PLATFORM"), reason="화면 없음")
def test_apply_switches_and_back():
    from PySide6.QtWidgets import QApplication, QLabel

    app = QApplication.instance() or QApplication([])
    if not isinstance(app, QApplication):
        pytest.skip("다른 시험이 창 없는 앱을 먼저 만들었음")
    theme.install()
    lab = QLabel()
    theme.apply("dark")
    lab.setStyleSheet("color:#cf222e;")
    assert "#f85149" in lab.styleSheet()
    theme.apply("light")
    theme.recolor(lab)
    assert "#cf222e" in lab.styleSheet()
    assert app is not None


def _lum(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def test_faint_text_readable_on_dark():
    """0.12.1: 흐린 글자도 어두운 목록 바탕(#22272e)에서 대비 5.5 이상."""
    bg = _lum("#22272e")
    for light in ("#57606a", "#6e7781", "#8c959f"):
        fg = _lum(theme.TO_DARK[light])
        assert (fg + 0.05) / (bg + 0.05) >= 5.5, light


@pytest.mark.skipif(not os.environ.get("QT_QPA_PLATFORM"), reason="화면 없음")
def test_rows_store_light_and_draw_dark():
    """0.13.4: 목록 줄 색은 밝은 색으로 저장하고, 어두울 때 그릴 때만 바꾼다(줄이 많아도 밝기 바꾸기가 빠르게)."""
    from PySide6.QtGui import QColor, QPalette
    from PySide6.QtWidgets import QApplication, QStyleOptionViewItem, QTreeWidget, QTreeWidgetItem

    app = QApplication.instance() or QApplication([])
    if not isinstance(app, QApplication):
        pytest.skip("다른 시험이 창 없는 앱을 먼저 만들었음")
    theme.install()
    tree = QTreeWidget()
    tree.setColumnCount(2)
    theme.ensure_delegate(tree)
    it = QTreeWidgetItem(tree, ["a", "b"])
    theme.apply("dark")
    it.setForeground(1, QColor("#1a7f37"))
    assert it.foreground(1).color().name() == "#1a7f37"
    o = QStyleOptionViewItem()
    tree.itemDelegate().initStyleOption(o, tree.model().index(0, 1))
    assert o.palette.color(QPalette.ColorRole.Text).name() == "#3fb950"
    theme.apply("light")
    o = QStyleOptionViewItem()
    tree.itemDelegate().initStyleOption(o, tree.model().index(0, 1))
    assert o.palette.color(QPalette.ColorRole.Text).name() == "#1a7f37"
