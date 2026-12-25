//! Epic Games Launcher: one JSON `.item` manifest per installed game.

use crate::models::{FoundEntry, Kind, Source};
use crate::util::stable_id;
use serde::Deserialize;
use std::path::PathBuf;

#[derive(Deserialize, Default)]
#[serde(default)]
struct Manifest {
    #[serde(rename = "DisplayName")]
    display_name: String,
    #[serde(rename = "AppName")]
    app_name: String,
    #[serde(rename = "MainGameAppName")]
    main_game_app_name: String,
    #[serde(rename = "InstallLocation")]
    install_location: String,
    #[serde(rename = "LaunchExecutable")]
    launch_executable: String,
    #[serde(rename = "CatalogNamespace")]
    catalog_namespace: String,
    #[serde(rename = "CatalogItemId")]
    catalog_item_id: String,
    #[serde(rename = "AppCategories")]
    app_categories: Vec<String>,
    #[serde(rename = "bIsIncompleteInstall")]
    incomplete: bool,
}

pub fn manifests_dir() -> Option<PathBuf> {
    let pd = std::env::var("ProgramData").ok()?;
    let d = PathBuf::from(pd).join(r"Epic\EpicGamesLauncher\Data\Manifests");
    d.is_dir().then_some(d)
}

pub fn scan() -> Vec<FoundEntry> {
    let Some(dir) = manifests_dir() else {
        return Vec::new();
    };
    let Ok(rd) = std::fs::read_dir(dir) else {
        return Vec::new();
    };
    let mut out = Vec::new();
    for f in rd.flatten() {
        let p = f.path();
        if p.extension().map(|e| e != "item").unwrap_or(true) {
            continue;
        }
        let Ok(bytes) = std::fs::read(&p) else { continue };
        let Ok(m) = serde_json::from_slice::<Manifest>(&bytes) else { continue };
        if m.display_name.is_empty() || m.app_name.is_empty() || m.incomplete {
            continue;
        }
        // DLC manifests point at their parent game.
        if !m.main_game_app_name.is_empty() && m.main_game_app_name != m.app_name {
            continue;
        }
        let install = PathBuf::from(&m.install_location);
        if !install.is_dir() {
            continue;
        }
        let exe = install.join(&m.launch_executable);
        let uri = format!(
            "com.epicgames.launcher://apps/{}%3A{}%3A{}?action=launch&silent=true",
            m.catalog_namespace, m.catalog_item_id, m.app_name
        );
        let is_game = m.app_categories.iter().any(|c| c.eq_ignore_ascii_case("games"))
            || m.app_categories.is_empty();
        out.push(FoundEntry {
            id: stable_id("epic", &m.app_name),
            name: m.display_name,
            source: Source::Epic,
            kind: if is_game { Kind::Game } else { Kind::App },
            target: uri.clone(),
            args: None,
            work_dir: None,
            location: Some(if exe.is_file() { exe.to_string_lossy().to_string() } else { m.install_location.clone() }),
            icon_source: exe.is_file().then(|| exe.to_string_lossy().to_string()),
            icon_image: None,
            dedup_key: Some(uri.to_lowercase()),
            installed: crate::util::file_created_ms(&install),
        });
    }
    out
}
