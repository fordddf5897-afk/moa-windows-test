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
    // ------------------------------------------------------------------
    // 움직이는 GIF 재생
    //  Windows 바탕화면은 정지 그림만 되므로, 바탕화면 아이콘 뒤에 창을 계속 띄워 두고 거기서 장면을 바꿔 그림.
    //  진짜 바탕화면은 첫 장면 (프로그램을 꺼도 정지 화면은 남음).
    //  그 모니터가 창에 가려졌거나 게임·잠금 중이면 그리지 않고 쉼.
    // ------------------------------------------------------------------
    public class GifFrames
    {
        public int Width, Height, Count;
        public int OrigWidth, OrigHeight;                     // 원래 GIF 크기 (한도 때문에 줄였으면 Width/Height 가 더 작음)
        // 장면마다: 색이 256개 이하면 색 번호(1바이트) + 그 장면의 색표, 넘으면 BGRA 그대로 (4바이트)
        public List<byte[]> Index = new List<byte[]>();
        public List<int[]> Palette = new List<int[]>();     // ARGB
        public List<int[]> Raw = new List<int[]>();          // BGRA (색 번호로 못 담은 장면만, 아니면 null)
        public List<int> Delays = new List<int>();           // ms
        public bool HasAlpha;
        public long Bytes;
        public const long MaxBytes = 160L * 1024 * 1024;     // 장면 전체 메모리 한도 (여러 GIF 면 나눠 씀)

        // ---------------- 그래픽카드에 올린 장면 (6.7.5) ----------------
        //  그래픽카드로 그리는 화면은 장면을 보여 줄 때 색 번호 판을 그래픽카드에 올리고 CPU 쪽 판은 버림 (색표는 CPU 에 그대로).
        //  CPU 가 장면이 필요하면 Frame() 이 그래픽카드에서 읽어 옴. 장면을 읽는 곳은 모두 Frame() 을 씀
        GifGpuFrames gpu;
        bool gpuFailed;
        long gpuBytes;                                         // CPU 에서 버리고 그래픽카드에만 있는 장면 크기
        byte[] readBuf;                                        // 읽어 온 장면 (재생 화면의 Sync 잠금 안에서만 씀)
        int readK = -1;
        int users;                                             // 이 장면들을 쓰는 칸 수 (0 이 되면 풀기를 멈추고 그래픽카드 쪽도 버림)
        public long CpuBytes { get { return Bytes - Interlocked.Read(ref gpuBytes); } }
        public long GpuBytes { get { GifGpuFrames g = gpu; return g != null ? g.Bytes : 0; } }
        internal GifGpuFrames Gpu { get { return gpu; } }

        public void AddUser() { Interlocked.Increment(ref users); }
        public void RemoveUser()
        {
            if (Interlocked.Decrement(ref users) > 0) return;
            Cancel();          // 뒤에서 이어서 풀던 중이면 멈춤
            ReleaseGpu();
        }

        // 장면 k: 색 번호 판 + 색표, 또는 BGRA 그대로. CPU 에 없으면 그래픽카드에서 읽어 옴 (돌려준 판은 다음 Frame 전까지만 씀)
        public bool Frame(int k, out byte[] ix, out int[] pal, out int[] raw)
        {
            ix = null; pal = null; raw = null;
            if (k < 0 || k >= Count) return false;
            raw = Raw[k];
            if (raw != null) return true;
            pal = Palette[k];
            ix = Index[k];
            if (ix != null) return pal != null;
            GifGpuFrames g = gpu;
            if (g == null || pal == null) return false;
            lock (this)
            {
                if (readK == k && readBuf != null) { ix = readBuf; return true; }
                if (readBuf == null || readBuf.Length < Width * Height) readBuf = new byte[Width * Height];
                readK = -1;
                if (!g.ReadIndex(k, readBuf)) return false;
                readK = k;
                ix = readBuf;
                return true;
            }
        }

        // 장면 k 를 그래픽카드에 올리고 CPU 쪽 판은 버림 (GIF 재생 스레드, 그래픽카드로 그리는 화면만). 올라가 있으면 true
        public bool ToGpu(int k)
        {
            if (k < 0 || k >= Count) return false;
            GifGpuFrames g = gpu;
            if (g != null && g.Has(k)) return true;
            if (gpuFailed || Raw[k] != null || !GifGpu.CanUpload) return false;
            byte[] ix = Index[k];
            int[] pal = Palette[k];
            if (ix == null || pal == null) return false;
            if (g == null)
            {
                string err;
                g = GifGpuFrames.Create(Width, Height, Count, out err);
                if (g == null) { gpuFailed = true; Log.Write("GIF 장면을 그래픽카드에 올리지 못해 PC 메모리에 둬요 (" + err + ")"); return false; }
                gpu = g;
            }
            if (!g.Upload(k, ix, pal)) return false;
            Index[k] = null;   // 그래픽카드에 올라간 뒤에 버림 (읽는 쪽은 null 이면 그래픽카드에서 읽어 감)
            Interlocked.Add(ref gpuBytes, (long)Width * Height);
            return true;
        }

        // 다 풀렸고, 올릴 수 있는 장면(색 번호)은 모두 그래픽카드에 올라갔는지 (못 올리게 됐으면 그것도 끝난 것으로)
        public bool GpuSettled
        {
            get
            {
                if (!Complete) return false;
                if (gpuFailed) return true;
                GifGpuFrames g = gpu;
                for (int k = 0; k < Count; k++) if (Raw[k] == null && (g == null || !g.Has(k))) return false;
                return true;
            }
        }

        // CPU 로 그리게 될 때: 그래픽카드에만 있는 장면을 CPU 로 되찾고 그래픽카드 쪽은 버림. 다 되찾으면 true
        public bool RestoreCpu()
        {
            GifGpuFrames g = gpu;
            if (g == null) return true;
            bool ok = true;
            for (int k = 0; k < Count; k++)
            {
                if (Raw[k] != null || Index[k] != null || !g.Has(k)) continue;
                byte[] b = new byte[Width * Height];
                if (g.ReadIndex(k, b)) { Index[k] = b; Interlocked.Add(ref gpuBytes, -(long)Width * Height); }
                else ok = false;
            }
            if (ok) ReleaseGpu();
            return ok;
        }

        // 읽어 오기용 판을 버림 (전환·장면 저장이 끝난 뒤)
        public void DropReadBuffers()
        {
            lock (this) { readBuf = null; readK = -1; }
            GifGpuFrames g = gpu;
            if (g != null) g.DropStaging();
        }

        public void ReleaseGpu()
        {
            GifGpuFrames g = gpu;
            gpu = null;
            if (g != null) g.Dispose();
            lock (this) { readBuf = null; readK = -1; }
        }

        public static int FrameCount(string path)
        {
            int w, h;
            return FrameCount(path, out w, out h);
        }

        // 6.9.3: 한 번 센 장면 수는 파일 정보 기억(FileFacts)에서 (GDI+ 는 장면 수를 세려고 GIF 를 통째로 읽음. 11~20MB 라 로그인 때 특히 느렸음)
        static int FrameCount(string path, out int w, out int h)
        {
            FileFacts.Stamp stamp = FileFacts.StampOf(path);
            int n;
            if (FileFacts.TryGetFrames(stamp, out w, out h, out n)) return n;
            try
            {
                using (FileStream fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
                using (Image img = Image.FromStream(fs))
                {
                    n = img.GetFrameCount(new FrameDimension(img.FrameDimensionsList[0]));
                    w = img.Width; h = img.Height;
                }
            }
            catch (Exception) { return 0; }
            FileFacts.PutFrames(stamp, w, h, n);
            return n;
        }

        // 다 풀지 않고 담을 크기만 (6.7.1: 가려진 모니터는 보일 때 풂). Load 가 색 번호로 담을 때와 같은 크기
        public static bool Plan(string path, long budget, out int origW, out int origH, out int w, out int h)
        {
            origW = origH = w = h = 0;
            int count = FrameCount(path, out origW, out origH);
            if (count < 2) { origW = origH = 0; return false; }
            double scale = 1;
            long need = (long)origW * origH * count;
            if (need > budget) scale = Math.Sqrt((double)budget / need);
            w = Math.Max(1, (int)(origW * scale));
            h = Math.Max(1, (int)(origH * scale));
            return true;
        }

        // budget: 이 GIF 가 쓸 수 있는 메모리. 색 번호로 담기면 4분의 1만 씀
        public static GifFrames Load(string path, long budget)
        {
            byte[] data = File.ReadAllBytes(path);   // 파일을 붙잡지 않게 메모리로
            using (MemoryStream ms = new MemoryStream(data))
            using (Image img = Image.FromStream(ms))
            {
                FrameDimension fd = new FrameDimension(img.FrameDimensionsList[0]);
                int count = img.GetFrameCount(fd);
                if (count < 2) return null;
                int[] delays = new int[count];
                try
                {
                    PropertyItem pi = img.GetPropertyItem(0x5100);   // 장면별 시간 (1/100초)
                    for (int i = 0; i < count && i * 4 + 3 < pi.Value.Length; i++)
                        delays[i] = BitConverter.ToInt32(pi.Value, i * 4) * 10;
                }
                catch (Exception) { }
                // 먼저 색 번호(1바이트)로 담긴다고 보고 크기를 정하고, 넘치면 4바이트 기준으로 다시
                GifFrames g = TryLoad(img, fd, count, delays, budget, 1);
                if (g == null) g = TryLoad(img, fd, count, delays, budget, 4);
                return g;
            }
        }

        static GifFrames TryLoad(Image img, FrameDimension fd, int count, int[] delays, long budget, int bytesPerPixel)
        {
            GifFrames g = new GifFrames();
            double scale = 1;
            long need = (long)img.Width * img.Height * bytesPerPixel * count;
            if (need > budget) scale = Math.Sqrt((double)budget / need);
            g.OrigWidth = img.Width; g.OrigHeight = img.Height;
            g.Width = Math.Max(1, (int)(img.Width * scale));
            g.Height = Math.Max(1, (int)(img.Height * scale));
            g.Count = count;
            int n = g.Width * g.Height;
            // 색 번호로 담을 때는 원래 크기로 풀어서 가까운 점만 골라 줄임 (새 색이 생기지 않게)
            bool manual = bytesPerPixel == 1 && scale < 1;
            using (FrameDecoder dec = new FrameDecoder(img, fd, g.Width, g.Height, manual, scale < 1 && !manual))
                for (int i = 0; i < count; i++)
                {
                    byte[] idx; int[] pal, raw; bool alpha;
                    dec.Decode(i, out idx, out pal, out raw, out alpha);
                    if (alpha) g.HasAlpha = true;
                    if (raw == null)
                    {
                        g.Index.Add(idx); g.Palette.Add(pal); g.Raw.Add(null);
                        g.Bytes += n + pal.Length * 4;
                    }
                    else
                    {
                        g.Index.Add(null); g.Palette.Add(null); g.Raw.Add(raw);
                        g.Bytes += n * 4;
                    }
                    // 색 번호로 가정했는데 그대로 보관한 장면이 많아 한도를 크게 넘으면 처음부터 다시
                    if (bytesPerPixel == 1 && g.Bytes > budget * 1.3) return null;
                    g.Delays.Add(delays[i] < 20 ? 100 : delays[i]);   // 브라우저처럼: 0이나 아주 짧으면 0.1초
                }
            g.ready = count;
            return g;
        }

        // ---------------- 깰 때 빨리 (6.7.3) ----------------
        // 첫 장면만 풀리면 바로 돌려주고, 나머지는 뒤에서 이어서 풂 (재생은 풀린 장면까지만 넘김).
        //  크기는 지난번과 같게 (w, h). 0 이면 원래 크기
        volatile int ready;
        volatile bool cancel;
        public int Ready { get { int r = ready; return r == 0 ? Count : r; } }   // 풀린 장면 수 (다 풀리면 Count)
        public bool Complete { get { return ready >= Count; } }
        public void Cancel() { cancel = true; }                // 뒤에서 풀던 것을 멈춤 (다시 쉬거나 버릴 때)

        public static GifFrames LoadProgressive(string path, int w, int h, int waitMs)
        {
            byte[] data = File.ReadAllBytes(path);
            GifFrames g = new GifFrames();
            ManualResetEvent first = new ManualResetEvent(false);
            Thread th = new Thread(delegate ()
            {
                try
                {
                    using (MemoryStream ms = new MemoryStream(data))
                    using (Image img = Image.FromStream(ms))
                    {
                        FrameDimension fd = new FrameDimension(img.FrameDimensionsList[0]);
                        int count = img.GetFrameCount(fd);
                        if (count < 2) return;
                        int[] delays = new int[count];
                        try
                        {
                            PropertyItem pi = img.GetPropertyItem(0x5100);
                            for (int i = 0; i < count && i * 4 + 3 < pi.Value.Length; i++)
                                delays[i] = BitConverter.ToInt32(pi.Value, i * 4) * 10;
                        }
                        catch (Exception) { }
                        g.OrigWidth = img.Width; g.OrigHeight = img.Height;
                        g.Width = w > 0 ? w : img.Width;
                        g.Height = h > 0 ? h : img.Height;
                        g.Count = count;
                        for (int i = 0; i < count; i++)
                        {
                            g.Index.Add(null); g.Palette.Add(null); g.Raw.Add(null);
                            g.Delays.Add(delays[i] < 20 ? 100 : delays[i]);
                        }
                        int n = g.Width * g.Height;
                        bool scaled = g.Width != img.Width || g.Height != img.Height;
                        using (FrameDecoder dec = new FrameDecoder(img, fd, g.Width, g.Height, scaled, false))
                            for (int i = 0; i < count && !g.cancel; i++)
                            {
                                byte[] idx; int[] pal, raw; bool alpha;
                                dec.Decode(i, out idx, out pal, out raw, out alpha);
                                if (alpha) g.HasAlpha = true;
                                if (raw == null) { g.Index[i] = idx; g.Palette[i] = pal; g.Bytes += n + pal.Length * 4; }
                                else { g.Raw[i] = raw; g.Bytes += n * 4; }
                                Thread.MemoryBarrier();
                                g.ready = i + 1;   // 재생 스레드는 이 수 앞 장면만 씀
                                if (i == 0) first.Set();
                            }
                    }
                }
                catch (Exception ex)
                {
                    // 6.9.3: 중간 장면이 깨진 GIF: 풀린 데까지만 되풀이 (전에는 다음 장면을 끝없이 기다렸음)
                    int got = g.ready;
                    if (got > 0 && got < g.Count) { g.Count = got; Log.Write("GIF 중간이 깨져서 앞 " + got + "장면만 재생해요: " + Path.GetFileName(path) + " (" + ex.Message + ")"); }
                }
                finally { first.Set(); }
            });
            th.IsBackground = true;
            th.Priority = ThreadPriority.BelowNormal;
            th.Name = "GIF 이어서 풀기";
            th.Start();
            first.WaitOne(waitMs);
            if (g.ready < 1) { g.Cancel(); return null; }
            return g;
        }

        // 장면 하나 풀기: GDI+ 로 그 장면을 (줄여) 그린 뒤 색 번호(256 색까지) 또는 BGRA 그대로
        sealed class FrameDecoder : IDisposable
        {
            readonly Image img;
            readonly FrameDimension fd;
            readonly int w, h, bw, bh;
            readonly bool manual, smooth;
            readonly int[] full, mapX, mapY, px;
            readonly int[] keys = new int[1024];
            readonly byte[] vals = new byte[1024];
            readonly bool[] used = new bool[1024];
            readonly Bitmap b;

            // manual: 원래 크기로 풀어 가까운 점만 골라 줄임 (색이 안 섞임). smooth: GDI+ 로 부드럽게 줄임
            public FrameDecoder(Image img, FrameDimension fd, int w, int h, bool manual, bool smooth)
            {
                this.img = img; this.fd = fd; this.w = w; this.h = h; this.manual = manual; this.smooth = smooth;
                bw = manual ? img.Width : w; bh = manual ? img.Height : h;
                full = manual ? new int[bw * bh] : null;
                if (manual)
                {
                    mapX = new int[w]; mapY = new int[h];
                    for (int x = 0; x < w; x++) mapX[x] = Math.Min(bw - 1, (int)((x + 0.5) * bw / w));
                    for (int y = 0; y < h; y++) mapY[y] = Math.Min(bh - 1, (int)((y + 0.5) * bh / h)) * bw;
                }
                b = new Bitmap(bw, bh, PixelFormat.Format32bppArgb);
                px = new int[w * h];
            }

            public void Decode(int i, out byte[] idxOut, out int[] palOut, out int[] rawOut, out bool alpha)
            {
                int n = w * h;
                int[] into = manual ? full : px;
                img.SelectActiveFrame(fd, i);
                using (Graphics gr = Graphics.FromImage(b))
                {
                    gr.CompositingMode = System.Drawing.Drawing2D.CompositingMode.SourceCopy;
                    gr.InterpolationMode = smooth ? System.Drawing.Drawing2D.InterpolationMode.HighQualityBilinear
                                                  : System.Drawing.Drawing2D.InterpolationMode.NearestNeighbor;
                    gr.PixelOffsetMode = System.Drawing.Drawing2D.PixelOffsetMode.Half;
                    gr.DrawImage(img, new Rectangle(0, 0, bw, bh), 0, 0, img.Width, img.Height, GraphicsUnit.Pixel);
                }
                BitmapData d = b.LockBits(new Rectangle(0, 0, bw, bh), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
                try
                {
                    for (int y = 0; y < bh; y++)
                        Marshal.Copy(new IntPtr(d.Scan0.ToInt64() + (long)y * d.Stride), into, y * bw, bw);
                }
                finally { b.UnlockBits(d); }
                if (manual)
                    for (int y = 0, o = 0; y < h; y++)
                    {
                        int row = mapY[y];
                        for (int x = 0; x < w; x++, o++) px[o] = full[row + mapX[x]];
                    }

                // 색표 만들기 (빠른 해시). 256 색 넘으면 그 장면은 그대로 보관
                Array.Clear(used, 0, used.Length);
                List<int> pal = new List<int>(256);
                byte[] idx = new byte[n];
                bool fits = true;
                alpha = false;
                for (int k = 0; k < n && fits; k++)
                {
                    int c = px[k];
                    if (((uint)c >> 24) != 255) alpha = true;
                    int hh = (int)(((uint)c * 2654435761u) >> 22);
                    while (true)
                    {
                        if (!used[hh])
                        {
                            if (pal.Count == 256) { fits = false; break; }
                            used[hh] = true; keys[hh] = c; vals[hh] = (byte)pal.Count; pal.Add(c);
                            idx[k] = vals[hh];
                            break;
                        }
                        if (keys[hh] == c) { idx[k] = vals[hh]; break; }
                        hh = (hh + 1) & 1023;
                    }
                }
                if (!fits)
                    for (int k = 0; k < n && !alpha; k++) if (((uint)px[k] >> 24) != 255) alpha = true;
                if (fits) { idxOut = idx; palOut = pal.ToArray(); rawOut = null; }
                else { idxOut = null; palOut = null; rawOut = (int[])px.Clone(); }
            }

            public void Dispose() { b.Dispose(); }
        }

        // 원래 크기 기준 영역 → 보관한(줄였을 수 있는) 장면 기준
        public RectangleF ToFrame(Rectangle r)
        {
            return ToFrame(r, Width, Height, OrigWidth, OrigHeight);
        }

        public static RectangleF ToFrame(Rectangle r, int w, int h, int origW, int origH)
        {
            double sx = (double)w / origW, sy = (double)h / origH;
            return new RectangleF((float)(r.X * sx), (float)(r.Y * sy), (float)(r.Width * sx), (float)(r.Height * sy));
        }

        // 장면 k 의 (x,y) 색 (BGRA 를 int 로: B | G<<8 | R<<16 | A<<24)
        public int Pixel(int k, int offset)
        {
            byte[] ix; int[] pal, raw;
            if (!Frame(k, out ix, out pal, out raw)) return 0;
            if (ix != null) return pal[ix[offset]];
            return raw[offset];
        }

        public Bitmap FirstFrame()
        {
            Bitmap b = new Bitmap(Width, Height, PixelFormat.Format32bppArgb);
            BitmapData d = b.LockBits(new Rectangle(0, 0, Width, Height), ImageLockMode.WriteOnly, PixelFormat.Format32bppArgb);
            try
            {
                int[] row = new int[Width];
                for (int y = 0; y < Height; y++)
                {
                    for (int x = 0; x < Width; x++) row[x] = Pixel(0, y * Width + x);
                    Marshal.Copy(row, 0, new IntPtr(d.Scan0.ToInt64() + (long)y * d.Stride), Width);
                }
            }
            finally { b.UnlockBits(d); }
            return b;
        }
    }

    // 움직이는 칸 하나: GIF(장면을 다 풀어 둠) 또는 영상(그때그때 풂)
    //  한 장일 때는 화면 하나에 한 칸, 여러 장일 때는 움직이는 칸마다
    class GifTile
    {
        public GifFrames Fr;            // GIF 면
        public IVideoFeed Vid;          // 영상이면
        public AudioFeed Snd;           // 영상 소리 (켰을 때만)
        public VideoClip Clip;
        public int SrcW, SrcH;
        public bool Alpha;
        public Rectangle Dest;          // 화면에서 그리는 곳 (화면 밖은 잘림)
        public int[] Xi0, Xi1, Xf, Yi0, Yi1, Yf;   // 확대 지도
        public byte[] Bg;               // Dest 영역의 바탕 (투명한 GIF 뒤)
        public int Index;
        public int Ver;                 // 그릴 때마다 늘어남 (전환 효과가 바뀐 칸만 가져가게)
        public int CpuVer;              // 화면 그림(bits)에 그려 둔 장면의 Ver (그래픽카드로 그릴 때는 필요할 때만 그림)
        public Rectangle Full;          // 사진 전체가 놓이는 곳 (화면 밖까지)
        public RectangleF SrcRect;      // 그중 보이는 원래 그림 부분
        public double Due;              // 다음 장면으로 넘길 시각 (ms)
        public double PlayMs;           // 영상: 재생한 시간 (가려져서 쉰 시간은 빼고)
        // 6.7.1: 가려진 동안 재료를 내려놓았다가 다시 풀 때 쓰는 것
        public string File;             // GIF·영상 파일
        public Rectangle SrcOrig;       // GIF: 원래 크기 기준 보이는 부분
        public double ResumeMs;         // 영상: 이어 볼 구간 안 시각
        public bool HasMedia { get { return Fr != null || Vid != null; } }
        public bool AlphaChecked = true;   // 깰 때 이어서 푼 GIF 는 다 풀린 뒤 투명 여부를 다시 봄
        public bool IsVideo { get { return Clip != null; } }

        public GifTile(GifFrames fr, Rectangle full, RectangleF src, Rectangle screen)
            : this(fr.Width, fr.Height, full, src, screen)
        {
            Fr = fr;
            fr.AddUser();
            Alpha = fr.HasAlpha;
        }

        // 다시 푼 장면을 붙임 (깰 때)
        public void SetFrames(GifFrames fr)
        {
            if (Fr == fr) return;
            if (Fr != null) Fr.RemoveUser();
            Fr = fr;
            if (fr != null) fr.AddUser();
        }

        public GifTile(IVideoFeed vid, Rectangle full, RectangleF src, Rectangle screen)
            : this(vid.Width, vid.Height, full, src, screen)
        {
            Vid = vid;
        }

        GifTile(int srcW, int srcH, Rectangle full, RectangleF src, Rectangle screen)
        {
            Full = full;
            Dest = Rectangle.Intersect(full, screen);
            Map(srcW, srcH, src);
        }

        // 아직 풀지 않은 칸 (가려진 모니터: 화면에는 바탕 그림이 보이고, 보이게 되면 풂)
        public static GifTile Empty(int srcW, int srcH, Rectangle full, RectangleF src, Rectangle screen)
        {
            return new GifTile(srcW, srcH, full, src, screen);
        }

        // 다시 풀었더니 크기가 다르면 확대 지도만 다시
        public void Retarget(int srcW, int srcH, RectangleF src)
        {
            if (srcW == SrcW && srcH == SrcH && src == SrcRect) return;
            Map(srcW, srcH, src);
        }

        // 재료 내려놓기: 영상은 보이던 자리를 기억하고 풀기를 멈춤, GIF 는 장면을 버림 (소리 칸은 부르지 않음)
        public void Unload()
        {
            if (Vid != null)
            {
                IVideoPosition vp = Vid as IVideoPosition;
                ResumeMs = vp != null ? vp.PositionMs : 0;
                try { Vid.Dispose(); } catch (Exception) { }
                Vid = null;
            }
            if (Fr != null) Fr.RemoveUser();   // 마지막 칸이면 뒤에서 이어서 풀던 것을 멈추고 그래픽카드 쪽도 버림
            Fr = null;
        }

        void Map(int srcW, int srcH, RectangleF src)
        {
            SrcW = srcW; SrcH = srcH;
            SrcRect = src;
            Rectangle full = Full;
            int dw = Dest.Width, dh = Dest.Height;
            Xi0 = new int[dw]; Xi1 = new int[dw]; Xf = new int[dw];
            for (int x = 0; x < dw; x++)
            {
                double sx = src.X + (x + Dest.X - full.X + 0.5) * src.Width / (double)full.Width - 0.5;
                if (sx < 0) sx = 0; if (sx > srcW - 1) sx = srcW - 1;
                int i = (int)sx;
                Xi0[x] = i; Xi1[x] = Math.Min(srcW - 1, i + 1); Xf[x] = (int)((sx - i) * 256);
            }
            Yi0 = new int[dh]; Yi1 = new int[dh]; Yf = new int[dh];
            for (int y = 0; y < dh; y++)
            {
                double sy = src.Y + (y + Dest.Y - full.Y + 0.5) * src.Height / (double)full.Height - 0.5;
                if (sy < 0) sy = 0; if (sy > srcH - 1) sy = srcH - 1;
                int i = (int)sy;
                Yi0[y] = i * srcW; Yi1[y] = Math.Min(srcH - 1, i + 1) * srcW; Yf[y] = (int)((sy - i) * 256);
            }
        }

        public void DisposeMedia()
        {
            if (Snd != null) { try { Snd.Dispose(); } catch (Exception) { } Snd = null; }
            if (Vid != null) { try { Vid.Dispose(); } catch (Exception) { } Vid = null; }
            if (Fr != null) Fr.RemoveUser();
            Fr = null;
        }
    }
}
