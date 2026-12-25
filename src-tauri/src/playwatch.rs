//! 0.11.0 플레이 시간 적기: 모아에서 켠 게임을 지켜보고 `playtime.jsonl` 에 적는다. 세는 법은 playtime.rs.
//!
//! 켠 게임이 있을 때만 스레드 하나가 돌고, 다 끝나면 스레드도 끝난다 (늘 도는 감시가 아니다).
//! 하는 일은 켜져 있는 프로그램 목록을 읽는 것뿐이다 (shell::running_exe_paths — 작업 관리자처럼 보기만).
//! 0.24.0: 그동안 바탕화면도 쉬게 한다 (설정 '게임하는 동안 바탕화면 쉬기', wallpaper.rs `rest`).

use crate::marks::Marks;
use crate::models::{FoundEntry, Kind};
use crate::playtime::{self, Step, Watch};
use crate::state::AppState;
use crate::store::{load_json, save_json};
use crate::{shell, util};
use serde::Serialize;
use std::path::Path;
use std::sync::atomic::Ordering;
use std::time::Duration;
use tauri::{AppHandle, Emitter, Manager};

/// 0.12.0: 적어 둔 것이 늘었거나, 하는 게임이 시작·끝났거나, 분류가 바뀌었다 → 화면이 다시 읽는다.
pub const EVENT_PLAYS: &str = "launcher:plays";

/// 몇 번에 한 번 `playing.json` 을 새로 적을지 (30초).
const SAVE_EVERY: u32 = 3;

/// 여러 가지가 섞여 있어서 '이 폴더 = 게임 하나'라고 볼 수 없는 곳들.
fn shared_folders(app: &AppHandle, games: &serde_json::Value) -> Vec<String> {
    let st = app.state::<AppState>();
    let mut out: Vec<String> = st.settings().watch_folders.iter().map(|w| w.path.clone()).collect();
    if let Some(r) = games.get("roots").and_then(|r| r.as_array()) {
        out.extend(r.iter().filter_map(|x| x.as_str()).map(str::to_string));
    }
    for v in ["ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "ProgramData", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "PUBLIC"] {
        out.extend(std::env::var(v).ok());
    }
    let p = app.path();
    for d in [p.desktop_dir(), p.download_dir(), p.document_dir()] {
        out.extend(d.ok().map(|x| x.to_string_lossy().to_string()));
    }
    out.retain(|x| !x.trim().is_empty());
    out
}

/// 모아가 무언가를 켰다. 게임이면 지켜보기 시작한다.
pub fn launched(app: &AppHandle, entry: &FoundEntry, name: String, kind: Kind) {
    {
        let st = app.state::<AppState>();
        let s = st.settings();
        if !s.play_log && !s.wallpaper_rest {
            return;
        }
    }
    let (app, entry) = (app.clone(), entry.clone());
    std::thread::spawn(move || {
        shell::com_init(); // 바로 가기를 읽으려고
        let st = app.state::<AppState>();
        let games: serde_json::Value = load_json(&st.paths.bangju_games_file());
        let mut loc = entry.location.clone().unwrap_or_default();
        if loc.is_empty() || loc.to_lowercase().ends_with(".lnk") {
            loc = if entry.target.to_lowercase().ends_with(".lnk") {
                shell::resolve_lnk(Path::new(&entry.target)).map(|(t, _)| t).unwrap_or_default()
            } else if entry.target.contains("://") || entry.target.starts_with("shell:") {
                String::new()
            } else {
                entry.target.clone()
            };
        }
        let windir = std::env::var("SystemRoot").unwrap_or_default();
        let shared = shared_folders(&app, &games);
        let is_dir = !loc.is_empty() && Path::new(&loc).is_dir();
        let Some(t) = playtime::target_for(&name, &loc, is_dir, &entry.target, kind == Kind::Game, &games, &shared, &windir) else {
            return;
        };
        {
            let mut w = st.plays();
            if w.iter().any(|x| x.same_place(&t)) {
                return; // 이미 보고 있다 (두 번 누른 것)
            }
            let mut watch = Watch::new(t, &entry.id, util::now_ms());
            watch.quiet = !st.settings().play_log;
            w.push(watch);
        }
        run(&app);
    });
}

/// 모아를 켤 때: 지난번에 하던 게임이 적혀 있으면 이어받는다.
pub fn start(app: &AppHandle) {
    let app = app.clone();
    std::thread::spawn(move || {
        let st = app.state::<AppState>();
        let file = st.paths.playing_file();
        if !file.exists() {
            return;
        }
        let saved: Vec<Watch> = load_json(&file);
        let (now, running) = (util::now_ms(), shell::running_exe_paths());
        for w in saved {
            match w.resume(now, &running) {
                Ok(w) => st.plays().push(w),
                Err(Step::Done(p)) => write(&app, &p),
                Err(_) => {}
            }
        }
        keep(&app);
        if !st.plays().is_empty() {
            run(&app);
        }
    });
}

fn write(app: &AppHandle, p: &playtime::Play) {
    if let Err(e) = playtime::append(&app.state::<AppState>().paths.playtime_file(), p) {
        eprintln!("[play] {e}");
    }
}

/// 지금 하고 있는 것을 `playing.json` 에 (없으면 파일을 치운다 — 모아가 만든 파일).
fn keep(app: &AppHandle) {
    let st = app.state::<AppState>();
    let seen: Vec<Watch> = st.plays().iter().filter(|w| w.seen && !w.quiet).cloned().collect();
    let file = st.paths.playing_file();
    if seen.is_empty() {
        let _ = std::fs::remove_file(&file);
    } else if let Err(e) = save_json(&file, &seen) {
        eprintln!("[play] {e}");
    }
}

/// 0.26.0: 모아를 종료한다 → 하던 게임을 여기까지 적어 둔다 (평소에는 30초마다).
pub fn save_now(app: &AppHandle) {
    if !app.state::<AppState>().plays().is_empty() {
        keep(app);
    }
}

/// 다 끝날 때까지 지켜본다. 이미 도는 것이 있으면 그것이 새로 넣은 것도 본다.
fn run(app: &AppHandle) {
    let st = app.state::<AppState>();
    if st.plays_on.swap(true, Ordering::SeqCst) {
        return;
    }
    let mut n = 0u32;
    loop {
        std::thread::sleep(Duration::from_millis(playtime::EVERY_MS));
        let (log, rest) = {
            let s = st.settings();
            (s.play_log, s.wallpaper_rest)
        };
        let on = log || rest;
        let running = if on { shell::running_exe_paths() } else { Vec::new() };
        let now = util::now_ms();
        let mut done = Vec::new();
        let mut save = false;
        let over = {
            let mut w = st.plays();
            if !on {
                w.clear(); // 설정에서 껐다: 하던 것도 적지 않는다
                save = true;
            }
            if !log && w.iter().any(|x| !x.quiet) {
                w.iter_mut().for_each(|x| x.quiet = true); // 적기만 껐다: 바탕화면 때문에 보기는 한다
                save = true;
            }
            w.retain_mut(|x| match x.tick(now, &running) {
                Step::Keep => true,
                Step::Started => {
                    save = true;
                    true
                }
                Step::Done(p) => {
                    if x.quiet {
                        save = true;
                    } else {
                        done.push(p);
                    }
                    false
                }
                Step::Drop => {
                    save = true;
                    false
                }
            });
            if w.is_empty() {
                st.plays_on.store(false, Ordering::SeqCst); // 잠근 채로: 그 뒤에 켠 게임은 새 스레드가 본다
            }
            // 게임이 다 끝나면 (또는 설정에서 끄면) 바탕화면을 다시 움직이게 한다. 켜져 있지 않으면 아무 일도 없다
            let hub = st.wallpaper.clone();
            let resting = rest && w.iter().any(|x| x.on_now());
            tauri::async_runtime::spawn(async move { hub.rest(resting).await });
            w.is_empty()
        };
        for p in &done {
            write(app, p);
        }
        n += 1;
        if save || !done.is_empty() || n % SAVE_EVERY == 0 {
            keep(app);
        }
        if save || !done.is_empty() {
            let _ = app.emit(EVENT_PLAYS, ());
        }
        if over {
            return;
        }
    }
}

/// 0.12.0: 플레이 기록 화면이 쓰는 것 모두. 모아 보는 일(주·달·해, 게임별)은 화면(lib/plays.ts)이 한다.
#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct PlayLog {
    pub plays: Vec<playtime::Play>,
    /// 지금 하고 있는 것 (아직 안 끝나서 plays 에는 없다)
    pub playing: Vec<playtime::Play>,
    pub marks: Marks,
}

pub fn log(st: &AppState) -> PlayLog {
    PlayLog {
        plays: playtime::read(&st.paths.playtime_file()),
        playing: st.plays().iter().filter(|w| w.seen && !w.quiet).map(|w| w.play.clone()).collect(),
        marks: load_json(&st.paths.marks_file()),
    }
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Summary {
    pub count: usize,
    pub secs: u64,
    /// 지금 하고 있는 게임 이름
    pub playing: Vec<String>,
}

pub fn summary(st: &AppState) -> Summary {
    let all = playtime::read(&st.paths.playtime_file());
    Summary {
        count: all.len(),
        secs: all.iter().map(|p| p.secs).sum(),
        playing: st.plays().iter().filter(|w| w.seen && !w.quiet).map(|w| w.play.name.clone()).collect(),
    }
}
