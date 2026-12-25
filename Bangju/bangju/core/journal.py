"""보관함(_정리대기) 이동, 작업 기록, 되돌리기, 휴지통으로 보내기.

- 모든 정리는 파일을 지우지 않고 같은 드라이브의 _정리대기 폴더(화면에서는 '보관함')로 옮긴다.
  예) D:\\영상\\a.mp4 → D:\\_정리대기\\20261209-0102 중복\\영상\\a.mp4
- 옮길 때마다 기록(journal.db)에 한 줄씩 남겨, 작업 단위로 되돌릴 수 있다.
- 보관 기간(기본 30일)이 지나면 core.autorecycle이 윈도우 휴지통으로 보낸다 (설정에서 끌 수 있다).
  영구 삭제는 하지 않는다. 휴지통에 못 넣는 파일(USB 메모리·휴지통보다 큰 파일)은 보관함에 그대로 둔다.
- 규칙 정리처럼 '원하는 폴더로 옮기기'(action=move)도 같은 기록에 남겨 되돌릴 수 있다.
  이런 파일은 _정리대기에 있는 게 아니므로 휴지통으로 보내지 않는다.
- 레지스트리(action=regkey·regvalue)는 .reg 파일로 백업해 시스템 드라이브의 _정리대기에 두고 지운다.
  되돌리기는 그 .reg를 가져오고, 휴지통으로 보내면 .reg도 같이 간다(그 뒤로는 앱에서 되돌릴 수 없다).
"""

from __future__ import annotations

import errno
import os
import re
import shutil
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from bangju.core import recycle, regtool, winfs

# 1.4.0: 기록이 바뀌면 부를 함수들 (계산대가 넣는다). 어느 스레드에서든 불릴 수 있다 — 받는 쪽이 넘겨 받는다.
_change_hooks: list[Callable[[], None]] = []


def add_change_hook(fn: Callable[[], None]) -> None:
    if fn not in _change_hooks:
        _change_hooks.append(fn)


def remove_change_hook(fn: Callable[[], None]) -> None:
    try:
        _change_hooks.remove(fn)
    except ValueError:
        pass


def _notify_change() -> None:
    for fn in list(_change_hooks):
        try:
            fn()
        except Exception:  # noqa: BLE001 — 알림이 실패해도 기록 일은 계속한다
            pass

# ---------- 보관함 안 폴더 (1.5.1, 사용자 결정 12-22) ----------
# <보관함>\<화면 이름>\<날짜>\<시각 작업 제목>\<원래 폴더 구조>   예: _정리대기\게임 관리\2026-12-22\131154 게임 지우기 A\…
# 1.6.0: 작업에 든 것들이 같이 가진 앞부분(C:\Users\이름\Downloads 등)은 뺀다 — 게임 하나를 지우면 작업 폴더 바로 안에 그 게임.
#        갈라지는 곳부터는 원래 폴더 구조 그대로(이름이 같은 파일이 섞이지 않게). 원래 위치는 기록에 전체 경로로 있다.
# 1.5.0까지는 <보관함>\<날짜-시각 작업 제목>\… 였다. 기록에 전체 경로가 있으므로 예전 것도 그대로 되돌려진다(옮기지 않음).
SCREEN_OF_KIND = {
    "duplicates": "중복 찾기", "search": "파일 찾기", "convert": "파일 변환", "watch": "다운로드 알림",
    "folders": "폴더 다듬기", "junk": "폴더 다듬기", "unwrap": "폴더 다듬기", "rename": "이름 바꾸기",
    "rules": "자동 분류", "photos": "사진 고르기", "photos_collect": "사진 고르기",
    "programs": "프로그램 지우기", "orphans": "프로그램 지우기", "games": "게임 관리",
    "usage": "용량 보기",  # 1.11.0
    "gallery": "모아 갤러리",  # 1.18.0
}
OTHER_SCREEN = "그 밖"
SCREENS = [*dict.fromkeys(SCREEN_OF_KIND.values()), OTHER_SCREEN]
_DATE_DIR = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def screen_of(kind: str) -> str:
    """작업이 어느 화면(탭)에서 온 것인지 — 보관함 폴더 이름이자 [기록]의 '화면' 고르기."""
    return SCREEN_OF_KIND.get(kind, OTHER_SCREEN)


README_NAME = "_보관함 안내.txt"
OLD_README_NAMES = ("_이 폴더에 대해.txt",)  # 0.9.1까지 쓰던 이름
_README_TOP = "이 폴더는 '방주'의 보관함이에요. 정리한(지운) 파일을 바로 지우지 않고 여기에 잠시 둬요.\n\n"
_README_REST = (
    "- 되돌리려면 방주의 [기록] 탭에서 [되돌리기]를 누르세요.\n"
    "- 보관 기간(기본 30일)이 지나면 윈도우 휴지통으로 보내요. 휴지통에서도 [복원]으로 꺼낼 수 있어요.\n"
    "- 여기서 직접 옮기거나 지우면 [되돌리기]가 그 파일을 찾지 못할 수 있어요.\n"
)
OLD_README_TEXT = _README_TOP + "- 원래 폴더 구조 그대로 들어 있어서 직접 열어 확인할 수 있어요.\n" + _README_REST  # 1.5.0까지
_README_151 = (  # 1.5.1
    _README_TOP
    + "- 화면(탭) → 날짜 → 작업 순서로 폴더가 나뉘어 있어요. (예: 게임 관리 → 2026-12-22 → 131154 게임 지우기)\n"
    "  맨 위에 날짜로 시작하는 폴더(예: 20261220-151212 …)는 방주 1.5.0까지 만든 것이에요. 되돌리기는 똑같이 돼요.\n"
    "- 작업 폴더 안에는 원래 폴더 구조 그대로 들어 있어서 직접 열어 확인할 수 있어요.\n"
    + _README_REST
)
OLD_README_TEXTS = (OLD_README_TEXT, _README_151)
README_TEXT = (
    _README_TOP
    + "- 화면(탭) → 날짜 → 작업 순서로 폴더가 나뉘어 있어요. (예: 게임 관리 → 2026-12-22 → 131154 게임 지우기)\n"
    "- 작업 폴더를 열면 바로 지운 것이 있어요. 여러 폴더에서 온 파일이면 갈라지는 폴더부터 보여요.\n"
    "  원래 위치는 [기록]에 모두 적혀 있어서, [되돌리기]를 누르면 제자리로 가요.\n"
    "- 예전에 지운 것은 'Users\\이름\\…'처럼 폴더가 더 깊어요. 되돌리기는 똑같이 돼요.\n"
    + _README_REST
)


_readme_done: set[str] = set()  # 이번 실행에서 안내 파일을 확인한 보관함


def _write_readme(qroot: str) -> None:
    """보관함 맨 위에 안내 파일을 둔다. 예전 이름의 안내 파일은 새 이름으로 바꿔서 새 내용으로 덮는다."""
    readme = os.path.join(qroot, README_NAME)
    if os.path.exists(readme):
        if qroot in _readme_done:
            return
        _readme_done.add(qroot)
        try:  # 1.5.1: 방주가 쓴 예전 안내면 새 안내로 바꾼다 (사용자가 고친 것은 그대로)
            with open(readme, encoding="utf-8") as f:
                same = f.read() in OLD_README_TEXTS
            if same:
                with open(readme, "w", encoding="utf-8") as f:
                    f.write(README_TEXT)
        except (OSError, UnicodeDecodeError):
            pass
        return
    os.makedirs(qroot, exist_ok=True)
    for old in OLD_README_NAMES:
        p = os.path.join(qroot, old)
        if os.path.isfile(p):
            try:
                os.replace(p, readme)
            except OSError:
                pass
            break
    with open(readme, "w", encoding="utf-8") as f:
        f.write(README_TEXT)


@dataclass
class MoveItem:
    src: str
    size: int
    digest: str = ""
    reason: str = ""
    dest: str | None = None  # 지정하면 이 경로로 옮긴다 (없으면 _정리대기)
    reg_key: str | None = None  # 레지스트리 키를 백업하고 지운다 (src는 표시용)
    reg_value: str | None = None  # reg_key 안의 값 하나만 백업하고 지운다
    exact: bool = False  # dest에 같은 이름이 있으면 이름을 바꾸지 않고 건너뛴다
    only_if_empty: bool = False  # 폴더: 안에 파일이 남아 있으면 옮기지 않는다 (빈 폴더 정리·폴더 풀기)


@dataclass
class Batch:
    id: str
    created: float
    kind: str
    title: str
    status: str  # active | restored | emptied | partial
    file_count: int
    total_size: int
    active_count: int  # 옮긴 상태로 남아 있는 파일 (되돌릴 수 있음)
    active_size: int
    held_count: int = 0  # 그중 보관함(_정리대기)에 있는 파일 (휴지통으로 보낼 수 있음)
    held_size: int = 0

    def age_days(self, now: float | None = None) -> float:
        return ((now or time.time()) - self.created) / 86400


@dataclass
class MoveRow:
    id: int
    batch_id: str
    src: str
    dst: str
    size: int
    reason: str
    state: str  # moved(보관함·옮긴 곳) | restored(되돌림) | emptied(휴지통) | purged(영구 삭제) | missing | failed
    note: str
    action: str = "quarantine"  # quarantine | move | regkey | regvalue
    extra: str = ""  # regvalue: 값 이름
    keep: int = 0  # 1: 사용자가 휴지통에서 보관함으로 꺼낸 파일 → 보관 기간이 지나도 저절로 다시 보내지 않는다

    @property
    def is_registry(self) -> bool:
        return self.action in ("regkey", "regvalue")


# 파일이 지금 있는 곳 (방주 창 [기록]과 모아 기록 화면이 같이 쓴다 — 1.4.0에 ui/history_tab.py 에서 옮김)
PLACES = ["held", "bin", "purged", "renamed", "moved_out", "restored", "missing", "failed"]


def place_of(m: MoveRow) -> str:
    """held 보관함 · bin 휴지통 · purged 영구 삭제 · renamed 이름 바꿈 · moved_out 다른 폴더로 옮김 ·
    restored 되돌림 · missing 찾을 수 없음 · failed 실패"""
    if m.state == "moved":
        if m.action == "move":
            return "renamed" if m.reason == "이름 바꾸기" else "moved_out"
        return "held"
    return {"emptied": "bin", "purged": "purged", "restored": "restored",
            "missing": "missing"}.get(m.state, "failed")


PATIENCE = 3.0  # 잠깐 잡혀 있는 파일을 기다리는 시간 (작업 하나에 모두 합쳐, 초)


@dataclass
class OpResult:
    ok: int = 0
    failed: list[tuple[str, str]] | None = None  # (경로, 이유)
    bytes: int = 0
    notes: list[tuple[str, str]] | None = None  # 성공했지만 알릴 내용 (이름이 바뀐 경우 등)

    def __post_init__(self):
        if self.failed is None:
            self.failed = []
        if self.notes is None:
            self.notes = []


class Journal:
    def __init__(self, db_path: str, quarantine_name: str = "_정리대기", root_override: str | None = None):
        """root_override: 테스트용. 드라이브 루트 대신 이 폴더 아래에 _정리대기를 만든다."""
        self.conn = sqlite3.connect(db_path)
        self.quarantine_name = quarantine_name
        self._patience = PATIENCE
        self.root_override = root_override
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS batches (
                id TEXT PRIMARY KEY, created REAL, kind TEXT, title TEXT, status TEXT
            );
            CREATE TABLE IF NOT EXISTS moves (
                id INTEGER PRIMARY KEY AUTOINCREMENT, batch_id TEXT, src TEXT, dst TEXT,
                size INTEGER, digest TEXT, reason TEXT, state TEXT, note TEXT,
                moved_at REAL, done_at REAL
            );
            CREATE INDEX IF NOT EXISTS moves_batch ON moves(batch_id);
            """
        )
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(moves)")}
        if "action" not in cols:  # 0.3.0 이전 기록: 모두 _정리대기로 옮긴 것
            self.conn.execute("ALTER TABLE moves ADD COLUMN action TEXT DEFAULT 'quarantine'")
        if "made_dirs" not in cols:  # 옮기면서 새로 만든 폴더 (되돌릴 때 비어 있으면 지운다)
            self.conn.execute("ALTER TABLE moves ADD COLUMN made_dirs TEXT DEFAULT ''")
        if "extra" not in cols:  # 레지스트리 값 이름 등
            self.conn.execute("ALTER TABLE moves ADD COLUMN extra TEXT DEFAULT ''")
        if "keep" not in cols:  # 0.9.3: 휴지통에서 꺼낸 파일 표시
            self.conn.execute("ALTER TABLE moves ADD COLUMN keep INTEGER DEFAULT 0")
        self.reg = regtool  # 테스트에서 바꿔 끼운다
        self.bin_index = recycle.recycle_bin_index  # 휴지통 목록 읽기 (테스트에서 바꿔 끼운다)
        self.log = lambda _msg: None  # 1.1.2: 지우기 단계 기록 ([기록] 탭이 delete.log로 바꿔 끼운다)
        self._bases: dict[tuple[str, str], str] = {}  # (작업, 보관함) → 같이 가진 앞부분 (1.6.0)
        self.conn.commit()
        self._seen = self.conn.total_changes  # 1.4.0: 실제로 바뀐 것이 있을 때만 알리려고

    def close(self):
        self.conn.close()

    def _commit(self) -> None:
        """저장하고, 실제로 바뀐 줄이 있으면 알림 함수들을 부른다 (1.4.0: 계산대가 모아에 '기록이 바뀌었어요').
        같은 값으로 고친 것은 SQLite가 바뀐 줄로 세지만, verify·되돌리기 등은 바뀔 때만 고친다."""
        self.conn.commit()
        n = self.conn.total_changes
        if n != self._seen:
            self._seen = n
            _notify_change()

    # ---------- 경로 ----------
    def quarantine_root(self, src: str) -> str:
        root = self.root_override or winfs.drive_root(src)
        return os.path.join(root, self.quarantine_name)

    @staticmethod
    def _common_dir(srcs: list[str]) -> str:
        """같이 옮기는 것들이 모두 들어 있는 가장 깊은 폴더."""
        dirs = {os.path.dirname(os.path.abspath(s)) for s in srcs}
        try:
            return os.path.commonpath(dirs)
        except ValueError:  # 비었거나 드라이브가 섞임
            return ""

    def _dest_for(self, src: str, batch_id: str, batch_label: str) -> str:
        base = self._bases.get((batch_id, winfs.norm(self.quarantine_root(src))), "")
        if base and winfs.norm(src) != winfs.norm(base) and winfs.is_under(src, base):
            return os.path.join(self.quarantine_root(src), batch_label, os.path.relpath(os.path.abspath(src), base))
        root = self.root_override or winfs.drive_root(src)
        rel = os.path.relpath(os.path.abspath(src), root)
        if rel.startswith(".."):
            # 드라이브 루트 밖(테스트 환경 등)이면 경로를 이어 붙여 만든다
            rel = os.path.abspath(src).lstrip(os.sep).replace(":", "")
        return os.path.join(self.quarantine_root(src), batch_label, rel)

    # ---------- 이동 ----------
    def move_files(
        self,
        kind: str,
        title: str,
        items: list[MoveItem],
        progress: Callable[[int, int], None] | None = None,
        cancel: Callable[[], bool] = lambda: False,
    ) -> tuple[str, OpResult]:
        batch_id, label = self.begin_batch(kind, title, [i.src for i in items if not i.dest and not i.reg_key])
        res = OpResult()
        for i, item in enumerate(items, start=1):
            if cancel():
                break
            err, _dst = self.move_one(batch_id, label, item)
            if err:
                res.failed.append((item.src, err))
            else:
                res.ok += 1
                res.bytes += item.size
            if progress:
                progress(i, len(items))
        self.finish_batch(batch_id)
        return batch_id, res

    # 한 작업 안에서 하나씩 옮기며 결과(실제로 옮긴 경로)를 보고 다음 일을 정할 때 쓴다 (폴더 풀기)
    def begin_batch(self, kind: str, title: str, srcs: list[str] | tuple = ()) -> tuple[str, str]:
        """새 작업을 만들고 (작업 ID, 보관함 안의 작업 폴더 — 1.5.1부터 화면/날짜/시각 제목)을 돌려준다.

        srcs: 보관함으로 옮길 것들의 지금 경로. 알려 주면 같이 가진 앞부분을 빼고 넣어서 보관함 경로가 짧다 (1.6.0).
        """
        self._patience = PATIENCE
        now = time.time()
        stamp = datetime.fromtimestamp(now).strftime("%Y%m%d-%H%M%S")
        batch_id = stamp
        n = 1
        while self.conn.execute("SELECT 1 FROM batches WHERE id=?", (batch_id,)).fetchone():
            n += 1
            batch_id = f"{stamp}-{n}"
        self.conn.execute(
            "INSERT INTO batches (id, created, kind, title, status) VALUES (?,?,?,?,?)",
            (batch_id, now, kind, title, "active"),
        )
        self._commit()
        by_root: dict[str, list[str]] = {}
        for s in srcs:
            by_root.setdefault(winfs.norm(self.quarantine_root(s)), []).append(s)
        for q, group in by_root.items():
            self._bases[(batch_id, q)] = self._common_dir(group)
        # 보관함 안의 작업 폴더: 화면\날짜\시각 제목 (제목에 ':' 같은 글자가 있어도 윈도우에서 만들 수 있게)
        day = datetime.fromtimestamp(now).strftime("%Y-%m-%d")
        return batch_id, os.path.join(screen_of(kind), day,
                                      winfs.safe_component(f"{batch_id.split('-', 1)[1]} {title}"))

    def move_one(self, batch_id: str, label: str, item: MoveItem) -> tuple[str | None, str | None]:
        """하나를 옮긴다. (오류 문장 또는 None, 실제로 옮긴 경로)"""
        if item.reg_key:
            return self._move_reg(batch_id, label, item), None
        return self._move_one(batch_id, label, item)

    def finish_batch(self, batch_id: str) -> None:
        """하나도 옮기지 못한 작업은 기록에서 뺀다."""
        self._bases = {k: v for k, v in self._bases.items() if k[0] != batch_id}
        if not self.conn.execute("SELECT 1 FROM moves WHERE batch_id=? LIMIT 1", (batch_id,)).fetchone():
            self.conn.execute("DELETE FROM batches WHERE id=?", (batch_id,))
            self._commit()

    def system_root(self) -> str:
        if self.root_override:
            return self.root_override
        if os.name == "nt":
            return os.environ.get("SystemDrive", "C:") + "\\"
        return winfs.drive_root(os.path.expanduser("~"))

    def _move_reg(self, batch_id: str, label: str, item: MoveItem) -> str | None:
        key = item.reg_key or ""
        value = item.reg_value
        safe = re.sub(r'[\\/:*?"<>|]+', "_", regtool.short(key))[-100:]
        if value is not None:
            safe += "_" + re.sub(r'[\\/:*?"<>|]+', "_", value or "(기본값)")[:40]
        qroot = os.path.join(self.system_root(), self.quarantine_name)
        dst = winfs.unique_path(os.path.join(qroot, label, "레지스트리", safe + ".reg"))
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            _write_readme(qroot)
            if value is None:
                self.reg.export_key(key, dst)
                self.reg.delete_key(key)
            else:
                self.reg.export_value(key, value, dst)
                self.reg.delete_value(key, value)
        except (regtool.RegError, OSError) as e:
            # 백업(.reg)은 남겨 둔다: 지우다 일부만 지워졌을 수도 있어서
            return f"레지스트리를 지우지 못했어요 ({e})"
        size = os.path.getsize(dst) if os.path.exists(dst) else 0
        self.conn.execute(
            "INSERT INTO moves (batch_id, src, dst, size, digest, reason, state, note, moved_at, action, made_dirs, extra)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (batch_id, key, dst, size, "", item.reason, "moved", "", time.time(),
             "regkey" if value is None else "regvalue", "", value or ""),
        )
        self._commit()
        return None

    def _move_one(self, batch_id: str, label: str, item: MoveItem) -> tuple[str | None, str | None]:
        err, dst = self._move_path(batch_id, label, item)
        return err, (None if err else dst)

    def _rename(self, src: str, dst: str) -> None:
        """이름 바꾸기로 옮긴다. 다른 것(방주의 미리 보기, 백신 등)이 파일을 잠깐 잡고 있으면 조금 기다렸다 다시 한다 (1.9.0).

        기다리는 시간은 작업 하나에 모두 합쳐 PATIENCE 초까지 — 정말 쓰는 중인 파일이 많아도 오래 걸리지 않게."""
        while True:
            try:
                os.rename(winfs.long_path(src), winfs.long_path(dst))
                return
            except OSError as e:
                # 32 = 다른 프로그램이 쓰는 중, 33 = 일부가 잠김. (5 = 권한 없음은 기다려도 소용없다)
                if getattr(e, "winerror", None) not in (32, 33) or self._patience <= 0:
                    raise
                time.sleep(0.2)
                self._patience -= 0.2

    def _move_path(self, batch_id: str, label: str, item: MoveItem) -> tuple[str | None, str]:
        src = item.src
        try:
            st = os.stat(winfs.long_path(src))
        except FileNotFoundError:
            return "파일이 이미 없어요", ""
        except OSError as e:
            return f"읽을 수 없어요 ({e.strerror or e})", ""
        is_dir = os.path.isdir(winfs.long_path(src))
        if not is_dir and st.st_size != item.size:
            return "검사한 뒤에 파일이 바뀌어서 건너뛰었어요", ""  # (폴더째 옮길 때는 크기를 비교하지 않는다)
        if item.only_if_empty and is_dir and not winfs.is_effectively_empty(src):
            return "안에 파일이 남아 있어서 폴더는 그대로 뒀어요", ""
        action = "move" if item.dest else "quarantine"
        case_only = False
        if item.dest and winfs.norm(item.dest) == winfs.norm(src):
            if item.dest == src:
                return "이미 그 위치에 있어요", ""
            case_only = True  # 윈도우에서 대소문자만 바꾸는 이름 바꾸기 (a.JPG → a.jpg)
        if item.exact and item.dest and not case_only and os.path.lexists(winfs.long_path(item.dest)):
            return "같은 이름이 이미 있어서 그대로 뒀어요", ""
        dst = item.dest if case_only else winfs.unique_path(item.dest or self._dest_for(src, batch_id, label))
        made: list[str] = []
        if action == "move":
            d = os.path.dirname(dst)
            while d and not os.path.isdir(winfs.long_path(d)) and os.path.dirname(d) != d:
                made.append(d)
                d = os.path.dirname(d)
        try:
            os.makedirs(winfs.long_path(os.path.dirname(dst)), exist_ok=True)
            if action == "quarantine":
                _write_readme(self.quarantine_root(src))
            self._rename(src, dst)
        except PermissionError:
            return "다른 프로그램이 쓰고 있거나, 권한이 없거나, 백신이 막아서 옮기지 못했어요", ""
        except OSError as e:
            if _other_drive(e):
                # 다른 드라이브로 옮기는 경우: 복사 후 원본 삭제 (규칙 정리에서 생길 수 있음)
                try:
                    shutil.move(winfs.long_path(src), winfs.long_path(dst))
                except OSError as e2:
                    return f"옮기지 못했어요 ({e2.strerror or e2})", ""
            else:
                return f"옮기지 못했어요 ({e.strerror or e})", ""
        self.conn.execute(
            "INSERT INTO moves (batch_id, src, dst, size, digest, reason, state, note, moved_at, action, made_dirs)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (batch_id, src, dst, item.size, item.digest, item.reason, "moved", "", time.time(), action,
             "\n".join(made)),
        )
        self._commit()
        return None, dst

    # ---------- 조회 ----------
    def batches(self) -> list[Batch]:
        rows = self.conn.execute(
            """
            SELECT b.id, b.created, b.kind, b.title, b.status,
                   COUNT(m.id), COALESCE(SUM(m.size), 0),
                   COALESCE(SUM(CASE WHEN m.state='moved' THEN 1 ELSE 0 END), 0),
                   COALESCE(SUM(CASE WHEN m.state='moved' THEN m.size ELSE 0 END), 0),
                   COALESCE(SUM(CASE WHEN m.state='moved' AND m.action<>'move' THEN 1 ELSE 0 END), 0),
                   COALESCE(SUM(CASE WHEN m.state='moved' AND m.action<>'move' THEN m.size ELSE 0 END), 0)
            FROM batches b LEFT JOIN moves m ON m.batch_id = b.id
            GROUP BY b.id ORDER BY b.created DESC
            """
        ).fetchall()
        return [Batch(*r) for r in rows]

    def moves(self, batch_id: str) -> list[MoveRow]:
        rows = self.conn.execute(
            f"SELECT {_MOVE_COLS} FROM moves WHERE batch_id=? ORDER BY id",
            (batch_id,),
        ).fetchall()
        return [MoveRow(*r) for r in rows]

    def moves_by_ids(self, ids: list[int]) -> list[MoveRow]:
        out: list[MoveRow] = []
        ids = list(ids)
        for i in range(0, len(ids), 500):
            part = ids[i:i + 500]
            q = ",".join("?" * len(part))
            out += [MoveRow(*r) for r in self.conn.execute(
                f"SELECT {_MOVE_COLS} FROM moves WHERE id IN ({q}) ORDER BY id", part)]
        return out

    def old_held(self, retention_days: int, now: float | None = None) -> tuple[int, int]:
        """보관 기간이 지났는데 _정리대기에 남아 있는 작업 수와 용량."""
        now = now or time.time()
        old = [b for b in self.batches() if b.held_count and b.age_days(now) >= retention_days]
        return len(old), sum(b.held_size for b in old)

    def held_by_drive(self) -> dict[str, int]:
        """드라이브별로 _정리대기에 남아 있는 용량."""
        out: dict[str, int] = {}
        for dst, size in self.conn.execute(
            "SELECT dst, size FROM moves WHERE state='moved' AND action<>'move'"
        ):
            root = winfs.drive_root(dst) if not self.root_override else self.root_override
            out[root] = out.get(root, 0) + size
        return out

    # ---------- 실제 파일과 맞추기 ----------
    def verify(self) -> int:
        """기록과 실제 파일을 맞춘다 ([기록] 탭을 새로 고칠 때). 바뀐 줄 수를 돌려준다.

        - 보관 중(옮김)인데 보관 위치에 파일이 없으면:
          원래 위치에 같은 크기 파일(또는 폴더)이 있으면 '직접 되돌린 것'으로, 아니면 '찾을 수 없음'으로 바꾼다.
        - '찾을 수 없음'이었는데 보관 위치에 다시 생겼으면 '보관 중'으로 되돌린다.
        """
        rows = self.conn.execute(
            "SELECT id, batch_id, src, dst, size, state, action FROM moves WHERE state IN ('moved', 'missing')"
        ).fetchall()
        changed_batches: set[str] = set()
        changed = 0
        for mid, bid, src, dst, size, state, action in rows:
            here = bool(dst) and os.path.lexists(winfs.long_path(dst))
            if state == "missing":
                if here:
                    self._set_state(mid, "moved", "")
                    changed_batches.add(bid)
                    changed += 1
                continue
            if here:
                continue
            if action in ("regkey", "regvalue"):
                self._set_state(mid, "missing", "레지스트리 백업(.reg)이 없어졌어요")
            else:
                back = False
                try:
                    if os.path.isdir(winfs.long_path(src)):
                        back = True
                    elif os.path.isfile(winfs.long_path(src)):
                        back = os.path.getsize(winfs.long_path(src)) == size
                except OSError:
                    back = False
                if back:
                    self._set_state(mid, "restored", "원래 위치에 다시 있어요 (직접 옮긴 것 같아요)")
                else:
                    where = "옮긴 곳" if action == "move" else "보관함"
                    self._set_state(mid, "missing", f"{where}에서 없어졌어요 (직접 지우거나 옮긴 것 같아요)")
            changed_batches.add(bid)
            changed += 1
        changed += self._check_recycled(changed_batches)
        for bid in changed_batches:
            self._refresh_status(bid)
        return changed

    def _root_of(self, path: str) -> str:
        return self.root_override if self.root_override else winfs.drive_root(path)

    def _check_recycled(self, changed_batches: set[str]) -> int:
        """휴지통으로 보낸 파일이 아직 휴지통에 있는지 본다.

        - 휴지통에 있으면 그대로.
        - 휴지통에서 [복원]해서 보관함에 다시 있으면 '보관함'으로 (저절로 다시 보내지 않게 keep=1).
        - 원래 위치에 있으면 '되돌림'.
        - 어디에도 없으면 '영구 삭제' (휴지통을 비웠거나 휴지통에서 지움).
        휴지통을 읽지 못한 드라이브(None)는 건드리지 않는다.
        """
        rows = self.conn.execute(
            "SELECT id, batch_id, src, dst, size, action FROM moves WHERE state='emptied'"
        ).fetchall()
        indexes: dict[str, dict | None] = {}
        changed = 0
        for mid, bid, src, dst, size, action in rows:
            root = self._root_of(dst)
            if root not in indexes:
                try:
                    indexes[root] = self.bin_index(root)
                except Exception:  # noqa: BLE001 - 모르면 그대로 둔다
                    indexes[root] = None
            idx = indexes[root]
            if idx is None or recycle.find_in_bin(idx, dst):
                continue
            if os.path.lexists(winfs.long_path(dst)):
                self._set_state(mid, "moved", "휴지통에서 보관함으로 꺼냈어요")
                self.conn.execute("UPDATE moves SET keep=1 WHERE id=?", (mid,))
                self._commit()
            elif self._back_at_src(src, size):
                self._set_state(mid, "restored", "원래 위치에 다시 있어요")
            else:
                self._set_state(mid, "purged", "휴지통에서 지워졌어요 (휴지통 비우기 등)")
            changed_batches.add(bid)
            changed += 1
        return changed

    @staticmethod
    def _back_at_src(src: str, size: int) -> bool:
        try:
            lp = winfs.long_path(src)
            if os.path.isdir(lp):
                return True
            return os.path.isfile(lp) and os.path.getsize(lp) == size
        except OSError:
            return False

    # ---------- 되돌리기 ----------
    def restore_batch(self, batch_id: str, progress: Callable[[int, int], None] | None = None) -> OpResult:
        return self.restore_moves(self.moves(batch_id), progress)

    def restore_moves(self, rows: list[MoveRow], progress: Callable[[int, int], None] | None = None) -> OpResult:
        """고른 파일만 되돌린다 (보관함이나 옮긴 곳에 있는 것만)."""
        res = OpResult()
        self._patience = PATIENCE
        # 나중에 옮긴 것부터 되돌린다 (새로 만든 폴더를 마지막에 비울 수 있게)
        rows = sorted((m for m in rows if m.state == "moved"), key=lambda m: m.id, reverse=True)
        touched = {m.batch_id for m in rows}
        for i, m in enumerate(rows, start=1):
            err, note = self._restore_one(m)
            if err:
                res.failed.append((m.src, err))
            else:
                res.ok += 1
                res.bytes += m.size
                if note:
                    res.notes.append((m.src, note))
            if progress:
                progress(i, len(rows))
        for bid in touched:
            self._refresh_status(bid)
            self._remove_empty_dirs(bid)
        return res

    def _restore_one(self, m: MoveRow) -> tuple[str | None, str | None]:
        if m.is_registry:
            if not os.path.exists(m.dst):
                self._set_state(m.id, "missing", "보관함에서 레지스트리 백업(.reg)을 찾지 못했어요")
                return "보관함에서 레지스트리 백업(.reg)을 찾지 못했어요", None
            try:
                self.reg.import_file(m.dst)
            except (regtool.RegError, OSError) as e:
                return f"레지스트리를 되돌리지 못했어요 ({e})", None
            try:
                os.remove(m.dst)  # 가져온 백업은 레지스트리에 다시 들어갔으므로 정리한다
            except OSError:
                pass
            self._set_state(m.id, "restored", "")
            return None, None
        if not os.path.exists(winfs.long_path(m.dst)):
            self._set_state(m.id, "missing", "보관함에서 파일을 찾지 못했어요")
            return "보관함에서 파일을 찾지 못했어요 (직접 옮기거나 지웠을 수 있어요)", None
        target = m.src
        note = None
        if winfs.norm(target) == winfs.norm(m.dst):
            pass  # 대소문자만 바꾼 이름 → 그대로 되돌린다
        elif os.path.lexists(winfs.long_path(target)):
            target = winfs.unique_path(target)
            note = f"원래 위치에 같은 이름이 있어서 '{os.path.basename(target)}'(으)로 되돌렸어요"
        try:
            os.makedirs(winfs.long_path(os.path.dirname(target)), exist_ok=True)
            self._rename(m.dst, target)
        except OSError as e:
            if _other_drive(e):
                try:
                    shutil.move(winfs.long_path(m.dst), winfs.long_path(target))
                except OSError as e2:
                    return f"되돌리지 못했어요 ({e2.strerror or e2})", None
            else:
                return f"되돌리지 못했어요 ({e.strerror or e})", None
        self._set_state(m.id, "restored", note or "")
        if m.action == "move":
            # 옮기면서 새로 만든 폴더가 비었으면 지운다 (원래 있던 폴더는 건드리지 않는다)
            row = self.conn.execute("SELECT made_dirs FROM moves WHERE id=?", (m.id,)).fetchone()
            for d in (row[0] or "").split("\n") if row else []:
                if d:
                    try:
                        os.rmdir(winfs.long_path(d))
                    except OSError:
                        break  # 비어 있지 않으면 그 위 폴더도 남긴다
        return None, note

    # ---------- 비우기 (휴지통으로) ----------
    def empty_batch(self, batch_id: str, only: Callable[["MoveRow"], tuple[bool, str]] | None = None,
                    silent: bool = False) -> OpResult:
        return self.recycle_moves(self.moves(batch_id), only, silent)

    def recycle_moves(self, rows: list[MoveRow], only: Callable[["MoveRow"], tuple[bool, str]] | None = None,
                      silent: bool = False) -> OpResult:
        """보관함(_정리대기)에 있는 파일을 윈도우 휴지통으로 보낸다. 다른 폴더로 옮긴 파일(규칙 정리)은 건드리지 않는다.

        only: 파일마다 (보내도 됨, 안 되면 이유)를 돌려주는 함수. 안 되는 파일은 보관함에 그대로 두고
              res.notes에 이유를 남긴다 (보관 기간이 지나 저절로 보낼 때 휴지통이 없는 드라이브 등을 빼려고).
        """
        res = OpResult()
        rows = [m for m in rows if m.state == "moved" and m.action != "move"]
        touched = {m.batch_id for m in rows}
        existing = [m for m in rows if os.path.exists(winfs.long_path(m.dst))]
        for m in rows:
            if m not in existing:
                self._set_state(m.id, "missing", "보관함에서 파일을 찾지 못했어요")
        if only is not None:
            keep = []
            for m in existing:
                ok, why = only(m)
                if ok:
                    keep.append(m)
                else:
                    res.notes.append((m.dst, why))
            existing = keep
        # 1.1.9: 긴 경로는 휴지통이 받지 못하고 윈도우가 영구 삭제해 버린다 → 보관함 안 짧은 곳으로 먼저 옮긴다
        ready, short_dirs = [], set()
        for m in existing:
            if os.path.isdir(winfs.long_path(m.dst)) and recycle.deep_inside(m.dst):
                res.notes.append((m.dst, "폴더 안에 경로가 너무 긴 파일이 있어 휴지통에 넣으면 윈도우가 영구 삭제하려 해서, "
                                         "보관함에 그대로 뒀어요"))
                continue
            if recycle.too_long_for_bin(m.dst):
                m2 = self._shorten_for_bin(m)
                if m2 is None:
                    res.notes.append((m.dst, "경로가 너무 길어 휴지통에 넣으면 윈도우가 영구 삭제해서, 보관함에 그대로 뒀어요"))
                    continue
                short_dirs.add(os.path.dirname(m2.dst))
                m = m2
            ready.append(m)
        existing = ready
        if existing:
            try:
                recycle.send_to_recycle_bin([m.dst for m in existing], silent=silent)
            except recycle.RecycleError as e:
                for m in existing:
                    res.failed.append((m.dst, str(e)))
                return res
            for m in existing:
                if os.path.exists(winfs.long_path(m.dst)):
                    res.failed.append((m.dst, "휴지통으로 보내지 못했어요"))
                else:
                    self._set_state(m.id, "emptied", "")
                    res.ok += 1
                    res.bytes += m.size
        for bid in touched:
            self._refresh_status(bid)
            self._remove_empty_dirs(bid)
        for d in short_dirs:  # 잠깐 옮겨 둔 곳이 비었으면 치운다 (못 보낸 파일이 있으면 남음)
            for x in (d, os.path.dirname(d)):
                try:
                    os.rmdir(winfs.long_path(x))
                except OSError:
                    break
        return res

    SHORT_DIR = "_휴지통으로"

    def _shorten_for_bin(self, m: "MoveRow") -> "MoveRow | None":
        """보관함 경로가 너무 길면 보관함 안의 짧은 곳(<보관함>\\_휴지통으로\\<번호>\\이름)으로 옮기고 기록의 위치도 바꾼다.
        이름도 길면 확장자는 두고 앞부분만 남긴다. 못 옮기면 None (그 파일은 보관함에 그대로)."""
        import dataclasses

        try:
            qroot = self.quarantine_root(m.dst)
        except Exception:  # noqa: BLE001
            return None
        d = os.path.join(qroot, self.SHORT_DIR, str(m.id))
        name = os.path.basename(m.dst.rstrip("\\/")) or "파일"
        budget = recycle.MAX_PATH_SAFE - len(os.path.abspath(d)) - 6
        if budget < 8:
            return None
        if len(name) > budget:
            stem, ext = os.path.splitext(name)
            if len(ext) > 16:
                stem, ext = name, ""
            name = stem[:max(1, budget - len(ext))].rstrip(" .") + ext
        new = os.path.join(d, name)
        if recycle.too_long_for_bin(new):
            return None
        try:
            os.makedirs(winfs.long_path(d), exist_ok=True)
            os.replace(winfs.long_path(m.dst), winfs.long_path(new))
        except OSError:
            return None
        self.conn.execute("UPDATE moves SET dst=? WHERE id=?", (new, m.id))
        self._commit()
        return dataclasses.replace(m, dst=new)

    # ---------- 기록 손보기 ([기록] 탭) ----------
    def mark_purged(self, rows: list[MoveRow]) -> int:
        """'찾을 수 없음'인 파일을 '영구 삭제'로 바꾼다. 파일은 이미 없으므로 기록만 바뀐다."""
        n = 0
        touched = set()
        for m in rows:
            if m.state == "missing":
                self._set_state(m.id, "purged", "찾을 수 없어서 '영구 삭제'로 바꿨어요")
                touched.add(m.batch_id)
                n += 1
        for bid in touched:
            self._refresh_status(bid)
        return n

    FORGETTABLE = ("restored", "purged", "missing", "failed")

    def forget(self, rows: list[MoveRow]) -> int:
        """기록 줄을 지운다 (파일은 건드리지 않음).

        보관함·휴지통에 있는 파일(moved·emptied, 다른 폴더로 옮긴 것은 빼고)은 지우지 않는다:
        기록이 없으면 앱에서 되돌리거나 저절로 휴지통으로 보낼 길이 없어지기 때문.
        파일이 하나도 안 남은 작업은 작업 줄도 지운다.
        """
        ids = [m.id for m in rows
               if m.state in self.FORGETTABLE or (m.state == "moved" and m.action == "move")]
        if not ids:
            return 0
        batches = {m.batch_id for m in rows if m.id in set(ids)}
        for i in range(0, len(ids), 500):
            part = ids[i:i + 500]
            self.conn.execute(f"DELETE FROM moves WHERE id IN ({','.join('?' * len(part))})", part)
        for bid in batches:
            left = self.conn.execute("SELECT COUNT(*) FROM moves WHERE batch_id=?", (bid,)).fetchone()[0]
            if left == 0:
                self.conn.execute("DELETE FROM batches WHERE id=?", (bid,))
        self._commit()
        for bid in batches:
            if self.conn.execute("SELECT 1 FROM batches WHERE id=?", (bid,)).fetchone():
                self._refresh_status(bid)
        return len(ids)

    # ---------- 영구 삭제 ([기록] 탭 Shift+Delete, 사용자가 확인했을 때만) ----------
    def purge_moves(self, rows: list[MoveRow]) -> OpResult:
        """보관함이나 휴지통에 있는 파일을 영구 삭제한다. 기록은 남기고 상태만 '영구 삭제'로.

        다른 폴더로 옮긴 파일(규칙 정리), 되돌린 파일은 건드리지 않는다.
        휴지통에 있는 파일은 휴지통 안의 $R(내용)·$I(정보) 파일을 지운다. 휴지통을 읽지 못하면 실패로 둔다.
        1.1.2: 단계마다 self.log로 한 줄씩 남기고, 건너뛴 파일은 res.notes에 이유를 남긴다.
        """
        res = OpResult()
        log = self.log
        picked = rows
        rows = [m for m in rows if m.action != "move" and m.state in ("moved", "emptied")]
        for m in picked:
            if m not in rows:
                res.notes.append((m.dst, f"영구 삭제할 수 있는 상태가 아니라서 건너뛰었어요 ({m.state}·{m.action})"))
                log(f"  건너뜀 #{m.id} state={m.state} action={m.action} {m.dst}")
        touched = {m.batch_id for m in rows}
        indexes: dict[str, dict | None] = {}
        for m in rows:
            log(f"  #{m.id} state={m.state} {m.dst}")
            if m.state == "moved":
                if not os.path.lexists(winfs.long_path(m.dst)):
                    self._set_state(m.id, "missing", "보관함에서 파일을 찾지 못했어요")
                    log("    보관함에 없음 → 찾을 수 없음")
                    continue
                try:
                    recycle.delete_permanently(m.dst)
                except OSError as e:
                    log(f"    보관함에서 지우기 실패: {e!r}")
                    res.failed.append((m.dst, f"영구 삭제하지 못했어요 ({e.strerror or e})"))
                    continue
                self._set_state(m.id, "purged", "보관함에서 영구 삭제했어요")
                log("    보관함에서 영구 삭제함")
            else:
                root = self._root_of(m.dst)
                if root not in indexes:
                    try:
                        indexes[root] = self.bin_index(root)
                        log(f"    휴지통 읽음 {root}: {len(indexes[root]) if indexes[root] is not None else '못 읽음'}개"
                            f" (사용자 {recycle.current_user_sid() or '모름'})")
                    except Exception as e:  # noqa: BLE001
                        indexes[root] = None
                        log(f"    휴지통 읽기 오류 {root}: {e!r}")
                idx = indexes[root]
                if idx is None:
                    res.failed.append((m.dst, "휴지통을 읽지 못했어요. 윈도우 휴지통에서 직접 지워 주세요."))
                    continue
                hits = recycle.find_in_bin(idx, m.dst)
                log(f"    휴지통에서 찾음: {[r for _i, r in hits]}")
                if not hits:
                    if os.path.lexists(winfs.long_path(m.dst)):
                        res.failed.append((m.dst, "휴지통에서 꺼낸 것 같아요. [새로 고침] 뒤 다시 해 주세요."))
                    else:
                        self._set_state(m.id, "purged", "휴지통에서 이미 지워졌어요")
                        log("    휴지통에 없음 → 이미 지워진 것으로")
                    continue
                try:
                    for ipath, rpath in hits:
                        recycle.delete_permanently(rpath)
                        try:
                            os.remove(ipath)
                        except OSError as e:
                            log(f"    정보 파일($I)은 못 지움(괜찮음): {e!r}")
                except OSError as e:
                    log(f"    휴지통에서 지우기 실패: {e!r}")
                    res.failed.append((m.dst, f"휴지통에서 지우지 못했어요 ({e.strerror or e})"))
                    continue
                left = [r for _i, r in hits if os.path.lexists(r)]
                if left:
                    log(f"    지웠다는데 아직 있음: {left}")
                    res.failed.append((m.dst, "지웠는데도 휴지통에 그대로 있어요. 백신 프로그램이 막았을 수 있어요."))
                    continue
                self._set_state(m.id, "purged", "휴지통에서 영구 삭제했어요")
                log("    휴지통에서 영구 삭제함")
            res.ok += 1
            res.bytes += m.size
        for bid in touched:
            self._refresh_status(bid)
            self._remove_empty_dirs(bid)
        log(f"  끝: {res.ok}개 지움, 실패 {len(res.failed)}개, 건너뜀 {len(res.notes)}개")
        return res

    # ---------- 내부 ----------
    def _set_state(self, move_id: int, state: str, note: str):
        self.conn.execute(
            "UPDATE moves SET state=?, note=?, done_at=? WHERE id=?", (state, note, time.time(), move_id)
        )
        self._commit()

    def _refresh_status(self, batch_id: str):
        states = [r[0] for r in self.conn.execute("SELECT state FROM moves WHERE batch_id=?", (batch_id,))]
        if not states:
            return
        if all(s == "restored" for s in states):
            status = "restored"
        elif all(s in ("emptied", "missing", "purged") for s in states):
            status = "emptied"
        elif "moved" in states:
            status = "active" if all(s == "moved" for s in states) else "partial"
        else:
            status = "partial"
        self.conn.execute("UPDATE batches SET status=? WHERE id=?", (status, batch_id))
        self._commit()

    def _batch_dir(self, dst: str) -> str | None:
        """보관함에 있는(있던) 파일의 작업 폴더. 1.5.1: 화면\\날짜\\작업, 그 전: 맨 위의 작업 폴더."""
        qroot = self.quarantine_root(dst)
        parts = os.path.relpath(dst, qroot).split(os.sep)
        if parts[0] == ".." or len(parts) < 2:
            return None
        if len(parts) >= 4 and parts[0] in SCREENS and _DATE_DIR.match(parts[1]):
            return os.path.join(qroot, *parts[:3])
        return os.path.join(qroot, parts[0])

    def _remove_empty_dirs(self, batch_id: str):
        """보관함의 작업 폴더 안에서 비어 버린 폴더를 치운다 (파일은 건드리지 않음).
        보관함에 들어 있는 '빈 폴더'(빈 폴더 치우기로 옮긴 것)는 기록이 있으므로 남긴다 (1.5.1)."""
        roots: set[str] = set()
        held: set[str] = set()
        for m in self.moves(batch_id):
            if m.action == "move":
                continue
            d = self._batch_dir(m.dst)
            if d:
                roots.add(d)
            if m.state == "moved" and not m.is_registry:
                held.add(winfs.norm(m.dst))
        for batch_dir in roots:
            if not os.path.isdir(batch_dir):
                continue
            top = winfs.norm(batch_dir)
            for dirpath, _dirnames, files in os.walk(batch_dir, topdown=False):
                if files:
                    continue
                k = winfs.norm(dirpath)  # 이 폴더나 그 위 폴더가 통째로 보관된 것이면 남긴다
                while k not in held and len(k) > len(top):
                    k = os.path.dirname(k)
                if k in held:
                    continue
                try:
                    os.rmdir(dirpath)  # 비어 있을 때만 지워진다
                except OSError:
                    pass
            # 화면·날짜 폴더도 비었으면 치운다
            up = os.path.dirname(batch_dir)
            if _DATE_DIR.match(os.path.basename(up)):
                for d in (up, os.path.dirname(up)):
                    try:
                        os.rmdir(d)
                    except OSError:
                        break


_MOVE_COLS = "id, batch_id, src, dst, size, reason, state, note, action, extra, COALESCE(keep, 0)"


def _other_drive(e: OSError) -> bool:
    """다른 드라이브로 바로 옮길 수 없다는 오류인지 (리눅스 EXDEV, 윈도우 오류 17)."""
    return e.errno == errno.EXDEV or getattr(e, "winerror", None) == 17
