//! Runs the backend's pure-logic unit tests without building Tauri
//! (useful on Linux/macOS where the Windows app itself can't be built).
//!   cd tools/logic-tests && cargo test
#![allow(dead_code)]
#[path = "../../../src-tauri/src/models.rs"]
pub mod models;
#[path = "../../../src-tauri/src/util.rs"]
pub mod util;
#[path = "../../../src-tauri/src/library.rs"]
pub mod library;
#[path = "../../../src-tauri/src/locale.rs"]
pub mod locale;
#[path = "../../../src-tauri/src/shell.rs"]
pub mod shell;
#[path = "../../../src-tauri/src/scanner/mod.rs"]
pub mod scanner;
#[path = "../../../src-tauri/src/icons.rs"]
pub mod icons;
#[path = "../../../src-tauri/src/geometry.rs"]
pub mod geometry;
#[path = "../../../src-tauri/src/engine_proto.rs"]
pub mod engine_proto;
#[path = "../../../src-tauri/src/link.rs"]
pub mod link;
#[path = "../../../src-tauri/src/wallpaper.rs"]
pub mod wallpaper;
#[path = "../../../src-tauri/src/playtime.rs"]
pub mod playtime;
#[path = "../../../src-tauri/src/marks.rs"]
pub mod marks;
#[path = "../../../src-tauri/src/mediainfo.rs"]
pub mod mediainfo;
#[path = "../../../src-tauri/src/videoinfo.rs"]
pub mod videoinfo;
#[path = "../../../src-tauri/src/soundmatch.rs"]
pub mod soundmatch;
#[path = "../../../src-tauri/src/thumbs.rs"]
pub mod thumbs;
