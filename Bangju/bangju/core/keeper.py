"""중복 그룹에서 남길 파일 고르기.

완전 중복은 내용이 같으므로 해상도·용량으로는 고를 수 없다. 그래서
1) 선호 폴더에 있는 파일 → 2) 이름에 '복사본'·'(1)' 표시가 없는 파일
→ 3) 가장 먼저 만들어진 파일(원본일 가능성) → 4) 경로가 짧은 파일 순으로 고른다.
"""

from __future__ import annotations

import os
import re

from bangju.core import winfs
from bangju.core.scanner import FileEntry

_COPY_MARK = re.compile(
    r"(\(\d+\)$|\[\d+\]$|복사본|사본|\bcopy\b|copy of|コピー|副本|- copy$)", re.IGNORECASE
)


def has_copy_mark(path: str) -> bool:
    stem = os.path.splitext(os.path.basename(path))[0].strip()
    return bool(_COPY_MARK.search(stem))


def _score(f: FileEntry, preferred: list[str]):
    return (
        0 if winfs.under_any(f.path, preferred) else 1,
        1 if has_copy_mark(f.path) else 0,
        f.ctime,
        len(f.path),
        winfs.norm(f.path),
    )


def choose_keeper(files: list[FileEntry], preferred: list[str]) -> tuple[int, str]:
    scores = [_score(f, preferred) for f in files]
    best = min(range(len(files)), key=lambda i: scores[i])
    return best, keep_reason(files, best, preferred)


def keep_reason(files: list[FileEntry], idx: int, preferred: list[str]) -> str:
    if len(files) < 2:
        return ""
    scores = [_score(f, preferred) for f in files]
    others = [s for i, s in enumerate(scores) if i != idx]
    me = scores[idx]
    if me[0] == 0 and any(o[0] == 1 for o in others):
        return "'이쪽을 남김'으로 정한 폴더에 있는 파일이에요."
    if me[1] == 0 and any(o[1] == 1 for o in others):
        return "이름에 '복사본'·'(1)' 같은 표시가 없는 파일이에요."
    if all(me[2] < o[2] for o in others):
        return "가장 먼저 만들어진 파일이라 원본일 가능성이 높아요."
    if all(me[3] <= o[3] for o in others):
        return "경로가 가장 짧은 파일이에요."
    return "기본 순서에 따라 골랐어요."
