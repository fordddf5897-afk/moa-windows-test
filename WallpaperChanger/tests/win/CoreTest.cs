// 6.9.7: Core.cs 를 읽으며 찾은 버그 재현 — 모니터 하나만 켜고 설정 저장, ⏮ 뒤에 멈춤, 구간·즐겨찾기 잃음, 잘린 장면 사진, 차례대로에서 빠지는 구간
// 빌드: csc /r:WallpaperChanger2.exe /r:System.Drawing.dll /r:System.Windows.Forms.dll CoreTest.cs   실행: CoreTest.exe <작업 폴더>
using System; using System.Collections.Generic; using System.Drawing; using System.IO; using System.Reflection; using System.Text; using System.Threading; using System.Windows.Forms; using WallpaperChanger;
class CTarget : IWallpaperTarget { public MonitorInfo[] M; public int Sets; public MonitorInfo[] GetMonitors() { return M; } public void SetWallpaper(string id, string p) { Sets++; } }
class CVideo : IVideoTools
{
    public int Frames;
    public bool Probe(string p, out int w, out int h, out double s, out string e) { w = 64; h = 96; s = 10; e = null; return !p.Contains("bad"); }
    public Bitmap Frame(string p, double sec, int mw, int mh, out string e) { if (p.Contains("bad")) { e = "못 엶"; return null; } e = null; Frames++; Bitmap b = new Bitmap(64, 96); using (Graphics g = Graphics.FromImage(b)) g.Clear(Color.SteelBlue); return b; }
    public IVideoFeed OpenFeed(string p, double a, double b, double c) { return null; }
}
static class CT
{
    static int fails;
    static void Check(string n, bool ok) { Console.WriteLine((ok ? "  통과 " : "  실패 ") + n); if (!ok) fails++; }
    const BindingFlags S = BindingFlags.Static | BindingFlags.NonPublic | BindingFlags.Public;
    static string root;
    static MonitorInfo Mon(int i, string id, int w, int h) { MonitorInfo m = new MonitorInfo(); m.Index = i; m.Id = id; m.Width = w; m.Height = h; m.X = (i - 1) * 4000; return m; }
    static string Picks(string id) { MonitorState s; return Engine.LoadState().TryGetValue(id, out s) ? s.Picks : ""; }
    static void Pic(string p, int c) { using (Bitmap b = new Bitmap(80, 60)) { using (Graphics g = Graphics.FromImage(b)) g.Clear(Color.FromArgb(c * 20 % 255, 90, 150)); b.Save(p, System.Drawing.Imaging.ImageFormat.Png); } }
    static bool Opens(string p) { try { using (Bitmap b = new Bitmap(new MemoryStream(File.ReadAllBytes(p)))) { b.GetPixel(b.Width - 1, b.Height - 1); return b.Width > 0; } } catch (Exception) { return false; } }

    // 1) 모니터를 따로 설정해 두고, 하나만 켠 채 설정 창에서 저장
    static void OneMonitor()
    {
        Console.WriteLine("1) 모니터 하나만 켜진 채 설정 저장");
        MonitorInfo a = Mon(1, "MON-A", 3840, 2160), b = Mon(2, "MON-B", 2560, 1440), c = Mon(3, "MON-C", 1440, 2560);
        StoredConfig sc = new StoredConfig(); sc.SameForAll = false; sc.IntervalSeconds = 60;
        foreach (MonitorInfo m in new MonitorInfo[] { a, b, c }) { MonitorSetting ms = MonitorSetting.CreateDefault(); ms.Id = m.Id; ms.Folder = Path.Combine(root, "f" + m.Index); ms.TransitionMs = 1000 + m.Index * 100; ms.OwnInterval = m.Index == 3 ? 90 : 0; sc.Monitors.Add(ms); }
        ConfigStore.Save(sc);
        SaveWith(new MonitorInfo[] { c }, 0);
        StoredConfig after = ConfigStore.Load();
        Check("'모두 같은 설정'으로 바뀌지 않음", !after.SameForAll);
        Check("꺼져 있던 1·2번 설정 그대로: " + Path.GetFileName(after.For(a).Folder) + "·" + Path.GetFileName(after.For(b).Folder), after.For(a).Folder.EndsWith("f1") && after.For(b).Folder.EndsWith("f2"));
        Check("켜져 있던 3번 설정과 따로 정한 간격 그대로", after.For(c).Folder.EndsWith("f3") && after.Find("MON-C").OwnInterval == 90);
        SaveWith(new MonitorInfo[] { a, b, c }, 1); after = ConfigStore.Load();
        Check("셋 다 켜고 '모두 같은 설정'을 켜면 전처럼 모두 같아짐", after.SameForAll && after.For(b).Folder == after.For(a).Folder);
        string folder = after.Defaults.Folder; int count = after.Monitors.Count; SaveWith(new MonitorInfo[0], 0); after = ConfigStore.Load();
        Check("모니터가 하나도 안 잡힌 순간에 저장해도 설정 그대로", after.SameForAll && after.Defaults.Folder == folder && after.Monitors.Count == count);
        SaveWith(new MonitorInfo[] { b }, 0); after = ConfigStore.Load();
        Check("'모두 같은 설정'이면 하나만 켜고 저장해도 전처럼 모두에게", after.SameForAll && after.For(c).Folder == after.For(b).Folder);
        sc = new StoredConfig(); File.Delete(AppInfo.SettingsPath); SaveWith(new MonitorInfo[] { a }, 0); after = ConfigStore.Load();
        Check("처음 쓰는 PC(모니터 하나)는 전처럼 '모두 같은 설정'", after.SameForAll);
    }
    static void SaveWith(MonitorInfo[] on, int same)
    {
        AppConfig form = AppController.ToFormConfig(ConfigStore.Load(), on, true);
        using (SettingsForm f = new SettingsForm(form))
        {
            f.SaveHandler = delegate (AppConfig x) { AppController.SaveFormConfig(x); };
            f.Show(); Application.DoEvents();
            if (same == 1) ((CheckBox)f.Controls.Find("sameForAll", true)[0]).Checked = true;
            ((Button)f.AcceptButton).PerformClick(); Application.DoEvents(); f.Close();
        }
    }

    // 2) ⏮ 로 돌아간 뒤, 다음 칸이 이제 못 여는 것이면
    static void Stuck()
    {
        Console.WriteLine("2) 화면 기록에 못 보여 주는 것이 끼어 있을 때");
        string pics = Path.Combine(root, "pics"); Directory.CreateDirectory(pics); for (int i = 0; i < 8; i++) Pic(Path.Combine(pics, "p" + i + ".png"), i);
        string bad = Path.Combine(root, "bad.mp4"); File.WriteAllText(bad, "x");
        CTarget t = new CTarget(); t.M = new MonitorInfo[] { Mon(1, "MON-H", 640, 360) };
        Engine e = new Engine(); e.Target = t; StoredConfig c = new StoredConfig(); c.Defaults.Folder = pics; c.Defaults.Orientation = "Any"; c.Defaults.Transition = "None"; c.Defaults.AnimateGif = false;
        foreach (string what in new string[] { bad, "http://127.0.0.1:9/none.jpg" })
        {
            string name = what == bad ? "못 여는 영상" : "받을 수 없는 인터넷 사진";
            e.ChangeAll(c, false, 0); string first = Picks("MON-H");
            ShowHistory.Push("MON-H", what, "");
            e.ChangeAll(c, false, 0); string last = Picks("MON-H");
            e.ChangeAll(c, false, 0, null, StepMode.Back);
            Check(name + ": ⏮ 는 건너뛰고 그 앞 화면으로", Picks("MON-H") == first && first != last);
            // 그 칸 바로 앞에 서 있게 한 뒤 시간이 됨
            int at, n; ShowHistory.Position("MON-H", out at, out n); ShowHistory.MoveTo("MON-H", n - 3, null);
            HashSet<string> seen = new HashSet<string>(); for (int i = 0; i < 4; i++) { e.ChangeAll(c, false, 0); seen.Add(Picks("MON-H")); }
            Check(name + ": 시간이 되면 멈추지 않고 계속 바뀜 (" + seen.Count + "가지)", seen.Count >= 3);
        }
    }

    // 2-2) 폴더 → 인터넷 주소로 바꾼 뒤 ⏮
    static void BackAcrossSource()
    {
        Console.WriteLine("2-2) 출처를 바꾼 뒤 ⏮");
        CTarget t = new CTarget(); t.M = new MonitorInfo[] { Mon(1, "MON-S", 640, 360) }; Engine e = new Engine(); e.Target = t; string pics = Path.Combine(root, "pics");
        StoredConfig c = new StoredConfig(); c.Defaults.Folder = pics; c.Defaults.Orientation = "Any"; c.Defaults.Transition = "None"; c.Defaults.AnimateGif = false;
        e.ChangeAll(c, false, 0); string first = Picks("MON-S"); e.ChangeAll(c, false, 0);
        c.Defaults.Source = "Url"; c.Defaults.Url = "http://127.0.0.1:9/list.txt";
        e.ChangeAll(c, false, 0, null, StepMode.Back); Check("내 PC 사진은 그대로 보여 줌", Picks("MON-S") == first);
    }

    // 3) 파일이 잠깐 잠겨 못 읽은 뒤에 저장
    static void Locked()
    {
        Console.WriteLine("3) 잠깐 못 읽은 뒤 저장해도 잃지 않음");
        List<VideoClip> one = new List<VideoClip> { VideoClip.Parse("1-5x1", 1) };
        for (int i = 0; i < 3; i++) VideoClips.Set("C:\\v" + i + ".mp4", one);
        using (new FileStream(VideoClips.PathOf, FileMode.Open, FileAccess.Read, FileShare.None))
        {
            typeof(VideoClips).GetField("loadedStamp", S).SetValue(null, DateTime.MinValue);   // 바뀐 것으로 보고 다시 읽게
            Check("잠긴 동안에도 알던 구간 그대로", VideoClips.For("C:\\v1.mp4").Count == 1);
        }
        VideoClips.Set("C:\\v9.mp4", one);
        typeof(VideoClips).GetField("map", S).SetValue(null, null);
        int left = 0; for (int i = 0; i < 3; i++) left += VideoClips.For("C:\\v" + i + ".mp4").Count;
        Check("그 뒤 다른 영상 구간을 저장해도 앞의 것 3개가 남음 (" + left + ")", left == 3 && VideoClips.For("C:\\v9.mp4").Count == 1);
        // 켜고 처음 읽을 때부터 못 읽음
        using (new FileStream(VideoClips.PathOf, FileMode.Open, FileAccess.Read, FileShare.None)) { typeof(VideoClips).GetField("map", S).SetValue(null, null); VideoClips.For("C:\\v1.mp4"); }
        VideoClips.Set("C:\\v8.mp4", one); typeof(VideoClips).GetField("map", S).SetValue(null, null);
        left = 0; for (int i = 0; i < 3; i++) left += VideoClips.For("C:\\v" + i + ".mp4").Count; Check("처음부터 못 읽었어도 남음 (" + left + ")", left == 3);

        foreach (bool hide in new bool[] { false, true })
        {
            string path = hide ? PhotoPrefs.HiddenPath : PhotoPrefs.FavoritesPath, n = hide ? "안 보기" : "즐겨찾기";
            for (int i = 0; i < 3; i++) if (hide) PhotoPrefs.Hide("C:\\p" + i + ".jpg"); else PhotoPrefs.SetFavorite("C:\\p" + i + ".jpg", true);
            typeof(PhotoPrefs).GetField(hide ? "hidden" : "fav", S).SetValue(null, null);
            using (new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.None)) { int k = (hide ? PhotoPrefs.Hidden : PhotoPrefs.Favorites).Count; }
            if (hide) PhotoPrefs.Hide("C:\\p9.jpg"); else PhotoPrefs.SetFavorite("C:\\p9.jpg", true);
            typeof(PhotoPrefs).GetField(hide ? "hidden" : "fav", S).SetValue(null, null);
            int c = (hide ? PhotoPrefs.Hidden : PhotoPrefs.Favorites).Count; Check(n + " 4개 모두 남음 (" + c + ")", c == 4);
        }
        HashSet<string> held = PhotoPrefs.Hidden; int before = held.Count; PhotoPrefs.Hide("C:\\new.jpg");
        Check("다른 스레드가 보고 있던 '안 보기' 목록은 건드리지 않음", held.Count == before && PhotoPrefs.Hidden.Count == before + 1);
        PhotoPrefs.ClearHidden();
    }

    // 4) 저장하다 꺼져서 잘린 장면 사진
    static void CutStill()
    {
        Console.WriteLine("4) 저장하다 꺼져 잘린 장면 사진");
        CVideo v = new CVideo(); Media.Video = v; string mp4 = Path.Combine(root, "ok.mp4"); File.WriteAllText(mp4, "v"); string err;
        string p = VideoStills.Get(mp4, 0, out err); Check("장면 사진을 만듦", p != null && Opens(p) && v.Frames == 1);
        VideoStills.Get(mp4, 0, out err); Check("두 번째는 만들어 둔 것을 씀", v.Frames == 1);
        byte[] all = File.ReadAllBytes(p);
        foreach (int keep in new int[] { all.Length / 2, 0 })
        {
            byte[] cut = new byte[keep]; Array.Copy(all, cut, keep); File.WriteAllBytes(p, cut);
            string q = VideoStills.Get(mp4, 0, out err); Check("잘렸으면(" + keep + "바이트) 다시 만듦", q != null && Opens(q));
        }
        File.WriteAllBytes(p, new byte[all.Length]); string z = VideoStills.Get(mp4, 0, out err); Check("0 으로 채워졌으면 다시 만듦", z != null && Opens(z));
        // 바탕화면 그림(jpg)도 같은 일: 만들어 둔 것이 잘렸으면 다시 그림
        string one = Path.Combine(root, "one"); Directory.CreateDirectory(one); Pic(Path.Combine(one, "a.png"), 3);
        CTarget t = new CTarget(); t.M = new MonitorInfo[] { Mon(1, "MON-J", 320, 180) }; Engine e = new Engine(); e.Target = t;
        StoredConfig c = new StoredConfig(); c.Defaults.Folder = one; c.Defaults.Orientation = "Any"; c.Defaults.Transition = "None"; c.Defaults.AnimateGif = false;
        e.ChangeAll(c, false, 0); string jpg = Engine.LoadState()["MON-J"].Rendered; e.ChangeAll(c, false, 0);
        Check("멀쩡하면 만들어 둔 바탕화면 그림을 다시 씀", File.ReadAllText(AppInfo.LogPath).Contains("[만들어 둔 화면 다시 씀]")); byte[] j = File.ReadAllBytes(jpg); byte[] h = new byte[j.Length / 2]; Array.Copy(j, h, h.Length); File.WriteAllBytes(jpg, h);
        e.ChangeAll(c, false, 0); Check("만들어 둔 바탕화면 그림도 잘렸으면 다시 그림", new FileInfo(jpg).Length == j.Length);
        // 옆 파일(.tmp)이 쌓이지 않음
        string old = Path.Combine(AppInfo.RenderDir, "x.jpg.tmp"), now = Path.Combine(AppInfo.RenderDir, "y.jpg.tmp"); File.WriteAllText(old, "a"); File.WriteAllText(now, "a"); File.SetLastWriteTimeUtc(old, DateTime.UtcNow.AddDays(-2));
        Engine.TrimFolder(AppInfo.RenderDir, 1L << 30, 600, null); Check("이틀 된 .tmp 는 지우고 방금 것은 둠", !File.Exists(old) && File.Exists(now));
    }

    // 7) 폴더 지켜보기가 끊긴 뒤, 예약·글귀 파일이 잠긴 동안
    static void Others()
    {
        Console.WriteLine("7) 폴더 지켜보기 · 예약 · 글귀");
        string dir = Path.Combine(root, "watch"); Directory.CreateDirectory(dir); Pic(Path.Combine(dir, "1.png"), 1);
        FolderIndex fi = new FolderIndex(); fi.Get(dir); object en = null;
        foreach (object v in ((System.Collections.IDictionary)typeof(FolderIndex).GetField("entries", BindingFlags.Instance | BindingFlags.NonPublic).GetValue(fi)).Values) en = v;
        FieldInfo wf = en.GetType().GetField("Watcher"); FileSystemWatcher w1 = (FileSystemWatcher)wf.GetValue(en);
        typeof(FileSystemWatcher).GetMethod("OnError", BindingFlags.Instance | BindingFlags.NonPublic).Invoke(w1, new object[] { new ErrorEventArgs(new IOException("끊김")) });
        fi.Get(dir); Check("끊기면 새로 지켜봄", wf.GetValue(en) != null && wf.GetValue(en) != (object)w1); fi.Clear();
        ProfileSchedule.Rule r = new ProfileSchedule.Rule(); r.Days = 127; r.Minute = 600; r.Profile = "낮"; ProfileSchedule.Save(new List<ProfileSchedule.Rule> { r }, true);
        bool on; Check("예약 저장하고 읽기", ProfileSchedule.Load(out on).Count == 1 && on);
        string q = Path.Combine(root, "글귀.txt"); File.WriteAllLines(q, new string[] { "하나", "둘" }, new UTF8Encoding(true)); int n0 = QuoteFile.Lines(q).Length;
        File.WriteAllLines(q, new string[] { "하나", "둘", "셋" }, new UTF8Encoding(true));
        using (new FileStream(q, FileMode.Open, FileAccess.Read, FileShare.None)) Check("글귀 파일이 잠긴 동안에도 글귀가 사라지지 않음", n0 == 2 && QuoteFile.Lines(q).Length == 2);
        Check("풀리면 새 내용", QuoteFile.Lines(q).Length == 3);
        // 상태: 지금 꺼져 있는 모니터의 기억
        Dictionary<string, MonitorState> st = new Dictionary<string, MonitorState>(StringComparer.OrdinalIgnoreCase); MonitorState ms = new MonitorState(); ms.LastPath = "a.jpg"; st["OFF"] = ms; Engine.SaveState(st);
        st.Clear(); st["ON"] = ms; Engine.SaveState(st); Check("상태를 못 읽은 뒤 저장해도 꺼져 있는 모니터 기억이 남음", Engine.LoadState().ContainsKey("OFF") && Engine.LoadState().ContainsKey("ON"));
    }

    // 5) 이름순(차례대로)
    static void Order()
    {
        Console.WriteLine("5) 차례대로");
        List<string> items = new List<string>(); foreach (string f in new string[] { "C:\\a.mp4", "C:\\b.mp4" }) for (int i = 1; i <= 12; i++) items.Add(f + "?" + i); items.Add("C:\\c.jpg");
        Check("구간이 12개여도 하나도 안 빠지고 순서대로", Walk(items, "Folder"));
        Check("인터넷 목록은 적힌 순서대로", Walk(new List<string> { "http://n/z.jpg", "http://n/a.jpg", "http://n/m.jpg", "http://n/b.jpg" }, "Url"));
        // 지난번 것이 없어졌으면 그다음 이름부터
        Engine e = new Engine(); MonitorSetting ms = MonitorSetting.CreateDefault(); ms.Order = "Sequential"; ms.Layout = "Single"; ms.Orientation = "Any"; bool col;
        List<string> l = new List<string> { "C:\\1.jpg", "C:\\3.jpg", "C:\\5.jpg" };
        string r = e.Choose(l, ms, Mon(1, "x", 100, 50), "C:\\2.jpg", new List<string>(), "", delegate (string s) { return s; }, out col)[0]; Check("지난번 사진이 지워졌으면 그다음 이름부터: " + r, r == "C:\\3.jpg");
        r = e.Choose(new List<string> { "C:\\a.mp4?1", "C:\\a.mp4?2", "C:\\a.mp4?11" }, ms, Mon(1, "x", 100, 50), "C:\\a.mp4?10", new List<string>(), "", delegate (string s) { return s; }, out col)[0]; Check("구간 번호는 숫자로 견줌: " + r, r == "C:\\a.mp4?11");
    }
    static bool Walk(List<string> items, string source)
    {
        Engine e = new Engine(); MonitorSetting ms = MonitorSetting.CreateDefault(); ms.Order = "Sequential"; ms.Layout = "Single"; ms.Orientation = "Any"; ms.Source = source;
        string last = items[items.Count - 1]; bool col;
        for (int k = 0; k < items.Count * 2; k++)
        {
            last = e.Choose(items, ms, Mon(1, "x", 100, 50), last, new List<string>(), "", delegate (string s) { return s; }, out col)[0];
            if (last != items[k % items.Count]) { Console.WriteLine("    " + (k + 1) + "번째: " + last + " (나와야 할 것 " + items[k % items.Count] + ")"); return false; }
        }
        return true;
    }

    // 6) 정각을 기다리는 사이에 시계가 뒤로 감
    static void ClockBack()
    {
        FieldInfo f = typeof(Engine).GetField("MaxWaitMs", S); Console.WriteLine("6) 기다리는 사이 시계가 뒤로 감");
        if (f == null) { Check("오래 기다리지 않게 하는 한도가 있음", false); return; }
        object was = f.GetValue(null); f.SetValue(null, 400);
        CTarget t = new CTarget(); t.M = new MonitorInfo[] { Mon(1, "MON-J", 320, 180) }; Engine e = new Engine(); e.Target = t;
        StoredConfig c = new StoredConfig(); c.Defaults.Folder = Path.Combine(root, "pics"); c.Defaults.Orientation = "Any"; c.Defaults.Transition = "None"; c.Defaults.AnimateGif = false;
        System.Diagnostics.Stopwatch w = System.Diagnostics.Stopwatch.StartNew(); e.ChangeAll(c, false, 0, DateTime.Now.AddHours(1)); Check("한 시간을 기다리지 않고 바꿈 (" + w.ElapsedMilliseconds + "ms)", w.ElapsedMilliseconds < 10000 && t.Sets == 1);
        f.SetValue(null, was); Check("평소 한도는 1분", (int)was == 60000);
    }

    [STAThread]
    static int Main(string[] args)
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        Thread dog = new Thread(delegate () { Thread.Sleep(240000); Console.WriteLine("  실패 4분 안에 안 끝남"); Environment.Exit(9); }); dog.IsBackground = true; dog.Start();
        root = Path.GetFullPath(args.Length > 0 ? args[0] : "core-run"); if (Directory.Exists(root)) Directory.Delete(root, true);
        AppInfo.Dir = Path.Combine(root, "data"); Directory.CreateDirectory(AppInfo.Dir); Application.EnableVisualStyles(); Theme.Init();
        foreach (Action a in new Action[] { OneMonitor, Stuck, BackAcrossSource, Locked, CutStill, Order, ClockBack, Others })
            try { a(); } catch (Exception ex) { Check(a.Method.Name + " 오류: " + ex, false); }
        Console.WriteLine(fails == 0 ? "모두 통과" : "실패 " + fails + "개"); Environment.Exit(fails == 0 ? 0 : 1); return 0;
    }
}
