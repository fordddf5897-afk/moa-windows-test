"""1.1.13: 어두운 화면에서 창이 비활성이면 체크한 상자의 체크가 안 보이던 것 (윈도우 점검 A2로 재현·확인)."""

import os


def _app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_inactive_checkbox_accent_follows_active():
    app = _app()
    from PySide6.QtGui import QColor, QPalette
    from PySide6.QtWidgets import QApplication

    from bangju.ui import theme

    G, R = QPalette.ColorGroup, QPalette.ColorRole
    theme.install()
    theme.apply("dark")
    try:
        # 윈도우 11 모양에서 Qt가 주는 체크 상자 팔레트처럼: 활성은 강조색, 비활성은 창 바탕색
        p = QPalette(app.palette())
        p.setColor(G.Active, R.Accent, QColor("#4cc2ff"))
        p.setColor(G.Inactive, R.Accent, QColor("#1e1e1e"))
        p.setColor(G.Active, R.Button, QColor("#4cc2ff"))
        p.setColor(G.Inactive, R.Button, QColor("#3c3c3c"))
        QApplication.setPalette(p, "QCheckBox")
        assert theme.fix_check_palettes() is True
        got = QApplication.palette("QCheckBox")
        assert got.color(G.Inactive, R.Accent).name() == "#4cc2ff"
        assert got.color(G.Inactive, R.Button).name() == "#4cc2ff"
        assert theme.fix_check_palettes() is False  # 두 번째는 할 일 없음
        theme.FIX_CHECK = False
        QApplication.setPalette(p, "QRadioButton")
        assert theme.fix_check_palettes() is False  # 스위치를 끄면 안 건드림
    finally:
        theme.FIX_CHECK = True
        theme.apply("light")
        for cls in ("QCheckBox", "QRadioButton"):  # 다른 시험에 남지 않게
            QApplication.setPalette(app.palette(), cls)
    assert theme.fix_check_palettes() is False  # 밝은 화면에서는 안 건드림
