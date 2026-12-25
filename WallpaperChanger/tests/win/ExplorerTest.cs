// 6.9.3: 진짜 탐색기(explorer)를 껐다 켜도 재생이 이어지는지 (전체 검수 7·8번). 시험기(GitHub Actions)에서만 돌림 — 바탕화면을 껐다 켜기 때문
// 빌드: csc /r:WallpaperChanger2.exe /r:System.Drawing.dll /r:System.Windows.Forms.dll ExplorerTest.cs   실행: ExplorerTest.exe <작업 폴더> <GIF 폴더>
using System; using System.Collections.Generic; using System.Diagnostics; using System.Drawing; using System.Drawing.Imaging; using System.IO; using System.Reflection; using System.Threading; using WallpaperChanger;
static class ET
{
    static int fails;
    static void Check(string n, bool ok) { Console.WriteLine((ok ? "  통과 " : "  실패 ") + n); if (!ok) fails++; }
    const BindingFlags BF = BindingFlags.Instance | BindingFlags.NonPublic;
    static string LogText() { try { return File.Exists(AppInfo.LogPath) ? File.ReadAllText(AppInfo.LogPath) : ""; } catch (IOException) { return ""; } }
    static bool Broken() { return (bool)typeof(GifAnimator).Assembly.GetType("WallpaperChanger.GpuView").GetField("Broken").GetValue(null); }
    static int Explorers() { return Process.GetProcessesByName("explorer").Length; }

    [STAThread]
    static int Main(string[] args)
    {
        Console.OutputEncoding = new System.Text.UTF8Encoding(false);
        if (Environment.GetEnvironmentVariable("GITHUB_ACTIONS") != "true") { Console.WriteLine("시험기에서만 돌려요"); return 0; }
        Thread dog = new Thread(delegate () { Thread.Sleep(240000); Console.WriteLine("  실패 4분 안에 안 끝남"); Environment.Exit(9); }); dog.IsBackground = true; dog.Start();
        string root = Path.GetFullPath(args[0]); if (Directory.Exists(root)) Directory.Delete(root, true);
        AppInfo.Dir = Path.Combine(root, "data"); Directory.CreateDirectory(AppInfo.RenderDir);
        string gif = null; foreach (string x in Directory.GetFiles(args[1], "*.gif", SearchOption.AllDirectories)) if (gif == null || new FileInfo(x).Length > new FileInfo(gif).Length) gif = x;
        Desktop.EnableDpiAwareness();
        MonitorInfo m = Desktop.GetMonitors()[0];
        string back = Path.Combine(root, "back.jpg"); using (Bitmap b = new Bitmap(m.Width, m.Height)) { using (Graphics g = Graphics.FromImage(b)) g.Clear(Color.SteelBlue); b.Save(back, ImageFormat.Jpeg); }
        Console.WriteLine("  모니터 " + m.Width + "x" + m.Height + ", 탐색기 " + Explorers() + "개, " + DesktopHost.Describe());
        GifPlan plan = new GifPlan(); plan.Monitor = m; plan.Files.Add(gif); plan.Files.Add(gif); plan.Clips.Add(null); plan.Clips.Add(null); plan.Collage = true; plan.Rendered = back; plan.Fit = "Crop"; plan.Background = "Black";
        GifAnimator an = new GifAnimator();
        an.Start(an.Prepare(plan));
        Thread.Sleep(3000);
        bool playing = an.IsPlaying(m.Id);
        foreach (string l in LogText().Split('\n')) if (l.Trim().Length > 0) Console.WriteLine("  | " + l.Trim());
        Check("재생 창이 뜸", playing);
        if (playing)
        {
            object player = ((System.Collections.IDictionary)typeof(GifAnimator).GetField("players", BF).GetValue(an))[m.Id];
            PropertyInfo onGpu = player.GetType().GetProperty("OnGpu"), alive = player.GetType().GetProperty("Alive");
            bool gpu0 = (bool)onGpu.GetValue(player, null);
            Console.WriteLine("  처음: " + (gpu0 ? "그래픽카드" : "CPU") + "로 그림");
            for (int round = 1; round <= 2; round++)
            {
                int len = LogText().Length;
                foreach (Process p in Process.GetProcessesByName("explorer")) { try { p.Kill(); p.WaitForExit(5000); } catch (Exception ex) { Console.WriteLine("  (끄기: " + ex.Message + ")"); } }
                Thread.Sleep(3000);
                bool aliveWhile = (bool)alive.GetValue(player, null);
                if (Explorers() == 0) Process.Start("explorer.exe");
                string add = "";
                for (int i = 0; i < 60; i++) { Thread.Sleep(500); add = LogText().Substring(len); if (add.Contains("다시 붙였습니다") && (bool)alive.GetValue(player, null)) break; }
                Thread.Sleep(1500);
                bool gpu1 = (bool)onGpu.GetValue(player, null);
                foreach (string l in add.Split('\n')) if (l.Trim().Length > 0) Console.WriteLine("  | " + l.Trim());
                Check(round + "번째: 탐색기를 껐다 켠 뒤 재생 창이 다시 붙음 (꺼진 동안 창 " + (aliveWhile ? "있음" : "없음") + ")", (bool)alive.GetValue(player, null));
                Check(round + "번째: 그리는 방법이 그대로 (" + (gpu1 ? "그래픽카드" : "CPU") + ")", gpu1 == gpu0 && (!gpu0 || !Broken()));
            }
            an.Stop(m.Id);
        }
        Console.WriteLine(fails == 0 ? "모두 통과" : "실패 " + fails + "개");
        Environment.Exit(fails == 0 ? 0 : 1); return 0;
    }
}
