// 바탕화면 설정에서 고친 것 모으기 (lib/wallSettings.ts)
import assert from "node:assert/strict";
import { test } from "node:test";
import { badSec, daysText, edits, focusOf, layouts, merged, minuteOf, minuteText, noDraft, payload, problem, rebase, ruleText, setApp, setMon, setSame, splitSec } from "../../src/lib/wallSettings";
import type { WallSetMonitor, WallSettings } from "../../src/lib/types";

const mon = (id: string, x: Partial<WallSetMonitor> = {}): WallSetMonitor => ({ id, index: id.charCodeAt(0) - 64, name: id, width: 2560, height: 1440, x: 0, y: 0, source: "Folder", folder: "D:\\" + id, url: "", orientation: "Auto", order: "Random", layout: "Single", tileCount: 0, tileGap: 8, fit: "Crop", focus: "Center", background: "Blur", animate: true, sound: false, ownInterval: 0, ...x });
const base = (x: Partial<WallSettings> = {}): WallSettings => ({ interval: 600, sameForAll: false, align: true, bangju: true, autoStart: true, resume: true, resumeHold: true, gpu: true, gpuVideo: true, gameOne: false, monitors: [mon("A"), mon("B", { ownInterval: 120 }), mon("C")], ...x });

test("고친 것만 보내고, 원래대로 돌리면 고친 것이 아니다", () => {
  const s = base();
  let d = setMon(s, noDraft, "B", { fit: "Fit" });
  d = setApp(s, d, { interval: 900 });
  assert.equal(edits(d), 2);
  assert.deepEqual(payload(d), { settings: { interval: 900, monitors: [{ id: "B", fit: "Fit" }] }, base: "B" });
  assert.equal(merged(s, d).monitors[1].fit, "Fit");
  assert.equal(merged(s, d).monitors[0].fit, "Crop");
  d = setApp(s, setMon(s, d, "B", { fit: "Crop" }), { interval: 600 });
  assert.equal(edits(d), 0);
  assert.deepEqual(payload(d).settings, {});
  assert.deepEqual(noDraft, { app: {}, mons: {}, base: "" }, "처음 것은 그대로");
});

test("모든 모니터에 같은 설정: 지금 모니터의 것이 모두에게, 따로 정한 간격은 그대로", () => {
  const s = base();
  const one = setMon(s, noDraft, "C", { sound: true });
  const on = setSame(s, one, true, "A");
  assert.equal(on.base, "A");
  assert.deepEqual(merged(s, on).monitors.map((m) => [m.folder, m.sound, m.ownInterval]), [["D:\\A", false, 0], ["D:\\A", false, 120], ["D:\\A", false, 0]]);
  const more = setMon(s, on, "C", { fit: "Fit" });
  assert.ok(merged(s, more).monitors.every((m) => m.fit === "Fit"), "켠 동안에는 어느 모니터에서 고쳐도 모두");
  assert.equal(more.base, "A", "전환 효과·꾸미기는 켤 때 보던 모니터의 것");
  assert.deepEqual(setSame(s, on, false, "A").mons, one.mons, "바로 다시 끄면 켜기 전으로");
  assert.equal(edits(setSame(s, setSame(s, noDraft, true, "A"), false, "A")), 0);
  const was = base({ sameForAll: true, monitors: [mon("A"), mon("B", { folder: "D:\\A" })] });
  assert.equal(setMon(was, noDraft, "B", { fit: "Fit" }).base, "B");
  assert.equal(edits(setMon(was, noDraft, "B", { fit: "Fit" })), 1, "모니터가 여럿이어도 한 가지");
});

test("그사이 다른 곳에서 바뀌면: 고친 것은 그대로 얹고, 없어진 모니터와 이미 같아진 것은 뺀다", () => {
  const s = base();
  const d = setApp(s, setMon(s, setMon(s, noDraft, "B", { fit: "Fit" }), "C", { order: "Sequential" }), { interval: 900, align: false });
  const next = rebase(base({ interval: 900, bangju: false, monitors: [mon("A"), mon("B", { folder: "E:\\새 폴더" })] }), d);
  assert.deepEqual(next.app, { align: false });
  assert.deepEqual(next.mons, { B: { fit: "Fit" } });
});

test("간격", () => {
  assert.deepEqual([30, 90, 1800, 5400, 7200, 0].map(splitSec), [[30, 1], [90, 1], [30, 60], [90, 60], [2, 3600], [0, 1]]);
  assert.deepEqual([29, 30, 30.5, 604800, 604801, NaN].map(badSec), [true, false, true, false, true, true]);
  assert.equal(problem(base()), "");
  assert.match(problem(base({ interval: 5 })), /30초부터/);
  const own = base({ monitors: [mon("A"), mon("B", { ownInterval: 3 })] });
  assert.match(problem(own), /^2번 모니터/);
  assert.equal(problem({ ...own, sameForAll: true }), "", "같은 설정이면 따로 정한 간격은 안 쓴다");
});

test("보여줄 부분", () => {
  assert.deepEqual(["TopLeft", "center", "Bottom_Right", "50,0", "0,50", "100, 100"].map(focusOf), [0, 4, 8, 1, 3, 8]);
  assert.equal(focusOf("30,70"), "가로 30% · 세로 70%");
  assert.equal(focusOf("이상한 것"), 4);
});

test("예약과 이름", () => {
  assert.deepEqual([127, 31, 96, 1 | 4 | 64, 0].map(daysText), ["매일", "평일", "주말", "월·수·일", ""]);
  assert.deepEqual([0, 545, 1439].map(minuteText), ["00:00", "09:05", "23:59"]);
  assert.deepEqual(["9:05", "23:59", "24:00", "7:60", "", "abc"].map(minuteOf), [545, 1439, null, null, null, null]);
  assert.equal(ruleText({ days: 31, minute: 540, profile: "낮", on: true }), "평일 09:00 → 낮");
  assert.match(layouts({ width: 1440, height: 2560 })[1][1], /위아래로/);
});
