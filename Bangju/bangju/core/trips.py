"""여행 사진 정보 (1.2.0): 찍은 곳 이름(인터넷 없이), 날짜·장소로 여행 묶기, 사진기 시계 맞추기.

- 찍은 곳: GPS가 있는 사진은 앱에 든 도시 자료(GeoNames cities15000, 인구 1만 5천 넘는 도시 약 3만 4천 곳,
  CC BY 4.0, 한글 이름이 있으면 한글)에서 60km 안의 가장 가까운 도시. `bangju/data/cities.tsv.gz`(약 560KB).
- 집: 위치 있는 사진이 가장 많이 찍힌 도시. 집에서 50km 넘게 떨어진 곳에서 찍은 사진이 이어지면 '여행'.
- 묶기: 찍은 시각(사진기 시계 맞춤·파일 이름 날짜 포함) 순으로 놓고, gap_hours 넘게 비거나(집에서 떨어진 곳이
  이어질 때는 그 세 배) 집 ↔ 바깥이 바뀌면 나눈다.
  위치 없는 사진은 앞 사진의 집/바깥을 따른다.
- 사진기 시계 맞추기: 기종마다 몇 분 더할지(설정 photo_clock_offsets). 파일은 고치지 않고 묶기·내보내기에만 쓴다.
"""

from __future__ import annotations

import gzip
import math
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from bangju.paths import data_file

COUNTRY_KO = {
    "KR": "한국", "JP": "일본", "CN": "중국", "TW": "대만", "HK": "홍콩", "MO": "마카오", "US": "미국", "CA": "캐나다",
    "GB": "영국", "FR": "프랑스", "DE": "독일", "IT": "이탈리아", "ES": "스페인", "PT": "포르투갈", "NL": "네덜란드",
    "BE": "벨기에", "CH": "스위스", "AT": "오스트리아", "CZ": "체코", "HU": "헝가리", "PL": "폴란드", "GR": "그리스",
    "TR": "튀르키예", "RU": "러시아", "TH": "태국", "VN": "베트남", "PH": "필리핀", "SG": "싱가포르", "MY": "말레이시아",
    "ID": "인도네시아", "KH": "캄보디아", "LA": "라오스", "MN": "몽골", "IN": "인도", "AE": "아랍에미리트",
    "AU": "호주", "NZ": "뉴질랜드", "GU": "괌", "MP": "사이판", "MX": "멕시코", "BR": "브라질", "EG": "이집트",
    "HR": "크로아티아", "IS": "아이슬란드", "NO": "노르웨이", "SE": "스웨덴", "FI": "핀란드", "DK": "덴마크", "IE": "아일랜드",
}
HOME_KM = 50.0
NEAR_KM = 60.0
BIG_KM = 20.0


def haversine(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


class Places:
    """도시 자료. 처음 쓸 때 한 번 읽는다(약 0.2초)."""

    _inst: "Places | None" = None

    def __init__(self):
        self.names: list[str] = []
        self.cc: list[str] = []
        self.lat: list[float] = []
        self.lon: list[float] = []
        self.pop: list[int] = []
        self.grid: dict[tuple[int, int], list[int]] = {}
        try:
            raw = gzip.decompress(data_file("cities.tsv.gz").read_bytes()).decode("utf-8")
        except OSError:
            return
        for line in raw.splitlines():
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) < 4:
                continue
            try:
                la, lo = float(parts[2]), float(parts[3])
            except ValueError:
                continue
            i = len(self.names)
            self.names.append(parts[0])
            self.cc.append(parts[1])
            self.lat.append(la)
            self.lon.append(lo)
            self.pop.append(int(parts[4]) if len(parts) > 4 and parts[4].isdigit() else 0)
            self.grid.setdefault((math.floor(la), math.floor(lo)), []).append(i)

    @classmethod
    def get(cls) -> "Places":
        if cls._inst is None:
            cls._inst = Places()
        return cls._inst

    def nearest(self, lat: float, lon: float, max_km: float = NEAR_KM) -> tuple[str, str, float] | None:
        """(도시 이름, 나라 코드, 거리 km). 20km 안에 있으면 그중 가장 큰 도시(서울 안의 구·동보다 '서울'),
        없으면 max_km 안의 가장 가까운 도시. 없으면 None."""
        if not self.names:
            return None
        cy, cx = math.floor(lat), math.floor(lon)
        span = 1 if abs(lat) < 60 else 2
        near, near_d = None, max_km
        big, big_pop, big_d = None, -1, 0.0
        for dy in (-1, 0, 1):
            for dx in range(-span, span + 1):
                for i in self.grid.get((cy + dy, (cx + dx + 180) % 360 - 180), ()):
                    d = haversine(lat, lon, self.lat[i], self.lon[i])
                    if d < near_d:
                        near, near_d = i, d
                    if d <= BIG_KM and self.pop[i] > big_pop:
                        big, big_pop, big_d = i, self.pop[i], d
        if big is not None:
            return self.names[big], self.cc[big], round(big_d, 1)
        if near is None:
            return None
        return self.names[near], self.cc[near], round(near_d, 1)


def place_label(name: str, cc: str, home_cc: str = "KR") -> str:
    if cc and cc != home_cc:
        return f"{name}({COUNTRY_KO.get(cc, cc)})"
    return name


# ---------- 시각 ----------
def camera_key(p) -> str:
    return p.camera.casefold() or "(기종 모름)"


def effective_time(p, offsets: dict | None = None) -> tuple[datetime | None, str]:
    """(묶기·내보내기에 쓸 찍은 시각, 어디서 온 시각: 'exif' | 'name' | ''). 사진기 시계 맞춤(분)을 더한다."""
    d, src = None, ""
    if p.taken_local:
        d, src = p.taken_dt, "exif"
    elif getattr(p, "name_date", ""):
        try:
            d, src = datetime.fromisoformat(p.name_date), "name"
        except ValueError:
            d = None
    if d is None:
        return None, ""
    mins = (offsets or {}).get(camera_key(p), 0) if src == "exif" else 0
    if mins:
        d = d + timedelta(minutes=mins)
    return d, src


# ---------- 여행 묶기 ----------
@dataclass
class Trip:
    id: str
    photos: list  # PhotoInfo, 찍은 순서
    times: list  # 같은 순서의 datetime
    away: bool  # 집에서 떨어진 곳(여행)
    places: list[tuple[str, int]] = field(default_factory=list)  # (표시 이름, 사진 수) 많은 순
    name: str = ""  # 폴더 이름으로 쓸 이름 (사용자가 바꿀 수 있음)

    @property
    def start(self) -> datetime:
        return self.times[0]

    @property
    def end(self) -> datetime:
        return self.times[-1]

    @property
    def days(self) -> int:
        return (self.end.date() - self.start.date()).days + 1

    @property
    def size(self) -> int:
        return sum(p.size for p in self.photos)


def date_range_text(a: datetime, b: datetime) -> str:
    if a.date() == b.date():
        return a.strftime("%Y-%m-%d")
    if a.year == b.year and a.month == b.month:
        return f"{a:%Y-%m-%d}~{b:%d}"
    if a.year == b.year:
        return f"{a:%Y-%m-%d}~{b:%m-%d}"
    return f"{a:%Y-%m-%d}~{b:%Y-%m-%d}"


def locate(photos) -> dict[str, tuple[str, str, float]]:
    """경로 → (도시, 나라 코드, km). 위치 없는 사진은 빠진다."""
    places = Places.get()
    out = {}
    for p in photos:
        if p.lat is not None and p.lon is not None:
            hit = places.nearest(p.lat, p.lon)
            if hit:
                out[p.path] = hit
    return out


def make_trips(photos, gap_hours: float = 24.0, offsets: dict | None = None,
               where: dict | None = None) -> tuple[list[Trip], dict]:
    """사진기·휴대폰 사진을 날짜·장소로 묶는다. 돌려주는 값: (묶음 목록, 정보 {'home': (도시, 나라), 'no_time': n})."""
    where = where if where is not None else locate(photos)
    timed = []
    no_time = 0
    for p in photos:
        if p.error or getattr(p, "ai", None):
            continue
        t, _src = effective_time(p, offsets)
        if t is None:
            no_time += 1
            continue
        timed.append((t, p))
    timed.sort(key=lambda x: (x[0], x[1].path.casefold()))
    cnt = Counter((w[0], w[1]) for w in where.values())
    home = cnt.most_common(1)[0][0] if cnt else None
    home_pt = None
    if home:
        pl = Places.get()
        for i, n in enumerate(pl.names):
            if n == home[0] and pl.cc[i] == home[1]:
                home_pt = (pl.lat[i], pl.lon[i])
                break

    def is_away(p) -> bool | None:
        if p.lat is None or p.lon is None or home_pt is None:
            return None
        return haversine(p.lat, p.lon, *home_pt) > HOME_KM

    trips: list[Trip] = []
    cur: list = []
    cur_away = False
    last_t = None
    for t, p in timed:
        aw = is_away(p)
        if aw is None:
            aw = cur_away
        limit = gap_hours * (3 if (aw and cur_away) else 1)  # 여행 중에는 하루 넘게 안 찍어도 같은 여행
        if cur and ((t - last_t).total_seconds() > limit * 3600 or aw != cur_away):
            trips.append(Trip("", [x[1] for x in cur], [x[0] for x in cur], cur_away))
            cur = []
        cur.append((t, p))
        cur_away = aw
        last_t = t
    if cur:
        trips.append(Trip("", [x[1] for x in cur], [x[0] for x in cur], cur_away))
    home_cc = home[1] if home else "KR"
    for i, tr in enumerate(trips, start=1):
        tr.id = f"t{i}"
        c = Counter(place_label(where[p.path][0], where[p.path][1], home_cc) for p in tr.photos if p.path in where)
        tr.places = c.most_common()
        names = [n for n, _k in tr.places[:2]]
        tr.name = date_range_text(tr.start, tr.end) + (" " + "·".join(names) if names else "")
    return trips, {"home": home, "no_time": no_time}
