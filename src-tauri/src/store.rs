//! JSON files on disk. Human-readable on purpose, so you (or another AI) can
//! open them and see exactly what the launcher remembers.
//!
//! Locations (Windows):
//!   %APPDATA%\com.moa.launcher\settings.json   - Settings
//!   %APPDATA%\com.moa.launcher\data.json       - pins, names, categories, manual entries
//!   %APPDATA%\com.moa.launcher\playtime.jsonl - 0.11.0 플레이 시간: 한 번 한 것마다 한 줄 (playtime.rs)
//!   %APPDATA%\com.moa.launcher\playing.json   - 0.11.0 지금 하고 있는 게임 (끝나면 없어진다)
//!   %APPDATA%\com.moa.launcher\marks.json     - 0.12.0 게임 분류 (marks.rs)
//!   %APPDATA%\com.moa.launcher\videos.json   - 0.18.0 how far each video was watched, openings, subtitles (video.rs)
//!   %LOCALAPPDATA%\com.moa.launcher\cache.json - last scan result (rebuilt any time)
//!   %LOCALAPPDATA%\com.moa.launcher\gallery.json · music.json · video.json - 0.17.0 what was read from the files (media.rs, rebuilt any time)
//!   %LOCALAPPDATA%\com.moa.launcher\subs\      - 0.18.0 subtitles taken out of videos (rebuilt any time)
//!   %LOCALAPPDATA%\com.moa.launcher\icons\     - cached icon images

use serde::{de::DeserializeOwned, Serialize};
use std::path::{Path, PathBuf};
use tauri::{AppHandle, Manager};

#[derive(Debug, Clone)]
pub struct Paths {
    pub data_dir: PathBuf,
    pub cache_dir: PathBuf,
    pub icons_dir: PathBuf,
}

impl Paths {
    pub fn resolve(app: &AppHandle) -> Result<Self, String> {
        let data_dir = app.path().app_data_dir().map_err(|e| e.to_string())?;
        let cache_dir = app
            .path()
            .app_local_data_dir()
            .map_err(|e| e.to_string())?;
        let icons_dir = cache_dir.join("icons");
        for d in [&data_dir, &cache_dir, &icons_dir] {
            std::fs::create_dir_all(d).map_err(|e| format!("{}: {e}", d.display()))?;
        }
        Ok(Paths {
            data_dir,
            cache_dir,
            icons_dir,
        })
    }

    pub fn settings_file(&self) -> PathBuf {
        self.data_dir.join("settings.json")
    }
    pub fn data_file(&self) -> PathBuf {
        self.data_dir.join("data.json")
    }
    /// 0.4.0: the last `games.list` answer of 방주.
    pub fn bangju_games_file(&self) -> PathBuf {
        self.data_dir.join("bangju_games.json")
    }
    pub fn playtime_file(&self) -> PathBuf {
        self.data_dir.join("playtime.jsonl")
    }
    pub fn playing_file(&self) -> PathBuf {
        self.data_dir.join("playing.json")
    }
    /// 0.12.0: 게임 분류 (marks.rs)
    pub fn marks_file(&self) -> PathBuf {
        self.data_dir.join("marks.json")
    }
    pub fn cache_file(&self) -> PathBuf {
        self.cache_dir.join("cache.json")
    }
}

/// Load a JSON file. Missing file -> default. Broken file -> backed up as
/// `*.broken.json` and default returned (the app should never fail to start
/// because of a bad file).
pub fn load_json<T: DeserializeOwned + Default>(path: &Path) -> T {
    let Ok(bytes) = std::fs::read(path) else {
        return T::default();
    };
    match serde_json::from_slice(&bytes) {
        Ok(v) => v,
        Err(e) => {
            eprintln!("[store] {} is broken ({e}), starting fresh", path.display());
            let _ = std::fs::copy(path, path.with_extension("broken.json"));
            T::default()
        }
    }
}

/// Write JSON atomically (temp file + rename) so a crash never leaves half a file.
pub fn save_json<T: Serialize>(path: &Path, value: &T) -> Result<(), String> {
    write_json(path, serde_json::to_vec_pretty(value).map_err(|e| e.to_string())?)
}

/// The same without line breaks, for long lists nobody reads by eye.
pub fn save_json_small<T: Serialize>(path: &Path, value: &T) -> Result<(), String> {
    write_json(path, serde_json::to_vec(value).map_err(|e| e.to_string())?)
}

fn write_json(path: &Path, json: Vec<u8>) -> Result<(), String> {
    let tmp = path.with_extension("tmp");
    std::fs::write(&tmp, json).map_err(|e| format!("{}: {e}", tmp.display()))?;
    std::fs::rename(&tmp, path).map_err(|e| format!("{}: {e}", path.display()))
}
