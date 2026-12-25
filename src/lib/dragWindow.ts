// 0.18.3 영상이나 사진을 끌어서 모아 창을 옮긴다. 화면을 다 덮는 화면에서는 위쪽 줄 말고도 잡을 곳이 있어야 한다.
// 6픽셀 넘게 움직였을 때만이라 누르기(일시정지)와 헷갈리지 않는다.
import type { Api } from "./api";

const FAR = 6;
let at = -1e9;
/** 방금 창을 옮겼나 — 그러면 손을 뗄 때 오는 '누르기'는 무시한다 */
export const justDragged = () => performance.now() - at < 400;

export function dragWindow(api: Api, e: { button: number; screenX: number; screenY: number; pointerId: number }) {
  at = -1e9;
  if (e.button !== 0) return;
  const stop = new AbortController();
  const on = (name: "pointermove" | "pointerup" | "pointercancel", f: (ev: PointerEvent) => void) => window.addEventListener(name, f, { signal: stop.signal });
  on("pointermove", (ev) => {
    if (!(ev.buttons & 1)) return stop.abort(); // 창 밖에서 뗐다
    if (Math.hypot(ev.screenX - e.screenX, ev.screenY - e.screenY) < FAR) return;
    stop.abort();
    at = performance.now();
    // 여기부터는 윈도우가 창을 옮긴다. 끝나면 다시 시각을 적어서, 그때 오는 누르기도 무시한다
    void api.dragWindow().catch(() => {});
    window.addEventListener("pointerup", () => (at = performance.now()), { once: true, capture: true });
  });
  on("pointerup", () => stop.abort());
  on("pointercancel", () => stop.abort());
}
