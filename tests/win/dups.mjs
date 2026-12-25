// 0.19.0 [중복 찾기]를 진짜 exe 와 진짜 방주로 확인한다 (GitHub 윈도우 시험).
// 지어낸 사진과 영상을 만들어 두고, 갤러리의 오른쪽 클릭에서 찾기 → 목록 → 크게 보기 → 지우기 → 되돌리기까지 화면을 눌러 본다.
//   node tests/win/dups.mjs <exe> <결과 폴더> <ffmpeg>   (media.ps1 -Script dups.mjs 가 부른다)
import { execFileSync } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, rmSync, utimesSync } from "node:fs";
import { join, parse, resolve } from "node:path";
import { sleep, start } from "./webview.mjs";

const [exe, out, ffmpeg] = [resolve(process.argv[2]), resolve(process.argv[3]), process.argv[4]];
mkdirSync(out, { recursive: true });

// ---------------------------------------------------------------- 지어낸 파일
const root = join(parse(process.cwd()).root, "moa-dups-test"); // 임시 폴더(AppData) 안의 것은 방주가 '주의'로 보므로 보통 폴더에
rmSync(root, { recursive: true, force: true });
const lib = join(root, "사진 [모음] #1 & 100%");
const sub = join(lib, "여름+여행");
const other = join(root, "다른 곳"); // 갤러리에 넣지 않은 폴더
for (const d of [sub, other]) mkdirSync(d, { recursive: true });
const ff = (...a) => execFileSync(ffmpeg, ["-v", "error", "-y", ...a], { stdio: ["ignore", "inherit", "inherit"] });
const pic = join(lib, "원본 #1.jpg");
ff("-f", "lavfi", "-i", "testsrc2=s=1600x1200:d=1", "-frames:v", "1", "-q:v", "2", pic);
ff("-i", pic, "-vf", "scale=800:600", "-q:v", "4", join(other, "작은 것.jpg"));
ff("-f", "lavfi", "-i", "mandelbrot=s=900x600", "-frames:v", "1", join(lib, "다른 그림.png"));
ff("-f", "lavfi", "-i", "smptebars=s=640x480:d=1", "-frames:v", "1", join(other, "혼자인 사진.jpg"));
ff("-f", "lavfi", "-i", "testsrc2=s=640x360:d=8:r=15", "-f", "lavfi", "-i", "sine=frequency=440:duration=8", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", join(lib, "영상.mp4"));
copyFileSync(pic, join(sub, "원본 #1 (1).jpg"));
copyFileSync(join(lib, "영상.mp4"), join(other, "영상 복사본.mp4"));
const files = [pic, join(sub, "원본 #1 (1).jpg"), join(other, "작은 것.jpg"), join(lib, "다른 그림.png"), join(other, "혼자인 사진.jpg"), join(lib, "영상.mp4"), join(other, "영상 복사본.mp4")];
const old = Date.now() / 1000 - 60 * 86400; // 최근에 바뀐 파일은 '주의'가 되므로
files.forEach((f) => utimesSync(f, old, old));

const { js, until, shot, check, finish, invoke, hand, spot } = await start({
  exe,
  out,
  title: "12. 중복 찾기 (진짜 exe + 진짜 방주)",
  report: "9c-dups.md",
  temp: root,
  settings: { galleryFolders: [lib], videoFolders: [], galleryGroup: "", gallerySort: "name", theme: "light", bangjuDir: resolve("Bangju") },
});
const tab = (name) => js(`$$(".tab").find((t) => t.textContent.trim() === "${name}").click()`);
const menu = () => js(`return $$(".menu-item .menu-label").map((m) => m.textContent)`);
const click = (sel, text) => js(`const e = $$(${JSON.stringify(sel)}).find((x) => x.textContent.includes(${JSON.stringify(text)})); e?.click(); return !!e`);
const picture = (path, q = "") =>
  js(`return await new Promise((ok) => { const i = new Image(); i.onload = () => ok(i.naturalWidth); i.onerror = () => ok(0); i.src = window.__TAURI_INTERNALS__.convertFileSrc(${JSON.stringify(path)}, "moamedia") + ${JSON.stringify(q)}; })`);
const cards = () => js(`return $$(".dp-card").map((c) => c.innerText.replace(/\\s+/g, " ").trim())`);
/** 글자와 바탕의 밝기 차이 (1~21). 4.5 부터 읽기 좋다 */
const contrast = (fg, bg) => js(`
  const rgb = (s, p) => getComputedStyle($(s))[p].match(/[\\d.]+/g).slice(0, 3).map(Number);
  const lum = (c) => { const [r, g, b] = c.map((v) => (v /= 255) <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const [a, b] = [lum(rgb(${JSON.stringify(fg)}, "color")), lum(rgb(${JSON.stringify(bg)}, "backgroundColor"))].sort((x, y) => y - x);
  return Math.round((a + 0.05) / (b + 0.05) * 10) / 10`);

try {
  await until(`return $$(".tab").length > 4`);
  await invoke("window_size", { action: "maximize" });
  await sleep(700);

  // ---------- 갤러리에서 오른쪽 클릭 → 이 사진과 같은 파일 찾기 (진짜 마우스)
  await tab("갤러리");
  await until(`return $$(".ph").length >= 4 && !$(".icon-btn.spinning")`);
  await sleep(500);
  const at = await js(`return $$(".ph").findIndex((p) => p.dataset.pick.endsWith("원본 #1.jpg"))`);
  await js(`const p = $$(".ph")[${at}]; const r = p.getBoundingClientRect(); p.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, clientX: r.left + 40, clientY: r.top + 40 }))`);
  await sleep(300);
  const items = await menu();
  check(items.includes("이 사진과 같은 파일 찾기") && items.includes("이 폴더에서 중복 찾기"), "갤러리의 오른쪽 클릭 메뉴에 중복 찾기", items.join(" · "));
  await shot("1-menu");
  await click(".menu-item", "같은 파일 찾기");
  const t0 = Date.now();
  await until(`return $$(".dp-card").length || $(".dp .fv-warn")`, 60000); // 방주가 켜지는 시간까지
  const one = await cards();
  check(one.length === 2 && one.some((c) => c.includes("(1)")) && (await js(`return $(".bj-hist-top button").textContent.trim()`)) === "← 갤러리", "같은 파일만 바로 나옴 (방주가 꺼져 있어도)", `${one.join(" / ")} · ${Date.now() - t0}ms ${(await js(`return $(".dp .fv-warn")?.textContent ?? ""`))}`);
  hand(`move ${await spot(".dp", 0, 0.5, 0.6)}; x1`);
  await sleep(600);
  check(await js(`return $$(".ph").length > 0 && !$(".dp")`), "마우스 뒤로 버튼으로 갤러리에 돌아옴");

  // ---------- 두 폴더에서 비슷한 것까지
  const before = await picture(join(other, "작은 것.jpg"));
  const go = await invoke("bangju_call", { cmd: "dups.scan", args: { folders: [lib, other], keep: [lib], kind: "media", min_mb: 0, compare: "similar", threshold: 88 } });
  check(!!go.ok?.job, "찾기를 부탁함", go.err ?? "");
  for (let i = 0; i < 200; i++) {
    const o = await invoke("bangju_call", { cmd: "dups.options", args: {} });
    if (o.ok?.last?.state !== "run") break;
    await sleep(300);
  }
  await tab("방주");
  await until(`return $$(".bj-card").length > 5`);
  await click(".bj-card", "중복 찾기");
  await until(`return $$(".dp-card").length >= 5`, 20000);
  await until(`return $$(".dp-pic img.on").length >= 5`, 20000);
  await sleep(500);
  const all = await cards();
  const groups = await js(`return $$(".dp-head").map((h) => h.innerText.replace(/\\s+/g, " ").trim())`);
  check(all.length === 5 && groups.length === 2, "같은 영상과 비슷한 사진이 묶음으로", `${groups.join(" / ")} — ${all.join(" / ")}`);
  check(all.some((c) => c.startsWith("작은 것.jpg") && c.includes("800×600")) && !all.some((c) => c.includes("혼자인")), "크기가 다른 같은 사진도, 혼자인 사진은 빼고");
  check((await js(`return $$(".dp-pic img.on").filter((i) => i.naturalWidth > 40).length`)) === 5, "썸네일 5개 (갤러리에 없는 폴더의 것도)");
  check(before === 0 && (await picture(join(other, "작은 것.jpg"))) === 800 && (await picture(join(other, "혼자인 사진.jpg"))) === 0, "방주가 찾은 파일만 화면에 줌 (찾지 않은 것은 안 줌)", `찾기 전 ${before}`);
  await shot("2-list");
  const chosen = await js(`return $(".us-pickbar b")?.textContent`);
  const level = await js(`return $$(".dp-card").map((c) => c.querySelector(".dp-level").textContent + (c.classList.contains("picked") ? " ✓" : ""))`);
  check(level.filter((l) => l === "남길 파일").length === 2 && level.some((l) => l.startsWith("안전")) && level.every((l) => l.startsWith("안전") === l.endsWith("✓")), "처음에는 '안전'만 선택되어 있음", `${level.join(" · ")} (${chosen})`);

  // ---------- 크게 보기 · 재생
  await js(`$$(".dp-card").find((c) => c.innerText.startsWith("작은 것.jpg")).click()`);
  const big = await until(`const i = $(".pv-stage > img"); return i && i.naturalWidth && getComputedStyle(i).opacity === "1" ? i.naturalWidth + " " + $(".pv-about").textContent : ""`);
  check(big?.startsWith("800 "), "누르면 크게 보기", big);
  await js(`window.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight" }))`);
  const right = await until(`const i = $(".pv-stage > img"); return i && i.naturalWidth === 1600 && getComputedStyle(i).opacity === "1" ? $(".pv-name b").textContent : ""`);
  await js(`window.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft" }))`);
  const left = await until(`const i = $(".pv-stage > img"); return i && i.naturalWidth === 800 && getComputedStyle(i).opacity === "1" ? $(".pv-name b").textContent : ""`);
  check(right && left === "작은 것.jpg", "← → 로 그 묶음의 사진끼리 비교", `${left} → ${right}`);
  await js(`$(".pv-stage").dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, clientX: 400, clientY: 300 }))`);
  await sleep(200);
  const seePhoto = await contrast(".pv .menu-item", ".pv .menu");
  await js(`$(".menu-backdrop").dispatchEvent(new MouseEvent("mousedown", { bubbles: true }))`);
  await js(`window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }))`);
  await sleep(200);
  await js(`$$(".dp-card").find((c) => c.innerText.startsWith("영상 복사본")).click()`);
  const t = await until(`const v = $(".vp video"); return v && v.currentTime > 1 ? Math.round(v.currentTime * 10) / 10 : 0`, 15000);
  check(t >= 1, "영상을 누르면 재생 (갤러리에 없는 폴더의 것도)", t + "초");
  await js(`$(".vp-stage").dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, clientX: 400, clientY: 300 }))`);
  await sleep(250);
  const see = await contrast(".vp .menu-item", ".vp .menu");
  await shot("3-player-menu");
  check(see > 7 && seePhoto > 7, "밝은 테마에서도 재생 화면·크게 보기의 오른쪽 클릭 메뉴가 또렷함 (글자와 바탕의 대비)", `영상 ${see} · 사진 ${seePhoto}`);
  await js(`$(".menu-backdrop").dispatchEvent(new MouseEvent("mousedown", { bubbles: true }))`);
  await js(`window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }))`);
  await sleep(300);

  // ---------- 0.19.1 자세한 이유
  await js(`$$(".dp-card").find((c) => c.innerText.startsWith("작은 것.jpg")).querySelector(".dp-why").click()`);
  await until(`return $$(".dp-info tbody tr").length`, 15000);
  const why = await js(`return { heads: $$(".dp-info h5").map((h) => h.textContent), rows: $$(".dp-info tbody tr").map((r) => [...r.children].map((c) => c.textContent).join(" | ") + (r.className ? " *" : "")), text: $(".dp-info-body").innerText.replace(/\\s+/g, " ") }`);
  check(why.heads.length >= 5 && why.text.includes("유사도가") && why.rows.some((r) => r.startsWith("해상도 | 800×600 | 1600×1200") && r.endsWith("*")), "자세한 이유: 왜 같은 파일로 봤는지와 두 파일 비교", `${why.heads.join(" · ")} — ${why.rows.join(" / ")}`);
  await shot("5-why");
  await js(`$("[aria-label='자세한 이유 닫기']").click()`);
  await sleep(200);

  // ---------- 지우기 → 되돌리기
  await click(".us-pickbar button", "보관함으로");
  await sleep(300);
  const ask = await js(`return $(".modal")?.innerText.replace(/\\s+/g, " ").trim() ?? ""`);
  await click(".modal button", "보관함으로");
  await until(`return $(".rn-done")`, 20000);
  const done = await js(`return $(".rn-done").innerText.replace(/\\s+/g, " ").trim()`);
  const gone = files.filter((f) => !existsSync(f)).map((f) => f.split("\\").pop());
  check(gone.length === parseInt(chosen) && gone.length > 0 && existsSync(pic) + existsSync(join(sub, "원본 #1 (1).jpg")) >= 1 && existsSync(join(lib, "영상.mp4")), "선택한 것만 보관함으로, 묶음마다 하나는 남음", `${ask} → ${done} (없어진 것: ${gone.join(", ")})`);
  await shot("4-done");
  await click(".rn-done button", "되돌리기");
  await until(`return !$(".rn-done")`, 20000);
  await sleep(800);
  check(files.every((f) => existsSync(f)) && (await js(`return $$(".dp-card").length`)) === 5, "[되돌리기]로 모두 원래 위치로", (await js(`return $(".toast")?.textContent ?? ""`)));
} catch (e) {
  check(false, "시험을 끝까지 하지 못함", String(e.stack ?? e).slice(0, 600));
  await shot("error").catch(() => {});
}
finish();
