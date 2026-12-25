//! "Watch folders": portable programs and game folders that no installer
//! registered. We list every .exe, guess which ones are real programs, and let
//! the user tick the ones to add.

use crate::models::{FolderCandidate, FoundEntry, Kind, NewEntry, Source};
use crate::util::{guess_exe_name, is_junk_dir, is_junk_exe, stable_id};
use std::collections::HashSet;
use std::path::Path;
use walkdir::WalkDir;

const MAX_CANDIDATES: usize = 400;

/// List .exe files under `root` up to `depth` folders deep.
/// `existing` = lowercased paths already in the library (marked, not hidden).
pub fn candidates(root: &str, depth: u32, existing: &HashSet<String>) -> Vec<FolderCandidate> {
    let root_path = Path::new(root);
    let mut out = Vec::new();
    let walker = WalkDir::new(root_path)
        .max_depth(depth.clamp(1, 6) as usize)
        .into_iter()
        .filter_entry(|e| {
            if e.depth() == 0 || !e.file_type().is_dir() {
                return true;
            }
            let n = e.file_name().to_string_lossy().to_lowercase();
            !is_junk_dir(&n)
        });
    for e in walker.flatten() {
        if out.len() >= MAX_CANDIDATES {
            break;
        }
        if !e.file_type().is_file() {
            continue;
        }
        let fname = e.file_name().to_string_lossy().to_lowercase();
        if !fname.ends_with(".exe") {
            continue;
        }
        let path = e.path().to_string_lossy().to_string();
        let meta = e.metadata().ok();
        let size = meta.as_ref().map(|m| m.len()).unwrap_or(0);
        let modified = meta
            .and_then(|m| m.modified().ok())
            .and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok())
            .map(|d| d.as_millis() as u64)
            .unwrap_or(0);
        let junk = is_junk_exe(&fname);
        // Real programs are rarely tiny and rarely buried deep.
        let suggested = !junk && (e.depth() <= 2 || size > 5 * 1024 * 1024) && size > 50 * 1024;
        out.push(FolderCandidate {
            already_added: existing.contains(&path.to_lowercase()),
            name: guess_exe_name(e.path()),
            path,
            suggested,
            size,
            modified,
        });
    }
    // Likely programs first, then bigger files first (the main exe is usually the biggest).
    out.sort_by(|a, b| b.suggested.cmp(&a.suggested).then(b.size.cmp(&a.size)));
    out
}

pub fn entries_from_selection(items: &[NewEntry], is_game: bool) -> Vec<FoundEntry> {
    items
        .iter()
        .filter(|i| Path::new(&i.path).is_file())
        .map(|i| {
            let dir = Path::new(&i.path)
                .parent()
                .map(|p| p.to_string_lossy().to_string());
            FoundEntry {
                id: stable_id("folder", &i.path),
                name: if i.name.trim().is_empty() {
                    guess_exe_name(Path::new(&i.path))
                } else {
                    i.name.trim().to_string()
                },
                source: Source::Folder,
                kind: if is_game { Kind::Game } else { Kind::App },
                target: i.path.clone(),
                args: None,
                // Many games only find their data files when started from their own folder.
                work_dir: dir,
                location: Some(i.path.clone()),
                icon_source: Some(i.path.clone()),
                icon_image: None,
                dedup_key: Some(i.path.to_lowercase()),
                installed: crate::util::file_created_ms(Path::new(&i.path)),
            }
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn finds_real_programs_and_skips_helpers() {
        let root = std::env::temp_dir().join(format!("moa-folder-test-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&root);
        let big = vec![0u8; 200 * 1024];
        let files = [
            ("Celeste/Celeste.exe", &big[..]),
            ("Celeste/UnityCrashHandler64.exe", &big[..]),
            ("Terraria/unins000.exe", &big[..]),
            ("Terraria/_CommonRedist/vcredist_x64.exe", &big[..]),
            ("Terraria/readme.txt", &b"hi"[..]),
        ];
        for (rel, data) in files {
            let p = root.join(rel);
            std::fs::create_dir_all(p.parent().unwrap()).unwrap();
            std::fs::write(&p, data).unwrap();
        }
        let list = candidates(&root.to_string_lossy(), 3, &HashSet::new());
        let names: Vec<_> = list.iter().map(|c| (c.name.as_str(), c.suggested)).collect();
        assert!(names.contains(&("Celeste", true)));
        assert!(names.contains(&("UnityCrashHandler", false)));
        assert!(names.contains(&("unins000", false)));
        // Files inside redist folders are not listed at all.
        assert!(!list.iter().any(|c| c.path.contains("vcredist")));
        assert_eq!(list[0].name, "Celeste", "suggested entries come first");
        let _ = std::fs::remove_dir_all(&root);
    }
}
