// 0.18.1 파일 종류 (사용자 요청: 정렬에 파일 종류도). 확장자가 기본이고, 영상은 안에 든 그림의 코덱까지 — mkv 라도 H.264 인지 H.265 인지에 따라 재생하는 방법이 다르다.
import { compare } from "./compare";
import type { Section } from "./grid";
import { extOf } from "./media";

const CODEC: Record<string, string> = { h264: "H.264", hevc: "H.265", av1: "AV1", vp9: "VP9", vp8: "VP8", mpeg4: "MPEG-4", mpeg2video: "MPEG-2", mpeg1video: "MPEG-1", msmpeg4v3: "DivX 3", wmv3: "WMV", vc1: "VC-1", mjpeg: "MJPEG", prores: "ProRes", aac: "AAC", ac3: "AC3", eac3: "E-AC3", dts: "DTS", truehd: "TrueHD", flac: "FLAC", opus: "Opus", mp3: "MP3", vorbis: "Vorbis" };
export const codecText = (c: string) => CODEC[c] ?? c.toUpperCase();

const SAME: Record<string, string> = { jpeg: "jpg", jfif: "jpg", jpe: "jpg", tiff: "tif", heif: "heic", hif: "heic", mpeg: "mpg", m2ts: "ts", mts: "ts" };
/** "JPG", "MKV" */
export const extText = (path: string) => {
  const e = extOf(path);
  return (SAME[e] ?? e).toUpperCase();
};
/** "MKV · H.265", 코덱을 모르면 "MKV" */
export const kindOf = (f: { path: string; codec?: string }) => [extText(f.path), f.codec && codecText(f.codec)].filter(Boolean).join(" · ");
export const byKind = (a: { path: string; codec?: string }, b: { path: string; codec?: string }) => compare(kindOf(a), kindOf(b));

const MIXED = "여러 종류";
/** 폴더 하나의 종류: 모두 같으면 그것, 확장자나 코덱만 같으면 같은 것만, 아니면 "여러 종류" */
export function folderKind(list: { path: string; codec?: string }[]): string {
  const one = (f: (x: { path: string; codec?: string }) => string) => (list.every((x) => f(x) === f(list[0])) ? f(list[0]) : "");
  const known = list.filter((x) => x.codec);
  // 아직 다 읽지 못한 폴더는 읽은 것만 보고
  const codec = known.length && known.every((x) => x.codec === known[0].codec) ? codecText(known[0].codec!) : "";
  const ext = one((x) => extText(x.path));
  return known.length && !codec ? MIXED : [ext, codec].filter(Boolean).join(" · ") || MIXED;
}
/** 차례. "여러 종류"는 이름과 상관없이 맨 끝 (거꾸로면 맨 앞) */
export const kindOrder = (a: string, b: string) => Number(a === MIXED) - Number(b === MIXED) || compare(a, b);

/** 종류로 정렬했을 때 종류마다 제목을 붙인다. list 는 이미 종류 순서 */
export function kindSections<T extends { path: string; codec?: string }>(list: T[]): Section<T>[];
export function kindSections<T>(list: T[], kind: (f: T) => string): Section<T>[];
export function kindSections<T>(list: T[], kind: (f: T) => string = (f) => kindOf(f as { path: string; codec?: string })): Section<T>[] {
  const out: Section<T>[] = [];
  for (const f of list) {
    const k = kind(f);
    const last = out[out.length - 1];
    if (last?.key === k) last.items.push(f);
    else out.push({ key: k, title: k || "알 수 없음", items: [f] });
  }
  for (const s of out) s.hint = `${s.items.length.toLocaleString()}개`;
  return out;
}

const ABOUT: Record<string, string> = {
  h264: "H.264: 가장 흔한 형식이에요. 그대로 재생돼요.",
  hevc: "H.265 (HEVC): 용량은 작고 화질은 좋은 요즘 형식이에요. 윈도우에 'HEVC 비디오 확장'이 없으면 바꿔 가며 재생해요.",
  av1: "AV1: 용량이 가장 작은 최신 형식이에요.",
  mpeg4: "MPEG-4 (Xvid·DivX): 옛날 형식이에요. 바꿔 가며 재생해요.",
};
export const codecAbout = (codec: string) => ABOUT[codec] ?? codecText(codec);
