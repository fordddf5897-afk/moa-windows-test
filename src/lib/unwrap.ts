// 0.21.0: 하위 폴더 풀기 화면의 계산 (화면 부품 없이, tools/ui-tests 에서 시험).
// 폴더를 읽고 이름을 정하고 옮기는 일은 방주(unwrap.*)가 한다.
import { compare } from "./compare";
import type { HoldLevel, UnwrapDone, UnwrapList, UnwrapMode, UnwrapPreview, UnwrapRaw } from "./types";

export interface UnwrapRow {
  /** 방주 목록의 번호 — 풀 때 이 번호로 부탁한다 */
  n: number;
  /** 다시 읽어도 그대로인 열쇠 (경로) */
  key: string;
  name: string;
  path: string;
  files: number;
  dirs: number;
  size: number;
  mtime: string;
  /** 방식마다 꺼낼 것의 수 (-1 = 아직 읽지 않음) */
  count: Record<UnwrapMode, number>;
  look: Record<UnwrapMode, [HoldLevel, string[]]>;
}
export type UnwrapSort = "name" | "files" | "size" | "mtime" | "level";
export const LEVEL: Record<HoldLevel, string> = { ok: "", caution: "주의", danger: "위험", block: "못 풀어요" };
const RANK: Record<HoldLevel, number> = { ok: 0, caution: 1, danger: 2, block: 3 };

const num = (n: number) => n.toLocaleString();
const lastName = (p: string) => p.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || p;

export const toRow = ([n, name, path, files, dirs, size, mtime, one, flat, look]: UnwrapRaw): UnwrapRow => ({ n, key: path.toLowerCase(), name, path, files, dirs, size, mtime: mtime ?? "", count: { one, flat }, look });

export function arrange(rows: UnwrapRow[], sort: { key: UnwrapSort | null; desc: boolean }, mode: UnwrapMode): UnwrapRow[] {
  const k = sort.key;
  if (!k) return rows;
  const val = (r: UnwrapRow) => (k === "level" ? RANK[r.look[mode][0]] : r[k]);
  const out = [...rows].sort((a, b) => compare(val(a), val(b)) || compare(a.name, b.name));
  return sort.desc ? out.reverse() : out;
}

/** 한꺼번에 고를 때: 못 푸는 것은 빼고, 위험한 것은 하나씩만 고를 수 있다. */
export function pickable(byKey: Map<string, UnwrapRow>, keys: string[], mode: UnwrapMode): { keys: string[]; danger: number } {
  const all = keys.map((k) => byKey.get(k)).filter((r): r is UnwrapRow => !!r && r.look[mode][0] !== "block");
  if (all.length === 1) return { keys: [all[0].key], danger: 0 };
  const ok = all.filter((r) => r.look[mode][0] !== "danger");
  return { keys: ok.map((r) => r.key), danger: all.length - ok.length };
}

/** 방식을 바꾸거나 다시 읽은 뒤에도 그대로 둘 선택: 없어진 것과 못 푸는 것, 이제 막 위험해진 것은 뺀다. */
export function keepPicked(rows: UnwrapRow[], sel: Set<string>, mode: UnwrapMode, was: UnwrapMode = mode): Set<string> {
  return new Set(rows.filter((r) => sel.has(r.key) && r.look[mode][0] !== "block" && (r.look[mode][0] !== "danger" || r.look[was][0] === "danger")).map((r) => r.key));
}

export function runLines(picked: UnwrapRow[], mode: UnwrapMode, p: Pick<UnwrapPreview, "moves" | "renamed">, folder: string): string[] {
  const where = lastName(folder);
  const out = [p.moves ? `하위 폴더 ${num(picked.length)}개 안의 ${num(p.moves)}개를 '${where}' 폴더로 꺼낼까요?` : `비어 있는 하위 폴더 ${num(picked.length)}개를 치울까요?`];
  if (p.moves) out.push(mode === "one" ? "안쪽 폴더 구조는 그대로 두고 한 단계만 꺼내요." : "안쪽 깊은 곳의 파일까지 모두 꺼내고, 폴더 구조는 없어져요.");
  if (p.renamed) out.push(`이름이 겹치는 ${num(p.renamed)}개는 덮어쓰지 않고 '이름 (1)'처럼 바꿔요.`);
  const care = picked.filter((r) => r.look[mode][0] !== "ok").sort((a, b) => RANK[b.look[mode][0]] - RANK[a.look[mode][0]]);
  for (const r of care.slice(0, 4)) out.push(`${LEVEL[r.look[mode][0]]}: ${r.name} — ${r.look[mode][1][0] ?? ""}`);
  if (care.length > 4) out.push(`주의할 폴더가 ${num(care.length - 4)}개 더 있어요.`);
  out.push("빈 하위 폴더는 보관함으로 옮겨요. [기록]에서 한 번에 되돌릴 수 있어요.");
  return out;
}

export function aboutText(l: Pick<UnwrapList, "skipped_count" | "errors">, rows: number): string {
  const parts = [rows ? `하위 폴더 ${num(rows)}개` : "풀 하위 폴더가 없어요"];
  if (l.skipped_count) parts.push(`건너뛴 폴더 ${num(l.skipped_count)}개 (숨김·바로가기·손대지 않을 폴더)`);
  if (l.errors) parts.push(`읽지 못한 곳 ${num(l.errors)}개`);
  return parts.join(" · ");
}

/** 푼 뒤에 위에 나오는 글: [굵게, 나머지] */
export function doneText(d: UnwrapDone, sizeText: (n: number) => string): [string, string] {
  const main = d.ok ? `${num(d.ok)}개(${sizeText(d.bytes)})를 꺼냈어요.` : d.folders ? `빈 폴더 ${num(d.folders)}개를 보관함으로 옮겼어요.` : "아무것도 옮기지 않았어요.";
  const more = [];
  if (d.ok && d.folders) more.push(`빈 폴더 ${num(d.folders)}개는 보관함으로 옮겼어요.`);
  if (d.renamed) more.push(`이름이 겹쳐서 바꾼 것 ${num(d.renamed)}개.`);
  if (d.failed_count) more.push(`꺼내지 못한 것 ${num(d.failed_count)}개.`);
  return [main, more.join(" ")];
}
