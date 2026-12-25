// 0.23.0 [게임 관리]를 진짜 exe 와 진짜 방주로 확인한다 (GitHub 윈도우 시험).
// 지어낸 게임 폴더로: 게임 찾기·비교 → 압축파일 지우기(그 사이 폴더가 바뀌면 안 옮김) → 두 벌 중 한쪽 → 여러 개 지우기 → 되돌리기 → 세이브 백업 → 압축 보관·풀기·압축본 지우기.
//   node tests/win/games.mjs <exe> <결과 폴더> <ffmpeg>   (media.ps1 -Script games.mjs 가 부른다)
import { existsSync, mkdirSync, readdirSync, readFileSync, renameSync, rmSync, statSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join, parse, relative, resolve } from "node:path";
import { crc32 } from "node:zlib";
import { sleep, start } from "./webview.mjs";

const [exe, out] = [resolve(process.argv[2]), resolve(process.argv[3])];
mkdirSync(out, { recursive: true });
const root = join(parse(process.cwd()).root, "moa-games-test"); // 임시 폴더(AppData)가 아니라 보통 폴더에
rmSync(root, { recursive: true, force: true });
const lib = join(root, "게임 모음 [시험] 100% & #1");
const packs = join(root, "압축본");
mkdirSync(packs, { recursive: true });

/** 쯔구르 MV 모양의 지어낸 게임 (경로 → 내용) */
const mv = (title, more = {}) => ({
  "Game.exe": "MZ" + title.padEnd(900, "."),
  "www/js/rpg_core.js": "core",
  "www/data/System.json": JSON.stringify({ gameTitle: title }),
  ...Object.fromEntries(Array.from({ length: 40 }, (_x, i) => [`www/audio/bgm/곡 ${i + 1}.ogg`, "a".repeat(200 + i * 7 + title.length * 11)])),
  ...more,
});
const put = (dir, files) => {
  for (const [rel, data] of Object.entries(files)) {
    const p = join(dir, ...rel.split("/"));
    mkdirSync(dirname(p), { recursive: true });
    writeFileSync(p, data);
  }
};
/** 압축하지 않고 묶기만 한 zip (이름은 UTF-8) */
const zip = (path, top, files) => {
  const [parts, dirs] = [[], []];
  let at = 0;
  for (const [rel, text] of Object.entries(files)) {
    const [name, data] = [Buffer.from(`${top}/${rel}`), Buffer.from(text)];
    const h = Buffer.alloc(30);
    h.writeUInt32LE(0x04034b50, 0);
    h.writeUInt16LE(20, 4);
    h.writeUInt16LE(0x800, 6);
    h.writeUInt16LE(0x5a21, 12);
    h.writeUInt32LE(crc32(data) >>> 0, 14);
    h.writeUInt32LE(data.length, 18);
    h.writeUInt32LE(data.length, 22);
    h.writeUInt16LE(name.length, 26);
    const c = Buffer.alloc(46);
    c.writeUInt32LE(0x02014b50, 0);
    c.writeUInt16LE(20, 4);
    h.copy(c, 6, 4, 30);
    c.writeUInt32LE(at, 42);
    parts.push(h, name, data);
    dirs.push(c, name);
    at += 30 + name.length + data.length;
  }
  const cd = Buffer.concat(dirs);
  const e = Buffer.alloc(22);
  e.writeUInt32LE(0x06054b50, 0);
  e.writeUInt16LE(dirs.length / 2, 8);
  e.writeUInt16LE(dirs.length / 2, 10);
  e.writeUInt32LE(cd.length, 12);
  e.writeUInt32LE(at, 16);
  writeFileSync(path, Buffer.concat([...parts, cd, e]));
};
const deep = "아주 긴 이름의 폴더 ".repeat(5).trim();
const HERO = mv("용사 이야기");
const OLD = mv("옛 모험", { "www/img/표지.png": "p".repeat(700) });
put(join(lib, "용사 이야기"), { ...HERO, "www/save/file1.rpgsave": "save-1" });
put(join(lib, "용사 이야기 (한글 패치)"), { ...HERO, "www/data/System.json": JSON.stringify({ gameTitle: "용사 이야기 K" }), "한글패치 설명.txt": "패치" });
put(join(lib, "옛 모험"), { ...OLD, "www/save/file2.rpgsave": "save-2", [`www/img/${deep}/${deep}/${deep}/${deep}/긴 경로.png`]: "긴 경로" });
put(join(lib, "분류", "달빛 카페"), { "달빛 카페.exe": "MZ".padEnd(800, "x"), "renpy/__init__.py": "", "game/options.rpy": 'define config.name = _("달빛 카페")\n', "game/saves/1-1-LT1.save": "rs", "game/images/a.png": "i".repeat(900) });
zip(join(lib, "용사 이야기 v1.0.zip"), "용사 이야기", HERO);
zip(join(lib, "옛 모험.zip"), "옛 모험", OLD);
zip(join(lib, "아직 안 푼 게임.zip"), "아직 안 푼 게임", mv("아직 안 푼 게임의 긴 제목", { "www/img/다른 것.png": "z".repeat(333) }));
const desk = join(homedir(), "Desktop", "모아 시험 용사.url");
mkdirSync(dirname(desk), { recursive: true });
writeFileSync(desk, `[InternetShortcut]\r\nURL=file:///${join(lib, "용사 이야기", "Game.exe").replaceAll("\\", "/")}\r\n`, "utf8");
const desk2 = join(dirname(desk), "모아 시험 한글.url"); // 이름이 앞부분만 같은 폴더의 바로 가기 — 같이 지워지면 안 된다
writeFileSync(desk2, `[InternetShortcut]\r\nURL=file:///${join(lib, "용사 이야기 (한글 패치)", "Game.exe").replaceAll("\\", "/")}\r\n`, "utf8");
/** 시험 폴더의 모든 파일 (크기까지) */
const snap = (dir = lib) =>
  readdirSync(dir, { withFileTypes: true })
    .flatMap((e) => (e.isDirectory() ? snap(join(dir, e.name)) : [`${relative(lib, join(dir, e.name))} = ${statSync(join(dir, e.name)).size}`]))
    .sort();

const { js, until, shot, check, finish, invoke } = await start({
  exe,
  out,
  title: "16. 게임 관리 (진짜 exe + 진짜 방주)",
  report: "9g-games.md",
  temp: root,
  settings: { galleryFolders: [], videoFolders: [], watchFolders: [], theme: "light", bangjuDir: resolve("Bangju") },
});
const click = (sel, text = "") => js(`const e = $$(${JSON.stringify(sel)}).find((x) => x.textContent.includes(${JSON.stringify(text)})); e?.click(); return !!e`);
const texts = (sel) => js(`return $$(${JSON.stringify(sel)}).map((c) => c.innerText.replace(/\\s+/g, " ").trim())`);
const rows = () => js(`return $$(".gm .rn-line").map((r) => ({ name: (r.querySelector(".us-name > span:last-child") ?? r.children[1]).textContent.trim(), on: r.querySelector("input").checked, text: r.innerText.replace(/\\s+/g, " ") }))`);
const tick = (name) => js(`$$(".gm .rn-line").find((r) => (r.querySelector(".us-name > span:last-child") ?? r.children[1]).textContent.trim() === ${JSON.stringify(name)}).querySelector("input").click()`);
const page = async (text) => {
  await click(".tk-pages button", text);
  await sleep(300);
};
const idle = (ms = 60000) => until(`return !$(".jk-scan") && !$(".modal")`, ms);
const del = () => js(`window.dispatchEvent(new KeyboardEvent("keydown", { key: "Delete", bubbles: true, cancelable: true }))`);
const undo = async () => {
  await click(".rn-done button", "되돌리기");
  await until(`return !$(".rn-done") && !$(".jk-scan")`, 60000);
  await sleep(900); // 목록을 다시 받는 동안
};
let saved = "";
let had = [];

try {
  await until(`return $$(".tab").length > 4`);
  await invoke("window_size", { action: "maximize" });
  await sleep(700);
  const first = snap();
  check(first.some((x) => join(lib, x).length > 262), "시험 폴더를 만듦 (260자가 넘는 경로도)", `${first.length}개`);

  // ---------- 게임 폴더 → 게임 찾기
  const set = await invoke("bangju_call", { cmd: "games.folders", args: { folders: [lib, join(root, "없는 폴더")] } }); // 방주가 켜지는 시간까지
  check(set.ok?.folders?.map((f) => f.there).join() === "true,false", "게임 폴더 정하기", set.err ?? "");
  const dir = await invoke("bangju_call", { cmd: "games.archive_dir", args: { path: packs } });
  saved = set.ok?.backup_dir ?? "";
  if (existsSync(saved)) had = readdirSync(saved);
  await click(".tab", "게임");
  await until(`return $$(".game-bar-btns button").length > 1`);
  await click(".game-bar-btns button", "게임 관리");
  await until(`return !!$(".gm-top") && $$(".gm .tk-pages button").length === 4`, 20000);
  check((await texts(".bj-hist-top button"))[0] === "← 게임", "게임 탭의 [게임 관리]로 열고, ← 로 돌아갈 수 있음");
  await until(`return !!$(".gm-bar .btn.primary") && !$(".gm-bar .btn.primary").disabled`, 20000); // 게임 폴더를 읽는 동안에는 눌리지 않는다
  await click(".gm-bar .btn.primary", "게임 찾기");
  await until(`return !!$(".jk-scan")`);
  await idle(120000);
  await until(`return $$(".gm .rn-line").length === 4`, 20000);
  await sleep(800);
  await shot("y1-games");
  const games = await rows();
  check(games.map((r) => r.name).sort().join() === ["달빛 카페", "옛 모험", "용사 이야기", "용사 이야기 K"].sort().join() && games.filter((r) => r.text.includes("두 벌")).length === 2 && snap().join() === first.join(), "게임 찾기: 게임 넷, 두 벌과 압축파일 표시, 파일은 그대로", games.map((r) => r.text).join(" / "));

  // ---------- 압축파일 ↔ 풀린 폴더
  await page("압축파일");
  const zips = await rows();
  await shot("y2-zips");
  check(zips.map((r) => `${r.name}:${r.on}`).sort().join() === ["아직 안 푼 게임.zip:false", "옛 모험.zip:true", "용사 이야기 v1.0.zip:true"].sort().join() && zips.filter((r) => r.text.includes("다 풀려 있음")).length === 2 && zips.some((r) => r.text.includes("풀린 폴더 없음")), "압축파일 비교: 다 풀린 것만 미리 선택", zips.map((r) => r.text).join(" / "));
  const cover = join(lib, "옛 모험", "www", "img", "표지.png");
  renameSync(cover, join(root, "표지.png")); // 비교한 뒤에 풀린 폴더가 바뀌었다
  await del();
  await until(`return !!$(".modal")`);
  const ask = (await texts(".modal p")).join(" ");
  await click(".modal .btn.primary");
  await until(`return !!$(".rn-done")`, 60000);
  await sleep(700);
  await shot("y3-zips-done");
  check(!existsSync(join(lib, "용사 이야기 v1.0.zip")) && existsSync(join(lib, "옛 모험.zip")) && existsSync(join(lib, "용사 이야기", "Game.exe")), "압축파일만 옮기고, 그 사이 폴더가 바뀐 것은 그대로 둠", `${ask} → ${(await texts(".rn-done"))[0]}`);
  renameSync(join(root, "표지.png"), cover);
  await undo();
  check(snap().join() === first.join() && (await rows()).length === 3, "[되돌리기]로 옮기기 전과 똑같이");

  // ---------- 같은 게임 두 벌
  await page("두 벌");
  const twins = await rows();
  await click(".tk-group", "차이");
  await sleep(200);
  await shot("y4-twins");
  check(twins.length === 2 && twins.filter((r) => r.text.includes("더 최근")).length === 1 && (await texts(".gm-files li")).some((x) => x.toLowerCase().includes("system.json")), "두 벌: 세이브가 있는 쪽과 다른 파일이 보임", `${twins.map((r) => r.text).join(" / ")} — ${(await texts(".gm-files li")).join(", ")}`);
  await tick("용사 이야기");
  await tick("용사 이야기 (한글 패치)"); // 한쪽만 남는다
  const only = (await rows()).filter((r) => r.on).map((r) => r.name).join();
  await click(".us-pickbar .btn.primary");
  await until(`return !!$(".gm-remove")`, 20000);
  const keep = (await texts(".gm-remove"))[0];
  await click(".gm-remove .btn.primary");
  await until(`return !!$(".rn-done")`, 60000);
  await sleep(700);
  check(only === "용사 이야기 (한글 패치)" && keep.includes("남겨요") && !existsSync(join(lib, "용사 이야기 (한글 패치)")) && existsSync(join(lib, "용사 이야기", "Game.exe")), "고른 한쪽만 보관함으로", (await texts(".rn-done"))[0]);
  await undo();
  check(snap().join() === first.join(), "되돌리면 두 벌 다 그대로");

  // ---------- 여러 개 지우기 (Delete)
  await page("게임 목록");
  await tick("용사 이야기");
  await tick("옛 모험");
  await del();
  await until(`return !!$(".gm-remove")`, 20000);
  await shot("y5-remove");
  const many = (await texts(".gm-remove"))[0];
  await click(".gm-remove .btn.primary");
  await until(`return !!$(".rn-done")`, 90000);
  await sleep(900);
  await shot("y6-removed");
  const says = (await texts(".rn-done"))[0];
  const left = (await rows()).map((r) => r.name);
  check(many.includes("게임 2개") && many.includes("바로 가기 1개") && !existsSync(join(lib, "용사 이야기")) && !existsSync(join(lib, "옛 모험")) && !existsSync(desk) && existsSync(desk2) && says.includes("세이브 2개") && left.length === 2, "여러 개 지우기: 세이브 백업 → 바로 가기까지 보관함으로 (긴 경로도)", `${says} — 남은 것: ${left.join(", ")}`);
  await undo();
  check(snap().join() === first.join() && existsSync(desk), "되돌리면 게임과 바로 가기가 모두 돌아옴");
  await until(`return $$(".gm .rn-line").length === 4`, 20000);

  // ---------- 세이브 백업 · 레지스트리 흔적
  await js(`$$(".gm .rn-line").find((r) => r.textContent.includes("달빛")).click()`);
  await until(`return !!$(".tk-detail")`);
  await click(".tk-detail button", "세이브 백업");
  await until(`return !!$(".rn-done")`, 60000);
  check(existsSync(saved) && readdirSync(saved).some((f) => f.includes("달빛")) && existsSync(join(lib, "분류", "달빛 카페", "game", "saves", "1-1-LT1.save")), "세이브 백업", (await texts(".rn-done"))[0]);
  await click(".tk-detail button", "레지스트리");
  const there = await until(`return $(".bj-hist-title")?.textContent === "프로그램 지우기" && $(".tk-pages .on")?.textContent === "남은 레지스트리"`);
  await until(`return !$(".jk-scan")`, 90000);
  await click(".bj-hist-top button", "게임 관리");
  const again = await until(`return $(".bj-hist-title")?.textContent === "게임 관리" && !!$(".tk-detail")`, 20000);
  check(there && again, "레지스트리 흔적 찾기로 갔다가 돌아옴");

  // ---------- 압축 보관 → 풀기 → 압축본 지우기
  await click(".tk-detail button", "압축 보관");
  await until(`return !!$(".game-job")`);
  await click(".game-job .btn.primary");
  await until(`return !!$(".game-job")?.innerText.includes("압축 보관했어요")`, 120000);
  const job = (await texts(".game-job"))[0] ?? "";
  await click(".game-job .btn.primary");
  await sleep(1200);
  await page("압축 보관");
  await until(`return $$(".gm .rn-line").length === 1`, 20000);
  await shot("y7-packed");
  const packed = (await rows())[0]?.text ?? "";
  check(!existsSync(join(lib, "분류", "달빛 카페", "달빛 카페.exe")) && packed.includes("압축본만") && readdirSync(packs).some((f) => f.endsWith(".7z")), "압축 보관하면 [압축 보관]에 나옴", `${dir.err ?? ""}${job} — ${packed}`);
  await js(`$$(".gm .rn-line")[0].dispatchEvent(new MouseEvent("dblclick", { bubbles: true }))`);
  await until(`return !!$(".game-job")`);
  await click(".game-job .btn.primary");
  await until(`return !!$(".game-job")?.innerText.includes("풀었어요")`, 120000);
  await click(".game-job .btn.primary");
  await until(`return $$(".gm .rn-line")[0]?.innerText.includes("풀려 있음")`, 20000);
  check(snap().join() === first.join(), "풀면 처음과 똑같이", (await rows())[0]?.text);
  await tick("달빛 카페");
  await del();
  await until(`return !!$(".modal")`);
  const drop = (await texts(".modal p")).join(" ");
  await click(".modal .btn.primary");
  await until(`return !!$(".rn-done")`, 60000);
  await sleep(700);
  check(drop.includes("그대로 남아요") && !readdirSync(packs).some((f) => f.endsWith(".7z")) && existsSync(join(lib, "분류", "달빛 카페", "달빛 카페.exe")), "압축본만 지우고 게임은 그대로", (await texts(".rn-done"))[0]);
  await undo();
  check(readdirSync(packs).some((f) => f.endsWith(".7z")), "압축본도 되돌아옴");

  // ---------- 게임이 아니에요 → 다시 넣기
  await page("게임 목록");
  await js(`$$(".gm .rn-line").find((r) => r.textContent.includes("옛 모험")).dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: 300, clientY: 400 }))`);
  await until(`return !!$(".menu-item")`);
  const menu = await texts(".menu-item");
  await click(".menu-item", "게임이 아니에요");
  await until(`return !!$(".modal")`);
  await click(".modal .btn.primary");
  await until(`return $$(".gm .rn-line").length === 3`, 30000);
  await click(".tk-tools button", "더 보기");
  await click(".menu-item", "뺀 폴더");
  await until(`return !!$(".unsure")`);
  await click(".unsure-side button", "직접 뺀");
  await sleep(200);
  await js(`$(".unsure .candidate.head input").click()`);
  await sleep(100);
  await click(".unsure .btn.primary");
  await until(`return !$$(".unsure .candidate[data-pick]").length`, 30000);
  await click(".unsure .modal-actions .btn.ghost");
  await until(`return $$(".gm .rn-line").length === 4`, 30000);
  check(menu.some((x) => x.startsWith("지우기")) && existsSync(join(lib, "옛 모험", "Game.exe")), "게임이 아니에요로 뺀 것을 여기서 다시 넣음", menu.join(" · "));
} catch (e) {
  check(false, "시험을 끝까지 하지 못함", String(e.stack ?? e).slice(0, 600));
  await shot("error-games").catch(() => {});
}
for (const p of [desk, desk2]) rmSync(p, { force: true });
if (saved && existsSync(saved)) for (const f of readdirSync(saved)) if (!had.includes(f)) rmSync(join(saved, f), { recursive: true, force: true }); // 이 시험이 만든 백업만
await sleep(300);
finish();
