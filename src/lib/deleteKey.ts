// 0.5.0 공통 규칙 (모든 프로그램): 지우거나 뺄 수 있는 것은 Delete 키로도 된다.
// - 고른 것(파란 테두리·초점)에만 듣는다. 아무것도 안 골랐으면 아무 일도 없다.
// - 바로 하지 않고 확인 창을 먼저 띄운다 (ConfirmDialog). 글을 고치는 칸에서는 글자 지우기가 먼저다.
// - Shift+Delete(윈도우에서 '영구 삭제')는 여기서 듣지 않는다. 영구 삭제는 방주 확인 창에서만.
// - 목록 줄에는 `{...deleteRow(() => …)}`, 오른쪽 클릭 메뉴에는 MenuItem.deleteKey 를 쓴다.

import type { KeyboardEvent as ReactKeyboardEvent } from "react";

export const DELETE_KEY = "Delete";

/** Props for a row that can be removed: it can take focus (click or Tab) and answers to Delete. */
export function deleteRow(onDelete: () => void) {
  return {
    tabIndex: 0,
    "data-delete": "yes",
    onKeyDown: (e: ReactKeyboardEvent<HTMLElement>) => {
      if (e.key !== DELETE_KEY || e.shiftKey || e.ctrlKey || e.altKey) return;
      if ((e.target as HTMLElement).closest("input, textarea")) return;
      e.preventDefault();
      e.stopPropagation();
      onDelete();
    },
  };
}

/** Is there still text the Delete key would remove in this input? Then the text goes first. */
export function textFirst(el: HTMLInputElement | null): boolean {
  if (!el || document.activeElement !== el) return false;
  const a = el.selectionStart ?? 0;
  const b = el.selectionEnd ?? 0;
  return a !== b || b < el.value.length;
}
