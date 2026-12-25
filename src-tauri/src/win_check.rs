//! 윈도우 시험기(GitHub Actions '윈도우 시험')에서만 도는 확인.
//!
//! 진짜 윈도우에서 시작 메뉴·스토어 앱·바탕화면 스캔, 아이콘 뽑기, 한글 경로
//! 바로 가기, 실행(ShellExecute), 파일 만든 시각을 돌려 보고 결과를
//! `MOA_OUT` 폴더에 마크다운·표 파일로 적는다. 시험기 화면은 사용자 PC와
//! 다르니(설치된 프로그램이 적음) 통과·실패보다 "무엇이 보였나"를 적는 게 목적이다.
//!
//! 평소 `cargo test`에서는 건너뛴다(`#[ignore]`) — 사용자 PC에서 돌면 메모장을
//! 켜고 PC의 프로그램 목록을 파일로 적기 때문. 시험기에서:
//! `MOA_OUT=<폴더> cargo test -- --include-ignored`

use crate::models::{Settings, Source};
use crate::{icons, scanner, shell, util};
use std::fmt::Write as _;
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};
use windows::core::{Interface, HSTRING};
use windows::Win32::System::Com::{CoCreateInstance, IPersistFile, CLSCTX_INPROC_SERVER};
use windows::Win32::UI::Shell::{IShellLinkW, ShellLink};

fn out_dir() -> PathBuf {
    let d = std::env::var_os("MOA_OUT")
        .map(PathBuf::from)
        .unwrap_or_else(|| std::env::temp_dir().join("moa-win-check"));
    let _ = std::fs::create_dir_all(&d);
    d
}

/// Each test writes its own section file; the workflow joins them in order.
fn write_section(name: &str, text: &str) {
    let _ = std::fs::write(out_dir().join(format!("{name}.md")), text);
}

fn ms(d: Duration) -> String {
    format!("{:.0}", d.as_secs_f64() * 1000.0)
}

fn timed<T>(f: impl FnOnce() -> T) -> (T, Duration) {
    let t = Instant::now();
    let v = f();
    (v, t.elapsed())
}

fn short(s: &str, n: usize) -> String {
    let chars: Vec<char> = s.chars().collect();
    if chars.len() <= n {
        return s.to_string();
    }
    let half = n / 2;
    let a: String = chars[..half].iter().collect();
    let b: String = chars[chars.len() - (n - half - 1)..].iter().collect();
    format!("{a}…{b}")
}

fn md_cell(s: &str) -> String {
    s.replace('|', "\\|").replace('\n', " ")
}

fn source_name(s: Source) -> &'static str {
    match s {
        Source::StartMenu => "시작 메뉴",
        Source::Desktop => "바탕화면",
        Source::Steam => "Steam",
        Source::Epic => "Epic",
        Source::Store => "스토어 앱",
        Source::Folder => "폴더",
        #[allow(unreachable_patterns)]
        _ => "기타",
    }
}

fn is_plain_path(s: &str) -> bool {
    let b = s.as_bytes();
    b.len() > 2 && b[1] == b':' && (b[2] == b'\\' || b[2] == b'/')
}

/// w8_playtime 이 켜는 '게임': Game.exe 라는 이름으로 켜졌을 때만 1분 가만히 있는다.
#[test]
#[ignore = "윈도우 시험기 전용"]
fn w8_sleeper() {
    if std::env::current_exe().is_ok_and(|p| p.file_name().is_some_and(|n| n.eq_ignore_ascii_case("Game.exe"))) {
        std::thread::sleep(Duration::from_secs(60));
    }
}

/// 0.11.0 플레이 시간: 진짜 프로그램을 켜고, 도는 것·끝난 것을 알아보는지 (시간은 지어낸 시계로).
#[test]
#[ignore = "윈도우 시험기 전용"]
fn w8_playtime() {
    use crate::playtime::{self, Step, Watch};
    shell::com_init();
    let mut md = String::from("## 8. 플레이 시간 적기\n\n");
    let dir = out_dir().join("놀이 시험").join("[RJ000001] 시험 게임");
    let _ = std::fs::create_dir_all(dir.join("bin"));
    let exe = dir.join("bin").join("Game.exe");
    // 이 시험 프로그램 자신을 '게임'으로 복사해서 켠다 (아래 w8_sleeper 만 돌며 가만히 있는다)
    let copied = std::env::current_exe().is_ok_and(|me| std::fs::copy(me, &exe).is_ok());
    // 바로 가기로 켜도 게임 폴더를 안다
    let lnk = dir.parent().unwrap_or(&dir).join("시험 게임.lnk");
    let made = make_lnk(&lnk, &exe.to_string_lossy(), "--exact win_check::w8_sleeper --ignored");
    let loc = shell::resolve_lnk(&lnk).map(|(t, _)| t).unwrap_or_default();
    let windir = std::env::var("SystemRoot").unwrap_or_default();
    let t = playtime::target_for("시험 게임", &loc, false, &lnk.to_string_lossy(), true, &serde_json::Value::Null, &[], &windir);
    let folder = t.as_ref().map(|t| t.folder.clone()).unwrap_or_default();
    let known = serde_json::json!({ "games": [{ "path": dir.to_string_lossy(), "code": "RJ000001" }] });
    let k = playtime::target_for("시험 게임", &loc, false, "", false, &known, &[], &windir);
    let mut ok = copied && made && folder.eq_ignore_ascii_case(&dir.to_string_lossy()) && k.as_ref().is_some_and(|k| k.game == "dlsite:RJ000001");
    let mut say = format!("바로 가기 → {} · 열쇠 {:?}", short(&folder, 60), k.map(|k| k.game));
    if let Some(t) = t {
        let mut w = Watch::new(t, "시험", 0);
        let before = w.tick(10_000, &shell::running_exe_paths());
        let run = shell::shell_execute(&lnk.to_string_lossy(), None, None, "open");
        std::thread::sleep(Duration::from_secs(2));
        let started = w.tick(20_000, &shell::running_exe_paths());
        for i in 3..=10 {
            w.tick(i * 10_000, &shell::running_exe_paths());
        }
        let _ = std::process::Command::new("taskkill").args(["/F", "/IM", "Game.exe"]).output();
        std::thread::sleep(Duration::from_secs(1));
        let running = shell::running_exe_paths();
        let ends: Vec<Step> = (11..=13).map(|i| w.tick(i * 10_000, &running)).collect();
        ok &= before == Step::Keep && run.is_ok() && started == Step::Started && matches!(ends.last(), Some(Step::Done(p)) if p.secs == 80);
        say += &format!(" · 켜기 전 {before:?} · 켠 뒤 {started:?} · 끈 뒤 {:?}", ends.last());
    }
    md += &format!("| 확인 | 결과 | 내용 |\n|---|---|---|\n| 켠 게임을 알아보고, 끄면 한 시간만큼 적는다 | {} | {} |\n", if ok { "✅" } else { "❌" }, md_cell(&say));
    write_section("8-play", &md);
    assert!(ok, "{say}");
}

/// Make a .lnk the way installers do (IShellLinkW + IPersistFile).
fn make_lnk(lnk: &Path, target: &str, args: &str) -> bool {
    unsafe {
        let Ok(link) = CoCreateInstance::<_, IShellLinkW>(&ShellLink, None, CLSCTX_INPROC_SERVER)
        else {
            return false;
        };
        if link.SetPath(&HSTRING::from(target)).is_err() {
            return false;
        }
        if !args.is_empty() && link.SetArguments(&HSTRING::from(args)).is_err() {
            return false;
        }
        let Ok(file) = link.cast::<IPersistFile>() else {
            return false;
        };
        file.Save(&HSTRING::from(lnk.as_os_str()), true).is_ok()
    }
}

fn notepad_path() -> String {
    let windir = std::env::var("WINDIR").unwrap_or_else(|_| r"C:\Windows".into());
    format!(r"{windir}\System32\notepad.exe")
}

// ---------------------------------------------------------------------------

/// 1. 스캔: 출처마다 개수·시간·보기, 전체 합치기, 바로 가기 대상 확인.
#[test]
#[ignore = "윈도우 시험기 전용"]
fn w1_scan_sources() {
    shell::com_init();
    let mut md = String::from("## 1. 프로그램 찾기 (진짜 윈도우)\n\n");

    let (steam, t_steam) = timed(scanner::steam::scan);
    let (epic, t_epic) = timed(scanner::epic::scan);
    let (start, t_start) = timed(scanner::startmenu::scan);
    let (raw_apps, t_apps) = timed(shell::apps_folder);
    let (store, t_store) = timed(scanner::store_apps::scan);
    let (desk, t_desk) = timed(scanner::desktop::scan);
    let settings = Settings::default();
    let (all, t_all) = timed(|| scanner::scan_all(&settings));

    let _ = writeln!(md, "| 출처 | 찾은 수 | 걸린 시간(ms) |\n| --- | ---: | ---: |");
    for (label, n, t) in [
        ("Steam", steam.len(), t_steam),
        ("Epic", epic.len(), t_epic),
        ("시작 메뉴", start.len(), t_start),
        ("윈도우 앱 목록 전체 (AppsFolder)", raw_apps.len(), t_apps),
        ("└ 그중 스토어 앱", store.len(), t_store),
        ("바탕화면", desk.len(), t_desk),
        ("**합친 뒤 (중복 뺌)**", all.len(), t_all),
    ] {
        let _ = writeln!(md, "| {label} | {n} | {} |", ms(t));
    }

    // Shortcuts whose target could not be read (advertised MSI shortcuts etc.)
    // and shortcuts pointing at a file that is not there.
    let mut unresolved = Vec::new();
    let mut missing = Vec::new();
    for e in &start {
        let loc = e.location.clone().unwrap_or_default();
        if e.target.to_lowercase().ends_with(".lnk") && loc == e.target {
            unresolved.push(e.name.clone());
        } else if is_plain_path(&loc) && !Path::new(&loc).exists() {
            missing.push(format!("{} → {}", e.name, short(&loc, 70)));
        }
    }
    let dated = all.iter().filter(|e| e.installed > 0).count();
    let _ = writeln!(
        md,
        "\n- 시작 메뉴 바로 가기 중 대상 경로를 못 읽은 것: **{}개**{}",
        unresolved.len(),
        if unresolved.is_empty() {
            String::new()
        } else {
            format!(" ({})", unresolved.iter().take(15).cloned().collect::<Vec<_>>().join(", "))
        }
    );
    let _ = writeln!(md, "- 대상 파일이 디스크에 없는 것: **{}개**", missing.len());
    for m in missing.iter().take(10) {
        let _ = writeln!(md, "  - {}", md_cell(m));
    }
    let _ = writeln!(md, "- 설치 날짜(만든 시각)가 있는 것: {dated} / {}", all.len());

    // Samples per source.
    let _ = writeln!(md, "\n<details><summary>찾은 것 보기 (출처마다 15개까지)</summary>\n");
    for (label, list) in [
        ("시작 메뉴", &start),
        ("스토어 앱", &store),
        ("바탕화면", &desk),
        ("Steam", &steam),
        ("Epic", &epic),
    ] {
        if list.is_empty() {
            continue;
        }
        let _ = writeln!(md, "\n**{label}**\n\n| 이름 | 종류 | 실행 대상 | 실제 위치 |\n| --- | --- | --- | --- |");
        for e in list.iter().take(15) {
            let _ = writeln!(
                md,
                "| {} | {:?} | {} | {} |",
                md_cell(&e.name),
                e.kind,
                md_cell(&short(&e.target, 60)),
                md_cell(&short(e.location.as_deref().unwrap_or(""), 60))
            );
        }
    }
    let _ = writeln!(md, "\n</details>\n");

    // Full list as a table file (artifact), for a closer look.
    let mut tsv = String::from("source\tkind\tname\ttarget\tlocation\tinstalled_ms\tid\n");
    for e in &all {
        let _ = writeln!(
            tsv,
            "{}\t{:?}\t{}\t{}\t{}\t{}\t{}",
            source_name(e.source),
            e.kind,
            e.name,
            e.target,
            e.location.as_deref().unwrap_or(""),
            e.installed,
            e.id
        );
    }
    let _ = std::fs::write(out_dir().join("entries.tsv"), tsv);

    write_section("1-scan", &md);
    assert!(!start.is_empty(), "시작 메뉴에서 아무것도 못 찾음");
    assert!(!all.is_empty());
}

/// 2. 아이콘: 찾은 것 전부의 아이콘을 실제로 뽑아 본다 (앱과 같은 함수).
#[test]
#[ignore = "윈도우 시험기 전용"]
fn w2_icons() {
    shell::com_init();
    let all = scanner::scan_all(&Settings::default());
    let icons_dir = out_dir().join("icons");
    let _ = std::fs::create_dir_all(&icons_dir);
    let mut failed = std::collections::HashSet::new();
    let (made, t) = timed(|| icons::ensure_icons(&all, &icons_dir, &mut failed, |_| {}));

    let mut md = String::from("## 2. 아이콘 뽑기\n\n");
    let per = if made > 0 { t.as_secs_f64() * 1000.0 / made as f64 } else { 0.0 };
    let _ = writeln!(
        md,
        "- {}개 중 **{made}개** 만듦, 못 만든 것 {}개 · 걸린 시간 {}ms (하나에 {per:.0}ms)",
        all.len(),
        failed.len(),
        ms(t)
    );
    let mut by_source: std::collections::BTreeMap<&str, (usize, usize)> = Default::default();
    let mut index = String::from("id\tsource\tname\ticon\n");
    let mut failed_names = Vec::new();
    for e in &all {
        let has = crate::library::icon_path(&icons_dir, &e.id).is_some();
        let s = by_source.entry(source_name(e.source)).or_default();
        s.0 += 1;
        if has {
            s.1 += 1;
        } else {
            failed_names.push(format!("{} ({})", e.name, source_name(e.source)));
        }
        let _ = writeln!(index, "{}\t{}\t{}\t{}", e.id, source_name(e.source), e.name, has as u8);
    }
    let _ = std::fs::write(icons_dir.join("index.tsv"), index);
    for (src, (n, ok)) in &by_source {
        let _ = writeln!(md, "  - {src}: {ok} / {n}");
    }
    if !failed_names.is_empty() {
        let _ = writeln!(md, "- 못 만든 것: {}", md_cell(&failed_names.join(", ")));
    }
    let _ = writeln!(md, "- 아이콘 그림은 실행 결과의 묶음 파일 'moa-check'의 icons 폴더에 있어요.\n");
    write_section("2-icons", &md);
    assert!(made > 0, "아이콘을 하나도 못 만듦");
}

/// 3. 한글·빈칸·괄호 경로의 바로 가기: 만들고, 읽고, 목록 항목·아이콘·만든 시각.
#[test]
#[ignore = "윈도우 시험기 전용"]
fn w3_korean_shortcuts() {
    shell::com_init();
    let dir = out_dir().join("시험 폴더 (한글)").join("바로 가기 [1]");
    let _ = std::fs::create_dir_all(&dir);
    let notepad = notepad_path();
    let args = r#""C:\시험 폴더\메모 (1).txt" --옵션"#;

    let mut md = String::from("## 3. 한글 경로 바로 가기\n\n| 확인 | 결과 |\n| --- | --- |\n");
    let mut ok_all = true;
    let mut row = |what: &str, ok: bool, detail: String| {
        ok_all &= ok;
        let _ = writeln!(md, "| {what} | {} {} |", if ok { "✅" } else { "❌" }, md_cell(&detail));
    };

    let lnk = dir.join("메모장 – 시험 (한글).lnk");
    let made = make_lnk(&lnk, &notepad, args);
    row("바로 가기 만들기 (IShellLink)", made, lnk.display().to_string());

    let resolved = shell::resolve_lnk(&lnk);
    let (t, a) = resolved.clone().unwrap_or_default();
    row(
        "대상·인수 읽기 (resolve_lnk)",
        t.eq_ignore_ascii_case(&notepad) && a == args,
        format!("대상 {t} · 인수 {a}"),
    );

    let entry = scanner::startmenu::shortcut_entry(&lnk, Source::StartMenu, false);
    let entry_ok = entry
        .as_ref()
        .is_some_and(|e| e.name == "메모장 – 시험 (한글)" && e.location.as_deref().is_some_and(|l| l.eq_ignore_ascii_case(&notepad)));
    row(
        "목록 항목 만들기 (shortcut_entry)",
        entry_ok,
        entry.as_ref().map(|e| format!("이름 '{}'", e.name)).unwrap_or("None".into()),
    );

    let now = util::now_ms();
    let created = util::file_created_ms(&lnk);
    row(
        "만든 시각 (file_created_ms)",
        created > 0 && now.abs_diff(created) < 60_000,
        format!("지금과 {}ms 차이", now.abs_diff(created)),
    );

    let icon = shell::extract_icon_rgba(&lnk.to_string_lossy(), 96);
    row(
        "아이콘 (extract_icon_rgba)",
        icon.is_some(),
        icon.map(|p| format!("{}x{}", p.w, p.h)).unwrap_or("None".into()),
    );

    // Uninstaller shortcuts and web links must not show up as programs.
    let unins = dir.join("제거 프로그램.lnk");
    let fake_unins = dir.join("unins000.exe");
    let _ = std::fs::copy(&notepad, &fake_unins);
    make_lnk(&unins, &fake_unins.to_string_lossy(), "");
    let url = dir.join("홈페이지 (웹).url");
    let _ = std::fs::write(&url, "[InternetShortcut]\r\nURL=https://example.com/한글\r\n");
    let steam_url = dir.join("게임 (Steam).url");
    let _ = std::fs::write(&steam_url, "[InternetShortcut]\r\nURL=steam://rungameid/1145360\r\n");
    let unins_e = scanner::startmenu::shortcut_entry(&unins, Source::StartMenu, false);
    let url_e = scanner::startmenu::shortcut_entry(&url, Source::StartMenu, false);
    let steam_e = scanner::startmenu::shortcut_entry(&steam_url, Source::StartMenu, false);
    row("제거 프로그램 바로 가기는 뺌", unins_e.is_none(), format!("{:?}", unins_e.map(|e| e.name)));
    row("웹 주소(.url)는 뺌", url_e.is_none(), format!("{:?}", url_e.map(|e| e.name)));
    row(
        "steam:// 주소는 게임으로",
        steam_e.as_ref().is_some_and(|e| format!("{:?}", e.kind) == "Game"),
        format!("{:?}", steam_e.map(|e| (e.name, e.kind))),
    );

    let _ = writeln!(md);
    write_section("3-shortcuts", &md);
    assert!(ok_all, "한글 경로 바로 가기 확인 중 실패한 것이 있음 (3-shortcuts.md)");
}

/// 4. 실행: 앱이 쓰는 shell_execute 로 메모장(exe·한글 바로 가기)을 켜 보고,
/// 없는 파일을 켤 때 윈도우가 따로 오류 창을 띄우는지 본다.
#[test]
#[ignore = "윈도우 시험기 전용"]
fn w4_launch() {
    shell::com_init();
    let mut md = String::from("## 4. 실행 (ShellExecute)\n\n| 확인 | 결과 |\n| --- | --- |\n");
    let notepad = notepad_path();

    let r = shell::shell_execute(&notepad, None, None, "open");
    let _ = writeln!(md, "| 메모장 exe 켜기 | {} |", md_cell(&format!("{r:?}")));
    let exe_ok = r.is_ok();

    let dir = out_dir().join("실행 시험 (한글)");
    let _ = std::fs::create_dir_all(&dir);
    let lnk = dir.join("메모장 바로 가기.lnk");
    make_lnk(&lnk, &notepad, "");
    let r2 = shell::shell_execute(&lnk.to_string_lossy(), None, None, "open");
    let _ = writeln!(md, "| 한글 경로 바로 가기(.lnk) 켜기 | {} |", md_cell(&format!("{r2:?}")));
    let lnk_ok = r2.is_ok();

    // A program that was deleted: does Windows show its own error box on top
    // of Moa's message? Run it on a side thread so a box cannot stop the test.
    let missing = dir.join("지워진 프로그램.exe").to_string_lossy().to_string();
    let (tx, rx) = std::sync::mpsc::channel();
    std::thread::spawn(move || {
        shell::com_init();
        let _ = tx.send(shell::shell_execute(&missing, None, None, "open"));
    });
    let missing_result = match rx.recv_timeout(Duration::from_secs(8)) {
        Ok(r) => format!("{r:?} (바로 돌아옴, 윈도우 오류 창 없음)"),
        Err(_) => {
            let boxes = close_own_windows();
            let after = rx
                .recv_timeout(Duration::from_secs(5))
                .map(|r| format!("{r:?}"))
                .unwrap_or_else(|_| "창을 닫아도 안 돌아옴".into());
            format!("8초 동안 안 돌아옴 → 윈도우 창: {boxes} → 닫은 뒤: {after}")
        }
    };
    let _ = writeln!(md, "| 없는 파일 켜기 | {} |", md_cell(&missing_result));
    let _ = writeln!(md);
    write_section("4-launch", &md);
    assert!(exe_ok && lnk_ok, "메모장을 못 켬 (4-launch.md)");
}

/// Close visible top-level windows that belong to this test process (an error
/// box ShellExecute opened) and say what they said.
fn close_own_windows() -> String {
    use windows::Win32::Foundation::{HWND, LPARAM, WPARAM};
    use windows::Win32::UI::WindowsAndMessaging::{
        EnumChildWindows, EnumWindows, GetWindowTextW, GetWindowThreadProcessId, IsWindowVisible,
        PostMessageW, WM_CLOSE,
    };

    fn text_of(h: HWND) -> String {
        let mut buf = [0u16; 512];
        let n = unsafe { GetWindowTextW(h, &mut buf) };
        String::from_utf16_lossy(&buf[..n.max(0) as usize])
    }
    unsafe extern "system" fn child(h: HWND, lp: LPARAM) -> windows::core::BOOL {
        let out = unsafe { &mut *(lp.0 as *mut Vec<String>) };
        let t = text_of(h);
        if !t.trim().is_empty() {
            out.push(t);
        }
        true.into()
    }
    unsafe extern "system" fn top(h: HWND, lp: LPARAM) -> windows::core::BOOL {
        let found = unsafe { &mut *(lp.0 as *mut Vec<(HWND, String)>) };
        let mut pid = 0u32;
        unsafe { GetWindowThreadProcessId(h, Some(&mut pid)) };
        if pid == std::process::id() && unsafe { IsWindowVisible(h) }.as_bool() {
            let mut texts: Vec<String> = Vec::new();
            let _ = unsafe { EnumChildWindows(Some(h), Some(child), LPARAM(&mut texts as *mut _ as isize)) };
            found.push((h, format!("'{}' {}", text_of(h), texts.join(" / "))));
        }
        true.into()
    }

    let mut found: Vec<(HWND, String)> = Vec::new();
    unsafe {
        let _ = EnumWindows(Some(top), LPARAM(&mut found as *mut _ as isize));
        for (h, _) in &found {
            let _ = PostMessageW(Some(*h), WM_CLOSE, WPARAM(0), LPARAM(0));
        }
    }
    if found.is_empty() {
        "(보이는 창 없음)".into()
    } else {
        found.into_iter().map(|(_, t)| t).collect::<Vec<_>>().join(" ; ")
    }
}

/// 5. 파일 시각: 앱의 '설치 날짜'가 쓰는 만든 시각이 NTFS 에서 맞는지.
#[test]
#[ignore = "윈도우 시험기 전용"]
fn w5_created_time() {
    let dir = out_dir().join("시각 시험");
    let _ = std::fs::create_dir_all(&dir);
    let f = dir.join("새 파일.txt");
    let before = util::now_ms();
    std::fs::write(&f, "x").unwrap();
    let created = util::file_created_ms(&f);
    let dir_created = util::file_created_ms(&dir);
    let mut md = String::from("## 5. 만든 시각 (설치 날짜)\n\n");
    let _ = writeln!(
        md,
        "- 새 파일: 지금과 {}ms 차이 · 폴더: {}\n",
        before.abs_diff(created),
        if dir_created > 0 { "읽힘" } else { "0 (못 읽음)" }
    );
    write_section("5-time", &md);
    assert!(created > 0 && before.abs_diff(created) < 60_000);
    assert!(dir_created > 0);
}

// ---------------------------------------------------------------- 7. 방주와 같이 시험 (0.2.0)

/// 시험용 손님: 파이프 한 줄씩 쓰고 읽기. 받은 진동벨(event)은 따로 모은다.
struct BangjuClient {
    lines: tokio::io::Lines<tokio::io::BufReader<crate::engine::Reader>>,
    writer: crate::engine::Writer,
    next: u64,
    events: Vec<serde_json::Value>,
}

impl BangjuClient {
    async fn open(name: &str, wait: Duration) -> Option<Self> {
        use tokio::io::AsyncBufReadExt;
        let t = Instant::now();
        loop {
            if let Ok((r, w)) = crate::engine::open_pipe(name).await {
                return Some(Self { lines: tokio::io::BufReader::new(r).lines(), writer: w, next: 1, events: Vec::new() });
            }
            if t.elapsed() > wait {
                return None;
            }
            tokio::time::sleep(Duration::from_millis(300)).await;
        }
    }

    async fn line(&mut self, wait: Duration) -> Option<serde_json::Value> {
        let l = tokio::time::timeout(wait, self.lines.next_line()).await.ok()?.ok()??;
        serde_json::from_str(&l).ok()
    }

    async fn send(&mut self, text: &str) {
        use tokio::io::AsyncWriteExt;
        let _ = self.writer.write_all(text.as_bytes()).await;
        let _ = self.writer.flush().await;
    }

    /// 주문 하나 → 그 답 (Ok(result) / Err("code: message")).
    async fn ask(&mut self, cmd: &str, args: serde_json::Value) -> Result<serde_json::Value, String> {
        let id = self.next;
        self.next += 1;
        self.send(&crate::engine_proto::request_line(id, cmd, &args)).await;
        let until = Instant::now() + Duration::from_secs(60);
        while Instant::now() < until {
            let Some(v) = self.line(Duration::from_secs(60)).await else { break };
            match crate::engine_proto::parse_line(&v.to_string()) {
                Some(crate::engine_proto::Incoming::Reply { id: rid, result }) if rid == id => {
                    return result.map_err(|e| format!("{}: {}", e.code, e.message));
                }
                Some(crate::engine_proto::Incoming::Event(ev)) => self.events.push(ev),
                _ => {}
            }
        }
        Err("답이 안 옴".into())
    }

    /// 조건에 맞는 진동벨이 올 때까지 기다린다 (이미 받아 둔 것부터 본다).
    async fn wait_event(&mut self, pred: impl Fn(&serde_json::Value) -> bool, wait: Duration) -> Option<serde_json::Value> {
        let until = Instant::now() + wait;
        loop {
            if let Some(i) = self.events.iter().position(&pred) {
                return Some(self.events.remove(i));
            }
            if Instant::now() > until {
                return None;
            }
            if let Some(v) = self.line(Duration::from_millis(500)).await {
                if v.get("event").is_some() {
                    self.events.push(v);
                }
            }
        }
    }

    /// 그 일의 job.done / job.failed 가 올 때까지 기다린다.
    async fn wait_job(&mut self, job: &str, wait: Duration) -> Option<serde_json::Value> {
        let until = Instant::now() + wait;
        loop {
            if let Some(i) = self.events.iter().position(|e| {
                crate::engine_proto::event_job(e).is_some_and(|(j, over)| j == job && over)
            }) {
                return Some(self.events.remove(i));
            }
            if Instant::now() > until {
                return None;
            }
            if let Some(v) = self.line(Duration::from_secs(5)).await {
                if v.get("event").is_some() {
                    self.events.push(v);
                }
            }
        }
    }
}

/// 제목이 `title` 인 창(방주의 확인 창)에 닫기를 보낸다 — 사람이 [취소]·Esc 를 누른 것과 같다.
fn close_window_titled(title: &str) -> bool {
    use windows::core::HSTRING;
    use windows::Win32::Foundation::{LPARAM, WPARAM};
    use windows::Win32::UI::WindowsAndMessaging::{FindWindowW, PostMessageW, WM_CLOSE};
    let t = HSTRING::from(title);
    match unsafe { FindWindowW(windows::core::PCWSTR::null(), &t) } {
        Ok(h) if !h.is_invalid() => unsafe { PostMessageW(Some(h), WM_CLOSE, WPARAM(0), LPARAM(0)).is_ok() },
        _ => false,
    }
}

fn kill_pid(pid: u64) {
    // 시험 뒤치다꺼리만 (앱은 cmd·PowerShell·taskkill 을 쓰지 않는다)
    let _ = std::process::Command::new("taskkill").args(["/PID", &pid.to_string(), "/F"]).output();
}

/// 7. 같이 시험: 모아가 `Bangju/`(시험기에 .venv 를 깔아 둠)의 방주를 창 없이 켜고, 계산대에
/// hello·게임 찾기(진동벨)·옛 줄·기록·PC 상태·끄기, 다시 켜서 방주 창 열기(show)까지 주문한다.
/// 진짜 이름 있는 파이프(현재 사용자만)와 pythonw 로 돈다.
#[test]
#[ignore = "윈도우 시험기 전용"]
fn w7_bangju_link() {
    use crate::{engine, engine_proto as proto};
    use serde_json::json;

    let mut md = String::from(concat!("## 7. 방주와 같이 시험 (모아 ", env!("CARGO_PKG_VERSION"), " ↔ 방주 계산대)\n\n"));
    let Some(dir) = std::env::var_os("MOA_TEST_BANGJU_DIR").map(PathBuf::from) else {
        md.push_str("- 건너뜀: MOA_TEST_BANGJU_DIR 이 없어요\n");
        write_section("7-bangju", &md);
        return;
    };
    let data = out_dir().join("bangju-data");
    let _ = std::fs::remove_dir_all(&data);
    let _ = std::fs::create_dir_all(&data);
    std::env::set_var("BANGJU_DATA_DIR", &data); // 모아가 켜는 방주가 물려받는다 (시험기 데이터만)
    // 방주 데이터 폴더 밖에 (그 안의 것은 방주가 옮기지 않는다 — 게임 지우기도 방주 1.23.0부터 같은 판단)
    let games = out_dir().join("게임 시험");
    let _ = std::fs::remove_dir_all(&games);
    let game = games.join("쯔구르 게임");
    let _ = std::fs::create_dir_all(&game);
    let _ = std::fs::write(game.join("RPG_RT.exe"), b"MZ0000");
    let _ = std::fs::write(game.join("RPG_RT.ldb"), b"0");
    let _ = std::fs::write(game.join("Save01.lsd"), b"0");
    // 0.4.1: 게임이 아닌 폴더 (도구) — 게임 목록에 들어오면 안 된다
    let tool = games.join("영상 도구");
    let _ = std::fs::create_dir_all(&tool);
    let _ = std::fs::write(tool.join("ffmpeg.exe"), b"MZ0000");
    let _ = std::fs::write(tool.join("LICENSE.txt"), b"0");

    let name = proto::bangju_pipe(&proto::current_user());
    let _ = writeln!(md, "- 방주 폴더 `{}` · 설치됨(.venv): {} · 파이프 `{}`", dir.display(), engine::installed(&dir), name);
    let rt = tokio::runtime::Builder::new_current_thread().enable_all().build().unwrap();
    let mut fails: Vec<String> = Vec::new();
    let mut pids: Vec<u64> = Vec::new();
    rt.block_on(async {
        let mut check = |ok: bool, what: &str, detail: String, md: &mut String| {
            let _ = writeln!(md, "| {} | {} | {} |", if ok { "✅" } else { "❌" }, what, md_cell(&detail));
            if !ok {
                fails.push(what.to_string());
            }
        };
        md.push_str("\n| | 확인 | 본 것 |\n|---|---|---|\n");
        // 1) 창 없이 켜기
        let t = Instant::now();
        let launched = engine::launch(&dir);
        check(launched.is_ok(), "방주 켜기 (--engine)", format!("{launched:?}"), &mut md);
        let Some(mut c) = BangjuClient::open(&name, Duration::from_secs(60)).await else {
            check(false, "계산대 열림", "60초 안에 파이프가 안 열림".into(), &mut md);
            return;
        };
        let opened = t.elapsed();
        let card = c.ask("hello", proto::hello_args(env!("CARGO_PKG_VERSION"))).await;
        let card = card.unwrap_or_else(|e| json!({ "error": e }));
        if let Some(p) = card.get("pid").and_then(|v| v.as_u64()) {
            pids.push(p);
        }
        let menu: Vec<String> = card.get("menu").and_then(|m| m.as_array()).map(|a| {
            a.iter().filter_map(|m| m.get("cmd").and_then(|c| c.as_str()).map(str::to_string)).collect()
        }).unwrap_or_default();
        check(
            proto::check_card(&card).is_ok() && card["window"] == json!(false) && menu.iter().any(|m| m == "games.scan"),
            "hello (메뉴판)",
            format!("켜지기까지 {}ms · 방주 {} · 연결 규칙 {} · 메뉴 {}개 · 창 {}", ms(opened), card["version"], card["protocol"], menu.len(), card["window"]),
            &mut md,
        );
        // 2) 긴 일: 게임 찾기 → 진동벨
        let t = Instant::now();
        let job = c.ask("games.scan", json!({ "roots": [games.to_string_lossy()] })).await;
        let job = job.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let done = c.wait_job(&job, Duration::from_secs(60)).await.unwrap_or(json!({}));
        let items = done["result"]["items"].as_array().cloned().unwrap_or_default();
        check(
            done["event"] == json!("job.done") && items.len() == 1,
            "게임 찾기 (긴 일·진동벨)",
            format!("{}ms · {} · 찾은 게임 {}개 {}", ms(t.elapsed()), done["event"], items.len(), items.first().map(|g| format!("({} · {})", g["name"], g["engine"])).unwrap_or_default()),
            &mut md,
        );
        // 2b) 0.4.1: 도구는 빼고, 손으로 넣고 빼기 (games.mark) → 모아 줄도 따라간다
        let gl0 = c.ask("games.list", json!({})).await.unwrap_or(json!({}));
        let mut lib = crate::library::Library::default();
        let sync = |lib: &mut crate::library::Library, l: &serde_json::Value| {
            lib.sync_bangju(&crate::library::bangju_games_from(l), &crate::library::bangju_scope_from(l))
        };
        let s0 = sync(&mut lib, &gl0);
        let job = c.ask("games.mark", json!({ "path": tool.to_string_lossy(), "game": true })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let d1 = c.wait_job(&job, Duration::from_secs(30)).await.unwrap_or(json!({}));
        let gl1 = c.ask("games.list", json!({})).await.unwrap_or(json!({}));
        let s1 = sync(&mut lib, &gl1);
        let job = c.ask("games.mark", json!({ "path": tool.to_string_lossy(), "game": false })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let d2 = c.wait_job(&job, Duration::from_secs(30)).await.unwrap_or(json!({}));
        let gl2 = c.ask("games.list", json!({})).await.unwrap_or(json!({}));
        let s2 = sync(&mut lib, &gl2);
        check(
            gl0["unsure_count"] == json!(1) && s0 == (1, 0) && s1 == (1, 0) && s2 == (0, 1) && tool.join("ffmpeg.exe").is_file(),
            "도구는 게임에서 빼기 · 손으로 넣고 빼기 (games.mark)",
            format!("모르는 폴더 {} {} · 넣기 {} {s1:?} · 빼기 {} {s2:?}", gl0["unsure_count"], gl0["unsure"][0]["why"], d1["event"], d2["event"]),
            &mut md,
        );
        // 3) 옛 한 줄 명령
        c.send("ping\n").await;
        let legacy = c.line(Duration::from_secs(10)).await.unwrap_or(json!(null));
        check(legacy == json!({"ok": true, "tab": ""}), "옛 한 줄 명령 (ping)", legacy.to_string(), &mut md);
        // 4) 읽기 메뉴
        let hist = c.ask("history.list", json!({})).await;
        check(hist.as_ref().is_ok_and(|h| h["total_batches"] == json!(0)), "기록 보기", format!("{hist:?}").chars().take(120).collect(), &mut md);
        let t = Instant::now();
        let health = c.ask("health.status", json!({})).await.unwrap_or(json!({}));
        check(
            health["memory"]["total"].as_u64().unwrap_or(0) > 0,
            "PC 상태 보기",
            format!("{}ms · 램 {}% · CPU {}% · 경고 {}개", ms(t.elapsed()), health["memory"]["used_pct"], health["cpu_pct"], health["alerts"].as_array().map(|a| a.len()).unwrap_or(0)),
            &mut md,
        );
        let bad = c.ask("없는.주문", json!({})).await;
        check(bad.as_ref().is_err_and(|e| e.starts_with("unknown_cmd")), "없는 주문은 거절", format!("{bad:?}"), &mut md);
        // 4b) 2단계 기록: 방주 python 으로 작업 두 개를 기록에 남기고(보관함 = 시험기 드라이브 맨 위 _정리대기),
        //     모아처럼 목록·파일·되돌리기·휴지통으로(진짜 윈도우 휴지통, 계산대의 다른 스레드에서)를 주문한다.
        let src = out_dir().join("기록 시험 원본");
        let _ = std::fs::remove_dir_all(&src);
        let script = r#"import sys, pathlib
from bangju.core.journal import Journal, MoveItem
from bangju.paths import app_data_dir
src = pathlib.Path(sys.argv[1])
src.mkdir(parents=True, exist_ok=True)
j = Journal(str(app_data_dir() / 'journal.db'))
for title, names in (('되돌릴 것', ['가 1.txt', '가 2.txt']), ('휴지통으로 보낼 것', ['나 1.txt'])):
    items = []
    for n in names:
        p = src / n
        p.write_text(n * 20, encoding='utf-8')
        items.append(MoveItem(str(p), p.stat().st_size, '시험'))
    print(j.move_files('duplicates', title, items)[0])
j.close()
"#;
        let made = std::process::Command::new(dir.join(".venv").join("Scripts").join("python.exe"))
            .args(["-c", script])
            .arg(&src)
            .current_dir(&dir)
            .output();
        let ids: Vec<String> = made.as_ref().map(|o| String::from_utf8_lossy(&o.stdout).lines().map(|l| l.trim().to_string()).filter(|l| !l.is_empty()).collect()).unwrap_or_default();
        check(
            ids.len() == 2 && !src.join("가 1.txt").exists(),
            "기록 만들기 (방주 python, 보관함으로 옮김)",
            format!("작업 {ids:?} · {}", made.as_ref().map(|o| String::from_utf8_lossy(&o.stderr).chars().take(200).collect::<String>()).unwrap_or_else(|e| e.to_string())),
            &mut md,
        );
        if ids.len() == 2 {
            let (b1, b2) = (ids[0].clone(), ids[1].clone());
            let list = c.ask("history.list", json!({})).await.unwrap_or(json!({}));
            let places = |b: &str| list["items"].as_array().and_then(|a| a.iter().find(|x| x["id"] == json!(b))).map(|x| x["places"].clone()).unwrap_or(json!(null));
            let its = c.ask("history.items", json!({ "batch": b1 })).await.unwrap_or(json!({}));
            check(
                list["total_batches"] == json!(2) && places(&b1)["held"]["count"] == json!(2) && its["total"] == json!(2),
                "기록 목록·파일 (history.list·items)",
                format!("작업 {} · 되돌릴 것 {} · 파일 {}", list["total_batches"], places(&b1), its["total"]),
                &mut md,
            );
            // 0.4.1(방주 1.5.1): 보관함은 화면 → 날짜 → 작업 폴더
            let dst = its["items"][0]["dst"].as_str().unwrap_or("").to_string();
            let parts: Vec<&str> = dst.split('\\').collect();
            let day = parts.get(3).copied().unwrap_or("");
            check(
                parts.get(1) == Some(&"_정리대기") && parts.get(2) == Some(&"중복 찾기") && day.len() == 10 && day.matches('-').count() == 2
                    && list["items"][0]["screen"] == json!("중복 찾기"),
                "보관함 폴더 (화면 → 날짜 → 작업)",
                dst.clone(),
                &mut md,
            );
            let nc = c.ask("history.restore", json!({ "batches": [b1] })).await;
            check(nc.as_ref().is_err_and(|e| e.starts_with("needs_confirm")), "확인 없이 되돌리기는 거절", format!("{nc:?}"), &mut md);
            let t = Instant::now();
            let job = c.ask("history.restore", json!({ "batches": [b1], "confirmed": true })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
            let done = c.wait_job(&job, Duration::from_secs(60)).await.unwrap_or(json!({}));
            let ch = c.wait_event(|e| e["event"] == json!("changed") && e["what"] == json!("history"), Duration::from_secs(5)).await;
            check(
                done["result"]["ok"] == json!(2) && src.join("가 1.txt").exists() && src.join("가 2.txt").exists() && ch.is_some(),
                "되돌리기 (history.restore → 원래 위치 · changed 알림)",
                format!("{}ms · {} · 원래 위치 {} · 알림 {}", ms(t.elapsed()), done["result"], src.join("가 1.txt").exists(), ch.is_some()),
                &mut md,
            );
            let held_path = c.ask("history.items", json!({ "batch": b2 })).await.ok().and_then(|v| v["items"][0]["dst"].as_str().map(PathBuf::from));
            let t = Instant::now();
            let job = c.ask("history.recycle", json!({ "batches": [b2], "confirmed": true })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
            let done = c.wait_job(&job, Duration::from_secs(60)).await.unwrap_or(json!({}));
            let gone = held_path.as_ref().is_some_and(|p| !p.exists());
            let ver = c.ask("history.verify", json!({})).await.unwrap_or(json!({}));
            let list2 = c.ask("history.list", json!({})).await.unwrap_or(json!({}));
            let p2 = list2["items"].as_array().and_then(|a| a.iter().find(|x| x["id"] == json!(b2))).map(|x| x["places"].clone()).unwrap_or(json!(null));
            check(
                done["result"]["ok"] == json!(1) && gone && ver["changed"] == json!(0) && p2["bin"]["count"] == json!(1),
                "휴지통으로 (history.recycle → 윈도우 휴지통 · 맞추기 뒤에도 휴지통)",
                format!("{}ms · {} · 보관함에서 없어짐 {gone} · 맞추기 {} · {}", ms(t.elapsed()), done["result"], ver, p2),
                &mut md,
            );
        }
        // 4c) 3단계 게임: 압축 보관 → 보관함 → 풀기 → 다시 보관(바뀐 것만) → 풀기 (진짜 7-Zip, 시험기에 깔려 있음)
        let packs = data.join("압축본");
        let gl = c.ask("games.list", json!({})).await.unwrap_or(json!({}));
        let row = gl["games"].as_array().and_then(|a| a.iter().find(|g| g["name"] == json!("쯔구르 게임")).cloned()).unwrap_or(json!({}));
        let has7 = gl["seven_zip"] == json!(true);
        check(
            row["engine"] == json!("쯔구르 2000/2003") && row["state"] == json!("folder") && (row["can_archive"] == json!(true) || !has7),
            "게임 목록 (games.list)",
            format!("7-Zip {} · {} · 세이브 위치 {} · 이유 {}", has7, row["state"], row["saves"].as_array().map(|a| a.len()).unwrap_or(0), row["why"]),
            &mut md,
        );
        if has7 {
            let t = Instant::now();
            let job = c.ask("games.archive", json!({ "path": game.to_string_lossy(), "dest": packs.to_string_lossy(), "confirmed": true })).await;
            let job = job.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
            let done = c.wait_job(&job, Duration::from_secs(120)).await.unwrap_or(json!({}));
            let arc = done["result"]["archive"].as_str().unwrap_or("").to_string();
            check(
                done["result"]["moved"] == json!(true) && !game.exists() && Path::new(&arc).is_file(),
                "압축 보관 (7-Zip 압축·시험 → 게임 폴더는 보관함)",
                format!("{}ms · 압축본 {} ({} 바이트) · 세이브 백업 {}", ms(t.elapsed()), arc, done["result"]["archive_size"], done["result"]["saves"]),
                &mut md,
            );
            let gl2 = c.ask("games.list", json!({})).await.unwrap_or(json!({}));
            let row2 = gl2["games"].as_array().and_then(|a| a.iter().find(|g| g["name"] == json!("쯔구르 게임")).cloned()).unwrap_or(json!({}));
            // 모아 쪽: 방주 목록으로 게임 탭 줄 만들기 (📦 게임도 한 줄)
            let mut lib = crate::library::Library::default();
            let (added, _) = lib.sync_bangju(&crate::library::bangju_games_from(&gl2), &crate::library::bangju_scope_from(&gl2));
            check(
                row2["state"] == json!("archived") && row2["can_unpack"] == json!(true) && added == 1,
                "📦 표시 (state archived) · 모아 게임 줄로 넣기",
                format!("{} · 풀 수 있음 {} · 모아에 넣은 줄 {added}", row2["state"], row2["can_unpack"]),
                &mut md,
            );
            let t = Instant::now();
            let job = c.ask("games.unpack", json!({ "archive": arc, "confirmed": true })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
            let done = c.wait_job(&job, Duration::from_secs(120)).await.unwrap_or(json!({}));
            check(
                done["event"] == json!("job.done") && game.join("RPG_RT.exe").is_file() && Path::new(&arc).is_file(),
                "풀기 (원래 위치 · 압축본은 그대로)",
                format!("{}ms · {}", ms(t.elapsed()), done["result"]["exe"]),
                &mut md,
            );
            let _ = std::fs::write(game.join("Save02.lsd"), b"new save");
            let t = Instant::now();
            let job = c.ask("games.archive", json!({ "path": game.to_string_lossy(), "after": "bin", "confirmed": true })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
            let done = c.wait_job(&job, Duration::from_secs(120)).await.unwrap_or(json!({}));
            check(
                done["result"]["updated"] == json!(true) && done["result"]["binned"] == json!(true) && !game.exists(),
                "다시 압축 보관 (바뀐 세이브만 넣기 · 원래 폴더는 바로 휴지통)",
                format!("{}ms · {} · 휴지통 {} {}", ms(t.elapsed()), done["result"]["files"], done["result"]["binned"], done["result"]["bin_why"]),
                &mut md,
            );
            let job = c.ask("games.unpack", json!({ "archive": arc, "confirmed": true })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
            let done = c.wait_job(&job, Duration::from_secs(120)).await.unwrap_or(json!({}));
            check(
                done["event"] == json!("job.done") && game.join("Save02.lsd").is_file(),
                "다시 풀기 (새 세이브도 들어 있음)",
                format!("{}", done["event"]),
                &mut md,
            );
        } else {
            md.push_str("| ⚠️ | 게임 압축 보관 | 시험기에 7-Zip 이 없어서 건너뜀 |\n");
        }
        // 4d) 영구 삭제: 주문을 보내면 방주가 자기 확인 창을 띄운다 — 창을 닫으면(= [취소]) 아무것도 안 지운다
        if ids.len() == 2 {
            let b2 = ids[1].clone();
            let job = c.ask("history.purge", json!({ "batches": [b2.clone()], "confirmed": true })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
            let asking = c.wait_event(|e| e["event"] == json!("job.progress") && e["job"] == json!(job.clone()), Duration::from_secs(10)).await;
            let mut closed = false;
            let t = Instant::now();
            while t.elapsed() < Duration::from_secs(15) && !closed {
                closed = close_window_titled("영구 삭제");
                if !closed {
                    tokio::time::sleep(Duration::from_millis(300)).await;
                }
            }
            let done = c.wait_job(&job, Duration::from_secs(30)).await.unwrap_or(json!({}));
            let list3 = c.ask("history.list", json!({})).await.unwrap_or(json!({}));
            let p3 = list3["items"].as_array().and_then(|a| a.iter().find(|x| x["id"] == json!(b2))).map(|x| x["places"].clone()).unwrap_or(json!(null));
            check(
                closed && done["result"]["declined"] == json!(true) && p3["bin"]["count"] == json!(1),
                "영구 삭제 → 방주 확인 창 (닫으면 [취소], 안 지움)",
                format!("창 찾음 {closed} · {} · {} · {}", asking.map(|a| a["text"].to_string()).unwrap_or_default(), done["result"]["why"], p3),
                &mut md,
            );
        }
        // 4d) 0.5.0(방주 1.6.0): 인터넷 게임 정보 — 꺼져 있으면 묻지 않는다, 켜기는 사람이 확인한 뒤에만.
        //     시험기에서는 진짜 사이트에 묻지 않는다 (내 그림을 표지로 하는 길로 표지가 목록에 실리는지만 본다)
        let find = c.ask("games.info.find", json!({})).await;
        let setup = c.ask("games.info.setup", json!({ "on": true })).await;
        let gl4 = c.ask("games.list", json!({})).await.unwrap_or(json!({}));
        check(
            find.as_ref().is_err_and(|e| e.contains("꺼져")) && setup.as_ref().is_err_and(|e| e.starts_with("needs_confirm")) && gl4["info"]["on"] == json!(false),
            "게임 정보 찾기는 꺼져 있고, 확인 없이는 안 켜짐 (games.info.*)",
            format!("{find:?} · {setup:?} · {}", gl4["info"]),
            &mut md,
        );
        let pic = data.join("그림.gif");
        let _ = std::fs::write(&pic, b"GIF89a\x01\x00\x01\x00\x80\x00\x00\xff\xff\xff\x00\x00\x00!\xf9\x04\x00\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;");
        let cov = c.ask("games.info.cover", json!({ "path": game.to_string_lossy(), "image": pic.to_string_lossy() })).await;
        let gl5 = c.ask("games.list", json!({})).await.unwrap_or(json!({}));
        let row5 = gl5["games"].as_array().and_then(|a| a.iter().find(|g| g["name"] == json!("쯔구르 게임")).cloned()).unwrap_or(json!({}));
        let cover = row5["info"]["cover"].as_str().unwrap_or("").to_string();
        check(
            cov.is_ok() && std::path::Path::new(&cover).is_file() && pic.is_file(),
            "내 그림을 표지로 → 게임 목록에 표지 (games.info.cover)",
            format!("{cover} · {}", row5["info_state"]),
            &mut md,
        );
        // 4e) 0.6.0(방주 1.7.0): 표지를 탐색기 폴더 그림으로 — 확인 없이는 안 함, 켜면 desktop.ini 하나, 끄면 원래대로
        let ini = game.join("desktop.ini");
        let no = c.ask("games.icons.sync", json!({ "on": true })).await;
        let before = ini.exists();
        let job = c.ask("games.icons.sync", json!({ "on": true, "confirmed": true })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let on = c.wait_job(&job, Duration::from_secs(60)).await.unwrap_or(json!({}));
        let text = std::fs::read(&ini).map(|b| String::from_utf8_lossy(&b).to_string()).unwrap_or_default();
        let gl6 = c.ask("games.list", json!({})).await.unwrap_or(json!({}));
        let job = c.ask("games.icons.sync", json!({ "on": false, "confirmed": true })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let off = c.wait_job(&job, Duration::from_secs(60)).await.unwrap_or(json!({}));
        check(
            no.as_ref().is_err_and(|e| e.starts_with("needs_confirm")) && !before && text.contains("IconResource=") && gl6["info"]["folder"] == json!(true) && !ini.exists(),
            "표지를 탐색기 폴더 그림으로 켜고 끄기 (games.icons.sync)",
            format!("{no:?} · 켜기 {} · {} · 끄기 {}", on["result"], text.lines().nth(1).unwrap_or(""), off["result"]),
            &mut md,
        );
        // 4f) 0.8.0(방주 1.9.0): 컴퓨터에서 지우기 — 지어낸 프로그램을 설치 목록(현재 사용자)에 넣고, 찾기 → 제거 주문 →
        //     방주 확인 창을 닫으면(= [취소]) 아무것도 안 지운다. (진짜로 지우는 것은 방주 윈도우 시험 test_190)
        let app_dir = out_dir().join("Moa Selftest Lantern");
        let _ = std::fs::create_dir_all(&app_dir);
        let app_exe = app_dir.join("lantern.exe");
        let _ = std::fs::write(&app_exe, b"MZ0000");
        let reg = |code: &str| {
            std::process::Command::new(dir.join(".venv").join("Scripts").join("python.exe"))
                .args(["-c", code])
                .arg(&app_dir)
                .current_dir(&dir)
                .output()
                .map(|o| String::from_utf8_lossy(&o.stderr).chars().take(200).collect::<String>())
                .unwrap_or_else(|e| e.to_string())
        };
        let made = reg(r#"import sys, winreg
with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Uninstall\MoaSelftestLantern', 0, winreg.KEY_ALL_ACCESS | winreg.KEY_WOW64_64KEY) as k:
    for n, v in (('DisplayName', 'Moa Selftest Lantern 1.0'), ('InstallLocation', sys.argv[1]), ('UninstallString', '"' + sys.argv[1] + r'\unins000.exe"')):
        winreg.SetValueEx(k, n, 0, winreg.REG_SZ, v)
"#);
        let t = Instant::now();
        let found = c.ask("programs.find", json!({ "paths": [app_exe.to_string_lossy()], "names": ["Moa Selftest Lantern"] })).await.unwrap_or(json!({}));
        let key = found["found"][0]["key"].as_str().unwrap_or("").to_string();
        let note = c.ask("programs.find", json!({ "paths": [notepad_path()], "names": ["메모장"] })).await.unwrap_or(json!({}));
        check(
            found["found"][0]["sure"] == json!(true) && !key.is_empty() && note["reason"] == json!("windows"),
            "설치 목록에서 찾기 (programs.find)",
            format!("{}ms · {} · 메모장 → {} {made}", ms(t.elapsed()), found["found"][0]["name"], note["reason"]),
            &mut md,
        );
        let nc = c.ask("programs.remove", json!({ "key": key })).await;
        let job = c.ask("programs.remove", json!({ "key": key, "confirmed": true })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let asking = c.wait_event(|e| e["event"] == json!("job.progress") && e["job"] == json!(job.clone()), Duration::from_secs(10)).await;
        let mut closed = false;
        let t = Instant::now();
        while t.elapsed() < Duration::from_secs(15) && !closed {
            closed = close_window_titled("프로그램 제거");
            if !closed {
                tokio::time::sleep(Duration::from_millis(300)).await;
            }
        }
        let done = c.wait_job(&job, Duration::from_secs(30)).await.unwrap_or(json!({}));
        let again = c.ask("programs.find", json!({ "paths": [app_exe.to_string_lossy()] })).await.unwrap_or(json!({}));
        check(
            nc.as_ref().is_err_and(|e| e.starts_with("needs_confirm")) && closed && done["result"]["declined"] == json!(true)
                && again["found"][0]["key"] == json!(key.clone()) && app_exe.is_file(),
            "프로그램 제거 → 방주 확인 창 (닫으면 [취소], 안 지움)",
            format!("창 찾음 {closed} · 단계 {} · {}", asking.map(|a| a["phase"].to_string()).unwrap_or_default(), done["result"]["message"]),
            &mut md,
        );
        let _ = reg(r#"import winreg
winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Uninstall\MoaSelftestLantern', winreg.KEY_WOW64_64KEY)"#);
        // 게임 지우기: 보관함으로 → 모아 줄도 빠짐 → [기록]에서 되돌리면 돌아옴
        let gl7 = c.ask("games.list", json!({})).await.unwrap_or(json!({}));
        let mut lib = crate::library::Library::default();
        let g0 = sync(&mut lib, &gl7);
        let info = c.ask("games.remove_info", json!({ "path": game.to_string_lossy() })).await.unwrap_or(json!({}));
        let what = if info["archive"].as_str().unwrap_or("").is_empty() { "folder" } else { "both" };
        let job = c.ask("games.remove", json!({ "path": game.to_string_lossy(), "what": what, "confirmed": true })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let done = c.wait_job(&job, Duration::from_secs(60)).await.unwrap_or(json!({}));
        let gone = !game.exists();
        let gl8 = c.ask("games.list", json!({})).await.unwrap_or(json!({}));
        let g1 = sync(&mut lib, &gl8);
        let job = c.ask("history.restore", json!({ "batches": [done["result"]["batch"]], "confirmed": true })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let back = c.wait_job(&job, Duration::from_secs(60)).await.unwrap_or(json!({}));
        let gl9 = c.ask("games.list", json!({})).await.unwrap_or(json!({}));
        let g2 = sync(&mut lib, &gl9);
        check(
            g0 == (1, 0) && info["block"].is_null() && done["result"]["moved"] == json!(true) && gone && g1 == (0, 1)
                && game.join("RPG_RT.exe").is_file() && g2 == (1, 0),
            "게임 지우기 → 보관함 → 되돌리기 (games.remove · 모아 줄도 따라감)",
            format!("{what} · {} · 모아 줄 {g0:?} → {g1:?} → {g2:?} · 되돌림 {}", done["result"], back["result"]["ok"]),
            &mut md,
        );
        // PC 상태: 이어서 부르면 기다리지 않는다 + 많이 쓰는 프로그램
        let t = Instant::now();
        let h1 = c.ask("health.status", json!({ "top": 5 })).await.unwrap_or(json!({}));
        let first = t.elapsed();
        tokio::time::sleep(Duration::from_millis(700)).await;
        let t = Instant::now();
        let h2 = c.ask("health.status", json!({ "top": 5 })).await.unwrap_or(json!({}));
        let second = t.elapsed();
        check(
            h2["top"].as_array().map(|a| a.len()) == Some(5) && h2["top"][0]["mem"].as_u64().unwrap_or(0) > 0 && second < Duration::from_secs(2),
            "PC 상태 이어서 보기 (많이 쓰는 프로그램 5개)",
            format!("처음 {}ms → 다음 {}ms · CPU {}% → {}% · {}", ms(first), ms(second), h1["cpu_pct"], h2["cpu_pct"], h2["top"][0]["name"]),
            &mut md,
        );
        // 0.9.0: 용량 보기 — 볼 곳 → 계산(진동벨에 어느 폴더인지) → 안으로 → 큰 파일 → 다시 계산하면 옛 번호는 거절 → 빼기
        let us = out_dir().join("용량 시험"); // 방주 데이터 폴더 밖에 (그 안의 것은 방주가 옮기지 않는다)
        let _ = std::fs::create_dir_all(us.join("영상").join("여행"));
        let _ = std::fs::write(us.join("영상").join("여행").join("바다.mp4"), vec![1u8; 700_000]);
        let _ = std::fs::write(us.join("메모.txt"), "x");
        let root = us.to_string_lossy().to_string();
        let first = c.ask("usage.dir", json!({ "path": root })).await; // 아직 계산 안 함
        let t = Instant::now();
        let job = c.ask("usage.scan", json!({ "path": root })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let ended = c.wait_job(&job, Duration::from_secs(60)).await.unwrap_or(json!({}));
        let took = t.elapsed();
        let about = c.events.iter().find(|e| e["job"] == json!(job) && e["event"] == json!("job.progress")).map(|e| e["about"].clone());
        let d = c.ask("usage.dir", json!({ "path": root })).await.unwrap_or(json!({}));
        let inner = c.ask("usage.dir", json!({ "path": root, "dir": d["rows"][0]["id"], "stamp": d["stamp"] })).await.unwrap_or(json!({}));
        let big = c.ask("usage.big", json!({ "path": root, "stamp": d["stamp"] })).await.unwrap_or(json!({}));
        let job = c.ask("usage.scan", json!({ "path": root })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let again = c.wait_job(&job, Duration::from_secs(60)).await.unwrap_or(json!({}));
        let stale = c.ask("usage.dir", json!({ "path": root, "dir": d["rows"][0]["id"], "stamp": d["stamp"] })).await;
        // 0.10.0: 보관함으로 — 확인 없이는 거절, 윈도우 폴더는 못 옮김, 옮기면 결과에서 빠지고 [기록]에서 되돌아온다
        let movie = us.join("영상");
        let ask = json!({ "path": root, "items": [movie.to_string_lossy()] });
        let see = c.ask("usage.hold_check", ask.clone()).await.unwrap_or(json!({}));
        let bare = c.ask("usage.hold", ask).await;
        let job = c.ask("usage.hold", json!({ "path": root, "items": [movie.to_string_lossy()], "confirmed": true })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let held = c.wait_job(&job, Duration::from_secs(60)).await.unwrap_or(json!({}));
        let gone = !movie.exists();
        let less = c.ask("usage.dir", json!({ "path": root })).await.unwrap_or(json!({}));
        let job = c.ask("history.restore", json!({ "batches": [held["result"]["batch"]], "confirmed": true })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let back = c.wait_job(&job, Duration::from_secs(60)).await.unwrap_or(json!({}));
        check(
            see["items"][0]["level"] == json!("caution") && bare.is_err() && held["result"]["ok"] == json!(1) && gone
                && less["dir"]["size"] == json!(1) && less["held"]["count"] == json!(1) && back["result"]["ok"] == json!(1)
                && movie.join("여행").join("바다.mp4").is_file(),
            "용량 보기에서 보관함으로 → 되돌리기 (usage.hold_check · hold)",
            format!("판단 {} · 확인 없이 {bare:?} · {} · 남은 크기 {} · 되돌리기 {}", see["items"][0], held["result"], less["dir"]["size"], back["result"]["ok"]),
            &mut md,
        );
        let job = c.ask("usage.scan", json!({ "path": root })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let _ = c.wait_job(&job, Duration::from_secs(60)).await;
        let p = c.ask("usage.places", json!({})).await.unwrap_or(json!({}));
        let drives = p["drives"].as_array().map(|a| a.len()).unwrap_or(0);
        let has = p["folders"].as_array().is_some_and(|a| a.iter().any(|f| f["path"] == json!(root) && f["saved"]["files"] == json!(2)));
        let out = c.ask("usage.forget", json!({ "path": root })).await;
        let p2 = c.ask("usage.places", json!({})).await.unwrap_or(json!({}));
        check(
            first.is_err() && ended["event"] == json!("job.done") && about == Some(json!(root)) && d["dir"]["size"] == json!(700_001)
                && inner["rows"][0]["name"] == json!("여행") && big["files"][0]["folder"] == json!("영상\\여행")
                && again["event"] == json!("job.done") && stale.is_err() && drives > 0 && has && out.is_ok()
                && p2["folders"].as_array().is_some_and(|a| a.is_empty()) && us.join("메모.txt").is_file(),
            "용량 보기 (usage.places · scan · dir · big · forget)",
            format!("{}ms · 드라이브 {drives}개 · {} · 다시 계산 {} · 옛 번호 {stale:?} · 빼기 {out:?}", ms(took), ended["result"], again["event"]),
            &mut md,
        );
        // 0.11.0: 파일 찾기 — 시험기에는 Everything이 없다: 폴더 안 보기 · 직접 훑기 · 보관함으로 → 되돌리기
        // (진짜 Everything 으로 찾는 것은 방주 윈도우 시험의 tests/win/test_real_everything.py)
        let menu_ok = ["search.status", "search.start", "search.find", "search.walk", "search.hold_check", "search.hold"]
            .iter()
            .all(|m| card["menu"].as_array().is_some_and(|a| a.iter().any(|x| x["cmd"] == json!(m))));
        let st = c.ask("search.status", json!({})).await.unwrap_or(json!({}));
        let list = c.ask("search.find", json!({ "folder": root, "sort": "name" })).await.unwrap_or(json!({}));
        let off = c.ask("search.find", json!({ "text": "바다" })).await.unwrap_or(json!({}));
        let job = c.ask("search.walk", json!({ "folder": root, "text": "바다", "kind": "video" })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let walk = c.wait_job(&job, Duration::from_secs(60)).await.unwrap_or(json!({}));
        let sea = movie.join("여행").join("바다.mp4");
        let ask = json!({ "items": [sea.to_string_lossy()] });
        let see = c.ask("search.hold_check", ask.clone()).await.unwrap_or(json!({}));
        let windows = c.ask("search.hold_check", json!({ "items": [notepad_path()] })).await.unwrap_or(json!({}));
        let bare = c.ask("search.hold", ask).await;
        let job = c.ask("search.hold", json!({ "items": [sea.to_string_lossy()], "confirmed": true })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let held = c.wait_job(&job, Duration::from_secs(60)).await.unwrap_or(json!({}));
        let gone = !sea.exists();
        let job = c.ask("history.restore", json!({ "batches": [held["result"]["batch"]], "confirmed": true })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let back = c.wait_job(&job, Duration::from_secs(60)).await.unwrap_or(json!({}));
        check(
            menu_ok && list["rows"][0]["name"] == json!("영상") && list["rows"][0]["type"] == json!("dir") && list["engine"] == json!("folder")
                && (st["running"] == json!(true) || off["engine"] == json!("off"))
                && walk["result"]["rows"][0]["path"] == json!(sea.to_string_lossy()) && walk["result"]["rows"][0]["kind"] == json!("video"),
            "파일 찾기 (search.status · find · walk)",
            format!("{st} · 폴더 안 {} · Everything 없이 {} · 훑기 {}", list["total"], off["engine"], walk["result"]["rows"][0]),
            &mut md,
        );
        check(
            see["items"][0]["level"] == json!("caution") && windows["items"][0]["level"] == json!("block") && bare.is_err()
                && held["result"]["ok"] == json!(1) && gone && back["result"]["ok"] == json!(1) && sea.is_file(),
            "파일 찾기에서 보관함으로 → 되돌리기 (search.hold_check · hold)",
            format!("판단 {} · 윈도우 파일 {} · 확인 없이 {bare:?} · {} · 되돌리기 {}", see["items"][0], windows["items"][0]["reasons"], held["result"], back["result"]["ok"]),
            &mut md,
        );
        // 0.12.0: 이름 바꾸기 — 미리 보기는 파일을 안 건드리고, 확인 없이는 거절, 윈도우 파일은 막고, 바꾼 뒤 [기록]에서 되돌린다
        let rn = out_dir().join("이름 시험");
        let _ = std::fs::remove_dir_all(&rn);
        let deep = rn.join("아주 긴 폴더 이름 ".repeat(12).trim()).join("또 긴 폴더 이름 ".repeat(12).trim()); // 260자 넘는 경로
        let long = std::path::PathBuf::from(format!(r"\\?\{}", deep.display()));
        let _ = std::fs::create_dir_all(&long);
        let names = ["사진 10.JPG", "사진 2.JPG"];
        for n in names {
            let _ = std::fs::write(rn.join(n), "x");
            let _ = std::fs::write(long.join(n), "x");
        }
        let two: Vec<String> = names.iter().map(|n| rn.join(n).to_string_lossy().to_string()).collect();
        let mut four = two.clone();
        four.extend(names.iter().map(|n| deep.join(n).to_string_lossy().to_string()));
        four.push(notepad_path());
        let got = c.ask("rename.collect", json!({ "paths": [rn.to_string_lossy()], "inside": "files" })).await.unwrap_or(json!({}));
        let args = json!({ "paths": four, "order": "name", "options": { "find": "사진", "replace": "제주", "number": true, "ext_mode": "lower" } });
        let pv = c.ask("rename.preview", args.clone()).await.unwrap_or(json!({}));
        let row = |i: usize| pv["rows"].as_array().and_then(|a| a.iter().find(|r| r[0] == json!(i)).cloned()).unwrap_or(json!(null));
        let mut go = args.clone();
        go["digest"] = pv["digest"].clone();
        let bare = c.ask("rename.apply", go.clone()).await;
        go["confirmed"] = json!(true);
        let same = two.iter().all(|p| Path::new(p).is_file());
        let job = c.ask("rename.apply", go.clone()).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let done = c.wait_job(&job, Duration::from_secs(60)).await.unwrap_or(json!({}));
        let made = rn.join("제주 2_001.jpg").is_file() || rn.join("제주 2_002.jpg").is_file();
        let job = c.ask("rename.apply", go).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let twice = c.wait_job(&job, Duration::from_secs(60)).await.unwrap_or(json!({}));
        let job = c.ask("history.restore", json!({ "batches": [done["result"]["batch"]], "confirmed": true })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let back = c.wait_job(&job, Duration::from_secs(60)).await.unwrap_or(json!({}));
        check(
            got["rows"].as_array().map(|a| a.len()) == Some(2) && pv["counts"]["ok"] == json!(4) && row(4)[2] == json!("bad") && bare.is_err() && same
                && done["result"]["ok"] == json!(4) && done["result"]["paths"][4] == json!(notepad_path()) && made
                && twice["error"]["reason"] == json!("stale") && back["result"]["ok"] == json!(4) && two.iter().all(|p| Path::new(p).is_file()),
            "이름 바꾸기 → 되돌리기 (rename.collect · preview · apply, 260자 넘는 경로도)",
            format!("미리 보기 {} · 메모장 {} · 확인 없이 {bare:?} · 바꾼 것 {} · 다시 누르면 {} · 되돌리기 {}", pv["counts"], row(4)[3], done["result"]["ok"], twice["error"]["reason"], back["result"]["ok"]),
            &mut md,
        );
        let _ = std::fs::remove_dir_all(std::path::PathBuf::from(format!(r"\\?\{}", rn.display()))); // 결과 묶음에 긴 경로가 들어가지 않게
        // 0.13.0: 파일 변환 — 폴더에서 바꿀 수 있는 것만 모으고, 확인 없이는 거절, 새 파일을 만든 뒤 원본만 보관함으로, [기록]에서 되돌린다
        let cv = out_dir().join("변환 시험");
        let _ = std::fs::remove_dir_all(&cv);
        let _ = std::fs::create_dir_all(cv.join("안쪽"));
        let pics = [cv.join("그림 1.png"), cv.join("안쪽").join("그림 2.png")];
        for p in &pics {
            let _ = std::fs::write(p, include_bytes!("../icons/icon.png"));
        }
        let _ = std::fs::write(cv.join("깨짐.png"), "x");
        let _ = std::fs::write(cv.join("메모.txt"), "x");
        let tools = c.ask("convert.tools", json!({})).await.unwrap_or(json!({}));
        let got = c.ask("convert.collect", json!({ "paths": [cv.to_string_lossy()] })).await.unwrap_or(json!({}));
        let paths: Vec<String> = got["rows"].as_array().map(|a| a.iter().filter_map(|r| r["path"].as_str().map(String::from)).collect()).unwrap_or_default();
        let desc = c.ask("convert.info", json!({ "paths": paths })).await.unwrap_or(json!({}));
        let mut go = json!({ "paths": paths, "image": { "format": "webp", "size": "scale:0.5" }, "move_originals": true });
        let bare = c.ask("convert.run", go.clone()).await;
        go["confirmed"] = json!(true);
        let job = c.ask("convert.run", go).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let done = c.wait_job(&job, Duration::from_secs(90)).await.unwrap_or(json!({}));
        let st = c.ask("convert.status", json!({})).await.unwrap_or(json!({}));
        let made = pics.iter().all(|p| p.with_extension("webp").is_file());
        let moved = pics.iter().all(|p| !p.exists()) && cv.join("깨짐.png").is_file();
        let job = c.ask("history.restore", json!({ "batches": [st["batch"]], "confirmed": true })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let back = c.wait_job(&job, Duration::from_secs(60)).await.unwrap_or(json!({}));
        check(
            tools["choices"]["image_formats"].as_array().is_some_and(|a| a.len() > 3) && paths.len() == 3
                && desc["rows"][0]["desc"].as_str().is_some_and(|d| d.starts_with("PNG")) && bare.is_err()
                && done["result"]["ok"] == json!(2) && done["result"]["bad"] == json!(1) && st["state"] == json!("done") && made && moved
                && back["result"]["ok"] == json!(2) && pics.iter().all(|p| p.is_file()),
            "파일 변환 → 원본 되돌리기 (convert.collect · info · run · status)",
            format!("ffmpeg {} · 모은 것 {} · 확인 없이 {bare:?} · 결과 {} · 줄 {} · 되돌리기 {}", tools["ffmpeg"], paths.len(), done["result"], st["rows"], back["result"]["ok"]),
            &mut md,
        );
        // 0.14.0: 찌꺼기·깨진 파일 — 찾기만으로는 아무것도 안 바뀌고, 확인 없이는 거절, 옮기기와 확장자 고치기를 [기록]에서 되돌린다
        let jk = out_dir().join("찌꺼기 시험");
        let _ = std::fs::remove_dir_all(&jk);
        let _ = std::fs::create_dir_all(jk.join("빈 것"));
        let png: &[u8] = include_bytes!("../icons/icon.png");
        // 1.15.0 에서 'database is locked' 로 멈춘 자리: 사진·압축파일과 영상을 한 번에 확인
        let clip = [&b"\0\0\0\x18ftypmp42\0\0\0\0mp42isom"[..], &[0u8; 4096][..]].concat();
        let files: [(&str, &[u8]); 8] = [
            ("깨진 영상.mp4", &clip),
            ("산책.jpg", png), // 실제로는 PNG
            ("겹침.jpg", png),
            ("겹침.png", png),
            ("잘림.png", &png[..png.len() / 2]),
            ("페이지.mp4", b"<!DOCTYPE html><html><body>404</body></html>"),
            ("잘린 압축.zip", b"PK\x03\x04\x14\0\0\0\x08\0 cut here"),
            ("메모.txt", b"hello"),
        ];
        let old = std::time::SystemTime::now() - Duration::from_secs(3600); // 방금 바뀐 파일은 보지 않으니까
        for (n, data) in files {
            let _ = std::fs::write(jk.join(n), data);
            if let Ok(f) = std::fs::File::options().write(true).open(jk.join(n)) {
                let _ = f.set_modified(old);
            }
        }
        let list = |d: &Path| {
            let mut v: Vec<String> = std::fs::read_dir(d).map(|r| r.flatten().map(|e| e.file_name().to_string_lossy().to_string()).collect()).unwrap_or_default();
            v.sort();
            v
        };
        let before = list(&jk);
        let opt = c.ask("junk.options", json!({})).await.unwrap_or(json!({}));
        let kinds = ["empty_dir", "zero", "partial", "wrong_ext", "broken_image", "broken_archive", "broken_video"];
        let job = c.ask("junk.scan", json!({ "folders": [jk.to_string_lossy()], "kinds": kinds })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let found = c.wait_job(&job, Duration::from_secs(90)).await.unwrap_or(json!({}));
        let res = c.ask("junk.result", json!({})).await.unwrap_or(json!({}));
        let id = |name: &str| res["rows"].as_array().and_then(|a| a.iter().find(|r| r[2].as_str().is_some_and(|p| p.ends_with(name))).cloned()).unwrap_or(json!(null));
        let zip_ok = opt["seven_zip"] != json!(true) || id("잘린 압축.zip")[1] == json!("broken_archive");
        let clip_ok = opt["ffmpeg"] != json!(true) || id("깨진 영상.mp4")[1] == json!("broken_video");
        let hold = [id("잘림.png")[0].clone(), id("페이지.mp4")[0].clone(), id("빈 것")[0].clone()];
        let fix = [id("산책.jpg")[0].clone(), id("\\겹침.jpg")[0].clone()];
        let bare = c.ask("junk.hold", json!({ "scan": res["scan"], "items": hold })).await;
        let same = list(&jk) == before;
        let job = c.ask("junk.hold", json!({ "scan": res["scan"], "items": hold, "confirmed": true })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let held = c.wait_job(&job, Duration::from_secs(60)).await.unwrap_or(json!({}));
        let job = c.ask("junk.fix", json!({ "scan": res["scan"], "items": fix, "confirmed": true })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let fixed = c.wait_job(&job, Duration::from_secs(60)).await.unwrap_or(json!({}));
        let after = list(&jk);
        let job = c.ask("history.restore", json!({ "batches": [held["result"]["batch"], fixed["result"]["batch"]], "confirmed": true })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let back = c.wait_job(&job, Duration::from_secs(60)).await.unwrap_or(json!({}));
        let mut want = vec!["겹침 (1).png", "겹침.png", "깨진 영상.mp4", "메모.txt", "산책.png", "잘린 압축.zip"];
        want.sort();
        check(
            id("잘림.png")[1] == json!("broken_image") && id("페이지.mp4")[1] == json!("wrong_ext") && id("산책.jpg")[8] == json!("산책.png") && zip_ok && clip_ok && found["event"] == json!("job.done")
                && id("메모.txt").is_null() && bare.is_err() && same
                && held["result"]["ok"] == json!(3) && fixed["result"]["ok"] == json!(2) && after == want && back["result"]["ok"] == json!(5) && list(&jk) == before,
            "찌꺼기·깨진 파일 → 옮기기·확장자 고치기 → 되돌리기 (junk.scan · result · hold · fix)",
            format!("7-Zip {} · ffmpeg {} · 찾은 것 {} · 확인 없이 {bare:?} · 옮김 {} · 고침 {} · 남은 것 {after:?} · 되돌리기 {}", opt["seven_zip"], opt["ffmpeg"], found["result"]["total"], held["result"]["ok"], fixed["result"]["ok"], back["result"]["ok"]),
            &mut md,
        );
        // 0.15.0: 작업 관리 — 목록은 읽기만, 확인 없이는 거절, 방주 자신은 막고, 메모장은 '닫기'로 꺼진다
        let find = |l: &serde_json::Value, exe: &str| l["rows"].as_array().and_then(|a| a.iter().find(|r| r["exe"].as_str().is_some_and(|e| e.eq_ignore_ascii_case(exe))).cloned()).unwrap_or(json!(null));
        let pad = std::process::Command::new(notepad_path()).spawn();
        let mut list = json!({});
        for _ in 0..20 {
            tokio::time::sleep(Duration::from_millis(500)).await;
            list = c.ask("tasks.list", json!({})).await.unwrap_or_else(|e| json!({ "error": e }));
            if find(&list, "notepad.exe")["windows"].as_u64().is_some_and(|n| n > 0) {
                break;
            }
        }
        let note = find(&list, "notepad.exe");
        let myself = list["rows"].as_array().and_then(|a| a.iter().find(|r| r["safety"] == json!("self")).cloned()).unwrap_or(json!(null));
        let core = find(&list, "csrss.exe");
        // 0.16.0: 앱 · 윈도우 프로세스로 나뉘는지, 그 실행 파일의 아이콘이 나오는지
        let count = |k: &str| list["rows"].as_array().map_or(0, |a| a.iter().filter(|r| r["kind"] == json!(k)).count());
        let apps: Vec<String> = list["rows"].as_array().map(|a| a.iter().filter(|r| r["kind"] == json!("app")).filter_map(|r| r["exe"].as_str().map(str::to_string)).collect()).unwrap_or_default();
        let paths: Vec<String> = list["rows"].as_array().map(|a| a.iter().filter_map(|r| r["path"].as_str().map(str::to_string)).filter(|p| !p.is_empty()).collect()).unwrap_or_default();
        let t = Instant::now();
        let icons = crate::icons::file_icons(&paths, &out_dir().join("목록 아이콘"));
        let took = ms(t.elapsed());
        let pad_icon = note["path"].as_str().and_then(|p| icons.get(p)).is_some_and(|f| std::fs::metadata(f).is_ok_and(|m| m.len() > 200));
        check(
            note["kind"] == json!("app") && (core.is_null() || core["kind"] == json!("windows")) && count("back") > 0 && count("windows") > 0 && pad_icon,
            "작업 관리 나누기와 아이콘 (kind · file_icons)",
            format!("앱 {}개 {apps:?} · 백그라운드 {} · 윈도우 {} · 아이콘 {}/{}개 {took}ms · 메모장 {} {pad_icon}", count("app"), count("back"), count("windows"), icons.len(), paths.len(), note["kind"]),
            &mut md,
        );
        let info = c.ask("tasks.info", json!({ "key": note["key"] })).await.unwrap_or(json!({}));
        let bare = c.ask("tasks.end", json!({ "items": [note["key"]] })).await;
        let early = c.ask("tasks.kill", json!({ "items": [note["key"]], "confirmed": true })).await;
        let mine = match c.ask("tasks.end", json!({ "items": [myself["key"]], "confirmed": true })).await {
            Ok(v) => c.wait_job(&proto::job_id(&v).unwrap_or_default(), Duration::from_secs(30)).await.unwrap_or(json!({})),
            Err(e) => json!({ "event": "job.failed", "error": e }),
        };
        let job = c.ask("tasks.end", json!({ "items": [note["key"]], "confirmed": true })).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let ended = c.wait_job(&job, Duration::from_secs(40)).await.unwrap_or(json!({}));
        let gone = find(&c.ask("tasks.list", json!({})).await.unwrap_or(json!({})), "notepad.exe").is_null();
        if let Ok(mut p) = pad {
            let _ = p.kill(); // 이미 꺼졌으면 아무 일도 없다
            let _ = p.wait();
        }
        let boot = c.ask("tasks.startup", json!({})).await;
        check(
            note["lock"] == json!("") && !myself.is_null() && myself["lock"] != json!("") && (core.is_null() || core["lock"] != json!(""))
                && info["procs"].as_array().is_some_and(|a| !a.is_empty()) && bare.is_err() && early.is_err() && mine["event"] == json!("job.failed")
                && ended["result"]["closed"].as_array().is_some_and(|a| a.len() == 1) && gone && boot.as_ref().is_ok_and(|b| b["rows"].is_array()),
            "작업 관리 → 메모장 닫기 (tasks.list · info · end · startup)",
            format!("프로그램 {}개 · 메모장 창 {} · 확인 없이 {bare:?} · 바로 강제로 {early:?} · 방주 자신 {} {} · 닫음 {} · 시작할 때 켜지는 것 {}개",
                list["rows"].as_array().map_or(0, |a| a.len()), note["windows"], mine["event"], mine["error"], ended["result"], boot.as_ref().ok().and_then(|b| b["rows"].as_array().map(|a| a.len())).unwrap_or(0)),
            &mut md,
        );
        // 0.16.0: 프로그램 지우기 — 진짜 설치 목록 읽기, 전체 레지스트리에서 찾기(읽기만), 남은 폴더 찾기는 중간에 중지, 확인 없이는 거절
        let t = Instant::now();
        let pl = c.ask("programs.list", json!({})).await.unwrap_or_else(|e| json!({ "error": e }));
        let pl_ms = ms(t.elapsed());
        let prows = pl["rows"].as_array().cloned().unwrap_or_default();
        let picons: Vec<String> = prows.iter().filter_map(|r| r["icon"].as_str().map(str::to_string)).filter(|p| !p.is_empty()).collect();
        let pgot = crate::icons::file_icons(&picons, &out_dir().join("목록 아이콘"));
        let pinfo = c.ask("programs.info", json!({ "key": prows.first().map(|r| r["key"].clone()) })).await;
        let job = c.ask("programs.orphans", json!({})).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let t = Instant::now();
        let job2 = c.ask("programs.traces", json!({})).await.ok().and_then(|v| proto::job_id(&v)).unwrap_or_default();
        let traces = c.wait_job(&job2, Duration::from_secs(180)).await.unwrap_or(json!({}));
        let tr_ms = ms(t.elapsed());
        let _ = c.ask("job.cancel", json!({ "job": job })).await;
        let orphans = c.wait_job(&job, Duration::from_secs(60)).await.unwrap_or(json!({}));
        let bare = c.ask("programs.clean", json!({ "token": traces["result"]["token"], "ids": [0] })).await;
        let gone = c.ask("programs.remove", json!({ "keys": ["HKLM\\SOFTWARE\\Microsoft"], "confirmed": true })).await;
        check(
            prows.len() > 5 && pgot.len() > 1 && pinfo.is_ok() && traces["event"] == json!("job.done") && traces["result"]["whole"] == json!(true)
                && (orphans["event"] == json!("job.done") || orphans["error"]["code"] == json!("cancelled"))
                && bare.as_ref().is_err_and(|e| e.starts_with("needs_confirm")) && gone.as_ref().is_err_and(|e| e.starts_with("bad_args")),
            "프로그램 지우기 (programs.list · info · orphans · traces)",
            format!("프로그램 {}개 {pl_ms}ms · 아이콘 {}/{}개 · 남은 레지스트리 {}개 {tr_ms}ms · 남은 폴더 {} {} · 확인 없이 {bare:?} · 설치 목록이 아닌 곳 {gone:?}",
                prows.len(), pgot.len(), picons.len(), traces["result"]["total_items"], orphans["event"], orphans["result"]["total_items"]),
            &mut md,
        );
        // [열기]는 보기·듣기만 하는 파일만 (프로그램은 거절)
        let exe = us.join("가짜.exe");
        let _ = std::fs::write(&exe, "x");
        let no = crate::commands::open_file(exe.to_string_lossy().to_string());
        let gone = crate::commands::open_file(us.join("없음.mp4").to_string_lossy().to_string());
        check(no.is_err() && gone.is_err(), "[열기]가 프로그램 파일은 거절", format!("{no:?} · {gone:?}"), &mut md);
        let me = std::env::current_exe().map(|p| p.to_string_lossy().to_lowercase()).unwrap_or_default();
        let running = crate::shell::running_exe_paths();
        check(
            running.iter().any(|r| r.to_lowercase() == me),
            "실행 중인 프로그램 목록 (게임 탭 '실행 중')",
            format!("{}개 · 이 시험 프로그램 있음 {}", running.len(), running.iter().any(|r| r.to_lowercase() == me)),
            &mut md,
        );
        // 5) 끄기 → 파이프가 닫힘
        let q = c.ask("engine.quit", json!({})).await;
        let t = Instant::now();
        let mut gone = false;
        while t.elapsed() < Duration::from_secs(15) {
            if engine::open_pipe(&name).await.is_err() {
                gone = true;
                break;
            }
            tokio::time::sleep(Duration::from_millis(300)).await;
        }
        check(q.is_ok() && gone, "engine.quit 로 꺼짐", format!("{q:?} · {}ms", ms(t.elapsed())), &mut md);
        // 6) 다시 켜서 방주 창 열기 (모아의 '방주 화면 열기')
        let _ = engine::launch(&dir);
        let Some(mut c2) = BangjuClient::open(&name, Duration::from_secs(60)).await else {
            check(false, "다시 켜기", "60초 안에 파이프가 안 열림".into(), &mut md);
            return;
        };
        let card2 = c2.ask("hello", proto::hello_args(env!("CARGO_PKG_VERSION"))).await.unwrap_or(json!({}));
        if let Some(p) = card2.get("pid").and_then(|v| v.as_u64()) {
            pids.push(p);
        }
        crate::shell::allow_foreground();
        let t = Instant::now();
        let shown = c2.ask("show", json!({ "tab": "games" })).await;
        let after = c2.ask("hello", proto::hello_args(env!("CARGO_PKG_VERSION"))).await.unwrap_or(json!({}));
        check(
            shown.as_ref().is_ok_and(|s| s["tab"] == json!("games")) && after["window"] == json!(true),
            "방주 창 열기 (show games)",
            format!("{}ms · {shown:?} · 창 {}", ms(t.elapsed()), after["window"]),
            &mut md,
        );
        let wev = c2.wait_event(|e| proto::event_window(e) == Some(true), Duration::from_secs(5)).await;
        check(wev.is_some(), "창이 열렸다는 알림 (changed window)", format!("{wev:?}"), &mut md);
        // 0.9.0: 폴더 하나로 할 일을 방주 창에서 (용량 보기 → 중복 찾기 등) — 빈 폴더 찾기로 시험
        let act = c2.ask("show", json!({ "action": "junk", "path": data.to_string_lossy() })).await;
        let bad = c2.ask("show", json!({ "action": "junk", "path": "Z:\\없는 폴더" })).await;
        check(act.as_ref().is_ok_and(|a| a["tab"] == json!("folders")) && bad.is_err(), "폴더로 할 일 열기 (show action)", format!("{act:?} · {bad:?}"), &mut md);
        let busy = c2.ask("engine.quit", json!({})).await;
        check(busy.as_ref().is_err_and(|e| e.starts_with("busy")), "창이 열려 있으면 engine.quit 거절", format!("{busy:?}"), &mut md);
    });
    for p in pids {
        kill_pid(p);
    }
    write_section("7-bangju", &md);
    assert!(fails.is_empty(), "방주와 같이 시험에서 실패: {fails:?} (7-bangju.md)");
}
