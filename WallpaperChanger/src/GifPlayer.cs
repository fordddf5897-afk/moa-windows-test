using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Threading;

namespace WallpaperChanger
{
    // (재생: 장면 넘기기·칸 그리기 상태. 창·쉬기·화면 사본·전환 효과에 주기는 GifPlayer*.cs)
    // 모니터 하나에서 GIF 를 그리는 창 (GIF 전용 스레드에서만 다룸)
    partial class GifPlayer : System.Windows.Forms.NativeWindow, IDisposable
    {
        [StructLayout(LayoutKind.Sequential)]
        struct PAINTSTRUCT
        {
            public IntPtr hdc; public int fErase; public int l, t, r, b; public int fRestore; public int fIncUpdate;
            [MarshalAs(UnmanagedType.ByValArray, SizeConst = 32)] public byte[] rgbReserved;
        }

        [StructLayout(LayoutKind.Sequential)]
        struct BITMAPINFOHEADER
        {
            public int biSize; public int biWidth; public int biHeight; public short biPlanes; public short biBitCount;
            public int biCompression; public int biSizeImage; public int biXPelsPerMeter; public int biYPelsPerMeter;
            public int biClrUsed; public int biClrImportant;
        }

        [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr h, int index);

        [DllImport("user32.dll", SetLastError = true)] static extern bool SetLayeredWindowAttributes(IntPtr h, uint key, byte alpha, uint flags);

        [DllImport("user32.dll")] static extern IntPtr BeginPaint(IntPtr h, out PAINTSTRUCT ps);

        [DllImport("user32.dll")] static extern bool EndPaint(IntPtr h, ref PAINTSTRUCT ps);

        [DllImport("user32.dll")] static extern bool InvalidateRect(IntPtr h, IntPtr rect, bool erase);

        [StructLayout(LayoutKind.Sequential)] struct RECT { public int l, t, r, b; }
        [DllImport("user32.dll", EntryPoint = "InvalidateRect")] static extern bool InvalidateArea(IntPtr h, ref RECT rect, bool erase);

        [DllImport("kernel32.dll", EntryPoint = "RtlMoveMemory")] static extern void MoveMemory(IntPtr dst, IntPtr src, IntPtr len);

        [DllImport("user32.dll")] static extern bool UpdateWindow(IntPtr h);

        [DllImport("user32.dll")] static extern bool IsWindow(IntPtr h);

        [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);

        [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr h, int cmd);

        [DllImport("gdi32.dll")] static extern int SetDIBitsToDevice(IntPtr hdc, int x, int y, int w, int h, int sx, int sy, int startScan, int lines, IntPtr bits, ref BITMAPINFOHEADER bmi, uint usage);

        const int WS_CHILD = 0x40000000, WS_CLIPSIBLINGS = 0x04000000, WS_EX_LAYERED = 0x80000, WS_EX_NOACTIVATE = 0x08000000;

        const int WM_PAINT = 0x000F, WM_ERASEBKGND = 0x0014;

        const uint SWP_NOSIZE = 0x1, SWP_NOMOVE = 0x2, SWP_NOACTIVATE = 0x10;

        public readonly MonitorInfo Monitor;

        readonly int W, H;

        readonly List<GifTile> tiles;

        IntPtr bits;                   // 화면 전체 그림. 그래픽카드로 그릴 때는 필요할 때만 만들고 곧 버림 (6.7.2)

        readonly List<BasePatch> patches = new List<BasePatch>();

        string shot;                   // 가려진 채 만들어짐 = 만들어 둔 그림, 쉬면 그때 찍은 사진

        double bitsUsedAt;

        public string Shot { set { shot = value; } }

        BITMAPINFOHEADER header;

        DispatcherTimer timer;

        readonly Stopwatch clock = Stopwatch.StartNew();

        public bool Frozen;

        public readonly object Sync = new object();   // bits 를 그리는 동안 다른 스레드(전환 효과)가 읽지 않게

        bool hidden;

        bool attached;                 // 창을 띄웠음 (아니면 창 없이 bits 에만 그림: 전환 효과의 새 화면)

        bool running;                  // 장면을 넘기는 중

        double lastCheck, lastTick;

        // 꾸미기 (시계·글귀·입자): 깨끗한 그림(bits) 위에 얹은 그림(outBits)을 화면에 올림. 바뀐 곳만 다시 올림
        OverlayLayer overlay;

        IntPtr outBits;

        List<Rectangle> lastOv = new List<Rectangle>(), nowOv = new List<Rectangle>();

        readonly List<Rectangle> dirty = new List<Rectangle>(), drawnRects = new List<Rectangle>();

        readonly List<Rectangle> pending = new List<Rectangle>();   // WM_PAINT 에서 올릴 곳

        bool pendingAll;

        double ovDue;

        // 그래픽카드로 그리기 (6.6.0): 있으면 이 창으로 화면에 올림 (없으면 예전처럼 CPU 로 bits → 창)
        GpuView gpu;

        readonly List<GifTile> gpuDirty = new List<GifTile>();

        double probeAt = -1;            // 화면에 잘 보이는지 확인할 시각 (처음 한 번)

        int probeStage, probeWaits, probeFails;

        // 6.7.1: 안 보이는 동안(가려짐·게임·멈춤) 재료 내려놓기 → 보이면 뒤에서 다시 풀고 이어서 재생
        bool asleep;                    // 영상 풀기·GIF 장면을 내려놓음 (또는 가려진 채 만들어져 아직 안 풂)

        bool waking;                    // 뒤에서 다시 푸는 중

        bool gifMoved;                  // GIF 장면을 다 그래픽카드로 옮기고 메모리를 정리했음 (6.7.5, 풀 때마다 다시)

        double gifCheckAt;

        int wakeGen;

        bool disposed;

        double hiddenSince = double.NaN;   // 안 보이기 시작한 시각 (보이면 NaN)

        readonly Color? underAlpha;

        Dispatcher disp;

        public const double SleepAfterMs = 5000;   // 이만큼 계속 안 보이면 내려놓음

        public bool Asleep { get { return asleep || waking; } }

        public OverlayLayer Overlay { get { return overlay; } }

        public bool HasMedia { get { return tiles.Count > 0; } }

        public string Error = "";

        // basePixels: 화면 크기 BGRA 바탕 (움직이지 않는 칸·틈·흐린 배경). tiles 의 Bg 는 여기서 떼어 씀
        public GifPlayer(MonitorInfo m, List<GifTile> tiles, byte[] basePixels, Color? underAlpha)
        {
            Monitor = m; W = m.Width; H = m.Height; this.tiles = tiles;
            this.underAlpha = underAlpha;
            foreach (GifTile t in tiles) if (!t.HasMedia && t.File != null) asleep = true;   // 가려진 채 만들어짐: 보이면 풂
            bits = Marshal.AllocHGlobal(new IntPtr((long)W * H * 4));
            Marshal.Copy(basePixels, 0, bits, W * H * 4);
            MakePatches(basePixels);
            foreach (GifTile t in tiles)
            {
                int dw = t.Dest.Width, dh = t.Dest.Height;
                if (t.Alpha)   // 투명한 곳이 있는 GIF 만 바탕을 따로 들고 있음
                {
                t.Bg = new byte[dw * dh * 4];
                if (underAlpha == null)
                    for (int y = 0; y < dh; y++)
                        Buffer.BlockCopy(basePixels, ((t.Dest.Y + y) * W + t.Dest.X) * 4, t.Bg, y * dw * 4, dw * 4);
                else
                {
                    Color c = underAlpha.Value;
                    for (int k = 0; k < t.Bg.Length; k += 4) { t.Bg[k] = c.B; t.Bg[k + 1] = c.G; t.Bg[k + 2] = c.R; t.Bg[k + 3] = 255; }
                }
                }
                Draw(t);
                t.CpuVer = t.Ver;
                t.Due = t.Fr != null ? t.Fr.Delays[0] : 0;
            }
        }

        public bool Open()
        {
            if (!Attach()) return false;
            Begin();
            return true;
        }

        // 창 띄우기 (지금 장면 그대로 보임). 아이콘 바로 아래 = 전환 효과 창보다도 위
        //  그래픽카드로 그리기를 쓸 수 있으면 그 창으로, 안 되면 예전 창(CPU)으로
        public bool Attach()
        {
            if (!AttachWindow()) return false;
            // 띄운 순간 보이는지 (가려진 채 만들어진 화면은 바로 내려놓거나, 안 푼 채로 둠)
            double now = clock.Elapsed.TotalMilliseconds;
            lastCheck = now;
            hidden = WpfTransitioner.BusyReason(Monitor) != null;
            if (hidden && asleep) DropOverlayBoard();   // 가려진 채 만들어짐: 꾸미기 판도 보일 때 그림
            return true;
        }

        long wakeMem0 = -1;

        // 장면 넘기기 시작 (창이 없어도 bits 에는 계속 그림)
        public void Begin()
        {
            if (running) return;
            running = true;
            if (timer == null)
            {
                timer = new DispatcherTimer(DispatcherPriority.Normal);
                timer.Tick += delegate { Tick(); };
            }
            disp = Dispatcher.CurrentDispatcher;
            double now = clock.Elapsed.TotalMilliseconds;
            lastTick = now;
            ovDue = now;
            foreach (GifTile t in tiles)
            {
                if (t.Fr != null) t.Due = now + t.Fr.Delays[t.Index];
                else if (t.Vid == null) t.Due = now + 250;   // 아직 안 풂 (보이면 풂)
                else
                {
                    double next;
                    t.Vid.TryAdvance(t.PlayMs, out next);
                    t.Due = now + Math.Max(1, next - t.PlayMs);
                    if (t.Snd != null) t.Snd.Play();   // 소리도 지금부터
                }
            }
            Schedule();
        }

        public bool OnGpu { get { return gpu != null; } }   // 시험(ExplorerTest)에서 이름으로 찾아 씀
        public bool Alive { get { return gpu != null ? gpu.Alive : Handle != IntPtr.Zero && IsWindow(Handle); } }

        public bool Running { get { return running; } }

        void Schedule()
        {
            if (timer == null) return;
            double now = clock.Elapsed.TotalMilliseconds, next = double.MaxValue;
            foreach (GifTile t in tiles) next = Math.Min(next, t.Due);
            if (overlay != null) next = Math.Min(next, hidden ? now + 250 : ovDue);
            if (gpu != null && probeAt > 0) next = Math.Min(next, probeAt);
            timer.Interval = TimeSpan.FromMilliseconds(Math.Max(5, Math.Min(1000, next - now)));
            timer.Start();
        }

        bool hostWaiting;          // 바탕화면 창이 없어서 기다리는 중 (기록은 한 번만)
        int tickErrors;            // 이어서 난 오류 수
        DateTime errorLogged = DateTime.MinValue;

        // 6.9.3: 장면 넘기기에서 난 오류가 프로그램 전체를 끄지 않게. 기록하고 1초 뒤 이 모니터만 다시 해 봄 (계속 나면 30초까지 늘림)
        void Tick()
        {
            try { TickBody(); tickErrors = 0; }
            catch (Exception ex)
            {
                tickErrors++;
                LogError("재생 오류", ex);
                if (disposed || Frozen || timer == null) return;
                timer.Stop();
                timer.Interval = TimeSpan.FromSeconds(Math.Min(30, tickErrors));
                timer.Start();
            }
        }

        void LogError(string what, Exception ex)
        {
            if ((DateTime.Now - errorLogged).TotalSeconds < 60) return;   // 같은 오류로 기록을 채우지 않게
            errorLogged = DateTime.Now;
            string at = ex.StackTrace ?? "";
            int nl = at.IndexOf('\n');
            Log.Write(Monitor.Index + "번 모니터: " + what + " - " + ex.GetType().Name + ": " + ex.Message + (nl > 0 ? " (" + at.Substring(0, nl).Trim() + ")" : "") + " · 잠시 뒤 다시 해 봐요");
        }

        void TickBody()
        {
            timer.Stop();
            if (Frozen) return;
            double now = clock.Elapsed.TotalMilliseconds;
            // 1초마다: 탐색기가 다시 시작돼 창이 사라졌는지, 모니터가 가려졌는지 확인 (창을 띄운 뒤에만)
            if (attached && now - lastCheck > (asleep ? 150 : 1000))   // 내려놓은 동안은 더 자주 (보이면 바로 다시 풀게)
            {
                lastCheck = now;
                if (!Alive)
                {
                    if (gpu != null) { gpu.Dispose(); gpu = null; }
                    else if (Handle != IntPtr.Zero) ReleaseHandle();
                    probeAt = -1; probeStage = 0; gpuDirty.Clear();
                    if (Attach())
                    {
                        hostWaiting = false;
                        if (gpu == null) RestoreGifCpu();   // CPU 로 그리게 됐으면 그래픽카드에만 있던 장면을 되찾음 (Rewire 와 같게)
                        else gifMoved = false;
                        Log.Write(Monitor.Index + "번 모니터: 바탕화면이 다시 만들어져서 GIF 창을 다시 붙였습니다. (" + (gpu != null ? "그래픽카드" : "CPU") + ")");
                    }
                    timer.Interval = TimeSpan.FromSeconds(1);
                    timer.Start();
                    return;
                }
                hidden = WpfTransitioner.BusyReason(Monitor) != null;
                if (gpu != null) GpuVideo.CheckBudget();   // 그래픽카드 메모리가 빠듯하면 영상은 CPU 로 (5초에 한 번만 봄)
                // 다른 모니터에서 그래픽카드 화면이 안 보였으면: 아직 확인 못 한 이 모니터도 예전 방식으로
                if (gpu != null && GpuView.Broken && !GpuView.Verified(Monitor.Index)) FallbackCpu("다른 모니터에서 안 보였거나 오류");
            }
            bool held = Quiet.Hold || MonitorHold.MotionHeld(Monitor.Id);
            if (held) hidden = true;   // 방해 금지 (모든 모니터 또는 이 모니터): 움직임 멈춤 (풀리면 1초 안에 다시 움직임)
            if (attached) SleepOrWake(now);
            if (gpu != null && bits != IntPtr.Zero && !Frozen && now - bitsUsedAt > 5000) lock (Sync) ReleaseBits();   // 전환·저장 끝난 뒤 화면 사본 버림
            bool drawn = false;
            drawnRects.Clear();
            lock (Sync)
            {
            double dt = Math.Max(0, Math.Min(500, now - lastTick));
            lastTick = now;
            foreach (GifTile t in tiles)
            {
                if (t.Vid != null)
                {
                    // 영상: 가려져 있으면 멈춤 (소리를 켠 영상은 계속)
                    //  6.9.9: 방해 금지면 소리를 켠 영상도 멈춤 (예전엔 그림만 멈추고 소리는 계속 났음)
                    if (t.Snd != null) t.Snd.Hold = held;
                    bool run = !hidden || (t.Snd != null && !held);
                    if (run) t.PlayMs += dt;
                    if (!run) { t.Due = now + 250; continue; }
                    if (t.Due > now) continue;
                    double next;
                    if (t.Vid.TryAdvance(t.PlayMs, out next) && !hidden) { Shown(t); drawn = true; }
                    t.Due = now + Math.Max(1, Math.Min(250, next - t.PlayMs));
                    continue;
                }
                if (t.Due > now) continue;
                if (t.Fr == null) { t.Due = now + 250; continue; }   // 내려놓음 (보이면 다시 풂)
                if (!t.AlphaChecked && t.Fr.Complete) LateAlpha(t);   // 깰 때 이어서 푼 GIF: 다 풀린 뒤 투명 여부 다시 봄
                // 늦었으면 시간에 맞는 장면으로 건너뜀. 깰 때 이어서 푸는 중이면 풀린 장면까지만
                int guard = 0, ready = t.Fr.Ready, before = t.Index;
                bool waiting = false;
                while (t.Due <= now && guard++ < t.Fr.Count)
                {
                    int next = (t.Index + 1) % t.Fr.Count;
                    if (next >= ready) { waiting = true; break; }
                    t.Index = next;
                    t.Due += t.Fr.Delays[t.Index];
                }
                if (waiting) t.Due = now + 15;
                else if (t.Due <= now) t.Due = now + t.Fr.Delays[t.Index];
                if (t.Index != before && !hidden) { Shown(t); drawn = true; }   // 안 보이면 그리지 않음 (장면 순서는 계속 넘어감)
            }
            }
            if (gpu != null)
            {
                // 그래픽카드: 바뀐 칸의 원래 크기 장면만 보냄. 꾸미기는 따로 (칸이 바뀌어도 다시 그릴 필요 없음)
                foreach (GifTile t in gpuDirty) { try { gpu.UpdateTile(t); } catch (Exception) { } }
                gpuDirty.Clear();
                if (!gifMoved && !hidden && now >= gifCheckAt) { gifCheckAt = now + 1000; CheckGifMoved(); }
                bool ovDrawn = false;
                if (overlay != null && !hidden && now >= ovDue && probeStage == 0)   // 확인 점을 찍은 동안은 덮지 않음
                {
                    gpu.DrawOverlay(overlay, lastOv, nowOv);
                    SwapOv();
                    ovDue = now + overlay.NextChangeMs(OverlayLayer.Now);
                    ovDrawn = true;
                }
                if (drawn || ovDrawn) GpuPresent();
                if (gpu != null && probeAt > 0 && now >= probeAt) Probe(now);
            }
            else if (overlay != null && outBits != IntPtr.Zero && Handle != IntPtr.Zero)
            {
                // 꾸미기: 다시 그린 칸이 있거나 꾸미기가 움직일 때만. 바뀐 곳만 화면에 올림
                if (!hidden && (drawn || now >= ovDue))
                {
                    ComposeOverlay();
                    ovDue = now + overlay.NextChangeMs(OverlayLayer.Now);
                    RepaintRects(dirty);
                    dirty.Clear();
                }
            }
            else if (drawn) Repaint();
            Schedule();
        }

        // 칸에 새 장면이 나옴: 그래픽카드면 나중에 보냄, 아니면 bits 에 바로 그림
        void Shown(GifTile t)
        {
            t.Ver++;
            if (gpu != null) { if (!gpuDirty.Contains(t)) gpuDirty.Add(t); return; }
            if (Handle == IntPtr.Zero) return;   // 창 없이 미리 재생 중: 필요할 때(전환 효과가 가져갈 때·창을 띄울 때)만 그림 (EnsureCpu)
            Draw(t);
            t.CpuVer = t.Ver;
            drawnRects.Add(t.Dest);
        }

        static bool nativeMove = true;

        byte[] rowBuf;

        // 멈춤: 지금 장면(bits)만 남기고 GIF 장면들은 버림 (전환하는 동안 이전 GIF 와 새 GIF 를 같이 들고 있지 않게)
        public void Freeze()
        {
            Frozen = true;
            wakeGen++;   // 뒤에서 풀던 것은 버림
            if (timer != null) timer.Stop();
            lock (Sync)
            {
                EnsureCpu();   // 마지막 장면을 bits 에 남김
                foreach (GifTile t in tiles) t.DisposeMedia();
                tiles.Clear();
            }
        }

        public void Dispose()
        {
            disposed = true;
            wakeGen++;
            if (timer != null) timer.Stop();
            running = false;
            if (gpu != null) { try { gpu.Dispose(); } catch (Exception) { } gpu = null; }
            if (Handle != IntPtr.Zero) { try { DestroyHandle(); } catch (Exception) { } }
            lock (Sync)
            {
                foreach (GifTile t in tiles) t.DisposeMedia();
                tiles.Clear();
                if (bits != IntPtr.Zero) { Marshal.FreeHGlobal(bits); bits = IntPtr.Zero; }
                if (outBits != IntPtr.Zero) { Marshal.FreeHGlobal(outBits); outBits = IntPtr.Zero; }
                overlay = null;
            }
        }
    }
}
