using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace WallpaperChanger
{
    // ------------------------------------------------------------------
    // 화면 밝기 (6.6.0): 윈도우 따라가기 · 밝게 · 어둡게
    //  방주 정리기 0.12 와 같은 규칙·색(GitHub 색). 창이 처음 뜰 때 모든 부품을 훑어 색을 입히고,
    //  밝기를 바꾸면 떠 있는 창을 다시 훑음. 부품마다 처음 본 모습으로 역할(보통·흐린 글·색 견본·직접 그림)을 정해 둠
    // ------------------------------------------------------------------
    public static class Theme
    {
        public const string SystemMode = "System", LightMode = "Light", DarkMode = "Dark";

        static string mode;
        public static string Mode
        {
            get
            {
                if (mode == null)
                {
                    string m = "";
                    try { m = Engine.GetText("Theme"); } catch (Exception) { }
                    mode = m == LightMode || m == DarkMode ? m : SystemMode;
                    Load();
                }
                return mode;
            }
        }

        public static bool IsDark { get { string m = Mode; return m == DarkMode || (m == SystemMode && SystemIsDark()); } }

        public static Color Back, Field, Btn, Border, Text, Muted, Accent, AccentHover, AccentText, Hover, Pressed, Good, Bad;
        static bool loadedDark, loaded;

        public static event EventHandler Changed;

        static Theme() { }

        public static void SetMode(string m)
        {
            if (m != LightMode && m != DarkMode) m = SystemMode;
            mode = m;
            try { Engine.SetText("Theme", m); } catch (Exception) { }
            Refresh();
        }

        // 색을 다시 정하고 떠 있는 창을 다시 칠함 (윈도우 설정이 바뀌었을 때도)
        public static void Refresh()
        {
            if (mode == null) { string m = Mode; }
            Load();
            foreach (Form f in Forms()) { try { Apply(f); TitleBar(f); f.Invalidate(true); } catch (Exception) { } }
            if (Changed != null) Changed(null, EventArgs.Empty);
        }

        // 프로그램을 켤 때 한 번: 메뉴 모양, 윈도우 밝기 설정을 따라가기
        public static void Init()
        {
            InstallMenus();
            try
            {
                Microsoft.Win32.SystemEvents.UserPreferenceChanged += delegate (object s, Microsoft.Win32.UserPreferenceChangedEventArgs e)
                {
                    if (Mode != SystemMode || e.Category != Microsoft.Win32.UserPreferenceCategory.General) return;
                    bool d = SystemIsDark();
                    if (d != loadedDark) Refresh();
                };
            }
            catch (Exception) { }
        }

        static void Load()
        {
            loaded = true;
            loadedDark = mode == DarkMode || (mode != LightMode && SystemIsDark());
            if (loadedDark)
            {
                Back = C(0x1A1E23); Field = C(0x22272E); Btn = C(0x2A3038); Border = C(0x3D444D);
                Text = C(0xE6EDF3); Muted = C(0x9198A1); Accent = C(0x4493F8); AccentHover = C(0x539BF5); AccentText = Color.White;
                Hover = C(0x333A44); Pressed = C(0x3D4550); Good = C(0x3FB950); Bad = C(0xF85149);
            }
            else
            {
                Back = C(0xF6F8FA); Field = Color.White; Btn = Color.White; Border = C(0xD0D7DE);
                Text = C(0x1F2328); Muted = C(0x59636E); Accent = C(0x0969DA); AccentHover = C(0x0860CA); AccentText = Color.White;
                Hover = C(0xEEF1F4); Pressed = C(0xE2E6EA); Good = C(0x1A7F37); Bad = C(0xCF222E);
            }
        }

        static Color C(int rgb) { return Color.FromArgb(255, (rgb >> 16) & 255, (rgb >> 8) & 255, rgb & 255); }

        // 윈도우 '앱 모드'가 어둡게인지 (레지스트리)
        public static bool SystemIsDark()
        {
            try
            {
                using (Microsoft.Win32.RegistryKey k = Microsoft.Win32.Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"))
                {
                    object v = k != null ? k.GetValue("AppsUseLightTheme") : null;
                    if (v is int) return (int)v == 0;
                }
            }
            catch (Exception) { }
            return false;
        }

        // ---------------- 부품 역할 ----------------
        public enum Role { Auto, Muted, Keep, Primary, Swatch, Toggle, Status }
        sealed class Box { public Role R; public bool Hooked; }
        static readonly ConditionalWeakTable<Control, Box> roles = new ConditionalWeakTable<Control, Box>();

        static Box Get(Control c) { Box b; return roles.TryGetValue(c, out b) ? b : null; }
        static Box Set(Control c, Role r) { Box b = Get(c); if (b == null) { b = new Box(); roles.Add(c, b); } b.R = r; return b; }

        public static void Primary(Button b) { Set(b, Role.Primary); }   // 저장·확인처럼 주된 버튼 (파란 바탕)
        public static void Keep(Control c) { Set(c, Role.Keep); }        // 직접 그리는 부품 (손대지 않음)
        public static void Swatch(Button b) { Set(b, Role.Swatch); }     // 색 견본 버튼 (바탕색 그대로)
        public static void MakeMuted(Control c) { Set(c, Role.Muted); }  // 흐린 설명 글

        // 직접 그리는 부품 종류 (테마는 그 부품이 알아서)
        static bool SelfPainted(Control c)
        {
            return c is FocusPreview || c is OverlayForm.PreviewPanel || c is SmoothPanel || c is CharGrid || c is MonitorLayoutView || c is PictureBox || c is ThemeButtons;
        }

        static bool IsGray(Color c)
        {
            return Math.Abs(c.R - c.G) < 14 && Math.Abs(c.G - c.B) < 14 && c.R >= 50 && c.R <= 170;
        }

        static bool Same(Color a, Color b) { return a.ToArgb() == b.ToArgb(); }

        // 처음 본 모습으로 역할 정하기
        static Role Decide(Control c)
        {
            if (SelfPainted(c)) return Role.Keep;
            Control p = c.Parent;
            if (c is ButtonBase)
            {
                RadioButton rb = c as RadioButton; CheckBox cb = c as CheckBox;
                if ((rb != null && rb.Appearance == Appearance.Button) || (cb != null && cb.Appearance == Appearance.Button)) return Role.Toggle;
                if (c is Button)
                {
                    if (c.Tag is Color) return Role.Swatch;
                    if (p != null && !Same(c.BackColor, p.BackColor) && !Same(c.BackColor, SystemColors.Control)) return Role.Swatch;
                    return Role.Auto;
                }
            }
            if (c is TextBoxBase && !(c is TextBox) && !Same(c.BackColor, SystemColors.Window)) return Role.Keep;   // 글귀 고치기 칸처럼 직접 색을 준 것
            if (c is Panel || c is TabPage || c is GroupBox || c is UserControl)
                return p == null || Same(c.BackColor, p.BackColor) || Same(c.BackColor, SystemColors.Control) || Same(c.BackColor, SystemColors.Window) || c.BackColor.A == 0 ? Role.Auto : Role.Keep;
            if (p != null && !Same(c.ForeColor, p.ForeColor) && !Same(c.ForeColor, SystemColors.ControlText))
                return IsGray(c.ForeColor) ? Role.Muted : Role.Status;
            return Role.Auto;
        }

        // ---------------- 칠하기 ----------------
        public static void Apply(Control root)
        {
            if (root == null) return;
            if (!loaded) { string m = Mode; }
            Box b = Get(root);
            if (b == null) b = Set(root, Decide(root));
            Style(root, b.R);
            if (!b.Hooked)
            {
                b.Hooked = true;
                root.ControlAdded += delegate (object s, ControlEventArgs e) { try { Apply(e.Control); } catch (Exception) { } };
                root.HandleCreated += delegate (object s, EventArgs e) { try { Native(root); } catch (Exception) { } };
            }
            if (root.IsHandleCreated) Native(root);
            if (b.R == Role.Keep && SelfPainted(root)) return;
            if (root is NumericUpDown || root is ComboBox || root is ListView || root is TextBoxBase || root is ListBox || root is TreeView) return;
            foreach (Control c in root.Controls) Apply(c);
        }

        static void Style(Control c, Role r)
        {
            if (r == Role.Keep) { if (c is MonitorLayoutView) c.Invalidate(); return; }
            if (c is Form)
            {
                c.BackColor = Back; c.ForeColor = Text;
                return;
            }
            if (c is TabControl) { c.BackColor = Back; c.ForeColor = Text; c.Invalidate(); return; }
            if (c is TabPage) { ((TabPage)c).UseVisualStyleBackColor = false; c.BackColor = Back; c.ForeColor = Text; return; }
            if (c is Panel || c is GroupBox || c is UserControl) { c.BackColor = Back; c.ForeColor = Text; return; }
            if (c is Button)
            {
                Button b = (Button)c;
                b.FlatStyle = FlatStyle.Flat;
                b.FlatAppearance.BorderSize = 1;
                if (r == Role.Swatch) { b.FlatAppearance.BorderColor = Border; return; }
                if (r == Role.Primary)
                {
                    b.BackColor = Accent; b.ForeColor = AccentText;
                    b.FlatAppearance.BorderColor = Accent;
                    b.FlatAppearance.MouseOverBackColor = AccentHover;
                    b.FlatAppearance.MouseDownBackColor = AccentHover;
                    return;
                }
                b.BackColor = Btn; b.ForeColor = Text;
                b.FlatAppearance.BorderColor = (b.Tag as string) == "seethrough" && SeeThrough.Mode != "Off" ? Accent : Border;
                b.FlatAppearance.MouseOverBackColor = Hover;
                b.FlatAppearance.MouseDownBackColor = Pressed;
                return;
            }
            if (r == Role.Toggle)
            {
                ButtonBase b = (ButtonBase)c;
                b.FlatStyle = FlatStyle.Flat;
                b.FlatAppearance.BorderColor = Border;
                b.FlatAppearance.CheckedBackColor = Accent;
                b.FlatAppearance.MouseOverBackColor = Hover;
                bool on = (b is RadioButton && ((RadioButton)b).Checked) || (b is CheckBox && ((CheckBox)b).Checked);
                b.BackColor = on ? Accent : Field; b.ForeColor = on ? AccentText : Text;
                return;
            }
            if (c is CheckBox || c is RadioButton)
            {
                c.ForeColor = r == Role.Muted ? Muted : r == Role.Status ? c.ForeColor : Text;
                return;
            }
            if (c is LinkLabel)
            {
                LinkLabel l = (LinkLabel)c;
                l.LinkColor = Accent; l.ActiveLinkColor = AccentHover; l.VisitedLinkColor = Accent;
                if (r == Role.Muted) l.ForeColor = Muted;
                return;
            }
            if (c is Label)
            {
                if (r == Role.Muted) c.ForeColor = Muted;
                else if (r == Role.Status) { }   // 상태 글 (초록·빨강 등): 하는 쪽에서 Theme.Good/Bad 를 씀
                else c.ForeColor = Text;
                return;
            }
            if (c is TextBox) { TextBox t = (TextBox)c; if (t.BorderStyle == BorderStyle.Fixed3D) t.BorderStyle = BorderStyle.FixedSingle; c.BackColor = Field; c.ForeColor = Text; return; }
            if (c is NumericUpDown) { NumericUpDown n = (NumericUpDown)c; n.BorderStyle = BorderStyle.FixedSingle; c.BackColor = Field; c.ForeColor = Text; return; }
            if (c is ComboBox) { ComboBox cb = (ComboBox)c; cb.FlatStyle = FlatStyle.Flat; c.BackColor = Field; c.ForeColor = Text; return; }
            if (c is ListView) { ListView lv = (ListView)c; if (lv.BorderStyle == BorderStyle.Fixed3D) lv.BorderStyle = BorderStyle.FixedSingle; c.BackColor = Field; c.ForeColor = Text; return; }
            if (c is ListBox || c is TreeView) { c.BackColor = Field; c.ForeColor = Text; return; }
            if (c is TrackBar) { c.BackColor = Back; return; }
        }

        // ---------------- 윈도우 쪽 (제목 줄·스크롤 막대) ----------------
        static bool nativeOk = true;

        [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int value, int size);
        [DllImport("uxtheme.dll", CharSet = CharSet.Unicode)] static extern int SetWindowTheme(IntPtr hwnd, string app, string idList);
        [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr h, int msg, IntPtr w, IntPtr l);

        // 제목 줄: 어둡게면 어두운 제목 줄, 윈도우 11이면 제목 줄 색도 창 바탕과 같게
        public static void TitleBar(Form f)
        {
            if (!nativeOk || f == null || !f.IsHandleCreated) return;
            try
            {
                int dark = IsDark ? 1 : 0;
                DwmSetWindowAttribute(f.Handle, 20, ref dark, 4);
                DwmSetWindowAttribute(f.Handle, 19, ref dark, 4);
                int cap = ColorTranslator.ToWin32(Back), txt = ColorTranslator.ToWin32(Text), bor = ColorTranslator.ToWin32(Border);
                DwmSetWindowAttribute(f.Handle, 35, ref cap, 4);   // 윈도우 11: 제목 줄 색
                DwmSetWindowAttribute(f.Handle, 36, ref txt, 4);   // 제목 글자 색
                DwmSetWindowAttribute(f.Handle, 34, ref bor, 4);   // 창 테두리 색
            }
            catch (DllNotFoundException) { nativeOk = false; }
            catch (EntryPointNotFoundException) { nativeOk = false; }
            catch (Exception) { }
        }

        // 스크롤 막대·목록 머리글·펼침 목록을 어둡게/밝게
        static void Native(Control c)
        {
            if (!nativeOk || !c.IsHandleCreated) return;
            try
            {
                bool d = IsDark;
                if (c is ComboBox) SetWindowTheme(c.Handle, d ? "DarkMode_CFD" : "CFD", null);
                else if (c is ListView)
                {
                    SetWindowTheme(c.Handle, d ? "DarkMode_Explorer" : "Explorer", null);
                    IntPtr header = SendMessage(c.Handle, 0x101F, IntPtr.Zero, IntPtr.Zero);   // LVM_GETHEADER
                    if (header != IntPtr.Zero) SetWindowTheme(header, d ? "DarkMode_ItemsView" : "ItemsView", null);
                }
                else if (c is TextBoxBase || c is ListBox || c is TreeView || c is NumericUpDown) SetWindowTheme(c.Handle, d ? "DarkMode_Explorer" : "Explorer", null);
                else if ((c is ScrollableControl && ((ScrollableControl)c).AutoScroll) || c is CharGrid) SetWindowTheme(c.Handle, d ? "DarkMode_Explorer" : "Explorer", null);
            }
            catch (DllNotFoundException) { nativeOk = false; }
            catch (EntryPointNotFoundException) { nativeOk = false; }
            catch (Exception) { }
        }

        // ---------------- 떠 있는 창 ----------------
        static readonly List<WeakReference> forms = new List<WeakReference>();

        static List<Form> Forms()
        {
            List<Form> l = new List<Form>();
            lock (forms)
            {
                forms.RemoveAll(w => { Form f = w.Target as Form; return f == null || f.IsDisposed; });
                foreach (WeakReference w in forms) { Form f = w.Target as Form; if (f != null) l.Add(f); }
            }
            return l;
        }

        // 창이 뜰 때 (ThemedForm 이 부름). 다른 창도 이걸로 테마를 입힐 수 있음
        public static void Attach(Form f)
        {
            lock (forms) forms.Add(new WeakReference(f));
            Apply(f);
            TitleBar(f);
            SeeThrough.Register(f);
        }

        // 메뉴(알림 영역·오른쪽 클릭) 모양
        public static void InstallMenus()
        {
            try { ToolStripManager.Renderer = new MenuRenderer(); } catch (Exception) { }
        }

        public static GraphicsPath Round(RectangleF r, float rad)
        {
            GraphicsPath p = new GraphicsPath();
            float d = Math.Min(rad * 2, Math.Min(r.Width, r.Height));
            if (d < 1) { p.AddRectangle(r); return p; }
            p.AddArc(r.X, r.Y, d, d, 180, 90);
            p.AddArc(r.Right - d, r.Y, d, d, 270, 90);
            p.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
            p.AddArc(r.X, r.Bottom - d, d, d, 90, 90);
            p.CloseFigure();
            return p;
        }
    }

    // 메뉴: 평평한 바탕 + 둥근 강조, 화면 밝기 색
    public class MenuRenderer : ToolStripProfessionalRenderer
    {
        public MenuRenderer() : base(new MenuColors()) { RoundedEdges = false; }

        protected override void OnRenderToolStripBackground(ToolStripRenderEventArgs e)
        {
            using (SolidBrush b = new SolidBrush(Theme.IsDark ? Theme.Field : Color.White)) e.Graphics.FillRectangle(b, e.AffectedBounds);
        }

        protected override void OnRenderToolStripBorder(ToolStripRenderEventArgs e)
        {
            if (!(e.ToolStrip is ToolStripDropDown)) return;
            using (Pen p = new Pen(Theme.Border)) e.Graphics.DrawRectangle(p, 0, 0, e.ToolStrip.Width - 1, e.ToolStrip.Height - 1);
        }

        protected override void OnRenderImageMargin(ToolStripRenderEventArgs e) { }

        protected override void OnRenderMenuItemBackground(ToolStripItemRenderEventArgs e)
        {
            if (!e.Item.Selected || !e.Item.Enabled) return;
            Rectangle r = new Rectangle(4, 1, e.Item.Width - 8, e.Item.Height - 2);
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            using (GraphicsPath p = Theme.Round(r, 4))
            using (SolidBrush b = new SolidBrush(Theme.Hover)) e.Graphics.FillPath(b, p);
        }

        protected override void OnRenderItemText(ToolStripItemTextRenderEventArgs e)
        {
            e.TextColor = e.Item.Enabled ? Theme.Text : Theme.Muted;
            base.OnRenderItemText(e);
        }

        protected override void OnRenderArrow(ToolStripArrowRenderEventArgs e)
        {
            e.ArrowColor = Theme.Muted;
            base.OnRenderArrow(e);
        }

        protected override void OnRenderItemCheck(ToolStripItemImageRenderEventArgs e)
        {
            Rectangle r = e.ImageRectangle;
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            using (Pen p = new Pen(Theme.Accent, 2f))
            {
                float cx = r.X + r.Width / 2f, cy = r.Y + r.Height / 2f;
                e.Graphics.DrawLines(p, new PointF[] { new PointF(cx - 5, cy), new PointF(cx - 1.5f, cy + 3.5f), new PointF(cx + 5, cy - 4) });
            }
        }

        protected override void OnRenderSeparator(ToolStripSeparatorRenderEventArgs e)
        {
            int y = e.Item.Height / 2;
            using (Pen p = new Pen(Theme.Border)) e.Graphics.DrawLine(p, 8, y, e.Item.Width - 8, y);
        }

        class MenuColors : ProfessionalColorTable
        {
            public override Color ToolStripDropDownBackground { get { return Theme.IsDark ? Theme.Field : Color.White; } }
            public override Color MenuBorder { get { return Theme.Border; } }
            public override Color MenuItemBorder { get { return Color.Transparent; } }
            public override Color MenuItemSelected { get { return Theme.Hover; } }
            public override Color ImageMarginGradientBegin { get { return ToolStripDropDownBackground; } }
            public override Color ImageMarginGradientMiddle { get { return ToolStripDropDownBackground; } }
            public override Color ImageMarginGradientEnd { get { return ToolStripDropDownBackground; } }
            public override Color SeparatorDark { get { return Theme.Border; } }
            public override Color SeparatorLight { get { return Theme.Border; } }
        }
    }

    // 6.8.3: 이 프로그램 창 하나를 끄는(옮기는·크기 바꾸는) 중 — 창 옮기기도 같은 화면 스레드가 처리해서,
    //  그동안 미리보기 움직임(설정 미리보기 영상·효과, 꾸미기 미리보기, 구간 편집 재생)은 쉬어서 끊기지 않게 함
    public static class WindowDrag
    {
        static int depth;
        public static bool Active { get { return depth > 0; } }
        public static void Begin() { depth++; }
        public static void End() { if (depth > 0) depth--; }
    }

    // 6.10.1: 창이 앞에 없으면(다른 프로그램을 쓰는 중, 최소화) 그 창의 움직이는 미리보기를 쉼.
    //  설정 창을 열어 두기만 해도 미리보기가 영상을 네 개까지 계속 풀어서 PC 전체 CPU 의 15% 를 썼음 (24일 기록)
    public static class PreviewRest
    {
        [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
        [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
        [DllImport("user32.dll")] static extern bool IsWindowEnabled(IntPtr h);
        static readonly uint myPid = (uint)System.Diagnostics.Process.GetCurrentProcess().Id;
        static bool nativeOk = true;

        // underDialog = 그 창에서 연 창이 위에 떠 있는 동안에도 쉼 (꾸미기 창은 만들기 창에서 고치는 것을 미리 보여 주므로 false)
        public static bool Now(Form f, bool underDialog)
        {
            if (f.IsDisposed || !f.Visible || f.WindowState == FormWindowState.Minimized) return true;
            if (!nativeOk) return false;
            try
            {
                uint pid = 0;
                GetWindowThreadProcessId(GetForegroundWindow(), out pid);   // 앞에 창이 없거나(화면 잠금 등) 다른 프로그램 것이면 쉼
                return pid != myPid || (underDialog && !IsWindowEnabled(f.Handle));
            }
            catch (Exception) { nativeOk = false; return false; }   // 알 수 없으면 예전처럼 계속 움직임
        }
    }

    // 테마를 입히는 창 (설정·꾸미기·글귀 고치기·만들기 창 등)
    public class ThemedForm : Form
    {
        protected override void OnLoad(EventArgs e)
        {
            try { Theme.Attach(this); } catch (Exception) { }
            base.OnLoad(e);
        }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            try { Theme.TitleBar(this); } catch (Exception) { }
        }

        // 6.8.3: 끄는 동안 미리보기 움직임을 쉼 (WindowDrag) + 끈 뒤 한 줄 기록 (6.8.2 에선 설정 창만)
        System.Diagnostics.Stopwatch dragClock;
        long dragLastMs, dragMaxGap;
        int dragMoves, dragDpi;
        protected override void WndProc(ref Message m)
        {
            switch (m.Msg)
            {
                case 0x0231:   // WM_ENTERSIZEMOVE
                    if (dragClock == null) WindowDrag.Begin();
                    dragClock = System.Diagnostics.Stopwatch.StartNew();
                    dragLastMs = 0; dragMaxGap = 0; dragMoves = 0; dragDpi = 0;
                    break;
                case 0x0003:   // WM_MOVE
                case 0x0005:   // WM_SIZE
                    if (dragClock != null)
                    {
                        long now = dragClock.ElapsedMilliseconds;
                        if (dragMoves > 0) dragMaxGap = Math.Max(dragMaxGap, now - dragLastMs);
                        dragLastMs = now;
                        dragMoves++;
                    }
                    break;
                case 0x02E0:   // WM_DPICHANGED (화면 배율이 다른 모니터로 넘어감)
                    if (dragClock != null) dragDpi++;
                    break;
                case 0x0232:   // WM_EXITSIZEMOVE
                    if (dragClock != null)
                    {
                        WindowDrag.End();
                        double sec = dragClock.ElapsedMilliseconds / 1000.0;
                        if (sec >= 0.5 && dragMoves > 1)
                            Log.Write("창 끌기 (" + Text + ") " + sec.ToString("0.0") + "초: 위치 바뀜 " + dragMoves + "번 (초당 " + (dragMoves / sec).ToString("0") +
                                      "번), 가장 긴 멈춤 " + dragMaxGap + "ms" + (dragDpi > 0 ? ", 화면 배율이 다른 모니터로 " + dragDpi + "번 넘어감" : ""));
                        dragClock = null;
                    }
                    break;
            }
            base.WndProc(ref m);
        }

        protected override void OnFormClosed(FormClosedEventArgs e)
        {
            if (dragClock != null) { WindowDrag.End(); dragClock = null; }
            base.OnFormClosed(e);
        }
    }

    // 탭: 글자 + 고른 탭 아래 파란 줄 (윈도우 11 설정 창 느낌). 바탕은 창과 같은 색, 테두리 없음
    public class ModernTabs : TabControl
    {
        int hover = -1;

        public ModernTabs()
        {
            SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.ResizeRedraw, true);
            Padding = new Point(12, 6);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.Clear(Theme.Back);
            if (TabCount == 0) return;
            Rectangle first = GetTabRect(0);
            int lineY = first.Bottom + 1;
            using (Pen p = new Pen(Theme.Border)) g.DrawLine(p, 0, lineY, Width, lineY);
            g.SmoothingMode = SmoothingMode.AntiAlias;
            for (int i = 0; i < TabCount; i++)
            {
                Rectangle r = GetTabRect(i);
                bool sel = i == SelectedIndex;
                if (i == hover && !sel)
                    using (GraphicsPath gp = Theme.Round(new RectangleF(r.X + 2, r.Y + 2, r.Width - 4, r.Height - 3), 5))
                    using (SolidBrush b = new SolidBrush(Theme.Hover)) g.FillPath(b, gp);
                using (Font f = sel ? new Font(Font, FontStyle.Bold) : null)
                    TextRenderer.DrawText(g, TabPages[i].Text, f ?? Font, r, sel ? Theme.Text : Theme.Muted,
                                          TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPrefix);
                if (sel)
                    using (GraphicsPath gp = Theme.Round(new RectangleF(r.X + 10, lineY - 2, Math.Max(6, r.Width - 20), 3), 1.5f))
                    using (SolidBrush b = new SolidBrush(Theme.Accent)) g.FillPath(b, gp);
            }
        }

        protected override void OnMouseMove(MouseEventArgs e)
        {
            base.OnMouseMove(e);
            int h = -1;
            for (int i = 0; i < TabCount; i++) if (GetTabRect(i).Contains(e.Location)) h = i;
            if (h != hover) { hover = h; Invalidate(); }
        }

        protected override void OnMouseLeave(EventArgs e)
        {
            base.OnMouseLeave(e);
            if (hover != -1) { hover = -1; Invalidate(); }
        }

        protected override void OnSelectedIndexChanged(EventArgs e)
        {
            base.OnSelectedIndexChanged(e);
            Invalidate();
        }
    }

    // 화면 밝기 고르기: 작은 그림 버튼 3개 (반쪽 원 = 윈도우 따라가기, 해 = 밝게, 달 = 어둡게)
    public class ThemeButtons : Control
    {
        static readonly string[] Modes = { Theme.SystemMode, Theme.LightMode, Theme.DarkMode };
        static readonly string[] Tips = { "화면 밝기: 윈도우 따라가기", "화면 밝기: 밝게", "화면 밝기: 어둡게" };
        readonly ToolTip tip = new ToolTip();
        int hover = -1, tipFor = -1;

        public ThemeButtons()
        {
            SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.ResizeRedraw | ControlStyles.SupportsTransparentBackColor, true);
            Size = new Size(84, 26);
            Cursor = Cursors.Hand;
            Theme.Changed += OnThemeChanged;
        }

        void OnThemeChanged(object s, EventArgs e) { if (!IsDisposed) Invalidate(); }

        protected override void Dispose(bool disposing)
        {
            Theme.Changed -= OnThemeChanged;
            if (disposing) tip.Dispose();
            base.Dispose(disposing);
        }

        Rectangle Cell(int i)
        {
            int w = (Width - 4) / 3;
            return new Rectangle(i * (w + 2), 0, w, Height - 1);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.Clear(Parent != null ? Parent.BackColor : Theme.Back);
            g.SmoothingMode = SmoothingMode.AntiAlias;
            int cur = Array.IndexOf(Modes, Theme.Mode);
            for (int i = 0; i < 3; i++)
            {
                Rectangle r = Cell(i);
                bool sel = i == cur;
                if (sel || i == hover)
                    using (GraphicsPath gp = Theme.Round(r, 6))
                    using (SolidBrush b = new SolidBrush(sel ? Theme.Accent : Theme.Hover)) g.FillPath(b, gp);
                Color ic = sel ? Theme.AccentText : Theme.Muted;
                float cx = r.X + r.Width / 2f, cy = r.Y + r.Height / 2f, rad = Math.Min(r.Width, r.Height) * 0.24f;
                using (Pen p = new Pen(ic, 1.6f))
                using (SolidBrush b = new SolidBrush(ic))
                {
                    if (i == 0)
                    {
                        g.DrawEllipse(p, cx - rad, cy - rad, rad * 2, rad * 2);
                        g.FillPie(b, cx - rad, cy - rad, rad * 2, rad * 2, 90, 180);
                    }
                    else if (i == 1)
                    {
                        float c = rad * 0.62f;
                        g.FillEllipse(b, cx - c, cy - c, c * 2, c * 2);
                        for (int k = 0; k < 8; k++)
                        {
                            double a = Math.PI * k / 4;
                            g.DrawLine(p, cx + (float)Math.Cos(a) * rad * 1.0f, cy + (float)Math.Sin(a) * rad * 1.0f, cx + (float)Math.Cos(a) * rad * 1.45f, cy + (float)Math.Sin(a) * rad * 1.45f);
                        }
                    }
                    else
                    {
                        using (GraphicsPath moon = new GraphicsPath())
                        using (GraphicsPath cut = new GraphicsPath())
                        {
                            moon.AddEllipse(cx - rad * 1.1f, cy - rad * 1.1f, rad * 2.2f, rad * 2.2f);
                            cut.AddEllipse(cx - rad * 0.45f, cy - rad * 1.55f, rad * 2.2f, rad * 2.2f);
                            using (Region rg = new Region(moon))
                            {
                                rg.Exclude(cut);
                                g.FillRegion(b, rg);
                            }
                        }
                    }
                }
            }
        }

        protected override void OnMouseMove(MouseEventArgs e)
        {
            base.OnMouseMove(e);
            int h = -1;
            for (int i = 0; i < 3; i++) if (Cell(i).Contains(e.Location)) h = i;
            if (h != hover) { hover = h; Invalidate(); }
            if (h >= 0 && h != tipFor) { tipFor = h; try { tip.SetToolTip(this, Tips[h]); } catch (Exception) { } }
        }

        protected override void OnMouseLeave(EventArgs e)
        {
            base.OnMouseLeave(e);
            hover = -1; tipFor = -1;
            Invalidate();
        }

        protected override void OnMouseClick(MouseEventArgs e)
        {
            base.OnMouseClick(e);
            for (int i = 0; i < 3; i++)
                if (Cell(i).Contains(e.Location) && Modes[i] != Theme.Mode) { Theme.SetMode(Modes[i]); Invalidate(); }
        }
    }

    // ------------------------------------------------------------------
    // 비쳐 보기 (6.6.0): 마우스를 창 밖으로 빼면 창이 옅어져서 뒤의 실제 바탕화면이 보임
    //  모든 설정 창(설정·꾸미기·글귀 고치기·만들기)에 같이 적용. 창 위로 마우스를 올리면 다시 진하게
    // ------------------------------------------------------------------
    public static class SeeThrough
    {
        public static readonly string[] Values = { "Off", "Half", "Most", "Always" };
        public static readonly string[] Labels = { "끔", "마우스를 창 밖으로 빼면 반쯤 비침", "마우스를 창 밖으로 빼면 거의 투명", "항상 조금 비침 (창 위에서도)" };
        public static readonly string[] Short = { "비쳐 보기", "비쳐 보기: 반", "비쳐 보기: 투명", "비쳐 보기: 항상" };

        static string mode;
        static readonly List<WeakReference> forms = new List<WeakReference>();
        static Timer timer;
        public static event EventHandler Changed;

        public static string Mode
        {
            get
            {
                if (mode == null) { string m = ""; try { m = Engine.GetText("SeeThrough"); } catch (Exception) { } mode = Array.IndexOf(Values, m) > 0 ? m : "Off"; }
                return mode;
            }
        }

        public static void SetMode(string m)
        {
            if (Array.IndexOf(Values, m) < 0) m = "Off";
            mode = m;
            try { Engine.SetText("SeeThrough", m); } catch (Exception) { }
            Update(true);
            if (Changed != null) Changed(null, EventArgs.Empty);
        }

        public static void Register(Form f)
        {
            lock (forms) forms.Add(new WeakReference(f));
            Update(false);
        }

        static void Update(bool force)
        {
            bool on = Mode != "Off";
            if (on && timer == null) { timer = new Timer(); timer.Interval = 40; timer.Tick += delegate { Tick(); }; }
            if (timer != null) { if (on) timer.Start(); else timer.Stop(); }
            if (!on && force)
                foreach (Form f in Live()) try { if (f.Opacity < 1) f.Opacity = 1; } catch (Exception) { }
        }

        static List<Form> Live()
        {
            List<Form> l = new List<Form>();
            lock (forms)
            {
                forms.RemoveAll(w => { Form f = w.Target as Form; return f == null || f.IsDisposed; });
                foreach (WeakReference w in forms) { Form f = w.Target as Form; if (f != null && f.Visible) l.Add(f); }
            }
            return l;
        }

        [StructLayout(LayoutKind.Sequential)] struct POINT { public int X, Y; }
        [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(POINT p);
        [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr h, uint flags);
        [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
        static bool nativeOk = true;
        static readonly uint myPid = (uint)System.Diagnostics.Process.GetCurrentProcess().Id;

        // 마우스 밑의 창 (맨 바깥 창). 못 알아내면 Zero
        static IntPtr Under(out bool ours)
        {
            ours = false;
            if (!nativeOk) return IntPtr.Zero;
            try
            {
                Point c = Cursor.Position;
                POINT p; p.X = c.X; p.Y = c.Y;
                IntPtr h = WindowFromPoint(p);
                if (h == IntPtr.Zero) return h;
                IntPtr root = GetAncestor(h, 2);   // GA_ROOT
                uint pid;
                GetWindowThreadProcessId(root, out pid);
                ours = pid == myPid;
                return root;
            }
            catch (Exception) { nativeOk = false; return IntPtr.Zero; }
        }

        static void Tick()
        {
            List<Form> live = Live();
            if (live.Count == 0) return;
            string m = Mode;
            bool ours;
            IntPtr under = Under(out ours);
            bool busy = Control.MouseButtons != MouseButtons.None;
            Form active = Form.ActiveForm;
            foreach (Form f in live)
            {
                if (f.WindowState == FormWindowState.Minimized) continue;
                double target;
                if (m == "Always") target = 0.75;
                else
                {
                    bool over;
                    if (under != IntPtr.Zero) over = under == f.Handle || (ours && f == active && !IsManaged(under, live));   // 펼친 목록·메뉴·대화상자는 그 창 것으로
                    else over = f.Bounds.Contains(Cursor.Position);
                    if (busy && f.Opacity > 0.9) over = true;   // 끄는 중(크기 바꾸기 등)에는 그대로
                    target = over ? 0.999 : (m == "Most" ? 0.12 : 0.45);   // 1 대신 0.999: 반투명 창 모양을 켰다 껐다 안 해서 깜빡이지 않게
                }
                double now = f.Opacity;
                if (Math.Abs(now - target) < 0.01) continue;
                double step = target > now ? 0.2 : 0.12;   // 진해질 때는 빠르게
                double next = target > now ? Math.Min(target, now + step) : Math.Max(target, now - step);
                try { f.Opacity = next; } catch (Exception) { }
            }
        }

        static bool IsManaged(IntPtr h, List<Form> live)
        {
            foreach (Form f in live) if (f.IsHandleCreated && f.Handle == h) return true;
            return false;
        }

        // 고르는 버튼 (설정 창·꾸미기 창): 누르면 메뉴
        public static Button MakeButton(Control parent, int x, int y, int w, int h)
        {
            Button b = new Button();
            b.Tag = "seethrough";
            b.Location = new Point(x, y); b.Size = new Size(w, h);
            b.TextAlign = ContentAlignment.MiddleCenter;
            EventHandler refresh = delegate
            {
                if (b.IsDisposed) return;
                b.Text = Short[Math.Max(0, Array.IndexOf(Values, Mode))] + " ▾";
                b.FlatAppearance.BorderColor = Mode != "Off" ? Theme.Accent : Theme.Border;   // 켜져 있으면 파란 테두리
            };
            Changed += refresh;
            Theme.Changed += refresh;
            b.Disposed += delegate { Changed -= refresh; Theme.Changed -= refresh; };
            b.HandleCreated += delegate { refresh(null, EventArgs.Empty); };
            b.Click += delegate
            {
                ContextMenuStrip menu = new ContextMenuStrip();
                for (int i = 0; i < Values.Length; i++)
                {
                    string v = Values[i];
                    ToolStripMenuItem it = new ToolStripMenuItem(Labels[i]);
                    it.Checked = Mode == v;
                    it.Click += delegate { SetMode(v); };
                    menu.Items.Add(it);
                }
                menu.Items.Add(new ToolStripSeparator());
                ToolStripMenuItem help = new ToolStripMenuItem("저장하고 마우스를 창 밖으로 빼면 실제 바탕화면을 볼 수 있어요");
                help.Enabled = false;
                menu.Items.Add(help);
                menu.Show(b, new Point(0, b.Height));
            };
            try { new ToolTip().SetToolTip(b, "창을 비치게 해서 뒤의 실제 바탕화면을 봐요"); } catch (Exception) { }
            parent.Controls.Add(b);
            return b;
        }
    }

    // ------------------------------------------------------------------
    // 이 프로그램이 쓰는 CPU (6.6.0): 5초마다 재고, 처음 2분 뒤 한 번 · 그다음 10분마다 기록에 평균을 남김
    //  PC 전체(논리 프로세서 모두) 대비 % 와 코어 하나 대비 % 를 같이
    // ------------------------------------------------------------------
    public static class CpuMeter
    {
        static TimeSpan lastCpu;
        static DateTime lastWall = DateTime.MinValue;
        static double sumCpuMs, sumWallMs, recent = -1;
        static bool firstLogged;
        static DateTime memWantedAt = DateTime.MinValue;   // 메모리 나눠 보기를 남길 차례 (조용할 때까지 기다림)
        static int memRunning;

        public static double RecentPercent { get { return recent; } }   // 최근 5초, PC 전체 대비 (모르면 -1)

        public static void Sample()
        {
            try
            {
                TimeSpan cpu;
                using (System.Diagnostics.Process p = System.Diagnostics.Process.GetCurrentProcess()) cpu = p.TotalProcessorTime;
                DateTime now = DateTime.UtcNow;
                if (lastWall != DateTime.MinValue)
                {
                    double dc = (cpu - lastCpu).TotalMilliseconds, dw = (now - lastWall).TotalMilliseconds;
                    if (dw > 0 && dc >= 0)
                    {
                        recent = dc / dw / Environment.ProcessorCount * 100;
                        sumCpuMs += dc; sumWallMs += dw;
                    }
                }
                lastCpu = cpu; lastWall = now;
                if (sumWallMs >= (firstLogged ? 600000 : 120000))
                {
                    double all = sumCpuMs / sumWallMs / Environment.ProcessorCount * 100, core = sumCpuMs / sumWallMs * 100;
                    Log.Write("CPU 사용: 최근 " + Math.Round(sumWallMs / 60000) + "분 평균 " + all.ToString("0.0") + "% (PC 전체 " + Environment.ProcessorCount +
                              "스레드 대비, 코어 하나 대비 " + core.ToString("0") + "%) · 메모리 " + MemInfo.CurrentMB() + "MB");
                    sumCpuMs = sumWallMs = 0;
                    firstLogged = true;
                    memWantedAt = DateTime.Now;
                }
                // 바꾸는 중(준비·전환)이 아닐 때 한 줄. 1분 넘게 조용한 때가 없으면 그냥
                if (memWantedAt != DateTime.MinValue && (MemInfo.Quiet || (DateTime.Now - memWantedAt).TotalSeconds > 60) &&
                    System.Threading.Interlocked.CompareExchange(ref memRunning, 1, 0) == 0)
                {
                    bool quiet = MemInfo.Quiet;
                    memWantedAt = DateTime.MinValue;
                    System.Threading.Tasks.Task.Factory.StartNew(delegate
                    {
                        try { Log.Write(MemReport.Line(quiet)); }
                        catch (Exception ex) { Log.Write("메모리 나눠 보기 실패: " + ex.Message); }
                        finally { System.Threading.Interlocked.Exchange(ref memRunning, 0); }
                    });
                }
            }
            catch (Exception) { }
        }
    }
}
