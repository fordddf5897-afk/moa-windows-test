//! Window-size math for the "세로로 최대화" (fill the screen top to bottom)
//! button. Pure functions, no Windows calls, so they are unit-tested in
//! tools/logic-tests. window.rs feeds them the window and monitor rects.
//!
//! All numbers are physical pixels. `work` is the monitor's work area
//! (the screen minus the taskbar).

/// A rectangle on screen.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Rect {
    pub x: i32,
    pub y: i32,
    pub w: u32,
    pub h: u32,
}

impl Rect {
    pub fn bottom(&self) -> i32 {
        self.y + self.h as i32
    }
    pub fn right(&self) -> i32 {
        self.x + self.w as i32
    }
}

/// The window as Windows reports it. `visible` is the client area, which is
/// what the user sees. `outer_x`/`outer_y` is where Windows' full window rect
/// starts; for our undecorated window with a shadow it lies a few pixels
/// outside the visible area (invisible resize borders). Tauri's `set_size`
/// sets the visible size but `set_position` the outer corner, so all the math
/// here works on visible rects and `outer_origin` converts at the end.
/// (0.1.4 mixed outer and visible sizes, so "tall" grew wider on every press.)
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Frame {
    pub visible: Rect,
    pub outer_x: i32,
    pub outer_y: i32,
}

/// Outer corner to pass to `set_position` so the visible area starts at
/// `target`'s corner (the hidden border stays the same size).
pub fn outer_origin(frame: Frame, target: Rect) -> (i32, i32) {
    (
        target.x - (frame.visible.x - frame.outer_x),
        target.y - (frame.visible.y - frame.outer_y),
    )
}

/// The part of the window we remember when going tall, so it can come back.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Span {
    pub y: i32,
    pub h: u32,
}

/// Windows can be a few pixels off after snapping or DPI rounding.
const TOLERANCE: i32 = 8;

/// The window already reaches from the top to the bottom of the work area.
pub fn is_tall(win: Rect, work: Rect) -> bool {
    (win.y - work.y).abs() <= TOLERANCE && (win.bottom() - work.bottom()).abs() <= TOLERANCE
}

/// Same left edge and width, full work-area height. If the window hangs off
/// the side of the screen it is pulled back in.
pub fn tall_rect(win: Rect, work: Rect) -> Rect {
    let w = win.w.min(work.w);
    let max_x = work.right() - w as i32;
    Rect {
        x: win.x.clamp(work.x, max_x.max(work.x)),
        y: work.y,
        w,
        h: work.h,
    }
}

/// Leaving the tall state: keep the current left edge and width (the user may
/// have moved or widened it meanwhile) and bring back the saved top and height.
/// Without a saved one (e.g. Windows' own Win+Shift+↑ made it tall), use
/// `fallback_h`, centred vertically. Always kept inside the work area.
pub fn restore_rect(win: Rect, saved: Option<Span>, work: Rect, fallback_h: u32) -> Rect {
    let (y, h) = match saved {
        Some(s) => (s.y, s.h),
        None => {
            let h = fallback_h.min(work.h);
            (work.y + (work.h as i32 - h as i32) / 2, h)
        }
    };
    let h = h.min(work.h);
    let max_y = work.bottom() - h as i32;
    Rect {
        x: win.x,
        y: y.clamp(work.y, max_y.max(work.y)),
        w: win.w,
        h,
    }
}

/// Opening in popup mode while tall: centre horizontally on `work` and fill
/// its height (the monitor under the mouse may differ from the last one).
pub fn tall_centered(win: Rect, work: Rect) -> Rect {
    let w = win.w.min(work.w);
    Rect {
        x: work.x + (work.w as i32 - w as i32) / 2,
        y: work.y,
        w,
        h: work.h,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    // 1920x1080 screen with a 48px taskbar at the bottom.
    const WORK: Rect = Rect { x: 0, y: 0, w: 1920, h: 1032 };

    #[test]
    fn tall_keeps_left_edge_and_width() {
        let win = Rect { x: 300, y: 200, w: 820, h: 600 };
        let t = tall_rect(win, WORK);
        assert_eq!(t, Rect { x: 300, y: 0, w: 820, h: 1032 });
        assert!(is_tall(t, WORK));
        assert!(!is_tall(win, WORK));
    }

    #[test]
    fn tall_pulls_a_window_back_onto_the_screen() {
        let off_right = Rect { x: 1500, y: 100, w: 820, h: 600 };
        assert_eq!(tall_rect(off_right, WORK).x, 1920 - 820);
        let off_left = Rect { x: -200, y: 100, w: 820, h: 600 };
        assert_eq!(tall_rect(off_left, WORK).x, 0);
        let too_wide = Rect { x: 10, y: 0, w: 3000, h: 600 };
        assert_eq!(tall_rect(too_wide, WORK).w, 1920);
    }

    #[test]
    fn second_monitor_and_top_taskbar_work() {
        // Right-hand monitor whose taskbar is at the top.
        let work = Rect { x: 1920, y: 40, w: 2560, h: 1400 };
        let win = Rect { x: 2200, y: 300, w: 820, h: 600 };
        assert_eq!(tall_rect(win, work), Rect { x: 2200, y: 40, w: 820, h: 1400 });
    }

    #[test]
    fn restore_brings_back_the_saved_height() {
        let tall = Rect { x: 300, y: 0, w: 820, h: 1032 };
        let saved = Span { y: 200, h: 600 };
        assert_eq!(
            restore_rect(tall, Some(saved), WORK, 600),
            Rect { x: 300, y: 200, w: 820, h: 600 }
        );
    }

    #[test]
    fn restore_without_saved_height_centres_the_fallback() {
        let tall = Rect { x: 300, y: 0, w: 820, h: 1032 };
        let r = restore_rect(tall, None, WORK, 600);
        assert_eq!(r, Rect { x: 300, y: 216, w: 820, h: 600 });
    }

    #[test]
    fn restore_stays_on_a_smaller_screen() {
        let small = Rect { x: 0, y: 0, w: 1366, h: 728 };
        let tall = Rect { x: 100, y: 0, w: 820, h: 728 };
        let r = restore_rect(tall, Some(Span { y: 900, h: 900 }), small, 600);
        assert_eq!((r.y, r.h), (0, 728));
    }

    #[test]
    fn small_differences_still_count_as_tall() {
        let nearly = Rect { x: 0, y: 3, w: 820, h: 1027 };
        assert!(is_tall(nearly, WORK));
        let short = Rect { x: 0, y: 0, w: 820, h: 1000 };
        assert!(!is_tall(short, WORK));
    }

    /// A fake Windows window with invisible borders, behaving like Tauri:
    /// set_position moves the outer corner, set_size sets the visible size.
    struct FakeWindow {
        visible: Rect,
    }
    const BORDER_LEFT: i32 = 7;
    const BORDER_TOP: i32 = 0;

    impl FakeWindow {
        fn frame(&self) -> Frame {
            Frame { visible: self.visible, outer_x: self.visible.x - BORDER_LEFT, outer_y: self.visible.y - BORDER_TOP }
        }
        /// What window.rs does for a target visible rect.
        fn place(&mut self, target: Rect) {
            let (ox, oy) = outer_origin(self.frame(), target);
            self.visible = Rect { x: ox + BORDER_LEFT, y: oy + BORDER_TOP, w: target.w, h: target.h };
        }
        /// The tall button, as in window::toggle_tall.
        fn press_tall(&mut self, saved: &mut Option<Span>) {
            let win = self.visible;
            let target = if is_tall(win, WORK) {
                restore_rect(win, saved.take(), WORK, 600)
            } else {
                *saved = Some(Span { y: win.y, h: win.h });
                tall_rect(win, WORK)
            };
            self.place(target);
        }
    }

    #[test]
    fn tall_button_toggles_back_and_never_grows() {
        let start = Rect { x: 300, y: 200, w: 820, h: 600 };
        let mut w = FakeWindow { visible: start };
        let mut saved = None;
        w.press_tall(&mut saved);
        assert_eq!(w.visible, Rect { x: 300, y: 0, w: 820, h: 1032 });
        assert!(is_tall(w.visible, WORK));
        w.press_tall(&mut saved);
        assert_eq!(w.visible, start);
        for _ in 0..5 {
            w.press_tall(&mut saved);
        }
        // Odd number of presses: tall again, same width as at the start.
        assert_eq!(w.visible, Rect { x: 300, y: 0, w: 820, h: 1032 });
    }

    #[test]
    fn outer_origin_keeps_the_hidden_border() {
        let frame = Frame { visible: Rect { x: 100, y: 50, w: 800, h: 600 }, outer_x: 93, outer_y: 50 };
        assert_eq!(outer_origin(frame, Rect { x: 0, y: 0, w: 800, h: 1032 }), (-7, 0));
    }

    #[test]
    fn popup_tall_centres_on_the_new_monitor() {
        let win = Rect { x: 300, y: 0, w: 820, h: 1032 };
        let work = Rect { x: 1920, y: 0, w: 2560, h: 1392 };
        assert_eq!(tall_centered(win, work), Rect { x: 1920 + 870, y: 0, w: 820, h: 1392 });
    }
}
