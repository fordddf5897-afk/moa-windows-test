"""화면 글자로 정렬할 때 쓰는 열쇠 (1.13.0에서 ui/util.py 에서 옮김 — 방주 창과 모아가 같은 순서로 보이게)."""

from __future__ import annotations

import re as _re

_SIZE_RE = _re.compile(r"^\s*([\d,]*\.?\d+)\s*(B|KB|MB|GB|TB)\b", _re.I)
_DUR_RE = _re.compile(r"^\s*(\d+):(\d{2})(?::(\d{2}))?\b")
_NUM_RE = _re.compile(r"^\s*([+-]?[\d,]*\.?\d+)")
_UNIT = {"B": 1, "KB": 1024, "MB": 1024 ** 2, "GB": 1024 ** 3, "TB": 1024 ** 4}


def text_key(t: str) -> tuple:
    """화면 글자로 정렬할 때: '1.2 GB'·'890 B'는 바이트로, '12:04'는 초로, '1,287개'·'98%'는 숫자로 비교한다.

    숫자로 시작하면 숫자 순서(파일2 < 파일10), 아니면 글자 순서. 빈칸은 맨 뒤.
    """
    if not t:
        return (2, 0.0, "", ())
    m = _SIZE_RE.match(t)
    if m:
        return (0, float(m.group(1).replace(",", "")) * _UNIT[m.group(2).upper()], t.casefold(), ())
    m = _DUR_RE.match(t)
    if m:
        a, b, c = int(m.group(1)), int(m.group(2)), m.group(3)
        sec = a * 3600 + b * 60 + int(c) if c is not None else a * 60 + b
        return (0, float(sec), t.casefold(), ())
    m = _NUM_RE.match(t)
    if m:
        try:
            return (0, float(m.group(1).replace(",", "")), t.casefold(), ())
        except ValueError:
            pass
    # 글자: 안의 숫자는 숫자로 (파일2 < 파일10)
    parts = tuple((0, int(x), "") if x.isdigit() else (1, 0, x) for x in _re.split(r"(\d+)", t.casefold()) if x)
    return (1, 0.0, "", parts)
