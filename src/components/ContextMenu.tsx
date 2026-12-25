import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { DELETE_KEY } from "../lib/deleteKey";
import { CheckIcon, ChevronIcon } from "./Icons";

export interface MenuItem {
  label: string;
  onClick?: () => void;
  danger?: boolean;
  checked?: boolean;
  disabled?: boolean;
  /** Items shown inline (expanded) when this row is clicked. */
  children?: MenuItem[];
  separatorBefore?: boolean;
  /** 0.5.0 common rule: the row that takes something away also answers to the Delete key. */
  deleteKey?: boolean;
  /** 0.15.0: 골라도 메뉴를 닫지 않는다 (정렬: 한 번 더 누르면 반대로) */
  stay?: boolean;
  /** 0.15.0: 오른쪽에 작게 붙는 말 */
  hint?: string;
}

interface Props {
  x: number;
  y: number;
  title?: string;
  items: MenuItem[];
  onClose: () => void;
}

export function ContextMenu({ x, y, title, items, onClose }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState({ left: x, top: y });
  const [open, setOpen] = useState<string | null>(null);

  // Common rule (lib/deleteKey.ts): Delete = the menu's delete row.
  const latest = useRef({ items, onClose });
  latest.current = { items, onClose };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        // 0.11.0: 메뉴는 어느 화면에서 열었든 Esc로 메뉴만 닫힌다 (전에는 방주 화면의 메뉴에서 Esc를 누르면 모아 창이 숨었다)
        e.preventDefault();
        e.stopImmediatePropagation();
        latest.current.onClose();
        return;
      }
      if (e.key !== DELETE_KEY || e.shiftKey || e.ctrlKey || e.altKey) return;
      const it = latest.current.items.find((x) => x.deleteKey && !x.disabled);
      if (!it) return;
      e.preventDefault();
      e.stopPropagation();
      it.onClick?.();
      latest.current.onClose();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);

  // Keep the menu inside the window.
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    setPos({
      left: Math.max(6, Math.min(x, window.innerWidth - r.width - 6)),
      top: Math.max(6, Math.min(y, window.innerHeight - r.height - 6)),
    });
  }, [x, y, open]);

  const render = (list: MenuItem[], depth = 0) =>
    list.map((it, i) => (
      <div key={it.label + depth}>
        {it.separatorBefore && i > 0 && <div className="menu-sep" />}
        <button
          className={"menu-item" + (it.danger ? " danger" : "") + (depth ? " sub" : "")}
          disabled={it.disabled}
          onClick={() => {
            if (it.children) {
              setOpen(open === it.label ? null : it.label);
              return;
            }
            it.onClick?.();
            if (!it.stay) onClose();
          }}
        >
          <span className="menu-check">{it.checked && <CheckIcon width={14} height={14} />}</span>
          <span className="menu-label">{it.label}</span>
          {(it.hint || it.deleteKey) && <span className="menu-key">{it.hint ?? "Delete"}</span>}
          {it.children && (
            <ChevronIcon
              width={14}
              height={14}
              style={{ transform: open === it.label ? "rotate(90deg)" : undefined, transition: "transform .15s" }}
            />
          )}
        </button>
        {it.children && open === it.label && <div className="menu-children">{render(it.children, depth + 1)}</div>}
      </div>
    ));

  return (
    <div className="menu-backdrop" onMouseDown={onClose} onContextMenu={(e) => { e.preventDefault(); onClose(); }}>
      <div
        ref={ref}
        className="menu"
        style={pos}
        onMouseDown={(e) => e.stopPropagation()}
        onContextMenu={(e) => e.preventDefault()}
      >
        {title && <div className="menu-title">{title}</div>}
        {render(items)}
      </div>
    </div>
  );
}
