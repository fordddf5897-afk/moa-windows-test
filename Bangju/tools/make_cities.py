"""bangju/data/cities.tsv.gz 만들기 (개발용, 앱은 안 씀).

자료: GeoNames cities15000 (인구 1만 5천 넘는 도시 약 3만 4천 곳, CC BY 4.0, https://www.geonames.org) —
geonamescache 패키지(MIT)에 든 것을 쓴다: pip download geonamescache → 압축을 풀어 cities15000.json 경로를 넘긴다.
한글 이름: 다른 이름들 가운데 한글만 있는 것을 '시·특별시·광역시'를 떼고 가장 많이 나온 것(같으면 먼저 나온 것).
"""

import gzip
import json
import re
import sys
from collections import Counter

HANGUL = re.compile(r"[\uac00-\ud7a3]")
OVERRIDE = {
    "Istanbul": "이스탄불", "San Francisco": "샌프란시스코",
    # 한국인데 한글 이름이 없는 곳
    "Seogwipo": "서귀포", "Hwado": "화도", "Donghae City": "동해", "Muan": "무안", "Kwangyang": "광양",
    "Ungsang": "웅상", "Sinhyeon": "신현", "Nangen": "남원", "Kyosai": "거제", "Pubal": "부발", "Eisen": "영천",
    "Tallang-dong": "제주 노형", "Ido-dong": "제주 이도", "Kimje": "김제", "Munsan": "문산", "Ara-dong": "제주 아라",
    "Jungpyong": "증평", "Hayang": "하양", "Gaigeturi": "애월", "Namsa": "남사", "Buan": "부안", "Ora-dong": "제주 오라",
}


def norm(a: str) -> str:
    a = a.strip()
    for suf in ("특별자치시", "특별시", "광역시", " 시"):
        if a.endswith(suf) and len(a) > len(suf) + 1:
            a = a[: -len(suf)].strip()
    if a.endswith("시") and len(a) >= 3:
        a = a[:-1]
    return a


def ko_name(c: dict) -> str:
    if c["name"] in OVERRIDE:
        return OVERRIDE[c["name"]]
    alts = [a for a in c.get("alternatenames", []) if HANGUL.search(a) and not re.search(r"[A-Za-z0-9]", a)]
    if not alts:
        return ""
    names = [norm(a) for a in alts]
    cnt = Counter(names)
    return max(cnt, key=lambda k: (cnt[k], -names.index(k)))


def main(src: str, out: str):
    d = json.load(open(src, encoding="utf-8"))
    rows = []
    for c in d.values():
        name = (ko_name(c) or c["name"]).replace("\t", " ")
        rows.append(f"{name}\t{c['countrycode']}\t{c['latitude']:.3f}\t{c['longitude']:.3f}\t{c['population']}")
    rows.sort()
    head = "# GeoNames cities15000 (CC BY 4.0, https://www.geonames.org): name(ko if known)\tcountry\tlat\tlon\tpopulation\n"
    with open(out, "wb") as f:
        f.write(gzip.compress((head + "\n".join(rows) + "\n").encode("utf-8"), 9, mtime=0))
    print(len(rows), "곳")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
