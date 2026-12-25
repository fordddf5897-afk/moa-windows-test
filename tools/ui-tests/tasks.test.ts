// 작업 관리 화면의 계산 (lib/tasks.ts)
import assert from "node:assert/strict";
import { test } from "node:test";
import { endLines, endSummary, failLines, filterRows, groupTasks, keepOrder, kindOf, mergeEnd, sortRows, sortStartup, startupLines, stateText } from "../../src/lib/tasks";
import type { StartupRow, TaskEnd, TaskRow } from "../../src/lib/types";

const row = (name: string, o: Partial<TaskRow> = {}): TaskRow => ({ key: name, name, exe: `${name}.exe`, path: "", desc: "", safety: "app", mem: 1, cpu: 0, count: 1, windows: 0, hung: false, unneeded: false, startup: "", lock: "", ...o });
const rows = [row("크롬", { mem: 60, windows: 2 }), row("svchost", { mem: 30, safety: "core", lock: "핵심" }), row("메모장", { mem: 5, windows: 1, desc: "글 쓰기" }), row("카톡", { mem: 10, unneeded: true })];
const names = (r: TaskRow[]) => r.map((x) => x.name);
const end = (o: Partial<TaskEnd> = {}): TaskEnd => ({ closed: [], failed: [], again: [], again_text: "", left: [], blocked: [], admin: false, ...o });

test("거르고 늘어놓기", () => {
  assert.deepEqual(names(sortRows(rows, "mem", true)), ["크롬", "svchost", "카톡", "메모장"]);
  assert.deepEqual(names(sortRows(rows, "safety", false)), ["크롬", "카톡", "메모장", "svchost"], "끝내도 되는 것부터, 같으면 메모리 큰 순서");
  assert.deepEqual(names(filterRows(rows, "app", "")), ["크롬", "메모장"]);
  assert.deepEqual(names(filterRows(rows, "back", "")), ["카톡"]);
  assert.deepEqual(names(filterRows(rows, "windows", "")), ["svchost"]);
  assert.deepEqual(names(filterRows(rows, "unneeded", "")), ["카톡"]);
  assert.deepEqual(names(filterRows(rows, "all", " 글 ")), ["메모장"], "하는 일에서도 찾는다");
});

test("앱 · 백그라운드 · 윈도우로 묶기", () => {
  const g = groupTasks(sortRows(rows, "mem", true));
  assert.deepEqual(g.map((x) => [x.kind, x.mem, names(x.rows)]), [["app", 65, ["크롬", "메모장"]], ["back", 10, ["카톡"]], ["windows", 30, ["svchost"]]]);
  assert.deepEqual(groupTasks([rows[3]]).map((x) => x.label), ["백그라운드 프로세스"], "빈 묶음은 보이지 않는다");
  // 방주가 알려 준 것이 먼저: 창은 있지만 바탕화면뿐인 탐색기
  assert.equal(kindOf(row("탐색기", { windows: 3, safety: "windows", kind: "windows" })), "windows");
  assert.equal(kindOf(row("메모장", { windows: 1, safety: "windows" })), "app");
});

test("새로 받아도 보던 순서를 지키고, 꺼진 것은 빼고 새로 켜진 것은 뒤에", () => {
  const next = [row("새것", { mem: 99 }), row("카톡", { mem: 80 }), rows[0]];
  assert.deepEqual(names(keepOrder(next, ["크롬", "svchost", "카톡"])), ["크롬", "카톡", "새것"]);
});

test("끝내기 전에 묻는 말", () => {
  const l = endLines([rows[0], rows[3]], (n) => `${n}MB`);
  assert.deepEqual(l.slice(0, 3), ["2개를 끝낼까요?", "크롬 · 60MB", "카톡 · 10MB"]);
  assert.ok(l.some((x) => x.includes("먼저 '닫기'")) && l.some((x) => x.includes("바로 끝내요")));
  assert.ok(!endLines([rows[0]], String).some((x) => x.includes("바로 끝내요")), "창이 있는 것만이면 바로 끝낸다는 말을 하지 않는다");
  assert.ok(endLines([row("x", { safety: "windows" })], String).some((x) => x.includes("윈도우 기능")));
});

test("끝낸 뒤의 말, 강제로 끝낸 결과 이어 붙이기", () => {
  assert.equal(endSummary(end({ closed: ["가"] })), "가: 끝냈어요.");
  assert.equal(endSummary(end({ closed: ["가", "나", "다", "라"] })), "가, 나, 다 외 1개를 끝냈어요.");
  assert.equal(endSummary(end()), "이미 꺼져 있었어요.");
  const a = end({ closed: ["가"], failed: [{ key: "x", name: "엑스", why: "권한이 없어요" }], left: [{ key: "m", name: "메모장" }], admin: true });
  assert.equal(endSummary(a), "가: 끝냈어요. 끝내지 못한 것 2개");
  const b = mergeEnd(a, end({ closed: ["메모장"] }));
  assert.equal(endSummary(b), "가, 메모장: 끝냈어요. 끝내지 못한 것 1개");
  assert.ok(failLines(b)[0].startsWith("엑스 — 권한") && failLines(b).some((x) => x.includes("관리자 권한")) && !failLines(b).some((x) => x.includes("메모장")));
});

test("시작할 때 켜지는 프로그램", () => {
  const s = (name: string, o: Partial<StartupRow>): StartupRow => ({ id: name, name, desc: "", path: "", command: "", where: "", on: true, running: false, again: false, lock: "", ...o });
  const all = [s("나", { on: false }), s("가", {}), s("다", { again: true })];
  assert.deepEqual(sortStartup(all, "state", false).map((r) => [r.name, stateText(r)]), [["다", "다시 켜짐"], ["가", "켜짐"], ["나", "꺼 둠"]]);
  assert.ok(startupLines(all, false)[0].endsWith("안 켜지게 할까요?") && startupLines(all, true)[0].includes("다시 켜지게"));
});
