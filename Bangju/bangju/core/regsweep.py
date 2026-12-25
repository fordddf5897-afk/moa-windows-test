"""레지스트리 전체에서 남은 흔적 찾기 (1.8.0) — 이름을 몰라도, '가리키는 폴더·파일이 이미 없는' 것만 모은다.

regclean.find 는 이름으로 찾는다. 여기서는 이름 대신 **적혀 있는 자리가 정말 없는지**가 근거다. 그래서
- 자리가 안 적힌 것은 내밀지 않는다(없어졌는지 알 수 없다).
- 드라이브가 빠져 있거나(USB·외장), 권한이 없거나, 네트워크·윈도우 폴더면 '알 수 없음'으로 두고 건너뛴다.
- 확실(high, 화면에서 미리 체크)은 설치 목록·MSI 등록·App Paths·시작 프로그램에서만 나온다.
  프로그램 설정(Software)은 옮겨 놓은 것일 수도 있어 늘 medium 이하 — 사람이 보고 고른다.
- 제거 프로그램이 아직 있으면 medium: 먼저 정식으로 제거해 보는 게 낫다.
찾기는 읽기만 한다. 지우기·되돌리기는 regclean.moves → journal 로 같다.
"""

from __future__ import annotations

import os
import re
from typing import Callable

from bangju.core import programs, regtool
from bangju.core.regclean import APP_PATHS, MSI_ROOTS, SOFTWARE, TOO_WIDE, USERDATA, Part, Result, Trace, _msi, _UNITY, packed_guid
from bangju.core.scanner import Cancelled

_ABS = re.compile(r"^[A-Za-z]:[\\/]")
# 설치 자리를 적는 값 이름 (그 밖의 경로 — 최근에 연 파일, 저장 폴더 — 는 근거로 쓰지 않는다)
_WHERE = re.compile(r"^(?:|(?:app(?:lication)?|install(?:ed|ation)?|program|game|exe(?:cutable)?|root|base|home|target)?[ _-]?"
                    r"(?:path|dir|directory|folder|location|root)|install(?:ed)?(?:to|in)|exe|target ?dir|main ?exe)$", re.IGNORECASE)
_VERSION = re.compile(r"^(?:v|ver|version)?[ ._]?\d+(?:[._]\d+)*\w{0,3}$|^currentversion$|^(?:setup|install|settings|capabilities)$", re.IGNORECASE)
State = Callable[[str], "bool | None"]


def state(path: str) -> bool | None:
    """True 있음 · False 정말 없음 · None 알 수 없음(드라이브가 빠짐·권한 없음·네트워크·윈도우 폴더)."""
    p = os.path.expandvars((path or "").strip().strip('"')).rstrip("\\/ ")
    if not _ABS.match(p) or "%" in p or len(p) <= 3:
        return None
    win = os.environ.get("WINDIR", "C:\\Windows")
    if p.lower().startswith(win.lower().rstrip("\\") + "\\") or "\\windowsapps\\" in p.lower():
        return None  # 32비트 프로그램에는 System32 가 다른 폴더로 보인다 · 스토어 앱은 윈도우가 맡는다
    try:
        os.stat(programs.winfs.long_path(p))
        return True
    except (FileNotFoundError, NotADirectoryError):
        try:
            os.stat(p[:3])  # 드라이브 자체가 있나
            return False
        except OSError:
            return None
    except (OSError, ValueError):
        return None


def _paths_of(values: dict[str, object]) -> list[str]:
    """설치 자리로 보이는 값들의 경로."""
    out = []
    for n, v in values.items():
        if isinstance(v, str) and _WHERE.match(str(n).strip()):
            p = v.strip().strip('"')
            m = re.match(r"^(.+?\.exe)\b", p, re.IGNORECASE)
            p = (m.group(1) if m else p).strip('" ').rstrip("\\/;")
            if _ABS.match(p) and not re.search(r'[<>|?*"]', p):
                out.append(p)
    return out


def find_all(reg: regtool.RegistryReader, *, look: State = state, cancel: Callable[[], bool] = lambda: False,
             progress: Callable[[str], None] = lambda s: None) -> Result:
    res = Result()
    away: dict[str, int] = {}  # 빠져 있는 드라이브 → 건너뛴 수

    def check():
        if cancel():
            raise Cancelled()

    def see(p: str) -> bool | None:
        s = look(p) if p else None
        if s is None and p and _ABS.match(p) and look(p[:3] + "Windows-아무거나") is None:
            away[p[:2].upper()] = away.get(p[:2].upper(), 0) + 1
        return s

    # ----- 지금 깔린 것 (이름·MSI 번호)
    progress("설치 목록을 보는 중…")
    items = programs.read_programs(reg, every=True)
    msi_known: dict[str, str] = {}  # 번호 → 깔린 자리
    for sid in reg.subkeys(USERDATA):
        for code in reg.subkeys(f"{USERDATA}\\{sid}\\Products"):
            check()
            v = reg.values(f"{USERDATA}\\{sid}\\Products\\{code}\\InstallProperties")
            msi_known[code.upper()] = str(v.get("InstallLocation") or "").strip().strip('"')
    alive_names, alive_pubs, gone_codes = set(), set(), {}
    for p in items:
        check()
        code = packed_guid(p.msi_code) if p.msi_code else ""
        exe = programs.exe_from_command(p.uninstall or p.quiet_uninstall)
        by_msi = "msiexec" in exe.lower() or p.msi
        d = (p.location or "").strip().strip('"').rstrip("\\/")
        dir_ = see(d) if d else None
        tool = None if by_msi or not _ABS.match(exe or "") else see(exe)
        if dir_ is False and code and code in msi_known:
            gone_codes[code] = p  # MSI 등록과 한 줄로 묶는다
            continue
        why, conf = "", ""
        if dir_ is False and tool is not True:
            conf, why = "high", "깔렸던 폴더가 이미 없는데 설치 목록에 이름만 남았어요"
        elif dir_ is False:
            conf, why = "medium", "깔렸던 폴더는 없지만 제거 프로그램은 있어요. 먼저 [설치된 프로그램]에서 제거해 보세요"
        elif dir_ is None and not d and tool is False:
            up = see(exe.replace("/", "\\").rpartition("\\")[0])
            shared = re.search(r"\\package cache\\|\\installshield installation information\\|\\programdata\\", exe, re.IGNORECASE)
            if up is False and not shared:
                conf, why = "high", "제거 프로그램이 있던 폴더가 이미 없어요"
            else:
                conf, why = "low", "제거 프로그램만 없어요. 프로그램은 아직 쓰고 있을 수 있어요"
        elif by_msi and code and code not in msi_known and not d:
            conf, why = "medium", "설치 등록은 없고 목록에 이름만 있어요. 눌러도 제거가 안 되는 것일 수 있어요"
        if conf and p.system_component and conf == "high":
            conf = "medium"  # 목록에 안 보이게 숨긴 부품: 다른 프로그램이 같이 쓸 수 있다
        if conf:
            res.traces.append(Trace("uninstall", p.key, p.name, conf, why, [Part(p.key)]))
        else:
            alive_names.add(programs.name_key(p.name))
            alive_pubs.add(programs.publisher_key(p.publisher))
    alive_names.discard("")
    alive_pubs.discard("")

    # ----- MSI 설치 등록 (제품마다 한 줄, 설치 목록의 이름까지 같이)
    progress("MSI 설치 등록을 보는 중…")
    for code, where in msi_known.items():
        if code not in gone_codes and where and see(where) is False:
            gone_codes[code] = None
    if gone_codes:
        for t in _msi(reg, lambda _n: "", set(gone_codes), check):
            code = t.key.rsplit("\\", 1)[-1].upper()
            p = gone_codes.get(code)
            v = next((x for x in (reg.values(q.key + "\\InstallProperties") for q in t.parts if q.value is None and "\\UserData\\" in q.key) if x), {})
            pkg = str(v.get("LocalPackage") or "")
            can_remove = bool(pkg) and os.path.exists(programs.winfs.long_path(pkg)) if look is state else look(pkg) is True
            t.name = (p.name if p else "") or t.name or str(v.get("DisplayName") or code)
            if p:
                t.parts.insert(0, Part(p.key))
            t.confidence = "medium" if can_remove or (p and p.system_component) else "high"
            t.reason = ("깔린 폴더가 없는데 윈도우는 깔려 있다고 기억해요. 먼저 [설치된 프로그램]에서 제거해 보세요" if can_remove
                        else "깔린 폴더도, 지우는 데 쓸 설치 파일도 없는데 윈도우는 깔려 있다고 기억해요. 다시 깔 때 걸리는 이유예요")
            res.traces.append(t)
    known = set(msi_known)
    lost = {c for base, _u in MSI_ROOTS for c in (x.upper() for x in reg.subkeys(base + "\\Products")) if c not in known}
    if lost and known:  # 설치 정보(UserData)는 없는데 제품 등록만 남은 것
        for t in _msi(reg, lambda _n: "", lost, check):
            t.name = t.name or t.key.rsplit("\\", 1)[-1]
            t.confidence, t.reason = "medium", "설치 정보는 없고 제품 등록만 남았어요. 다시 깔 때 걸릴 수 있어요"
            res.traces.append(t)

    # ----- App Paths · 시작 프로그램
    progress("실행 파일 경로·시작 프로그램을 보는 중…")
    for root in APP_PATHS:
        check()
        for sub in reg.subkeys(root):
            key = f"{root}\\{sub}"
            exe = programs.exe_from_command(str(reg.values(key).get("") or ""))
            if regtool.is_one_program(key) and see(exe) is False:
                res.traces.append(Trace("apppath", key, sub, "high", "가리키는 실행 파일이 이미 없어요", [Part(key)]))
    for run in programs.RUN_KEYS:
        for vname, data in reg.values(run).items():
            exe = programs.exe_from_command(data) if isinstance(data, str) else ""
            if see(exe) is False:
                res.traces.append(Trace("run", run, vname, "high", "윈도우를 켤 때 실행하라고 적혀 있는데 실행 파일이 없어요", [Part(run, vname)]))

    # ----- 프로그램 설정 (늘 사람이 고른다)
    for root in SOFTWARE:
        progress(f"{root} 을 보는 중…")
        kind = "vstore" if "VirtualStore" in root else "software"
        for sub in reg.subkeys(root):
            check()
            key = f"{root}\\{sub}"
            if regtool.is_protected(key) or programs.name_key(sub) in TOO_WIDE:
                continue
            kids = reg.subkeys(key)
            hits = []
            for sub2 in kids:
                key2 = f"{key}\\{sub2}"
                if regtool.is_protected(key2) or programs.name_key(sub2) in alive_names:
                    continue
                got = _dead(reg, key2, see, depth=2)
                if got:
                    # 회사\프로그램. 버전 번호 키면 회사 키가 프로그램 이름이다
                    hits.append((key2, sub if _VERSION.match(sub2) else f"{sub}\\{sub2}", got))
            own = _paths_of(reg.values(key))
            mine = programs.name_key(sub) in alive_names or programs.publisher_key(sub) in alive_pubs
            if own and not mine and all(see(p) is False for p in own) and not any(_alive(reg, f"{key}\\{k}", see) for k in kids):
                hits = [(key, sub, own)]  # 프로그램 키 통째로
            for k, name, ps in hits:
                save = any(_UNITY.search(str(n)) for n in reg.values(k))
                res.traces.append(Trace(kind, k, name, "low" if save or mine else "medium",
                                        ("⚠ 유니티 게임의 설정이에요. 세이브가 여기 들어 있는 게임도 있어요 · " if save else "")
                                        + f"적혀 있는 설치 폴더가 없어요: {ps[0]}" + (" · 같은 회사 프로그램은 아직 깔려 있어요" if mine else ""),
                                        [Part(k)], save=save))

    order = {"high": 0, "medium": 1, "low": 2}
    seen, out = set(), []
    for t in sorted(res.traces, key=lambda t: (order[t.confidence], t.what, t.name.lower(), t.key.lower())):
        k = (t.key.lower(), tuple((p.value or "").lower() for p in t.parts))
        if k not in seen:
            seen.add(k)
            out.append(t)
    res.traces = out
    res.skipped = [f"{d} 드라이브가 연결돼 있지 않아서 {n}개는 그대로 뒀어요" for d, n in sorted(away.items())]
    return res


def _dead(reg, key: str, see: State, depth: int) -> list[str]:
    """이 키(와 바로 아래 몇 개)에 적힌 설치 자리가 하나 이상 있고 모두 없을 때만 그 자리들."""
    ps = _paths_of(reg.values(key))
    if depth > 1:
        for s in reg.subkeys(key)[:20]:
            ps += _paths_of(reg.values(f"{key}\\{s}"))
    return ps if ps and all(see(p) is False for p in ps) else []


def _alive(reg, key: str, see: State) -> bool:
    return any(see(p) is not False for p in _paths_of(reg.values(key)))
