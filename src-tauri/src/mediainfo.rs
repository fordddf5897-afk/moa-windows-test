//! 0.17.0 갤러리 · 음악, 0.18.0 영상: what can be told about a file without Tauri (tested in tools/logic-tests).
//!
//! - which files belong to 갤러리 / 음악, and which folders may be added
//! - the walk through the folders (never follows links, skips hidden folders and 방주's 보관함)
//! - when a photo was taken (EXIF), a song's title · artist · album · length (lofty)
//! - old Korean / Japanese tags that would show as "¾ÆÀÌÀ¯"
//! - what the `moamedia` address may hand out: only files inside the folders the user picked
//!
//! Everything here only reads. A file that is still in the cloud (OneDrive) is listed but never opened,
//! because opening it would download it.

use serde::{Deserialize, Serialize};
use crate::videoinfo;
use std::collections::{HashMap, HashSet};
use std::path::Path;
use walkdir::WalkDir;

/// Pictures the window itself can draw. The others are shown through Windows' own thumbnail.
pub const WEB_IMAGES: &[&str] = &["jpg", "jpeg", "jfif", "png", "gif", "webp", "bmp", "avif"];
const OTHER_IMAGES: &[&str] = &["heic", "heif", "tif", "tiff", "dng", "cr2", "cr3", "nef", "arw", "orf", "rw2", "raf"];
const VIDEOS: &[&str] = &["mp4", "mkv", "avi", "mov", "wmv", "webm", "m4v", "ts", "m2ts", "mts", "flv", "mpg", "mpeg", "3gp", "ogv", "vob", "rmvb"];
const SONGS: &[&str] = &["mp3", "flac", "wav", "m4a", "ogg", "opus", "aac", "wma", "ape", "aif", "aiff"];
/// Album pictures that lie next to the songs.
const COVER_NAMES: &[&str] = &["cover", "folder", "front", "album", "albumart"];

/// Past this many files the list stops (and says so).
pub const MAX_FILES: usize = 200_000;
/// How much of a picture is read to find its date. In a JPEG the EXIF block is at most 64 KB and comes first.
const HEAD: usize = 128 * 1024;
/// Pictures that never carry the date of the camera (screenshots, drawings, game cards): not opened at all.
/// On a slow disk opening tens of thousands of them took many minutes for nothing (0.18.0).
const NO_DATE: &[&str] = &["png", "gif", "bmp", "avif"];
/// 0.18.0, a whole drive was picked: folders of programs are left out unless the person wants everything
/// (`Look::deep`). Right under the drive, and at any depth.
const PROGRAM_FOLDERS: &[&str] = &["program files", "program files (x86)", "programdata", "windows.old", "windowsapps", "perflogs", "recovery", "msocache", "xboxgames"];
const PARTS_FOLDERS: &[&str] = &["appdata", "steamapps", "node_modules", "site-packages", "__pycache__", "venv"];

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum MediaKind {
    Photos,
    Music,
    Videos,
}

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", default)]
pub struct Photo {
    pub path: String,
    pub size: u64,
    /// Last change, unix ms.
    pub mtime: u64,
    pub video: bool,
    /// "2024-05-03T14:22:10" as the camera wrote it (its own clock). "" = not in the file.
    #[serde(skip_serializing_if = "String::is_empty")]
    pub taken: String,
    /// Only in the cloud: not on this PC yet.
    pub cloud: bool,
    /// The file was already looked into.
    pub read: bool,
}

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", default)]
pub struct Song {
    pub path: String,
    pub size: u64,
    pub mtime: u64,
    pub title: String,
    pub artist: String,
    pub album: String,
    pub album_artist: String,
    pub track: u32,
    pub disc: u32,
    pub secs: u32,
    pub cloud: bool,
    pub read: bool,
}

/// 0.18.0: one line of the 영상 tab. (갤러리 keeps its videos as `Photo`.)
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", default)]
pub struct Video {
    pub path: String,
    pub size: u64,
    pub mtime: u64,
    /// 0 = not known.
    pub secs: u32,
    /// 0.18.1: of the picture, as ffmpeg calls it ("h264", "hevc"). "" = not known.
    pub codec: String,
    pub cloud: bool,
    /// Which `VIDEO_LOOK` read this. Lists kept by an older version are read once more.
    pub look: u8,
}
/// 1 = length, 2 = and the codec (0.18.1).
const VIDEO_LOOK: u8 = 2;

/// What 갤러리 and 음악 share: a file found by the walk, filled in later by reading it.
pub trait Item: Clone + Default + Serialize + for<'a> Deserialize<'a> + Send + Sync {
    const KIND: MediaKind;
    fn found(path: String, size: u64, mtime: u64, cloud: bool) -> Self;
    fn path(&self) -> &str;
    fn same_file(&self, o: &Self) -> bool;
    fn needs_read(&self) -> bool;
    fn read(&mut self);
    fn set_cloud(&mut self, cloud: bool);
}

impl Item for Photo {
    const KIND: MediaKind = MediaKind::Photos;
    fn found(path: String, size: u64, mtime: u64, cloud: bool) -> Self {
        let video = VIDEOS.contains(&ext_of(&path).as_str());
        Photo { path, size, mtime, video, cloud, ..Default::default() }
    }
    fn path(&self) -> &str {
        &self.path
    }
    fn same_file(&self, o: &Self) -> bool {
        self.size == o.size && self.mtime == o.mtime
    }
    fn needs_read(&self) -> bool {
        !self.read && !self.cloud && !self.video && !NO_DATE.contains(&ext_of(&self.path).as_str())
    }
    fn read(&mut self) {
        self.read = true;
        if let Some(t) = read_head(Path::new(&self.path)).and_then(|b| exif_taken(&b)) {
            self.taken = t;
        }
    }
    fn set_cloud(&mut self, cloud: bool) {
        self.cloud = cloud;
    }
}

impl Item for Song {
    const KIND: MediaKind = MediaKind::Music;
    fn found(path: String, size: u64, mtime: u64, cloud: bool) -> Self {
        Song { path, size, mtime, cloud, ..Default::default() }
    }
    fn path(&self) -> &str {
        &self.path
    }
    fn same_file(&self, o: &Self) -> bool {
        self.size == o.size && self.mtime == o.mtime
    }
    fn needs_read(&self) -> bool {
        !self.read && !self.cloud
    }
    fn read(&mut self) {
        self.read = true;
        // A broken file must not take the program down with it
        let path = self.path.clone();
        if let Ok(Some(t)) = std::panic::catch_unwind(move || read_tags(Path::new(&path))) {
            *self = Song { path: std::mem::take(&mut self.path), size: self.size, mtime: self.mtime, cloud: self.cloud, read: true, ..t };
        }
    }
    fn set_cloud(&mut self, cloud: bool) {
        self.cloud = cloud;
    }
}

impl Item for Video {
    const KIND: MediaKind = MediaKind::Videos;
    fn found(path: String, size: u64, mtime: u64, cloud: bool) -> Self {
        Video { path, size, mtime, cloud, ..Default::default() }
    }
    fn path(&self) -> &str {
        &self.path
    }
    fn same_file(&self, o: &Self) -> bool {
        self.size == o.size && self.mtime == o.mtime
    }
    fn needs_read(&self) -> bool {
        self.look < VIDEO_LOOK && !self.cloud
    }
    fn read(&mut self) {
        self.look = VIDEO_LOOK;
        let h = videoinfo::head_of(Path::new(&self.path));
        (self.secs, self.codec) = (h.secs, h.codec.to_string());
    }
    fn set_cloud(&mut self, cloud: bool) {
        self.cloud = cloud;
    }
}

fn ext_of(path: &str) -> String {
    let name = path.rsplit(['\\', '/']).next().unwrap_or("");
    match name.rsplit_once('.') {
        Some((stem, ext)) if !stem.is_empty() => ext.to_ascii_lowercase(),
        _ => String::new(),
    }
}

/// Is this a file 갤러리 / 음악 shows?
pub fn belongs(kind: MediaKind, path: &str) -> bool {
    let e = ext_of(path);
    let e = e.as_str();
    match kind {
        MediaKind::Photos => WEB_IMAGES.contains(&e) || OTHER_IMAGES.contains(&e) || VIDEOS.contains(&e),
        MediaKind::Music => SONGS.contains(&e),
        MediaKind::Videos => VIDEOS.contains(&e),
    }
}

/// The type told to the window. Only what `belongs` lets through is ever asked.
pub fn content_type(path: &str) -> &'static str {
    match ext_of(path).as_str() {
        "jpg" | "jpeg" | "jfif" => "image/jpeg",
        "png" => "image/png",
        "gif" => "image/gif",
        "webp" => "image/webp",
        "bmp" => "image/bmp",
        "avif" => "image/avif",
        "mp3" => "audio/mpeg",
        "flac" => "audio/flac",
        "wav" => "audio/wav",
        "m4a" => "audio/mp4",
        "aac" => "audio/aac",
        "ogg" | "opus" => "audio/ogg",
        "mp4" | "m4v" | "mov" => "video/mp4",
        "webm" => "video/webm",
        _ => "application/octet-stream",
    }
}

// ---------------------------------------------------------------- folders

fn plain(path: &str) -> String {
    path.replace('/', "\\").trim_end_matches('\\').to_lowercase()
}

/// Is `path` inside `folder` (or the folder itself)? `..` never counts as inside.
pub fn inside(path: &str, folder: &str) -> bool {
    let (p, f) = (plain(path), plain(folder));
    !f.is_empty() && !p.split('\\').any(|x| x == "..") && (p == f || p.strip_prefix(&f).is_some_and(|rest| rest.starts_with('\\')))
}

/// May the window have this file? Only pictures, videos and songs inside the folders the user picked.
pub fn may_serve(path: &str, photos: &[String], music: &[String], videos: &[String]) -> bool {
    let ok = |kind, folders: &[String]| belongs(kind, path) && folders.iter().any(|f| inside(path, f));
    ok(MediaKind::Photos, photos) || ok(MediaKind::Music, music) || ok(MediaKind::Videos, videos)
}

/// 0.19.0: what 방주 has just found ([중복 찾기]) may be shown too, wherever it is. Filled only from 방주's own answers
/// (they come through its pipe, see commands::bangju_call), never from what the window says.
/// 0.20.0: one list per 방주 screen ([사진 고르기] too), so looking at one does not take away what the other is playing.
#[derive(Default)]
pub struct Found {
    lists: std::collections::HashMap<&'static str, (String, std::collections::HashSet<String>)>,
}
impl Found {
    /// Which list an order's answer fills, if any.
    fn list_of(cmd: &str) -> Option<&'static str> {
        match cmd {
            "dups.result" | "dups.keep" => Some("dups"),
            "photos.result" | "photos.view" | "photos.keep" => Some("photos"),
            _ => None,
        }
    }
    /// `answer` = {scan, groups: [{files: [[number, path, …]]}]}. Another scan starts anew.
    /// 0.24.0: `wallpaper.status` of 바탕화면 변경기 = the pictures that are on the monitors now, only those.
    pub fn learn(&mut self, cmd: &str, answer: &serde_json::Value) {
        if cmd == "wallpaper.status" {
            let shown = answer["monitors"].as_array().into_iter().flatten().filter_map(|m| m["image"].as_str());
            let files = shown.filter(|p| is_media(p)).map(plain).collect();
            self.lists.insert("wallpaper", (String::new(), files));
            return;
        }
        let (Some(list), Some(scan)) = (Self::list_of(cmd), answer["scan"].as_str()) else { return };
        let (now, files) = self.lists.entry(list).or_default();
        if scan != now {
            *now = scan.to_string();
            files.clear();
        }
        let groups = answer["groups"].as_array().into_iter().flatten();
        let paths = groups.flat_map(|g| g["files"].as_array().into_iter().flatten()).filter_map(|f| f[1].as_str());
        files.extend(paths.filter(|p| is_media(p)).map(plain));
    }
    pub fn has(&self, path: &str) -> bool {
        is_media(path) && self.lists.values().any(|(_, files)| files.contains(&plain(path)))
    }
}
/// A picture, video or song on a drive of this PC.
fn is_media(path: &str) -> bool {
    let b = path.as_bytes();
    // Never on Windows: a full path of the Linux try-out (tools/wallpaper-host) starts with "/"
    let full = b.len() > 3 && b[0].is_ascii_alphabetic() && b[1] == b':' || cfg!(not(windows)) && b.first() == Some(&b'/');
    let local = full && !plain(path).split('\\').any(|x| x == "..");
    local && [MediaKind::Photos, MediaKind::Music, MediaKind::Videos].iter().any(|k| belongs(*k, path))
}

/// "D:\" and the like.
pub fn is_drive(folder: &str) -> bool {
    let p = plain(folder);
    p.len() == 2 && p.ends_with(':')
}

/// The folder list after adding one: inside one that is already there → nothing changes, around some that are there → takes their place.
/// `windows` = where Windows is ("C:\Windows").
pub fn add_folder(list: &[String], new: &str, windows: &str) -> Result<Vec<String>, String> {
    let b = new.as_bytes();
    if !(b.len() > 2 && b[0].is_ascii_alphabetic() && b[1] == b':') {
        return Err("드라이브 문자(C:, D:…)로 시작하는 폴더만 넣을 수 있어요. 네트워크 폴더는 윈도우에서 드라이브 문자로 연결한 뒤에 골라 주세요.".into());
    }
    // 0.18.0: the drive Windows is on may be picked too — `walk` leaves Windows and the programs out
    if !plain(windows).is_empty() && inside(new, windows) {
        return Err("윈도우 폴더는 넣을 수 없어요.".into());
    }
    if let Some(f) = list.iter().find(|f| inside(new, f)) {
        return Err(if plain(f) == plain(new) { "이미 넣은 폴더예요.".into() } else { format!("이미 넣은 폴더 안에 있어요: {f}") });
    }
    let mut out: Vec<String> = list.iter().filter(|f| !inside(f, new)).cloned().collect();
    out.push(new.to_string());
    Ok(out)
}

pub fn remove_folder(list: &[String], gone: &str) -> Vec<String> {
    list.iter().filter(|f| plain(f) != plain(gone)).cloned().collect()
}

#[cfg(windows)]
fn attributes(m: &std::fs::Metadata) -> u32 {
    std::os::windows::fs::MetadataExt::file_attributes(m)
}
#[cfg(not(windows))]
fn attributes(_m: &std::fs::Metadata) -> u32 {
    0
}
/// Hidden or system.
fn is_hidden(attr: u32) -> bool {
    attr & 0x6 != 0
}
/// Offline / recall on open / recall on data access: reading it would fetch it from the cloud.
fn is_cloud(attr: u32) -> bool {
    attr & (0x1000 | 0x4_0000 | 0x40_0000) != 0
}
/// How the folders are looked through.
#[derive(Default)]
pub struct Look {
    /// Where Windows is: never looked into.
    windows: String,
    /// Game folders 방주 knows, left out of a whole drive.
    games: HashSet<String>,
    /// Hidden folders, programs and games as well.
    deep: bool,
}
impl Look {
    pub fn new(windows: &str, games: impl IntoIterator<Item = String>, deep: bool) -> Self {
        Look { windows: plain(windows), games: games.into_iter().map(|g| plain(&g)).filter(|g| g.len() > 3).collect(), deep }
    }
    /// 0 = look into it, 1 = never, 2 = left out unless everything is wanted
    fn skip(&self, name: &str, path: &str, depth: usize, whole_drive: bool, attr: u32) -> u8 {
        let low = name.to_lowercase();
        let full = plain(path);
        if name.starts_with('$') || name == "_정리대기" || low == "system volume information" || (!self.windows.is_empty() && full == self.windows) {
            return 1;
        }
        let out = name.starts_with('.')
            || is_hidden(attr)
            || (whole_drive && ((depth == 1 && PROGRAM_FOLDERS.contains(&low.as_str())) || PARTS_FOLDERS.contains(&low.as_str()) || self.games.contains(&full)));
        if out && !self.deep { 2 } else { 0 }
    }
}

pub struct Walked<T> {
    pub items: Vec<T>,
    /// Folders that are not there now (a drive that is unplugged).
    pub missing: Vec<String>,
    pub capped: bool,
    /// Folders left out (hidden, programs, games).
    pub left_out: usize,
    /// `go_on` said no: the list is not complete.
    pub stopped: bool,
}

/// Every file of this kind in the folders. What is already known and unchanged keeps what was read from it.
/// `tell` gets the new part of the list and the folder being looked through every now and then, and says whether to go on.
pub fn walk<T: Item>(folders: &[String], known: &HashMap<String, T>, look: &Look, tell: &mut dyn FnMut(&[T], &str) -> bool) -> Walked<T> {
    let mut out = Walked { items: Vec::new(), missing: Vec::new(), capped: false, left_out: 0, stopped: false };
    let (mut told, mut seen, mut last) = (0, 0u32, std::time::Instant::now());
    'all: for folder in folders {
        if !Path::new(folder).is_dir() {
            out.missing.push(folder.clone());
            continue;
        }
        let whole = is_drive(folder);
        let left = std::cell::Cell::new(0);
        let all = WalkDir::new(folder).follow_links(false).into_iter().filter_entry(|e| {
            if e.depth() == 0 || !e.file_type().is_dir() {
                return true;
            }
            let attr = e.metadata().map(|m| attributes(&m)).unwrap_or(0);
            let why = look.skip(&e.file_name().to_string_lossy(), &e.path().to_string_lossy(), e.depth(), whole, attr);
            left.set(left.get() + (why == 2) as usize);
            why == 0
        });
        for e in all.flatten() {
            seen += 1;
            if seen % 256 == 0 && last.elapsed().as_millis() > 400 {
                last = std::time::Instant::now();
                let at = e.path().parent().map(|p| p.to_string_lossy().to_string()).unwrap_or_default();
                if !tell(&out.items[told..], &at) {
                    out.stopped = true;
                    break 'all;
                }
                told = out.items.len();
            }
            if !e.file_type().is_file() {
                continue;
            }
            let path = e.path().to_string_lossy().to_string();
            if !belongs(T::KIND, &path) {
                continue;
            }
            let Ok(m) = e.metadata() else { continue };
            let attr = attributes(&m);
            if (is_hidden(attr) && !look.deep) || videoinfo::is_source_code(&ext_of(&path), m.len()) {
                continue;
            }
            if out.items.len() >= MAX_FILES {
                out.capped = true;
                break 'all;
            }
            let mtime = m.modified().ok().and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok()).map(|d| d.as_millis() as u64).unwrap_or(0);
            let cloud = is_cloud(attr);
            let mut item = T::found(path, m.len(), mtime, cloud);
            if let Some(k) = known.get(item.path()).filter(|k| k.same_file(&item)) {
                item = k.clone();
                item.set_cloud(cloud); // it may have been downloaded, or put back into the cloud, since
            }
            out.items.push(item);
        }
        out.left_out += left.get();
    }
    out
}

// ---------------------------------------------------------------- when a photo was taken

fn read_head(path: &Path) -> Option<Vec<u8>> {
    use std::io::Read;
    let mut b = Vec::new();
    let most = if matches!(ext_of(&path.to_string_lossy()).as_str(), "jpg" | "jpeg" | "jfif") { HEAD / 2 } else { HEAD };
    std::fs::File::open(path).ok()?.take(most as u64).read_to_end(&mut b).ok()?;
    Some(b)
}

/// The date the camera wrote, from the first part of the file. JPEG, HEIC and WebP carry a small TIFF
/// block after "Exif\0\0"; most RAW files are a TIFF themselves. Every read is checked against the length.
pub fn exif_taken(head: &[u8]) -> Option<String> {
    let is_tiff = |b: &[u8]| b.starts_with(b"II*\0") || b.starts_with(b"MM\0*");
    let start = if is_tiff(head) {
        0
    } else {
        let at = (0..head.len().saturating_sub(10)).find(|&i| head[i] == b'E' && &head[i..i + 6] == b"Exif\0\0" && is_tiff(&head[i + 6..]))?;
        at + 6
    };
    let t = &head[start..];
    let little = t[0] == b'I';
    let u16_at = |i: usize| t.get(i..i + 2).map(|b| if little { u16::from_le_bytes([b[0], b[1]]) } else { u16::from_be_bytes([b[0], b[1]]) } as usize);
    let u32_at = |i: usize| t.get(i..i + 4).map(|b| if little { u32::from_le_bytes([b[0], b[1], b[2], b[3]]) } else { u32::from_be_bytes([b[0], b[1], b[2], b[3]]) } as usize);
    // The value field of a tag in one directory: (where its 4 value bytes are)
    let find = |dir: usize, tag: usize| -> Option<usize> {
        let n = u16_at(dir)?.min(500);
        (0..n).map(|k| dir + 2 + k * 12).find(|&e| u16_at(e) == Some(tag)).map(|e| e + 8)
    };
    let text = |dir: usize, tag: usize| -> Option<String> {
        let at = u32_at(find(dir, tag)?)?;
        exif_date(std::str::from_utf8(t.get(at..at.checked_add(19)?)?).ok()?)
    };
    let first = u32_at(4)?;
    let sub = find(first, 0x8769).and_then(u32_at);
    // DateTimeOriginal → DateTimeDigitized → DateTime
    sub.and_then(|d| text(d, 0x9003).or_else(|| text(d, 0x9004))).or_else(|| text(first, 0x0132))
}

/// "2024:05:03 14:22:10" → "2024-05-03T14:22:10". Empty or made-up dates ("0000:00:00 …") are not dates.
fn exif_date(s: &str) -> Option<String> {
    let b = s.as_bytes();
    let n = |a: usize, z: usize| s.get(a..z)?.parse::<u32>().ok();
    let ok = b.len() == 19
        && b[4] == b[7]
        && (1990..=2100).contains(&n(0, 4)?)
        && (1..=12).contains(&n(5, 7)?)
        && (1..=31).contains(&n(8, 10)?)
        && n(11, 13)? < 24
        && n(14, 16)? < 60
        && n(17, 19)? < 60;
    ok.then(|| format!("{}-{}-{}T{}:{}:{}", &s[0..4], &s[5..7], &s[8..10], &s[11..13], &s[14..16], &s[17..19]))
}

// ---------------------------------------------------------------- songs

fn open_tags(path: &Path, covers: bool) -> Option<lofty::file::TaggedFile> {
    use lofty::config::{ParseOptions, ParsingMode};
    let opts = ParseOptions::new().read_cover_art(covers).parsing_mode(ParsingMode::Relaxed);
    lofty::probe::Probe::open(path).ok()?.options(opts).guess_file_type().ok()?.read().ok()
}

/// What is written in a song file. None = not a file that could be read.
pub fn read_tags(path: &Path) -> Option<Song> {
    use lofty::file::{AudioFile, TaggedFileExt};
    use lofty::tag::{Accessor, ItemKey};
    let f = open_tags(path, false)?;
    let mut s = Song { secs: f.properties().duration().as_secs_f64().round() as u32, ..Default::default() };
    // The main tag first; what it does not have comes from the others (an old ID3v1 next to an APE …)
    for t in f.primary_tag().into_iter().chain(f.tags()) {
        let put = |to: &mut String, v: Option<&str>| {
            if to.is_empty() {
                *to = fix_text(v.unwrap_or(""));
            }
        };
        put(&mut s.title, t.title().as_deref());
        put(&mut s.artist, t.artist().as_deref());
        put(&mut s.album, t.album().as_deref());
        put(&mut s.album_artist, t.get_string(ItemKey::AlbumArtist));
        if s.track == 0 {
            s.track = t.track().unwrap_or(0);
        }
        if s.disc == 0 {
            s.disc = t.disk().unwrap_or(0);
        }
    }
    Some(s)
}

/// The album picture inside a song file: (type, picture).
pub fn cover_in(path: &Path) -> Option<(&'static str, Vec<u8>)> {
    use lofty::file::TaggedFileExt;
    use lofty::picture::{MimeType, PictureType};
    let path = path.to_path_buf();
    std::panic::catch_unwind(move || {
        let f = open_tags(&path, true)?;
        let pics: Vec<_> = f.tags().iter().flat_map(|t| t.pictures()).collect();
        let p = pics.iter().find(|p| p.pic_type() == PictureType::CoverFront).or(pics.first())?;
        let mime = match p.mime_type() {
            Some(MimeType::Png) => "image/png",
            Some(MimeType::Jpeg) => "image/jpeg",
            Some(MimeType::Gif) => "image/gif",
            Some(MimeType::Bmp) => "image/bmp",
            _ if p.data().starts_with(&[0xFF, 0xD8]) => "image/jpeg",
            _ if p.data().starts_with(b"\x89PNG") => "image/png",
            _ => return None,
        };
        Some((mime, p.data().to_vec()))
    })
    .ok()
    .flatten()
}

/// cover.jpg · folder.jpg … in the same folder.
pub fn cover_beside(song: &Path) -> Option<std::path::PathBuf> {
    let dir = song.parent()?;
    COVER_NAMES.iter().flat_map(|n| ["jpg", "jpeg", "png"].map(|e| dir.join(format!("{n}.{e}")))).find(|p| p.is_file())
}

/// Old Korean and Japanese programs wrote their own letters where the tag says "Western European",
/// so they come out as "¾ÆÀÌÀ¯". Turned back only when it reads as Korean or Japanese without a single wrong byte.
pub fn fix_text(s: &str) -> String {
    let s = s.trim_matches(|c: char| c.is_whitespace() || c == '\0');
    let high = s.chars().filter(|c| *c as u32 >= 0x80).count();
    if high < 2 || s.chars().any(|c| c as u32 > 0xFF) {
        return s.to_string();
    }
    let bytes: Vec<u8> = s.chars().map(|c| c as u32 as u8).collect();
    let korean = |t: &str| t.chars().filter(|c| ('가'..='힣').contains(c)).count();
    let kana = |t: &str| t.chars().filter(|c| ('ぁ'..='ヿ').contains(c)).count();
    if let Some(t) = encoding_rs::EUC_KR.decode_without_bom_handling_and_without_replacement(&bytes) {
        // A lone "Ä" before a letter ("Ähnlich") can look like one rare Hangul block: ask for pairs of high bytes
        let pairs = bytes.windows(2).filter(|w| w[0] >= 0xA1 && w[1] >= 0xA1).count();
        if korean(&t) > 0 && pairs > 0 && pairs * 2 >= korean(&t) {
            return t.into_owned();
        }
    }
    if let Some(t) = encoding_rs::SHIFT_JIS.decode_without_bom_handling_and_without_replacement(&bytes) {
        if kana(&t) >= 2 {
            return t.into_owned();
        }
    }
    s.to_string()
}

// ---------------------------------------------------------------- handing a file to the window

/// "bytes=0-" → (first, last) byte to send, at most `most` bytes. None = the header asks for something that is not there.
pub fn range(header: &str, len: u64, most: u64) -> Option<(u64, u64)> {
    let (a, b) = header.trim().strip_prefix("bytes=")?.split(',').next()?.trim().split_once('-')?;
    let (start, end) = match (a.trim(), b.trim()) {
        ("", tail) => (len.checked_sub(tail.parse::<u64>().ok()?.min(len))?, len.checked_sub(1)?),
        (a, "") => (a.parse().ok()?, len.checked_sub(1)?),
        (a, b) => (a.parse().ok()?, b.parse::<u64>().ok()?.min(len.checked_sub(1)?)),
    };
    (start <= end && start < len).then(|| (start, end.min(start.saturating_add(most - 1))))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn list(v: &[&str]) -> Vec<String> {
        v.iter().map(|s| s.to_string()).collect()
    }

    #[test]
    fn only_files_inside_the_picked_folders_are_handed_out() {
        let (ph, mu, vi) = (list(&[r"D:\사진", r"E:\"]), list(&[r"D:\Music [new]"]), list(&[r"D:\드라마"]));
        for ok in [r"D:\사진\a.jpg", r"d:\사진\2024\b.HEIC", r"E:\x.png", r"D:/사진/c.webp", r"D:\Music [new]\앨범\1.flac", r"D:\사진\v.mp4", r"D:\드라마\1화.mkv"] {
            assert!(may_serve(ok, &ph, &mu, &vi), "{ok}");
        }
        for no in [
            r"D:\사진2\a.jpg", r"D:\사진\a.exe", r"D:\사진\노래.mp3", r"D:\Music [new]\a.jpg", r"C:\Users\me\a.jpg", r"D:\사진\..\비밀\a.jpg", r"D:/사진/../비밀/a.jpg",
            r"\\server\사진\a.jpg", "", r"D:\사진", r"D:\드라마\포스터.jpg", r"D:\드라마\1화.smi", r"D:\사진\.jpg", r"D:\사진\settings.json",
        ] {
            assert!(!may_serve(no, &ph, &mu, &vi), "{no}");
        }
        assert!(!may_serve(r"D:\a.jpg", &[], &[], &[]) && !may_serve(r"D:\a.jpg", &list(&[""]), &[], &[]));
    }

    #[test]
    fn what_bangju_found_is_handed_out_too() {
        let mut f = Found::default();
        assert!(!f.has(r"D:\a.jpg"));
        let group = |p: &[&str]| serde_json::json!({"files": p.iter().enumerate().map(|(i, p)| serde_json::json!([i, p, 10])).collect::<Vec<_>>()});
        f.learn("dups.result", &serde_json::json!({"scan": "j1", "groups": [group(&[r"D:\사진\a.jpg", r"E:\b.MKV"]), group(&[r"D:\노래.mp3", r"D:\비밀.txt", r"D:\x\..\y.jpg", r"\\nas\c.jpg", "c.jpg"])]}));
        for ok in [r"D:\사진\a.jpg", "d:/사진/A.JPG", r"E:\b.mkv", r"D:\노래.mp3"] {
            assert!(f.has(ok), "{ok}");
        }
        for no in [r"D:\사진\b.jpg", r"D:\비밀.txt", r"D:\x\..\y.jpg", r"D:\y.jpg", r"\\nas\c.jpg", "c.jpg", ""] {
            assert!(!f.has(no), "{no}");
        }
        // 0.24.0: 바탕화면에 지금 깔린 그림만 (바뀌면 앞의 것은 잊는다). 다른 화면의 목록은 그대로
        f.learn("wallpaper.status", &serde_json::json!({"monitors": [{"image": r"C:\Users\me\AppData\Local\WallpaperChanger\m1.jpg", "photos": [r"D:\원본.jpg"]}, {"image": null}, {}]}));
        assert!(f.has(r"C:\Users\me\AppData\Local\WallpaperChanger\m1.jpg") && !f.has(r"D:\원본.jpg") && f.has(r"E:\b.mkv"));
        f.learn("wallpaper.status", &serde_json::json!({"monitors": [{"image": r"C:\Users\me\AppData\Local\WallpaperChanger\m2.jpg"}, {"image": r"C:\Windows\win.ini"}]}));
        assert!(!f.has(r"C:\Users\me\AppData\Local\WallpaperChanger\m1.jpg") && f.has(r"C:\Users\me\AppData\Local\WallpaperChanger\m2.jpg") && !f.has(r"C:\Windows\win.ini"));
        // 나눠 온 것은 더하고, 다시 찾으면 옛것은 잊는다. 이상한 답에는 그대로
        f.learn("dups.result", &serde_json::json!({"scan": "j1", "groups": [group(&[r"D:\c.jpg"])]}));
        assert!(f.has(r"D:\c.jpg") && f.has(r"D:\사진\a.jpg"));
        f.learn("dups.result", &serde_json::json!({"groups": 3}));
        assert!(f.has(r"D:\c.jpg"));
        f.learn("dups.result", &serde_json::json!({"scan": "j2", "groups": [group(&[r"D:\d.jpg"])]}));
        assert!(f.has(r"D:\d.jpg") && !f.has(r"D:\c.jpg"));
        // 0.20.0: 사진 고르기의 목록은 따로 — 다른 화면에서 보던 것을 지우지 않는다. 다른 주문의 답은 배우지 않는다
        f.learn("photos.view", &serde_json::json!({"scan": "j3", "groups": [group(&[r"D:\p.heic", r"D:\q.exe"])]}));
        assert!(f.has(r"D:\p.heic") && f.has(r"D:\d.jpg") && !f.has(r"D:\q.exe"));
        f.learn("search.find", &serde_json::json!({"scan": "j4", "groups": [group(&[r"D:\r.jpg"])]}));
        assert!(!f.has(r"D:\r.jpg"));
    }

    #[test]
    fn folders_are_added_once() {
        let w = r"C:\Windows";
        let a = add_folder(&[], r"D:\사진", w).unwrap();
        assert!(add_folder(&a, r"d:\사진\", w).unwrap_err().contains("이미 넣은 폴더예요"));
        assert!(add_folder(&a, r"D:\사진\2024", w).unwrap_err().contains("안에 있어요"));
        let b = add_folder(&add_folder(&a, r"D:\사진모음", w).unwrap(), r"D:\", w).unwrap();
        assert_eq!(b, list(&[r"D:\"]), "바깥 폴더를 넣으면 안쪽 것은 합쳐진다");
        assert_eq!(add_folder(&a, r"C:\", w).unwrap(), list(&[r"D:\사진", r"C:\"]), "0.18.0: 윈도우 드라이브도");
        for no in ["C:", r"C:\Windows", r"C:\Windows\Web", r"\\nas\photo", "", "사진"] {
            assert!(add_folder(&[], no, w).is_err(), "{no}");
        }
        assert_eq!(remove_folder(&list(&[r"D:\사진", r"E:\A"]), r"d:\사진\"), list(&[r"E:\A"]));
    }

    #[test]
    fn a_whole_drive_leaves_programs_out() {
        let look = Look::new(r"C:\Windows", [r"D:\게임\모험".to_string(), "D:\\".into()], false);
        let on = |p: &str, whole: bool, attr: u32| look.skip(p.rsplit('\\').next().unwrap(), p, p.matches('\\').count(), whole, attr);
        for (p, why) in [(r"C:\Windows", 1), (r"C:\$Recycle.Bin", 1), (r"C:\System Volume Information", 1), (r"C:\Program Files", 2), (r"C:\ProgramData", 2), (r"D:\SteamLibrary\steamapps", 2), (r"D:\게임\모험", 2), (r"D:\코드\node_modules", 2), (r"D:\게임", 0), (r"D:\사진\Program Files", 0), (r"C:\Users\me", 0)] {
            assert_eq!(on(p, true, 0), why, "{p}");
        }
        assert_eq!(on(r"D:\숨김", true, 0x2), 2);
        // 드라이브가 아니라 폴더를 골랐으면 그 폴더가 게임이어도 보여 준다
        assert_eq!((on(r"D:\게임\모험", false, 0), on(r"C:\Program Files", false, 0)), (0, 0));
        let deep = Look::new(r"C:\Windows", [r"D:\게임\모험".to_string()], true);
        assert_eq!((deep.skip("Windows", r"C:\Windows", 1, true, 0), deep.skip("Program Files", r"C:\Program Files", 1, true, 0), deep.skip("모험", r"D:\게임\모험", 2, true, 0x2)), (1, 0, 0));
        assert!(is_drive(r"D:\") && is_drive("d:/") && !is_drive(r"D:\a") && !is_drive(""));
    }

    #[test]
    fn drawings_are_not_opened_for_a_date() {
        let p = |n: &str| Photo::found(n.into(), 1, 1, false).needs_read();
        assert!(p("a.JPG") && p("a.heic") && !p("a.png") && !p("a.gif") && !p("a.mp4"));
    }

    #[test]
    fn ranges() {
        assert_eq!(range("bytes=0-", 5000, 1000), Some((0, 999)));
        assert_eq!(range("bytes=4500-", 5000, 1000), Some((4500, 4999)));
        assert_eq!(range("bytes=10-19", 5000, 1000), Some((10, 19)));
        assert_eq!(range("bytes=10-99999", 5000, 1000), Some((10, 1009)));
        assert_eq!(range("bytes=-100", 5000, 1000), Some((4900, 4999)));
        for no in ["bytes=5000-", "bytes=20-10", "bytes=a-b", "items=0-1", "bytes=", ""] {
            assert_eq!(range(no, 5000, 1000), None, "{no}");
        }
        assert_eq!(range("bytes=0-", 0, 1000), None);
    }

    /// A small JPEG head with an EXIF block (both byte orders).
    fn jpeg_with(date: &str, big: bool) -> Vec<u8> {
        let u16b = |v: u16| if big { v.to_be_bytes() } else { v.to_le_bytes() };
        let u32b = |v: u32| if big { v.to_be_bytes() } else { v.to_le_bytes() };
        let mut t = if big { b"MM\0*".to_vec() } else { b"II*\0".to_vec() };
        t.extend(u32b(8));
        t.extend(u16b(1)); // IFD0: one tag → EXIF directory at 26
        for x in [u16b(0x8769).to_vec(), u16b(4).to_vec(), u32b(1).to_vec(), u32b(26).to_vec(), u32b(0).to_vec()] {
            t.extend(x);
        }
        t.extend(u16b(1)); // 26: DateTimeOriginal, text at 44
        for x in [u16b(0x9003).to_vec(), u16b(2).to_vec(), u32b(20).to_vec(), u32b(44).to_vec(), u32b(0).to_vec()] {
            t.extend(x);
        }
        t.extend(date.as_bytes());
        t.push(0);
        let mut j = vec![0xFF, 0xD8, 0xFF, 0xE1, 0, 90];
        j.extend(b"Exif\0\0");
        j.extend(t);
        j
    }

    #[test]
    fn photo_dates() {
        for big in [false, true] {
            assert_eq!(exif_taken(&jpeg_with("2024:05:03 14:22:10", big)).as_deref(), Some("2024-05-03T14:22:10"));
            assert_eq!(exif_taken(&jpeg_with("0000:00:00 00:00:00", big)), None);
            assert_eq!(exif_taken(&jpeg_with("                   ", big)), None);
        }
        let good = jpeg_with("2024:05:03 14:22:10", false);
        for cut in 0..good.len() {
            let _ = exif_taken(&good[..cut]); // 잘린 파일에서 죽지 않는다
        }
        for i in 0..good.len() {
            let mut bad = good.clone();
            bad[i] = 0xFF;
            let _ = exif_taken(&bad); // 망가진 파일에서도
        }
        assert_eq!(exif_taken(b"plain text"), None);
        assert_eq!(exif_taken(&[]), None);
    }

    #[test]
    fn old_tags_are_readable() {
        let as_latin = |b: &[u8]| b.iter().map(|c| *c as char).collect::<String>();
        let kr = |s: &str| as_latin(&encoding_rs::EUC_KR.encode(s).0);
        let jp = |s: &str| as_latin(&encoding_rs::SHIFT_JIS.encode(s).0);
        for s in ["밤하늘", "가나 다라 (Live)", "봄날의 노래 feat. ABC", "별"] {
            assert_eq!(fix_text(&kr(s)), s);
        }
        for s in ["さくらのうた", "ナツノヒ (Remix)"] {
            assert_eq!(fix_text(&jp(s)), s);
        }
        for s in ["Café del Mar", "Ähnlich", "Björk", "Señorita Ñandú", "Motörhead", "밤하늘", "さくら", "Plain", "", "Déjà vu", "Les Élèves à l'été"] {
            assert_eq!(fix_text(s), s, "그대로여야 한다");
        }
        assert_eq!(fix_text("  제목\0\0"), "제목");
    }

    #[test]
    fn walks_and_remembers() {
        let root = std::env::temp_dir().join(format!("moa-media-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&root);
        for d in ["안", "_정리대기", ".thumbs", "$x"] {
            std::fs::create_dir_all(root.join(d)).unwrap();
            std::fs::write(root.join(d).join("a.jpg"), jpeg_with("2024:05:03 14:22:10", false)).unwrap();
        }
        std::fs::write(root.join("안/v.mp4"), b"x").unwrap();
        std::fs::write(root.join("안/메모.txt"), b"x").unwrap();
        std::fs::write(root.join("안/노래.mp3"), b"not a song").unwrap();
        let folders = vec![root.to_string_lossy().to_string(), "/없는/폴더".to_string()];
        let mut w = walk::<Photo>(&folders, &HashMap::new(), &Look::default(), &mut |_, _| true);
        w.items.sort_by(|a, b| a.path.cmp(&b.path));
        assert_eq!(w.items.len(), 2, "{:?}", w.items);
        assert_eq!((w.missing.len(), w.capped, w.left_out), (1, false, 1), "숨김 폴더(.thumbs) 하나를 뺐다");
        // 다 보기: 숨김 폴더도. 보관함과 휴지통은 그래도 안 본다
        assert_eq!(walk::<Photo>(&folders, &HashMap::new(), &Look::new("", [], true), &mut |_, _| true).items.len(), 3);
        assert!(w.items[1].video && !w.items[1].needs_read());
        assert!(w.items[0].needs_read());
        w.items[0].read();
        assert_eq!(w.items[0].taken, "2024-05-03T14:22:10");
        let known: HashMap<_, _> = w.items.iter().map(|p| (p.path.clone(), p.clone())).collect();
        assert!(walk::<Photo>(&folders, &known, &Look::default(), &mut |_, _| true).items.iter().all(|p| !p.needs_read()), "바뀌지 않은 파일은 다시 읽지 않는다");
        std::fs::write(root.join("안/a.jpg"), b"changed").unwrap();
        assert!(walk::<Photo>(&folders, &known, &Look::default(), &mut |_, _| true).items.iter().any(|p| p.needs_read() && p.taken.is_empty()), "바뀐 파일은 다시 읽는다");
        // 노래가 아닌 mp3 도 목록에는 있고, 읽어도 죽지 않는다
        let mut s = walk::<Song>(&folders, &HashMap::new(), &Look::default(), &mut |_, _| true).items;
        assert_eq!(s.len(), 1);
        s[0].read();
        assert!(s[0].read && s[0].title.is_empty() && s[0].size == 10 && s[0].path.ends_with("mp3"));
        let _ = std::fs::remove_dir_all(&root);
    }

    /// Real files made by ffmpeg (skipped where it is not installed).
    #[test]
    fn reads_real_songs() {
        let dir = std::env::temp_dir().join(format!("moa-songs-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let run = |args: &[&str]| std::process::Command::new("ffmpeg").args(["-v", "error", "-y"]).args(args).current_dir(&dir).status().is_ok_and(|s| s.success());
        if !run(&["-f", "lavfi", "-i", "color=c=red:s=64x64", "-frames:v", "1", "cover.png"]) {
            eprintln!("ffmpeg 없음 - 건너뜀");
            return;
        }
        for ext in ["mp3", "m4a", "flac", "ogg", "opus", "wav"] {
            let out = format!("a.{ext}");
            let meta = ["-metadata", "title=밤하늘", "-metadata", "artist=지어낸 가수", "-metadata", "album=첫 앨범", "-metadata", "track=3/10"];
            let tone = ["-f", "lavfi", "-i", "sine=frequency=440:duration=3"];
            let with_pic = matches!(ext, "mp3" | "m4a" | "flac");
            let mut a: Vec<&str> = tone.to_vec();
            if with_pic {
                a.extend(["-i", "cover.png", "-map", "0:a", "-map", "1:v", "-c:v", "copy", "-disposition:v", "attached_pic"]);
            }
            a.extend(meta);
            a.push(&out);
            if !run(&a) {
                eprintln!("{ext} 만들지 못함 - 건너뜀");
                continue;
            }
            let p = dir.join(&out);
            let s = read_tags(&p).unwrap_or_else(|| panic!("{ext}"));
            assert_eq!((s.title.as_str(), s.artist.as_str(), s.album.as_str()), ("밤하늘", "지어낸 가수", "첫 앨범"), "{ext}");
            assert!((3..=4).contains(&s.secs), "{ext} {}", s.secs);
            assert!(s.track == 3 || ext == "wav", "{ext} {}", s.track);
            assert_eq!(cover_in(&p).map(|c| c.0), with_pic.then_some("image/png"), "{ext}");
            assert!(cover_beside(&p).unwrap().ends_with("cover.png"));
        }
        let _ = std::fs::remove_dir_all(&dir);
    }
}
