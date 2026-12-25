//! Finds installed programs. Each submodule handles one source and returns
//! `Vec<FoundEntry>`. A scanner that fails returns an empty list instead of an
//! error, so one broken source never stops the others.
//!
//! To add a new source (e.g. GOG, Battle.net): add a module that returns
//! `Vec<FoundEntry>`, add a `Source` variant in models.rs, and call it from
//! `scan_all` below.

pub mod desktop;
pub mod epic;
pub mod folders;
pub mod startmenu;
pub mod steam;
pub mod store_apps;

use crate::models::{FoundEntry, Settings, Source};
use crate::util::normalize_name;
use std::collections::HashSet;
use std::path::PathBuf;

/// Folders that, when something changes inside them, mean "a program was
/// installed or removed". Used by the file watcher.
pub fn watched_dirs() -> Vec<(PathBuf, bool)> {
    let mut dirs: Vec<(PathBuf, bool)> = Vec::new();
    for d in startmenu::program_dirs() {
        dirs.push((d, true));
    }
    for d in desktop::desktop_dirs() {
        dirs.push((d, false));
    }
    for d in steam::steamapps_dirs() {
        dirs.push((d, false));
    }
    if let Some(d) = epic::manifests_dir() {
        dirs.push((d, false));
    }
    dirs.retain(|(d, _)| d.is_dir());
    dirs
}

/// Run every scanner and merge the results without duplicates.
/// Order matters: earlier sources win when the same program shows up twice
/// (a Steam game beats its Start Menu shortcut, Start Menu beats Desktop).
pub fn scan_all(settings: &Settings) -> Vec<FoundEntry> {
    let mut all: Vec<FoundEntry> = Vec::new();
    all.extend(steam::scan());
    all.extend(epic::scan());
    all.extend(startmenu::scan());
    if settings.scan_store_apps {
        all.extend(store_apps::scan());
    }
    if settings.scan_desktop {
        all.extend(desktop::scan());
    }
    dedup(all)
}

fn dedup(entries: Vec<FoundEntry>) -> Vec<FoundEntry> {
    let mut ids = HashSet::new();
    let mut keys = HashSet::new();
    let mut names = HashSet::new();
    let mut out = Vec::with_capacity(entries.len());
    for e in entries {
        if !ids.insert(e.id.clone()) {
            continue;
        }
        if let Some(k) = e.dedup_key.as_ref().filter(|k| !k.is_empty()) {
            if !keys.insert(k.clone()) {
                continue;
            }
        }
        let n = normalize_name(&e.name);
        // Same name from a shortcut source = same program (e.g. "Discord" in
        // both the user and the all-users Start Menu, or on the Desktop too).
        let shortcut_like = matches!(e.source, Source::StartMenu | Source::Desktop | Source::Store);
        if !n.is_empty() && names.contains(&n) && shortcut_like {
            continue;
        }
        names.insert(n);
        out.push(e);
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::models::Kind;

    fn e(id: &str, name: &str, source: Source, key: Option<&str>) -> FoundEntry {
        FoundEntry {
            id: id.into(),
            name: name.into(),
            source,
            kind: Kind::App,
            target: String::new(),
            args: None,
            work_dir: None,
            location: None,
            icon_source: None,
            icon_image: None,
            dedup_key: key.map(Into::into),
            installed: 0,
        }
    }

    #[test]
    fn dedup_prefers_earlier_sources() {
        let out = dedup(vec![
            e("1", "Hades", Source::Steam, Some("steam://rungameid/1145360")),
            e("2", "Hades", Source::StartMenu, Some("steam://rungameid/1145360")),
            e("3", "Discord", Source::StartMenu, Some("c:/discord.exe")),
            e("4", "Discord", Source::Desktop, None),
            e("5", "Notepad", Source::StartMenu, None),
        ]);
        let ids: Vec<_> = out.iter().map(|e| e.id.as_str()).collect();
        assert_eq!(ids, vec!["1", "3", "5"]);
    }
}
