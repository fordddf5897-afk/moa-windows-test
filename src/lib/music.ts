// 0.17.0 음악: 곡 이름, 앨범·가수·폴더로 묶기, 재생 순서. 화면과 소리 없이 시험한다.
import { compare } from "./compare";
import { extText } from "./kind";
import { extOf, folderOf, nameOf, shortFolder, stemOf } from "./media";
import type { MusicViewKind, Song } from "./types";

/** 모아가 바로 재생할 수 있는 형식. wma·ape·aiff 는 웹 화면이 재생하지 못해서 다른 프로그램으로 연다. */
const PLAYS = new Set(["mp3", "m4a", "aac", "flac", "wav", "ogg", "opus"]);
export const canPlay = (s: Song) => PLAYS.has(extOf(s.path)) && !s.cloud;

export const titleOf = (s: Song) => s.title || stemOf(s.path);
export const artistOf = (s: Song) => s.artist || s.albumArtist;
export function lengthText(secs: number): string {
  const t = Math.max(0, Math.floor(secs));
  const h = Math.floor(t / 3600);
  const m = Math.floor((t % 3600) / 60);
  return (h ? `${h}:${String(m).padStart(2, "0")}` : String(m)) + ":" + String(t % 60).padStart(2, "0");
}
export function longText(secs: number): string {
  const m = Math.round(secs / 60);
  return m < 60 ? `${m}분` : `${Math.floor(m / 60)}시간${m % 60 ? ` ${m % 60}분` : ""}`;
}
export const searchText = (s: Song) => [titleOf(s), s.artist, s.album, s.albumArtist, nameOf(s.path)].join(" ");

export type SongSort = "title" | "artist" | "album" | "kind" | "secs" | "mtime";
/** 앨범 안 순서: 디스크 → 번호 → 제목. 번호가 없는 곡은 뒤로. */
export const inAlbum = (a: Song, b: Song) => (a.disc || 1) - (b.disc || 1) || (a.track || 9999) - (b.track || 9999) || compare(titleOf(a), titleOf(b)) || compare(a.path, b.path);
export function sortSongs(list: Song[], by: SongSort, desc: boolean): Song[] {
  // 비어 있는 것은 어느 방향이든 맨 뒤
  const text = (f: (s: Song) => string) => (a: Song, b: Song) => (!f(a) || !f(b) ? Number(!f(a)) - Number(!f(b)) : compare(f(a), f(b)) * (desc ? -1 : 1));
  const num = (f: (s: Song) => number) => (a: Song, b: Song) => (f(a) - f(b)) * (desc ? -1 : 1);
  const album = text((s) => s.album);
  const f = {
    title: text(titleOf),
    artist: (a: Song, b: Song) => text(artistOf)(a, b) || compare(a.album, b.album) || inAlbum(a, b),
    album: (a: Song, b: Song) => album(a, b) || inAlbum(a, b),
    kind: (a: Song, b: Song) => text((s) => extText(s.path))(a, b) || compare(artistOf(a), artistOf(b)) || inAlbum(a, b),
    secs: num((s) => s.secs),
    mtime: num((s) => s.mtime),
  }[by];
  return [...list].sort((a, b) => f(a, b) || compare(titleOf(a), titleOf(b)) || compare(a.path, b.path));
}

export interface SongGroup {
  key: string;
  name: string;
  sub: string;
  songs: Song[];
}
/** 앨범·가수·폴더로 묶는다. 이름이 없는 묶음은 맨 뒤. */
export function groupSongs(list: Song[], by: Exclude<MusicViewKind, "songs">, roots: string[]): SongGroup[] {
  const m = new Map<string, Song[]>();
  for (const s of list) {
    const folder = folderOf(s.path);
    const k =
      by === "folders"
        ? folder.toLowerCase()
        : by === "artists"
          ? artistOf(s).toLowerCase()
          : // 같은 이름의 앨범이 여럿일 수 있다("베스트") → 앨범 가수로, 그것도 없으면 폴더로 가른다
            s.album
            ? `${s.album}|${s.albumArtist || folder}`.toLowerCase()
            : "";
    const g = m.get(k);
    if (g) g.push(s);
    else m.set(k, [s]);
  }
  const out = [...m].map(([key, songs]) => {
    songs.sort(by === "artists" ? (a, b) => compare(a.album, b.album) || inAlbum(a, b) : inAlbum);
    const first = songs[0];
    const secs = songs.reduce((a, s) => a + s.secs, 0);
    const count = `${songs.length.toLocaleString()}곡`;
    if (by === "folders") return { key, name: shortFolder(folderOf(first.path), roots), sub: `${count} · ${longText(secs)}`, songs };
    if (by === "artists") {
      const albums = new Set(songs.map((s) => s.album).filter(Boolean)).size;
      return { key, name: artistOf(first) || "가수 이름이 없는 곡", sub: [albums ? `앨범 ${albums}개` : "", count, longText(secs)].filter(Boolean).join(" · "), songs };
    }
    const artists = new Set(songs.map((s) => s.artist).filter(Boolean));
    const who = key ? first.albumArtist || (artists.size > 1 ? "여러 가수" : first.artist) : "";
    return { key, name: key ? first.album : "앨범 이름이 없는 곡", sub: [who, count].filter(Boolean).join(" · "), songs };
  });
  return out.sort((a, b) => Number(!a.key) - Number(!b.key) || compare(a.name, b.name) || compare(a.key, b.key));
}

// ---------------------------------------------------------------- 재생 순서

export type Repeat = "off" | "all" | "one";
export interface Entry {
  /** 같은 곡을 두 번 넣어도 줄마다 다르게 */
  id: number;
  song: Song;
}
export interface Queue {
  /** 재생할 순서 그대로 */
  list: Entry[];
  at: number;
  /** 셔플을 켜기 전 순서 (끄면 돌아간다). 꺼져 있으면 null */
  before: number[] | null;
}
export const EMPTY: Queue = { list: [], at: -1, before: null };
let nextId = 1;
const entries = (songs: Song[]): Entry[] => songs.map((song) => ({ id: nextId++, song }));

function mix<T>(a: T[], random: () => number): T[] {
  const out = [...a];
  for (let i = out.length - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1));
    [out[i], out[j]] = [out[j], out[i]];
  }
  return out;
}

/** 이 곡들을 재생한다. at = 처음 들을 곡 (셔플이고 -1 이면 아무거나) */
export function startQueue(songs: Song[], at: number, shuffle: boolean, random = Math.random): Queue {
  if (!songs.length) return EMPTY;
  const list = entries(songs);
  if (!shuffle) return { list, at: Math.max(0, at), before: null };
  const first = at >= 0 ? list[at] : list[Math.floor(random() * list.length)];
  return { list: [first, ...mix(list.filter((e) => e !== first), random)], at: 0, before: list.map((e) => e.id) };
}

export function setShuffle(q: Queue, on: boolean, random = Math.random): Queue {
  if (on === !!q.before || !q.list.length) return q;
  const cur = q.list[q.at];
  if (on) return { list: [cur, ...mix(q.list.filter((e) => e !== cur), random)], at: 0, before: q.list.map((e) => e.id) };
  const order = new Map(q.before!.map((id, i) => [id, i]));
  // 셔플하는 동안 넣은 곡은 뒤에
  const list = [...q.list].sort((a, b) => (order.get(a.id) ?? Infinity) - (order.get(b.id) ?? Infinity) || q.list.indexOf(a) - q.list.indexOf(b));
  return { list, at: list.indexOf(cur), before: null };
}

/** 다음 곡. auto = 곡이 끝나서 넘어가는 것 (한 곡 반복이면 그대로). null = 더 없음 */
export function nextAt(q: Queue, repeat: Repeat, auto: boolean): number | null {
  if (!q.list.length) return null;
  if (auto && repeat === "one") return q.at;
  if (q.at + 1 < q.list.length) return q.at + 1;
  return repeat === "off" && auto ? null : 0;
}
export const prevAt = (q: Queue) => (q.at > 0 ? q.at - 1 : q.list.length - 1);

/** 지금 곡 바로 뒤에, 또는 맨 끝에 넣는다. */
export function addSongs(q: Queue, songs: Song[], where: "next" | "end"): Queue {
  const more = entries(songs);
  const i = where === "next" ? q.at + 1 : q.list.length;
  return { list: [...q.list.slice(0, i), ...more, ...q.list.slice(i)], at: Math.max(0, q.at), before: q.before && [...q.before, ...more.map((e) => e.id)] };
}

/** 목록에서만 뺀다 (파일은 그대로). 지금 곡을 빼면 그 자리에 온 곡이 지금 곡이 된다. */
export function removeEntries(q: Queue, ids: Set<number>): Queue {
  const list = q.list.filter((e) => !ids.has(e.id));
  if (!list.length) return EMPTY;
  const at = q.list.slice(0, q.at).filter((e) => !ids.has(e.id)).length;
  return { list, at: Math.min(at, list.length - 1), before: q.before && q.before.filter((id) => !ids.has(id)) };
}
