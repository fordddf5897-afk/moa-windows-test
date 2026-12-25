// 사진 고르기 화면의 계산 (lib/photoPick.ts)
import assert from "node:assert/strict";
import { test } from "node:test";
import { arrange, firstKeys, holdLines, joinGroups, percents, pickedOf, pickItem, sharpPart, tripGaps, tripGapText, whereText, type PickSort } from "../../src/lib/photoPick";
import type { PickArgs, PickGroupRaw, PickRaw } from "../../src/lib/types";

const f = (n: number, path: string, size: number, keep: boolean, first: boolean, time: number, sharp = 100): PickRaw => [n, path, size, 0, keep, first, "", "", "", time, 400, 300, sharp];
const g = (id: number, title: string, files: PickRaw[], count = files.length): PickGroupRaw => ({ g: id, title, tip: "", folder: "", away: false, count, free: 0, files });
const groups = joinGroups([
  [g(0, "나", [f(0, "D:\\사진\\a.jpg", 10, false, true, 100, 50), f(1, "D:\\사진\\b.jpg", 20, true, false, 101, 200)]), g(1, "가", [f(2, "D:\\c.jpg", 500, false, false, 900)], 3)],
  [g(1, "가", [f(3, "D:\\d.jpg", 1, false, true, 901), f(4, "D:\\e.jpg", 1, false, false, 902)], 3), g(2, "다", [f(5, "D:\\f.jpg", 5, false, true, 500)])],
]);

test("나눠 받은 큰 묶음을 잇는다", () => {
  assert.deepEqual(groups.map((x) => x.files.map((p) => p.n)), [[0, 1], [2, 3, 4], [5]]);
  assert.deepEqual([groups[0].files[0].name, groups[0].files[0].folder, groups[1].count], ["a.jpg", "D:\\사진", 3]);
});

test("처음에는 방주가 골라 둔 것만, ★ 남길 사진은 고를 수 없다", () => {
  assert.deepEqual(firstKeys(groups), ["0", "3", "5"]);
  assert.deepEqual(pickedOf(groups, new Set(["0", "1", "2", "9"])).map((x) => x.n), [0, 2]);
  assert.deepEqual([sharpPart(groups[0].files[0], groups[0]), sharpPart(groups[0].files[1], groups[0])], [25, 100]);
});

test("정렬과 숨기기", () => {
  const ids = (s: PickSort, flip = false, hidden: string[] = []) => arrange(groups, s, flip, new Set(hidden)).map((x) => x.g);
  assert.deepEqual([ids(""), ids("", true), ids("time"), ids("time", true)], [[0, 1, 2], [2, 1, 0], [1, 2, 0], [0, 2, 1]]);
  assert.deepEqual([ids("count"), ids("size"), ids("name"), ids("name", true), ids("", false, ["2"])], [[1, 0, 2], [1, 0, 2], [1, 0, 2], [2, 0, 1], [0, 2]]);
  assert.deepEqual(groups.map((x) => x.g), [0, 1, 2], "원래 목록은 그대로");
});

test("확인 창에 보일 글", () => {
  const all = groups.flatMap((x) => x.files).filter((x) => !x.keep);
  const l = holdLines("similar", all, groups, (n) => `${n}B`);
  assert.equal(l[0], "묶음 3개에서 사진 5장(517B)을 보관함으로 옮길까요?");
  assert.ok(l[1].includes("★") && l.at(-1)!.includes("되돌릴"));
  assert.ok(holdLines("trips", all, groups, String)[1].startsWith("묶음 1개는 사진이 모두"));
  assert.equal(holdLines("fail", all, groups, String).length, 2);
});

test("고를 것의 글", () => {
  assert.deepEqual([tripGapText(24), tripGapText(30), tripGaps(30)], ["하루 넘게 비면", "30시간 넘게 비면", [6, 12, 24, 30, 48, 72, 168]]);
  assert.deepEqual(percents([70, 80], 75), [70, 75, 80]);
  assert.equal(whereText({ folder: "D:\\사진", subfolders: true }), "D:\\사진 · 하위 폴더까지");
  const sent: PickArgs[] = [];
  pickItem("D:\\사진", (w) => sent.push(w)).onClick!();
  assert.deepEqual(sent, [{ folder: "D:\\사진" }]);
});
