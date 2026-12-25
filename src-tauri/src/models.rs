//! Data types shared between the Rust backend and the frontend.
//!
//! Everything here is serialized with camelCase field names so the TypeScript
//! side (src/lib/types.ts) can mirror it 1:1. If you change a field here,
//! change it there too.

use serde::{Deserialize, Serialize};
use std::collections::HashMap;

/// Where an entry came from.
#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq, Hash)]
#[serde(rename_all = "lowercase")]
pub enum Source {
    /// Windows Start Menu shortcut (.lnk / .url)
    StartMenu,
    /// Desktop shortcut or exe
    Desktop,
    /// Steam game (appmanifest_*.acf)
    Steam,
    /// Epic Games Launcher game (*.item manifest)
    Epic,
    /// Microsoft Store / UWP app (shell:AppsFolder)
    Store,
    /// Picked by the user from a "watch folder" scan
    Folder,
    /// Dragged onto the window or added by hand
    Manual,
}

impl Source {
    pub fn as_str(&self) -> &'static str {
        match self {
            Source::StartMenu => "startmenu",
            Source::Desktop => "desktop",
            Source::Steam => "steam",
            Source::Epic => "epic",
            Source::Store => "store",
            Source::Folder => "folder",
            Source::Manual => "manual",
        }
    }
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum Kind {
    App,
    Game,
}

/// Something a scanner found or the user added. Pure facts, no user preferences.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct FoundEntry {
    /// Stable id: hash of source + key (see util::stable_id)
    pub id: String,
    pub name: String,
    pub source: Source,
    pub kind: Kind,
    /// What is handed to ShellExecute: a file (.lnk/.exe/.url), a URI
    /// (steam://...) or `shell:AppsFolder\<AUMID>` for Store apps.
    pub target: String,
    #[serde(default)]
    pub args: Option<String>,
    #[serde(default)]
    pub work_dir: Option<String>,
    /// Real file on disk, used for "open file location".
    #[serde(default)]
    pub location: Option<String>,
    /// Path or shell parsing name to pull the icon from.
    #[serde(default)]
    pub icon_source: Option<String>,
    /// Ready-made image file to copy as the icon (e.g. Steam's cached icon).
    #[serde(default)]
    pub icon_image: Option<String>,
    /// Lowercased key used to drop duplicates across sources (not saved).
    #[serde(default, skip_serializing)]
    pub dedup_key: Option<String>,
    /// When it was installed (unix ms), 0 = unknown. Creation time of the
    /// shortcut / game folder / exe; see util::file_created_ms.
    #[serde(default)]
    pub installed: u64,
}

/// What the user did to an entry. Kept separately from FoundEntry so a rescan
/// never wipes pins, custom names, launch counts, etc.
#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", default)]
pub struct UserState {
    pub custom_name: Option<String>,
    pub pinned: bool,
    pub pin_order: i64,
    pub hidden: bool,
    pub categories: Vec<String>,
    pub kind_override: Option<Kind>,
    pub launch_count: u32,
    /// Unix time in ms, 0 = never.
    pub last_launched: u64,
    /// Unix time in ms when first found. 1 = "was already there on first run".
    pub first_seen: u64,
    /// 0.7.0: start it in a Japanese environment (locale.rs).
    pub japanese: bool,
}

impl UserState {
    /// True when nothing about this state is worth keeping.
    pub fn is_trivial(&self) -> bool {
        self.custom_name.is_none()
            && !self.pinned
            && !self.hidden
            && self.categories.is_empty()
            && self.kind_override.is_none()
            && self.launch_count == 0
            && !self.japanese
    }
}

/// Persisted to `data.json`.
#[derive(Debug, Clone, Default, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", default)]
pub struct DataFile {
    pub version: u32,
    pub user_state: HashMap<String, UserState>,
    /// Entries added by hand or from watch folders (scanners never touch these).
    pub manual_entries: Vec<FoundEntry>,
    /// User-made category tabs, in display order.
    pub categories: Vec<String>,
    /// Unix ms of the last finished scan, 0 = never.
    pub last_scan: u64,
    /// 0.4.0: ids of game entries Moa added because 방주 found them (source "folder").
    pub bangju_games: Vec<String>,
    /// 0.4.0: ids of those the person took out of the list — never added again.
    pub bangju_dismissed: Vec<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct WatchFolder {
    pub path: String,
    pub is_game: bool,
    pub depth: u32,
}

/// Bump when a saved setting must be changed on upgrade (see `Settings::migrate`).
pub const SETTINGS_VERSION: u32 = 1;

/// Persisted to `settings.json`.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", default)]
pub struct Settings {
    /// Files written before versioning existed load as 0 (field-level default).
    #[serde(default)]
    pub settings_version: u32,
    /// Global hotkey, e.g. "Alt+Space", "Ctrl+Alt+Space".
    pub hotkey: String,
    pub autostart: bool,
    /// true = popup mode: hides when another window is clicked, no taskbar button.
    /// false = window mode: stays open like a normal window, has a taskbar button.
    pub hide_on_blur: bool,
    pub hide_after_launch: bool,
    /// "dark" | "light"
    pub theme: String,
    /// CSS color, e.g. "#7c6cff"
    pub accent: String,
    /// Icon size in CSS px.
    pub icon_size: u32,
    /// How see-through the window background is, 0 (solid) to 80 (%).
    /// Icons and text always stay solid.
    pub transparency: u32,
    /// Blur behind the window: "none" | "acrylic" | "mica" (Windows 11 only).
    pub backdrop: String,
    pub show_new_badge: bool,
    pub scan_store_apps: bool,
    pub scan_desktop: bool,
    pub watch_folders: Vec<WatchFolder>,
    /// App list order in 전체 / 게임 / category tabs:
    /// "name" | "installed" | "launches" | "recent" | "played" (0.12.0, 게임 tab only).
    pub sort_by: String,
    /// Reverse order. Clicking the same sort button again flips it.
    pub sort_desc: bool,
    /// 방주 folder (A단계): where `bangju\` and run.bat's `.venv` are.
    pub bangju_dir: String,
    /// 0.5.0 게임 tab: cover pictures 방주 found, "show" | "blur" | "off".
    pub game_cover: String,
    /// 0.5.0 게임 tab: split the list by "" | "maker" | "genre" | "year" | "kind" | "mark".
    pub game_group: String,
    /// 0.6.0 게임 tab: small text under the name, "maker" | "code" | "title" | "kind" | "played".
    pub game_sub: String,
    /// 0.7.0: folder with LEProc.exe / LRProc.exe. "" = look under the program folder (C:\AI) by itself.
    pub locale_dir: String,
    /// 0.11.0: write down how long games started from Moa are played (playwatch.rs).
    pub play_log: bool,
    /// 0.17.0: folders 갤러리 / 음악 show. Only files inside these are ever handed to the window (mediainfo.rs).
    pub gallery_folders: Vec<String>,
    pub music_folders: Vec<String>,
    /// 0.17.0 갤러리: "month" | "folder" | "" · "new" | "old" | "name" | "size" · "s" | "m" | "l".
    pub gallery_group: String,
    pub gallery_sort: String,
    pub gallery_size: String,
    /// 0.18.1: "all" | "photo" | "video".
    pub gallery_only: String,
    /// 0.17.0 음악: "songs" | "albums" | "artists" | "folders".
    pub music_view: String,
    /// 0.18.0 갤러리 · 음악 · 영상: hidden folders and the ones of programs and games too (mediainfo::Look).
    pub media_deep: bool,
    /// 0.18.0 영상: its folders · "folders" | "all" · "name" | "nameDown" | "new" | "old" | "long" | "short".
    pub video_folders: Vec<String>,
    pub video_view: String,
    pub video_sort: String,
    /// 0.18.0: at an opening or ending "button" (show one) | "auto" (go past it) | "off".
    pub video_skip: String,
    /// 0.18.0: go on with the next episode at the end.
    pub video_next: bool,
    /// 0.24.0: folder of 바탕화면 변경기 (WallpaperChanger2.exe).
    pub wallpaper_dir: String,
    /// 0.24.0: the small wallpaper widget on top of 홈.
    pub wallpaper_home: bool,
    /// 0.24.0: the wallpaper rests while a game started from Moa runs.
    pub wallpaper_rest: bool,
    /// 0.25.0: order of the tabs and the ones not shown ("home", "games", "cat:<name>", …). Empty = as shipped;
    /// names that no longer exist are skipped by the window (src/lib/tabs.ts).
    pub tab_order: Vec<String>,
    pub tabs_hidden: Vec<String>,
    /// 0.27.0: ends Moa for good, e.g. "Ctrl+Shift+Q". Heard by the window only (src/lib/hotkey.ts), not a global hotkey.
    pub quit_hotkey: String,
}

impl Default for Settings {
    fn default() -> Self {
        Settings {
            settings_version: SETTINGS_VERSION,
            hotkey: "Alt+Space".into(),
            autostart: false,
            hide_on_blur: false,
            hide_after_launch: true,
            theme: "dark".into(),
            accent: "#7c6cff".into(),
            icon_size: 56,
            transparency: 0,
            backdrop: "none".into(),
            show_new_badge: true,
            scan_store_apps: true,
            scan_desktop: true,
            watch_folders: Vec::new(),
            sort_by: "name".into(),
            sort_desc: false,
            bangju_dir: r"C:\AI\Bangju".into(),
            game_cover: "show".into(),
            game_group: String::new(),
            game_sub: "maker".into(),
            locale_dir: String::new(),
            play_log: true,
            gallery_folders: Vec::new(),
            music_folders: Vec::new(),
            gallery_group: "month".into(),
            gallery_sort: "new".into(),
            gallery_size: "m".into(),
            gallery_only: "all".into(),
            music_view: "songs".into(),
            media_deep: false,
            video_folders: Vec::new(),
            video_view: "folders".into(),
            video_sort: "name".into(),
            video_skip: "button".into(),
            video_next: true,
            wallpaper_dir: r"C:\AI\WallpaperChanger".into(),
            wallpaper_home: true,
            wallpaper_rest: true,
            tab_order: Vec::new(),
            tabs_hidden: Vec::new(),
            quit_hotkey: "Ctrl+Shift+Q".into(),
        }
    }
}

impl Settings {
    /// Upgrade settings saved by older versions. Returns true if anything changed.
    pub fn migrate(&mut self) -> bool {
        if self.settings_version >= SETTINGS_VERSION {
            return false;
        }
        // v1 (0.1.1): the window no longer hides when another window is clicked
        // (the owner found it hard to check things). Can be turned back on in settings.
        if self.settings_version < 1 {
            self.hide_on_blur = false;
        }
        self.settings_version = SETTINGS_VERSION;
        true
    }
}

/// One app as the frontend sees it (FoundEntry + UserState merged).
#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct AppView {
    pub id: String,
    pub name: String,
    pub original_name: String,
    pub source: Source,
    pub kind: Kind,
    pub target: String,
    pub location: Option<String>,
    /// Absolute path of the cached icon image, if one exists.
    pub icon: Option<String>,
    pub pinned: bool,
    pub pin_order: i64,
    pub hidden: bool,
    pub categories: Vec<String>,
    pub launch_count: u32,
    pub last_launched: u64,
    /// For sorting by "설치한 날" (unix ms). Falls back to when the launcher
    /// first saw it; 0 = unknown (sorted last).
    pub installed: u64,
    pub is_new: bool,
    /// Manual / folder entries can be removed; scanned ones can only be hidden.
    pub removable: bool,
    /// 0.4.0: added to 게임 by 방주's game list (방주가 찾은 게임).
    pub from_bangju: bool,
    /// 0.7.0: 일본어 환경으로 켜기
    pub japanese: bool,
}

/// One game from 방주's `games.list` (only what the library needs).
#[derive(Debug, Clone, Default)]
pub struct BangjuGame {
    /// The game folder.
    pub path: String,
    pub name: String,
    pub exe: String,
    pub steam_appid: String,
    pub steam_managed: bool,
}

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct LibrarySnapshot {
    pub apps: Vec<AppView>,
    pub categories: Vec<String>,
    pub scanning: bool,
    pub last_scan: u64,
}

/// An .exe found while scanning a folder the user picked.
#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct FolderCandidate {
    pub path: String,
    pub name: String,
    /// Pre-checked in the UI (looks like a real program, not a helper/installer).
    pub suggested: bool,
    pub size: u64,
    /// Last modified (unix ms), 0 = unknown. Shown as "바뀐 날".
    pub modified: u64,
    pub already_added: bool,
}

/// A candidate the user confirmed in the folder dialog.
#[derive(Debug, Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct NewEntry {
    pub path: String,
    pub name: String,
}

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct DropResult {
    pub added: usize,
    /// Dropped folders: the UI opens the candidate dialog for these.
    pub folders: Vec<String>,
    pub skipped: Vec<String>,
}

#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct AppInfo {
    pub version: String,
    pub data_dir: String,
    pub hotkey_error: Option<String>,
}

/// State of the window-size buttons in the top bar.
/// `tall` = fills the screen from top to bottom ("세로로 최대화").
#[derive(Debug, Clone, Copy, Default, Serialize, PartialEq, Eq)]
#[serde(rename_all = "camelCase")]
pub struct WindowSize {
    pub maximized: bool,
    pub tall: bool,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn old_settings_stop_hiding_on_blur_but_keep_other_choices() {
        // A settings.json written by 0.1.0 (no settingsVersion field).
        let old = r#"{"hotkey":"Ctrl+Alt+K","hideOnBlur":true,"theme":"light"}"#;
        let mut s: Settings = serde_json::from_str(old).unwrap();
        assert_eq!(s.settings_version, 0);
        assert!(s.migrate());
        assert!(!s.hide_on_blur);
        assert_eq!(s.hotkey, "Ctrl+Alt+K");
        assert_eq!(s.theme, "light");
        // Turning it back on later is respected (no second migration).
        s.hide_on_blur = true;
        assert!(!s.migrate());
        assert!(s.hide_on_blur);
    }

    #[test]
    fn older_settings_get_solid_background() {
        let old = r#"{"settingsVersion":1,"theme":"dark"}"#;
        let s: Settings = serde_json::from_str(old).unwrap();
        assert_eq!(s.transparency, 0);
        assert_eq!(s.backdrop, "none");
        // 0.24.0: an older file has no wallpaper choices → the user's defaults (both on)
        assert!(s.wallpaper_home && s.wallpaper_rest && s.wallpaper_dir.ends_with("WallpaperChanger"));
        // 0.27.0: the key that ends Moa; the ✕ choice of 0.26.0 is gone and a file that still has it is read as before
        assert_eq!(s.quit_hotkey, "Ctrl+Shift+Q");
        let s: Settings = serde_json::from_str(r#"{"settingsVersion":2,"hotkey":"Ctrl+Q","closeQuits":true}"#).unwrap();
        assert_eq!((s.hotkey.as_str(), s.quit_hotkey.as_str()), ("Ctrl+Q", "Ctrl+Shift+Q"));
    }

    #[test]
    fn fresh_settings_are_window_mode() {
        let mut s = Settings::default();
        assert!(!s.hide_on_blur);
        assert!(!s.migrate());
    }
}

/// 0.24.0: 바탕화면 변경기 as the 바탕화면 tab and the 홈 widget see it (wallpaper.rs). Mirrored in src/lib/types.ts.
#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct WallpaperState {
    pub connected: bool,
    pub version: Option<String>,
    /// Folder from the settings, and whether the program is there.
    pub dir: String,
    pub installed: bool,
    /// Why there is no status (Korean).
    pub error: Option<String>,
    /// Moa has stopped it for a game right now.
    pub resting: bool,
    /// 0.25.0: its settings can be read and saved from Moa (6.11.0+).
    pub can_set: bool,
    /// Its `wallpaper.status` answer + `imageTime` · `favorite` per monitor.
    pub status: Option<serde_json::Value>,
}

/// 방주 link state for the 방주 tab (engine.rs). Mirrored in src/lib/types.ts.
#[derive(Debug, Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct BangjuStatus {
    /// Moa is linked to 방주's counter right now.
    pub connected: bool,
    /// 방주 version from its hello card.
    pub version: Option<String>,
    /// 방주's own window is open.
    pub window: bool,
    pub pid: Option<u64>,
    /// hello menu card: [{cmd, title, long, changes, args?}]
    pub menu: Vec<serde_json::Value>,
    /// 방주 folder from settings.
    pub dir: String,
    /// That folder holds 방주 and run.bat already installed its parts (.venv).
    pub installed: bool,
    /// Last connect error (Korean), if the last try failed.
    pub error: Option<String>,
    /// Long jobs Moa started that are still running.
    pub jobs: usize,
}
