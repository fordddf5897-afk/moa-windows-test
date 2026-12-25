// 0.18.0 영상 재생기. 화면(components/VideoPlayer.tsx)과 따로 있어서 버튼·키·나중의 AI 비서가 모두 아래의 같은 함수를 부른다.
// 재생 방법은 셋 (lib/video.ts wayOf): 파일 그대로 → 소리만 바꿔서 → 그림까지 바꿔서. 하나가 안 되면 다음 것으로 넘어간다.
import { useSyncExternalStore } from "react";
import { errorText, type Api } from "./api";
import { byName, matchSubtitles, neighbour, siblings, type SubFile } from "./episodes";
import { Feed } from "./feed";
import { extOf, folderOf, matcher, nameOf } from "./media";
import { player as music } from "./player";
import { readSubtitle, type SubTrack } from "./subtitles";
import type { FileNote, FolderNote, Settings, Span, Video, VideoInfo, VideoNotes } from "./types";
import { fileKey, firstAudio, folderKey, isDone, langText, nextWay, pieceType, skipAt, songsFromChapters, startAt, wayOf, type Way } from "./video";

/** 고를 수 있는 자막 하나 */
export interface SubChoice {
  id: string;
  name: string;
  file?: SubFile;
  track?: number;
  /** 보여 주지 못하는 자막 (그림으로 된 것) */
  cannot?: boolean;
}
export interface SubState {
  id: string;
  busy: boolean;
  error: string;
  tracks: SubTrack[];
  /** smi 하나에 여러 말이 있을 때 고른 것 */
  at: number;
  /** ass: 꾸밈까지 그리기 위한 글 */
  ass?: string;
}
export interface VideoLook {
  /** 자막 크기 (1 = 보통) */
  size: number;
  /** 아래에서 얼마나 위에 (화면 높이의 %) */
  up: number;
  /** ass 자막의 꾸밈을 무시하고 내 모양으로 */
  plain: boolean;
}
export interface VideoState {
  item: Video | null;
  list: Video[];
  info: VideoInfo | null;
  way: Way | null;
  encoder: string;
  playing: boolean;
  waiting: boolean;
  error: string;
  /** ffmpeg 를 쓸 수 없을 때의 까닭 */
  noTool: string;
  rate: number;
  volume: number;
  muted: boolean;
  audio: number;
  subs: SubChoice[];
  sub: SubState;
  delay: number;
  look: VideoLook;
  op: Span | null;
  ed: Span | null;
  by: FileNote["by"];
  finding: boolean;
  /** 끝났다. count = 몇 초 뒤 다음 화 (null = 자동으로 넘어가지 않음) */
  ended: boolean;
  count: number | null;
  next: { item: Video; sure: boolean } | null;
  prev: { item: Video; sure: boolean } | null;
  full: boolean;
  /** 창에서 재생바를 보일까 (전체 화면에서는 가만히 두면 숨는다) */
  bars: boolean;
  /** 0.19.0: 비교해 보려고 연 것 (중복 찾기). 본 기록을 남기지 않고, 오프닝도 찾지 않고, 자동으로 넘어가지 않는다 */
  peek: boolean;
}

const NO_SUB: SubState = { id: "off", busy: false, error: "", tracks: [], at: 0 };
const SAVE = "moa.video";
const COUNT = 8;
/** 이보다 짧은 영상(초)에서는 오프닝·엔딩을 찾지 않는다 */
export const SONG_LEAST = 300;
/** 비교할 화를 고르는 방법이 바뀌면 하나 올린다 (2 = '＃171-3' 같은 이름, 3 = 다섯 화까지) */
const LOOKED = 3;
/** 이 값부터는 찾은 것을 믿고, 못 찾은 쪽만 다시 찾는다 */
const TRUST = 2;
const LOOK: VideoLook = { size: 1, up: 6, plain: false };
function saved(): { volume: number; look: VideoLook; bars: boolean } {
  try {
    const v = JSON.parse(localStorage.getItem(SAVE) ?? "{}");
    const num = (x: unknown, a: number, b: number, d: number) => (typeof x === "number" && x >= a && x <= b ? x : d);
    return { volume: num(v.volume, 0, 1, 1), look: { size: num(v.look?.size, 0.5, 3, 1), up: num(v.look?.up, 0, 80, 6), plain: v.look?.plain === true }, bars: v.bars !== false };
  } catch {
    return { volume: 1, look: LOOK, bars: true };
  }
}
const FIRST: VideoState = {
  item: null, list: [], info: null, way: null, encoder: "", playing: false, waiting: false, error: "", noTool: "", rate: 1, muted: false, audio: 0,
  subs: [], sub: NO_SUB, delay: 0, op: null, ed: null, by: undefined, finding: false, ended: false, count: null, next: null, prev: null, full: false, peek: false, ...saved(),
};

export class VideoPlayer {
  private now: VideoState = FIRST;
  private subs = new Set<() => void>();
  private noteSubs = new Set<() => void>();
  private api: Api | null = null;
  private tell: (msg: string) => void = () => {};
  private want: () => Pick<Settings, "videoSkip" | "videoNext"> = () => ({ videoSkip: "button", videoNext: true });
  private el: HTMLVideoElement | null = null;
  private feed: Feed | null = null;
  /** 영상을 열 때마다 하나씩. 다르면 옛 영상의 일이다 */
  private turn = 0;
  private safe = false;
  private savedAt = 0;
  private skipped = new Set<string>();
  /** 엔딩에서 다음 화로 넘어가는 중 — 남은 것이 있어도 다 본 것으로 */
  private over = false;
  private timer = 0;
  private notes: VideoNotes = { files: {}, folders: {} };
  private loaded: Promise<void> | null = null;
  /** 뒤로 버튼으로 나온 영상 (앞으로를 누르면 다시) */
  private left: { item: Video; list: Video[]; peek: boolean } | null = null;

  get = () => this.now;
  subscribe = (cb: () => void) => (this.subs.add(cb), () => void this.subs.delete(cb));
  getNotes = () => this.notes;
  subscribeNotes = (cb: () => void) => (this.noteSubs.add(cb), () => void this.noteSubs.delete(cb));
  private set(patch: Partial<VideoState>) {
    this.now = { ...this.now, ...patch };
    this.subs.forEach((s) => s());
  }
  /** 화면이 그 안에 넣어 보여 줄 영상 */
  get video(): HTMLVideoElement {
    return (this.el ??= this.make());
  }
  get at(): number {
    return this.el?.currentTime ?? 0;
  }
  get secs(): number {
    const d = this.el?.duration ?? 0;
    return (Number.isFinite(d) ? d : 0) || this.now.info?.secs || this.now.item?.secs || 0;
  }

  /** 모아가 켜질 때 한 번 */
  attach(api: Api, tell: (msg: string) => void, want: VideoPlayer["want"]) {
    this.api = api;
    this.tell = tell;
    this.want = want;
    if (this.loaded) return;
    this.loaded = api.videoNotes().then(
      (n) => {
        this.notes = { files: n.files ?? {}, folders: n.folders ?? {} };
        this.noteSubs.forEach((s) => s());
      },
      () => {},
    );
    void api.onHidden(() => {
      if (!this.now.item) return;
      this.el?.pause();
      this.keep(true);
      this.set({ full: false }); // 창을 숨기면 본체가 전체 화면을 푼다
    });
  }

  private make(): HTMLVideoElement {
    const v = document.createElement("video");
    v.className = "vp-video";
    v.preload = "auto";
    v.disablePictureInPicture = true;
    const on = (e: string, f: () => void) => v.addEventListener(e, () => this.now.item && f());
    on("playing", () => this.set({ playing: true, waiting: false, ended: false, count: null }));
    on("pause", () => {
      this.set({ playing: false });
      if (!v.ended) this.keep(true);
    });
    on("waiting", () => this.set({ waiting: true }));
    on("canplay", () => this.set({ waiting: false }));
    on("seeked", () => this.set({ waiting: false }));
    on("timeupdate", () => this.tick());
    on("ended", () => this.finish());
    return v;
  }

  // ---------------------------------------------------------------- 기억
  private write(part: "files" | "folders", key: string, v: FileNote | FolderNote | null) {
    const m = { ...this.notes[part] } as Record<string, FileNote | FolderNote>;
    if (v) m[key] = v;
    else delete m[key];
    this.notes = { ...this.notes, [part]: m };
    this.noteSubs.forEach((s) => s());
    this.wrote = this.api?.videoNote(part, key, v).catch(() => {}) ?? Promise.resolve();
  }
  private wrote: Promise<unknown> = Promise.resolve();
  /** 0.26.0: 모아를 종료하기 전에 본 곳을 적고, 다 적힐 때까지 기다린다 */
  async settle() {
    this.keep(true);
    await this.wrote;
  }
  private fileNote(v: Video, patch: Partial<FileNote>) {
    const k = fileKey(v);
    const old = this.notes.files[k] ?? { path: v.path, pos: 0, secs: v.secs, at: 0 };
    this.write("files", k, { ...old, ...patch, path: v.path });
  }
  private folderNote(patch: Partial<FolderNote>) {
    if (!this.now.item) return;
    const k = folderKey(this.now.item.path);
    this.write("folders", k, { ...this.notes.folders[k], ...patch });
  }
  /** 본 곳을 적어 둔다 */
  private keep(force = false) {
    const v = this.now.item;
    const at = this.at;
    if (!v || this.now.peek || !this.el || this.el.readyState < 1 || this.now.waiting || (!force && Date.now() - this.savedAt < 5000)) return;
    if (at < 1 && !this.notes.files[fileKey(v)]) return;
    this.savedAt = Date.now();
    this.fileNote(v, { pos: Math.round(at * 10) / 10, secs: Math.round(this.secs), at: Date.now(), done: this.over || isDone(at, this.secs, this.now.ed) || undefined });
  }

  // ---------------------------------------------------------------- 열기
  /** 이 영상을 재생한다. list = 앞뒤 화를 찾을 목록. from 이 없으면 보던 곳부터. peek = 비교해 보기 (앞뒤 = 목록 순서대로) */
  async open(item: Video, list: Video[] = [item], from?: number, peek = false): Promise<void> {
    if (!this.api) return;
    const api = this.api;
    this.left = null;
    this.keep(true);
    this.over = false;
    const turn = ++this.turn;
    const mine = () => turn === this.turn;
    this.unload();
    if (music.get().playing) music.toggle();
    await this.loaded;
    if (!mine()) return;
    const note = this.notes.files[fileKey(item)];
    const folder = this.notes.folders[folderKey(item.path)];
    const at = from ?? (peek ? 0 : startAt(note, note?.secs || item.secs));
    this.skipped.clear();
    this.safe = false;
    const near = list.some((x) => x.path === item.path) ? list : [item, ...list];
    const beside = (d: -1 | 1) => {
      if (!peek) return neighbour(near, item, d);
      const v = near[near.findIndex((x) => x.path === item.path) + d];
      return v ? { item: v, sure: false } : null;
    };
    this.set({
      ...FIRST, item, list: near, peek, waiting: true, volume: this.now.volume, muted: this.now.muted, look: this.now.look, bars: this.now.bars, rate: this.now.rate, full: this.now.full,
      delay: folder?.delay ?? 0, op: note?.op ?? null, ed: note?.ed ?? null, by: note?.by, next: beside(1), prev: beside(-1),
    });
    if (item.cloud) return this.set({ waiting: false, error: "이 영상은 OneDrive에만 있고 아직 이 PC에는 없어요." });
    let info: VideoInfo | null = null;
    let noTool = "";
    try {
      info = await api.videoInfo(item.path);
    } catch (e) {
      noTool = errorText(e);
    }
    if (!mine()) return;
    const audio = firstAudio(info, folder);
    this.set({ info, noTool, audio });
    this.load(wayOf(item.path, info, audio, this.can()), at);
    void this.findSubs(turn);
    if (!peek) void this.findSongs(turn);
  }
  private can() {
    const ok = (t: string) => typeof MediaSource !== "undefined" && MediaSource.isTypeSupported(t);
    return { hevc: ok('video/mp4; codecs="hvc1.1.6.L120.B0"'), av1: ok('video/mp4; codecs="av01.0.08M.08"') };
  }
  private unload() {
    window.clearInterval(this.timer);
    this.feed?.stop();
    this.feed = null;
    const v = this.el;
    if (v?.getAttribute("src")) {
      v.pause();
      v.removeAttribute("src");
      v.load();
    }
  }

  private load(way: Way, at: number) {
    const { item, info, audio } = this.now;
    if (!item || !this.api) return;
    const turn = this.turn;
    const v = this.video;
    this.unload();
    this.set({ way, encoder: "", waiting: true, error: "" });
    const go = new AbortController();
    const mine = () => turn === this.turn && this.now.way === way && !go.signal.aborted;
    let failed = false;
    const fail = (why: string) => {
      if (!mine() || failed) return;
      failed = true;
      go.abort();
      const pos = Math.max(at, this.at);
      // 그래픽카드가 못 하면 CPU 로 한 번 더
      if (way === "picture" && !this.safe && info) {
        this.safe = true;
        return this.load("picture", pos);
      }
      const next = info ? nextWay(way) : null;
      if (next) return this.load(next, pos);
      this.unload();
      // 화면이나 ffmpeg 가 하는 영어 말은 보여 주지 않는다
      const { noTool } = this.now;
      const say = /[가-힣]/.test(why) ? why : "파일이 깨졌거나 아직 지원하지 않는 형식일 수 있어요.";
      console.warn("video:", way, why);
      this.set({ waiting: false, playing: false, error: noTool.startsWith("ffmpeg") ? `이 형식은 ffmpeg가 있어야 재생할 수 있어요. ${noTool}` : `이 영상을 재생하지 못했어요. ${noTool || say}` });
    };
    v.addEventListener("error", () => fail(v.error?.message ?? ""), { signal: go.signal });
    v.addEventListener(
      "loadeddata",
      () => {
        // 그림이 있어야 하는데 소리만 나온다 (모르는 코덱을 조용히 건너뛴 것)
        if (info?.picture && !v.videoWidth) fail("그림이 나오지 않아요.");
      },
      { signal: go.signal },
    );
    v.volume = this.now.volume ** 2;
    v.muted = this.now.muted;
    v.defaultPlaybackRate = v.playbackRate = this.now.rate;
    if (way === "direct" || !info) {
      v.addEventListener("loadedmetadata", () => at > 0 && (v.currentTime = at), { signal: go.signal, once: true });
      v.src = this.api.mediaUrl(item.path, { v: item.mtime });
    } else {
      const sound = info.audio.length > 0;
      this.feed = new Feed(this.api, v, {
        path: item.path,
        secs: info.secs,
        type: pieceType(info, way, sound),
        audio: sound ? audio : null,
        remake: way === "picture",
        safe: this.safe,
        onOpen: (encoder) => mine() && this.set({ encoder }),
        onFail: fail,
      });
      this.feed.start(at);
    }
    v.play().catch((e: DOMException) => mine() && e.name === "NotAllowedError" && this.set({ playing: false, waiting: false }));
  }

  private tick() {
    const { op, ed } = this.now;
    this.keep();
    const s = skipAt(this.at, this.secs, op, ed);
    if (s && this.now.playing && this.want().videoSkip === "auto" && !this.skipped.has(s.kind)) {
      this.skipped.add(s.kind);
      if (s.last && !(this.now.next?.sure && this.want().videoNext)) return; // 이어질 화가 없으면 노래를 끝까지 둔다
      this.seek(s.to);
      this.tell(s.kind === "op" ? "오프닝을 건너뛰었어요. ←를 누르면 돌아가요." : "엔딩을 건너뛰었어요. ←를 누르면 돌아가요.");
    }
  }
  private finish() {
    const v = this.now.item;
    if (!v) return;
    if (!this.now.peek) this.fileNote(v, { pos: this.secs, secs: Math.round(this.secs), at: Date.now(), done: true });
    const auto = this.now.next?.sure && this.want().videoNext;
    this.set({ playing: false, waiting: false, ended: true, count: auto ? COUNT : null });
    if (!auto) return;
    window.clearInterval(this.timer);
    this.timer = window.setInterval(() => {
      const c = (this.now.count ?? 0) - 1;
      if (this.now.count === null) window.clearInterval(this.timer);
      else if (c > 0) this.set({ count: c });
      else this.next();
    }, 1000);
  }

  // ---------------------------------------------------------------- 자막
  private async findSubs(turn: number) {
    const { item, info, list } = this.now;
    if (!item || !this.api) return;
    const files = await this.api.videoSubtitles(item.path).catch(() => [] as string[]);
    if (turn !== this.turn) return;
    const near = matchSubtitles(item.path, files, list.map((x) => x.path));
    const text = new Set(["ass", "ssa", "subrip", "srt", "mov_text", "webvtt", "text"]);
    const inside = (info?.subs ?? []).map((t): SubChoice => ({ id: "in:" + t.index, track: t.index, cannot: !text.has(t.codec), name: `영상 안 · ${[langText(t.lang), t.title].filter(Boolean).join(" · ") || `자막 ${t.index + 1}`}` }));
    const subs = [...near.map((f): SubChoice => ({ id: "file:" + f.path, file: f, name: [f.lang, nameOf(f.path)].filter(Boolean).join(" · ") })), ...inside];
    this.set({ subs });
    if (this.notes.folders[folderKey(item.path)]?.sub === "off") return;
    // 이름이 맞는 자막 파일 → 영상 안의 한국어 → 영상 안의 기본 자막
    const can = (info?.subs ?? []).filter((t) => text.has(t.codec));
    const korean = can.find((t) => langText(t.lang) === "한국어" && !t.forced) ?? can.find((t) => langText(t.lang) === "한국어");
    const pick = near[0]?.rank <= 2 ? "file:" + near[0].path : (korean ?? can.find((t) => t.default)) ? "in:" + (korean ?? can.find((t) => t.default))!.index : null;
    if (pick) await this.setSub(pick, false);
  }
  /** 자막 고르기. "off" = 끄기 */
  async setSub(id: string, remember = true) {
    const c = this.now.subs.find((s) => s.id === id);
    if (remember) this.folderNote({ sub: id === "off" ? "off" : "auto" });
    if (!c || !this.api || !this.now.item) return this.set({ sub: NO_SUB });
    if (c.cannot) return this.tell("그림으로 된 자막은 아직 보여 주지 못해요.");
    const turn = this.turn;
    this.set({ sub: { ...NO_SUB, id, busy: true } });
    const still = () => turn === this.turn && this.now.sub.id === id;
    try {
      const text = c.file ? await this.api.subtitleText(c.file.path, null) : await this.api.subtitleText(this.now.item.path, c.track!);
      if (!still()) return;
      const r = readSubtitle(c.file ? extOf(c.file.path) : "", text);
      if (!r.tracks.some((t) => t.cues.length)) throw new Error("자막 파일에서 글을 찾지 못했어요.");
      this.set({ sub: { id, busy: false, error: "", tracks: r.tracks, at: 0, ass: r.ass } });
    } catch (e) {
      if (!still()) return;
      this.set({ sub: { ...NO_SUB, id, error: errorText(e) } });
      this.tell(errorText(e));
    }
  }
  setSubTrack(at: number) {
    this.set({ sub: { ...this.now.sub, at } });
  }
  /** 끌어다 놓거나 고른 자막 파일 */
  async addSub(path: string) {
    const id = "file:" + path;
    if (!this.now.subs.some((s) => s.id === id)) this.set({ subs: [{ id, name: nameOf(path), file: { path, lang: "", rank: 0 } }, ...this.now.subs] });
    await this.setSub(id);
  }
  /** 자막을 이만큼 늦게 (빼기 = 빠르게). 같은 폴더의 다음 화에도 이어진다 */
  setDelay(secs: number) {
    const delay = Math.round(Math.max(-600, Math.min(600, secs)) * 10) / 10;
    this.set({ delay });
    this.folderNote({ delay: delay || undefined });
  }
  /** 창에서 재생바 켜고 끄기. 마우스 움직임에 기대지 않는다: 버튼 · B · 오른쪽 클릭 */
  setBars(bars: boolean) {
    this.set({ bars });
    this.remember();
    if (!bars) this.tell("재생바를 숨겼어요. B나 오른쪽 클릭으로 다시 켤 수 있어요.");
  }
  setLook(patch: Partial<VideoLook>) {
    this.set({ look: { ...this.now.look, ...patch } });
    this.remember();
  }

  // ---------------------------------------------------------------- 오프닝 · 엔딩
  private async findSongs(turn: number, again = false) {
    const { item, info, list } = this.now;
    if (!item || !info || !this.api || info.secs < SONG_LEAST) return;
    const note = this.notes.files[fileKey(item)];
    const mine = () => turn === this.turn;
    // 전에 찾았거나 직접 정했다. 옛 버전이 비교할 화를 잘못 골랐던 것은 한 번 더 찾는다
    const look = note?.look ?? 0;
    const more = note?.by === "sound" && (look < TRUST || (look < LOOKED && !(note.op && note.ed)));
    if (note?.by && !again && !more) return;
    const had = more && !again && look >= TRUST ? note : null;
    const put = (v: Video, op: Span | null, ed: Span | null, by: FileNote["by"]) => {
      const n = this.notes.files[fileKey(v)];
      if (n?.by === "me" && !(again && v === item)) return;
      if (v === item && mine()) this.set({ op, ed, by });
      // 열어 보지 않은 화는 '본 것'이 되지 않게 at 은 그대로 둔다
      // 비교 상대였을 뿐인 화는 이 화 하나하고만 견준 것이라, 못 찾은 쪽은 그 화를 열 때 다시 찾는다
      this.fileNote(v, { op, ed, by, look: v === item || (op && ed) ? LOOKED : TRUST });
    };
    this.set({ finding: true });
    try {
      let { op, ed }: { op?: Span | null; ed?: Span | null } = songsFromChapters(info);
      let by: FileNote["by"] = op || ed ? "chapter" : "sound";
      op ??= had?.op;
      ed ??= had?.ed;
      // 다른 화에서 직접 정해 둔 곳이 있으면 같은 소리를 여기서 찾는다
      const f = this.notes.folders[folderKey(item.path)];
      for (const k of ["op", "ed"] as const) {
        const clip = f?.[k];
        if (!clip || clip.path === item.path) continue;
        const at = await this.api.videoClip(item.path, clip).catch(() => null);
        if (!mine()) return;
        if (at) [k === "op" ? (op = at) : (ed = at), (by = "sound")];
      }
      const others = siblings(list, item);
      if ((!op || !ed) && others.length && info.audio.length) {
        const found = await this.api.videoSongs(item.path, others.map((x) => x.path));
        if (!mine()) return;
        const me = found[item.path];
        op ??= me?.op;
        ed ??= me?.ed;
        for (const o of others) {
          const r = found[o.path];
          const old = this.notes.files[fileKey(o)];
          const kept = (old?.look ?? 0) >= TRUST ? old : null; // 옛 버전이 찾은 것은 둘 다 새로 찾았을 때만 바꾼다. 아니면 그 화를 열 때 다시
          if (r && (r.op || r.ed) && (!old?.by || (old.by === "sound" && (kept ? !kept.op || !kept.ed : r.op && r.ed)))) put(o, kept?.op ?? r.op, kept?.ed ?? r.ed, "sound");
        }
      } else if (!op && !ed && !others.length) return; // 비교할 화가 없다. 다음에 생기면 그때
      put(item, op ?? null, ed ?? null, by);
    } catch {
      /* 멈췄거나 소리가 없다. 다음에 열 때 다시 */
    } finally {
      if (mine()) this.set({ finding: false });
    }
  }
  findAgain() {
    const v = this.now.item;
    if (!v) return;
    this.set({ op: null, ed: null, by: undefined });
    void this.findSongs(this.turn, true).then(() => this.now.item === v && !this.now.op && !this.now.ed && this.tell("같은 폴더의 다른 화와 같은 소리를 찾지 못했어요."));
  }
  /** 직접 정한다. all = 같은 폴더의 다른 화에서도 이 소리를 찾아 쓴다 */
  setSong(kind: "op" | "ed", span: Span | null, all: boolean) {
    const v = this.now.item;
    if (!v) return;
    this.set({ [kind]: span, by: "me" });
    this.fileNote(v, { op: this.now.op, ed: this.now.ed, by: "me" });
    if (all) {
      this.folderNote({ [kind]: span ? { path: v.path, from: span[0], to: span[1] } : undefined });
      // 소리로 찾아 둔 다른 화는 다음에 열 때 이 소리로 다시 찾는다
      const near = this.now.list.filter((x) => x !== v && folderOf(x.path) === folderOf(v.path));
      for (const x of near) if (this.notes.files[fileKey(x)]?.by && this.notes.files[fileKey(x)].by !== "me") this.fileNote(x, { op: undefined, ed: undefined, by: undefined });
    }
  }

  // ---------------------------------------------------------------- 여기부터가 버튼이 부르는 것
  /** 이름에 이 말이 든 영상을 재생한다 (이어서 볼 것이 있으면 그것부터). 재생한 것을 돌려준다. */
  playText(all: Video[], text: string): Video | null {
    const fits = matcher(text);
    const found = all.filter((v) => !v.cloud && fits(v.path)).sort(byName);
    const last = [...found].sort((a, b) => (this.notes.files[fileKey(b)]?.at ?? 0) - (this.notes.files[fileKey(a)]?.at ?? 0))[0];
    const n = last && this.notes.files[fileKey(last)];
    const pick = !n?.at ? found[0] : n.done ? (neighbour(all, last, 1)?.item ?? last) : last;
    if (pick) void this.open(pick, all);
    return pick ?? null;
  }
  toggle() {
    const v = this.el;
    if (!v || !this.now.item || this.now.error) return;
    if (this.now.ended) return this.restart();
    if (v.paused) void v.play().catch(() => {});
    else v.pause();
  }
  pause() {
    this.el?.pause();
  }
  seek(secs: number) {
    const v = this.el;
    if (!v || !this.now.item || v.readyState < 1) return;
    window.clearInterval(this.timer);
    const end = this.secs;
    v.currentTime = Math.max(0, end ? Math.min(secs, end - 0.5) : secs);
    if (this.now.ended) {
      this.set({ ended: false, count: null });
      void v.play().catch(() => {});
    }
  }
  move(by: number) {
    this.seek(this.at + by);
  }
  restart() {
    this.seek(0);
    void this.el?.play().catch(() => {});
  }
  /** 다음 화 · 앞 화 */
  next() {
    window.clearInterval(this.timer);
    const { next: n, ed } = this.now;
    if (!n) return;
    this.over = !!ed && this.at >= ed[0] - 0.3 && ed[0] > this.secs * 0.5;
    void this.open(n.item, this.now.list, undefined, this.now.peek);
  }
  prev() {
    const p = this.now.prev;
    if (p) void this.open(p.item, this.now.list, undefined, this.now.peek);
  }
  stay() {
    window.clearInterval(this.timer);
    this.set({ count: null });
  }
  /** 지금 있는 오프닝이나 엔딩을 건너뛴다. 엔딩이 영상의 끝이면 다음 화로, 뒤에 더 있으면 거기로 */
  skip() {
    const s = skipAt(this.at, this.secs, this.now.op, this.now.ed);
    if (!s) return;
    this.skipped.add(s.kind);
    if (s.last && this.now.next?.sure) return this.next();
    this.seek(s.to);
  }
  setRate(rate: number) {
    const r = Math.round(Math.max(0.25, Math.min(4, rate)) * 100) / 100;
    this.set({ rate: r });
    if (this.el) this.el.defaultPlaybackRate = this.el.playbackRate = r;
  }
  setVolume(volume: number) {
    const v = Math.round(Math.max(0, Math.min(1, volume)) * 100) / 100;
    this.set({ volume: v, muted: false });
    if (this.el) [this.el.volume, this.el.muted] = [v ** 2, false];
    this.remember();
  }
  toggleMute() {
    this.set({ muted: !this.now.muted });
    if (this.el) this.el.muted = this.now.muted;
  }
  private remember() {
    try {
      localStorage.setItem(SAVE, JSON.stringify({ volume: this.now.volume, look: this.now.look, bars: this.now.bars }));
    } catch {
      /* 기억하지 못해도 재생에는 상관없다 */
    }
  }
  /** 소리 트랙 고르기. 첫 트랙이 아니면 소리만 바꿔 가며 재생한다 */
  setAudio(index: number) {
    const { info, item, audio } = this.now;
    const t = info?.audio[index];
    if (!t || !item || index === audio) return;
    const at = this.at;
    this.set({ audio: index });
    this.folderNote({ audio: { lang: t.lang, index } });
    this.load(wayOf(item.path, info, index, this.can()), at);
  }
  async setFull(on: boolean) {
    if (!this.api) return;
    this.set({ full: await this.api.setFullscreen(on).catch(() => false) });
  }
  /** 본 것으로 / 안 본 것으로 */
  mark(list: Video[], done: boolean) {
    for (const v of list) {
      const n = this.notes.files[fileKey(v)];
      if (done) this.fileNote(v, { done: true, at: n?.at || Date.now() });
      else if (n) this.fileNote(v, { done: undefined, pos: 0, at: 0 });
    }
  }
  /** 뒤로: 닫고, 앞으로를 누르면 돌아올 수 있게 기억한다 */
  leave() {
    const { item, list, peek } = this.now;
    this.close();
    this.left = item && { item, list, peek };
  }
  /** 앞으로: 방금 나온 영상을 이어서. 없으면 false */
  again(): boolean {
    if (!this.left) return false;
    void this.open(this.left.item, this.left.list, undefined, this.left.peek);
    return true;
  }
  /** 다른 곳으로 갔다 → 앞으로로 돌아갈 영상은 없다 */
  forget() {
    this.left = null;
  }
  /** 닫기 */
  close() {
    this.keep(true);
    this.turn++;
    this.unload();
    if (this.now.full) void this.setFull(false);
    void this.api?.videoStop().catch(() => {});
    this.set({ ...FIRST, volume: this.now.volume, muted: this.now.muted, look: this.now.look, bars: this.now.bars, rate: 1, full: false });
  }
}

export const videoPlayer = new VideoPlayer();
export const useVideo = () => useSyncExternalStore(videoPlayer.subscribe, videoPlayer.get);
/** 지금 재생 화면이 열려 있나 */
export const useVideoOpen = () => useSyncExternalStore(videoPlayer.subscribe, () => !!videoPlayer.get().item);
export const useVideoNotes = () => useSyncExternalStore(videoPlayer.subscribeNotes, videoPlayer.getNotes);
