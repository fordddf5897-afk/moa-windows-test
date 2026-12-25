// 0.17.0: 갤러리와 음악(0.18.0 영상도)이 같이 쓰는 것 — 목록 받아 두기, 파일 이름, 찾기.
import { useSyncExternalStore } from "react";
import { errorText, type Api } from "./api";
import { toChosung, toKeys } from "./search";
import type { MediaKind, MediaList, Photo, Song, Video } from "./types";

export const nameOf = (path: string) => path.slice(Math.max(path.lastIndexOf("\\"), path.lastIndexOf("/")) + 1);
export const folderOf = (path: string) => path.slice(0, Math.max(0, Math.max(path.lastIndexOf("\\"), path.lastIndexOf("/"))));
export const extOf = (path: string) => {
  const n = nameOf(path);
  const i = n.lastIndexOf(".");
  return i > 0 ? n.slice(i + 1).toLowerCase() : "";
};
export const stemOf = (path: string) => {
  const n = nameOf(path);
  const i = n.lastIndexOf(".");
  return i > 0 ? n.slice(0, i) : n;
};
/** "D:\사진" 안의 "D:\사진\2024\제주" → "사진\2024\제주" (고른 폴더 이름부터) */
export function shortFolder(folder: string, roots: string[]): string {
  const low = folder.toLowerCase();
  const root = roots.find((r) => low === r.toLowerCase() || low.startsWith(r.toLowerCase().replace(/\\$/, "") + "\\"));
  if (!root) return folder;
  return (nameOf(root) || root.replace(/\\$/, "")) + folder.slice(root.replace(/\\$/, "").length);
}

/** 찾는 말: 띄어 쓴 단어가 모두 들어 있으면 맞다. 초성(ㅂㅎㄴ)과 영어 자판으로 친 한글도 된다. */
export function matcher(query: string): (text: string) => boolean {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return () => true;
  const tests = words.map((w) => {
    const cho = [...w].every((c) => c >= "ㄱ" && c <= "ㅎ");
    // 영어로 친 한글: "qkagksmf" → 밤하늘. 짧은 영어 단어가 엉뚱하게 맞지 않게 네 글자부터
    const keys = /^[a-z]{4,}$/.test(w) ? w : "";
    return (t: string) => t.includes(w) || (cho && toChosung(t).replace(/\s/g, "").includes(w)) || (!!keys && /[가-힣]/.test(t) && toKeys(t).replace(/\s/g, "").includes(keys));
  });
  return (text) => {
    const t = text.toLowerCase();
    return tests.every((f) => f(t));
  };
}

export interface ShelfState<T> {
  items: T[] | null;
  missing: string[];
  capped: boolean;
  /** "" = 쉬는 중 · walk = 폴더를 훑는 중 · read = 새 파일의 날짜·제목을 읽는 중 */
  busy: "" | "walk" | "read";
  done: number;
  total: number;
  /** 0.18.0 훑는 중: 지금까지 찾은 수와 보고 있는 폴더 */
  found: number;
  at: string;
  /** 보지 않고 지나간 숨김·프로그램·게임 폴더 수 */
  leftOut: number;
  error: string | null;
}

/** 훑는 동안 이만큼마다 화면에 더한다. 목록이 길수록 뜸하게 (ms) */
const SHOW_EVERY = 700;

/** 목록 하나. 화면이 사라져도 여기 남아서, 다시 열면 바로 보인다. */
export class Shelf<T extends { path: string }> {
  private now: ShelfState<T> = { items: null, missing: [], capped: false, busy: "", done: 0, total: 0, found: 0, at: "", leftOut: 0, error: null };
  private subs = new Set<() => void>();
  private again = false;
  private at = 0;
  private listening = false;
  /** 훑으면서 찾은 것 (아직 화면에 안 더한 것) */
  private fresh: T[] = [];
  private shownAt = 0;

  constructor(readonly kind: MediaKind) {}
  get = () => this.now;
  subscribe = (cb: () => void) => {
    this.subs.add(cb);
    return () => void this.subs.delete(cb);
  };
  private set(patch: Partial<ShelfState<T>>) {
    this.now = { ...this.now, ...patch };
    this.subs.forEach((s) => s());
  }

  /** 폴더를 다시 훑는다. 방금(10초 안) 훑었으면 force 일 때만. */
  async load(api: Api, force = false): Promise<void> {
    if (this.now.busy) {
      this.again ||= force; // 훑는 동안 폴더가 바뀌었다 → 끝나면 한 번 더
      return;
    }
    if (!force && this.now.items && Date.now() - this.at < 10_000) return;
    if (!this.listening) {
      this.listening = true;
      void api.onMediaProgress((p) => {
        if (p.kind === this.kind && this.now.busy === "read") this.set({ done: p.done, total: p.total });
      });
      void api.onMediaFound<T>((f) => f.kind === this.kind && this.now.busy === "walk" && this.more(f.items, f.found, f.at));
    }
    this.fresh = [];
    this.set({ busy: "walk", error: null, found: 0, at: "" });
    try {
      // 전에 본 것부터 바로. 큰 드라이브는 다시 훑는 데 몇 분이 걸릴 수 있다
      if (!this.now.items) {
        const old = await api.mediaKnown<T>(this.kind);
        if (old.length) this.set({ items: old });
      }
      let r = await api.mediaList<T>(this.kind, false);
      if (!r.stopped) this.put(r);
      if (r.todo && !r.stopped) {
        this.set({ busy: "read", done: 0, total: r.todo });
        r = await api.mediaList<T>(this.kind, true);
        if (!r.stopped) this.put(r);
      }
    } catch (e) {
      this.set({ error: errorText(e) });
    }
    this.at = Date.now();
    this.set({ busy: "" });
    if (this.again) {
      this.again = false;
      await this.load(api, true);
    }
  }
  private put(r: MediaList<T>) {
    this.fresh = [];
    this.set({ items: r.items, missing: r.missing, capped: r.capped, leftOut: r.leftOut ?? 0 });
  }
  private more(items: T[], found: number, at: string) {
    this.fresh.push(...items);
    const wait = Math.max(SHOW_EVERY, (this.now.items?.length ?? 0) / 40);
    if (Date.now() - this.shownAt < wait || !this.fresh.length) return this.set({ found, at });
    this.shownAt = Date.now();
    const have = new Set(this.now.items?.map((x) => x.path));
    const add = this.fresh.filter((x) => !have.has(x.path));
    this.fresh = [];
    this.set({ found, at, ...(add.length && { items: [...(this.now.items ?? []), ...add] }) });
  }
  /** 보관함으로 옮긴 것을 목록에서 뺀다. */
  drop(paths: string[]) {
    const gone = new Set(paths);
    if (this.now.items) this.set({ items: this.now.items.filter((x) => !gone.has(x.path)) });
  }
}
export const photoShelf = new Shelf<Photo>("photos");
export const songShelf = new Shelf<Song>("music");
export const videoShelf = new Shelf<Video>("videos");

export function useShelf<T extends { path: string }>(s: Shelf<T>): ShelfState<T> {
  return useSyncExternalStore(s.subscribe, s.get);
}
