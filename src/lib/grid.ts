// 0.17.0: 아주 긴 목록을 보이는 만큼만 그리기 위한 계산 (갤러리·음악). 화면 없이 시험한다.
// 묶음(달·폴더)마다 제목 줄 하나, 그 아래로 칸이 놓인다. 모든 높이를 미리 알기 때문에 어디를 보든 바로 그릴 수 있다.

export interface Section<T> {
  key: string;
  /** 비어 있으면 제목 줄이 없다 */
  title: string;
  hint?: string;
  tip?: string;
  items: T[];
}
export interface Row {
  y: number;
  h: number;
  /** 제목 줄이면 몇 번째 묶음인지, 칸 줄이면 -1 */
  head: number;
  /** 칸 줄: 전체에서 몇 번째 것부터 몇 번째 앞까지 */
  from: number;
  to: number;
}
export interface Layout<T> {
  sections: Section<T>[];
  flat: T[];
  rows: Row[];
  height: number;
  cols: number;
  cellW: number;
  cellH: number;
  gap: number;
}
export interface LayoutOptions {
  /** 칸의 가장 작은 너비. 0 = 한 줄에 하나 (표) */
  min: number;
  gap: number;
  /** 칸 높이. 없으면 정사각형 + extra */
  cellH?: number;
  /** 0.19.0: 그림 부분의 높이 = 너비 × ratio (기본 1) */
  ratio?: number;
  extra?: number;
  headH: number;
}

export function layout<T>(sections: Section<T>[], width: number, o: LayoutOptions): Layout<T> {
  const cols = o.min ? Math.max(1, Math.floor((width + o.gap) / (o.min + o.gap))) : 1;
  const cellW = Math.max(1, (width - o.gap * (cols - 1)) / cols);
  const cellH = o.cellH ?? Math.round(cellW * (o.ratio ?? 1)) + (o.extra ?? 0);
  const rows: Row[] = [];
  const flat: T[] = [];
  let y = 0;
  sections.forEach((s, i) => {
    if (s.title) {
      rows.push({ y, h: o.headH, head: i, from: 0, to: 0 });
      y += o.headH;
    }
    for (let k = 0; k < s.items.length; k += cols) {
      const from = flat.length;
      flat.push(...s.items.slice(k, k + cols));
      rows.push({ y, h: cellH, head: -1, from, to: flat.length });
      y += cellH + o.gap;
    }
  });
  return { sections, flat, rows, height: Math.max(0, y - o.gap), cols, cellW, cellH, gap: o.gap };
}

/** 아래쪽 끝이 y 보다 아래인 첫 줄 */
function firstRow(rows: Row[], y: number): number {
  let a = 0;
  let b = rows.length;
  while (a < b) {
    const m = (a + b) >> 1;
    if (rows[m].y + rows[m].h > y) b = m;
    else a = m + 1;
  }
  return a;
}

/** 이 높이 사이에 걸친 줄들 */
export function rowsBetween<T>(l: Layout<T>, top: number, bottom: number): Row[] {
  const out: Row[] = [];
  for (let i = firstRow(l.rows, top); i < l.rows.length && l.rows[i].y < bottom; i++) out.push(l.rows[i]);
  return out;
}

/** 이 네모에 닿은 칸들 (끌어서 선택하기) */
export function cellsIn<T>(l: Layout<T>, x0: number, y0: number, x1: number, y1: number): number[] {
  const out: number[] = [];
  for (const r of rowsBetween(l, y0, y1)) {
    if (r.head >= 0) continue;
    for (let i = r.from; i < r.to; i++) {
      const x = (i - r.from) * (l.cellW + l.gap);
      if (x < x1 && x + l.cellW > x0) out.push(i);
    }
  }
  return out;
}

const rowOf = <T,>(l: Layout<T>, index: number) => l.rows.findIndex((r) => r.head < 0 && index >= r.from && index < r.to);

/** 이 칸의 위·아래 (그 칸이 보이게 굴릴 때) */
export function spanOf<T>(l: Layout<T>, index: number): { y: number; h: number } | null {
  const i = rowOf(l, index);
  return i < 0 ? null : { y: l.rows[i].y, h: l.rows[i].h };
}

/** 화살표 키: 옆 칸, 또는 바로 위·아래 줄의 같은 자리 (짧은 줄이면 끝 칸) */
export function step<T>(l: Layout<T>, index: number, dir: "left" | "right" | "up" | "down"): number {
  if (!l.flat.length) return -1;
  if (index < 0) return 0;
  if (dir === "left") return Math.max(0, index - 1);
  if (dir === "right") return Math.min(l.flat.length - 1, index + 1);
  let i = rowOf(l, index);
  if (i < 0) return 0;
  const col = index - l.rows[i].from;
  const d = dir === "up" ? -1 : 1;
  do i += d;
  while (l.rows[i]?.head >= 0);
  const r = l.rows[i];
  return r ? Math.min(r.from + col, r.to - 1) : index;
}
