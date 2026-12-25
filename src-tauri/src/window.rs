//! Showing / hiding the popup window, and the window-size buttons.

use crate::geometry::{self, Frame, Rect, Span};
use crate::models::WindowSize;
use crate::state::AppState;
use crate::util::now_ms;
use std::sync::atomic::Ordering;
use tauri::{AppHandle, Emitter, Manager, Monitor, PhysicalPosition, PhysicalSize, WebviewWindow};
use tauri_plugin_window_state::{AppHandleExt, StateFlags};

pub const MAIN: &str = "main";
pub const EVENT_SHOWN: &str = "launcher:shown";
/// 0.4.1: sent when the window goes away — the page tidies up (empties the search box, closes menus) while nobody sees it.
pub const EVENT_HIDDEN: &str = "launcher:hidden";
/// Sent with a WindowSize whenever maximized / tall changes.
pub const EVENT_SIZE: &str = "launcher:window-size";
/// Height to fall back to when leaving "tall" with nothing saved.
/// Logical pixels, same as the height in tauri.conf.json.
const DEFAULT_HEIGHT: f64 = 600.0;

pub fn main_window(app: &AppHandle) -> Option<WebviewWindow> {
    app.get_webview_window(MAIN)
}

pub fn show(app: &AppHandle) {
    let Some(w) = main_window(app) else { return };
    // Popup mode opens in the middle of the screen with the mouse; window mode
    // stays wherever the user put it.
    let popup_mode = app.state::<AppState>().settings().hide_on_blur;
    if popup_mode && !w.is_maximized().unwrap_or(false) {
        let tall = state_of(&w).tall;
        center_on_cursor_monitor(&w, tall);
    }
    if w.is_minimized().unwrap_or(false) {
        let _ = w.unminimize();
    }
    let _ = w.show();
    let _ = w.set_focus();
    let _ = app.emit(EVENT_SHOWN, ());
}

/// Popup mode: no taskbar button (it disappears on its own anyway).
/// Window mode: taskbar button, so it can be found when behind other windows.
pub fn apply_mode(app: &AppHandle, popup_mode: bool) {
    if let Some(w) = main_window(app) {
        let _ = w.set_skip_taskbar(popup_mode);
    }
}

/// Blur behind the (transparent) window. The see-through amount itself is
/// CSS (`--bg-alpha` in app.css); this only adds Windows' blur material.
/// Mica exists on Windows 11 only; on Windows 10 it quietly does nothing.
pub fn apply_backdrop(app: &AppHandle, backdrop: &str, theme: &str) {
    use tauri::window::{Effect, EffectsBuilder};
    let Some(w) = main_window(app) else { return };
    let dark = theme != "light";
    let effect = match backdrop {
        "acrylic" => Some(Effect::Acrylic),
        "mica" => Some(if dark { Effect::MicaDark } else { Effect::MicaLight }),
        _ => None,
    };
    let result = match effect {
        Some(e) => w.set_effects(EffectsBuilder::new().effect(e).build()),
        None => w.set_effects(None),
    };
    if let Err(e) = result {
        eprintln!("[window] backdrop '{backdrop}' not applied: {e}");
    }
}

/// 📌 button: keep the launcher above all other windows.
pub fn set_always_on_top(app: &AppHandle, on: bool) {
    if let Some(w) = main_window(app) {
        let _ = w.set_always_on_top(on);
    }
}

/// 0.8.0: come back to the front where it is (after an uninstaller). If the person hid it meanwhile, leave it.
pub fn bring_back(app: &AppHandle) {
    let Some(w) = main_window(app) else { return };
    if w.is_visible().unwrap_or(false) {
        let _ = w.unminimize();
        let _ = w.set_focus();
    }
}

/// 0.26.0: to the front, opened if it was hidden.
pub fn front(app: &AppHandle) {
    if main_window(app).is_some_and(|w| w.is_visible().unwrap_or(false)) {
        bring_back(app);
    } else {
        show(app);
    }
}

/// 0.18.0 영상: the whole screen, without the taskbar. Not remembered between runs.
pub fn set_fullscreen(app: &AppHandle, on: bool) -> bool {
    let Some(w) = main_window(app) else { return false };
    if w.is_fullscreen().unwrap_or(false) != on {
        let _ = w.set_fullscreen(on);
    }
    w.is_fullscreen().unwrap_or(on)
}

pub fn hide(app: &AppHandle) {
    set_fullscreen(app, false); // else the size of the whole screen would be remembered
    if let Some(w) = main_window(app) {
        let _ = w.hide();
        let _ = app.emit(EVENT_HIDDEN, ());
    }
    remember(app);
}

/// What tauri-plugin-window-state keeps between runs.
pub const REMEMBERED: StateFlags =
    StateFlags::SIZE.union(StateFlags::POSITION).union(StateFlags::MAXIMIZED);

/// Save size/position now. The plugin also saves on quit, but hiding is the
/// last thing many sessions do before Windows shuts down.
pub fn remember(app: &AppHandle) {
    if let Err(e) = app.save_window_state(REMEMBERED) {
        eprintln!("[window] could not save window size/position: {e}");
    }
}

/// Hotkey behaviour: open if hidden or in the background, close if in front.
pub fn toggle(app: &AppHandle) {
    let Some(w) = main_window(app) else { return };
    let visible = w.is_visible().unwrap_or(false);
    let focused = w.is_focused().unwrap_or(false);
    if visible && focused {
        hide(app);
    } else {
        show(app);
    }
}

/// Clicking the tray icon first takes focus away from our window, which hides
/// it (hide-on-blur). Without this check the click would re-open it at once.
pub fn toggle_from_tray(app: &AppHandle) {
    let st = app.state::<AppState>();
    let just_hidden = now_ms().saturating_sub(st.last_blur_hide.load(Ordering::SeqCst)) < 400;
    if just_hidden {
        return;
    }
    toggle(app);
}

/// Open on the monitor the mouse is on (handy with several screens).
/// A tall window stays tall, filling that monitor's height.
fn center_on_cursor_monitor(w: &WebviewWindow, tall: bool) {
    let placed = (|| -> Option<()> {
        let cursor = w.cursor_position().ok()?;
        let monitors = w.available_monitors().ok()?;
        let m = monitors.into_iter().find(|m| {
            let p = m.position();
            let s = m.size();
            cursor.x >= p.x as f64
                && cursor.x < (p.x + s.width as i32) as f64
                && cursor.y >= p.y as f64
                && cursor.y < (p.y + s.height as i32) as f64
        })?;
        if tall {
            let f = frame(w)?;
            place(w, f, geometry::tall_centered(f.visible, work_rect(&m)));
            return Some(());
        }
        let size = w.outer_size().ok()?;
        let (mp, ms) = (m.position(), m.size());
        let x = mp.x + (ms.width as i32 - size.width as i32) / 2;
        // Slightly above the middle feels more natural for a launcher.
        let y = mp.y + ((ms.height as i32 - size.height as i32) * 2 / 5).max(0);
        w.set_position(PhysicalPosition::new(x, y)).ok()
    })();
    if placed.is_none() {
        let _ = w.center();
    }
}

// ---- window-size buttons -------------------------------------------------
// All math works on the visible (client) area; see geometry::Frame for why.

fn frame(w: &WebviewWindow) -> Option<Frame> {
    let p = w.inner_position().ok()?;
    let s = w.inner_size().ok()?;
    let o = w.outer_position().ok()?;
    Some(Frame { visible: Rect { x: p.x, y: p.y, w: s.width, h: s.height }, outer_x: o.x, outer_y: o.y })
}

/// The screen minus the taskbar.
fn work_rect(m: &Monitor) -> Rect {
    let a = m.work_area();
    Rect { x: a.position.x, y: a.position.y, w: a.size.width, h: a.size.height }
}

/// Work area and scale of the monitor the window is (mostly) on.
fn current_work(w: &WebviewWindow) -> Option<(Rect, f64)> {
    let m = w.current_monitor().ok()??;
    Some((work_rect(&m), m.scale_factor()))
}

/// Put the visible area at `target`. Position first: if that lands on a
/// monitor with another DPI, Windows rescales the window, and the size set
/// next still wins.
fn place(w: &WebviewWindow, f: Frame, target: Rect) {
    let (x, y) = geometry::outer_origin(f, target);
    let _ = w.set_position(PhysicalPosition::new(x, y));
    let _ = w.set_size(PhysicalSize::new(target.w, target.h));
}

fn state_of(w: &WebviewWindow) -> WindowSize {
    let maximized = w.is_maximized().unwrap_or(false);
    let tall = !maximized
        && match (frame(w), current_work(w)) {
            (Some(f), Some((work, _))) => geometry::is_tall(f.visible, work),
            _ => false,
        };
    WindowSize { maximized, tall }
}

pub fn size_state(app: &AppHandle) -> WindowSize {
    main_window(app).map(|w| state_of(&w)).unwrap_or_default()
}

/// Tell the UI when maximized / tall changed. Called after the buttons and
/// on every move/resize (double-click on the top bar, Win+↑, dragging edges).
pub fn report_size(app: &AppHandle) -> WindowSize {
    let now = size_state(app);
    let code = now.maximized as u8 | (now.tall as u8) << 1;
    let st = app.state::<AppState>();
    if st.last_window_size.swap(code, Ordering::SeqCst) != code {
        let _ = app.emit(EVENT_SIZE, now);
    }
    now
}

/// "최대화" button. Same as double-clicking the top bar.
pub fn toggle_maximize(app: &AppHandle) -> WindowSize {
    if let Some(w) = main_window(app) {
        let _ = if w.is_maximized().unwrap_or(false) { w.unmaximize() } else { w.maximize() };
    }
    report_size(app)
}

/// "세로로 최대화" button: fill the screen from top to bottom, keeping the
/// width. Pressing it again brings back the previous top and height.
pub fn toggle_tall(app: &AppHandle) -> WindowSize {
    let Some(w) = main_window(app) else { return WindowSize::default() };
    if w.is_maximized().unwrap_or(false) {
        let _ = w.unmaximize();
        // Restored straight into a tall window: that is what was asked for.
        if state_of(&w).tall {
            return report_size(app);
        }
    }
    let (Some(f), Some((work, scale))) = (frame(&w), current_work(&w)) else {
        return report_size(app);
    };
    let win = f.visible;
    let st = app.state::<AppState>();
    let mut saved = st.tall_restore.lock().unwrap_or_else(|p| p.into_inner());
    let target = if geometry::is_tall(win, work) {
        let fallback = (DEFAULT_HEIGHT * scale).round() as u32;
        geometry::restore_rect(win, saved.take(), work, fallback)
    } else {
        *saved = Some(Span { y: win.y, h: win.h });
        geometry::tall_rect(win, work)
    };
    drop(saved);
    place(&w, f, target);
    report_size(app)
}
