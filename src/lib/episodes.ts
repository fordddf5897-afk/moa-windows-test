// 0.18.0 영상: 파일 이름으로 몇 화인지 알아보고, 다음 화와 맞는 자막을 찾는다. 화면 없이 시험한다.
import { compare } from "./compare";
import { extOf, folderOf, nameOf, stemOf } from "./media";
import { langName } from "./subtitles";

export interface Episode {
  /** 작품 이름만 (글자와 숫자, 소문자) — 같은 작품인지 견줄 때 쓴다 */
  show: string;
  season: number;
  ep: number;
  /** 한 화를 나눈 것: ＃171-3 → 3. 나누지 않았으면 0 */
  part: number;
}

/** 화질·코덱처럼 화 번호로 잘못 읽기 쉬운 말 */
const NOISE = /\b(?:\d{3,4}[pi]|\d{3,4}\s?x\s?\d{3,4}|[xh]\s?26[456]|hevc|avc|av1|xvid|divx|1[02]\s?bits?|8\s?bits?|blu-?ray|bd-?rip|web-?dl|web-?rip|web|hdtv|dvd-?rip|remux|uhd|hdr\d*|sdr|4k|aac\d*|flac|ac-?3|dts(?:-hd)?|ddp?\s?[257]\s?[01]|[257]\s?1\s?ch|[257]ch|dual|audio|multi|subs?|complete|end|fin|v\d|(?:23|24|25|29|30|50|59|60)\s?fps)\b/gi;
const plain = (s: string) => s.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");

export function episodeOf(path: string): Episode | null {
  // 전각 글자(＃１７１－３ ［…］)는 보통 글자로
  let s = stemOf(path)
    .normalize("NFC")
    .replace(/[\uff01-\uff5e]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0xfee0))
    .replace(/[_.]/g, " ");
  // [자막 만든 곳] [1080p] [A1B2C3D4] 는 뺀다. [03] 처럼 숫자만 든 것은 화 번호라서 남긴다
  s = s.replace(/[[(【（{]([^\])】）}]*)[\])】）}]/g, (_, x: string) => (/^\s*(?:제\s*)?\d{1,3}(?:v\d)?\s*(?:화|회|話)?\s*(?:end)?\s*$/i.test(x) ? ` - ${x} ` : /시즌|season|^s\d/i.test(x) ? ` ${x} ` : " "));
  s = s.replace(/(\d)v\d\b/gi, "$1").replace(NOISE, " ").replace(/\s+/g, " ").trim();
  let season = 1;
  const make = (show: string, ep: string, part = 0): Episode => {
    const n = /시즌\s*(\d{1,2})|season\s*(\d{1,2})|\bs(\d{1,2})\b|(\d)\s*기(?=\s|$)|(\d)(?:st|nd|rd|th) season/i.exec(show);
    if (n) season = Number(n.slice(1).find(Boolean));
    return { show: plain(n ? show.replace(n[0], " ") : show), season, ep: Number(ep), part };
  };
  let m = /\bs(\d{1,2})\s*[-. ]?\s*e(\d{1,4})/i.exec(s) ?? /(?:^|\s)(\d{1,2})x(\d{2,3})(?=\s|$)/.exec(s);
  if (m) {
    season = Number(m[1]);
    return { show: plain(s.slice(0, m.index)), season, ep: Number(m[2]), part: 0 };
  }
  // 한 화를 여럿으로 나눈 것: "#171-3 제목", "171-3 제목", "작품 171-3". "작품 2-3" 은 2기 3화일 수 있어서 두 자리 앞 번호부터만
  m = /(?:^|\s)(?:#\s*(\d{1,4})|(\d{2,4}))\s?-\s?([1-9])(?![\d-])(?=\D|$)/.exec(s) ?? /^(\d{1,4})-([1-9])(?=\s|$)/.exec(s);
  if (m && !/^(?:19|20)\d\d$/.test(m[2] ?? "")) {
    const [ep, part] = m.length > 3 ? [m[1] ?? m[2], m[3]] : [m[1], m[2]];
    return make(s.slice(0, m.index), ep, Number(part));
  }
  m = /(?:제\s*)?(\d{1,4})\s*(?:화|회|편|부|강|話|集)/.exec(s) ?? /(?:^|[^a-z])(?:episode|ep|e|#)\s*(\d{1,4})(?!\d)/i.exec(s);
  if (m) return make(s.slice(0, m.index), m[1]);
  // "작품 - 03", "작품 03", "작품03" — 뒤에서부터. 연도는 화 번호가 아니다
  const all = [...s.matchAll(/(^|\s-\s*|\s|[^\d\s])(\d{1,4})(?=\s|$|-)/g)].filter((x) => !/^(?:19|20)\d\d$/.test(x[2]));
  const dash = all.find((x) => x[1].includes("-"));
  const last = dash ?? all[all.length - 1];
  return last ? make(s.slice(0, last.index + (/\s|-|^$/.test(last[1]) ? 0 : 1)), last[2]) : null;
}

export const byName = <T extends { path: string }>(a: T, b: T) => compare(nameOf(a.path), nameOf(b.path)) || compare(a.path, b.path);
const same = (a: Episode, b: Episode) => a.show === b.show && a.season === b.season;
/** 앞뒤 차례: 화 → 그 안에서 나눈 번호 */
const order = (a: Episode, b: Episode) => a.ep - b.ep || a.part - b.part;

/** 앞·뒤 화. sure = 같은 작품의 이어지는 화라고 이름으로 알 수 있을 때 (자동으로 이어서 재생해도 되는 것) */
export function neighbour<T extends { path: string }>(list: T[], now: T, dir: 1 | -1): { item: T; sure: boolean } | null {
  const near = list.filter((x) => folderOf(x.path) === folderOf(now.path)).sort(byName);
  const me = episodeOf(now.path);
  if (me) {
    const more = near
      .map((item) => ({ item, e: episodeOf(item.path) }))
      .filter((x) => x.e && x.item.path !== now.path && same(x.e, me) && order(x.e, me) * dir > 0)
      .sort((a, b) => order(a.e!, b.e!) * dir);
    if (more.length) return { item: more[0].item, sure: true };
  }
  const i = near.findIndex((x) => x.path === now.path) + dir;
  return near[i] ? { item: near[i], sure: false } : null;
}
const MOST = 5;
/** 소리를 비교할 다른 화 (가까운 화부터 다섯까지 — 엔딩 노래가 바뀌는 곳에서는 바로 옆 화와 다를 수 있다). 나눈 화는 같은 번호끼리 먼저 — 오프닝은 늘 -1 에, 엔딩은 늘 -3 에 있을 수 있다 */
export function siblings<T extends { path: string }>(list: T[], now: T): T[] {
  const me = episodeOf(now.path);
  if (!me) return [];
  const near = list
    .filter((x) => x.path !== now.path && folderOf(x.path) === folderOf(now.path))
    .map((item) => ({ item, e: episodeOf(item.path) }))
    .filter((x) => x.e && same(x.e, me) && order(x.e, me) !== 0)
    .sort((a, b) => Math.abs(a.e!.ep - me.ep) - Math.abs(b.e!.ep - me.ep) || order(b.e!, a.e!));
  const alike = near.filter((x) => x.e!.part === me.part && x.e!.ep !== me.ep);
  if (!me.part) return alike.slice(0, MOST).map((x) => x.item);
  // 나눈 화: 같은 번호 셋, 다른 번호 하나, 나머지는 다시 같은 번호
  const other = near.filter((x) => x.e!.part !== me.part);
  return [...new Set([...alike.slice(0, 3), ...other.slice(0, 1), ...alike, ...other])].slice(0, MOST).map((x) => x.item);
}

export interface SubFile {
  path: string;
  /** "한국어", 모르면 "" */
  lang: string;
  /** 0 = 이름이 같다 · 1 = 이름 뒤에 말이 붙었다(.ko) · 2 = 같은 화 · 9 = 그냥 옆에 있는 자막 */
  rank: number;
}
const BEST = ["ass", "ssa", "smi", "srt", "vtt"];
const langOf = (tail: string) => {
  const t = tail.replace(/^[\s._[(-]+/, "").replace(/[\])]/g, "");
  const n = langName(t);
  return /^[가-힣]+어$/.test(n) ? n : "";
};
/** 이 영상에 맞는 자막부터 늘어놓는다. */
export function matchSubtitles(video: string, files: string[], videos: string[]): SubFile[] {
  const stem = stemOf(video).normalize("NFC").toLowerCase();
  const me = episodeOf(video);
  const eps = files.map((f) => episodeOf(f));
  const near = videos.filter((v) => folderOf(v) === folderOf(video));
  const alone = near.length <= 1;
  // 이름이 달라도 같은 화이면: 작품 이름이 같거나, 그 번호의 자막과 영상이 하나씩뿐일 때
  const fits = (e: Episode | null) => !!me && !!e && e.ep === me.ep && e.part === me.part && (e.season === me.season || !e.show);
  const named = eps.some((e) => fits(e) && same(e!, me!));
  const only = !named && eps.filter(fits).length === 1 && near.filter((v) => fits(episodeOf(v))).length <= 1;
  return files
    .map((path, k): SubFile => {
      const s = stemOf(path).normalize("NFC").toLowerCase();
      if (s === stem) return { path, lang: "", rank: 0 };
      if (s.startsWith(stem) && /^[\s._[(-]/.test(s.slice(stem.length))) return { path, lang: langOf(s.slice(stem.length)), rank: 1 };
      const e = eps[k];
      if (fits(e) && (named ? same(e!, me!) : only)) return { path, lang: "", rank: 2 };
      return { path, lang: "", rank: alone && files.length === 1 ? 2 : 9 };
    })
    .sort((a, b) => a.rank - b.rank || Number(b.lang === "한국어") - Number(a.lang === "한국어") || BEST.indexOf(extOf(a.path)) - BEST.indexOf(extOf(b.path)) || compare(a.path, b.path));
}
