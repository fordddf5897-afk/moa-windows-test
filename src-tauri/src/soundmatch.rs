//! 0.18.0 오프닝 · 엔딩 찾기: two episodes of the same show have the same song in them, so the longest stretch
//! that sounds the same in both is the opening (near the start) or the ending (near the end). No AI needed.
//!
//! A sound becomes one 32-bit number every 1/16 s: each bit says whether the difference between two
//! neighbouring pitch bands grew or shrank (Haitsma & Kalker). Loudness and compression hardly change
//! these bits, so the same song from two files differs in few of them, two different sounds in half.
//! Pure math, tested in tools/logic-tests.

/// Samples per second the sound is given in (mono, 16 bit).
pub const RATE: usize = 8000;
/// Numbers per second.
pub const PER_SEC: usize = 16;
const HOP: usize = RATE / PER_SEC;
const FRAME: usize = 4096;
const BANDS: usize = 33;
/// The difference in time is taken over this many steps (1/4 s): neighbouring steps are nearly the same sound.
const BACK: usize = 4;
/// Marks a silent step: silence equals silence and says nothing.
const SILENT: u32 = 0;
/// Steps looked at together (3 s), and how many of their bits may differ on average (half would be chance).
const WINDOW: usize = 3 * PER_SEC;
const MAX_DIFF: u32 = 10;
/// Steps looked at together when finding the exact ends (1/2 s).
const EDGE: usize = PER_SEC / 2;

/// In-place FFT, `re`/`im` of a power-of-two length.
fn fft(re: &mut [f32], im: &mut [f32], twiddle: &[(f32, f32)]) {
    let n = re.len();
    let mut j = 0;
    for i in 1..n {
        let mut bit = n >> 1;
        while j & bit != 0 {
            j ^= bit;
            bit >>= 1;
        }
        j |= bit;
        if i < j {
            re.swap(i, j);
            im.swap(i, j);
        }
    }
    let mut len = 2;
    while len <= n {
        let step = n / len;
        for start in (0..n).step_by(len) {
            for k in 0..len / 2 {
                let (c, s) = twiddle[k * step];
                let (a, b) = (start + k, start + k + len / 2);
                let (x, y) = (re[b] * c - im[b] * s, re[b] * s + im[b] * c);
                (re[b], im[b]) = (re[a] - x, im[a] - y);
                (re[a], im[a]) = (re[a] + x, im[a] + y);
            }
        }
        len <<= 1;
    }
}

/// The numbers of a sound, one per 1/16 s.
pub fn print_of(pcm: &[i16]) -> Vec<u32> {
    if pcm.len() < FRAME {
        return Vec::new();
    }
    let tau = std::f32::consts::TAU;
    let twiddle: Vec<(f32, f32)> = (0..FRAME / 2).map(|k| (-tau * k as f32 / FRAME as f32).sin_cos()).map(|(s, c)| (c, s)).collect();
    let hann: Vec<f32> = (0..FRAME).map(|i| 0.5 - 0.5 * (tau * i as f32 / FRAME as f32).cos()).collect();
    // Bands at equal musical distances from 300 to 3000 Hz
    let edge: Vec<usize> = (0..=BANDS).map(|i| (300.0 * 10f32.powf(i as f32 / BANDS as f32) * FRAME as f32 / RATE as f32).round() as usize).collect();
    let steps = (pcm.len() - FRAME) / HOP + 1;
    let mut bands: Vec<[f32; BANDS]> = Vec::with_capacity(steps);
    let mut loud = Vec::with_capacity(steps);
    let (mut re, mut im) = (vec![0f32; FRAME], vec![0f32; FRAME]);
    // Two frames at a time: one as the real, one as the imaginary part
    for i in (0..steps).step_by(2) {
        let two = i + 1 < steps;
        for k in 0..FRAME {
            re[k] = pcm[i * HOP + k] as f32 * hann[k];
            im[k] = if two { pcm[(i + 1) * HOP + k] as f32 * hann[k] } else { 0.0 };
        }
        fft(&mut re, &mut im, &twiddle);
        let mut out = [[0f32; BANDS]; 2];
        for b in 0..BANDS {
            for k in edge[b]..edge[b + 1].max(edge[b] + 1) {
                let n = FRAME - k;
                let (ar, ai) = ((re[k] + re[n]) / 2.0, (im[k] - im[n]) / 2.0);
                let (br, bi) = ((im[k] + im[n]) / 2.0, (re[n] - re[k]) / 2.0);
                out[0][b] += ar * ar + ai * ai;
                out[1][b] += br * br + bi * bi;
            }
        }
        for o in out.iter().take(if two { 2 } else { 1 }) {
            loud.push(o.iter().sum::<f32>());
            bands.push(o.map(|e| (e + 1.0).ln()));
        }
    }
    // 60 dB under the loudest is silence
    let floor = loud.iter().cloned().fold(0f32, f32::max) * 1e-6;
    (0..steps)
        .map(|i| {
            if i < BACK || loud[i] <= floor || loud[i - BACK] <= floor || loud[i] < 1e6 {
                return SILENT;
            }
            let (now, was) = (&bands[i], &bands[i - BACK]);
            let bits = (0..BANDS - 1).fold(0u32, |a, b| a << 1 | ((now[b] - now[b + 1]) - (was[b] - was[b + 1]) > 0.0) as u32);
            if bits == SILENT { 1 } else { bits }
        })
        .collect()
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Same {
    /// Seconds from the start of each sound.
    pub a: f64,
    pub b: f64,
    pub secs: f64,
}

/// Longest run (start in `a`, length) where `a[i]` sounds like `b[i - shift]`.
fn run_at(a: &[u32], b: &[u32], shift: isize) -> (usize, usize) {
    let from = shift.max(0) as usize;
    let to = a.len().min((b.len() as isize + shift).max(0) as usize);
    if to < from + WINDOW {
        return (0, 0);
    }
    let diff = |i: usize| {
        let (x, y) = (a[i], b[(i as isize - shift) as usize]);
        if x == SILENT || y == SILENT { 16 } else { (x ^ y).count_ones() }
    };
    let mut sum: u32 = (from..from + WINDOW).map(diff).sum();
    let (mut best, mut start) = ((0, 0), None);
    for i in from..=to - WINDOW {
        if i > from {
            sum = sum + diff(i + WINDOW - 1) - diff(i - 1);
        }
        if sum <= MAX_DIFF * WINDOW as u32 {
            let s = *start.get_or_insert(i);
            if i - s + 1 > best.1 {
                best = (s, i - s + 1);
            }
        } else {
            start = None;
        }
    }
    if best.1 == 0 {
        return (0, 0);
    }
    // A window counts as a match when its middle does. From there on outwards in half-second steps:
    // three seconds at once cannot tell exactly where the song begins and ends
    let (mut s, mut e) = (best.0 + WINDOW / 2, best.0 + best.1 - 1 + WINDOW / 2);
    let close = |i: usize| (i..i + EDGE).map(diff).sum::<u32>() <= (MAX_DIFF + 1) * EDGE as u32;
    let least = s.saturating_sub(WINDOW).max(from);
    while s > least && close(s - 1) {
        s -= 1;
    }
    let most = (e + WINDOW).min(to);
    while e < most && close(e + 1 - EDGE) {
        e += 1;
    }
    (s, e - s)
}

/// The longest stretch both sounds share, if it is between `least` and `most` seconds long.
pub fn longest_same(a: &[u32], b: &[u32], least: f64, most: f64) -> Option<Same> {
    if a.len() < WINDOW || b.len() < WINDOW {
        return None;
    }
    // Quick look first: every shift, but only a few hundred steps of each; then the promising ones in full
    let need = (least * PER_SEC as f64) as usize;
    let mut best: Option<(usize, usize, isize)> = None;
    for shift in -(b.len() as isize) + need as isize / 2..a.len() as isize - need as isize / 2 {
        let from = shift.max(0) as usize;
        let to = a.len().min((b.len() as isize + shift) as usize);
        // In any stretch of `need` steps there are at least 4 of these probes, each 1/2 s long
        let gap = (need / 5).max(8);
        let mut close = 0;
        let mut hit = false;
        let mut i = from;
        while i + 8 <= to {
            let d: u32 = (i..i + 8).map(|k| (a[k] ^ b[(k as isize - shift) as usize]).count_ones()).sum();
            close = if d <= 8 * 12 { close + 1 } else { 0 };
            if close >= 3 {
                hit = true;
                break;
            }
            i += gap;
        }
        if !hit {
            continue;
        }
        let (s, n) = run_at(a, b, shift);
        if best.is_none_or(|(_, m, _)| n > m) {
            best = Some((s, n, shift));
        }
    }
    let (s, n, shift) = best?;
    let secs = n as f64 / PER_SEC as f64;
    let at = |i: isize| i as f64 / PER_SEC as f64;
    (secs >= least && secs <= most).then(|| Same { a: at(s as isize), b: at(s as isize - shift), secs })
}

/// Where the clip `part` is inside `whole` (seconds from its start) — for an opening the person marked once.
pub fn find_clip(whole: &[u32], part: &[u32]) -> Option<f64> {
    let secs = part.len() as f64 / PER_SEC as f64;
    let s = longest_same(whole, part, (secs * 0.6).max(3.0), f64::MAX)?;
    Some((s.a - s.b).max(0.0))
}

#[cfg(test)]
mod tests {
    use super::*;

    struct Rng(u64);
    impl Rng {
        fn next(&mut self) -> f32 {
            self.0 ^= self.0 << 13;
            self.0 ^= self.0 >> 7;
            self.0 ^= self.0 << 17;
            (self.0 >> 40) as f32 / (1u64 << 24) as f32
        }
    }
    /// Made-up music: a few notes at once, changing every 0.15~0.6 s, with some noise.
    fn music(seed: u64, secs: f32) -> Vec<f32> {
        let mut r = Rng(seed * 7919 + 1);
        let mut out = Vec::new();
        while out.len() < (secs * RATE as f32) as usize {
            let n = ((0.15 + r.next() * 0.45) * RATE as f32) as usize;
            let notes: Vec<(f32, f32)> = (0..4).map(|_| (220.0 * 2f32.powf((r.next() * 36.0).floor() / 12.0), 0.3 + r.next())).collect();
            for i in 0..n {
                let t = i as f32 / RATE as f32;
                let v: f32 = notes.iter().map(|(f, a)| a * (std::f32::consts::TAU * f * t).sin() * (-3.0 * t).exp()).sum();
                out.push(v * 4000.0 + (r.next() - 0.5) * 600.0);
            }
        }
        out.truncate((secs * RATE as f32) as usize);
        out
    }
    fn mix(parts: &[&[f32]], gain: f32, noise: u64) -> Vec<i16> {
        let mut r = Rng(noise);
        parts.iter().flat_map(|p| p.iter()).map(|v| (v * gain + (r.next() - 0.5) * 500.0).clamp(-32000.0, 32000.0) as i16).collect()
    }

    #[test]
    fn finds_the_song_two_episodes_share() {
        let song = music(1, 90.0);
        // 1화: 바로 시작, 2화: 앞 이야기 47.3초 뒤에, 소리 크기와 잡음도 다르게
        let one = print_of(&mix(&[&music(2, 5.0), &song, &music(3, 200.0)], 1.0, 11));
        let two = print_of(&mix(&[&music(4, 47.3), &song, &music(5, 160.0)], 0.4, 12));
        let s = longest_same(&one, &two, 20.0, 240.0).expect("같은 노래를 찾아야 한다");
        assert!((s.a - 5.0).abs() < 1.6 && (s.b - 47.3).abs() < 1.6 && (s.secs - 90.0).abs() < 3.0, "{s:?}");
        // 같은 노래가 없으면 찾았다고 하지 않는다
        let other = print_of(&mix(&[&music(6, 300.0)], 1.0, 13));
        assert_eq!(longest_same(&one, &other, 20.0, 240.0), None);
        // 통째로 같은 파일이면 오프닝이 아니다
        assert_eq!(longest_same(&one, &one, 20.0, 240.0), None);
        // 짧은 효과음(8초)이 같은 것은 오프닝이 아니다
        let jingle = music(9, 8.0);
        let (x, y) = (print_of(&mix(&[&music(20, 60.0), &jingle, &music(21, 60.0)], 1.0, 1)), print_of(&mix(&[&music(22, 30.0), &jingle, &music(23, 60.0)], 1.0, 2)));
        assert_eq!(longest_same(&x, &y, 20.0, 240.0), None);
        // 사람이 한 번 정한 곳의 소리로 다른 화에서 찾기
        let clip = &one[(20.0 * PER_SEC as f32) as usize..(50.0 * PER_SEC as f32) as usize];
        let at = find_clip(&two, clip).unwrap();
        assert!((at - (47.3 + 15.0)).abs() < 1.0, "{at}");
        assert_eq!(find_clip(&other, clip), None);
    }

    #[test]
    fn silence_is_not_a_match() {
        let quiet = vec![0i16; RATE * 120];
        let p = print_of(&quiet);
        assert!(p.iter().all(|&x| x == SILENT));
        assert_eq!(longest_same(&p, &p, 20.0, 500.0), None);
        assert!(print_of(&[1, 2, 3]).is_empty());
        assert_eq!(longest_same(&[], &p, 20.0, 500.0), None);
    }
}
