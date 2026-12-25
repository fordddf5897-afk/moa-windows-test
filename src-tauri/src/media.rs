//! 0.17.0 갤러리 · 음악 (0.18.0 · 영상): keeps the lists, and hands pictures and songs to the window.
//!
//! Lists: `list` walks the folders (fast, names and sizes only) and `read` then looks into the files it
//! does not know yet (dates of photos, titles of songs), a little at a time with progress events.
//! What was read is kept in %LOCALAPPDATA%\com.moa.launcher\gallery.json · music.json · video.json.
//!
//! Files: the window asks `http://moamedia.localhost/<path>?k=…` and gets
//!   (nothing)   the file itself, in parts when asked (songs)
//!   k=thumb     the small picture Windows has for it (&s=pixels, &v=time of the file). thumbs.rs keeps them
//!   k=cover     the album picture of a song: Windows' own → inside the file → cover.jpg next to it
//! `mediainfo::may_serve` decides every time: only pictures, videos and songs in the folders the user picked
//! (0.19.0: and those 방주 has just found, `mediainfo::Found`).

use crate::mediainfo::{self as info, Item, MediaKind, Photo, Song, Video};
use crate::shell::{self, IconPixels};
use crate::state::AppState;
use crate::thumbs::{Ask, Thumbs};
use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicU32, AtomicUsize, Ordering};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::{Duration, Instant};
use tauri::http::{header, Request, Response, StatusCode};
use tauri::{AppHandle, Emitter, Manager};

pub const SCHEME: &str = "moamedia";
const EVENT_PROGRESS: &str = "media:progress";
/// 0.18.0: the new part of the list while a walk is still going on.
const EVENT_FOUND: &str = "media:found";
/// How long a finished walk is good enough to go on from.
const FRESH: Duration = Duration::from_secs(600);
const SAVE_EVERY: Duration = Duration::from_secs(15);
/// Files read between two progress events.
const STEP: usize = 64;
/// A disk with many small reads does not get faster with more than a few at a time.
const READERS: usize = 4;
/// A file is looked into at least this often, even when pictures are asked for all the time.
const WAIT_FOR_THUMBS: Duration = Duration::from_secs(4);
/// One part of a song.
const PART: u64 = 1024 * 1024;
/// A picture larger than this is not sent whole (the small one is shown).
const MAX_WHOLE: u64 = 400 * 1024 * 1024;

struct Shelf<T> {
    known: Mutex<Option<HashMap<String, T>>>,
    reading: AtomicBool,
    /// Goes up when a walk starts or the folders change; the walk or the reading that is still going on then stops.
    turn: AtomicU32,
    /// The last complete walk, so that looking into the new files does not walk a whole drive once more.
    last: Mutex<Option<(Instant, Vec<String>, bool, MediaList<T>)>>,
}
impl<T> Default for Shelf<T> {
    fn default() -> Self {
        Shelf { known: Mutex::new(None), reading: AtomicBool::new(false), turn: AtomicU32::new(0), last: Mutex::new(None) }
    }
}

/// Lives in AppState.
#[derive(Default)]
pub struct MediaHub {
    photos: Shelf<Photo>,
    songs: Shelf<Song>,
    videos: Shelf<Video>,
    thumbs: OnceLock<Arc<Thumbs>>,
    /// 0.19.0: [중복 찾기] 의 목록에 있는 파일
    found: Mutex<info::Found>,
}
impl MediaHub {
    /// What 방주 answered to an order of [중복 찾기] or [사진 고르기].
    pub fn learn(&self, cmd: &str, answer: &serde_json::Value) {
        lock(&self.found).learn(cmd, answer);
    }
    pub fn found(&self, path: &str) -> bool {
        lock(&self.found).has(path)
    }
    /// The folders of this list changed: whatever is still going through the old ones can stop.
    pub fn folders_changed(&self, kind: MediaKind) {
        match kind {
            MediaKind::Photos => &self.photos.turn,
            MediaKind::Music => &self.songs.turn,
            MediaKind::Videos => &self.videos.turn,
        }
        .fetch_add(1, Ordering::SeqCst);
    }
}

fn lock<T>(m: &Mutex<T>) -> std::sync::MutexGuard<'_, T> {
    m.lock().unwrap_or_else(|p| p.into_inner())
}

/// The answer to `media_list`.
#[derive(Clone, serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct MediaList<T> {
    items: Vec<T>,
    /// Files that were not looked into yet.
    todo: usize,
    /// Folders that are not there now (an unplugged drive).
    missing: Vec<String>,
    /// There were more files than `info::MAX_FILES`.
    capped: bool,
    /// Hidden, program and game folders that were not looked into.
    left_out: usize,
    /// The folders changed on the way: not complete, ask again.
    stopped: bool,
}

fn file_of(app: &AppHandle, kind: MediaKind) -> PathBuf {
    let paths = &app.state::<AppState>().paths;
    paths.cache_dir.join(match kind {
        MediaKind::Photos => "gallery.json",
        MediaKind::Music => "music.json",
        MediaKind::Videos => "video.json",
    })
}

pub fn folders(app: &AppHandle, kind: MediaKind) -> Vec<String> {
    let st = app.state::<AppState>();
    let s = st.settings();
    match kind {
        MediaKind::Photos => s.gallery_folders.clone(),
        MediaKind::Music => s.music_folders.clone(),
        MediaKind::Videos => s.video_folders.clone(),
    }
}

/// What was read before, from memory or from the file.
fn known<T: Item>(app: &AppHandle, shelf: &Shelf<T>) -> HashMap<String, T> {
    lock(&shelf.known)
        .get_or_insert_with(|| {
            let old: Vec<T> = crate::store::load_json(&file_of(app, T::KIND));
            old.into_iter().map(|x| (x.path().to_string(), x)).collect()
        })
        .clone()
}

fn look(app: &AppHandle) -> (info::Look, bool) {
    let st = app.state::<AppState>();
    let deep = st.settings().media_deep;
    let games: serde_json::Value = crate::store::load_json(&st.paths.bangju_games_file());
    let games = games["games"].as_array().into_iter().flatten().filter_map(|g| g["path"].as_str().map(str::to_string)).collect::<Vec<_>>();
    let windows = std::env::var("SystemRoot").unwrap_or_else(|_| r"C:\Windows".into());
    (info::Look::new(&windows, games, deep), deep)
}

fn walk<T: Item>(app: &AppHandle, shelf: &Shelf<T>) -> MediaList<T> {
    let turn = shelf.turn.fetch_add(1, Ordering::SeqCst) + 1;
    let (roots, (look, deep)) = (folders(app, T::KIND), look(app));
    let mut found = 0;
    let w = info::walk(&roots, &known(app, shelf), &look, &mut |new: &[T], at| {
        found += new.len();
        let _ = app.emit(EVENT_FOUND, serde_json::json!({ "kind": T::KIND, "items": new, "found": found, "at": at }));
        shelf.turn.load(Ordering::SeqCst) == turn
    });
    let list = MediaList { todo: w.items.iter().filter(|x| x.needs_read()).count(), items: w.items, missing: w.missing, capped: w.capped, left_out: w.left_out, stopped: w.stopped };
    if !list.stopped {
        *lock(&shelf.last) = Some((Instant::now(), roots, deep, list.clone()));
    }
    list
}

fn save<T: Item>(app: &AppHandle, shelf: &Shelf<T>, list: &MediaList<T>) {
    // Files of an unplugged drive are kept, so nothing has to be read again when it comes back
    let mut all = known(app, shelf);
    all.retain(|p, _| list.missing.iter().any(|f| info::inside(p, f)));
    all.extend(list.items.iter().map(|x| (x.path().to_string(), x.clone())));
    if let Err(e) = crate::store::save_json_small(&file_of(app, T::KIND), &all.values().collect::<Vec<_>>()) {
        eprintln!("[media] {e}");
    }
    *lock(&shelf.known) = Some(all);
}

/// Look into the files that are new or changed, then keep and return the list.
fn read<T: Item>(app: &AppHandle, shelf: &Shelf<T>) -> MediaList<T> {
    let deep = app.state::<AppState>().settings().media_deep;
    let fresh = lock(&shelf.last).take().filter(|(at, roots, d, _)| at.elapsed() < FRESH && *roots == folders(app, T::KIND) && *d == deep);
    let mut list = fresh.map(|(.., l)| l).unwrap_or_else(|| walk(app, shelf));
    if list.stopped || shelf.reading.swap(true, Ordering::SeqCst) {
        return list; // the folders changed, or the first one is still at it
    }
    let turn = shelf.turn.load(Ordering::SeqCst);
    let going = || shelf.turn.load(Ordering::SeqCst) == turn;
    let total = list.todo;
    let done = AtomicUsize::new(0);
    let tell = |n: usize| {
        let _ = app.emit(EVENT_PROGRESS, serde_json::json!({ "kind": T::KIND, "done": n, "total": total }));
    };
    if total > 0 {
        tell(0);
    }
    let mut saved = Instant::now();
    let todo: Vec<usize> = (0..list.items.len()).filter(|&i| list.items[i].needs_read()).collect();
    // A few hundred at a time: what was read is kept now and then, so closing Moa half-way does not lose it
    for part in todo.chunks(STEP * 8) {
        let work: Vec<Mutex<T>> = part.iter().map(|&i| Mutex::new(list.items[i].clone())).collect();
        let next = AtomicUsize::new(0);
        std::thread::scope(|s| {
            for _ in 0..READERS {
                s.spawn(|| {
                    while let Some(x) = work.get(next.fetch_add(1, Ordering::SeqCst)) {
                        // 0.18.2: the pictures of the cards on the screen first
                        let since = Instant::now();
                        while going() && since.elapsed() < WAIT_FOR_THUMBS && app.state::<AppState>().media.thumbs.get().is_some_and(|t| t.busy()) {
                            std::thread::sleep(Duration::from_millis(25));
                        }
                        if !going() {
                            return;
                        }
                        lock(x).read();
                        let n = done.fetch_add(1, Ordering::SeqCst) + 1;
                        if n % STEP == 0 {
                            tell(n);
                        }
                    }
                });
            }
        });
        for (&i, x) in part.iter().zip(work) {
            list.items[i] = x.into_inner().unwrap_or_else(|p| p.into_inner());
        }
        if !going() {
            list.stopped = true;
            break;
        }
        if saved.elapsed() > SAVE_EVERY {
            saved = Instant::now();
            save(app, shelf, &list);
        }
    }
    list.todo = list.items.iter().filter(|x| x.needs_read()).count();
    save(app, shelf, &list);
    shelf.reading.store(false, Ordering::SeqCst);
    list
}

/// What is remembered of the picked folders, at once. A whole drive can take minutes to go through again.
fn remembered<T: Item>(app: &AppHandle, shelf: &Shelf<T>) -> Vec<T> {
    let roots = folders(app, T::KIND);
    known(app, shelf).into_values().filter(|x| roots.iter().any(|f| info::inside(x.path(), f))).collect()
}

/// `look`: also look into the files that are not known yet.
pub fn list(app: &AppHandle, kind: MediaKind, look: bool) -> Result<serde_json::Value, String> {
    let hub = &app.state::<AppState>().media;
    match (kind, look) {
        (MediaKind::Photos, false) => serde_json::to_value(walk(app, &hub.photos)),
        (MediaKind::Photos, true) => serde_json::to_value(read(app, &hub.photos)),
        (MediaKind::Music, false) => serde_json::to_value(walk(app, &hub.songs)),
        (MediaKind::Music, true) => serde_json::to_value(read(app, &hub.songs)),
        (MediaKind::Videos, false) => serde_json::to_value(walk(app, &hub.videos)),
        (MediaKind::Videos, true) => serde_json::to_value(read(app, &hub.videos)),
    }
    .map_err(|e| e.to_string())
}
pub fn known_list(app: &AppHandle, kind: MediaKind) -> Result<serde_json::Value, String> {
    let hub = &app.state::<AppState>().media;
    match kind {
        MediaKind::Photos => serde_json::to_value(remembered(app, &hub.photos)),
        MediaKind::Music => serde_json::to_value(remembered(app, &hub.songs)),
        MediaKind::Videos => serde_json::to_value(remembered(app, &hub.videos)),
    }
    .map_err(|e| e.to_string())
}

// ---------------------------------------------------------------- the moamedia address

type Reply = Response<Vec<u8>>;

fn status(code: StatusCode) -> Reply {
    Response::builder().status(code).body(Vec::new()).unwrap_or_default()
}

/// JPEG for ordinary pictures, PNG where parts are see-through.
fn encode(px: &IconPixels) -> Option<(&'static str, Vec<u8>)> {
    let mut out = Vec::new();
    if px.rgba.chunks_exact(4).all(|p| p[3] == 255) {
        let (w, h) = (u16::try_from(px.w).ok()?, u16::try_from(px.h).ok()?);
        jpeg_encoder::Encoder::new(&mut out, 84).encode(&px.rgba, w, h, jpeg_encoder::ColorType::Rgba).ok()?;
        Some(("image/jpeg", out))
    } else {
        px.write_png(&mut out).then_some(("image/png", out))
    }
}

fn picture(path: &str, size: i32, cover: bool) -> Option<(&'static str, Vec<u8>)> {
    let small = |p: &str| shell::thumbnail_rgba(p, size).and_then(|px| encode(&px));
    if !cover {
        return small(path);
    }
    let p = Path::new(path);
    small(path).or_else(|| info::cover_in(p)).or_else(|| {
        let beside = info::cover_beside(p)?;
        let b = beside.to_string_lossy();
        small(&b).or_else(|| Some((info::content_type(&b), std::fs::read(&beside).ok()?)))
    })
}

fn whole_or_part(path: &str, range: Option<&str>) -> Reply {
    use std::io::{Read, Seek, SeekFrom};
    let Ok(mut f) = std::fs::File::open(path) else { return status(StatusCode::NOT_FOUND) };
    let len = f.metadata().map(|m| m.len()).unwrap_or(0);
    let kind = info::content_type(path);
    let mut body = Vec::new();
    let reply = Response::builder().header(header::CONTENT_TYPE, kind).header(header::ACCEPT_RANGES, "bytes");
    let reply = if let Some(r) = range {
        let Some((a, b)) = info::range(r, len, PART) else {
            return Response::builder().status(StatusCode::RANGE_NOT_SATISFIABLE).header(header::CONTENT_RANGE, format!("bytes */{len}")).body(Vec::new()).unwrap_or_default();
        };
        if f.seek(SeekFrom::Start(a)).is_err() || f.take(b - a + 1).read_to_end(&mut body).is_err() {
            return status(StatusCode::INTERNAL_SERVER_ERROR);
        }
        reply.status(StatusCode::PARTIAL_CONTENT).header(header::CONTENT_RANGE, format!("bytes {a}-{b}/{len}"))
    } else {
        if len > MAX_WHOLE || f.read_to_end(&mut body).is_err() {
            return status(StatusCode::PAYLOAD_TOO_LARGE);
        }
        reply
    };
    reply.header(header::CONTENT_LENGTH, body.len()).body(body).unwrap_or_default()
}

/// Answers one request of the window (registered in lib.rs).
pub async fn serve(app: AppHandle, req: Request<Vec<u8>>) -> Reply {
    let uri = req.uri();
    let Ok(path) = crate::util::percent_decode(uri.path().trim_start_matches('/')) else { return status(StatusCode::BAD_REQUEST) };
    if !info::may_serve(&path, &folders(&app, MediaKind::Photos), &folders(&app, MediaKind::Music), &folders(&app, MediaKind::Videos)) && !app.state::<AppState>().media.found(&path) {
        return status(StatusCode::FORBIDDEN);
    }
    let ask = |name: &str| uri.query().unwrap_or("").split('&').find_map(|q| q.strip_prefix(name)?.strip_prefix('=')).map(str::to_string);
    let kind = ask("k").unwrap_or_default();
    let range = req.headers().get(header::RANGE).and_then(|r| r.to_str().ok()).map(str::to_string);
    if kind.is_empty() {
        return tauri::async_runtime::spawn_blocking(move || whole_or_part(&path, range.as_deref())).await.unwrap_or_default();
    }
    let size = ask("s").and_then(|s| s.parse::<i32>().ok()).unwrap_or(256).clamp(48, 2560);
    let stamp = ask("v").and_then(|v| v.parse().ok()).unwrap_or(0);
    let (thumbs, ask) = (thumbs(&app), Ask { path, stamp, size, cover: kind == "cover" });
    let had = {
        let (thumbs, ask) = (thumbs.clone(), ask.clone());
        tauri::async_runtime::spawn_blocking(move || thumbs.have(&ask)).await.ok().flatten()
    };
    let made = match had {
        Some(p) => p,
        None => {
            let (tx, rx) = tokio::sync::oneshot::channel();
            thumbs.ask(ask, Box::new(move |p| drop(tx.send(p))));
            rx.await.ok().flatten()
        }
    };
    match made {
        Some(p) => Response::builder()
            .header(header::CONTENT_TYPE, p.mime)
            .header(header::CONTENT_LENGTH, p.body.len())
            .header(header::CACHE_CONTROL, "max-age=86400")
            .body(p.body.to_vec())
            .unwrap_or_default(),
        None => status(StatusCode::NOT_FOUND),
    }
}

fn thumbs(app: &AppHandle) -> Arc<Thumbs> {
    let st = app.state::<AppState>();
    st.media.thumbs.get_or_init(|| Thumbs::open(st.paths.cache_dir.join("thumbs"), shell::com_init, Box::new(|a| picture(&a.path, a.size, a.cover)))).clone()
}

/// 0.18.2: the small pictures of these files are made while nothing else waits (path, time). Empty = stop.
pub fn ahead(app: &AppHandle, files: Vec<(String, u64)>, size: i32) {
    let (photos, music, videos) = (folders(app, MediaKind::Photos), folders(app, MediaKind::Music), folders(app, MediaKind::Videos));
    let size = size.clamp(48, 800);
    thumbs(app).ahead(files.into_iter().filter(|(p, _)| info::may_serve(p, &photos, &music, &videos) || app.state::<AppState>().media.found(p)).map(|(path, stamp)| Ask { path, stamp, size, cover: false }).collect());
}
