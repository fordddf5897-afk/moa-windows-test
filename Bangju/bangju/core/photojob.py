"""1.20.0: 사진 고르기 한 벌 — 방주 창 [사진 고르기]와 모아(photos.* 주문)가 같은 것을 쓴다. 화면(Qt)은 모른다.

- scan()       : 사진 읽기 + 찍은 곳 이름 (예전 ui/photos_tab.PhotoScanThread.run)
- build()      : 보기(모든 사진 · 비슷한 사진 · 실패 사진 · 여행·날짜별 · AI 그림)마다 묶기 — 파일을 다시 읽지 않는다
- photo_rows·group_lines·why : 화면에 나오는 자세한 글
- check()      : 옮기기 직전에 한 번 더 — ★ 남길 사진이 그대로 있을 때만 같은 묶음의 나머지를 옮긴다
- hold_items·collect_items : 보관함으로 / 묶음 폴더로 옮길 목록
- Table        : 찾은 것을 번호로 들고 있기 (모아는 번호로만 부탁한다)
"""

from __future__ import annotations

import os
import threading
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

from bangju.core import aiimage, fmt, photos, trips, winfs
from bangju.core.journal import MoveItem

MODES = (("모든 사진", "all"), ("비슷한 사진", "similar"), ("실패 사진", "fail"), ("여행·날짜별", "trips"), ("AI 그림", "ai"))
GAPS = (("연사 (3초 안)", 3.0), ("10초 안", 10.0), ("1분 안", 60.0), ("5분 안", 300.0), ("30분 안", 1800.0),
        ("하루 안", 86400.0))
ALL_BY = (("폴더별", "folder"), ("찍은 달별", "month"), ("한 묶음", "none"))  # 1.2.2 모든 사진
AI_BY = (("작가 태그", "artist"), ("그림체 (작가 + LoRA)", "style"), ("캐릭터", "character"), ("작품", "series"),
         ("비슷한 프롬프트", "prompt"), ("만든 도구·모델", "tool"))
FOLDER_MODES = ("trips", "ai")  # 묶음을 폴더로 모을 수 있는 보기
REASON_TIP = {
    "거의 한 색": "사진 전체가 거의 한 색이에요(주머니 속·렌즈를 손가락으로 가림·바닥).",
    "거의 검정": "거의 아무것도 안 보이게 어두워요.",
    "너무 어두움": "많이 어두워요. 밤 사진이면 일부러 그런 것일 수 있어요.",
    "너무 밝음": "대부분이 하얗게 날아갔어요.",
    "흐림·흔들림": "가장자리가 거의 없을 만큼 흐려요(초점이 안 맞았거나 손이 흔들림).",
    "조금 흐림": "조금 흐려요. 하늘·안개처럼 원래 부드러운 사진일 수 있어요.",
}
REASON_ORDER = ["거의 한 색", "거의 검정", "흐림·흔들림", "너무 어두움", "너무 밝음", "조금 흐림"]
HOLD_LABEL = {"all": "사진 지우기", "similar": "비슷한 사진 지우기", "fail": "실패 사진 지우기", "trips": "사진 지우기",
              "ai": "AI 그림 지우기"}
COLLECT_LABEL = "사진 폴더로 모으기"
ARTIST_HOW = {"artist:": "artist:", "by": "by", "단부루": "단부루 작가", "배움": "다른 그림에서 artist:로 씀", "직접": "직접 넣음"}


def scan(s, root: str, subfolders: bool, cancel: Callable[[], bool] = lambda: False,
         progress: Callable[[str, int, int], None] = lambda *_: None) -> photos.ScanResult:
    """s: Settings. 멈추면 Cancelled — 그때까지 읽은 사진은 기억해 둬서 다음에 이어서 읽는다."""
    from bangju.paths import app_data_dir

    cache = photos.PhotoCache(str(app_data_dir() / "cache.db"))
    try:
        res = photos.scan(root, subfolders, cache, s.workers, s.excluded_names, s.protected_folders, s.quarantine_name,
                          cancel, progress)
        progress("찍은 곳 이름 찾는 중…", 0, 0)
        res.where = trips.locate(res.photos)  # 1.2.0
        return res
    finally:
        cache.close()


@dataclass
class ViewGroup:
    """보기마다 만든 묶음 하나 (목록의 굵은 줄)."""

    title: str
    photos: list
    keep: int | None = None  # ★ 남길 사진 (비슷한 사진)
    checks: list = field(default_factory=list)  # 사진마다 처음 체크
    info: list = field(default_factory=list)  # 사진마다 '정보' 칸 글
    folder: str = ""  # 폴더로 모을 때 폴더 이름 (여행·AI)
    tip: str = ""
    obj: object = None
    sort: tuple = ()


@dataclass
class View:
    mode: str
    groups: list[ViewGroup]
    parts: list[str]  # 위에 한 줄로 보여 줄 말들
    tagged: dict  # 경로 → aiimage.Tagged (AI 그림 보기에서만)


# ---------- 묶기 ----------
def when_text(s, p: photos.PhotoInfo) -> str:
    t, src = trips.effective_time(p, s.photo_clock_offsets)
    if t is None:
        return ""
    txt = t.isoformat(sep=" ", timespec="seconds")
    if src == "name":
        txt += " (이름)"
    elif (s.photo_clock_offsets or {}).get(trips.camera_key(p)):
        txt += " (맞춤)"
    return txt


def date_text(s, p: photos.PhotoInfo) -> str:
    """목록의 '날짜' 칸: 찍은 시각. AI 그림은 만든(고친) 때."""
    return when_text(s, p) if p.is_camera or not p.ai else datetime.fromtimestamp(p.mtime).strftime("%Y-%m-%d %H:%M")


def sort_time(s, p: photos.PhotoInfo) -> float:
    t, _src = trips.effective_time(p, s.photo_clock_offsets)
    return t.timestamp() if t else p.mtime


def similar(s, items: list, chosen: list[str]) -> list[photos.Burst]:
    """비슷한 사진 묶음. chosen: 사람이 '이 사진을 남기기'로 고른 경로들 (나중에 고른 것이 뒤) — 다시 묶어도 그대로."""
    bursts = photos.find_similar(items, float(s.photo_scene_gap), int(s.photo_similarity) / 100)
    at = {p: i for i, p in enumerate(chosen)}
    for b in bursts:
        mine = [(at[k], i) for i, p in enumerate(b.photos) if (k := winfs.norm(p.path)) in at]
        if mine:
            b.best = max(mine)[1]
    return bursts


def _all(s, res, ok, _chosen, _tagged):
    """1.2.2: 모든 사진. 묶음 안은 찍은 시각(없으면 고친 시각) 순."""
    by, root = s.photo_all_by or "folder", res.root

    def kind(p):
        if p.ai:
            a = p.ai_info
            return f"AI · {a.tool}" if a else "AI"
        return p.camera or ""

    buckets: dict[str, list] = {}
    for p in ok:
        if by == "folder":
            k = os.path.dirname(p.path)
        elif by == "month":
            t, _src = trips.effective_time(p, s.photo_clock_offsets)
            k = (t or datetime.fromtimestamp(p.mtime)).strftime("%Y-%m")
        else:
            k = ""
        buckets.setdefault(k, []).append(p)
    groups = []
    for k, ps in buckets.items():
        ps.sort(key=lambda p: (sort_time(s, p), p.path.casefold()))
        if by == "folder":
            rel = os.path.relpath(k, root) if root and winfs.norm(k).startswith(winfs.norm(root)) else k
            name = "(고른 폴더)" if rel == "." else rel
        elif by == "month":
            name = f"{k[:4]}년 {int(k[5:]):d}월"
        else:
            name = "모든 사진"
        size = sum(p.size for p in ps)
        first = sort_time(s, ps[0])
        groups.append(ViewGroup(
            f"{name} · {len(ps):,}장 · {fmt.size(size)}", ps, checks=[False] * len(ps),
            info=[kind(p) for p in ps], tip=k if by == "folder" else "",
            sort=(k.casefold() if by == "folder" else first, 0, first, len(ps), size)))
    groups.sort(key=lambda g: g.sort[0])
    n_ai = sum(1 for p in ok if p.ai)
    parts = [f"사진 {len(ok):,}장 · {fmt.size(sum(p.size for p in ok))}"]
    if n_ai:
        parts.append(f"그중 AI 그림 {n_ai:,}장")
    parts.append(f"묶음 {len(groups):,}개")
    return groups, parts


def _similar(s, _res, ok, chosen, _tagged):
    bursts = similar(s, ok, chosen)
    groups = []
    for b in bursts:
        start = b.start.strftime("%Y-%m-%d %H:%M:%S") if b.start else "?"
        cam = b.photos[0].camera
        span = b.span_seconds
        span_t = f"{span:.1f}초" if span < 60 else (f"{span / 60:.0f}분" if span < 3600 else f"{span / 3600:.1f}시간")
        groups.append(ViewGroup(
            f"{start} · {len(b.photos)}장 · {span_t} 동안" + (f" · {cam}" if cam else "")
            + f" · 지우면 {fmt.size(b.reclaimable)}",
            b.photos, keep=b.best, checks=[i != b.best for i in range(len(b.photos))],
            info=[f"{p.sharpness:,.0f}" for p in b.photos], obj=b,
            sort=(b.photos[0].taken_ts or 0.0, b.photos[b.best].sharpness, b.photos[0].taken_ts or 0.0,
                  len(b.photos), b.reclaimable)))
    parts = [f"사진 {len(ok):,}장", f"비슷한 사진 묶음 {len(bursts):,}개"]
    if bursts:
        parts.append(f"지우면 {fmt.size(sum(b.reclaimable for b in bursts))} 늘어나요")
    no_date = sum(1 for p in ok if not p.ai and not p.taken_local)
    if no_date:
        parts.append(f"찍은 날짜 없는 사진 {no_date:,}장 (묶지 않음)")
    return groups, parts


def _fail(s, _res, ok, _chosen, _tagged):
    by_reason: dict[str, list] = {}
    for p in ok:
        for reason, on in photos.failure(p):
            if not on and not s.photo_soft_blur and reason == "조금 흐림":
                continue
            by_reason.setdefault(reason, []).append((p, on))
    groups = []
    seen: set[str] = set()
    for reason in REASON_ORDER + [r for r in by_reason if r not in REASON_ORDER]:
        items = [(p, on) for p, on in by_reason.get(reason, []) if p.path not in seen]
        if not items:
            continue
        seen.update(p.path for p, _on in items)
        items.sort(key=lambda x: (x[0].taken_ts or 0, x[0].path.casefold()))
        ps = [p for p, _on in items]
        groups.append(ViewGroup(
            f"{reason} · {len(ps)}장 · {fmt.size(sum(p.size for p in ps))}", ps, checks=[on for _p, on in items],
            info=[", ".join(r for r, _c in photos.failure(p)) for p in ps],
            tip=REASON_TIP.get(reason, "") + " 체크해 둔 것은 거의 확실한 것이에요. 큰 아이콘으로 보면서 골라 주세요.",
            sort=(REASON_ORDER.index(reason) if reason in REASON_ORDER else 99, 0, 0, len(ps), sum(p.size for p in ps))))
    cams = sum(1 for p in ok if p.is_camera)
    return groups, [f"사진기·휴대폰 사진 {cams:,}장", f"실패로 보이는 사진 {len(seen):,}장"]


def _trips(s, res, ok, _chosen, _tagged):
    where = res.where or {}
    tl, meta = trips.make_trips(ok, float(s.photo_trip_gap), s.photo_clock_offsets, where)
    if s.photo_trips_only:
        tl = [t for t in tl if t.away]
    groups = []
    for t in tl:
        places = ", ".join(f"{n} {c}장" for n, c in t.places[:4])
        days = f"{t.days}일" if t.days > 1 else "하루"
        info = []
        for p in t.photos:
            w = where.get(p.path)
            info.append(f"{w[0]} ({w[2]:.0f}km)" if w else "")
        groups.append(ViewGroup(
            f"{'✈ ' if t.away else ''}{t.name} · {len(t.photos)}장 · {days} · {fmt.size(t.size)}", t.photos,
            checks=[False] * len(t.photos), info=info, folder=t.name, obj=t,
            tip=("찍은 곳: " + places) if places else "위치 정보가 있는 사진이 없어요",
            sort=(t.start.timestamp(), 0, t.start.timestamp(), len(t.photos), t.size)))
    home = meta.get("home")
    parts = [f"사진 {sum(len(t.photos) for t in tl):,}장", f"묶음 {len(tl):,}개"]
    if home:
        parts.append(f"집(가장 많이 찍은 곳): {home[0]}")
    parts.append(f"위치 있는 사진 {sum(1 for p in ok if p.path in where):,}장")
    named = sum(1 for p in ok if not p.taken_local and p.name_date and not p.ai)
    if named:
        parts.append(f"파일 이름으로 날짜를 짐작한 사진 {named:,}장")
    if meta.get("no_time"):
        parts.append(f"날짜를 모르는 사진 {meta['no_time']:,}장 (빠짐)")
    return groups, parts


def _analyses(s, items) -> dict:
    """그림마다 작가·캐릭터·작품 (1.2.1). 'artist:'로 쓴 이름은 배워서 설정에 남긴다."""
    learned = set(s.ai_artist_learned or [])
    new = {n for _p, a in items for n in aiimage.prefixed_artists(a)} - learned
    if new:
        learned |= new
        s.ai_artist_learned = sorted(learned)[-20000:]
        s.save()
    add, remove = set(s.ai_artist_add or []), set(s.ai_artist_remove or [])
    return {p.path: aiimage.analyze(a, learned, add, remove) for p, a in items}


def _ai(s, _res, ok, _chosen, tagged):
    items = [(p, p.ai_info) for p in ok if p.ai]
    items = [(p, a) for p, a in items if a]
    tagged.update(_analyses(s, items))
    by = s.photo_ai_by
    groups: list[ViewGroup] = []

    def group(title: str, folder: str, mem: list) -> ViewGroup:
        mem.sort(key=lambda x: (x[0].mtime, x[0].path.casefold()))
        ps = [p for p, _a in mem]
        info = []
        for p, a in mem:
            t = tagged.get(p.path)
            who = ", ".join((t.artists if t else a.artists)[:3])
            info.append(a.tool + (f" · {who}" if who else ""))
        return ViewGroup(f"{title} · {len(ps)}장 · {fmt.size(sum(p.size for p in ps))}", ps,
                         checks=[False] * len(ps), info=info, folder=winfs.safe_component(folder)[:80] or "AI 그림",
                         sort=(-len(ps), 0, 0, len(ps), sum(p.size for p in ps)))

    if by == "tool":
        buckets: dict[tuple, list] = {}
        for p, a in items:
            buckets.setdefault((a.tool, a.model), []).append((p, a))
        for (tool, model), mem in buckets.items():
            title = tool + (f" · {model}" if model else "")
            groups.append(group(title, title, mem))
    else:
        tg = [tagged[p.path] for p, _a in items]
        if by == "artist":
            sets = [frozenset(t.artists) for t in tg]
        elif by == "style":
            sets = [frozenset(t.artists + [f"LoRA {x}" for x in t.loras]) for t in tg]
        elif by == "character":
            sets = [frozenset(t.characters) for t in tg]
        elif by == "series":
            sets = [frozenset(t.series) for t in tg]
        else:
            sets = [frozenset(aiimage.content_tags(t.tags)) for t in tg]
        label, empty_name = {"artist": ("작가", "작가 태그 없음"), "style": ("그림체", "그림체 정보 없음"),
                             "character": ("캐릭터", "캐릭터 태그 없음"), "series": ("작품", "작품 태그 없음")}.get(
            by, ("프롬프트", "태그 없음"))
        df = Counter(t for s_ in sets for t in s_)
        for c in aiimage.cluster(sets, int(s.photo_ai_similarity) / 100, 4 if by == "prompt" else 0):
            mem = [items[i] for i in c.members]
            if by == "prompt":
                names = aiimage.group_title(sets, c.members, 5, df)
                title, folder = "프롬프트: " + ", ".join(names), ", ".join(names[:3])
            else:
                cnt = Counter(t for i in c.members for t in sets[i])
                names = [t for t, _n in sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))[:4]]
                title, folder = f"{label}: " + ", ".join(names), f"{label} " + ", ".join(names[:3])
            groups.append(group(title, folder, mem))
        empty = [(p, a) for (p, a), s_ in zip(items, sets) if not s_]
        if empty:
            groups.append(group(empty_name, empty_name, empty))
    if not s.photo_ai_singles:
        groups = [g for g in groups if len(g.photos) > 1]
    groups.sort(key=lambda g: (-len(g.photos), g.title))
    tools = Counter(a.tool for _p, a in items)
    parts = [f"AI 그림 {len(items):,}장 (" + ", ".join(f"{t} {n:,}" for t, n in tools.most_common()) + ")"
             if items else "AI 정보가 든 그림이 없어요 (캡처·SNS로 받은 그림은 정보가 지워져서 몰라요)",
             f"묶음 {len(groups):,}개"]
    return groups, parts


_BUILD = {"all": _all, "similar": _similar, "fail": _fail, "trips": _trips, "ai": _ai}


def build(s, res: photos.ScanResult, chosen: list[str] | tuple = (), names: dict[str, str] | None = None) -> View:
    """s.photo_mode 와 그 보기의 기준(s.photo_*)대로 묶는다. names: 묶음 첫 사진 경로 → 사용자가 바꾼 폴더 이름."""
    ok = [p for p in res.photos if not p.error]
    mode = s.photo_mode if s.photo_mode in _BUILD else "similar"
    tagged: dict = {}
    groups, parts = _BUILD[mode](s, res, ok, list(chosen), tagged)
    for g in groups:
        name = (names or {}).get(winfs.norm(g.photos[0].path))
        if name and g.folder:
            g.folder = name
    if res.skipped_dirs:
        parts.append(f"프로그램·게임 폴더 {len(res.skipped_dirs):,}개는 건너뜀")
    if res.errors:
        parts.append(f"열지 못한 사진 {len(res.errors):,}장")
    if not photos.enable_heif() and any(p.path.lower().endswith((".heic", ".heif")) for p in res.photos):
        parts.append("HEIC 사진을 못 읽었어요: Bangju\\.venv\\optional.installed 파일을 지우고 run.bat을 다시 실행해 주세요")
    return View(mode, groups, parts, tagged)


# ---------- 자세한 글 ----------
def group_lines(g: ViewGroup, view: View) -> list[str]:
    """묶음의 자세한 정보 (제목과 폴더 이름은 빼고)."""
    out = []
    if isinstance(g.obj, trips.Trip):
        t = g.obj
        out.append(f"{t.start:%Y-%m-%d %H:%M} ~ {t.end:%Y-%m-%d %H:%M}" + (" · 집에서 떨어진 곳(여행)" if t.away else ""))
        if t.places:
            out.append("찍은 곳: " + ", ".join(f"{n} {c}장" for n, c in t.places[:10]))
    elif view.mode == "ai":
        ts = [view.tagged[p.path] for p in g.photos if p.path in view.tagged]
        for name, cnt in (("작가", Counter(a for t in ts for a in t.artists)),
                          ("캐릭터", Counter(c for t in ts for c in t.characters)),
                          ("작품", Counter(c for t in ts for c in t.series)),
                          ("LoRA", Counter(c for t in ts for c in t.loras))):
            if cnt:
                out.append(f"{name}: " + ", ".join(f"{a} ({n})" for a, n in cnt.most_common(12)))
        tags = Counter(x for t in ts for x in aiimage.content_tags(t.tags) if not x.startswith("artist:"))
        if tags:
            out.append("많이 쓴 태그: " + ", ".join(f"{a} ({n})" for a, n in tags.most_common(20)))
    elif g.tip:
        out.append(g.tip)
    return out


def tags_of(s, p: photos.PhotoInfo, tagged: dict) -> aiimage.Tagged | None:
    a = p.ai_info
    if a is None:
        return None
    return tagged.get(p.path) or aiimage.analyze(a, set(s.ai_artist_learned or []), set(s.ai_artist_add or []),
                                                 set(s.ai_artist_remove or []))


def photo_rows(s, res: photos.ScanResult, p: photos.PhotoInfo, tagged: dict) -> list[tuple[str, str]]:
    """사진 한 장의 자세한 정보: (이름, 글)."""
    rows = [("파일", p.path), ("크기", f"{fmt.size(p.size)} · {p.width}×{p.height}" if p.width else fmt.size(p.size))]
    t, src = trips.effective_time(p, s.photo_clock_offsets)
    if t:
        how = {"exif": "사진 정보(EXIF)", "name": "파일 이름으로 짐작"}.get(src, "")
        mins = (s.photo_clock_offsets or {}).get(trips.camera_key(p), 0) if src == "exif" else 0
        rows.append(("찍은 시각", t.isoformat(sep=" ", timespec="seconds") + f" ({how}"
                     + (f", 사진기 시계 {mins:+,}분 맞춤" if mins else "") + ")"))
    if p.camera:
        rows.append(("기종", p.camera))
    w = (res.where or {}).get(p.path)
    if p.lat is not None:
        rows.append(("위치", f"{p.lat:.5f}, {p.lon:.5f}" + (f" · {w[0]} ({trips.COUNTRY_KO.get(w[1], w[1])}, "
                                                        f"{w[2]:.0f}km)" if w else "")))
    if p.brightness >= 0:
        rows.append(("선명도·밝기", f"선명도 {p.sharpness:,.0f} · 밝기 {p.brightness:.0f}/255 · 대비 {p.contrast:.0f}"))
    fails = photos.failure(p)
    if fails:
        rows.append(("실패로 본 이유", ", ".join(r for r, _c in fails)))
    a = p.ai_info
    if a:
        rows.append(("AI", a.describe() + f" (정보: {a.source})"))
        g = tags_of(s, p, tagged)
        if g.artists:
            rows.append(("작가", ", ".join(f"{n} ({ARTIST_HOW.get(g.artist_src.get(n), '')})" for n in g.artists)))
        if g.characters:
            rows.append(("캐릭터", ", ".join(g.characters)))
        if g.series:
            rows.append(("작품", ", ".join(g.series)))
        if g.texts:
            rows.append(("그림 속 글", " / ".join(g.texts)))
        if a.prompt:
            rows.append(("프롬프트", a.prompt))
        for i, ch in enumerate(a.characters, start=1):
            rows.append((f"캐릭터 {i}", ch))
        if a.negative:
            rows.append(("네거티브", a.negative))
        if g.loras:
            rows.append(("LoRA", ", ".join(g.loras)))
        extra = " · ".join(x for x in (f"시드 {a.seed}" if a.seed else "", f"단계 {a.steps}" if a.steps else "",
                                       f"샘플러 {a.sampler}" if a.sampler else "", f"CFG {a.cfg}" if a.cfg else "") if x)
        if extra:
            rows.append(("설정", extra))
    return rows


def why(g: ViewGroup, p: photos.PhotoInfo, chosen=()) -> str:
    """비슷한 사진에서 이 사진을 남기는·지우는 이유 한 줄 (모아의 카드)."""
    if g.keep is None:
        return ""
    k = g.photos[g.keep]
    most = max(x.sharpness for x in g.photos)
    if p is k:
        if winfs.norm(p.path) in chosen:
            return "직접 골라서 남겨요"
        return "가장 선명해서 남겨요" if p.sharpness >= most else "실패로 보이는 사진을 빼면 가장 선명해요"
    bad = [r for r, _c in photos.failure(p)]
    if bad:
        return "조금 흐려 보여요" if bad == ["조금 흐림"] else f"실패로 보여요 ({', '.join(bad)})"
    if k.sharpness <= 0 or p.sharpness > k.sharpness * 1.01:
        return "남길 사진보다 선명해요"
    pct = p.sharpness / k.sharpness * 100
    return "남길 사진과 선명함이 거의 같아요" if pct >= 90 else f"남길 사진보다 덜 선명해요 (선명함 {pct:.0f}%)"


def compare_rows(s, a: photos.PhotoInfo, b: photos.PhotoInfo) -> list[tuple[str, str, str, bool]]:
    """비슷한 사진 둘의 비교표: (항목, 이 사진, 비교한 사진, 다른지)."""
    def shape(p):
        return f"{p.width}×{p.height}" if p.width else "모름"

    def fails(p):
        return ", ".join(r for r, _c in photos.failure(p)) or "없음"

    rows = [("선명함", f"{a.sharpness:,.0f}", f"{b.sharpness:,.0f}"), ("찍은 시각", when_text(s, a), when_text(s, b)),
            ("해상도", shape(a), shape(b)), ("크기", fmt.size(a.size), fmt.size(b.size)),
            ("밝기", f"{a.brightness:.0f}", f"{b.brightness:.0f}"), ("흐림·어두움", fails(a), fails(b)),
            ("이름", a.name, b.name), ("폴더", os.path.dirname(a.path), os.path.dirname(b.path))]
    return [(n, x, y, x != y) for n, x, y in rows]


# ---------- 고치기 (설정만, 파일은 그대로) ----------
def artist_tags(t: aiimage.Tagged) -> list[tuple[str, bool, bool]]:
    """'작가 태그 고치기'에 보여 줄 태그: (이름, 지금 작가로 보는지, 'artist:'라서 못 바꾸는지)."""
    names = list(t.artists) + [x for x in t.tags if not x.startswith("artist:") and x not in aiimage.QUALITY
                               and not x.startswith(("year ", "rating"))]
    return [(n, n in t.artists, t.artist_src.get(n) == "artist:") for n in dict.fromkeys(names)]


def mark_artists(s, t: aiimage.Tagged, marks) -> None:
    """marks: (태그, 작가인지)들. 다른 그림에도 똑같이 쓰인다."""
    add, remove = set(s.ai_artist_add or []), set(s.ai_artist_remove or [])
    for name, on in marks:
        was = name in t.artists
        if on and not was:
            add.add(name)
            remove.discard(name)
        elif not on and was:
            remove.add(name)
            add.discard(name)
    s.ai_artist_add, s.ai_artist_remove = sorted(add), sorted(remove)
    s.save()


def set_clock(s, p: photos.PhotoInfo, real: datetime | None) -> int:
    """이 사진을 실제로 찍은 시각 → 같은 기종 사진을 모두 그만큼 옮긴다 (None = 원래대로). 몇 분 옮겼는지."""
    key = trips.camera_key(p)
    offsets = dict(s.photo_clock_offsets or {})
    mins = round((real - p.taken_dt).total_seconds() / 60) if real else 0
    if mins:
        offsets[key] = mins
    else:
        offsets.pop(key, None)
    s.photo_clock_offsets = offsets
    s.save()
    return mins


def folder_name(text: str) -> str:
    """사용자가 적은 폴더 이름을 윈도우에서 쓸 수 있게. 쓸 수 없으면 ''."""
    text = text.strip()
    return winfs.safe_component(text)[:120] if text else ""


# ---------- 옮기기 ----------
def check(picked: list[tuple[ViewGroup, photos.PhotoInfo]], keep: bool = True) -> tuple[list, list[tuple[str, str]]]:
    """(옮겨도 되는 것, [(경로, 그대로 두는 이유)]). 찾은 뒤 시간이 지났을 수 있어서, ★ 남길 사진이 없어졌거나 바뀌었으면
    그 묶음의 나머지를 옮기지 않는다 — 마지막 한 장까지 치우는 일이 없게. keep=False: 폴더로 모으기 (★과 상관없다)."""
    star: dict[str, bool | None] = {}
    go, stay = [], []
    for g, p in picked:
        k = g.photos[g.keep] if keep and g.keep is not None else None
        if k is p:
            stay.append((p.path, "★ 남길 사진이라 그대로 뒀어요."))
            continue
        if k is not None and k.path not in star:
            star[k.path] = winfs.unchanged(k.path, k.size, k.mtime)
        mine = winfs.unchanged(p.path, p.size, p.mtime)
        if mine is None:
            stay.append((p.path, "이미 없는 사진이에요."))
        elif k is not None and star[k.path] is None:
            stay.append((p.path, f"★ 남길 사진이 없어져서 그대로 뒀어요: {k.path}"))
        elif k is not None and not star[k.path]:
            stay.append((p.path, f"★ 남길 사진이 그 사이 바뀌어서 그대로 뒀어요: {k.path}"))
        elif not mine:
            stay.append((p.path, "찾은 뒤에 내용이 바뀐 사진이라 그대로 뒀어요."))
        else:
            go.append((g, p))
    return go, stay


def hold_items(mode: str, picked) -> list[MoveItem]:
    """보관함으로 옮길 목록 ([기록]에 남는 이유와 같이)."""
    label = HOLD_LABEL[mode]
    out = []
    for g, p in picked:
        if mode == "similar" and g.keep is not None:
            reason = f"{label}: ★ {g.photos[g.keep].name}을(를) 남김"
        elif mode == "fail":
            reason = f"{label}: " + ", ".join(r for r, _c in photos.failure(p))
        else:
            reason = f"{label}: {g.title}"
        out.append(MoveItem(p.path, p.size, "", reason))
    return out


def by_folder(picked, base: str) -> tuple[dict[str, list], int]:
    """(폴더 이름 → 사진들, 이미 그 폴더에 있어서 옮길 것이 없는 사진 수)."""
    out: dict[str, list] = {}
    for g, p in picked:
        out.setdefault(g.folder or "묶음", []).append(p)
    same = sum(1 for name, ps in out.items() for p in ps
               if winfs.norm(os.path.dirname(p.path)) == winfs.norm(os.path.join(base, name)))
    return out, same


def collect_items(picked, base: str) -> list[MoveItem]:
    """묶음 이름의 폴더로 옮길 목록. 이미 그 폴더에 있는 것은 빼고."""
    out = []
    for name, ps in by_folder(picked, base)[0].items():
        folder = os.path.join(base, winfs.safe_component(name))
        for p in ps:
            if winfs.norm(os.path.dirname(p.path)) != winfs.norm(folder):
                out.append(MoveItem(p.path, p.size, "", f"폴더로 모으기: {name}",
                                    dest=os.path.join(folder, os.path.basename(p.path))))
    return out


def batch_title(label: str, root: str) -> str:
    name = os.path.basename(root.rstrip(os.sep)) if root else ""
    return f"{label} - {name}" if name else label


def export(s, res: photos.ScanResult, path: str, chosen=()) -> int:
    """bangju-photos.json (여행 플래너·바탕화면 변경기용). 저장한 사진 수."""
    ok = [p for p in res.photos if not p.error]
    tl, _meta = trips.make_trips(ok, float(s.photo_trip_gap), s.photo_clock_offsets, res.where or {})
    return photos.export_json(path, res, similar(s, ok, list(chosen)), tl, s.photo_clock_offsets, res.where or {})


# ---------- 찾은 것을 번호로 ----------
class Table:
    """모아가 보는 목록. 사진마다 바뀌지 않는 번호를 주고, 옮긴 것은 빼고 보여 준다 (되돌리면 다시 나온다)."""

    def __init__(self, s, res: photos.ScanResult):
        self.lock = threading.RLock()
        self.res = res
        self.every = list(res.photos)  # 번호 = 여기서 몇 번째
        self.ids = {p.path: i for i, p in enumerate(self.every)}
        self.moved: set[str] = set()
        self.chosen: list[str] = []
        self.names: dict[str, str] = {}
        self.turn = 0  # 다시 묶을 때마다 +1 (나눠 받는 중에 바뀐 것을 알게)
        self.view = View("", [], [], {})
        self.at: dict[str, ViewGroup] = {}
        self.show(s)

    def show(self, s) -> View:
        """지금 보기와 기준(s.photo_*)대로 다시 묶는다."""
        with self.lock:
            self.moved = {p for p in self.moved if not os.path.lexists(winfs.long_path(p))}
            self.res.photos = [p for p in self.every if p.path not in self.moved]
            self.view = build(s, self.res, self.chosen, self.names)
            self.at = {p.path: g for g in self.view.groups for p in g.photos}
            self.ai = sum(1 for p in self.res.photos if p.ai)  # 이 폴더의 AI 그림 수 (다른 보기가 비었을 때 알려 주려고)
            self.turn += 1
            return self.view

    def refresh(self, s) -> None:
        """옮겼던 사진이 되돌아왔으면 다시 넣는다."""
        with self.lock:
            if any(os.path.lexists(winfs.long_path(p)) for p in self.moved):
                self.show(s)

    def find(self, n) -> tuple[ViewGroup | None, photos.PhotoInfo] | None:
        if type(n) is not int or not 0 <= n < len(self.every):
            return None
        p = self.every[n]
        return self.at.get(p.path), p

    def keep(self, s, ns: list[int]) -> None:
        """이 사진들을 남기기 (★). 나중에 고른 것이 이긴다."""
        with self.lock:
            for n in ns:
                k = winfs.norm(self.every[n].path)
                self.chosen = [c for c in self.chosen if c != k] + [k]
            self.show(s)
