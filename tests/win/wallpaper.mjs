// 0.24.0 바탕화면 탭·홈 위젯·게임하는 동안 쉬기를 진짜 exe 로 확인한다 (GitHub 윈도우 시험).
// 바탕화면 변경기는 가짜(fake-wallpaper.mjs, 진짜 이름 있는 파이프), 게임은 이름을 바꾼 node.exe.
//   node tests/win/wallpaper.mjs <exe> <결과 폴더> <ffmpeg>   (media.ps1 -Script wallpaper.mjs 가 부른다)
import { execFileSync } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { dirname, join, parse, resolve } from "node:path";
import { crc32, deflateSync } from "node:zlib";
import { fakeWallpaper, FILES } from "./fake-wallpaper.mjs";
import { kill, settingsFile, sleep, start } from "./webview.mjs";

const [exe, out] = [resolve(process.argv[2]), resolve(process.argv[3])];
mkdirSync(out, { recursive: true });
const root = join(parse(process.cwd()).root, "moa-wallpaper-test");
rmSync(root, { recursive: true, force: true });
rmSync(FILES, { recursive: true, force: true });

/** 한 색 PNG */
const png = (path, w, h, [r, g, b]) => {
  const part = (type, data) => {
    const t = Buffer.concat([Buffer.from(type), data]);
    const [len, crc] = [Buffer.alloc(4), Buffer.alloc(4)];
    len.writeUInt32BE(data.length);
    crc.writeUInt32BE(crc32(t) >>> 0);
    return Buffer.concat([len, t, crc]);
  };
  const head = Buffer.alloc(13);
  head.writeUInt32BE(w, 0);
  head.writeUInt32BE(h, 4);
  head.set([8, 2, 0, 0, 0], 8);
  const row = Buffer.concat([Buffer.from([0]), Buffer.concat(Array(w).fill(Buffer.from([r, g, b])))]);
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), part("IHDR", head), part("IDAT", deflateSync(Buffer.concat(Array(h).fill(row)))), part("IEND", Buffer.alloc(0))]));
};
const images = [0, 1, 2, 3].map((i) => join(FILES, "만든 화면", `화면 ${i} [100%] & #1.png`));
images.forEach((p, i) => png(p, 480, 270, [60 + i * 50, 120, 220 - i * 50]));
const photos = [0, 1, 2, 3].map((i) => join(root, "배경 & 사진", `사진 ${i} #1.jpg`));
mkdirSync(dirname(photos[0]), { recursive: true });
photos.forEach((p) => writeFileSync(p, "x"));
const other = join(root, "남의 그림.png"); // 바탕화면에 안 깔린 그림은 화면이 달라고 해도 주지 않는다
png(other, 20, 20, [1, 2, 3]);

const dir = join(root, "바탕화면 변경기");
mkdirSync(dir, { recursive: true });
writeFileSync(join(dir, "WallpaperChanger2.exe"), "MZ"); // 있기만 하면 된다 (켜는 버튼은 누르지 않는다)
const game = join(root, "게임", "시험 게임", "wallgame.exe");
mkdirSync(dirname(game), { recursive: true });
copyFileSync(process.execPath, game);
const endGame = () => {
  try {
    execFileSync("taskkill", ["/F", "/IM", "wallgame.exe"], { stdio: "ignore" });
  } catch {}
};

kill();
await sleep(1500);
const dataFile = join(dirname(settingsFile), "data.json");
mkdirSync(dirname(dataFile), { recursive: true });
const data = existsSync(dataFile) ? JSON.parse(readFileSync(dataFile, "utf8")) : { version: 1 };
data.manualEntries = [...(data.manualEntries ?? []).filter((e) => e.id !== "wallgame"), { id: "wallgame", name: "바탕화면 시험 게임", source: "manual", kind: "game", target: game, args: '-e "setInterval(()=>{},1000)"', workDir: dirname(game), location: game }];
writeFileSync(dataFile, JSON.stringify(data));

const { cdp, js, until, shot, check, finish, invoke, hand, spot } = await start({
  exe,
  out,
  title: "17. 바탕화면 (진짜 exe + 가짜 바탕화면 변경기)",
  report: "9h-wallpaper.md",
  temp: root,
  settings: { theme: "light", galleryFolders: [], videoFolders: [], watchFolders: [], wallpaperDir: dir, wallpaperHome: true, wallpaperRest: true, playLog: true, hideAfterLaunch: false, tabOrder: [], tabsHidden: [] },
});
const click = (sel, text = "") => js(`const e = $$(${JSON.stringify(sel)}).find((x) => x.textContent.includes(${JSON.stringify(text)})); e?.click(); return !!e`);
const texts = (sel) => js(`return $$(${JSON.stringify(sel)}).map((c) => c.innerText.replace(/\\s+/g, " ").trim())`);
const has = (sel, text, ms) => until(`return $$(${JSON.stringify(sel)}).some((x) => x.innerText.includes(${JSON.stringify(text)}))`, ms);
const pics = (sel) => js(`return $$(${JSON.stringify(sel + " img.on")}).map((i) => i.naturalWidth)`);
const wait = async (f, ms) => {
  for (const end = Date.now() + ms; Date.now() < end; await sleep(100)) if (f()) return true;
  return f();
};
/** Ctrl(+Shift)+키. 진짜 키보드로, Wine 에는 PowerShell 이 없어서 디버그 통로로 */
const wine = existsSync("C:\\windows\\system32\\winecfg.exe");
const ctrl = async (key, shift = false) => {
  if (!wine) return hand(`press 17 ${shift ? "16 " : ""}${key === "Tab" ? 9 : key.charCodeAt(0)}`);
  const at = { key, code: key === "Tab" ? "Tab" : "Digit" + key, windowsVirtualKeyCode: key === "Tab" ? 9 : key.charCodeAt(0), modifiers: shift ? 10 : 2 };
  await cdp("Input.dispatchKeyEvent", { type: "rawKeyDown", ...at });
  await cdp("Input.dispatchKeyEvent", { type: "keyUp", ...at });
};
/** 이것을 저것 위로 드래그 (to 안에서의 자리 fx) */
const drag = async (from, to, fx) => {
  if (!wine) return hand(`move ${await spot(from)}; down; glide ${await spot(to, 0, fx)}; up`);
  const at = (sel, f) => js(`const r = $(${JSON.stringify(sel)}).getBoundingClientRect(); return [r.left + r.width * ${f}, r.top + r.height / 2]`);
  const [a, b] = [await at(from, 0.5), await at(to, fx)];
  const mouse = (type, x, y, buttons) => cdp("Input.dispatchMouseEvent", { type, x, y, buttons, button: "left", clickCount: 1 });
  await mouse("mousePressed", ...a, 1);
  for (let i = 1; i <= 15; i++) await mouse("mouseMoved", a[0] + ((b[0] - a[0]) * i) / 15, a[1], 1);
  await mouse("mouseReleased", ...b, 0);
};
const holds = (w) => w.state.holds.map((h) => `${h.by}:${h.kind}:${h.monitor ?? "모두"}`).join(" ");
let wall = fakeWallpaper({ images, photos });

try {
  await until(`return $$(".tab").length > 4`);
  await invoke("window_size", { action: "maximize" });
  await sleep(500);

  // ---------- 꺼져 있을 때
  check(await has(".ww.off", "꺼져 있어요"), "꺼져 있으면 홈 위젯이 그렇다고 말함", (await texts(".ww")).join());
  await wall.listen();
  check(await until(`return $$(".ww img.on").length === 3`, 12000), "켜지면 스스로 알아봄 (그림 셋)", (await pics(".ww")).join());
  check((await pics(".ww")).every((w) => w === 480) && (await has(".ww-text", "다음 화면까지")), "그림이 진짜로 나오고 남은 시간이 보임", (await texts(".ww-text")).join());
  await shot("z1-home");
  // 화면이 스스로 달라고 해도: 깔린 그림의 주소에서 파일만 바꿔서
  const load = (path) => js(`const u = $(".ww img.on").src.replace(/^(\\w+:\\/\\/[^/]+\\/).*$/, "$1") + ${JSON.stringify(encodeURIComponent(path))}; return await new Promise((r) => { const i = new Image(); i.onload = () => r("나옴"); i.onerror = () => r("안 나옴"); i.src = u; })`);
  const [mine, not] = [await load(images[wall.state.at[0]]), await load(other)];
  check(mine === "나옴" && not === "안 나옴", "바탕화면에 깔린 그림만 줌", `깔린 것 ${mine}, 남의 것 ${not}`);

  // ---------- 위젯 버튼
  const was = wall.state.at.join();
  await click(".ww-btns button:nth-child(3)"); // 0.25.0: 이전 · 멈춤 · 다음
  check(await wait(() => wall.state.at.join() !== was, 4000), "다음 화면", `${was} → ${wall.state.at.join()}`);
  await click(".ww-btns button:nth-child(2)");
  check((await has(".ww-text", "방해 금지 중", 4000)) && holds(wall) === "user:dnd:모두", "모두 멈춤은 내가 멈춘 것으로 들어감", holds(wall));
  await click(".ww-btns button:nth-child(2)");
  check((await has(".ww-text", "다음 화면까지", 4000)) && !wall.state.holds.length, "다시 시작");

  // ---------- 바탕화면 탭
  await click(".ww-pics");
  await until(`return $$(".wl-card").length === 3 && $$(".wl-card img.on").length === 3`);
  await shot("z2-tab");
  const cards = await texts(".wl-card");
  check(cards.length === 3 && cards[2].includes("1440×2560") && cards.every((c) => c.includes("10분마다")), "모니터마다 카드", cards[0]);
  await click(".wl-card:nth-child(2) .wl-split button:last-child");
  await until(`return !!$(".menu")`);
  await click(".menu button", "사진 바꾸기만");
  await sleep(200);
  await click(".menu button", "1시간");
  check((await has(".wl-card:nth-child(2)", "이 모니터만 멈춤 (")) && holds(wall) === "user:pause:2", "2번 모니터만 1시간 멈춤", (await texts(".wl-when")).join(" / "));
  await click(".wl-card:nth-child(2) .wl-resume");
  check(await wait(() => !wall.state.holds.length, 4000), "2번 모니터 다시 시작");
  await click(".wl-card:nth-child(1) .wl-btns button[aria-pressed]");
  const fav = join(FILES, "즐겨찾기.txt");
  check((await until(`return !!$(".wl-card:nth-child(1) .fav")`)) && readFileSync(fav, "utf8").includes("사진"), "즐겨찾기 ♥ (바탕화면 변경기의 목록을 읽어서 보여 줌)");
  await js(`$(".wl-card:nth-child(3)").focus(); $(".wl-card:nth-child(3)").dispatchEvent(new KeyboardEvent("keydown", { key: "Delete", bubbles: true, cancelable: true }))`);
  await until(`return !!$(".modal")`);
  const ask = (await texts(".modal p")).join(" ");
  check(!wall.state.hidden.length && /사진 \d #1\.jpg/.test(ask), "Delete 키는 먼저 물어봄 (이름 그대로)", ask);
  await click(".modal .btn.primary");
  check((await wait(() => wall.state.hidden.length === 1, 4000)) && photos.every((p) => existsSync(p)), "다시 안 보기 (파일은 그대로)", wall.state.hidden.join());
  await sleep(1200);
  await click(".wl-all button", "프로필");
  await until(`return !!$(".menu")`);
  await click(".menu button", "밤 용");
  check(await has(".bj-status-text", "밤 용", 5000), "프로필 바꾸기");

  // ---------- 0.25.0 설정을 모아 안에서
  await sleep(1000);
  await click(".wl .bj-status button", "설정");
  await until(`return !!$(".ws-shot img")`);
  await shot("z4-settings");
  const pic = await js(`return $(".ws-shot img").naturalWidth`);
  check(pic === 480 && (await js(`return $("input[aria-label='사진 폴더']").value`)).includes("배경 & 사진"), "설정이 모아 안에 열리고 미리보기 그림이 나옴", pic);
  const type = (sel, v) => js(`const e = $(${JSON.stringify(sel)}); Object.getOwnPropertyDescriptor(Object.getPrototypeOf(e), "value").set.call(e, ${JSON.stringify(v)}); e.dispatchEvent(new Event(e.tagName === "SELECT" ? "change" : "input", { bubbles: true }))`);
  await click(".ws-mons .seg button:nth-child(2)");
  await click(".seg[aria-label='표시 방식'] button:nth-child(2)");
  await type("input[aria-label='바꾸는 간격']", "15");
  const only = JSON.stringify(wall.state.set.monitors);
  check((await has(".ws-save", "고친 것 2가지", 3000)) && !wall.state.saves.length && JSON.stringify(wall.state.set.monitors) === only, "저장을 누르기 전에는 아무것도 안 보냄");
  wall.elsewhere({ align: false }); // 그사이 원래 창에서 다른 것을 고침
  check(await until(`return $("button[aria-label='정각에 맞추기']").getAttribute("aria-checked") === "false"`, 4000), "그사이 다른 곳에서 고친 것이 바로 보임");
  await click(".ws-save .primary");
  await wait(() => wall.state.saves.length === 1, 4000);
  const sent = wall.state.saves[0] ?? {};
  check(JSON.stringify(sent.settings) === JSON.stringify({ interval: 900, monitors: [{ fit: "Fit", id: "MON-1" }] }) && sent.confirmed === true && wall.state.set.align === false, "고친 것만 보내고 다른 곳에서 고친 것은 그대로", JSON.stringify(sent));
  check(await until(`return !$(".ws-save")`, 4000), "저장한 뒤");
  // 0.27.0 전환 효과
  await click(".ws-pages button", "전환 효과");
  await until(`return !!$("select[aria-label='전환 효과']")`);
  check((await js(`return $("select[aria-label='전환 효과']").value + $("select[aria-label='방향']").value`)) === "SlideLeft" && !wall.state.shows, "전환 효과 화면이 지금 값으로 열림");
  await type("select[aria-label='전환 효과']", "Heart");
  check(await until(`return !!$(".ws-fx.on") && $(".ws-fx").width > 100`, 5000), "효과를 고르면 미리보기가 움직임");
  await shot("z4-effects");
  check((await until(`return !$(".ws-fx.on")`, 5000)) && wall.state.shows.length === 1 && wall.state.shows[0].monitor.fxDir === "Auto", "없는 방향은 자동으로", JSON.stringify(wall.state.shows?.map((x) => x.monitor.fxDir)));
  await type("select[aria-label='여러 모니터']", "Left");
  await type("input[aria-label='전환 길이 (초)']", "1.5");
  await click(".ws-save .primary");
  await wait(() => wall.state.saves.length === 2, 4000);
  check(JSON.stringify(wall.state.saves[1]?.settings) === JSON.stringify({ flow: "Left", monitors: [{ fx: "Heart", fxDir: "Auto", fxMs: 1500, id: "MON-1" }] }), "전환 효과도 고친 것만 저장", JSON.stringify(wall.state.saves[1]?.settings));
  await until(`return !$(".ws-save")`, 4000);
  await click(".ws-pages button", "프로필");
  await click(".ws-title button", "새 프로필");
  await until(`return !!$(".modal input")`);
  await type(".modal input", "게임 & 밤");
  await click(".modal .primary");
  check((await has(".ws-row-name", "게임 & 밤", 5000)) && wall.state.profiles.length === 3, "지금 설정을 새 프로필로", wall.state.profiles.join());
  await click(".ws-title button", "예약 추가");
  await until(`return !!$(".modal select")`);
  await type(".modal select", "게임 & 밤");
  await type(".modal input[type=time]", "07:30");
  await click(".modal button", "평일");
  await click(".modal .primary");
  check(await has(".ws-row-name", "평일 07:30", 5000), "예약 추가", JSON.stringify(wall.state.plan.rules));
  await shot("z5-profiles");
  await click(".ws-head button", "바탕화면");
  await until(`return $$(".wl-card").length === 3`);

  // ---------- 0.25.0 탭 단축키 · 순서 · 숨기기 (진짜 키보드와 마우스)
  const tabs = () => js(`return $$("[data-tab]").map((t) => t.dataset.tab)`);
  const now = () => js(`return $(".tab.on")?.dataset.tab ?? "탭 줄이 안 보임"`);
  await ctrl("2");
  check(await until(`return $(".tab.on").dataset.tab === "all"`, 4000), "Ctrl+2 = 둘째 탭", await now());
  await ctrl("Tab");
  check(await until(`return $(".tab.on").dataset.tab === "games"`, 4000), "Ctrl+Tab = 다음 탭", await now());
  await ctrl("Tab", true);
  check(await until(`return $(".tab.on").dataset.tab === "all"`, 4000), "Ctrl+Shift+Tab = 이전 탭", await now());
  if (!wine) {
    hand("keys ^3"); // 자리 번호 없이 글자만 보내는 키보드·매크로
    check(await until(`return $(".tab.on")?.dataset.tab === "games"`, 4000), "매크로처럼 보낸 Ctrl+3", await now());
  }
  await type(".search input", "abc");
  await until(`return !$(".tabs")`);
  await ctrl("7");
  check((await until(`return $(".tab.on")?.dataset.tab === "wallpaper"`, 4000)) && (await js(`return $(".search input").value`)) === "", "검색하는 중에도 Ctrl+7", await now());
  await drag("[data-tab=bangju]", "[data-tab=all]", 0.2);
  check(await until(`return $$("[data-tab]")[1].dataset.tab === "bangju"`, 4000), "탭을 드래그해서 순서 바꾸기", (await tabs()).join(" "));
  await js(`const r = $("[data-tab=gallery]").getBoundingClientRect(); $("[data-tab=gallery]").dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: r.left, clientY: r.bottom }))`);
  await until(`return !!$(".menu")`);
  await click(".menu button", "이 탭 숨기기");
  await until(`return !$("[data-tab=gallery]")`, 4000);
  const kept = JSON.parse(readFileSync(settingsFile, "utf8"));
  check(!(await tabs()).includes("gallery") && kept.tabsHidden?.join() === "gallery" && kept.tabOrder?.[1] === "bangju", "탭 숨기기, 설정 파일에 남음", JSON.stringify([kept.tabOrder, kept.tabsHidden]));
  await shot("z6-tabs");
  await js(`$(".tabs").dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: 600, clientY: 80 }))`);
  await click(".menu button", "숨긴 탭 보이기");
  await click(".menu-children button", "갤러리");
  check(await until(`return $(".tab.on")?.dataset.tab === "gallery"`, 4000), "숨긴 탭 보이기", await now());
  await click("[data-tab=wallpaper]");
  await until(`return $$(".wl-card").length === 3`);

  // ---------- 게임하는 동안 쉬기
  await sleep(1000);
  const run = await invoke("launch_app", { id: "wallgame", asAdmin: false, japanese: null });
  check(await wait(() => holds(wall) === "moa:dnd:모두", 25000), "모아에서 게임을 켜면 쉼 (모아가 멈춘 것으로)", run.err ?? holds(wall));
  check(await has(".wl-hold", "모아에서 켠 게임", 4000), "화면에도 그렇게 나옴", (await texts(".wl-hold")).join());
  await shot("z3-game");
  await click(".wl-all .wl-resume");
  check(await wait(() => !wall.state.holds.length, 4000), "게임 중에 내가 다시 시작");
  await sleep(23000);
  check(!wall.state.holds.length, "그 게임 동안은 다시 멈추지 않음", holds(wall));
  endGame();
  await sleep(35000);
  await invoke("launch_app", { id: "wallgame", asAdmin: false, japanese: null });
  check(await wait(() => holds(wall) === "moa:dnd:모두", 25000), "다음 게임에서는 다시 쉼", holds(wall));

  // 게임 중에 바탕화면 변경기가 꺼졌다 켜짐
  await wall.stop();
  check(await has(".wl-off", "꺼져 있어요", 8000), "꺼지면 바로 앎", (await texts(".wl-off")).join());
  wall = fakeWallpaper({ images, photos, pid: 5555 });
  await wall.listen();
  check(await wait(() => holds(wall) === "moa:dnd:모두", 25000), "다시 켜지면 이어서 쉼", holds(wall));
  endGame();
  check(await wait(() => !wall.state.holds.length, 40000), "게임이 끝나면 다시 움직임", holds(wall));
  check(!wall.state.log.some((l) => /exit|save-profile/.test(l)), "보낸 주문", [...new Set(wall.state.log)].join(", "));

  // ---------- 모아가 갑자기 꺼지면
  await invoke("launch_app", { id: "wallgame", asAdmin: false, japanese: null });
  await wait(() => holds(wall) === "moa:dnd:모두", 25000);
  const before = holds(wall);
  kill();
  check(before === "moa:dnd:모두" && (await wait(() => !wall.state.holds.length, 40000)), "모아가 강제로 꺼지면 30초 뒤 스스로 움직임 (파이프가 닫힘)", `${before} → ${holds(wall) || "없음"}`);
  check(statSync(settingsFile).size > 100, "설정 파일 그대로");
} catch (e) {
  check(false, "끝까지", e?.stack ?? e);
  await shot("z9-error").catch(() => {});
} finally {
  endGame();
  await sleep(500);
  finish();
}
