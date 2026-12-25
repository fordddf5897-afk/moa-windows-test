//! 0.18.0 영상: what can be told and decided without Tauri or Windows (tested in tools/logic-tests).
//!
//! - how long a video is and its codec, from its own header (mp4 · mkv · avi) — for the list, no ffmpeg needed
//! - what is inside a video, from what `ffmpeg -i` prints (tracks, subtitles, chapters)
//! - the ffmpeg arguments that turn a video into pieces the window can play, from any point
//! - subtitle files: which belong to a video, and their text (old Korean files are CP949)

use serde::Serialize;
use std::io::{Read, Seek, SeekFrom};
use std::path::Path;

// ---------------------------------------------------------------- length, from the header

fn be(b: &[u8]) -> u64 {
    b.iter().fold(0, |a, &x| a << 8 | x as u64)
}
fn read_at<R: Read + Seek>(f: &mut R, at: u64, n: usize) -> Option<Vec<u8>> {
    let mut b = vec![0; n];
    f.seek(SeekFrom::Start(at)).ok()?;
    f.read_exact(&mut b).ok()?;
    Some(b)
}

/// What the list shows of a video: whole seconds (0 = not known) and the codec of the picture as ffmpeg calls it
/// ("h264", "hevc" …, "" = not known).
#[derive(Debug, Default, PartialEq)]
pub struct Head {
    pub secs: u32,
    pub codec: &'static str,
}
#[derive(Default)]
struct Found {
    secs: Option<f64>,
    codec: Option<&'static str>,
}

pub fn head_of(path: &Path) -> Head {
    let mut out = Found::default();
    let go = |out: &mut Found| -> Option<()> {
        let mut f = std::io::BufReader::new(std::fs::File::open(path).ok()?);
        let len = f.get_ref().metadata().ok()?.len();
        let head = read_at(&mut f, 0, 12)?;
        match (&head[..4], &head[4..8], &head[8..12]) {
            ([0x1A, 0x45, 0xDF, 0xA3], ..) => mkv_head(&mut f, len, out),
            (b"RIFF", _, b"AVI ") => avi_head(&mut f, out),
            (_, b"ftyp" | b"moov" | b"free" | b"wide" | b"mdat" | b"skip", _) => mp4_head(&mut f, len, out),
            _ => None,
        }
    };
    go(&mut out);
    let secs = out.secs.filter(|s| s.is_finite() && *s > 0.0 && *s < 1_000_000.0).map(|s| s.round().max(1.0) as u32).unwrap_or(0);
    Head { secs, codec: out.codec.unwrap_or("") }
}

/// The four letters mp4 and avi write for a codec.
fn codec_of(four: &[u8]) -> &'static str {
    match four.to_ascii_lowercase().as_slice() {
        b"avc1" | b"avc3" | b"h264" | b"x264" | b"dva1" | b"dvav" => "h264",
        b"hvc1" | b"hev1" | b"hevc" | b"h265" | b"x265" | b"dvh1" | b"dvhe" => "hevc",
        b"av01" => "av1",
        b"vp09" | b"vp90" => "vp9",
        b"vp08" | b"vp80" => "vp8",
        b"mp4v" | b"xvid" | b"divx" | b"dx50" | b"fmp4" | b"mp4s" => "mpeg4",
        b"div3" | b"mp43" | b"div4" => "msmpeg4v3",
        b"wmv3" => "wmv3",
        b"wvc1" => "vc1",
        b"mjpg" | b"jpeg" | b"mjpa" => "mjpeg",
        b"mpg2" | b"mpeg" => "mpeg2video",
        b"s263" | b"h263" => "h263",
        b"apcn" | b"apch" | b"apcs" | b"apco" | b"ap4h" => "prores",
        _ => "",
    }
}

/// The boxes side by side in `at..end`: name, where the content starts, where the box ends. Stops after one called `until`.
fn boxes<R: Read + Seek>(f: &mut R, mut at: u64, end: u64, until: &[u8; 4]) -> Vec<([u8; 4], u64, u64)> {
    let mut out = Vec::new();
    while at + 8 <= end && out.len() < 4096 {
        let Some(h) = read_at(f, at, 8) else { break };
        let (mut size, mut head) = (be(&h[..4]), 8);
        if size == 1 {
            let Some(b) = read_at(f, at + 8, 8) else { break };
            (size, head) = (be(&b), 16);
        } else if size == 0 {
            size = end - at;
        }
        let Some(next) = at.checked_add(size).filter(|_| size >= head) else { break };
        let name = [h[4], h[5], h[6], h[7]];
        out.push((name, at + head, next.min(end)));
        if &name == until {
            break;
        }
        at = next;
    }
    out
}
fn mp4_head<R: Read + Seek>(f: &mut R, len: u64, out: &mut Found) -> Option<()> {
    let find = |f: &mut R, at: (u64, u64), name: &[u8; 4]| boxes(f, at.0, at.1, name).into_iter().find(|b| &b.0 == name).map(|b| (b.1, b.2));
    let moov = find(f, (0, len), b"moov")?;
    for (name, at, end) in boxes(f, moov.0, moov.1, b"\0\0\0\0") {
        if &name == b"mvhd" {
            let b = read_at(f, at, 32)?;
            let (scale, dur) = if b[0] == 1 { (be(&b[20..24]), be(&b[24..32])) } else { (be(&b[12..16]), be(&b[16..20])) };
            out.secs = (scale > 0).then(|| dur as f64 / scale as f64);
        } else if &name == b"trak" && out.codec.is_none() {
            // trak → mdia → hdlr says "vide"; mdia → minf → stbl → stsd names the codec
            let Some(mdia) = find(f, (at, end), b"mdia") else { continue };
            let Some(hdlr) = find(f, mdia, b"hdlr") else { continue };
            if read_at(f, hdlr.0, 12).is_none_or(|b| &b[8..12] != b"vide") {
                continue;
            }
            let stsd = find(f, mdia, b"minf").and_then(|x| find(f, x, b"stbl")).and_then(|x| find(f, x, b"stsd"));
            if let Some(b) = stsd.and_then(|x| read_at(f, x.0, 16)) {
                out.codec = Some(codec_of(&b[12..16]));
            }
        }
    }
    Some(())
}

/// One EBML element: (id, size, where its content starts). Size `None` = not written (live recordings).
fn ebml<R: Read + Seek>(f: &mut R, at: u64) -> Option<(u32, Option<u64>, u64)> {
    let b = read_at(f, at, 1)?[0];
    let n = b.leading_zeros() as usize + 1;
    if n > 4 {
        return None;
    }
    let id = be(&read_at(f, at, n)?) as u32;
    let at = at + n as u64;
    let b = read_at(f, at, 1)?[0];
    let m = b.leading_zeros() as usize + 1;
    if m > 8 {
        return None;
    }
    let raw = be(&read_at(f, at, m)?) & ((1u64 << (7 * m)) - 1);
    let size = (raw != (1u64 << (7 * m)) - 1).then_some(raw);
    Some((id, size, at + m as u64))
}

fn mkv_head<R: Read + Seek>(f: &mut R, len: u64, out: &mut Found) -> Option<()> {
    let (_, size, at) = ebml(f, 0)?;
    let (id, size, mut at) = ebml(f, at + size?)?;
    if id != 0x1853_8067 {
        return None; // Segment
    }
    let end = size.map_or(len, |s| at.saturating_add(s).min(len));
    for _ in 0..200 {
        // At the first Cluster the film itself begins: what we want would have come before it
        if at >= end || (out.secs.is_some() && out.codec.is_some()) {
            break;
        }
        let (id, size, body) = ebml(f, at)?;
        let size = size?;
        match id {
            0x1F43_B675 => break,
            0x1549_A966 => {
                // Info: TimestampScale, Duration
                let (mut scale, mut dur) = (1_000_000u64, None);
                for (id, b, n) in elements(f, body, size) {
                    match (id, n) {
                        (0x2AD7B1, 1..=8) => scale = be(&read_at(f, b, n as usize)?),
                        (0x4489, 4) => dur = Some(f32::from_be_bytes(read_at(f, b, 4)?.try_into().ok()?) as f64),
                        (0x4489, 8) => dur = Some(f64::from_be_bytes(read_at(f, b, 8)?.try_into().ok()?)),
                        _ => {}
                    }
                }
                out.secs = dur.map(|d| d * scale as f64 / 1e9);
            }
            0x1654_AE6B => {
                // Tracks → TrackEntry: TrackType 1 = picture, CodecID, CodecPrivate (old avi codecs keep their name in there)
                for (id, b, n) in elements(f, body, size) {
                    if id != 0xAE || out.codec.is_some() {
                        continue;
                    }
                    let (mut film, mut name, mut inner) = (false, String::new(), None);
                    for (id, b, n) in elements(f, b, n) {
                        match (id, n) {
                            (0x83, 1) => film = read_at(f, b, 1)? == [1],
                            (0x86, 1..=64) => name = String::from_utf8_lossy(&read_at(f, b, n as usize)?).trim_end_matches('\0').to_string(),
                            (0x63A2, 20..) => inner = read_at(f, b, 20),
                            _ => {}
                        }
                    }
                    if film {
                        out.codec = Some(match name.as_str() {
                            "V_MPEG4/ISO/AVC" => "h264",
                            "V_MPEGH/ISO/HEVC" => "hevc",
                            "V_AV1" => "av1",
                            "V_VP9" => "vp9",
                            "V_VP8" => "vp8",
                            "V_MPEG2" => "mpeg2video",
                            "V_MPEG1" => "mpeg1video",
                            "V_MPEG4/MS/V3" => "msmpeg4v3",
                            "V_MJPEG" => "mjpeg",
                            "V_THEORA" => "theora",
                            "V_PRORES" => "prores",
                            "V_MS/VFW/FOURCC" => inner.map_or("", |b| codec_of(&b[16..20])),
                            n if n.starts_with("V_MPEG4/ISO/") => "mpeg4",
                            _ => "",
                        });
                    }
                }
            }
            _ => {}
        }
        at = body.checked_add(size)?;
    }
    Some(())
}
/// The elements inside one: (id, where its content starts, size).
fn elements<R: Read + Seek>(f: &mut R, mut at: u64, size: u64) -> Vec<(u32, u64, u64)> {
    let mut out = Vec::new();
    let end = at.saturating_add(size);
    while at < end && out.len() < 500 {
        let Some((id, Some(n), b)) = ebml(f, at) else { break };
        out.push((id, b, n));
        let Some(next) = b.checked_add(n) else { break };
        at = next;
    }
    out
}

fn avi_head<R: Read + Seek>(f: &mut R, out: &mut Found) -> Option<()> {
    let b = read_at(f, 0, 72)?;
    let le = |i: usize| u32::from_le_bytes([b[i], b[i + 1], b[i + 2], b[i + 3]]) as f64;
    if &b[24..28] == b"avih" {
        out.secs = Some(le(32) * le(48) / 1e6);
    }
    // LIST strl → strh "vids" → strf (BITMAPINFOHEADER: the name of the codec)
    let b = read_at(f, 0, 192)?;
    if &b[108..112] == b"vids" && &b[164..168] == b"strf" {
        out.codec = Some(match codec_of(&b[188..192]) {
            "" => codec_of(&b[112..116]),
            c => c,
        });
    }
    Some(())
}

/// `.ts` is also what TypeScript files are called, and `.mts`. A real recording is far bigger.
pub fn is_source_code(ext: &str, size: u64) -> bool {
    matches!(ext, "ts" | "mts") && size < 1_000_000
}

// ---------------------------------------------------------------- what is inside, from `ffmpeg -i`

#[derive(Debug, Clone, Default, PartialEq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Track {
    /// Counted among tracks of the same kind, as ffmpeg's `0:a:N` / `0:s:N`.
    pub index: usize,
    pub codec: String,
    /// "kor", "jpn" … "" = not written.
    pub lang: String,
    pub title: String,
    pub default: bool,
    pub forced: bool,
    /// The rest of the line ("48000 Hz, 5.1(side), fltp, 448 kb/s").
    pub about: String,
}
#[derive(Debug, Clone, Default, PartialEq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Picture {
    pub codec: String,
    /// "yuv420p10le"
    pub pix: String,
    pub w: u32,
    pub h: u32,
    pub hdr: bool,
}
#[derive(Debug, Clone, Default, PartialEq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Chapter {
    pub from: f64,
    pub to: f64,
    pub title: String,
}
#[derive(Debug, Clone, Default, PartialEq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct VideoInfo {
    pub secs: f64,
    /// ffmpeg's name of the container: "matroska,webm", "mov,mp4,m4a,3gp,3g2,mj2", "avi" …
    pub container: String,
    pub picture: Option<Picture>,
    pub audio: Vec<Track>,
    pub subs: Vec<Track>,
    pub chapters: Vec<Chapter>,
}

fn clock(s: &str) -> Option<f64> {
    let mut it = s.trim().splitn(3, ':');
    let (h, m, s) = (it.next()?.parse::<f64>().ok()?, it.next()?.parse::<f64>().ok()?, it.next()?.parse::<f64>().ok()?);
    Some(h * 3600.0 + m * 60.0 + s)
}

/// Read what `ffmpeg -hide_banner -i <file>` prints. Unknown lines are passed over.
pub fn parse_info(text: &str) -> VideoInfo {
    enum At {
        Nothing,
        Audio,
        Sub,
        Chapter,
    }
    let mut v = VideoInfo::default();
    let mut at = At::Nothing;
    for line in text.lines() {
        let t = line.trim();
        if let Some(rest) = t.strip_prefix("Input #0, ") {
            v.container = rest.split(", from ").next().unwrap_or("").to_string();
        } else if let Some(rest) = t.strip_prefix("Duration: ") {
            v.secs = rest.split(',').next().and_then(clock).unwrap_or(0.0);
        } else if let Some(rest) = t.strip_prefix("Chapter #") {
            // "0:0: start 0.000000, end 89.965000"
            let num = |k: &str| rest.split(k).nth(1).and_then(|x| x.trim().split(',').next()?.trim().parse::<f64>().ok());
            if let (Some(from), Some(to)) = (num("start"), num("end")) {
                v.chapters.push(Chapter { from, to, title: String::new() });
                at = At::Chapter;
            }
        } else if let Some(rest) = t.strip_prefix("Stream #0:") {
            at = At::Nothing;
            // "1(jpn): Audio: ac3, 48000 Hz, …"   "2[0x3](kor): Subtitle: subrip (default)"
            let Some((head, body)) = rest.split_once(": ") else { continue };
            let lang = head.split_once('(').and_then(|(_, x)| x.split(')').next()).unwrap_or("").to_string();
            let lang = if lang == "und" { String::new() } else { lang };
            let Some((kind, what)) = body.split_once(": ") else { continue };
            let codec: String = what.chars().take_while(|c| c.is_ascii_alphanumeric() || *c == '_').collect();
            let track = |index: usize| Track {
                index,
                codec: codec.clone(),
                lang: lang.clone(),
                title: String::new(),
                default: what.contains("(default)"),
                forced: what.contains("(forced)"),
                about: what.split_once(", ").map(|(_, x)| x.replace(" (default)", "").replace(" (forced)", "")).unwrap_or_default(),
            };
            match kind {
                // Cover pictures count as a video track; the first real one is the film
                "Video" if v.picture.is_none() && !what.contains("(attached pic)") => {
                    let mut p = Picture { codec: codec.clone(), hdr: what.contains("smpte2084") || what.contains("arib-std-b67"), ..Default::default() };
                    for part in what.split(", ").skip(1) {
                        let word = part.split([' ', '(']).next().unwrap_or("");
                        if p.pix.is_empty() && (word.starts_with("yuv") || word.starts_with("gbr") || word.starts_with("rgb") || word.starts_with("gray") || word.starts_with("nv") || word.starts_with("p0")) {
                            p.pix = word.to_string();
                        } else if p.w == 0 {
                            if let Some((w, h)) = word.split_once('x').and_then(|(w, h)| Some((w.parse().ok()?, h.parse().ok()?))) {
                                (p.w, p.h) = (w, h);
                            }
                        }
                    }
                    v.picture = Some(p);
                }
                "Audio" => {
                    v.audio.push(track(v.audio.len()));
                    at = At::Audio;
                }
                "Subtitle" => {
                    v.subs.push(track(v.subs.len()));
                    at = At::Sub;
                }
                _ => {}
            }
        } else if let Some((k, title)) = t.split_once(':') {
            if k.trim() == "title" {
                let title = title.trim().to_string();
                match at {
                    At::Audio => v.audio.last_mut().map(|x| x.title = title),
                    At::Sub => v.subs.last_mut().map(|x| x.title = title),
                    At::Chapter => v.chapters.last_mut().map(|x| x.title = title),
                    At::Nothing => None,
                };
            }
        }
    }
    v
}

// ---------------------------------------------------------------- pieces for the window

/// How the picture is made when it has to be made again. Tried in this order; the last one always works.
pub const ENCODERS: &[(&str, &[&str])] = &[
    ("h264_nvenc", &["-preset", "p4", "-rc", "vbr", "-cq", "21", "-b:v", "0", "-maxrate", "60M", "-bufsize", "60M", "-bf", "0"]),
    ("h264_qsv", &["-preset", "veryfast", "-global_quality", "21", "-bf", "0"]),
    ("h264_amf", &["-quality", "speed", "-rc", "cqp", "-qp_i", "21", "-qp_p", "23"]),
    ("libx264", &["-preset", "veryfast", "-crf", "21", "-tune", "zerolatency"]),
];

pub struct Pieces<'a> {
    pub path: &'a str,
    pub from: f64,
    pub audio: Option<usize>,
    /// `None` = keep the picture as it is, only the sound is changed.
    pub encoder: Option<usize>,
    pub picture: Option<&'a Picture>,
    /// This ffmpeg can turn HDR into ordinary colours.
    pub zscale: bool,
}

/// ffmpeg arguments: this video from `from` seconds on, as an endless mp4 on stdout that a SourceBuffer can take.
/// `-copyts` keeps the video's own clock, so a piece knows where it belongs whatever point it starts from.
pub fn piece_args(p: &Pieces) -> Vec<String> {
    let mut a: Vec<String> = ["-hide_banner", "-v", "error", "-nostdin", "-copyts", "-start_at_zero"].map(String::from).to_vec();
    if p.from > 0.05 {
        a.extend(["-ss".into(), format!("{:.3}", p.from)]);
    }
    a.extend(["-i".into(), p.path.to_string(), "-map".into(), "0:V:0".into()]);
    if let Some(n) = p.audio {
        a.extend(["-map".into(), format!("0:a:{n}"), "-c:a".into(), "aac".into(), "-ac".into(), "2".into(), "-b:a".into(), "224k".into()]);
        a.extend(["-af".into(), "aresample=48000:async=1000".into()]);
    }
    match p.encoder {
        None => {
            a.extend(["-c:v".into(), "copy".into()]);
            if p.picture.is_some_and(|v| v.codec == "hevc") {
                a.extend(["-tag:v".into(), "hvc1".into()]);
            }
        }
        Some(i) => {
            let (name, extra) = ENCODERS[i.min(ENCODERS.len() - 1)];
            let (w, h, hdr) = p.picture.map(|v| (v.w, v.h, v.hdr)).unwrap_or_default();
            // The processor alone cannot keep up with 4K
            let most = if name == "libx264" || hdr { 1080 } else { 2160 };
            let down = h > most || w > most * 16 / 9 + 8;
            let mut f = Vec::new();
            if hdr && p.zscale {
                if down {
                    f.push(format!("scale={}:{most}:force_original_aspect_ratio=decrease:force_divisible_by=2", most * 16 / 9));
                }
                f.push("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv".into());
            } else {
                if down {
                    f.push(format!("scale={}:{most}:force_original_aspect_ratio=decrease:force_divisible_by=2", most * 16 / 9));
                } else if w % 2 == 1 || h % 2 == 1 {
                    f.push("scale=trunc(iw/2)*2:trunc(ih/2)*2".into());
                }
            }
            f.push("format=yuv420p".into());
            a.extend(["-vf".into(), f.join(","), "-c:v".into(), name.into()]);
            a.extend(extra.iter().map(|x| x.to_string()));
            a.extend(["-g".into(), "48".into()]);
        }
    }
    a.extend(["-sn", "-dn", "-map_metadata", "-1", "-map_chapters", "-1", "-max_muxing_queue_size", "4096", "-movflags", "+frag_keyframe+delay_moov+default_base_moof+frag_discont", "-frag_duration", "1000000", "-f", "mp4", "pipe:1"].map(String::from));
    a
}

// ---------------------------------------------------------------- subtitles

pub const SUBTITLES: &[&str] = &["smi", "srt", "ass", "ssa", "vtt"];
pub const MAX_SUBTITLE: u64 = 30 * 1024 * 1024;

pub fn split_name(path: &str) -> (&str, &str) {
    let name = path.rsplit(['\\', '/']).next().unwrap_or("");
    match name.rsplit_once('.') {
        Some((stem, ext)) if !stem.is_empty() => (stem, ext),
        _ => (name, ""),
    }
}
pub fn is_subtitle(path: &str) -> bool {
    SUBTITLES.iter().any(|s| split_name(path).1.eq_ignore_ascii_case(s))
}

/// The text of a subtitle file. Files say nothing about their letters, so: BOM → UTF-8 → the first old set that fits.
pub fn subtitle_text(b: &[u8]) -> String {
    use encoding_rs::{EUC_KR, GBK, SHIFT_JIS, UTF_16BE, UTF_16LE, UTF_8, WINDOWS_1252};
    if let Some((e, n)) = encoding_rs::Encoding::for_bom(b) {
        return e.decode_without_bom_handling(&b[n..]).0.into_owned();
    }
    // UTF-16 without a BOM: every other byte of the tags is 0
    let head = &b[..b.len().min(400)];
    let zeros = |odd: usize| head.iter().skip(odd).step_by(2).filter(|&&x| x == 0).count() * 5 > head.len();
    if b.len() > 20 && (zeros(1) || zeros(0)) {
        return (if zeros(1) { UTF_16LE } else { UTF_16BE }).decode_without_bom_handling(b).0.into_owned();
    }
    if let Some(s) = UTF_8.decode_without_bom_handling_and_without_replacement(b) {
        return s.into_owned();
    }
    // Everyday Hangul sits in one block (B0~C8, A1~FE). Japanese read as Korean gives only rare syllables outside it.
    let (mut all, mut hangul, mut i) = (0, 0, 0);
    while i + 1 < b.len() {
        if b[i] >= 0x81 {
            all += 1;
            hangul += ((0xB0..=0xC8).contains(&b[i]) && b[i + 1] >= 0xA1) as u32;
            i += 1;
        }
        i += 1;
    }
    let first = if hangul * 2 >= all { [EUC_KR, SHIFT_JIS, GBK] } else { [SHIFT_JIS, EUC_KR, GBK] };
    // A few broken letters are normal in old files
    let few = |s: &str| s.chars().filter(|&c| c == '\u{FFFD}').count() * 50 <= s.chars().filter(|c| !c.is_ascii()).count();
    first.iter().map(|e| e.decode_without_bom_handling(b).0).find(|s| few(s)).unwrap_or_else(|| WINDOWS_1252.decode_without_bom_handling(b).0).into_owned()
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;

    const MKV: &str = r#"Input #0, matroska,webm, from 'C:\영상\a, b.mkv':
  Metadata:
    title           : 시험 1화
    ENCODER         : Lavf60.16.100
  Duration: 00:23:40.12, start: 0.000000, bitrate: 6581 kb/s
  Chapters:
    Chapter #0:0: start 0.000000, end 30.000000
      Metadata:
        title           : Prologue
    Chapter #0:1: start 30.000000, end 120.000000
      Metadata:
        title           : Opening
  Stream #0:0(jpn): Video: hevc (Main 10), yuv420p10le(tv, bt2020nc/bt2020/smpte2084, progressive), 3840x1600 [SAR 1:1 DAR 12:5], 23.98 fps, 23.98 tbr, 1k tbn (default)
    Metadata:
      title           : 그림
  Stream #0:1(jpn): Audio: dts (dca) (DTS-HD MA), 48000 Hz, 5.1(side), s32p (24 bit) (default)
    Metadata:
      title           : 일본어 5.1
      BPS             : 100
  Stream #0:2[0x81](kor): Audio: ac3, 48000 Hz, stereo, fltp, 192 kb/s
  Stream #0:3(kor): Subtitle: ass (default) (forced)
    Metadata:
      title           : 간판
  Stream #0:4(und): Subtitle: hdmv_pgs_subtitle (pgssub), 1920x1080
  Stream #0:5: Video: mjpeg (Baseline), yuvj420p(pc, bt470bg/unknown/unknown), 600x900, 90k tbr, 90k tbn (attached pic)
  Stream #0:6: Attachment: ttf
At least one output file must be specified"#;

    #[test]
    fn reads_what_ffmpeg_prints() {
        let v = parse_info(MKV);
        assert_eq!(v.container, "matroska,webm");
        assert_eq!(v.secs, 1420.12);
        assert_eq!(v.picture, Some(Picture { codec: "hevc".into(), pix: "yuv420p10le".into(), w: 3840, h: 1600, hdr: true }));
        assert_eq!(v.audio.iter().map(|a| (a.index, a.codec.as_str(), a.lang.as_str(), a.title.as_str(), a.default)).collect::<Vec<_>>(), [(0, "dts", "jpn", "일본어 5.1", true), (1, "ac3", "kor", "", false)]);
        assert_eq!(v.audio[0].about, "48000 Hz, 5.1(side), s32p (24 bit)");
        assert_eq!(v.subs.iter().map(|a| (a.codec.as_str(), a.lang.as_str(), a.title.as_str(), a.forced)).collect::<Vec<_>>(), [("ass", "kor", "간판", true), ("hdmv_pgs_subtitle", "", "", false)]);
        assert_eq!(v.chapters.iter().map(|c| (c.from, c.to, c.title.as_str())).collect::<Vec<_>>(), [(0.0, 30.0, "Prologue"), (30.0, 120.0, "Opening")]);
        assert_eq!(parse_info("x.mkv: Invalid data found"), VideoInfo::default());
        let mp4 = parse_info("Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'a.mp4':\n  Duration: N/A, bitrate: N/A\n  Stream #0:0[0x1](und): Video: h264 (High) (avc1 / 0x31637661), yuv420p(tv, bt709, progressive), 1920x1080, 5000 kb/s, 30 fps (default)\n  Stream #0:1[0x2](und): Audio: aac (LC) (mp4a / 0x6134706D), 44100 Hz, stereo, fltp, 128 kb/s (default)");
        assert_eq!((mp4.container.as_str(), mp4.secs, mp4.picture.unwrap().w, mp4.audio[0].codec.as_str()), ("mov,mp4,m4a,3gp,3g2,mj2", 0.0, 1920, "aac"));
    }

    #[test]
    fn arguments_for_pieces() {
        let pic = parse_info(MKV).picture.unwrap();
        let join = |p: Pieces| piece_args(&p).join(" ");
        let a = join(Pieces { path: r"C:\영상\a b.mkv", from: 61.5, audio: Some(1), encoder: None, picture: Some(&pic), zscale: true });
        assert!(a.contains(r"-ss 61.500 -i C:\영상\a b.mkv -map 0:V:0 -map 0:a:1 -c:a aac"), "{a}");
        assert!(a.contains("-c:v copy -tag:v hvc1") && a.ends_with("-f mp4 pipe:1"), "{a}");
        let a = join(Pieces { path: "x", from: 0.0, audio: None, encoder: Some(0), picture: Some(&pic), zscale: true });
        assert!(!a.contains("-ss") && !a.contains("aac") && a.contains("scale=1920:1080") && a.contains("tonemap") && a.contains("h264_nvenc"), "{a}");
        let sdr = Picture { hdr: false, w: 1921, h: 801, ..pic.clone() };
        let a = join(Pieces { path: "x", from: 0.0, audio: None, encoder: Some(99), picture: Some(&sdr), zscale: false });
        assert!(a.contains("trunc(iw/2)") && a.contains("libx264") && !a.contains("tonemap"), "{a}");
        let four_k = Picture { hdr: false, w: 3840, h: 2160, ..pic };
        assert!(!join(Pieces { path: "x", from: 0.0, audio: None, encoder: Some(0), picture: Some(&four_k), zscale: false }).contains("scale="), "그래픽카드는 4K 그대로");
        assert!(join(Pieces { path: "x", from: 0.0, audio: None, encoder: Some(3), picture: Some(&four_k), zscale: false }).contains("scale=1920:1080"), "CPU 만으로는 1080p 로");
    }

    fn mp4_box(name: &[u8; 4], body: &[u8]) -> Vec<u8> {
        [&((body.len() + 8) as u32).to_be_bytes()[..], name, body].concat()
    }
    fn el(id: &[u8], body: &[u8]) -> Vec<u8> {
        [id, &(0x0100_0000_0000_0000u64 | body.len() as u64).to_be_bytes()[..], body].concat()
    }

    fn seen<'a>(f: impl Fn(&mut Cursor<&'a [u8]>, u64, &mut Found) -> Option<()>, b: &'a [u8]) -> (Option<f64>, Option<&'static str>) {
        let mut out = Found::default();
        let _ = f(&mut Cursor::new(b), b.len() as u64, &mut out);
        (out.secs, out.codec)
    }

    #[test]
    fn length_and_codec_from_the_header() {
        // sound track first, then the picture; `moov` behind the film itself
        let trak = |kind: &[u8], four: &[u8]| {
            let hdlr = mp4_box(b"hdlr", &[&[0; 8], kind, &[0; 12]].concat());
            let stsd = mp4_box(b"stsd", &[&[0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 90][..], four, &[0; 40]].concat());
            mp4_box(b"trak", &[mp4_box(b"tkhd", &[0; 20]), mp4_box(b"mdia", &[mp4_box(b"mdhd", &[0; 24]), hdlr, mp4_box(b"minf", &mp4_box(b"stbl", &stsd))].concat())].concat())
        };
        let mvhd = mp4_box(b"mvhd", &[&[0u8; 12][..], &1000u32.to_be_bytes(), &95_000u32.to_be_bytes(), &[0; 80]].concat());
        let mp4 = [mp4_box(b"ftyp", b"isom0000"), mp4_box(b"mdat", &[7; 50]), mp4_box(b"moov", &[mvhd, trak(b"soun", b"mp4a"), trak(b"vide", b"hvc1")].concat())].concat();
        assert_eq!(seen(mp4_head, &mp4), (Some(95.0), Some("hevc")));

        let info = el(&[0x15, 0x49, 0xA9, 0x66], &[el(&[0x2A, 0xD7, 0xB1], &[0x0F, 0x42, 0x40]), el(&[0x44, 0x89], &1_420_500f64.to_be_bytes())].concat());
        let entry = |kind: u8, name: &[u8], inner: &[u8]| el(&[0xAE], &[el(&[0xD7], &[1]), el(&[0x83], &[kind]), el(&[0x86], name), el(&[0x63, 0xA2], inner)].concat());
        let mkv = |tracks: Vec<u8>| [el(&[0x1A, 0x45, 0xDF, 0xA3], &[0; 10]), el(&[0x18, 0x53, 0x80, 0x67], &[el(&[0xEC], &[0; 30]), info.clone(), el(&[0x16, 0x54, 0xAE, 0x6B], &tracks), el(&[0x1F, 0x43, 0xB6, 0x75], &[9; 40])].concat())].concat();
        let file = mkv([entry(2, b"A_AAC", &[0; 30]), entry(1, b"V_MPEGH/ISO/HEVC", &[0; 30])].concat());
        assert_eq!(seen(mkv_head, &file), (Some(1420.5), Some("hevc")));
        // a live recording: the Segment does not say how big it is
        let mut live = file.clone();
        let at = live.windows(4).position(|w| w == [0x18, 0x53, 0x80, 0x67]).unwrap() + 5;
        live[at..at + 7].fill(0xFF);
        assert_eq!(seen(mkv_head, &live), (Some(1420.5), Some("hevc")));
        let mut old = [0u8; 40];
        old[16..20].copy_from_slice(b"XVID");
        assert_eq!(seen(mkv_head, &mkv(entry(1, b"V_MS/VFW/FOURCC", &old))).1, Some("mpeg4"));
        assert_eq!(seen(mkv_head, &mkv(entry(2, b"A_AAC", &[]))), (Some(1420.5), None), "소리만 있는 mkv");
        assert_eq!([&b"avc1"[..], b"DX50", b"av01", b"zzzz"].map(codec_of), ["h264", "mpeg4", "av1", ""]);

        // Cut or broken anywhere: no crash, no endless loop
        for cut in 0..file.len() {
            let _ = seen(mkv_head, &file[..cut]);
        }
        for cut in 0..mp4.len() {
            let _ = seen(mp4_head, &mp4[..cut]);
        }
        for i in 0..mp4.len().max(file.len()) {
            for x in [0u8, 1, 0x7F, 0xFF] {
                let (mut a, mut b) = (mp4.clone(), file.clone());
                if let Some(v) = a.get_mut(i) {
                    *v = x;
                }
                if let Some(v) = b.get_mut(i) {
                    *v = x;
                }
                let _ = (seen(mp4_head, &a), seen(mkv_head, &b), seen(|f, _, o| avi_head(f, o), &a));
            }
        }
    }

    #[test]
    fn old_subtitles_are_readable() {
        let want = "<SAMI><SYNC Start=1000><P Class=KRCC>안녕하세요, 똠방각하 펲시콜라";
        assert_eq!(subtitle_text(want.as_bytes()), want);
        assert_eq!(subtitle_text(&encoding_rs::EUC_KR.encode(want).0), want, "옛날 한글 (CP949)");
        assert_eq!(subtitle_text(&[&[0xEF, 0xBB, 0xBF], want.as_bytes()].concat()), want);
        let wide: Vec<u8> = want.encode_utf16().flat_map(u16::to_le_bytes).collect();
        assert_eq!(subtitle_text(&[&[0xFF, 0xFE], &wide[..]].concat()), want);
        assert_eq!(subtitle_text(&wide), want, "BOM 없는 UTF-16");
        let jp = "1\n00:00:01,000 --> 00:00:02,000\nおはようございます、先輩。ちょっと待ってください！";
        assert_eq!(subtitle_text(&encoding_rs::SHIFT_JIS.encode(jp).0), jp);
        // 옛 파일에 깨진 글자가 하나쯤 있어도
        let mut one_bad = encoding_rs::EUC_KR.encode(&want.repeat(30)).0.to_vec();
        one_bad.push(0xFF);
        assert!(subtitle_text(&one_bad).starts_with(want));
        let en = b"1\n00:00:01,000 --> 00:00:02,000\nCaf\xe9 cr\xe8me, d\xe9j\xe0 vu";
        assert!(!subtitle_text(en).contains('\u{FFFD}'));
        assert_eq!(subtitle_text(b""), "");
        assert!(is_subtitle(r"C:\a\b.KO.SMI") && !is_subtitle(r"C:\a\.srt") && !is_subtitle("a.txt"));
    }

    #[test]
    fn typescript_is_not_a_recording() {
        assert!(is_source_code("ts", 4000) && is_source_code("mts", 90_000) && !is_source_code("ts", 50_000_000) && !is_source_code("mp4", 10));
    }
}
