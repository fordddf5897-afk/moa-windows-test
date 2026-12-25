// 6.10.1: 설정 창·꾸미기 창이 앞에 없으면 미리보기 움직임이 쉼, 전환 효과 '미리보기'는 다른 사진으로 넘어감 (예전엔 같은 사진끼리)
// 6.9.4: 창이 뜨기 전에 다 읽혀도(아주 빠른 폴더) 미리보기가 나오는지 — 맡아 뒀다 넘기기, 여러 번 고르기, 안 띄우고 닫기
// 6.9.3: 설정 창 미리보기 — '세로가 나오면 여러 장 나란히'인데 세로가 영상 하나뿐인 폴더 (6.9.2 까지는 버린 그림에 계속 그리려다 오류 창이 반복됐음)
// 빌드: csc /r:WallpaperChanger2.exe /r:System.Drawing.dll /r:System.Windows.Forms.dll PrevTest.cs   실행: PrevTest.exe <작업 폴더>
using System; using System.Collections.Generic; using System.Diagnostics; using System.Drawing; using System.IO; using System.Reflection; using System.Runtime.InteropServices; using System.Threading; using System.Windows.Forms; using WallpaperChanger;
class PFeed : IVideoFeed
{
    public static int Opened, Closed, Moves; int[] px = new int[90 * 160]; bool closed;
    public PFeed() { Interlocked.Increment(ref Opened); }
    public int Width { get { return 90; } } public int Height { get { return 160; } } public int[] Current { get { return px; } } public string Error { get { return null; } }
    public static int Slow = 400;
    public bool WaitFirst(int ms) { if (Slow > 0) Thread.Sleep(Slow); return true; }   // 진짜 영상처럼 조금 걸림. 0 이면 창이 뜨기 전에 끝남
    public bool TryAdvance(double c, out double next) { Interlocked.Increment(ref Moves); next = c + 30; return true; }
    public void Dispose() { if (!closed) { closed = true; Interlocked.Increment(ref Closed); } }
}
class PTools : IVideoTools
{
    public bool Probe(string p, out int w, out int h, out double s, out string e) { w = 90; h = 160; s = 5; e = null; return true; }
    public Bitmap Frame(string p, double sec, int mw, int mh, out string e) { e = null; return new Bitmap(90, 160); }
    public IVideoFeed OpenFeed(string p, double a, double b, double c) { return new PFeed(); }
}
static class PT
{
    static int fails;
    static void Check(string n, bool ok) { Console.WriteLine((ok ? "  통과 " : "  실패 ") + n); if (!ok) fails++; }

    const BindingFlags Any = BindingFlags.Instance | BindingFlags.Static | BindingFlags.NonPublic | BindingFlags.Public;
    static object Get(object o, string f) { for (Type t = o.GetType(); t != null; t = t.BaseType) { FieldInfo i = t.GetField(f, Any); if (i != null) return i.GetValue(o); } return null; }
    static void Pump(int ms) { DateTime end = DateTime.Now.AddMilliseconds(ms); while (DateTime.Now < end) { Application.DoEvents(); Thread.Sleep(3); } }
    static bool Until(Func<bool> ok, int ms) { DateTime end = DateTime.Now.AddMilliseconds(ms); while (!ok()) { if (DateTime.Now > end) return false; Pump(5); } return true; }

    // ---------------- 앞에 있는 창 (리눅스에서는 tests/linux/shim.c 의 대역) ----------------
    static bool Win { get { return Environment.OSVersion.Platform == PlatformID.Win32NT; } }
    [DllImport("libwcshim.so")] static extern void ShimFront(int mine);
    [DllImport("libwcshim.so")] static extern void ShimEnabled(int on);
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
    static bool Mine() { if (!Win) return true; uint pid; GetWindowThreadProcessId(GetForegroundWindow(), out pid); return pid == (uint)Process.GetCurrentProcess().Id; }
    static readonly DateTime startedAt = DateTime.Now;
    static void CloseNotepad() { foreach (Process q in Process.GetProcessesByName("notepad")) try { if (q.StartTime > startedAt) { q.Kill(); q.WaitForExit(3000); } } catch (Exception) { } }
    // 다른 프로그램을 앞으로 / 우리 창을 다시 앞으로. 못 했으면 false
    static bool OtherFront() { if (!Win) { ShimFront(0); return true; } try { Process.Start("notepad.exe"); } catch (Exception) { return false; } return Until(delegate { return !Mine() && GetForegroundWindow() != IntPtr.Zero; }, 8000); }
    static bool OursFront(Form f) { if (!Win) { ShimFront(1); return true; } CloseNotepad(); return Until(delegate { if (!Mine()) { f.Activate(); SetForegroundWindow(f.Handle); } return Mine(); }, 5000); }
    static int Moves(int ms) { int a = PFeed.Moves; Pump(ms); return PFeed.Moves - a; }

    static SettingsForm Open(string dir, string layout, bool video)
    {
        AppConfig cfg = new AppConfig(); MonitorSetting m = MonitorSetting.CreateDefault();
        m.Id = "M"; m.Index = 1; m.Name = "1"; m.Width = 2560; m.Height = 1440; m.Folder = dir; m.Source = "Folder"; m.Layout = layout; m.AnimateGif = video; m.Transition = "Fade"; m.TransitionMs = 200;
        cfg.Monitors.Add(m); cfg.SameForAll = true;
        SettingsForm f = new SettingsForm(cfg); f.Show(); Until(delegate { return Get(f, "previewImg") != null; }, 10000); return f;
    }

    static void Rest(string many)
    {
        PFeed.Slow = 0;
        using (SettingsForm f = Open(many, "Always", true))
        {
            if (!OursFront(f)) { Console.WriteLine("  건너뜀: 설정 창을 앞으로 가져오지 못함"); f.Close(); return; }
            int a = Moves(600); Check("설정 창이 앞에 있으면 미리보기가 움직임 (" + a + "번)", a > 10);
            if (OtherFront())
            {
                Pump(200); a = Moves(800); Check("다른 프로그램이 앞에 있으면 쉼 (" + a + "번)", a == 0);
                if (!OursFront(f)) { Console.WriteLine("  건너뜀: 설정 창을 다시 앞으로 가져오지 못함"); f.Close(); return; }
                Pump(100); a = Moves(600); Check("설정 창을 다시 앞으로 가져오면 다시 움직임 (" + a + "번)", a > 10);
            }
            else Console.WriteLine("  건너뜀: 다른 프로그램을 앞으로 가져오지 못함");
            f.WindowState = FormWindowState.Minimized; Pump(300);
            if (f.WindowState == FormWindowState.Minimized) { a = Moves(800); Check("최소화하면 쉼 (" + a + "번)", a == 0); }
            else Console.WriteLine("  건너뜀: 여기서는 최소화가 안 됨 (창 관리자가 없는 리눅스)");
            f.WindowState = FormWindowState.Normal; if (!OursFront(f)) { Console.WriteLine("  건너뜀: 되돌린 창을 앞으로 가져오지 못함"); f.Close(); return; } Pump(300); a = Moves(600); Check("되돌리면 다시 움직임 (" + a + "번)", a > 10);
            // 설정 창에서 연 창(꾸미기 등)이 위에 떠 있는 동안
            int under = -1;
            using (Form d = new Form())
            {
                d.Text = "위에 뜬 창"; d.Shown += delegate { if (!Win) ShimEnabled(0); Pump(300); under = Moves(700); d.Close(); };
                d.ShowDialog(f); if (!Win) ShimEnabled(1);
            }
            if (!OursFront(f)) { Console.WriteLine("  건너뜀: 창을 닫은 뒤 앞으로 가져오지 못함"); f.Close(); return; }
            Pump(300); a = Moves(600); Check("설정 창에서 연 창이 떠 있는 동안 쉬고, 닫으면 다시 (" + under + "번 → " + a + "번)", under == 0 && a > 10);
            f.Close();
        }
        // 꾸미기 창: 이 프로그램 창이 앞에 있으면 (만들기 창을 띄워도) 움직이고, 다른 프로그램이 앞이면 쉼
        MonitorSetting ms = MonitorSetting.CreateDefault(); ms.Overlay.Clock = true;
        ConstructorInfo ci = typeof(OverlayForm).GetConstructors()[0]; ParameterInfo[] ps = ci.GetParameters(); object[] av = new object[ps.Length];
        for (int i = 0; i < ps.Length; i++) av[i] = ps[i].ParameterType == typeof(OverlaySpec) ? ms.Overlay : ps[i].ParameterType == typeof(int) ? (object)(i == 1 ? 1920 : 1080) : ps[i].ParameterType == typeof(string) ? "시험" : null;
        using (Form o = (Form)ci.Invoke(av))
        {
            ((System.Windows.Forms.Timer)Get(o, "anim")).Interval = 150;   // 리눅스는 그리는 게 느려서 33ms 마다면 끝없이 밀림
            int paints = 0; ((Control)Get(o, "view")).Paint += delegate { paints++; };
            o.Show(); if (!OursFront(o)) { Console.WriteLine("  건너뜀: 꾸미기 창을 앞으로 가져오지 못함"); o.Close(); return; } Pump(600); Func<int, int> n = delegate (int t) { int p = paints; Pump(t); return paints - p; };
            int a = n(700); Check("꾸미기 창이 앞에 있으면 움직임 (" + a + "번)", a > 1);
            if (OtherFront()) { Pump(300); a = n(800); Check("다른 프로그램이 앞에 있으면 쉼 (" + a + "번)", a <= 2); if (!OursFront(o)) { Console.WriteLine("  건너뜀: 꾸미기 창을 다시 앞으로 가져오지 못함"); o.Close(); return; } Pump(300); a = n(700); Check("다시 앞으로 오면 움직임 (" + a + "번)", a > 1); }
            int under = 0; using (Form d = new Form()) { d.Shown += delegate { if (!Win) ShimEnabled(0); Pump(200); under = n(700); d.Close(); }; d.ShowDialog(o); if (!Win) ShimEnabled(1); }
            Check("꾸미기 창에서 연 만들기 창이 떠 있을 때는 계속 움직임 (" + under + "번)", under > 1);
            o.Close();
        }
    }

    static int Mid(object comp, string field) { byte[] b = (byte[])Get(comp, field); int w = (int)comp.GetType().GetField("W").GetValue(comp), h = (int)comp.GetType().GetField("H").GetValue(comp), i = (h / 2 * w + w / 2) * 4; return b[i + 2] > 128 ? 1 : b[i] > 128 ? 2 : 0; }   // 1 = 빨강, 2 = 파랑

    static void Effect(string root, string many)
    {
        string pics = Path.Combine(root, "pics"); Directory.CreateDirectory(pics);
        foreach (bool red in new bool[] { true, false }) using (Bitmap b = new Bitmap(1600, 900)) { using (Graphics g = Graphics.FromImage(b)) g.Clear(red ? Color.Red : Color.Blue); b.Save(Path.Combine(pics, red ? "red.png" : "blue.png")); }
        MethodInfo press = typeof(SettingsForm).GetMethod("OnPreviewEffect", Any); object[] none = new object[] { null, EventArgs.Empty };
        using (SettingsForm f = Open(pics, "Single", false))
        {
            object pv = Get(f, "preview"); int good = 0, matched = 0; long slowest = 0;
            for (int k = 0; k < 10; k++)
            {
                string was = Path.GetFileName((string)Get(f, "previewPath")); Stopwatch sw = Stopwatch.StartNew();
                press.Invoke(f, none);
                if (!Until(delegate { return Get(pv, "fxComp") != null; }, 5000)) continue;
                slowest = Math.Max(slowest, sw.ElapsedMilliseconds);
                object comp = Get(pv, "fxComp"); int from = Mid(comp, "f"), to = Mid(comp, "n");
                Until(delegate { return Get(pv, "fxComp") == null; }, 4000);
                string now = Path.GetFileName((string)Get(f, "previewPath"));
                if (from != to && from > 0 && to > 0) good++;
                if (from == (was == "red.png" ? 1 : 2) && to == (now == "red.png" ? 1 : 2) && was != now) matched++;
            }
            Check("효과 미리보기 10번: 앞뒤가 다른 사진 " + good + "번", good == 10);
            Check("앞은 보이던 사진, 뒤는 끝난 뒤 보이는 사진 " + matched + "번 (누르고 시작까지 길어야 " + slowest + "ms)", matched == 10);
            f.Close();
        }
        // 다음 것을 읽는 사이에 (영상은 읽는 데 0.4초)
        PFeed.Slow = 400;
        using (SettingsForm f = Open(many, "Single", true))
        {
            object pv = Get(f, "preview"); int seen = 0; System.Windows.Forms.Timer look = new System.Windows.Forms.Timer(); look.Interval = 10; object last = null;
            look.Tick += delegate { object c = Get(pv, "fxComp"); if (c != null && c != last) seen++; last = c; }; look.Start();
            press.Invoke(f, none); Pump(100); press.Invoke(f, none); Pump(100); press.Invoke(f, none); Pump(1800);
            Check("읽는 사이에 세 번 눌러도 효과는 한 번 (" + seen + "번)", seen == 1);
            seen = 0; press.Invoke(f, none); Pump(100); f.SelectMonitor(0); Pump(1500);
            Check("읽는 사이에 다른 모니터를 고르면 효과 없이 그 모니터 그림 (" + seen + "번)", seen == 0 && Get(f, "previewImg") != null);
            press.Invoke(f, none); Pump(100); look.Dispose(); f.Close();   // 읽는 사이에 닫음
        }
        Pump(900);
    }

    [STAThread]
    static int Main(string[] args)
    {
        Console.OutputEncoding = new System.Text.UTF8Encoding(false);
        Thread dog = new Thread(delegate () { Thread.Sleep(240000); Console.WriteLine("  실패 4분 안에 안 끝남"); Environment.Exit(9); }); dog.IsBackground = true; dog.Start();
        string root = Path.GetFullPath(args.Length > 0 ? args[0] : "prev-run"); if (Directory.Exists(root)) Directory.Delete(root, true);
        AppInfo.Dir = Path.Combine(root, "data"); Directory.CreateDirectory(AppInfo.Dir);
        string one = Path.Combine(root, "one"), many = Path.Combine(root, "many"); Directory.CreateDirectory(one); Directory.CreateDirectory(many);
        for (int i = 1; i <= 3; i++) File.WriteAllText(Path.Combine(many, "v" + i + ".mp4"), "x" + i);
        File.WriteAllText(Path.Combine(one, "v.mp4"), "x");
        Application.EnableVisualStyles(); Theme.Init(); Media.Video = new PTools();
        int errors = 0; string first = null;
        Application.ThreadException += delegate (object s, ThreadExceptionEventArgs e) { errors++; if (first == null) first = e.Exception.ToString(); };
        foreach (int slow in new int[] { 400, 0 })
        foreach (string layout in new string[] { "Mix", "Always", "Single" })
            foreach (string dir in new string[] { one, many })
            {
                errors = 0; first = null; PFeed.Slow = slow;
                AppConfig cfg = new AppConfig(); MonitorSetting m = MonitorSetting.CreateDefault();
                m.Id = "M"; m.Index = 1; m.Name = "1"; m.Width = 2560; m.Height = 1440; m.Folder = dir; m.Source = "Folder"; m.Layout = layout; m.AnimateGif = true;
                cfg.Monitors.Add(m); cfg.SameForAll = true;
                int tiles = 0; bool img = false;
                using (SettingsForm f = new SettingsForm(cfg))
                {
                    if (slow == 0) Thread.Sleep(600);   // 6.9.4: 창을 띄우기 전에 미리보기를 다 읽게
                    f.Show();
                    FieldInfo pi = typeof(SettingsForm).GetField("previewImg", BindingFlags.Instance | BindingFlags.NonPublic);
                    DateTime limit = DateTime.Now.AddSeconds(20), end = DateTime.MaxValue;   // 그림이 나온 뒤 1초 더 (재생 타이머가 여러 번 돌게)
                    while (DateTime.Now < limit && DateTime.Now < end)
                    {
                        Application.DoEvents(); Thread.Sleep(5);
                        if (end == DateTime.MaxValue && pi.GetValue(f) != null) end = DateTime.Now.AddSeconds(1);
                    }
                    tiles = ((List<Bitmap>)typeof(SettingsForm).GetField("tileImgs", BindingFlags.Instance | BindingFlags.NonPublic).GetValue(f)).Count;
                    img = pi.GetValue(f) != null;
                    f.Close();
                }
                Application.DoEvents();
                Check((slow == 0 ? "창보다 먼저 읽힘 · " : "") + layout + " · 세로 영상 " + (dir == one ? "1개" : "3개") + ": 오류 " + errors + ", 나란히 " + tiles + "칸" + (first != null ? " " + first : ""),
                      errors == 0 && img && (dir == many && layout != "Single" ? tiles >= 2 : tiles == 0));
            }
        // 6.9.4: 띄우기 전에 여러 번 다시 고르면 마지막 것만, 띄우지 않고 닫으면 맡아 둔 것도 닫음
        {
            errors = 0; first = null; PFeed.Slow = 0;
            AppConfig cfg = new AppConfig(); MonitorSetting m = MonitorSetting.CreateDefault();
            m.Id = "M"; m.Index = 1; m.Name = "1"; m.Width = 2560; m.Height = 1440; m.Folder = many; m.Source = "Folder"; m.Layout = "Mix"; m.AnimateGif = true;
            cfg.Monitors.Add(m); cfg.SameForAll = true;
            MethodInfo load = typeof(SettingsForm).GetMethod("LoadSample", BindingFlags.Instance | BindingFlags.NonPublic);
            FieldInfo pi = typeof(SettingsForm).GetField("previewImg", BindingFlags.Instance | BindingFlags.NonPublic);
            using (SettingsForm f = new SettingsForm(cfg))
            {
                for (int i = 0; i < 5; i++) { load.Invoke(f, new object[] { false }); Thread.Sleep(60); }
                Thread.Sleep(400);
                f.Show();
                DateTime limit = DateTime.Now.AddSeconds(10);
                while (DateTime.Now < limit && pi.GetValue(f) == null) { Application.DoEvents(); Thread.Sleep(5); }
                Check("띄우기 전에 다섯 번 다시 골라도 미리보기가 나옴 (오류 " + errors + ")", pi.GetValue(f) != null && errors == 0);
                f.Close();
            }
            using (SettingsForm f = new SettingsForm(cfg)) { Thread.Sleep(500); f.GetType().GetMethod("CloseSample", BindingFlags.Instance | BindingFlags.NonPublic).Invoke(f, null); }
        }
        errors = 0; first = null;
        Rest(many); Effect(root, many);
        Check("쉬기·효과 미리보기에서 오류 없음" + (first != null ? " " + first : ""), errors == 0);
        Thread.Sleep(300);
        Check("연 영상은 모두 닫음 (" + PFeed.Closed + "/" + PFeed.Opened + ")", PFeed.Closed == PFeed.Opened);
        Console.WriteLine(fails == 0 ? "모두 통과" : "실패 " + fails + "개");
        Environment.Exit(fails == 0 ? 0 : 1); return 0;
    }
}
