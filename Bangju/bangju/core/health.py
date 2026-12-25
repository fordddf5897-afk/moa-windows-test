"""PC 상태 살피기 (0.13): 메모리·CPU·드라이브·그래픽카드를 보고, 버벅이거나 튕길 위험이 있으면 경고를 만든다.

읽기만 한다. 값은 윈도우가 주는 것(GetPerformanceInfo, 드라이브 남은 용량)과 psutil,
그래픽카드는 NVIDIA 드라이버에 들어 있는 nvml.dll(있을 때만)에서 읽는다.
CPU 온도는 윈도우가 드라이버 없이 알려 주지 않는다. 방주는 드라이버를 깔지 않고, 사용자가 켜 둔 다른 프로그램의 값을 읽는다:
Core Temp(1.11.0, 메모리에 적어 둔 것을 바로)나 LibreHardwareMonitor의 '원격 웹 서버'(0.13.1, 이 PC 안에서만).
"""

from __future__ import annotations

import os
import shutil
import threading
import time
from dataclasses import dataclass, field

GB = 1024 ** 3


# ---------- 메모리 ----------
@dataclass
class Memory:
    total: int = 0
    used: int = 0  # 프로그램이 사용 중
    cache: int = 0  # 윈도우가 빨리 열려고 담아 둔 것 (필요하면 바로 내줌)
    free: int = 0  # 완전히 비어 있음
    modified: int = 0  # 1.1.3: 캐시됨 중 디스크에 쓰기를 기다리는 것 (바로 내줄 수는 없음)
    commit: int = 0  # 램 + 가상 메모리(페이지 파일)에서 쓰기로 잡아 둔 양 (윈도우 작업 관리자의 '커밋됨')
    commit_limit: int = 0

    @property
    def available(self) -> int:
        """작업 관리자의 '사용 가능' = 대기 중(캐시됨에서 수정됨을 뺀 것) + 비어 있음."""
        return max(0, self.cache - self.modified) + self.free

    @property
    def used_pct(self) -> float:
        return 100.0 * self.used / self.total if self.total else 0.0

    @property
    def commit_pct(self) -> float:
        return 100.0 * self.commit / self.commit_limit if self.commit_limit else 0.0


def memory() -> Memory:
    if os.name == "nt":
        m = _perf_info()
        if m:
            return m
    try:
        import psutil

        v = psutil.virtual_memory()
        cache = int(getattr(v, "cached", 0) or 0) + int(getattr(v, "buffers", 0) or 0)
        cache = min(cache, v.available)
        sw = psutil.swap_memory()
        return Memory(total=v.total, used=v.total - v.available, cache=cache, free=v.available - cache,
                      commit=v.total - v.available + sw.used, commit_limit=v.total + sw.total)
    except Exception:  # noqa: BLE001
        return Memory()


def _perf_info() -> Memory | None:
    try:
        import ctypes
        from ctypes import wintypes

        class PI(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("CommitTotal", ctypes.c_size_t), ("CommitLimit", ctypes.c_size_t),
                        ("CommitPeak", ctypes.c_size_t), ("PhysicalTotal", ctypes.c_size_t),
                        ("PhysicalAvailable", ctypes.c_size_t), ("SystemCache", ctypes.c_size_t),
                        ("KernelTotal", ctypes.c_size_t), ("KernelPaged", ctypes.c_size_t),
                        ("KernelNonpaged", ctypes.c_size_t), ("PageSize", ctypes.c_size_t),
                        ("HandleCount", wintypes.DWORD), ("ProcessCount", wintypes.DWORD),
                        ("ThreadCount", wintypes.DWORD)]

        k32 = ctypes.WinDLL("kernel32")
        k32.K32GetPerformanceInfo.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        k32.K32GetPerformanceInfo.restype = wintypes.BOOL
        pi = PI()
        pi.cb = ctypes.sizeof(pi)
        if not k32.K32GetPerformanceInfo(ctypes.byref(pi), pi.cb):
            return None
        ps = pi.PageSize
        total, avail = pi.PhysicalTotal * ps, pi.PhysicalAvailable * ps
        commit, limit = pi.CommitTotal * ps, pi.CommitLimit * ps
        lists = _page_lists()
        if lists:
            # 1.1: 윈도우 작업 관리자(성능 → 메모리)와 같은 방법: 사용 중 = 전체 − 대기 − 비어 있음 − 수정됨,
            #      캐시됨 = 대기 + 수정됨. ('수정됨'은 디스크에 쓰기를 기다리는 메모리)
            modified, standby, free = lists
            used = max(0, total - standby - free - modified)
            return Memory(total=total, used=used, cache=standby + modified, free=max(0, total - used - standby - modified),
                          modified=modified, commit=commit, commit_limit=limit)
        cache = min(pi.SystemCache * ps, avail)  # 대기 목록(캐시) + 시스템 작업 집합 — 남은 것 안쪽만
        return Memory(total=total, used=total - avail, cache=cache, free=avail - cache,
                      commit=commit, commit_limit=limit)
    except Exception:  # noqa: BLE001
        return None


_PDH: dict = {}
_PDH_LOCK = threading.Lock()
_PDH_COUNTERS = {
    "modified": ["\\Memory\\Modified Page List Bytes"],
    "standby": ["\\Memory\\Standby Cache Core Bytes", "\\Memory\\Standby Cache Normal Priority Bytes",
                "\\Memory\\Standby Cache Reserve Bytes"],
    "free": ["\\Memory\\Free & Zero Page List Bytes"],
}


def _page_lists() -> tuple[int, int, int] | None:
    """윈도우 성능 카운터(PDH, 읽기만)로 메모리 목록 크기: (수정됨, 대기, 비어 있음) 바이트. 못 읽으면 None."""
    if os.name != "nt":
        return None
    with _PDH_LOCK:
        try:
            import ctypes
            from ctypes import wintypes

            if _PDH.get("broken"):
                return None
            pdh = ctypes.WinDLL("pdh")

            class Value(ctypes.Structure):
                _fields_ = [("CStatus", wintypes.DWORD), ("pad", wintypes.DWORD), ("largeValue", ctypes.c_longlong)]

            if "query" not in _PDH:
                pdh.PdhOpenQueryW.argtypes = [wintypes.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(ctypes.c_void_p)]
                pdh.PdhAddEnglishCounterW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.c_size_t,
                                                      ctypes.POINTER(ctypes.c_void_p)]
                pdh.PdhCollectQueryData.argtypes = [ctypes.c_void_p]
                pdh.PdhGetFormattedCounterValue.argtypes = [ctypes.c_void_p, wintypes.DWORD,
                                                            ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(Value)]
                for fn in (pdh.PdhOpenQueryW, pdh.PdhAddEnglishCounterW, pdh.PdhCollectQueryData,
                           pdh.PdhGetFormattedCounterValue):
                    fn.restype = ctypes.c_long
                q = ctypes.c_void_p()
                if pdh.PdhOpenQueryW(None, 0, ctypes.byref(q)) != 0:
                    _PDH["broken"] = True
                    return None
                counters = {}
                for name, paths in _PDH_COUNTERS.items():
                    counters[name] = []
                    for path in paths:
                        c = ctypes.c_void_p()
                        if pdh.PdhAddEnglishCounterW(q, path, 0, ctypes.byref(c)) != 0:
                            _PDH["broken"] = True
                            return None
                        counters[name].append(c)
                _PDH["query"], _PDH["counters"] = q, counters
            if pdh.PdhCollectQueryData(_PDH["query"]) != 0:
                return None
            out = {}
            for name, cs in _PDH["counters"].items():
                total = 0
                for c in cs:
                    v = Value()
                    if pdh.PdhGetFormattedCounterValue(c, 0x00000400, None, ctypes.byref(v)) != 0:  # PDH_FMT_LARGE
                        return None
                    total += int(v.largeValue)
                out[name] = total
            return out["modified"], out["standby"], out["free"]
        except Exception:  # noqa: BLE001 - 못 읽으면 예전 방법으로
            _PDH["broken"] = True
            return None


# ---------- 드라이브 ----------
def system_drive() -> str:
    return (os.environ.get("SystemDrive", "C:") + "\\") if os.name == "nt" else "/"


def drive_free(path: str | None = None) -> tuple[int, int]:
    """(남은 용량, 전체)."""
    try:
        u = shutil.disk_usage(path or system_drive())
        return u.free, u.total
    except OSError:
        return 0, 0


# ---------- 그래픽카드 (NVIDIA) ----------
@dataclass
class GPU:
    name: str
    temp: int | None = None  # °C
    mem_used: int = 0
    mem_total: int = 0
    load: int | None = None  # %

    @property
    def mem_pct(self) -> float:
        return 100.0 * self.mem_used / self.mem_total if self.mem_total else 0.0


_nvml = None
_nvml_tried = False


def _load_nvml():
    global _nvml, _nvml_tried
    if _nvml_tried:
        return _nvml
    _nvml_tried = True
    if os.name != "nt":
        return None
    import ctypes

    cands = [os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvml.dll"),
             os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "NVIDIA Corporation", "NVSMI",
                          "nvml.dll")]
    for c in cands:
        if os.path.exists(c):
            try:
                lib = ctypes.CDLL(c)
                if lib.nvmlInit_v2() == 0:
                    _nvml = lib
                    return lib
            except OSError:
                continue
    return None


def gpus() -> list[GPU]:
    """NVIDIA 그래픽카드 상태. 드라이버가 없거나 못 읽으면 []."""
    lib = _load_nvml()
    if lib is None:
        return []
    import ctypes

    class MemInfo(ctypes.Structure):
        _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]

    class Util(ctypes.Structure):
        _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]

    out = []
    try:
        n = ctypes.c_uint()
        if lib.nvmlDeviceGetCount_v2(ctypes.byref(n)) != 0:
            return []
        for i in range(n.value):
            h = ctypes.c_void_p()
            if lib.nvmlDeviceGetHandleByIndex_v2(i, ctypes.byref(h)) != 0:
                continue
            name = ctypes.create_string_buffer(96)
            lib.nvmlDeviceGetName(h, name, 96)
            g = GPU(name=name.value.decode("utf-8", "replace") or f"GPU {i}")
            t = ctypes.c_uint()
            if lib.nvmlDeviceGetTemperature(h, 0, ctypes.byref(t)) == 0:  # NVML_TEMPERATURE_GPU
                g.temp = int(t.value)
            mi = MemInfo()
            if lib.nvmlDeviceGetMemoryInfo(h, ctypes.byref(mi)) == 0:
                g.mem_used, g.mem_total = int(mi.used), int(mi.total)
            u = Util()
            if lib.nvmlDeviceGetUtilizationRates(h, ctypes.byref(u)) == 0:
                g.load = int(u.gpu)
            out.append(g)
    except Exception:  # noqa: BLE001
        return out
    return out


# ---------- CPU 온도 (Core Temp나 LibreHardwareMonitor가 켜져 있을 때만) ----------
@dataclass
class CPUTemp:
    name: str
    temp: float
    source: str = "LibreHardwareMonitor"


LHM_URL = "http://127.0.0.1:8085/data.json"  # 예전 이름 (지금은 lhm_hosts()의 주소들을 차례로)
_lhm_retry = 0.0
# 마지막으로 물어본 결과: ok | retry(한두 번 안 받음, 곧 다시) | server_off(웹 서버 안 받음) | no_cpu(받았는데 CPU 온도 없음)
lhm_state = "server_off"


def _num(v) -> float | None:
    import re

    m = re.search(r"-?\d+(?:[.,]\d+)?", str(v or ""))
    return float(m.group(0).replace(",", ".")) if m else None


def parse_lhm(data: dict) -> CPUTemp | None:
    """LibreHardwareMonitor data.json에서 CPU 온도(패키지·Tctl 우선, 없으면 가장 높은 코어)를 찾는다."""
    best: dict[str, tuple[float, str]] = {}

    def walk(node, hw_name="", in_cpu=False):
        img = str(node.get("ImageURL", "")).lower()
        text = str(node.get("Text", ""))
        if "cpu" in img and node.get("Children"):
            hw_name, in_cpu = text, True
        sid = str(node.get("SensorId", "")).lower()
        is_temp = node.get("Type") == "Temperature" or "/temperature/" in sid or str(node.get("Value", "")).endswith("°C")
        cpu_sensor = ("cpu/" in sid) if sid else in_cpu
        if is_temp and cpu_sensor and not node.get("Children"):
            v = _num(node.get("Value"))
            if v is not None and 0 < v < 130:
                low = text.lower()
                rank = "pkg" if ("package" in low or "tctl" in low or "tdie" in low) else \
                    ("max" if "max" in low else "core")
                if v > best.get(rank, (-1, ""))[0]:
                    best[rank] = (v, hw_name or "CPU")
        for ch in node.get("Children") or []:
            if isinstance(ch, dict):
                walk(ch, hw_name, in_cpu)

    walk(data)
    for rank in ("pkg", "max", "core"):
        if rank in best:
            v, name = best[rank]
            return CPUTemp(name=name, temp=v)
    return None


_lhm_hosts: list[str] | None = None
LHM_PORT = 8085


def lhm_hosts() -> list[str]:
    """물어볼 주소: 127.0.0.1 먼저, 그다음 이 PC의 IP들.

    LibreHardwareMonitor의 웹 서버 주소 칸에 127.0.0.1이 없고 'PC의 IP'나 0.0.0.0만 고를 수 있어서(0.13.3),
    PC의 IP를 골라도 읽히게 한다. 마지막으로 된 주소를 맨 앞에 둔다.
    """
    global _lhm_hosts
    if _lhm_hosts is None:
        hosts = ["127.0.0.1"]
        try:
            import socket

            for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
                if ip not in hosts and not ip.startswith(("169.254.", "127.")):
                    hosts.append(ip)
        except OSError:
            pass
        _lhm_hosts = hosts[:5]
    return _lhm_hosts


_lock = threading.Lock()
_lhm_fails = 0
_last: tuple[float, CPUTemp] | None = None  # (읽은 때, 값)
ct_state = "none"  # Core Temp: ok | none(꺼져 있음) | denied(켜져 있는데 못 읽음) | no_cpu(온도가 없음)
LHM_TIMEOUT, LHM_TIMEOUT_NEW = 2.0, 0.5  # 되던 주소는 넉넉히, 처음 묻는 주소는 짧게
LHM_FAILS = 3  # 이만큼 이어서 안 될 때만 '안 닿아요'
HOLD_SECONDS = 60  # 잠깐 안 읽힐 때 마지막 값을 보여 주는 시간


def cpu_temp(lhm_running: bool | None = None) -> CPUTemp | None:
    """CPU 온도: Core Temp(메모리에서 바로) → LibreHardwareMonitor(원격 웹 서버). 둘 다 안 되면 None.

    1.11.0: LibreHardwareMonitor가 바빠서 한 번 늦게 답하면 30초 동안 '웹 서버에 안 닿아요'로 나왔다. 이제 되던 주소는
    2초까지 기다리고, 잠깐 안 되면 마지막 값을 그대로 보여 주면서 5초 뒤에 다시 묻고, 세 번 이어서 안 될 때만 알린다."""
    global _lhm_retry, _lhm_fails, lhm_state, ct_state, _last
    from bangju.core import coretemp

    with _lock:  # 화면과 모아가 같은 때 물을 수 있다
        try:
            got, ct_state = coretemp.temperature()
        except Exception:  # noqa: BLE001 - 온도 하나 때문에 PC 상태 전체가 안 보이면 안 된다
            got, ct_state = None, "none"
        if got:
            _last = (time.time(), CPUTemp(name=got[0], temp=got[1], source="Core Temp"))
            return _last[1]
        if lhm_running is False:  # 꺼져 있는 것이 확실하면 묻지 않는다
            _last, _lhm_retry, _lhm_fails, lhm_state = None, 0.0, 0, "server_off"
            return None
        if time.time() < _lhm_retry:
            return _held()
        data = _ask_lhm()
        if data is None:
            _lhm_fails += 1
            down = _lhm_fails >= LHM_FAILS
            _lhm_retry = time.time() + (30 if down else 5)
            lhm_state = "server_off" if down else "retry"
            return _held()
        _lhm_fails = 0
        t = parse_lhm(data) if isinstance(data, dict) else None
        if t is None:
            _last = None
            _lhm_retry = time.time() + 30
            lhm_state = "no_cpu"
        else:
            _last = (time.time(), t)
            lhm_state = "ok"
        return t


def _held() -> CPUTemp | None:
    return _last[1] if _last and time.time() - _last[0] < HOLD_SECONDS and lhm_state != "no_cpu" else None


_lhm_good = ""  # 마지막으로 된 주소


def _ask_lhm():
    """data.json 내용 (어느 주소도 안 받으면 None)."""
    global _lhm_good
    import json
    import urllib.request

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # 이 PC 안: 프록시 안 거침
    hosts = lhm_hosts()
    for host in list(hosts):
        try:
            with opener.open(f"http://{host}:{LHM_PORT}/data.json",
                             timeout=LHM_TIMEOUT if host == _lhm_good else LHM_TIMEOUT_NEW) as r:
                data = json.loads(r.read(8_000_000).decode("utf-8", "replace"))
        except Exception:  # noqa: BLE001 - 이 주소는 안 받음 → 다음 주소
            continue
        _lhm_good = host
        if host != hosts[0]:  # 된 주소를 다음부터 먼저 묻는다
            hosts.remove(host)
            hosts.insert(0, host)
        return data
    return None


def pawnio_installed() -> bool:
    """PawnIO 드라이버(LibreHardwareMonitor가 CPU 온도를 읽는 데 씀)가 깔려 있나 — 읽기만."""
    if os.name != "nt":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\PawnIO"):
            return True
    except OSError:
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        return os.path.exists(os.path.join(pf, "PawnIO", "PawnIO.sys"))


def lhm_hint(running: bool, coretemp_running: bool = False) -> str:
    """CPU 온도가 안 나올 때 무엇을 하면 되는지 한 줄 (나오면 '')."""
    if ct_state == "ok":
        return ""
    if coretemp_running or ct_state in ("denied", "no_cpu"):
        if ct_state == "no_cpu":
            return "CPU 온도: Core Temp는 켜져 있는데 온도가 없어요 → Core Temp 창에 온도가 보이는지 봐 주세요"
        return ("CPU 온도: Core Temp는 켜져 있는데 값을 못 읽었어요 → Core Temp의 Options → Settings → Advanced에서 "
                "Enable global shared memory(SNMP)에 체크하고 껐다 켜 주세요")
    if lhm_state == "ok":
        return ""
    if not running:
        return ("CPU 온도: Core Temp(추천)나 LibreHardwareMonitor가 꺼져 있어요(켜 두면 보여요). 자동으로 켜지게 하려면 "
                "Core Temp는 Options → Settings → Start Core Temp with Windows, "
                "LibreHardwareMonitor는 Options → Run On Windows Startup에 체크하세요")
    if lhm_state == "retry":
        return "CPU 온도: LibreHardwareMonitor에 다시 묻는 중이에요…"
    if lhm_state == "server_off":
        return ("CPU 온도: LibreHardwareMonitor는 켜져 있는데 웹 서버에 안 닿아요 → Options → Remote Web Server → "
                "Set Port에서 0.0.0.0(또는 이 PC의 IP) · 포트 8085로 두고, 메뉴에서 Run에 체크. "
                "자꾸 끊기면 웹 서버를 안 쓰는 Core Temp로 바꿔 보세요")
    if not pawnio_installed():
        return "CPU 온도: LibreHardwareMonitor에 CPU 온도가 없어요 → PawnIO 드라이버를 깔아야 해요"
    return "CPU 온도: LibreHardwareMonitor에 CPU 온도가 없어요 → 관리자 권한으로 켰는지 봐 주세요"


# ---------- 경고 ----------
WARN, DANGER = "warn", "danger"


@dataclass
class Alert:
    key: str  # 같은 경고를 여러 번 알리지 않게
    level: str
    title: str
    text: str
    action: str = ""  # 'tasks' | 'usage' | 'end:<그룹 키>' 등 (화면이 버튼을 붙임)


@dataclass
class Snapshot:
    at: float
    mem: Memory
    cpu: float
    groups: list = field(default_factory=list)  # tasks.Group
    gpus: list[GPU] = field(default_factory=list)
    disk_free: int = 0
    disk_total: int = 0
    cpu_temp: CPUTemp | None = None
    lhm_running: bool = False
    coretemp_running: bool = False  # 1.11.0


def _gb(n: int) -> str:
    return f"{n / GB:.1f}GB"


def _top(groups, n=3, by="mem") -> str:
    tops = sorted(groups, key=lambda g: -(g.mem if by == "mem" else g.cpu))[:n]
    if by == "mem":
        return ", ".join(f"{g.name} {_gb(g.mem)}" for g in tops if g.mem > 0)
    return ", ".join(f"{g.name} {g.cpu:.0f}%" for g in tops if g.cpu >= 1)


class Checker:
    """시간에 따라 값을 모아 경고를 만든다 (CPU가 계속 높음·메모리가 계속 늘어남·응답 없음은 시간이 필요)."""

    CPU_HIGH, CPU_SECONDS = 90.0, 60
    LEAK_WINDOW, LEAK_GROW, LEAK_MIN = 600, 1.5 * GB, 2 * GB
    HUNG_SECONDS = 10
    DISK_WARN, DISK_DANGER = 10 * GB, 4 * GB
    CPU_HOT, CPU_DANGER, CPU_HOT_SECONDS = 95.0, 100.0, 60

    def __init__(self):
        self.cpu_high_since: float | None = None
        self.hist: dict[str, list[tuple[float, int]]] = {}
        self.hung_since: dict[str, float] = {}
        self.hot_since: float | None = None

    def check(self, s: Snapshot) -> list[Alert]:
        out: list[Alert] = []
        m = s.mem
        # 1. 메모리가 거의 다 참 → 버벅임
        if m.total:
            pct = m.used_pct
            if pct >= 85:
                lvl = DANGER if pct >= 93 else WARN
                out.append(Alert(
                    "ram", lvl, f"메모리가 {'거의 다' if lvl == DANGER else '많이'} 찼어요 ({pct:.0f}%)",
                    f"남은 메모리 {_gb(m.available)} / {_gb(m.total)}. 이대로면 느려지거나 버벅일 수 있어요."
                    + (f" 가장 많이 쓰는 것: {_top(s.groups)}." if s.groups else ""), "tasks"))
        # 2. 램 + 가상 메모리 한도(커밋)가 거의 참 → 튕김
        if m.commit_limit:
            cp = m.commit_pct
            if cp >= 85:
                lvl = DANGER if cp >= 95 else WARN
                out.append(Alert(
                    "commit", lvl, "프로그램이 튕길 수 있어요 (커밋됨이 한도에 가까움)",
                    f"커밋됨(램과 가상 메모리를 합친 한도 중 쓰기로 잡아 둔 양)이 한도의 {cp:.0f}%예요 "
                    f"({_gb(m.commit)} / {_gb(m.commit_limit)}). 다 쓰면 새로 여는 프로그램이나 게임이 갑자기 꺼질 수 있어요. "
                    "큰 프로그램을 저장하고 닫아 주세요.", "tasks"))
        # 3. 한 프로그램이 메모리를 계속 늘림 (새는 것)
        now = s.at
        live = set()
        for g in s.groups:
            live.add(g.key)
            h = self.hist.setdefault(g.key, [])
            h.append((now, g.mem))
            while h and now - h[0][0] > self.LEAK_WINDOW:
                h.pop(0)
            if len(h) >= 6 and now - h[0][0] >= self.LEAK_WINDOW * 0.8 and g.mem >= self.LEAK_MIN:
                grow = g.mem - h[0][1]
                rising = sum(1 for a, b in zip(h, h[1:]) if b[1] >= a[1]) >= (len(h) - 1) * 0.8
                if grow >= self.LEAK_GROW and rising:
                    mins = (now - h[0][0]) / 60
                    out.append(Alert(
                        f"leak:{g.key}", WARN, f"{g.name}이(가) 메모리를 계속 늘리고 있어요",
                        f"{mins:.0f}분 동안 +{_gb(grow)} (지금 {_gb(g.mem)}). 메모리가 새는 것 같아요. "
                        "저장한 뒤 껐다 켜면 돌아와요.", f"end:{g.key}"))
            if m.total and g.mem >= m.total * 0.5 and g.can_end:
                out.append(Alert(f"big:{g.key}", WARN, f"{g.name}이(가) 메모리를 절반 넘게 써요",
                                   f"{_gb(g.mem)} / 전체 {_gb(m.total)}.", f"end:{g.key}"))
        for k in list(self.hist):
            if k not in live:
                del self.hist[k]
        # 4. CPU가 오래 바쁨
        if s.cpu >= self.CPU_HIGH:
            if self.cpu_high_since is None:
                self.cpu_high_since = now
            if now - self.cpu_high_since >= self.CPU_SECONDS:
                top = _top(s.groups, by="cpu")
                out.append(Alert("cpu", WARN, f"CPU가 {int(now - self.cpu_high_since)}초 넘게 쉬지 못해요 ({s.cpu:.0f}%)",
                                   "버벅이거나 팬이 시끄러울 수 있어요." + (f" 가장 많이 쓰는 것: {top}." if top else ""),
                                   "tasks"))
        else:
            self.cpu_high_since = None
        # 5. 응답 없음
        hung_now = {g.key: g for g in s.groups if g.hung}
        for k in list(self.hung_since):
            if k not in hung_now:
                del self.hung_since[k]
        for k, g in hung_now.items():
            since = self.hung_since.setdefault(k, now)
            if now - since >= self.HUNG_SECONDS:
                out.append(Alert(f"hung:{k}", WARN, f"{g.name}이(가) 응답하지 않아요",
                                   f"{int(now - since)}초째 응답이 없어요. 조금 더 기다리거나 끝낼 수 있어요.", f"end:{k}"))
        # 6. 시스템 드라이브 남은 용량 (0.13.1: 비율 말고 남은 GB만 본다 — 업데이트·페이지 파일에 필요한 양이라서)
        if s.disk_total:
            free = s.disk_free
            if free < self.DISK_DANGER:
                lvl = DANGER
            elif free < self.DISK_WARN:
                lvl = WARN
            else:
                lvl = ""
            if lvl:
                d = system_drive().rstrip("\\/") or "/"
                out.append(Alert("disk", lvl, f"{d} 드라이브 남은 용량이 적어요 ({_gb(free)})",
                                   "윈도우 업데이트가 실패하거나, 페이지 파일이 못 늘어나서 프로그램이 튕길 수 있어요. "
                                   "[용량 보기]로 큰 것을 찾아 보세요.", "usage"))
        # 7. 그래픽카드
        for i, g in enumerate(s.gpus):
            if g.temp is not None and g.temp >= 83:
                lvl = DANGER if g.temp >= 90 else WARN
                out.append(Alert(f"gputemp{i}", lvl, f"그래픽카드가 뜨거워요 ({g.temp}°C)",
                                   f"{g.name}. 오래 이러면 성능이 떨어지거나(스로틀링) 꺼질 수 있어요. "
                                   "케이스 바람길·먼지·팬을 확인해 주세요.", "tasks"))
            if g.mem_total and g.mem_pct >= 95:
                out.append(Alert(f"vram{i}", WARN, f"그래픽카드 메모리가 꽉 찼어요 ({g.mem_pct:.0f}%)",
                                   f"{g.name} {_gb(g.mem_used)} / {_gb(g.mem_total)}. 게임·AI가 느려지거나 튕길 수 있어요. "
                                   "AI 모델이나 다른 게임을 닫아 보세요.", "tasks"))
        # 8. CPU 온도 (Core Temp·LibreHardwareMonitor가 있을 때만)
        t = s.cpu_temp
        if t is not None and t.temp >= self.CPU_HOT:
            if self.hot_since is None:
                self.hot_since = now
            if t.temp >= self.CPU_DANGER or now - self.hot_since >= self.CPU_HOT_SECONDS:
                lvl = DANGER if t.temp >= self.CPU_DANGER else WARN
                out.append(Alert("cputemp", lvl, f"CPU가 뜨거워요 ({t.temp:.0f}°C)",
                                 f"{t.name}. 이 온도면 CPU가 스스로 속도를 줄여요(스로틀링). 쿨러·써멀·먼지·케이스 바람길을 "
                                 "확인해 주세요.", "tasks"))
        else:
            self.hot_since = None
        out.sort(key=lambda w: 0 if w.level == DANGER else 1)
        return out


# ---------- 알림 간격 (0.13.1) ----------
KIND_NAMES = {
    "ram": "메모리 부족", "commit": "튕길 위험(커밋됨 한도)", "leak": "메모리가 계속 느는 프로그램",
    "big": "메모리를 절반 넘게 쓰는 프로그램", "cpu": "CPU가 오래 바쁨", "hung": "응답 없음",
    "disk": "드라이브 남은 용량", "gputemp": "그래픽카드 온도", "vram": "그래픽카드 메모리", "cputemp": "CPU 온도",
}
# 같은 종류의 경고를 다시 알리기까지 (초). 드라이브처럼 천천히 바뀌는 것은 하루에 한 번.
REPEAT = {"disk": 24 * 3600, "leak": 2 * 3600, "big": 2 * 3600}
REPEAT_DEFAULT = 30 * 60


def kind(key: str) -> str:
    """'leak:chrome.exe' → 'leak', 'gputemp0' → 'gputemp'."""
    return key.split(":", 1)[0].rstrip("0123456789")


class NotifyGate:
    """트레이 알림을 언제 띄울지: 종류별 간격, 위험해지면 바로, 끈 종류는 안 띄움. 다시 켜도 기억한다(파일)."""

    def __init__(self, path=None):
        self.path = path
        self.seen: dict[str, list] = {}  # 키 → [마지막으로 알린 때, 그때 단계]
        if path:
            try:
                import json

                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                self.seen = {k: list(v) for k, v in data.items() if isinstance(v, list) and len(v) == 2}
            except (OSError, ValueError):
                pass

    def pick(self, alerts: list[Alert], muted=(), now: float | None = None) -> list[Alert]:
        """지금 알릴 것 (급한 순서). 고른 것은 알린 것으로 기억한다."""
        now = time.time() if now is None else now
        muted = set(muted)
        out = []
        for a in alerts:
            if kind(a.key) in muted:
                continue
            last = self.seen.get(a.key)
            worse = last is not None and last[1] == WARN and a.level == DANGER
            if last is None or worse or now - last[0] >= REPEAT.get(kind(a.key), REPEAT_DEFAULT):
                out.append(a)
        for a in out:
            self.seen[a.key] = [now, a.level]
        # 오래된 기억은 버린다 (하루 넘게 안 나온 것)
        self.seen = {k: v for k, v in self.seen.items() if now - v[0] < 2 * 24 * 3600}
        if out:
            self.save()
        return out

    def save(self):
        if not self.path:
            return
        try:
            import json
            import os

            tmp = str(self.path) + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.seen, f)
            os.replace(tmp, self.path)
        except OSError:
            pass


def take(sampler=None, details: bool = True) -> Snapshot:
    """한 번 재기 (tasks.Sampler가 있으면 프로그램 목록도)."""
    from bangju.core import coretemp, tasks

    groups = sampler.sample(details) if sampler is not None else []
    free, total = drive_free()
    names = [g.exe_name.lower() for g in groups]
    running = any(n.startswith("librehardwaremonitor") for n in names)
    return Snapshot(at=time.time(), mem=memory(), cpu=tasks.total_cpu(), groups=groups, gpus=gpus(),
                    disk_free=free, disk_total=total, cpu_temp=cpu_temp(running if groups else None),
                    lhm_running=running, coretemp_running=any(n in coretemp.EXES for n in names))
