// 6.9.6: 윈도우가 꺼질 때도 기록에 한 줄 — 윈도우가 끌 때 보내는 알림을 이 시험 프로그램의 알림 창에만 보내 봄 (PC 는 안 꺼짐)
// 빌드: csc /r:WallpaperChanger2.exe /r:System.Drawing.dll /r:System.Windows.Forms.dll EndTest.cs   실행: EndTest.exe <작업 폴더>
using System; using System.Diagnostics; using System.IO; using System.Reflection; using System.Runtime.InteropServices; using System.Text; using System.Threading; using System.Windows.Forms; using Microsoft.Win32; using WallpaperChanger;
static class ET
{
    static int fails;
    static void Check(string n, bool ok) { Console.WriteLine((ok ? "  통과 " : "  실패 ") + n); if (!ok) fails++; }
    delegate bool EnumProc(IntPtr h, IntPtr p);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc f, IntPtr p);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr h, int m, IntPtr w, IntPtr l);
    const int WM_QUERYENDSESSION = 0x11, WM_ENDSESSION = 0x16;
    static readonly IntPtr Logoff = new IntPtr(unchecked((int)0x80000000));

    static bool windows = Environment.OSVersion.Platform == PlatformID.Win32NT;
    static TrayApp tray;
    static IntPtr Broadcast()   // .NET 이 윈도우 알림을 받는 숨은 창 (이 프로그램 것만)
    {
        IntPtr found = IntPtr.Zero; uint me = (uint)Process.GetCurrentProcess().Id;
        EnumWindows(delegate (IntPtr h, IntPtr p)
        {
            uint pid; GetWindowThreadProcessId(h, out pid); if (pid != me) return true;
            StringBuilder s = new StringBuilder(256); GetClassName(h, s, 256);
            if (s.ToString().StartsWith(".NET-BroadcastEventWindow")) { found = h; return false; }
            return true;
        }, IntPtr.Zero);
        return found;
    }
    static void Send(bool really, bool logoff)
    {
        if (windows) { IntPtr h = Broadcast(); SendMessage(h, WM_QUERYENDSESSION, IntPtr.Zero, logoff ? Logoff : IntPtr.Zero); SendMessage(h, WM_ENDSESSION, new IntPtr(really ? 1 : 0), logoff ? Logoff : IntPtr.Zero); }
        else if (really) typeof(TrayApp).GetMethod("OnSessionEnded", BindingFlags.Instance | BindingFlags.NonPublic).Invoke(tray, new object[] { null, new SessionEndedEventArgs(logoff ? SessionEndReasons.Logoff : SessionEndReasons.SystemShutdown) });
    }
    static int Count(string s) { int n = 0; if (File.Exists(Log.Current)) foreach (string l in File.ReadAllLines(Log.Current)) if (l.Contains(s)) n++; return n; }

    [STAThread]
    static int Main(string[] args)
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        Thread dog = new Thread(delegate () { Thread.Sleep(60000); Console.WriteLine("  실패 1분 안에 안 끝남"); Environment.Exit(9); }); dog.IsBackground = true; dog.Start();
        string root = Path.GetFullPath(args.Length > 0 ? args[0] : "end-run"); if (Directory.Exists(root)) Directory.Delete(root, true);
        AppInfo.Dir = Path.Combine(root, "data"); Directory.CreateDirectory(AppInfo.Dir);
        string tag = "et" + Process.GetCurrentProcess().Id;
        tray = new TrayApp(tag + "o", tag + "n", tag + "x");
        Application.DoEvents();
        if (windows) Check("윈도우 알림을 받는 창이 있음", Broadcast() != IntPtr.Zero);
        Send(false, false); Check("끄려다 그만두면 안 적음", Count("종료") == 0);
        Send(true, false); Check("PC 끄기: 한 줄 적음", Count("종료 - 윈도우가 꺼지는 중") == 1 && Count("종료") == 1);
        Send(true, true); Check("로그아웃: 다른 글로 한 줄", Count("종료 - 윈도우에서 로그아웃") == 1 && Count("종료") == 2);
        try { typeof(TrayApp).GetMethod("ExitThreadCore", BindingFlags.Instance | BindingFlags.NonPublic).Invoke(tray, null); } catch (Exception ex) { Check("알림 메뉴의 종료: " + ex, false); }
        if (windows) { if (Broadcast() != IntPtr.Zero) Send(true, false); Check("프로그램을 끝낸 뒤에는 더 안 적음", Count("종료") == 2); }
        Console.WriteLine(fails == 0 ? "모두 통과" : "실패 " + fails + "개");
        Environment.Exit(fails == 0 ? 0 : 1); return 0;
    }
}
