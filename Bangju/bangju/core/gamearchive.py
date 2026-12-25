"""게임 압축 보관 (1.5.0, 로드맵 A 3단계).

안 하는 게임 폴더를 7-Zip(7z, 보통 세기)으로 묶어 사용자가 고른 '압축본 폴더'에 두고, 원래 폴더는 보관함으로
옮긴다([기록]에서 되돌림). 켤 때는 원래 위치 옆 임시 폴더에 풀고, 압축본 목록과 같으면 원래 이름으로 바꾼다.
풀어도 압축본은 그대로 둔다 → 다시 보관할 때는 바뀐 파일(세이브 등)만 넣는다(7z u, 사용자 결정 12-20).

1.5.1: 압축이 끝난 뒤 원래 폴더를 어디로 보낼지 고른다(archive_after) — hold 보관함(기본) / bin 바로 윈도우 휴지통(send_to_bin).
휴지통도 보관함을 거쳐서 보내므로(긴 경로·휴지통보다 큰 폴더는 윈도우가 영구 삭제하지 않게 보관함에 남긴다) 어느 쪽이든 [기록]에 남는다.

지키는 것
- 원래 폴더는 압축본을 시험(7z t)하고 목록(경로·크기)이 하나도 빠짐없이 같을 때만 보관함으로 옮긴다.
- 방주가 지우는 것은 자기가 만든 것뿐: 만들다 만 압축본(.part)·풀다 만 임시 폴더.
- 7-Zip은 창 없이, 입력 닫고. 인터넷에서 받지 않는다(7-Zip이 없으면 안내만).
- 실행 중인 게임·Steam/Epic이 설치한 게임·설치형 게임은 하지 않는다(까닭을 알려 준다).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from bangju.core import gamelib, jsonfile, winfs

FORMAT = "bangju-game"
INFO_VERSION = 1
INFO_EXT = ".bangju-game.json"
LEVELS = {"fast": 1, "normal": 5, "max": 9}
AFTER = ("hold", "bin")
LEVEL_LABEL = {"fast": "빠르게", "normal": "보통", "max": "최대"}
TMP_PREFIX = ".bangju-풀기-"
_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
_PCT = re.compile(r"(\d{1,3})%")
_STATE_LOCK = threading.RLock()  # 방주 창과 계산대(같은 프로그램의 다른 스레드)가 목록을 같이 고친다

Progress = Callable[[int, int, str], None]  # (지금, 전체, 글)


class Refused(Exception):
    """할 수 없는 까닭 (code: no_7zip · bad_args · not_game · blocked · running · no_space · exists · failed · cancelled)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


# ---------------------------------------------------------------- 7-Zip
def seven() -> str:
    s = gamelib.seven_zip()
    if not s:
        raise Refused("no_7zip", "7-Zip이 없어서 압축 보관을 할 수 없어요. 7-Zip(7-zip.org)을 설치한 뒤 다시 해 주세요.")
    return s


def _arg(a: str) -> str:
    # 7-Zip은 명령줄을 스스로 나눈다: 따옴표는 묶기만 하고 역슬래시는 그냥 글자 (archive_view._arg7 과 같음)
    return f'"{a}"' if (not a or any(c in a for c in ' \t"')) else a


def run7(args: list[str], *, cwd: str | None = None, progress: Callable[[int], None] | None = None,
         cancel: Callable[[], bool] = lambda: False) -> tuple[int, str]:
    """7-Zip 을 창 없이 돌리고 (종료 코드, 출력 끝 4KB). 진행률(%)은 progress 로, cancel 이면 멈추고 Refused('cancelled')."""
    exe = seven()
    full = [*args[:1], "-bsp1", "-bso0", "-bse1", "-sccUTF-8", *args[1:]]
    if os.name == "nt":
        popen_args = f'"{exe}" ' + " ".join(_arg(a) for a in full)
    else:
        popen_args = [exe, *full]
    proc = subprocess.Popen(popen_args, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, creationflags=_NO_WINDOW)
    tail = bytearray()
    last = [-1]

    def reader():
        assert proc.stdout is not None
        while True:
            chunk = proc.stdout.read1(4096) if hasattr(proc.stdout, "read1") else proc.stdout.read(4096)
            if not chunk:
                break
            tail.extend(chunk)
            del tail[:-4096]
            text = chunk.decode("utf-8", "replace")
            found = _PCT.findall(text)
            if found:
                pct = min(100, int(found[-1]))
                if pct != last[0]:
                    last[0] = pct
                    if progress:
                        try:
                            progress(pct)
                        except Exception:  # noqa: BLE001 — 진행 알림이 실패해도 일은 계속
                            pass

    t = threading.Thread(target=reader, daemon=True)
    t.start()
    try:
        while proc.poll() is None:
            if cancel():
                proc.kill()
                proc.wait(10)
                t.join(5)
                raise Refused("cancelled", "중지했어요.")
            time.sleep(0.15)
    finally:
        if proc.poll() is None:
            proc.kill()
    t.join(10)
    text = bytes(tail).decode("utf-8", "replace").replace("\b", "").replace("\r", "\n")
    return proc.returncode, text


def archive_listing(arc: str) -> dict[str, int]:
    """압축본 안 파일 {상대 경로(소문자, /): 크기}. 폴더는 뺀다."""
    exe = seven()
    args = ["l", "-slt", "-sccUTF-8", "--", arc]
    try:
        if os.name == "nt":
            cp = subprocess.run(f'"{exe}" ' + " ".join(_arg(a) for a in args), capture_output=True,
                                stdin=subprocess.DEVNULL, timeout=600, creationflags=_NO_WINDOW, check=False)
        else:
            cp = subprocess.run([exe, *args], capture_output=True, stdin=subprocess.DEVNULL, timeout=600, check=False)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Refused("failed", f"압축본 목록을 읽지 못했어요 ({e})") from None
    text = cp.stdout.decode("utf-8", "replace").replace("\r\n", "\n")
    out: dict[str, int] = {}
    for path, size in gamelib.parse_7z_slt(text):
        out[path.replace("\\", "/").lower()] = size
    if cp.returncode != 0 and not out:
        raise Refused("failed", "압축본 목록을 읽지 못했어요 (손상됐을 수 있어요).")
    return out


def folder_listing(folder: str) -> dict[str, int]:
    """폴더 안 파일 {상대 경로(소문자, /): 크기} — 끝까지 (링크·정션은 따라가지 않음)."""
    out: dict[str, int] = {}
    base = winfs.long_path(folder)
    for root, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root, d))]
        for f in files:
            full = os.path.join(root, f)
            try:
                out[os.path.relpath(full, base).replace("\\", "/").lower()] = os.path.getsize(full)
            except OSError:
                continue
    return out


def differences(want: dict[str, int], got: dict[str, int], limit: int = 12) -> list[str]:
    diff = []
    for k, size in want.items():
        if k not in got:
            diff.append(f"없음: {k}")
        elif got[k] != size:
            diff.append(f"크기 다름: {k}")
        if len(diff) >= limit:
            return diff
    for k in got:
        if k not in want:
            diff.append(f"더 있음: {k}")
            if len(diff) >= limit:
                break
    return diff


# ---------------------------------------------------------------- 정보 파일·목록
def info_path(arc: str) -> str:
    base = arc[:-3] if arc.lower().endswith(".7z") else arc
    return base + INFO_EXT


def read_info(path: str) -> dict | None:
    try:
        with open(winfs.long_path(path), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or d.get("format") != FORMAT:
        return None
    return d


def write_info(path: str, d: dict) -> None:
    tmp = path + ".tmp"
    with open(winfs.long_path(tmp), "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    jsonfile.swap(winfs.long_path(tmp), winfs.long_path(path))


def _index_path() -> str:
    from bangju.paths import app_data_dir

    return str(app_data_dir() / "game_archives.json")


def _read_state(strict: bool = False) -> dict:
    """game_archives.json: {"dir": 압축본 폴더, "level": 세기, "archives": [압축본 경로…]}.
    설정(settings.json)에 두지 않는 까닭: 방주 창과 계산대(모아 주문)가 따로 고쳐도 서로 덮어쓰지 않게."""
    return jsonfile.read(_index_path()) if strict else jsonfile.peek(_index_path())


def _write_state(d: dict) -> None:
    jsonfile.write(_index_path(), d)


def _read_index(strict: bool = False) -> list[str]:
    return [p for p in _read_state(strict).get("archives", []) if isinstance(p, str)]


def _write_index(paths: list[str]) -> None:
    seen, out = set(), []
    for p in paths:
        k = winfs.norm(p)
        if k not in seen:
            seen.add(k)
            out.append(p)
    with _STATE_LOCK:
        d = _read_state(strict=True)
        d["archives"] = out
        _write_state(d)


def remember(arc: str) -> None:
    with _STATE_LOCK:
        _write_index(_read_index(strict=True) + [arc])


def archive_dir() -> str:
    """사용자가 고른 압축본 폴더 (아직 안 골랐으면 "")."""
    v = _read_state().get("dir")
    return v if isinstance(v, str) else ""


def archive_level() -> str:
    v = _read_state().get("level")
    return v if v in LEVELS else "normal"


def archive_after() -> str:
    """압축이 끝난 뒤 원래 폴더를 둘 곳: hold(보관함) | bin(바로 휴지통). 마지막으로 고른 것을 기억한다 (1.5.1)."""
    v = _read_state().get("after")
    return v if v in AFTER else "hold"


def set_archive_after(v: str) -> None:
    if v not in AFTER:
        raise Refused("bad_args", "after 는 hold(보관함)나 bin(휴지통)이어야 해요.")
    with _STATE_LOCK:
        d = _read_state(strict=True)
        if d.get("after") != v:
            d["after"] = v
            _write_state(d)


def set_archive_dir(path: str) -> str:
    path = os.path.normpath(path.strip()) if path and path.strip() else ""
    if not path:
        raise Refused("bad_args", "압축본을 둘 폴더를 골라 주세요.")
    if not os.path.isabs(path):
        raise Refused("bad_args", "압축본 폴더는 전체 경로여야 해요.")
    try:
        os.makedirs(winfs.long_path(path), exist_ok=True)
    except OSError as e:
        raise Refused("bad_args", f"그 폴더를 만들거나 열 수 없어요 ({e.strerror or e}).") from None
    with _STATE_LOCK:
        d = _read_state(strict=True)
        d["dir"] = path
        _write_state(d)
    return path


@dataclass
class Archived:
    archive: str  # .7z 경로
    info: dict

    @property
    def path(self) -> str:  # 원래 게임 폴더
        return self.info.get("path", "")

    @property
    def unpacked(self) -> bool:
        return bool(self.path) and os.path.isdir(self.path)

    def as_dict(self) -> dict:
        i = self.info
        exe = os.path.join(self.path, i["exe"]) if i.get("exe") else ""
        try:
            arc_size = os.path.getsize(winfs.long_path(self.archive))
        except OSError:
            arc_size = 0
        return {"archive": self.archive, "name": i.get("name", ""), "engine": i.get("engine", ""),
                "platform": i.get("platform", ""), "path": self.path, "exe": exe, "size": i.get("size", 0),
                "files": i.get("files", 0), "archive_size": arc_size, "archived": i.get("archived", ""),
                "updated": i.get("updated", ""), "unpacked": self.unpacked,
                "saves_outside": i.get("saves_outside", [])}


def list_archived(extra_dirs: list[str] = ()) -> list[Archived]:
    """기억해 둔 압축본 + 압축본 폴더에 있는 것 (정보 파일이 있는 .7z 만). 없어진 것은 목록에서 뺀다."""
    paths = _read_index()
    for d in extra_dirs:
        try:
            for n in os.listdir(winfs.long_path(d)):
                if n.lower().endswith(".7z"):
                    paths.append(os.path.join(d, n))
        except OSError:
            continue
    out, keep, seen = [], [], set()
    for p in paths:
        k = winfs.norm(p)
        if k in seen:
            continue
        seen.add(k)
        info = read_info(info_path(p))
        if info and os.path.isfile(winfs.long_path(p)):
            out.append(Archived(p, info))
            keep.append(p)
    with _STATE_LOCK:
        now = _read_index()
        gone = {winfs.norm(p) for p in paths} - {winfs.norm(p) for p in keep}
        if gone and any(winfs.norm(p) in gone for p in now):
            try:
                _write_index([p for p in now if winfs.norm(p) not in gone])
            except OSError:
                pass
    out.sort(key=lambda a: a.info.get("name", "").lower())
    return out


def find_for_folder(folder: str, extra_dirs: list[str] = ()) -> Archived | None:
    k = winfs.norm(folder)
    return next((a for a in list_archived(extra_dirs) if winfs.norm(a.path) == k), None)


# ---------------------------------------------------------------- 되는지
def running() -> list[tuple[str, str]]:
    """지금 켜져 있는 프로그램 [(실행 파일, 이름)]."""
    try:
        import psutil
    except ImportError:
        return []
    out = []
    for p in psutil.process_iter(["exe", "name"]):
        try:
            exe = p.info.get("exe") or ""
        except Exception:  # noqa: BLE001
            continue
        if exe:
            out.append((exe, p.info.get("name") or os.path.basename(exe)))
    return out


def _running_in(folder: str, now: list[tuple[str, str]] | None = None) -> list[str]:
    """이 폴더 안의 켜져 있는 프로그램. now: running() 으로 읽어 둔 것 (게임 여러 개를 볼 때)."""
    return [name for exe, name in (running() if now is None else now) if winfs.is_under(exe, folder)]


def block_reason(g: gamelib.Game, *, check_running: bool = True) -> str | None:
    """압축 보관을 하면 안 되는 까닭 (되면 None). [게임 지우기]와 같은 판단 + 실행 중."""
    if g.steam_managed:
        return "Steam이 설치한 게임이에요. 압축 보관 대신 Steam에서 지우고, 다시 할 때 Steam에서 받아요."
    if os.path.isdir(os.path.join(g.path, ".egstore")):
        return "Epic이 설치한 게임이에요. 압축 보관 대신 Epic에서 지우고, 다시 할 때 Epic에서 받아요."
    pf = [os.environ.get("ProgramFiles", "C:\\Program Files"), os.environ.get("ProgramFiles(x86)", "")]
    if g.installer or winfs.under_any(g.path, [p for p in pf if p]):
        return "설치형 게임이에요(제거 프로그램이 있거나 Program Files 안). 압축 보관 대신 [프로그램 지우기]로 지워요."
    if check_running:
        run = _running_in(g.path)
        if run:
            return f"지금 실행 중이에요({', '.join(sorted(set(run))[:3])}). 게임을 끈 뒤에 해 주세요."
    return None


def _free(path: str) -> int:
    p = path
    while p and not os.path.exists(p):
        parent = os.path.dirname(p.rstrip("\\/"))
        if parent == p:
            break
        p = parent
    try:
        return shutil.disk_usage(p or ".").free
    except OSError:
        return -1


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def archive_file_for(g: gamelib.Game, dest_dir: str) -> str:
    """이 게임의 압축본 경로: 이미 이 게임 것이 있으면 그것, 아니면 '게임 이름.7z' (다른 게임 것과 겹치면 (2)…)."""
    base = winfs.safe_component(g.name or g.folder_name) or "게임"
    n = 1
    while True:
        name = base + (f" ({n})" if n > 1 else "") + ".7z"
        arc = os.path.join(dest_dir, name)
        info = read_info(info_path(arc))
        if not os.path.exists(winfs.long_path(arc)) and not info:
            return arc
        if info and winfs.norm(info.get("path", "")) == winfs.norm(g.path):
            return arc
        n += 1


# ---------------------------------------------------------------- 압축 보관
def archive_game(
    g: gamelib.Game,
    dest_dir: str,
    *,
    open_journal: Callable,
    level: str = "normal",
    backup_dir: str | None = None,
    progress: Progress = lambda d, t, s: None,
    cancel: Callable[[], bool] = lambda: False,
) -> dict:
    """g 를 dest_dir 에 압축 보관한다. 원래 폴더는 시험이 다 맞을 때만 보관함으로. 결과 dict."""
    from bangju.core.journal import MoveItem

    seven()
    if not os.path.isdir(g.path):
        raise Refused("not_game", "게임 폴더를 찾을 수 없어요.")
    why = block_reason(g)
    if why:
        raise Refused("blocked", why)
    if not dest_dir:
        raise Refused("bad_args", "압축본을 둘 폴더를 먼저 골라 주세요.")
    if winfs.is_under(dest_dir, g.path):
        raise Refused("bad_args", "압축본 폴더가 게임 폴더 안에 있어요. 게임 폴더 밖을 골라 주세요.")
    os.makedirs(winfs.long_path(dest_dir), exist_ok=True)
    arc = archive_file_for(g, dest_dir)
    old = read_info(info_path(arc))
    update = bool(old) and os.path.isfile(winfs.long_path(arc))
    if not update and _free(dest_dir) >= 0 and _free(dest_dir) < g.size + 64 * 1024 * 1024:
        raise Refused("no_space", f"압축본 폴더의 남은 공간이 모자라요 (게임 {_mb(g.size)} · 남은 공간 {_mb(_free(dest_dir))}). "
                                  "다른 폴더를 고르거나 공간을 늘린 뒤 해 주세요.")
    name = g.name or g.folder_name
    out: dict = {"name": name, "archive": arc, "updated": update, "saves_zip": None, "saves": 0}

    if backup_dir:
        progress(0, 100, f"세이브 백업 중 · {name}")
        out["saves_zip"], out["saves"] = gamelib.backup_saves(g, backup_dir)

    mx = LEVELS.get(level, 5)
    work = arc + ".part"
    if update:
        # 바뀐 파일만: 7-Zip 이 임시 파일에 새로 쓰고 다 되면 바꾼다 (실패하면 예전 압축본 그대로)
        text = f"바뀐 파일 넣는 중 · {name}"
        progress(0, 100, text)
        _remove_quiet(arc + ".tmp")  # 7-Zip 이 바꾸는 동안 쓰는 임시 파일 (지난번에 꺼졌으면 남아 있다)
        try:
            # 디스크가 기준: 없어진 파일은 빼고(q0), 새 파일·바뀐 파일은 디스크 것으로(r2 x2 y2 w2), 같은 것은 그대로(z1)
            rc, log = run7(["u", "-t7z", f"-mx={mx}", "-mmt=on", "-up1q0r2x2y2z1w2", "--", arc, "*"], cwd=g.path,
                           progress=lambda p: progress(p, 100, text), cancel=cancel)
        finally:
            _remove_quiet(arc + ".tmp")
        target = arc
    else:
        text = f"압축하는 중 · {name}"
        progress(0, 100, text)
        if os.path.exists(winfs.long_path(work)):
            os.remove(winfs.long_path(work))
        try:
            rc, log = run7(["a", "-t7z", f"-mx={mx}", "-mmt=on", "--", work, "*"], cwd=g.path,
                           progress=lambda p: progress(p, 100, text), cancel=cancel)
        except Refused:
            _remove_quiet(work)  # 만들다 만 압축본 (방주가 만든 것)
            raise
        target = work
    if rc not in (0, 1):  # 1 = 경고(읽지 못한 파일 등) → 아래 목록 대조에서 걸러진다
        if not update:
            _remove_quiet(work)
        raise Refused("failed", "압축하지 못했어요 (7-Zip 오류). 원래 폴더는 그대로예요.\n" + _last_lines(log))

    # 시험: 깨짐 + 목록
    progress(0, 100, f"압축본 시험 중 · {name}")
    try:
        rc_t, log_t = run7(["t", "--", target], progress=lambda p: progress(p, 100, f"압축본 시험 중 · {name}"),
                           cancel=cancel)
    except Refused:  # 1.6.0: 시험하는 동안 [중지]해도 만들다 만 압축본(.part)이 남지 않게
        if not update:
            _remove_quiet(work)
        raise
    want = folder_listing(g.path)
    try:
        got = archive_listing(target) if rc_t == 0 else {}
    except Refused:
        got = {}
    diff = differences(want, got) if rc_t == 0 else ["압축본 시험 실패"]
    if diff:
        if not update:
            _remove_quiet(work)
        raise Refused("failed", "압축본이 원래 폴더와 달라서 원래 폴더는 그대로 뒀어요.\n" + "\n".join(diff[:8])
                      + ("\n" + _last_lines(log_t) if rc_t != 0 else ""))
    if not update:
        jsonfile.swap(winfs.long_path(work), winfs.long_path(arc))  # 백신이 새 압축본을 잠깐 보고 있을 수 있다

    # 정보 파일 (압축본 옆)
    from bangju.core import gamesaves

    outside = [p.path for p in gamesaves.save_places(g) if not winfs.is_under(p.path, g.path)]
    info = {
        "format": FORMAT, "version": INFO_VERSION, "name": name, "engine": g.engine, "platform": g.platform,
        "path": g.path, "exe": os.path.relpath(g.exe, g.path) if g.exe else "",
        "size": sum(want.values()), "files": len(want), "archive": os.path.basename(arc),
        "archived": (old or {}).get("archived") or _now(), "updated": _now(), "level": level,
        "saves_outside": outside,
    }
    write_info(info_path(arc), info)
    remember(arc)

    # 원래 폴더 → 보관함 (되돌리기 가능)
    progress(100, 100, f"원래 폴더를 보관함으로 옮기는 중 · {name}")
    j = open_journal()
    try:
        bid, res = j.move_files("games", f"게임 압축 보관: {name}",
                                [MoveItem(g.path, info["size"], "", f"압축 보관 · 압축본: {arc}")])
    finally:
        j.close()
    out.update(batch=bid, moved=res.ok == 1, failed=[{"path": p, "why": w} for p, w in res.failed],
               size=info["size"], files=info["files"], archive_size=os.path.getsize(winfs.long_path(arc)))
    return out


def send_to_bin(batch: str, open_journal: Callable, check: Callable | None = None) -> dict:
    """1.5.1: 압축 보관이 끝난 원래 폴더(보관함에 있음)를 바로 휴지통으로. 못 보내면 보관함에 그대로 두고 까닭을 돌려준다.
    {"binned": 보냈는지, "bin_why": 못 보낸 까닭}. 윈도우에서는 부르는 쪽이 COM 을 켜 둔다."""
    from bangju.core import recycle

    recycle.clear_cache()
    check = check or recycle.can_recycle
    j = open_journal()
    try:
        r = j.recycle_moves(j.moves(batch), only=lambda m: check(m.dst, m.size))
    finally:
        j.close()
    if r.ok and not r.failed:
        return {"binned": True, "bin_why": ""}
    why = (r.failed or r.notes or [("", "휴지통으로 보내지 못했어요")])[0][1]
    return {"binned": False, "bin_why": why}


# ---------------------------------------------------------------- 풀기
def unpack(
    arc: str,
    *,
    target: str | None = None,
    progress: Progress = lambda d, t, s: None,
    cancel: Callable[[], bool] = lambda: False,
) -> dict:
    """압축본을 원래 위치(target 이 있으면 거기)에 푼다. 임시 폴더에 풀고 목록이 맞으면 이름을 바꾼다."""
    seven()
    info = read_info(info_path(arc))
    if not info or not os.path.isfile(winfs.long_path(arc)):
        raise Refused("not_game", "압축본이나 정보 파일을 찾을 수 없어요.")
    dest = target or info.get("path", "")
    if not dest:
        raise Refused("bad_args", "어디에 풀지 모르겠어요.")
    if os.path.exists(winfs.long_path(dest)):
        raise Refused("exists", f"압축을 풀 위치에 같은 이름의 폴더가 이미 있어요:\n{dest}\n"
                                "덮어쓰지 않아요. 다른 이름으로 풀거나 그 폴더를 먼저 정리해 주세요.")
    parent = os.path.dirname(dest.rstrip("\\/"))
    os.makedirs(winfs.long_path(parent), exist_ok=True)
    need = int(info.get("size", 0))
    if _free(parent) >= 0 and _free(parent) < need + 64 * 1024 * 1024:
        raise Refused("no_space", f"풀 자리의 남은 공간이 모자라요 (풀면 {_mb(need)} · 남은 공간 {_mb(_free(parent))}).")
    name = info.get("name", "")
    tmp = os.path.join(parent, TMP_PREFIX + uuid.uuid4().hex[:8])
    text = f"푸는 중 · {name}"
    progress(0, 100, text)
    try:
        rc, log = run7(["x", "-y", f"-o{tmp}", "--", arc], progress=lambda p: progress(p, 100, text), cancel=cancel)
        if rc not in (0, 1):
            raise Refused("failed", "풀지 못했어요 (7-Zip 오류).\n" + _last_lines(log))
        want = archive_listing(arc)
        got = folder_listing(tmp)
        diff = differences(want, got)
        if diff:
            raise Refused("failed", "풀린 파일이 압축본과 달라요.\n" + "\n".join(diff[:8]))
        jsonfile.swap(winfs.long_path(tmp), winfs.long_path(dest))
    except BaseException:
        _remove_tree_quiet(tmp)  # 풀다 만 임시 폴더 (방주가 만든 것)
        raise
    if winfs.norm(dest) != winfs.norm(info.get("path", "")):
        # 다른 자리에 풀었다: 이제 이 압축본은 거기 있는 게임 것 (다시 보관하면 바뀐 것만 넣는다)
        info["path"] = dest
        try:
            write_info(info_path(arc), info)
        except OSError:
            pass
    exe = os.path.join(dest, info["exe"]) if info.get("exe") else ""
    return {"name": name, "path": dest, "exe": exe, "archive": arc, "size": need}


# ---------------------------------------------------------------- 도우미
def other_folder_name(path: str) -> str:
    """같은 이름 폴더가 있을 때 풀 자리: '이름 (2)', '이름 (3)' … (폴더라 확장자를 나누지 않는다)."""
    base = path.rstrip("\\/")
    i = 2
    while os.path.lexists(winfs.long_path(f"{base} ({i})")):
        i += 1
    return f"{base} ({i})"


def _mb(n: int) -> str:
    from bangju.core import fmt

    return fmt.size(n) if n >= 0 else "알 수 없음"


def _last_lines(text: str, n: int = 4) -> str:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not _PCT.fullmatch(ln.strip())]
    return "\n".join(lines[-n:])


def _remove_quiet(path: str) -> None:
    winfs.remove_made(path)


def _remove_tree_quiet(path: str) -> None:
    if os.path.basename(path).startswith(TMP_PREFIX):  # 방주가 만든 임시 폴더만
        shutil.rmtree(winfs.long_path(path), ignore_errors=True)


def clean_leftovers(parents: list[str]) -> int:
    """앞서 풀다 꺼진 임시 폴더(.bangju-풀기-…) 정리 — 방주가 만든 것만, 하루 넘은 것."""
    n = 0
    for parent in parents:
        try:
            names = os.listdir(winfs.long_path(parent))
        except OSError:
            continue
        for name in names:
            p = os.path.join(parent, name)
            if name.startswith(TMP_PREFIX) and os.path.isdir(p):
                try:
                    if time.time() - os.path.getmtime(p) > 86400:
                        _remove_tree_quiet(p)
                        n += 1
                except OSError:
                    continue
    return n
