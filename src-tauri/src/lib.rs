//! Moa Launcher backend. Start reading here.
//!
//! Module map:
//!   models.rs    data types shared with the frontend
//!   scanner/     finds programs (Start Menu, Desktop, Steam, Epic, Store, folders)
//!   library.rs   merges scan results with the user's pins/names/categories
//!   icons.rs     icon cache
//!   shell.rs     every Windows API call (shortcuts, icons, launching)
//!   scan.rs      runs scans in the background, notifies the UI
//!   watcher.rs   rescans automatically when something is installed/removed
//!   commands.rs  functions the frontend can call
//!   engine.rs    link to 방주's counter (A단계): pipe, start 방주, events → UI
//!   engine_proto.rs  order format of 연결 규칙 v1 (pure, tested in tools/logic-tests)
//!   link.rs      0.24.0 the talking part of a link, shared by engine.rs and wallpaper.rs (tested in tools/logic-tests)
//!   wallpaper.rs 0.24.0 link to 바탕화면 변경기: what is on the monitors, resting during a game (tested in tools/logic-tests)
//!   playtime.rs  0.11.0 플레이 시간: what counts and how (pure, tested in tools/logic-tests)
//!   playwatch.rs 0.11.0 watches a game started from Moa until it ends
//!   marks.rs     0.12.0 게임 분류: 하고 싶은 것 · 하는 중 · 다 한 것 · 그만둔 것 (pure, tested in tools/logic-tests)
//!   media.rs     0.17.0 갤러리 · 음악: the two lists, and the `moamedia` address the window gets pictures and songs from
//!   mediainfo.rs 0.17.0 which files belong, photo dates, song titles, what may be handed out (tested in tools/logic-tests)
//!   video.rs     0.18.0 영상: 방주's ffmpeg for formats the window cannot play, subtitles, openings, how far it was watched
//!   videoinfo.rs 0.18.0 what is in a video, ffmpeg arguments, subtitle letters (pure, tested in tools/logic-tests)
//!   soundmatch.rs 0.18.0 the song two episodes share = the opening (pure, tested in tools/logic-tests)
//!   quit.rs      0.26.0 완전히 종료: ask the page what is still going on, then end
//!   window.rs    show/hide/toggle of the popup, window-size buttons
//!   geometry.rs  math for "세로로 최대화" (tested in tools/logic-tests)
//!   tray.rs      tray icon + menu
//!   hotkey.rs    global hotkey
//!   store.rs     JSON files on disk
//!   state.rs     shared state

mod commands;
mod engine;
mod engine_proto;
mod geometry;
mod hotkey;
mod icons;
mod library;
mod link;
mod locale;
mod marks;
mod media;
mod mediainfo;
mod models;
mod playtime;
mod playwatch;
mod quit;
mod scan;
mod scanner;
mod shell;
mod soundmatch;
mod state;
mod store;
mod thumbs;
mod tray;
mod util;
mod video;
mod videoinfo;
mod wallpaper;
mod watcher;
mod window;

// Real-Windows checks for the GitHub '윈도우 시험' (skipped in a normal cargo test).
#[cfg(all(test, windows))]
mod win_check;

use library::Library;
use models::{DataFile, FoundEntry, Settings};
use state::AppState;
use std::sync::atomic::{AtomicBool, AtomicU64, AtomicU8, Ordering};
use std::sync::Mutex;
use store::{load_json, save_json, Paths};
use tauri::{Manager, WindowEvent};
use tauri_plugin_autostart::MacosLauncher;
use tauri_plugin_global_shortcut::ShortcutState;

/// Command-line flag the autostart entry uses: start hidden in the tray.
const AUTOSTART_FLAG: &str = "--autostart";
/// `moa-launcher.exe --quit`: ends the Moa that is running, like the tray icon's 완전히 종료 (it still asks when something is going on).
const QUIT_FLAG: &str = "--quit";


#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        // Must be first: a second launch just shows the existing window.
        .plugin(tauri_plugin_single_instance::init(|app, args, _cwd| {
            if args.iter().any(|a| a == QUIT_FLAG) {
                quit::ask(app); // the same as the tray icon's 완전히 종료
            } else {
                window::show(app);
            }
        }))
        .plugin(tauri_plugin_autostart::init(
            MacosLauncher::LaunchAgent,
            Some(vec![AUTOSTART_FLAG]),
        ))
        .plugin(tauri_plugin_dialog::init())
        // 0.17.0: pictures and songs from the folders the user picked (media.rs)
        .register_asynchronous_uri_scheme_protocol(media::SCHEME, |ctx, req, responder| {
            let app = ctx.app_handle().clone();
            tauri::async_runtime::spawn(async move { responder.respond(media::serve(app, req).await) });
        })
        // Remembers size, position and maximized between runs
        // (%APPDATA%\com.moa.launcher\.window-state.json). Visibility is ours.
        .plugin(
            tauri_plugin_window_state::Builder::default()
                .with_state_flags(window::REMEMBERED)
                .build(),
        )
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(|app, _shortcut, event| {
                    if event.state() == ShortcutState::Pressed {
                        window::toggle(app);
                    }
                })
                .build(),
        )
        .setup(|app| {
            if std::env::args().any(|a| a == QUIT_FLAG) {
                std::process::exit(0); // nothing was running
            }
            let handle = app.handle().clone();
            let paths = Paths::resolve(&handle)?;

            let settings_exists = paths.settings_file().exists();
            let mut settings: Settings = load_json(&paths.settings_file());
            let migrated = settings.migrate();
            let data: DataFile = load_json(&paths.data_file());
            let cached: Vec<FoundEntry> = load_json(&paths.cache_file());

            // Hotkey: fall back to Ctrl+Alt+Space if the preferred one is taken.
            let mut hotkey_error = None;
            if let Err(e) = hotkey::apply(&handle, &settings.hotkey) {
                if settings.hotkey != hotkey::FALLBACK_HOTKEY
                    && hotkey::apply(&handle, hotkey::FALLBACK_HOTKEY).is_ok()
                {
                    hotkey_error = Some(format!(
                        "{e} 대신 {}로 바꿨어요.",
                        hotkey::FALLBACK_HOTKEY
                    ));
                    settings.hotkey = hotkey::FALLBACK_HOTKEY.into();
                } else {
                    hotkey_error = Some(e);
                }
            }
            if !settings_exists || migrated || hotkey_error.is_some() {
                let _ = save_json(&paths.settings_file(), &settings);
            }
            let popup_mode = settings.hide_on_blur;
            let (backdrop, theme) = (settings.backdrop.clone(), settings.theme.clone());

            app.manage(AppState {
                paths,
                settings: Mutex::new(settings),
                library: Mutex::new(Library {
                    scanned: cached,
                    data,
                }),
                scanning: AtomicBool::new(false),
                rescan_pending: AtomicBool::new(false),
                keep_open: AtomicBool::new(false),
                suppress_hide: AtomicBool::new(false),
                hold_open: AtomicBool::new(false),
                last_blur_hide: AtomicU64::new(0),
                failed_icons: Mutex::new(Default::default()),
                watcher: Mutex::new(None),
                hotkey_error: Mutex::new(hotkey_error),
                tall_restore: Mutex::new(None),
                last_window_size: AtomicU8::new(255),
                bangju: Default::default(),
                wallpaper: wallpaper::Hub::new(handle.package_info().version.to_string()),
                plays: Default::default(),
                plays_on: AtomicBool::new(false),
                media: Default::default(),
                video: Default::default(),
                quit: Default::default(),
            });

            tray::create(&handle)?;
            window::apply_mode(&handle, popup_mode);
            window::apply_backdrop(&handle, &backdrop, &theme);

            // Started by Windows at login -> stay in the tray. Started by the
            // user -> show the window so they see it is running.
            let autostarted = std::env::args().any(|a| a == AUTOSTART_FLAG);
            if !autostarted {
                window::show(&handle);
            }

            scan::start(&handle);
            watcher::start(&handle);
            engine::start_idle_check(&handle);
            commands::start_wallpaper(&handle);
            playwatch::start(&handle);
            Ok(())
        })
        .on_window_event(|window, event| match event {
            WindowEvent::Focused(false) => {
                let app = window.app_handle();
                let st = app.state::<AppState>();
                let hide_on_blur = st.settings().hide_on_blur;
                if hide_on_blur
                    && !window.is_fullscreen().unwrap_or(false) // a video on the whole screen, and a click on the other one
                    && !st.keep_open.load(Ordering::SeqCst)
                    && !st.suppress_hide.load(Ordering::SeqCst)
                    && !st.hold_open.load(Ordering::SeqCst)
                {
                    window::hide(app);
                    st.last_blur_hide.store(util::now_ms(), Ordering::SeqCst);
                }
            }
            // Keeps the maximize / tall buttons right when the size changes
            // some other way (double-click on the top bar, Win+↑, dragging).
            WindowEvent::Resized(_) | WindowEvent::Moved(_) => {
                window::report_size(window.app_handle());
            }
            // ✕ / Alt+F4 / 작업 표시줄의 '창 닫기': always just hides to the tray icon.
            WindowEvent::CloseRequested { api, .. } => {
                api.prevent_close();
                window::hide(window.app_handle());
            }
            _ => {}
        })
        .invoke_handler(tauri::generate_handler![
            commands::get_library,
            commands::rescan,
            commands::refresh_icons,
            commands::launch_app,
            commands::play_summary,
            commands::play_log,
            commands::set_game_mark,
            commands::open_location,
            commands::locale_tools,
            commands::set_japanese,
            commands::set_pinned,
            commands::reorder_pins,
            commands::rename_app,
            commands::set_hidden,
            commands::set_kind,
            commands::set_app_categories,
            commands::remove_entry,
            commands::add_category,
            commands::rename_category,
            commands::delete_category,
            commands::reorder_categories,
            commands::pick_folder,
            commands::scan_folder,
            commands::add_folder_entries,
            commands::add_dropped_paths,
            commands::get_settings,
            commands::save_settings,
            commands::set_keep_open,
            commands::hide_window,
            commands::hold_window,
            commands::window_size,
            commands::open_data_dir,
            commands::app_info,
            commands::quit_app,
            commands::quit_heard,
            commands::front_window,
            commands::bangju_status,
            commands::bangju_connect,
            commands::bangju_disconnect,
            commands::bangju_call,
            commands::bangju_open,
            commands::bangju_open_folder,
            commands::bangju_show,
            commands::open_file,
            commands::sync_bangju_games,
            commands::bangju_games_cached,
            commands::running_exes,
            commands::file_icons,
            commands::reveal_path,
            commands::open_recycle_bin,
            commands::open_url,
            commands::open_uninstall_page,
            commands::pick_image,
            commands::pick_files,
            commands::media_list,
            commands::add_media_folder,
            commands::remove_media_folder,
            commands::media_places,
            commands::media_known,
            commands::media_ahead,
            commands::set_fullscreen,
            commands::video_info,
            commands::video_open,
            commands::video_read,
            commands::video_close,
            commands::video_subtitles,
            commands::subtitle_text,
            commands::video_songs,
            commands::video_clip,
            commands::video_stop,
            commands::video_notes,
            commands::video_note,
            commands::wallpaper_state,
            commands::wallpaper_order,
            commands::wallpaper_hold,
        ])
        .run(tauri::generate_context!())
        .expect("error while running Moa Launcher");
}
