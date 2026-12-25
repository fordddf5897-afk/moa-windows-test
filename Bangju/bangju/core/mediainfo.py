"""파일 자체 정보 읽기: 이미지 크기, 영상 길이·해상도, exe 버전 정보, 영상 썸네일."""

from __future__ import annotations

import json
import os
import subprocess

from bangju.core import fmt, winfs
from bangju.paths import find_tool

_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def _run(args: list[str], timeout: float) -> subprocess.CompletedProcess:
    return subprocess.run(
        args, capture_output=True, timeout=timeout, creationflags=_NO_WINDOW, check=False
    )


def image_info(path: str) -> list[tuple[str, str]]:
    try:
        from PIL import Image

        with Image.open(winfs.long_path(path)) as im:
            return [("해상도", f"{im.width}×{im.height}"), ("형식", im.format or "")]
    except Exception:  # noqa: BLE001 - 정보를 못 읽어도 설명은 계속 보여준다
        return []


def video_info(path: str) -> tuple[list[tuple[str, str]], float | None]:
    ffprobe = find_tool("ffprobe")
    if not ffprobe:
        return [("영상 정보", "ffmpeg가 없어 읽지 못했어요 (중복 찾기 탭 위쪽 안내를 보세요)")], None
    try:
        cp = _run(
            [ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path],
            timeout=15,
        )
        data = json.loads(cp.stdout.decode("utf-8", "replace") or "{}")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return [], None
    out: list[tuple[str, str]] = []
    dur = None
    fmt_info = data.get("format", {})
    try:
        dur = float(fmt_info.get("duration"))
        out.append(("길이", fmt.duration(dur)))
    except (TypeError, ValueError):
        pass
    for s in data.get("streams", []):
        if s.get("codec_type") == "video" and s.get("width"):
            out.append(("해상도", f"{s['width']}×{s['height']}"))
            out.append(("영상 코덱", s.get("codec_name", "")))
            break
    try:
        br = int(fmt_info.get("bit_rate"))
        out.append(("비트레이트", f"{br / 1_000_000:.1f} Mbps"))
    except (TypeError, ValueError):
        pass
    return out, dur


def video_numbers(path: str) -> dict | None:
    """비슷한 영상 비교용: 길이(초)·가로·세로·비트레이트. 읽지 못하면 None."""
    ffprobe = find_tool("ffprobe")
    if not ffprobe:
        return None
    try:
        cp = _run(
            [ffprobe, "-v", "error", "-select_streams", "v:0", "-print_format", "json",
             "-show_entries", "format=duration,bit_rate:stream=width,height", path],
            timeout=20,
        )
        data = json.loads(cp.stdout.decode("utf-8", "replace") or "{}")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    f = data.get("format", {})
    streams = data.get("streams") or [{}]
    try:
        duration = float(f.get("duration"))
    except (TypeError, ValueError):
        return None
    try:
        bitrate = int(f.get("bit_rate"))
    except (TypeError, ValueError):
        bitrate = 0
    return {
        "duration": duration,
        "width": int(streams[0].get("width") or 0),
        "height": int(streams[0].get("height") or 0),
        "bitrate": bitrate,
    }


def video_gray32(path: str, at: float) -> bytes | None:
    """at초 지점의 장면 하나를 32×32 흑백 픽셀(1024바이트)로 가져온다."""
    ffmpeg = find_tool("ffmpeg")
    if not ffmpeg:
        return None
    try:
        cp = _run(
            [ffmpeg, "-v", "error", "-ss", f"{max(0.0, at):.3f}", "-i", path, "-frames:v", "1",
             "-an", "-sn", "-vf", "scale=32:32:flags=area,format=gray", "-f", "rawvideo", "-"],
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return cp.stdout[:1024] if len(cp.stdout) >= 1024 else None


USE_GPU = True  # 1.1: 장면을 뽑을 때 그래픽카드 풀기를 먼저 해 본다 (설정 frames_gpu, 안 되면 ffmpeg가 알아서 CPU로)


def video_gray32_multi(path: str, times: list[float], gpu: bool | None = None) -> list[bytes | None]:
    """여러 지점의 장면을 32×32 흑백으로 한 번에 (ffmpeg 한 번 실행). 1.1.

    지점마다 따로 실행하는 video_gray32와 같은 픽셀이 나온다(시험으로 확인). 한 번에 안 되면 지점마다 다시 한다.
    """
    ffmpeg = find_tool("ffmpeg")
    if not ffmpeg or not times:
        return [None] * len(times)
    gpu = USE_GPU if gpu is None else gpu
    n = len(times)
    args = [ffmpeg, "-v", "error"]
    for at in times:
        if gpu:
            args += ["-hwaccel", "auto"]
        args += ["-ss", f"{max(0.0, at):.3f}", "-i", path]
    graph = ";".join(f"[{i}:v:0]scale=32:32:flags=area,format=gray,trim=end_frame=1,setpts=PTS-STARTPTS[s{i}]"
                     for i in range(n))
    graph += ";" + "".join(f"[s{i}]" for i in range(n)) + (f"hstack=inputs={n}[o]" if n > 1 else "null[o]")
    args += ["-filter_complex", graph, "-map", "[o]", "-frames:v", "1", "-an", "-sn", "-f", "rawvideo", "-"]
    try:
        cp = _run(args, timeout=30 + 10 * n)
        raw = cp.stdout
    except (OSError, subprocess.TimeoutExpired):
        raw = b""
    width = 32 * n
    if len(raw) >= width * 32:
        return [b"".join(raw[r * width + i * 32: r * width + i * 32 + 32] for r in range(32)) for i in range(n)]
    return [video_gray32(path, at) for at in times]  # 한 번에 안 되는 파일(끝을 넘는 지점 등)


def video_scene_jpg(path: str, at: float, out_path: str, width: int = 240) -> bool:
    """나란히 비교용 장면 그림 하나 (jpg). 1.1."""
    ffmpeg = find_tool("ffmpeg")
    if not ffmpeg:
        return False
    try:
        cp = _run([ffmpeg, "-v", "error", "-y", "-ss", f"{max(0.0, at):.3f}", "-i", path, "-frames:v", "1",
                   "-an", "-sn", "-vf", f"scale={width}:-2", "-q:v", "4", out_path], timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return cp.returncode == 0 and os.path.exists(out_path)


def exe_info(path: str) -> list[tuple[str, str]]:
    try:
        import pefile

        pe = pefile.PE(winfs.long_path(path), fast_load=True)
        pe.parse_data_directories(
            directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]]
        )
        fields: dict[str, str] = {}
        for info in getattr(pe, "FileInfo", []) or []:
            for entry in info:
                for table in getattr(entry, "StringTable", []) or []:
                    for k, v in table.entries.items():
                        fields[k.decode("utf-8", "replace")] = v.decode("utf-8", "replace")
        pe.close()
    except Exception:  # noqa: BLE001
        return []
    labels = [
        ("ProductName", "제품 이름"),
        ("FileDescription", "설명"),
        ("CompanyName", "만든 회사"),
        ("FileVersion", "버전"),
    ]
    return [(label, fields[k].strip()) for k, label in labels if fields.get(k, "").strip()]


def audio_info(path: str) -> list[tuple[str, str]]:
    """소리 파일 정보 (1.1.1): 형식·샘플레이트·채널·비트레이트·길이."""
    ffprobe = find_tool("ffprobe")
    if not ffprobe:
        return []
    try:
        cp = _run([ffprobe, "-v", "error", "-select_streams", "a:0", "-print_format", "json", "-show_entries",
                   "format=duration,bit_rate,format_name:stream=codec_name,sample_rate,channels,bit_rate", path],
                  timeout=20)
        data = json.loads(cp.stdout.decode("utf-8", "replace") or "{}")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return []
    st = (data.get("streams") or [{}])[0]
    fm = data.get("format") or {}
    out = []
    if st.get("codec_name"):
        out.append(("형식", str(st["codec_name"]).upper()))
    if st.get("sample_rate"):
        out.append(("샘플레이트", f"{int(st['sample_rate']) / 1000:g} kHz"))
    ch = int(st.get("channels") or 0)
    if ch:
        out.append(("채널", "모노" if ch == 1 else "스테레오" if ch == 2 else f"{ch}채널"))
    br = st.get("bit_rate") or fm.get("bit_rate")
    if br:
        out.append(("비트레이트", f"{int(br) // 1000:,} kbps"))
    try:
        if fm.get("duration"):
            out.append(("길이", _fmt_duration(float(fm["duration"]))))
    except ValueError:
        pass
    return out


def _fmt_duration(sec: float) -> str:
    from bangju.core import fmt

    return fmt.duration(sec)


def probe(path: str, kind: str) -> list[tuple[str, str]]:
    if kind == "image":
        return image_info(path)
    if kind == "video":
        return video_info(path)[0]
    if kind == "audio":
        return audio_info(path)
    if kind == "program" and path.lower().endswith((".exe", ".dll")):
        return exe_info(path)
    return []


def video_thumbnail(path: str, out_path: str) -> bool:
    ffmpeg = find_tool("ffmpeg")
    if not ffmpeg:
        return False
    _, dur = video_info(path)
    at = max(0.0, dur * 0.1) if dur else 5.0
    try:
        cp = _run(
            [ffmpeg, "-v", "error", "-y", "-ss", f"{at:.2f}", "-i", path, "-frames:v", "1",
             "-vf", "scale=320:-2", out_path],
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return cp.returncode == 0 and os.path.exists(out_path)
