"""빈 폴더·0바이트 파일·받다 만 파일·확장자가 안 맞는 파일·깨진 파일(사진·압축파일·영상) 찾기.

- 찾기만 하고, 정리는 journal로 _정리대기에 옮긴다 (지우지 않음, [기록]에서 되돌림).
- 게임·프로그램·개발(코드) 폴더와 방주 자신의 폴더, 제외·보호 폴더, 숨김·시스템 파일,
  바로가기 폴더(정션), OneDrive 온라인 전용 파일은 건드리지 않는다.
- 확실한 것만 처음부터 체크하고, 애매한 것은 '주의'로 보여 주고 체크하지 않는다.
  - 빈 폴더: 안에 파일이 하나도 없는 폴더(빈 하위 폴더, desktop.ini·Thumbs.db만 있어도 빈 것으로 본다).
    가장 바깥 빈 폴더 하나로 묶어서 보여 준다. 최근에 바뀐 빈 폴더는 '주의'(방금 만든 정리용 폴더일 수 있음).
  - 0바이트 파일: 영상·사진·음악·압축·문서·프로그램이 0바이트면 확실히 깨진 것. 그 밖의 것은 프로그램이
    표시용으로 만든 빈 파일일 수 있어 '주의'.
  - 받다 만 파일: 브라우저가 받다 만 파일(.crdownload 등)은 며칠 지나면 안전. 토렌트·다운로드 프로그램의
    파일(.!qB, .part, .aria2 …)은 이어 받는 중일 수 있어 '주의'.
  - 확장자가 안 맞는 파일(1.15.0): 앞부분을 읽어 본 실제 형식과 확장자가 다른 것(core/sniff.py). 지우지 않고
    확장자를 고친다(fix_ext — 이름 바꾸기와 같은 길이라 [기록]에서 되돌린다). 웹페이지·프로그램이 사진 이름을 하고
    있는 것은 고치지 않고 알려만 준다.
  - 깨진 사진·압축파일(선택, 1.15.0): 끝까지 읽어 본다(core/filecheck.py). 처음에는 체크하지 않는다.
  - 깨진 영상(선택): ffprobe가 길이·화면을 읽지 못하는 영상. 일부는 재생될 수 있어 '주의'.
- 윈도우가 정해 둔 폴더(음악·사진·저장된 게임 등)는 비어 있어도 빈 폴더로 보지 않는다(1.15.0).
"""

from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable

from bangju.core import appdirs, filecheck, filetypes, sniff, winfs
from bangju.core.rowcache import RowCache
from bangju.core.scanner import Cancelled

KINDS = ("empty_dir", "zero", "partial", "wrong_ext", "broken_image", "broken_archive", "broken_video")
SLOW = ("broken_image", "broken_archive", "broken_video")  # 파일을 끝까지 읽어서 오래 걸리는 것
KIND_LABEL = {
    "empty_dir": "빈 폴더",
    "zero": "0바이트 파일",
    "partial": "받다 만 파일",
    "wrong_ext": "확장자가 안 맞는 파일",
    "broken_image": "깨진 사진",
    "broken_archive": "깨진 압축파일",
    "broken_video": "깨진 영상",
}

# 브라우저가 받다 만 파일: 브라우저를 다시 켜면 이어 받지 못하는 경우가 대부분
BROWSER_PARTIAL = (".crdownload", ".opdownload", ".download", ".partial")
# 토렌트·다운로드 프로그램: 멈춰 두고 나중에 이어 받을 수 있다
TOOL_PARTIAL = (".!qb", ".!ut", ".bc!", ".part", ".aria2", ".xltd", ".td", ".td.cfg", ".downloading", ".dlpart",
                ".filepart")
TEMP_FILES = (".tmp", ".temp")
SURE_ZERO_KINDS = {"video", "image", "audio", "archive", "document", "program"}
RECENT_SECONDS = 120  # 방금 바뀐 파일은 쓰는 중일 수 있어 건드리지 않는다


@dataclass
class JunkItem:
    path: str
    kind: str  # KINDS
    size: int
    mtime: float
    note: str  # 왜 찾았는지 / 주의할 점
    sure: bool  # True면 처음부터 체크 (안전)
    is_dir: bool = False
    fix: str = ""  # 확장자를 고친 이름 (wrong_ext). 있으면 지우는 대신 고친다

    @property
    def name(self) -> str:
        return os.path.basename(self.path)


@dataclass
class JunkOptions:
    roots: list[str]
    kinds: set[str] = field(default_factory=lambda: {"empty_dir", "zero", "partial"})
    partial_days: int = 3  # 받다 만 파일은 이 일수가 지나야 찾는다
    recent_days: int = 7  # 이보다 최근에 바뀐 빈 폴더는 '주의'
    excluded_folders: list[str] = field(default_factory=list)
    excluded_names: list[str] = field(default_factory=list)
    protected_folders: list[str] = field(default_factory=list)
    quarantine_name: str = "_정리대기"
    workers: int = 2
    games: list[str] = field(default_factory=list)  # 방주가 아는 게임 폴더 (엔진을 몰라도 건너뛴다)


@dataclass
class JunkResult:
    items: list[JunkItem]
    dirs_seen: int = 0
    files_seen: int = 0
    skipped_games: int = 0  # 통째로 건너뛴 게임·프로그램·개발 폴더 수
    skipped_dirs: list[tuple[str, str]] = field(default_factory=list)
    videos_checked: int = 0
    images_checked: int = 0
    archives_checked: int = 0
    cloud: int = 0  # 인터넷에만 있어서 보지 않은 파일 (열면 내려받게 된다)
    locked: int = 0  # 암호가 걸려 있어 확인하지 못한 압축파일
    notes: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def partial_kind(name: str) -> str | None:
    """받다 만 파일이면 'browser' / 'tool' / 'temp'."""
    low = name.lower()
    if low.endswith(BROWSER_PARTIAL) or low.startswith("unconfirmed "):
        return "browser"
    if low.endswith(TOOL_PARTIAL):
        return "tool"
    if low.endswith(TEMP_FILES):
        return "temp"
    return None


class VideoCheckCache(RowCache):
    """깨진 영상 확인 결과 (cache.db). 크기·수정 시각이 그대로면 다시 확인하지 않는다."""

    TABLE = "video_check"
    COLS = ("key", "size", "mtime", "ok", "updated")
    SCHEMA = "key TEXT PRIMARY KEY, size INTEGER, mtime REAL, ok INTEGER, updated REAL"

    def get(self, path: str, size: int, mtime: float) -> bool | None:
        row = self.row(winfs.norm(path))
        if not row or row[1] != size or abs(row[2] - mtime) > 1e-6:
            return None
        return bool(row[3])

    def put(self, path: str, size: int, mtime: float, ok: bool) -> None:
        self.keep(winfs.norm(path), size, mtime, int(ok), time.time())


def find_junk(
    opts: JunkOptions,
    cancel: Callable[[], bool] = lambda: False,
    progress: Callable[[str, int, int], None] | None = None,
    probe: Callable[[str], bool] | None = None,
    now: float | None = None,
    video_cache: VideoCheckCache | None = None,
    check_cache: filecheck.Cache | None = None,
) -> JunkResult:
    """probe(path) -> 영상이 멀쩡하면 True. None이면 ffmpeg로 확인한다."""
    now = now or time.time()
    res = JunkResult([])
    excluded_names = {n.casefold() for n in opts.excluded_names} | {opts.quarantine_name.casefold()}
    roots = [r for r in _dedupe(opts.roots) if os.path.isdir(r)]
    missing = [r for r in opts.roots if r and not os.path.isdir(r)]
    if missing:
        res.notes.append("찾을 수 없는 폴더: " + ", ".join(missing))
    videos: list[tuple[str, int, float]] = []
    inside: list[tuple[str, int, float]] = []  # 앞부분을 읽어 볼 파일
    games = {winfs.norm(g) for g in opts.games if g}
    keep = _windows_folders(opts.quarantine_name) if "empty_dir" in opts.kinds else set()

    def walk(d: str, is_root: bool) -> bool:
        """d 안에 남길 것(파일·건너뛴 폴더)이 있으면 True. 비었으면 False."""
        if cancel():
            raise Cancelled()
        res.dirs_seen += 1
        if progress and res.dirs_seen % 200 == 0:
            progress(f"폴더 {res.dirs_seen:,}개 · 파일 {res.files_seen:,}개 확인", 0, 0)
        try:
            with os.scandir(winfs.long_path(d)) as it:
                entries = list(it)
        except OSError as e:
            res.errors.append(f"폴더를 열 수 없음: {d} ({e.strerror or e})")
            return True
        files_lower, dirs_lower = set(), set()
        for e in entries:
            try:
                (dirs_lower if e.is_dir(follow_symlinks=False) else files_lower).add(e.name.lower())
            except OSError:
                pass
        why = "게임 폴더" if winfs.norm(d) in games else appdirs.classify(d, files_lower, dirs_lower)
        if why and is_root and not (why == "방주 폴더" or why.startswith("게임")):
            why = None  # 맨 위 폴더(다운로드 등)에는 설치 파일이 흔하다
        if why:
            res.skipped_games += 1
            res.skipped_dirs.append((d, why))
            return True  # 게임·프로그램·개발 폴더는 통째로 건드리지 않는다
        has_content = False
        empty_children: list[tuple[str, float]] = []
        for e in entries:
            path = os.path.join(d, e.name)
            try:
                if winfs.is_link_or_junction(e):
                    has_content = True
                    continue
                st = e.stat(follow_symlinks=False)
                if e.is_dir(follow_symlinks=False):
                    hidden = winfs.is_system(st) or (winfs.attrs(st) & winfs.FILE_ATTRIBUTE_HIDDEN)
                    if (hidden or e.name.casefold() in excluded_names
                            or winfs.under_any(path, opts.excluded_folders)
                            or winfs.under_any(path, opts.protected_folders)):
                        has_content = True
                        continue
                    if walk(path, False):
                        has_content = True
                    else:
                        empty_children.append((path, st.st_mtime))
                    continue
            except OSError as err:
                res.errors.append(f"읽을 수 없음: {path} ({err.strerror or err})")
                has_content = True
                continue
            res.files_seen += 1
            if e.name.lower() in winfs.JUNK_NAMES:
                continue  # desktop.ini·Thumbs.db만 있으면 빈 폴더로 본다
            has_content = True
            _check_file(path, e.name, st, opts, now, res, videos, inside)
        if not has_content and not is_root and winfs.norm(d) in keep:
            has_content = True  # 비어 있어도 윈도우가 쓰는 폴더
        if not has_content and not is_root:
            return False  # 이 폴더 전체가 비었다: 바깥 폴더에서 한 번에 보여 준다
        if "empty_dir" in opts.kinds:
            for path, mtime in empty_children:
                recent = now - mtime < opts.recent_days * 86400
                res.items.append(JunkItem(
                    path, "empty_dir", 0, mtime,
                    f"최근 {opts.recent_days}일 안에 바뀐 폴더예요. 방금 만들어 둔 폴더일 수 있어요" if recent
                    else "안에 파일이 하나도 없어요", not recent, True))
        return True

    for r in roots:
        if winfs.under_any(r, opts.protected_folders) or winfs.under_any(r, opts.excluded_folders):
            res.notes.append(f"손대지 않을 폴더·검사 안 할 폴더라서 건너뜀: {r}")
            continue
        if winfs.under_any(r, opts.games):
            res.notes.append(f"게임 폴더라서 건너뜀: {r}")
            continue
        walk(r, True)

    if res.cloud:
        res.notes.append(f"인터넷(OneDrive 등)에만 있는 파일 {res.cloud:,}개는 보지 않았어요 (열면 내려받게 돼서)")
    if inside:
        fakes = _check_inside(inside, opts, cancel, progress, res, check_cache)
        videos = [v for v in videos if v[0] not in fakes]
    if "broken_video" in opts.kinds and videos:
        _check_videos(videos, opts, cancel, progress, probe, res, video_cache)
    res.items.sort(key=lambda x: (KINDS.index(x.kind), x.path.casefold()))
    return res


def _windows_folders(quarantine_name: str) -> set[str]:
    """음악·사진·저장된 게임처럼 윈도우가 정해 둔 폴더 (판단은 usagehold 와 같은 목록)."""
    from bangju.core import usagehold

    return {winfs.norm(p) for p in usagehold.Judge(None, quarantine_name=quarantine_name).base}


def _check_file(path, name, st, opts: JunkOptions, now: float, res: JunkResult, videos: list, inside: list) -> None:
    if not winfs.is_regular(st) or winfs.is_system(st) or (winfs.attrs(st) & winfs.FILE_ATTRIBUTE_HIDDEN):
        return
    if winfs.is_cloud_only(st):
        res.cloud += 1
        return
    if name.startswith(".") or now - st.st_mtime < RECENT_SECONDS:
        return
    pk = partial_kind(name)
    if pk:
        if "partial" in opts.kinds and now - st.st_mtime >= opts.partial_days * 86400:
            days = int((now - st.st_mtime) / 86400)
            if pk == "browser":
                note, sure = f"브라우저가 받다 만 파일이에요 ({days}일째 그대로)", True
            elif pk == "tool":
                note, sure = f"토렌트·다운로드 프로그램이 이어 받는 중일 수 있어요 ({days}일째 그대로)", False
            else:
                note, sure = f"임시 파일이에요. 프로그램이 아직 쓰는 중일 수도 있어요 ({days}일째 그대로)", False
            res.items.append(JunkItem(path, "partial", st.st_size, st.st_mtime, note, sure))
        return
    kind = filetypes.kind_of(name)
    if st.st_size == 0:
        if "zero" in opts.kinds:
            if kind in SURE_ZERO_KINDS:
                note, sure = f"{filetypes.LABEL[kind]}인데 내용이 비어 있어요 (열리지 않는 파일)", True
            else:
                note, sure = "내용이 비어 있어요. 프로그램이 표시용으로 만든 파일일 수 있어요", False
            res.items.append(JunkItem(path, "zero", 0, st.st_mtime, note, sure))
        return
    video = kind == "video" and "broken_video" in opts.kinds
    look = (("wrong_ext" in opts.kinds and filetypes.ext_of(name) in sniff.CHECKED)
            or ("broken_image" in opts.kinds and kind == "image")
            or ("broken_archive" in opts.kinds and filecheck.testable(path)))
    if video:
        videos.append((path, st.st_size, st.st_mtime))
    if look:
        inside.append((path, st.st_size, st.st_mtime))


_FAKE = {"web": "내용이 웹페이지예요. 받기에 실패한 파일일 수 있어요",
         "program": "내용이 프로그램(EXE)이에요. 모르는 파일이면 열지 마세요"}


def _check_inside(files, opts: JunkOptions, cancel, progress, res: JunkResult, cache: filecheck.Cache | None) -> set[str]:
    """앞부분을 읽어 확장자가 안 맞는 것을 찾고, 사진·압축파일은 끝까지 멀쩡한지 본다.
    → 웹페이지·프로그램이 다른 이름을 하고 있는 것 (깨진 영상으로 또 알리지 않게)."""
    images, archives, fakes = [], [], set()
    for n, (path, size, mtime) in enumerate(files):
        if cancel():
            raise Cancelled()
        if progress and n % 200 == 0:
            progress(f"실제 형식을 확인하는 중… {n:,} / {len(files):,}", n, len(files))
        try:
            real = sniff.mismatch(path)
        except OSError:
            continue
        family = real.family if real else "archive" if filecheck.testable(path) else filetypes.kind_of(path)
        if real and family in _FAKE:
            fakes.add(path)
            kind = "wrong_ext" if "wrong_ext" in opts.kinds else \
                {"image": "broken_image", "archive": "broken_archive"}.get(filetypes.kind_of(path), "")
            if kind in opts.kinds:
                res.items.append(JunkItem(path, kind, size, mtime, _FAKE[family], False))
            continue
        item = None
        if real and "wrong_ext" in opts.kinds:
            item = JunkItem(path, "wrong_ext", size, mtime, f"실제 형식은 {sniff.is_a(real.label)}",
                            family == "image" == filetypes.kind_of(path),
                            fix=sniff.fixed_name(os.path.basename(path), real))
        if family == "image" and "broken_image" in opts.kinds:
            images.append((path, size, mtime, item))
        elif family == "archive" and "broken_archive" in opts.kinds and filecheck.testable(path):
            archives.append((path, size, mtime, item))
        elif item:
            res.items.append(item)
    _check_images(images, cancel, progress, res, cache)
    _check_archives(archives, cancel, progress, res, cache)
    return fakes


def _put(res: JunkResult, kind: str, f, state: str, note: str) -> None:
    path, size, mtime, item = f
    if state == filecheck.BROKEN:
        res.items.append(JunkItem(path, kind, size, mtime, note, False))
    elif item:
        res.items.append(item)  # 멀쩡하고 확장자만 안 맞는 것


def _check_images(images, cancel, progress, res: JunkResult, cache: filecheck.Cache | None) -> None:
    todo = []
    for f in images:
        known = cache.get(*f[:3]) if cache else None
        if known:
            _put(res, "broken_image", f, *known)
        else:
            todo.append(f)
    res.images_checked = len(images)
    if not todo:
        return
    with ThreadPoolExecutor(max_workers=max(2, min(4, (os.cpu_count() or 2) // 2))) as ex:
        futures = [(f, ex.submit(filecheck.image_state, f[0])) for f in todo]
        try:
            for n, (f, fut) in enumerate(futures, 1):
                if cancel():
                    raise Cancelled()
                state, note = fut.result()
                if cache:
                    cache.put(*f[:3], state, note)
                _put(res, "broken_image", f, state, note)
                if progress and (n % 20 == 0 or n == len(todo)):
                    progress(f"사진이 끝까지 열리는지 확인하는 중… {n:,} / {len(todo):,}", n, len(todo))
        finally:
            for _f, fut in futures:
                fut.cancel()


def _check_archives(archives, cancel, progress, res: JunkResult, cache: filecheck.Cache | None) -> None:
    from bangju.core import gamearchive, gamelib

    if archives and not gamelib.seven_zip():
        res.notes.append("7-Zip이 없어서 깨진 압축파일은 찾지 못했어요")
        res.items += [f[3] for f in archives if f[3]]
        return
    todo, done = [], 0
    for f in archives:
        known = cache.get(*f[:3]) if cache else None
        if known:
            res.locked += known[0] == filecheck.LOCKED
            _put(res, "broken_archive", f, *known)
        else:
            todo.append(f)
    res.archives_checked = len(archives)
    total = sum(f[1] for f in todo) or 1
    for n, f in enumerate(todo, 1):
        name = os.path.basename(f[0])

        def say(pct: int, n=n, f=f, name=name):
            if progress:
                progress(f"압축파일을 확인하는 중… {n:,} / {len(todo):,} · {name}", int((done + f[1] * pct / 100) * 1000 / total), 1000)

        say(0)
        try:
            state, note = filecheck.archive_state(f[0], say, cancel)
        except gamearchive.Refused as e:
            if e.code == "cancelled":
                raise Cancelled() from None
            state, note = filecheck.UNKNOWN, ""
        if cache:
            cache.put(*f[:3], state, note)
        res.locked += state == filecheck.LOCKED
        _put(res, "broken_archive", f, state, note)
        done += f[1]


# ---------------------------------------------------------------- 확장자 고치기
def fix_plans(items: list[JunkItem], block: Callable[[str], str] = lambda _p: "") -> list:
    """확장자를 고칠 계획 (renamer.Plan). 같은 이름이 이미 있으면 '이름 (1)'. 그 사이 바뀐 파일은 하지 않는다."""
    from bangju.core import renamer

    out, taken = [], set()
    for i in items:
        if not i.fix:
            continue
        try:
            real = sniff.mismatch(i.path)
        except OSError:
            real = None
        name = sniff.fixed_name(i.name, real) if real else ""
        why = block(i.path) if name else "그 사이 바뀌었거나 없어졌어요"
        if why:
            out.append(renamer.Plan(i.path, name or i.name, "bad", why))
            continue
        folder = os.path.dirname(i.path)
        stem, ext = os.path.splitext(name)
        n = 0
        while winfs.norm(os.path.join(folder, name)) in taken or os.path.lexists(winfs.long_path(os.path.join(folder, name))):
            n += 1
            name = f"{stem} ({n}){ext}"
        taken.add(winfs.norm(os.path.join(folder, name)))
        out.append(renamer.Plan(i.path, name, "ok"))
    return out


def fix_ext(items: list[JunkItem], journal, block: Callable[[str], str] = lambda _p: "",
            progress: Callable[[int, int], None] | None = None):
    """확장자를 실제 형식에 맞게 고친다. → (계획, renamer.Result). [기록]에서 되돌린다."""
    from bangju.core import renamer

    plans = fix_plans(items, block)
    first = next((p for p in plans if p.status == "ok"), None)
    title = "확장자 고치기" + (f" - {os.path.basename(os.path.dirname(first.src)) or first.src}" if first else "")
    res = renamer.apply(plans, journal, title, progress)
    res.failed += [(p.src, p.note) for p in plans if p.status != "ok"]
    return plans, res


def _check_videos(videos, opts: JunkOptions, cancel, progress, probe, res: JunkResult,
                  cache: VideoCheckCache | None = None) -> None:
    if probe is None:
        from bangju.paths import find_tool

        if not find_tool("ffprobe"):
            res.notes.append("ffmpeg가 없어서 깨진 영상은 찾지 못했어요 ([중복 찾기] 탭 위쪽 안내를 보세요)")
            return
        probe = video_readable
    broken_note = "영상 끝부분을 읽지 못했어요 (덜 받았거나 깨짐). 앞부분은 재생될 수도 있어요"
    todo = []
    for v in videos:
        known = cache.get(*v) if cache else None
        if known is None:
            todo.append(v)
        elif not known:
            res.items.append(JunkItem(v[0], "broken_video", v[1], v[2], broken_note, False))
    done = 0
    total = len(todo)
    with ThreadPoolExecutor(max_workers=max(1, opts.workers)) as ex:
        futures = [(v, ex.submit(probe, v[0])) for v in todo]
        try:
            for (path, size, mtime), fut in futures:
                if cancel():
                    raise Cancelled()
                ok = fut.result()
                done += 1
                if cache:
                    cache.put(path, size, mtime, ok)
                if progress:
                    progress(f"영상이 끝까지 열리는지 확인 중… {done:,} / {total:,}", done, total)
                if not ok:
                    res.items.append(JunkItem(path, "broken_video", size, mtime, broken_note, False))
        finally:
            for _v, f in futures:
                f.cancel()
    res.videos_checked = len(videos)


BROKEN_HINTS = ("partial file", "ended prematurely", "moov atom not found", "invalid data", "truncat",
                "end of file", "error while decoding", "could not find codec parameters")


def video_readable(path: str) -> bool:
    """영상을 끝까지 받은 멀쩡한 파일인지 ffmpeg로 확인한다.

    1) ffprobe로 길이와 영상 트랙을 읽는다 (머리 부분이 깨졌는지).
    2) 끝부분(95% 지점) 장면 하나를 실제로 풀어 본다 (뒷부분이 잘린 '덜 받은' 영상인지).
       이때 ffmpeg가 '파일이 일찍 끝남' 같은 오류를 낼 때만 깨졌다고 본다
       (영상 트랙이 소리보다 짧은 파일처럼 장면만 없는 경우는 멀쩡한 것으로 본다).
    """
    import json
    import subprocess

    from bangju.paths import find_tool

    ffprobe, ffmpeg = find_tool("ffprobe"), find_tool("ffmpeg")
    if not ffprobe:
        return True
    flags = 0x08000000 if os.name == "nt" else 0
    try:
        cp = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "v:0", "-print_format", "json",
             "-show_entries", "format=duration:stream=codec_type,duration", path],
            capture_output=True, timeout=30, creationflags=flags, check=False,
        )
        data = json.loads(cp.stdout.decode("utf-8", "replace") or "{}")
    except subprocess.TimeoutExpired:
        return True  # 너무 오래 걸리면 판단하지 않는다 (깨졌다고 하지 않음)
    except (OSError, ValueError):
        return False
    streams = [s for s in data.get("streams") or [] if s.get("codec_type") == "video"]
    duration = 0.0
    for v in ((streams[0].get("duration") if streams else None), (data.get("format") or {}).get("duration")):
        try:
            duration = float(v)
        except (TypeError, ValueError):
            continue
        if duration > 0:
            break
    if cp.returncode != 0 or not streams or duration <= 0:
        return False
    if not ffmpeg:
        return True
    try:
        cp = subprocess.run(
            [ffmpeg, "-v", "error", "-ss", f"{duration * 0.95:.3f}", "-i", path, "-frames:v", "1", "-an", "-sn",
             "-vf", "scale=16:16,format=gray", "-f", "rawvideo", "-"],
            capture_output=True, timeout=60, creationflags=flags, check=False,
        )
    except subprocess.TimeoutExpired:
        return True
    except OSError:
        return True
    if cp.stdout:
        return True
    err = cp.stderr.decode("utf-8", "replace").lower()
    return not any(h in err for h in BROKEN_HINTS)


def _dedupe(roots: list[str]) -> list[str]:
    cleaned: list[str] = []
    for r in sorted({os.path.abspath(r) for r in roots if r}, key=lambda p: len(winfs.norm(p))):
        if not any(winfs.is_under(r, c) for c in cleaned):
            cleaned.append(r)
    return cleaned
