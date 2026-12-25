// The only place the UI talks to the Rust backend.
// Every function maps 1:1 to a #[tauri::command] in src-tauri/src/commands.rs.
//
// When the page is opened in a normal browser (npm run dev, no Tauri), a
// mock backend with sample data is used instead, so the UI can be worked on
// without Windows.

import type {
  AppInfo,
  BangjuEvent,
  BangjuGameList,
  BangjuStatus,
  DragDropEvent,
  DropResult,
  FileNote,
  FolderAction,
  FolderCandidate,
  FolderNote,
  GameMark,
  Kind,
  LibrarySnapshot,
  LocaleTools,
  MediaFound,
  MediaKind,
  MediaList,
  MediaProgress,
  NewEntry,
  PlayLog,
  PlaySummary,
  Settings,
  ShowAction,
  Span,
  VideoInfo,
  VideoNotes,
  WallOrder,
  WallpaperState,
  WindowSize,
  WindowSizeAction,
} from "./types";
import { createMockApi } from "./mock";

type Unlisten = () => void;

export interface Api {
  getLibrary(): Promise<LibrarySnapshot>;
  rescan(): Promise<void>;
  refreshIcons(): Promise<void>;
  /** japanese: this time only; leave out = what was chosen for the game */
  launchApp(id: string, asAdmin?: boolean, japanese?: boolean): Promise<void>;
  setJapanese(id: string, on: boolean): Promise<void>;
  localeTools(): Promise<LocaleTools>;
  /** 0.11.0: how much play time is written down so far. */
  playSummary(): Promise<PlaySummary>;
  /** 0.12.0: every play written down, what is being played now, and the marks. */
  playLog(): Promise<PlayLog>;
  /** 0.12.0: put one mark on games ("" = take it off). keys = lib/plays.ts keysOf, best first. */
  setGameMark(items: { keys: string[]; name: string }[], mark: GameMark | ""): Promise<number>;
  /** 0.12.0: a play started or ended, or a mark changed. */
  onPlays(cb: () => void): Promise<Unlisten>;
  openLocation(id: string): Promise<void>;
  setPinned(id: string, pinned: boolean): Promise<void>;
  reorderPins(ids: string[]): Promise<void>;
  renameApp(id: string, name: string | null): Promise<void>;
  setHidden(id: string, hidden: boolean): Promise<void>;
  setKind(id: string, kind: Kind | null): Promise<void>;
  setAppCategories(id: string, categories: string[]): Promise<void>;
  removeEntry(id: string): Promise<void>;
  addCategory(name: string): Promise<void>;
  renameCategory(oldName: string, newName: string): Promise<void>;
  deleteCategory(name: string): Promise<void>;
  reorderCategories(names: string[]): Promise<void>;
  pickFolder(title?: string): Promise<string | null>;
  scanFolder(path: string, depth?: number): Promise<FolderCandidate[]>;
  addFolderEntries(items: NewEntry[], isGame: boolean, pin: boolean): Promise<number>;
  addDroppedPaths(paths: string[]): Promise<DropResult>;
  getSettings(): Promise<Settings>;
  saveSettings(settings: Settings): Promise<Settings>;
  setKeepOpen(keep: boolean): Promise<void>;
  hideWindow(): Promise<void>;
  /** 0.8.0: stay on screen while another window has the focus (uninstallers). front: also come back to the front. */
  holdWindow(on: boolean, front?: boolean): Promise<void>;
  windowSize(action: WindowSizeAction): Promise<WindowSize>;
  openDataDir(): Promise<void>;
  appInfo(): Promise<AppInfo>;
  /** 0.26.0: end for good, asking nothing (App.tsx `tryQuit` asks first). */
  quitApp(): Promise<void>;
  /** 0.26.0: got `onQuit` — from now on the page decides. Without this answer Moa ends by itself after 3 s. */
  quitHeard(): Promise<void>;
  /** 0.26.0: to the front (opened if it was hidden). */
  frontWindow(): Promise<void>;
  /** 0.26.0: 완전히 종료 was asked for outside the page (tray icon, taskbar, Alt+F4). */
  onQuit(cb: () => void): Promise<Unlisten>;
  /** Turn a cached icon path into something an <img> can load. */
  iconUrl(path: string): string;
  onLibraryUpdated(cb: () => void): Promise<Unlisten>;
  onShown(cb: () => void): Promise<Unlisten>;
  /** 0.4.1: the window went away (tidy up now, so nothing changes when it opens again). */
  onHidden(cb: () => void): Promise<Unlisten>;
  onOpenSettings(cb: () => void): Promise<Unlisten>;
  /** Maximized / tall changed (buttons, double-click on the top bar, Win+↑, dragging). */
  onWindowSize(cb: (s: WindowSize) => void): Promise<Unlisten>;
  onDragDrop(cb: (e: DragDropEvent) => void): Promise<Unlisten>;

  // ---- 방주 (A단계): orders go to 방주's counter, see src-tauri/src/engine.rs ----
  /** Link state only (never starts 방주). */
  bangjuStatus(): Promise<BangjuStatus>;
  /** Link to 방주; with start=true a window-less 방주 is started if it is off. */
  bangjuConnect(start: boolean): Promise<BangjuStatus>;
  bangjuDisconnect(): Promise<BangjuStatus>;
  /** Any order from the menu card. Long orders answer {job}; results come as events. */
  bangjuCall<T = unknown>(cmd: string, args?: Record<string, unknown>): Promise<T>;
  /** Open 방주's own window at a screen (usage, dup, games, history, ...). */
  bangjuOpen(tab?: string, program?: string): Promise<void>;
  /** 0.9.0: open 방주's window and start one thing with one folder (중복 찾기 …). */
  bangjuOpenFolder(action: FolderAction, path: string): Promise<void>;
  /** 0.11.0: open 방주's window with what 파일 찾기 found (이름 바꾸기·파일 변환·압축 안 보기·이어서 찾기). */
  bangjuShow(action: ShowAction, what: { paths?: string[]; path?: string; text?: string }): Promise<void>;
  onBangjuEvent(cb: (e: BangjuEvent) => void): Promise<Unlisten>;
  onBangjuStatus(cb: (s: BangjuStatus) => void): Promise<Unlisten>;
  // ---- 방주 게임 (0.4.0) ----
  /** Remember 방주's game list and put its folder games into 게임. Returns how many were added. */
  syncBangjuGames(list: BangjuGameList): Promise<number>;
  /** The last game list from 방주 (null = never). Never contacts 방주. */
  bangjuGamesCached(): Promise<BangjuGameList | null>;
  /** Full paths of the programs running now (read-only process list). */
  runningExes(): Promise<string[]>;
  /** Open a folder / show a file in Explorer. */
  revealPath(path: string): Promise<void>;
  /** 0.11.1: open Windows' recycle bin window. */
  openRecycleBin(): Promise<void>;
  /** 0.9.0: open a picture, video, sound, archive or document with its own program (never something that runs). */
  openFile(path: string): Promise<void>;
  // ---- 0.5.0 ----
  /** Open a web page in the default browser (https only). Moa reads nothing from it. */
  openUrl(url: string): Promise<void>;
  /** Pick one picture file (own cover for a game). */
  pickImage(): Promise<string | null>;
  /** 0.12.0: pick files (이름 바꾸기 · 0.13.0 파일 변환). */
  pickFiles(title: string): Promise<string[]>;
  /** 0.16.0: small icons of program files (path → picture file). Left out = no icon. */
  fileIcons(paths: string[]): Promise<Record<string, string>>;
  // ---- 0.17.0 갤러리 · 음악 (src-tauri/src/media.rs) ----
  /** Photos or songs in the picked folders. read: also look into the new ones (dates, titles). */
  mediaList<T>(kind: MediaKind, read: boolean): Promise<MediaList<T>>;
  onMediaProgress(cb: (p: MediaProgress) => void): Promise<Unlisten>;
  addMediaFolder(kind: MediaKind, path: string): Promise<Settings>;
  removeMediaFolder(kind: MediaKind, path: string): Promise<Settings>;
  /** 0.18.0: what is remembered of those folders, without looking at the disk */
  mediaKnown<T>(kind: MediaKind): Promise<T[]>;
  /** 0.18.2: the small pictures of these files ([path, mtime]) are made while nothing else waits. [] = stop. */
  mediaAhead(files: [string, number][], size: number): Promise<void>;
  onMediaFound<T>(cb: (f: MediaFound<T>) => void): Promise<() => void>;
  /** Windows' own 사진 / 음악 / 동영상 folder (null = none). */
  mediaPlace(kind: MediaKind): Promise<string | null>;
  /** Address of a file in those folders. thumb = the small picture (px), cover = a song's album picture (px). v = its time, so a changed file is loaded again. */
  mediaUrl(path: string, what?: { thumb?: number; cover?: number; v?: number }): string;
  // ---- 0.18.0 영상 ----
  setFullscreen(on: boolean): Promise<boolean>;
  /** 0.18.3: Windows moves the window with the mouse from here on (the left button is down). */
  dragWindow(): Promise<void>;
  /** What is in the video. Fails with a message when 방주's ffmpeg is not there. */
  videoInfo(path: string): Promise<VideoInfo>;
  /** The video as pieces of mp4 from `from` seconds on. remake = the picture too, safe = without the graphics card. */
  videoOpen(path: string, from: number, audio: number | null, remake: boolean, safe: boolean): Promise<{ id: number; encoder: string }>;
  /** The next piece. Empty = the end. */
  videoRead(id: number): Promise<ArrayBuffer>;
  videoClose(id: number): Promise<void>;
  /** Subtitle files near the video. */
  videoSubtitles(path: string): Promise<string[]>;
  /** track = one inside the video, else `path` is a subtitle file. */
  subtitleText(path: string, track: number | null): Promise<string>;
  /** Opening / ending found by comparing the sound with other episodes (path → where). */
  videoSongs(path: string, others: string[]): Promise<Record<string, { op: Span | null; ed: Span | null }>>;
  /** Where a part marked in another episode is in this one. */
  videoClip(path: string, clip: { path: string; from: number; to: number }): Promise<Span | null>;
  /** Nobody waits for subtitles / openings any more. */
  videoStop(): Promise<void>;
  videoNotes(): Promise<VideoNotes>;
  videoNote(part: "files" | "folders", key: string, value: FileNote | FolderNote | null): Promise<void>;
  // ---- 0.24.0 바탕화면 변경기 (src-tauri/src/wallpaper.rs) ----
  /** What is on the monitors now. start: the person pressed [바탕화면 변경기 켜기] (else it is never started). */
  wallpaperState(start: boolean): Promise<WallpaperState>;
  /** 이전 · 다음 · 즐겨찾기 · 다시 안 보기 · 프로필 · its own windows. */
  wallpaperOrder<T = unknown>(cmd: WallOrder, args?: Record<string, unknown>): Promise<T>;
  /** 멈춤 · 방해 금지 · 다시 시작, pressed by the person. monitor null = all, minutes 0 = until it is started again. */
  wallpaperHold(what: "pause" | "dnd" | "resume", monitor: number | null, minutes: number): Promise<string>;
  /** Something changed there ("status" → ask wallpaperState again, "settings" → settings.get). */
  onWallpaper(cb: (what: "status" | "settings") => void): Promise<Unlisten>;
  // ---- 0.8.0 ----
  /** Where Steam / Epic / Store things are uninstalled (their own window). */
  openUninstallPage(store: string, appid?: string): Promise<void>;
}

export const isTauri = typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

async function createTauriApi(): Promise<Api> {
  const { invoke, convertFileSrc } = await import("@tauri-apps/api/core");
  const { listen } = await import("@tauri-apps/api/event");
  const { getCurrentWebview } = await import("@tauri-apps/api/webview");

  return {
    getLibrary: () => invoke("get_library"),
    rescan: () => invoke("rescan"),
    refreshIcons: () => invoke("refresh_icons"),
    launchApp: (id, asAdmin = false, japanese) => invoke("launch_app", { id, asAdmin, japanese: japanese ?? null }),
    setJapanese: (id, on) => invoke("set_japanese", { id, on }),
    localeTools: () => invoke("locale_tools"),
    playSummary: () => invoke("play_summary"),
    playLog: () => invoke("play_log"),
    setGameMark: (items, mark) => invoke("set_game_mark", { items, mark }),
    onPlays: (cb) => listen("launcher:plays", () => cb()),
    openLocation: (id) => invoke("open_location", { id }),
    setPinned: (id, pinned) => invoke("set_pinned", { id, pinned }),
    reorderPins: (ids) => invoke("reorder_pins", { ids }),
    renameApp: (id, name) => invoke("rename_app", { id, name }),
    setHidden: (id, hidden) => invoke("set_hidden", { id, hidden }),
    setKind: (id, kind) => invoke("set_kind", { id, kind }),
    setAppCategories: (id, categories) => invoke("set_app_categories", { id, categories }),
    removeEntry: (id) => invoke("remove_entry", { id }),
    addCategory: (name) => invoke("add_category", { name }),
    renameCategory: (oldName, newName) => invoke("rename_category", { old: oldName, new: newName }),
    deleteCategory: (name) => invoke("delete_category", { name }),
    reorderCategories: (names) => invoke("reorder_categories", { names }),
    pickFolder: (title) => invoke("pick_folder", { title: title ?? null }),
    scanFolder: (path, depth) => invoke("scan_folder", { path, depth }),
    addFolderEntries: (items, isGame, pin) => invoke("add_folder_entries", { items, isGame, pin }),
    addDroppedPaths: (paths) => invoke("add_dropped_paths", { paths }),
    getSettings: () => invoke("get_settings"),
    saveSettings: (settings) => invoke("save_settings", { settings }),
    setKeepOpen: (keep) => invoke("set_keep_open", { keep }),
    hideWindow: () => invoke("hide_window"),
    holdWindow: (on, front = false) => invoke("hold_window", { on, front }),
    windowSize: (action) => invoke("window_size", { action }),
    openDataDir: () => invoke("open_data_dir"),
    appInfo: () => invoke("app_info"),
    quitApp: () => invoke("quit_app"),
    quitHeard: () => invoke("quit_heard"),
    frontWindow: () => invoke("front_window"),
    onQuit: (cb) => listen("launcher:quit", () => cb()),
    iconUrl: (path) => convertFileSrc(path),
    onLibraryUpdated: (cb) => listen("library-updated", () => cb()),
    onShown: (cb) => listen("launcher:shown", () => cb()),
    onHidden: (cb) => listen("launcher:hidden", () => cb()),
    onOpenSettings: (cb) => listen("launcher:open-settings", () => cb()),
    onWindowSize: (cb) => listen<WindowSize>("launcher:window-size", (e) => cb(e.payload)),
    onDragDrop: (cb) =>
      getCurrentWebview().onDragDropEvent((event) => {
        const p = event.payload;
        if (p.type === "drop") cb({ type: "drop", paths: p.paths });
        else if (p.type === "leave") cb({ type: "leave" });
        else cb({ type: p.type });
      }),
    bangjuStatus: () => invoke("bangju_status"),
    bangjuConnect: (start) => invoke("bangju_connect", { start }),
    bangjuDisconnect: () => invoke("bangju_disconnect"),
    bangjuCall: (cmd, args) => invoke("bangju_call", { cmd, args: args ?? {} }),
    bangjuOpen: (tab, program) => invoke("bangju_open", { tab: tab ?? null, program: program ?? null }),
    bangjuOpenFolder: (action, path) => invoke("bangju_open_folder", { action, path }),
    bangjuShow: (action, w) => invoke("bangju_show", { action, paths: w.paths ?? null, path: w.path ?? null, text: w.text ?? null }),
    onBangjuEvent: (cb) => listen<BangjuEvent>("bangju:event", (e) => cb(e.payload)),
    onBangjuStatus: (cb) => listen<BangjuStatus>("bangju:status", (e) => cb(e.payload)),
    syncBangjuGames: (list) => invoke("sync_bangju_games", { list }),
    bangjuGamesCached: async () => {
      const v = await invoke<BangjuGameList | null>("bangju_games_cached");
      return v && Array.isArray(v.games) ? v : null;
    },
    runningExes: () => invoke("running_exes"),
    fileIcons: (paths) => invoke("file_icons", { paths }),
    revealPath: (path) => invoke("reveal_path", { path }),
    openRecycleBin: () => invoke("open_recycle_bin"),
    openFile: (path) => invoke("open_file", { path }),
    openUrl: (url) => invoke("open_url", { url }),
    pickImage: () => invoke("pick_image"),
    pickFiles: (title) => invoke("pick_files", { title }),
    mediaList: (kind, read) => invoke("media_list", { kind, read }),
    onMediaProgress: (cb) => listen<MediaProgress>("media:progress", (e) => cb(e.payload)),
    addMediaFolder: (kind, path) => invoke("add_media_folder", { kind, path }),
    removeMediaFolder: (kind, path) => invoke("remove_media_folder", { kind, path }),
    mediaKnown: (kind) => invoke("media_known", { kind }),
    mediaAhead: (files, size) => invoke("media_ahead", { files, size }),
    onMediaFound: (cb) => listen("media:found", (e) => cb(e.payload as never)),
    setFullscreen: (on) => invoke("set_fullscreen", { on }),
    dragWindow: () => invoke("plugin:window|start_dragging"),
    videoInfo: (path) => invoke("video_info", { path }),
    videoOpen: (path, from, audio, remake, safe) => invoke("video_open", { path, from, audio, remake, safe }),
    videoRead: (id) => invoke("video_read", { id }),
    videoClose: (id) => invoke("video_close", { id }),
    videoSubtitles: (path) => invoke("video_subtitles", { path }),
    subtitleText: (path, track) => invoke("subtitle_text", { path, track }),
    videoSongs: (path, others) => invoke("video_songs", { path, others }),
    videoClip: (path, clip) => invoke("video_clip", { path, clip }),
    videoStop: () => invoke("video_stop"),
    videoNotes: () => invoke("video_notes"),
    videoNote: (part, key, value) => invoke("video_note", { part, key, value }),
    mediaPlace: (kind) => invoke("media_places", { kind }),
    mediaUrl: (path, w) => {
      const q = [w?.thumb ? `k=thumb&s=${w.thumb}` : w?.cover ? `k=cover&s=${w.cover}` : "", w?.v ? `v=${w.v}` : ""].filter(Boolean).join("&");
      return convertFileSrc(path, "moamedia") + (q ? "?" + q : "");
    },
    wallpaperState: (start) => invoke("wallpaper_state", { start }),
    wallpaperOrder: (cmd, args) => invoke("wallpaper_order", { cmd, args: args ?? {} }),
    wallpaperHold: (what, monitor, minutes) => invoke("wallpaper_hold", { what, monitor, minutes }),
    onWallpaper: (cb) => listen<"status" | "settings">("wallpaper:changed", (e) => cb(e.payload)),
    openUninstallPage: (store, appid) => invoke("open_uninstall_page", { store, appid: appid ?? null }),
  };
}

let apiPromise: Promise<Api> | null = null;

export function getApi(): Promise<Api> {
  if (!apiPromise) apiPromise = isTauri ? createTauriApi() : Promise.resolve(createMockApi());
  return apiPromise;
}

/** Turn any thrown value (Rust returns plain strings) into a message. */
export function errorText(e: unknown): string {
  if (typeof e === "string") return e;
  if (e instanceof Error) return e.message;
  return String(e);
}
