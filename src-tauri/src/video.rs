//! 0.18.0 영상: what the window cannot do by itself, done with 방주's ffmpeg (nothing is downloaded or installed).
//!
//! - `info`      what is in a video (tracks, subtitles, chapters)
//! - `open` / `read` / `close`   the video as pieces of mp4, from any point, for sound or picture formats the
//!   window cannot play. ffmpeg writes into a pipe and simply waits while nobody reads: no files, no disk space
//! - `subtitle`  subtitle files next to a video, or the ones inside it
//! - `same_sound`  where the opening and the ending are (soundmatch.rs)
//! - notes: how far each video was watched, openings … (%APPDATA%\com.moa.launcher\videos.json)
//!
//! ffmpeg.exe is started directly, never through cmd, and dies with Moa (`shell::own_child`).
//! Only videos inside the picked folders are ever opened. Nothing here changes a file of the user.

use crate::mediainfo::{self, MediaKind};
use crate::soundmatch as ear;
use crate::state::AppState;
use crate::videoinfo::{self as info, Pieces, VideoInfo};
use crate::{media, shell};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::HashMap;
use std::io::Read;
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdout, Command, Stdio};
use std::sync::atomic::{AtomicU32, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use tauri::{AppHandle, Manager};

const NO_TOOL: &str = "ffmpeg를 찾지 못했어요. 방주 폴더에 ffmpeg 부품이 있어야 해요.";
/// One answer of `read`: enough to go on, small enough to be there soon.
const PIECE: usize = 1024 * 1024;
const PIECE_LEAST: usize = 96 * 1024;
/// Openings are looked for in the first ten minutes, endings in the last seven.
const HEAD_SECS: f64 = 600.0;
const TAIL_SECS: f64 = 420.0;
/// A song of an opening: longer than a jingle, shorter than "the same video twice".
const SONG: (f64, f64) = (20.0, 240.0);

struct Stream {
    child: Mutex<Child>,
    out: Mutex<ChildStdout>,
    err: Arc<Mutex<String>>,
}
impl Drop for Stream {
    fn drop(&mut self) {
        end(&self.child);
    }
}

#[derive(Default)]
pub struct VideoHub {
    tool: Mutex<Option<PathBuf>>,
    /// Which of `videoinfo::ENCODERS` works on this PC.
    encoder: Mutex<Option<usize>>,
    zscale: Mutex<Option<bool>>,
    streams: Mutex<HashMap<u32, Arc<Stream>>>,
    next: AtomicU32,
    /// What `info` found, so `open` does not look again.
    infos: Mutex<HashMap<String, VideoInfo>>,
    /// One-shot jobs that a newer one of the same name replaces ("sub", "ear").
    jobs: Mutex<HashMap<&'static str, (u32, Option<Arc<Mutex<Child>>>)>>,
    prints: Mutex<HashMap<String, Arc<Vec<u32>>>>,
    notes: Mutex<Option<Value>>,
}

fn lock<T>(m: &Mutex<T>) -> std::sync::MutexGuard<'_, T> {
    m.lock().unwrap_or_else(|p| p.into_inner())
}
fn end(child: &Mutex<Child>) {
    let mut c = lock(child);
    let _ = c.kill();
    let _ = c.wait();
}
fn hub(app: &AppHandle) -> tauri::State<'_, AppState> {
    app.state::<AppState>()
}

/// Only videos inside the folders of 영상 or 갤러리, or found by 방주's [중복 찾기].
fn check(app: &AppHandle, path: &str) -> Result<(), String> {
    let picked = || [MediaKind::Videos, MediaKind::Photos].iter().any(|k| media::folders(app, *k).iter().any(|f| mediainfo::inside(path, f)));
    let ok = mediainfo::belongs(MediaKind::Videos, path) && (picked() || hub(app).media.found(path));
    ok.then_some(()).ok_or_else(|| "고른 폴더 안의 영상만 열 수 있어요.".into())
}

// ---------------------------------------------------------------- ffmpeg

/// 방주's own ffmpeg (imageio-ffmpeg in its .venv), else one on the PATH.
fn find_tool(app: &AppHandle) -> Option<PathBuf> {
    if let Some(p) = std::env::var_os("MOA_FFMPEG").map(PathBuf::from).filter(|p| p.is_file()) {
        return Some(p);
    }
    let venv = Path::new(&hub(app).settings().bangju_dir).join(".venv");
    let mut places = vec![venv.join("Lib").join("site-packages")];
    if let Ok(d) = std::fs::read_dir(venv.join("lib")) {
        places.extend(d.flatten().map(|e| e.path().join("site-packages")));
    }
    let name = if cfg!(windows) { "ffmpeg.exe" } else { "ffmpeg" };
    places
        .iter()
        .filter_map(|p| std::fs::read_dir(p.join("imageio_ffmpeg").join("binaries")).ok())
        .flat_map(|d| d.flatten().map(|e| e.path()))
        .find(|p| p.file_name().is_some_and(|n| n.to_string_lossy().starts_with("ffmpeg")) && (!cfg!(windows) || p.extension().is_some_and(|e| e == "exe")))
        .or_else(|| std::env::split_paths(&std::env::var_os("PATH")?).map(|d| d.join(name)).find(|p| p.is_file()))
}
fn tool(app: &AppHandle) -> Result<PathBuf, String> {
    let st = hub(app);
    let mut t = lock(&st.video.tool);
    if t.as_ref().is_none_or(|p| !p.is_file()) {
        *t = find_tool(app);
    }
    t.clone().ok_or_else(|| NO_TOOL.into())
}

fn command(exe: &Path, args: &[String], quiet: bool) -> Command {
    let mut c = Command::new(exe);
    c.args(args).stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        // CREATE_NO_WINDOW; BELOW_NORMAL for work nobody waits for
        c.creation_flags(0x0800_0000 | if quiet { 0x4000 } else { 0 });
    }
    let _ = quiet;
    c
}
fn start(c: &mut Command) -> Result<Child, String> {
    let child = c.spawn().map_err(|e| format!("ffmpeg를 켜지 못했어요: {e}"))?;
    shell::own_child(&child);
    Ok(child)
}
/// The last part of what ffmpeg complains about, kept while it runs (a full pipe would stop it).
fn listen(child: &mut Child, most: usize) -> Arc<Mutex<String>> {
    let text = Arc::new(Mutex::new(String::new()));
    if let Some(mut e) = child.stderr.take() {
        let t = text.clone();
        std::thread::spawn(move || {
            let mut b = [0u8; 4096];
            while let Ok(n) = e.read(&mut b) {
                if n == 0 {
                    break;
                }
                let mut s = lock(&t);
                if s.len() < most {
                    s.push_str(&String::from_utf8_lossy(&b[..n]));
                }
            }
        });
    }
    text
}

/// Run to the end and give (stdout, stderr). A newer job of the same name, or `stop`, ends it early.
fn run(app: &AppHandle, slot: &'static str, args: &[String], limit: Duration, quiet: bool) -> Result<(Vec<u8>, String), String> {
    let exe = tool(app)?;
    let mut child = start(&mut command(&exe, args, quiet))?;
    let err = listen(&mut child, 200_000);
    let mut out = child.stdout.take().ok_or("ffmpeg")?;
    let child = Arc::new(Mutex::new(child));
    let st = hub(app);
    let turn = {
        let mut j = lock(&st.video.jobs);
        let (turn, now) = j.entry(slot).or_default();
        *now = Some(child.clone());
        *turn
    };
    let clock = child.clone();
    let done = Arc::new(std::sync::atomic::AtomicBool::new(false));
    let seen = done.clone();
    std::thread::spawn(move || {
        let t = Instant::now();
        while t.elapsed() < limit && !seen.load(Ordering::SeqCst) {
            std::thread::sleep(Duration::from_millis(50));
        }
        if !seen.load(Ordering::SeqCst) {
            end(&clock);
        }
    });
    let mut bytes = Vec::new();
    let _ = out.read_to_end(&mut bytes);
    done.store(true, Ordering::SeqCst);
    let _ = lock(&child).wait();
    let mut j = lock(&st.video.jobs);
    let (now, kept) = j.entry(slot).or_default();
    if *now != turn {
        return Err("멈춤".into());
    }
    *kept = None;
    drop(j);
    // The listener may be a moment behind
    std::thread::sleep(Duration::from_millis(15));
    let e = lock(&err).clone();
    Ok((bytes, e))
}
/// End the job of this name; whatever waits for it gets an error.
pub fn stop(app: &AppHandle, slot: &'static str) {
    let st = hub(app);
    let old = {
        let mut j = lock(&st.video.jobs);
        let (turn, now) = j.entry(slot).or_default();
        *turn += 1;
        now.take()
    };
    if let Some(c) = old {
        end(&c);
    }
}
fn words(a: &[&str]) -> Vec<String> {
    a.iter().map(|s| s.to_string()).collect()
}

pub fn info(app: &AppHandle, path: &str) -> Result<VideoInfo, String> {
    check(app, path)?;
    info_of(app, path, "info")
}
fn info_of(app: &AppHandle, path: &str, slot: &'static str) -> Result<VideoInfo, String> {
    let st = hub(app);
    if let Some(v) = lock(&st.video.infos).get(path) {
        return Ok(v.clone());
    }
    let (_, text) = run(app, slot, &words(&["-hide_banner", "-nostdin", "-i", path]), Duration::from_secs(30), false)?;
    let v = info::parse_info(&text);
    if v.picture.is_none() && v.audio.is_empty() {
        return Err("이 파일에서 영상을 읽지 못했어요. 파일이 깨졌을 수 있어요.".into());
    }
    let mut kept = lock(&st.video.infos);
    if kept.len() > 60 {
        kept.clear();
    }
    kept.insert(path.to_string(), v.clone());
    Ok(v)
}

/// The first way to make a picture that works here: the graphics card, else the processor.
fn encoder(app: &AppHandle) -> usize {
    let st = hub(app);
    if let Some(n) = *lock(&st.video.encoder) {
        return n;
    }
    let last = info::ENCODERS.len() - 1;
    let n = (0..last)
        .find(|&i| {
            let mut a = words(&["-hide_banner", "-v", "error", "-nostdin", "-f", "lavfi", "-i", "color=black:s=640x360:r=30", "-frames:v", "8", "-pix_fmt", "yuv420p", "-c:v", info::ENCODERS[i].0]);
            a.extend(words(info::ENCODERS[i].1));
            a.extend(words(&["-f", "mp4", "-movflags", "frag_keyframe+empty_moov", "pipe:1"]));
            run(app, "try", &a, Duration::from_secs(10), false).is_ok_and(|(out, _)| out.len() > 1000)
        })
        .unwrap_or(last);
    *lock(&st.video.encoder) = Some(n);
    n
}
fn zscale(app: &AppHandle) -> bool {
    let st = hub(app);
    if let Some(z) = *lock(&st.video.zscale) {
        return z;
    }
    let z = run(app, "try", &words(&["-hide_banner", "-filters"]), Duration::from_secs(10), false).is_ok_and(|(out, _)| String::from_utf8_lossy(&out).contains(" zscale "));
    *lock(&st.video.zscale) = Some(z);
    z
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Opened {
    id: u32,
    /// "" = the picture is kept, else how it is made ("h264_nvenc").
    encoder: String,
}

/// Start giving pieces of this video from `from` seconds on. `remake`: the picture too. `safe`: with the processor only.
pub fn open(app: &AppHandle, path: &str, from: f64, audio: Option<usize>, remake: bool, safe: bool) -> Result<Opened, String> {
    check(app, path)?;
    let v = info_of(app, path, "info")?;
    let enc = remake.then(|| if safe { info::ENCODERS.len() - 1 } else { encoder(app) });
    let hdr = v.picture.as_ref().is_some_and(|p| p.hdr);
    let args = info::piece_args(&Pieces { path, from, audio, encoder: enc, picture: v.picture.as_ref(), zscale: remake && hdr && zscale(app) });
    let mut child = start(&mut command(&tool(app)?, &args, false))?;
    let err = listen(&mut child, 4000);
    let out = child.stdout.take().ok_or("ffmpeg")?;
    let st = hub(app);
    let id = st.video.next.fetch_add(1, Ordering::SeqCst) + 1;
    let mut all = lock(&st.video.streams);
    // One player, one stream. A page that was reloaded leaves its old one behind
    let old: Vec<_> = all.drain().collect();
    all.insert(id, Arc::new(Stream { child: Mutex::new(child), out: Mutex::new(out), err }));
    drop(all);
    std::thread::spawn(move || drop(old));
    Ok(Opened { id, encoder: enc.map(|i| info::ENCODERS[i].0.to_string()).unwrap_or_default() })
}

/// The next piece. Empty = the video ended.
pub fn read(app: &AppHandle, id: u32) -> Result<Vec<u8>, String> {
    let Some(s) = lock(&hub(app).video.streams).get(&id).cloned() else { return Err("멈춤".into()) };
    let mut out = lock(&s.out);
    let mut b = vec![0u8; PIECE];
    let mut n = 0;
    while n < PIECE_LEAST {
        match out.read(&mut b[n..]) {
            Ok(0) | Err(_) => break,
            Ok(k) => n += k,
        }
    }
    b.truncate(n);
    if n == 0 {
        drop(out);
        let ok = lock(&s.child).wait().is_ok_and(|c| c.success());
        std::thread::sleep(Duration::from_millis(15));
        let e = lock(&s.err).trim().to_string();
        if !ok && !e.is_empty() {
            return Err(e.lines().last().unwrap_or("ffmpeg").chars().take(300).collect());
        }
    }
    Ok(b)
}
pub fn close(app: &AppHandle, id: u32) {
    let old = lock(&hub(app).video.streams).remove(&id);
    if let Some(s) = old {
        end(&s.child); // also wakes a `read` that is waiting for it
    }
}

// ---------------------------------------------------------------- subtitles

/// Subtitle files in the folder of the video (and in a "Subs" folder in it). Which one fits is decided in lib/video.ts.
pub fn subtitle_files(app: &AppHandle, path: &str) -> Result<Vec<String>, String> {
    check(app, path)?;
    let Some(dir) = Path::new(path).parent() else { return Ok(Vec::new()) };
    let mut out = Vec::new();
    let mut add = |d: &Path, deeper: &mut Vec<PathBuf>| {
        for e in std::fs::read_dir(d).into_iter().flatten().flatten().take(20_000) {
            let p = e.path();
            let name = e.file_name().to_string_lossy().to_lowercase();
            if matches!(name.as_str(), "subs" | "sub" | "subtitles" | "subtitle" | "자막") && p.is_dir() {
                deeper.push(p);
            } else if info::is_subtitle(&name) && !name.starts_with("._") {
                out.push(p.to_string_lossy().to_string());
            }
        }
    };
    let mut deeper = Vec::new();
    add(dir, &mut deeper);
    for d in deeper.clone() {
        add(&d, &mut deeper);
    }
    out.sort();
    out.truncate(3000);
    Ok(out)
}

/// The text of a subtitle file, wherever the person took it from.
pub fn subtitle_file(path: &str) -> Result<String, String> {
    if !info::is_subtitle(path) {
        return Err("자막 파일(smi · srt · ass · vtt)만 열 수 있어요.".into());
    }
    let len = std::fs::metadata(path).map_err(|_| "자막 파일을 찾지 못했어요.")?.len();
    if len > info::MAX_SUBTITLE {
        return Err("자막 파일이 너무 커요.".into());
    }
    std::fs::read(path).map(|b| info::subtitle_text(&b)).map_err(|e| format!("자막 파일을 읽지 못했어요: {e}"))
}

/// A text subtitle inside the video. ffmpeg has to go through the whole file, so the result is kept.
pub fn subtitle_inside(app: &AppHandle, path: &str, index: usize) -> Result<String, String> {
    check(app, path)?;
    let v = info_of(app, path, "info")?;
    let track = v.subs.get(index).ok_or("그 자막이 없어요.")?;
    let ass = matches!(track.codec.as_str(), "ass" | "ssa");
    if !ass && !matches!(track.codec.as_str(), "subrip" | "srt" | "mov_text" | "webvtt" | "text") {
        return Err("그림으로 된 자막은 아직 보여 주지 못해요.".into());
    }
    let m = std::fs::metadata(path).map_err(|e| e.to_string())?;
    let time = m.modified().ok().and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok()).map_or(0, |d| d.as_millis());
    let dir = hub(app).paths.cache_dir.join("subs");
    let kept = dir.join(format!("{}.txt", crate::util::stable_id("sub", &format!("{path}|{}|{time}|{index}", m.len()))));
    if let Ok(s) = std::fs::read_to_string(&kept) {
        return Ok(s);
    }
    stop(app, "sub");
    let map = format!("0:s:{index}");
    let mut a = words(&["-hide_banner", "-v", "error", "-nostdin", "-i", path, "-map", &map]);
    a.extend(words(if ass { &["-c:s", "copy", "-f", "ass", "pipe:1"] } else { &["-c:s", "subrip", "-f", "srt", "pipe:1"] }));
    let (out, err) = run(app, "sub", &a, Duration::from_secs(600), false)?;
    if out.is_empty() {
        return Err(format!("영상 안의 자막을 꺼내지 못했어요. {}", err.lines().last().unwrap_or("")));
    }
    let text = String::from_utf8_lossy(&out).into_owned();
    let _ = std::fs::create_dir_all(&dir);
    tidy(&dir, 300);
    let _ = std::fs::write(&kept, &text);
    Ok(text)
}
/// Our own small files: only the newest ones stay.
fn tidy(dir: &Path, most: usize) {
    let mut all: Vec<_> = std::fs::read_dir(dir).into_iter().flatten().flatten().filter_map(|e| Some((e.metadata().ok()?.modified().ok()?, e.path()))).collect();
    if all.len() > most {
        all.sort();
        for (_, p) in &all[..all.len() - most] {
            let _ = std::fs::remove_file(p);
        }
    }
}

// ---------------------------------------------------------------- opening and ending, by ear

#[derive(Debug, Clone, Default, Serialize)]
pub struct Songs {
    op: Option<[f64; 2]>,
    ed: Option<[f64; 2]>,
}
/// A part the person marked in another episode.
#[derive(Debug, Deserialize)]
pub struct Clip {
    path: String,
    from: f64,
    to: f64,
}

fn print(app: &AppHandle, path: &str, from: f64, secs: f64) -> Result<Arc<Vec<u32>>, String> {
    let key = format!("{path}|{from:.0}|{secs:.0}");
    let st = hub(app);
    if let Some(p) = lock(&st.video.prints).get(&key) {
        return Ok(p.clone());
    }
    let (at, len, rate) = (format!("{from:.3}"), format!("{secs:.3}"), ear::RATE.to_string());
    let a = words(&["-hide_banner", "-v", "error", "-nostdin", "-ss", &at, "-t", &len, "-i", path, "-map", "0:a:0", "-vn", "-sn", "-dn", "-ac", "1", "-ar", &rate, "-f", "s16le", "pipe:1"]);
    let (pcm, _) = run(app, "ear", &a, Duration::from_secs(300), true)?;
    let pcm: Vec<i16> = pcm.chunks_exact(2).map(|b| i16::from_le_bytes([b[0], b[1]])).collect();
    let p = Arc::new(ear::print_of(&pcm));
    let mut kept = lock(&st.video.prints);
    if kept.len() > 40 {
        kept.clear();
    }
    kept.insert(key, p.clone());
    Ok(p)
}
fn head_and_tail(secs: f64) -> ((f64, f64), (f64, f64)) {
    let tail = (secs - TAIL_SECS).max(secs * 0.5);
    ((0.0, HEAD_SECS.min(secs * 0.5)), (tail, secs - tail))
}

/// The songs `path` shares with one of `others` (nearest episode first). Also says where they are in the others.
pub fn same_sound(app: &AppHandle, path: &str, others: &[String]) -> Result<HashMap<String, Songs>, String> {
    check(app, path)?;
    stop(app, "ear");
    let turn = lock(&hub(app).video.jobs).entry("ear").or_default().0;
    let gone = || lock(&hub(app).video.jobs).entry("ear").or_default().0 != turn;
    let mut all: HashMap<String, Songs> = HashMap::new();
    let mine = info_of(app, path, "ear")?;
    let (h, t) = head_and_tail(mine.secs);
    for o in others.iter().take(5) {
        if gone() {
            return Err("멈춤".into());
        }
        if check(app, o).is_err() || o == path {
            continue;
        }
        let Ok(their) = info_of(app, o, "ear") else { continue };
        // A film next to an episode, or a preview
        if their.audio.is_empty() || their.secs < mine.secs * 0.5 || their.secs > mine.secs * 2.0 {
            continue;
        }
        let (oh, ot) = head_and_tail(their.secs);
        for (ending, a, b) in [(false, h, oh), (true, t, ot)] {
            let now = all.get(path).map(|s| if ending { s.ed } else { s.op });
            if matches!(now, Some(Some(_))) {
                continue;
            }
            let (x, y) = (print(app, path, a.0, a.1)?, print(app, o, b.0, b.1)?);
            if gone() {
                return Err("멈춤".into());
            }
            if let Some(s) = ear::longest_same(&x, &y, SONG.0, SONG.1) {
                for (p, from) in [(path, a.0 + s.a), (o.as_str(), b.0 + s.b)] {
                    let e = all.entry(p.to_string()).or_default();
                    *(if ending { &mut e.ed } else { &mut e.op }) = Some([from, from + s.secs]);
                }
            }
        }
        if all.get(path).is_some_and(|s| s.op.is_some() && s.ed.is_some()) {
            break;
        }
    }
    all.entry(path.to_string()).or_default();
    Ok(all)
}

/// Where a part marked in another episode is in this one.
pub fn same_clip(app: &AppHandle, path: &str, clip: &Clip) -> Result<Option<[f64; 2]>, String> {
    check(app, path)?;
    check(app, &clip.path)?;
    let len = clip.to - clip.from;
    if !(5.0..=600.0).contains(&len) {
        return Ok(None);
    }
    stop(app, "ear");
    let secs = info_of(app, path, "ear")?.secs;
    // The same half of the video, and some more
    let first = clip.from < secs * 0.5;
    let (from, span) = if first { (0.0, (secs * 0.6).min(1500.0)) } else { ((secs * 0.4).max(secs - 1500.0), secs) };
    let part = print(app, &clip.path, clip.from, len)?;
    let whole = print(app, path, from, span.min(secs - from))?;
    Ok(ear::find_clip(&whole, &part).map(|at| [from + at, (from + at + len).min(secs)]))
}

// ---------------------------------------------------------------- notes

fn notes_file(app: &AppHandle) -> PathBuf {
    hub(app).paths.data_dir.join("videos.json")
}
fn with_notes<R>(app: &AppHandle, f: impl FnOnce(&mut Value) -> R) -> R {
    let st = hub(app);
    let mut n = lock(&st.video.notes);
    let v = n.get_or_insert_with(|| {
        let v: Value = crate::store::load_json(&notes_file(app));
        if v.is_object() { v } else { json!({}) }
    });
    for k in ["files", "folders"] {
        if !v[k].is_object() {
            v[k] = json!({});
        }
    }
    f(v)
}
pub fn notes(app: &AppHandle) -> Value {
    with_notes(app, |v| v.clone())
}
/// Keep what is said about one video ("files") or folder ("folders"). `null` = forget it.
pub fn note(app: &AppHandle, part: &str, key: &str, value: Value) -> Result<(), String> {
    if !matches!(part, "files" | "folders") || key.is_empty() || key.len() > 2000 {
        return Err("잘못된 부탁이에요.".into());
    }
    with_notes(app, |v| {
        if let Some(m) = v[part].as_object_mut() {
            if value.is_null() {
                m.remove(key);
            } else {
                m.insert(key.to_string(), value);
            }
        }
        crate::store::save_json(&notes_file(app), v)
    })
}
