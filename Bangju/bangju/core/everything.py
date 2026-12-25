"""Everything(voidtools)에 파일 이름 검색을 물어본다.

- Everything이 켜져 있으면 그 색인을 써서 드라이브 전체를 바로 찾는다. Everything의 창 메시지 IPC
  (WM_COPYDATA, EVERYTHING_IPC_COPYDATA_QUERY2W = 18)를 ctypes로 직접 쓴다 — DLL·설치 파일이 따로 필요 없다.
- 1.4: 창 클래스 'EVERYTHING_TASKBAR_NOTIFICATION', 1.5 알파: 'EVERYTHING_TASKBAR_NOTIFICATION_(1.5a)'.
- 답은 우리 쪽 숨은 창(메시지 전용)으로 WM_COPYDATA로 온다. 부르는 스레드에서 메시지를 직접 돌리며 기다린다
  (작업 스레드에서 불러도 된다). Everything이 관리자 권한으로 돌아도 답을 받게 ChangeWindowMessageFilterEx.
- 검색어는 Everything 문법 그대로 (예: '*.mp4 size:>1gb', 'dm:thisweek', 'ext:jpg;png').

데이터 형식 (모두 리틀 엔디언 DWORD):
  QUERY2: reply_hwnd, reply_copydata_message, search_flags, offset, max_results, request_flags, sort_type, 검색어(UTF-16, NUL)
  LIST2 : totitems, numitems, offset, request_flags, sort_type, 그 뒤 ITEM2(flags, data_offset) × numitems
  항목 데이터(data_offset, 목록 시작 기준): 요청 플래그 비트 순서대로 —
          이름·경로·전체 경로·확장자 = DWORD 길이 + UTF-16 글자 + NUL, 크기 = 8바이트, 날짜 = FILETIME 8바이트
"""

from __future__ import annotations

import os
import subprocess
import struct
import threading
import time
from dataclasses import dataclass, field

from bangju.core import filetypes

WND_CLASSES = ["EVERYTHING_TASKBAR_NOTIFICATION", "EVERYTHING_TASKBAR_NOTIFICATION_(1.5a)"]
COPYDATA_QUERY2W = 18
WM_COPYDATA = 0x004A
WM_USER = 0x0400

MATCH_CASE = 0x1
MATCH_WHOLE_WORD = 0x2
MATCH_PATH = 0x4
REGEX = 0x8

REQ_NAME = 0x1
REQ_PATH = 0x2
REQ_FULL_PATH = 0x4
REQ_EXTENSION = 0x8
REQ_SIZE = 0x10
REQ_DATE_CREATED = 0x20
REQ_DATE_MODIFIED = 0x40
REQ_DATE_ACCESSED = 0x80
REQ_ATTRIBUTES = 0x100  # 1.1.10: 용량 보기 (바로가기 폴더·OneDrive 온라인 전용 가려내기)

SORT_NAME_ASC = 1
SORT_PATH_ASC = 3
SORT_SIZE_DESC = 6
SORT_DATE_MODIFIED_DESC = 14
SORTS = {"name": 1, "path": 3, "size": 5, "mtime": 13}  # 1.12.0: 작은 것부터 (거꾸로는 +1)

ITEM_FOLDER = 0x1
ITEM_DRIVE = 0x2

_REQUEST = REQ_NAME | REQ_PATH | REQ_SIZE | REQ_DATE_MODIFIED


class EverythingError(Exception):
    pass


@dataclass
class Hit:
    name: str
    folder: str
    size: int | None  # 폴더는 모를 수 있음
    mtime: float | None
    is_folder: bool
    attrs: int | None = None  # REQ_ATTRIBUTES를 물었을 때만

    @property
    def path(self) -> str:
        return os.path.join(self.folder, self.name) if self.folder else self.name


@dataclass
class Answer:
    total: int = 0
    hits: list[Hit] = field(default_factory=list)
    seconds: float = 0.0


def _filetime(v: int) -> float | None:
    if not v or v == 0xFFFFFFFFFFFFFFFF:
        return None
    return v / 10_000_000 - 11_644_473_600


def build_query(reply_hwnd: int, reply_id: int, search: str, flags: int = 0, offset: int = 0,
                max_results: int = 1000, request: int = _REQUEST, sort: int = SORT_NAME_ASC) -> bytes:
    head = struct.pack("<7I", reply_hwnd & 0xFFFFFFFF, reply_id, flags, offset, max_results, request, sort)
    return head + search.encode("utf-16-le") + b"\x00\x00"


def parse_list2(data: bytes) -> tuple[int, list[Hit]]:
    """LIST2 답을 읽는다. (전체 개수, 받은 항목)."""
    if len(data) < 20:
        raise EverythingError("Everything 답이 너무 짧아요")
    total, num, _offset, req, _sort = struct.unpack_from("<5I", data, 0)
    hits: list[Hit] = []
    for i in range(num):
        flags, p = struct.unpack_from("<2I", data, 20 + i * 8)
        vals: dict[int, object] = {}
        for bit in (REQ_NAME, REQ_PATH, REQ_FULL_PATH, REQ_EXTENSION):
            if req & bit:
                (n,) = struct.unpack_from("<I", data, p)
                p += 4
                vals[bit] = data[p:p + n * 2].decode("utf-16-le", "replace")
                p += (n + 1) * 2
        for bit in (REQ_SIZE, REQ_DATE_CREATED, REQ_DATE_MODIFIED, REQ_DATE_ACCESSED):
            if req & bit:
                (v,) = struct.unpack_from("<Q", data, p)
                p += 8
                vals[bit] = v
        if req & REQ_ATTRIBUTES:
            (v,) = struct.unpack_from("<I", data, p)
            p += 4
            vals[REQ_ATTRIBUTES] = v
        size = vals.get(REQ_SIZE)
        size = None if size is None or size == 0xFFFFFFFFFFFFFFFF else int(size)
        mt = vals.get(REQ_DATE_MODIFIED)
        at = vals.get(REQ_ATTRIBUTES)
        hits.append(Hit(
            name=str(vals.get(REQ_NAME, "")), folder=str(vals.get(REQ_PATH, "")),
            size=size, mtime=_filetime(int(mt)) if mt is not None else None,
            is_folder=bool(flags & (ITEM_FOLDER | ITEM_DRIVE)),
            attrs=None if at is None or at == 0xFFFFFFFF else int(at),
        ))
    return total, hits


# ---------- 윈도우 쪽 ----------
_wnd_class_atom = None
_wndproc_ref = None
_hinstance = None
_replies: dict[int, bytes] = {}
_next_id = [0x4241_0000]  # 'BA' + 번호


def _user32():
    import ctypes
    from ctypes import wintypes

    u = ctypes.WinDLL("user32", use_last_error=True)
    LRESULT = ctypes.c_ssize_t
    u.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    u.FindWindowW.restype = wintypes.HWND
    u.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u.SendMessageW.restype = LRESULT
    u.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u.DefWindowProcW.restype = LRESULT
    u.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                  ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                  wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    u.CreateWindowExW.restype = wintypes.HWND
    u.DestroyWindow.argtypes = [wintypes.HWND]
    u.PeekMessageW.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
    u.TranslateMessage.argtypes = [ctypes.c_void_p]
    u.DispatchMessageW.argtypes = [ctypes.c_void_p]
    u.DispatchMessageW.restype = LRESULT
    u.MsgWaitForMultipleObjects.argtypes = [wintypes.DWORD, ctypes.c_void_p, wintypes.BOOL, wintypes.DWORD,
                                            wintypes.DWORD]
    return u


def find_window() -> int | None:
    if os.name != "nt":
        return None
    u = _user32()
    for cls in WND_CLASSES:
        h = u.FindWindowW(cls, None)
        if h:
            return h
    return None


def is_running() -> bool:
    return bool(find_window())


def version() -> str:
    """'1.4.1.1024' 같은 버전. 모르면 ''."""
    h = find_window()
    if not h:
        return ""
    u = _user32()
    try:
        parts = [int(u.SendMessageW(h, WM_USER, i, 0)) for i in range(4)]  # major, minor, revision, build
    except OSError:
        return ""
    return ".".join(str(p) for p in parts) if parts[0] else ""


# WM_USER 명령 번호 (Everything SDK의 Everything_Exit·IsDBLoaded·IsAdmin과 같은 값)
IPC_EXIT = 4
IPC_IS_DB_LOADED = 401
IPC_IS_ADMIN = 403


def _ipc(cmd: int, lparam: int = 0, timeout_ms: int = 2000) -> int | None:
    """Everything 창에 WM_USER 명령. 답 값, 못 보냈으면 None. 응답 없는 창에 막히지 않게 시간 제한."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    h = find_window()
    if not h:
        return None
    u = ctypes.WinDLL("user32", use_last_error=True)
    u.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
                                      wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
    u.SendMessageTimeoutW.restype = ctypes.c_ssize_t
    out = ctypes.c_size_t(0)
    ok = u.SendMessageTimeoutW(h, WM_USER, cmd, lparam, 0x0002, timeout_ms, ctypes.byref(out))  # SMTO_ABORTIFHUNG
    return int(out.value) if ok else None


def is_admin() -> bool | None:
    """Everything이 관리자 권한으로 돌고 있는지. 모르면 None."""
    v = _ipc(IPC_IS_ADMIN)
    return None if v is None else bool(v)


def is_db_loaded() -> bool | None:
    v = _ipc(IPC_IS_DB_LOADED)
    return None if v is None else bool(v)


SERVICE_NAMES = ("Everything", "Everything (1.5a)")


def service_state() -> str:
    """Everything 서비스: 'running' | 'stopped' | 'none' | '' (윈도우가 아니거나 모름). 읽기만 한다."""
    if os.name != "nt":
        return ""
    import ctypes
    from ctypes import wintypes

    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    adv.OpenSCManagerW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
    adv.OpenSCManagerW.restype = wintypes.HANDLE
    adv.OpenServiceW.argtypes = [wintypes.HANDLE, wintypes.LPCWSTR, wintypes.DWORD]
    adv.OpenServiceW.restype = wintypes.HANDLE
    adv.CloseServiceHandle.argtypes = [wintypes.HANDLE]

    class STATUS(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("state", wintypes.DWORD), ("accepted", wintypes.DWORD),
                    ("exit", wintypes.DWORD), ("svc_exit", wintypes.DWORD), ("checkpoint", wintypes.DWORD),
                    ("wait", wintypes.DWORD)]

    adv.QueryServiceStatus.argtypes = [wintypes.HANDLE, ctypes.POINTER(STATUS)]
    scm = adv.OpenSCManagerW(None, None, 0x0001)  # SC_MANAGER_CONNECT
    if not scm:
        return ""
    try:
        for name in SERVICE_NAMES:
            svc = adv.OpenServiceW(scm, name, 0x0004)  # SERVICE_QUERY_STATUS
            if not svc:
                continue
            try:
                st = STATUS()
                if adv.QueryServiceStatus(svc, ctypes.byref(st)):
                    return "running" if st.state == 4 else "stopped"
                return "stopped"
            finally:
                adv.CloseServiceHandle(svc)
        return "none"
    finally:
        adv.CloseServiceHandle(scm)


def uac_level() -> str:
    """윈도우 '사용자 계정 컨트롤' 단계 (읽기만): always | default | default_nodim | never | off | ''."""
    if os.name != "nt":
        return ""
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System") as k:
            def val(name, default):
                try:
                    return int(winreg.QueryValueEx(k, name)[0])
                except OSError:
                    return default
            lua, cpba, posd = val("EnableLUA", 1), val("ConsentPromptBehaviorAdmin", 5), val("PromptOnSecureDesktop", 1)
    except OSError:
        return ""
    if not lua:
        return "off"
    if cpba == 0:
        return "never"
    if cpba == 2:
        return "always"
    if cpba == 5:
        return "default" if posd else "default_nodim"
    return "custom"


UAC_NAMES = {"always": "항상 알림", "default": "기본값 (앱이 바꾸려 할 때만 알림)",
             "default_nodim": "앱이 바꾸려 할 때만 알림 (화면 어둡게 안 함)", "never": "알리지 않음 (권장하지 않음)",
             "off": "완전히 꺼짐 (권장하지 않음)", "custom": "직접 바꾼 설정", "": "알 수 없음"}


def health() -> dict:
    """설정 창 [Everything 상태 확인]용. 읽기만 한다."""
    running = is_running()
    total = -1
    if running:
        try:
            total = query("", 1, timeout=4).total
        except Exception:  # noqa: BLE001
            total = -1
    return {"exe": find_exe() or "", "running": running, "version": version() if running else "",
            "admin": is_admin() if running else None, "service": service_state(), "uac": uac_level(),
            "total": total}


def advice(h: dict) -> tuple[bool, list[str]]:
    """(문제 없음?, 할 일 목록)."""
    todo = []
    if not h.get("exe"):
        return False, ["Everything이 설치돼 있지 않아요. voidtools.com에서 설치하면 드라이브 전체에서 바로 찾을 수 있어요."]
    if h.get("service") in ("none", "stopped"):
        todo.append("Everything에서 도구(Tools) → 옵션(Options) → 일반(General) → 'Everything 서비스(Everything Service)'를 "
                    "체크하고 [확인]. 서비스가 드라이브 목록을 읽어 주니, Everything은 관리자 권한 없이 돌아도 돼요.")
    if h.get("admin"):
        todo.append("같은 곳에서 '관리자로 실행(Run as administrator)' 체크를 끄고, Everything을 완전히 끈 뒤 다시 켜세요. "
                    "Everything.exe 속성 → 호환성의 '관리자 권한으로 이 프로그램 실행'도 꺼져 있어야 해요.")
    if h.get("uac") in ("never", "off"):
        todo.append("윈도우 '사용자 계정 컨트롤 설정'을 위에서 두 번째 칸(기본값)으로 되돌리세요. '알리지 않음'이면 "
                    "아무 프로그램이나 몰래 관리자 권한을 얻을 수 있어요. 위 두 가지를 먼저 해 두면 되돌려도 "
                    "Everything을 켜고 끌 때 확인 창이 뜨지 않아요.")
    if h.get("running") and h.get("total") == 0:
        todo.append("Everything이 켜져 있지만 드라이브 목록이 비어 있어요. 'Everything 서비스'가 켜져 있는지 보세요.")
    return not todo, todo


_lock = threading.Lock()  # 찾기·상태 확인이 다른 스레드에서 같이 물을 수 있다


def _ensure_class(u):
    with _lock:
        _ensure_class_locked(u)


def _ensure_class_locked(u):
    import ctypes
    from ctypes import wintypes

    global _wnd_class_atom, _wndproc_ref, _hinstance
    if _wnd_class_atom:
        return
    WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    class COPYDATASTRUCT(ctypes.Structure):
        _fields_ = [("dwData", ctypes.c_size_t), ("cbData", wintypes.DWORD), ("lpData", ctypes.c_void_p)]

    def proc(hwnd, msg, wparam, lparam):
        if msg == WM_COPYDATA and lparam:
            cds = ctypes.cast(lparam, ctypes.POINTER(COPYDATASTRUCT)).contents
            rid = int(cds.dwData) & 0xFFFFFFFF
            if rid in _replies and cds.lpData:
                _replies[rid] = ctypes.string_at(cds.lpData, cds.cbData)
                return 1
        return u.DefWindowProcW(hwnd, msg, wparam, lparam)

    class WNDCLASSEXW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("style", wintypes.UINT), ("lpfnWndProc", WNDPROC),
                    ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE),
                    ("hIcon", wintypes.HICON), ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                    ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR),
                    ("hIconSm", wintypes.HICON)]

    _wndproc_ref = WNDPROC(proc)  # 지워지지 않게 붙잡아 둔다
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetModuleHandleW.restype = wintypes.HMODULE
    wc = WNDCLASSEXW()
    wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
    wc.lpfnWndProc = _wndproc_ref
    _hinstance = k32.GetModuleHandleW(None)
    wc.hInstance = _hinstance
    wc.lpszClassName = "BangjuEverythingReply"
    u.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
    u.RegisterClassExW.restype = wintypes.ATOM
    atom = u.RegisterClassExW(ctypes.byref(wc))
    if not atom and ctypes.get_last_error() != 1410:  # 1410 = 이미 등록됨
        raise EverythingError("Everything 답을 받을 창을 만들지 못했어요")
    _wnd_class_atom = atom or 1


def query(search: str, max_results: int = 1000, flags: int = 0, sort: int = SORT_NAME_ASC,
          timeout: float = 8.0, offset: int = 0, request: int = _REQUEST) -> Answer:
    """Everything에 묻는다. Everything이 꺼져 있으면 EverythingError."""
    if os.name != "nt":
        raise EverythingError("Everything은 윈도우에서만 쓸 수 있어요")
    import ctypes
    from ctypes import wintypes

    target = find_window()
    if not target:
        raise EverythingError("Everything이 켜져 있지 않아요")
    u = _user32()
    _ensure_class(u)
    HWND_MESSAGE = wintypes.HWND(-3)
    hwnd = u.CreateWindowExW(0, "BangjuEverythingReply", "", 0, 0, 0, 0, 0, HWND_MESSAGE, None, _hinstance, None)
    if not hwnd:
        raise EverythingError("Everything 답을 받을 창을 만들지 못했어요")
    try:
        try:
            u.ChangeWindowMessageFilterEx.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.DWORD, ctypes.c_void_p]
            u.ChangeWindowMessageFilterEx(hwnd, WM_COPYDATA, 1, None)  # MSGFLT_ALLOW
        except AttributeError:
            pass
        with _lock:
            _next_id[0] += 1
            rid = _next_id[0]
            _replies[rid] = b""
        body = build_query(int(hwnd), rid, search, flags, offset, max_results, request, sort)
        buf = ctypes.create_string_buffer(body, len(body))

        class COPYDATASTRUCT(ctypes.Structure):
            _fields_ = [("dwData", ctypes.c_size_t), ("cbData", wintypes.DWORD), ("lpData", ctypes.c_void_p)]

        cds = COPYDATASTRUCT(COPYDATA_QUERY2W, len(body), ctypes.cast(buf, ctypes.c_void_p))
        start = time.monotonic()
        if not u.SendMessageW(target, WM_COPYDATA, int(hwnd), ctypes.addressof(cds)):
            raise EverythingError("Everything이 검색을 받지 않았어요 (Everything 1.4.1 이상이 필요해요)")
        msg = (ctypes.c_byte * 64)()
        while not _replies.get(rid):
            left = timeout - (time.monotonic() - start)
            if left <= 0:
                raise EverythingError("Everything이 답하지 않아요 (색인을 만드는 중일 수 있어요)")
            u.MsgWaitForMultipleObjects(0, None, False, int(min(left, 0.2) * 1000), 0x04FF)  # QS_ALLINPUT
            while u.PeekMessageW(msg, hwnd, 0, 0, 1):  # PM_REMOVE
                u.TranslateMessage(msg)
                u.DispatchMessageW(msg)
        total, hits = parse_list2(_replies[rid])
        return Answer(total, hits, time.monotonic() - start)
    finally:
        _replies.pop(locals().get("rid", -1), None)
        u.DestroyWindow(hwnd)


def find_exe() -> str | None:
    """Everything.exe 위치 (켜 주기용). 모르면 None."""
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                 os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                 os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")):
        for sub in ("Everything", "Everything 1.5a"):
            for exe in ("Everything.exe", "Everything64.exe"):
                p = os.path.join(base, sub, exe)
                if os.path.isfile(p):
                    return p
    return None


def start(exe: str | None = None) -> bool:
    """설치된 Everything을 창 없이(트레이로) 켠다. 색인 파일(Everything.db)을 읽으므로 보통 몇 초 안에 준비된다."""
    exe = exe or find_exe()
    if not exe:
        return False
    try:
        subprocess.Popen([exe, "-startup"], close_fds=True, cwd=os.path.dirname(exe),  # noqa: S603
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False


def stop(exe: str | None = None) -> bool:
    """켜져 있는 Everything을 끈다 (Everything이 색인을 저장하고 스스로 꺼진다).

    먼저 Everything 창에 '끄기' 명령(WM_USER 4)을 보낸다. Everything.exe를 새로 실행하지 않으니,
    Everything이 '관리자로 실행'으로 설정돼 있어도 끌 때 확인 창이 뜨지 않는다. 안 되면 'Everything.exe -exit'.
    """
    if not is_running():
        return False
    if _ipc(IPC_EXIT) is not None:
        return True
    exe = exe or find_exe()
    if not exe:
        return False
    try:
        subprocess.Popen([exe, "-exit"], close_fds=True, cwd=os.path.dirname(exe),  # noqa: S603
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False


# ---------- 방주가 켠 Everything (1.12.0: 방주 창과 모아가 같이 쓴다) ----------
_ours = [False]  # 방주가 켰다 → 방주를 끌 때 같이 끈다 (사용자가 켜 둔 것은 건드리지 않는다)


def start_ours(exe: str | None = None) -> bool:
    if not start(exe):
        return False
    _ours[0] = True
    return True


def forget_ours() -> None:
    _ours[0] = False


def is_ours() -> bool:
    return _ours[0]


def stop_ours() -> None:
    """방주가 켠 것이면 끈다."""
    if _ours[0]:
        _ours[0] = False
        stop()


# ---------- 찾는 말 만들기 (1.12.0: 방주 창과 모아가 같은 말로 묻게) ----------
# [파일 찾기]의 '종류'. 1.11까지 쓰던 video:·pic: 같은 낱말은 Everything의 '필터'라서, 트레이로만 켜서 창을 연 적이 없으면
# 알아듣지 못하고 아무것도 못 찾는다(윈도우 시험기에서 확인) → 확장자로 직접 묻는다. 한글(hwp) 문서도 이제 들어간다.
FIND_EXT: dict[str, set[str]] = {
    "video": filetypes.VIDEO | {"3g2", "f4v", "m1v", "m2v", "mpe", "ogm", "qt", "tp"},
    "pic": filetypes.IMAGE | {"arw", "clip", "cr2", "cr3", "dng", "ico", "jpe", "nef", "psd", "svg", "tga"},
    "audio": filetypes.AUDIO | {"ac3", "aif", "aiff", "amr", "ape", "dts", "mid", "midi", "mka", "mp2"},
    "doc": filetypes.DOCUMENT | {"csv", "docm", "epub", "htm", "html", "log", "md", "mht", "odp", "ods", "odt", "pps", "ppsx",
                                 "pptm", "xlsb", "xlsm", "xml"},
    "zip": filetypes.ARCHIVE | {"arj", "cab", "cbr", "cbz", "jar", "lzh", "tgz", "z", "zst"},
    "exe": {"bat", "cmd", "exe", "msi", "msix", "msp", "scr"},
}
FIND_KINDS = ("", "file", "folder", *FIND_EXT)


def kind_accepts(kind: str, name: str, is_dir: bool) -> bool:
    """직접 훑거나 폴더 안을 볼 때의 '종류' — Everything에 묻는 것과 같은 기준."""
    if not kind:
        return True
    if kind in ("file", "folder"):
        return is_dir == (kind == "folder")
    return not is_dir and filetypes.ext_of(name) in FIND_EXT[kind]


def build_search(text: str, kind: str = "", folder: str = "", deep: bool = True, *, case: bool = False,
                 path: bool = False, regex: bool = False) -> tuple[str, int]:
    """(Everything에 보낼 글, 깃발). kind 는 FIND_KINDS 가운데 하나, folder 는 찾을 곳('' = 드라이브 전체).

    정규식 깃발을 켜면 Everything은 글 전체를 정규식으로 읽어서 찾을 곳·종류를 알아듣지 못한다 (1.11까지 그랬다)
    → 그것들과 같이 쓸 때는 깃발 대신 regex:"…" 로 그 부분만 정규식으로 한다."""
    text = text.strip()
    flags = (MATCH_CASE if case else 0) | (MATCH_PATH if path else 0)
    head = []
    if folder:
        base = folder.rstrip("\\")
        # 경로가 든 낱말은 Everything이 전체 경로로 맞춰 본다 → 그 폴더 아래 전부. parent: = 바로 안만.
        at = f'"{base}\\"' if deep else 'parent:"' + base + ("\\" if base.endswith(":") else "") + '"'
        head.append("nocase:" + at if case else at)
    if kind:
        head.append("file: ext:" + ";".join(sorted(FIND_EXT[kind])) if kind in FIND_EXT else kind + ":")
    if regex and text:
        if head:
            text = 'regex:"' + text.replace('"', "quot:") + '"'
        else:
            flags |= REGEX
    return " ".join([*head, text]).strip(), flags


# ---------- Everything이 없을 때: 고른 폴더를 직접 훑기 (느림) ----------
def walk_search(root: str, words: str, max_results: int = 1000, cancelled=None,
                recursive: bool = True, accept=None, progress=None) -> Answer:
    """이름에 모든 낱말이 들어 있는 파일·폴더 (대소문자 무시, '*'·'?' 쓸 수 있음). 낱말이 없으면 전부.

    recursive=False면 root 바로 안에 있는 것만. accept(이름, 폴더인지)로 종류를 거르고, progress(폴더 수, 찾은 수)로 알린다."""
    import fnmatch

    start = time.monotonic()
    terms = [w.lower() for w in words.split() if w]
    pats = [t if any(c in t for c in "*?") else f"*{t}*" for t in terms]
    ans = Answer()
    seen = 0
    for dirpath, dirnames, filenames in os.walk(root):
        if cancelled and cancelled():
            break
        dirnames[:] = [d for d in dirnames if not d.startswith("$")]
        seen += 1
        if progress:
            progress(seen, ans.total)
        for name, is_dir in [(d, True) for d in dirnames] + [(f, False) for f in filenames]:
            low = name.lower()
            if all(fnmatch.fnmatchcase(low, p) for p in pats) and (accept is None or accept(name, is_dir)):
                ans.total += 1
                if len(ans.hits) < max_results:
                    full = os.path.join(dirpath, name)
                    try:
                        st = os.stat(full)
                        size, mt = (None if is_dir else st.st_size), st.st_mtime
                    except OSError:
                        size, mt = None, None
                    ans.hits.append(Hit(name, dirpath, size, mt, is_dir))
        if not recursive:
            break
    ans.seconds = time.monotonic() - start
    return ans
