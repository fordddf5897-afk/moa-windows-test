using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using DRect = System.Drawing.Rectangle;
using DRectF = System.Drawing.RectangleF;

namespace WallpaperChanger
{
    // ------------------------------------------------------------------
    // 그래픽카드로 그리기 (6.6.0): 움직이는 바탕화면(GIF·영상·꾸미기)을 DirectComposition + Direct3D 11 로 화면에 올림
    //  - 칸마다 원래 크기 장면만 그래픽카드로 보내고, 늘리기·자르기·합치기는 그래픽카드(DWM)가 함 (CPU 는 장면 풀기만)
    //  - 꾸미기(시계·글귀·장식)는 투명한 화면 한 장에 그려서 바뀐 줄만 보냄
    //  - 24H2 바탕화면(리디렉션 없는 Progman) 안에서도 합성되는 방식 (크롬이 쓰는 것과 같은 방식)
    //  - 처음 한 번 화면을 찍어 보이는지 확인하고, 안 보이거나 오류면 예전 방식(CPU)으로
    //  - COM 은 Windows 에 있는 것(d3d11.dll·dcomp.dll)을 부르기만 함. 새로 등록하는 것 없음
    // ------------------------------------------------------------------
    class GpuView : IDisposable
    {
        [DllImport("d3d11.dll")] static extern int D3D11CreateDevice(IntPtr adapter, int driverType, IntPtr software, uint flags, IntPtr levels, uint numLevels, uint sdkVersion, out IntPtr device, out int level, out IntPtr context);
        [DllImport("dcomp.dll")] static extern int DCompositionCreateDevice(IntPtr dxgiDevice, ref Guid iid, out IntPtr device);
        [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int cx, int cy, uint flags);
        [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr h, int cmd);
        [DllImport("user32.dll")] static extern bool IsWindow(IntPtr h);
        [DllImport("user32.dll")] static extern IntPtr GetDC(IntPtr h);
        [DllImport("user32.dll")] static extern int ReleaseDC(IntPtr h, IntPtr dc);
        [DllImport("gdi32.dll")] static extern uint GetPixel(IntPtr dc, int x, int y);
        [StructLayout(LayoutKind.Sequential)] struct PT { public int X; public int Y; }
        [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(PT p);
        [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr h, uint flags);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr h, System.Text.StringBuilder sb, int max);
        [DllImport("user32.dll", SetLastError = true)] static extern bool SetLayeredWindowAttributes(IntPtr h, uint key, byte alpha, uint flags);

        const int WS_CHILD = 0x40000000, WS_CLIPSIBLINGS = 0x04000000, WS_EX_NOACTIVATE = 0x08000000, WS_EX_LAYERED = 0x80000;
        const uint SWP_NOSIZE = 0x1, SWP_NOMOVE = 0x2, SWP_NOACTIVATE = 0x10;
        const int DXGI_FORMAT_B8G8R8A8_UNORM = 87, ALPHA_PREMULTIPLIED = 1, ALPHA_IGNORE = 3;

        // 가상 함수 표 번호 (dcomp.h / d3d11.h 순서. 같은 이름 두 개는 MSVC 가 뒤에 쓴 것을 먼저 둠)
        const int DEV_COMMIT = 3, DEV_TARGET = 6, DEV_VISUAL = 7, DEV_SURFACE = 8;
        const int TGT_SETROOT = 3;
        const int VIS_OFFSETX_ANIM = 3, VIS_OFFSETX = 4, VIS_OFFSETY = 6, VIS_TRANSFORM = 8, VIS_INTERP = 11, VIS_BORDER = 12, VIS_CLIP = 14, VIS_CONTENT = 15, VIS_ADD = 16, VIS_REMOVE = 17;
        const int SURF_BEGIN = 3, SURF_END = 4;
        const int CTX_UPDATESUBRESOURCE = 48;

        static Guid IID_IDXGIDevice = new Guid("54ec77fa-1377-44e6-8c32-88fd5f44c84c");
        static Guid IID_IDCompositionDevice = new Guid("C37EA93A-E7AA-450D-B16F-9746CB0407F3");
        static Guid IID_ID3D11Texture2D = new Guid("6f15aaf2-d208-4e89-9ab4-489535d34f9c");

        // 이번에 켜 있는 동안: 한 번 안 보였거나 오류면 그래픽카드 방식을 쓰지 않음 / 확인된 모니터
        public static volatile bool Broken;
        // 6.9.3: 이번에 못 만든 까닭이 바탕화면 창이 (잠깐) 없어서인지 (GIF 재생 스레드에서만 씀). 탐색기가 다시 켜지는 1~2초가 여기 —
        //  그래픽카드 고장이 아니므로 Broken 으로 두지 않고 1초 뒤 다시 해 봄 (6.9.2 까지는 그 뒤로 계속 CPU 로 그렸음)
        public static bool HostGone;
        IntPtr hostWnd;
        static readonly HashSet<int> verified = new HashSet<int>();
        public static bool Verified(int monitor) { lock (verified) return verified.Contains(monitor); }
        public static void Confirm(int monitor) { lock (verified) verified.Add(monitor); }

        // 설정 (settings.ini 맨 위 UseGpu, 기본 켬)
        public static bool Wanted { get { return !Broken && ConfigStore.RootValue("UseGpu", "true").Trim().ToLowerInvariant() != "false"; } }

        // 그래픽카드 장치: 프로그램이 켜 있는 동안 하나 (GIF 재생 스레드에서만 씀)
        static IntPtr d3d, ctx, dcomp;
        public static IntPtr Device { get { return d3d; } }   // 기록용 (그래픽카드 메모리 읽기)
        public long OverlayBytes { get { return ovBuf != IntPtr.Zero ? (long)W * H * 4 : 0; } }
        static string deviceError;
        static IntPtr rectBuf;

        // 6.9.2: 장치만 먼저 (GIF 재생 스레드에서). 켤 때 영상 풀기를 처음부터 그래픽카드로 하려고. 이미 있거나 못 만들면 그대로 (못 만들면 재생 때 지금처럼 CPU)
        public static bool HasDevice { get { return dcomp != IntPtr.Zero; } }
        public static bool Warm()
        {
            if (!Wanted) return false;
            string err;
            return EnsureDevice(out err);
        }

        static bool EnsureDevice(out string error)
        {
            error = null;
            if (dcomp != IntPtr.Zero) return true;
            if (deviceError != null) { error = deviceError; return false; }
            IntPtr dxgi = IntPtr.Zero;
            long mem0 = MemInfo.PrivateMB();
            try
            {
                int level = 0;
                // 영상 풀기도 같이 쓸 수 있게 VIDEO_SUPPORT (6.7.3), 드라이버 스레드 줄이기 (6.7.4 시험). 안 되면 하나씩 빼고 다시
                uint few = D3D.FewerThreads;
                uint[] tries = { 0x20u | 0x800u | few, 0x20u | 0x800u, 0x20u | few, 0x20u };   // BGRA_SUPPORT | VIDEO_SUPPORT | 스레드 줄이기
                int hr = -1;
                uint used = 0;
                foreach (uint fl in tries)
                {
                    if (fl == used) continue;
                    hr = D3D11CreateDevice(IntPtr.Zero, 1 /* HARDWARE */, IntPtr.Zero, fl, IntPtr.Zero, 0, 7, out d3d, out level, out ctx);
                    used = fl;
                    if (hr >= 0 && d3d != IntPtr.Zero) break;
                }
                if (hr < 0 || d3d == IntPtr.Zero) { deviceError = "Direct3D 11 장치를 만들지 못함 (0x" + hr.ToString("X8") + ")"; error = deviceError; return false; }
                hr = Com.Fn<Com.QueryFn>(d3d, 0)(d3d, ref IID_IDXGIDevice, out dxgi);
                if (hr < 0) { deviceError = "DXGI 장치 없음 (0x" + hr.ToString("X8") + ")"; error = deviceError; return false; }
                hr = DCompositionCreateDevice(dxgi, ref IID_IDCompositionDevice, out dcomp);
                if (hr < 0 || dcomp == IntPtr.Zero) { dcomp = IntPtr.Zero; deviceError = "DirectComposition 장치를 만들지 못함 (0x" + hr.ToString("X8") + ")"; error = deviceError; return false; }
                rectBuf = Marshal.AllocHGlobal(16);
                Log.Write("그래픽카드로 그리기: Direct3D 11 (기능 수준 " + ((level >> 12) & 15) + "_" + ((level >> 8) & 15) + ") · DirectComposition" +
                          ((used & 0x8) != 0 ? " · 드라이버 스레드 줄임" : "") + ((used & 0x800) == 0 ? " · 영상 풀기 장치 못 씀" : "") + MemInfo.GrowText(mem0));
                GpuVideo.Init(d3d, ctx);   // 영상 풀기도 이 장치로 (6.7.3)
                GifGpu.Init(d3d, ctx);     // GIF 장면도 이 장치에 (6.7.5)
                return true;
            }
            catch (Exception ex)
            {
                deviceError = ex.GetType().Name + ": " + ex.Message;
                error = deviceError;
                return false;
            }
            finally { Com.Release(ref dxgi); }
        }

        class Win : System.Windows.Forms.NativeWindow
        {
            protected override void WndProc(ref System.Windows.Forms.Message m)
            {
                if (m.Msg == 0x14 /* WM_ERASEBKGND */) { m.Result = new IntPtr(1); return; }
                base.WndProc(ref m);
            }
        }

        class TileView { public IntPtr Surface, Box, Visual; public int[] Buf; public bool Alpha; public int W, H; }

        readonly MonitorInfo mon;
        readonly int W, H;
        Win win;
        IntPtr target, root, baseSurf, baseVis, ovSurf, ovVis, ovBuf;
        readonly Dictionary<GifTile, TileView> views = new Dictionary<GifTile, TileView>();
        byte[] zeroRow;
        public string Error = "";
        public bool Failed;

        GpuView(MonitorInfo m) { mon = m; W = m.Width; H = m.Height; }

        // 붙인 바탕화면 창이 아직 있는지 (탐색기가 꺼지면 그 안의 우리 창도 같이 없어짐)
        public bool HostThere { get { return hostWnd != IntPtr.Zero && IsWindow(hostWnd); } }

        public bool Alive { get { return !Failed && win != null && win.Handle != IntPtr.Zero && IsWindow(win.Handle); } }

        // 바탕(bits: 지금 화면 그대로, 칸 첫 장면 포함)과 칸들로 창을 만듦. 못 만들면 null
        public static GpuView Create(MonitorInfo m, IntPtr bits, List<GifTile> tiles, out string error)
        {
            error = null;
            HostGone = false;
            if (!EnsureDevice(out error)) return null;
            GpuView v = new GpuView(m);
            try
            {
                if (!v.Build(bits, tiles)) { error = v.Error; HostGone = !v.HostThere; v.Dispose(); return null; }
                return v;
            }
            catch (Exception ex)
            {
                error = ex.GetType().Name + ": " + ex.Message;
                HostGone = !v.HostThere;
                try { v.Dispose(); } catch (Exception) { }
                return null;
            }
        }

        bool Check(int hr, string what)
        {
            if (hr >= 0) return true;
            Failed = true;
            if (Error.Length == 0) Error = what + " 실패 (0x" + hr.ToString("X8") + ")";
            return false;
        }

        IntPtr NewVisual()
        {
            IntPtr v;
            if (!Check(Com.Fn<Com.OutFn>(dcomp, DEV_VISUAL)(dcomp, out v), "CreateVisual")) return IntPtr.Zero;
            return v;
        }

        IntPtr NewSurface(int w, int h, bool alpha)
        {
            IntPtr s;
            if (!Check(Com.Fn<Com.SurfaceFn>(dcomp, DEV_SURFACE)(dcomp, (uint)w, (uint)h, DXGI_FORMAT_B8G8R8A8_UNORM, alpha ? ALPHA_PREMULTIPLIED : ALPHA_IGNORE, out s), "CreateSurface " + w + "x" + h)) return IntPtr.Zero;
            return s;
        }

        // 맨 위에 더함 (기준 없이 insertAbove=FALSE 면 '아래에 아무것도 없는' = 형제들 중 맨 위. TRUE 면 맨 아래가 됨)
        bool Add(IntPtr parent, IntPtr child) { return Check(Com.Fn<Com.AddVisualFn>(parent, VIS_ADD)(parent, child, 0, IntPtr.Zero), "AddVisual"); }
        bool Content(IntPtr vis, IntPtr surf) { return Check(Com.Fn<Com.PtrFn>(vis, VIS_CONTENT)(vis, surf), "SetContent"); }

        bool Commit() { return Check(Com.Fn<Com.HrFn>(dcomp, DEV_COMMIT)(dcomp), "Commit"); }

        // 표면의 rect 자리(null = 전체)에 data 를 올림 (data 는 rect 왼쪽 위부터, 한 줄 rowPitch 바이트)
        bool Upload(IntPtr surf, DRect? rect, int fullW, int fullH, IntPtr data, int rowPitch)
        {
            if (surf == IntPtr.Zero || Failed) return false;
            IntPtr rp = IntPtr.Zero;
            int w = fullW, h = fullH;
            if (rect != null)
            {
                DRect r = rect.Value;
                w = r.Width; h = r.Height;
                if (w <= 0 || h <= 0) return true;
                Marshal.WriteInt32(rectBuf, 0, r.Left); Marshal.WriteInt32(rectBuf, 4, r.Top);
                Marshal.WriteInt32(rectBuf, 8, r.Right); Marshal.WriteInt32(rectBuf, 12, r.Bottom);
                rp = rectBuf;
            }
            IntPtr tex;
            Com.Pt off;
            if (!Check(Com.Fn<Com.BeginDrawFn>(surf, SURF_BEGIN)(surf, rp, ref IID_ID3D11Texture2D, out tex, out off), "BeginDraw")) return false;
            try
            {
                Com.Box b;
                b.Left = (uint)off.X; b.Top = (uint)off.Y; b.Front = 0;
                b.Right = (uint)(off.X + w); b.Bottom = (uint)(off.Y + h); b.Back = 1;
                Com.Fn<Com.UpdateFn>(ctx, CTX_UPDATESUBRESOURCE)(ctx, tex, 0, ref b, data, (uint)rowPitch, 0);
            }
            finally { Com.Release(ref tex); }
            return Check(Com.Fn<Com.HrFn>(surf, SURF_END)(surf), "EndDraw");
        }

        bool DrawVideo(IntPtr surf, GpuVideoFeed feed)
        {
            if (surf == IntPtr.Zero || Failed) return false;
            lock (GpuVideo.Pipe)   // GIF 와 같이: BeginDraw~EndDraw 통째로 (다른 스레드의 읽어 오기와 섞이지 않게)
            {
                IntPtr tex;
                Com.Pt off;
                if (!Check(Com.Fn<Com.BeginDrawFn>(surf, SURF_BEGIN)(surf, IntPtr.Zero, ref IID_ID3D11Texture2D, out tex, out off), "BeginDraw")) return false;
                try { feed.DrawTo(tex, off.X, off.Y); }
                finally { Com.Release(ref tex); }
                return Check(Com.Fn<Com.HrFn>(surf, SURF_END)(surf), "EndDraw");
            }
        }

        bool DrawGif(IntPtr surf, GifFrames fr, int k, bool alpha)
        {
            GifGpuFrames g = fr.Gpu;
            if (surf == IntPtr.Zero || Failed || g == null) return false;
            lock (GpuVideo.Pipe)   // 다른 스레드가 장면을 읽어 가는 동안 그리기 상태가 섞이지 않게 (BeginDraw~EndDraw 통째로)
            {
                IntPtr tex;
                Com.Pt off;
                if (!Check(Com.Fn<Com.BeginDrawFn>(surf, SURF_BEGIN)(surf, IntPtr.Zero, ref IID_ID3D11Texture2D, out tex, out off), "BeginDraw")) return false;
                bool ok;
                try { ok = g.Draw(tex, off.X, off.Y, k, alpha); }
                finally { Com.Release(ref tex); }
                return Check(Com.Fn<Com.HrFn>(surf, SURF_END)(surf), "EndDraw") && ok;
            }
        }

        bool UploadInts(IntPtr surf, int w, int h, int[] px)
        {
            GCHandle g = GCHandle.Alloc(px, GCHandleType.Pinned);
            try { return Upload(surf, null, w, h, g.AddrOfPinnedObject(), w * 4); }
            finally { g.Free(); }
        }

        bool UploadBytes(IntPtr surf, DRect rect, byte[] px)
        {
            GCHandle g = GCHandle.Alloc(px, GCHandleType.Pinned);
            try { return Upload(surf, rect, rect.Width, rect.Height, g.AddrOfPinnedObject(), rect.Width * 4); }
            finally { g.Free(); }
        }

        bool Build(IntPtr bits, List<GifTile> tiles)
        {
            DesktopHost.Host host = DesktopHost.Find(ConfigStore.RootValue("EffectHost", "auto").ToLowerInvariant());
            if (host == null) { Error = "바탕화면 창을 찾지 못함"; return false; }
            hostWnd = host.Parent;
            DesktopHost.POINT p = new DesktopHost.POINT();
            p.X = mon.X; p.Y = mon.Y;
            DesktopHost.ScreenToClient(host.Parent, ref p);
            System.Windows.Forms.CreateParams cp = new System.Windows.Forms.CreateParams();
            cp.Caption = "WallpaperChangerGpu";
            cp.Parent = host.Parent;
            cp.Style = WS_CHILD | WS_CLIPSIBLINGS;
            // 24H2 바탕화면 안에서는 겹침 창이어야 합성됨 (예전 방식 창과 같게). 그림은 그 위에 DirectComposition 으로
            cp.ExStyle = WS_EX_NOACTIVATE | WS_EX_LAYERED;
            cp.X = p.X; cp.Y = p.Y; cp.Width = W; cp.Height = H;
            win = new Win();
            win.CreateHandle(cp);
            if (win.Handle == IntPtr.Zero) { Error = "창 만들기 실패"; return false; }
            if (!SetLayeredWindowAttributes(win.Handle, 0, 255, 2)) { Error = "겹침 창이 되지 않음"; return false; }

            if (!Check(Com.Fn<Com.TargetFn>(dcomp, DEV_TARGET)(dcomp, win.Handle, 1, out target), "CreateTargetForHwnd")) return false;
            root = NewVisual();
            if (root == IntPtr.Zero) return false;
            // 함수 순서 확인 (안전한 방법): 3번 칸이 '움직임으로 OffsetX' 이면 빈 값에 오류를 돌려줌. 성공하면 순서가 달라서 쓰지 않음
            if (Com.Fn<Com.PtrFn>(root, VIS_OFFSETX_ANIM)(root, IntPtr.Zero) >= 0) { Error = "DirectComposition 함수 순서가 예상과 다름"; Failed = true; return false; }
            if (!Check(Com.Fn<Com.FloatFn>(root, VIS_OFFSETX)(root, 0f), "SetOffsetX")) return false;
            if (!Check(Com.Fn<Com.PtrFn>(target, TGT_SETROOT)(target, root), "SetRoot")) return false;

            // 바탕: 지금 화면 (투명한 GIF 칸 자리는 그 뒤 바탕으로). 안 비치는 칸 하나가 화면을 다 덮으면 바탕은 안 만듦
            bool covered = false;
            foreach (GifTile t in tiles)
                if (!t.Alpha && t.HasMedia && t.Dest.X <= 0 && t.Dest.Y <= 0 && t.Dest.Right >= W && t.Dest.Bottom >= H) covered = true;   // 아직 안 푼 칸은 바탕이 보여야 함
            if (!covered)
            {
                baseSurf = NewSurface(W, H, false);
                baseVis = NewVisual();
                if (baseSurf == IntPtr.Zero || baseVis == IntPtr.Zero) return false;
                if (!Upload(baseSurf, null, W, H, bits, W * 4)) return false;
                foreach (GifTile t in tiles)
                    if (t.Alpha && t.Bg != null && t.Dest.Width > 0 && t.Dest.Height > 0)
                        if (!UploadBytes(baseSurf, t.Dest, t.Bg)) return false;
                if (!Content(baseVis, baseSurf) || !Add(root, baseVis)) return false;
            }

            foreach (GifTile t in tiles) if (!AddTile(t)) return false;

            if (!Commit()) return false;
            SetWindowPos(win.Handle, host.InsertAfter, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
            DesktopHost.SinkWorker(host);
            ShowWindow(win.Handle, 8 /* SW_SHOWNA */);
            return true;
        }

        // 칸: 칸 자리로 자르는 상자 + 원래 크기 그림을 늘려 놓은 그림
        //  아직 안 푼 칸(가려진 채 만들어짐)은 자리만: 그림은 풀린 뒤 Resurface 로 (그 전엔 바탕이 보임)
        bool AddTile(GifTile t)
        {
            if (t.Dest.Width <= 0 || t.Dest.Height <= 0 || t.SrcW <= 0 || t.SrcH <= 0) return true;
            TileView v = new TileView();
            views[t] = v;
            v.Box = NewVisual();
            v.Visual = NewVisual();
            if (v.Box == IntPtr.Zero || v.Visual == IntPtr.Zero) return false;
            IntPtr bx = v.Box, vi = v.Visual;
            if (!Check(Com.Fn<Com.FloatFn>(bx, VIS_OFFSETX)(bx, t.Dest.X), "SetOffsetX")) return false;
            if (!Check(Com.Fn<Com.FloatFn>(bx, VIS_OFFSETY)(bx, t.Dest.Y), "SetOffsetY")) return false;
            Com.RectF clip; clip.Left = 0; clip.Top = 0; clip.Right = t.Dest.Width; clip.Bottom = t.Dest.Height;
            if (!Check(Com.Fn<Com.RectFFn>(bx, VIS_CLIP)(bx, ref clip), "SetClip")) return false;
            if (!Check(Com.Fn<Com.IntFn>(vi, VIS_INTERP)(vi, 1 /* LINEAR */), "SetBitmapInterpolationMode")) return false;
            if (!Check(Com.Fn<Com.IntFn>(vi, VIS_BORDER)(vi, 1 /* HARD */), "SetBorderMode")) return false;
            if (!Check(Com.Fn<Com.IntFn>(bx, VIS_BORDER)(bx, 1 /* HARD */), "SetBorderMode")) return false;
            if (t.HasMedia && !Resurface(t)) return false;
            return Add(bx, vi) && Add(root, bx);
        }

        // 칸 그림을 (다시) 만듦: 처음 풀렸을 때, 또는 다시 풀었더니 크기·투명이 달라졌을 때. 같으면 그대로
        public bool Resurface(GifTile t)
        {
            TileView v;
            if (Failed || !views.TryGetValue(t, out v)) return false;
            if (t.SrcW <= 0 || t.SrcH <= 0) return true;
            if (v.Surface != IntPtr.Zero && v.W == t.SrcW && v.H == t.SrcH && v.Alpha == t.Alpha) return true;
            IntPtr old = v.Surface;
            v.Surface = NewSurface(t.SrcW, t.SrcH, t.Alpha);
            if (v.Surface == IntPtr.Zero) { v.Surface = old; return false; }
            v.W = t.SrcW; v.H = t.SrcH; v.Alpha = t.Alpha;
            v.Buf = null;
            IntPtr vi = v.Visual;
            DRect full = t.Full; DRectF s = t.SrcRect;
            double kx = full.Width / Math.Max(0.001, (double)s.Width), ky = full.Height / Math.Max(0.001, (double)s.Height);
            Com.Matrix32 mx;
            mx.M11 = (float)kx; mx.M12 = 0; mx.M21 = 0; mx.M22 = (float)ky;
            mx.M31 = (float)(full.X - t.Dest.X - s.X * kx); mx.M32 = (float)(full.Y - t.Dest.Y - s.Y * ky);
            if (!Check(Com.Fn<Com.MatrixFn>(vi, VIS_TRANSFORM)(vi, ref mx), "SetTransform")) return false;
            UpdateTile(t);
            if (Failed) return false;
            bool ok = Content(vi, v.Surface);
            Com.Release(ref old);
            return ok;
        }

        // 칸의 지금 장면을 그래픽카드로 (원래 크기 그대로). 화면 반영은 Present
        public void UpdateTile(GifTile t)
        {
            TileView v;
            if (Failed || !views.TryGetValue(t, out v)) return;
            if (v.Surface == IntPtr.Zero || v.W != t.SrcW || v.H != t.SrcH) return;   // 아직 그림이 없거나 크기가 바뀜 (Resurface 가 먼저)
            int n = t.SrcW * t.SrcH;
            if (t.Vid != null)
            {
                // 그래픽카드로 푼 영상: 칸 그림에 바로 그림 (CPU 를 거치지 않음)
                GpuVideoFeed gf = t.Vid as GpuVideoFeed;
                if (gf != null && gf.OnGpu && gf.Width == t.SrcW && gf.Height == t.SrcH) { DrawVideo(v.Surface, gf); return; }
                int[] raw = t.Vid.Current;
                if (raw == null || raw.Length < n) return;
                UploadInts(v.Surface, t.SrcW, t.SrcH, raw);
                return;
            }
            if (t.Fr == null) return;
            int k = t.Index;
            if (k < 0 || k >= t.Fr.Count) return;
            // GIF 장면을 그래픽카드에 올려 두고 거기서 바로 그림 (6.7.5). 색이 256개 넘는 장면·못 올리면 예전처럼 CPU 에서
            if (t.Fr.Width == t.SrcW && t.Fr.Height == t.SrcH && t.Fr.ToGpu(k) && DrawGif(v.Surface, t.Fr, k, v.Alpha)) return;
            byte[] ix;
            int[] pal, rw;
            if (!t.Fr.Frame(k, out ix, out pal, out rw)) return;
            if (v.Buf == null || v.Buf.Length < n) v.Buf = new int[n];
            int[] buf = v.Buf;
            if (ix != null && pal != null)
            {
                if (ix.Length < n) return;
                if (v.Alpha) for (int i = 0; i < n; i++) { int c = pal[ix[i]]; buf[i] = ((c >> 24) & 255) == 0 ? 0 : (c | unchecked((int)0xFF000000)); }
                else for (int i = 0; i < n; i++) buf[i] = pal[ix[i]];
            }
            else if (rw != null)
            {
                if (rw.Length < n) return;
                if (v.Alpha) for (int i = 0; i < n; i++) { int c = rw[i]; buf[i] = ((c >> 24) & 255) == 0 ? 0 : (c | unchecked((int)0xFF000000)); }
                else Array.Copy(rw, buf, n);
            }
            else return;
            UploadInts(v.Surface, t.SrcW, t.SrcH, buf);
        }

        // 모아 둔 바뀜을 화면에 반영
        public void Present() { if (!Failed) Commit(); }

        // ---------------- 꾸미기 ----------------
        // 꾸미기: 투명한 화면 한 장 (꾸미기가 있을 때만 만듦. 칸들보다 위)
        bool EnsureOv()
        {
            if (ovSurf != IntPtr.Zero) return true;
            if (Failed || root == IntPtr.Zero) return false;
            ovBuf = Marshal.AllocHGlobal(new IntPtr((long)W * H * 4));
            Clear(ovBuf, W * 4, new DRect(0, 0, W, H));
            ovSurf = NewSurface(W, H, true);
            ovVis = NewVisual();
            if (ovSurf == IntPtr.Zero || ovVis == IntPtr.Zero) return false;
            if (!Upload(ovSurf, null, W, H, ovBuf, W * 4)) return false;
            if (!Check(Com.Fn<Com.IntFn>(ovVis, VIS_INTERP)(ovVis, 0 /* NEAREST: 1:1 이라 흐려지지 않게 */), "SetBitmapInterpolationMode")) return false;
            return Content(ovVis, ovSurf) && Add(root, ovVis);
        }

        // last 자리를 지우고 꾸미기를 다시 그림. now 에 이번에 그린 자리를 담음 (화면 반영은 Present)
        public void DrawOverlay(OverlayLayer o, List<DRect> last, List<DRect> now)
        {
            if (o == null && ovSurf == IntPtr.Zero) { now.Clear(); return; }
            if (!EnsureOv()) return;
            foreach (DRect r in last) Clear(ovBuf, W * 4, r);
            now.Clear();
            if (o != null)
            {
                try { o.Draw(ovBuf, W * 4, OverlayLayer.Now, now); }
                catch (Exception ex) { OverlayLayer.DrawFailed(mon.Index, ex); }
            }
            SendDirty(last, now);
        }

        // 꾸미기 화면을 없앰 (꾸미기를 끄거나 바꿀 때. 메모리도 돌려줌)
        public void ClearOverlay()
        {
            if (ovVis != IntPtr.Zero && root != IntPtr.Zero && !Failed) Check(Com.Fn<Com.PtrFn>(root, VIS_REMOVE)(root, ovVis), "RemoveVisual");
            Com.Release(ref ovVis);
            Com.Release(ref ovSurf);
            if (ovBuf != IntPtr.Zero) { Marshal.FreeHGlobal(ovBuf); ovBuf = IntPtr.Zero; }
        }

        void Clear(IntPtr bb, int stride, DRect r)
        {
            r.Intersect(new DRect(0, 0, W, H));
            if (r.Width <= 0 || r.Height <= 0) return;
            int rb = r.Width * 4;
            if (zeroRow == null || zeroRow.Length < rb) zeroRow = new byte[Math.Max(rb, W * 4)];
            long b0 = bb.ToInt64();
            for (int y = r.Y; y < r.Bottom; y++) Marshal.Copy(zeroRow, 0, new IntPtr(b0 + (long)y * stride + r.X * 4L), rb);
        }

        // 바뀐 곳을 64px 줄로 묶어 줄마다 한 번만 올림 (반 넘게 바뀌면 통째로)
        void SendDirty(List<DRect> a, List<DRect> b)
        {
            const int C = 64;
            int rows = (H + C - 1) / C;
            int[] x0 = new int[rows], x1 = new int[rows];
            for (int i = 0; i < rows; i++) { x0[i] = int.MaxValue; x1[i] = -1; }
            foreach (List<DRect> list in new List<DRect>[] { a, b })
                foreach (DRect r0 in list)
                {
                    DRect r = DRect.Intersect(r0, new DRect(0, 0, W, H));
                    if (r.Width <= 0 || r.Height <= 0) continue;
                    for (int cy = r.Top / C; cy <= (r.Bottom - 1) / C; cy++)
                    {
                        if (r.Left < x0[cy]) x0[cy] = r.Left;
                        if (r.Right > x1[cy]) x1[cy] = r.Right;
                    }
                }
            long area = 0;
            for (int cy = 0; cy < rows; cy++) if (x1[cy] > x0[cy]) area += (long)(x1[cy] - x0[cy]) * C;
            if (area == 0) return;
            if (area * 2 > (long)W * H) { Upload(ovSurf, null, W, H, ovBuf, W * 4); return; }
            for (int cy = 0; cy < rows && !Failed; cy++)
            {
                if (x1[cy] <= x0[cy]) continue;
                int y = cy * C, h = Math.Min(C, H - y);
                DRect r = new DRect(x0[cy], y, x1[cy] - x0[cy], h);
                Upload(ovSurf, r, r.Width, r.Height, new IntPtr(ovBuf.ToInt64() + (long)y * W * 4 + r.X * 4L), W * 4);
            }
        }

        // ---------------- 보이는지 확인 ----------------
        // 꾸미기 화면에 작은 자주색 점 5개를 잠깐 찍음 (화면을 찍어 보고 바로 지움)
        static readonly double[][] ProbeAt = { new[] { 0.5, 0.5 }, new[] { 0.35, 0.3 }, new[] { 0.72, 0.3 }, new[] { 0.35, 0.72 }, new[] { 0.72, 0.72 } };
        const int ProbeSize = 4;

        public void ShowProbe(bool on)
        {
            if (on) { if (!EnsureOv()) return; }
            if (ovBuf == IntPtr.Zero || Failed) return;
            byte[] row = new byte[ProbeSize * 4];
            if (on) for (int i = 0; i < ProbeSize; i++) { row[i * 4] = 255; row[i * 4 + 1] = 0; row[i * 4 + 2] = 255; row[i * 4 + 3] = 255; }
            foreach (double[] f in ProbeAt)
            {
                int x = (int)(W * f[0]), y = (int)(H * f[1]);
                for (int yy = 0; yy < ProbeSize; yy++) Marshal.Copy(row, 0, new IntPtr(ovBuf.ToInt64() + (long)(y + yy) * W * 4 + x * 4L), row.Length);
                Upload(ovSurf, new DRect(x, y, ProbeSize, ProbeSize), ProbeSize, ProbeSize, new IntPtr(ovBuf.ToInt64() + (long)y * W * 4 + x * 4L), W * 4);
            }
        }

        // 화면에서 자주색 점이 몇 개 보이는지 (화면 좌표로 찍어 봄). looked = 바탕화면이 드러난 자리 수 (다른 창 아래 자리는 안 셈)
        public string ProbeColors = "";

        public int CountProbe(out int looked)
        {
            int hits = 0;
            looked = 0;
            ProbeColors = "";
            IntPtr dc = GetDC(IntPtr.Zero);
            if (dc == IntPtr.Zero) return -1;
            try
            {
                System.Text.StringBuilder sb = new System.Text.StringBuilder(64);
                foreach (double[] f in ProbeAt)
                {
                    int x = mon.X + (int)(W * f[0]) + ProbeSize / 2, y = mon.Y + (int)(H * f[1]) + ProbeSize / 2;
                    PT pt; pt.X = x; pt.Y = y;
                    IntPtr top = GetAncestor(WindowFromPoint(pt), 2 /* GA_ROOT */);
                    sb.Length = 0;
                    if (top != IntPtr.Zero) GetClassName(top, sb, 64);
                    string cls = sb.ToString();
                    if (cls != "Progman" && cls != "WorkerW") { ProbeColors += " 가림(" + cls + ")"; continue; }   // 다른 창이 덮은 자리
                    uint c = GetPixel(dc, x, y);
                    if (c == 0xFFFFFFFF) { ProbeColors += " 못읽음"; continue; }
                    looked++;
                    int r = (int)(c & 255), g = (int)((c >> 8) & 255), b = (int)((c >> 16) & 255);
                    ProbeColors += " #" + r.ToString("X2") + g.ToString("X2") + b.ToString("X2");
                    if (r > 190 && b > 190 && g < 90) hits++;
                }
            }
            finally { ReleaseDC(IntPtr.Zero, dc); }
            return hits;
        }

        public void Dispose()
        {
            foreach (TileView v in views.Values)
            {
                Com.Release(ref v.Visual);
                Com.Release(ref v.Box);
                Com.Release(ref v.Surface);
            }
            views.Clear();
            Com.Release(ref ovVis);
            Com.Release(ref ovSurf);
            Com.Release(ref baseVis);
            Com.Release(ref baseSurf);
            Com.Release(ref root);
            Com.Release(ref target);
            if (dcomp != IntPtr.Zero) { try { Com.Fn<Com.HrFn>(dcomp, DEV_COMMIT)(dcomp); } catch (Exception) { } }
            if (win != null) { try { win.DestroyHandle(); } catch (Exception) { } win = null; }
            if (ovBuf != IntPtr.Zero) { Marshal.FreeHGlobal(ovBuf); ovBuf = IntPtr.Zero; }
        }
    }
}
