// 0.10.0 공통 규칙 (모든 프로그램, 사용자 결정 12-23): 목록은 마우스로 끌어서 여러 줄 고르기가 기본이다.
// - 고를 수 있는 줄에 `data-pick={열쇠}`, 목록 상자에 `{...useDragPick({ isOn, set })}` 를 단다. 방주 창의 util.drag_select 와 짝.
// - 끌기: 지나간 줄을 고른다. 이미 고른 줄에서 시작하면 지나간 줄을 뺀다(빈 곳에서 시작하면 늘 고르기). 되돌아가면 끌기 전으로.
// - Ctrl+누르기 = 그 줄만 넣고 빼기, Shift+누르기 = 앞에 누른 줄부터 여기까지, 스페이스 = 초점 있는 줄, Ctrl+A = 모두.
// - 그냥 누르기는 화면이 하던 일 그대로 (폴더로 들어가기 등). 끌고 난 뒤의 '누름'은 먹어서 폴더가 열리지 않게 한다.

import { useEffect, useRef, type KeyboardEvent, type MouseEvent, type PointerEvent } from "react";

const START_PX = 5; // 이만큼 움직여야 끌기 (누르다 손이 떨린 것과 가르기)
const EDGE_PX = 32; // 위아래 끝에 가까우면 저절로 굴러간다

interface Options {
  /** 지금 골라져 있는지 */
  isOn: (key: string) => boolean;
  /** 이 줄들을 고르거나 뺀다 */
  set: (keys: string[], on: boolean) => void;
  disabled?: boolean;
  /** 0.17.0: 보이는 만큼만 그리는 긴 목록·바둑판 (VirtualGrid). 이 네모(화면 좌표)에 닿은 것들 — 지금 안 그려진 것도. */
  hits?: (left: number, top: number, right: number, bottom: number) => string[];
  /** 전체 차례 (Ctrl+A · Shift+누르기) */
  all?: () => string[];
}

const rowsOf = (box: HTMLElement) => [...box.querySelectorAll<HTMLElement>("[data-pick]")];
const keyOf = (el: HTMLElement) => el.dataset.pick ?? "";

function scrollerOf(el: HTMLElement): HTMLElement {
  for (let e: HTMLElement | null = el; e; e = e.parentElement) {
    const y = getComputedStyle(e).overflowY;
    if ((y === "auto" || y === "scroll") && e.scrollHeight > e.clientHeight + 1) return e;
  }
  return document.documentElement;
}

export function useDragPick(opts: Options) {
  const o = useRef(opts);
  o.current = opts;
  const anchor = useRef<string | null>(null);
  const stop = useRef<(() => void) | null>(null);
  useEffect(() => () => stop.current?.(), []);

  /** 목록 바깥의 빈 곳에서 끌기 시작한 것도 이것으로 (VirtualGrid 가 currentTarget 만 목록 상자로 바꿔서 부른다) */
  const onPointerDown = (e: Pick<PointerEvent<HTMLElement>, "button" | "pointerType" | "ctrlKey" | "shiftKey" | "target" | "clientX" | "clientY" | "currentTarget">) => {
    if (e.button !== 0 || e.pointerType === "touch" || o.current.disabled || e.ctrlKey || e.shiftKey) return;
    const from = e.target as HTMLElement;
    if (from.closest(".head, button, a, select, textarea, input:not([type=checkbox])")) return;
    stop.current?.();
    const box = e.currentTarget;
    const scroller = scrollerOf(box);
    const x0 = e.clientX;
    const y0 = e.clientY;
    const top0 = y0 + scroller.scrollTop;
    let x = x0;
    let y = y0;
    let on: boolean | null = from.closest("[data-pick]") ? null : true; // 첫 줄에서 정한다
    let band: HTMLDivElement | null = null;
    let frame = 0;
    const before = new Map<string, boolean>(); // 끌기 전 모습 (되돌아가면 그대로)
    let swept = new Set<string>();

    const update = () => {
      const from = top0 - scroller.scrollTop;
      const a = Math.min(from, y);
      const b = Math.max(from, y);
      // 처음 누른 줄이 먼저 오게: 위로 끌면 아래 줄부터 본다
      const hit =
        o.current.hits?.(Math.min(x0, x), a, Math.max(x0, x), b) ??
        rowsOf(box)
          .filter((r) => {
            const q = r.getBoundingClientRect();
            return q.height > 0 && q.bottom > a && q.top < b;
          })
          .map(keyOf);
      if (y < from) hit.reverse();
      if (on === null && hit.length) on = !o.current.isOn(hit[0]);
      const now = new Set(hit);
      const add = [...now].filter((k) => !swept.has(k));
      for (const k of add) if (!before.has(k)) before.set(k, o.current.isOn(k));
      const gone = [...swept].filter((k) => !now.has(k));
      if (add.length && on !== null) o.current.set(add, on);
      for (const v of [true, false]) {
        const back = gone.filter((k) => before.get(k) === v);
        if (back.length) o.current.set(back, v);
      }
      swept = now;
      if (band) {
        const r = scroller === document.documentElement ? { top: 0, bottom: window.innerHeight } : scroller.getBoundingClientRect();
        const t = Math.max(a, r.top);
        Object.assign(band.style, {
          left: `${Math.min(x0, x)}px`,
          width: `${Math.abs(x - x0)}px`,
          top: `${t}px`,
          height: `${Math.max(0, Math.min(b, r.bottom) - t)}px`,
        });
      }
    };
    const roll = () => {
      const r = scroller === document.documentElement ? { top: 0, bottom: window.innerHeight } : scroller.getBoundingClientRect();
      const d = y < r.top + EDGE_PX ? y - (r.top + EDGE_PX) : y > r.bottom - EDGE_PX ? y - (r.bottom - EDGE_PX) : 0;
      if (d) {
        const was = scroller.scrollTop;
        scroller.scrollTop += Math.max(-24, Math.min(24, d / 2));
        if (scroller.scrollTop !== was) update();
      }
      frame = requestAnimationFrame(roll);
    };
    const move = (ev: globalThis.PointerEvent) => {
      x = ev.clientX;
      y = ev.clientY;
      if (!band) {
        if (Math.hypot(x - x0, y - y0) < START_PX) return;
        band = document.createElement("div");
        band.className = "pick-band";
        document.body.append(band);
        document.body.classList.add("picking");
        window.getSelection()?.removeAllRanges();
        frame = requestAnimationFrame(roll);
      }
      update();
    };
    const eat = (ev: Event) => {
      ev.stopPropagation();
      ev.preventDefault();
    };
    const end = (ev?: Event) => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", end);
      window.removeEventListener("pointercancel", end);
      window.removeEventListener("blur", end);
      window.removeEventListener("keydown", esc, true);
      document.removeEventListener("dragstart", eat, true);
      cancelAnimationFrame(frame);
      stop.current = null;
      if (!band) return;
      band.remove();
      document.body.classList.remove("picking");
      anchor.current = [...swept].at(-1) ?? anchor.current;
      if (ev?.type === "pointerup") {
        // 같은 줄에서 놓으면 '누름'도 온다 → 폴더로 들어가지 않게 한 번 먹는다
        window.addEventListener("click", eat, { capture: true, once: true });
        setTimeout(() => window.removeEventListener("click", eat, true), 0);
      }
    };
    /** Esc = 끌기 취소 (끌기 전으로) */
    const esc = (ev: globalThis.KeyboardEvent) => {
      if (ev.key !== "Escape" || !band) return;
      eat(ev);
      for (const v of [true, false]) {
        const back = [...swept].filter((k) => before.get(k) === v);
        if (back.length) o.current.set(back, v);
      }
      swept = new Set();
      end();
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", end);
    window.addEventListener("pointercancel", end);
    window.addEventListener("blur", end);
    window.addEventListener("keydown", esc, true);
    document.addEventListener("dragstart", eat, true); // 글이나 그림이 끌려 나가지 않게
    stop.current = end;
  };

  const onClickCapture = (e: MouseEvent<HTMLElement>) => {
    const row = (e.target as HTMLElement).closest<HTMLElement>("[data-pick]");
    if (!row || o.current.disabled) return;
    if ((e.target as HTMLElement).closest("button, a, input:not([type=checkbox])")) return;
    const key = keyOf(row);
    if (e.shiftKey && anchor.current !== null) {
      const keys = o.current.all?.() ?? rowsOf(e.currentTarget).map(keyOf);
      const i = keys.indexOf(anchor.current);
      const j = keys.indexOf(key);
      if (i >= 0 && j >= 0) {
        e.preventDefault();
        e.stopPropagation();
        window.getSelection()?.removeAllRanges();
        o.current.set(keys.slice(Math.min(i, j), Math.max(i, j) + 1), true);
        return;
      }
    }
    if (e.ctrlKey || e.shiftKey) {
      e.preventDefault();
      e.stopPropagation();
      o.current.set([key], !o.current.isOn(key));
    }
    anchor.current = key;
  };

  const onKeyDown = (e: KeyboardEvent<HTMLElement>) => {
    const t = e.target as HTMLElement;
    if (o.current.disabled || t.closest("textarea, select, input:not([type=checkbox])")) return;
    if (e.key === " " && !e.ctrlKey && !e.altKey && t.dataset.pick !== undefined) {
      e.preventDefault();
      e.stopPropagation();
      anchor.current = keyOf(t);
      o.current.set([keyOf(t)], !o.current.isOn(keyOf(t)));
    } else if (e.key.toLowerCase() === "a" && e.ctrlKey && !e.altKey && !e.shiftKey) {
      e.preventDefault();
      e.stopPropagation();
      o.current.set(o.current.all?.() ?? rowsOf(e.currentTarget).map(keyOf), true);
    }
  };

  return { onPointerDown, onClickCapture, onKeyDown };
}

/** 집합 상태(Set)를 쓰는 화면의 set. */
export function setMany<T>(prev: Set<T>, keys: T[], on: boolean): Set<T> {
  const next = new Set(prev);
  for (const k of keys) {
    if (on) next.add(k);
    else next.delete(k);
  }
  return next;
}
