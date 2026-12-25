// Fake backend for working on the UI in a normal browser (`npm run dev`).
// Never used inside the real app.

import { mockWallpaper } from "./mockWallpaper";
import type { Api } from "./api";
import type {
  DupGroupRaw,
  DupInfo,
  DupKind,
  DupLevel,
  DupOptions,
  DupRaw,
  DupResult,
  DupState,
  MediaFound,
  MediaProgress,
  OrphanRow,
  Photo,
  Song,
  ProgramRow,
  TraceRow,
  AppView,
  BangjuEvent,
  BangjuGame,
  BangjuGameList,
  BangjuMenuItem,
  BangjuStatus,
  ConvertDetails,
  ConvertKind,
  ConvertStatus,
  ConvertTools,
  FindResult,
  FindRow,
  FindStatus,
  FolderCandidate,
  GameCandidate,
  GameWork,
  HistoryItem,
  HistoryPlace,
  JunkDone,
  JunkKind,
  JunkOptions,
  JunkRaw,
  JunkResult,
  Kind,
  LibrarySnapshot,
  Play,
  PlayLog,
  RenameOptions,
  RenamePreview,
  RenameResult,
  RenameStatus,
  Settings,
  Source,
  StartupRow,
  TaskEnd,
  TaskInfo,
  TaskList,
  TaskRow,
  TaskSafety,
  UsageDir,
  UsageDirRow,
  UsageFileRow,
  UsageHoldCheck,
  UsageHoldItem,
  UsageHoldResult,
  Video,
  UsageKind,
  UsagePlaces,
  UsageSaved,
  WindowSize,
} from "./types";
import { mockPhotoPick, mockPhotoPickBack } from "./mockPhotoPick";
import { mockGameManage, mockGameManageBack } from "./mockGameManage";
import { mockRules, mockRulesBack } from "./mockRules";
import { mockUnwrap, mockUnwrapBack } from "./mockUnwrap";

type Listener = () => void;

/** 진짜 영상으로 보는 미리보기 서버 (주소 끝에 ?vs) */
const VIDEO_SERVER = typeof location !== "undefined" && location.search.includes("vs") ? "http://localhost:1421" : "";
const now = Date.now();
const day = 86_400_000;

function app(
  id: string,
  name: string,
  source: Source,
  extra: Partial<AppView> = {},
): AppView {
  const kind: Kind = source === "steam" || source === "epic" ? "game" : "app";
  return {
    id,
    name,
    originalName: name,
    source,
    kind,
    target: source === "store" ? `shell:AppsFolder\\${id}!App` : source === "epic" ? `com.epicgames.launcher://apps/${id}` : `C:\\Users\\me\\Start Menu\\${name}.lnk`,
    location: `C:\\Program Files\\${name}\\${name}.exe`,
    icon: null,
    pinned: false,
    pinOrder: 0,
    hidden: false,
    categories: [],
    launchCount: 0,
    lastLaunched: 0,
    // Spread over the last ~400 days, stable per app; store apps "unknown".
    installed: source === "store" ? 0 : now - ([...id].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 997, 7) % 400) * day,
    isNew: false,
    removable: source === "manual" || source === "folder",
    fromBangju: false,
    japanese: false,
    ...extra,
  };
}

/** Simple colored SVG icon so the preview looks closer to the real thing. */
function svgIcon(bg: string, glyph: string, fg = "#fff"): string {
  const svg = `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 96 96'><rect width='96' height='96' rx='22' fill='${bg}'/><text x='48' y='62' font-size='44' font-family='Segoe UI,Arial' font-weight='700' text-anchor='middle' fill='${fg}'>${glyph}</text></svg>`;
  return "data:image/svg+xml;utf8," + encodeURIComponent(svg);
}

function sampleApps(): AppView[] {
  return [
    app("chrome", "Chrome", "startmenu", { icon: svgIcon("#4285F4", "C"), pinned: true, pinOrder: 1, launchCount: 120, lastLaunched: now - 3600_000 }),
    app("kakao", "카카오톡", "startmenu", { icon: svgIcon("#FEE500", "K", "#3A1D1D"), pinned: true, pinOrder: 2, launchCount: 80, lastLaunched: now - 7200_000 }),
    app("discord", "Discord", "startmenu", { icon: svgIcon("#5865F2", "D"), pinned: true, pinOrder: 3, launchCount: 64, lastLaunched: now - day }),
    app("vscode", "Visual Studio Code", "startmenu", { icon: svgIcon("#007ACC", "VS"), pinned: true, pinOrder: 4, launchCount: 55, lastLaunched: now - 2 * day }),
    app("comfy", "ComfyUI", "manual", { icon: svgIcon("#1f2937", "Co"), pinned: true, pinOrder: 5, launchCount: 20, lastLaunched: now - day }),
    app("sovits", "GPT-SoVITS", "manual", { icon: svgIcon("#10b981", "TTS"), pinned: true, pinOrder: 6, launchCount: 18, lastLaunched: now - 3 * day }),
    app("steam", "Steam", "startmenu", { icon: svgIcon("#1b2838", "S"), launchCount: 40, lastLaunched: now - day }),
    app("obs", "OBS Studio", "startmenu", { icon: svgIcon("#302E31", "O"), launchCount: 12, lastLaunched: now - 5 * day }),
    app("notion", "Notion", "startmenu", { icon: svgIcon("#ffffff", "N", "#111"), launchCount: 30, lastLaunched: now - 4 * day }),
    app("spotify", "Spotify", "store", { icon: svgIcon("#1DB954", "♪"), launchCount: 25, lastLaunched: now - 6 * 3600_000 }),
    app("calc", "계산기", "store", { icon: svgIcon("#3b3b4f", "=") }),
    app("settings", "설정", "store", { icon: svgIcon("#6b7280", "⚙") }),
    app("photoshop", "Adobe Photoshop 2026", "startmenu", { icon: svgIcon("#001E36", "Ps", "#31A8FF") }),
    app("excel", "Excel", "startmenu", { icon: svgIcon("#107C41", "X") }),
    app("word", "Word", "startmenu", { icon: svgIcon("#185ABD", "W") }),
    app("ppt", "PowerPoint", "startmenu", { icon: svgIcon("#C43E1C", "P") }),
    app("notepad", "메모장", "startmenu", { icon: svgIcon("#2563eb", "✎") }),
    app("paint", "그림판", "store"),
    app("explorer", "파일 탐색기", "startmenu", { icon: svgIcon("#F8C43A", "📁") }),
    app("terminal", "터미널", "store", { icon: svgIcon("#111827", ">_") }),
    app("airi", "AIRI", "startmenu", { icon: svgIcon("#ec4899", "A"), isNew: true }),
    app("lmstudio", "LM Studio", "startmenu", { isNew: true }),
    app("blender", "Blender", "startmenu", { icon: svgIcon("#E87D0D", "B") }),
    app("vroid", "VRoid Studio", "steam", { kind: "app", icon: svgIcon("#f472b6", "V"), isNew: true }),
    app("eldenring", "ELDEN RING", "steam", { icon: svgIcon("#3f3a2e", "ER", "#e8d9a8"), launchCount: 9, lastLaunched: now - 2 * day }),
    app("hades", "Hades II", "steam", { icon: svgIcon("#7f1d1d", "H") }),
    app("stardew", "Stardew Valley", "steam", { icon: svgIcon("#65a30d", "SV"), target: "steam://rungameid/413150", location: null }),
    app("valorant", "VALORANT", "startmenu", { kind: "game", icon: svgIcon("#FF4655", "V") }),
    app("fortnite", "Fortnite", "epic", { icon: svgIcon("#2563eb", "F") }),
    app("hollow", "Hollow Knight", "folder", { kind: "game", icon: svgIcon("#1e293b", "HK") }),
    app("lol", "리그 오브 레전드", "startmenu", { kind: "game", icon: svgIcon("#0AC8B9", "L", "#0b1a2a") }),
    app("maple", "메이플스토리", "startmenu", { kind: "game" }),
    app("zoom", "Zoom Workplace", "startmenu", { icon: svgIcon("#2D8CFF", "Z") }),
    app("slack", "Slack", "startmenu"),
    app("hwp", "한글 2024", "startmenu", { icon: svgIcon("#0f62fe", "한") }),
    app("bandizip", "반디집", "startmenu"),
    app("pot", "다음팟플레이어", "startmenu", { icon: svgIcon("#facc15", "▶", "#111") }),
  ].map((a) => (a.kind === "game" ? { ...a, categories: a.categories } : a));
}

export function createMockApi(): Api {
  let apps = sampleApps();
  let categories = ["작업", "AI 도구"];
  apps.find((a) => a.id === "comfy")!.categories = ["AI 도구"];
  apps.find((a) => a.id === "sovits")!.categories = ["AI 도구"];
  apps.find((a) => a.id === "airi")!.categories = ["AI 도구"];
  apps.find((a) => a.id === "vscode")!.categories = ["작업"];
  apps.find((a) => a.id === "notion")!.categories = ["작업"];
  let winSize: WindowSize = { maximized: false, tall: false };
  let settings: Settings = {
    settingsVersion: 1,
    hotkey: "Alt+Space",
    autostart: false,
    hideOnBlur: false,
    hideAfterLaunch: true,
    theme: "dark",
    accent: "#7c6cff",
    iconSize: 56,
    transparency: 0,
    backdrop: "none",
    showNewBadge: true,
    scanStoreApps: true,
    scanDesktop: true,
    watchFolders: [{ path: "D:\\Games", isGame: true, depth: 3 }],
    sortBy: "name",
    sortDesc: false,
    bangjuDir: "C:\\AI\\Bangju",
    gameCover: "show",
    gameGroup: "",
    gameSub: "maker",
    localeDir: "",
    playLog: true,
    galleryFolders: ["D:\\사진", "E:\\카메라"],
    musicFolders: ["D:\\음악"],
    galleryGroup: "month",
    gallerySort: "new",
    gallerySize: "m",
    galleryOnly: "all",
    musicView: "songs",
    mediaDeep: false,
    videoFolders: VIDEO_SERVER ? ["/tmp/vt/영상"] : ["D:\\영상"],
    videoView: "folders",
    videoSort: "name",
    videoSkip: "button",
    videoNext: true,
    wallpaperDir: "C:\\AI\\WallpaperChanger",
    wallpaperHome: true,
    wallpaperRest: true,
    tabOrder: [],
    tabsHidden: [],
    quitHotkey: "Ctrl+Shift+Q",
  };
  const listeners = new Set<Listener>();
  const emit = () => listeners.forEach((l) => l());
  const update = (id: string, f: (a: AppView) => AppView) => {
    apps = apps.map((a) => (a.id === id ? f(a) : a));
    emit();
  };
  const snapshot = (): LibrarySnapshot => ({ apps, categories, scanning: false, lastScan: now });
  const ok = async () => {};

  return {
    getLibrary: async () => snapshot(),
    rescan: async () => emit(),
    refreshIcons: ok,
    localeTools: async () => ({
      emulator: "C:\\AI\\Locale_Emulator\\LEProc.exe",
      remulator: settings.localeDir ? settings.localeDir + "\\LRProc.exe" : null,
    }),
    playLog: async () => mockPlayLog(apps),
    setGameMark: async (items, mark) => {
      let n = 0;
      for (const it of items) {
        const old = it.keys.map((k) => mockMarks[k]?.mark).find(Boolean) ?? "";
        for (const k of it.keys) delete mockMarks[k];
        if (mark) mockMarks[it.keys[0]] = { mark, name: it.name, at: Date.now() };
        if (old !== mark) n++;
      }
      console.info("[mock] 분류", mark, JSON.stringify(items.map((x) => x.keys[0])));
      mockPlayListeners.forEach((l) => l());
      return n;
    },
    onPlays: async (cb) => {
      mockPlayListeners.add(cb);
      return () => mockPlayListeners.delete(cb);
    },
    pickFiles: async (title) => title.includes("변환") ? ["D:\\영상\\여행 1화.mkv", "D:\\영상\\여행 2화.mkv", "D:\\사진\\제주\\IMG_0101.HEIC", "D:\\사진\\제주\\메모.txt"] : ["D:\\사진\\제주\\IMG_0101.JPG", "D:\\사진\\제주\\IMG_0102.JPG", "D:\\사진\\제주\\메모 (복사본).txt"],
    playSummary: async () => ({ count: 7, secs: 5 * 3600 + 1260, playing: ["Stardew Valley"] }),
    setJapanese: async (id, on) => {
      if (on && !settings.localeDir && apps.find((a) => a.id === id)?.name.includes("64"))
        throw "64비트 게임이라 로캘 리뮬레이터(Locale Remulator)가 필요해요. 설정 → 일본어 환경에서 LRProc.exe가 든 폴더를 골라 주세요.";
      update(id, (a) => ({ ...a, japanese: on }));
    },
    launchApp: async (id, _admin, japanese) => {
      console.info("[mock] japanese", japanese ?? apps.find((a) => a.id === id)?.japanese);
      update(id, (a) => ({ ...a, launchCount: a.launchCount + 1, lastLaunched: Date.now(), isNew: false }));
      console.info("[mock] launch", id);
    },
    openLocation: async (id) => console.info("[mock] open location", id),
    setPinned: async (id, pinned) => {
      const max = Math.max(0, ...apps.filter((a) => a.pinned).map((a) => a.pinOrder));
      update(id, (a) => ({ ...a, pinned, pinOrder: pinned ? max + 1 : a.pinOrder }));
    },
    reorderPins: async (ids) => {
      apps = apps.map((a) => {
        const i = ids.indexOf(a.id);
        return i >= 0 ? { ...a, pinned: true, pinOrder: i + 1 } : a;
      });
      emit();
    },
    renameApp: async (id, name) => update(id, (a) => ({ ...a, name: name || a.originalName })),
    setHidden: async (id, hidden) => update(id, (a) => ({ ...a, hidden, pinned: hidden ? false : a.pinned })),
    setKind: async (id, kind) => update(id, (a) => ({ ...a, kind: kind ?? "app" })),
    setAppCategories: async (id, cats) => update(id, (a) => ({ ...a, categories: cats })),
    removeEntry: async (id) => {
      const a = apps.find((x) => x.id === id);
      if (a?.removable) apps = apps.filter((x) => x.id !== id);
      else if (a) a.hidden = true;
      emit();
    },
    addCategory: async (name) => {
      if (categories.includes(name)) throw "이미 있는 카테고리예요.";
      categories = [...categories, name];
      emit();
    },
    renameCategory: async (o, n) => {
      categories = categories.map((c) => (c === o ? n : c));
      apps = apps.map((a) => ({ ...a, categories: a.categories.map((c) => (c === o ? n : c)) }));
      emit();
    },
    deleteCategory: async (name) => {
      categories = categories.filter((c) => c !== name);
      apps = apps.map((a) => ({ ...a, categories: a.categories.filter((c) => c !== name) }));
      emit();
    },
    reorderCategories: async (names) => {
      categories = names;
      emit();
    },
    pickFolder: async (title) => (title?.includes("사진") ? "D:\\그림" : title?.includes("음악") ? "E:\\노래" : "D:\\Games"),
    mediaList: async (kind, read) => {
      const roots = settings[FOLDERS_OF[kind]];
      const all = kind === "photos" ? mockPhotos(read) : kind === "music" ? mockSongs(read) : await mockVideos();
      const items = all.filter((x) => roots.some((r) => x.path.startsWith(r)));
      // 드라이브 전체는 천천히: 찾은 것부터 보이는지 보려고
      if (!read && roots.some((r) => /^[A-Z]:\\$/.test(r)))
        for (let i = 0; i < 8; i++) {
          foundTell.forEach((l) => l({ kind, items: items.slice((items.length * i) / 8, (items.length * (i + 1)) / 8) as never[], found: Math.round((items.length * (i + 1)) / 8), at: "D:\\폴더 " + i }));
          await new Promise((r) => setTimeout(r, 900));
        }
      await new Promise((r) => setTimeout(r, read ? 700 : 150));
      if (read) for (let i = 1; i <= 4; i++) (setTimeout(() => mediaTell.forEach((l) => l({ kind, done: i * 100, total: 420 })), 0), await new Promise((r) => setTimeout(r, 60)));
      return { items: items as never[], todo: read || kind === "videos" ? 0 : 420, missing: roots.filter((r) => r.startsWith("E:\\노래")), capped: false, leftOut: settings.mediaDeep ? 0 : 12 };
    },
    onMediaProgress: async (cb) => (mediaTell.add(cb), () => mediaTell.delete(cb)),
    mediaKnown: async () => [],
    mediaAhead: async () => {},
    onMediaFound: async (cb) => (foundTell.add(cb as never), () => foundTell.delete(cb as never)),
    addMediaFolder: async (kind, path) => {
      const k = FOLDERS_OF[kind];
      if (settings[k].includes(path)) throw "이미 넣은 폴더예요.";
      return (settings = { ...settings, [k]: [...settings[k], path] });
    },
    removeMediaFolder: async (kind, path) => {
      const k = FOLDERS_OF[kind];
      return (settings = { ...settings, [k]: settings[k].filter((x) => x !== path) });
    },
    mediaPlace: async (kind) => `C:\\Users\\me\\${{ photos: "Pictures", music: "Music", videos: "Videos" }[kind]}`,
    setFullscreen: async (on) => on,
    dragWindow: async () => console.log("창 옮기기"),
    videoInfo: (path) => ask("info", { p: path }),
    videoOpen: (path, from, audio, remake, safe) => ask("open", { p: path, from, audio: audio ?? "", remake, safe }),
    videoRead: async (id) => (await fetch(`${VIDEO_SERVER}/read?id=${id}`)).arrayBuffer(),
    videoClose: (id) => ask("close", { id }),
    videoSubtitles: (path) => ask("subs", { p: path }),
    subtitleText: (path, track) => ask("text", { p: path, track: track ?? "" }),
    videoSongs: (path, others) => ask("songs", { p: path, o: others.join("|") }),
    videoClip: (path, clip) => ask("clip", { p: path, o: clip.path, from: clip.from, to: clip.to }),
    videoStop: async () => {},
    videoNotes: async () => JSON.parse(localStorage.getItem("mock.videos") ?? '{"files":{},"folders":{}}'),
    videoNote: async (part, key, value) => {
      const n = JSON.parse(localStorage.getItem("mock.videos") ?? '{"files":{},"folders":{}}');
      if (value) n[part][key] = value;
      else delete n[part][key];
      localStorage.setItem("mock.videos", JSON.stringify(n));
    },
    mediaUrl: mockMediaUrl,
    ...mockWallpaper(() => settings.wallpaperDir),
    scanFolder: async (): Promise<FolderCandidate[]> => {
      await new Promise((r) => setTimeout(r, 400));
      return [
        { path: "D:\\Games\\Hollow Knight\\hollow_knight.exe", name: "hollow_knight", suggested: true, size: 650_000, modified: now - 300 * day, alreadyAdded: true },
        { path: "D:\\Games\\Celeste\\Celeste.exe", name: "Celeste", suggested: true, size: 2_400_000, modified: now - 40 * day, alreadyAdded: false },
        { path: "D:\\Games\\Terraria\\Terraria.exe", name: "Terraria", suggested: true, size: 18_000_000, modified: now - 3 * day, alreadyAdded: false },
        { path: "D:\\Games\\Stardew Valley\\Content Pipeline Tools\\Very Long Folder Name For Testing\\Stardew Valley.exe", name: "Stardew Valley", suggested: true, size: 9_100_000, modified: now - 120 * day, alreadyAdded: false },
        { path: "D:\\Games\\Terraria\\unins000.exe", name: "unins000", suggested: false, size: 3_200_000, modified: now - 3 * day, alreadyAdded: false },
        { path: "D:\\Games\\Celeste\\UnityCrashHandler64.exe", name: "UnityCrashHandler64", suggested: false, size: 1_500_000, modified: now - 40 * day, alreadyAdded: false },
      ];
    },
    addFolderEntries: async (items, isGame, pin) => {
      for (const it of items) {
        apps.push(app("f-" + it.path, it.name, "folder", { kind: isGame ? "game" : "app", pinned: pin, pinOrder: 99, isNew: true }));
      }
      emit();
      return items.length;
    },
    addDroppedPaths: async (paths) => {
      const files = paths.filter((p) => /\.(exe|lnk|url|bat)$/i.test(p));
      for (const p of files) {
        const name = p.split(/[\\/]/).pop()!.replace(/\.[^.]+$/, "");
        apps.push(app("m-" + p, name, "manual", { pinned: true, pinOrder: 99 }));
      }
      emit();
      return { added: files.length, folders: paths.filter((p) => !/\.[a-z]+$/i.test(p)), skipped: [] };
    },
    getSettings: async () => settings,
    saveSettings: async (s) => {
      settings = s;
      return s;
    },
    setKeepOpen: ok,
    hideWindow: async () => console.info("[mock] hide window"),
    holdWindow: async (on, front) => console.info("[mock] hold window", on, !!front),
    openUninstallPage: async (store, appid) => console.info("[mock] 지우는 화면 열기", store, appid ?? ""),
    windowSize: async (action) => {
      // The browser preview has no real window; just flip the states.
      if (action === "maximize") winSize = { maximized: !winSize.maximized, tall: false };
      if (action === "tall") winSize = { maximized: false, tall: !winSize.tall };
      return winSize;
    },
    openDataDir: ok,
    appInfo: async () => ({ version: "0.1.0 (미리보기)", dataDir: "C:\\Users\\me\\AppData\\Roaming\\com.moa.launcher", hotkeyError: null }),
    // 미리보기: 콘솔에서 moaQuit() = 알림 아이콘의 [완전히 종료]
    quitApp: async () => {
      console.info("[mock] 종료");
      (globalThis as Record<string, unknown>).moaEnded = true;
    },
    quitHeard: ok,
    frontWindow: async () => console.info("[mock] front window"),
    onQuit: async (cb) => {
      (globalThis as Record<string, unknown>).moaQuit = cb;
      return () => {};
    },
    iconUrl: (p) => p,
    onLibraryUpdated: async (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    // 미리보기: 콘솔에서 moaShow() · moaHide() 로 창 열기·닫기를 흉내 낸다
    onShown: async (cb) => {
      (globalThis as Record<string, unknown>).moaShow = cb;
      return () => {};
    },
    onHidden: async (cb) => {
      (globalThis as Record<string, unknown>).moaHide = cb;
      return () => {};
    },
    onOpenSettings: async () => () => {},
    onWindowSize: async () => () => {},
    // 미리보기: 콘솔에서 moaDrop(["D:\\…"]) 로 끌어다 놓기를 흉내 낸다
    onDragDrop: async (cb) => {
      Object.assign(globalThis, { moaDrop: (paths: string[]) => cb({ type: "drop", paths }), moaDrag: (on: boolean) => cb(on ? { type: "enter" } : { type: "leave" }) });
      return () => {};
    },

    // ---- 가짜 방주: 꺼져 있다가 [방주 켜기]·화면 열기를 누르면 켜진다 ----
    bangjuStatus: async () => bangjuStatus(),
    bangjuConnect: async (start) => {
      await new Promise((r) => setTimeout(r, start && !bangjuOn ? 900 : 150));
      if (start) bangjuOn = true;
      bangjuError = bangjuOn ? null : "방주가 꺼져 있어요.";
      return pushBangju();
    },
    bangjuDisconnect: async () => {
      bangjuOn = false;
      return pushBangju();
    },
    bangjuCall: async (cmd: string, args?: Record<string, unknown>) => {
      if (!bangjuOn) await new Promise((r) => setTimeout(r, 700));
      bangjuOn = true;
      pushBangju();
      if (cmd === "ping") return { tab: "", window: bangjuWindow } as never;
      if (cmd === "job.page") return { items: PG.traces.slice(Number(args?.offset), Number(args?.offset) + Number(args?.limit)) } as never;
      if (cmd === "job.cancel") {
        PG.stop = String(args?.job);
        cancelled.add(String(args?.job ?? ""));
        return { job: args?.job, cancelled: true } as never;
      }
      if (cmd.startsWith("history.")) return mockHistory(cmd, args ?? {}) as never;
      if (cmd.startsWith("programs.")) return mockPrograms(cmd, args ?? {}) as never;
      if (cmd === "health.status") return mockHealth() as never;
      if (cmd === "job.list") return { jobs: mockUsageJob ? [mockUsageJob] : [] } as never;
      if (cmd.startsWith("usage.")) return (await mockUsage(cmd, args ?? {})) as never;
      if (cmd.startsWith("search.")) return (await mockSearch(cmd, args ?? {})) as never;
      if (cmd.startsWith("games.")) {
        const r = mockGameManage(cmd, args ?? {}, MOCK_GAMES, (e) => bangjuEventListeners.forEach((l) => l(e)), cancelled);
        return (r ?? mockGames(cmd, args ?? {})) as never;
      }
      if (cmd.startsWith("rename.")) return (await mockRename(cmd, args ?? {})) as never;
      if (cmd.startsWith("tasks.")) return (await mockTasks(cmd, args ?? {})) as never;
      if (cmd.startsWith("junk.")) return (await mockJunk(cmd, args ?? {})) as never;
      if (cmd.startsWith("dups.")) return (await mockDups(cmd, args ?? {})) as never;
      if (cmd.startsWith("photos.")) return (await mockPhotoPick(cmd, args ?? {}, (e) => bangjuEventListeners.forEach((l) => l(e)), cancelled)) as never;
      if (cmd.startsWith("rules.")) return (await mockRules(cmd, args ?? {}, (e) => bangjuEventListeners.forEach((l) => l(e)), cancelled)) as never;
      if (cmd.startsWith("unwrap.")) return (await mockUnwrap(cmd, args ?? {}, (e) => bangjuEventListeners.forEach((l) => l(e)), cancelled)) as never;
      if (cmd.startsWith("convert.")) return (await mockConvert(cmd, args ?? {})) as never;
      throw `가짜 방주에는 '${cmd}' 주문이 없어요.`;
    },
    bangjuOpen: async (tab, program) => {
      await new Promise((r) => setTimeout(r, bangjuOn ? 200 : 900));
      bangjuOn = true;
      bangjuWindow = true;
      console.info("[mock] 방주 창 열기", tab ?? "", program ?? "");
      pushBangju();
    },
    bangjuOpenFolder: async (action, path) => {
      await new Promise((r) => setTimeout(r, 200));
      bangjuOn = true;
      bangjuWindow = true;
      console.info("[mock] 방주 창에서 폴더로 할 일", action, path);
      pushBangju();
    },
    bangjuShow: async (action, what) => {
      await new Promise((r) => setTimeout(r, 200));
      bangjuOn = true;
      bangjuWindow = true;
      console.info("[mock] 방주 창으로", action, JSON.stringify(what));
      pushBangju();
    },
    onBangjuEvent: async (cb) => {
      bangjuEventListeners.add(cb);
      return () => bangjuEventListeners.delete(cb);
    },
    onBangjuStatus: async (cb) => {
      bangjuStatusListeners.add(cb);
      return () => bangjuStatusListeners.delete(cb);
    },
    syncBangjuGames: async (list) => {
      mockCachedList = list;
      let added = 0;
      const before = apps.length;
      apps = apps.filter((a) => !a.fromBangju || !list.not_games?.some((p) => a.target.toLowerCase().startsWith(p.toLowerCase() + "\\")));
      for (const g of list.games) {
        const p = g.path.toLowerCase();
        const known = apps.some(
          (a) =>
            a.target.toLowerCase().startsWith(p + "\\") ||
            (a.location ?? "").toLowerCase().startsWith(p + "\\") ||
            (g.steam_appid && a.target === `steam://rungameid/${g.steam_appid}`),
        );
        if (known || g.steam_managed || !g.exe) continue;
        apps = [
          ...apps,
          app("bj-" + g.folder, g.name, "folder", {
            kind: "game",
            target: g.exe,
            location: g.exe,
            fromBangju: true,
            japanese: false,
            icon: svgIcon(g.engine.startsWith("쯔구르") ? "#b45309" : "#7c3aed", g.name.slice(0, 1)),
          }),
        ];
        added++;
      }
      if (added || apps.length !== before) emit();
      return added;
    },
    bangjuGamesCached: async () => mockCachedList,
    openUrl: async (url) => {
      console.info("[mock] 브라우저로 열기", url);
    },
    pickImage: async () => "C:\\Users\\me\\Pictures\\내 표지.png",
    // 아이콘 흉내: 이름마다 다른 색 네모 (몇 개는 없는 것으로 → 글자 타일)
    fileIcons: async (paths) => {
      await new Promise((r) => setTimeout(r, 120));
      return Object.fromEntries(
        paths.filter((p) => p.length % 5 !== 0).map((p) => {
          const hue = [...p].reduce((a, c) => (a * 31 + c.charCodeAt(0)) % 360, 7);
          return [p, `data:image/svg+xml,${encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48"><rect x="4" y="4" width="40" height="40" rx="10" fill="hsl(${hue} 70% 52%)"/><circle cx="24" cy="24" r="9" fill="white" opacity=".85"/></svg>`)}`];
        }),
      );
    },
    runningExes: async () => ["C:\\Program Files\\Hollow Knight\\Hollow Knight.exe"],
    openFile: async (path) => console.info("[mock] 파일 열기", path),
    openRecycleBin: async () => {
      console.info("[mock] 윈도우 휴지통 열기");
    },
    revealPath: async (path) => {
      console.info("[mock] 탐색기에서 열기", path);
    },
  };

  function bangjuStatus(): BangjuStatus {
    return {
      connected: bangjuOn,
      version: bangjuOn ? "1.9.0" : null,
      window: bangjuOn && bangjuWindow,
      pid: bangjuOn ? 4242 : null,
      menu: bangjuOn ? MOCK_BANGJU_MENU : [],
      dir: settings.bangjuDir,
      installed: true,
      error: bangjuError,
      jobs: mockUsageJob ? 1 : 0,
    };
  }
  function pushBangju(): BangjuStatus {
    const s = bangjuStatus();
    bangjuStatusListeners.forEach((l) => l(s));
    return s;
  }
}

// ---- 가짜 플레이 기록 (지난 몇 달) ----
const mockMarks: PlayLog["marks"] = { "steam:413150": { mark: "playing", name: "Stardew Valley", at: now }, "app:eldenring": { mark: "done", name: "ELDEN RING", at: now } };
const mockPlayListeners = new Set<Listener>();
let mockPlays: Play[] | null = null;
function mockPlayLog(apps: AppView[]): PlayLog {
  if (!mockPlays) {
    mockPlays = [];
    const who = ["eldenring", "hades", "stardew", "hollow", "lol", "maple"].map((id) => apps.find((a) => a.id === id)!).filter(Boolean);
    let r = 7;
    const rnd = () => ((r = (r * 1103515245 + 12345) % 2147483648), r / 2147483648);
    const base = new Date(new Date().getFullYear(), new Date().getMonth(), new Date().getDate()).getTime();
    for (let d = 100; d >= 1; d--) {
      if (rnd() < 0.35) continue;
      const n = 1 + Math.floor(rnd() * 2.4);
      for (let i = 0; i < n; i++) {
        const a = who[Math.floor(rnd() * rnd() * who.length)];
        const start = base - d * day + (17 + i * 2.5 + rnd() * 2) * 3600_000;
        const secs = Math.round((0.2 + rnd() * rnd() * 3.5) * 3600);
        const steam = /rungameid\/(\d+)/.exec(a.target);
        mockPlays.push({ game: steam ? `steam:${steam[1]}` : `folder:c:\\program files\\${a.name.toLowerCase()}`, name: a.name, folder: `C:\\Program Files\\${a.name}`, app: a.id, start, end: start + secs * 1000, secs });
      }
    }
    mockPlays.push({ game: "folder:d:\\옛것", name: "지운 게임", folder: "D:\\옛것", app: "gone", start: base - 9 * day, end: base - 9 * day + 5400_000, secs: 5400 });
  }
  if ((globalThis as Record<string, unknown>).moaNoPlays) return { plays: [], playing: [], marks: mockMarks };
  const t = Date.now();
  return { plays: mockPlays, playing: [{ game: "steam:413150", name: "Stardew Valley", folder: "E:\\SteamLibrary\\steamapps\\common\\Stardew Valley", app: "stardew", start: t - 2_160_000, end: t, secs: 2160 }], marks: { ...mockMarks } };
}

// ---- 가짜 방주 [중복 찾기] (dups.*) ----
const DP = "D:\\사진";
type MockDup = [string, string, number, DupLevel, string, string, string[]];
const dpSets: { what: string; kind: DupGroupRaw["kind"]; similar: boolean; files: MockDup[] }[] = [
  ...Array.from({ length: 26 }, (_, i) => ({
    what: "비슷한 이미지", kind: "image" as const, similar: true,
    files: [
      [`${DP}\\2024\\여름 여행`, `IMG_${4100 + i}.jpg`, 5_400_000 + i * 31_000, "keep", "기준", "4032×3024", ["해상도가 가장 높아요."]],
      [`${DP}\\폰에서 옮긴 것`, `IMG_${4100 + i} (1).jpg`, 5_400_000 + i * 31_000, "safe", "완전 같음", "4032×3024", ["같은 드라이브 안에 있는 완전 중복 복사본이에요."]],
      ...(i % 3 ? [] : [["E:\\백업\\카톡으로 받은 아주 긴 이름의 폴더\\2024년 7월", `KakaoTalk_${i}_photo.jpg`, 410_000, "caution", `${98 - (i % 9)}%`, "1440×1080", ["남길 파일과 다른 드라이브에 있어요. 일부러 만든 백업일 수 있어요.", "유사도가 91%예요. 다른 내용일 수도 있으니 썸네일로 확인하세요."]]]),
    ] as MockDup[],
  })),
  { what: "비슷한 영상", kind: "video", similar: true, files: [
    ["D:\\영상\\지어낸 드라마", "지어낸 드라마 E01 1080p.mkv", 1_900_000_000, "keep", "기준", "1920×1080 · 47:10", ["화질이 가장 좋아요."]],
    ["D:\\영상\\옛날 것", "지어낸 드라마 1화.mp4", 700_000_000, "safe", "98%", "1280×720 · 47:10", ["유사도 98%로 같은 내용이고, 남길 파일의 화질이 같거나 더 좋아요. 소리도 같아 보여요(97%)."]],
    ["D:\\영상\\옛날 것", "지어낸 드라마 1화 더빙.mp4", 720_000_000, "caution", "97% · 소리 다름", "1280×720 · 47:10", ["소리가 달라요. 더빙이나 효과음이 다른 영상일 수 있어요."]],
  ] },
  { what: "그룹", kind: "other", similar: false, files: [
    ["D:\\게임 백업", "file1.rpgsave", 3_200_000, "keep", "기준", "", ["더 짧은 경로에 있어요."]],
    ["D:\\Games\\Farm Example\\www\\save", "file1.rpgsave", 3_200_000, "danger", "완전 같음", "", ["게임 세이브 파일로 보여요."]],
  ] },
];
const dp = { scan: "", state: "done" as DupState, jobs: 0, threshold: 90, gone: new Set<string>(), args: null as DupResult["args"] | null, opts: { folders: [DP, "E:\\백업"], keep: [DP], kind: "media" as DupKind, min_mb: 0, compare: "similar" as const, threshold: 90, audio: true, fine: false }, sets: dpSets };
async function mockDups(cmd: string, args: Record<string, unknown>): Promise<unknown> {
  const send = (e: BangjuEvent) => bangjuEventListeners.forEach((l) => l(e));
  await new Promise((r) => setTimeout(r, 60));
  if (cmd === "dups.options")
    return { ...dp.opts, kinds: [["video", "동영상"], ["image", "이미지"], ["media", "동영상 + 이미지"], ["audio", "음악·소리"], ["all", "모든 파일"]], ffmpeg: true, last: dp.scan ? { scan: dp.scan, state: dp.state, only: dp.args?.only ?? "" } : null } satisfies DupOptions;
  let n = 0;
  const all = dp.sets.map((s, g): DupGroupRaw => {
    const files = s.files.map((f): DupRaw => [n++, `${f[0]}\\${f[1]}`, f[2], now - 90 * 86_400_000 - n * 3_600_000, f[3], f[4], f[5], f[6]]).filter((f) => !dp.gone.has(f[1])).sort((a, b) => Number(b[4] === "keep") - Number(a[4] === "keep"));
    return { g: g + 1, what: s.what, kind: s.kind, similar: s.similar, free: files.slice(1).reduce((a, f) => a + f[2], 0), files };
  });
  const only = dp.args?.only ? dp.args.only.slice(dp.args.only.lastIndexOf("\\") + 1) : "";
  const groups = all.filter((g) => g.files.length > 1 && (!only || g.g === 1));
  if (cmd === "dups.result") {
    if (!dp.scan || !dp.args) return { scan: "" };
    const at = Number(args.offset ?? 0);
    return { scan: dp.scan, state: dp.state, args: dp.args, about: (dp.state === "stopped" ? "중간에 멈춰서 여기까지 찾은 것만 보여요 (아직 다 확인하지 못한 파일은 빠졌어요). " : "") + "파일 12,480개 확인, 그중 8,210개 비교 · 게임 폴더 3개 건너뜀 · 저장해 둔 검사 정보로 7,900개는 다시 안 읽었어요", tip: ["D:\\Games\\Farm Example (쯔꾸르 MV)"], threshold: dp.threshold, total: groups.length, next: at + 20 < groups.length ? at + 20 : 0, groups: groups.slice(at, at + 20) } satisfies DupResult;
  }
  if (cmd === "dups.info") {
    const g = all.find((x) => x.files.some((f) => f[0] === args.item))!;
    const f = g.files.find((x) => x[0] === args.item)!;
    const o = f[4] === "keep" ? g.files[1] : g.files[0];
    const row = (what: string, a: string, b: string): [string, string, string, boolean] => [what, a, b, a !== b && what !== "위치"];
    const dir = (p: string) => p.slice(0, p.lastIndexOf("\\"));
    return {
      item: f[0], other: o[0], keep: g.files[0][7][0], reasons: f[4] === "keep" ? [] : f[7], places: f[4] === "danger" ? ["쯔구르 세이브 폴더 — 게임이 여기에 진행 상황을 저장해요."] : [],
      why: f[4] === "keep" ? `비슷한 파일 ${g.files.length}개 중에서 남길 파일로 골랐어요. ${f[7][0]}` : f[5] === "완전 같음" ? `완전 중복이에요. '${g.files[0][1].split("\\").pop()}'하고 내용이 하나도 다르지 않아요 (이 그룹의 파일이 모두 ${g.files.length}개).` : `비슷한 영상이에요. 장면 5곳을 비교해 남길 파일 '${g.files[0][1].split("\\").pop()}'하고 유사도가 ${f[5]}로 나왔어요. 형식이나 화질만 다른 같은 내용으로 보여요.`,
      impact: f[4] === "keep" ? "남길 파일이라 지우지 않아요. 다른 파일을 남기고 싶으면 그 파일의 ★을 누르세요." : `같은 내용이 '${g.files[0][1]}'에 남아 있어서 내용은 사라지지 않아요. 지우면 보관함('D:\\_정리대기')으로 옮겨지고, [기록]에서 언제든 되돌릴 수 있어요.`,
      rows: [row("크기", `${(f[2] / 1e6).toFixed(1)} MB`, `${(o[2] / 1e6).toFixed(1)} MB`), ...(f[6] ? [row("해상도", f[6].split(" · ")[0], o[6].split(" · ")[0])] : []), row("형식", f[1].split(".").pop()!.toUpperCase(), o[1].split(".").pop()!.toUpperCase()), row("수정한 날짜", "2026-09-23 11:28", "2026-09-23 10:28"), row("위치", dir(f[1]), dir(o[1]))],
    } satisfies DupInfo;
  }
  if (cmd === "dups.keep") {
    const ids = new Set(args.items as number[]);
    dp.sets = dp.sets.map((s, g) => {
      const hit = all[g].files.find((f) => ids.has(f[0]));
      if (!hit) return s;
      const files = s.files.map((f): MockDup => (`${f[0]}\\${f[1]}` === hit[1] ? [f[0], f[1], f[2], "keep", "기준", f[5], ["직접 골랐어요."]] : f[3] === "keep" ? [f[0], f[1], f[2], "caution", f[4] === "기준" && hit[5] === "완전 같음" ? "완전 같음" : "97%", f[5], ["이 파일이 남길 파일보다 해상도가 높아요."]] : f));
      return { ...s, files }; // 번호가 바뀌지 않게 차례는 그대로
    });
    const again = (await mockDups("dups.result", { offset: 0 })) as DupResult;
    const rest = again.next ? ((await mockDups("dups.result", { offset: again.next })) as DupResult).groups! : [];
    return { scan: dp.scan, groups: [...again.groups!, ...rest].filter((g) => g.files.some((f) => ids.has(f[0])))};
  }
  if (cmd === "dups.regroup") return (dp.threshold = Number(args.threshold)), { total: groups.length };
  const job = `d${++dp.jobs}`;
  if (cmd === "dups.scan") {
    const a = { kind: dp.opts.kind, min_mb: 0, compare: "exact", threshold: 90, audio: true, fine: false, only: "", ...args } as DupResult["args"] & { remember?: boolean; keep?: string[] };
    if (a.remember !== false && !a.only) Object.assign(dp.opts, a);
    Object.assign(dp, { args: a, scan: job, state: "run", threshold: a.threshold });
    let i = 0;
    const step = () => {
      const stopped = cancelled.has(job);
      if (stopped || i++ >= 8) {
        dp.state = stopped ? (i < 3 ? "failed" : "stopped") : "done";
        return send(stopped ? { event: "job.failed", job, cmd, error: { code: "cancelled", message: "중지했어요." } } : { event: "job.done", job, cmd, result: { scan: job } });
      }
      send({ event: "job.progress", job, cmd, done: i < 3 ? 0 : i * 1000, total: i < 3 ? 0 : 8210, text: i < 3 ? `파일 목록을 모으는 중… ${(i * 4100).toLocaleString()}개 확인` : `영상 장면 뽑는 중… ${(i * 1000).toLocaleString()} / 8,210` });
      setTimeout(step, 220);
    };
    setTimeout(step, 60);
    return { job };
  }
  // dups.hold
  const ids = new Set(args.items as number[]);
  const go = all.flatMap((g) => g.files).filter((f) => ids.has(f[0]));
  const bad = go.filter((f) => f[1].includes("더빙"));
  setTimeout(() => send({ event: "job.progress", job, cmd, done: 1, total: go.length, text: `보관함으로 옮기는 중… 1 / ${go.length}` }), 200);
  setTimeout(() => {
    const ok = go.filter((f) => !bad.includes(f));
    ok.forEach((f) => dp.gone.add(f[1]));
    send({ event: "job.done", job, cmd, result: { batch: ok.length ? "dups-hold" : "", ok: ok.length, bytes: ok.reduce((a, f) => a + f[2], 0), asked: go.length, failed: bad.map((f) => ({ path: f[1], why: "다른 프로그램이 쓰고 있어요." })), failed_count: bad.length } });
  }, 700);
  return { job };
}

// ---- 가짜 방주 [찌꺼기·깨진 파일] (junk.*) ----
const JK_CHOICES: JunkOptions["choices"] = [
  ["empty_dir", "빈 폴더", false],
  ["zero", "0바이트 파일", false],
  ["partial", "받다 만 파일", false],
  ["wrong_ext", "확장자가 안 맞는 파일", false],
  ["broken_image", "깨진 사진", true],
  ["broken_archive", "깨진 압축파일", true],
  ["broken_video", "깨진 영상", true],
];
const JK = "C:\\Users\\나\\Downloads";
const JK_ALL: [JunkKind, string, number, string, boolean, string][] = [
  ["empty_dir", `${JK}\\새 폴더`, 0, "비어 있음", true, ""],
  ["empty_dir", `${JK}\\제주 여행 백업\\원본`, 0, "비어 있음", true, ""],
  ["zero", `${JK}\\회의 녹음.m4a`, 0, "내용이 비어 있음", true, ""],
  ["zero", `${JK}\\plugin.cfg`, 0, "내용이 비어 있음 · 프로그램이 일부러 만든 파일일 수 있어요", false, ""],
  ["partial", `${JK}\\설치파일 모음.zip.crdownload`, 734_003_200, "받다가 멈춘 파일 · 41일째 그대로", true, ""],
  ["wrong_ext", `${JK}\\바탕화면 후보\\산책길.png`, 3_412_000, "실제 형식은 JPG 사진이에요", true, "산책길.jpg"],
  ["wrong_ext", `${JK}\\바탕화면 후보\\아주 긴 이름을 가진 바다 노을 사진 원본 크기 최종본.jpg.webp`, 5_120_400, "실제 형식은 JPG 사진이에요", true, "아주 긴 이름을 가진 바다 노을 사진 원본 크기 최종본.jpg"],
  ["wrong_ext", `${JK}\\자료집.zip`, 48_200_000, "실제 형식은 RAR 압축파일이에요", false, "자료집.rar"],
  ["wrong_ext", `${JK}\\강의 1편.mp4`, 41_200, "내용이 웹페이지예요. 받기에 실패한 파일일 수 있어요", false, ""],
  ["broken_image", `${JK}\\사진\\IMG_2041.jpg`, 1_204_000, "끝부분이 잘렸거나 깨졌어요. 일부만 보일 수 있어요", false, ""],
  ["broken_image", `${JK}\\사진\\IMG_2077.heic`, 902_000, "끝부분이 잘렸거나 깨졌어요. 일부만 보일 수 있어요", false, ""],
  ["broken_archive", `${JK}\\폰트 묶음.7z`, 88_100_000, "끝부분이 잘렸어요 (덜 받았을 수 있어요)", false, ""],
  ["broken_video", `${JK}\\캡처 0312.mkv`, 212_000_000, "길이를 읽지 못함", false, ""],
];
const jk = { folders: [JK], kinds: ["empty_dir", "zero", "partial"] as JunkKind[], partial_days: 3, scan: "", state: "done" as JunkResult["state"], list: [] as typeof JK_ALL, gone: new Map<string, string>(), jobs: 0 };
async function mockJunk(cmd: string, args: Record<string, unknown>): Promise<unknown> {
  const send = (e: BangjuEvent) => bangjuEventListeners.forEach((l) => l(e));
  await new Promise((r) => setTimeout(r, 60));
  if (cmd === "junk.options")
    return { folders: jk.folders, kinds: jk.kinds, partial_days: jk.partial_days, choices: JK_CHOICES, seven_zip: true, ffmpeg: true, last: jk.scan ? { scan: jk.scan, state: jk.state } : null } satisfies JunkOptions;
  if (cmd === "junk.result") {
    if (!jk.scan) return { scan: "" };
    const n = (k: JunkKind, c: number) => (jk.kinds.includes(k) ? c : 0);
    const rows = jk.list.map((x, i): JunkRaw => [i, x[0], x[1], x[0] === "empty_dir", x[2], x[0] === "empty_dir" ? null : `2026-11-${String(10 + i).padStart(2, "0")}T14:20:00`, x[3], x[4], x[5]]).filter((x) => !jk.gone.has(x[2]));
    return {
      scan: jk.scan, state: jk.state, folders: jk.folders, kinds: jk.kinds, total: jk.list.length, rows: Number(args.offset ?? 0) ? [] : rows,
      about: { dirs: 412, files: 8210, images: n("broken_image", 3120), archives: n("broken_archive", 64), videos: n("broken_video", 212), locked: n("broken_archive", 2), skipped: 3, skipped_dirs: [{ path: `${JK}\\Farm Example`, why: "게임 폴더" }], notes: [], errors: 0 },
    } satisfies JunkResult;
  }
  const job = `k${++jk.jobs}`;
  if (cmd === "junk.scan") {
    Object.assign(jk, { folders: args.folders, kinds: JK_CHOICES.map((c) => c[0]).filter((k) => (args.kinds as string[]).includes(k)), partial_days: args.partial_days, scan: job, state: "run" });
    let i = 0;
    const step = () => {
      if (cancelled.has(job)) {
        jk.state = "stopped";
        return send({ event: "job.failed", job, cmd, error: { code: "cancelled", message: "중지했어요." } });
      }
      if (i++ < 8) {
        send({ event: "job.progress", job, cmd, done: i < 3 ? 0 : i * 390, total: i < 3 ? 0 : 3120, text: i < 3 ? `폴더 ${i * 200}개를 봤어요…` : `사진이 끝까지 열리는지 확인하는 중… ${(i * 390).toLocaleString()} / 3,120` });
        return void setTimeout(step, 220);
      }
      jk.list = JK_ALL.filter((x) => jk.kinds.includes(x[0]) && !jk.gone.has(x[1]));
      jk.state = "done";
      send({ event: "job.done", job, cmd, result: { scan: job, total: jk.list.length } });
    };
    setTimeout(step, 60);
    return { job };
  }
  // junk.hold · junk.fix
  if (args.confirmed !== true) throw "needs_confirm: 사람이 확인한 뒤 confirmed 를 붙여 다시 보내 주세요.";
  const fix = cmd === "junk.fix";
  const go = (args.items as number[]).map((n) => jk.list[n]);
  const bad = go.filter((x) => x[1].endsWith("plugin.cfg"));
  setTimeout(() => {
    for (const x of go) if (!bad.includes(x)) jk.gone.set(x[1], fix ? "fix" : "hold");
    const ok = go.length - bad.length;
    send({
      event: "job.done", job, cmd,
      result: { batch: ok ? `junk-${fix ? "fix" : "hold"}` : "", ok, bytes: fix ? undefined : go.filter((x) => !bad.includes(x)).reduce((a, x) => a + x[2], 0), asked: go.length, failed: bad.map((x) => ({ path: x[1], why: "다른 프로그램이 쓰고 있어요" })), failed_count: bad.length } satisfies JunkDone,
    });
  }, 500);
  return { job };
}

// ---- 가짜 방주 [이름 바꾸기] (rename.*) — 몇 가지 방법만 흉내 낸다 ----
let mockRenameJob = 0;
let mockReads = 0;
async function mockRename(cmd: string, args: Record<string, unknown>): Promise<unknown> {
  const send = (e: BangjuEvent) => bangjuEventListeners.forEach((l) => l(e));
  const paths = args.paths as string[];
  const isDir = (p: string) => !/\.[A-Za-z0-9]{1,5}$/.test(p);
  await new Promise((r) => setTimeout(r, 60));
  if (cmd === "rename.collect") {
    const inside = String(args.inside ?? "");
    const rows = paths.flatMap((p) =>
      !isDir(p) || !inside
        ? [{ path: p, dir: isDir(p) }]
        : [...Array.from({ length: 5 }, (_, i) => `${p}\\안의 파일 ${i + 1}.jpg`), ...(inside === "deep" ? [`${p}\\하위\\깊은 파일.png`] : [])].map((x) => ({ path: x, dir: false })),
    );
    return { rows, missing: 0, cut: false };
  }
  const o = (args.options ?? {}) as RenameOptions;
  if (cmd === "rename.preview" && o.date_mode === "taken" && ++mockReads % 4) return { reading: [(mockReads % 4) * 30, 120] };
  const order = paths.map((_, i) => i);
  if (args.order === "name") order.sort((a, b) => paths[a].localeCompare(paths[b], "ko", { numeric: true }));
  let bad = "";
  let re: RegExp | null = null;
  try {
    re = o.find ? new RegExp(o.regex ? o.find : o.find.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), o.match_case ? "g" : "gi") : null;
  } catch {
    bad = "정규식이 잘못됐어요: unterminated";
  }
  const made = order.map((i, n) => {
    const p = paths[i];
    const base = p.split("\\").pop()!;
    const dot = isDir(p) ? -1 : base.lastIndexOf(".");
    let stem = dot > 0 ? base.slice(0, dot) : base;
    let ext = dot > 0 ? base.slice(dot) : "";
    if (re) stem = stem.replace(re, o.replace ?? "");
    stem = stem.slice(o.cut_front ?? 0, stem.length - (o.cut_back ?? 0));
    if (o.strip_brackets) stem = stem.replace(/\s*[([{【][^)\]}】]*[)\]}】]\s*/g, " ").trim();
    if (o.case === "lower") stem = stem.toLowerCase();
    if (o.case === "upper") stem = stem.toUpperCase();
    const put = (piece: string, pos = "back", sep = "_") => (stem = pos === "replace" ? piece : pos === "front" ? piece + sep + stem : stem + sep + piece);
    if (o.date_mode) put("2024-05-03", o.date_pos, o.date_sep);
    if (o.number) put(String((o.number_start ?? 1) + n * (o.number_step ?? 1)).padStart(o.number_digits ?? 3, "0"), o.number_pos, o.number_sep);
    const folder = p.split("\\").slice(-2)[0];
    stem = (o.prefix ?? "").replace("{폴더}", folder) + stem + (o.suffix ?? "").replace("{폴더}", folder);
    if (o.ext_mode === "lower") ext = ext.toLowerCase();
    if (o.ext_mode === "set" && o.ext_value) ext = "." + o.ext_value;
    const name = stem + ext;
    const block = p.toLowerCase().startsWith("c:\\windows") ? "윈도우가 쓰는 폴더 안에 있어요." : "";
    const status: RenameStatus = bad || !stem ? "bad" : name === base ? "same" : block ? "bad" : "ok";
    return [i, name, status, bad || (!stem ? "이름이 비어요" : status === "bad" ? block : ""), isDir(p), p.includes("\\게임\\") ? "게임 폴더 안에 있어요" : ""] as RenamePreview["rows"][number];
  });
  const seen = new Map<string, RenamePreview["rows"][number]>();
  for (const m of made) {
    if (m[2] === "bad") continue;
    const k = (paths[m[0]].split("\\").slice(0, -1).join("\\") + "\\" + m[1]).toLowerCase();
    const x = seen.get(k);
    if (x) for (const y of [x, m]) if (y[2] !== "same") (y[2] = "conflict"), (y[3] = "새 이름이 다른 파일과 같아요");
    if (!x) seen.set(k, m);
  }
  const counts = { ok: 0, same: 0, conflict: 0, bad: 0 };
  for (const m of made) counts[m[2]]++;
  if (cmd === "rename.preview") return { rows: made, counts, warned: made.filter((m) => m[2] === "ok" && m[5]).length, digest: "d" } satisfies RenamePreview;
  const job = `n${++mockRenameJob}`;
  let i = 0;
  const step = () => {
    i++;
    send({ event: "job.progress", job, cmd, done: i, total: counts.ok, text: `이름을 바꾸는 중… ${i} / ${counts.ok}` });
    if (i < Math.min(8, counts.ok)) return void setTimeout(step, 80);
    const after = [...paths];
    for (const m of made) if (m[2] === "ok") after[m[0]] = paths[m[0]].split("\\").slice(0, -1).join("\\") + "\\" + m[1];
    const batch = MOCK_BATCHES[1].id;
    send({ event: "job.done", job, cmd, result: { batch, ok: counts.ok, asked: counts.ok, failed: [], failed_count: 0, paths: after } satisfies RenameResult });
  };
  setTimeout(step, 80);
  return { job };
}

// ---- 가짜 방주 [파일 변환] (convert.*) ----
const cv: { job: string; paths: string[]; at: number; frac: number; state: ConvertStatus["state"]; rows: ConvertStatus["rows"]; note: string; batch: string; moved: number[] } = { job: "", paths: [], at: 0, frac: 0, state: "done", rows: [], note: "", batch: "", moved: [] };
const cvKind = (p: string): ConvertKind | "" => (/\.(jpe?g|png|webp|heic|gif|bmp)$/i.test(p) ? "image" : /\.(mp4|mkv|avi|mov|webm)$/i.test(p) ? "video" : /\.(mp3|wav|flac|m4a|ogg)$/i.test(p) ? "audio" : "");
const cvSounds = (p: string) => (/\.mkv$/i.test(p) ? ["eng", "jpn"] : cvKind(p) === "image" ? [] : ["kor"]);
const CV_LANG: Record<string, string> = { eng: "영어", jpn: "일본어", kor: "한국어" };
let cvJobs = 0;
async function mockConvert(cmd: string, args: Record<string, unknown>): Promise<unknown> {
  const send = (e: BangjuEvent) => bangjuEventListeners.forEach((l) => l(e));
  const G = globalThis as Record<string, unknown>; // moaNoFfmpeg · moaAiPart — 미리보기용
  const paths = (args.paths ?? []) as string[];
  await new Promise((r) => setTimeout(r, 60));
  if (cmd === "convert.tools")
    return {
      choices: {
        image_formats: [["jpg", "JPG (사진, 작은 용량)"], ["png", "PNG (깨끗함, 투명 배경)"], ["webp", "WebP (웹용, 아주 작은 용량)"], ["bmp", "BMP"], ["tiff", "TIFF"], ["gif", "GIF"]],
        image_sizes: [["keep", "원래 크기"], ["side:3840", "축소: 긴 변 3840 (4K)"], ["side:1920", "축소: 긴 변 1920 (FHD)"], ["scale:0.5", "축소: 절반 (50%)"], ["scale:2", "확대: 2배"], ["scale:4", "확대: 4배"]],
        media_presets: [["h264", "MP4 · H.264 (어디서나 잘 열림)"], ["h265", "MP4 · H.265 (HEVC, 새 코덱)"], ["copy_mp4", "MP4로 형식만 바꾸기 (다시 압축 안 함, 아주 빠름)"], ["copy_mkv", "MKV로 형식만 바꾸기 (다시 압축 안 함, 아주 빠름)"], ["mp3", "MP3 (소리만)"], ["flac", "FLAC (소리만, 손실 없음)"]],
        media_sizes: [["keep", "원래 크기"], ["down:1080", "축소: 1080p"], ["down:720", "축소: 720p"], ["up:2160", "확대: 2160p (4K)"], ["x2", "확대: 2배"]],
        qualities: [["good", "좋게 (원본에 가깝게)"], ["normal", "보통"], ["small", "작게 (용량 줄이기)"]],
        upscalers: [["", "일반 (빠름, 부드럽게 늘림)"], ["photo", "AI · 실사용 (사진·실사 영상)"], ["anime", "AI · 그림·애니용 (빠름)"]],
        audio_rules: [["all", "모두 그대로"], ["first", "첫 번째 소리만"], ["lang_first", "고른 언어를 기본으로 (맨 앞으로)"], ["lang_only", "고른 언어만 남기기"], ["none", "소리 빼기 (무음)"]],
        denoises: [["", "안 함"], ["light", "약하게"], ["normal", "보통"], ["strong", "세게 (웅웅 소리도)"]],
        encodes: ["h264", "h265"],
        audio_only: ["flac", "mp3"],
      },
      ffmpeg: G.moaNoFfmpeg ? "" : "pc",
      nvenc: true,
      ai: G.moaAiPart ? "C:\\AI\\Bangju\\bin\\realesrgan-ncnn-vulkan.exe" : "",
      ai_dir: "C:\\AI\\Bangju\\bin",
      ai_page: "https://github.com/xinntao/Real-ESRGAN/releases",
    } satisfies ConvertTools;
  if (cmd === "convert.collect") {
    const isDir = (p: string) => !/\.[A-Za-z0-9]{1,5}$/.test(p);
    const flat = paths.flatMap((p) => (isDir(p) ? Array.from({ length: 6 }, (_, i) => `${p}\\안의 사진 ${i + 1}.png`) : [p]));
    const rows = flat.filter((p) => cvKind(p)).map((p, i) => ({ path: p, kind: cvKind(p) as ConvertKind, size: cvKind(p) === "video" ? 734_003_200 + i * 9e7 : 3_100_000 + i * 220_000 }));
    return { rows, skipped: flat.length - rows.length, missing: 0, cut: false };
  }
  if (cmd === "convert.info") {
    const rows = paths.slice(0, 3).map((p) => {
      const s = cvSounds(p);
      const v = cvKind(p) === "video";
      return { desc: cvKind(p) === "image" ? `${p.split(".").pop()!.toUpperCase()} · 4032×3024` : v ? `H.264 · 1920×1080 · 24fps · 8.1Mbps · AAC${s.length > 1 ? " · 소리 2개(영어, 일본어)" : ""}` : "MP3 · 320kbps", sounds: s.length, langs: s };
    });
    return { rows, lang_names: CV_LANG };
  }
  if (cmd === "convert.details") {
    const p = String(args.path);
    const dst = String(args.dst ?? "");
    const v = cvKind(p) !== "image";
    const ext = (x: string) => x.split(".").pop()!.toUpperCase();
    const two = (label: string, a: string, b = a): [string, string, string, boolean] => [label, a, dst ? b : "", !!dst && a !== b];
    const rows = v
      ? [two("용량", "700 MB", "448 MB (64%)"), two("형식", ext(p), ext(dst || p)), two("길이", "23:40"), two("영상 코덱", "H.264", "H.265"), two("해상도", "1920×1080"), two("초당 프레임", "24"), two("영상 비트레이트", "8.1 Mbps", "5.0 Mbps"), two("소리 1", "영어 · AAC · 스테레오 · 192kbps · 기본"), two("자막", "2개 (한국어, 영어)", "없음")]
      : [two("용량", "3.0 MB", "1.1 MB (36%)"), two("형식", ext(p), ext(dst || p)), two("해상도", "4032×3024"), two("색", "컬러"), two("찍은 날짜", "2024-05-03 14:22:10"), two("카메라", "Apple iPhone 15")];
    const s = cvSounds(p);
    const own = args.tracks as number[] | undefined;
    const all = s.map((_, i) => i);
    const want = all.filter((i) => s[i] === args.audio_lang);
    const keep = own ?? (args.audio === "none" ? [] : args.audio === "first" ? [0] : args.audio === "lang_only" && want.length ? want : args.audio === "lang_first" ? [...want, ...all.filter((i) => !want.includes(i))] : all);
    const order = [...keep, ...all.filter((i) => !keep.includes(i))];
    return {
      rows,
      tracks: order.map((i) => ({ index: i, label: `${i + 1}. ${CV_LANG[s[i]]} · AAC · 스테레오 · 192kbps${i === 0 ? " · 원래 기본" : ""}` })),
      keep: keep.length,
      text: !keep.length ? "소리를 모두 빼요." : keep.length === all.length && keep.every((x, i) => x === i) ? "소리를 모두 원래대로 넣어요." : `${keep.length}개를 담고, 기본은 ${CV_LANG[s[keep[0]]]}(${keep[0] + 1}번)이에요.`,
    } satisfies ConvertDetails;
  }
  if (cmd === "convert.status") {
    if (!cv.job) return { job: "" };
    const { paths: ps, ...rest } = cv;
    return { ...rest, total: ps.length, rows: cv.rows.slice(Number(args.after ?? 0)), ...(args.paths ? { paths: ps } : {}) };
  }
  // convert.run
  const job = `c${++cvJobs}`;
  console.log("[mock] convert.run", JSON.stringify({ ...args, paths: paths.length }));
  Object.assign(cv, { job, paths, at: 0, frac: 0, state: "run", rows: [], note: "", batch: "", moved: [] });
  const image = args.image as { format: string };
  const media = args.media as { preset: string };
  const extOf = (p: string) => (cvKind(p) === "image" ? image.format : ({ h264: "mp4", h265: "mp4", copy_mp4: "mp4", copy_mkv: "mkv" } as Record<string, string>)[media.preset] ?? media.preset);
  const step = () => {
    if (cv.job !== job) return;
    const n = paths.length;
    const p = paths[cv.at];
    const name = p.split("\\").pop()!;
    const steps = cvKind(p) === "image" ? 1 : 6;
    if (cancelled.has(job)) {
      if (cvKind(p) !== "image") cv.rows.push([cv.at, false, "", null, null, "멈췄어요"]);
      cv.state = "stopped";
      return send({ event: "job.failed", job, cmd, error: { code: "cancelled", message: "중지했어요." } });
    }
    cv.frac += 1 / steps;
    if (cv.frac < 0.999) {
      send({ event: "job.progress", job, cmd, done: Math.floor((cv.at + cv.frac) * 100), total: n * 100, text: `${cv.at + 1} / ${n} · ${name} ${Math.round(cv.frac * 100)}%` });
      return void setTimeout(step, 180);
    }
    const bad = name.includes("깨짐");
    const dir = args.out_dir ? String(args.out_dir) : p.split("\\").slice(0, -1).join("\\");
    const old = cvKind(p) === "video" ? 734_003_200 : 3_100_000;
    cv.rows.push(bad ? [cv.at, false, "", null, null, "사진을 열지 못했어요 (cannot identify image file)"] : [cv.at, true, `${dir}\\${name.replace(/\.[^.]+$/, "")}${extOf(p) === name.split(".").pop() ? " (1)" : ""}.${extOf(p)}`, Math.round(old * 0.64), 64, ""]);
    cv.at++;
    cv.frac = 0;
    send({ event: "job.progress", job, cmd, done: cv.at * 100, total: n * 100, text: `${cv.at} / ${n} · ${name}` });
    if (cv.at < n) return void setTimeout(step, 160);
    cv.at = n - 1;
    if (args.move_originals) {
      cv.moved = cv.rows.filter((r) => r[1]).map((r) => r[0]);
      cv.note = `원본 ${cv.moved.length}개를 보관함으로 옮겼어요`;
      cv.batch = MOCK_BATCHES[0].id;
    }
    cv.state = "done";
    send({ event: "job.done", job, cmd, result: { ok: cv.rows.filter((r) => r[1]).length, bad: cv.rows.filter((r) => !r[1]).length, note: cv.note, batch: cv.batch } });
  };
  setTimeout(step, 100);
  return { job };
}

let bangjuOn = false;
let mockCachedList: BangjuGameList | null = null;
let bangjuWindow = false;
let bangjuError: string | null = null;
const bangjuEventListeners = new Set<(e: BangjuEvent) => void>();
const bangjuStatusListeners = new Set<(s: BangjuStatus) => void>();
const MOCK_BANGJU_MENU: BangjuMenuItem[] = [
  { cmd: "engine.quit", title: "창 없는 방주 끄기", long: false, changes: "none" },
  { cmd: "games.archive", title: "게임 압축 보관", long: true, changes: "files" },
  { cmd: "games.archive_dir", title: "압축본 폴더 고르기", long: false, changes: "none" },
  { cmd: "games.list", title: "게임 목록", long: false, changes: "none" },
  { cmd: "games.mark", title: "게임인지 정하기", long: true, changes: "none" },
  { cmd: "games.remove", title: "게임 지우기 (보관함으로)", long: true, changes: "files", cancel: false },
  { cmd: "games.remove_info", title: "게임을 지우면 무엇이 옮겨지는지 보기", long: false, changes: "none" },
  { cmd: "games.scan", title: "게임 찾기", long: true, changes: "none" },
  { cmd: "games.unpack", title: "게임 풀기", long: true, changes: "files" },
  { cmd: "health.status", title: "PC 상태 보기", long: false, changes: "none" },
  { cmd: "history.items", title: "기록의 파일 보기", long: false, changes: "none" },
  { cmd: "history.list", title: "기록 보기", long: false, changes: "none" },
  { cmd: "history.purge", title: "영구 삭제", long: true, changes: "files", cancel: false, who: "person" },
  { cmd: "history.recycle", title: "휴지통으로 보내기", long: true, changes: "files", cancel: false },
  { cmd: "history.restore", title: "되돌리기", long: true, changes: "files", cancel: false },
  { cmd: "history.verify", title: "기록을 실제 파일과 맞추기", long: false, changes: "none" },
  { cmd: "job.cancel", title: "일 중지", long: false, changes: "none" },
  { cmd: "job.list", title: "도는 일 보기", long: false, changes: "none" },
  { cmd: "job.page", title: "긴 결과 나눠 받기", long: false, changes: "none" },
  { cmd: "dups.hold", title: "중복 파일을 보관함으로", long: true, changes: "files" },
  { cmd: "dups.info", title: "이 파일을 왜 중복으로 봤는지 자세히", long: false, changes: "none" },
  { cmd: "dups.keep", title: "남길 파일 바꾸기", long: false, changes: "none" },
  { cmd: "dups.options", title: "중복 찾기: 찾을 곳과 기준", long: false, changes: "none" },
  { cmd: "dups.regroup", title: "유사도 기준만 바꿔서 다시 묶기", long: false, changes: "none" },
  { cmd: "dups.result", title: "찾은 중복 보기", long: false, changes: "none" },
  { cmd: "dups.scan", title: "중복 찾기", long: true, changes: "none" },
  { cmd: "photos.collect", title: "사진을 묶음 폴더로 모으기", long: true, changes: "files" },
  { cmd: "photos.hold", title: "사진을 보관함으로", long: true, changes: "files" },
  { cmd: "photos.scan", title: "사진 고르기: 사진 읽기", long: true, changes: "none" },
  { cmd: "junk.fix", title: "확장자 고치기", long: true, changes: "files", cancel: false },
  { cmd: "junk.hold", title: "찌꺼기·깨진 파일을 보관함으로", long: true, changes: "files" },
  { cmd: "junk.options", title: "찌꺼기·깨진 파일: 찾을 곳과 찾을 것", long: false, changes: "none" },
  { cmd: "junk.result", title: "찾은 찌꺼기·깨진 파일 보기", long: false, changes: "none" },
  { cmd: "junk.scan", title: "찌꺼기·깨진 파일 찾기", long: true, changes: "none" },
  { cmd: "ping", title: "살아 있는지 보기", long: false, changes: "none" },
  { cmd: "programs.clean", title: "남은 찌꺼기 치우기", long: true, changes: "system", cancel: false },
  { cmd: "programs.list", title: "설치된 프로그램 보기", long: false, changes: "none" },
  { cmd: "programs.orphans", title: "남은 폴더 찾기", long: true, changes: "none", cancel: true },
  { cmd: "programs.traces", title: "남은 레지스트리 찾기", long: true, changes: "none", cancel: true },
  { cmd: "programs.find", title: "설치 목록에서 찾기", long: false, changes: "none" },
  { cmd: "programs.remove", title: "프로그램 제거", long: true, changes: "system", cancel: false, who: "person" },
  { cmd: "programs.skip", title: "제거 창 그만 기다리기", long: false, changes: "none" },
  { cmd: "show", title: "방주 창 열기", long: false, changes: "none" },
  { cmd: "rules.auto", title: "하루 한 번 자동 분류", long: false, changes: "system" },
  { cmd: "rules.check", title: "기준 하나 확인하기", long: false, changes: "none" },
  { cmd: "rules.get", title: "자동 분류: 분류할 폴더와 기준", long: false, changes: "none" },
  { cmd: "rules.plan", title: "기준대로 옮길 파일 미리 보기", long: true, changes: "none" },
  { cmd: "rules.reset", title: "처음 기본 기준으로 되돌리기", long: false, changes: "system" },
  { cmd: "rules.run", title: "기준대로 옮기기", long: true, changes: "files" },
  { cmd: "rules.save", title: "자동 분류 기준 저장", long: false, changes: "system" },
  { cmd: "unwrap.options", title: "하위 폴더 풀기: 볼 폴더와 방식", long: false, changes: "none" },
  { cmd: "unwrap.preview", title: "풀면 이름이 어떻게 되는지 보기", long: false, changes: "none" },
  { cmd: "unwrap.run", title: "하위 폴더 풀기", long: true, changes: "files" },
  { cmd: "unwrap.scan", title: "하위 폴더와 안에 든 것 읽기", long: true, changes: "none" },
  { cmd: "tasks.end", title: "프로그램 끝내기", long: true, changes: "system", cancel: false },
  { cmd: "tasks.info", title: "프로그램 하나 자세히", long: false, changes: "none" },
  { cmd: "tasks.kill", title: "강제로 끝내기", long: true, changes: "system", cancel: false, who: "person" },
  { cmd: "tasks.list", title: "실행 중인 프로그램 보기", long: false, changes: "none" },
  { cmd: "tasks.mark", title: "'필요 없음' 표시", long: false, changes: "none" },
  { cmd: "tasks.startup", title: "시작할 때 켜지는 프로그램 보기", long: false, changes: "none" },
  { cmd: "tasks.startup_set", title: "시작할 때 켜지게·안 켜지게", long: false, changes: "system" },
];

// ---- 가짜 방주 [기록] (history.*) — 브라우저에서 모아 기록 화면을 볼 때 ----
type MockMove = HistoryItem & { batch: string };
type MockBatch = { id: string; title: string; kind: string; ageDays: number };
const MOCK_BATCHES: MockBatch[] = [
  { id: "20261219-140211", title: "중복 찾기 · 지우기", kind: "duplicates", ageDays: 0.2 },
  { id: "20261218-221003", title: "이름 바꾸기", kind: "rename", ageDays: 1.1 },
  { id: "20261216-090500", title: "자동 분류", kind: "rules", ageDays: 3.4 },
  { id: "20261207-183000", title: "폴더 다듬기 · 빈 폴더", kind: "folders", ageDays: 12.2 },
  { id: "20261109-101500", title: "중복 찾기 · 지우기", kind: "duplicates", ageDays: 40.5 },
  { id: "20261030-120000", title: "다운로드 중복", kind: "watch", ageDays: 50 },
];
let mockMoveId = 1;
const MOCK_MOVES: MockMove[] = [];
function mockMove(batch: string, name: string, place: HistoryPlace, size: number, extra: Partial<HistoryItem> = {}) {
  const src = `D:\\다운로드\\${name}`;
  const dst =
    place === "moved_out" ? `D:\\정리\\2026-12\\${name}` : place === "renamed" ? `D:\\사진\\여행 ${mockMoveId}.jpg` : `D:\\_정리대기\\${batch} 작업\\다운로드\\${name}`;
  MOCK_MOVES.push({ id: mockMoveId++, batch, name: place === "renamed" ? dst.split("\\").pop()! : name, src, dst, size, place, keep: false, note: "", registry: false, extra: "", ...extra });
}
["영상 A (1).mp4", "영상 A 복사본.mp4", "사진 3.jpg", "사진 3 (1).jpg", "설치파일.exe"].forEach((n, i) =>
  mockMove(MOCK_BATCHES[0].id, n, "held", [812_000_000, 812_000_000, 4_200_000, 4_200_000, 96_000_000][i], i === 2 ? { keep: true } : {}),
);
["IMG_0001.jpg", "IMG_0002.jpg", "IMG_0003.jpg"].forEach((n) => mockMove(MOCK_BATCHES[1].id, n, "renamed", 3_100_000));
["보고서.pdf", "견적서.xlsx", "회의록.docx", "사진.zip", "음악.mp3", "메모.txt"].forEach((n, i) => mockMove(MOCK_BATCHES[2].id, n, "moved_out", 120_000 * (i + 1)));
["빈 폴더 1", "빈 폴더 2", "빈 폴더 3"].forEach((n, i) => mockMove(MOCK_BATCHES[3].id, n, i === 2 ? "restored" : "held", 0));
["옛 영상.mkv", "옛 영상 (2).mkv", "백업.zip", "백업 (1).zip", "남은 파일.iso"].forEach((n, i) =>
  mockMove(MOCK_BATCHES[4].id, n, i < 4 ? "bin" : "held", [2_100_000_000, 2_100_000_000, 340_000_000, 340_000_000, 4_700_000_000][i]),
);
["a.zip", "b.zip", "c.zip"].forEach((n, i) => mockMove(MOCK_BATCHES[5].id, n, i < 2 ? "purged" : "missing", 50_000_000, i === 2 ? { note: "보관함에서 없어졌어요 (직접 지우거나 옮긴 것 같아요)" } : {}));
let mockJob = 1;

function mockHistory(cmd: string, args: Record<string, unknown>): unknown {
  const iso = (ageDays: number) => {
    const d = new Date(Date.now() - ageDays * 86_400_000);
    const p = (n: number) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:00`;
  };
  if (cmd === "history.verify") return { changed: 0 };
  if (cmd === "history.list") {
    const held: Record<string, number> = {};
    const items = MOCK_BATCHES.map((b) => {
      const ms = MOCK_MOVES.filter((m) => m.batch === b.id);
      const places: Partial<Record<HistoryPlace, { count: number; size: number }>> = {};
      for (const m of ms) {
        const d = (places[m.place] ??= { count: 0, size: 0 });
        d.count += 1;
        d.size += m.size;
        if (m.place === "held") held["D:\\"] = (held["D:\\"] ?? 0) + m.size;
      }
      return {
        id: b.id, created: iso(b.ageDays), kind: b.kind, title: b.title, status: "active", files: ms.length,
        size: ms.reduce((a, m) => a + m.size, 0), places, kept: ms.filter((m) => m.place === "held" && m.keep).length, age_days: b.ageDays,
        screen: ({ duplicates: "중복 찾기", rename: "이름 바꾸기", rules: "자동 분류", folders: "폴더 다듬기", watch: "다운로드 알림" } as Record<string, string>)[b.kind] ?? "그 밖",
      };
    });
    return { items, total_batches: items.length, held_by_drive: held, retention_days: 30, auto_recycle: true, quarantine_name: "_정리대기" };
  }
  if (cmd === "history.items") {
    const place = String(args.place ?? "");
    const ms = MOCK_MOVES.filter((m) => m.batch === args.batch && (!place || m.place === place));
    const offset = Number(args.offset ?? 0);
    return { batch: args.batch, offset, total: ms.length, items: ms.slice(offset, offset + Number(args.limit ?? 500)) };
  }
  if (cmd === "history.purge") {
    if (args.confirmed !== true) throw "needs_confirm: 사람이 확인한 뒤 confirmed 를 붙여 다시 보내 주세요.";
    const ids = new Set((args.moves as number[]) ?? []);
    const batches = new Set((args.batches as string[]) ?? []);
    const places = (args.places as string[]) ?? [];
    const ms = MOCK_MOVES.filter((m) => (ids.has(m.id) || (batches.has(m.batch) && (!places.length || places.includes(m.place)))) && (m.place === "held" || m.place === "bin"));
    const job = `j${mockJob++}`;
    const send = (e: BangjuEvent) => bangjuEventListeners.forEach((l) => l(e));
    setTimeout(() => {
      if (!ms.length) {
        send({ event: "job.failed", job, cmd, error: { code: "bad_args", message: "보관함이나 휴지통에 있는 파일을 골라 주세요." } });
        return;
      }
      send({ event: "job.progress", job, cmd, done: 0, total: 0, text: "방주 확인 창에서 골라 주세요" });
      setTimeout(() => {
        // 진짜로는 방주가 자기 창을 띄운다 (기본 버튼 [취소]). 미리보기에서는 브라우저 확인 창으로 흉내.
        const yes = window.confirm(`(방주 확인 창 흉내) 파일 ${ms.length}개를 영구 삭제할까요?\n되돌릴 수 없어요.`);
        const base = { asked: ms.length, failed: [], failed_count: 0, notes: [], notes_count: 0 };
        if (!yes) {
          send({ event: "job.done", job, cmd, result: { ...base, ok: 0, bytes: 0, declined: true, why: "취소해서 아무것도 지우지 않았어요." } });
          return;
        }
        for (const m of ms) m.place = "purged";
        send({ event: "job.done", job, cmd, result: { ...base, ok: ms.length, bytes: ms.reduce((a, m) => a + m.size, 0), declined: false } });
        send({ event: "changed", what: "history" });
      }, 600);
    }, 150);
    return { job };
  }
  if (cmd === "history.restore" || cmd === "history.recycle") {
    if (args.confirmed !== true) throw "needs_confirm: 사람이 확인한 뒤 confirmed 를 붙여 다시 보내 주세요.";
    const ids = new Set((args.moves as number[]) ?? []);
    const batches = new Set((args.batches as string[]) ?? []);
    if (batches.has("photos-move")) {
      mockPhotoPickBack();
      const job = `j${mockJob++}`;
      setTimeout(() => bangjuEventListeners.forEach((l) => l({ event: "job.done", job, cmd, result: { ok: 1, failed: [], failed_count: 0 } } as never)), 300);
      return { job };
    }
    if (batches.has("rules-run")) {
      mockRulesBack();
      const job = `j${mockJob++}`;
      setTimeout(() => bangjuEventListeners.forEach((l) => l({ event: "job.done", job, cmd, result: { ok: 9, failed: [], failed_count: 0 } } as never)), 500);
      return { job };
    }
    if ([...batches].some((b) => b.startsWith("games-"))) {
      mockGameManageBack();
      const job = `j${mockJob++}`;
      setTimeout(() => {
        bangjuEventListeners.forEach((l) => l({ event: "job.done", job, cmd, result: { ok: batches.size, failed: [], failed_count: 0 } } as never));
        bangjuEventListeners.forEach((l) => l({ event: "changed", what: "games" } as never));
      }, 500);
      return { job };
    }
    if (batches.has("unwrap-run")) {
      mockUnwrapBack();
      const job = `j${mockJob++}`;
      setTimeout(() => bangjuEventListeners.forEach((l) => l({ event: "job.done", job, cmd, result: { ok: 9, failed: [], failed_count: 0 } } as never)), 500);
      return { job };
    }
    if (batches.has("dups-hold")) {
      const n = dp.gone.size;
      dp.gone.clear();
      const job = `j${mockJob++}`;
      setTimeout(() => bangjuEventListeners.forEach((l) => l({ event: "job.done", job, cmd, result: { asked: n, ok: n, failed_count: 0 } })), 300);
      return { job };
    }
    for (const how of ["fix", "hold"])
      if (batches.has(`junk-${how}`)) {
        const back = [...jk.gone].filter((x) => x[1] === how);
        back.forEach((x) => jk.gone.delete(x[0]));
        const job = `j${mockJob++}`;
        setTimeout(() => bangjuEventListeners.forEach((l) => l({ event: "job.done", job, cmd, result: { asked: back.length, ok: back.length, failed_count: 0 } })), 300);
        return { job };
      }
    const places = (args.places as string[]) ?? [];
    const sel = MOCK_MOVES.filter((m) => ids.has(m.id) || (batches.has(m.batch) && (!places.length || places.includes(m.place))));
    const restore = cmd === "history.restore";
    const ms = sel.filter((m) => (restore ? ["held", "moved_out", "renamed"].includes(m.place) : m.place === "held"));
    const job = `j${mockJob++}`;
    const send = (e: BangjuEvent) => bangjuEventListeners.forEach((l) => l(e));
    let done = 0;
    const tick = () => {
      if (done < ms.length) {
        done = Math.min(ms.length, done + 1);
        send({ event: "job.progress", job, cmd, done: restore ? done : 0, total: restore ? ms.length : 0, text: restore ? "원래 위치로 되돌리는 중" : "휴지통으로 보내는 중" });
        setTimeout(tick, 250);
        return;
      }
      if (!ms.length) {
        send({ event: "job.failed", job, cmd, error: { code: "bad_args", message: restore ? "되돌릴 파일이 없어요." : "보관함에 있는 파일을 골라 주세요." } });
        return;
      }
      const failed = ms.filter((m) => m.name === "설치파일.exe" && !restore);
      for (const m of ms) if (!failed.includes(m)) m.place = restore ? "restored" : "bin";
      const ok = ms.length - failed.length;
      send({
        event: "job.done", job, cmd,
        result: {
          asked: ms.length, ok, bytes: ms.filter((m) => !failed.includes(m)).reduce((a, m) => a + m.size, 0),
          failed: failed.map((m) => ({ path: m.dst, why: "휴지통으로 보내지 못했어요" })), failed_count: failed.length,
          notes: restore && ms.some((m) => m.name.includes("(1)")) ? [{ path: ms[0].src, why: "원래 위치에 같은 이름이 있어서 '(1)'을 붙였어요" }] : [],
          notes_count: 0,
        },
      });
      send({ event: "changed", what: "history" });
    };
    setTimeout(tick, 200);
    return { job };
  }
  throw `가짜 방주에는 '${cmd}' 주문이 없어요.`;
}

// ---- 가짜 방주 [게임 관리] (games.*) — 브라우저에서 모아 게임 탭을 볼 때 ----
const GB = 1024 ** 3;
function mockGame(name: string, path: string, engine: string, extra: Partial<BangjuGame> = {}): BangjuGame {
  return {
    path, name, folder: path.split("\\").pop()!, engine, platform: "", exe: path + "\\Game.exe", size: 1.2 * GB, files: 812,
    last_save: "2026-12-18T22:10:00", installer: "", steam_appid: "", steam_managed: false,
    saves: [{ path: path + "\\www\\save", where: "게임 폴더 안", how: `${engine} 세이브 위치`, sure: "확실", size: 48_000, files: 6, mtime: Date.now() / 1000 - 86400, registry: false }],
    state: "folder", archive: null, running: false, can_archive: true, why: "", can_unpack: false, ...extra,
  };
}
const MOCK_GAMES: BangjuGame[] = [
  mockGame("용사 이야기", "D:\\Games\\용사 이야기", "쯔구르 MV"),
  mockGame("렌파이 게임", "D:\\Games\\렌파이 게임", "Ren'Py", {
    state: "archived", can_archive: false, can_unpack: true, size: 3.4 * GB, files: 2410,
    saves: [{ path: "C:\\Users\\me\\AppData\\Roaming\\RenPy\\RenGame-123", where: "AppData\\Roaming\\RenPy", how: "Ren'Py save_directory", sure: "확실", size: 220_000, files: 14, mtime: Date.now() / 1000 - 9 * 86400, registry: false }],
    archive: { archive: "E:\\게임 압축본\\렌파이 게임.7z", name: "렌파이 게임", path: "D:\\Games\\렌파이 게임", exe: "D:\\Games\\렌파이 게임\\Game.exe", size: 3.4 * GB, files: 2410, archive_size: 1.1 * GB, archived: "2026-12-01T10:00:00", updated: "2026-12-01T10:00:00", unpacked: false, saves_outside: [] },
  }),
  mockGame("Hollow Knight", "C:\\Program Files\\Hollow Knight", "Unity", {
    exe: "C:\\Program Files\\Hollow Knight\\Hollow Knight.exe", size: 9.1 * GB, can_archive: false,
    why: "설치형 게임이에요(제거 프로그램이 있거나 Program Files 안). 압축 보관 대신 [프로그램 지우기]로 지워요.",
    saves: [{ path: "C:\\Users\\me\\AppData\\LocalLow\\Team Cherry\\Hollow Knight", where: "AppData\\LocalLow", how: "Unity 회사\\제품 이름", sure: "확실", size: 1_800_000, files: 22, mtime: Date.now() / 1000 - 3600, registry: false },
      { path: "HKEY_CURRENT_USER\\Software\\Team Cherry\\Hollow Knight", where: "레지스트리", how: "Unity 설정(PlayerPrefs)", sure: "확실", size: 0, files: 0, mtime: 0, registry: true }],
  }),
  mockGame("Stardew Valley", "C:\\Steam\\steamapps\\common\\Stardew Valley", "XNA", {
    platform: "스팀", steam_appid: "413150", steam_managed: true, can_archive: false,
    why: "Steam이 설치한 게임이에요. 압축 보관 대신 Steam에서 지우고, 다시 할 때 Steam에서 받아요.",
    saves: [{ path: "C:\\Users\\me\\AppData\\Roaming\\StardewValley", where: "AppData\\Roaming", how: "게임 이름과 같은 폴더", sure: "아마", size: 2_400_000, files: 9, mtime: Date.now() / 1000 - 2 * 86400, registry: false }],
  }),
  // 0.12.0: 압축 보관 추천에 나올 것들
  mockGame("옛 모험", "D:\\Games\\옛 모험", "Unity", { size: 6.2 * GB, last_save: "2025-09-12T21:00:00" }),
  mockGame("달빛 카페", "D:\\Games\\달빛 카페", "Ren'Py", { size: 0.9 * GB, last_save: "2026-08-03T21:00:00" }),
  mockGame("봄날의 편지", "D:\\Games\\봄날의 편지", "쯔구르 MZ", { size: 2.1 * GB, last_save: null }),
];
// 0.5.0: 가짜 작품 정보 (모두 지어낸 것). 표지는 그림 대신 색 카드.
const mockInfo = { on: false, adult: false, cover: true, folder: false };
const mockCover = (a: string, b: string, t: string, w = 560, h = 420) =>
  "data:image/svg+xml," +
  encodeURIComponent(
    `<svg xmlns='http://www.w3.org/2000/svg' width='${w}' height='${h}'><defs><linearGradient id='g' x2='0' y2='1'><stop stop-color='${a}'/><stop offset='1' stop-color='${b}'/></linearGradient></defs><rect width='100%' height='100%' fill='url(#g)'/><circle cx='${w * 0.75}' cy='${h * 0.25}' r='${h * 0.12}' fill='#fff3b0'/><text x='50%' y='62%' font-size='${w * 0.12}' font-weight='800' fill='white' text-anchor='middle' font-family='sans-serif'>${t}</text></svg>`,
  );
const work = (site: GameWork["site"], id: string, title: string, maker: string, genres: string[], date: string, sure: GameWork["sure"], cover: string): GameWork => ({
  site, id, title, maker, genres, date, sure, cover, age: "all", url: `https://example.com/${id}`, site_name: { dlsite: "DLsite", steam: "Steam", vndb: "VNDB", own: "내 그림" }[site],
});
const MOCK_WORKS: Record<string, GameWork> = {
  "용사 이야기": work("dlsite", "RJ01234567", "勇者の夏", "夏空工房", ["롤플레잉", "판타지"], "2024-07-01", "number", mockCover("#38bdf8", "#fde68a", "勇者の夏")),
  "렌파이 게임": work("vndb", "v90001", "Letters in Bloom", "Petal Works", ["비주얼 노벨", "일상"], "2022-03-14", "title", mockCover("#f9a8d4", "#a78bfa", "Letters", 420, 600)),
  "Hollow Knight": work("steam", "900010", "Lantern Below", "Moth Harbor", ["액션", "판타지"], "2017-02-24", "number", mockCover("#1e293b", "#64748b", "LANTERN", 460, 215)),
};
const mockWebs = (q: string) =>
  [["ko", "한국어"], ["ja", "일본어"], ["en", "영어"]].map(([lang, label]) => ({ lang, label, url: `https://www.google.com/search?q=${encodeURIComponent(q)}&hl=${lang}` }));
const mockWithInfo = (g: BangjuGame): BangjuGame => ({ ...g, info: null, info_state: "", code: "", web: mockWebs(g.name), candidates: [] });

let mockArchiveDir = "";
let mockAfter: "hold" | "bin" = "hold";
const mockNotGames: string[] = [];

function mockGames(cmd: string, args: Record<string, unknown>): unknown {
  const send = (e: BangjuEvent) => bangjuEventListeners.forEach((l) => l(e));
  if (cmd === "games.list") {
    return {
      games: MOCK_GAMES.map((g) => (g.info ? { ...g } : { ...mockWithInfo(g), ...(g.info_state ? { info_state: g.info_state, candidates: g.candidates, info_log: g.info_log } : {}) })),
      info: {
        ...mockInfo,
        found: MOCK_GAMES.filter((g) => g.info && g.info.sure !== "title").length,
        maybe: MOCK_GAMES.filter((g) => g.info?.sure === "title").length,
        pick: MOCK_GAMES.filter((g) => !g.info && g.info_state === "pick").length,
        none: MOCK_GAMES.filter((g) => !g.info && g.info_state === "none").length,
        todo: MOCK_GAMES.filter((g) => !g.info && !g.info_state).length,
      },
      scanned: "2026-12-20T14:30:00", roots: ["D:\\Games"], archive_dir: mockArchiveDir,
      archive_free: mockArchiveDir ? 412 * GB : -1, archive_level: "normal", archive_after: mockAfter, unsure_count: mockUnsure().length, unsure: mockUnsure(), not_games: mockNotGames, seven_zip: true, running_checked: true,
    } satisfies BangjuGameList;
  }
  if (cmd === "games.remove_info") {
    const g = MOCK_GAMES.find((x) => x.path === args.path);
    if (!g) throw "방주가 모르는 게임 폴더예요. [게임 찾기]를 한 뒤에 다시 해 주세요.";
    return {
      path: g.path, exists: g.state !== "archived", shortcuts: g.name === "용사 이야기" ? ["C:\\Users\\me\\Desktop\\용사 이야기.lnk"] : [],
      backup_dir: "C:\\Users\\me\\Documents\\방주 정리기 세이브 보관함", archive: g.archive?.archive ?? "", archive_size: g.archive?.archive_size ?? 0,
      block: g.steam_managed
        ? { reason: "steam", appid: g.steam_appid, text: "Steam이 설치한 게임이에요." }
        : g.path.startsWith("C:\\Program Files")
          ? { reason: "installed", key: "HKLM\\…\\Uninstall\\Hollow", name: g.name, text: "설치한 게임이에요." }
          : null,
    };
  }
  if (cmd === "games.archive_dir") {
    mockArchiveDir = String(args.path ?? "");
    return { archive_dir: mockArchiveDir };
  }
  const job = `j${mockJob++}`;
  const ticks = (texts: string[], end: () => void) => {
    let pct = 0;
    let step = 0;
    const tick = () => {
      if (cancelled.has(job)) {
        send({ event: "job.failed", job, cmd, error: { code: "cancelled", message: "중지했어요." } });
        return;
      }
      pct += 20;
      if (pct > 100) {
        pct = 0;
        step++;
      }
      if (step >= texts.length) return end();
      send({ event: "job.progress", job, cmd, done: pct, total: 100, text: texts[step] });
      setTimeout(tick, 220);
    };
    setTimeout(tick, 150);
  };
  if (cmd === "games.scan") {
    ticks(["폴더 1,204개 확인 · 게임 4개 찾음", "세이브 위치 찾는 중…"], () =>
      send({ event: "job.done", job, cmd, result: { items: MOCK_GAMES.map((g) => ({ name: g.name })), roots: ["D:\\Games"], missing_roots: [], errors: [] } }),
    );
    return { job };
  }
  if (cmd === "games.mark") {
    const i = MOCK_GAMES.findIndex((x) => x.path === args.path);
    if (args.game === false && i >= 0) mockNotGames.push(MOCK_GAMES.splice(i, 1)[0].path);
    else if (args.game === false) mockNotGames.push(String(args.path));
    else if (args.game === true) MOCK_GAMES.push(mockGame(String(args.path).split("\\").pop()!, String(args.path), "엔진 모름"));
    setTimeout(() => send({ event: "job.done", job, cmd, result: { path: args.path, game: args.game } }), 80);
    return { job };
  }
  if (cmd.startsWith("games.info.") && cmd !== "games.info.setup") {
    if (!mockInfo.on && cmd !== "games.info.cover") throw "인터넷에서 게임 정보 찾기가 꺼져 있어요. 먼저 켜 주세요.";
    const one = MOCK_GAMES.find((x) => x.path === args.path);
    const over = (result: unknown) => {
      send({ event: "job.done", job, cmd, result });
      send({ event: "changed", what: "games" });
    };
    const fake: GameCandidate[] = [
      { site: "steam", id: "900022", title: "Farm by the Lake", maker: "Lake House", date: "2016-02-26", url: "https://example.com/900022" },
      { site: "dlsite", id: "RJ01234999", title: "湖のほとりの農場", maker: "夏空工房", date: "2019-05-02", url: "https://example.com/RJ01234999" },
    ];
    if (cmd === "games.info.find") {
      const want = MOCK_GAMES.filter((g) => (args.paths ? (args.paths as string[]).includes(g.path) : !g.info && (args.again || !g.info_state)));
      ticks(want.map((g) => `정보 찾는 중 · ${g.name}`), () => {
        for (const g of want) {
          g.info = MOCK_WORKS[g.name] ?? null;
          g.info_state = g.info ? (g.info.sure === "title" ? "maybe" : "found") : "pick";
          if (!g.info) g.candidates = fake;
          g.info_log = { when: "2026-12-22T16:23:19", asked: g.info?.sure === "number" ? [`DLsite 번호 ${g.info.id}`] : [`Steam 제목 '${g.name}'`, `VNDB 제목 '${g.name}'`, `DLsite 제목 '${g.name}'`] };
        }
        over({ found: want.filter((g) => g.info?.sure === "number").length, maybe: want.filter((g) => g.info?.sure === "title").length, pick: want.filter((g) => !g.info).length, none: 0, covers: want.filter((g) => g.info).length, blocked: [] });
      });
      return { job };
    }
    if (cmd === "games.info.search") {
      setTimeout(() => send({ event: "job.done", job, cmd, result: { path: args.path, candidates: fake, blocked: [] } }), 700);
      return { job };
    }
    if (cmd === "games.info.cover") {
      if (one) one.info = { ...(one.info ?? work("own", "own", "", "", [], "", "person", "")), cover: mockCover("#fb7185", "#fbbf24", "내 표지") };
      if (one) one.info_state = "found";
      setTimeout(() => send({ event: "changed", what: "games" }), 50);
      return { path: args.path };
    }
    setTimeout(() => {
      if (one && args.clear) Object.assign(one, { info: null, info_state: "none", candidates: [] });
      else if (one && args.ok && one.info) one.info = { ...one.info, sure: "person" };
      else if (one) {
        const c = fake.find((x) => x.id === args.id)!;
        one.info = work(c.site as GameWork["site"], c.id, c.title, c.maker!, ["시뮬레이션", "일상"], c.date!, "person", mockCover("#86efac", "#16a34a", "FARM"));
        one.info_state = "found";
      }
      over({ path: args.path });
    }, 400);
    return { job };
  }
  if (args.confirmed !== true) throw "needs_confirm: 사람이 확인한 뒤 confirmed 를 붙여 다시 보내 주세요.";
  if (cmd === "games.info.setup") {
    Object.assign(mockInfo, { on: !!args.on, adult: !!args.adult, cover: !!args.cover, folder: !!args.folder });
    return { ...mockInfo };
  }
  if (cmd === "games.icons.sync") {
    mockInfo.folder = !!args.on;
    ticks(["폴더 그림 바꾸는 중"], () => {
      const n = MOCK_GAMES.filter((g) => g.info?.cover).length;
      send({ event: "job.done", job, cmd, result: { on: !!args.on, changed: args.on ? n : 0, reverted: args.on ? 0 : n, own: [], failed: [] } });
      send({ event: "changed", what: "games" });
    });
    return { job };
  }
  if (cmd === "games.archive") {
    if (args.after === "hold" || args.after === "bin") mockAfter = args.after;
    const g = MOCK_GAMES.find((x) => x.path === args.path);
    if (!g) throw "게임 폴더를 찾을 수 없어요.";
    ticks([`압축하는 중 · ${g.name}`, `압축본 시험 중 · ${g.name}`], () => {
      const archive = `${mockArchiveDir}\\${g.name}.7z`;
      Object.assign(g, {
        state: "archived", can_archive: false, can_unpack: true,
        archive: { archive, name: g.name, path: g.path, exe: g.exe, size: g.size, files: g.files, archive_size: g.size * 0.4, archived: "2026-12-20T15:00:00", updated: "2026-12-20T15:00:00", unpacked: false, saves_outside: [] },
      });
      send({ event: "job.done", job, cmd, result: { name: g.name, archive, updated: false, saves_zip: "C:\\Users\\me\\Documents\\방주 정리기 세이브 보관함\\" + g.name + ".zip", saves: 6, moved: true, after: mockAfter, binned: mockAfter === "bin", bin_why: "", failed: [], size: g.size, files: g.files, archive_size: g.size * 0.4 } });
      send({ event: "changed", what: "history" });
      send({ event: "changed", what: "games" });
    });
    return { job };
  }
  if (cmd === "games.remove") {
    const i = MOCK_GAMES.findIndex((x) => x.path === args.path);
    ticks(["세이브를 백업하고 보관함으로 옮기는 중…"], () => {
      const g = MOCK_GAMES[i];
      if (args.what === "folder" && g.archive) g.state = "archived";
      else MOCK_GAMES.splice(i, 1);
      send({ event: "job.done", job, cmd, result: { path: g.path, name: g.name, what: args.what, moved: true, ok: 2, bytes: g.size, saves_zip: args.backup ? "C:\\Users\\me\\Documents\\방주 정리기 세이브 보관함\\" + g.name + ".zip" : "", saves: 6, failed: [], failed_count: 0 } });
      send({ event: "changed", what: "games" });
    });
    return { job };
  }
  if (cmd === "games.unpack") {
    const g = MOCK_GAMES.find((x) => x.archive?.archive === args.archive);
    if (!g) throw "압축본을 찾을 수 없어요.";
    ticks([`푸는 중 · ${g.name}`], () => {
      const other = args.other_name === true;
      if (!other) Object.assign(g, { state: "unpacked", can_archive: true, can_unpack: false });
      send({ event: "job.done", job, cmd, result: { name: g.name, path: other ? g.path + " (2)" : g.path, exe: g.exe, archive: args.archive, size: g.size } });
      send({ event: "changed", what: "games" });
    });
    return { job };
  }
  throw `가짜 방주에는 '${cmd}' 주문이 없어요.`;
}
const cancelled = new Set<string>();

// ---- 가짜 방주 [프로그램 지우기]·PC 상태 (0.8.0) ----
function mockUnsure() {
  return [
    ["영상 도구", "ffmpeg.exe", "잘 알려진 도구예요"],
    ["모드 관리자 2", "ModManager.exe", "게임 엔진·세이브·작품 번호 같은 것이 없어요"],
    ["이름 없는 폴더", "start.exe", "게임 엔진·세이브·작품 번호 같은 것이 없어요"],
    ["글꼴 바꾸기", "fontpatch.exe", "게임 엔진·세이브·작품 번호 같은 것이 없어요"],
    ["옛 게임 모음 아주 긴 이름의 폴더 아주 긴 이름", "launcher.exe", "실행 파일이 여러 개인데 게임 엔진이나 세이브가 없어요"],
  ]
    .map(([n, exe, why]) => ({ path: `D:\\Games\\${n}`, exe: `D:\\Games\\${n}\\${exe}`, why }))
    .filter((u) => !mockNotGames.includes(u.path) && !MOCK_GAMES.some((g) => g.path === u.path));
}

const mockFound = (name: string, extra: Record<string, unknown> = {}) => ({
  key: `HKLM\\…\\Uninstall\\${name}`, name, version: "3.2.1", publisher: "지어낸 회사", install_dir: `C:\\Program Files\\${name}`, size: 420_000_000, install_date: "2026-03-01",
  scope: "64", tags: [], notes: [], protect: "", can_remove: true, how: "folder", sure: true, ...extra,
});

function mockPrograms(cmd: string, args: Record<string, unknown>): unknown {
  const send = (e: BangjuEvent) => bangjuEventListeners.forEach((l) => l(e));
  if (cmd === "programs.find") {
    const n = String((args.names as string[])[0]);
    if (n === "메모장" || n === "파일 탐색기") return { found: [], reason: "windows", admin: false };
    if (n === "ComfyUI" || n === "GPT-SoVITS") return { found: [], reason: "none", admin: false };
    if (n === "Word" || n === "Excel" || n === "PowerPoint") return { found: [mockFound("Office 모음 2026", { sure: false })], reason: "", admin: false };
    if (n === "Blender") return { found: [mockFound("Blender 4.5"), mockFound("Blender 5.0")].map((f) => ({ ...f, sure: false })), reason: "", admin: false };
    if (n === "OBS Studio") return { found: [mockFound("OBS 화면 드라이버", { protect: "caution", sure: false, notes: ["장치 드라이버일 수 있어요. 지우면 그 장치가 동작하지 않을 수 있어요."] })], reason: "", admin: false };
    return { found: [mockFound(n)], reason: "", admin: false };
  }
  if (cmd === "programs.list") return { rows: PG.rows.map((r) => ({ ...r })), admin: false, show_hidden: false, more: !PG.asked };
  if (cmd === "programs.info") {
    const r = PG.rows.find((x) => x.key === args.key);
    if (!r) throw "설치 목록에 없는 프로그램이에요. 이미 제거했을 수 있어요.";
    return { ...r, scope_label: r.scope === "user" ? "현재 사용자" : "모든 사용자", msi: r.name.includes("런타임"), command: `"${r.install_dir}\\unins000.exe"`, games: r.game ? [r.install_dir] : [], dir_exists: !r.stale, stale_why: r.stale ? [`설치 폴더가 이미 없어요 (${r.install_dir}).`] : [] };
  }
  if (cmd === "programs.dirs" || cmd === "programs.orphans" || cmd === "programs.traces") {
    const job = `j${mockJob++}`;
    const say = (ms: number, text: string, done = 0, total = 0) => setTimeout(() => PG.stop !== job && send({ event: "job.progress", job, cmd, done, total, text }), ms);
    const end = (ms: number, result: unknown) => setTimeout(() => send(PG.stop === job ? { event: "job.failed", job, cmd, error: { code: "cancelled", message: "중지했어요." } } : { event: "job.done", job, cmd, result }), ms);
    if (cmd === "programs.dirs") {
      PG.asked = true;
      end(700, { filled: 1 });
      return { job };
    }
    for (let i = 1; i <= 10; i++) say(i * 150, `폴더 ${i}`, cmd === "programs.orphans" ? i * 7 : 0, cmd === "programs.orphans" ? 70 : 0);
    if (cmd === "programs.orphans") end(1700, { token: `o${job}`, admin: false, items: MOCK_ORPHANS, total_items: MOCK_ORPHANS.length });
    else {
      const names = (args.names as string[] | undefined) ?? [];
      const alive = names[0] === "Discord" ? ["Discord"] : [];
      const items = names[0] === "없는것" ? [] : mockTraces(names[0], alive.length > 0);
      end(1700, { token: `t${job}`, admin: false, whole: !names.length, alive, skipped: names.length ? ["HKLM\\SOFTWARE\\공용 (다른 프로그램도 씀)"] : ["빼 둔 드라이브(E:)의 것 3개는 건너뛰었어요"], items: items.slice(0, 500), total_items: items.length, ...(items.length > 500 ? { result_id: "r1" } : {}) });
      PG.traces = items;
    }
    return { job };
  }
  if (cmd === "programs.skip") {
    mockSkip = String(args.job);
    return { job: args.job, skipped: true };
  }
  if (args.confirmed !== true) throw "needs_confirm: 사람이 확인한 뒤 confirmed 를 붙여 다시 보내 주세요.";
  const job = `j${mockJob++}`;
  if (cmd === "programs.clean") {
    setTimeout(() => send({ event: "job.progress", job, cmd, done: 1, total: (args.ids as number[]).length, text: "남은 찌꺼기를 보관함으로 옮기는 중" }), 200);
    setTimeout(() => send({ event: "job.done", job, cmd, result: { ok: (args.ids as number[]).length, bytes: 1, done: args.ids, failed: [], failed_count: 0, admin: false } }), 900);
    return { job };
  }
  const many = args.keys as string[] | undefined;
  if (cmd === "programs.forget") {
    PG.rows = PG.rows.filter((r) => !many!.includes(r.key));
    setTimeout(() => send({ event: "job.done", job, cmd, result: { batch: "b1", ok: many!.length, failed: [], failed_count: 0, admin: false } }), 400);
    return { job };
  }
  if (many) {
    // 여러 개: 확인 한 번 → 차례로
    const ps = PG.rows.filter((r) => many.includes(r.key));
    step2(60, "ask", "방주 확인 창에서 골라 주세요");
    setTimeout(() => {
      if (!window.confirm(`(방주 확인 창 흉내) 프로그램 ${ps.length}개를 이 PC에서 제거할까요?`)) {
        send({ event: "job.done", job, cmd, result: { key: "", name: "", declined: true, status: "declined", message: "취소해서 아무것도 지우지 않았어요.", admin: false, token: "", leftovers: [], still: null, programs: [] } });
        return;
      }
      ps.forEach((x, i) => step2(100 + i * 900, "run", `(${i + 1}/${ps.length}) ${x.name} — 제거 프로그램 창에서 진행해 주세요…`, i, ps.length));
      setTimeout(() => {
        PG.rows = PG.rows.filter((r) => !many.slice(1).includes(r.key));
        send({
          event: "job.done", job, cmd,
          result: {
            key: "", name: `${ps[0].name} 외 ${ps.length - 1}개`, declined: false, admin: false, status: "still", message: `${ps.length}개 중 ${ps.length - 1}개를 제거했어요.`, still: null, token: "left9",
            programs: ps.map((x, i) => (i ? { key: x.key, name: x.name, status: "removed", message: "제거했어요.", still: null } : { key: x.key, name: x.name, status: "still", message: "아직 설치 목록에 남아 있어요.", still: { reasons: ["제거 창에서 취소했거나, PC를 다시 시작해야 끝나는 프로그램일 수 있어요."], stale: false, needs_admin: false } })),
            leftovers: [{ id: 0, kind: "dir", path: `C:\\Users\\me\\AppData\\Local\\${ps[1]?.name}`, confidence: "high", confidence_label: "확실", reason: "제거한 프로그램의 설치 폴더가 그대로 남아 있어요", size: 38_000_000, save_hint: false, needs_admin: false, checked: true }],
          },
        });
      }, 100 + ps.length * 900);
    }, 300);
    return { job };
  }
  function step2(ms: number, phase: string, text: string, done = 0, total = 0) {
    setTimeout(() => send({ event: "job.progress", job, cmd, done, total, text, phase }), ms);
  }
  const name = String(args.key).split("\\").pop()!;
  const step = (ms: number, phase: string, text: string) => setTimeout(() => send({ event: "job.progress", job, cmd, done: 0, total: 0, text, phase }), ms);
  const base = { key: args.key, name, declined: false, admin: false, restore: "", token: "left1", still: null as unknown };
  step(100, "ask", "방주 확인 창에서 골라 주세요");
  setTimeout(() => {
    // 진짜로는 방주가 자기 창을 띄운다 (기본 버튼 [취소])
    if (!window.confirm(`(방주 확인 창 흉내) '${name}'을(를) 이 PC에서 제거할까요?`)) {
      send({ event: "job.done", job, cmd, result: { ...base, declined: true, status: "declined", message: "취소해서 아무것도 지우지 않았어요.", leftovers: [], token: "" } });
      return;
    }
    step(50, "run", "제거 프로그램 창에서 진행해 주세요…");
    const t0 = Date.now();
    const wait = () => {
      const skipped = mockSkip === job;
      if (!skipped && Date.now() - t0 < 2500) return void setTimeout(wait, 100);
      step(0, "left", "남은 찌꺼기를 찾는 중…");
      const dir = `C:\\Program Files\\${name}`;
      const leftovers = [
        { id: 0, kind: "dir", path: `C:\\Users\\me\\AppData\\Local\\Programs\\${name}`, confidence: "high", confidence_label: "확실", reason: "제거한 프로그램의 설치 폴더가 그대로 남아 있어요", size: 38_000_000, save_hint: false, needs_admin: false, checked: true },
        { id: 1, kind: "shortcut", path: `C:\\Users\\me\\Desktop\\${name}.lnk`, confidence: "high", confidence_label: "확실", reason: "가리키는 파일이 없어진 바로가기예요", size: 1800, save_hint: false, needs_admin: false, checked: true },
        { id: 2, kind: "dir", path: `C:\\Users\\me\\AppData\\Roaming\\${name}`, confidence: "medium", confidence_label: "가능성 높음", reason: "프로그램 이름과 똑같은 폴더예요 · 세이브로 보이는 파일이 있어요", size: 2_400_000, save_hint: true, needs_admin: false, checked: false },
        { id: 3, kind: "regkey", path: `HKCU\\Software\\${name}`, confidence: "medium", confidence_label: "가능성 높음", reason: "프로그램 이름과 똑같은 레지스트리 키예요", size: 0, save_hint: false, needs_admin: false, checked: false },
        { id: 4, kind: "regkey", path: `HKLM\\SOFTWARE\\${name}`, confidence: "medium", confidence_label: "가능성 높음", reason: "프로그램 이름과 똑같은 레지스트리 키예요", size: 0, save_hint: false, needs_admin: true, checked: false },
        { id: 5, kind: "dir", path: dir, confidence: "low", confidence_label: "애매", reason: "이름 일부가 프로그램 이름과 겹치는 폴더예요", size: 900_000, save_hint: false, needs_admin: true, checked: false },
      ];
      setTimeout(
        () =>
          send({
            event: "job.done", job, cmd,
            result: skipped
              ? { ...base, status: "skipped", message: "기다리지 않고 넘어갔어요. 아직 설치 목록에 남아 있어요.", leftovers: [], token: "", still: { reasons: ["제거 창에서 취소했거나, PC를 다시 시작해야 끝나는 프로그램일 수 있어요."], stale: false, needs_admin: false } }
              : { ...base, status: "removed", message: "제거했어요.", leftovers: name === "Zoom Workplace" ? [] : leftovers },
          }),
        500,
      );
    };
    setTimeout(wait, 100);
  }, 500);
  return { job };
}
let mockSkip = "";

// ---- 0.16.0: 프로그램 지우기 (지어낸 이름) ----
const pg = (name: string, publisher: string, mb: number, date: string, version: string, extra: Partial<ProgramRow> = {}): ProgramRow => ({
  ...(mockFound(name) as unknown as ProgramRow), publisher, size: mb * 1_000_000, install_date: date, version, hidden: false, stale: false, game: false, icon: `C:\\Program Files\\${name}\\app.exe`, how: "", sure: false, ...extra,
});
const PG = {
  asked: false,
  stop: "",
  traces: [] as TraceRow[],
  rows: [
    pg("Google Chrome", "Google LLC", 412, "2026-11-02", "131.0.1"),
    pg("Discord", "지어낸 메신저", 0, "2026-10-21", "1.0.9", { scope: "user", icon: "" }),
    pg("Blender", "Blender 재단", 1820, "2026-03-05", "5.0.1"),
    pg("백신 프로그램 토탈", "지어낸 보안", 2100, "2025-08-11", "27.0", { tags: ["백신"], protect: "caution", notes: ["백신은 회사가 주는 전용 제거 도구로 지우는 게 안전해요. 지운 뒤에는 재시작이 필요해요."] }),
    pg("C++ 공용 런타임 2015-2022 (x64)", "지어낸 회사", 21, "2026-01-02", "14.38.33135", { tags: ["공용 런타임"], protect: "caution", icon: "", notes: ["VC++ 재배포 패키지: 여러 프로그램·게임이 같이 쓰는 구성요소예요. 지우면 다른 프로그램이 실행되지 않을 수 있어요."] }),
    pg("그래픽카드 드라이버 566.1", "지어낸 그래픽", 890, "2026-12-01", "566.1", { tags: ["건드리지 않음"], protect: "block", notes: ["장치 드라이버예요. 지우면 화면·소리·네트워크가 멈출 수 있어서 여기서는 고를 수 없어요."] }),
    pg("옛날에 지운 도구", "없어진 회사", 34, "2023-02-14", "2.1", { stale: true, icon: "" }),
    pg("용사와 마왕의 아주아주 긴 제목의 모험 이야기 완전판 디렉터스 컷", "지어낸 게임사", 14_300, "2026-07-19", "1.2", { game: true, tags: ["Steam", "게임"] }),
    pg("Zoom Workplace", "지어낸 회의", 310, "2026-05-30", "6.2"),
    pg("보안 업데이트 (KB5000001)", "Microsoft", 0, "2026-12-10", "1", { hidden: true, icon: "" }),
    pg("이름 없는 구성요소", "", 0, "", "", { hidden: true, can_remove: false, icon: "", install_dir: "" }),
    ...Array.from({ length: 30 }, (_, i) => pg(`작은 도구 ${i + 1}`, "작은 회사", 5 + i * 3, `2026-0${1 + (i % 9)}-1${i % 9}`, `1.${i}`)),
  ],
};
const orphan = (id: number, name: string, area: string, mb: number, extra: Partial<OrphanRow> = {}): OrphanRow => ({ id, name, path: `C:\\${area.startsWith("AppData") ? "Users\\me\\" : ""}${area}\\${name}`, area, size: mb * 1_000_000, files: 12 + id * 31, mtime: 1_760_000_000 + id * 900_000, has_exe: false, save_hint: "", notes: [], level: "ok", reasons: [], needs_admin: false, ...extra });
const MOCK_ORPHANS: OrphanRow[] = [
  orphan(0, "Old Editor", "AppData\\Roaming", 210),
  orphan(1, "WinterTale", "AppData\\LocalLow", 3, { save_hint: "Unity 게임은 이곳에 세이브를 저장해요 · 세이브로 보이는 파일이 있어요" }),
  orphan(2, "Portable Player", "AppData\\Local", 96, { has_exe: true, notes: ["실행 파일이 있어요. 설치 없이 쓰는 프로그램일 수 있어요", "최근 30일 안에 바뀐 파일이 있어요 (아직 쓰는 중일 수 있어요)"], level: "caution" }),
  orphan(3, "Vanished Suite", "Program Files", 1450, { needs_admin: true }),
  orphan(4, "Empty Thing", "ProgramData", 0, { notes: ["빈 폴더예요"] }),
  orphan(5, "Running Helper", "AppData\\Local\\Programs", 44, { level: "block", reasons: ["지금 켜져 있는 프로그램이 들어 있어요 (helper.exe). 끈 뒤에 다시 해 주세요."] }),
];
function mockTraces(name: string | undefined, alive: boolean): TraceRow[] {
  const t = (id: number, path: string, what: string, label: string, n: string, confidence: TraceRow["confidence"], reason: string, extra: Partial<TraceRow> = {}): TraceRow => ({ id, path, keys: [path], what, what_label: label, name: n, confidence, confidence_label: { high: "확실", medium: "가능성 높음", low: "애매" }[confidence], reason, save: false, needs_admin: false, checked: confidence === "high" && !alive && !extra.needs_admin, ...extra });
  if (name) return [t(0, `HKCU\\Software\\${name}`, "software", "프로그램 설정·설치 정보", name, "high", "이름이 똑같아요"), t(1, `HKCU\\Software\\지어낸 회사\\${name} 도우미`, "software", "프로그램 설정·설치 정보", `${name} 도우미`, "low", "이름 일부만 겹쳐요. 다른 프로그램 것일 수 있어요")];
  return [
    t(0, "HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\OldTool", "uninstall", "설치 목록 (제어판·설정의 앱)", "옛날에 지운 도구", "high", "설치 폴더와 제거 프로그램이 이미 없어요", { needs_admin: true }),
    t(1, "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run → OldTray", "run", "윈도우 시작 때 켜기", "OldTray", "high", "가리키는 파일이 이미 없어요"),
    t(2, "HKCU\\Software\\Winter Studio\\WinterTale", "software", "프로그램 설정·설치 정보", "WinterTale", "medium", "적혀 있는 설치 폴더가 이미 없어요", { save: true }),
    ...Array.from({ length: 700 }, (_, i) => t(3 + i, `HKCU\\Software\\작은 회사\\작은 도구 ${i}`, "software", "프로그램 설정·설치 정보", `작은 도구 ${i}`, "medium" as const, "적혀 있는 설치 폴더가 이미 없어요")),
  ];
}

function mockHealth() {
  const j = (n: number) => n + Math.random() * 3;
  return {
    memory: { total: 32 * GB, used: 27.9 * GB, available: 4.1 * GB, cache: 3 * GB, used_pct: 87.2, commit: 40 * GB, commit_limit: 56 * GB, commit_pct: 71.4 },
    cpu_pct: j(17), disk: { drive: "C:\\", free: 8.6 * GB, total: 930 * GB },
    gpus: [{ name: "지어낸 그래픽카드 4070", temp: 61, mem_used: 5.2 * GB, mem_total: 12 * GB, load: Math.round(j(30)) }],
    cpu_temp: { name: "지어낸 CPU", temp: j(54), source: "Core Temp" },
    alerts: [
      { key: "ram", level: "warn", title: "메모리가 많이 찼어요 (87%)", text: "남은 메모리 4.1GB / 32.0GB. 이대로면 느려지거나 버벅일 수 있어요. 가장 많이 쓰는 것: Chrome 6.2GB, ComfyUI 5.8GB.", action: "tasks" },
      { key: "disk", level: "warn", title: "C: 드라이브 남은 용량이 적어요 (8.6GB)", text: "윈도우 업데이트가 실패하거나, 페이지 파일이 못 늘어나서 프로그램이 튕길 수 있어요.", action: "usage" },
    ],
    top: [
      { name: "Chrome", mem: 6.2 * GB, cpu: j(4), count: 41, hung: false, exe: "chrome.exe" },
      { name: "ComfyUI", mem: 5.8 * GB, cpu: j(8), count: 2, hung: false, exe: "python.exe" },
      { name: "이름이 아주아주 긴 프로그램이라 줄여야 하는 것", mem: 1.9 * GB, cpu: 0, count: 1, hung: true, exe: "long.exe" },
      { name: "카카오톡", mem: 0.6 * GB, cpu: 0.2, count: 3, hung: false, exe: "KakaoTalk.exe" },
      { name: "탐색기", mem: 0.3 * GB, cpu: 0.4, count: 1, hung: false, exe: "explorer.exe" },
    ],
    psutil: true,
  };
}

// ---------- 가짜 방주 [작업 관리] ----------
const MB = 1024 * 1024;
const TK: TaskRow[] = (
  [
    ["Google Chrome", "chrome.exe", "웹 브라우저예요. 탭·확장 프로그램마다 따로 떠서 여러 개가 정상이에요.", "app", 6200, 41, 2, "on"],
    ["Python", "python.exe", "파이썬 프로그램이에요. 어떤 스크립트인지는 명령줄을 보세요.", "app", 5800, 2, 0, ""],
    ["저장 안 한 메모장", "Notepad.exe", "Microsoft Corporation의 프로그램이에요.", "app", 90, 1, 1, ""],
    ["카카오톡", "KakaoTalk.exe", "메신저예요.", "app", 620, 3, 0, "on"],
    ["Discord", "Discord.exe", "음성·채팅 프로그램이에요.", "app", 540, 6, 1, "off"],
    ["이름이 아주아주 긴 프로그램이라서 줄여야 하는 업데이트 도우미 서비스", "long-updater-service.exe", "어떤 회사의 프로그램이에요.", "app", 210, 1, 0, "on"],
    ["모아 런처", "Moa Launcher.exe", "설치한 프로그램이에요.", "app", 120, 1, 1, "on"],
    ["Edge WebView2", "msedgewebview2.exe", "다른 프로그램 안의 웹 화면을 그려요(위젯·Teams·각종 런처). 그 프로그램을 닫으면 같이 꺼져요.", "app", 480, 12, 0, ""],
    ["파일 탐색기 · 작업 표시줄", "explorer.exe", "바탕화면·작업 표시줄·탐색기 창이에요. 끝내면 작업 표시줄이 잠깐 사라졌다 돌아와요.", "windows", 310, 1, 3, ""],
    ["서비스 호스트", "svchost.exe", "윈도우 서비스 여러 개를 나눠서 실행해요. 수십 개 떠 있는 게 정상이에요.", "core", 1400, 88, 0, ""],
    ["방주", "pythonw.exe", "방주와 트레이 알림이에요.", "self", 260, 2, 0, ""],
    ["수상한것", "wierd32.exe", "권한이 없어서 자세한 정보를 못 읽었어요(보통 윈도우 서비스나 관리자 권한 프로그램).", "unknown", 44, 1, 0, ""],
  ] as [string, string, string, TaskSafety, number, number, number, TaskRow["startup"]][]
).map(([name, exe, desc, safety, mem, count, windows, startup]) => ({
  key: exe.toLowerCase(), name, exe, path: safety === "unknown" ? "" : `C:\\Program Files\\${name}\\${exe}`, desc, safety, mem: mem * MB, cpu: 0, count, windows, hung: exe === "Discord.exe", unneeded: exe === "KakaoTalk.exe", startup,
  lock: safety === "core" ? "윈도우가 돌아가는 데 꼭 필요해요. 끝내면 화면이 멈추거나 PC가 다시 시작될 수 있어서 끝내기를 막아 뒀어요." : safety === "self" ? "방주예요. 끄려면 방주 창을 닫고 트레이 아이콘을 꺼 주세요." : exe.startsWith("Moa") ? "지금 쓰고 있는 모아예요. 끄려면 트레이 아이콘 우클릭 → 종료를 눌러 주세요." : exe.startsWith("msedgeweb") ? "모아 화면도 이것으로 그려요. 여기서 끝내면 모아도 꺼져서 막아 뒀어요. 꼭 끝내야 하면 방주 창 [작업 관리]에서 해 주세요." : "",
}));
const TK_SAFETY: TaskList["safety"] = {
  core: ["윈도우 핵심", "윈도우가 돌아가는 데 꼭 필요해요."], windows: ["윈도우 기능", "윈도우에 딸린 기능이에요. 끝내도 대부분 윈도우가 다시 켜지만, 그동안 그 기능이 잠깐 안 될 수 있어요."],
  app: ["설치한 프로그램", "직접 설치했거나 다른 프로그램이 깐 것이에요. 끝내도 되지만, 저장하지 않은 작업은 사라질 수 있어요."], self: ["방주", "방주예요. 끄려면 방주 창을 닫고 트레이 아이콘을 꺼 주세요."], unknown: ["모름", "권한이 없어서 어디에 있는 프로그램인지 못 봤어요."],
};
const TK_BOOT: StartupRow[] = [
  { id: "user_run|KakaoTalk", name: "KakaoTalk", desc: "카카오톡 — 메신저예요.", path: "C:\\Program Files\\Kakao\\KakaoTalk.exe", command: '"C:\\…\\KakaoTalk.exe" -bystartup', where: "레지스트리 (나만)", on: true, running: true, again: true, lock: "" },
  { id: "user_run|Discord", name: "Discord", desc: "음성·채팅 프로그램이에요.", path: "C:\\Users\\나\\AppData\\Local\\Discord\\Update.exe", command: "Update.exe --processStart Discord.exe", where: "레지스트리 (나만)", on: false, running: true, again: false, lock: "" },
  { id: "user_run|Steam", name: "Steam", desc: "게임 런처예요.", path: "E:\\Steam\\steam.exe", command: '"E:\\Steam\\steam.exe" -silent', where: "레지스트리 (나만)", on: true, running: false, again: false, lock: "" },
  { id: "machine_run|RtkAudUService", name: "RtkAudUService", desc: "Realtek 소리 — Realtek 소리 장치 도우미예요.", path: "C:\\Windows\\System32\\RtkAudUService64.exe", command: "RtkAudUService64.exe -background", where: "레지스트리 (모든 사용자)", on: true, running: true, again: false, lock: "admin" },
  { id: "store|A.WhatsApp_x\\T", name: "WhatsApp", desc: "Microsoft Store 앱의 '시작할 때 켜기' 작업이에요.", path: "", command: "", where: "스토어 앱 (나만)", on: true, running: false, again: false, lock: "" },
];
TK.forEach((r) => (r.kind = r.windows > 0 && r.exe !== "explorer.exe" ? "app" : r.safety === "core" || r.safety === "windows" ? "windows" : "back"));
const tk = { off: new Set<string>(), jobs: 0 };
async function mockTasks(cmd: string, args: Record<string, unknown>): Promise<unknown> {
  const send = (e: BangjuEvent) => bangjuEventListeners.forEach((l) => l(e));
  await new Promise((r) => setTimeout(r, 60));
  if (cmd === "tasks.list") {
    const rows = TK.filter((r) => !tk.off.has(r.key)).map((r) => ({ ...r, cpu: r.count > 1 ? Math.random() * 9 : 0, mem: r.mem * (0.9 + Math.random() * 0.2) }));
    return { memory: { total: 32 * GB, used: 27.9 * GB, used_pct: 87.2, cpu_pct: 17 + Math.random() * 3 }, rows: rows.sort((a, b) => b.mem - a.mem), safety: TK_SAFETY } satisfies TaskList;
  }
  if (cmd === "tasks.info") {
    const r = TK.find((x) => x.key === args.key);
    if (!r || tk.off.has(r.key)) throw "이미 꺼진 프로그램이에요.";
    return { key: r.key, name: r.name, company: r.safety === "unknown" ? "" : "지어낸 회사", file_desc: r.name, path: r.path, count: r.count, safety_text: TK_SAFETY[r.safety][1], procs: Array.from({ length: Math.min(r.count, 12) }, (_, i) => ({ pid: 4100 + i * 36, title: i < r.windows ? `${r.name} — 창 ${i + 1}` : "", name: r.exe, mem: r.mem / r.count, cpu: 0.2, hung: false, cmd: r.exe === "python.exe" ? "python.exe D:\\ComfyUI\\main.py --port 8188" : `${r.path} --type=renderer` })) } satisfies TaskInfo;
  }
  if (cmd === "tasks.mark") {
    for (const r of TK) if ((args.exes as string[]).includes(r.exe)) r.unneeded = !!args.on;
    return { unneeded: TK.filter((r) => r.unneeded).length };
  }
  if (cmd === "tasks.startup") return { admin: false, rows: TK_BOOT.map((r) => ({ ...r })) };
  if (args.confirmed !== true) throw "needs_confirm: 사람이 확인한 뒤 confirmed 를 붙여 다시 보내 주세요.";
  if (cmd === "tasks.startup_set") {
    const failed: { id: string; name: string; why: string }[] = [];
    let changed = 0;
    for (const r of TK_BOOT.filter((x) => (args.items as string[]).includes(x.id))) {
      if (r.id.includes("Steam") && !args.on) failed.push({ id: r.id, name: r.name, why: "써 넣었는데 다시 읽어 보니 그대로예요(그 프로그램이 바로 되돌렸을 수 있어요)." });
      else {
        Object.assign(r, { on: !!args.on, again: false });
        changed++;
      }
    }
    return { changed, failed };
  }
  const job = `t${++tk.jobs}`;
  const kill = cmd === "tasks.kill";
  const go = TK.filter((r) => (args.items as string[]).includes(r.key) && !r.lock);
  const left = kill ? [] : go.filter((r) => r.exe === "Notepad.exe");
  const denied = go.filter((r) => r.safety === "unknown");
  const again = go.filter((r) => r.exe.startsWith("long-"));
  setTimeout(() => send({ event: "job.progress", job, cmd, done: 0, total: 0, text: kill ? "강제로 끝내는 중…" : "'닫기'를 보냈어요. 꺼지는지 기다리는 중…" }), 80);
  setTimeout(() => {
    const closed = go.filter((r) => ![...left, ...denied, ...again].includes(r));
    closed.forEach((r) => tk.off.add(r.key));
    send({
      event: "job.done", job, cmd,
      result: {
        closed: closed.map((r) => r.name), failed: denied.map((r) => ({ key: r.key, name: r.name, why: "권한이 없어요 (관리자 권한으로 도는 프로그램)" })), again: again.map((r) => r.name),
        again_text: again.length ? "닫아도 스스로 다시 켜져요(서비스나 다른 프로그램이 다시 켬). 그 프로그램 설정에서 '백그라운드 실행'·'윈도우 시작 때 켜기'를 끄거나, [시작할 때 켜지는 프로그램]에서 꺼 보세요." : "",
        left: left.map((r) => ({ key: r.key, name: r.name })), blocked: [], admin: denied.length > 0,
      } satisfies TaskEnd,
    });
  }, 900);
  return { job };
}

// ---------- 가짜 방주 [용량 보기] ----------
type MockNode = { id: number; name: string; path: string; parent: MockNode | null; dirs: MockNode[]; files: UsageFileRow[]; engine: string };
let mockUsageJob: BangjuEvent | null = null;
let mockUsageJobNo = 0;
const mockUsageAt: Record<string, number> = { "C:\\": Date.now() - 3 * 86400_000, "D:\\받은 파일": Date.now() - 86400_000 };
let mockUsageFolders = ["D:\\받은 파일", "D:\\아주 긴 폴더 이름이 들어 있는 곳\\프로젝트 보관함\\2026년 하반기\\영상 편집 원본"];
const mockHeld: Record<string, { count: number; size: number }> = {};
const mockTrees: Record<string, { root: MockNode; all: MockNode[] }> = {};

function mockTree(root: string) {
  if (mockTrees[root]) return mockTrees[root];
  const all: MockNode[] = [];
  const add = (parent: MockNode | null, name: string, engine = ""): MockNode => {
    const path = parent ? (parent.path.endsWith("\\") ? parent.path : parent.path + "\\") + name : root;
    const n: MockNode = { id: all.length + 1, name, path, parent, dirs: [], files: [], engine };
    all.push(n);
    parent?.dirs.push(n);
    return n;
  };
  const file = (n: MockNode, name: string, gb: number, kind: UsageKind, days = 30) =>
    n.files.push({ type: "file", name, path: n.path.replace(/\\$/, "") + "\\" + name, size: Math.round(gb * GB), kind, mtime: new Date(Date.now() - days * 86400_000).toISOString().slice(0, 19) });
  const r = add(null, root.endsWith("\\") ? root : root.split("\\").pop()!);
  const video = add(r, "영상");
  const trip = add(video, "여름 여행 2026");
  for (let i = 1; i <= 14; i++) file(trip, `바다 ${String(i).padStart(2, "0")}.mp4`, 4.8 - i * 0.27, "video", 120 + i);
  file(trip, "표지.jpg", 0.004, "image", 118);
  file(video, "발표 녹화.mkv", 6.2, "video", 12);
  const games = add(r, "게임");
  const farm = add(games, "Farm Example", "쯔구르 MV");
  file(farm, "Game.exe", 0.1, "game", 200);
  file(farm, "data.rpgarchive", 7.4, "game", 200);
  const big = add(games, "Space Example", "유니티");
  file(big, "space.assets", 21.5, "game", 40);
  const win = add(r, "Windows");
  file(win, "system.dll", 18.2, "program", 9);
  file(win, "사용 기록.dat", 3.1, "other", 1);
  const down = add(r, "다운로드");
  for (let i = 1; i <= 340; i++) file(down, `받은 파일 ${i}.${i % 3 ? "zip" : "exe"}`, 2.2 / i, i % 3 ? "archive" : "program", i);
  file(down, "아주아주 긴 이름을 가진 파일이라서 한 줄에 다 들어가지 않는 압축 묶음 최종 진짜 최종본 (2).7z", 3.3, "archive", 3);
  const photo = add(r, "사진");
  for (let i = 1; i <= 40; i++) file(photo, `IMG_${2000 + i}.heic`, 0.05, "image", i * 3);
  const music = add(r, "음악");
  for (let i = 1; i <= 25; i++) file(music, `노래 ${i}.flac`, 0.04, "audio", 300);
  const doc = add(r, "문서");
  file(doc, "보고서.pdf", 0.3, "document", 2);
  add(r, "빈 폴더");
  file(r, "메모.txt", 0.00001, "document", 0);
  return (mockTrees[root] = { root: r, all });
}

function mockSum(n: MockNode): { size: number; files: number; dirs: number; mtime: string; kinds: Map<UsageKind, [number, number]> } {
  const out = { size: 0, files: 0, dirs: 0, mtime: "", kinds: new Map<UsageKind, [number, number]>() };
  const put = (k: UsageKind, b: number, c: number) => {
    const v = out.kinds.get(k) ?? [0, 0];
    out.kinds.set(k, [v[0] + b, v[1] + c]);
  };
  for (const f of n.files) {
    out.size += f.size;
    out.files++;
    if ((f.mtime ?? "") > out.mtime) out.mtime = f.mtime!;
    put(f.kind, f.size, 1);
  }
  for (const d of n.dirs) {
    const s = mockSum(d);
    out.size += s.size;
    out.files += s.files;
    out.dirs += s.dirs + 1;
    if (s.mtime > out.mtime) out.mtime = s.mtime;
    s.kinds.forEach((v, k) => put(k, v[0], v[1]));
  }
  return out;
}

function mockDirRow(n: MockNode): UsageDirRow {
  const s = mockSum(n);
  return {
    type: "dir", id: n.id, name: n.name, path: n.path, size: s.size, files: s.files, dirs: s.dirs, mtime: s.mtime || null, engine: n.engine,
    error: n.name === "Windows" ? "읽을 수 없음 (권한이 없어요)" : "",
    kinds: [...s.kinds].map(([k, v]) => [k, v[0], v[1]] as [UsageKind, number, number]).sort((a, b) => b[1] - a[1]),
  };
}

// ---- 0.11.0: 파일 찾기. 미리보기 콘솔에서 moaEverything = "off" | "none" | "manual" 로 꺼짐·없음·저절로 안 켜기를 본다 ----
let mockEvOn = true;
const mockFindGone = new Set<string>();
function mockAllRows(): FindRow[] {
  const out: FindRow[] = [];
  for (const r of ["C:\\", "D:\\"])
    for (const n of mockTree(r).all) {
      const folder = n.parent?.path ?? "";
      if (n.parent) out.push({ type: "dir", name: n.name, path: n.path, folder, size: null, mtime: mockSum(n).mtime || null, kind: "" });
      for (const f of n.files) out.push({ type: "file", name: f.name, path: f.path, folder: n.path, size: f.size, mtime: f.mtime, kind: f.kind });
    }
  return out.filter((r) => ![...mockFindGone].some((g) => r.path === g || r.path.startsWith(g + "\\")));
}
async function mockSearch(cmd: string, args: Record<string, unknown>): Promise<unknown> {
  const send = (ev: BangjuEvent) => bangjuEventListeners.forEach((cb) => cb(ev));
  const mode = String((globalThis as Record<string, unknown>).moaEverything ?? "");
  if (mode && mode !== "started") mockEvOn = false;
  const installed = mode !== "none";
  const status = (): FindStatus => ({ supported: true, installed, running: mockEvOn, ready: mockEvOn, version: "1.4.1.1026", total: mockEvOn ? 1_284_310 : null, ours: mode === "started", auto: mode !== "manual", deep: true, warn: "", warn_text: "" });
  await new Promise((r) => setTimeout(r, 70));
  if (cmd === "search.status") return status();
  if (cmd === "search.start") {
    if (!installed) throw "Everything을 찾지 못했어요. voidtools.com에서 설치하면 드라이브 전체에서 바로 찾을 수 있어요.";
    await new Promise((r) => setTimeout(r, 900));
    (globalThis as Record<string, unknown>).moaEverything = "started";
    mockEvOn = true;
    return status();
  }
  if (cmd === "search.find" || cmd === "search.walk") {
    const folder = String(args.folder ?? "").replace(/\\$/, "");
    const text = String(args.text ?? "").toLowerCase();
    const kinds: Record<string, string> = { video: "video", pic: "image", audio: "audio", doc: "document", zip: "archive", exe: "program" };
    const kind = String(args.kind ?? "");
    const words = text.split(/\s+/).filter((w) => w && !w.includes(":"));
    const big = text.includes("size:>1gb");
    const list = !!folder && !text;
    if (!list && !mockEvOn && cmd === "search.find")
      return { engine: "off", total: 0, offset: 0, seconds: 0, rows: [], indexed: true, installed, auto: mode !== "manual" } satisfies FindResult;
    let rows = mockAllRows().filter((r) => {
      const inside = !folder || r.folder.replace(/\\$/, "") === folder || (!list && args.deep !== false && r.folder.startsWith(folder + "\\"));
      const k = !kind || (kind === "folder" ? r.type === "dir" : kind === "file" ? r.type === "file" : r.kind === kinds[kind]);
      const name = (args.path ? r.path : r.name).toLowerCase();
      return inside && k && (!big || (r.size ?? 0) > 1e9) && words.every((w) => name.includes(w.replace(/^\*\.?/, ".").replace(/\*/g, "")));
    });
    const sort = String(args.sort ?? "name");
    const val = (r: FindRow) => (sort === "size" ? (r.size ?? 0) : sort === "mtime" ? (r.mtime ?? "") : sort === "path" ? r.path : r.name);
    rows.sort((a, b) => (val(a) < val(b) ? -1 : val(a) > val(b) ? 1 : 0));
    if (args.desc) rows.reverse();
    if (list) rows = [...rows.filter((r) => r.type === "dir"), ...rows.filter((r) => r.type === "file")];
    const off = Number(args.offset ?? 0);
    if (cmd === "search.walk") {
      const job = `w${++mockUsageJobNo}`;
      let i = 0;
      const step = () => {
        if (cancelled.has(job)) return send({ event: "job.failed", job, cmd, error: { code: "cancelled", message: "중지했어요." } });
        if (i++ < 6) {
          send({ event: "job.progress", job, cmd, done: 0, total: 0, text: `폴더 ${(i * 310).toLocaleString()}개를 확인했고 ${i}개 찾았어요…` });
          return void setTimeout(step, 250);
        }
        send({ event: "job.done", job, cmd, result: { engine: "walk", total: rows.length, offset: 0, seconds: 1.6, rows: rows.slice(0, 1000), indexed: true } satisfies FindResult });
      };
      setTimeout(step, 60);
      return { job };
    }
    return { engine: list ? "folder" : "everything", total: rows.length, offset: off, seconds: 0.02, rows: rows.slice(off, off + Number(args.limit ?? 200)), indexed: true } satisfies FindResult;
  }
  const want = args.items as string[];
  const items = mockAllRows()
    .filter((r) => want.includes(r.path))
    .map((r): UsageHoldItem => {
      const base = { path: r.path, name: r.name, type: r.type, size: r.size ?? 12.5 * GB, files: r.type === "dir" ? 310 : 1, partial: r.name === "게임" };
      if (r.path.includes("\\Windows")) return { ...base, level: "block", reasons: ["윈도우 시스템 폴더예요."] };
      if (r.path.includes("\\게임\\")) return { ...base, level: "danger", reasons: ["게임 'Farm Example' 폴더 안에 있어요. 옮기면 게임이 안 켜질 수 있어요."] };
      if (r.kind === "program") return { ...base, level: "caution", reasons: ["프로그램 파일이에요. 설치 파일이 아니라 쓰는 프로그램의 것이면 그 프로그램이 안 켜질 수 있어요."] };
      return { ...base, level: "ok", reasons: [] };
    });
  if (args.place === "gallery") {
    items.push(...(args.items as string[]).map((path): UsageHoldItem => ({ path, name: path.split("\\").pop()!, type: "file", size: photos?.find((p) => p.path === path)?.size ?? 0, files: 1, level: "ok", reasons: [] }) as unknown as UsageHoldItem));
    if (cmd === "search.hold") photos = photos!.filter((p) => !(args.items as string[]).includes(p.path));
  }
  if (args.place === "folders") items.push(...want.map((path): UsageHoldItem => ({ path, name: path.split("\\").pop()!, type: "dir", size: 700e6, files: 4, partial: false, level: path.includes("게임") ? "caution" : "ok", reasons: path.includes("게임") ? ["게임 폴더예요. [게임 관리]에서 지우면 세이브를 먼저 백업해 줘요."] : [] })));
  if (cmd === "search.hold_check") return { items, missing: [], quarantine: ["C:\\_정리대기"], retention_days: 30 } satisfies UsageHoldCheck;
  if (cmd === "search.hold") {
    const go = items.filter((x) => x.level !== "block" && (args.danger || x.level !== "danger"));
    const job = `h${++mockUsageJobNo}`;
    setTimeout(() => {
      go.forEach((x) => mockFindGone.add(x.path));
      send({ event: "job.done", job, cmd, result: { batch: "m2", ok: go.length, bytes: go.reduce((a, x) => a + x.size, 0), moved: go.map((x) => x.path), failed: [], skipped: [], stopped: false } satisfies UsageHoldResult });
    }, 200);
    return { job };
  }
  throw `가짜 방주에는 '${cmd}' 주문이 없어요.`;
}

async function mockUsage(cmd: string, args: Record<string, unknown>): Promise<unknown> {
  await new Promise((r) => setTimeout(r, 60));
  const send = (ev: BangjuEvent) => bangjuEventListeners.forEach((cb) => cb(ev));
  const root = String(args.path ?? "");
  const saved = (p: string): UsageSaved | null => {
    if (!mockUsageAt[p]) return null;
    const s = mockSum(mockTree(p).root);
    return { scanned_at: new Date(mockUsageAt[p]).toISOString().slice(0, 19), seconds: 4.2, engine: p.startsWith("C") ? "everything" : "disk", size: s.size, files: s.files, dirs: s.dirs };
  };
  if (cmd === "usage.places")
    return {
      drives: [
        { path: "C:\\", label: "Windows", total: 931 * GB, used: 812 * GB, free: 119 * GB, saved: saved("C:\\") },
        { path: "D:\\", label: "자료", total: 3726 * GB, used: 1400 * GB, free: 2326 * GB, saved: saved("D:\\") },
      ],
      folders: mockUsageFolders.map((p) => ({ path: p, saved: saved(p) })),
      last: "C:\\",
    } satisfies UsagePlaces;
  if (cmd === "usage.forget") {
    mockUsageFolders = mockUsageFolders.filter((p) => p !== root);
    delete mockUsageAt[root];
    send({ event: "changed", what: "usage" });
    return { path: root };
  }
  if (cmd === "usage.scan") {
    if (mockUsageJob) throw "이미 '용량 계산'을 하는 중이에요. 끝나거나 중지한 뒤에 다시 해 주세요.";
    const job = `u${++mockUsageJobNo}`;
    if (!/^[CD]:\\$/.test(root)) mockUsageFolders = [root, ...mockUsageFolders.filter((p) => p !== root)];
    let pct = 0;
    const tick = () => {
      if (cancelled.has(job)) {
        mockUsageJob = null;
        return send({ event: "job.failed", job, cmd, error: { code: "cancelled", message: "중지했어요." } });
      }
      if (pct >= 100) {
        mockUsageJob = null;
        mockUsageAt[root] = Date.now();
        return send({ event: "job.done", job, cmd, result: { path: root, seconds: 2, engine: "disk", errors: 0 } });
      }
      mockUsageJob = { event: "job.progress", job, cmd, about: root, phase: "scan", done: pct * 10, total: pct ? 1000 : 0, text: pct ? `약 ${pct}% · 폴더 ${(pct * 310).toLocaleString()}개 · 파일 ${(pct * 2741).toLocaleString()}개 · ${pct}.0 GB 셌어요 · 곧 끝나요` : "용량 계산을 시작해요…" };
      send(mockUsageJob);
      pct += 10;
      setTimeout(tick, Number((globalThis as Record<string, unknown>).moaScanMs ?? 200));
    };
    setTimeout(tick, 30);
    return { job };
  }
  if (!mockUsageAt[root]) throw "아직 계산하지 않았어요. [용량 계산]을 눌러 주세요.";
  const stamp = String(mockUsageAt[root]);
  if (args.stamp && args.stamp !== stamp) throw "그 사이 다시 계산했어요. 새 결과로 다시 보여 드릴게요.";
  const t = mockTree(root);
  const at = args.dir ? t.all[Number(args.dir) - 1] : (t.all.find((n) => n.path === args.at) ?? t.root);
  if (cmd === "usage.big") {
    await new Promise((r) => setTimeout(r, 250));
    const files: UsageFileRow[] = [];
    const walk = (n: MockNode) => {
      for (const f of n.files) files.push({ ...f, dir: n.id, folder: n === at ? "" : n.path.slice(at.path.replace(/\\$/, "").length + 1) });
      n.dirs.forEach(walk);
    };
    walk(at);
    return { files: files.sort((a, b) => b.size - a.size).slice(0, Number(args.limit ?? 10)) };
  }
  if (cmd === "usage.hold_check" || cmd === "usage.hold") {
    // 가짜 판단: 윈도우 폴더·맨 위는 못 옮김, 게임은 주의, .dat 는 위험
    const want = args.items as string[];
    const found: (MockNode | UsageFileRow)[] = [];
    for (const n of t.all) {
      if (want.includes(n.path)) found.push(n);
      for (const f of n.files) if (want.includes(f.path)) found.push(f);
    }
    const judge = (x: MockNode | UsageFileRow): UsageHoldItem => {
      const isDir = "dirs" in x;
      const row = isDir ? mockDirRow(x) : null;
      const base = { path: x.path, name: x.name, type: (isDir ? "dir" : "file") as "dir" | "file", size: row ? row.size : (x as UsageFileRow).size, files: row ? row.files : 1 };
      if (isDir && x.name === "Windows") return { ...base, level: "block", reasons: ["윈도우 시스템 폴더예요."] };
      if (x.path.includes("\\Windows\\")) return { ...base, level: "block", reasons: ["윈도우 시스템 폴더예요."] };
      if (isDir && x.engine) return { ...base, level: "caution", reasons: ["게임 폴더예요. [게임 관리]에서 지우면 세이브를 먼저 백업해 줘요."] };
      if (isDir && x.dirs.some((d) => d.engine)) return { ...base, level: "caution", reasons: ["안에 게임 폴더가 2개 있어요."] };
      if (x.path.includes("\\게임\\")) return { ...base, level: "danger", reasons: ["게임 'Farm Example' 폴더 안에 있어요. 옮기면 게임이 안 켜질 수 있어요."] };
      if (x.name === "문서") return { ...base, level: "caution", reasons: ["최근 7일 안에 바뀐 파일이 있어요."] };
      return { ...base, level: "ok", reasons: [] };
    };
    const items = found.map(judge);
    if (cmd === "usage.hold_check") {
      await new Promise((r) => setTimeout(r, 200));
      return { items, missing: [], quarantine: [root.slice(0, 3) + "_정리대기"], retention_days: 30 } satisfies UsageHoldCheck;
    }
    const go = items.filter((x) => x.level !== "block" && (args.danger || x.level !== "danger"));
    const job = `h${++mockUsageJobNo}`;
    let i = 0;
    const step = () => {
      if (i < go.length) {
        i++;
        send({ event: "job.progress", job, cmd, done: i, total: go.length, text: `보관함으로 옮기는 중… ${i} / ${go.length}` });
        return void setTimeout(step, 120);
      }
      const gone = new Set(go.map((x) => x.path));
      for (const n of t.all) {
        n.files = n.files.filter((f) => !gone.has(f.path));
        n.dirs = n.dirs.filter((d) => !gone.has(d.path));
      }
      const bytes = go.reduce((a, x) => a + x.size, 0);
      const h = (mockHeld[root] ??= { count: 0, size: 0 });
      h.count += go.length;
      h.size += bytes;
      send({ event: "changed", what: "usage" });
      send({ event: "job.done", job, cmd, result: { batch: "m1", ok: go.length, bytes, moved: [...gone], failed: [], skipped: items.filter((x) => !go.includes(x)).map((x) => ({ path: x.path, why: x.reasons.join(" ") })), stopped: false } satisfies UsageHoldResult });
    };
    setTimeout(step, 80);
    return { job };
  }
  const trail: MockNode[] = [];
  for (let n: MockNode | null = at; n; n = n.parent) trail.unshift(n);
  const rows = [...at.dirs.map(mockDirRow), ...at.files].sort((a, b) => b.size - a.size);
  const cut = rows.slice(300);
  const s = saved(root)!;
  return {
    root, stamp, scanned_at: s.scanned_at, seconds: s.seconds, engine: s.engine, errors: 214, cloud_files: 38, cloud_bytes: 1.4 * GB,
    drive: root === "C:\\" ? { total: 931 * GB, used: 812 * GB } : null,
    dir: { ...mockDirRow(at), place: at.name === "Windows" ? { title: "윈도우 폴더", desc: "윈도우가 쓰는 파일이에요. 직접 지우면 윈도우가 켜지지 않을 수 있어요." } : null },
    trail: trail.map((n) => ({ id: n.id, name: n.name, path: n.path })),
    rows: rows.slice(0, 300),
    hidden: { count: cut.length, size: cut.reduce((a, r) => a + r.size, 0) },
    held: mockHeld[root] ?? { count: 0, size: 0 },
  } satisfies UsageDir;
}

// ---------------------------------------------------------------- 0.17.0 갤러리 · 음악 (지어낸 사진과 소리)
const mediaTell = new Set<(p: MediaProgress) => void>();
const foundTell = new Set<(f: MediaFound<never>) => void>();
const FOLDERS_OF = { photos: "galleryFolders", music: "musicFolders", videos: "videoFolders" } as const;

// ---------------------------------------------------------------- 0.18.0 영상
// 진짜 영상으로 보려면: cd tools/logic-tests && cargo run --release --example video_server -- /tmp/vt/영상
// 그리고 http://localhost:1420/?vs 를 연다. 없으면 목록만 지어내고 재생은 되지 않는다.
async function ask<T>(what: string, args: Record<string, unknown>): Promise<T> {
  if (!VIDEO_SERVER) throw "미리보기에서는 재생하지 않아요.";
  const r = await fetch(`${VIDEO_SERVER}/${what}?` + new URLSearchParams(Object.entries(args).map(([k, v]) => [k, String(v)])));
  const v = await r.json();
  if (!r.ok) throw String(v);
  return v as T;
}
let videos: Video[] | null = null;
async function mockVideos(): Promise<Video[]> {
  if (VIDEO_SERVER) return ask("list", {});
  if (videos) return videos;
  videos = [];
  const add = (dir: string, name: string, secs: number, k: number) => videos!.push({ path: `D:\\영상\\${dir}\\${name}`, size: secs * 700_000 + k, mtime: 1.75e12 + k * 9e8, secs, codec: name.endsWith(".mp4") ? "h264" : k % 3 ? "hevc" : k % 2 ? "av1" : "h264", cloud: k === 7 });
  for (let i = 1; i <= 16; i++) add("드라마\\지어낸 드라마", `지어낸 드라마 E${String(i).padStart(2, "0")}.mp4`, 3500 + i * 11, i);
  for (let i = 1; i <= 25; i++) add("애니\\Made Up Show 아주 긴 이름의 폴더 시즌 2 블루레이", `[Team] Made Up Show - ${String(i).padStart(2, "0")} [1080p][A1B2C3D${i % 10}].mkv`, 1420, 40 + i);
  for (let i = 0; i < 40; i++) add(`영화\\지어낸 영화 ${i + 1} (20${10 + (i % 15)})`, `지어낸 영화 ${i + 1}.mkv`, 6000 + i * 60, 100 + i);
  return videos;
}
const hash = (s: string) => [...s].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7);
let photos: Photo[] | null = null;
function mockPhotos(read: boolean): Photo[] {
  if (!photos) {
    photos = [];
    for (let i = 0; i < 1500; i++) {
      const d = new Date(2026, 11, 20 - Math.floor(i * 0.9), 9 + (i % 10), (i * 7) % 60);
      const video = i % 37 === 5;
      const ext = video ? "mp4" : i % 23 === 3 ? "heic" : i % 9 === 1 ? "png" : "jpg";
      photos.push({
        path: `${i % 4 === 3 ? "E:\\카메라\\DCIM" : i % 5 ? "D:\\사진\\휴대폰" : "D:\\사진\\여행\\아주 긴 이름의 폴더 제주도 여름 여행 모음"}\\${ext === "png" ? "화면 캡처" : "IMG"}_${String(9999 - i)}.${ext}`,
        size: 900_000 + ((i * 7919) % 6_000_000) + (video ? 90_000_000 : 0),
        mtime: d.getTime(),
        video,
        cloud: i === 6,
        taken: `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}T${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}:00`,
      });
    }
    photos.push({ path: "D:\\사진\\깨진 사진.jpg", size: 1200, mtime: new Date(2026, 11, 21).getTime(), video: false, cloud: false });
  }
  return read ? photos : photos.map((p) => ({ ...p, taken: undefined }));
}
function mockSongs(read: boolean): Song[] {
  const out: Song[] = [];
  const albums: [string, string, string][] = [["첫 번째 밤", "지어낸 밴드", "밴드"], ["베스트", "은하수", ""], ["Summer Letters", "Paper Boats", "Paper Boats"], ["아주 긴 이름의 앨범 그 여름날 우리가 함께 들었던 노래들 모음집", "여러 사람", "모음"], ["", "이름 없는 가수", ""]];
  albums.forEach(([album, artist, aa], a) => {
    for (let i = 1; i <= (a === 0 ? 180 : 9); i++) {
      const ext = i === 8 ? "wma" : i % 3 ? "mp3" : "flac";
      const s: Song = { path: `D:\\음악\\${artist}\\${album || "기타"}\\${String(i).padStart(2, "0")} 노래 ${i}.${ext}`, size: 5_000_000, mtime: 1.76e12 + i * 1e7, title: "", artist: "", album: "", albumArtist: "", track: 0, disc: 0, secs: 0, cloud: a === 2 && i === 9 };
      if (read && !s.cloud) Object.assign(s, { title: `${["새벽", "파도", "편지", "기차", "눈 오는 날"][i % 5]} ${i}`, artist, album, albumArtist: aa, track: i, secs: 4 + ((i * 37) % 260) });
      out.push(s);
    }
  });
  out.push({ path: "D:\\음악\\지어낸 밴드\\첫 번째 밤\\bad.mp3", size: 1, mtime: 1, title: "깨진 노래", artist: "지어낸 밴드", album: "첫 번째 밤", albumArtist: "밴드", track: 999, disc: 0, secs: 10, cloud: false });
  return out;
}
let tone = "";
function mockMediaUrl(path: string, what?: { thumb?: number; cover?: number; v?: number }): string {
  if (VIDEO_SERVER && path.startsWith("/")) return `${VIDEO_SERVER}/${what?.thumb ? "thumb" : "file"}?p=${encodeURIComponent(path)}`;
  const h = hash(path);
  const svg = (w: number, hh: number, inner: string) => `data:image/svg+xml,${encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${hh}" viewBox="0 0 ${w} ${hh}">${inner}</svg>`)}`;
  if (what?.cover) {
    const album = path.split("\\").at(-2) ?? "";
    return album === "기타" ? "data:image/png;base64,x" : svg(300, 300, `<rect width="300" height="300" fill="hsl(${hash(album) % 360} 45% 45%)"/><circle cx="150" cy="150" r="80" fill="hsl(${(hash(album) + 60) % 360} 60% 65%)"/>`);
  }
  if (/\.(mp3|flac)$/.test(path)) {
    if (path.includes("bad")) return "data:audio/mpeg;base64,AAAA";
    if (!tone) {
      // 4초짜리 작은 소리 (WAV 8bit 8kHz)
      const n = 32000;
      const b = new Uint8Array(44 + n);
      const v = new DataView(b.buffer);
      [..."RIFF"].forEach((c, i) => (b[i] = c.charCodeAt(0)));
      v.setUint32(4, 36 + n, true);
      [..."WAVEfmt "].forEach((c, i) => (b[8 + i] = c.charCodeAt(0)));
      v.setUint32(16, 16, true);
      v.setUint16(20, 1, true);
      v.setUint16(22, 1, true);
      v.setUint32(24, 8000, true);
      v.setUint32(28, 8000, true);
      v.setUint16(32, 1, true);
      v.setUint16(34, 8, true);
      [..."data"].forEach((c, i) => (b[36 + i] = c.charCodeAt(0)));
      v.setUint32(40, n, true);
      for (let i = 0; i < n; i++) b[44 + i] = 128 + 20 * Math.sin((i / 8000) * 440 * 6.283);
      tone = URL.createObjectURL(new Blob([b], { type: "audio/wav" }));
    }
    return tone;
  }
  if (path.includes("깨진") || (path.endsWith(".heic") && !what?.thumb)) return "data:image/jpeg;base64,x";
  const [w, hh] = h % 3 ? [4000, 3000] : h % 2 ? [3000, 4000] : [6000, 2000];
  const k = what?.thumb && what.thumb < 1000 ? 16 : 1;
  return svg(w / k, hh / k, `<defs><linearGradient id="g" x2="0" y2="1"><stop stop-color="hsl(${h % 360} 60% 70%)"/><stop offset="1" stop-color="hsl(${(h + 40) % 360} 45% 35%)"/></linearGradient></defs><rect width="100%" height="100%" fill="url(#g)"/><circle cx="${(w / k) * 0.7}" cy="${(hh / k) * 0.3}" r="${hh / k / 9}" fill="#fff8"/><path d="M0 ${hh / k} L${w / k / 3} ${hh / k / 2} L${(w / k) * 0.6} ${hh / k}z" fill="#0004"/>`);
}
