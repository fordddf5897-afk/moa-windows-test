// 0.17.0 [음악] 탭: 고른 폴더의 노래를 곡·앨범·가수·폴더로 보고 재생한다. 파일은 바꾸거나 지우지 않는다.
// 소리는 lib/player.ts, 아래쪽 플레이어는 PlayerBar.tsx.

import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { errorText, type Api } from "../lib/api";
import { setMany } from "../lib/dragPick";
import { dupItems } from "../lib/dupMenu";
import type { Section } from "../lib/grid";
import { step } from "../lib/grid";
import { extText } from "../lib/kind";
import { extOf, folderOf, matcher, songShelf, useShelf } from "../lib/media";
import { artistOf, canPlay, groupSongs, inAlbum, lengthText, longText, searchText, sortSongs, titleOf, type SongGroup, type SongSort } from "../lib/music";
import { player, usePlayer } from "../lib/player";
import { Stops, useSideButtons } from "../lib/stops";
import { videoPlayer } from "../lib/videoPlayer";
import type { DupArgs, MusicViewKind, Settings, Song } from "../lib/types";
import { ConfirmDialog, type ConfirmState } from "./ConfirmDialog";
import { ContextMenu, type MenuItem } from "./ContextMenu";
import { FolderIcon, PauseIcon, PlayIcon, RefreshIcon, ShuffleIcon } from "./Icons";
import { MediaFoldersDialog, MediaStart, useMediaFolders, WalkNote } from "./MediaFolders";
import { Cover } from "./PlayerBar";
import { HeaderCell, nextSort, useColumnWidths, type Sort } from "./Table";
import { ViewBar } from "./ViewBar";
import { VirtualGrid, type GridHandle } from "./VirtualGrid";

const VIEW: Record<MusicViewKind, string> = { songs: "곡", albums: "앨범", artists: "가수", folders: "폴더" };
const ROW = { min: 0, gap: 0, cellH: 40, headH: 0 };
const CARD = { min: 150, gap: 14, extra: 50, headH: 0 };
const LINE = { min: 0, gap: 0, cellH: 52, headH: 0 };

interface Stop {
  view: MusicViewKind;
  key: string | null;
}
/** 다른 탭에 갔다 와도 그대로 */
const kept = {
  stops: null as Stops<Stop> | null,
  text: "", open: null as string | null, sel: new Set<string>(), sort: { key: "title", desc: false } as Sort<SongSort>, scroll: {} as Record<string, { top: number }> };
const scrollOf = (k: string) => (kept.scroll[k] ??= { top: 0 });
const num = (n: number) => n.toLocaleString();

interface Props {
  api: Api;
  settings: Settings;
  onSettings: (s: Settings) => void;
  savePatch: (p: Partial<Settings>) => void;
  onToast: (msg: string) => void;
  /** 0.19.0: 중복 찾기로 */
  onDup: (want: DupArgs) => void;
}

export function MusicView({ api, settings, onSettings, savePatch, onToast, onDup }: Props) {
  const shelf = useShelf(songShelf);
  const pl = usePlayer();
  const roots = settings.musicFolders;
  const view = settings.musicView;
  const [text, setText] = useState(kept.text);
  const [openKey, setOpenKey] = useState(kept.open);
  const [sel, setSel] = useState(kept.sel);
  const [sort, setSort] = useState(kept.sort);
  const [cur, setCur] = useState(-1);
  const [menu, setMenu] = useState<{ x: number; y: number; title: string; items: MenuItem[] } | null>(null);
  const [folders, setFolders] = useState(false);
  const [ask, setAsk] = useState<ConfirmState | null>(null);
  const grid = useRef<GridHandle<Song> | null>(null);
  Object.assign(kept, { text, open: openKey, sel, sort });

  const reload = useCallback(() => void songShelf.load(api, true), [api]);
  const media = useMediaFolders(api, "music", onSettings, reload, onToast);
  useEffect(() => {
    if (roots.length) void songShelf.load(api);
    else setFolders(false); // 다 뺐으면 처음 안내로
  }, [api, roots.length]);

  const all = shelf.items;
  const found = useMemo(() => {
    if (!text.trim()) return all ?? [];
    const fits = matcher(text);
    return (all ?? []).filter((s) => fits(searchText(s)));
  }, [all, text]);
  const groups = useMemo(() => (view === "songs" ? [] : groupSongs(found, view, roots)), [found, view, roots]);
  const group = view === "songs" ? null : (groups.find((g) => g.key === openKey) ?? null);
  const songs = useMemo(() => {
    if (view !== "songs" && !group) return [];
    const list = group ? group.songs : found;
    if (group && sort.key === null) return list; // 앨범을 열면 번호 순서 그대로
    return sortSongs(list, sort.key ?? "title", sort.desc);
  }, [view, group, found, sort]);
  /** 앨범·가수·폴더 목록에서는 고른 묶음의 노래 (묶음 차례대로) */
  const picked = useMemo(() => (sel.size ? (view === "songs" || group ? songs : groups.flatMap((g) => g.songs)).filter((s) => sel.has(s.path)) : []), [songs, groups, group, view, sel]);
  const fullSel = useMemo(() => new Set(sel.size && view !== "songs" && !group ? groups.filter((g) => g.songs.every((s) => sel.has(s.path))).map((g) => g.key) : []), [sel, groups, view, group]);
  const songSections = useMemo<Section<Song>[]>(() => [{ key: "", title: "", items: songs }], [songs]);
  const groupSections = useMemo<Section<SongGroup>[]>(() => [{ key: "", title: "", items: groups }], [groups]);
  const nowPath = pl.q.list[pl.q.at]?.song.path;

  const doing = (f: () => Promise<unknown>) => void f().catch((e) => onToast(errorText(e)));
  kept.stops ??= new Stops<Stop>({ view, key: openKey }, (a, b) => a.view === b.view && a.key === b.key);
  const go = (v: MusicViewKind, key: string | null) => {
    kept.stops!.go({ view: v, key });
    show(v, key);
  };
  // 마우스 뒤로·앞으로 = 들렀던 앨범·가수·폴더로
  useSideButtons((d) => {
    if (videoPlayer.get().item || live.current.layer) return false;
    const m = kept.stops!.move(d);
    if (!m) return false;
    show(m.to.view, m.to.key);
  });
  const show = (v: MusicViewKind, key: string | null) => {
    if (v !== view) savePatch({ musicView: v });
    setOpenKey(key);
    setSel(new Set());
    setCur(-1);
    setSort(v === "songs" ? { key: "title", desc: false } : { key: null, desc: false });
  };
  /** 이 곡부터, 보이는 순서대로 */
  const play = (s: Song, from: Song[]) => {
    if (canPlay(s)) return void player.play(from, s);
    setAsk({
      title: "다른 프로그램으로 열기",
      lines: s.cloud
        ? [`'${titleOf(s)}'은(는) OneDrive에만 있고 아직 이 PC에는 없어요.`, "열면 윈도우가 내려받아요."]
        : [`모아는 .${extOf(s.path)} 형식을 재생하지 못해요. PC에서 쓰는 음악 프로그램으로 열까요?`],
      confirmText: "열기",
      onConfirm: () => doing(() => api.openFile(s.path)),
    });
  };
  const playAll = (list: Song[], shuffle: boolean) => {
    if (!player.play(list, undefined, shuffle)) onToast("모아에서 재생할 수 있는 곡이 없어요.");
  };
  const add = (list: Song[], where: "next" | "end") => {
    const n = player.add(list, where);
    onToast(n ? `${num(n)}곡을 ${where === "next" ? "다음에 재생해요" : "재생 목록 끝에 넣었어요"}` : "모아에서 재생할 수 있는 곡이 없어요.");
  };
  const copy = (paths: string[]) =>
    void navigator.clipboard.writeText(paths.join("\n")).then(
      () => onToast(paths.length > 1 ? `경로 ${num(paths.length)}개를 복사했어요` : "경로를 복사했어요"),
      () => onToast("복사하지 못했어요."),
    );
  const set = useCallback((keys: string[], on: boolean) => setSel((s) => setMany(s, keys, on)), []);
  const setGroup = (keys: string[], on: boolean) => {
    const want = new Set(keys);
    set(groups.filter((g) => want.has(g.key)).flatMap((g) => g.songs.map((s) => s.path)), on);
  };
  const keyOfGroup = (s: Song, by: "albums" | "artists") => groupSongs(all ?? [], by, roots).find((g) => g.songs.includes(s))?.key ?? null;

  // Space = 재생·일시정지, 화살표 = 옮겨 가기, Enter = 이 곡 재생, Esc = 선택 해제 → 앨범 목록으로
  const live = useRef({ cur, songs, sel, group, play, layer: false, go, view });
  live.current = { cur, songs, sel, group, play, layer: !!menu || folders || !!ask, go, view };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const v = live.current;
      if (v.layer || videoPlayer.get().item || e.isComposing || e.altKey || e.metaKey || e.shiftKey || document.querySelector(".modal-backdrop, .menu-backdrop") || document.body.classList.contains("picking")) return;
      const t = e.target as HTMLElement | null;
      const box = t?.closest?.<HTMLInputElement>("textarea, select, input:not([type=checkbox]):not([type=range])");
      if (box && !(box.closest(".top") && !box.value)) return;
      if (e.ctrlKey) {
        if (e.key === "ArrowRight") player.next();
        else if (e.key === "ArrowLeft") player.prev();
        else return;
      } else {
        const onButton = !!t?.closest?.("button, input[type=range]");
        const dir = ({ ArrowUp: "up", ArrowDown: "down" } as const)[e.key as "ArrowUp"];
        if (e.key === " " && player.song && !t?.closest?.("button")) player.toggle();
        else if (dir && !onButton && grid.current && v.songs.length) {
          const i = step(grid.current.layout, v.cur, dir);
          setCur(i);
          grid.current.reveal(i);
        } else if (e.key === "Enter" && !onButton && v.songs[v.cur]) v.play(v.songs[v.cur], v.songs);
        else if (e.key === "Escape" && v.sel.size) setSel(new Set());
        else if (e.key === "Escape" && v.group) v.go(v.view, null);
        else return;
      }
      e.preventDefault();
      e.stopImmediatePropagation();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);

  const wide = Math.max(0, window.innerWidth - 790);
  const { widths, startResize } = useColumnWidths([260 + wide * 0.4, 160 + wide * 0.25, 170 + wide * 0.35, 60, 60]);
  const cols = { gridTemplateColumns: `40px ${widths.map((w) => w + "px").join(" ")}` };
  const onSort = (k: SongSort) => setSort((s) => nextSort(s, k));

  const listMenu = (list: Song[]): MenuItem[] => [
    { label: "재생", onClick: () => playAll(list, false) },
    { label: "셔플로 재생", onClick: () => playAll(list, true) },
    { label: "다음에 재생", onClick: () => add(list, "next") },
    { label: "재생 목록 끝에 추가", onClick: () => add(list, "end") },
  ];
  const songMenu = (s: Song): MenuItem[] => {
    if (sel.has(s.path) && picked.length > 1)
      return [...listMenu(picked), { label: `경로 ${num(picked.length)}개 복사`, separatorBefore: true, onClick: () => copy(picked.map((x) => x.path)) }, { label: "선택 해제", onClick: () => setSel(new Set()) }, ...dupItems(picked.map((x) => x.path), "audio", roots, onDup)];
    return [
      { label: canPlay(s) ? "여기부터 재생" : "다른 프로그램으로 열기…", onClick: () => play(s, songs) },
      ...(canPlay(s)
        ? [
            { label: "다음에 재생", onClick: () => add([s], "next") },
            { label: "재생 목록 끝에 추가", onClick: () => add([s], "end") },
          ]
        : []),
      ...(s.album && !(view === "albums" && group) ? [{ label: "이 앨범 보기", separatorBefore: true, onClick: () => go("albums", keyOfGroup(s, "albums")) }] : []),
      ...(artistOf(s) && !(view === "artists" && group) ? [{ label: "이 가수의 곡 보기", onClick: () => go("artists", keyOfGroup(s, "artists")) }] : []),
      { label: "폴더에서 보기", separatorBefore: true, onClick: () => doing(() => api.revealPath(s.path)) },
      { label: "다른 프로그램으로 열기", onClick: () => doing(() => api.openFile(s.path)) },
      { label: "경로 복사", onClick: () => copy([s.path]) },
      ...(s.cloud ? [] : dupItems([s.path], "audio", roots, onDup)),
    ];
  };

  if (!roots.length) return <MediaStart api={api} kind="music" onAdd={(p) => void media.add(p)} onAsk={() => void media.ask()} />;

  const row = (s: Song, i: number, style: CSSProperties) => {
    const now = s.path === nowPath;
    return (
      <div
        key={s.path}
        data-pick={s.path}
        role="row"
        aria-selected={sel.has(s.path)}
        className={"mu-row" + (sel.has(s.path) ? " picked" : "") + (cur === i ? " cur" : "") + (now ? " now" : "") + (canPlay(s) ? "" : " off")}
        style={{ ...style, ...cols }}
        title={`${titleOf(s)}\n${[artistOf(s), s.album].filter(Boolean).join(" · ")}\n${s.path}${s.cloud ? "\n☁ OneDrive에만 있어요" : ""}`}
        onClick={(e) => !(e.target as HTMLElement).closest("button") && setCur(i)}
        onDoubleClick={(e) => !(e.target as HTMLElement).closest("button") && play(s, songs)}
        onContextMenu={(e) => {
          e.preventDefault();
          setCur(i);
          setMenu({ x: e.clientX, y: e.clientY, title: titleOf(s), items: songMenu(s) });
        }}
      >
        <span className="mu-no">
          <span>{s.cloud ? "☁" : group && view === "albums" && s.track ? s.track : ""}</span>
          <button tabIndex={-1} aria-label={now && pl.playing ? "일시정지" : `${titleOf(s)} 재생`} onClick={() => (now ? player.toggle() : play(s, songs))}>
            {now && pl.playing ? <PauseIcon width={14} height={14} /> : <PlayIcon width={14} height={14} />}
          </button>
        </span>
        <span className="mu-title">{titleOf(s)}</span>
        <span className="mu-cell">{artistOf(s)}</span>
        <span className="mu-cell">{s.album}</span>
        <span className="mu-cell">{extText(s.path)}</span>
        <span className="mu-cell right">{s.secs ? lengthText(s.secs) : ""}</span>
      </div>
    );
  };
  const groupMenu = (g: SongGroup, x: number, y: number) =>
    setMenu({
      x,
      y,
      title: g.name,
      items: [...listMenu(fullSel.has(g.key) && fullSel.size > 1 ? picked : g.songs), { label: "폴더에서 보기", separatorBefore: true, onClick: () => doing(() => api.revealPath(folderOf(g.songs[0].path))) }, ...(view === "folders" ? [{ label: "이 폴더에서 중복 찾기", separatorBefore: true, onClick: () => onDup({ folders: [folderOf(g.songs[0].path)], kind: "audio" as const }) }] : [])],
    });
  const card = (g: SongGroup, _i: number, style: CSSProperties) => (
    <div
      key={g.key || "-"}
      role="gridcell"
      tabIndex={0}
      data-pick={g.key}
      aria-selected={fullSel.has(g.key)}
      className={(view === "albums" ? "mu-card" : "mu-line") + (fullSel.has(g.key) ? " picked" : "")}
      style={style}
      title={`${g.name}\n${g.sub}`}
      onClick={(e) => !(e.target as HTMLElement).closest("button") && go(view, g.key)}
      onKeyDown={(e) => e.key === "Enter" && e.target === e.currentTarget && (e.stopPropagation(), go(view, g.key))}
      onContextMenu={(e) => {
        e.preventDefault();
        groupMenu(g, e.clientX, e.clientY);
      }}
    >
      {view === "albums" && <Cover api={api} song={g.songs[0]} px={256} />}
      <span className="mu-card-text">
        <b>{g.name}</b>
        <span className="muted">{g.sub}</span>
      </span>
      <button className="mu-card-play" tabIndex={-1} aria-label={`${g.name} 재생`} title="재생" onClick={() => playAll(g.songs, false)}>
        <PlayIcon />
      </button>
    </div>
  );

  const none = view === "songs" || group ? !songs.length : !groups.length;
  const total = found.reduce((a, s) => a + s.secs, 0);
  return (
    <div className="mv">
      <div className="mv-bar">
        <ViewBar choices={[{ label: "보기", value: VIEW[view], items: (Object.keys(VIEW) as MusicViewKind[]).map((k) => ({ label: VIEW[k], checked: k === view, onClick: () => go(k, null) })) }]} />
        <button className="btn small primary" disabled={!found.length} onClick={() => playAll(view === "songs" || group ? songs : [...found].sort(inAlbum), false)}>
          <PlayIcon width={13} height={13} /> {text.trim() || group ? "재생" : "모두 재생"}
        </button>
        <button className="btn small" disabled={!found.length} onClick={() => playAll(group ? group.songs : found, true)}>
          <ShuffleIcon width={14} height={14} /> 셔플
        </button>
        <span className="rn-gap" />
        <input className="text-input compact mv-find" placeholder="제목·가수·앨범으로 찾기" value={text} spellCheck={false} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === "Escape" && text && (e.stopPropagation(), setText(""))} />
        <button className={"icon-btn" + (shelf.busy ? " spinning" : "")} title="새로 고침" disabled={!!shelf.busy} onClick={reload}>
          <RefreshIcon />
        </button>
        <button className="btn small" onClick={() => setFolders(true)} title={roots.join("\n")}>
          <FolderIcon width={15} height={15} /> 폴더 {roots.length}
        </button>
      </div>
      {group ? (
        <div className="mu-open">
          <button className="btn small ghost" onClick={() => go(view, null)} title={`${VIEW[view]} 목록으로 (Esc, 마우스 뒤로 버튼)`}>
            ← {VIEW[view]}
          </button>
          {view === "albums" && <Cover api={api} song={group.songs[0]} px={128} />}
          <span className="mu-card-text">
            <b>{group.name}</b>
            <span className="muted">
              {group.sub}
              {view === "albums" && ` · ${longText(group.songs.reduce((a, s) => a + s.secs, 0))}`}
            </span>
          </span>
        </div>
      ) : (
        <div className="mv-note muted" role="status">
          {all ? `${view === "songs" ? "" : `${VIEW[view]} ${num(groups.length)}개 · `}${num(found.length)}곡${total ? ` · ${longText(total)}` : ""}` : "노래를 찾는 중…"}
          <WalkNote shelf={shelf} what="제목·가수" />
        </div>
      )}
      {/* 곡 목록과 앨범 목록은 다른 상자라서 저마다 보던 곳을 기억한다 */}
      <div className={"mv-scroll" + (view === "songs" || group ? " table" : "")} data-scroller key={view + (group ? "|" + group.key : "")}>
        {view === "songs" || group ? (
          <div className="mu-table">
            <div className="mu-row head" style={cols}>
              <span />
              <HeaderCell label="제목" sortKey="title" sort={sort} onSort={onSort} index={0} onResizeStart={startResize} />
              <HeaderCell label="가수" sortKey="artist" sort={sort} onSort={onSort} index={1} onResizeStart={startResize} />
              <HeaderCell label="앨범" sortKey="album" sort={sort} onSort={onSort} index={2} onResizeStart={startResize} />
              <HeaderCell label="종류" sortKey="kind" sort={sort} onSort={onSort} index={3} onResizeStart={startResize} />
              <HeaderCell label="길이" sortKey="secs" sort={sort} onSort={onSort} align="right" />
            </div>
            {all && none && !shelf.busy && <div className="empty">{text ? "맞는 곡이 없어요." : "고른 폴더에 노래가 없어요."}</div>}
            <VirtualGrid sections={songSections} keyOf={(s) => s.path} size={ROW} render={row} isOn={(k) => sel.has(k)} onPick={set} handle={grid} scroll={scrollOf(view + (group?.key ?? ""))} resetKey={`${sort.key}${sort.desc}|${text}`} sticky={34} label="노래" />
          </div>
        ) : (
          <>
            {all && none && !shelf.busy && <div className="empty">{text ? "맞는 곡이 없어요." : "고른 폴더에 노래가 없어요."}</div>}
            <VirtualGrid sections={groupSections} keyOf={(g) => g.key} size={view === "albums" ? CARD : LINE} render={card} isOn={(k) => fullSel.has(k)} onPick={setGroup} scroll={scrollOf(view)} resetKey={text} label={VIEW[view]} />
          </>
        )}
      </div>
      {picked.length > 0 && (
        <div className="us-pickbar">
          <span>
            <b>{num(picked.length)}곡</b> 선택 · {longText(picked.reduce((a, s) => a + s.secs, 0))}
          </span>
          <button className="btn small ghost" onClick={() => setSel(new Set())}>
            선택 해제
          </button>
          <button className="btn small" onClick={() => add(picked, "end")}>
            재생 목록에 추가
          </button>
          <button className="btn small primary" onClick={() => playAll(picked, false)}>
            재생
          </button>
        </div>
      )}
      {menu && <ContextMenu x={menu.x} y={menu.y} title={menu.title} items={menu.items} onClose={() => setMenu(null)} />}
      {folders && <MediaFoldersDialog kind="music" folders={roots} missing={shelf.missing} leftOut={shelf.leftOut} settings={settings} savePatch={savePatch} onChanged={reload} onAsk={() => void media.ask()} onRemove={(p) => void media.remove(p)} onClose={() => setFolders(false)} />}
      {ask && <ConfirmDialog {...ask} onClose={() => setAsk(null)} />}
    </div>
  );
}
