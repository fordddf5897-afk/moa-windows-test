// 완전히 종료하기 전에 물어볼 것 (lib/quit.ts)
import assert from "node:assert/strict";
import { test } from "node:test";
import { doings, isQuitKey, jobLine, type QuitState } from "../../src/lib/quit";

const none: QuitState = { jobs: [], held: [], playing: [], song: "", edits: 0 };

test("하던 일이 없으면 묻지 않는다", () => assert.deepEqual(doings(none), []));

test("방주에 맡긴 일: 계속되는 것과 다시 찾아야 하는 것", () => {
  const run = jobLine({ cmd: "convert.run", title: "파일 변환", done: 250, total: 1000 });
  assert.equal(run.what, "방주: 파일 변환 25%");
  assert.match(run.note, /끝까지/);
  const find = jobLine({ cmd: "dups.scan", title: "중복 찾기", done: 0, total: 0 });
  assert.equal(find.what, "방주: 중복 찾기");
  assert.match(find.note, /다시 찾아야/);
  assert.equal(jobLine({ cmd: "x", title: "일", done: 5, total: 5 }).what, "방주: 일 99%", "아직 하는 중이면 100%라고 하지 않는다");
});

test("여러 개를 차례로 하는 창이 있으면 그 줄이 대신 말한다", () => {
  const held = [{ what: "압축 보관 3개 중 1번째", note: "남은 2개는 시작하지 않아요.", cmd: "games.archive" }];
  const list = doings({ ...none, held, jobs: [{ cmd: "games.archive", title: "게임 압축 보관" }, { cmd: "usage.scan", title: "용량 계산" }] });
  assert.deepEqual(list.map((d) => d.what), ["압축 보관 3개 중 1번째", "방주: 용량 계산"]);
});

test("방주가 대답을 못 해도 일이 있다는 것은 말한다", () => {
  assert.equal(doings({ ...none, jobs: null }).length, 1);
  assert.equal(doings({ ...none, jobs: null, held: [{ what: "a", note: "b" }] }).length, 1);
});

test("잃는 것부터: 저장 안 한 설정 → 방주 → 게임 → 음악", () => {
  const list = doings({ jobs: [{ cmd: "convert.run", title: "파일 변환" }], held: [], playing: ["가", "나"], song: "노래", edits: 2 });
  assert.deepEqual(list.map((d) => d.what), ["저장하지 않은 바탕화면 설정 2개", "방주: 파일 변환", "게임: 가, 나", "음악: 노래"]);
});

test("Ctrl+Q 만 (한글 상태에서도)", () => {
  const k = (o: object) => isQuitKey({ ctrlKey: true, altKey: false, metaKey: false, shiftKey: false, code: "KeyQ", key: "q", ...o });
  assert.ok(k({}) && k({ key: "ㅂ" }) && k({ code: "" }));
  assert.ok(!k({ shiftKey: true }) && !k({ altKey: true }) && !k({ ctrlKey: false }) && !k({ code: "KeyW", key: "w" }));
});
