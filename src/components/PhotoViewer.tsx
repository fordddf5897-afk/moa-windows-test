// 0.17.0 갤러리의 크게 보기. 휠 = 확대, 끌기 = 옮기기, 더블클릭 = 원래 크기 ↔ 화면에 맞춤, ← → = 앞뒤 사진, Delete = 보관함으로.
// 화면이 바로 못 그리는 형식(HEIC·RAW·TIFF)은 윈도우가 만든 미리보기로 보여 준다. 파일은 바꾸지 않는다 (돌리기도 보기만).

import { useCallback, useEffect, useLayoutEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import type { Api } from "../lib/api";
import { dragWindow } from "../lib/dragWindow";
import { clampPan, dayText, fitScale, isWebImage, whenOf, zoomAt } from "../lib/gallery";
import { extOf, nameOf } from "../lib/media";
import type { Photo } from "../lib/types";
import { fmtSize } from "./BangjuHistory";
import { ContextMenu, type MenuItem } from "./ContextMenu";
import { ChevronIcon, CloseIcon, MaximizeIcon, TrashIcon, TurnIcon } from "./Icons";

const BIG = 2048; // 윈도우 미리보기를 부탁할 크기
const MOST = 8;

/** 0.20.0: 위 줄에 더 놓을 버튼 (고르는 화면: 지울 사진으로 선택, 남기기). key = 자판 글자 하나 */
export interface ViewerTool {
  key: string;
  label: string;
  title: string;
  on?: boolean;
  disabled?: boolean;
  onClick: () => void;
}

interface Props {
  api: Api;
  /** 넘겨 볼 사진들 (화면에 보이던 순서) */
  list: Photo[];
  at: Photo;
  onMove: (p: Photo) => void;
  onClose: () => void;
  onDelete: (p: Photo) => void;
  menu: (p: Photo) => MenuItem[];
  onOpen: (p: Photo) => void;
  onMaximize: () => void;
  /** 0.19.0: 이름 아래에 같이 적을 말 (중복 찾기: ★ 남길 파일 · 97%) */
  note?: (p: Photo) => string;
  tools?: (p: Photo) => ViewerTool[];
}

export function PhotoViewer({ api, list, at, onMove, onClose, onDelete, menu, onOpen, onMaximize, note, tools }: Props) {
  const index = list.indexOf(at);
  const stage = useRef<HTMLDivElement>(null);
  const [box, setBox] = useState({ w: 800, h: 600 });
  const [pic, setPic] = useState<{ path: string; w: number; h: number } | null>(null);
  /** 어디까지 해 봤나: 파일 그대로 → 윈도우 미리보기 → 못 보여 줌 */
  const [way, setWay] = useState<{ path: string; how: "file" | "small" | "none" }>({ path: at.path, how: isWebImage(at.path) ? "file" : "small" });
  const how = at.cloud ? "none" : way.path === at.path ? way.how : isWebImage(at.path) ? "file" : "small";
  const [zoom, setZoom] = useState<number | null>(null); // null = 화면에 맞춤
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [turn, setTurn] = useState(0);
  const [pop, setPop] = useState<{ x: number; y: number } | null>(null);
  const shown = pic?.path === at.path ? pic : null;
  const fit = shown ? fitScale(shown.w, shown.h, box.w, box.h, turn) : 1;
  const scale = zoom ?? fit;
  const size = shown ? { w: shown.w * scale, h: shown.h * scale } : { w: 0, h: 0 };
  const seen = turn % 2 ? { w: size.h, h: size.w } : size;

  // 사진이 바뀌면 처음 모습으로
  useEffect(() => {
    setZoom(null);
    setPan({ x: 0, y: 0 });
    setTurn(0);
  }, [at.path]);
  useLayoutEffect(() => {
    const el = stage.current;
    if (!el) return;
    const read = () => setBox({ w: el.clientWidth, h: el.clientHeight });
    read();
    const o = new ResizeObserver(read);
    o.observe(el);
    return () => o.disconnect();
  }, []);
  // 앞뒤 사진을 미리 받아 둔다
  useEffect(() => {
    const keep = [list[index + 1], list[index - 1]].filter((p): p is Photo => !!p && !p.cloud && isWebImage(p.path) && p.size < 40_000_000).map((p) => {
      const i = new Image();
      i.src = api.mediaUrl(p.path, { v: p.mtime });
      return i;
    });
    return () => keep.forEach((i) => (i.src = ""));
  }, [api, list, index]);

  const go = useCallback((i: number) => list[i] && onMove(list[i]), [list, onMove]);
  const zoomTo = useCallback(
    (to: number | null, x = 0, y = 0) => {
      if (!shown) return;
      if (to === null) {
        setZoom(null);
        setPan({ x: 0, y: 0 });
        return;
      }
      const next = Math.max(Math.min(fit, 0.05), Math.min(MOST, to));
      const k = next / scale;
      setPan((p) => clampPan(zoomAt(p, { x, y }, scale, next), seen.w * k, seen.h * k, box.w, box.h));
      setZoom(Math.abs(next - fit) < 0.001 ? null : next);
    },
    [shown, fit, scale, seen.w, seen.h, box.w, box.h],
  );

  const extra = tools?.(at) ?? [];
  const live = useRef({ go, zoomTo, onClose, onDelete, onMaximize, index, at, scale, pop, count: list.length, extra });
  live.current = { go, zoomTo, onClose, onDelete, onMaximize, index, at, scale, pop, count: list.length, extra };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const v = live.current;
      if (e.isComposing || v.pop || document.querySelector(".modal-backdrop")) return; // 메뉴·확인 창이 먼저
      if (e.ctrlKey || e.altKey || e.metaKey || e.shiftKey) {
        if (e.key !== "+") return;
      }
      const act: Record<string, () => void> = {
        Escape: v.onClose,
        ArrowRight: () => v.go(v.index + 1),
        ArrowLeft: () => v.go(v.index - 1),
        " ": () => v.go(v.index + 1),
        PageDown: () => v.go(v.index + 1),
        PageUp: () => v.go(v.index - 1),
        Home: () => v.go(0),
        End: () => v.go(v.count - 1),
        "+": () => v.zoomTo(v.scale * 1.25),
        "=": () => v.zoomTo(v.scale * 1.25),
        "-": () => v.zoomTo(v.scale / 1.25),
        "0": () => v.zoomTo(null),
        "1": () => v.zoomTo(1),
        r: () => setTurn((t) => (t + 1) % 4),
        f: v.onMaximize,
        Delete: () => v.onDelete(v.at),
      };
      for (const t of v.extra) if (!t.disabled) act[t.key] = t.onClick;
      e.stopImmediatePropagation();
      // 한글 자판이어도 글자 단축키가 듣게 (영상 재생 화면과 같게)
      const f = act[e.key.length === 1 ? e.key.toLowerCase() : e.key] ?? (/^Key[A-Z]$/.test(e.code) ? act[e.code.slice(3).toLowerCase()] : undefined);
      if (!f) return;
      e.preventDefault();
      f();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);

  // 휠 확대는 페이지가 굴러가지 않게 직접 듣는다
  useEffect(() => {
    const el = stage.current;
    if (!el) return;
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      const r = el.getBoundingClientRect();
      live.current.zoomTo(live.current.scale * (e.deltaY < 0 ? 1.2 : 1 / 1.2), e.clientX - r.left - r.width / 2, e.clientY - r.top - r.height / 2);
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  }, []);

  const drag = (e: ReactPointerEvent) => {
    if (e.button !== 0 || (e.target as HTMLElement).closest("button")) return;
    if (seen.w <= box.w && seen.h <= box.h) return dragWindow(api, e); // 옮겨 볼 것이 없으면 창을 옮긴다
    e.preventDefault();
    const from = { x: e.clientX - pan.x, y: e.clientY - pan.y };
    const move = (ev: PointerEvent) => setPan(clampPan({ x: ev.clientX - from.x, y: ev.clientY - from.y }, seen.w, seen.h, box.w, box.h));
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", up);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", up);
  };

  const shift = clampPan(pan, seen.w, seen.h, box.w, box.h);
  const src = how === "none" ? "" : api.mediaUrl(at.path, how === "file" ? { v: at.mtime } : { thumb: BIG, v: at.mtime });
  const about = [note?.(at) ?? "", `${(index + 1).toLocaleString()} / ${list.length.toLocaleString()}`, dayText(whenOf(at)), shown && how === "file" ? `${shown.w}×${shown.h}` : "", fmtSize(at.size), shown ? `${Math.round(scale * 100)}%` : ""].filter(Boolean).join(" · ");
  return (
    <div className="pv" role="dialog" aria-label={`사진 보기: ${nameOf(at.path)}`}>
      <div className="pv-top" data-tauri-drag-region="deep">
        <div className="pv-name">
          <b title={at.path}>{nameOf(at.path)}</b>
          <span className="pv-about">{about}</span>
        </div>
        {extra.map((t) => (
          <button key={t.key} className={"btn small pv-tool" + (t.on ? " on" : "")} aria-pressed={t.on} disabled={t.disabled} title={`${t.title} (${t.key.toUpperCase()})`} onClick={t.onClick}>
            {t.label}
          </button>
        ))}
        <button className="btn small" onClick={() => zoomTo(zoom === null ? 1 : null)} disabled={!shown} title="더블클릭해도 돼요. 휠로 확대·축소">
          {zoom === null ? "원래 크기" : "화면에 맞춤"}
        </button>
        <button className="icon-btn" title="돌려 보기 (R) — 보기만 돌리고 파일은 그대로예요" onClick={() => setTurn((t) => (t + 1) % 4)}>
          <TurnIcon />
        </button>
        <button className="icon-btn" title="보관함으로 지우기… (Delete)" onClick={() => onDelete(at)}>
          <TrashIcon />
        </button>
        <button className="icon-btn" title="창 최대화 (F)" onClick={onMaximize}>
          <MaximizeIcon />
        </button>
        <button className="icon-btn" title="닫기 (Esc)" onClick={onClose}>
          <CloseIcon />
        </button>
      </div>
      <div
        ref={stage}
        className={"pv-stage" + (seen.w > box.w || seen.h > box.h ? " grab" : "")}
        onPointerDown={drag}
        onDoubleClick={(e) => {
          if ((e.target as HTMLElement).closest("button")) return;
          const r = stage.current!.getBoundingClientRect();
          zoomTo(zoom === null ? (fit < 1 ? 1 : 2) : null, e.clientX - r.left - r.width / 2, e.clientY - r.top - r.height / 2);
        }}
        onContextMenu={(e) => {
          e.preventDefault();
          setPop({ x: e.clientX, y: e.clientY });
        }}
      >
        {how === "none" ? (
          <div className="pv-none">
            <p>{at.cloud ? "이 사진은 OneDrive에만 있고 아직 이 PC에는 없어요." : "이 사진은 여기서 보여 줄 수 없어요. 파일이 깨졌거나 모아가 모르는 형식이에요."}</p>
            <button className="btn" onClick={() => onOpen(at)}>
              {at.cloud ? "내려받아서 다른 프로그램으로 열기" : "다른 프로그램으로 열기"}
            </button>
          </div>
        ) : (
          <img
            key={at.path + how}
            src={src}
            alt={nameOf(at.path)}
            draggable={false}
            style={{ width: size.w || undefined, height: size.h || undefined, opacity: shown ? 1 : 0, transform: `translate(-50%, -50%) translate(${shift.x}px, ${shift.y}px) rotate(${turn * 90}deg)` }}
            onLoad={(e) => setPic({ path: at.path, w: e.currentTarget.naturalWidth, h: e.currentTarget.naturalHeight })}
            onError={() => setWay({ path: at.path, how: how === "file" ? "small" : "none" })}
          />
        )}
        {how === "small" && shown && <div className="pv-note">.{extOf(at.path)} 형식은 윈도우 미리보기로 보여 줘요</div>}
        {index > 0 && (
          <button className="pv-side left" title="앞 사진 (←)" onClick={() => go(index - 1)}>
            <ChevronIcon width={26} height={26} style={{ transform: "rotate(180deg)" }} />
          </button>
        )}
        {index < list.length - 1 && (
          <button className="pv-side right" title="다음 사진 (→)" onClick={() => go(index + 1)}>
            <ChevronIcon width={26} height={26} />
          </button>
        )}
      </div>
      {pop && <ContextMenu x={pop.x} y={pop.y} title={nameOf(at.path)} items={menu(at)} onClose={() => setPop(null)} />}
    </div>
  );
}
