//! Global hotkey (default Alt+Space) that opens/closes the launcher from anywhere.

use tauri::AppHandle;
use tauri_plugin_global_shortcut::{GlobalShortcutExt, Shortcut};

pub const FALLBACK_HOTKEY: &str = "Ctrl+Alt+Space";

/// Replace the current hotkey. On error, nothing is registered.
pub fn apply(app: &AppHandle, hotkey: &str) -> Result<(), String> {
    let shortcut: Shortcut = hotkey
        .parse()
        .map_err(|e| format!("'{hotkey}' 형식을 이해하지 못했어요 ({e})"))?;
    let gs = app.global_shortcut();
    let _ = gs.unregister_all();
    gs.register(shortcut).map_err(|e| {
        format!("'{hotkey}' 단축키를 등록하지 못했어요. 다른 프로그램이 이미 쓰고 있을 수 있어요. ({e})")
    })
}
