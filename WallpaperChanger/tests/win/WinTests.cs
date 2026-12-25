// 진짜 윈도우에서만 볼 수 있는 것 시험 (GitHub Actions windows-latest).
// 리눅스(mono·libgdiplus)에서는 못 보는 것: 진짜 GDI+ 의 GIF 크기·여는 시간, NTFS 파일 바꿔치기.
// 빌드: csc /codepage:65001 /r:System.Drawing.dll /r:PresentationCore.dll /r:WindowsBase.dll WinTests.cs
// 실행: WinTests.exe <WallpaperChanger2.exe> <GIF 폴더> [요약 파일]
// C# 5 (윈도우에 들어 있는 csc) 로 빌드되게 씀.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;

static class WinTests
{
    static Assembly app;
    static int fails;
    static readonly StringBuilder md = new StringBuilder();
    const BindingFlags Any = BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic;

    static void Line(string s) { Console.WriteLine(s); md.AppendLine(s); }
    static void Check(bool ok, string what)
    {
        Line((ok ? "- 통과: " : "- **실패**: ") + what);
        if (!ok) fails++;
    }

    static Type T(string name) { Type t = app.GetType("WallpaperChanger." + name); if (t == null) throw new Exception("형식 없음: " + name); return t; }
    static MethodInfo M(Type t, string name) { MethodInfo m = t.GetMethod(name, Any); if (m == null) throw new Exception("함수 없음: " + t.Name + "." + name); return m; }
    static object Call(Type t, string name, params object[] a)
    {
        try { return M(t, name).Invoke(null, a); }
        catch (TargetInvocationException e) { throw e.InnerException; }
    }

    static int Main(string[] args)
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        string exe = Path.GetFullPath(args[0]), gifs = Path.GetFullPath(args[1]);
        string summary = args.Length > 2 ? args[2] : null;
        app = Assembly.LoadFrom(exe);
        string work = Path.Combine(Path.GetTempPath(), "wc-wintests-" + Process.GetCurrentProcess().Id);
        Directory.CreateDirectory(work);
        T("AppInfo").GetField("Dir").SetValue(null, work);

        Line("## 바탕화면 변경기 윈도우 시험");
        Line("");
        Line("- 윈도우 " + Environment.OSVersion.VersionString + " · .NET " + Environment.Version + " · " + (IntPtr.Size * 8) + "비트 · CPU " + Environment.ProcessorCount + "개");
        Line("- 시험한 exe: " + Path.GetFileName(exe) + " " + new FileInfo(exe).Length + "바이트, 버전 " + app.GetName().Version);
        Line("");

        Section("1. GIF 크기: 앞부분 읽기 = 진짜 GDI+", delegate { GifSizes(Path.Combine(gifs, "edge"), Path.Combine(gifs, "big")); });
        Section("1-2. 그림용 GIF 첫 장면만 읽기(6.7.10) = 통째로 읽은 첫 장면 (픽셀 비교)", delegate { FirstFrame(Path.Combine(gifs, "edge"), Path.Combine(gifs, "big")); });
        Section("2. 큰 GIF 여는 시간 (로그인 직후 '그림' 6.4초 원인 찾기)", delegate { GifTiming(Path.Combine(gifs, "big"), work); });
        Section("3. 파일 정보 기억 (NTFS)", delegate { FileFactsTests(work); });
        Section("4. 시작 기록", delegate { LoginTests(); });
        Section("5. 전환 효과 셰이더가 컴파일됨 (6.9.9)", delegate { Shaders(); });

        Line("");
        Line(fails == 0 ? "**모두 통과**" : "**실패 " + fails + "개**");
        if (summary != null) File.AppendAllText(summary, md.ToString(), new UTF8Encoding(false));
        return fails == 0 ? 0 : 1;
    }

    static void Section(string title, Action body)
    {
        Line("");
        Line("### " + title);
        Line("");
        try { body(); }
        catch (Exception ex) { Check(false, "시험이 멈춤: " + ex); }
    }

    // ------------------------------------------------------------------
    // 셰이더 소스는 프로그램 안에 글자로 들어 있어서 틀려도 빌드는 됨 (켠 뒤 그 효과가 나올 때 CPU 로 넘어감) → 여기서 모두 컴파일해 봄
    static void Shaders()
    {
        string body = (string)T("FxShaders").GetField("Body").GetValue(null);
        List<string> names = new List<string>(new string[] { "VSFull", "VSPt", "PSTile", "PSCopy" });
        foreach (System.Text.RegularExpressions.Match m in System.Text.RegularExpressions.Regex.Matches(body, @"float[34] ((Fx|Pt)\w+)\(float2 p")) names.Add("PS_" + m.Groups[1].Value);
        Stopwatch sw = Stopwatch.StartNew();
        MethodInfo c = M(T("FxDev"), "Compile");
        int ok = 0;
        foreach (string n in names)
        {
            object[] a = new object[] { n, n.StartsWith("VS"), null };
            byte[] code = (byte[])c.Invoke(null, a);
            if (code != null && code.Length > 0) ok++; else Check(false, n + ": " + a[2]);
        }
        Check(ok == names.Count && ok > 30, "셰이더 " + ok + "/" + names.Count + "개 컴파일 (" + sw.ElapsedMilliseconds + "ms)");
    }

    // ------------------------------------------------------------------
    static string S(int[] a) { return a == null ? "null" : a[0] + "x" + a[1]; }
    static string Try(Func<int[]> f)
    {
        try { return S(f()); } catch (Exception ex) { return "예외(" + ex.GetType().Name + ")"; }
    }

    static void GifSizes(string edge, string big)
    {
        Type r = T("Renderer");
        List<string> files = new List<string>(Directory.GetFiles(edge));
        files.AddRange(Directory.GetFiles(big));
        files.Sort(StringComparer.OrdinalIgnoreCase);
        Line("| 파일 | 앞부분 | 진짜 GDI+ | GetOrientedSize (처음 · 기억에서) |");
        Line("| --- | --- | --- | --- |");
        List<string> problems = new List<string>();
        foreach (string f0 in files)
        {
            string f = f0;
            string name = Path.GetFileName(f);
            if (!name.EndsWith(".gif", StringComparison.OrdinalIgnoreCase)) continue;
            string h = Try(delegate { return (int[])Call(r, "GifHeaderSize", f); });
            string g = Try(delegate { return (int[])Call(r, "ReadOrientedSize", f); });
            string n1 = Try(delegate { return (int[])Call(r, "GetOrientedSize", f); });
            string n2 = Try(delegate { return (int[])Call(r, "GetOrientedSize", f); });
            Line("| " + name + " | " + h + " | " + g + " | " + n1 + " · " + n2 + " |");
            bool bad = name.StartsWith("bad_", StringComparison.OrdinalIgnoreCase);
            if (bad && h != "null") problems.Add(name + ": 이상한 GIF 인데 앞부분 읽기가 " + h + " 를 냄");
            if (!bad && h != g) problems.Add(name + ": 앞부분 " + h + " ≠ GDI+ " + g);
            if (n1 != g || n2 != g) problems.Add(name + ": GetOrientedSize " + n1 + "/" + n2 + " ≠ GDI+ " + g);
        }
        Line("");
        foreach (string p in problems) Check(false, p);
        Check(problems.Count == 0, "멀쩡한 GIF 는 앞부분 크기 = GDI+ 크기, 이상한 GIF 는 앞부분 읽기를 포기, 두 번째(기억)도 같음");
    }

    // ------------------------------------------------------------------
    static string PixelHash(Func<Bitmap> make)
    {
        try
        {
            using (Bitmap b = make())
            {
                BitmapData d = b.LockBits(new Rectangle(0, 0, b.Width, b.Height), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
                byte[] px = new byte[d.Stride * b.Height];
                Marshal.Copy(d.Scan0, px, 0, px.Length);
                b.UnlockBits(d);
                using (System.Security.Cryptography.SHA1 sha = System.Security.Cryptography.SHA1.Create())
                    return b.Width + "x" + b.Height + " " + BitConverter.ToString(sha.ComputeHash(px)).Replace("-", "").Substring(0, 12);
            }
        }
        catch (Exception ex) { return "예외(" + ex.GetType().Name + ")"; }
    }

    static void FirstFrame(string edge, string big)
    {
        Type r = T("Renderer");
        List<string> files = new List<string>(Directory.GetFiles(edge));
        files.AddRange(Directory.GetFiles(big));
        files.Sort(StringComparer.OrdinalIgnoreCase);
        Line("| 파일 | 읽는 양 | 통째로 읽은 첫 장면 | 지금 (LoadOriented) | 결과 |");
        Line("| --- | --- | --- | --- | --- |");
        int cut = 0, bad = 0, shaky = 0;
        foreach (string f0 in files)
        {
            string f = f0;
            if (!f.EndsWith(".gif", StringComparison.OrdinalIgnoreCase)) continue;
            byte[] fb = (byte[])Call(r, "GifFirstFrameBytes", f);
            string full1 = PixelHash(delegate { return (Bitmap)Call(r, "LoadOrientedBytes", File.ReadAllBytes(f)); });
            string full2 = PixelHash(delegate { return (Bitmap)Call(r, "LoadOrientedBytes", File.ReadAllBytes(f)); });
            string now = PixelHash(delegate { return (Bitmap)Call(r, "LoadOriented", f); });
            string verdict;
            if (full1 != full2) { verdict = "통째로도 매번 다름"; shaky++; }
            else if (full1 == now) verdict = "같음";
            else if (full1.StartsWith("예외") && !now.StartsWith("예외")) verdict = "예전엔 못 읽던 것을 읽음";
            else { verdict = "**다름**"; bad++; }
            string nm = Path.GetFileName(f);
            bool mustFull = nm.StartsWith("m_offset_first") || nm.StartsWith("m_local_table_first") || nm.StartsWith("m_no_global_table") || nm.StartsWith("bad_");
            if (mustFull && fb != null) { verdict += " · **첫 장면만 읽으면 안 되는 GIF 인데 떼어 냄**"; bad++; }
            if (fb != null) cut++;
            Line("| " + Path.GetFileName(f) + " | " + (fb == null ? "통째로" : (fb.Length / 1024.0).ToString("0.0") + "KB / " + (new FileInfo(f).Length / 1024) + "KB") +
                 " | " + full1 + " | " + now + " | " + verdict + " |");
        }
        Line("");
        Check(cut >= 10, "장면이 여럿인 GIF 는 첫 장면만 읽음 (" + cut + "개)");
        Check(bad == 0 && shaky == 0, "첫 장면만 읽어도 픽셀이 통째로 읽은 것과 같음 (다른 것 " + bad + "개, 매번 다른 것 " + shaky + "개)");
    }

    // ------------------------------------------------------------------
    static double Ms(Stopwatch sw) { return sw.Elapsed.TotalMilliseconds; }
    static string F(double v) { return v < 10 ? v.ToString("0.00") : v.ToString("0"); }

    static void GifTiming(string big, string work)
    {
        Type r = T("Renderer");
        string[] files = Directory.GetFiles(big, "*.gif");
        Array.Sort(files, StringComparer.OrdinalIgnoreCase);
        Line("파일은 방금 만들어서 디스크 캐시에 있는 상태(따뜻함). 숫자는 ms, 세 번 잰 것 중 첫 번째 / 가장 빠른 것.");
        Line("");
        Line("| 파일 | 크기 | 앞부분 크기 읽기 | 예전 크기 확인 (GDI+ 열기) | 그림용 열기: 예전 통째로 | 그림용 열기: 지금 (첫 장면만) | WPF 첫 장면만 |");
        Line("| --- | --- | --- | --- | --- | --- | --- |");
        foreach (string f0 in files)
        {
            string f = f0;
            double[] a = Time(3, delegate { Call(r, "GifHeaderSize", f); });
            double[] b = Time(3, delegate { Call(r, "ReadOrientedSize", f); });
            double[] c = Time(3, delegate { using ((Bitmap)Call(r, "LoadOrientedBytes", File.ReadAllBytes(f))) { } });
            double[] e = Time(3, delegate { using ((Bitmap)Call(r, "LoadOriented", f)) { } });
            double[] d = Time(3, delegate { WpfFirstFrame(f); });
            byte[] fb = (byte[])Call(r, "GifFirstFrameBytes", f);
            Line("| " + Path.GetFileName(f) + " | " + (new FileInfo(f).Length / 1024 / 1024.0).ToString("0.0") + "MB | " +
                 F(a[0]) + " / " + F(a[1]) + " | " + F(b[0]) + " / " + F(b[1]) + " | " + F(c[0]) + " / " + F(c[1]) + " | " +
                 F(e[0]) + " / " + F(e[1]) + " (" + (fb == null ? "통째로" : (fb.Length / 1024) + "KB 만 읽음") + ") | " + F(d[0]) + " / " + F(d[1]) + " |");
        }
        // 2번 모니터처럼 GIF 3개를 2560x1440 한 장으로 (로그 '그림' 단계와 같은 함수)
        if (files.Length >= 3)
        {
            string dst = Path.Combine(work, "collage.jpg");
            string[] three = new string[] { files[0], files[1], files[2] };
            double[] t = Time(3, delegate
            {
                Call(r, "RenderCollage", three, dst, 2560, 1440, 0, 0.5, 0.5, "", 90);
            });
            Line("");
            Line("- GIF 3개 → 2560x1440 한 장 (`RenderCollage`, 로그의 '그림'): 처음 " + F(t[0]) + "ms, 가장 빠른 것 " + F(t[1]) + "ms");
            Check(File.Exists(dst) && new FileInfo(dst).Length > 0, "한 장 그림이 만들어짐");
        }
    }

    static void WpfFirstFrame(string path)
    {
        using (FileStream fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
        {
            System.Windows.Media.Imaging.BitmapDecoder dec = System.Windows.Media.Imaging.BitmapDecoder.Create(fs,
                System.Windows.Media.Imaging.BitmapCreateOptions.None, System.Windows.Media.Imaging.BitmapCacheOption.OnLoad);
            System.Windows.Media.Imaging.BitmapFrame fr = dec.Frames[0];
            int stride = fr.PixelWidth * 4;
            byte[] px = new byte[stride * fr.PixelHeight];
            new System.Windows.Media.Imaging.FormatConvertedBitmap(fr, System.Windows.Media.PixelFormats.Bgra32, null, 0).CopyPixels(px, stride, 0);
        }
    }

    static double[] Time(int n, Action a)
    {
        double first = 0, best = double.MaxValue;
        for (int i = 0; i < n; i++)
        {
            Stopwatch sw = Stopwatch.StartNew();
            a();
            double v = Ms(sw);
            if (i == 0) first = v;
            if (v < best) best = v;
        }
        return new double[] { first, best };
    }

    // ------------------------------------------------------------------
    static Type ff;
    static object Stamp(string p) { return Call(ff, "StampOf", p); }
    static bool Get(object st, out int w, out int h, out double sec, out int rot)
    {
        object[] ar = new object[] { st, 0, 0, 0.0, 0 };
        bool ok = (bool)M(ff, "TryGet").Invoke(null, ar);
        w = (int)ar[1]; h = (int)ar[2]; sec = (double)ar[3]; rot = (int)ar[4];
        return ok;
    }
    static void Put(object st, int w, int h, double sec, int rot) { Call(ff, "Put", st, w, h, sec, rot); }
    static void Flush() { Call(ff, "Flush"); }
    static void Forget() { ff.GetField("map", Any).SetValue(null, null); }

    static void FileFactsTests(string work)
    {
        ff = T("FileFacts");
        string facts = Path.Combine(work, "fileinfo.txt");
        string log = (string)T("AppInfo").GetProperty("LogPath").GetValue(null, null);
        string media = Path.Combine(work, "사진 폴더 (테스트)");
        Directory.CreateDirectory(media);
        string v1 = Path.Combine(media, "영상 하나.mp4");
        File.WriteAllBytes(v1, new byte[1000]);
        int w, h, rot; double sec;
        Forget();
        if (File.Exists(facts)) File.Delete(facts);

        object s1 = Stamp(v1);
        Put(s1, 1080, 1920, 12.345678901234, 90);
        Check(Get(Stamp(v1.ToUpperInvariant()), out w, out h, out sec, out rot) && w == 1080 && sec == 12.345678901234 && rot == 90,
              "대소문자가 다른 경로로도 같은 파일 (NTFS)");
        File.SetLastWriteTimeUtc(v1, DateTime.UtcNow.AddMinutes(-5));
        Check(!Get(Stamp(v1), out w, out h, out sec, out rot), "수정 시각이 바뀌면 기억을 안 씀");
        Put(Stamp(v1), 720, 1280, 5, 0);
        Flush();
        Check(File.Exists(facts), "처음 저장 (File.Move)");
        string v2 = Path.Combine(media, "둘.gif");
        File.WriteAllBytes(v2, new byte[10]);
        Put(Stamp(v2), 640, 1138, 0, 0);
        Flush();
        string[] lines = File.ReadAllLines(facts, Encoding.UTF8);
        Check(lines.Length == 4 && lines[3] == "# end 2", "두 번째 저장은 바꿔치기 (File.Replace) · 끝 표시 " + lines[lines.Length - 1]);
        Check(!File.Exists(facts + ".tmp") && Directory.GetFiles(work, "fileinfo*").Length == 1, "임시 파일·백업 파일이 안 남음");
        Forget();
        Check(Get(Stamp(v1), out w, out h, out sec, out rot) && w == 720 && Get(Stamp(v2), out w, out h, out sec, out rot) && h == 1138,
              "다시 읽어도 같음 (한글·띄어쓰기·괄호 경로)");

        // 다른 프로그램이 기억 파일을 읽는 중일 때 (메모장·백신 등): 바꿔치기가 안 되면 덮어쓰기로
        using (FileStream hold = new FileStream(facts, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
        {
            Put(Stamp(v2), 641, 1138, 0, 0);
            Flush();
        }
        Forget();
        Check(Get(Stamp(v2), out w, out h, out sec, out rot) && w == 641, "다른 프로그램이 열어 둔 채로도 저장됨");
        Check(!File.Exists(facts + ".tmp"), "그때도 임시 파일이 안 남음");

        // 여러 스레드
        Forget(); File.Delete(facts);
        List<string> files = new List<string>();
        for (int i = 0; i < 300; i++) { string p = Path.Combine(media, "f" + i + ".png"); File.WriteAllBytes(p, new byte[i + 1]); files.Add(p); }
        int errs = 0;
        Thread[] ts = new Thread[8];
        for (int t = 0; t < ts.Length; t++)
        {
            int tt = t;
            ts[t] = new Thread(delegate ()
            {
                try
                {
                    for (int k = 0; k < 1500; k++)
                    {
                        string p = files[(k * 7 + tt * 13) % files.Count];
                        object st = Stamp(p);
                        int ww, hh, rr; double ss;
                        if (!Get(st, out ww, out hh, out ss, out rr)) Put(st, 10 + p.Length, 20, 0, 0);
                        else if (ww != 10 + p.Length) Interlocked.Increment(ref errs);
                        if (k % 300 == 0) Flush();
                    }
                }
                catch (Exception) { Interlocked.Increment(ref errs); }
            });
            ts[t].Start();
        }
        foreach (Thread t in ts) t.Join();
        Flush(); Forget();
        int found = 0;
        foreach (string p in files) if (Get(Stamp(p), out w, out h, out sec, out rot) && w == 10 + p.Length) found++;
        Check(errs == 0 && found == files.Count, "8개 스레드가 같이 써도 값이 안 섞임 (" + found + "/" + files.Count + ")");

        Forget(); File.Delete(facts);
        Put(Stamp(files[0]), 5, 6, 0, 0);
        Thread.Sleep(2000);
        bool early = File.Exists(facts);
        Thread.Sleep(4500);
        Check(!early && File.Exists(facts), "새 항목은 5초쯤 뒤에 한 번에 저장");
        if (File.Exists(log)) Line("- 기록 예: " + LastMatching(log, "파일 정보 기억"));
    }

    static string LastMatching(string path, string word)
    {
        string last = "";
        foreach (string l in File.ReadAllLines(path, Encoding.UTF8)) if (l.Contains(word)) last = l;
        return last;
    }

    // ------------------------------------------------------------------
    static void LoginTests()
    {
        Type lt = T("LogonTask");
        string note = (string)Call(lt, "StartNote");
        Line("- 시작 기록에 붙는 글: `" + note + "`");
        Check(note != null, "StartNote 가 오류 없이 끝남");
    }
}
