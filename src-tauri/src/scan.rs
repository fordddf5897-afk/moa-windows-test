//! Runs scans on a background thread and tells the UI when the list changes.
//!
//! The UI listens for the `library-updated` event and then calls
//! `get_library` (pull model: events stay tiny).

use crate::icons;
use crate::scanner;
use crate::state::AppState;
use std::sync::atomic::Ordering;
use tauri::{AppHandle, Emitter, Manager};

pub const EVENT_LIBRARY_UPDATED: &str = "library-updated";

pub fn notify_ui(app: &AppHandle) {
    let _ = app.emit(EVENT_LIBRARY_UPDATED, ());
}

/// Start a scan. If one is already running, another one runs right after it.
pub fn start(app: &AppHandle) {
    let st = app.state::<AppState>();
    if st.scanning.swap(true, Ordering::SeqCst) {
        st.rescan_pending.store(true, Ordering::SeqCst);
        return;
    }
    notify_ui(app);
    let app = app.clone();
    std::thread::spawn(move || {
        // Shortcut resolving and icon extraction use COM on this thread.
        crate::shell::com_init();
        let st = app.state::<AppState>();
        loop {
            let settings = st.settings().clone();
            let found = scanner::scan_all(&settings);
            let entries = {
                let mut lib = st.lib();
                lib.apply_scan(found);
                st.save_data(&lib);
                st.save_cache(&lib);
                lib.all_entries().cloned().collect::<Vec<_>>()
            };
            notify_ui(&app);

            // Icons: refresh the UI every 25 new icons so they appear progressively.
            let mut failed = st
                .failed_icons
                .lock()
                .map(|f| f.clone())
                .unwrap_or_default();
            icons::ensure_icons(&entries, &st.paths.icons_dir, &mut failed, |n| {
                if n % 25 == 0 {
                    notify_ui(&app);
                }
            });
            if let Ok(mut f) = st.failed_icons.lock() {
                *f = failed;
            }

            if !st.rescan_pending.swap(false, Ordering::SeqCst) {
                break;
            }
        }
        st.scanning.store(false, Ordering::SeqCst);
        notify_ui(&app);
    });
}

/// Extract icons only (after manual adds), without a full rescan.
pub fn refresh_icons(app: &AppHandle) {
    let app = app.clone();
    std::thread::spawn(move || {
        let st = app.state::<AppState>();
        let entries: Vec<_> = st.lib().all_entries().cloned().collect();
        let mut failed = std::collections::HashSet::new();
        let made = icons::ensure_icons(&entries, &st.paths.icons_dir, &mut failed, |_| {});
        if made > 0 {
            notify_ui(&app);
        }
    });
}
