//! Steam games: reads `libraryfolders.vdf` to find every Steam library, then
//! each `appmanifest_<appid>.acf` inside. Launches through `steam://rungameid/`.

use crate::models::{FoundEntry, Kind, Source};
use crate::util::{is_junk_exe, stable_id};
use std::path::{Path, PathBuf};

/// Tools and runtimes that are not games.
const SKIP_APPIDS: &[&str] = &["228980", "1070560", "1391110", "1628350", "1493710", "2180100"];

pub fn steam_root() -> Option<PathBuf> {
    #[cfg(windows)]
    {
        use winreg::enums::HKEY_CURRENT_USER;
        use winreg::RegKey;
        if let Ok(key) = RegKey::predef(HKEY_CURRENT_USER).open_subkey(r"Software\Valve\Steam") {
            if let Ok(p) = key.get_value::<String, _>("SteamPath") {
                let pb = PathBuf::from(p.replace('/', "\\"));
                if pb.is_dir() {
                    return Some(pb);
                }
            }
        }
    }
    let fallback = PathBuf::from(r"C:\Program Files (x86)\Steam");
    fallback.is_dir().then_some(fallback)
}

/// All `steamapps` folders (one per Steam library).
pub fn steamapps_dirs() -> Vec<PathBuf> {
    let Some(root) = steam_root() else {
        return Vec::new();
    };
    let mut libs = vec![root.join("steamapps")];
    let vdf = root.join(r"steamapps\libraryfolders.vdf");
    if let Ok(text) = std::fs::read_to_string(&vdf) {
        for (k, v) in kv_pairs(&text) {
            if k.eq_ignore_ascii_case("path") {
                let p = PathBuf::from(v).join("steamapps");
                if !libs.iter().any(|l| l.to_string_lossy().eq_ignore_ascii_case(&p.to_string_lossy())) {
                    libs.push(p);
                }
            }
        }
    }
    libs.retain(|p| p.is_dir());
    libs
}

pub fn scan() -> Vec<FoundEntry> {
    let Some(root) = steam_root() else {
        return Vec::new();
    };
    let cache = root.join(r"appcache\librarycache");
    let mut out = Vec::new();
    for lib in steamapps_dirs() {
        let Ok(rd) = std::fs::read_dir(&lib) else {
            continue;
        };
        for f in rd.flatten() {
            let fname = f.file_name().to_string_lossy().to_string();
            if !(fname.starts_with("appmanifest_") && fname.ends_with(".acf")) {
                continue;
            }
            let Ok(text) = std::fs::read_to_string(f.path()) else {
                continue;
            };
            let mut appid = String::new();
            let mut name = String::new();
            let mut installdir = String::new();
            for (k, v) in kv_pairs(&text) {
                match k.to_ascii_lowercase().as_str() {
                    "appid" if appid.is_empty() => appid = v,
                    "name" if name.is_empty() => name = v,
                    "installdir" if installdir.is_empty() => installdir = v,
                    _ => {}
                }
            }
            if appid.is_empty() || name.is_empty() || SKIP_APPIDS.contains(&appid.as_str()) {
                continue;
            }
            let lname = name.to_lowercase();
            if lname.starts_with("proton") || lname.starts_with("steam linux runtime") || lname.contains("redistributable") {
                continue;
            }
            let install_path = lib.join("common").join(&installdir);
            let url = format!("steam://rungameid/{appid}");
            out.push(FoundEntry {
                id: stable_id("steam", &appid),
                name,
                source: Source::Steam,
                kind: Kind::Game,
                target: url.clone(),
                args: None,
                work_dir: None,
                location: install_path.is_dir().then(|| install_path.to_string_lossy().to_string()),
                icon_source: main_exe(&install_path),
                icon_image: cached_icon(&cache, &appid),
                dedup_key: Some(url),
                installed: crate::util::file_created_ms(&install_path),
            });
        }
    }
    out
}

/// Steam keeps a small icon per game in appcache/librarycache. Two layouts exist:
/// old: `<appid>_icon.jpg`; new: `<appid>/<40-hex-sha1>.jpg`.
fn cached_icon(cache: &Path, appid: &str) -> Option<String> {
    let old = cache.join(format!("{appid}_icon.jpg"));
    if old.is_file() {
        return Some(old.to_string_lossy().to_string());
    }
    let dir = cache.join(appid);
    let rd = std::fs::read_dir(&dir).ok()?;
    for f in rd.flatten() {
        let p = f.path();
        let stem = p.file_stem().map(|s| s.to_string_lossy().to_string()).unwrap_or_default();
        let is_hash = stem.len() == 40 && stem.chars().all(|c| c.is_ascii_hexdigit());
        if is_hash && p.extension().map(|e| e == "jpg").unwrap_or(false) {
            return Some(p.to_string_lossy().to_string());
        }
    }
    None
}

/// Largest non-helper .exe at the top of the install folder (icon fallback).
fn main_exe(dir: &Path) -> Option<String> {
    let rd = std::fs::read_dir(dir).ok()?;
    rd.flatten()
        .filter_map(|f| {
            let p = f.path();
            let n = p.file_name()?.to_string_lossy().to_lowercase();
            if !n.ends_with(".exe") || is_junk_exe(&n) {
                return None;
            }
            let size = f.metadata().ok()?.len();
            Some((size, p))
        })
        .max_by_key(|(s, _)| *s)
        .map(|(_, p)| p.to_string_lossy().to_string())
}

/// Minimal Valve KeyValues reader: yields every `"key" "value"` pair on a line.
/// Enough for libraryfolders.vdf and appmanifest .acf files.
pub fn kv_pairs(text: &str) -> Vec<(String, String)> {
    let mut out = Vec::new();
    for line in text.lines() {
        let tokens = quoted_tokens(line);
        if tokens.len() == 2 {
            out.push((tokens[0].clone(), tokens[1].clone()));
        }
    }
    out
}

fn quoted_tokens(line: &str) -> Vec<String> {
    let mut tokens = Vec::new();
    let mut chars = line.chars().peekable();
    while let Some(c) = chars.next() {
        if c != '"' {
            continue;
        }
        let mut s = String::new();
        while let Some(c) = chars.next() {
            match c {
                '\\' => {
                    if let Some(n) = chars.next() {
                        s.push(n);
                    }
                }
                '"' => break,
                _ => s.push(c),
            }
        }
        tokens.push(s);
    }
    tokens
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_vdf() {
        let text = r#"
"libraryfolders"
{
	"0"
	{
		"path"		"C:\\Program Files (x86)\\Steam"
		"label"		""
	}
	"1"
	{
		"path"		"D:\\SteamLibrary"
	}
}"#;
        let paths: Vec<_> = kv_pairs(text)
            .into_iter()
            .filter(|(k, _)| k == "path")
            .map(|(_, v)| v)
            .collect();
        assert_eq!(paths, vec![r"C:\Program Files (x86)\Steam", r"D:\SteamLibrary"]);
    }
}
