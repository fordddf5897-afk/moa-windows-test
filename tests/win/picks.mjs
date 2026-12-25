// 0.20.0 [사진 고르기]를 진짜 exe 와 진짜 방주로 확인한다 (GitHub 윈도우 시험).
// 지어낸 사진을 만들어 두고, 갤러리의 오른쪽 클릭에서 시작해 비교 → 지우기 → 되돌리기 → 여행 폴더로 모으기 → AI 그림까지 화면을 눌러 본다.
//   node tests/win/picks.mjs <exe> <결과 폴더> <ffmpeg>   (media.ps1 -Script picks.mjs 가 부른다)
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join, parse, resolve } from "node:path";
import { sleep, start } from "./webview.mjs";

const [exe, out] = [resolve(process.argv[2]), resolve(process.argv[3])];
mkdirSync(out, { recursive: true });
const root = join(parse(process.cwd()).root, "moa-picks-test"); // 임시 폴더(AppData)가 아니라 보통 폴더에
rmSync(root, { recursive: true, force: true });
const lib = join(root, "사진 [모음] 100%");
mkdirSync(join(root, "다른 곳"), { recursive: true });
execFileSync(resolve("Bangju/.venv/Scripts/python.exe"), ["tests/win/make_photos.py", lib], { stdio: "inherit" });
const [phone, burst, ai] = ["휴대폰", "연사 #1 & 봄", "AI"].map((d) => join(lib, d));
const stray = join(root, "다른 곳", "혼자.jpg"); // 읽은 폴더가 아닌 곳
writeFileSync(stray, readFileSync(join(burst, "B0.jpg")));

const { js, until, shot, check, finish, invoke, hand, spot } = await start({
  exe,
  out,
  title: "13. 사진 고르기 (진짜 exe + 진짜 방주)",
  report: "9d-picks.md",
  temp: root,
  settings: { galleryFolders: [phone], videoFolders: [], galleryGroup: "", gallerySort: "name", theme: "light", bangjuDir: resolve("Bangju") },
});
const tab = (name) => js(`$$(".tab").find((t) => t.textContent.trim() === "${name}").click()`);
const click = (sel, text) => js(`const e = $$(${JSON.stringify(sel)}).find((x) => x.textContent.includes(${JSON.stringify(text)})); e?.click(); return !!e`);
const picture = (path, q = "") =>
  js(`return await new Promise((ok) => { const i = new Image(); i.onload = () => ok(i.naturalWidth); i.onerror = () => ok(0); i.src = window.__TAURI_INTERNALS__.convertFileSrc(${JSON.stringify(path)}, "moamedia") + ${JSON.stringify(q)}; })`);
const texts = (sel) => js(`return $$(${JSON.stringify(sel)}).map((c) => c.innerText.replace(/\\s+/g, " ").trim())`);
const key = (k, code = "") => js(`window.dispatchEvent(new KeyboardEvent("keydown", { key: ${JSON.stringify(k)}, code: ${JSON.stringify(code)} }))`);
/** 위의 버튼 한 줄에서 고르기 → 다시 묶일 때까지 */
const choose = async (chip, item) => {
  await js(`$$(".view-chip").find((c) => c.querySelector("span").textContent === ${JSON.stringify(chip)}).click()`);
  await sleep(200);
  await click(".menu-item", item);
  await sleep(300);
  await until(`return !$(".pk-wait")`);
  await sleep(300);
};
const settled = () => until(`return $$(".dp-pic img.on").length >= Math.min(3, $$(".pk-card").length)`, 20000);

try {
  await until(`return $$(".tab").length > 4`);
  await invoke("window_size", { action: "maximize" });
  await sleep(700);

  // ---------- 갤러리의 오른쪽 클릭에서
  await tab("갤러리");
  await until(`return $$(".ph").length >= 6 && !$(".icon-btn.spinning")`);
  await sleep(400);
  await js(`const p = $$(".ph")[0]; const r = p.getBoundingClientRect(); p.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, clientX: r.left + 40, clientY: r.top + 40 }))`);
  await sleep(300);
  const items = await texts(".menu-item .menu-label");
  await shot("p1-menu");
  await click(".menu-item", "이 폴더에서 사진 고르기");
  const t0 = Date.now();
  await until(`return $$(".pk-card").length || $(".pk .fv-warn")`, 60000);
  check(items.includes("이 폴더에서 사진 고르기") && (await texts(".pk-card")).length === 2 && (await texts(".dp-cond"))[0].startsWith(phone), "갤러리에서 오른쪽 클릭 → 그 폴더의 비슷한 사진", `${Date.now() - t0}ms · ${(await texts(".jk-about"))[0]}`);
  hand(`move ${await spot(".pk", 0, 0.5, 0.7)}; x1`);
  await sleep(600);
  check(await js(`return $$(".ph").length > 0 && !$(".pk")`), "마우스 뒤로 버튼으로 갤러리에 돌아옴");

  // ---------- 폴더를 골라서 (방주 창에서 쓰던 폴더로 나온다)
  const before = await picture(join(burst, "B0.jpg"));
  await tab("방주");
  await until(`return $$(".bj-card").length > 5`);
  await click(".bj-card", "사진 고르기");
  await until(`return $$(".pk-card").length`); // 방금 보던 것이 그대로
  await invoke("bangju_call", { cmd: "photos.scan", args: { folder: lib } });
  for (let i = 0; i < 200; i++) {
    const o = await invoke("bangju_call", { cmd: "photos.options", args: {} });
    if (o.ok?.last?.state !== "run") break;
    await sleep(300);
  }
  await click(".bj-hist-top button", "방주");
  await sleep(300);
  await click(".bj-card", "사진 고르기");
  await until(`return $$(".pk-card").length >= 5`, 20000);
  await settled();
  await sleep(300);
  const all = await texts(".pk-card");
  const state = await js(`return $$(".pk-card").map((c) => c.querySelector("b").textContent + (c.classList.contains("keep") ? " ★" : "") + (c.classList.contains("picked") ? " ✓" : ""))`);
  check(state.length === 5 && state.includes("B0.jpg ★") && state.includes("B1.jpg ✓") && state.includes("B2.jpg ✓") && state.includes("IMG_202.jpg ★"), "가장 선명한 사진이 ★, 나머지는 선택되어 있음", `${state.join(" · ")} — ${all.find((c) => c.startsWith("B1"))}`);
  check((await js(`return $$(".dp-pic img.on").filter((i) => i.naturalWidth > 40).length`)) === 5, "썸네일 5장 (갤러리에 없는 폴더의 것도)");
  check(before === 0 && (await picture(join(burst, "B0.jpg"))) === 1600 && (await picture(stray)) === 0, "방주가 읽은 폴더의 사진만 화면에 줌", `읽기 전 ${before}`);
  await shot("p2-similar");

  // ---------- 크게 보며 비교, 남길 사진 바꾸기 (한글 자판이어도)
  await js(`$$(".pk-card").find((c) => c.innerText.startsWith("B1.jpg")).click()`);
  const big = await until(`const i = $(".pv-stage > img"); return i && i.naturalWidth === 1600 && getComputedStyle(i).opacity === "1" ? $(".pv-about").textContent : ""`);
  await key("ArrowLeft");
  const star = await until(`return $(".pv-name b").textContent === "B0.jpg" ? $(".pv-about").textContent : ""`);
  await key("ArrowRight");
  await sleep(300);
  await shot("p3-big");
  await key("ㅏ", "KeyK");
  const now = await until(`return $(".pv-about").textContent.startsWith("★") ? $(".pv-name b").textContent : ""`);
  check(big?.includes("남길 사진보다 덜 선명해요") && big.includes("2024년 6월 1일") && star?.startsWith("★ 남길 사진") && now === "B1.jpg", "크게 보며 ← → 로 비교, K 로 남길 사진 바꾸기", `${big} / ${star} / ${now}`);
  await key("Escape");
  await sleep(300);
  await js(`$$(".pk-card").find((c) => c.innerText.startsWith("B0.jpg")).querySelector(".dp-star").click()`);
  await until(`return $$(".pk-card.keep b").some((b) => b.textContent === "B0.jpg")`);

  // ---------- 자세한 정보
  await js(`$$(".pk-card").find((c) => c.innerText.startsWith("B2.jpg")).querySelector(".dp-why").click()`);
  await until(`return $$(".dp-info tbody tr").length`);
  await sleep(300);
  const rows = await texts(".dp-info tbody tr");
  check(rows.some((r) => r.startsWith("선명함")) && (await texts(".pk-rows > div")).some((r) => r.includes("Pixel 8")), "자세한 정보: 남길 사진과의 비교표와 사진 정보", rows.slice(0, 4).join(" / "));
  await shot("p4-info");
  await js(`$("[aria-label='자세한 정보 닫기']").click()`);

  // ---------- 지우기 → 되돌리기
  await click(".us-pickbar button", "보관함으로");
  await sleep(300);
  const ask = (await texts(".modal"))[0];
  await click(".modal button", "보관함으로");
  await until(`return $(".rn-done")`, 20000);
  const left = [readdirSync(burst).join(), existsSync(join(phone, "IMG_200.jpg")), existsSync(join(phone, "IMG_202.jpg"))];
  check(left[0] === "B0.jpg" && !left[1] && left[2], "★ 만 남기고 보관함으로", `${ask} → ${(await texts(".rn-done"))[0]}`);
  await click(".rn-done button", "되돌리기");
  await until(`return !$(".rn-done")`, 20000);
  await sleep(600);
  check(readdirSync(burst).length === 3 && existsSync(join(phone, "IMG_200.jpg")) && (await texts(".pk-card")).length === 5, "[되돌리기]로 모두 제자리에, 목록에도 다시");

  // ---------- 실패 사진
  await choose("보기", "실패 사진");
  const fail = await texts(".pk-title");
  check(fail.some((t) => t.startsWith("거의 한 색")) && fail.some((t) => t.startsWith("흐림·흔들림")), "실패 사진", fail.join(" / "));

  // ---------- 여행 → 폴더 이름 바꾸기 → 폴더로 모으기
  await choose("보기", "여행·날짜별");
  const trips = await texts(".pk-title");
  await js(`$$(".pk-head").find((h) => h.innerText.includes("오사카")).querySelector(".pk-folder").click()`);
  await sleep(200);
  await js(`const i = $(".modal input"); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(i, "봄 여행: 오사카"); i.dispatchEvent(new Event("input", { bubbles: true }))`);
  await click(".modal button", "바꾸기");
  await sleep(600);
  await js(`$$(".pk-head").find((h) => h.innerText.includes("봄 여행")).querySelector(".dp-check").click()`);
  await sleep(200);
  await click(".us-pickbar button", "폴더로 모으기");
  await until(`return $(".pk-folders li")`);
  await shot("p5-collect");
  const plan = (await texts(".pk-collect"))[0];
  await click(".pk-collect .btn.primary", "옮기기");
  await until(`return $(".rn-done")`, 20000);
  const made = readdirSync(lib).find((d) => d.startsWith("봄 여행"));
  const inside = made ? readdirSync(join(lib, made)).length : 0;
  check(trips.some((t) => t.startsWith("✈") && t.includes("오사카(일본)·교토(일본)")) && made && !made.includes(":") && inside === 6 && !existsSync(join(phone, "IMG_203.jpg")), "여행 묶음을 폴더로 모으기", `${trips.join(" / ")} → ${made} (${inside}장) — ${plan}`);
  await click(".rn-done button", "되돌리기");
  await until(`return !$(".rn-done")`, 20000);
  await sleep(500);
  check(existsSync(join(phone, "IMG_203.jpg")) && !existsSync(join(lib, made)), "되돌리면 제자리로, 빈 폴더도 남지 않음");

  // ---------- AI 그림
  await choose("보기", "AI 그림");
  await choose("한 장뿐인 묶음", "같이 보기");
  await settled();
  const arts = await texts(".pk-title");
  await js(`$$(".pk-card").find((c) => c.innerText.startsWith("nai2.png")).querySelector(".dp-why").click()`);
  await until(`return $$(".pk-rows > div").length > 5`);
  await sleep(300);
  const info = await texts(".pk-rows > div");
  check(arts.some((t) => t.startsWith("작가: ask, wlop")) && arts.some((t) => t.includes("mika pikazo")) && info.some((r) => r.startsWith("프롬프트") && r.includes("artist:wlop")) && info.some((r) => r.includes("숨은 정보")), "AI 그림: 작가로 묶고 프롬프트 보기 (숨은 정보까지)", `${arts.join(" / ")} — ${info.slice(2, 5).join(" / ")}`);
  await shot("p6-ai");

  // ---------- 모든 사진 · 목록 · 정보 내보내기
  await choose("보기", "모든 사진");
  await js(`$("[aria-label='자세한 정보 닫기']")?.click()`);
  await choose("모양", "목록");
  const list = await js(`return $$(".pk-row").length`);
  await shot("p7-list");
  await click(".dp-top button", "정보 내보내기");
  await sleep(200);
  await click(".modal button", "저장");
  await until(`return $(".toast")?.textContent.includes("저장했어요")`, 15000);
  const json = join(lib, "bangju-photos.json");
  const data = existsSync(json) ? JSON.parse(readFileSync(json, "utf8")) : {};
  check(list >= 14 && data.format === "bangju-photos" && data.photos?.length === 18, "모든 사진을 목록으로, 사진 정보 내보내기", `${list}줄 · ${data.photos?.length}장`);
} catch (e) {
  check(false, "시험을 끝까지 하지 못함", String(e.stack ?? e).slice(0, 600));
  await shot("error-picks").catch(() => {});
}
finish();
