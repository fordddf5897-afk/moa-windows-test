// 0.17.0 [갤러리] 탭: 고른 폴더의 사진과 영상을 달별·폴더별로 보고, 크게 보고, 보관함으로 지운다.
// 보기만 할 때는 방주가 없어도 된다. 지울 때만 방주에 맡긴다 (search.hold, place = gallery → [기록]에서 되돌린다).
// 영상은 누르면 모아 안에서 재생한다 (0.18.0, lib/videoPlayer.ts).

import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { errorText, type Api } from "../lib/api";
import { setMany } from "../lib/dragPick";
import { dupItems } from "../lib/dupMenu";
import { dayText, groupPhotos, isWebImage, PHOTO_SORTS, photoSort, whenOf } from "../lib/gallery";
import { step } from "../lib/grid";
import { extOf, folderOf, matcher, nameOf, photoShelf, useShelf } from "../lib/media";
import { pickItem } from "../lib/photoPick";
import { useSideButtons } from "../lib/stops";
import { useAhead, useThumb } from "../lib/thumbs";
import type { DupArgs, GalleryGroup, GallerySort, Photo, PickArgs, Settings, Video } from "../lib/types";
import { useVideoOpen, videoPlayer } from "../lib/videoPlayer";
import { fmtSize } from "./BangjuHistory";
import { ContextMenu, type MenuItem } from "./ContextMenu";
import { HoldDialog } from "./HoldDialog";
import { CheckIcon, FolderIcon, PlayIcon, RefreshIcon } from "./Icons";
import { MediaFoldersDialog, MediaStart, useMediaFolders, WalkNote } from "./MediaFolders";
import { PhotoViewer } from "./PhotoViewer";
import { ViewBar, type ViewChoice } from "./ViewBar";
import { VirtualGrid, type GridHandle } from "./VirtualGrid";

const GROUP: Record<GalleryGroup, string> = { month: "달별", folder: "폴더별", kind: "종류별", "": "안 나누기" };
const SIZE = { s: { label: "작게", min: 104 }, m: { label: "보통", min: 156 }, l: { label: "크게", min: 236 } };
type Only = Settings["galleryOnly"];
const ONLY: Record<Only, string> = { all: "모두", photo: "사진만", video: "영상만" };

/** 게임 탭의 정렬과 같게: 이름을 누르면 반대로, ▾ 로 다른 기준 */
function sortChoice(now: GallerySort, set: (v: GallerySort) => void): ViewChoice {
  const s = photoSort(now);
  return {
    label: "정렬",
    value: `${s.label} ${s.arrow}`,
    title: `지금은 ${s.text} · 누르면 ${s.flippedText}`,
    onFlip: () => set(s.flipped),
    items: PHOTO_SORTS.map((x) => {
      const on = x.label === s.label;
      return { label: x.label, checked: on, stay: on, hint: on ? `${s.text} ${s.arrow}` : undefined, onClick: () => set(on ? s.flipped : x.ways[0]) };
    }),
  };
}

/** 다른 탭에 갔다 와도 그대로 */
const kept = { text: "", sel: new Set<string>(), scroll: { top: 0 } };
const num = (n: number) => n.toLocaleString();

/** 작은 사진 하나 */
function Thumb({ api, p, px }: { api: Api; p: Photo; px: number }) {
  const [bad, setBad] = useState("");
  const small = p.cloud ? null : api.mediaUrl(p.path, { thumb: px, v: p.mtime }); // OneDrive 에만 있는 것은 읽으면 내려받게 되므로 건드리지 않는다
  // 윈도우가 썸네일을 못 만들면 사진 파일 그대로
  const url = small && bad.startsWith(small) ? (bad === small && isWebImage(p.path) && p.size < 30_000_000 ? api.mediaUrl(p.path, { v: p.mtime }) : null) : small;
  const { src, ready, onLoad } = useThumb(url);
  if (!url) return <span className="ph-none">{p.cloud ? "☁ OneDrive" : "." + extOf(p.path)}</span>;
  return src ? <img key={src} className={ready ? "on" : ""} src={src} alt="" draggable={false} onLoad={onLoad} onError={() => setBad(url === small ? small! : small + "|")} /> : null;
}

interface Props {
  api: Api;
  settings: Settings;
  onSettings: (s: Settings) => void;
  savePatch: (p: Partial<Settings>) => void;
  onToast: (msg: string) => void;
  onMaximize: () => void;
  /** 0.19.0: 중복 찾기로 */
  onDup: (want: DupArgs) => void;
  /** 0.20.0: 사진 고르기로 */
  onPick: (want: PickArgs) => void;
}

export function GalleryView({ api, settings, onSettings, savePatch, onToast, onMaximize, onDup, onPick }: Props) {
  const shelf = useShelf(photoShelf);
  const roots = settings.galleryFolders;
  const [text, setText] = useState(kept.text);
  const only: Only = ONLY[settings.galleryOnly] ? settings.galleryOnly : "all";
  const setOnly = (galleryOnly: Only) => savePatch({ galleryOnly });
  const [sel, setSel] = useState(kept.sel);
  const [cur, setCur] = useState(-1);
  const [view, setView] = useState<Photo | null>(null);
  const [menu, setMenu] = useState<{ x: number; y: number; p: Photo } | null>(null);
  const [folders, setFolders] = useState(false);
  const [hold, setHold] = useState<string[] | null>(null);
  const grid = useRef<GridHandle<Photo> | null>(null);
  kept.text = text;
  kept.sel = sel;

  const reload = useCallback(() => void photoShelf.load(api, true), [api]);
  const media = useMediaFolders(api, "photos", onSettings, reload, onToast);
  useEffect(() => {
    if (roots.length) void photoShelf.load(api);
    else setFolders(false); // 다 뺐으면 처음 안내로
  }, [api, roots.length]);

  const all = shelf.items;
  const list = useMemo(() => {
    const fits = matcher(text);
    return (all ?? []).filter((p) => (only === "all" || p.video === (only === "video")) && (!text.trim() || fits(nameOf(p.path)) || fits(p.path)));
  }, [all, only, text]);
  const sections = useMemo(() => groupPhotos(list, settings.galleryGroup, settings.gallerySort, roots), [list, settings.galleryGroup, settings.gallerySort, roots]);
  const flat = useMemo(() => sections.flatMap((s) => s.items), [sections]);
  const photos = useMemo(() => flat.filter((p) => !p.video), [flat]);
  const byPath = useMemo(() => new Map((all ?? []).map((p) => [p.path, p])), [all]);
  const picked = useMemo(() => [...sel].flatMap((k) => byPath.get(k) ?? []), [sel, byPath]);
  const videos = useMemo(() => list.filter((p) => p.video).length, [list]);
  const years = useMemo(() => (settings.galleryGroup === "month" ? [...new Set(sections.map((s) => s.key.slice(0, -3)))] : []), [sections, settings.galleryGroup]);

  const doing = (f: () => Promise<unknown>) => void f().catch((e) => onToast(errorText(e)));
  const openOutside = (p: Photo) => doing(() => api.openFile(p.path));
  const open = (p: Photo) => {
    ahead.current = null;
    if (!p.video) return setView(p);
    const videos = flat.filter((x) => x.video).map((x): Video => ({ path: x.path, size: x.size, mtime: x.mtime, secs: 0, codec: "", cloud: x.cloud }));
    void videoPlayer.open(videos.find((x) => x.path === p.path)!, videos);
  };
  const set = useCallback((keys: string[], on: boolean) => setSel((s) => setMany(s, keys, on)), []);
  const ahead = useRef<Photo | null>(null); // 방금 닫은 사진
  const closeView = () => {
    ahead.current = view;
    videoPlayer.forget();
    const i = view ? flat.indexOf(view) : -1;
    setView(null);
    setCur(i);
    grid.current?.reveal(i);
  };
  // 마우스 뒤로 = 크게 보기 닫기, 앞으로 = 방금 보던 사진이나 영상으로
  useSideButtons((d) => {
    if (videoPlayer.get().item || menu || folders || hold) return false;
    if (d < 0) {
      if (!view) return false;
      closeView();
    } else if (view) return false;
    else if (ahead.current) setView(byPath.get(ahead.current.path) ?? null);
    else return videoPlayer.again();
  });
  useEffect(() => videoPlayer.forget(), []);

  // 화살표 = 옮겨 가기, Enter = 크게 보기, Delete = 지우기, Esc = 선택 해제
  const live = useRef({ cur, flat, sel, open, layer: false });
  live.current = { cur, flat, sel, open, layer: !!view || !!menu || folders || !!hold };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const v = live.current;
      if (v.layer || videoPlayer.get().item || e.isComposing || e.ctrlKey || e.altKey || e.metaKey || e.shiftKey || document.querySelector(".modal-backdrop, .menu-backdrop") || document.body.classList.contains("picking")) return;
      const t = e.target as HTMLElement | null;
      const box = t?.closest?.<HTMLInputElement>("textarea, select, input:not([type=checkbox])");
      if (box && !(box.closest(".top") && !box.value)) return; // 맨 위 검색 칸이 비어 있으면 화살표는 갤러리의 것
      if (t?.closest?.("button") && (e.key === "Enter" || e.key === " ")) return;
      const dir = ({ ArrowLeft: "left", ArrowRight: "right", ArrowUp: "up", ArrowDown: "down" } as const)[e.key as "ArrowLeft"];
      if (dir && grid.current) {
        const i = step(grid.current.layout, v.cur, dir);
        setCur(i);
        grid.current.reveal(i);
      } else if (e.key === "Enter" && v.flat[v.cur]) v.open(v.flat[v.cur]);
      else if (e.key === " " && v.flat[v.cur]) set([v.flat[v.cur].path], !v.sel.has(v.flat[v.cur].path));
      else if (e.key === "Delete" && (v.sel.size || v.flat[v.cur])) setHold(v.sel.size ? [...v.sel] : [v.flat[v.cur].path]);
      else if (e.key === "Escape" && v.sel.size) setSel(new Set());
      else return;
      e.preventDefault();
      e.stopImmediatePropagation();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [set]);

  const copy = (paths: string[]) =>
    void navigator.clipboard.writeText(paths.join("\n")).then(
      () => onToast(paths.length > 1 ? `경로 ${num(paths.length)}개를 복사했어요` : "경로를 복사했어요"),
      () => onToast("복사하지 못했어요."),
    );
  const fileMenu = (p: Photo): MenuItem[] => [
    { label: p.video ? "동영상 플레이어로 열기" : "다른 프로그램으로 열기", onClick: () => openOutside(p) },
    { label: "폴더에서 보기", onClick: () => doing(() => api.revealPath(p.path)) },
    { label: "경로 복사", onClick: () => copy([p.path]) },
  ];
  const tileMenu = (p: Photo): MenuItem[] => {
    const many = sel.has(p.path) && sel.size > 1 ? [...sel] : null;
    if (many)
      return [
        { label: `경로 ${num(many.length)}개 복사`, onClick: () => copy(many) },
        { label: "선택 해제", onClick: () => setSel(new Set()) },
        ...dupItems(many, p.video ? "video" : "image", roots, onDup),
        ...(p.video ? [] : [pickItem(folderOf(p.path), onPick, new Set(many.map(folderOf)).size > 1 ? "이 사진이 있는 폴더에서 사진 고르기" : undefined)]),
        { label: `${num(many.length)}개 보관함으로 지우기…`, danger: true, deleteKey: true, separatorBefore: true, onClick: () => setHold(many) },
      ];
    return [
      ...(p.video ? [] : [{ label: "크게 보기", onClick: () => setView(p) }]),
      ...fileMenu(p),
      { label: sel.has(p.path) ? "선택 해제" : "선택", onClick: () => set([p.path], !sel.has(p.path)) },
      ...(p.cloud ? [] : dupItems([p.path], p.video ? "video" : "image", roots, onDup)),
      ...(p.video || p.cloud ? [] : [pickItem(folderOf(p.path), onPick)]),
      { label: "보관함으로 지우기…", danger: true, deleteKey: true, separatorBefore: true, onClick: () => setHold([p.path]) },
    ];
  };

  const min = SIZE[settings.gallerySize]?.min ?? SIZE.m.min;
  const px = min * 1.4 * (window.devicePixelRatio || 1) > 256 ? 512 : 256;
  const size = useMemo(() => ({ min, gap: 6, headH: 38 }), [min]);
  useAhead(api, flat, px, { rest: useVideoOpen(), reading: !!shelf.busy });
  const choice = <K extends string>(all: Record<K, string>, now: K, pick: (k: K) => void): MenuItem[] => (Object.keys(all) as K[]).map((k) => ({ label: all[k], checked: k === now, onClick: () => pick(k) }));

  if (!roots.length)
    return (
      <>
        <MediaStart api={api} kind="photos" onAdd={(p) => void media.add(p)} onAsk={() => void media.ask()} />
      </>
    );

  const tile = (p: Photo, i: number, style: CSSProperties) => (
    <div
      key={p.path}
      data-pick={p.path}
      role="gridcell"
      aria-selected={sel.has(p.path)}
      className={"ph" + (sel.has(p.path) ? " picked" : "") + (cur === i ? " cur" : "")}
      style={style}
      title={`${nameOf(p.path)}\n${dayText(whenOf(p))} · ${fmtSize(p.size)}`}
      onClick={(e) => {
        if ((e.target as HTMLElement).closest(".ph-check")) return;
        setCur(i);
        open(p);
      }}
      onContextMenu={(e) => {
        e.preventDefault();
        setCur(i);
        setMenu({ x: e.clientX, y: e.clientY, p });
      }}
    >
      <Thumb api={api} p={p} px={px} />
      {p.video && (
        <span className="ph-video">
          <PlayIcon width={16} height={16} />
        </span>
      )}
      <button className="ph-check" tabIndex={-1} aria-label={`${nameOf(p.path)} 선택`} title="선택 (Ctrl+누르기나 끌기로도 돼요)" onClick={() => set([p.path], !sel.has(p.path))}>
        <CheckIcon width={14} height={14} strokeWidth={3} />
      </button>
    </div>
  );

  return (
    <div className="mv">
      <div className="mv-bar">
        <ViewBar
          choices={[
            { label: "보기", value: ONLY[only], items: choice(ONLY, only, setOnly) },
            { label: "나눠 보기", value: GROUP[settings.galleryGroup], items: choice(GROUP, settings.galleryGroup, (galleryGroup) => savePatch({ galleryGroup })) },
            sortChoice(settings.gallerySort, (gallerySort) => savePatch({ gallerySort })),
            { label: "크기", value: (SIZE[settings.gallerySize] ?? SIZE.m).label, items: (["s", "m", "l"] as const).map((k) => ({ label: SIZE[k].label, checked: k === settings.gallerySize, onClick: () => savePatch({ gallerySize: k }) })) },
            ...(years.length > 1 ? [{ label: "이동", value: "연도", title: "그 해의 사진으로 바로 가기", items: years.map((y) => ({ label: `${y}년`, onClick: () => grid.current?.toSection(sections.find((s) => s.key.startsWith(y + "-"))!.key) })) }] : []),
          ]}
        />
        <span className="rn-gap" />
        <input className="text-input compact mv-find" placeholder="이름·폴더로 찾기" value={text} spellCheck={false} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === "Escape" && text && (e.stopPropagation(), setText(""))} />
        <button className={"icon-btn" + (shelf.busy ? " spinning" : "")} title="새로 고침" disabled={!!shelf.busy} onClick={reload}>
          <RefreshIcon />
        </button>
        <button className="btn small" onClick={() => setFolders(true)} title={roots.join("\n")}>
          <FolderIcon width={15} height={15} /> 폴더 {roots.length}
        </button>
      </div>
      <div className="mv-note muted" role="status">
        {all ? (
          <>
            사진 {num(list.length - videos)}장{videos > 0 && ` · 영상 ${num(videos)}개`} · {fmtSize(list.reduce((a, p) => a + p.size, 0))}
          </>
        ) : (
          "사진을 찾는 중…"
        )}
        <WalkNote shelf={shelf} what="찍은 날짜" />
      </div>
      <div className="mv-scroll" data-scroller>
        {all && !flat.length && !shelf.busy && <div className="empty">{text || only !== "all" ? "맞는 사진이 없어요." : "고른 폴더에 사진이나 영상이 없어요."}</div>}
        <VirtualGrid sections={sections} keyOf={(p) => p.path} size={size} render={tile} isOn={(k) => sel.has(k)} onPick={set} handle={grid} scroll={kept.scroll} resetKey={[only, settings.galleryGroup, settings.gallerySort, text].join("|")} label="사진" />
      </div>
      {picked.length > 0 && (
        <div className="us-pickbar">
          <span>
            <b>{num(picked.length)}개</b> 선택 · {fmtSize(picked.reduce((a, p) => a + p.size, 0))}
          </span>
          <button className="btn small ghost" onClick={() => setSel(new Set())}>
            선택 해제
          </button>
          <button className="btn small" onClick={() => copy(picked.map((p) => p.path))}>
            경로 복사
          </button>
          <button className="btn small primary" onClick={() => setHold(picked.map((p) => p.path))}>
            보관함으로 지우기…
          </button>
        </div>
      )}
      {menu && <ContextMenu x={menu.x} y={menu.y} title={nameOf(menu.p.path)} items={tileMenu(menu.p)} onClose={() => setMenu(null)} />}
      {view && (
        <PhotoViewer
          api={api}
          list={photos}
          at={view}
          onMove={setView}
          onClose={closeView}
          onDelete={(p) => setHold([p.path])}
          menu={(p) => [...fileMenu(p), { label: "보관함으로 지우기…", danger: true, deleteKey: true, separatorBefore: true, onClick: () => setHold([p.path]) }]}
          onOpen={openOutside}
          onMaximize={onMaximize}
        />
      )}
      {folders && <MediaFoldersDialog kind="photos" folders={roots} missing={shelf.missing} leftOut={shelf.leftOut} settings={settings} savePatch={savePatch} onChanged={reload} onAsk={() => void media.ask()} onRemove={(p) => void media.remove(p)} onClose={() => setFolders(false)} />}
      {hold && (
        <HoldDialog
          api={api}
          from="search"
          args={{ place: "gallery" }}
          items={hold}
          onToast={onToast}
          onClose={(moved) => {
            setHold(null);
            if (!moved.length) return;
            if (view && moved.includes(view.path)) {
              // 크게 보던 사진을 지웠으면 다음 사진으로
              const i = photos.indexOf(view);
              setView(photos.slice(i + 1).find((p) => !moved.includes(p.path)) ?? photos.slice(0, i).reverse().find((p) => !moved.includes(p.path)) ?? null);
            }
            photoShelf.drop(moved);
            set(moved, false);
          }}
        />
      )}
    </div>
  );
}
