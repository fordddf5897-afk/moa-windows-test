// 0.19.0: 중복 찾기 화면의 계산 (화면 부품 없이, tools/ui-tests 에서 시험).
// 찾기·남길 파일 고르기·안전도·옮기기는 방주(dups.*)가 하고, 여기서는 받은 묶음을 거르고 정렬하고 고른 것을 센다.
import { compare } from "./compare";
import { extOf, nameOf } from "./media";
import type { DupGroupRaw, DupLevel, DupRaw } from "./types";

export interface DupFile {
  /** 방주 목록의 번호 — 부탁할 때 이 번호로 */
  n: number;
  key: string;
  path: string;
  name: string;
  folder: string;
  size: number;
  mtime: number;
  level: DupLevel;
  /** "기준" · "완전 같음" · "97%" · "95% · 소리 다름" */
  sim: string;
  /** 1920×1080 · 3:20 */
  about: string;
  why: string[];
}
export interface DupGroup extends Omit<DupGroupRaw, "files"> {
  key: string;
  files: DupFile[];
}
export type DupOnly = "all" | "safe" | "look" | "same" | "similar";
export type DupSort = "free" | "count" | "sim" | "name";

export const ONLY: Record<DupOnly, string> = { all: "모두", safe: "안전한 것", look: "확인할 것", same: "똑같은 파일", similar: "비슷한 것" };
export const ONLY_HINT: Partial<Record<DupOnly, string>> = { safe: "안전이 있는 묶음", look: "주의·위험이 있는 묶음" };
export const LEVEL: Record<DupLevel, string> = { keep: "남길 파일", safe: "안전", caution: "주의", danger: "위험" };
/** 처음 고를 때는 큰 것부터 (이름만 가 → 하) */
export const SORTS: Record<DupSort, { label: string; text: [string, string] }> = {
  free: { label: "늘어날 공간", text: ["많은 것부터", "적은 것부터"] },
  count: { label: "파일 수", text: ["많은 것부터", "적은 것부터"] },
  sim: { label: "유사도", text: ["높은 것부터", "낮은 것부터"] },
  name: { label: "이름", text: ["가 → 하", "하 → 가"] },
};

const num = (n: number) => n.toLocaleString();

export function toFile([n, path, size, mtime, level, sim, about, why]: DupRaw): DupFile {
  const at = Math.max(path.lastIndexOf("\\"), path.lastIndexOf("/"));
  return { n, key: String(n), path, name: path.slice(at + 1), folder: path.slice(0, at), size, mtime, level, sim, about, why };
}
export const toGroup = (g: DupGroupRaw): DupGroup => ({ ...g, key: String(g.g), files: g.files.map(toFile) });

/** 처음에 골라 두는 것: 방주가 '안전'이라고 본 것만 (방주 창과 같게) */
export const safeKeys = (groups: DupGroup[]): string[] => groups.flatMap((g) => g.files.filter((f) => f.level === "safe").map((f) => f.key));

/** 묶음에서 가장 덜 비슷한 것의 유사도. 모두 완전히 같으면 101 */
export function lowest(g: DupGroup): number {
  return Math.min(101, ...g.files.filter((f) => f.level !== "keep").map((f) => (f.sim === "완전 같음" ? 101 : parseFloat(f.sim) || 0)));
}

/** 거르고 정렬한 묶음들 */
export function arrange(groups: DupGroup[], by: { only: DupOnly; kind: string; sort: DupSort; flip: boolean; hidden?: Set<string> }): DupGroup[] {
  const fits = (g: DupGroup) => {
    if (by.hidden?.has(g.key) || (by.kind && g.kind !== by.kind)) return false;
    if (by.only === "safe") return g.files.some((f) => f.level === "safe");
    if (by.only === "look") return g.files.some((f) => f.level === "caution" || f.level === "danger");
    if (by.only === "same") return g.files.every((f) => f.level === "keep" || f.sim === "완전 같음");
    return by.only !== "similar" || g.files.some((f) => f.level !== "keep" && f.sim !== "완전 같음");
  };
  const val = (g: DupGroup) => (by.sort === "count" ? g.files.length : by.sort === "sim" ? lowest(g) : g.free);
  const way = by.flip ? -1 : 1;
  return groups
    .filter(fits)
    .map((g, i) => ({ g, i }))
    .sort((a, b) => (by.sort === "name" ? compare(a.g.files[0].name, b.g.files[0].name) : val(b.g) - val(a.g)) * way || a.i - b.i)
    .map((x) => x.g);
}

/** 지금 옮길 것 (보이는 묶음에서 고른 것. 남길 파일은 고를 수 없다) */
export const pickedOf = (groups: DupGroup[], sel: Set<string>): DupFile[] => groups.flatMap((g) => g.files.filter((f) => f.level !== "keep" && sel.has(f.key)));

/** 한꺼번에 고를 수 있는 것: 남길 파일과 '위험'은 빼고 (위험한 것은 하나씩 확인하고 고른다) */
export function pickable(byKey: Map<string, DupFile>, keys: string[]): { keys: string[]; danger: number } {
  const all = keys.flatMap((k) => byKey.get(k) ?? []).filter((f) => f.level !== "keep");
  const ok = all.filter((f) => f.level !== "danger");
  return { keys: ok.map((f) => f.key), danger: all.length - ok.length };
}

/** 확인 창의 글 */
export function holdLines(files: DupFile[], fmtSize: (n: number) => string): string[] {
  const of = (l: DupLevel) => files.filter((f) => f.level === l);
  const counts = (["safe", "caution", "danger"] as const).filter((l) => of(l).length).map((l) => `${LEVEL[l]} ${num(of(l).length)}개`);
  const lines = [`${num(files.length)}개(${fmtSize(files.reduce((a, f) => a + f.size, 0))})를 보관함으로 옮길까요?`, `${counts.join(" · ")}. 묶음마다 ★ 남길 파일은 그대로 있어요.`];
  for (const f of of("danger").slice(0, 4)) lines.push(`위험: ${f.name} — ${f.why[0] ?? ""}`);
  const why = new Map<string, number>();
  for (const f of of("caution")) why.set(f.why[0] ?? "", (why.get(f.why[0] ?? "") ?? 0) + 1);
  const top = [...why].filter(([w]) => w).sort((a, b) => b[1] - a[1]);
  for (const [w, n] of top.slice(0, 3)) lines.push(`주의 ${num(n)}개: ${w}`);
  if (top.length > 3) lines.push(`주의할 이유가 ${num(top.length - 3)}가지 더 있어요. 파일에 마우스를 올리면 보여요.`);
  lines.push("[기록]에서 되돌릴 수 있어요. 휴지통까지 비워야 빈 공간이 늘어나요.");
  return lines;
}

/** 이 폴더(하위 폴더까지)에 있는 것을 남길 파일로: 바꿔야 하는 묶음마다 하나씩 번호 */
export function keepIn(groups: DupGroup[], folder: string): number[] {
  const f = folder.replace(/[\\/]+$/, "").toLowerCase();
  const inside = (x: DupFile) => {
    const at = x.folder.toLowerCase();
    return at === f || at.startsWith(f + "\\") || at.startsWith(f + "/");
  };
  return groups.flatMap((g) => {
    if (g.files.some((x) => x.level === "keep" && inside(x))) return [];
    const one = g.files.find(inside);
    return one ? [one.n] : [];
  });
}

/** 이 화면이 무엇을 찾은 것인지 한 줄로 */
export function whatText(a: { folders: string[]; kind: string; compare: string; min_mb: number; only: string }, kinds: [string, string][], threshold: number): string {
  const how = a.compare === "similar" ? `비슷한 것까지 (${threshold}%)` : "똑같은 파일만";
  if (a.only) return `'${nameOf(a.only)}'와 같은 파일 · ${how}`;
  const where = a.folders.length === 1 ? a.folders[0] : `폴더 ${num(a.folders.length)}개`;
  return [where, kinds.find((k) => k[0] === a.kind)?.[1], how, a.min_mb > 0 ? `${a.min_mb}MB 이상` : ""].filter(Boolean).join(" · ");
}

export type Openable = "photo" | "video" | "song" | "";
const PHOTO = new Set("jpg jpeg jfif png gif webp bmp avif heic heif tif tiff".split(" "));
const VIDEO = new Set("mp4 mkv avi mov wmv webm m4v ts m2ts mts flv mpg mpeg 3gp ogv vob".split(" "));
const SONG = new Set("mp3 flac wav m4a ogg opus aac".split(" "));
/** 모아 안에서 어떻게 열어 볼지 */
export function openWith(path: string): Openable {
  const e = extOf(path);
  return PHOTO.has(e) ? "photo" : VIDEO.has(e) ? "video" : SONG.has(e) ? "song" : "";
}
