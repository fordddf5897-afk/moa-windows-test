// 0.25.0 위쪽 탭 줄. 누르면 그 탭, 드래그로 순서 바꾸기, 오른쪽 클릭 → 숨기기. Ctrl 을 잠깐 누르고 있으면 번호가 보인다.
import { useEffect, useRef, useState } from "react";
import { moveTab } from "../lib/tabs";
import { PlusIcon } from "./Icons";

/** Ctrl 을 이만큼 누르고 있으면 번호가 나온다 (Ctrl+C 처럼 짧게 누를 때는 안 나오게) */
const NUMBERS_AFTER = 400;
const MOVE_PX = 6;

/** Ctrl 만 누르고 있는 동안 true */
function useNumbers(blocked: () => boolean): boolean {
  const [on, setOn] = useState(false);
  const live = useRef(blocked);
  live.current = blocked;
  useEffect(() => {
    let timer = 0;
    const stop = () => {
      window.clearTimeout(timer);
      timer = 0;
      setOn(false);
    };
    const down = (e: KeyboardEvent) => {
      if (e.key === "Control" && !e.repeat && !e.altKey && !e.shiftKey && !e.metaKey) {
        window.clearTimeout(timer);
        timer = window.setTimeout(() => !live.current() && setOn(true), NUMBERS_AFTER);
      } else if (e.key !== "Control" && timer) {
        window.clearTimeout(timer); // Ctrl+무엇: 아직 안 나왔으면 안 나온다 (이미 나온 번호는 Ctrl 을 뗄 때까지)
      }
    };
    const up = (e: KeyboardEvent) => e.key === "Control" && stop();
    window.addEventListener("keydown", down, true);
    window.addEventListener("keyup", up, true);
    window.addEventListener("blur", stop);
    window.addEventListener("mousedown", stop, true); // Ctrl+누름은 여러 개 고르기
    return () => {
      stop();
      window.removeEventListener("keydown", down, true);
      window.removeEventListener("keyup", up, true);
      window.removeEventListener("blur", stop);
      window.removeEventListener("mousedown", stop, true);
    };
  }, []);
  return on;
}

interface Props {
  tabs: string[];
  now: string;
  label: (t: string) => string;
  onGo: (t: string) => void;
  /** 드래그로 바꾼 뒤의 순서 (보이는 탭만) */
  onOrder: (shown: string[]) => void;
  /** 오른쪽 클릭. tab 이 없으면 탭 줄의 빈 곳 */
  onMenu: (x: number, y: number, tab?: string) => void;
  onNew: () => void;
  /** 메뉴·창이 떠 있어서 단축키가 듣지 않을 때 */
  blocked: () => boolean;
}

export function TabBar({ tabs, now, label, onGo, onOrder, onMenu, onNew, blocked }: Props) {
  const numbers = useNumbers(blocked);
  const [order, setOrder] = useState<string[] | null>(null);
  const [dragging, setDragging] = useState<string | null>(null);
  const drag = useRef<{ id: string; x: number; y: number; moved: boolean; order: string[] } | null>(null);
  const dragged = useRef(false);
  const box = useRef<HTMLElement>(null);
  const done = useRef(onOrder);
  done.current = onOrder;

  const key = tabs.join("\n");
  useEffect(() => setOrder(null), [key]);

  useEffect(() => {
    const move = (e: PointerEvent) => {
      const d = drag.current;
      if (!d) return;
      if (!d.moved) {
        if (Math.hypot(e.clientX - d.x, e.clientY - d.y) < MOVE_PX) return;
        d.moved = true;
        setDragging(d.id);
      }
      const over = [...(box.current?.querySelectorAll<HTMLElement>("[data-tab]") ?? [])].find((el) => {
        const r = el.getBoundingClientRect();
        return e.clientX >= r.left && e.clientX <= r.right;
      });
      const id = over?.dataset.tab;
      if (!over || !id || id === d.id) return;
      // 넓은 탭 위에서 왔다 갔다 하지 않게: 그 탭의 가운데를 지났을 때만
      const r = over.getBoundingClientRect();
      const right = d.order.indexOf(id) > d.order.indexOf(d.id);
      if (right ? e.clientX < r.left + r.width / 2 : e.clientX > r.left + r.width / 2) return;
      d.order = moveTab(d.order, d.id, id);
      setOrder(d.order);
    };
    const end = (save: boolean) => {
      const d = drag.current;
      drag.current = null;
      if (!d?.moved) return;
      setDragging(null);
      dragged.current = true; // 손을 뗄 때 오는 '누름'은 버린다
      window.setTimeout(() => (dragged.current = false), 0);
      if (save) done.current(d.order);
      else setOrder(null);
    };
    const up = () => end(true);
    const cancel = () => end(false);
    const esc = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || !drag.current?.moved) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      end(false);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", cancel);
    window.addEventListener("keydown", esc, true);
    return () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", cancel);
      window.removeEventListener("keydown", esc, true);
    };
  }, []);

  // 단축키로 옮겨 간 탭이 줄 밖에 있으면 보이게
  useEffect(() => {
    box.current?.querySelector(".tab.on")?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [now, key]);

  return (
    <nav
      ref={box}
      className={"tabs" + (dragging ? " dragging" : "")}
      data-tauri-drag-region
      onWheel={(e) => box.current && !e.ctrlKey && (box.current.scrollLeft += e.deltaY || e.deltaX)}
      onContextMenu={(e) => {
        e.preventDefault();
        onMenu(e.clientX, e.clientY, (e.target as HTMLElement).closest<HTMLElement>("[data-tab]")?.dataset.tab);
      }}
    >
      {(order ?? tabs).map((t, i) => (
        <button
          key={t}
          data-tab={t}
          className={"tab" + (t === now ? " on" : "") + (t === dragging ? " moving" : "")}
          onPointerDown={(e) => {
            if (e.button === 0) drag.current = { id: t, x: e.clientX, y: e.clientY, moved: false, order: order ?? tabs };
          }}
          onClick={() => !dragged.current && onGo(t)}
        >
          {label(t)}
          {numbers && i < 9 && <span className="tab-no">{i + 1}</span>}
        </button>
      ))}
      <button className="tab add" title="새 카테고리" onClick={onNew}>
        <PlusIcon width={15} height={15} />
      </button>
    </nav>
  );
}
