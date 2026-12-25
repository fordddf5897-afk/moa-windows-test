// Small kit for list tables, following the common rule for every program in
// this project: click a header to sort (click again to reverse), drag a header
// border to change the column width, long paths are shortened in the middle.
import { useCallback, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";

export type Sort<K extends string> = { key: K | null; desc: boolean };

/** Same column again → reverse; a new column → its natural first direction. */
export function nextSort<K extends string>(s: Sort<K>, key: K, firstDesc = false): Sort<K> {
  return s.key === key ? { key, desc: !s.desc } : { key, desc: firstDesc };
}

export { compare } from "../lib/compare";

/** Column widths in px, with a drag handler for header borders. */
export function useColumnWidths(initial: number[], min = 48) {
  const [widths, setWidths] = useState(initial);
  const drag = useRef<{ i: number; x: number; w: number } | null>(null);

  const startResize = useCallback(
    (i: number, e: ReactPointerEvent) => {
      e.preventDefault();
      e.stopPropagation(); // not a sort click
      drag.current = { i, x: e.clientX, w: widths[i] };
      const move = (ev: PointerEvent) => {
        const d = drag.current;
        if (!d) return;
        const w = Math.max(min, Math.round(d.w + ev.clientX - d.x));
        setWidths((prev) => prev.map((v, j) => (j === d.i ? w : v)));
      };
      const up = () => {
        drag.current = null;
        window.removeEventListener("pointermove", move);
        window.removeEventListener("pointerup", up);
        document.body.classList.remove("col-resizing");
      };
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", up);
      document.body.classList.add("col-resizing");
    },
    [widths, min],
  );

  return { widths, startResize };
}

type HeaderProps<K extends string> = {
  label: string;
  sortKey: K;
  sort: Sort<K>;
  onSort: (key: K) => void;
  /** Column index for resizing; omit for a fixed column. */
  index?: number;
  onResizeStart?: (i: number, e: ReactPointerEvent) => void;
  align?: "right";
};

export function HeaderCell<K extends string>({ label, sortKey, sort, onSort, index, onResizeStart, align }: HeaderProps<K>) {
  const on = sort.key === sortKey;
  return (
    <div
      className={"th" + (on ? " on" : "") + (align === "right" ? " right" : "")}
      role="columnheader"
      aria-sort={on ? (sort.desc ? "descending" : "ascending") : "none"}
      title={on ? "한 번 더 누르면 반대로" : `${label}으로 정렬`}
      onClick={() => onSort(sortKey)}
    >
      <span className="th-label">{label}</span>
      <span className="th-arrow">{on ? (sort.desc ? "▼" : "▲") : ""}</span>
      {index !== undefined && onResizeStart && (
        <span className="col-resizer" title="끌어서 폭 바꾸기" onPointerDown={(e) => onResizeStart(index, e)} onClick={(e) => e.stopPropagation()} />
      )}
    </div>
  );
}

/** 0.12.0: header of a list whose own order matters (이름 바꾸기 번호 순서): width only, no sorting. */
export function PlainHead({ label, index, onResizeStart }: { label: string; index: number; onResizeStart: (i: number, e: ReactPointerEvent) => void }) {
  return (
    <div className="th plain" role="columnheader">
      <span className="th-label">{label}</span>
      <span className="col-resizer" title="끌어서 폭 바꾸기" onPointerDown={(e) => onResizeStart(index, e)} />
    </div>
  );
}

/** "Stardew Valley\Cont…\Stardew Valley.exe": the start shrinks, the end
 *  (the file name, or the last `tail` characters if it is very long) stays. */
export function MiddleEllipsis({ text, tail = 40 }: { text: string; tail?: number }) {
  const sep = Math.max(text.lastIndexOf("\\"), text.lastIndexOf("/"));
  const nameStart = sep > 0 && text.length - sep <= tail ? sep : text.length - Math.min(tail, 22);
  const cut = Math.max(0, nameStart);
  return (
    <span className="mid-ellipsis" title={text}>
      <span className="mid-head">{text.slice(0, cut)}</span>
      <span className="mid-tail">{text.slice(cut)}</span>
    </span>
  );
}
