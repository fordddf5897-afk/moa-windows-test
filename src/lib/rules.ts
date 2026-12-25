// 0.22.0: 자동 분류 화면의 계산 (화면 부품 없이, tools/ui-tests 에서 시험).
// 기준을 읽고 옮길 파일을 고르고 옮기는 일은 방주(rules.*)가 한다.
import { compare } from "./compare";
import type { SortAuto, SortDone, SortGroup, SortPlan, SortRaw, SortRule } from "./types";

export interface SortRow {
  /** 방주 목록의 번호 — 옮길 때 이 번호로 부탁한다 */
  n: number;
  /** 다시 미리 봐도 그대로인 열쇠 (경로) */
  key: string;
  name: string;
  path: string;
  folder: string;
  size: number;
  mtime: string;
  rule: number;
  /** 옮길 폴더 ("" = 보관함) */
  to: string;
  clash: boolean;
}
export type SortKey = "name" | "size" | "folder" | "to" | "mtime";
export interface ShownGroup extends SortGroup {
  rows: SortRow[];
}

const num = (n: number) => n.toLocaleString();
export const nameOf = (p: string) => p.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || p;

export function toRow([n, path, size, mtime, rule, to, clash]: SortRaw): SortRow {
  const cut = Math.max(path.lastIndexOf("\\"), path.lastIndexOf("/"));
  return { n, key: path.toLowerCase(), name: path.slice(cut + 1), path, folder: path.slice(0, cut), size, mtime: mtime ?? "", rule, to, clash };
}

/** 기준별 묶음 (묶음의 순서 = 기준의 순서, 정렬은 묶음 안에서) */
export function groupRows(plan: Pick<SortPlan, "groups">, rows: SortRow[], sort: { key: SortKey | null; desc: boolean }): ShownGroup[] {
  const by = new Map<number, SortRow[]>();
  for (const r of rows) by.set(r.rule, [...(by.get(r.rule) ?? []), r]);
  const k = sort.key;
  return plan.groups.map((g) => {
    const list = by.get(g.rule) ?? [];
    if (!k) return { ...g, rows: list };
    const out = [...list].sort((a, b) => compare(a[k], b[k]) || compare(a.name, b.name));
    return { ...g, rows: sort.desc ? out.reverse() : out };
  });
}

/** 다시 미리 봤을 때의 선택: 처음 보는 파일은 골라 두고, 전에 뺀 것은 뺀 채로. */
export function nextPicked(rows: SortRow[], before: SortRow[], sel: Set<string>): Set<string> {
  const off = new Set(before.filter((r) => !sel.has(r.key)).map((r) => r.key));
  return new Set(rows.filter((r) => !off.has(r.key)).map((r) => r.key));
}

export function runLines(picked: SortRow[], size: string): string[] {
  const hold = picked.filter((r) => !r.to).length;
  const clash = picked.filter((r) => r.clash).length;
  const out = [`파일 ${num(picked.length)}개(${size})를 기준대로 옮길까요?`];
  if (hold) out.push(hold === picked.length ? "모두 보관함으로 가요." : `그중 ${num(hold)}개는 보관함으로 가요.`);
  if (clash) out.push(`이름이 겹치는 ${num(clash)}개는 덮어쓰지 않고 '이름 (1)'처럼 바꿔요.`);
  out.push("[기록]에서 언제든 원래 위치로 되돌릴 수 있어요.");
  return out;
}

/** 옮긴 뒤에 위에 나오는 글: [굵게, 나머지] */
export function doneText(d: SortDone, sizeText: (n: number) => string): [string, string] {
  if (!d.ok) return ["아무것도 옮기지 않았어요.", d.failed_count ? `옮기지 못한 것 ${num(d.failed_count)}개.` : ""];
  const more = [];
  if (d.held) more.push(d.held >= d.ok ? "모두 보관함으로 갔어요." : `그중 ${num(d.held)}개는 보관함으로 갔어요.`);
  if (d.failed_count) more.push(`옮기지 못한 것 ${num(d.failed_count)}개.`);
  return [`${num(d.ok)}개(${sizeText(d.bytes)})를 옮겼어요.`, more.join(" ")];
}

// ---------- 기준 ----------
export const newRule = (): SortRule => ({ name: "새 기준", enabled: true, kind: "", ext: [], name_contains: [], older_than_days: 0, min_size_mb: 0, action: "move", move_to: "", by_taken: false, when: "", does: "" });

/** 고른 기준들을 한 칸 위로(-1)·아래로(1). 고른 것끼리의 순서는 그대로. 못 움직이면 null. */
export function moveRules<T>(rules: T[], picked: number[], d: -1 | 1): { rules: T[]; picked: number[] } | null {
  const at = [...new Set(picked)].filter((i) => i >= 0 && i < rules.length).sort((a, b) => a - b);
  if (!at.length || (d < 0 ? at[0] === 0 : at[at.length - 1] === rules.length - 1)) return null;
  const out = [...rules];
  for (const i of d < 0 ? at : [...at].reverse()) [out[i], out[i + d]] = [out[i + d], out[i]];
  return { rules: out, picked: at.map((i) => i + d) };
}

/** "jpg, .PNG webp" → ["jpg", "png", "webp"] (확장자에는 띄어쓰기가 없으니 띄어쓰기로도 나눈다) */
export const splitExt = (text: string) => [...new Set(text.split(/[,;\s]+/).map((x) => x.trim().replace(/^[*.]+/, "").toLowerCase()).filter(Boolean))];
/** "스크린샷, 화면 캡처" → ["스크린샷", "화면 캡처"] */
export const splitWords = (text: string) => [...new Set(text.split(/[,;]+/).map((x) => x.trim()).filter(Boolean))];

/** 옮길 폴더 칸에 날짜 폴더를 붙인다: 이미 날짜가 있으면 그 자리를 바꾼다. */
export function withDate(folder: string, date: "" | "{year}" | "{year}-{month}" | "{year}-{month}-{day}"): string {
  const base = folder.replace(/[\\/]+[^\\/]*\{(year|month|day)\}.*$/, "").replace(/[\\/]+$/, "");
  if (!base) return folder;
  return date ? `${base}${base.includes("/") && !base.includes("\\") ? "/" : "\\"}${date}` : /^[a-z]:$/i.test(base) ? base + "\\" : base;
}

/** {year}-{month} 를 오늘 날짜로 채운 예시 */
export function example(folder: string, now = new Date()): string {
  const two = (n: number) => String(n).padStart(2, "0");
  return folder.replaceAll("{year}", String(now.getFullYear())).replaceAll("{month}", two(now.getMonth() + 1)).replaceAll("{day}", two(now.getDate()));
}

/** 하루 한 번을 켜기 전에 물어보는 글 */
export function autoLines(time: string, count: number, max: number): string[] {
  const out = [`매일 ${time}에 지금 기준대로 분류할까요?`, `지금 기준으로는 파일 ${num(count)}개가 옮겨질 거예요. 자동으로 옮긴 것도 [기록]에서 되돌릴 수 있어요.`];
  if (max && count > max)
    out.push(`지금은 ${num(count)}개라서 한 번에 최대 ${num(max)}개를 넘어요. 이대로면 하나도 옮기지 않고 멈추니까, 먼저 아래 목록을 확인하고 직접 옮겨 두세요.`);
  out.push("모아와 방주를 켜 두지 않아도 그 시간에 잠깐 켜져서 분류하고 꺼져요. PC가 꺼져 있었으면 다음에 켰을 때 해요.");
  return out;
}

export function autoText(a: SortAuto): string {
  if (!a.available) return "윈도우에서만 쓸 수 있어요.";
  return a.registered ? `매일 ${a.time}에 자동으로 분류해요.` : "꺼져 있어요. 켜면 정한 시간에 자동으로 분류해요.";
}
