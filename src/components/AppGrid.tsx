import { useEffect, useRef, useState } from "react";
import type { AppView } from "../lib/types";
import { AppIcon } from "./AppIcon";

/** 0.4.0: 게임 줄 표시 (방주가 아는 게임) — 📦 압축 보관됨, 실행 중 초록 점, 형식 글. */
export interface TileDeco {
  packed?: boolean;
  running?: boolean;
  tag?: string;
  /** 0.12.0: 분류 (게임 탭) */
  mark?: { icon: string; text: string; kind: string };
  title?: string;
  /** 0.5.0: 표지 그림 (불러올 수 있는 주소) — 표지 보기(covers)일 때만 쓴다 */
  cover?: string;
}

interface Props {
  apps: AppView[];
  iconUrl: (p: string) => string;
  selectedId: string | null;
  showNewBadge: boolean;
  onLaunch: (app: AppView) => void;
  onContextMenu: (app: AppView, x: number, y: number) => void;
  onHover?: (app: AppView) => void;
  /** When set, tiles can be dragged to reorder (pinned apps on Home). */
  onReorder?: (ids: string[]) => void;
  decorate?: (app: AppView) => TileDeco | undefined;
  /** 0.5.0: 게임 탭 표지 보기. 표지가 없는 게임은 같은 크기 칸 가운데에 아이콘. */
  covers?: "show" | "blur";
  /** 0.8.0 편집 모드: 타일이 흔들리고 ✕ 가 생긴다. 눌러도 켜지지 않는다. */
  editing?: boolean;
  /** 타일을 0.5초 꾹 누름 */
  onHold?: () => void;
  /** ✕ 를 누름 */
  onRemove?: (app: AppView) => void;
}

const HOLD_MS = 500;
const MOVE_PX = 6;

/** 표지 칸. 그림이 없거나 못 읽으면 아이콘을 대신 보여 준다. */
function Cover({ app, src, iconUrl }: { app: AppView; src?: string; iconUrl: (p: string) => string }) {
  const [bad, setBad] = useState<string | null>(null);
  if (src && bad !== src) return <img className="tile-cover-img" src={src} alt="" loading="lazy" decoding="async" draggable={false} onError={() => setBad(src)} />;
  return (
    <span className="tile-cover-icon">
      <AppIcon app={app} iconUrl={iconUrl} />
    </span>
  );
}

/**
 * Grid of app tiles. Reordering uses pointer events instead of HTML5
 * drag-and-drop, because the window has file drop enabled (for dragging
 * programs in from Explorer) and that disables HTML5 DnD on Windows.
 */
export function AppGrid({ apps, iconUrl, selectedId, showNewBadge, onLaunch, onContextMenu, onHover, onReorder, decorate, covers, editing, onHold, onRemove }: Props) {
  const [order, setOrder] = useState<string[] | null>(null);
  const [dragId, setDragId] = useState<string | null>(null);
  const drag = useRef<{ id: string; x: number; y: number; moved: boolean; order: string[] } | null>(null);
  const suppressClick = useRef(false);
  const hold = useRef<{ timer: number; x: number; y: number } | null>(null);

  // Reset local order whenever the real data changes.
  useEffect(() => setOrder(null), [apps]);

  const byId = new Map(apps.map((a) => [a.id, a]));
  const shown = order ? order.map((id) => byId.get(id)).filter((a): a is AppView => !!a) : apps;

  // 꾹 누르기 (0.8.0): 움직이면(끌기·스크롤) 취소. 꾹 눌러서 편집이 시작되면 손을 뗄 때의 '누름'은 버린다.
  useEffect(() => {
    const stop = () => {
      if (hold.current) window.clearTimeout(hold.current.timer);
      hold.current = null;
    };
    const move = (e: PointerEvent) => {
      if (hold.current && Math.hypot(e.clientX - hold.current.x, e.clientY - hold.current.y) >= MOVE_PX) stop();
    };
    const up = () => {
      stop();
      window.setTimeout(() => (suppressClick.current = false), 0); // 누름(click)은 바로 뒤에 온다
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", up);
    window.addEventListener("blur", stop);
    return () => {
      stop();
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", up);
      window.removeEventListener("blur", stop);
    };
  }, []);

  useEffect(() => {
    if (!onReorder) return;
    const move = (e: PointerEvent) => {
      const d = drag.current;
      if (!d) return;
      if (!d.moved && Math.hypot(e.clientX - d.x, e.clientY - d.y) < MOVE_PX) return;
      if (!d.moved) {
        d.moved = true;
        setDragId(d.id);
      }
      const el = document.elementFromPoint(e.clientX, e.clientY)?.closest<HTMLElement>("[data-tile-id]");
      const overId = el?.dataset.tileId;
      if (!overId || overId === d.id || !d.order.includes(overId)) return;
      const next = d.order.filter((x) => x !== d.id);
      next.splice(next.indexOf(overId) + (d.order.indexOf(overId) > d.order.indexOf(d.id) ? 1 : 0), 0, d.id);
      d.order = next;
      setOrder(next);
    };
    const up = () => {
      const d = drag.current;
      drag.current = null;
      if (d?.moved) {
        suppressClick.current = true;
        setDragId(null);
        onReorder(d.order);
      }
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    return () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
    };
  }, [onReorder]);

  return (
    <div className={"app-grid" + (covers ? " covers" + (covers === "blur" ? " blur" : "") : "") + (editing ? " editing" : "")}>
      {shown.map((app) => {
        const deco = decorate?.(app);
        return (
        <button
          key={app.id}
          data-tile-id={app.id}
          className={
            "tile" +
            (app.id === selectedId ? " selected" : "") +
            (app.id === dragId ? " dragging" : "") +
            (onReorder ? " reorderable" : "") +
            (deco?.packed ? " packed" : "")
          }
          title={deco?.title ?? app.name}
          onPointerDown={(e) => {
            if (e.button !== 0) return;
            if (onHold && !editing) {
              if (hold.current) window.clearTimeout(hold.current.timer);
              hold.current = {
                x: e.clientX,
                y: e.clientY,
                timer: window.setTimeout(() => {
                  hold.current = null;
                  suppressClick.current = true;
                  onHold();
                }, HOLD_MS),
              };
            }
            if (!onReorder) return;
            drag.current = { id: app.id, x: e.clientX, y: e.clientY, moved: false, order: shown.map((a) => a.id) };
          }}
          onClick={() => {
            if (suppressClick.current) {
              suppressClick.current = false;
              return;
            }
            if (editing) return;
            onLaunch(app);
          }}
          onContextMenu={(e) => {
            e.preventDefault();
            onContextMenu(app, e.clientX, e.clientY);
          }}
          onMouseEnter={() => onHover?.(app)}
        >
          <span className={covers ? "tile-cover" : "tile-icon"}>
            {covers ? <Cover app={app} src={deco?.cover} iconUrl={iconUrl} /> : <AppIcon app={app} iconUrl={iconUrl} />}
            {showNewBadge && app.isNew && !deco?.running && <span className="new-dot" title="새로 설치됨" />}
            {deco?.running && <span className="run-dot" title="실행 중" />}
            {app.japanese && <span className="ja-badge" title="일본어 환경으로 켜요">日</span>}
            {deco?.mark && <span className={"mark-badge m-" + deco.mark.kind} title={deco.mark.text}>{deco.mark.icon}</span>}
            {editing && onRemove && (
              <span
                className="tile-x"
                role="button"
                aria-label={`${app.name} 지우기`}
                title="빼거나 지우기"
                onPointerDown={(e) => e.stopPropagation()}
                onClick={(e) => {
                  e.stopPropagation();
                  onRemove(app);
                }}
              >
                ✕
              </span>
            )}
            {deco?.packed && <span className="pack-badge" title="압축 보관됨 — 누르면 풀고 켜요">📦</span>}
          </span>
          <span className="tile-name">{app.name}</span>
          {deco?.tag && <span className="tile-tag">{deco.tag}</span>}
        </button>
        );
      })}
    </div>
  );
}
