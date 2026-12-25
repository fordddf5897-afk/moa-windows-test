using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using Microsoft.Win32;

namespace WallpaperChanger
{
    // ------------------------------------------------------------------
    // 바탕화면 아이콘 "뒤"에 창을 붙일 자리 찾기
    //  - Windows 11 24H2 이후: Progman 안에 아이콘(SHELLDLL_DefView)과 WorkerW 가 함께 들어 있음
    //  - 그 전: 아이콘을 가진 창 뒤에 따로 떨어진 WorkerW 가 있음
    //  공식 방법이 없어서(문서에 없는 0x052C 메시지) 둘 다 시도하고, 못 찾으면 효과 없이 바꿈
    // ------------------------------------------------------------------
    public static class DesktopHost
    {
        delegate bool EnumProc(IntPtr hwnd, IntPtr lParam);

        [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern IntPtr FindWindow(string cls, string title);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern IntPtr FindWindowEx(IntPtr parent, IntPtr after, string cls, string title);
        [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc proc, IntPtr lParam);
        [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr parent, EnumProc proc, IntPtr lParam);
        [DllImport("user32.dll")] static extern IntPtr SendMessageTimeout(IntPtr hwnd, uint msg, IntPtr w, IntPtr l, uint flags, uint timeout, out IntPtr result);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr hwnd, StringBuilder sb, int max);
        [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr hwnd, out RECT r);
        [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hwnd);
        [DllImport("user32.dll")] static extern IntPtr GetParent(IntPtr hwnd);
        [DllImport("user32.dll")] public static extern bool ScreenToClient(IntPtr hwnd, ref POINT p);

        [StructLayout(LayoutKind.Sequential)]
        public struct POINT { public int X; public int Y; }

        public class Host
        {
            public IntPtr Parent;        // 여기에 자식 창으로 붙임
            public IntPtr InsertAfter;   // 이 창 바로 아래에 둠 (IntPtr.Zero = 맨 위)
            public IntPtr Worker;        // 24H2 이후: 우리 창 아래로 내릴 WorkerW
            public bool Layered;         // 겹침 창(WS_EX_LAYERED)으로 만들기
            public string Mode;
        }

        // strategy: auto / progman / progman-layered / worker / worker-layered / legacy  (settings.ini 의 EffectHost)
        public static Host Find(string strategy)
        {
            IntPtr progman = FindWindow("Progman", null);
            if (progman == IntPtr.Zero) return null;
            IntPtr res;
            SendMessageTimeout(progman, 0x052C, new IntPtr(0xD), new IntPtr(0x1), 0, 1000, out res);
            SendMessageTimeout(progman, 0x052C, IntPtr.Zero, IntPtr.Zero, 0, 1000, out res);

            IntPtr defView = FindWindowEx(progman, IntPtr.Zero, "SHELLDLL_DefView", null);
            IntPtr childWorker = FindWindowEx(progman, IntPtr.Zero, "WorkerW", null);
            bool newLayout = defView != IntPtr.Zero;   // 24H2 이후: 아이콘 창이 Progman 안에 있음
            if (newLayout && strategy != "legacy")
            {
                Host h = new Host();
                h.Mode = strategy;
                if ((strategy == "worker" || strategy == "worker-layered") && childWorker != IntPtr.Zero)
                {
                    h.Parent = childWorker;
                    h.InsertAfter = IntPtr.Zero;
                    h.Layered = strategy == "worker-layered";
                    return h;
                }
                h.Parent = progman;
                h.InsertAfter = defView;
                h.Worker = childWorker;
                h.Layered = strategy != "progman";   // auto / progman-layered
                if (strategy != "progman" && strategy != "progman-layered") h.Mode = "auto(progman+layered)";
                return h;
            }

            IntPtr worker = IntPtr.Zero;
            EnumWindows(delegate (IntPtr top, IntPtr l)
            {
                IntPtr d = FindWindowEx(top, IntPtr.Zero, "SHELLDLL_DefView", null);
                if (d != IntPtr.Zero)
                {
                    worker = FindWindowEx(IntPtr.Zero, top, "WorkerW", null);
                }
                return true;
            }, IntPtr.Zero);
            if (worker != IntPtr.Zero)
            {
                Host h = new Host();
                h.Parent = worker; h.InsertAfter = IntPtr.Zero; h.Mode = "legacy(workerw)";
                return h;
            }
            return null;
        }

        [DllImport("user32.dll")] static extern IntPtr GetWindow(IntPtr h, uint cmd);
        [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr h, int index);
        [DllImport("user32.dll", EntryPoint = "SetWindowPos")] static extern bool SetPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);

        // 바탕화면을 그리는 WorkerW 를 형제 창 맨 아래로. 우리 창(효과·GIF)이 여러 개여도 전부 그 위에 보임
        public static void SinkWorker(Host host)
        {
            if (host != null && host.Worker != IntPtr.Zero)
                SetPos(host.Worker, new IntPtr(1) /* HWND_BOTTOM */, 0, 0, 0, 0, 0x1 | 0x2 | 0x10);
        }

        // 진단용: 붙인 창의 형제 순서(위→아래)와 상태
        public static string Siblings(IntPtr parent, IntPtr mine)
        {
            List<string> list = new List<string>();
            IntPtr c = GetWindow(parent, 5 /* GW_CHILD */);
            int guard = 0;
            while (c != IntPtr.Zero && guard++ < 50)
            {
                int ex = GetWindowLong(c, -20);
                string name = c == mine ? "★효과창" : Cls(c);
                list.Add(name + "[" + RectText(c) + ((ex & 0x80000) != 0 ? ", 겹침" : "") + "]");
                c = GetWindow(c, 2 /* GW_HWNDNEXT */);
            }
            int pex = GetWindowLong(parent, -20);
            return Cls(parent) + "(ex=0x" + pex.ToString("X") + ") 안 순서: " + string.Join(" > ", list.ToArray());
        }

        static string Cls(IntPtr h)
        {
            StringBuilder sb = new StringBuilder(128);
            GetClassName(h, sb, sb.Capacity);
            return sb.ToString();
        }

        static string RectText(IntPtr h)
        {
            RECT r;
            GetWindowRect(h, out r);
            return r.Left + "," + r.Top + " " + (r.Right - r.Left) + "x" + (r.Bottom - r.Top) + (IsWindowVisible(h) ? "" : " (숨김)");
        }

        // 진단용: 바탕화면 창 구조를 기록에 남김
        public static string Describe()
        {
            StringBuilder sb = new StringBuilder();
            try
            {
                using (RegistryKey k = Registry.LocalMachine.OpenSubKey(@"SOFTWARE\Microsoft\Windows NT\CurrentVersion"))
                {
                    if (k != null)
                        sb.Append("Windows ").Append(k.GetValue("DisplayVersion")).Append(" 빌드 ").Append(k.GetValue("CurrentBuild"))
                          .Append('.').Append(k.GetValue("UBR")).Append(" / ");
                }
            }
            catch (Exception) { }
            IntPtr progman = FindWindow("Progman", null);
            sb.Append("Progman ").Append(progman == IntPtr.Zero ? "없음" : RectText(progman));
            if (progman != IntPtr.Zero)
            {
                List<string> kids = new List<string>();
                EnumChildWindows(progman, delegate (IntPtr c, IntPtr l)
                {
                    if (GetParent(c) == progman) kids.Add(Cls(c) + "[" + RectText(c) + "]");
                    return true;
                }, IntPtr.Zero);
                sb.Append(" / Progman 안: ").Append(kids.Count == 0 ? "없음" : string.Join(", ", kids.ToArray()));
            }
            List<string> workers = new List<string>();
            EnumWindows(delegate (IntPtr top, IntPtr l)
            {
                string c = Cls(top);
                if (c == "WorkerW")
                {
                    bool icons = FindWindowEx(top, IntPtr.Zero, "SHELLDLL_DefView", null) != IntPtr.Zero;
                    workers.Add("WorkerW[" + RectText(top) + (icons ? ", 아이콘 있음" : "") + "]");
                }
                return true;
            }, IntPtr.Zero);
            sb.Append(" / 따로 있는 WorkerW: ").Append(workers.Count == 0 ? "없음" : string.Join(", ", workers.ToArray()));
            return sb.ToString();
        }
    }

    // ------------------------------------------------------------------
    // 전환 효과 (WPF: 그래픽카드로 그림)
    //  1) 아이콘 뒤에 창을 띄워 "지금 바탕화면"을 똑같이 보여 줌 → 눈에 보이는 변화 없음
    //  2) 새 사진으로 애니메이션
    //  3) 창 밑에서 진짜 바탕화면을 새 사진으로 바꾸고, 잠깐 뒤 창을 없앰
  //  → 효과가 끝나면 지금까지와 똑같은 일반 바탕화면. 창 붙이기가 실패하면 효과 없이 바꿈
    // ------------------------------------------------------------------
    public class WpfTransitioner : ITransitioner
    {
        [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);
        [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr h, int cmd);
        [DllImport("user32.dll")] static extern IntPtr GetParent(IntPtr hwnd);
        [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr hwnd);
        [DllImport("user32.dll", SetLastError = true)] static extern int SetWindowLong(IntPtr h, int index, int value);
        [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr h, int index);
        [DllImport("user32.dll", SetLastError = true)] static extern bool SetLayeredWindowAttributes(IntPtr h, uint key, byte alpha, uint flags);
        [DllImport("shell32.dll")] static extern int SHQueryUserNotificationState(out int state);
        [DllImport("dwmapi.dll")] static extern int DwmFlush();   // 화면 합성(새로고침) 한 번 기다리기

        const int WS_CHILD = 0x40000000, WS_CLIPSIBLINGS = 0x04000000;
        const uint SWP_NOMOVE = 0x2, SWP_NOSIZE = 0x1, SWP_NOACTIVATE = 0x10;
        const int SW_SHOWNA = 8;

        Dispatcher dispatcher;
        bool described;
        readonly HashSet<string> detailed = new HashSet<string>();
        public int SettleMs = 1000;   // 진짜 바탕화면이 다 바뀔 때까지 기다리는 시간
        public int MaxFps = 120;   // 이보다 자주는 그리지 않음 (고주사율 모니터에서 CPU 아끼기)

        void EnsureThread()
        {
            if (dispatcher != null) return;
            ManualResetEvent ready = new ManualResetEvent(false);
            Thread t = new Thread(delegate ()
            {
                dispatcher = Dispatcher.CurrentDispatcher;
                dispatcher.UnhandledException += delegate (object s, DispatcherUnhandledExceptionEventArgs e)   // 6.9.3: 놓친 오류가 있어도 프로그램은 그대로
                {
                    e.Handled = true;
                    Log.Write("전환 효과 스레드 오류: " + e.Exception);
                };
                ready.Set();
                Dispatcher.Run();
            });
            t.Name = "전환 효과";
            t.IsBackground = true;
            t.SetApartmentState(ApartmentState.STA);
            t.Start();
            ready.WaitOne();
        }

        // 메모리 최고값 재기 (shown = 작업 관리자의 "메모리"와 비슷한 값, priv = 확정된 개인 메모리)
        static void SampleMem(ref long shown, ref long priv)
        {
            long s, p;
            if (!MemInfo.Read(out s, out p)) return;
            shown = Math.Max(shown, s);
            priv = Math.Max(priv, p);
        }

        static string MemText(long shown, long priv)
        {
            MemInfo.LastPeakMB = shown / 1048576;
            MemInfo.LastPeakAt = DateTime.Now;
            return "메모리 최고 " + (shown / 1048576) + "MB(확정 " + (priv / 1048576) + "MB, 바꾸기 전 " + (Engine.MemBefore / 1048576) + "MB)";
        }

        // 게임·전체 화면 앱·발표 중이면 효과를 건너뜀
        //  - 화면 잠김 / 발표 모드: 모든 모니터에서 건너뜀
        //  - 전용 전체 화면 게임: 모든 모니터 (설정 '게임 중엔 게임 화면이 있는 모니터만 쉬기'를 켜면 게임 창이 있는 모니터만, 6.7.6)
        //  - 그 밖: 그 모니터를 덮은 창이 있을 때만 (프로그램 종류는 안 가림 — 크롬·탐색기·영상 재생기 등 어떤 창이든
        //    전체 화면이거나 최대화로 작업 영역을 다 덮으면. 6.7.7부터는 여러 창이 합쳐서 덮어도)
        public static string BusyReason(MonitorInfo m)
        {
            try
            {
                int s;
                if (SHQueryUserNotificationState(out s) == 0)
                {
                    if (s == 1) return "화면 잠김";
                    if (s == 3 && (!GameOneMonitor() || ForegroundOn(m))) return "게임(전체 화면) 실행 중";
                    if (s == 4) return "발표 모드";
                }
                string cover = CoveringWindow(m);
                if (cover != null) return "바탕화면이 다른 창(" + cover + ")에 가려져 있는 중";
            }
            catch (Exception) { }
            return null;
        }

        // 설정 '게임 중엔 게임 화면이 있는 모니터만 쉬기' (자주 불리므로 3초 동안 기억)
        static volatile bool gameOne, gameOneKnown;
        static int gameOneAt;
        static bool GameOneMonitor()
        {
            int now = Environment.TickCount;
            if (gameOneKnown && unchecked(now - gameOneAt) < 3000) return gameOne;
            bool on = false;
            try { on = string.Equals(ConfigStore.RootValue("GameOneMonitor", "false").Trim(), "true", StringComparison.OrdinalIgnoreCase); } catch (Exception) { }
            gameOne = on;
            gameOneAt = now;
            gameOneKnown = true;
            return on;
        }

        public static void GameSettingChanged() { gameOneKnown = false; }

        // 맨 앞 창(게임)이 이 모니터에 있는지. 모르면 있다고 봄 (지금처럼 쉼)
        static bool ForegroundOn(MonitorInfo m)
        {
            try
            {
                IntPtr h = GetForegroundWindow();
                if (h == IntPtr.Zero) return true;
                IntPtr mon = MonitorFromWindow(h, 2 /* 가장 가까운 모니터 */);
                if (mon == IntPtr.Zero) return true;
                MONINFO mi = new MONINFO();
                mi.cbSize = Marshal.SizeOf(typeof(MONINFO));
                if (!GetMonitorInfo(mon, ref mi)) return true;
                return mi.rcMonitor.Left == m.X && mi.rcMonitor.Top == m.Y;
            }
            catch (Exception) { return true; }
        }

        delegate bool EnumWinProc(IntPtr hwnd, IntPtr lParam);
        [DllImport("user32.dll")] static extern bool EnumWindows(EnumWinProc proc, IntPtr lParam);
        [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);
        [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h, out RECT r);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder sb, int max);
        [DllImport("dwmapi.dll")] static extern int DwmGetWindowAttribute(IntPtr h, int attr, out int value, int size);
        [DllImport("dwmapi.dll", EntryPoint = "DwmGetWindowAttribute")] static extern int DwmGetWindowBounds(IntPtr h, int attr, out RECT value, int size);
        [StructLayout(LayoutKind.Sequential)] struct PT { public int X, Y; }
        [StructLayout(LayoutKind.Sequential)] struct MONINFO { public int cbSize; public RECT rcMonitor, rcWork; public int dwFlags; }
        [DllImport("user32.dll")] static extern IntPtr MonitorFromPoint(PT pt, int flags);
        [DllImport("user32.dll")] static extern bool GetMonitorInfo(IntPtr mon, ref MONINFO mi);
        [DllImport("user32.dll")] static extern IntPtr MonitorFromWindow(IntPtr h, int flags);
        [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();

        // 이 모니터의 작업 영역 (작업 표시줄 자리를 뺀 곳). 못 읽으면 모니터 전체
        static void WorkArea(MonitorInfo m, out int l, out int t, out int r, out int b)
        {
            l = m.X; t = m.Y; r = m.X + m.Width; b = m.Y + m.Height;
            try
            {
                PT p; p.X = m.X + m.Width / 2; p.Y = m.Y + m.Height / 2;
                IntPtr mon = MonitorFromPoint(p, 0 /* 없으면 null */);
                if (mon == IntPtr.Zero) return;
                MONINFO mi = new MONINFO();
                mi.cbSize = Marshal.SizeOf(typeof(MONINFO));
                if (!GetMonitorInfo(mon, ref mi)) return;
                if (mi.rcMonitor.Left != m.X || mi.rcMonitor.Top != m.Y) return;   // 다른 모니터가 잡히면 그대로
                if (mi.rcWork.Right <= mi.rcWork.Left || mi.rcWork.Bottom <= mi.rcWork.Top) return;
                l = mi.rcWork.Left; t = mi.rcWork.Top; r = mi.rcWork.Right; b = mi.rcWork.Bottom;
            }
            catch (Exception) { }
        }

        // 이 모니터를 덮고 있는 창이 있으면 그 창의 종류 이름 (없으면 null)
        //  작업 영역(작업 표시줄 자리 뺀 곳)을 다 덮으면 덮은 것: 전체 화면 영상뿐 아니라 최대화한 창도 (6.7.3)
        //  어떤 프로그램 창이든 같음 (바탕화면·작업 표시줄 창만 뺌)
        //  6.7.7: 창 하나로는 안 덮어도, 여러 창이 합쳐서 덮으면(1% 틈까지는 봐 줌) 덮은 것 — 분할로 띄운 영상·사진 창 등
        // 덮여 있으면 바탕화면이 안 보이니 효과를 그릴 필요가 없음
        static string CoveringWindow(MonitorInfo m)
        {
            string found = null;
            int wl, wt, wr, wb;
            WorkArea(m, out wl, out wt, out wr, out wb);
            List<Cover.Box> parts = new List<Cover.Box>();   // 작업 영역에 걸친 창들 (보이는 테두리 기준)
            EnumWindows(delegate (IntPtr h, IntPtr l)
            {
                if (!IsWindowVisible(h) || IsIconic(h)) return true;
                int cloaked;
                if (DwmGetWindowAttribute(h, 14 /* DWMWA_CLOAKED */, out cloaked, 4) == 0 && cloaked != 0) return true;
                RECT r;
                if (!GetWindowRect(h, out r)) return true;
                if (r.Right <= wl || r.Left >= wr || r.Bottom <= wt || r.Top >= wb) return true;   // 이 모니터에 안 걸침
                StringBuilder sb = new StringBuilder(64);
                GetClassName(h, sb, 64);
                string cls = sb.ToString();
                if (cls == "Progman" || cls == "WorkerW" || cls == "Shell_TrayWnd" || cls == "Shell_SecondaryTrayWnd") return true;
                // 클릭이 지나가는 투명 덧창(게임 FPS 표시, 화면 위를 돌아다니는 캐릭터 등)은 뺌: 뒤가 비쳐 보임 (6.9.3: 화면 전체 크기여도)
                int ex = GetWindowLong(h, -20 /* GWL_EXSTYLE */);
                if ((ex & 0x20 /* WS_EX_TRANSPARENT */) != 0 && (ex & 0x80000 /* WS_EX_LAYERED */) != 0) return true;
                if (r.Left <= wl && r.Top <= wt && r.Right >= wr && r.Bottom >= wb) { found = cls; return false; }   // 창 하나가 다 덮음 (예전 그대로)
                // 합쳐 보기용 크기는 그림자·안 보이는 테두리를 뺀 실제 테두리
                RECT f;
                if (DwmGetWindowBounds(h, 9 /* DWMWA_EXTENDED_FRAME_BOUNDS */, out f, Marshal.SizeOf(typeof(RECT))) == 0 && f.Right > f.Left && f.Bottom > f.Top) r = f;
                parts.Add(new Cover.Box(r.Left, r.Top, r.Right, r.Bottom));
                return true;
            }, IntPtr.Zero);
            if (found == null && parts.Count >= 2 && Cover.Covers(new Cover.Box(wl, wt, wr, wb), parts, Cover.Slack))
                found = "창 " + parts.Count + "개가 함께";
            return found;
        }

        static BitmapSource LoadFrozen(string path)
        {
            BitmapImage b = new BitmapImage();
            using (FileStream fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
            {
                b.BeginInit();
                b.CacheOption = BitmapCacheOption.OnLoad;
                b.StreamSource = fs;
                b.EndInit();
            }
            b.Freeze();   // 다른 스레드(효과 스레드)에서 쓸 수 있게
            return b;
        }

        class Overlay
        {
            public HwndSource Source;
            public UIElement Top;
            public string Mode;
        }

        public bool Play(MonitorInfo m, string fromImage, string toImage, string effect, string direction, int durationMs, Action applyWallpaper, FxTiles tiles,
                         ILiveScreen liveFrom, ILiveScreen liveTo)
        {
            string busy = BusyReason(m);
            if (busy != null) { Log.Write(m.Index + "번 모니터: " + busy + "이라 전환 효과 없이 바꿉니다."); return false; }

            EnsureThread();
            if (!described)
            {
                described = true;
                try { Log.Write("바탕화면 구조: " + DesktopHost.Describe()); } catch (Exception ex) { Log.Write("바탕화면 구조 확인 실패: " + ex.Message); }
            }

            // 시험용 설정 (settings.ini 맨 위): EffectHost = auto/progman/worker/legacy..., EffectRender = lwa/blend/pixel/constant/wpf/wpf-transparency
            string strategy = ConfigStore.RootValue("EffectHost", "auto").ToLowerInvariant();
            string render = ConfigStore.RootValue("EffectRender", "lwa").ToLowerInvariant();
            if (render == "gdi") render = "constant";   // 4.3.2 때 이름
            string fx, dir;
            TransitionFx.Resolve(effect, direction, m.Height > m.Width, out fx, out dir);
            string shown = (effect == "Random" ? "무작위→" : "") + TransitionFx.Name(fx) + (TransitionFx.UsesDirection(fx) ? "(" + TransitionFx.Arrow(dir) + ")" : "");
            if (tiles != null || fx != "Fade" || (render != "wpf" && render != "wpf-transparency"))
            {
                if (!LayerWindow.IsMode(render)) render = "lwa";
                if ((fx != "Fade" || tiles != null) && render != "lwa") render = "blend";
                return PlayLayered(m, fx, dir, shown, fromImage, toImage, durationMs, applyWallpaper, strategy, render, tiles, liveFrom, liveTo);
            }

            BitmapSource from = LoadFrozen(fromImage);
            BitmapSource to = LoadFrozen(toImage);
            Overlay ov = null;
            string error = null;
            dispatcher.Invoke((Action)delegate
            {
                try { ov = Create(m, from, to, strategy, render); }
                catch (Exception ex) { error = ex.Message; }
            });
            if (ov == null)
            {
                Log.Write(m.Index + "번 모니터: 바탕화면 아이콘 뒤에 효과 창을 붙이지 못해 효과 없이 바꿉니다." + (error != null ? " (" + error + ")" : ""));
                return false;
            }

            bool applied = false;
            try
            {
                ManualResetEvent done = new ManualResetEvent(false);
                dispatcher.BeginInvoke((Action)delegate
                {
                    DoubleAnimation a = new DoubleAnimation(0, 1, new Duration(TimeSpan.FromMilliseconds(durationMs)));
                    a.EasingFunction = new SineEase { EasingMode = EasingMode.EaseInOut };
                    Timeline.SetDesiredFrameRate(a, 60);
                    a.Completed += delegate { done.Set(); };
                    ov.Top.BeginAnimation(UIElement.OpacityProperty, a);
                });
                done.WaitOne(durationMs + 3000);
                applyWallpaper();
                applied = true;
                Thread.Sleep(SettleMs);
                Log.Write(m.Index + "번 모니터: " + (effect == "Fade" ? "페이드" : effect) + " 전환 " + (durationMs / 1000.0).ToString("0.0") + "초 (" + ov.Mode + ")");
            }
            finally
            {
                try { dispatcher.Invoke((Action)delegate { ov.Source.Dispose(); }); } catch (Exception) { }
            }
            return applied;
        }

        // ---- 모니터끼리 이어서 흐르기
        //  모니터마다 효과 창을 미리 다 띄워 두고(처음엔 지금 바탕화면과 같은 그림), 한 줄의 시간표로 차례차례 진행.
        //  각 모니터는 자기 길이만큼 맡고, 앞 모니터가 끝나는 순간 다음 모니터가 시작 → 경계가 끊김 없이 이어짐.
        //  방향이 있는 효과(밀어내기·덮기·걷어내기·닦아내기)는 흐르는 방향으로 맞춤
        class FlowItem
        {
            public FlowJob Job;
            public LayerWindow Win;
            public string Fx, Dir, Render;
            public double Start, Dur, LastP = -1;
            public double RealStart;              // 시간표에서 이 모니터가 시작하는 실제 시각 (ms)
            public Task<bool> Prep;               // 뒤에서 사진 읽기·효과 재료 만들기
            public bool Attached, Finished, Disposed;
            public string PrepError;
            public long PrepMs;
            public double AppliedAt = -1;         // 진짜 바탕화면을 바꾼 시각 (엔진 스레드가 적음)
            public string Names;                  // 칸마다 효과일 때 기록용
            public bool Gpu;                      // 그래픽카드로 그렸음
        }

        // ---- 모니터끼리 이어서 흐르기
        //  한 줄의 시간표로 모니터를 차례차례. 앞 모니터가 끝나는 순간 다음 모니터가 시작 → 경계가 끊김 없이 이어짐.
        //  메모리를 아끼려고: 다음 모니터 재료는 앞 모니터가 도는 동안 뒤에서 만들고(시작 직전에 준비 완료),
        //  끝난 모니터는 바로 진짜 바탕화면을 바꾸고(GIF 도 그때 재생), 재료를 버리고, 잠시 뒤 창을 닫음.
        //  방향이 있는 효과(밀어내기·덮기·걷어내기·닦아내기)는 흐르는 방향으로 맞춤
        public void PlayFlow(List<FlowJob> jobs, string flow)
        {
            EnsureThread();
            if (!described)
            {
                described = true;
                try { Log.Write("바탕화면 구조: " + DesktopHost.Describe()); } catch (Exception ex) { Log.Write("바탕화면 구조 확인 실패: " + ex.Message); }
            }
            string strategy = ConfigStore.RootValue("EffectHost", "auto").ToLowerInvariant();
            string render = ConfigStore.RootValue("EffectRender", "lwa").ToLowerInvariant();
            if (!LayerWindow.IsMode(render)) render = "lwa";
            string flowDir = flow == "Left" ? "Left" : "Right";

            List<FlowJob> ordered = new List<FlowJob>(jobs);
            ordered.Sort(delegate (FlowJob a, FlowJob b) { return a.Monitor.X.CompareTo(b.Monitor.X); });
            if (flowDir == "Left") ordered.Reverse();

            List<FlowItem> items = new List<FlowItem>();
            Stopwatch clock = Stopwatch.StartNew();
            TimeSpan cpu0 = MemInfo.ProcessCpu();
            try
            {
                // 1) 창만 먼저 (숨긴 채, 가벼움)
                foreach (FlowJob job in ordered)
                {
                    MonitorInfo m = job.Monitor;
                    string busy = BusyReason(m);
                    if (busy != null)
                    {
                        Log.Write(job.Label + ": " + busy + "이라 전환 효과 없이 바꿉니다.");
                        try { job.Apply(); } catch (Exception ex) { Log.Write(job.Label + " 오류: " + ex.Message); }
                        continue;
                    }
                    FlowItem it = new FlowItem();
                    it.Job = job;
                    TransitionFx.Resolve(job.Effect, job.Direction, m.Height > m.Width, out it.Fx, out it.Dir);
                    if (TransitionFx.Group(it.Fx) == "Move") it.Dir = TransitionFx.FlowDir(it.Fx, flowDir);   // 움직이는 효과만 흐르는 쪽으로 (도는 쪽·바람 등은 그대로)
                    it.Render = ((it.Fx != "Fade" || job.Tiles != null) && render != "lwa") ? "blend" : render;
                    string error = null;
                    dispatcher.Invoke((Action)delegate
                    {
                        try
                        {
                            DesktopHost.Host host = DesktopHost.Find(strategy);
                            if (host == null) { error = "바탕화면 창을 찾지 못함"; return; }
                            DesktopHost.POINT p = new DesktopHost.POINT();
                            p.X = m.X; p.Y = m.Y;
                            DesktopHost.ScreenToClient(host.Parent, ref p);
                            LayerWindow w = new LayerWindow();
                            w.Mode = it.Render;
                            w.Effect = it.Fx;
                            w.Dir = it.Dir;
                            w.Tiles = job.Tiles;
                            w.LiveFrom = job.LiveFrom;
                            w.LiveTo = job.LiveTo;
                            if (!w.Create(host.Parent, p.X, p.Y, m.Width, m.Height)) { error = w.Error; w.Dispose(); return; }
                            it.Win = w;
                        }
                        catch (Exception ex) { error = ex.Message; }
                    });
                    if (it.Win == null)
                    {
                        Log.Write(job.Label + ": 효과 창을 만들지 못해 효과 없이 바꿉니다." + (error != null ? " (" + error + ")" : ""));
                        try { job.Apply(); } catch (Exception ex) { Log.Write(job.Label + " 오류: " + ex.Message); }
                        continue;
                    }
                    items.Add(it);
                }
                if (items.Count == 0) return;

                double total = 0;
                foreach (FlowItem it in items)
                {
                    it.Start = total;
                    it.Dur = Math.Max(200, it.Job.Tiles != null ? it.Job.Tiles.TotalMs(it.Job.DurationMs) : it.Job.DurationMs);
                    total += it.Dur;
                }
                // 전체를 한 번에 부드럽게(g = 0.5-0.5cos(πt)) → 각 모니터가 시작하는 실제 시각
                foreach (FlowItem it in items)
                    it.RealStart = total * Math.Acos(Math.Max(-1, Math.Min(1, 1 - 2 * it.Start / total))) / Math.PI;

                // 2) 첫 모니터 재료는 지금 바로 (나머지는 돌아가는 동안)
                StartPrep(items[0], clock);
                items[0].Prep.Wait();
                if (!items[0].Prep.Result) { /* 실패: 아래 루프에서 건너뜀 */ }

                // 3) 그리기 루프 (효과 스레드). 끝난 모니터는 finished 로 엔진 스레드에 알림
                BlockingCollection<FlowItem> finished = new BlockingCollection<FlowItem>();
                int frames = 0;
                long peakMem = 0, peakPriv = 0;
                SampleMem(ref peakMem, ref peakPriv);
                double busyMs = 0, pausedMs = 0;
                string loopError = null;
                double firstMsPerPixel = items[0].PrepMs / (double)Math.Max(1, items[0].Win.PixelCount);
                dispatcher.BeginInvoke((Action)delegate
                {
                    Stopwatch sw = Stopwatch.StartNew();
                    double minGap = 1000.0 / Math.Max(10, MaxFps) - 0.5, last = -1000, offset = 0;
                    int next = 1;   // 아직 재료를 만들기 시작하지 않은 첫 모니터
                    try
                    {
                        while (true)
                        {
                            double real = sw.Elapsed.TotalMilliseconds;
                            double now = real - offset;
                            // 다음 모니터 재료: 시작 시각에서 예상 준비 시간(+여유)만큼 앞당겨, 앞 모니터가 시작한 뒤에
                            if (next < items.Count)
                            {
                                FlowItem nx = items[next];
                                double lead = firstMsPerPixel * nx.Win.PixelCount * 1.5 + 300;
                                if (now >= items[next - 1].RealStart && now >= nx.RealStart - lead)
                                {
                                    StartPrep(nx, clock);
                                    next++;
                                }
                            }
                            // 준비가 끝난 창은 바로 보이게 (첫 장면 = 지금 바탕화면이라 티 안 남)
                            foreach (FlowItem it in items)
                                if (!it.Attached && it.Prep != null && it.Prep.IsCompleted)
                                {
                                    it.Attached = true;
                                    if (it.Prep.Result) Attach(it, strategy);
                                }
                            // 시작해야 하는데 아직 준비 중이면 시간을 멈추고 기다림 (경계에서 잠깐 멈춤, 드묾)
                            foreach (FlowItem it in items)
                                if (now > it.RealStart && (it.Prep == null || !it.Prep.IsCompleted))
                                {
                                    if (it.Prep == null) { StartPrep(it, clock); next = Math.Max(next, items.IndexOf(it) + 1); }
                                    pausedMs += now - it.RealStart;
                                    offset += now - it.RealStart;
                                    now = it.RealStart;
                                    break;
                                }

                            double t = Math.Min(1.0, now / total);
                            double g = (0.5 - 0.5 * Math.Cos(Math.PI * t)) * total;
                            foreach (FlowItem it in items)
                            {
                                if (it.Finished) continue;
                                double p = Math.Max(0, Math.Min(1, (g - it.Start) / it.Dur));
                                bool usable = it.Attached && it.Prep.Result;
                                // 움직이는 화면이면 차례를 기다리는 동안에도 계속 그림 (바뀐 곳이 없으면 Frame 이 그냥 넘어감)
                                if (usable && (p != it.LastP || it.Win.IsLive)) { it.Win.Frame(p); it.LastP = p; }
                                if (p >= 1 && it.Attached)
                                {
                                    it.Finished = true;
                                    it.Gpu = it.Win.OnGpu;
                                    if (it.Job.Tiles != null) it.Names = TileNames(it.Win, it.Job.Tiles);
                                    it.Win.Release();          // 마지막 장면만 남기고 재료는 버림
                                    finished.Add(it);          // 엔진 스레드: 진짜 바탕화면 바꾸기 + GIF
                                }
                            }
                            // 바탕화면이 자리 잡은 모니터는 창을 닫음
                            double c = clock.Elapsed.TotalMilliseconds;
                            foreach (FlowItem it in items)
                                if (!it.Disposed && it.AppliedAt >= 0 && c - it.AppliedAt >= SettleMs)
                                {
                                    it.Disposed = true;
                                    it.Win.Dispose();
                                }
                            busyMs += sw.Elapsed.TotalMilliseconds - real;
                            frames++;
                            if (frames % 10 == 1) SampleMem(ref peakMem, ref peakPriv);
                            last = real;   // 장면을 시작한 시각 기준으로 간격을 잼 (그린 뒤 기준이면 한 번씩 화면 갱신을 건너뜀)
                            if (t >= 1.0) break;
                            do
                            {
                                if (DwmFlush() != 0) Thread.Sleep(8);
                            } while (sw.Elapsed.TotalMilliseconds - last < minGap);
                        }
                    }
                    catch (Exception ex) { loopError = ex.Message; }
                    finally
                    {
                        // 오류로 끝났어도 남은 모니터는 바꿔야 함
                        foreach (FlowItem it in items)
                            if (!it.Finished) { it.Finished = true; try { it.Win.Release(); } catch (Exception) { } finished.Add(it); }
                        finished.CompleteAdding();
                    }
                });

                // 4) 엔진 스레드: 끝난 모니터부터 바로 진짜 바탕화면으로
                FlowItem doneItem;
                while (finished.TryTake(out doneItem, (int)total + 30000))
                {
                    try { doneItem.Job.Apply(); }   // 효과 창 밑에서 진짜 바탕화면 교체 (+ GIF 재생 시작)
                    catch (Exception ex) { Log.Write(doneItem.Job.Label + " 오류: " + ex.Message); }
                    doneItem.AppliedAt = clock.Elapsed.TotalMilliseconds;
                    SampleMem(ref peakMem, ref peakPriv);
                    GC.Collect();   // 버린 재료를 바로 돌려줌
                }
                if (loopError != null) Log.Write("이어서 흐르기: 효과 그리는 중 오류 - " + loopError);
                // 마지막 모니터가 자리 잡을 때까지
                double lastApplied = 0;
                foreach (FlowItem it in items) lastApplied = Math.Max(lastApplied, it.AppliedAt);
                int wait = (int)(lastApplied + SettleMs - clock.Elapsed.TotalMilliseconds);
                if (wait > 0) Thread.Sleep(wait);

                SampleMem(ref peakMem, ref peakPriv);
                List<string> names = new List<string>();
                foreach (FlowItem it in items)
                    names.Add(it.Job.Monitor.Index + "번 " + (it.Job.LiveFrom != null || it.Job.LiveTo != null ? "[움직이는 화면]" : "") + (it.Names != null ? it.Names :
                              (it.Job.Effect == "Random" ? "무작위→" : "") + TransitionFx.Name(it.Fx) +
                              (TransitionFx.UsesDirection(it.Fx) ? "(" + TransitionFx.Arrow(it.Dir) + ")" : "")) +
                              (it.Win.Note.Length > 0 ? "[" + it.Win.Note + "]" : "") + (it.Gpu ? "[그래픽카드]" : "") +
                              (it.PrepError != null ? "[준비 실패: " + it.PrepError + "]" : "") + " 준비 " + it.PrepMs + "ms");
                Log.Write("모니터끼리 이어서 흐르기(" + (flowDir == "Left" ? "←" : "→") + "): " + string.Join(" → ", names.ToArray()) +
                          ", 총 " + (total / 1000.0).ToString("0.0") + "초, 초당 " + Math.Round(frames * 1000.0 / Math.Max(1, total + pausedMs)) +
                          "장, 장면당 " + (frames > 0 ? (busyMs / frames).ToString("0") : "-") + "ms" +
                          (pausedMs > 1 ? ", 준비 기다림 " + pausedMs.ToString("0") + "ms" : "") +
                          MemInfo.CpuText(cpu0, clock.Elapsed.TotalMilliseconds) +
                          ", " + MemText(peakMem, peakPriv));
            }
            finally
            {
                foreach (FlowItem it in items)
                {
                    FlowItem cur = it;
                    if (cur.Win == null || cur.Disposed) continue;
                    cur.Disposed = true;
                    if (cur.Prep != null) { try { cur.Prep.Wait(10000); } catch (Exception) { } }   // 뒤에서 만드는 중이면 끝난 뒤 닫음
                    try { dispatcher.Invoke((Action)delegate { cur.Win.Dispose(); }); } catch (Exception) { }
                }
                items.Clear();
                CollectAll();
            }
        }

        // 뒤에서 사진 읽기·효과 재료 만들기 (lwa 는 창을 건드리지 않음. 다른 방식은 효과 스레드에서)
        void StartPrep(FlowItem it, Stopwatch clock)
        {
            FlowItem cur = it;
            Func<bool> work = delegate
            {
                Stopwatch sw = Stopwatch.StartNew();
                try
                {
                    bool ok = cur.Win.Prepare(cur.Job.From, cur.Job.To);
                    if (!ok) cur.PrepError = cur.Win.Error;
                    return ok;
                }
                catch (Exception ex) { cur.PrepError = ex.Message; return false; }
                finally { cur.PrepMs = sw.ElapsedMilliseconds; }
            };
            if (cur.Render == "lwa")
                cur.Prep = Task.Factory.StartNew(work, TaskCreationOptions.LongRunning);
            else
            {
                TaskCompletionSource<bool> tcs = new TaskCompletionSource<bool>();
                tcs.SetResult(dispatcher.CheckAccess() ? work() : (bool)dispatcher.Invoke(work));
                cur.Prep = tcs.Task;
            }
        }

        // 칸마다 효과 기록: "칸마다 차례로(하트 · 글리치 · 잉크 번짐)"
        static string TileNames(LayerWindow w, FxTiles t)
        {
            string[] fx = w.TileEffects ?? t.Effects;
            List<string> n = new List<string>();
            foreach (string e in fx) n.Add(TransitionFx.Name(e));
            return (t.Cascade ? "칸마다 차례로(" : "칸마다 동시에(") + string.Join(" · ", n.ToArray()) + ")";
        }

        // 효과 스레드에서: 아이콘 바로 아래에 붙이고 보이게
        void Attach(FlowItem it, string strategy)
        {
            DesktopHost.Host host = DesktopHost.Find(strategy);
            if (host == null) return;
            it.Win.Sync();   // 지금 움직이는 화면과 같은 첫 장면
            SetWindowPos(it.Win.Hwnd, host.InsertAfter, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
            DesktopHost.SinkWorker(host);
            ShowWindow(it.Win.Hwnd, SW_SHOWNA);
            it.Win.Repaint();
        }

        // 큰 버퍼를 돌려주고 큰 객체 영역도 한 번 정리 (작업 관리자에 보이는 메모리가 바로 줄어듦)
        static void CollectAll()
        {
            try
            {
                System.Runtime.GCSettings.LargeObjectHeapCompactionMode = System.Runtime.GCLargeObjectHeapCompactionMode.CompactOnce;
                GC.Collect();
                GC.WaitForPendingFinalizers();
                GC.Collect();
            }
            catch (Exception) { }
        }

        // 겹침 창 전환 (기본)
        bool PlayLayered(MonitorInfo m, string effect, string dir, string shownName, string fromImage, string toImage, int durationMs, Action applyWallpaper, string strategy, string render, FxTiles tiles,
                         ILiveScreen liveFrom, ILiveScreen liveTo)
        {
            if (tiles != null) durationMs = tiles.TotalMs(durationMs);
            LayerWindow win = null;
            string mode = null, error = null;
            Stopwatch prepTime = Stopwatch.StartNew();
            dispatcher.Invoke((Action)delegate
            {
                try
                {
                    DesktopHost.Host host = DesktopHost.Find(strategy);
                    if (host == null) { error = "바탕화면 창을 찾지 못함"; return; }
                    DesktopHost.POINT p = new DesktopHost.POINT();
                    p.X = m.X; p.Y = m.Y;
                    DesktopHost.ScreenToClient(host.Parent, ref p);
                    LayerWindow w = new LayerWindow();
                    w.Mode = render;
                    w.Effect = effect;
                    w.Dir = dir;
                    w.Tiles = tiles;
                    w.LiveFrom = liveFrom;
                    w.LiveTo = liveTo;
                    if (!w.Create(host.Parent, p.X, p.Y, m.Width, m.Height) || !w.Prepare(fromImage, toImage))
                    {
                        error = w.Error;
                        w.Dispose();
                        return;
                    }
                    w.Sync();   // 지금 움직이는 화면과 같은 첫 장면
                    SetWindowPos(w.Hwnd, host.InsertAfter, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
                    DesktopHost.SinkWorker(host);
                    ShowWindow(w.Hwnd, SW_SHOWNA);   // 첫 장면 = 지금 화면과 같은 그림(또는 투명)이라 바뀌는 게 없음
                    w.Repaint();
                    win = w;
                    mode = host.Mode;
                    if (detailed.Add("gdi|" + strategy + "|" + m.Index))
                        Log.Write("효과 창(겹침, " + host.Mode + ", " + render + ", " + m.Index + "번 모니터): 보임=" + IsWindowVisible(w.Hwnd) +
                                  " / " + DesktopHost.Siblings(host.Parent, w.Hwnd));
                }
                catch (Exception ex) { error = ex.Message; }
            });
            if (win == null)
            {
                Log.Write(m.Index + "번 모니터: 효과 창을 만들지 못해 효과 없이 바꿉니다." + (error != null ? " (" + error + ")" : ""));
                return false;
            }
            long prepMs = prepTime.ElapsedMilliseconds;
            if (tiles != null) shownName = TileNames(win, tiles);
            bool linear = win.LinearTime;

            bool applied = false;
            int frames = 0;
            double busyMs = 0;
            TimeSpan cpu0 = MemInfo.ProcessCpu();
            Stopwatch cpuClock = Stopwatch.StartNew();
            long peakMem = 0, peakPriv = 0;
            SampleMem(ref peakMem, ref peakPriv);
            bool live = liveFrom != null || liveTo != null;
            try
            {
                ManualResetEvent done = new ManualResetEvent(false);
                string loopError = null;
                dispatcher.BeginInvoke((Action)delegate
                {
                    // 화면 새로고침에 맞춰 그림: 그리고 → 합성 기다리고 → 다음 장면 (타이머보다 고르게 나옴)
                    Stopwatch sw = Stopwatch.StartNew();
                    double minGap = 1000.0 / Math.Max(10, MaxFps) - 0.5, last = -1000;
                    try
                    {
                        while (true)
                        {
                            double now = sw.Elapsed.TotalMilliseconds;
                            double t = Math.Min(1.0, now / durationMs);
                            double eased = 0.5 - 0.5 * Math.Cos(Math.PI * t);   // 천천히 시작해서 천천히 끝남
                            win.Frame(linear ? t : eased);
                            busyMs += sw.Elapsed.TotalMilliseconds - now;
                            frames++;
                            if (frames % 10 == 1) SampleMem(ref peakMem, ref peakPriv);
                            last = now;
                            if (t >= 1.0) break;
                            do
                            {
                                if (DwmFlush() != 0) Thread.Sleep(8);
                            } while (sw.Elapsed.TotalMilliseconds - last < minGap);
                        }
                    }
                    catch (Exception ex) { loopError = ex.Message; }
                    finally { done.Set(); }
                });
                done.WaitOne(durationMs + 5000);
                if (loopError != null) Log.Write(m.Index + "번 모니터: 효과 그리는 중 오류 - " + loopError);
                string note = win.Note;
                bool onGpu = win.OnGpu;
                dispatcher.Invoke((Action)delegate { win.Release(); });   // 마지막 장면만 남기고 재료는 버림
                GC.Collect();
                applyWallpaper();   // 효과 창 밑에서 진짜 바탕화면 교체 (+ GIF 재생 시작)
                applied = true;
                SampleMem(ref peakMem, ref peakPriv);
                Thread.Sleep(SettleMs);
                Log.Write(m.Index + "번 모니터: " + (live ? "[움직이는 화면]" : "") + shownName + (note.Length > 0 ? "[" + note + "]" : "") + " 전환 " + (durationMs / 1000.0).ToString("0.0") + "초 (겹침 창, " + mode + ", " + (onGpu ? "그래픽카드" : render) +
                          ", 초당 " + Math.Round(frames * 1000.0 / Math.Max(1, durationMs)) + "장, 장면당 " +
                          (frames > 0 ? (busyMs / frames).ToString("0") : "-") + "ms, 준비 " + prepMs + "ms" + MemInfo.CpuText(cpu0, cpuClock.Elapsed.TotalMilliseconds) + ", " + MemText(peakMem, peakPriv) + ")");
            }
            finally
            {
                try { dispatcher.Invoke((Action)delegate { win.Dispose(); }); } catch (Exception) { }
                win = null;
                CollectAll();   // 큰 그림 버퍼(4K 기준 수십 MB)를 바로 돌려줌
            }
            return applied;
        }

        // 효과 스레드에서 실행 (WPF 방식, 시험용)
        Overlay Create(MonitorInfo m, BitmapSource from, BitmapSource to, string strategy, string render)
        {
            DesktopHost.Host host = DesktopHost.Find(strategy);
            if (host == null) return null;

            DesktopHost.POINT p = new DesktopHost.POINT();
            p.X = m.X; p.Y = m.Y;
            DesktopHost.ScreenToClient(host.Parent, ref p);   // 화면 좌표 → 붙일 창 안의 좌표

            HwndSourceParameters prm = new HwndSourceParameters("WallpaperChangerTransition");
            prm.ParentWindow = host.Parent;
            prm.WindowStyle = WS_CHILD | WS_CLIPSIBLINGS;   // 아직 숨긴 채로 만듦
            prm.PositionX = p.X;
            prm.PositionY = p.Y;
            prm.Width = m.Width;
            prm.Height = m.Height;
            if (render == "wpf-transparency") prm.UsesPerPixelTransparency = true;   // WPF 가 겹침 자식 창으로 만듦
            HwndSource src = new HwndSource(prm);

            Grid root = new Grid();
            root.Background = Brushes.Black;
            RenderOptions.SetBitmapScalingMode(root, BitmapScalingMode.HighQuality);
            Image a = new Image();
            a.Source = from;
            a.Stretch = Stretch.Fill;
            Image b = new Image();
            b.Source = to;
            b.Stretch = Stretch.Fill;
            b.Opacity = 0;
            root.Children.Add(a);
            root.Children.Add(b);
            src.RootVisual = root;
            root.UpdateLayout();

            if (GetParent(src.Handle) != host.Parent)
            {
                src.Dispose();
                throw new Exception("창을 바탕화면 안에 넣지 못했어요");
            }

            // 24H2 이후 구조에서는 겹침 창이어야 화면에 합성됨
            string layeredNote = "";
            if (host.Layered && render != "wpf-transparency")
            {
                int ex = GetWindowLong(src.Handle, -20);
                if (SetWindowLong(src.Handle, -20, ex | 0x80000 /* WS_EX_LAYERED */) == 0 && Marshal.GetLastWin32Error() != 0)
                    layeredNote = " 겹침설정실패=" + Marshal.GetLastWin32Error();
                if (!SetLayeredWindowAttributes(src.Handle, 0, 255, 0x2 /* LWA_ALPHA */))
                    layeredNote += " 투명도설정실패=" + Marshal.GetLastWin32Error();
            }

            // 아이콘 창 바로 아래에 두기 (아이콘은 계속 위에 보이고 클릭됨)
            SetWindowPos(src.Handle, host.InsertAfter, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
            DesktopHost.SinkWorker(host);   // 바탕화면을 그리는 WorkerW 는 우리 창 아래로

            // 첫 화면이 그려질 시간을 준 뒤 보이게 (검은 화면이 번쩍이지 않도록)
            dispatcher.Invoke(DispatcherPriority.Render, (Action)delegate { });
            ShowWindow(src.Handle, SW_SHOWNA);
            dispatcher.Invoke(DispatcherPriority.Render, (Action)delegate { });

            if (detailed.Add(render + "|" + strategy + "|" + m.Index))
            {
                try
                {
                    Log.Write("효과 창(" + host.Mode + ", " + m.Index + "번 모니터): 보임=" + IsWindowVisible(src.Handle) +
                              " 겹침=" + ((GetWindowLong(src.Handle, -20) & 0x80000) != 0) + layeredNote +
                              " / " + DesktopHost.Siblings(host.Parent, src.Handle));
                }
                catch (Exception) { }
            }

            Overlay ov = new Overlay();
            ov.Source = src;
            ov.Top = b;
            ov.Mode = host.Mode;
            return ov;
        }
    }
}
