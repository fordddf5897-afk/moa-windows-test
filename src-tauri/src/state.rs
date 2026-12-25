//! Shared app state, stored in Tauri's managed state (`app.state::<AppState>()`).

use crate::library::Library;
use crate::models::Settings;
use crate::store::{save_json, Paths};
use std::collections::HashSet;
use crate::geometry::Span;
use std::sync::atomic::{AtomicBool, AtomicU64, AtomicU8};
use std::sync::{Mutex, MutexGuard};

pub struct AppState {
    pub paths: Paths,
    pub settings: Mutex<Settings>,
    pub library: Mutex<Library>,
    /// A scan thread is running.
    pub scanning: AtomicBool,
    /// Another scan was requested while one was running.
    pub rescan_pending: AtomicBool,
    /// "Keep open" pin in the UI: do not hide when focus is lost.
    pub keep_open: AtomicBool,
    /// Temporarily ignore focus loss (native folder picker is open).
    pub suppress_hide: AtomicBool,
    /// 0.8.0: a removal is going on (방주's confirm window and the uninstaller take the focus) —
    /// stay on screen behind them, so the result and the leftovers are there afterwards.
    pub hold_open: AtomicBool,
    /// When the window last hid because it lost focus (unix ms). Used so a
    /// tray click does not immediately re-open a window that just hid.
    pub last_blur_hide: AtomicU64,
    /// Icon ids that failed to extract this session.
    pub failed_icons: Mutex<HashSet<String>>,
    /// Keeps the file watcher alive.
    pub watcher: Mutex<Option<notify::RecommendedWatcher>>,
    /// Error from registering the global hotkey at startup, shown in the UI.
    pub hotkey_error: Mutex<Option<String>>,
    /// Top and height before "세로로 최대화", to go back to.
    pub tall_restore: Mutex<Option<Span>>,
    /// Last window-size state sent to the UI (window::report_size), so the
    /// event only fires when it actually changes. 255 = not sent yet.
    pub last_window_size: AtomicU8,
    /// Link to 방주's counter (engine.rs).
    pub bangju: crate::engine::BangjuHub,
    /// 0.24.0: link to 바탕화면 변경기 (wallpaper.rs).
    pub wallpaper: std::sync::Arc<crate::wallpaper::Hub>,
    /// 0.11.0: games started from Moa that are being watched (playwatch.rs).
    pub plays: Mutex<Vec<crate::playtime::Watch>>,
    /// The watching thread is running.
    pub plays_on: AtomicBool,
    /// 0.17.0: 갤러리 · 음악 (media.rs).
    pub media: crate::media::MediaHub,
    /// 0.18.0: 영상 (video.rs).
    pub video: crate::video::VideoHub,
    /// 0.26.0: 완전히 종료 (quit.rs).
    pub quit: crate::quit::Quit,
}

impl AppState {
    pub fn lib(&self) -> MutexGuard<'_, Library> {
        self.library.lock().unwrap_or_else(|p| p.into_inner())
    }

    pub fn settings(&self) -> MutexGuard<'_, Settings> {
        self.settings.lock().unwrap_or_else(|p| p.into_inner())
    }

    pub fn plays(&self) -> MutexGuard<'_, Vec<crate::playtime::Watch>> {
        self.plays.lock().unwrap_or_else(|p| p.into_inner())
    }

    /// Save data.json (pins, names, categories, manual entries).
    pub fn save_data(&self, lib: &Library) {
        if let Err(e) = save_json(&self.paths.data_file(), &lib.data) {
            eprintln!("[state] save data failed: {e}");
        }
    }

    /// Save cache.json (last scan result) so the next start is instant.
    pub fn save_cache(&self, lib: &Library) {
        if let Err(e) = save_json(&self.paths.cache_file(), &lib.scanned) {
            eprintln!("[state] save cache failed: {e}");
        }
    }
}
