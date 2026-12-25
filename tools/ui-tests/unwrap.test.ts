// 하위 폴더 풀기 화면의 계산 (lib/unwrap.ts)
import assert from "node:assert/strict";
import { test } from "node:test";
import { aboutText, arrange, doneText, keepPicked, pickable, runLines, toRow } from "../../src/lib/unwrap";
import type { HoldLevel, UnwrapDone, UnwrapRaw } from "../../src/lib/types";

const raw = (n: number, name: string, files: number, size: number, one: HoldLevel = "ok", flat: HoldLevel = one, why = "이유"): UnwrapRaw => [n, name, `D:\\받은 것\\${name}`, files, 0, size, null, files, files + 1, { one: [one, one === "ok" ? [] : [why]], flat: [flat, flat === "ok" ? [] : [why]] }];
const rows = [raw(0, "나", 3, 30), raw(1, "가", 9, 10, "caution", "danger"), raw(2, "게임", 1, 50, "danger"), raw(3, "문서", 2, 5, "block")].map(toRow);
const by = new Map(rows.map((r) => [r.key, r]));
const keys = rows.map((r) => r.key);
const names = (ks: Iterable<string>) => [...ks].map((k) => by.get(k)!.name);

test("한꺼번에 고르면 위험한 것은 빼고, 하나만 누르면 고를 수 있다", () => {
  const p = pickable(by, keys, "one");
  assert.deepEqual([names(p.keys), p.danger], [["나", "가"], 1]);
  assert.deepEqual([names(pickable(by, keys, "flat").keys), pickable(by, keys, "flat").danger], [["나"], 2]);
  assert.deepEqual(names(pickable(by, [keys[2]], "one").keys), ["게임"]);
  assert.deepEqual(pickable(by, [keys[3]], "one").keys, [], "못 푸는 것은 하나씩도 안 된다");
});

test("방식을 바꾸면 이제 위험해진 것은 선택에서 빠진다", () => {
  const sel = new Set(keys.slice(0, 3));
  assert.deepEqual(names(keepPicked(rows, sel, "flat", "one")), ["나", "게임"], "하나씩 골랐던 위험한 것은 그대로");
  assert.deepEqual(names(keepPicked(rows, new Set([...sel, "없는 것", keys[3]]), "one")), ["나", "가", "게임"]);
});

test("정렬", () => {
  const n = (k: "name" | "files" | "size" | "level" | null, desc = false) => arrange(rows, { key: k, desc }, "one").map((r) => r.name);
  assert.deepEqual([n(null), n("name"), n("size", true), n("level", true)], [["나", "가", "게임", "문서"], ["가", "게임", "나", "문서"], ["게임", "나", "가", "문서"], ["문서", "게임", "가", "나"]]);
});

test("물어보는 글과 끝난 글", () => {
  const lines = runLines([rows[0], rows[1], rows[2]], "one", { moves: 1300, renamed: 2 }, "D:\\받은 것\\");
  assert.equal(lines[0], "하위 폴더 3개 안의 1,300개를 '받은 것' 폴더로 꺼낼까요?");
  assert.ok(lines.includes("위험: 게임 — 이유") && lines.indexOf("위험: 게임 — 이유") < lines.indexOf("주의: 가 — 이유"));
  assert.ok(runLines([rows[0]], "flat", { moves: 0, renamed: 0 }, "D:\\")[0].startsWith("비어 있는 하위 폴더 1개"));
  assert.ok(!runLines([rows[0]], "one", { moves: 1, renamed: 0 }, "D:\\").some((x) => x.includes("(1)")));
  const d: UnwrapDone = { batch: "b", ok: 5, bytes: 10, folders: 2, asked: 2, renamed: 1, failed: [], failed_count: 0, left: [], left_count: 0 };
  const s = (n: number) => `${n}B`;
  assert.deepEqual(doneText(d, s), ["5개(10B)를 꺼냈어요.", "빈 폴더 2개는 보관함으로 옮겼어요. 이름이 겹쳐서 바꾼 것 1개."]);
  assert.deepEqual(doneText({ ...d, ok: 0, renamed: 0 }, s), ["빈 폴더 2개를 보관함으로 옮겼어요.", ""]);
  assert.equal(aboutText({ skipped_count: 1, errors: 0 }, 0), "풀 하위 폴더가 없어요 · 건너뛴 폴더 1개 (숨김·바로가기·손대지 않을 폴더)");
});
