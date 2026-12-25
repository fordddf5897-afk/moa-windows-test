// 자동 분류 화면의 계산 (lib/rules.ts)
import assert from "node:assert/strict";
import { test } from "node:test";
import { autoLines, doneText, example, groupRows, moveRules, nextPicked, runLines, splitExt, splitWords, toRow, withDate } from "../../src/lib/rules";
import type { SortDone, SortGroup, SortRaw } from "../../src/lib/types";

const raw = (n: number, name: string, rule: number, size: number, to = "D:\\정리", clash = false): SortRaw => [n, `D:\\받은 것\\${name}`, size, null, rule, to, clash];
const rows = [raw(0, "나.exe", 0, 5, ""), raw(1, "다.jpg", 2, 30), raw(2, "가.jpg", 2, 10, "D:\\정리", true)].map(toRow);
const g = (rule: number, count: number, hold = false): SortGroup => ({ rule, name: `기준 ${rule}`, does: "", count, bytes: 0, hold });
const names = (r: { name: string }[]) => r.map((x) => x.name);

test("기준별 묶음: 순서는 기준의 순서, 정렬은 묶음 안에서", () => {
  assert.deepEqual([rows[0].folder, rows[0].name], ["D:\\받은 것", "나.exe"]);
  const at = (key: "name" | "size" | null, desc = false) => groupRows({ groups: [g(0, 1, true), g(2, 2)] }, rows, { key, desc }).map((x) => names(x.rows));
  assert.deepEqual(at(null), [["나.exe"], ["다.jpg", "가.jpg"]]);
  assert.deepEqual(at("name"), [["나.exe"], ["가.jpg", "다.jpg"]]);
  assert.deepEqual(at("size", true), [["나.exe"], ["다.jpg", "가.jpg"]]);
});

test("다시 미리 보면 새 파일은 골라 두고, 뺀 것은 뺀 채로 둔다", () => {
  const sel = new Set([rows[0].key]); // 다·가 는 뺐다
  const next = [rows[0], rows[1], toRow(raw(9, "새것.png", 2, 1))];
  assert.deepEqual([...nextPicked(next, rows, sel)], [rows[0].key, "d:\\받은 것\\새것.png"]);
  assert.equal(nextPicked(rows, [], new Set()).size, 3, "처음에는 모두");
});

test("물어보는 글과 끝난 글", () => {
  const l = runLines(rows, "45B");
  assert.equal(l[0], "파일 3개(45B)를 기준대로 옮길까요?");
  assert.ok(l.includes("그중 1개는 보관함으로 가요.") && l.some((x) => x.includes("겹치는 1개")));
  assert.ok(runLines([rows[0]], "5B").includes("모두 보관함으로 가요."));
  assert.equal(runLines([rows[1]], "5B").length, 2);
  const d: SortDone = { batch: "b", ok: 5, bytes: 10, asked: 6, held: 2, failed: [], failed_count: 1 };
  const s = (n: number) => `${n}B`;
  assert.deepEqual(doneText(d, s), ["5개(10B)를 옮겼어요.", "그중 2개는 보관함으로 갔어요. 옮기지 못한 것 1개."]);
  assert.deepEqual(doneText({ ...d, ok: 0, held: 0 }, s), ["아무것도 옮기지 않았어요.", "옮기지 못한 것 1개."]);
});

test("기준 순서 바꾸기: 여러 개를 골라도 서로의 순서는 그대로", () => {
  const r = ["a", "b", "c", "d"];
  assert.deepEqual(moveRules(r, [1, 2], -1), { rules: ["b", "c", "a", "d"], picked: [0, 1] });
  assert.deepEqual(moveRules(r, [2, 0], 1), { rules: ["b", "a", "d", "c"], picked: [1, 3] });
  assert.equal(moveRules(r, [0, 2], -1), null);
  assert.equal(moveRules(r, [3], 1), null);
  assert.equal(moveRules(r, [], 1), null);
  assert.deepEqual(r, ["a", "b", "c", "d"], "원래 목록은 그대로");
});

test("확장자·글자 나누기", () => {
  assert.deepEqual(splitExt(" .JPG, png;*.webp  heic,,jpg"), ["jpg", "png", "webp", "heic"]);
  assert.deepEqual(splitWords("스크린샷, 화면 캡처 ;,Screenshot"), ["스크린샷", "화면 캡처", "Screenshot"]);
});

test("날짜 폴더", () => {
  assert.equal(withDate("D:\\사진", "{year}-{month}"), "D:\\사진\\{year}-{month}");
  assert.equal(withDate("D:\\사진\\{year}-{month}", "{year}"), "D:\\사진\\{year}");
  assert.equal(withDate("D:\\사진\\{year}\\{month}", ""), "D:\\사진");
  assert.equal(withDate("D:\\", "{year}"), "D:\\{year}");
  assert.equal(withDate("D:\\{year}", ""), "D:\\");
  assert.equal(withDate("", "{year}"), "");
  assert.equal(example("D:\\사진\\{year}-{month}-{day}", new Date(2026, 0, 5)), "D:\\사진\\2026-01-05");
});

test("하루 한 번을 켜기 전에 알려 주는 것", () => {
  assert.equal(autoLines("07:30", 12, 100).length, 3);
  assert.ok(autoLines("07:30", 1200, 100).some((x) => x.includes("하나도 옮기지 않고")));
  assert.equal(autoLines("07:30", 1200, 0).length, 3, "0 = 제한 없음");
});
