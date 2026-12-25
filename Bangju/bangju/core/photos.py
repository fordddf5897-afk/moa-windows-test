"""사진 엔진: 찍은 날짜·위치 읽기, 연사(연달아 찍은 비슷한 사진) 묶기, 가장 선명한 사진 고르기.

방주의 [사진 정리] 탭과 규칙 정리('찍은 날짜로'), 그리고 여행 플래너(웹·휴대폰, NAS 동기화)가
같이 쓴다. 여행 플래너는 Python을 직접 부를 수 없으니 export_json()이 만든 JSON 파일을 읽는다(형식은 아래).

- 찍은 날짜: EXIF DateTimeOriginal(+ SubSecTimeOriginal, OffsetTimeOriginal). 없으면 DateTime(0x0132).
  둘 다 없으면 '모름'(파일 수정 날짜로 대신하지 않는다: 받은 날짜일 수 있어서).
- 위치: EXIF GPS(위도·경도, 도 단위 소수). 휴대폰이 위치 저장을 켰을 때만 있다.
- HEIC/HEIF(아이폰 사진): pillow-heif가 있으면 읽는다.
- 연사 묶기: 같은 기기로 찍은 사진을 시각 순으로 놓고, 앞 사진과 gap_seconds 안에 찍혔고
  지각 해시가 비슷하면(min_similarity) 한 묶음. 2장 이상인 묶음만 연사로 본다.
- 선명도: 사진을 640px 안쪽으로 줄여 라플라시안(가장자리) 값의 분산. 같은 장면끼리 비교할 때만 의미가 있다.
- 결과는 cache.db의 photo_info에 저장해 두고, 크기·수정 시각이 그대로면 다시 읽지 않는다.
- 1.2.0: 밝기(평균)·대비(표준편차)·아주 어두운/밝은 점의 비율로 실패 사진(흐림·어두움·너무 밝음·한 색)을 고르고,
  '비슷한 사진'은 연사가 아니어도 정한 시간(기본 5분) 안에 찍은 비슷한 사진을 한 묶음으로(사이에 다른 사진이 끼어도),
  찍은 날짜가 없으면 파일 이름(IMG_20240503_142210 등)으로 짐작한다. AI 그림 정보(core.aiimage)도 같이 읽는다.

JSON 형식 (format "bangju-photos", version 1):
{
  "format": "bangju-photos", "version": 1, "created": "2026-12-10T16:40:00+09:00", "root": "D:\\사진\\여행",
  "photos": [
    {"file": "2024 오사카/IMG_0001.HEIC",   # root 기준, '/'로 구분
     "taken": "2024-05-03T14:22:10.120+09:00" | null,   # 시간대를 알면 붙임
     "taken_local": "2024-05-03T14:22:10" | null,       # 사진기에 찍힌 그대로의 시각
     "lat": 34.6687 | null, "lon": 135.5013 | null,
     "camera": "Apple iPhone 15", "width": 4032, "height": 3024, "size": 2345678,
     "sharpness": 412.5, "burst": "b3" | null, "best": true | false}
  ],
  "bursts": [{"id": "b3", "count": 5, "best": "2024 오사카/IMG_0003.HEIC", "files": [...]}]
}
"""

from __future__ import annotations

import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Callable

from bangju.core import winfs
from bangju.core.rowcache import RowCache
from bangju.core.scanner import Cancelled

PHOTO_EXT = {"jpg", "jpeg", "jfif", "heic", "heif", "png", "webp", "tif", "tiff", "avif"}
EXIF_IFD, GPS_IFD = 0x8769, 0x8825
T_DATETIME, T_MAKE, T_MODEL = 0x0132, 0x010F, 0x0110
T_ORIGINAL, T_SUBSEC, T_OFFSET = 0x9003, 0x9291, 0x9011
CACHE_VERSION = 2  # 1.2.0: 밝기·대비·AI 정보·이름 날짜

_heif_done = False


def enable_heif() -> bool:
    """pillow-heif가 있으면 Pillow가 HEIC/HEIF를 열 수 있게 한다 (한 번만)."""
    global _heif_done
    if _heif_done:
        return True
    try:
        import pillow_heif

        pillow_heif.register_heif_opener()
        _heif_done = True
    except Exception:  # noqa: BLE001 - 없으면 HEIC는 건너뛴다
        return False
    return True


def is_photo(name: str) -> bool:
    return os.path.splitext(name)[1].lower().lstrip(".") in PHOTO_EXT


@dataclass
class PhotoInfo:
    path: str
    size: int
    mtime: float
    taken_local: str = ""  # "2024-05-03T14:22:10.120" (사진기 시각 그대로)
    offset: str = ""  # "+09:00" (알면)
    lat: float | None = None
    lon: float | None = None
    make: str = ""
    model: str = ""
    width: int = 0
    height: int = 0
    phash: int | None = None
    sharpness: float = 0.0
    error: str = ""
    brightness: float = -1.0  # 1.2.0: 640px 흑백 평균 (0~255, 모르면 -1)
    contrast: float = -1.0  # 표준편차
    dark: float = 0.0  # 아주 어두운 점(25 아래) 비율
    bright: float = 0.0  # 아주 밝은 점(245 넘음) 비율
    ai: dict | None = None  # core.aiimage.AiInfo.to_dict()
    name_date: str = ""  # 파일 이름으로 짐작한 찍은 시각 (EXIF에 날짜가 없을 때만)

    @property
    def name(self) -> str:
        return os.path.basename(self.path)

    @property
    def camera(self) -> str:
        if self.model and self.make and self.model.lower().startswith(self.make.lower()):
            return self.model
        return " ".join(x for x in (self.make, self.model) if x)

    @property
    def taken_dt(self) -> datetime | None:
        if not self.taken_local:
            return None
        try:
            return datetime.fromisoformat(self.taken_local)
        except ValueError:
            return None

    @property
    def taken_ts(self) -> float | None:
        """정렬·간격 계산용 (사진기 시각을 그대로 숫자로)."""
        d = self.taken_dt
        return d.replace(tzinfo=timezone.utc).timestamp() if d else None

    @property
    def taken_iso(self) -> str | None:
        if not self.taken_local:
            return None
        return self.taken_local + self.offset if self.offset else self.taken_local

    @property
    def ai_info(self):
        from bangju.core import aiimage

        return aiimage.AiInfo.from_dict(self.ai)

    @property
    def is_camera(self) -> bool:
        """사진기·휴대폰으로 찍은 사진(기종이나 찍은 날짜가 있음). AI 그림·캡처는 아님."""
        return not self.ai and bool(self.make or self.model or self.taken_local)


# ---------- EXIF 읽기 ----------
def _exif_dt(text) -> str:
    """'2024:05:03 14:22:10' → '2024-05-03T14:22:10'"""
    if not text:
        return ""
    t = str(text).strip().replace("\x00", "")
    try:
        d = datetime.strptime(t[:19], "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return ""
    if d.year < 1980:
        return ""
    return d.isoformat()


def _ratio(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError, ZeroDivisionError):
        try:
            return float(v[0]) / float(v[1])
        except Exception:  # noqa: BLE001
            return 0.0


def _gps(g) -> tuple[float | None, float | None]:
    try:
        lat_v, lon_v = g.get(2), g.get(4)
        if not lat_v or not lon_v:
            return None, None
        lat = _ratio(lat_v[0]) + _ratio(lat_v[1]) / 60 + _ratio(lat_v[2]) / 3600
        lon = _ratio(lon_v[0]) + _ratio(lon_v[1]) / 60 + _ratio(lon_v[2]) / 3600
        if str(g.get(1, "N")).upper().startswith("S"):
            lat = -lat
        if str(g.get(3, "E")).upper().startswith("W"):
            lon = -lon
        if (abs(lat) < 1e-9 and abs(lon) < 1e-9) or abs(lat) > 90 or abs(lon) > 180:
            return None, None
        return round(lat, 6), round(lon, 6)
    except Exception:  # noqa: BLE001
        return None, None


_NAME_DATE = re.compile(
    r"(?<!\d)((?:19|20)\d{2})[-_.]?(0[1-9]|1[0-2])[-_.]?(0[1-9]|[12]\d|3[01])"
    r"(?:[-_ T.]?([01]\d|2[0-3])[-_.:]?([0-5]\d)[-_.:]?([0-5]\d)\d{0,3})?(?!\d)")


def date_from_name(name: str) -> str:
    """파일 이름 속 날짜·시각 → '2024-05-03T14:22:10' (없으면 ''). IMG_20240503_142210, KakaoTalk_20240503_…,
    Screenshot_2024-05-03-14-22-10, 20240503_142210 같은 꼴. 날짜만 있으면 그날 0시."""
    base = os.path.splitext(os.path.basename(name))[0]
    for m in _NAME_DATE.finditer(base):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if not (1990 <= y <= datetime.now().year + 1):
            continue
        hh, mm, ss = (int(m.group(i)) if m.group(i) else 0 for i in (4, 5, 6))
        try:
            return datetime(y, mo, d, hh, mm, ss).isoformat()
        except ValueError:
            continue
    return ""


def read_photo(path: str, with_pixels: bool = True) -> PhotoInfo:
    """사진 하나를 읽는다. with_pixels=False면 EXIF만 (규칙 정리용, 빠름)."""
    from PIL import Image, ImageFilter, ImageOps, ImageStat

    from bangju.core import aiimage, similar

    enable_heif()
    try:
        st = os.stat(winfs.long_path(path))
    except OSError as e:
        return PhotoInfo(path, 0, 0.0, error=f"읽을 수 없어요 ({e.strerror or e})")
    info = PhotoInfo(path, st.st_size, st.st_mtime)
    try:
        with Image.open(winfs.long_path(path)) as im:
            info.width, info.height = im.size
            exif = im.getexif()
            sub = exif.get_ifd(EXIF_IFD) if exif else {}
            info.taken_local = _exif_dt(sub.get(T_ORIGINAL)) or _exif_dt(exif.get(T_DATETIME))
            if info.taken_local:
                ss = str(sub.get(T_SUBSEC) or "").strip().replace("\x00", "")
                if ss.isdigit():
                    info.taken_local += "." + (ss + "000")[:3]
                off = str(sub.get(T_OFFSET) or "").strip().replace("\x00", "")
                if len(off) == 6 and off[0] in "+-" and off[3] == ":":
                    info.offset = off
            info.make = str(exif.get(T_MAKE) or "").strip().replace("\x00", "")
            info.model = str(exif.get(T_MODEL) or "").strip().replace("\x00", "")
            if exif:
                info.lat, info.lon = _gps(exif.get_ifd(GPS_IFD))
            if with_pixels:  # 1.2.0: AI 그림 정보 (글 조각·EXIF·알파에 숨긴 정보) — 날짜만 볼 때는 안 읽음
                try:
                    ai = aiimage.read_ai(im, winfs.long_path(path), True)
                    info.ai = ai.to_dict() if ai else None
                except Exception:  # noqa: BLE001 - AI 정보는 못 읽어도 사진은 그대로
                    info.ai = None
            if not info.taken_local:
                info.name_date = date_from_name(path)
            if with_pixels:
                try:
                    im.draft("L", (800, 800))  # JPEG는 작게 풀어서 빠르게
                except Exception:  # noqa: BLE001
                    pass
                im2 = ImageOps.exif_transpose(im).convert("L")
                im2.thumbnail((640, 640))
                info.phash = similar.phash32(im2.resize((32, 32), Image.Resampling.LANCZOS).tobytes())
                lap = im2.filter(ImageFilter.Kernel((3, 3), [0, 1, 0, 1, -4, 1, 0, 1, 0], scale=1, offset=128))
                w, h = lap.size
                if w > 4 and h > 4:
                    lap = lap.crop((1, 1, w - 1, h - 1))  # 가장자리 1px은 필터가 건드리지 않아 원래 값이 남는다
                info.sharpness = round(float(ImageStat.Stat(lap).var[0]), 2)
                st2 = ImageStat.Stat(im2)
                info.brightness = round(float(st2.mean[0]), 1)
                info.contrast = round(float(st2.stddev[0]), 1)
                hist = im2.histogram()
                n = max(1, sum(hist))
                info.dark = round(sum(hist[:25]) / n, 3)
                info.bright = round(sum(hist[246:]) / n, 3)
    except Exception as e:  # noqa: BLE001 - 열 수 없는 사진
        info.error = f"사진을 열 수 없어요 ({type(e).__name__})"
    return info


def taken_datetime(path: str) -> datetime | None:
    """찍은 날짜만 (규칙 정리 '찍은 날짜로'). 모르면 None."""
    return read_photo(path, with_pixels=False).taken_dt


# ---------- 캐시 ----------
class PhotoCache(RowCache):
    TABLE = "photo_info"
    COLS = ("key", "size", "mtime", "ver", "data", "updated")
    SCHEMA = "key TEXT PRIMARY KEY, size INTEGER, mtime REAL, ver INTEGER, data TEXT, updated REAL"

    def get(self, path: str, size: int, mtime: float) -> PhotoInfo | None:
        row = self.row(winfs.norm(path))
        if not row or row[1] != size or abs(row[2] - mtime) > 1e-6 or row[3] != CACHE_VERSION:
            return None
        try:
            d = json.loads(row[4])
            d["path"] = path
            return PhotoInfo(**d)
        except (ValueError, TypeError):
            return None

    def put(self, info: PhotoInfo) -> None:
        d = asdict(info)
        d.pop("path")
        self.keep(winfs.norm(info.path), info.size, info.mtime, CACHE_VERSION, json.dumps(d, ensure_ascii=False), time.time())


# ---------- 모으기 ----------
@dataclass
class ScanResult:
    root: str
    photos: list[PhotoInfo]
    skipped_dirs: list[tuple[str, str]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    where: dict = field(default_factory=dict)  # 1.2.0: 경로 → (도시, 나라 코드, km) — trips.locate


def collect(root: str, subfolders: bool = True, excluded_names: list[str] | None = None,
            protected: list[str] | None = None, quarantine_name: str = "_정리대기",
            cancel: Callable[[], bool] = lambda: False) -> tuple[list[str], list[tuple[str, str]]]:
    """root 아래 사진 파일 경로. 프로그램·게임·개발 폴더와 방주 자신은 건너뛴다."""
    from bangju.core import appdirs

    skip = {n.casefold() for n in (excluded_names or [])} | {quarantine_name.casefold()}
    out: list[str] = []
    skipped: list[tuple[str, str]] = []
    stack = [(root, True)]
    while stack:
        if cancel():
            raise Cancelled()
        d, is_root = stack.pop()
        try:
            with os.scandir(winfs.long_path(d)) as it:
                entries = list(it)
        except OSError:
            continue
        if not is_root:
            files, dirs = set(), set()
            for e in entries:
                try:
                    (dirs if e.is_dir(follow_symlinks=False) else files).add(e.name.lower())
                except OSError:
                    pass
            why = appdirs.classify(d, files, dirs)
            if why:
                skipped.append((d, why))
                continue
        for e in sorted(entries, key=lambda x: x.name.casefold()):
            p = os.path.join(d, e.name)
            try:
                if winfs.is_link_or_junction(e):
                    continue
                if e.is_dir(follow_symlinks=False):
                    if subfolders and e.name.casefold() not in skip and not e.name.startswith(".") \
                            and not winfs.under_any(p, protected or []):
                        stack.append((p, False))
                    continue
                if not is_photo(e.name):
                    continue
                st = e.stat(follow_symlinks=False)
            except OSError:
                continue
            if winfs.is_cloud_only(st) or winfs.is_system(st) or st.st_size == 0:
                continue
            out.append(p)
    return out, skipped


def scan(root: str, subfolders: bool = True, cache: PhotoCache | None = None, workers: int = 2,
         excluded_names: list[str] | None = None, protected: list[str] | None = None,
         quarantine_name: str = "_정리대기", cancel: Callable[[], bool] = lambda: False,
         progress: Callable[[str, int, int], None] | None = None) -> ScanResult:
    paths, skipped = collect(root, subfolders, excluded_names, protected, quarantine_name, cancel)
    res = ScanResult(root, [], skipped)
    todo: list[str] = []
    for p in paths:
        hit = None
        if cache:
            try:
                st = os.stat(winfs.long_path(p))
                hit = cache.get(p, st.st_size, st.st_mtime)
            except OSError:
                continue
        if hit:
            res.photos.append(hit)
        else:
            todo.append(p)
    total = len(todo)
    if progress:
        progress(f"사진 {len(paths):,}장 중 새로 읽을 것 {total:,}장", 0, total)
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futures = [ex.submit(read_photo, p) for p in todo]
        try:
            for i, fut in enumerate(futures, start=1):
                if cancel():
                    raise Cancelled()
                info = fut.result()
                if info.error:
                    res.errors.append(f"{info.path}: {info.error}")
                if cache and not info.error:
                    cache.put(info)
                res.photos.append(info)
                if progress and (i % 10 == 0 or i == total):
                    progress(f"사진 읽는 중… {i:,} / {total:,}", i, total)
        finally:
            for f in futures:
                f.cancel()
    res.photos.sort(key=lambda x: (x.taken_ts is None, x.taken_ts or 0, x.path.casefold()))
    return res


# ---------- 연사 묶기 ----------
@dataclass
class Burst:
    id: str
    photos: list[PhotoInfo]  # 찍은 순서
    best: int  # photos 안의 번호

    @property
    def start(self) -> datetime | None:
        return self.photos[0].taken_dt

    @property
    def span_seconds(self) -> float:
        a, b = self.photos[0].taken_ts, self.photos[-1].taken_ts
        return (b - a) if a is not None and b is not None else 0.0

    @property
    def reclaimable(self) -> int:
        return sum(p.size for i, p in enumerate(self.photos) if i != self.best)


def similarity(a: int | None, b: int | None) -> float:
    if a is None or b is None:
        return 0.0
    return 1 - bin(a ^ b).count("1") / 64


def pick_best(photos: list[PhotoInfo]) -> int:
    """가장 선명한 사진. 같으면 화소가 큰 것, 그다음 먼저 찍은 것."""
    return max(range(len(photos)), key=lambda i: (photos[i].sharpness, photos[i].width * photos[i].height, -i))


def find_bursts(photos: list[PhotoInfo], gap_seconds: float = 3.0, min_similarity: float = 0.8) -> list[Burst]:
    """연달아 찍은 비슷한 사진 묶음 (2장 이상)."""
    by_camera: dict[str, list[PhotoInfo]] = {}
    for p in photos:
        if p.error or p.taken_ts is None or p.phash is None:
            continue
        by_camera.setdefault(p.camera.casefold(), []).append(p)
    groups: list[list[PhotoInfo]] = []
    for items in by_camera.values():
        items.sort(key=lambda x: (x.taken_ts, x.path.casefold()))
        cur = [items[0]]
        for p in items[1:]:
            prev = cur[-1]
            close = p.taken_ts - prev.taken_ts <= gap_seconds
            if close and similarity(p.phash, prev.phash) >= min_similarity:
                cur.append(p)
            else:
                if len(cur) > 1:
                    groups.append(cur)
                cur = [p]
        if len(cur) > 1:
            groups.append(cur)
    groups.sort(key=lambda g: (g[0].taken_ts, g[0].path.casefold()))
    return [Burst(f"b{i}", g, pick_best(g)) for i, g in enumerate(groups, start=1)]


def find_similar(photos: list[PhotoInfo], gap_seconds: float = 300.0, min_similarity: float = 0.8) -> list[Burst]:
    """1.2.0 비슷한 사진: 같은 기기로 gap_seconds 안에 찍은 사진끼리 닮았으면 한 묶음 (2장 이상).
    연사와 달리 사이에 다른 사진이 끼어 있어도 묶는다(앞 사진만이 아니라 시간 안의 사진 모두와 견줌).
    AI 그림·날짜 없는 사진은 안 묶는다."""
    by_camera: dict[str, list[PhotoInfo]] = {}
    for p in photos:
        if p.error or p.ai or p.taken_ts is None or p.phash is None:
            continue
        by_camera.setdefault(p.camera.casefold(), []).append(p)
    groups: list[list[PhotoInfo]] = []
    for items in by_camera.values():
        items.sort(key=lambda x: (x.taken_ts, x.path.casefold()))
        parent = list(range(len(items)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        for i, p in enumerate(items):
            j = i - 1
            looked = 0
            while j >= 0 and p.taken_ts - items[j].taken_ts <= gap_seconds and looked < 200:
                if similarity(p.phash, items[j].phash) >= min_similarity:
                    a, b = find(i), find(j)
                    if a != b:
                        parent[a] = b
                j -= 1
                looked += 1
        sets: dict[int, list[PhotoInfo]] = {}
        for i, p in enumerate(items):
            sets.setdefault(find(i), []).append(p)
        groups += [g for g in sets.values() if len(g) > 1]
    for g in groups:
        g.sort(key=lambda x: (x.taken_ts, x.path.casefold()))
    groups.sort(key=lambda g: (g[0].taken_ts, g[0].path.casefold()))
    out = []
    for i, g in enumerate(groups, start=1):
        ok = [k for k, p in enumerate(g) if not failure(p)]
        best = pick_best(g) if not ok else max(ok, key=lambda k: (g[k].sharpness, g[k].width * g[k].height, -k))
        out.append(Burst(f"s{i}", g, best))
    return out


# 실패 사진 기준 (1.2.0, scikit-image 예시 사진을 흐리게 해서 잼: 선명한 사진 400~3600, 반지름 1.5 흐림 5~58,
# 흔들린 시계 사진 24, 원래 흐릿한 달·망막 사진 49~65)
BLUR = 25.0  # 이 아래면 '흐림'
BLUR_SOFT = 50.0  # 이 아래면 '조금 흐림'
DARK_MEAN = 35.0
FLAT_STD = 6.0


def failure(p: PhotoInfo) -> list[tuple[str, bool]]:
    """실패 사진이면 (까닭, 기본으로 체크할지) 목록. 사진기·휴대폰 사진만 본다."""
    if p.error or not p.is_camera or p.brightness < 0 or min(p.width, p.height) < 200:
        return []
    out: list[tuple[str, bool]] = []
    if p.contrast < FLAT_STD:
        out.append(("거의 한 색", True))
        return out
    if p.brightness < DARK_MEAN and p.dark > 0.6:
        out.append(("거의 검정" if p.brightness < 15 else "너무 어두움", p.brightness < 15))
    elif p.brightness > 230 and p.bright > 0.6:
        out.append(("너무 밝음", False))
    if p.contrast >= 12:
        if p.sharpness < BLUR:
            out.append(("흐림·흔들림", True))
        elif p.sharpness < BLUR_SOFT:
            out.append(("조금 흐림", False))
    return out


# ---------- 내보내기 (여행 플래너용) ----------
def export_json(out_path: str, result: ScanResult, bursts: list[Burst], trips: list | None = None,
                offsets: dict | None = None, where: dict | None = None) -> int:
    """JSON 파일을 쓰고 사진 수를 돌려준다. 형식은 이 모듈 맨 위 설명.

    1.2.0: 필드를 더했다(읽는 쪽은 모르는 필드를 무시하므로 version은 1 그대로) —
    사진마다 taken_source('exif'|'name'|null, name = 파일 이름으로 짐작), clock_fix_minutes(사진기 시계 맞춤),
    place·country(가장 가까운 도시), trip(여행 묶음 id), fail(실패 사진 까닭 목록), ai(AI 그림이면 도구 이름).
    맨 위에 trips: [{id, name, start, end, count, away, places}]. bursts는 '비슷한 사진' 묶음."""
    from bangju.core import trips as trips_mod

    root = result.root

    def rel(p: str) -> str:
        r = os.path.relpath(p, root)
        return r.replace(os.sep, "/")

    in_burst: dict[str, tuple[str, bool]] = {}
    for b in bursts:
        for i, p in enumerate(b.photos):
            in_burst[winfs.norm(p.path)] = (b.id, i == b.best)
    in_trip: dict[str, str] = {}
    for t in trips or []:
        for p in t.photos:
            in_trip[winfs.norm(p.path)] = t.id
    where = where or {}
    photos = []
    for p in result.photos:
        if p.error:
            continue
        bid, best = in_burst.get(winfs.norm(p.path), (None, False))
        t, src = trips_mod.effective_time(p, offsets)
        fix = (offsets or {}).get(trips_mod.camera_key(p), 0) if src == "exif" else 0
        local = t.isoformat(timespec="milliseconds" if t and t.microsecond else "seconds") if t else None
        taken = (local + p.offset) if (local and p.offset and src == "exif") else local
        w = where.get(p.path)
        ai = p.ai_info
        photos.append({
            "file": rel(p.path), "taken": taken, "taken_local": local,
            "lat": p.lat, "lon": p.lon, "camera": p.camera, "width": p.width, "height": p.height,
            "size": p.size, "sharpness": p.sharpness, "burst": bid, "best": best,
            "taken_source": src or None, "clock_fix_minutes": fix or None,
            "place": w[0] if w else None, "country": w[1] if w else None,
            "trip": in_trip.get(winfs.norm(p.path)), "fail": [r for r, _c in failure(p)] or None,
            "ai": ai.tool if ai else None,
        })
    now = datetime.now(timezone.utc).astimezone()
    data = {
        "format": "bangju-photos", "version": 1, "created": now.isoformat(timespec="seconds"), "root": root,
        "photos": photos,
        "bursts": [{"id": b.id, "count": len(b.photos), "best": rel(b.photos[b.best].path),
                    "files": [rel(p.path) for p in b.photos]} for b in bursts],
        "trips": [{"id": t.id, "name": t.name, "start": t.start.isoformat(), "end": t.end.isoformat(),
                   "count": len(t.photos), "away": t.away, "places": [n for n, _c in t.places]}
                  for t in trips or []],
    }
    tmp = out_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, out_path)
    return len(photos)
