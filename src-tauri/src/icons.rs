//! Icon cache: one image per app in %LOCALAPPDATA%\com.moa.launcher\icons.
//! Extracting icons is slow-ish (COM + GDI), so it runs on the scan thread
//! after the list is already on screen; icons pop in as they are ready.
//!
//! Broken shortcut icons: some shortcuts point their icon at a file that no
//! longer exists (Discord, Slack and other apps that update themselves keep
//! their icon inside a versioned folder like `app-1.0.9175\` and delete old
//! versions). Windows then shows a blank white "unknown file" page. We detect
//! that blank page and try the program's real exe instead; if nothing works,
//! the UI shows a coloured letter tile, which looks better than a blank page.

use crate::library::icon_path;
use crate::models::FoundEntry;
use crate::shell::{self, IconPixels};
use std::collections::HashSet;
use std::path::{Path, PathBuf};

/// Pixel size requested from Windows. Large enough to stay sharp at 150% scaling.
const ICON_PX: i32 = 96;

/// Bump to throw away every cached icon on the next start (e.g. after fixing
/// how icons are picked). 2 = blank "unknown file" icons are no longer kept.
const CACHE_VERSION: &str = "2";

/// Create missing icons. `failed` remembers ids that could not be extracted
/// in this session so we do not retry them on every scan.
/// `progress` is called after each new icon with the running count.
pub fn ensure_icons(
    entries: &[FoundEntry],
    icons_dir: &Path,
    failed: &mut HashSet<String>,
    mut progress: impl FnMut(usize),
) -> usize {
    shell::com_init();
    check_cache_version(icons_dir);
    let blank = blank_icon(icons_dir, ICON_PX);
    let mut made = 0;
    for e in entries {
        if failed.contains(&e.id) || icon_path(icons_dir, &e.id).is_some() {
            continue;
        }
        if make_icon(e, icons_dir, blank.as_ref()) {
            made += 1;
            progress(made);
        } else {
            failed.insert(e.id.clone());
        }
    }
    made
}

fn make_icon(e: &FoundEntry, icons_dir: &Path, blank: Option<&IconPixels>) -> bool {
    if let Some(img) = &e.icon_image {
        let src = Path::new(img);
        let ext = src
            .extension()
            .map(|x| x.to_string_lossy().to_lowercase())
            .unwrap_or_else(|| "jpg".into());
        let ext = if ext == "png" { "png" } else { "jpg" };
        if std::fs::copy(src, icons_dir.join(format!("{}.{ext}", e.id))).is_ok() {
            return true;
        }
    }
    let out = icons_dir.join(format!("{}.png", e.id));
    for source in icon_sources(e) {
        let Some(px) = shell::extract_icon_rgba(&source, ICON_PX) else {
            continue;
        };
        if blank.is_some_and(|b| px.looks_like(b)) {
            continue; // Windows' blank page: try the next source
        }
        if px.save_png(&out) {
            return true;
        }
    }
    false
}

/// Where to look for an icon, best first.
fn icon_sources(e: &FoundEntry) -> Vec<String> {
    let mut v = Vec::new();
    let Some(src) = &e.icon_source else {
        return v;
    };
    v.push(src.clone());
    if src.to_lowercase().ends_with(".lnk") {
        if let Some((target, args)) = shell::resolve_lnk(Path::new(src)) {
            if let Some(real) = squirrel_app_exe(&target, &args) {
                v.push(real.to_string_lossy().to_string());
            }
            if !target.is_empty() && Path::new(&target).is_file() {
                v.push(target);
            }
        }
    }
    v
}

/// Apps installed with Squirrel (Discord, Slack, GitHub Desktop, ...) start
/// through `Update.exe --processStart Discord.exe`. The real exe lives in the
/// newest `app-<version>` folder next to Update.exe.
pub fn squirrel_app_exe(target: &str, args: &str) -> Option<PathBuf> {
    let exe_name = process_start_arg(args)?;
    let root = Path::new(target).parent()?;
    let mut versions: Vec<PathBuf> = std::fs::read_dir(root)
        .ok()?
        .flatten()
        .map(|d| d.path())
        .filter(|p| {
            p.is_dir()
                && p.file_name()
                    .map(|n| n.to_string_lossy().starts_with("app-"))
                    .unwrap_or(false)
        })
        .collect();
    versions.sort_by_key(|p| version_key(p));
    versions
        .into_iter()
        .rev()
        .map(|d| d.join(&exe_name))
        .find(|p| p.is_file())
}

/// `--processStart "Discord.exe" --process-start-args ...` -> "Discord.exe"
fn process_start_arg(args: &str) -> Option<String> {
    let mut parts = args.split_whitespace();
    while let Some(p) = parts.next() {
        if p.eq_ignore_ascii_case("--processStart") {
            let name = parts.next()?.trim_matches('"').to_string();
            return (!name.is_empty()).then_some(name);
        }
    }
    None
}

/// "app-1.0.9175" -> [1, 0, 9175] so 1.0.10000 sorts after 1.0.9175.
fn version_key(p: &Path) -> Vec<u64> {
    p.file_name()
        .map(|n| n.to_string_lossy().trim_start_matches("app-").to_string())
        .unwrap_or_default()
        .split('.')
        .map(|s| s.parse().unwrap_or(0))
        .collect()
}

/// The icon Windows uses for a file type it does not know (a blank page).
/// Made by asking for the icon of an empty file with a made-up extension.
fn blank_icon(icons_dir: &Path, size: i32) -> Option<IconPixels> {
    let probe = icons_dir.parent()?.join("blank-icon-probe.moa-unknown-type");
    std::fs::write(&probe, b"").ok()?;
    let px = shell::extract_icon_rgba(&probe.to_string_lossy(), size);
    let _ = std::fs::remove_file(&probe);
    px
}

/// Throw away icons made by an older, buggier version of the picker.
fn check_cache_version(icons_dir: &Path) {
    let marker = icons_dir.join(".cache-version");
    let current = std::fs::read_to_string(&marker).unwrap_or_default();
    if current.trim() != CACHE_VERSION {
        clear_cache(icons_dir);
        let _ = std::fs::write(&marker, CACHE_VERSION);
    }
}

// ---------------------------------------------------------------- 0.16.0: icons of any program file

/// Pixel size of the small icons in lists (작업 관리 · 프로그램 지우기): shown at 20px, sharp up to 200%.
const LIST_ICON_PX: i32 = 48;
/// Icons are kept per file version, so old ones pile up slowly. Past this many, start over.
const MAX_LIST_ICONS: usize = 4000;

/// Only a program or icon file on a drive of this PC. A network path (`\\server\…`) could hang or
/// send the user's sign-in to someone else's computer, so it is never touched.
pub fn is_icon_file(path: &str) -> bool {
    let b = path.as_bytes();
    let low = path.to_ascii_lowercase();
    b.len() > 4 && b[0].is_ascii_alphabetic() && b[1] == b':' && (b[2] == b'\\' || b[2] == b'/') && (low.ends_with(".exe") || low.ends_with(".ico"))
}

/// The cached picture's name: changes when the program is updated (time or size), so the icon follows.
fn list_icon_id(path: &str, mtime_ms: u64, size: u64) -> String {
    crate::util::stable_id("file", &format!("{path}|{mtime_ms}|{size}"))
}

/// Icons for program files: path → picture in `dir`. Files without a usable icon are left out
/// (the list shows a coloured letter tile instead).
pub fn file_icons(paths: &[String], dir: &Path) -> std::collections::HashMap<String, String> {
    static BLANK: std::sync::OnceLock<Option<IconPixels>> = std::sync::OnceLock::new();
    let mut out = std::collections::HashMap::new();
    if std::fs::create_dir_all(dir).is_err() {
        return out;
    }
    shell::com_init();
    let blank = BLANK.get_or_init(|| {
        if std::fs::read_dir(dir).map(|d| d.count()).unwrap_or(0) > MAX_LIST_ICONS {
            clear_cache(dir);
        }
        blank_icon(dir, LIST_ICON_PX)
    });
    for path in paths.iter().filter(|p| is_icon_file(p)) {
        let Ok(meta) = std::fs::metadata(path) else { continue };
        let mtime = meta.modified().ok().and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok()).map(|d| d.as_millis() as u64).unwrap_or(0);
        let png = dir.join(format!("{}.png", list_icon_id(path, mtime, meta.len())));
        let ok = png.is_file()
            || shell::extract_icon_rgba(path, LIST_ICON_PX).is_some_and(|px| !blank.as_ref().is_some_and(|b| px.looks_like(b)) && px.save_png(&png));
        if ok {
            out.insert(path.clone(), png.to_string_lossy().to_string());
        }
    }
    out
}

/// Delete cached icon files (used by "refresh icons").
pub fn clear_cache(icons_dir: &Path) {
    if let Ok(rd) = std::fs::read_dir(icons_dir) {
        for f in rd.flatten() {
            let _ = std::fs::remove_file(f.path());
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn list_icons_only_from_program_files_on_this_pc() {
        for ok in [r"C:\Program Files\Foo\foo.exe", r"d:\a.ICO", "C:/x/y.EXE"] {
            assert!(is_icon_file(ok), "{ok}");
        }
        for no in [r"\\server\share\a.exe", r"C:\x\y.dll", r"C:\x\y.lnk", "foo.exe", "", "C:.exe", r"\\?\C:\a.exe", "https://a/b.exe"] {
            assert!(!is_icon_file(no), "{no}");
        }
        assert_ne!(list_icon_id("C:\\a.exe", 1, 10), list_icon_id("C:\\a.exe", 2, 10), "업데이트하면 새 아이콘");
        assert_eq!(list_icon_id("C:\\A.exe", 1, 10), list_icon_id("c:\\a.EXE", 1, 10));
    }

    #[test]
    fn missing_files_have_no_icon() {
        let dir = std::env::temp_dir().join("moa-file-icons-test");
        assert!(file_icons(&[r"C:\none\gone.exe".into(), r"\\server\x.exe".into()], &dir).is_empty());
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn finds_newest_squirrel_app_folder() {
        let root = std::env::temp_dir().join(format!("moa-squirrel-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&root);
        for v in ["app-1.0.9175", "app-1.0.10003", "app-1.0.9200"] {
            std::fs::create_dir_all(root.join(v)).unwrap();
            std::fs::write(root.join(v).join("Discord.exe"), b"x").unwrap();
        }
        std::fs::write(root.join("Update.exe"), b"x").unwrap();
        let target = root.join("Update.exe").to_string_lossy().to_string();
        let found = squirrel_app_exe(&target, "--processStart Discord.exe").unwrap();
        assert!(found.ends_with("app-1.0.10003/Discord.exe") || found.ends_with(r"app-1.0.10003\Discord.exe"));
        assert!(squirrel_app_exe(&target, "--something-else").is_none());
        assert_eq!(process_start_arg(r#"--processStart "Slack.exe""#).as_deref(), Some("Slack.exe"));
        let _ = std::fs::remove_dir_all(&root);
    }

    #[test]
    fn blank_page_comparison() {
        let a = IconPixels { w: 2, h: 1, rgba: vec![255, 255, 255, 255, 0, 0, 0, 0] };
        let mut b = a.clone();
        b.rgba[0] = 250;
        assert!(a.looks_like(&b));
        let c = IconPixels { w: 2, h: 1, rgba: vec![88, 101, 242, 255, 88, 101, 242, 255] };
        assert!(!a.looks_like(&c));
    }
}
