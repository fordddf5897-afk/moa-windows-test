"""설정·규칙 내보내기/가져오기 (여러 PC에서 같은 설정 쓰기).

- 내보내기: settings.json(이 PC에서만 의미 있는 값은 뺌)과 rules.yaml을 zip 하나로 묶는다.
  - 빼는 값: AI API 키(이 PC·이 사용자만 풀 수 있게 암호화돼 있어 다른 PC에서는 못 씀), 창 크기·위치,
    마지막 탭 같은 화면 상태.
  - 다운로드 알림 켜짐·윈도우 시작 등록(watch.json), 캐시·기록(DB)은 PC마다 달라서 넣지 않는다.
- 가져오기: 지금 파일을 '설정 백업\\<시각>' 폴더에 먼저 복사해 두고 덮어쓴다 (되돌릴 수 있게).
"""

from __future__ import annotations

import json
import os
import shutil
import zipfile
from dataclasses import dataclass, field, fields
from datetime import datetime

from bangju import APP_ID, VERSION
from bangju.core import rules
from bangju.paths import app_data_dir
from bangju.settings import Settings

PC_ONLY = {"ai_key", "window_geometry", "splitter_sizes", "last_tab", "show_side"}
FOLDER_KEYS = ["scan_folders", "protected_folders", "preferred_folders", "usage_roots", "game_folders",
               "watch_folders", "watch_compare_folders", "junk_folders"]
MANIFEST = "bangju-export.json"
SETTINGS_NAME = "settings.json"
RULES_NAME = "rules.yaml"


class BackupError(Exception):
    pass


def default_name() -> str:
    pc = os.environ.get("COMPUTERNAME", "")
    return f"방주-설정-{datetime.now():%Y%m%d}" + (f"-{pc}" if pc else "") + ".zip"


def export_settings(zip_path: str, s: Settings) -> list[str]:
    """zip을 만들고, 넣은 것 목록을 돌려준다."""
    data = {f.name: getattr(s, f.name) for f in fields(Settings) if f.name not in PC_ONLY}
    manifest = {"app": APP_ID, "version": VERSION, "created": datetime.now().isoformat(timespec="seconds"),
                "computer": os.environ.get("COMPUTERNAME", "")}
    put = ["설정"]
    tmp = zip_path + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=2))
        z.writestr(SETTINGS_NAME, json.dumps(data, ensure_ascii=False, indent=2))
        if os.path.exists(rules.rules_path()):
            z.write(rules.rules_path(), RULES_NAME)
            put.append("자동 분류 기준")
    os.replace(tmp, zip_path)
    return put


@dataclass
class Package:
    manifest: dict
    settings: dict | None
    rules_text: str | None

    def describe(self) -> str:
        m = self.manifest
        parts = [f"만든 때: {m.get('created', '?')}", f"버전: {m.get('version', '?')}"]
        if m.get("computer"):
            parts.insert(0, f"PC: {m['computer']}")
        return " · ".join(parts)


def read_package(zip_path: str) -> Package:
    try:
        with zipfile.ZipFile(zip_path) as z:
            names = set(z.namelist())
            if MANIFEST not in names:
                raise BackupError("방주에서 내보낸 설정 파일이 아니에요.")
            manifest = json.loads(z.read(MANIFEST).decode("utf-8"))
            settings = json.loads(z.read(SETTINGS_NAME).decode("utf-8")) if SETTINGS_NAME in names else None
            rules_text = z.read(RULES_NAME).decode("utf-8") if RULES_NAME in names else None
    except (zipfile.BadZipFile, OSError, ValueError, UnicodeDecodeError) as e:
        raise BackupError(f"설정 파일을 읽지 못했어요 ({e}).") from e
    if manifest.get("app") != APP_ID:
        raise BackupError("방주에서 내보낸 설정 파일이 아니에요.")
    if rules_text is not None:
        tmp = os.path.join(str(app_data_dir()), "rules_import_check.tmp")
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(rules_text)
            rules.load(tmp)  # 형식 확인만
        except rules.RuleError as e:
            raise BackupError(f"안에 든 규칙 파일에 문제가 있어요: {e}") from e
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
    return Package(manifest, settings, rules_text)


@dataclass
class ApplyResult:
    backup_dir: str
    changed: list[str] = field(default_factory=list)
    missing_folders: list[str] = field(default_factory=list)  # 이 PC에 없는 폴더


def apply_package(pkg: Package, s: Settings, use_settings: bool = True, use_rules: bool = True) -> ApplyResult:
    """가져온다. s(지금 쓰는 설정 객체)도 같이 바꾸고 저장한다."""
    data_dir = app_data_dir()
    backup = data_dir / "설정 백업" / datetime.now().strftime("%Y%m%d-%H%M%S")
    backup.mkdir(parents=True, exist_ok=True)
    for name in (SETTINGS_NAME, RULES_NAME):
        src = data_dir / name
        if src.exists():
            shutil.copy2(src, backup / name)
    res = ApplyResult(str(backup))
    if use_settings and pkg.settings:
        known = {f.name for f in fields(Settings)} - PC_ONLY
        defaults = Settings()
        for k, v in pkg.settings.items():
            if k not in known:
                continue
            want = type(getattr(defaults, k))
            if want is float and type(v) is int:
                v = float(v)
            if type(v) is not want:
                continue  # 모르는 값·형식이 다른 값은 건너뛴다 (버전이 달라도 안전하게)
            if getattr(s, k) != v:
                res.changed.append(k)
            setattr(s, k, v)
        s.save()
        for k in FOLDER_KEYS:
            for p in getattr(s, k, []) or []:
                if p and not os.path.isdir(p) and p not in res.missing_folders:
                    res.missing_folders.append(p)
    if use_rules and pkg.rules_text is not None:
        path = rules.rules_path()
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(pkg.rules_text)
        os.replace(tmp, path)
        res.changed.append("rules")
        try:
            rs = rules.load(path)
            res.missing_folders += [src.path for src in rs.sources
                                    if not os.path.isdir(src.path) and src.path not in res.missing_folders]
        except (rules.RuleError, OSError):
            pass
    return res
