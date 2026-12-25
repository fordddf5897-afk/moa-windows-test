// 완전히 종료하기 전에 물어볼 것 (lib/quit.ts)
import assert from "node:assert/strict";
import { test } from "node:test";
import { comboOf, openKeyProblem, quitKeyProblem, sameKey } from "../../src/lib/hotkey";
import { doings, jobLine, quitKeyOf, type QuitState } from "../../src/lib/quit";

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

test("여는 단축키와 종료 단축키가 같으면 종료 단축키라고 안내하지 않는다", () => {
  const of = (hotkey: string, quitHotkey = "Ctrl+Shift+Q") => quitKeyOf({ hotkey, quitHotkey });
  assert.deepEqual([of("Alt+Space"), of("Ctrl+Q"), of("ctrl + shift+q"), of("Ctrl+Q", "Ctrl+Q")], ["Ctrl+Shift+Q", "Ctrl+Shift+Q", "", ""]);
});

const press = (o: object) => comboOf({ ctrlKey: false, altKey: false, metaKey: false, shiftKey: false, code: "", key: "", ...o });
test("누른 키를 단축키 글로 (한글 상태에서도, 자리 없이 글자만 와도)", () => {
  const cs = { ctrlKey: true, shiftKey: true };
  assert.equal(press({ ...cs, code: "KeyQ", key: "ㅃ" }), "Ctrl+Shift+Q");
  assert.equal(press({ ...cs, key: "q" }), "Ctrl+Shift+Q");
  assert.equal(press({ ctrlKey: true, altKey: true, code: "Digit0", key: "0" }), "Ctrl+Alt+0");
  assert.equal(press({ ...cs, code: "ShiftLeft", key: "Shift" }), null, "아직 누르는 중");
  assert.ok(sameKey("Shift+Ctrl+Q", "ctrl+shift+q") && !sameKey("Ctrl+Q", "Ctrl+Shift+Q") && !sameKey("", ""));
});

test("종료 단축키로 쓸 수 없는 것", () => {
  const why = (k: string) => quitKeyProblem(k, "Ctrl+Q");
  for (const k of ["Ctrl+Shift+Q", "Ctrl+Alt+X", "Alt+Q", "Ctrl+F12", "Ctrl+Shift+F"]) assert.equal(why(k), "", k);
  for (const k of ["F12", "Shift+Q", "Super+Q", "Ctrl+Super+Q"]) assert.match(why(k), /함께/, k);
  for (const k of ["Ctrl+C", "Ctrl+1", "Ctrl+Tab", "Ctrl+Shift+Tab", "Alt+F4", "Ctrl+F"]) assert.match(why(k), /이미 쓰는/, k);
  assert.match(why("Ctrl+Q"), /열기 단축키와 같아요/);
  assert.match(openKeyProblem("Ctrl+Shift+Q", "Ctrl+Shift+Q"), /종료 단축키와 같아요/);
  assert.equal(openKeyProblem("Alt+Space", "Ctrl+Shift+Q"), "");
});
