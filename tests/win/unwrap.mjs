// 0.21.0 [하위 폴더 풀기]를 진짜 exe 와 진짜 방주로 확인한다 (GitHub 윈도우 시험).
// 지어낸 폴더를 만들어 두고, 용량 보기의 오른쪽 클릭에서 시작해 이름 미리 보기 → 풀기 → 되돌리기 → 파일만 모두 → 폴더째 지우기까지 화면을 눌러 본다.
//   node tests/win/unwrap.mjs <exe> <결과 폴더> <ffmpeg>   (media.ps1 -Script unwrap.mjs 가 부른다)
import { spawn } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join, parse, relative, resolve } from "node:path";
import { sleep, start } from "./webview.mjs";

const [exe, out] = [resolve(process.argv[2]), resolve(process.argv[3])];
mkdirSync(out, { recursive: true });
const root = join(parse(process.cwd()).root, "moa-unwrap-test"); // 임시 폴더(AppData)가 아니라 보통 폴더에
rmSync(root, { recursive: true, force: true });
const lib = join(root, "받은 것 [모음] 100%");
const put = (rel, text = rel) => {
  const p = join(lib, rel);
  mkdirSync(dirname(p), { recursive: true });
  writeFileSync(p, text);
};
const deep = "아주 긴 이름의 폴더 ".repeat(6).trim();
put("표지.jpg", "원래 있던 것");
for (const n of [1, 2]) {
  put(`바람 언덕 0${n}화 #${n} & 자막\\바람 언덕 0${n}화.mkv`);
  put(`바람 언덕 0${n}화 #${n} & 자막\\표지.jpg`);
  put(`바람 언덕 0${n}화 #${n} & 자막\\자막\\한국어 ${n}.smi`);
}
put("겹친 폴더\\겹친 폴더\\글.txt");
put(`긴 경로\\${deep}\\${deep}\\${deep}\\${deep}\\끝.txt`); // 260자가 넘는 경로
put("모험 게임\\Game.exe", "MZ");
put("모험 게임\\www\\data\\System.json", "{}");
mkdirSync(join(lib, "빈 것"), { recursive: true });
const tool = join(lib, "켜 둔 도구", "moa-tool.exe");
mkdirSync(dirname(tool), { recursive: true });
copyFileSync(process.execPath, tool);
const running = spawn(tool, ["-e", "setTimeout(() => {}, 600000)"], { stdio: "ignore", windowsHide: true });
running.on("error", (e) => console.log("도구를 켜지 못함:", e.message));
running.on("exit", (code, signal) => console.log("도구가 꺼짐:", code, signal, new Date().toISOString()));
/** 폴더 안의 모든 파일과 빈 폴더 (내용까지) */
const snap = (dir = lib) =>
  readdirSync(dir, { withFileTypes: true })
    .flatMap((e) => {
      const p = join(dir, e.name);
      if (!e.isDirectory()) return e.name.endsWith(".exe") ? [relative(lib, p)] : [`${relative(lib, p)} = ${readFileSync(p, "utf8").slice(0, 200)}`];
      const inner = snap(p);
      return inner.length ? inner : [relative(lib, p) + "\\"];
    })
    .sort();

const { js, until, shot, check, finish, invoke, hand, spot } = await start({
  exe,
  out,
  title: "14. 하위 폴더 풀기 (진짜 exe + 진짜 방주)",
  report: "9e-unwrap.md",
  temp: root,
  settings: { galleryFolders: [], videoFolders: [], theme: "light", bangjuDir: resolve("Bangju") },
});
const tab = (name) => js(`$$(".tab").find((t) => t.textContent.trim() === "${name}").click()`);
const click = (sel, text) => js(`const e = $$(${JSON.stringify(sel)}).find((x) => x.textContent.includes(${JSON.stringify(text)})); e?.click(); return !!e`);
const texts = (sel) => js(`return $$(${JSON.stringify(sel)}).map((c) => c.innerText.replace(/\\s+/g, " ").trim())`);
/** 하위 폴더 줄 하나에서 */
const inRow = (name, what) => js(`const r = $$(".uw-row").find((x) => x.querySelector(".uw-name").textContent.trim() === ${JSON.stringify(name)}); ${what}`);
const listed = () => until(`return $$(".uw-row").length > 0 && !$(".jk-scan")`, 60000);
const ep = (n) => `바람 언덕 0${n}화 #${n} & 자막`;

try {
  await until(`return $$(".tab").length > 4`);
  await invoke("window_size", { action: "maximize" });
  await sleep(700);
  const first = snap();
  const long = first.find((x) => x.includes("끝.txt"));
  check(join(lib, long.split(" = ")[0]).length > 260, "시험 폴더를 만듦 (260자가 넘는 경로도)", `${first.length}개 · 가장 긴 경로 ${join(lib, long.split(" = ")[0]).length}자`);

  // ---------- 용량 보기의 오른쪽 클릭에서
  const go = await invoke("bangju_call", { cmd: "usage.scan", args: { path: root } }); // 방주가 켜지는 시간까지
  check(!!go.ok?.job, "용량 계산을 부탁함", go.err ?? "");
  for (let i = 0; i < 100; i++) {
    const p = await invoke("bangju_call", { cmd: "usage.places", args: {} });
    if (p.ok?.folders?.some((f) => f.path === root && f.saved)) break;
    await sleep(300);
  }
  await tab("방주");
  await until(`return $$(".bj-card").length > 5`);
  await click(".bj-card", "용량 보기");
  await until(`return $$(".us-places.list button").some((b) => b.textContent.trim() === "보기")`, 20000);
  await js(`$$(".us-places.list button").find((b) => b.textContent.trim() === "보기").click()`);
  await until(`return $$(".us-row").some((r) => r.textContent.includes("받은 것"))`, 20000);
  await sleep(300);
  await js(`const r = $$(".us-row").find((r) => r.textContent.includes("받은 것")); const b = r.getBoundingClientRect(); r.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, clientX: b.left + 60, clientY: b.top + 10 }))`);
  await sleep(300);
  const menu = await texts(".menu-item .menu-label");
  await click(".menu-item", "하위 폴더 풀기");
  await listed();
  await sleep(300);
  const rows = await texts(".uw-row");
  check(menu.includes("이 폴더의 하위 폴더 풀기") && rows.length === 7 && (await texts(".uw-folder"))[0].includes("받은 것"), "용량 보기에서 오른쪽 클릭 → 그 폴더의 하위 폴더", rows.join(" / "));
  const say = (n) => rows.find((r) => r.startsWith(n)) ?? "";
  check(say("모험 게임").includes("위험") && say("켜 둔 도구").includes("못 풀어요") && say("켜 둔 도구").includes("moa-tool.exe") && say("빈 것").includes("비어 있어요"), "게임은 위험, 켜져 있는 프로그램은 못 풀게", `도구 ${running.exitCode === null ? "켜져 있음" : "꺼짐"}`);
  check((await js(`return $$(".uw-row input:checked").length`)) === 0, "처음에는 아무것도 선택되어 있지 않음");
  hand(`move ${await spot(".uw", 0, 0.5, 0.7)}; x1`);
  await sleep(700);
  check(await js(`return $$(".us-row").length > 0 && !$(".uw")`), "마우스 뒤로 버튼으로 용량 보기에 돌아옴");

  // ---------- 이름 미리 보기
  await click(".us-crumbs button", "볼 곳");
  await sleep(200);
  await click(".bj-hist-top button", "방주");
  await sleep(300);
  await click(".bj-card", "하위 폴더 풀기");
  await listed(); // 방금 보던 것이 그대로
  await js(`$(".uw .candidate.head input").click()`);
  await inRow(ep(2), `r.querySelector(".uw-name").click()`);
  await inRow("겹친 폴더", `r.querySelector(".uw-name").click()`);
  await until(`return $$(".uw-to").filter((x) => x.textContent.startsWith("→")).length >= 4 && $(".us-pickbar").textContent.includes("겹쳐서")`, 15000);
  const kids = await js(`return $$(".uw-kid").map((k) => k.innerText.replace(/\\s+/g, " ").trim())`);
  const bar = (await texts(".us-pickbar"))[0];
  await shot("w1-names");
  check(bar.startsWith("폴더 5개 선택") && kids.some((k) => k.startsWith("표지.jpg → 표지 (2).jpg")) && kids.some((k) => k.startsWith("겹친 폴더\\ → 겹친 폴더")), "모두 선택하면 위험한 것은 빼고, 꺼낸 뒤 이름을 미리 보여 줌", `${bar} — ${kids.join(" / ")}`);

  // ---------- 풀기 → 되돌리기
  await click(".us-pickbar button", "풀기");
  await until(`return $(".modal")`);
  const ask = (await texts(".modal p")).join(" ");
  await click(".modal button", "풀기");
  await until(`return $(".rn-done") && !$(".jk-scan")`, 30000);
  await sleep(300);
  const after = snap();
  await shot("w2-done");
  const want = ["표지.jpg = 원래 있던 것", `표지 (1).jpg = ${ep(1)}\\표지.jpg`, `표지 (2).jpg = ${ep(2)}\\표지.jpg`, `자막\\한국어 1.smi = ${ep(1)}\\자막\\한국어 1.smi`, `자막 (1)\\한국어 2.smi = ${ep(2)}\\자막\\한국어 2.smi`, "겹친 폴더\\글.txt = 겹친 폴더\\겹친 폴더\\글.txt", "모험 게임\\Game.exe", "켜 둔 도구\\moa-tool.exe"];
  check(want.every((w) => after.includes(w)) && after.length === first.length - 1 && !existsSync(join(lib, ep(1))) && !existsSync(join(lib, "빈 것")), "한 단계만 풀기 (덮어쓰지 않고, 게임과 켜져 있는 프로그램은 그대로)", `${ask} → ${(await texts(".rn-done"))[0]} — 빠진 것: ${want.filter((w) => !after.includes(w)).join(", ") || "없음"}`);
  await click(".rn-done button", "되돌리기");
  await until(`return !$(".rn-done") && !$(".jk-scan") && $$(".uw-row").length === 7`, 30000);
  check(snap().join("\n") === first.join("\n"), "[되돌리기]로 풀기 전과 똑같이 (빈 폴더와 긴 경로까지)", (await texts(".toast"))[0] ?? "");

  // ---------- 파일만 모두 꺼내기
  await inRow("긴 경로", `r.querySelector("input").click()`);
  await inRow(ep(1), `r.querySelector("input").click()`);
  await js(`$$(".uw-modes input")[1].click()`);
  await sleep(300);
  await listed();
  await until(`return $(".us-pickbar").textContent.includes("꺼낼 것 4개")`, 15000);
  await click(".us-pickbar button", "풀기");
  await until(`return $(".modal")`);
  await click(".modal button", "풀기");
  await until(`return $(".rn-done") && !$(".jk-scan")`, 30000);
  await sleep(300);
  const flat = readdirSync(lib);
  check(["끝.txt", "바람 언덕 01화.mkv", "한국어 1.smi", "표지 (1).jpg"].every((f) => flat.includes(f)) && !flat.includes("긴 경로") && !flat.includes(ep(1)), "파일만 모두 꺼내기 (방식을 바꿔도 고른 것은 그대로, 긴 경로의 파일도)", flat.join(" · "));
  await click(".rn-done button", "되돌리기");
  await until(`return !$(".rn-done") && !$(".jk-scan") && $$(".uw-row").length === 7`, 30000);
  check(snap().join("\n") === first.join("\n"), "되돌리면 폴더 구조까지 그대로");

  // ---------- 폴더째 지우기 (Delete 키)
  await inRow(ep(2), `r.querySelector("input").click()`);
  await sleep(200);
  await js(`window.dispatchEvent(new KeyboardEvent("keydown", { key: "Delete", bubbles: true }))`);
  await until(`return $$(".modal.hold .candidate").length > 1`, 20000);
  await shot("w3-hold");
  await click(".modal.hold .btn.primary", "보관함으로");
  await until(`return !$(".modal.hold") && !$(".jk-scan") && $$(".uw-row").length === 6`, 30000);
  const h = await invoke("bangju_call", { cmd: "history.list", args: { limit: 1 } });
  const last = h.ok?.items?.[0];
  check(!existsSync(join(lib, ep(2))) && last?.screen === "폴더 다듬기" && last?.files === 1, "Delete 키로 폴더째 보관함으로", `${last?.screen} · ${last?.title}`);
} catch (e) {
  check(false, "시험을 끝까지 하지 못함", String(e.stack ?? e).slice(0, 600));
  await shot("error-unwrap").catch(() => {});
}
running.kill();
await sleep(500);
finish();
