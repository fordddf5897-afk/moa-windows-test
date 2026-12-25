// 미리보기(npm run dev)용 가짜 바탕화면 변경기. 콘솔에서 moaWall.off() · moaWall.game(true) · moaWall.none() 로 다른 상태를 본다.
import type { Api } from "./api";
import type { WallHold, WallMonitor, WallpaperState, WallProfile, WallRule, WallSetMonitor, WallSettings, WallSetState, WallShot } from "./types";
import { mockEffects, mockFrames } from "./mockWallFx";

const PHOTOS = ["D:\\배경\\호수.jpg", "D:\\배경\\산길.png", "D:\\배경\\바다 (2).jpg", "D:\\배경\\들꽃이 아주 많이 피어 있는 언덕과 이름이 정말로 긴 사진 파일 하나.gif", "D:\\배경\\밤하늘.jpg", "https://example.com/pics/%EA%B3%A8%EB%AA%A9.jpg?w=2", "D:\\배경\\눈 오는 날.jpg"];
const SIZE: [number, number][] = [
  [3840, 2160],
  [2560, 1440],
  [1440, 2560],
];
const EVERY = [30, 30, 90];
const iso = (t: number) => {
  const d = new Date(t);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
};

export function mockWallpaper(dir: () => string): Pick<Api, "wallpaperState" | "wallpaperOrder" | "wallpaperHold" | "onWallpaper"> {
  const at = [0, 2, 3];
  let next = EVERY.map((s) => Date.now() + s * 1000);
  let holds: WallHold[] = [];
  let profile = "낮";
  let on = true;
  let there = true;
  let busy = false;
  const fav = new Set<string>([PHOTOS[2]]);
  const subs = new Set<(what: "status" | "settings") => void>();
  const tell = (what: "status" | "settings" = "status") => setTimeout(() => subs.forEach((f) => f(what)), 300);
  const sets = mockSettings(() => tell("settings"), () => profile);
  const one = (i: number) => holds.find((h) => h.monitor === i + 1);
  const all = () => holds.filter((h) => h.monitor === null);
  const photos = (i: number) => (i === 1 ? [0, 1, 2].map((k) => PHOTOS[(at[i] + k) % PHOTOS.length]) : [PHOTOS[at[i] % PHOTOS.length]]);
  const go = (i: number, step: number) => {
    at[i] = (at[i] + step + PHOTOS.length) % PHOTOS.length;
    next[i] = Date.now() + EVERY[i] * 1000;
  };
  setInterval(() => {
    if (!on || all().length) return;
    let any = false;
    next.forEach((t, i) => {
      if (Date.now() >= t && !one(i)) {
        go(i, 1);
        any = true;
      }
    });
    if (any) tell();
  }, 250);
  Object.assign(globalThis, {
    moaWall: {
      off: () => ((on = false), tell()),
      none: () => ((on = there = false), tell()),
      old: () => ((sets.can = false), tell()),
      /** 전환 효과를 모르는 6.11.0 */
      noFx: () => ((sets.fx = false), tell("settings")),
      window: (o: boolean) => ((sets.open = o), tell("settings")),
      game: (g: boolean) => ((holds = [...holds.filter((h) => h.by !== "moa"), ...(g ? [{ by: "moa", monitor: null, kind: "dnd", until: null } as WallHold] : [])]), tell()),
    },
  });
  const state = (error: string | null = null): WallpaperState => ({
    connected: on,
    version: on ? (!sets.can ? "6.10.1" : sets.fx ? "6.12.0" : "6.11.0") : null,
    canSet: on && sets.can,
    dir: dir(),
    installed: there,
    error: error ?? (on ? null : "바탕화면 변경기가 꺼져 있어요."),
    resting: all().some((h) => h.by === "moa"),
    status: !on
      ? null
      : {
          paused: all().length > 0,
          pausedUntil: all().at(-1)?.until ?? null,
          dnd: all().some((h) => h.kind === "dnd"),
          profile,
          busy,
          nextChange: all().length ? null : iso(Math.min(...next)),
          holds,
          monitors: SIZE.map(([width, height], i): WallMonitor => {
            const h = one(i);
            return { index: i + 1, id: `MON-${i}`, width, height, image: `C:\\벽지\\m${i}-${at[i]}.jpg`, imageTime: at[i], photos: photos(i), animated: photos(i)[0].endsWith(".gif"), held: h?.kind ?? null, heldUntil: h?.until ?? null, heldBy: h?.by ?? null, intervalSeconds: EVERY[i], nextChange: all().length || h ? null : iso(next[i]), favorite: photos(i).every((p) => fav.has(p)) };
          }),
        },
  });
  return {
    wallpaperState: async (start) => {
      await new Promise((r) => setTimeout(r, start && !on ? 1500 : 40));
      if (start && there) {
        on = true;
        next = EVERY.map((s) => Date.now() + s * 1000);
      }
      return state(start && !there ? `이 폴더에 바탕화면 변경기(WallpaperChanger2.exe)가 없어요: ${dir()}` : null);
    },
    wallpaperOrder: async (cmd, args = {}) => {
      if (!on) throw "바탕화면 변경기가 꺼져 있어요.";
      const m = typeof args.monitor === "number" ? args.monitor - 1 : null;
      if (cmd === "profile.list") return { profiles: sets.names(), current: profile } as never;
      const set = await sets.order(cmd, args);
      if (set) return set as never;
      if (cmd === "profile.apply") profile = String(args.name);
      if (cmd === "photo.favorite" && m !== null) photos(m).forEach((p) => (args.on === false ? fav.delete(p) : fav.add(p)));
      if (cmd === "wallpaper.next" || cmd === "wallpaper.prev" || cmd === "photo.hide" || cmd === "profile.apply") {
        if (busy) throw "지금 바꾸는 중이에요.";
        busy = true;
        setTimeout(() => {
          busy = false;
          (m === null ? [0, 1, 2] : [m]).forEach((i) => go(i, cmd === "wallpaper.prev" ? -1 : 1));
          tell();
        }, 700);
      } else console.info("[mock] 바탕화면 변경기", cmd, args);
      return { message: "됨" } as never;
    },
    wallpaperHold: async (what, monitor, minutes) => {
      if (!on) throw "바탕화면 변경기가 꺼져 있어요.";
      if (what === "resume") holds = monitor === null ? [] : holds.filter((h) => h.monitor !== monitor);
      else holds = [...holds.filter((h) => h.by !== "user" || h.monitor !== monitor), { by: "user", monitor, kind: what, until: minutes ? iso(Date.now() + minutes * 60_000) : null }];
      if (what === "resume") next = EVERY.map((s) => Date.now() + s * 1000);
      tell();
      return "됨";
    },
    onWallpaper: async (cb) => {
      subs.add(cb);
      return () => subs.delete(cb);
    },
  };
}

// ---- 0.25.0 설정 (settings.*, profile.*, plan.*). 바탕화면 변경기 6.11.0 의 답과 같은 모양, 0.27.0 전환 효과는 6.12.0 ----
function mockSettings(tell: () => void, current: () => string) {
  const monitor = (i: number): WallSetMonitor => ({ id: `MON-${i}`, index: i + 1, name: `${i + 1}번 모니터`, width: SIZE[i][0], height: SIZE[i][1], x: i * 3840, y: 0, source: "Folder", folder: ["D:\\배경", "D:\\배경\\움직이는 것", "D:\\배경\\세로"][i], url: "", orientation: "Auto", order: "Random", layout: i === 1 ? "Mix" : "Single", tileCount: 0, tileGap: 8, fit: "Crop", focus: i === 2 ? "30,70" : "Center", background: "Blur", animate: true, sound: false, ownInterval: i === 2 ? 90 : 0, fx: ["Slide", "Random", "Fade"][i], fxDir: "Auto", fxMs: [800, 1200, 700][i], fxList: "", fxOrder: "Shuffle", tileFx: "Whole" });
  let settings: WallSettings = { interval: 30, sameForAll: false, align: true, bangju: true, autoStart: true, resume: true, resumeHold: true, gpu: true, gpuVideo: true, gameOne: false, flow: "Off", monitors: [0, 1, 2].map(monitor) };
  const effects = mockEffects();
  let profiles: Omit<WallProfile, "current" | "plans">[] = [
    { name: "낮", interval: "30초 (모니터마다)", saved: "2026-12-20 10:12" },
    { name: "밤", interval: "10분", saved: "2026-12-21 23:40" },
    { name: "게임 & 작업", interval: "1시간", saved: "2026-12-24 19:05" },
  ];
  let rules: WallRule[] = [
    { days: 31, minute: 540, profile: "낮", on: true },
    { days: 127, minute: 1320, profile: "밤", on: true },
    { days: 96, minute: 600, profile: "지운 프로필", on: false },
  ];
  let on = true;
  let rev = 1;
  let planRev = 1;
  let hidden = 12;
  const self = {
    can: true,
    fx: true,
    open: false,
    names: () => profiles.map((p) => p.name),
    async order(cmd: string, args: Record<string, unknown>): Promise<WallSetState | WallShot | Record<string, unknown> | null> {
      const now = (): WallSetState => ({ rev: "r" + rev, open: self.open, settings: structuredClone(settings), video: true, ...(self.fx ? { effects: structuredClone(effects) } : {}), favorites: 214, hidden, profiles: profiles.map((p) => ({ ...p, current: p.name === current(), plans: rules.filter((r) => r.profile === p.name).length })), plan: { rev: "p" + planRev, failed: false, on, rules: structuredClone(rules), next: on && rules.some((r) => r.on) ? iso(Date.now() + 3 * 3600_000) : undefined, nextProfile: "밤" } });
      if (!/^(settings|plan|hidden|file|effect|picture)\.|^profile\.(save|rename|delete)$/.test(cmd)) return null;
      if (cmd === "settings.get") return now();
      if (cmd === "file.open") return console.info("[mock] 열기", args.what), {};
      if (cmd === "settings.preview") return shot(args as never);
      if (cmd === "effect.preview") {
        const { monitor: m, seed, size } = args as { monitor: WallSetMonitor; seed: number; size: number };
        await new Promise((r) => setTimeout(r, 300));
        return mockFrames(m, (n) => shot({ monitor: m, seed: n, size }).image, seed, (m.fx === "Random" ? "목록 → " : "") + (effects.list.find((e) => e.id === (m.fx === "Random" ? "Heart" : m.fx))?.name ?? "")) as never;
      }
      if (cmd === "settings.probe") {
        await new Promise((r) => setTimeout(r, 900));
        const ok = /^https?:\/\/\w/.test(String(args.url));
        return { ok, message: ok ? "사진 128장을 찾았어요." : "주소를 열지 못했어요." };
      }
      if (args.confirmed !== true) throw "설정을 바꾸는 주문이에요. 사용자가 확인한 뒤에 보내 주세요.";
      if (self.open && cmd !== "hidden.clear" && cmd !== "picture.add") throw "바탕화면 변경기의 설정 창이 열려 있어요. 그 창을 닫은 뒤에 해 주세요.";
      await new Promise((r) => setTimeout(r, 150));
      if (cmd === "settings.save") {
        if (args.rev !== "r" + rev) throw "그사이 다른 곳에서 설정이 바뀌었어요. 다시 읽은 뒤에 고쳐 주세요.";
        const { monitors, ...app } = args.settings as Partial<WallSettings>;
        settings = { ...settings, ...app, monitors: settings.monitors.map((m) => ({ ...m, ...monitors?.find((x) => x.id === m.id) })) };
        rev++;
      }
      const name = String(args.name ?? "");
      if (cmd === "profile.save") profiles = [...profiles.filter((p) => p.name !== name), { name, interval: "30초", saved: "2026-12-25 16:40" }].sort((a, b) => a.name.localeCompare(b.name));
      if (cmd === "profile.rename") {
        profiles = profiles.map((p) => (p.name === name ? { ...p, name: String(args.to) } : p));
        rules = rules.map((r) => (r.profile === name ? { ...r, profile: String(args.to) } : r));
      }
      if (cmd === "profile.delete") profiles = profiles.filter((p) => p.name !== name);
      if (cmd === "plan.save") {
        [rules, on] = [args.rules as WallRule[], args.on !== false];
        planRev++;
      }
      if (cmd === "hidden.clear") hidden = 0;
      if (cmd === "picture.add") {
        const name = String((args.files as string[])[0]).split(/[\\/]/).pop()!.replace(/\.\w+$/, "");
        effects.list.find((e) => e.id === "Luma")!.dirs.splice(1, 0, { id: `Mask:전환 그림\\${name}.png`, name, note: "그림" });
      }
      tell();
      return now();
    },
  };
  return self;
}

/** 미리보기 그림: 사진 대신 색을 섞은 네모 (표시 방식·위치·여러 장이 눈에 보이게 동그라미를 그린다) */
function shot({ monitor: m, seed, size }: { monitor: WallSetMonitor; seed: number; size: number }): WallShot {
  if (m.source === "Folder" && !m.folder.trim()) return { photo: "", tiles: 1, message: "사진 폴더를 선택해 주세요." };
  if (m.folder.includes("빈")) return { photo: "", tiles: 1, message: "이 폴더에 사진·GIF·영상이 없어요." };
  const k = size / Math.max(m.width, m.height);
  const c = document.createElement("canvas");
  [c.width, c.height] = [Math.round(m.width * k), Math.round(m.height * k)];
  const g = c.getContext("2d")!;
  const wide = c.width >= c.height;
  const n = (m.layout === "Always" || (m.layout === "Mix" && seed % 2)) ? m.tileCount || 3 : 1;
  const gap = n > 1 ? Math.max(1, Math.round(m.tileGap * k)) : 0;
  g.fillStyle = m.background === "Blur" ? "#111" : m.background;
  g.fillRect(0, 0, c.width, c.height);
  for (let i = 0; i < n; i++) {
    const w = wide ? (c.width - gap * (n - 1)) / n : c.width;
    const h = wide ? c.height : (c.height - gap * (n - 1)) / n;
    const pad = n === 1 && m.fit === "Fit" ? 0.18 : 0;
    const [x, y] = wide ? [i * (w + gap) + w * pad, 0] : [0, i * (h + gap) + h * pad];
    const [ww, hh] = wide ? [w * (1 - 2 * pad), h] : [w, h * (1 - 2 * pad)];
    const hue = (seed * 67 + i * 40) % 360;
    const f = g.createLinearGradient(x, y, x, y + hh);
    f.addColorStop(0, `hsl(${hue} 60% 62%)`);
    f.addColorStop(1, `hsl(${(hue + 60) % 360} 45% 30%)`);
    g.fillStyle = f;
    g.fillRect(x, y, ww, hh);
    g.fillStyle = "rgb(255 255 255 / 0.75)";
    g.beginPath();
    g.arc(x + ww / 2, y + hh * 0.35, Math.min(ww, hh) * 0.13, 0, 7);
    g.fill();
  }
  return { image: c.toDataURL("image/jpeg", 0.8).split(",")[1], photo: PHOTOS[seed % 5], tiles: n };
}
