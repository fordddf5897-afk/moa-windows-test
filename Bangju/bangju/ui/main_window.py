"""메인 창."""

from __future__ import annotations

import os

from PySide6.QtCore import QByteArray, Qt, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QHBoxLayout, QMainWindow, QMessageBox, QStackedWidget, QWidget,
)

from bangju import APP_NAME, VERSION
from bangju.core import fmt, uninstall, watchctl, winfs
from bangju.core.explain import Knowledge
from bangju.settings import Settings
from bangju.ui import util
from bangju.ui.adaptive import ContentSplit
from bangju.ui.ai_box import AIService
from bangju.ui.dup_tab import DupTab
from bangju.ui.explain_panel import ExplainPanel
from bangju.ui.folders_tab import FoldersTab
from bangju.ui.photos_tab import PhotosTab
from bangju.ui.games_tab import GamePanel, GamesTab
from bangju.ui.convert_tab import ConvertTab
from bangju.ui.history_tab import HistoryTab
from bangju.ui.rename_tab import RenameTab
from bangju.ui.search_tab import SearchTab
from bangju.ui.nav import SideNav
from bangju.ui.programs_tab import ProgramPanel, ProgramsTab
from bangju.ui.rules_tab import RulesTab
from bangju.ui.settings_dialog import SettingsDialog
from bangju.ui.tasks_tab import TaskPanel, TasksTab
from bangju.ui.thumbs import ThumbnailService
from bangju.ui.usage_panel import UsagePanel
from bangju.ui.usage_tab import UsageTab
from bangju.ui.workers import open_journal


MIN_W = 440  # 1.1.2: 창 최소 폭 (모든 화면이 가로 스크롤 없이 들어가는 폭)
NAV_COMPACT_W = 700  # 1.1.2: 창이 이보다 좁으면 왼쪽 메뉴를 ☰ 버튼으로 접는다
PAGE_COMFORT = 460  # 1.1.2: 설명 패널을 오른쪽에 둘 때 가운데 화면에 남길 최소 폭


class MainWindow(QMainWindow):
    def __init__(self, initial_tab: str | None = None, reg=None, initial_action: tuple[str, str] | None = None):
        super().__init__()
        self.settings = Settings.load()
        self.kb = Knowledge.load()
        self.admin = uninstall.is_admin()
        self.setWindowTitle(f"{APP_NAME} {VERSION}" + (" (관리자)" if self.admin else ""))
        self.resize(1320, 800)
        self.setMinimumSize(MIN_W, 360)  # 1.1.2: 이보다 좁으면 화면이 잘려서 더 줄지 않게

        # 켜고 끄는 메뉴 (왼쪽 메뉴 아래에 체크 상자로 보인다)
        self.act_side = QAction("설명 패널", self)
        self.act_side.setCheckable(True)
        self.act_side.setChecked(self.settings.show_side)
        self.act_side.setToolTip("설명 패널을 보이거나 숨겨요. 경계선을 끌어서 크기를 바꿀 수 있어요.\n"
                                 "창이 넓으면 오른쪽, 좁으면 아래에 나와요.")
        self.act_side.toggled.connect(self._toggle_side)
        self.act_watch = QAction("다운로드 알림", self)
        self.act_watch.setCheckable(True)
        self.act_watch.setToolTip("다운로드 폴더에 이미 있는 파일을 또 받으면 알려 줘요 (트레이에 작게 떠 있어요).")
        self.act_watch.toggled.connect(self._toggle_watch)

        self.thumbs = ThumbnailService(self)
        self.ai = AIService(self.settings, self)
        self.ai.openSettings.connect(lambda: self._open_settings("ai"))
        self.usage = UsageTab(self.settings)
        self.dup = DupTab(self.settings, self.kb, self.thumbs)
        self.rules = RulesTab(self.settings)
        self.folders = FoldersTab(self.settings)
        self.photos = PhotosTab(self.settings)
        self.games = GamesTab(self.settings)
        self.programs = ProgramsTab(
            self.settings, reg=reg, ai=self.ai,
            games_provider=lambda: self.games.result.lib.games if self.games.result else [])
        self.history = HistoryTab(self.settings)
        self.search = SearchTab(self.settings)
        self.rename = RenameTab(self.settings)
        self.convert = ConvertTab(self.settings)
        self.task_panel = TaskPanel()
        self.tasks = TasksTab(self.settings, self.task_panel)
        self.monitor = None  # _setup_tasks에서 켠다
        self.search.send_to.connect(self._send_paths)
        # 왼쪽 메뉴: 하는 일별로 묶는다. 페이지 내용은 스크롤 영역에 넣는다 (창을 작게 줄여도 잘리지 않게)
        menu = [
            ("살펴보기", [
                (self.usage, "용량 보기", "드라이브·폴더별로 무엇이 용량을 차지하는지 봐요"),
                (self.search, "파일 찾기", "Everything으로 드라이브 전체에서 이름으로 바로 찾아요"),
            ]),
            ("치우기", [
                (self.dup, "중복 찾기", "같은 파일과 비슷한 영상·이미지·소리를 찾아요"),
                (self.folders, "폴더 다듬기", "하위 폴더 풀기 · 찌꺼기와 깨진 파일 찾기 · 폴더 지우기"),
                (self.photos, "사진 고르기", "비슷한 사진·실패 사진·여행별·AI 그림 (NAI·SD·ComfyUI)"),
                (self.rules, "자동 분류", "다운로드 폴더 같은 곳의 파일을 종류·날짜별 폴더로 나눠요 (하루 한 번 자동)"),
            ]),
            ("바꾸기", [
                (self.rename, "이름 바꾸기", "여러 파일 이름을 한꺼번에 바꿔요 (번호·날짜·글자 바꾸기)"),
                (self.convert, "파일 변환", "사진·영상·소리의 형식·크기·오디오 트랙을 바꾸고, 원본과 비교해요"),
            ]),
            ("프로그램·게임", [
                (self.tasks, "작업 관리", "실행 중인 프로그램·시작할 때 켜지는 프로그램·메모리 상태를 보고, 위험하면 알려 줘요"),
                (self.programs, "프로그램 지우기", "프로그램을 지우고 남은 찌꺼기까지 치워요"),
                (self.games, "게임 관리", "게임·세이브 백업·압축 원본 관리"),
            ]),
            ("되돌리기", [(self.history, "기록", "지운 파일 되돌리기, 휴지통으로 보내기, 영구 삭제")]),
        ]
        self.tabs = SideNav(APP_NAME)
        self.pages: list[QWidget] = []
        for section, items in menu:
            self.tabs.add_section(section)
            for page, name, tip in items:
                util.fluid_labels(page)  # 1.1.1: 길게 바뀌는 글이 화면 폭을 넓히지 않게
                self.tabs.add_page(util.scrollable(page), name, tip)
                self.pages.append(page)
        self.tabs.add_button("⚙  설정", self._open_settings, "손대지 않을 폴더, 보관함 기간, 다운로드 알림 등을 정해요")
        self.tabs.add_toggle(self.act_side, "설명 패널")
        self.tabs.add_toggle(self.act_watch, "다운로드 알림")
        self.tabs.add_theme_buttons(self.settings.theme, self._set_theme)
        self.tabs.add_button("ⓘ  정보", self._about)

        # 오른쪽: 탭마다 다른 패널
        self.panel = ExplainPanel(self.settings.quarantine_name, self.thumbs)
        self.usage_panel = UsagePanel(self.thumbs, self.kb, settings=self.settings)
        self.game_panel = GamePanel()
        self.program_panel = ProgramPanel()
        for p in (self.panel, self.usage_panel, self.game_panel, self.program_panel, self.task_panel):
            p.ai.set_service(self.ai)
        # 1.1.3: 패널 안 경계선(본문 / 버튼·AI) 위치 기억
        for p, key in ((self.panel, "explain_panel"), (self.game_panel, "game_panel"),
                       (self.program_panel, "program_panel"), (self.task_panel, "task_panel")):
            util.remember_split(p.split, self.settings, key)
        self.side = QStackedWidget()
        for w in (self.panel, self.usage_panel, self.game_panel, self.program_panel, self.task_panel):
            self.side.addWidget(w)
        # 1.1.2: 창이 넓으면 패널을 오른쪽, 좁으면 아래, 아주 작으면 잠깐 숨긴다 (가운데 화면과 겹치지 않게).
        # 창 크기를 바꾸면 가운데 내용만 늘고 줄며, 패널은 사용자가 정한 크기 그대로.
        self.split = ContentSplit(self.tabs.content, self.side, self._page_need)
        sizes = self.settings.splitter_sizes or []
        self.split.remember(side_w=sizes[1] if len(sizes) > 1 and sizes[1] > 0 else 420,
                            side_h=self.settings.side_height or 250)
        self.split.splitterMoved.connect(lambda *_: self._remember_split())
        central = QWidget()
        row = QHBoxLayout(central)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self.tabs)
        row.addWidget(self.split, 1)
        self.split.setContentsMargins(4, 0, 6, 0)
        self.setCentralWidget(central)

        self.dup.fileSelected.connect(self.panel.show_file)
        self.dup.selectionCleared.connect(self.panel.show_empty)
        self.dup.moved.connect(self.history.refresh)
        self.rules.moved.connect(self.history.refresh)
        self.folders.moved.connect(self.history.refresh)
        self.photos.moved.connect(self.history.refresh)
        self.usage.findPhotos.connect(lambda p: self.open_action("photos", p))
        self.usage.unwrapIn.connect(lambda p: self.open_action("unwrap-in", p))
        self.usage.findJunk.connect(lambda p: self.open_action("junk", p))
        self.games.moved.connect(self.history.refresh)
        self.usage.dirSelected.connect(self.usage_panel.show_dir)
        self.usage.fileSelected.connect(self.usage_panel.show_file)
        self.usage.cleared.connect(self.usage_panel.show_empty)
        self.usage.findDuplicates.connect(self._find_duplicates_in)
        self.usage_panel.findDuplicates.connect(self._find_duplicates_in)
        self.usage_panel.holdRequested.connect(self.usage.hold)  # 1.11.0
        self.usage.moved.connect(self.history.refresh)
        self.games.gameSelected.connect(self.game_panel.show_game)
        self.games.archiveSelected.connect(self.game_panel.show_archive)
        self.games.pairSelected.connect(self.game_panel.show_pair)
        self.games.cleared.connect(self.game_panel.show_empty)
        self.game_panel.deleteGame.connect(self.games.delete_game)
        self.game_panel.backupGame.connect(self.games.backup_game)
        self.game_panel.archiveGame.connect(self.games.archive_game)  # 1.5.0
        self.game_panel.infoAction.connect(self.games.info_action)  # 1.6.0
        self.games.uninstallRequested.connect(self._uninstall_game)
        self.games.tracesRequested.connect(self._find_traces)  # 1.7.0
        self.programs.programSelected.connect(self.program_panel.show_program)
        self.programs.orphanSelected.connect(self.program_panel.show_orphan)
        self.programs.cleared.connect(self.program_panel.show_empty)
        self.programs.moved.connect(self.history.refresh)
        self.programs.relaunchAdmin.connect(self._relaunch_admin)
        self.program_panel.uninstallOne.connect(lambda p: self.programs.uninstall([p]))
        self.tabs.currentChanged.connect(self._on_tab)
        self.tabs.set_open(self.settings.nav_open, notify=False)
        self.tabs.openChanged.connect(self._remember_nav)
        self._setup_busy_badges()
        self.statusBar().showMessage(
            f"지운 파일은 바로 없어지지 않고 보관함에 {self.settings.retention_days}일 동안 있어요. "
            "그동안 [기록] 탭에서 되돌릴 수 있어요.")

        self._sync_watch(start=True)
        self._incoming: dict[str, list[str]] = {}
        self._incoming_timer = QTimer(self)
        self._incoming_timer.setSingleShot(True)
        self._incoming_timer.setInterval(350)
        self._incoming_timer.timeout.connect(self._flush_incoming)
        self._setup_drops()
        self._setup_tasks()
        self._start_server()
        if self.settings.window_geometry:
            self.restoreGeometry(QByteArray.fromHex(self.settings.window_geometry.encode("ascii")))
        self._was_big = False
        last = self.settings.last_tab if 0 <= self.settings.last_tab < self.tabs.count() else 0
        if self.settings.last_page in self.page_names:  # 0.13: 메뉴가 늘어도 같은 화면으로
            last = self.pages.index(self.page_names[self.settings.last_page])
        elif not self.settings.last_page and last >= self.pages.index(self.tasks):
            last += 1  # 0.12 이하에서 저장한 번호: [작업 관리]가 끼어든 만큼 밀기
        if initial_tab in self.page_names:
            last = self.pages.index(self.page_names[initial_tab])
        self.tabs.setCurrentIndex(last)
        self._on_tab(last)
        if self.usage.db:  # 저장된 결과가 있으면 오른쪽 패널도 채운다
            item = self.usage.tree.currentItem()
            if item:
                self.usage._on_current(item, None)
        if initial_action:
            QTimer.singleShot(200, self, lambda a=initial_action: self.open_action(*a))
        QTimer.singleShot(1500, self, self._startup_checks)

    def _startup_checks(self):
        """켤 때 한 번: 탐색기 메뉴 경로 맞추기, 멈춘 자동 정리 알려 주기, 보관 기간 지난 보관함 파일을 휴지통으로."""
        from bangju.core import autorun, shellmenu

        shellmenu.refresh_if_registered()  # 앱 폴더를 옮겼으면 메뉴가 가리키는 경로도 고친다
        notes = []
        if os.name == "nt":
            from bangju.core import schedule

            try:
                if schedule.refresh_if_moved(self.settings.rules_auto_time or "12:00"):
                    notes.append("방주 폴더가 옮겨져서 자동 분류를 새 위치로 다시 등록했어요")
            except Exception:  # noqa: BLE001 - 알림일 뿐
                pass
        last = autorun.last_result()
        if last and last.get("held"):
            notes.append(f"자동 분류가 멈춰 있어요: 옮길 파일이 {last.get('planned', 0):,}개예요. "
                         "[자동 분류]에서 미리보기로 확인해 주세요")
        days = self.settings.retention_days
        if self.settings.auto_recycle:
            # 보관함에 보관 기간이 지난 파일은 윈도우 휴지통으로 (영구 삭제는 아님)
            from bangju.core import autorecycle

            r = autorecycle.run_with_settings(self.settings)
            if r:
                text = r.summary(days)
                if text:
                    notes.append(text)
                if r.ok or r.failed:
                    self.history.refresh()
        else:
            try:
                j = open_journal(self.settings)
                try:
                    n, size = j.old_held(days)
                finally:
                    j.close()
                if n:
                    notes.append(f"보관함에 {days}일 넘게 있는 작업이 {n}개({fmt.size(size)}) 있어요. "
                                 "[기록] 탭에서 휴지통으로 보낼 수 있어요")
            except Exception:  # noqa: BLE001 - 알림일 뿐이라 실패해도 넘어간다
                pass
        if notes:
            self.statusBar().showMessage(" · ".join(notes), 30000)

    # ---------- 탭·패널 ----------
    def current_page(self) -> QWidget:
        return self.pages[self.tabs.currentIndex()]

    def show_page(self, page: QWidget):
        self.tabs.setCurrentIndex(self.pages.index(page))

    def _side_for(self, page) -> QWidget | None:
        return {id(self.usage): self.usage_panel, id(self.dup): self.panel, id(self.games): self.game_panel,
                id(self.programs): self.program_panel, id(self.tasks): self.task_panel}.get(id(page))

    def _page_need(self) -> int:
        """지금 화면을 가로 스크롤 없이 보려면 가운데 칸이 이만큼 넓어야 한다 (1.1.2)."""
        try:
            page = self.current_page()
        except (IndexError, AttributeError):
            return PAGE_COMFORT
        return max(PAGE_COMFORT, page.minimumSizeHint().width() + 28)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        # 1.1.2: 창이 좁으면 왼쪽 메뉴를 접고 ☰ 버튼으로 연다. 1.1.3: 넓어져도 저절로 열지 않는다
        self.tabs.set_compact(self.width() < NAV_COMPACT_W)

    def _remember_nav(self, on: bool):
        if self.settings.nav_open != on:
            self.settings.nav_open = on
            self.settings.save()

    # ---------- 오래 걸리는 일 표시 (1.1.3) ----------
    def _setup_busy_badges(self):
        """검사·변환 같은 일은 다른 화면으로 가도 계속된다. 메뉴 이름 뒤에 ⏳(하는 중)·✓ 끝남(아직 안 본 결과)."""
        self._busy_state: dict[int, str] = {}
        self._busy_timer = QTimer(self)
        self._busy_timer.setInterval(700)
        self._busy_timer.timeout.connect(self._update_busy_badges)
        self._busy_timer.start()

    def _update_busy_badges(self):
        cur = self.tabs.currentIndex()
        for i, page in enumerate(self.pages):
            if page is self.tasks or not hasattr(page, "is_busy"):
                continue
            try:
                busy = bool(page.is_busy())
            except Exception:  # noqa: BLE001
                continue
            prev = self._busy_state.get(i, "")
            if busy:
                state = "busy"
            elif prev in ("busy", "done") and i != cur:
                state = "done"
            else:
                state = ""
            if state == prev:
                continue
            self._busy_state[i] = state
            if state == "busy":
                self.tabs.set_badge(i, "⏳", "하는 중이에요. 다른 화면을 봐도 계속돼요.")
            elif state == "done":
                self.tabs.set_badge(i, "✓", "끝났어요. 눌러서 결과를 보세요.")
                self.statusBar().showMessage(f"[{self.tabs.tabText(i)}] 끝났어요.", 15000)
            else:
                self.tabs.set_badge(i, "", "")
        states = set(self._busy_state.values())
        self.tabs.set_menu_mark("⏳" if "busy" in states else "✓" if "done" in states else "")

    def _on_tab(self, index: int):
        page = self.pages[index]
        side = self._side_for(page)
        if side is not None:
            self.side.setCurrentWidget(side)
        # 설명 패널은 패널이 있는 화면에서만 (자동 분류·기록 등은 넓게 쓰도록)
        self.split.set_wanted(side is not None and self.act_side.isChecked())
        if page is self.history:
            self.history.refresh()
        if page is self.rules:
            self.rules.refresh_auto_status()
        if page is self.programs:
            self.programs.ensure_loaded()
        if page is self.search:
            self.search.ensure_engine()
        if self.monitor is not None:
            self.monitor.set_fast(page is self.tasks)
        if page is self.tasks and self.tasks.ok:
            self.tasks._fill(force=True)
            if not self.tasks.entries:
                QTimer.singleShot(0, self, self.tasks.load_startup)
        name = next((k for k, v in self.page_names.items() if v is page), "")
        if self.settings.last_tab != index or self.settings.last_page != name:
            self.settings.last_tab = index
            self.settings.last_page = name
            self.settings.save()

    def _toggle_side(self, on: bool):
        self.settings.show_side = on
        self.settings.save()
        self._on_tab(self.tabs.currentIndex())

    def _remember_split(self):
        # 1.1.2: 오른쪽일 때의 폭과 아래일 때의 높이를 따로 기억한다
        self.settings.splitter_sizes = [0, self.split.side_w]
        self.settings.side_height = self.split.side_h

    def _find_duplicates_in(self, path: str):
        if self.dup.is_busy():
            QMessageBox.information(self, "중복 찾기", "중복 찾기가 아직 진행 중이에요. 끝난 뒤에 다시 눌러 주세요.")
            return
        self.show_page(self.dup)
        self.dup.scan_folder(path)

    def _set_theme(self, mode: str):
        """왼쪽 아래 작은 그림 버튼: 화면 밝기를 바꾼다.

        0.13.2: 버튼 표시는 바로 바꾸고, 실제 바꾸기는 0.15초 모았다가 마지막 것만 한다(빨리 여러 번 눌러도 한 번만 일함).
        """
        from PySide6.QtCore import QTimer

        self.settings.theme = mode
        self._theme_want = mode
        self.tabs.refresh_theme_icons(mode)
        if getattr(self, "_theme_timer", None) is None:
            self._theme_timer = QTimer(self)
            self._theme_timer.setSingleShot(True)
            self._theme_timer.setInterval(150)
            self._theme_timer.timeout.connect(self._apply_theme_now)
        self._theme_timer.start()

    def _apply_theme_now(self):
        import time

        from PySide6.QtCore import QTimer

        from bangju.ui import theme

        mode = self._theme_want
        t0 = time.perf_counter()
        self.settings.save()
        theme.apply(mode)
        self.tabs.refresh_theme_icons(mode)

        def done():  # 다시 그리기까지 끝난 뒤 걸린 시간을 보여 준다 (느리면 숫자로 알려 달라고)
            total = time.perf_counter() - t0
            tm = theme.last_timing
            self.statusBar().showMessage(
                f"화면 밝기: {theme.MODE_NAMES.get(mode, mode)} · {total:.2f}초 "
                f"(윈도우 모양 {tm.get('qt', 0):.2f} · 색 {tm.get('colors', 0):.2f} · 그리기 {max(0.0, total - tm.get('total', 0)):.2f})",
                6000)

        QTimer.singleShot(0, self, done)

    def _open_settings(self, start_tab: str = ""):
        dlg = SettingsDialog(self.settings, self, start_tab=start_tab)
        if dlg.exec():
            self.statusBar().showMessage("설정을 저장했어요. 다음 검사부터 적용돼요.", 5000)
            self.history.refresh()  # 보관 기간·휴지통으로 보내기 설정이 [기록] 탭 안내에 바로 보이게
        self._sync_watch()
        if dlg.restart_requested:
            QTimer.singleShot(100, self, self.restart_app)

    def restart_app(self):
        """설정을 가져온 뒤: 창을 닫고 새로 켠다."""
        import subprocess

        from bangju.core import shellmenu
        from bangju.paths import app_dir

        if self.is_busy():
            QMessageBox.information(self, APP_NAME, "진행 중인 작업이 끝난 뒤에 직접 닫았다가 다시 켜 주세요.")
            return
        self._save_window()
        self.server.close()  # 새로 켜지는 창이 이 이름을 이어받는다
        current = next((k for k, v in self.page_names.items() if v is self.current_page()), "")
        try:
            subprocess.Popen(shellmenu.app_command() + (["--tab", current] if current else []),
                             cwd=str(app_dir()), close_fds=True)
        except OSError as e:
            self._start_server()
            QMessageBox.warning(self, APP_NAME, f"다시 켜지 못했어요 ({e}). 직접 닫았다가 켜 주세요.")
            return
        self.close()

    # ---------- 한 번만 띄우기 ----------
    @property
    def page_names(self) -> dict:
        return {"usage": self.usage, "dup": self.dup, "rules": self.rules, "folders": self.folders,
                "photos": self.photos, "games": self.games, "programs": self.programs, "history": self.history,
                "search": self.search, "rename": self.rename, "convert": self.convert, "tasks": self.tasks}

    def _start_server(self, tries: int = 0):
        """1.3.0: 파이프(계산대)는 창 밖의 engine.counter 가 맡는다. 창은 거기에 붙기만 한다.
        (관리자 권한으로 다시 열 때 이전 창이 닫히기를 기다리는 것도 계산대가 0.5초마다 10번까지 해 본다)"""
        from bangju.engine import counter

        c = counter.instance()
        c.attach_window(self)
        self.server = c  # 예전 이름 그대로 (다시 켜기·관리자 권한: self.server.close())
        c.start(tries)

    def handle_legacy(self, cmd: str, rest: str) -> dict:
        """옛 한 줄 명령 (ping·show·settings·open). 1.2까지 본 창이 파이프에서 직접 받던 것과 같은 일·같은 답.
        1.3.0부터 줄을 읽고 답을 쓰는 것은 계산대(engine.counter)가 한다."""
        if cmd == "show":
            if rest in self.page_names:
                self.show_page(self.page_names[rest])
            self.bring_to_front()
        elif cmd == "settings":
            self.bring_to_front()
            # 답을 먼저 보내고 연다 (설정 창은 닫을 때까지 기다리므로)
            QTimer.singleShot(50, self, lambda t=rest: self._open_settings(t))
        elif cmd == "open":
            # 탐색기 오른쪽 클릭 메뉴: 'open <할 일> <경로>' (경로에 빈칸이 있어도 된다)
            action, _, path = rest.partition(" ")
            self.bring_to_front()
            QTimer.singleShot(50, self, lambda a=action, p=path.strip(): self.open_action(a, p))
        current = next((k for k, v in self.page_names.items() if v is self.current_page()), "")
        return {"ok": True, "tab": current}

    def _flush_incoming(self):
        pending, self._incoming = self._incoming, {}
        for where, paths in pending.items():
            self._send_paths(where, paths)

    def _send_paths(self, where: str, paths: list[str]):
        """[파일 찾기]에서 고른 파일을 [이름 바꾸기]·[파일 변환]으로 넘긴다."""
        page = self.rename if where == "rename" else self.convert
        n = page.add_paths(paths)
        self.show_page(page)
        self.statusBar().showMessage(f"{n:,}개를 넣었어요." if n else "새로 넣은 파일이 없어요 (이미 있거나 바꿀 수 없는 파일).", 6000)

    def open_action(self, action: str, path: str):
        """폴더 하나로 할 일을 바로 연다 (탐색기 오른쪽 클릭 메뉴, 용량 보기 오른쪽 클릭)."""
        path = os.path.normpath(path) if path else ""
        if action in ("rename", "convert"):  # 파일도 받는다
            # 탐색기에서 여러 개를 골라 누르면 파일마다 하나씩 온다: 잠깐 모았다가 한 번에 넣는다
            if path and os.path.exists(path):
                self._incoming.setdefault(action, []).append(path)
                self._incoming_timer.start()
            return
        if action == "rename-in":  # 탐색기 메뉴 '이 폴더 파일 이름 한꺼번에 바꾸기'
            if path and os.path.isdir(path):
                self._send_paths("rename", [path + os.sep + "*"])
            return
        if action == "search":
            self.show_page(self.search)
            self.search.focus_box()
            return
        if not path or not os.path.isdir(path):
            QMessageBox.information(self, APP_NAME, f"폴더를 찾을 수 없어요:\n{path}")
            return
        if action == "unwrap":  # 이 폴더 풀기: 바깥 폴더를 불러오고 이 폴더만 체크
            parent = os.path.dirname(path.rstrip("\\/"))
            if not parent or winfs.norm(parent) == winfs.norm(path):
                QMessageBox.information(self, "하위 폴더 풀기", "드라이브 자체는 풀 수 없어요.")
                return
            self.show_page(self.folders)
            self.folders.open_unwrap(parent, [path])
        elif action == "unwrap-in":  # 여기 있는 하위 폴더 풀기
            self.show_page(self.folders)
            self.folders.open_unwrap(path)
        elif action == "junk":
            self.show_page(self.folders)
            self.folders.open_junk(path)
        elif action == "usage":
            self.show_page(self.usage)
            self.usage.open_root(path)
        elif action == "dup":
            self._find_duplicates_in(path)
        elif action == "photos":
            self.show_page(self.photos)
            self.photos.open(path)

    def bring_to_front(self):
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

    # ---------- 다운로드 알림 ----------
    def _sync_watch(self, start: bool = False):
        """watch.json에 맞게 버튼 표시를 맞추고, 켜져 있어야 하는데 꺼져 있으면 다시 켠다."""
        from bangju.ui import watch_app

        st = watchctl.load_state()
        if start and watchctl.needed(st):
            r = watch_app.send_command("status", 500)
            if r is None:
                watchctl.launch()
            elif r.get("version") and r.get("version") != VERSION:
                # 새 버전으로 덮어쓴 뒤 처음 켰을 때: 옛 버전으로 떠 있는 알림을 새로 켠다
                watch_app.send_command("quit", 500)
                QTimer.singleShot(1500, self, self._relaunch_watch)
        if start and os.name == "nt":
            watchctl.apply_autostart(st)  # 앱 폴더를 옮겼으면 등록된 경로도 고친다
        self.act_watch.blockSignals(True)
        self.act_watch.setChecked(st["enabled"])
        self.act_watch.blockSignals(False)
        if self.tasks.ok:
            self.tasks.chk_health.blockSignals(True)
            self.tasks.chk_health.setChecked(st["health"])
            self.tasks.chk_health.blockSignals(False)

    def _relaunch_watch(self, tries: int = 0):
        """옛 알림이 완전히 꺼진 뒤에 새로 켠다 (꺼지는 중에 켜면 새 것이 옛 것을 보고 그냥 끝나 버린다)."""
        from bangju.ui import watch_app

        if watch_app.is_running():
            if tries < 10:
                QTimer.singleShot(1000, self, lambda: self._relaunch_watch(tries + 1))
            return
        watchctl.launch()

    # ---------- 작업 관리 (0.13) ----------
    def _setup_tasks(self):
        from bangju.core import tasks

        self._alert_keys: set[str] = set()
        if not self.tasks.ok or not tasks.available():
            return
        from bangju.ui.monitor import MonitorThread

        self.tasks.adminRequested.connect(self._relaunch_admin)
        self.tasks.openPage.connect(lambda name: name in self.page_names and self.show_page(self.page_names[name]))
        self.tasks.healthToggled.connect(self._toggle_health)
        self.monitor = MonitorThread(self)
        self.monitor.sampled.connect(self._on_health)
        self.tasks.refreshRequested.connect(self.monitor.poke)
        self.monitor.start(MonitorThread.Priority.LowPriority)
        from PySide6.QtWidgets import QApplication

        QApplication.instance().aboutToQuit.connect(self.monitor.stop)  # 창을 거치지 않고 끝날 때도 멈춘다
        self._sync_watch()

    def _on_health(self, snap, alerts):
        self.tasks.set_snapshot(snap, alerts)
        i = self.pages.index(self.tasks)
        if alerts:
            danger = any(a.level == "danger" for a in alerts)
            self.tabs.set_badge(i, f"⚠ {len(alerts)}", "\n".join(a.title for a in alerts[:5]))
            from bangju.core import health

            muted = set(self.settings.health_muted)
            new = [a for a in alerts if a.key not in self._alert_keys and health.kind(a.key) not in muted]
            if new and self.current_page() is not self.tasks:
                self.statusBar().showMessage(f"⚠ {new[0].title} — 왼쪽 [작업 관리]에서 확인해 주세요.",
                                             20000 if danger else 10000)
        else:
            self.tabs.set_badge(i, "", "")
        self._alert_keys = {a.key for a in alerts}

    def _toggle_health(self, on: bool):
        from bangju.ui import watch_app

        st = watchctl.save_state(health=on)
        running = watch_app.is_running()
        if on:
            if running:
                watch_app.send_command("health on")
            elif not watchctl.launch():
                QMessageBox.warning(self, "PC 상태 알림", "트레이 알림 프로그램을 켜지 못했어요.")
            self.statusBar().showMessage("PC 상태 알림을 켰어요. 방주를 닫아도 트레이('방' 아이콘)에서 "
                                         "위험할 때 알려 줘요.", 8000)
        else:
            if running:
                watch_app.send_command("health off" if st["enabled"] else "quit")
            self.statusBar().showMessage("PC 상태 알림을 껐어요.", 5000)
        err = watchctl.apply_autostart(st)
        if err:
            QMessageBox.warning(self, "PC 상태 알림", err)

    def _toggle_watch(self, on: bool):
        from bangju.ui import watch_app

        st = watchctl.save_state(enabled=on)
        running = watch_app.is_running()
        if on:
            if running:
                watch_app.send_command("download on")
            elif not watchctl.launch():
                QMessageBox.warning(self, "다운로드 알림", "알림 프로그램을 켜지 못했어요.")
            self.statusBar().showMessage("다운로드 알림을 켰어요. 시계 옆 트레이에 '방' 아이콘이 생겨요. "
                                         "자세한 설정은 [설정 → 다운로드 알림]에서 해요.", 8000)
        else:
            watch_app.send_command("download off" if st["health"] else "quit")
            self.statusBar().showMessage("다운로드 알림을 껐어요.", 5000)
        err = watchctl.apply_autostart(st)
        if err:
            QMessageBox.warning(self, "다운로드 알림", err)

    def changeEvent(self, event):
        # 트레이 메뉴로 끈 경우 등: 창으로 돌아오면 버튼 표시를 맞춘다
        from PySide6.QtCore import QEvent

        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self._sync_watch()
        if event.type() == QEvent.Type.WindowStateChange:
            # 1.1.4: 창을 최대화하면 왼쪽 메뉴를 연다 (끌어서 늘릴 때는 저절로 열지 않음 — 1.1.3)
            big = bool(self.windowState() & (Qt.WindowState.WindowMaximized | Qt.WindowState.WindowFullScreen))
            if big and not getattr(self, "_was_big", False):
                QTimer.singleShot(0, self, self._open_nav_if_room)
            self._was_big = big
        super().changeEvent(event)

    def _open_nav_if_room(self):
        if self.width() >= NAV_COMPACT_W:
            self.tabs.set_compact(False)
            if not self.tabs.open:
                self.tabs.set_open(True)

    # ---------- 끌어다 놓기 ----------
    def _drop_routes(self) -> dict:
        """화면마다: (받을지 → 안내 글 | None, 놓았을 때)."""
        from bangju.core import convert
        from bangju.ui import dnd

        D, F, S = dnd.dirs, dnd.files, dnd.short

        def one_dir(ps):
            d = D(ps)
            if d:
                return d[0]
            f = F(ps)
            return os.path.dirname(f[0]) if f else None

        def count(ps):
            nd, nf = len(D(ps)), len(F(ps))
            return " · ".join(x for x in (f"파일 {nf:,}개" if nf else "", f"폴더 {nd:,}개" if nd else "") if x)

        def go(page, fn):
            def run(ps):
                self.show_page(page)
                fn(ps)
            return run

        def prog_target(ps):
            p = ps[0]
            if p.lower().endswith(".lnk"):
                from bangju.core import lnk

                return lnk.target(p)
            if p.lower().endswith(".exe") or os.path.isdir(p):
                return p
            return None

        def find_program(ps):
            t = prog_target(ps)
            if t and self.programs.select_for_path(t):
                self.statusBar().showMessage(f"‘{S(t)}’ 프로그램을 찾았어요.", 5000)
                return
            QMessageBox.information(self, "프로그램 지우기",
                                    "설치 목록에서 이 프로그램을 찾지 못했어요. 윈도우 기본 프로그램이거나, "
                                    "설치하지 않고 바로 쓰는(포터블) 프로그램일 수 있어요.\n" + (t or ps[0]))

        def folders_text(ps):
            if not D(ps):
                return None
            if self.folders.on_junk_page():
                return f"찌꺼기·깨진 파일을 찾을 곳에 폴더 {len(D(ps))}개를 넣어요"
            return f"‘{S(D(ps)[0])}’ 안의 하위 폴더를 보여 줘요"

        def folders_drop(ps):
            if self.folders.on_junk_page():
                self.folders.junk.add_folders(D(ps))
            else:
                self.open_action("unwrap-in", D(ps)[0])

        def convert_ok(ps):
            return [p for p in ps if os.path.isdir(p) or convert.kind_of(p)]

        def convert_text(ps):
            ok = convert_ok(ps)
            if not ok:
                return None
            skip = len(ps) - len(ok)
            return f"변환할 목록에 넣어요 ({count(ok)})" + (f" · {skip}개는 변환할 수 없는 파일이라 빼요" if skip else "")

        return {
            self.usage: (lambda ps: f"‘{S(one_dir(ps))}’의 용량을 봐요" if one_dir(ps) else None,
                         lambda ps: self.open_action("usage", one_dir(ps))),
            self.search: (lambda ps: (f"‘{S(D(ps)[0])}’ 안의 것을 모두 보여 줘요 (단어를 치면 그 안에서 찾아요)" if D(ps)
                                      else f"‘{os.path.basename(ps[0])}’ 이름으로 찾아요") if ps else None,
                          go(self.search, lambda ps: self.search.set_scope(D(ps)[0]) if D(ps)
                             else self.search.find_name(os.path.basename(ps[0])))),
            self.dup: (lambda ps: f"찾을 곳에 폴더 {len(D(ps))}개를 넣어요" if D(ps) else None,
                       go(self.dup, lambda ps: self.dup.add_folders(D(ps)))),
            self.folders: (folders_text, go(self.folders, folders_drop)),
            self.photos: (lambda ps: f"‘{S(D(ps)[0])}’의 사진을 봐요" if D(ps) else None,
                          lambda ps: self.open_action("photos", D(ps)[0])),
            self.rules: (lambda ps: f"분류할 폴더에 {len(D(ps))}개를 넣어요" if D(ps) else None,
                         go(self.rules, lambda ps: self.rules.add_sources(D(ps)))),
            self.rename: (lambda ps: (f"이름 바꿀 목록에 넣어요 ({count(ps)})"
                                      + (" · 폴더 안의 파일은 넣은 뒤 [폴더 열기…]" if D(ps) else "")) if count(ps) else None,
                          lambda ps: self._send_paths("rename", ps)),
            self.convert: (convert_text, lambda ps: self._send_paths("convert", convert_ok(ps))),
            self.programs: (lambda ps: "이 프로그램을 목록에서 찾아요" if prog_target(ps) else None,
                            go(self.programs, find_program)),
            self.games: (lambda ps: f"게임 폴더 목록에 {len(D(ps))}개를 넣어요" if D(ps) else None,
                         go(self.games, lambda ps: self.games.add_folders(D(ps)))),
        }

    def _setup_drops(self):
        """화면마다 끌어다 놓기 + 왼쪽 메뉴 이름 위에 놓기 + 받지 않는 곳에 놓으면 '어디로 보낼까요?'."""
        from bangju.ui import dnd

        self._routes = self._drop_routes()

        def any_ok(ps):
            return "보낼 곳을 골라요" if any(r[0](ps) for r in self._routes.values()) else None

        for page, (accept, drop) in self._routes.items():
            # 이 화면이 못 받는 것(예: 중복 찾기에 파일)은 '어디로 보낼까요?'로
            dnd.install(page, accept, drop, fallback=(any_ok, self._drop_menu), claim_text_fields=True)

        def can(index, ps):
            page = self.pages[index] if 0 <= index < len(self.pages) else None
            r = self._routes.get(page)
            return r[0](ps) if r else None

        def drop(index, ps):
            self._routes[self.pages[index]][1](ps)

        self.tabs.enable_drops(can, drop)
        dnd.install(self, any_ok, self._drop_menu)  # 기록·오른쪽 설명 칸처럼 받는 곳이 없는 데

    def _drop_menu(self, ps: list[str]):
        from PySide6.QtGui import QCursor
        from PySide6.QtWidgets import QMenu

        m = QMenu(self)
        m.setToolTipsVisible(True)
        title = m.addAction("어디로 보낼까요?")
        title.setEnabled(False)
        m.addSeparator()
        for i, page in enumerate(self.pages):
            r = self._routes.get(page)
            text = r[0](ps) if r else None
            if text:
                a = m.addAction(f"{self.tabs.tabText(i)} — {text}")
                a.triggered.connect(lambda _=False, f=r[1]: f(ps))
        m.exec(QCursor.pos())

    def _uninstall_game(self, path: str):
        self.show_page(self.programs)
        p = self.programs.select_for_path(path)
        if not p:
            QMessageBox.information(
                self, "프로그램 지우기",
                "설치 목록에서 이 게임을 찾지 못했어요. 이미 제거됐거나, 제거 프로그램만 남은 포터블 게임일 수 있어요.\n"
                f"{path}")

    def _find_traces(self, what):
        self.show_page(self.programs)
        self.programs.look_for_traces(*what)

    def _relaunch_admin(self):
        if self.is_busy():
            QMessageBox.information(self, "관리자 권한", "진행 중인 작업이 끝난 뒤에 다시 눌러 주세요.")
            return
        self._save_window()
        self.server.close()  # 관리자 권한으로 켜지는 새 창이 이 이름을 이어받는다
        if uninstall.relaunch_as_admin(["--tab", "programs", "--elevated"]):
            self._closing_for_admin = True
            self.close()
        else:
            self._start_server()
            QMessageBox.information(self, "관리자 권한", "관리자 권한으로 열지 못했어요. (확인 창에서 취소했거나 막혔어요)")

    def is_busy(self) -> bool:
        return any([self.dup.is_busy(), self.history.is_busy(), self.usage.is_busy(), self.rules.is_busy(),
                    self.folders.is_busy(), self.photos.is_busy(), self.games.is_busy(), self.programs.is_busy(),
                    self.convert.is_busy(), self.search.is_busy()])

    def _save_window(self):
        self.settings.window_geometry = bytes(self.saveGeometry().toHex()).decode("ascii")
        self.settings.splitter_sizes = [0, self.split.side_w]
        self.settings.side_height = self.split.side_h
        self.settings.save()

    def _about(self):
        from bangju.paths import app_data_dir

        QMessageBox.about(
            self,
            APP_NAME,
            f"<b>{APP_NAME} {VERSION}</b> — 윈도우 PC 정리·관리 도구<br>"
            "<span style='color:#57606a'>(0.13까지의 이름: 방주 정리기)</span><br><br>"
            "<b>살펴보기</b> 용량 보기 · 파일 찾기(Everything)<br>"
            "<b>치우기</b> 중복 찾기(같은 파일·비슷한 영상과 이미지) · 폴더 다듬기 · 사진 고르기 · 자동 분류<br>"
            "<b>바꾸기</b> 이름 바꾸기 · 파일 변환(사진·영상·소리, 오디오 트랙, 원본과 비교)<br>"
            "<b>프로그램·게임</b> 작업 관리(경고·시작 프로그램) · 프로그램 지우기 · 게임 관리<br>"
            "<b>되돌리기</b> 기록(보관함 → 30일 뒤 휴지통, 영구 삭제는 직접 고를 때만)<br><br>"
            "그 밖에: 다운로드 중복 알림 · PC 상태 알림(트레이) · 탐색기 오른쪽 클릭 메뉴 · 화면 밝기 · "
            "끌어다 놓기 · AI 설명(선택)<br><br>"
            "버전마다 바뀐 내용은 README.md의 각 기능 설명과 '바뀐 내용'에 있어요.<br>"
            f"데이터: {app_data_dir()} · 폴더·파일·연동 이름은 예전처럼 Bangju예요.",
        )

    def closeEvent(self, event):
        if self.is_busy():
            ans = QMessageBox.question(
                self, "작업 중이에요", "아직 작업이 진행 중이에요. 중지하고 닫을까요?"
            )
            if ans != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self.dup.stop_scan()
            self.folders.stop()
            self.photos.stop()
            self.games.stop_scan()
            self.programs.stop()
            self.rules.stop()
            for t in (self.dup._scan, self.dup._move, self.history._restore,
                      self.games._scan, self.games._job):
                if t and t.isRunning():
                    t.requestInterruption()
                    t.wait(5000)
        self._save_window()
        self.convert.shutdown()
        self.search.shutdown()
        self.usage.shutdown()
        for p in (self.panel, self.usage_panel, self.game_panel, self.program_panel):
            p.ai.wait(2000)
        self.ai.close()
        self.usage_panel.wait(2000)
        self.thumbs.wait(2000)
        self.task_panel.ai.wait(2000)
        if self.monitor is not None:
            self.monitor.stop()
        # 1.3.0: 모아가 붙어 있거나 모아가 시킨 일이 돌면 창만 닫고 계산대(엔진)는 남는다 (사용자 결정 12-19).
        # 아무도 없으면 1.2까지처럼 창을 닫으면 방주도 끝난다.
        from bangju.engine import counter

        from PySide6.QtWidgets import QApplication

        keep = counter.window_closing(self)
        QApplication.instance().setQuitOnLastWindowClosed(not keep)
        event.accept()
