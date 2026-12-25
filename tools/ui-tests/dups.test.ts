// 중복 찾기 화면의 계산 (lib/dups.ts · lib/dupMenu.ts)
import assert from "node:assert/strict";
import { test } from "node:test";
import { dupItems } from "../../src/lib/dupMenu";
import { arrange, holdLines, keepIn, lowest, openWith, pickable, pickedOf, safeKeys, toGroup, whatText, type DupOnly, type DupSort } from "../../src/lib/dups";
import { layout } from "../../src/lib/grid";
import type { DupArgs, DupGroupRaw, DupLevel, DupRaw } from "../../src/lib/types";

const f = (n: number, path: string, size: number, level: DupLevel, sim: string, why: string[] = []): DupRaw => [n, path, size, 0, level, sim, "", why];
const raw: DupGroupRaw[] = [
  { g: 1, what: "비슷한 이미지", kind: "image", similar: true, free: 150, files: [f(0, "D:\\사진\\b10.jpg", 200, "keep", "기준"), f(1, "D:\\백업\\b10.jpg", 100, "safe", "완전 같음"), f(2, "D:\\백업\\작은 것\\c.jpg", 50, "caution", "91%", ["유사도가 91%예요."])] },
  { g: 2, what: "그룹", kind: "other", similar: false, free: 900, files: [f(3, "D:\\게임\\file1.sav", 900, "keep", "기준"), f(4, "D:\\백업\\file1.sav", 900, "danger", "완전 같음", ["게임 세이브 파일로 보여요."])] },
  { g: 3, what: "비슷한 영상", kind: "video", similar: true, free: 400, files: [f(5, "D:\\사진\\b2.mp4", 500, "keep", "기준"), f(6, "D:\\백업2\\b2.mp4", 400, "safe", "98% · 소리 같음")] },
];
const groups = raw.map(toGroup);

test("거르기와 정렬", () => {
  const ids = (only: DupOnly, kind = "", sort: DupSort = "free", flip = false, hidden?: Set<string>) => arrange(groups, { only, kind, sort, flip, hidden }).map((g) => g.g);
  assert.deepEqual(ids("all"), [2, 3, 1], "늘어날 공간이 큰 것부터");
  assert.deepEqual([ids("all", "", "free", true), ids("all", "", "count"), ids("all", "", "name"), ids("all", "", "name", true)], [[1, 3, 2], [1, 2, 3], [3, 1, 2], [2, 1, 3]]);
  assert.deepEqual([ids("safe"), ids("look"), ids("same"), ids("similar")], [[3, 1], [2, 1], [2], [3, 1]]);
  assert.deepEqual([ids("all", "video"), ids("all", "", "sim"), ids("all", "", "free", false, new Set(["2"]))], [[3], [2, 3, 1], [3, 1]]);
  assert.deepEqual(groups.map(lowest), [91, 101, 98]);
});

test("처음에는 안전한 것만, 남길 파일은 고를 수 없고, 위험한 것은 한꺼번에 고르지 않는다", () => {
  assert.deepEqual(safeKeys(groups), ["1", "6"]);
  const by = new Map(groups.flatMap((g) => g.files.map((x) => [x.key, x] as const)));
  assert.deepEqual(pickable(by, ["0", "1", "2", "3", "4", "없음"]), { keys: ["1", "2"], danger: 1 });
  assert.deepEqual(pickedOf(groups, new Set(["0", "1", "4"])).map((x) => x.n), [1, 4], "남길 파일의 번호가 섞여도 뺀다");
  assert.deepEqual(pickedOf(arrange(groups, { only: "safe", kind: "", sort: "free", flip: false }), new Set(["1", "4"])).map((x) => x.n), [1], "안 보이는 것은 옮기지 않는다");
});

test("이 폴더의 것을 모두 남기기", () => {
  assert.deepEqual(keepIn(groups, "d:\\백업\\"), [1, 4], "묶음마다 하나씩, 이름만 비슷한 폴더는 아니다");
  assert.deepEqual(keepIn(groups, "D:\\사진"), [], "이미 남길 파일이 거기 있다");
});

test("확인 창에 보일 글", () => {
  const all = groups.flatMap((g) => g.files).filter((x) => x.level !== "keep");
  const l = holdLines(all, (n) => `${n}B`);
  assert.equal(l[0], "4개(1450B)를 보관함으로 옮길까요?");
  assert.ok(l[1].startsWith("안전 2개 · 주의 1개 · 위험 1개") && l.includes("위험: file1.sav — 게임 세이브 파일로 보여요.") && l.includes("주의 1개: 유사도가 91%예요.") && l.at(-1)!.includes("되돌릴"));
  assert.equal(holdLines([groups[0].files[1]], String).length, 3, "안전한 것뿐이면 짧게");
});

test("무엇을 찾았는지, 어떻게 열지", () => {
  const kinds: [string, string][] = [["image", "이미지"]];
  const a = { folders: ["D:\\사진"], kind: "image", compare: "similar", min_mb: 1, only: "" };
  assert.equal(whatText(a, kinds, 90), "D:\\사진 · 이미지 · 비슷한 것까지 (90%) · 1MB 이상");
  assert.equal(whatText({ ...a, compare: "exact", min_mb: 0, folders: ["a", "b"] }, kinds, 90), "폴더 2개 · 이미지 · 똑같은 파일만");
  assert.equal(whatText({ ...a, only: "D:\\사진\\b.jpg", compare: "exact" }, kinds, 90), "'b.jpg'와 같은 파일 · 똑같은 파일만");
  assert.deepEqual(["a.JPG", "b.heic", "c.mkv", "d.flac", "e.zip", "f"].map(openWith), ["photo", "photo", "video", "song", "", ""]);
});

test("오른쪽 클릭 메뉴에서 보내는 것", () => {
  const sent: DupArgs[] = [];
  const go = (w: DupArgs) => void sent.push(w);
  const one = dupItems(["D:\\사진\\여행\\a.jpg"], "image", ["D:\\사진", "E:\\"], go);
  assert.deepEqual(one.map((x) => x.label), ["이 사진과 같은 파일 찾기", "이 폴더에서 중복 찾기"]);
  one.forEach((x) => x.onClick());
  assert.deepEqual(sent, [{ folders: ["D:\\사진", "E:\\"], only: "D:\\사진\\여행\\a.jpg" }, { folders: ["D:\\사진\\여행"], kind: "image" }]);
  const many = dupItems(["D:\\a\\1.mp4", "D:\\a\\2.mp4", "D:\\b\\3.mp4"], "video", [], go);
  many[0].onClick();
  assert.equal(many[0].label, "선택한 것이 있는 폴더 2개에서 중복 찾기");
  assert.deepEqual(sent[2], { folders: ["D:\\a", "D:\\b"], kind: "video" });
});

test("칸의 그림 높이를 너비의 비율로", () => {
  const l = layout([{ key: "1", title: "가", items: [1, 2, 3] }], 640, { min: 200, gap: 20, ratio: 0.5, extra: 70, headH: 40 });
  assert.deepEqual([l.cols, l.cellW, l.cellH, l.height], [3, 200, 170, 210]);
});
