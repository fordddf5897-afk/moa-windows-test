// 0.18.0 영상: 어떻게 재생할지, 어디까지 봤는지, 이어서 볼 것 — 화면 없이 시험한다.
import { byName, episodeOf, neighbour } from "./episodes";
import { byKind, codecText } from "./kind";
import { extOf, folderOf, nameOf } from "./media";
import type { FileNote, FolderNote, Span, Video, VideoInfo, VideoNotes, VideoSort } from "./types";

// ---------------------------------------------------------------- 재생하는 방법
/** direct = 파일 그대로 · sound = 그림은 그대로, 소리만 바꿔서 · picture = 그림까지 바꿔서 */
export type Way = "direct" | "sound" | "picture";
export interface Can {
  hevc: boolean;
  av1: boolean;
}
const SOUND = new Set(["aac", "mp3", "flac", "opus", "vorbis"]);

/** 모아 화면(WebView2)이 그대로 할 수 있는 것은 그대로. docs/DESIGN.md '영상 재생'의 표. */
export function wayOf(path: string, info: VideoInfo | null, audio: number, can: Can): Way {
  if (!info) return "direct"; // ffmpeg 가 없다 → 되는 데까지
  const v = info.picture;
  const usual = !!v && /^yuvj?420p(10le)?$/.test(v.pix);
  const picture = !v || (v.codec === "h264" ? usual || /^yuvj?4(22|44)p$/.test(v.pix) : v.codec === "hevc" ? can.hevc && usual : v.codec === "av1" ? can.av1 && usual : v.codec === "vp9" || (v.codec === "vp8" && extOf(path) !== "avi"));
  if (!picture) return "picture";
  const box = /matroska|webm|mov,mp4/.test(info.container);
  const a = info.audio[audio];
  if (box && audio === 0 && (!a || SOUND.has(a.codec))) return "direct"; // 화면은 첫 소리 트랙만 틀 수 있다
  if (!box && !/mpegts/.test(info.container)) return "picture"; // avi 는 장면의 시각이 정확하지 않다
  return v?.codec === "vp8" ? "picture" : "sound";
}
/** 이어 붙일 조각의 형식 (SourceBuffer) */
export function pieceType(info: VideoInfo, way: Way, audio: boolean): string {
  const ten = !!info.picture?.pix.includes("10");
  const kept: Record<string, string> = { h264: ten ? "avc1.6E0033" : "avc1.640033", hevc: ten ? "hvc1.2.4.L153.B0" : "hvc1.1.6.L153.B0", vp9: ten ? "vp09.02.51.10" : "vp09.00.51.08", av1: ten ? "av01.0.13M.10" : "av01.0.13M.08" };
  const v = way === "sound" ? kept[info.picture?.codec ?? ""] : "avc1.640033";
  return `video/mp4; codecs="${[info.picture && v, audio && "mp4a.40.2"].filter(Boolean).join(",")}"`;
}
/** 못 하면 다음으로 해 볼 것 */
export const nextWay = (w: Way): Way | null => (w === "direct" ? "sound" : w === "sound" ? "picture" : null);

const LANG: Record<string, string> = { kor: "한국어", ko: "한국어", jpn: "일본어", ja: "일본어", eng: "영어", en: "영어", chi: "중국어", zho: "중국어", zh: "중국어", fre: "프랑스어", fra: "프랑스어", ger: "독일어", deu: "독일어", spa: "스페인어", ita: "이탈리아어", rus: "러시아어", tha: "태국어", vie: "베트남어", por: "포르투갈어" };
export const langText = (code: string) => LANG[code.toLowerCase()] ?? code;
export function trackText(t: { index: number; lang: string; title: string; codec: string; about: string }): string {
  const ch = /\b(mono|stereo|\d\.\d)/.exec(t.about)?.[1];
  return [langText(t.lang) || `트랙 ${t.index + 1}`, t.title, `${codecText(t.codec)}${ch ? ` ${ch.replace("stereo", "2.0").replace("mono", "1.0")}` : ""}`].filter(Boolean).join(" · ");
}
/** 처음에 고를 소리: 지난 화에서 고른 말 → 기본 → 첫 번째 */
export function firstAudio(info: VideoInfo | null, folder: FolderNote | undefined): number {
  const a = info?.audio ?? [];
  const want = folder?.audio;
  if (want) {
    const same = a.filter((t) => t.lang === want.lang);
    if (same.length === 1) return same[0].index;
    if (a[want.index]?.lang === want.lang) return want.index;
  }
  return Math.max(0, a.findIndex((t) => t.default));
}

// ---------------------------------------------------------------- 어디까지 봤나
/** 파일을 옮겨도 이어지게 이름과 크기로 */
export const fileKey = (v: { path: string; size: number }) => `${nameOf(v.path).toLowerCase()}|${v.size}`;
export const folderKey = (path: string) => folderOf(path).toLowerCase();
export const noteOf = (n: VideoNotes, v: { path: string; size: number }): FileNote | undefined => n.files[fileKey(v)];

/** 엔딩 뒤에 이만큼(초)도 안 남으면 볼 것이 없다 */
const NOTHING = 5;
/** 엔딩 뒤가 이보다 짧으면(예고편쯤) 엔딩에서 멈춘 것도 다 본 것으로 표시한다 */
const PREVIEW = 40;
/** 끝까지 본 것으로 칠까: 거의 끝이거나, 엔딩이 시작됐고 그 뒤에 볼 것이 별로 없을 때 */
export function isDone(pos: number, secs: number, ed?: Span | null): boolean {
  if (!secs) return false;
  if (ed && pos >= ed[0] + 2 && ed[0] > secs * 0.6 && secs - ed[1] < PREVIEW) return true;
  return pos >= secs - Math.min(90, secs * 0.05);
}
/** 다시 열 때 시작할 곳. 조금 보다 만 것과 다 본 것은 처음부터 */
export function startAt(n: FileNote | undefined, secs: number): number {
  if (!n || n.done || n.pos < 15 || (secs && n.pos > secs - 10)) return 0;
  return Math.max(0, n.pos - 3); // 조금 앞에서부터가 이어 보기 편하다
}
/** 0~1 (타일 아래 막대) */
export const progressOf = (n: FileNote | undefined) => (!n ? 0 : n.done ? 1 : n.secs ? Math.min(1, n.pos / n.secs) : 0);

export interface Going {
  video: Video;
  /** 다 본 화의 다음 화 */
  next: boolean;
}
/** 이어 보기: 작품마다 하나. 가장 최근에 본 것부터 살펴서 보다 만 화, 다 봤으면 그다음 화. */
export function going(videos: Video[], notes: VideoNotes, most = 20): Going[] {
  const seen = videos
    .flatMap((v) => {
      const n = noteOf(notes, v);
      return n?.at ? [{ v, n }] : [];
    })
    .sort((a, b) => b.n.at - a.n.at);
  const shows = new Set<string>();
  const out: Going[] = [];
  for (const { v, n } of seen) {
    const e = episodeOf(v.path);
    const show = folderKey(v.path) + "|" + (e ? `${e.show}|${e.season}` : nameOf(v.path));
    if (shows.has(show)) continue;
    const next = n.done ? neighbour(videos, v, 1) : null;
    if (!n.done && n.pos >= 15) out.push({ video: v, next: false });
    else if (next?.sure && !noteOf(notes, next.item)?.done) out.push({ video: next.item, next: true });
    else continue; // 마지막 화까지 봤거나 잠깐 열어 본 것 → 그 전에 본 화를 살핀다
    shows.add(show);
    if (out.length >= most) break;
  }
  return out;
}

// ---------------------------------------------------------------- 목록
export const VIDEO_SORTS: { label: string; ways: [VideoSort, VideoSort]; text: [string, string] }[] = [
  { label: "이름", ways: ["name", "nameDown"], text: ["가 → 하", "하 → 가"] },
  { label: "파일 날짜", ways: ["new", "old"], text: ["최근 것부터", "오래된 것부터"] },
  { label: "길이", ways: ["long", "short"], text: ["긴 것부터", "짧은 것부터"] },
  { label: "종류", ways: ["kind", "kindDown"], text: ["A → Z", "Z → A"] },
];
const UP = ["이름", "종류"];
export function videoSort(now: VideoSort) {
  const s = VIDEO_SORTS.find((x) => x.ways.includes(now)) ?? VIDEO_SORTS[0];
  const i = s.ways[1] === now ? 1 : 0;
  return { label: s.label, arrow: UP.includes(s.label) === (i === 0) ? "↑" : "↓", text: s.text[i], flipped: s.ways[1 - i], flippedText: s.text[1 - i] };
}
export function sortVideos(list: Video[], by: VideoSort): Video[] {
  const f: Record<VideoSort, (a: Video, b: Video) => number> = {
    name: byName,
    nameDown: (a, b) => -byName(a, b),
    new: (a, b) => b.mtime - a.mtime || byName(a, b),
    old: (a, b) => a.mtime - b.mtime || byName(a, b),
    long: (a, b) => b.secs - a.secs || byName(a, b),
    short: (a, b) => (a.secs || 1e9) - (b.secs || 1e9) || byName(a, b),
    kind: (a, b) => byKind(a, b) || byName(a, b),
    kindDown: (a, b) => -byKind(a, b) || -byName(a, b),
  };
  return [...list].sort(f[by] ?? byName);
}

export function timeText(secs: number): string {
  const s = Math.max(0, Math.floor(secs));
  const [h, m, r] = [Math.floor(s / 3600), Math.floor(s / 60) % 60, s % 60];
  const two = (n: number) => String(n).padStart(2, "0");
  return h ? `${h}:${two(m)}:${two(r)}` : `${m}:${two(r)}`;
}
/** "1:23:45", "83:45", "125" → 초. 모르겠으면 null */
export function readTime(text: string): number | null {
  const p = text.trim().split(":");
  if (!text.trim() || p.length > 3 || p.some((x) => !/^\d+(\.\d+)?$/.test(x.trim()))) return null;
  return p.reduce((a, x) => a * 60 + Number(x), 0);
}

// ---------------------------------------------------------------- 막대 숨기기
export interface Rest {
  x: number;
  y: number;
  t: number;
}
/** 마우스를 정말 움직였나. 책상이 울려서 1~2픽셀 떨리거나, 다른 창 때문에 윈도우가 제자리 움직임을 알려 줘도 막대가 다시 나오지 않게
 *  0.4초 안에 px 만큼 움직여야 움직인 것으로 친다 (0.18.1). */
export function realMove(rest: Rest | null, now: Rest, px: number): { rest: Rest; real: boolean } {
  if (!rest) return { rest: now, real: false };
  if (Math.hypot(now.x - rest.x, now.y - rest.y) >= px) return { rest: now, real: true };
  return { rest: now.t - rest.t > 400 ? now : rest, real: false };
}

// ---------------------------------------------------------------- 오프닝 · 엔딩
/** 영상 안의 챕터 이름으로 */
export function songsFromChapters(info: VideoInfo): { op?: Span; ed?: Span } {
  const find = (r: RegExp, ok: (c: { from: number; to: number }) => boolean): Span | undefined => {
    const c = info.chapters.find((x) => r.test(x.title.trim()) && x.to - x.from >= 15 && x.to - x.from <= 300 && ok(x));
    return c && [c.from, c.to];
  };
  return {
    op: find(/^(op(ening)?\d*|intro|오프닝|オープニング)\b|^(오프닝|オープニング)|opening (theme|song)/i, (c) => c.from < info.secs * 0.5),
    ed: find(/^(ed\d*|ending|credits?|end credits|outro)\b|^(엔딩|エンディング)|ending (theme|song)/i, (c) => c.from > info.secs * 0.5),
  };
}
export interface Skip {
  kind: "op" | "ed";
  to: number;
  /** 건너뛰면 영상이 끝난다 → 다음 화로 가도 되는 것 */
  last: boolean;
  /** 엔딩 뒤에 남은 시간(초). 예고편이나 이야기가 더 있을 수 있다 */
  left: number;
}
/** 지금 보여 줄 건너뛰기. 엔딩이 나왔다고 영상이 끝난 것은 아니라서, 뒤에 남은 것이 있으면 거기서부터 이어서 보여 준다 (사용자 요청, 0.18.3) */
export function skipAt(t: number, secs: number, op?: Span | null, ed?: Span | null): Skip | null {
  const inside = (s: Span | null | undefined): s is Span => !!s && t >= s[0] - 0.3 && t < s[1] - 3;
  if (inside(op)) return { kind: "op", to: op[1], last: false, left: 0 };
  if (inside(ed)) return { kind: "ed", to: ed[1], last: !!secs && secs - ed[1] < NOTHING, left: secs ? Math.max(0, secs - ed[1]) : 0 };
  return null;
}
