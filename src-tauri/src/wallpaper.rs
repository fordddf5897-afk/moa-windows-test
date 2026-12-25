//! 0.24.0 Moa ↔ 바탕화면 변경기 (6.10.0+): what is on each monitor now, going on / back / stopping it, and letting it
//! rest while a game started from Moa runs.
//!
//! - Order format: engine_proto.rs (연결 규칙 v1), talking: link.rs. The pipe is `WallpaperChanger-main-<user>`.
//! - Moa never starts the program by itself; only [바탕화면 변경기 켜기] does (commands::wallpaper_state).
//! - **Two kinds of stopping, and they must stay apart** (the other side remembers who stopped it):
//!     · what the PERSON presses in Moa goes as one of the old one-line commands (`person`), which count as the
//!       person's own — like the buttons of its player. So 다시 시작 in Moa also ends what the person stopped there.
//!     · what MOA does on its own (a game) goes as `wallpaper.dnd` of client "moa" and is ended by `wallpaper.resume`,
//!       which never touches what the person stopped.
//! - Moa's own stop without a time ends by itself 30 s after Moa's link is gone. So the link is kept while it rests, and
//!   `Link::end` really closes the pipe.
//! No Tauri in this file: tools/logic-tests runs it against a fake 바탕화면 변경기, and once against the real one (mono).

use crate::engine_proto as proto;
use crate::link::{lock, open_pipe, Link};
use serde_json::{json, Value};
use std::collections::HashSet;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, OnceLock, Weak};
use std::time::Duration;
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
use tokio::sync::Mutex as AsyncMutex;

pub const WHO: &str = "바탕화면 변경기";
pub const EXE: &str = "WallpaperChanger2.exe";
const SINCE: &str = "6.10.0";
/// It answers from its screen thread, which can be busy for a moment while it changes a picture.
const ORDER_WAIT: Duration = Duration::from_secs(10);
/// These read a photo folder, open a video or ask a web address first.
const SLOW: &[&str] = &["settings.preview", "settings.probe", "effect.preview", "picture.add"];
const SLOW_WAIT: Duration = Duration::from_secs(40);
/// Drop an unused link after this long.
const LINK_IDLE: Duration = Duration::from_secs(5 * 60);
/// A week, the most the other side takes.
const MAX_MINUTES: u32 = 7 * 24 * 60;

/// The orders the window may send as they are. Stopping and going on are not among them: see the top of the file.
const ORDERS: &[&str] = &[
    "wallpaper.next",
    "wallpaper.prev",
    "photo.favorite",
    "photo.hide",
    "profile.list",
    "profile.apply",
    "window.settings",
    "window.player",
    // 0.25.0 its settings inside Moa (바탕화면 변경기 6.11.0+). The ones that change something also need `confirmed: true`,
    // which the window adds only when the person presses the button (저장 · 지우기 …); the other side refuses without it.
    "settings.get",
    "settings.save",
    "settings.preview",
    "settings.probe",
    // 0.27.0 (6.12.0+) the frames of a change between two pictures; copies of pictures for the 흑백 그림 effect
    "effect.preview",
    "picture.add",
    "profile.save",
    "profile.rename",
    "profile.delete",
    "plan.save",
    "hidden.clear",
    "file.open",
];

/// What Moa itself has stopped (for a game).
#[derive(Clone)]
enum Rest {
    No,
    /// Stopped by Moa, over this link, in the program with this process number. The window links anew by itself when
    /// the program comes back, so "there is a link" does not mean that Moa's stop is still in it.
    Held { link: Weak<Link>, pid: u64 },
    /// The person started it again during the game: Moa leaves it alone until the game is over.
    Freed,
}

pub struct Hub {
    version: String,
    /// Its pipe (without `\\.\pipe\`).
    pipe: String,
    link: Mutex<Option<Arc<Link>>>,
    connecting: AsyncMutex<()>,
    rest: AsyncMutex<Rest>,
    /// `rest` is Held (readable without waiting).
    resting: AtomicBool,
    /// Told what changed on the other side: "status" (also when the link came or went) or "settings".
    tell: OnceLock<Box<dyn Fn(&str) + Send + Sync>>,
}

impl Hub {
    pub fn new(version: String) -> Arc<Hub> {
        Hub::at(version, proto::wallpaper_pipe(&proto::current_user()))
    }

    fn at(version: String, pipe: String) -> Arc<Hub> {
        Arc::new(Hub {
            version,
            pipe,
            link: Mutex::new(None),
            connecting: AsyncMutex::new(()),
            rest: AsyncMutex::new(Rest::No),
            resting: AtomicBool::new(false),
            tell: OnceLock::new(),
        })
    }

    pub fn on_change(&self, f: impl Fn(&str) + Send + Sync + 'static) {
        let _ = self.tell.set(Box::new(f));
    }

    fn tell(&self, what: &str) {
        if let Some(f) = self.tell.get() {
            f(what);
        }
    }

    pub fn current(&self) -> Option<Arc<Link>> {
        let mut g = lock(&self.link);
        if g.as_ref().is_some_and(|l| !l.alive()) {
            *g = None;
        }
        g.clone()
    }

    /// Its version, while linked.
    pub fn version(&self) -> Option<String> {
        self.current().and_then(|l| lock(&l.card)["version"].as_str().map(str::to_string))
    }

    /// 0.25.0: it takes the orders for its settings (6.11.0+), so Moa can show them itself.
    pub fn can_set(&self) -> bool {
        self.current().is_some_and(|l| lock(&l.card)["menu"].as_array().into_iter().flatten().any(|m| m["cmd"] == "settings.save"))
    }

    /// Moa has stopped it for a game right now.
    pub fn resting(&self) -> bool {
        self.resting.load(Ordering::SeqCst)
    }

    /// Link to it if it is running. Never starts it.
    pub async fn connect(self: &Arc<Self>) -> Result<Arc<Link>, String> {
        if let Some(l) = self.current() {
            return Ok(l);
        }
        let _one = self.connecting.lock().await;
        if let Some(l) = self.current() {
            return Ok(l);
        }
        let (reader, writer) = open_pipe(&self.pipe).await.map_err(|_| format!("{WHO}가 꺼져 있어요."))?;
        let link = Link::new(WHO, writer);
        let (hub, l) = (self.clone(), link.clone());
        tokio::spawn(async move {
            l.clone().read(reader, |ev| hub.heard(&ev)).await;
            l.end().await;
            if !lock(&l.card).is_null() {
                hub.tell("status"); // it was in use (a hello that failed is told by its error, not by asking anew)
            }
        });
        let hello = link.order("hello", proto::hello_args(&self.version), ORDER_WAIT).await;
        match hello.and_then(|card| proto::check_card_of(WHO, SINCE, &card).map(|()| card)) {
            Ok(card) => *lock(&link.card) = card,
            Err(e) => {
                link.end().await;
                return Err(e);
            }
        }
        *lock(&self.link) = Some(link.clone());
        Ok(link)
    }

    fn heard(self: &Arc<Self>, ev: &Value) {
        if ev["event"] != "changed" {
            return;
        }
        match ev["what"].as_str() {
            Some("status") => {}
            Some("settings") => return self.tell("settings"),
            _ => return,
        }
        if self.resting() {
            let hub = self.clone();
            tokio::spawn(async move { hub.still_ours().await });
        }
        self.tell("status");
    }

    /// During a game: did the person start it again (in its player, its menu, or in Moa)? Then Moa does not stop it once more.
    async fn still_ours(self: Arc<Self>) {
        // Taken before asking, so this never sees an answer from before Moa's own order
        let mut rest = self.rest.lock().await;
        let (Rest::Held { link: ours, .. }, Some(link)) = (&*rest, self.current()) else { return };
        if !is_it(ours, &link) {
            return; // another link by now: `rest` looks at what became of it
        }
        let Ok(st) = link.order("wallpaper.status", json!({}), ORDER_WAIT).await else { return };
        if !held_by_moa(&st) {
            self.set(&mut rest, Rest::Freed);
        }
    }

    fn set(&self, rest: &mut Rest, to: Rest) {
        self.resting.store(matches!(to, Rest::Held { .. }), Ordering::SeqCst);
        *rest = to;
        self.tell("status");
    }

    /// A game is running (`on`) or not. Called every few seconds while one is watched (playwatch.rs), so a program
    /// that was started later, or started anew, is caught up with.
    pub async fn rest(self: &Arc<Self>, on: bool) {
        let mut rest = self.rest.lock().await;
        match (on, rest.clone()) {
            (false, Rest::No) | (true, Rest::Freed) => {}
            (false, Rest::Freed) => self.set(&mut rest, Rest::No),
            (false, Rest::Held { .. }) => {
                // Without a link it goes on by itself after 30 s; with one, at once
                if let Ok(link) = self.connect().await {
                    if link.order("wallpaper.resume", json!({}), ORDER_WAIT).await.is_err() {
                        self.drop_link().await;
                    }
                }
                self.set(&mut rest, Rest::No);
            }
            (true, Rest::No) => self.hold(&mut rest).await,
            (true, Rest::Held { link: ours, pid }) => {
                let Ok(link) = self.connect().await else { return };
                if is_it(&ours, &link) {
                    return;
                }
                let same = pid_of(&link) == pid;
                let st = link.order("wallpaper.status", json!({}), ORDER_WAIT).await;
                match st {
                    Ok(st) if held_by_moa(&st) => self.set(&mut rest, Rest::Held { link: Arc::downgrade(&link), pid }),
                    // The same program and no longer stopped: the person did that
                    Ok(_) if same => self.set(&mut rest, Rest::Freed),
                    Ok(_) => self.hold(&mut rest).await,
                    Err(_) => {}
                }
            }
        }
    }

    async fn hold(self: &Arc<Self>, rest: &mut Rest) {
        let Ok(link) = self.connect().await else { return };
        if link.order("wallpaper.dnd", json!({}), ORDER_WAIT).await.is_ok() {
            self.set(rest, Rest::Held { link: Arc::downgrade(&link), pid: pid_of(&link) });
        }
    }

    /// `wallpaper.status`, or why there is none.
    pub async fn status(self: &Arc<Self>) -> Result<Value, String> {
        let link = self.connect().await?;
        link.order("wallpaper.status", json!({}), ORDER_WAIT).await
    }

    /// One of `ORDERS`, from the window.
    pub async fn order(self: &Arc<Self>, cmd: &str, args: Value) -> Result<Value, String> {
        if !ORDERS.contains(&cmd) {
            return Err(format!("모아가 보내지 않는 주문이에요: {cmd}"));
        }
        let link = self.connect().await?;
        link.order(cmd, args, if SLOW.contains(&cmd) { SLOW_WAIT } else { ORDER_WAIT }).await
    }

    /// The person pressed 멈춤 · 방해 금지 · 다시 시작 in Moa. A short call of its own, without `hello`: then it counts as
    /// the person's, like its own buttons.
    pub async fn person(&self, what: &str, monitor: Option<u32>, minutes: u32) -> Result<String, String> {
        let line = person_line(what, monitor, minutes).ok_or("모아가 보내지 않는 주문이에요.")?;
        let (reader, mut writer) = open_pipe(&self.pipe).await.map_err(|_| format!("{WHO}가 꺼져 있어요."))?;
        let talk = async {
            writer.write_all(line.as_bytes()).await.ok()?;
            writer.flush().await.ok()?;
            BufReader::new(reader).lines().next_line().await.ok()?
        };
        let answer = tokio::time::timeout(ORDER_WAIT, talk).await.ok().flatten().ok_or_else(|| format!("{WHO}가 답하지 않았어요."))?;
        let v: Value = serde_json::from_str(&answer).map_err(|_| format!("{WHO}가 답하지 않았어요."))?;
        let message = v["message"].as_str().unwrap_or("").to_string();
        if v["ok"] == true {
            Ok(message)
        } else {
            Err(message)
        }
    }

    async fn drop_link(&self) {
        let l = lock(&self.link).take();
        if let Some(l) = l {
            l.end().await;
        }
    }

    /// Nobody needs the link: not looked at for a while, and nothing of Moa's is stopped.
    pub async fn drop_if_idle(&self) {
        if !self.resting() && self.current().is_some_and(|l| l.idle(LINK_IDLE)) {
            self.drop_link().await;
        }
    }
}

fn is_it(ours: &Weak<Link>, link: &Arc<Link>) -> bool {
    ours.ptr_eq(&Arc::downgrade(link))
}

fn pid_of(link: &Link) -> u64 {
    lock(&link.card)["pid"].as_u64().unwrap_or(0)
}

/// Is every monitor still stopped by Moa?
fn held_by_moa(status: &Value) -> bool {
    status["holds"].as_array().into_iter().flatten().any(|h| h["by"] == "moa" && h["monitor"].is_null())
}

/// The old one-line command for what the person pressed. minutes 0 = until it is started again.
fn person_line(what: &str, monitor: Option<u32>, minutes: u32) -> Option<String> {
    if minutes > MAX_MINUTES || monitor.is_some_and(|m| m == 0 || m > 99) {
        return None;
    }
    let on = monitor.map(|m| format!(" mon={m}")).unwrap_or_default();
    Some(match what {
        "pause" => format!("pause {minutes}{on}\n"),
        "dnd" => format!("dnd on {minutes}{on}\n"),
        "resume" => format!("resume{on}\n"),
        _ => return None,
    })
}

/// Where the program keeps its own files (Windows: %LOCALAPPDATA%\WallpaperChanger).
pub fn its_files() -> Option<PathBuf> {
    dirs::data_local_dir().map(|d| d.join("WallpaperChanger"))
}

/// The photos marked ♥ there. The status does not say it, so its list is read (only read).
pub fn favorites(dir: &Path) -> HashSet<String> {
    let text = std::fs::read(dir.join("즐겨찾기.txt")).unwrap_or_default();
    String::from_utf8_lossy(&text)
        .lines()
        .map(|l| l.trim_start_matches('\u{feff}').trim())
        .filter(|l| !l.is_empty() && !l.starts_with('#'))
        .map(str::to_lowercase)
        .collect()
}

/// Adds what the window needs to each monitor of a status: `imageTime` (so a new picture is loaded) and `favorite`.
pub fn dress(status: &mut Value, favorites: &HashSet<String>) {
    for m in status["monitors"].as_array_mut().into_iter().flatten() {
        let time = m["image"].as_str().and_then(|p| std::fs::metadata(p).ok()?.modified().ok()?.duration_since(std::time::UNIX_EPOCH).ok());
        m["imageTime"] = json!(time.map_or(0, |t| t.as_millis() as u64));
        let photos: Vec<String> = m["photos"].as_array().into_iter().flatten().filter_map(|p| p.as_str()).map(str::to_lowercase).collect();
        m["favorite"] = json!(!photos.is_empty() && photos.iter().all(|p| favorites.contains(p)));
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn what_the_person_presses() {
        assert_eq!(person_line("pause", None, 0).unwrap(), "pause 0\n");
        assert_eq!(person_line("dnd", Some(2), 30).unwrap(), "dnd on 30 mon=2\n");
        assert_eq!(person_line("resume", Some(1), 0).unwrap(), "resume mon=1\n");
        assert_eq!(person_line("resume", None, 0).unwrap(), "resume\n");
        for (what, mon, min) in [("exit", None, 0), ("pause", Some(0), 0), ("pause", None, 10081), ("resume\nexit", None, 0)] {
            assert_eq!(person_line(what, mon, min), None, "{what}");
        }
    }

    #[test]
    fn who_holds_it() {
        let s = |holds: Value| json!({ "holds": holds });
        assert!(held_by_moa(&s(json!([{"by": "user", "monitor": null}, {"by": "moa", "monitor": null, "kind": "dnd"}]))));
        assert!(!held_by_moa(&s(json!([{"by": "user", "monitor": null}]))));
        assert!(!held_by_moa(&s(json!([{"by": "moa", "monitor": 2}]))));
        assert!(!held_by_moa(&json!({})));
    }

    #[test]
    fn favorites_and_picture_times() {
        let dir = std::env::temp_dir().join(format!("moa-wall-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        std::fs::write(dir.join("즐겨찾기.txt"), "\u{feff}# 즐겨찾기\r\nD:\\사진\\A.jpg\r\n\r\nD:\\사진\\b.jpg\r\n").unwrap();
        let fav = favorites(&dir);
        assert_eq!(fav.len(), 2);
        let pic = dir.join("m1.jpg");
        std::fs::write(&pic, "x").unwrap();
        let mut st = json!({"monitors": [
            {"index": 1, "image": pic.to_string_lossy(), "photos": ["d:\\사진\\a.JPG"]},
            {"index": 2, "image": "없는 파일.jpg", "photos": ["D:\\사진\\a.jpg", "D:\\사진\\c.jpg"]},
            {"index": 3, "photos": []},
        ]});
        dress(&mut st, &fav);
        assert!(st["monitors"][0]["imageTime"].as_u64().unwrap() > 0 && st["monitors"][0]["favorite"] == true);
        assert!(st["monitors"][1]["imageTime"] == 0 && st["monitors"][1]["favorite"] == false);
        assert!(st["monitors"][2]["favorite"] == false);
        dress(&mut json!({"monitors": 3}), &fav); // an odd answer changes nothing
        assert!(favorites(&dir.join("없음")).is_empty());
        let _ = std::fs::remove_dir_all(&dir);
    }
}

/// The whole conversation, against a counter that behaves like OrderDesk.cs / TrayAppOrders.cs: a real named pipe on
/// Windows, a socket elsewhere. `real_one` talks to the real program under mono (tools/wallpaper-host).
#[cfg(test)]
mod talk {
    use super::*;
    use std::sync::atomic::{AtomicUsize, Ordering::SeqCst};
    use tokio::sync::broadcast::{channel, Sender};
    use tokio::time::sleep;

    #[derive(Default)]
    struct Fake {
        holds: Mutex<Vec<Value>>,
        guests: Mutex<Vec<(String, tokio::sync::mpsc::UnboundedSender<String>)>>,
        log: Mutex<Vec<String>>,
        pid: u64,
        joined: AtomicUsize,
        /// 6.11.0: it takes the settings orders
        sets: bool,
    }
    impl Fake {
        fn status(&self) -> Value {
            let h = lock(&self.holds).clone();
            json!({ "paused": h.iter().any(|x| x["monitor"].is_null()), "holds": h, "monitors": [{"index": 1, "id": "A"}] })
        }
        fn changed(&self) {
            for (who, tx) in lock(&self.guests).iter() {
                if !who.is_empty() {
                    let _ = tx.send(r#"{"event": "changed", "what": "status"}"#.into());
                }
            }
        }
        fn put(&self, by: &str, kind: &str, monitor: Value) {
            let mut h = lock(&self.holds);
            h.retain(|x| x["by"] != by || x["monitor"] != monitor);
            h.push(json!({ "by": by, "kind": kind, "monitor": monitor }));
        }
        fn old(&self, line: &str) -> String {
            lock(&self.log).push(line.to_string());
            let mut w = line.split(' ');
            match w.next() {
                Some("dnd") => self.put("user", "dnd", Value::Null),
                Some("pause") => self.put("user", "pause", Value::Null),
                Some("resume") => lock(&self.holds).clear(),
                _ => return r#"{"ok": false,"message": "모르는 명령이에요"}"#.into(),
            }
            self.changed();
            r#"{"ok": true,"message": "됨"}"#.into()
        }
        fn order(&self, who: &mut String, v: &Value) -> Value {
            let cmd = v["cmd"].as_str().unwrap_or("");
            lock(&self.log).push(cmd.to_string());
            let r = match cmd {
                "hello" => {
                    *who = v["args"]["client"].as_str().unwrap_or("").to_string();
                    let menu = if self.sets { json!([{"cmd": "settings.get"}, {"cmd": "settings.save"}]) } else { json!([{"cmd": "wallpaper.next"}]) };
                    json!({ "app": "WallpaperChanger", "version": "6.10.1", "protocol": 1, "pid": self.pid, "menu": menu })
                }
                "wallpaper.status" => self.status(),
                "wallpaper.dnd" => {
                    self.put(who, "dnd", Value::Null);
                    self.changed();
                    json!({ "holds": *lock(&self.holds) })
                }
                "wallpaper.resume" => {
                    let before = lock(&self.holds).len();
                    lock(&self.holds).retain(|x| x["by"] != who.as_str());
                    self.changed();
                    json!({ "released": before != lock(&self.holds).len() })
                }
                "settings.save" if v["args"]["confirmed"] == true => {
                    for (_, tx) in lock(&self.guests).iter() {
                        let _ = tx.send(r#"{"event": "changed", "what": "settings"}"#.into());
                    }
                    json!({ "rev": "b" })
                }
                "wallpaper.next" => return json!({ "id": v["id"], "ok": false, "error": { "code": "busy", "message": "지금 바꾸는 중이에요." } }),
                _ => json!({}),
            };
            json!({ "id": v["id"], "ok": true, "result": r })
        }
    }

    /// Ends everything of it when dropped (like the program being closed).
    struct Running(Arc<Fake>, Sender<()>);
    impl Drop for Running {
        fn drop(&mut self) {
            let _ = self.1.send(());
        }
    }
    fn name() -> String {
        format!("WallpaperChanger-main-moatest{}", std::process::id())
    }
    fn start(pid: u64) -> Running {
        run(Fake { pid, ..Default::default() })
    }
    fn run(fake: Fake) -> Running {
        let fake = Arc::new(fake);
        let (end, _) = channel::<()>(1);
        let (f, e, mut over) = (fake.clone(), end.clone(), end.subscribe());
        #[cfg(unix)]
        {
            let path = std::env::temp_dir().join(name());
            let _ = std::fs::remove_file(&path);
            let srv = tokio::net::UnixListener::bind(&path).unwrap();
            tokio::spawn(async move {
                loop {
                    let s = tokio::select! { s = srv.accept() => s.unwrap().0, _ = over.recv() => break };
                    tokio::spawn(guest(s, f.clone(), e.subscribe()));
                }
                let _ = std::fs::remove_file(&path);
            });
        }
        #[cfg(windows)]
        {
            let open = || tokio::net::windows::named_pipe::ServerOptions::new().create(format!(r"\\.\pipe\{}", name())).unwrap();
            let mut srv = open();
            tokio::spawn(async move {
                loop {
                    tokio::select! { s = srv.connect() => s.unwrap(), _ = over.recv() => break };
                    let next = open();
                    tokio::spawn(guest(std::mem::replace(&mut srv, next), f.clone(), e.subscribe()));
                }
            });
        }
        Running(fake, end)
    }
    async fn guest(s: impl tokio::io::AsyncRead + tokio::io::AsyncWrite, f: Arc<Fake>, mut over: tokio::sync::broadcast::Receiver<()>) {
        f.joined.fetch_add(1, SeqCst);
        let (r, mut w) = tokio::io::split(s);
        let (tx, mut rx) = tokio::sync::mpsc::unbounded_channel::<String>();
        let mut lines = BufReader::new(r).lines();
        let mut who = String::new();
        lock(&f.guests).push((String::new(), tx.clone()));
        loop {
            tokio::select! {
                Some(out) = rx.recv() => { let _ = w.write_all((out + "\n").as_bytes()).await; }
                l = lines.next_line() => {
                    let Ok(Some(l)) = l else { break };
                    if l.starts_with('{') {
                        let a = f.order(&mut who, &serde_json::from_str(&l).unwrap());
                        let _ = w.write_all((a.to_string() + "\n").as_bytes()).await;
                        for g in lock(&f.guests).iter_mut() { if g.1.same_channel(&tx) { g.0 = who.clone(); } }
                    } else {
                        let _ = w.write_all((f.old(&l) + "\n").as_bytes()).await;
                        let _ = w.flush().await;
                        sleep(Duration::from_millis(100)).await; // until it was read (the real one waits for that too)
                        break;
                    }
                }
                _ = over.recv() => break,
            }
        }
        lock(&f.guests).retain(|g| !g.1.same_channel(&tx));
    }
    async fn until(what: &str, f: impl Fn() -> bool) {
        for _ in 0..150 {
            if f() {
                return;
            }
            sleep(Duration::from_millis(20)).await;
        }
        panic!("안 됨: {what}");
    }
    fn by(st: &Value) -> Vec<String> {
        st["holds"].as_array().unwrap().iter().map(|h| h["by"].as_str().unwrap().to_string()).collect()
    }

    #[tokio::test]
    async fn moa_and_the_person() {
        let hub = Hub::at("0.24.0".into(), name());
        let told = Arc::new(AtomicUsize::new(0));
        let t = told.clone();
        hub.on_change(move |_| {
            t.fetch_add(1, SeqCst);
        });
        // 꺼져 있으면: 켜지 않고, 게임을 해도 조용하다
        assert_eq!(hub.status().await.unwrap_err(), "바탕화면 변경기가 꺼져 있어요.");
        hub.rest(true).await;
        assert!(!hub.resting() && hub.current().is_none());

        // 게임 중에 바탕화면 변경기를 켜면 다음 번에 따라잡는다
        let run = start(7);
        hub.rest(true).await;
        assert!(hub.resting());
        assert_eq!(by(&hub.status().await.unwrap()), ["moa"]);
        assert_eq!(hub.version().as_deref(), Some("6.10.1"));
        until("알림", || told.load(SeqCst) > 0).await;
        hub.rest(true).await; // 이미 쉬고 있으면 또 시키지 않는다
        assert_eq!(lock(&run.0.log).iter().filter(|l| *l == "wallpaper.dnd").count(), 1);

        // 게임이 끝나면 모아가 건 것만 푼다
        run.0.put("user", "pause", Value::Null);
        hub.rest(false).await;
        assert!(!hub.resting());
        assert_eq!(by(&hub.status().await.unwrap()), ["user"]);

        // 사람이 모아에서 [다시 시작] → 사람이 멈춘 것이 풀린다 (사람이 누른 것은 사람의 것)
        assert_eq!(hub.person("resume", None, 0).await.unwrap(), "됨");
        assert!(by(&hub.status().await.unwrap()).is_empty());
        hub.person("dnd", None, 30).await.unwrap();
        assert_eq!(by(&hub.status().await.unwrap()), ["user"]);
        hub.person("resume", None, 0).await.unwrap();
        assert!(hub.person("exit", None, 0).await.is_err());
        assert!(!lock(&run.0.log).iter().any(|l| l.contains("exit")));

        // 게임 중에 사람이 다시 시작하면 그 게임이 끝날 때까지 다시 멈추지 않는다
        hub.rest(true).await;
        assert!(hub.resting());
        hub.person("resume", None, 0).await.unwrap();
        until("사람이 푼 것을 앎", || !hub.resting()).await;
        hub.rest(true).await;
        hub.rest(true).await;
        assert!(!hub.resting() && by(&hub.status().await.unwrap()).is_empty());
        hub.rest(false).await;
        hub.rest(true).await; // 다음 게임
        assert!(hub.resting());

        // 게임 중에 바탕화면 변경기를 껐다 켜면 (번호가 다르다) 다시 쉬게 한다
        let before = told.load(SeqCst);
        drop(run);
        until("끊긴 것을 앎", || hub.current().is_none()).await;
        until("끊겼다고 알림", || told.load(SeqCst) > before).await;
        hub.rest(true).await;
        assert!(hub.resting()); // 아직 꺼져 있다: 기다린다
        let run = start(8);
        // 화면이 먼저 다시 이어도 (탭을 보고 있으면 5초마다 본다) 사람이 푼 것으로 여기지 않는다
        assert!(by(&hub.status().await.unwrap()).is_empty());
        run.0.changed();
        sleep(Duration::from_millis(200)).await;
        hub.rest(true).await;
        assert_eq!(by(&hub.status().await.unwrap()), ["moa"]);
        assert!(hub.resting());

        // 쉬는 동안에는 연결을 놓지 않고, 놓으면 정말로 끊긴다 (안 그러면 모아가 건 것이 스스로 풀리지 않는다)
        hub.drop_if_idle().await;
        assert!(hub.current().is_some());
        assert_eq!(lock(&run.0.guests).len(), 1);
        hub.drop_link().await;
        until("파이프가 닫힘", || lock(&run.0.guests).is_empty()).await;
        // 같은 프로그램인데 그사이 풀려 있으면 사람이 푼 것으로 보고 놔둔다
        lock(&run.0.holds).clear();
        hub.rest(true).await;
        assert!(!hub.resting() && by(&hub.status().await.unwrap()).is_empty());

        // 창에서 보내는 주문: 정한 것만, 안 되면 그쪽이 한 말 그대로
        assert_eq!(hub.order("wallpaper.next", json!({})).await.unwrap_err(), "지금 바꾸는 중이에요.");
        assert!(hub.order("photo.favorite", json!({"monitor": 1})).await.is_ok());
        assert!(hub.order("wallpaper.dnd", json!({})).await.unwrap_err().contains("보내지 않는"));

        // 여럿이 한꺼번에 물어도 연결은 하나
        hub.drop_link().await;
        let joined = run.0.joined.load(SeqCst);
        let (a, b, c) = tokio::join!(hub.status(), hub.status(), hub.order("profile.list", json!({})));
        assert!(a.is_ok() && b.is_ok() && c.is_ok());
        assert_eq!(run.0.joined.load(SeqCst), joined + 1);

        // 0.25.0 설정: 6.10 은 모르고, 6.11 은 메뉴판에 있다. 바뀌면 "settings" 라고 알려 준다
        assert!(!hub.can_set());
        drop(run);
        until("꺼짐", || hub.current().is_none()).await;
        assert!(!hub.can_set());
        let run = self::run(Fake { pid: 9, sets: true, ..Default::default() });
        let news = Arc::new(Mutex::new(Vec::<String>::new()));
        let n = news.clone();
        let hub = Hub::at("0.25.0".into(), name());
        hub.on_change(move |what| lock(&n).push(what.to_string()));
        hub.connect().await.unwrap();
        assert!(hub.can_set());
        assert_eq!(hub.order("settings.save", json!({"confirmed": true})).await.unwrap()["rev"], "b");
        until("설정이 바뀐 것을 앎", || lock(&news).iter().any(|w| w == "settings")).await;
        assert!(hub.order("settings.reset", json!({})).await.is_err());
        drop(run);
    }

    /// MOA_TEST_WALLPAPER=1 LOGNAME=<the one the host runs with> cargo test real_one -- --ignored --nocapture
    /// The Windows run uses `--include-ignored` and has no real program, so without the variable it does nothing.
    #[tokio::test]
    #[ignore = "needs tools/wallpaper-host/run.sh"]
    async fn real_one() {
        if std::env::var_os("MOA_TEST_WALLPAPER").is_none() {
            return;
        }
        let kinds = |st: &Value| -> Vec<String> { st["holds"].as_array().unwrap().iter().map(|h| format!("{}:{}:{}", h["by"].as_str().unwrap(), h["kind"].as_str().unwrap(), h["monitor"])).collect() };
        let hub = Hub::new("0.24.0".into());
        let told = Arc::new(AtomicUsize::new(0));
        let t = told.clone();
        hub.on_change(move |_| {
            t.fetch_add(1, SeqCst);
        });
        hub.person("resume", None, 0).await.unwrap();
        let st = hub.status().await.unwrap();
        println!("{} · 모니터 {} · {:?}", hub.version().unwrap(), st["monitors"].as_array().unwrap().len(), kinds(&st));

        // 게임: 모아 이름으로 멈추고, 끝나면 모아 것만 푼다
        hub.person("pause", Some(2), 30).await.unwrap();
        hub.rest(true).await;
        let st = hub.status().await.unwrap();
        assert_eq!(st["dnd"], true);
        assert!(kinds(&st).contains(&"moa:dnd:null".into()) && kinds(&st).contains(&"user:pause:2".into()), "{:?}", kinds(&st));
        until("알림", || told.load(SeqCst) > 0).await;
        sleep(Duration::from_secs(1)).await; // 자기가 건 것의 알림을 보고 풀렸다고 여기지 않는다
        assert!(hub.resting());
        hub.rest(false).await;
        assert_eq!(kinds(&hub.status().await.unwrap()), ["user:pause:2"]);

        // 사람이 누른 것
        hub.person("resume", Some(2), 0).await.unwrap();
        hub.person("dnd", None, 0).await.unwrap();
        assert_eq!(kinds(&hub.status().await.unwrap()), ["user:dnd:null"]);
        hub.rest(true).await;
        hub.person("resume", None, 0).await.unwrap(); // 게임 중에 모두 다시 시작
        until("사람이 푼 것을 앎", || !hub.resting()).await;
        hub.rest(true).await;
        assert!(kinds(&hub.status().await.unwrap()).is_empty());
        hub.rest(false).await;
        println!("없는 모니터: {:?}", hub.person("pause", Some(9), 0).await);

        // 화면 넘기기 · 즐겨찾기 · 프로필 · 안 되는 때의 말
        let photo = |st: &Value| st["monitors"][0]["photos"][0].as_str().unwrap().to_string();
        let was = photo(&hub.status().await.unwrap());
        hub.order("wallpaper.next", json!({"monitor": 1})).await.unwrap();
        println!("바꾸는 중: {:?}", hub.order("wallpaper.next", json!({"monitor": 1})).await);
        sleep(Duration::from_millis(1200)).await;
        let mut st = hub.status().await.unwrap();
        assert_ne!(photo(&st), was);
        hub.order("photo.favorite", json!({"monitor": 1})).await.unwrap();
        dress(&mut st, &favorites(&its_files().unwrap()));
        assert!(st["monitors"][0]["favorite"] == true && st["monitors"][1]["favorite"] == false && st["monitors"][0]["imageTime"].as_u64().unwrap() > 0);
        hub.order("photo.favorite", json!({"monitor": 1, "on": false})).await.unwrap();
        dress(&mut st, &favorites(&its_files().unwrap()));
        assert!(st["monitors"][0]["favorite"] == false);
        println!("프로필: {}", hub.order("profile.list", json!({})).await.unwrap());

        // 0.25.0 설정 (6.11.0+): 읽고, 확인 없이는 안 되고, 한 칸만 바꾸고, 되돌린다
        assert!(hub.can_set());
        let get = || hub.order("settings.get", json!({}));
        let was = get().await.unwrap();
        let save = |v: Value, rev: &Value, ok: bool| hub.order("settings.save", json!({"settings": v, "rev": rev, "confirmed": ok}));
        println!("확인 없이: {:?}", save(json!({"interval": 77}), &was["rev"], false).await.unwrap_err());
        let now = save(json!({"interval": 77}), &was["rev"], true).await.unwrap();
        assert_eq!(now["settings"]["interval"], 77);
        println!("옛 rev: {:?}", save(json!({"interval": 78}), &was["rev"], true).await.unwrap_err());
        save(json!({"interval": was["settings"]["interval"]}), &now["rev"], true).await.unwrap();
        assert_eq!(get().await.unwrap()["settings"], was["settings"]);
        let pic = hub.order("settings.preview", json!({"monitor": was["settings"]["monitors"][0], "seed": 3, "size": 300})).await.unwrap();
        println!("미리보기: {} · 그림 {}자", pic["photo"], pic["image"].as_str().unwrap_or("").len());

        // 0.27.0 전환 효과 (6.12.0+): 목록, 장면들(긴 줄), 저장하고 되돌리기
        let now = get().await.unwrap();
        println!("전환 효과 {}가지", now["effects"]["list"].as_array().unwrap().len());
        let mut m = now["settings"]["monitors"][0].clone();
        (m["fx"], m["fxDir"], m["fxMs"]) = (json!("Heart"), json!("Close"), json!(2000));
        let fx = hub.order("effect.preview", json!({"monitor": m, "seed": 3, "size": 480})).await.unwrap();
        let frames = fx["frames"].as_array().unwrap();
        println!("미리보기 장면 {}장 · {} · 모두 {}KB", frames.len(), fx["name"], frames.iter().map(|f| f.as_str().unwrap().len()).sum::<usize>() / 1024);
        assert_eq!(frames.len(), 48);
        let id = &m["id"];
        let next = save(json!({"flow": "Left", "monitors": [{"id": id, "fx": "Heart", "fxDir": "Close"}]}), &now["rev"], true).await.unwrap();
        assert_eq!((&next["settings"]["monitors"][0]["fxDir"], &next["settings"]["flow"]), (&json!("Close"), &json!("Left")));
        let old = &now["settings"]["monitors"][0];
        save(json!({"flow": now["settings"]["flow"], "monitors": [{"id": id, "fx": old["fx"], "fxDir": old["fxDir"]}]}), &next["rev"], true).await.unwrap();
        assert_eq!(get().await.unwrap()["settings"], now["settings"]);
        println!("없는 그림: {:?}", hub.order("picture.add", json!({"files": ["/없는 것.png"], "confirmed": true})).await.unwrap_err());

        // 모아가 갑자기 꺼지면 30~35초 뒤 스스로 움직인다
        hub.rest(true).await;
        hub.drop_link().await;
        let other = Hub::new("시험".into());
        let since = std::time::Instant::now();
        let look = |st: Value| kinds(&st);
        assert_eq!(look(other.status().await.unwrap()), ["moa:dnd:null"]);
        // (다른 연결도 이름표가 moa 라서, 보고는 바로 끊는다)
        other.drop_link().await;
        sleep(Duration::from_secs(37)).await;
        assert!(look(other.status().await.unwrap()).is_empty());
        println!("모아 연결이 끊긴 뒤 스스로 풀림: {}초 안", since.elapsed().as_secs());
        other.drop_link().await;
    }
}
