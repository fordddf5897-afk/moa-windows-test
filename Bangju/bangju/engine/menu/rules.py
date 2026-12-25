"""1.22.0: [자동 분류] 메뉴 — 모아 안의 화면이 쓴다. 방주 창 [자동 분류]·매일 자동 분류와 같은 core/rulejob.py 가 일한다.

- rules.get   : 분류할 폴더와 기준, 하루 한 번 자동 분류의 상태
- rules.check : 기준 하나가 쓸 수 있는 것인지 (저장하기 전에)
- rules.save  : 분류할 폴더와 기준을 저장
- rules.reset : 처음 기본 기준으로 (지금 것은 rules.yaml.bak 으로 남김)
- rules.plan  : 기준대로 옮길 파일 미리 보기 (긴 일, 읽기만). 결과가 목록이다
- rules.run   : 미리 본 것 가운데 고른 것을 옮기기 — [기록]에서 되돌린다
- rules.auto  : 하루 한 번 자동 분류 켜기·끄기 (윈도우 작업 스케줄러)

옮길 것은 경로가 아니라 방금 미리 본 목록의 번호로 받는다. 기준 파일은 방주 창·메모장에서도 고칠 수 있어서, 저장할 때 rev(어느 때의
것인지)를 같이 받아 그 사이 바뀌었으면 거절한다 (reason 'stale').
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

from bangju.core import filetypes, rulejob, rules
from bangju.engine import MenuError
from bangju.engine.menu import menu, usage

MAX_PICK = 100_000
MAX_RULES = 300
MAX_SOURCES = 100


def default_rules() -> rules.RuleSet:
    """처음 기본 기준 (다운로드 폴더 나누기)."""
    from PySide6.QtCore import QStandardPaths

    L = QStandardPaths.StandardLocation

    def at(loc, fallback: str) -> str:
        p = QStandardPaths.writableLocation(loc)
        return os.path.normpath(p) if p else os.path.expanduser(fallback)

    return rules.default_ruleset(at(L.DownloadLocation, "~/Downloads"), at(L.PicturesLocation, "~/Pictures"),
                                 at(L.MoviesLocation, "~/Videos"), at(L.DocumentsLocation, "~/Documents"))


def _settings():
    from bangju.settings import Settings

    return Settings.load()


def _rule(r: rules.Rule) -> dict:
    return {"name": r.name, "enabled": r.enabled, "kind": r.kind, "ext": r.ext, "name_contains": r.name_contains,
            "older_than_days": r.older_than_days, "min_size_mb": r.min_size_mb, "action": r.action, "move_to": r.move_to,
            "by_taken": r.by_taken, "when": r.describe_condition(), "does": r.describe_action()}


def _state() -> dict:
    """{rev, file, error, sources, rules}. 기준 파일을 읽지 못하면 error 에 이유가 있고 목록은 비어 있다."""
    out = {"file": rules.rules_path(), "error": "", "sources": [], "rules": []}
    with rulejob.FILE_LOCK:
        try:
            rs = rules.load_or_create(default_rules())
        except rules.RuleError as e:
            out["error"] = str(e)
        except (OSError, UnicodeDecodeError) as e:
            out["error"] = f"기준 파일을 열 수 없어요: {e}"
        else:
            out["sources"] = [{"path": s.path, "subfolders": s.subfolders, "there": os.path.isdir(s.path)} for s in rs.sources]
            out["rules"] = [_rule(r) for r in rs.rules]
        out["rev"] = rulejob.rev()
    return out


@menu("rules.get", "자동 분류: 분류할 폴더와 기준")
def get(args, ctx):
    """{rev, file, error, sources: [{path, subfolders, there}], rules: [{name, enabled, kind, ext, name_contains, older_than_days, min_size_mb,
    action(move·quarantine), move_to, by_taken, when(조건을 글로), does(무엇을 하는지 글로)}], kinds: [[이름, 보이는 글]],
    auto: {available, registered, time, max, last}, plan: 마지막 미리 보기의 번호}."""
    return {**_state(), "kinds": [[k, filetypes.LABEL[k]] for k in rules.KIND_CHOICES], "auto": rulejob.auto_state(_settings()),
            "plan": _last.id if _last else ""}


def _make_rule(d, i: int = 1) -> rules.Rule:
    if not isinstance(d, dict):
        raise MenuError("bad_args", "기준(rule)의 모양이 맞지 않아요.")
    try:
        r = rules.from_dict({"rules": [{**d, "name": str(d.get("name") or "").strip() or "이름 없는 기준"}]}).rules[0]
    except rules.RuleError as e:
        raise MenuError("bad_args", re.sub(r"^rules의 1번째 (항목|기준)", f"{i}번째 기준", str(e)), "rule") from None
    if not 0 <= r.older_than_days <= 36500 or not 0 <= r.min_size_mb <= 10_000_000:
        raise MenuError("bad_args", f"'{r.name}' 기준: 날짜나 크기 숫자가 너무 크거나 작아요.", "rule")
    return r


@menu("rules.check", "기준 하나 확인하기", args={"rule": "기준 (rules.get 의 rules 하나와 같은 모양)"})
def check(args, ctx):
    """저장하기 전에. {problem("" = 괜찮음), when, does, all: 조건이 하나도 없어서 모든 파일이 걸리는지}."""
    try:
        r = _make_rule(args.get("rule"))
    except MenuError as e:
        if e.reason != "rule":
            raise
        return {"problem": re.sub(r"^'.*?' 기준: ", "", e.message).replace("(move_to)", ""), "when": "", "does": "", "all": False}
    return {"problem": rulejob.rule_problem(r, _settings()), "when": r.describe_condition(), "does": r.describe_action(),
            "all": r.describe_condition() == "모든 파일"}


def _save_args(args: dict) -> dict:
    srcs, rls = args.get("sources"), args.get("rules")
    if not isinstance(srcs, list) or not isinstance(rls, list) or not all(isinstance(s, dict) for s in srcs):
        raise MenuError("bad_args", "분류할 폴더(sources)와 기준(rules)을 모두 보내 주세요.")
    if len(srcs) > MAX_SOURCES or len(rls) > MAX_RULES:
        raise MenuError("bad_args", f"분류할 폴더는 {MAX_SOURCES}개, 기준은 {MAX_RULES}개까지 넣을 수 있어요.", "too_many")
    from bangju.core import winfs

    rs, seen = rules.RuleSet(), set()
    for s in srcs:
        p = str(s.get("path") or "")
        if not os.path.isabs(p):
            raise MenuError("bad_args", "분류할 폴더는 드라이브부터 다 적어 주세요.")
        p = os.path.normpath(p)
        if winfs.norm(p) not in seen:
            seen.add(winfs.norm(p))
            rs.sources.append(rules.Source(p, s.get("subfolders") is True))
    rs.rules = [_make_rule(r, i) for i, r in enumerate(rls, 1)]
    return {"rs": rs, "rev": str(args.get("rev") or "")}


@menu("rules.save", "자동 분류 기준 저장", changes="system", pre=_save_args,
      args={"rev": "어느 때의 기준을 고친 것인지 (rules.get 의 rev)", "sources": "[{path, subfolders}]", "rules": "기준 모두 (차례대로)",
            "confirmed": "사람이 고친 것이면 true"})
def save(args, ctx):
    """폴더와 기준을 통째로 다시 쓴다 (방주 설정 파일 하나만 바뀐다). 답은 rules.get 의 앞부분과 같다."""
    with rulejob.FILE_LOCK:
        now = _state()
        if now["error"]:
            raise MenuError("failed", "기준 파일에 문제가 있어서 저장하지 않았어요. 먼저 고치거나 기본 기준으로 되돌려 주세요.", "broken")
        if args["rev"] != now["rev"]:
            raise MenuError("bad_args", "그 사이 방주 창이나 메모장에서 기준이 바뀌었어요. 새로 읽었으니 다시 해 주세요.", "stale")
        rules.save(args["rs"])
        out = _state()
    _tell(ctx)
    return out


@menu("rules.reset", "처음 기본 기준으로 되돌리기", changes="system", args={"confirmed": "사람이 확인했으면 true"})
def reset(args, ctx):
    """지금 기준은 같은 폴더에 rules.yaml.bak 으로 남긴다."""
    rulejob.reset(default_rules())
    _tell(ctx)
    return _state()


def _tell(ctx) -> None:
    from bangju.engine import counter

    c = counter.current()
    if c is not None:
        c.notify_changed_later("rules")


# ---------------------------------------------------------------- 하루 한 번
def _auto_args(args: dict) -> dict:
    out = {"on": args.get("on"), "time": None, "max": None}
    if out["on"] not in (None, True, False):
        raise MenuError("bad_args", "on 은 true 나 false 예요.")
    if args.get("time") is not None:
        t = str(args["time"])
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t):
            raise MenuError("bad_args", "시간(time)은 12:00 처럼 적어 주세요.")
        out["time"] = t
    if args.get("max") is not None:
        if type(args["max"]) is not int or not 0 <= args["max"] <= 100_000:
            raise MenuError("bad_args", "한 번에 최대(max)는 0~100000 사이 숫자예요 (0 = 제한 없음).")
        out["max"] = args["max"]
    return out


@menu("rules.auto", "하루 한 번 자동 분류", main=True, changes="system", pre=_auto_args,
      args={"on": "true 켜기(시간 바꾸기도) · false 끄기 · 비우면 켜고 끄기는 그대로", "time": "매일 몇 시에 (HH:MM)",
            "max": "한 번에 옮길 수 있는 최대 개수. 넘으면 하나도 옮기지 않고 멈춘다 (0 = 제한 없음)", "confirmed": "사람이 확인했으면 true"})
def auto(args, ctx):
    """답은 rules.get 의 auto. 등록하면 방주를 켜 두지 않아도 그 시간에 잠깐 켜져서 분류하고 끝난다."""
    from bangju.core import schedule

    s = usage._settings()
    if args["max"] is not None:
        s.rules_auto_max = args["max"]
        s.save()
    if args["on"] is True:
        t = args["time"] or s.rules_auto_time or "12:00"
        ok, out = schedule.register(t)
        if not ok:
            raise MenuError("failed", f"등록하지 못했어요. {out}")
        s.rules_auto_time = t
        s.save()
    elif args["on"] is False:
        ok, out = schedule.unregister()
        if not ok and schedule.is_registered():
            raise MenuError("failed", f"해제하지 못했어요. {out}")
    tab = getattr(getattr(ctx.counter, "window", None), "rules", None)
    if tab is not None:  # 방주 창이 열려 있으면 거기도 맞춘다
        try:
            tab.auto_changed()
        except RuntimeError:  # 지워진 창
            pass
    ctx.counter.notify_changed("rules")
    return rulejob.auto_state(s)


# ---------------------------------------------------------------- 미리 보기
@dataclass
class _Last:
    id: str
    planned: list[rules.Planned]


_last: _Last | None = None  # 마지막으로 미리 본 것


def _plan_args(args: dict) -> dict:
    try:
        rs = rules.load_or_create(default_rules())
    except (rules.RuleError, OSError, UnicodeDecodeError):
        raise MenuError("bad_args", "기준 파일에 문제가 있어요. 먼저 고쳐 주세요.", "broken") from None
    if not rs.sources:
        raise MenuError("bad_args", "먼저 분류할 폴더를 넣어 주세요.")
    if not any(r.enabled for r in rs.rules):
        raise MenuError("bad_args", "켜 둔 기준이 없어요. 기준을 하나 이상 켜 주세요.")
    return {}


@menu("rules.plan", "기준대로 옮길 파일 미리 보기", long=True, group="rules", pre=_plan_args)
def plan(args, job):
    """읽기만. {plan, rev, about(한 줄로), skipped: [{path, why}] 통째로 건너뛴 폴더, skipped_count, bytes,
    groups: [{rule: 기준 번호, name, does, count, bytes, hold: 보관함으로 가는지}],
    items: [[번호, 경로, 크기, 바뀐 때, 기준 번호, 옮길 폴더("" = 보관함), 같은 이름이 있어 번호가 붙는지]]}."""
    global _last
    with rulejob.FILE_LOCK:
        try:
            rs, rev = rules.load(), rulejob.rev()
        except (rules.RuleError, OSError) as e:
            raise MenuError("failed", f"기준 파일을 읽지 못했어요: {e}", "broken") from None
    job.progress(0, 0, "분류할 폴더를 살펴보는 중…")
    planned, st = rulejob.make_plan(_settings(), rs, job.cancelled,
                                    lambda n, m: job.progress(0, 0, f"파일 {n:,}개를 봤고 {m:,}개를 옮길 수 있어요…"))
    planned.sort(key=lambda p: (p.rule_index, p.name.lower()))
    _last = _Last(job.id, planned)  # 다 본 뒤에만 바꾼다 (중지하면 앞의 목록 그대로)
    groups: dict[int, dict] = {}
    for p in planned:
        r = rs.rules[p.rule_index]
        g = groups.setdefault(p.rule_index, {"rule": p.rule_index, "name": r.name, "does": r.describe_action(), "count": 0, "bytes": 0,
                                             "hold": p.dest is None})
        g["count"] += 1
        g["bytes"] += p.size
    return {"plan": job.id, "rev": rev, "about": rulejob.about(st, len(planned)), "bytes": sum(p.size for p in planned),
            "skipped": [{"path": p, "why": w} for p, w in st.skipped_dirs[:60]], "skipped_count": len(st.skipped_dirs),
            "groups": list(groups.values()),
            "items": [[n, p.path, p.size, usage._when(p.mtime), p.rule_index, os.path.dirname(p.dest) if p.dest else "", p.clash]
                      for n, p in enumerate(planned)]}


# ---------------------------------------------------------------- 옮기기
def _run_args(args: dict) -> dict:
    ids = args.get("items")
    if not isinstance(ids, list) or not ids or not all(type(i) is int for i in ids):
        raise MenuError("bad_args", "고른 파일의 번호(items)를 보내 주세요.")
    if len(ids) > MAX_PICK:
        raise MenuError("bad_args", f"한 번에 {MAX_PICK:,}개까지 할 수 있어요.", "too_many")
    if _last is None or args.get("plan") != _last.id:
        raise MenuError("bad_args", "그 사이 다시 미리 봤어요. 목록을 새로 보고 골라 주세요.", "stale")
    if not all(0 <= i < len(_last.planned) for i in ids):
        raise MenuError("bad_args", "목록에 없는 번호예요.")
    return {**args, "picked": [_last.planned[i] for i in dict.fromkeys(ids)]}


@menu("rules.run", "기준대로 옮기기", long=True, changes="files", group="rules", pre=_run_args,
      args={"plan": "어느 미리 보기의 목록인지 (rules.plan 의 plan)", "items": "고른 파일의 번호", "confirmed": "사람이 확인했으면 true"})
def run(args, job):
    """옮기기 직전에 한 번 더 보고, 바뀐 파일은 건너뛴다. 덮어쓰지 않고 뒤에 번호. {batch, ok, bytes, asked, held(보관함으로 간 수), failed, failed_count}."""
    from bangju.core import actlog
    from bangju.engine.menu import history

    s, picked = _settings(), args["picked"]
    job.progress(0, 0, "그대로 있는지 확인하는 중…")
    go, stay = rulejob.check(s, picked)
    if not go:
        raise MenuError("bad_args", "옮길 수 있는 파일이 없어요. " + stay[0][1], "blocked")
    j = history._journal(s)
    try:
        batch, r = j.move_files("rules", rulejob.TITLE, rulejob.items(go),
                                lambda d, t: job.progress(d, t, f"기준대로 옮기는 중… {d:,} / {t:,}"), job.cancelled)
    finally:
        j.close()
    if r.failed:
        actlog.write(f"(계산대) 자동 분류: {len(go)}개 중 {r.ok}개, 실패 {len(r.failed)}개 "
                     + "; ".join(f"{p} ({why})" for p, why in r.failed[:5]))
    bad = {p for p, _w in r.failed}
    return {"batch": batch if r.ok else "", "ok": r.ok, "bytes": r.bytes, "asked": len(picked),
            "held": sum(1 for p in go if p.dest is None and p.path not in bad) if r.ok else 0,
            "failed": [{"path": p, "why": w} for p, w in [*r.failed, *stay][:200]], "failed_count": len(r.failed) + len(stay)}

