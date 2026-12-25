//! Small helpers with no Windows API calls (safe to unit-test anywhere).

use std::path::Path;
use std::time::{SystemTime, UNIX_EPOCH};

pub fn now_ms() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_millis() as u64)
        .unwrap_or(0)
}

/// When a file or folder was created (unix ms), 0 if unknown. Used as the
/// "installed on" date: installers create the shortcut / game folder / exe.
pub fn file_created_ms(path: &Path) -> u64 {
    std::fs::metadata(path)
        .and_then(|m| m.created())
        .ok()
        .and_then(|t| t.duration_since(UNIX_EPOCH).ok())
        .map(|d| d.as_millis() as u64)
        .unwrap_or(0)
}

/// Stable id from a source name and a key (path, URI, app id...).
/// FNV-1a 64-bit, so the same app keeps the same id across runs.
pub fn stable_id(source: &str, key: &str) -> String {
    let mut hash: u64 = 0xcbf29ce484222325;
    for b in source
        .bytes()
        .chain(std::iter::once(b'|'))
        .chain(key.to_lowercase().bytes())
    {
        hash ^= b as u64;
        hash = hash.wrapping_mul(0x100000001b3);
    }
    format!("{hash:016x}")
}

/// Lowercase, keep only letters/digits (Hangul included). Used for name-based de-duplication.
pub fn normalize_name(name: &str) -> String {
    name.to_lowercase()
        .chars()
        .filter(|c| c.is_alphanumeric())
        .collect()
}

/// A plain web page address: `https://host/...` with no spaces, quotes or control characters.
/// Anything else (file paths, `file:`, `steam:`, `ms-settings:` ...) is not opened as a page.
pub fn is_web_address(url: &str) -> bool {
    let Some(rest) = url.strip_prefix("https://") else { return false };
    let host = rest.split(['/', '?', '#']).next().unwrap_or("");
    url.len() <= 2000
        && host.contains('.')
        && host.chars().all(|c| c.is_ascii_alphanumeric() || c == '.' || c == '-')
        && !url.chars().any(|c| c.is_control() || c.is_whitespace() || matches!(c, '"' | '<' | '>' | '\\' | '`'))
}

/// "%EC%82%AC%EC%A7%84.jpg" → "사진.jpg". Err = not proper text.
pub fn percent_decode(s: &str) -> Result<String, ()> {
    let b = s.as_bytes();
    let mut out = Vec::with_capacity(b.len());
    let mut i = 0;
    while i < b.len() {
        if b[i] == b'%' {
            let h = b.get(i + 1..i + 3).and_then(|h| std::str::from_utf8(h).ok()).filter(|h| h.bytes().all(|c| c.is_ascii_hexdigit())).ok_or(())?;
            out.push(u8::from_str_radix(h, 16).map_err(|_| ())?);
            i += 3;
        } else {
            out.push(b[i]);
            i += 1;
        }
    }
    String::from_utf8(out).map_err(|_| ())
}

/// 0.9.0: file kinds that only open in a viewer or player (용량 보기의 [열기]).
/// A list of what may open, not of what may not: scripts, programs, installers, shortcuts and
/// office files (macros) are shown in Explorer instead. Same list as `src/lib/viewable.ts`.
pub fn is_viewable(path: &str) -> bool {
    const VIEW: &[&str] = &[
        "mp4", "mkv", "avi", "mov", "wmv", "webm", "m4v", "ts", "m2ts", "mts", "flv", "mpg", "mpeg", "3gp", "ogv", "vob", "rmvb", // 동영상
        "jpg", "jpeg", "jfif", "png", "gif", "webp", "bmp", "tif", "tiff", "heic", "heif", "avif", // 이미지
        "dng", "cr2", "cr3", "nef", "arw", "orf", "rw2", "raf", // 카메라 원본 (0.17.0)
        "mp3", "flac", "wav", "m4a", "ogg", "opus", "aac", "wma", "ape", "aif", "aiff", // 소리
        "zip", "7z", "rar", "tar", "gz", "bz2", "xz", "alz", "egg", // 압축 (안을 보기만)
        "pdf", "txt", "log", "md", "csv", "srt", "smi", "ass", "epub", // 글
    ];
    let name = path.rsplit(['\\', '/']).next().unwrap_or("");
    // "movie.mp4 " or "movie.mp4." is not the same file to Windows: refuse odd endings
    match name.rsplit_once('.') {
        Some((stem, ext)) if !stem.is_empty() => VIEW.contains(&ext.to_ascii_lowercase().as_str()),
        _ => false,
    }
}

/// 0.8.0: what Windows opens to uninstall something 방주 cannot remove itself ('컴퓨터에서 지우기…').
/// - steam: Steam's own uninstall window for that game (digits only, so the address cannot carry anything else)
/// - epic: the Epic Games Launcher (its library has 제거)
/// - store: Windows 설정 → 설치된 앱
pub fn uninstall_page(store: &str, appid: &str) -> Option<String> {
    match store {
        "steam" => (!appid.is_empty() && appid.len() <= 20 && appid.chars().all(|c| c.is_ascii_digit()))
            .then(|| format!("steam://uninstall/{appid}")),
        "epic" => Some("com.epicgames.launcher://".into()),
        "store" => Some("ms-settings:appsfeatures".into()),
        _ => None,
    }
}

pub fn file_stem(path: &Path) -> String {
    path.file_stem()
        .map(|s| s.to_string_lossy().to_string())
        .unwrap_or_default()
}

pub fn ext_lower(path: &Path) -> String {
    path.extension()
        .map(|s| s.to_string_lossy().to_lowercase())
        .unwrap_or_default()
}

/// Read the `URL=` line of an Internet Shortcut (.url) file.
pub fn read_url_shortcut(path: &Path) -> Option<String> {
    let bytes = std::fs::read(path).ok()?;
    let text = String::from_utf8_lossy(&bytes);
    text.lines()
        .map(str::trim)
        .find(|l| l.len() > 4 && l[..4].eq_ignore_ascii_case("url="))
        .map(|l| l[4..].trim().to_string())
        .filter(|u| !u.is_empty())
}

/// Start Menu / Desktop shortcut names that are not real programs.
pub fn is_junk_shortcut_name(name: &str) -> bool {
    let n = name.to_lowercase();
    const WORDS: &[&str] = &[
        "uninstall", "uninst", "제거", "삭제", "readme", "read me", "help", "도움말",
        "documentation", "manual", "설명서", "license", "라이선스", "website", "web site",
        "homepage", "홈페이지", "웹사이트", "release notes", "changelog", "what's new",
        "faq", "support", "고객지원", "on the web", "visit ",
    ];
    WORDS.iter().any(|w| n.contains(w))
}

/// File types that are documents, not programs.
pub fn is_document_ext(ext: &str) -> bool {
    matches!(
        ext,
        "txt" | "pdf" | "htm" | "html" | "chm" | "md" | "rtf" | "doc" | "docx" | "xml" | "ini"
            | "log" | "hlp" | "mht" | "url"
    )
}

/// Executable names that are installers, updaters, crash reporters, etc.
pub fn is_junk_exe(file_name_lower: &str) -> bool {
    const PARTS: &[&str] = &[
        "unins", "uninst", "setup", "install", "update", "patcher", "crash", "reporter",
        "redist", "vcredist", "vc_redist", "dxsetup", "dxwebsetup", "dotnet", "directx", "physx",
        "oalinst", "prereq", "easyanticheat", "eac_", "battleye", "beservice", "be_service",
        "cefsharp", "crashpad", "notification_helper", "helper", "elevate", "unitycrashhandler",
        "vulkan", "touchup", "cleanup", "dependencies", "activation", "register", "repair",
        "diagnos", "benchmark", "config", "dxdiag", "7z", "winrar", "unzip",
    ];
    PARTS.iter().any(|p| file_name_lower.contains(p))
}

/// Folder names to skip entirely when scanning a watch folder.
pub fn is_junk_dir(dir_name_lower: &str) -> bool {
    matches!(
        dir_name_lower,
        "_commonredist" | "commonredist" | "redist" | "redistributables" | "__installer"
            | "installer" | "directx" | "dotnet" | "vcredist" | "prereq" | "prerequisites"
            | "easyanticheat" | "battleye" | "$recycle.bin" | "node_modules" | ".git"
            | "crashpad" | "crashreportclient" | "thirdparty" | "support" | "_redist"
            | "system volume information"
    )
}

/// Pick a human name for an exe: "Game.exe" in "D:\Games\Hollow Knight" -> "Hollow Knight".
pub fn guess_exe_name(path: &Path) -> String {
    let stem = file_stem(path);
    let lower = stem.to_lowercase();
    for suffix in ["-win64-shipping", "-win32-shipping", "_x64", "-x64", "64", "_dx11", "_dx12"] {
        if lower.ends_with(suffix) && stem.len() > suffix.len() + 2 {
            // Suffixes are ASCII, so cutting the same number of bytes off the
            // original keeps its casing. Guard against odd Unicode anyway.
            let cut = stem.len() - suffix.len();
            if stem.is_char_boundary(cut) {
                return stem[..cut].to_string();
            }
        }
    }
    const GENERIC: &[&str] = &[
        "game", "launcher", "start", "play", "main", "app", "client", "run", "bin", "program",
        "win64", "x64", "shipping",
    ];
    if GENERIC.contains(&lower.as_str()) {
        let mut dir = path.parent();
        while let Some(d) = dir {
            let dn = d
                .file_name()
                .map(|s| s.to_string_lossy().to_string())
                .unwrap_or_default();
            let dl = dn.to_lowercase();
            if matches!(
                dl.as_str(),
                "bin" | "binaries" | "win64" | "win32" | "x64" | "x86" | "release" | "build"
            ) {
                dir = d.parent();
                continue;
            }
            if !dn.is_empty() {
                return dn;
            }
            break;
        }
    }
    stem
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ids_are_stable_and_case_insensitive() {
        assert_eq!(stable_id("steam", "ABC"), stable_id("steam", "abc"));
        assert_ne!(stable_id("steam", "abc"), stable_id("epic", "abc"));
    }

    #[test]
    fn only_https_pages_are_web_addresses() {
        for ok in ["https://www.google.com/search?q=RJ01234567+%E3%82%B2&hl=ja", "https://vndb.org/v17"] {
            assert!(is_web_address(ok), "{ok}");
        }
        for bad in [
            "", "https://", "http://vndb.org/v17", "file:///C:/Windows/System32/calc.exe", r"C:\Windows\System32\calc.exe",
            "https://localhost/x", "https://user@evil.com/", "https://a.com/ b", "https://a.com/\"x", r"https://a.com\..\x",
            "steam://rungameid/1", "ms-settings:", "HTTPS",
        ] {
            assert!(!is_web_address(bad), "{bad}");
        }
    }

    #[test]
    fn addresses_turn_back_into_paths() {
        assert_eq!(percent_decode("D%3A%5C%EC%82%AC%EC%A7%84%5Ca%20b%25.jpg").as_deref(), Ok(r"D:\사진\a b%.jpg"));
        assert_eq!(percent_decode("plain.jpg").as_deref(), Ok("plain.jpg"));
        for bad in ["%", "%4", "%zz", "%+1", "%FF"] {
            assert!(percent_decode(bad).is_err(), "{bad}");
        }
    }

    #[test]
    fn only_viewable_files_open() {
        for ok in ["C:\\v\\a.mp4", "D:/x/사진 1.JPG", "a.tar.gz", "노래.flac", "글.pdf", "묶음.7z"] {
            assert!(is_viewable(ok), "{ok}");
        }
        for no in ["C:\\a\\setup.exe", "a.mp4.exe", "a.mp4.lnk", "x.bat", "x.ps1", "x.html", "x.url", "보고서.docm", "보고서.docx", "a.iso", "a.mp4 ", "a.mp4.", ".mp4", "mp4", "C:\\a.mp4\\", ""] {
            assert!(!is_viewable(no), "{no}");
        }
    }

    #[test]
    fn uninstall_pages_are_fixed() {
        assert_eq!(uninstall_page("steam", "413150").as_deref(), Some("steam://uninstall/413150"));
        assert_eq!(uninstall_page("store", "").as_deref(), Some("ms-settings:appsfeatures"));
        assert_eq!(uninstall_page("epic", "x").as_deref(), Some("com.epicgames.launcher://"));
        for bad in ["", "12a", "../1", "1 2", "1?x=2", "123456789012345678901"] {
            assert_eq!(uninstall_page("steam", bad), None, "{bad}");
        }
        assert_eq!(uninstall_page("cmd", "1"), None);
    }

    #[test]
    fn guesses_names() {
        assert_eq!(
            guess_exe_name(Path::new(r"D:/Games/Hollow Knight/game.exe")),
            "Hollow Knight"
        );
        assert_eq!(
            guess_exe_name(Path::new(r"D:/Games/Foo/Binaries/Win64/Foo-Win64-Shipping.exe")),
            "Foo"
        );
        assert_eq!(guess_exe_name(Path::new(r"C:/Tools/obs64.exe")), "obs");
    }

    #[test]
    fn junk_filters() {
        assert!(is_junk_exe("unins000.exe"));
        assert!(is_junk_exe("unitycrashhandler64.exe"));
        assert!(!is_junk_exe("hollow_knight.exe"));
        assert!(is_junk_shortcut_name("Uninstall Foo"));
        assert!(is_junk_shortcut_name("Foo 제거"));
        assert!(!is_junk_shortcut_name("Google Chrome"));
    }

    #[test]
    fn created_time_of_missing_file_is_unknown() {
        assert_eq!(file_created_ms(Path::new("/definitely/not/here.lnk")), 0);
        // A real file has a time on file systems that record it.
        let t = file_created_ms(Path::new(env!("CARGO_MANIFEST_DIR")));
        assert!(t == 0 || t > 1_500_000_000_000);
    }

    #[test]
    fn normalizes() {
        assert_eq!(normalize_name("Google Chrome (64-bit)"), "googlechrome64bit");
        assert_eq!(normalize_name("카카오톡"), "카카오톡");
    }
}
