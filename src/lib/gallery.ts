// 0.17.0 갤러리: 언제 찍었는지, 어떻게 묶고 늘어놓을지. 화면 없이 시험한다.
import { compare } from "./compare";
import type { Section } from "./grid";
import { byKind, extText, kindSections } from "./kind";
import { extOf, folderOf, nameOf, shortFolder } from "./media";
import type { GalleryGroup, GallerySort, Photo } from "./types";

/** 모아 화면이 바로 그릴 수 있는 형식 (본체 mediainfo.rs 의 WEB_IMAGES 와 같다). 나머지는 윈도우 미리보기로 보여 준다. */
const WEB = new Set(["jpg", "jpeg", "jfif", "png", "gif", "webp", "bmp", "avif"]);
export const isWebImage = (path: string) => WEB.has(extOf(path));

const NAME_DATE = /(?<!\d)((?:19|20)\d{2})[-_.]?(0[1-9]|1[0-2])[-_.]?(0[1-9]|[12]\d|3[01])(?:[-_ T.]?([01]\d|2[0-3])[-_.:]?([0-5]\d)[-_.:]?([0-5]\d)\d{0,3})?(?!\d)/g;

/** 파일 이름 속 날짜 (방주 core/photos.date_from_name 과 같은 규칙): IMG_20240503_142210, KakaoTalk_20240503_…, 2024-05-03 */
export function dateFromName(path: string, year = new Date().getFullYear()): number {
  for (const m of nameOf(path).replace(/\.[^.]*$/, "").matchAll(NAME_DATE)) {
    const [y, mo, d, h, mi, s] = m.slice(1).map((x) => Number(x ?? 0));
    const t = new Date(y, mo - 1, d, h, mi, s);
    if (y >= 1990 && y <= year + 1 && t.getDate() === d) return t.getTime();
  }
  return 0;
}

const when = new WeakMap<Photo, number>();
/** 찍은 날: 사진 속 정보 → 파일 이름 → 파일을 고친 날. 이 PC 시각. */
export function whenOf(p: Photo): number {
  let t = when.get(p);
  if (t === undefined) {
    t = (p.taken ? new Date(p.taken).getTime() : 0) || dateFromName(p.path) || p.mtime;
    when.set(p, t);
  }
  return t;
}

const two = (n: number) => String(n).padStart(2, "0");
export function dayText(ms: number): string {
  const d = new Date(ms);
  return `${d.getFullYear()}년 ${d.getMonth() + 1}월 ${d.getDate()}일 ${two(d.getHours())}:${two(d.getMinutes())}`;
}

/** 정렬 기준마다 [처음 고를 때, 한 번 더 누를 때] */
export const PHOTO_SORTS: { label: string; ways: [GallerySort, GallerySort]; text: [string, string] }[] = [
  { label: "찍은 날", ways: ["new", "old"], text: ["최근에 찍은 것부터", "오래된 것부터"] },
  { label: "이름", ways: ["name", "nameDown"], text: ["가 → 하", "하 → 가"] },
  { label: "용량", ways: ["size", "sizeUp"], text: ["큰 것부터", "작은 것부터"] },
  { label: "종류", ways: ["kind", "kindDown"], text: ["A → Z", "Z → A"] },
];
const UP = ["이름", "종류"];
/** 지금 정렬: 어느 기준의 어느 쪽인지, 반대로 하면 무엇인지 */
export function photoSort(now: GallerySort) {
  const s = PHOTO_SORTS.find((x) => x.ways.includes(now)) ?? PHOTO_SORTS[0];
  const i = s.ways[1] === now ? 1 : 0;
  // 화살표는 게임 탭과 같은 뜻: ↑ 가 → 하 · 작은 것부터, ↓ 최근 · 큰 것부터
  return { label: s.label, arrow: UP.includes(s.label) === (i === 0) ? "↑" : "↓", text: s.text[i], flipped: s.ways[1 - i], flippedText: s.text[1 - i] };
}

export function sortPhotos(list: Photo[], by: GallerySort): Photo[] {
  const name = (a: Photo, b: Photo) => compare(nameOf(a.path), nameOf(b.path)) || compare(a.path, b.path);
  const f: Record<GallerySort, (a: Photo, b: Photo) => number> = {
    new: (a, b) => whenOf(b) - whenOf(a) || -name(a, b),
    old: (a, b) => whenOf(a) - whenOf(b) || name(a, b),
    name,
    nameDown: (a, b) => -name(a, b),
    size: (a, b) => b.size - a.size || name(a, b),
    sizeUp: (a, b) => a.size - b.size || name(a, b),
    kind: (a, b) => byKind(a, b) || whenOf(b) - whenOf(a) || name(a, b),
    kindDown: (a, b) => -byKind(a, b) || whenOf(a) - whenOf(b) || -name(a, b),
  };
  return [...list].sort(f[by] ?? f.new);
}

/** 달별·폴더별·종류별로 나눈다. 달은 최신이 먼저(오래된순이면 반대로), 폴더는 이름순(이름을 반대로 하면 폴더도). */
export function groupPhotos(list: Photo[], by: GalleryGroup, sort: GallerySort, roots: string[]): Section<Photo>[] {
  const sorted = sortPhotos(list, sort);
  // 나누지 않고 종류로 정렬하면 어디부터 다른 종류인지 알 수 있게 제목을 붙인다
  if (!by) return sort === "kind" || sort === "kindDown" ? kindSections(sorted) : [{ key: "", title: "", items: sorted }];
  const m = new Map<string, Photo[]>();
  for (const p of sorted) {
    const d = by === "month" ? new Date(whenOf(p)) : null;
    const k = d ? `${d.getFullYear()}-${two(d.getMonth() + 1)}` : by === "kind" ? extText(p.path) : folderOf(p.path);
    const g = m.get(k);
    if (g) g.push(p);
    else m.set(k, [p]);
  }
  const keys = [...m.keys()].sort(compare);
  if (by === "month" ? sort !== "old" : by === "kind" ? sort === "kindDown" : sort === "nameDown") keys.reverse();
  return keys.map((k) => {
    const items = m.get(k)!;
    const title = by === "month" ? `${Number(k.slice(0, -3))}년 ${Number(k.slice(-2))}월` : by === "kind" ? k || "알 수 없음" : shortFolder(k, roots);
    return { key: k, title, hint: `${items.length.toLocaleString()}개`, tip: by === "folder" ? k : undefined, items };
  });
}

/** 화면에 맞춘 배율 (작은 사진은 키우지 않는다). turn = 90도씩 돌린 횟수 */
export function fitScale(w: number, h: number, boxW: number, boxH: number, turn = 0): number {
  if (!w || !h) return 1;
  const [a, b] = turn % 2 ? [h, w] : [w, h];
  return Math.min(1, boxW / a, boxH / b);
}
/** 마우스가 가리키는 곳이 그대로 있게 확대한다. at = 화면 가운데에서 잰 위치 */
export function zoomAt(pan: { x: number; y: number }, at: { x: number; y: number }, from: number, to: number) {
  const k = to / from;
  return { x: at.x - (at.x - pan.x) * k, y: at.y - (at.y - pan.y) * k };
}
/** 사진이 화면 밖으로 다 나가지 않게 */
export function clampPan(pan: { x: number; y: number }, w: number, h: number, boxW: number, boxH: number) {
  const lim = (v: number, size: number, box: number) => {
    const m = Math.max(0, (size - box) / 2);
    return Math.max(-m, Math.min(m, v)) || 0; // -0 이 되지 않게
  };
  return { x: lim(pan.x, w, boxW), y: lim(pan.y, h, boxH) };
}
