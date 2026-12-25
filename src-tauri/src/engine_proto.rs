//! Order format of 연결 규칙 v1 (the owner's project doc '전체 계획/연결 규칙.md'), shared by every
//! program Moa talks to (방주 first). Pure logic only — no I/O — so it is unit-tested in
//! tools/logic-tests. The pipe itself lives in engine.rs.
//!
//!   → {"id": 7, "cmd": "history.list", "args": {...}}
//!   ← {"id": 7, "ok": true, "result": {...}}  |  {"id": 7, "ok": false, "error": {"code", "message"}}
//!   ← {"event": "job.progress" | "job.done" | "job.failed" | "changed", ...}   (only after hello)

use serde_json::{json, Value};

/// Version of the order format this Moa speaks.
pub const PROTOCOL: u64 = 1;

/// The Windows user name, found the same way as Python's `getpass.getuser()`
/// (LOGNAME → USER → LNAME → USERNAME), so Moa and 방주 agree on the pipe name.
pub fn current_user() -> String {
    for key in ["LOGNAME", "USER", "LNAME", "USERNAME"] {
        if let Ok(v) = std::env::var(key) {
            if !v.is_empty() {
                return v;
            }
        }
    }
    "user".into()
}

/// Same rule as 방주 `watchctl.server_name()`: every character outside
/// `[0-9A-Za-z_-]` becomes `_` (one per character, Korean names included).
pub fn pipe_user_part(user: &str) -> String {
    let user = if user.is_empty() { "user" } else { user };
    user.chars()
        .map(|c| if c.is_ascii_alphanumeric() || c == '_' || c == '-' { c } else { '_' })
        .collect()
}

/// 방주's counter: `Bangju-main-<user>` (Windows: `\\.\pipe\Bangju-main-<user>`).
pub fn bangju_pipe(user: &str) -> String {
    format!("Bangju-main-{}", pipe_user_part(user))
}

/// 바탕화면 변경기 6.10.0: `WallpaperChanger-main-<user>`, the same rule.
pub fn wallpaper_pipe(user: &str) -> String {
    format!("WallpaperChanger-main-{}", pipe_user_part(user))
}

/// One order as a line (JSON + newline).
pub fn request_line(id: u64, cmd: &str, args: &Value) -> String {
    let args = if args.is_object() { args.clone() } else { json!({}) };
    let mut s = json!({ "id": id, "cmd": cmd, "args": args }).to_string();
    s.push('\n');
    s
}

/// What `hello` sends: who we are and which order format we speak.
pub fn hello_args(client_version: &str) -> Value {
    json!({ "client": "moa", "client_version": client_version, "protocol": PROTOCOL })
}

#[derive(Debug, Clone, PartialEq)]
pub struct OrderError {
    pub code: String,
    pub message: String,
}

#[derive(Debug, Clone, PartialEq)]
pub enum Incoming {
    /// Answer to one of our orders.
    Reply { id: u64, result: Result<Value, OrderError> },
    /// 진동벨: progress / done / failed / changed.
    Event(Value),
    /// Anything else (an old one-line answer, a reply without our id). Ignored.
    Other(Value),
}

/// Read one line from the counter. `None` = not JSON at all.
#[cfg(test)]
pub fn parse_line(line: &str) -> Option<Incoming> {
    parse_line_of("방주", line)
}

/// The same for any program (`who` = its name, for a failure that says nothing).
pub fn parse_line_of(who: &str, line: &str) -> Option<Incoming> {
    let v: Value = serde_json::from_str(line.trim()).ok()?;
    if !v.is_object() {
        return Some(Incoming::Other(v));
    }
    if v.get("event").and_then(Value::as_str).is_some() {
        return Some(Incoming::Event(v));
    }
    let Some(id) = v.get("id").and_then(Value::as_u64) else {
        return Some(Incoming::Other(v));
    };
    let ok = v.get("ok").and_then(Value::as_bool).unwrap_or(false);
    let result = if ok {
        Ok(v.get("result").cloned().unwrap_or(Value::Null))
    } else {
        let e = v.get("error");
        let field = |k: &str| e.and_then(|e| e.get(k)).and_then(Value::as_str).unwrap_or("").to_string();
        let code = field("code");
        let mut message = field("message");
        if message.is_empty() {
            message = if code.is_empty() { format!("{who}가 부탁한 일을 하지 못했어요.") } else { format!("{who}가 부탁한 일을 하지 못했어요 ({code}).") };
        }
        Err(OrderError { code, message })
    };
    Some(Incoming::Reply { id, result })
}

/// Checks the hello card. `Err` = this 방주 speaks another order format.
pub fn check_card(card: &Value) -> Result<(), String> {
    check_card_of("방주", "1.3.0", card)
}

/// The same for any program. `since` = its first version that can be linked.
pub fn check_card_of(who: &str, since: &str, card: &Value) -> Result<(), String> {
    let version = card.get("version").and_then(Value::as_str).unwrap_or("?");
    match card.get("protocol").and_then(Value::as_u64) {
        Some(PROTOCOL) => Ok(()),
        Some(p) if p > PROTOCOL => Err(format!(
            "{who} {version}는 더 새로운 연결 방식({p})을 써요. 모아를 새 버전으로 바꿔 주세요."
        )),
        _ => Err(format!(
            "{who} {version}는 모아와 이어지지 않아요. {who}를 {since} 이상으로 바꿔 주세요."
        )),
    }
}

/// `{"job": "j3"}` answer of a long order → its job id.
pub fn job_id(result: &Value) -> Option<String> {
    result.get("job").and_then(Value::as_str).map(str::to_string)
}

/// Job id an event is about, and whether the job is over (done / failed).
pub fn event_job(ev: &Value) -> Option<(String, bool)> {
    let job = ev.get("job")?.as_str()?.to_string();
    let kind = ev.get("event").and_then(Value::as_str).unwrap_or("");
    Some((job, kind == "job.done" || kind == "job.failed"))
}

/// `{"event":"changed","what":"window","window":true|false}` (방주 1.4.0) → whether 방주's window is open now.
pub fn event_window(ev: &Value) -> Option<bool> {
    if ev.get("event").and_then(Value::as_str) != Some("changed") {
        return None;
    }
    if ev.get("what").and_then(Value::as_str) != Some("window") {
        return None;
    }
    ev.get("window").and_then(Value::as_bool)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pipe_name_matches_bangju_rule() {
        assert_eq!(bangju_pipe("minsu"), "Bangju-main-minsu");
        assert_eq!(bangju_pipe("홍 길동.x"), "Bangju-main-_____x");
        assert_eq!(bangju_pipe("a_b-C9"), "Bangju-main-a_b-C9");
        assert_eq!(bangju_pipe(""), "Bangju-main-user");
        // 바탕화면 변경기 OrderDesk.UserPart (tests/win/OrderTest.cs 의 이름과 같은 답)
        assert_eq!(wallpaper_pipe("김 대호.PC-1_x"), "WallpaperChanger-main-_____PC-1_x");
    }

    #[test]
    fn request_is_one_json_line() {
        let s = request_line(7, "history.list", &json!({"limit": 5}));
        assert!(s.ends_with('\n') && s.matches('\n').count() == 1);
        let v: Value = serde_json::from_str(s.trim()).unwrap();
        assert_eq!(v, json!({"id": 7, "cmd": "history.list", "args": {"limit": 5}}));
        // args must be an object
        let v: Value = serde_json::from_str(request_line(1, "ping", &json!([1])).trim()).unwrap();
        assert_eq!(v["args"], json!({}));
        // Korean stays readable and one line even with a newline inside a string
        let s = request_line(2, "show", &json!({"tab": "줄\n바꿈"}));
        assert_eq!(s.matches('\n').count(), 1);
    }

    #[test]
    fn parses_replies_events_and_others() {
        assert_eq!(
            parse_line(r#"{"id": 3, "ok": true, "result": {"tab": ""}}"#),
            Some(Incoming::Reply { id: 3, result: Ok(json!({"tab": ""})) })
        );
        assert_eq!(
            parse_line(r#"{"id": 4, "ok": false, "error": {"code": "busy", "message": "이미 하는 중이에요."}}"#),
            Some(Incoming::Reply {
                id: 4,
                result: Err(OrderError { code: "busy".into(), message: "이미 하는 중이에요.".into() })
            })
        );
        match parse_line(r#"{"id": 5, "ok": false}"#) {
            Some(Incoming::Reply { result: Err(e), .. }) => assert!(e.message.contains("하지 못했어요")),
            other => panic!("{other:?}"),
        }
        match parse_line(r#"{"event": "job.done", "job": "j1", "result": {}}"#) {
            Some(Incoming::Event(v)) => assert_eq!(event_job(&v), Some(("j1".into(), true))),
            other => panic!("{other:?}"),
        }
        let p = parse_line(r#"{"event": "job.progress", "job": "j1", "done": 1}"#).unwrap();
        if let Incoming::Event(v) = p {
            assert_eq!(event_job(&v), Some(("j1".into(), false)));
        }
        // old one-line answer (no id) and garbage
        assert!(matches!(parse_line(r#"{"ok": true, "tab": ""}"#), Some(Incoming::Other(_))));
        assert_eq!(parse_line("not json"), None);
    }

    #[test]
    fn window_events() {
        assert_eq!(event_window(&json!({"event": "changed", "what": "window", "window": true})), Some(true));
        assert_eq!(event_window(&json!({"event": "changed", "what": "window", "window": false})), Some(false));
        assert_eq!(event_window(&json!({"event": "changed", "what": "history"})), None);
        assert_eq!(event_window(&json!({"event": "job.done", "what": "window", "window": true})), None);
        assert_eq!(event_window(&json!({"event": "changed", "what": "window"})), None);
    }

    #[test]
    fn card_protocol_check() {
        assert!(check_card(&json!({"version": "1.3.0", "protocol": 1})).is_ok());
        assert!(check_card(&json!({"version": "1.2.2"})).unwrap_err().contains("1.3.0 이상"));
        assert!(check_card(&json!({"version": "2.0.0", "protocol": 2})).unwrap_err().contains("모아를 새 버전"));
        assert_eq!(job_id(&json!({"job": "j9"})), Some("j9".into()));
        assert_eq!(job_id(&json!({"tab": ""})), None);
        assert_eq!(hello_args("0.2.0")["protocol"], json!(1));
    }

    #[test]
    fn user_name_order() {
        // Only checks it never returns an empty name.
        assert!(!current_user().is_empty());
    }
}
