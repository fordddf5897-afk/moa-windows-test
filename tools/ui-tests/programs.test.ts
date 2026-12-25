// 프로그램 지우기 화면의 계산 (lib/programs.ts)
import assert from "node:assert/strict";
import { test } from "node:test";
import { filterPrograms, orphanLines, orphanLock, programLock, sortOrphans, sortPrograms, sortTraces, traceKeys, traceLines, traceSummary } from "../../src/lib/programs";
import type { OrphanRow, ProgramRow, TraceRow } from "../../src/lib/types";

const prog = (name: string, o: Partial<ProgramRow> = {}): ProgramRow => ({
  key: name, name, version: "1", publisher: "회사", install_dir: "", size: 1, install_date: "2026-01-01", tags: [], notes: [], protect: "", can_remove: true, how: "", sure: false,
  scope: "64", hidden: false, icon: "", stale: false, game: false, ...o,
});
const rows = [
  prog("나", { size: 50 }), prog("가", { size: 5, tags: ["백신"], protect: "caution", publisher: "보안" }), prog("드라이버", { protect: "block", notes: ["지우면 안 돼요"] }),
  prog("업데이트", { hidden: true }), prog("옛 구성요소", { hidden: true, can_remove: false, stale: true }), prog("게임", { game: true, size: 900 }), prog("제거 못 함", { can_remove: false }),
];
const names = (r: { name: string }[]) => r.map((x) => x.name);

test("프로그램 거르고 늘어놓기", () => {
  assert.deepEqual(names(filterPrograms(rows, "all", false, "")), ["나", "가", "드라이버", "게임", "제거 못 함"]);
  assert.equal(filterPrograms(rows, "all", true, "").length, rows.length);
  assert.deepEqual(names(filterPrograms(rows, "stale", false, "")), ["옛 구성요소"], "이름만 남은 것은 숨긴 것이어도 보여 준다");
  assert.deepEqual(names(filterPrograms(rows, "care", false, "")), ["가"]);
  assert.deepEqual(names(filterPrograms(rows, "game", false, "")), ["게임"]);
  assert.deepEqual(names(filterPrograms(rows, "all", false, " 보안 ")), ["가"], "게시자로도");
  assert.deepEqual(names(sortPrograms(rows, "size", true)).slice(0, 3), ["게임", "나", "가"]);
  assert.equal(sortPrograms(rows, "name", false)[0].name, "가");
});

test("고를 수 없는 프로그램과 이유", () => {
  assert.equal(programLock(rows[0]), "");
  assert.equal(programLock(rows[1]), "", "조심할 것은 고를 수 있다 (방주 확인 창이 설명을 보여 준다)");
  assert.equal(programLock(rows[2]), "지우면 안 돼요");
  assert.ok(programLock(rows[6]).includes("제거 프로그램이"));
  assert.equal(programLock(rows[4]), "", "이름만 남은 것은 이름을 지울 수 있다");
});

const orphan = (name: string, o: Partial<OrphanRow> = {}): OrphanRow => ({ id: 1, name, path: `C:\\${name}`, area: "ProgramData", size: 10, files: 1, mtime: 1, has_exe: false, save_hint: "", notes: [], level: "ok", reasons: [], needs_admin: false, ...o });
test("남은 폴더: 잠긴 이유와 묻는 말", () => {
  const save = orphan("겨울", { save_hint: "세이브", size: 1 });
  const recent = orphan("도구", { notes: ["최근 30일 안에 바뀐 파일이 있어요"], level: "danger", reasons: ["깔려 있는 폴더예요."] });
  assert.ok(orphanLock(orphan("x", { level: "block", reasons: ["켜져 있어요"] })) === "켜져 있어요" && orphanLock(orphan("x", { needs_admin: true })).includes("관리자") && !orphanLock(save));
  const l = orphanLines([save, recent], (n) => `${n}B`);
  assert.equal(l[0], "폴더 2개(11B)를 보관함으로 옮길까요?");
  assert.ok(l.some((x) => x.includes("세이브") && x.includes("겨울")) && l.some((x) => x.includes("30일") && x.includes("도구")) && l.some((x) => x.includes("깔려 있는")) && l.at(-1)!.includes("되돌릴"));
  assert.deepEqual(names(sortOrphans([recent, save], "save", false)), ["겨울", "도구"]);
});

const trace = (id: number, confidence: TraceRow["confidence"], o: Partial<TraceRow> = {}): TraceRow => ({ id, path: `HKCU\\${id}`, keys: [], what: "software", what_label: "설정", name: `이름${id}`, confidence, confidence_label: "", reason: "", save: false, needs_admin: false, checked: false, ...o });
test("남은 레지스트리: 고르기·묻는 말·요약", () => {
  const t = [trace(1, "low"), trace(2, "high"), trace(3, "medium", { save: true }), trace(4, "high", { needs_admin: true })];
  assert.deepEqual([...traceKeys(t, "high")], ["2"], "관리자 권한이 있어야 하는 것은 고르지 않는다");
  assert.deepEqual([...traceKeys(t, "medium")].sort(), ["2", "3"]);
  assert.deepEqual(sortTraces(t, "confidence", false).map((x) => x.id), [2, 4, 3, 1]);
  const l = traceLines(t, ["그 프로그램"]);
  assert.ok(l[0].includes("4개") && l.some((x) => x.includes("그 프로그램") && x.includes("깔려")) && l.some((x) => x.includes("이름 일부")) && l.some((x) => x.includes("게임 설정")));
  assert.equal(traceLines([t[1]], []).length, 3);
  assert.ok(traceSummary(0, 0, true, []).includes("깨끗해요") && traceSummary(0, 0, false, []).includes("원래 이름"));
  assert.ok(traceSummary(5, 2, true, []).includes("2개만 미리") && traceSummary(5, 0, true, []).includes("확실한 것은 없어요") && traceSummary(5, 0, false, ["x"]).includes("하나도 미리"));
});
