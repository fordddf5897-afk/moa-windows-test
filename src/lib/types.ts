// Mirrors src-tauri/src/models.rs. Keep the two files in sync.

export type Source = "startmenu" | "desktop" | "steam" | "epic" | "store" | "folder" | "manual";
export type Kind = "app" | "game";

export interface AppView {
  id: string;
  name: string;
  originalName: string;
  source: Source;
  kind: Kind;
  target: string;
  location: string | null;
  /** Absolute path of the cached icon (convert with api.iconUrl). */
  icon: string | null;
  pinned: boolean;
  pinOrder: number;
  hidden: boolean;
  categories: string[];
  launchCount: number;
  lastLaunched: number;
  /** Installed on (unix ms) for "설치한 날" sorting; 0 = unknown (always last). */
  installed: number;
  isNew: boolean;
  removable: boolean;
  /** 0.4.0: put into 게임 from 방주's game list (방주가 찾은 게임). */
  fromBangju: boolean;
  /** 0.7.0: 일본어 환경으로 켜기 (Locale Emulator / Locale Remulator) */
  japanese: boolean;
}

export interface LibrarySnapshot {
  apps: AppView[];
  categories: string[];
  scanning: boolean;
  lastScan: number;
}

export interface WatchFolder {
  path: string;
  isGame: boolean;
  depth: number;
}

export interface Settings {
  settingsVersion: number;
  hotkey: string;
  autostart: boolean;
  /** true = popup (hides when another window is clicked), false = normal window */
  hideOnBlur: boolean;
  hideAfterLaunch: boolean;
  theme: "dark" | "light";
  accent: string;
  iconSize: number;
  /** 0 (solid) to 80: how see-through the window background is */
  transparency: number;
  /** blur behind the window; "mica" works on Windows 11 only */
  backdrop: "none" | "acrylic" | "mica";
  showNewBadge: boolean;
  scanStoreApps: boolean;
  scanDesktop: boolean;
  watchFolders: WatchFolder[];
  /** Order of the 전체 / 게임 / category tabs. */
  sortBy: SortKey;
  /** Reversed order (pressing the same sort button again flips it). */
  sortDesc: boolean;
  /** 방주 folder (where `bangju\\` and run.bat's `.venv` are). */
  bangjuDir: string;
  /** 0.5.0 게임 tab: cover pictures (방주가 받아 둔 표지) */
  gameCover: GameCover;
  /** 0.5.0 게임 tab: split the list ("" = one list) */
  gameGroup: GameGroup;
  /** 0.6.0 게임 tab: small text under the name */
  gameSub: GameSub;
  /** 0.7.0: folder with LEProc.exe / LRProc.exe ("" = 모아가 C:\\AI 아래에서 찾음) */
  localeDir: string;
  /** 0.11.0: 모아에서 켠 게임을 얼마나 했는지 적기 */
  playLog: boolean;
  /** 0.17.0: folders 갤러리 / 음악 show (changed only by addMediaFolder / removeMediaFolder) */
  galleryFolders: string[];
  musicFolders: string[];
  galleryGroup: GalleryGroup;
  gallerySort: GallerySort;
  gallerySize: "s" | "m" | "l";
  /** 0.18.1: 사진만·영상만 보기도 기억한다 */
  galleryOnly: "all" | "photo" | "video";
  musicView: MusicViewKind;
  /** 0.18.0: 숨김·프로그램·게임 폴더 안도 보기 (갤러리·영상·음악) */
  mediaDeep: boolean;
  videoFolders: string[];
  videoView: "folders" | "all";
  videoSort: VideoSort;
  /** 오프닝·엔딩에서: 버튼 보이기 · 자동으로 건너뛰기 · 아무것도 안 하기 */
  videoSkip: "button" | "auto" | "off";
  /** 끝나면 다음 화를 이어서 */
  videoNext: boolean;
  /** 0.24.0: 바탕화면 변경기 폴더 (WallpaperChanger2.exe) */
  wallpaperDir: string;
  /** 0.24.0: 홈 맨 위의 바탕화면 위젯 */
  wallpaperHome: boolean;
  /** 0.24.0: 모아에서 켠 게임을 하는 동안 바탕화면 쉬기 */
  wallpaperRest: boolean;
  /** 0.25.0: 탭 순서와 숨긴 탭 ("home" · "games" · "cat:이름" …). 비어 있으면 처음 그대로 (lib/tabs.ts) */
  tabOrder: string[];
  tabsHidden: string[];
  /** 0.27.0: 완전히 종료하는 단축키 (모아 창이 앞에 있을 때만) */
  quitHotkey: string;
}

// ---- 0.24.0 바탕화면 변경기 (src-tauri/src/wallpaper.rs, 답의 모양은 그 프로그램의 wallpaper.status) ----
export interface WallHold {
  /** "user" 또는 멈춘 프로그램의 이름표 ("moa") */
  by: string;
  /** null = 모든 모니터 */
  monitor: number | null;
  kind: "pause" | "dnd";
  until: string | null;
}
export interface WallMonitor {
  index: number;
  id: string;
  width: number;
  height: number;
  /** 지금 깔린 그림 (모니터 크기 JPEG) */
  image?: string | null;
  /** 그 파일의 시각 (바뀌면 새로 읽게) */
  imageTime?: number;
  /** 원래 사진들 (경로나 인터넷 주소) */
  photos?: string[];
  /** GIF·영상을 재생하는 중 */
  animated?: boolean;
  /** 이 모니터만 멈춤 */
  held?: "pause" | "dnd" | null;
  heldUntil?: string | null;
  heldBy?: string | null;
  intervalSeconds?: number | null;
  nextChange?: string | null;
  favorite?: boolean;
}
export interface WallStatus {
  paused: boolean;
  pausedUntil: string | null;
  dnd: boolean;
  profile: string;
  busy: boolean;
  nextChange: string | null;
  monitors: WallMonitor[];
  holds: WallHold[];
}
export interface WallpaperState {
  connected: boolean;
  version: string | null;
  dir: string;
  /** 그 폴더에 바탕화면 변경기가 있는지 */
  installed: boolean;
  error: string | null;
  /** 모아가 게임 때문에 쉬게 해 둔 중 */
  resting: boolean;
  /** 0.25.0: 설정을 모아에서 고칠 수 있는지 (바탕화면 변경기 6.11.0부터) */
  canSet: boolean;
  status: WallStatus | null;
}
export type WallOrder =
  | "wallpaper.next"
  | "wallpaper.prev"
  | "photo.favorite"
  | "photo.hide"
  | "profile.list"
  | "profile.apply"
  | "window.settings"
  | "window.player"
  | WallSetOrder;

// ---- 0.25.0 바탕화면 변경기의 설정 (그 프로그램의 settings.get, SettingsJson.cs) ----
export type WallSetOrder = "settings.get" | "settings.save" | "settings.preview" | "settings.probe" | "effect.preview" | "picture.add" | "profile.save" | "profile.rename" | "profile.delete" | "plan.save" | "hidden.clear" | "file.open";
export interface WallSetMonitor {
  id: string;
  index: number;
  name: string;
  width: number;
  height: number;
  x: number;
  y: number;
  source: string;
  folder: string;
  url: string;
  orientation: string;
  order: string;
  layout: string;
  /** 0 = 자동 */
  tileCount: number;
  tileGap: number;
  fit: string;
  /** "Center" 같은 이름이나 "30,70" (가로·세로 %) */
  focus: string;
  /** "Blur" 나 "#RRGGBB" */
  background: string;
  animate: boolean;
  sound: boolean;
  /** 이 모니터만의 간격 (초). 0 = 같이 쓰는 간격 */
  ownInterval: number;
  // 0.27.0 전환 효과 (바탕화면 변경기 6.12.0+, 그 앞 버전은 보내지 않는다)
  fx?: string;
  /** "Auto" · "Left" … · "Mask:<흑백 그림>" */
  fxDir?: string;
  fxMs?: number;
  /** 무작위에서 나올 효과 ("Slide,Heart"). "" = 전부 */
  fxList?: string;
  fxOrder?: string;
  tileFx?: string;
}
export interface WallNamed {
  id: string;
  name: string;
  note?: string;
}
export interface WallEffect {
  id: string;
  name: string;
  group: string;
  /** 비어 있으면 방향이 없는 효과 */
  dirs: WallNamed[];
}
/** 고를 수 있는 전환 효과 */
export interface WallEffects {
  list: WallEffect[];
  groups: WallNamed[];
  flows: WallNamed[];
  tiles: WallNamed[];
}
/** effect.preview 의 답 */
export interface WallFrames {
  /** JPEG (base64). 없으면 message */
  frames?: string[];
  ms?: number;
  name?: string;
  /** 마지막 장면의 사진. settings.preview 에 넣으면 같은 그림 */
  seed?: number;
  index?: number;
  message?: string;
}
export interface WallSettings {
  interval: number;
  sameForAll: boolean;
  align: boolean;
  bangju: boolean;
  autoStart: boolean;
  resume: boolean;
  resumeHold: boolean;
  gpu: boolean;
  gpuVideo: boolean;
  gameOne: boolean;
  /** 여러 모니터 이어서 흐르기 (6.12.0+) */
  flow?: string;
  monitors: WallSetMonitor[];
}
export interface WallProfile {
  name: string;
  interval: string;
  saved: string;
  current: boolean;
  /** 이 프로필을 쓰는 예약 수 */
  plans: number;
}
export interface WallRule {
  /** 월 1 · 화 2 · 수 4 · 목 8 · 금 16 · 토 32 · 일 64 */
  days: number;
  /** 하루 중 몇 분째 (0~1439) */
  minute: number;
  profile: string;
  on: boolean;
}
export interface WallSetState {
  /** 이 설정을 읽은 때의 지문. 저장할 때 돌려준다 */
  rev: string;
  /** 원래 설정 창이 열려 있는지 */
  open: boolean;
  settings: WallSettings;
  /** 이 PC에서 영상을 쓸 수 있는지 */
  video: boolean;
  /** 0.27.0 고를 수 있는 전환 효과 (6.12.0+). 없으면 전환 효과는 원래 창에서 */
  effects?: WallEffects;
  favorites: number;
  hidden: number;
  profiles: WallProfile[];
  plan: { rev: string; failed: boolean; on: boolean; rules: WallRule[]; next?: string; nextProfile?: string };
  /** 저장한 뒤 알려 줄 말 (자동 실행을 등록하지 못했을 때 등) */
  note?: string;
}
export interface WallShot {
  /** JPEG (base64). 없으면 message */
  image?: string;
  photo: string;
  tiles: number;
  message?: string;
}

// ---- 0.17.0 갤러리 · 음악 (src-tauri/src/mediainfo.rs) ----
export type GalleryGroup = "month" | "folder" | "kind" | "";
export type GallerySort = "new" | "old" | "name" | "nameDown" | "size" | "sizeUp" | "kind" | "kindDown";
export type MusicViewKind = "songs" | "albums" | "artists" | "folders";
export type MediaKind = "photos" | "music" | "videos";
export type VideoSort = "name" | "nameDown" | "new" | "old" | "long" | "short" | "kind" | "kindDown";
export interface Photo {
  path: string;
  size: number;
  mtime: number;
  video: boolean;
  /** "2024-05-03T14:22:10" (the camera's clock); left out = not in the file */
  taken?: string;
  /** only in the cloud (OneDrive), not on this PC */
  cloud: boolean;
}
export interface Song {
  path: string;
  size: number;
  mtime: number;
  title: string;
  artist: string;
  album: string;
  albumArtist: string;
  track: number;
  disc: number;
  secs: number;
  cloud: boolean;
}
export interface MediaList<T> {
  items: T[];
  /** files not looked into yet */
  todo: number;
  /** folders that are not there now (unplugged drive) */
  missing: string[];
  capped: boolean;
  /** 0.18.0: hidden, program and game folders that were not looked into */
  leftOut?: number;
  /** 0.18.0: the folders changed on the way — not complete, ask again */
  stopped?: boolean;
}
/** 0.18.0: a new part of the list while the folders are still being gone through */
export interface MediaFound<T> {
  kind: MediaKind;
  items: T[];
  found: number;
  at: string;
}
export interface MediaProgress {
  kind: MediaKind;
  done: number;
  total: number;
}

// ---- 0.18.0 영상 (src-tauri/src/video.rs · videoinfo.rs) ----
export interface Video {
  path: string;
  size: number;
  mtime: number;
  /** 0 = not known */
  secs: number;
  /** 0.18.1: "h264" · "hevc" …, "" = not known */
  codec: string;
  cloud: boolean;
}
export interface VideoTrack {
  index: number;
  codec: string;
  lang: string;
  title: string;
  default: boolean;
  forced: boolean;
  about: string;
}
export interface VideoInfo {
  secs: number;
  container: string;
  picture: { codec: string; pix: string; w: number; h: number; hdr: boolean } | null;
  audio: VideoTrack[];
  subs: VideoTrack[];
  chapters: { from: number; to: number; title: string }[];
}
export type Span = [from: number, to: number];
/** What is remembered of one video (videos.json "files", key = name|size, so moving the file keeps it) */
export interface FileNote {
  path: string;
  /** where it was left, seconds */
  pos: number;
  secs: number;
  /** last watched, unix ms */
  at: number;
  /** watched to the end (or marked so) */
  done?: boolean;
  /** opening / ending. null = looked for, there is none. left out = not looked for yet */
  op?: Span | null;
  ed?: Span | null;
  /** who said so: the sound, a chapter of the video, the person */
  by?: "sound" | "chapter" | "me";
  /** 0.18.2: looked for with this way of picking the episodes to compare (videoPlayer LOOKED) */
  look?: number;
}
/** … and of one folder ("folders", key = its path in small letters) */
export interface FolderNote {
  /** sound track and subtitle picked last, used for the next episode too */
  audio?: { lang: string; index: number };
  /** "off" · "auto" */
  sub?: "off" | "auto";
  delay?: number;
  /** an opening / ending the person marked in one episode: the others are searched for the same sound */
  op?: { path: string; from: number; to: number };
  ed?: { path: string; from: number; to: number };
}
export interface VideoNotes {
  files: Record<string, FileNote>;
  folders: Record<string, FolderNote>;
}

/** 0.7.0: where the two tools are (null = not on this PC) */
export interface LocaleTools {
  emulator: string | null;
  remulator: string | null;
}

export type GameCover = "show" | "blur" | "off";
/** 만든 곳 · 작품 번호 · 원래 제목 · 형식(엔진) · 플레이 시간(0.12.0) */
export type GameSub = "maker" | "code" | "title" | "kind" | "played";
export type GameGroup = "" | "maker" | "genre" | "year" | "kind" | "mark";

/** played (0.12.0) = 게임 탭에서만 */
export type SortKey = "name" | "installed" | "launches" | "recent" | "played";

export interface FolderCandidate {
  path: string;
  name: string;
  suggested: boolean;
  size: number;
  /** Last modified (unix ms), 0 = unknown */
  modified: number;
  alreadyAdded: boolean;
}

export interface NewEntry {
  path: string;
  name: string;
}

export interface DropResult {
  added: number;
  folders: string[];
  skipped: string[];
}

export interface AppInfo {
  version: string;
  dataDir: string;
  hotkeyError: string | null;
}

/** Window-size buttons. tall = fills the screen top to bottom ("세로로 최대화"). */
export interface WindowSize {
  maximized: boolean;
  tall: boolean;
}

/** "get" only reads; the others toggle that state. */
export type WindowSizeAction = "get" | "maximize" | "tall";

export type DragDropEvent =
  | { type: "enter" | "over" }
  | { type: "leave" }
  | { type: "drop"; paths: string[] };

// ---------- 방주 (A단계) — mirrors BangjuStatus in models.rs ----------

/** One order on 방주's hello menu card (연결 규칙 v1). */
export interface BangjuMenuItem {
  cmd: string;
  title: string;
  long: boolean;
  /** none = only reads; files / system = changes things (needs the person's OK first) */
  changes: "none" | "files" | "system";
  args?: Record<string, string>;
  /** long orders only (방주 1.4.0~): false = cannot be stopped halfway (되돌리기·휴지통으로) */
  cancel?: boolean;
  /** 방주 1.5.0~: "person" = only a person may order this (영구 삭제) — never an AI tool */
  who?: string;
}

export interface BangjuStatus {
  connected: boolean;
  version: string | null;
  window: boolean;
  pid: number | null;
  menu: BangjuMenuItem[];
  dir: string;
  installed: boolean;
  error: string | null;
  jobs: number;
}

/** 진동벨 from 방주: job.progress / job.done / job.failed / changed. */
export interface BangjuEvent {
  event: string;
  job?: string;
  cmd?: string;
  title?: string;
  done?: number;
  total?: number;
  text?: string;
  /** 방주 1.9.0~: step of the job (programs.remove: ask → run → left) */
  phase?: string;
  /** 방주 1.10.0~: what the job is about (usage.scan: the folder) */
  about?: string;
  result?: unknown;
  /** reason (방주 1.5.0~): short why, to pick the next step (exists · no_dir · blocked · no_7zip …) */
  error?: { code: string; message: string; reason?: string };
  what?: string;
  /** what = "window" (방주 1.4.0~): is 방주's window open now */
  window?: boolean;
}

// ---------- 방주 [기록] (A단계 2단계, 방주 1.4.0 history.*) ----------

/** Where a file is now (방주 core.journal.place_of). */
export type HistoryPlace = "held" | "bin" | "purged" | "renamed" | "moved_out" | "restored" | "missing" | "failed";

export interface HistoryBatch {
  id: string;
  /** "2026-12-19T14:02:11" (PC local time) */
  created: string;
  kind: string;
  title: string;
  status: string;
  files: number;
  size: number;
  places: Partial<Record<HistoryPlace, { count: number; size: number }>>;
  /** held files the person took back out of the recycle bin (never sent again by itself) */
  kept: number;
  age_days: number;
  /** 방주 1.5.1: which 방주 screen did it (중복 파일 · 게임 관리 · …) = the folder name inside 보관함 */
  screen?: string;
}

export interface HistoryList {
  items: HistoryBatch[];
  total_batches: number;
  held_by_drive: Record<string, number>;
  retention_days: number;
  auto_recycle: boolean;
  quarantine_name: string;
}

export interface HistoryItem {
  id: number;
  name: string;
  src: string;
  dst: string;
  size: number;
  place: HistoryPlace;
  keep: boolean;
  note: string;
  registry: boolean;
  extra: string;
}

export interface HistoryItems {
  batch: string;
  offset: number;
  total: number;
  items: HistoryItem[];
}

/** history.restore / history.recycle / history.purge result (job.done). */
export interface HistoryOpResult {
  asked: number;
  ok: number;
  bytes: number;
  failed: { path: string; why: string }[];
  failed_count: number;
  notes: { path: string; why: string }[];
  notes_count: number;
  /** history.purge (방주 1.5.0): true = the person pressed [취소] in 방주's own window (nothing deleted) */
  declined?: boolean;
  why?: string;
}

// ---------- 방주 게임 (A단계 3단계, 방주 1.5.0 games.*) ----------

/** Where a game keeps its saves (방주 core.gamesaves). */
export interface SavePlace {
  path: string;
  /** 게임 폴더 안 · 문서\My Games · AppData\LocalLow · Steam userdata · 레지스트리 … */
  where: string;
  how: string;
  sure: "확실" | "아마";
  size: number;
  files: number;
  /** unix seconds, 0 = unknown */
  mtime: number;
  registry: boolean;
}

export interface GameArchive {
  archive: string;
  name: string;
  path: string;
  exe: string;
  size: number;
  files: number;
  archive_size: number;
  archived: string;
  updated: string;
  unpacked: boolean;
  saves_outside: string[];
}

/** One row of games.list. */
export interface BangjuGame {
  /** the game folder */
  path: string;
  name: string;
  folder: string;
  engine: string;
  /** 스팀 … ("" = unknown) */
  platform: string;
  exe: string;
  size: number;
  files: number;
  /** "2026-12-20T14:02:11" or null */
  last_save: string | null;
  installer: string;
  steam_appid: string;
  steam_managed: boolean;
  saves: SavePlace[];
  /** folder = 그대로 · archived = 📦 압축 보관됨 (폴더 없음) · unpacked = 풀려 있음 (압축본도 있음) */
  state: "folder" | "archived" | "unpacked";
  archive: GameArchive | null;
  running: boolean;
  can_archive: boolean;
  /** why it cannot be archived ("" = it can, or it is archived already) */
  why: string;
  can_unpack: boolean;
  // ---- 방주 1.6.0: 인터넷에서 찾은 작품 정보 (games.info.*) ----
  info?: GameWork | null;
  /** found = by number or picked · maybe = by title (please check) · pick = candidates only · none · "" = not looked yet */
  info_state?: "found" | "maybe" | "pick" | "none" | "";
  /** RJ… found in the folder name ("" = none) */
  code?: string;
  /** browser searches (한국어·일본어·영어); 방주 and Moa never read the results */
  web?: { lang: string; label: string; url: string }[];
  candidates?: GameCandidate[];
  /** 방주 1.7.0: when it looked, and what it asked where ("DLsite 번호 RJ…", "Steam 제목 '…'") */
  info_log?: { when: string; asked: string[] };
}

/** One work 방주 found on DLsite / Steam / VNDB (or "own" = only the person's own cover). */
export interface GameWork {
  site: "dlsite" | "steam" | "vndb" | "own";
  site_name: string;
  id: string;
  title: string;
  maker: string;
  genres: string[];
  /** "2024-07-01" (or part of it), "" = unknown */
  date: string;
  /** "all" | "15" | "18" | "" */
  age: string;
  url: string;
  sure: "number" | "title" | "person";
  /** full path of the cover file, "" = none */
  cover: string;
}

export interface GameCandidate {
  site: string;
  id: string;
  title: string;
  maker?: string;
  date?: string;
  url?: string;
}

/** 방주 1.6.0: options + how many games have what. */
export interface GameInfoSummary {
  on: boolean;
  adult: boolean;
  cover: boolean;
  /** 방주 1.7.0: covers also used as the Explorer folder picture (missing = older 방주) */
  folder?: boolean;
  found: number;
  maybe: number;
  pick: number;
  none: number;
  todo: number;
}

export interface BangjuGameList {
  games: BangjuGame[];
  scanned: string | null;
  roots: string[];
  archive_dir: string;
  /** bytes free where the archives go, -1 = unknown */
  archive_free: number;
  archive_level: string;
  /** 방주 1.5.1: where the game folder goes after packing (last choice). hold = 보관함, bin = 휴지통 */
  archive_after?: "hold" | "bin";
  /** 방주 1.5.1: folders with an exe that do not look like a game (left out of the list) */
  unsure_count?: number;
  /** 방주 1.5.1: those folders (0.8.0: shown inside Moa) */
  unsure?: UnsureFolder[];
  /** 방주 1.5.1: folders the person marked 게임이 아니에요 */
  not_games?: string[];
  /** 방주 1.6.0: 인터넷 게임 정보 (missing = older 방주) */
  info?: GameInfoSummary;
  seven_zip: boolean;
  running_checked: boolean;
  /** added by Moa when it saved the list (unix ms) */
  received?: number;
}

export interface UnsureFolder {
  path: string;
  exe: string;
  why: string;
}

// ---------- 지우기 · PC 상태 (A단계 4단계, 방주 1.9.0) ----------

/** One match of programs.find (설치 목록의 프로그램). */
export interface FoundProgram {
  key: string;
  name: string;
  version: string;
  publisher: string;
  install_dir: string;
  size: number;
  install_date: string;
  tags: string[];
  notes: string[];
  /** "" | caution | block — anything but "" is removed in 방주's window only */
  protect: string;
  can_remove: boolean;
  /** folder = the file is inside its install folder · name · msi */
  how: string;
  /** false = the person must say it is the right one */
  sure: boolean;
}

/** programs.list row (0.16.0, 방주 1.17.0). */
export interface ProgramRow extends FoundProgram {
  scope: "64" | "32" | "user";
  /** updates and Windows components: shown only when asked */
  hidden: boolean;
  /** the file that holds its icon ("" = none) */
  icon: string;
  /** the program is already gone, only its name is left in Windows' list */
  stale: boolean;
  /** 방주 found a game in its folder */
  game: boolean;
}
export interface ProgramList {
  rows: ProgramRow[];
  admin: boolean;
  show_hidden: boolean;
  /** programs.dirs would find more install folders */
  more: boolean;
}
/** programs.info */
export interface ProgramInfo extends FoundProgram {
  scope_label: string;
  msi: boolean;
  command: string;
  hidden: boolean;
  games: string[];
  dir_exists: boolean;
  stale: boolean;
  stale_why: string[];
}
/** programs.orphans */
export interface OrphanRow {
  id: number;
  name: string;
  path: string;
  area: string;
  size: number;
  files: number;
  /** seconds since 1970, 0 = unknown */
  mtime: number;
  has_exe: boolean;
  save_hint: string;
  notes: string[];
  /** block = 방주 will not move it */
  level: "ok" | "caution" | "danger" | "block";
  reasons: string[];
  needs_admin: boolean;
}
export interface OrphanList {
  token: string;
  admin: boolean;
  items: OrphanRow[];
}
/** programs.traces */
export interface TraceRow {
  id: number;
  path: string;
  keys: string[];
  what: string;
  what_label: string;
  name: string;
  confidence: "high" | "medium" | "low";
  confidence_label: string;
  reason: string;
  /** game settings, maybe saves */
  save: boolean;
  needs_admin: boolean;
  checked: boolean;
}
export interface TraceList {
  token: string;
  admin: boolean;
  /** searched everywhere (no name) */
  whole: boolean;
  alive: string[];
  skipped: string[];
  items: TraceRow[];
}
/** programs.clean · programs.forget */
export interface CleanResult {
  batch: string;
  ok: number;
  bytes?: number;
  /** ids that are gone now */
  done?: number[];
  failed: { path: string; why: string }[];
  failed_count: number;
  admin: boolean;
}

export interface Leftover {
  id: number;
  kind: "dir" | "file" | "shortcut" | "regkey" | "regvalue";
  path: string;
  confidence: "high" | "medium" | "low";
  confidence_label: string;
  reason: string;
  size: number;
  save_hint: boolean;
  needs_admin: boolean;
  checked: boolean;
}

/** programs.remove result. */
export interface ProgramRemoveResult {
  key: string;
  name: string;
  /** removed · still · skipped · failed · declined ("cleaned" = Moa's own, after programs.clean) */
  status: string;
  message: string;
  declined: boolean;
  admin: boolean;
  /** picks the leftovers for programs.clean ("" = none found) */
  token: string;
  leftovers: Leftover[];
  still: { reasons: string[]; stale: boolean; needs_admin: boolean } | null;
  /** 0.16.0: one line per program (several at once) */
  programs?: { key: string; name: string; status: string; message: string; still: { reasons: string[]; stale: boolean; needs_admin: boolean } | null }[];
  /** added by Moa: what programs.clean could not take away */
  failed?: { path: string; why: string }[];
}

/** games.remove_info: what would move. block = the folder must not just be moved. */
export interface GameRemoveInfo {
  path: string;
  exists: boolean;
  block: { reason: "steam" | "epic" | "installed" | "running"; text: string; appid?: string; key?: string; name?: string } | null;
  shortcuts: string[];
  backup_dir: string;
  archive: string;
  archive_size: number;
}

// ---------- 0.23.0 게임 관리 (방주 1.23.0 games.options·compare·hold_archives·remove_many·backup) ----------

export interface GameOptions {
  folders: { path: string; there: boolean }[];
  /** 세이브 백업을 두는 곳 */
  backup_dir: string;
  /** 비교해 둔 것의 번호 ("" = 없음) */
  compare: string;
}
/** full = 다 풀려 있음 · almost = 거의 다 풀림 · partial = 일부만 풀림 · none = 풀린 폴더 없음 */
export type ZipState = "full" | "almost" | "partial" | "none";
export interface ZipRow {
  n: number;
  path: string;
  size: number;
  mtime: string | null;
  status: ZipState;
  matched: number;
  total: number;
  /** 용량으로 본 풀린 정도 (%) */
  percent: number;
  /** 풀린 폴더 ("" = 없음) */
  folder: string;
  /** 게임 압축파일인지 */
  game: boolean;
  engine: string;
  note: string;
  encoding: string;
  /** 풀린 폴더에 없거나 크기가 다른 파일 (일부) */
  missing: string[];
}
export interface TwinSide {
  path: string;
  name: string;
  folder: string;
  size: number;
  last_save: string | null;
  exe: string;
}
/** 거의 같은 게임 폴더 두 개 */
export interface TwinRow {
  n: number;
  similarity: number;
  same: number;
  changed: number;
  only_a: number;
  only_b: number;
  examples: string[];
  sides: [TwinSide, TwinSide];
}
export interface GameCompare {
  /** "" = 아직 비교하지 않음 */
  scan: string;
  when: string | null;
  notes: string[];
  total: number;
  archives: ZipRow[];
  next: number;
  pairs: TwinRow[];
}
export interface GameScanDone {
  items?: { name: string }[];
  total_items?: number;
  result_id?: string;
  missing_roots: string[];
  errors: string[];
}
export interface ZipHoldDone {
  batch: string;
  ok: number;
  bytes: number;
  asked: number;
  failed: { path: string; why: string }[];
  failed_count: number;
}
/** games.remove_info 에 paths 를 보냈을 때의 한 줄 */
export interface GameRemoveRow {
  path: string;
  name: string;
  size: number;
  save_files: number;
  /** 지울 수 없는 이유 (Steam·Epic·설치한 게임·실행 중 …) */
  block: { reason: string; text: string } | null;
  installer: string;
  archive: string;
  shortcuts: number;
}
export interface GamesRemoved {
  batches: string[];
  ok: number;
  bytes: number;
  saves: number;
  backup_dir: string;
  asked: number;
  failed: { path: string; why: string }[];
  failed_count: number;
  stopped: boolean;
  moved: string[];
}
export interface GameBackups {
  dir: string;
  items: { path: string; name: string; zip: string; saves: number; why: string }[];
}

export interface PcAlert {
  key: string;
  level: "warn" | "danger";
  title: string;
  text: string;
  /** usage = 용량 보기, else 작업 관리 (방주 1.9.0) */
  action?: string;
}

/** health.status */
export interface PcHealth {
  memory: { total: number; used: number; available: number; used_pct: number; commit_pct: number };
  cpu_pct: number;
  disk: { drive: string; free: number; total: number };
  gpus: { name: string; temp: number | null; mem_used: number; mem_total: number; load: number | null }[];
  /** source (방주 1.11.0~): Core Temp · LibreHardwareMonitor */
  cpu_temp: { name: string; temp: number; source?: string } | null;
  alerts: PcAlert[];
  /** 방주 1.9.0: biggest memory users */
  top?: { name: string; mem: number; cpu: number; count: number; hung: boolean; exe: string }[];
  /** false = 방주's task-manager part (psutil) is missing: no CPU, no program list */
  psutil?: boolean;
}

// ---------- 방주 [용량 보기] (0.9.0, 방주 1.10.0 usage.*) ----------
export type UsageKind = "video" | "image" | "audio" | "archive" | "document" | "program" | "game" | "other";

/** What 방주 counted last time for one drive or folder. */
export interface UsageSaved {
  scanned_at: string | null;
  seconds: number;
  engine: "everything" | "disk";
  size: number;
  files: number;
  dirs: number;
}

export interface UsageDrive {
  path: string;
  label: string;
  total: number;
  used: number;
  free: number;
  saved: UsageSaved | null;
}

/** usage.places */
export interface UsagePlaces {
  drives: UsageDrive[];
  folders: { path: string; saved: UsageSaved | null }[];
  last: string;
}

export interface UsageDirRow {
  type: "dir";
  id: number;
  name: string;
  path: string;
  size: number;
  files: number;
  dirs: number;
  mtime: string | null;
  engine: string;
  error: string;
  /** [kind, bytes, files], big first */
  kinds: [UsageKind, number, number][];
}

export interface UsageFileRow {
  type: "file";
  name: string;
  path: string;
  size: number;
  kind: UsageKind;
  mtime: string | null;
  /** usage.big only: folder number, and its place below the folder asked about */
  dir?: number;
  folder?: string;
}

/** usage.dir */
export interface UsageDir {
  root: string;
  stamp: string;
  scanned_at: string | null;
  seconds: number;
  engine: "everything" | "disk";
  errors: number;
  cloud_files: number;
  cloud_bytes: number;
  drive: { total: number; used: number } | null;
  dir: UsageDirRow & { place: { title: string; desc: string } | null };
  trail: { id: number; name: string; path: string }[];
  rows: (UsageDirRow | UsageFileRow)[];
  hidden: { count: number; size: number };
  /** 방주 1.11.0~: 이 결과에서 보관함으로 옮겨서 뺀 것 */
  held?: { count: number; size: number };
}

/** usage.hold_check · usage.hold (방주 1.11.0) */
export type HoldLevel = "ok" | "caution" | "danger" | "block";
export interface UsageHoldItem {
  path: string;
  name: string;
  type: "dir" | "file";
  size: number;
  files: number;
  level: HoldLevel;
  reasons: string[];
  /** 0.11.0 (파일 찾기): 폴더가 커서 다 세지 못했다 — size 이상 */
  partial?: boolean;
}
export interface UsageHoldCheck {
  items: UsageHoldItem[];
  missing: string[];
  quarantine: string[];
  retention_days: number;
}
export interface UsageHoldResult {
  batch: string;
  ok: number;
  bytes: number;
  moved: string[];
  failed: { path: string; why: string }[];
  skipped: { path: string; why: string }[];
  stopped: boolean;
}

/** Things 방주's window can start with one folder (방주 1.10.0 show action). */
export type FolderAction = "dup" | "unwrap-in" | "junk" | "photos" | "usage";

/** 0.11.0: things 방주's window can take over from 파일 찾기 (방주 1.12.0 show action). */
export type ShowAction = "rename" | "convert" | "archive" | "search";

/** 0.12.0 분류: 하고 싶은 것 · 하는 중 · 다 한 것 · 그만둔 것 (marks.rs) */
export type GameMark = "want" | "playing" | "done" | "dropped";

/** 한 번 한 것 (playtime.jsonl 한 줄, playtime.rs Play) */
export interface Play {
  /** "dlsite:RJ…" · "steam:…" · "folder:<폴더>" · "file:<실행 파일>" */
  game: string;
  name: string;
  folder: string;
  /** 모아 목록의 id */
  app: string;
  /** unix ms */
  start: number;
  end: number;
  /** 실제로 한 시간 (잠든 시간은 뺀 것) */
  secs: number;
  /** 화면에서 붙임: 지금 하고 있는 것 */
  live?: boolean;
}

/** play_log */
export interface PlayLog {
  plays: Play[];
  playing: Play[];
  marks: Record<string, { mark: GameMark; name: string; at: number }>;
}

/** 0.11.0: 설정에 보이는 요약 */
export interface PlaySummary {
  count: number;
  secs: number;
  /** 지금 하고 있는 게임 이름 */
  playing: string[];
}

// ---------- 0.12.0 이름 바꾸기 (방주 1.13.0 rename.*) ----------

export type RenameOrder = "added" | "name" | "mtime" | "taken" | "size";
export type RenameStatus = "ok" | "same" | "conflict" | "bad";
export interface RenameItem {
  path: string;
  dir: boolean;
}
/** 쓰는 것만 보낸다 (방주 core/renamer.py Options 와 같은 이름) */
export interface RenameOptions {
  find?: string;
  replace?: string;
  regex?: boolean;
  match_case?: boolean;
  cut_front?: number;
  cut_back?: number;
  strip_brackets?: boolean;
  tidy_spaces?: boolean;
  case?: "lower" | "upper" | "title";
  date_mode?: "modified" | "taken";
  date_format?: string;
  date_pos?: "front" | "back" | "replace";
  date_sep?: string;
  number?: boolean;
  number_pos?: "front" | "back" | "replace";
  number_start?: number;
  number_step?: number;
  number_digits?: number;
  number_sep?: string;
  prefix?: string;
  suffix?: string;
  ext_mode?: "lower" | "upper" | "set" | "remove";
  ext_value?: string;
}
export interface RenamePreview {
  /** [보낸 paths 에서 몇 번째, 새 이름, 상태, 메모, 폴더인지, 알려 줄 것] — 번호 매기는 순서대로 */
  rows: [number, string, RenameStatus, string, boolean, string][];
  counts: Record<RenameStatus, number>;
  /** 프로그램·게임의 것이라 바꾸면 안 켜질 수 있는 것 */
  warned: number;
  digest: string;
}
export interface RenameResult {
  batch: string;
  ok: number;
  asked: number;
  failed: { path: string; why: string }[];
  failed_count: number;
  /** 보낸 순서 그대로 지금 경로 */
  paths: string[];
}

// ---------- 0.13.0 파일 변환 (방주 1.14.0 convert.*) ----------

export type ConvertKind = "image" | "video" | "audio";
export interface ConvertItem {
  path: string;
  kind: ConvertKind;
  size: number;
}
/** [값, 보이는 이름] — 방주가 준다 (이름을 두 군데에 적지 않게) */
export type Choice = [string, string];
export interface ConvertTools {
  choices: {
    image_formats: Choice[];
    image_sizes: Choice[];
    media_presets: Choice[];
    media_sizes: Choice[];
    qualities: Choice[];
    upscalers: Choice[];
    audio_rules: Choice[];
    denoises: Choice[];
    /** 다시 압축하는 형식 (화질·화면 크기·그래픽카드를 고를 수 있다) */
    encodes: string[];
    /** 소리만 담는 형식 */
    audio_only: string[];
  };
  /** "" = 없음 · pc = PC에 깔린 것 · part = 방주 부품 */
  ffmpeg: "" | "pc" | "part";
  nvenc: boolean;
  /** AI 확대 프로그램 경로 ("" = 없음) */
  ai: string;
  ai_dir: string;
  ai_page: string;
}
export interface ConvertInfo {
  desc: string;
  sounds: number;
  langs: string[];
}
export interface ConvertImage {
  format: string;
  quality: number;
  size: string;
  exif: boolean;
}
export interface ConvertMedia {
  preset: string;
  quality: string;
  size: string;
  gpu: boolean;
  audio: string;
  audio_lang: string;
  denoise: string;
}
export interface ConvertStatus {
  /** "" = 아직 한 적이 없다 */
  job: string;
  state: "run" | "done" | "stopped" | "failed";
  total: number;
  at: number;
  frac: number;
  /** [몇 번째, 성공, 새 파일, 용량, 원본의 %, 메모] */
  rows: [number, boolean, string, number | null, number | null, string][];
  /** 원본을 어떻게 했는지 */
  note: string;
  /** 원본을 옮긴 작업 ([기록]) */
  batch: string;
  /** 보관함으로 옮긴 원본 (몇 번째) */
  moved: number[];
  paths?: string[];
}
export interface ConvertDetails {
  /** [항목, 원본, 새 파일, 다른지] */
  rows: [string, string, string, boolean][];
  /** 담을 소리(앞의 keep 개, 맨 앞이 기본)와 안 담을 소리 */
  tracks: { index: number; label: string }[];
  keep: number;
  text: string;
}

// ---------- 0.15.0 작업 관리 (방주 1.16.0 tasks.*) ----------

export type TaskSafety = "core" | "windows" | "app" | "self" | "unknown";
export interface TaskRow {
  key: string;
  name: string;
  /** 실행 파일 이름 · 전체 경로 (권한이 없으면 "") */
  exe: string;
  path: string;
  desc: string;
  safety: TaskSafety;
  mem: number;
  cpu: number;
  count: number;
  windows: number;
  hung: boolean;
  /** '필요 없음' 표시 (방주 설정) */
  unneeded: boolean;
  /** 시작할 때 켜지는지 ("" = 등록된 것이 없다) */
  startup: "on" | "off" | "";
  /** 끝내지 않는 이유 ("" = 끝낼 수 있다) */
  lock: string;
  /** 0.16.0 (방주 1.17.0): app = a window is up · back = background · windows = Windows' own */
  kind?: "app" | "back" | "windows";
}
export interface TaskList {
  memory: { total: number; used: number; used_pct: number; cpu_pct: number };
  rows: TaskRow[];
  /** 안전도 → [이름, 설명] */
  safety: Record<TaskSafety, [string, string]>;
}
export interface TaskInfo {
  key: string;
  name: string;
  company: string;
  file_desc: string;
  path: string;
  count: number;
  safety_text: string;
  procs: { pid: number; title: string; name: string; mem: number; cpu: number; hung: boolean; cmd: string }[];
}
/** tasks.end · tasks.kill */
export interface TaskEnd {
  closed: string[];
  failed: { key: string; name: string; why: string }[];
  again: string[];
  again_text: string;
  /** 닫기를 보냈는데 아직 안 꺼진 것 → 강제로 끝낼지 다시 묻는다 */
  left: { key: string; name: string }[];
  blocked: { name: string; why: string }[];
  admin: boolean;
}
export interface StartupRow {
  id: string;
  name: string;
  desc: string;
  path: string;
  command: string;
  where: string;
  on: boolean;
  running: boolean;
  /** 방주가 껐는데 그 프로그램이 스스로 다시 켰다 */
  again: boolean;
  lock: "" | "admin" | "policy";
}

// ---------- 0.14.0 찌꺼기·깨진 파일 (방주 1.15.0 junk.*) ----------

export type JunkKind = "empty_dir" | "zero" | "partial" | "wrong_ext" | "broken_image" | "broken_archive" | "broken_video";
export interface JunkOptions {
  folders: string[];
  kinds: JunkKind[];
  partial_days: number;
  /** [이름, 보이는 글, 오래 걸리는지] */
  choices: [JunkKind, string, boolean][];
  seven_zip: boolean;
  ffmpeg: boolean;
  /** 마지막으로 찾은 것 (방주가 켜져 있는 동안) */
  last: { scan: string; state: JunkState } | null;
}
export type JunkState = "run" | "done" | "stopped" | "failed";
/** [번호, 종류, 경로, 폴더인지, 크기, 바뀐 때, 메모, 확실한지, 고친 이름] */
export type JunkRaw = [number, JunkKind, string, boolean, number, string | null, string, boolean, string];
export interface JunkAbout {
  dirs: number;
  files: number;
  images: number;
  archives: number;
  videos: number;
  /** 암호가 걸려 확인하지 못한 압축파일 */
  locked: number;
  skipped: number;
  skipped_dirs: { path: string; why: string }[];
  notes: string[];
  errors: number;
}
export interface JunkResult {
  /** "" = 아직 찾은 적이 없다 */
  scan: string;
  state: JunkState;
  folders: string[];
  kinds: JunkKind[];
  about: JunkAbout;
  total: number;
  rows: JunkRaw[];
}
/** junk.hold · junk.fix */
export interface JunkDone {
  batch: string;
  ok: number;
  bytes?: number;
  asked: number;
  failed: { path: string; why: string }[];
  failed_count: number;
}

// ---------- 0.21.0 하위 폴더 풀기 (방주 1.21.0 unwrap.*) ----------

/** one = 한 단계만, flat = 파일만 모두 */
export type UnwrapMode = "one" | "flat";
export interface UnwrapOptions {
  /** 마지막에 본 폴더 ("" = 없음) */
  folder: string;
  /** 처음이면 권할 폴더 (다운로드) */
  suggest: string;
  mode: UnwrapMode;
  /** [이름, 보이는 글, 설명] */
  modes: [UnwrapMode, string, string][];
}
/** [번호, 이름, 경로, 파일 수, 폴더 수, 크기, 바뀐 때, 한 단계만 꺼낼 때 수, 파일만 꺼낼 때 수(-1 = 읽지 않음), 방식마다 [등급, 이유들]] */
export type UnwrapRaw = [number, string, string, number, number, number, string | null, number, number, Record<UnwrapMode, [HoldLevel, string[]]>];
export interface UnwrapList {
  scan: string;
  folder: string;
  /** 무엇까지 읽었는지: flat 이면 한 단계만으로도 볼 수 있다 */
  mode: UnwrapMode;
  /** 목록에 넣지 않은 하위 폴더 (숨김·바로가기·손대지 않을 폴더 등) */
  skipped: { path: string; why: string }[];
  skipped_count: number;
  errors: number;
  items: UnwrapRaw[];
  total_items?: number;
  result_id?: string;
}
/** [안에서의 경로, 폴더인지, 크기, 새 이름("" = 고르지 않음), ""·same(폴더와 이름이 같음)·new(겹쳐서 바뀜)] */
export type UnwrapKid = [string, boolean, number, string, "" | "same" | "new"];
export interface UnwrapPreview {
  /** 다시 읽어야 한다 (이때 나머지는 없다) */
  again?: "stale" | "deep";
  folders: number;
  moves: number;
  bytes: number;
  renamed: number;
  open: Record<string, { total: number; rows: UnwrapKid[] }>;
}
export interface UnwrapDone {
  batch: string;
  /** 꺼낸 파일·폴더 수 */
  ok: number;
  bytes: number;
  /** 다 풀어서 보관함으로 간 폴더 수 */
  folders: number;
  asked: number;
  renamed: number;
  failed: { path: string; why: string }[];
  failed_count: number;
  /** 남겨 둔 하위 폴더와 이유 */
  left: { path: string; why: string }[];
  left_count: number;
}

// ---------- 0.22.0 자동 분류 (방주 1.22.0 rules.*) ----------

/** 분류 기준 하나. 위에서부터 차례로 보고, 처음 맞는 것 하나만 쓴다. */
export interface SortRule {
  name: string;
  enabled: boolean;
  /** 파일 종류 ("" = 상관없음) */
  kind: string;
  ext: string[];
  name_contains: string[];
  older_than_days: number;
  min_size_mb: number;
  /** move = move_to 폴더로, quarantine = 보관함으로 */
  action: "move" | "quarantine";
  /** {year} {month} {day} 를 넣을 수 있다 */
  move_to: string;
  /** 사진은 찍은 날짜로 */
  by_taken: boolean;
  /** 방주가 글로 적어 준 조건과 할 일 */
  when: string;
  does: string;
}
export interface SortSource {
  path: string;
  subfolders: boolean;
  /** 지금 있는 폴더인지 */
  there: boolean;
}
/** 하루 한 번 자동 분류 (윈도우 작업 스케줄러) */
export interface SortAuto {
  available: boolean;
  registered: boolean;
  time: string;
  /** 한 번에 최대. 넘으면 하나도 옮기지 않고 멈춘다 (0 = 제한 없음) */
  max: number;
  last: { time: string; text: string; warn: boolean } | null;
}
export interface SortState {
  /** 어느 때의 기준인지 — 저장할 때 같이 보낸다 */
  rev: string;
  file: string;
  /** 기준 파일을 읽지 못한 이유 ("" = 괜찮음) */
  error: string;
  sources: SortSource[];
  rules: SortRule[];
}
export interface SortSetup extends SortState {
  kinds: [string, string][];
  auto: SortAuto;
  /** 방주가 기억하는 마지막 미리 보기 ("" = 없음) */
  plan: string;
}
/** [번호, 경로, 크기, 바뀐 때, 기준 번호, 옮길 폴더("" = 보관함), 같은 이름이 있어서 번호가 붙는지] */
export type SortRaw = [number, string, number, string | null, number, string, boolean];
export interface SortGroup {
  rule: number;
  name: string;
  does: string;
  count: number;
  bytes: number;
  /** 보관함으로 가는지 */
  hold: boolean;
}
export interface SortPlan {
  plan: string;
  rev: string;
  about: string;
  bytes: number;
  /** 통째로 건너뛴 폴더와 이유 */
  skipped: { path: string; why: string }[];
  skipped_count: number;
  groups: SortGroup[];
  items: SortRaw[];
  total_items?: number;
  result_id?: string;
}
export interface SortDone {
  batch: string;
  ok: number;
  bytes: number;
  asked: number;
  /** 그중 보관함으로 간 수 */
  held: number;
  failed: { path: string; why: string }[];
  failed_count: number;
}
export interface SortCheck {
  /** "" = 저장해도 된다 */
  problem: string;
  when: string;
  does: string;
  /** 조건이 하나도 없어서 모든 파일이 걸리는지 */
  all: boolean;
}

// ---------- 0.19.0 중복 찾기 (방주 1.19.0 dups.*) ----------

export type DupKind = "video" | "image" | "media" | "audio" | "all";
export type DupLevel = "keep" | "safe" | "caution" | "danger";
export type DupState = "run" | "done" | "stopped" | "failed";
export interface DupOptions {
  folders: string[];
  /** 그중 '이쪽을 남김' 폴더 */
  keep: string[];
  kind: DupKind;
  kinds: [DupKind, string][];
  min_mb: number;
  compare: "exact" | "similar";
  threshold: number;
  audio: boolean;
  fine: boolean;
  ffmpeg: boolean;
  /** 마지막으로 찾은 것 (방주가 켜져 있는 동안) */
  last: { scan: string; state: DupState; only: string } | null;
}
/** dups.scan 에 보내는 것 */
export interface DupArgs {
  folders: string[];
  keep?: string[];
  kind?: DupKind;
  min_mb?: number;
  compare?: "exact" | "similar";
  threshold?: number;
  audio?: boolean;
  fine?: boolean;
  /** 이 파일과 같은 것만 */
  only?: string;
  /** false = 고른 폴더와 기준을 다음을 위해 기억하지 않는다 */
  remember?: boolean;
}
/** [번호, 경로, 크기, 바뀐 때(ms), 안전도, 유사도, 해상도·길이, 이유들] */
export type DupRaw = [number, string, number, number, DupLevel, string, string, string[]];
export interface DupGroupRaw {
  g: number;
  what: string;
  kind: "video" | "image" | "audio" | "archive" | "document" | "program" | "other";
  similar: boolean;
  free: number;
  /** 첫 파일이 남길 파일 */
  files: DupRaw[];
}
/** dups.info (방주 1.19.1): 파일 하나의 자세한 이유 */
export interface DupInfo {
  item: number;
  /** 비교한 파일의 번호 (남길 파일, 이 파일이 남길 파일이면 묶음의 다음 파일). -1 = 없음 */
  other: number;
  /** 왜 같은 파일로 봤는지 */
  why: string;
  /** 저 파일을 남기는 이유 */
  keep: string;
  /** 왜 안전·주의·위험인지 */
  reasons: string[];
  /** 지우면 어떻게 되는지 */
  impact: string;
  /** 방주가 아는 위치면 그 설명 */
  places: string[];
  /** [항목, 이 파일, 비교한 파일, 다른지] */
  rows: [string, string, string, boolean][];
}
export interface DupResult {
  scan: string;
  state: DupState;
  args: Required<Omit<DupArgs, "keep" | "remember">>;
  about?: string;
  tip?: string[];
  threshold?: number;
  total?: number;
  /** 다음에 받을 자리. 0 = 끝 */
  next?: number;
  groups?: DupGroupRaw[];
}

// ---------- 0.20.0 사진 고르기 (방주 1.20.0 photos.*) ----------

/** 모든 사진 · 비슷한 사진 · 실패 사진 · 여행·날짜별 · AI 그림 */
export type PickMode = "all" | "similar" | "fail" | "trips" | "ai";
/** 보기와 보기마다의 기준 (방주 창 [사진 고르기]와 같이 기억한다) */
export interface PickOpts {
  mode: PickMode;
  /** 모든 사진: folder · month · none */
  all_by: string;
  /** 비슷한 사진: 같은 장면으로 볼 시간 (초) */
  gap: number;
  similarity: number;
  /** 실패 사진: '조금 흐림'도 */
  soft: boolean;
  /** 여행·날짜별: 이 시간 넘게 비면 나눔 */
  trip_gap: number;
  trips_only: boolean;
  /** AI 그림: artist · style · character · series · prompt · tool */
  ai_by: string;
  ai_similarity: number;
  /** 한 장뿐인 묶음도 */
  ai_singles: boolean;
}
export interface PickOptions {
  /** 방주에서 마지막으로 본 폴더 */
  folder: string;
  subfolders: boolean;
  /** 윈도우 '사진' 폴더 */
  pictures: string;
  opts: PickOpts;
  choices: { mode: [PickMode, string][]; all_by: [string, string][]; gap: [number, string][]; ai_by: [string, string][] };
  last: { scan: string; state: "run" | "done" | "failed"; folder: string } | null;
}
/** photos.scan 에 보내는 것 */
export interface PickArgs {
  folder: string;
  subfolders?: boolean;
  /** false = 이 폴더를 다음을 위해 기억하지 않는다 */
  remember?: boolean;
}
/** [번호, 경로, 크기, 바뀐 때(ms), ★ 남길 사진인지, 처음에 골라 둘지, 정보, 이유, 날짜 글, 날짜(ms), 너비, 높이, 선명함] */
export type PickRaw = [number, string, number, number, boolean, boolean, string, string, string, number, number, number, number];
export interface PickGroupRaw {
  g: number;
  title: string;
  tip: string;
  /** 폴더로 모을 때의 이름 (여행·AI) */
  folder: string;
  /** 집에서 떨어진 여행 */
  away: boolean;
  /** 이 묶음의 사진 수 (나눠 받을 때 files 는 일부일 수 있다) */
  count: number;
  /** 지우면 늘어나는 공간 (비슷한 사진), 다른 보기에서는 모두 합친 크기 */
  free: number;
  files: PickRaw[];
}
export interface PickResult {
  scan: string;
  state: "run" | "done" | "failed";
  args?: { folder: string; subfolders: boolean };
  /** 다시 묶을 때마다 커진다 — 옮기는 주문에 같이 보낸다 */
  turn: number;
  opts: PickOpts;
  about: string;
  tip: string[];
  can_collect: boolean;
  total: number;
  /** 이 폴더의 AI 그림 수 */
  ai: number;
  /** 다음에 받을 자리 [묶음, 사진]. null = 끝 */
  next?: [number, number] | null;
  groups?: PickGroupRaw[];
}
/** photos.info: 사진 한 장의 자세한 정보 */
export interface PickInfo {
  item: number;
  rows: [string, string][];
  why: string;
  /** 비교한 사진의 번호 (비슷한 사진에서만). -1 = 없음 */
  other: number;
  compare: [string, string, string, boolean][];
  copy: { prompt?: string; negative?: string; artists?: string };
  /** 작가 태그 고치기: [태그, 지금 작가로 보는지, 못 바꾸는지] */
  tags: [string, boolean, boolean][];
  clock: { camera: string; minutes: number; time: string } | null;
}
export interface PickCollectCheck {
  base: string;
  /** [폴더 이름, 사진 수, 이미 있는 폴더인지] */
  folders: [string, number, boolean][];
  same: number;
  moves: number;
  bytes: number;
  other_drive: boolean;
}

// ---------- 0.11.0 파일 찾기 (방주 1.12.0 search.*) ----------

export type FindKind = "" | "file" | "folder" | "video" | "pic" | "audio" | "doc" | "zip" | "exe";
export type FindSort = "name" | "path" | "size" | "mtime";
export interface FindRow {
  type: "dir" | "file";
  name: string;
  path: string;
  folder: string;
  /** null = 폴더 (크기는 [용량 보기]에서) */
  size: number | null;
  mtime: string | null;
  kind: UsageKind | "";
}
export interface FindRequest {
  text: string;
  kind: FindKind;
  /** 찾을 곳. "" = 드라이브 전체. text 없이 folder 만 = 그 폴더에 든 것 */
  folder: string;
  deep: boolean;
  case: boolean;
  path: boolean;
  regex: boolean;
  sort: FindSort;
  desc: boolean;
}
export interface FindResult {
  /** off = Everything이 꺼져 있어서 못 찾음 (installed·auto 가 같이 온다) */
  engine: "everything" | "folder" | "walk" | "off";
  total: number;
  offset: number;
  seconds: number;
  rows: FindRow[];
  /** false = Everything이 그 드라이브를 보고 있지 않다 */
  indexed?: boolean;
  installed?: boolean;
  auto?: boolean;
}
export interface FindStatus {
  supported: boolean;
  installed: boolean;
  running: boolean;
  ready: boolean;
  version: string;
  total: number | null;
  /** 방주가 켰다 (방주가 꺼질 때 같이 꺼진다) */
  ours: boolean;
  auto: boolean;
  deep: boolean;
  warn: "" | "empty" | "admin";
  warn_text: string;
}

export const SOURCE_LABEL: Record<Source, string> = {
  startmenu: "시작 메뉴",
  desktop: "바탕화면",
  steam: "Steam",
  epic: "Epic Games",
  store: "스토어 앱",
  folder: "폴더에서 추가",
  manual: "직접 추가",
};
