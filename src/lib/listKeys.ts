// 0.16.0: 여러 줄을 고르는 화면이 같이 쓰는 키 (작업 관리·프로그램 지우기).
import { useEffect, useRef } from "react";
import { DELETE_KEY } from "./deleteKey";

/** Esc = 선택 해제, Delete = 그 화면의 지우기·끝내기 (있을 때만). layer = 창이나 메뉴가 떠 있어서 듣지 않을 때.
 *  clear·onDelete 는 한 일이 있으면 true. */
export function useListKeys(layer: boolean, clear: () => boolean, onDelete?: (one: string | undefined) => boolean) {
  const live = useRef({ layer, clear, onDelete });
  live.current = { layer, clear, onDelete };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const v = live.current;
      if (v.layer || e.isComposing || e.ctrlKey || e.altKey || e.shiftKey || e.metaKey || document.querySelector(".modal-backdrop") || document.body.classList.contains("picking")) return;
      const t = e.target as HTMLElement | null;
      if (t?.closest?.("textarea, input:not([type=checkbox])")) return;
      const did = e.key === "Escape" ? v.clear() : e.key === DELETE_KEY ? v.onDelete?.(t?.closest?.<HTMLElement>("[data-pick]")?.dataset.pick) : false;
      if (!did) return;
      e.preventDefault();
      e.stopImmediatePropagation();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);
}
