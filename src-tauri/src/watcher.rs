//! Watches Start Menu, Desktop, Steam and Epic folders. When something is
//! installed or removed there, a rescan runs automatically (after things
//! have been quiet for a few seconds, because installers write many files).

use crate::scan;
use crate::scanner;
use crate::state::AppState;
use crate::util::ext_lower;
use notify::{RecursiveMode, Watcher};
use std::sync::mpsc;
use std::time::Duration;
use tauri::{AppHandle, Manager};

const QUIET_PERIOD: Duration = Duration::from_secs(4);

pub fn start(app: &AppHandle) {
    let (tx, rx) = mpsc::channel::<()>();
    let watcher = notify::recommended_watcher(move |res: notify::Result<notify::Event>| {
        if let Ok(ev) = res {
            if is_relevant(&ev) {
                let _ = tx.send(());
            }
        }
    });
    let mut watcher = match watcher {
        Ok(w) => w,
        Err(e) => {
            eprintln!("[watcher] could not start: {e}");
            return;
        }
    };
    for (dir, recursive) in scanner::watched_dirs() {
        let mode = if recursive {
            RecursiveMode::Recursive
        } else {
            RecursiveMode::NonRecursive
        };
        if let Err(e) = watcher.watch(&dir, mode) {
            eprintln!("[watcher] {}: {e}", dir.display());
        }
    }
    if let Ok(mut slot) = app.state::<AppState>().watcher.lock() {
        *slot = Some(watcher);
    }

    // Debounce: wait for the first event, then until no event for QUIET_PERIOD.
    let app = app.clone();
    std::thread::spawn(move || {
        while rx.recv().is_ok() {
            while rx.recv_timeout(QUIET_PERIOD).is_ok() {}
            scan::start(&app);
        }
    });
}

/// Only react to shortcuts/manifests appearing or disappearing. Steam rewrites
/// its .acf files constantly while downloading; those edits are ignored.
fn is_relevant(ev: &notify::Event) -> bool {
    use notify::event::ModifyKind;
    use notify::EventKind;
    let structural = ev.kind.is_create()
        || ev.kind.is_remove()
        || matches!(ev.kind, EventKind::Modify(ModifyKind::Name(_)));
    ev.paths.iter().any(|p| match ext_lower(p).as_str() {
        "lnk" | "url" | "exe" | "appref-ms" => structural || ev.kind.is_modify(),
        "acf" | "item" => structural,
        _ => false,
    })
}
