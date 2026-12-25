"""확장자별 파일 종류."""

from __future__ import annotations

import os

VIDEO = {
    "mp4", "mkv", "avi", "mov", "wmv", "flv", "webm", "m4v", "mpg", "mpeg", "ts", "m2ts",
    "mts", "3gp", "rmvb", "rm", "vob", "ogv", "divx", "asf",
}
IMAGE = {
    "jpg", "jpeg", "png", "gif", "bmp", "webp", "heic", "heif", "tif", "tiff", "avif", "jfif",
}
ARCHIVE = {"zip", "7z", "rar", "tar", "gz", "bz2", "xz", "iso", "alz", "egg"}
DOCUMENT = {"pdf", "doc", "docx", "hwp", "hwpx", "xls", "xlsx", "ppt", "pptx", "txt", "rtf"}
AUDIO = {"mp3", "flac", "wav", "m4a", "aac", "ogg", "opus", "wma"}
PROGRAM = {"exe", "msi", "dll", "bat", "cmd", "ps1", "sys"}

# 게임 세이브로 자주 쓰이는 확장자
SAVE_EXT = {"rpgsave", "rmmzsave", "rvdata2", "rvdata", "rxdata", "lsd", "sav", "save"}

LABEL = {
    "video": "동영상",
    "image": "이미지",
    "archive": "압축파일",
    "document": "문서",
    "audio": "음악",
    "program": "프로그램",
    "other": "기타",
}

SCAN_KINDS = {
    "video": ("동영상", {"video"}),
    "image": ("이미지", {"image"}),
    "media": ("동영상 + 이미지", {"video", "image"}),
    "audio": ("음악·소리", {"audio"}),  # 1.1.1: 형식만 다른 같은 소리(mp3·wav·flac 등)도 비슷한 것으로
    "all": ("모든 파일", None),
}


def ext_of(path: str) -> str:
    return os.path.splitext(path)[1].lower().lstrip(".")


def kind_of(path: str) -> str:
    ext = ext_of(path)
    for kind, exts in (
        ("video", VIDEO), ("image", IMAGE), ("archive", ARCHIVE), ("document", DOCUMENT),
        ("audio", AUDIO), ("program", PROGRAM),
    ):
        if ext in exts:
            return kind
    return "other"


def is_save_file(path: str) -> bool:
    ext = ext_of(path)
    if ext in {"rpgsave", "rmmzsave", "lsd", "sav", "save"}:
        return True
    name = os.path.basename(path).lower()
    return ext in {"rvdata2", "rvdata", "rxdata"} and name.startswith("save")
