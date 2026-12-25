//! Functions the frontend can call with `invoke("name", { ...args })`.
//! The TypeScript wrappers are in src/lib/api.ts — keep both in sync.

use crate::mediainfo::{self, MediaKind};
use crate::models::{
    AppInfo, BangjuStatus, DropResult, FolderCandidate, FoundEntry, Kind, LibrarySnapshot, NewEntry, Settings,
    Source, WallpaperState, WindowSize,
};
use crate::scanner::{folders, startmenu};
use crate::state::AppState;
use crate::store::{load_json, save_json};
use crate::util::now_ms;
use crate::{engine, hotkey, icons, locale, marks, media, playwatch, quit, scan, shell, video, wallpaper, window};
use std::path::Path;
use std::sync::atomic::Ordering;
use tauri::{AppHandle, Emitter, Manager, State};
use tauri_plugin_autostart::ManagerExt as _;
use tauri_plugin_dialog::DialogExt;

type CmdResult<T = ()> = Result<T, String>;

// ---------- library ----------

#[tauri::command]
pub fn get_library(state: State<'_, AppState>) -> LibrarySnapshot {
    let scanning = state.scanning.load(Ordering::SeqCst);
    state.lib().snapshot(&state.paths.icons_dir, scanning)
}

#[tauri::command]
pub fn rescan(app: AppHandle) {
    scan::start(&app);
}

/// Delete cached icons and extract them again.
#[tauri::command]
pub fn refresh_icons(app: AppHandle, state: State<'_, AppState>) {
    icons::clear_cache(&state.paths.icons_dir);
    icons::clear_cache(&state.paths.icons_dir.join("files"));
    if let Ok(mut f) = state.failed_icons.lock() {
        f.clear();
    }
    scan::start(&app);
}

#[tauri::command]
pub fn launch_app(
    app: AppHandle,
    state: State<'_, AppState>,
    id: String,
    as_admin: Option<bool>,
    japanese: Option<bool>,
) -> CmdResult {
    let entry = state
        .lib()
        .find(&id)
        .cloned()
        .ok_or("이 앱을 목록에서 찾을 수 없어요.")?;
    let verb = if as_admin.unwrap_or(false) { "runas" } else { "open" };
    // 0.7.0: `japanese` = only this time; None = what the person chose for this game
    let ja = japanese.unwrap_or_else(|| state.lib().state(&id).is_some_and(|s| s.japanese));
    if ja {
        let p = japanese_plan(&state, &entry)?;
        shell::shell_execute(&p.target, Some(&p.args), Some(&p.work_dir), verb)?;
    } else {
        shell::shell_execute(&entry.target, entry.args.as_deref(), entry.work_dir.as_deref(), verb)?;
    }
    let (name, kind) = {
        let mut lib = state.lib();
        let st = lib.state_mut(&id);
        st.launch_count += 1;
        st.last_launched = now_ms();
        let who = (st.custom_name.clone().unwrap_or_else(|| entry.name.clone()), st.kind_override.unwrap_or(entry.kind));
        state.save_data(&lib);
        who
    };
    playwatch::launched(&app, &entry, name, kind); // 0.11.0: a game → how long it is played
    let hide = state.settings().hide_after_launch && !state.keep_open.load(Ordering::SeqCst);
    if hide {
        window::hide(&app);
    }
    scan::notify_ui(&app);
    Ok(())
}

/// 0.11.0: how much play time is written down so far (settings).
#[tauri::command]
pub fn play_summary(state: State<'_, AppState>) -> playwatch::Summary {
    playwatch::summary(&state)
}

/// 0.12.0: every play written down, what is being played now, and the marks (하는 중·다 한 것 …).
#[tauri::command]
pub async fn play_log(app: AppHandle) -> playwatch::PlayLog {
    playwatch::log(&app.state::<AppState>())
}

/// 0.12.0: put one mark on games ("" = take it off). Returns how many changed.
#[tauri::command]
pub fn set_game_mark(app: AppHandle, state: State<'_, AppState>, items: Vec<marks::MarkItem>, mark: String) -> CmdResult<usize> {
    let file = state.paths.marks_file();
    let mut all: marks::Marks = load_json(&file);
    let n = marks::set(&mut all, &items, &mark, now_ms())?;
    if n > 0 {
        save_json(&file, &all)?;
        let _ = app.emit(playwatch::EVENT_PLAYS, ());
    }
    Ok(n)
}

// ---------- 0.7.0: 일본어 환경으로 켜기 (locale.rs) ----------

fn locale_tools_now(state: &AppState) -> locale::Tools {
    let s = state.settings();
    let base = Path::new(&s.bangju_dir).parent().map(Path::to_path_buf).unwrap_or_default();
    locale::tools(&s.locale_dir, &base)
}

fn japanese_plan(state: &AppState, entry: &FoundEntry) -> Result<locale::Plan, String> {
    let is_lnk = entry.target.to_lowercase().ends_with(".lnk");
    let (exe, args) = if is_lnk {
        shell::resolve_lnk(Path::new(&entry.target)).filter(|(t, _)| !t.is_empty()).ok_or("바로 가기가 가리키는 실행 파일을 찾지 못했어요.")?
    } else {
        (entry.target.clone(), entry.args.clone().unwrap_or_default())
    };
    let bits = locale::exe_bits(Path::new(&exe));
    if bits.is_none() && exe.to_lowercase().ends_with(".exe") && !Path::new(&exe).exists() {
        return Err("파일을 찾을 수 없어요. 프로그램이 삭제되었거나 옮겨졌을 수 있어요.".into());
    }
    locale::plan(&exe, Some(&args), entry.work_dir.as_deref(), bits, &locale_tools_now(state))
}

/// Which of the two tools are on this PC (settings).
#[tauri::command]
pub fn locale_tools(state: State<'_, AppState>) -> locale::Tools {
    locale_tools_now(&state)
}

/// Remember "일본어 환경으로 켜기" for one entry. Turning it on checks that the right tool is there.
#[tauri::command]
pub fn set_japanese(app: AppHandle, state: State<'_, AppState>, id: String, on: bool) -> CmdResult {
    if on {
        let entry = state.lib().find(&id).cloned().ok_or("이 앱을 목록에서 찾을 수 없어요.")?;
        japanese_plan(&state, &entry)?;
    }
    edit(&app, &state, &id, |s| s.japanese = on);
    Ok(())
}

#[tauri::command]
pub fn open_location(state: State<'_, AppState>, id: String) -> CmdResult {
    let entry = state.lib().find(&id).cloned().ok_or("앱을 찾을 수 없어요.")?;
    let loc = entry
        .location
        .or_else(|| Path::new(&entry.target).exists().then(|| entry.target.clone()))
        .ok_or("이 앱은 파일 위치가 없어요 (스토어 앱 등).")?;
    shell::reveal(&loc)
}

// ---------- per-app edits ----------

fn edit(app: &AppHandle, state: &AppState, id: &str, f: impl FnOnce(&mut crate::models::UserState)) {
    {
        let mut lib = state.lib();
        f(lib.state_mut(id));
        state.save_data(&lib);
    }
    scan::notify_ui(app);
}

#[tauri::command]
pub fn set_pinned(app: AppHandle, state: State<'_, AppState>, id: String, pinned: bool) {
    let next = state.lib().max_pin_order() + 1;
    edit(&app, &state, &id, |s| {
        s.pinned = pinned;
        if pinned {
            s.pin_order = next;
        }
    });
}

/// Save the order of pinned apps (ids in display order).
#[tauri::command]
pub fn reorder_pins(app: AppHandle, state: State<'_, AppState>, ids: Vec<String>) {
    {
        let mut lib = state.lib();
        for (i, id) in ids.iter().enumerate() {
            let s = lib.state_mut(id);
            s.pinned = true;
            s.pin_order = i as i64 + 1;
        }
        state.save_data(&lib);
    }
    scan::notify_ui(&app);
}

#[tauri::command]
pub fn rename_app(app: AppHandle, state: State<'_, AppState>, id: String, name: Option<String>) {
    let name = name.map(|n| n.trim().to_string()).filter(|n| !n.is_empty());
    edit(&app, &state, &id, |s| s.custom_name = name);
}

#[tauri::command]
pub fn set_hidden(app: AppHandle, state: State<'_, AppState>, id: String, hidden: bool) {
    edit(&app, &state, &id, |s| {
        s.hidden = hidden;
        if hidden {
            s.pinned = false;
        }
    });
}

#[tauri::command]
pub fn set_kind(app: AppHandle, state: State<'_, AppState>, id: String, kind: Option<Kind>) {
    edit(&app, &state, &id, |s| s.kind_override = kind);
}

#[tauri::command]
pub fn set_app_categories(
    app: AppHandle,
    state: State<'_, AppState>,
    id: String,
    categories: Vec<String>,
) {
    edit(&app, &state, &id, |s| s.categories = categories);
}

/// Remove a manual/folder entry, or hide a scanned one.
#[tauri::command]
pub fn remove_entry(app: AppHandle, state: State<'_, AppState>, id: String) {
    {
        let mut lib = state.lib();
        let removable = lib
            .find(&id)
            .map(|e| matches!(e.source, Source::Manual | Source::Folder))
            .unwrap_or(false);
        if removable {
            lib.remove_manual(&id);
        } else {
            let s = lib.state_mut(&id);
            s.hidden = true;
            s.pinned = false;
        }
        state.save_data(&lib);
    }
    scan::notify_ui(&app);
}

// ---------- categories (tabs) ----------

#[tauri::command]
pub fn add_category(app: AppHandle, state: State<'_, AppState>, name: String) -> CmdResult {
    let name = name.trim().to_string();
    if name.is_empty() {
        return Err("이름을 입력해 주세요.".into());
    }
    {
        let mut lib = state.lib();
        if lib.data.categories.iter().any(|c| c == &name) {
            return Err("이미 있는 카테고리예요.".into());
        }
        lib.data.categories.push(name);
        state.save_data(&lib);
    }
    scan::notify_ui(&app);
    Ok(())
}

#[tauri::command]
pub fn rename_category(
    app: AppHandle,
    state: State<'_, AppState>,
    old: String,
    new: String,
) -> CmdResult {
    let new = new.trim().to_string();
    if new.is_empty() {
        return Err("이름을 입력해 주세요.".into());
    }
    {
        let mut lib = state.lib();
        if old != new && lib.data.categories.iter().any(|c| c == &new) {
            return Err("이미 있는 카테고리예요.".into());
        }
        for c in lib.data.categories.iter_mut() {
            if *c == old {
                *c = new.clone();
            }
        }
        for s in lib.data.user_state.values_mut() {
            for c in s.categories.iter_mut() {
                if *c == old {
                    *c = new.clone();
                }
            }
        }
        state.save_data(&lib);
    }
    scan::notify_ui(&app);
    Ok(())
}

#[tauri::command]
pub fn delete_category(app: AppHandle, state: State<'_, AppState>, name: String) {
    {
        let mut lib = state.lib();
        lib.data.categories.retain(|c| c != &name);
        for s in lib.data.user_state.values_mut() {
            s.categories.retain(|c| c != &name);
        }
        state.save_data(&lib);
    }
    scan::notify_ui(&app);
}

/// Save tab order.
#[tauri::command]
pub fn reorder_categories(app: AppHandle, state: State<'_, AppState>, names: Vec<String>) {
    {
        let mut lib = state.lib();
        let mut ordered: Vec<String> = names
            .into_iter()
            .filter(|n| lib.data.categories.contains(n))
            .collect();
        for c in &lib.data.categories {
            if !ordered.contains(c) {
                ordered.push(c.clone());
            }
        }
        lib.data.categories = ordered;
        state.save_data(&lib);
    }
    scan::notify_ui(&app);
}

// ---------- adding programs ----------

/// Native folder picker. Async so it does not block the UI thread.
#[tauri::command]
pub async fn pick_folder(app: AppHandle, title: Option<String>) -> Option<String> {
    let st = app.state::<AppState>();
    st.suppress_hide.store(true, Ordering::SeqCst);
    let mut dialog = app.dialog().file().set_title(title.unwrap_or_else(|| "프로그램이 들어 있는 폴더 선택".into()));
    if let Some(w) = window::main_window(&app) {
        dialog = dialog.set_parent(&w);
    }
    let picked = dialog.blocking_pick_folder();
    st.suppress_hide.store(false, Ordering::SeqCst);
    if let Some(w) = window::main_window(&app) {
        let _ = w.set_focus();
    }
    picked
        .and_then(|p| p.into_path().ok())
        .map(|p| p.to_string_lossy().to_string())
}

/// 0.5.0: pick one picture (a game's own cover). Only the path; 방주 copies the picture.
#[tauri::command]
pub async fn pick_image(app: AppHandle) -> Option<String> {
    let st = app.state::<AppState>();
    st.suppress_hide.store(true, Ordering::SeqCst);
    let mut dialog = app
        .dialog()
        .file()
        .set_title("표지로 쓸 그림 고르기")
        .add_filter("그림", &["jpg", "jpeg", "png", "webp", "gif"]);
    if let Some(w) = window::main_window(&app) {
        dialog = dialog.set_parent(&w);
    }
    let picked = dialog.blocking_pick_file();
    st.suppress_hide.store(false, Ordering::SeqCst);
    if let Some(w) = window::main_window(&app) {
        let _ = w.set_focus();
    }
    picked
        .and_then(|p| p.into_path().ok())
        .map(|p| p.to_string_lossy().to_string())
}

/// 0.12.0: pick files for 이름 바꾸기. Only the paths; 방주 does the renaming.
#[tauri::command]
pub async fn pick_files(app: AppHandle, title: String) -> Vec<String> {
    let st = app.state::<AppState>();
    st.suppress_hide.store(true, Ordering::SeqCst);
    let mut dialog = app.dialog().file().set_title(title);
    if let Some(w) = window::main_window(&app) {
        dialog = dialog.set_parent(&w);
    }
    let picked = dialog.blocking_pick_files();
    st.suppress_hide.store(false, Ordering::SeqCst);
    if let Some(w) = window::main_window(&app) {
        let _ = w.set_focus();
    }
    picked
        .unwrap_or_default()
        .into_iter()
        .filter_map(|p| p.into_path().ok())
        .map(|p| p.to_string_lossy().to_string())
        .collect()
}

/// List .exe files in a folder for the "pick programs" dialog.
#[tauri::command]
pub async fn scan_folder(app: AppHandle, path: String, depth: Option<u32>) -> Vec<FolderCandidate> {
    let known = app.state::<AppState>().lib().known_paths();
    let depth = depth.unwrap_or(3);
    tauri::async_runtime::spawn_blocking(move || folders::candidates(&path, depth, &known))
        .await
        .unwrap_or_default()
}

/// Add the programs the user ticked in the folder dialog.
#[tauri::command]
pub fn add_folder_entries(
    app: AppHandle,
    state: State<'_, AppState>,
    items: Vec<NewEntry>,
    is_game: bool,
    pin: bool,
) -> usize {
    let entries = folders::entries_from_selection(&items, is_game);
    let added = {
        let mut lib = state.lib();
        let n = lib.add_manual(entries, pin);
        state.save_data(&lib);
        n
    };
    scan::notify_ui(&app);
    scan::refresh_icons(&app);
    added
}

/// Files/folders dropped onto the window.
#[tauri::command]
pub fn add_dropped_paths(
    app: AppHandle,
    state: State<'_, AppState>,
    paths: Vec<String>,
) -> DropResult {
    let mut folders_out = Vec::new();
    let mut skipped = Vec::new();
    let mut entries = Vec::new();
    for p in paths {
        let path = Path::new(&p);
        if path.is_dir() {
            folders_out.push(p);
            continue;
        }
        match startmenu::shortcut_entry(path, Source::Manual, false) {
            Some(e) => entries.push(e),
            None => skipped.push(p),
        }
    }
    let added = {
        let mut lib = state.lib();
        let n = lib.add_manual(entries, true);
        state.save_data(&lib);
        n
    };
    if added > 0 {
        scan::notify_ui(&app);
        scan::refresh_icons(&app);
    }
    DropResult {
        added,
        folders: folders_out,
        skipped,
    }
}

// ---------- settings & window ----------

#[tauri::command]
pub fn get_settings(state: State<'_, AppState>) -> Settings {
    state.settings().clone()
}

#[tauri::command]
pub fn save_settings(
    app: AppHandle,
    state: State<'_, AppState>,
    settings: Settings,
) -> CmdResult<Settings> {
    let old = state.settings().clone();
    if settings.hotkey != old.hotkey {
        if let Err(e) = hotkey::apply(&app, &settings.hotkey) {
            let _ = hotkey::apply(&app, &old.hotkey);
            return Err(e);
        }
        if let Ok(mut he) = state.hotkey_error.lock() {
            *he = None;
        }
    }
    if settings.autostart != old.autostart {
        let al = app.autolaunch();
        let r = if settings.autostart { al.enable() } else { al.disable() };
        r.map_err(|e| format!("자동 실행 설정을 바꾸지 못했어요: {e}"))?;
    }
    if settings.media_deep != old.media_deep {
        for k in [MediaKind::Photos, MediaKind::Music, MediaKind::Videos] {
            state.media.folders_changed(k);
        }
    }
    let rescan_needed = settings.scan_store_apps != old.scan_store_apps
        || settings.scan_desktop != old.scan_desktop;
    if settings.hide_on_blur != old.hide_on_blur {
        window::apply_mode(&app, settings.hide_on_blur);
    }
    if settings.backdrop != old.backdrop || settings.theme != old.theme {
        window::apply_backdrop(&app, &settings.backdrop, &settings.theme);
    }
    *state.settings() = settings.clone();
    save_json(&state.paths.settings_file(), &settings)?;
    if rescan_needed {
        scan::start(&app);
    }
    Ok(settings)
}

/// 📌 button: stay above other windows, and never hide on focus loss
/// (even in popup mode — needed to drag files in from Explorer).
#[tauri::command]
pub fn set_keep_open(app: AppHandle, state: State<'_, AppState>, keep: bool) {
    state.keep_open.store(keep, Ordering::SeqCst);
    window::set_always_on_top(&app, keep);
}

#[tauri::command]
pub fn hide_window(app: AppHandle) {
    window::hide(&app);
}

/// 0.8.0: keep the window on screen while another window (방주's confirm, an uninstaller) has the focus.
/// Unlike 📌 it does not go above them. `front`: also come back to the front (the uninstaller is done).
#[tauri::command]
pub fn hold_window(app: AppHandle, state: State<'_, AppState>, on: bool, front: bool) {
    state.hold_open.store(on, Ordering::SeqCst);
    if front {
        window::bring_back(&app);
    }
}

/// Window-size buttons in the top bar.
/// action: "maximize" or "tall" toggle that state; anything else just reads it.
#[tauri::command]
pub fn window_size(app: AppHandle, action: String) -> WindowSize {
    match action.as_str() {
        "maximize" => window::toggle_maximize(&app),
        "tall" => window::toggle_tall(&app),
        _ => window::size_state(&app),
    }
}

#[tauri::command]
pub fn open_data_dir(state: State<'_, AppState>) -> CmdResult {
    shell::reveal(&state.paths.data_dir.to_string_lossy())
}

#[tauri::command]
pub fn app_info(app: AppHandle, state: State<'_, AppState>) -> AppInfo {
    AppInfo {
        version: app.package_info().version.to_string(),
        data_dir: state.paths.data_dir.to_string_lossy().to_string(),
        hotkey_error: state.hotkey_error.lock().ok().and_then(|h| h.clone()),
    }
}

/// 0.26.0: the person (or a page with nothing to ask about) ends Moa for good.
#[tauri::command]
pub fn quit_app(app: AppHandle) {
    quit::now(&app);
}

/// 0.26.0: the page got `launcher:quit` and decides from here on.
#[tauri::command]
pub fn quit_heard(app: AppHandle) {
    quit::heard(&app);
}

/// 0.26.0: come to the front where it is, or open if it was hidden (the question before ending).
#[tauri::command]
pub fn front_window(app: AppHandle) {
    window::front(&app);
}

// ---------- 방주 (A단계) ----------

/// Link state for the 방주 tab. Never connects or starts 방주.
#[tauri::command]
pub fn bangju_status(app: AppHandle) -> BangjuStatus {
    engine::status(&app)
}

/// Link to 방주. `start`: start a window-less 방주 if it is not running.
#[tauri::command]
pub async fn bangju_connect(app: AppHandle, start: bool) -> BangjuStatus {
    let _ = engine::connect(&app, start).await; // the error is in the status
    engine::status(&app)
}

#[tauri::command]
pub fn bangju_disconnect(app: AppHandle) -> BangjuStatus {
    engine::disconnect(&app);
    engine::status(&app)
}

/// Any order from 방주's menu card (starts 방주 if needed). Long orders answer {"job": id};
/// progress and results come as `bangju:event`.
#[tauri::command]
pub async fn bangju_call(
    app: AppHandle,
    cmd: String,
    args: Option<serde_json::Value>,
) -> CmdResult<serde_json::Value> {
    if cmd == "history.purge" || cmd == "programs.remove" {
        // 방주 shows its own confirm window (0.4.0 영구 삭제, 0.8.0 프로그램 제거) — let it come to the
        // front (the person decides there)
        shell::allow_foreground();
    }
    let answer = engine::call(&app, &cmd, args.unwrap_or_else(|| serde_json::json!({})), true).await?;
    // 0.19.0: the window may show the pictures and videos 방주 has just found (mediainfo::Found picks the orders)
    app.state::<AppState>().media.learn(&cmd, &answer);
    Ok(answer)
}

// ---------- 바탕화면 변경기 (0.24.0) ----------

/// Something changed there (or the link came or went): the window asks `wallpaper_state` again, if it shows it.
const EVENT_WALLPAPER: &str = "wallpaper:changed";
/// How long a started 바탕화면 변경기 may take until it answers.
const WALLPAPER_START: std::time::Duration = std::time::Duration::from_secs(40);

/// Called once at start: pass its news to the window, and let an unused link go while the window is hidden.
pub fn start_wallpaper(app: &AppHandle) {
    let hub = app.state::<AppState>().wallpaper.clone();
    let a = app.clone();
    hub.on_change(move |what| {
        let _ = a.emit(EVENT_WALLPAPER, what); // "status" | "settings"
    });
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        loop {
            tokio::time::sleep(std::time::Duration::from_secs(30)).await;
            if !app.get_webview_window("main").is_some_and(|w| w.is_visible().unwrap_or(false)) {
                hub.drop_if_idle().await;
            }
        }
    });
}

/// What is on the monitors now. `start`: the person pressed [바탕화면 변경기 켜기] (otherwise it is never started).
#[tauri::command]
pub async fn wallpaper_state(app: AppHandle, start: bool) -> WallpaperState {
    let (hub, dir) = {
        let st = app.state::<AppState>();
        let dir = st.settings().wallpaper_dir.clone();
        (st.wallpaper.clone(), dir)
    };
    let exe = Path::new(&dir).join(wallpaper::EXE);
    let mut status = hub.status().await;
    if start && status.is_err() && hub.current().is_none() {
        status = match start_wallpaper_exe(&exe, &dir) {
            Ok(()) => {
                let since = std::time::Instant::now();
                loop {
                    tokio::time::sleep(std::time::Duration::from_millis(400)).await;
                    let s = hub.status().await;
                    if s.is_ok() {
                        break s;
                    }
                    if since.elapsed() > WALLPAPER_START {
                        break Err("바탕화면 변경기를 켰는데 40초 안에 답이 없어요. 6.10.0 이상인지 확인해 주세요.".into());
                    }
                }
            }
            Err(e) => Err(e),
        };
    }
    let (status, error) = match status {
        Ok(mut s) => {
            let fav = wallpaper::its_files().map(|d| wallpaper::favorites(&d)).unwrap_or_default();
            wallpaper::dress(&mut s, &fav);
            app.state::<AppState>().media.learn("wallpaper.status", &s); // its pictures may be shown
            (Some(s), None)
        }
        Err(e) => (None, Some(e)),
    };
    WallpaperState {
        connected: hub.current().is_some(),
        version: hub.version(),
        installed: exe.is_file(),
        dir,
        error,
        resting: hub.resting(),
        can_set: hub.can_set(),
        status,
    }
}

fn start_wallpaper_exe(exe: &Path, dir: &str) -> CmdResult {
    if !exe.is_file() {
        return Err(format!("이 폴더에 바탕화면 변경기({})가 없어요: {dir}", wallpaper::EXE));
    }
    shell::shell_execute(&exe.to_string_lossy(), None, Some(dir), "open")
}

/// 이전 · 다음 · 즐겨찾기 · 다시 안 보기 · 프로필 · 설정 (0.25.0) · its own windows.
#[tauri::command]
pub async fn wallpaper_order(app: AppHandle, cmd: String, args: Option<serde_json::Value>) -> CmdResult<serde_json::Value> {
    if cmd.starts_with("window.") || cmd == "file.open" {
        shell::allow_foreground(); // let its window come to the front
    }
    let hub = app.state::<AppState>().wallpaper.clone();
    hub.order(&cmd, args.unwrap_or_else(|| serde_json::json!({}))).await
}

/// 멈춤 · 방해 금지 · 다시 시작, pressed by the person ("pause" | "dnd" | "resume"). minutes 0 = until it is started again.
#[tauri::command]
pub async fn wallpaper_hold(app: AppHandle, what: String, monitor: Option<u32>, minutes: Option<u32>) -> CmdResult<String> {
    let hub = app.state::<AppState>().wallpaper.clone();
    hub.person(&what, monitor, minutes.unwrap_or(0)).await
}

fn bangju_games_file(state: &AppState) -> std::path::PathBuf {
    state.paths.bangju_games_file()
}

/// 0.4.0: 방주's game list (`games.list` result) → remembered (so 📦 games still show when 방주 is off)
/// and 방주's folder games put into 게임 (one line per program). Returns how many were added.
#[tauri::command]
pub fn sync_bangju_games(app: AppHandle, state: State<'_, AppState>, list: serde_json::Value) -> usize {
    if list.get("games").and_then(|g| g.as_array()).is_none() {
        return 0;
    }
    let mut keep = list.clone();
    keep["received"] = serde_json::json!(now_ms());
    if let Err(e) = save_json(&bangju_games_file(&state), &keep) {
        eprintln!("[bangju] save game list failed: {e}");
    }
    let games = crate::library::bangju_games_from(&list);
    let scope = crate::library::bangju_scope_from(&list);
    let (added, changed) = {
        let mut lib = state.lib();
        let r = lib.sync_bangju(&games, &scope);
        if r != (0, 0) {
            state.save_data(&lib);
        }
        r
    };
    if added + changed > 0 {
        scan::notify_ui(&app);
    }
    if added > 0 {
        scan::refresh_icons(&app);
    }
    added
}

/// 0.4.0: the last game list from 방주 (null = never got one). Never contacts 방주.
#[tauri::command]
pub fn bangju_games_cached(state: State<'_, AppState>) -> serde_json::Value {
    load_json::<serde_json::Value>(&bangju_games_file(&state))
}

/// 0.4.0: full paths of the programs running now (게임 탭 '실행 중'). Read-only process list.
#[tauri::command]
pub async fn running_exes() -> Vec<String> {
    tauri::async_runtime::spawn_blocking(shell::running_exe_paths).await.unwrap_or_default()
}

/// 0.16.0: small icons for program files (작업 관리 · 프로그램 지우기): path → picture file.
/// Only .exe / .ico on this PC's drives; what has no icon is left out.
#[tauri::command]
pub async fn file_icons(state: State<'_, AppState>, paths: Vec<String>) -> CmdResult<std::collections::HashMap<String, String>> {
    let dir = state.paths.icons_dir.join("files");
    tauri::async_runtime::spawn_blocking(move || icons::file_icons(&paths[..paths.len().min(200)], &dir)).await.map_err(|e| e.to_string())
}

/// 0.4.0: open a folder (세이브 위치) or show a file in Explorer (압축본 위치).
#[tauri::command]
pub fn reveal_path(path: String) -> CmdResult {
    if path.trim().is_empty() || !Path::new(&path).exists() {
        return Err("그 파일이나 폴더를 찾을 수 없어요. 옮겼거나 지웠을 수 있어요.".into());
    }
    shell::reveal(&path)
}

/// 0.11.1: open Windows' recycle bin window (기록 오른쪽 클릭 — only looks, nothing is emptied).
#[tauri::command]
pub fn open_recycle_bin() -> CmdResult {
    shell::shell_execute("shell:RecycleBinFolder", None, None, "open")
}

/// 0.9.0: open one file with its own program (용량 보기: watch a big video before deciding about it).
/// Only pictures, videos, sound, archives and documents — never something that would run (`util::is_viewable`).
#[tauri::command]
pub fn open_file(path: String) -> CmdResult {
    if !Path::new(&path).is_file() {
        return Err("그 파일을 찾을 수 없어요. 옮겼거나 지웠을 수 있어요.".into());
    }
    if !crate::util::is_viewable(&path) {
        return Err("이 파일은 여기서 열지 않아요. [폴더에서 보기]로 확인해 주세요.".into());
    }
    let dir = Path::new(&path).parent().map(|p| p.to_string_lossy().to_string());
    shell::shell_execute(&path, None, dir.as_deref(), "open")
}

/// 0.5.0: open a web page (a game's store page, a web search) in the default browser.
/// https only, so a page address can never start a program. Moa reads nothing from it.
#[tauri::command]
pub fn open_url(url: String) -> CmdResult {
    if !crate::util::is_web_address(&url) {
        return Err("인터넷 주소(https)만 열 수 있어요.".into());
    }
    shell::shell_execute(&url, None, None, "open")
}

/// 0.8.0: where a game or app that 방주 does not remove itself is uninstalled:
/// Steam's uninstall window, the Epic launcher, Windows 설정 → 설치된 앱.
#[tauri::command]
pub fn open_uninstall_page(store: String, appid: Option<String>) -> CmdResult {
    let page = crate::util::uninstall_page(&store, appid.as_deref().unwrap_or("")).ok_or("지우는 화면을 열 수 없어요.")?;
    shell::shell_execute(&page, None, None, "open")
}

/// Open 방주's own window at a screen (starts 방주 if needed).
/// 0.8.0 `program`: 방주 [프로그램 지우기] with that program picked (방주 1.9.0, `programs.find` key).
#[tauri::command]
pub async fn bangju_open(app: AppHandle, tab: Option<String>, program: Option<String>) -> CmdResult {
    shell::allow_foreground(); // let 방주's window come to the front
    engine::call(&app, "show", engine::show_args(tab, program), true).await.map(|_| ())
}

/// 0.11.0: open 방주's window with what was found in 파일 찾기 (방주 1.12.0 `show` action):
/// rename · convert (paths), archive (path of an archive, look inside), search (text + folder).
#[tauri::command]
pub async fn bangju_show(app: AppHandle, action: String, paths: Option<Vec<String>>, path: Option<String>, text: Option<String>) -> CmdResult {
    shell::allow_foreground();
    let args = serde_json::json!({ "action": action, "paths": paths, "path": path, "text": text });
    engine::call(&app, "show", args, true).await.map(|_| ())
}

/// 0.9.0: open 방주's window and start one thing with one folder there (방주 1.10.0 `show` action:
/// dup · unwrap-in · junk · photos · usage), like the Explorer right-click menu does.
#[tauri::command]
pub async fn bangju_open_folder(app: AppHandle, action: String, path: String) -> CmdResult {
    shell::allow_foreground();
    engine::call(&app, "show", serde_json::json!({ "action": action, "path": path }), true).await.map(|_| ())
}

// ---------- 갤러리 · 음악 (0.17.0) ----------

/// The photos or songs in the picked folders. `read`: also look into the new ones (dates, titles) — slower the first time.
#[tauri::command]
pub async fn media_list(app: AppHandle, kind: MediaKind, read: bool) -> CmdResult<serde_json::Value> {
    tauri::async_runtime::spawn_blocking(move || media::list(&app, kind, read)).await.map_err(|e| e.to_string())?
}

/// 0.18.0: what is remembered of those folders, without looking at the disk.
/// Small pictures of these files, made quietly for later ([path, time]). Empty = stop.
#[tauri::command]
pub async fn media_ahead(app: AppHandle, files: Vec<(String, u64)>, size: i32) -> CmdResult<()> {
    tauri::async_runtime::spawn_blocking(move || media::ahead(&app, files, size)).await.map_err(|e| e.to_string())
}

#[tauri::command]
pub async fn media_known(app: AppHandle, kind: MediaKind) -> CmdResult<serde_json::Value> {
    tauri::async_runtime::spawn_blocking(move || media::known_list(&app, kind)).await.map_err(|e| e.to_string())?
}

fn set_media_folders(state: &AppState, kind: MediaKind, change: impl FnOnce(&[String]) -> CmdResult<Vec<String>>) -> CmdResult<Settings> {
    let mut s = state.settings().clone();
    let list = match kind {
        MediaKind::Photos => &mut s.gallery_folders,
        MediaKind::Music => &mut s.music_folders,
        MediaKind::Videos => &mut s.video_folders,
    };
    *list = change(list)?;
    *state.settings() = s.clone();
    state.media.folders_changed(kind);
    save_json(&state.paths.settings_file(), &s)?;
    Ok(s)
}

/// Show one more folder in 갤러리 or 음악. Nothing in the folder is changed.
#[tauri::command]
pub fn add_media_folder(state: State<'_, AppState>, kind: MediaKind, path: String) -> CmdResult<Settings> {
    if !Path::new(&path).is_dir() {
        return Err("폴더를 골라 주세요.".into());
    }
    let windows = std::env::var("SystemRoot").unwrap_or_else(|_| r"C:\Windows".into());
    set_media_folders(&state, kind, |list| mediainfo::add_folder(list, &path, &windows))
}

#[tauri::command]
pub fn remove_media_folder(state: State<'_, AppState>, kind: MediaKind, path: String) -> CmdResult<Settings> {
    set_media_folders(&state, kind, |list| Ok(mediainfo::remove_folder(list, &path)))
}

/// Windows' own 사진 · 음악 folder, offered as the first folder to add.
#[tauri::command]
pub fn media_places(kind: MediaKind) -> Option<String> {
    let dir = match kind {
        MediaKind::Photos => dirs::picture_dir(),
        MediaKind::Music => dirs::audio_dir(),
        MediaKind::Videos => dirs::video_dir(),
    };
    dir.filter(|d| d.is_dir()).map(|d| d.to_string_lossy().to_string())
}

// ---------- 영상 (0.18.0, video.rs) ----------

#[tauri::command]
pub fn set_fullscreen(app: AppHandle, on: bool) -> bool {
    window::set_fullscreen(&app, on)
}

/// Everything here may wait for ffmpeg or the disk, so it runs away from the UI thread.
async fn away<T: Send + 'static>(f: impl FnOnce() -> CmdResult<T> + Send + 'static) -> CmdResult<T> {
    tauri::async_runtime::spawn_blocking(f).await.map_err(|e| e.to_string())?
}

#[tauri::command]
pub async fn video_info(app: AppHandle, path: String) -> CmdResult<crate::videoinfo::VideoInfo> {
    away(move || video::info(&app, &path)).await
}

/// Pieces of mp4 from `from` seconds on. `remake` = the picture too, `safe` = without the graphics card.
#[tauri::command]
pub async fn video_open(app: AppHandle, path: String, from: f64, audio: Option<usize>, remake: bool, safe: bool) -> CmdResult<video::Opened> {
    away(move || video::open(&app, &path, from, audio, remake, safe)).await
}

/// The next piece as plain bytes. Empty = the end.
#[tauri::command]
pub async fn video_read(app: AppHandle, id: u32) -> CmdResult<tauri::ipc::Response> {
    away(move || video::read(&app, id).map(tauri::ipc::Response::new)).await
}

#[tauri::command]
pub async fn video_close(app: AppHandle, id: u32) -> CmdResult {
    away(move || {
        video::close(&app, id);
        Ok(())
    })
    .await
}

/// Subtitle files near the video.
#[tauri::command]
pub async fn video_subtitles(app: AppHandle, path: String) -> CmdResult<Vec<String>> {
    away(move || video::subtitle_files(&app, &path)).await
}

/// `track` given: the subtitle inside the video `path`. Else `path` is a subtitle file.
#[tauri::command]
pub async fn subtitle_text(app: AppHandle, path: String, track: Option<usize>) -> CmdResult<String> {
    away(move || match track {
        Some(n) => video::subtitle_inside(&app, &path, n),
        None => video::subtitle_file(&path),
    })
    .await
}

/// Opening and ending found by comparing the sound with other episodes.
#[tauri::command]
pub async fn video_songs(app: AppHandle, path: String, others: Vec<String>) -> CmdResult<std::collections::HashMap<String, video::Songs>> {
    away(move || video::same_sound(&app, &path, &others)).await
}

/// Where a part marked in another episode is in this one.
#[tauri::command]
pub async fn video_clip(app: AppHandle, path: String, clip: video::Clip) -> CmdResult<Option<[f64; 2]>> {
    away(move || video::same_clip(&app, &path, &clip)).await
}

/// The player was closed: nobody waits for these any more.
#[tauri::command]
pub async fn video_stop(app: AppHandle) -> CmdResult {
    away(move || {
        video::stop(&app, "ear");
        video::stop(&app, "sub");
        Ok(())
    })
    .await
}

#[tauri::command]
pub fn video_notes(app: AppHandle) -> serde_json::Value {
    video::notes(&app)
}

#[tauri::command]
pub fn video_note(app: AppHandle, part: String, key: String, value: serde_json::Value) -> CmdResult {
    video::note(&app, &part, &key, value)
}
