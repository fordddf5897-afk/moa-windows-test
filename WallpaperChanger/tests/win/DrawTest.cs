// 6.9.7: 꾸미기(시계·글귀·장식) 그리기를 읽으며 찾은 버그 — 글귀가 나타날 때 튐, 장식이 화면 끝에서 뚝 사라짐, 글꼴 폴더를 바꾼 뒤, 다시 쓰기, 비운 글귀 등
// 빌드: csc /r:WallpaperChanger2.exe /r:System.Drawing.dll DrawTest.cs   실행: DrawTest.exe <작업 폴더>
using System; using System.Collections.Generic; using System.Drawing; using System.IO; using System.Reflection; using System.Runtime.InteropServices; using System.Text; using System.Threading; using WallpaperChanger;
static class DT
{
    static int fails;
    static void Check(string n, bool ok) { Console.WriteLine((ok ? "  통과 " : "  실패 ") + n); if (!ok) fails++; }
    const BindingFlags I = BindingFlags.Instance | BindingFlags.NonPublic | BindingFlags.Public, S = BindingFlags.Static | BindingFlags.NonPublic | BindingFlags.Public;
    static string root;
    // 그림판 하나 (BGRA). 그린 뒤 진하기(알파) 합과 닿은 줄을 봄
    class Pad : IDisposable
    {
        public int W, H; public IntPtr P; public byte[] Px;
        public Pad(int w, int h) { W = w; H = h; P = Marshal.AllocHGlobal(w * h * 4); Px = new byte[w * h * 4]; }
        public void Clear() { Marshal.Copy(new byte[W * H * 4], 0, P, W * H * 4); }
        public void Read() { Marshal.Copy(P, Px, 0, Px.Length); }
        public long Alpha() { long a = 0; for (int i = 3; i < Px.Length; i += 4) a += Px[i]; return a; }
        public long Alpha(int x0, int x1) { long a = 0; for (int y = 0; y < H; y++) for (int x = x0; x < x1; x++) a += Px[(y * W + x) * 4 + 3]; return a; }
        public void Rows(out int top, out int bottom) { top = -1; bottom = -1; for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) if (Px[(y * W + x) * 4 + 3] > 8) { if (top < 0) top = y; bottom = y; break; } }
        public void Dispose() { Marshal.FreeHGlobal(P); }
    }
    static void Draw(OverlayLayer o, Pad p, double t) { p.Clear(); o.Draw(p.P, p.W * 4, t, null); p.Read(); }
    static OverlaySpec Quote(params QuoteItem[] items) { OverlaySpec s = new OverlaySpec(); s.Quotes = new List<QuoteItem>(items); return s; }
    static QuoteItem Item(string pos) { QuoteItem q = new QuoteItem(); q.On = true; q.File = "x.txt"; q.Pos = pos; return q; }
    static void OnlyOne(OverlayLayer o) { object l = ((System.Collections.IList)typeof(OverlayLayer).GetField("decos", I).GetValue(o))[0]; FieldInfo f = l.GetType().GetField("Parts"); Array a = (Array)f.GetValue(l), b = Array.CreateInstance(a.GetType().GetElementType(), 1); Array.Copy(a, b, 1); f.SetValue(l, b); }
    static double CurAt(OverlayLayer o, int i) { object slot = ((Array)typeof(OverlayLayer).GetField("slots", I).GetValue(o)).GetValue(i); return (double)slot.GetType().GetField("CurAt").GetValue(slot); }

    // 1) 글귀가 바뀔 때 부드럽게 (예전: 0.9초 되는 순간 0.27초치를 건너뜀)
    static void Appear()
    {
        Console.WriteLine("1) 글귀가 나타날 때");
        using (Pad p = new Pad(640, 360))
            foreach (string how in new string[] { "Fade", "Rise", "Type" })
            {
                QuoteItem it = Item("BottomLeft"); it.Appear = how; OverlayLayer o = new OverlayLayer(640, 360, Quote(it));
                o.SetQuoteNow(o.MakeQuote("바뀌기 전 글귀")); o.SetQuote(o.MakeQuote("새로 나타나는 글귀 한 줄이에요")); double at = CurAt(o, 0);
                Draw(o, p, at + 6000); double full = p.Alpha(); double worst = 0, where = 0, prev = -1;
                for (int ms = 500; ms <= 1500; ms += 10) { Draw(o, p, at + ms); double a = p.Alpha() / full; if (prev >= 0 && Math.Abs(a - prev) > worst) { worst = Math.Abs(a - prev); where = ms; } prev = a; }
                Check(how + ": 한 번에 확 바뀌지 않음 (0.01초에 가장 많이 " + (worst * 100).ToString("0") + "%, " + where + "ms)", worst < 0.06);
            }
    }

    // 2) 같은 자리에 글귀가 둘일 때, 사라지는 글귀가 자리를 옮기지 않음
    static void OldPlace()
    {
        Console.WriteLine("2) 사라지는 글귀의 자리");
        using (Pad p = new Pad(640, 360))
        {
            OverlayLayer o = new OverlayLayer(640, 360, Quote(Item("BottomLeft"), Item("BottomLeft"))); string sep = QuotePick.Sep.ToString();
            o.SetQuoteNow(o.MakeQuote("첫째 칸" + sep + "둘째 칸")); Draw(o, p, OverlayLayer.Now); byte[] was = (byte[])p.Px.Clone();
            o.SetQuote(o.MakeQuote("첫째 칸이\n두 줄이 됨\n세 줄" + sep + "둘째 칸 새 글")); Draw(o, p, CurAt(o, 0) + 1);
            int diff = 0; for (int i = 0; i < was.Length; i++) diff = Math.Max(diff, Math.Abs(was[i] - p.Px[i])); Check("바뀌는 첫 장면은 앞 장면과 같음 (가장 큰 차이 " + diff + ")", diff <= 6);
        }
    }

    // 3) 장식이 화면 끝을 지날 때
    static void Edges()
    {
        Console.WriteLine("3) 장식이 화면 끝을 지날 때");
        using (Pad p = new Pad(400, 300))
        {
            OverlaySpec s = new OverlaySpec(); s.Decos.Add(new DecoItem { Kind = "Hearts" }); OverlayLayer o = new OverlayLayer(400, 300, s);
            object layer = ((System.Collections.IList)typeof(OverlayLayer).GetField("decos", I).GetValue(o))[0]; Array sets = (Array)layer.GetType().GetField("Sprites").GetValue(layer); object sp = ((Array)sets.GetValue(0)).GetValue(0);
            MethodInfo put = typeof(OverlayLayer).GetMethod("Put", I); long mid = 0, low = long.MaxValue;
            for (double x = -20; x <= 420; x += 1) { p.Clear(); put.Invoke(o, new object[] { p.P, 1600, sp, x, 150.0, 255, null, new byte[4096] }); p.Read(); long a = p.Alpha(); if (x == 200) mid = a; low = Math.Min(low, a); }
            Check("오른쪽 끝에서 왼쪽 끝으로 넘어갈 때 반쪽이 사라지지 않음 (가장 적게 보일 때 " + (100 * low / Math.Max(1, mid)) + "%)", low >= mid * 0.97);
            foreach (string kind in new string[] { "Snow", "Hearts", "Leaves", "Confetti", "Bubbles", "Fireflies" })
                foreach (int size in new int[] { 100, 500 })
                {
                    s = new OverlaySpec(); s.Decos.Add(new DecoItem { Kind = kind, Size = size, Amount = 10, Speed = 100 }); o = new OverlayLayer(400, 300, s); OnlyOne(o);
                    int worst = 0, pt = -1, pb = -1; bool first = true; double end = kind == "Fireflies" ? 400 : 60;
                    for (double sec = 0; sec < end; sec += kind == "Fireflies" ? 0.1 : 0.02)
                    {
                        Draw(o, p, sec * 1000); int t0, b0; p.Rows(out t0, out b0);
                        // 안 보이다가 나타날 때·사라질 때·반대쪽으로 넘어갈 때 보이던 높이 (부드러우면 몇 px)
                        int now = t0 < 0 ? 0 : b0 - t0 + 1, was = pt < 0 ? 0 : pb - pt + 1;
                        if (!first && (now == 0) != (was == 0)) worst = Math.Max(worst, Math.Max(now, was));
                        if (!first && now > 0 && was > 0 && Math.Abs(t0 + b0 - pt - pb) > 200) worst = Math.Max(worst, Math.Max(now, was));
                        pt = t0; pb = b0; first = false;
                    }
                    Check(kind + " " + size + "%: 위아래 끝에서 뚝 나타나지 않음 (" + worst + "px)", worst <= (size == 100 ? 3 : 8));   // 돌아가는 그림은 각도가 바뀌며 몇 px 달라짐
                }
        }
    }

    // 4) 글꼴 폴더에 글꼴을 넣고 뺀 뒤에도, 그전에 만든 꾸미기가 쓰던 글꼴이 살아 있음
    static void Fonts()
    {
        Console.WriteLine("4) 글꼴 폴더가 바뀐 뒤");
        List<string> src = new List<string>();
        foreach (string d in new string[] { Environment.GetFolderPath(Environment.SpecialFolder.Fonts), "/usr/share/fonts/truetype/dejavu" }) foreach (string n in new string[] { "georgia.ttf", "verdana.ttf", "arial.ttf", "times.ttf", "segoeui.ttf", "DejaVuSans.ttf", "DejaVuSerif.ttf" }) { string f = Path.Combine(d, n); if (File.Exists(f)) src.Add(f); }
        if (src.Count < 2) { Check("시험할 글꼴 두 개를 찾음", false); return; }
        string dir = Path.Combine(root, "fonts"); Directory.CreateDirectory(dir); File.Copy(src[0], Path.Combine(dir, "a.ttf")); OverlayFonts.Folder = dir; OverlayFonts.Refresh(true);
        string name = OverlayFonts.Families[0].Name; QuoteItem it = Item("BottomLeft"); it.Font = name; OverlayLayer o = new OverlayLayer(640, 360, Quote(it)); QuoteSprite before = o.MakeQuote("Before abc");
        WeakReference old = Pfc(); File.Copy(src[1], Path.Combine(dir, "b.ttf")); OverlayFonts.Refresh(true);
        for (int i = 0; i < 5; i++) { GC.Collect(); GC.WaitForPendingFinalizers(); Thread.Sleep(20); }
        Check("쓰고 있던 글꼴 모음을 치우지 않음 (" + name + ")", old.IsAlive);
        Check("그 글꼴로 계속 그려짐", before != null && o.MakeQuote("After abc") != null); OverlayFonts.Folder = null;
    }
    static WeakReference Pfc() { return new WeakReference(((System.Collections.IList)typeof(OverlayFonts).GetField("kept", S).GetValue(null))[0]); }

    // 5) 시계 글꼴이 망가져도 나머지는 그려지고, 기록이 넘치지 않음
    static void BadClock()
    {
        Console.WriteLine("5) 시계를 그리지 못할 때");
        using (Pad p = new Pad(640, 360))
        {
            OverlaySpec s = Quote(Item("TopLeft")); s.Clock = true; OverlayLayer o = new OverlayLayer(640, 360, s); o.SetQuoteNow(o.MakeQuote("글귀"));
            FontFamily f = new FontFamily(System.Drawing.Text.GenericFontFamilies.Serif); f.Dispose(); typeof(OverlayLayer).GetField("clockFamily", I).SetValue(o, f);
            int threw = 0, lines = LogLines(); for (int i = 0; i < 20; i++) try { Draw(o, p, OverlayLayer.Now); } catch (Exception) { threw++; }
            Check("오류 없이 그림 (오류 " + threw + "번)", threw == 0); p.Read(); int t0, b0; p.Rows(out t0, out b0); Check("시계(기본 글꼴)와 글귀가 모두 보임", t0 >= 0 && t0 < 100 && b0 > 250); Check("기록은 한 줄만 (" + (LogLines() - lines) + ")", LogLines() - lines == 1);
        }
    }
    static int LogLines() { try { return File.ReadAllLines(AppInfo.LogPath).Length; } catch (Exception) { return 0; } }

    // 6) '다시 쓰기' 강조: 막 나타난 글귀가 바로 지워지지 않음
    static void Retype()
    {
        Console.WriteLine("6) 다시 쓰기 강조");
        using (Pad p = new Pad(640, 360))
            foreach (bool sync in new bool[] { false, true })
            {
                double low = 1; QuoteItem it = Item("BottomLeft"); it.Effect = "Retype"; it.Appear = sync ? "Sync" : "Fade";
                for (int k = 0; k < 6; k++)
                {
                    OverlayLayer o = new OverlayLayer(640, 360, Quote(it)); if (sync) o.SetQuoteSynced(o.MakeQuote("다시 쓰는 글귀")); else o.SetQuote(o.MakeQuote("다시 쓰는 글귀")); double at = OverlayLayer.Now;
                    Draw(o, p, at + 2000); double full = 0; for (int ms = 1500; ms < 5000; ms += 100) { Draw(o, p, at + ms); full = Math.Max(full, p.Alpha()); }
                    for (int ms = 1500; ms < 5000; ms += 100) { Draw(o, p, at + ms); low = Math.Min(low, p.Alpha() / Math.Max(1, full)); } Thread.Sleep(1900);
                }
                Check((sync ? "화면 전환과 같이" : "서서히") + ": 나타난 뒤 5초 동안 그대로 보임 (가장 흐릴 때 " + (low * 100).ToString("0") + "%)", low > 0.9);
            }
    }

    // 7) 글귀 파일을 비우면 마지막 글귀도 사라짐
    static void Emptied()
    {
        Console.WriteLine("7) 글귀를 모두 지웠을 때");
        Type ga = typeof(GifAnimator), pt = ga.GetNestedType("Prepared", BindingFlags.NonPublic), built = pt.GetField("Work").FieldType.GetGenericArguments()[0];
        foreach (string text in new string[] { null, "그리지 못한 글귀" })
        {
            OverlayLayer o = new OverlayLayer(640, 360, Quote(Item("BottomLeft"))); o.SetQuoteNow(o.MakeQuote("마지막 글귀"));
            object p = Activator.CreateInstance(pt, true); GifPlan plan = new GifPlan(); plan.QuoteText = text; pt.GetField("Plan").SetValue(p, plan); pt.GetField("Overlay").SetValue(p, o);
            object tcs = Activator.CreateInstance(typeof(System.Threading.Tasks.TaskCompletionSource<>).MakeGenericType(built)); tcs.GetType().GetMethod("SetResult").Invoke(tcs, new object[] { null }); pt.GetField("Work").SetValue(p, tcs.GetType().GetProperty("Task").GetValue(tcs, null));
            ga.GetMethod("ShowQuote", S).Invoke(null, new object[] { p });
            using (Pad pad = new Pad(640, 360)) { Draw(o, pad, OverlayLayer.Now + 5000); if (text == null) Check("글귀 파일을 비웠으면 다음 바꿀 때 사라짐", pad.Alpha() == 0); else Check("새 글귀를 못 그렸으면 지금 글귀 그대로", pad.Alpha() > 0); }
        }
    }

    // 8) 이모지는 한 글자로 움직임
    static void EmojiBox()
    {
        Console.WriteLine("8) 한 글자씩 움직일 때 이모지");
        OverlayLayer o = new OverlayLayer(640, 360, Quote(Item("BottomLeft"))); QuoteSprite q = o.MakeQuote("가\U0001F5A4나 다"); object part = ((Array)typeof(QuoteSprite).GetField("Parts", I).GetValue(q)).GetValue(0);
        System.Collections.ICollection chars = (System.Collections.ICollection)typeof(QuotePart).GetField("Chars", I).GetValue(part); Check("글자 칸 4개 (" + (chars == null ? -1 : chars.Count) + ")", chars != null && chars.Count == 4);
    }

    static int Main(string[] args)
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        Thread dog = new Thread(delegate () { Thread.Sleep(280000); Console.WriteLine("  실패 시간 안에 안 끝남"); Environment.Exit(9); }); dog.IsBackground = true; dog.Start();
        root = Path.GetFullPath(args.Length > 0 ? args[0] : "draw-run"); if (Directory.Exists(root)) Directory.Delete(root, true);
        AppInfo.Dir = Path.Combine(root, "data"); Directory.CreateDirectory(AppInfo.Dir);
        foreach (Action a in new Action[] { Appear, OldPlace, Edges, Fonts, BadClock, Retype, Emptied, EmojiBox })
            try { a(); } catch (Exception ex) { Check(a.Method.Name + " 오류: " + ex, false); }
        Console.WriteLine(fails == 0 ? "모두 통과" : "실패 " + fails + "개"); Environment.Exit(fails == 0 ? 0 : 1); return 0;
    }
}
