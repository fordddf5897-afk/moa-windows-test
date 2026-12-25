// 0.17.0 갤러리·음악을 진짜 exe 로 확인한다 (GitHub 윈도우 시험).
// 지어낸 사진과 소리를 만들어 두고 exe 를 켠 뒤, WebView2 의 디버그 통로로 화면을 눌러 보고 읽는다.
//   node tests/win/media.mjs <exe> <결과 폴더> <ffmpeg>   (media.ps1 이 부른다)
// 인터넷도 방주도 안 쓴다.
import { execFileSync, spawn } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { tmpdir } from "node:os";
import { settingsFile, sleep, start } from "./webview.mjs";

const [exe, out, ffmpeg] = [resolve(process.argv[2]), resolve(process.argv[3]), process.argv[4]];
mkdirSync(out, { recursive: true });

// ---------------------------------------------------------------- 지어낸 파일
const root = join(tmpdir(), "moa-media-test");
rmSync(root, { recursive: true, force: true });
const pics = join(root, "사진 [모음] #1 & 100%");
const trip = join(pics, "여행+제주");
const songs = join(root, "음악 [new]");
const many = join(root, "많은 사진");
const outside = join(root, "밖");
for (const d of [trip, songs, many, outside]) mkdirSync(d, { recursive: true });
const ff = (...a) => execFileSync(ffmpeg, ["-v", "error", "-y", ...a], { stdio: ["ignore", "inherit", "inherit"] });
const color = (c, size, ...to) => ff("-f", "lavfi", "-i", `testsrc2=s=${size}:d=1,drawbox=c=${c}:t=fill:w=iw/2`, "-frames:v", "1", ...to);
color("red", "1600x1200", "-q:v", "3", join(root, "base.jpg"));
/** 찍은 날이 적힌 JPEG (카메라처럼) */
function withDate(jpg, date) {
  const t = Buffer.alloc(64);
  t.write("II*\0", 0, "latin1");
  t.writeUInt32LE(8, 4);
  const entry = (at, tag, type, n, v) => (t.writeUInt16LE(tag, at), t.writeUInt16LE(type, at + 2), t.writeUInt32LE(n, at + 4), t.writeUInt32LE(v, at + 8));
  t.writeUInt16LE(1, 8);
  entry(10, 0x8769, 4, 1, 26);
  t.writeUInt16LE(1, 26);
  entry(28, 0x9003, 2, 20, 44);
  t.write(date + "\0", 44, "latin1");
  const app1 = Buffer.concat([Buffer.from("Exif\0\0", "latin1"), t]);
  const head = Buffer.from([0xff, 0xd8, 0xff, 0xe1, 0, 0]);
  head.writeUInt16BE(app1.length + 2, 4);
  return Buffer.concat([head, app1, jpg.subarray(2)]);
}
const base = readFileSync(join(root, "base.jpg"));
writeFileSync(join(trip, "찍은 날 있는 사진 #1.jpg"), withDate(base, "2019:03:05 10:20:30"));
writeFileSync(join(outside, "밖의 사진.jpg"), base);
color("blue", "800x1600", join(trip, "Screenshot_20210704_101112.png"));
color("green", "900x600", join(pics, "그림 100%.webp"));
color("yellow", "640x480", join(pics, "a&b=c.bmp"));
color("cyan", "640x480", "-pix_fmt", "rgb24", join(pics, "스캔.tif"));
ff("-f", "lavfi", "-i", "testsrc2=s=320x240:d=1:r=5", join(pics, "움직임.gif"));
ff("-f", "lavfi", "-i", "testsrc2=s=640x360:d=2:r=10", "-pix_fmt", "yuv420p", join(pics, "영상.mp4"));
writeFileSync(join(pics, "깨진 사진.jpg"), "not a picture");
writeFileSync(join(pics, "메모.txt"), "x");
for (let i = 0; i < 2500; i++) copyFileSync(join(root, "base.jpg"), join(many, `IMG_2015${String((i % 12) + 1).padStart(2, "0")}${String((i % 28) + 1).padStart(2, "0")}_${String(100000 + i).slice(0, 6)}.jpg`));
color("magenta", "300x300", join(root, "cover.png"));
const FORMATS = [
  ["mp3", []], ["m4a", ["-c:a", "aac"]], ["aac", ["-c:a", "aac"]], ["flac", []], ["ogg", ["-c:a", "libvorbis"]], ["opus", ["-c:a", "libopus"]], ["wav", []], ["wma", ["-c:a", "wmav2"]],
];
const made = [];
FORMATS.forEach(([ext, codec], i) => {
  const pic = ["mp3", "m4a", "flac"].includes(ext) ? ["-i", join(root, "cover.png"), "-map", "0:a", "-map", "1:v", "-c:v", "copy", "-disposition:v", "attached_pic"] : [];
  try {
    ff("-f", "lavfi", "-i", `sine=frequency=${300 + i * 60}:duration=12`, ...pic, ...codec, "-metadata", `title=노래 ${ext}`, "-metadata", "artist=지어낸 가수", "-metadata", "album=시험 앨범", "-metadata", `track=${i + 1}`, join(songs, `${i + 1} [${ext}] #곡.${ext}`));
    made.push(ext);
  } catch (e) {
    console.log("만들지 못함:", ext, String(e).slice(0, 200));
  }
});

// ---------------------------------------------------------------- 켜기
const { cdp, js, until, shot, check, finish, invoke, hand, spot } = await start({
  exe,
  out,
  title: "10. 갤러리 · 음악 (진짜 exe)",
  report: "9a-media.md",
  temp: root,
  settings: { galleryFolders: [pics], musicFolders: [songs], galleryGroup: "month", gallerySort: "new", gallerySize: "m", musicView: "songs" },
});
const tab = (name) => js(`$$(".tab").find((t) => t.textContent.trim() === "${name}").click()`);
const key = async (k, mod = 0) => {
  const text = k === " " ? { text: " " } : {};
  await cdp("Input.dispatchKeyEvent", { type: "keyDown", key: k, code: k === " " ? "Space" : k, modifiers: mod, ...text });
  await cdp("Input.dispatchKeyEvent", { type: "keyUp", key: k, code: k === " " ? "Space" : k, modifiers: mod });
};
/** 이 주소의 그림이 열리나 (너비, 안 열리면 0) */
const picture = (path, q = "") =>
  js(`return await new Promise((ok) => { const i = new Image(); i.onload = () => ok(i.naturalWidth); i.onerror = () => ok(0); i.src = window.__TAURI_INTERNALS__.convertFileSrc(${JSON.stringify(path)}, "moamedia") + ${JSON.stringify(q)}; })`);

try {
  await until(`return $$(".tab").length > 4`);

  // ---------- 갤러리 (창을 최대화해서 모든 칸이 그려지게)
  await invoke("window_size", { action: "maximize" });
  await sleep(700);
  await tab("갤러리");
  await until(`return $$(".ph").length >= 8 && !$(".icon-btn.spinning")`);
  await until(`return $$(".ph img.on").length >= 6`, 20000);
  await sleep(1500);
  const heads = await js(`return $$(".vg-head").map((h) => h.textContent.trim())`);
  check(heads.some((h) => h.startsWith("2019년 3월")) && heads.some((h) => h.startsWith("2021년 7월")), "사진 속 날짜와 파일 이름의 날짜로 달을 나눔", heads.join(" · "));
  const tiles = await js(`return $$(".ph").map((p) => { const i = p.querySelector("img"); return [p.dataset.pick.split("\\\\").pop(), i ? i.naturalWidth + "×" + i.naturalHeight : (p.querySelector(".ph-none")?.textContent ?? "빈 칸"), i?.src.includes("k=thumb") ? "윈도우 썸네일" : i ? "원본" : ""] })`);
  const bad = tiles.filter(([n, s]) => !/\d+×\d+/.test(s.replace(/^0×0$/, "")) !== n.startsWith("깨진"));
  check(tiles.length === 8 && !bad.length, "썸네일: jpg·png·webp·bmp·tif·gif·mp4 (깨진 사진은 이름만)", tiles.map((t) => t.join(" ")).join(" / "));
  check(tiles.filter((t) => t[2] === "윈도우 썸네일").length >= 6, "윈도우가 만든 작은 그림을 씀");
  await shot("1-gallery");
  const first = () => js(`return $(".vg-head").textContent.trim().split("월")[0] + "월 · " + $(".view-flip").textContent`);
  const before = await first();
  await js(`$(".view-flip").click()`);
  await sleep(400);
  const flipped = await first();
  await js(`$(".view-flip").click()`);
  await sleep(400);
  check(flipped.startsWith("2019년 3월") && before !== flipped && (await first()) === before, "정렬 이름을 누르면 순서가 반대로, 또 누르면 다시", `${before} → ${flipped}`);
  // 크게 보기: 원본 크기
  await js(`$$(".ph").find((p) => p.dataset.pick.includes("찍은 날")).click()`);
  const big = await until(`const i = $(".pv-stage > img"); return i && i.naturalWidth && getComputedStyle(i).opacity === "1" ? i.naturalWidth + "×" + i.naturalHeight + " · " + $(".pv-about").textContent : ""`);
  check(big?.startsWith("1600×1200"), "크게 보기 (이름에 #·%·[ ] 가 있어도)", big);
  await shot("2-viewer");
  await cdp("Input.dispatchMouseEvent", { type: "mouseWheel", x: 400, y: 300, deltaX: 0, deltaY: -240 });
  await sleep(400);
  const zoomed = await js(`return $(".pv-about").textContent`);
  check(zoomed !== big?.split(" · ").slice(1).join(" · ") && /\d+%/.test(zoomed), "휠로 확대", zoomed);
  const seen = [];
  await key("Home");
  for (let i = 0; i < 7; i++) {
    await until(`const i = $(".pv-stage > img"); return $(".pv-none") || (i && i.naturalWidth && getComputedStyle(i).opacity === "1")`, 8000);
    seen.push(await js(`const i = $(".pv-stage > img"); return $(".pv-name b").textContent + " " + (i ? i.naturalWidth + "×" + i.naturalHeight : "못 보여 줌") + ($(".pv-note") ? " (윈도우 미리보기)" : "")`));
    await key("ArrowRight");
    await sleep(120);
  }
  check(seen.length === 7 && seen.every((s) => s.startsWith("깨진") === s.includes("못 보여 줌")) && seen.some((s) => s.startsWith("스캔.tif") && s.includes("미리보기")), "← → 로 모든 사진 (tif 는 윈도우 미리보기)", seen.join(" / "));
  await key("Escape");
  await sleep(200);
  check(await js(`return !$(".pv") && !!$(".mv")`), "Esc 로 닫으면 갤러리로 (창은 그대로)");
  // 0.18.1: 진짜 마우스로 끌기와 옆 버튼
  const seenBy = [];
  for (const b of ["x2", "x1", "x2"]) {
    hand(`move ${await spot(".mv", 0, 0.5, 0.6)}; ${b}`);
    await sleep(500);
    seenBy.push(await js(`return $(".pv-name b")?.textContent ?? "갤러리"`));
  }
  await key("Escape");
  await sleep(200);
  check(seenBy[0] !== "갤러리" && seenBy[1] === "갤러리" && seenBy[2] === seenBy[0], "마우스 뒤로·앞으로 버튼 (크게 보기 ↔ 갤러리)", seenBy.join(" → "));
  await js(`$(".mv-scroll").scrollTop = 0`);
  await sleep(300);
  hand(`move ${await spot(".ph", 0, 0.5, 0.5)}; wait 150; down; glide ${await spot(".ph", 2, 0.5, 0.5)}; wait 100; up`);
  await sleep(300);
  const dragged = await js(`return $(".us-pickbar b")?.textContent ?? "선택 없음"`);
  await js(`$(".us-pickbar .ghost")?.click()`);
  check(/^[2-8]개$/.test(dragged) && !(await js(`return !!$(".pv")`)), "끌어서 선택 (진짜 마우스)", dragged);

  // ---------- 내어 주면 안 되는 것
  const q = (p) => picture(p);
  const denied = [await q(join(outside, "밖의 사진.jpg")), await q(pics + "\\..\\밖\\밖의 사진.jpg"), await q(join(root, "base.jpg")), await picture(join(outside, "밖의 사진.jpg"), "?k=thumb&s=256")];
  check((await q(join(trip, "찍은 날 있는 사진 #1.jpg"))) === 1600 && denied.every((w) => w === 0), "고른 폴더 밖의 파일은 화면에 주지 않음", denied.join(","));
  const no = [await invoke("add_media_folder", { kind: "photos", path: "C:\\Windows" }), await invoke("add_media_folder", { kind: "photos", path: "C:\\Windows\\Web" }), await invoke("add_media_folder", { kind: "photos", path: trip })];
  check(no.every((r) => r.err), "윈도우 폴더와 이미 넣은 폴더 안은 넣지 않음", no.map((r) => r.err).join(" / "));

  // ---------- 많은 사진
  const more = await invoke("add_media_folder", { kind: "photos", path: many });
  const t0 = Date.now();
  const list = await js(`const a = performance.now(); const r = await window.__TAURI_INTERNALS__.invoke("media_list", { kind: "photos", read: false }); const b = performance.now(); const s = await window.__TAURI_INTERNALS__.invoke("media_list", { kind: "photos", read: true }); return [r.items.length, r.todo, Math.round(b - a), Math.round(performance.now() - b)]`);
  check(more.ok && list[0] === 2508 && list[1] === 2500, "사진 2,500장 넣기", `훑기 ${list[2]}ms · 날짜 읽기 ${list[3]}ms (전체 ${Date.now() - t0}ms)`);
  await js(`location.reload()`);
  await sleep(1500);
  await until(`return $$(".tab").length > 4`);
  await tab("갤러리");
  await until(`return $$(".ph").length > 10`);
  const y = await js(`const s = $(".mv-scroll"); s.scrollTop = s.scrollHeight / 2; return s.scrollHeight`);
  const t1 = Date.now();
  await until(`return $$(".ph").length > 10 && $$(".ph").every((p) => p.querySelector("img.on, .ph-none"))`, 30000);
  check(await js(`return $$(".ph").length < 200 && $$(".ph img.on").length > 10`), "길게 굴려도 보이는 것만 그림", `전체 높이 ${y}px · 그린 칸 ${await js(`return $$(".ph").length`)}개 · 썸네일이 다 나오기까지 ${Date.now() - t1}ms`);
  await shot("3-many");
  const saved = JSON.parse(readFileSync(settingsFile, "utf8"));
  check(saved.galleryFolders.length === 2 && saved.musicFolders.length === 1 && saved.hotkey, "고른 폴더가 설정에 남음", saved.galleryFolders.length);

  // ---------- 음악
  await tab("음악");
  await until(`return $$(".vg .mu-row").length === ${made.length} && !$(".icon-btn.spinning")`);
  const table = await js(`return $$(".vg .mu-row").map((r) => r.innerText.replace(/\\s+/g, " ").trim())`);
  check(table.filter((r) => /노래 \S+ 지어낸 가수 시험 앨범 [A-Z0-9]{3,4} 0:1[23]/.test(r)).length >= made.length - 2, "제목·가수·앨범·종류·길이 (mp3·m4a·flac·ogg·opus·wma)", table.join(" / "));
  const say = () => js(`return { title: $(".pb-text b")?.textContent, at: $(".pb-seek span")?.textContent, len: $$(".pb-seek span")[1]?.textContent, state: $(".pb-play")?.getAttribute("aria-label"), toast: $(".toast")?.textContent ?? "" }`);
  const results = [];
  for (const ext of made.filter((e) => e !== "wma")) {
    await js(`const r = $$(".vg .mu-row").find((r) => r.dataset.pick.endsWith(".${ext}")); r.dispatchEvent(new MouseEvent("dblclick", { bubbles: true }))`);
    await sleep(2600);
    const s = await say();
    results.push([ext, s.title === undefined || !(await js(`return $(".mu-row.now")?.dataset.pick.endsWith(".${ext}") ?? false`)) ? "다른 곡" : `${s.at}/${s.len} ${s.state}`]);
  }
  check(results.every(([, r]) => /^0:0[1-4]\/0:1[1-3] 일시정지$/.test(r)), "형식마다 실제로 재생됨", results.map((r) => r.join(" ")).join(" · "));
  await shot("4-music");
  // 앨범 그림 · 건너뛰기 · 다음 곡 · 창을 숨겨도 계속
  await js(`$$(".vg .mu-row").find((r) => r.dataset.pick.endsWith(".mp3")).dispatchEvent(new MouseEvent("dblclick", { bubbles: true }))`);
  const cover = await until(`const i = $(".pb .mu-cover img"); return i && i.naturalWidth ? i.naturalWidth : 0`, 6000);
  check(cover > 40, "앨범 그림", `${cover}px`);
  await js(`const i = $(".pb-seek input"); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(i, "9"); i.dispatchEvent(new Event("input", { bubbles: true })); i.dispatchEvent(new PointerEvent("pointerup", { bubbles: true }))`);
  await sleep(700);
  const moved = await say();
  check(/^0:(09|10)$/.test(moved.at), "듣던 곳 옮기기", moved.at);
  await tab("홈");
  await until(`return $(".pb-text b")?.textContent !== ${JSON.stringify(moved.title)}`, 8000);
  const next = await say();
  check(next.title !== moved.title && next.state === "일시정지", "다른 탭에 있어도 끝나면 다음 곡으로", `${moved.title} → ${next.title}`);
  await invoke("hide_window", {});
  await sleep(4000);
  const hidden = await say();
  await sleep(2000);
  const later = await say();
  check(hidden.state === "일시정지" && later.at !== hidden.at, "창을 숨겨도 계속 재생", `${hidden.at} → ${later.at}`);
  spawn(exe, [], { stdio: "ignore", detached: true }).unref(); // 다시 켜면 창이 나온다
  await sleep(2500);
  await tab("음악");
  await sleep(400);
  await key(" ");
  await sleep(300);
  const paused = await say();
  check(paused.state === "재생", "Space 로 일시정지", paused.state);
  await js(`$$(".view-chip")[0].click()`);
  await sleep(150);
  await js(`$$(".menu-item").find((m) => m.textContent.includes("앨범")).click()`);
  await until(`return $$(".mu-card").length`);
  await sleep(800);
  check(await js(`return $$(".mu-card").some((c) => c.textContent.includes("시험 앨범"))`), "앨범으로 보기", (await js(`return $$(".mu-card").map((c) => c.innerText.replace(/\\s+/g, " ").trim())`)).join(" / "));
  await shot("5-albums");
  check(statSync(join(process.env.LOCALAPPDATA, "com.moa.launcher", "music.json")).size > 100, "읽은 것을 기억해 둠");
  check(existsSync(join(trip, "찍은 날 있는 사진 #1.jpg")) && existsSync(join(songs, "1 [mp3] #곡.mp3")), "사진과 노래 파일은 그대로");
} catch (e) {
  check(false, "시험을 끝까지 하지 못함", String(e.stack ?? e).slice(0, 600));
  await shot("error").catch(() => {});
}
finish();
