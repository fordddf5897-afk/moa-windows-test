// 0.25.0 탭의 순서와 숨기기 (화면 없이, `npm test`). 저장하는 것은 설정의 tabOrder · tabsHidden 둘뿐이고,
// 모르는 이름(지운 카테고리)이나 아직 적히지 않은 새 탭이 있어도 어긋나지 않게 볼 때마다 여기서 맞춘다.

/** 처음 순서. 카테고리("cat:이름")는 이 뒤에 만든 순서대로. "all" 은 0.26.0부터 게임을 뺀 '앱' 탭 (저장된 순서가 이어지게 이름은 그대로) */
export const BASE_TABS = ["home", "all", "games", "gallery", "video", "music", "wallpaper", "bangju"];
export const TAB_NAMES: Record<string, string> = { home: "홈", all: "앱", games: "게임", gallery: "갤러리", video: "영상", music: "음악", wallpaper: "바탕화면", bangju: "방주" };
export const tabName = (t: string) => TAB_NAMES[t] ?? t.slice(4);

/** 정해 둔 순서대로. 순서에 없는 탭은 원래 바로 앞에 있던 탭 뒤에 (새 버전에서 생긴 탭, 새 카테고리) */
export function orderTabs(all: string[], order: string[]): string[] {
  const out = [...new Set(order)].filter((t) => all.includes(t));
  all.forEach((t, i) => {
    if (!out.includes(t)) out.splice(i ? out.indexOf(all[i - 1]) + 1 : 0, 0, t);
  });
  return out;
}

/** 홈은 숨기지 않는다 (갈 곳이 없을 때 가는 탭) */
export const canHide = (t: string) => t !== "home";

/** 탭 줄에 보일 것. 숨긴 탭도 지금 보고 있으면 맨 끝에 잠깐 보인다 (위젯·오른쪽 클릭으로 들어간 때 — 번호가 밀리지 않게 끝에) */
export function shownTabs(ordered: string[], hidden: string[], now: string): string[] {
  const out = ordered.filter((t) => !canHide(t) || !hidden.includes(t));
  return out.includes(now) || !ordered.includes(now) ? out : [...out, now];
}

/** from 을 over 자리로 (오른쪽으로 끌면 그 뒤, 왼쪽으로 끌면 그 앞) */
export function moveTab(order: string[], from: string, over: string): string[] {
  const a = order.indexOf(from);
  const b = order.indexOf(over);
  if (a < 0 || b < 0 || a === b) return order;
  const next = order.filter((t) => t !== from);
  next.splice(b, 0, from);
  return next;
}

/** 한 칸 옮기기 (설정의 ↑ ↓) */
export const stepTab = (order: string[], t: string, d: -1 | 1): string[] => {
  const over = order[order.indexOf(t) + d];
  return over ? moveTab(order, t, over) : order;
};

/** 카테고리 이름을 바꾸면 순서·숨김에 적힌 이름도 */
export const renamedTab = (list: string[], from: string, to: string) => list.map((t) => (t === "cat:" + from ? "cat:" + to : t));

/** 탭을 옮기는 단축키인지. 숫자 = 그 번째 탭(1부터), "next" · "prev" = Ctrl+Tab · Ctrl+Shift+Tab. 한글 상태에서도 되게 글자가 아니라 자리(code)로 본다 */
export function tabKey(e: Pick<KeyboardEvent, "ctrlKey" | "altKey" | "metaKey" | "shiftKey" | "code" | "key">): number | "next" | "prev" | null {
  if (!e.ctrlKey || e.altKey || e.metaKey) return null;
  if (e.code === "Tab" || e.key === "Tab") return e.shiftKey ? "prev" : "next";
  // 매크로 프로그램이나 특수 키보드는 자리(code) 없이 글자만 보내기도 한다
  const n = !e.shiftKey && (e.code ? /^(?:Digit|Numpad)([1-9])$/.exec(e.code) : /^([1-9])$/.exec(e.key));
  return n ? Number(n[1]) : null;
}
