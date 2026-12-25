"""윈도우 점검 C1·C2: 소리 파일·영상 소리 시험 (진짜 [중복 찾기] 화면으로).

C1. 시험기에서 시험 파일을 만들어 [중복 찾기]를 '모든 파일 · 비슷한 것까지 · 90% · 소리도 비교'로 돌리고,
    목록에 보이는 글(유사도 칸·위험도·체크)을 기대한 것과 견준다.
C2. 같은 파일들로 소리 지문을 만드는 방식 몇 가지를 견주어 '같은 소리'와 '다른 소리' 사이가 가장 넓은 것을 찾는다.

소리 재료 (시험기에 있는 것으로 만든다. 인터넷에서 받지 않는다)
  - 노래 1·3: C:\\Windows\\Media의 윈도우 소리(알림·벨소리 등)를 반씩 나눠 이어 붙인 두 곡 (악기 소리가 비슷한 다른 곡).
    윈도우 소리가 모자라면 ffmpeg로 만든 노래.
  - 노래 2: ffmpeg로 만든 다른 노래.
  - 말소리 A·B·A2: 윈도우 음성 합성(SAPI)으로 읽은 영어 글. A와 B는 다른 글, A2는 A를 다른 목소리로.
  - 짧은 소리: 윈도우 알림 소리 4개 (1~3초).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time

TEXT_A = (
    "Every morning the old harbor wakes up slowly. Fishing boats return with their nets, gulls circle above the "
    "market, and the smell of fresh bread drifts from the bakery on the corner. The baker has worked there for "
    "forty years. He says the secret is patience: the dough must rest, and so must the people who make it. "
    "Children stop by on their way to school and trade jokes for warm rolls. By noon the square is full of "
    "visitors taking pictures of the lighthouse, which was painted red and white last spring. In the afternoon "
    "the wind picks up, the sailboats lean, and the ferry to the island leaves exactly on time, as it has every "
    "day since the bridge was closed. When the sun goes down, the lamps along the pier come on one by one, and "
    "the musicians gather near the fountain to play songs that everyone in town seems to know by heart. Nobody "
    "remembers who wrote them, but everyone remembers the words."
)
TEXT_B = (
    "To repair a bicycle tire, first remove the wheel from the frame and let out any remaining air. Use two tire "
    "levers to lift one side of the tire over the rim, then pull out the inner tube carefully. Pump a little air "
    "into the tube and listen for the hiss, or hold it under water and watch for bubbles. Mark the hole with "
    "chalk. Roughen the area with sandpaper, spread a thin layer of glue, wait until it turns dull, and press "
    "the patch firmly for a full minute. Before putting everything back, run your fingers around the inside of "
    "the tire to find the thorn or glass that caused the problem, otherwise the new patch will fail tomorrow. "
    "Fit the tube back, push the tire onto the rim with your thumbs, and inflate it to the pressure printed on "
    "the sidewall. Spin the wheel to check that it runs straight, tighten the axle nuts, and test the brakes "
    "before you ride away."
)

# 만든 노래: 멜로디 + 몇 초마다 바뀌는 베이스 + 하이햇 (같은 마디가 오래 반복되지 않게)
SONG_SYNTH_1 = ("0.25*sin(2*PI*220*pow(2,mod(floor(t*2)*7,12)/12)*t)*exp(-3*mod(t,0.5))"
                "+0.2*sin(2*PI*110*pow(2,mod(floor(t/4)*5,12)/12)*t)"
                "+0.06*(random(0)*2-1)*exp(-30*mod(t,0.25))")
SONG_SYNTH_2 = ("0.25*sin(2*PI*261.6*pow(2,mod(floor(t*3)*5+floor(t/2.3),12)/12)*t)*exp(-4*mod(t,0.3333))"
                "+0.2*sin(2*PI*98*pow(2,mod(floor(t/3)*7,12)/12)*t)"
                "+0.08*(random(0)*2-1)*exp(-20*mod(t+0.125,0.5))")
SONG_SYNTH_3 = ("0.25*sin(2*PI*196*pow(2,mod(floor(t*2.5)*3+floor(t/5),12)/12)*t)*exp(-2*mod(t,0.4))"
                "+0.2*sin(2*PI*130.8*pow(2,mod(floor(t/2)*7,12)/12)*t)"
                "+0.05*(random(0)*2-1)*exp(-25*mod(t,0.2))")

OLD = time.time() - 400 * 86400  # 만든 파일을 오래된 파일처럼 (최근 파일이라 '주의'가 되지 않게)


def _ff(ffmpeg: str, *args: str, timeout: float = 180) -> None:
    cp = subprocess.run([ffmpeg, "-v", "error", "-y", *args], capture_output=True, timeout=timeout)
    if cp.returncode:
        raise RuntimeError("ffmpeg 실패: " + " ".join(args)[-300:] + "\n" + cp.stderr.decode("utf-8", "replace")[-600:])


def _duration(ffprobe: str, path: str) -> float:
    cp = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                        capture_output=True, timeout=30)
    try:
        return float(cp.stdout.decode().strip() or 0)
    except ValueError:
        return 0.0


def _windows_sounds(ffprobe) -> list[tuple[str, float]]:
    media = r"C:\Windows\Media"
    out = []
    if os.path.isdir(media):
        for root, _dirs, files in os.walk(media):
            for n in sorted(files):
                if n.lower().endswith(".wav"):
                    p = os.path.join(root, n)
                    d = _duration(ffprobe, p)
                    if d >= 0.8:
                        out.append((p, d))
    return out


def _concat_song(ffmpeg, wavs, out, tmp) -> str:
    os.makedirs(tmp, exist_ok=True)
    listfile = os.path.join(tmp, os.path.basename(out) + ".txt")
    with open(listfile, "w", encoding="utf-8") as f:
        for i, (p, _d) in enumerate(wavs):
            o = os.path.join(tmp, f"{os.path.basename(out)}_{i:03d}.wav")
            _ff(ffmpeg, "-i", p, "-af", "aresample=44100,aformat=sample_fmts=s16:channel_layouts=stereo", o)
            f.write(f"file '{o}'\n")
    cat = out + ".cat.wav"
    _ff(ffmpeg, "-f", "concat", "-safe", "0", "-i", listfile, "-c", "copy", cat)
    _ff(ffmpeg, "-stream_loop", "-1", "-i", cat, "-t", "70", "-c:a", "pcm_s16le", out)
    return out


def _synth(ffmpeg, expr: str, out: str, secs: float = 70) -> str:
    _ff(ffmpeg, "-f", "lavfi", "-i", f"aevalsrc='{expr}':s=44100:d={secs}", "-ac", "2", "-c:a", "pcm_s16le", out)
    return out


def _voices() -> list[str]:
    if os.name != "nt":
        return []
    ps = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
          "$s.GetInstalledVoices() | Where-Object { $_.Enabled } | ForEach-Object { $_.VoiceInfo.Name }")
    cp = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=60)
    return [x.strip() for x in cp.stdout.decode("utf-8", "replace").splitlines() if x.strip()]


def _tts(text: str, voice: str, out: str) -> bool:
    """윈도우 음성 합성(SAPI)으로 글을 읽어 WAV로 (시험기에서만)."""
    txt = out + ".txt"
    with open(txt, "w", encoding="utf-8") as f:
        f.write(text)
    ps = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
          "$s.SelectVoice($env:BJ_VOICE); $s.SetOutputToWaveFile($env:BJ_OUT); "
          "$s.Speak([IO.File]::ReadAllText($env:BJ_TXT)); $s.Dispose()")
    env = dict(os.environ, BJ_VOICE=voice, BJ_OUT=out, BJ_TXT=txt)
    cp = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=180, env=env)
    return cp.returncode == 0 and os.path.isfile(out) and os.path.getsize(out) > 10000


class Media:
    """만든 시험 파일과 기대: exp[상대경로] = (묶음 이름 또는 None, 기대 소리 판정들, 설명)."""

    def __init__(self, work: str):
        self.work = work
        self.exp: dict = {}
        self.base: dict = {}  # 묶음 이름 → 기준 파일 상대경로
        self.pairs_same: list = []  # 지문 실험용 (같은 소리)
        self.pairs_diff: list = []  # (다른 소리)

    def path(self, rel: str) -> str:
        return os.path.join(self.work, *rel.split("/"))


def make_media(work: str, say) -> Media:
    from bangju.paths import find_tool

    ffmpeg, ffprobe = find_tool("ffmpeg"), find_tool("ffprobe")
    if not (ffmpeg and ffprobe):
        raise RuntimeError("ffmpeg·ffprobe가 없어요")
    m = Media(work)
    src = os.path.join(work, "_재료")
    os.makedirs(src, exist_ok=True)
    t = time.perf_counter()
    sounds = _windows_sounds(ffprobe)
    say(f"- C:\\Windows\\Media 소리 {len(sounds)}개 (0.8초 이상), 합 {sum(d for _p, d in sounds):.0f}초")
    if len(sounds) >= 12:
        song1 = _concat_song(ffmpeg, sounds[0::2][:40], os.path.join(src, "노래1.wav"), src)
        song3 = _concat_song(ffmpeg, sounds[1::2][:40], os.path.join(src, "노래3.wav"), src)
        kind = "윈도우 소리를 이어 붙인 노래 두 곡"
    else:
        song1 = _synth(ffmpeg, SONG_SYNTH_1, os.path.join(src, "노래1.wav"))
        song3 = _synth(ffmpeg, SONG_SYNTH_3, os.path.join(src, "노래3.wav"))
        kind = "만든 노래"
    song2 = _synth(ffmpeg, SONG_SYNTH_2, os.path.join(src, "노래2.wav"))
    voices = _voices()
    say(f"- 노래 1·3: {kind} · 음성 합성 목소리: {voices or '없음'}")
    speech = {}
    for key, text, v in (("A", TEXT_A, voices[0] if voices else None), ("B", TEXT_B, voices[0] if voices else None),
                         ("A2", TEXT_A, voices[1] if len(voices) > 1 else None)):
        if v and _tts(text, v, os.path.join(src, f"말{key}.wav")):
            speech[key] = os.path.join(src, f"말{key}.wav")
    say("- 말소리: " + (", ".join(f"{k} {_duration(ffprobe, p):.0f}초" for k, p in speech.items()) if speech
                       else "못 만듦 (말소리 시험은 건너뜀)"))

    snd = os.path.join(work, "소리")
    os.makedirs(snd, exist_ok=True)

    def audio(name, source, *args, group, note, pre=()):
        _ff(ffmpeg, *pre, "-i", source, *args, os.path.join(snd, name))
        m.exp["소리/" + name] = (group, set(), note)
        return "소리/" + name

    mp3 = ["-c:a", "libmp3lame", "-b:a", "192k"]
    b1 = audio("노래1.wav", song1, "-c:a", "pcm_s16le", group="노래1", note="원본 WAV (무손실이라 남길 파일)")
    m.base["노래1"] = b1
    for name, args, note in (
        ("노래1.flac", ["-c:a", "flac"], "FLAC (무손실)"),
        ("노래1_320k.mp3", ["-c:a", "libmp3lame", "-b:a", "320k"], "MP3 320k"),
        ("노래1_128k.mp3", ["-c:a", "libmp3lame", "-b:a", "128k"], "MP3 128k"),
        ("노래1_VBR.mp3", ["-c:a", "libmp3lame", "-q:a", "5"], "MP3 VBR"),
        ("노래1.m4a", ["-c:a", "aac", "-b:a", "192k"], "M4A (AAC)"),
        ("노래1.ogg", ["-c:a", "libvorbis", "-q:a", "4"], "OGG (Vorbis)"),
        ("노래1.opus", ["-c:a", "libopus", "-b:a", "96k"], "OPUS 96k"),
        ("노래1_모노22k.wav", ["-ac", "1", "-ar", "22050", "-c:a", "pcm_s16le"], "모노·22kHz WAV"),
        ("노래1_작게.mp3", ["-af", "volume=-12dB", *mp3], "소리 크기 -12dB"),
    ):
        m.pairs_same.append((audio(name, song1, *args, group="노래1", note=note), b1))
    audio("노래1_앞2초자름.mp3", song1, *mp3, group=None, pre=("-ss", "2"),
          note="앞 2초를 자른 판 (길이가 2초 달라 지금은 안 묶음)")
    m.pairs_diff.append((audio("노래3_같은길이.mp3", song3, "-t", "70", *mp3, group=None,
                               note="같은 악기 소리로 만든 다른 노래 (묶이면 안 됨)"), b1))
    m.pairs_diff.append((audio("노래2_같은길이.mp3", song2, "-t", "70", *mp3, group=None,
                               note="길이만 같은 다른 노래 (묶이면 안 됨)"), b1))
    if "A" in speech:
        da = _duration(ffprobe, speech["A"])
        ba = audio("말A.wav", speech["A"], "-c:a", "pcm_s16le", group="말A", note="말소리 원본 WAV")
        m.base["말A"] = ba
        m.pairs_same.append((audio("말A.mp3", speech["A"], "-c:a", "libmp3lame", "-b:a", "128k", group="말A",
                                   note="말소리 MP3"), ba))
        m.pairs_same.append((audio("말A_모노64k.mp3", speech["A"], "-ac", "1", "-c:a", "libmp3lame", "-b:a", "64k",
                                   group="말A", note="말소리 모노 64k"), ba))
        if "B" in speech:
            m.pairs_diff.append((audio("말B_같은길이.mp3", speech["B"], "-af", "apad", "-t", f"{da:.3f}",
                                       "-c:a", "libmp3lame", "-b:a", "128k", group=None,
                                       note="같은 목소리·같은 길이·다른 글 (묶이면 안 됨)"), ba))
        if "A2" in speech:
            m.pairs_diff.append((audio("말A_다른목소리.mp3", speech["A2"], "-af", "apad", "-t", f"{da:.3f}",
                                       "-c:a", "libmp3lame", "-b:a", "128k", group=None,
                                       note="같은 글을 다른 목소리로, 길이 맞춤 (다른 녹음이라 안 묶는 게 맞음)"), ba))

    # 짧은 소리: 윈도우 알림 소리 4개를 WAV·MP3로 → 자기 짝끼리만 묶여야
    short = [(p, d) for p, d in sounds if d <= 3.0][:4]
    for i, (p, d) in enumerate(short):
        base = os.path.splitext(os.path.basename(p))[0].replace(" ", "_")
        w = audio(f"짧은{i + 1}_{base}.wav", p, "-c:a", "pcm_s16le", group=f"짧은{i + 1}",
                  note=f"윈도우 알림 소리 {d:.1f}초 (WAV)")
        m.base[f"짧은{i + 1}"] = w
        m.pairs_same.append((audio(f"짧은{i + 1}_{base}.mp3", p, *mp3, group=f"짧은{i + 1}", note="같은 소리 MP3"), w))
    shorts = [m.base[f"짧은{i + 1}"] for i in range(len(short))]
    for i in range(len(shorts)):
        for j in range(i + 1, len(shorts)):
            m.pairs_diff.append((shorts[i], shorts[j]))

    # 영상 1: 같은 화면 + 소리만 다름. 기준만 1280×720이라 남길 파일이 분명하다.
    for d in ("영상1", "영상2"):
        os.makedirs(os.path.join(work, d), exist_ok=True)
    hq = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-vf", "scale=1280:720"]
    mq = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23"]
    lq = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-vf", "scale=426:240"]
    aac = ["-c:a", "aac", "-b:a", "192k"]

    def video(rel, pic, audios, vargs, aargs, group, verdicts, note):
        args = list(pic)
        for a in audios:
            args += ["-i", a]
        args += ["-map", "0:v"]
        for i in range(len(audios)):
            args += ["-map", f"{i + 1}:a"]
        _ff(ffmpeg, *args, "-t", "60", *vargs, *aargs, m.path(rel))
        m.exp[rel] = (group, set(verdicts), note)
        return rel

    pic1 = ["-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25"]
    v1 = video("영상1/기준_노래1.mp4", pic1, [song1], hq, aac, "영상1", (), "기준: 노래1 (1280×720이라 남길 파일)")
    m.base["영상1"] = v1
    m.pairs_same.append((video("영상1/저화질_같은소리.mp4", pic1, [song1], lq, ["-c:a", "aac", "-b:a", "96k"], "영상1",
                               ("same",), "화질만 낮춤 → 소리 같음"), v1))
    m.pairs_diff.append((video("영상1/소리만_다른노래3.mp4", pic1, [song3], mq, aac, "영상1", ("diff", "slight"),
                               "화면 같고 소리만 다른 노래 → '소리 다름'"), v1))
    m.pairs_diff.append((video("영상1/소리만_다른노래2.mp4", pic1, [song2], mq, aac, "영상1", ("diff", "slight"),
                               "화면 같고 소리만 만든 노래 → '소리 다름'"), v1))
    video("영상1/소리없음.mp4", pic1, [], mq, [], "영상1", ("diff",), "소리를 뺀 판 → '이 파일은 소리 없음'")
    m.pairs_same.append((video("영상1/소리작게.mp4", pic1, [song1], mq, ["-af", "volume=-12dB", *aac], "영상1",
                               ("same",), "소리 크기만 -12dB → 소리 같음"), v1))
    m.pairs_same.append((video("영상1/소리_0.3초밀림.mp4", pic1, [song1], mq, ["-af", "adelay=300|300", *aac],
                               "영상1", ("same",), "소리가 0.3초 늦음 → 소리 같음"), v1))

    if "A" in speech:
        pic2 = ["-f", "lavfi", "-i", "testsrc=size=640x360:rate=25"]
        mixes = {}
        for key in speech:
            out = os.path.join(src, f"섞음_{key}.wav")
            _ff(ffmpeg, "-i", song2, "-i", speech[key], "-filter_complex",
                "[0:a]volume=-14dB[b];[1:a]aresample=44100,apad[s];[b][s]amix=inputs=2:duration=first:normalize=0",
                "-t", "62", "-ac", "2", "-c:a", "pcm_s16le", out)
            mixes[key] = out
        v2 = video("영상2/기준_말A.mp4", pic2, [mixes["A"]], hq, aac, "영상2", (), "기준: 배경음 + 말 A (1280×720)")
        m.base["영상2"] = v2
        m.pairs_same.append((video("영상2/MP3소리로_다시.mkv", pic2, [mixes["A"]], lq,
                                   ["-c:a", "libmp3lame", "-b:a", "96k"], "영상2", ("same",),
                                   "같은 소리를 MP3로 다시 → 소리 같음"), v2))
        if "B" in mixes:
            m.pairs_diff.append((video("영상2/다른말_더빙.mp4", pic2, [mixes["B"]], mq, aac, "영상2",
                                       ("diff", "slight"), "배경음 같고 말만 다름(더빙) → '소리 다름'·'조금 다름'"), v2))
            video("영상2/소리트랙2개.mkv", pic2, [mixes["A"], mixes["B"]], mq,
                  ["-c:a", "aac", "-b:a", "128k", "-metadata:s:a:0", "language=jpn",
                   "-metadata:s:a:1", "language=eng"],
                  "영상2", ("same",), "첫 트랙은 같고 트랙이 하나 더 → '오디오 트랙 수 다름' 주의")
        if "A2" in mixes:
            m.pairs_diff.append((video("영상2/다른목소리.mp4", pic2, [mixes["A2"]], mq, aac, "영상2",
                                       ("diff", "slight"), "같은 글을 다른 목소리로 → '소리 다름'·'조금 다름'"), v2))
    shutil.rmtree(src, ignore_errors=True)
    for rel in m.exp:
        os.utime(m.path(rel), (OLD, OLD))
    say(f"- 시험 파일 {len(m.exp)}개 만듦 ({time.perf_counter() - t:.0f}초)")
    return m


def run_dup_tab(roots: list[str], shot: str | None, say, fine: bool = True):
    """진짜 [중복 찾기] 화면으로 검사해서 목록에 보이는 줄을 읽는다."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from bangju.ui.main_window import MainWindow

    app = QApplication.instance()
    for w in app.topLevelWidgets():
        if hasattr(w, "server"):
            w.server.close()
    win = MainWindow()
    win.resize(1280, 760)
    win.show()
    dup = win.dup
    win.show_page(dup)
    dup.add_folders(roots)
    dup.kind.setCurrentIndex(dup.kind.findData("all"))
    dup.compare.setCurrentIndex(dup.compare.findData("similar"))
    dup.threshold.setValue(90)
    dup.min_size.setValue(0)
    dup.audio.setChecked(True)
    if hasattr(dup, "fine_audio"):  # 1.1.12: 소리 정밀 검사 (기본 꺼짐)
        dup.fine_audio.setChecked(fine)
    t = time.perf_counter()
    dup.start_scan()
    while (dup.is_busy() or dup._scan is not None) and time.perf_counter() - t < 900:
        app.processEvents()
        time.sleep(0.02)
    for _ in range(20):
        app.processEvents()
    say(f"- 검사 {time.perf_counter() - t:.0f}초 · 상태 줄: {dup.status.text()}")
    say(f"- 요약 줄: {dup.summary.text()}")
    rows = []
    tree = dup.tree
    for gi_i in range(tree.topLevelItemCount()):
        gi = tree.topLevelItem(gi_i)
        for j in range(gi.childCount()):
            it = gi.child(j)
            rows.append({
                "group": gi.text(0), "name": it.text(0).removeprefix("★ "), "keeper": it.text(0).startswith("★ "),
                "risk": it.text(1), "sim": it.text(2), "tip": it.toolTip(2), "info": it.text(4),
                "folder": it.text(6),
                "checked": bool(it.flags() & Qt.ItemFlag.ItemIsUserCheckable)
                and it.checkState(0) == Qt.CheckState.Checked,
            })
    if shot:
        try:
            win.grab().save(shot)
        except Exception:  # noqa: BLE001
            pass
    return rows, win, dup._outcome


def _key(p: str) -> str:
    return os.path.normcase(os.path.abspath(p))


def evaluate(m: Media, rows: list[dict], outcome, say) -> tuple[int, int]:
    """기대와 견주어 표로 적는다. 돌려주는 값: (맞음, 전체)."""
    from bangju.core import audiocheck

    by_rel = {}
    for r in rows:
        rel = os.path.relpath(os.path.join(r["folder"], r["name"]), m.work).replace("\\", "/")
        by_rel[rel] = r
    title_of = {g: by_rel[b]["group"] for g, b in m.base.items() if b in by_rel}
    group_of = {}
    for g in outcome.groups:
        for f in g.files:
            group_of[_key(f.path)] = g
    ok = total = 0
    say("\n| 파일 | 기대 | 목록에 보인 것 | 판정 |\n|---|---|---|---|")
    for rel, (gname, verdicts, note) in m.exp.items():
        r = by_rel.get(rel)
        total += 1
        if gname is None:
            good = r is None or r["group"] not in title_of.values()
            seen = "묶이지 않음" if r is None else f"'{r['group'][:14]}…'에 묶임 · {r['sim']}"
        else:
            in_group = r is not None and r["group"] == title_of.get(gname)
            good = in_group
            if r is None:
                seen = "묶이지 않음"
            else:
                seen = ("★ 남길 파일" if r["keeper"] else r["sim"]) + f" · {r['risk']}" + (" · ☑" if r["checked"] else "")
                if not in_group:
                    seen += f" (다른 묶음 '{r['group'][:14]}…')"
            base = m.base.get(gname)
            if in_group and rel == base and not r["keeper"]:
                good = False
                seen += " · ⚠ 기준 파일이 남길 파일이 아님"
            if in_group and verdicts:
                g = group_of.get(_key(m.path(rel)))
                audio = getattr(g, "audio", {}) or {}
                rel_obj = audiocheck.relate(audio.get(_find(audio, m.path(rel))), audio.get(_find(audio, m.path(base))))
                good = rel_obj.verdict in verdicts
                seen += f" · 소리 {rel_obj.verdict}" + (f" {rel_obj.score * 100:.0f}%" if rel_obj.score else "")
                if rel_obj.caution and r["checked"]:
                    good = False
                    seen += " · ⚠ 주의할 것인데 지울 것으로 체크됨"
        ok += good
        say(f"| {rel} | {note} | {seen} | {'✅' if good else '❌'} |")
    return ok, total


def _find(d: dict, path: str):
    k = _key(path)
    for p in d:
        if _key(p) == k:
            return p
    return None


# ---------------------------------------------------------------- C2. 지문 방식 견주기
CHAINS = {
    "지금 (32×32 세제곱근)": ("showspectrumpic=s=32x32:legend=0:scale=cbrt:fscale=lin:color=intensity,format=gray",
                           False),
    "지금 + 짧은 파일 길이 맞춤": ("showspectrumpic=s=32x32:legend=0:scale=cbrt:fscale=lin:color=intensity,format=gray",
                             True),
    "32×32 로그": ("showspectrumpic=s=32x32:legend=0:scale=log:fscale=lin:color=intensity,format=gray", True),
    "128→32 세제곱근": ("showspectrumpic=s=128x128:legend=0:scale=cbrt:fscale=lin:color=intensity,format=gray,"
                     "scale=32:32:flags=area", True),
    "128→32 로그": ("showspectrumpic=s=128x128:legend=0:scale=log:fscale=lin:color=intensity,format=gray,"
                  "scale=32:32:flags=area", True),
    "128→32 로그·주파수 로그": ("showspectrumpic=s=128x128:legend=0:scale=log:fscale=log:color=intensity,format=gray,"
                          "scale=32:32:flags=area", True),
}


def chain_experiment(m: Media, say) -> None:
    from bangju.core import audiocheck
    from bangju.paths import find_tool

    ffprobe = find_tool("ffprobe")
    files = sorted({p for pair in m.pairs_same + m.pairs_diff for p in pair})
    dur = {f: _duration(ffprobe, m.path(f)) for f in files}
    say(f"- 견줄 짝: 같은 소리 {len(m.pairs_same)}개, 다른 소리 {len(m.pairs_diff)}개 · 파일 {len(files)}개")
    say("\n| 방식 | 같은 소리 가장 낮음 | 다른 소리 가장 높음 | 사이 | 같은 소리 평균 |\n|---|---|---|---|---|")
    detail = {}
    for name, (spec, fit) in CHAINS.items():
        t = time.perf_counter()
        hs = {}
        for f in files:
            info = audiocheck.read_audio(m.path(f), dur[f], spectrum=spec, fit=fit)
            hs[f] = info.hashes if info else []

        def sim(a, b):
            s = [1 - (x ^ y).bit_count() / 64 for x, y in zip(hs[a], hs[b]) if x is not None and y is not None]
            return sum(s) / len(s) if len(s) >= 2 else None

        same = [(sim(a, b), a) for a, b in m.pairs_same]
        diff = [(sim(a, b), f"{a} ↔ {b}") for a, b in m.pairs_diff]
        same_v = [s for s, _ in same if s is not None]
        diff_v = [s for s, _ in diff if s is not None]
        lo = min(same_v) if same_v else 0
        hi = max(diff_v) if diff_v else 0
        say(f"| {name} | {lo * 100:.0f}% | {hi * 100:.0f}% | {(lo - hi) * 100:+.0f}%p | "
            f"{sum(same_v) / max(len(same_v), 1) * 100:.0f}% ({time.perf_counter() - t:.0f}초) |")
        detail[name] = (same, diff)
    for name, (same, diff) in detail.items():
        say(f"\n<details><summary>{name}</summary>\n")
        say("같은 소리: " + ", ".join(f"{a.split('/')[-1]} {s * 100:.0f}%" if s is not None else f"{a} -"
                                    for s, a in same))
        say("\n다른 소리: " + ", ".join(f"{a} {s * 100:.0f}%" if s is not None else f"{a} -" for s, a in diff))
        say("\n</details>")


# ---------------------------------------------------------------- C3. 짧은 소리
def _whole_hash(ffmpeg: str, path: str, size: str) -> int | None:
    """앞뒤 조용한 곳을 잘라 낸 소리 전체로 지문 하나."""
    from bangju.core.similar import phash32

    spec = ("showspectrumpic=s=32x32:legend=0:scale=cbrt:fscale=lin:color=intensity,format=gray" if size == "32" else
            "showspectrumpic=s=128x128:legend=0:scale=cbrt:fscale=lin:color=intensity,format=gray,scale=32:32:flags=area")
    trim = "silenceremove=start_periods=1:start_threshold=-50dB:detection=peak"
    cp = subprocess.run([ffmpeg, "-v", "error", "-i", path, "-filter_complex",
                         f"[0:a:0]aresample=8000,pan=mono|c0=0.5*c0+0.5*c1,{trim},areverse,{trim},areverse,{spec}[o]",
                         "-map", "[o]", "-frames:v", "1", "-f", "rawvideo", "-"], capture_output=True, timeout=30)
    return phash32(cp.stdout) if len(cp.stdout) == 1024 else None


def _content_id(ffmpeg: str, path: str) -> str:
    """소리 내용이 똑같은지 보는 열쇠 (8kHz 모노로 풀어서 해시) — 윈도우에는 이름만 다른 같은 소리가 있다."""
    import hashlib

    cp = subprocess.run([ffmpeg, "-v", "error", "-i", path, "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                        capture_output=True, timeout=30)
    return hashlib.md5(cp.stdout).hexdigest()[:12]


def short_experiment(work: str, say) -> None:
    """윈도우 소리(0.5~20초) 전부를 WAV·MP3·OGG·M4A로 만들어 방주가 실제로 쓰는 코드로 묶어 본다."""
    from bangju.core import dupes, scanner, similar
    from bangju.paths import find_tool

    ffmpeg, ffprobe = find_tool("ffmpeg"), find_tool("ffprobe")
    sounds = []
    media = r"C:\Windows\Media"
    for root, _d, files in os.walk(media) if os.path.isdir(media) else []:
        for n in sorted(files):
            if n.lower().endswith(".wav"):
                p = os.path.join(root, n)
                d = _duration(ffprobe, p)
                if 0.55 <= d <= 20.0:
                    sounds.append((p, d))
    if len(sounds) < 4:  # 윈도우가 아니면 만든 짧은 소리로
        os.makedirs(os.path.join(work, "_합성"), exist_ok=True)
        for i in range(10):
            p = os.path.join(work, "_합성", f"s{i}.wav")
            expr = (f"0.4*sin(2*PI*({300 + 97 * i}*t+{200 * (i % 4)}*t*t))*exp(-{1 + i % 3}*t)"
                    f"+{0.1 * (i % 2)}*(random(0)*2-1)*exp(-20*mod(t,{0.2 + 0.1 * (i % 3)}))")
            _ff(ffmpeg, "-f", "lavfi", "-i", f"aevalsrc='{expr}':s=44100:d={0.8 + 0.4 * (i % 5)}", p)
            sounds.append((p, _duration(ffprobe, p)))
    d = os.path.join(work, "짧은소리")
    os.makedirs(d, exist_ok=True)
    truth: dict[str, str] = {}  # 파일 → 내용 열쇠
    base_of: dict[str, str] = {}
    t = time.perf_counter()
    for i, (p, _dur) in enumerate(sounds):
        base = f"{i:02d}_" + os.path.splitext(os.path.basename(p))[0].replace(" ", "_")
        cid = _content_id(ffmpeg, p)
        for ext, args in ((".wav", ["-c:a", "pcm_s16le"]), (".mp3", ["-c:a", "libmp3lame", "-b:a", "128k"]),
                          (".ogg", ["-c:a", "libvorbis", "-q:a", "3"]), (".m4a", ["-c:a", "aac", "-b:a", "128k"])):
            out = os.path.join(d, base + ext)
            _ff(ffmpeg, "-i", p, *args, out)
            truth[out] = cid
            base_of[out] = base
    n_ids = len(set(truth.values()))
    say(f"- 윈도우 소리 {len(sounds)}개(0.55~20초, 내용이 다른 것 {n_ids}개) × WAV·MP3·OGG·M4A = 파일 {len(truth)}개 "
        f"({time.perf_counter() - t:.0f}초)")
    t = time.perf_counter()
    entries = scanner.collect_files(scanner.ScanOptions(roots=[d], kinds={"audio"}, min_size=1))[0]
    res = dupes.find_exact_duplicates(entries, None)
    feats, _ = similar.compute_features(similar.representatives(res.groups, entries), None, 4)
    groups = [g for g in similar.build_groups(res.groups, entries, feats, 0.90)]
    say(f"- 방주 코드로 묶기 {time.perf_counter() - t:.0f}초 · 묶음 {len(groups)}개")
    group_of = {}
    for gi, g in enumerate(groups):
        for f in g.files:
            group_of[_key(f.path)] = gi
    dur = {p: (feats.get(p).duration if feats.get(p) else _duration(ffprobe, p)) for p in truth}
    # 같은 소리 (같은 내용 열쇠) 가운데 WAV와 같은 묶음에 들어간 것
    for label, lo, hi in (("6초 미만 (통째 지문)", 0, similar.SHORT_AUDIO), ("6~20초 (지점 5곳)", similar.SHORT_AUDIO, 99)):
        bases = sorted({base_of[p] for p in truth if lo <= dur[os.path.join(d, base_of[p] + ".wav")] < hi})
        ok = total = 0
        misses, sims = [], []
        for b in bases:
            w = _key(os.path.join(d, b + ".wav"))
            for ext in (".mp3", ".ogg", ".m4a"):
                total += 1
                v = _key(os.path.join(d, b + ext))
                if group_of.get(v) is not None and group_of.get(v) == group_of.get(w):
                    ok += 1
                    g = groups[group_of[v]]
                    sims += [g.sims[f.path] for f in g.files if _key(f.path) == v and f.path in g.sims]
                else:
                    misses.append(b + ext)
        say(f"- {label}: 소리 {len(bases)}개, 같은 소리 다른 형식이 묶인 것 {ok}/{total}"
            + (f" (유사도 가장 낮음 {min(sims) * 100:.0f}%)" if sims else "")
            + (f" · 못 묶은 것: {', '.join(misses[:8])}" if misses else ""))
    wrong = []
    for gi, g in enumerate(groups):
        ids = {truth.get(f.path) for f in g.files}
        if len(ids) > 1:
            names = sorted({base_of.get(f.path, os.path.basename(f.path)) for f in g.files})
            sims = [f"{os.path.basename(f.path)} {g.sims.get(f.path, 1) * 100:.0f}%" for f in g.files
                    if f.path != g.files[g.keeper].path][:6]
            wrong.append(f"{' + '.join(names)} ({', '.join(sims)})")
    say(f"- 내용이 다른 소리가 한 묶음에 들어간 것: {len(wrong)}개")
    for w in wrong[:15]:
        say(f"  - {w}")


# ---------------------------------------------------------------- C4. 효과음(SE)·더빙 정밀 비교 (1.1.11)
def fine_experiment(work: str, say, shot: str | None = None) -> tuple[int, int]:
    """말소리(음성 합성)에 윈도우 소리를 효과음으로 넣은 판·뺀 판, 더빙이 다른 영상을 만들어
    ① 짝마다 정밀 비교 결과 ② 진짜 [중복 찾기] 화면 결과를 본다. 돌려주는 값: (기대대로, 전체)."""
    import random

    from bangju.core import audiofine
    from bangju.paths import find_tool

    ffmpeg, ffprobe = find_tool("ffmpeg"), find_tool("ffprobe")
    src = os.path.join(work, "_재료")
    os.makedirs(src, exist_ok=True)
    t0 = time.perf_counter()
    voices = _voices()
    speech = {}
    texts = {"A": TEXT_A, "B": TEXT_B}
    for key, text, v in (("A", texts["A"], voices[0] if voices else None), ("B", texts["B"], voices[0] if voices else None),
                         ("A2", texts["A"], voices[1] if len(voices) > 1 else None)):
        if v and _tts(text, v, os.path.join(src, f"말{key}.wav")):
            speech[key] = os.path.join(src, f"말{key}.wav")
    if "A" not in speech or "B" not in speech:  # 윈도우가 아니면 만든 소리로
        for key, f0 in (("A", 160), ("B", 210), ("A2", 120)):
            p = os.path.join(src, f"말{key}.wav")
            _synth(ffmpeg, f"0.3*gt(mod(t*1.3,1),0.35)*(sin(2*PI*({f0}+40*mod(floor(t*1.{3 if key != 'B' else 7}),5))*t"
                           f"+2*sin(2*PI*5*t))+0.5*sin(2*PI*(600+150*mod(floor(t*1.3),3))*t))", p, 58)
            speech[key] = p
    # 긴 말소리: A + B (약 2분), 다른 목소리 판은 A2 + B
    long_a = os.path.join(src, "긴말.wav")
    _ff(ffmpeg, "-i", speech["A"], "-i", speech["B"], "-filter_complex",
        "[0:a]aresample=44100,aformat=channel_layouts=stereo[a];[1:a]aresample=44100,aformat=channel_layouts=stereo[b];"
        "[a][b]concat=n=2:v=0:a=1", long_a)
    dur = _duration(ffprobe, long_a)
    # 효과음: 윈도우 소리 중 0.5~3초짜리를 여기저기에
    fx = [p for p, d in _windows_sounds(ffprobe) if 0.5 <= d <= 3.0 and _max_db(ffmpeg, p) > -16][:12]
    if not fx:
        fx = []
        for i in range(4):
            p = os.path.join(src, f"fx{i}.wav")
            _synth(ffmpeg, f"0.5*(random(0)*2-1)*exp(-{4 + i}*t)+0.3*sin(2*PI*{900 + 400 * i}*t)*exp(-3*t)", p, 1.2)
            fx.append(p)
    rnd = random.Random(7)

    def with_fx(out: str, times: list[float], gain_db: float = -3, base: str | None = None):
        ins = ["-i", base or long_a]
        parts = ["[0:a]anull[m0]"]
        last = "m0"
        for i, t in enumerate(times):
            ins += ["-i", fx[i % len(fx)]]
            ms = int(t * 1000)
            parts.append(f"[{i + 1}:a]aresample=44100,aformat=channel_layouts=stereo,volume={gain_db}dB,"
                         f"adelay={ms}|{ms}[f{i}]")
            parts.append(f"[{last}][f{i}]amix=inputs=2:duration=first:normalize=0[m{i + 1}]")
            last = f"m{i + 1}"
        _ff(ffmpeg, *ins, "-filter_complex", ";".join(parts), "-map", f"[{last}]", "-c:a", "pcm_s16le", out)
        return out

    # 효과음 10개를 겹치지 않게 (8~11초마다 하나, 조금씩 흔들어서)
    step = (dur - 8) / 10
    many = [3 + i * step + rnd.uniform(0, step * 0.4) for i in range(10)]
    se_many = with_fx(os.path.join(src, "SE많음.wav"), many)
    se_two = with_fx(os.path.join(src, "SE두번.wav"), [many[2], many[7]])
    se_one = with_fx(os.path.join(src, "SE한번.wav"), [many[4]])
    se_quiet = with_fx(os.path.join(src, "SE작게.wav"), many, -15)
    other_voice = os.path.join(src, "다른목소리.wav")
    _ff(ffmpeg, "-i", speech.get("A2", speech["A"]), "-i", speech["B"], "-filter_complex",
        "[0:a]aresample=44100,aformat=channel_layouts=stereo[a];[1:a]aresample=44100,aformat=channel_layouts=stereo[b];"
        "[a][b]concat=n=2:v=0:a=1", other_voice)

    d = os.path.join(work, "효과음")
    os.makedirs(d, exist_ok=True)
    mp3 = ["-c:a", "libmp3lame", "-b:a", "128k"]
    files = {}

    def make(name, source, *args):
        out = os.path.join(d, name)
        _ff(ffmpeg, "-i", source, *args, out)
        files[name] = out
        return out

    make("SE없음.wav", long_a, "-c:a", "pcm_s16le")
    make("SE없음.mp3", long_a, *mp3)
    make("SE없음_64k모노.mp3", long_a, "-ac", "1", "-c:a", "libmp3lame", "-b:a", "64k")
    make("SE없음.m4a", long_a, "-c:a", "aac", "-b:a", "128k")
    make("SE없음_작게.mp3", long_a, "-af", "volume=-10dB", *mp3)
    make("SE있음.wav", se_many, "-c:a", "pcm_s16le")
    make("SE있음.mp3", se_many, *mp3)
    make("SE두번만.wav", se_two, "-c:a", "pcm_s16le")
    make("SE한번만.wav", se_one, "-c:a", "pcm_s16le")
    make("SE작게.wav", se_quiet, "-c:a", "pcm_s16le")
    make("다른목소리.wav", other_voice, "-c:a", "pcm_s16le")
    old = time.time() - 400 * 86400
    for p in files.values():
        os.utime(p, (old, old))
    say(f"- 말소리 {dur:.0f}초 (음성 합성 {voices[:2] or '없음'}), 효과음 {len(fx)}가지, 파일 {len(files)}개 "
        f"({time.perf_counter() - t0:.0f}초)")
    say("- 효과음 소리 크기: " + ", ".join(f"{os.path.basename(p)} {_peak(ffmpeg, p)}" for p in fx[:6]))
    say(f"- 말소리 크기 {_peak(ffmpeg, long_a)} · SE있음 − SE없음 차이의 크기 {_diff_peak(ffmpeg, se_many, long_a)}"
        f" · SE한번 − SE없음 {_diff_peak(ffmpeg, se_one, long_a)}")
    _tune(files, many, say)

    # ① 짝마다
    base = files["SE없음.wav"]
    expect = {
        "SE없음.mp3": "same", "SE없음_64k모노.mp3": "same", "SE없음.m4a": "same", "SE없음_작게.mp3": "same",
        "SE있음.wav": "partial", "SE있음.mp3": "partial", "SE두번만.wav": "partial", "SE한번만.wav": "partial",
        "SE작게.wav": "partial", "다른목소리.wav": "diff",
    }
    ok = total = 0
    say("\n| SE없음.wav와 견준 파일 | 기대 | 결과 | 다른 곳 | 걸린 시간 |\n|---|---|---|---|---|")
    for name, want in expect.items():
        t = time.perf_counter()
        r = audiofine.compare_files(base, _duration(ffprobe, base), files[name], _duration(ffprobe, files[name]))
        total += 1
        good = r.verdict == want or (want == "partial" and r.verdict == "diff" and name == "다른목소리.wav")
        if want == "diff" and r.verdict in ("diff", "partial"):
            good = True
        ok += good
        say(f"| {name} | {want} | {r.verdict} (밀림 {r.lag:+.2f}초, 크기 {r.level_db:+.1f}dB) | "
            f"{len(r.regions)}곳 {r.diff_secs:.1f}초 / {r.compared:.0f}초 {r.where(4)} | "
            f"{time.perf_counter() - t:.1f}초 {'✅' if good else '❌'} |")
    # 잡음이 많은 노래(하이햇)를 낮은 음질로 — 형식만 다른데 '일부 다름'으로 잘못 나오지 않는지
    song = _synth(ffmpeg, SONG_SYNTH_2, os.path.join(src, "잡음노래.wav"), 90)
    for name, args in (("잡음노래_64k모노.mp3", ["-ac", "1", "-c:a", "libmp3lame", "-b:a", "64k"]),
                       ("잡음노래_48k.opus", ["-c:a", "libopus", "-b:a", "48k"]),
                       ("잡음노래_96k.m4a", ["-c:a", "aac", "-b:a", "96k"])):
        out = os.path.join(src, name)
        _ff(ffmpeg, "-i", song, *args, out)
        r = audiofine.compare_files(song, 90, out, _duration(ffprobe, out))
        total += 1
        ok += r.verdict == "same"
        say(f"| (잡음노래.wav ↔ {name}) | same | {r.verdict} | {len(r.regions)}곳 {r.diff_secs:.1f}초 {r.where(3)} | "
            f"{'✅' if r.verdict == 'same' else '❌'} |")
    r = audiofine.compare_files(files["SE있음.wav"], _duration(ffprobe, files["SE있음.wav"]), files["SE있음.mp3"],
                                _duration(ffprobe, files["SE있음.mp3"]))
    total += 1
    ok += r.verdict == "same"
    say(f"| (SE있음.wav ↔ SE있음.mp3) | same | {r.verdict} | {len(r.regions)}곳 {r.diff_secs:.1f}초 | "
        f"{'✅' if r.verdict == 'same' else '❌'} |")
    say(f"- 효과음을 넣은 곳(초): {', '.join(f'{x:.0f}' for x in many)}")

    # ② 더빙이 다른 영상
    v = os.path.join(work, "더빙")
    os.makedirs(v, exist_ok=True)
    pic = ["-f", "lavfi", "-i", "testsrc=size=640x360:rate=25"]
    bgm = _synth(ffmpeg, SONG_SYNTH_2, os.path.join(src, "배경음.wav"), dur + 2)

    def mixed(name, voice):
        out = os.path.join(src, name)
        _ff(ffmpeg, "-i", bgm, "-i", voice, "-filter_complex",
            "[0:a]volume=-14dB[b];[1:a]aresample=44100,apad[s];[b][s]amix=inputs=2:duration=first:normalize=0",
            "-t", f"{dur:.2f}", "-ac", "2", "-c:a", "pcm_s16le", out)
        return out

    m_a = mixed("섞음_원래.wav", long_a)
    m_se = mixed("섞음_SE.wav", se_many)
    m_dub = mixed("섞음_다른목소리.wav", other_voice)

    def video(name, audio, vq):
        out = os.path.join(v, name)
        _ff(ffmpeg, *pic, "-i", audio, "-map", "0:v", "-map", "1:a", "-t", f"{dur:.2f}", "-c:v", "libx264",
            "-preset", "veryfast", *vq, "-c:a", "aac", "-b:a", "160k", out)
        os.utime(out, (old, old))
        return out

    hq = ["-crf", "20", "-vf", "scale=1280:720"]
    lq = ["-crf", "28"]
    video("원본.mp4", m_a, hq)
    video("같은소리_저화질.mp4", m_a, lq)
    video("효과음더한판.mp4", m_se, lq)
    video("다른목소리더빙.mp4", m_dub, lq)

    # ③ 1.1.12: 12분짜리 곡 — VBR MP3(길이 머리 있음·없음), 효과음 판, 긴 영상
    t1 = time.perf_counter()
    lg = os.path.join(work, "긴곡")
    os.makedirs(lg, exist_ok=True)
    long_song = _synth(ffmpeg, SONG_SYNTH_2, os.path.join(src, "긴노래.wav"), 720)
    long_base = os.path.join(src, "긴곡원본.wav")
    _ff(ffmpeg, "-i", long_song, "-stream_loop", "6", "-i", long_a, "-filter_complex",
        "[0:a]volume=-10dB[b];[1:a]aresample=44100,aformat=channel_layouts=stereo[s];"
        "[b][s]amix=inputs=2:duration=first:normalize=0", "-t", "720", "-c:a", "pcm_s16le", long_base)
    long_times = [40 + i * 110 + rnd.uniform(0, 30) for i in range(6)]
    long_se = with_fx(os.path.join(src, "긴곡SE.wav"), long_times, base=long_base)
    vbr = ["-c:a", "libmp3lame", "-q:a", "4"]
    long_files = {}
    for name, source, args in (("긴곡.wav", long_base, ["-c:a", "pcm_s16le"]),
                               ("긴곡_vbr.mp3", long_base, vbr),
                               ("긴곡_vbr_머리없음.mp3", long_base, vbr + ["-write_xing", "0"]),
                               ("긴곡SE.wav", long_se, ["-c:a", "pcm_s16le"]),
                               ("긴곡SE_vbr_머리없음.mp3", long_se, vbr + ["-write_xing", "0"])):
        out = os.path.join(lg, name)
        _ff(ffmpeg, "-i", source, *args, out)
        os.utime(out, (old, old))
        long_files[name] = out
    small = ["-f", "lavfi", "-i", "testsrc=size=320x180:rate=10"]
    for name, source, a_args in (("긴영상_원본.mp4", long_base, ["-c:a", "aac", "-b:a", "160k"]),
                                 ("긴영상_같은소리.mkv", long_base, vbr),
                                 ("긴영상_효과음.mkv", long_se, vbr)):
        out = os.path.join(lg, name)
        _ff(ffmpeg, *small, "-i", source, "-map", "0:v", "-map", "1:a", "-t", "720", "-c:v", "libx264",
            "-preset", "ultrafast", "-crf", "30", *a_args, out)
        os.utime(out, (old, old))
        long_files[name] = out
    say(f"\n긴 곡 12분 ({time.perf_counter() - t1:.0f}초에 만듦) · 효과음 넣은 곳(초): "
        f"{', '.join(f'{x:.0f}' for x in long_times)}")
    say("\n| 긴곡.wav와 견준 파일 | 기대 | ffprobe 길이 | 결과 | 다른 곳 | 걸린 시간 |\n|---|---|---|---|---|---|")
    lb = long_files["긴곡.wav"]
    for name, want in (("긴곡_vbr.mp3", "same"), ("긴곡_vbr_머리없음.mp3", "same"),
                       ("긴곡SE_vbr_머리없음.mp3", "partial")):
        t = time.perf_counter()
        r = audiofine.compare_files(lb, 720.0, long_files[name], _duration(ffprobe, long_files[name]))
        total += 1
        ok += r.verdict == want
        say(f"| {name} | {want} | {_duration(ffprobe, long_files[name]):.1f}초 | {r.verdict} (밀림 {r.lag:+.2f}초) | "
            f"{len(r.regions)}곳 {r.diff_secs:.1f}초 {r.where(6)} | {time.perf_counter() - t:.1f}초 "
            f"{'✅' if r.verdict == want else '❌'} |")

    # ④ 진짜 [중복 찾기] 화면 ('소리 정밀 검사' 켬)
    rows, win, outcome = run_dup_tab([d, v, lg], shot, say)
    groups = [sorted(os.path.basename(r["name"]) for r in rows if r["group"] == gname)
              for gname in dict.fromkeys(r["group"] for r in rows)]
    say("\n[중복 찾기] 결과 묶음:")
    for g in groups:
        say(f"- {', '.join(g)}")
    say("\n| 파일 | 위험도 | 유사도 칸 | 설명 |\n|---|---|---|---|")
    for r in rows:
        say(f"| {('★ ' if r['keeper'] else '') + r['name']} | {r['risk']}{' ☑' if r['checked'] else ''} | {r['sim']} | "
            f"{(r['tip'] or '')[:120]} |")
    by = {r["name"]: r for r in rows}
    se_names = {"SE있음.wav", "SE있음.mp3", "SE두번만.wav", "SE한번만.wav", "SE작게.wav"}
    for key, must, never in (("SE없음.wav", {"SE없음.mp3", "SE없음.m4a"}, se_names),
                             ("SE있음.wav", {"SE있음.mp3"}, {n for n in files if n.startswith("SE없음")})):
        total += 1
        g = next((g for g in groups if key in g), [])
        # 1.1.12: 짝 없는 판은 가장 큰 묶음에 '주의'(체크 안 함)로 남는다 — 체크된 채로 섞이면 안 된다
        hit = must <= set(g) and not any(by.get(n, {}).get("checked") for n in set(g) & never)
        ok += hit
        say(f"- '{key}' 묶음에 {', '.join(sorted(must))}가 있고 {('효과음 판' if key == 'SE없음.wav' else '효과음 없는 판')}은 "
            f"없거나 '주의'(체크 안 함)여야: {', '.join(g) or '묶음 없음'} {'✅' if hit else '❌'}")
    for name, short in (("효과음더한판.mp4", ("소리 일부 다름", "소리 다름", "소리 조금 다름")),
                        ("다른목소리더빙.mp4", ("소리 다름", "소리 일부 다름", "소리 조금 다름"))):
        total += 1
        r = by.get(name)
        good = bool(r) and any(x in r["sim"] for x in short) and not r["checked"]
        ok += good
        say(f"- {name}: {r['sim'] if r else '목록에 없음'} {'✅' if good else '❌'}")
    total += 1
    r = by.get("같은소리_저화질.mp4")
    good = bool(r) and "다름" not in r["sim"] and r["checked"]
    ok += good
    say(f"- 같은소리_저화질.mp4: {r['sim'] if r else '목록에 없음'}{' ☑' if r and r['checked'] else ''} "
        f"{'✅' if good else '❌'}")
    # 1.1.12: 정밀 검사 뒤에도 파일이 목록에서 사라지지 않는다 (1.1.11은 짝 없는 파일·긴 VBR 곡이 빠졌다)
    for name in ("SE두번만.wav", "SE한번만.wav", "SE작게.wav"):
        total += 1
        r = by.get(name)  # SE작게는 SE있음과 효과음 자리가 같아서 그쪽 묶음에 '안전'으로 들어갈 수 있다
        good = bool(r) and (not r["checked"] or name == "SE작게.wav")
        ok += good
        say(f"- {name}: {'목록에 있음 · ' + r['risk'] + ' · ' + r['sim'] if r else '목록에 없음'} {'✅' if good else '❌'}")
    g_long = next((g for g in groups if "긴곡.wav" in g), [])
    total += 1
    hit = {"긴곡_vbr.mp3", "긴곡_vbr_머리없음.mp3"} <= set(g_long)
    ok += hit
    say(f"- '긴곡.wav' 묶음: {', '.join(g_long) or '묶음 없음'} {'✅' if hit else '❌'}")
    total += 1
    r = by.get("긴곡SE_vbr_머리없음.mp3")  # 효과음 판끼리 따로 묶이면 거기서는 '안전'이 맞다
    g_se = next((g for g in groups if "긴곡SE_vbr_머리없음.mp3" in g), [])
    good = bool(r) and (("긴곡SE.wav" in g_se and "긴곡.wav" not in g_se) or not r["checked"])
    ok += good
    say(f"- 긴곡SE_vbr_머리없음.mp3: {', '.join(g_se)} 묶음 · {(r['risk'] + ' · ' + r['sim']) if r else '목록에 없음'} "
        f"{'✅' if good else '❌'}")
    for name, want_diff in (("긴영상_같은소리.mkv", False), ("긴영상_효과음.mkv", True)):
        total += 1
        r = by.get(name)  # 같은 소리 판은 화면이 저화질(96%)이라 '주의'일 수 있다 — 소리만 본다
        good = bool(r) and (("다름" in r["sim"]) == want_diff) and (not r["checked"] or not want_diff)
        ok += good
        say(f"- {name}: {r['sim'] + (' ☑' if r['checked'] else '') if r else '목록에 없음'} {'✅' if good else '❌'}")
    win.server.close()
    win.close()
    shutil.rmtree(src, ignore_errors=True)
    return ok, total


def _peak(ffmpeg, path) -> str:
    cp = subprocess.run([ffmpeg, "-v", "info", "-nostats", "-i", path, "-af", "volumedetect", "-f", "null", "-"],
                        capture_output=True, timeout=60)
    txt = cp.stderr.decode("utf-8", "replace")
    mx = [ln.split("max_volume:")[1].strip() for ln in txt.splitlines() if "max_volume:" in ln]
    mean = [ln.split("mean_volume:")[1].strip() for ln in txt.splitlines() if "mean_volume:" in ln]
    return f"최대 {mx[0] if mx else '?'} 평균 {mean[0] if mean else '?'}"


def _diff_peak(ffmpeg, a, b) -> str:
    cp = subprocess.run([ffmpeg, "-v", "info", "-nostats", "-i", a, "-i", b, "-filter_complex",
                         "[0:a]aresample=44100,aformat=channel_layouts=stereo[x];[1:a]aresample=44100,"
                         "aformat=channel_layouts=stereo[y];[x][y]amix=inputs=2:weights='1 -1':normalize=0,volumedetect",
                         "-f", "null", "-"], capture_output=True, timeout=60)
    txt = cp.stderr.decode("utf-8", "replace")
    mx = [ln.split("max_volume:")[1].strip() for ln in txt.splitlines() if "max_volume:" in ln]
    return mx[0] if mx else "?"


def _debug_cols(a, b, times, say):
    """효과음을 넣은 시각의 칸들을 정밀 비교가 어떻게 보는지."""
    from PIL import Image

    from bangju.core import audiofine as af

    sa = af.spectrum(a, 60)
    sb = af.spectrum(b, 60)
    if not sa or not sb:
        say("- (칸 보기 실패)")
        return
    ta = af._image(sa).transpose(Image.Transpose.TRANSPOSE).tobytes()
    tb = af._image(sb).transpose(Image.Transpose.TRANSPOSE).tobytes()
    for t in [x for x in times if x < 58][:3]:
        c0 = int(t * af.COLS)
        vals = [af._col_diff(ta, tb, c, c) for c in range(c0, c0 + 12)]
        say(f"- {t:.1f}초부터 12칸 다른 비율: " + " ".join("-" if v is None else f"{v:.2f}" for v in vals))
        c = c0 + 3
        say(f"  · 칸 {c}: 없음 {list(ta[c * af.BANDS:(c + 1) * af.BANDS])}")
        say(f"  · 칸 {c}: 있음 {list(tb[c * af.BANDS:(c + 1) * af.BANDS])}")


def _max_db(ffmpeg, path) -> float:
    txt = _peak(ffmpeg, path)
    try:
        return float(txt.split("최대 ")[1].split(" dB")[0])
    except (IndexError, ValueError):
        return -99.0


def _tune(files, times, say):
    """기준값 고르기: 형식만 다른 짝과 효과음이 다른 짝에서, 칸마다 '크게 다른 주파수 칸' 수를 센다."""
    from PIL import Image

    from bangju.core import audiofine as af

    base = files["SE없음.wav"]
    sa = af.spectrum(base, 999)
    if not sa:
        return
    ta = af._image(sa).transpose(Image.Transpose.TRANSPOSE).tobytes()
    pairs = [(n, files[n]) for n in ("SE없음.mp3", "SE없음_64k모노.mp3", "SE없음.m4a", "SE없음_작게.mp3",
                                     "SE있음.wav", "SE있음.mp3", "SE작게.wav")]
    say("\n기준값 고르기 (칸마다 들리는 범위 안에서 T dB 넘게 다른 주파수 칸 수: 가장 큰 값 / 2칸 넘는 칸 수 / "
        "3칸 넘는 칸 수, 효과음 짝은 효과음 시각 ±1초 안에서 잡힌 효과음 수)")
    say("| 짝 | 범위 | T=9dB | T=12dB | T=15dB |\n|---|---|---|---|---|")
    for name, p in pairs:
        sb = af.spectrum(p, 999)
        if not sb:
            continue
        lag = af.align(base, p, sa.cols / af.COLS, sb.cols / af.COLS) or 0
        lc = int(round(lag * af.COLS))
        ib = af._image(sb)
        # 소리 크기 맞추기 (compare와 같게)
        w = min(sa.cols, sb.cols - lc)
        la = af._image(sa).crop((0, 0, w, af.BANDS)).resize((w, 1), Image.Resampling.BOX).tobytes()
        lb = ib.crop((lc, 0, lc + w, af.BANDS)).resize((w, 1), Image.Resampling.BOX).tobytes()
        loud = sorted(la[i] - lb[i] for i in range(w) if la[i] >= af.LOUD and lb[i] > 0)
        off = loud[len(loud) // 2] if loud else 0
        if off:
            ib = ib.point([max(0, min(255, v + off)) if v else 0 for v in range(256)])
        tb = ib.transpose(Image.Transpose.TRANSPOSE).tobytes()
        for gate in (25, 35):
            cells = []
            for tdb in (9, 12, 15):
                counts = []
                for c in range(w):
                    a = ta[c * af.BANDS:(c + 1) * af.BANDS]
                    b = tb[(c + lc) * af.BANDS:(c + lc + 1) * af.BANDS]
                    m = max(max(a), max(b))
                    if m < af.LOUD_CELL:
                        counts.append(0)
                        continue
                    thr = m - gate * af.LEVEL
                    big = sum(1 for x, y in zip(a, b) if (x >= thr or y >= thr) and abs(x - y) > tdb * af.LEVEL)
                    counts.append(big)
                hit = sum(1 for t in times if max(counts[max(0, int((t - 1) * af.COLS)):int((t + 2) * af.COLS)] or [0]) >= 3)
                cells.append(f"{max(counts)} / {sum(1 for x in counts if x > 2)} / {sum(1 for x in counts if x > 3)}"
                             + (f" · 효과음 {hit}/{len(times)}" if "SE있음" in name or "SE작게" in name else ""))
            say(f"| {name} | {gate}dB | " + " | ".join(cells) + " |")
