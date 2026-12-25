// 6.9.3: 탐색기가 다시 켜질 때 (가짜 그래픽카드 창 GpuStub). 진짜 확인은 PC 기록
//  바탕화면 창이 잠깐 없는 동안 CPU 로 넘어가지 않고 기다렸다가 그래픽카드로 다시 붙는지, 재생 중 오류가 프로그램을 끄지 않는지
using System; using System.Collections.Generic; using System.Drawing; using System.IO; using System.Reflection; using System.Threading; using WallpaperChanger;
static class HoT
{
    static int fails;
    static void Check(string n, bool ok) { Console.WriteLine((ok ? "  통과 " : "  실패 ") + n); if (!ok) fails++; }
    const BindingFlags BF = BindingFlags.Instance | BindingFlags.NonPublic;
    static string LogText() { return File.Exists(AppInfo.LogPath) ? File.ReadAllText(AppInfo.LogPath) : ""; }
    static int Main(string[] a)
    {
        string root = Path.GetFullPath(a[0]); if (Directory.Exists(root)) Directory.Delete(root, true);
        AppInfo.Dir = Path.Combine(root, "data"); Directory.CreateDirectory(AppInfo.RenderDir);
        MonitorInfo m = new MonitorInfo(); m.Index = 1; m.Id = "MON"; m.Width = 640; m.Height = 360;
        string back = Path.Combine(root, "back.jpg"); using (Bitmap b = new Bitmap(640, 360)) b.Save(back, System.Drawing.Imaging.ImageFormat.Jpeg);
        GifPlan plan = new GifPlan(); plan.Monitor = m; plan.Files.Add(a[1]); plan.Files.Add(a[1]); plan.Clips.Add(null); plan.Clips.Add(null); plan.Collage = true; plan.Rendered = back; plan.Fit = "Crop"; plan.Background = "Black";
        GifAnimator an = new GifAnimator();
        an.Start(an.Prepare(plan));
        object player = ((System.Collections.IDictionary)typeof(GifAnimator).GetField("players", BF).GetValue(an))["MON"];
        Type pt = player.GetType();
        MethodInfo tick = pt.GetMethod("Tick", BF);
        FieldInfo last = pt.GetField("lastCheck", BF);
        Action beat = delegate { last.SetValue(player, double.NegativeInfinity); tick.Invoke(player, null); };
        Func<bool> onGpu = delegate { return (bool)pt.GetProperty("OnGpu").GetValue(player, null); };
        Check("처음엔 그래픽카드로", onGpu());
        beat();
        GpuView.HostDown = true; GpuView.KillAll();
        for (int i = 0; i < 5; i++) beat();
        Check("바탕화면 창이 없는 동안: 고장으로 치지 않음", !GpuView.Broken && !onGpu());
        GpuView.HostDown = false;
        beat();
        Check("다시 나타나면 그래픽카드로 다시 붙음", onGpu() && !GpuView.Broken);
        string log = LogText();
        Check("기록: 기다림 한 번, 다시 붙임 한 번", log.Split(new string[] { "바탕화면 창이 잠깐 없어서" }, StringSplitOptions.None).Length == 2 && log.Contains("다시 붙였습니다. (그래픽카드)"));
        // 재생 중 오류: 꾸미기 자리에 null 을 넣어 일부러 터뜨림
        FieldInfo tiles = pt.GetField("tiles", BF); object keep = tiles.GetValue(player);
        tiles.SetValue(player, null);
        bool threw = false; try { beat(); beat(); beat(); } catch (Exception ex) { threw = true; Console.WriteLine(ex.InnerException); }
        Check("재생 오류가 밖으로 안 나감 (프로그램이 안 꺼짐), 기록은 1분에 한 번", !threw && LogText().Split(new string[] { "재생 오류" }, StringSplitOptions.None).Length == 2);
        tiles.SetValue(player, keep);
        beat();
        Check("그다음엔 이어서 재생", (int)pt.GetField("tickErrors", BF).GetValue(player) == 0 && onGpu());
        Console.WriteLine(fails == 0 ? "모두 통과" : "실패 " + fails + "개");
        Environment.Exit(fails); return 0;
    }
}
