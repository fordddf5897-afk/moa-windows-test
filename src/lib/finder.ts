// 0.16.0: 다른 화면에 갔다 와도 이어지는 방주의 '찾기' (읽기만 하는 긴 일). 화면 부품이 아니라 여기서 기다린다.
// 0.21.0: 옮기는 일(unwrap.run)도 이것으로 기다린다 — 옮기는 동안 다른 화면에 갔다 와도 이어서 보인다.
// 쓰는 곳: 프로그램 지우기의 남은 폴더(programs.orphans)·남은 레지스트리(programs.traces), 하위 폴더 풀기(unwrap.scan).
import { useSyncExternalStore } from "react";
import { errorText, type Api } from "./api";

export interface Finding<T> {
  state: "idle" | "run" | "done";
  job: string;
  done: number;
  total: number;
  text: string;
  stopping: boolean;
  result: T | null;
  error: string | null;
  /** 0.21.0: 왜 못 끝냈는지 (cancelled = 중지를 눌렀다) */
  code?: string;
}
const PAGE = 500; // 방주 PAGE_SIZE
/** 목록이 없는 결과도 된다 (옮기는 일의 끝, 0.21.0) */
type Paged<R> = { items?: R[]; total_items?: number; result_id?: string };

/** 결과가 길면 방주가 앞의 것만 준다 → 나머지를 이어서 받는다. */
export async function allItems<R, T extends Paged<R>>(api: Pick<Api, "bangjuCall">, r: T): Promise<T> {
  if (!r.items) return r;
  const items = [...r.items];
  while (r.result_id && items.length < (r.total_items ?? 0)) {
    const p = await api.bangjuCall<{ items: R[] }>("job.page", { result_id: r.result_id, offset: items.length, limit: PAGE });
    if (!p.items.length) break;
    items.push(...p.items);
  }
  return { ...r, items };
}

export class Finder<R, T extends Paged<R>> {
  private now: Finding<T> = { state: "idle", job: "", done: 0, total: 0, text: "", stopping: false, result: null, error: null };
  private subs = new Set<() => void>();
  /** 이 찾기가 몇 번째인지 — 앞의 찾기가 늦게 끝나도 지금 것을 덮지 않게 */
  private turn = 0;

  /** what = 화면에 적는 이 일의 이름 (받침이 없는 말) */
  constructor(
    readonly cmd: string,
    private what = "찾기",
  ) {}
  get = () => this.now;
  subscribe = (cb: () => void) => {
    this.subs.add(cb);
    return () => void this.subs.delete(cb);
  };
  private set(patch: Partial<Finding<T>>) {
    this.now = { ...this.now, ...patch };
    this.subs.forEach((s) => s());
  }
  /** 치운 것을 뺀 결과로 바꾼다. */
  replace(result: T | null) {
    this.set({ result });
  }

  /** 끝난 것을 다 봤다 — 처음 모습으로 (0.21.0) */
  clear() {
    if (this.now.state !== "run") this.set({ state: "idle", job: "", result: null, error: null, code: undefined });
  }

  async start(api: Api, args: Record<string, unknown>, firstText: string): Promise<void> {
    if (this.now.state === "run") return;
    const turn = ++this.turn;
    this.set({ state: "run", job: "", done: 0, total: 0, text: firstText, stopping: false, result: null, error: null, code: undefined });
    type End = { result?: unknown; error?: { code: string; message: string } };
    const offs: (() => void)[] = [];
    const early = new Map<string, End>();
    let job = "";
    try {
      let finish: (e: End) => void = () => {};
      const over = new Promise<End>((resolve) => (finish = resolve));
      // 듣기부터 걸고 나서 주문한다 — 빨리 끝난 일의 알림도 놓치지 않게
      offs.push(
        await api.onBangjuEvent((ev) => {
          if (ev.cmd !== this.cmd || !ev.job || (job && ev.job !== job)) return;
          if (ev.event === "job.progress") this.set({ done: ev.done ?? 0, total: ev.total ?? 0, text: ev.text || this.now.text });
          else if (ev.event === "job.done" || ev.event === "job.failed") {
            const end: End = { result: ev.result, error: ev.event === "job.failed" ? (ev.error ?? { code: "failed", message: `${this.what}를 마치지 못했어요.` }) : undefined };
            if (job) finish(end);
            else early.set(ev.job, end); // 끝 알림이 주문의 답보다 먼저 왔다
          }
        }),
        await api.onBangjuStatus((s) => {
          if (!s.connected && job) finish({ error: { code: "lost", message: `방주와 연결이 끊겨서 ${this.what}를 마치지 못했어요. 다시 해 주세요.` } });
        }),
      );
      job = (await api.bangjuCall<{ job: string }>(this.cmd, args)).job;
      const e = early.get(job);
      if (e) finish(e);
      else this.set({ job });
      const end = await over;
      if (turn !== this.turn) return;
      if (end.error) return this.set({ state: "idle", job: "", error: end.error.code === "cancelled" ? `${this.what}를 중지했어요.` : end.error.message, code: end.error.code });
      const result = await allItems<R, T>(api, end.result as T);
      if (turn === this.turn) this.set({ state: "done", job: "", result });
    } catch (e) {
      if (turn === this.turn) this.set({ state: "idle", job: "", error: errorText(e) });
    } finally {
      offs.forEach((u) => u());
    }
  }

  stop(api: Api) {
    if (this.now.state !== "run" || !this.now.job) return;
    this.set({ stopping: true, text: "중지하는 중…" });
    void api.bangjuCall("job.cancel", { job: this.now.job }).catch(() => {});
  }
}

export function useFinder<R, T extends Paged<R>>(f: Finder<R, T>): Finding<T> {
  return useSyncExternalStore(f.subscribe, f.get);
}
