// 가짜 바탕화면 변경기 (시험용): 진짜와 같은 이름의 통로에서 같은 주문에 같은 모양으로 답한다.
// 진짜는 다른 저장소에 있어서 이 시험기에 없다. 진짜와 같은지는 리눅스에서 같은 시험으로 본다:
//   LOGNAME=x node tests/win/fake-wallpaper.mjs &   →  cd tools/logic-tests && LOGNAME=x cargo test real_one -- --ignored
//   (진짜로는 tools/wallpaper-host/run.sh)
// 0.25.0: 6.11.0 의 설정 주문도 (settings.* · profile.* · plan.save), 0.27.0: 6.12.0 의 전환 효과도 (effects · effect.preview). sets: false 면 6.10 처럼 모른다.
import { mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:net";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { pathToFileURL } from "node:url";

const win = process.platform === "win32";
const user = ["LOGNAME", "USER", "LNAME", "USERNAME"].map((k) => process.env[k]).find(Boolean) ?? "user";
export const PIPE = (win ? "\\\\.\\pipe\\" : "/tmp/") + "WallpaperChanger-main-" + user.replace(/[^0-9A-Za-z_-]/g, "_");
export const FILES = join(win ? process.env.LOCALAPPDATA : join(homedir(), ".local", "share"), "WallpaperChanger");
const SIZE = [
  [3840, 2160],
  [2560, 1440],
  [1440, 2560],
];
const dir = (id, name) => ({ id, name });
const EFFECTS = {
  list: [
    { id: "None", name: "없음", group: "None", dirs: [] },
    { id: "Random", name: "무작위", group: "Move", dirs: [dir("Auto", "자동")] },
    { id: "Slide", name: "밀어내기", group: "Move", dirs: [dir("Auto", "자동"), dir("Left", "← 왼쪽으로")] },
    { id: "Heart", name: "하트", group: "Open", dirs: [dir("Auto", "자동"), dir("Open", "펼치기"), dir("Close", "오므리기")] },
    { id: "Fade", name: "페이드", group: "None", dirs: [] },
  ],
  groups: [dir("Move", "8방향"), dir("Open", "펼침·모음"), dir("None", "방향 없음")],
  flows: [dir("Off", "모니터마다 따로"), dir("Right", "이어서 흐르기 → (왼쪽부터)"), dir("Left", "이어서 흐르기 ← (오른쪽부터)")],
  tiles: [dir("Whole", "화면 전체 하나"), dir("Together", "칸마다 동시에")],
};
const iso = (ms) => {
  const d = new Date(ms);
  return new Date(ms - d.getTimezoneOffset() * 60000).toISOString().slice(0, 19);
};

/** images = 모니터마다 번갈아 깔 그림 파일들, photos = 원래 사진 이름들. every = 간격(초) */
export function fakeWallpaper({ images, photos, every = 600, pid = 4321, gone = 30, sets = true }) {
  mkdirSync(FILES, { recursive: true });
  const favFile = join(FILES, "즐겨찾기.txt");
  const s = { holds: [], at: [0, 2, 3], profile: "낮", busy: false, log: [], hidden: [], guests: new Set(), saves: [] };
  const monitor = (i) => ({ id: "MON-" + i, index: i + 1, name: i + 1 + "번", width: SIZE[i][0], height: SIZE[i][1], x: 0, y: 0, source: "Folder", folder: dirname(photos[0]), url: "", orientation: "Auto", order: "Random", layout: "Single", tileCount: 0, tileGap: 8, fit: "Crop", focus: "Center", background: "Blur", animate: true, sound: false, ownInterval: 0, fx: "Slide", fxDir: "Left", fxMs: 800, fxList: "", fxOrder: "Shuffle", tileFx: "Whole" });
  s.set = { interval: every, sameForAll: false, align: true, bangju: true, autoStart: false, resume: true, resumeHold: true, gpu: true, gpuVideo: true, gameOne: false, flow: "Off", monitors: [0, 1, 2].map(monitor) };
  Object.assign(s, { rev: 1, planRev: 1, profiles: ["낮", "밤 용"], plan: { on: true, rules: [] }, open: false });
  let next = Date.now() + every * 1000;
  const left = new Map(); // 이름표 → 마지막 연결이 끊긴 때
  const nth = (list, i) => list[((s.at[i] % list.length) + list.length) % list.length];
  const all = () => s.holds.filter((h) => h.monitor === null);
  let bell = 0;
  const ring = (what) => s.guests.forEach((g) => g.client && g.sock.write(`{"event": "changed", "what": "${what}"}\n`));
  const changed = () => {
    clearTimeout(bell);
    bell = setTimeout(() => ring("status"), 300);
  };
  /** settings.get 의 답 (SettingsNow, TrayAppSettings.cs) */
  const now = () => ({
    rev: "r" + s.rev,
    open: s.open,
    settings: structuredClone(s.set),
    video: true,
    effects: EFFECTS,
    favorites: 3,
    hidden: s.hidden.length,
    profiles: s.profiles.map((name) => ({ name, interval: "10분", saved: "2026-12-25 10:00", current: name === s.profile, plans: s.plan.rules.filter((r) => r.profile === name).length })),
    plan: { rev: "p" + s.planRev, failed: false, ...structuredClone(s.plan) },
  });
  const CHANGES = ["settings.save", "profile.save", "profile.rename", "profile.delete", "plan.save", "hidden.clear"];
  const setting = (cmd, a) => {
    if (CHANGES.includes(cmd) && a.confirmed !== true) no("needs_confirm", "설정을 바꾸는 주문이에요. 사용자가 확인한 뒤에 보내 주세요.");
    if (CHANGES.includes(cmd) && s.open) no("busy", "바탕화면 변경기의 설정 창이 열려 있어요. 그 창을 닫은 뒤에 해 주세요.");
    const old = () => no("busy", "그사이 다른 곳에서 설정이 바뀌었어요. 다시 읽은 뒤에 고쳐 주세요.");
    switch (cmd) {
      case "settings.get":
        return now();
      case "settings.preview":
        return { photo: photos[a.seed % photos.length], tiles: 1, image: readFileSync(images[a.seed % images.length]).toString("base64") };
      case "effect.preview": {
        s.shows = [...(s.shows ?? []), a];
        const pic = (n) => readFileSync(images[n % images.length]).toString("base64");
        const n = Math.max(8, Math.min(48, Math.floor((a.monitor.fxMs * 24) / 1000)));
        return { frames: Array.from({ length: n }, (_, i) => pic(a.seed + (i > n / 2 ? 1 : 0))), ms: a.monitor.fxMs, name: EFFECTS.list.find((e) => e.id === a.monitor.fx).name, seed: a.seed + 1, index: -1 };
      }
      case "settings.save": {
        if (a.rev !== "r" + s.rev) old();
        s.saves.push(a);
        const { monitors = [], ...app } = a.settings;
        s.set = { ...s.set, ...app, monitors: s.set.monitors.map((m) => ({ ...m, ...monitors.find((x) => x.id === m.id) })) };
        s.rev++;
        if (a.now) turn(null, 1);
        break;
      }
      case "profile.save":
        if (s.profiles.includes(a.name) && !a.over) no("failed", `'${a.name}' 프로필이 이미 있어요.`);
        s.profiles = [...new Set([...s.profiles, a.name])];
        s.profile = a.name;
        break;
      case "profile.rename":
        s.profiles = s.profiles.map((p) => (p === a.name ? a.to : p));
        s.plan.rules.forEach((r) => r.profile === a.name && (r.profile = a.to));
        break;
      case "profile.delete":
        s.profiles = s.profiles.filter((p) => p !== a.name);
        break;
      case "plan.save":
        if (a.rev !== "p" + s.planRev) old();
        s.plan = { on: a.on, rules: a.rules };
        s.planRev++;
        break;
      case "hidden.clear":
        s.hidden = [];
        break;
      default:
        return null;
    }
    setTimeout(() => ring("settings"), 100);
    return now();
  };
  const status = () => ({
    format: "wallpaper-status",
    version: 1,
    app: "6.10.1",
    paused: all().length > 0,
    pausedUntil: null,
    dnd: all().some((h) => h.kind === "dnd"),
    profile: s.profile,
    busy: s.busy,
    nextChange: all().length ? null : iso(next),
    monitors: SIZE.map(([width, height], i) => {
      const h = s.holds.findLast((x) => x.monitor === i + 1);
      return { index: i + 1, id: "MON-" + i, x: 0, y: 0, width, height, image: nth(images, i), photos: [nth(photos, i)], animated: false, held: h?.kind ?? null, heldUntil: h?.until ?? null, heldBy: h?.by ?? null, intervalSeconds: every, nextChange: all().length ? null : iso(next) };
    }),
    holds: s.holds,
  });
  const hold = (by, kind, monitor, minutes) => {
    s.holds = [...s.holds.filter((h) => h.by !== by || h.monitor !== monitor), { by, monitor, id: monitor && "MON-" + (monitor - 1), kind, until: minutes ? iso(Date.now() + minutes * 60000) : null }];
    changed();
  };
  const turn = (monitor, step) => {
    s.busy = true;
    setTimeout(() => {
      s.at = s.at.map((a, i) => (!monitor || monitor === i + 1 ? a + step : a));
      next = Date.now() + every * 1000;
      s.busy = false;
      changed();
    }, 500);
  };
  const no = (code, message) => {
    throw Object.assign(new Error(message), { code });
  };
  /** 옛 한 줄 명령 = 사람이 누른 것 */
  const old = (line) => {
    const w = line.trim().split(/\s+/);
    const m = w.map((x) => /^mon=(\d+)$/.exec(x)).find(Boolean);
    const monitor = m ? Number(m[1]) : null;
    if (monitor > 3) return { ok: false, message: monitor + "번 모니터가 없어요" };
    if (w[0] === "pause") hold("user", "pause", monitor, Number(w[1]));
    else if (w[0] === "dnd") hold("user", "dnd", monitor, Number(w[2]));
    else if (w[0] === "resume") {
      s.holds = s.holds.filter((h) => monitor && h.monitor !== monitor);
      changed();
    } else return { ok: false, message: "모르는 명령이에요: " + w[0] };
    return { ok: true, message: "됨" };
  };
  const order = (g, cmd, a) => {
    const one = () => (a.monitor >= 1 && a.monitor <= 3 ? a.monitor - 1 : no("bad_args", "어느 모니터인지(monitor) 알려 주세요"));
    const read = () => {
      try {
        return readFileSync(favFile, "utf8").split(/\r?\n/).filter(Boolean);
      } catch {
        return [];
      }
    };
    switch (cmd) {
      case "hello":
        g.client = a.client;
        return { app: "WallpaperChanger", name: "바탕화면 변경기", version: sets ? "6.12.0" : "6.10.1", protocol: 1, window: false, pid, menu: sets ? [{ cmd: "settings.get" }, ...CHANGES.map((c) => ({ cmd: c }))] : [] };
      case "wallpaper.status":
        return status();
      case "wallpaper.next":
      case "wallpaper.prev":
        if (s.busy) no("busy", "지금 바꾸는 중이에요.");
        turn(a.monitor, cmd.endsWith("next") ? 1 : -1);
        return { message: "됨" };
      case "wallpaper.dnd":
        hold(g.client, "dnd", a.monitor ?? null, a.minutes);
        return { holds: s.holds };
      case "wallpaper.resume": {
        const had = s.holds.length;
        s.holds = s.holds.filter((h) => h.by !== g.client || (a.monitor && h.monitor !== a.monitor));
        if (had !== s.holds.length) changed();
        return { released: had !== s.holds.length, holds: s.holds };
      }
      case "photo.favorite": {
        const p = nth(photos, one());
        const rest = read().filter((x) => x !== p);
        writeFileSync(favFile, "\ufeff" + [...rest.map((x) => x.replace("\ufeff", "")), ...(a.on === false ? [] : [p])].join("\r\n"));
        return { message: "됨", photos: [p] };
      }
      case "photo.hide":
        s.hidden.push(nth(photos, one()));
        turn(a.monitor, 1);
        return { message: "됨" };
      case "profile.list":
        return { profiles: s.profiles, current: s.profile };
      case "profile.apply":
        s.profile = a.name;
        turn(null, 1);
        return { message: "됨" };
      case "window.settings":
      case "window.player":
        return { message: "됨" };
      default:
        return (sets && setting(cmd, a)) || no("unknown_cmd", "바탕화면 변경기에 없는 주문이에요: " + cmd);
    }
  };
  const srv = createServer((sock) => {
    const g = { sock, client: "" };
    s.guests.add(g);
    let buf = "";
    sock.setEncoding("utf8");
    sock.on("data", (d) => {
      buf += d;
      for (let i; (i = buf.indexOf("\n")) >= 0; ) {
        const line = buf.slice(0, i);
        buf = buf.slice(i + 1);
        if (!line.trimStart().startsWith("{")) {
          s.log.push(line.trim());
          const r = JSON.stringify(old(line)) + "\n";
          if (g.client) sock.write(r);
          else sock.end(r);
          continue;
        }
        const v = JSON.parse(line);
        s.log.push(v.cmd);
        let r;
        try {
          r = { id: v.id, ok: true, result: order(g, v.cmd, v.args ?? {}) };
        } catch (e) {
          r = { id: v.id, ok: false, error: { code: e.code ?? "failed", message: e.message } };
        }
        sock.write(JSON.stringify(r) + "\n");
      }
    });
    const bye = () => {
      s.guests.delete(g);
      if (g.client && ![...s.guests].some((x) => x.client === g.client)) left.set(g.client, Date.now());
    };
    sock.on("close", bye);
    sock.on("error", bye);
  });
  // 연결이 끊긴 지 30초 넘은 프로그램이 시간을 안 정하고 건 것은 풀린다
  const watch = setInterval(() => {
    for (const [who, at] of left) {
      if ([...s.guests].some((g) => g.client === who)) left.delete(who);
      else if (Date.now() - at > gone * 1000 && s.holds.some((h) => h.by === who && !h.until)) {
        s.holds = s.holds.filter((h) => h.by !== who || h.until);
        changed();
      }
    }
  }, 1000);
  if (!win) rmSync(PIPE, { force: true });
  return {
    state: s,
    listen: () => new Promise((ok, bad) => srv.once("error", bad).listen(PIPE, ok)),
    /** 다른 곳(원래 설정 창)에서 고친 것처럼 */
    elsewhere: (patch) => {
      Object.assign(s.set, patch);
      s.rev++;
      ring("settings");
    },
    /** 프로그램을 끈 것처럼 */
    stop: () => {
      clearInterval(watch);
      s.guests.forEach((g) => g.sock.destroy());
      return new Promise((ok) => srv.close(ok));
    },
  };
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  mkdirSync(FILES, { recursive: true });
  const images = [0, 1, 2, 3].map((i) => join(FILES, `fake${i}.jpg`));
  images.forEach((p) => writeFileSync(p, "x"));
  await fakeWallpaper({ images, photos: images.map((_p, i) => `D:\\배경\\사진 ${i}.jpg`) }).listen();
  console.log("가짜 바탕화면 변경기 · " + PIPE);
}
