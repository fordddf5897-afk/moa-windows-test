"""1.19.0: 중복 찾기 한 벌 — 방주 창 [중복 찾기]와 모아(dups.* 주문)가 같은 것을 쓴다. 화면(Qt)은 모른다.

- scan()     : 파일 모으기 → 똑같은 파일 → 비슷한 영상·이미지·소리 → 소리 비교 → 안전도 (예전 ui/workers.ScanThread.run)
- regroup()  : 유사도 기준만 바꿔서 다시 묶기 (파일을 다시 읽지 않는다)
- group_title·sim_text·move_reason : 화면과 [기록]에 나오는 글
- check()    : 옮기기 직전에 한 번 더 — 남길 파일이 그 자리에 그대로 있을 때만 나머지를 옮긴다
- Table      : 찾은 것을 번호로 들고 있기 (모아는 번호로만 부탁한다)
"""

from __future__ import annotations

import copy
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from bangju.core import audiocheck, audiofine, cachedb, dupes, explain, filetypes, fmt, mediainfo, scanner, similar, winfs
from bangju.core.dupes import DuplicateGroup
from bangju.core.hashing import HashCache

MB = 1024 * 1024
Progress = Callable[[str, int, int], None]  # (글, 값, 최대) — 최대 0 = 얼마나 남았는지 모름
STOPPED_EARLY = "검사를 중지했어요. 파일 목록을 모으던 중이라 아직 비교한 파일이 없어요."


@dataclass
class ScanOutcome:
    result: dupes.DupResult  # 완전 중복 결과 (다시 묶을 때 쓴다)
    groups: list[DuplicateGroup]  # 화면에 보여줄 그룹 (완전 중복 + 비슷한 것)
    stats: scanner.ScanStats
    risks: dict[str, explain.RiskAssessment]
    files_compared: int
    entries: list[scanner.FileEntry]
    features: dict
    notes: list[str]
    compare: str
    stopped: bool = False  # 1.1: 중간에 멈춰서 거기까지 찾은 것만
    audio: dict = None  # 1.1: 경로 → audiocheck.AudioInfo (다시 묶을 때 쓴다)
    fine: dict = None  # 1.1.11: (남길 대표, 이 대표) → audiofine.FineResult (다시 묶을 때 쓴다)


def assess_all(groups, kb, recent_days) -> dict[str, explain.RiskAssessment]:
    risks = {}
    for g in groups:
        for i, f in enumerate(g.files):
            risks[f.path] = explain.assess(f, g, i == g.keeper, kb, recent_days)
    return risks


def _cache_db() -> str:
    from bangju.paths import app_data_dir

    return str(app_data_dir() / "cache.db")


LABELS = {
    "images": "비슷한 이미지 비교 준비 중",
    "probe": "영상 길이·해상도 읽는 중",
    "frames": "영상 장면 뽑는 중",
    "audio_probe": "소리 파일 길이 읽는 중",
    "audio_fp": "비슷한 소리 비교 준비 중",
}


def scan(s, roots: list[str], kind_key: str, min_size: int, kb: explain.Knowledge, compare: str = "exact",
         threshold: float = 0.9, cancel: Callable[[], bool] = lambda: False, progress: Progress = lambda *_: None,
         where: Callable[[str], None] = lambda _p: None, only: str = "") -> ScanOutcome:
    """s: Settings. 파일 목록을 모으다 멈추면 Cancelled, 그 뒤에 멈추면 거기까지 찾은 것을 stopped=True 로 준다.
    only: 이 파일과 같은 것만 (다른 묶음은 만들지 않는다)."""
    mediainfo.USE_GPU = s.frames_gpu
    db = _cache_db()
    kinds = filetypes.SCAN_KINDS[kind_key][1]
    if only:
        kind = filetypes.kind_of(only)
        kinds, min_size = (None if kind == "other" else {kind}), 0
    opts = scanner.ScanOptions(
        roots=roots, kinds=kinds, min_size=min_size, excluded_folders=s.excluded_folders,
        excluded_names=s.excluded_names, protected_folders=s.protected_folders, quarantine_name=s.quarantine_name,
    )
    last = [0.0]

    def on_collect(n: int, d: str):
        now = time.monotonic()
        if now - last[0] < 0.2:
            return
        last[0] = now
        progress(f"파일 목록을 모으는 중… {n:,}개 확인", 0, 0)
        if d:
            where(d)

    try:
        entries, stats = scanner.collect_files(opts, cancel, on_collect)
    except scanner.Cancelled:
        raise scanner.Cancelled(STOPPED_EARLY) from None
    if only:
        me = next((e for e in entries if winfs.norm(e.path) == winfs.norm(only)), None)
        if me is None:
            entries = []
        elif compare == "exact":
            entries = [e for e in entries if e.size == me.size]
    progress(f"파일 {len(entries):,}개를 비교해요…", 0, 0)

    def on_dup(phase: str, done: int, total: int):
        if phase == "partial":
            progress(f"빠른 비교(앞·중간·뒤) 중… {done:,} / {total:,}", done, max(total, 1))
        else:
            progress(f"내용 전체 비교 중… {fmt.size(done)} / {fmt.size(total)}", done // MB, max(total // MB, 1))

    cache = HashCache(db)
    try:
        res = dupes.find_exact_duplicates(entries, cache, s.workers, s.preferred_folders, on_dup, cancel,
                                          current=where, partial_ok=True)
    finally:
        cache.close()
    stopped = res.stopped

    groups, features, notes, audio, fine = res.groups, {}, [], {}, {}
    if compare == "similar" and not stopped:
        flags: dict = {}

        def on_sim(phase: str, done: int, total: int):
            n_cached = flags.get("cached", {}).get(phase, 0)
            extra = (f" (저장해 둔 {n_cached:,}개는 다시 안 뽑아요)"
                     if phase in ("frames", "audio_fp") and n_cached else "")
            progress(f"{LABELS[phase]}… {done:,} / {total:,}{extra}", done, max(total, 1))

        reps = similar.representatives(res.groups, entries)
        fcache = similar.FeatureCache(db)
        try:
            features, notes = similar.compute_features(reps, fcache, s.workers, on_sim, cancel, current=where, flags=flags)
        finally:
            fcache.close()
        stopped = bool(flags.get("stopped"))
        groups = similar.build_groups(res.groups, entries, features, threshold, s.preferred_folders)
        if s.compare_audio and not stopped and any(g.kind == "similar" for g in groups):
            acache = audiocheck.AudioCache(db)
            try:
                audiocheck.check_groups(
                    groups, acache, s.workers,
                    lambda d, t: progress(f"비슷한 영상의 소리 비교 중… {d:,} / {t:,}", d, max(t, 1)),
                    cancel, current=where)
            except scanner.Cancelled:
                stopped = True
            finally:
                acache.close()
            for g in groups:
                audio.update(g.audio)
        if not stopped and any(audiofine.can_refine(g) for g in groups):
            # 1.1.11: 묶인 짝만 소리를 처음부터 끝까지 맞댄다 (효과음·더빙이 다른 판 가려내기)
            # 1.1.12: '소리 정밀 검사'를 켰을 때만 새로 잰다. 꺼져 있으면 예전에 잰 결과(cache.db)만 쓴다
            compute = bool(s.compare_audio and s.fine_audio)
            fcache2 = audiofine.FineCache(db)
            comparer = audiofine.Comparer(fcache2, compute=compute, cancel=cancel, current=where)
            label = "소리 정밀 검사 중(처음부터 끝까지 맞대 보기)…" if compute else "저장해 둔 소리 정밀 검사 결과 보는 중…"
            try:
                groups, split = audiofine.refine_groups(
                    groups, comparer, s.preferred_folders, s.workers if compute else 1,
                    lambda d, t: progress(f"{label} {d:,} / {t:,} 묶음", d, max(t, 1)))
            finally:
                fcache2.close()
            fine = comparer.known
            if cancel():
                stopped = True
            if split:
                notes = list(notes) + [f"소리를 끝까지 맞대 보고 다른 녹음(효과음·대사가 다른 판)을 따로 나눠 "
                                       f"묶음 {split}개가 늘었어요"]
    if only:
        groups = [g for g in groups if any(winfs.norm(f.path) == winfs.norm(only) for f in g.files)]
    risks = assess_all(groups, kb, s.recent_days)
    if not stopped and not only:  # 검사한 폴더 안에서 없어진 파일의 저장 정보는 지운다
        try:
            from bangju.paths import app_data_dir

            seen = {winfs.norm(e.path) for e in entries}
            cachedb.prune(db, roots, seen)
            cachedb.prune_thumbs(str(app_data_dir() / "thumbs"))  # 60일 넘게 안 본 썸네일
        except Exception:  # noqa: BLE001 - 정리 실패는 검사 결과와 상관없다
            pass
    return ScanOutcome(res, groups, stats, risks, len(entries), entries, features, notes, compare, stopped, audio, fine)


def regroup(out: ScanOutcome, moved: set[str], threshold: float, preferred: list[str]) -> list[DuplicateGroup]:
    """저장해 둔 특징으로 새 기준에 맞춰 다시 묶는다 (파일을 다시 읽지 않는다)."""
    exact = []
    for g in out.result.groups:
        files = [f for f in g.files if f.path not in moved]
        if len(files) >= 2:
            keep = g.files[g.keeper].path
            k = next((i for i, f in enumerate(files) if f.path == keep), 0)
            exact.append(type(g)(g.gid, g.size, g.digest, files, k, g.keep_reason))
    entries = [e for e in out.entries if e.path not in moved]
    groups = similar.build_groups(exact, entries, out.features, threshold, preferred)
    if out.audio:  # 1.1: 소리 비교 결과는 다시 묶어도 그대로 쓴다 (새로 묶인 파일은 소리를 안 봄)
        for g in groups:
            if g.kind == "similar":
                g.audio = {f.path: out.audio[f.path] for f in g.files if f.path in out.audio}
    if out.fine:  # 1.1.11: 끝까지 맞댄 결과도 (새로 생긴 짝은 다시 재지 않는다)
        groups, _n = audiofine.refine_groups(groups, audiofine.Comparer(known=out.fine, compute=False), preferred, 1)
    return groups


# ---------- 글 ----------
def about_text(out: ScanOutcome) -> str:
    """검사가 끝났을 때의 한 줄 (방주 창과 모아가 같게)."""
    st = out.stats
    parts = [f"파일 {st.files_seen:,}개 확인, 그중 {out.files_compared:,}개 비교"]
    if st.game_dirs:
        parts.append(f"게임 폴더 {len(st.game_dirs)}개 건너뜀")
    if st.skipped_cloud:
        parts.append(f"OneDrive 온라인 전용 {st.skipped_cloud:,}개 건너뜀")
    errors = st.errors + out.result.errors
    if errors:
        parts.append(f"읽지 못한 것 {len(errors):,}개")
    parts += out.notes
    if out.result.cached:
        parts.append(f"저장해 둔 검사 정보로 {out.result.cached:,}개는 다시 안 읽었어요")
    text = " · ".join(parts)
    if out.stopped:
        text = "중간에 멈춰서 여기까지 찾은 것만 보여요 (아직 다 확인하지 못한 파일은 빠졌어요). " + text
    return text


def what_text(g: DuplicateGroup) -> str:
    if g.kind == "similar":
        return {"video": "비슷한 영상", "image": "비슷한 이미지", "audio": "비슷한 소리"}.get(  # 1.1.10: 소리
            g.files[g.keeper].kind, "비슷한 파일")
    return "그룹"


def group_title(g: DuplicateGroup) -> str:
    if g.kind == "similar":
        return f"{what_text(g)} {g.gid} · {len(g.files)}개 · 늘어날 공간 {fmt.size(g.reclaimable)}"
    return f"그룹 {g.gid} · {len(g.files)}개 · 각 {fmt.size(g.size)} · 늘어날 공간 {fmt.size(g.reclaimable)}"


def sim_text(g: DuplicateGroup, f, is_keeper: bool) -> str:
    if is_keeper:
        return "기준"
    if g.same_as_keeper(f.path):
        return "완전 같음"
    text = f"{g.sims.get(f.path, 0) * 100:.0f}%"
    rel = audiocheck.relation_for(g, f.path)  # 1.1: 소리가 다르면 같이 적는다
    if rel and rel.short:
        text += " · " + rel.short
    return text


def move_reason(g: DuplicateGroup, f) -> str:
    keep = g.files[g.keeper].path
    if g.same_as_keeper(f.path):
        return f"완전 중복 · 남길 파일: {keep}"
    return f"비슷한 파일 (유사도 {g.sims.get(f.path, 0) * 100:.0f}%) · 남길 파일: {keep}"


# ---------- 자세한 이유 · 두 파일 비교 (1.19.1: 방주 창 [나란히 비교]와 모아의 '자세히' 칸이 같이 쓴다) ----------
def _values(g: DuplicateGroup, f, info: list[tuple[str, str]]) -> dict[str, str]:
    d = {"크기": fmt.size(f.size)}
    feat = g.feature(f.path)
    if feat and feat.width:
        d["해상도"] = f"{feat.width}×{feat.height}"
    if feat and feat.kind == "video" and feat.duration:
        d["길이"] = fmt.duration(feat.duration)
    if feat and feat.bitrate:
        d["비트레이트"] = f"{feat.bitrate / 1_000_000:.1f} Mbps"
    for k, v in info:
        if k in ("해상도", "길이", "비트레이트") and k in d:
            continue
        d[k] = v
    audio = getattr(g, "audio", {}) or {}
    if f.path in audio and audio[f.path] is not None:
        d["소리"] = audio[f.path].describe()
    d["수정한 날짜"] = fmt.when(f.mtime)
    d["위치"] = f.folder
    return d


def compare_rows(g: DuplicateGroup, a, b, info_a=(), info_b=()) -> list[tuple[str, str, str, bool]]:
    """[(항목, a의 값, b의 값, 다른지)]. info_*: mediainfo.probe 가 준 것."""
    ra, rb = _values(g, a, list(info_a)), _values(g, b, list(info_b))
    out = []
    for k in dict.fromkeys([*ra, *rb]):
        va, vb = ra.get(k, "—"), rb.get(k, "—")
        out.append((k, va, vb, va != vb and k != "위치"))
    return out


def compare_lines(g: DuplicateGroup, a, b) -> list[str]:
    """두 파일이 얼마나 같은지 (표 위에 적는 말)."""
    if g.same_as_keeper(a.path) and g.same_as_keeper(b.path) or g.kind == "exact":
        return ["두 파일은 바이트까지 똑같아요."]
    keeper = g.files[g.keeper]
    if b.path != keeper.path:
        return []
    sim = 1.0 if a.path == keeper.path or g.same_as_keeper(a.path) else g.sims.get(a.path, 0.0)
    out = [f"남길 파일과 유사도: {sim * 100:.0f}%"]
    rel = audiocheck.relation_for(g, a.path)
    if rel and rel.verdict != "unknown":
        out.append(rel.text)
    return out


def _probe(f) -> list[tuple[str, str]]:
    if f.kind not in ("image", "video", "audio"):
        return []
    try:
        return [(k, v) for k, v in mediainfo.probe(f.path, f.kind) if not k.endswith(" 정보")]  # '영상 정보: ffmpeg가 없어…' 는 뺀다
    except Exception:  # noqa: BLE001 — 읽지 못해도 이유는 보여 준다
        return []


def details(g: DuplicateGroup, f, risk: explain.RiskAssessment, quarantine_name: str) -> dict:
    """왜 같은 파일로 봤는지, 왜 저 파일을 남기는지, 왜 안전·주의인지, 지우면 어떻게 되는지 + 남길 파일과의 비교표.
    남길 파일이면 묶음의 다음 파일과 비교한다."""
    keeper = g.files[g.keeper]
    mine = f.path == keeper.path
    other = next((x for x in g.files if x.path != f.path), None) if mine else keeper
    ex = explain.explain(f, g, mine, risk, quarantine_name)
    impact = "남길 파일이라 지우지 않아요. 다른 파일을 남기고 싶으면 그 파일의 ★을 누르세요." if mine else ex.impact
    rows = compare_rows(g, f, other, _probe(f), _probe(other)) if other else []
    return {"why": ex.why, "reasons": [] if mine else risk.reasons, "impact": impact, "other": other.path if other else "",
            "keep": g.keep_reason, "places": [f"{p.title} — {p.desc}" for p in risk.places],
            "rows": [list(r) for r in rows]}


# ---------- 옮기기 직전에 한 번 더 ----------
def check(picked: list[tuple[DuplicateGroup, scanner.FileEntry]]) -> tuple[list, list[tuple[str, str]]]:
    """(옮겨도 되는 것, [(경로, 그대로 두는 이유)]). 찾은 뒤 시간이 지났을 수 있어서, 남길 파일이 없어졌거나 바뀌었으면
    나머지를 옮기지 않는다 — 마지막 하나까지 치우는 일이 없게."""
    keep: dict[str, bool | None] = {}
    go, stay = [], []
    for g, f in picked:
        k = g.files[g.keeper]
        if f.path == k.path:
            stay.append((f.path, "남길 파일이라 그대로 뒀어요."))
            continue
        if k.path not in keep:
            keep[k.path] = winfs.unchanged(k.path, k.size, k.mtime)
        mine = winfs.unchanged(f.path, f.size, f.mtime)
        if mine is None:
            stay.append((f.path, "이미 없는 파일이에요."))
        elif keep[k.path] is None:
            stay.append((f.path, f"남길 파일이 없어져서 그대로 뒀어요: {k.path}"))
        elif not keep[k.path]:
            stay.append((f.path, f"남길 파일이 그 사이 바뀌어서 그대로 뒀어요: {k.path}"))
        elif not mine:
            stay.append((f.path, "찾은 뒤에 내용이 바뀐 파일이라 그대로 뒀어요."))
        else:
            go.append((g, f))
    return go, stay


# ---------- 찾은 것을 번호로 ----------
@dataclass
class Table:
    """모아가 보는 목록. 파일마다 바뀌지 않는 번호를 주고, 옮긴 것은 빼고 보여 준다 (되돌리면 다시 나온다)."""

    out: ScanOutcome
    kb: explain.Knowledge
    recent_days: int
    threshold: float
    groups: list[DuplicateGroup] = field(default_factory=list)
    risks: dict[str, explain.RiskAssessment] = field(default_factory=dict)
    moved: set[str] = field(default_factory=set)
    paths: list[str] = field(default_factory=list)

    def __post_init__(self):
        self.lock = threading.RLock()
        self.ids: dict[str, int] = {}
        self.at: dict[str, DuplicateGroup] = {}
        self._put(self.out.groups, self.out.risks)

    def _put(self, groups, risks):
        self.groups, self.risks = groups, risks
        self.at = {f.path: g for g in groups for f in g.files}
        for p in self.at:
            if p not in self.ids:
                self.ids[p] = len(self.paths)
                self.paths.append(p)

    def live(self) -> list[DuplicateGroup]:
        """지금 보여 줄 묶음 (옮긴 파일은 빼고, 둘 이상 남은 것만). 되돌려서 다시 생긴 파일은 다시 넣는다."""
        with self.lock:
            self.moved = {p for p in self.moved if not os.path.lexists(winfs.long_path(p))}
            if not self.moved:
                return self.groups
            shown = []
            for g in self.groups:
                keep = g.files[g.keeper].path
                files = [f for f in g.files if f.path not in self.moved]
                if len(files) == len(g.files):
                    shown.append(g)
                elif len(files) >= 2 and keep not in self.moved:
                    c = copy.copy(g)
                    c.files, c.keeper = files, next(i for i, f in enumerate(files) if f.path == keep)
                    shown.append(c)
            return shown

    def find(self, n: int) -> tuple[DuplicateGroup, scanner.FileEntry] | None:
        if not 0 <= n < len(self.paths):
            return None
        g = self.at.get(self.paths[n])
        return (g, next(f for f in g.files if f.path == self.paths[n])) if g else None

    def set_keeper(self, n: int) -> DuplicateGroup | None:
        with self.lock:
            hit = self.find(n)
            if hit is None:
                return None
            g, f = hit
            g.keeper = g.files.index(f)
            g.keep_reason = "직접 골랐어요."
            if g.kind == "similar":
                similar.recompute_sims(g)
            for i, x in enumerate(g.files):
                self.risks[x.path] = explain.assess(x, g, i == g.keeper, self.kb, self.recent_days)
            return g

    def regroup(self, threshold: float, preferred: list[str]):
        with self.lock:
            groups = regroup(self.out, set(), threshold, preferred)
            self._put(groups, assess_all(groups, self.kb, self.recent_days))
            self.threshold = threshold
