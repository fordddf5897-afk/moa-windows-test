//! Microsoft Store (UWP / packaged) apps. They have no .lnk file, so we read
//! Windows' app list (`shell:AppsFolder`) directly and keep only the packaged
//! ones (their AppID contains '!'). Everything else in that list already comes
//! from Start Menu shortcuts.
//!
//! Until 0.1.4 this ran `Get-StartApps` in a hidden PowerShell, which took
//! 1–3 s and broke the project rule "no hidden execution".

use crate::models::{FoundEntry, Kind, Source};
use crate::shell::{self, AppsFolderItem};
use crate::util::stable_id;

pub fn scan() -> Vec<FoundEntry> {
    shell::apps_folder().into_iter().filter_map(entry).collect()
}

fn entry(a: AppsFolderItem) -> Option<FoundEntry> {
    let name = a.name.trim().to_string();
    if name.is_empty() || !a.app_id.contains('!') {
        return None;
    }
    let target = format!(r"shell:AppsFolder\{}", a.app_id);
    Some(FoundEntry {
        // Same id as before (built from the AppID), so pins and names survive.
        id: stable_id("store", &a.app_id),
        name,
        source: Source::Store,
        kind: Kind::App,
        target: target.clone(),
        args: None,
        work_dir: None,
        location: None,
        icon_source: Some(target),
        icon_image: None,
        dedup_key: Some(a.app_id.to_lowercase()),
        installed: 0,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn item(name: &str, id: &str) -> AppsFolderItem {
        AppsFolderItem { name: name.into(), app_id: id.into() }
    }

    #[test]
    fn keeps_only_packaged_apps_with_a_name() {
        let calc = entry(item("계산기", "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App")).unwrap();
        assert_eq!(calc.target, r"shell:AppsFolder\Microsoft.WindowsCalculator_8wekyb3d8bbwe!App");
        assert_eq!(calc.id, stable_id("store", "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"));
        // Desktop programs (paths / plain AUMIDs) come from Start Menu shortcuts instead.
        assert!(entry(item("메모장", r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\notepad.exe")).is_none());
        assert!(entry(item("  ", "Some.App_123!App")).is_none());
    }
}
