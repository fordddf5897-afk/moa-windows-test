// 0.18.0 영상 재생과 드라이브 전체 넣기를 진짜 exe 로 확인한다 (GitHub 윈도우 시험).
// 지어낸 드라마 세 화(오프닝·엔딩 소리가 같다)를 만들어 두고 화면을 눌러 보고 읽는다. 인터넷은 안 쓴다.
//   node tests/win/video.mjs <exe> <결과 폴더> <ffmpeg>   (media.ps1 -Script video.mjs 가 부른다)
// ffmpeg 는 사용자 PC 처럼 방주 폴더의 .venv 안에서 찾게 한다 (지어낸 방주 폴더).
import { execFileSync, spawn } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { tmpdir } from "node:os";
import { sleep, start } from "./webview.mjs";

const [exe, out, ffmpeg] = [resolve(process.argv[2]), resolve(process.argv[3]), process.argv[4]];
mkdirSync(out, { recursive: true });
const root = join(tmpdir(), "moa-video-test");
try {
  execFileSync("subst", ["V:", "/D"], { stdio: "ignore" });
} catch {}
rmSync(root, { recursive: true, force: true });
const videos = join(root, "영상 [모음] #1");
const show = join(videos, "지어낸 드라마");
const trip = join(videos, "여행 & 100%");
for (const d of [show, trip]) mkdirSync(d, { recursive: true });
const ff = (...a) => execFileSync(ffmpeg, ["-v", "error", "-y", ...a], { stdio: ["ignore", "inherit", "inherit"] });

// ---------------------------------------------------------------- 지어낸 소리: 노래는 화마다 같고 나머지는 다르다
const RATE = 22050;
function music(seed, secs) {
  let s = seed * 7919 + 13;
  const r = () => ((s = (s * 1103515245 + 12345) & 0x7fffffff), s / 0x7fffffff);
  const pcm = new Float32Array(Math.round(secs * RATE));
  for (let at = 0; at < pcm.length; ) {
    const n = Math.round((0.15 + r() * 0.45) * RATE);
    for (let v = 0; v < 4; v++) {
      const [w, loud] = [(2 * Math.PI * 220 * 2 ** (Math.floor(r() * 36) / 12)) / RATE, (0.3 + r()) * 4000];
      for (let i = 0; i < n && at + i < pcm.length; i++) pcm[at + i] += loud * Math.sin(w * i) * Math.exp((-3 * i) / RATE);
    }
    at += n;
  }
  return pcm;
}
function wav(path, parts) {
  const len = parts.reduce((a, p) => a + p.length, 0);
  const b = Buffer.alloc(44 + len * 2);
  b.write("RIFF", 0, "latin1"), b.writeUInt32LE(36 + len * 2, 4), b.write("WAVEfmt ", 8, "latin1"), b.writeUInt32LE(16, 16), b.writeUInt16LE(1, 20), b.writeUInt16LE(1, 22);
  b.writeUInt32LE(RATE, 24), b.writeUInt32LE(RATE * 2, 28), b.writeUInt16LE(2, 32), b.writeUInt16LE(16, 34), b.write("data", 36, "latin1"), b.writeUInt32LE(len * 2, 40);
  let at = 44;
  for (const p of parts) for (const v of p) (b.writeInt16LE(Math.max(-32000, Math.min(32000, Math.round(v + (Math.random() - 0.5) * 500))), at), (at += 2));
  writeFileSync(path, b);
  return len / RATE;
}
const [op, ed] = [music(1, 60), music(2, 50)];
/** 화마다: 오프닝 앞, 이야기, 엔딩 뒤 (초) */
const PLAN = [[5, 210, 15], [35.5, 200, 20], [12.3, 220, 15]];
const AT = PLAN.map(([a, b]) => ({ op: [a, a + 60], ed: [a + 60 + b, a + 110 + b] }));
writeFileSync(
  join(root, "in.ass"),
  `[Script Info]\nScriptType: v4.00+\nPlayResX: 1280\nPlayResY: 720\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: 기본,맑은 고딕,52,&H00FFFFFF,&H000000FF,&H00203040,&H80000000,-1,0,0,0,100,100,0,0,1,3,1,2,40,40,40,1\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\nDialogue: 0,0:00:01.00,0:06:30.00,기본,,0,0,0,,영상 안의 자막이에요\nDialogue: 1,0:00:01.00,0:06:30.00,기본,,0,0,0,,{\\pos(300,140)\\c&H00D7FF&\\fs40\\frz12}기울어진 간판\n`,
);
const X264 = ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-g", "96"];
PLAN.forEach(([a, body, tail], i) => {
  const w = join(root, "a.wav");
  const secs = wav(w, [music(10 + i, a), op, music(20 + i, body), ed, music(30 + i, tail)]);
  const pic = ["-f", "lavfi", "-i", `testsrc2=s=640x360:r=24:d=${secs}`, "-i", w];
  if (i === 0) ff(...pic, "-i", join(root, "in.ass"), "-map", "0:v", "-map", "1:a", "-map", "1:a", "-map", "2:s", ...X264, "-c:a", "ac3", "-c:s", "ass", "-metadata:s:a:0", "language=jpn", "-metadata:s:a:1", "language=kor", "-metadata:s:s:0", "language=kor", join(show, "지어낸 드라마 E01.mkv"));
  if (i === 1) ff(...pic, "-c:v", "libx265", "-preset", "ultrafast", "-pix_fmt", "yuv420p10le", "-x265-params", "log-level=error", "-c:a", "aac", join(show, "지어낸 드라마 E02.mkv"));
  if (i === 2) ff(...pic, ...X264, "-c:a", "aac", join(show, "지어낸 드라마 E03.mp4"));
});
// '드라마 3화' 자막을 CP949 로 (Node 는 CP949 를 못 써서 바이트로: 안녕하세요)
writeFileSync(join(show, "드라마 3화.smi"), Buffer.concat([Buffer.from("<SAMI><BODY>\n<SYNC Start=1000><P Class=KRCC>"), Buffer.from("bec8b3e7c7cfbcbcbfe4", "hex"), Buffer.from("\n<SYNC Start=380000><P Class=KRCC>&nbsp;\n</BODY></SAMI>")]));
writeFileSync(join(show, "지어낸 드라마 E02.ko.srt"), "1\n00:00:01,000 --> 00:05:50,000\n<i>둘째 화</i> 자막\n");
const small = (...a) => ff("-f", "lavfi", "-i", "testsrc2=s=360x640:r=25:d=12", "-f", "lavfi", "-i", "sine=d=12", "-shortest", ...a);
small(...X264, "-c:a", "aac", join(trip, "세로 영상.mp4"));
small("-c:v", "mpeg4", "-vtag", "xvid", "-c:a", "libmp3lame", join(trip, "옛날 영상.avi"));
small("-c:v", "wmv2", "-c:a", "wmav2", join(trip, "윈도우 영상.wmv"));
small(...X264, "-c:a", "aac", join(trip, "방송.ts"));
writeFileSync(join(trip, "깨진 영상.mp4"), "not a video");

// 지어낸 드라이브: 폴더를 V: 로
const drive = join(root, "드라이브");
const PLACES = { "맨 위.mp4": 1, "모음/안쪽.mp4": 1, "Program Files/앱/프로그램.mp4": 0, "SteamLibrary/steamapps/common/게임/장면.mp4": 0, ".cache/숨김1.mp4": 0, "숨긴 폴더/숨김2.mp4": 0, "$RECYCLE.BIN/버린 것.mp4": -1, "_정리대기/보관한 것.mp4": -1 };
for (const p of Object.keys(PLACES)) {
  mkdirSync(join(drive, p, ".."), { recursive: true });
  copyFileSync(join(trip, "세로 영상.mp4"), join(drive, p));
}
mkdirSync(join(drive, "코드"));
writeFileSync(join(drive, "코드", "index.ts"), "export const a = 1;\n");
execFileSync("attrib", ["+h", join(drive, "숨긴 폴더")]);
execFileSync("subst", ["V:", drive]);

// ---------------------------------------------------------------- 켜기
const bangju = join(root, "방주");
const tools = join(bangju, ".venv", "Lib", "site-packages", "imageio_ffmpeg", "binaries");
mkdirSync(tools, { recursive: true });
copyFileSync(ffmpeg, join(tools, "ffmpeg-win-x86_64-test.exe"));
delete process.env.MOA_FFMPEG;
rmSync(join(process.env.APPDATA, "com.moa.launcher", "videos.json"), { force: true });
const { cdp, js, until, shot, check, finish, invoke, hand, spot } = await start({
  exe,
  out,
  title: "11. 영상 · 드라이브 전체 (진짜 exe)",
  report: "9b-video.md",
  temp: root,
  settings: { videoFolders: [videos], galleryFolders: [], musicFolders: [], videoView: "folders", videoSort: "name", videoSkip: "button", videoNext: true, mediaDeep: false, bangjuDir: bangju },
});
const tab = (name) => js(`$$(".tab").find((t) => t.textContent.trim() === "${name}").click()`);
const key = async (k, code = k) => {
  const text = k.length === 1 ? { text: k } : {};
  await cdp("Input.dispatchKeyEvent", { type: "keyDown", key: k, code, ...text });
  await cdp("Input.dispatchKeyEvent", { type: "keyUp", key: k, code });
};
const card = (name, folder = false) => js(`const c = $$(".vd${folder ? ".folder" : ""}").find((x) => x.textContent.includes(${JSON.stringify(name)})); c?.click(); return !!c`);
const now = () =>
  js(`const v = $(".vp-video"); const q = v?.getVideoPlaybackQuality(); return v ? { name: $(".vp-name b").textContent, about: $(".vp-name span")?.textContent ?? "", t: Math.round(v.currentTime * 10) / 10, len: Math.round(v.duration), paused: v.paused, w: v.videoWidth, h: v.videoHeight, frames: q.totalVideoFrames, sound: v.webkitAudioDecodedByteCount, error: $(".vp-error")?.textContent ?? "" } : null`);
const seek = async (t) => {
  const t0 = Date.now();
  await js(`$(".vp-video").currentTime = ${t}`);
  await until(`const v = $(".vp-video"); return !v.seeking && v.readyState >= 3 && v.currentTime > ${t} + 0.2`, 20000);
  return Date.now() - t0;
};
/** 열고 재생되기를 기다린다 */
async function open(name) {
  const t0 = Date.now();
  await card(name);
  await until(`const v = $(".vp-video"); return $(".vp-error") || (v && $(".vp-name b")?.textContent.includes(${JSON.stringify(name)}) && v.currentTime > 0 && !v.paused && v.getVideoPlaybackQuality().totalVideoFrames > 3)`, 25000);
  const wait = Date.now() - t0;
  await sleep(1500);
  return { ...(await now()), wait };
}
const plays = (r) => r && !r.error && r.w > 0 && r.frames > 15 && r.sound > 500 && !r.paused;
const tell = (r) => (r ? `${r.about} · 시작까지 ${r.wait ?? "-"}ms · ${r.w}×${r.h} · ${r.t}/${r.len}초 · 그림 ${r.frames}장 · 소리 ${r.sound}B ${r.error}` : "재생 화면 없음");
const processes = () => {
  try {
    return (execFileSync("tasklist", ["/FO", "CSV", "/NH"], { encoding: "utf8" }).match(/^"ffmpeg[^"]*"/gim) ?? []).length;
  } catch {
    return -1;
  }
};
const saved = () => JSON.parse(readFileSync(join(process.env.APPDATA, "com.moa.launcher", "videos.json"), "utf8"));

try {
  await until(`return $$(".tab").length > 4`);
  await invoke("window_size", { action: "maximize" });
  await sleep(700);
  await tab("영상");
  await until(`return $$(".vd.folder").length === 2 && !$(".icon-btn.spinning")`, 20000);
  const folders = await js(`return $$(".vd.folder").map((c) => c.innerText.replace(/\\s+/g, " ").trim())`);
  check(folders.length === 2, "영상 탭: 폴더별로", folders.join(" / "));
  // 0.18.1: 진짜 마우스로 — 빈 곳에서 끌면 폴더도 선택되고, 옆 버튼으로 뒤로·앞으로
  const bar = () => js(`return $(".us-pickbar")?.innerText.replace(/\\s+/g, " ") ?? "선택 없음"`);
  const where = () => js(`return ($(".mu-open b")?.textContent ?? "폴더 목록") + ($(".vp") ? " > " + $(".vp-name b").textContent : "")`);
  hand(`move ${await spot(".mv-scroll", 0, 0.9, 0.9)}; wait 150; down; glide ${await spot(".vd.folder", 0, 0.3, 0.5)}; wait 100; up`);
  await sleep(300);
  check((await bar()).startsWith("8개 선택") && !(await js(`return !!$(".vp, .mu-open")`)), "빈 곳에서 끌어서 폴더 선택 (진짜 마우스)", await bar());
  await js(`$(".us-pickbar .ghost")?.click()`);

  // ---------- 형식마다
  await card("여행", true);
  await until(`return $$(".vd").length === 5`);
  await until(`return $$(".vd-pic img").filter((i) => i.naturalWidth).length >= 3`, 15000);
  hand(`move ${await spot(".vd", 3, 0.5, 0.5)}; wait 150; down; glide ${await spot(".vd", 0, 0.5, 0.3)}; wait 100; up`);
  await sleep(300);
  check(/^[2-5]개 선택/.test(await bar()) && !(await js(`return !!$(".vp")`)), "그림 위에서 끌어서 선택 (진짜 마우스)", await bar());
  await js(`$(".us-pickbar .ghost")?.click()`);
  const chips = await js(`return $$(".vd").map((c) => c.querySelector("b").textContent + " " + (c.querySelector(".vd-kind")?.textContent ?? "-"))`);
  check(["세로 영상 H.264", "옛날 영상 MPEG-4", "깨진 영상 -"].every((x) => chips.includes(x)), "파일 앞부분만 읽고 코덱 표시", chips.join(" / "));
  await shot("1-folder");
  // 0.18.2 썸네일: 다른 곳에 갔다 오면 바로 나온다
  const store = join(process.env.LOCALAPPDATA, "com.moa.launcher", "thumbs");
  await until(`return $$(".vd-pic img.on").length >= 3 && $$(".vd-pic img, .vd-pic .vd-none").length === 5`, 15000);
  await js(`$(".mu-open .btn.ghost").click()`);
  await until(`return $$(".vd.folder").length === 2`, 5000);
  const back1 = await js(`const c = $$(".vd.folder").find((x) => x.textContent.includes("여행")); const t = performance.now(); c.click(); while (performance.now() - t < 3000 && !($$(".vd").length === 5 && $$(".vd-pic img.on").filter((i) => i.complete && i.naturalWidth).length >= 3)) await new Promise((r) => setTimeout(r, 5)); return Math.round(performance.now() - t)`);
  const files = existsSync(store) ? readdirSync(store) : [];
  check(back1 < 500 && files.length >= 3, "썸네일: 다시 오면 바로", `${back1}ms · 기억한 것 ${files.length}개`);
  for (const n of ["세로 영상", "옛날 영상", "윈도우 영상", "방송"]) {
    const r = await open(n);
    check(plays(r) && r.w === 360 && r.h === 640, `재생: ${n}`, tell(r));
    await key("Escape");
    await sleep(200);
  }
  const broken = await open("깨진 영상");
  check(broken?.error && !/[a-z]{4}/i.test(broken.error), "깨진 영상은 이유를 말하고 멈춤", broken?.error);
  await key("Escape");
  await sleep(200);
  await js(`$(".mu-open .btn.ghost").click()`);
  await until(`return $$(".vd.folder").length === 2`, 5000);

  // ---------- 1화: 소리만 바꿔서 (AC3)
  await card("지어낸 드라마", true);
  await until(`return $$(".vd").length === 3`);
  const e1 = await open("E01");
  check(plays(e1) && e1.about.includes("소리만"), "AC3 소리의 mkv (소리만 바꿔서)", tell(e1));
  const used = execFileSync("tasklist", ["/FO", "CSV", "/NH"], { encoding: "utf8" }).match(/ffmpeg[^"]*/i)?.[0];
  check(used?.startsWith("ffmpeg-win-x86_64-test"), "방주 폴더의 ffmpeg 를 씀", used);
  // 0.18.2 막대: 창에서는 영상 바깥에 늘 있고 (가만히 두어도), 영상과 겹치지 않는다
  hand(`move ${await spot(".vp", 0, 0.4, 0.4)}; glide ${await spot(".vp", 0, 0.5, 0.45)}; wait 3400`);
  const dock = () =>
    js(`const [v, b, t] = [".vp-video", ".vp-bottom", ".vp-top"].map((q) => $(q).getBoundingClientRect()); const on = document.elementFromPoint(b.left + 60, b.bottom - 20)?.closest(".vp-bottom"); return { cls: $(".vp").className, seen: getComputedStyle($(".vp-bottom")).opacity === "1" && !!on, apart: v.top >= t.bottom - 1 && v.bottom <= b.top + 1, bottom: Math.round(b.bottom) === innerHeight, size: innerWidth + "×" + innerHeight }`);
  const docked = (d) => d.seen && d.apart && d.bottom && !d.cls.includes("quiet");
  const inWindow = await dock();
  check(docked(inWindow) && inWindow.cls.includes("still"), "창에서는 막대가 늘 보임 (영상과 안 겹침)", JSON.stringify(inWindow));
  const ass = await until(`return $(".vp-ass")?.textContent.includes("기울어진 간판") && $(".vp-ass").textContent`, 15000);
  check(ass?.includes("영상 안의 자막이에요"), "mkv 안의 ass 자막 (꾸밈까지)", ass);
  const moved = [await seek(200), await seek(30), await seek(290)];
  const far = await now();
  check(moved.every((m) => m < 6000) && far.t > 289 && far.t < 296, "옮기기 (앞으로·뒤로·멀리)", `${moved.join(" · ")}ms → ${far.t}초`);
  await shot("2-player");
  // 소리 트랙
  await js(`$$(".vp-more").find((b) => b.getAttribute("aria-label") === "소리 트랙").click()`);
  await sleep(200);
  const tracks = await js(`return $$(".vp-panel .vp-choice").map((c) => c.textContent.trim())`);
  await js(`$$(".vp-panel .vp-choice")[1].click()`);
  await until(`const v = $(".vp-video"); return v.currentTime > 290 && !v.paused && v.readyState >= 3 && $$(".vp-panel .vp-choice")[1]?.getAttribute("aria-checked") === "true"`, 10000);
  await sleep(1000);
  const second = await now();
  check(tracks.length === 2 && plays(second) && second.t > 288, "소리 트랙 바꾸기 (보던 곳에서)", `${tracks.join(" / ")} · ${second.t}초`);
  await key("Escape");
  // 오프닝·엔딩
  const near = (a, b) => !!a && Math.abs(a[0] - b[0]) < 1.5 && Math.abs(a[1] - b[1]) < 1.5;
  await until(`return $$(".vp-mark").length === 2`, 60000);
  await sleep(300);
  const songs = Object.entries(saved().files).map(([k, v]) => [k.split("|")[0], v.op, v.ed, v.by]);
  check(songs.length === 3 || songs.filter((s) => s[1]).length >= 2, "소리를 비교해서 오프닝·엔딩 찾기", JSON.stringify(songs));
  const first = songs.find((s) => s[0].includes("e01"));
  check(near(first?.[1], AT[0].op) && near(first?.[2], AT[0].ed), "찾은 곳이 맞음 (1화)", `진짜 ${JSON.stringify(AT[0])}`);
  await seek(10);
  await until(`return !!$(".vp-skip")`, 4000);
  await key("s", "KeyS");
  await sleep(1500);
  const skipped = await now();
  check(skipped.t >= 64 && skipped.t < 70, "오프닝 건너뛰기 (S)", `10초 → ${skipped.t}초`);
  // 전체 화면
  await key("f", "KeyF");
  await sleep(1200);
  const full = await js(`return [innerWidth, innerHeight, screen.width, screen.height, !!$(".vp.full")]`);
  // 전체 화면: 가만히 두면 숨고, 1픽셀 떨리는 것으로는 다시 안 나오고, 움직이면 나온다
  hand(`move ${await spot(".vp", 0, 0.4, 0.4)}; glide ${await spot(".vp", 0, 0.5, 0.45)}`);
  await shot("3-full");
  await sleep(3200);
  const hidden = await js(`window.__bar = 0; window.__ob = new MutationObserver(() => $(".vp")?.classList.contains("quiet") || window.__bar++); window.__ob.observe($(".vp"), { attributes: true, attributeFilter: ["class"] }); return $(".vp").classList.contains("quiet")`);
  hand("shake 50");
  const shaken = await js(`return [window.__bar, $(".vp").classList.contains("quiet")]`);
  hand(`glide ${await spot(".vp", 0, 0.6, 0.5)}`);
  const shown = await js(`window.__ob.disconnect(); return !$(".vp").classList.contains("quiet")`);
  check(hidden && shaken[0] === 0 && shaken[1] && shown, "전체 화면 막대: 떨림에는 안 나오고 움직이면 나옴", JSON.stringify([hidden, shaken, shown]));
  await key("Escape");
  await sleep(1000);
  const back = await js(`return [innerWidth, innerHeight, !!$(".vp.full"), !!$(".vp")]`);
  check(full[0] === full[2] && full[1] === full[3] && full[4] && back[1] < full[1] && !back[2] && back[3], "전체 화면과 되돌아오기", `${full.join(",")} → ${back.join(",")}`);
  await sleep(3000);
  const after = await dock();
  check(docked(after), "전체 화면에서 돌아와도 막대가 늘 보임", JSON.stringify(after));
  // 0.18.3 재생하면서 창 옮기기 (진짜 마우스): 위쪽 줄의 글자를 잡아도, 영상 그림을 잡아도
  const at = () => js(`return [screenX, screenY]`);
  const pull = async (sel, fx, fy, dx, dy) => {
    const [x, y] = (await spot(sel, 0, fx, fy)).split(" ").map(Number);
    const from = await at();
    hand(`move ${x} ${y}; wait 200; down; wait 80; glide ${x + dx} ${y + dy}; wait 150; up`);
    await sleep(700);
    const to = await at();
    return [to[0] - from[0], to[1] - from[1]];
  };
  const played = (await now()).paused;
  const byName = await pull(".vp-name b", 0.1, 0.5, 60, 40);
  const byPic = await pull(".vp-stage", 0.4, 0.4, -60, -40);
  const about = (m, x, y) => Math.abs(m[0] - x) < 15 && Math.abs(m[1] - y) < 15;
  check(about(byName, 60, 40) && about(byPic, -60, -40) && (await now()).paused === played, "재생하면서 창 옮기기 (이름 줄 · 영상을 끌어서)", JSON.stringify([byName, byPic, played]));
  // 재생바를 직접 끄고 켜기: 끄면 마우스를 움직여도 안 나오고, B 로 다시
  await key("b", "KeyB");
  await sleep(400);
  const gone = await js(`return $(".vp-bottom").offsetHeight === 0 && $(".vp-stage").clientHeight === innerHeight`);
  hand(`move ${await spot(".vp", 0, 0.4, 0.4)}; glide ${await spot(".vp", 0, 0.5, 0.5)}`);
  await sleep(300);
  const still = await js(`return $(".vp-bottom").offsetHeight === 0 && getComputedStyle($(".vp-handle")).opacity === "1"`);
  await shot("3-bare");
  await key("b", "KeyB");
  await sleep(400);
  const again3 = await dock();
  check(gone && still && docked(again3), "창에서 재생바 끄고 켜기 (B)", JSON.stringify([gone, still, again3]));
  // 최대화하지 않은 작은 창, 세로로 긴 창에서도
  await invoke("window_size", { action: "maximize" });
  await sleep(900);
  const little = await dock();
  await shot("3-small");
  await invoke("window_size", { action: "tall" });
  await sleep(900);
  const tall = await dock();
  await shot("3-tall");
  check(docked(little) && docked(tall) && tall.size !== little.size, "작은 창과 세로로 긴 창에서도 막대가 늘 보임", JSON.stringify([little, tall]));
  await invoke("window_size", { action: "tall" });
  await sleep(500);
  await invoke("window_size", { action: "maximize" });
  await sleep(700);
  // 숨기면 멈춘다
  await invoke("hide_window", {});
  await sleep(800);
  const hid = await now();
  spawn(exe, [], { stdio: "ignore", detached: true }).unref();
  await sleep(2500);
  check(hid.paused && (await now()).paused, "창을 숨기면 멈춤", `${hid.t}초`);
  await key(" ", "Space");
  await sleep(600);
  // 엔딩: 뒤에 15초가 더 있으니 다음 화로 넘기지 않고 엔딩 뒤로 (0.18.3) → 다시 엔딩에서 N 이면 다음 화
  await seek(AT[0].ed[0] + 5);
  await until(`return $$(".vp-skip").length === 2`, 4000);
  const label = await js(`return $$(".vp-skip").map((b) => b.textContent).join(" / ")`);
  await shot("3-ending");
  await key("s", "KeyS");
  await sleep(1500);
  const past = await now();
  check(past.name.includes("E01") && past.t > AT[0].ed[1] - 1 && past.t < AT[0].ed[1] + 4 && label.includes("더 있어요"), "엔딩 건너뛰기: 뒤에 남은 부분부터 이어서", `${label} → ${past.name} ${past.t}초`);
  await seek(AT[0].ed[0] + 5);
  await key("n", "KeyN");
  await until(`return $(".vp-name b").textContent.includes("E02") && $(".vp-video").currentTime > 0.5 && !$(".vp-video").paused`, 25000);
  await sleep(1500);
  const e2 = await now();
  check(plays(e2) && e2.w === 640, "다음 화 (H.265 10비트: 그림을 바꿔서)", `${label} → ${tell(e2)}`);
  const srt = await until(`return $(".vp-lines")?.textContent`, 6000);
  check(srt === "둘째 화 자막", "같은 이름의 srt 자막", srt);
  const m2 = [await seek(180), await seek(120)];
  check(m2.every((m) => m < 12000) && plays(await now()), "H.265 에서 옮기기", m2.join(" · ") + "ms");
  await shot("4-h265");
  check(processes() <= 2, "ffmpeg 는 재생에 하나, 소리 비교에 하나까지", `${processes()}개`);
  await key("n", "KeyN");
  await until(`return $(".vp-name b").textContent.includes("E03") && $(".vp-video").currentTime > 0.5`, 15000);
  await sleep(1500);
  const e3 = await now();
  const smi = await until(`return $(".vp-lines")?.textContent`, 6000);
  check(plays(e3) && !e3.about.includes("바꿔"), "mp4 는 그대로 재생", tell(e3));
  check(smi === "안녕하세요", "이름이 다른 3화 자막 (CP949 smi)", smi);
  await key("Escape");
  await sleep(1200);
  check(!(await js(`return !!$(".vp")`)) && processes() === 0, "닫으면 ffmpeg 도 끝남", `${processes()}개`);
  // 마우스 옆 버튼: 앞으로 → 보던 영상, 뒤로 → 폴더, 뒤로 → 목록, 앞으로 → 폴더
  const trail = [];
  for (const b of ["x2", "x1", "x1", "x2", "x1"]) {
    hand(`move ${await spot(".mv, .vp", -1, 0.5, 0.6)}; ${b}`);
    await sleep(1500);
    trail.push(await where());
  }
  check(JSON.stringify(trail) === JSON.stringify(["지어낸 드라마 > 지어낸 드라마 E03.mp4", "지어낸 드라마", "폴더 목록", "지어낸 드라마", "폴더 목록"]), "마우스 뒤로·앞으로 버튼", trail.join(" → "));
  // 이어 보기
  await until(`return $$(".vd-strip .vd").length === 1`, 5000);
  const going = await js(`return $$(".vd-strip .vd").map((c) => c.innerText.replace(/\\s+/g, " ").trim())`);
  check(going.length === 1 && going[0].includes("E02"), "이어 보기에 보다 만 화", going.join(" / "));
  await shot("5-going");
  await js(`$(".vd-strip .vd").click()`);
  await until(`const v = $(".vp-video"); return v && v.currentTime > 100 && !v.paused && v.getVideoPlaybackQuality().totalVideoFrames > 20`, 25000);
  const again = await now();
  check(again.t > 115 && again.t < 135 && plays(again), "보던 곳부터", tell(again));
  await key("Escape");
  await sleep(500);
  const notes = saved();
  check(notes.files[Object.keys(notes.files).find((k) => k.includes("e01"))]?.done === true, "1화는 '봤어요'로 남음", Object.keys(notes.files).length + "개 적힘");

  // ---------- 한 화를 나눈 영상 (＃12-1 꼴): 다음 조각과, 오프닝을 비교할 화
  const split = join(root, "나눈 만화");
  mkdirSync(split);
  copyFileSync(join(show, "지어낸 드라마 E01.mkv"), join(split, "＃12-1　지어낸 이야기 [1999-01-01].mkv"));
  copyFileSync(join(trip, "세로 영상.mp4"), join(split, "＃12-2　다른 이야기 [1999-01-01].mp4"));
  copyFileSync(join(show, "지어낸 드라마 E03.mp4"), join(split, "＃13-1　지어낸 이야기 [1999-01-08].mp4"));
  await invoke("add_media_folder", { kind: "videos", path: split });
  await js(`location.reload()`);
  await sleep(1200);
  await until(`return $$(".tab").length > 4`);
  await tab("영상");
  await until(`return $$(".vd.folder").length === 3 && !$(".icon-btn.spinning")`, 20000);
  await card("나눈 만화", true);
  await until(`return $$(".vd").length === 3`);
  const s1 = await open("12-1");
  await until(`return $$(".vp-mark").length === 2`, 60000);
  const marks = await js(`return $$(".vp-mark").length`);
  // 화면에 먼저 보이고 파일에는 조금 뒤에 적힌다
  let piece;
  for (let i = 0; i < 20 && !piece?.op; i++) {
    await sleep(i ? 250 : 0);
    piece = Object.entries(saved().files).find(([k]) => k.includes("12-1"))?.[1];
  }
  const nextTitle = await js(`return $$(".vp-row .icon-btn")[2].title`);
  check(plays(s1) && near(piece?.op, AT[0].op) && nextTitle.includes("12-2"), "한 화를 나눈 영상의 다음 조각과 오프닝", `표시 ${marks}개 · ${JSON.stringify(piece?.op)} · ${nextTitle.replace(/\s+/g, " ")}`);
  await js(`$$(".vp-more").find((b) => b.textContent.includes("오프닝")).click()`);
  await sleep(300);
  await shot("7-song");
  await key("Escape");
  await key("Escape");
  await sleep(500);

  // ---------- 드라이브 전체
  const list = () => js(`const r = await window.__TAURI_INTERNALS__.invoke("media_list", { kind: "videos", read: false }); return { left: r.leftOut, stopped: r.stopped, names: r.items.map((x) => x.path).filter((p) => p.startsWith("V:")).map((p) => p.split("\\\\").pop()).sort() }`);
  const want = (n) => Object.entries(PLACES).filter(([, w]) => w >= n).map(([p]) => p.split("/").pop()).sort();
  const add = await invoke("add_media_folder", { kind: "videos", path: "V:\\" });
  const some = await list();
  check(add.ok && JSON.stringify(some.names) === JSON.stringify(want(1)) && some.left === 4, "드라이브 통째로 (프로그램·게임·숨김은 빼고)", `${some.names.join(", ")} · 뺀 폴더 ${some.left}개`);
  const deep = await js(`const s = await window.__TAURI_INTERNALS__.invoke("get_settings"); await window.__TAURI_INTERNALS__.invoke("save_settings", { settings: { ...s, mediaDeep: true } }).catch(() => {}); return true`);
  const all = deep && (await list());
  check(JSON.stringify(all.names) === JSON.stringify(want(0)) && all.left === 0, "'안도 보기'를 켜면 다 (휴지통·보관함은 빼고)", all.names.join(", "));
  await invoke("remove_media_folder", { kind: "videos", path: "V:\\" });
  // 윈도우가 있는 드라이브도: 훑는 동안 찾은 것부터 보이고, 빼면 바로 멈춘다
  const c = await invoke("add_media_folder", { kind: "photos", path: "C:\\" });
  await js(`location.reload()`);
  await sleep(1200);
  await until(`return $$(".tab").length > 4`);
  const t0 = Date.now();
  await tab("갤러리");
  await until(`return $$(".ph").length > 0`, 90000);
  const soon = Date.now() - t0;
  const walking = await js(`return $(".mv-note")?.textContent`);
  await shot("6-drive");
  const t1 = Date.now();
  await invoke("remove_media_folder", { kind: "photos", path: "C:\\" });
  await until(`return !$(".icon-btn.spinning")`, 60000);
  check(c.ok && soon < 90000 && !/C:\\Windows\\/i.test(walking ?? ""), "윈도우 드라이브 (C:)도 통째로", `${soon}ms 만에 첫 사진 · ${walking} · 빼면 ${Date.now() - t1}ms 뒤 멈춤`);
} catch (e) {
  check(false, "시험을 끝까지 하지 못함", String(e.stack ?? e).slice(0, 600));
  await shot("error").catch(() => {});
}
try {
  execFileSync("subst", ["V:", "/D"], { stdio: "ignore" });
} catch {}
finish();
