"""1.3.0: 메뉴 등록 — 분야별 파일이 @menu 로 자기 메뉴를 등록하고, hello 메뉴판은 이 등록에서 저절로 만든다.

메뉴 함수 모양: fn(args: dict, ctx) -> JSON으로 바꿀 수 있는 값
- ctx.progress(done, total=0, text="")  : 진행 알림 (long 메뉴만 밖으로 나감)
- ctx.cancelled() -> bool, ctx.check()  : 중지 요청 확인 (check는 중지면 예외)
- ctx.counter                            : 계산대 (main 메뉴에서 창을 다룰 때)
실패를 손님에게 알릴 때는 bangju.engine.MenuError(code, 한국어 문장).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

CHANGES = ("none", "files", "system")


@dataclass
class Item:
    cmd: str  # '분야.동작' 영어 소문자
    title: str  # 사람에게 보이는 이름 (한국어)
    func: Callable
    long: bool = False  # 오래 걸리는 일: 답은 바로 {"job": id}, 진행·결과는 진동벨로
    changes: str = "none"  # none(읽기만) | files(파일을 옮김·이름 바꿈) | system(레지스트리 등) — none이 아니면 확인 필요
    main: bool = False  # 화면 스레드에서 바로 (창을 다루는 것). 아니면 다른 스레드에서
    group: str = ""  # 같은 group의 긴 일은 하나씩 (기본: 분야 이름)
    args: dict = field(default_factory=dict)  # 인자 설명 (메뉴판용)
    pre: Callable | None = None  # 시작 전에 화면 스레드에서 인자 확인: pre(args) -> 고친 args (틀리면 MenuError → 바로 답)
    cancel: bool = True  # 1.4.0: 중간에 멈출 수 있는 긴 일인지 (되돌리기·휴지통처럼 파일마다 기록을 고치는 일은 False)
    net: bool = False  # 1.6.0: 인터넷에 묻는 일 (사용자가 켠 것만 된다)
    who: str = ""  # 1.5.0: "person" = 사람만 (영구 삭제처럼 되돌릴 수 없는 일 — AI 비서의 도구 목록에서는 뺀다)
    about: str = ""  # 1.10.0: 무엇에 대한 일인지 담은 인자 이름 (진동벨·job.list 의 about — 하던 일을 다시 찾아 붙을 때)


_items: dict[str, Item] = {}
_loaded = False


def menu(cmd: str, title: str, *, long: bool = False, changes: str = "none", main: bool = False,
         group: str | None = None, args: dict | None = None, pre: Callable | None = None, cancel: bool = True,
         who: str = "", net: bool = False, about: str = ""):
    if changes not in CHANGES:
        raise ValueError(f"changes는 {CHANGES} 중 하나: {changes}")

    def deco(fn):
        g = group if group is not None else (cmd.split(".")[0] if long else "")
        _items[cmd] = Item(cmd, title, fn, long, changes, main, g, dict(args or {}), pre, cancel, net, who, about)
        return fn

    return deco


def load() -> None:
    """분야 파일들을 불러와 등록을 마친다 (한 번만)."""
    global _loaded
    if _loaded:
        return
    _loaded = True
    from bangju.engine.menu import basic, convert, dups, gameinfo, games, health, history, junk, photos, programs, rename, rules, search, tasks, unwrap, usage  # noqa: F401 — 불러오면 @menu 로 등록된다


def items() -> dict[str, Item]:
    load()
    return _items


def card() -> list[dict]:
    """hello 메뉴판: 등록된 메뉴를 이름 순으로."""
    out = []
    for it in sorted(items().values(), key=lambda i: i.cmd):
        d = {"cmd": it.cmd, "title": it.title, "long": it.long, "changes": it.changes}
        if it.long:
            d["cancel"] = it.cancel  # 1.4.0: 긴 일만 — 중지 버튼을 보여 줄지
        if it.net:
            d["net"] = True  # 1.6.0
        if it.who:
            d["who"] = it.who  # 1.5.0
        if it.args:
            d["args"] = it.args
        out.append(d)
    return out
