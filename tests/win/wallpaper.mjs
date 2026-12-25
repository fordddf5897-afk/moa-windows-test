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

const { js, until, shot, check, finish, invoke } = await start({
  exe,
  out,
  title: "17. 바탕화면 (진짜 exe + 가짜 바탕화면 변경기)",
  report: "9h-wallpaper.md",
  temp: root,
  settings: { theme: "light", galleryFolders: [], videoFolders: [], watchFolders: [], wallpaperDir: dir, wallpaperHome: true, wallpaperRest: true, playLog: true, hideAfterLaunch: false },
});
const click = (sel, text = "") => js(`const e = $$(${JSON.stringify(sel)}).find((x) => x.textContent.includes(${JSON.stringify(text)})); e?.click(); return !!e`);
const texts = (sel) => js(`return $$(${JSON.stringify(sel)}).map((c) => c.innerText.replace(/\\s+/g, " ").trim())`);
const has = (sel, text, ms) => until(`return $$(${JSON.stringify(sel)}).some((x) => x.innerText.includes(${JSON.stringify(text)}))`, ms);
const pics = (sel) => js(`return $$(${JSON.stringify(sel + " img.on")}).map((i) => i.naturalWidth)`);
const wait = async (f, ms) => {
  for (const end = Date.now() + ms; Date.now() < end; await sleep(100)) if (f()) return true;
  return f();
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
  await click(".ww-btns button:nth-child(2)");
  check(await wait(() => wall.state.at.join() !== was, 4000), "다음 화면", `${was} → ${wall.state.at.join()}`);
  await click(".ww-btns button:nth-child(3)");
  check((await has(".ww-text", "방해 금지 중", 4000)) && holds(wall) === "user:dnd:모두", "모두 멈춤은 내가 멈춘 것으로 들어감", holds(wall));
  await click(".ww-btns button:nth-child(3)");
  check((await has(".ww-text", "다음 화면까지", 4000)) && !wall.state.holds.length, "다시 시작");

  // ---------- 바탕화면 탭
  await click(".ww-pics");
  await until(`return $$(".wl-card").length === 3 && $$(".wl-card img.on").length === 3`);
  await shot("z2-tab");
  const cards = await texts(".wl-card");
  check(cards.length === 3 && cards[2].includes("1440×2560") && cards.every((c) => c.includes("10분마다")), "모니터마다 카드", cards[0]);
  await click(".wl-card:nth-child(2) .wl-btns button", "멈춤");
  await until(`return !!$(".menu")`);
  await click(".menu button", "사진 바꾸기만");
  await sleep(200);
  await click(".menu button", "1시간");
  check((await has(".wl-card:nth-child(2)", "이 모니터만 멈춤 (")) && holds(wall) === "user:pause:2", "2번 모니터만 1시간 멈춤", (await texts(".wl-when")).join(" / "));
  await click(".wl-card:nth-child(2) .wl-btns button", "다시 시작");
  check(await wait(() => !wall.state.holds.length, 4000), "2번 모니터 다시 시작");
  await click(".wl-card:nth-child(1) .wl-btns button:nth-child(3)");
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

  // ---------- 게임하는 동안 쉬기
  await sleep(1000);
  const run = await invoke("launch_app", { id: "wallgame", asAdmin: false, japanese: null });
  check(await wait(() => holds(wall) === "moa:dnd:모두", 25000), "모아에서 게임을 켜면 쉼 (모아가 멈춘 것으로)", run.err ?? holds(wall));
  check(await has(".wl-hold", "모아에서 켠 게임", 4000), "화면에도 그렇게 나옴", (await texts(".wl-hold")).join());
  await shot("z3-game");
  await click(".wl-hold button", "다시 시작");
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
