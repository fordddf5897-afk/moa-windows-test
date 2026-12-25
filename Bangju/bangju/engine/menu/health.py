"""1.3.0: PC 상태 메뉴 — [작업 관리] 위쪽 줄과 같은 값 (메모리·CPU·드라이브·그래픽카드·온도)과 지금 경고.

1.9.0: 모아 '방주' 탭 맨 위의 PC 상태 칸이 보는 동안 몇 초마다 부른다.
- top: 메모리를 많이 쓰는 프로그램 (읽기만 — 끄기는 방주 창 [작업 관리]에서).
- 이어서 부르면 앞에 잰 값과 견줘서 바로 답한다 (1.8까지는 부를 때마다 CPU 를 재느라 0.5초 기다렸다).
- '메모리를 계속 늘려요'·'CPU 가 오래 바빠요' 같은 경고는 시간이 필요해서, 이어서 보는 동안의 값을 모은다.
"""

from __future__ import annotations

import threading
import time

from bangju.engine.menu import menu

KEEP_SECONDS = 60  # 이보다 오래 안 부르면 모아 둔 값을 버리고 새로 잰다
_lock = threading.Lock()
_watch: dict = {"at": 0.0, "sampler": None, "checker": None}


def _tools(now: float):
    """이어서 부르는 동안 같은 재는 도구를 쓴다. (도구, 새로 만들었는지)"""
    from bangju.core import health, tasks

    fresh = _watch["sampler"] is None or now - _watch["at"] > KEEP_SECONDS
    if fresh:
        _watch["sampler"], _watch["checker"] = tasks.Sampler(), health.Checker()
    return _watch["sampler"], _watch["checker"], fresh


def _warm(sampler, fresh: bool) -> None:
    """CPU %는 두 번 재서 그 사이를 보는 값이라, 처음에만 잠깐 기다린다."""
    from bangju.core import tasks

    if fresh and tasks.psutil is not None:
        tasks.total_cpu()
        if sampler is not None:
            sampler.sample(False)
        time.sleep(0.5)


def groups_now() -> tuple[list, dict]:
    """1.16.0 [작업 관리] 주문: 지금 실행 중인 것(묶어서)과 메모리·CPU. PC 상태와 같은 재는 도구를 쓴다."""
    from bangju.core import health, tasks

    with _lock:
        sampler, _checker, fresh = _tools(time.monotonic())
        _warm(sampler, fresh)
        groups = sampler.sample(False)
        cpu = tasks.total_cpu()
        _watch["at"] = time.monotonic()
    m = health.memory()
    return groups, {"total": m.total, "used": m.used, "used_pct": round(m.used_pct, 1), "cpu_pct": round(cpu, 1)}


@menu("health.status", "PC 상태 보기", args={"top": "메모리를 많이 쓰는 프로그램 몇 개까지 (비우면 0, 최대 20, 1.9.0)"})
def health_status(args, ctx):
    from bangju.core import health, tasks

    try:
        n = max(0, min(int(args.get("top") or 0), 20))
    except (TypeError, ValueError):
        n = 0
    with _lock:
        sampler, checker, fresh = _tools(time.monotonic())
        _warm(sampler if n else None, fresh)
        snap = health.take(sampler if n else None, details=False)
        alerts = checker.check(snap)
        _watch["at"] = time.monotonic()
    m = snap.mem
    return {
        "memory": {"total": m.total, "used": m.used, "available": m.available, "cache": m.cache,
                   "used_pct": round(m.used_pct, 1), "commit": m.commit, "commit_limit": m.commit_limit,
                   "commit_pct": round(m.commit_pct, 1)},
        "cpu_pct": round(snap.cpu, 1),
        "disk": {"drive": health.system_drive(), "free": snap.disk_free, "total": snap.disk_total},
        "gpus": [{"name": g.name, "temp": g.temp, "mem_used": g.mem_used, "mem_total": g.mem_total, "load": g.load}
                 for g in snap.gpus],
        "cpu_temp": None if snap.cpu_temp is None else {
            "name": snap.cpu_temp.name, "temp": snap.cpu_temp.temp, "source": snap.cpu_temp.source},  # source: 1.11.0
        "alerts": [{"key": a.key, "level": a.level, "title": a.title, "text": a.text,
                    "action": a.action.split(":", 1)[0]} for a in alerts],
        "top": [{"name": g.name, "mem": g.mem, "cpu": round(g.cpu, 1), "count": g.count, "hung": g.hung,
                 "exe": g.exe_name} for g in snap.groups[:n]],
        "psutil": tasks.psutil is not None,
    }
