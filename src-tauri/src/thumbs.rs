//! 0.18.2 썸네일 창고: makes the small pictures and keeps them, so a card that comes back on the screen has its picture at once.
//!
//! - Kept in memory (`MEMORY` bytes) and as small files in %LOCALAPPDATA%\com.moa.launcher\thumbs (`DISK` bytes, the oldest go first).
//!   The key holds the path, the time of the file and the size, so a changed file gets a new picture.
//! - What the person looks at now comes first: cards that appear together are one wave, the newest wave goes first,
//!   and within a wave it is top to bottom. Cards that were scrolled past are made later, when nothing else waits.
//! - `ahead`: the rest of the open folder, made only while nobody waits (at most `AHEAD` at a time).
//!
//! How a picture is made is given from outside (media.rs), so this file can be tested without Windows.

use std::collections::{HashMap, VecDeque};
use std::path::PathBuf;
use std::sync::{Arc, Condvar, Mutex, MutexGuard};
use std::time::{Duration, Instant, SystemTime};

const WORKERS: usize = 4;
const AHEAD: usize = 2;
/// Cards that ask within this time belong together.
const WAVE: Duration = Duration::from_millis(250);
const MEMORY: usize = 48 * 1024 * 1024;
const DISK: u64 = 500 * 1024 * 1024;
/// Larger ones (the big preview of a HEIC photo) are not kept.
const KEEP_PX: i32 = 800;
const KEEP_BYTES: usize = 1024 * 1024;
/// Looking for old files waits a little, so it does not get in the way of the first screen.
const TIDY_AFTER: Duration = Duration::from_secs(30);

#[derive(Clone, Debug)]
pub struct Picture {
    pub mime: &'static str,
    pub body: Arc<Vec<u8>>,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Ask {
    pub path: String,
    /// The time of the file, as the list knows it.
    pub stamp: u64,
    pub size: i32,
    /// The album picture of a song.
    pub cover: bool,
}
impl Ask {
    /// The same in every run (FNV-1a, 128 bits).
    fn key(&self) -> u128 {
        let text = format!("{}|{}|{}|{}", self.path.to_lowercase(), self.stamp, self.size, self.cover);
        text.bytes().fold(0x6c62272e07bb014262b821756295c58d, |h: u128, b| (h ^ b as u128).wrapping_mul(0x0000000001000000000000000000013B))
    }
    /// A cover may come from a picture next to the song, which can change without the song → not on the disk.
    fn on_disk(&self) -> bool {
        !self.cover && self.size <= KEEP_PX
    }
}

type Done = Box<dyn FnOnce(Option<Picture>) + Send>;
type Make = Box<dyn Fn(&Ask) -> Option<(&'static str, Vec<u8>)> + Send + Sync>;

struct Wait {
    ask: Ask,
    wave: u64,
    done: Done,
}
#[derive(Default)]
struct Line {
    /// In the order they came, so the waves only go up.
    waiting: Vec<Wait>,
    wave: u64,
    wave_from: Option<Instant>,
    ahead: VecDeque<Ask>,
    ahead_busy: usize,
    /// Being made for somebody who waits.
    busy: usize,
}
enum Job {
    Now(Wait),
    Ahead(Ask),
}
impl Line {
    fn push(&mut self, now: Instant, ask: Ask, done: Done) {
        if self.wave_from.is_none_or(|t| now.duration_since(t) > WAVE) {
            self.wave += 1;
            self.wave_from = Some(now);
        }
        self.waiting.push(Wait { ask, wave: self.wave, done });
    }
    fn next(&mut self) -> Option<Job> {
        if let Some(last) = self.waiting.last().map(|w| w.wave) {
            let first = self.waiting.partition_point(|w| w.wave < last);
            self.busy += 1;
            return Some(Job::Now(self.waiting.remove(first)));
        }
        if self.ahead_busy >= AHEAD {
            return None;
        }
        let ask = self.ahead.pop_front()?;
        self.ahead_busy += 1;
        Some(Job::Ahead(ask))
    }
}

#[derive(Default)]
struct Kept {
    /// None = Windows has no picture for this file.
    all: HashMap<u128, (Option<Picture>, u64)>,
    bytes: usize,
    tick: u64,
}
impl Kept {
    fn get(&mut self, key: u128) -> Option<Option<Picture>> {
        self.tick += 1;
        let x = self.all.get_mut(&key)?;
        x.1 = self.tick;
        Some(x.0.clone())
    }
    fn put(&mut self, key: u128, p: Option<Picture>, max: usize) {
        let len = |p: &Option<Picture>| p.as_ref().map_or(0, |p| p.body.len()) + 64;
        self.tick += 1;
        self.bytes += len(&p);
        if let Some(old) = self.all.insert(key, (p, self.tick)) {
            self.bytes -= len(&old.0);
        }
        if self.bytes <= max {
            return;
        }
        let mut order: Vec<(u64, u128)> = self.all.iter().map(|(k, v)| (v.1, *k)).collect();
        order.sort_unstable();
        for (_, k) in order {
            if self.bytes <= max / 5 * 4 {
                break;
            }
            if let Some(old) = self.all.remove(&k) {
                self.bytes -= len(&old.0);
            }
        }
    }
}

/// Which files to let go: the oldest, until four fifths of `max` are left. (age order, size)
fn too_much(files: &mut Vec<(SystemTime, u64, PathBuf)>, max: u64) -> Vec<PathBuf> {
    let mut sum: u64 = files.iter().map(|f| f.1).sum();
    if sum <= max {
        return vec![];
    }
    files.sort();
    let mut out = vec![];
    for (_, len, p) in files.drain(..) {
        if sum <= max / 5 * 4 {
            break;
        }
        sum -= len;
        out.push(p);
    }
    out
}

fn lock<T>(m: &Mutex<T>) -> MutexGuard<'_, T> {
    m.lock().unwrap_or_else(|p| p.into_inner())
}

pub struct Thumbs {
    dir: PathBuf,
    make: Make,
    line: Mutex<Line>,
    bell: Condvar,
    kept: Mutex<Kept>,
}
impl Thumbs {
    /// `setup` runs once in every worker (COM on Windows).
    pub fn open(dir: PathBuf, setup: fn(), make: Make) -> Arc<Thumbs> {
        let _ = std::fs::create_dir_all(&dir);
        let t = Arc::new(Thumbs { dir, make, line: Mutex::default(), bell: Condvar::new(), kept: Mutex::default() });
        for _ in 0..WORKERS {
            let t = t.clone();
            std::thread::spawn(move || {
                setup();
                t.work();
            });
        }
        let dir = t.dir.clone();
        std::thread::spawn(move || {
            std::thread::sleep(TIDY_AFTER);
            tidy(&dir, DISK);
        });
        t
    }

    fn file(&self, ask: &Ask) -> PathBuf {
        self.dir.join(format!("{:032x}", ask.key()))
    }

    /// What is there already. Some(None) = it is known that there is no picture. May read one small file.
    pub fn have(&self, ask: &Ask) -> Option<Option<Picture>> {
        let key = ask.key();
        if let Some(p) = lock(&self.kept).get(key) {
            return Some(p);
        }
        if !ask.on_disk() {
            return None;
        }
        let body = std::fs::read(self.file(ask)).ok()?;
        let mime = if body.starts_with(&[0xFF, 0xD8]) && body.ends_with(&[0xFF, 0xD9]) {
            "image/jpeg"
        } else if body.starts_with(b"\x89PNG") && body.len() > 12 && body[body.len() - 8..].starts_with(b"IEND") {
            "image/png"
        } else {
            return None; // half written
        };
        let p = Some(Picture { mime, body: Arc::new(body) });
        lock(&self.kept).put(key, p.clone(), MEMORY);
        Some(p)
    }

    /// Make it (soon). `done` is called from a worker.
    pub fn ask(&self, ask: Ask, done: Done) {
        lock(&self.line).push(Instant::now(), ask, done);
        self.bell.notify_one();
    }

    /// Somebody waits for a picture. Reading the lists (media.rs) lets these go first: a hard disk does one thing at a time.
    pub fn busy(&self) -> bool {
        let line = lock(&self.line);
        line.busy > 0 || !line.waiting.is_empty() || !line.ahead.is_empty() || line.ahead_busy > 0
    }

    /// The rest of the open folder. Takes the place of what was asked before; empty = stop.
    pub fn ahead(&self, asks: Vec<Ask>) {
        lock(&self.line).ahead = asks.into();
        self.bell.notify_all();
    }

    fn work(&self) {
        loop {
            let job = {
                let mut line = lock(&self.line);
                loop {
                    match line.next() {
                        Some(job) => break job,
                        None => line = self.bell.wait(line).unwrap_or_else(|p| p.into_inner()),
                    }
                }
            };
            match job {
                // It may have been made while this one was waiting
                Job::Now(w) => {
                    let p = self.have(&w.ask).unwrap_or_else(|| self.fresh(&w.ask));
                    (w.done)(p);
                    lock(&self.line).busy -= 1;
                }
                Job::Ahead(ask) => {
                    if !self.file(&ask).exists() && lock(&self.kept).get(ask.key()).is_none() {
                        self.fresh(&ask);
                    }
                    lock(&self.line).ahead_busy -= 1;
                    self.bell.notify_one();
                }
            }
        }
    }

    fn fresh(&self, ask: &Ask) -> Option<Picture> {
        // A broken file must not take the worker with it
        let made = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| (self.make)(ask))).ok().flatten();
        let p = made.map(|(mime, body)| Picture { mime, body: Arc::new(body) });
        match &p {
            Some(x) if ask.size > KEEP_PX || x.body.len() > KEEP_BYTES => return p,
            Some(x) if ask.on_disk() => {
                let to = self.file(ask);
                let half = to.with_extension(format!("{:?}", std::thread::current().id()).replace(['(', ')'], ""));
                if std::fs::write(&half, &x.body[..]).and_then(|_| std::fs::rename(&half, &to)).is_err() {
                    let _ = std::fs::remove_file(&half);
                }
            }
            // No picture: remember it only when the file is really there (not on an unplugged drive)
            None if std::fs::metadata(&ask.path).is_err() => return None,
            _ => {}
        }
        lock(&self.kept).put(ask.key(), p.clone(), MEMORY);
        p
    }
}

fn tidy(dir: &std::path::Path, max: u64) {
    let mut files: Vec<_> = std::fs::read_dir(dir).into_iter().flatten().flatten().filter_map(|e| e.metadata().ok().filter(|m| m.is_file()).map(|m| (m.modified().unwrap_or(SystemTime::UNIX_EPOCH), m.len(), e.path()))).collect();
    for p in too_much(&mut files, max) {
        let _ = std::fs::remove_file(p);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicUsize, Ordering};
    use std::sync::mpsc;

    fn ask(name: &str) -> Ask {
        Ask { path: format!(r"D:\지어낸 폴더\{name}"), stamp: 7, size: 400, cover: false }
    }
    fn dir(name: &str) -> PathBuf {
        let d = std::env::temp_dir().join(format!("moa-thumbs-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        d
    }
    fn name_of(job: Option<Job>) -> String {
        match job {
            Some(Job::Now(w)) => w.ask.path,
            Some(Job::Ahead(a)) => format!("미리 {}", a.path),
            None => "없음".into(),
        }
        .replace(r"D:\지어낸 폴더\", "")
    }

    #[test]
    fn what_is_on_the_screen_now_comes_first() {
        let (mut line, t) = (Line::default(), Instant::now());
        for n in ["가1", "가2", "가3"] {
            line.push(t, ask(n), Box::new(|_| {}));
        }
        line.ahead = [ask("나중1"), ask("나중2"), ask("나중3")].into();
        assert_eq!(name_of(line.next()), "가1");
        // The person scrolled on: the new cards first, from the top
        for n in ["다1", "다2"] {
            line.push(t + Duration::from_millis(600), ask(n), Box::new(|_| {}));
        }
        let got: Vec<String> = (0..7).map(|_| name_of(line.next())).collect();
        assert_eq!(got, ["다1", "다2", "가2", "가3", "미리 나중1", "미리 나중2", "없음"]);
        line.ahead_busy = 1;
        assert_eq!(name_of(line.next()), "미리 나중3");
    }

    #[test]
    fn made_once_then_kept() {
        static MADE: AtomicUsize = AtomicUsize::new(0);
        let d = dir("once");
        let make = || -> Make {
            Box::new(|a| {
                MADE.fetch_add(1, Ordering::SeqCst);
                (!a.path.contains("없는")).then(|| ("image/jpeg", vec![0xFF, 0xD8, 1, 2, 0xFF, 0xD9]))
            })
        };
        let t = Thumbs::open(d.clone(), || {}, make());
        let get = |t: &Thumbs, a: Ask| {
            let (tx, rx) = mpsc::channel();
            t.ask(a, Box::new(move |p| tx.send(p).unwrap()));
            rx.recv_timeout(Duration::from_secs(5)).unwrap()
        };
        assert!(t.have(&ask("가.mp4")).is_none());
        assert_eq!(get(&t, ask("가.mp4")).unwrap().body.len(), 6);
        assert_eq!(get(&t, ask("가.mp4")).unwrap().mime, "image/jpeg");
        assert_eq!(MADE.load(Ordering::SeqCst), 1);
        assert!(get(&t, ask("없는.mp4")).is_none());
        assert!(t.have(&ask("없는.mp4")).is_none(), "the file is not there: ask again next time");
        // The next run of Moa finds it on the disk, a changed file does not
        let made = MADE.load(Ordering::SeqCst);
        let again = Thumbs::open(d.clone(), || {}, make());
        assert!(again.have(&ask("가.mp4")).unwrap().is_some());
        assert!(again.have(&Ask { stamp: 8, ..ask("가.mp4") }).is_none());
        assert!(again.have(&Ask { size: 220, ..ask("가.mp4") }).is_none());
        // The rest of the folder, without anybody asking for it
        again.ahead(vec![ask("가.mp4"), ask("나.mp4"), ask("다.mp4")]);
        for _ in 0..200 {
            if again.file(&ask("나.mp4")).exists() && again.file(&ask("다.mp4")).exists() {
                break;
            }
            std::thread::sleep(Duration::from_millis(10));
        }
        assert!(again.file(&ask("다.mp4")).exists());
        std::thread::sleep(Duration::from_millis(50));
        assert!(!again.busy() && !t.busy());
        assert_eq!(MADE.load(Ordering::SeqCst), made + 2);
        // A half written file is made again
        std::fs::write(again.file(&ask("라.mp4")), [0xFF, 0xD8, 1]).unwrap();
        assert!(again.have(&ask("라.mp4")).is_none());
        let _ = std::fs::remove_dir_all(d);
    }

    #[test]
    fn a_broken_file_does_not_stop_the_others() {
        let t = Thumbs::open(dir("broken"), || {}, Box::new(|a| if a.path.contains("깨진") { panic!("test") } else { Some(("image/png", vec![1])) }));
        let (tx, rx) = mpsc::channel();
        for n in 0..12 {
            let tx = tx.clone();
            t.ask(ask(&format!("깨진{n}")), Box::new(move |p| tx.send(p.is_some()).unwrap()));
        }
        t.ask(ask("멀쩡한"), Box::new(move |p| tx.send(p.is_some()).unwrap()));
        let got: Vec<bool> = (0..13).map(|_| rx.recv_timeout(Duration::from_secs(5)).unwrap()).collect();
        assert_eq!(got.iter().filter(|x| **x).count(), 1);
    }

    #[test]
    fn memory_and_disk_stay_small() {
        let pic = |n: usize| Some(Picture { mime: "image/jpeg", body: Arc::new(vec![0; n]) });
        let mut k = Kept::default();
        for i in 0..10u128 {
            k.put(i, pic(1000), 100_000);
        }
        k.get(0); // looked at just now
        k.put(10, pic(1000), 9_000);
        assert!(k.bytes <= 9_000 && k.all.contains_key(&0) && k.all.contains_key(&10) && !k.all.contains_key(&1));
        assert_eq!(k.bytes, k.all.len() * 1064);
        k.put(0, pic(500), 9_000);
        assert_eq!(k.bytes, k.all.len() * 1064 - 500);

        let at = |s: u64| SystemTime::UNIX_EPOCH + Duration::from_secs(s);
        let mut files = vec![(at(3), 40, "c".into()), (at(1), 40, "a".into()), (at(2), 40, "b".into())];
        assert_eq!(too_much(&mut files.clone(), 120), Vec::<PathBuf>::new());
        assert_eq!(too_much(&mut files, 100), [PathBuf::from("a")]);
    }
}
