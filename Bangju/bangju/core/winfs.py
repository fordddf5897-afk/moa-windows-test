"""윈도우 파일 시스템 관련 도우미.

윈도우가 아닌 곳에서도 돌아가도록(테스트용) 같은 함수가 무난한 값을 돌려준다.
"""

from __future__ import annotations

import os
import stat as stat_mod
import time
from pathlib import Path

IS_WIN = os.name == "nt"

FILE_ATTRIBUTE_HIDDEN = 0x2
FILE_ATTRIBUTE_SYSTEM = 0x4
FILE_ATTRIBUTE_OFFLINE = 0x1000
FILE_ATTRIBUTE_RECALL_ON_OPEN = 0x40000
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS = 0x400000

_CLOUD_ONLY = FILE_ATTRIBUTE_OFFLINE | FILE_ATTRIBUTE_RECALL_ON_OPEN | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS


def attrs(st: os.stat_result) -> int:
    return getattr(st, "st_file_attributes", 0) or 0


def is_cloud_only(st: os.stat_result) -> bool:
    """OneDrive '온라인 전용' 파일. 읽는 순간 다운로드가 시작되므로 건너뛴다."""
    return bool(attrs(st) & _CLOUD_ONLY)


def is_system(st: os.stat_result) -> bool:
    return bool(attrs(st) & FILE_ATTRIBUTE_SYSTEM)


def creation_time(st: os.stat_result) -> float:
    birth = getattr(st, "st_birthtime", None)
    if birth:
        return birth
    return st.st_ctime if IS_WIN else st.st_mtime


def norm(path: str | os.PathLike) -> str:
    """비교용 경로: 절대 경로 + (윈도우에서는) 대소문자 무시."""
    return os.path.normcase(os.path.abspath(os.fspath(path)))


def is_under(path: str, folder: str) -> bool:
    p, f = norm(path), norm(folder)
    if p == f:
        return True
    if not f.endswith(os.sep):
        f += os.sep
    return p.startswith(f)


def under_any(path: str, folders: list[str]) -> bool:
    return any(is_under(path, f) for f in folders if f)


def drive_root(path: str) -> str:
    """파일이 있는 드라이브의 루트. 윈도우는 'D:\\', 그 외에는 마운트 지점."""
    p = Path(os.path.abspath(path))
    if IS_WIN:
        return p.anchor or str(p)
    cur = p if p.is_dir() else p.parent
    while not os.path.ismount(cur) and cur != cur.parent:
        cur = cur.parent
    return str(cur)


def long_path(path: str) -> str:
    """윈도우에서 260자 넘는 경로도 열 수 있게 \\\\?\\ 접두어를 붙인다."""
    if not IS_WIN:
        return path
    p = os.path.abspath(path)
    if len(p) < 240 or p.startswith("\\\\?\\"):
        return p
    if p.startswith("\\\\"):
        return "\\\\?\\UNC\\" + p[2:]
    return "\\\\?\\" + p


def unique_path(path: str) -> str:
    """같은 이름이 있으면 덮어쓰지 않고 '이름 (1).확장자'로 바꾼다."""
    if not os.path.lexists(long_path(path)):
        return path
    base, ext = os.path.splitext(path)
    i = 1
    while True:
        cand = f"{base} ({i}){ext}"
        if not os.path.lexists(long_path(cand)):
            return cand
        i += 1


def is_link_or_junction(entry: os.DirEntry) -> bool:
    if entry.is_symlink():
        return True
    is_junction = getattr(entry, "is_junction", None)
    try:
        return bool(is_junction()) if is_junction else False
    except OSError:
        return False


def is_regular(st: os.stat_result) -> bool:
    return stat_mod.S_ISREG(st.st_mode)


# 폴더가 '비었다'고 볼 때 무시하는 파일 (윈도우·맥이 저절로 만드는 것)
JUNK_NAMES = {"desktop.ini", "thumbs.db", "ehthumbs.db", "ehthumbs_vista.db", ".ds_store"}


def unchanged(path: str, size: int, mtime: float) -> bool | None:
    """1.20.0: 찾을 때와 그대로인지 (옮기기 직전에 한 번 더 볼 때). None = 이제 없다."""
    try:
        st = os.stat(long_path(path))
    except OSError:
        return None
    return st.st_size == size and abs(st.st_mtime - mtime) < 2.1  # FAT·exFAT 은 2초 단위


def is_effectively_empty(path: str) -> bool:
    """안에 파일이 하나도 없는지 (빈 하위 폴더와 desktop.ini·Thumbs.db만 있으면 빈 것으로 본다).

    바로가기 폴더(정션·심볼릭 링크)가 들어 있으면 비지 않은 것으로 본다 (따라가지 않고 조심한다).
    """
    stack = [path]
    while stack:
        d = stack.pop()
        try:
            with os.scandir(long_path(d)) as it:
                for e in it:
                    if is_link_or_junction(e):
                        return False
                    if e.is_dir(follow_symlinks=False):
                        stack.append(os.path.join(d, e.name))
                    elif e.name.lower() not in JUNK_NAMES:
                        return False
        except OSError:
            return False
    return True


_BAD_NAME_CHARS = set('<>"/\\|?*')


def safe_component(name: str, max_len: int = 80) -> str:
    """윈도우 폴더·파일 이름 하나로 쓸 수 있게 다듬는다.

    ':'는 윈도우에서 '대체 데이터 스트림' 표시라서 이름에 들어가면 '디렉터리 이름이 올바르지 않습니다'로
    옮기기가 실패한다(0.8.0~0.8.3의 '폴더 지우기: …', '게임 지우기: …' 작업). ':'는 ' -'로, 그 밖의
    못 쓰는 글자는 '_'로 바꾸고, 끝의 점·빈칸을 없애고, 너무 길면 자른다.
    """
    out = []
    for ch in name:
        if ch == ":":
            out.append(" -")
        elif ch in _BAD_NAME_CHARS or ord(ch) < 32:
            out.append("_")
        else:
            out.append(ch)
    s = " ".join("".join(out).split())  # 빈칸이 겹치지 않게
    s = s[:max_len].rstrip(" .")
    return s or "_"


def remove_made(path: str, tries: int = 8, wait: float = 0.25) -> bool:
    """방주가 방금 만든 파일(만들다 만 것)을 지운다. 1.6.0: 윈도우에서는 만들던 프로그램을 멈춘 바로 뒤에
    백신·색인이 그 파일을 잠깐 잡고 있어서 한 번에 안 지워질 때가 있다 → 조금씩 쉬며 다시 해 본다."""
    p = long_path(path)
    for i in range(tries):
        try:
            os.remove(p)
            return True
        except FileNotFoundError:
            return True
        except OSError:
            if i + 1 < tries:
                time.sleep(wait)
    return False


def can_delete(path: str) -> bool | None:
    """이 파일·폴더를 옮기거나 지울 권한이 지금 있는지 (1.9.0). 열어만 보고 바꾸지 않는다. None = 알 수 없음.

    윈도우: 지우기 권한(DELETE)으로 열리는지 물어본다 — Program Files 처럼 관리자만 되는 곳을 미리 알려 주려고."""
    if os.name != "nt":
        return os.access(os.path.dirname(path.rstrip("/")) or "/", os.W_OK)
    import ctypes
    from ctypes import wintypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                              wintypes.DWORD, wintypes.HANDLE]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    # DELETE 권한 · 같이 쓰기 허락(읽기·쓰기·지우기) · 있는 것만 · 폴더도(BACKUP_SEMANTICS), 링크는 링크 자체를
    h = k.CreateFileW(long_path(path), 0x00010000, 0x7, None, 3, 0x02000000 | 0x00200000, None)
    if h and h != wintypes.HANDLE(-1).value:
        k.CloseHandle(h)
        return True
    err = ctypes.get_last_error()
    return False if err == 5 else None  # 5 = 권한 없음 (다른 까닭 — 쓰는 중 등 — 은 해 봐야 안다)
