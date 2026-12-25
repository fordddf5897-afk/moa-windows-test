"""탐색기 오른쪽 클릭 메뉴에 '방주' 넣기·빼기.

- 기본은 꺼져 있다. 설정에서 켜면 현재 사용자 레지스트리(HKCU\\Software\\Classes) 세 곳에만 쓴다.
  - 폴더를 오른쪽 클릭: Directory\\shell\\Bangju
  - 폴더 안 빈 곳을 오른쪽 클릭: Directory\\Background\\shell\\Bangju
  - 파일(하나 또는 여러 개)을 오른쪽 클릭: *\\shell\\Bangju — MultiSelectModel=Player라서 15개가 넘어도 보인다.
    윈도우는 고른 파일마다 명령을 한 번씩 실행하는데, quicksend가 떠 있는 창에 가볍게 넘겨서 한 목록에 모인다.
  관리자 권한이 필요 없고, 끄면 이 키들을 통째로 지운다. 다른 프로그램의 메뉴는 건드리지 않는다.
- '방주' 아래에 하위 메뉴(MUIVerb + SubCommands="" + shell\\…)를 둔다. 윈도우 11에서는
  '더 많은 옵션 표시'(Shift+F10) 안에 보인다.
- 메뉴를 누르면 'main.py --unwrap "폴더"'처럼 앱을 켠다. 이미 켜져 있으면 그 창이 폴더를 이어받는다.
- 백신 오탐을 피하려고 셸 확장 DLL·COM 등록 없이, 윈도우가 기본으로 지원하는 정적 메뉴 항목만 쓴다.
"""

from __future__ import annotations

import os
import subprocess

from bangju.core import watchctl

BASES = (r"Software\Classes\Directory\shell", r"Software\Classes\Directory\Background\shell",
         r"Software\Classes\*\shell")
KEY_NAME = "Bangju"
MENU_TITLE = "방주"
MENU_VERSION = "6"  # 메뉴 항목이 바뀌면 올린다 (켤 때 알아서 다시 씀). 2 = 0.9.0 사진 정리, 6 = 1.0 이름 '방주'

# (키 이름 — 메뉴 순서가 이름순이라 숫자를 붙임, 인자, 보이는 글자)
FOLDER_ITEMS = [
    ("1unwrap", "unwrap", "이 폴더 풀기 (안의 내용을 바깥으로)"),
    ("2unwrapin", "unwrap-in", "이 폴더의 하위 폴더 풀기…"),
    ("3usage", "usage", "용량 보기"),
    ("4dup", "dup", "중복 찾기"),
    ("5junk", "junk", "빈 폴더·찌꺼기 찾기"),
    ("6photos", "photos", "사진 고르기 (연사)"),
    ("7rename", "rename-in", "이 폴더 파일 이름 한꺼번에 바꾸기"),
    ("8convert", "convert", "이 폴더 파일 변환 (사진·영상 형식)"),
]
BACKGROUND_ITEMS = [
    ("1unwrapin", "unwrap-in", "여기 있는 하위 폴더 풀기…"),
    ("3usage", "usage", "이 폴더 용량 보기"),
    ("4dup", "dup", "이 폴더에서 중복 찾기"),
    ("5junk", "junk", "이 폴더에서 빈 폴더·찌꺼기 찾기"),
    ("6photos", "photos", "이 폴더 사진 고르기 (연사)"),
    ("7rename", "rename-in", "여기 있는 파일 이름 한꺼번에 바꾸기"),
    ("8convert", "convert", "여기 있는 파일 변환 (사진·영상 형식)"),
]
FILE_ITEMS = [  # 파일을 하나 또는 여러 개 골랐을 때 (고른 파일이 모두 한 목록에 들어간다)
    ("1rename", "rename", "이름 한꺼번에 바꾸기"),
    ("2convert", "convert", "파일 변환 (형식·크기 바꾸기)"),
]


def app_command() -> list[str]:
    """본 앱을 켜는 명령 (다운로드 알림용 '--watch' 없이)."""
    cmd, _cwd = watchctl.launch_command()
    return [c for c in cmd if c != "--watch"]


def command_for(action: str, placeholder: str) -> str:
    # %1·%V는 탐색기가 바꿔 넣으므로 직접 따옴표로 감싼다 (list2cmdline은 빈칸이 없으면 감싸지 않는다)
    return subprocess.list2cmdline(app_command()) + f' --{action} "{placeholder}"'


def entries() -> dict[str, dict]:
    """{레지스트리 경로: {"title":…, "items": [(키, 명령, 글자)]}}"""
    out = {}
    for base, items, ph in ((BASES[0], FOLDER_ITEMS, "%1"), (BASES[1], BACKGROUND_ITEMS, "%V"),
                            (BASES[2], FILE_ITEMS, "%1")):
        out[base + "\\" + KEY_NAME] = {
            "title": MENU_TITLE,
            "items": [(key, command_for(action, ph), label) for key, action, label in items],
            "multi": base == BASES[2],
        }
    return out


def _winreg():
    import winreg

    return winreg


def _delete_tree(root, path: str) -> None:
    winreg = _winreg()
    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_READ | winreg.KEY_WRITE) as h:
            while True:
                try:
                    sub = winreg.EnumKey(h, 0)
                except OSError:
                    break
                _delete_tree(root, path + "\\" + sub)
    except FileNotFoundError:
        return
    winreg.DeleteKey(root, path)


def register() -> str | None:
    """메뉴를 넣는다. 문제가 있으면 오류 문장."""
    if os.name != "nt":
        return "윈도우에서만 쓸 수 있어요."
    winreg = _winreg()
    hk = winreg.HKEY_CURRENT_USER
    try:
        for path, spec in entries().items():
            _delete_tree(hk, path)  # 예전 항목이 남지 않게 새로 쓴다
            with winreg.CreateKey(hk, path) as h:
                winreg.SetValueEx(h, "MUIVerb", 0, winreg.REG_SZ, spec["title"])
                winreg.SetValueEx(h, "SubCommands", 0, winreg.REG_SZ, "")
                winreg.SetValueEx(h, "BangjuMenuVersion", 0, winreg.REG_SZ, MENU_VERSION)
                if spec.get("multi"):
                    winreg.SetValueEx(h, "MultiSelectModel", 0, winreg.REG_SZ, "Player")
            for key, cmd, label in spec["items"]:
                with winreg.CreateKey(hk, f"{path}\\shell\\{key}") as h:
                    winreg.SetValueEx(h, "MUIVerb", 0, winreg.REG_SZ, label)
                    if spec.get("multi"):
                        winreg.SetValueEx(h, "MultiSelectModel", 0, winreg.REG_SZ, "Player")
                with winreg.CreateKey(hk, f"{path}\\shell\\{key}\\command") as h:
                    winreg.SetValueEx(h, "", 0, winreg.REG_SZ, cmd)
        return None
    except OSError as e:
        return f"탐색기 메뉴를 넣지 못했어요 ({e.strerror or e}). 백신이 막았을 수 있어요."


def unregister() -> str | None:
    if os.name != "nt":
        return None
    winreg = _winreg()
    try:
        for path in entries():
            _delete_tree(winreg.HKEY_CURRENT_USER, path)
        return None
    except OSError as e:
        return f"탐색기 메뉴를 빼지 못했어요 ({e.strerror or e})."


def registered_command() -> str | None:
    """지금 등록된 첫 항목의 명령 (없으면 None)."""
    if os.name != "nt":
        return None
    winreg = _winreg()
    path, spec = next(iter(entries().items()))
    key = spec["items"][0][0]
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"{path}\\shell\\{key}\\command") as h:
            return str(winreg.QueryValueEx(h, "")[0])
    except OSError:
        return None


def is_registered() -> bool:
    return registered_command() is not None


def refresh_if_registered() -> None:
    """켜져 있는데 앱 위치가 바뀌었으면(폴더를 옮김, exe로 바꿈) 새 경로로 다시 쓴다."""
    have = registered_command()
    if have is None:
        return
    want = next(iter(entries().values()))["items"][0][1]
    if have != want or _registered_version() != MENU_VERSION:
        register()


def _registered_version() -> str:
    winreg = _winreg()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, next(iter(entries()))) as h:
            return str(winreg.QueryValueEx(h, "BangjuMenuVersion")[0])
    except OSError:
        return ""


# ---------- 윈도우 11: '더 많은 옵션 표시'를 누르지 않아도 예전 메뉴 바로 보기 ----------
# 윈도우 11의 새 메뉴에는 서명된 앱 패키지(+ 전용 DLL)만 들어갈 수 있다 (Bitdefender·MEGA·반디집처럼).
# 방주는 서명 인증서·DLL 없이 가는 원칙이라, 대신 윈도우 11이 처음부터 예전(전체) 메뉴를 보여 주게
# 바꾸는 .reg 파일을 만들어 준다. 레지스트리를 앱이 직접 고치지 않는 이유: COM 등록(CLSID) 아래를 프로그램이
# 고치는 건 백신이 의심하는 동작이라, 사용자가 파일을 두 번 눌러 윈도우의 확인 창을 거쳐 넣게 한다.
CLASSIC_MENU_CLSIDS = (
    "{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}",  # 오래 써 온 방법
    "{51668040-5e31-4023-bbe3-149163bd80f1}",  # 2026년 11월 업데이트(KB5132061)로 바뀐 메뉴용으로 알려진 방법
)
CLASSIC_ON_NAME = "예전 메뉴로 바꾸기.reg"
CLASSIC_OFF_NAME = "새 메뉴로 되돌리기.reg"
CLASSIC_README = "읽어 주세요.txt"


def classic_menu_files(folder: str) -> str:
    """folder 안에 .reg 두 개와 설명 파일을 만들고 folder를 돌려준다."""
    os.makedirs(folder, exist_ok=True)
    on = ["Windows Registry Editor Version 5.00", ""]
    off = ["Windows Registry Editor Version 5.00", ""]
    for c in CLASSIC_MENU_CLSIDS:
        on += [f"[HKEY_CURRENT_USER\\Software\\Classes\\CLSID\\{c}\\InprocServer32]", '@=""', ""]
        off += [f"[-HKEY_CURRENT_USER\\Software\\Classes\\CLSID\\{c}]", ""]
    for name, lines in ((CLASSIC_ON_NAME, on), (CLASSIC_OFF_NAME, off)):
        with open(os.path.join(folder, name), "w", encoding="utf-16", newline="\r\n") as f:
            f.write("\n".join(lines) + "\n")
    readme = (
        "윈도우 11에서 오른쪽 클릭하면 '더 많은 옵션 표시'를 누르지 않아도 예전(전체) 메뉴가 바로 나오게 하는 파일이에요.\n"
        "방주 메뉴도 처음부터 보여요.\n\n"
        f"1. '{CLASSIC_ON_NAME}' 파일을 두 번 눌러요. 윈도우가 정말 추가할지 물으면 [예].\n"
        "2. 작업 관리자(Ctrl+Shift+Esc) → 'Windows 탐색기'를 오른쪽 클릭 → [다시 시작].\n"
        "   그래도 그대로면 PC를 다시 시작해요.\n\n"
        f"원래대로 돌리려면 '{CLASSIC_OFF_NAME}' 파일을 두 번 누르고 같은 방법으로 다시 시작해요.\n\n"
        "- 현재 사용자 설정(HKEY_CURRENT_USER)만 바꿔요. 관리자 권한은 필요 없어요.\n"
        "- 다른 프로그램(Bitdefender, MEGA, 반디집 등) 메뉴도 예전 모양으로 보여요.\n"
        "- 윈도우 업데이트로 이 방법이 막힐 수 있어요. 그때는 Shift를 누른 채 오른쪽 클릭하면 예전 메뉴가 바로 떠요.\n"
    )
    with open(os.path.join(folder, CLASSIC_README), "w", encoding="utf-8-sig") as f:
        f.write(readme)
    return folder


def classic_menu_on() -> bool:
    """예전 메뉴로 바꿔 둔 상태인지 (첫 번째 방법의 키가 있는지)."""
    if os.name != "nt":
        return False
    winreg = _winreg()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            f"Software\\Classes\\CLSID\\{CLASSIC_MENU_CLSIDS[0]}\\InprocServer32"):
            return True
    except OSError:
        return False
