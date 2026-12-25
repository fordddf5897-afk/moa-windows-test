// 0.26.0 완전히 종료를 진짜 exe 와 진짜 방주로 확인한다 (GitHub 윈도우 시험).
// 할 일이 없으면 바로 끝나는지, 하던 일(게임·방주의 압축 보관)이 있으면 물어보는지, 끝낸 뒤에도 방주가 맡은 일을 다 하고 스스로 꺼지는지,
// 화면이 멈춰 있어도 끝나는지. 게임은 이름을 바꾼 node.exe.
//   node tests/win/quit.mjs <exe> <결과 폴더> <ffmpeg>   (media.ps1 -Script quit.mjs 가 부른다)
import { randomFillSync } from "node:crypto";
import { execFileSync } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { dirname, join, parse, resolve } from "node:path";
import { settingsFile, sleep, start } from "./webview.mjs";

const [exe, out] = [resolve(process.argv[2]), resolve(process.argv[3])];
mkdirSync(out, { recursive: true });
/** Wine 에는 PowerShell 과 방주가 없다 → 창 밖에서 누르는 것과 방주 일은 진짜 윈도우에서만 */
const wine = existsSync("C:\\windows\\system32\\winecfg.exe");
const root = join(parse(process.cwd()).root, "moa-quit-test");
rmSync(root, { recursive: true, force: true });

const count = (name) => execFileSync("tasklist", ["/FI", `IMAGENAME eq ${name}`, "/FO", "CSV", "/NH"], { encoding: "utf8" }).split("\n").filter((l) => l.toLowerCase().includes(name)).length;
const wait = async (f, ms) => {
  for (const end = Date.now() + ms; Date.now() < end; await sleep(250)) if (f()) return true;
  return f();
};
const secs = (t) => `${((Date.now() - t) / 1000).toFixed(1)}초`;
const win = (what) => execFileSync("powershell", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "tests/win/window.ps1", what], { encoding: "utf8", windowsHide: true }).trim();

/** 창 밖에서 종료: 알림 아이콘의 메뉴와 같은 길 (quit::ask) */
const outside = () => execFileSync(exe, ["--quit"], { stdio: "ignore", windowsHide: true });

const data = dirname(settingsFile);
const game = join(root, "게임", "종료 시험 게임", "quitgame.exe");
mkdirSync(dirname(game), { recursive: true });
copyFileSync(process.execPath, game);
const endGame = () => {
  try {
    execFileSync("taskkill", ["/F", "/IM", "quitgame.exe"], { stdio: "ignore" });
  } catch {}
};
endGame();
/** 압축에 시간이 걸리는 큰 게임 (줄어들지 않는 내용) */
const lib = join(root, "게임 모음");
const packs = join(root, "압축본");
const big = join(lib, "오래 걸리는 모험");
mkdirSync(join(big, "www", "js"), { recursive: true });
mkdirSync(join(big, "www", "data"), { recursive: true });
mkdirSync(packs, { recursive: true });
writeFileSync(join(big, "Game.exe"), "MZ".padEnd(900, "."));
writeFileSync(join(big, "www", "js", "rpg_core.js"), "core");
writeFileSync(join(big, "www", "data", "System.json"), JSON.stringify({ gameTitle: "오래 걸리는 모험" }));
const FILES = 24;
if (!wine) for (let i = 0; i < FILES; i++) writeFileSync(join(big, "www", `자료 ${i}.bin`), randomFillSync(Buffer.alloc(24 << 20)));

const settings = { theme: "light", galleryFolders: [], videoFolders: [], watchFolders: [], wallpaperHome: false, wallpaperRest: false, playLog: true, hideAfterLaunch: false, hideOnBlur: false, tabOrder: [], tabsHidden: [], bangjuDir: resolve("Bangju") };
const open = async (more) => {
  const m = await start({ exe, out, title: "18. 완전히 종료 (진짜 exe + 진짜 방주)", report: "9i-quit.md", temp: root, settings: { ...settings, ...more } });
  const press = async () => {
    if (!wine) return m.hand("press 17 16 81"); // Ctrl+Shift+Q
    void m.js(`window.dispatchEvent(new KeyboardEvent("keydown", { key: "Q", code: "KeyQ", ctrlKey: true, shiftKey: true, bubbles: true, cancelable: true }))`); // Wine: 디버그 통로의 키가 화면까지 안 올 때가 있다
  };
  await m.until(`return $$(".tab").length > 4 && !!$(".top input")`);
  await sleep(500);
  return { ...m, press, list: () => m.js(`return $$(".quit-list li").map((x) => x.innerText.replace(/\\s+/g, " ").trim())`) };
};
const gone = (ms) => wait(() => !count("moa-launcher.exe"), ms);

let m = await open({});
const { check, finish } = m;
try {
  // ---------- 창 닫기 = 언제나 숨기기
  if (!wine) {
    win("close");
    await sleep(1200);
    check(win("visible") === "no" && count("moa-launcher.exe") === 1, "창 닫기(Alt+F4·작업 표시줄)는 숨기기만", win("visible"));
    await m.invoke("front_window");
    await sleep(800);
    check(win("visible") === "yes", "숨은 창을 다시 앞으로");
  }
  // ---------- 하던 일이 없으면 종료 단축키(처음 값 Ctrl+Shift+Q)로 바로
  let t = Date.now();
  await m.press();
  check(await gone(8000), "하던 일이 없으면 Ctrl+Shift+Q 로 바로 끝남", secs(t));
  const place = join(data, ".window-state.json");
  check(existsSync(place) && Date.now() - statSync(place).mtimeMs < 20000, "창의 크기·위치를 적고 끝남");

  // ---------- 하던 일이 있으면 물어본다
  const dataFile = join(data, "data.json");
  const d = existsSync(dataFile) ? JSON.parse(readFileSync(dataFile, "utf8")) : { version: 1 };
  d.manualEntries = [...(d.manualEntries ?? []).filter((e) => e.id !== "quitgame"), { id: "quitgame", name: "종료 시험 게임", source: "manual", kind: "game", target: game, args: '-e "setInterval(()=>{},1000)"', workDir: dirname(game), location: game }];
  writeFileSync(dataFile, JSON.stringify(d));
  m = await open({ closeQuits: true }); // 0.26.0 에서 쓰던 설정이 남아 있어도 읽힌다
  // 0.26.0 앱 탭에는 게임이 없고, 게임 탭과 검색에는 있다
  const names = async (tab) => {
    await m.js(`$$(".tab")[${tab}].click()`);
    await sleep(500);
    return m.js(`return $$("main [data-tile-id]").map((x) => x.querySelector(".tile-name").textContent)`);
  };
  const [apps, games] = [await names(1), await names(2)];
  const lit = await m.js(`return $$(".tab.on").map((x) => x.innerText).join()`);
  check((wine || apps.length > 0) && !apps.includes("종료 시험 게임") && games.includes("종료 시험 게임") && (await m.js(`return $$(".tab")[1].innerText`)).startsWith("앱") && lit.startsWith("게임"), "앱 탭에는 게임이 없고 게임 탭에 있음", `앱 ${apps.length} · 게임 ${games.length} · 켜진 탭 ${lit}`);
  const run = await m.invoke("launch_app", { id: "quitgame", asAdmin: false, japanese: null });
  const seen = await m.until(`return (await window.__TAURI_INTERNALS__.invoke("play_summary")).playing.length`, 40000);
  check(!run.err && seen === 1, "게임을 켜서 플레이 시간을 적는 중", run.err ?? "");
  let job = "";
  if (!wine) {
    const call = (cmd, args) => m.invoke("bangju_call", { cmd, args });
    await call("games.folders", { folders: [lib] });
    await call("games.archive_dir", { path: packs });
    await call("games.scan", { extra: [] });
    await m.until(`return !(await window.__TAURI_INTERNALS__.invoke("bangju_call", { cmd: "job.list", args: {} })).jobs.length`, 60000);
    const r = await call("games.archive", { path: big, backup_saves: false, after: "hold", confirmed: true });
    job = r.ok?.job ?? "";
    check(!!job, "방주가 큰 게임을 압축 보관하기 시작", r.err ?? job);
    await m.invoke("hide_window");
    await sleep(800);
    t = Date.now();
    outside(); // 알림 아이콘의 완전히 종료와 같은 길: 숨어 있어도 창을 띄워 물어본다
    const asked = await m.until(`return !!$(".quit")`, 6000);
    await sleep(700);
    check(asked && win("visible") === "yes" && count("moa-launcher.exe") === 1, "숨어 있을 때 종료하면 창을 띄워 물어봄", secs(t));
  } else {
    await m.press();
    await m.until(`return !!$(".quit")`, 6000);
  }
  const list = await m.list();
  await m.shot("ask");
  check(list.some((x) => x.includes("게임: 종료 시험 게임")) && (wine || list.some((x) => /^방주: 게임 압축 보관/.test(x) && x.includes("끝까지"))), "무엇을 하고 있는지 보임", list.join(" / "));
  check((await m.js(`return document.activeElement?.textContent`)) === "취소", "처음에는 [취소]에", await m.js(`return document.activeElement?.textContent`));
  await m.js(`$(".quit").dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }))`);
  await sleep(4000); // 화면이 들었으니 3초가 지나도 스스로 끝나지 않아야 한다
  check(!(await m.js(`return !!$(".quit")`)) && count("moa-launcher.exe") === 1, "취소하면 그대로 켜져 있음 (4초 뒤에도)");
  await m.press();
  await m.until(`return !!$(".quit")`, 6000);
  await sleep(300);
  t = Date.now();
  await m.press();
  check(await gone(8000), "물어볼 때 Ctrl+Shift+Q 를 한 번 더 누르면 끝남", secs(t));
  const ended = Date.now();
  const saved = existsSync(join(data, "playing.json")) ? JSON.parse(readFileSync(join(data, "playing.json"), "utf8")) : [];
  check(saved.length === 1 && count("quitgame.exe") >= 1, "하던 게임은 그대로이고, 거기까지 적어 둠 (다시 켜면 이어서 셈)", JSON.stringify(saved[0]?.play ?? {}).slice(0, 160));

  // ---------- 모아가 꺼진 뒤에도 방주는 맡은 일을 끝까지, 그리고 스스로 꺼진다
  if (!wine) {
    const packed = () => readdirSync(packs, { recursive: true }).filter((f) => /\.7z$/i.test(String(f)));
    const early = !existsSync(big);
    const ok = await wait(() => packed().length === 1 && !existsSync(big), 240000);
    const size = packed().map((f) => statSync(join(packs, String(f))).size)[0] ?? 0;
    check(ok && !early && size > (FILES * 24 - 1) << 20, "모아가 꺼진 뒤에 방주가 압축 보관을 끝까지 함", `${secs(ended)} 뒤에 끝남 · 압축본 ${(size / 2 ** 20).toFixed(0)}MB${early ? " · 끄기 전에 이미 끝나 있었음" : ""}`);
    const t2 = Date.now();
    check(await wait(() => !count("pythonw.exe"), 120000), "그 뒤 방주도 스스로 꺼짐", secs(t2));
  }

  // ---------- 화면이 멈춰도 끝난다
  if (!wine) {
    endGame();
    m = await open({});
    void m.cdp("Runtime.evaluate", { expression: "setTimeout(() => { for (;;); }, 50)" });
    await sleep(700);
    t = Date.now();
    outside();
    check(await gone(15000), "화면이 멈춰 있어도 종료됨", secs(t));
  }
} catch (e) {
  check(false, "시험이 끝까지 돎", e.message);
}
endGame();
await sleep(500);
finish();
