//! One connection to another program of the owner (방주, 0.24.0: 바탕화면 변경기) that takes orders over a
//! named pipe, one JSON line each (연결 규칙 v1, engine_proto.rs).
//!
//! Only the talking lives here: send an order, wait for its answer, pass the events on. Who is called, when it is
//! started and what the events mean belong to engine.rs (방주) and wallpaper.rs (바탕화면 변경기).
//! No Tauri in this file, so tools/logic-tests can run it against a real counter.

use crate::engine_proto::{self as proto, Incoming};
use serde_json::Value;
use std::collections::{HashMap, HashSet};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use tokio::io::{AsyncBufReadExt, AsyncRead, AsyncWrite, AsyncWriteExt, BufReader};
use tokio::sync::{oneshot, Mutex as AsyncMutex, Notify};

pub(crate) type Reader = Box<dyn AsyncRead + Send + Unpin>;
pub(crate) type Writer = Box<dyn AsyncWrite + Send + Unpin>;

pub(crate) fn lock<T>(m: &Mutex<T>) -> std::sync::MutexGuard<'_, T> {
    m.lock().unwrap_or_else(|p| p.into_inner())
}

pub struct Link {
    /// The other program's name, for messages ("방주", "바탕화면 변경기").
    who: &'static str,
    writer: AsyncMutex<Option<Writer>>,
    /// `end` was called: the reader lets go of its half.
    ended: Notify,
    pending: Mutex<HashMap<u64, oneshot::Sender<Result<Value, proto::OrderError>>>>,
    next_id: AtomicU64,
    alive: AtomicBool,
    /// hello answer (menu card), set once right after connecting.
    pub card: Mutex<Value>,
    /// Long jobs Moa started that have not finished yet.
    pub jobs: Mutex<HashSet<String>>,
    last_used: Mutex<Instant>,
}

impl Link {
    pub fn new(who: &'static str, writer: Writer) -> Arc<Link> {
        Arc::new(Link {
            who,
            writer: AsyncMutex::new(Some(writer)),
            ended: Notify::new(),
            pending: Mutex::new(HashMap::new()),
            next_id: AtomicU64::new(1),
            alive: AtomicBool::new(true),
            card: Mutex::new(Value::Null),
            jobs: Mutex::new(HashSet::new()),
            last_used: Mutex::new(Instant::now()),
        })
    }

    pub fn alive(&self) -> bool {
        self.alive.load(Ordering::SeqCst)
    }

    fn lost(&self) -> String {
        format!("{}와 연결이 끊겼어요.", self.who)
    }

    pub async fn order(&self, cmd: &str, args: Value, wait: Duration) -> Result<Value, String> {
        if !self.alive() {
            return Err(self.lost());
        }
        *lock(&self.last_used) = Instant::now();
        let id = self.next_id.fetch_add(1, Ordering::SeqCst);
        let (tx, rx) = oneshot::channel();
        lock(&self.pending).insert(id, tx);
        let line = proto::request_line(id, cmd, &args);
        {
            let mut w = self.writer.lock().await;
            let sent = match w.as_mut() {
                Some(w) => async {
                    w.write_all(line.as_bytes()).await?;
                    w.flush().await
                }
                .await
                .is_ok(),
                None => false,
            };
            if !sent {
                lock(&self.pending).remove(&id);
                self.alive.store(false, Ordering::SeqCst);
                return Err(self.lost());
            }
        }
        match tokio::time::timeout(wait, rx).await {
            Ok(Ok(Ok(v))) => {
                if let Some(job) = proto::job_id(&v) {
                    lock(&self.jobs).insert(job);
                }
                Ok(v)
            }
            Ok(Ok(Err(e))) => Err(e.message),
            Ok(Err(_)) => Err(self.lost()),
            Err(_) => {
                lock(&self.pending).remove(&id);
                Err(format!("{}가 {}초 동안 답하지 않았어요.", self.who, wait.as_secs()))
            }
        }
    }

    /// Reads answers and events until the other side is gone or `end`. `on_event` gets every event, in order.
    pub async fn read(self: Arc<Self>, reader: Reader, on_event: impl Fn(Value)) {
        let mut lines = BufReader::new(reader).lines();
        loop {
            let line = tokio::select! {
                l = lines.next_line() => match l {
                    Ok(Some(line)) => line,
                    _ => break,
                },
                _ = self.ended.notified() => break,
            };
            match proto::parse_line_of(self.who, &line) {
                Some(Incoming::Reply { id, result }) => {
                    if let Some(tx) = lock(&self.pending).remove(&id) {
                        let _ = tx.send(result);
                    }
                }
                Some(Incoming::Event(ev)) => {
                    if let Some((job, true)) = proto::event_job(&ev) {
                        lock(&self.jobs).remove(&job);
                    }
                    on_event(ev);
                }
                _ => {}
            }
        }
        self.stop();
        lock(&self.pending).clear(); // waiting orders get "연결이 끊겼어요"
    }

    /// Nothing ordered for `limit` and no job of ours running.
    pub fn idle(&self, limit: Duration) -> bool {
        lock(&self.jobs).is_empty() && lock(&self.last_used).elapsed() >= limit
    }

    /// No more orders from now on.
    pub fn stop(&self) {
        self.alive.store(false, Ordering::SeqCst);
    }

    /// 방주: stop using this link. On Windows the pipe itself stays open until 방주 or Moa ends (a named pipe is only
    /// closed when both halves are dropped), so 방주 keeps running and keeps what it has found.
    pub async fn leave(&self) {
        self.stop();
        if let Some(w) = self.writer.lock().await.as_mut() {
            let _ = w.shutdown().await;
        }
    }

    /// Really close the pipe: the other side sees that Moa is gone.
    pub async fn end(&self) {
        self.stop();
        self.ended.notify_one();
        self.writer.lock().await.take();
    }
}

#[cfg(windows)]
pub(crate) async fn open_pipe(name: &str) -> std::io::Result<(Reader, Writer)> {
    use tokio::net::windows::named_pipe::ClientOptions;
    let path = format!(r"\\.\pipe\{name}");
    let until = Instant::now() + Duration::from_secs(2);
    loop {
        match ClientOptions::new().open(&path) {
            Ok(c) => {
                let (r, w) = tokio::io::split(c);
                return Ok((Box::new(r), Box::new(w)));
            }
            // ERROR_PIPE_BUSY: every instance is taken for a moment; try again.
            Err(e) if e.raw_os_error() == Some(231) && Instant::now() < until => {
                tokio::time::sleep(Duration::from_millis(50)).await;
            }
            Err(e) => return Err(e),
        }
    }
}

#[cfg(unix)]
pub(crate) async fn open_pipe(name: &str) -> std::io::Result<(Reader, Writer)> {
    // Qt puts a local server named `name` at <temp dir>/<name> on Unix.
    let s = tokio::net::UnixStream::connect(std::env::temp_dir().join(name)).await?;
    let (r, w) = tokio::io::split(s);
    Ok((Box::new(r), Box::new(w)))
}
