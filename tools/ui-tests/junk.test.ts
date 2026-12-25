// 찌꺼기·깨진 파일 화면의 계산 (lib/junk.ts)
import assert from "node:assert/strict";
import { test } from "node:test";
import { aboutText, fixLines, groupRows, holdLines, missingTools, split, sureKeys, toRow } from "../../src/lib/junk";
import type { JunkAbout, JunkKind, JunkRaw } from "../../src/lib/types";

const raw: JunkRaw[] = [
  [0, "zero", "D:\\받은 것\\b10.mp4", false, 0, "2026-12-01T10:00:00", "내용이 비어 있음", true, ""],
  [1, "zero", "D:\\받은 것\\b2.mp4", false, 0, null, "내용이 비어 있음", false, ""],
  [2, "wrong_ext", "D:\\산책.png", false, 300, "2026-12-02T10:00:00", "실제 형식은 JPG 사진이에요", true, "산책.jpg"],
  [3, "wrong_ext", "D:\\강의.mp4", false, 40, "2026-12-03T10:00:00", "내용이 웹페이지예요", false, ""],
  [4, "empty_dir", "D:\\받은 것\\빈 것", true, 0, null, "비어 있음", true, ""],
];
const rows = raw.map(toRow);
const order: JunkKind[] = ["empty_dir", "zero", "partial", "wrong_ext"];

test("받은 줄을 종류별로 묶고 그 안에서만 정렬한다", () => {
  assert.deepEqual([rows[0].name, rows[0].folder, rows[1].mtime], ["b10.mp4", "D:\\받은 것", ""]);
  const names = (key: "name" | "size" | null, desc = false) => groupRows(rows, order, { key, desc }).map((g) => [g.kind, g.rows.map((r) => r.name), g.size]);
  assert.deepEqual(names(null), [["empty_dir", ["빈 것"], 0], ["zero", ["b10.mp4", "b2.mp4"], 0], ["wrong_ext", ["산책.png", "강의.mp4"], 340]]);
  assert.deepEqual(names("name")[1][1], ["b2.mp4", "b10.mp4"], "이름 속 숫자는 크기대로");
  assert.deepEqual(names("size", true)[2][1], ["산책.png", "강의.mp4"]);
});

test("확실한 것만 처음에 고르고, 고칠 것과 옮길 것을 나눈다", () => {
  const sure = sureKeys(rows);
  assert.deepEqual([...sure], ["0", "2", "4"]);
  const two = split(rows, new Set(rows.map((r) => r.key)));
  assert.deepEqual([two.fix.map((r) => r.n), two.hold.map((r) => r.n)], [[2], [0, 1, 3, 4]], "확장자만 안 맞는 멀쩡한 파일은 보관함으로 가지 않는다");
});

test("확인 창에 보일 글", () => {
  const h = holdLines(split(rows, new Set(["0", "1", "4"])).hold, (n) => `${n}B`);
  assert.equal(h[0], "3개(0B)를 보관함으로 옮길까요?");
  assert.ok(h.some((x) => x.includes("빈 폴더가 1개")) && h.some((x) => x.includes("'주의'로 표시된 것이 1개")) && h[h.length - 1].includes("되돌릴"));
  const many = Array.from({ length: 9 }, (_, i) => ({ ...rows[2], n: i, key: String(i) }));
  const f = fixLines(many);
  assert.deepEqual([f[0], f[1], f[7]], ["9개의 확장자를 실제 형식에 맞게 고칠까요?", "산책.png → 산책.jpg", "… 외 3개"]);
});

test("얼마나 봤는지, 도구가 없는지", () => {
  const a: JunkAbout = { dirs: 3, files: 1200, images: 40, archives: 2, videos: 0, locked: 1, skipped: 0, skipped_dirs: [], notes: [], errors: 0 };
  assert.equal(aboutText(a, 5), "폴더 3개 · 파일 1,200개를 봤어요 · 찾은 것 5개 · 사진 40개·압축파일 2개를 열어 확인 · 암호가 걸려 확인하지 못한 압축파일 1개");
  assert.equal(aboutText({ ...a, images: 0, archives: 0, locked: 0 }, 0), "폴더 3개 · 파일 1,200개를 봤어요");
  assert.deepEqual(missingTools(new Set<JunkKind>(["broken_archive", "zero"]), { seven_zip: false, ffmpeg: false }).length, 1);
  assert.deepEqual(missingTools(new Set<JunkKind>(["broken_image"]), { seven_zip: false, ffmpeg: false }), []);
});
