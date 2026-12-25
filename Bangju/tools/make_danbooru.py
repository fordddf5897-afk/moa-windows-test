"""bangju/data/danbooru.tsv.gz 만들기 (개발용, 앱은 안 씀).

자료: a1111-sd-webui-tagcomplete(MIT)의 tags/danbooru.csv — 단부루 태그 이름·종류·그림 수·다른 이름.
  curl -o danbooru.csv https://raw.githubusercontent.com/DominikDoom/a1111-sd-webui-tagcomplete/main/tags/danbooru.csv
작가(1)·작품(3)·캐릭터(4) 태그만, 그림 25장 넘는 것. 이름은 방주 태그처럼 소문자·밑줄→빈칸.
흔한 낱말과 같은 작가 이름(일반 태그 안의 낱말)과 3글자 이하 이름은 '헷갈림'(?)으로 표시 → 앞말(artist: 등) 없이는 작가로 안 본다.
줄: 이름\\t종류(a·s·c)[?]   /   다른 이름\\t=본 이름
"""

import csv
import gzip
import sys

KIND = {"1": "a", "3": "s", "4": "c"}
SKIP = {"original", "real life", "commentary", "virtual youtuber"}


def norm(t: str) -> str:
    return t.replace("_", " ").strip().lower()


def main(src: str, out: str):
    rows = list(csv.reader(open(src, encoding="utf-8")))
    gen_words, general = set(), set()
    for r in rows:
        if r[1] in ("0", "5"):
            general.add(norm(r[0]))
            gen_words.update(norm(r[0]).split())
    names: dict[str, str] = {}
    lines = []
    for r in rows:
        k = KIND.get(r[1])
        if not k:
            continue
        n = norm(r[0])
        if n in SKIP or n in general:
            continue
        ambiguous = len(n) <= 3 or (k == "a" and " " not in n and n in gen_words)
        names[n] = k
        lines.append(f"{n}\t{k}{'?' if ambiguous else ''}")
    for r in rows:
        k = KIND.get(r[1])
        if not k or len(r) < 4 or not r[3]:
            continue
        n = norm(r[0])
        if n not in names:
            continue
        for a in r[3].split(","):
            a = norm(a)
            if not a or a.startswith("/") or len(a) <= 3 or a in names or a in general or \
                    (" " not in a and a in gen_words):
                continue
            lines.append(f"{a}\t={n}")
    lines.sort()
    head = "# danbooru tags (a1111-sd-webui-tagcomplete, MIT): name\\tkind(a=artist s=series c=character, ?=ambiguous) | alias\\t=name\n"
    with open(out, "wb") as f:
        f.write(gzip.compress((head + "\n".join(lines) + "\n").encode("utf-8"), 9, mtime=0))
    print(len(names), "태그,", len(lines) - len(names), "다른 이름")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
