// 6.11.0 (전환 효과는 6.12.0): 모아 안의 설정 화면이 하는 주문 — 진짜 AppController·TrayApp 에 가짜 모아를 붙여서 (모니터만 가짜)
//  꼭 볼 것: 화면에 없는 값(꾸미기)이 그대로 남는지, 설정 창에서 저장한 것과 파일이 같은지, 바뀐 뒤에 옛 값으로 덮지 않는지
// 빌드: csc /r:WallpaperChanger2.exe /r:System.Drawing.dll /r:System.Windows.Forms.dll /r:System.Core.dll SetOrderTest.cs   실행: SetOrderTest.exe <작업 폴더>
using System; using System.Collections.Generic; using System.Diagnostics; using System.Drawing; using System.Drawing.Imaging; using System.IO; using System.IO.Pipes; using System.Net; using System.Net.Sockets;
using System.Reflection; using System.Text; using System.Threading; using System.Windows.Forms; using WallpaperChanger;

class ThreeMonitors : IWallpaperTarget
{
    public int Count = 3;
    public MonitorInfo[] GetMonitors()
    {
        MonitorInfo[] all = new MonitorInfo[Count];
        for (int i = 0; i < Count; i++) { MonitorInfo m = new MonitorInfo(); m.Index = i + 1; m.Id = "MON-" + (char)('A' + i); m.X = i * 2560; m.Width = i == 2 ? 1440 : 2560; m.Height = i == 2 ? 2560 : 1440; all[i] = m; }
        return all;
    }
    public void SetWallpaper(string id, string path) { }
}

static class SetOrderTest
{
    const BindingFlags Any = BindingFlags.Instance | BindingFlags.Static | BindingFlags.NonPublic | BindingFlags.Public;
    static int fails, port, id = 10; static TrayApp tray; static AppController app; static Stream s; static ThreeMonitors mons = new ThreeMonitors();
    static readonly List<string> lines = new List<string>();
    static void Check(string n, bool ok) { Console.WriteLine((ok ? "  통과 " : "  실패 ") + n); if (!ok) fails++; }
    static object Get(object o, string f) { return o.GetType().GetField(f, Any).GetValue(o); }
    static void Pump(int ms) { DateTime end = DateTime.Now.AddMilliseconds(ms); do { Application.DoEvents(); Thread.Sleep(2); } while (DateTime.Now < end); }
    static bool Until(Func<bool> ok, int ms) { DateTime end = DateTime.Now.AddMilliseconds(ms); while (!ok()) { if (DateTime.Now > end) return false; Pump(5); } return true; }
    static bool Win { get { return Environment.OSVersion.Platform == PlatformID.Win32NT; } }

    static void Read()
    {
        byte[] b = new byte[65536]; MemoryStream m = new MemoryStream();
        try { while (true) { int n = s.ReadAsync(b, 0, b.Length).Result; if (n <= 0) return; for (int i = 0; i < n; i++) if (b[i] == 10) { lock (lines) lines.Add(Encoding.UTF8.GetString(m.ToArray())); m.SetLength(0); } else m.WriteByte(b[i]); } }
        catch (Exception) { }
    }
    static void Raw(string text) { byte[] b = new UTF8Encoding(false).GetBytes(text); s.WriteAsync(b, 0, b.Length).Wait(5000); }
    static string Take(string start, int ms) { string r = null; Until(delegate { lock (lines) { int i = lines.FindIndex(x => x.StartsWith(start)); if (i < 0) return false; r = lines[i]; lines.RemoveAt(i); return true; } }, ms); return r; }
    static Dictionary<string, object> Ask(string cmd, Dictionary<string, object> args)
    {
        int n = ++id; Raw("{\"id\": " + n + ", \"cmd\": \"" + cmd + "\", \"args\": " + ControlPipe.Compact(args ?? new Dictionary<string, object>()) + "}\n");
        string r = Take("{\"id\": " + n + ",", 20000); return r == null ? new Dictionary<string, object>() : (Dictionary<string, object>)MiniJson.Parse(r);
    }
    static Dictionary<string, object> D(params object[] kv) { Dictionary<string, object> d = new Dictionary<string, object>(); for (int i = 0; i < kv.Length; i += 2) d[(string)kv[i]] = kv[i + 1]; return d; }
    static Dictionary<string, object> Yes(params object[] kv) { Dictionary<string, object> d = D(kv); d["confirmed"] = true; return d; }
    static bool Ok(Dictionary<string, object> r) { return MiniJson.B(r, "ok", false); }
    static Dictionary<string, object> Sub(Dictionary<string, object> r, string k) { object v; return r.TryGetValue(k, out v) ? v as Dictionary<string, object> ?? new Dictionary<string, object>() : new Dictionary<string, object>(); }
    static Dictionary<string, object> Res(Dictionary<string, object> r) { return Sub(r, "result"); }
    static string Code(Dictionary<string, object> r) { Dictionary<string, object> e = Sub(r, "error"); string w = MiniJson.S(e, "reason", ""); return MiniJson.S(e, "code", "") + (w.Length > 0 ? "/" + w : ""); }
    static Dictionary<string, object> Now() { return Res(Ask("settings.get", null)); }
    static Dictionary<string, object> Save(Dictionary<string, object> set, string rev, string from) { return Ask("settings.save", Yes("rev", rev, "base", from, "settings", set)); }
    static string Rev() { return MiniJson.S(Now(), "rev", ""); }
    static Dictionary<string, object> Mon(Dictionary<string, object> now, int i) { return (Dictionary<string, object>)MiniJson.L(Sub(now, "settings"), "monitors")[i]; }
    static string FileText() { return File.ReadAllText(AppInfo.SettingsPath, Encoding.UTF8); }
    static string LogText() { return File.Exists(AppInfo.LogPath) ? File.ReadAllText(AppInfo.LogPath) : ""; }

    [STAThread]
    static int Main(string[] args)
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        Thread dog = new Thread(delegate () { Thread.Sleep(180000); Console.WriteLine("  실패 3분 안에 안 끝남"); Environment.Exit(9); }); dog.IsBackground = true; dog.Start();
        string root = Path.GetFullPath(args.Length > 0 ? args[0] : "setorder-run"); if (Directory.Exists(root)) Directory.Delete(root, true);
        AppInfo.Dir = Path.Combine(root, "data"); Directory.CreateDirectory(AppInfo.Dir);
        Environment.SetEnvironmentVariable("LOGNAME", "시험 set" + Process.GetCurrentProcess().Id);
        Application.EnableVisualStyles(); Theme.Init();
        string err = null; Application.ThreadException += delegate (object o, ThreadExceptionEventArgs e) { if (err == null) err = e.Exception.ToString(); };

        string pics = Path.Combine(root, "사진"), tall = Path.Combine(root, "세로 사진"); Pics(pics, 5, 400, 300); Pics(tall, 3, 300, 400);
        StoredConfig first = ConfigStore.Load(); first.SameForAll = false; first.IntervalSeconds = 600; first.Flow = "Left";
        for (int i = 0; i < 3; i++)
        {
            MonitorSetting m = MonitorSetting.CreateDefault(); m.Id = "MON-" + (char)('A' + i); m.Folder = i == 2 ? tall : pics; m.Transition = i == 0 ? "None" : "Slide"; m.TransitionMs = 700 + i * 100; m.Direction = i == 0 ? "Auto" : "Left";
            if (i == 1) m.OwnInterval = 120; m.Normalize(); first.Monitors.Add(m);
        }
        MonitorSetting off = MonitorSetting.CreateDefault(); off.Id = "MON-꺼 둔 것"; off.Folder = pics; off.Normalize(); first.Monitors.Add(off);
        ConfigStore.Save(first);

        app = new AppController(); app.Engine.Target = mons; string tag = "so" + Process.GetCurrentProcess().Id;
        tray = new TrayApp(tag + "o", tag + "n", tag + "x"); typeof(AppController).GetField("tray", Any).SetValue(app, tray);
        MethodInfo read = typeof(AppController).GetMethod("ReadSettings", Any), save = typeof(AppController).GetMethod("SaveSettings", Any);
        tray.ConfigHandler = delegate { return (AppConfig)read.Invoke(app, new object[] { false }); }; tray.SaveConfigHandler = delegate (AppConfig c) { return (string)save.Invoke(app, new object[] { c }); };
        tray.IntervalHandler = delegate { return ConfigStore.Load().IntervalSeconds; }; int next = 0; tray.NextHandler = delegate { Interlocked.Increment(ref next); return true; }; tray.TickHandler = delegate { return true; };
        if (Win) { tray.Desk.Start(); NamedPipeClientStream p = new NamedPipeClientStream(".", OrderDesk.PipeName, PipeDirection.InOut, PipeOptions.Asynchronous); p.Connect(5000); s = p; }
        else
        {
            TcpListener srv = new TcpListener(IPAddress.Loopback, 0); srv.Start(); port = ((IPEndPoint)srv.LocalEndpoint).Port;
            Thread at = new Thread(delegate () { while (true) { TcpClient c = srv.AcceptTcpClient(); c.NoDelay = true; tray.Desk.Attach(c.GetStream(), null); } }); at.IsBackground = true; at.Start();
            TcpClient me = new TcpClient(); me.NoDelay = true; me.Connect(IPAddress.Loopback, port); s = me.GetStream();
        }
        Thread rd = new Thread(Read); rd.IsBackground = true; rd.Start();
        Check("붙음", Ok(Ask("hello", D("client", "moa", "client_version", "0.25.0", "protocol", 1))));

        Run("1) 읽기", delegate
        {
            Dictionary<string, object> n = Now(), set = Sub(n, "settings");
            Check("기본 값", MiniJson.S(set, "interval", "") == "600" && !MiniJson.B(set, "sameForAll", true) && MiniJson.L(set, "monitors").Count == 3 && MiniJson.S(n, "rev", "").Length == 16 && !MiniJson.B(n, "open", true));
            Check("모니터 값", MiniJson.S(Mon(n, 1), "id", "") == "MON-B" && MiniJson.S(Mon(n, 1), "ownInterval", "") == "120" && MiniJson.S(Mon(n, 2), "folder", "") == tall && MiniJson.S(Mon(n, 2), "height", "") == "2560");
            Check("읽기만 하면 파일은 그대로", MiniJson.S(n, "rev", "") == Rev());
        });
        Run("2) 저장", delegate
        {
            string before = FileText(), rev = Rev();
            Check("확인 없이는 안 됨", Code(Ask("settings.save", D("rev", rev, "settings", D("interval", 900)))) == "needs_confirm" && FileText() == before);
            Check("rev 가 없거나 다르면 안 됨", Code(Ask("settings.save", Yes("settings", D("interval", 900)))) == "bad_args" && Code(Save(D("interval", 900), "0123456789abcdef", "")) == "busy/changed" && FileText() == before);
            string bad = "";
            foreach (Dictionary<string, object> d in new Dictionary<string, object>[] { D("interval", 1), D("interval", 90.5), D("sameForAll", "네"), D("monitors", "없음"), One("fit", "Stretch"), One("focus", "하늘"), One("background", "#12"), One("folder", "D:\\가\r\n[나쁜 줄]"), One("tileCount", 1), One("tileGap", 999), One("ownInterval", 2), One("order", 3), D("flow", "Up"), One("fx", "없는 효과"), One("fxDir", "Mask:..\\없는 그림.png"), One("fxDir", "North"), One("fxMs", 100), One("fxMs", 9000), One("fxList", "Slide,없음"), One("fxOrder", "Any"), One("tileFx", "Half") })
                if (Code(Save(d, rev, "")) != "bad_args") bad += " " + ControlPipe.Compact(d);
            Check("틀린 값은 하나도 저장하지 않음" + bad, bad.Length == 0 && FileText() == before);
            Check("없는 모니터", Code(Save(D("monitors", new List<object> { D("id", "MON-Z", "fit", "Fit") }), rev, "")) == "busy/changed" && FileText() == before);

            // 화면에서 한 칸만 고침 → 그 칸만 바뀌고, 화면에 없는 값은 그대로
            Dictionary<string, object> r = Save(One("fit", "Fit"), rev, "MON-A"); StoredConfig c = ConfigStore.Load();
            Check("한 칸만 고치기", Ok(r) && c.Find("MON-A").Fit == "Fit" && c.Find("MON-B").Fit == "Crop" && MiniJson.S(Mon(Res(r), 0), "fit", "") == "Fit");
            Check("보내지 않은 값(전환 효과·이어서 바꾸기)·따로 정한 간격은 그대로", c.Find("MON-A").Transition == "None" && c.Find("MON-B").TransitionMs == 800 && c.Find("MON-C").Direction == "Left" && c.Flow == "Left" && c.Find("MON-B").OwnInterval == 120 && c.IntervalSeconds == 600);
            Check("꺼 둔 모니터의 설정도 그대로", c.Find("MON-꺼 둔 것") != null && c.Find("MON-꺼 둔 것").Folder == pics);
            Check("답의 rev 로 이어서 저장", MiniJson.S(Res(r), "rev", "") != rev && Ok(Save(D("interval", 900, "gameOne", true), MiniJson.S(Res(r), "rev", ""), "")) && ConfigStore.Load().IntervalSeconds == 900 && ConfigStore.Load().GameOneMonitor);
            Check("읽은 것을 그대로 저장하면 바뀌는 것이 없음", Same());
            Check("바뀌었다고 알려 줌", Take("{\"event\": \"changed\", \"what\": \"settings\"", 3000) != null);
            Check("기록에 남음", LogText().Contains("모아: 설정 저장") && LogText().Contains("설정을 저장했습니다."));
            next = 0; Dictionary<string, object> a = Yes("rev", Rev(), "settings", D("align", false), "now", true);
            Check("저장하고 바로 바꾸기", Ok(Ask("settings.save", a)) && Until(delegate { return next == 1; }, 3000) && !ConfigStore.Load().AlignToClock);
        });
        Run("3) 설정 창에서 저장한 것과 같은 파일", delegate
        {
            string start = FileText(), rev = Rev();
            Save(D("interval", 45, "resumeHold", false, "monitors", new List<object> { D("id", "MON-B", "layout", "Mix", "tileCount", 3, "tileGap", 12, "background", "#112233", "focus", "30,70", "ownInterval", 0, "fx", "Random", "fxDir", "Up", "fxMs", 1500, "fxList", "Slide,Heart,Fade", "fxOrder", "Sequential", "tileFx", "Cascade") }, "flow", "Right"), rev, "MON-B");
            string mine = FileText(); File.WriteAllText(AppInfo.SettingsPath, start, new UTF8Encoding(true));
            AppConfig cfg = (AppConfig)read.Invoke(app, new object[] { false }); cfg.IntervalSeconds = 45; cfg.ResumeHold = false;
            MonitorSetting b = cfg.Monitors[1]; b.Layout = "Mix"; b.TileCount = 3; b.TileGap = 12; b.Background = "#112233"; b.Focus = "30,70"; b.OwnInterval = 0; b.Transition = "Random"; b.Direction = "Up"; b.TransitionMs = 1500; b.Playlist = "Slide,Heart,Fade"; b.PlaylistOrder = "Sequential"; b.TileFx = "Cascade"; cfg.Flow = "Right";
            using (SettingsForm f = new SettingsForm(cfg)) { f.SaveHandler = delegate (AppConfig c) { save.Invoke(app, new object[] { c }); }; f.StartDirty = true; f.Show(); Pump(200); ((Button)f.AcceptButton).PerformClick(); Pump(200); f.Close(); }
            Check("파일이 글자 하나까지 같음", FileText() == mine && mine != start); if (FileText() != mine) Diff(mine, FileText());
        });
        Run("4) 모든 모니터에 같은 설정", delegate
        {
            string rev = Rev(); Dictionary<string, object> r = Save(D("sameForAll", true, "monitors", new List<object> { D("id", "MON-B", "folder", tall, "orientation", "Any") }), rev, "MON-B"); StoredConfig c = ConfigStore.Load();
            Check("고치던 모니터(2번)의 설정이 나머지에도, 전환 효과까지", Ok(r) && c.SameForAll && c.Find("MON-A").Folder == tall && c.Find("MON-C").Orientation == "Any" && c.Find("MON-A").Transition == "Random" && c.Find("MON-A").TransitionMs == 1500);
            Check("모니터가 안 잡히는 순간에는 저장하지 않음", NoMonitors());
        });
        Run("5) 설정 창이 열려 있으면", delegate
        {
            string before = FileText(), rev = Rev();
            using (Form f = new Form())
            {
                f.ShowInTaskbar = false; f.Show(); tray.ActiveSettings = f;
                Check("읽기는 되고 (open) 바꾸는 것은 busy", MiniJson.B(Now(), "open", false) && Code(Save(D("interval", 77), rev, "")) == "busy/settings_open" && Code(Ask("profile.save", Yes("name", "창"))) == "busy/settings_open" && Code(Ask("plan.save", Yes("rev", "none", "rules", new List<object>()))) == "busy/settings_open");
                tray.ActiveSettings = null; f.Close();
            }
            Check("파일은 그대로", FileText() == before && !Profiles.Exists("창"));
        });
        Run("6) 프로필", delegate
        {
            Dictionary<string, object> r = Ask("profile.save", Yes("name", "밤 화면"));
            Check("새로 저장 → 지금 쓰는 프로필", Ok(r) && Profiles.Exists("밤 화면") && Prof(r) == "밤 화면✓" && MiniJson.S((Dictionary<string, object>)MiniJson.L(Res(r), "profiles")[0], "interval", "").Length > 0);
            Check("같은 이름은 덮어쓴다고 해야", Code(Ask("profile.save", Yes("name", "밤 화면"))) == "failed/exists" && Ok(Ask("profile.save", Yes("name", "밤 화면", "over", true))) && LogText().Contains("프로필 덮어씀: 밤 화면"));
            Check("이름이 비거나 확인이 없으면", Code(Ask("profile.save", Yes("name", "  "))) == "bad_args" && Code(Ask("profile.save", D("name", "낮"))) == "needs_confirm" && Code(Ask("profile.delete", D("name", "밤 화면"))) == "needs_confirm");
            Ask("profile.save", Yes("name", "낮"));
            r = Ask("plan.save", Yes("rev", "none", "on", true, "rules", new List<object> { D("days", 31, "minute", 540, "profile", "낮", "on", true), D("days", 127, "minute", 1320, "profile", "밤 화면", "on", true), D("days", 96, "minute", 60, "profile", "낮", "on", false) }));
            Dictionary<string, object> plan = Sub(Res(r), "plan"); bool on; List<ProfileSchedule.Rule> rules = ProfileSchedule.Load(out on);
            Check("예약 저장", Ok(r) && on && rules.Count == 3 && rules[0].Days == 31 && rules[1].Minute == 1320 && !rules[2].On && MiniJson.S(plan, "next", "").Length == 19 && MiniJson.S(plan, "nextProfile", "").Length > 0);
            Check("예약: 옛 rev·빈 요일·없는 시각", Code(Ask("plan.save", Yes("rev", "none", "rules", new List<object>()))) == "busy/changed" && Code(Ask("plan.save", Yes("rev", MiniJson.S(plan, "rev", ""), "rules", new List<object> { D("days", 0, "minute", 5, "profile", "낮") }))) == "bad_args" && Code(Ask("plan.save", Yes("rev", MiniJson.S(plan, "rev", ""), "rules", new List<object> { D("days", 1, "minute", 1440, "profile", "낮") }))) == "bad_args" && ProfileSchedule.Load(out on).Count == 3);
            r = Ask("profile.rename", Yes("name", "밤 화면", "to", "늦은 밤"));
            Check("이름 바꾸기 → 예약도 새 이름", Ok(r) && !Profiles.Exists("밤 화면") && ProfileSchedule.Load(out on)[1].Profile == "늦은 밤" && Prof(r).Contains("늦은 밤"));
            Check("이름이 겹치거나 없으면", Code(Ask("profile.rename", Yes("name", "낮", "to", "늦은 밤"))) == "failed/exists" && Code(Ask("profile.rename", Yes("name", "없음", "to", "가"))) == "not_found" && Code(Ask("profile.rename", Yes("name", "..\\settings", "to", "가"))) == "not_found");
            r = Ask("profile.delete", Yes("name", "낮"));
            Check("지우기 → '지운 것' 폴더로 (없애지 않음)", Ok(r) && !Profiles.Exists("낮") && File.Exists(Path.Combine(Path.Combine(Profiles.Folder, "지운 것"), "낮.ini")) && !Prof(r).Contains("낮"));
        });
        Run("7) 미리보기", delegate
        {
            string before = FileText(); Dictionary<string, object> r = Ask("settings.preview", Look(pics, 7)), v = Res(r);
            Bitmap b = Pic(v); Check("그림이 옴 (모니터 모양, 긴 변 320)", Ok(r) && b != null && b.Width == 320 && b.Height == 180 && MiniJson.S(v, "photo", "").StartsWith(pics));
            Check("seed 가 같으면 같은 사진", MiniJson.S(Res(Ask("settings.preview", Look(pics, 7))), "photo", "") == MiniJson.S(v, "photo", ""));
            List<string> seen = new List<string>(); for (int i = 0; i < 12; i++) { string p = MiniJson.S(Res(Ask("settings.preview", Look(pics, i))), "photo", ""); if (!seen.Contains(p)) seen.Add(p); } Check("seed 가 다르면 다른 사진도 (" + seen.Count + "장)", seen.Count > 1);
            Dictionary<string, object> many = Look(tall, 3); ((Dictionary<string, object>)many["monitor"])["layout"] = "Always"; ((Dictionary<string, object>)many["monitor"])["tileCount"] = 3; v = Res(Ask("settings.preview", many));
            Check("여러 장", MiniJson.S(v, "tiles", "") == "3" && Pic(v) != null);
            v = Res(Ask("settings.preview", Look(Path.Combine(root, "없음"), 1))); Check("없는 폴더는 그림 대신 말", !v.ContainsKey("image") && MiniJson.S(v, "message", "").Contains("폴더를 선택"));
            string empty = Path.Combine(root, "빈 폴더"); Directory.CreateDirectory(empty); v = Res(Ask("settings.preview", Look(empty, 1))); Check("빈 폴더", MiniJson.S(v, "message", "").Contains("없어요"));
            int n = ++id; Raw("{\"id\": " + n + ", \"cmd\": \"settings.preview\", \"args\": " + ControlPipe.Compact(Look(pics, 1)) + "}\n"); Check("미리보기를 만드는 동안에도 다른 주문에 답함", Ok(Ask("ping", null)) && Take("{\"id\": " + n + ",", 10000) != null);
            Check("설정은 바뀌지 않음", FileText() == before && Code(Ask("settings.preview", null)) == "bad_args");
        });
        Run("8) 전환 효과 (6.12.0)", delegate
        {
            Dictionary<string, object> n = Now(), fx = Sub(n, "effects"); List<object> list = MiniJson.L(fx, "list"); string wrong = "";
            for (int i = 0; i < list.Count; i++)
            {
                Dictionary<string, object> e = (Dictionary<string, object>)list[i]; string v = MiniJson.S(e, "id", ""); string[] vals, labs; TransitionFx.DirMenu(v, out vals, out labs); List<object> ds = MiniJson.L(e, "dirs");
                bool uses = v != "None" && TransitionFx.UsesDirection(v), ok = v == TransitionFx.Values[i] && MiniJson.S(e, "name", "") == TransitionFx.Labels[i] && ds.Count == (uses ? vals.Length : 0);
                for (int k = 0; ok && k < ds.Count; k++) { Dictionary<string, object> x = (Dictionary<string, object>)ds[k]; string note = MiniJson.S(x, "note", ""); ok = MiniJson.S(x, "id", "") == vals[k] && MiniJson.S(x, "name", "") + (note.Length > 0 ? "|" + note : "") == labs[k]; }
                if (!ok) wrong += " " + v;
            }
            Check("고를 것이 설정 창과 같음 (" + list.Count + "가지)" + wrong, wrong.Length == 0 && list.Count == TransitionFx.Values.Length && MiniJson.L(fx, "groups").Count == 8 && MiniJson.L(fx, "flows").Count == 3 && MiniJson.L(fx, "tiles").Count == 4);

            Ok(Save(D("sameForAll", false), Rev(), "MON-A"));
            Dictionary<string, object> r = Save(One2("MON-A", "fx", "Heart", "fxDir", "Close"), Rev(), "MON-A"); StoredConfig c = ConfigStore.Load();
            Check("효과와 방향", Ok(r) && c.Find("MON-A").Transition == "Heart" && c.Find("MON-A").Direction == "Close" && MiniJson.S(Mon(Res(r), 0), "fx", "") == "Heart" && MiniJson.S(Mon(Res(r), 0), "fxMs", "") == "1500");
            Save(One("fx", "Curtain"), Rev(), "MON-A"); Check("그 효과에 없는 방향은 자동으로 (설정 창과 같게)", ConfigStore.Load().Find("MON-A").Direction == "Auto" && ConfigStore.Load().Find("MON-B").Transition == "Random");
            Save(One("fxList", string.Join(",", TransitionFx.Playable)), Rev(), "MON-A"); Check("효과를 모두 고르면 빈 목록 = 전체", ConfigStore.Load().Find("MON-A").Playlist == "");
            Check("이어서 흐르기", Ok(Save(D("flow", "Left"), Rev(), "MON-A")) && ConfigStore.Load().Flow == "Left" && Same());

            string before = FileText(); int made = 0; string bad = "", slow = "";
            foreach (string v in TransitionFx.Values)
            {
                if (v == "None") continue;
                Stopwatch w = Stopwatch.StartNew(); Dictionary<string, object> a = FxLook(pics, v, 400), got = Res(Ask("effect.preview", a)); List<object> fr = MiniJson.L(got, "frames"); if (w.ElapsedMilliseconds > 6000) slow += " " + v;
                bool ok = fr.Count == 9 && MiniJson.S(got, "ms", "") == "400" && MiniJson.S(got, "seed", "") != "7" && MiniJson.S(got, "name", "").Length > 0;
                if (ok) using (Bitmap p0 = Img(fr[0]), p1 = Img(fr[8])) ok = p0.Width == 320 && p0.Height == 180 && Far(p0, p1) > 20;
                if (ok) made++; else bad += " " + v + "(" + fr.Count + ")";
            }
            Check("효과 " + made + "가지 모두 미리보기가 움직임" + bad + (slow.Length > 0 ? " · 느림:" + slow : ""), bad.Length == 0 && slow.Length == 0);
            Dictionary<string, object> s1 = Res(Ask("effect.preview", FxLook(pics, "Slide", 400))), v1 = Res(Ask("settings.preview", Look(pics, 7))), v2 = Res(Ask("settings.preview", Look(pics, int.Parse(MiniJson.S(s1, "seed", "0")))));
            using (Bitmap f0 = Img(MiniJson.L(s1, "frames")[0]), f1 = Img(MiniJson.L(s1, "frames")[8]), a0 = Pic(v1), a1 = Pic(v2)) Check("첫 장면 = 지금 미리보기, 마지막 장면 = 답으로 온 seed 의 미리보기", Far(f0, a0) < 6 && Far(f1, a1) < 6 && MiniJson.S(v1, "photo", "") != MiniJson.S(v2, "photo", ""));
            Dictionary<string, object> seq = FxLook(pics, "Random", 400); Dictionary<string, object> sm = (Dictionary<string, object>)seq["monitor"]; sm["fxList"] = "Fade,Wipe,Heart"; sm["fxOrder"] = "Sequential"; string order = ""; int at = -1;
            for (int i = 0; i < 4; i++) { seq["index"] = at; Dictionary<string, object> g = Res(Ask("effect.preview", seq)); at = int.Parse(MiniJson.S(g, "index", "-9")); order += MiniJson.S(g, "name", "").Replace("목록 → ", "").Split(' ')[0] + " "; }
            Check("효과 목록 차례대로: " + order, order == "페이드 닦아내기 하트 페이드 ");
            Check("긴 효과는 48장까지", MiniJson.L(Res(Ask("effect.preview", FxLook(pics, "Fade", 5000))), "frames").Count == 48);
            string busyPics = Path.Combine(root, "자글자글"); Directory.CreateDirectory(busyPics); Random dice = new Random(5);
            for (int i = 1; i <= 2; i++) using (Bitmap b = new Bitmap(900, 600)) { using (Graphics g = Graphics.FromImage(b)) { g.Clear(i == 1 ? Color.DarkRed : Color.Teal); for (int k = 0; k < 9000; k++) using (SolidBrush br = new SolidBrush(Color.FromArgb(dice.Next(256), dice.Next(256), dice.Next(256)))) g.FillRectangle(br, dice.Next(900), dice.Next(600), 3 + dice.Next(9), 3 + dice.Next(9)); } b.Save(Path.Combine(busyPics, i + ".jpg"), ImageFormat.Jpeg); }
            foreach (int size in new int[] { 400, 640 }) { Dictionary<string, object> big = FxLook(busyPics, "Confetti", 3000); big["size"] = size; List<object> fr = MiniJson.L(Res(Ask("effect.preview", big)), "frames"); int sum = 0; foreach (object o in fr) sum += ((string)o).Length; Check("복잡한 사진도 한 줄 1MB 아래 (" + size + ": " + fr.Count + "장 " + sum / 1000 + "KB)", fr.Count >= 12 && sum < 1000 * 1000); }
            Check("효과가 없거나 사진이 없으면", Code(Ask("effect.preview", FxLook(pics, "None", 400))) == "bad_args" && MiniJson.S(Res(Ask("effect.preview", FxLook(Path.Combine(root, "빈 폴더"), "Fade", 400))), "message", "").Contains("없어요"));

            string pic = Path.Combine(root, "내 그림.png"), text = Path.Combine(root, "글.txt"); using (Bitmap b = new Bitmap(64, 40)) { using (Graphics g = Graphics.FromImage(b)) { g.Clear(Color.White); g.FillRectangle(Brushes.Navy, 0, 0, 32, 40); } b.Save(pic, ImageFormat.Png); } File.WriteAllText(text, "글"); byte[] was = File.ReadAllBytes(pic);
            int had = LumaMasks.List().Count;
            Check("흑백 그림: 확인·그림 아닌 것·없는 파일", Code(Ask("picture.add", D("files", new List<object> { pic }))) == "needs_confirm" && Code(Ask("picture.add", Yes("files", new List<object> { text }))) == "failed" && Code(Ask("picture.add", Yes("files", new List<object> { Path.Combine(root, "없음.png") }))) == "failed" && Code(Ask("picture.add", Yes())) == "bad_args" && LumaMasks.List().Count == had);
            r = Ask("picture.add", Yes("files", new List<object> { pic, text })); string made2 = "Mask:" + Path.Combine("전환 그림", "내 그림.png"); bool there = false;
            foreach (object o in MiniJson.L(Sub(Res(r), "effects"), "list")) if (MiniJson.S((Dictionary<string, object>)o, "id", "") == "Luma") foreach (object x in MiniJson.L((Dictionary<string, object>)o, "dirs")) if (MiniJson.S((Dictionary<string, object>)x, "id", "") == made2 && MiniJson.S((Dictionary<string, object>)x, "name", "") == "내 그림") there = true;
            Check("흑백 그림 넣기 → 방향 목록에, 못 넣은 것은 알려 줌, 원본 그대로", Ok(r) && there && MiniJson.S(Res(r), "note", "").Contains("글.txt") && File.ReadAllBytes(pic).Length == was.Length);
            Check("미리보기·그림 넣기는 설정을 바꾸지 않음", FileText() == before);
            Check("넣은 그림으로 저장", Ok(Save(One2("MON-A", "fx", "Luma", "fxDir", made2), Rev(), "MON-A")) && ConfigStore.Load().Find("MON-A").Direction == made2);
            File.Delete(Path.Combine(LumaMasks.Folder, "내 그림.png")); Pump(2300); string rev = Rev();
            Check("쓰던 그림이 없어져도 다른 칸은 저장됨 (값은 그대로)", Ok(Save(One("fit", "Crop"), rev, "MON-A")) && ConfigStore.Load().Find("MON-A").Direction == made2);
        });
        Run("9) 그 밖에", delegate
        {
            PhotoPrefs.Hide(Path.Combine(pics, "1.jpg"));
            Check("다시 안 보기 비우기", MiniJson.S(Now(), "hidden", "") == "1" && Code(Ask("hidden.clear", null)) == "needs_confirm" && MiniJson.S(Res(Ask("hidden.clear", Yes())), "hidden", "") == "0");
            Check("주소 확인: 이상한 주소", Code(Ask("settings.probe", D("url", "file:///c:/"))) == "bad_args" && Code(Ask("settings.probe", null)) == "bad_args");
            Dictionary<string, object> r = Ask("settings.probe", D("url", "http://127.0.0.1:9/x")); Check("주소 확인: 안 되는 주소는 이유를 (" + MiniJson.S(Res(r), "message", "").Replace("\n", " ") + ")", Ok(r) && !MiniJson.B(Res(r), "ok", true) && MiniJson.S(Res(r), "message", "").Length > 0);
            Check("열기: 정해 둔 것만", Code(Ask("file.open", D("what", "C:\\Windows"))) == "bad_args" && Code(Ask("file.open", null)) == "bad_args");
        });

        Check("화면 스레드 오류 없음" + (err != null ? ": " + err : ""), err == null);
        foreach (string l in LogText().Split('\n')) if (l.Contains("오류")) { Console.WriteLine("  | " + l.Trim()); fails++; }
        tray.Desk.Stop(); Autostart.Set(false);
        try { ((NotifyIcon)Get(tray, "icon")).Visible = false; } catch (Exception) { }
        Console.WriteLine(fails == 0 ? "모두 통과" : "실패 " + fails + "개");
        Environment.Exit(fails == 0 ? 0 : 1); return 0;
    }

    static void Run(string name, Action a) { Console.WriteLine(name); Stopwatch sw = Stopwatch.StartNew(); try { a(); } catch (Exception ex) { Check("예외 없이 끝남 - " + ex, false); } Console.WriteLine("  (" + sw.ElapsedMilliseconds + "ms)"); }
    static Dictionary<string, object> One(string key, object v) { return D("monitors", new List<object> { D("id", "MON-A", key, v) }); }
    static Dictionary<string, object> One2(string who, params object[] kv) { Dictionary<string, object> m = D(kv); m["id"] = who; return D("monitors", new List<object> { m }); }
    static Dictionary<string, object> FxLook(string folder, string fx, int ms) { Dictionary<string, object> a = Look(folder, 7), m = (Dictionary<string, object>)a["monitor"]; m["fx"] = fx; m["fxMs"] = ms; return a; }
    static Bitmap Img(object text) { return new Bitmap(new MemoryStream(Convert.FromBase64String((string)text))); }
    static double Far(Bitmap a, Bitmap b) { double t = 0; int n = 0; for (int y = 5; y < a.Height; y += 12) for (int x = 5; x < a.Width; x += 12) { Color p = a.GetPixel(x, y), q = b.GetPixel(x, y); t += (Math.Abs(p.R - q.R) + Math.Abs(p.G - q.G) + Math.Abs(p.B - q.B)) / 3.0; n++; } return t / n; }
    // 읽은 것을 통째로 다시 보냄 (모아가 하는 것처럼)
    static bool Same() { string before = FileText(); Dictionary<string, object> n = Now(); bool ok = Ok(Save(Sub(n, "settings"), MiniJson.S(n, "rev", ""), "MON-A")); if (FileText() != before) Diff(before, FileText()); return ok && FileText() == before; }
    static bool NoMonitors() { string before = FileText(), rev = Rev(); mons.Count = 0; string c = Code(Save(D("interval", 77), rev, "")); mons.Count = 3; return c == "busy" && FileText() == before; }
    static string Prof(Dictionary<string, object> r) { List<string> l = new List<string>(); foreach (object o in MiniJson.L(Res(r), "profiles")) { Dictionary<string, object> p = (Dictionary<string, object>)o; l.Add(MiniJson.S(p, "name", "") + (MiniJson.B(p, "current", false) ? "✓" : "")); } return string.Join(",", l.ToArray()); }
    static Dictionary<string, object> Look(string folder, int seed) { return D("seed", seed, "size", 320, "monitor", D("width", 1920, "height", 1080, "source", "Folder", "folder", folder, "layout", "Single")); }
    static Bitmap Pic(Dictionary<string, object> v) { string t = MiniJson.S(v, "image", ""); return t.Length == 0 ? null : new Bitmap(new MemoryStream(Convert.FromBase64String(t))); }
    static void Pics(string dir, int n, int w, int h) { Directory.CreateDirectory(dir); for (int i = 1; i <= n; i++) using (Bitmap b = new Bitmap(w, h)) { using (Graphics g = Graphics.FromImage(b)) g.Clear(Color.FromArgb(40 * i, 90, 200 - 30 * i)); b.Save(Path.Combine(dir, i + ".jpg"), ImageFormat.Jpeg); } }
    static void Diff(string a, string b) { string[] x = a.Split('\n'), y = b.Split('\n'); for (int i = 0; i < Math.Max(x.Length, y.Length); i++) { string p = i < x.Length ? x[i].Trim() : "(없음)", q = i < y.Length ? y[i].Trim() : "(없음)"; if (p != q) Console.WriteLine("    " + p + "  ≠  " + q); } }
}
