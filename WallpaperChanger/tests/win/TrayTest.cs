// 6.9.9: 알림 메뉴·플레이어·영상 소리에서 찾은 것 — 진짜 TrayApp 을 만들어서 옛 버전(6.9.8)에서는 실패하고 고친 뒤에는 통과하는 것들
// 빌드: csc /r:WallpaperChanger2.exe /r:System.Drawing.dll /r:System.Windows.Forms.dll TrayTest.cs   실행: TrayTest.exe <작업 폴더>
using System; using System.Collections; using System.Collections.Generic; using System.Diagnostics; using System.Drawing; using System.Drawing.Imaging; using System.IO; using System.Reflection; using System.Text; using System.Threading; using System.Windows.Forms; using WallpaperChanger;

class FakeFeed : IVideoFeed
{
    public double Clock = -1; readonly int[] px = new int[16 * 16];
    public int Width { get { return 16; } } public int Height { get { return 16; } } public int[] Current { get { return px; } } public string Error { get { return null; } }
    public bool WaitFirst(int ms) { return true; }
    public bool TryAdvance(double c, out double next) { Clock = c; next = c + 10; return true; }
    public void Dispose() { }
}

class FakeHost : IPlayerHost
{
    public List<Dictionary<string, object>> Mons = new List<Dictionary<string, object>>();
    public List<Dictionary<string, object>> PlayerMonitors() { return Mons; }
    public bool PlayerBusy { get { return false; } } public bool PlayerPaused { get { return false; } } public bool PlayerDnd { get { return false; } } public string PlayerHeldBy { get { return ""; } }
    public DateTime? PlayerNextChange { get { return null; } } public int PlayerInterval { get { return 30; } } public string PlayerProfile { get { return ""; } }
    public void PlayerPrev(int m) { } public void PlayerNext(int m) { } public void PlayerTogglePause(int m) { } public void PlayerToggleMotion(int m) { }
    public void PlayerFavorite(string i, bool on) { } public void PlayerHide(string i, int m) { } public ContextMenuStrip PlayerMenu() { return null; }
    public DateTime? PlayerNextFor(string id, out int iv) { iv = 30; return null; } public void PlayerOpenLog() { }
}

static class TrayTest
{
    static int fails;
    static void Check(string n, bool ok) { Console.WriteLine((ok ? "  통과 " : "  실패 ") + n); if (!ok) fails++; }
    const BindingFlags Any = BindingFlags.Instance | BindingFlags.Static | BindingFlags.NonPublic | BindingFlags.Public;
    static object Get(object o, string f) { return o.GetType().GetField(f, Any).GetValue(o); }
    static void Set(object o, string f, object v) { o.GetType().GetField(f, Any).SetValue(o, v); }
    static void Pump(int ms) { DateTime end = DateTime.Now.AddMilliseconds(ms); while (DateTime.Now < end) { Application.DoEvents(); Thread.Sleep(5); } }
    static bool PumpUntil(Func<bool> ok, int ms) { DateTime end = DateTime.Now.AddMilliseconds(ms); while (DateTime.Now < end) { if (ok()) return true; Application.DoEvents(); Thread.Sleep(5); } return ok(); }
    static bool Ok(string reply) { return reply != null && reply.Replace(" ", "").Contains("\"ok\":true"); }

    static TrayApp tray;
    static bool Busy { get { return (bool)Get(tray, "busy"); } }

    [STAThread]
    static int Main(string[] args)
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        Thread dog = new Thread(delegate () { Thread.Sleep(120000); Console.WriteLine("  실패 2분 안에 안 끝남"); Environment.Exit(9); }); dog.IsBackground = true; dog.Start();
        string root = Path.GetFullPath(args.Length > 0 ? args[0] : "tray-run"); if (Directory.Exists(root)) Directory.Delete(root, true);
        AppInfo.Dir = Path.Combine(root, "data"); Directory.CreateDirectory(AppInfo.Dir);
        Application.EnableVisualStyles(); Theme.Init();
        string err = null; Application.ThreadException += delegate (object s, ThreadExceptionEventArgs e) { if (err == null) err = e.Exception.ToString(); };
        string tag = "tt" + Process.GetCurrentProcess().Id;
        tray = new TrayApp(tag + "o", tag + "n", tag + "x");
        string[] ids = new string[] { "MON-A", "MON-B", "MON-C" };
        tray.MonitorIdsHandler = delegate { return ids; };
        tray.IntervalHandler = delegate { return 3600; };
        List<KeyValuePair<string, int>> each = new List<KeyValuePair<string, int>>();
        foreach (string i in ids) each.Add(new KeyValuePair<string, int>(i, 3600));
        tray.MonitorIntervalsHandler = delegate { return each; };
        int next = 0, ticks = 0, applied = 0; ManualResetEvent hold = new ManualResetEvent(true); List<string> tickIds = new List<string>();
        tray.NextHandler = delegate { Interlocked.Increment(ref next); hold.WaitOne(10000); return true; };
        tray.TickHandler = delegate (DateTime? at, ICollection<string> which) { Interlocked.Increment(ref ticks); lock (tickIds) { tickIds.Clear(); if (which != null) tickIds.AddRange(which); } hold.WaitOne(10000); return true; };
        System.Windows.Forms.Timer timer = (System.Windows.Forms.Timer)Get(tray, "timer");

        // 1) 모든 모니터 멈춤의 시간이 끝나도 따로 멈춰 둔 모니터는 그대로
        tray.PauseMonitor(2, 0, true); tray.Pause(30, false); tray.Resume(false);
        Check("모든 모니터의 멈춤 시간이 끝나도 따로 멈춘 2번은 그대로", Get(tray, "pauseUntil") == null && MonitorHold.MotionHeld("MON-B"));
        tray.Pause(30, true); tray.Resume(true);
        Check("'모두 다시 시작'은 2번까지 모두 풂", !Quiet.Hold && MonitorHold.Held().Length == 0);

        // 2) 설정 창을 열라는 명령: 창을 닫을 때까지 기다리지 않고 답함, 그동안 다른 명령도 됨
        Form dlg = null; bool closed = false;
        tray.SettingsHandler = delegate { using (dlg = new Form()) { dlg.ShowInTaskbar = false; dlg.ShowDialog(); } closed = true; };
        string r1 = null, r2 = null; bool openThen = false, heldThen = false; DateTime from = DateTime.Now;
        // 설정 창이 떠 있는 동안은 이 스레드가 그 창 안에 있으므로, 보고 닫는 일은 타이머로
        System.Windows.Forms.Timer look = new System.Windows.Forms.Timer(); look.Interval = 50;
        look.Tick += delegate
        {
            if (dlg == null || closed || !dlg.Visible) return;
            if (r2 == null && (DateTime.Now - from).TotalSeconds < 3) return;
            openThen = Ok(r1); heldThen = Ok(r2) && MonitorHold.MotionHeld("MON-A"); look.Stop(); dlg.Close();
        };
        look.Start();
        Thread pipe = new Thread(delegate () { r1 = tray.CommandFromOtherThread("open"); r2 = tray.CommandFromOtherThread("dnd on 5 mon=1"); }); pipe.IsBackground = true; pipe.Start();
        PumpUntil(delegate { return r2 != null && closed; }, 6000); look.Dispose();
        Check("'open' 명령: 설정 창이 떠 있는 동안 답이 옴", openThen);
        Check("설정 창이 떠 있는 동안 다른 명령(방해 금지)도 됨", heldThen);
        tray.Resume(true); tray.SettingsHandler = null;

        // 3) 바꾸는 중에 '저장하고 지금 바꾸기' → 끝나면 한 번 더 바꿈 (여러 번 눌러도 한 번)
        next = 0; hold.Reset();
        tray.NextNow(); PumpUntil(delegate { return next == 1; }, 2000);
        tray.NextNow(); tray.NextNow(); Pump(100);
        Check("바꾸는 중에는 기다림", Busy && next == 1);
        hold.Set(); PumpUntil(delegate { return next >= 2 && !Busy; }, 2000); Pump(300);
        Check("끝난 뒤 새 설정으로 한 번 더 바꿈 (바꾼 횟수 " + next + ")", next == 2 && !Busy && timer.Enabled);
        // 바꾸는 중에 프로필을 바꿔도
        string perr; StoredConfig sc = ConfigStore.Load(); ConfigStore.Save(sc);
        bool saved = Profiles.Save("낮&밤", out perr);
        next = 0; hold.Reset(); tray.NextNow(); PumpUntil(delegate { return next == 1; }, 2000);
        bool ap = tray.ApplyProfile("낮&밤"); hold.Set(); PumpUntil(delegate { return next >= 2 && !Busy; }, 2000); Pump(200);
        Check("바꾸는 중에 프로필을 바꾸면 끝난 뒤 그 프로필로 (" + (perr ?? "") + next + ")", saved && ap && next == 2);
        // 기다리는 사이에 멈추면 바꾸지 않음
        next = 0; hold.Reset(); tray.NextNow(); PumpUntil(delegate { return next == 1; }, 2000);
        tray.NextNow(); tray.Pause(0, false); hold.Set(); PumpUntil(delegate { return !Busy; }, 2000); Pump(300);
        Check("기다리는 사이에 멈추면 더 안 바꿈", next == 1); tray.Resume(true);

        // 4) 프로필 이름의 & 가 메뉴에 보임
        typeof(TrayApp).GetMethod("FillProfileMenu", Any).Invoke(tray, null);
        string shown = ((ToolStripMenuItem)Get(tray, "profileMenu")).DropDownItems[0].Text;
        Check("프로필 메뉴에 & 가 보임: " + shown, shown == "낮&&밤");

        // 5) 바꿀 시각이 한참 지났으면 (절전에서 깬 뒤) 바로 바꿈
        ticks = 0; Set(tray, "nextChange", DateTime.Now.AddMinutes(-10));
        Check("바꿀 시각이 10분 지난 채로 타이머는 1시간 뒤", timer.Enabled && timer.Interval > 600000);
        PumpUntil(delegate { return ticks > 0 && !Busy; }, 7000);
        Check("몇 초 안에 바꿈 (한 번만: " + ticks + ")", ticks == 1);

        // 6) 꾸미기 반영을 기다리는 동안 일부 모니터만 바뀌어도, 멈춘 모니터가 있어도 버리지 않음
        Func<bool> work = delegate { Interlocked.Increment(ref applied); return true; };
        MethodInfo tick = typeof(TrayApp).GetMethod("OnTick", Any);
        PumpUntil(delegate { return !Busy; }, 2000);
        applied = 0; tray.RunQuietly(work); Set(tray, "pendingIds", new List<string>(new string[] { "MON-A" })); tick.Invoke(tray, new object[] { null, null });
        PumpUntil(delegate { return applied > 0 && !Busy; }, 3000);
        Check("1번만 바뀌는 차례와 겹쳐도 꾸미기가 반영됨", applied == 1 && tickIds.Count == 1);
        MonitorHold.Set("MON-C", 0, false); applied = 0; tray.RunQuietly(work); tray.NextNow();
        PumpUntil(delegate { return applied > 0 && !Busy; }, 3000);
        Check("3번이 멈춰 있을 때 지금 바꾸기를 해도 3번에 꾸미기가 반영됨", applied == 1);
        MonitorHold.ClearAll(); applied = 0; tray.RunQuietly(work); tray.NextNow(); PumpUntil(delegate { return !Busy; }, 2000); Pump(900);
        Check("모두 바뀌면 전처럼 한 번에 (따로 하지 않음)", applied == 0);

        // 7) 명령: 없는 모니터·잘못 쓴 번호·시간
        next = 0;
        Check("next mon=9: 없는 모니터", !Ok(tray.Command("next mon=9")) && !Ok(tray.Command("prev mon=9")) && !Ok(tray.Command("resume mon=9")) && !Ok(tray.Command("dnd off mon=9")));
        Check("pause mon=x: 모든 모니터를 멈추지 않음", !Ok(tray.Command("pause mon=x")) && Get(tray, "pauseUntil") == null);
        Check("dnd on mon=0: 모든 모니터를 멈추지 않음", !Ok(tray.Command("dnd on mon=0")) && !Quiet.Hold);
        Check("pause 삼십: 다시 켤 때까지 멈추지 않음", !Ok(tray.Command("pause 삼십")) && !Ok(tray.Command("dnd 삼십")) && Get(tray, "pauseUntil") == null);
        bool p1 = Ok(tray.Command("pause 30분 2번")) && MonitorHold.PhotoHeld("MON-B") && MonitorHold.Until("MON-B") < DateTime.Now.AddMinutes(31);
        bool p2 = Ok(tray.Command("resume 모니터=2")) && MonitorHold.Held().Length == 0, p3 = Ok(tray.Command("dnd on 60")) && Quiet.Hold, p4 = Ok(tray.Command("resume")) && !Quiet.Hold, p5 = Ok(tray.Command("pause")) && (DateTime?)Get(tray, "pauseUntil") == DateTime.MaxValue;
        tray.Resume(true);
        Check("맞게 쓴 명령은 전과 같음", p1 && p2 && p3 && p4 && p5);

        // 8) 방해 금지면 소리를 켠 영상도 멈춤 (그림도 소리도), 풀면 이어서
        Assembly asm = typeof(TrayApp).Assembly; Type gt = asm.GetType("WallpaperChanger.GifTile"), pt = asm.GetType("WallpaperChanger.GifPlayer");
        FakeFeed feed = new FakeFeed(); Rectangle scr = new Rectangle(0, 0, 64, 36);
        object tile = Activator.CreateInstance(gt, Any, null, new object[] { feed, scr, new RectangleF(0, 0, 16, 16), scr }, null);
        AudioFeed snd = new AudioFeed(Path.Combine(root, "없는 영상.mp4"), 0, 0); Set(tile, "Snd", snd);
        IList tiles = (IList)Activator.CreateInstance(typeof(List<>).MakeGenericType(gt)); tiles.Add(tile);
        MonitorInfo mi = new MonitorInfo(); mi.Id = "MON-A"; mi.Index = 1; mi.Width = 64; mi.Height = 36;
        object gp = Activator.CreateInstance(pt, Any, null, new object[] { mi, tiles, new byte[64 * 36 * 4], null }, null);
        MethodInfo tb = pt.GetMethod("TickBody", Any); pt.GetMethod("Begin", Any).Invoke(gp, null);
        Action<int> run = delegate (int n) { for (int i = 0; i < n; i++) { Thread.Sleep(30); tb.Invoke(gp, null); } };
        run(10); double c0 = feed.Clock; run(5); bool plays = feed.Clock > c0 + 60;
        MonitorHold.Set("MON-A", 0, true); run(2); double c1 = feed.Clock; run(10); double c2 = feed.Clock; FieldInfo hf = typeof(AudioFeed).GetField("Hold", Any);
        Check("방해 금지: 소리를 켠 영상도 멈춤 (" + c1.ToString("0") + " → " + c2.ToString("0") + "ms)", plays && c2 - c1 < 1 && hf != null && (bool)hf.GetValue(snd));
        MonitorHold.ClearAll(); Set(gp, "hidden", false); Thread.Sleep(300); run(12); double c3 = feed.Clock;
        Check("풀면 멈춘 자리부터 이어서 (" + c3.ToString("0") + "ms)", c3 > c2 + 60 && c3 < c2 + 1200 && hf != null && !(bool)hf.GetValue(snd));
        pt.GetMethod("Dispose", Any).Invoke(gp, null);

        // 9) 플레이어 작은 그림: 24장이 넘으면 화면 스레드에서만 버림
        FakeHost host = new FakeHost(); List<Bitmap> kept = new List<Bitmap>();
        using (PlayerForm pf = new PlayerForm(host))
        {
            object view = Get(pf, "view"); IDictionary th = (IDictionary)Get(view, "thumbs"); MethodInfo rf = view.GetType().GetMethod("Refresh", new Type[] { typeof(bool) });
            IntPtr hw = pf.Handle; int most = 0; bool offThread = false;
            for (int k = 0; k < 40; k++)
            {
                string f = Path.Combine(root, "t" + k + ".png"); using (Bitmap b = new Bitmap(32, 18)) b.Save(f, ImageFormat.Png);
                Dictionary<string, object> m = new Dictionary<string, object>(); m["index"] = 1; m["image"] = f; m["id"] = "MON-A"; host.Mons.Clear(); host.Mons.Add(m);
                int before; lock (th) before = th.Count;
                rf.Invoke(view, new object[] { true });   // 화면 스레드에서 버리는 것은 이 안에서만
                int after; lock (th) after = th.Count;
                DateTime end = DateTime.Now.AddSeconds(3); while (DateTime.Now < end) { lock (th) if (th.Contains(f)) break; Thread.Sleep(5); }
                int now; lock (th) now = th.Count; if (now < after) offThread = true;   // 뒤에서 읽는 동안 줄어듦 = 뒤에서 버림
                most = Math.Max(most, now);
            }
            Check("그림은 뒤에서 버리지 않음", !offThread);
            Check("그래도 계속 쌓이지는 않음 (가장 많을 때 " + most + "장)", most <= 26);
        }

        // 10) 예약 시각에 프로필 파일을 못 읽으면 5초마다 다시 (6.10.1. 예전엔 그 예약이 그냥 지나감)
        ((System.Windows.Forms.Timer)Get(tray, "textTimer")).Stop(); PumpUntil(delegate { return !Busy; }, 3000); tray.Resume(true);
        MethodInfo five = typeof(TrayApp).GetMethod("CheckSchedule", Any); Func<string, int> logs = delegate (string s) { int k = 0; foreach (string l in File.ReadAllLines(AppInfo.LogPath)) if (l.Contains(s)) k++; return k; };
        Profiles.Save("밤", out perr); Action<int> plan = delegate (int minutesAgo)
        {
            DateTime t = DateTime.Now.AddMinutes(-minutesAgo); ProfileSchedule.Rule pr = new ProfileSchedule.Rule(); pr.Days = ProfileSchedule.Everyday; pr.Minute = t.Hour * 60 + t.Minute; pr.Profile = "밤";
            Thread.Sleep(1100); ProfileSchedule.Save(new List<ProfileSchedule.Rule> { pr }, true); Engine.SetText("ScheduleFired", DateTime.Now.AddHours(-1).Ticks.ToString()); Engine.SetText("Profile", "낮&밤"); tray.RefreshProfile();
        };
        plan(1);
        using (new FileStream(Profiles.PathOf("밤"), FileMode.Open, FileAccess.Read, FileShare.None)) for (int i = 0; i < 4; i++) five.Invoke(tray, null);
        bool waits = Engine.GetText("Profile") == "낮&밤"; five.Invoke(tray, null); PumpUntil(delegate { return !Busy; }, 3000);
        Check("프로필 파일이 잡혀 있다가 놓이면 그때 바꿈 (지금: " + Engine.GetText("Profile") + ")", waits && Engine.GetText("Profile") == "밤");
        int said = logs("프로필 예약 ("); five.Invoke(tray, null); five.Invoke(tray, null); Check("바꾼 뒤에는 다시 안 함, 기록도 안 쌓임 (" + said + "줄)", logs("프로필 예약 (") == said && said <= 3);
        FieldInfo lim = typeof(TrayApp).GetField("PlanTries", Any); if (lim != null) lim.SetValue(null, 5);
        plan(2);
        using (new FileStream(Profiles.PathOf("밤"), FileMode.Open, FileAccess.Read, FileShare.None)) for (int i = 0; i < 8; i++) five.Invoke(tray, null);
        five.Invoke(tray, null); Check("계속 안 되면 그만두고 기록에 남김", lim != null && Engine.GetText("Profile") == "낮&밤" && logs("이번 예약은 그만") == 1);
        plan(3); five.Invoke(tray, null); PumpUntil(delegate { return !Busy; }, 3000); Check("그만둔 뒤의 다음 예약은 됨", Engine.GetText("Profile") == "밤");
        plan(4); File.Delete(Profiles.PathOf("밤")); said = logs("프로필이 없어요"); five.Invoke(tray, null); five.Invoke(tray, null); Check("없는 프로필은 전처럼 한 번 적고 지나감", logs("프로필이 없어요") == said + 1);

        Check("오류 없음" + (err != null ? ": " + err : ""), err == null);
        try { ((NotifyIcon)Get(tray, "icon")).Visible = false; } catch (Exception) { }
        Console.WriteLine(fails == 0 ? "모두 통과" : "실패 " + fails + "개");
        Environment.Exit(fails == 0 ? 0 : 1); return 0;
    }
}
