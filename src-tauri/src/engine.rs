//! Moa ↔ 방주 link (A단계 1). Moa orders from 방주's counter (Bangju 1.3.0 `bangju/engine`) over a
//! named pipe and passes its 진동벨 (events) to the UI as `bangju:event`.
//!
//! - Order format: engine_proto.rs (연결 규칙 v1).
//! - 방주 is started only when the user asks for something (opening the 방주 tab does not start it):
//!   `<방주 폴더>\.venv\Scripts\pythonw.exe -m bangju --engine` — 방주 itself, no cmd/PowerShell.
//! - One link at a time. If Moa orders nothing for LINK_IDLE and no job it started is running, the
//!   link is dropped, so a window-less 방주 can quit by itself a minute later (memory).
//! - Windows API calls stay in shell.rs; the pipe is tokio's named-pipe client (Unix socket elsewhere,
//!   which is where Qt puts 방주's local server on Linux — handy for development).

use crate::engine_proto as proto;
pub(crate) use crate::link::{open_pipe, Reader};
use crate::link::{lock, Link};
use crate::models::BangjuStatus;
use crate::state::AppState;
use serde_json::{json, Value};
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use tauri::{AppHandle, Emitter, Manager};
use tokio::sync::Mutex as AsyncMutex;

/// How long to wait for a started 방주 to open its counter (Python + Qt start).
const START_WAIT: Duration = Duration::from_secs(40);
/// One order's answer (long work answers right away with a job id).
const ORDER_WAIT: Duration = Duration::from_secs(60);
/// Drop an unused link after this long (see module doc).
const LINK_IDLE: Duration = Duration::from_secs(5 * 60);

/// win_check.rs talks to 방주 through these.
#[cfg(all(test, windows))]
pub(crate) use crate::link::Writer;

const WHO: &str = "방주";

/// Lives in AppState.
#[derive(Default)]
pub struct BangjuHub {
    link: Mutex<Option<Arc<Link>>>,
    connecting: AsyncMutex<()>,
    last_error: Mutex<Option<String>>,
}

impl BangjuHub {
    fn current(&self) -> Option<Arc<Link>> {
        let mut g = lock(&self.link);
        if g.as_ref().is_some_and(|l| !l.alive()) {
            *g = None;
        }
        g.clone()
    }
}

fn bangju_dir(app: &AppHandle) -> PathBuf {
    PathBuf::from(app.state::<AppState>().settings().bangju_dir.clone())
}

/// Python that runs 방주: the `.venv` run.bat made. `MOA_BANGJU_PYTHON` overrides it (tests).
fn python_for(dir: &Path) -> PathBuf {
    if let Ok(p) = std::env::var("MOA_BANGJU_PYTHON") {
        if !p.is_empty() {
            return PathBuf::from(p);
        }
    }
    if cfg!(windows) {
        dir.join(".venv").join("Scripts").join("pythonw.exe")
    } else {
        dir.join(".venv").join("bin").join("python")
    }
}

/// Is 방주 at that folder, with its parts installed (run.bat ran once)?
pub fn installed(dir: &Path) -> bool {
    dir.join("bangju").join("__init__.py").is_file() && python_for(dir).is_file()
}

/// Start a window-less 방주 (`--engine`). It quits by itself when nobody needs it.
pub fn launch(dir: &Path) -> Result<(), String> {
    if !dir.join("bangju").join("__init__.py").is_file() {
        return Err(format!(
            "방주 폴더가 아니에요: {}. 방주 탭에서 방주 폴더를 골라 주세요.",
            dir.display()
        ));
    }
    let py = python_for(dir);
    if !py.is_file() {
        return Err(format!(
            "방주를 켜는 데 필요한 파일이 없어요({}). 방주 폴더의 run.bat 을 한 번 켜 주세요 (필요한 것을 설치해요).",
            py.display()
        ));
    }
    let mut cmd = std::process::Command::new(&py);
    cmd.args(["-m", "bangju", "--engine"])
        .current_dir(dir)
        .stdin(std::process::Stdio::null())
        .stdout(std::process::Stdio::null())
        .stderr(std::process::Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW (pythonw has no console anyway)
    }
    cmd.spawn().map(|_| ()).map_err(|e| format!("방주를 켜지 못했어요: {e}"))
}

/// Connect (and with `start`, start 방주 first if it is not running). Returns the live link.
pub async fn connect(app: &AppHandle, start: bool) -> Result<Arc<Link>, String> {
    let st = app.state::<AppState>();
    let hub = &st.bangju;
    if let Some(l) = hub.current() {
        return Ok(l);
    }
    let _one = hub.connecting.lock().await;
    if let Some(l) = hub.current() {
        return Ok(l);
    }
    let r = open(app, start).await;
    match &r {
        Ok(l) => {
            *lock(&hub.link) = Some(l.clone());
            *lock(&hub.last_error) = None;
        }
        Err(e) => *lock(&hub.last_error) = Some(e.clone()),
    }
    let _ = app.emit("bangju:status", status(app));
    r
}

async fn open(app: &AppHandle, start: bool) -> Result<Arc<Link>, String> {
    let name = proto::bangju_pipe(&proto::current_user());
    let mut started = false;
    let since = Instant::now();
    let (reader, writer) = loop {
        match open_pipe(&name).await {
            Ok(rw) => break rw,
            Err(_) if start && !started => {
                launch(&bangju_dir(app))?;
                started = true;
            }
            Err(_) if started && since.elapsed() < START_WAIT => {
                tokio::time::sleep(Duration::from_millis(400)).await;
            }
            Err(_) if started => return Err("방주를 켰는데 40초 안에 답이 없어요. 방주 폴더의 run.bat 으로 한 번 켜 보세요.".into()),
            Err(_) => return Err("방주가 꺼져 있어요.".into()),
        }
    };
    let link = Link::new(WHO, writer);
    spawn_reader(app.clone(), link.clone(), reader);
    let version = app.package_info().version.to_string();
    let card = link.order("hello", proto::hello_args(&version), ORDER_WAIT).await?;
    if let Err(e) = proto::check_card(&card) {
        link.stop();
        return Err(e);
    }
    *lock(&link.card) = card;
    Ok(link)
}

fn spawn_reader(app: AppHandle, link: Arc<Link>, reader: Reader) {
    tauri::async_runtime::spawn(async move {
        link.clone()
            .read(reader, |ev| {
                // 0.24.0: a link that was left still hears 방주 on Windows (link.rs `leave`). Once there is a newer one,
                // that one tells it — before, everything came twice.
                if !link.alive() && app.state::<AppState>().bangju.current().is_some() {
                    return;
                }
                // 방주 1.4.0: window opened/closed → the 방주 tab's "창이 열려 있어요" line follows at once
                // (before, it kept what hello said when the link was made).
                if let Some(open) = proto::event_window(&ev) {
                    if let Some(card) = lock(&link.card).as_object_mut() {
                        card.insert("window".into(), Value::Bool(open));
                    }
                    let _ = app.emit("bangju:status", status(&app));
                }
                let _ = app.emit("bangju:event", ev);
            })
            .await;
        let _ = app.emit("bangju:status", status(&app));
    });
}

/// Send one order (starting 방주 first if `start` and it is not running).
pub async fn call(app: &AppHandle, cmd: &str, args: Value, start: bool) -> Result<Value, String> {
    let link = connect(app, start).await?;
    let r = link.order(cmd, args, ORDER_WAIT).await;
    if !link.alive() {
        let _ = app.emit("bangju:status", status(app));
    }
    r
}

/// What the 방주 tab shows. Never connects or starts anything.
pub fn status(app: &AppHandle) -> BangjuStatus {
    let st = app.state::<AppState>();
    let dir = PathBuf::from(st.settings().bangju_dir.clone());
    let link = st.bangju.current();
    let card = link.as_ref().map(|l| lock(&l.card).clone()).unwrap_or(Value::Null);
    let text = |k: &str| card.get(k).and_then(Value::as_str).map(str::to_string);
    let error = lock(&st.bangju.last_error).clone();
    let jobs = link.as_ref().map(|l| lock(&l.jobs).len()).unwrap_or(0);
    BangjuStatus {
        connected: link.is_some(),
        version: text("version"),
        window: card.get("window").and_then(Value::as_bool).unwrap_or(false),
        pid: card.get("pid").and_then(Value::as_u64),
        menu: card.get("menu").and_then(Value::as_array).cloned().unwrap_or_default(),
        dir: dir.to_string_lossy().to_string(),
        installed: installed(&dir),
        error,
        jobs,
    }
}

/// Drop the link now (방주 keeps running if its window is open; a window-less one quits later).
pub fn disconnect(app: &AppHandle) {
    let st = app.state::<AppState>();
    if let Some(l) = lock(&st.bangju.link).take() {
        l.stop();
        tauri::async_runtime::spawn(async move { l.leave().await });
    }
    let _ = app.emit("bangju:status", status(app));
}

/// Background check: drop a link Moa has not used for LINK_IDLE (no job of ours running).
pub fn start_idle_check(app: &AppHandle) {
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        loop {
            tokio::time::sleep(Duration::from_secs(30)).await;
            let idle = app.state::<AppState>().bangju.current().is_some_and(|l| l.idle(LINK_IDLE));
            if idle {
                disconnect(&app);
            }
        }
    });
}

/// `{"tab": "..."}` args for `show` (empty = keep 방주's current screen).
pub fn show_args(tab: Option<String>, program: Option<String>) -> Value {
    match program.filter(|p| !p.is_empty()) {
        Some(p) => json!({ "tab": tab.unwrap_or_default(), "program": p }),
        None => json!({ "tab": tab.unwrap_or_default() }),
    }
}
