"""[용량 보기]에서 고른 폴더·파일을 보관함으로 옮겨도 되는지 보고 옮기기 (1.11.0).

방주 창 [용량 보기]와 모아의 용량 보기가 같은 이 함수를 쓴다. 영구 삭제는 하지 않는다 ([기록]에서 되돌린다).
용량 보기는 드라이브를 통째로 보여 줘서 윈도우·프로그램 폴더까지 목록에 나온다 → 옮기면 안 되는 것은 여기서 막는다.

등급: block(못 옮김) · danger(위험 — 따로 골라야만 옮김) · caution(주의) · ok
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Callable, Iterable

from bangju.core import appdirs, filetypes, programs, usage, winfs
from bangju.core.journal import Journal, MoveItem, OpResult

RECENT_DAYS = 7
RANK = {"ok": 0, "caution": 1, "danger": 2, "block": 3}
# 드라이브 맨 위에 있는 윈도우 것들 ('$'로 시작하는 것은 모두)
ROOT_NAMES = {"system volume information", "recovery", "boot", "efi", "bootmgr", "bootnxt", "pagefile.sys", "hiberfil.sys",
              "swapfile.sys", "dumpstack.log.tmp", "config.msi", "msocache", "perflogs", "documents and settings",
              "windowsapps", "wpsystem", "windows.old", "windows", "program files", "program files (x86)", "programdata",
              "users"}
HOME_NAMES = ("Documents", "Desktop", "Downloads", "Pictures", "Music", "Videos", "AppData", "Saved Games", "Favorites",
              "Links", "Contacts", "Searches", "3D Objects", "OneDrive")


@dataclass
class Found:
    """용량 계산 결과가 아닌 것 — [파일 찾기]에서 고른 파일·폴더 (1.12.0). 크기는 measure()가 잰 것."""
    path: str
    is_dir: bool
    size: int = 0
    files: int = 0
    mtime: float = 0.0
    engine: str | None = None  # 게임 폴더면 'game'
    partial: bool = False  # 폴더가 커서 다 세지 못함 (이 크기보다 크다)


@dataclass
class Verdict:
    path: str
    is_dir: bool
    size: int
    files: int
    level: str = "ok"
    reasons: list[str] = field(default_factory=list)
    partial: bool = False

    def add(self, level: str, why: str) -> None:
        if RANK[level] > RANK[self.level]:
            self.level = level
        if why not in self.reasons:
            self.reasons.append(why)


def _shell_folders() -> list[str]:
    """윈도우가 정해 둔 내 문서·바탕화면·다운로드 자리 (다른 드라이브로 옮겨 뒀어도 알게)."""
    if os.name != "nt":
        return []
    import winreg

    out = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            for i in range(winreg.QueryInfoKey(k)[1]):
                _n, v, t = winreg.EnumValue(k, i)
                if t in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) and v:
                    p = os.path.expandvars(v)
                    if os.path.isabs(p) and "%" not in p:
                        out.append(p)
    except OSError:
        pass
    return out


class Judge:
    """한 번 물을 때마다 새로 만든다 (켜져 있는 프로그램·설치 목록을 한 번만 읽으려고)."""

    def __init__(self, db: usage.UsageDB | None, *, quarantine_name: str, protected: Iterable[str] = (),
                 installed: Iterable[programs.Program] = (), running: Iterable[str] = (), kb=None,
                 now: float | None = None, games: Iterable[str] = (), orphans: bool = False):
        """db 가 없으면(파일 찾기) 게임 폴더는 games 로 알려 준다.
        orphans: [남은 폴더]에서 고른 것 — Program Files 안도 옮길 수 있다 (Program Files 자체는 여전히 막음, 1.17.0)."""
        self.db = db
        self.root = db.root().path if db is not None else ""
        self.q = quarantine_name.lower()
        self.protected = [p for p in protected if p]
        self.running = [r for r in running if r]
        self.kb = kb
        self.now = now or time.time()
        e = programs.Env.current()
        users = os.path.dirname(e.home)
        ms = "Microsoft"
        # 그 안까지 모두 못 옮기는 곳
        self.whole = [(e.windir, "윈도우 시스템 폴더예요.")]
        if not orphans:
            self.whole += [(p, "설치한 프로그램이 있는 폴더예요. [프로그램 지우기]에서 지워 주세요.") for p in e.program_files]
        self.whole += [(p, "윈도우가 쓰는 폴더예요.") for p in (
            os.path.join(e.program_data, ms), os.path.join(e.program_data, "Package Cache"),
            os.path.join(e.local_appdata, ms, "Windows"), os.path.join(e.appdata, ms, "Windows"), *e.start_menus) if p]
        # 그 폴더 자체(와 그 위)는 못 옮기지만, 안에 든 것은 볼 수 있는 곳
        base = [e.home, users, os.path.join(users, "Public"), e.appdata, e.local_appdata, e.local_low, e.program_data,
                e.documents, os.path.join(e.local_appdata, "Packages"), os.path.join(e.local_appdata, ms),
                os.path.join(e.appdata, ms), *e.desktops, *(os.path.join(e.home, n) for n in HOME_NAMES),
                *(os.environ.get(n, "") for n in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")),
                *(e.program_files if orphans else ()), *_shell_folders()]
        self.base = [b for b in {winfs.norm(b): b for b in base if b}.values() if not self._drive(b)]
        self.users = winfs.norm(users) if not self._drive(users) else ""
        self.games = [r[0] for r in db.conn.execute("SELECT path FROM dirs WHERE engine IS NOT NULL")] \
            if db is not None else [g for g in games if g]
        self.installed = []
        for p in installed:
            d = "" if p.hidden else programs.install_dir_listed(p)
            if d and not self._drive(d) and winfs.norm(d) not in {winfs.norm(b) for b in self.base}:
                self.installed.append((d, p.name))

    @staticmethod
    def _drive(path: str) -> bool:
        return os.path.dirname(path) == path

    def verdict(self, x: usage.DirInfo | usage.FileInfo | Found) -> Verdict:
        is_dir = x.is_dir if isinstance(x, Found) else isinstance(x, usage.DirInfo)
        v = Verdict(x.path, is_dir, x.size, x.files if is_dir else 1, partial=getattr(x, "partial", False))
        why = self._block(x.path, is_dir)
        if why:
            v.level, v.reasons = "block", [why]
            return v
        self._risks(v, x)
        return v

    # ---------- 못 옮기는 것 ----------
    def block(self, path: str, is_dir: bool = True) -> str:
        """못 옮기는 이유 ("" = 옮겨도 됨). 1.21.0: 하위 폴더 풀기도 같은 판단을 쓴다."""
        return self._block(path, is_dir)

    def _block(self, path: str, is_dir: bool) -> str:
        key = winfs.norm(path)
        name = os.path.basename(path).lower()
        parent = os.path.dirname(path)
        if self._drive(path):
            return "드라이브는 옮길 수 없어요."
        if self.root and key == winfs.norm(self.root):
            return "지금 보고 있는 맨 위 폴더예요. 그 안의 것을 골라 주세요."
        if self.q in [p.lower() for p in path.replace("\\", "/").split("/")]:
            return "이미 보관함에 있는 것이에요. [기록]에서 휴지통으로 보내거나 되돌릴 수 있어요."
        if self._drive(parent) and (name in ROOT_NAMES or name.startswith("$")):
            if name in ("windows.old", "$windows.~bt", "$windows.~ws"):
                return "윈도우 업데이트가 남긴 것이에요. 윈도우 설정 → 시스템 → 저장소 → 임시 파일에서 지워 주세요."
            return "윈도우가 쓰는 폴더예요." if is_dir else "윈도우가 쓰는 파일이에요."
        for d, why in self.whole:
            if d and winfs.is_under(path, d):
                return why
        if appdirs.is_self(path):
            return "방주가 쓰는 폴더예요."
        if winfs.under_any(path, self.protected):
            return "설정에서 '손대지 않음'으로 정한 폴더예요."
        parts = key.replace("\\", "/").split("/")
        if "steamapps" in parts:
            return "Steam이 관리하는 폴더예요. Steam에서 제거해야 기록이 맞아요."
        if key in {winfs.norm(b) for b in self.base} or (self.users and winfs.norm(parent) == self.users):
            return "윈도우가 정해 둔 기본 폴더예요 (문서·다운로드·AppData 등). 그 안의 것을 골라 주세요."
        if not is_dir and name.startswith("ntuser."):
            return "윈도우가 쓰는 파일이에요."
        if is_dir:
            inside = [d for d, _w in self.whole if d] + self.base + appdirs.self_folders()
            hit = next((d for d in inside if winfs.is_under(d, path)), None)
            if hit:
                return f"안에 윈도우나 방주가 쓰는 폴더가 들어 있어요 ({hit})."
            hit = next((d for d in self.protected if winfs.is_under(d, path)), None)
            if hit:
                return f"안에 '손대지 않음'으로 정한 폴더가 들어 있어요 ({hit})."
            if os.path.isdir(os.path.join(path, "steamapps")):
                return "Steam 게임이 들어 있는 폴더예요. Steam에서 제거해야 기록이 맞아요."
        try:
            st = os.lstat(winfs.long_path(path))
        except OSError:
            return "지금은 없어요 (그 사이 옮기거나 지웠어요)."
        if os.path.islink(path) or getattr(os.path, "isjunction", lambda _p: False)(path):
            return "다른 곳을 가리키는 바로가기 폴더예요."
        if os.path.isdir(path) != is_dir:
            return "계산한 뒤에 바뀌었어요. [다시 계산]을 눌러 주세요."
        if winfs.is_system(st) and self._drive(parent):
            return "윈도우가 쓰는 폴더예요." if is_dir else "윈도우가 쓰는 파일이에요."
        run = sorted({os.path.basename(r) for r in self.running if winfs.is_under(r, path)})
        if run:
            return f"지금 켜져 있는 프로그램이 들어 있어요 ({', '.join(run[:3])}). 끈 뒤에 다시 해 주세요."
        return ""

    # ---------- 옮길 수는 있지만 알려 줄 것 ----------
    def _risks(self, v: Verdict, x) -> None:
        path = x.path
        for d, name in self.installed:
            if winfs.is_under(path, d) or (v.is_dir and winfs.is_under(d, path)):
                v.add("danger", f"'{name}'이(가) 깔려 있는 폴더예요. [프로그램 지우기]로 지우는 게 좋아요.")
                break
        mine = winfs.norm(path)
        above = next((g for g in self.games if winfs.norm(g) != mine and winfs.is_under(path, g)), None)
        if above:
            v.add("danger", f"게임 '{os.path.basename(above)}' 폴더 안에 있어요. 옮기면 게임이 안 켜질 수 있어요.")
        elif v.is_dir:
            if getattr(x, "engine", None):
                v.add("caution", "게임 폴더예요. [게임 관리]에서 지우면 세이브를 먼저 백업해 줘요.")
            else:
                n = sum(1 for g in self.games if winfs.is_under(g, path))
                if n:
                    v.add("caution", f"안에 게임 폴더가 {n:,}개 있어요.")
        if not v.is_dir and filetypes.is_save_file(path):
            v.add("danger", "게임 세이브 파일로 보여요.")
        if isinstance(x, Found) and not v.is_dir and filetypes.kind_of(path) == "program":
            v.add("caution", "프로그램 파일이에요. 설치 파일이 아니라 쓰는 프로그램의 것이면 그 프로그램이 안 켜질 수 있어요.")
        if self.kb is not None:
            for p in self.kb.match(os.path.join(path, "x") if v.is_dir else path):
                if p.risk in ("danger", "caution"):
                    v.add(p.risk, f"{p.title}: {p.desc}")
        if v.is_dir and not above and not getattr(x, "engine", None):
            what = appdirs.classify_dir(path)
            if what == "개발·코드 폴더":
                v.add("caution", "개발·코드 폴더예요.")
            elif what == "프로그램 폴더":
                v.add("caution", "프로그램이 든 폴더예요. 쓰는 프로그램이면 안 켜질 수 있어요.")
        if x.mtime and self.now - x.mtime < RECENT_DAYS * 86400:
            v.add("caution", f"최근 {RECENT_DAYS}일 안에 바뀐 파일이 있어요." if v.is_dir
                  else f"최근 {RECENT_DAYS}일 안에 바뀐 파일이에요.")


def running_exes() -> list[str]:
    """켜져 있는 프로그램의 실행 파일 경로."""
    try:
        import psutil
    except ImportError:
        return []
    out = []
    for p in psutil.process_iter(["exe"]):
        try:
            out.append(p.info.get("exe") or "")
        except Exception:  # noqa: BLE001 - 그 사이 끝난 것
            continue
    return [x for x in set(out) if x]


def outermost(paths: Iterable[str]) -> list[str]:
    """폴더와 그 안의 것을 같이 골랐으면 바깥 것만 (줄이 수천 개여도 빠르게: 위 폴더들이 있는지만 본다)."""
    keys: dict[str, str] = {}
    for p in paths:
        keys.setdefault(winfs.norm(p), p)
    out = []
    for k, p in keys.items():
        up = os.path.dirname(k)
        while up not in keys and os.path.dirname(up) != up:
            up = os.path.dirname(up)
        if up not in keys or up == k:
            out.append(p)
    return out


def pick(db: usage.UsageDB, paths: Iterable[str]) -> tuple[list, list[str]]:
    """계산 결과에 있는 것만 (폴더 안의 것까지 같이 골랐으면 바깥 것 하나로). → (항목, 결과에 없는 경로)"""
    out, missing = [], []
    for p in outermost(paths):
        x = db.find(p)
        if x is None:
            missing.append(p)
        else:
            out.append(x)
    return out, missing


def move(db: usage.UsageDB | None, verdicts: list[Verdict], journal: Journal,
         progress: Callable[[int, int], None] | None = None,
         cancel: Callable[[], bool] = lambda: False, *, kind: str = "usage", title: str = "용량 정리",
         why: str = "용량 보기에서 고름") -> tuple[str, OpResult, list[str]]:
    """보관함으로 옮기고, 저장해 둔 계산 결과(db)에서도 뺀다. → (작업 번호, 결과, 옮긴 경로)"""
    first = os.path.basename(verdicts[0].path) or verdicts[0].path
    head = f"{title}: {first}" + (f" 외 {len(verdicts) - 1:,}개" if len(verdicts) > 1 else "")
    items = [MoveItem(v.path, v.size, "", why) for v in verdicts]
    batch, res = journal.move_files(kind, head, items, progress, cancel)
    bad = {p for p, _w in res.failed}
    moved = [v.path for v in verdicts if v.path not in bad and not os.path.lexists(winfs.long_path(v.path))]
    if db is not None:
        db.remove(moved)
    return batch, res, moved


# ---------- [파일 찾기]에서 고른 것 (1.12.0) ----------
MEASURE_SECONDS = 4.0  # 폴더 크기를 재는 데 쓰는 시간 (고른 것 모두 합쳐서). 넘으면 '이상'으로


def measure(paths: Iterable[str], games: Iterable[str] = (), seconds: float = MEASURE_SECONDS) -> list[Found]:
    """지금 디스크에 있는 대로 크기·개수·가장 최근에 바뀐 때를 잰다 (읽기만). 없는 것도 넣는다 — 판단은 Judge 가."""
    end = time.monotonic() + seconds
    known = {winfs.norm(g) for g in games if g}
    out = []
    for p in outermost(paths):
        lp = winfs.long_path(p)
        try:
            st = os.lstat(lp)
        except OSError:
            out.append(Found(p, False))
            continue
        if not os.path.isdir(lp) or os.path.islink(lp) or getattr(os.path, "isjunction", lambda _p: False)(lp):
            out.append(Found(p, os.path.isdir(lp), 0 if os.path.isdir(lp) else st.st_size, 1, st.st_mtime))
            continue
        x = Found(p, True, engine="game" if winfs.norm(p) in known else None)
        todo = [lp]
        while todo:
            if time.monotonic() > end:
                x.partial = True
                break
            try:
                with os.scandir(todo.pop()) as it:
                    for e in it:
                        try:
                            if e.is_symlink() or getattr(e, "is_junction", lambda: False)():
                                continue
                            if e.is_dir(follow_symlinks=False):
                                todo.append(e.path)
                                continue
                            s = e.stat(follow_symlinks=False)
                        except OSError:
                            continue
                        x.size += s.st_size
                        x.files += 1
                        x.mtime = max(x.mtime, s.st_mtime)
            except OSError:
                continue
        x.mtime = x.mtime or st.st_mtime
        out.append(x)
    return out
