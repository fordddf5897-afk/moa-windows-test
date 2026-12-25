// 0.15.0: 게임 탭의 정렬·나눠 보기·표지·이름 밑에 — 고른 것만 보이는 버튼을 한 줄로. 누르면 고를 것이 메뉴로 나온다.
// (전에는 고를 것을 모두 늘어놓아서 세 줄이었고, 지금 무엇을 골랐는지 한눈에 안 들어왔다.)
// 0.17.1: 정렬은 버튼이 둘로 나뉜다 — 이름을 누르면 바로 반대 순서로(onFlip), ▾ 를 누르면 다른 기준을 고르는 목록. (사용자 요청)

import { useState } from "react";
import type { MenuItem } from "./ContextMenu";
import { ContextMenu } from "./ContextMenu";
import { ChevronIcon } from "./Icons";

export interface ViewChoice {
  label: string;
  /** 지금 고른 것 */
  value: string;
  title?: string;
  items: MenuItem[];
  /** 있으면 이름을 누를 때 이것을 하고, 목록은 ▾ 로 연다 (정렬: 순서 반대로) */
  onFlip?: () => void;
}

export function ViewBar({ choices, note }: { choices: ViewChoice[]; note?: string }) {
  const [open, setOpen] = useState<{ label: string; x: number; y: number } | null>(null);
  const on = choices.find((c) => c.label === open?.label);
  const show = (label: string, el: HTMLElement) => {
    const r = el.getBoundingClientRect();
    setOpen({ label, x: r.left, y: r.bottom + 4 });
  };
  const arrow = <ChevronIcon width={12} height={12} style={{ transform: "rotate(90deg)" }} />;
  return (
    <div className="view-bar" role="toolbar" aria-label="보기 방식">
      {choices.map((c) =>
        c.onFlip ? (
          <span key={c.label} className={"view-chip split" + (open?.label === c.label ? " open" : "")}>
            <button className="view-flip" title={c.title} onClick={c.onFlip}>
              <span className="muted">{c.label}</span>
              <b>{c.value}</b>
            </button>
            <button className="view-more" title={`다른 ${c.label} 고르기`} aria-label={`다른 ${c.label} 고르기`} aria-haspopup="menu" aria-expanded={open?.label === c.label} onClick={(e) => show(c.label, e.currentTarget.parentElement!)}>
              {arrow}
            </button>
          </span>
        ) : (
          <button key={c.label} className={"view-chip" + (open?.label === c.label ? " open" : "")} title={c.title} aria-haspopup="menu" aria-expanded={open?.label === c.label} onClick={(e) => show(c.label, e.currentTarget)}>
            <span className="muted">{c.label}</span>
            <b>{c.value}</b>
            {arrow}
          </button>
        ),
      )}
      {note && <span className="view-note muted">{note}</span>}
      {open && on && <ContextMenu x={open.x} y={open.y} title={on.label} items={on.items} onClose={() => setOpen(null)} />}
    </div>
  );
}
