// 탭 순서·숨기기·단축키 (lib/tabs.ts)
import assert from "node:assert/strict";
import { test } from "node:test";
import { BASE_TABS, canHide, moveTab, orderTabs, renamedTab, shownTabs, stepTab, tabKey, tabName } from "../../src/lib/tabs";

test("순서: 정한 대로, 지운 것은 건너뛰고 새 탭은 원래 자리 옆에", () => {
  assert.deepEqual(orderTabs(BASE_TABS, []), BASE_TABS);
  const all = [...BASE_TABS, "cat:작업", "cat:AI"];
  assert.deepEqual(orderTabs(["a", "b", "c", "d"], ["d", "b", "cat:없앤 것", "d", "a", "c"]), ["d", "b", "a", "c"]);
  assert.deepEqual(orderTabs(["a", "b", "c", "new"], ["c", "b", "a"]), ["c", "new", "b", "a"], "새 탭은 원래 앞에 있던 탭(c) 바로 뒤");
  assert.deepEqual(orderTabs(["new", "a", "b"], ["b", "a"]), ["new", "b", "a"]);
  assert.equal(new Set(orderTabs(all, ["video", "cat:AI"])).size, all.length);
});

test("숨긴 탭은 빼고, 지금 보고 있으면 맨 끝에", () => {
  const o = ["home", "all", "games", "video"];
  assert.deepEqual(shownTabs(o, ["all", "home"], "home"), ["home", "games", "video"], "홈은 숨기지 않는다");
  assert.deepEqual(shownTabs(o, ["all"], "all"), ["home", "games", "video", "all"]);
  assert.deepEqual(shownTabs(o, ["all"], "cat:방금 만든 것"), ["home", "games", "video"], "아직 목록에 없는 탭은 만들지 않는다");
  assert.ok(!canHide("home") && canHide("cat:작업"));
});

test("옮기기", () => {
  const o = ["a", "b", "c", "d"];
  assert.deepEqual(moveTab(o, "a", "c"), ["b", "c", "a", "d"]);
  assert.deepEqual(moveTab(o, "d", "b"), ["a", "d", "b", "c"]);
  assert.equal(moveTab(o, "a", "a"), o);
  assert.equal(moveTab(o, "x", "a"), o);
  assert.deepEqual(stepTab(o, "b", 1), ["a", "c", "b", "d"]);
  assert.deepEqual(stepTab(o, "b", -1), ["b", "a", "c", "d"]);
  assert.equal(stepTab(o, "a", -1), o);
  assert.deepEqual(renamedTab(["home", "cat:작업", "cat:작업2"], "작업", "일"), ["home", "cat:일", "cat:작업2"]);
  assert.deepEqual(["games", "cat:AI 도구"].map(tabName), ["게임", "AI 도구"]);
});

test("단축키: 한글 상태에서도 자리로, 다른 키와 헷갈리지 않게", () => {
  const k = (code: string, x: Partial<KeyboardEvent> = {}) => tabKey({ ctrlKey: true, altKey: false, metaKey: false, shiftKey: false, code, key: "Process", ...x });
  assert.equal(k("Digit1"), 1);
  assert.equal(k("Numpad9"), 9);
  assert.equal(k("Digit0"), null);
  assert.equal(k("Tab"), "next");
  assert.equal(k("Tab", { shiftKey: true }), "prev");
  assert.equal(k("Digit1", { ctrlKey: false }), null);
  assert.equal(k("Digit1", { altKey: true }), null, "AltGr");
  assert.equal(k("Digit1", { shiftKey: true }), null);
  assert.equal(k("Tab", { ctrlKey: false }), null);
  assert.equal(k("F1"), null);
  assert.equal(k("", { key: "2" }), 2, "자리 없이 글자만 보내는 매크로·특수 키보드");
  assert.equal(k("", { key: "b" }), null);
  assert.equal(k("KeyB", { key: "2" }), null);
});
