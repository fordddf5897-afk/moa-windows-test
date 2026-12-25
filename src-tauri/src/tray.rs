//! System tray icon (bottom-right of the taskbar). The launcher lives here
//! while its window is hidden.

use crate::{quit, scan, window};
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter};

pub const EVENT_OPEN_SETTINGS: &str = "launcher:open-settings";

pub fn create(app: &AppHandle) -> tauri::Result<()> {
    let open = MenuItem::with_id(app, "open", "열기", true, None::<&str>)?;
    let rescan = MenuItem::with_id(app, "rescan", "프로그램 다시 찾기", true, None::<&str>)?;
    let settings = MenuItem::with_id(app, "settings", "설정", true, None::<&str>)?;
    let end = MenuItem::with_id(app, "quit", "완전히 종료", true, None::<&str>)?;
    let sep = PredefinedMenuItem::separator(app)?;
    let menu = Menu::with_items(app, &[&open, &rescan, &settings, &sep, &end])?;

    let mut builder = TrayIconBuilder::with_id("main-tray")
        .tooltip("Moa Launcher")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| match event.id().as_ref() {
            "open" => window::show(app),
            "rescan" => scan::start(app),
            "settings" => {
                window::show(app);
                let _ = app.emit(EVENT_OPEN_SETTINGS, ());
            }
            "quit" => quit::ask(app), // 하던 일이 있으면 창을 띄워 물어본다
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                window::toggle_from_tray(tray.app_handle());
            }
        });
    if let Some(icon) = app.default_window_icon() {
        builder = builder.icon(icon.clone());
    }
    builder.build(app)?;
    Ok(())
}
