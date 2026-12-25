"""오래 걸리는 작업을 화면이 멈추지 않게 따로 돌리는 스레드."""

from __future__ import annotations

import time

from PySide6.QtCore import QThread, Signal

from bangju.core import audiocheck, audiofine, dupjob, explain, scanner
from bangju.core.dupjob import ScanOutcome, assess_all  # noqa: F401 — 1.19.0: core 로 옮김
from bangju.core.journal import Journal, MoveItem
from bangju.paths import app_data_dir
from bangju.settings import Settings

MB = 1024 * 1024


def journal_path() -> str:
    return str(app_data_dir() / "journal.db")


def open_journal(settings: Settings) -> Journal:
    return Journal(journal_path(), settings.quarantine_name)


class ScanThread(QThread):
    progress = Signal(str, int, int)  # 문구, 값, 최대 (최대 0 = 진행 중 표시만)
    where = Signal(str)  # 1.1: 지금 보고 있는 폴더·파일 (0.2초에 한 번까지)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, settings: Settings, roots: list[str], kind_key: str, min_size_mb: float,
                 kb: explain.Knowledge, compare: str = "exact", threshold: float = 0.9):
        super().__init__()
        self.s = settings
        self.roots = roots
        self.kind_key = kind_key
        self.min_size = int(min_size_mb * MB)
        self.kb = kb
        self.compare = compare
        self.threshold = threshold

    def _where(self, path: str):
        now = time.monotonic()
        if now - self._last_where >= 0.2:
            self._last_where = now
            self.where.emit(path)

    def run(self):
        self._last_where = 0.0
        try:  # 1.19.0: 하는 일은 core/dupjob.py (모아의 dups.scan 과 같은 것)
            self.done.emit(dupjob.scan(
                self.s, self.roots, self.kind_key, self.min_size, self.kb, self.compare, self.threshold,
                self.isInterruptionRequested, lambda text, v, m: self.progress.emit(text, v, m), self._where))
        except scanner.Cancelled as e:
            self.failed.emit(str(e) or "검사를 중지했어요.")
        except Exception as e:  # noqa: BLE001
            self.failed.emit(f"검사 중 오류가 났어요: {e}")


class FineThread(QThread):
    """1.1.12: 고른 묶음만 소리 정밀 검사 (처음부터 끝까지 맞대 보기). 받은 묶음은 바꾸지 않고 복사본을 고친다."""

    progress = Signal(str, int, int)
    where = Signal(str)
    done = Signal(object, object, int)  # {원래 묶음 id: [새 묶음…]}, 새로 잰 결과 dict, 늘어난 묶음 수
    failed = Signal(str)

    def __init__(self, settings: Settings, groups: list, known: dict | None):
        super().__init__()
        self.s = settings
        self.groups = groups
        self.known = dict(known or {})
        self._last = 0.0

    def _where(self, path: str):
        now = time.monotonic()
        if now - self._last >= 0.2:
            self._last = now
            self.where.emit(path)

    def run(self):
        import copy

        try:
            cancel = self.isInterruptionRequested
            work = []
            for g in self.groups:
                c = copy.copy(g)
                c.fine = dict(g.fine)
                c.audio = dict(g.audio)
                c.fine_checked = False
                work.append(c)
            need = [g for g in work if g.files[g.keeper].kind == "video" and not g.audio]
            if need:  # 검사할 때 '소리도 비교'를 껐으면 소리 정보부터 읽는다
                acache = audiocheck.AudioCache(str(app_data_dir() / "cache.db"))
                try:
                    audiocheck.check_groups(
                        need, acache, self.s.workers,
                        lambda d, t: self.progress.emit(f"영상의 소리 정보 읽는 중… {d:,} / {t:,}", d, max(t, 1)),
                        cancel, current=self._where)
                except scanner.Cancelled:
                    self.failed.emit("정밀 검사를 중지했어요.")
                    return
                finally:
                    acache.close()
            fcache = audiofine.FineCache(str(app_data_dir() / "cache.db"))
            comparer = audiofine.Comparer(fcache, known=self.known, cancel=cancel, current=self._where)
            mapping: dict[int, list] = {}
            try:
                _new, extra = audiofine.refine_groups(
                    work, comparer, self.s.preferred_folders, self.s.workers,
                    lambda d, t: self.progress.emit(
                        f"소리 정밀 검사 중(처음부터 끝까지 맞대 보기)… {d:,} / {t:,} 묶음", d, max(t, 1)),
                    mapping=mapping)
            finally:
                fcache.close()
            out = {orig.gid: mapping.get(id(g), [g]) for orig, g in zip(self.groups, work)}
            self.done.emit(out, comparer.known, extra)
        except Exception as e:  # noqa: BLE001
            self.failed.emit(f"정밀 검사 중 오류가 났어요: {e}")


class MoveThread(QThread):
    progress = Signal(int, int)
    done = Signal(str, object)  # 작업 ID, OpResult
    failed = Signal(str)

    def __init__(self, settings: Settings, title: str, items: list[MoveItem], kind: str = "duplicates", check=None):
        """check(): 1.19.0 — 옮기기 직전에 한 번 더 보고 (옮길 MoveItem 목록, [(경로, 그대로 두는 이유)])를 준다."""
        super().__init__()
        self.s = settings
        self.title = title
        self.items = items
        self.kind = kind
        self.check = check

    def run(self):
        try:
            items, stay = self.check() if self.check else (self.items, [])
            j = open_journal(self.s)
            try:
                batch_id, res = j.move_files(
                    self.kind, self.title, items,
                    lambda d, t: self.progress.emit(d, t), self.isInterruptionRequested,
                )
            finally:
                j.close()
            res.failed = [*stay, *res.failed]
            self.done.emit(batch_id, res)
        except Exception as e:  # noqa: BLE001
            self.failed.emit(f"지우는 중 오류가 났어요: {e}")


class RestoreThread(QThread):
    progress = Signal(int, int)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, settings: Settings, move_ids: list[int]):
        """move_ids: 되돌릴 파일 (기록 탭에서 고른 작업·묶음·파일을 파일 번호로 풀어서 넘긴다)."""
        super().__init__()
        self.s = settings
        self.move_ids = move_ids

    def run(self):
        try:
            j = open_journal(self.s)
            try:
                total = j.restore_moves(j.moves_by_ids(self.move_ids), lambda d, t: self.progress.emit(d, t))
            finally:
                j.close()
            self.done.emit(total)
        except Exception as e:  # noqa: BLE001
            self.failed.emit(f"되돌리는 중 오류가 났어요: {e}")


from bangju.core.gamelib import ScanResult as GameScanResult  # noqa: E402 — 1.5.0: core 로 옮김 (계산대도 씀)


class GameScanThread(QThread):
    progress = Signal(str, int, int)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, settings: Settings, roots: list[str]):
        super().__init__()
        self.s = settings
        self.roots = roots

    def run(self):
        from bangju.core import gamelib, gamemarks

        cancel = self.isInterruptionRequested
        try:
            lib = gamelib.scan_library(
                self.roots,
                lambda d, g, cur: self.progress.emit(f"폴더 {d:,}개 확인 · 게임 {g:,}개 찾음", 0, 0),
                cancel,
                set(self.s.excluded_names),
                gamemarks.load(),
            )
            matches, notes = gamelib.match_archives(
                lib, lambda i, n: self.progress.emit(f"압축파일 비교 중… {i:,} / {n:,}", i, max(n, 1)), cancel
            )
            self.progress.emit("같은 게임 두 벌 찾는 중…", 0, 0)
            pairs = gamelib.find_duplicate_games(lib)
            self.done.emit(GameScanResult(lib, matches, pairs, notes + lib.errors[:5]))
        except scanner.Cancelled:
            self.failed.emit("중지했어요.")
        except Exception as e:  # noqa: BLE001
            self.failed.emit(f"게임을 찾는 중 오류가 났어요: {e}")


class GameDeleteThread(QThread):
    """세이브 백업 → 게임 폴더·바로가기를 보관함으로."""

    done = Signal(object)  # dict
    failed = Signal(str)

    def __init__(self, settings: Settings, game, backup_dir: str | None, shortcuts: list[str]):
        super().__init__()
        self.s = settings
        self.game = game
        self.backup_dir = backup_dir
        self.shortcuts = shortcuts

    def run(self):
        from bangju.core import gameremove
        from bangju.engine.menu.games import _hold_block

        try:
            why = _hold_block([self.game.path]).get(self.game.path)  # 1.23.0: 옮기면 안 되는 곳은 다른 화면과 같은 판단으로
            if why:
                self.failed.emit(why)
                return
            self.done.emit(gameremove.remove_game(self.game, lambda: open_journal(self.s), self.backup_dir,
                                                  self.shortcuts))
        except Exception as e:  # noqa: BLE001
            self.failed.emit(f"게임을 지우는 중 오류가 났어요: {e}")
