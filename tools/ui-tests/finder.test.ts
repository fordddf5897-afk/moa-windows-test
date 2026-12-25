// 다른 화면에 갔다 와도 이어지는 찾기 (lib/finder.ts) — 화면 없이 가짜 방주로.
import assert from "node:assert/strict";
import { test } from "node:test";
import type { Api } from "../../src/lib/api";
import { allItems, Finder } from "../../src/lib/finder";
import type { BangjuEvent, BangjuStatus } from "../../src/lib/types";

type R = { id: number };
type T = { token: string; items: R[]; total_items?: number; result_id?: string };
function fake(answer: (cmd: string, args: Record<string, unknown>, send: (e: Partial<BangjuEvent>) => void) => unknown) {
  const ev = new Set<(e: BangjuEvent) => void>();
  const st = new Set<(s: BangjuStatus) => void>();
  const send = (e: Partial<BangjuEvent>) => [...ev].forEach((l) => l(e as BangjuEvent));
  const api = {
    onBangjuEvent: async (cb: (e: BangjuEvent) => void) => (ev.add(cb), () => void ev.delete(cb)),
    onBangjuStatus: async (cb: (s: BangjuStatus) => void) => (st.add(cb), () => void st.delete(cb)),
    bangjuCall: async (cmd: string, args: Record<string, unknown> = {}) => answer(cmd, args, send),
  } as unknown as Api;
  return { api, send, lost: () => [...st].forEach((l) => l({ connected: false } as BangjuStatus)), listeners: () => ev.size + st.size };
}
const tick = () => new Promise((r) => setTimeout(r, 5));

test("진행 → 끝 → 결과, 듣던 것은 놓는다", async () => {
  const f = new Finder<R, T>("programs.orphans");
  const b = fake(() => ({ job: "j1" }));
  let n = 0;
  const off = f.subscribe(() => n++);
  const p = f.start(b.api, {}, "찾는 중");
  assert.equal(f.get().state, "run");
  await tick();
  b.send({ event: "job.progress", cmd: "programs.orphans", job: "j1", done: 3, total: 9, text: "폴더" });
  assert.deepEqual([f.get().done, f.get().total, f.get().text], [3, 9, "폴더"]);
  b.send({ event: "job.done", cmd: "programs.traces", job: "j1", result: {} }); // 다른 주문의 알림
  assert.equal(f.get().state, "run");
  b.send({ event: "job.done", cmd: "programs.orphans", job: "j1", result: { token: "a", items: [{ id: 1 }] } });
  await p;
  assert.deepEqual([f.get().state, f.get().result?.items.length, b.listeners()], ["done", 1, 0]);
  assert.ok(n > 3);
  off();
});

test("끝 알림이 주문의 답보다 먼저 와도, 500개가 넘어도 다 받는다", async () => {
  const f = new Finder<R, T>("programs.traces");
  const all = Array.from({ length: 1203 }, (_, id) => ({ id }));
  const b = fake((cmd, args, send) => {
    if (cmd === "job.page") return { items: all.slice(Number(args.offset), Number(args.offset) + Number(args.limit)) };
    send({ event: "job.done", cmd, job: "j7", result: { token: "t", items: all.slice(0, 500), total_items: all.length, result_id: "r1" } });
    return { job: "j7" };
  });
  await f.start(b.api, {}, "");
  assert.equal(f.get().result?.items.length, 1203);
  assert.equal((await allItems<R, T>(b.api, { token: "t", items: [{ id: 1 }], total_items: 1 })).items.length, 1);
});

test("중지 · 연결 끊김 · 주문 거절은 말로 알려 주고 다시 찾을 수 있다", async () => {
  const f = new Finder<R, T>("programs.traces");
  const b = fake((cmd) => (cmd === "job.cancel" ? {} : { job: "j2" }));
  let p = f.start(b.api, {}, "");
  await tick();
  f.stop(b.api);
  assert.equal(f.get().stopping, true);
  b.send({ event: "job.failed", cmd: "programs.traces", job: "j2", error: { code: "cancelled", message: "x" } });
  await p;
  assert.deepEqual([f.get().state, f.get().error], ["idle", "찾기를 중지했어요."]);
  p = f.start(b.api, {}, "");
  await tick();
  b.lost();
  await p;
  assert.ok(f.get().error?.includes("연결이 끊겨서"));
  await f.start(fake(() => Promise.reject("이미 찾는 중이에요.")).api, {}, "");
  assert.deepEqual([f.get().state, f.get().error], ["idle", "이미 찾는 중이에요."]);
});
