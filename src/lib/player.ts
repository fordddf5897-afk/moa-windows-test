// 0.17.0 음악 재생기. 화면이 아니라 여기 있어서, 다른 탭에 가거나 모아 창을 숨겨도 계속 나온다.
// 버튼·키·윈도우 미디어 키가 모두 아래의 같은 함수를 부른다 (나중에 AI 비서도 이 함수들을 부르면 된다).
import { useSyncExternalStore } from "react";
import type { Api } from "./api";
import { matcher } from "./media";
import { addSongs, artistOf, canPlay, EMPTY, nextAt, prevAt, removeEntries, searchText, setShuffle, startQueue, titleOf, type Queue, type Repeat } from "./music";
import type { Song } from "./types";

export interface PlayerState {
  q: Queue;
  playing: boolean;
  shuffle: boolean;
  repeat: Repeat;
  /** 0~1 */
  volume: number;
  muted: boolean;
}
export interface PlayerTime {
  at: number;
  secs: number;
}

const SAVE = "moa.player";
function saved(): Pick<PlayerState, "shuffle" | "repeat" | "volume"> {
  const first = { shuffle: false, repeat: "off" as Repeat, volume: 0.8 };
  try {
    const v = JSON.parse(localStorage.getItem(SAVE) ?? "{}") as Partial<typeof first>;
    return {
      shuffle: v.shuffle === true,
      repeat: v.repeat === "all" || v.repeat === "one" ? v.repeat : "off",
      volume: typeof v.volume === "number" && v.volume >= 0 && v.volume <= 1 ? v.volume : first.volume,
    };
  } catch {
    return first;
  }
}

/** 이만큼 잇달아 재생하지 못하면 그만둔다 (빠진 드라이브 등) */
const GIVE_UP = 5;

export class Player {
  private now: PlayerState = { q: EMPTY, playing: false, muted: false, ...saved() };
  private time: PlayerTime = { at: 0, secs: 0 };
  private subs = new Set<() => void>();
  private timeSubs = new Set<() => void>();
  private audio: HTMLAudioElement | null = null;
  private api: Api | null = null;
  private tell: (msg: string) => void = () => {};
  private failed = 0;

  get = () => this.now;
  getTime = () => this.time;
  subscribe = (cb: () => void) => {
    this.subs.add(cb);
    return () => void this.subs.delete(cb);
  };
  subscribeTime = (cb: () => void) => {
    this.timeSubs.add(cb);
    return () => void this.timeSubs.delete(cb);
  };
  get song(): Song | null {
    return this.now.q.list[this.now.q.at]?.song ?? null;
  }

  private set(patch: Partial<PlayerState>) {
    this.now = { ...this.now, ...patch };
    this.subs.forEach((s) => s());
  }
  private setTime(at: number, secs: number) {
    this.time = { at, secs };
    this.timeSubs.forEach((s) => s());
  }
  private keep() {
    const { shuffle, repeat, volume } = this.now;
    try {
      localStorage.setItem(SAVE, JSON.stringify({ shuffle, repeat, volume }));
    } catch {
      /* 기억하지 못해도 재생에는 상관없다 */
    }
  }

  /** 모아가 켜질 때 한 번 */
  attach(api: Api, tell: (msg: string) => void) {
    this.api = api;
    this.tell = tell;
    if (this.audio) return;
    const a = new Audio();
    this.audio = a;
    a.preload = "auto";
    this.loud();
    const mine = () => !!a.getAttribute("src");
    a.addEventListener("timeupdate", () => mine() && this.setTime(a.currentTime, this.length()));
    a.addEventListener("durationchange", () => mine() && this.setTime(a.currentTime, this.length()));
    a.addEventListener("playing", () => {
      this.failed = 0;
      this.set({ playing: true });
    });
    a.addEventListener("pause", () => !a.ended && this.set({ playing: false }));
    a.addEventListener("ended", () => this.go(nextAt(this.now.q, this.now.repeat, true)));
    a.addEventListener("error", () => mine() && this.fail());
    this.keys();
  }
  private length() {
    const d = this.audio?.duration ?? 0;
    return Number.isFinite(d) && d > 0 ? d : (this.song?.secs ?? 0);
  }
  private loud() {
    if (!this.audio) return;
    // 귀에는 작은 소리의 차이가 더 크게 들린다 → 제곱해서 고르게
    this.audio.volume = this.now.volume ** 2;
    this.audio.muted = this.now.muted;
  }

  private fail() {
    const s = this.song;
    if (!s) return;
    this.failed++;
    const next = nextAt(this.now.q, this.now.repeat === "one" ? "off" : this.now.repeat, true);
    if (this.failed >= Math.min(GIVE_UP, this.now.q.list.length) || next === null) {
      this.failed = 0;
      this.set({ playing: false });
      this.tell(`'${titleOf(s)}'을(를) 재생하지 못했어요. 파일이 없어졌거나 모아가 읽지 못하는 형식이에요.`);
      return;
    }
    this.tell(`'${titleOf(s)}'은(는) 재생하지 못해서 다음 곡으로 넘어갔어요.`);
    this.go(next);
  }

  /** 목록의 이 줄을 처음부터 재생한다. null = 끝났다 */
  private go(at: number | null) {
    const a = this.audio;
    if (!a || !this.api) return;
    if (at === null) {
      a.currentTime = 0;
      this.set({ playing: false });
      this.setTime(0, this.length());
      return;
    }
    this.set({ q: { ...this.now.q, at } });
    const s = this.song;
    if (!s) return this.close();
    this.setTime(0, s.secs);
    a.src = this.api.mediaUrl(s.path, { v: s.mtime });
    this.label(s);
    this.resume();
  }
  private resume() {
    this.set({ playing: true });
    // 넘기는 사이에 멈춘 것(AbortError)은 실패가 아니다. 진짜 실패는 error 로 온다
    this.audio?.play().catch((e: DOMException) => e.name === "NotAllowedError" && this.set({ playing: false }));
  }

  // ---------- 여기부터가 버튼이 부르는 것 ----------
  /** 이 곡들을 재생한다. first = 처음 들을 곡 (없으면 첫 곡, 셔플이면 아무거나) */
  play(songs: Song[], first?: Song, shuffle = this.now.shuffle): boolean {
    const list = songs.filter(canPlay);
    if (!list.length) return false;
    if (shuffle !== this.now.shuffle) {
      this.set({ shuffle });
      this.keep();
    }
    this.failed = 0;
    this.set({ q: startQueue(list, first ? list.indexOf(first) : shuffle ? -1 : 0, shuffle) });
    this.go(this.now.q.at);
    return true;
  }
  /** 제목·가수·앨범에 이 말이 든 곡을 재생한다. 몇 곡인지 돌려준다. */
  playText(all: Song[], text: string): number {
    const fits = matcher(text);
    const found = all.filter((s) => canPlay(s) && fits(searchText(s)));
    return this.play(found) ? found.length : 0;
  }
  toggle() {
    if (!this.song) return;
    if (this.now.playing) this.audio?.pause();
    else this.resume();
  }
  next() {
    const at = nextAt(this.now.q, this.now.repeat, false);
    if (at !== null) this.go(at);
  }
  /** 3초 넘게 들었으면 처음으로, 아니면 앞 곡으로 */
  prev() {
    if (this.time.at > 3) this.seek(0);
    else if (this.now.q.list.length) this.go(prevAt(this.now.q));
  }
  jump(id: number) {
    const at = this.now.q.list.findIndex((e) => e.id === id);
    if (at >= 0) this.go(at);
  }
  seek(secs: number) {
    if (!this.audio || !this.song) return;
    this.audio.currentTime = Math.max(0, Math.min(secs, this.length() || secs));
    this.setTime(this.audio.currentTime, this.length());
  }
  setVolume(volume: number) {
    this.set({ volume: Math.max(0, Math.min(1, volume)), muted: false });
    this.loud();
    this.keep();
  }
  toggleMute() {
    this.set({ muted: !this.now.muted });
    this.loud();
  }
  toggleShuffle() {
    const shuffle = !this.now.shuffle;
    this.set({ shuffle, q: setShuffle(this.now.q, shuffle) });
    this.keep();
  }
  nextRepeat() {
    this.set({ repeat: ({ off: "all", all: "one", one: "off" } as const)[this.now.repeat] });
    this.keep();
  }
  /** 다음에 재생 · 목록 끝에 추가. 재생 중인 것이 없으면 바로 재생한다. 넣은 곡 수를 돌려준다. */
  add(songs: Song[], where: "next" | "end"): number {
    const list = songs.filter(canPlay);
    if (!list.length) return 0;
    if (!this.song) this.play(list, list[0], false);
    else this.set({ q: addSongs(this.now.q, list, where) });
    return list.length;
  }
  remove(ids: number[]) {
    const gone = new Set(ids);
    const cur = this.now.q.list[this.now.q.at];
    const q = removeEntries(this.now.q, gone);
    if (!q.list.length) return this.close();
    const was = this.now.playing;
    this.set({ q });
    if (cur && gone.has(cur.id)) {
      this.go(q.at);
      if (!was) this.audio?.pause();
    }
  }
  /** 끄기: 목록도 비운다 */
  close() {
    this.audio?.pause();
    this.audio?.removeAttribute("src");
    this.set({ q: EMPTY, playing: false });
    this.setTime(0, 0);
    if ("mediaSession" in navigator) navigator.mediaSession.metadata = null;
  }

  // ---------- 키보드의 미디어 키, 윈도우 소리 조절 창 ----------
  private keys() {
    if (!("mediaSession" in navigator)) return;
    const m = navigator.mediaSession;
    const on = (a: MediaSessionAction, f: (d: MediaSessionActionDetails) => void) => {
      try {
        m.setActionHandler(a, f);
      } catch {
        /* 이 동작을 모르는 판 */
      }
    };
    on("play", () => !this.now.playing && this.toggle());
    on("pause", () => this.now.playing && this.toggle());
    on("nexttrack", () => this.next());
    on("previoustrack", () => this.prev());
    on("seekto", (d) => d.seekTime !== undefined && this.seek(d.seekTime));
  }
  private label(s: Song) {
    if (!("mediaSession" in navigator) || typeof MediaMetadata === "undefined" || !this.api) return;
    navigator.mediaSession.metadata = new MediaMetadata({
      title: titleOf(s),
      artist: artistOf(s),
      album: s.album,
      artwork: [{ src: this.api.mediaUrl(s.path, { cover: 256, v: s.mtime }), sizes: "256x256" }],
    });
  }
}

export const player = new Player();
export const usePlayer = () => useSyncExternalStore(player.subscribe, player.get);
export const usePlayerTime = () => useSyncExternalStore(player.subscribeTime, player.getTime);
