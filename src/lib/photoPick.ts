// 0.20.0: 사진 고르기 화면의 계산 (화면 부품 없이, tools/ui-tests 에서 시험).
// 사진 읽기·묶기·남길 사진 고르기·옮기기는 방주(photos.*)가 하고, 여기서는 받은 묶음을 잇고 정렬하고 고른 것을 센다.
import { compare } from "./compare";
import type { MenuItem } from "../components/ContextMenu";
import type { PickArgs, PickGroupRaw, PickMode, PickOpts, PickRaw } from "./types";

export interface PickPhoto {
  /** 방주 목록의 번호 — 부탁할 때 이 번호로 */
  n: number;
  key: string;
  path: string;
  name: string;
  folder: string;
  size: number;
  mtime: number;
  /** ★ 남길 사진 (비슷한 사진) */
  keep: boolean;
  /** 방주가 처음에 골라 둔 것 */
  first: boolean;
  /** 선명함 · 이유 · 찍은 곳 · 도구와 작가 (보기마다 다름) */
  info: string;
  why: string;
  when: string;
  time: number;
  w: number;
  h: number;
  sharp: number;
}
export interface PickGroup extends Omit<PickGroupRaw, "files"> {
  /** 첫 사진의 번호 (묶음의 번호 g 는 다시 묶을 때마다 달라진다) */
  key: string;
  files: PickPhoto[];
}
export type PickSort = "" | "time" | "count" | "size" | "name";

/** 처음 고를 때의 차례 → 한 번 더 누르면 반대로. "" = 방주가 준 차례 (보기마다 알맞은 것) */
export const PICK_SORTS: Record<PickSort, { label: string; text: [string, string] }> = {
  "": { label: "기본", text: ["보기에 맞는 차례", "거꾸로"] },
  time: { label: "날짜", text: ["최근 것부터", "오래된 것부터"] },
  count: { label: "사진 수", text: ["많은 것부터", "적은 것부터"] },
  size: { label: "용량", text: ["큰 것부터", "작은 것부터"] },
  name: { label: "이름", text: ["가 → 하", "하 → 가"] },
};
export const MODE_HINT: Record<PickMode, string> = {
  similar: "가장 선명한 한 장만 남기기",
  fail: "흐리거나 너무 어두운 사진",
  trips: "날짜와 찍은 곳으로 묶기",
  ai: "작가·프롬프트로 묶기",
  all: "폴더별·달별로 모두",
};
/** 보기를 고르는 차례 (많이 쓰는 것부터) */
export const MODE_ORDER: PickMode[] = ["similar", "fail", "trips", "ai", "all"];

const num = (n: number) => n.toLocaleString();

export function toPhoto([n, path, size, mtime, keep, first, info, why, when, time, w, h, sharp]: PickRaw): PickPhoto {
  const at = Math.max(path.lastIndexOf("\\"), path.lastIndexOf("/"));
  return { n, key: String(n), path, name: path.slice(at + 1), folder: path.slice(0, at), size, mtime, keep, first, info, why, when, time, w, h, sharp };
}
/** 나눠 받은 것을 잇는다 (큰 묶음은 여러 쪽에 걸쳐 온다) */
export function joinGroups(pages: PickGroupRaw[][]): PickGroup[] {
  const out: PickGroup[] = [];
  for (const g of pages.flat()) {
    const last = out.at(-1);
    if (last?.g === g.g) last.files.push(...g.files.map(toPhoto));
    else out.push({ ...g, key: String(g.files[0]?.[0]), files: g.files.map(toPhoto) });
  }
  return out;
}

/** 처음에 골라 두는 것 (방주 창과 같게: 비슷한 사진은 ★ 말고 모두, 실패 사진은 확실한 것만) */
export const firstKeys = (groups: PickGroup[]): string[] => groups.flatMap((g) => g.files.filter((f) => f.first && !f.keep).map((f) => f.key));
/** 지금 옮길 것 (보이는 묶음에서 고른 것. ★ 남길 사진은 고를 수 없다) */
export const pickedOf = (groups: PickGroup[], sel: Set<string>): PickPhoto[] => groups.flatMap((g) => g.files.filter((f) => !f.keep && sel.has(f.key)));

export function arrange(groups: PickGroup[], sort: PickSort, flip: boolean, hidden: Set<string>): PickGroup[] {
  const shown = groups.filter((g) => !hidden.has(g.key));
  if (!sort) return flip ? shown.reverse() : shown;
  const late = (g: PickGroup) => Math.max(...g.files.map((f) => f.time));
  const bytes = (g: PickGroup) => g.files.reduce((a, f) => a + f.size, 0);
  const val = new Map(shown.map((g) => [g, sort === "time" ? late(g) : sort === "size" ? bytes(g) : g.files.length] as const));
  const way = flip ? -1 : 1;
  return shown
    .map((g, i) => ({ g, i }))
    .sort((a, b) => (sort === "name" ? compare(a.g.title, b.g.title) : val.get(b.g)! - val.get(a.g)!) * way || a.i - b.i)
    .map((x) => x.g);
}

/** 이 묶음에서 가장 선명한 사진에 견준 선명함 (0~100). 비슷한 사진에서 카드 아래의 막대 */
export function sharpPart(f: PickPhoto, g: PickGroup): number {
  const most = Math.max(...g.files.map((x) => x.sharp));
  return most > 0 ? Math.max(2, Math.round((f.sharp / most) * 100)) : 0;
}

/** 확인 창의 글 */
export function holdLines(mode: PickMode, files: PickPhoto[], groups: PickGroup[], fmtSize: (n: number) => string): string[] {
  const keys = new Set(files.map((f) => f.key));
  const from = groups.filter((g) => g.files.some((f) => keys.has(f.key)));
  const lines = [`묶음 ${num(from.length)}개에서 사진 ${num(files.length)}장(${fmtSize(files.reduce((a, f) => a + f.size, 0))})을 보관함으로 옮길까요?`];
  if (mode === "similar") lines.push("묶음마다 ★ 남길 사진은 그대로 있어요.");
  else {
    const whole = from.filter((g) => g.files.length > 1 && g.files.every((f) => keys.has(f.key))).length;
    if (whole && mode !== "fail") lines.push(`묶음 ${num(whole)}개는 사진이 모두 옮겨져요.`);
  }
  lines.push("[기록]에서 되돌릴 수 있어요. 휴지통까지 비워야 빈 공간이 늘어나요.");
  return lines;
}

/** 이 화면이 무엇을 읽은 것인지 한 줄로 */
export const whereText = (a: { folder: string; subfolders: boolean }): string => `${a.folder} · ${a.subfolders ? "하위 폴더까지" : "이 폴더만"}`;

const HOURS: [number, string][] = [[6, "6시간"], [12, "12시간"], [24, "하루"], [48, "이틀"], [72, "사흘"], [168, "일주일"]];
export const tripGapText = (h: number): string => (HOURS.find(([x]) => x === h)?.[1] ?? `${num(h)}시간`) + " 넘게 비면";
/** 고를 수 있는 값들. 방주 창에서 정해 둔 값이 목록에 없으면 같이 보여 준다 */
export const tripGaps = (now: number): number[] => [...new Set([...HOURS.map(([h]) => h), now])].sort((a, b) => a - b);
export const percents = (list: number[], now: number): number[] => [...new Set([...list, now])].sort((a, b) => a - b);

/** 지금 보기에서 고를 수 있는 기준만 (바뀐 것만 보내면 방주 창에서 바꾼 다른 값이 섞이므로 모두 보낸다) */
export const withOpts = (now: PickOpts, patch: Partial<PickOpts>): PickOpts => ({ ...now, ...patch });

/** 갤러리·용량 보기·파일 찾기의 오른쪽 클릭 메뉴 */
export const pickItem = (folder: string, go: (want: PickArgs) => void, label = "이 폴더에서 사진 고르기"): MenuItem => ({ label, onClick: () => go({ folder }) });
