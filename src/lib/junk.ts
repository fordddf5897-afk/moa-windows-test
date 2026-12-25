// 0.14.0: 찌꺼기·깨진 파일 화면의 계산 (화면 부품 없이, tools/ui-tests 에서 시험).
// 찾는 일과 옮기기·고치기는 방주(junk.*)가 하고, 여기서는 받은 목록을 종류별로 묶고 고른 것을 나눈다.
import { compare } from "./compare";
import type { JunkAbout, JunkKind, JunkOptions, JunkRaw } from "./types";

export interface JunkRow {
  /** 방주 목록의 번호 — 옮기거나 고칠 때 이 번호로 부탁한다 */
  n: number;
  key: string;
  kind: JunkKind;
  path: string;
  name: string;
  folder: string;
  dir: boolean;
  size: number;
  mtime: string;
  note: string;
  sure: boolean;
  /** 고친 이름 ("" = 고치는 것이 아니다) */
  fix: string;
}
export type JunkSort = "name" | "note" | "size" | "mtime" | "folder";

const num = (n: number) => n.toLocaleString();

export function toRow([n, kind, path, dir, size, mtime, note, sure, fix]: JunkRaw): JunkRow {
  const at = Math.max(path.lastIndexOf("\\"), path.lastIndexOf("/"));
  return { n, key: String(n), kind, path, name: path.slice(at + 1), folder: path.slice(0, at), dir, size, mtime: mtime ?? "", note, sure, fix };
}

/** 종류별로 (방주가 준 종류 차례대로), 그 안에서 정렬. */
export function groupRows(rows: JunkRow[], order: JunkKind[], sort: { key: JunkSort | null; desc: boolean }): { kind: JunkKind; rows: JunkRow[]; size: number }[] {
  const k = sort.key;
  return order
    .map((kind) => {
      const own = rows.filter((r) => r.kind === kind);
      if (k) {
        own.sort((a, b) => compare(a[k], b[k]) || compare(a.path, b.path));
        if (sort.desc) own.reverse();
      }
      return { kind, rows: own, size: own.reduce((a, r) => a + r.size, 0) };
    })
    .filter((g) => g.rows.length);
}

/** 처음에 골라 둘 것: 방주가 확실하다고 한 것만. */
export const sureKeys = (rows: JunkRow[]) => new Set(rows.filter((r) => r.sure).map((r) => r.key));

/** 고른 것을 나눈다: 확장자만 안 맞는 멀쩡한 파일은 고치고, 나머지는 보관함으로. */
export function split(rows: JunkRow[], sel: Set<string>): { fix: JunkRow[]; hold: JunkRow[] } {
  const on = rows.filter((r) => sel.has(r.key));
  return { fix: on.filter((r) => r.fix), hold: on.filter((r) => !r.fix) };
}

/** 무엇을 얼마나 봤는지 한 줄. */
export function aboutText(a: JunkAbout, found: number): string {
  const parts = [`폴더 ${num(a.dirs)}개 · 파일 ${num(a.files)}개를 봤어요`];
  if (found) parts.push(`찾은 것 ${num(found)}개`);
  const deep = [a.images && `사진 ${num(a.images)}개`, a.archives && `압축파일 ${num(a.archives)}개`, a.videos && `영상 ${num(a.videos)}개`].filter(Boolean);
  if (deep.length) parts.push(`${deep.join("·")}를 열어 확인`);
  if (a.locked) parts.push(`암호가 걸려 확인하지 못한 압축파일 ${num(a.locked)}개`);
  if (a.skipped) parts.push(`게임·프로그램·개발 폴더 ${num(a.skipped)}개는 건드리지 않음`);
  if (a.errors) parts.push(`읽지 못한 곳 ${num(a.errors)}개`);
  return [...parts, ...a.notes].join(" · ");
}

/** 고른 종류를 확인하는 데 필요한 도구가 없을 때. */
export function missingTools(kinds: Set<JunkKind>, o: Pick<JunkOptions, "seven_zip" | "ffmpeg">): string[] {
  const out = [];
  if (kinds.has("broken_archive") && !o.seven_zip) out.push("7-Zip이 없어서 깨진 압축파일은 찾을 수 없어요.");
  if (kinds.has("broken_video") && !o.ffmpeg) out.push("ffmpeg가 없어서 깨진 영상은 찾을 수 없어요.");
  return out;
}

export function holdLines(rows: JunkRow[], sizeText: (n: number) => string): string[] {
  const dirs = rows.filter((r) => r.dir).length;
  const care = rows.filter((r) => !r.sure).length;
  const out = [`${num(rows.length)}개(${sizeText(rows.reduce((a, r) => a + r.size, 0))})를 보관함으로 옮길까요?`];
  if (dirs) out.push(`그중 빈 폴더가 ${num(dirs)}개예요. 그사이 파일이 생긴 폴더는 건너뛰어요.`);
  if (care) out.push(`'주의'로 표시된 것이 ${num(care)}개 들어 있어요.`);
  out.push("바로 지우지 않아요. [기록]에서 언제든 원래 위치로 되돌릴 수 있어요.");
  return out;
}

export function fixLines(rows: JunkRow[], show = 6): string[] {
  const out = [`${num(rows.length)}개의 확장자를 실제 형식에 맞게 고칠까요?`, ...rows.slice(0, show).map((r) => `${r.name} → ${r.fix}`)];
  if (rows.length > show) out.push(`… 외 ${num(rows.length - show)}개`);
  out.push("파일 내용은 그대로예요. [기록]에서 언제든 되돌릴 수 있어요.");
  return out;
}
