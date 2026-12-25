//! All direct Windows API calls live here, so the rest of the code stays
//! plain Rust. Each function has a non-Windows stub at the bottom so the
//! crate still type-checks on other systems.
//!
//! COM note: call `com_init()` once at the start of any thread that uses
//! `resolve_lnk`, `extract_icon_rgba` or `apps_folder`.
//!
//! Nothing here starts hidden helper programs (no PowerShell, no cmd): that
//! is a common rule of this project, to avoid antivirus false alarms.

use std::path::Path;

#[cfg(windows)]
mod imp {
    use std::ffi::c_void;
    use std::os::windows::process::CommandExt;
    use std::path::Path;
    use windows::core::{Interface, HSTRING, PCWSTR, PWSTR};
    use windows::Win32::Foundation::{PROPERTYKEY, SIZE};
    use windows::Win32::Graphics::Gdi::{
        CreateCompatibleDC, DeleteDC, DeleteObject, GetDIBits, GetObjectW, BITMAP, BITMAPINFO,
        BITMAPINFOHEADER, BI_RGB, DIB_RGB_COLORS, HGDIOBJ,
    };
    use windows::Win32::Storage::FileSystem::WIN32_FIND_DATAW;
    use windows::Win32::System::Com::{
        CoCreateInstance, CoInitializeEx, CoTaskMemFree, IBindCtx, IPersistFile,
        CLSCTX_INPROC_SERVER, COINIT_APARTMENTTHREADED, STGM_READ,
    };
    use windows::Win32::UI::Shell::{
        BHID_EnumItems, FOLDERID_AppsFolder, IEnumShellItems, IShellItem, IShellItem2,
        IShellItemImageFactory, IShellLinkW, SHCreateItemFromParsingName, SHGetKnownFolderItem,
        ShellExecuteW, ShellLink, KF_FLAG_DEFAULT, SIGDN_NORMALDISPLAY, SIIGBF, SIIGBF_BIGGERSIZEOK,
        SIIGBF_ICONONLY, SIIGBF_RESIZETOFIT, SIIGBF_THUMBNAILONLY,
    };
    use windows::Win32::UI::WindowsAndMessaging::SW_SHOWNORMAL;

    /// Let the next window another program shows come to the front (방주's window after
    /// Moa asks it to open). Windows otherwise keeps it behind the active window.
    pub fn allow_foreground() {
        use windows::Win32::UI::WindowsAndMessaging::{AllowSetForegroundWindow, ASFW_ANY};
        unsafe {
            let _ = AllowSetForegroundWindow(ASFW_ANY);
        }
    }

    /// 0.18.0: this helper (ffmpeg) ends when Moa ends, even if Moa is closed by force. Everything put into the job
    /// is ended by Windows when the last handle to the job goes away, and ours is the only one.
    pub fn own_child(child: &std::process::Child) {
        use std::os::windows::io::AsRawHandle;
        use std::sync::OnceLock;
        use windows::Win32::Foundation::HANDLE;
        use windows::Win32::System::JobObjects::{
            AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation, SetInformationJobObject,
            JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
        };
        static JOB: OnceLock<Option<isize>> = OnceLock::new();
        let job = JOB.get_or_init(|| unsafe {
            let job = CreateJobObjectW(None, PCWSTR::null()).ok()?;
            let mut limits = JOBOBJECT_EXTENDED_LIMIT_INFORMATION::default();
            limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            SetInformationJobObject(job, JobObjectExtendedLimitInformation, &limits as *const _ as *const c_void, std::mem::size_of_val(&limits) as u32).ok()?;
            Some(job.0 as isize)
        });
        if let Some(job) = job {
            unsafe {
                let _ = AssignProcessToJobObject(HANDLE(*job as *mut c_void), HANDLE(child.as_raw_handle() as *mut c_void));
            }
        }
    }

    pub fn com_init() {
        // Returns S_FALSE if already initialized on this thread; both are fine.
        unsafe {
            let _ = CoInitializeEx(None, COINIT_APARTMENTTHREADED);
        }
    }

    fn wide_to_string(buf: &[u16]) -> String {
        let len = buf.iter().position(|&c| c == 0).unwrap_or(buf.len());
        String::from_utf16_lossy(&buf[..len])
    }

    /// Resolve a .lnk file to (target path, arguments). Target is empty for
    /// "advertised" shortcuts (MSI installs such as older Office versions).
    pub fn resolve_lnk(path: &Path) -> Option<(String, String)> {
        unsafe {
            let link: IShellLinkW = CoCreateInstance(&ShellLink, None, CLSCTX_INPROC_SERVER).ok()?;
            let file: IPersistFile = link.cast().ok()?;
            file.Load(&HSTRING::from(path.as_os_str()), STGM_READ).ok()?;
            let mut target = vec![0u16; 1024];
            let mut fd = WIN32_FIND_DATAW::default();
            // 0 = default flags: expand environment strings, return the long path.
            let _ = link.GetPath(&mut target, &mut fd, 0);
            let mut args = vec![0u16; 2048];
            let _ = link.GetArguments(&mut args);
            Some((wide_to_string(&target), wide_to_string(&args)))
        }
    }

    /// Render the shell icon of a file / folder / `shell:AppsFolder\...` item
    /// as RGBA pixels (the same icon Explorer shows). None = Windows gave nothing.
    pub fn extract_icon_rgba(source: &str, size: i32) -> Option<super::IconPixels> {
        shell_image(source, size, SIIGBF_ICONONLY | SIIGBF_BIGGERSIZEOK)
    }

    /// 0.17.0: the small picture Explorer shows for a photo, video or song (Windows keeps them itself).
    /// Fits inside `size` × `size`. None = Windows has no picture for this file.
    pub fn thumbnail_rgba(source: &str, size: i32) -> Option<super::IconPixels> {
        shell_image(source, size, SIIGBF_THUMBNAILONLY | SIIGBF_RESIZETOFIT)
    }

    fn shell_image(source: &str, size: i32, flags: SIIGBF) -> Option<super::IconPixels> {
        unsafe {
            let factory: IShellItemImageFactory =
                SHCreateItemFromParsingName(&HSTRING::from(source), None).ok()?;
            let hbmp = factory
                .GetImage(SIZE { cx: size, cy: size }, flags)
                .ok()?;
            let gdi: HGDIOBJ = hbmp.into();

            let mut bm = BITMAP::default();
            let got = GetObjectW(
                gdi,
                std::mem::size_of::<BITMAP>() as i32,
                Some(&mut bm as *mut _ as *mut c_void),
            );
            if got == 0 || bm.bmWidth <= 0 || bm.bmHeight <= 0 {
                let _ = DeleteObject(gdi);
                return None;
            }
            let (w, h) = (bm.bmWidth, bm.bmHeight);

            let mut info = BITMAPINFO {
                bmiHeader: BITMAPINFOHEADER {
                    biSize: std::mem::size_of::<BITMAPINFOHEADER>() as u32,
                    biWidth: w,
                    biHeight: -h, // negative = top-down rows
                    biPlanes: 1,
                    biBitCount: 32,
                    biCompression: BI_RGB.0,
                    ..Default::default()
                },
                ..Default::default()
            };
            let mut buf = vec![0u8; (w * h * 4) as usize];
            let hdc = CreateCompatibleDC(None);
            let lines = GetDIBits(
                hdc,
                hbmp,
                0,
                h as u32,
                Some(buf.as_mut_ptr() as *mut c_void),
                &mut info,
                DIB_RGB_COLORS,
            );
            let _ = DeleteDC(hdc);
            let _ = DeleteObject(gdi);
            if lines == 0 {
                return None;
            }

            // BGRA (premultiplied) -> RGBA (straight alpha)
            let has_alpha = buf.chunks_exact(4).any(|p| p[3] != 0);
            for p in buf.chunks_exact_mut(4) {
                let (b, g, r, a) = (p[0], p[1], p[2], p[3]);
                if !has_alpha {
                    p[0] = r;
                    p[2] = b;
                    p[3] = 255;
                    continue;
                }
                if a == 0 {
                    p.copy_from_slice(&[0, 0, 0, 0]);
                    continue;
                }
                let un = |c: u8| ((c as u32 * 255 + a as u32 / 2) / a as u32).min(255) as u8;
                p[0] = un(r);
                p[1] = un(g);
                p[2] = un(b);
            }
            Some(super::IconPixels {
                w: w as u32,
                h: h as u32,
                rgba: buf,
            })
        }
    }

    /// Launch something the way Explorer would (double-click semantics).
    /// `verb` is "open" or "runas" (run as administrator).
    pub fn shell_execute(
        target: &str,
        args: Option<&str>,
        work_dir: Option<&str>,
        verb: &str,
    ) -> Result<(), String> {
        let verb_w = HSTRING::from(verb);
        let target_w = HSTRING::from(target);
        let args_w = args.filter(|a| !a.is_empty()).map(HSTRING::from);
        let dir_w = work_dir.filter(|d| !d.is_empty()).map(HSTRING::from);
        let pcw = |h: &Option<HSTRING>| h.as_ref().map(|s| PCWSTR(s.as_ptr())).unwrap_or(PCWSTR::null());
        let result = unsafe {
            ShellExecuteW(
                None,
                &verb_w,
                &target_w,
                pcw(&args_w),
                pcw(&dir_w),
                SW_SHOWNORMAL,
            )
        };
        // ShellExecute returns a value > 32 on success.
        let code = result.0 as isize;
        if code > 32 {
            Ok(())
        } else {
            Err(match code {
                2 | 3 => "파일을 찾을 수 없어요. 프로그램이 삭제되었거나 옮겨졌을 수 있어요.".into(),
                5 => "권한이 없어요 (접근 거부).".into(),
                1223 => "실행이 취소되었어요.".into(),
                _ => format!("실행하지 못했어요 (오류 코드 {code})."),
            })
        }
    }

    /// 0.4.0: full paths of the programs running now (게임 탭의 '실행 중'). Only reads the process list
    /// (like Task Manager); processes we may not look at are skipped.
    pub fn running_exe_paths() -> Vec<String> {
        use windows::Win32::Foundation::CloseHandle;
        use windows::Win32::System::ProcessStatus::K32EnumProcesses;
        use windows::Win32::System::Threading::{
            OpenProcess, QueryFullProcessImageNameW, PROCESS_NAME_WIN32, PROCESS_QUERY_LIMITED_INFORMATION,
        };
        let mut pids = vec![0u32; 4096];
        let mut needed = 0u32;
        let ok = unsafe { K32EnumProcesses(pids.as_mut_ptr(), (pids.len() * 4) as u32, &mut needed) };
        if !ok.as_bool() {
            return Vec::new();
        }
        pids.truncate((needed / 4) as usize);
        let mut out = Vec::new();
        let mut buf = vec![0u16; 1024];
        for pid in pids.into_iter().filter(|p| *p > 4) {
            let Ok(h) = (unsafe { OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, pid) }) else {
                continue;
            };
            let mut len = buf.len() as u32;
            let got = unsafe { QueryFullProcessImageNameW(h, PROCESS_NAME_WIN32, PWSTR(buf.as_mut_ptr()), &mut len) };
            unsafe {
                let _ = CloseHandle(h);
            }
            if got.is_ok() && len > 0 {
                out.push(String::from_utf16_lossy(&buf[..len as usize]));
            }
        }
        out
    }

    /// Open Explorer with the file selected (or the folder opened).
    pub fn reveal(path: &str) -> Result<(), String> {
        let p = Path::new(path);
        let mut cmd = std::process::Command::new("explorer.exe");
        if p.is_dir() {
            cmd.arg(path);
        } else {
            cmd.raw_arg(format!("/select,\"{path}\""));
        }
        cmd.spawn().map(|_| ()).map_err(|e| e.to_string())
    }

    /// System.AppUserModel.ID ({9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}, 5),
    /// written out here so we need no extra `windows` crate feature.
    const PKEY_APP_USER_MODEL_ID: PROPERTYKEY = PROPERTYKEY {
        fmtid: windows::core::GUID::from_u128(0x9f4c2855_9f79_4b39_a8d0_e1d42de1d5f3),
        pid: 5,
    };

    /// Copy a COM-allocated string and free it.
    unsafe fn take_co_string(p: PWSTR) -> String {
        let s = unsafe { p.to_string() }.unwrap_or_default();
        unsafe { CoTaskMemFree(Some(p.0 as *const c_void)) };
        s
    }

    /// Every app in Windows' app list (`shell:AppsFolder`, the list behind
    /// Start's "All apps"): display name + AppUserModelID. Read straight from
    /// the shell, so no hidden PowerShell (`Get-StartApps`) is needed.
    pub fn apps_folder() -> Vec<super::AppsFolderItem> {
        let mut out = Vec::new();
        unsafe {
            let Ok(folder) = SHGetKnownFolderItem::<IShellItem>(&FOLDERID_AppsFolder, KF_FLAG_DEFAULT, None) else {
                return out;
            };
            let Ok(items) = folder.BindToHandler::<_, IEnumShellItems>(None::<&IBindCtx>, &BHID_EnumItems) else {
                return out;
            };
            loop {
                let mut batch: [Option<IShellItem>; 1] = [None];
                let mut fetched = 0u32;
                if items.Next(&mut batch, Some(&mut fetched)).is_err() || fetched == 0 {
                    break;
                }
                let Some(item) = batch[0].take() else { break };
                let Ok(item2) = item.cast::<IShellItem2>() else { continue };
                let Ok(id) = item2.GetString(&PKEY_APP_USER_MODEL_ID) else { continue };
                let app_id = take_co_string(id);
                let name = item
                    .GetDisplayName(SIGDN_NORMALDISPLAY)
                    .map(|p| take_co_string(p))
                    .unwrap_or_default();
                if !app_id.is_empty() {
                    out.push(super::AppsFolderItem { name, app_id });
                }
            }
        }
        out
    }
}

#[cfg(not(windows))]
mod imp {
    //! Stubs so the crate compiles on non-Windows machines (UI development only).
    use std::path::Path;
    pub fn allow_foreground() {}
    pub fn own_child(_child: &std::process::Child) {}
    pub fn com_init() {}
    pub fn resolve_lnk(_path: &Path) -> Option<(String, String)> {
        None
    }
    pub fn thumbnail_rgba(_source: &str, _size: i32) -> Option<super::IconPixels> {
        None
    }
    pub fn extract_icon_rgba(_source: &str, _size: i32) -> Option<super::IconPixels> {
        None
    }
    /// 0.24.0: a program file really starts, so a game or 바탕화면 변경기 can be tried on Linux too (tools/wallpaper-host).
    pub fn shell_execute(
        target: &str,
        _args: Option<&str>,
        _work_dir: Option<&str>,
        _verb: &str,
    ) -> Result<(), String> {
        let no = |e: String| format!("Windows에서만 실행할 수 있어요: {target}{e}");
        if !Path::new(target).is_file() {
            return Err(no(String::new()));
        }
        let mut child = std::process::Command::new(target).spawn().map_err(|e| no(format!(" ({e})")))?;
        std::thread::spawn(move || child.wait());
        Ok(())
    }
    pub fn running_exe_paths() -> Vec<String> {
        let all = std::fs::read_dir("/proc").into_iter().flatten().flatten();
        all.filter_map(|p| std::fs::read_link(p.path().join("exe")).ok()).map(|p| p.to_string_lossy().to_string()).collect()
    }
    pub fn reveal(_path: &str) -> Result<(), String> {
        Err("Windows에서만 지원돼요".into())
    }
    pub fn apps_folder() -> Vec<super::AppsFolderItem> {
        Vec::new()
    }
}

pub use imp::*;

/// One entry of Windows' app list (`shell:AppsFolder`).
#[derive(Debug, Clone)]
pub struct AppsFolderItem {
    pub name: String,
    /// AppUserModelID. Store (packaged) apps look like `Family_hash!App`.
    pub app_id: String,
}

/// An icon as straight-alpha RGBA pixels, row by row from the top.
#[derive(Debug, Clone)]
pub struct IconPixels {
    pub w: u32,
    pub h: u32,
    pub rgba: Vec<u8>,
}

impl IconPixels {
    /// Same picture (tiny differences allowed)? Used to spot Windows' blank
    /// "unknown file" icon, which it shows when a shortcut's icon is missing.
    pub fn looks_like(&self, other: &IconPixels) -> bool {
        if self.w != other.w || self.h != other.h || self.rgba.len() != other.rgba.len() {
            return false;
        }
        let diff: u64 = self
            .rgba
            .iter()
            .zip(&other.rgba)
            .map(|(a, b)| a.abs_diff(*b) as u64)
            .sum();
        diff / (self.rgba.len().max(1) as u64) < 3
    }

    pub fn save_png(&self, out: &Path) -> bool {
        let Ok(file) = std::fs::File::create(out) else {
            return false;
        };
        let ok = self.write_png(std::io::BufWriter::new(file));
        if !ok {
            let _ = std::fs::remove_file(out);
        }
        ok
    }

    pub fn write_png(&self, out: impl std::io::Write) -> bool {
        let mut enc = png::Encoder::new(out, self.w, self.h);
        enc.set_color(png::ColorType::Rgba);
        enc.set_depth(png::BitDepth::Eight);
        enc.write_header().and_then(|mut wr| wr.write_image_data(&self.rgba)).is_ok()
    }
}
