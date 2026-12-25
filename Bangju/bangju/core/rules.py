"""규칙 정리: 다운로드·바탕화면처럼 파일이 쌓이는 폴더를 규칙대로 분류한다.

- 규칙은 %APPDATA%\\Bangju\\rules.yaml에 둔다. 앱 화면에서 고칠 수 있고, 메모장으로 직접 고쳐도 된다.
- 규칙은 위에서부터 차례로 보고, 처음 맞는 규칙 하나만 적용한다.
- 받는 중인 파일(.crdownload 등), 방금(2분 안에) 바뀐 파일, 숨김·시스템 파일, 바로가기는 건드리지 않는다.
- 하위 폴더까지 볼 때, 프로그램·게임·개발(코드) 폴더와 방주 자신의 폴더는 통째로 건너뛴다
  (안의 파일을 하나씩 옮기면 그 프로그램이 깨진다). 제외 폴더·제외 이름·보호 폴더도 건너뛴다.
- 실제로 옮기는 일은 journal이 맡는다 (그래서 기록 탭에서 되돌릴 수 있다).
- 1.22.0: 방주 창 [자동 분류], 매일 자동 분류, 모아 안의 [자동 분류]는 모두 core/rulejob.py 를 거쳐 이것을 쓴다.
"""

from __future__ import annotations

import os
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Callable

import yaml

from bangju.core import appdirs, filetypes, jsonfile, winfs
from bangju.paths import app_data_dir

KIND_CHOICES = ["video", "image", "audio", "archive", "document", "program", "other"]
BUSY_EXT = {
    "crdownload", "part", "partial", "download", "opdownload", "tmp", "temp", "!ut", "!qb",
    "aria2", "downloading", "filepart",
}
SKIP_EXT = {"lnk", "url", "ini"}
SKIP_NAMES = {"desktop.ini", "thumbs.db"}
RECENT_SECONDS = 120

HEADER = """# 방주 규칙 파일
#
# sources: 규칙을 적용할 폴더. subfolders: true면 하위 폴더 안의 파일도 봅니다.
# rules: 위에서부터 차례로 보고, 처음 맞는 규칙 하나만 적용합니다.
#   kind            종류: video 동영상, image 이미지, audio 음악, archive 압축, document 문서, program 프로그램, other 기타
#   ext             확장자 목록 (예: [jpg, png])
#   name_contains   이름에 이 글자가 들어 있으면 (대소문자 무시)
#   older_than_days 수정한 지 이 일수가 지난 파일만
#   min_size_mb     이 크기(MB) 이상인 파일만
#   action          move: move_to 폴더로 옮기기 / quarantine: 보관함(_정리대기)으로 옮기기
#   move_to         옮길 폴더. {year} {month} {day}는 파일을 수정한 날짜로 바뀝니다.
#   enabled         false로 두면 이 규칙을 쓰지 않습니다.
#
# 앱의 [자동 분류] 탭에서 고치면 이 파일이 다시 쓰여서 직접 적은 메모(#)는 사라집니다.

"""


class RuleError(Exception):
    pass


from bangju.core.scanner import Cancelled  # noqa: E402 — 다른 긴 일과 같은 '중지'


@dataclass
class Source:
    path: str
    subfolders: bool = False


@dataclass
class Rule:
    name: str
    enabled: bool = True
    kind: str = ""  # 비우면 상관없음
    ext: list[str] = field(default_factory=list)
    name_contains: list[str] = field(default_factory=list)
    older_than_days: int = 0
    min_size_mb: float = 0.0
    action: str = "move"  # move | quarantine
    move_to: str = ""
    by_taken: bool = False  # {year}{month}{day}를 사진을 찍은 날짜로 (EXIF). 모르면 수정한 날짜

    def describe_condition(self) -> str:
        parts = []
        if self.kind:
            parts.append(filetypes.LABEL.get(self.kind, self.kind))
        if self.ext:
            parts.append("확장자 " + ", ".join(self.ext))
        if self.name_contains:
            parts.append("이름에 " + " / ".join(f"'{x}'" for x in self.name_contains))
        if self.older_than_days:
            parts.append(f"{self.older_than_days}일 지난 것")
        if self.min_size_mb:
            parts.append(f"{self.min_size_mb:g}MB 이상")
        return " · ".join(parts) if parts else "모든 파일"

    def describe_action(self) -> str:
        if self.action == "quarantine":
            return "보관함으로 옮기기"
        if not self.move_to:
            return "(옮길 폴더 없음)"
        return f"→ {self.move_to}" + (" (사진은 찍은 날짜로)" if self.by_taken and "{" in self.move_to else "")

    def problem(self) -> str | None:
        if self.action not in ("move", "quarantine"):
            return f"action은 move 또는 quarantine이어야 해요 (지금: {self.action})"
        if self.action == "move" and not self.move_to.strip():
            return "옮길 폴더(move_to)가 비어 있어요"
        if self.action == "move" and not os.path.isabs(self.move_to.strip()):
            # 드라이브가 없으면 방주 폴더 안에 만들어진다 (1.22.0)
            return "옮길 폴더(move_to)는 드라이브부터 다 적어 주세요 (예: D:\\받은 사진)"
        if self.kind and self.kind not in KIND_CHOICES:
            return f"kind '{self.kind}'를 알 수 없어요"
        return None


@dataclass
class RuleSet:
    sources: list[Source] = field(default_factory=list)
    rules: list[Rule] = field(default_factory=list)


def rules_path() -> str:
    return str(app_data_dir() / "rules.yaml")


def _as_list(v) -> list[str]:
    """'jpg, png' 또는 [jpg, png] → ['jpg', 'png']"""
    if v is None or v == "":
        return []
    if isinstance(v, str):
        v = re.split(r"[,;]", v)
    return [str(x).strip() for x in v if str(x).strip()]


def from_dict(data: dict) -> RuleSet:
    if not isinstance(data, dict):
        raise RuleError("기준 파일 맨 위에는 sources와 rules가 있어야 해요.")
    rs = RuleSet()
    for i, src in enumerate(data.get("sources") or [], start=1):
        if isinstance(src, str):
            src = {"path": src}
        if not isinstance(src, dict) or not src.get("path"):
            raise RuleError(f"sources의 {i}번째 항목에 path가 없어요.")
        rs.sources.append(Source(os.path.expanduser(str(src["path"])), bool(src.get("subfolders", False))))
    for i, r in enumerate(data.get("rules") or [], start=1):
        if not isinstance(r, dict):
            raise RuleError(f"rules의 {i}번째 항목을 읽을 수 없어요.")
        try:
            rule = Rule(
                name=str(r.get("name") or f"기준 {i}"),
                enabled=bool(r.get("enabled", True)),
                kind=str(r.get("kind") or ""),
                ext=[x.lower().lstrip(".") for x in _as_list(r.get("ext"))],
                name_contains=_as_list(r.get("name_contains")),
                older_than_days=int(r.get("older_than_days") or 0),
                min_size_mb=float(r.get("min_size_mb") or 0),
                action=str(r.get("action") or "move"),
                move_to=os.path.expanduser(str(r.get("move_to") or "")),
                by_taken=bool(r.get("by_taken", False)),
            )
        except (TypeError, ValueError) as e:
            raise RuleError(f"rules의 {i}번째 기준에 잘못된 값이 있어요: {e}") from e
        problem = rule.problem()
        if problem:
            raise RuleError(f"'{rule.name}' 기준: {problem}")
        rs.rules.append(rule)
    return rs


def to_dict(rs: RuleSet) -> dict:
    rules = []
    for r in rs.rules:
        d = asdict(r)
        for k in ("kind", "ext", "name_contains", "older_than_days", "min_size_mb", "by_taken"):
            if not d[k]:
                d.pop(k)
        if d["enabled"]:
            d.pop("enabled")
        if r.action == "quarantine":
            d.pop("move_to")
        rules.append(d)
    return {"sources": [asdict(s) for s in rs.sources], "rules": rules}


def load(path: str | None = None) -> RuleSet:
    path = path or rules_path()
    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except FileNotFoundError:
        raise
    except UnicodeDecodeError as e:
        raise RuleError("글자를 읽을 수 없어요. 메모장에서 [다른 이름으로 저장] → 인코딩을 UTF-8로 골라 저장해 주세요") from e
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        where = f" ({mark.line + 1}번째 줄)" if mark else ""
        raise RuleError(f"기준 파일 형식이 잘못됐어요{where}: {getattr(e, 'problem', e)}") from e
    return from_dict(data or {})


def save(rs: RuleSet, path: str | None = None) -> None:
    path = path or rules_path()
    text = HEADER + yaml.safe_dump(to_dict(rs), allow_unicode=True, sort_keys=False, width=200)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    jsonfile.swap(tmp, path)  # 백신이나 메모장이 잠깐 잡고 있으면 기다렸다 다시 (1.22.0)


def default_ruleset(downloads: str, pictures: str, videos: str, documents: str) -> RuleSet:
    """처음 쓸 때 만들어 주는 기본 규칙 (다운로드 폴더 정리)."""
    return RuleSet(
        sources=[Source(downloads)],
        rules=[
            Rule("오래된 설치파일", ext=["exe", "msi"], older_than_days=30, action="quarantine"),
            Rule("스크린샷", kind="image", name_contains=["스크린샷", "Screenshot", "화면 캡처"],
                 move_to=os.path.join(pictures, "스크린샷")),
            Rule("사진·이미지", kind="image", move_to=os.path.join(pictures, "다운로드 정리", "{year}-{month}")),
            Rule("동영상", kind="video", move_to=os.path.join(videos, "다운로드 정리", "{year}-{month}")),
            Rule("문서", kind="document", move_to=os.path.join(documents, "받은 문서")),
            Rule("오래된 압축파일", kind="archive", older_than_days=14, move_to=os.path.join(downloads, "압축파일")),
        ],
    )


def load_or_create(defaults: RuleSet) -> RuleSet:
    path = rules_path()
    if not os.path.exists(path):
        save(defaults, path)
        return defaults
    return load(path)


# ---------- 계획 ----------
@dataclass
class Planned:
    path: str
    size: int
    mtime: float
    rule_index: int
    rule_name: str
    action: str  # move | quarantine
    dest: str | None  # move일 때 옮길 파일 경로
    clash: bool = False  # 옮길 곳에 같은 이름이 있어서 뒤에 번호가 붙는다 (1.22.0)

    @property
    def name(self) -> str:
        return os.path.basename(self.path)


@dataclass
class PlanStats:
    files: int = 0
    unmatched: int = 0
    skipped_busy: int = 0
    skipped_hidden: int = 0
    skipped_cloud: int = 0  # 인터넷에만 있는 OneDrive 파일 (옮기면 내려받게 된다, 1.22.0)
    already_there: int = 0
    missing_sources: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    skipped_dirs: list[tuple[str, str]] = field(default_factory=list)  # (폴더, 이유): 통째로 건너뛴 폴더
    by_taken: int = 0  # 찍은 날짜로 폴더를 정한 사진
    no_taken: int = 0  # '찍은 날짜로'인데 날짜가 없어 수정한 날짜를 쓴 사진
    bad_dests: list[tuple[str, str]] = field(default_factory=list)  # (기준 이름, 이유): 옮길 곳이 윈도우·보관함 안이라 쓰지 않은 기준 (1.22.0)


def _taken_or(path: str, name: str, fallback: float, stats: "PlanStats") -> float:
    """사진이면 찍은 날짜(EXIF), 모르면 fallback(수정한 날짜)."""
    from bangju.core import photos

    if not photos.is_photo(name):
        return fallback
    d = photos.taken_datetime(path)
    if d is None:
        stats.no_taken += 1
        return fallback
    stats.by_taken += 1
    return d.timestamp()


def expand_target(template: str, mtime: float) -> str:
    d = datetime.fromtimestamp(mtime)
    return (template.replace("{year}", f"{d.year:04d}").replace("{month}", f"{d.month:02d}")
            .replace("{day}", f"{d.day:02d}"))


def _template_root(template: str) -> str:
    """'D:\\정리\\{year}-{month}' → 'D:\\정리' (규칙이 옮기는 곳의 바탕 폴더)."""
    cut = template.find("{")
    if cut < 0:
        return template.rstrip("\\/")
    base = template[:cut]
    if base.endswith(("\\", "/")):
        return base.rstrip("\\/")
    return os.path.dirname(base)


def matches(rule: Rule, name: str, size: int, mtime: float, now: float) -> bool:
    ext = filetypes.ext_of(name)
    if rule.kind and filetypes.kind_of(name) != rule.kind:
        return False
    if rule.ext and ext not in rule.ext:
        return False
    if rule.name_contains:
        low = name.lower()
        if not any(x.lower() in low for x in rule.name_contains):
            return False
    if rule.older_than_days and (now - mtime) < rule.older_than_days * 86400:
        return False
    if rule.min_size_mb and size < rule.min_size_mb * 1024 * 1024:
        return False
    return True


def _walk_files(src: Source, skip_dirs: list[str], stats: PlanStats, skip_names: set[str] | None = None, fence=None,
                cancel: Callable[[], bool] = lambda: False):
    """fence: 안의 파일을 하나씩 옮기면 안 되는 폴더 (rulejob.Fence, 1.22.0) — 통째로 건너뛰고 이유를 남긴다."""
    skip_names = skip_names or set()
    why = fence.over(src.path) if fence else ""
    if why:
        stats.skipped_dirs.append((src.path, why))
        return
    stack = [(src.path, True)]
    while stack:
        if cancel():
            raise Cancelled()
        d, is_root = stack.pop()
        try:
            with os.scandir(winfs.long_path(d)) as it:
                entries = list(it)
        except OSError as e:
            stats.errors.append(f"폴더를 열 수 없음: {d} ({e.strerror or e})")
            continue
        files_lower, dirs_lower = set(), set()
        for e in entries:
            try:
                (dirs_lower if e.is_dir(follow_symlinks=False) else files_lower).add(e.name.lower())
            except OSError:
                pass
        why = appdirs.classify(d, files_lower, dirs_lower)
        # 맨 위 폴더(다운로드 등)에는 설치 파일·코드 파일이 흔히 받아져 있으니, 맨 위는
        # 방주 자신이나 게임 폴더일 때만 건너뛴다
        if why and is_root and not (why == "방주 폴더" or why.startswith("게임")):
            why = None
        if why:
            stats.skipped_dirs.append((d, why))
            continue
        for e in entries:
            path = os.path.join(d, e.name)
            try:
                if winfs.is_link_or_junction(e):
                    continue
                if e.is_dir(follow_symlinks=False):
                    if (src.subfolders and not winfs.under_any(path, skip_dirs)
                            and e.name.casefold() not in skip_names):
                        why = fence.here(path) if fence else ""
                        if why:
                            stats.skipped_dirs.append((path, why))
                        else:
                            stack.append((path, False))
                    continue
                st = e.stat(follow_symlinks=False)
            except OSError as err:
                stats.errors.append(f"읽을 수 없음: {path} ({err.strerror or err})")
                continue
            if winfs.is_regular(st):
                yield path, e.name, st


def plan(rs: RuleSet, protected: list[str] | None = None, quarantine_name: str = "_정리대기",
         now: float | None = None, excluded_folders: list[str] | None = None,
         excluded_names: list[str] | None = None, *, fence=None, cancel: Callable[[], bool] = lambda: False,
         progress: Callable[[int, int], None] | None = None) -> tuple[list[Planned], PlanStats]:
    """progress(본 파일 수, 옮길 수 있는 수)."""
    now = now or time.time()
    stats = PlanStats()
    out: list[Planned] = []
    seen: set[str] = set()
    active = [(i, r) for i, r in enumerate(rs.rules) if r.enabled and not r.problem()]
    # 규칙이 옮기는 곳은 하위 폴더를 훑을 때 다시 보지 않는다 (같은 파일을 또 옮기지 않게)
    skip_dirs = ([_template_root(r.move_to) for _i, r in active if r.action == "move"] + list(protected or [])
                 + list(excluded_folders or []))
    skip_names = {n.casefold() for n in (excluded_names or [])} | {quarantine_name.casefold()}
    for src in rs.sources:
        if not os.path.isdir(src.path):
            stats.missing_sources.append(src.path)
            continue
        if winfs.under_any(src.path, protected or []):
            stats.skipped_dirs.append((src.path, "손대지 않을 폴더"))
            continue
        if winfs.under_any(src.path, excluded_folders or []):
            stats.skipped_dirs.append((src.path, "검사 안 할 폴더"))
            continue
        for path, name, st in _walk_files(src, skip_dirs, stats, skip_names, fence, cancel):
            key = winfs.norm(path)
            if key in seen or f"{os.sep}{quarantine_name}{os.sep}" in path:
                continue
            seen.add(key)
            stats.files += 1
            if stats.files % 200 == 0:
                if cancel():
                    raise Cancelled()
                if progress:
                    progress(stats.files, len(out))
            low = name.lower()
            ext = filetypes.ext_of(name)
            if low in SKIP_NAMES or ext in SKIP_EXT or name.startswith(".") or winfs.is_system(st) \
                    or (winfs.attrs(st) & winfs.FILE_ATTRIBUTE_HIDDEN):
                stats.skipped_hidden += 1
                continue
            if winfs.is_cloud_only(st):
                stats.skipped_cloud += 1
                continue
            if ext in BUSY_EXT or now - st.st_mtime < RECENT_SECONDS:
                stats.skipped_busy += 1
                continue
            for i, r in active:
                if not matches(r, name, st.st_size, st.st_mtime, now):
                    continue
                dest = None
                if r.action == "move":
                    when = st.st_mtime
                    if r.by_taken and "{" in r.move_to:
                        when = _taken_or(path, name, st.st_mtime, stats)
                    folder = expand_target(r.move_to, when)
                    if winfs.norm(folder) == winfs.norm(os.path.dirname(path)):
                        stats.already_there += 1
                        break
                    dest = os.path.join(folder, name)
                out.append(Planned(path, st.st_size, st.st_mtime, i, r.name, r.action, dest))
                break
            else:
                stats.unmatched += 1
    return out, stats
