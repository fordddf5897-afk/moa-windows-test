// 0.23.0: 게임 관리 화면의 계산 (화면 부품 없이, tools/ui-tests 에서 시험).
// 게임을 찾고 비교하고 옮기는 일은 방주(games.*)가 한다.
import { gameKind, normPath } from "./bangjuGames";
import { compare } from "./compare";
import { toChosung } from "./search";
import type { BangjuGame, GameCompare, GameRemoveRow, GamesRemoved, TwinRow, ZipHoldDone, ZipRow, ZipState } from "./types";

const num = (n: number) => n.toLocaleString();
export const baseName = (p: string) => p.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || p;

// ---------- 목록에서 찾기 (방주 core/textfind.py 와 같은 규칙) ----------
/** 띄어 쓴 단어가 모두 들었는지. 띄어쓰기는 무시하고, 한글 첫소리(ㅇㅅㅇㅇㄱ)로도 찾는다. */
export function hasWords(query: string, ...texts: (string | null | undefined)[]): boolean {
  const words = query.normalize("NFKC").toLowerCase().normalize("NFC").split(/\s+/).filter(Boolean).map(plainJamo);
  if (!words.length) return true;
  const t = texts.filter(Boolean).join(" ").normalize("NFKC").toLowerCase().normalize("NFC");
  const plain = t.replace(/\s/g, "");
  let first: string | null = null;
  return words.every((w) => t.includes(w) || plain.includes(w) || (/^[ㄱ-ㅎ]+$/.test(w) && (first ??= toChosung(plain)).includes(w)));
}
const CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ";
/** NFKC 가 ㄱ(U+3131)을 첫소리 자모(U+1100)로 바꾼다 → 비교하려고 되돌린다 */
const plainJamo = (s: string) => [...s].map((c) => CHO[c.charCodeAt(0) - 0x1100] ?? c).join("");

// ---------- 게임 목록 ----------
export type GameSort = "name" | "kind" | "size" | "last_save" | "note" | "maker" | "path";
/** 참고 칸: 방주 창의 '특징'과 같은 것 */
export function notesOf(g: BangjuGame, c: GameCompare | null): string[] {
  const k = normPath(g.path);
  const out = [];
  if (g.running) out.push("실행 중");
  if (g.archive) out.push("압축본 있음");
  if (c?.archives.some((a) => a.folder && normPath(a.folder) === k)) out.push("압축파일 있음");
  if (c?.pairs.some((p) => p.sides.some((s) => normPath(s.path) === k))) out.push("두 벌");
  if (g.steam_managed) out.push("Steam 설치");
  else if (g.installer) out.push("설치형");
  return out;
}
export function sortGames(rows: BangjuGame[], key: GameSort | null, desc: boolean, note: (g: BangjuGame) => string): BangjuGame[] {
  if (!key) return rows;
  const val = (g: BangjuGame) =>
    key === "kind" ? gameKind(g) : key === "note" ? note(g) : key === "maker" ? (g.info?.maker ?? "") : key === "last_save" ? (g.last_save ?? "") : g[key];
  // 비어 있는 것은 어느 쪽으로 정렬해도 맨 뒤 (이름만 오래된 줄이 앞을 채우지 않게)
  const out = [...rows].sort((a, b) => {
    const [x, y] = [val(a), val(b)];
    if (!x !== !y) return x ? -1 : 1;
    return (desc ? -1 : 1) * compare(x, y) || compare(a.name, b.name);
  });
  return out;
}

// ---------- 압축파일 ↔ 풀린 폴더 ----------
export const ZIP_TEXT: Record<ZipState, string> = { full: "다 풀려 있음", almost: "거의 다 풀림", partial: "일부만 풀림", none: "풀린 폴더 없음" };
const ZIP_RANK: Record<ZipState, number> = { full: 0, almost: 1, partial: 2, none: 3 };
export type ZipSort = "name" | "size" | "status" | "percent" | "folder";
export const zipName = (r: ZipRow) => baseName(r.path);
export function sortZips(rows: ZipRow[], key: ZipSort | null, desc: boolean): ZipRow[] {
  if (!key) return rows;
  const val = (r: ZipRow) => (key === "name" ? zipName(r) : key === "status" ? ZIP_RANK[r.status] : r[key]);
  const out = [...rows].sort((a, b) => compare(val(a), val(b)) || compare(zipName(a), zipName(b)));
  return desc ? out.reverse() : out;
}
/** 처음에 골라 둘 것: 다 풀려 있는 게임 압축파일. 전에 본 것(before)은 사람이 고른 그대로. */
export function firstZips(rows: ZipRow[], before: Set<string>, sel: Set<string>): Set<string> {
  return new Set(rows.filter((r) => (before.has(r.path) ? sel.has(r.path) : r.status === "full" && r.game)).map((r) => r.path));
}
/** 한꺼번에 고를 때는 풀린 것만. 덜 풀린 것은 하나씩 (압축파일에만 있는 것일 수 있다). */
export function pickableZips(byKey: Map<string, ZipRow>, keys: string[]): { keys: string[]; left: number } {
  const all = keys.map((k) => byKey.get(k)).filter((r): r is ZipRow => !!r);
  if (all.length === 1) return { keys: [all[0].path], left: 0 };
  const ok = all.filter((r) => r.status === "full" || r.status === "almost");
  return { keys: ok.map((r) => r.path), left: all.length - ok.length };
}
export function zipLines(rows: ZipRow[], sizeText: (n: number) => string): string[] {
  const less = rows.filter((r) => r.status === "almost" || r.status === "partial").length;
  const only = rows.filter((r) => r.status === "none");
  const out = [`압축파일 ${num(rows.length)}개(${sizeText(rows.reduce((a, r) => a + r.size, 0))})를 보관함으로 옮길까요?`, "풀린 폴더는 그대로 둬요. [기록]에서 되돌릴 수 있어요."];
  if (less) out.push(`그중 ${num(less)}개는 다 풀린 게 아니에요 (폴더에 없는 파일이 있어요).`);
  if (only.length) out.push(`${num(only.length)}개는 풀린 폴더를 찾지 못했어요. 압축파일에만 있는 것일 수 있어요: ${only.slice(0, 5).map(zipName).join(", ")}${only.length > 5 ? " …" : ""}`);
  return out;
}

// ---------- 같은 게임 두 벌 ----------
/** 세이브가 더 최근인 쪽 (0·1). 둘 다 없거나 같으면 -1 */
export function newerSide(p: TwinRow): -1 | 0 | 1 {
  const [a, b] = p.sides.map((s) => s.last_save ?? "");
  return a === b ? -1 : a > b ? 0 : 1;
}
export const sideKey = (p: TwinRow, i: number) => `${p.n}:${i}`;
/** 고른 쪽 → 방주에 보낼 것. both = 두 쪽을 다 고른 묶음 수 (그러면 그 게임이 하나도 안 남는다) */
export function twinPicks(pairs: TwinRow[], sel: Set<string>): { items: { path: string; keep: string }[]; both: number } {
  const items: { path: string; keep: string }[] = [];
  let both = 0;
  for (const p of pairs) {
    const on = [sel.has(sideKey(p, 0)), sel.has(sideKey(p, 1))];
    if (on[0] && on[1]) both++;
    else if (on[0] || on[1]) items.push({ path: p.sides[on[0] ? 0 : 1].path, keep: p.sides[on[0] ? 1 : 0].path });
  }
  return { items, both };
}

// ---------- 지우기 ----------
/** 지울 수 있는 것과 빼는 것 (Steam·설치한 게임·실행 중 …) */
export function splitRemove(rows: GameRemoveRow[]): { ok: GameRemoveRow[]; skip: GameRemoveRow[] } {
  return { ok: rows.filter((r) => !r.block), skip: rows.filter((r) => r.block) };
}
/** 끝난 뒤에 위에 나오는 글: [굵게, 나머지] */
export function removedText(r: GamesRemoved, sizeText: (n: number) => string): [string, string] {
  const more = [];
  if (r.saves) more.push(`세이브 ${num(r.saves)}개를 먼저 백업했어요.`);
  if (r.stopped) more.push(`중지해서 ${num(r.asked - r.ok - r.failed_count)}개는 하지 않았어요.`);
  if (r.failed_count) more.push(`못 옮긴 것 ${num(r.failed_count)}개.`);
  return [r.ok ? `게임 ${num(r.ok)}개(${sizeText(r.bytes)})를 보관함으로 옮겼어요.` : "아무것도 옮기지 않았어요.", more.join(" ")];
}
export function zipDoneText(r: ZipHoldDone, sizeText: (n: number) => string): [string, string] {
  return [r.ok ? `압축파일 ${num(r.ok)}개(${sizeText(r.bytes)})를 보관함으로 옮겼어요.` : "아무것도 옮기지 않았어요.", r.failed_count ? `그대로 둔 것 ${num(r.failed_count)}개.` : ""];
}
/** 압축 보관한 게임의 압축본을 지우기 전에 (게임이 압축본에만 있으면 분명히 알린다) */
export function packedLines(rows: BangjuGame[], sizeText: (n: number) => string): string[] {
  const only = rows.filter((g) => g.state === "archived").length;
  const size = sizeText(rows.reduce((a, g) => a + (g.archive?.archive_size ?? 0), 0));
  const out = [rows.length === 1 ? `'${rows[0].name}'의 압축본(${size})을 지울까요?` : `압축본 ${num(rows.length)}개(${size})를 지울까요?`];
  if (only) out.push(rows.length === 1 ? "이 게임은 지금 압축본에만 있어요. 지우면 게임도 같이 없어져요." : `이 가운데 ${num(only)}개는 압축본에만 있는 게임이에요. 지우면 게임도 같이 없어져요.`);
  else out.push("게임 폴더는 풀려 있어서 그대로 남아요.");
  out.push("바로 지우지 않고 보관함으로 옮겨요. [기록]에서 되돌릴 수 있어요.");
  return out;
}
