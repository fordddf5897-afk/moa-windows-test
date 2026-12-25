using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;

namespace WallpaperChanger
{
    // ------------------------------------------------------------------
    // 겹침 창(layered window)으로 하는 전환. 방식 (settings.ini 맨 위의 EffectRender):
    //  - lwa      : 보통 창처럼 WM_PAINT 로 그리고, 겹침 속성은 SetLayeredWindowAttributes(불투명) 로만 줌 (기본)
    //               Windows 11 24H2 이후 바탕화면(Progman) 안에서 보이게 하는 방식
    //  - blend    : UpdateLayeredWindow 로 "이전 사진 → 새 사진"을 섞은 그림을 매 장면 올림 (4.3.3~4.3.5 기본)
    //  - pixel    : 픽셀마다 투명도를 넣은 새 사진을 매 장면 다시 올림 (아이콘 창과 같은 방식)
    //  - constant : 새 사진은 한 번만 올리고 창 전체 투명도만 바꿈 (가장 가볍지만 26H2 바탕화면에선 무시됨)
    // 장면 자체는 Effects.cs 의 Compositor 가 만듦 (페이드 말고는 항상 불투명한 창에 직접 그림)
    // ------------------------------------------------------------------
    public class LayerWindow : System.Windows.Forms.NativeWindow, IDisposable
    {
        [StructLayout(LayoutKind.Sequential)] struct SIZE { public int cx; public int cy; }
        [StructLayout(LayoutKind.Sequential)] struct PT { public int x; public int y; }
        [StructLayout(LayoutKind.Sequential)] struct BLENDFUNCTION { public byte BlendOp; public byte BlendFlags; public byte SourceConstantAlpha; public byte AlphaFormat; }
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

        [DllImport("user32.dll")] static extern bool IsWindow(IntPtr h);
        [DllImport("user32.dll", SetLastError = true)]
        static extern bool UpdateLayeredWindow(IntPtr hwnd, IntPtr hdcDst, IntPtr pptDst, ref SIZE psize, IntPtr hdcSrc, ref PT pptSrc, int crKey, ref BLENDFUNCTION pblend, int flags);
        [DllImport("user32.dll", SetLastError = true, EntryPoint = "UpdateLayeredWindow")]
        static extern bool UpdateLayeredAlpha(IntPtr hwnd, IntPtr hdcDst, IntPtr pptDst, IntPtr psize, IntPtr hdcSrc, IntPtr pptSrc, int crKey, ref BLENDFUNCTION pblend, int flags);
        [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr h, int index);
        [DllImport("user32.dll", SetLastError = true)] static extern bool SetLayeredWindowAttributes(IntPtr h, uint key, byte alpha, uint flags);
        [DllImport("user32.dll")] static extern IntPtr BeginPaint(IntPtr h, out PAINTSTRUCT ps);
        [DllImport("user32.dll")] static extern bool EndPaint(IntPtr h, ref PAINTSTRUCT ps);
        [DllImport("user32.dll")] static extern bool InvalidateRect(IntPtr h, IntPtr rect, bool erase);
        [DllImport("user32.dll")] static extern bool UpdateWindow(IntPtr h);
        [DllImport("gdi32.dll")] static extern int SetDIBitsToDevice(IntPtr hdc, int x, int y, int w, int h, int sx, int sy, int startScan, int lines, IntPtr bits, ref BITMAPINFOHEADER bmi, uint usage);
        [DllImport("gdi32.dll")] static extern IntPtr CreateCompatibleDC(IntPtr dc);
        [DllImport("gdi32.dll")] static extern IntPtr SelectObject(IntPtr dc, IntPtr obj);
        [DllImport("gdi32.dll")] static extern bool DeleteObject(IntPtr obj);
        [DllImport("gdi32.dll")] static extern bool DeleteDC(IntPtr dc);
        [DllImport("gdi32.dll")] static extern IntPtr CreateDIBSection(IntPtr dc, ref BITMAPINFOHEADER bmi, uint usage, out IntPtr bits, IntPtr section, uint offset);

        const int WS_CHILD = 0x40000000, WS_CLIPSIBLINGS = 0x04000000, WS_EX_LAYERED = 0x80000, WS_EX_NOACTIVATE = 0x08000000;
        const int ULW_ALPHA = 2, AC_SRC_ALPHA = 1, LWA_ALPHA = 2;
        const int WM_PAINT = 0x000F, WM_ERASEBKGND = 0x0014;

        public string Error = "";
        public string Mode = "lwa";
        public string Effect = "Fade";
        public string Dir = "Left";
        public string Note = "";             // 기록용 (가챠 등급 등)
        Compositor comp;
        TileSet tileset;                     // 칸마다 효과일 때 (comp 대신)
        public FxTiles Tiles;                // null = 화면 전체 하나
        public string[] TileEffects { get { return tileset != null ? tileset.Effects : null; } }
        // 차례로(도미노)는 칸마다 따로 부드럽게 하므로 시간 그대로 받음
        public bool LinearTime { get { return Tiles != null && Tiles.Cascade; } }
        // 움직이는 이전·새 화면 (GIF·영상): 효과가 도는 동안 바뀐 곳을 받아 와서 그 장면으로 그림
        public ILiveScreen LiveFrom, LiveTo;
        public bool IsLive { get { return !released && (LiveFrom != null || LiveTo != null) && (comp != null || tileset != null); } }
        double lastOvDraw = -1e9;

        // 화면 전환과 같이 나타나는 글귀: 이전 글귀는 이전 그림에, 새 글귀는 새 그림에 넣어 두고 효과가 같이 바꿈
        //  움직이는 화면이 글귀 자리를 바꾸면 깨끗한 그림(Clean)을 고쳐 두고 글귀를 다시 넣음
        class Baked { public QuoteSprite Q; public int Part; public Rectangle R; public byte[] Clean; }
        List<Baked> bakedFrom, bakedTo;   // "화면 전환과 같이" 글귀 칸마다 하나
        bool syncChecked, syncQuotes;

        void BakeQuotes()
        {
            if (released || (comp == null && tileset == null)) return;
            OverlayLayer ov = CurrentOverlay();
            if (ov == null) return;
            if (!syncChecked)
            {
                syncChecked = true;
                syncQuotes = ov.SyncQuotes;
                if (syncQuotes && LiveFrom != null && fromPixels != null) bakedFrom = Bake(ov, LiveFrom.Quote, fromPixels, false);
            }
            if (syncQuotes && bakedTo == null && LiveTo != null && toPixels != null)
            {
                QuoteSprite q = LiveTo.Quote;   // 새 화면 글귀가 아직 준비 중이면 다음 장면에
                if (q != null) bakedTo = Bake(ov, q, toPixels, true);
            }
        }

        List<Baked> Bake(OverlayLayer ov, QuoteSprite q, byte[] px, bool isTo)
        {
            if (q == null) return null;
            List<Baked> list = new List<Baked>();
            List<Rectangle> dirty = new List<Rectangle>();
            foreach (KeyValuePair<int, Rectangle> kv in ov.SyncPlacements(q))
            {
                Rectangle r = kv.Value;
                r.Intersect(new Rectangle(0, 0, width, height));
                if (r.Width <= 0 || r.Height <= 0) continue;
                Baked b = new Baked();
                b.Q = q; b.Part = kv.Key; b.R = r; b.Clean = new byte[r.Width * r.Height * 4];
                CopyBaked(b, px, r, true);
                list.Add(b);
                dirty.Add(r);
            }
            // 깨끗한 그림을 다 떠 둔 뒤에 그림 (칸끼리 겹쳐도 깨끗한 그림에 글귀가 섞이지 않게)
            foreach (Baked b in list) PaintBaked(ov, b, px);
            if (tileset != null && dirty.Count > 0) tileset.Refresh(px, width, isTo, dirty);
            return list.Count > 0 ? list : null;
        }

        // px 와 b.Clean 사이에서 area 부분 복사 (toClean = px → Clean)
        void CopyBaked(Baked b, byte[] px, Rectangle area, bool toClean)
        {
            area.Intersect(b.R);
            if (area.Width <= 0 || area.Height <= 0) return;
            int rb = area.Width * 4;
            for (int y = area.Y; y < area.Bottom; y++)
            {
                int po = (y * width + area.X) * 4, co = ((y - b.R.Y) * b.R.Width + (area.X - b.R.X)) * 4;
                if (toClean) Buffer.BlockCopy(px, po, b.Clean, co, rb);
                else Buffer.BlockCopy(b.Clean, co, px, po, rb);
            }
        }

        void PaintBaked(OverlayLayer ov, Baked b, byte[] px)
        {
            CopyBaked(b, px, b.R, false);
            GCHandle h = GCHandle.Alloc(px, GCHandleType.Pinned);
            try { ov.DrawQuotePart(b.Q, b.Part, h.AddrOfPinnedObject(), width * 4, null); }
            catch (Exception) { }
            finally { h.Free(); }
        }

        // 움직이는 화면이 바꾼 곳이 글귀 자리와 겹치면: 깨끗한 그림을 고치고 글귀를 다시 넣음 (changed 에 글귀 자리 추가)
        void FixBaked(List<Baked> list, byte[] px, List<Rectangle> changedNow)
        {
            if (list == null) return;
            foreach (Baked b in list) FixBaked(b, px, changedNow);
        }

        void FixBaked(Baked b, byte[] px, List<Rectangle> changedNow)
        {
            if (b == null) return;
            bool hit = false;
            foreach (Rectangle c in changedNow)
                if (c.IntersectsWith(b.R)) { CopyBaked(b, px, c, true); hit = true; }
            if (!hit) return;
            OverlayLayer ov = CurrentOverlay();
            if (ov == null) return;
            PaintBaked(ov, b, px);
            changedNow.Add(b.R);
        }

        // 전환 효과 위에 얹을 꾸미기 (새 화면 것 우선)
        OverlayLayer CurrentOverlay()
        {
            OverlayLayer o = LiveTo != null ? LiveTo.Overlay : null;
            if (o == null && LiveFrom != null) o = LiveFrom.Overlay;
            return o != null && o.W == width && o.H == height ? o : null;
        }
        readonly List<Rectangle> changed = new List<Rectangle>();
        double lastT = -1;
        bool begun;
        int width, height;
        byte[] fromPixels, toPixels;         // BGRA
        IntPtr memDC, dib, bits, oldObj;     // 화면에 올릴 그림
        bool ownBits;                        // lwa: bits 를 직접 잡았음
        bool released;                       // 효과가 끝나 마지막 장면만 남김
        BITMAPINFOHEADER header;

        // 효과 창 핸들
        public IntPtr Hwnd { get { return Handle; } }

        // ---------------- 그래픽카드로 그리기 (6.7.0) ----------------
        FxGpuView gview;
        bool gpuWanted, gpuTried, gpuBakedTo, gpuFailLogged;
        static bool gpuErrorLogged;
        public bool OnGpu { get { return gview != null && !gview.Failed; } }

        bool GpuEffectsOk()
        {
            if (tileset != null) { foreach (string fx in tileset.Effects) if (!Compositor.GpuSupports(fx)) return false; return true; }
            return comp != null && Compositor.GpuSupports(comp.Effect);
        }

        // 전환 효과 스레드에서: 그래픽카드 창 만들기 (처음 한 번). 못 하면 CPU 로
        bool EnsureGpu()
        {
            if (!gpuWanted || released) return false;
            if (gview != null) return !gview.Failed;
            if (gpuTried) return false;
            gpuTried = true;
            string err;
            gview = FxGpuView.Create(Handle, width, height, fromPixels, toPixels, comp, tileset, LiveFrom, LiveTo, out err);
            if (gview == null)
            {
                gpuWanted = false;
                if (!IsWindow(Handle)) { StartCpu(); return false; }   // 6.9.3: 탐색기가 다시 켜져 효과 창이 없어진 것 → 고장이 아님 (다음 효과는 다시 그래픽카드로)
                FxDev.Broken = true;   // 이번에 켜 있는 동안은 CPU 로
                if (!gpuErrorLogged) { gpuErrorLogged = true; Log.Write("전환 효과를 그래픽카드로 그리지 못해 CPU 로 그려요 (" + err + ")"); }
                StartCpu();
                return false;
            }
            // CPU 재료는 이제 필요 없음 (메모리)
            if (comp != null) comp.DropPixels();
            if (tileset != null) tileset.DropPixels();
            fromPixels = null;
            toPixels = null;
            return true;
        }

        // CPU 로 그리기 시작 (lwa)
        void StartCpu()
        {
            if (tileset != null) tileset.EnsureCrops(fromPixels, toPixels);   // 칸 조각을 안 만들어 두었으면 지금 (6.7.8)
            if (bits == IntPtr.Zero) { bits = Marshal.AllocHGlobal(new IntPtr((long)width * height * 4)); ownBits = true; }
            BakeQuotes();
            RenderAt(lastT < 0 ? 0 : lastT);
        }

        bool GpuBake(OverlayLayer ov)
        {
            if (ov == null) return false;
            bool did = false;
            if (!syncChecked)
            {
                syncChecked = true;
                syncQuotes = ov.SyncQuotes;
                if (syncQuotes && LiveFrom != null) { gview.BakeQuotes(false, ov, LiveFrom.Quote); did = true; }
            }
            if (syncQuotes && !gpuBakedTo && LiveTo != null)
            {
                QuoteSprite q = LiveTo.Quote;
                if (q != null) { gview.BakeQuotes(true, ov, q); gpuBakedTo = true; did = true; }
            }
            return did;
        }

        // 그래픽카드로 한 장면 (force = 바뀐 게 없어도 그림)
        bool GpuFrame(double t, bool force)
        {
            OverlayLayer ov = CurrentOverlay();
            bool baked = GpuBake(ov);
            bool moved = gview.Pull() || baked;
            double now = OverlayLayer.Now;
            bool ovMoved = ov != null && (ov.Animating(now) || now - lastOvDraw > 1000);
            if (!force && t == lastT && !moved && !ovMoved) return true;
            if (force || t != lastT || moved) gview.Render(t);
            lastT = t;
            if (ov != null && (ovMoved || force)) { gview.DrawOverlay(ov, now, !syncQuotes); lastOvDraw = now; }
            gview.Commit();
            if (gview.Failed)
            {
                bool there = IsWindow(Handle);
                if (there && !gpuFailLogged) { gpuFailLogged = true; Log.Write("전환 효과 그래픽카드 오류 - " + gview.Error + " (이번 효과는 여기서 멈춤)"); }
                if (there) FxDev.Broken = true;
                released = true;   // 재료를 이미 버려서 CPU 로 이어 갈 수 없음: 마지막 장면만 남김
            }
            return true;
        }

        public static bool IsMode(string m) { return m == "lwa" || m == "blend" || m == "pixel" || m == "constant"; }

        public bool Create(IntPtr parent, int x, int y, int w, int h)
        {
            width = w; height = h;
            System.Windows.Forms.CreateParams cp = new System.Windows.Forms.CreateParams();
            cp.Caption = "WallpaperChangerTransition";
            cp.Parent = parent;
            cp.Style = WS_CHILD | WS_CLIPSIBLINGS;
            cp.ExStyle = WS_EX_LAYERED | WS_EX_NOACTIVATE;
            cp.X = x; cp.Y = y; cp.Width = w; cp.Height = h;
            CreateHandle(cp);
            if (Handle == IntPtr.Zero) { Error = "창 만들기 실패"; return false; }
            if ((GetWindowLong(Handle, -20) & WS_EX_LAYERED) == 0) { Error = "겹침 창이 되지 않음"; return false; }
            if (Mode == "lwa" && !SetLayeredWindowAttributes(Handle, 0, 255, LWA_ALPHA))
            {
                Error = "겹침 속성 설정 실패 (" + Marshal.GetLastWin32Error() + ")";
                return false;
            }
            return true;
        }

        // 사진을 읽어 두고 첫 장면을 올림 (창을 보이게 해도 화면은 그대로인 상태)
        public bool Prepare(string fromPath, string toPath)
        {
            if ((Effect != "Fade" || Tiles != null) && Mode != "lwa") Mode = "blend";   // 페이드 말고는 직접 그리기만
            toPixels = LoadPixels(toPath);
            gpuWanted = Mode == "lwa" && FxDev.Wanted;
            if (Mode == "blend" || Mode == "lwa")
            {
                fromPixels = LoadPixels(fromPath);
                if (Tiles != null)
                {
                    // 6.7.8: 그래픽카드로 그릴 것 같으면 칸 조각(화면 두 장만큼)은 만들지 않음 — CPU 로 그리게 되면 그때 만듦
                    tileset = new TileSet(fromPixels, toPixels, width, height, Tiles, gpuWanted);
                    Note = tileset.Note;
                    if (gpuWanted && !GpuEffectsOk()) tileset.EnsureCrops(fromPixels, toPixels);   // 그래픽카드가 못 그리는 효과: 처음부터 CPU
                    if (LiveFrom == null && LiveTo == null && !(gpuWanted && GpuEffectsOk()))
                    {
                        fromPixels = null;   // 칸마다 잘라서 들고 있음
                        toPixels = null;
                    }
                }
                else
                {
                    comp = new Compositor(fromPixels, toPixels, width, height, Effect, Dir, TransitionFx.NextSeed());
                    Note = comp.Note;
                }
            }

            if (Mode == "lwa")
            {
                header = new BITMAPINFOHEADER();
                header.biSize = Marshal.SizeOf(typeof(BITMAPINFOHEADER));
                header.biWidth = width;
                header.biHeight = -height;   // 위에서 아래로
                header.biPlanes = 1;
                header.biBitCount = 32;
                gpuWanted = gpuWanted && GpuEffectsOk();
                if (gpuWanted)
                {
                    // 그래픽카드: 셰이더만 뒤에서 미리 컴파일. 그리기 재료는 창 스레드에서 처음 그릴 때 (Sync)
                    try
                    {
                        if (tileset != null) foreach (string fx in tileset.Effects) FxGpuView.Warm(fx);
                        else FxGpuView.Warm(comp.Effect);
                    }
                    catch (Exception) { }
                    return true;
                }
                bits = Marshal.AllocHGlobal(new IntPtr((long)width * height * 4));
                ownBits = true;
                BakeQuotes();
                RenderAt(0);   // 첫 장면 = 지금 바탕화면과 같은 이전 사진
                return true;     // 창이 보이게 되면 WM_PAINT 로 그려짐
            }

            BITMAPINFOHEADER bi = new BITMAPINFOHEADER();
            bi.biSize = Marshal.SizeOf(typeof(BITMAPINFOHEADER));
            bi.biWidth = width;
            bi.biHeight = -height;   // 위에서 아래로
            bi.biPlanes = 1;
            bi.biBitCount = 32;
            dib = CreateDIBSection(IntPtr.Zero, ref bi, 0, out bits, IntPtr.Zero, 0);
            if (dib == IntPtr.Zero) { Error = "그림 버퍼 만들기 실패"; return false; }
            memDC = CreateCompatibleDC(IntPtr.Zero);
            oldObj = SelectObject(memDC, dib);

            if (Mode == "constant")
            {
                Marshal.Copy(toPixels, 0, bits, toPixels.Length);
                return Push(0, false);
            }
            return Frame(0);
        }

        // 사진 → 창 크기의 BGRA 바이트 (크기가 같으면 한 픽셀도 바꾸지 않고 그대로)
        byte[] LoadPixels(string path)
        {
            using (FileStream fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
            using (Image img = Image.FromStream(fs))
            using (Bitmap bmp = new Bitmap(width, height, PixelFormat.Format32bppArgb))
            {
                using (Graphics g = Graphics.FromImage(bmp))
                {
                    g.CompositingMode = CompositingMode.SourceCopy;
                    bool same = img.Width == width && img.Height == height;
                    g.InterpolationMode = same ? InterpolationMode.NearestNeighbor : InterpolationMode.HighQualityBicubic;
                    g.PixelOffsetMode = PixelOffsetMode.Half;
                    g.DrawImage(img, new Rectangle(0, 0, width, height), 0, 0, img.Width, img.Height, GraphicsUnit.Pixel);
                }
                BitmapData bd = bmp.LockBits(new Rectangle(0, 0, width, height), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
                try
                {
                    byte[] data = new byte[width * height * 4];
                    for (int y = 0; y < height; y++)
                        Marshal.Copy(new IntPtr(bd.Scan0.ToInt64() + (long)y * bd.Stride), data, y * width * 4, width * 4);
                    return data;
                }
                finally { bmp.UnlockBits(bd); }
            }
        }

        bool Push(byte constantAlpha, bool perPixel)
        {
            SIZE size = new SIZE(); size.cx = width; size.cy = height;
            PT src = new PT();
            BLENDFUNCTION blend = new BLENDFUNCTION();
            blend.SourceConstantAlpha = constantAlpha;
            blend.AlphaFormat = (byte)(perPixel ? AC_SRC_ALPHA : 0);
            if (!UpdateLayeredWindow(Handle, IntPtr.Zero, IntPtr.Zero, ref size, memDC, ref src, 0, ref blend, ULW_ALPHA))
            {
                Error = "그림 올리기 실패 (" + Marshal.GetLastWin32Error() + ")";
                return false;
            }
            return true;
        }

        // 진행도 t(0~1, 이미 부드럽게 바꾼 값)에 맞는 장면을 올림
        public bool Frame(double t)
        {
            if (released) return true;
            if (t < 0) t = 0; if (t > 1) t = 1;
            if (Mode == "lwa" || Mode == "blend")
            {
                if (t > 0 && !begun) { begun = true; if (LiveTo != null) LiveTo.Begin(); }   // 새 화면은 이 모니터 효과가 시작될 때부터 재생
                if (Mode == "lwa" && gpuWanted)
                {
                    if (EnsureGpu()) return GpuFrame(t, false);
                    if (released) return true;
                }
                bool hadTo = bakedTo != null;
                BakeQuotes();
                bool moved = Pull() || (bakedTo != null && !hadTo);
                OverlayLayer ov = CurrentOverlay();
                double now = OverlayLayer.Now;
                bool ovMoved = ov != null && (ov.Animating(now) || now - lastOvDraw > 1000);
                if (t == lastT && !moved && !ovMoved) return true;   // 그대로면 다시 그리지 않음
                lastT = t;
                if (ov != null && tileset != null) tileset.InvalidateAll();   // 꾸미기를 지우고 다시 얹으려면 칸을 다 새로 그려야 함
                RenderAt(t);
                if (ov != null) { DrawOverlay(ov, now); lastOvDraw = now; }
                if (Mode == "blend") return Push(255, false);
                Repaint();
                return true;
            }
            if (Mode == "constant")
            {
                BLENDFUNCTION b = new BLENDFUNCTION();
                b.SourceConstantAlpha = (byte)Math.Round(t * 255);
                return UpdateLayeredAlpha(Handle, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, 0, ref b, ULW_ALPHA);
            }
            if (Mode == "pixel")
            {
                FillPremultiplied((int)Math.Round(t * 255));
                return Push(255, true);
            }
            RenderAt(t);
            return Push(255, false);
        }

        // 새 사진에 픽셀마다 투명도 alpha 를 곱해 넣기
        void FillPremultiplied(int alpha)
        {
            byte[] table = new byte[256];
            for (int c = 0; c < 256; c++) table[c] = (byte)((c * alpha + 127) / 255);
            byte av = (byte)alpha;
            int rowBytes = width * 4;
            IntPtr dst = bits;
            byte[] src = toPixels;
            Parallel.For(0, height, () => new byte[rowBytes], (y, state, row) =>
            {
                int o = y * rowBytes;
                for (int i = 0; i < rowBytes; i += 4)
                {
                    row[i] = table[src[o + i]];
                    row[i + 1] = table[src[o + i + 1]];
                    row[i + 2] = table[src[o + i + 2]];
                    row[i + 3] = av;
                }
                Marshal.Copy(row, 0, new IntPtr(dst.ToInt64() + o), rowBytes);
                return row;
            }, row => { });
        }

        // lwa: 지금 장면을 바로 그림 (WM_PAINT 를 기다리지 않음)
        public void Repaint()
        {
            if (Mode != "lwa" || Handle == IntPtr.Zero || gview != null) return;
            InvalidateRect(Handle, IntPtr.Zero, false);
            UpdateWindow(Handle);
        }

        protected override void WndProc(ref System.Windows.Forms.Message m)
        {
            if (Mode == "lwa")
            {
                if (m.Msg == WM_ERASEBKGND) { m.Result = new IntPtr(1); return; }
                if (m.Msg == WM_PAINT)
                {
                    PAINTSTRUCT ps;
                    IntPtr dc = BeginPaint(Handle, out ps);
                    if (bits != IntPtr.Zero)
                        SetDIBitsToDevice(dc, 0, 0, width, height, 0, 0, 0, height, bits, ref header, 0);
                    EndPaint(Handle, ref ps);
                    m.Result = IntPtr.Zero;
                    return;
                }
            }
            base.WndProc(ref m);
        }

        // 움직이는 화면에서 바뀐 곳 받아 오기 (칸마다 효과면 칸 재료에도 반영)
        bool Pull()
        {
            if (comp == null && tileset == null) return false;
            bool any = false;
            if (LiveFrom != null && fromPixels != null)
            {
                changed.Clear();
                if (LiveFrom.CopyChanged(fromPixels, width, height, changed))
                {
                    any = true;
                    FixBaked(bakedFrom, fromPixels, changed);
                    if (tileset != null) tileset.Refresh(fromPixels, width, false, changed);
                }
            }
            if (LiveTo != null && toPixels != null)
            {
                changed.Clear();
                if (LiveTo.CopyChanged(toPixels, width, height, changed))
                {
                    any = true;
                    FixBaked(bakedTo, toPixels, changed);
                    if (tileset != null) tileset.Refresh(toPixels, width, true, changed);
                }
            }
            return any;
        }

        // 창을 보이기 직전: 지금 움직이는 화면으로 첫 장면을 다시 그림 (준비한 뒤 시간이 지났어도 지금 화면과 같게)
        public void Sync()
        {
            if (released || Mode != "lwa") return;
            if (gpuWanted && EnsureGpu())
            {
                GpuFrame(lastT < 0 ? 0 : lastT, true);
                FreeSoon();   // 그래픽카드로 다 올렸으니 버린 PC 쪽 재료를 곧 돌려줌 (6.7.8)
                return;
            }
            if (bits == IntPtr.Zero) return;
            OverlayLayer ov = CurrentOverlay();
            BakeQuotes();
            if (Pull() || ov != null)
            {
                if (ov != null && tileset != null) tileset.InvalidateAll();
                RenderAt(lastT < 0 ? 0 : lastT);
                if (ov != null) { DrawOverlay(ov, OverlayLayer.Now); lastOvDraw = OverlayLayer.Now; }
            }
        }

        void DrawOverlay(OverlayLayer ov, double now)
        {
            try { ov.Draw(bits, width * 4, now, null, !syncQuotes); } catch (Exception) { }   // 같이 나타나는 글귀는 이미 그림 안에
        }

        void RenderAt(double t)
        {
            if (tileset != null) tileset.Render(t, bits, width * 4);
            else comp.Render(t, bits, width * 4);
        }

        // 효과가 끝난 뒤: 화면에 올린 마지막 장면(bits)만 남기고 이전·다음 사진과 효과 재료를 버림
        // (진짜 바탕화면이 자리 잡을 때까지 창은 남아 있어야 해서, 그동안 쓰는 메모리를 3분의 1 아래로)
        public void Release()
        {
            released = true;
            if (gview != null) gview.ReleaseMaterials();
            LiveFrom = null;
            LiveTo = null;
            comp = null;
            tileset = null;
            fromPixels = null;
            toPixels = null;
            bakedFrom = bakedTo = null;
        }

        public long PixelCount { get { return (long)width * height; } }

        // 버린 재료(사진 두 장·움직이는 화면 첫 장면 등)를 뒤에서 돌려줌 (6.7.8)
        //  막는(blocking) 정리가 아니라 뒤에서 하는 정리라서 그리는 스레드가 멈추지 않음. 다음 모니터 재료가 그 자리를 다시 씀
        static void FreeSoon()
        {
            try
            {
                ThreadPool.QueueUserWorkItem(delegate
                {
                    try { GC.Collect(2, GCCollectionMode.Forced, false); } catch (Exception) { }
                });
            }
            catch (Exception) { }
        }

        public void Dispose()
        {
            if (gview != null) { try { gview.Dispose(); } catch (Exception) { } gview = null; }
            if (Handle != IntPtr.Zero) DestroyHandle();
            if (ownBits && bits != IntPtr.Zero) { Marshal.FreeHGlobal(bits); bits = IntPtr.Zero; ownBits = false; }
            if (memDC != IntPtr.Zero) { SelectObject(memDC, oldObj); DeleteDC(memDC); memDC = IntPtr.Zero; }
            if (dib != IntPtr.Zero) { DeleteObject(dib); dib = IntPtr.Zero; }
            fromPixels = null;
            toPixels = null;
            comp = null;
            tileset = null;
        }
    }
}
