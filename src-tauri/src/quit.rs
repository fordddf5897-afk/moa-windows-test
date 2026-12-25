//! 0.26.0 완전히 종료: 어디서 눌러도(알림 아이콘 → 완전히 종료, 종료 단축키, 설정, `--quit`) 같은 길로 끝난다.
//!
//! 하던 일이 있는지는 화면이 안다 (방주에 맡긴 일 · 하고 있는 게임 · 음악 · 저장하지 않은 설정, src/lib/quit.ts).
//! 그래서 화면에 먼저 묻고, 화면이 물어볼 것이 없다고 하거나 사람이 [종료]를 누르면 `now`가 끝낸다.
//! 화면이 대답하지 못할 때(멈췄거나 아직 안 떴을 때)도 종료는 돼야 하므로, 잠깐 기다렸다가 그냥 끝낸다.

use crate::state::AppState;
use crate::{playwatch, window};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::Duration;
use tauri::{AppHandle, Emitter, Manager};

/// The page answers with `quit_heard` at once, then asks the person or calls `quit_app`.
pub const EVENT_QUIT: &str = "launcher:quit";
/// How long the page may stay silent before Moa ends without it.
const SILENCE: Duration = Duration::from_secs(3);

#[derive(Default)]
pub struct Quit {
    asked: AtomicU64,
    heard: AtomicU64,
}

/// 종료하려고 한다 (화면 밖에서 누른 것: 알림 아이콘, `moa-launcher.exe --quit`).
pub fn ask(app: &AppHandle) {
    let turn = app.state::<AppState>().quit.asked.fetch_add(1, Ordering::SeqCst) + 1;
    let _ = app.emit(EVENT_QUIT, ());
    let app = app.clone();
    std::thread::spawn(move || {
        std::thread::sleep(SILENCE);
        if app.state::<AppState>().quit.heard.load(Ordering::SeqCst) < turn {
            now(&app);
        }
    });
}

/// 화면이 들었다 → 이제 화면(사람)이 정한다.
pub fn heard(app: &AppHandle) {
    let q = &app.state::<AppState>().quit;
    q.heard.store(q.asked.load(Ordering::SeqCst), Ordering::SeqCst);
}

/// 끝낸다. 창을 먼저 숨겨서 크기·위치를 적고, 하던 게임의 시간도 여기까지 적어 둔다
/// (10분 안에 모아를 다시 켜면 이어서 센다). 방주에 맡긴 일은 방주가 따로 끝까지 한다.
pub fn now(app: &AppHandle) {
    window::hide(app);
    playwatch::save_now(app);
    app.exit(0);
}
