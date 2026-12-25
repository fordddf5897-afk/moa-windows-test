"""설정 창."""

from __future__ import annotations

import os

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox,
    QPlainTextEdit, QPushButton, QSpinBox, QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from bangju.core import ai, archive_view, backup, cachedb, fmt, shellmenu, watchctl
from bangju.paths import app_data_dir
from bangju.settings import Settings
from bangju.ui import util


class ListEditor(QWidget):
    """폴더(또는 이름) 목록 편집."""

    def __init__(self, items: list[str], help_text: str, names: bool = False, parent=None):
        super().__init__(parent)
        self.names = names
        lay = QVBoxLayout(self)
        label = QLabel(help_text)
        label.setWordWrap(True)
        label.setStyleSheet("color:#57606a")
        lay.addWidget(label)
        row = QHBoxLayout()
        self.list = QListWidget()
        util.drag_select(self.list)
        self.list.addItems(items)
        row.addWidget(self.list, 1)
        col = QVBoxLayout()
        add = QPushButton("이름 추가…" if names else "폴더 추가…")
        rem = QPushButton("빼기")
        add.clicked.connect(self._add)
        rem.clicked.connect(self._remove)
        util.delete_key(self.list, self._remove)  # 1.1
        col.addWidget(add)
        col.addWidget(rem)
        col.addStretch(1)
        row.addLayout(col)
        lay.addLayout(row)

    def _add(self):
        if self.names:
            text, ok = QInputDialog.getText(self, "폴더 이름 추가", "건너뛸 폴더 이름 (예: node_modules)")
            value = text.strip() if ok else ""
        else:
            d = QFileDialog.getExistingDirectory(self, "폴더 고르기")
            value = os.path.normpath(d) if d else ""
        if value and value not in self.values():
            self.list.addItem(value)

    def _remove(self):
        for it in self.list.selectedItems():
            self.list.takeItem(self.list.row(it))

    def values(self) -> list[str]:
        return [self.list.item(i).text() for i in range(self.list.count())]


class FolderRoles(QWidget):
    """보호·원본·건너뛸 폴더를 한 목록에서: 폴더마다 '이 폴더는 …'을 고른다 (0.12.1 말 고침)."""

    # (키, 목록에 보이는 말, 추가 메뉴 말, 설명)
    ROLES = [
        ("protected", "손대지 않음", "손대지 않을 폴더 추가…",
         "검사도 안 하고, 지우거나 옮기지도 않아요. 백업처럼 소중한 폴더를 넣어 두세요."),
        ("preferred", "이쪽을 남김", "남길 쪽 폴더 추가…",
         "같은 파일이 여러 곳에 있으면 이 폴더에 있는 것을 남기고 다른 곳의 것을 지워요."),
        ("excluded", "검사 안 함", "검사 안 할 폴더 추가…",
         "볼 필요 없는 곳이라 검사하지 않아요. 윈도우·Program Files 같은 시스템 폴더가 기본으로 들어 있어요."),
    ]

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        help_lines = "<br>".join(f"<b>{label}</b>: {desc}" for _k, label, _m, desc in self.ROLES)
        h = QLabel(help_lines)
        h.setWordWrap(True)
        h.setTextFormat(Qt.TextFormat.RichText)
        h.setStyleSheet("color:#57606a")
        lay.addWidget(h)
        row = QHBoxLayout()
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["폴더", "이 폴더는"])
        self.tree.setRootIsDecorated(False)
        util.drag_select(self.tree)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.tree.header().resizeSection(1, 150)
        row.addWidget(self.tree, 1)
        col = QVBoxLayout()
        add = QPushButton("폴더 추가…")
        menu = QMenu(add)
        for key, _label, menu_text, _desc in self.ROLES:
            menu.addAction(menu_text, lambda k=key: self._add(k))
        add.setMenu(menu)
        rem = QPushButton("빼기")
        rem.clicked.connect(self._remove)
        util.delete_key(self.tree, self._remove)  # 1.1
        from bangju.ui import dnd

        dnd.install(self.tree,
                    lambda ps: (f"폴더 {len(dnd.dirs(ps))}개를 넣어요 "
                                "(놓은 뒤 손대지 않음·이쪽을 남김·검사 안 함 중에서 골라요)") if dnd.dirs(ps) else None,
                    self._dropped)
        col.addWidget(add)
        col.addWidget(rem)
        col.addStretch(1)
        row.addLayout(col)
        lay.addLayout(row, 1)
        for key, *_rest in self.ROLES:
            for path in getattr(settings, f"{key}_folders"):
                self._add_row(path, key)

    def _add_row(self, path: str, key: str):
        it = QTreeWidgetItem(self.tree, [path, ""])
        it.setToolTip(0, path)
        combo = QComboBox()
        for k, label, _m, desc in self.ROLES:
            combo.addItem(label, k)
            combo.setItemData(combo.count() - 1, desc, Qt.ItemDataRole.ToolTipRole)
        combo.setCurrentIndex([r[0] for r in self.ROLES].index(key))
        self.tree.setItemWidget(it, 1, combo)

    def _add(self, key: str):
        d = QFileDialog.getExistingDirectory(self, "폴더 고르기")
        if not d:
            return
        path = os.path.normpath(d)
        if (path, key) not in self.rows():
            self._add_row(path, key)

    def _dropped(self, paths: list[str]):
        from PySide6.QtGui import QCursor

        from bangju.ui import dnd

        ds = [os.path.normpath(p) for p in dnd.dirs(paths)]
        if not ds:
            return
        m = QMenu(self)
        m.setToolTipsVisible(True)
        name = dnd.short(ds[0]) if len(ds) == 1 else f"폴더 {len(ds)}개"
        t = m.addAction(f"‘{name}’ 폴더는…" if len(ds) == 1 else f"{name}는…")
        t.setEnabled(False)
        m.addSeparator()
        for key, label, _m, desc in self.ROLES:
            a = m.addAction(label, lambda k=key: [self._add_row(d, k) for d in ds if (d, k) not in self.rows()])
            a.setToolTip(desc)
        m.exec(QCursor.pos())

    def _remove(self):
        for it in self.tree.selectedItems():
            self.tree.takeTopLevelItem(self.tree.indexOfTopLevelItem(it))

    def rows(self) -> list[tuple[str, str]]:
        out = []
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            out.append((it.text(0), self.tree.itemWidget(it, 1).currentData()))
        return out

    def values(self, key: str) -> list[str]:
        seen: list[str] = []
        for path, k in self.rows():
            if k == key and path not in seen:
                seen.append(path)
        return seen


def _section(title: str) -> QLabel:
    t = QLabel(title)
    f = t.font()
    f.setBold(True)
    f.setPointSizeF(f.pointSizeF() * 1.08)
    t.setFont(f)
    t.setContentsMargins(0, 10, 0, 2)
    return t


def _row(label: str, widget: QWidget, note: str = "") -> QHBoxLayout:
    """'이름 [입력칸]  설명' 한 줄. 설명은 입력칸 오른쪽에 회색으로."""
    row = QHBoxLayout()
    name = QLabel(label)
    name.setFixedWidth(130)
    row.addWidget(name)
    if isinstance(widget, QSpinBox):
        widget.setFixedWidth(110)
    row.addWidget(widget)
    if note:
        n = _note(note)
        row.addSpacing(8)
        row.addWidget(n, 1)
    else:
        row.addStretch(1)
    return row


def _note(text: str) -> QLabel:
    n = QLabel(text)
    n.setWordWrap(True)
    n.setTextFormat(Qt.TextFormat.RichText)
    n.setStyleSheet("color:#57606a")
    return n


class SettingsDialog(QDialog):
    PAGES = [("general", "일반"), ("folders", "폴더"), ("watch", "다운로드 알림"),
             ("extra", "탐색기 연동"), ("ai", "AI 설명")]

    def __init__(self, settings: Settings, parent=None, start_tab: str = ""):
        super().__init__(parent)
        self.s = settings
        self._key_cleared = False
        self.restart_requested = False  # 설정을 가져온 뒤 다시 켜기
        self.setWindowTitle("설정")
        self.resize(860, 640)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 10)
        body = QHBoxLayout()
        body.setSpacing(0)
        outer.addLayout(body, 1)

        # 왼쪽 목록 (본 창의 왼쪽 메뉴와 같은 모양)
        from bangju.ui.nav import STYLE

        side = QWidget()
        side.setObjectName("navColumn")
        side.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        side.setStyleSheet(STYLE)
        side.setFixedWidth(150)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 10, 0, 0)
        self.nav = QListWidget()
        util.no_delete_key(self.nav, "설정 칸 이름")
        util.no_drag_select(self.nav, "설정 칸 이름")
        self.nav.setObjectName("navList")
        f = self.nav.font()
        f.setPointSizeF(f.pointSizeF() * 1.05)
        self.nav.setFont(f)
        sl.addWidget(self.nav)
        body.addWidget(side)
        self.stack = QStackedWidget()
        body.addWidget(self.stack, 1)

        pages = {
            "general": self._general_page(),
            "folders": self._folders_page(),
            "watch": self._watch_page(),
            "extra": self._extra_page(),
            "ai": self._ai_page(),
        }
        for key, name in self.PAGES:
            it = QListWidgetItem(name)
            it.setSizeHint(QSize(0, 32))
            self.nav.addItem(it)
            wrap = QWidget()
            wl = QVBoxLayout(wrap)
            wl.setContentsMargins(16, 12, 16, 0)
            title = QLabel(name)
            tf = title.font()
            tf.setBold(True)
            tf.setPointSizeF(tf.pointSizeF() * 1.3)
            title.setFont(tf)
            wl.addWidget(title)
            wl.addWidget(util.scrollable(pages[key]), 1)
            self.stack.addWidget(wrap)
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        keys = [k for k, _n in self.PAGES]
        self.nav.setCurrentRow(keys.index(start_tab) if start_tab in keys else 0)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("저장")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("취소")
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        brow = QHBoxLayout()
        brow.setContentsMargins(16, 0, 16, 0)
        brow.addWidget(buttons)
        outer.addLayout(brow)

    # ---------- 페이지 ----------
    def _general_page(self) -> QWidget:
        settings = self.s
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)

        lay.addWidget(_section("보관함"))
        self.retention = QSpinBox()
        self.retention.setRange(1, 3650)
        self.retention.setSuffix(" 일")
        self.retention.setValue(settings.retention_days)
        lay.addLayout(_row("보관함에 두는 기간", self.retention))
        self.auto_recycle = QCheckBox("기간이 지나면 자동으로 윈도우 휴지통으로 보내기")
        self.auto_recycle.setChecked(settings.auto_recycle)
        lay.addWidget(self.auto_recycle)
        # 1.1.7: 글이 길어 설정 창에 가로 스크롤이 생겼다 → 짧게, 자세한 것은 풍선 도움말로
        self.empty_reminder = QCheckBox("안 보낼 때: 기간 지난 파일이 있으면 알려 주기")
        self.empty_reminder.setToolTip("자동으로 휴지통으로 보내지 않을 때만 써요. "
                                       "다운로드 알림이 켜져 있을 때 일주일에 한 번까지 알려 줘요.")
        self.empty_reminder.setChecked(settings.empty_reminder)
        self.empty_reminder.setEnabled(not settings.auto_recycle)
        self.auto_recycle.toggled.connect(lambda on: self.empty_reminder.setEnabled(not on))
        lay.addWidget(self.empty_reminder)
        lay.addWidget(_note(
            "지운 파일은 바로 없어지지 않고 이 기간 동안 보관함(각 드라이브의 "
            f"{settings.quarantine_name} 폴더)에 있어요. 그동안 [기록]에서 되돌릴 수 있어요. "
            "휴지통으로 간 뒤에도 윈도우 휴지통에서 [복원]으로 꺼낼 수 있어요. "
            "휴지통이 없는 USB 메모리 등에 있는 파일은 보내지 않고 보관함에 그대로 둬요."))

        lay.addWidget(_section("검사"))
        self.recent = QSpinBox()
        self.recent.setRange(0, 365)
        self.recent.setSuffix(" 일 안")
        self.recent.setValue(settings.recent_days)
        lay.addLayout(_row("최근에 고친 파일", self.recent,
                           "이 기간 안에 고친 파일은 아직 쓰는 중일 수 있어서 중복 찾기에서 '주의'로 보여 줘요."))
        self.workers = QSpinBox()
        self.workers.setRange(1, 16)
        self.workers.setValue(settings.workers)
        lay.addLayout(_row("동시에 읽을 파일 수", self.workers, "SSD는 4 정도, 하드디스크는 1~2가 빨라요."))
        self.frames_gpu = QCheckBox("영상 장면을 뽑을 때 그래픽카드도 쓰기")
        self.frames_gpu.setToolTip("빨라져요. 그래픽카드로 안 되는 영상은 자동으로 CPU로 해요.")
        self.frames_gpu.setChecked(settings.frames_gpu)
        lay.addWidget(self.frames_gpu)
        lay.addWidget(_section("저장된 검사 정보 · 썸네일 · 임시 사본"))
        lay.addWidget(_note(
            "다시 검사할 때 빨라지도록 파일마다 계산해 둔 정보예요. 파일 내용이 아니라 '지문'(해시, 장면·소리를 줄인 64비트 값)만 "
            "저장해서 파일이 많아도 작아요. 같은 파일(크기·고친 날짜가 같으면)은 다음 검사에서 다시 읽지 않아요. "
            "검사가 끝날 때마다, 검사한 폴더 안에서 없어진 파일(지우거나 보관함으로 옮긴 파일)의 정보는 자동으로 지워요. "
            "썸네일은 60일 넘게 안 본 것을 자동으로 지워요. "
            "[파일 찾기]에서 압축 안 파일을 열 때 꺼낸 임시 사본은 방주를 닫을 때(열려 있으면 30분 뒤) 자동으로 지워요. "
            "꺼낸 뒤 고쳐 저장한 것은 남겨요."))
        self.cache_info = QLabel("")
        self.cache_info.setStyleSheet("color:#57606a")
        self.cache_info.setWordWrap(True)
        lay.addWidget(self.cache_info)
        btns = []
        for text, slot in (("없어진 파일 것만 지우기", self._prune_cache), ("검사 정보 모두 지우기", self._clear_cache),
                           ("썸네일 모두 지우기", self._clear_thumbs), ("임시 사본 지우기", self._clear_temp),
                           ("임시 사본 폴더 열기", self._open_temp)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            btns.append(b)
        lay.addWidget(util.flow(*btns))  # 1.1.7: 좁으면 다음 줄로
        self._show_cache_info()

        lay.addWidget(_section("설정 옮기기 (다른 PC에서 같은 설정 쓰기)"))
        lay.addWidget(_note(
            "검사할 폴더·손대지 않을 폴더·남길 폴더·검사 안 할 폴더, 중복 찾기 기준, 자동 분류 기준을 zip 파일 하나로 내보내요. "
            "다른 PC의 방주에서 [가져오기]로 넣으면 돼요.<br>"
            "AI API 키(이 PC에서만 풀 수 있게 암호화됨), 창 크기, 다운로드 알림 켜짐, 정리 기록은 넣지 않아요. "
            "가져오기 전의 설정은 '설정 백업' 폴더에 남겨 둬요."))
        row = QHBoxLayout()
        for text, slot in (("내보내기…", self._export), ("가져오기…", self._import),
                           ("설정 폴더 열기", lambda: util.open_path(str(app_data_dir())))):
            b = QPushButton(text)
            b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        return page

    def _folders_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(_note("검사할 폴더는 각 화면(중복 찾기·용량 보기 등)에서 고르고, "
                            "여기서는 <b>어디를 지키고 어디를 건너뛸지</b> 정해요. 탐색기에서 폴더를 아래 목록에 끌어다 놓아도 돼요."))
        self.folder_roles = FolderRoles(self.s)
        lay.addWidget(self.folder_roles, 3)
        lay.addWidget(_section("어디에 있든 건너뛸 폴더 이름"))
        lay.addWidget(_note("한 줄에 하나씩 적어요 (대소문자는 구별하지 않아요). 예: node_modules"))
        self.excluded_names = QPlainTextEdit("\n".join(self.s.excluded_names))
        self.excluded_names.setMinimumHeight(90)
        lay.addWidget(self.excluded_names, 1)
        return page

    def _ai_page(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        intro = QLabel(
            "오른쪽 패널의 [AI에게 묻기]로 파일·폴더·프로그램이 무엇인지 AI(Claude)에게 물어봐요.<br>"
            "<b>보내는 정보</b>: 이름·경로·크기·날짜·버전 같은 겉정보뿐이에요. <b>파일 내용은 보내지 않아요.</b><br>"
            "Claude API 키가 필요하고(Claude 개발자 콘솔에서 만들어요), 물어본 만큼 API 요금이 나와요. "
            "한 번 받은 답은 저장해 두고 같은 항목은 다시 묻지 않아요."
        )
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        form.addRow(intro)
        self.ai_on = QCheckBox("AI 설명 쓰기")
        self.ai_on.setChecked(self.s.ai_enabled)
        form.addRow(self.ai_on)
        krow = QHBoxLayout()
        self.ai_key = QLineEdit()
        self.ai_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.ai_key.setPlaceholderText("저장된 키가 있어요 (바꾸려면 새로 넣기)" if self.s.ai_key else "sk-ant-…")
        krow.addWidget(self.ai_key, 1)
        show = QPushButton("보기")
        show.setCheckable(True)
        show.toggled.connect(lambda on: self.ai_key.setEchoMode(
            QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password))
        krow.addWidget(show)
        clear_key = QPushButton("키 지우기")
        clear_key.clicked.connect(self._clear_key)
        krow.addWidget(clear_key)
        form.addRow("API 키", krow)
        self.ai_model = QComboBox()
        self.ai_model.setEditable(True)
        self.ai_model.addItems(ai.MODELS)
        self.ai_model.setCurrentText(self.s.ai_model or ai.DEFAULT_MODEL)
        form.addRow("모델", self.ai_model)
        form.addRow("", QLabel("<span style='color:#57606a'>haiku가 가장 싸고 빨라요. 설명 용도로는 충분해요.</span>"))
        brow = QHBoxLayout()
        test = QPushButton("연결 확인")
        test.clicked.connect(self._test_key)
        brow.addWidget(test)
        forget = QPushButton("저장한 AI 답 지우기")
        forget.clicked.connect(self._clear_answers)
        brow.addWidget(forget)
        brow.addStretch(1)
        form.addRow(brow)
        note = QLabel("<span style='color:#57606a'>키는 이 PC·이 윈도우 사용자만 풀 수 있게 암호화해서 저장해요. "
                      "다른 PC에서 쓰려면 그 PC에서 다시 넣어 주세요.</span>")
        note.setWordWrap(True)
        form.addRow(note)
        return page

    def _watch_page(self) -> QWidget:
        from bangju.ui import watch_app

        page = QWidget()
        lay = QVBoxLayout(page)
        intro = QLabel(
            "다운로드 폴더를 지켜보다가, <b>이미 있는 파일과 같은 파일을 또 받으면</b> 시계 옆 알림으로 알려 줘요. "
            "트레이 아이콘으로 작게 떠 있고(메모리 수십 MB), 파일은 자동으로 옮기지 않아요. "
            "알림을 눌러 지울 때만 보관함으로 옮겨요."
        )
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(intro)
        st = watchctl.load_state()
        self.watch_on = QCheckBox("다운로드 중복 알림 켜기")
        self.watch_on.setChecked(st["enabled"])
        lay.addWidget(self.watch_on)
        self.watch_auto = QCheckBox("윈도우를 켤 때 같이 켜기 (작업 관리자 → 시작 앱에서도 끌 수 있어요. "
                                    "PC 상태 알림도 같은 트레이라 같이 켜져요)")
        self.watch_auto.setChecked(st["autostart"])
        lay.addWidget(self.watch_auto)
        self.watch_similar = QCheckBox("비슷한 영상·이미지도 알리기 (중복 찾기에서 검사한 적 있는 파일하고만 비교, 95% 이상)")
        self.watch_similar.setChecked(self.s.watch_similar)
        lay.addWidget(self.watch_similar)
        row = QHBoxLayout()
        self.watch_folders = ListEditor(self.s.watch_folders,
                                        "지켜볼 폴더 (비워 두면 다운로드 폴더: " + ", ".join(watch_app.default_watch_folders()) + ")")
        self.watch_compare = ListEditor(self.s.watch_compare_folders,
                                        "비교할 폴더 (비워 두면 [중복 찾기]의 검사할 폴더). 지켜볼 폴더 자신도 늘 비교해요.")
        row.addWidget(self.watch_folders)
        row.addWidget(self.watch_compare)
        lay.addLayout(row, 1)
        srow = QHBoxLayout()
        self.watch_status = QLabel()
        self.watch_status.setWordWrap(True)
        self.watch_status.setStyleSheet("color:#57606a")
        srow.addWidget(self.watch_status, 1)
        b = QPushButton("상태 확인")
        b.clicked.connect(self._watch_refresh)
        srow.addWidget(b)
        lay.addLayout(srow)
        self._watch_refresh()
        return page

    def _extra_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.addWidget(_section("오른쪽 클릭 메뉴"))
        self.shell_menu = QCheckBox("탐색기 오른쪽 클릭 메뉴에 '방주' 넣기")
        self.shell_menu.setChecked(shellmenu.is_registered())
        lay.addWidget(self.shell_menu)
        help1 = QLabel(
            "폴더를 오른쪽 클릭하면 <b>이 폴더 풀기 · 하위 폴더 풀기 · 용량 보기 · 중복 찾기 · 빈 폴더·찌꺼기 찾기</b>가 "
            "생겨요. 폴더 여러 개를 골라서 '이 폴더 풀기'를 눌러도 돼요(한 번에 15개까지).<br>"
            "<b>파일</b>을 하나 또는 여러 개 골라 오른쪽 클릭하면 <b>이름 한꺼번에 바꾸기 · 파일 변환</b>이 있어요"
            "(고른 파일이 모두 한 목록에 들어가요).<br>"
            "윈도우 11에서는 오른쪽 클릭 → <b>더 많은 옵션 표시</b>(또는 Shift+F10) 안에 있어요.<br>"
            "이 윈도우 사용자 설정에만 넣고, 체크를 끄면 깨끗이 빼요.")
        help1.setWordWrap(True)
        help1.setTextFormat(Qt.TextFormat.RichText)
        help1.setStyleSheet("color:#57606a")
        lay.addWidget(help1)
        lay.addSpacing(8)
        w11 = QLabel(
            "<b>윈도우 11에서 '더 많은 옵션 표시'를 안 누르고 바로 보고 싶으면</b><br>"
            "윈도우 11의 새 메뉴에는 서명된 앱 패키지만 들어갈 수 있어서(Bitdefender·MEGA·반디집처럼), "
            "방주는 대신 <b>윈도우 11이 처음부터 예전(전체) 메뉴를 보여 주게</b> 바꾸는 파일을 만들어 드려요. "
            "다른 프로그램 메뉴도 예전 모양으로 보여요. Shift를 누른 채 오른쪽 클릭해도 예전 메뉴가 바로 떠요."
            + ("<br><span style='color:#1a7f37'>지금: 예전 메뉴로 바꿔 둔 상태예요.</span>"
               if shellmenu.classic_menu_on() else ""))
        w11.setWordWrap(True)
        w11.setTextFormat(Qt.TextFormat.RichText)
        w11.setStyleSheet("color:#57606a")
        lay.addWidget(w11)
        wrow = QHBoxLayout()
        b = QPushButton("예전 메뉴로 바꾸는 파일 만들기…")
        b.setToolTip("문서\\방주\\윈도우11 메뉴 폴더에 .reg 파일 두 개(바꾸기·되돌리기)와 설명을 만들고 그 폴더를 열어요.\n"
                     "파일을 두 번 누르면 윈도우가 확인한 뒤 넣어요. 방주가 레지스트리를 직접 고치지는 않아요.")
        b.clicked.connect(self._make_classic_menu_files)
        wrow.addWidget(b)
        wrow.addStretch(1)
        lay.addLayout(wrow)

        lay.addSpacing(10)
        lay.addWidget(_section("파일 찾기 (Everything)"))
        self.ev_auto = QCheckBox("[파일 찾기]를 열 때 Everything이 꺼져 있으면 조용히 켜기")
        self.ev_auto.setChecked(self.s.everything_auto)
        lay.addWidget(self.ev_auto)
        self.ev_stop = QCheckBox("방주가 켠 Everything은 방주를 닫을 때 같이 끄기")
        self.ev_stop.setChecked(self.s.everything_stop)
        lay.addWidget(self.ev_stop)
        lay.addWidget(_note(
            "Everything은 드라이브의 파일 목록(색인)을 늘 최신으로 들고 있는 프로그램이라, 켜져 있어야 바로 찾을 수 있어요. "
            "PC에 설치된 Everything을 창 없이 트레이로만 켜요. 사용자가 직접 켠 Everything은 끄지 않아요. "
            "트레이 아이콘도 안 보이게 하려면 Everything 트레이 아이콘을 오른쪽 클릭 → Options(옵션) → UI → "
            "'Show tray icon(트레이 아이콘 표시)'를 끄면 돼요.<br>"
            "<b>켤 때마다 확인 창(관리자 권한)이 뜨면:</b> Everything의 도구(Tools) → 옵션(Options) → 일반(General)에서 "
            "'Everything 서비스(Everything Service)'를 켜고 '관리자로 실행(Run as administrator)'을 끄세요. "
            "서비스를 깔 때 한 번만 묻고, 그 뒤로는 안 떠요."))
        row = QHBoxLayout()
        b = QPushButton("Everything 상태 확인")
        b.setToolTip("Everything 권한·서비스, 윈도우 확인 창(사용자 계정 컨트롤) 단계를 읽어서 보여 줘요. 아무것도 바꾸지 않아요.")
        b.clicked.connect(self._check_everything)
        row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        self.ev_report = QLabel("")
        self.ev_report.setWordWrap(True)
        self.ev_report.setTextFormat(Qt.TextFormat.RichText)
        self.ev_report.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.ev_report.setStyleSheet("background:#f6f8fa; border:1px solid #d0d7de; border-radius:4px; padding:8px")
        self.ev_report.setVisible(False)
        lay.addWidget(self.ev_report)
        lay.addStretch(1)
        return page

    def _check_everything(self):
        from html import escape

        from PySide6.QtGui import QGuiApplication

        from bangju.core import everything

        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            h = everything.health()
        finally:
            QGuiApplication.restoreOverrideCursor()
        ok_mark, bad_mark = "<span style='color:#1a7f37'>✔</span>", "<span style='color:#cf222e'>✘</span>"
        rows = []
        if not h["exe"]:
            rows.append(f"{bad_mark} Everything: 설치돼 있지 않아요")
        else:
            state = f"켜져 있음 ({escape(h['version'])})" if h["running"] else "꺼져 있음"
            if h["running"] and h["total"] > 0:
                state += f" · 파일 {h['total']:,}개"
            rows.append(f"Everything: {state}<br><span style='color:#57606a'>{escape(h['exe'])}</span>")
            if h["admin"] is None:
                rows.append("Everything 권한: 꺼져 있어서 못 봤어요 ([파일 찾기]를 한 번 연 뒤 다시 눌러 주세요)")
            else:
                rows.append(f"{bad_mark} Everything 권한: 관리자 권한으로 돌고 있어요" if h["admin"]
                            else f"{ok_mark} Everything 권한: 보통 권한")
            svc = {"running": f"{ok_mark} Everything 서비스: 돌고 있어요", "stopped": f"{bad_mark} Everything 서비스: 깔려 있지만 멈춰 있어요",
                   "none": f"{bad_mark} Everything 서비스: 없어요", "": "Everything 서비스: 알 수 없음"}
            rows.append(svc.get(h["service"], svc[""]))
        uac = h["uac"]
        mark = ok_mark if uac in ("default", "default_nodim", "always") else bad_mark if uac in ("never", "off") else ""
        rows.append(f"{mark} 윈도우 확인 창(사용자 계정 컨트롤): {everything.UAC_NAMES.get(uac, uac)}")
        fine, todo = everything.advice(h)
        if fine:
            tail = ("<p><b style='color:#1a7f37'>지금 설정이면 Everything을 켜고 끌 때 확인 창이 뜨지 않아요.</b></p>"
                    if h["running"] or h["service"] == "running" else "")
        else:
            tail = "<p><b>이렇게 하면 돼요</b> (위에서부터 차례로):</p><ol>" + \
                   "".join(f"<li>{escape(t)}</li>" for t in todo) + "</ol>"
        self.ev_report.setText("<br>".join(rows) + tail)
        self.ev_report.setVisible(True)
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QScrollArea

        w = self.ev_report.parentWidget()
        while w is not None and not isinstance(w, QScrollArea):
            w = w.parentWidget()
        if w is not None:  # 결과가 보이게 아래로
            QTimer.singleShot(0, self, lambda: w.ensureWidgetVisible(self.ev_report, 0, 0))

    def _make_classic_menu_files(self):
        from PySide6.QtCore import QStandardPaths

        docs = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation) \
            or os.path.expanduser("~/Documents")
        folder = os.path.join(docs, "방주", "윈도우11 메뉴")
        try:
            shellmenu.classic_menu_files(folder)
        except OSError as e:
            QMessageBox.warning(self, "윈도우 11 메뉴", f"파일을 만들지 못했어요 ({e}).")
            return
        util.open_path(folder)
        QMessageBox.information(
            self, "윈도우 11 메뉴",
            f"파일을 만들었어요:\n{folder}\n\n"
            f"1. '{shellmenu.CLASSIC_ON_NAME}' 파일을 두 번 누르고 [예]\n"
            "2. 작업 관리자 → 'Windows 탐색기' 오른쪽 클릭 → [다시 시작] (안 되면 PC 다시 시작)\n\n"
            f"되돌릴 때는 '{shellmenu.CLASSIC_OFF_NAME}' 파일을 같은 방법으로 써요.")

    def _export(self):
        from PySide6.QtCore import QStandardPaths

        start = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation) or ""
        path, _ = QFileDialog.getSaveFileName(self, "설정 내보내기", os.path.join(start, backup.default_name()),
                                              "zip 파일 (*.zip)")
        if not path:
            return
        try:
            put = backup.export_settings(path, self.s)
        except OSError as e:
            QMessageBox.warning(self, "설정 내보내기", f"저장하지 못했어요 ({e}).")
            return
        QMessageBox.information(self, "설정 내보내기",
                                f"{', '.join(put)}을(를) 저장했어요.\n{path}\n\n"
                                "다른 PC의 방주에서 [설정 → 일반 → 가져오기…]로 넣으세요.\n"
                                "(이 창에서 바꾼 뒤 아직 [저장]하지 않은 내용은 들어가지 않아요.)")

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, "설정 가져오기", "", "zip 파일 (*.zip)")
        if not path:
            return
        try:
            pkg = backup.read_package(path)
        except backup.BackupError as e:
            QMessageBox.warning(self, "설정 가져오기", str(e))
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("설정 가져오기")
        dl = QVBoxLayout(dlg)
        head = QLabel("이 파일의 설정으로 바꿀까요?\n" + pkg.describe())
        head.setWordWrap(True)
        dl.addWidget(head)
        use_settings = QCheckBox("설정 (검사할 폴더·손대지 않을 폴더·남길 폴더·검사 안 할 폴더, 중복 찾기 기준 등)")
        use_settings.setChecked(pkg.settings is not None)
        use_settings.setEnabled(pkg.settings is not None)
        use_rules = QCheckBox("자동 분류 기준")
        use_rules.setChecked(pkg.rules_text is not None)
        use_rules.setEnabled(pkg.rules_text is not None)
        dl.addWidget(use_settings)
        dl.addWidget(use_rules)
        note = QLabel("지금 설정은 '설정 백업' 폴더에 남겨 둬요. 이 PC의 AI 키와 창 크기는 그대로예요.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#57606a")
        dl.addWidget(note)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("가져오기")
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("취소")
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        dl.addWidget(bb)
        if not dlg.exec():
            return
        if not use_settings.isChecked() and not use_rules.isChecked():
            return
        try:
            res = backup.apply_package(pkg, self.s, use_settings.isChecked(), use_rules.isChecked())
        except OSError as e:
            QMessageBox.warning(self, "설정 가져오기", f"가져오지 못했어요 ({e}).")
            return
        from bangju.ui import watch_app

        if watch_app.is_running():
            watch_app.send_command("reload")
        msg = "가져왔어요."
        if res.missing_folders:
            msg += ("\n\n이 PC에 없는 폴더 (그 폴더는 건너뛰어요. 필요하면 고쳐 주세요):\n"
                    + "\n".join(f"• {p}" for p in res.missing_folders[:12])
                    + (f"\n… 외 {len(res.missing_folders) - 12}개" if len(res.missing_folders) > 12 else ""))
        msg += "\n\n모든 화면에 적용하려면 방주를 다시 켜야 해요. 지금 다시 켤까요?"
        ans = QMessageBox.question(self, "설정 가져오기", msg)
        self.restart_requested = ans == QMessageBox.StandardButton.Yes
        self.reject()  # 이 창에 보이던(가져오기 전) 값으로 다시 저장하지 않도록 [저장] 없이 닫는다

    def _watch_refresh(self):
        from bangju.ui import watch_app

        r = watch_app.send_command("status", 600)
        if r is None:
            self.watch_status.setText("지금은 꺼져 있어요.")
        else:
            mem = f" · 메모리 약 {r.get('memory_mb', 0):.0f} MB" if r.get("memory_mb") else ""
            self.watch_status.setText(
                f"켜져 있어요{' (잠깐 멈춤)' if r.get('paused') else ''} · 비교할 파일 {r.get('indexed', 0):,}개"
                f" · 알림 {r.get('recent', 0)}개{mem}" + (f" · {r['working']}" if r.get("working") else ""))

    def _apply_watch(self) -> str | None:
        from bangju.ui import watch_app

        s = self.s
        s.watch_folders = self.watch_folders.values()
        s.watch_compare_folders = self.watch_compare.values()
        s.watch_similar = self.watch_similar.isChecked()
        st = watchctl.save_state(enabled=self.watch_on.isChecked(), autostart=self.watch_auto.isChecked())
        running = watch_app.is_running()
        if watchctl.needed(st) and not running:
            watchctl.launch()
        elif running and not watchctl.needed(st):
            watch_app.send_command("quit")
        elif running:
            watch_app.send_command("download on" if st["enabled"] else "download off")
        return watchctl.apply_autostart(st)

    def _current_key(self) -> str:
        typed = self.ai_key.text().strip()
        if typed:
            return typed
        return "" if self._key_cleared else ai.unprotect(self.s.ai_key)

    def _clear_key(self):
        self._key_cleared = True
        self.ai_key.clear()
        self.ai_key.setPlaceholderText("sk-ant-…")

    def _test_key(self):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            err = ai.test_key(self._current_key(), self.ai_model.currentText().strip())
        finally:
            QApplication.restoreOverrideCursor()
        if err:
            QMessageBox.warning(self, "연결 확인", err)
        else:
            QMessageBox.information(self, "연결 확인", "키와 모델이 맞아요. AI 설명을 쓸 수 있어요.")

    def _clear_answers(self):
        c = ai.AnswerCache(str(app_data_dir() / "ai_cache.db"))
        c.clear()
        c.close()
        QMessageBox.information(self, "AI 설명", "저장해 둔 AI 답을 지웠어요.")

    def _show_cache_info(self):
        st = cachedb.stats(str(app_data_dir() / "cache.db"), str(app_data_dir() / "thumbs"))
        text = f"검사 정보: 파일 {st.files:,}개 · {fmt.size(st.db_bytes)}    썸네일: {st.thumbs:,}장 · {fmt.size(st.thumb_bytes)}"
        try:
            copies, size, edited = archive_view.temp_usage()
            text += f"    임시 사본: {copies:,}개 · {fmt.size(size)}" + (f" (고쳐서 남긴 것 {edited:,}개)" if edited else "")
        except OSError:
            pass
        self.cache_info.setText(text)

    def _prune_cache(self):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            n = cachedb.prune(str(app_data_dir() / "cache.db"))
        finally:
            QApplication.restoreOverrideCursor()
        self._show_cache_info()
        QMessageBox.information(self, "검사 정보", f"없어진 파일의 정보 {n:,}줄을 지웠어요." if n
                                else "없어진 파일의 정보가 없어요. 지울 게 없어요.")

    def _clear_cache(self):
        ans = QMessageBox.question(self, "검사 정보", "저장된 검사 정보를 모두 지울까요?\n"
                                   "파일은 건드리지 않아요. 다음 검사는 처음처럼 모든 파일을 읽어서 오래 걸려요.")
        if ans != QMessageBox.StandardButton.Yes:
            return
        cachedb.clear(str(app_data_dir() / "cache.db"))
        self._show_cache_info()
        QMessageBox.information(self, "검사 정보", "지웠어요. 다음 검사는 처음처럼 모든 파일을 읽어요.")

    def _clear_temp(self):
        """1.1.7: 압축에서 꺼내 열었던 임시 사본을 지금 지운다 (열려 있거나 고친 것은 남김)."""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            st = archive_view.clean_temp(min_age=0, leftover_age=600)
        finally:
            QApplication.restoreOverrideCursor()
        self._show_cache_info()
        lines = [f"임시 사본 {st.removed:,}개({fmt.size(st.removed_bytes)})를 지웠어요." if st.removed
                 else "지울 임시 사본이 없어요."]
        if st.busy:
            lines.append(f"다른 프로그램이 열고 있는 {st.busy:,}개는 남겼어요. 그 프로그램을 닫으면 다음에 지워요.")
        if st.edited:
            lines.append(f"꺼낸 뒤 고쳐 저장한 {st.edited:,}개는 남겼어요. [임시 사본 폴더 열기]로 볼 수 있어요.")
        QMessageBox.information(self, "임시 사본", "\n".join(lines))

    def _open_temp(self):
        root = archive_view.preview_root()
        os.makedirs(root, exist_ok=True)
        util.open_path(root)

    def _clear_thumbs(self):
        n, size = cachedb.prune_thumbs(str(app_data_dir() / "thumbs"), everything=True)
        self._show_cache_info()
        QMessageBox.information(self, "썸네일", f"썸네일 {n:,}장({fmt.size(size)})을 지웠어요. 볼 때 다시 만들어요.")

    def _save(self):
        s = self.s
        s.protected_folders = self.folder_roles.values("protected")
        s.preferred_folders = self.folder_roles.values("preferred")
        s.excluded_folders = self.folder_roles.values("excluded")
        names = []
        for line in self.excluded_names.toPlainText().splitlines():
            line = line.strip()
            if line and line.lower() not in {n.lower() for n in names}:
                names.append(line)
        s.excluded_names = names
        s.workers = self.workers.value()
        s.frames_gpu = self.frames_gpu.isChecked()
        s.retention_days = self.retention.value()
        s.auto_recycle = self.auto_recycle.isChecked()
        s.recent_days = self.recent.value()
        typed = self.ai_key.text().strip()
        if typed:
            s.ai_key = ai.protect(typed)
        elif self._key_cleared:
            s.ai_key = ""
        s.ai_model = self.ai_model.currentText().strip() or ai.DEFAULT_MODEL
        s.ai_enabled = self.ai_on.isChecked()
        if s.ai_enabled and not s.ai_key:
            QMessageBox.information(self, "AI 설명", "API 키를 넣어야 AI 설명을 쓸 수 있어요.")
        s.watch_folders = self.watch_folders.values()
        s.watch_compare_folders = self.watch_compare.values()
        s.watch_similar = self.watch_similar.isChecked()
        s.empty_reminder = self.empty_reminder.isChecked()
        s.everything_auto = self.ev_auto.isChecked()
        s.everything_stop = self.ev_stop.isChecked()
        s.save()  # 알림 프로그램이 새 설정을 읽도록 먼저 저장한다
        if self.shell_menu.isChecked() != shellmenu.is_registered():
            err = shellmenu.register() if self.shell_menu.isChecked() else shellmenu.unregister()
            if err:
                QMessageBox.warning(self, "탐색기 메뉴", err)
        err = self._apply_watch()
        if err:
            QMessageBox.warning(self, "다운로드 알림", err)
        else:
            from bangju.ui import watch_app

            if watch_app.is_running():
                watch_app.send_command("reload")
        self.accept()
