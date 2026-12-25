"""1.2.2: [사진 고르기] 보기 '모든 사진' (폴더별·찍은 달별·한 묶음)."""

import os

from test_120 import _app, _make_library, _wait  # noqa: E402 - 같은 폴더의 시험 도구


def test_all_photos_view(tmp_path, monkeypatch):
    monkeypatch.setenv("BANGJU_DATA_DIR", str(tmp_path / "appdata"))
    app = _app()
    from PySide6.QtCore import Qt

    from bangju.settings import Settings
    from bangju.ui.photos_tab import MODES, PhotosTab

    assert MODES[0] == ("모든 사진", "all")
    root = tmp_path / "사진"
    _make_library(root)
    s = Settings.load()
    tab = PhotosTab(s)
    tab.resize(1100, 800)
    tab.show()
    try:
        tab.root_edit.setText(str(root))
        tab.start()
        assert _wait(app, lambda: tab.result is not None and not tab.is_busy())
        tab.mode.setCurrentIndex(tab.mode.findData("all"))
        ok = [p for p in tab.result.photos if not p.error]

        def groups():
            return [tab.tree.topLevelItem(i) for i in range(tab.tree.topLevelItemCount())]

        # 폴더별: 사진이 든 폴더마다 한 묶음, 모두 합치면 읽은 사진 전부, 처음엔 체크 없음
        folders = {os.path.dirname(p.path) for p in ok}
        assert len(groups()) == len(folders)
        assert sum(g.childCount() for g in groups()) == len(ok)
        assert tab._checked() == []
        assert tab.tree.headerItem().text(1) == "종류"
        assert any(g.text(0).startswith("AI") for g in groups())  # 고른 폴더 아래 'AI' 폴더
        assert not tab.btn_folders.isVisible()
        kinds = {g.child(j).text(1) for g in groups() for j in range(g.childCount())}
        assert "AI · NovelAI" in kinds

        # 찍은 달별·한 묶음
        tab.all_by.setCurrentIndex(tab.all_by.findData("month"))
        tab._regroup()
        assert all("년" in g.text(0) and "월" in g.text(0) for g in groups())
        assert sum(g.childCount() for g in groups()) == len(ok)
        tab.all_by.setCurrentIndex(tab.all_by.findData("none"))
        tab._regroup()
        assert len(groups()) == 1 and groups()[0].text(0).startswith("모든 사진")
        assert groups()[0].childCount() == len(ok) and groups()[0].isExpanded()
        assert s.photo_all_by == "none" and s.photo_mode == "all"

        # 체크한 것만 지우기 쪽으로 넘어감 (지우기 버튼이 켜짐)
        groups()[0].child(0).setCheckState(0, Qt.CheckState.Checked)
        assert len(tab._checked()) == 1 and tab.btn_run.isEnabled()

        # 다른 보기로 갔다 와도 그대로
        tab.mode.setCurrentIndex(tab.mode.findData("ai"))
        tab.mode.setCurrentIndex(tab.mode.findData("all"))
        assert len(groups()) == 1
    finally:
        tab.stop()
        tab.close()
