// 영상 재생을 설계하기 전에 재 보는 것: 모아 화면(WebView2)이 어떤 영상을 그대로 틀 수 있는지, 못 트는 것은 ffmpeg 로 얼마나 빨리 바꿔 줄 수 있는지.
//   node tests/win/video-probe.mjs <exe> <결과 폴더> <ffmpeg>   (media.ps1 -Script video-probe.mjs 가 부른다)
import { execFileSync, spawn } from "node:child_process";
import { mkdirSync, rmSync, statSync } from "node:fs";
import { join, resolve } from "node:path";
import { tmpdir } from "node:os";
import { start } from "./webview.mjs";

const [exe, out, ffmpeg] = [resolve(process.argv[2]), resolve(process.argv[3]), process.argv[4]];
mkdirSync(out, { recursive: true });
const root = join(tmpdir(), "moa-video-test");
rmSync(root, { recursive: true, force: true });
const dir = join(root, "영상 [모음] #1");
mkdirSync(dir, { recursive: true });
const ff = (...a) => execFileSync(ffmpeg, ["-v", "error", "-y", ...a], { stdio: ["ignore", "inherit", "inherit"] });
const src = (s, d) => ["-f", "lavfi", "-i", `testsrc2=s=${s}:r=30:d=${d}`, "-f", "lavfi", "-i", `sine=frequency=440:duration=${d}`];

const H264 = ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-g", "60"];
const H264_10 = ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p10le", "-g", "60"];
const HEVC = ["-c:v", "libx265", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-tag:v", "hvc1", "-x265-params", "log-level=error"];
const HEVC_10 = ["-c:v", "libx265", "-preset", "ultrafast", "-pix_fmt", "yuv420p10le", "-x265-params", "log-level=error"];
const AAC = ["-c:a", "aac"];
const SAMPLES = [
  ["mp4 · H.264 · AAC", "a.mp4", [...H264, ...AAC, "-movflags", "+faststart"]],
  ["mp4 · H.264 · AAC (정보가 끝에)", "b.mp4", [...H264, ...AAC]],
  ["mp4 · H.265 · AAC", "c.mp4", [...HEVC, ...AAC]],
  ["mp4 · H.264 · AC3", "d.mp4", [...H264, "-c:a", "ac3"]],
  ["mkv · H.264 · AAC", "e.mkv", [...H264, ...AAC]],
  ["mkv · H.264 · AC3", "f.mkv", [...H264, "-c:a", "ac3"]],
  ["mkv · H.264 · E-AC3", "g.mkv", [...H264, "-c:a", "eac3"]],
  ["mkv · H.264 · DTS", "h.mkv", [...H264, "-c:a", "dca", "-strict", "-2", "-ac", "2"]],
  ["mkv · H.264 · FLAC", "i.mkv", [...H264, "-c:a", "flac"]],
  ["mkv · H.264 · Opus", "j.mkv", [...H264, "-c:a", "libopus"]],
  ["mkv · H.264 10비트 · AAC", "k.mkv", [...H264_10, ...AAC]],
  ["mkv · H.265 · AAC", "l.mkv", [...HEVC, ...AAC]],
  ["mkv · H.265 10비트 · AAC", "m.mkv", [...HEVC_10, ...AAC]],
  ["mkv · VP9 · Opus", "n.mkv", ["-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8", "-c:a", "libopus"]],
  ["mkv · AV1 · Opus", "o.mkv", ["-c:v", "libsvtav1", "-preset", "12", "-pix_fmt", "yuv420p", "-c:a", "libopus"]],
  ["webm · VP9 · Opus", "p.webm", ["-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8", "-c:a", "libopus"]],
  ["avi · Xvid · MP3", "q.avi", ["-c:v", "mpeg4", "-vtag", "xvid", "-c:a", "libmp3lame"]],
  ["wmv · WMV2 · WMA", "r.wmv", ["-c:v", "wmv2", "-c:a", "wmav2"]],
  ["ts · H.264 · AAC", "s.ts", [...H264, ...AAC]],
];
const made = [];
for (const [name, file, args] of SAMPLES) {
  try {
    ff(...src("1280x720", 20), "-shortest", ...args, join(dir, file));
    made.push([name, file]);
  } catch (e) {
    console.log("만들지 못함:", name, String(e).slice(0, 160));
  }
}
// 보통 영화처럼 긴 것 (3분, 1080p)
const long = join(dir, "긴 영상.mkv");
ff(...src("1920x1080", 180), "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-g", "120", "-b:v", "12M", "-minrate", "12M", "-maxrate", "12M", "-bufsize", "12M", "-x264-params", "nal-hrd=cbr:force-cfr=1", "-c:a", "ac3", "-b:a", "448k", long);
const longMp4 = join(dir, "긴 영상.mp4");
ff("-i", long, "-c:v", "copy", "-c:a", "aac", longMp4);

const { js, until, check, finish } = await start({ exe, out, title: "영상 재 보기 (진짜 exe)", report: "9b-video.md", temp: root, settings: { galleryFolders: [dir], musicFolders: [] } });
/** 틀어 보기: 그림 크기, 나온 장면 수, 푼 소리, 흐른 시간, 옮기는 데 걸린 시간 */
const play = (path, to = 14) =>
  js(`
  const v = document.createElement("video"); v.volume = 0.02; v.preload = "auto"; v.style.cssText = "position:fixed;left:0;top:0;width:640px;z-index:9999"; document.body.append(v);
  const wait = (ev, ms) => new Promise((ok) => { v.addEventListener(ev, () => ok(true), { once: true }); v.addEventListener("error", () => ok(false), { once: true }); setTimeout(() => ok(false), ms); });
  const t0 = performance.now(); v.src = window.__TAURI_INTERNALS__.convertFileSrc(${JSON.stringify(path)}, "moamedia");
  const ready = await wait("loadeddata", 8000); const open = Math.round(performance.now() - t0);
  const r = { ready, open, err: v.error ? v.error.code + " " + v.error.message.slice(0, 120) : "", w: v.videoWidth, h: v.videoHeight, len: Math.round(v.duration * 10) / 10 };
  if (ready) {
    await v.play().catch((e) => (r.err = String(e).slice(0, 120))); await new Promise((ok) => setTimeout(ok, 2500));
    const q = v.getVideoPlaybackQuality(); r.at = Math.round(v.currentTime * 10) / 10; r.frames = q.totalVideoFrames; r.dropped = q.droppedVideoFrames; r.sound = v.webkitAudioDecodedByteCount ?? -1;
    const t1 = performance.now(); v.currentTime = ${to}; r.moved = (await wait("seeked", 8000)) ? Math.round(performance.now() - t1) : -1; r.after = Math.round(v.currentTime * 10) / 10;
  }
  v.pause(); v.removeAttribute("src"); v.load(); v.remove(); return r;`);

try {
  await until(`return $$(".tab").length > 4`);
  check(true, "화면 엔진", await js(`return navigator.userAgent.match(/Edg\\/[\\d.]+/)?.[0] ?? navigator.userAgent`));
  for (const [name, file] of [...made, ["긴 mp4 (1080p 12Mbps · 3분)", "긴 영상.mp4"], ["긴 mkv (1080p 12Mbps · AC3)", "긴 영상.mkv"]]) {
    const r = await play(join(dir, file), file.startsWith("긴") ? 150 : 14);
    const picture = r.w > 0 && r.frames > 20;
    const sound = r.sound > 1000;
    check(picture && sound, name, r.ready ? `그림 ${picture ? "나옴" : "안 나옴"}(${r.w}×${r.h}, ${r.frames}장, 놓침 ${r.dropped}) · 소리 ${sound ? "나옴" : "안 나옴"} · 여는 데 ${r.open}ms · 옮기기 ${r.moved}ms · 2.5초 뒤 ${r.at}초 ${r.err}` : `못 엶: ${r.err || "답 없음"}`);
  }
  const types = {
    "H.264": 'video/mp4; codecs="avc1.640028"', "H.264 10비트": 'video/mp4; codecs="avc1.6E0028"', "H.265": 'video/mp4; codecs="hvc1.1.6.L120.90"', "H.265 10비트": 'video/mp4; codecs="hvc1.2.4.L120.90"', AV1: 'video/mp4; codecs="av01.0.08M.08"', VP9: 'video/mp4; codecs="vp09.00.40.08"',
    AAC: 'audio/mp4; codecs="mp4a.40.2"', AC3: 'audio/mp4; codecs="ac-3"', "E-AC3": 'audio/mp4; codecs="ec-3"', DTS: 'audio/mp4; codecs="dtsc"', FLAC: 'audio/mp4; codecs="flac"', Opus: 'audio/mp4; codecs="opus"', MP3: 'audio/mp4; codecs="mp3"',
  };
  const ok = await js(`return Object.entries(${JSON.stringify(types)}).map(([n, t]) => n + " " + (MediaSource.isTypeSupported(t) ? "됨" : "안 됨"))`);
  check(true, "조각으로 이어 붙이기(MSE)에서 되는 것", ok.join(" · "));

  // 바로 틀 수 없는 것을 ffmpeg 로: 처음 조각이 나오는 시간과 빠르기
  const toMp4 = (from, args) =>
    new Promise((done) => {
      const t0 = Date.now();
      let first = 0;
      let bytes = 0;
      const head = [];
      const p = spawn(ffmpeg, ["-v", "error", "-ss", String(from), "-i", long, "-map", "0:v:0", "-map", "0:a:0", ...args, "-movflags", "frag_keyframe+empty_moov+default_base_moof", "-f", "mp4", "pipe:1"], { stdio: ["ignore", "pipe", "inherit"] });
      p.stdout.on("data", (b) => {
        bytes += b.length;
        if (bytes > 200_000 && !first) first = Date.now() - t0;
        if (bytes < 9_000_000) head.push(b);
      });
      p.on("close", () => done({ first, all: Date.now() - t0, bytes, head: Buffer.concat(head) }));
    });
  const copy = await toMp4(60, ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k"]);
  check(copy.first > 0 && copy.first < 3000, "그림은 그대로, 소리만 AAC 로 (1분 지점부터)", `첫 조각 ${copy.first}ms · 2분치 전부 ${copy.all}ms (${Math.round(120000 / copy.all)}배속)`);
  const again = await toMp4(60, ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac"]);
  check(again.first > 0, "그림까지 다시 (그래픽카드 없이 CPU 만)", `첫 조각 ${again.first}ms · 2분치 전부 ${again.all}ms (${(120000 / again.all).toFixed(1)}배속)`);
  // 그 조각을 화면에서 이어 붙여 틀기
  const b64 = copy.head.subarray(0, 6_000_000).toString("base64");
  const mse = await js(`
    const v = document.createElement("video"); v.volume = 0.02; document.body.append(v);
    const ms = new MediaSource(); const url = URL.createObjectURL(ms); v.src = url;
    const opened = await new Promise((ok) => { ms.addEventListener("sourceopen", () => ok(true), { once: true }); v.addEventListener("error", () => ok(false), { once: true }); setTimeout(() => ok(false), 5000); });
    if (!opened) return { opened, err: v.error?.message ?? "안 열림" };
    const sb = ms.addSourceBuffer('video/mp4; codecs="avc1.640028,mp4a.40.2"'); sb.timestampOffset = 60;
    const all = Uint8Array.from(atob("${b64}"), (c) => c.charCodeAt(0));
    let err = "";
    for (let i = 0; i < all.length && !err; i += 262144) await new Promise((ok) => { sb.onupdateend = ok; sb.onerror = () => ((err = "붙이기 오류"), ok()); try { sb.appendBuffer(all.subarray(i, i + 262144)); } catch (e) { err = String(e); ok(); } });
    const from = v.buffered.length ? v.buffered.start(0) : -1; const to = v.buffered.length ? v.buffered.end(0) : -1;
    v.currentTime = Math.max(from, 60) + 0.1; await v.play().catch((e) => (err = String(e))); await new Promise((ok) => setTimeout(ok, 2000));
    const r = { opened, err, from, to, at: v.currentTime, frames: v.getVideoPlaybackQuality().totalVideoFrames, sound: v.webkitAudioDecodedByteCount }; v.pause(); v.remove(); return r;`);
  check(mse.frames > 20 && mse.sound > 1000, "조각을 이어 붙여 재생", JSON.stringify(mse));
  check(true, "파일 크기", `긴 mkv ${Math.round(statSync(long).size / 1e6)}MB`);
} catch (e) {
  check(false, "끝까지 하지 못함", String(e.stack ?? e).slice(0, 500));
}
finish();
