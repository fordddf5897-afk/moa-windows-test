//! Start Menu shortcuts: where almost every installer puts its program.
//! Scans both the per-user and the all-users "Programs" folders.

use crate::models::{FoundEntry, Kind, Source};
use crate::shell;
use crate::util::{
    ext_lower, file_stem, is_document_ext, is_junk_shortcut_name, read_url_shortcut, stable_id,
};
use std::path::{Path, PathBuf};
use walkdir::WalkDir;

pub fn program_dirs() -> Vec<PathBuf> {
    let mut v = Vec::new();
    if let Ok(appdata) = std::env::var("APPDATA") {
        v.push(PathBuf::from(appdata).join(r"Microsoft\Windows\Start Menu\Programs"));
    }
    if let Ok(pd) = std::env::var("ProgramData") {
        v.push(PathBuf::from(pd).join(r"Microsoft\Windows\Start Menu\Programs"));
    }
    v
}

pub fn scan() -> Vec<FoundEntry> {
    let mut out = Vec::new();
    for dir in program_dirs() {
        if !dir.is_dir() {
            continue;
        }
        for item in WalkDir::new(&dir).max_depth(4).into_iter().flatten() {
            if !item.file_type().is_file() {
                continue;
            }
            let in_game_folder = item
                .path()
                .ancestors()
                .any(|a| {
                    let n = a
                        .file_name()
                        .map(|s| s.to_string_lossy().to_lowercase())
                        .unwrap_or_default();
                    n == "steam" || n == "epic games" || n == "games"
                });
            if let Some(e) = shortcut_entry(item.path(), Source::StartMenu, in_game_folder) {
                out.push(e);
            }
        }
    }
    out
}

/// Turn one .lnk / .url / .exe / .appref-ms file into an entry, or None if it
/// is not a launchable program (uninstaller, readme, website link...).
/// Shared with the Desktop scanner and manual drag-and-drop.
pub fn shortcut_entry(path: &Path, source: Source, game_hint: bool) -> Option<FoundEntry> {
    let ext = ext_lower(path);
    let name = file_stem(path);
    if name.is_empty() || is_junk_shortcut_name(&name) {
        return None;
    }
    let path_str = path.to_string_lossy().to_string();
    let mut kind = if game_hint { Kind::Game } else { Kind::App };

    let (location, dedup_key) = match ext.as_str() {
        "lnk" => {
            let (target, _args) = shell::resolve_lnk(path).unwrap_or_default();
            if !target.is_empty() {
                let tp = Path::new(&target);
                let text = ext_lower(tp);
                let tname = tp
                    .file_name()
                    .map(|s| s.to_string_lossy().to_lowercase())
                    .unwrap_or_default();
                if tp.is_dir() || is_document_ext(&text) {
                    return None;
                }
                if tname.starts_with("unins") || tname.contains("uninstall") {
                    return None;
                }
                (Some(target.clone()), Some(target.to_lowercase()))
            } else {
                (None, None)
            }
        }
        "url" => {
            let url = read_url_shortcut(path)?;
            let lower = url.to_lowercase();
            if lower.starts_with("http://") || lower.starts_with("https://") || lower.starts_with("file:") {
                return None;
            }
            if lower.starts_with("steam://") || lower.starts_with("com.epicgames") {
                kind = Kind::Game;
            }
            (None, Some(lower))
        }
        "exe" | "bat" | "cmd" => {
            let fname = path
                .file_name()
                .map(|s| s.to_string_lossy().to_lowercase())
                .unwrap_or_default();
            if fname.starts_with("unins") {
                return None;
            }
            (Some(path_str.clone()), Some(path_str.to_lowercase()))
        }
        "appref-ms" => (Some(path_str.clone()), None),
        _ => return None,
    };

    Some(FoundEntry {
        id: stable_id(source.as_str(), &path_str),
        name,
        source,
        kind,
        target: path_str.clone(),
        args: None,
        work_dir: None,
        location: location.or_else(|| Some(path_str.clone())),
        icon_source: Some(path_str),
        icon_image: None,
        dedup_key,
        installed: crate::util::file_created_ms(path),
    })
}
