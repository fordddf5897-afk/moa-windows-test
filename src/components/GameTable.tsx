// 0.23.0: 게임 관리의 목록들이 같이 쓰는 표 — 체크 칸 · 열 너비 · 정렬 · 드래그 선택 · 눌러서 자세히.
// 모아 공통 규칙: 줄을 누르면 자세히, 더블클릭·Enter 는 onOpen, 오른쪽 클릭 메뉴, 끌면 선택 (lib/dragPick.ts).

import { useState, type ReactNode } from "react";
import { useDragPick } from "../lib/dragPick";
import { HeaderCell, useColumnWidths, type Sort } from "./Table";

export interface Col<R, K extends string> {
  key: K;
  label: string;
  w: number;
  right?: boolean;
  cell: (r: R) => ReactNode;
}
export type RowClick = { preventDefault(): void; clientX: number; clientY: number };
const STEP = 300; // 처음에 그리는 줄 수
const num = (n: number) => n.toLocaleString();

interface Props<R, K extends string> {
  label: string;
  cols: Col<R, K>[];
  rows: R[];
  keyOf: (r: R) => string;
  titleOf?: (r: R) => string;
  sel: Set<string>;
  /** 끌거나 체크해서 고르고 뺀 것 (화면이 정한 규칙대로 받는다) */
  onSel: (keys: string[], on: boolean) => void;
  /** 머리줄의 체크 칸: 모두 선택 / 해제 */
  onAll: (on: boolean) => void;
  sort: Sort<K>;
  onSort: (k: K) => void;
  cur: string | null;
  onCur: (k: string | null) => void;
  onOpen?: (r: R) => void;
  onMenu: (e: RowClick, r: R) => void;
  disabled?: boolean;
  empty: ReactNode;
}

export function GameTable<R, K extends string>({ label, cols, rows, keyOf, titleOf, sel, onSel, onAll, sort, onSort, cur, onCur, onOpen, onMenu, disabled, empty }: Props<R, K>) {
  const { widths, startResize } = useColumnWidths(cols.map((c) => c.w));
  const [upTo, setUpTo] = useState(STEP);
  const pick = useDragPick({ isOn: (k) => sel.has(k), set: onSel, disabled });
  const grid = { gridTemplateColumns: `28px ${widths.map((w) => w + "px").join(" ")}` };
  const on = rows.filter((r) => sel.has(keyOf(r))).length;
  return (
    <div className="candidate-list us-list tk-list" role="table" aria-label={label} {...pick}>
      <div className="table-inner">
        <div className="candidate head" role="row" style={grid}>
          <input
            type="checkbox"
            checked={on > 0 && on === rows.length}
            disabled={disabled || !rows.length}
            ref={(el) => {
              if (el) el.indeterminate = on > 0 && on < rows.length;
            }}
            title="모두 선택 / 모두 해제"
            onChange={() => onAll(!on)}
          />
          {cols.map((c, i) => (
            <HeaderCell key={c.key} label={c.label} sortKey={c.key} sort={sort} onSort={onSort} index={i} onResizeStart={startResize} align={c.right ? "right" : undefined} />
          ))}
        </div>
        {rows.slice(0, upTo).map((r) => {
          const k = keyOf(r);
          return (
            <div
              key={k}
              role="row"
              data-pick={k}
              tabIndex={0}
              aria-selected={sel.has(k)}
              style={grid}
              className={"candidate rn-line tk-line" + (sel.has(k) ? " picked" : "") + (cur === k ? " cur" : "")}
              title={titleOf?.(r)}
              onClick={(e) => e.detail < 2 && !(e.target as HTMLElement).closest("input") && onCur(cur === k ? null : k)}
              onDoubleClick={(e) => !(e.target as HTMLElement).closest("input") && onOpen?.(r)}
              onContextMenu={(e) => onMenu(e, r)}
              onKeyDown={(e) => {
                if (e.key !== "Enter" || e.target !== e.currentTarget) return;
                e.preventDefault();
                e.stopPropagation();
                if (onOpen) onOpen(r);
                else onCur(cur === k ? null : k);
              }}
            >
              <input type="checkbox" tabIndex={-1} aria-label="선택" checked={sel.has(k)} disabled={disabled} onChange={(e) => onSel([k], e.target.checked)} />
              {cols.map((c) => (
                <span key={c.key} className={c.right ? "candidate-num" : "gm-cell"}>
                  {c.cell(r)}
                </span>
              ))}
            </div>
          );
        })}
        {rows.length > upTo && (
          <div className="fv-more">
            <button className="btn small" onClick={() => setUpTo(upTo + STEP * 3)}>
              {num(Math.min(STEP * 3, rows.length - upTo))}개 더 보기
            </button>
            <span className="muted">
              {num(rows.length)}개 중 {num(upTo)}개를 보고 있어요
            </span>
          </div>
        )}
        {!rows.length && <div className="empty">{empty}</div>}
      </div>
    </div>
  );
}

/** 옆(좁으면 아래)에 나오는 자세히 */
export function DetailBox({ icon, name, onClose, children }: { icon?: ReactNode; name: string; onClose: () => void; children: ReactNode }) {
  return (
    <div className="cv-detail tk-detail">
      <div className="cv-detail-top">
        {icon}
        <b title={name}>{name}</b>
        <span className="rn-gap" />
        <button className="btn small ghost" onClick={onClose} title="Esc">
          닫기
        </button>
      </div>
      <div className="cv-detail-body tk-info">{children}</div>
    </div>
  );
}

export function Facts({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl>
      {rows
        .filter((x) => x[1])
        .map(([k, v]) => (
          <div key={k}>
            <dt className="muted">{k}</dt>
            <dd className="selectable">{v}</dd>
          </div>
        ))}
    </dl>
  );
}
