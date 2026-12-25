"""비슷한 영상의 소리 비교 (1.1).

장면이 닮은 영상이라도 소리가 다를 수 있다: 다른 나라 말로 더빙한 판, 해설이 들어간 판,
오디오 트랙이 2개 든 판(애니 일본어·영어) 등. 그래서 비슷한 영상으로 묶인 파일만 소리를 한 번 더 본다.

 1) ffprobe로 오디오 트랙 수·언어·코덱·채널을 읽는다.
 2) 10/30/50/70/90% 지점에서 소리 12초씩을 8kHz 한 채널로 바꿔 32×32 소리 그림(스펙트로그램)을 만들고,
    영상 장면과 같은 지각 해시(pHash)로 줄인다. 조용한 곳(그림이 거의 한 색)은 비교에서 뺀다.
 3) 지점별 유사도의 평균으로 같음 / 조금 다름 / 다름을 정한다.
    시험(같은 소리를 AAC·MP3·Opus로 다시 누름, 소리 크기 바꿈, 40ms 밀림): 82~96%,
    다른 소리: 53~56%. 같은 음악·효과음에 목소리만 다른 더빙은 그 사이로 나올 수 있어서 '조금 다름'을 둔다.

결과는 cache.db의 audio_check 표에 저장해서 다음 검사부터는 바뀐 파일만 다시 읽는다.
'다름'·'조금 다름'·트랙 수가 다름은 지우기 전에 확인하라는 뜻(주의)일 뿐, 묶음 자체는 바꾸지 않는다.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import dataclass, field
from typing import Callable

from bangju.core import winfs
from bangju.core.rowcache import RowCache
from bangju.paths import find_tool

VERSION = 1
POSITIONS = (0.1, 0.3, 0.5, 0.7, 0.9)
SEGMENT = 12.0  # 초
SAME = 0.78  # 이상이면 '같음'
SLIGHT = 0.68  # 이상이면 '조금 다름', 아래면 '다름'
_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

LANG_NAMES = {
    "kor": "한국어", "ko": "한국어", "jpn": "일본어", "ja": "일본어", "eng": "영어", "en": "영어",
    "chi": "중국어", "zho": "중국어", "zh": "중국어", "fre": "프랑스어", "fra": "프랑스어", "ger": "독일어",
    "deu": "독일어", "spa": "스페인어", "ita": "이탈리아어", "rus": "러시아어", "por": "포르투갈어",
}


@dataclass
class Track:
    lang: str = ""  # 'jpn' 같은 언어 표시 (없으면 '')
    codec: str = ""
    channels: int = 0

    def label(self) -> str:
        parts = [LANG_NAMES.get(self.lang.lower(), self.lang) if self.lang and self.lang != "und" else ""]
        if self.channels:
            parts.append(f"{self.channels}채널" if self.channels not in (1, 2) else ("모노" if self.channels == 1 else "스테레오"))
        return " · ".join(p for p in parts if p) or "언어 표시 없음"


@dataclass
class AudioInfo:
    tracks: list[Track] = field(default_factory=list)
    hashes: list = field(default_factory=list)  # 지점별 지각 해시 (조용하거나 실패면 None)

    def informative(self) -> int:
        return sum(1 for h in self.hashes if h is not None)

    def describe(self) -> str:
        if not self.tracks:
            return "소리 없음"
        if len(self.tracks) == 1:
            return f"소리 1개 ({self.tracks[0].label()})"
        return f"소리 {len(self.tracks)}개 (" + ", ".join(t.label() for t in self.tracks) + ")"


@dataclass
class Relation:
    """남길 파일과 견준 결과."""
    verdict: str  # same | slight | diff | unknown | none (둘 다 소리 없음)
    score: float | None
    short: str  # 목록에 붙이는 짧은 말 (같으면 '')
    text: str  # 설명
    caution: str = ""  # 주의로 볼 이유 (없으면 '')
    fine: str = ""  # 1.1.11: 소리를 끝까지 맞댄 결과 (same | partial | diff, 안 했으면 '')


# ---------- 읽기 ----------
def _run(args: list[str], timeout: float) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, timeout=timeout, creationflags=_NO_WINDOW, check=False)


def read_tracks(path: str) -> list[Track] | None:
    ffprobe = find_tool("ffprobe")
    if not ffprobe:
        return None
    try:
        cp = _run([ffprobe, "-v", "error", "-select_streams", "a", "-print_format", "json",
                   "-show_entries", "stream=codec_name,channels:stream_tags=language", path], 20)
        data = json.loads(cp.stdout.decode("utf-8", "replace") or "{}")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    out = []
    for s in data.get("streams", []) or []:
        tags = s.get("tags") or {}
        out.append(Track((tags.get("language") or "").strip(), s.get("codec_name") or "", int(s.get("channels") or 0)))
    return out


SPECTRUM = "showspectrumpic=s=32x32:legend=0:scale=cbrt:fscale=lin:color=intensity,format=gray"


def _segment_hash(ffmpeg: str, path: str, start: float, length: float = SEGMENT,
                  spectrum: str = SPECTRUM) -> int | None:
    from bangju.core.similar import phash32

    try:
        cp = _run([ffmpeg, "-v", "error", "-ss", f"{max(0.0, start):.3f}", "-t", f"{length:.3f}", "-i", path,
                   "-filter_complex",
                   "[0:a:0]aresample=8000,pan=mono|c0=0.5*c0+0.5*c1," + spectrum + "[o]",
                   "-map", "[o]", "-frames:v", "1", "-f", "rawvideo", "-"], 30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    raw = cp.stdout
    return phash32(raw) if len(raw) == 1024 else None


# ---------- 1.1.12: 길이 머리(Xing·Info·VBRI)가 없는 VBR MP3 ----------
# 이런 파일은 ffmpeg가 길이를 비트레이트로 어림하고(12분 곡이 12분 10초로), -ss로 건너뛰면 자리가 수 초씩 밀린다.
# 그래서 길이는 처음부터 끝까지 프레임을 세어 재고, 지문은 건너뛰지 않고 처음부터 이어서 풀어 만든다.
_L3_BR = {1: (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
          2: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)}
_SR = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}


def _mp3_frame(data: bytes, pos: int) -> tuple[int, int] | None:
    """pos에 MP3(레이어 3) 프레임 머리가 있으면 (프레임 길이, 비트레이트)."""
    if pos + 4 > len(data) or data[pos] != 0xFF or (data[pos + 1] & 0xE0) != 0xE0:
        return None
    ver = (data[pos + 1] >> 3) & 3
    layer = (data[pos + 1] >> 1) & 3
    bri = data[pos + 2] >> 4
    sri = (data[pos + 2] >> 2) & 3
    if ver == 1 or layer != 1 or bri in (0, 15) or sri == 3:
        return None
    br = _L3_BR[1 if ver == 3 else 2][bri]
    sr = _SR[ver][sri]
    pad = (data[pos + 2] >> 1) & 1
    length = (144000 if ver == 3 else 72000) * br // sr + pad
    return (length, br) if length > 4 else None


def mp3_vbr_without_header(path: str) -> bool:
    """MP3인데 비트레이트가 프레임마다 바뀌고(VBR) 길이 머리가 없으면 True. 앞 256KB만 본다."""
    if not path.lower().endswith(".mp3"):
        return False
    try:
        with open(path, "rb") as fh:
            data = fh.read(256 * 1024)
            pos = 0
            if data[:3] == b"ID3" and len(data) >= 10:  # 앞의 ID3 꼬리표(앨범 그림 등)는 건너뛴다
                size = ((data[6] & 0x7F) << 21) | ((data[7] & 0x7F) << 14) | ((data[8] & 0x7F) << 7) | (data[9] & 0x7F)
                pos = 10 + size + (10 if data[5] & 0x10 else 0)
                if pos + 4 > len(data):
                    fh.seek(pos)
                    data = fh.read(256 * 1024)
                    pos = 0
    except OSError:
        return False
    start = None
    for p in range(pos, min(len(data) - 4, pos + 64 * 1024)):  # 첫 프레임: 다음 프레임 머리까지 맞아야
        h = _mp3_frame(data, p)
        if h and _mp3_frame(data, p + h[0]):
            start = p
            break
    if start is None:
        return False
    first = _mp3_frame(data, start)
    head = data[start:start + first[0]]
    if b"Xing" in head or b"Info" in head or b"VBRI" in head:
        return False
    rates = set()
    p = start
    while True:
        h = _mp3_frame(data, p)
        if not h:
            break
        rates.add(h[1])
        p += h[0]
    return len(rates) > 1


def copy_duration(path: str) -> float:
    """프레임을 처음부터 끝까지 세어 잰 길이 (풀지 않고 복사만 해서 빠르다). 못 재면 0."""
    ffmpeg = find_tool("ffmpeg")
    if not ffmpeg:
        return 0.0
    try:
        cp = _run([ffmpeg, "-v", "error", "-nostdin", "-i", path, "-map", "0:a:0", "-c", "copy",
                   "-progress", "pipe:1", "-nostats", "-f", "null", "-"], 120)
    except (OSError, subprocess.TimeoutExpired):
        return 0.0
    us = 0
    for line in cp.stdout.decode("ascii", "replace").splitlines():
        if line.startswith("out_time_us="):
            try:
                us = max(us, int(line.split("=", 1)[1]))
            except ValueError:
                pass
    return us / 1e6


def _stream_hashes(ffmpeg: str, path: str, starts: list[float], length: float, spectrum: str) -> list[int | None]:
    """건너뛰지 않고 처음부터 풀면서 지점마다 length초씩 모아 지문을 만든다 (-ss 대신)."""
    from bangju.core.similar import phash32

    rate = 8000
    want = [(int(max(0.0, st) * rate) * 2, int((max(0.0, st) + length) * rate) * 2) for st in starts]
    bufs = [bytearray() for _ in want]
    end = max(b for _a, b in want)
    try:
        proc = subprocess.Popen(
            [ffmpeg, "-v", "error", "-nostdin", "-i", path, "-filter_complex",
             f"[0:a:0]aresample={rate},pan=mono|c0=0.5*c0+0.5*c1[o]", "-map", "[o]", "-f", "s16le", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=_NO_WINDOW)
    except OSError:
        return [None] * len(starts)
    pos = 0
    t0 = time.monotonic()
    try:
        while pos < end and time.monotonic() - t0 < 300:
            block = proc.stdout.read(rate * 2 * 30)
            if not block:
                break
            for (a, b), buf in zip(want, bufs):
                lo, hi = max(a, pos), min(b, pos + len(block))
                if lo < hi:
                    buf += block[lo - pos:hi - pos]
            pos += len(block)
    finally:
        proc.kill()
        proc.wait()
        proc.stdout.close()
    out: list[int | None] = []
    for buf in bufs:
        if len(buf) < rate * 2:
            out.append(None)
            continue
        try:
            cp = subprocess.run(
                [ffmpeg, "-v", "error", "-f", "s16le", "-ar", str(rate), "-ac", "1", "-i", "-",
                 "-filter_complex", "[0:a]" + spectrum + "[o]", "-map", "[o]", "-frames:v", "1", "-f", "rawvideo", "-"],
                input=bytes(buf), capture_output=True, timeout=30, creationflags=_NO_WINDOW, check=False)
        except (OSError, subprocess.TimeoutExpired):
            out.append(None)
            continue
        out.append(phash32(cp.stdout) if len(cp.stdout) == 1024 else None)
    return out


WHOLE_SPECTRUM = ("showspectrumpic=s=128x128:legend=0:scale=cbrt:fscale=lin:color=intensity,format=gray,"
                  "scale=32:32:flags=area")
_TRIM = "silenceremove=start_periods=1:start_threshold=-50dB:detection=peak"


def whole_hash(path: str) -> int | None:
    """1.1.10: 짧은 소리(6초 미만)는 앞뒤 조용한 곳을 잘라 낸 소리 전체로 지문 하나.

    윈도우 점검(알림 소리 66개 × WAV·MP3·OGG): 지점 5곳 방식은 짧은 소리에서 같은 소리가 46~69%로 떨어지거나
    지문을 못 만들고, 다른 소리가 80%를 넘는 짝도 있었다. 통째 방식은 같은 소리 평균 97%."""
    from bangju.core.similar import phash32

    ffmpeg = find_tool("ffmpeg")
    if not ffmpeg:
        return None
    try:
        cp = _run([ffmpeg, "-v", "error", "-i", path, "-filter_complex",
                   f"[0:a:0]aresample=8000,pan=mono|c0=0.5*c0+0.5*c1,{_TRIM},areverse,{_TRIM},areverse,"
                   f"{WHOLE_SPECTRUM}[o]", "-map", "[o]", "-frames:v", "1", "-f", "rawvideo", "-"], 30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return phash32(cp.stdout) if len(cp.stdout) == 1024 else None


def probe_audio(path: str):
    """소리 파일의 길이·비트레이트 (비슷한 소리 찾기용). 1.1.1. 못 읽으면 None."""
    from bangju.core.similar import MediaFeatures

    ffprobe = find_tool("ffprobe")
    if not ffprobe:
        return None
    try:
        cp = _run([ffprobe, "-v", "error", "-select_streams", "a:0", "-print_format", "json",
                   "-show_entries", "format=duration,bit_rate:stream=codec_name,sample_rate,channels,bit_rate",
                   path], 20)
        data = json.loads(cp.stdout.decode("utf-8", "replace") or "{}")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    streams = data.get("streams") or []
    if not streams:
        return None
    fmt_ = data.get("format") or {}
    try:
        duration = float(fmt_.get("duration") or 0)
    except ValueError:
        duration = 0.0
    br = 0
    for v in (streams[0].get("bit_rate"), fmt_.get("bit_rate")):
        try:
            br = int(v)
            break
        except (TypeError, ValueError):
            continue
    if mp3_vbr_without_header(path):  # 1.1.12: 비트레이트로 어림한 길이 대신 프레임을 세어 잰 길이
        duration = copy_duration(path) or duration
    if duration <= 0.5:
        return None
    return MediaFeatures("audio", 0, 0, duration, br)


def read_audio(path: str, duration: float, spectrum: str = SPECTRUM, fit: bool = False) -> AudioInfo | None:
    """오디오 트랙 정보와 소리 지문. ffmpeg가 없거나 읽지 못하면 None.

    fit: 짧은 파일(1분 미만)은 지점마다 길이/5초씩만 읽는다 (False면 예전처럼 12초씩 — 파일 끝까지)."""
    tracks = read_tracks(path)
    ffmpeg = find_tool("ffmpeg")
    if tracks is None or not ffmpeg:
        return None
    info = AudioInfo(tracks=tracks)
    if tracks and duration > 0:
        seg = min(SEGMENT, duration / 5) if duration < SEGMENT * 5 else SEGMENT
        length = seg if fit else SEGMENT
        starts = [duration * q - seg / 2 for q in POSITIONS]
        if mp3_vbr_without_header(path):  # 1.1.12
            info.hashes = _stream_hashes(ffmpeg, path, starts, length, spectrum)
        else:
            info.hashes = [_segment_hash(ffmpeg, path, st, length, spectrum) for st in starts]
    return info


# ---------- 비교 ----------
def similarity(a: AudioInfo, b: AudioInfo) -> float | None:
    sims = [1 - (x ^ y).bit_count() / 64 for x, y in zip(a.hashes, b.hashes) if x is not None and y is not None]
    if len(sims) < 2:
        return None
    return sum(sims) / len(sims)


def _langs(info: AudioInfo) -> list[str]:
    return sorted({t.lang.lower() for t in info.tracks if t.lang and t.lang.lower() != "und"})


def relate(mine: AudioInfo | None, kept: AudioInfo | None) -> Relation:
    if mine is None or kept is None:
        return Relation("unknown", None, "", "소리는 비교하지 못했어요.")
    if not mine.tracks and not kept.tracks:
        return Relation("none", None, "", "두 파일 모두 소리가 없어요.")
    if not mine.tracks:
        return Relation("diff", None, "이 파일은 소리 없음", "이 파일에는 소리가 없고, 남길 파일에는 있어요.")
    if not kept.tracks:
        return Relation("diff", None, "남길 파일은 소리 없음", "이 파일에만 소리가 있어요.",
                        "이 파일에만 소리가 있어요. 지우면 소리 있는 버전이 없어져요. 소리가 필요한 쪽을 남기세요.")
    notes, caution = [], []
    if len(mine.tracks) != len(kept.tracks):
        notes.append(f"오디오 트랙 수가 달라요 (이 파일 {len(mine.tracks)}개 · 남길 파일 {len(kept.tracks)}개)")
        if len(mine.tracks) > len(kept.tracks):
            caution.append(f"이 파일에 오디오 트랙이 더 많아요 ({mine.describe()} · 남길 파일 {kept.describe()}). "
                           "지우면 그 소리(다른 언어 등)가 없어져요.")
    lm, lk = _langs(mine), _langs(kept)
    extra = [x for x in lm if x not in lk]
    if lm and lk and extra:
        names = ", ".join(LANG_NAMES.get(x, x) for x in extra)
        notes.append(f"이 파일에만 있는 언어: {names}")
        if not caution:
            caution.append(f"이 파일에만 {names} 소리가 있어요. 지우면 그 언어 소리가 없어져요.")
    score = similarity(mine, kept)
    if score is None:
        verdict, short, text = "unknown", "", "조용한 부분이 많아서 소리 내용은 비교하지 못했어요."
    elif score >= SAME:
        verdict, short, text = "same", "", f"소리도 같아 보여요 ({score * 100:.0f}%)."
    elif score >= SLIGHT:
        verdict, short = "slight", "소리 조금 다름"
        text = (f"소리가 조금 달라요 ({score * 100:.0f}%). 목소리만 다른 더빙·해설이거나, "
                "소리를 다시 만든 버전일 수 있어요.")
        caution.append(text + " 들어 보고 고르세요.")
    else:
        verdict, short = "diff", "소리 다름"
        text = f"소리가 달라요 ({score * 100:.0f}%). 다른 언어로 더빙했거나 다른 소리를 넣은 버전일 수 있어요."
        caution.append(text + " 들어 보고 고르세요.")
    if notes:
        text = text + " " + " · ".join(notes) + "."
        if not short and len(mine.tracks) != len(kept.tracks):
            short = "오디오 트랙 수 다름"
    return Relation(verdict, score, short, text, " ".join(caution))


# ---------- 캐시 ----------
class AudioCache(RowCache):
    TABLE = "audio_check"
    COLS = ("key", "size", "mtime", "ver", "tracks", "hashes", "updated")
    SCHEMA = "key TEXT PRIMARY KEY, size INTEGER, mtime REAL, ver INTEGER, tracks TEXT, hashes TEXT, updated REAL"

    def get(self, path: str, size: int, mtime: float) -> AudioInfo | None:
        row = self.row(winfs.norm(path))
        if not row or row[1] != size or abs(row[2] - mtime) > 1e-6 or row[3] != VERSION:
            return None
        tracks = [Track(*t) for t in json.loads(row[4] or "[]")]
        return AudioInfo(tracks, json.loads(row[5] or "[]"))

    def put(self, path: str, size: int, mtime: float, info: AudioInfo):
        self.keep(winfs.norm(path), size, mtime, VERSION,
                  json.dumps([[t.lang, t.codec, t.channels] for t in info.tracks]), json.dumps(info.hashes), time.time())


def check_groups(groups, cache: AudioCache | None, workers: int = 2,
                 progress: Callable[[int, int], None] | None = None,
                 cancel: Callable[[], bool] = lambda: False,
                 current: Callable[[str], None] | None = None) -> int:
    """비슷한 영상 그룹마다 파일(내용이 같은 파일끼리는 대표 하나)의 소리를 읽어 group.audio에 넣는다.

    돌려주는 값: 새로 읽은 파일 수. 멈추면(cancel) 그때까지 읽은 것만 넣고 scanner.Cancelled를 낸다.
    """
    from bangju.core.dupes import _run_parallel

    todo = {}
    for g in groups:
        if g.kind != "similar" or g.files[g.keeper].kind != "video":
            continue
        for f in g.files:
            rep = g.reps.get(f.path, f.path)
            todo.setdefault(rep, (f, g.feature(f.path)))
    infos: dict[str, AudioInfo | None] = {}
    need = []
    for rep, (f, feat) in todo.items():
        got = cache.get(f.path, f.size, f.mtime) if cache else None
        if got is not None:
            infos[rep] = got
        else:
            need.append((rep, f, feat))
    done, total = len(todo) - len(need), len(todo)
    if progress and total:
        progress(done, total)

    def work(x):
        _rep, f, feat = x
        if current:
            current(f.path)
        return read_audio(f.path, feat.duration if feat else 0.0)

    try:
        for (rep, f, _feat), info, err in _run_parallel(need, work, workers, cancel):
            done += 1
            if info is not None and not err:
                infos[rep] = info
                if cache:
                    cache.put(f.path, f.size, f.mtime, info)
            if progress:
                progress(done, total)
    finally:
        for g in groups:
            if g.kind == "similar":
                g.audio = {f.path: infos.get(g.reps.get(f.path, f.path)) for f in g.files
                           if infos.get(g.reps.get(f.path, f.path)) is not None}
    return len(need)


def relation_for(group, path: str) -> Relation | None:
    """그룹 안 파일 하나를 남길 파일과 견준 소리 결과. 소리를 보지 않은 그룹이면 None."""
    audio = getattr(group, "audio", None)
    fr = (getattr(group, "fine", None) or {}).get(path)
    if not audio and fr is None:
        return None
    keeper = group.files[group.keeper].path
    if path == keeper:
        return None
    if group.same_as_keeper(path):
        return Relation("same", 1.0, "", "남길 파일과 바이트까지 같아서 소리도 같아요.")
    rel = relate(audio.get(path), audio.get(keeper)) if audio else Relation("same", None, "", "")
    return with_fine(rel, fr) if fr is not None else rel


def with_fine(rel: Relation, fr) -> Relation:
    """1.1.11: 소리를 처음부터 끝까지 맞댄 결과(audiofine.FineResult)를 더한다."""
    lead = (rel.text + " ") if rel.text else ""
    if fr.verdict == "same":
        extra = []
        if abs(fr.lag) >= 0.05:
            extra.append(f"{abs(fr.lag):.2f}초 {'늦게' if fr.lag > 0 else '일찍'} 시작")
        if abs(fr.level_db) >= 3:
            extra.append(f"소리 크기 {abs(fr.level_db):.0f}dB {'작음' if fr.level_db > 0 else '큼'}")
        note = f" ({', '.join(extra)})" if extra else ""
        return Relation(rel.verdict, rel.score, rel.short,
                        lead + f"소리를 처음부터 끝까지 맞대 봐도 같은 녹음이에요{note}.", rel.caution, "same")
    if fr.verdict == "partial":
        text = (f"소리를 처음부터 끝까지 맞대 보니 {len(fr.regions)}곳(합쳐서 {max(1, round(fr.diff_secs))}초)이 "
                f"달라요: {fr.where()}. 효과음이나 대사가 더 들어가거나 빠진 버전일 수 있어요.")
        caution = " ".join(x for x in (rel.caution, text + " 들어 보고 고르세요.") if x)
        return Relation("partial", rel.score, "소리 일부 다름", lead + text, caution, "partial")
    if fr.verdict == "diff":
        pct = round(fr.diff_secs / fr.compared * 100) if fr.compared else 0
        text = f"소리를 처음부터 끝까지 맞대 보니 대부분({pct}%)이 달라요. 다른 소리를 넣은 버전이에요."
        caution = " ".join(x for x in (rel.caution, text + " 들어 보고 고르세요.") if x)
        return Relation("diff", rel.score, "소리 다름", lead + text, caution, "diff")
    return rel
