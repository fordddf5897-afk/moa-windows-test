//! 0.12.0 게임 분류 (화면 말, 0.13.0까지는 '이름표') — 하고 싶은 것 · 하는 중 · 다 한 것 · 그만둔 것 (윈도우 호출 없음, tools/logic-tests 에서 시험).
//!
//! `marks.json` 에 게임마다 하나. 열쇠는 플레이 시간과 같은 것을 쓴다 (작품 번호가 있으면 번호 → 폴더를 옮기거나 압축 보관해도 남는다).
//! 화면(lib/plays.ts keysOf)이 그 게임을 가리킬 수 있는 열쇠를 좋은 것부터 다 보내고, 여기서는 맨 앞 열쇠에 적고 나머지에 있던 것은 치운다.

use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

pub const MARKS: &[&str] = &["want", "playing", "done", "dropped"];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Mark {
    /// want · playing · done · dropped
    pub mark: String,
    /// 붙일 때의 이름 (파일을 사람이 봐도 알게)
    #[serde(default)]
    pub name: String,
    /// 붙인 때 (unix ms)
    #[serde(default)]
    pub at: u64,
}

pub type Marks = BTreeMap<String, Mark>;

#[derive(Debug, Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct MarkItem {
    pub keys: Vec<String>,
    #[serde(default)]
    pub name: String,
}

/// `mark` 가 "" 이면 뗀다. 돌려주는 것 = 바뀐 게임 수.
pub fn set(all: &mut Marks, items: &[MarkItem], mark: &str, now: u64) -> Result<usize, String> {
    if !mark.is_empty() && !MARKS.contains(&mark) {
        return Err(format!("'{mark}' 분류는 없어요."));
    }
    let mut n = 0;
    for it in items {
        let keys: Vec<&String> = it.keys.iter().filter(|k| !k.trim().is_empty()).collect();
        let Some(best) = keys.first() else { continue };
        let old = keys.iter().find_map(|k| all.get(*k)).cloned();
        if old.as_ref().map(|o| o.mark.as_str()).unwrap_or("") == mark && (mark.is_empty() || all.contains_key(*best)) {
            continue;
        }
        let at = match &old {
            Some(o) if o.mark == mark => o.at, // 열쇠만 더 좋은 것으로 옮긴다
            _ => now,
        };
        for k in &keys {
            all.remove(*k);
        }
        if !mark.is_empty() {
            all.insert((*best).clone(), Mark { mark: mark.into(), name: it.name.clone(), at });
        }
        n += 1;
    }
    Ok(n)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn item(keys: &[&str]) -> MarkItem {
        MarkItem { keys: keys.iter().map(|k| k.to_string()).collect(), name: "시험 게임".into() }
    }

    #[test]
    fn one_mark_per_game_under_the_best_key() {
        let mut m = Marks::new();
        assert_eq!(set(&mut m, &[item(&["folder:d:\\a", "app:1"])], "playing", 10), Ok(1));
        assert_eq!(m["folder:d:\\a"], Mark { mark: "playing".into(), name: "시험 게임".into(), at: 10 });
        // 같은 것을 또 붙이면 그대로
        assert_eq!(set(&mut m, &[item(&["folder:d:\\a", "app:1"])], "playing", 20), Ok(0));
        // 나중에 작품 번호를 알게 되면 번호로 옮기고, 붙인 때는 그대로
        assert_eq!(set(&mut m, &[item(&["dlsite:RJ001", "folder:d:\\a", "app:1"])], "playing", 30), Ok(1));
        assert_eq!((m.len(), m["dlsite:RJ001"].at), (1, 10));
        assert_eq!(set(&mut m, &[item(&["dlsite:RJ001", "folder:d:\\a"])], "done", 40), Ok(1));
        assert_eq!((m.len(), m["dlsite:RJ001"].at, m["dlsite:RJ001"].mark.as_str()), (1, 40, "done"));
        // 떼기
        assert_eq!(set(&mut m, &[item(&["dlsite:RJ001"]), item(&["folder:x"])], "", 50), Ok(1));
        assert!(m.is_empty());
    }

    #[test]
    fn unknown_marks_and_empty_keys() {
        let mut m = Marks::new();
        assert!(set(&mut m, &[item(&["a"])], "weird", 1).is_err());
        assert_eq!(set(&mut m, &[item(&[]), item(&[""])], "done", 1), Ok(0));
        assert!(m.is_empty());
        // 모르는 칸이 있거나 빠진 파일도 읽는다
        let r: Marks = serde_json::from_str(r#"{ "steam:1": { "mark": "done", "later": 1 } }"#).unwrap();
        assert_eq!((r["steam:1"].mark.as_str(), r["steam:1"].at), ("done", 0));
    }
}
