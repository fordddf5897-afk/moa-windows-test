"""이름 한꺼번에 바꾸기 (배치네이머 같은 기능).

- 고른 파일·폴더 이름에 여러 방법을 정해진 순서로 적용해서 새 이름을 만든다:
  글자 바꾸기 → 글자 지우기 → 대소문자 → 날짜 붙이기 → 번호 붙이기 → 앞·뒤에 넣기 → 확장자.
- 미리보기에서 겹치는 이름(이미 있는 파일, 서로 같은 새 이름)을 찾아서 막는다.
- 1.13.0: 방주 창 [이름 바꾸기]와 모아 안의 이름 바꾸기(engine/menu/rename.py)가 같은 함수를 쓴다:
  순서(ordered) · 찍은 날짜(TakenDates) · 바꾸면 안 되는 자리(Guard) · 바꾼 뒤 경로(after).
- 실제로 바꿀 때는 기록(journal)에 '옮기기'로 남겨서 [기록]에서 되돌릴 수 있다.
  1→2, 2→3처럼 이어지는 이름도 순서를 맞춰서 바꾼다. 서로 맞바꾸는 이름(a↔b)은 막는다.
"""

from __future__ import annotations

import hashlib
import os
import re
import time
from dataclasses import dataclass, field, fields
from datetime import datetime
from typing import Callable, ClassVar, Iterable

from bangju.core import winfs
from bangju.core.sortkey import text_key

# 번호를 매기는 순서
ORDERS = ("added", "name", "mtime", "taken", "size")
DATE_FORMATS = [
    ("%Y-%m-%d", "2024-05-03"),
    ("%Y%m%d", "20240503"),
    ("%Y-%m-%d_%H%M%S", "2024-05-03_142210"),
    ("%Y%m%d_%H%M%S", "20240503_142210"),
    ("%y%m%d", "240503"),
    ("%Y년 %m월 %d일", "2024년 05월 03일"),
]
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
_BRACKETS = re.compile(r"\s*(\[[^\]]*\]|\([^)]*\)|\{[^}]*\}|【[^】]*】)\s*")


@dataclass
class Options:
    # 글자 바꾸기
    find: str = ""
    replace: str = ""
    regex: bool = False
    match_case: bool = False
    # 글자 지우기
    cut_front: int = 0
    cut_back: int = 0
    strip_brackets: bool = False  # [..] (..) {..} 【..】 안 글자를 괄호째 지움
    tidy_spaces: bool = False  # 빈칸 여러 개 → 하나, 앞뒤 빈칸·밑줄 정리
    # 대소문자: keep | lower | upper | title
    case: str = "keep"
    # 날짜: off | modified | taken (찍은 날짜, 없으면 수정한 날짜)
    date_mode: str = "off"
    date_format: str = "%Y-%m-%d"
    date_pos: str = "front"  # front | back | replace
    date_sep: str = "_"
    # 번호
    number: bool = False
    number_pos: str = "back"  # front | back | replace
    number_start: int = 1
    number_step: int = 1
    number_digits: int = 3
    number_sep: str = "_"
    # 앞·뒤에 넣기 ({폴더} = 들어 있는 폴더 이름)
    prefix: str = ""
    suffix: str = ""
    # 확장자: keep | lower | upper | set | remove
    ext_mode: str = "keep"
    ext_value: str = ""

    CHOICES: ClassVar[dict] = {"case": ("keep", "lower", "upper", "title"), "date_mode": ("off", "modified", "taken"),
               "date_pos": ("front", "back", "replace"), "number_pos": ("front", "back", "replace"),
               "ext_mode": ("keep", "lower", "upper", "set", "remove"), "date_format": tuple(k for k, _v in DATE_FORMATS)}
    LIMITS: ClassVar[dict] = {"cut_front": (0, 200), "cut_back": (0, 200), "number_start": (0, 999999), "number_step": (1, 1000),
              "number_digits": (1, 8)}

    @classmethod
    def from_dict(cls, d: dict) -> "Options":
        """모아가 보낸 것 → Options. 모르는 이름·엉뚱한 값은 ValueError (조용히 다르게 바꾸지 않게)."""
        o = cls()
        kinds = {f.name: type(getattr(o, f.name)) for f in fields(cls)}
        for k, v in (d or {}).items():
            want = kinds.get(k)
            if want is None:
                raise ValueError(f"'{k}'은(는) 모르는 방법이에요.")
            if want is int and isinstance(v, bool) or not isinstance(v, want):
                raise ValueError(f"'{k}' 값이 잘못됐어요.")
            if k in cls.CHOICES and v not in cls.CHOICES[k]:
                raise ValueError(f"'{k}'에 '{v}'은(는) 쓸 수 없어요.")
            if k in cls.LIMITS:
                lo, hi = cls.LIMITS[k]
                v = max(lo, min(v, hi))
            setattr(o, k, v[:500] if want is str else v)
        return o


@dataclass
class Plan:
    src: str
    new_name: str
    status: str = "ok"  # ok | same | conflict | bad
    note: str = ""
    is_dir: bool = False

    @property
    def dst(self) -> str:
        return os.path.join(os.path.dirname(self.src), self.new_name)


@dataclass
class Result:
    ok: int = 0
    failed: list[tuple[str, str]] = field(default_factory=list)
    batch_id: str | None = None


def _split(path: str) -> tuple[str, str]:
    name = os.path.basename(path)
    if os.path.isdir(winfs.long_path(path)):
        return name, ""
    stem, ext = os.path.splitext(name)
    if not stem:  # '.gitignore' 같은 이름
        return name, ""
    return stem, ext


def _date_of(path: str, mode: str, taken: Callable[[str], datetime | None] | None) -> datetime | None:
    if mode == "taken" and taken:
        try:
            d = taken(path)
        except Exception:  # noqa: BLE001
            d = None
        if d:
            return d
    try:
        return datetime.fromtimestamp(os.stat(winfs.long_path(path)).st_mtime)
    except OSError:
        return None


def _place(stem: str, piece: str, pos: str, sep: str) -> str:
    if pos == "replace" or not stem:
        return piece
    if pos == "front":
        return f"{piece}{sep}{stem}"
    return f"{stem}{sep}{piece}"


def _title(s: str) -> str:
    return re.sub(r"(^|[\s_\-.])([a-z])", lambda m: m.group(1) + m.group(2).upper(), s.lower())


def new_name(path: str, opts: Options, index: int,
             taken: Callable[[str], datetime | None] | None = None) -> tuple[str, str]:
    """(새 이름, 메모). index는 번호 붙이기용 순서 (0부터)."""
    stem, ext = _split(path)
    note = ""
    if opts.find:
        if opts.regex:
            try:
                stem = re.sub(opts.find, opts.replace, stem, flags=0 if opts.match_case else re.IGNORECASE)
            except re.error as e:
                raise ValueError(f"정규식이 잘못됐어요: {e}") from e
        elif opts.match_case:
            stem = stem.replace(opts.find, opts.replace)
        else:
            stem = re.sub(re.escape(opts.find), lambda _m: opts.replace, stem, flags=re.IGNORECASE)
    if opts.cut_front > 0:
        stem = stem[opts.cut_front:]
    if opts.cut_back > 0:
        stem = stem[:-opts.cut_back] if opts.cut_back < len(stem) else ""
    if opts.strip_brackets:
        stem = _BRACKETS.sub(" ", stem)
    if opts.tidy_spaces or opts.strip_brackets:
        stem = re.sub(r"\s+", " ", stem).strip(" _-")
    if opts.case == "lower":
        stem = stem.lower()
    elif opts.case == "upper":
        stem = stem.upper()
    elif opts.case == "title":
        stem = _title(stem)
    if opts.date_mode != "off":
        d = _date_of(path, opts.date_mode, taken)
        if d:
            stem = _place(stem, d.strftime(opts.date_format), opts.date_pos, opts.date_sep)
        else:
            note = "날짜를 읽지 못했어요"
    if opts.number:
        n = opts.number_start + index * opts.number_step
        stem = _place(stem, f"{n:0{max(1, opts.number_digits)}d}", opts.number_pos, opts.number_sep)
    folder = os.path.basename(os.path.dirname(path))
    if opts.prefix:
        stem = opts.prefix.replace("{폴더}", folder) + stem
    if opts.suffix:
        stem = stem + opts.suffix.replace("{폴더}", folder)
    if ext:
        if opts.ext_mode == "lower":
            ext = ext.lower()
        elif opts.ext_mode == "upper":
            ext = ext.upper()
        elif opts.ext_mode == "set":
            v = opts.ext_value.strip().lstrip(".")
            ext = f".{v}" if v else ext
        elif opts.ext_mode == "remove":
            ext = ""
    name = stem + ext
    fixed = winfs.safe_component(name, max_len=240) if name.strip() else ""
    if fixed and fixed != name:
        note = (note + " · " if note else "") + "쓸 수 없는 글자를 바꿨어요"
    return fixed, note


def plan(paths: list[str], opts: Options, taken: Callable[[str], datetime | None] | None = None,
         block: Callable[[str], str] | None = None) -> list[Plan]:
    """새 이름 미리보기. 겹치거나 쓸 수 없는 이름을 표시한다. block(경로) = 이름을 바꾸면 안 되는 이유 (Guard.block)."""
    out: list[Plan] = []
    dirs = {p for p in paths if os.path.isdir(winfs.long_path(p))}
    for i, p in enumerate(paths):
        if not os.path.lexists(winfs.long_path(p)):
            out.append(Plan(p, os.path.basename(p), "bad", "지금은 없어요 (옮겼거나 지웠어요)"))
            continue
        try:
            name, note = new_name(p, opts, i, taken)
        except ValueError as e:
            out.append(Plan(p, os.path.basename(p), "bad", str(e)))
            continue
        if not name:
            out.append(Plan(p, "", "bad", "이름이 비어요"))
            continue
        if os.path.splitext(name)[0].upper() in _RESERVED:
            out.append(Plan(p, name, "bad", "윈도우가 쓰는 이름이라 쓸 수 없어요"))
            continue
        status = "same" if name == os.path.basename(p) else "ok"
        why = block(p) if block and status == "ok" else ""
        if why:
            out.append(Plan(p, name, "bad", why))
            continue
        out.append(Plan(p, name, status, note))
    # 겹침: 새 이름끼리 같거나, 바꾸지 않는 다른 파일과 같은 이름
    leaving = {winfs.norm(pl.src) for pl in out if pl.status == "ok"}
    seen: dict[str, Plan] = {}
    for pl in out:
        if pl.status == "bad":
            continue
        key = winfs.norm(pl.dst)
        if key in seen:
            for x in (seen[key], pl):
                if x.status in ("ok", "conflict"):
                    x.status = "conflict"
                    x.note = "새 이름이 다른 파일과 같아요"
            continue
        seen[key] = pl
        if pl.status != "ok":
            continue
        if key == winfs.norm(pl.src):
            continue  # 대소문자만 바뀜
        if os.path.lexists(winfs.long_path(pl.dst)) and key not in leaving:
            pl.status = "conflict"
            pl.note = "같은 이름의 파일이 이미 있어요"
    for pl in out:
        pl.is_dir = pl.src in dirs
    return out


def apply(plans: list[Plan], journal, title: str,
          progress: Callable[[int, int], None] | None = None) -> Result:
    """'ok'인 것만 바꾼다. 기록에 남겨서 되돌릴 수 있다."""
    from bangju.core.journal import MoveItem

    todo = [p for p in plans if p.status == "ok"]
    res = Result()
    if not todo:
        return res
    bid, label = journal.begin_batch("rename", title)
    res.batch_id = bid
    # 폴더와 그 안의 것을 같이 바꾸면 안쪽 것부터 (1.13.0 — 폴더 이름이 먼저 바뀌면 안의 파일을 못 찾는다)
    pending = sorted(todo, key=lambda p: -_depth(p.src))
    done = 0
    while pending:
        progressed = False
        rest = []
        for pl in pending:
            free = (not os.path.lexists(winfs.long_path(pl.dst))) or winfs.norm(pl.dst) == winfs.norm(pl.src)
            if not free:
                rest.append(pl)
                continue
            try:
                lp = winfs.long_path(pl.src)
                size = 0 if os.path.isdir(lp) else os.path.getsize(lp)
            except OSError:
                res.failed.append((pl.src, "파일이 없어요"))
                progressed = True
                continue
            err, _dst = journal.move_one(bid, label, MoveItem(pl.src, size, "", "이름 바꾸기", dest=pl.dst, exact=True))
            if err:
                res.failed.append((pl.src, err))
            else:
                res.ok += 1
            done += 1
            progressed = True
            if progress:
                progress(done, len(todo))
        if not progressed:
            for pl in rest:
                res.failed.append((pl.src, "새 이름이 아직 다른 파일 이름이라 못 바꿨어요 (서로 맞바꾸는 이름은 두 번에 나눠 바꿔 주세요)"))
            break
        pending = rest
    journal.finish_batch(bid)
    return res


def _depth(path: str) -> int:
    return os.path.normpath(path).count(os.sep)


def batch_title(plans: list[Plan]) -> str:
    """[기록]에 남길 작업 이름."""
    first = next((p for p in plans if p.status == "ok"), None)
    if first is None:
        return "이름 바꾸기"
    return f"이름 바꾸기 - {os.path.basename(os.path.dirname(first.src)) or first.src}"


def after(paths: list[str], plans: list[Plan], res: Result) -> list[str]:
    """바꾼 뒤의 경로 (목록을 이어서 쓰려고). 이름이 바뀐 폴더 안에 있던 것의 경로도 따라 바꾼다."""
    failed = {winfs.norm(src) for src, _why in res.failed}
    done = {winfs.norm(p.src): p.dst for p in plans if p.status == "ok" and winfs.norm(p.src) not in failed}
    dirs = {winfs.norm(p.src) for p in plans if p.is_dir}
    folders = {k: os.path.basename(d) for k, d in done.items() if k in dirs}

    def one(p: str) -> str:
        out = done.get(winfs.norm(p), p)
        if not folders:
            return out
        tail, up = [os.path.basename(out)], os.path.dirname(p)
        while os.path.dirname(up) != up:  # 위 폴더들의 새 이름
            tail.append(folders.get(winfs.norm(up), os.path.basename(up)))
            up = os.path.dirname(up)
        return os.path.join(up, *reversed(tail))

    return [one(p) for p in paths]


def digest(plans: list[Plan]) -> str:
    """미리 본 것과 지금 바꿀 것이 같은지 견줄 표시."""
    h = hashlib.sha1()
    for p in plans:
        if p.status == "ok":
            h.update(f"{p.src}\0{p.new_name}\n".encode("utf-8", "surrogatepass"))
    return h.hexdigest()


# ---------------------------------------------------------------- 목록
def files_in(folder: str, want=None, subfolders: bool = True, limit: int = 20000) -> list[str]:
    """폴더 안 파일 (숨김·보관함 폴더 빼고). want(경로)가 False면 뺀다."""
    out: list[str] = []
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith((".", "$", "_정리대기")))
        for f in sorted(filenames, key=str.lower):
            p = os.path.join(dirpath, f)
            if want is None or want(p):
                out.append(p)
                if len(out) >= limit:
                    return out
        if not subfolders:
            break
    return out


class TakenDates:
    """사진을 찍은 날짜. 파일마다 읽느라 느려서(사진 한 장에 몇 ms~) 읽은 것은 기억한다 (크기·수정한 때가 같으면)."""

    KEEP = 50_000

    def __init__(self):
        self._got: dict[tuple, datetime | None] = {}

    @staticmethod
    def _key(path: str) -> tuple | None:
        try:
            st = os.stat(winfs.long_path(path))
        except OSError:
            return None
        return winfs.norm(path), st.st_size, st.st_mtime

    def __call__(self, path: str) -> datetime | None:
        from bangju.core import photos

        if not photos.is_photo(path):
            return None
        k = self._key(path)
        if k is None:
            return None
        if k not in self._got:
            if len(self._got) >= self.KEEP:
                self._got.clear()
            try:
                self._got[k] = photos.taken_datetime(path)
            except Exception:  # noqa: BLE001 - 깨진 사진
                self._got[k] = None
        return self._got[k]

    def warm(self, paths: Iterable[str], seconds: float | None = None,
             progress: Callable[[int, int], None] | None = None) -> tuple[int, int]:
        """미리 읽어 둔다 → (읽은 사진, 모든 사진). seconds 를 넘기면 거기까지만 (다음에 이어서)."""
        from bangju.core import photos

        todo = [p for p in paths if photos.is_photo(p)]
        end = None if seconds is None else time.monotonic() + seconds
        for i, p in enumerate(todo):
            if end is not None and time.monotonic() > end:
                return i, len(todo)
            self(p)
            if progress:
                progress(i + 1, len(todo))
        return len(todo), len(todo)


def ordered(paths: list[str], key: str, taken: Callable[[str], datetime | None]) -> list[str]:
    """번호를 매기는 순서로 (ORDERS)."""
    ps = list(paths)

    def stat(p, what):
        try:
            return getattr(os.stat(winfs.long_path(p)), what)
        except OSError:
            return 0

    if key == "name":
        ps.sort(key=lambda p: text_key(os.path.basename(p)))
    elif key in ("mtime", "size"):
        ps.sort(key=lambda p: stat(p, "st_" + key))
    elif key == "taken":
        def when(p):
            d = taken(p)
            return d.timestamp() if d else stat(p, "st_mtime")

        ps.sort(key=when)
    return ps


# ---------------------------------------------------------------- 이름을 바꾸면 안 되는 자리 (1.13.0)
class Guard:
    """block: 바꾸면 윈도우가 고장 나는 자리라 막는다. warn: 바꿀 수는 있지만 알려 줄 것 (프로그램·게임 폴더 안)."""

    def __init__(self, quarantine_name: str, games: Iterable[str] = ()):
        from bangju.core import appdirs, programs, usagehold

        e = programs.Env.current()
        ms = "Microsoft"
        self.menus = self._norms(e.start_menus)  # 시작 메뉴의 바로 가기 이름은 바꿔도 된다
        self.windows = self._norms([e.windir, os.path.join(e.program_data, ms), os.path.join(e.program_data, "Package Cache"),
                                    os.path.join(e.local_appdata, ms, "Windows"), os.path.join(e.appdata, ms, "Windows")])
        self.base = set(self._norms(usagehold.Judge(None, quarantine_name=quarantine_name).base)) \
            | set(self._norms([*e.program_files, *e.start_menus]))
        self.selfs = self._norms(appdirs.self_folders())
        self.q = quarantine_name.lower()
        self.programs = self._norms(e.program_files)
        self.games = set(self._norms(games))
        self._inside: dict[str, tuple[str, str]] = {}

    @staticmethod
    def _norms(paths: Iterable[str]) -> list[str]:
        return [winfs.norm(p) for p in paths if p]

    @staticmethod
    def _in(key: str, folder: str) -> bool:
        return key == folder or key.startswith(folder if folder.endswith(os.sep) else folder + os.sep)

    def _folder(self, folder: str) -> tuple[str, str]:
        """그 폴더 안에 있는 것이면 → (막는 이유, 알려 줄 것). 폴더마다 한 번만 본다."""
        k = winfs.norm(folder)
        if k not in self._inside:
            self._inside[k] = self._look(k)
        return self._inside[k]

    def _look(self, k: str) -> tuple[str, str]:
        parts = k.replace("\\", "/").split("/")
        if self.q in parts:
            return "보관함에 있는 것이에요. 이름을 바꾸면 되돌릴 수 없어서 그대로 둬요.", ""
        if any(self._in(k, d) for d in self.windows) and not any(self._in(k, d) for d in self.menus):
            return "윈도우가 쓰는 폴더 안에 있어요.", ""
        if any(self._in(k, d) for d in self.selfs):
            return "방주가 쓰는 폴더 안에 있어요.", ""
        up = k
        while os.path.dirname(up) != up:
            if up in self.games:
                return "", "게임 폴더 안에 있어요"
            up = os.path.dirname(up)
        if "steamapps" in parts:
            return "", "Steam 게임 폴더 안에 있어요"
        if any(self._in(k, d) for d in self.programs):
            return "", "설치한 프로그램 폴더 안에 있어요"
        return "", ""

    def block(self, path: str) -> str:
        from bangju.core import usagehold

        k = winfs.norm(path)
        parent = os.path.dirname(k)
        if parent == k:
            return "드라이브 이름은 여기서 바꿀 수 없어요."
        name = os.path.basename(path).lower()
        if os.path.dirname(parent) == parent and (name in usagehold.ROOT_NAMES or name == self.q or name.startswith("$")):
            return "윈도우나 방주가 쓰는 이름이에요."
        if k in self.base or k in self.selfs or k in self.windows:
            return "윈도우가 정해 둔 폴더예요 (문서·다운로드·Program Files 등)."
        why = self._folder(parent)[0]
        if why:
            return why
        if any(d != k and self._in(d, k) for d in (*self.windows, *self.base, *self.selfs)):
            return "안에 윈도우나 방주가 쓰는 폴더가 들어 있어요."
        return ""

    def warn(self, path: str) -> str:
        from bangju.core import filetypes

        k = winfs.norm(path)
        if k in self.games:
            return "게임 폴더예요"
        return self._folder(os.path.dirname(k))[1] or ("프로그램 파일이에요" if filetypes.kind_of(path) == "program" else "")
