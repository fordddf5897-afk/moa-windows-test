// 0.25.0 바탕화면 변경기 설정을 모아 안에서 고치기 (화면 없이, `npm test`).
// 고친 것만 따로 모아 두었다가(Draft) 저장할 때 그것만 보낸다. 그래서 그사이 원래 창에서 다른 칸을 고쳤어도 옛 값으로 덮지 않고,
// 화면에 없는 값(꾸미기)은 아예 보내지 않는다. 값의 이름과 뜻은 바탕화면 변경기 SettingsJson.cs 와 같다.
import type { WallRule, WallSetMonitor, WallSettings } from "./types";

type MonPatch = Partial<WallSetMonitor>;
type AppPatch = Partial<Omit<WallSettings, "monitors">>;
export interface Draft {
  app: AppPatch;
  mons: Record<string, MonPatch>;
  /** '모든 모니터에 같은 설정'의 기준이 되는 모니터 */
  base: string;
  /** 방금 '같은 설정'을 켰으면 그 전에 고친 것 (다시 끄면 돌아온다) */
  before?: Record<string, MonPatch>;
}
export const noDraft: Draft = { app: {}, mons: {}, base: "" };

/** '모든 모니터에 같은 설정'일 때 같이 바뀌는 값 (따로 정한 간격은 그 모니터에만) */
const SHARED = ["source", "folder", "url", "orientation", "order", "layout", "tileCount", "tileGap", "fit", "focus", "background", "animate", "sound", "fx", "fxDir", "fxMs", "fxList", "fxOrder", "tileFx"] as const;

/** 고친 것까지 얹은 지금 모습 */
export function merged(s: WallSettings, d: Draft): WallSettings {
  return { ...s, ...d.app, monitors: s.monitors.map((m) => ({ ...m, ...d.mons[m.id] })) };
}

/** 원래 값과 같아진 것은 고친 것에서 뺀다 */
function clean(s: WallSettings, d: Draft): Draft {
  const app = Object.fromEntries(Object.entries(d.app).filter(([k, v]) => v !== s[k as keyof AppPatch])) as AppPatch;
  const mons: Draft["mons"] = {};
  for (const m of s.monitors) {
    const p = Object.entries(d.mons[m.id] ?? {}).filter(([k, v]) => v !== m[k as keyof WallSetMonitor]);
    if (p.length) mons[m.id] = Object.fromEntries(p);
  }
  return { ...d, app, mons };
}

export function setApp(s: WallSettings, d: Draft, patch: AppPatch): Draft {
  return clean(s, { ...d, app: { ...d.app, ...patch } });
}

/** 모니터 하나의 값. '같은 설정'이면 모두에게 (따로 정한 간격은 빼고) */
export function setMon(s: WallSettings, d: Draft, id: string, patch: MonPatch): Draft {
  const all = merged(s, d).sameForAll && !("ownInterval" in patch);
  const mons = { ...d.mons };
  for (const m of s.monitors) if (all || m.id === id) mons[m.id] = { ...mons[m.id], ...patch };
  return clean(s, { ...d, mons, base: d.base || id, before: undefined });
}

/** '모든 모니터에 같은 설정' 켜고 끄기. 켜면 지금 보는 모니터의 것이 모두에게 */
export function setSame(s: WallSettings, d: Draft, on: boolean, id: string): Draft {
  if (!on) return clean(s, { ...d, app: { ...d.app, sameForAll: false }, mons: d.before ?? d.mons, before: undefined });
  const from = merged(s, d).monitors.find((m) => m.id === id);
  if (!from) return d;
  const patch = Object.fromEntries(SHARED.map((k) => [k, from[k]])) as MonPatch;
  const mons = Object.fromEntries(s.monitors.map((m) => [m.id, { ...d.mons[m.id], ...patch }]));
  return clean(s, { app: { ...d.app, sameForAll: true }, mons, base: id, before: d.mons });
}

/** 바탕화면 변경기에서 새로 읽은 것 위에 고친 것을 다시 얹는다 (없어진 모니터 것은 버린다) */
export const rebase = (s: WallSettings, d: Draft): Draft => clean(s, { ...d, before: undefined });

export const edits = (d: Draft) => Object.keys(d.app).length + new Set(Object.values(d.mons).flatMap((p) => Object.keys(p))).size;

/** settings.save 에 보낼 것 */
export const payload = (d: Draft) => ({
  settings: { ...d.app, ...(Object.keys(d.mons).length ? { monitors: Object.entries(d.mons).map(([id, p]) => ({ ...p, id })) } : {}) },
  base: d.base,
});

// ---------- 바꾸는 간격 ----------
export const MIN_SEC = 30;
export const MAX_SEC = 7 * 86400;
export const UNITS: [number, string][] = [
  [1, "초"],
  [60, "분"],
  [3600, "시간"],
];
/** 5400 → [90, 60] (가장 큰 단위로 딱 떨어지게) */
export function splitSec(sec: number): [number, number] {
  const u = sec > 0 && sec % 3600 === 0 ? 3600 : sec > 0 && sec % 60 === 0 ? 60 : 1;
  return [sec / u, u];
}
export const badSec = (sec: number) => !Number.isInteger(sec) || sec < MIN_SEC || sec > MAX_SEC;

/** 저장할 수 없는 이유. 없으면 "" */
export function problem(s: WallSettings): string {
  if (badSec(s.interval)) return "바꾸는 간격은 30초부터 7일까지 정할 수 있어요.";
  const m = !s.sameForAll && s.monitors.find((x) => x.ownInterval !== 0 && badSec(x.ownInterval));
  return m ? `${m.index}번 모니터의 간격은 30초부터 7일까지 정할 수 있어요.` : "";
}

// ---------- 보여줄 부분 ----------
export const FOCUS = ["TopLeft", "Top", "TopRight", "Left", "Center", "Right", "BottomLeft", "Bottom", "BottomRight"];
export const FOCUS_NAMES = ["왼쪽 위", "위", "오른쪽 위", "왼쪽", "가운데", "오른쪽", "왼쪽 아래", "아래", "오른쪽 아래"];
/** 9칸 중 어디인지. 직접 정한 위치(원래 창에서 드래그)면 그 글 */
export function focusOf(focus: string): number | string {
  const v = focus.trim().toLowerCase().replace(/[\s_\-%]/g, "");
  const i = FOCUS.findIndex((f) => f.toLowerCase() === v);
  if (i >= 0) return i;
  const p = v.split(",").map(Number);
  if (p.length !== 2 || p.some((n) => !(n >= 0 && n <= 100))) return 4;
  const at = p.map((n) => [0, 50, 100].indexOf(n));
  return at.every((n) => n >= 0) ? at[1] * 3 + at[0] : `가로 ${Math.round(p[0])}% · 세로 ${Math.round(p[1])}%`;
}

// ---------- 고를 것의 이름 (원래 설정 창과 같은 말) ----------
export const ORIENTATION: [string, string][] = [
  ["Auto", "모니터 방향에 맞춤"],
  ["Any", "방향 상관없이"],
  ["Landscape", "가로 사진만"],
  ["Portrait", "세로 사진만"],
];
export const ORDER: [string, string][] = [
  ["Random", "무작위"],
  ["Sequential", "파일 이름순"],
];
export const layouts = (m: Pick<WallSetMonitor, "width" | "height">): [string, string][] =>
  m.width >= m.height
    ? [
        ["Single", "한 장씩"],
        ["Mix", "세로 사진이 나오면 여러 장 나란히"],
        ["Always", "항상 세로 사진 여러 장 나란히"],
      ]
    : [
        ["Single", "한 장씩"],
        ["Mix", "가로 사진이 나오면 여러 장 위아래로"],
        ["Always", "항상 가로 사진 여러 장 위아래로"],
      ];
export const COUNTS: [string, string][] = [["0", "자동"], ...[2, 3, 4, 5].map((n): [string, string] => [String(n), `${n}장`])];

// ---------- 프로필 예약 ----------
const DAY = ["월", "화", "수", "목", "금", "토", "일"];
export const DAYS = DAY.map((name, i) => ({ name, bit: 1 << i }));
export function daysText(days: number): string {
  if ((days & 127) === 127) return "매일";
  if (days === 31) return "평일";
  if (days === 96) return "주말";
  return DAYS.filter((d) => days & d.bit)
    .map((d) => d.name)
    .join("·");
}
const two = (n: number) => String(n).padStart(2, "0");
export const minuteText = (m: number) => `${two(Math.floor(m / 60))}:${two(m % 60)}`;
/** "21:05" → 1265. 시각이 아니면 null */
export function minuteOf(text: string): number | null {
  const t = /^(\d{1,2}):(\d{2})$/.exec(text.trim());
  const m = t ? Number(t[1]) * 60 + Number(t[2]) : -1;
  return t && Number(t[1]) < 24 && Number(t[2]) < 60 ? m : null;
}
export const ruleText = (r: WallRule) => `${daysText(r.days)} ${minuteText(r.minute)} → ${r.profile}`;
