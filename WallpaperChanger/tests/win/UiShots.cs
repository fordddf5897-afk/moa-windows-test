// 새 창 모습 찍기 (윈도우 글꼴로 글자가 잘리거나 겹치지 않는지 사람 눈으로 보려고).
// 빌드: csc /r:WallpaperChanger2.exe /r:System.Drawing.dll /r:System.Windows.Forms.dll UiShots.cs  (리눅스: mcs -r:App.dll …)
// 실행: UiShots.exe <찍은 그림 폴더>   — 플레이어(밝게·어둡게, 전체·모니터 하나·멈춤·투명도), 프로필 예약 창, 설정 '일반' 탭
// 6.8.1: 플레이어 키보드(앞으로 가져올 수 있을 때)·모달 창이 열려도 플레이어를 누를 수 있는지도 봄 (실패 수 = 끝 코드)
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Reflection;
using System.Text;
using System.Windows.Forms;
using WallpaperChanger;

class FakeHost : IPlayerHost
{
    public List<Dictionary<string, object>> Mons = new List<Dictionary<string, object>>();
    public bool Paused, Dnd, Busy;
    public List<Dictionary<string, object>> PlayerMonitors() { return Mons; }
    public bool PlayerBusy { get { return Busy; } }
    public bool PlayerPaused { get { return Paused; } }
    public bool PlayerDnd { get { return Dnd; } }
    public string HeldBy = "";
    public string PlayerHeldBy { get { return HeldBy; } }   // 6.10.0
    public DateTime? PlayerNextChange { get { return Paused ? (DateTime?)null : DateTime.Now.AddSeconds(23); } }
    public int PlayerInterval { get { return 30; } }
    public string PlayerProfile { get { return "밤"; } }
    public int Prev, Next, Toggle;
    public void PlayerPrev(int m) { Prev++; } public void PlayerNext(int m) { Next++; }
    public List<int> Motion = new List<int>();
    public void PlayerTogglePause(int m) { Toggle++; } public void PlayerToggleMotion(int m) { Motion.Add(m); }
    public void PlayerFavorite(string item, bool on) { } public void PlayerHide(string item, int m) { }
    // 6.9.0: 모니터마다 다음 시각 (2번은 1분 간격) · 기록 파일
    public DateTime? PlayerNextFor(string id, out int interval)
    {
        interval = id == "MON-2" ? 60 : 30;
        return Paused ? (DateTime?)null : DateTime.Now.AddSeconds(id == "MON-2" ? 47 : 23);
    }
    public int LogOpened;
    public void PlayerOpenLog() { LogOpened++; }
    public ContextMenuStrip Menu;
    public ContextMenuStrip PlayerMenu()
    {
        if (Menu == null)
        {
            Menu = new ContextMenuStrip();
            foreach (string t in new string[] { "시간 정해 멈춤", "프로필", "설정 열기...", "기록 보기", "종료" }) Menu.Items.Add(t);
        }
        return Menu;
    }
}

static class UiShots
{
    static string outDir;
    static int fails;
    [System.Runtime.InteropServices.DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [System.Runtime.InteropServices.DllImport("user32.dll")] static extern bool IsWindowEnabled(IntPtr h);

    [System.Runtime.InteropServices.DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr h, int msg, IntPtr w, IntPtr l);

    static void Check(string name, bool ok)
    {
        Console.WriteLine((ok ? "통과: " : "실패: ") + name);
        if (!ok) fails++;
    }

    // 6.8.1: 키보드 · 모달 창이 열린 동안 (윈도우에서만)
    static void Behaviour(FakeHost host)
    {
        if (Type.GetType("Mono.Runtime") != null) return;
        PlayerForm f = new PlayerForm(host);
        f.ShowNear(new Point(Screen.PrimaryScreen.WorkingArea.Right - 5, Screen.PrimaryScreen.WorkingArea.Bottom - 5));
        Pump(500);
        if (GetForegroundWindow() == f.Handle)
        {
            int n0 = host.Next, p0 = host.Prev, t0 = host.Toggle;
            SendKeys.SendWait("{RIGHT}"); Pump(200);
            SendKeys.SendWait("{LEFT}"); Pump(200);
            SendKeys.SendWait(" "); Pump(200);
            Check("플레이어 키보드: → ⏭, ← ⏮, Space ⏯", host.Next == n0 + 1 && host.Prev == p0 + 1 && host.Toggle == t0 + 1);
            SendKeys.SendWait("{ESC}"); Pump(200);
            Check("플레이어 키보드: Esc 로 닫힘", !f.Visible);
            f.ShowNear(new Point(Screen.PrimaryScreen.WorkingArea.Right - 5, Screen.PrimaryScreen.WorkingArea.Bottom - 5));
            Pump(300);
        }
        else Console.WriteLine("건너뜀: 시험기에서 플레이어를 앞으로 가져오지 못해 키보드 시험은 못 함");
        // 설정 창처럼 모달 창을 띄움 → 플레이어가 꺼졌다가 다시 켜져야 함, 숨지도 않아야 함
        bool enabledDuring = false, visibleDuring = false;
        using (Form dlg = new Form())
        {
            dlg.Text = "모달 시험"; dlg.StartPosition = FormStartPosition.Manual; dlg.Location = new Point(40, 40); dlg.Size = new Size(300, 200);
            Timer tm = new Timer(); tm.Interval = 1200;
            tm.Tick += delegate { tm.Stop(); enabledDuring = IsWindowEnabled(f.Handle); visibleDuring = f.Visible; dlg.Close(); };
            dlg.Shown += delegate { tm.Start(); };
            dlg.ShowDialog();
            tm.Dispose();
        }
        Check("모달 창이 열려도 플레이어를 누를 수 있음 (다시 켜짐)", enabledDuring);
        Check("이 프로그램 창으로 옮겨 가도 플레이어가 안 숨음", visibleDuring);
        f.HideNow();

        // 6.8.2: 숨은 아이콘 창(가리면 안 되는 곳)을 피해서 띄움
        Rectangle wa = Screen.PrimaryScreen.WorkingArea;
        Rectangle avoid = new Rectangle(wa.Right - 260, wa.Bottom - 120, 200, 110);
        f.ShowNear(new Point(avoid.X + 50, avoid.Y + 50), false, avoid);
        Pump(200);
        Check("숨은 아이콘 창 자리를 가리지 않음 (" + f.Bounds + " / " + avoid + ")", f.Visible && !f.Bounds.IntersectsWith(avoid));
        f.HideNow();

        // 6.8.2: 다른 프로그램이 앞으로 오면 숨음 / 고정이면 그대로
        foreach (bool pin in new bool[] { false, true })
        {
            f.SetPinned(pin);
            f.ShowNear(new Point(wa.Right - 5, wa.Bottom - 5), true, Rectangle.Empty);
            Pump(400);
            System.Diagnostics.Process np = null;
            try { np = System.Diagnostics.Process.Start("notepad.exe"); } catch (Exception) { }
            bool other = false;
            for (int i = 0; i < 30 && !other; i++)
            {
                Pump(100);
                IntPtr fg = GetForegroundWindow();
                uint pid; GetWindowThreadProcessId(fg, out pid);
                other = fg != IntPtr.Zero && pid != (uint)System.Diagnostics.Process.GetCurrentProcess().Id;
            }
            Pump(1200);
            if (!other) Console.WriteLine("건너뜀: 메모장이 앞으로 오지 않아 '다른 프로그램' 시험은 못 함");
            else if (pin) Check("고정이면 다른 프로그램이 앞으로 와도 안 숨음", f.Visible);
            else Check("고정이 아니면 다른 프로그램이 앞으로 오면 숨음", !f.Visible);
            try { if (np != null && !np.HasExited) np.Kill(); } catch (Exception) { }
            foreach (System.Diagnostics.Process q in System.Diagnostics.Process.GetProcessesByName("notepad"))
                try { if (q.StartTime > startedAt) q.Kill(); } catch (Exception) { }
            f.HideNow();
        }
        f.SetPinned(false);

        // 6.8.3: 끌어서 옮기기 → 자리 기억 → 다시 띄우면 그 자리 → 처음 자리로
        f.ShowNear(new Point(wa.Right - 5, wa.Bottom - 5), true, Rectangle.Empty);
        Pump(300);
        Point home = f.Location;
        SendMessage(f.Handle, 0x0231, IntPtr.Zero, IntPtr.Zero);
        f.Location = new Point(wa.Left + 100, wa.Top + 80);
        SendMessage(f.Handle, 0x0232, IntPtr.Zero, IntPtr.Zero);
        f.HideNow();
        f.ShowNear(new Point(wa.Right - 5, wa.Bottom - 5), true, Rectangle.Empty);
        Pump(200);
        Check("끌어서 옮긴 자리를 기억해 다음에도 거기 (" + f.Location + ")", f.Location == new Point(wa.Left + 100, wa.Top + 80) && Engine.GetText("PlayerPos") == (wa.Left + 100) + "," + (wa.Top + 80));
        f.ResetPlace();
        Check("자리 처음으로", f.Location == home && Engine.GetText("PlayerPos") == "");

        // 6.8.3: 플레이어를 앞으로 가져온 채 설정 창처럼 모달 창을 띄워도(주인 없이) 플레이어가 그 창 위에
        f.ShowNear(new Point(wa.Right - 5, wa.Bottom - 5), true, Rectangle.Empty);
        Pump(300);
        bool playerOnTop = false, afterActivate = false;
        Point probe = new Point(f.Left + f.Width / 2, f.Top + f.Height / 2);
        using (Form dlg = new Form())
        {
            dlg.Text = "모달 시험 2"; dlg.StartPosition = FormStartPosition.Manual;
            dlg.Bounds = new Rectangle(f.Left - 100, f.Top - 100, f.Width + 200, f.Height + 200);   // 플레이어를 다 덮는 자리
            Timer tm = new Timer(); tm.Interval = 700;
            int step = 0;
            tm.Tick += delegate
            {
                if (step == 0) { playerOnTop = RootAt(probe) == f.Handle; dlg.Activate(); step = 1; return; }
                tm.Stop(); afterActivate = RootAt(probe) == f.Handle; dlg.Close();
            };
            dlg.Shown += delegate { tm.Start(); };
            dlg.ShowDialog(NoOwnerWindow.Instance);
            tm.Dispose();
        }
        Check("플레이어가 앞에 있을 때 연 모달 창보다 플레이어가 위", playerOnTop);
        Check("모달 창을 다시 앞으로 가져와도 플레이어가 위", afterActivate);
        f.HideNow();
        f.Dispose();

        // 6.8.2: 모니터 연결 상태 읽기 (기록용)
        // 6.8.2: 설정 창 미리보기 한 장면 그리는 시간 (숫자만)
        try
        {
            List<Bitmap> tiles = new List<Bitmap>();
            for (int i = 0; i < 3; i++) { Bitmap b = new Bitmap(720, 1280, System.Drawing.Imaging.PixelFormat.Format32bppRgb); using (Graphics g = Graphics.FromImage(b)) g.Clear(Color.FromArgb(40 * i, 90, 160)); tiles.Add(b); }
            System.Diagnostics.Stopwatch sw = System.Diagnostics.Stopwatch.StartNew();
            for (int i = 0; i < 10; i++) Renderer.RenderCollageBitmap(tiles, 338, 190, 2, 0.5, 0.5, "Blur").Dispose();
            double collage = sw.Elapsed.TotalMilliseconds / 10;
            sw.Restart();
            using (Bitmap one = new Bitmap(1080, 1920, System.Drawing.Imaging.PixelFormat.Format32bppRgb))
                for (int i = 0; i < 10; i++) Renderer.RenderBitmap(one, 338, 190, "Fit", 0.5, 0.5, "Blur").Dispose();
            double fit = sw.Elapsed.TotalMilliseconds / 10;
            Console.WriteLine("미리보기 한 장면: 영상 3칸 합치기 " + collage.ToString("0.0") + "ms · 세로 영상 맞추기+흐린 배경 " + fit.ToString("0.0") + "ms");
            foreach (Bitmap b in tiles) b.Dispose();
        }
        catch (Exception ex) { Console.WriteLine("미리보기 시간을 못 잼: " + ex.Message); }
    }
    static readonly DateTime startedAt = DateTime.Now;
    [System.Runtime.InteropServices.StructLayout(System.Runtime.InteropServices.LayoutKind.Sequential)] struct POINT { public int X, Y; }
    [System.Runtime.InteropServices.DllImport("user32.dll")] static extern IntPtr WindowFromPoint(POINT p);
    [System.Runtime.InteropServices.DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr h, uint flags);
    static IntPtr RootAt(Point p) { POINT q; q.X = p.X; q.Y = p.Y; IntPtr h = WindowFromPoint(q); IntPtr r = GetAncestor(h, 2); return r == IntPtr.Zero ? h : r; }
    [System.Runtime.InteropServices.DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);

    static string MakeImage(string name, int w, int h, Color a, Color b)
    {
        string p = Path.Combine(outDir, "src-" + name + ".jpg");
        using (Bitmap bmp = new Bitmap(w, h, System.Drawing.Imaging.PixelFormat.Format24bppRgb))
        using (Graphics g = Graphics.FromImage(bmp))
        using (System.Drawing.Drawing2D.LinearGradientBrush br = new System.Drawing.Drawing2D.LinearGradientBrush(new Rectangle(0, 0, w, h), a, b, 35f))
        {
            g.FillRectangle(br, 0, 0, w, h);
            using (Brush c = new SolidBrush(Color.FromArgb(160, 255, 255, 255))) g.FillEllipse(c, w / 3, h / 4, w / 3, h / 2);
            bmp.Save(p, ImageFormat.Jpeg);
        }
        return p;
    }

    static Dictionary<string, object> Mon(int index, int x, int y, int w, int h, string image, string[] photos, string held)
    {
        Dictionary<string, object> d = new Dictionary<string, object>();
        d["index"] = index; d["id"] = "MON-" + index; d["x"] = x; d["y"] = y; d["width"] = w; d["height"] = h;
        d["image"] = image; d["photos"] = photos; d["animated"] = true; d["held"] = held; d["heldUntil"] = null;
        d["intervalSeconds"] = index == 2 ? 60 : 30;   // 6.9.0: 2번만 1분
        d["nextChange"] = null;
        return d;
    }

    static void Pump(int ms)
    {
        DateTime end = DateTime.Now.AddMilliseconds(ms);
        while (DateTime.Now < end) { Application.DoEvents(); System.Threading.Thread.Sleep(15); }
    }

    static void Shot(Form f, string name)
    {
        Pump(900);   // 작은 그림을 뒤에서 읽는 시간
        using (Bitmap b = new Bitmap(f.Width, f.Height, System.Drawing.Imaging.PixelFormat.Format24bppRgb))
        {
            // mono 는 DrawToBitmap 이 안쪽 부품을 안 그려서 화면을 찍음. 윈도우는 DrawToBitmap (가려져도 됨)
            if (Type.GetType("Mono.Runtime") != null)
            {
                f.Activate(); Pump(300);
                using (Graphics g = Graphics.FromImage(b)) g.CopyFromScreen(f.Location, Point.Empty, f.Size);
            }
            else f.DrawToBitmap(b, new Rectangle(0, 0, f.Width, f.Height));
            b.Save(Path.Combine(outDir, name + ".png"), ImageFormat.Png);
        }
        Console.WriteLine("찍음: " + name + ".png (" + f.Width + "x" + f.Height + ")");
    }

    static void Player(FakeHost host, int select, string name)
    {
        PlayerForm f = new PlayerForm(host);
        f.ShowNear(new Point(Screen.PrimaryScreen.WorkingArea.Right - 5, Screen.PrimaryScreen.WorkingArea.Bottom - 5));
        Control view = (Control)typeof(PlayerForm).GetField("view", BindingFlags.Instance | BindingFlags.NonPublic).GetValue(f);
        view.GetType().GetMethod("Pick").Invoke(view, new object[] { select });
        Pump(900);   // 작은 그림을 뒤에서 읽는 시간
        using (Bitmap b = new Bitmap(view.Width, view.Height, System.Drawing.Imaging.PixelFormat.Format24bppRgb))
        {
            if (Type.GetType("Mono.Runtime") == null)
            {
                // 윈도우: 실제 화면에 뜬 그대로 찍음 (그림에 대고 그리면 GDI 글자가 깨져 보여서)
                view.Refresh(); Pump(200);
                using (Graphics g = Graphics.FromImage(b)) g.CopyFromScreen(view.PointToScreen(Point.Empty), Point.Empty, view.Size);
            }
            else
            {
                // mono: 직접 그리는 판은 OnPaint 를 그림에 대고 부름 (DrawToBitmap 이 안 그리는 곳이 있어서)
                using (Graphics g = Graphics.FromImage(b))
                using (PaintEventArgs pe = new PaintEventArgs(g, new Rectangle(0, 0, view.Width, view.Height)))
                    typeof(Control).GetMethod("OnPaint", BindingFlags.Instance | BindingFlags.NonPublic).Invoke(view, new object[] { pe });
            }
            b.Save(Path.Combine(outDir, name + ".png"), ImageFormat.Png);
        }
        Console.WriteLine("찍음: " + name + ".png (" + view.Width + "x" + view.Height + ")");
        f.HideNow();
        f.Dispose();
    }

    [STAThread]
    static int Main(string[] args)
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        outDir = Path.GetFullPath(args.Length > 0 ? args[0] : "shots");
        Directory.CreateDirectory(outDir);
        AppInfo.Dir = Path.Combine(outDir, "data");
        Directory.CreateDirectory(AppInfo.Dir);
        Application.EnableVisualStyles();
        Theme.Init();
        Theme.SetMode(Theme.LightMode);

        string i1 = MakeImage("m1", 3840, 2160, Color.FromArgb(40, 80, 160), Color.FromArgb(220, 120, 80));
        string i2 = MakeImage("m2", 2560, 1440, Color.FromArgb(30, 140, 110), Color.FromArgb(240, 220, 120));
        string i3 = MakeImage("m3", 1440, 2560, Color.FromArgb(120, 50, 140), Color.FromArgb(250, 160, 190));
        FakeHost host = new FakeHost();
        host.Mons.Add(Mon(1, -3840, -300, 3840, 2160, i1, new string[] { @"C:\Users\user\Pictures\영상\0a1b2c3d_sample_1700000000001.MOV?1", @"C:\Users\user\Pictures\영상\1b2c3d4e_sample.MOV?2", @"C:\Users\user\Pictures\영상\2c3d4e5f_sample.MOV?2" }, null));
        host.Mons.Add(Mon(2, 0, 0, 2560, 1440, i2, new string[] { @"C:\Users\user\Pictures\움직이는 것\예시2 구간1 480px 6.2초.gif" }, null));
        host.Mons.Add(Mon(3, 2560, -500, 1440, 2560, i3, new string[] { @"C:\Users\user\Pictures\영상\3d4e5f6a_sample_1700000000002.MOV?1" }, "dnd"));
        ShowHistory.Push("MON-2", "a", ""); ShowHistory.Push("MON-2", "b", ""); ShowHistory.Push("MON-2", "c", "");

        Player(host, 0, "player-light-all");
        Player(host, 1, "player-light-mon1");
        Player(host, 2, "player-light-mon2");
        host.Paused = true;
        Player(host, 3, "player-light-mon3-paused");
        // 6.10.0: 모아가 멈춘 때 (모든 모니터 · 3번만)
        host.Dnd = true; host.HeldBy = "모아";
        Player(host, 0, "player-light-moa-all");
        host.Paused = host.Dnd = false; host.HeldBy = "";
        host.Mons[2]["heldBy"] = "moa";
        Player(host, 3, "player-light-moa-mon3");
        host.Mons[2]["heldBy"] = "user";
        Theme.SetMode(Theme.DarkMode);
        Player(host, 0, "player-dark-all");
        Player(host, 2, "player-dark-mon2");
        using (PauseTimeForm pf = new PauseTimeForm("2번 모니터만 · 사진 바꾸기만 멈춤", 90)) { pf.Show(); Shot(pf, "pause-time-dark"); }   // 6.9.5
        Theme.SetMode(Theme.LightMode);
        using (PauseTimeForm pf = new PauseTimeForm("2번 모니터만 · 사진 바꾸기만 멈춤", 24 * 60)) { pf.Show(); Shot(pf, "pause-time-light"); }
        Engine.SetText("PlayerOpacity", "60");
        Player(host, 2, "player-light-opacity60");
        Engine.SetText("PlayerOpacity", "100");
        Engine.SetText("PlayerPinned", "1");
        Player(host, 2, "player-light-pinned");
        Engine.SetText("PlayerPinned", "0");
        Behaviour(host);
        // 6.9.0: 📄 기록 파일 버튼
        {
            PlayerForm pf = new PlayerForm(host);
            Control pv = (Control)typeof(PlayerForm).GetField("view", BindingFlags.Instance | BindingFlags.NonPublic).GetValue(pf);
            pv.GetType().GetMethod("Do", new Type[] { typeof(PlayerView.Act) }).Invoke(pv, new object[] { PlayerView.Act.Log });
            Check("플레이어 📄 버튼으로 기록 파일 열기", host.LogOpened == 1);
            // 6.9.1: ♥ 옆 '모두 멈춤' = 모든 모니터 방해 금지 (고른 모니터와 상관없이 0)
            pv.GetType().GetMethod("Do", new Type[] { typeof(PlayerView.Act) }).Invoke(pv, new object[] { PlayerView.Act.AllStop });
            Check("플레이어 '모두 멈춤' → 모든 모니터 멈춤 (모니터 0)", host.Motion.Count == 1 && host.Motion[0] == 0);
            pf.Dispose();
        }

        // 프로필 예약 창
        Directory.CreateDirectory(Profiles.Folder);
        int iv = 0; foreach (string p in new string[] { "작업용", "밤", "주말", "게임" }) File.WriteAllText(Profiles.PathOf(p), "IntervalSeconds=" + (new int[] { 600, 1800, 3600, 30 })[iv++] + "\r\n");
        Engine.SetText("Profile", "밤");
        File.WriteAllText(ProfileSchedule.FilePath, "예약: 켜기\n평일 08:30 작업용\n매일 23:00 밤\n주말 10:00 주말\n# (꺼 둠) 월수금 19:00 게임\n", new UTF8Encoding(true));
        // 6.9.1: 예약 창은 없어지고 설정 창 '프로필' 탭 안에서 고침 (아래 settings-profile-tab)

        // 설정 창 (6.9.0: 탭 넷 — 화면 설정 · 꾸미기 · 일반 · 프로필, 6.9.1: 버튼 정리)
        try
        {
            Engine.SetText("SettingsPage", "화면 설정");
            AppConfig cfg = new AppConfig();
            cfg.SameForAll = false;
            cfg.IntervalSeconds = 30;
            int[][] sizes = { new int[] { 3840, 2160, -3840 }, new int[] { 2560, 1440, 0 }, new int[] { 1440, 2560, 2560 } };
            for (int i = 0; i < 3; i++)
            {
                MonitorSetting ms = MonitorSetting.CreateDefault();
                ms.Name = (i + 1) + "번 (" + sizes[i][0] + "x" + sizes[i][1] + ")"; ms.Index = i + 1; ms.Id = "MON-" + (i + 1);
                ms.Width = sizes[i][0]; ms.Height = sizes[i][1]; ms.X = sizes[i][2];
                ms.Folder = outDir;
                cfg.Monitors.Add(ms);
            }
            cfg.Monitors[1].OwnInterval = 60;   // 2번만 1분
            AppConfig saved = null;
            using (SettingsForm f = new SettingsForm(cfg))
            {
                f.StartPosition = FormStartPosition.Manual; f.Location = new Point(20, 20);
                f.SaveHandler = delegate (AppConfig c) { saved = c; };
                f.Show();
                TabControl tabs = (TabControl)Find(f, "tabs");
                List<string> names = new List<string>();
                foreach (TabPage p in tabs.TabPages) names.Add(p.Text);
                Check("탭 넷: " + string.Join(" · ", names.ToArray()), string.Join("|", names.ToArray()) == "화면 설정|꾸미기|일반|프로필");
                Check("'화면 설정' 탭에 간격(공통·따로·정각)·사진·움직이는 GIF·영상", Within(tabs.TabPages[0], "interval", "unitCombo", "ownCheck", "ownNum", "alignCheck", "folderBox", "gifCheck", "clipBtn", "moreBtn"));
                Check("'꾸미기' 탭에 꾸미기·전환 효과·여러 모니터·그림 폴더", Within(tabs.TabPages[1], "overlayBtn", "effectCombo", "listBtn", "tileFxCombo", "flowCombo", "picDirBtn"));
                Check("'일반' 탭에 자동 실행·이어서 보기·1분·안 보기 비우기·명령 안내", Within(tabs.TabPages[2], "autoStart", "holdCheck", "resumeCheck", "clearHiddenBtn", "ctlHelpBtn"));
                Check("'프로필' 탭에 예약 바로 고치기", Within(tabs.TabPages[3], "profList", "planEditor", "planOn", "planList", "planDay0", "planTime", "planProfile", "planAdd", "planEdit", "planDel"));
                Check("창 아래 '기록 보기'·'설정 폴더' (간격 줄은 없음)", Find(f, "logBtn") != null && Find(f, "dirBtn") != null && Find(f, "interval").Parent != f);
                Check("간격 칸이 한 군데: 공통 칸과 이 모니터 칸이 같은 자리", Find(f, "interval").Location == Find(f, "ownNum").Location && Find(f, "interval").Parent == Find(f, "ownNum").Parent);
                // 모니터 고르기: 1번은 따로 아님, 2번은 따로 1분
                f.SelectMonitor(1);
                CheckBox own = (CheckBox)Find(f, "ownCheck");
                NumericUpDown ownNum = (NumericUpDown)Find(f, "ownNum");
                Control common = Find(f, "interval");
                Check("2번 모니터: '이 모니터만 따로' 1분 (이 모니터 칸이 보임)", own.Checked && own.Enabled && ownNum.Value == 1 && ownNum.Visible && !common.Visible);
                Button more = (Button)Find(f, "moreBtn");
                if (!Find(f, "focusCenter").Visible) more.PerformClick();
                Pump(200);
                Shot(f, "settings-screen-tab");
                Check("'화면 설정' 탭이 스크롤 없이 다 보임 (자세히 펼침)", FitsIn(tabs.TabPages[0]));
                f.SelectMonitor(2);
                Check("3번 모니터: 따로 아님 (공통 칸 30초가 보임)", !own.Checked && own.Enabled && !ownNum.Visible && common.Visible && ((NumericUpDown)common).Value == 30);
                own.Checked = true; ((ComboBox)Find(f, "ownUnit")).SelectedIndex = 1; ownNum.Value = 2;
                tabs.SelectedIndex = 1;
                Shot(f, "settings-deco-tab");
                Check("'꾸미기' 탭이 스크롤 없이 다 보임", FitsIn(tabs.TabPages[1]));
                tabs.SelectedIndex = 2;
                Shot(f, "settings-app-tab");
                Check("'일반' 탭이 스크롤 없이 다 보임", FitsIn(tabs.TabPages[2]));
                ((Button)f.AcceptButton).PerformClick();
                Check("저장: 2번 1분 · 3번 2분 · 1번 따로 아님", saved != null && saved.Monitors[1].OwnInterval == 60 && saved.Monitors[2].OwnInterval == 120 && saved.Monitors[0].OwnInterval == 0);
                CheckBox same = (CheckBox)Find(f, "sameForAll");
                same.Checked = true;
                tabs.SelectedIndex = 0;
                Check("'모든 모니터에 같은 설정'이면 따로 간격을 못 고름", !own.Enabled);
                same.Checked = false;
                ((Button)f.AcceptButton).PerformClick();   // 저장해 둠 (닫을 때 '저장할까요?' 가 안 뜨게)
                f.ShowProfileTab();
                Pump(300);
                Shot(f, "settings-profile-tab");
                Check("'프로필' 탭이 스크롤 없이 다 보임", FitsIn(tabs.TabPages[3]));
                // 6.9.1: 예약을 탭에서 바로 더하면 바로 저장
                for (int d = 0; d < 7; d++) ((CheckBox)Find(f, "planDay" + d)).Checked = d == 5 || d == 6;
                ((DateTimePicker)Find(f, "planTime")).Value = DateTime.Today.AddHours(9).AddMinutes(15);
                ComboBox pp = (ComboBox)Find(f, "planProfile");
                pp.SelectedIndex = pp.FindStringExact("게임");
                ((Button)Find(f, "planAdd")).PerformClick();
                bool onNow;
                List<ProfileSchedule.Rule> rules = ProfileSchedule.Load(out onNow);
                Check("예약 더하기 → 바로 저장 (주말 09:15 게임, 모두 " + rules.Count + "개)", onNow && rules.Count == 5 && rules.Exists(r => r.Minute == 9 * 60 + 15 && r.Profile == "게임" && r.Days == ProfileSchedule.Weekend));
                ((CheckBox)Find(f, "planOn")).Checked = false;
                ProfileSchedule.Load(out onNow);
                Check("예약 끄기 → 바로 저장", !onNow);
                ((CheckBox)Find(f, "planOn")).Checked = true;
                // 6.8.2: 창 끌기 흉내 (WM_ENTERSIZEMOVE → 옮기기 → WM_EXITSIZEMOVE) → 기록 한 줄
                if (Type.GetType("Mono.Runtime") == null)
                {
                    SendMessage(f.Handle, 0x0231, IntPtr.Zero, IntPtr.Zero);
                    for (int i = 0; i < 30; i++) { f.Location = new Point(20 + i * 4, 20); Pump(25); }
                    SendMessage(f.Handle, 0x0232, IntPtr.Zero, IntPtr.Zero);
                    string log = File.Exists(AppInfo.LogPath) ? File.ReadAllText(AppInfo.LogPath) : "";
                    int at = log.LastIndexOf("창 끌기 (");
                    Console.WriteLine(at >= 0 ? log.Substring(at, Math.Min(140, log.Length - at)).Split('\n')[0].Trim() : "(끌기 기록 없음)");
                    Check("설정 창을 끈 뒤 기록 한 줄", at >= 0);
                    // 6.8.3: 끄는 동안 다른 창 미리보기도 쉬게 하는 표시
                    SendMessage(f.Handle, 0x0231, IntPtr.Zero, IntPtr.Zero);
                    bool during = WindowDrag.Active;
                    SendMessage(f.Handle, 0x0232, IntPtr.Zero, IntPtr.Zero);
                    Check("창을 끄는 동안 '끄는 중' 표시 (다른 창 미리보기도 쉼)", during && !WindowDrag.Active);
                }
                f.Close();
            }
        }
        catch (Exception ex) { Console.WriteLine("설정 창을 못 찍음: " + ex); fails++; }
        try { Others(); } catch (Exception ex) { Console.WriteLine("다른 창을 못 찍음: " + ex); fails++; }
        return fails;
    }

    // 6.9.8: 글귀 고치기·영상 구간 편집·효과 목록·여러 영상 나누기·만들기·꾸미기 창 — 글자가 칸을 넘치는지와 모습
    class ShotTools : IVideoTools
    {
        public bool Probe(string p, out int w, out int h, out double s, out string e) { w = 1080; h = 1920; s = 95; e = null; return true; }
        public Bitmap Frame(string p, double sec, int mw, int mh, out string e) { e = null; Bitmap b = new Bitmap(216, 384); using (Graphics g = Graphics.FromImage(b)) g.Clear(Color.SteelBlue); return b; }
        public IVideoFeed OpenFeed(string p, double a, double b, double c) { return null; }
    }

    static void One(Form f, string name, Action<Form> set)
    {
        using (f)
        {
            f.StartPosition = FormStartPosition.Manual; f.Location = new Point(10, 10);
            f.Show(); Pump(600);
            if (set != null) set(f);
            Console.WriteLine("  [" + name + "] " + f.Text);
            Overflow(f);
            Shot(f, name);
        }
    }

    static object Field(object o, string n)
    {
        for (Type t = o.GetType(); t != null; t = t.BaseType) { FieldInfo i = t.GetField(n, BindingFlags.Instance | BindingFlags.NonPublic | BindingFlags.Public); if (i != null) return i.GetValue(o); }
        throw new Exception("없음: " + n);
    }

    static void Others()
    {
        string quotes = Path.Combine(outDir, "글귀 예시.txt"), vids = Path.Combine(outDir, "영상 예시");
        File.WriteAllText(quotes, "오늘도 수고했어요\r\n천천히 가도 괜찮아요\r\n작은 일에도 웃기\r\n쉬어 가기\r\n", new UTF8Encoding(true));
        Directory.CreateDirectory(vids);
        for (int i = 0; i < 3; i++) File.WriteAllText(Path.Combine(vids, "영상" + (i + 1) + ".mp4"), "x");
        List<VideoClip> clips = new List<VideoClip>();
        for (int i = 0; i < 4; i++) { VideoClip c = new VideoClip(); c.Start = i * 20; c.End = i * 20 + 15; c.Speed = 1; clips.Add(c); }
        VideoClips.Set(Path.Combine(vids, "영상1.mp4"), clips);
        IVideoTools before = Media.Video;
        Media.Video = new ShotTools();
        try
        {
            One(new QuoteEditorForm(quotes, "Malgun Gothic", "글귀 1 칸"), "quote-editor", delegate (Form f) { ListView l = (ListView)Field(f, "list"); l.Items[1].Selected = l.Items[2].Selected = true; Pump(200); });
            One(new VideoEditorForm(vids), "video-editor", delegate (Form f) { ListBox l = (ListBox)Field(f, "segList"); l.SetSelected(1, true); l.SetSelected(2, true); Pump(200); });
            One(new PlaylistForm("", "Shuffle"), "playlist", null);
            List<BatchSplitForm.Entry> es = new List<BatchSplitForm.Entry>();
            for (int i = 0; i < 3; i++) { BatchSplitForm.Entry e = new BatchSplitForm.Entry(); e.Path = "C:\\영상\\영상" + (i + 1) + ".mp4"; e.Length = 60 + i * 40; e.Clips = i; e.Checked = i != 1; es.Add(e); }
            One(new BatchSplitForm(es, 60), "batch-split", null);
            One(new ParticleMakerForm(), "maker-particle", null);
            One(new StyleMakerForm(Color.White, Color.HotPink, Color.DarkRed, false, Color.HotPink), "maker-style", null);
            One(new LayoutMakerForm("오늘도 좋은 하루", "Malgun Gothic"), "maker-layout", null);
            One(new EffectMakerForm(new OverlayPacks.EffectDef(), null), "maker-effect", null);
            WindowDrag.Begin();   // 미리보기 움직임은 쉬게 (느린 시험기에서 DoEvents 가 안 끝나지 않게)
            One(new OverlayForm(new OverlaySpec(), 2560, 1440, null), "overlay", delegate (Form f)
            {
                TabControl t = Field(f, "leftTabs") as TabControl;
                if (t != null) for (int i = 0; i < t.TabCount; i++) { t.SelectedIndex = i; Pump(300); Overflow(f); Shot(f, "overlay-" + (i + 1)); }
            });
        }
        finally { WindowDrag.End(); Media.Video = before; }
    }

    static Control Find(Control root, string name)
    {
        foreach (Control c in root.Controls)
        {
            if (c.Name == name) return c;
            Control d = Find(c, name);
            if (d != null) return d;
        }
        return null;
    }

    static bool Within(Control page, params string[] names)
    {
        foreach (string n in names) if (Find(page, n) == null) { Console.WriteLine("  (없음: " + n + ")"); return false; }
        return true;
    }

    // 보이는 컨트롤이 탭 안쪽에 다 들어가는지 (윈도우 글꼴 기준. 넘치면 스크롤 막대가 생김)
    static bool FitsIn(TabPage page)
    {
        int bottom = 0, right = 0;
        Bottom(page, Point.Empty, ref bottom, ref right);
        Console.WriteLine("  " + page.Text + ": 맨 아래 " + bottom + " / 탭 안쪽 " + page.ClientSize.Height + ", 맨 오른쪽 " + right + " / " + page.ClientSize.Width);
        Overflow(page);
        return bottom <= page.ClientSize.Height && right <= page.ClientSize.Width;
    }

    // 6.9.1: 칸보다 긴 글자(잘리거나 줄이 넘침)를 적어 둠 — 실패로 치지는 않고 기록만
    static void Overflow(Control parent)
    {
        foreach (Control c in parent.Controls)
        {
            if (!c.Visible) continue;
            if (c.Controls.Count > 0 && !(c is ListView) && !(c is ComboBox) && !(c is NumericUpDown)) Overflow(c);
            string t = c.Text;
            if (string.IsNullOrEmpty(t) || c is TextBox || c is ComboBox || c is NumericUpDown || c is DateTimePicker || c is ListView) continue;
            bool bad = false; string why = "";
            if (c is Label && !((Label)c).AutoSize)
            {
                Size need = TextRenderer.MeasureText(t, c.Font, new Size(c.Width, int.MaxValue), TextFormatFlags.WordBreak);
                if (need.Height > c.Height + 1) { bad = true; why = "높이 " + need.Height + " > " + c.Height; }
            }
            else if ((c is CheckBox || c is RadioButton) && !c.AutoSize && !(c is CheckBox && ((CheckBox)c).Appearance == Appearance.Button) && !(c is RadioButton && ((RadioButton)c).Appearance == Appearance.Button))
            {
                int w = TextRenderer.MeasureText(t, c.Font).Width + 18;
                if (w > c.Width) { bad = true; why = "너비 " + w + " > " + c.Width; }
            }
            else if (c is ButtonBase && !c.AutoSize)
            {
                int w = TextRenderer.MeasureText(t, c.Font).Width + 6;
                if (w > c.Width) { bad = true; why = "너비 " + w + " > " + c.Width; }
            }
            if (bad) Console.WriteLine("  글자 넘침: '" + t.Replace("\r", "").Replace("\n", " / ") + "' (" + c.GetType().Name + " " + why + ")");
        }
    }

    static void Bottom(Control parent, Point off, ref int bottom, ref int right)
    {
        foreach (Control c in parent.Controls)
        {
            if (!c.Visible) continue;
            if (c is Panel) { Bottom(c, new Point(off.X + c.Left, off.Y + c.Top), ref bottom, ref right); continue; }
            bottom = Math.Max(bottom, off.Y + c.Bottom);
            right = Math.Max(right, off.X + c.Right);
        }
    }
}
