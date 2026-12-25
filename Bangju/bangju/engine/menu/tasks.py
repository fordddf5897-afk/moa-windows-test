"""1.16.0: [작업 관리] 메뉴 — 모아 안의 화면이 쓴다. 방주 창 [작업 관리]와 같은 core/tasks.py · core/startup.py 가 일한다.

- tasks.list        : 실행 중인 프로그램 (앱별로 묶어서, 읽기만). 보는 동안 몇 초마다 부른다
- tasks.info        : 하나 자세히 (프로세스·창 제목·명령줄)
- tasks.end         : 끝내기. 창이 있으면 '닫기'를 보내고 5초까지 기다린다. 안 꺼진 것은 left 로 돌려준다 (강제로 끝내지 않는다)
- tasks.kill        : 강제로 끝내기. 방금 tasks.end 로도 안 꺼진 것만 받는다. who: person — AI 비서의 도구 목록에서는 뺀다
- tasks.mark        : '필요 없음' 표시 (방주 설정에만 적는다)
- tasks.startup     : 시작할 때 켜지는 프로그램 (읽기만)
- tasks.startup_set : 켜지게·안 켜지게 (등록은 그대로 두고 윈도우의 켜짐·꺼짐 표시만 바꾼다)

윈도우 핵심과 방주는 끝내지 않는다. 모아와, 모아 화면을 그리는 WebView2 도 (모아에서 끝내면 모아가 꺼지니까) 여기서는 막는다.
"""

from __future__ import annotations

import os
import threading
import time

from bangju.engine import MenuError
from bangju.engine.menu import menu, usage
from bangju.engine.menu.health import groups_now

CLOSE_SECONDS = 5.0  # '닫기'를 보낸 뒤 기다리는 시간 (방주 창과 같음)
AGAIN_SECONDS = 3.0  # 스스로 다시 켜지는지 보는 시간
ASKED_SECONDS = 600  # tasks.kill 은 이 안에 tasks.end 를 했던 것만
STARTUP_SECONDS = 60
MOA = ("moa launcher.exe", "moa-launcher.exe")
WEBVIEW = "msedgewebview2.exe"

_asked: dict[str, float] = {}
_startup: dict = {"at": -1e9, "map": {}}
_lock = threading.Lock()


def _need_psutil() -> None:
    from bangju.core import tasks

    if not tasks.available():
        raise MenuError("failed", "작업 관리에 필요한 구성 요소(psutil)가 없어요. 방주 폴더의 run.bat을 한 번 켜면 설치해요.", "no_psutil")


def _locks(groups) -> dict[str, str]:
    """끝내지 않는 것 → 이유."""
    from bangju.core import tasks

    moa = {p.pid for g in groups if g.exe_name.lower() in MOA for p in g.procs}
    out = {}
    for g in groups:
        name = g.exe_name.lower()
        if not g.can_end:
            out[g.key] = tasks.SAFETY_TEXT[g.safety]
        elif name in MOA:
            out[g.key] = "지금 쓰고 있는 모아예요. 끄려면 트레이 아이콘 우클릭 → 종료를 눌러 주세요."
        elif name == WEBVIEW and any(p.ppid in moa for p in g.procs):
            out[g.key] = "모아 화면도 이것으로 그려요. 여기서 끝내면 모아도 꺼져서 막아 뒀어요. 꼭 끝내야 하면 방주 창 [작업 관리]에서 해 주세요."
    return out


def _startup_map(fresh: bool = False) -> dict[str, bool]:
    """exe(정규화) → 시작할 때 켜지는지. 자주 바뀌지 않으니 1분마다 읽는다."""
    from bangju.core import startup

    with _lock:
        if fresh or time.monotonic() - _startup["at"] > STARTUP_SECONDS:
            _startup["map"] = {os.path.normcase(e.exe): e.enabled for e in startup.list_entries() if e.exe}
            _startup["at"] = time.monotonic()
        return _startup["map"]


@menu("tasks.list", "실행 중인 프로그램 보기")
def tasks_list(args, ctx):
    """{memory, rows: [{key, name, exe, path, desc, safety, mem, cpu, count, windows, hung, unneeded, startup, lock, kind}]} (메모리 큰 순서).
    kind = 'app'(창이 떠 있음)·'back'(백그라운드)·'windows'(윈도우 프로세스) — 윈도우 작업 관리자의 나누기와 같게 (1.17.0).
    startup = 'on'·'off'·'' (시작할 때 켜지는지), lock = 끝내지 않는 이유 ('' = 끝낼 수 있음)."""
    from bangju.core import tasks
    from bangju.settings import Settings

    _need_psutil()
    groups, memory = groups_now()
    locks, boot = _locks(groups), _startup_map()
    unneeded = {x.lower() for x in Settings.load().task_unneeded}
    rows = []
    for g in groups:
        on = boot.get(os.path.normcase(g.exe)) if g.exe else None
        rows.append({"key": g.key, "name": g.name, "exe": g.exe_name, "path": g.exe, "desc": g.desc, "safety": g.safety,
                     "mem": g.mem, "cpu": round(g.cpu, 1), "count": g.count, "windows": g.windows, "hung": g.hung,
                     "unneeded": g.exe_name.lower() in unneeded, "startup": "" if on is None else "on" if on else "off",
                     "lock": locks.get(g.key, ""), "kind": g.kind})
    return {"memory": memory, "rows": rows, "safety": {k: [tasks.SAFETY_NAMES[k], tasks.SAFETY_TEXT[k]] for k in tasks.SAFETY_NAMES}}


def _keys_args(args: dict) -> dict:
    keys = args.get("items")
    if not isinstance(keys, list) or not keys or len(keys) > 500 or not all(isinstance(k, str) and k for k in keys):
        raise MenuError("bad_args", "고른 프로그램(items)을 tasks.list 의 key 로 보내 주세요.")
    return {**args, "items": list(dict.fromkeys(keys))}


@menu("tasks.info", "프로그램 하나 자세히", args={"key": "tasks.list 의 key"})
def tasks_info(args, ctx):
    from bangju.core import tasks

    _need_psutil()
    groups, _memory = groups_now()
    g = next((g for g in groups if g.key == args.get("key")), None)
    if g is None:
        raise MenuError("not_found", "이미 꺼진 프로그램이에요.")
    procs = []
    for p in sorted(g.procs, key=lambda p: -p.mem)[:100]:
        cmd = ""
        try:
            cmd = " ".join(tasks.psutil.Process(p.pid).cmdline())[:400]
        except Exception:  # noqa: BLE001 — 권한이 없거나 그 사이 꺼짐
            pass
        procs.append({"pid": p.pid, "title": p.title, "name": p.name, "mem": p.mem, "cpu": round(p.cpu, 1), "hung": p.hung, "cmd": cmd})
    return {"key": g.key, "name": g.name, "company": g.company, "file_desc": g.file_desc, "path": g.exe, "count": g.count,
            "safety_text": tasks.SAFETY_TEXT[g.safety], "procs": procs}


def _pick(keys: list[str]):
    """고른 것 → (끝낼 것, 막힌 것 [{name, why}], 끝내면 안 되는 pid)."""
    from bangju.core import tasks

    _need_psutil()
    groups, _memory = groups_now()
    locks = _locks(groups)
    want = [g for g in groups if g.key in keys]
    can = [g for g in want if g.key not in locks]
    protect = {p.pid for g in groups if g.key in locks for p in g.procs} | tasks.self_pids()
    if want and not can:
        raise MenuError("bad_args", locks[want[0].key], "locked")
    return can, [{"name": g.name, "why": locks[g.key]} for g in want if g.key in locks], protect


def _answer(done, left, blocked) -> dict:
    from bangju.core import actlog, tasks

    closed, failed, again = done
    if closed or failed or again:
        actlog.write(f"(계산대) 프로그램 끝내기: 닫음 {', '.join(g.name for g in closed) or '-'} · 못 닫음 {len(failed)} · 다시 켜짐 {len(again)}")
    return {"closed": [g.name for g in closed], "failed": [{"key": g.key, "name": g.name, "why": why} for g, why in failed],
            "again": [g.name for g in again], "again_text": tasks.AGAIN_TEXT if again else "",
            "left": [{"key": g.key, "name": g.name} for g in left], "blocked": blocked,
            "admin": any("권한" in why for _g, why in failed)}


def _until(seconds: float, gone) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end and not gone():
        time.sleep(0.2)


@menu("tasks.end", "프로그램 끝내기", long=True, changes="system", group="tasks", cancel=False, pre=_keys_args,
      args={"items": "끝낼 프로그램 (tasks.list 의 key 목록)", "confirmed": "사람이 확인했으면 true"})
def tasks_end(args, job):
    """{closed, failed, again: 스스로 다시 켜진 것, left: 닫기를 보냈는데 아직 안 꺼진 것 (tasks.kill 로 다시 물어볼 것), blocked, admin}."""
    from bangju.core import tasks

    can, blocked, protect = _pick(args["items"])
    if not can:
        return _answer(([], [], []), [], blocked)
    started, why = time.time(), {}
    bare = [p.pid for g in can if g.windows == 0 for p in g.procs]
    shown = [g for g in can if g.windows > 0]
    if bare:
        job.progress(0, 0, "끝내는 중…")
        _ok, failed = tasks.terminate(bare, protect)
        why.update(dict(failed))
    if shown:
        pids = [p.pid for g in shown for p in g.procs if p.pid not in protect]
        tasks.close_windows(pids)
        job.progress(0, 0, "'닫기'를 보냈어요. 꺼지는지 기다리는 중…")
        _until(CLOSE_SECONDS, lambda: not tasks.alive(pids))
    left = [g for g in shown if tasks.alive([p.pid for p in g.procs])]
    now = time.monotonic()
    for g in left:
        _asked[g.key] = now
    done = [g for g in can if g not in left]
    if done:
        job.progress(0, 0, "다시 켜지는지 보는 중…")
        time.sleep(max(0.0, AGAIN_SECONDS - (time.time() - started)))
    return _answer(tasks.outcome(done, started, why), left, blocked)


def _kill_args(args: dict) -> dict:
    a = _keys_args(args)
    now = time.monotonic()
    if not all(now - _asked.get(k, -1e9) <= ASKED_SECONDS for k in a["items"]):
        raise MenuError("bad_args", "먼저 [끝내기]로 닫기를 보낸 뒤에, 안 꺼진 것만 강제로 끝낼 수 있어요.", "not_asked")
    return a


@menu("tasks.kill", "강제로 끝내기", long=True, changes="system", group="tasks", cancel=False, who="person", pre=_kill_args,
      args={"items": "tasks.end 의 left 로 돌아온 것의 key 목록", "confirmed": "사람이 한 번 더 확인했으면 true"})
def tasks_kill(args, job):
    """저장하지 않은 것은 사라진다. 모양은 tasks.end 와 같다 (left 는 비어 있음)."""
    from bangju.core import tasks

    can, blocked, protect = _pick(args["items"])
    if not can:
        return _answer(([], [], []), [], blocked)
    job.progress(0, 0, "강제로 끝내는 중…")
    started = time.time()
    _ok, failed = tasks.terminate([p.pid for g in can for p in g.procs], protect)
    time.sleep(max(0.0, AGAIN_SECONDS - (time.time() - started)))
    done = tasks.outcome(can, started, dict(failed))
    for g in can:
        _asked.pop(g.key, None)
    return _answer(done, [], blocked)


@menu("tasks.mark", "'필요 없음' 표시", main=True,
      args={"exes": "실행 파일 이름 목록 (tasks.list 의 exe)", "on": "표시할지 지울지"})
def tasks_mark(args, ctx):
    exes = args.get("exes")
    if not isinstance(exes, list) or not exes or not all(isinstance(x, str) and x.strip() for x in exes) or type(args.get("on")) is not bool:
        raise MenuError("bad_args", "exes 는 실행 파일 이름 목록, on 은 true·false 예요.")
    names = {x.strip().lower() for x in exes}
    s = usage._settings()
    s.task_unneeded = [x for x in s.task_unneeded if x.lower() not in names] + (sorted(names) if args["on"] else [])
    s.save()
    return {"unneeded": len(s.task_unneeded)}


# ---------------------------------------------------------------- 시작할 때 켜지는 프로그램
def _lock_of(e, admin: bool) -> str:
    return "policy" if e.policy else "admin" if e.machine and not admin else ""


@menu("tasks.startup", "시작할 때 켜지는 프로그램 보기")
def tasks_startup(args, ctx):
    """{admin, rows: [{id, name, desc, path, command, where, on, running, again, lock: ''·'admin'·'policy'}]}.
    again = 방주가 껐는데 그 프로그램이 스스로 다시 켠 것. lock = admin: 모든 사용자용이라 관리자 권한이 있어야 바꾼다."""
    from bangju.core import startup, tasks
    from bangju.core.uninstall import is_admin
    from bangju.settings import Settings

    admin, mine_off = is_admin(), set(Settings.load().startup_off)
    running = {os.path.normcase(g.exe) for g in groups_now()[0] if g.exe} if tasks.available() else set()
    entries = startup.list_entries()
    return {"admin": admin, "rows": [
        {"id": e.ident, "name": e.display, "desc": startup.about(e), "path": e.exe, "command": e.command, "where": e.where,
         "on": e.enabled, "running": bool(e.exe) and os.path.normcase(e.exe) in running,
         "again": e.enabled and e.ident in mine_off, "lock": _lock_of(e, admin)} for e in entries]}


@menu("tasks.startup_set", "시작할 때 켜지게·안 켜지게", changes="system", main=True,
      args={"items": "tasks.startup 의 id 목록", "on": "켜지게 할지", "confirmed": "사람이 확인했으면 true"})
def tasks_startup_set(args, ctx):
    """등록은 그대로 두고 윈도우 작업 관리자의 '시작 앱'과 같은 표시만 바꾼다. {changed, failed: [{id, name, why}]}."""
    from bangju.core import startup
    from bangju.core.uninstall import is_admin

    ids, on = _keys_args(args)["items"], args.get("on")
    if type(on) is not bool:
        raise MenuError("bad_args", "on 은 true·false 예요.")
    by_id = {e.ident: e for e in startup.list_entries()}
    admin, go, failed = is_admin(), [], []
    for i in ids:
        e = by_id.get(i)
        lock = _lock_of(e, admin) if e else ""
        if e is None:
            failed.append({"id": i, "name": i.split("|", 1)[-1], "why": "목록에 없어요. 그 사이 지워졌을 수 있어요."})
        elif lock:
            failed.append({"id": i, "name": e.display, "why": "회사·학교 정책으로 정해져 있어서 바꿀 수 없어요." if lock == "policy"
                           else "모든 사용자용이라 관리자 권한이 있어야 바꿀 수 있어요."})
        elif e.enabled != on:
            go.append((e, on))
    s = usage._settings()
    bad, s.startup_off = startup.apply(go, s.startup_off)
    s.save()
    _startup["at"] = -1e9
    failed += [{"id": e.ident, "name": e.display, "why": why} for e, why in bad]
    return {"changed": len(go) - len(bad), "failed": failed}
