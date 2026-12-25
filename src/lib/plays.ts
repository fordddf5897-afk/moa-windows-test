// 0.12.0 플레이 시간 보기 · 분류 · 압축 보관하면 좋은 게임 고르기.
// 적는 일은 본체(playtime.rs · playwatch.rs · marks.rs)가 하고, 여기서는 모아서 센다. 순수 함수만 (tools/ui-tests 에서 시험).
//
// 같은 게임인지: 적을 때마다 열쇠(작품 번호·Steam 번호·폴더)가 다를 수 있다 — 처음에는 폴더로 적다가 방주가 작품 번호를 찾으면
// 번호로 적는다. 그래서 열쇠·모아 목록의 id·폴더 가운데 하나라도 같으면 한 게임으로 묶는다.

import { normPath } from "./bangjuGames";
import type { AppView, BangjuGame, GameMark, Play, PlayLog } from "./types";

export const MARK_LABEL: Record<GameMark, string> = { want: "하고 싶은 것", playing: "하는 중", done: "다 한 것", dropped: "그만둔 것" };
export const MARK_ICON: Record<GameMark, string> = { want: "☆", playing: "▶", done: "✓", dropped: "–" };
export const MARKS = Object.keys(MARK_LABEL) as GameMark[];

// ---------------------------------------------------------------- 어느 게임인지
/** 이 게임을 가리킬 수 있는 열쇠, 오래가는 것부터 (playtime.rs key_of 와 같은 차례). 맨 끝은 늘 모아 목록의 id. */
export function keysOf(app: Pick<AppView, "id" | "target"> | null, g: BangjuGame | undefined): string[] {
  const out: string[] = [];
  const i = g?.info;
  if (i && i.id && i.site && i.site !== "own") out.push(`${i.site}:${i.id}`);
  if (g?.code) out.push(`dlsite:${g.code}`);
  if (g?.steam_appid) out.push(`steam:${g.steam_appid}`);
  const steam = app && /^steam:\/\/rungameid\/(\d+)$/i.exec(app.target);
  if (steam) out.push(`steam:${steam[1]}`);
  if (g?.path) out.push(`folder:${normPath(g.path)}`);
  if (app) out.push(`app:${app.id}`);
  return [...new Set(out)];
}

/** 한 번 한 것을 가리키는 열쇠들. 여러 가지가 섞여 있는 폴더(file:)의 게임은 폴더로 묶지 않는다. */
function playKeys(p: Play): string[] {
  const out = [p.game];
  if (p.app) out.push(`app:${p.app}`);
  if (p.folder && !p.game.startsWith("file:")) out.push(`folder:${normPath(p.folder)}`);
  return out;
}

export interface PlayIndex {
  plays: Play[];
  /** 열쇠 → 묶음 번호 */
  at: Map<string, number>;
  groups: Play[][];
}

export function indexPlays(plays: Play[]): PlayIndex {
  const up: number[] = [];
  const root = (i: number): number => (up[i] === i ? i : (up[i] = root(up[i])));
  const id = new Map<string, number>();
  const first: number[] = [];
  for (const p of plays) {
    const ids = playKeys(p).map((k) => {
      let i = id.get(k);
      if (i === undefined) {
        i = up.length;
        up.push(i);
        id.set(k, i);
      }
      return root(i);
    });
    for (const i of ids) up[root(i)] = root(ids[0]);
    first.push(ids[0]);
  }
  const no = new Map<number, number>();
  const groups: Play[][] = [];
  plays.forEach((p, n) => {
    const r = root(first[n]);
    let g = no.get(r);
    if (g === undefined) {
      g = groups.length;
      groups.push([]);
      no.set(r, g);
    }
    groups[g].push(p);
  });
  return { plays, groups, at: new Map([...id].map(([k, i]) => [k, no.get(root(i))!])) };
}

/** 이 게임을 한 것 모두 (옛것부터). */
export function playsOf(idx: PlayIndex, keys: string[]): Play[] {
  const got = new Set(keys.map((k) => idx.at.get(k)).filter((n): n is number => n !== undefined));
  if (got.size === 1) return idx.groups[[...got][0]];
  return [...got].flatMap((n) => idx.groups[n]).sort((a, b) => a.start - b.start);
}

export const secsOf = (plays: Play[]) => plays.reduce((a, p) => a + p.secs, 0);
export const lastOf = (plays: Play[]) => plays.reduce((a, p) => Math.max(a, p.end), 0);

/** 적어 둔 것 + 지금 하고 있는 것 (1분이 넘은 것만: 끝났을 때 적히는 것과 같게). */
export const allPlays = (log: PlayLog | null): Play[] => (log ? [...log.plays, ...log.playing.filter((p) => p.secs >= 60).map((p) => ({ ...p, live: true }))] : []);

export function markOf(log: PlayLog | null, keys: string[]): GameMark | "" {
  if (!log) return "";
  for (const k of keys) if (log.marks[k]) return log.marks[k].mark;
  return "";
}

// ---------------------------------------------------------------- 글로
/** 35분 · 2시간 · 12시간 30분 · 123시간 */
export function fmtPlay(secs: number): string {
  const min = Math.round(secs / 60);
  if (min < 60) return `${min}분`;
  const h = Math.floor(min / 60);
  return h >= 100 || min % 60 === 0 ? `${(h >= 100 ? Math.round(min / 60) : h).toLocaleString()}시간` : `${h}시간 ${min % 60}분`;
}

const DAY = 86_400_000;
const WEEKDAY = ["일", "월", "화", "수", "목", "금", "토"];
const midnight = (t: number) => {
  const d = new Date(t);
  return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
};
const addDays = (t: number, n: number) => {
  const d = new Date(t);
  return new Date(d.getFullYear(), d.getMonth(), d.getDate() + n).getTime();
};

/** 오늘 · 어제 · 5일 전 · 3달 전 · 1년 2달 전 */
export function agoText(t: number, now: number): string {
  const days = Math.round((midnight(now) - midnight(t)) / DAY);
  if (days <= 0) return "오늘";
  if (days === 1) return "어제";
  if (days < 31) return `${days}일 전`;
  const m = Math.max(1, Math.floor(days / 30.44));
  return m < 12 ? `${m}달 전` : `${Math.floor(m / 12)}년${m % 12 ? ` ${m % 12}달` : ""} 전`;
}

export function dayText(t: number, withYear = false): string {
  const d = new Date(t);
  return `${withYear ? `${d.getFullYear()}년 ` : ""}${d.getMonth() + 1}월 ${d.getDate()}일 (${WEEKDAY[d.getDay()]})`;
}

// ---------------------------------------------------------------- 날마다 나누기
/** 자정을 넘긴 것은 날마다 나눈다 (밤에 시작해 새벽까지 한 것이 하루에 몰리지 않게). 합은 secs 그대로. */
export function splitDays(p: Play): { day: number; secs: number }[] {
  const from = midnight(p.start);
  const long = p.end - p.start;
  if (long <= 0 || midnight(p.end) === from) return [{ day: from, secs: p.secs }];
  const out: { day: number; secs: number }[] = [];
  let left = p.secs;
  for (let d = from; d < p.end; d = addDays(d, 1)) {
    const next = addDays(d, 1);
    const part = next >= p.end ? left : Math.round((p.secs * (Math.min(next, p.end) - Math.max(d, p.start))) / long);
    out.push({ day: d, secs: part });
    left -= part;
  }
  return out;
}

// ---------------------------------------------------------------- 기간
export type PeriodKind = "week" | "month" | "year" | "all";
export interface Bar {
  from: number;
  to: number;
  /** 막대 밑 글 ("" = 자리가 좁아서 비움) */
  label: string;
  title: string;
}
export interface Period {
  kind: PeriodKind;
  from: number;
  to: number;
  title: string;
  bars: Bar[];
}

const month = (y: number, m: number) => new Date(y, m, 1).getTime();

/** 기간 하나. back = 몇 칸 앞의 것인지 (0 = 이번). first = 맨 처음 한 때 ('전체'가 언제부터인지). */
export function periodOf(kind: PeriodKind, back: number, now: number, first = now): Period {
  const d = new Date(now);
  const days = (from: number, to: number, label: (t: number) => string): Bar[] => {
    const out: Bar[] = [];
    for (let t = from; t < to; t = addDays(t, 1)) out.push({ from: t, to: addDays(t, 1), label: label(t), title: dayText(t) });
    return out;
  };
  if (kind === "week") {
    // 월요일부터
    const from = addDays(midnight(now), -((d.getDay() + 6) % 7) - 7 * back);
    const to = addDays(from, 7);
    const end = addDays(from, 6);
    const name = back === 0 ? "이번 주" : back === 1 ? "지난주" : "";
    const range = `${new Date(from).getMonth() + 1}월 ${new Date(from).getDate()}일 ~ ${new Date(end).getMonth() + 1}월 ${new Date(end).getDate()}일`;
    return { kind, from, to, title: name ? `${name} (${range})` : range, bars: days(from, to, (t) => WEEKDAY[new Date(t).getDay()]) };
  }
  if (kind === "month") {
    const from = month(d.getFullYear(), d.getMonth() - back);
    const m = new Date(from);
    const to = month(m.getFullYear(), m.getMonth() + 1);
    return { kind, from, to, title: `${m.getFullYear()}년 ${m.getMonth() + 1}월`, bars: days(from, to, (t) => ((n) => (n === 1 || n % 5 === 0 ? String(n) : ""))(new Date(t).getDate())) };
  }
  const months = (from: number, to: number, withYear: boolean): Bar[] => {
    const out: Bar[] = [];
    for (let t = from; t < to; ) {
      const x = new Date(t);
      const next = month(x.getFullYear(), x.getMonth() + 1);
      const jan = x.getMonth() === 0;
      out.push({ from: t, to: next, label: withYear ? (jan || t === from ? `${String(x.getFullYear()).slice(2)}.${x.getMonth() + 1}` : "") : `${x.getMonth() + 1}월`, title: `${x.getFullYear()}년 ${x.getMonth() + 1}월` });
      t = next;
    }
    return out;
  };
  if (kind === "year") {
    const y = d.getFullYear() - back;
    return { kind, from: month(y, 0), to: month(y + 1, 0), title: `${y}년`, bars: months(month(y, 0), month(y + 1, 0), false) };
  }
  // 전체: 달마다. 5년이 넘으면 해마다
  const f = new Date(Math.min(first, now));
  const to = month(d.getFullYear(), d.getMonth() + 1);
  const span = (d.getFullYear() - f.getFullYear()) * 12 + d.getMonth() - f.getMonth() + 1;
  if (span > 60) {
    const bars: Bar[] = [];
    for (let y = f.getFullYear(); y <= d.getFullYear(); y++) bars.push({ from: month(y, 0), to: month(y + 1, 0), label: String(y), title: `${y}년` });
    return { kind, from: bars[0].from, to: bars[bars.length - 1].to, title: "처음부터 지금까지", bars };
  }
  const from = month(f.getFullYear(), Math.min(f.getMonth(), span < 6 && f.getFullYear() === d.getFullYear() ? Math.max(0, d.getMonth() - 5) : f.getMonth()));
  return { kind, from, to, title: "처음부터 지금까지", bars: months(from, to, true) };
}

/** 한 조각: 어느 게임을 어느 날 몇 초. */
export interface Slice {
  play: Play;
  day: number;
  secs: number;
}
/** 기간 안에 든 것만, 날마다 나눠서. */
export function slicesIn(plays: Play[], from: number, to: number): Slice[] {
  const out: Slice[] = [];
  for (const play of plays) {
    if (play.end < from || play.start >= to) continue;
    for (const s of splitDays(play)) if (s.day >= from && s.day < to && s.secs > 0) out.push({ play, ...s });
  }
  return out;
}

export function barSecs(slices: Slice[], bars: Bar[]): number[] {
  const out = bars.map(() => 0);
  for (const s of slices) {
    let lo = 0;
    let hi = bars.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (bars[mid].from <= s.day) lo = mid;
      else hi = mid - 1;
    }
    if (bars[lo] && s.day >= bars[lo].from && s.day < bars[lo].to) out[lo] += s.secs;
  }
  return out;
}

/** 세로 눈금: 보기 좋은 시간 간격으로 2~4줄. 돌려주는 것 = 눈금(초), 맨 끝이 막대 칸의 꼭대기. */
export function ticksFor(max: number): number[] {
  const steps = [600, 1200, 1800, 3600, 7200, 10_800, 18_000, 36_000, 72_000, 90_000, 180_000, 360_000, 720_000, 1_800_000, 3_600_000];
  const step = steps.find((s) => max <= s * 4) ?? Math.ceil(max / 4 / 3_600_000) * 3_600_000;
  const n = Math.max(1, Math.ceil(max / step));
  return Array.from({ length: n }, (_, i) => (i + 1) * step);
}

// ---------------------------------------------------------------- 게임마다
export interface GamePlay {
  key: string;
  app: AppView | null;
  game: BangjuGame | undefined;
  name: string;
  secs: number;
  /** 한 번 켜서 끌 때까지가 한 번 */
  count: number;
  last: number;
  live: boolean;
  mark: GameMark | "";
  /** 분류할 때 쓸 열쇠 */
  keys: string[];
}

/** 묶음마다 모아 목록의 어느 줄인지 (목록에서 뺀 게임은 없음). */
export function ownersOf(idx: PlayIndex, apps: AppView[], gameOf: (a: AppView) => BangjuGame | undefined): Map<number, AppView> {
  const owner = new Map<number, AppView>();
  for (const a of apps)
    for (const k of keysOf(a, gameOf(a))) {
      const n = idx.at.get(k);
      if (n !== undefined && !owner.has(n)) owner.set(n, a);
    }
  return owner;
}

/** 한 번 한 것의 게임 이름: 지금 목록의 이름, 없으면 마지막에 적은 이름. */
export function nameOfPlay(idx: PlayIndex, owner: Map<number, AppView>, p: Play): string {
  const n = idx.at.get(p.game);
  if (n === undefined) return p.name;
  return owner.get(n)?.name ?? idx.groups[n][idx.groups[n].length - 1].name;
}

/** 기간 안에 한 게임들, 많이 한 것부터. 목록에서 뺀 게임도 적어 둔 이름으로 나온다. */
export function byGame(slices: Slice[], idx: PlayIndex, owner: Map<number, AppView>, gameOf: (a: AppView) => BangjuGame | undefined, log: PlayLog | null): GamePlay[] {
  const rows = new Map<string, GamePlay & { seen: Set<Play> }>();
  for (const s of slices) {
    const n = idx.at.get(s.play.game)!;
    const app = owner.get(n) ?? null;
    const key = app ? app.id : `#${n}`;
    let r = rows.get(key);
    if (!r) {
      const game = app ? gameOf(app) : undefined;
      const keys = app ? keysOf(app, game) : [...new Set(idx.groups[n].flatMap((p) => [p.game]))];
      r = { key, app, game, name: nameOfPlay(idx, owner, s.play), secs: 0, count: 0, last: 0, live: false, mark: markOf(log, keys), keys, seen: new Set() };
      rows.set(key, r);
    }
    r.secs += s.secs;
    r.seen.add(s.play);
    r.last = Math.max(r.last, s.play.end);
    r.live ||= !!s.play.live;
  }
  return [...rows.values()].map(({ seen, ...r }) => ({ ...r, count: seen.size })).sort((a, b) => b.secs - a.secs || b.last - a.last);
}

// ---------------------------------------------------------------- 압축 보관하면 좋은 게임
export interface PackCandidate {
  app: AppView;
  game: BangjuGame;
  size: number;
  /** 마지막으로 한 때 (ms). 0 = 모름 */
  last: number;
  mark: GameMark | "";
  why: "done" | "dropped" | "old" | "unknown";
}

/** 마지막으로 한 때: 플레이 기록 · 마지막 세이브 · 모아에서 켠 때 가운데 가장 나중. */
export function lastPlayed(app: AppView, g: BangjuGame | undefined, plays: Play[]): number {
  const save = g?.last_save ? new Date(g.last_save).getTime() : 0;
  return Math.max(lastOf(plays), Number.isFinite(save) ? save : 0, app.lastLaunched || 0);
}

/** 다 했거나 그만둔 게임, 몇 달 넘게 안 한 게임 (용량 큰 것부터). 하는 중·하고 싶은 것은 빼고, 언제 했는지 모르면 unknown. */
export function packCandidates(apps: AppView[], gameOf: (a: AppView) => BangjuGame | undefined, idx: PlayIndex, log: PlayLog | null, months: number, now: number): PackCandidate[] {
  const d = new Date(now);
  const limit = new Date(d.getFullYear(), d.getMonth() - months, d.getDate()).getTime();
  const seen = new Set<string>();
  const out: PackCandidate[] = [];
  for (const app of apps) {
    const game = gameOf(app);
    if (!game || game.state === "archived" || !game.can_archive || game.running || seen.has(normPath(game.path))) continue;
    seen.add(normPath(game.path));
    const keys = keysOf(app, game);
    const mark = markOf(log, keys);
    if (mark === "playing" || mark === "want") continue;
    const last = lastPlayed(app, game, playsOf(idx, keys));
    const why = mark || (last ? (last < limit ? "old" : "") : app.installed && app.installed > limit ? "" : "unknown");
    if (why) out.push({ app, game, size: game.size, last, mark, why });
  }
  return out.sort((a, b) => b.size - a.size);
}
