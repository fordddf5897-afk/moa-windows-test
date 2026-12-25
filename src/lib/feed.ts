// 0.18.0 영상: 모아 화면이 그대로 못 트는 영상을 조각으로 받아 이어 붙인다 (Media Source).
// 조각은 본체(video.rs)가 방주의 ffmpeg 로 만든다. 받아 가지 않으면 ffmpeg 도 기다리므로, 앞으로 볼 만큼만 만들어진다.
// 조각마다 영상 속 진짜 시각이 적혀 있어서, 어디로 옮기든 그곳부터 새로 받아 붙이면 된다.
import { errorText, type Api } from "./api";

/** 이만큼 앞까지 받아 둔다 / 지나간 것은 이만큼만 남긴다 (초) */
const AHEAD = 40;
const BEHIND = 40;
/** 옮긴 곳보다 조금 앞에서부터 만든다 (소리의 첫 조각이 살짝 늦게 시작해도 빈 곳이 없게) */
const LEAD = 1;
const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

export interface FeedOptions {
  path: string;
  secs: number;
  type: string;
  audio: number | null;
  /** 그림까지 다시 만든다 */
  remake: boolean;
  /** 그래픽카드 없이 */
  safe: boolean;
  onOpen: (encoder: string) => void;
  onFail: (why: string) => void;
}

export class Feed {
  private ms = new MediaSource();
  private sb: SourceBuffer | null = null;
  private url = URL.createObjectURL(this.ms);
  /** 새로 받기 시작할 때마다 하나씩. 다르면 옛것이라 그만둔다 */
  private turn = 0;
  private id: number | null = null;
  private from = 0;
  private live = false;
  private timer = 0;
  private work: Promise<void> = Promise.resolve();

  constructor(
    private api: Api,
    private el: HTMLVideoElement,
    private o: FeedOptions,
  ) {}

  start(from: number) {
    this.ms.addEventListener("sourceopen", () => {
      URL.revokeObjectURL(this.url);
      if (this.sb || this.turn < 0) return;
      try {
        if (this.o.secs) this.ms.duration = this.o.secs;
        this.sb = this.ms.addSourceBuffer(this.o.type);
      } catch (e) {
        return this.o.onFail(errorText(e));
      }
      if (from > 0) this.el.currentTime = from;
      void this.pump(from);
    });
    this.el.addEventListener("seeking", this.onSeek);
    this.el.src = this.url;
  }
  stop() {
    this.turn = -1;
    window.clearTimeout(this.timer);
    this.el.removeEventListener("seeking", this.onSeek);
    if (this.id !== null) void this.api.videoClose(this.id).catch(() => {});
    this.id = null;
  }

  /** 이 시각이 든 이어진 조각의 끝. 없으면 -1 */
  private endOf(t: number): number {
    const b = this.el.buffered;
    for (let i = 0; i < b.length; i++) if (t >= b.start(i) - 0.25 && t <= b.end(i)) return b.end(i);
    return -1;
  }
  private onSeek = () => {
    const t = this.el.currentTime;
    if (!this.sb || this.endOf(t) > t + 0.1 || (this.endOf(t) >= 0 && !this.live)) return;
    // 지금 받고 있는 곳에서 곧 나올 자리면 기다린다
    const b = this.el.buffered;
    const reach = b.length ? b.end(b.length - 1) : this.from;
    if (this.live && t >= this.from - LEAD && t <= reach + 6) return;
    // 막대를 끄는 동안에는 멈춘 곳에서만
    window.clearTimeout(this.timer);
    this.timer = window.setTimeout(() => void this.restart(this.el.currentTime), 130);
  };
  private async restart(t: number) {
    if (this.turn < 0) return;
    this.turn++;
    const old = this.id;
    this.id = null;
    if (old !== null) void this.api.videoClose(old).catch(() => {});
    await this.edit((sb) => sb.remove(0, Infinity));
    await this.edit((sb) => this.ms.readyState === "open" && sb.abort(), false);
    if (this.turn >= 0 && this.el.currentTime === t) await this.pump(t);
    else if (this.turn >= 0) this.onSeek();
  }

  /** SourceBuffer 는 한 번에 한 가지 일만 할 수 있다 → 줄을 세운다 */
  private edit(f: (sb: SourceBuffer) => unknown, wait = true): Promise<void> {
    const go = async () => {
      const sb = this.sb;
      if (!sb || this.ms.readyState === "closed") return;
      if (sb.updating) await new Promise((r) => sb.addEventListener("updateend", r, { once: true }));
      f(sb);
      if (wait && sb.updating) await new Promise((r) => sb.addEventListener("updateend", r, { once: true }));
    };
    const p = this.work.then(go);
    this.work = p.catch(() => {});
    return p;
  }

  private async pump(from: number) {
    const turn = ++this.turn;
    const mine = () => turn === this.turn;
    this.from = from;
    this.live = true;
    let got = 0;
    try {
      const { id, encoder } = await this.api.videoOpen(this.o.path, Math.max(0, from - LEAD), this.o.audio, this.o.remake, this.o.safe);
      if (!mine()) return void this.api.videoClose(id).catch(() => {});
      this.id = id;
      this.o.onOpen(encoder);
      for (;;) {
        while (mine() && this.endOf(this.el.currentTime) - this.el.currentTime > AHEAD) await sleep(250);
        if (!mine()) return;
        const data = await this.api.videoRead(id);
        if (!mine()) return;
        if (!data.byteLength) break;
        got += data.byteLength;
        await this.add(data, mine);
      }
      if (!got) throw new Error("영상을 바꾸지 못했어요.");
      await this.edit(() => this.ms.readyState === "open" && this.ms.endOfStream(), false);
      this.live = false;
      this.id = null;
    } catch (e) {
      if (!mine()) return;
      this.live = false;
      this.o.onFail(errorText(e));
    }
  }
  private async add(data: ArrayBuffer, mine: () => boolean) {
    const drop = (keep: number) => {
      const b = this.el.buffered;
      const to = this.el.currentTime - keep;
      return b.length && to - b.start(0) > 5 ? this.edit((sb) => sb.remove(0, to)) : Promise.resolve();
    };
    for (let tries = 0; mine(); tries++) {
      try {
        await this.edit((sb) => sb.appendBuffer(data));
        break;
      } catch (e) {
        // 자리가 꽉 찼다: 지나간 것을 치우고, 그래도 안 되면 볼 때까지 기다린다
        if (!(e instanceof DOMException) || e.name !== "QuotaExceededError" || tries > 2000) throw e;
        await drop(tries ? 5 : 15);
        await sleep(tries ? 400 : 10);
      }
    }
    if (mine()) await drop(BEHIND + 20);
  }
}
