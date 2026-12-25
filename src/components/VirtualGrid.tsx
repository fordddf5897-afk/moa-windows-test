// 0.17.0: 보이는 만큼만 그리는 목록·바둑판 (갤러리·음악). 사진이 몇만 장이어도 그리는 것은 화면에 보이는 것뿐이다.
// 굴러가는 상자는 이 부품을 감싼 [data-scroller]. 끌어서 선택하기도 여기서 (안 그려진 것까지 계산해서).

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode, type RefObject } from "react";
import { useDragPick } from "../lib/dragPick";
import { cellsIn, layout, rowsBetween, spanOf, type Layout, type LayoutOptions, type Section } from "../lib/grid";

export interface GridHandle<T> {
  layout: Layout<T>;
  /** 이 칸이 보이게 굴린다 */
  reveal: (index: number) => void;
  /** 이 묶음의 처음으로 */
  toSection: (key: string) => void;
}

interface Props<T> {
  sections: Section<T>[];
  keyOf: (item: T) => string;
  size: LayoutOptions;
  render: (item: T, index: number, style: CSSProperties) => ReactNode;
  isOn: (key: string) => boolean;
  onPick: (keys: string[], on: boolean) => void;
  handle?: RefObject<GridHandle<T> | null>;
  /** 화면을 떠났다 돌아와도 보던 곳으로 */
  scroll?: { top: number };
  /** 이 값이 바뀌면(정렬·찾는 말) 맨 위부터 다시 보여 준다 */
  resetKey?: string;
  /** 0.19.0: 묶음의 제목 줄을 다르게 그릴 때 (중복 찾기: 체크·버튼) */
  head?: (section: Section<T>) => ReactNode;
  /** 위에 붙어 있는 제목 줄의 높이 */
  sticky?: number;
  label: string;
}

const OVER = 300; // 화면 밖으로 이만큼 더 그려 둔다

export function VirtualGrid<T>({ sections, keyOf, size, render, isOn, onPick, handle, scroll, resetKey = "", sticky = 0, head, label }: Props<T>) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [view, setView] = useState({ top: scroll?.top ?? 0, h: 900 });
  const { min, gap, cellH, ratio, extra, headH } = size;
  const l = useMemo(() => layout(sections, width || 600, { min, gap, cellH, ratio, extra, headH }), [sections, width, min, gap, cellH, ratio, extra, headH]);
  const live = useRef(l);
  live.current = l;

  const scroller = () => box.current?.closest<HTMLElement>("[data-scroller]") ?? null;
  /** 상자 안에서 이 목록이 시작하는 곳 */
  const offset = useCallback(() => {
    const s = scroller();
    return s && box.current ? box.current.getBoundingClientRect().top - s.getBoundingClientRect().top + s.scrollTop : 0;
  }, []);

  useLayoutEffect(() => {
    const s = scroller();
    if (!s || !box.current) return;
    if (scroll?.top) s.scrollTop = scroll.top;
    let frame = 0;
    const read = () => {
      frame = 0;
      setView((v) => {
        const next = { top: s.scrollTop, h: s.clientHeight };
        return v.top === next.top && v.h === next.h ? v : next;
      });
    };
    const onScroll = () => {
      if (scroll) scroll.top = s.scrollTop;
      frame ||= requestAnimationFrame(read);
    };
    const watch = new ResizeObserver(() => {
      setWidth(box.current?.clientWidth ?? 0);
      read();
    });
    watch.observe(box.current);
    watch.observe(s);
    setWidth(box.current.clientWidth);
    read();
    s.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      watch.disconnect();
      s.removeEventListener("scroll", onScroll);
    };
  }, [scroll]);
  // 처음에는 높이를 몰라서 굴릴 수 없었을 수 있다 → 폭을 알고 나서 한 번 더
  const first = useRef(true);
  useLayoutEffect(() => {
    if (!width || !first.current) return;
    first.current = false;
    const s = scroller();
    if (s && scroll?.top) s.scrollTop = scroll.top;
  }, [width, scroll]);

  const shownKey = useRef(resetKey);
  useLayoutEffect(() => {
    if (shownKey.current === resetKey) return;
    shownKey.current = resetKey;
    const s = scroller();
    if (s) s.scrollTop = 0;
  }, [resetKey]);

  const reveal = useCallback(
    (index: number) => {
      const s = scroller();
      const at = spanOf(live.current, index);
      if (!s || !at) return;
      const top = offset() + at.y;
      if (top - sticky < s.scrollTop) s.scrollTop = top - sticky - 6;
      else if (top + at.h > s.scrollTop + s.clientHeight) s.scrollTop = top + at.h - s.clientHeight + 6;
    },
    [offset, sticky],
  );
  useEffect(() => {
    if (!handle) return;
    handle.current = {
      layout: l,
      reveal,
      toSection: (key) => {
        const s = scroller();
        const r = l.rows.find((x) => x.head >= 0 && l.sections[x.head].key === key);
        if (s && r) s.scrollTop = offset() + r.y - sticky;
      },
    };
  }, [handle, l, reveal, offset, sticky]);

  const pick = useDragPick({
    isOn,
    set: onPick,
    hits: (x0, y0, x1, y1) => {
      const r = box.current?.getBoundingClientRect();
      return r ? cellsIn(live.current, x0 - r.left, y0 - r.top, x1 - r.left, y1 - r.top).map((i) => keyOf(live.current.flat[i])) : [];
    },
    all: () => live.current.flat.map(keyOf),
  });

  // 0.18.1: 목록 아래·옆의 빈 곳에서 끌기 시작해도 된다 (탐색기처럼). 파일이 몇 개 없으면 빈 곳이 더 넓다
  const down = useRef(pick.onPointerDown);
  down.current = pick.onPointerDown;
  useEffect(() => {
    const s = scroller();
    if (!s) return;
    const onDown = (e: globalThis.PointerEvent) => {
      const t = e.target as HTMLElement;
      const r = s.getBoundingClientRect();
      const onBar = e.clientX > r.left + s.clientLeft + s.clientWidth || e.clientY > r.top + s.clientTop + s.clientHeight;
      if (box.current && !box.current.contains(t) && !onBar) down.current({ button: e.button, pointerType: e.pointerType as "mouse", ctrlKey: e.ctrlKey, shiftKey: e.shiftKey, clientX: e.clientX, clientY: e.clientY, target: t, currentTarget: box.current as HTMLDivElement });
    };
    s.addEventListener("pointerdown", onDown);
    return () => s.removeEventListener("pointerdown", onDown);
  }, []);

  const start = box.current ? offset() : 0;
  const rows = rowsBetween(l, view.top - start - OVER, view.top - start + view.h + OVER);
  return (
    <div ref={box} className="vg" role="grid" aria-label={label} aria-rowcount={l.flat.length} style={{ height: l.height }} {...pick}>
      {rows.map((r) =>
        r.head >= 0 ? (
          <div key={"h" + l.sections[r.head].key} className="vg-head" style={{ top: r.y, height: r.h }} title={l.sections[r.head].tip}>
            {head ? (
              head(l.sections[r.head])
            ) : (
              <>
                <b>{l.sections[r.head].title}</b> <span className="muted">{l.sections[r.head].hint}</span>
              </>
            )}
          </div>
        ) : (
          l.flat.slice(r.from, r.to).map((item, k) =>
            render(item, r.from + k, { position: "absolute", top: r.y, left: k * (l.cellW + l.gap), width: l.cellW, height: l.cellH }),
          )
        ),
      )}
    </div>
  );
}
