"""[기록] 메뉴 — 1.3.0 읽기(history.list), 1.4.0 모아 기록 화면용(파일 목록·맞추기·되돌리기·휴지통으로).

기록에서 지우기·'찾을 수 없음 → 영구 삭제로 바꾸기'는 메뉴에 없다: 방주 창 [기록]에서만 한다.
1.5.0 영구 삭제(history.purge): 주문이 와도 방주가 직접 띄우는 확인 창에서 사람이 [영구 삭제]를 눌러야만 지운다
(confirmed 를 붙여도 창은 꼭 뜬다, 기본 버튼 [취소]). 메뉴판에 who: person — AI 비서의 도구 목록에서는 뺀다.
되돌리기·휴지통으로는 파일을 옮기는 일이라 확인 필요(changes="files") — 손님이 사람에게 묻고 confirmed 를 붙인다.
둘 다 group "history" 라서 겹쳐 돌지 않고, 파일마다 기록을 고치므로 중간에 멈추지 않는다(cancel=False).
"""

from __future__ import annotations

import contextlib
import os
import time
from datetime import datetime

from bangju.engine import MenuError
from bangju.engine.menu import menu

MAX_LIST = 200  # 결과의 실패·알림 목록은 앞의 이만큼만 (개수는 따로)
MAX_SELECT = 200_000


def _settings():
    from bangju.settings import Settings

    return Settings.load()


def _journal(s=None):
    from bangju.core.journal import Journal
    from bangju.paths import app_data_dir

    s = s or _settings()
    return Journal(str(app_data_dir() / "journal.db"), s.quarantine_name)


@menu("history.list", "기록 보기", args={"limit": "최근 작업 몇 개까지 (기본 50, 최대 2000)"})
def history_list(args, ctx):
    """작업(batch) 목록과 작업마다 '지금 있는 곳'별 개수. 파일을 만지지 않는다 (맞추기는 history.verify)."""
    from bangju.core.journal import place_of, screen_of

    try:
        limit = int(args.get("limit", 50))
    except (TypeError, ValueError):
        raise MenuError("bad_args", "limit 은 숫자여야 해요.") from None
    limit = max(1, min(limit, 2000))
    s = _settings()
    j = _journal(s)
    try:
        batches = j.batches()
        held = j.held_by_drive()
        now = time.time()
        items = []
        for b in batches[:limit]:
            places: dict[str, dict] = {}
            kept = 0
            for m in j.moves(b.id):
                p = place_of(m)
                d = places.setdefault(p, {"count": 0, "size": 0})
                d["count"] += 1
                d["size"] += m.size
                if p == "held" and m.keep:
                    kept += 1
            items.append({
                "id": b.id, "created": datetime.fromtimestamp(b.created).isoformat(timespec="seconds"),
                "kind": b.kind, "screen": screen_of(b.kind), "title": b.title, "status": b.status, "files": b.file_count, "size": b.total_size,
                "active": b.active_count, "active_size": b.active_size, "held": b.held_count,
                "held_size": b.held_size, "places": places, "kept": kept, "age_days": round(b.age_days(now), 3),
            })
    finally:
        j.close()
    return {"items": items, "total_batches": len(batches), "held_by_drive": held,
            "retention_days": s.retention_days, "auto_recycle": s.auto_recycle,
            "quarantine_name": s.quarantine_name}


def _item(m) -> dict:
    from bangju.core.journal import place_of

    p = place_of(m)
    if m.is_registry:
        name = f"레지스트리: {m.src.rsplit(chr(92), 1)[-1]}" + (f" → {m.extra}" if m.action == "regvalue" else "")
    elif p == "renamed":
        name = os.path.basename(m.dst)
    else:
        name = os.path.basename(m.src)
    return {"id": m.id, "name": name, "src": m.src, "dst": m.dst, "size": m.size, "place": p, "keep": bool(m.keep),
            "note": m.note, "registry": m.is_registry, "extra": m.extra}


@menu("history.items", "기록의 파일 보기",
      args={"batch": "작업 id (history.list 의 id)", "place": "이 곳에 있는 것만 (비우면 모두)",
            "offset": "몇 번째부터 (0부터)", "limit": "몇 개 (최대 500)"})
def history_items(args, ctx):
    from bangju.core.journal import PLACES, place_of

    bid = str(args.get("batch") or "")
    if not bid:
        raise MenuError("bad_args", "작업(batch)을 알려 주세요.")
    place = str(args.get("place") or "")
    if place and place not in PLACES:
        raise MenuError("bad_args", f"'{place}' 같은 곳은 없어요.")
    try:
        offset = max(0, int(args.get("offset", 0)))
        limit = max(1, min(int(args.get("limit", 500)), 500))
    except (TypeError, ValueError):
        raise MenuError("bad_args", "offset·limit 은 숫자여야 해요.") from None
    j = _journal()
    try:
        ms = j.moves(bid)
    finally:
        j.close()
    if place:
        ms = [m for m in ms if place_of(m) == place]
    return {"batch": bid, "offset": offset, "total": len(ms), "items": [_item(m) for m in ms[offset:offset + limit]]}


@menu("history.verify", "기록을 실제 파일과 맞추기")
def history_verify(args, ctx):
    """방주 창 [기록]을 열거나 새로 고칠 때와 같은 일: 탐색기에서 직접 옮기거나 지운 것, 휴지통을 비운 것을 기록에 반영.
    파일은 건드리지 않고 기록만 고친다."""
    j = _journal()
    try:
        return {"changed": j.verify()}
    finally:
        j.close()


def _sel_args(args: dict) -> dict:
    """되돌리기·휴지통으로의 인자 확인 (일을 시작하기 전에 바로 답하려고)."""
    from bangju.core.journal import PLACES

    moves = args.get("moves") or []
    batches = args.get("batches") or []
    places = args.get("places") or []
    if not isinstance(moves, list) or not isinstance(batches, list) or not isinstance(places, list):
        raise MenuError("bad_args", "moves·batches·places 는 목록([…])이어야 해요.")
    try:
        moves = [int(x) for x in moves]
    except (TypeError, ValueError):
        raise MenuError("bad_args", "moves 는 파일 번호(숫자) 목록이어야 해요.") from None
    batches = [str(x) for x in batches if str(x)]
    bad = [p for p in places if p not in PLACES]
    if bad:
        raise MenuError("bad_args", f"'{bad[0]}' 같은 곳은 없어요.")
    if not moves and not batches:
        raise MenuError("bad_args", "고른 파일이 없어요. 목록에서 작업이나 파일을 골라 주세요.")
    if len(moves) > MAX_SELECT:
        raise MenuError("bad_args", "한 번에 고를 수 있는 파일이 너무 많아요.")
    return {**args, "moves": moves, "batches": batches, "places": [str(p) for p in places]}


def _select(j, args: dict) -> list:
    """고른 파일 (작업을 고르면 그 작업의 파일 — places 가 있으면 그 곳에 있는 것만, 방주 창 [기록]의 '보기'와 같음)."""
    from bangju.core.journal import place_of

    rows, seen = [], set()
    for m in j.moves_by_ids(args["moves"]) if args["moves"] else []:
        if m.id not in seen:
            seen.add(m.id)
            rows.append(m)
    places = set(args["places"])
    for bid in args["batches"]:
        for m in j.moves(bid):
            if m.id not in seen and (not places or place_of(m) in places):
                seen.add(m.id)
                rows.append(m)
    return rows


def _result(res, asked: int) -> dict:
    return {
        "asked": asked, "ok": res.ok, "bytes": res.bytes,
        "failed": [{"path": p, "why": w} for p, w in res.failed[:MAX_LIST]], "failed_count": len(res.failed),
        "notes": [{"path": p, "why": w} for p, w in res.notes[:MAX_LIST]], "notes_count": len(res.notes),
    }


@menu("history.restore", "되돌리기", long=True, changes="files", group="history", cancel=False, pre=_sel_args,
      args={"moves": "되돌릴 파일 번호 목록", "batches": "되돌릴 작업 id 목록",
            "places": "작업을 고를 때 이 곳에 있는 파일만 (비우면 모두)", "confirmed": "사람이 확인했으면 true"})
def history_restore(args, ctx):
    """고른 파일을 원래 위치로 (보관함이나 다른 폴더에 있는 것만 — 방주 창 [되돌리기]와 같은 주방 함수)."""
    j = _journal()
    try:
        ms = [m for m in _select(j, args) if m.state == "moved"]
        if not ms:
            raise MenuError("bad_args", "되돌릴 파일이 없어요. 보관함이나 다른 폴더에 있는 파일만 되돌릴 수 있어요.\n"
                                        "휴지통에 있는 파일은 윈도우 휴지통에서 [복원]하면 보관함으로 돌아와요.")
        text = "원래 위치로 되돌리는 중"
        ctx.progress(0, len(ms), text)
        res = j.restore_moves(ms, lambda d, t: ctx.progress(d, t, text))
    finally:
        j.close()
    return _result(res, len(ms))


@contextlib.contextmanager
def _com_thread():
    """윈도우: 이 스레드에서 셸(휴지통 보내기)을 쓰기 전에 COM 을 켠다 (다른 스레드에서 도는 긴 일이라)."""
    if os.name != "nt":
        yield
        return
    import ctypes

    hr = ctypes.windll.ole32.CoInitializeEx(None, 0x2)  # COINIT_APARTMENTTHREADED
    try:
        yield
    finally:
        if hr in (0, 1):  # S_OK · S_FALSE 일 때만 짝을 맞춘다
            ctypes.windll.ole32.CoUninitialize()


@menu("history.recycle", "휴지통으로 보내기", long=True, changes="files", group="history", cancel=False, pre=_sel_args,
      args={"moves": "보낼 파일 번호 목록", "batches": "보낼 작업 id 목록",
            "places": "작업을 고를 때 이 곳에 있는 파일만 (비우면 모두)", "confirmed": "사람이 확인했으면 true"})
def history_recycle(args, ctx):
    """보관함에 있는 파일만 윈도우 휴지통으로 (방주 창 [휴지통으로]와 같은 주방 함수). 영구 삭제는 하지 않는다."""
    from bangju.core import actlog
    from bangju.core.journal import place_of

    j = _journal()
    try:
        sel = _select(j, args)
        ms = [m for m in sel if place_of(m) == "held"]
        if not ms:
            places = {place_of(m) for m in sel}
            if "bin" in places:
                why = "고른 파일은 이미 휴지통에 있어요. 영구 삭제(Shift+Delete)로 지울 수 있어요."
            elif places & {"moved_out", "renamed"}:
                why = "자동 분류로 옮기거나 이름만 바꾼 파일은 지운 게 아니라서 휴지통으로 보내지 않아요."
            else:
                why = "보관함에 있는 파일을 골라 주세요."
            raise MenuError("bad_args", why)
        ctx.progress(0, 0, "휴지통으로 보내는 중")
        with _com_thread():
            r = j.recycle_moves(ms)
    finally:
        j.close()
    actlog.write(f"(계산대) 휴지통으로 보내기: {len(ms)}개 중 {r.ok}개, 실패 {len(r.failed)}개 "
                 + "; ".join(f"{p} ({why})" for p, why in r.failed[:5]))
    return _result(r, len(ms))


def _purge_text(ms) -> str:
    """방주 창 [기록] 영구 삭제 확인 창과 같은 글."""
    from bangju.core import fmt
    from bangju.core.journal import place_of

    n_held = sum(1 for m in ms if place_of(m) == "held")
    n_bin = len(ms) - n_held
    size = sum(m.size for m in ms)
    where = " · ".join(t for t in (f"보관함에서 {n_held:,}개" if n_held else "",
                                   f"휴지통에서 {n_bin:,}개" if n_bin else "") if t)
    text = (f"파일 {len(ms):,}개({fmt.size(size)})를 영구 삭제할까요?\n({where})\n\n"
            "영구 삭제한 파일은 휴지통에도 남지 않아서 되돌릴 수 없어요.\n"
            "기록은 지우지 않고 '영구 삭제'로 남겨요.")
    if any(m.is_registry for m in ms):
        text += "\n\n레지스트리 백업(.reg)도 지워져서, 그 레지스트리는 더 이상 되돌릴 수 없어요."
    return text


@menu("history.purge", "영구 삭제", long=True, changes="files", group="history", cancel=False, pre=_sel_args,
      who="person",
      args={"moves": "지울 파일 번호 목록", "batches": "지울 작업 id 목록",
            "places": "작업을 고를 때 이 곳에 있는 파일만 (비우면 모두)", "confirmed": "사람이 확인했으면 true",
            "확인 창": "방주가 직접 확인 창을 띄운다 — 사람이 [영구 삭제]를 눌러야만 지운다"})
def history_purge(args, ctx):
    """보관함·휴지통에 있는 파일을 영구 삭제 (방주 창 [기록]과 같은 주방 함수 Journal.purge_moves).
    결과의 declined 가 true 면 사람이 [취소]를 눌렀거나 창을 띄울 수 없어서 아무것도 지우지 않은 것."""
    from bangju.core import actlog
    from bangju.core.journal import place_of

    j = _journal()
    try:
        sel = _select(j, args)
        ms = [m for m in sel if place_of(m) in ("held", "bin")]
        if not ms:
            places = {place_of(m) for m in sel}
            if places & {"moved_out", "renamed"}:
                why = "자동 분류로 옮기거나 이름만 바꾼 파일은 지운 게 아니라서 영구 삭제하지 않아요."
            elif "purged" in places:
                why = "고른 파일은 이미 영구 삭제했어요."
            elif "missing" in places:
                why = "'찾을 수 없음' 파일은 이미 없어요. '영구 삭제'로 바꾸기는 방주 창 [기록]에서 할 수 있어요."
            else:
                why = "보관함이나 휴지통에 있는 파일을 골라 주세요."
            raise MenuError("bad_args", why)
        ids = [m.id for m in ms]
        ctx.progress(0, 0, "방주 확인 창에서 골라 주세요")
        counter = getattr(ctx, "counter", None)
        ans = counter.ask_person({"title": "영구 삭제", "text": _purge_text(ms), "yes": "영구 삭제", "no": "취소"}) \
            if counter is not None else {"answer": False, "error": "no_ui"}
        if not ans.get("answer"):
            actlog.write(f"(계산대) 영구 삭제: {len(ms)}개 — 지우지 않음 "
                         f"({'확인 창을 띄울 수 없음: ' + ans['error'] if ans.get('error') else '사람이 취소'})")
            out = _result(_Nothing(), len(ms))
            out["declined"] = True
            out["why"] = ("방주 확인 창을 띄울 수 없어서 지우지 않았어요." if ans.get("error")
                          else "취소해서 아무것도 지우지 않았어요.")
            return out
        # 창이 떠 있는 동안 바뀌었을 수 있으니 다시 읽는다
        ms = [m for m in j.moves_by_ids(ids) if place_of(m) in ("held", "bin")]
        ctx.progress(0, 0, "영구 삭제하는 중")
        j.log = actlog.write
        actlog.write(f"(계산대) 영구 삭제 시작: {len(ms)}개 (사람이 방주 확인 창에서 [영구 삭제])")
        with _com_thread():
            r = j.purge_moves(ms)
    finally:
        j.close()
    actlog.write(f"(계산대) 영구 삭제: {len(ms)}개 중 {r.ok}개, 실패 {len(r.failed)}개 "
                 + "; ".join(f"{p} ({why})" for p, why in r.failed[:5]))
    out = _result(r, len(ms))
    out["declined"] = False
    return out


class _Nothing:
    ok = 0
    bytes = 0
    failed: list = []
    notes: list = []
