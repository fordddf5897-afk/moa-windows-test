// 6.10.0: 다른 프로그램의 JSON 주문과 '모아가 멈춘 것은 모아만 풀기' — 가짜 모아를 붙여 진짜 TrayApp·OrderDesk 에 주문함
//  윈도우에서는 진짜 파이프로, 리눅스(mono)에서는 파이프가 없어서 이 PC 안의 소켓으로 (주고받는 코드는 같음)
// 빌드: csc /r:WallpaperChanger2.exe /r:System.Drawing.dll /r:System.Windows.Forms.dll /r:System.Core.dll OrderTest.cs   실행: OrderTest.exe <작업 폴더>
using System; using System.Collections.Generic; using System.Diagnostics; using System.IO; using System.IO.Pipes; using System.Net; using System.Net.Sockets; using System.Reflection;
using System.Security.AccessControl; using System.Security.Principal; using System.Text; using System.Threading; using System.Windows.Forms; using WallpaperChanger;

// 가짜 모아: 따로 도는 스레드로 줄을 모아 둠
class FakeMoa : IDisposable
{
    readonly Stream s; readonly List<string> lines = new List<string>(); volatile bool ended; int id = 100;
    public bool Ended { get { return ended; } }
    public FakeMoa(Stream stream) : this(stream, true) { }
    public FakeMoa(Stream stream, bool read)
    {
        s = stream; if (!read) return;
        Thread t = new Thread(delegate ()
        {
            byte[] b = new byte[8192]; MemoryStream m = new MemoryStream();
            try
            {
                while (true)
                {
                    int n = s.ReadAsync(b, 0, b.Length).Result; if (n <= 0) break;
                    for (int i = 0; i < n; i++) if (b[i] == 10) { lock (lines) lines.Add(Encoding.UTF8.GetString(m.ToArray())); m.SetLength(0); } else m.WriteByte(b[i]);
                }
            }
            catch (Exception) { }
            ended = true;
        }); t.IsBackground = true; t.Start();
    }
    public static Stream Connect(int port)
    {
        if (port > 0) { TcpClient c = new TcpClient(); c.NoDelay = true; c.Connect(IPAddress.Loopback, port); return c.GetStream(); }
        NamedPipeClientStream p = new NamedPipeClientStream(".", OrderDesk.PipeName, PipeDirection.InOut, PipeOptions.Asynchronous); p.Connect(5000); return p;
    }
    public void Raw(string text) { byte[] b = new UTF8Encoding(false).GetBytes(text); s.WriteAsync(b, 0, b.Length).Wait(5000); }
    public string Wait(Func<string, bool> which, int ms, Action<int> pump)
    {
        DateTime end = DateTime.Now.AddMilliseconds(ms);
        while (true)
        {
            lock (lines) { int i = lines.FindIndex(x => which(x)); if (i >= 0) { string r = lines[i]; lines.RemoveAt(i); return r; } }
            if (DateTime.Now > end) return null;
            pump(10);
        }
    }
    public int Count(string what) { lock (lines) return lines.FindAll(x => x.Contains(what)).Count; }
    public void Forget() { lock (lines) lines.Clear(); }
    // 주문 하나 → 답 (없으면 빈 것)
    public Dictionary<string, object> Ask(string cmd, string args, Action<int> pump)
    {
        int n = ++id; Raw("{\"id\": " + n + ", \"cmd\": \"" + cmd + "\"" + (args == null ? "" : ", \"args\": " + args) + "}\n");
        string r = Wait(x => x.StartsWith("{\"id\": " + n + ","), 8000, pump);
        return r == null ? new Dictionary<string, object>() : (Dictionary<string, object>)MiniJson.Parse(r);
    }
    public void Dispose() { try { s.Dispose(); } catch (Exception) { } }
}

static class OrderTest
{
    static int fails;
    static void Check(string n, bool ok) { Console.WriteLine((ok ? "  통과 " : "  실패 ") + n); if (!ok) fails++; }
    const BindingFlags Any = BindingFlags.Instance | BindingFlags.Static | BindingFlags.NonPublic | BindingFlags.Public;
    static object Get(object o, string f) { return o.GetType().GetField(f, Any).GetValue(o); }
    static void Pump(int ms) { DateTime end = DateTime.Now.AddMilliseconds(ms); do { Application.DoEvents(); Thread.Sleep(2); } while (DateTime.Now < end); }
    static bool Until(Func<bool> ok, int ms) { DateTime end = DateTime.Now.AddMilliseconds(ms); while (!ok()) { if (DateTime.Now > end) return false; Pump(5); } return true; }
    static bool Win { get { return Environment.OSVersion.Platform == PlatformID.Win32NT; } }

    static readonly string[] Changing = new string[] { "hidden.clear", "picture.add", "plan.save", "profile.delete", "profile.rename", "profile.save", "settings.save" };   // 6.11.0: 확인이 있어야 하는 것 (SetOrderTest)
    static TrayApp tray; static int port; static System.Windows.Forms.Timer timer;
    static readonly string[] ids = new string[] { "MON-A", "MON-B", "MON-C" };
    static FakeMoa Join() { return new FakeMoa(FakeMoa.Connect(port)); }
    static FakeMoa Join(string client) { FakeMoa m = Join(); if (!Ok(m.Ask("hello", "{\"client\": \"" + client + "\", \"client_version\": \"0.19.0\", \"protocol\": 1}", Pump))) Check(client + " 가 붙음", false); return m; }
    static bool Reply(string line) { return !line.StartsWith("{\"event\""); }   // 진동벨이 답 사이에 낄 수 있음
    static bool Ok(Dictionary<string, object> r) { return MiniJson.B(r, "ok", false); }
    static Dictionary<string, object> Res(Dictionary<string, object> r) { object v; return r.TryGetValue("result", out v) ? v as Dictionary<string, object> ?? new Dictionary<string, object>() : new Dictionary<string, object>(); }
    static string Code(Dictionary<string, object> r) { object v; if (!r.TryGetValue("error", out v)) return ""; return MiniJson.S((Dictionary<string, object>)v, "code", "") + (((Dictionary<string, object>)v).ContainsKey("reason") ? "/" + MiniJson.S((Dictionary<string, object>)v, "reason", "") : ""); }
    static string Holds() { List<string> l = new List<string>(); foreach (object o in MiniJson.L((Dictionary<string, object>)MiniJson.Parse(MiniJson.Write(tray.Status())), "holds")) { Dictionary<string, object> d = (Dictionary<string, object>)o; l.Add(MiniJson.S(d, "by", "") + ":" + MiniJson.S(d, "kind", "") + ":" + MiniJson.S(d, "monitor", "모두")); } return string.Join(" ", l.ToArray()); }
    static bool Paused { get { return MiniJson.B(tray.Status(), "paused", false); } }
    static string MenuText { get { typeof(TrayApp).GetMethod("FillPauseMenu", Any).Invoke(tray, null); return ((ToolStripMenuItem)Get(tray, "pauseMenu")).Text; } }
    static void Tick() { typeof(TrayApp).GetMethod("ReleaseGone", Any).Invoke(tray, null); typeof(TrayApp).GetMethod("ExpireHolds", Any).Invoke(tray, null); }
    static string LogText() { return File.Exists(AppInfo.LogPath) ? File.ReadAllText(AppInfo.LogPath) : ""; }

    [STAThread]
    static int Main(string[] args)
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        if (args.Length > 0 && args[0] == "--moa") return Child(int.Parse(args[1]));
        Thread dog = new Thread(delegate () { Thread.Sleep(180000); Console.WriteLine("  실패 3분 안에 안 끝남"); Environment.Exit(9); }); dog.IsBackground = true; dog.Start();
        string root = Path.GetFullPath(args.Length > 0 ? args[0] : "order-run"); if (Directory.Exists(root)) Directory.Delete(root, true);
        AppInfo.Dir = Path.Combine(root, "data"); Directory.CreateDirectory(AppInfo.Dir);
        // 시험기에서 진짜 프로그램이 켜져 있어도 섞이지 않게 통로 이름을 따로
        Environment.SetEnvironmentVariable("LOGNAME", "시험 order" + Process.GetCurrentProcess().Id);
        Application.EnableVisualStyles(); Theme.Init();
        string err = null; Application.ThreadException += delegate (object s, ThreadExceptionEventArgs e) { if (err == null) err = e.Exception.ToString(); };
        string tag = "ot" + Process.GetCurrentProcess().Id;
        tray = new TrayApp(tag + "o", tag + "n", tag + "x"); timer = (System.Windows.Forms.Timer)Get(tray, "timer");
        tray.MonitorIdsHandler = delegate { return ids; }; tray.IntervalHandler = delegate { return 3600; };
        tray.MonitorIntervalsHandler = delegate { List<KeyValuePair<string, int>> l = new List<KeyValuePair<string, int>>(); foreach (string i in ids) l.Add(new KeyValuePair<string, int>(i, 3600)); return l; };
        tray.PicksHandler = delegate { List<KeyValuePair<string, string[]>> l = new List<KeyValuePair<string, string[]>>(); for (int i = 1; i < 4; i++) l.Add(new KeyValuePair<string, string[]>(i + "번", i == 3 ? new string[0] : new string[] { "C:\\사진\\" + i + ".jpg" })); return l; };
        tray.MonitorStatusHandler = delegate { return Monitors(); };
        int next = 0, one = 0, back = 0; ManualResetEvent hold = new ManualResetEvent(true);
        tray.NextHandler = delegate { Interlocked.Increment(ref next); hold.WaitOne(10000); return true; }; tray.TickHandler = delegate { return true; };
        tray.MonitorHandler = delegate (int m) { one = m; return true; }; tray.BackHandler = delegate (int m) { back = m + 10; return true; };
        if (Win) tray.Desk.Start();
        else
        {
            TcpListener srv = new TcpListener(IPAddress.Loopback, 0); srv.Start(); port = ((IPEndPoint)srv.LocalEndpoint).Port;
            Thread at = new Thread(delegate () { while (true) { TcpClient c = srv.AcceptTcpClient(); c.NoDelay = true; tray.Desk.Attach(c.GetStream(), null); } }); at.IsBackground = true; at.Start();
        }
        tray.Reschedule();
        DateTime quietFrom = DateTime.Now; FakeMoa silent = Join();   // 붙기만 하고 말이 없는 상대 (끝에서 봄)

        Run("1) 이름", Names);
        Run("2) hello 와 주문 모양", Shape);
        Run("3) 모아가 멈춘 것은 모아만 풀기 (모든 모니터)", HoldAll);
        Run("4) 모니터 하나", HoldOne);
        Run("5) 시간을 정한 멈춤", Timed);
        Run("6) 연결이 끊긴 모아", Gone);
        Run("7) 화면 넘기기·사진·프로필·창", delegate
        {
            FakeMoa m = Join("moa");
            Check("다음 화면", Ok(m.Ask("wallpaper.next", null, Pump)) && Until(delegate { return next == 1 && !(bool)Get(tray, "busy"); }, 3000));
            Check("2번만 다음 화면 (번호·id)", Ok(m.Ask("wallpaper.next", "{\"monitor\": 2}", Pump)) && Until(delegate { return one == 2 && !(bool)Get(tray, "busy"); }, 3000) && Ok(m.Ask("wallpaper.next", "{\"monitor\": \"mon-c\"}", Pump)) && Until(delegate { return one == 3 && !(bool)Get(tray, "busy"); }, 3000));
            Check("앞 화면", Ok(m.Ask("wallpaper.prev", "{\"monitor\": 1}", Pump)) && Until(delegate { return back == 11 && !(bool)Get(tray, "busy"); }, 3000) && Ok(m.Ask("wallpaper.prev", "{}", Pump)) && Until(delegate { return back == 10 && !(bool)Get(tray, "busy"); }, 3000));
            hold.Reset(); m.Ask("wallpaper.next", null, Pump); Until(delegate { return next == 2; }, 3000);
            Check("바꾸는 중이면 busy", Code(m.Ask("wallpaper.next", null, Pump)) == "busy" && Code(m.Ask("wallpaper.prev", null, Pump)) == "busy"); hold.Set(); Until(delegate { return !(bool)Get(tray, "busy"); }, 3000);
            Check("즐겨찾기 켜고 끄기", Ok(m.Ask("photo.favorite", "{\"monitor\": 1}", Pump)) && PhotoPrefs.IsFavorite("C:\\사진\\1.jpg") && Ok(m.Ask("photo.favorite", "{\"monitor\": 1, \"on\": false}", Pump)) && !PhotoPrefs.IsFavorite("C:\\사진\\1.jpg"));
            one = 0; Check("다시 안 보기 → 그 모니터만 다음 사진", Ok(m.Ask("photo.hide", "{\"monitor\": 2}", Pump)) && PhotoPrefs.Hidden.Contains("C:\\사진\\2.jpg") && Until(delegate { return one == 2 && !(bool)Get(tray, "busy"); }, 3000));
            Check("사진이 없는 모니터·모니터를 안 적음", Code(m.Ask("photo.favorite", "{\"monitor\": 3}", Pump)) == "not_found" && Code(m.Ask("photo.hide", null, Pump)) == "bad_args" && Code(m.Ask("photo.favorite", "{\"monitor\": 1, \"on\": 1}", Pump)) == "bad_args");
            string e2; ConfigStore.Save(ConfigStore.Load()); Profiles.Save("게임 용", out e2); next = 0;
            Dictionary<string, object> pl = Res(m.Ask("profile.list", null, Pump));
            Check("프로필 목록·바꾸기", MiniJson.L(pl, "profiles").Contains("게임 용") && Ok(m.Ask("profile.apply", "{\"name\": \"게임 용\"}", Pump)) && Until(delegate { return next == 1 && !(bool)Get(tray, "busy"); }, 3000) && MiniJson.S(Res(m.Ask("profile.list", null, Pump)), "current", "") == "게임 용");
            Check("없는 프로필", Code(m.Ask("profile.apply", "{\"name\": \"없음\"}", Pump)) == "not_found" && Code(m.Ask("profile.apply", null, Pump)) == "bad_args");
            // 설정 창이 떠 있는 동안: 답이 바로 오고, 다른 주문도 되고, 프로필은 안 됨. 이 스레드가 그 창 안에 있으므로 보고 닫는 일은 타이머로
            Form dlg = null; bool closed = false; string got = null;
            tray.SettingsHandler = delegate { using (dlg = new Form()) { dlg.ShowInTaskbar = false; tray.ActiveSettings = dlg; try { dlg.ShowDialog(); } finally { tray.ActiveSettings = null; } } closed = true; };
            System.Windows.Forms.Timer look = new System.Windows.Forms.Timer(); look.Interval = 50; int step = 0; DateTime from = DateTime.Now;
            look.Tick += delegate
            {
                if (dlg == null || !dlg.Visible || closed) return;
                if (step == 0) { step = 1; m.Raw("{\"id\": 1, \"cmd\": \"wallpaper.dnd\"}\n{\"id\": 2, \"cmd\": \"profile.apply\", \"args\": {\"name\": \"게임 용\"}}\n{\"id\": 3, \"cmd\": \"hello\", \"args\": {\"client\": \"moa\"}}\n{\"id\": 4, \"cmd\": \"wallpaper.resume\"}\n"); return; }
                if (m.Count("\"id\": 4,") == 0 && (DateTime.Now - from).TotalSeconds < 6) return;
                got = m.Wait(x => x.StartsWith("{\"id\": 1,"), 0, delegate { }) + "\n" + m.Wait(x => x.StartsWith("{\"id\": 2,"), 0, delegate { }) + "\n" + m.Wait(x => x.StartsWith("{\"id\": 3,"), 0, delegate { }) + "\n" + m.Wait(x => x.StartsWith("{\"id\": 4,"), 0, delegate { });
                look.Stop(); dlg.Close();
            };
            look.Start();
            bool answered = Ok(m.Ask("window.settings", null, Pump)); Until(delegate { return closed; }, 8000); look.Dispose(); tray.SettingsHandler = null;
            string[] g = (got ?? "\n\n\n").Split('\n');
            Check("설정 창 열기: 답이 바로 오고 그동안 방해 금지·풀기도 됨", answered && closed && g[0].Contains("\"ok\": true") && g[3].Contains("\"released\": true"));
            Check("설정 창이 떠 있으면 프로필은 busy, hello 의 window 는 true", g[1].Contains("\"busy\"") && g[1].Contains("settings_open") && g[2].Contains("\"window\": true"));
            m.Dispose();
        });
        Run("8) 여러 연결·이상한 상대", Rough);
        if (Win) Run("9) 진짜 파이프", RealPipe);
        Run("10) 가짜 모아 프로그램을 강제로 끝내기", Killed);
        Run("11) 켜지자마자 멈추면 (6.10.1)", JustStarted);
        Run("12) 바뀌면 알려 주기 (6.10.1)", Told);

        Until(delegate { return silent.Ended; }, 12000 - (int)Math.Min(11000, (DateTime.Now - quietFrom).TotalMilliseconds));
        Check("hello 없이 말도 없는 연결은 10초 뒤 끊음", silent.Ended);
        FakeMoa last = Join("moa"); tray.Desk.Stop(); Check("프로그램이 끝날 때 연결을 끊음", Until(delegate { return last.Ended; }, 3000));
        Check("화면 스레드 오류 없음" + (err != null ? ": " + err : ""), err == null);
        foreach (string l in LogText().Split('\n')) if (l.Contains("모아") || l.Contains("오류") || l.Contains("연결")) Console.WriteLine("  | " + l.Trim());
        try { ((NotifyIcon)Get(tray, "icon")).Visible = false; } catch (Exception) { }
        Console.WriteLine(fails == 0 ? "모두 통과" : "실패 " + fails + "개");
        Environment.Exit(fails == 0 ? 0 : 1); return 0;
    }

    static void Run(string name, Action a)
    {
        Console.WriteLine(name); Stopwatch sw = Stopwatch.StartNew();
        try { a(); } catch (Exception ex) { Check("예외 없이 끝남 - " + ex, false); }
        tray.Resume(true); Console.WriteLine("  (" + sw.ElapsedMilliseconds + "ms)");
    }

    // 켠 뒤 첫 바꾸기(끄기 전 화면 이어서 보기)가 오기 전에 멈췄다가 풀면 바로 이어서 봄. 예전엔 다음 바꾸기 시각까지 멈춘 그림
    static void JustStarted()
    {
        int ticks = 0; DateTime? at = DateTime.MinValue; Func<DateTime?, ICollection<string>, bool> was = tray.TickHandler;
        tray.TickHandler = delegate (DateTime? a, ICollection<string> i) { at = a; Interlocked.Increment(ref ticks); return true; };
        Func<bool> idle = delegate { return !(bool)Get(tray, "busy"); }; Func<int, bool> first = delegate (int ms) { return Until(delegate { return ticks > 0; }, ms) && Until(idle, 2000); };
        FakeMoa m = Join("moa");
        tray.Start(1500); m.Ask("wallpaper.dnd", null, Pump); Pump(2300); bool none = ticks == 0; m.Ask("wallpaper.resume", null, Pump);
        bool soon = first(1500); Pump(400);
        Check("모아가 멈췄다가 풀면 바로 이어서 봄 (멈춘 동안 " + (none ? 0 : ticks) + "번, 푼 뒤 " + ticks + "번)", none && soon && ticks == 1 && at == null);
        Check("그다음부터는 평소 시간표대로 (" + timer.Interval / 1000 + "초 뒤)", timer.Enabled && timer.Interval > 60000);
        m.Ask("wallpaper.dnd", null, Pump); m.Ask("wallpaper.resume", null, Pump); Pump(700); Check("나중에 멈췄다 풀 때는 전과 같음 (바로 안 바꿈)", ticks == 1 && timer.Interval > 60000);

        ticks = 0; tray.Start(1500); tray.Pause(0, true); Pump(2000); tray.Resume(true); Check("내가 멈췄다가 풀어도 같음", first(1500));
        ticks = 0; tray.Start(1500); tray.Pause(0, false); m.Ask("wallpaper.dnd", null, Pump); m.Ask("wallpaper.resume", null, Pump); Pump(2000); bool mine = ticks == 0; tray.Resume(true); Check("모아가 풀어도 내 멈춤이 남아 있으면 그대로, 내가 풀면 이어서 봄", mine && first(1500));
        ticks = 0; tray.Start(1500); m.Ask("wallpaper.dnd", "{\"minutes\": 5}", Pump); Pump(1800); mine = ticks == 0; Hurry("moa"); Tick(); Check("모아가 정한 시간이 끝나도 이어서 봄", mine && first(1500));
        ticks = 0; int nx = 0; Func<bool> nh = tray.NextHandler; tray.NextHandler = delegate { Interlocked.Increment(ref nx); return true; };
        tray.Start(1500); m.Ask("wallpaper.dnd", null, Pump); m.Ask("wallpaper.next", null, Pump); Until(delegate { return nx == 1; }, 2000); Until(idle, 2000); m.Ask("wallpaper.resume", null, Pump); Pump(900);
        Check("멈춘 동안 다음 화면으로 넘겼으면 풀 때 또 하지 않음", ticks == 0 && nx == 1 && timer.Interval > 60000); tray.NextHandler = nh;
        ticks = 0; tray.Start(300); Check("안 멈추면 전과 같음", first(1500) && at == null); Pump(300); Check("한 번만", ticks == 1);
        tray.TickHandler = was; m.Dispose();
    }

    static string StatusText() { try { return File.ReadAllText(StatusFile.Path_); } catch (Exception) { return ""; } }

    // 간격을 고쳐 저장했을 때 · 멈춘 동안 프로필이 바뀌었을 때도 진동벨이 가고 status.json 이 새 것
    static void Told()
    {
        const string bell = "{\"event\": \"changed\", \"what\": \"status\"}"; Func<int> ih = tray.IntervalHandler; Func<List<KeyValuePair<string, int>>> mh = tray.MonitorIntervalsHandler; Action ap = tray.AfterProfile;
        FakeMoa m = Join("moa"); Pump(700); m.Forget();
        tray.IntervalHandler = delegate { return 7200; }; tray.MonitorIntervalsHandler = delegate { List<KeyValuePair<string, int>> l = new List<KeyValuePair<string, int>>(); foreach (string i in ids) l.Add(new KeyValuePair<string, int>(i, 7200)); return l; };
        tray.Reschedule();   // 설정 창 '저장'이 부르는 것
        bool rang = m.Wait(x => x == bell, 2000, Pump) != null; string st = StatusText();
        Check("간격을 고쳐 저장하면 알려 주고 status.json 도 새 간격", rang && st.Contains("\"intervalSeconds\": 7200"));
        string e2; ConfigStore.Save(ConfigStore.Load()); Profiles.Save("밤 용", out e2); tray.AfterProfile = delegate { tray.Reschedule(); };
        tray.Pause(0, true); Pump(700); m.Forget();
        bool ok = tray.ApplyProfile("밤 용", false);   // 멈춘 동안 예약이 부르는 것
        rang = m.Wait(x => x == bell, 2000, Pump) != null; st = StatusText();
        Check("멈춘 동안 프로필이 바뀌어도 알려 주고 status.json 도 새 프로필", ok && rang && st.Contains("\"profile\": \"밤 용\"") && Quiet.Hold && !timer.Enabled);
        Pump(500); Check("한 번 바뀌면 진동벨도 한 번", m.Count(bell) == 0);
        tray.Resume(true); tray.IntervalHandler = ih; tray.MonitorIntervalsHandler = mh; tray.AfterProfile = ap; tray.Reschedule(); m.Dispose();
    }

    static List<Dictionary<string, object>> Monitors()
    {
        List<Dictionary<string, object>> l = new List<Dictionary<string, object>>();
        for (int i = 0; i < 3; i++)
        {
            Dictionary<string, object> d = new Dictionary<string, object>(); d["index"] = i + 1; d["id"] = ids[i]; d["width"] = 1920; d["height"] = 1080; d["x"] = i * 1920; d["y"] = 0;
            MonitorHold.Entry h = MonitorHold.Of(ids[i]); d["held"] = h == null ? null : h.Dnd ? "dnd" : "pause"; d["heldBy"] = h == null ? null : h.Owner == MonitorHold.Me ? "user" : h.Owner; l.Add(d);
        }
        return l;
    }

    static void Names()
    {
        Dictionary<string, string> e = new Dictionary<string, string>(); Func<string, string> env = delegate (string k) { string v; return e.TryGetValue(k, out v) ? v : null; };
        e["USERNAME"] = "hong"; Check("보통은 USERNAME", OrderDesk.UserPart(env) == "hong");
        e["LNAME"] = "c"; e["USER"] = "b"; Check("USER 가 LNAME 보다 먼저", OrderDesk.UserPart(env) == "b"); e["LOGNAME"] = "a"; Check("LOGNAME 이 가장 먼저", OrderDesk.UserPart(env) == "a");
        e.Clear(); e["USERNAME"] = "김 대호.PC-1_x"; Check("다른 글자는 _ (" + OrderDesk.UserPart(env) + ")", OrderDesk.UserPart(env) == "_____PC-1_x");
        Check("통로 이름", OrderDesk.PipeName.StartsWith("WallpaperChanger-main-___order"));
        Check("이/가", OrderDesk.WithGa("모아") == "모아가" && OrderDesk.WithGa("비서봇") == "비서봇이" && OrderDesk.WithGa("aihub") == "aihub가");
    }

    static void Shape()
    {
        FakeMoa m = Join();
        Check("hello 전에는 멈출 수 없음", Code(m.Ask("wallpaper.dnd", null, Pump)) == "bad_args" && Code(m.Ask("wallpaper.resume", null, Pump)) == "bad_args" && Holds() == "");
        Check("hello 전에도 상태는 볼 수 있음", MiniJson.S(Res(m.Ask("wallpaper.status", null, Pump)), "format", "") == "wallpaper-status");
        Check("hello 에 이름표가 없거나 user 면 안 됨", Code(m.Ask("hello", null, Pump)) == "bad_args" && Code(m.Ask("hello", "{\"client\": \"  \"}", Pump)) == "bad_args" && Code(m.Ask("hello", "{\"client\": \"User\"}", Pump)) == "bad_args");
        Dictionary<string, object> h = Res(m.Ask("hello", "{\"client\": \"moa\", \"client_version\": \"0.19.0\", \"protocol\": 1, \"모르는 것\": [1, {\"a\": null}]}", Pump));
        string ver = typeof(TrayApp).Assembly.GetName().Version.ToString(3);
        Check("hello 답 (" + MiniJson.S(h, "name", "") + " " + MiniJson.S(h, "version", "") + ")", MiniJson.S(h, "app", "") == "WallpaperChanger" && MiniJson.S(h, "name", "") == "바탕화면 변경기" && MiniJson.S(h, "version", "") == ver && MiniJson.S(h, "protocol", "") == "1" && !MiniJson.B(h, "window", true) && MiniJson.S(h, "pid", "") == Process.GetCurrentProcess().Id.ToString());
        List<string> cmds = new List<string>(); bool shape = true;
        foreach (object o in MiniJson.L(h, "menu")) { Dictionary<string, object> d = (Dictionary<string, object>)o; cmds.Add(MiniJson.S(d, "cmd", "")); shape &= MiniJson.S(d, "title", "").Length > 0 && !MiniJson.B(d, "long", true) && MiniJson.S(d, "changes", "") == (Array.IndexOf(Changing, MiniJson.S(d, "cmd", "")) >= 0 ? "system" : "none"); }
        Check("메뉴판: " + string.Join(" ", cmds.ToArray()), shape && string.Join(" ", cmds.ToArray()) == "effect.preview file.open hidden.clear photo.favorite photo.hide picture.add ping plan.save profile.apply profile.delete profile.list profile.rename profile.save settings.get settings.preview settings.probe settings.save wallpaper.dnd wallpaper.next wallpaper.pause wallpaper.prev wallpaper.resume wallpaper.status window.player window.settings");
        Func<string, string> raw = delegate (string s) { m.Forget(); m.Raw(s + "\n"); return m.Wait(Reply, 5000, Pump) ?? "(답 없음)"; };
        Check("id 를 그대로 (큰 수·글자·없음)", raw("{\"id\": 9007199254740991, \"cmd\": \"ping\"}").StartsWith("{\"id\": 9007199254740991, \"ok\": true, \"result\": ") && raw("{\"id\": \"가\\\"1\", \"cmd\": \"ping\"}").StartsWith("{\"id\": \"가\\\"1\", \"ok\": true") && raw("{\"cmd\": \"ping\"}").StartsWith("{\"id\": null, \"ok\": true"));
        Check("없는 주문", raw("{\"id\": 5, \"cmd\": \"exit\"}").StartsWith("{\"id\": 5, \"ok\": false, \"error\": {\"code\": \"unknown_cmd\""));
        Check("깨진 주문들은 bad_args, 연결은 그대로", raw("{\"id\": 6, \"cmd\": ").Contains("bad_args") && raw("{\"id\": 6}").StartsWith("{\"id\": 6, \"ok\": false, \"error\": {\"code\": \"bad_args\"") && raw("{\"id\": 6, \"cmd\": \"ping\", \"args\": [1]}").Contains("bad_args") && raw("{\"id\": 6, \"cmd\": 3}").Contains("bad_args") && raw("{\"id\":6,\"cmd\":\"ping\",\"args\":" + new string('[', 200000)).Contains("bad_args") && raw("{\"id\": 7, \"cmd\": \"ping\"}").Contains("pong"));
        Check("모니터·시간을 잘못 적음", Code(m.Ask("wallpaper.dnd", "{\"monitor\": 9}", Pump)) == "not_found" && Code(m.Ask("wallpaper.dnd", "{\"monitor\": 0}", Pump)) == "bad_args" && Code(m.Ask("wallpaper.dnd", "{\"monitor\": 1.5}", Pump)) == "bad_args" && Code(m.Ask("wallpaper.dnd", "{\"monitor\": \"없음\"}", Pump)) == "not_found" && Code(m.Ask("wallpaper.dnd", "{\"monitor\": true}", Pump)) == "bad_args"
            && Code(m.Ask("wallpaper.pause", "{\"minutes\": 0}", Pump)) == "bad_args" && Code(m.Ask("wallpaper.pause", "{\"minutes\": \"30\"}", Pump)) == "bad_args" && Code(m.Ask("wallpaper.pause", "{\"minutes\": 10081}", Pump)) == "bad_args" && Holds() == "");
        // 한 번에 몰아서·쪼개서·윈도우 줄 끝·빈 줄
        m.Forget(); m.Raw("{\"id\": 11, \"cmd\": \"ping\"}\r\n\r\n\n{\"id\": 12, \"cmd\": \"ping\"}\n{\"id\": 13, \"cm"); Pump(60); m.Raw("d\": \"pi"); Pump(30); m.Raw("ng\"}\n");
        Check("몰아서·쪼개서 보내도 차례대로", (m.Wait(Reply, 3000, Pump) ?? "").StartsWith("{\"id\": 11,") && (m.Wait(Reply, 3000, Pump) ?? "").StartsWith("{\"id\": 12,") && (m.Wait(Reply, 3000, Pump) ?? "").StartsWith("{\"id\": 13,"));
        Check("hello 한 뒤에는 옛 명령을 보내도 안 끊김", raw("ping") == "{\"ok\": true,\"message\": \"pong\"}" && raw("{\"id\": 8, \"cmd\": \"ping\"}").Contains("pong"));
        FakeMoa old = Join(); old.Raw("dnd on 30 mon=1\n"); string or = old.Wait(Reply, 4000, Pump) ?? "";
        Check("새 통로에도 옛 한 줄 명령, 답하고 끊음: " + or, or.StartsWith("{\"ok\": true,\"message\": \"1번 모니터 방해 금지 (") && Until(delegate { return old.Ended; }, 3000) && Holds() == "user:dnd:1");
        tray.Resume(true); m.Dispose();
    }

    static void HoldAll()
    {
        FakeMoa m = Join("moa"); tray.Reschedule();
        Dictionary<string, object> r = Res(m.Ask("wallpaper.dnd", null, Pump));
        Check("모아 방해 금지: 움직임까지 멈춤", Quiet.Hold && !timer.Enabled && Paused && MiniJson.B(r, "paused", false) && MiniJson.B(r, "dnd", false) && Holds() == "moa:dnd:모두");
        Check("메뉴·아이콘에 누가 멈췄는지: " + MenuText + " / " + ((NotifyIcon)Get(tray, "icon")).Text, MenuText == "방해 금지 중 (모아가 풀 때까지)" && ((NotifyIcon)Get(tray, "icon")).Text.Contains("(방해 금지 · 모아)") && ((IPlayerHost)tray).PlayerHeldBy == "모아" && ((IPlayerHost)tray).PlayerDnd);
        Check("진동벨이 옴", m.Wait(x => x == "{\"event\": \"changed\", \"what\": \"status\"}", 3000, Pump) != null);
        r = Res(m.Ask("wallpaper.resume", null, Pump));
        Check("모아가 풀면 다시 움직임", !Quiet.Hold && timer.Enabled && !Paused && MiniJson.B(r, "released", false) && !MiniJson.B(r, "paused", true) && Holds() == "");
        r = Res(m.Ask("wallpaper.resume", null, Pump)); Check("풀 것이 없으면 released: false", r.ContainsKey("released") && !MiniJson.B(r, "released", true));

        tray.Pause(0, false); m.Ask("wallpaper.dnd", null, Pump); bool both = Quiet.Hold && Holds() == "user:pause:모두 moa:dnd:모두" && MenuText == "방해 금지 중 (모아가 풀 때까지)";
        r = Res(m.Ask("wallpaper.resume", null, Pump));
        Check("내가 '사진 바꾸기만 멈춤' → 모아 방해 금지 → 모아가 풂: 내 멈춤은 그대로, 움직임은 다시", both && !Quiet.Hold && !timer.Enabled && Holds() == "user:pause:모두" && MenuText == "멈춤 중 (다시 켤 때까지)" && MiniJson.B(r, "released", false) && MiniJson.B(r, "paused", false));
        tray.Resume(true); tray.Pause(0, true); m.Ask("wallpaper.pause", null, Pump); m.Ask("wallpaper.resume", null, Pump);
        Check("내 방해 금지는 모아가 못 풂", Quiet.Hold && !timer.Enabled && Holds() == "user:dnd:모두"); tray.Resume(true);

        m.Ask("wallpaper.dnd", null, Pump); tray.Pause(0, false); tray.Resume(true);
        Check("내가 '모두 다시 시작'을 누르면 모아 것까지", !Quiet.Hold && timer.Enabled && Holds() == "");
        m.Ask("wallpaper.dnd", null, Pump); ((IPlayerHost)tray).PlayerToggleMotion(0); bool a1 = Holds() == "" && !Quiet.Hold && timer.Enabled;
        m.Ask("wallpaper.pause", null, Pump); ((IPlayerHost)tray).PlayerTogglePause(0); bool a2 = Holds() == "" && timer.Enabled;
        m.Ask("wallpaper.dnd", null, Pump); string or = tray.Command("resume"); bool a3 = Holds() == "" && or == "{\"ok\": true,\"message\": \"다시 시작\"}";
        Check("플레이어의 모두 멈춤·⏯·옛 명령 resume 으로 풀어도", a1 && a2 && a3);
        m.Ask("wallpaper.pause", null, Pump); ((IPlayerHost)tray).PlayerToggleMotion(0);
        Check("모아가 사진만 멈췄을 때 내가 '모두 멈춤'을 누르면 내 방해 금지가 더해짐", Quiet.Hold && Holds() == "user:dnd:모두 moa:pause:모두"); m.Ask("wallpaper.resume", null, Pump);
        Check("그 뒤 모아가 풀어도 내 것은 그대로", Quiet.Hold && Holds() == "user:dnd:모두"); tray.Resume(true);
        m.Ask("wallpaper.dnd", null, Pump); m.Ask("wallpaper.pause", null, Pump); Check("모아가 방해 금지 → 사진만으로 바꾸면 움직임은 다시", !Quiet.Hold && Holds() == "moa:pause:모두"); m.Ask("wallpaper.resume", null, Pump);

        FakeMoa b = Join("aihub"); m.Ask("wallpaper.dnd", null, Pump); b.Ask("wallpaper.dnd", null, Pump); m.Ask("wallpaper.resume", null, Pump); bool still = Quiet.Hold && Holds() == "aihub:dnd:모두";
        b.Ask("wallpaper.resume", null, Pump); Check("두 프로그램이 멈추면 둘 다 풀어야 다시", still && !Quiet.Hold && timer.Enabled && Holds() == ""); b.Dispose(); m.Dispose();
    }

    static void HoldOne()
    {
        FakeMoa m = Join("moa");
        Dictionary<string, object> r = Res(m.Ask("wallpaper.dnd", "{\"monitor\": 2}", Pump));
        Check("2번만: 2번 움직임만 멈춤", MonitorHold.MotionHeld("MON-B") && !MonitorHold.PhotoHeld("MON-A") && !Quiet.Hold && timer.Enabled && !MiniJson.B(r, "paused", true) && Holds() == "moa:dnd:2" && MenuText == "멈춤 (2번 모니터)" && MonitorHold.Describe("MON-B") == "방해 금지 (모아가 풀 때까지)");
        tray.PauseMonitor(2, 0, false); tray.PauseMonitor(1, 0, true); m.Ask("wallpaper.resume", "{\"monitor\": 2}", Pump);
        Check("내가 멈춘 1·2번은 그대로 (2번은 사진만)", MonitorHold.PhotoHeld("MON-B") && !MonitorHold.MotionHeld("MON-B") && MonitorHold.MotionHeld("MON-A") && Holds() == "user:pause:2 user:dnd:1"); tray.Resume(true);
        m.Ask("wallpaper.dnd", "{\"monitor\": 2}", Pump); tray.ResumeMonitor(2, true); Check("내가 2번을 다시 시작하면 모아 것도 풀림", Holds() == "");
        m.Ask("wallpaper.dnd", "{\"monitor\": \"MON-C\"}", Pump); m.Ask("wallpaper.dnd", null, Pump); m.Ask("wallpaper.resume", "{\"monitor\": 3}", Pump); bool a = Holds() == "moa:dnd:모두" && Quiet.Hold;
        m.Ask("wallpaper.pause", "{\"monitor\": 3}", Pump); m.Ask("wallpaper.resume", null, Pump); Check("모니터를 적으면 그것만, 안 적으면 모아 것 전부", a && Holds() == "" && !Quiet.Hold);
        m.Ask("wallpaper.dnd", "{\"monitor\": 1}", Pump);
        using (PlayerForm pf = new PlayerForm(tray)) { object v = Get(pf, "view"); v.GetType().GetMethod("Refresh", new Type[] { typeof(bool) }).Invoke(v, new object[] { true }); v.GetType().GetField("selected", Any).SetValue(v, 1); object[] o = new object[3]; v.GetType().GetMethod("Describe", Any).Invoke(v, o); Check("플레이어 글: " + o[2], (o[2] as string).Contains("이 모니터 방해 금지 (모아)")); }
        m.Ask("wallpaper.resume", null, Pump); m.Dispose();
    }

    static void Hurry(string owner) { foreach (MonitorHold.Entry e in MonitorHold.List()) if (e.Owner == owner && e.Until != DateTime.MaxValue) e.Until = DateTime.Now.AddSeconds(-1); }

    static void Timed()
    {
        FakeMoa m = Join("moa");
        m.Ask("wallpaper.dnd", "{\"minutes\": 30}", Pump); bool text = MenuText.StartsWith("방해 금지 중 (모아 · ") && MenuText.EndsWith("까지)"); Tick(); bool stay = Quiet.Hold; Hurry("moa"); Tick();
        Check("모아가 정한 시간이 끝나면 다시 움직임", text && stay && !Quiet.Hold && timer.Enabled && Holds() == "");
        tray.Pause(30, true); m.Ask("wallpaper.dnd", null, Pump); tray.Resume(false); Check("내 시간이 끝나도 모아가 멈춘 것은 그대로", Quiet.Hold && !timer.Enabled && Holds() == "moa:dnd:모두");
        m.Ask("wallpaper.dnd", "{\"minutes\": 5}", Pump); tray.Pause(0, false); Hurry("moa"); Tick(); Check("모아 시간이 끝나도 내 멈춤은 그대로 (움직임은 다시)", !Quiet.Hold && !timer.Enabled && Holds() == "user:pause:모두"); tray.Resume(true);
        m.Ask("wallpaper.pause", "{\"monitor\": 1, \"minutes\": 5}", Pump); tray.PauseMonitor(1, 0, false); Hurry("moa"); Tick(); Check("모니터 하나도 같음", Holds() == "user:pause:1");
        tray.Resume(true); m.Dispose();
    }

    static void Gone()
    {
        TrayApp.GoneLimitSec = 1.5;
        FakeMoa m = Join("moa"), m2 = Join("moa"); m.Ask("wallpaper.dnd", null, Pump); m.Ask("wallpaper.pause", "{\"monitor\": 2}", Pump); tray.PauseMonitor(3, 0, false);
        m.Dispose(); Pump(2200); Tick(); Check("모아 연결이 하나라도 남아 있으면 그대로", Quiet.Hold && Holds() == "moa:dnd:모두 moa:pause:2 user:pause:3");
        m2.Dispose(); Pump(400); Tick(); bool early = Quiet.Hold; m = Join("moa"); Pump(1700); Tick(); Check("끊겼다가 바로 다시 붙으면 그대로", early && Quiet.Hold);
        m.Dispose(); Pump(400); Tick(); early = Quiet.Hold; Pump(1700); Tick(); Check("끊긴 채로 있으면 모아가 건 것만 풀림", early && !Quiet.Hold && timer.Enabled && Holds() == "user:pause:3"); tray.Resume(true);
        m = Join("moa"); m.Ask("wallpaper.dnd", "{\"minutes\": 30}", Pump); m.Dispose(); Pump(2100); Tick(); Check("시간을 정한 것은 끊겨도 그 시간까지", Quiet.Hold && Holds() == "moa:dnd:모두"); tray.Resume(true);
        TrayApp.GoneLimitSec = 30;
    }

    static void Rough()
    {
        List<FakeMoa> many = new List<FakeMoa>(); bool all = true; for (int i = 0; i < 12; i++) many.Add(Join("moa"));
        for (int k = 0; k < 5; k++) foreach (FakeMoa f in many) all &= Ok(f.Ask("wallpaper.status", null, Pump)); Check("열두 연결이 함께 물어도 모두 답", all);
        foreach (FakeMoa f in many) f.Forget(); tray.WriteStatusSoon(); Check("진동벨은 hello 한 연결 모두에", Until(delegate { foreach (FakeMoa f in many) if (f.Count("\"changed\"") != 1) return false; return true; }, 3000));
        FakeMoa anon = Join(); Ok(anon.Ask("ping", null, Pump)); anon.Forget(); tray.WriteStatusSoon(); Pump(700); Check("hello 를 안 하면 진동벨도 없음", anon.Count("event") == 0); anon.Dispose();
        foreach (FakeMoa f in many) f.Dispose();
        // 답을 안 읽어 가는 상대: 화면 스레드가 기다리지 않아야 함
        FakeMoa deaf = new FakeMoa(FakeMoa.Connect(port), false); deaf.Raw("{\"id\": 1, \"cmd\": \"hello\", \"args\": {\"client\": \"deaf\"}}\n"); Until(delegate { return tray.Desk.GoneSeconds("deaf") == 0; }, 3000);
        string big = new string('가', 100000); Stopwatch sw = Stopwatch.StartNew(); long worst = 0; for (int i = 0; i < 400; i++) { long t0 = sw.ElapsedMilliseconds; tray.Desk.Changed(big); worst = Math.Max(worst, sw.ElapsedMilliseconds - t0); }
        Check("안 읽어 가는 상대가 있어도 안 기다림 (가장 길 때 " + worst + "ms)", worst < 300); Check("그런 상대는 끊음", Until(delegate { return tray.Desk.GoneSeconds("deaf") > 0; }, 9000)); deaf.Dispose();
        FakeMoa lng = Join("moa"); lng.Forget(); string chunk = new string('x', 65536); try { for (int i = 0; i < 18; i++) lng.Raw(chunk); } catch (Exception) { }
        string lr = lng.Wait(x => x.Contains("bad_args"), 5000, Pump); Check("1MB 넘는 줄은 거절하고 끊음", lr != null && Until(delegate { return lng.Ended; }, 7000)); lng.Dispose();
        FakeMoa m = Join("moa"); Check("그 뒤에도 주문을 받음", Ok(m.Ask("ping", null, Pump))); m.Dispose();
    }

    static void RealPipe()
    {
        ControlPipe.Start(delegate (string line) { return tray.CommandFromOtherThread(line); });
        FakeMoa m = Join("moa"); m.Ask("wallpaper.dnd", null, Pump); string r = null; Thread t = new Thread(delegate () { r = ControlPipe.Send("status", 4000); }); t.IsBackground = true; t.Start(); Until(delegate { return r != null; }, 6000);
        Check("모아가 붙어 있어도 옛 통로가 답함 (지금 상태에 모아가 보임)", r != null && r.Contains("\"by\": \"moa\"") && r.Contains("\"paused\": true")); m.Ask("wallpaper.resume", null, Pump); m.Dispose();
        using (NamedPipeClientStream p = (NamedPipeClientStream)FakeMoa.Connect(0))
        {
            List<string> who = new List<string>(); string me = WindowsIdentity.GetCurrent().User.Value;
            foreach (PipeAccessRule a in p.GetAccessControl().GetAccessRules(true, true, typeof(SecurityIdentifier))) who.Add((a.AccessControlType == AccessControlType.Allow ? "+" : "-") + (a.IdentityReference.Value == me ? "나" : a.IdentityReference.Value));
            who.Sort(); Check("권한: 나만 되고 네트워크는 안 됨 (" + string.Join(" ", who.ToArray()) + ")", who.Count == 2 && who.Contains("+나") && who.Contains("-S-1-5-2"));
        }
        bool all = true; for (int i = 0; i < 60; i++) { FakeMoa f = Join("moa"); all &= Ok(f.Ask("ping", null, Pump)); f.Dispose(); } Check("붙었다 끊기를 60번", all);
        ControlPipe.Stop();
    }

    // 이 시험 프로그램을 하나 더 켜서 모아처럼 멈추게 한 뒤, 작업 관리자의 '작업 끝내기'처럼 끝냄
    static void Killed()
    {
        TrayApp.GoneLimitSec = 1.5; string me = typeof(OrderTest).Assembly.Location;
        ProcessStartInfo si = Win ? new ProcessStartInfo(me, "--moa 0") : new ProcessStartInfo("mono", "\"" + me + "\" --moa " + port); si.UseShellExecute = false;
        using (Process p = Process.Start(si))
        {
            Check("다른 프로그램이 멈춤", Until(delegate { return Quiet.Hold; }, 20000) && Holds() == "moa:dnd:모두"); Pump(2200); Tick(); bool alive = Quiet.Hold && !p.HasExited;
            p.Kill(); p.WaitForExit(5000); Pump(300); Tick(); bool early = Quiet.Hold; Pump(2000); Tick();
            Check("켜져 있는 동안은 그대로, 강제로 끝내면 잠시 뒤 저절로 풀림", alive && early && !Quiet.Hold && timer.Enabled && LogText().Contains("모아 연결이 끊겨서 다시 시작"));
        }
        TrayApp.GoneLimitSec = 30;
    }

    static int Child(int prt)
    {
        FakeMoa m = new FakeMoa(FakeMoa.Connect(prt)); m.Ask("hello", "{\"client\": \"moa\", \"client_version\": \"0.19.0\", \"protocol\": 1}", Thread.Sleep); m.Ask("wallpaper.dnd", null, Thread.Sleep); Thread.Sleep(60000); return 0;
    }
}
