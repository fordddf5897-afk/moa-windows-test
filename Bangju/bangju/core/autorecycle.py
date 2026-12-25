"""보관 기간이 지난 보관함(_정리대기) 파일을 윈도우 휴지통으로 저절로 보내기.

- 사용자가 고른 방식: 지운 파일은 보관함에 보관 기간(기본 30일) 동안 두고, 그 뒤엔 알아서 휴지통으로.
- 영구 삭제는 하지 않는다. 휴지통이 없는 드라이브·휴지통보다 큰 파일은 보내지 않고 보관함에 그대로 둔다
  (recycle.can_recycle). 그래도 윈도우가 '영구 삭제' 경고를 띄우면 사용자가 [아니요]로 멈출 수 있다.
- 본 앱을 켤 때, 다운로드 알림(트레이)이 몇 시간마다, 자동 규칙 정리가 돌 때 부른다.
  여러 프로그램이 동시에 부르지 않게 잠금 파일을 쓴다.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field

from bangju.core import recycle
from bangju.core.journal import Journal
from bangju.paths import app_data_dir

LOCK_NAME = "autorecycle.lock"
STATE_NAME = "autorecycle.json"
STALE_LOCK_SECONDS = 30 * 60


@dataclass
class Result:
    batches: int = 0  # 휴지통으로 보낸 파일이 있는 작업 수
    ok: int = 0
    bytes: int = 0
    kept: list[tuple[str, str]] = field(default_factory=list)  # 휴지통에 못 넣어서 보관함에 둔 것 (경로, 이유)
    failed: list[tuple[str, str]] = field(default_factory=list)

    def summary(self, days: int) -> str:
        """한 줄 안내. 보낸 것도 남긴 것도 없으면 빈 문자열."""
        from bangju.core import fmt

        parts = []
        if self.ok:
            parts.append(f"보관함에 {days}일 넘게 있던 파일 {self.ok:,}개({fmt.size(self.bytes)})를 윈도우 휴지통으로 보냈어요")
        if self.kept:
            parts.append(f"휴지통에 넣을 수 없는 파일 {len(self.kept):,}개는 보관함에 그대로 뒀어요 ([기록] 탭에서 확인)")
        if self.failed:
            parts.append(f"휴지통으로 보내지 못한 파일 {len(self.failed):,}개가 있어요 ([기록] 탭에서 확인)")
        return " · ".join(parts)


def _lock_path() -> str:
    return str(app_data_dir() / LOCK_NAME)


def _try_lock() -> bool:
    p = _lock_path()
    try:
        if time.time() - os.path.getmtime(p) > STALE_LOCK_SECONDS:
            os.remove(p)  # 앱이 갑자기 꺼져서 남은 잠금 파일 (앱이 만든 빈 파일)
    except OSError:
        pass
    try:
        fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except OSError:
        return False
    os.write(fd, str(os.getpid()).encode())
    os.close(fd)
    return True


def _unlock() -> None:
    try:
        os.remove(_lock_path())
    except OSError:
        pass


def last_state() -> dict:
    try:
        return json.loads((app_data_dir() / STATE_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_state(res: Result, now: float) -> None:
    data = {"last_run": now, "ok": res.ok, "bytes": res.bytes, "kept": len(res.kept), "failed": len(res.failed)}
    try:
        (app_data_dir() / STATE_NAME).write_text(json.dumps(data), encoding="utf-8")
    except OSError:
        pass


def run(journal: Journal, retention_days: int, now: float | None = None,
        check=recycle.can_recycle) -> Result | None:
    """보관 기간이 지난 작업을 휴지통으로 보낸다. 다른 곳에서 이미 하고 있으면 None."""
    now = now or time.time()
    if not _try_lock():
        return None
    res = Result()
    try:
        recycle.clear_cache()  # 휴지통 설정이 바뀌었을 수 있으니 매번 새로 읽는다
        old = [b for b in journal.batches() if b.held_count and b.age_days(now) >= retention_days]
        for b in old:
            # 사용자가 휴지통에서 보관함으로 꺼낸 파일(keep)은 다시 보내지 않는다
            rows = [m for m in journal.moves(b.id) if not m.keep]
            r = journal.recycle_moves(rows, only=lambda m: check(m.dst, m.size), silent=True)
            if r.ok:
                res.batches += 1
            res.ok += r.ok
            res.bytes += r.bytes
            res.kept.extend(r.notes)
            res.failed.extend(r.failed)
            if r.failed and any("취소" in why for _p, why in r.failed):
                break  # 사용자가 윈도우 경고 창에서 멈췄으면 나머지도 이번에는 보내지 않는다
        _save_state(res, now)
    finally:
        _unlock()
    return res


def run_with_settings(settings, now: float | None = None) -> Result | None:
    """설정을 보고 켜져 있을 때만 실행한다. 실패해도 예외를 밖으로 내지 않는다 (알림일 뿐)."""
    if not getattr(settings, "auto_recycle", True):
        return None
    try:
        j = Journal(str(app_data_dir() / "journal.db"), settings.quarantine_name)
    except Exception:  # noqa: BLE001
        return None
    try:
        return run(j, settings.retention_days, now)
    except Exception:  # noqa: BLE001
        return None
    finally:
        j.close()
