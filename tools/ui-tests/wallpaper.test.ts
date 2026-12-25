// 바탕화면 탭과 홈 위젯의 말 (lib/wallpaper.ts)
import assert from "node:assert/strict";
import { test } from "node:test";
import { clock, everyText, fitBox, hideLines, holdText, leftText, monitorHoldText, photoName, photosText, sortedMonitors, strongest, widgetText } from "../../src/lib/wallpaper";
import type { WallHold, WallMonitor, WallpaperState, WallStatus } from "../../src/lib/types";

const now = new Date("2026-12-25T15:00:00");
const mon = (index: number, x: Partial<WallMonitor> = {}): WallMonitor => ({ index, id: "M" + index, width: 2560, height: 1440, nextChange: null, held: null, photos: [], ...x });
const hold = (by: string, kind: "pause" | "dnd", until: string | null = null, monitor: number | null = null): WallHold => ({ by, kind, until, monitor });
const state = (s: Partial<WallStatus>, resting = false): WallpaperState => ({ connected: true, version: "6.11.0", dir: "", installed: true, error: null, resting, canSet: true, status: { paused: false, pausedUntil: null, dnd: false, profile: "", busy: false, nextChange: null, monitors: [], holds: [], ...s } });

test("시각과 남은 시간", () => {
  assert.equal(clock("2026-12-25T15:30:00", now), "15:30");
  assert.equal(clock("2026-12-26T03:00:00", now), "내일 03:00");
  assert.equal(clock("2027-01-01T09:05:00", now), "1월 1일 09:05");
  assert.equal(clock("이상한 것", now), "");
  assert.equal(leftText("2026-12-25T15:00:24", now), "0:24");
  assert.equal(leftText("2026-12-25T16:05:00", now), "1:05:00");
  assert.equal(leftText("2026-12-25T14:59:59", now), "곧");
  assert.equal(leftText(null, now), "");
  assert.equal(leftText("2026-12-25T15:00:10", new Date(now.getTime() + 500)), "0:10", "0.5초 지났어도 한 칸 먼저 줄지 않는다");
  assert.deepEqual([30, 60, 90, 5400, 86400, 0, null].map(everyText), ["30초마다", "1분마다", "1분 30초마다", "1시간 30분마다", "24시간마다", "", ""]);
});

test("누가 멈췄는지: 방해 금지 먼저, 더 오래가는 것, 같으면 사람 것", () => {
  const soon = "2026-12-25T15:30:00";
  assert.equal(strongest([hold("user", "pause"), hold("moa", "dnd", soon)])!.by, "moa");
  assert.equal(strongest([hold("moa", "dnd", soon), hold("user", "dnd", "2026-12-25T16:00:00")])!.by, "user");
  assert.equal(strongest([hold("moa", "dnd"), hold("user", "dnd")])!.by, "user");
  assert.equal(strongest([]), null);
});

test("멈춤을 알려 주는 말", () => {
  assert.equal(holdText(state({}), now), null);
  assert.equal(holdText(state({ paused: true, dnd: true, holds: [hold("moa", "dnd")] }, true), now), "모아에서 켠 게임을 하는 동안 쉬고 있어요");
  assert.equal(holdText(state({ paused: true, dnd: true, holds: [hold("moa", "dnd"), hold("user", "dnd")] }, true), now), "방해 금지 중 (다시 켤 때까지)", "사람이 멈춘 것이 있으면 게임이 끝나도 멈춰 있으니 그것을 말한다");
  assert.equal(holdText(state({ paused: true, pausedUntil: "2026-12-25T15:30:00", holds: [hold("user", "pause", "2026-12-25T15:30:00")] }), now), "사진 바꾸기 멈춤 (15:30까지)");
  assert.equal(holdText(state({ paused: true, dnd: true, holds: [hold("aihub", "dnd"), hold("user", "dnd", null, 2)] }), now), "방해 금지 중 (AI 올인원 · 다시 켤 때까지)");
  assert.equal(monitorHoldText(mon(2, { held: "dnd", heldUntil: "2026-12-26T03:00:00", heldBy: "user" }), now), "이 모니터만 방해 금지 (내일 03:00까지)");
  assert.equal(monitorHoldText(mon(2, { held: "pause", heldBy: "모르는 것" }), now), "이 모니터만 멈춤 (모르는 것 · 다시 켤 때까지)");
  assert.equal(monitorHoldText(mon(2), now), null);
});

test("위젯 한 줄", () => {
  const m = [mon(1, { nextChange: "2026-12-25T15:01:00" }), mon(2, { nextChange: "2026-12-25T15:00:20" }), mon(3, { held: "pause", nextChange: "2026-12-25T15:00:05" })];
  assert.equal(widgetText(state({ monitors: m }), now), "다음 화면까지 0:20 · 3번 멈춤", "멈춘 모니터의 시각은 세지 않는다");
  assert.equal(widgetText(state({ monitors: m, busy: true }), now), "바꾸는 중…");
  assert.equal(widgetText(state({ monitors: [mon(1)], nextChange: "2026-12-25T14:00:00" }), now), "곧 바뀌어요");
  assert.equal(widgetText(state({ monitors: [mon(1)] }), now), "자동으로 바꾸지 않아요");
  assert.equal(widgetText(state({ monitors: [mon(1, { held: "dnd" })] }), now), "1번 모니터 멈춤");
  assert.equal(widgetText({ ...state({}), status: null }, now), "");
});

test("사진 이름과 다시 안 보기", () => {
  assert.equal(photoName("D:\\배경\\호수.jpg"), "호수.jpg");
  assert.equal(photoName("D:\\배경 & 100%\\사진 #1 [a].jpg"), "사진 #1 [a].jpg");
  assert.equal(photoName("https://a.b/c/%EA%B3%A8%EB%AA%A9.jpg?w=2#x"), "골목.jpg");
  assert.equal(photoName("https://a.b/%E0%A4%A.jpg"), "%E0%A4%A.jpg", "깨진 주소도 그대로");
  assert.equal(photosText(mon(1, { photos: ["D:\\a.jpg", "D:\\b.jpg", "D:\\c.jpg"] })), "a.jpg 외 2장");
  assert.equal(photosText(mon(1)), "아직 바꾼 적이 없어요");
  assert.match(hideLines(mon(2, { photos: ["D:\\a.jpg", "D:\\b.jpg"] }))[0], /^2번 모니터에 지금 나오는 사진 2장을/);
  assert.match(hideLines(mon(2, { photos: ["D:\\a.jpg"] }))[0], /^'a\.jpg'을\(를\)/);
});

test("그림 크기와 차례", () => {
  assert.deepEqual(fitBox({ width: 3840, height: 2160 }, 230, 180), { width: 230, height: 129 });
  assert.deepEqual(fitBox({ width: 1440, height: 2560 }, 230, 180), { width: 101, height: 180 });
  assert.deepEqual(fitBox({ width: 0, height: 0 }, 160, 90), { width: 160, height: 90 });
  assert.deepEqual(sortedMonitors(state({ monitors: [mon(3), mon(1), mon(2)] }).status).map((m) => m.index), [1, 2, 3]);
  assert.deepEqual(sortedMonitors(null), []);
});
