// 6.8.0: 바탕화면 플레이어 — 알림 영역 아이콘을 누르면 뜨는 작은 창 (음악 플레이어처럼)
//  ⏮ 앞 화면 · ⏯ 사진 바꾸기 멈춤/다시 · ⏭ 다음 화면 · ♥ 즐겨찾기 · 🚫 다시 안 보기 · 방해 금지(움직임까지 멈춤)
//  모니터 고르기: 전체 / 1 / 2 / 3. 다음에 바뀔 때까지 남은 시간 막대, 지금 화면 그림
//  바탕화면 위(아이콘 뒤)에는 누를 수 있는 것을 둘 수 없어서 따로 뜨는 창으로. 다른 프로그램을 누르면 숨음
//  키: ← 앞 · → 다음 · Space 멈춤/다시 · 0~9 모니터 · Esc 닫기
//  6.8.1: ⚙ 알림 메뉴 · ◐ 투명도, 설정 창(모달)이 열려 있어도 같이 쓰기, 이 프로그램 창을 누를 땐 안 숨음
//  6.8.2: 📌 고정 (다른 곳을 눌러도 안 숨음, 전체 화면 창이 앞에 오면 잠깐 비켜 줌), 숨은 아이콘 창에서 눌렀을 때 그 창을 가리지 않기
//  6.8.3: 빈 곳을 끌어서 옮기기 (자리 기억, ◐ 메뉴에서 처음 자리로)
//  6.9.0: 📄 기록 파일 열기, 모니터마다 간격이면 그 모니터의 남은 시간, 화면 그림을 누르면 모니터 고르기·파일 위치 열기
//  6.9.1: ♥ 옆 '모두 멈춤'(모든 모니터의 사진 바꾸기·GIF·영상·꾸미기, 다시 누르면 다시 시작 — 자리를 비울 때).
//         '방해 금지'(6.9.4 까지 이름은 '움직임 멈춤')는 모니터 하나를 고를 때만 (전체일 땐 모두 멈춤과 같아서). '기록 N/N'은 남은 시간 줄 가운데로
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;

namespace WallpaperChanger
{
    // 플레이어가 부르는 것 (TrayApp 이 해 줌). 모두 화면 스레드에서
    public interface IPlayerHost
    {
        List<Dictionary<string, object>> PlayerMonitors();   // status.json 의 monitors 와 같은 꼴
        bool PlayerBusy { get; }
        bool PlayerPaused { get; }
        bool PlayerDnd { get; }
        string PlayerHeldBy { get; }                          // 6.10.0: 모든 모니터를 멈춘 프로그램 이름 (사용자가 멈췄거나 안 멈췄으면 "")
        DateTime? PlayerNextChange { get; }                   // 다음에 바뀌는 시각 (멈춤 등이면 null)
        int PlayerInterval { get; }                           // 초
        string PlayerProfile { get; }
        void PlayerPrev(int monitor);                         // 0 = 전체
        void PlayerNext(int monitor);
        void PlayerTogglePause(int monitor);
        void PlayerToggleMotion(int monitor);
        void PlayerFavorite(string item, bool on);
        void PlayerHide(string item, int monitor);
        ContextMenuStrip PlayerMenu();                        // 6.8.1: ⚙ (알림 영역 아이콘의 오른쪽 버튼 메뉴와 같은 것)
        DateTime? PlayerNextFor(string monitorId, out int interval);   // 6.9.0: 그 모니터가 다음에 바뀌는 시각·간격 (멈춤 등이면 null)
        void PlayerOpenLog();                                 // 6.9.0: 기록 파일(log.txt) 열기
    }

    public class PlayerForm : Form
    {
        readonly PlayerView view;
        readonly System.Windows.Forms.Timer tick = new System.Windows.Forms.Timer();
        public DateTime HiddenAt = DateTime.MinValue;   // 아이콘을 눌러 숨긴 직후 다시 열리지 않게
        bool menuOpen;
        // 6.8.1: 투명도 (100 = 안 비침) · 마우스를 올리면 진하게
        int opacityPct = 100;
        bool solidHover = true;
        readonly System.Windows.Forms.Timer fade = new System.Windows.Forms.Timer();
        IntPtr fgAtShow;            // 띄울 때 앞에 있던 창 (그 창 그대로면 숨기지 않음). Zero = 이 프로그램 창으로 옮겨 간 뒤
        bool noActivate;
        static bool loggedFocus;
        bool pinned;                // 6.8.2: 고정 — 다른 곳을 눌러도 안 숨음
        Point? savedPos;            // 6.8.3: 끌어서 옮긴 자리 (없으면 알림 영역 근처 오른쪽 아래)
        bool moving;
        Point moveFrom;
        bool aside;                 // 고정인데 전체 화면 창(게임·영상)이 앞에 와서 잠깐 숨은 중
        static readonly uint myPid = (uint)System.Diagnostics.Process.GetCurrentProcess().Id;

        [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int value, int size);
        [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
        [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
        [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
        [DllImport("user32.dll")] static extern bool EnableWindow(IntPtr h, bool enable);
        [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr h, uint flags);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr h, System.Text.StringBuilder sb, int max);
        [StructLayout(LayoutKind.Sequential)] struct RECT { public int Left, Top, Right, Bottom; }
        [StructLayout(LayoutKind.Sequential)] struct POINT { public int X, Y; }
        [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out RECT r);
        [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(POINT p);
        [DllImport("user32.dll")] static extern bool ReleaseCapture();
        [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr h, int msg, IntPtr w, IntPtr l);

        public PlayerForm(IPlayerHost host)
        {
            FormBorderStyle = FormBorderStyle.None;
            ShowInTaskbar = false;
            TopMost = true;
            StartPosition = FormStartPosition.Manual;
            Text = "바탕화면 플레이어";
            float k = 1f;
            try { using (Graphics g = CreateGraphics()) k = Math.Max(1f, g.DpiX / 96f); } catch (Exception) { }
            view = new PlayerView(this, host, k);
            view.Dock = DockStyle.Fill;
            Controls.Add(view);
            ClientSize = new Size((int)(420 * k), (int)(214 * k));
            tick.Interval = 500;
            tick.Tick += delegate { OnTick(); };
            // 6.8.1: 이 프로그램 창(설정 창 등)으로 옮겨 가면 그대로, 다른 프로그램으로 가면 숨음
            Deactivate += delegate { try { BeginInvoke((MethodInvoker)delegate { CheckForeground(true); }); } catch (Exception) { } };
            int pct;
            if (int.TryParse(Engine.GetText("PlayerOpacity"), out pct) && pct >= 20 && pct <= 100) opacityPct = pct;
            solidHover = Engine.GetText("PlayerSolidHover") != "0";
            pinned = Engine.GetText("PlayerPinned") == "1";
            string pos = Engine.GetText("PlayerPos");
            int comma = pos.IndexOf(',');
            int px, py;
            if (comma > 0 && int.TryParse(pos.Substring(0, comma), out px) && int.TryParse(pos.Substring(comma + 1), out py)) savedPos = new Point(px, py);
            fade.Interval = 30;
            fade.Tick += delegate { FadeStep(); };
        }

        protected override bool ShowWithoutActivation { get { return noActivate; } }

        // 6.8.1: 키는 여기서 (화살표·Space 가 대화 상자 키로 먼저 빠지지 않게)
        protected override bool ProcessCmdKey(ref Message msg, Keys keyData)
        {
            if (OnKey(keyData)) return true;
            return base.ProcessCmdKey(ref msg, keyData);
        }

        // 6.8.1: 설정 창은 모달이라 열리면 다른 창을 모두 끔 → 플레이어는 같이 쓰게 다시 켬
        protected override void WndProc(ref Message m)
        {
            // 6.8.3: 끌어서 옮기는 동안 다른 창 미리보기 움직임도 쉼 (WindowDrag), 다 옮기면 자리 기억
            if (m.Msg == 0x0231 && !moving) { moving = true; moveFrom = Location; WindowDrag.Begin(); }
            else if (m.Msg == 0x0232 && moving)
            {
                moving = false;
                WindowDrag.End();
                if (Location != moveFrom)
                {
                    savedPos = Location;
                    try { Engine.SetText("PlayerPos", Location.X + "," + Location.Y); } catch (Exception) { }
                }
            }
            base.WndProc(ref m);
            if (m.Msg == 0x000A && m.WParam == IntPtr.Zero && IsHandleCreated)   // WM_ENABLE (끔)
            {
                try { BeginInvoke((MethodInvoker)delegate { try { EnableWindow(Handle, true); } catch (Exception) { } }); } catch (Exception) { }
            }
        }

        protected override CreateParams CreateParams
        {
            get
            {
                CreateParams cp = base.CreateParams;
                cp.ClassStyle |= 0x00020000;   // CS_DROPSHADOW
                cp.ExStyle |= 0x00000080;      // WS_EX_TOOLWINDOW (Alt+Tab 에 안 나옴)
                return cp;
            }
        }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            try { int round = 2; DwmSetWindowAttribute(Handle, 33, ref round, 4); } catch (Exception) { }   // 윈도우 11 둥근 모서리
        }

        public bool MenuOpen { set { menuOpen = value; } }

        // 알림 영역 근처(마우스가 있는 화면의 오른쪽 아래)에 띄움. activate = 키보드를 바로 받게 앞으로 (설정 창과 같이 띄울 땐 false)
        public void ShowNear(Point cursor) { ShowNear(cursor, true, Rectangle.Empty); }

        public void ShowNear(Point cursor, bool activate) { ShowNear(cursor, activate, Rectangle.Empty); }

        // avoid = 가리면 안 되는 곳 (6.8.2: 숨은 아이콘 창 — 거기서 두 번 누르는 중일 수 있음)
        public void ShowNear(Point cursor, bool activate, Rectangle avoid)
        {
            if (!Visible)
            {
                Rectangle wa;
                try { wa = Screen.FromPoint(cursor).WorkingArea; } catch (Exception) { wa = Screen.PrimaryScreen.WorkingArea; }
                int m = (int)(12 * view.K);
                Rectangle r = new Rectangle(wa.Right - Width - m, wa.Bottom - Height - m, Width, Height);
                if (savedPos != null && OnScreen(new Rectangle(savedPos.Value, Size)))
                {
                    r.Location = savedPos.Value;   // 끌어서 옮겨 둔 자리
                    try { wa = Screen.FromRectangle(r).WorkingArea; } catch (Exception) { }
                }
                if (!avoid.IsEmpty && r.IntersectsWith(avoid))
                {
                    if (avoid.Top - m - Height >= wa.Top) r.Y = avoid.Top - m - Height;   // 그 창 위로
                    else r.X = Math.Max(wa.Left, avoid.Left - m - Width);                   // 안 되면 왼쪽으로
                }
                Location = r.Location;
            }
            view.Refresh(true);
            if (opacityPct < 100) Opacity = opacityPct / 100.0;
            aside = false;
            if (!Visible) { noActivate = !activate; Show(); noActivate = false; }
            if (activate) ActivateNow();
            fgAtShow = Fg();
            tick.Start();
            if (opacityPct < 100) fade.Start();
        }

        // 6.8.3: 숨긴 자리 그대로 다시 띄움 (두 번 누르기에서 첫 누름이 숨긴 것을 되돌릴 때). 앞으로 가져오지 않음
        public void ShowAgain()
        {
            if (Visible) return;
            view.Refresh(true);
            if (opacityPct < 100) Opacity = opacityPct / 100.0;
            aside = false;
            noActivate = true; Show(); noActivate = false;
            fgAtShow = Fg();
            tick.Start();
            if (opacityPct < 100) fade.Start();
        }

        // ---------------- 자리 (6.8.3) ----------------
        public bool Moved { get { return savedPos != null; } }

        // 빈 곳을 누르면 끌어서 옮기기 (제목 줄을 잡은 것처럼)
        public void BeginDrag()
        {
            if (!IsHandleCreated) return;
            try { ReleaseCapture(); SendMessage(Handle, 0x00A1 /* WM_NCLBUTTONDOWN */, (IntPtr)2 /* HTCAPTION */, IntPtr.Zero); } catch (Exception) { }
        }

        public void ResetPlace()
        {
            savedPos = null;
            try { Engine.SetText("PlayerPos", ""); } catch (Exception) { }
            if (!Visible) return;
            Rectangle wa = Screen.FromRectangle(Bounds).WorkingArea;
            int m = (int)(12 * view.K);
            Location = new Point(wa.Right - Width - m, wa.Bottom - Height - m);
        }

        // 반 넘게 보이는 화면이 있으면 (모니터를 빼거나 배치를 바꿨으면 처음 자리로)
        static bool OnScreen(Rectangle r)
        {
            foreach (Screen s in Screen.AllScreens)
            {
                Rectangle i = Rectangle.Intersect(s.WorkingArea, r);
                if (i.Width * (long)i.Height * 2 >= r.Width * (long)r.Height) return true;
            }
            return false;
        }

        // 앞으로 가져와 키보드를 받게 함
        public void ActivateNow()
        {
            if (!Visible) return;
            Activate();
            try { SetForegroundWindow(Handle); } catch (Exception) { }
            view.Focus();
            if (!loggedFocus && Fg() != IntPtr.Zero && Fg() != Handle)
            {
                loggedFocus = true;
                Log.Write("플레이어 창을 앞으로 가져오지 못했어요 (키보드는 플레이어를 한 번 누르면 받아요)");
            }
        }

        // 6.8.2: 아이콘을 누른 곳이 작업 표시줄이면 true. 숨은 아이콘 창(^ 를 눌러 펼친 곳) 등이면 false 와 그 창 자리
        //  (숨은 아이콘 창은 다른 창이 앞으로 오면 닫혀서, 플레이어를 바로 앞으로 가져오면 두 번 누르기가 끊김)
        public static bool ClickedOnTaskbar(Point p, out Rectangle where)
        {
            where = Rectangle.Empty;
            try
            {
                POINT pt; pt.X = p.X; pt.Y = p.Y;
                IntPtr h = WindowFromPoint(pt);
                if (h == IntPtr.Zero) return true;
                IntPtr root = GetAncestor(h, 2);   // GA_ROOT
                if (root == IntPtr.Zero) root = h;
                System.Text.StringBuilder sb = new System.Text.StringBuilder(128);
                GetClassName(root, sb, sb.Capacity);
                string c = sb.ToString();
                if (c == "Shell_TrayWnd" || c == "Shell_SecondaryTrayWnd") return true;
                RECT r;
                if (GetWindowRect(root, out r)) where = Rectangle.FromLTRB(r.Left, r.Top, r.Right, r.Bottom);
                return false;
            }
            catch (Exception) { return true; }
        }

        void OnTick()
        {
            if (aside)
            {
                // 전체 화면 창이 물러가면 다시 (앞으로 가져오지 않음)
                if (!pinned) { aside = false; tick.Stop(); return; }
                if (!FullscreenInFront()) { aside = false; noActivate = true; Show(); noActivate = false; fgAtShow = Fg(); if (opacityPct < 100) fade.Start(); }
                return;
            }
            view.Pulse();
            if (pinned && Visible && FullscreenInFront()) { aside = true; fade.Stop(); Hide(); return; }
            CheckForeground(false);
        }

        // 앞 창이 이 플레이어가 있는 모니터 전체를 덮음 (게임·전체 화면 영상 등). 바탕화면·작업 표시줄은 빼고
        bool FullscreenInFront()
        {
            IntPtr fg = Fg();
            if (fg == IntPtr.Zero || fg == Handle) return false;
            try
            {
                uint pid = 0;
                GetWindowThreadProcessId(fg, out pid);
                if (pid == myPid) return false;
                System.Text.StringBuilder sb = new System.Text.StringBuilder(128);
                GetClassName(fg, sb, sb.Capacity);
                string c = sb.ToString();
                if (c == "Progman" || c == "WorkerW" || c == "Shell_TrayWnd" || c == "Shell_SecondaryTrayWnd") return false;
                RECT r;
                if (!GetWindowRect(fg, out r)) return false;
                Rectangle sb2 = Screen.FromRectangle(Bounds).Bounds;
                return r.Left <= sb2.Left && r.Top <= sb2.Top && r.Right >= sb2.Right && r.Bottom >= sb2.Bottom;
            }
            catch (Exception) { return false; }
        }

        // ---------------- 고정 (6.8.2) ----------------
        public bool Pinned { get { return pinned; } }

        public void SetPinned(bool on)
        {
            pinned = on;
            try { Engine.SetText("PlayerPinned", on ? "1" : "0"); } catch (Exception) { }
            if (!on) fgAtShow = Fg();   // 끄는 순간 앞 창 기준으로 다시 (바로 숨지 않게)
        }

        public void HideNow()
        {
            if (moving) { moving = false; WindowDrag.End(); }
            tick.Stop();
            fade.Stop();
            aside = false;
            HiddenAt = DateTime.Now;
            Hide();
        }

        // 아이콘 위에 마우스를 올렸을 때: 창을 미리 만들고 작은 그림을 읽어 둠 (누르면 바로 뜨게)
        public void Warm()
        {
            try { IntPtr h = Handle; if (!Visible) view.Refresh(true); } catch (Exception) { }
        }

        // 앞에 있는 창이 다른 프로그램 것이면 숨김. 작업 표시줄·알림 영역은 빼고 (아이콘을 누르는 중 — 누름 처리에서 열고 닫음)
        void CheckForeground(bool fromDeactivate)
        {
            if (!Visible || menuOpen || pinned) return;   // 고정이면 다른 곳을 눌러도 그대로
            IntPtr fg = Fg();
            if (fg == IntPtr.Zero || fg == Handle) return;
            uint pid = 0;
            try { GetWindowThreadProcessId(fg, out pid); } catch (Exception) { return; }
            if (pid == myPid) { fgAtShow = IntPtr.Zero; return; }
            if (!fromDeactivate && fg == fgAtShow) return;
            if (IsTaskbar(fg)) return;
            HideNow();
        }

        // 윈도우 함수를 못 부르는 곳(시험용 mono 등)에선 Zero
        static IntPtr Fg()
        {
            try { return GetForegroundWindow(); } catch (Exception) { return IntPtr.Zero; }
        }

        static bool IsTaskbar(IntPtr h)
        {
            try
            {
                IntPtr root = GetAncestor(h, 2);   // GA_ROOT
                if (root == IntPtr.Zero) root = h;
                System.Text.StringBuilder sb = new System.Text.StringBuilder(128);
                GetClassName(root, sb, sb.Capacity);
                string c = sb.ToString();
                return c == "Shell_TrayWnd" || c == "Shell_SecondaryTrayWnd" || c == "NotifyIconOverflowWindow" || c == "TopLevelWindowForOverflowXamlIsland";
            }
            catch (Exception) { return false; }
        }

        // ---------------- 투명도 (6.8.1) ----------------
        public int OpacityPercent { get { return opacityPct; } }
        public bool SolidOnHover { get { return solidHover; } }

        public void SetOpacity(int pct, bool hover)
        {
            opacityPct = Math.Max(20, Math.Min(100, pct));
            solidHover = hover;
            try { Engine.SetText("PlayerOpacity", opacityPct.ToString()); Engine.SetText("PlayerSolidHover", solidHover ? "1" : "0"); } catch (Exception) { }
            if (opacityPct >= 100) { fade.Stop(); Opacity = 1; }
            else if (Visible) fade.Start();
        }

        void FadeStep()
        {
            if (!Visible || opacityPct >= 100) { fade.Stop(); if (opacityPct >= 100 && Opacity < 1) Opacity = 1; return; }
            bool over = menuOpen || Bounds.Contains(Cursor.Position);
            double target = solidHover && over ? 0.999 : opacityPct / 100.0;   // 1 대신 0.999: 반투명 창 모양을 켰다 껐다 안 해서 깜빡이지 않게
            double now = Opacity;
            double d = target - now;
            if (Math.Abs(d) < 0.005) return;
            Opacity = now + Math.Sign(d) * Math.Min(Math.Abs(d), 0.09);
        }

        // 바꾸기가 끝났을 때 등
        public void RefreshSoon() { if (Visible) view.Refresh(true); }

        bool OnKey(Keys k)
        {
            if (menuOpen) return false;
            switch (k)
            {
                case Keys.Escape: HideNow(); return true;
                case Keys.Left: view.Do(PlayerView.Act.Prev); return true;
                case Keys.Right: view.Do(PlayerView.Act.Next); return true;
                case Keys.Space: view.Do(PlayerView.Act.Pause); return true;
            }
            if (k >= Keys.D0 && k <= Keys.D9) { view.Pick(k - Keys.D0); return true; }
            if (k >= Keys.NumPad0 && k <= Keys.NumPad9) { view.Pick(k - Keys.NumPad0); return true; }
            return false;
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing) { tick.Dispose(); fade.Dispose(); view.DropThumbs(); }
            base.Dispose(disposing);
        }
    }

    // 직접 그리는 판 (테마 색을 그대로 씀)
    public class PlayerView : Control
    {
        public enum Act { None, Prev, Pause, Next, Fav, Hide, Motion, Chip, Gear, Opacity, Pin, Log, Open, AllStop }

        class Hit { public Rectangle R; public Act A; public int Chip; public string Tip; }

        readonly PlayerForm form;
        readonly IPlayerHost host;
        public readonly float K;
        readonly ToolTip tip = new ToolTip();
        readonly List<Hit> hits = new List<Hit>();
        Hit hover, down;
        static int selected;   // 0 = 전체 (다음에 열어도 기억)
        List<Dictionary<string, object>> mons = new List<Dictionary<string, object>>();
        DateTime monsAt = DateTime.MinValue;
        readonly Dictionary<string, Bitmap> thumbs = new Dictionary<string, Bitmap>(StringComparer.OrdinalIgnoreCase);
        readonly HashSet<string> loading = new HashSet<string>(StringComparer.OrdinalIgnoreCase);

        public PlayerView(PlayerForm form, IPlayerHost host, float k)
        {
            this.form = form;
            this.host = host;
            K = k;
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.UserPaint | ControlStyles.ResizeRedraw, true);
            Font = new Font("Malgun Gothic", 9f);
            Theme.Keep(this);
            tip.InitialDelay = 400;
        }

        int S(float v) { return (int)Math.Round(v * K); }

        public void Pulse()
        {
            if ((DateTime.Now - monsAt).TotalSeconds >= 3) Refresh(true);
            else Invalidate();
        }

        public void Refresh(bool data)
        {
            if (data)
            {
                try { mons = host.PlayerMonitors() ?? new List<Dictionary<string, object>>(); } catch (Exception) { mons = new List<Dictionary<string, object>>(); }
                monsAt = DateTime.Now;
                if (selected > mons.Count) selected = 0;
                foreach (Dictionary<string, object> m in mons) WantThumb(Str(m, "image"));
                TrimThumbs();
            }
            Invalidate();
        }

        public void Pick(int n)
        {
            if (n < 0 || n > mons.Count) return;
            selected = n;
            Invalidate();
        }

        // ---------------- 자료 ----------------
        static string Str(Dictionary<string, object> d, string k) { object o; return d.TryGetValue(k, out o) && o != null ? o.ToString() : ""; }
        static int Int(Dictionary<string, object> d, string k) { object o; return d.TryGetValue(k, out o) && o is int ? (int)o : 0; }
        static string[] Photos(Dictionary<string, object> d) { object o; return d.TryGetValue(k_photos, out o) && o is string[] ? (string[])o : new string[0]; }
        const string k_photos = "photos";

        Dictionary<string, object> Mon(int index)
        {
            foreach (Dictionary<string, object> m in mons) if (Int(m, "index") == index) return m;
            return null;
        }

        // 파일 이름만 (영상 구간 "?2" 는 '구간 2' 로). 파일이 없어도 글자만으로
        static string NameOf(string item)
        {
            string f = item ?? "", clip = null;
            int q = f.LastIndexOf('?');
            if (q > 0 && q < f.Length - 1 && f.IndexOf("://", StringComparison.Ordinal) < 0) { clip = f.Substring(q + 1); f = f.Substring(0, q); }
            int slash = Math.Max(f.LastIndexOf('\\'), f.LastIndexOf('/'));
            string n = slash >= 0 ? f.Substring(slash + 1) : f;
            int dot = n.LastIndexOf('.');
            if (dot > 0) n = n.Substring(0, dot);
            if (n.Length == 0) n = item ?? "";
            return clip != null ? n + " · 구간 " + clip : n;
        }

        // ---------------- 작은 그림 (뒤에서 읽음) ----------------
        void WantThumb(string path)
        {
            if (string.IsNullOrEmpty(path)) return;
            lock (thumbs) { if (thumbs.ContainsKey(path) || loading.Contains(path)) return; loading.Add(path); }
            int max = S(150);
            ThreadPool.QueueUserWorkItem(delegate
            {
                Bitmap b = null;
                try
                {
                    using (FileStream fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
                    using (Image img = Image.FromStream(fs, false, false))
                    {
                        double s = Math.Min(1.0, Math.Min((double)max / img.Width, (double)max / img.Height));
                        int w = Math.Max(1, (int)(img.Width * s)), h = Math.Max(1, (int)(img.Height * s));
                        b = new Bitmap(w, h, PixelFormat.Format32bppPArgb);
                        using (Graphics g = Graphics.FromImage(b))
                        {
                            g.InterpolationMode = InterpolationMode.HighQualityBicubic;
                            g.DrawImage(img, 0, 0, w, h);
                        }
                    }
                }
                catch (Exception) { }
                lock (thumbs)
                {
                    loading.Remove(path);
                    if (b != null) thumbs[path] = b;
                }
                try { if (IsHandleCreated) BeginInvoke((MethodInvoker)Invalidate); } catch (Exception) { }
            });
        }

        // 오래 켜 두면 쌓이지 않게: 지금 쓰는 것만 남김. 6.9.9: 화면 스레드에서만 버림 (예전엔 뒤에서 버려서, 그리는 중이던 그림이면 플레이어가 깨질 수 있었음)
        void TrimThumbs()
        {
            lock (thumbs)
            {
                if (thumbs.Count <= 24) return;
                HashSet<string> now = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                foreach (Dictionary<string, object> m in mons) now.Add(Str(m, "image"));
                List<string> drop = new List<string>();
                foreach (string k in thumbs.Keys) if (!now.Contains(k)) drop.Add(k);
                foreach (string k in drop) { thumbs[k].Dispose(); thumbs.Remove(k); }
            }
        }

        public void DropThumbs()
        {
            lock (thumbs) { foreach (Bitmap b in thumbs.Values) b.Dispose(); thumbs.Clear(); }
        }

        Bitmap Thumb(string path)
        {
            if (string.IsNullOrEmpty(path)) return null;
            lock (thumbs) { Bitmap b; return thumbs.TryGetValue(path, out b) ? b : null; }
        }

        // ---------------- 그리기 ----------------
        Color Back { get { return Theme.IsDark ? Theme.Back : Color.FromArgb(250, 250, 251); } }

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.ClearTypeGridFit;
            g.Clear(Back);
            using (Pen border = new Pen(Theme.Border)) g.DrawRectangle(border, 0, 0, Width - 1, Height - 1);
            hits.Clear();
            int W = Width;
            bool busy = host.PlayerBusy;

            // 제목 + 모니터 고르기
            using (Font small = new Font(Font.FontFamily, 8.5f))
            using (Brush muted = new SolidBrush(Theme.Muted))
                g.DrawString("바탕화면 플레이어", small, muted, S(14), S(13));
            int x = W - S(14);
            for (int i = mons.Count; i >= 0; i--)
            {
                string t = i == 0 ? "전체" : i.ToString();
                int cw = i == 0 ? S(42) : S(26);
                x -= cw;
                Rectangle r = new Rectangle(x, S(9), cw, S(22));
                DrawChip(g, r, t, selected == i);
                Hit h = new Hit(); h.R = r; h.A = Act.Chip; h.Chip = i; h.Tip = i == 0 ? "모든 모니터 (키 0)" : i + "번 모니터 (키 " + i + ")";
                hits.Add(h);
                x -= S(4);
            }
            // 6.8.1: ⚙ 메뉴 · ◐ 투명도 (모니터 고르기 왼쪽)
            int ib = S(24);
            x -= S(4);
            AddSmall(g, Act.Gear, new Rectangle(x - ib, S(8), ib, ib), "메뉴 (멈춤·프로필·설정·종료 등)");
            x -= ib + S(2);
            AddSmall(g, Act.Opacity, new Rectangle(x - ib, S(8), ib, ib), "투명도·위치 (지금 " + form.OpacityPercent + "%)");
            x -= ib + S(2);
            AddSmall(g, Act.Pin, new Rectangle(x - ib, S(8), ib, ib), form.Pinned ? "고정 켬: 다른 곳을 눌러도 안 숨어요 (누르면 끔)" : "고정: 다른 곳을 눌러도 안 숨게 (지금 꺼짐)");
            x -= ib + S(2);
            AddSmall(g, Act.Log, new Rectangle(x - ib, S(8), ib, ib), "오늘 기록 열기");   // 6.9.0

            // 지금 화면 그림
            Rectangle box = new Rectangle(S(14), S(40), S(136), S(86));
            using (GraphicsPath p = Theme.Round(box, S(6)))
            using (Brush fb = new SolidBrush(Theme.IsDark ? Theme.Field : Color.FromArgb(236, 237, 240)))
                g.FillPath(fb, p);
            DrawScreens(g, box);

            // 글
            int tx = box.Right + S(12), tw = W - tx - S(14);
            string line1, line2, line3;
            Describe(out line1, out line2, out line3);
            using (Font bold = new Font(Font.FontFamily, 10f, FontStyle.Bold))
            using (Brush text = new SolidBrush(Theme.Text))
            using (Brush muted = new SolidBrush(Theme.Muted))
            using (StringFormat sf = new StringFormat())
            {
                sf.Trimming = StringTrimming.EllipsisCharacter;
                sf.FormatFlags = StringFormatFlags.NoWrap;
                g.DrawString(line1, bold, text, new RectangleF(tx, S(42), tw, S(22)), sf);
                g.DrawString(line2, Font, muted, new RectangleF(tx, S(66), tw, S(20)), sf);
            }
            using (Brush muted = new SolidBrush(Theme.Muted))
            using (StringFormat sf3 = new StringFormat())
            {
                sf3.Trimming = StringTrimming.EllipsisCharacter;   // 셋째 줄(프로필·멈춤 상태)은 길면 두 줄까지
                sf3.FormatFlags = StringFormatFlags.LineLimit;
                g.DrawString(line3, Font, muted, new RectangleF(tx, S(86), tw, S(38)), sf3);
            }

            // 남은 시간 막대
            DrawProgress(g, new Rectangle(S(14), S(136), W - S(28), S(4)));

            // 버튼 줄
            int cy = S(186), big = S(44), mid = S(36), sm = S(32);
            int cx = W / 2;
            bool none = selected > 0 && Mon(selected) == null;
            AddButton(g, Act.Prev, new Rectangle(cx - big / 2 - S(10) - mid, cy - mid / 2, mid, mid), !busy && !none, "앞 화면으로 (←, Ctrl+Alt+Q)");
            AddButton(g, Act.Pause, new Rectangle(cx - big / 2, cy - big / 2, big, big), !none, IsHeld() ? "다시 시작 (Space)" : "사진 바꾸기 멈춤 (Space)");
            AddButton(g, Act.Next, new Rectangle(cx + big / 2 + S(10), cy - mid / 2, mid, mid), !busy && !none, "다음 화면으로 (→, Ctrl+Alt+W)");
            bool one = selected > 0 && !none && Photos(Mon(selected)).Length > 0;
            AddButton(g, Act.Fav, new Rectangle(cx - big / 2 - S(10) - mid - S(14) - sm, cy - sm / 2, sm, sm), one, one ? "즐겨찾기 (더 자주 나옴)" : "모니터를 선택하면 쓸 수 있어요");
            AddButton(g, Act.Hide, new Rectangle(cx + big / 2 + S(10) + mid + S(14), cy - sm / 2, sm, sm), one && !busy, one ? "이 사진 다시 안 보기 (바로 바꿈)" : "모니터를 선택하면 쓸 수 있어요");
            // 6.9.1: 모두 멈춤 (♥ 옆, 왼쪽 끝) — 모든 모니터의 사진 바꾸기·움직임 (방해 금지), 다시 누르면 다시 시작
            Rectangle ar = new Rectangle(S(14), cy - S(12), S(70), S(24));
            bool allHeld = host.PlayerPaused && host.PlayerDnd;
            DrawPill(g, ar, "모두 멈춤", allHeld, hover != null && hover.A == Act.AllStop);
            Hit ah = new Hit(); ah.R = ar; ah.A = Act.AllStop;
            ah.Tip = allHeld ? "모두 다시 시작" : "모든 모니터 방해 금지: 사진 바꾸기·GIF·영상·꾸미기 모두 멈춤 (다시 누르면 다시 시작)";
            hits.Add(ah);
            // 방해 금지 (오른쪽 끝) — 6.9.1: 모니터 하나를 고를 때만. 6.9.5: 알림 메뉴와 같은 이름으로 (예전 '움직임 멈춤')
            if (selected > 0)
            {
                Rectangle mr = new Rectangle(W - S(14) - S(70), cy - S(12), S(70), S(24));
                bool motionHeld = MotionHeld();
                DrawPill(g, mr, "방해 금지", motionHeld, hover != null && hover.A == Act.Motion);
                Hit mh = new Hit(); mh.R = mr; mh.A = none ? Act.None : Act.Motion; mh.Tip = motionHeld ? "이 모니터 다시 시작" : "이 모니터 방해 금지: 사진 바꾸기·GIF·영상·꾸미기 모두 멈춤 (다시 누르면 다시 시작)"; hits.Add(mh);
            }
        }

        void DrawChip(Graphics g, Rectangle r, string t, bool on)
        {
            bool hv = hover != null && hover.A == Act.Chip && hover.R == r;
            using (GraphicsPath p = Theme.Round(r, S(5)))
            using (Brush b = new SolidBrush(on ? Theme.Accent : hv ? Theme.Hover : (Theme.IsDark ? Theme.Field : Color.FromArgb(236, 237, 240))))
                g.FillPath(b, p);
            TextRenderer.DrawText(g, t, Font, r, on ? Theme.AccentText : Theme.Text, TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter);
        }

        void DrawPill(Graphics g, Rectangle r, string t, bool on, bool hv)
        {
            using (GraphicsPath p = Theme.Round(r, r.Height / 2f))
            {
                using (Brush b = new SolidBrush(on ? Theme.Accent : hv ? Theme.Hover : Back)) g.FillPath(b, p);
                if (!on) using (Pen pen = new Pen(Theme.Border)) g.DrawPath(pen, p);
            }
            using (Font f = new Font(Font.FontFamily, 8f))
                TextRenderer.DrawText(g, t, f, r, on ? Theme.AccentText : Theme.Text, TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter);
        }

        // 모니터 그림: 전체면 모니터 배치대로 작게, 하나면 그 모니터만
        void DrawScreens(Graphics g, Rectangle box)
        {
            List<Dictionary<string, object>> show = new List<Dictionary<string, object>>();
            if (selected == 0) show.AddRange(mons);
            else { Dictionary<string, object> m = Mon(selected); if (m != null) show.Add(m); }
            if (show.Count == 0) return;
            int minX = int.MaxValue, minY = int.MaxValue, maxX = int.MinValue, maxY = int.MinValue;
            foreach (Dictionary<string, object> m in show)
            {
                int mx = selected == 0 ? Int(m, "x") : 0, my = selected == 0 ? Int(m, "y") : 0;
                minX = Math.Min(minX, mx); minY = Math.Min(minY, my);
                maxX = Math.Max(maxX, mx + Math.Max(1, Int(m, "width"))); maxY = Math.Max(maxY, my + Math.Max(1, Int(m, "height")));
            }
            Rectangle inner = Rectangle.Inflate(box, -S(6), -S(6));
            double s = Math.Min((double)inner.Width / (maxX - minX), (double)inner.Height / (maxY - minY));
            int ox = inner.X + (int)((inner.Width - (maxX - minX) * s) / 2), oy = inner.Y + (int)((inner.Height - (maxY - minY) * s) / 2);
            g.InterpolationMode = InterpolationMode.HighQualityBilinear;
            foreach (Dictionary<string, object> m in show)
            {
                int mx = selected == 0 ? Int(m, "x") : 0, my = selected == 0 ? Int(m, "y") : 0;
                Rectangle r = new Rectangle(ox + (int)((mx - minX) * s), oy + (int)((my - minY) * s),
                                            Math.Max(2, (int)(Int(m, "width") * s) - (selected == 0 ? 2 : 0)), Math.Max(2, (int)(Int(m, "height") * s) - (selected == 0 ? 2 : 0)));
                Bitmap b = Thumb(Str(m, "image"));
                if (b != null) g.DrawImage(b, r);
                else using (Brush gb = new SolidBrush(Theme.IsDark ? Color.FromArgb(60, 60, 64) : Color.FromArgb(210, 212, 218))) g.FillRectangle(gb, r);
                if (selected == 0)
                    TextRenderer.DrawText(g, Int(m, "index").ToString(), Font, r, Color.White, TextFormatFlags.Left | TextFormatFlags.Top);
                if (!string.IsNullOrEmpty(Str(m, "held")))
                    using (Brush dim = new SolidBrush(Color.FromArgb(110, 0, 0, 0))) g.FillRectangle(dim, r);
                // 6.9.0: 전체일 때 모니터 그림을 누르면 그 모니터 고르기
                if (selected == 0)
                {
                    Hit h = new Hit(); h.R = r; h.A = Act.Chip; h.Chip = Int(m, "index"); h.Tip = Int(m, "index") + "번 모니터 선택";
                    hits.Add(h);
                }
            }
            // 6.9.0: 모니터 하나를 고른 때 그림을 누르면 파일 위치 열기
            if (selected > 0 && show.Count == 1 && Photos(show[0]).Length > 0)
            {
                Hit h = new Hit(); h.R = box; h.A = Act.Open; h.Tip = "누르면 파일 위치 열기";
                hits.Add(h);
            }
        }

        void Describe(out string l1, out string l2, out string l3)
        {
            string prof = host.PlayerProfile;
            string state = host.PlayerBusy ? "바꾸는 중…" : host.PlayerPaused ? (host.PlayerDnd ? "모두 방해 금지 중" : "모두 멈춤 중") + By(host.PlayerHeldBy) : "";
            if (selected == 0)
            {
                l1 = mons.Count == 0 ? "모니터를 읽는 중" : "모니터 " + mons.Count + "개";
                List<string> held = new List<string>();
                foreach (Dictionary<string, object> m in mons) if (Str(m, "held").Length > 0) held.Add(Int(m, "index") + "번");
                string iv = IntervalsText();
                l2 = held.Count > 0 ? string.Join(", ", held.ToArray()) + " 모니터는 멈춤" : iv.Length > 0 ? "간격: " + iv : "모든 모니터를 같이 바꿔요";
            }
            else
            {
                Dictionary<string, object> m = Mon(selected);
                string[] ph = m != null ? Photos(m) : new string[0];
                l1 = ph.Length > 0 ? NameOf(ph[0]) : (m == null ? "이 모니터가 없어요" : "아직 바꾼 적 없음");
                l2 = selected + "번 모니터" + (ph.Length > 1 ? " · " + ph.Length + "장 나란히" : "") + (ph.Length > 0 && PhotoPrefs.IsFavorite(ph[0]) ? " · ★" : "") +
                     (m != null && IntervalsText().Length > 0 && Int(m, "intervalSeconds") > 0 ? " · " + ConfigStore.IntervalText(Int(m, "intervalSeconds")) + "마다" : "");
                if (m != null)
                {
                    string h = Str(m, "held");
                    if (h.Length > 0) state = (h == "dnd" ? "이 모니터 방해 금지" : "이 모니터 멈춤") + By(Str(m, "heldBy") == "user" ? "" : OrderDesk.NameOf(Str(m, "heldBy"))) + (state.Length > 0 ? " · " + state : "");
                }
            }
            List<string> parts = new List<string>();
            if (!string.IsNullOrEmpty(prof)) parts.Add("프로필 " + prof);
            if (state.Length > 0) parts.Add(state);
            l3 = string.Join(" · ", parts.ToArray());
        }

        static string By(string name) { return name.Length > 0 ? " (" + name + ")" : ""; }   // 6.10.0: 누가 멈췄는지

        // 6.9.0: 모니터마다 간격이 다르면 "1번 30초 · 2번 1분 · 3번 30초", 모두 같으면 ""
        string IntervalsText()
        {
            List<string> parts = new List<string>();
            int first = -1;
            bool differ = false;
            foreach (Dictionary<string, object> m in mons)
            {
                int iv = Int(m, "intervalSeconds");
                if (iv <= 0) continue;
                if (first < 0) first = iv; else if (iv != first) differ = true;
                parts.Add(Int(m, "index") + "번 " + ConfigStore.IntervalText(iv));
            }
            return differ ? string.Join(" · ", parts.ToArray()) : "";
        }

        string HistoryText()
        {
            if (selected == 0) return "";
            Dictionary<string, object> m = Mon(selected);
            if (m == null) return "";
            int c, n;
            ShowHistory.Position(Str(m, "id"), out c, out n);
            return n > 1 ? "기록 " + (c + 1) + "/" + n : "";
        }

        bool IsHeld()
        {
            if (host.PlayerPaused) return true;
            if (selected == 0) return false;
            Dictionary<string, object> m = Mon(selected);
            return m != null && Str(m, "held").Length > 0;
        }

        bool MotionHeld()
        {
            if (host.PlayerPaused && host.PlayerDnd) return true;
            if (selected == 0) return false;
            Dictionary<string, object> m = Mon(selected);
            return m != null && Str(m, "held") == "dnd";
        }

        void DrawProgress(Graphics g, Rectangle r)
        {
            DateTime? next = host.PlayerNextChange;
            double interval = Math.Max(1, host.PlayerInterval);
            // 6.9.0: 모니터 하나를 고르면 그 모니터의 다음 시각 (모니터마다 간격이 다를 수 있어서)
            Dictionary<string, object> sm = selected > 0 ? Mon(selected) : null;
            if (sm != null && next != null)
            {
                int iv;
                DateTime? own = host.PlayerNextFor(Str(sm, "id"), out iv);
                if (own != null) { next = own; interval = Math.Max(1, iv); }
            }
            bool held = IsHeld();
            double frac = 0;
            string left = "", right = "";
            if (host.PlayerBusy) { frac = 1; left = "바꾸는 중"; }
            else if (held) { left = "멈춤"; }
            else if (next != null)
            {
                double remain = Math.Max(0, (next.Value - DateTime.Now).TotalSeconds);
                frac = Math.Max(0, Math.Min(1, 1 - remain / interval));
                left = "다음 " + next.Value.ToString("HH:mm:ss");
                TimeSpan ts = TimeSpan.FromSeconds(Math.Ceiling(remain));
                right = (ts.TotalHours >= 1 ? ((int)ts.TotalHours) + ":" + ts.Minutes.ToString("00") : ts.Minutes.ToString()) + ":" + ts.Seconds.ToString("00") + " 남음";
            }
            using (GraphicsPath p = Theme.Round(r, r.Height / 2f))
            using (Brush b = new SolidBrush(Theme.IsDark ? Theme.Field : Color.FromArgb(226, 228, 233)))
                g.FillPath(b, p);
            if (frac > 0)
            {
                Rectangle f = new Rectangle(r.X, r.Y, Math.Max(r.Height, (int)(r.Width * frac)), r.Height);
                using (GraphicsPath p = Theme.Round(f, r.Height / 2f))
                using (Brush b = new SolidBrush(Theme.Accent))
                    g.FillPath(b, p);
            }
            using (Font small = new Font(Font.FontFamily, 8f))
            {
                Rectangle tr = new Rectangle(r.X, r.Bottom + S(3), r.Width, S(16));
                TextRenderer.DrawText(g, left, small, tr, Theme.Muted, TextFormatFlags.Left | TextFormatFlags.Top);
                TextRenderer.DrawText(g, right, small, tr, Theme.Muted, TextFormatFlags.Right | TextFormatFlags.Top);
                // 6.9.1: 기록 자리 (예전엔 버튼 줄 왼쪽 끝 — 거기에 '모두 멈춤')
                string pos = HistoryText();
                if (pos.Length > 0) TextRenderer.DrawText(g, pos, small, tr, Theme.Muted, TextFormatFlags.HorizontalCenter | TextFormatFlags.Top);
            }
        }

        void AddButton(Graphics g, Act a, Rectangle r, bool enabled, string tipText)
        {
            bool hv = enabled && hover != null && hover.A == a;
            bool main = a == Act.Pause;
            Color ink = enabled ? (main ? Theme.AccentText : Theme.Text) : Theme.Muted;
            if (main)
                using (Brush b = new SolidBrush(enabled ? (hv ? Theme.AccentHover : Theme.Accent) : Theme.Border)) g.FillEllipse(b, r);
            else if (hv)
                using (Brush b = new SolidBrush(Theme.Hover)) g.FillEllipse(b, r);
            DrawIcon(g, a, r, ink);
            Hit h = new Hit(); h.R = r; h.A = enabled ? a : Act.None; h.Tip = tipText;
            hits.Add(h);
        }

        // 6.8.1: 제목 줄의 작은 버튼 (⚙ · ◐)
        void AddSmall(Graphics g, Act a, Rectangle r, string tipText)
        {
            bool hv = hover != null && hover.A == a;
            bool on = a == Act.Pin && form.Pinned;
            if (on) using (Brush b = new SolidBrush(hv ? Theme.AccentHover : Theme.Accent)) g.FillEllipse(b, r);
            else if (hv) using (Brush b = new SolidBrush(Theme.Hover)) g.FillEllipse(b, r);
            Color ink = on ? Theme.AccentText : Theme.Text;
            float cx = r.X + r.Width / 2f, cy = r.Y + r.Height / 2f, u = r.Width / 24f;
            using (Brush b = new SolidBrush(ink))
            using (Pen pen = new Pen(ink, Math.Max(1.2f, 1.4f * K)))
            {
                if (a == Act.Gear)
                {
                    // 톱니 8개 + 가운데 구멍
                    using (GraphicsPath p = new GraphicsPath())
                    {
                        List<PointF> pts = new List<PointF>();
                        float ro = 8.2f * u, ri = 6.3f * u;
                        for (int i = 0; i < 8; i++)
                        {
                            double c = i * Math.PI / 4;
                            double[] angs = { c - 0.30, c - 0.17, c + 0.17, c + 0.30 };
                            float[] rads = { ri, ro, ro, ri };
                            for (int j = 0; j < 4; j++) pts.Add(new PointF(cx + (float)Math.Cos(angs[j]) * rads[j], cy + (float)Math.Sin(angs[j]) * rads[j]));
                        }
                        p.AddPolygon(pts.ToArray());
                        float h = 2.7f * u;
                        p.AddEllipse(cx - h, cy - h, h * 2, h * 2);   // 겹친 곳은 비움 (Alternate)
                        g.FillPath(b, p);
                    }
                }
                else if (a == Act.Pin)
                {
                    // 압정 (45도 기울임): 머리 · 몸 · 바늘
                    GraphicsState st = g.Save();
                    g.TranslateTransform(cx, cy);
                    g.RotateTransform(45);
                    g.FillRectangle(b, -3.2f * u, -8f * u, 6.4f * u, 2.2f * u);     // 머리
                    g.FillRectangle(b, -2.2f * u, -6f * u, 4.4f * u, 5.5f * u);     // 몸
                    g.FillRectangle(b, -4.6f * u, -0.8f * u, 9.2f * u, 1.8f * u);   // 받침
                    g.DrawLine(pen, 0, 1f * u, 0, 8.2f * u);                         // 바늘
                    g.Restore(st);
                }
                else if (a == Act.Log)
                {
                    // 📄 종이 (오른쪽 위 접힘) + 글줄 셋
                    float w = 6.2f * u, h = 8f * u, f = 3f * u;
                    PointF[] page = { new PointF(cx - w, cy - h), new PointF(cx + w - f, cy - h), new PointF(cx + w, cy - h + f),
                                      new PointF(cx + w, cy + h), new PointF(cx - w, cy + h) };
                    g.DrawPolygon(pen, page);
                    g.DrawLine(pen, cx + w - f, cy - h, cx + w - f, cy - h + f);
                    g.DrawLine(pen, cx + w - f, cy - h + f, cx + w, cy - h + f);
                    for (int i = 0; i < 3; i++) g.DrawLine(pen, cx - w + 2.4f * u, cy - 2.2f * u + i * 3.4f * u, cx + w - 2.4f * u, cy - 2.2f * u + i * 3.4f * u);
                }
                else
                {
                    // ◐ 반만 칠한 동그라미
                    float s = 7f * u;
                    g.FillPie(b, cx - s, cy - s, s * 2, s * 2, 90, 180);
                    g.DrawEllipse(pen, cx - s, cy - s, s * 2, s * 2);
                }
            }
            Hit hh = new Hit(); hh.R = r; hh.A = a; hh.Tip = tipText;
            hits.Add(hh);
        }

        void DrawIcon(Graphics g, Act a, Rectangle r, Color ink)
        {
            float cx = r.X + r.Width / 2f, cy = r.Y + r.Height / 2f, u = r.Width / 36f * 1.0f;
            using (Brush b = new SolidBrush(ink))
            using (Pen pen = new Pen(ink, Math.Max(1.5f, 2f * K)))
            {
                switch (a)
                {
                    case Act.Prev:
                    case Act.Next:
                        {
                            float d = a == Act.Next ? 1 : -1;
                            float s = 9 * u;
                            PointF[] tri = { new PointF(cx - d * s * 0.6f, cy - s), new PointF(cx - d * s * 0.6f, cy + s), new PointF(cx + d * s * 0.7f, cy) };
                            g.FillPolygon(b, tri);
                            g.FillRectangle(b, a == Act.Next ? cx + s * 0.75f : cx - s * 0.75f - 2.5f * u, cy - s, 2.5f * u, s * 2);
                            break;
                        }
                    case Act.Pause:
                        {
                            float s = 7.5f * u;
                            if (IsHeld())
                            {
                                PointF[] tri = { new PointF(cx - s * 0.7f, cy - s * 1.1f), new PointF(cx - s * 0.7f, cy + s * 1.1f), new PointF(cx + s * 1.1f, cy) };
                                g.FillPolygon(b, tri);
                            }
                            else
                            {
                                g.FillRectangle(b, cx - s * 0.85f, cy - s, s * 0.6f, s * 2);
                                g.FillRectangle(b, cx + s * 0.25f, cy - s, s * 0.6f, s * 2);
                            }
                            break;
                        }
                    case Act.Fav:
                        {
                            Dictionary<string, object> m = Mon(selected);
                            string[] ph = m != null ? Photos(m) : new string[0];
                            bool on = ph.Length > 0 && PhotoPrefs.IsFavorite(ph[0]);
                            float s = 8 * u;
                            using (GraphicsPath p = new GraphicsPath())
                            {
                                p.AddBezier(cx, cy + s, cx - s * 1.6f, cy - s * 0.1f, cx - s * 0.9f, cy - s * 1.3f, cx, cy - s * 0.45f);
                                p.AddBezier(cx, cy - s * 0.45f, cx + s * 0.9f, cy - s * 1.3f, cx + s * 1.6f, cy - s * 0.1f, cx, cy + s);
                                p.CloseFigure();
                                if (on) using (Brush hb = new SolidBrush(Color.FromArgb(232, 72, 108))) g.FillPath(hb, p);
                                else g.DrawPath(pen, p);
                            }
                            break;
                        }
                    case Act.Hide:
                        {
                            float s = 7.5f * u;
                            g.DrawEllipse(pen, cx - s, cy - s, s * 2, s * 2);
                            g.DrawLine(pen, cx - s * 0.7f, cy + s * 0.7f, cx + s * 0.7f, cy - s * 0.7f);
                            break;
                        }
                }
            }
        }

        // ---------------- 마우스 ----------------
        Hit HitAt(Point p)
        {
            for (int i = hits.Count - 1; i >= 0; i--) if (hits[i].R.Contains(p)) return hits[i];
            return null;
        }

        protected override void OnMouseMove(MouseEventArgs e)
        {
            base.OnMouseMove(e);
            Hit h = HitAt(e.Location);
            bool changed = (h == null) != (hover == null) || (h != null && hover != null && (h.R != hover.R || h.A != hover.A));
            hover = h;
            Cursor = h != null && h.A != Act.None ? Cursors.Hand : Cursors.Default;
            if (changed)
            {
                tip.SetToolTip(this, h != null ? h.Tip : "빈 곳을 드래그하면 옮겨져요 (◐ 메뉴에서 처음 위치로)");
                Invalidate();
            }
        }

        protected override void OnMouseLeave(EventArgs e)
        {
            base.OnMouseLeave(e);
            if (hover != null) { hover = null; Invalidate(); }
        }

        protected override void OnMouseDown(MouseEventArgs e)
        {
            base.OnMouseDown(e);
            if (e.Button != MouseButtons.Left) return;
            down = HitAt(e.Location);
            if (down == null) form.BeginDrag();   // 6.8.3: 빈 곳은 끌어서 옮기기
        }

        protected override void OnMouseUp(MouseEventArgs e)
        {
            base.OnMouseUp(e);
            if (e.Button != MouseButtons.Left) return;
            Hit h = HitAt(e.Location);
            Hit d = down;
            down = null;
            if (h == null || d == null || h.A != d.A || h.R != d.R || h.A == Act.None) return;
            if (h.A == Act.Chip) { Pick(h.Chip); return; }
            Do(h.A, h.R);
        }

        public void Do(Act a) { Do(a, Rectangle.Empty); }

        void Do(Act a, Rectangle where)
        {
            if (a == Act.Gear) { ShowMainMenu(where); return; }
            if (a == Act.Opacity) { ShowOpacityMenu(where); return; }
            if (a == Act.Pin) { form.SetPinned(!form.Pinned); Invalidate(); return; }
            if (a == Act.Log) { try { host.PlayerOpenLog(); } catch (Exception) { } return; }   // 6.9.0
            if (a == Act.AllStop) { host.PlayerToggleMotion(0); Refresh(true); return; }   // 6.9.1: 모든 모니터 (고른 모니터와 상관없이)
            Dictionary<string, object> m = selected > 0 ? Mon(selected) : null;
            if (selected > 0 && m == null) return;
            try
            {
                switch (a)
                {
                    case Act.Prev: if (!host.PlayerBusy) host.PlayerPrev(selected); break;
                    case Act.Next: if (!host.PlayerBusy) host.PlayerNext(selected); break;
                    case Act.Pause: host.PlayerTogglePause(selected); break;
                    case Act.Motion: host.PlayerToggleMotion(selected); break;
                    case Act.Fav:
                    case Act.Hide:
                    case Act.Open:
                        if (m != null) PhotoAction(a, m, where);
                        break;
                }
            }
            catch (Exception ex) { Log.Write("플레이어 오류: " + ex.Message); }
            Refresh(true);
        }

        // 사진이 한 장이면 바로, 여러 장이면 어느 사진인지 고르는 메뉴
        void PhotoAction(Act a, Dictionary<string, object> m, Rectangle where)
        {
            string[] ph = Photos(m);
            if (ph.Length == 0) return;
            int mon = Int(m, "index");
            if (ph.Length == 1) { Apply(a, ph[0], mon); return; }
            ContextMenuStrip menu = new ContextMenuStrip();
            foreach (string it0 in ph)
            {
                string it = it0;
                bool fav = PhotoPrefs.IsFavorite(it);
                string label = (a == Act.Fav ? (fav ? "★ " : "☆ ") : a == Act.Open ? "파일 위치 열기: " : "다시 안 보기: ") + NameOf(it).Replace("&", "&&");   // & 는 두 번 써야 보임 (6.9.9)
                ToolStripItem mi = menu.Items.Add(label, null, delegate { Apply(a, it, mon); });
                if (a == Act.Open) mi.Enabled = File.Exists(FileOfItem(it));
            }
            if (a == Act.Fav)
            {
                menu.Items.Add(new ToolStripSeparator());
                menu.Items.Add("모두 즐겨찾기", null, delegate { foreach (string it in ph) host.PlayerFavorite(it, true); Refresh(true); });
            }
            form.MenuOpen = true;
            menu.Closed += delegate
            {
                form.MenuOpen = false;
                try { form.Activate(); } catch (Exception) { }
                try { BeginInvoke((MethodInvoker)delegate { menu.Dispose(); }); } catch (Exception) { }   // 누른 항목을 처리한 뒤에 (6.9.9)
            };
            Point at = where.IsEmpty ? new Point(Width / 2, Height / 2) : new Point(where.Left, where.Bottom);
            menu.Show(this, at);
        }

        // ⚙: 알림 영역 아이콘의 오른쪽 버튼 메뉴를 그대로 (닫을 때 플레이어를 다시 앞으로 가져오지 않음 — 설정 창 등이 열릴 수 있어서)
        void ShowMainMenu(Rectangle where)
        {
            ContextMenuStrip menu = null;
            try { menu = host.PlayerMenu(); } catch (Exception) { }
            if (menu == null) return;
            form.MenuOpen = true;
            ToolStripDropDownClosedEventHandler closed = null;
            closed = delegate { menu.Closed -= closed; form.MenuOpen = false; };
            menu.Closed += closed;
            menu.Show(this, new Point(where.Right, where.Bottom), ToolStripDropDownDirection.BelowLeft);
        }

        // ◐: 투명도
        void ShowOpacityMenu(Rectangle where)
        {
            ContextMenuStrip menu = new ContextMenuStrip();
            int now = form.OpacityPercent;
            int[] levels = { 100, 85, 60, 35 };
            string[] names = { "안 비침", "조금 비침 (85%)", "반쯤 비침 (60%)", "많이 비침 (35%)" };
            for (int i = 0; i < levels.Length; i++)
            {
                int pct = levels[i];
                ToolStripMenuItem it = new ToolStripMenuItem(names[i], null, delegate { form.SetOpacity(pct, form.SolidOnHover); Invalidate(); });
                it.Checked = now == pct;
                menu.Items.Add(it);
            }
            menu.Items.Add(new ToolStripSeparator());
            ToolStripMenuItem hv = new ToolStripMenuItem("마우스를 올리면 진하게", null, delegate { form.SetOpacity(form.OpacityPercent, !form.SolidOnHover); });
            hv.Checked = form.SolidOnHover;
            menu.Items.Add(hv);
            menu.Items.Add(new ToolStripSeparator());
            ToolStripMenuItem home = new ToolStripMenuItem("처음 위치로 (오른쪽 아래)", null, delegate { form.ResetPlace(); });
            home.Enabled = form.Moved;
            menu.Items.Add(home);
            form.MenuOpen = true;
            menu.Closed += delegate
            {
                form.MenuOpen = false;
                try { BeginInvoke((MethodInvoker)delegate { menu.Dispose(); }); } catch (Exception) { }
            };
            menu.Show(this, new Point(where.Left, where.Bottom));
        }

        void Apply(Act a, string item, int mon)
        {
            if (a == Act.Open) { ShowFile(item); return; }   // 6.9.0 (예전 알림 메뉴 '지금 사진 → 파일 위치 열기')
            if (a == Act.Fav) host.PlayerFavorite(item, !PhotoPrefs.IsFavorite(item));
            else host.PlayerHide(item, mon);
            Refresh(true);
        }

        // "폴더\영상.mov?2" (영상 구간) → 파일
        static string FileOfItem(string item)
        {
            int q = item.LastIndexOf('?');
            return q > 0 && File.Exists(item.Substring(0, q)) ? item.Substring(0, q) : item;
        }

        static void ShowFile(string item)
        {
            string f = FileOfItem(item);
            try { if (File.Exists(f)) System.Diagnostics.Process.Start("explorer.exe", "/select,\"" + f + "\""); }
            catch (Exception ex) { Log.Write("파일 위치를 열지 못했어요: " + ex.Message); }
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing) tip.Dispose();
            base.Dispose(disposing);
        }
    }

    // 6.8.3: 설정 창 등 대화 상자를 띄울 때 플레이어가 그 창의 주인이 되지 않게 (주인이 되면 그 창이 늘 플레이어 위에 옴)
    public sealed class NoOwnerWindow : IWin32Window
    {
        public static readonly NoOwnerWindow Instance = new NoOwnerWindow();
        public IntPtr Handle { get { return IntPtr.Zero; } }
    }
}
