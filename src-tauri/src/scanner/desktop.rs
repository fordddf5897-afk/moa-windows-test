//! Desktop shortcuts (yours and the shared "Public" desktop). Top level only.

use super::startmenu::shortcut_entry;
use crate::models::{FoundEntry, Source};
use std::path::PathBuf;

pub fn desktop_dirs() -> Vec<PathBuf> {
    let mut v = Vec::new();
    // dirs::desktop_dir follows OneDrive / custom folder redirection.
    if let Some(d) = dirs::desktop_dir() {
        v.push(d);
    }
    if let Ok(public) = std::env::var("PUBLIC") {
        v.push(PathBuf::from(public).join("Desktop"));
    }
    v
}

pub fn scan() -> Vec<FoundEntry> {
    let mut out = Vec::new();
    for dir in desktop_dirs() {
        let Ok(rd) = std::fs::read_dir(&dir) else {
            continue;
        };
        for item in rd.flatten() {
            let path = item.path();
            if !path.is_file() {
                continue;
            }
            if let Some(e) = shortcut_entry(&path, Source::Desktop, false) {
                out.push(e);
            }
        }
    }
    out
}
