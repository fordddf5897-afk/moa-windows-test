"""삭제 전 설명: 무엇인지 · 왜 대상인지 · 지우면 어떻게 되는지 · 위험도.

설명은 3단계로 만든다.
 1) 파일 자체 정보 (종류, 크기, 날짜, 영상·이미지·exe 정보 → mediainfo)
 2) 내장 사전 (data/knowledge.json: 위치별 설명과 위험도)
 3) AI 설명 (5단계에서 추가 예정)
"""

from __future__ import annotations

import fnmatch
import json
import os
import time
from dataclasses import dataclass, field

from bangju.core import filetypes, fmt, winfs
from bangju.core.dupes import DuplicateGroup
from bangju.core.scanner import FileEntry
from bangju.paths import data_file

RISK_LABEL = {"keep": "남김", "safe": "안전", "caution": "주의", "danger": "위험"}
_RISK_ORDER = {"info": 0, "safe": 0, "caution": 1, "danger": 2}


@dataclass
class KnowledgeEntry:
    pattern: str
    title: str
    desc: str
    risk: str


class Knowledge:
    def __init__(self, entries: list[KnowledgeEntry]):
        self.entries = entries

    @classmethod
    def load(cls) -> "Knowledge":
        try:
            raw = json.loads(data_file("knowledge.json").read_text(encoding="utf-8"))
            return cls([KnowledgeEntry(**e) for e in raw.get("entries", [])])
        except (OSError, ValueError, TypeError):
            return cls([])

    def match(self, path: str) -> list[KnowledgeEntry]:
        p = os.path.abspath(path).replace("\\", "/").lower()
        seen_titles = set()
        out = []
        for e in self.entries:
            if fnmatch.fnmatchcase(p, e.pattern.lower()) and e.title not in seen_titles:
                seen_titles.add(e.title)
                out.append(e)
        return out


@dataclass
class RiskAssessment:
    level: str  # keep | safe | caution | danger
    reasons: list[str] = field(default_factory=list)
    places: list[KnowledgeEntry] = field(default_factory=list)


def assess(
    entry: FileEntry,
    group: DuplicateGroup,
    is_keeper: bool,
    kb: Knowledge,
    recent_days: int = 7,
    now: float | None = None,
) -> RiskAssessment:
    places = kb.match(entry.path)
    if is_keeper:
        return RiskAssessment("keep", ["남길 파일이라 지우지 않아요."], places)

    keeper = group.files[group.keeper]
    danger, caution = [], []
    if filetypes.is_save_file(entry.path):
        danger.append("게임 세이브 파일로 보여요.")
    for p in places:
        if p.risk == "danger":
            danger.append(f"{p.title}: {p.desc}")
        elif p.risk == "caution":
            caution.append(f"{p.title}: {p.desc}")
    if winfs.drive_root(entry.path) != winfs.drive_root(keeper.path):
        caution.append("남길 파일과 다른 드라이브에 있어요. 일부러 만든 백업일 수 있어요.")
    age_days = ((now or time.time()) - entry.mtime) / 86400
    if age_days < recent_days:
        caution.append(f"최근 {recent_days}일 안에 수정된 파일이에요.")

    safe_reason = "같은 드라이브 안에 있는 완전 중복 복사본이에요."
    if not group.same_as_keeper(entry.path):
        # 비슷한 파일: 내용이 바이트까지 같지는 않다
        sim = group.sims.get(entry.path, 0.0)
        mine, kept = group.feature(entry.path), group.feature(keeper.path)
        better_kept = bool(
            mine and kept and kept.pixels >= mine.pixels and kept.bitrate >= mine.bitrate * 0.9
        )
        is_audio = entry.kind == "audio"
        if is_audio and not better_kept:  # 1.1.1: 남길 파일이 무손실(WAV·FLAC)이면 비트레이트가 낮아도 음질은 같거나 좋다
            from bangju.core.similar import _lossless

            better_kept = _lossless(keeper)
        if mine and kept and mine.pixels > kept.pixels:
            caution.append("이 파일이 남길 파일보다 해상도가 높아요.")
        elif mine and kept and not better_kept:
            caution.append("이 파일이 남길 파일보다 " + ("음질" if is_audio else "화질") + "(비트레이트)이 좋을 수 있어요.")
        from bangju.core import audiocheck  # 1.1: 소리가 다르면 주의

        rel = audiocheck.relation_for(group, entry.path)
        fine_same = bool(rel and rel.fine == "same")
        # 1.1.1: 소리 파일은 같은 소리를 다시 눌러도 유사도가 82~96%로 나와서 92%부터 안전으로 본다.
        # 1.1.11: 소리를 끝까지 맞대 같은 녹음으로 나왔으면 유사도 숫자로는 주의하지 않는다
        if sim < (0.92 if is_audio else 0.97) and not (is_audio and fine_same):
            caution.append(f"유사도가 {sim * 100:.0f}%예요. 다른 내용일 수도 있으니 "
                           + ("들어 보고 확인하세요." if is_audio else "썸네일로 확인하세요."))
        safe_reason = (
            f"유사도 {sim * 100:.0f}%로 같은 내용이고, 남길 파일의 {'음질' if is_audio else '화질'}이 같거나 더 좋아요."
        )
        if rel and rel.caution:
            caution.append(rel.caution)
        elif fine_same:
            safe_reason += " 소리를 처음부터 끝까지 맞대 봐도 같은 녹음이에요."
        elif rel and rel.verdict == "same" and rel.score is not None:
            safe_reason += f" 소리도 같아 보여요({rel.score * 100:.0f}%)."

    if danger:
        return RiskAssessment("danger", danger + caution, places)
    if caution:
        return RiskAssessment("caution", caution, places)
    return RiskAssessment("safe", [safe_reason], places)


@dataclass
class Explanation:
    title: str
    what: list[tuple[str, str]]
    why: str
    impact: str
    risk: RiskAssessment


def explain(
    entry: FileEntry,
    group: DuplicateGroup,
    is_keeper: bool,
    risk: RiskAssessment,
    quarantine_name: str,
) -> Explanation:
    keeper = group.files[group.keeper]
    ext = filetypes.ext_of(entry.path).upper()
    kind = filetypes.LABEL.get(entry.kind, "기타")
    what: list[tuple[str, str]] = [
        ("종류", f"{kind} ({ext})" if ext else kind),
        ("크기", fmt.size(entry.size)),
        ("수정한 날짜", fmt.when(entry.mtime)),
        ("만든 날짜", fmt.when(entry.ctime)),
        ("위치", entry.folder),
    ]
    for p in risk.places:
        what.append(("위치 설명", f"{p.title} — {p.desc}"))
    feat = group.feature(entry.path)  # 해상도·길이는 설명 패널이 파일에서 직접 읽어 보여준다

    n = len(group.files)
    label = {"video": "영상", "image": "이미지", "audio": "소리 파일"}.get(entry.kind, "파일")
    if is_keeper and group.kind == "similar":
        why = f"비슷한 {label} {n}개 중에서 남길 파일로 골랐어요. {group.keep_reason}"
        impact = (
            "남길 파일이라 지우지 않아요. 다른 파일을 남기고 싶으면 "
            "그 파일을 오른쪽 클릭해서 '이 파일 남기기'를 고르세요."
        )
    elif is_keeper:
        why = f"내용이 같은 파일 {n}개 중에서 남길 파일로 골랐어요. {group.keep_reason}"
        impact = (
            "남길 파일이라 지우지 않아요. 다른 파일을 남기고 싶으면 "
            "그 파일을 오른쪽 클릭해서 '이 파일 남기기'를 고르세요."
        )
    else:
        qroot = os.path.join(winfs.drive_root(entry.path), quarantine_name)
        if group.same_as_keeper(entry.path):
            why = (
                f"완전 중복이에요. '{keeper.name}'하고 내용이 하나도 다르지 않아요 "
                f"({'같은 파일' if group.kind == 'exact' else '이 그룹의 파일'}이 모두 {n}개)."
            )
            impact = (
                f"같은 내용이 '{keeper.path}'에 남아 있어서 내용은 사라지지 않아요. "
                f"지우면 보관함('{qroot}')으로 옮겨지고, [기록]에서 언제든 되돌릴 수 있어요."
            )
        else:
            sim = group.sims.get(entry.path, 0.0)
            kept = group.feature(keeper.path)
            how = (f"장면 {_frames(group, entry)}곳을 비교해" if entry.kind == "video"
                   else "소리 5곳(10~90%)을 소리 그림으로 바꿔 비교해" if entry.kind == "audio" else "이미지를 비교해")
            why = (
                f"비슷한 {label}{'예요' if label == '이미지' else '이에요'}. {how} 남길 파일 '{keeper.name}'하고 유사도가 {sim * 100:.0f}%로 나왔어요. "
                f"형식이나 {'음질' if entry.kind == 'audio' else '화질'}만 다른 같은 내용으로 보여요."
            )
            if feat and kept and feat.describe() and kept.describe():
                why += f" (이 파일 {feat.describe()} / 남길 파일 {kept.describe()})"
            from bangju.core import audiocheck

            rel = audiocheck.relation_for(group, entry.path)
            if rel and rel.verdict != "unknown" and rel.text:
                why += " " + rel.text
            if getattr(group, "split_from", 0) > 1:
                why += (f" 처음에는 한 묶음이었지만 소리를 끝까지 맞대 보고 같은 녹음끼리 {group.split_from}묶음으로 "
                        "나눴어요(효과음·대사가 다른 버전은 다른 묶음).")
            impact = (
                f"비슷한 내용이 '{keeper.path}'에 남지만, 바이트까지 같은 파일은 아니에요. "
                f"지우면 보관함('{qroot}')으로 옮겨지고, [기록]에서 언제든 되돌릴 수 있어요."
            )
        if any("세이브" in r for r in risk.reasons):
            impact += " 게임이 이 위치의 세이브를 쓰고 있다면, 옮긴 뒤 게임에서 세이브가 보이지 않을 수 있어요."
        if any("동기화 폴더" in p.title for p in risk.places):
            impact += " 동기화 폴더라서 클라우드와 다른 기기에서도 함께 사라져요."
    return Explanation(entry.name, what, why, impact, risk)


def _frames(group: DuplicateGroup, entry: FileEntry) -> int:
    a = group.feature(entry.path)
    b = group.feature(group.files[group.keeper].path)
    if not a or not b:
        return 0
    return sum(1 for x, y in zip(a.hashes, b.hashes) if x is not None and y is not None)
