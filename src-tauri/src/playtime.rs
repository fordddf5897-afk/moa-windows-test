//! 0.11.0 플레이 시간 적기 — 무엇을 어떻게 세는지 (윈도우 호출 없음, tools/logic-tests 에서 시험).
//! 실제로 지켜보는 일은 playwatch.rs 가 한다.
//!
//! - 모아에서 켠 **게임**만. 켠 프로그램이 아니라 **게임 폴더**로 본다: 그 폴더 안의 프로그램이 돌고 있으면 하는 중.
//!   (작은 실행기가 본체를 켜고 꺼지거나, 로캘 도구·Steam 이 대신 켜는 게임 때문에)
//! - 한 번 한 것마다 `playtime.jsonl` 에 한 줄 (게임 · 시작 · 끝 · 실제로 한 초). 1분 미만은 적지 않는다.
//! - PC가 잠들어 있던 시간은 뺀다.
//! - 하는 동안의 것은 `playing.json` 에 30초마다 적어 둔다 → 모아가 꺼져도 거기까지는 남는다 (다음에 켤 때 이어받는다).

use crate::library::{is_under, norm_path};
use serde::{Deserialize, Serialize};
use std::io::Write;
use std::path::Path;

/// 10초마다 본다. 게임을 켠 뒤에만 (켠 게임이 없으면 아무것도 돌지 않는다).
pub const EVERY_MS: u64 = 10_000;
/// 켰는데 이만큼 기다려도 안 보이면 그만 본다 (Steam 이 업데이트부터 하는 때를 생각해 넉넉히).
const APPEAR_MS: u64 = 10 * 60_000;
/// 이만큼 이어서 안 보이면 끝난 것 (실행기 → 본체로 넘어가는 사이를 끝으로 보지 않게).
const GONE: u32 = 3;
const MIN_SECS: u64 = 60;
/// 모아가 꺼졌다 켜진 사이가 이보다 짧고 게임이 아직 돌고 있으면 이어서 한 것으로 본다.
const RESUME_MS: u64 = 10 * 60_000;

/// `playtime.jsonl` 한 줄.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Play {
    /// 작품 번호가 있으면 번호("dlsite:RJ…", "steam:…"), 없으면 "folder:<폴더>" — 폴더를 옮기거나 압축 보관해도 이어지게
    pub game: String,
    pub name: String,
    pub folder: String,
    /// 모아 목록의 id
    pub app: String,
    /// unix ms
    pub start: u64,
    pub end: u64,
    /// 실제로 한 시간 (잠든 시간은 뺀 것)
    pub secs: u64,
}

/// 켠 게임 하나를 어떻게 알아볼지.
#[derive(Debug, Clone, PartialEq)]
pub struct Target {
    pub game: String,
    pub name: String,
    pub folder: String,
    /// 여러 가지가 섞여 있는 폴더(바탕화면 등)에 있는 게임은 이 실행 파일 하나로만
    pub exact: Option<String>,
}

/// 게임이 아니라 게임을 켜 주는 것 — 이것이 도는 것을 게임이 도는 것으로 세면 안 된다.
const STARTERS: &[&str] = &[
    "steam.exe", "epicgameslauncher.exe", "explorer.exe", "cmd.exe", "powershell.exe", "pwsh.exe", "wscript.exe", "cscript.exe",
    "rundll32.exe", "leproc.exe", "lrproc.exe", "javaw.exe", "java.exe", "msedge.exe", "chrome.exe", "dlsitenest.exe",
];
/// 본체가 깊숙이 들어 있는 엔진들: 여기서 위로 올라간다.
const INNER: &[&str] = &["binaries", "win64", "win32", "x64", "x86", "bin", "bin64", "bin32"];

fn file_name(path: &str) -> String {
    norm_path(path).rsplit('\\').next().unwrap_or("").to_string()
}

fn parent(path: &str) -> Option<String> {
    let p = path.trim().replace('/', "\\");
    let p = p.trim_end_matches('\\');
    p.rfind('\\').map(|i| p[..i].to_string())
}

fn steam_appid(target: &str) -> Option<String> {
    let id = target.strip_prefix("steam://rungameid/")?;
    (!id.is_empty() && id.chars().all(|c| c.is_ascii_digit())).then(|| id.to_string())
}

/// 방주 게임 목록의 한 줄에서 오래가는 열쇠를 고른다.
fn key_of(g: &serde_json::Value, folder: &str) -> String {
    let text = |v: &serde_json::Value, k: &str| v.get(k).and_then(|x| x.as_str()).unwrap_or("").trim().to_string();
    if let Some(i) = g.get("info") {
        let (site, id) = (text(i, "site"), text(i, "id"));
        if !id.is_empty() && !site.is_empty() && site != "own" {
            return format!("{site}:{id}");
        }
    }
    let code = text(g, "code");
    if !code.is_empty() {
        return format!("dlsite:{code}");
    }
    let appid = text(g, "steam_appid");
    if !appid.is_empty() {
        return format!("steam:{appid}");
    }
    format!("folder:{}", norm_path(folder))
}

/// 켠 것이 게임이면 어느 폴더를 볼지. `loc` = 실행 파일이나 설치 폴더 ("" = 모름), `target` = 모아가 연 것(steam:// 등),
/// `list` = 방주 `games.list` 를 마지막으로 받은 것, `shared` = 여러 가지가 섞여 있는 폴더들(바탕화면·Program Files·훑는 폴더 …),
/// `windir` = 윈도우 폴더.
pub fn target_for(name: &str, loc: &str, loc_is_dir: bool, target: &str, is_game: bool, list: &serde_json::Value, shared: &[String], windir: &str) -> Option<Target> {
    let appid = steam_appid(target);
    let empty = Vec::new();
    let games = list.get("games").and_then(|g| g.as_array()).unwrap_or(&empty);
    let path_of = |g: &serde_json::Value| g.get("path").and_then(|p| p.as_str()).unwrap_or("").to_string();
    // 방주가 아는 게임: 그 폴더 (겹치면 더 안쪽 것)
    let known = games
        .iter()
        .filter(|g| {
            let p = path_of(g);
            !p.is_empty()
                && (!loc.is_empty() && is_under(loc, &p)
                    || appid.is_some() && g.get("steam_appid").and_then(|v| v.as_str()) == appid.as_deref())
        })
        .max_by_key(|g| norm_path(&path_of(g)).len());
    if let Some(g) = known {
        let folder = path_of(g);
        return Some(Target { game: key_of(g, &folder), name: name.into(), folder, exact: None });
    }
    if !is_game || loc.is_empty() || (!windir.is_empty() && is_under(loc, windir)) {
        return None;
    }
    if !loc_is_dir && STARTERS.contains(&file_name(loc).as_str()) {
        return None;
    }
    let mut folder = if loc_is_dir { loc.trim_end_matches(['\\', '/']).to_string() } else { parent(loc)? };
    while INNER.contains(&file_name(&folder).as_str()) {
        folder = parent(&folder)?;
    }
    let f = norm_path(&folder);
    let mixed = !f.contains('\\') || shared.iter().any(|s| norm_path(s) == f || is_under(s, &folder));
    let game = match &appid {
        Some(id) => format!("steam:{id}"),
        None if mixed => format!("file:{}", norm_path(loc)),
        None => format!("folder:{f}"),
    };
    if mixed && loc_is_dir {
        return None;
    }
    Some(Target { game, name: name.into(), folder, exact: mixed.then(|| norm_path(loc)) })
}

/// 지켜보는 게임 하나.
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Watch {
    pub play: Play,
    #[serde(default)]
    exact: Option<String>,
    /// 한 번이라도 도는 것을 봤다
    pub seen: bool,
    launched: u64,
    last: u64,
    #[serde(default)]
    ms: u64,
    #[serde(skip)]
    missed: u32,
    /// 0.24.0: 플레이 시간을 적지 않는 동안에도 본다 (바탕화면 쉬기 때문에). 이런 것은 어디에도 적거나 보여 주지 않는다
    #[serde(skip)]
    pub quiet: bool,
}

#[derive(Debug, PartialEq)]
pub enum Step {
    Keep,
    /// 막 시작한 것을 봤다 (바로 적어 둔다)
    Started,
    Done(Play),
    /// 안 켜졌거나 1분도 안 했다
    Drop,
}

impl Watch {
    pub fn new(t: Target, app: &str, now: u64) -> Self {
        Watch {
            play: Play { game: t.game, name: t.name, folder: t.folder, app: app.into(), start: now, end: now, secs: 0 },
            exact: t.exact,
            seen: false,
            launched: now,
            last: now,
            ms: 0,
            missed: 0,
            quiet: false,
        }
    }

    pub fn same_place(&self, t: &Target) -> bool {
        norm_path(&self.play.folder) == norm_path(&t.folder) && self.exact == t.exact
    }

    /// 0.24.0: 지금 하는 중인지 (끝났다고 적기 전이라도, 두 번 이어서 안 보이면 아니다)
    pub fn on_now(&self) -> bool {
        self.seen && self.missed < 2
    }

    /// 이 게임의 프로그램이 돌고 있는지. 오류 보고·업데이트 같은 도우미만 남아 있으면 아니다.
    pub fn is_on(&self, running: &[String]) -> bool {
        running.iter().any(|r| match &self.exact {
            Some(e) => norm_path(r) == *e,
            None => is_under(r, &self.play.folder) && !crate::util::is_junk_exe(&file_name(r)),
        })
    }

    pub fn tick(&mut self, now: u64, running: &[String]) -> Step {
        let passed = now.saturating_sub(self.last);
        let slept = passed > EVERY_MS * 3; // 그 사이 PC가 잠들었다 깼다
        self.last = now;
        if self.is_on(running) {
            self.missed = 0;
            let first = !self.seen;
            if first {
                self.seen = true;
                self.play.start = now;
            } else {
                self.ms += if slept { EVERY_MS } else { passed };
            }
            self.play.end = now;
            self.play.secs = self.ms / 1000;
            return if first { Step::Started } else { Step::Keep };
        }
        if !self.seen {
            return if now.saturating_sub(self.launched) > APPEAR_MS { Step::Drop } else { Step::Keep };
        }
        self.missed += 1;
        if self.missed < GONE {
            return Step::Keep;
        }
        self.finish()
    }

    /// 여기서 끝난 것으로.
    pub fn finish(&self) -> Step {
        if self.seen && self.play.secs >= MIN_SECS {
            Step::Done(self.play.clone())
        } else {
            Step::Drop
        }
    }

    /// 모아가 꺼졌다 켜졌을 때 (`playing.json` 에서 읽은 것): 아직 하고 있으면 이어서, 아니면 적어 둔 데까지로 끝낸다.
    pub fn resume(mut self, now: u64, running: &[String]) -> Result<Watch, Step> {
        let gap = now.saturating_sub(self.last);
        if self.seen && gap <= RESUME_MS && self.is_on(running) {
            self.ms += gap;
            self.last = now;
            self.play.end = now;
            self.play.secs = self.ms / 1000;
            return Ok(self);
        }
        Err(self.finish())
    }
}

/// 한 줄 보탠다.
pub fn append(path: &Path, p: &Play) -> Result<(), String> {
    let mut line = serde_json::to_string(p).map_err(|e| e.to_string())?;
    line.push('\n');
    std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(path)
        .and_then(|mut f| f.write_all(line.as_bytes()))
        .map_err(|e| format!("{}: {e}", path.display()))
}

/// 적어 둔 것 모두. 깨진 줄은 건너뛴다.
pub fn read(path: &Path) -> Vec<Play> {
    let Ok(text) = std::fs::read_to_string(path) else { return Vec::new() };
    text.lines().filter_map(|l| serde_json::from_str(l).ok()).collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    const WIN: &str = r"C:\Windows";

    fn t(loc: &str, dir: bool, target: &str, game: bool, list: &serde_json::Value) -> Option<Target> {
        let shared = vec![r"C:\Users\me\Desktop".to_string(), r"D:\Games".to_string(), r"C:\Program Files".to_string()];
        target_for("이름", loc, dir, target, game, list, &shared, WIN)
    }

    #[test]
    fn finds_the_game_folder() {
        let list = json!({ "games": [
            { "path": "F:\\H\\[RJ001] 시험 게임", "code": "RJ001", "steam_appid": "" },
            { "path": "F:\\H\\[RJ001] 시험 게임\\본편", "info": { "site": "dlsite", "id": "RJ002" }, "code": "RJ001" },
            { "path": "E:\\S\\Hades", "steam_appid": "1145360" },
            { "path": "F:\\H\\이름만", "info": { "site": "own", "id": "" }, "code": "" },
        ]});
        // 방주가 아는 게임은 앱으로 분류돼 있어도 게임. 안쪽 폴더가 먼저
        let a = t("F:\\H\\[RJ001] 시험 게임\\Game.exe", false, "F:\\H\\[RJ001] 시험 게임\\Game.exe", false, &list).unwrap();
        assert_eq!((a.game.as_str(), a.exact), ("dlsite:RJ001", None));
        assert_eq!(t("F:\\H\\[RJ001] 시험 게임\\본편\\Game.exe", false, "", true, &list).unwrap().game, "dlsite:RJ002");
        assert_eq!(t("", false, "steam://rungameid/1145360", true, &list).unwrap().folder, "E:\\S\\Hades");
        assert_eq!(t("F:\\H\\이름만\\a.exe", false, "", true, &list).unwrap().game, "folder:f:\\h\\이름만");
        // 방주가 모르는 게임
        let none = json!(null);
        let s = t(r"E:\SteamLibrary\steamapps\common\Celeste", true, "steam://rungameid/504230", true, &none).unwrap();
        assert_eq!((s.game.as_str(), s.folder.as_str()), ("steam:504230", r"E:\SteamLibrary\steamapps\common\Celeste"));
        let u = t(r"D:\Epic\Foo\Binaries\Win64\Foo.exe", false, "com.epicgames.launcher://x", true, &none).unwrap();
        assert_eq!(u.folder, r"D:\Epic\Foo");
        // 섞여 있는 폴더에 바로 있는 것은 그 파일 하나로
        let d = t(r"C:\Users\me\Desktop\작은 게임.exe", false, "", true, &none).unwrap();
        assert_eq!(d.exact.as_deref(), Some(r"c:\users\me\desktop\작은 게임.exe"));
        assert!(t(r"D:\Games\one.exe", false, "", true, &none).unwrap().exact.is_some());
        assert!(t(r"D:\one.exe", false, "", true, &none).unwrap().exact.is_some());
        assert!(t(r"C:\Users\me\x.exe", false, "", true, &none).unwrap().exact.is_some(), "바탕화면이 들어 있는 폴더도");
        assert!(t(r"D:\Games\Foo\Foo.exe", false, "", true, &none).unwrap().exact.is_none());
        // 게임이 아니거나 알 수 없는 것
        assert!(t(r"D:\Tools\a.exe", false, "", false, &none).is_none());
        assert!(t("", false, "shell:AppsFolder\\x", true, &none).is_none());
        assert!(t(r"C:\Windows\System32\cmd.exe", false, "", true, &none).is_none());
        assert!(t(r"C:\Program Files (x86)\Steam\steam.exe", false, "", true, &none).is_none());
    }

    fn watch(folder: &str) -> Watch {
        Watch::new(Target { game: "g".into(), name: "n".into(), folder: folder.into(), exact: None }, "app", 1000)
    }
    fn on() -> Vec<String> {
        vec![r"C:\Windows\explorer.exe".into(), r"d:\GAMES\Foo\bin\foo.exe".into()]
    }

    #[test]
    fn counts_from_first_seen_to_gone() {
        let mut w = watch(r"D:\Games\Foo");
        assert_eq!(w.tick(11_000, &[]), Step::Keep);
        assert_eq!(w.tick(21_000, &on()), Step::Started);
        let mut now = 21_000;
        for _ in 0..12 {
            now += 10_000;
            assert_eq!(w.tick(now, &on()), Step::Keep);
        }
        // 실행기 → 본체로 넘어가는 잠깐
        assert_eq!(w.tick(now + 10_000, &[]), Step::Keep);
        assert_eq!(w.tick(now + 20_000, &on()), Step::Keep);
        now += 20_000;
        // 오류 보고 도우미만 남은 것은 끝난 것
        let left = vec![r"D:\Games\Foo\UnityCrashHandler64.exe".to_string(), r"D:\Games\Foo2\x.exe".to_string()];
        assert_eq!((w.tick(now + 10_000, &left), w.tick(now + 20_000, &left)), (Step::Keep, Step::Keep));
        let Step::Done(p) = w.tick(now + 30_000, &left) else { panic!("끝나야 한다") };
        assert_eq!((p.start, p.end, p.secs), (21_000, now, 130));
    }

    #[test]
    fn sleep_is_not_play_and_short_is_dropped() {
        let mut w = watch(r"D:\Games\Foo");
        w.tick(10_000, &on());
        for i in 2..=8 {
            w.tick(i * 10_000, &on());
        }
        let night = 8 * 3_600_000;
        w.tick(80_000 + night, &on());
        w.tick(90_000 + night, &on());
        assert_eq!(w.play.secs, 90, "잠든 여덟 시간은 빼고");
        let mut s = watch(r"D:\Games\Foo");
        s.tick(10_000, &on());
        s.tick(40_000, &on());
        s.tick(50_000, &[]);
        s.tick(60_000, &[]);
        assert_eq!(s.tick(70_000, &[]), Step::Drop, "1분 미만");
        // 안 켜진 것은 10분 뒤에 그만 본다
        let mut n = watch(r"D:\Games\Foo");
        assert_eq!(n.tick(5 * 60_000, &[]), Step::Keep);
        assert_eq!(n.tick(11 * 60_000, &[]), Step::Drop);
    }

    #[test]
    fn survives_a_restart() {
        let mut w = watch(r"D:\Games\Foo");
        for i in 1..=10 {
            w.tick(i * 10_000, &on());
        }
        let saved: Watch = serde_json::from_str(&serde_json::to_string(&w).unwrap()).unwrap();
        let k = saved.clone().resume(100_000 + 60_000, &on()).expect("아직 하는 중이면 이어서");
        assert_eq!((k.play.start, k.play.secs), (10_000, 150));
        let Err(Step::Done(p)) = saved.clone().resume(100_000 + 60_000, &[]) else { panic!() };
        assert_eq!((p.end, p.secs), (100_000, 90), "꺼져 있으면 적어 둔 데까지");
        let Err(Step::Done(p)) = saved.resume(100_000 + 3 * 3_600_000, &on()) else { panic!() };
        assert_eq!(p.secs, 90, "오래 지났으면 다른 판");
        assert!(matches!(watch("D:\\x\\y").resume(2_000, &[]), Err(Step::Drop)));
    }

    #[test]
    fn file_is_one_line_each() {
        let dir = std::env::temp_dir().join(format!("moa-play-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let f = dir.join("playtime.jsonl");
        let _ = std::fs::remove_file(&f);
        let p = Play { game: "steam:1".into(), name: "시험".into(), folder: "D:\\a".into(), app: "x".into(), start: 1, end: 2, secs: 61 };
        append(&f, &p).unwrap();
        std::fs::OpenOptions::new().append(true).open(&f).unwrap().write_all(b"{broken\n").unwrap();
        append(&f, &p).unwrap();
        assert_eq!(read(&f), vec![p.clone(), p]);
        let _ = std::fs::remove_dir_all(&dir);
    }
}
