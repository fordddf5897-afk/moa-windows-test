"""1.3.0: 계산대 기본 메뉴 — 살아 있는지, 창 띄우기, 도는 일 보기·중지, 나눠 받기, 엔진 끄기.
(hello 는 계산대가 직접 답한다: counter.Counter.hello_card)"""

from __future__ import annotations

import os

from PySide6.QtCore import QTimer

from bangju.engine import MenuError
from bangju.engine.menu import menu

TABS = ("usage", "search", "dup", "folders", "photos", "rules", "rename", "convert", "tasks", "programs", "games",
        "history")

# 1.10.0: 창을 열면서 폴더 하나로 바로 할 일 (탐색기 오른쪽 클릭 메뉴와 같은 이름) → 그 일이 있는 화면
FOLDER_ACTIONS = {"dup": "dup", "unwrap-in": "folders", "junk": "folders", "photos": "photos", "usage": "usage"}
# 1.12.0: 모아의 [파일 찾기]에서 고른 것을 방주 창으로 — 여러 파일 넘기기 · 압축파일 안 보기 · 찾던 것 이어서 보기
SEND_ACTIONS = {"rename": "rename", "convert": "convert"}
MAX_SEND = 2000


@menu("ping", "살아 있는지 보기", main=True)
def ping(args, ctx):
    c = ctx.counter
    return {"tab": c.current_tab(), "window": c.window_visible()}


@menu("show", "방주 창 열기", main=True,
      args={"tab": f"열 화면 (비우면 지금 화면): {' · '.join(TABS)}",
            "program": "[프로그램 지우기]에서 골라 보여 줄 프로그램 (programs.find 의 key, 1.9.0)",
            "action": f"폴더 하나로 바로 할 일 (path 와 같이, 1.10.0): {' · '.join(FOLDER_ACTIONS)} / "
                      f"고른 파일들로 할 일 (paths 와 같이, 1.12.0): {' · '.join(SEND_ACTIONS)} / "
                      "archive (path = 압축파일, 안 보기) · search (text·path 로 [파일 찾기])",
            "path": "그 폴더 (archive 면 압축파일)", "paths": "고른 파일·폴더 경로 목록", "text": "찾을 이름"})
def show(args, ctx):
    action = str(args.get("action") or "")
    if action in SEND_ACTIONS:
        return _show_send(ctx, action, args.get("paths"))
    if action in ("archive", "search"):
        return _show_search(ctx, action, str(args.get("path") or ""), str(args.get("text") or ""))
    if action:
        return _show_folder(ctx, action, str(args.get("path") or ""))
    tab = str(args.get("tab") or "")
    if tab and tab not in TABS:
        raise MenuError("bad_args", f"'{tab}' 화면은 없어요.")
    key = str(args.get("program") or "")
    r = ctx.counter.show_window("programs" if key else tab)
    if key:
        win = ctx.counter.window
        return {"tab": r.get("tab", ""), "window": True, "found": bool(win) and win.programs.show_program(key)}
    return {"tab": r.get("tab", ""), "window": True}


def _show_folder(ctx, action: str, path: str) -> dict:
    """1.10.0: 창을 띄우고 그 폴더로 할 일을 연다 (예: 용량 보기에서 고른 폴더 → [중복 찾기])."""
    if action not in FOLDER_ACTIONS:
        raise MenuError("bad_args", f"'{action}' 은(는) 폴더로 할 수 있는 일이 아니에요.")
    if not path or not os.path.isdir(path):
        raise MenuError("not_found", "그 폴더를 찾을 수 없어요. 옮겼거나 지웠을 수 있어요.")
    r = ctx.counter.show_window(FOLDER_ACTIONS[action])
    ctx.counter.window.handle_legacy("open", f"{action} {path}")  # 답을 먼저 보내고 잠깐 뒤에 연다
    return {"tab": r.get("tab", ""), "window": True}


def _show_send(ctx, action: str, paths) -> dict:
    """1.12.0: 고른 파일을 [이름 바꾸기]·[파일 변환]에 넣는다 (방주 창 [파일 찾기]의 '…로 보내기'와 같다)."""
    if not isinstance(paths, list) or not paths or not all(isinstance(p, str) for p in paths):
        raise MenuError("bad_args", "보낼 파일(paths)을 골라 주세요.")
    if len(paths) > MAX_SEND:
        raise MenuError("bad_args", f"한 번에 {MAX_SEND:,}개까지 보낼 수 있어요.")
    there = [os.path.normpath(p) for p in paths if os.path.isabs(p) and os.path.exists(p)]
    if not there:
        raise MenuError("not_found", "그 파일을 찾을 수 없어요. 옮겼거나 지웠을 수 있어요.")
    r = ctx.counter.show_window(SEND_ACTIONS[action])
    win = ctx.counter.window
    QTimer.singleShot(50, win, lambda: win._send_paths(action, there))  # 답을 먼저 보내고 넣는다
    return {"tab": r.get("tab", ""), "window": True, "count": len(there)}


def _show_search(ctx, action: str, path: str, text: str) -> dict:
    """1.12.0: 방주 창 [파일 찾기]를 찾던 그대로 연다 / 압축파일 안을 연다."""
    from bangju.core import archive_view

    path = os.path.normpath(path) if path else ""
    if action == "archive" and not (os.path.isfile(path) and archive_view.is_archive(path)):
        raise MenuError("not_found", "그 압축파일을 찾을 수 없어요. 옮겼거나 지웠을 수 있어요.")
    if action == "search" and path and not os.path.isdir(path):
        path = ""
    r = ctx.counter.show_window("search")
    tab = ctx.counter.window.search
    QTimer.singleShot(50, tab, (lambda: tab.browse_archive(path)) if action == "archive" else (lambda: tab.look(text, path)))
    return {"tab": r.get("tab", ""), "window": True}


@menu("job.list", "도는 일 보기", main=True)
def job_list(args, ctx):
    return {"jobs": ctx.counter.jobs.listing()}


@menu("job.cancel", "일 중지", main=True, args={"job": "중지할 일 (job.list 의 job)"})
def job_cancel(args, ctx):
    jid = str(args.get("job") or "")
    if not jid:
        raise MenuError("bad_args", "중지할 일(job)을 알려 주세요.")
    return {"job": jid, "cancelled": ctx.counter.jobs.cancel(jid)}


@menu("job.page", "긴 결과 나눠 받기", main=True,
      args={"result_id": "job.done 결과의 result_id", "offset": "몇 번째부터 (0부터)", "limit": "몇 개 (최대 500)"})
def job_page(args, ctx):
    try:
        offset = int(args.get("offset", 0))
        limit = int(args.get("limit", 500))
    except (TypeError, ValueError):
        raise MenuError("bad_args", "offset·limit 은 숫자여야 해요.") from None
    return ctx.counter.jobs.page(str(args.get("result_id") or ""), offset, limit)


@menu("engine.quit", "창 없는 방주 끄기", main=True)
def engine_quit(args, ctx):
    c = ctx.counter
    if c.window_visible():
        raise MenuError("busy", "방주 창이 열려 있어요. 창을 닫으면 같이 꺼져요.")
    if c.jobs.busy():
        raise MenuError("busy", "아직 하는 일이 있어요. 끝나거나 중지한 뒤에 다시 해 주세요.")
    QTimer.singleShot(200, c, c.quit_engine)  # 답을 먼저 보내고 끈다
    return {"quitting": True}
