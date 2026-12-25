"""사용자 설정 (settings.json)."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields

from bangju.core import jsonfile
from bangju.paths import app_data_dir


def _default_excluded_folders() -> list[str]:
    if os.name != "nt":
        return []
    sysdrive = os.environ.get("SystemDrive", "C:") + "\\"
    return [
        os.environ.get("WINDIR", sysdrive + "Windows"),
        os.environ.get("ProgramFiles", sysdrive + "Program Files"),
        os.environ.get("ProgramFiles(x86)", sysdrive + "Program Files (x86)"),
        os.environ.get("ProgramData", sysdrive + "ProgramData"),
    ]


DEFAULT_EXCLUDED_NAMES = [
    "$RECYCLE.BIN",
    "System Volume Information",
    "AppData",
    "steamapps",
    "Epic Games",
    "node_modules",
    ".git",
]


@dataclass
class Settings:
    scan_folders: list[str] = field(default_factory=list)
    scan_kind: str = "video"  # video | image | media | all
    min_size_mb: float = 1.0
    excluded_folders: list[str] = field(default_factory=_default_excluded_folders)
    excluded_names: list[str] = field(default_factory=lambda: list(DEFAULT_EXCLUDED_NAMES))
    protected_folders: list[str] = field(default_factory=list)
    preferred_folders: list[str] = field(default_factory=list)
    workers: int = 2
    retention_days: int = 30  # 보관함(_정리대기)에 두는 기간
    auto_recycle: bool = True  # 보관 기간이 지나면 저절로 윈도우 휴지통으로 보내기 (core.autorecycle)
    quarantine_name: str = "_정리대기"  # 보관함 폴더 이름 (화면에서는 '보관함')
    recent_days: int = 7
    show_thumbs: bool = True
    usage_roots: list[str] = field(default_factory=list)
    compare_level: str = "similar"  # exact | similar
    compare_audio: bool = True  # 1.1: 비슷한 영상은 소리도 비교 (다르면 '주의')
    fine_audio: bool = False  # 1.1.12: 소리 정밀 검사 (묶인 짝의 소리를 처음부터 끝까지 맞대 봄, 느림 — 기본 꺼짐)
    frames_gpu: bool = True  # 1.1: 영상 장면을 뽑을 때 그래픽카드 풀기도 써 보기 (ffmpeg -hwaccel auto)
    view_modes: dict = field(default_factory=dict)  # 1.1: 화면별 보는 방식 (details | large | huge)
    similar_threshold: int = 90  # 유사도 기준 (%)
    rules_auto_time: str = "12:00"
    rules_auto_max: int = 100  # 자동 정리 한 번에 옮길 수 있는 최대 개수 (넘으면 아무것도 옮기지 않고 멈춤, 0 = 제한 없음)
    window_geometry: str = ""  # 창 크기·위치 (다음에 열 때 그대로)
    splitter_sizes: list[int] = field(default_factory=list)
    show_side: bool = True
    side_height: int = 0  # 1.1.2: 창이 좁아 설명 패널이 아래로 갔을 때의 높이
    nav_open: bool = True  # 1.1.3: 왼쪽 메뉴를 열어 둠 (☰로 열고 닫음)
    search_deep: bool = True  # 1.1.5: [파일 찾기] '하위 폴더까지' (뒤로 가도·다시 켜도 그대로)
    splits: dict = field(default_factory=dict)  # 1.1.3: 화면·패널 안 경계선 위치 {이름: [크기…]}
    game_folders: list[str] = field(default_factory=list)
    save_backup_dir: str = ""  # 비우면 문서\방주 정리기 세이브 보관함
    theme: str = "system"  # 화면 밝기: system(윈도우 따라가기) | light | dark  (왼쪽 아래 작은 그림 버튼)
    ai_enabled: bool = False  # AI 설명 (기본 꺼짐)
    ai_key: str = ""  # DPAPI로 암호화한 API 키 (core.ai.protect)
    ai_model: str = "claude-haiku-5-5"
    uninstall_quiet: bool = False  # 가능하면 확인 창 없이 제거
    uninstall_restore_point: bool = True
    show_hidden_programs: bool = False
    # 다운로드 중복 알림 (켜짐 여부는 watch.json: core.watchctl)
    watch_folders: list[str] = field(default_factory=list)  # 비우면 다운로드 폴더
    watch_compare_folders: list[str] = field(default_factory=list)  # 비우면 중복 찾기의 검사할 폴더
    watch_similar: bool = True  # 비슷한 영상·이미지도 알리기 (중복 찾기에서 계산해 둔 것과만 비교)
    watch_min_kb: int = 64
    empty_reminder: bool = True  # (auto_recycle을 껐을 때) 보관 기간 지난 것이 있으면 트레이로 알리기 (일주일에 한 번까지)
    # 파일 찾기 (Everything)
    everything_auto: bool = True  # [파일 찾기]를 열 때 Everything이 꺼져 있으면 조용히(트레이로) 켜기
    everything_stop: bool = True  # 방주가 켠 Everything은 방주를 닫을 때 같이 끄기
    # 폴더 정리 탭
    unwrap_mode: str = "one"  # one: 한 단계만 | flat: 파일만 모두 꺼내기
    unwrap_folder: str = ""  # 하위 폴더 풀기에서 마지막에 본 폴더 (1.21.0)
    junk_folders: list[str] = field(default_factory=list)  # 비우면 다운로드 폴더
    junk_kinds: list[str] = field(default_factory=lambda: ["empty_dir", "zero", "partial"])
    junk_partial_days: int = 3
    # 사진 정리 탭
    photo_root: str = ""
    photo_subfolders: bool = True
    photo_gap: float = 3.0  # (1.1.13까지) 연사 간격 — 1.2.0부터는 photo_scene_gap
    photo_similarity: int = 80  # 유사도 (%)
    photo_mode: str = "similar"  # 1.2.0 [사진 고르기] 보기: all(1.2.2) | similar | fail | trips | ai
    photo_all_by: str = "folder"  # 1.2.2 모든 사진 묶기: folder | month | none
    photo_scene_gap: float = 300.0  # 이 초 안에 찍은 비슷한 사진을 한 묶음으로 (연사 3초 ~ 하루)
    photo_soft_blur: bool = False  # 실패 사진에 '조금 흐림'도 보이기
    photo_trip_gap: float = 24.0  # 이 시간 넘게 사진이 없으면 다른 묶음 (여행·날짜별)
    photo_trips_only: bool = False  # 집 근처 묶음은 빼고 여행만
    photo_clock_offsets: dict = field(default_factory=dict)  # 기종(소문자) → 더할 분 (사진기 시계 맞추기)
    photo_ai_by: str = "artist"  # AI 그림 묶기: artist | prompt | tool
    photo_ai_similarity: int = 60  # AI 그림 유사도 (%)
    photo_ai_singles: bool = False  # 한 장뿐인 묶음도 보이기
    ai_artist_learned: list[str] = field(default_factory=list)  # 1.2.1: 'artist:'로 쓴 적 있는 작가 이름 (배움)
    ai_artist_add: list[str] = field(default_factory=list)  # 사용자가 작가로 넣은 태그
    ai_artist_remove: list[str] = field(default_factory=list)  # 사용자가 작가가 아니라고 뺀 태그
    last_tab: int = 0
    last_page: str = ""  # 0.13: 마지막 화면 이름 (메뉴가 늘어도 같은 화면으로)
    task_unneeded: list[str] = field(default_factory=list)  # 작업 관리: '필요 없음'으로 표시한 실행 파일 이름(소문자)
    health_muted: list[str] = field(default_factory=list)  # 0.13.1: 트레이 알림을 끈 경고 종류 (health.KIND_NAMES)
    startup_off: list[str] = field(default_factory=list)  # 0.13.1: 방주가 '시작할 때 안 켜지게' 한 것 ("곳|이름")

    @classmethod
    def load(cls) -> "Settings":
        path = app_data_dir() / "settings.json"
        s = cls()
        if path.exists():
            try:
                data = jsonfile.read(str(path))  # 백신이 잠깐 잡고 있으면 다시 읽는다 (기본값으로 덮어쓰지 않게)
                known = {f.name for f in fields(cls)}
                for k, v in data.items():
                    if k in known:
                        setattr(s, k, v)
            except (OSError, ValueError):
                pass
        return s

    def save(self) -> None:
        path = app_data_dir() / "settings.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
        with jsonfile.LOCK:
            jsonfile.swap(str(tmp), str(path))
