"""목록에서 찾기: 띄어 쓴 낱말이 모두 들었는지. 대소문자·전각 반각을 가리지 않고, 한글 첫소리(ㅇㅅㅇㅇㄱ)로도 찾는다 (1.5.1)."""

from __future__ import annotations

import unicodedata

_CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"


def fold(s: str) -> str:
    return unicodedata.normalize("NFC", unicodedata.normalize("NFKC", s)).casefold()


def initials(s: str) -> str:
    """'용사 이야기' → 'ㅇㅅ ㅇㅇㄱ' (한글이 아닌 글자는 그대로)."""
    out = []
    for ch in s:
        i = ord(ch) - 0xAC00
        out.append(_CHO[i // 588] if 0 <= i < 11172 else ch)
    return "".join(out)


def _compat(s: str) -> str:
    # NFKC 가 호환 자모(ㄱ U+3131)를 첫소리 자모(U+1100)로 바꾼다 → 비교하려고 되돌린다
    return "".join(_CHO[ord(c) - 0x1100] if 0x1100 <= ord(c) <= 0x1112 else c for c in s)


def words(query: str) -> list[str]:
    return [_compat(fold(w)) for w in query.split()]


def match(ws: list[str], text: str) -> bool:
    if not ws:
        return True
    t = fold(text)
    plain = t.replace(" ", "")
    ini = None
    for w in ws:
        if w in t or w in plain:
            continue
        if all(c in _CHO for c in w):
            ini = initials(plain) if ini is None else ini
            if w in ini:
                continue
        return False
    return True
