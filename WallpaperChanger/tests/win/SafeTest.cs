// 6.9.3 전체 검수에서 고친 것: 설정 저장 · 날짜별 기록 · 글꼴 잠금 · 모니터별 멈춤 · 못 연 영상 · GIF 장면 수 · 아이콘 핸들 · 조종 통로 · 자동 실행
// 빌드: csc /r:WallpaperChanger2.exe /r:System.Drawing.dll /r:System.Windows.Forms.dll SafeTest.cs   실행: SafeTest.exe <작업 폴더> [GIF 폴더]
using System; using System.Collections.Generic; using System.Diagnostics; using System.Drawing; using System.IO; using System.IO.Pipes; using System.Reflection;
using System.Runtime.InteropServices; using System.Text; using System.Threading; using WallpaperChanger;
static class ST
{
    static int fails;
    static void Check(string n, bool ok) { Console.WriteLine((ok ? "  통과 " : "  실패 ") + n); if (!ok) fails++; }
    static bool Win { get { return Environment.OSVersion.Platform == PlatformID.Win32NT; } }
    static string LogText() { return File.Exists(AppInfo.LogPath) ? File.ReadAllText(AppInfo.LogPath) : ""; }
    [DllImport("user32.dll")] static extern int GetGuiResources(IntPtr process, int flags);

    static int Main(string[] args)
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        Thread dog = new Thread(delegate () { Thread.Sleep(240000); Console.WriteLine("  실패 4분 안에 안 끝남"); Environment.Exit(9); }); dog.IsBackground = true; dog.Start();
        string root = Path.GetFullPath(args.Length > 0 ? args[0] : "safe-run");
        if (Directory.Exists(root)) Directory.Delete(root, true);
        AppInfo.Dir = Path.Combine(root, "data"); Directory.CreateDirectory(AppInfo.Dir);
        string gifs = args.Length > 1 ? args[1] : null;
        Run("1) 설정·상태를 몰아서 저장하고 읽기", Storm);
        Run("2) 저장하다 꺼진 흔적", Recover);
        Run("3) 날짜별 기록", Logs);
        Run("4) 글꼴 폴더가 바뀌는 순간", delegate { Fonts(root); });
        Run("5) 모니터 하나만 멈춤은 모니터로 기억", Hold);
        Run("6) 못 연 영상", delegate { Bad(root); });
        Run("7) GIF 장면 수 기억 · 중간이 깨진 GIF", delegate { Gifs(root, gifs); });
        Run("8) 아이콘 핸들", Icons);
        if (Win) Run("9) 조종 통로에 말 없는 상대", Pipe);
        if (Win && Environment.GetEnvironmentVariable("GITHUB_ACTIONS") == "true") Run("10) 자동 실행 하나로 (시험기에서만)", Auto);
        Console.WriteLine(fails == 0 ? "모두 통과" : "실패 " + fails + "개");
        Environment.Exit(fails == 0 ? 0 : 1);
        return 0;
    }

    static void Run(string name, Action a)
    {
        Console.WriteLine(name);
        Stopwatch sw = Stopwatch.StartNew();
        try { a(); } catch (Exception ex) { Check("예외 없이 끝남 - " + ex, false); }
        Console.WriteLine("  (" + sw.ElapsedMilliseconds + "ms)");
    }

    // 엔진 스레드의 상태 저장 + 화면 스레드의 글자 값 + 설정 저장 + 프로필 바꾸기를 읽기와 같이
    static void Storm()
    {
        Dictionary<string, MonitorState> st = new Dictionary<string, MonitorState>();
        for (int i = 0; i < 3; i++) { MonitorState m = new MonitorState(); m.LastPath = "p" + i; m.Rendered = "r" + i; m.Key = "k"; m.Picks = "x"; st["mon" + i] = m; }
        Engine.SaveState(st); Engine.SetText("Theme", "Dark"); Engine.SetText("Profile", "A");
        StoredConfig c = new StoredConfig(); c.IntervalSeconds = 777; c.Defaults.Folder = "D:\\my folder"; ConfigStore.Save(c);
        string err; Check("프로필 저장", Profiles.Save("시험", out err));
        bool stop = false; int noMon = 0, noText = 0, noCfg = 0, reads = 0, saves = 0, oops = 0, noFile = 0; string first = null;
        List<Thread> ts = new List<Thread>();
        Action<Action> loop = delegate (Action body)
        {
            Thread t = new Thread(delegate () { while (!stop) { try { body(); } catch (Exception ex) { Interlocked.Increment(ref oops); if (first == null) first = ex.ToString(); } Thread.Sleep(1); } });
            t.IsBackground = true; ts.Add(t); t.Start();
        };
        int n = 0;
        loop(delegate { Engine.SaveState(st); Interlocked.Increment(ref saves); });
        loop(delegate { Engine.SetText("PlayerPos", (n++) + ",0"); });
        loop(delegate { ConfigStore.Save(c); Thread.Sleep(5); });
        loop(delegate { string e2; if (!Profiles.Apply("시험", out e2)) throw new Exception(e2); Thread.Sleep(5); });
        loop(delegate { reads++; if (Engine.LoadState().Count < 3) noMon++; if (Engine.GetText("Theme") != "Dark" || Engine.GetText("Profile") != "A") noText++; });
        loop(delegate { StoredConfig g = ConfigStore.Load(); if (g.IntervalSeconds != 777 || g.Defaults.Folder != "D:\\my folder") noCfg++; });
        // 다른 프로그램(모아 등)이 상태 파일을 읽는 것 흉내
        Dictionary<string, object> js = new Dictionary<string, object>(); js["format"] = "wallpaper-status"; StatusFile.Write(js);
        loop(delegate { StatusFile.Write(js); });
        loop(delegate { try { using (FileStream f = new FileStream(StatusFile.Path_, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete)) { } } catch (FileNotFoundException) { noFile++; } catch (IOException) { } catch (UnauthorizedAccessException) { } });
        Thread.Sleep(6000); stop = true; foreach (Thread t in ts) t.Join(5000);
        Console.WriteLine("  상태 저장 " + saves + "번, 읽기 " + reads + "번, 오류 " + oops + (first != null ? " " + first : ""));
        Check("모니터 정보가 빠진 채 읽힌 적 없음 (" + noMon + ")", noMon == 0 && reads > 50);
        Check("테마·프로필 이름이 사라진 적 없음 (" + noText + ")", noText == 0);
        Check("설정이 기본값으로 읽힌 적 없음 (" + noCfg + ")", noCfg == 0);
        Check("오류 없음", oops == 0);
        if (Win) Check("상태 파일이 없는 순간이 없음 (" + noFile + ")", noFile == 0);
        Check("임시 파일이 안 남음", Directory.GetFiles(AppInfo.Dir, "*.tmp").Length == 0);
        Check("직전 설정 .bak 이 있음", File.Exists(AppInfo.SettingsPath + ".bak"));
    }

    static void Recover()
    {
        StoredConfig c = new StoredConfig(); c.IntervalSeconds = 900; ConfigStore.Save(c); c.IntervalSeconds = 1000; ConfigStore.Save(c);
        string p = AppInfo.SettingsPath;
        File.Move(p, p + ".tmp");
        Check("옮기기 직전에 꺼짐 → 새로 쓴 것으로", ConfigStore.Load().IntervalSeconds == 1000 && File.Exists(p) && !File.Exists(p + ".tmp"));
        File.WriteAllBytes(p, new byte[4096]);
        Check("0 으로 채워진 파일 (정전) → 직전 것으로", ConfigStore.Load().IntervalSeconds == 900);
        File.WriteAllBytes(p, new byte[0]);
        Check("빈 파일 → 직전 것으로", ConfigStore.Load().IntervalSeconds == 900);
        File.Delete(p);
        Check("사용자가 지운 것은 되살리지 않음 (처음 설정으로)", !ConfigStore.Load().Exists && !File.Exists(p));
        File.WriteAllText(p, "IntervalSeconds=1234\r\n", Encoding.Unicode);
        Check("메모장 '유니코드' 저장도 그대로 읽음", ConfigStore.Load().IntervalSeconds == 1234);
        // 메모장처럼 잠깐 열고 있어도
        ConfigStore.Save(c);
        FileStream hold = new FileStream(p, FileMode.Open, FileAccess.Read, FileShare.Read);
        Thread rel = new Thread(delegate () { Thread.Sleep(120); hold.Dispose(); }); rel.Start();
        c.IntervalSeconds = 1111; ConfigStore.Save(c); rel.Join();
        Check("다른 프로그램이 잠깐 붙잡고 있어도 저장됨", ConfigStore.Load().IntervalSeconds == 1111);
    }

    static void Logs()
    {
        string f = Log.Folder; Directory.CreateDirectory(f);
        DateTime now = DateTime.Now;
        string today = Path.Combine(f, now.ToString("yyyy-MM-dd") + ".txt");
        foreach (int d in new int[] { 1, 14, 15, 40 }) File.WriteAllText(Path.Combine(f, now.AddDays(-d).ToString("yyyy-MM-dd") + ".txt"), "x");
        File.WriteAllText(Path.Combine(f, now.AddDays(-20).ToString("yyyy-MM-dd") + " 앞부분.txt"), "x");
        File.WriteAllText(Path.Combine(f, "내 메모.txt"), "x");
        File.WriteAllText(Path.Combine(AppInfo.Dir, "log.txt"), "옛 기록");
        typeof(Log).GetField("opened", BindingFlags.Static | BindingFlags.NonPublic).SetValue(null, "");   // 날짜가 바뀐 것처럼
        Log.Write("한글 기록 한 줄");
        Check("오늘 파일에 적힘", LogText().Contains("한글 기록 한 줄") && AppInfo.LogPath == today);
        Check("14일까지는 남음", File.Exists(Path.Combine(f, now.AddDays(-1).ToString("yyyy-MM-dd") + ".txt")) && File.Exists(Path.Combine(f, now.AddDays(-14).ToString("yyyy-MM-dd") + ".txt")));
        Check("15일부터는 지움", !File.Exists(Path.Combine(f, now.AddDays(-15).ToString("yyyy-MM-dd") + ".txt")) && !File.Exists(Path.Combine(f, now.AddDays(-40).ToString("yyyy-MM-dd") + ".txt")) && Directory.GetFiles(f, "*앞부분.txt").Length == 0);
        Check("날짜 이름이 아닌 파일은 안 건드림", File.Exists(Path.Combine(f, "내 메모.txt")));
        Check("예전 log.txt 는 기록 폴더로 옮김", !File.Exists(Path.Combine(AppInfo.Dir, "log.txt")) && Directory.GetFiles(f, "* 예전 log.txt").Length == 1);
        using (FileStream fs = new FileStream(today, FileMode.Append)) fs.SetLength(21L * 1024 * 1024);
        Log.Write("큰 파일 다음 줄");
        Check("하루 치가 20MB 를 넘으면 앞부분을 따로", new FileInfo(today).Length < 1000 && File.Exists(Path.Combine(f, now.ToString("yyyy-MM-dd") + " 앞부분.txt")) && LogText().Contains("큰 파일 다음 줄"));
    }

    static void Fonts(string root)
    {
        string src = null;
        foreach (string d in new string[] { Environment.GetFolderPath(Environment.SpecialFolder.Fonts), "/usr/share/fonts" })
            if (src == null && !string.IsNullOrEmpty(d) && Directory.Exists(d))
                foreach (string x in Directory.GetFiles(d, "*.ttf", SearchOption.AllDirectories)) if (new FileInfo(x).Length < 400000) { src = x; break; }
        if (src == null) { Console.WriteLine("  (글꼴 파일이 없어 건너뜀)"); return; }
        string fd = Path.Combine(root, "fonts"); Directory.CreateDirectory(fd);
        string a = Path.Combine(fd, "a.ttf"); File.Copy(src, a); File.SetAttributes(a, FileAttributes.Normal);
        OverlayFonts.Folder = fd; OverlayFonts.Refresh(true);
        long p1 = 0, p2 = 0; bool stop = false;
        // 6.9.5: 글꼴 모음은 버리지 않게 되어 있어서(이미 그린 꾸미기가 씀) 쉬지 않고 4만 번을 다시 읽으면 시험기 메모리를 다 써서 멈춘 것처럼 보였음 → 네 번에 한 번 쉼
        long mem0 = System.Diagnostics.Process.GetCurrentProcess().PrivateMemorySize64;
        Thread w = new Thread(delegate () { int n = 0; while (!stop) { try { File.SetLastWriteTimeUtc(a, DateTime.UtcNow.AddSeconds(n++)); } catch (Exception) { } OverlayFonts.Refresh(true); Interlocked.Increment(ref p1); if (n % 4 == 0) Thread.Sleep(1); } }); w.IsBackground = true;
        Thread f = new Thread(delegate () { int n = 0; while (!stop) { OverlayLayer.FamilyOf("no such font " + (n++)); Interlocked.Increment(ref p2); } }); f.IsBackground = true;
        w.Start(); f.Start();
        long l1 = -1, l2 = -1; bool dead = false;
        for (int i = 0; i < 7 && !dead; i++)
        {
            Thread.Sleep(3000);
            long x = Interlocked.Read(ref p1), y = Interlocked.Read(ref p2);
            if (x == l1 && y == l2) dead = true;
            l1 = x; l2 = y;
        }
        stop = true;
        long mb = (System.Diagnostics.Process.GetCurrentProcess().PrivateMemorySize64 - mem0) >> 20;
        Console.WriteLine("  글꼴 파일 " + (new FileInfo(src).Length >> 10) + "KB, 다시 읽기 " + l1 + "번에 메모리 +" + mb + "MB");
        Check("21초 동안 안 멈춤 (다시 읽기 " + l1 + "번, 찾기 " + l2 + "번)", !dead);
    }

    static void Hold()
    {
        MonitorHold.ClearAll();
        MonitorHold.Set("AOC", 0, false);
        Check("멈춘 모니터만", MonitorHold.PhotoHeld("AOC") && !MonitorHold.PhotoHeld("LG") && !MonitorHold.MotionHeld("AOC"));
        MonitorHold.Set("LG", 30, true);
        Check("방해 금지는 움직임도", MonitorHold.MotionHeld("LG") && MonitorHold.Held().Length == 2 && MonitorHold.Describe("LG").StartsWith("방해 금지"));
        Check("없는 모니터는 멈춤 아님", !MonitorHold.PhotoHeld(null) && MonitorHold.Until("없음") == null);
        Check("모두 풀기", MonitorHold.ClearAll() && MonitorHold.Held().Length == 0);
    }

    static void Bad(string root)
    {
        string v = Path.Combine(root, "복사 중.mp4"); File.WriteAllBytes(v, new byte[100]);
        VideoClips.MarkBad(v, "시험");
        Check("못 연 영상은 빠짐", VideoClips.IsBad(v) && VideoClips.Expand(new List<string>(new string[] { v }), true).Count == 0);
        File.WriteAllBytes(v, new byte[200]);
        Check("복사가 끝나 파일이 바뀌면 바로 다시", !VideoClips.IsBad(v) && VideoClips.Expand(new List<string>(new string[] { v }), true).Count == 1);
        Check("모르는 영상은 그대로", !VideoClips.IsBad(Path.Combine(root, "다른.mp4")));
    }

    static void Gifs(string root, string gifs)
    {
        string big = null;
        if (gifs != null && Directory.Exists(gifs)) foreach (string x in Directory.GetFiles(gifs, "*.gif", SearchOption.AllDirectories)) if (big == null || new FileInfo(x).Length > new FileInfo(big).Length) big = x;
        if (big == null) { Console.WriteLine("  (GIF 가 없어 건너뜀)"); return; }
        Stopwatch sw = Stopwatch.StartNew(); int n1 = GifFrames.FrameCount(big); double t1 = sw.Elapsed.TotalMilliseconds;
        sw.Restart(); int n2 = GifFrames.FrameCount(big); double t2 = sw.Elapsed.TotalMilliseconds;
        Console.WriteLine("  " + Path.GetFileName(big) + " " + new FileInfo(big).Length / 1048576 + "MB: 처음 " + t1.ToString("0.0") + "ms, 기억 " + t2.ToString("0.00") + "ms");
        Check("장면 수가 같음 (" + n1 + ")", n1 > 1 && n1 == n2);
        FileFacts.Flush();
        typeof(FileFacts).GetField("map", BindingFlags.Static | BindingFlags.NonPublic).SetValue(null, null);
        int w, h, fr;
        Check("다시 켜도 기억함", FileFacts.TryGetFrames(FileFacts.StampOf(big), out w, out h, out fr) && fr == n1 && w > 0 && h > 0);
        int ow, oh, pw, ph;
        using (Image im = Image.FromFile(big)) Check("기억한 크기 = 진짜 크기", GifFrames.Plan(big, GifFrames.MaxBytes, out ow, out oh, out pw, out ph) && ow == im.Width && oh == im.Height && pw <= ow);
        // 예전(6.9.2) 형식도 그대로 읽음
        File.WriteAllText(FileFacts.FilePath, "# WallpaperChanger fileinfo 1\r\n" + big + "\t" + FileFacts.StampOf(big).Ticks + "\t" + FileFacts.StampOf(big).Length + "\t640\t1138\t0\t0\t" + (int)(DateTime.UtcNow.Ticks / TimeSpan.TicksPerDay) + "\r\n# end 1\r\n", new UTF8Encoding(false));
        typeof(FileFacts).GetField("map", BindingFlags.Static | BindingFlags.NonPublic).SetValue(null, null);
        double sec; int rot;
        Check("예전 fileinfo.txt 도 읽음 (장면 수는 다시 셈)", FileFacts.TryGet(FileFacts.StampOf(big), out w, out h, out sec, out rot) && w == 640 && !FileFacts.TryGetFrames(FileFacts.StampOf(big), out w, out h, out fr) && GifFrames.FrameCount(big) == n1);
        // 가운데부터 쓰레기인 GIF: 기다림이 끝나야 함
        string broken = Path.Combine(root, "broken.gif"); byte[] d = File.ReadAllBytes(big);
        Random r = new Random(1); for (int i = d.Length / 2; i < d.Length; i++) d[i] = (byte)r.Next(256);
        File.WriteAllBytes(broken, d);
        GifFrames g = null; try { g = GifFrames.LoadProgressive(broken, 0, 0, 5000); } catch (Exception ex) { Console.WriteLine("  (열지 못함: " + ex.Message + ")"); }
        if (g != null) { for (int i = 0; i < 300 && !g.Complete; i++) Thread.Sleep(100); Check("깨진 GIF 도 풀린 데까지로 끝남 (" + g.Ready + "/" + g.Count + "장)", g.Complete && g.Count >= 1); g.Cancel(); }
        else Console.WriteLine("  (깨진 GIF 는 첫 장면도 못 풀어 재생 안 함)");
    }

    static void Icons()
    {
        if (!Win) { Console.WriteLine("  (윈도우에서만)"); return; }
        IntPtr me = Process.GetCurrentProcess().Handle;
        AppIcon.CreateIcon(32).Dispose();
        int u0 = GetGuiResources(me, 1), g0 = GetGuiResources(me, 0);
        for (int i = 0; i < 300; i++) using (Icon ic = AppIcon.CreateIcon(32)) if (ic.Width != 32) throw new Exception("크기 " + ic.Width);
        int u1 = GetGuiResources(me, 1), g1 = GetGuiResources(me, 0);
        Check("300번 만들고 버려도 핸들이 안 늘어남 (USER " + u0 + " → " + u1 + ", GDI " + g0 + " → " + g1 + ")", u1 - u0 < 10 && g1 - g0 < 10);
        using (Icon ic = AppIcon.CreateIcon(32)) using (Bitmap b = ic.ToBitmap()) { bool any = false; for (int x = 0; x < 32; x++) if (b.GetPixel(x, 16).A > 0) any = true; Check("그림이 들어 있음", any); }
    }

    static void Pipe()
    {
        ControlPipe.Start(delegate (string line) { return ControlPipe.Reply(true, "받음 " + line); });
        Check("보통 명령", ControlPipe.Send("ping", 3000).Contains("받음 ping"));
        using (NamedPipeClientStream quiet = new NamedPipeClientStream(".", ControlPipe.Name, PipeDirection.InOut))
        {
            quiet.Connect(3000);
            Stopwatch sw = Stopwatch.StartNew(); string r = "";
            try { r = ControlPipe.Send("next", 9000); } catch (Exception ex) { r = ex.Message; }
            Check("말 없는 상대가 붙어 있어도 다음 명령을 받음 (" + sw.ElapsedMilliseconds + "ms): " + r, r.Contains("받음 next") && sw.ElapsedMilliseconds < 8500);
        }
        for (int i = 0; i < 20; i++) if (!ControlPipe.Send("n" + i, 3000).Contains("받음 n" + i)) { Check("이어서 20번", false); return; }
        Check("이어서 20번", true);
        ControlPipe.Stop();
    }

    static void Auto()
    {
        const string run = @"Software\Microsoft\Windows\CurrentVersion\Run";
        Autostart.Set(false); Engine.SetText("AutoStart", "");
        Autostart.Check();
        Check("꺼 두었으면 켤 때 등록하지 않음", !Autostart.IsEnabled());
        // 6.9.2 에서 올라온 경우: 레지스트리에만 있음
        using (Microsoft.Win32.RegistryKey k = Microsoft.Win32.Registry.CurrentUser.CreateSubKey(run)) k.SetValue("WallpaperChanger", "\"x.exe\" /background");
        Autostart.Check();
        object left; using (Microsoft.Win32.RegistryKey k = Microsoft.Win32.Registry.CurrentUser.OpenSubKey(run)) left = k.GetValue("WallpaperChanger");
        Check("예전 레지스트리 → 작업 스케줄러 하나로 (메모: " + Autostart.LastNote + ")", LogonTask.Registered && left == null && Engine.GetText("AutoStart") == "1");
        string why; LogonTask.Set(false, out why);
        Check("작업이 없어짐", !LogonTask.Registered);
        Autostart.Check();
        Check("켤 때 다시 등록", LogonTask.Registered);
        Autostart.Set(false);
        Check("끄면 지워지고 다음에 켜도 그대로", !LogonTask.Registered && Engine.GetText("AutoStart") == "0");
        Autostart.Check(); Check("끈 것을 되살리지 않음", !LogonTask.Registered);
        foreach (string l in LogText().Split('\n')) if (l.Contains("자동 실행") || l.Contains("작업 스케줄러")) Console.WriteLine("  | " + l.Trim());
    }
}
