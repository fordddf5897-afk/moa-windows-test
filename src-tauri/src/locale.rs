//! 0.7.0: "일본어 환경으로 켜기" — start one game through Locale Emulator (32-bit games) or
//! Locale Remulator (64-bit games). Moa does not touch the game process itself: it only starts the
//! tool the owner put on this PC, with the game as its argument.
//!
//! Why two tools: Locale Emulator swaps the code page tables Windows itself uses, so old games find
//! files with Japanese names, but it only works for 32-bit games. Locale Remulator replaces a list of
//! functions (file names still go through the PC's own code page) but also works for 64-bit games.
//!
//! No Windows API here, so tools/logic-tests can run it on any OS.

use serde::Serialize;
use std::io::{Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};

pub const LE_EXE: &str = "LEProc.exe";
pub const LR_EXE: &str = "LRProc.exe";
/// LRProc wants a 36-character profile id first. An id it does not know = its built-in profile, which is Japanese.
const LR_PROFILE: &str = "00000000-0000-0000-0000-00000000ba17";

/// Where the two tools are ("" = not found). Shown in settings.
#[derive(Debug, Clone, Default, Serialize, PartialEq, Eq)]
#[serde(rename_all = "camelCase")]
pub struct Tools {
    /// LEProc.exe — 32-bit games
    pub emulator: Option<String>,
    /// LRProc.exe — 64-bit games (32-bit too, when there is no emulator)
    pub remulator: Option<String>,
}

/// What to hand to ShellExecute.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Plan {
    pub target: String,
    pub args: String,
    pub work_dir: String,
}

/// 32 or 64 from the exe's header; None = not a Windows program.
pub fn exe_bits(path: &Path) -> Option<u8> {
    let mut f = std::fs::File::open(path).ok()?;
    let mut head = [0u8; 64];
    f.read_exact(&mut head).ok()?;
    if &head[..2] != b"MZ" {
        return None;
    }
    let at = u32::from_le_bytes(head[60..64].try_into().ok()?) as u64;
    f.seek(SeekFrom::Start(at)).ok()?;
    let mut pe = [0u8; 6];
    f.read_exact(&mut pe).ok()?;
    if &pe[..4] != b"PE\0\0" {
        return None;
    }
    match u16::from_le_bytes([pe[4], pe[5]]) {
        0x014c => Some(32),
        0x8664 | 0xaa64 => Some(64),
        _ => None,
    }
}

/// The tool's exe: in the folder the owner picked, else in a folder with "locale" in its name under `base` (C:\AI).
fn find(exe: &str, picked: &str, base: &Path) -> Option<String> {
    let inside = |dir: &Path| -> Option<String> {
        let p = dir.join(exe);
        if p.is_file() {
            return Some(p.to_string_lossy().into_owned());
        }
        // a zip often unpacks into one more folder
        let mut subs: Vec<PathBuf> = std::fs::read_dir(dir).ok()?.flatten().map(|e| e.path()).filter(|p| p.is_dir()).collect();
        subs.sort();
        subs.iter().take(50).map(|d| d.join(exe)).find(|p| p.is_file()).map(|p| p.to_string_lossy().into_owned())
    };
    if !picked.trim().is_empty() {
        return inside(Path::new(picked.trim()));
    }
    let mut dirs: Vec<PathBuf> = std::fs::read_dir(base)
        .ok()?
        .flatten()
        .map(|e| e.path())
        .filter(|p| p.is_dir() && p.file_name().is_some_and(|n| n.to_string_lossy().to_lowercase().contains("locale")))
        .collect();
    dirs.sort();
    dirs.iter().find_map(|d| inside(d))
}

/// `base`: the folder all of the owner's programs live in (the parent of the 방주 folder).
pub fn tools(picked: &str, base: &Path) -> Tools {
    Tools { emulator: find(LE_EXE, picked, base).or_else(|| find(LE_EXE, "", base)), remulator: find(LR_EXE, picked, base).or_else(|| find(LR_EXE, "", base)) }
}

fn parent(path: &str) -> String {
    path.rfind(['\\', '/']).map(|i| path[..i].to_string()).unwrap_or_default()
}

/// How to start `exe` in a Japanese environment. Err = a sentence for the person.
pub fn plan(exe: &str, args: Option<&str>, work_dir: Option<&str>, bits: Option<u8>, t: &Tools) -> Result<Plan, String> {
    let args = args.unwrap_or("").trim();
    let tail = if args.is_empty() { String::new() } else { format!(" {args}") };
    let dir = work_dir.filter(|d| !d.trim().is_empty()).map(str::to_string).unwrap_or_else(|| parent(exe));
    let by_le = |p: &String| Plan { target: p.clone(), args: format!("\"{exe}\"{tail}"), work_dir: dir.clone() };
    let by_lr = |p: &String| Plan { target: p.clone(), args: format!("{LR_PROFILE} \"{exe}\"{tail}"), work_dir: dir.clone() };
    match bits {
        Some(32) => t.emulator.as_ref().map(by_le).or_else(|| t.remulator.as_ref().map(by_lr)).ok_or_else(|| {
            "로캘 에뮬레이터(Locale Emulator)를 찾지 못했어요. 설정 → 일본어 환경에서 LEProc.exe가 든 폴더를 골라 주세요.".into()
        }),
        Some(_) => t.remulator.as_ref().map(by_lr).ok_or_else(|| {
            "64비트 게임이라 로캘 리뮬레이터(Locale Remulator)가 필요해요. 설정 → 일본어 환경에서 LRProc.exe가 든 폴더를 골라 주세요.".into()
        }),
        None => Err("실행 파일(exe)이 아니라서 일본어 환경으로 켤 수 없어요.".into()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn tmp(name: &str) -> PathBuf {
        let d = std::env::temp_dir().join(format!("moa-locale-{}-{name}", std::process::id()));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(&d).unwrap();
        d
    }

    fn fake_exe(p: &Path, machine: u16) {
        let mut b = vec![0u8; 0x90];
        b[..2].copy_from_slice(b"MZ");
        b[60..64].copy_from_slice(&0x80u32.to_le_bytes());
        b[0x80..0x84].copy_from_slice(b"PE\0\0");
        b[0x84..0x86].copy_from_slice(&machine.to_le_bytes());
        std::fs::write(p, b).unwrap();
    }

    #[test]
    fn reads_32_or_64_from_the_exe() {
        let d = tmp("bits");
        for (m, want) in [(0x014c, Some(32)), (0x8664, Some(64)), (0x1234, None)] {
            fake_exe(&d.join("g.exe"), m);
            assert_eq!(exe_bits(&d.join("g.exe")), want);
        }
        std::fs::write(d.join("a.bat"), "@echo off").unwrap();
        std::fs::write(d.join("cut.exe"), b"MZ").unwrap();
        assert_eq!(exe_bits(&d.join("a.bat")), None);
        assert_eq!(exe_bits(&d.join("cut.exe")), None);
        assert_eq!(exe_bits(&d.join("없음.exe")), None);
        let _ = std::fs::remove_dir_all(d);
    }

    #[test]
    fn finds_the_tools_under_the_program_folder() {
        let d = tmp("find");
        assert_eq!(tools("", &d), Tools::default());
        std::fs::create_dir_all(d.join("Locale_Emulator").join("Locale Emulator 2.5")).unwrap();
        std::fs::create_dir_all(d.join("Other")).unwrap();
        std::fs::write(d.join("Other").join(LR_EXE), "x").unwrap(); // not a "locale" folder → not picked up by itself
        std::fs::write(d.join("Locale_Emulator").join("Locale Emulator 2.5").join(LE_EXE), "x").unwrap();
        let t = tools("", &d);
        assert!(t.emulator.as_ref().unwrap().ends_with(LE_EXE) && t.remulator.is_none());
        // the folder the owner picked; the other tool is still found by itself
        let t = tools(&d.join("Other").to_string_lossy(), &d);
        assert!(t.remulator.as_ref().unwrap().contains("Other") && t.emulator.is_some());
        let _ = std::fs::remove_dir_all(d);
    }

    #[test]
    fn picks_the_tool_that_fits_the_game() {
        let le = Tools { emulator: Some(r"C:\AI\Locale_Emulator\LEProc.exe".into()), remulator: None };
        let lr = Tools { emulator: None, remulator: Some(r"C:\AI\Locale_Remulator\LRProc.exe".into()) };
        let both = Tools { emulator: le.emulator.clone(), remulator: lr.remulator.clone() };
        let exe = r"D:\게임\勇者の夏 v1.0\game.exe";
        let p = plan(exe, None, None, Some(32), &both).unwrap();
        assert_eq!(p.target, r"C:\AI\Locale_Emulator\LEProc.exe");
        assert_eq!(p.args, format!("\"{exe}\""));
        assert_eq!(p.work_dir, r"D:\게임\勇者の夏 v1.0");
        let p = plan(exe, Some(" -window "), Some(r"D:\w"), Some(64), &both).unwrap();
        assert_eq!(p.target, r"C:\AI\Locale_Remulator\LRProc.exe");
        assert_eq!(p.args, format!("{LR_PROFILE} \"{exe}\" -window"));
        assert_eq!(p.work_dir, r"D:\w");
        assert_eq!(LR_PROFILE.len(), 36);
        // one tool only
        assert!(plan(exe, None, None, Some(32), &lr).unwrap().target.ends_with(LR_EXE));
        assert!(plan(exe, None, None, Some(64), &le).unwrap_err().contains("64비트"));
        assert!(plan(exe, None, None, Some(32), &Tools::default()).unwrap_err().contains("LEProc.exe"));
        assert!(plan(r"D:\a.bat", None, None, None, &both).is_err());
    }
}
