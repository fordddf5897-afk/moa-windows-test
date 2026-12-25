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
    // 화면 사본(bits) (6.7.2): CPU 창은 늘 들고, 그래픽카드로 그릴 때는 장면 저장·전환 효과에 필요할 때만 만들고 버림
    partial class GifPlayer
    {
        // 6.7.2: bits 없이 화면을 다시 만들 재료 — 칸에 안 덮이는 바탕 조각, 안 푼 칸이 있을 때의 화면 사진
        class BasePatch { public Rectangle R; public byte[] Px; }

        // 칸에 안 덮이는 바탕만 떼어 둠 (모든 칸 그리기는 칸 자리를 빈틈없이 채움)
        void MakePatches(byte[] basePixels)
        {
            Rectangle screen = new Rectangle(0, 0, W, H);
            using (Region rg = new Region(screen))
            {
                foreach (GifTile t in tiles) if (t.Dest.Width > 0 && t.Dest.Height > 0) rg.Exclude(t.Dest);
                using (System.Drawing.Drawing2D.Matrix mx = new System.Drawing.Drawing2D.Matrix())
                    foreach (RectangleF rf in rg.GetRegionScans(mx))
                    {
                        Rectangle r = Rectangle.Intersect(Rectangle.Round(rf), screen);
                        if (r.Width <= 0 || r.Height <= 0) continue;
                        BasePatch bp = new BasePatch();
                        bp.R = r;
                        bp.Px = new byte[r.Width * r.Height * 4];
                        for (int y = 0; y < r.Height; y++)
                            Buffer.BlockCopy(basePixels, ((r.Y + y) * W + r.X) * 4, bp.Px, y * r.Width * 4, r.Width * 4);
                        patches.Add(bp);
                    }
            }
        }

        // 바탕만 다시 만듦 (칸 자리는 비움, 안 푼 칸이 있으면 화면 사진으로 채움)
        void ComposeBase(IntPtr dst)
        {
            bool needShot = false;
            foreach (GifTile t in tiles) if (!t.HasMedia) needShot = true;
            if (Frozen && tiles.Count == 0) needShot = true;
            bool shotOk = needShot && LoadShot(dst);
            if (!shotOk)
            {
                byte[] zero = new byte[W * 4];
                for (int y = 0; y < H; y++) Marshal.Copy(zero, 0, new IntPtr(dst.ToInt64() + (long)y * W * 4), W * 4);
            }
            long d0 = dst.ToInt64();
            foreach (BasePatch bp in patches)
                for (int y = 0; y < bp.R.Height; y++)
                    Marshal.Copy(bp.Px, y * bp.R.Width * 4, new IntPtr(d0 + ((long)(bp.R.Y + y) * W + bp.R.X) * 4), bp.R.Width * 4);
        }

        bool LoadShot(IntPtr dst)
        {
            if (string.IsNullOrEmpty(shot) || !File.Exists(shot)) return false;
            try
            {
                using (Bitmap src = new Bitmap(shot))
                using (Bitmap b = new Bitmap(W, H, W * 4, PixelFormat.Format32bppRgb, dst))
                using (Graphics g = Graphics.FromImage(b))
                {
                    g.CompositingMode = System.Drawing.Drawing2D.CompositingMode.SourceCopy;
                    g.DrawImage(src, new Rectangle(0, 0, W, H));
                }
                return true;
            }
            catch (Exception) { return false; }
        }

        // 화면 사본이 없으면 만듦 (바탕 + 칸 장면은 EnsureCpu 가 그림)
        void EnsureBits()
        {
            bitsUsedAt = clock.Elapsed.TotalMilliseconds;
            if (bits != IntPtr.Zero) return;
            bits = Marshal.AllocHGlobal(new IntPtr((long)W * H * 4));
            ComposeBase(bits);
            foreach (GifTile t in tiles) t.CpuVer = int.MinValue;   // 칸은 다시 그림
        }

        // 그래픽카드로 그리는 중이면 화면 사본을 버림 (멈춘 화면은 마지막 장면을 들고 있어야 해서 그대로)
        void ReleaseBits()
        {
            if (gpu == null || Frozen || bits == IntPtr.Zero) return;
            Marshal.FreeHGlobal(bits);
            bits = IntPtr.Zero;
            foreach (GifTile t in tiles)
            {
                t.CpuVer = int.MinValue;
                if (t.Fr != null) t.Fr.DropReadBuffers();   // 그래픽카드에서 장면을 읽어 오던 판도 (6.7.5)
            }
        }

        // bits 에 아직 안 그린 칸 장면을 그림 (그래픽카드로 그릴 때: 전환 효과·장면 저장에 필요할 때만)
        void EnsureCpu()
        {
            EnsureBits();
            foreach (GifTile t in tiles)
                if (t.CpuVer != t.Ver) { Draw(t); t.CpuVer = t.Ver; }
        }

        void Draw(GifTile t)
        {
            int k = t.Index, dw = t.Dest.Width, rb = dw * 4;
            bool alpha = t.Alpha;
            byte[] ix = null;
            int[] pal = null, raw = null;
            if (t.Fr != null) { if (!t.Fr.Frame(k, out ix, out pal, out raw)) return; }   // 그래픽카드에만 있으면 읽어 옴
            else if (t.Vid != null) raw = t.Vid.Current;
            if (ix == null && raw == null) return;
            if (raw != null && raw.Length < t.SrcW * t.SrcH) return;   // 영상 크기가 중간에 바뀐 경우
            IntPtr b = bits;
            int W4 = W;
            Parallel.For(0, t.Dest.Height, () => new byte[rb], (y, s, row) =>
            {
                int r0 = t.Yi0[y], r1 = t.Yi1[y], gy = t.Yf[y], hy = 256 - gy, bo = y * rb;
                for (int x = 0; x < dw; x++)
                {
                    int gx = t.Xf[x], hx = 256 - gx;
                    int o00 = r0 + t.Xi0[x], o01 = r0 + t.Xi1[x], o10 = r1 + t.Xi0[x], o11 = r1 + t.Xi1[x];
                    int c00, c01, c10, c11;
                    if (ix != null) { c00 = pal[ix[o00]]; c01 = pal[ix[o01]]; c10 = pal[ix[o10]]; c11 = pal[ix[o11]]; }
                    else { c00 = raw[o00]; c01 = raw[o01]; c10 = raw[o10]; c11 = raw[o11]; }
                    int j = x * 4;
                    int a = 255;
                    if (alpha)
                    {
                        int ta = ((c00 >> 24) & 255) * hx + ((c01 >> 24) & 255) * gx, ba = ((c10 >> 24) & 255) * hx + ((c11 >> 24) & 255) * gx;
                        a = (ta * hy + ba * gy) >> 16;
                    }
                    for (int c = 0, sh = 0; c < 3; c++, sh += 8)
                    {
                        int t0 = ((c00 >> sh) & 255) * hx + ((c01 >> sh) & 255) * gx;
                        int t1 = ((c10 >> sh) & 255) * hx + ((c11 >> sh) & 255) * gx;
                        int v = (t0 * hy + t1 * gy) >> 16;
                        if (a < 255) { int bg = t.Bg[bo + j + c]; v = bg + (((v - bg) * a) / 255); }
                        row[j + c] = (byte)v;
                    }
                    row[j + 3] = 255;
                }
                Marshal.Copy(row, 0, new IntPtr(b.ToInt64() + ((long)(t.Dest.Y + y) * W4 + t.Dest.X) * 4), rb);
                return row;
            }, row => { });
        }

        // 지금 보이는 장면을 모니터 크기 jpg 로 (다음 전환 효과의 "이전 그림")
        public void SaveSnapshot(string path)
        {
            lock (Sync)
            {
                // 쉬는 중(칸이 다 안 풀림)이면 찍어 둔 사진 그대로
                bool anyMedia = false;
                foreach (GifTile t in tiles) if (t.HasMedia) anyMedia = true;
                if (bits == IntPtr.Zero && !anyMedia && !string.IsNullOrEmpty(shot) && File.Exists(shot))
                {
                    File.Copy(shot, path, true);
                    return;
                }
                EnsureCpu();
                using (Bitmap b = new Bitmap(W, H, W * 4, PixelFormat.Format32bppRgb, bits))
                    Renderer.SaveJpeg(b, path, 92);
                ReleaseBits();
            }
        }

        // 그래픽카드 전환 효과용: 바뀐 칸의 원래 크기 장면 (처음에는 바탕도). CPU 로 늘리지 않음
        public bool PullTiles(LiveTileSet set)
        {
            lock (Sync)
            {
                if (disposed) return false;
                int n = tiles.Count;
                set.Changed.Clear();
                if (set.Seen == null || set.Seen.Length != n) { set.Seen = new int[n]; set.All = true; }
                if (set.Cache == null || set.Cache.Length != n) set.Cache = new LiveTileFrame[n];
                bool all = set.All;
                if (all)
                {
                    set.All = false;
                    byte[] b = new byte[W * H * 4];
                    GCHandle hb = GCHandle.Alloc(b, GCHandleType.Pinned);
                    try { ComposeBase(hb.AddrOfPinnedObject()); }   // 바탕만 (칸은 그래픽카드가 원래 크기 장면을 늘려 그림)
                    finally { hb.Free(); }
                    set.HasAlpha = false;
                    foreach (GifTile t in tiles)
                        if (t.Alpha && t.Bg != null && t.HasMedia && t.Dest.Width > 0 && t.Dest.Height > 0)
                        {
                            set.HasAlpha = true;
                            for (int y = 0; y < t.Dest.Height; y++)
                                Buffer.BlockCopy(t.Bg, y * t.Dest.Width * 4, b, ((t.Dest.Y + y) * W + t.Dest.X) * 4, t.Dest.Width * 4);
                        }
                    set.Base = b;
                }
                for (int i = 0; i < n; i++)
                {
                    GifTile t = tiles[i];
                    if (!all && t.Ver == set.Seen[i]) continue;
                    set.Seen[i] = t.Ver;
                    LiveTileFrame f = set.Cache[i];
                    if (f == null) { f = new LiveTileFrame(); set.Cache[i] = f; }
                    f.Index = i; f.Dest = t.Dest; f.Full = t.Full; f.Src = t.SrcRect; f.SrcW = t.SrcW; f.SrcH = t.SrcH; f.Alpha = t.Alpha;
                    if (!TileFrame(t, ref f.Pixels)) continue;
                    set.Changed.Add(f);
                }
                return all || set.Changed.Count > 0;
            }
        }

        // 칸의 지금 장면 (원래 크기, 투명 칸은 미리 곱한 알파)
        static bool TileFrame(GifTile t, ref int[] buf)
        {
            int n = t.SrcW * t.SrcH;
            if (n <= 0) return false;
            if (buf == null || buf.Length != n) buf = new int[n];
            if (t.Vid != null)
            {
                int[] raw = t.Vid.Current;
                if (raw == null || raw.Length < n) return false;
                Array.Copy(raw, buf, n);
                return true;
            }
            if (t.Fr == null) return false;
            int k = t.Index;
            if (k < 0 || k >= t.Fr.Count) return false;
            byte[] ix;
            int[] pal, rw;
            if (!t.Fr.Frame(k, out ix, out pal, out rw)) return false;   // 그래픽카드에만 있으면 읽어 옴
            if (ix != null && pal != null)
            {
                if (ix.Length < n) return false;
                if (t.Alpha) for (int i = 0; i < n; i++) { int c = pal[ix[i]]; buf[i] = ((c >> 24) & 255) == 0 ? 0 : (c | unchecked((int)0xFF000000)); }
                else for (int i = 0; i < n; i++) buf[i] = pal[ix[i]] | unchecked((int)0xFF000000);
                return true;
            }
            if (rw == null || rw.Length < n) return false;
            if (t.Alpha) for (int i = 0; i < n; i++) { int c = rw[i]; buf[i] = ((c >> 24) & 255) == 0 ? 0 : (c | unchecked((int)0xFF000000)); }
            else for (int i = 0; i < n; i++) buf[i] = rw[i] | unchecked((int)0xFF000000);
            return true;
        }

        // 전환 효과용: 지난번 뒤로 다시 그린 칸만 dst(모니터 크기 BGRA)에 복사. seen = 칸마다 마지막으로 가져간 Ver
        public bool CopyChanged(byte[] dst, int w, int h, ref int[] seen, ref bool all, List<Rectangle> changed)
        {
            if (w != W || h != H || dst == null || dst.Length < W * H * 4) return false;
            lock (Sync)
            {
                if (disposed) return false;
                EnsureCpu();   // 그래픽카드로 그리는 중이면 지금 장면을 여기서 bits 에
                int n = tiles.Count;
                if (seen == null || seen.Length != n) { seen = new int[n]; all = true; }
                if (all)
                {
                    all = false;
                    Marshal.Copy(bits, dst, 0, W * H * 4);
                    for (int i = 0; i < n; i++) seen[i] = tiles[i].Ver;
                    changed.Add(new Rectangle(0, 0, W, H));
                    return true;
                }
                bool any = false;
                long b0 = bits.ToInt64();
                for (int i = 0; i < n; i++)
                {
                    GifTile t = tiles[i];
                    if (t.Ver == seen[i]) continue;
                    seen[i] = t.Ver;
                    Rectangle r = t.Dest;
                    for (int y = 0; y < r.Height; y++)
                    {
                        long o = ((long)(r.Y + y) * W + r.X) * 4;
                        Marshal.Copy(new IntPtr(b0 + o), dst, (int)o, r.Width * 4);
                    }
                    changed.Add(r);
                    any = true;
                }
                return any;
            }
        }
    }
}
