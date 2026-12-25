// 0.27.0 바탕화면 전환 효과 고르기 (lib/wallFx.ts)
import assert from "node:assert/strict";
import { test } from "node:test";
import { mockEffects } from "../../src/lib/mockWallFx";
import { chosen, dirItems, frameAt, grouped, listSummary, listText, msOf, pickEffect, playable, secText } from "../../src/lib/wallFx";
import { edits, merged, noDraft, payload, setApp, setMon, setSame } from "../../src/lib/wallSettings";
import type { WallSetMonitor, WallSettings } from "../../src/lib/types";

const fx = mockEffects();
const mon = (id: string, x: Partial<WallSetMonitor> = {}): WallSetMonitor => ({ id, index: 1, name: id, width: 2560, height: 1440, x: 0, y: 0, source: "Folder", folder: "D:\\" + id, url: "", orientation: "Auto", order: "Random", layout: "Single", tileCount: 0, tileGap: 8, fit: "Crop", focus: "Center", background: "Blur", animate: true, sound: false, ownInterval: 0, fx: "Slide", fxDir: "Left", fxMs: 800, fxList: "", fxOrder: "Shuffle", tileFx: "Whole", ...x });

test("효과를 바꾸면: 그 효과에도 있는 방향은 그대로, 없으면 자동", () => {
  assert.deepEqual(pickEffect(fx, mon("A"), "Cover"), { fx: "Cover", fxDir: "Left" });
  assert.deepEqual(pickEffect(fx, mon("A"), "Snow"), { fx: "Snow", fxDir: "Left" }, "바람도 왼쪽이 있다");
  for (const id of ["Heart", "Fade", "None"]) assert.deepEqual(pickEffect(fx, mon("A"), id), { fx: id, fxDir: "Auto" });
  assert.deepEqual(pickEffect(fx, mon("A", { fx: "Heart", fxDir: "Random" }), "Curtain"), { fx: "Curtain", fxDir: "Random" });
});

test("방향 목록: 설명까지, 방향이 없는 효과는 비고, 지운 그림은 지운 것이라고", () => {
  assert.deepEqual(dirItems(fx, mon("A", { fx: "Heart", fxDir: "Open" }))[1], ["Open", "펼치기 · 모양이 커지며 새 사진"]);
  assert.deepEqual(dirItems(fx, mon("A", { fx: "Fade" })), []);
  const gone = dirItems(fx, mon("A", { fx: "Luma", fxDir: "Mask:없어진 것.png" }));
  assert.deepEqual(gone[0], ["Mask:없어진 것.png", "지금은 없는 그림"]);
  assert.equal(gone.length, 9);
});

test("효과 목록: 전부면 빈 글, 차례는 언제나 기본 순서", () => {
  assert.equal(playable(fx).length, 32);
  assert.equal(chosen(fx, "").size, 32);
  assert.deepEqual([...chosen(fx, "Heart,Slide,없는 것")], ["Slide", "Heart"]);
  assert.equal(chosen(fx, "없는 것").size, 32, "아는 것이 하나도 없으면 전부 (바탕화면 변경기와 같다)");
  assert.equal(listText(fx, new Set(["Fade", "Slide"])), "Slide,Fade");
  assert.equal(listText(fx, chosen(fx, "")), "");
  assert.equal(listSummary(fx, mon("A", { fxList: "Slide,Heart", fxOrder: "Sequential" })), "32개 중 2개 · 차례대로");
  assert.equal(listSummary(fx, mon("A")), "전체 32개 · 섞어서");
  assert.equal(grouped(fx).reduce((a, g) => a + g.items.length, 0), 32, "무리에 빠진 효과가 없다");
});

test("길이와 장면", () => {
  assert.deepEqual([200, 800, 1000, 1250, 5000].map(secText), ["0.2", "0.8", "1", "1.3", "5"]);
  assert.deepEqual(["0.2", "1", "1.25", "5", "0.1", "5.1", "", "0.", "가"].map(msOf), [200, 1000, 1300, 5000, null, null, null, null, null]);
  assert.deepEqual([-5, 0, 400, 800, 9999].map((t) => frameAt(t, 800, 9)), [0, 0, 4, 8, 8]);
});

test("전환 효과도 고친 것만 보내고, '같은 설정'이면 모두에게", () => {
  const s: WallSettings = { interval: 600, sameForAll: false, align: true, bangju: true, autoStart: true, resume: true, resumeHold: true, gpu: true, gpuVideo: true, gameOne: false, flow: "Off", monitors: [mon("A"), mon("B", { fx: "Fade", fxDir: "Auto", ownInterval: 120 })] };
  let d = setMon(s, noDraft, "B", pickEffect(fx, s.monitors[1], "Heart"));
  assert.deepEqual(payload(setApp(s, d, { flow: "Left" })).settings, { flow: "Left", monitors: [{ id: "B", fx: "Heart" }] });
  d = setSame(s, noDraft, true, "A");
  assert.deepEqual(merged(s, d).monitors.map((m) => [m.fx, m.fxDir]), [["Slide", "Left"], ["Slide", "Left"]]);
  // 전환 효과를 모르는 6.11.0: 없는 값은 보내지 않는다
  const { flow: _f, ...app } = s;
  const old = { ...app, monitors: s.monitors.map(({ fx: _a, fxDir: _b, fxMs: _c, fxList: _d, fxOrder: _e, tileFx: _g, ...m }) => m) };
  d = setSame(old, noDraft, true, "A");
  assert.equal(edits(d), 2);
  assert.deepEqual(payload(d).settings, { sameForAll: true, monitors: [{ id: "B", folder: "D:\\A" }] });
});
