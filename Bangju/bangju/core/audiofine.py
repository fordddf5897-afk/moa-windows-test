"""소리 정밀 비교 (1.1.11).

지문(5곳 × 12초, 거친 소리 그림)으로 '비슷하다'고 묶인 짝만 소리 전체를 처음부터 끝까지 맞대 본다.
사용자 시험(12-18): 같은 목소리에 효과음(SE)만 더한 판과 뺀 판을 지문은 86~100%로 구분하지 못했다.
같은 소리를 MP3로 바꾼 것도 92~96%라 기준 숫자로는 나눌 수 없었다.

 1) 두 파일의 첫 오디오 트랙을 12kHz 한 채널로 풀어 소리 전체의 소리 그림(가로 0.05초 칸, 세로 주파수 32칸,
    로그 세기 90dB 범위)을 만든다. ffmpeg showspectrumpic은 칸 안의 소리를 모두 모아 그린다.
 2) 시작이 어긋난 것(MP3·AAC 앞 빈칸, 몇 초 밀린 판)은 앞 40초의 칸별 소리 크기로 ±2초 안에서
    가장 잘 맞는 자리를 0.01초 단위로 찾는다.
 3) 전체 소리 크기를 바꾼 판은 칸별 소리 크기 차이의 가운데 값만큼 밝기를 맞춘다.
 4) 칸마다, 그 시각의 가장 큰 소리에서 35dB 안에 드는(들리는) 주파수 칸 가운데 12dB 넘게 다른 칸을 센다.
    형식만 바꾼 것(압축 잡음)은 거의 0, 효과음·다른 목소리가 들어간 곳은 많다. 그런 시각이 이어진 곳을 '다른 곳'으로.
 5) 0.1초 넘게 다른 곳이 하나라도 있으면 '일부 다름'(몇 곳, 처음 시각), 절반 넘게면 '다름', 없으면 같은 녹음.

Pillow로 그림 차이·평균을 내서(파이썬 반복 없이) 30분 소리도 몇 초 안에 끝난다.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass, field

from bangju.core.rowcache import RowCache
from bangju.paths import find_tool

VERSION = 2  # 1.1.12: 이어서 풀어 그리기 (1.1.11 결과는 VBR MP3에서 틀려서 버린다)
RATE = 12000  # 6kHz까지만 본다 (1초에 칸 수로 나누어떨어져야 칸이 안 밀린다): 낮은 음질 MP3·AAC·Opus가 높은 소리를 자르거나 지어내는 곳은 빼고
COLS = 20  # 1초에 칸 수 (0.05초)
BANDS = 32  # 주파수 칸
RAW_H = 128  # ffmpeg가 그리는 세로 칸 → BANDS로 줄임
DRANGE = 90  # dB
LEVEL = 255 / DRANGE  # 1dB = 2.8
DIFF_DB = 12  # 이만큼 넘게 다르면 '다른 칸'
GATE_DB = 35  # 그 시각의 가장 큰 소리보다 이만큼 넘게 작은 칸은 안 본다 (압축이 지우는 작은 소리)
MIN_CELLS = 4  # 한 시각에 '다른 칸'이 이만큼 있으면 '다른 시각'
DIFF2_DB = 18  # 1.1.12: 이만큼 넘게 다른 칸이
MIN_CELLS2 = 3  # 이만큼 있어도 '다른 시각' (종소리처럼 주파수 몇 칸에만 큰 소리)
# 윈도우 점검 C4 (음성 합성 + 윈도우 소리 효과음): 형식만 바꾼 짝(MP3 128k·64k 모노·M4A·-10dB)은 한 시각에
# 다른 칸이 많아야 3개, 효과음을 넣은 짝은 효과음 10개 중 7개 시각에서 4개 넘게 나왔다.
LOUD = 25 * LEVEL  # 남길 파일의 칸 평균 세기가 이보다 크면 소리 크기 맞출 때 쓴다
LOUD_CELL = int(40 * LEVEL)  # 한 칸에서 가장 큰 소리가 이보다 작으면(-50dB) 조용한 곳
DIFF = int(DIFF_DB * LEVEL)
GATE = int(GATE_DB * LEVEL)
DIFF2 = int(DIFF2_DB * LEVEL)
MAX_LAG = 2.0  # 초
ALIGN_SECS = 40.0
MIN_REGION = 2  # 칸 (0.1초) — 이보다 짧은 차이는 셈하지 않음
MERGE_GAP = 4  # 칸 (0.2초) — 이만큼 떨어진 다른 곳은 하나로
SAME_MAX_SECS = 0.1  # 다른 곳을 모두 합쳐 이보다 짧으면 같은 녹음 (형식만 바꾼 것은 윈도우 점검에서 0초)
DIFF_FRAC = 0.5  # 비교한 시간의 절반 넘게 다르면 '다름'
POOL_SHIFTS = (1,)  # 1.1.12: 이웃한 두 칸(0.1초)씩 합쳐 본다
EDGE_COLS = 6  # 1.1.12: 맨 앞·맨 끝 0.3초는 안 본다
_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


@dataclass
class Spectrum:
    """소리 전체의 소리 그림 (BANDS × cols, 가로가 시간)."""
    cols: int
    data: bytes  # 줄 우선: 높은 주파수가 위


@dataclass
class FineResult:
    verdict: str  # same | partial | diff | unknown
    lag: float = 0.0  # 초 (이 파일이 남길 파일보다 늦으면 +)
    level_db: float = 0.0  # 이 파일이 얼마나 작은지(+)
    compared: float = 0.0  # 비교한 초
    diff_secs: float = 0.0
    regions: list[tuple[float, float]] = field(default_factory=list)  # 다른 곳 (시작초, 끝초)

    def where(self, n: int = 3) -> str:
        marks = list(dict.fromkeys(_mmss(a) for a, _b in self.regions))  # 1.1.12: 같은 초에 붙은 곳은 한 번만
        return ", ".join(marks[:n]) + (" 등" if len(marks) > n else "")


def _mmss(t: float) -> str:
    t = int(t)
    return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def _run(args: list[str], timeout: float) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, timeout=timeout, creationflags=_NO_WINDOW, check=False)


_lut_cache: list | None = None


def _spec_filter(w: int) -> str:
    return (f"showspectrumpic=s={w}x{RAW_H}:legend=0:scale=log:fscale=lin:color=intensity:drange={DRANGE},"
            "format=gray")


def linear_lut() -> list[int] | None:
    """ffmpeg 소리 그림의 밝기는 색표를 거쳐 dB와 곧게 비례하지 않는다. 1kHz 소리를 0dB부터 1dB씩 줄여
    그려 보고 밝기 → (dB + DRANGE) × LEVEL 표를 만든다 (켤 때 한 번, 0.1초)."""
    global _lut_cache
    if _lut_cache is not None:
        return _lut_cache or None
    ffmpeg = find_tool("ffmpeg")
    steps = DRANGE + 2
    if not ffmpeg:
        return None
    try:
        cp = _run([ffmpeg, "-v", "error", "-f", "lavfi", "-i",
                   f"aevalsrc='pow(10,-floor(t*10)/20)*sin(2*PI*1000*t)':s={RATE}:d={steps / 10}",
                   "-filter_complex", f"[0:a]{_spec_filter(steps * 4)}[o]", "-map", "[o]", "-frames:v", "1",
                   "-f", "rawvideo", "-pix_fmt", "gray", "-"], 30)
    except (OSError, subprocess.TimeoutExpired):
        _lut_cache = []
        return None
    w = steps * 4
    if len(cp.stdout) != w * RAW_H:
        _lut_cache = []
        return None
    d = cp.stdout
    # 0.1초(4칸)마다 1dB씩 작아진다: 가운데 칸의 가장 밝은 값
    pts = []
    for k in range(steps):
        c = k * 4 + 2
        pts.append((max(d[r * w + c] for r in range(RAW_H)), -k))
    pts.sort()
    lut = []
    for y in range(256):
        lo = max((p for p in pts if p[0] <= y), default=pts[0])
        hi = min((p for p in pts if p[0] >= y), default=pts[-1])
        if hi[0] == lo[0]:
            db = max(lo[1], hi[1])
        else:
            db = lo[1] + (hi[1] - lo[1]) * (y - lo[0]) / (hi[0] - lo[0])
        lut.append(max(0, min(255, round((db + DRANGE) * LEVEL))) if y > 0 else 0)
    _lut_cache = lut
    return lut


CHUNK = 300.0  # 초 — 한 번에 그리는 길이 (30분을 한 번에 그리면 칸이 조금씩 밀렸다)


def spectrum(path: str, duration: float = 0.0, start: float = 0.0, cols_per_sec: int = COLS,
             bands: int = BANDS, cancel=lambda: False, max_secs: float | None = None) -> Spectrum | None:
    """소리 그림. 실패하면 None.

    1.1.12: 파일 중간으로 건너뛰지(탐색) 않는다. 가변 비트레이트 MP3 등은 건너뛰기가 0.1초~몇 초씩 어긋나서
    1.1.11에서는 5분 넘는 MP3가 같은 녹음인데도 '다름'으로 나왔다(사용자 시험). 그래서 ffmpeg 하나가 처음부터
    끝까지 12kHz 한 채널로 풀고, 그 샘플을 CHUNK초씩 잘라 그린다. start초는 앞 샘플을 버려서 맞춘다(0.0001초 단위).
    duration은 쓰지 않는다(길이 정보가 틀린 파일이 있어서 실제로 풀린 길이만큼 그린다)."""
    from PIL import Image

    ffmpeg = find_tool("ffmpeg")
    lut = linear_lut()
    if not ffmpeg or not lut:
        return None
    spc = RATE // cols_per_sec  # 칸 하나의 샘플 수
    args = [ffmpeg, "-v", "error", "-i", path, "-map", "0:a:0", "-vn", "-sn", "-dn", "-ac", "1", "-ar", str(RATE)]
    if max_secs:
        args += ["-t", f"{start + max_secs:.3f}"]
    args += ["-f", "s16le", "-"]
    try:
        proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                creationflags=_NO_WINDOW)
    except OSError:
        return None
    parts: list[Spectrum] = []
    try:
        skip = int(round(start * RATE)) * 2
        while skip > 0:
            got = proc.stdout.read(min(skip, 1 << 20))
            if not got:
                break
            skip -= len(got)
        chunk = int(CHUNK * RATE) * 2
        while True:
            if cancel():
                return None
            buf = _read_exact(proc.stdout, chunk)
            if len(buf) < spc * 2 * 2:  # 0.1초도 안 남았으면 끝
                break
            w = len(buf) // (spc * 2)
            buf = buf[:w * spc * 2]
            sp = _draw(ffmpeg, buf, w, cols_per_sec, bands, lut)
            if sp is None:
                return None
            parts.append(sp)
            if len(buf) < chunk:
                break
    finally:
        try:
            proc.kill()
        except OSError:
            pass
        proc.wait()
    if not parts:
        return None
    if len(parts) == 1:
        return parts[0]
    w = sum(p.cols for p in parts)
    img = Image.new("L", (w, bands))
    x = 0
    for p in parts:
        img.paste(Image.frombytes("L", (p.cols, bands), p.data), (x, 0))
        x += p.cols
    return Spectrum(w, img.tobytes())


def _read_exact(f, n: int) -> bytes:
    out = bytearray()
    while len(out) < n:
        got = f.read(n - len(out))
        if not got:
            break
        out += got
    return bytes(out)


def _draw(ffmpeg: str, pcm: bytes, w: int, cols_per_sec: int, bands: int, lut) -> Spectrum | None:
    """풀어 둔 샘플(12kHz 한 채널 16비트) → w칸 소리 그림."""
    from PIL import Image

    try:
        cp = subprocess.run([ffmpeg, "-v", "error", "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "-",
                             "-filter_complex", f"[0:a]{_spec_filter(w)}[o]", "-map", "[o]", "-frames:v", "1",
                             "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                            input=pcm, capture_output=True, timeout=120, creationflags=_NO_WINDOW, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if len(cp.stdout) != w * RAW_H:
        return None
    img = Image.frombytes("L", (w, RAW_H), cp.stdout).point(lut).resize((w, bands), Image.Resampling.BOX)
    return Spectrum(w, img.tobytes())


def _image(s: Spectrum, bands: int = BANDS):
    from PIL import Image

    return Image.frombytes("L", (s.cols, bands), s.data)


def loudness(s: Spectrum, bands: int = BANDS) -> bytes:
    """칸마다 평균 세기."""
    from PIL import Image

    return _image(s, bands).resize((s.cols, 1), Image.Resampling.BOX).tobytes()


def find_lag(a: bytes, b: bytes, per_sec: int, max_lag: float = MAX_LAG) -> tuple[int, float]:
    """b를 몇 칸 옮기면(+면 b가 늦음) a와 가장 잘 맞나. 칸별 세기 차이의 평균이 가장 작은 곳."""
    n = min(len(a), len(b))
    m = int(max_lag * per_sec)
    best, best_err = 0, float("inf")
    for lag in range(-m, m + 1):
        lo = max(0, -lag)
        hi = min(n, n - lag)
        if hi - lo < per_sec * 5:
            continue
        xa = a[lo:hi]
        xb = b[lo + lag:hi + lag]
        # 소리 크기 차이(전체 밝기)는 빼고 본다
        off = (sum(xb) - sum(xa)) / (hi - lo)
        err = sum(abs(x - y + off) for x, y in zip(xa, xb)) / (hi - lo)
        if err < best_err:
            best, best_err = lag, err
    return best, best_err


def compare(sa: Spectrum, sb: Spectrum, lag_cols: int = 0) -> FineResult:
    """sb(이 파일)를 lag_cols 칸 옮겨 sa(남길 파일)와 맞댄다."""
    from PIL import Image, Image as _I

    lo = max(0, -lag_cols)
    hi = min(sa.cols, sb.cols - lag_cols)
    if hi - lo < COLS * 2:
        return FineResult("unknown")
    ia = _image(sa).crop((lo, 0, hi, BANDS))
    ib = _image(sb).crop((lo + lag_cols, 0, hi + lag_cols, BANDS))
    w = hi - lo
    la = ia.resize((w, 1), Image.Resampling.BOX).tobytes()
    lb = ib.resize((w, 1), Image.Resampling.BOX).tobytes()
    loud = [i for i in range(w) if la[i] >= LOUD and lb[i] > 0]
    if len(loud) < COLS:
        return FineResult("unknown", compared=0.0)
    diffs = sorted(la[i] - lb[i] for i in loud)
    off = diffs[len(diffs) // 2]  # 가운데 값: + 면 이 파일이 작다
    if off:  # 작은 쪽의 바닥(0)은 맞춘 뒤에도 '그만큼 작은 소리까지는 모름'이라 off로 둔다
        ib = ib.point([max(0, min(255, v + off)) if v else max(0, off) for v in range(256)])
    # 1.1.12: 이웃한 두 칸(0.1초)씩 주파수 칸마다 큰 값을 쓴다. 짧은 소리(딸깍)가 0.005초 차이로 칸 경계를
    # 넘어가 옆 칸에 그려져도 같게 본다 (머리 정보가 없는 VBR MP3에서 '일부 다름'이 잘못 나왔다).
    from PIL import ImageChops

    for sh in POOL_SHIFTS:
        ia = ImageChops.lighter(ia, ia.transform(ia.size, _I.Transform.AFFINE, (1, 0, sh, 0, 1, 0)))
        ib = ImageChops.lighter(ib, ib.transform(ib.size, _I.Transform.AFFINE, (1, 0, sh, 0, 1, 0)))
    # 칸(시간)마다 주파수 칸이 이어지게 돌려 놓는다
    ta = ia.transpose(_I.Transpose.TRANSPOSE).tobytes()
    tb = ib.transpose(_I.Transpose.TRANSPOSE).tobytes()
    flag = [False] * w
    active = [False] * w
    for c in range(EDGE_COLS, w - EDGE_COLS):  # 1.1.12: 맨 앞·맨 끝(파일이 뚝 끊기는 곳)은 압축이 번져서 안 본다
        f = _col_diff(ta, tb, c, c)
        if f is None:
            continue
        active[c] = True
        if f >= MIN_CELLS:
            # 0.05초 어긋남은 봐준다: 이 파일의 칸을 남길 파일의 옆 칸으로 설명할 수 있거나(그 반대도) 하면 같다.
            # 한쪽에만 있는 짧은 효과음은 어느 쪽 옆 칸으로도 설명이 안 된다.
            near = [d for d in (-1, 1) if 0 <= c + d < w]
            fa = min([f] + [x for x in (_col_diff(ta, tb, c + d, c) for d in near) if x is not None])
            fb = min([f] + [x for x in (_col_diff(ta, tb, c, c + d) for d in near) if x is not None])
            flag[c] = fa >= MIN_CELLS or fb >= MIN_CELLS
    regions = _regions(flag)
    secs = sum(b - a for a, b in regions) / COLS
    compared = sum(active) / COLS
    res = FineResult("same", lag=lag_cols / COLS, level_db=off / LEVEL, compared=compared, diff_secs=secs,
                     regions=[((a + lo) / COLS, (b + lo) / COLS) for a, b in regions])
    if compared <= 0:
        res.verdict = "unknown"
    elif secs / compared > DIFF_FRAC:
        res.verdict = "diff"
    elif secs >= SAME_MAX_SECS:
        res.verdict = "partial"
    return res


def _col_diff(ta: bytes, tb: bytes, ca: int, cb: int) -> int | None:
    """한 칸의 주파수 칸들 가운데, 그 칸의 가장 큰 소리에서 GATE_DB 안에 드는(들리는) 칸 중 DIFF_DB 넘게 다른 수.
    MP3가 지우는 작은 소리(가려서 안 들리는 것)는 GATE 밖이라 세지 않는다. 둘 다 조용하면 None."""
    a = ta[ca * BANDS:(ca + 1) * BANDS]
    b = tb[cb * BANDS:(cb + 1) * BANDS]
    m = max(max(a), max(b))
    if m < LOUD_CELL:
        return None
    thr = m - GATE
    big = big2 = 0
    for x, y in zip(a, b):
        if (x >= thr or y >= thr) and (x - y > DIFF or y - x > DIFF):
            big += 1
            if x - y > DIFF2 or y - x > DIFF2:
                big2 += 1
    # 1.1.12: 종소리·알림음처럼 주파수 칸 2~3개에만 크게 들어간 소리도 잡는다 (윈도우 점검에서 4칸 기준으로는
    # 말소리에 섞인 알림음을 많이 놓쳤다). 압축만 바꾼 짝은 18dB 넘게 다른 칸이 거의 없다.
    return max(big, MIN_CELLS) if big2 >= MIN_CELLS2 else big


def _regions(flag: list[bool]) -> list[tuple[int, int]]:
    out: list[list[int]] = []
    i, n = 0, len(flag)
    while i < n:
        if flag[i]:
            j = i
            while j < n and flag[j]:
                j += 1
            if out and i - out[-1][1] <= MERGE_GAP:
                out[-1][1] = j
            else:
                out.append([i, j])
            i = j
        else:
            i += 1
    return [(a, b) for a, b in out if b - a >= MIN_REGION]


def align(path_a: str, path_b: str, dur_a: float = 0.0, dur_b: float = 0.0) -> float | None:
    """앞 ALIGN_SECS초로 b가 a보다 몇 초 늦는지 (0.01초 단위로 찾고 1.1.12부터 0.001초 단위로 다듬는다).

    ffmpeg는 실제로 읽은 소리 길이를 그림 폭에 맞추므로, 두 파일 모두 실제로 있는 길이만큼만 읽는다."""
    secs = ALIGN_SECS + MAX_LAG
    known = [d for d in (dur_a, dur_b) if d > 0]
    if known:
        secs = min(secs, min(known) - 0.2)
    if secs < 6:
        return 0.0
    sa = spectrum(path_a, cols_per_sec=100, bands=8, max_secs=secs)
    sb = spectrum(path_b, cols_per_sec=100, bands=8, max_secs=secs)
    if not sa or not sb:
        return None
    la, lb = loudness(sa, 8), loudness(sb, 8)
    lag, _err = find_lag(la, lb, 100)
    fine = _refine_lag(path_a, path_b, lag / 100, la, secs)
    return fine if fine is not None else lag / 100


FINE_CPS = 1000  # 1.1.12: 시작 맞추기를 0.001초 단위로 다듬을 때 1초에 칸 수 (RATE를 나누어떨어지게)
FINE_WIN = 8.0  # 초 — 소리가 가장 많이 바뀌는 곳 8초로 다듬는다
FINE_SPAN = 0.012  # 초 — 0.01초 단위로 찾은 값에서 앞뒤 이만큼까지


def _refine_lag(path_a: str, path_b: str, coarse: float, la: bytes, secs: float) -> float | None:
    """0.01초 단위로 찾은 밀림을 0.001초 단위로 다듬는다. 머리 정보가 없는 MP3는 앞에 0.025초쯤 빈 소리가
    붙는데, 0.03초로 맞추면 0.005초 어긋나서 딸깍 소리가 옆 칸으로 넘어가 '일부 다름'이 잘못 나왔다."""
    pad = abs(coarse) + FINE_SPAN + 0.05
    if secs - pad * 2 < FINE_WIN + 1:
        return None
    # 남길 파일에서 세기가 가장 많이 바뀌는 FINE_WIN초 (조용한 곳에서는 밀림을 잴 수 없다)
    w = int(FINE_WIN * 100)
    lo_c, hi_c = int(pad * 100) + 1, int((secs - pad) * 100) - w
    if hi_c <= lo_c:
        return None
    best_t, best_v = lo_c, -1.0
    for c in range(lo_c, hi_c, 50):
        seg = la[c:c + w]
        if len(seg) < w:
            break
        m = sum(seg) / w
        v = sum((x - m) ** 2 for x in seg[::2])
        if v > best_v:
            best_t, best_v = c, v
    t0 = best_t / 100
    sa = spectrum(path_a, start=t0, cols_per_sec=FINE_CPS, bands=8, max_secs=FINE_WIN)
    sb_start = t0 + coarse - FINE_SPAN
    sb = spectrum(path_b, start=sb_start, cols_per_sec=FINE_CPS, bands=8, max_secs=FINE_WIN + 2 * FINE_SPAN)
    if not sa or not sb:
        return None
    a, b = loudness(sa, 8), loudness(sb, 8)
    span = int(round(2 * FINE_SPAN * FINE_CPS))
    n = min(len(a), len(b) - span)
    if n < FINE_CPS * 2:
        return None
    a = a[:n]
    off_a = sum(a) / n
    best_k, best_err = None, float("inf")
    for k in range(span + 1):
        xb = b[k:k + n]
        off = sum(xb) / n - off_a
        err = sum(abs(x - y + off) for x, y in zip(a, xb))
        if err < best_err:
            best_k, best_err = k, err
    if best_k is None or best_k in (0, span):  # 끝에 걸리면 믿지 않는다
        return None
    return round(sb_start + best_k / FINE_CPS - t0, 3)


def compare_files(path_a: str, dur_a: float, path_b: str, dur_b: float,
                  cache: dict | None = None) -> FineResult:
    """a = 남길 파일, b = 이 파일. cache는 경로 → Spectrum (같은 검사 안에서 다시 안 만들게)."""
    cache = cache if cache is not None else {}
    lag = align(path_a, path_b, dur_a, dur_b)
    if lag is None:
        return FineResult("unknown")
    sa, sb = _pair_spectra(path_a, dur_a, path_b, dur_b, lag, cache)
    if not sa or not sb:
        return FineResult("unknown")
    res = compare(sa, sb, 0)
    res.lag = lag
    return res


def _pair_spectra(path_a, dur_a, path_b, dur_b, lag, cache, cancel=lambda: False):
    """늦게 시작하는 쪽을 lag초만큼 건너뛰고 그린다 (0.01초 단위로 맞춰야 말소리 시작·끝이 안 어긋난다)."""
    sa_start, sb_start = (0.0, lag) if lag > 0 else (-lag, 0.0)
    out = []
    for p, st in ((path_a, sa_start), (path_b, sb_start)):
        key = (p, round(st, 3))
        if key not in cache:
            cache[key] = spectrum(p, start=st, cancel=cancel)
        out.append(cache[key])
    return out[0], out[1]


# ---------- 저장 (cache.db audio_fine) ----------
class FineCache(RowCache):
    """짝마다 결과를 저장한다. key = 이 파일, kept = 남길 파일(비교 기준)."""

    TABLE = "audio_fine"
    COLS = ("key", "kept", "size", "mtime", "ksize", "kmtime", "ver", "result", "updated")
    KEYS = 2
    SCHEMA = ("key TEXT, kept TEXT, size INTEGER, mtime REAL, ksize INTEGER, kmtime REAL, ver INTEGER, result TEXT,"
              " updated REAL, PRIMARY KEY (key, kept)")

    def get(self, kept, mine) -> FineResult | None:
        import json

        from bangju.core import winfs

        row = self.row(winfs.norm(mine.path), winfs.norm(kept.path))
        if (not row or row[2] != mine.size or abs(row[3] - mine.mtime) > 1e-6 or row[4] != kept.size
                or abs(row[5] - kept.mtime) > 1e-6 or row[6] != VERSION):
            return None
        d = json.loads(row[7])
        d["regions"] = [tuple(x) for x in d.get("regions", [])]
        return FineResult(**d)

    def put(self, kept, mine, res: FineResult) -> None:
        import dataclasses
        import json
        import time

        from bangju.core import winfs

        self.keep(winfs.norm(mine.path), winfs.norm(kept.path), mine.size, mine.mtime, kept.size, kept.mtime,
                  VERSION, json.dumps(dataclasses.asdict(res)), time.time())


# ---------- 묶음에 쓰기 ----------
def _key(p: str) -> str:
    from bangju.core import winfs

    return winfs.norm(p)


class Comparer:
    """한 검사 안에서 소리 그림·정렬 결과를 다시 쓰고, 짝 결과는 cache.db에도 저장한다."""

    def __init__(self, cache: FineCache | None = None, known: dict | None = None, compute: bool = True,
                 cancel=lambda: False, current=None):
        import threading

        self.cache = cache
        self.known = known if known is not None else {}  # (남길 대표, 이 대표) → FineResult
        self.compute = compute
        self.cancel = cancel
        self.current = current
        self.spectra: dict[str, Spectrum | None] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._lock = threading.Lock()
        self.computed = 0

    def _spectrum(self, path: str, duration: float, start: float = 0.0) -> Spectrum | None:
        key = (path, round(start, 3))
        with self._lock:
            lk = self._locks.setdefault(path, __import__("threading").Lock())
        with lk:
            if key not in self.spectra:
                if self.current:
                    self.current(path)
                self.spectra[key] = spectrum(path, start=start, cancel=self.cancel)
            return self.spectra[key]

    def pair(self, kept, kdur: float, mine, mdur: float) -> FineResult | None:
        k = (kept.path, mine.path)
        if k in self.known:
            return self.known[k]
        if self.cache:
            got = self.cache.get(kept, mine)
            if got is not None:
                self.known[k] = got
                return got
        if not self.compute or self.cancel():
            return None
        lag = align(kept.path, mine.path, kdur, mdur)
        if lag is None:
            res = FineResult("unknown")
        else:
            sa = self._spectrum(kept.path, kdur, 0.0 if lag > 0 else -lag)
            sb = self._spectrum(mine.path, mdur, lag if lag > 0 else 0.0)
            res = compare(sa, sb, 0) if (sa and sb) else FineResult("unknown")
            res.lag = lag
        if self.cancel():
            return None
        self.known[k] = res
        self.computed += 1
        if self.cache:
            self.cache.put(kept, mine, res)
        return res

    def forget_spectra(self, paths):
        """다 쓴 소리 그림을 내려놓는다 (30분 소리 하나에 1MB쯤)."""
        drop = set(paths)
        with self._lock:
            for k in [k for k in self.spectra if k[0] in drop]:
                self.spectra.pop(k, None)


def _dur(g, path: str) -> float:
    f = g.feature(path)
    return f.duration if f else 0.0


def refine_groups(groups: list, comparer: Comparer, preferred: list[str] | None = None, workers: int = 2,
                  progress=None, mapping: dict | None = None) -> tuple[list, int]:
    """비슷한 소리 묶음은 같은 녹음끼리 다시 나누고, 비슷한 영상은 남길 파일과 소리를 끝까지 맞대 g.fine에 적는다.

    돌려주는 값: (새 묶음 목록, 나눠서 늘어난 묶음 수). 멈추면(cancel) 그때까지 본 것만 반영한다."""
    from concurrent.futures import ThreadPoolExecutor

    jobs = []
    for g in groups:
        if g.kind != "similar":
            continue
        kind = g.files[g.keeper].kind
        if kind == "audio":
            jobs.append(("audio", g))
        elif kind == "video" and g.audio:
            jobs.append(("video", g))
    total = len(jobs)
    done = 0
    results: dict[int, object] = {}

    def run(job):
        kind, g = job
        if comparer.cancel():
            return None
        return _split_audio(g, comparer, preferred) if kind == "audio" else _annotate_video(g, comparer)

    with ThreadPoolExecutor(max_workers=max(1, min(workers, 4))) as pool:
        for job, out in zip(jobs, pool.map(run, jobs)):
            done += 1
            results[id(job[1])] = out
            if progress:
                progress(done, total)
    new: list = []
    extra = 0
    for g in groups:
        out = results.get(id(g))
        if isinstance(out, list):  # 소리 묶음을 나눈 결과
            new.extend(out)
            extra += max(0, len(out) - 1)
        else:
            new.append(g)
        if mapping is not None:  # 1.1.12: 원래 묶음 → 바뀐 묶음 (고른 것만 정밀 검사할 때)
            mapping[id(g)] = out if isinstance(out, list) else [g]
    new.sort(key=lambda g: g.reclaimable, reverse=True)
    for i, g in enumerate(new, start=1):
        g.gid = i
    return new, extra


def can_refine(g) -> bool:
    """소리 정밀 검사를 할 수 있는 묶음: 비슷한 소리·영상 묶음."""
    return g.kind == "similar" and g.files[g.keeper].kind in ("audio", "video")


def _annotate_video(g, comparer: Comparer):
    from bangju.core import audiocheck

    keeper = g.files[g.keeper]
    kinfo = g.audio.get(keeper.path)
    if not kinfo or not kinfo.tracks:
        g.fine_checked = True  # 소리가 없거나 읽지 못함: 맞댈 것이 없다
        return None
    done_reps: dict[str, FineResult | None] = {}
    complete = True
    for f in g.files:
        if f.path == keeper.path or g.same_as_keeper(f.path):
            continue
        rel = audiocheck.relate(g.audio.get(f.path), kinfo)
        if rel.verdict != "same":  # 지문으로 이미 다르게 나온 것은 그대로
            continue
        rep = g.reps.get(f.path, f.path)
        if rep not in done_reps:
            done_reps[rep] = comparer.pair(keeper, _dur(g, keeper.path), f, _dur(g, f.path))
        res = done_reps[rep]
        if res is not None:
            g.fine[f.path] = res
        else:
            complete = False
    comparer.forget_spectra([f.path for f in g.files])
    if complete:
        g.fine_checked = True
    return None


def _split_audio(g, comparer: Comparer, preferred):
    """같은 녹음끼리 나눈다. 대표(내용이 바이트까지 같은 파일끼리 하나)마다 품질 좋은 것부터 묶음 대표와 견준다.

    1.1.12: 짝이 없는(혼자 남은) 파일은 목록에서 빼지 않는다 — 가장 큰 묶음에 '소리 일부 다름'으로 붙여 둔다.
    모두가 서로 다르면 묶음을 그대로 두고 표시만 한다 (1.1.11은 이런 묶음이 통째로 사라졌다)."""
    from bangju.core import similar
    from bangju.core.dupes import DuplicateGroup

    by_rep: dict[str, list] = {}
    for f in g.files:
        by_rep.setdefault(g.reps.get(f.path, f.path), []).append(f)
    rep_file = {r: min(fs, key=lambda f: f.path.lower()) for r, fs in by_rep.items()}
    order = sorted(by_rep, key=lambda r: similar._quality_key(rep_file[r], g.feature(r), preferred or []))
    keeper_rep = g.reps.get(g.files[g.keeper].path, g.files[g.keeper].path)
    if keeper_rep in order:
        order.remove(keeper_rep)
        order.insert(0, keeper_rep)
    clusters: list[list[str]] = []
    seen: dict[tuple[str, str], FineResult] = {}  # (묶음 대표, 이 대표) → 결과
    for r in order:
        placed = False
        for c in clusters:
            res = comparer.pair(rep_file[c[0]], _dur(g, c[0]), rep_file[r], _dur(g, r))
            if res is None:  # 멈췄거나 계산하지 않음 → 나누지 않는다
                comparer.forget_spectra([f.path for f in g.files])
                return None
            seen[(c[0], r)] = res
            if res.verdict in ("same", "unknown"):
                c.append(r)
                placed = True
                break
        if not placed:
            clusters.append([r])
    comparer.forget_spectra([f.path for f in g.files])

    def n_files(c):
        return sum(len(by_rep[r]) for r in c)

    multi = [c for c in clusters if n_files(c) >= 2]
    singles = [c[0] for c in clusters if n_files(c) < 2]
    if len(multi) <= 1 and not singles:  # 모두 같은 녹음
        for c in clusters:
            for r in c[1:]:
                for f in by_rep[r]:
                    g.fine[f.path] = seen[(c[0], r)]
        g.fine_checked = True
        return None
    if not multi:  # 모두 서로 다름: 묶음은 그대로 두고 남길 파일과 견준 결과만 적는다
        for r in order[1:]:
            res = seen.get((order[0], r))
            for f in by_rep[r]:
                if res is not None:
                    g.fine[f.path] = res
        g.split_from = 0
        g.fine_checked = True
        return None
    main = max(multi, key=n_files)
    attach: dict[str, FineResult] = {}
    for r in singles:  # 혼자 남은 것은 가장 큰 묶음에 '다름'으로 붙인다
        res = seen.get((main[0], r)) or seen.get((r, main[0]))
        attach[r] = res or FineResult("partial")
    out = []
    for c in multi:
        members = list(c) + ([r for r in singles] if c is main else [])
        files = [f for r in members for f in by_rep[r]]
        files.sort(key=lambda f: f.path.lower())
        feats = {r: g.features[r] for r in members if r in g.features}
        file_feats = [feats.get(g.reps.get(f.path, f.path)) for f in files]
        own = {g.reps.get(f.path, f.path) for f in files} - set(attach)  # 남길 파일은 같은 녹음 쪽에서만
        cand = [i for i, f in enumerate(files) if g.reps.get(f.path, f.path) in own]
        k = min(cand, key=lambda i: similar._quality_key(files[i], file_feats[i], preferred or []))
        ng = DuplicateGroup(0, max(f.size for f in files), "similar:" + files[k].path, files, k,
                            similar._keep_reason(files, k, file_feats, preferred or []), kind="similar",
                            reps={f.path: g.reps.get(f.path, f.path) for f in files}, features=feats)
        similar.recompute_sims(ng)
        kr = g.reps.get(files[k].path, files[k].path)
        for f in files:
            r = g.reps.get(f.path, f.path)
            if r == kr:
                continue
            ng.fine[f.path] = attach[r] if r in attach else (seen.get((c[0], r)) or FineResult("same"))
        ng.split_from = len(multi)
        ng.fine_checked = True
        out.append(ng)
    return out
