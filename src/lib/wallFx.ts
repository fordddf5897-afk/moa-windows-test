// 0.27.0 바탕화면 전환 효과 고르기 (화면 없이, `npm test`). 효과·방향의 이름과 목록은 바탕화면 변경기가 준다 (settings.get 의 effects) —
// 모아가 따로 갖고 있으면 효과가 늘거나 흑백 그림을 넣었을 때 어긋난다.
import type { WallEffect, WallEffects, WallNamed, WallSetMonitor } from "./types";

export const NONE = "None";
export const RANDOM = "Random";
export const LUMA = "Luma"; // 흑백 그림: 방향 = 그림

export const effectOf = (fx: WallEffects, id?: string): WallEffect | undefined => fx.list.find((e) => e.id === id);

/** 효과를 고르면 방향도: 그 효과에 있는 방향이면 그대로, 없으면 자동 (원래 설정 창과 같다) */
export function pickEffect(fx: WallEffects, m: WallSetMonitor, id: string): Partial<WallSetMonitor> {
  const has = effectOf(fx, id)?.dirs.some((d) => d.id === m.fxDir);
  return { fx: id, fxDir: has ? m.fxDir : "Auto" };
}

/** 방향 목록에 적을 글. 지금 값이 목록에 없으면(그림을 지웠을 때) 그것도 보여 준다 */
export function dirItems(fx: WallEffects, m: WallSetMonitor): [string, string][] {
  const dirs = effectOf(fx, m.fx)?.dirs ?? [];
  const items = dirs.map((d): [string, string] => [d.id, d.note ? `${d.name} · ${d.note}` : d.name]);
  return dirs.length && !dirs.some((d) => d.id === m.fxDir) ? [[m.fxDir ?? "Auto", "지금은 없는 그림"], ...items] : items;
}

/** 무작위에서 나올 수 있는 효과 (없음·무작위 빼고, 기본 순서) */
export const playable = (fx: WallEffects) => fx.list.filter((e) => e.id !== NONE && e.id !== RANDOM);

/** "Slide,Heart" → 고른 것. 비어 있으면 전부 */
export function chosen(fx: WallEffects, text = ""): Set<string> {
  const all = playable(fx).map((e) => e.id);
  const on = all.filter((id) => text.split(",").includes(id));
  return new Set(on.length ? on : all);
}

/** 고른 것 → 저장할 글. 전부면 "" (효과가 늘면 새 효과도 나오게), 차례는 언제나 기본 순서 */
export function listText(fx: WallEffects, on: Set<string>): string {
  const all = playable(fx).map((e) => e.id);
  const some = all.filter((id) => on.has(id));
  return some.length === all.length ? "" : some.join(",");
}

export function listSummary(fx: WallEffects, m: WallSetMonitor): string {
  const all = playable(fx).length;
  const n = chosen(fx, m.fxList).size;
  return `${n === all ? `전체 ${all}개` : `${all}개 중 ${n}개`} · ${m.fxOrder === "Sequential" ? "차례대로" : "섞어서"}`;
}

/** 방향 종류끼리 모으기 */
export const grouped = (fx: WallEffects): { group: WallNamed; items: WallEffect[] }[] => fx.groups.map((group) => ({ group, items: playable(fx).filter((e) => e.group === group.id) })).filter((g) => g.items.length);

// ---------- 길이 ----------
export const MIN_MS = 200;
export const MAX_MS = 5000;
export const secText = (ms = 0) => String(Math.round(ms / 100) / 10);
/** "1.25" → 1300. 0.2~5초가 아니면 null */
export function msOf(text: string): number | null {
  const ms = text.trim() ? Math.round(Number(text) * 10) * 100 : NaN;
  return ms >= MIN_MS && ms <= MAX_MS ? ms : null;
}

/** 시작한 지 t 밀리초일 때 몇 번째 장면 */
export const frameAt = (t: number, ms: number, count: number) => Math.max(0, Math.min(count - 1, Math.round((t / Math.max(1, ms)) * (count - 1))));
