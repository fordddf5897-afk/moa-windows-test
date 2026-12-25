//! 영상 화면을 브라우저에서 진짜 영상으로 보기 위한 작은 서버 (만들 때만 쓴다, 이 PC 안에서만 열린다).
//! 본체의 video.rs 가 하는 일을 같은 계산(videoinfo.rs · soundmatch.rs)으로 흉내 낸다.
//!   cargo run --release --example video_server -- <영상 폴더>      →  http://localhost:1420/?vs
use logic_tests::{soundmatch as ear, util::percent_decode, videoinfo as info};
use serde_json::{json, Value};
use std::collections::HashMap;
use std::io::{BufRead, BufReader, Read, Seek, SeekFrom, Write};
use std::net::{TcpListener, TcpStream};
use std::path::Path;
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};

type Streams = Arc<Mutex<HashMap<u32, Arc<Mutex<Child>>>>>;

fn ff(args: &[&str]) -> (Vec<u8>, String) {
    let o = Command::new("ffmpeg").args(["-hide_banner", "-nostdin"]).args(args).output().unwrap();
    (o.stdout, String::from_utf8_lossy(&o.stderr).into_owned())
}
fn probe(p: &str) -> info::VideoInfo {
    info::parse_info(&ff(&["-i", p]).1)
}
fn print(p: &str, from: f64, secs: f64) -> Vec<u32> {
    let (a, b) = (from.to_string(), secs.to_string());
    let (pcm, _) = ff(&["-v", "error", "-ss", &a, "-t", &b, "-i", p, "-map", "0:a:0", "-ac", "1", "-ar", "8000", "-f", "s16le", "pipe:1"]);
    ear::print_of(&pcm.chunks_exact(2).map(|b| i16::from_le_bytes([b[0], b[1]])).collect::<Vec<_>>())
}
fn reply(s: &mut TcpStream, code: &str, kind: &str, extra: &str, body: &[u8]) {
    let _ = write!(s, "HTTP/1.1 {code}\r\nContent-Type: {kind}\r\nContent-Length: {}\r\nAccess-Control-Allow-Origin: *\r\nConnection: close\r\n{extra}\r\n", body.len());
    let _ = s.write_all(body);
}

fn answer(mut s: TcpStream, dir: &str, streams: Streams) {
    let mut r = BufReader::new(s.try_clone().unwrap());
    let (mut line, mut range) = (String::new(), None);
    if r.read_line(&mut line).is_err() {
        return;
    }
    loop {
        let mut h = String::new();
        if r.read_line(&mut h).unwrap_or(0) < 3 {
            break;
        }
        if let Some(v) = h.to_lowercase().strip_prefix("range: bytes=") {
            range = v.trim().split('-').next().and_then(|x| x.parse::<u64>().ok());
        }
    }
    let url = line.split(' ').nth(1).unwrap_or("/");
    let (what, query) = url[1..].split_once('?').unwrap_or((&url[1..], ""));
    let q: HashMap<String, String> = query.split('&').filter_map(|kv| kv.split_once('=')).map(|(k, v)| (k.into(), percent_decode(&v.replace('+', " ")).unwrap_or_default())).collect();
    let get = |k: &str| q.get(k).cloned().unwrap_or_default();
    let num = |k: &str| get(k).parse::<f64>().unwrap_or(0.0);
    let p = get("p");
    let out: Result<Value, String> = match what {
        "list" => Ok(walkdir::WalkDir::new(dir)
            .into_iter()
            .flatten()
            .filter(|e| ["mp4", "mkv", "webm", "avi", "mov"].iter().any(|x| e.path().extension().is_some_and(|y| y == *x)))
            .map(|e| {
                let m = e.metadata().unwrap();
                json!({ "path": e.path(), "size": m.len(), "mtime": m.modified().unwrap().duration_since(std::time::UNIX_EPOCH).unwrap().as_millis() as u64, "secs": info::head_of(e.path()).secs, "codec": info::head_of(e.path()).codec, "cloud": false })
            })
            .collect()),
        "file" => {
            let Ok(mut f) = std::fs::File::open(&p) else { return reply(&mut s, "404 Not Found", "text/plain", "", b"") };
            let len = f.metadata().unwrap().len();
            let a = range.unwrap_or(0).min(len.saturating_sub(1));
            let mut b = Vec::new();
            f.seek(SeekFrom::Start(a)).unwrap();
            f.take(1 << 20).read_to_end(&mut b).unwrap();
            let kind = if p.ends_with("mkv") { "application/octet-stream" } else { "video/mp4" };
            return reply(&mut s, "206 Partial Content", kind, &format!("Accept-Ranges: bytes\r\nContent-Range: bytes {a}-{}/{len}\r\n", a + b.len() as u64 - 1), &b);
        }
        "thumb" => {
            let (jpg, _) = ff(&["-v", "error", "-ss", "20", "-i", &p, "-frames:v", "1", "-vf", "scale=400:-2", "-f", "mjpeg", "pipe:1"]);
            return reply(&mut s, "200 OK", "image/jpeg", "", &jpg);
        }
        "info" => Ok(json!(probe(&p))),
        "open" => {
            let v = probe(&p);
            let args = info::piece_args(&info::Pieces { path: &p, from: num("from"), audio: get("audio").parse().ok(), encoder: (get("remake") == "true").then_some(3), picture: v.picture.as_ref(), zscale: true });
            let c = Command::new("ffmpeg").args(&args).stdin(Stdio::null()).stdout(Stdio::piped()).spawn().unwrap();
            let mut all = streams.lock().unwrap();
            for (_, old) in all.drain() {
                let _ = old.lock().unwrap().kill();
            }
            static N: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(1);
            let id = N.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
            all.insert(id, Arc::new(Mutex::new(c)));
            Ok(json!({ "id": id, "encoder": if get("remake") == "true" { "libx264" } else { "" } }))
        }
        "read" => {
            let c = streams.lock().unwrap().get(&(num("id") as u32)).cloned();
            let mut b = vec![0; 1 << 20];
            let mut n = 0;
            if let Some(c) = c {
                let mut c = c.lock().unwrap();
                while n < 96 * 1024 {
                    match c.stdout.as_mut().unwrap().read(&mut b[n..]) {
                        Ok(0) | Err(_) => break,
                        Ok(k) => n += k,
                    }
                }
            }
            return reply(&mut s, "200 OK", "application/octet-stream", "", &b[..n]);
        }
        "close" => {
            if let Some(c) = streams.lock().unwrap().remove(&(num("id") as u32)) {
                std::thread::spawn(move || {
                    let mut c = c.lock().unwrap();
                    let _ = c.kill();
                    let _ = c.wait();
                });
            }
            Ok(Value::Null)
        }
        "subs" => Ok(json!(std::fs::read_dir(Path::new(&p).parent().unwrap()).unwrap().flatten().map(|e| e.path().to_string_lossy().to_string()).filter(|x| info::is_subtitle(x)).collect::<Vec<_>>())),
        "text" => match get("track").parse::<usize>() {
            Ok(n) => {
                let ass = probe(&p).subs[n].codec == "ass";
                let map = format!("0:s:{n}");
                let a: &[&str] = if ass { &["-c:s", "copy", "-f", "ass"] } else { &["-c:s", "subrip", "-f", "srt"] };
                Ok(json!(String::from_utf8_lossy(&ff(&[&["-v", "error", "-i", &p, "-map", &map], a, &["pipe:1"]].concat()).0)))
            }
            Err(_) => std::fs::read(&p).map(|b| json!(info::subtitle_text(&b))).map_err(|e| e.to_string()),
        },
        "songs" => {
            let mut out = json!({});
            let secs = probe(&p).secs;
            let (h, t) = (secs * 0.5, (secs - 420.0).max(secs * 0.5));
            for o in get("o").split('|').take(1) {
                let os = probe(o).secs;
                let ot = (os - 420.0).max(os * 0.5);
                let f = |a: (f64, f64), b: (f64, f64)| ear::longest_same(&print(&p, a.0, a.1), &print(o, b.0, b.1), 20.0, 240.0).map(|x| ([a.0 + x.a, a.0 + x.a + x.secs], [b.0 + x.b, b.0 + x.b + x.secs]));
                let (op, ed) = (f((0.0, h.min(600.0)), (0.0, (os * 0.5).min(600.0))), f((t, secs - t), (ot, os - ot)));
                out[&p] = json!({ "op": op.map(|x| x.0), "ed": ed.map(|x| x.0) });
                out[o] = json!({ "op": op.map(|x| x.1), "ed": ed.map(|x| x.1) });
            }
            Ok(out)
        }
        "clip" => Ok(json!(ear::find_clip(&print(&p, 0.0, probe(&p).secs), &print(&get("o"), num("from"), num("to") - num("from"))).map(|a| [a, a + num("to") - num("from")]))),
        _ => Err("?".into()),
    };
    match out {
        Ok(v) => reply(&mut s, "200 OK", "application/json", "", v.to_string().as_bytes()),
        Err(e) => reply(&mut s, "500 Error", "application/json", "", json!(e).to_string().as_bytes()),
    }
}

fn main() {
    let dir = std::env::args().nth(1).expect("영상 폴더");
    let streams = Streams::default();
    for s in TcpListener::bind("127.0.0.1:1421").unwrap().incoming().flatten() {
        let (d, st) = (dir.clone(), streams.clone());
        std::thread::spawn(move || answer(s, &d, st));
    }
}
