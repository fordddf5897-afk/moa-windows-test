"""비슷한 영상·이미지 찾기 (화질·형식만 다른 같은 내용).

영상
 1) ffprobe로 길이·해상도·비트레이트를 읽는다.
 2) 길이가 거의 같은 영상(±1초 또는 0.5%)이 있는 것만, 10/30/50/70/90% 지점 장면 5개를
    32×32 흑백으로 뽑아 지각 해시(pHash)를 만든다.
 3) 거의 단색인 장면(검은 화면 등)은 서로 다른 영상도 똑같아 보이므로 비교에서 뺀다.
    비교할 수 있는 장면이 3개 미만이면 비슷하다고 판단하지 않는다.
 4) 장면별 유사도의 평균이 기준 이상이고, 가장 덜 닮은 장면도 기준에서 12%p 안쪽이면 같은 영상으로 본다.
이미지
 - 이미지 하나의 지각 해시를 비교한다. 단색 이미지는 빼고, 가로세로 비율이 많이 다르면 묶지 않는다.

계산한 특징은 cache.db의 features 표에 저장해서, 다음 검사부터는 바뀐 파일만 다시 계산한다.
유사도 기준을 바꾸면 저장된 특징으로 다시 묶기만 하므로 바로 결과가 바뀐다.
"""

from __future__ import annotations

import json
import math
import os
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Callable

from bangju.core import fmt, keeper, mediainfo, winfs
from bangju.core.dupes import DuplicateGroup, _run_parallel
from bangju.core.rowcache import RowCache
from bangju.core.scanner import Cancelled, FileEntry
from bangju.paths import find_tool

POSITIONS = (0.1, 0.3, 0.5, 0.7, 0.9)
FLAT_VARIANCE = 25.0  # 픽셀 밝기 분산이 이보다 작으면 '거의 단색'
MIN_FRAMES = 3
WORST_MARGIN = 0.12

ProgressFn = Callable[[str, int, int], None]


@dataclass
class MediaFeatures:
    kind: str  # video | image | audio (1.1.1)
    width: int = 0
    height: int = 0
    duration: float = 0.0
    bitrate: int = 0
    hashes: list = field(default_factory=list)  # 장면별 지각 해시 (단색·실패는 None)

    @property
    def pixels(self) -> int:
        return self.width * self.height

    def informative(self) -> int:
        return sum(1 for h in self.hashes if h is not None)

    def describe(self) -> str:
        parts = []
        if self.width and self.height:
            parts.append(f"{self.width}×{self.height}")
        if self.kind in ("video", "audio") and self.duration:
            parts.append(fmt.duration(self.duration))
        if self.kind == "audio" and self.bitrate:
            parts.append(f"{self.bitrate // 1000:,} kbps")
        return " · ".join(parts)


# ---------- 지각 해시 ----------
_N = 32
_COS = [[math.cos((2 * x + 1) * u * math.pi / (2 * _N)) for x in range(_N)] for u in range(8)]


def phash32(gray: bytes) -> int | None:
    """32×32 흑백 픽셀 → 64비트 지각 해시. 거의 단색이면 None."""
    if len(gray) < _N * _N:
        return None
    px = list(gray[: _N * _N])
    mean = sum(px) / len(px)
    var = sum((p - mean) ** 2 for p in px) / len(px)
    if var < FLAT_VARIANCE:
        return None
    rows = [px[r * _N:(r + 1) * _N] for r in range(_N)]
    row_dct = [[sum(c * v for c, v in zip(_COS[u], row)) for u in range(8)] for row in rows]
    coef = [sum(_COS[v][y] * row_dct[y][u] for y in range(_N)) for v in range(8) for u in range(8)]
    med = sorted(coef[1:])[len(coef[1:]) // 2]
    bits = 0
    for i, c in enumerate(coef):
        if c > med:
            bits |= 1 << i
    return bits


def image_features(path: str) -> MediaFeatures | None:
    try:
        from PIL import Image, ImageOps

        from bangju.core import photos

        photos.enable_heif()  # 아이폰 HEIC 사진도 비교할 수 있게

        with Image.open(winfs.long_path(path)) as im:
            w, h = im.size
            try:
                im.draft("L", (128, 128))  # JPEG는 작게 풀어서 빠르게
            except Exception:  # noqa: BLE001
                pass
            im = ImageOps.exif_transpose(im)
            gray = im.convert("L").resize((_N, _N), Image.Resampling.LANCZOS).tobytes()
    except Exception:  # noqa: BLE001 - 열 수 없는 이미지는 비교에서 뺀다
        return None
    return MediaFeatures("image", w, h, hashes=[phash32(gray)])


def video_probe(path: str) -> MediaFeatures | None:
    n = mediainfo.video_numbers(path)
    if not n or n["duration"] <= 0:
        return None
    return MediaFeatures("video", n["width"], n["height"], n["duration"], n["bitrate"])


def video_frames(path: str, f: MediaFeatures) -> MediaFeatures:
    grays = mediainfo.video_gray32_multi(path, [f.duration * pos for pos in POSITIONS])  # 1.1: ffmpeg 한 번에
    f.hashes = [phash32(g) if g else None for g in grays]
    return f


def ffmpeg_available() -> bool:
    return bool(find_tool("ffmpeg") and find_tool("ffprobe"))


# ---------- 비교 ----------
@dataclass
class Match:
    score: float  # 0~1
    frames: int  # 비교한 장면 수
    worst: float


def compare(a: MediaFeatures, b: MediaFeatures) -> Match:
    if a.kind != b.kind:
        return Match(0.0, 0, 0.0)
    sims = [
        1 - (ha ^ hb).bit_count() / 64
        for ha, hb in zip(a.hashes, b.hashes)
        if ha is not None and hb is not None
    ]
    if not sims:
        return Match(0.0, 0, 0.0)
    return Match(sum(sims) / len(sims), len(sims), min(sims))


def is_match(a: MediaFeatures, b: MediaFeatures, threshold: float) -> tuple[bool, Match]:
    m = compare(a, b)
    if a.kind == "video":
        ok = m.frames >= MIN_FRAMES and m.score >= threshold and m.worst >= threshold - WORST_MARGIN
    elif a.kind == "audio" and (is_short_audio(a) or is_short_audio(b)):
        # 1.1.10: 짧은 소리는 통째 지문 하나라서 화면의 기준을 그대로, 90%보다 낮추지 않는다
        ok = is_short_audio(a) and is_short_audio(b) and m.frames >= 1 and m.score >= max(threshold, SHORT_MIN)
    elif a.kind == "audio":  # 1.1.1: 소리 그림 지문은 형식을 바꾸면 조금 달라져서 기준을 낮춰 본다 (1.1.10: 10%p → 5%p)
        ok = m.frames >= 2 and m.score >= audio_threshold(threshold)
    else:
        ok = m.frames >= 1 and m.score >= threshold and _aspect_close(a, b)
    return ok, m


AUDIO_MARGIN = 0.05
SHORT_AUDIO = 6.0  # 1.1.10: 이보다 짧은 소리는 통째로 지문 하나 (audiocheck.whole_hash)
SHORT_MIN = 0.90
SHORT_WINDOW = 0.25  # 짧은 소리는 길이 차이가 이 안(초)인 것만 견준다 (MP3·AAC 앞뒤 빈칸은 0.1초 안쪽)


def is_short_audio(f: MediaFeatures) -> bool:
    return f.kind == "audio" and 0 < f.duration < SHORT_AUDIO


def _audio_window(d: float) -> float:
    return SHORT_WINDOW if d < SHORT_AUDIO else _duration_window(d)


def audio_threshold(threshold: float) -> float:
    """비슷한 소리 기준: 화면의 '유사도 기준'보다 5%p 낮게 (90% → 85%), 75% 아래로는 안 내린다.

    1.1.10 윈도우 점검: 형식만 다른 같은 노래·말소리 91~100%, 다른 노래·다른 글 51~69%, 그런데 서로 다른
    윈도우 알람 소리 두 개(Alarm06·07)가 77~80%라 80% 기준에서는 묶였다 → 85%로."""
    return max(0.75, threshold - AUDIO_MARGIN)


def _aspect_close(a: MediaFeatures, b: MediaFeatures) -> bool:
    if not (a.width and a.height and b.width and b.height):
        return True
    ra, rb = a.width / a.height, b.width / b.height
    # 90도 돌린 사진(EXIF 회전)도 같은 사진으로 본다
    return min(abs(ra - rb), abs(ra - 1 / rb)) / max(ra, rb) <= 0.1


def _duration_window(d: float) -> float:
    return max(1.0, d * 0.005)


# ---------- 특징 캐시 ----------
class FeatureCache(RowCache):
    TABLE = "features"
    COLS = ("key", "size", "mtime", "kind", "width", "height", "duration", "bitrate", "hashes", "frames_done", "updated")
    SCHEMA = ("key TEXT PRIMARY KEY, size INTEGER, mtime REAL, kind TEXT, width INTEGER, height INTEGER,"
              " duration REAL, bitrate INTEGER, hashes TEXT, frames_done INTEGER, updated REAL")

    def _ready(self):
        # 1.1.12: 길이 머리 없는 VBR MP3는 길이·소리 지문을 잘못 저장했을 수 있어서 MP3 소리 정보는 한 번 다시 읽는다
        self.conn.execute("CREATE TABLE IF NOT EXISTS feature_meta (name TEXT PRIMARY KEY, value TEXT)")
        row = self.conn.execute("SELECT value FROM feature_meta WHERE name='mp3'").fetchone()
        if not row or row[0] < "1112":
            self.conn.execute("DELETE FROM features WHERE kind='audio' AND lower(key) LIKE '%.mp3'")
            self.conn.execute("INSERT OR REPLACE INTO feature_meta VALUES ('mp3', '1112')")

    def get(self, e: FileEntry) -> tuple[MediaFeatures | None, bool]:
        row = self.row(winfs.norm(e.path))
        if not row or row[1] != e.size or abs(row[2] - e.mtime) > 1e-6:
            return None, False
        f = MediaFeatures(row[3], row[4], row[5], row[6], row[7], json.loads(row[8] or "[]"))
        return f, bool(row[9])

    def put(self, e: FileEntry, f: MediaFeatures, frames_done: bool):
        self.keep(winfs.norm(e.path), e.size, e.mtime, f.kind, f.width, f.height, f.duration, f.bitrate,
                  json.dumps(f.hashes), int(frames_done), time.time())

    def near(self, f: MediaFeatures) -> list[tuple[str, int, float, MediaFeatures]]:
        """f와 비교할 만한 저장된 특징: 영상은 길이가 가까운 것, 이미지는 전부. [(경로 키, 크기, 수정 시각, 특징)]"""
        if f.kind == "video":
            w = _duration_window(f.duration)
            rows = self.rows(
                "SELECT key, size, mtime, kind, width, height, duration, bitrate, hashes FROM features"
                " WHERE kind='video' AND frames_done=1 AND duration BETWEEN ? AND ?",
                (f.duration - w, f.duration + w))
        else:
            rows = self.rows(
                "SELECT key, size, mtime, kind, width, height, duration, bitrate, hashes FROM features"
                " WHERE kind='image'")
        out = []
        for key, size, mtime, kind, wd, ht, dur, br, hashes in rows:
            out.append((key, size, mtime, MediaFeatures(kind, wd, ht, dur, br, json.loads(hashes or "[]"))))
        return out


# ---------- 특징 계산 ----------
def compute_features(
    entries: list[FileEntry],
    cache: FeatureCache | None,
    workers: int = 2,
    progress: ProgressFn | None = None,
    cancel: Callable[[], bool] = lambda: False,
    current: Callable[[str], None] | None = None,
    flags: dict | None = None,
) -> tuple[dict[str, MediaFeatures], list[str]]:
    """entries(각 내용의 대표 파일만)의 특징을 계산한다. 돌려주는 값: (경로 → 특징, 알림 문구).

    current(경로): 지금 읽는 파일 (화면에 보여 주기용).
    flags를 주면 멈춰도(cancel) 예외를 내지 않고 그때까지 계산한 것을 돌려주며 flags['stopped'] = True. (1.1)
    flags['cached']에는 단계별로 저장해 둔 것을 그대로 쓴 개수가 들어간다.
    """
    if flags is None:
        return _compute_features(entries, cache, workers, progress, cancel, current, {})
    feats: dict[str, MediaFeatures] = {}
    try:
        return _compute_features(entries, cache, workers, progress, cancel, current, flags, feats)
    except Cancelled:
        flags["stopped"] = True
        if cache:
            cache.commit()
        return feats, flags.get("notes", [])


def _compute_features(entries, cache, workers, progress, cancel, current, flags, feats=None):
    feats = {} if feats is None else feats
    notes: list[str] = []
    flags["notes"] = notes
    cached = flags.setdefault("cached", {})

    def tracked(fn):
        if current is None:
            return fn

        def run(x):
            current(x.path)
            return fn(x)
        return run

    images = [e for e in entries if e.kind == "image"]
    videos = [e for e in entries if e.kind == "video"]
    audios = [e for e in entries if e.kind == "audio"]

    # 이미지
    todo = []
    for e in images:
        f, _ = cache.get(e) if cache else (None, False)
        if f:
            feats[e.path] = f
        else:
            todo.append(e)
    done = len(images) - len(todo)
    cached["images"] = done
    if progress and images:
        progress("images", done, len(images))
    for e, f, err in _run_parallel(todo, tracked(lambda x: image_features(x.path)), workers, cancel):
        done += 1
        if f and not err:
            feats[e.path] = f
            if cache:
                cache.put(e, f, True)
        if progress and (done % 10 == 0 or done == len(images)):
            progress("images", done, len(images))
    if cache:
        cache.commit()

    if not videos and not audios:
        return feats, notes
    if not ffmpeg_available():
        notes.append("ffmpeg가 없어서 비슷한 영상·소리 찾기는 건너뛰었어요")
        return feats, notes
    if videos:
        _video_features(videos, cache, workers, progress, cancel, tracked, feats, cached)
    if audios:
        _audio_features(audios, cache, workers, progress, cancel, tracked, feats, cached)
    return feats, notes


def _video_features(videos, cache, workers, progress, cancel, tracked, feats, cached):
    # 영상 1: 길이·해상도
    probed: dict[str, MediaFeatures] = {}
    frames_ready: set[str] = set()
    todo = []
    for e in videos:
        f, frames_done = cache.get(e) if cache else (None, False)
        if f:
            probed[e.path] = f
            if frames_done:
                frames_ready.add(e.path)
        else:
            todo.append(e)
    done = len(videos) - len(todo)
    cached["probe"] = done
    if progress:
        progress("probe", done, len(videos))
    for e, f, err in _run_parallel(todo, tracked(lambda x: video_probe(x.path)), workers, cancel):
        done += 1
        if f and not err:
            probed[e.path] = f
            if cache:
                cache.put(e, f, False)
        if progress and (done % 5 == 0 or done == len(videos)):
            progress("probe", done, len(videos))
    if cache:
        cache.commit()

    # 영상 2: 길이가 거의 같은 짝이 있는 영상만 장면을 뽑는다
    by_dur = sorted((f.duration, path) for path, f in probed.items())
    need: set[str] = set()
    for i, (d, p) in enumerate(by_dur):
        j = i + 1
        while j < len(by_dur) and by_dur[j][0] - d <= _duration_window(by_dur[j][0]):
            need.add(p)
            need.add(by_dur[j][1])
            j += 1
    entry_by_path = {e.path: e for e in videos}
    todo = [entry_by_path[p] for p in need if p not in frames_ready]
    total = len(need)
    done = total - len(todo)
    cached["frames"] = done
    if progress and total:
        progress("frames", done, total)
    # 멈췄을 때도 지금까지 것을 쓸 수 있게 먼저 넣어 둔다 (장면을 아직 못 뽑은 영상은 해시가 없어 묶이지 않는다)
    for p, f in probed.items():
        feats[p] = f if p in frames_ready else MediaFeatures(f.kind, f.width, f.height, f.duration, f.bitrate)
    for e, f, err in _run_parallel(
        todo, tracked(lambda x: video_frames(x.path, probed[x.path])), workers, cancel
    ):
        done += 1
        if f and not err:
            probed[e.path] = f
            feats[e.path] = f
            if cache:
                cache.put(e, f, True)
        if progress and (done % 2 == 0 or done == total):
            progress("frames", done, total)
    if cache:
        cache.commit()
    for p in need:
        feats[p] = probed[p]
    # 짝이 없는 영상도 해상도 표시용으로 넣어 둔다 (장면 해시는 없음)
    for p, f in probed.items():
        feats.setdefault(p, f)


def _audio_features(audios, cache, workers, progress, cancel, tracked, feats, cached):
    """소리 파일 (1.1.1): 길이·비트레이트를 읽고, 길이가 거의 같은 짝이 있는 것만 소리 지문을 만든다."""
    from bangju.core import audiocheck

    probed: dict[str, MediaFeatures] = {}
    ready: set[str] = set()
    todo = []
    for e in audios:
        f, done_fp = cache.get(e) if cache else (None, False)
        if f and f.kind == "audio":
            probed[e.path] = f
            if done_fp and not (is_short_audio(f) and len(f.hashes) != 1):  # 1.1.10 전 짧은 소리 지문은 다시
                ready.add(e.path)
        else:
            todo.append(e)
    done = len(audios) - len(todo)
    cached["audio_probe"] = done
    if progress:
        progress("audio_probe", done, len(audios))
    for e, f, err in _run_parallel(todo, tracked(lambda x: audiocheck.probe_audio(x.path)), workers, cancel):
        done += 1
        if f and not err:
            probed[e.path] = f
            if cache:
                cache.put(e, f, False)
        if progress and (done % 5 == 0 or done == len(audios)):
            progress("audio_probe", done, len(audios))
    if cache:
        cache.commit()
    by_dur = sorted((f.duration, p) for p, f in probed.items())
    need: set[str] = set()
    for i, (d, p) in enumerate(by_dur):
        j = i + 1
        while j < len(by_dur) and by_dur[j][0] - d <= _audio_window(by_dur[j][0]):
            need.add(p)
            need.add(by_dur[j][1])
            j += 1
    for p, f in probed.items():
        feats[p] = f if p in ready else MediaFeatures("audio", 0, 0, f.duration, f.bitrate)
    entry_by_path = {e.path: e for e in audios}
    todo = [entry_by_path[p] for p in need if p not in ready]
    total = len(need)
    done = total - len(todo)
    cached["audio_fp"] = done
    if progress and total:
        progress("audio_fp", done, total)

    def fingerprint(x):
        f = probed[x.path]
        if f.duration < SHORT_AUDIO:  # 1.1.10
            return MediaFeatures("audio", 0, 0, f.duration, f.bitrate, [audiocheck.whole_hash(x.path)])
        info = audiocheck.read_audio(x.path, f.duration)
        return MediaFeatures("audio", 0, 0, f.duration, f.bitrate, list(info.hashes) if info else [])

    for e, f, err in _run_parallel(todo, tracked(fingerprint), workers, cancel):
        done += 1
        if f and not err:
            feats[e.path] = f
            if cache:
                cache.put(e, f, True)
        if progress and (done % 2 == 0 or done == total):
            progress("audio_fp", done, total)
    if cache:
        cache.commit()


# ---------- 묶기 ----------
class _UnionFind:
    def __init__(self):
        self.parent: dict[str, str] = {}

    def find(self, x: str) -> str:
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: str, b: str):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


class _BKTree:
    """해밍 거리로 가까운 해시를 빠르게 찾는 나무."""

    def __init__(self):
        self.root = None  # [해시, 키, {거리: 자식}]

    def add(self, h: int, key: str):
        node = [h, key, {}]
        if self.root is None:
            self.root = node
            return
        cur = self.root
        while True:
            d = (cur[0] ^ h).bit_count()
            nxt = cur[2].get(d)
            if nxt is None:
                cur[2][d] = node
                return
            cur = nxt

    def query(self, h: int, radius: int) -> list[str]:
        out, stack = [], [self.root] if self.root else []
        while stack:
            node = stack.pop()
            d = (node[0] ^ h).bit_count()
            if d <= radius:
                out.append(node[1])
            for dist, child in node[2].items():
                if d - radius <= dist <= d + radius:
                    stack.append(child)
        return out


LOSSLESS_AUDIO = {"wav", "flac", "ape", "wv", "aif", "aiff", "alac"}


def _lossless(f: FileEntry) -> bool:
    return os.path.splitext(f.path)[1].lower().lstrip(".") in LOSSLESS_AUDIO


def _quality_key(f: FileEntry, feat: MediaFeatures | None, preferred: list[str]):
    pixels = feat.pixels if feat else 0
    bitrate = feat.bitrate if feat else 0
    lossless = 1 if feat and feat.kind == "audio" and _lossless(f) else 0  # 1.1.1: 소리는 무손실(WAV·FLAC 등) 먼저
    return (-lossless, -pixels, -bitrate, -f.size) + keeper._score(f, preferred)


def _keep_reason(files: list[FileEntry], k: int, feats: list[MediaFeatures | None], preferred: list[str]) -> str:
    me = feats[k]
    others = [x for i, x in enumerate(feats) if i != k]
    if me and all(o is None or me.pixels > o.pixels for o in others):
        return "해상도가 가장 높은 파일이에요."
    if me and me.kind == "audio":
        if _lossless(files[k]) and not all(_lossless(f) for i, f in enumerate(files) if i != k):
            return "무손실 형식(WAV·FLAC 등)이라 음질이 가장 좋은 파일이에요."
        if all(o is None or me.bitrate > o.bitrate for o in others):
            return "음질(비트레이트)이 가장 좋은 파일이에요."
    if me and all(o is None or (me.pixels >= o.pixels and me.bitrate > o.bitrate) for o in others):
        return "해상도가 같으면서 화질(비트레이트)이 가장 좋은 파일이에요."
    if all(files[k].size > f.size for i, f in enumerate(files) if i != k):
        return "용량이 가장 큰(보통 화질이 좋은) 파일이에요."
    return keeper.keep_reason(files, k, preferred)


def recompute_sims(g: DuplicateGroup) -> None:
    """남길 파일이 바뀌면 유사도를 새 기준으로 다시 계산한다."""
    k = g.files[g.keeper].path
    rk = g.reps.get(k, k)
    for f in g.files:
        rf = g.reps.get(f.path, f.path)
        if rf == rk:
            g.sims[f.path] = 1.0
        else:
            a, b = g.features.get(rf), g.features.get(rk)
            g.sims[f.path] = compare(a, b).score if a and b else 0.0


def build_groups(
    exact_groups: list[DuplicateGroup],
    entries: list[FileEntry],
    features: dict[str, MediaFeatures],
    threshold: float,
    preferred: list[str] | None = None,
) -> list[DuplicateGroup]:
    """완전 중복 그룹 + 비슷한 파일을 합쳐 새 그룹 목록을 만든다 (입력은 바꾸지 않는다)."""
    preferred = preferred or []
    exact_of: dict[str, DuplicateGroup] = {}
    for g in exact_groups:
        for f in g.files:
            exact_of[f.path] = g
    entry_by_path = {e.path: e for e in entries}

    reps: list[str] = []
    for g in exact_groups:
        reps.append(g.files[g.keeper].path)
    for e in entries:
        if e.path not in exact_of:
            reps.append(e.path)
    reps = [r for r in reps if r in features and features[r].informative() > 0]

    uf = _UnionFind()
    # 영상: 길이순으로 정렬해 가까운 것끼리만 비교
    vids = sorted((features[r].duration, r) for r in reps if features[r].kind == "video")
    for i, (d, a) in enumerate(vids):
        j = i + 1
        while j < len(vids) and vids[j][0] - d <= _duration_window(vids[j][0]):
            b = vids[j][1]
            if is_match(features[a], features[b], threshold)[0]:
                uf.union(a, b)
            j += 1
    # 소리 (1.1.1): 영상처럼 길이가 가까운 것끼리만
    auds = sorted((features[r].duration, r) for r in reps if features[r].kind == "audio")
    for i, (d, a) in enumerate(auds):
        j = i + 1
        while j < len(auds) and auds[j][0] - d <= _audio_window(auds[j][0]):
            b = auds[j][1]
            if is_match(features[a], features[b], threshold)[0]:
                uf.union(a, b)
            j += 1
    # 이미지: BK 나무로 가까운 해시만 찾기
    radius = int((1 - threshold) * 64 + 1e-9)
    tree = _BKTree()
    for r in reps:
        f = features[r]
        if f.kind != "image" or f.hashes[0] is None:
            continue
        for other in tree.query(f.hashes[0], radius):
            if is_match(f, features[other], threshold)[0]:
                uf.union(r, other)
        tree.add(f.hashes[0], r)

    clusters: dict[str, list[str]] = defaultdict(list)
    for r in reps:
        clusters[uf.find(r)].append(r)

    out: list[DuplicateGroup] = []
    used_exact: set[int] = set()
    for members in clusters.values():
        if len(members) < 2:
            continue
        files: list[FileEntry] = []
        repmap: dict[str, str] = {}
        for r in members:
            g = exact_of.get(r)
            if g is not None:
                used_exact.add(id(g))
                for f in g.files:
                    files.append(f)
                    repmap[f.path] = r
            else:
                files.append(entry_by_path[r])
                repmap[r] = r
        files.sort(key=lambda f: f.path.lower())
        feats = {r: features[r] for r in members}
        file_feats = [feats[repmap[f.path]] for f in files]
        k = min(range(len(files)), key=lambda i: _quality_key(files[i], file_feats[i], preferred))
        grp = DuplicateGroup(
            0, max(f.size for f in files), "similar:" + files[k].path, files, k,
            _keep_reason(files, k, file_feats, preferred), kind="similar", reps=repmap, features=feats,
        )
        recompute_sims(grp)
        out.append(grp)

    for g in exact_groups:
        if id(g) in used_exact:
            continue
        copy = DuplicateGroup(0, g.size, g.digest, list(g.files), g.keeper, g.keep_reason)
        f = features.get(g.files[g.keeper].path)
        if f:  # 해상도 표시용
            copy.features = {g.files[g.keeper].path: f}
            copy.reps = {x.path: g.files[g.keeper].path for x in g.files}
        out.append(copy)

    out.sort(key=lambda g: g.reclaimable, reverse=True)
    for i, g in enumerate(out, start=1):
        g.gid = i
    return out


def representatives(exact_groups: list[DuplicateGroup], entries: list[FileEntry]) -> list[FileEntry]:
    """특징을 계산할 파일: 완전 중복 그룹은 남길 파일 하나만, 나머지는 각자."""
    in_exact = {f.path for g in exact_groups for f in g.files}
    kinds = ("video", "image", "audio")
    reps = [g.files[g.keeper] for g in exact_groups if g.files[g.keeper].kind in kinds]
    reps += [e for e in entries if e.path not in in_exact and e.kind in kinds]
    return reps

