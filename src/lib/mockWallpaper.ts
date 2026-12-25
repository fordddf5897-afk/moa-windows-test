// 미리보기(npm run dev)용 가짜 바탕화면 변경기. 콘솔에서 moaWall.off() · moaWall.game(true) · moaWall.none() 로 다른 상태를 본다.
import type { Api } from "./api";
import type { WallHold, WallMonitor, WallpaperState } from "./types";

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
  const subs = new Set<() => void>();
  const tell = () => setTimeout(() => subs.forEach((f) => f()), 300);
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
      game: (g: boolean) => ((holds = [...holds.filter((h) => h.by !== "moa"), ...(g ? [{ by: "moa", monitor: null, kind: "dnd", until: null } as WallHold] : [])]), tell()),
    },
  });
  const state = (error: string | null = null): WallpaperState => ({
    connected: on,
    version: on ? "6.10.1" : null,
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
      if (cmd === "profile.list") return { profiles: ["낮", "밤", "게임 & 작업"], current: profile } as never;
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
