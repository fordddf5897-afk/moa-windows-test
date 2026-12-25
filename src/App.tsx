import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { errorText, getApi, type Api } from "./lib/api";
import { frecency, searchApps, sortApps, sortByName } from "./lib/search";
import type { AppView, BangjuGame, BangjuGameList, DragDropEvent, DupArgs, GameMark, LibrarySnapshot, PickArgs, PlayLog, Settings, WindowSize } from "./lib/types";
import { SOURCE_LABEL } from "./lib/types";
import { aliasOf, gameKind, genresOf, groupGames, indexGames, infoKind, infoStateText, isRunning, isUnder, matchGame, normPath, stateLabel, subText, workNumber, type InfoFilter } from "./lib/bangjuGames";
import { DELETE_KEY, textFirst } from "./lib/deleteKey";
import { dropTarget } from "./lib/dropTarget";
import { player } from "./lib/player";
import { isQuitKey, type Doing } from "./lib/quit";
import { whatIsOn } from "./lib/quitHold";
import { useSideButtons } from "./lib/stops";
import { BASE_TABS, canHide, orderTabs, renamedTab, shownTabs, tabKey, tabName } from "./lib/tabs";
import { videoPlayer } from "./lib/videoPlayer";
import { allPlays, fmtPlay, indexPlays, keysOf, MARK_LABEL, markOf, playsOf, secsOf } from "./lib/plays";
import { AppGrid, type TileDeco } from "./components/AppGrid";
import { GameBar, GameInfoDialog, GameJobDialog, useBangjuJob, type GameJobMode } from "./components/GameTools";
import { findSummary, gameChoices, GenreBar, iconsSummary, InfoLogDialog, InfoPickDialog, InfoSetupDialog, InfoStateBar, WorkInfo } from "./components/GameInfoFind";
import { ConfirmDialog, type ConfirmState } from "./components/ConfirmDialog";
import { BangjuHome } from "./components/BangjuHome";
import { gameScanOn, gamesOnScreen, type GameHub } from "./components/GamesView";
import { convertOnScreen } from "./components/ConvertView";
import { dupOnScreen, sendToDup } from "./components/DupView";
import { pickOnScreen, sendToPick } from "./components/PhotoPickView";
import { junkOnScreen } from "./components/JunkView";
import { rulesOnScreen } from "./components/RulesView";
import { unwrapOnScreen } from "./components/UnwrapView";
import { ContextMenu, type MenuItem } from "./components/ContextMenu";
import { FileHits } from "./components/FileHits";
import { GalleryView } from "./components/GalleryView";
import { MarkBar, markBadge, markItems, PlayInfo, type MarkFilter } from "./components/GameMarks";
import { MusicView } from "./components/MusicView";
import { PackDialog } from "./components/PackDialog";
import { PlayerBar } from "./components/PlayerBar";
import { PlayView } from "./components/PlayView";
import { VideoPlayer } from "./components/VideoPlayer";
import { VideosView } from "./components/VideosView";
import { presetFind } from "./components/FindView";
import { FolderDialog } from "./components/FolderDialog";
import { PromptDialog } from "./components/PromptDialog";
import { SettingsPanel } from "./components/SettingsPanel";
import { QuickPanel } from "./components/QuickPanel";
import { QuitDialog } from "./components/QuitDialog";
import { SortBar, sortChoice } from "./components/SortBar";
import { ViewBar } from "./components/ViewBar";
import { RemoveDialog, type RemoveStart } from "./components/RemoveDialog";
import { TabBar } from "./components/TabBar";
import { UnsureDialog } from "./components/UnsureDialog";
import { unsavedWall } from "./components/WallpaperSettings";
import { WallpaperView } from "./components/WallpaperView";
import { WallpaperWidget } from "./components/WallpaperWidget";
import {
  CloseIcon,
  DropIcon,
  GearIcon,
  MaximizeIcon,
  PinIcon,
  QuickIcon,
  RefreshIcon,
  RestoreIcon,
  SearchIcon,
  TallIcon,
} from "./components/Icons";

// Tabs: "home" | "all" (= 앱, 0.26.0부터 게임 빼고) | "games" | "gallery" | "video" | "music" | "wallpaper" | "bangju" | "cat:<name>"
type Tab = string;

interface PromptState {
  title: string;
  label?: string;
  initial?: string;
  confirmText?: string;
  resetText?: string;
  onReset?: () => void;
  onConfirm: (value: string) => void | Promise<void>;
}

interface MenuState {
  x: number;
  y: number;
  app?: AppView;
  /** 0.25.0: 탭 줄의 메뉴 ("" = 빈 곳) */
  tab?: Tab;
  /** 0.26.0: ✕ 버튼의 메뉴 */
  close?: boolean;
}

/** 위에 메뉴·창·설정·크게 보기·영상이 떠 있거나 드래그로 고르는 중이면 탭을 옮기지 않는다 */
const covered = () => !!document.querySelector(".modal-backdrop, .menu-backdrop, .settings-backdrop, .pv, .vp, body.picking");

/** 0.23.0: 방주 [게임 관리]에서 고른 게임이 모아 목록에 없을 때 (숨겼거나 아직 안 들어온 것) 창에 넘길 임시 줄. 켜기·숨기기는 안 된다 */
const strangerApp = (g: BangjuGame): AppView => ({
  id: "bangju:" + g.path, name: g.name, originalName: g.name, source: "folder", kind: "game", target: g.exe || g.path, location: g.path, icon: null, pinned: false, pinOrder: 0,
  hidden: false, categories: [], launchCount: 0, lastLaunched: 0, installed: 0, isNew: false, removable: false, fromBangju: false, japanese: false,
});
const isFileTarget = (a: AppView) => !/^(steam:|com\.epicgames|shell:)/i.test(a.target);

export default function App() {
  useSideButtons(() => false); // 마우스 뒤로 버튼이 페이지를 넘기지 않게. 할 일은 화면마다 (영상·갤러리·음악·용량 보기…)
  const [api, setApi] = useState<Api | null>(null);
  const [lib, setLib] = useState<LibrarySnapshot | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [query, setQuery] = useState("");
  const [tab, setTab] = useState<Tab>("home");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [menu, setMenu] = useState<MenuState | null>(null);
  const [prompt, setPrompt] = useState<PromptState | null>(null);
  const [folder, setFolder] = useState<{ path: string; isGame: boolean } | null>(null);
  const [showSettings, setShowSettings] = useState(false);
  const [showQuick, setShowQuick] = useState(false);
  const [keepOpen, setKeepOpen] = useState(false);
  const [winSize, setWinSize] = useState<WindowSize>({ maximized: false, tall: false });
  const [dropping, setDropping] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [shownCount, setShownCount] = useState(0); // 창이 열린 횟수 ('실행 중'을 바로 다시 보려고)
  const searchRef = useRef<HTMLInputElement>(null);
  const contentRef = useRef<HTMLDivElement>(null);
  const toastTimer = useRef<number>(0);
  const refreshTimer = useRef<number>(0);
  // 0.4.0: 방주가 아는 게임 (games.list) — 방주가 꺼져 있으면 마지막으로 받은 목록
  const [bjGames, setBjGames] = useState<BangjuGameList | null>(null);
  const [bjLinked, setBjLinked] = useState(false);
  /** 0.11.0: 검색 칸 아래 '파일에서도 찾기'를 펼쳤는지. 검색 칸을 비우면 접힌다 */
  const [filesOpen, setFilesOpen] = useState(false);
  /** 0.11.0: 방주 탭을 열 때 바로 갈 화면 */
  const [bjStart, setBjStart] = useState<string | null>(null);
  const bjStarted = useCallback(() => setBjStart(null), []);
  /** 0.19.0: 다른 탭에서 방주 화면을 열었을 때 돌아갈 곳 */
  const [bjBack, setBjBack] = useState<{ title: string; go: () => void } | null>(null);
  const [running, setRunning] = useState<string[]>([]);
  const [gameBusy, setGameBusy] = useState<string | null>(null);
  const [gameInfo, setGameInfo] = useState<{ app: AppView; game: BangjuGame | undefined } | null>(null);
  const [gameJob, setGameJob] = useState<{ mode: GameJobMode; app: AppView | null; game: BangjuGame } | null>(null);
  const gamesTimer = useRef<number>(0);
  // 0.5.0: 인터넷 게임 정보 (방주 1.6.0)
  const [infoSetup, setInfoSetup] = useState<{ then?: () => void } | null>(null);
  const [infoPick, setInfoPick] = useState<AppView | null>(null);
  const [finding, setFinding] = useState(false);
  const findJob = useRef<string | null>(null);
  const [genre, setGenre] = useState("");
  // 0.6.0: 정보 상태로 골라 보기 · 찾은 기록
  const [infoFilter, setInfoFilter] = useState<InfoFilter>("");
  const [infoLog, setInfoLog] = useState(false);
  // 0.12.0: 플레이 기록 · 분류 · 압축 보관 추천
  const [plays, setPlays] = useState<PlayLog | null>(null);
  const [markFilter, setMarkFilter] = useState<MarkFilter>("");
  const [playView, setPlayView] = useState(false);
  const [packing, setPacking] = useState(false);
  const [ask, setAsk] = useState<ConfirmState | null>(null);
  // 0.8.0: 꾹 눌러 편집 · 지우기 창 · 게임인지 모르는 폴더 · 창이 떠 있는지 (PC 상태는 볼 때만 읽는다)
  const [editing, setEditing] = useState(false);
  const [removing, setRemoving] = useState<{ app: AppView; start: RemoveStart } | null>(null);
  const [unsure, setUnsure] = useState(false);
  const [shown, setShown] = useState(true);
  /** 0.26.0: 하던 일이 있는데 완전히 종료를 눌렀다 → 물어보는 중 */
  const [quitting, setQuitting] = useState<Doing[] | null>(null);
  const quitRef = useRef(quitting);
  quitRef.current = quitting;

  const showToast = useCallback((msg: string, ms = 3200) => {
    setToast(msg);
    window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), ms);
  }, []);

  // 메뉴·창을 열면 아래쪽 알림은 걷는다 (창의 버튼을 가리지 않게)
  useEffect(() => {
    if (menu || gameInfo || infoPick || infoSetup || removing || unsure || packing) setToast(null);
  }, [menu, gameInfo, infoPick, infoSetup, removing, unsure, packing]);

  // ---------- connect to backend ----------
  useEffect(() => {
    getApi().then(setApi);
  }, []);
  // 0.17.0: 음악 재생기 (화면이 아니라 lib/player.ts 에 있어서 탭을 옮겨도 계속 나온다)
  useEffect(() => {
    if (api) player.attach(api, showToast);
  }, [api, showToast]);
  // 0.18.0: 영상 재생기 (lib/videoPlayer.ts). 설정은 그때그때 지금 값을 본다
  const settingsRef = useRef(settings);
  settingsRef.current = settings;
  useEffect(() => {
    if (api) videoPlayer.attach(api, showToast, () => settingsRef.current ?? { videoSkip: "button", videoNext: true });
  }, [api, showToast]);

  const refresh = useCallback(() => {
    if (!api) return;
    window.clearTimeout(refreshTimer.current);
    refreshTimer.current = window.setTimeout(() => {
      api.getLibrary().then(setLib).catch((e) => showToast(errorText(e)));
    }, 60);
  }, [api, showToast]);

  useEffect(() => {
    if (!api) return;
    refresh();
    api.getSettings().then(setSettings);
    api.appInfo().then((i) => i.hotkeyError && showToast(i.hotkeyError)).catch(() => {});

    const onDrop = async (e: DragDropEvent) => {
      if (e.type !== "drop") {
        setDropping(e.type !== "leave");
        return;
      }
      setDropping(false);
      const here = dropTarget(); // 0.12.0: [이름 바꾸기]가 떠 있으면 그 목록으로
      if (here) return here.onDrop(e.paths);
      try {
        const r = await api.addDroppedPaths(e.paths);
        if (r.added) showToast(`${r.added}개를 홈에 추가했어요`);
        if (r.folders.length) setFolder({ path: r.folders[0], isGame: false });
        if (!r.added && !r.folders.length && r.skipped.length)
          showToast("실행 파일(.exe), 바로가기(.lnk), 배치 파일(.bat)만 추가할 수 있어요");
      } catch (err) {
        showToast(errorText(err));
      }
    };

    const subs = [
      api.onLibraryUpdated(refresh),
      // 0.4.1: 치우는 일은 닫힐 때(안 보일 때) 한다. 열릴 때는 아무것도 새로 그리지 않는다 —
      // 전에는 창이 뜬 뒤 화면 전체를 새로 만들며 한 번 더 나타나서, 단축키로 열면 두 번 열리는 것처럼 보였다.
      api.onHidden(() => {
        setQuery("");
        setMenu(null);
        setEditing(false);
        setShown(false);
        setQuitting(null);
        contentRef.current?.scrollTo(0, 0);
      }),
      api.onShown(() => {
        setShown(true);
        setShownCount((k) => k + 1);
        if (quitRef.current) return; // 종료할지 물어보려고 연 창: 그 창의 버튼에 있게
        searchRef.current?.focus();
        searchRef.current?.select(); // 떠 있던 창을 앞으로 부른 때: 전에 찾던 말이 남아 있으면 바로 새로 칠 수 있게
      }),
      api.onOpenSettings(() => setShowSettings(true)),
      api.onQuit(() => {
        void api.quitHeard(); // 들었다고 바로 알린다 (대답이 없으면 본체가 그냥 끝낸다)
        void tryQuit.current(true);
      }),
      api.onWindowSize(setWinSize),
      api.onDragDrop(onDrop),
    ];
    return () => subs.forEach((p) => p.then((un) => un()));
  }, [api, refresh, showToast]);

  // ---------- 플레이 기록 · 분류 (0.12.0) ----------
  useEffect(() => {
    if (!api) return;
    const load = () => api.playLog().then(setPlays).catch(() => {});
    load();
    const sub = api.onPlays(load);
    return () => {
      sub.then((un) => un());
    };
  }, [api]);
  // 하고 있는 게임이 있으면 플레이 기록을 보는 동안 30초마다 새로 읽는다 (시간이 흐르는 게 보이게)
  const watching = !!plays?.playing.length && (playView || !!gameInfo) && shown;
  useEffect(() => {
    if (!api || !watching) return;
    const t = window.setInterval(() => api.playLog().then(setPlays).catch(() => {}), 30_000);
    return () => window.clearInterval(t);
  }, [api, watching]);

  // ---------- 방주 게임 (0.4.0) ----------
  useEffect(() => {
    api?.bangjuGamesCached().then((l) => l && setBjGames(l)).catch(() => {});
  }, [api]);

  /** 방주의 게임 목록을 받는다. start=false: 방주가 켜져 있을 때만 (모아가 저절로 켜지 않는 규칙). */
  const loadGames = useCallback(
    async (start: boolean) => {
      if (!api) return;
      try {
        if (!start) {
          const st = await api.bangjuConnect(false);
          if (!st.connected || !st.menu.some((m) => m.cmd === "games.list")) {
            setBjLinked(false);
            return;
          }
        }
        const l = await api.bangjuCall<BangjuGameList>("games.list");
        l.received = Date.now();
        setBjGames(l);
        setBjLinked(true);
        await api.syncBangjuGames(l);
      } catch (e) {
        setBjLinked(false);
        if (start) showToast(errorText(e));
      }
    },
    [api, showToast],
  );
  const loadGamesRef = useRef(loadGames);
  loadGamesRef.current = loadGames;

  useEffect(() => {
    if (tab === "games" && api) void loadGames(false);
  }, [tab, api, loadGames]);

  // 방주에서 게임이 바뀌면(방주 창에서 압축 보관·풀기·게임 찾기) 다시 받는다
  useEffect(() => {
    if (!api) return;
    const sub = api.onBangjuEvent((ev) => {
      if (ev.event === "changed" && ev.what === "games") {
        window.clearTimeout(gamesTimer.current);
        gamesTimer.current = window.setTimeout(() => void loadGamesRef.current(false), 500);
      }
      // 0.13.0: 파일 변환은 다른 화면에 있어도 계속된다 → 끝나면 알린다
      if (ev.cmd === "convert.run" && (ev.event === "job.done" || (ev.event === "job.failed" && ev.error?.code !== "cancelled")) && !convertOnScreen())
        showToast(ev.event === "job.done" ? "파일 변환이 끝났어요. [방주] 탭 → [파일 변환]에서 볼 수 있어요." : "파일 변환을 끝내지 못했어요. [방주] 탭 → [파일 변환]에서 확인해 주세요.", 6000);
      if (ev.cmd === "junk.scan" && ev.event === "job.done" && !junkOnScreen()) showToast("찌꺼기·깨진 파일 찾기가 끝났어요. [방주] 탭 → [찌꺼기·깨진 파일]에서 볼 수 있어요.", 6000);
      if (ev.cmd === "dups.scan" && ev.event === "job.done" && !dupOnScreen()) showToast("중복 찾기가 끝났어요. [방주] 탭 → [중복 찾기]에서 볼 수 있어요.", 6000);
      if (ev.cmd === "photos.scan" && ev.event === "job.done" && !pickOnScreen()) showToast("사진을 다 읽었어요. [방주] 탭 → [사진 고르기]에서 볼 수 있어요.", 6000);
      if (ev.cmd === "rules.run" && ev.event === "job.done" && !rulesOnScreen()) showToast("자동 분류가 끝났어요. [방주] 탭 → [자동 분류]에서 볼 수 있어요.", 6000);
      if (ev.event === "job.done" && !gamesOnScreen()) {
        if (ev.cmd === "games.scan" && gameScanOn()) showToast("게임 찾기가 끝났어요. [방주] 탭 → [게임 관리]에서 볼 수 있어요.", 6000);
        if (ev.cmd === "games.remove_many" || ev.cmd === "games.hold_archives") showToast("보관함으로 다 옮겼어요. [방주] 탭 → [게임 관리]에서 볼 수 있어요.", 6000);
      }
      if (ev.cmd === "unwrap.run" && ev.event === "job.done" && !unwrapOnScreen()) showToast("하위 폴더 풀기가 끝났어요. [방주] 탭 → [하위 폴더 풀기]에서 볼 수 있어요.", 6000);
    });
    return () => {
      sub.then((un) => un());
    };
  }, [api, showToast]);

  // 게임 탭을 보는 동안 4초마다 '실행 중' (작업 관리자처럼 프로그램 목록만 읽는다)
  useEffect(() => {
    if (!api || tab !== "games") return;
    let alive = true;
    const tick = () => api.runningExes().then((r) => alive && setRunning(r)).catch(() => {});
    tick();
    const t = window.setInterval(tick, 4000);
    return () => {
      alive = false;
      window.clearInterval(t);
    };
  }, [api, tab, shownCount]);

  const runJob = useBangjuJob(api);
  const scanGames = async () => {
    if (!api || !settings) return;
    setGameBusy("방주가 게임을 찾는 중…");
    try {
      const extra = settings.watchFolders.filter((w) => w.isGame).map((w) => w.path);
      const ev = await runJob("games.scan", { extra }, (p) => setGameBusy(p.text || "방주가 게임을 찾는 중…"));
      if (ev.event === "job.failed") showToast(ev.error?.message ?? "게임을 찾지 못했어요.");
      else {
        const n = (ev.result as { items?: unknown[] } | undefined)?.items?.length ?? 0;
        showToast(`방주가 게임 ${n.toLocaleString()}개를 찾았어요`);
      }
      await loadGames(true);
    } catch (e) {
      showToast(errorText(e));
    } finally {
      setGameBusy(null);
    }
  };

  /** 인터넷에서 게임 정보 찾기. 꺼져 있으면 먼저 무엇이 나가는지 보여 주고 묻는다. */
  const findInfo = async (paths?: string[], fresh?: boolean) => {
    if (!api) return;
    if (finding) {
      if (findJob.current) await api.bangjuCall("job.cancel", { job: findJob.current }).catch((e) => showToast(errorText(e)));
      return;
    }
    const info = bjGames?.info;
    if (!info) return;
    if (!info.on && !fresh) {
      setInfoSetup({ then: () => void findInfo(paths, true) });
      return;
    }
    const start = async (args: Record<string, unknown>) => {
      setFinding(true);
      setGameBusy("인터넷에서 게임 정보를 찾는 중…");
      try {
        const ev = await runJob("games.info.find", args, (p) => setGameBusy(p.total ? `정보 찾는 중 ${p.done}/${p.total}` : p.text || "정보 찾는 중…"), (id) => (findJob.current = id));
        if (ev.event === "job.failed")
          showToast(ev.error?.code === "cancelled" ? "그만뒀어요. 그때까지 찾은 것은 남아 있어요." : (ev.error?.message ?? "찾지 못했어요."));
        else showToast(findSummary((ev.result ?? {}) as Record<string, unknown>), 8000);
      } catch (e) {
        showToast(errorText(e));
      } finally {
        findJob.current = null;
        setFinding(false);
        setGameBusy(null);
        await loadGames(false);
      }
    };
    const missed = info.pick + info.none;
    if (paths) await start({ paths });
    else if (!info.todo && missed)
      setAsk({
        title: "정보 찾기",
        lines: ["새로 찾을 게임은 없어요.", `전에 못 찾은 ${missed.toLocaleString()}개를 다시 찾아볼까요?`],
        confirmText: "다시 찾기",
        onConfirm: () => void start({ again: true }),
      });
    else await start({});
  };

  const saveInfoSetup = async (v: { on: boolean; adult: boolean; cover: boolean; folder?: boolean }) => {
    const then = infoSetup?.then;
    const before = bjGames?.info;
    // 처음 켤 때는 정보 찾기가 끝나면서 폴더 그림도 같이 바꾼다. 이미 켜져 있었으면 지금 바꾼다
    const icons = v.folder !== undefined && before?.folder !== v.folder && (!!before?.on || !v.folder);
    setInfoSetup(null);
    try {
      await api!.bangjuCall("games.info.setup", { ...v, confirmed: true }); // 사람이 켜기 창에서 누른 뒤
      await loadGames(true);
      if (icons) {
        setGameBusy(v.folder ? "폴더 그림을 바꾸는 중…" : "폴더 그림을 되돌리는 중…");
        try {
          const ev = await runJob("games.icons.sync", { on: v.folder, confirmed: true }, (p) => setGameBusy(p.total ? `폴더 그림 ${p.done}/${p.total}` : p.text));
          showToast(ev.event === "job.failed" ? (ev.error?.message ?? "폴더 그림을 바꾸지 못했어요.") : iconsSummary((ev.result ?? {}) as Record<string, unknown>), 6000);
        } finally {
          setGameBusy(null);
        }
      }
      if (v.on && then) then();
      else if (icons) return;
      else showToast(v.on ? "저장했어요" : "인터넷에서 게임 정보 찾기를 껐어요");
    } catch (e) {
      showToast(errorText(e));
    }
  };

  const pickInfo = (app: AppView) => {
    if (bjGames?.info && !bjGames.info.on) setInfoSetup({ then: () => setInfoPick(app) });
    else setInfoPick(app);
  };

  const notGame = async (items: { app?: AppView; g: BangjuGame }[]) => {
    let ok = 0;
    try {
      for (const { app, g } of items) {
        const ev = await runJob("games.mark", { path: g.path, game: false }, () => {});
        if (ev.event === "job.failed") {
          showToast(ev.error?.message ?? "빼지 못했어요.");
          break;
        }
        ok++;
        if (app && !app.fromBangju && app.kind === "game") await api?.setKind(app.id, "app");
      }
      if (!ok) return;
      await loadGames(true);
      showToast(`${ok > 1 ? `${ok.toLocaleString()}개를` : `'${items[0].app?.name ?? items[0].g.name}'을(를)`} 게임에서 뺐어요. [방주] 탭 [게임 관리]에서 다시 넣을 수 있어요`);
    } catch (e) {
      showToast(errorText(e));
    }
  };

  // ---------- window size ----------
  useEffect(() => {
    api?.windowSize("get").then(setWinSize).catch(() => {});
  }, [api]);

  // Maximized: square corners, no outline (they only make sense for a floating window).
  useEffect(() => {
    document.documentElement.toggleAttribute("data-max", winSize.maximized);
  }, [winSize.maximized]);

  // Saves a few settings from the main window (quick panel, sort bar).
  // The settings panel has its own save.
  const savePatch = useCallback(
    async (patch: Partial<Settings>) => {
      if (!api || !settings) return;
      try {
        setSettings(await api.saveSettings({ ...settings, ...patch }));
      } catch (e) {
        showToast(errorText(e));
      }
    },
    [api, settings, showToast],
  );
  const closeQuick = useCallback(() => setShowQuick(false), []);

  const changeSize = (action: "maximize" | "tall") => {
    api?.windowSize(action).then(setWinSize).catch((e) => showToast(errorText(e)));
  };

  // ---------- theme ----------
  useEffect(() => {
    if (!settings) return;
    const root = document.documentElement;
    root.dataset.theme = settings.theme;
    root.style.setProperty("--accent", settings.accent);
    root.style.setProperty("--icon-size", `${settings.iconSize}px`);
    // Background see-through amount (icons and text stay solid). "plain" =
    // see-through without blur, where text gets a soft shadow to stay readable.
    root.style.setProperty("--bg-alpha", `${100 - settings.transparency}%`);
    root.dataset.clear = !settings.transparency ? "solid" : settings.backdrop === "none" ? "plain" : "blur";
  }, [settings]);

  // ---------- derived lists ----------
  const visible = useMemo(() => (lib?.apps ?? []).filter((a) => !a.hidden), [lib]);
  const pinned = useMemo(() => visible.filter((a) => a.pinned).sort((a, b) => a.pinOrder - b.pinOrder), [visible]);
  const frequent = useMemo(() => {
    const now = Date.now();
    return visible
      .filter((a) => !a.pinned && a.launchCount > 0)
      .sort((a, b) => frecency(b, now) - frecency(a, now))
      .slice(0, 12);
  }, [visible]);
  const newApps = useMemo(
    () => (settings?.showNewBadge ? sortByName(visible.filter((a) => a.isNew && !a.pinned)) : []),
    [visible, settings?.showNewBadge],
  );
  const sortBy = settings?.sortBy ?? "name";
  const sortDesc = settings?.sortDesc ?? false;
  // '플레이 시간'은 게임 탭에만 있는 정렬 → 다른 탭에서는 가장 비슷한 '많이 쓴 순'
  const plainSort = sortBy === "played" ? "launches" : sortBy;
  const sorted = useCallback((apps: AppView[]) => sortApps(apps, plainSort, sortDesc), [plainSort, sortDesc]);
  const everything = useMemo(() => sorted(visible), [visible, sorted]); // 홈의 첫 화면 (아직 고정한 것이 없을 때)
  const all = useMemo(() => everything.filter((a) => a.kind !== "game"), [everything]); // 0.26.0 '앱' 탭: 게임은 게임 탭에만
  const categories = lib?.categories ?? [];
  const gameIdx = useMemo(() => indexGames(bjGames?.games ?? []), [bjGames]);
  const gameOf = useCallback((a: AppView) => (bjGames ? matchGame(a, gameIdx) : undefined), [bjGames, gameIdx]);
  /** 0.23.0: 게임 폴더 → 모아의 앱 줄 (게임인 것 먼저, 숨긴 것은 뺀다) */
  const appOfGame = useMemo(() => {
    const m = new Map<string, AppView>();
    for (const a of visible) {
      const g = gameOf(a);
      const k = g && normPath(g.path);
      if (k && (!m.has(k) || (a.kind === "game" && m.get(k)!.kind !== "game"))) m.set(k, a);
    }
    return m;
  }, [visible, gameOf]);
  // 0.12.0: 게임마다 한 시간과 분류
  const playIdx = useMemo(() => indexPlays(allPlays(plays)), [plays]);
  const playSecs = useMemo(() => {
    const m = new Map<string, number>();
    for (const a of visible) {
      const s = secsOf(playsOf(playIdx, keysOf(a, gameOf(a))));
      if (s) m.set(a.id, s);
    }
    return m;
  }, [visible, playIdx, gameOf]);
  const markOfApp = useCallback((a: AppView) => markOf(plays, keysOf(a, gameOf(a))), [plays, gameOf]);
  const allGames = useMemo(() => {
    const list = visible.filter((a) => a.kind === "game");
    return sortBy === "played" ? sortApps(list, "played", sortDesc, playSecs) : sorted(list);
  }, [visible, sorted, sortBy, sortDesc, playSecs]);
  // 0.5.0: 게임은 원래 제목·만든 곳·작품 번호로도 찾는다
  const aliases = useMemo(() => {
    const m = new Map<string, string>();
    if (bjGames?.info)
      for (const a of visible) {
        const g = gameOf(a);
        const t = g && aliasOf(g);
        if (t) m.set(a.id, t);
      }
    return m;
  }, [bjGames, visible, gameOf]);
  const results = useMemo(() => (query.trim() ? searchApps(lib?.apps ?? [], query, aliases) : []), [lib, query, aliases]);
  // 0.5.0: 게임 탭 나눠 보기 (화면에 보이는 순서 = 화살표 키로 움직이는 순서)
  const coverMode = settings?.gameCover ?? "show";
  const subBy = settings?.gameSub ?? "maker";
  const groupBy = bjGames?.info ? (settings?.gameGroup ?? "") : "";
  const genres = useMemo(() => (groupBy === "genre" ? genresOf(allGames, gameOf) : []), [groupBy, allGames, gameOf]);
  const genreOn = groupBy === "genre" && genres.some(([g]) => g === genre) ? genre : "";
  const infoCounts = useMemo(() => {
    const n = { found: 0, maybe: 0, missing: 0 };
    if (bjGames?.info)
      for (const a of allGames) {
        const k = infoKind(gameOf(a));
        if (k) n[k]++;
      }
    return n;
  }, [bjGames, allGames, gameOf]);
  const filterOn: InfoFilter = infoFilter && infoCounts[infoFilter] ? infoFilter : "";
  const markCounts = useMemo(() => {
    const n: Record<GameMark | "none", number> = { want: 0, playing: 0, done: 0, dropped: 0, none: 0 };
    for (const a of allGames) n[markOfApp(a) || "none"]++;
    return n;
  }, [allGames, markOfApp]);
  const markOn: MarkFilter = markFilter && markCounts[markFilter] ? markFilter : "";
  const sections = useMemo(() => {
    const list = allGames.filter(
      (a) =>
        (!genreOn || gameOf(a)?.info?.genres.includes(genreOn)) &&
        (!filterOn || infoKind(gameOf(a)) === filterOn) &&
        (!markOn || (markOfApp(a) || "none") === markOn),
    );
    return groupGames(list, gameOf, groupBy, markOfApp);
  }, [allGames, gameOf, groupBy, genreOn, filterOn, markOn, markOfApp]);
  const games = useMemo(() => sections.flatMap((s) => s.apps), [sections]);
  const hasCovers = useMemo(() => coverMode !== "off" && allGames.some((a) => gameOf(a)?.info?.cover), [coverMode, allGames, gameOf]);

  const tabApps = useCallback(
    (t: Tab): AppView[] => {
      // Same order as rendered on Home (first run also shows the full list).
      if (t === "home") return pinned.length || frequent.length ? [...pinned, ...frequent, ...newApps] : [...newApps, ...everything];
      if (t === "all") return all;
      if (t === "games") return games;
      if (t === "bangju" || t === "gallery" || t === "video" || t === "music" || t === "wallpaper") return [];
      const c = t.slice(4);
      return sorted(visible.filter((a) => a.categories.includes(c)));
    },
    [pinned, frequent, newApps, everything, all, games, visible, sorted],
  );

  // 플레이 기록을 보는 동안에는 타일이 없다 (화살표·Enter·Delete 가 안 보이는 게임에 듣지 않게)
  const navList = query.trim() ? results : tab === "games" && playView ? [] : tabApps(tab);
  // 0.25.0: 정한 순서대로, 숨긴 탭은 빼고 (lib/tabs.ts)
  const allTabs = orderTabs([...BASE_TABS, ...categories.map((c) => "cat:" + c)], settings?.tabOrder ?? []);
  const hiddenTabs = allTabs.filter((t) => canHide(t) && settings?.tabsHidden.includes(t));
  const tabs: Tab[] = shownTabs(allTabs, hiddenTabs, tab);
  /** 탭 순서·숨김 저장. 카테고리끼리의 순서는 메뉴에도 쓰이니 같이 맞춘다 */
  const saveTabs = async (order: string[], hidden = hiddenTabs) => {
    await savePatch({ tabOrder: order, tabsHidden: hidden });
    const cats = order.filter((t) => t.startsWith("cat:")).map((t) => t.slice(4));
    if (cats.join("\n") !== categories.join("\n")) await api?.reorderCategories(cats);
  };
  const hideTab = async (t: Tab, hide = true) => {
    await saveTabs(allTabs, hide ? [...hiddenTabs, t] : hiddenTabs.filter((x) => x !== t));
    if (!hide) setTab(t);
    else {
      if (t === tab) setTab("home"); // 숨긴 탭에 머물면 줄 끝에 다시 보인다
      showToast(`'${tabName(t)}' 탭을 숨겼어요. 탭 줄을 오른쪽 클릭하거나 설정 → 탭에서 다시 볼 수 있어요`, 5000);
    }
  };
  const goTab = (t: Tab) => {
    if (t === "games" && tab === "games") setPlayView(false); // 플레이 기록을 보다가 탭을 또 누르면 게임 목록으로
    setTab(t);
  };

  useEffect(() => {
    if (!query.trim()) setFilesOpen(false);
  }, [query]);
  /** 방주 탭의 [파일 찾기]를 연다 (찾던 말 그대로). */
  const openFind = useCallback((text: string) => {
    if (text) presetFind(text);
    setBjBack(null);
    setBjStart("search");
    setTab("bangju");
    setQuery("");
  }, []);

  /** 0.19.0: 갤러리·영상·음악의 오른쪽 클릭 → [중복 찾기] (0.20.0: [사진 고르기]도). ← 로 그 탭에 돌아온다 */
  const goBangju = (screen: "dup" | "photos" | "games") => {
    const was = tab;
    setBjBack({ title: was === "games" ? "게임" : tabLabel(was), go: () => setTab(was) });
    setBjStart(screen);
    setTab("bangju");
  };
  const goDup = (want: DupArgs) => {
    sendToDup(want);
    goBangju("dup");
  };
  const goPick = (want: PickArgs) => {
    sendToPick(want);
    goBangju("photos");
  };

  // Keep the selection valid; in search mode always start at the best match.
  useEffect(() => {
    if (query.trim()) setSelectedId(results[0]?.id ?? null);
  }, [query, results]);
  useEffect(() => {
    if (!query.trim()) setSelectedId(null);
  }, [tab, query]);
  useEffect(() => {
    if (tab.startsWith("cat:") && !categories.includes(tab.slice(4))) setTab("home");
  }, [categories, tab]);

  // ---------- actions ----------
  const launch = useCallback(
    async (app: AppView, asAdmin = false, japanese?: boolean) => {
      if (!api) return;
      const g = gameOf(app);
      if (g && g.state === "archived") {
        // 📦 압축 보관한 게임: 풀고 켜기 (확인 창에서 사람이 누른 뒤에만 방주에 주문)
        setGameJob({ mode: "unpack_launch", app, game: g });
        return;
      }
      try {
        await api.launchApp(app.id, asAdmin, japanese);
        setQuery("");
      } catch (e) {
        showToast(errorText(e), 6000);
      }
    },
    [api, showToast, gameOf],
  );

  /** 0.7.0: 이 게임은 늘 일본어 환경으로 (Locale Emulator·Remulator). 켤 때 도구가 있는지 본체가 확인한다. */
  const setJapanese = useCallback(
    async (app: AppView, on: boolean) => {
      if (!api) return;
      try {
        await api.setJapanese(app.id, on);
        showToast(on ? `'${app.name}'은(는) 이제 일본어 환경으로 켜요` : `'${app.name}'은(는) 이제 보통으로 켜요`);
      } catch (e) {
        showToast(errorText(e), 7000);
      }
    },
    [api, showToast],
  );

  /** 분류하기·지우기 (모아의 marks.json 만 바뀐다). */
  const setMark = useCallback(
    async (items: { keys: string[]; name: string }[], mark: GameMark | "") => {
      if (!api) return;
      try {
        const n = await api.setGameMark(items.map(({ keys, name }) => ({ keys, name })), mark);
        setPlays(await api.playLog());
        if (!n) return;
        const what = items.length > 1 ? `게임 ${items.length}개` : `'${items[0].name}' 게임`;
        showToast(mark ? `${what}${items.length > 1 ? "를" : "을"} '${MARK_LABEL[mark]}'으로 분류했어요` : `${what}의 분류를 지웠어요`);
      } catch (e) {
        showToast(errorText(e));
      }
    },
    [api, showToast],
  );
  const markApp = (app: AppView, mark: GameMark | "") => void setMark([{ keys: keysOf(app, gameOf(app)), name: app.name }], mark);

  const call = useCallback(
    async (fn: () => Promise<unknown>, done?: string) => {
      try {
        await fn();
        if (done) showToast(done);
      } catch (e) {
        showToast(errorText(e));
      }
    },
    [showToast],
  );

  // Load the list right away (instead of waiting for the event) so a new tab can be selected.
  const reloadNow = async () => {
    if (api) setLib(await api.getLibrary());
  };

  const newCategory = (assignTo?: AppView) =>
    setPrompt({
      title: "새 카테고리",
      label: "탭으로 보일 이름이에요. 예: 작업, AI 도구, 음악",
      confirmText: "만들기",
      onConfirm: async (name) => {
        if (!api) return;
        const n = name.trim();
        await api.addCategory(n);
        if (assignTo) await api.setAppCategories(assignTo.id, [...assignTo.categories, n]);
        await reloadNow();
        setTab("cat:" + n);
      },
    });

  const renameCategory = (name: string) =>
    setPrompt({
      title: "카테고리 이름 바꾸기",
      initial: name,
      onConfirm: async (v) => {
        await api?.renameCategory(name, v);
        const to = v.trim();
        if (settings && [...settings.tabOrder, ...settings.tabsHidden].includes("cat:" + name)) await savePatch({ tabOrder: renamedTab(settings.tabOrder, name, to), tabsHidden: renamedTab(settings.tabsHidden, name, to) });
        await reloadNow();
        if (tab === "cat:" + name) setTab("cat:" + v.trim());
      },
    });

  const appMenu = (app: AppView): MenuItem[] => {
    if (!api) return [];
    const g = gameOf(app);
    const packed = g?.state === "archived";
    const canMark = !!g && !g.archive && !!bjGames?.not_games; // 방주 1.5.1부터
    const items: MenuItem[] = [{ label: packed ? "풀고 켜기" : "실행", onClick: () => launch(app) }];
    if (isFileTarget(app) && !packed) items.push({ label: "관리자 권한으로 실행", onClick: () => launch(app, true) });
    if (isFileTarget(app) && !packed && (app.kind === "game" || g || app.japanese)) {
      // 0.7.0: 옛 일본 게임
      items.push({ label: "늘 일본어 환경으로 켜기", checked: app.japanese, separatorBefore: true, onClick: () => void setJapanese(app, !app.japanese) });
      items.push({
        label: app.japanese ? "이번만 보통으로 실행" : "이번만 일본어 환경으로 실행",
        onClick: () => launch(app, false, !app.japanese),
      });
    }
    if (app.kind === "game" || g) {
      // 0.4.0: 방주가 아는 게임 — 정보·압축 보관·풀기
      items.push({ label: "게임 정보…", separatorBefore: true, onClick: () => setGameInfo({ app, game: g }) });
      items.push({ label: "분류", children: markItems(markOfApp(app), (m) => markApp(app, m)) });
      if (g && !packed)
        items.push({
          label: "압축 보관…",
          onClick: () => (g.can_archive ? setGameJob({ mode: "archive", app, game: g }) : showToast(g.why || "압축 보관할 수 없어요.")),
        });
      if (g && packed && g.can_unpack) items.push({ label: "풀기 (켜지 않음)", onClick: () => setGameJob({ mode: "unpack", app, game: g }) });
      if (g && bjGames?.info) items.push({ label: "작품 고르기 · 표지 바꾸기…", onClick: () => pickInfo(app) });
      if (g?.archive) items.push({ label: "압축본 위치 열기", onClick: () => call(() => api.revealPath(g.archive!.archive)) });
      const save = g?.saves.find((s) => !s.registry);
      if (save) items.push({ label: "세이브 폴더 열기", onClick: () => call(() => api.revealPath(save.path)) });
    }
    items.push(
      {
        label: app.pinned ? "홈에서 고정 해제" : "홈에 고정",
        separatorBefore: true,
        onClick: () => call(() => api.setPinned(app.id, !app.pinned)),
      },
      {
        label: "이름 바꾸기…",
        onClick: () =>
          setPrompt({
            title: "이름 바꾸기",
            label: app.name !== app.originalName ? `원래 이름: ${app.originalName}` : undefined,
            initial: app.name,
            resetText: app.name !== app.originalName ? "원래 이름으로" : undefined,
            onReset: () => {
              api.renameApp(app.id, null);
              setPrompt(null);
            },
            onConfirm: (v) => api.renameApp(app.id, v),
          }),
      },
      {
        label: "카테고리",
        children: [
          ...categories.map((c) => ({
            label: c,
            checked: app.categories.includes(c),
            onClick: () =>
              call(() =>
                api.setAppCategories(
                  app.id,
                  app.categories.includes(c) ? app.categories.filter((x) => x !== c) : [...app.categories, c],
                ),
              ),
          })),
          { label: "새 카테고리 만들기…", onClick: () => newCategory(app) },
        ],
      },
      {
        label: app.kind === "game" ? "앱 탭으로 옮기기" : "게임 탭으로 옮기기",
        onClick: () => call(() => api.setKind(app.id, app.kind === "game" ? "app" : "game"), `'${app.name}'을(를) ${app.kind === "game" ? "앱" : "게임"} 탭으로 옮겼어요`),
      },
    );
    // 도구 같은 것이 게임으로 들어왔을 때 — 방주 목록에서도 빠지고, 다시 찾아도 안 들어온다
    if (canMark) items.push({ label: "게임이 아니에요 (방주에서도 빼기)", onClick: () => void notGame([{ app, g: g! }]) });
    if (app.location || isFileTarget(app)) items.push({ label: "파일 위치 열기", onClick: () => call(() => api.openLocation(app.id)) });
    items.push({
      label: app.removable ? "목록에서 제거" : "숨기기",
      danger: true,
      separatorBefore: true,
      deleteKey: true,
      onClick: () => removeApp(app),
    });
    items.push({ label: "컴퓨터에서 지우기…", danger: true, onClick: () => setRemoving({ app, start: "uninstall" }) });
    return items;
  };

  const removeApp = (app: AppView) =>
    call(
      () => api!.removeEntry(app.id),
      app.removable ? `'${app.name}'을(를) 목록에서 뺐어요` : `'${app.name}'을(를) 숨겼어요. 설정에서 다시 보이게 할 수 있어요`,
    );

  /** Delete 키 · 편집 모드의 ✕: '목록에서만 빼기'(처음 골라져 있음, Enter)와 '컴퓨터에서 지우기…' 중에 고른다. */
  const askRemove = (app: AppView) => setRemoving({ app, start: "choose" });

  /** 지우기 창이 닫힌 뒤. gone = 프로그램·게임이 실제로 지워졌다 → 타일도 정리한다. */
  const afterRemove = (app: AppView, gone: boolean) => {
    setRemoving(null);
    if (tab !== "bangju") setTimeout(() => searchRef.current?.focus(), 20); // 게임 관리에서는 보던 목록에 그대로
    if (!gone || !api) return;
    // 손으로 넣은 타일은 스스로 빠지지 않는다. 방주가 넣은 게임 줄은 방주 목록을 따라 빠지고, [기록]에서 되돌리면 돌아온다.
    if (app.removable && !app.fromBangju) void api.removeEntry(app.id).catch(() => {});
    if (gameOf(app)) void loadGames(false);
    void api.rescan().catch(() => {});
  };

  /** 탭 줄의 오른쪽 클릭. t 가 비어 있으면 빈 곳 */
  const tabMenu = (t: Tab): MenuItem[] => {
    const c = t.startsWith("cat:") ? t.slice(4) : "";
    const items: MenuItem[] = [];
    if (c) items.push({ label: "이름 바꾸기…", onClick: () => renameCategory(c) });
    if (t && canHide(t)) items.push({ label: "이 탭 숨기기", onClick: () => void call(() => hideTab(t)) });
    if (hiddenTabs.length) items.push({ label: "숨긴 탭 보이기", children: hiddenTabs.map((h) => ({ label: tabName(h), onClick: () => void call(() => hideTab(h, false)) })) });
    if (settings?.tabOrder.length) items.push({ label: "탭 순서 처음대로", onClick: () => void call(() => savePatch({ tabOrder: [] }), "탭 순서를 처음대로 했어요") });
    if (!t) items.push({ label: "새 카테고리…", onClick: () => newCategory() });
    items.push({ label: "탭 설정…", separatorBefore: true, onClick: () => setShowSettings(true) });
    if (c) items.push({ label: "카테고리 삭제", danger: true, deleteKey: true, separatorBefore: true, onClick: () => call(() => api!.deleteCategory(c), `'${c}' 카테고리를 지웠어요 (앱은 그대로예요)`) });
    return items;
  };

  /** 0.26.0: ✕ 버튼의 오른쪽 클릭 */
  const closeMenu = (): MenuItem[] => [
    { label: "숨기기", hint: "Esc", onClick: () => void api?.hideWindow() },
    { label: "완전히 종료", hint: "Ctrl+Q", onClick: () => void tryQuit.current() },
    { label: "✕를 누르면 완전히 종료", checked: !!settings?.closeQuits, separatorBefore: true, onClick: () => void savePatch({ closeQuits: !settings?.closeQuits }) },
  ];

  // ---------- 완전히 종료 (0.26.0) ----------
  const quitNow = async () => {
    await videoPlayer.settle().catch(() => {}); // 보던 영상의 자리
    await api?.quitApp();
  };
  const checking = useRef(false);
  /** 하던 일이 없으면 바로 종료하고, 있으면 물어본다. outside = 창 밖에서 눌렀다 (알림 아이콘·작업 표시줄) → 창을 앞으로 */
  const tryQuit = useRef<(outside?: boolean) => Promise<void>>(async () => {});
  tryQuit.current = async (outside = false) => {
    if (!api || checking.current) return;
    checking.current = true;
    try {
      const list = await whatIsOn(api, unsavedWall());
      if (!list.length) return await quitNow();
      setMenu(null);
      setQuitting(list);
      if (outside) await api.frontWindow();
    } catch (e) {
      showToast(errorText(e));
    } finally {
      checking.current = false;
    }
  };
  useEffect(() => {
    // 어느 화면에서든 (글자 칸·영상·창이 떠 있어도). 물어보는 중에 한 번 더 누르면 종료
    const onKey = (e: KeyboardEvent) => {
      if (!isQuitKey(e) || document.querySelector(".hotkey-input.recording")) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      if (e.repeat) return;
      if (quitRef.current) void quitNowRef.current();
      else void tryQuit.current();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);
  const quitNowRef = useRef(quitNow);
  quitNowRef.current = quitNow;

  // ---------- keyboard ----------
  const moveSelection = useCallback(
    (dir: "left" | "right" | "up" | "down") => {
      if (!navList.length) return;
      const idx = navList.findIndex((a) => a.id === selectedId);
      if (idx < 0) {
        setSelectedId(navList[0].id);
        return;
      }
      if (dir === "left" || dir === "right") {
        const next = Math.max(0, Math.min(navList.length - 1, idx + (dir === "right" ? 1 : -1)));
        setSelectedId(navList[next].id);
        return;
      }
      // Up/down: pick the tile in the next row whose center is closest (works across sections).
      const root = contentRef.current;
      const cur = root?.querySelector<HTMLElement>(`[data-tile-id="${CSS.escape(selectedId!)}"]`);
      if (!root || !cur) return;
      const r = cur.getBoundingClientRect();
      const cx = r.left + r.width / 2;
      let best: { id: string; dy: number; dx: number } | null = null;
      root.querySelectorAll<HTMLElement>("[data-tile-id]").forEach((el) => {
        const er = el.getBoundingClientRect();
        const dy = dir === "down" ? er.top - r.top : r.top - er.top;
        if (dy < 5) return;
        const dx = Math.abs(er.left + er.width / 2 - cx);
        if (!best || dy < best.dy - 5 || (Math.abs(dy - best.dy) <= 5 && dx < best.dx)) best = { id: el.dataset.tileId!, dy, dx };
      });
      if (best) setSelectedId((best as { id: string }).id);
    },
    [navList, selectedId],
  );

  useEffect(() => {
    if (!selectedId) return;
    contentRef.current?.querySelector(`[data-tile-id="${CSS.escape(selectedId)}"]`)?.scrollIntoView({ block: "nearest" });
  }, [selectedId]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // Block browser shortcuts that make no sense here (reload, print, find).
      if (e.key === "F5" || (e.ctrlKey && ["r", "p", "f", "j", "u"].includes(e.key.toLowerCase()))) {
        e.preventDefault();
        if (e.key === "F5") api?.rescan();
        if (e.key.toLowerCase() !== "f") return; // Ctrl+F = 파일 찾기 (아래)
      }
      if (e.isComposing) return;
      // Esc closes the top-most layer first.
      if (gameInfo || gameJob || infoSetup || infoPick || infoLog || ask || removing || unsure || packing || quitting) return; // 이 창들은 Esc·Enter 를 스스로 받는다
      if (e.key === "Escape" && (menu || prompt || folder || showSettings || showQuick)) {
        e.preventDefault();
        if (prompt) setPrompt(null);
        else if (folder) setFolder(null);
        else if (menu) setMenu(null);
        else if (showQuick) setShowQuick(false);
        else {
          setShowSettings(false);
          searchRef.current?.focus();
        }
        return;
      }
      if (menu || prompt || folder || showSettings) return;
      if (e.ctrlKey && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "f") {
        // 0.11.0: 치던 말이 있으면 파일에서도 찾기, 없으면 [파일 찾기] 화면
        if (query.trim()) setFilesOpen(true);
        else openFind("");
        return;
      }
      // 화면 안의 다른 글자 칸에서 치는 것은 그 칸의 것 (Esc만 받는다)
      const el = e.target as HTMLElement | null;
      if (e.key !== "Escape" && el !== searchRef.current && el?.closest?.("textarea, select, input:not([type=checkbox]):not([type=radio]):not([type=range])")) return;
      if (editing && (e.key === "Escape" || e.key === "Enter")) {
        e.preventDefault();
        setEditing(false); // 편집 중에는 켜지 않는다: Enter·Esc = 완료
        return;
      }
      switch (e.key) {
        case "ArrowRight":
        case "ArrowLeft":
        case "ArrowUp":
        case "ArrowDown":
          e.preventDefault();
          moveSelection(e.key.slice(5).toLowerCase() as "left" | "right" | "up" | "down");
          break;
        case "Enter": {
          const app = navList.find((a) => a.id === selectedId) ?? (query.trim() ? navList[0] : undefined);
          if (!app && query.trim() && !filesOpen) {
            e.preventDefault();
            setFilesOpen(true); // 맞는 프로그램이 없으면 Enter = 파일에서도 찾기
            return;
          }
          if (!app) return;
          e.preventDefault();
          if (e.ctrlKey) call(() => api!.openLocation(app.id));
          else launch(app, e.shiftKey && isFileTarget(app));
          break;
        }
        case DELETE_KEY: {
          // 찾기 칸에 지울 글자가 남아 있으면 글자가 먼저다
          if (e.shiftKey || e.ctrlKey || e.altKey || textFirst(searchRef.current)) return;
          const app = selectedId ? navList.find((a) => a.id === selectedId) : undefined;
          if (!app) return;
          e.preventDefault();
          askRemove(app);
          break;
        }
        case "Escape":
          e.preventDefault();
          if (query) setQuery("");
          else api?.hideWindow();
          break;
        case "Tab":
          if (e.ctrlKey || query.trim() || covered()) return;
          e.preventDefault();
          goByKey.current(e.shiftKey ? "prev" : "next");
          break;
        case ",":
          if (e.ctrlKey) {
            e.preventDefault();
            setShowSettings(true);
          }
          break;
        default:
          if (e.key.length === 1 && !e.ctrlKey && !e.altKey && document.activeElement !== searchRef.current) {
            searchRef.current?.focus();
          }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [api, menu, prompt, folder, showSettings, showQuick, gameInfo, gameJob, infoSetup, infoPick, infoLog, ask, removing, unsure, packing, quitting, editing, navList, selectedId, query, tabs, moveSelection, launch, call, filesOpen, openFind]);

  // 0.25.0: Ctrl+1~9 = 그 번째 탭, Ctrl+Tab · Ctrl+Shift+Tab = 다음 · 이전 탭. 검색하는 중이거나 글자 칸에 있어도 된다.
  // 다른 화면들의 키보다 먼저 받는다 (capture) — 위에 메뉴·창·크게 보기·영상이 떠 있으면 아무것도 안 한다.
  const goByKey = useRef<(k: number | "next" | "prev") => void>(() => {});
  goByKey.current = (k) => {
    const i = tabs.indexOf(tab);
    const to = typeof k === "number" ? tabs[k - 1] : tabs[(i + (k === "next" ? 1 : tabs.length - 1)) % tabs.length];
    if (!to) return;
    setQuery("");
    goTab(to);
  };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const k = tabKey(e);
      if (k === null || covered()) return; // 설정에서 열기 단축키를 정하는 칸도 이 키를 받아야 한다
      e.preventDefault();
      e.stopImmediatePropagation();
      goByKey.current(k);
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);

  // No browser right-click menu (except in text fields).
  useEffect(() => {
    const block = (e: MouseEvent) => {
      const t = e.target as HTMLElement;
      if (!t.closest("input, textarea")) e.preventDefault();
    };
    document.addEventListener("contextmenu", block);
    return () => document.removeEventListener("contextmenu", block);
  }, []);

  // ---------- render ----------
  if (!api || !settings) {
    return <div className="shell loading">불러오는 중…</div>;
  }

  const decorate = (a: AppView): TileDeco | undefined => {
    const g = gameOf(a);
    const onGames = tab === "games" && !query.trim();
    const run = onGames && a.kind === "game" && isRunning(a, g, running);
    const mark = onGames ? markOfApp(a) : "";
    const secs = a.kind === "game" || g ? (playSecs.get(a.id) ?? 0) : 0;
    const played = secs ? fmtPlay(secs) : "";
    if (!g && !run && !mark && !(onGames && played)) return undefined;
    const kind = g ? gameKind(g) : "";
    const w = g?.info;
    return {
      packed: g?.state === "archived",
      running: run,
      mark: markBadge(mark),
      // 정보 없는 게임만 볼 때는 까닭(후보만·못 찾음)을, 만든 곳으로 나눠 볼 때는 만든 곳 대신 형식을
      tag: !onGames || !g ? (onGames ? (subBy === "played" && played) || kind : undefined) : filterOn === "missing" ? infoStateText(g) : groupBy === "maker" && subBy === "maker" ? kind : subText(g, subBy, played),
      cover: onGames && hasCovers && w?.cover ? api.iconUrl(w.cover) : undefined,
      title: [a.name, w?.title && w.title !== a.name ? w.title : "", w?.maker, workNumber(w), kind, run ? "실행 중" : "", mark ? `분류: ${MARK_LABEL[mark]}` : "", played ? `플레이 시간 ${played}` : "", g ? stateLabel(g) : "", g?.why ? `안 되는 이유: ${g.why}` : ""].filter(Boolean).join("\n"),
    };
  };

  const gridProps = {
    iconUrl: api.iconUrl,
    selectedId,
    showNewBadge: settings.showNewBadge,
    onLaunch: (a: AppView) => launch(a),
    onContextMenu: (app: AppView, x: number, y: number) => setMenu({ app, x, y }),
    decorate,
    editing,
    onHold: () => setEditing(true),
    onRemove: askRemove,
  };

  // 0.23.0: 모아 안의 방주 [게임 관리] — 게임 목록과 창들을 게임 탭과 같이 쓴다
  const known = (a: AppView) => !a.id.startsWith("bangju:");
  const orStranger = (g: BangjuGame) => appOfGame.get(normPath(g.path)) ?? strangerApp(g);
  const gameHub: GameHub = {
    list: bjGames,
    busy: gameBusy,
    finding,
    extra: settings.watchFolders.filter((w) => w.isGame).map((w) => w.path),
    reload: loadGames,
    appOf: (g) => appOfGame.get(normPath(g.path)),
    play: (g) => {
      const a = appOfGame.get(normPath(g.path));
      if (a) void launch(a);
    },
    info: (g) => setGameInfo({ app: orStranger(g), game: g }),
    archive: (g) => (g.can_archive ? setGameJob({ mode: "archive", app: orStranger(g), game: g }) : showToast(g.why || "압축 보관할 수 없어요.")),
    unpack: (g) => setGameJob({ mode: "unpack", app: null, game: g }),
    pickWork: (g) => pickInfo(orStranger(g)),
    findInfo: (paths) => void findInfo(paths),
    showLog: () => setInfoLog(true),
    setupInfo: () => setInfoSetup({}),
    remove: (g) => setRemoving({ app: { ...orStranger(g), name: g.name }, start: "uninstall" }),
    notGame: (gs) => notGame(gs.map((g) => ({ app: appOfGame.get(normPath(g.path)), g }))),
    moved: (folders) => {
      // 하나 지울 때(afterRemove)와 같게: 손으로 넣은 앱은 스스로 빠지지 않는다
      const lost = (lib?.apps ?? []).filter((a) => a.removable && !a.fromBangju && folders.some((f) => isUnder(a.target, f) || isUnder(a.location ?? "", f)));
      void Promise.all(lost.map((a) => api.removeEntry(a.id).catch(() => {}))).then(() => api.rescan().catch(() => {}));
    },
    unsure: () => setUnsure(true),
    pack: () => setPacking(true),
  };

  const gameBar = (
    <GameBar list={bjGames} linked={bjLinked} busy={gameBusy} onReload={() => void loadGames(true)} onScan={() => void scanGames()} onUnsure={() => (bjGames?.unsure ? setUnsure(true) : void call(() => api!.bangjuOpen("games")))} onManage={() => goBangju("games")} finding={finding} onFindInfo={() => void findInfo()} onSetupInfo={() => setInfoSetup({})}>
      {bjGames?.info && allGames.length > 0 && <InfoStateBar counts={infoCounts} filter={filterOn} onFilter={setInfoFilter} onLog={() => setInfoLog(true)} />}
      {allGames.length > 0 && (
        <MarkBar
          counts={markCounts}
          filter={markOn}
          total={secsOf(playIdx.plays)}
          onFilter={setMarkFilter}
          onPlays={() => setPlayView(true)}
          onPack={bjGames?.games.length ? () => setPacking(true) : undefined}
        />
      )}
    </GameBar>
  );

  const tabLabel = (t: Tab) => tabName(t) + (t === "all" ? ` ${all.length}` : t === "games" ? ` ${allGames.length}` : "");

  const selectedApp = navList.find((a) => a.id === selectedId);

  const renderBody = () => {
    // 방주 탭은 앱 목록과 상관없이 (A단계: 모아 in 의 방주 자리)
    if (tab === "bangju" && !query.trim() && api && settings)
      return <BangjuHome api={api} settings={settings} savePatch={savePatch} onToast={showToast} shown={shown} start={bjStart} onStarted={bjStarted} back={bjBack} onMaximize={() => changeSize("maximize")} games={gameHub} />;
    if (tab === "gallery" && !query.trim()) return <GalleryView api={api} settings={settings} onSettings={setSettings} savePatch={savePatch} onToast={showToast} onMaximize={() => changeSize("maximize")} onDup={goDup} onPick={goPick} />;
    if (tab === "video" && !query.trim()) return <VideosView api={api} settings={settings} onSettings={setSettings} savePatch={savePatch} onToast={showToast} onDup={goDup} />;
    if (tab === "music" && !query.trim()) return <MusicView api={api} settings={settings} onSettings={setSettings} savePatch={savePatch} onToast={showToast} onDup={goDup} />;
    if (tab === "wallpaper" && !query.trim()) return <WallpaperView api={api} settings={settings} savePatch={savePatch} shown={shown} onToast={showToast} onSettings={() => setShowSettings(true)} />;
    if (!lib) return <div className="empty">불러오는 중…</div>;
    if (!lib.apps.length && lib.scanning)
      return (
        <div className="empty big">
          <div className="spinner" />
          컴퓨터에 설치된 프로그램을 찾고 있어요…
        </div>
      );

    if (query.trim()) {
      return (
        <>
          {results.length ? (
            <>
              <div className="section-title">검색 결과 {results.length}</div>
              <AppGrid apps={results} {...gridProps} />
            </>
          ) : (
            <div className={"empty" + (filesOpen ? " slim" : "")}>
              '{query}'와 맞는 프로그램이 없어요.
              <br />
              <span className="muted">초성(ㅋㅋㅇㅌ)이나 영어 자판으로 친 글자(zkzkdhxhr)로도 찾을 수 있어요.</span>
            </div>
          )}
          <FileHits api={api} query={query} open={filesOpen} onOpen={() => setFilesOpen(true)} onAll={() => openFind(query.trim())} onToast={showToast} />
        </>
      );
    }

    if (tab === "home") {
      return (
        <>
          {settings.wallpaperHome && (
            <WallpaperWidget
              api={api}
              shown={shown}
              onOpen={() => setTab("wallpaper")}
              onToast={showToast}
              onRemove={() => void savePatch({ wallpaperHome: false }).then(() => showToast("홈에서 뺐어요. 설정 → 바탕화면에서 다시 켤 수 있어요"))}
            />
          )}
          <div className="section-title">
            고정됨
            {pinned.length > 0 && !editing && <span className="section-hint">끌어서 순서 바꾸기 · 꾹 누르면 지우기</span>}
          </div>
          {pinned.length ? (
            <AppGrid apps={pinned} {...gridProps} onReorder={(ids) => call(() => api.reorderPins(ids))} />
          ) : (
            <div className="onboarding">
              <b>홈 화면을 꾸며 보세요</b>
              <ul>
                <li>
                  아이콘을 <b>오른쪽 클릭 → 홈에 고정</b>하면 여기에 모여요.
                </li>
                <li>
                  탐색기에서 프로그램이나 폴더를 <b>끌어다 놓으면</b> 바로 추가돼요. 위쪽 <PinIcon width={13} height={13} /> 버튼을 누르면 런처가 다른 창 위에 계속 떠 있어요.
                </li>
                <li>
                  게임·포터블 프로그램 폴더는 <b>설정 → 폴더 추가</b>로 등록해요.
                </li>
              </ul>
            </div>
          )}
          {frequent.length > 0 && (
            <>
              <div className="section-title">자주 쓰는 앱</div>
              <AppGrid apps={frequent} {...gridProps} />
            </>
          )}
          {newApps.length > 0 && (
            <>
              <div className="section-title">새로 설치됨</div>
              <AppGrid apps={newApps} {...gridProps} />
            </>
          )}
          {!pinned.length && !frequent.length && (
            <>
              <div className="section-title">{allGames.length ? "모든 앱과 게임" : "모든 앱"}</div>
              <AppGrid apps={everything} {...gridProps} />
            </>
          )}
        </>
      );
    }

    if (tab === "games" && playView)
      return (
        <PlayView
          api={api}
          log={plays}
          idx={playIdx}
          apps={lib.apps}
          gameOf={gameOf}
          on={settings.playLog}
          onTurnOn={() => void savePatch({ playLog: true })}
          onBack={() => setPlayView(false)}
          onLaunch={(a) => void launch(a)}
          onInfo={(a) => setGameInfo({ app: a, game: gameOf(a) })}
          onMark={(items, m) => void setMark(items, m)}
        />
      );

    const list = tabApps(tab);
    if (!list.length) {
      return (
        <>
        {tab === "games" && gameBar}
        <div className="empty">
          {tab === "games" && allGames.length ? (
            <>
              고른 조건에 모두 맞는 게임이 없어요.
              <br />
              <button
                className="link-btn inline"
                onClick={() => {
                  setInfoFilter("");
                  setMarkFilter("");
                  setGenre("");
                }}
              >
                모두 보기
              </button>
            </>
          ) : tab === "games" ? (
            <>
              아직 게임이 없어요.
              <br />
              <span className="muted">설정 → 게임·포터블 프로그램 폴더에서 게임 폴더를 추가하거나, 앱을 오른쪽 클릭해서 '게임 탭으로 옮기기'를 눌러 보세요.</span>
            </>
          ) : tab === "all" ? (
            <>
              아직 앱이 없어요.
              <br />
              <span className="muted">실행 파일이나 바로가기를 이 창에 끌어다 놓으면 추가돼요.</span>
            </>
          ) : (
            <>
              비어 있는 카테고리예요.
              <br />
              <span className="muted">앱을 오른쪽 클릭 → 카테고리에서 '{tab.slice(4)}'를 고르면 여기에 모여요.</span>
            </>
          )}
        </div>
        </>
      );
    }
    return (
      <>
        {tab === "games" && gameBar}
        {tab !== "games" && <SortBar sortBy={plainSort} desc={sortDesc} onChange={(by, desc) => savePatch({ sortBy: by, sortDesc: desc })} />}
        {tab === "games" ? (
          <>
            <ViewBar
              choices={[
                sortChoice({ sortBy, desc: sortDesc, onChange: (by, desc) => savePatch({ sortBy: by, sortDesc: desc }) }),
                ...(bjGames?.info
                  ? gameChoices({
                      cover: coverMode,
                      sub: subBy,
                      group: groupBy,
                      onCover: (gameCover) => savePatch({ gameCover }),
                      onSub: (gameSub) => savePatch({ gameSub }),
                      onGroup: (gameGroup) => savePatch({ gameGroup }),
                    })
                  : []),
              ]}
            />
            {bjGames?.info && groupBy === "genre" && <GenreBar genres={genres} genre={genreOn} onGenre={setGenre} />}
            {sections.map((s) => (
              <section key={s.title} className="game-section">
                {s.title && (
                  <div className="section-title">
                    {s.title} <span className="section-hint">{s.apps.length}</span>
                  </div>
                )}
                <AppGrid apps={s.apps} {...gridProps} covers={hasCovers && coverMode !== "off" ? coverMode : undefined} />
              </section>
            ))}
          </>
        ) : (
          <AppGrid apps={list} {...gridProps} />
        )}
        {tab === "all" && allGames.length > 0 && (
          <p className="elsewhere muted">
            게임 {allGames.length.toLocaleString()}개는{" "}
            <button className="link-btn inline" onClick={() => goTab("games")}>
              게임 탭
            </button>
            에 있어요.
          </p>
        )}
      </>
    );
  };

  return (
    <div className="shell">
      <header className="top" data-tauri-drag-region>
        <div className="search">
          <SearchIcon className="search-icon" />
          <input
            ref={searchRef}
            autoFocus
            value={query}
            placeholder="프로그램 검색 — 초성(ㅋㄹ)도 돼요"
            spellCheck={false}
            onChange={(e) => setQuery(e.target.value)}
          />
          {query && (
            <button className="icon-btn clear" onClick={() => setQuery("")} title="지우기">
              <CloseIcon width={16} height={16} />
            </button>
          )}
        </div>
        <button
          className={"icon-btn" + (keepOpen ? " active" : "")}
          title={keepOpen ? "항상 위에 표시 끄기" : "항상 위에 표시 (다른 창을 눌러도 런처가 맨 위에 떠 있어요)"}
          onClick={() => {
            const next = !keepOpen;
            setKeepOpen(next);
            api.setKeepOpen(next);
          }}
        >
          <PinIcon />
        </button>
        <button className={"icon-btn" + (lib?.scanning ? " spinning" : "")} title="프로그램 다시 찾기 (F5)" onClick={() => api.rescan()}>
          <RefreshIcon />
        </button>
        <button className="icon-btn" title="설정 (Ctrl+,)" onClick={() => setShowSettings(true)}>
          <GearIcon />
        </button>
        <button
          className={"icon-btn" + (showQuick ? " active" : "")}
          data-quick-toggle
          title="빠른 설정 (투명도·흐림·테마)"
          onClick={() => setShowQuick((v) => !v)}
        >
          <QuickIcon />
        </button>
        <span className="top-sep" />
        <button
          className={"icon-btn" + (winSize.tall ? " active" : "")}
          title={winSize.tall ? "세로 원래대로" : "세로로 최대화 (너비는 그대로, 위아래만 화면에 꽉 차게)"}
          onClick={() => changeSize("tall")}
        >
          <TallIcon />
        </button>
        <button
          className="icon-btn"
          title={winSize.maximized ? "원래 크기로" : "최대화 (위쪽 막대를 두 번 눌러도 돼요)"}
          onClick={() => changeSize("maximize")}
        >
          {winSize.maximized ? <RestoreIcon /> : <MaximizeIcon />}
        </button>
        <button
          className="icon-btn"
          title={settings.closeQuits ? "완전히 종료 (Ctrl+Q)\n숨기기만 하려면 Esc" : "알림 아이콘으로 숨기기 (Esc)\n완전히 종료는 Ctrl+Q나 오른쪽 클릭"}
          onClick={() => (settings.closeQuits ? void tryQuit.current() : void api.hideWindow())}
          onContextMenu={(e) => setMenu({ close: true, x: e.clientX, y: e.clientY })}
        >
          <CloseIcon />
        </button>
      </header>

      {showQuick && settings && (
        <QuickPanel settings={settings} onPreview={setSettings} save={savePatch} onClose={closeQuick} />
      )}

      {!query.trim() && (
        <TabBar
          tabs={tabs}
          now={tab}
          label={tabLabel}
          onGo={goTab}
          onOrder={(shown) => {
            // 숨긴 탭은 제자리에 두고, 보이는 탭끼리만 새 순서로
            const next = [...shown];
            void call(() => saveTabs(allTabs.map((t) => (shown.includes(t) ? next.shift()! : t))));
          }}
          onMenu={(x, y, t) => setMenu({ tab: t ?? "", x, y })}
          onNew={() => newCategory()}
          blocked={covered}
        />
      )}

      {editing && (
        <div className="edit-bar">
          <span>
            <b>편집 중</b> <span className="muted">✕를 누르면 빼거나 지울 수 있어요{tab === "home" && pinned.length > 1 && !query.trim() ? " · 고정한 앱은 끌어서 순서를 바꿔요" : ""}</span>
          </span>
          <button className="btn small primary" onClick={() => setEditing(false)}>
            완료
          </button>
        </div>
      )}

      <main
        className={"content" + ((tab === "gallery" || tab === "video" || tab === "music") && !query.trim() ? " full" : "")}
        ref={contentRef}
        onClick={(e) => {
          if (editing && !(e.target as HTMLElement).closest("[data-tile-id], button, a, input, select")) setEditing(false);
        }}
      >
        {renderBody()}
      </main>

      <PlayerBar
        api={api}
        onOpen={() => {
          setQuery("");
          setTab("music");
        }}
      />

      <VideoPlayer api={api} settings={settings} savePatch={savePatch} onToast={showToast} onMaximize={() => changeSize("maximize")} />

      <footer className="bottom" data-tauri-drag-region>
        <span>
          {selectedApp ? (
            <>
              <b>{selectedApp.name}</b> · {selectedApp.fromBangju ? "방주가 찾은 게임" : SOURCE_LABEL[selectedApp.source]}
              {(() => {
                const g = gameOf(selectedApp);
                return g ? ` · ${[gameKind(g), g.state === "archived" ? "📦 압축 보관됨" : ""].filter(Boolean).join(" · ")}` : "";
              })()}
            </>
          ) : (
            <>
              앱 {all.length.toLocaleString()}개{allGames.length > 0 && ` · 게임 ${allGames.length.toLocaleString()}개`}
            </>
          )}
          {lib?.scanning && <span className="scanning"> · 프로그램 찾는 중…</span>}
        </span>
        <span className="hints">
          {query.trim() ? (
            <>
              <kbd>Enter</kbd> 실행 <kbd>Shift+Enter</kbd> 관리자 <kbd>Ctrl+Enter</kbd> 위치 열기 <kbd>Ctrl+F</kbd> 파일
            </>
          ) : (
            <>
              <kbd>{settings.hotkey}</kbd> 열기·닫기 <kbd>Ctrl+1~9</kbd> 탭 이동 <kbd>Esc</kbd> 숨기기 <kbd>Ctrl+Q</kbd> 종료
            </>
          )}
        </span>
      </footer>

      {dropping && (
        <div className="drop-overlay">
          <DropIcon width={36} height={36} />
          <div>{dropTarget()?.title ?? "여기에 놓으면 홈에 추가돼요"}</div>
          <div className="muted">{dropTarget()?.hint ?? "폴더를 놓으면 안에 있는 프로그램을 골라서 추가할 수 있어요"}</div>
        </div>
      )}

      {menu && (
        <ContextMenu
          x={menu.x}
          y={menu.y}
          title={menu.close ? "모아 닫기" : (menu.app?.name ?? (menu.tab ? tabName(menu.tab) : "탭"))}
          items={menu.close ? closeMenu() : menu.app ? appMenu(menu.app) : tabMenu(menu.tab ?? "")}
          onClose={() => setMenu(null)}
        />
      )}

      {prompt && (
        <PromptDialog
          {...prompt}
          onCancel={() => setPrompt(null)}
          onConfirm={async (v) => {
            try {
              await prompt.onConfirm(v);
              setPrompt(null);
            } catch (e) {
              showToast(errorText(e));
            }
          }}
        />
      )}

      {folder && (
        <FolderDialog
          api={api}
          path={folder.path}
          initialIsGame={folder.isGame}
          onCancel={() => setFolder(null)}
          onDone={(n, isGame) => {
            setFolder(null);
            showToast(n ? `${n}개를 추가했어요` : "새로 추가된 항목이 없어요");
            if (n && isGame && !showSettings) setTab("games");
          }}
        />
      )}

      {showSettings && (
        <SettingsPanel
          api={api}
          settings={settings}
          categories={categories}
          hiddenApps={(lib?.apps ?? []).filter((a) => a.hidden)}
          onChange={setSettings}
          onClose={() => {
            setShowSettings(false);
            setTimeout(() => searchRef.current?.focus(), 20);
          }}
          onToast={showToast}
          onAddFolder={(path, isGame) => setFolder({ path, isGame })}
          onRenameCategory={renameCategory}
          tabs={allTabs}
          hiddenTabs={hiddenTabs}
          onTabs={(order, hidden) => void call(() => saveTabs(order, hidden))}
          onQuit={() => void tryQuit.current()}
        />
      )}

      {gameInfo && (
        <GameInfoDialog
          api={api}
          app={lib?.apps.find((a) => a.id === gameInfo.app.id) ?? gameInfo.app}
          game={gameOf(gameInfo.app) ?? gameInfo.game}
          onJapanese={known(gameInfo.app) && isFileTarget(gameInfo.app) && gameOf(gameInfo.app)?.state !== "archived" ? (on) => void setJapanese(gameInfo.app, on) : undefined}
          work={(() => {
            const g = gameOf(gameInfo.app);
            if (!g || !bjGames?.info) return null;
            return (
              <WorkInfo
                api={api}
                game={g}
                on={bjGames.info.on}
                coverMode={coverMode}
                onFind={() => void findInfo([g.path])}
                onPick={() => pickInfo(gameInfo.app)}
                onSetup={() => setInfoSetup({})}
                onToast={showToast}
              />
            );
          })()}
          play={<PlayInfo plays={playsOf(playIdx, keysOf(gameInfo.app, gameOf(gameInfo.app)))} mark={markOfApp(gameInfo.app)} onMark={(m) => markApp(gameInfo.app, m)} />}
          running={tab === "games" ? isRunning(gameInfo.app, gameInfo.game, running) : !!gameOf(gameInfo.app)?.running}
          onClose={() => setGameInfo(null)}
          onArchive={() => {
            const gi = gameInfo;
            setGameInfo(null);
            if (gi.game) setGameJob({ mode: "archive", app: gi.app, game: gi.game });
          }}
          onUnpack={(launchIt) => {
            const gi = gameInfo;
            setGameInfo(null);
            if (gi.game) setGameJob({ mode: launchIt ? "unpack_launch" : "unpack", app: gi.app, game: gi.game });
          }}
          onToast={showToast}
        />
      )}

      {gameJob && (
        <GameJobDialog
          api={api}
          mode={gameJob.mode}
          app={gameJob.app}
          game={gameJob.game}
          list={bjGames}
          onClose={(changed) => {
            setGameJob(null);
            if (changed) void loadGames(false);
          }}
          onLaunch={(a) => void api.launchApp(a.id).catch((e) => showToast(errorText(e)))}
          onToast={showToast}
        />
      )}

      {infoLog && !infoPick && !gameInfo && (
        <InfoLogDialog
          rows={allGames.flatMap((app) => {
            const game = gameOf(app);
            return game ? [{ app, game }] : [];
          })}
          filter={filterOn}
          onPick={pickInfo}
          onInfo={(app) => setGameInfo({ app, game: gameOf(app) })}
          onClose={() => setInfoLog(false)}
        />
      )}
      {infoPick && gameOf(infoPick) && <InfoPickDialog api={api} game={gameOf(infoPick)!} onClose={() => setInfoPick(null)} onToast={showToast} />}
      {infoSetup && bjGames?.info && <InfoSetupDialog info={bjGames.info} onSave={(v) => void saveInfoSetup(v)} onClose={() => setInfoSetup(null)} />}
      {packing && bjGames && (
        <PackDialog
          api={api}
          apps={allGames}
          gameOf={gameOf}
          idx={playIdx}
          log={plays}
          list={bjGames}
          onClose={(changed) => {
            setPacking(false);
            if (changed) void loadGames(false);
          }}
          onToast={showToast}
        />
      )}
      {removing && (
        <RemoveDialog
          key={removing.app.id}
          api={api}
          app={removing.app}
          game={gameOf(removing.app)}
          start={removing.start}
          onRemoveFromList={known(removing.app) ? () => void removeApp(removing.app) : undefined}
          onClose={(gone) => afterRemove(removing.app, gone)}
          onToast={showToast}
        />
      )}
      {unsure && bjGames && (
        <UnsureDialog
          api={api}
          list={bjGames.unsure ?? []}
          out={bjGames.not_games}
          onClose={(changed) => {
            setUnsure(false);
            if (changed) void loadGames(false);
          }}
          onToast={showToast}
        />
      )}
      {ask && (
        <ConfirmDialog
          {...ask}
          onClose={() => {
            setAsk(null);
            setTimeout(() => searchRef.current?.focus(), 20);
          }}
        />
      )}

      {quitting && (
        <QuitDialog
          list={quitting}
          onStay={() => setQuitting(null)}
          onHide={() => {
            setQuitting(null);
            void api.hideWindow();
          }}
          onQuit={() => void quitNow()}
        />
      )}

      {toast && <div className="toast">{toast}</div>}
    </div>
  );
}
