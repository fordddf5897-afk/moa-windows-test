// 0.24.0 바탕화면 변경기와 이야기하는 일 — 바탕화면 탭(WallpaperView)과 홈 위젯(WallpaperWidget)이 같이 쓴다.
// 보고 있을 때만 묻는다: 바뀌었다는 알림(wallpaper:changed)이 오면 다시 묻고, 꺼져 있으면 5초마다 켜졌는지만 본다.
// 남은 시간은 묻지 않고 화면에서 센다 (useNow). 모아가 바탕화면 변경기를 스스로 켜는 일은 없다 (start 는 버튼에서만).

import { useCallback, useEffect, useRef, useState } from "react";
import { errorText, type Api } from "./api";
import type { WallMonitor, WallOrder, WallpaperState } from "./types";
import type { HoldKind } from "./wallpaper";

const LOOK_AGAIN = 5_000;
/** 바꾸라고 했는데 이만큼 소식이 없으면 '바꾸는 중'을 그만 보여 준다 */
const GOING = 15_000;

/** 탭을 옮겨 다녀도 바로 보이게 마지막 상태를 둔다 */
let last: WallpaperState | null = null;

export interface Wall {
  st: WallpaperState | null;
  starting: boolean;
  /** 방금 넘기라고 한 모니터 (0 = 모두) */
  going: number | null;
  start(): Promise<void>;
  turn(step: "next" | "prev", monitor: number | null): Promise<void>;
  hold(kind: HoldKind, monitor: number | null, minutes: number): Promise<void>;
  resume(monitor: number | null): Promise<void>;
  favorite(m: WallMonitor): Promise<void>;
  hide(m: WallMonitor): Promise<void>;
  open(what: "settings" | "player"): Promise<void>;
  profiles(): Promise<string[]>;
  applyProfile(name: string): Promise<void>;
}

export function useWallpaper(api: Api, on: boolean, onToast: (msg: string, ms?: number) => void): Wall {
  const [st, setSt] = useState<WallpaperState | null>(last);
  const [starting, setStarting] = useState(false);
  const [going, setGoing] = useState<number | null>(null);
  const asked = useRef(0);

  const load = useCallback(
    async (start = false) => {
      const mine = ++asked.current;
      try {
        const s = await api.wallpaperState(start);
        if (mine === asked.current) setSt((last = s)); // 늦게 온 옛 답은 버린다
        return s;
      } catch (e) {
        console.error(e);
        return null;
      }
    },
    [api],
  );

  useEffect(() => {
    if (!on) return;
    void load();
    const sub = api.onWallpaper((what) => {
      if (what === "settings") return; // 설정 화면(WallpaperSettings)이 받는다
      setGoing(null);
      void load();
    });
    return () => {
      sub.then((un) => un());
    };
  }, [api, on, load]);

  const off = !!st && !st.connected;
  useEffect(() => {
    if (!on || !off || starting) return;
    const t = window.setInterval(() => void load(), LOOK_AGAIN);
    return () => window.clearInterval(t);
  }, [on, off, starting, load]);

  useEffect(() => {
    if (going === null) return;
    const t = window.setTimeout(() => setGoing(null), GOING);
    return () => window.clearTimeout(t);
  }, [going]);

  /** 주문 하나. 안 되면 그 이유를 알림으로 (바탕화면 변경기가 한 말 그대로) */
  const run = async (f: () => Promise<unknown>, done?: string) => {
    try {
      await f();
      if (done) onToast(done);
      return true;
    } catch (e) {
      onToast(errorText(e));
      void load();
      return false;
    }
  };
  const order = (cmd: WallOrder, args?: Record<string, unknown>) => api.wallpaperOrder(cmd, args);
  const on1 = (monitor: number | null) => (monitor ? { monitor } : {});

  return {
    st,
    starting,
    going,
    start: async () => {
      setStarting(true);
      try {
        const s = await load(true);
        if (s && !s.connected) onToast(s.error ?? "바탕화면 변경기를 켜지 못했어요.", 6000);
      } finally {
        setStarting(false);
      }
    },
    turn: async (step, monitor) => {
      if (await run(() => order(`wallpaper.${step}`, on1(monitor)))) setGoing(monitor ?? 0);
    },
    hold: async (kind, monitor, minutes) => void (await run(() => api.wallpaperHold(kind, monitor, minutes))),
    resume: async (monitor) => {
      const game = monitor === null && st?.resting;
      await run(() => api.wallpaperHold("resume", monitor, 0), game ? "다시 움직여요. 이 게임이 끝날 때까지는 모아가 다시 멈추지 않아요" : undefined);
    },
    favorite: async (m) => {
      const n = m.photos?.length ?? 0;
      const to = !m.favorite;
      // 바탕화면 변경기는 즐겨찾기가 바뀐 것을 따로 알리지 않는다 → 바로 다시 묻는다
      if (await run(() => order("photo.favorite", { monitor: m.index, on: to }), `${n > 1 ? `사진 ${n}장을 ` : ""}${to ? "즐겨찾기에 넣었어요. 더 자주 나와요" : "즐겨찾기에서 뺐어요"}`)) void load();
    },
    hide: async (m) => {
      if (await run(() => order("photo.hide", { monitor: m.index }), "이제 이 사진은 나오지 않아요")) setGoing(m.index);
    },
    open: async (what) => void (await run(() => order(what === "settings" ? "window.settings" : "window.player"))),
    profiles: async () => {
      try {
        return (await api.wallpaperOrder<{ profiles?: string[] }>("profile.list")).profiles ?? [];
      } catch (e) {
        onToast(errorText(e));
        return [];
      }
    },
    applyProfile: async (name) => {
      if (await run(() => order("profile.apply", { name }), `'${name}' 프로필로 바꿨어요`)) setGoing(0);
    },
  };
}

/** 1초마다 지금 시각. on 이 아니면 멈춰 있다 */
export function useNow(on: boolean): Date {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    if (!on) return;
    setNow(new Date());
    const t = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(t);
  }, [on]);
  return now;
}
