"""작업 관리 (0.13): 실행 중인 프로그램을 앱별로 묶고, 쉬운 이름·설명·안전도를 붙인다.

- 읽기는 psutil(선택 부품)로 한다. 없으면 available()이 False.
- 끝내기는 먼저 창에 '닫기'(WM_CLOSE)를 보내서 프로그램이 스스로 저장·정리하게 하고,
  사용자가 다시 고를 때만 강제로 끝낸다(TerminateProcess). 윈도우 핵심 프로세스와 방주 자신은 끝내지 않는다.
- 드라이버·서비스 설치·다른 프로세스 메모리 건드리기(메모리 '청소')는 하지 않는다.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from dataclasses import dataclass, field

try:  # 선택 부품
    import psutil
except Exception:  # noqa: BLE001
    psutil = None


def available() -> bool:
    return psutil is not None


# ---------- 안전도 ----------
CORE, WINDOWS, APP, SELF, UNKNOWN = "core", "windows", "app", "self", "unknown"
SELF_KEY = "__bangju__"
SAFETY_NAMES = {
    CORE: "윈도우 핵심", WINDOWS: "윈도우 기능", APP: "설치한 프로그램", SELF: "방주", UNKNOWN: "모름",
}
SAFETY_TEXT = {
    CORE: "윈도우가 돌아가는 데 꼭 필요해요. 끝내면 화면이 멈추거나 PC가 다시 시작될 수 있어서 끝내기를 막아 뒀어요.",
    WINDOWS: "윈도우에 딸린 기능이에요. 끝내도 대부분 윈도우가 다시 켜지만, 그동안 그 기능(작업 표시줄·검색 등)이 잠깐 안 될 수 있어요.",
    APP: "직접 설치했거나 다른 프로그램이 깐 것이에요. 끝내도 되지만, 저장하지 않은 작업은 사라질 수 있어요.",
    SELF: "방주예요. 끄려면 방주 창을 닫고 트레이 아이콘을 꺼 주세요.",
    UNKNOWN: "권한이 없어서 어디에 있는 프로그램인지 못 봤어요. 모르는 것이면 끝내기 전에 [웹에서 찾기]로 확인해 주세요.",
}

# 이름(소문자) → (쉬운 이름, 하는 일, 안전도). 윈도우 기본 것과 자주 보이는 것.
KNOWN: dict[str, tuple[str, str, str]] = {
    "system": ("윈도우 커널", "윈도우의 가장 안쪽(드라이버·파일 읽고 쓰기)을 돌려요.", CORE),
    "system idle process": ("유휴 시간", "CPU가 쉬고 있는 비율이에요. 높을수록 한가한 거예요.", CORE),
    "registry": ("레지스트리", "윈도우 설정 저장소를 메모리에 올려 두는 곳이에요.", CORE),
    "memory compression": ("메모리 압축", "잘 안 쓰는 메모리를 압축해서 램을 아끼는 윈도우 기능이에요. 커 보여도 정상이에요.", CORE),
    "secure system": ("보안 커널", "가상화 기반 보안(VBS)용 윈도우 핵심이에요.", CORE),
    "smss.exe": ("세션 관리자", "윈도우를 켤 때 로그인 화면 등을 준비해요.", CORE),
    "csrss.exe": ("윈도우 기본 실행 환경", "창·콘솔을 돌리는 윈도우 핵심이에요. 끝내면 블루스크린이 떠요.", CORE),
    "wininit.exe": ("윈도우 시작 관리", "윈도우를 켤 때 서비스들을 시작해요.", CORE),
    "winlogon.exe": ("로그인 관리", "로그인·잠금 화면·Ctrl+Alt+Del을 맡아요.", CORE),
    "services.exe": ("서비스 관리자", "윈도우 서비스들을 켜고 꺼요.", CORE),
    "lsass.exe": ("로그인 보안", "비밀번호 확인·보안 정책을 맡아요.", CORE),
    "lsaiso.exe": ("자격 증명 보호", "비밀번호 정보를 격리해서 지켜요.", CORE),
    "svchost.exe": ("서비스 호스트", "윈도우 서비스 여러 개를 나눠서 실행해요. 수십 개 떠 있는 게 정상이에요.", CORE),
    "dwm.exe": ("화면 그리기 관리자", "창·투명 효과·애니메이션을 그려요. 끝내면 화면이 깜빡여요.", CORE),
    "fontdrvhost.exe": ("글꼴 드라이버 호스트", "글꼴을 안전하게 읽어 들여요.", CORE),
    "msmpeng.exe": ("Microsoft Defender 백신", "실시간으로 바이러스를 검사해요. 파일을 많이 다룰 때 CPU를 써요.", CORE),
    "mpdefendercoreservice.exe": ("Defender 핵심 서비스", "Microsoft Defender의 일부예요.", CORE),
    "nissrv.exe": ("Defender 네트워크 검사", "Microsoft Defender의 네트워크 보호예요.", CORE),
    "sgrmbroker.exe": ("시스템 보호 감시", "윈도우가 변조되지 않았는지 지켜요.", CORE),
    "spoolsv.exe": ("인쇄 관리자", "프린터로 보낼 문서를 줄 세워요.", WINDOWS),
    "explorer.exe": ("파일 탐색기 · 작업 표시줄", "바탕화면·작업 표시줄·탐색기 창이에요. 끝내면 작업 표시줄이 잠깐 사라졌다 돌아와요.", WINDOWS),
    "sihost.exe": ("셸 기반 호스트", "알림·시작 메뉴 같은 화면 기능을 받쳐요.", WINDOWS),
    "taskhostw.exe": ("작업 호스트", "윈도우 예약 작업·작은 기능을 돌려요.", WINDOWS),
    "runtimebroker.exe": ("앱 권한 관리", "스토어 앱이 사진·마이크 같은 권한을 쓸 때 확인해요. 여러 개가 정상이에요.", WINDOWS),
    "searchhost.exe": ("윈도우 검색 화면", "작업 표시줄 검색 창이에요.", WINDOWS),
    "searchindexer.exe": ("윈도우 검색 색인", "파일을 빨리 찾게 목록을 만들어요. 큰 폴더를 넣으면 한동안 바빠져요.", WINDOWS),
    "searchprotocolhost.exe": ("검색 색인 도우미", "검색 색인이 파일 내용을 읽을 때 잠깐 떠요.", WINDOWS),
    "searchfilterhost.exe": ("검색 색인 도우미", "검색 색인이 파일 내용을 읽을 때 잠깐 떠요.", WINDOWS),
    "startmenuexperiencehost.exe": ("시작 메뉴", "시작 메뉴 화면이에요.", WINDOWS),
    "shellexperiencehost.exe": ("윈도우 화면 기능", "알림 센터·시계 달력 같은 화면이에요.", WINDOWS),
    "shellhost.exe": ("윈도우 화면 기능", "빠른 설정 등 작업 표시줄 화면이에요.", WINDOWS),
    "textinputhost.exe": ("글자 입력 도우미", "이모지 창·터치 키보드·입력기 후보 창이에요.", WINDOWS),
    "ctfmon.exe": ("입력기 (한/영)", "한글·영어 입력기를 돌려요. 끝내면 한글 입력이 안 될 수 있어요.", WINDOWS),
    "conhost.exe": ("콘솔 창 호스트", "검은 명령 창(또는 창 없는 명령 프로그램)마다 하나씩 붙어요.", WINDOWS),
    "dllhost.exe": ("COM 대리 실행", "사진 미리보기 등 윈도우 기능을 따로 실행해요.", WINDOWS),
    "wmiprvse.exe": ("시스템 정보 제공", "다른 프로그램이 PC 정보를 물을 때 대답해요.", WINDOWS),
    "audiodg.exe": ("소리 처리", "소리 효과·음량을 처리해요. 끝내면 소리가 잠깐 끊겨요.", WINDOWS),
    "smartscreen.exe": ("SmartScreen", "내려받은 프로그램이 위험한지 확인해요.", WINDOWS),
    "securityhealthservice.exe": ("Windows 보안 상태", "Windows 보안 앱의 상태를 모아요.", WINDOWS),
    "securityhealthsystray.exe": ("Windows 보안 트레이 아이콘", "트레이의 방패 아이콘이에요.", WINDOWS),
    "mousocoreworker.exe": ("윈도우 업데이트 작업", "업데이트를 확인·설치할 때 바빠져요.", WINDOWS),
    "tiworker.exe": ("윈도우 업데이트 설치", "업데이트를 설치하는 동안 CPU·디스크를 많이 써요. 끝날 때까지 두세요.", WINDOWS),
    "trustedinstaller.exe": ("윈도우 모듈 설치", "업데이트·윈도우 기능을 설치해요.", WINDOWS),
    "backgroundtaskhost.exe": ("백그라운드 작업", "스토어 앱의 짧은 뒤 작업을 돌려요.", WINDOWS),
    "applicationframehost.exe": ("앱 창 틀", "설정·계산기 같은 스토어 앱의 창을 그려요.", WINDOWS),
    "systemsettings.exe": ("윈도우 설정", "설정 앱이에요.", WINDOWS),
    "widgets.exe": ("위젯", "작업 표시줄 위젯 판(날씨·뉴스)이에요. 안 쓰면 작업 표시줄 설정에서 끌 수 있어요.", WINDOWS),
    "widgetservice.exe": ("위젯 서비스", "위젯 화면을 띄워요.", WINDOWS),
    "phoneexperiencehost.exe": ("휴대폰과 연결", "휴대폰 연결 앱이에요. 안 쓰면 시작할 때 안 켜지게 해도 돼요.", WINDOWS),
    "crossdevicesvc.exe": ("다른 기기 연결", "휴대폰 등 다른 기기와 이어 주는 기능이에요.", WINDOWS),
    "lockapp.exe": ("잠금 화면", "잠금 화면이에요.", WINDOWS),
    "useroobebroker.exe": ("첫 설정 도우미", "윈도우 첫 설정·계정 화면을 받쳐요.", WINDOWS),
    "gamebar.exe": ("Xbox Game Bar", "Win+G 게임 바예요.", WINDOWS),
    "gamebarftserver.exe": ("Xbox Game Bar", "Win+G 게임 바예요.", WINDOWS),
    "windowsterminal.exe": ("윈도우 터미널", "명령 창 프로그램이에요.", WINDOWS),
    "openconsole.exe": ("윈도우 터미널", "터미널 안의 명령 창이에요.", WINDOWS),
    "taskmgr.exe": ("작업 관리자", "윈도우 작업 관리자예요.", WINDOWS),
    "msedgewebview2.exe": ("Edge WebView2", "다른 프로그램 안의 웹 화면을 그려요(위젯·Teams·각종 런처). 그 프로그램을 닫으면 같이 꺼져요.", APP),
    "msedge.exe": ("Microsoft Edge", "웹 브라우저예요. 창을 닫아도 '백그라운드 실행'이 켜져 있으면 남아 있어요.", APP),
    "chrome.exe": ("Google Chrome", "웹 브라우저예요. 탭·확장 프로그램마다 따로 떠서 여러 개가 정상이에요.", APP),
    "firefox.exe": ("Firefox", "웹 브라우저예요.", APP),
    "whale.exe": ("네이버 웨일", "웹 브라우저예요.", APP),
    "onedrive.exe": ("OneDrive", "파일을 클라우드와 맞춰요. 안 쓰면 시작할 때 안 켜지게 해도 돼요.", APP),
    "discord.exe": ("Discord", "음성·채팅 프로그램이에요.", APP),
    "steam.exe": ("Steam", "게임 런처예요.", APP),
    "steamwebhelper.exe": ("Steam 화면", "Steam 창 안의 웹 화면이에요. Steam을 닫으면 같이 꺼져요.", APP),
    "steamservice.exe": ("Steam 서비스", "Steam 게임 설치·업데이트를 도와요.", APP),
    "epicgameslauncher.exe": ("Epic Games 런처", "게임 런처예요.", APP),
    "battle.net.exe": ("Battle.net", "게임 런처예요.", APP),
    "nvcontainer.exe": ("NVIDIA 컨테이너", "NVIDIA 앱·드라이버 기능을 돌려요.", APP),
    "nvdisplay.container.exe": ("NVIDIA 디스플레이", "NVIDIA 제어판·드라이버 기능이에요. 끝내지 마세요.", WINDOWS),
    "nvidia app.exe": ("NVIDIA 앱", "드라이버 업데이트·게임 설정 앱이에요.", APP),
    "nvidia overlay.exe": ("NVIDIA 오버레이", "Alt+Z 오버레이·녹화예요. 안 쓰면 NVIDIA 앱에서 끌 수 있어요.", APP),
    "nvidia share.exe": ("NVIDIA 오버레이", "Alt+Z 오버레이·녹화예요.", APP),
    "nvsphelper64.exe": ("NVIDIA 오버레이 도우미", "오버레이 단축키를 받아요.", APP),
    "rtkauduservice64.exe": ("Realtek 소리", "Realtek 소리 장치 도우미예요.", APP),
    "everything.exe": ("Everything", "파일 이름 검색 프로그램이에요. 방주 [파일 찾기]가 써요.", APP),
    "core temp.exe": ("Core Temp", "CPU 온도를 읽어요. 방주가 CPU 온도를 여기서 받아요.", APP),
    "librehardwaremonitor.exe": ("LibreHardwareMonitor", "CPU·그래픽카드 온도와 팬 속도를 읽어요. 방주가 CPU 온도를 여기서 받아요.", APP),
    "code.exe": ("Visual Studio Code", "코드 편집기예요.", APP),
    "claude.exe": ("Claude", "Claude 데스크톱 앱이에요.", APP),
    "ollama.exe": ("Ollama", "로컬 AI 모델을 돌려요. 모델을 올리면 메모리·그래픽 메모리를 많이 써요.", APP),
    "ollama app.exe": ("Ollama", "로컬 AI 모델 트레이 앱이에요.", APP),
    "lm studio.exe": ("LM Studio", "로컬 AI 모델을 돌려요. 모델을 올리면 메모리·그래픽 메모리를 많이 써요.", APP),
    "kakaotalk.exe": ("카카오톡", "메신저예요.", APP),
    "spotify.exe": ("Spotify", "음악 앱이에요.", APP),
    "python.exe": ("Python", "파이썬 프로그램이에요. 어떤 스크립트인지는 명령줄을 보세요.", APP),
    "pythonw.exe": ("Python (창 없음)", "창 없이 도는 파이썬 프로그램이에요. 방주·다운로드 알림도 이것으로 돌아요.", APP),
}


@dataclass
class Proc:
    pid: int
    name: str
    exe: str = ""
    ppid: int = 0
    mem: int = 0  # 이 프로세스만 쓰는 메모리(private)
    cpu: float = 0.0  # 전체 CPU 대비 %
    title: str = ""  # 대표 창 제목
    windows: int = 0
    hung: bool = False
    cmdline: str = ""
    user: str = ""


@dataclass
class Group:
    key: str
    name: str
    desc: str
    safety: str
    exe: str = ""
    company: str = ""
    file_desc: str = ""
    procs: list[Proc] = field(default_factory=list)
    mem: int = 0
    cpu: float = 0.0
    windows: int = 0
    hung: bool = False
    front: bool = False  # 1.17.0: 사람이 쓰는 창이 떠 있나 (최소화한 것도)

    @property
    def kind(self) -> str:
        """1.17.0: 윈도우 작업 관리자처럼 나누기 — app(창이 떠 있음) · back(백그라운드) · windows(윈도우 프로세스)."""
        return "app" if self.front else "windows" if self.safety in (CORE, WINDOWS) else "back"

    @property
    def count(self) -> int:
        return len(self.procs)

    @property
    def exe_name(self) -> str:
        return os.path.basename(self.exe) if self.exe else (self.procs[0].name if self.procs else self.key)

    @property
    def can_end(self) -> bool:
        return self.safety not in (CORE, SELF)


# ---------- exe 정보 (설명·회사) ----------
_info_cache: dict[str, tuple[str, str]] = {}


def exe_details(path: str) -> tuple[str, str]:
    """(파일 설명, 회사). 윈도우 버전 정보 API로 빠르게 읽는다. 모르면 ('', '')."""
    if not path:
        return "", ""
    k = path.lower()
    if k in _info_cache:
        return _info_cache[k]
    out = ("", "")
    if os.name == "nt":
        out = _version_strings(path)
    _info_cache[k] = out
    return out


def _version_strings(path: str) -> tuple[str, str]:
    try:
        import ctypes
        from ctypes import wintypes

        ver = ctypes.WinDLL("version")
        ver.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
        ver.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
        ver.VerQueryValueW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p),
                                       ctypes.POINTER(wintypes.UINT)]
        dummy = wintypes.DWORD()
        size = ver.GetFileVersionInfoSizeW(path, ctypes.byref(dummy))
        if not size:
            return "", ""
        buf = ctypes.create_string_buffer(size)
        if not ver.GetFileVersionInfoW(path, 0, size, buf):
            return "", ""
        ptr, n = ctypes.c_void_p(), wintypes.UINT()
        langs = []
        if ver.VerQueryValueW(buf, "\\VarFileInfo\\Translation", ctypes.byref(ptr), ctypes.byref(n)) and n.value >= 4:
            arr = ctypes.cast(ptr, ctypes.POINTER(wintypes.WORD))
            for i in range(0, n.value // 2, 2):
                langs.append(f"{arr[i]:04x}{arr[i + 1]:04x}")
        langs += ["041204b0", "040904b0", "040904e4", "000004b0"]

        def get(name):
            for lang in langs:
                if ver.VerQueryValueW(buf, f"\\StringFileInfo\\{lang}\\{name}", ctypes.byref(ptr), ctypes.byref(n)) \
                        and n.value > 1:
                    return ctypes.wstring_at(ptr, n.value - 1).strip("\0 ").strip()
            return ""

        return get("FileDescription"), get("CompanyName")
    except Exception:  # noqa: BLE001
        return "", ""


# ---------- 분류 ----------
def _windows_dir() -> str:
    return os.path.normcase(os.environ.get("SystemRoot", r"C:\Windows"))


def self_pids() -> set[int]:
    """방주 자신(이 창)과 같은 앱 폴더에서 도는 것(다운로드 알림)."""
    out = {os.getpid()}
    if psutil is None:
        return out
    try:
        from bangju.paths import app_dir

        here = os.path.normcase(str(app_dir()))
        for p in psutil.process_iter(["pid", "cmdline"]):
            cmd = p.info.get("cmdline") or []
            if any(os.path.normcase(str(c)).startswith(here) for c in cmd[1:3]) or \
                    (len(cmd) > 2 and cmd[1:3] == ["-m", "bangju"]):
                out.add(p.info["pid"])
    except Exception:  # noqa: BLE001
        pass
    return out


def classify(name: str, exe: str, file_desc: str = "", company: str = "") -> tuple[str, str, str]:
    """(쉬운 이름, 하는 일, 안전도)."""
    low = name.lower()
    if low in KNOWN:
        return KNOWN[low]
    nice = file_desc or os.path.splitext(name)[0]
    if exe:
        under_win = os.path.normcase(exe).startswith(_windows_dir() + os.sep)
        if under_win:
            return nice, (f"윈도우에 딸린 프로그램이에요({company})." if company else "윈도우 폴더에 있는 프로그램이에요."), WINDOWS
        what = f"{company}의 프로그램이에요." if company else "설치한 프로그램이에요."
        return nice, what, APP
    return nice, "권한이 없어서 자세한 정보를 못 읽었어요(보통 윈도우 서비스나 관리자 권한 프로그램).", UNKNOWN


# ---------- 창 (닫기 요청·응답 없음) ----------
def windows_by_pid() -> dict[int, list[tuple[int, str, bool]]]:
    """pid → [(창 핸들, 제목, 응답 없음)] — 화면에 보이는 맨 위 창만."""
    out: dict[int, list[tuple[int, str, bool]]] = {}
    if os.name != "nt":
        return out
    try:
        import ctypes
        from ctypes import wintypes

        u32 = ctypes.WinDLL("user32")
        proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        u32.EnumWindows.argtypes = [proto, wintypes.LPARAM]
        u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u32.IsWindowVisible.argtypes = [wintypes.HWND]
        u32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        u32.GetWindow.restype = wintypes.HWND
        u32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        u32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u32.IsHungAppWindow.argtypes = [wintypes.HWND]

        def cb(hwnd, _lp):
            if not u32.IsWindowVisible(hwnd) or u32.GetWindow(hwnd, 4):  # GW_OWNER: 딸린 창은 빼고
                return True
            n = u32.GetWindowTextLengthW(hwnd)
            if n <= 0:
                return True
            buf = ctypes.create_unicode_buffer(n + 1)
            u32.GetWindowTextW(hwnd, buf, n + 1)
            pid = wintypes.DWORD()
            u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            out.setdefault(pid.value, []).append((int(hwnd or 0), buf.value, bool(u32.IsHungAppWindow(hwnd))))
            return True

        u32.EnumWindows(proto(cb), 0)
    except Exception:  # noqa: BLE001
        pass
    return out


# 창처럼 보이지만 바탕화면·작업 표시줄인 것 (탐색기가 늘 들고 있다)
_SHELL_WINDOWS = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Button"}
_STORE_FRAME, _STORE_CORE = "ApplicationFrameWindow", "Windows.UI.Core.CoreWindow"


def front_pids() -> set[int]:
    """사람이 쓰는 창이 떠 있는 프로그램의 pid (1.17.0). windows_by_pid 와 달리 '보이는 척'하는 창은 뺀다:
    바탕화면·작업 표시줄, 크기가 없는 창, 도구 창, 숨어 있는 스토어 앱. 스토어 앱은 창틀(ApplicationFrameHost)이 아니라 진짜 앱으로."""
    out: set[int] = set()
    if os.name != "nt":
        return out
    try:
        import ctypes
        from ctypes import wintypes

        u32, dwm = ctypes.WinDLL("user32"), ctypes.WinDLL("dwmapi")
        proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        u32.EnumWindows.argtypes = [proto, wintypes.LPARAM]
        u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u32.IsWindowVisible.argtypes = u32.IsIconic.argtypes = u32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        u32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        u32.GetWindow.restype = wintypes.HWND
        u32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        u32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
        u32.FindWindowExW.restype = wintypes.HWND
        dwm.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        buf = ctypes.create_unicode_buffer(256)

        def look(hwnd) -> int:
            if not u32.IsWindowVisible(hwnd) or u32.GetWindow(hwnd, 4) or u32.GetWindowTextLengthW(hwnd) <= 0:
                return 0
            u32.GetClassNameW(hwnd, buf, 256)
            cls = buf.value
            if cls in _SHELL_WINDOWS:
                return 0
            ex = u32.GetWindowLongW(hwnd, -20)  # GWL_EXSTYLE
            if ex & 0x80 and not ex & 0x40000:  # WS_EX_TOOLWINDOW · WS_EX_APPWINDOW
                return 0
            cloaked = wintypes.DWORD(0)  # 1 = 프로그램이 스스로 숨김, 2 = 윈도우가 숨김 (다른 가상 데스크톱이거나 쉬는 스토어 앱)
            dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)
            store = cls in (_STORE_FRAME, _STORE_CORE)
            if cloaked.value and (store or cloaked.value & 1):
                return 0
            if not u32.IsIconic(hwnd):
                r = wintypes.RECT()
                u32.GetWindowRect(hwnd, ctypes.byref(r))
                if r.right - r.left <= 1 or r.bottom - r.top <= 1:
                    return 0
            if cls == _STORE_FRAME:
                hwnd = u32.FindWindowExW(hwnd, None, _STORE_CORE, None)
                if not hwnd:
                    return 0
            pid = wintypes.DWORD()
            u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            return pid.value

        def cb(hwnd, _lp):
            pid = look(hwnd)
            if pid:
                out.add(pid)
            return True

        u32.EnumWindows(proto(cb), 0)
    except Exception:  # noqa: BLE001 - 못 나눠도 목록은 보여 준다
        pass
    return out


def close_windows(pids: list[int]) -> int:
    """창에 '닫기'를 보낸다(프로그램이 저장 여부를 물을 수 있게). 보낸 창 개수."""
    if os.name != "nt":
        return 0
    import ctypes
    from ctypes import wintypes

    u32 = ctypes.WinDLL("user32")
    u32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    wins = windows_by_pid()
    n = 0
    for pid in pids:
        for hwnd, _title, _hung in wins.get(pid, []):
            if u32.PostMessageW(hwnd, 0x0010, 0, 0):  # WM_CLOSE
                n += 1
    return n


def alive(pids: list[int]) -> list[int]:
    if psutil is None:
        return []
    return [p for p in pids if psutil.pid_exists(p)]


def terminate(pids: list[int], protect: set[int] | None = None) -> tuple[int, list[tuple[int, str]]]:
    """강제로 끝낸다. (끝낸 수, [(pid, 이유)])."""
    if psutil is None:
        return 0, [(p, "psutil이 없어요") for p in pids]
    protect = protect or set()
    ok, failed = 0, []
    procs = []
    for pid in pids:
        if pid in protect:
            failed.append((pid, "끝내지 않게 막아 둔 프로세스예요"))
            continue
        try:
            p = psutil.Process(pid)
            if KNOWN.get(p.name().lower(), ("", "", ""))[2] == CORE:
                failed.append((pid, "윈도우 핵심이라 끝내지 않아요"))
                continue
            p.terminate()
            procs.append(p)
        except psutil.NoSuchProcess:
            ok += 1  # 이미 꺼짐
        except psutil.AccessDenied:
            failed.append((pid, "권한이 없어요 (관리자 권한으로 도는 프로그램)"))
        except Exception as e:  # noqa: BLE001
            failed.append((pid, str(e)))
    if procs:
        gone, still = psutil.wait_procs(procs, timeout=3)
        ok += len(gone)
        failed += [(p.pid, "끝나지 않았어요") for p in still]
    return ok, failed


def outcome(groups: list[Group], started: float, why: dict[int, str]) -> tuple[list[Group], list[tuple[Group, str]], list[Group]]:
    """닫은 뒤 몇 초 지나서: (닫힌 것, [(못 닫은 것, 이유)], 스스로 다시 켜진 것). 방주 창과 모아가 같이 쓴다 (1.16.0)."""
    closed, failed, again = [], [], []
    new_by_exe: dict[str, int] = {}
    if psutil is not None:
        for p in psutil.process_iter(["exe", "name", "create_time"]):
            ct = p.info.get("create_time") or 0
            if ct >= started - 0.5:
                k = os.path.normcase(p.info.get("exe") or p.info.get("name") or "")
                new_by_exe[k] = new_by_exe.get(k, 0) + 1
    for g in groups:
        still = alive([p.pid for p in g.procs])
        if still:
            failed.append((g, next((why[pid] for pid in still if pid in why), "끝나지 않았어요")))
        elif new_by_exe.get(os.path.normcase(g.exe or g.exe_name)):
            again.append(g)
        else:
            closed.append(g)
    return closed, failed, again


AGAIN_TEXT = ("닫아도 스스로 다시 켜져요(서비스나 다른 프로그램이 다시 켬). 그 프로그램 설정에서 '백그라운드 실행'·'윈도우 시작 때 켜기'를 "
              "끄거나, [시작할 때 켜지는 프로그램]에서 꺼 보세요.")


# ---------- 한 번 훑기 ----------
class Sampler:
    """실행 중인 것을 훑는다. CPU %는 두 번째 훑기부터 나온다(앞 값과 비교)."""

    def __init__(self):
        self._procs: dict[int, object] = {}
        self.ncpu = (psutil.cpu_count() if psutil else 1) or 1
        self._self = self_pids()
        self._self_at = time.monotonic()

    def sample(self, details: bool = True) -> list[Group]:
        if psutil is None:
            return []
        if time.monotonic() - self._self_at > 60:
            self._self, self._self_at = self_pids(), time.monotonic()
        wins = windows_by_pid()  # 응답 없음은 늘 본다 (창 목록은 가벼움)
        front = front_pids()
        seen: dict[int, object] = {}
        groups: dict[str, Group] = {}
        attrs = ["pid", "name", "exe", "ppid", "memory_info"] + (["cmdline", "username"] if details else [])
        for p in psutil.process_iter(attrs, ad_value=None):
            info = p.info
            pid = info["pid"]
            seen[pid] = p  # psutil이 같은 프로세스 객체를 다시 주므로 CPU %가 앞 값과 이어진다
            try:
                cpu = p.cpu_percent(None) / self.ncpu
            except Exception:  # noqa: BLE001
                cpu = 0.0
            name = info.get("name") or f"pid {pid}"
            if pid == 0:
                continue  # 쉬는 시간(놀고 있는 CPU)은 목록에서 뺀다
            mi = info.get("memory_info")
            mem = 0
            if mi is not None:
                mem = getattr(mi, "private", 0) or getattr(mi, "rss", 0) or 0
            exe = info.get("exe") or ""
            w = wins.get(pid, [])
            pr = Proc(pid=pid, name=name, exe=exe, ppid=info.get("ppid") or 0, mem=int(mem), cpu=cpu,
                      title=w[0][1] if w else "", windows=len(w), hung=any(h for _a, _b, h in w),
                      cmdline=" ".join(info.get("cmdline") or [])[:400] if details else "",
                      user=(info.get("username") or "") if details else "")
            mine = pid in self._self
            low = name.lower()
            # 방주는 같은 python을 쓰는 다른 것과 따로 묶는다. 윈도우 기본 이름(svchost 등)은 권한이 없어
            # 위치를 못 읽은 것과 읽은 것이 한 줄에 모이게 이름으로 묶는다.
            by_name = low in KNOWN and KNOWN[low][2] in (CORE, WINDOWS)
            key = SELF_KEY if mine else (low if by_name else (exe or name).lower())
            g = groups.get(key)
            if g is not None and exe and not g.exe:
                g.exe = exe
            if g is None:
                fdesc, company = exe_details(exe)
                nice, desc, safety = classify(name, exe, fdesc, company)
                if mine:
                    nice, desc, safety = "방주", "방주와 트레이 알림이에요.", SELF
                g = groups[key] = Group(key=key, name=nice, desc=desc, safety=safety, exe=exe, company=company,
                                        file_desc=fdesc)
            g.procs.append(pr)
            g.mem += pr.mem
            g.cpu += pr.cpu
            g.windows += pr.windows
            g.hung = g.hung or pr.hung
            g.front = g.front or pid in front
        self._procs = seen
        out = list(groups.values())
        out.sort(key=lambda g: -g.mem)
        return out


_cpu_lock = threading.Lock()
_cpu_last: tuple[float, float] | None = None  # (모든 시간, 바쁜 시간) — 앞에 잰 것
_cpu_pct = 0.0


def total_cpu() -> float:
    """PC 전체 CPU % — 지난번에 부른 때부터 지금까지. 처음에는 0.

    1.9.0: psutil.cpu_percent()는 앞에 잰 값을 스레드마다 따로 기억해서(5.9.6부터), 부를 때마다 다른 스레드에서 도는
    계산대 주문(모아의 PC 상태)에서는 늘 0이 나왔다. 그래서 앞 값을 여기서 하나로 기억한다."""
    global _cpu_last, _cpu_pct
    if psutil is None:
        return 0.0
    try:
        t = psutil.cpu_times()
    except Exception:  # noqa: BLE001
        return 0.0
    total = sum(t) - getattr(t, "guest", 0.0) - getattr(t, "guest_nice", 0.0)  # (리눅스) guest 는 user 에 이미 들어 있다
    busy = total - t.idle - getattr(t, "iowait", 0.0)
    with _cpu_lock:
        last, d = _cpu_last, 0.0
        if last is not None:
            d = total - last[0]
            if 0 <= d < 0.05:
                return _cpu_pct  # 너무 바로 다시 물었다: 방금 값 그대로
        if d > 0:
            _cpu_pct = max(0.0, min(100.0, (busy - last[1]) / d * 100))
        _cpu_last = (total, busy)
        return _cpu_pct


def protected_pids(groups: list[Group]) -> set[int]:
    return {p.pid for g in groups if not g.can_end for p in g.procs}


if __name__ == "__main__":  # 손으로 보기
    s = Sampler()
    s.sample()
    time.sleep(1)
    for g in s.sample()[:25]:
        print(f"{g.mem / 2**20:8.0f}MB {g.cpu:5.1f}% {g.count:3} {SAFETY_NAMES[g.safety]:8} {g.name} | {g.exe}",
              file=sys.stdout)
