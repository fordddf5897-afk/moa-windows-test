// 0.24.0 리눅스에서 모아와 진짜 바탕화면 변경기 코드를 붙여 보기 (exe 에는 들어가지 않는다).
//  바탕화면 변경기 저장소의 TrayApp·OrderDesk·PhotoPrefs·Profiles 를 mono 로 그대로 돌리고, 모니터 셋과 사진만 지어낸다.
//  mono 에는 이름 있는 파이프가 없어서 같은 이름의 소켓(/tmp/WallpaperChanger-main-<사용자>)으로 받는다. 주고받는 코드는 같다.
//  만들고 켜는 법: 옆의 run.sh
using System; using System.Collections.Generic; using System.Drawing; using System.Drawing.Imaging; using System.IO; using System.Net.Sockets; using System.Threading;
using System.Windows.Forms; using Mono.Unix; using WallpaperChanger;

class Fake : IWallpaperTarget
{
    public Func<MonitorInfo[]> Monitors;
    public MonitorInfo[] GetMonitors() { return Monitors(); }
    public void SetWallpaper(string id, string path) { }
}

static class Host
{
    static readonly string[] ids = { @"\\?\DISPLAY#AAA#1", @"\\?\DISPLAY#BBB#2", @"\\?\DISPLAY#CCC#3" };
    static readonly Size[] size = { new Size(3840, 2160), new Size(2560, 1440), new Size(1440, 2560) };
    static readonly string[] names = { "호수.jpg", "산길.png", "바다 (2).jpg", "들꽃.gif", "밤하늘.jpg", "골목.webp", "눈 오는 날.jpg" };
    static readonly int[] at = { 0, 2, 4 }, turn = { 0, 0, 0 };
    static string dir, photos;

    static string PhotoOf(int i) { return Path.Combine(photos, names[((at[i] % names.Length) + names.Length) % names.Length]); }
    static string ImageOf(int i) { return Path.Combine(dir, "wall_" + (i + 1) + "_" + turn[i] % 2 + ".jpg"); }

    static void Paint(int i)
    {
        turn[i]++;
        int n = ((at[i] % names.Length) + names.Length) % names.Length;
        using (Bitmap b = new Bitmap(size[i].Width / 4, size[i].Height / 4)) using (Graphics g = Graphics.FromImage(b))
        {
            Color a = Color.FromArgb(40 + n * 30, 90 + n * 17, 200 - n * 22), c = Color.FromArgb(230 - n * 20, 120 + n * 10, 60 + n * 25);
            using (System.Drawing.Drawing2D.LinearGradientBrush br = new System.Drawing.Drawing2D.LinearGradientBrush(new Rectangle(0, 0, b.Width, b.Height), a, c, 60f)) g.FillRectangle(br, 0, 0, b.Width, b.Height);
            g.FillEllipse(Brushes.White, b.Width * 0.62f, b.Height * 0.14f, b.Height * 0.16f, b.Height * 0.16f);
            b.Save(ImageOf(i), ImageFormat.Jpeg);
        }
    }

    static bool Go(int mon, int step)
    {
        Thread.Sleep(400);
        for (int i = 0; i < 3; i++) if (mon == 0 ? !MonitorHold.PhotoHeld(ids[i]) : mon == i + 1) { at[i] += step; Paint(i); }
        return true;
    }

    [STAThread]
    static int Main(string[] args)
    {
        dir = AppInfo.Dir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "WallpaperChanger");
        photos = Path.Combine(dir, "시험 사진"); Directory.CreateDirectory(photos);
        for (int i = 0; i < names.Length; i++)
            using (Bitmap b = new Bitmap(i % 2 == 0 ? 1200 : 700, i % 2 == 0 ? 700 : 1200)) using (Graphics g = Graphics.FromImage(b))
            {
                g.Clear(Color.FromArgb(40 + i * 30, 90 + i * 17, 200 - i * 22)); g.FillEllipse(Brushes.White, b.Width * 0.2f, b.Height * 0.15f, 220, 220);
                b.Save(Path.Combine(photos, names[i]), names[i].EndsWith(".png") ? ImageFormat.Png : names[i].EndsWith(".gif") ? ImageFormat.Gif : ImageFormat.Jpeg);
            }
        for (int i = 0; i < 3; i++) Paint(i);
        int every = args.Length > 0 ? int.Parse(args[0]) : 30;
        Application.EnableVisualStyles(); Theme.Init();
        string tag = "host" + System.Diagnostics.Process.GetCurrentProcess().Id;
        TrayApp tray = new TrayApp(tag + "o", tag + "n", tag + "x");
        tray.MonitorIdsHandler = delegate { return ids; };
        tray.IntervalHandler = delegate { return every; };
        tray.MonitorIntervalsHandler = delegate { List<KeyValuePair<string, int>> l = new List<KeyValuePair<string, int>>(); for (int i = 0; i < 3; i++) l.Add(new KeyValuePair<string, int>(ids[i], every)); return l; };
        tray.PicksHandler = delegate { List<KeyValuePair<string, string[]>> l = new List<KeyValuePair<string, string[]>>(); for (int i = 0; i < 3; i++) l.Add(new KeyValuePair<string, string[]>((i + 1) + "번", new string[] { PhotoOf(i) })); return l; };
        tray.MonitorStatusHandler = delegate
        {
            List<Dictionary<string, object>> l = new List<Dictionary<string, object>>();
            for (int i = 0, x = 0; i < 3; x += size[i++].Width)
            {
                Dictionary<string, object> d = new Dictionary<string, object>();
                d["index"] = i + 1; d["id"] = ids[i]; d["x"] = x; d["y"] = 0; d["width"] = size[i].Width; d["height"] = size[i].Height;
                d["image"] = ImageOf(i); d["photos"] = new string[] { PhotoOf(i) }; d["animated"] = PhotoOf(i).EndsWith(".gif");
                MonitorHold.Entry h = MonitorHold.Of(ids[i]);   // AppController.MonitorStatus 와 같게
                d["held"] = h == null ? null : (h.Dnd ? "dnd" : "pause");
                d["heldUntil"] = h == null || h.Until == DateTime.MaxValue ? null : h.Until.ToString("yyyy-MM-dd'T'HH:mm:ss");
                d["heldBy"] = h == null ? null : h.Owner == MonitorHold.Me ? "user" : h.Owner;
                l.Add(d);
            }
            return l;
        };
        tray.NextHandler = delegate { return Go(0, 1); };
        tray.TickHandler = delegate { return Go(0, 1); };
        tray.MonitorHandler = delegate (int m) { return Go(m, 1); };
        tray.BackHandler = delegate (int m) { return Go(m, -1); };
        // 6.11.0: 설정은 진짜 AppController 의 코드로 (읽기·저장)
        AppController app = new AppController(); System.Reflection.BindingFlags any = System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic;
        app.Engine.Target = new Fake { Monitors = delegate { MonitorInfo[] l = new MonitorInfo[3]; for (int i = 0, x = 0; i < 3; x += size[i++].Width) { l[i] = new MonitorInfo(); l[i].Index = i + 1; l[i].Id = ids[i]; l[i].X = x; l[i].Width = size[i].Width; l[i].Height = size[i].Height; } return l; } };
        typeof(AppController).GetField("tray", any).SetValue(app, tray);
        tray.ConfigHandler = delegate { return (AppConfig)typeof(AppController).GetMethod("ReadSettings", any).Invoke(app, new object[] { false }); };
        tray.SaveConfigHandler = delegate (AppConfig c) { string note = (string)typeof(AppController).GetMethod("SaveSettings", any).Invoke(app, new object[] { c }); every = c.IntervalSeconds; return note; };
        StoredConfig cfg = ConfigStore.Load(); cfg.IntervalSeconds = every; cfg.SameForAll = false;
        for (int i = 0; i < 3; i++) if (cfg.Find(ids[i]) == null) { MonitorSetting m = MonitorSetting.CreateDefault(); m.Id = ids[i]; m.Folder = photos; m.Normalize(); cfg.Monitors.Add(m); }
        string err; ConfigStore.Save(cfg);
        foreach (string p in new string[] { "낮", "밤 용" }) Profiles.Save(p, out err);

        string path = Path.Combine("/tmp", OrderDesk.PipeName);
        if (File.Exists(path)) File.Delete(path);
        UnixListener srv = new UnixListener(path); srv.Start(16);
        Thread t = new Thread(delegate () { while (true) { UnixClient c = srv.AcceptUnixClient(); tray.Desk.Attach(c.GetStream(), null); } }); t.IsBackground = true; t.Start();
        Console.WriteLine("바탕화면 변경기 " + typeof(TrayApp).Assembly.GetName().Version.ToString(3) + " · " + path);
        tray.Reschedule();
        Application.Run(tray);
        return 0;
    }
}
