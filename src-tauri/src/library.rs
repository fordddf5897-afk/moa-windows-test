//! The in-memory app list: scanned entries + manual entries + what the user
//! did to them (pins, names, categories, launch counts).

use crate::models::{AppView, BangjuGame, DataFile, FoundEntry, Kind, LibrarySnapshot, Source, UserState};
use crate::util::{now_ms, stable_id};
use std::path::Path;

/// "New" badge lasts this long after an app first appears (unless launched).
const NEW_BADGE_MS: u64 = 3 * 24 * 60 * 60 * 1000;

#[derive(Default)]
pub struct Library {
    /// Result of the last scan (rebuilt every scan, cached in cache.json).
    pub scanned: Vec<FoundEntry>,
    /// Saved user data (data.json).
    pub data: DataFile,
}

impl Library {
    pub fn all_entries(&self) -> impl Iterator<Item = &FoundEntry> {
        self.scanned.iter().chain(self.data.manual_entries.iter())
    }

    pub fn find(&self, id: &str) -> Option<&FoundEntry> {
        self.all_entries().find(|e| e.id == id)
    }

    pub fn state(&self, id: &str) -> Option<&UserState> {
        self.data.user_state.get(id)
    }

    pub fn state_mut(&mut self, id: &str) -> &mut UserState {
        self.data.user_state.entry(id.to_string()).or_default()
    }

    /// Replace scanned entries with a fresh scan, keeping user state.
    pub fn apply_scan(&mut self, found: Vec<FoundEntry>) {
        let first_run = self.data.last_scan == 0;
        let now = now_ms();
        for e in &found {
            let st = self.data.user_state.entry(e.id.clone()).or_default();
            if st.first_seen == 0 {
                // On the very first run everything is "old" (no badge flood).
                st.first_seen = if first_run { 1 } else { now };
            }
        }
        // Forget state of apps that disappeared and have nothing worth keeping.
        let present: std::collections::HashSet<&str> = found
            .iter()
            .map(|e| e.id.as_str())
            .chain(self.data.manual_entries.iter().map(|e| e.id.as_str()))
            .collect();
        self.data
            .user_state
            .retain(|id, st| present.contains(id.as_str()) || !st.is_trivial());
        self.scanned = found;
        self.data.last_scan = now;
    }

    /// Add entries the user picked (watch folder / drag and drop).
    /// If the program is already in the list, it is pinned (when `pin`)
    /// instead of added twice. Returns how many were added or pinned.
    pub fn add_manual(&mut self, entries: Vec<FoundEntry>, pin: bool) -> usize {
        let now = now_ms();
        let mut added = 0;
        let mut next_pin = self.max_pin_order() + 1;
        for e in entries {
            let existing = self
                .all_entries()
                .find(|x| {
                    x.id == e.id
                        || (e.dedup_key.is_some()
                            && (x.location.as_deref().map(str::to_lowercase) == e.dedup_key
                                || Some(x.target.to_lowercase()) == e.dedup_key))
                })
                .map(|x| x.id.clone());
            if let Some(id) = existing {
                if pin {
                    let st = self.state_mut(&id);
                    if !st.pinned {
                        st.pinned = true;
                        st.pin_order = next_pin;
                        st.hidden = false;
                        next_pin += 1;
                        added += 1;
                    }
                }
                continue;
            }
            let st = self.state_mut(&e.id);
            st.first_seen = now;
            if pin {
                st.pinned = true;
                st.pin_order = next_pin;
                next_pin += 1;
            }
            self.data.manual_entries.push(e);
            added += 1;
        }
        added
    }

    /// 0.4.0: put the games 방주 found into 게임 (방주 1.5.0 `games.list`, 사용자 결정 12-20 ⑥).
    /// - one line per program: a game Moa already has (an entry whose file or shortcut target is inside
    ///   the game folder, or the same Steam game) is not added again
    /// - Steam-installed games are left to the Steam line
    /// - a game the person removed is never added again (`bangju_dismissed`)
    /// - lines Moa added earlier follow 방주 (new exe, new name); see `drop_bangju_gone` for the ones that go
    /// Returns (added, changed).
    pub fn sync_bangju(&mut self, games: &[BangjuGame], scope: &BangjuScope) -> (usize, usize) {
        let mut added = 0;
        let seen: std::collections::HashSet<String> =
            games.iter().map(|g| norm_path(&g.path)).filter(|f| !f.is_empty()).map(|f| stable_id("bangju", &f)).collect();
        // first, so a line about to go does not count as "already there" for its new folder
        let mut changed = self.drop_bangju_gone(&seen, scope);
        for g in games {
            let folder = norm_path(&g.path);
            if folder.is_empty() || g.exe.trim().is_empty() {
                continue;
            }
            let id = stable_id("bangju", &folder);
            if self.data.bangju_dismissed.contains(&id) {
                continue;
            }
            let exe = g.exe.trim().to_string();
            let dir = exe.rfind(['\\', '/']).map(|i| exe[..i].to_string()).filter(|d| !d.is_empty());
            if let Some(e) = self.data.manual_entries.iter_mut().find(|e| e.id == id) {
                if e.target != exe || (!g.name.is_empty() && e.name != g.name) {
                    e.target = exe.clone();
                    e.location = Some(exe.clone());
                    e.icon_source = Some(exe.clone());
                    e.work_dir = dir;
                    e.dedup_key = Some(exe.to_lowercase());
                    if !g.name.is_empty() {
                        e.name = g.name.clone();
                    }
                    changed += 1;
                }
                continue;
            }
            if g.steam_managed {
                continue;
            }
            let steam = (!g.steam_appid.is_empty()).then(|| format!("steam://rungameid/{}", g.steam_appid));
            let known = self.all_entries().any(|x| {
                is_under(&x.target, &folder)
                    || x.location.as_deref().is_some_and(|l| is_under(l, &folder))
                    || steam.as_deref().is_some_and(|s| x.target.eq_ignore_ascii_case(s))
            });
            if known {
                continue;
            }
            let name = if g.name.trim().is_empty() {
                let p = g.path.trim().trim_end_matches(['\\', '/']);
                p.rsplit(['\\', '/']).next().unwrap_or(p).to_string()
            } else {
                g.name.trim().to_string()
            };
            self.data.manual_entries.push(FoundEntry {
                id: id.clone(),
                name,
                source: Source::Folder,
                kind: Kind::Game,
                target: exe.clone(),
                args: None,
                // Many games only find their data files when started from their own folder.
                work_dir: dir,
                location: Some(exe.clone()),
                icon_source: Some(exe.clone()),
                icon_image: None,
                dedup_key: Some(exe.to_lowercase()),
                installed: 0,
            });
            // "was already there": no 새로 설치됨 badge flood when 방주's list first arrives
            self.state_mut(&id).first_seen = 1;
            self.data.bangju_games.push(id);
            added += 1;
        }
        (added, changed)
    }

    /// Lines Moa added from 방주 that 방주 does not list any more. A line goes when
    /// - the person said 게임이 아니에요 in 방주 or Moa (`not_games`), or
    /// - its exe is gone (deleted with [게임 지우기]) while its drive is there, or
    /// - 0.4.1: 방주 looked in that folder and no longer takes it for a game (LibreHardwareMonitor, ffmpeg, …),
    ///   unless the person pinned, renamed or sorted the line.
    /// Pins and names stay in user_state, so a line that comes back is the same as before.
    fn drop_bangju_gone(&mut self, seen: &std::collections::HashSet<String>, scope: &BangjuScope) -> usize {
        let gone: Vec<String> = self
            .data
            .manual_entries
            .iter()
            .filter(|e| self.data.bangju_games.contains(&e.id) && !seen.contains(&e.id))
            .filter(|e| {
                if scope.not_games.iter().any(|f| is_under(&e.target, &norm_path(f))) {
                    return true;
                }
                if !std::path::Path::new(&e.target).exists() {
                    return scope.archives_here && drive_present(&e.target);
                }
                let touched = self.data.user_state.get(&e.id).is_some_and(|s| {
                    s.pinned || s.custom_name.is_some() || !s.categories.is_empty() || s.kind_override.is_some()
                });
                !touched && scope.roots.iter().any(|r| is_under(&e.target, &norm_path(r)))
            })
            .map(|e| e.id.clone())
            .collect();
        for id in &gone {
            self.data.manual_entries.retain(|e| &e.id != id);
            self.data.bangju_games.retain(|x| x != id);
        }
        gone.len()
    }

    pub fn remove_manual(&mut self, id: &str) -> bool {
        if self.data.bangju_games.iter().any(|x| x == id) {
            // the person took a 방주 game out: remember it so the next sync does not bring it back
            self.data.bangju_games.retain(|x| x != id);
            if !self.data.bangju_dismissed.iter().any(|x| x == id) {
                self.data.bangju_dismissed.push(id.to_string());
            }
        }
        let before = self.data.manual_entries.len();
        self.data.manual_entries.retain(|e| e.id != id);
        self.data.user_state.remove(id);
        before != self.data.manual_entries.len()
    }

    pub fn max_pin_order(&self) -> i64 {
        self.data
            .user_state
            .values()
            .filter(|s| s.pinned)
            .map(|s| s.pin_order)
            .max()
            .unwrap_or(0)
    }

    /// Lowercased paths of everything already in the list (for folder dialogs).
    pub fn known_paths(&self) -> std::collections::HashSet<String> {
        self.all_entries()
            .flat_map(|e| [Some(e.target.to_lowercase()), e.location.as_ref().map(|l| l.to_lowercase())])
            .flatten()
            .collect()
    }

    pub fn snapshot(&self, icons_dir: &Path, scanning: bool) -> LibrarySnapshot {
        let now = now_ms();
        let empty = UserState::default();
        let apps = self
            .all_entries()
            .map(|e| {
                let st = self.data.user_state.get(&e.id).unwrap_or(&empty);
                let kind = st.kind_override.unwrap_or(e.kind);
                AppView {
                    id: e.id.clone(),
                    name: st.custom_name.clone().unwrap_or_else(|| e.name.clone()),
                    original_name: e.name.clone(),
                    source: e.source,
                    kind,
                    target: e.target.clone(),
                    location: e.location.clone(),
                    icon: icon_path(icons_dir, &e.id),
                    pinned: st.pinned,
                    pin_order: st.pin_order,
                    hidden: st.hidden,
                    categories: st.categories.clone(),
                    launch_count: st.launch_count,
                    last_launched: st.last_launched,
                    installed: if e.installed > 0 {
                        e.installed
                    } else if st.first_seen > 1 {
                        st.first_seen
                    } else {
                        0
                    },
                    is_new: st.first_seen > 1
                        && st.launch_count == 0
                        && now.saturating_sub(st.first_seen) < NEW_BADGE_MS,
                    removable: matches!(e.source, Source::Manual | Source::Folder),
                    from_bangju: self.data.bangju_games.contains(&e.id),
                    japanese: st.japanese,
                }
            })
            .collect();
        LibrarySnapshot {
            apps,
            categories: self.data.categories.clone(),
            scanning,
            last_scan: self.data.last_scan,
        }
    }
}

/// 0.4.0: 방주 `games.list` result → the games (rows without a folder are skipped).
/// What 방주's list covers, to tell "방주 no longer takes it for a game" from "방주 could not look" (0.4.1).
#[derive(Debug, Clone, Default)]
pub struct BangjuScope {
    /// folders 방주 has looked through and that are there now (an unplugged drive is left out)
    pub roots: Vec<String>,
    /// folders the person marked 게임이 아니에요
    pub not_games: Vec<String>,
    /// the folder with the archives can be read (or none is chosen)
    pub archives_here: bool,
}

pub fn bangju_scope_from(list: &serde_json::Value) -> BangjuScope {
    let texts = |k: &str| -> Vec<String> {
        list.get(k)
            .and_then(|v| v.as_array())
            .map(|a| a.iter().filter_map(|x| x.as_str()).filter(|x| !x.trim().is_empty()).map(str::to_string).collect())
            .unwrap_or_default()
    };
    // an empty list says nothing about what is a game (방주's memory was cleared, or it has not looked yet)
    let looked = list.get("scanned").is_some_and(|v| v.is_string())
        && list.get("games").and_then(|v| v.as_array()).is_some_and(|a| !a.is_empty());
    let archives = list.get("archive_dir").and_then(|v| v.as_str()).unwrap_or("");
    BangjuScope {
        roots: if looked { texts("roots").into_iter().filter(|r| Path::new(r).is_dir()).collect() } else { Vec::new() },
        not_games: texts("not_games"),
        archives_here: archives.is_empty() || Path::new(archives).is_dir(),
    }
}

/// Whether the drive of this path is there ("F:\\Games\\x.exe" → F:\\).
fn drive_present(path: &str) -> bool {
    match path.find(['\\', '/']) {
        Some(i) => Path::new(&path[..=i]).exists(),
        None => true,
    }
}

pub fn bangju_games_from(list: &serde_json::Value) -> Vec<BangjuGame> {
    let text = |r: &serde_json::Value, k: &str| r.get(k).and_then(|v| v.as_str()).unwrap_or("").to_string();
    list.get("games")
        .and_then(|g| g.as_array())
        .map(|rows| {
            rows.iter()
                .map(|r| BangjuGame {
                    path: text(r, "path"),
                    name: text(r, "name"),
                    exe: text(r, "exe"),
                    steam_appid: text(r, "steam_appid"),
                    steam_managed: r.get("steam_managed").and_then(|v| v.as_bool()).unwrap_or(false),
                })
                .filter(|g| !g.path.trim().is_empty())
                .collect()
        })
        .unwrap_or_default()
}

/// Lowercase, `\` separators, no trailing separator (Windows paths compare like this).
pub fn norm_path(p: &str) -> String {
    p.trim().replace('/', "\\").trim_end_matches('\\').to_lowercase()
}

/// `path` is `folder` itself or inside it (both any case / separator).
pub fn is_under(path: &str, folder: &str) -> bool {
    let p = norm_path(path);
    let f = norm_path(folder);
    !f.is_empty() && (p == f || p.starts_with(&format!("{f}\\")))
}

/// Icons are cached as `<id>.png` (extracted) or `<id>.jpg` (copied from Steam).
pub fn icon_path(icons_dir: &Path, id: &str) -> Option<String> {
    for ext in ["png", "jpg"] {
        let p = icons_dir.join(format!("{id}.{ext}"));
        if p.is_file() {
            return Some(p.to_string_lossy().to_string());
        }
    }
    None
}

#[allow(dead_code)]
pub fn kind_label(k: Kind) -> &'static str {
    match k {
        Kind::App => "app",
        Kind::Game => "game",
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn entry(id: &str) -> FoundEntry {
        FoundEntry {
            id: id.into(),
            name: id.into(),
            source: Source::StartMenu,
            kind: Kind::App,
            target: format!("C:/{id}.lnk"),
            args: None,
            work_dir: None,
            location: None,
            icon_source: None,
            icon_image: None,
            dedup_key: None,
            installed: 0,
        }
    }

    #[test]
    fn first_scan_has_no_new_badges_later_scans_do() {
        let mut lib = Library::default();
        lib.apply_scan(vec![entry("a")]);
        let snap = lib.snapshot(Path::new("/nonexistent"), false);
        assert!(!snap.apps[0].is_new);

        lib.apply_scan(vec![entry("a"), entry("b")]);
        let snap = lib.snapshot(Path::new("/nonexistent"), false);
        let b = snap.apps.iter().find(|a| a.id == "b").unwrap();
        assert!(b.is_new);
    }

    #[test]
    fn user_state_survives_rescan() {
        let mut lib = Library::default();
        lib.apply_scan(vec![entry("a")]);
        lib.state_mut("a").pinned = true;
        lib.apply_scan(vec![]);
        lib.apply_scan(vec![entry("a")]);
        assert!(lib.data.user_state["a"].pinned);
    }
}

#[cfg(test)]
mod manual_tests {
    use super::*;

    #[test]
    fn dropping_a_known_program_pins_it_instead_of_duplicating() {
        let mut lib = Library::default();
        let mut scanned = FoundEntry {
            id: "scanned".into(),
            name: "Chrome".into(),
            source: Source::StartMenu,
            kind: Kind::App,
            target: "C:/menu/Chrome.lnk".into(),
            args: None,
            work_dir: None,
            location: Some("C:/Program Files/Chrome/chrome.exe".into()),
            icon_source: None,
            icon_image: None,
            dedup_key: None,
            installed: 0,
        };
        lib.apply_scan(vec![scanned.clone()]);
        scanned.id = "dropped".into();
        scanned.source = Source::Manual;
        scanned.dedup_key = Some("c:/program files/chrome/chrome.exe".into());
        assert_eq!(lib.add_manual(vec![scanned], true), 1);
        assert!(lib.data.manual_entries.is_empty());
        assert!(lib.data.user_state["scanned"].pinned);
    }
}

#[cfg(test)]
mod bangju_tests {
    use super::*;

    fn g(path: &str, exe: &str) -> BangjuGame {
        BangjuGame { path: path.into(), name: "용사 이야기".into(), exe: exe.into(), ..Default::default() }
    }

    fn folder_entry(id: &str, target: &str) -> FoundEntry {
        FoundEntry {
            id: id.into(),
            name: id.into(),
            source: Source::Folder,
            kind: Kind::Game,
            target: target.into(),
            args: None,
            work_dir: None,
            location: Some(target.into()),
            icon_source: None,
            icon_image: None,
            dedup_key: Some(target.to_lowercase()),
            installed: 0,
        }
    }

    #[test]
    fn adds_bangju_games_once_and_skips_known_ones() {
        let mut lib = Library::default();
        // Moa already has this game (another exe inside the same folder, other case/separators)
        lib.data.manual_entries.push(folder_entry("mine", "D:/Games/Known/bin/Play.exe"));
        let list = vec![
            g("D:\\Games\\용사 이야기", "D:\\Games\\용사 이야기\\Game.exe"),
            g("d:\\games\\known", "D:\\Games\\Known\\Launcher.exe"),
            BangjuGame { steam_managed: true, ..g("C:\\Steam\\steamapps\\common\\X", "C:\\Steam\\steamapps\\common\\X\\x.exe") },
            g("D:\\Games\\no exe", ""),
        ];
        assert_eq!(lib.sync_bangju(&list, &here()), (1, 0));
        assert_eq!(lib.sync_bangju(&list, &here()), (0, 0), "두 번 넣지 않는다");
        let added: Vec<_> = lib.data.manual_entries.iter().filter(|e| e.id != "mine").collect();
        assert_eq!(added.len(), 1);
        let e = added[0];
        assert_eq!((e.kind, e.source, e.target.as_str()), (Kind::Game, Source::Folder, "D:\\Games\\용사 이야기\\Game.exe"));
        assert_eq!(e.work_dir.as_deref(), Some("D:\\Games\\용사 이야기"));
        let snap = lib.snapshot(Path::new("/nonexistent"), false);
        let v = snap.apps.iter().find(|a| a.id == e.id).unwrap();
        assert!(v.from_bangju && v.removable && !v.is_new);
        // 방주가 실행 파일을 바꾸면 따라간다
        let moved = vec![g("D:\\Games\\용사 이야기", "D:\\Games\\용사 이야기\\nw.exe")];
        assert_eq!(lib.sync_bangju(&moved, &here()), (0, 1));
        assert!(lib.data.manual_entries.iter().any(|x| x.target.ends_with("nw.exe")));
    }

    /// Real folders, so "the exe is there / gone" is real too.
    fn disk(name: &str, games: &[&str]) -> (std::path::PathBuf, Vec<BangjuGame>) {
        let root = std::env::temp_dir().join(format!("moa-sync-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&root);
        let list = games
            .iter()
            .map(|n| {
                let d = root.join(n);
                std::fs::create_dir_all(&d).unwrap();
                std::fs::write(d.join("a.exe"), b"x").unwrap();
                BangjuGame { name: n.to_string(), ..g(&d.to_string_lossy(), &d.join("a.exe").to_string_lossy()) }
            })
            .collect();
        (root, list)
    }

    fn names(lib: &Library) -> Vec<String> {
        lib.data.manual_entries.iter().map(|e| e.name.clone()).collect()
    }

    fn here() -> BangjuScope {
        BangjuScope { archives_here: true, ..Default::default() }
    }

    #[test]
    fn removed_games_stay_removed_and_gone_games_drop() {
        let (root, list) = disk("gone", &["A", "B"]);
        let mut lib = Library::default();
        assert_eq!(lib.sync_bangju(&list, &here()), (2, 0));
        let a = lib.data.manual_entries.iter().find(|e| e.name == "A").unwrap().id.clone();
        assert!(lib.remove_manual(&a));
        assert_eq!(lib.sync_bangju(&list, &here()), (0, 0), "지운 것은 다시 안 넣는다");
        assert!(lib.data.bangju_dismissed.contains(&a));
        // B 가 방주 목록에서 빠지고 실행 파일도 없다 → 줄을 뺀다. 압축본 드라이브가 빠져 있으면 기다린다
        std::fs::remove_dir_all(root.join("B")).unwrap();
        assert_eq!(lib.sync_bangju(&list[..1], &BangjuScope::default()), (0, 0));
        assert_eq!(lib.sync_bangju(&list[..1], &here()), (0, 1));
        assert!(lib.data.manual_entries.is_empty() && lib.data.bangju_games.is_empty());
        let _ = std::fs::remove_dir_all(root);
    }

    #[test]
    fn lines_that_are_not_games_any_more_drop() {
        let (root, list) = disk("tools", &["게임", "도구", "고정한 도구", "이름 바꾼 도구"]);
        let mut lib = Library::default();
        assert_eq!(lib.sync_bangju(&list, &here()), (4, 0));
        let id = |lib: &Library, n: &str| lib.data.manual_entries.iter().find(|e| e.name == n).unwrap().id.clone();
        let (pin, named, tool) = (id(&lib, "고정한 도구"), id(&lib, "이름 바꾼 도구"), id(&lib, "도구"));
        lib.state_mut(&pin).pinned = true;
        lib.state_mut(&named).custom_name = Some("내 도구".into());
        lib.state_mut(&tool).launch_count = 3;
        // 방주가 그 폴더를 살펴보지 않았으면 (찾은 폴더가 다르면) 그대로
        assert_eq!(lib.sync_bangju(&list[..1], &here()), (0, 0));
        let looked = BangjuScope { roots: vec![root.to_string_lossy().into_owned()], ..here() };
        assert_eq!(lib.sync_bangju(&list[..1], &looked), (0, 1));
        assert_eq!(names(&lib), ["게임", "고정한 도구", "이름 바꾼 도구"], "사용자가 손댄 줄은 남긴다");
        assert!(!lib.data.bangju_dismissed.contains(&tool), "방주에서 '게임이에요' 하면 다시 들어온다");
        assert_eq!(lib.sync_bangju(&list, &looked), (1, 0));
        assert_eq!(lib.state_mut(&tool).launch_count, 3);
        // 사람이 '게임이 아니에요' 한 것은 고정했어도 뺀다
        let no = BangjuScope { not_games: vec![list[2].path.clone()], ..here() };
        assert_eq!(lib.sync_bangju(&[list[0].clone(), list[1].clone(), list[3].clone()], &no), (0, 1));
        assert_eq!(names(&lib), ["게임", "이름 바꾼 도구", "도구"]);
        let _ = std::fs::remove_dir_all(root);
    }

    #[test]
    fn unplugged_drive_keeps_lines_and_scope_is_careful() {
        let mut lib = Library::default();
        let list = vec![g("Q:\\없는 드라이브\\A", "Q:\\없는 드라이브\\A\\a.exe")];
        assert_eq!(lib.sync_bangju(&list, &here()), (1, 0));
        assert_eq!(lib.sync_bangju(&[], &here()), (0, 0), "드라이브가 빠져 있으면 줄을 지우지 않는다");
        let tmp = std::env::temp_dir().to_string_lossy().into_owned();
        let v = serde_json::json!({ "games": [{"path": "x"}], "scanned": "2026-12-22T10:00:00", "roots": [tmp, "Q:\\없음"],
            "archive_dir": "Q:\\압축본", "not_games": ["D:\\도구"] });
        let s = bangju_scope_from(&v);
        assert_eq!((s.roots.len(), s.not_games.len(), s.archives_here), (1, 1, false));
        assert!(bangju_scope_from(&serde_json::json!({ "games": [], "scanned": "x", "roots": [tmp] })).roots.is_empty());
        let s = bangju_scope_from(&serde_json::json!({ "games": [{"path": "x"}], "scanned": null, "roots": [tmp] }));
        assert!(s.roots.is_empty() && s.archives_here);
    }

    #[test]
    fn same_steam_game_is_not_added() {
        let mut lib = Library::default();
        lib.apply_scan(vec![FoundEntry {
            id: "s".into(),
            name: "Hades".into(),
            source: Source::Steam,
            kind: Kind::Game,
            target: "steam://rungameid/1145360".into(),
            args: None,
            work_dir: None,
            location: None,
            icon_source: None,
            icon_image: None,
            dedup_key: None,
            installed: 0,
        }]);
        let list = vec![BangjuGame { steam_appid: "1145360".into(), ..g("E:\\Hades", "E:\\Hades\\Hades.exe") }];
        assert_eq!(lib.sync_bangju(&list, &here()), (0, 0));
        assert!(is_under("e:/hades/x.exe", "E:\\Hades\\") && !is_under("E:\\Hades2\\x.exe", "E:\\Hades"));
    }
}
