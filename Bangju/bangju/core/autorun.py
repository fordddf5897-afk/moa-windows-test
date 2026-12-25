"""작업 스케줄러가 '--run-rules'로 앱을 켰을 때: 창 없이 규칙 정리를 한 번 하고 끝낸다.

사람이 미리보기로 확인하지 않고 옮기는 것이라 조심한다:
- 옮길 파일이 설정한 개수(기본 100개)보다 많으면 하나도 옮기지 않고 멈춘다. 다음에 앱을 켜면 알려 준다.
- 프로그램·게임·개발 폴더, 방주 자신의 폴더는 규칙 정리가 늘 건너뛴다 (core.rules · core.rulejob).
"""

from __future__ import annotations

import json
import os
import time
import traceback
from datetime import datetime

from bangju.core import rulejob, rules
from bangju.core.journal import Journal
from bangju.paths import app_data_dir
from bangju.settings import Settings

LAST_FILE = "rules_last_auto.json"


def last_result() -> dict | None:
    p = app_data_dir() / LAST_FILE
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def run_rules_once(title: str = "자동 분류 (매일)") -> dict:
    record: dict = {"time": time.time(), "planned": 0, "ok": 0, "failed": 0, "batch": None, "error": None}
    try:
        s = Settings.load()
        if not os.path.exists(rules.rules_path()):
            record["error"] = "분류 기준 파일이 아직 없어요"
        else:
            rs = rules.load()
            planned, stats = rulejob.make_plan(s, rs)  # 1.22.0: 방주 창·모아와 같은 것
            if stats.bad_dests:
                record["skipped_rules"] = [f"{n}: {why}" for n, why in stats.bad_dests]
            record["planned"] = len(planned)
            limit = s.rules_auto_max
            if limit and len(planned) > limit:
                # 평소보다 훨씬 많으면 규칙이 엉뚱한 곳에 걸린 것일 수 있다: 아무것도 옮기지 않고 사람에게 맡긴다
                record["held"] = True
                record["error"] = (f"옮길 파일이 {len(planned):,}개라서 자동 분류를 멈췄어요 (한 번에 {limit:,}개까지). "
                                   "[자동 분류]에서 미리보기로 확인하고 직접 옮겨 주세요")
                planned = []
            if planned:
                j = Journal(str(app_data_dir() / "journal.db"), s.quarantine_name)
                try:
                    bid, res = j.move_files("rules", title, rulejob.items(planned))
                finally:
                    j.close()
                record.update(ok=res.ok, failed=len(res.failed), batch=bid if res.ok else None,
                              failed_examples=[f"{p}: {why}" for p, why in res.failed[:5]])
    except Exception as e:  # noqa: BLE001 - 자동 실행은 창이 없으니 기록만 남긴다
        record["error"] = f"{e}"
        with open(app_data_dir() / "error.log", "a", encoding="utf-8") as f:
            f.write(f"\n===== {datetime.now():%Y-%m-%d %H:%M:%S} · 규칙 자동 실행 =====\n{traceback.format_exc()}")
    (app_data_dir() / LAST_FILE).write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    with open(app_data_dir() / "rules.log", "a", encoding="utf-8") as f:
        f.write(
            f"{datetime.now():%Y-%m-%d %H:%M} 자동 실행: 대상 {record['planned']}개, 옮김 {record['ok']}개, "
            f"실패 {record['failed']}개" + (f", 오류: {record['error']}" if record["error"] else "") + "\n"
        )
    # 매일 도는 김에 보관 기간이 지난 보관함 파일도 휴지통으로 보낸다 (설정에서 껐으면 건너뜀)
    try:
        from bangju.core import autorecycle

        s = Settings.load()
        r = autorecycle.run_with_settings(s)
        if r and (r.ok or r.kept or r.failed):
            with open(app_data_dir() / "rules.log", "a", encoding="utf-8") as f:
                f.write(f"{datetime.now():%Y-%m-%d %H:%M} 보관함 → 휴지통: {r.summary(s.retention_days)}\n")
    except Exception:  # noqa: BLE001 - 자동 실행이라 창이 없다
        pass
    return record
