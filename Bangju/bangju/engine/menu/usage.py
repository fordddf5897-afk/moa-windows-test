"""1.10.0: [용량 보기] 메뉴 — 모아 안의 용량 보기와 방주 창 [용량 보기]가 같은 주문을 쓴다.

- usage.places : 볼 곳 (드라이브 + 전에 본 폴더)과 저장된 계산 결과가 있는지
- usage.scan   : 용량 계산 (긴 일, 하나씩). 읽기만 한다. 결과는 usage/<키>.db 에 저장 (중지하면 앞 결과 그대로)
- usage.dir    : 저장된 결과에서 폴더 하나와 그 안 (큰 순서)
- usage.big    : 그 폴더 아래(하위 폴더까지) 가장 큰 파일
- usage.forget : '볼 곳' 목록에서 빼고 방주가 저장해 둔 계산 결과를 지움 (폴더·파일은 그대로)

- usage.hold_check / usage.hold (1.11.0) : 고른 폴더·파일을 보관함으로 옮겨도 되는지 보기 / 옮기기

영구 삭제 주문은 여기 없다. 옮기는 것은 계산 결과에 있는 것만, 윈도우·프로그램·기본 폴더는 막는다 (core/usagehold.py).
다시 계산하면 폴더 번호가 달라진다 → 번호로 물을 때 stamp(어느 계산 결과인지)를 같이 보내고, 다르면 reason 'stale'.
결과 파일은 물을 때마다 열고 닫는다 (윈도우에서는 열어 둔 채로 새 결과로 바꿀 수 없다).
"""

from __future__ import annotations

import os
import time
from datetime import datetime

from bangju.engine import MenuError
from bangju.engine.menu import menu

MAX_ROOTS = 10  # 기억하는 폴더 수 (방주 창과 같음)
LIST_LIMIT = 300  # 한 폴더에서 보이는 줄 (나머지 작은 것은 개수·용량만)
BIG_MAX = 100


def _when(ts: float):
    return datetime.fromtimestamp(ts).isoformat(timespec="seconds") if ts else None


def _settings():
    """설정 (화면 스레드에서만). 방주 창이 열려 있으면 창이 들고 있는 것 — 따로 저장하면 창이 나중에 덮어쓴다."""
    from bangju.engine import counter
    from bangju.settings import Settings

    c = counter.current()
    s = getattr(getattr(c, "window", None), "settings", None)
    return s if isinstance(s, Settings) else Settings.load()


def _release(root: str) -> None:
    """방주 창 [용량 보기]가 이 결과를 열어 두고 있으면 놓게 한다 (화면 스레드에서만)."""
    from bangju.engine import counter

    tab = getattr(getattr(counter.current(), "window", None), "usage", None)
    if tab is not None:
        try:
            tab.release(root)
        except RuntimeError:  # 지워진 창
            pass


def is_drive(root: str) -> bool:
    return os.path.dirname(root) == root


def remember(settings, root: str) -> None:
    """'볼 곳' 목록 맨 앞에 넣는다."""
    from bangju.core import winfs

    settings.usage_roots = ([root] + [r for r in settings.usage_roots if winfs.norm(r) != winfs.norm(root)])[:MAX_ROOTS]
    settings.save()


def drives() -> list[dict]:
    """연결된 드라이브 [{path, label, total, used, free}] (경로 순)."""
    from PySide6.QtCore import QStorageInfo

    out = []
    for v in QStorageInfo.mountedVolumes():
        if not v.isValid() or not v.isReady() or v.bytesTotal() <= 0:
            continue
        root = os.path.normpath(v.rootPath())
        if os.name != "nt" and root.startswith(("/proc", "/sys", "/dev", "/run", "/snap", "/boot")):
            continue
        out.append({"path": root, "label": v.displayName() if v.displayName() != v.rootPath() else "",
                    "total": v.bytesTotal(), "free": v.bytesFree(), "used": v.bytesTotal() - v.bytesFree()})
    out.sort(key=lambda d: d["path"].lower())
    return out


def drive_used(root: str) -> tuple[int, int] | None:
    """root가 드라이브 자체면 (전체, 사용 중)."""
    from PySide6.QtCore import QStorageInfo

    if not is_drive(root):
        return None
    info = QStorageInfo(root)
    if not info.isValid() or info.bytesTotal() <= 0:
        return None
    return info.bytesTotal(), info.bytesTotal() - info.bytesFree()


def _path(args: dict) -> str:
    p = args.get("path")
    if not isinstance(p, str) or not p.strip():
        raise MenuError("bad_args", "볼 드라이브나 폴더(path)를 알려 주세요.")
    return os.path.abspath(p)


def _open(args: dict):
    from bangju.core import usage

    root = _path(args)
    db = usage.open_saved(root)
    if db is None:
        raise MenuError("not_found", "아직 계산하지 않았어요. [용량 계산]을 눌러 주세요.", "no_result")
    want = str(args.get("stamp") or "")
    if want and want != db.stamp:
        db.close()
        raise MenuError("not_found", "그 사이 다시 계산했어요. 새 결과로 다시 보여 드릴게요.", "stale")
    return db


def _saved(root: str) -> dict | None:
    """저장된 결과 한 줄 (없으면 None)."""
    import sqlite3

    from bangju.core import usage

    db = usage.open_saved(root)
    if db is None:
        return None
    try:
        r = db.root()
        return {"scanned_at": _when(db.meta.get("scanned_at") or 0), "seconds": db.meta.get("seconds") or 0,
                "engine": db.meta.get("engine") or "disk", "size": r.size, "files": r.files, "dirs": r.dirs_total}
    except (sqlite3.Error, TypeError):
        return None
    finally:
        db.close()


# ---------------------------------------------------------------- 볼 곳
@menu("usage.places", "용량을 볼 곳")
def places(args, ctx):
    from bangju.core import winfs
    from bangju.settings import Settings

    ds = drives()
    seen = {winfs.norm(d["path"]) for d in ds}
    folders = []
    roots = Settings.load().usage_roots
    for r in roots:
        k = winfs.norm(r)
        if k in seen or not os.path.isdir(r):
            continue
        seen.add(k)
        folders.append({"path": r, "saved": _saved(r)})
    for d in ds:
        d["saved"] = _saved(d["path"])
    return {"drives": ds, "folders": folders, "last": roots[0] if roots else ""}


def _forget_args(args: dict) -> dict:
    root = _path(args)
    if is_drive(root):
        raise MenuError("bad_args", "드라이브는 늘 목록에 있어요.")
    return {"path": root}


@menu("usage.forget", "용량 보기 목록에서 빼기", main=True, pre=_forget_args,
      args={"path": "뺄 폴더 (폴더와 파일은 그대로, 저장해 둔 계산 결과만 지움)"})
def forget(args, ctx):
    from bangju.core import usage, winfs

    root = args["path"]
    job = ctx.counter.jobs.running("usage")
    if job is not None and winfs.norm(job.args.get("path") or "") == winfs.norm(root):
        raise MenuError("busy", "지금 용량을 계산하는 폴더예요. 끝나거나 중지한 뒤에 빼 주세요.")
    s = _settings()
    s.usage_roots = [r for r in s.usage_roots if winfs.norm(r) != winfs.norm(root)]
    s.save()
    _release(root)
    try:
        os.remove(usage.db_path_for(root))  # 방주가 만든 계산 결과 파일 (사용자 파일 아님)
    except OSError:
        pass
    ctx.counter.notify_changed("usage")
    return {"path": root}


# ---------------------------------------------------------------- 계산
def _scan_args(args: dict) -> dict:
    root = _path(args)
    if not os.path.isdir(root):
        raise MenuError("not_found", f"폴더를 찾을 수 없어요: {root}")
    from bangju.engine import counter

    c = counter.current()
    if c is not None and c.jobs.running("usage") is None:  # 이미 하는 중이면 시작하지 못하니 아무것도 바꾸지 않는다
        remember(_settings(), root)
        _release(root)
    return {"path": root}


@menu("usage.scan", "용량 계산", long=True, pre=_scan_args, about="path",
      args={"path": "계산할 드라이브나 폴더 (읽기만 해요)"})
def scan(args, job):
    from bangju.core import usage

    root = args["path"]
    # 진행률을 보여주려고 전체 크기를 어림한다: 지난 결과 → 드라이브 사용량 → (없으면) 맨 위 폴더 개수
    old = _saved(root)
    used = drive_used(root)
    estimate = old["size"] if old else used[1] if used else 0
    started = time.time()
    # 첫 알림은 꼭 보낸다: 방주 창이 열어 둔 결과를 놓고 '계산하는 중'으로 바뀌게
    job.progress(0, 0, "용량 계산을 시작해요…", phase="scan")

    def step(p):
        frac, text = usage.progress_state(p, estimate, time.time() - started)
        job.progress(0 if frac is None else int(frac * 1000), 0 if frac is None else 1000, text)

    meta = usage.scan(root, usage.db_path_for(root), step, job.cancelled)
    return {"path": root, "seconds": meta["seconds"], "engine": meta["engine"], "errors": meta["errors"]}


# ---------------------------------------------------------------- 결과 보기
_kb = None


def _place(path: str) -> dict | None:
    """아는 폴더면 무엇인지 (방주 창 오른쪽 패널과 같은 사전)."""
    global _kb
    from bangju.core.explain import Knowledge

    if _kb is None:
        _kb = Knowledge.load()
    m = _kb.match(os.path.join(path, "x"))
    return {"title": m[0].title, "desc": m[0].desc} if m else None


def _dir_row(d) -> dict:
    from bangju.core import usage

    kinds = sorted(([k, v[0], v[1]] for k, v in d.kinds.items() if v[0] > 0 or v[1] > 0),
                   key=lambda r: (-r[1], usage.KINDS.index(r[0]) if r[0] in usage.KINDS else 99))
    return {"type": "dir", "id": d.id, "name": d.name, "path": d.path, "size": d.size, "files": d.files,
            "dirs": d.dirs_total, "mtime": _when(d.mtime), "engine": d.engine or "", "error": d.err or "",
            "kinds": kinds}


def _num(args: dict, name: str, default: int, top: int) -> int:
    try:
        return max(1, min(int(args.get(name) or default), top))
    except (TypeError, ValueError):
        raise MenuError("bad_args", f"{name} 은 숫자여야 해요.") from None


def _pick(db, args: dict):
    """dir(번호) 또는 at(경로)로 폴더 하나."""
    did, at = args.get("dir"), args.get("at")
    if did:
        try:
            return db.dir(int(did))
        except (TypeError, ValueError):
            raise MenuError("not_found", "그 폴더는 계산 결과에 없어요.", "stale") from None
    return db.find_dir(str(at)) if at else db.root()


@menu("usage.dir", "폴더 용량 보기",
      args={"path": "계산해 둔 드라이브나 폴더", "dir": "볼 폴더 번호 (비우면 맨 위)", "at": "볼 폴더 경로 (번호 대신)",
            "stamp": "어느 계산 결과인지 (usage.dir 의 답에 있음)", "limit": f"몇 줄까지 (기본 {LIST_LIMIT})"})
def show_dir(args, ctx):
    limit = _num(args, "limit", LIST_LIMIT, 500)
    db = _open(args)
    try:
        d = _pick(db, args)
        ch = db.children(d, limit)
        rows = [_dir_row(x) for x in ch.dirs]
        rows += [{"type": "file", "name": f.name, "path": f.path, "size": f.size, "kind": f.kind,
                  "mtime": _when(f.mtime)} for f in ch.files]
        rows.sort(key=lambda r: (-r["size"], r["type"] == "file"))
        m, r = db.meta, db.root()
        used = drive_used(r.path)
        return {
            "root": r.path, "stamp": db.stamp, "scanned_at": _when(m.get("scanned_at") or 0),
            "seconds": m.get("seconds") or 0, "engine": m.get("engine") or "disk", "errors": m.get("errors") or 0,
            "cloud_files": m.get("cloud_files") or 0, "cloud_bytes": m.get("cloud_bytes") or 0,
            "drive": {"total": used[0], "used": used[1]} if used else None,
            "held": {"count": m.get("held_count") or 0, "size": m.get("held_bytes") or 0},  # 1.11.0
            "dir": {**_dir_row(d), "place": _place(d.path)},
            "trail": [{"id": t.id, "name": t.name, "path": t.path} for t in db.trail(d)],
            "rows": rows, "hidden": {"count": ch.hidden_count, "size": ch.hidden_size},
        }
    finally:
        db.close()


@menu("usage.big", "가장 큰 파일 보기",
      args={"path": "계산해 둔 드라이브나 폴더", "dir": "어느 폴더 아래에서 (번호, 비우면 맨 위)",
            "stamp": "어느 계산 결과인지", "limit": f"몇 개 (기본 10, 최대 {BIG_MAX})"})
def big(args, ctx):
    limit = _num(args, "limit", 10, BIG_MAX)
    db = _open(args)
    try:
        d = _pick(db, args)
        return {"files": [{"type": "file", "name": f.name, "path": f.path, "size": f.size, "kind": f.kind,
                           "mtime": _when(f.mtime), "dir": f.dir,
                           "folder": "" if f.dir == d.id else os.path.relpath(os.path.dirname(f.path), d.path)}
                          for f in db.largest_files(d, limit)]}
    finally:
        db.close()


# ---------------------------------------------------------------- 보관함으로 (1.11.0)
MAX_HOLD = 2000


def _hold_args(args: dict) -> dict:
    items = args.get("items")
    if not isinstance(items, list) or not items or not all(isinstance(p, str) and p.strip() for p in items):
        raise MenuError("bad_args", "옮길 폴더나 파일(items)을 골라 주세요.")
    if len(items) > MAX_HOLD:
        raise MenuError("bad_args", f"한 번에 {MAX_HOLD:,}개까지 고를 수 있어요.")
    return {**args, "path": _path(args), "items": items}


def _journal(s):
    from bangju.core.journal import Journal
    from bangju.paths import app_data_dir

    return Journal(str(app_data_dir() / "journal.db"), s.quarantine_name)


def judge_facts(settings) -> dict:
    """옮겨도 되는지 판단할 때 볼 것 (한 번 물을 때마다 새로 읽는다). 1.12.0: [파일 찾기]도 같은 것으로 판단한다."""
    global _kb
    from bangju.core import programs, usagehold
    from bangju.core.explain import Knowledge
    from bangju.engine.menu.programs import _reader

    if _kb is None:
        _kb = Knowledge.load()
    try:
        installed = programs.read_programs(_reader())
    except Exception:  # noqa: BLE001 - 설치 목록을 못 읽어도 폴더 자리로는 판단한다
        installed = []
    return {"quarantine_name": settings.quarantine_name, "protected": settings.protected_folders, "installed": installed,
            "running": usagehold.running_exes(), "kb": _kb}


def verdict_row(v) -> dict:
    return {"path": v.path, "name": os.path.basename(v.path) or v.path, "type": "dir" if v.is_dir else "file",
            "size": v.size, "files": v.files, "level": v.level, "reasons": v.reasons}


def quarantine_places(vs, settings) -> list[str]:
    from bangju.core import winfs

    return sorted({os.path.join(winfs.drive_root(v.path), settings.quarantine_name) for v in vs if v.level != "block"})


def hold_verdicts(db, vs, missing: list[str], settings, danger: bool, job, *, kind: str, title: str, why: str) -> dict:
    """판단한 것 가운데 옮길 수 있는 것을 보관함으로 ([용량 보기]·[파일 찾기]가 같이 쓴다)."""
    from bangju.core import actlog, usagehold
    from bangju.core.journal import screen_of

    def can(v) -> bool:
        return v.level != "block" and (danger or v.level != "danger")

    go = [v for v in vs if can(v)]
    skipped = [{"path": v.path, "why": " ".join(v.reasons)} for v in vs if not can(v)]
    skipped += [{"path": p, "why": "계산 결과에 없어요."} for p in missing]
    if not go:
        raise MenuError("bad_args", "옮길 수 있는 것이 없어요.\n" + "\n".join(
            f"• {os.path.basename(x['path']) or x['path']}: {x['why']}" for x in skipped[:5]), "blocked")
    j = _journal(settings)
    try:
        batch, res, moved = usagehold.move(
            db, go, j, lambda d, t: job.progress(d, t, f"보관함으로 옮기는 중… {d:,} / {t:,}"), job.cancelled,
            kind=kind, title=title, why=why)
    finally:
        j.close()
    actlog.write(f"{screen_of(kind)}에서 보관함으로: {res.ok}개 옮김, 실패 {len(res.failed)}개, 건너뜀 {len(skipped)}개 "
                 + "; ".join(f"{p} ({w})" for p, w in res.failed[:5]))
    return {"batch": batch, "ok": res.ok, "bytes": res.bytes, "moved": moved,
            "failed": [{"path": p, "why": w} for p, w in res.failed], "skipped": skipped,
            "stopped": res.ok + len(res.failed) < len(go)}


def _judge(db, settings, items: list[str]):
    """([Verdict], 결과에 없는 경로)."""
    from bangju.core import usagehold

    xs, missing = usagehold.pick(db, items)
    j = usagehold.Judge(db, **judge_facts(settings))
    return [j.verdict(x) for x in xs], missing


@menu("usage.hold_check", "보관함으로 옮겨도 되는지 보기", pre=_hold_args,
      args={"path": "계산해 둔 드라이브나 폴더", "items": "고른 폴더·파일 경로 목록 (계산 결과에 있는 것만)",
            "stamp": "어느 계산 결과인지"})
def hold_check(args, ctx):
    """읽기만. level: ok · caution(주의) · danger(위험, 따로 골라야 옮김) · block(못 옮김). reasons 는 까닭."""
    from bangju.settings import Settings

    s = Settings.load()
    db = _open(args)
    try:
        vs, missing = _judge(db, s, args["items"])
    finally:
        db.close()
    return {"items": [verdict_row(v) for v in vs], "missing": missing, "quarantine": quarantine_places(vs, s),
            "retention_days": s.retention_days}


@menu("usage.hold", "용량 보기에서 보관함으로", long=True, changes="files", group="usage", pre=_hold_args, about="path",
      args={"path": "계산해 둔 드라이브나 폴더", "items": "옮길 폴더·파일 경로 목록 (계산 결과에 있는 것만)",
            "stamp": "어느 계산 결과인지", "danger": "'위험'으로 나온 것도 옮기려면 true (아니면 건너뜀)",
            "confirmed": "사람이 확인했으면 true"})
def hold(args, job):
    """영구 삭제가 아니라 보관함으로 옮기기 ([기록]에서 되돌린다). 못 옮기는 것은 다시 확인해서 건너뛴다."""
    from bangju.settings import Settings

    s = Settings.load()
    job.progress(0, 0, "옮겨도 되는지 확인하는 중…")
    db = _open(args)
    try:
        vs, missing = _judge(db, s, args["items"])
        return hold_verdicts(db, vs, missing, s, args.get("danger") is True, job, kind="usage", title="용량 정리",
                             why="용량 보기에서 고름")
    finally:
        db.close()
        job.counter.notify_changed_later("usage")
