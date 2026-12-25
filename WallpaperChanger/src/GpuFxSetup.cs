using System;
using System.Collections.Generic;

namespace WallpaperChanger
{
    // ------------------------------------------------------------------
    // 그래픽카드 전환 효과 (6.7.0): 효과마다 한 장면에 필요한 값 (CPU 효과 코드와 같은 계산)
    //  픽셀 계산은 FxShaders.Body (그래픽카드), 여기는 장면마다 한 번 하는 숫자 계산 + 입자 자리
    // ------------------------------------------------------------------
    public partial class Compositor
    {
        internal class GpuFrame
        {
            public string Ps = "FxFade";
            public readonly float[] A = new float[4], B = new float[4], C = new float[4], D = new float[4];
            public float[] Dyn;          // float4 씩 DynCount 개 (줄마다·자리마다 바뀌는 작은 표)
            public int DynCount;
            public readonly List<float> Inst = new List<float>();   // 입자 하나 = 16 float (box, q0, q1, q2)
            public readonly List<int> Kinds = new List<int>();      // 입자 종류 (FxShaders.Particles 번호)
            public void Set(float[] v, double x, double y = 0, double z = 0, double w = 0) { v[0] = (float)x; v[1] = (float)y; v[2] = (float)z; v[3] = (float)w; }
            // 다음 장면에 다시 씀 (새로 만든 것과 같은 상태로. 입자 목록은 자리를 그대로 둬서 장면마다 새로 잡지 않음)
            public void Reset()
            {
                Ps = "FxFade";
                Array.Clear(A, 0, 4); Array.Clear(B, 0, 4); Array.Clear(C, 0, 4); Array.Clear(D, 0, 4);
                Dyn = null; DynCount = 0;
                Inst.Clear(); Kinds.Clear();
            }
        }

        GpuFrame gpuFrame;   // 장면마다 같은 것을 다시 씀 (6.7.5: 가루로 흩어지기는 장면마다 4MB 씩 새로 잡았음)

        // 그래픽카드에 한 번 올리는 지도. Format: 0 = R8, 1 = R16, 2 = R32F, 3 = BGRA8
        internal class GpuMap { public int W, H, Format; public byte[] Data; }

        public static bool GpuSupports(string fx)
        {
            return Array.IndexOf(TransitionFx.Playable, fx) >= 0;
        }

        // 그리고 나면 CPU 쪽 사진은 버림 (메모리)
        internal void DropPixels() { f = null; n = null; }

        // ---------------- 지도 ----------------
        internal GpuMap GpuMapA()
        {
            switch (Effect)
            {
                case "Heart": case "Star": case "Coin":
                    if (shape == null) return null;
                    {
                        byte[] d = new byte[shape.Length * 2];
                        Buffer.BlockCopy(shape, 0, d, 0, d.Length);
                        return new GpuMap { W = W, H = H, Format = 1, Data = d };
                    }
                case "Luma":
                    if (luma == null) return null;
                    return new GpuMap { W = W, H = H, Format = 0, Data = luma };
                case "Spiral":
                    {
                        float[] o = new float[spiralOrder.Length];
                        for (int i = 0; i < o.Length; i++) o[i] = spiralOrder[i];
                        return FloatMap(o, spCols, spRows);
                    }
                case "Ink": case "Burn":
                    return FloatMap(noiseMap, W, H);
                case "Wave":
                    return new GpuMap { W = FoamN, H = FoamN, Format = 0, Data = foam };
                case "Dust":
                    return FloatMap(dStart, dCols, dRows);
                case "Shatter":
                    {
                        byte[] d = new byte[shW * shH * 4];
                        for (int i = 0; i < shW * shH; i++) { d[i * 4 + 1] = (byte)(shEdge[i] ? 255 : 0); d[i * 4 + 2] = shardOf[i]; d[i * 4 + 3] = 255; }
                        return new GpuMap { W = shW, H = shH, Format = 3, Data = d };
                    }
            }
            return null;
        }

        static GpuMap FloatMap(float[] v, int w, int h)
        {
            byte[] d = new byte[v.Length * 4];
            Buffer.BlockCopy(v, 0, d, 0, d.Length);
            return new GpuMap { W = w, H = h, Format = 2, Data = d };
        }

        int[] spriteX, spriteY;   // 꽃잎 그림 모음 안의 자리

        internal GpuMap GpuMapB()
        {
            switch (Effect)
            {
                case "Gacha":
                    {
                        byte[] d = new byte[256 * 4];
                        for (int a = 0; a < 256; a++) { d[a * 4] = col[a * 3]; d[a * 4 + 1] = col[a * 3 + 1]; d[a * 4 + 2] = col[a * 3 + 2]; d[a * 4 + 3] = 255; }
                        return new GpuMap { W = 256, H = 1, Format = 3, Data = d };
                    }
                case "Petals":
                    {
                        // 종류·크기마다 한 줄, 줄 안에 돌아간 16장
                        int n = sprites.Length;
                        spriteX = new int[n]; spriteY = new int[n];
                        int aw = 0, ah = 0;
                        for (int g = 0; g < 6; g++) { int s = sprites[g * Rots].S; aw = Math.Max(aw, s * Rots); ah += s; }
                        byte[] d = new byte[aw * ah];
                        int y0 = 0;
                        for (int g = 0; g < 6; g++)
                        {
                            int s = sprites[g * Rots].S;
                            for (int ro = 0; ro < Rots; ro++)
                            {
                                Sprite sp = sprites[g * Rots + ro];
                                spriteX[g * Rots + ro] = ro * s; spriteY[g * Rots + ro] = y0;
                                for (int y = 0; y < sp.S; y++) Buffer.BlockCopy(sp.A, y * sp.S, d, (y0 + y) * aw + ro * s, sp.S);
                            }
                            y0 += s;
                        }
                        return new GpuMap { W = aw, H = ah, Format = 0, Data = d };
                    }
                case "Bill":
                    {
                        byte[] d = new byte[texW * texH * 2 * 4];
                        Buffer.BlockCopy(noteTex[0], 0, d, 0, texW * texH * 4);
                        Buffer.BlockCopy(noteTex[1], 0, d, texW * texH * 4, texW * texH * 4);
                        return new GpuMap { W = texW, H = texH * 2, Format = 3, Data = d };
                    }
            }
            return null;
        }

        // ---------------- 장면 ----------------
        internal GpuFrame Gpu(double e)
        {
            if (e < 0) e = 0; if (e > 1) e = 1;
            GpuFrame g = gpuFrame;   // 돌려준 장면은 다음 Gpu() 전까지만 씀 (FxGpuView.DrawUnit 이 바로 올림)
            if (g == null) gpuFrame = g = new GpuFrame();
            else g.Reset();
            switch (Effect)
            {
                case "Slide": GShift(g, e, true, true); break;
                case "Cover": GShift(g, e, false, true); break;
                case "Reveal": GShift(g, e, true, false); break;
                case "Wipe": GWipe(g, e); break;
                case "Scanner": GScanner(g, e); break;
                case "Black": GBlack(g, e); break;
                case "Zoom": GZoom(g, e); break;
                case "Heart": case "Star": case "Coin": GShape(g, e); break;
                case "Luma":
                    if (luma == null) { g.Ps = "FxFade"; g.Set(g.A, Math.Round(e * 256) / 256); }
                    else { g.Ps = "FxLuma"; g.Set(g.A, e * 1.09 - 0.09, 0.09); }
                    break;
                case "Tv": GTv(g, e); break;
                case "Glitch": GGlitch(g, e); break;
                case "Mosaic": GMosaic(g, e); break;
                case "Ripple": GRipple(g, e); break;
                case "Gacha": GGacha(g, e); break;
                case "Curtain": if (Dir == "Top") GCurtainTop(g, e); else GCurtain(g, e); break;
                case "Shutter": GShutter(g, e); break;
                case "Spiral": GSpiral(g, e); break;
                case "Vortex": GVortex(g, e); break;
                case "Ink": g.Ps = "FxInk"; g.Set(g.A, (float)(e * (1 + 0.06f + 0.05f)) - 0.05f, 0.06f, 0.05f); break;
                case "Burn": g.Ps = "FxBurn"; g.Set(g.A, (float)(e * (1 + 0.035f + 0.05f)) - 0.05f, 0.035f, 0.05f); break;
                case "Wave": GWave(g, e); break;
                case "Dust": GDust(g, e); break;
                case "Shatter": GShatter(g, e); break;
                case "Snow": case "Stars": case "Confetti": GBits(g, e); break;
                case "Fireworks": GFireworks(g, e); break;
                case "Bill": GBills(g, e); break;
                case "Petals": GPetals(g, e); break;
                default: g.Ps = "FxFade"; g.Set(g.A, Math.Round(e * 256) / 256); break;
            }
            return g;
        }

        void GShift(GpuFrame g, double e, bool moveOld, bool moveNew)
        {
            int sx, sy;
            MoveVec(out sx, out sy);
            int dx = (int)Math.Round(e * W), dy = (int)Math.Round(e * H);
            int oldX = moveOld ? sx * dx : 0, oldY = moveOld ? sy * dy : 0;
            int newX = moveNew ? sx * dx - sx * W : 0, newY = moveNew ? sy * dy - sy * H : 0;
            bool newOnTop = moveNew;
            int tx = newOnTop ? newX : oldX, ty = newOnTop ? newY : oldY;
            int bx = newOnTop ? oldX : newX, by = newOnTop ? oldY : newY;
            g.Ps = "FxShift";
            g.Set(g.A, bx, by, tx, ty);
            g.Set(g.B, newOnTop ? 1 : 0, moveOld && moveNew && sx != 0 && sy != 0 ? 1 : 0);
        }

        void GWipe(GpuFrame g, double e)
        {
            int sx, sy;
            MoveVec(out sx, out sy);
            int[] ax, ay;
            double sizeD = MoveAxes(out ax, out ay);
            int size = (int)Math.Ceiling(sizeD);
            int band = Math.Max(2, size / 16);
            int edge = (int)Math.Round(e * (size + band)) - band;
            g.Ps = "FxWipe";
            g.Set(g.A, sx, sy, sizeD, band);
            g.Set(g.B, edge, size + 1);
        }

        void GScanner(GpuFrame g, double e)
        {
            int sx, sy;
            MoveVec(out sx, out sy);
            int[] ax, ay;
            double sizeD = MoveAxes(out ax, out ay);
            int size = (int)Math.Ceiling(sizeD) + 2;
            double glowW = sizeD / 40.0;
            double lineP = e * (sizeD + glowW * ScanTravel) - glowW * 3;
            g.Ps = "FxScanner";
            g.Set(g.A, sx, sy, sizeD, glowW);
            g.Set(g.B, lineP, size - 1);
        }

        void GBlack(GpuFrame g, double e)
        {
            double k = e < 0.5 ? 1 - e * 2 : e * 2 - 1;
            k = k * k * (3 - 2 * k);
            int m = (int)Math.Round(k * 256);
            g.Ps = "FxBlack";
            g.Set(g.A, m / 256.0, e < 0.5 ? 0 : 1);
        }

        void GZoom(GpuFrame g, double e)
        {
            bool outward = Dir == "Close";
            double sc = outward ? 1.0 + 0.15 * e : 1.0 + 0.10 * (1 - e);
            double vis = outward ? 1 - Math.Min(1.0, e * 1.15) : Math.Min(1.0, e * 1.25);
            int a = (int)Math.Round(vis * 256);
            g.Ps = "FxZoom";
            g.Set(g.A, sc, a / 256.0, outward ? 0 : 1);
        }

        void GShape(GpuFrame g, double e)
        {
            bool close = Dir == "Close";
            if (close) e = 1 - e;
            const int band = 2400;
            int edge = (int)Math.Round(e * (60000 + band)) - band;
            int mid = edge + band / 2;
            bool glowRim = Effect == "Heart" || Effect == "Star";
            int rim = Effect == "Coin" ? 2600 : 4200;
            int cb, cg, cr;
            if (Effect == "Heart") { cr = 255; cg = 105; cb = 180; }
            else if (Effect == "Star") { cr = 255; cg = 215; cb = 90; }
            else { cr = 222; cg = 172; cb = 52; }
            double env = Math.Min(1.0, Math.Min(e * 6, (1 - e) * 6));
            int glow = (int)Math.Round((glowRim ? Math.Sin(Math.PI * e) * 150 : 230) * (glowRim ? 1 : env));
            g.Ps = "FxShape";
            g.Set(g.A, edge, mid, rim, glow);
            g.Set(g.B, cr, cg, cb, glowRim ? 1 : 0);
            g.Set(g.C, close ? 1 : 0, Effect == "Coin" ? 1 : 0);
        }

        void GTv(GpuFrame g, double e)
        {
            bool first = e < 0.5;
            double p = first ? e / 0.5 : 1 - (e - 0.5) / 0.5;
            double vh = p < 0.7 ? 1 - Math.Pow(p / 0.7, 1.7) * 0.996 : 0.004;
            double hw = p < 0.7 ? 1 : 1 - Math.Pow((p - 0.7) / 0.3, 1.3) * 0.985;
            int h = Math.Max(2, (int)Math.Round(H * vh)), w = Math.Max(2, (int)Math.Round(W * hw));
            int top = (H - h) / 2, left = (W - w) / 2;
            int bright = (int)(Math.Min(1.0, p * 1.4) * 215);
            g.Ps = "FxTv";
            g.Set(g.A, top, left, h, w);
            g.Set(g.B, bright, first ? 0 : 1);
        }

        void GGlitch(GpuFrame g, double e)
        {
            double inten = Math.Sin(Math.PI * e);
            Random r = new Random(seed * 31 + (int)(e * 24));
            float[] dyn = new float[H * 4];
            int y0 = 0;
            while (y0 < H)
            {
                int bh = Math.Max(2, (int)(H * (0.01 + r.NextDouble() * 0.11)));
                int dx = r.NextDouble() < 0.45 ? (int)((r.NextDouble() * 2 - 1) * inten * W * 0.07) : 0;
                bool useNew = e > 0.92 || (e > 0.08 && r.NextDouble() < (e - 0.08) / 0.84);
                for (int y = y0; y < Math.Min(H, y0 + bh); y++) { dyn[y * 4] = dx; dyn[y * 4 + 1] = useNew ? 1 : 0; }
                y0 += bh;
            }
            g.Ps = "FxGlitch";
            g.Dyn = dyn; g.DynCount = H;
            g.Set(g.A, (int)(inten * W * 0.007), (int)(inten * 60));
        }

        void GMosaic(GpuFrame g, double e)
        {
            double p = e < 0.5 ? e / 0.5 : (1 - e) / 0.5;
            int maxB = Math.Max(8, Math.Min(W, H) / 18);
            int bs = Math.Max(1, (int)Math.Round(1 + (maxB - 1) * p * p));
            int a = e <= 0.4 ? 0 : e >= 0.6 ? 256 : (int)((e - 0.4) / 0.2 * 256);
            g.Ps = "FxMosaic";
            g.Set(g.A, bs, a / 256.0);
        }

        void GRipple(GpuFrame g, double e)
        {
            double wave = maxDist * 0.14;
            double front = e * (maxDist + 2 * wave) - wave;
            double amp = Math.Min(W, H) * 0.022 * Math.Sin(Math.PI * Math.Min(1.0, e * 1.15));
            g.Ps = "FxRipple";
            g.Set(g.A, front, wave, amp, maxDist);
            g.Set(g.B, Dir == "Close" ? 1 : 0);
        }

        void GGacha(GpuFrame g, double e)
        {
            bool first = e < 0.5;
            double p = first ? e / 0.5 : (e - 0.5) / 0.5;
            double inten = first ? p * p : Math.Pow(1 - p, 1.5);
            double radius = first ? 0.10 + 0.30 * p : 0.40 + 0.80 * p;
            int dark = first ? 256 - (int)(150 * p) : 256;
            double fl = 1 - Math.Abs(e - 0.5) / 0.09;
            int flash = fl > 0 ? (int)(fl * fl * 256) : 0;
            g.Ps = "FxGacha";
            g.Set(g.A, inten, radius, dark, flash);
            g.Set(g.B, e * Math.PI * 1.2, first ? 0 : 1, Math.Sqrt(W * W / 4.0 + H * H / 4.0));
        }

        void GCurtain(GpuFrame g, double e)
        {
            double close = e < 0.45 ? e / 0.45 : e < 0.55 ? 1 : (1 - e) / 0.45;
            double c = close * close * (3 - 2 * close);
            int half = W / 2 + Math.Max(2, W / 60);
            int cw = (int)Math.Round(c * half);
            double fold = Math.Max(12, W / 26.0);
            int valH = (int)(H * 0.07 * c);
            int shadowW = Math.Max(4, W / 40);
            g.Ps = "FxCurtain";
            g.Set(g.A, cw, fold, valH, shadowW);
            g.Set(g.B, c, e < 0.5 ? 0 : 1, valH - Math.Max(2, H / 180));
        }

        void GCurtainTop(GpuFrame g, double e)
        {
            double close = e < 0.45 ? e / 0.45 : e < 0.55 ? 1 : (1 - e) / 0.45;
            double c = close * close * (3 - 2 * close);
            int ch = (int)Math.Round(c * (H + Math.Max(2, H / 60)));
            double fold = Math.Max(12, W / 26.0);
            g.Ps = "FxCurtainTop";
            g.Set(g.A, ch, fold, Math.Max(3, H / 70), Math.Max(4, H / 40));
            g.Set(g.B, 0, e < 0.5 ? 0 : 1);
        }

        void GShutter(GpuFrame g, double e)
        {
            double close = e < 0.45 ? e / 0.45 : e < 0.55 ? 1 : (1 - e) / 0.45;
            double c = close * close * (3 - 2 * close);
            const int N = 7;
            double sector = 2 * Math.PI / N;
            double apo = (1 - c) * pmax * 1.15;
            double rot = c * 0.9;
            g.Ps = "FxShutter";
            g.Set(g.A, apo, Dir == "CCW" ? rot : -rot, sector);
            g.Set(g.B, 0, e < 0.5 ? 0 : 1);
        }

        void GSpiral(GpuFrame g, double e)
        {
            int N = spiralOrder.Length;
            bool first = e < 0.5;
            double p = first ? e / 0.5 : (e - 0.5) / 0.5;
            g.Ps = "FxSpiral";
            g.Set(g.A, p * N, N, spCell, first ? 1 : 0);
            g.Set(g.B, Dir == "CCW" ? 1 : 0, first ? 0 : 1, spCols);
        }

        void GVortex(GpuFrame g, double e)
        {
            bool first = e < 0.5;
            double p = first ? e / 0.5 : (1 - e) / 0.5;
            g.Ps = "FxVortex";
            g.Set(g.A, p, 1 + 3.5 * p * p, (int)(p * 140), pmax);
            g.Set(g.B, Dir == "CW" ? 1 : 0, first ? 0 : 1);
        }

        void GWave(GpuFrame g, double e)
        {
            double dx, dy;
            WaveVector(Dir, out dx, out dy);
            double minU = double.MaxValue, maxU = double.MinValue, minV = double.MaxValue, maxV = double.MinValue;
            foreach (int cx in new int[] { 0, W - 1 })
                foreach (int cy in new int[] { 0, H - 1 })
                {
                    double uu = cx * dx + cy * dy, vv = -cx * dy + cy * dx;
                    minU = Math.Min(minU, uu); maxU = Math.Max(maxU, uu); minV = Math.Min(minV, vv); maxV = Math.Max(maxV, vv);
                }
            int size = (int)Math.Ceiling(maxU - minU) + 1, perp = (int)Math.Ceiling(maxV - minV) + 1;
            double scale = Math.Min(W, H);
            double band = size * 0.18, push = size * 0.06;
            double amp1 = scale * 0.05, amp2 = scale * 0.02;
            double lam1 = perp / 1.6, lam2 = perp / 4.7;
            double travel = size + band + push + 2 * (amp1 + amp2);
            double head = -(amp1 + amp2) - push + e * travel;
            double ph = e * 7.0;
            float[] dyn = new float[perp * 4];
            for (int v = 0; v < perp; v++)
                dyn[v * 4] = (float)(head + amp1 * Math.Sin(2 * Math.PI * v / lam1 + ph) + amp2 * Math.Sin(2 * Math.PI * v / lam2 - ph * 1.6));
            g.Ps = "FxWave";
            g.Dyn = dyn; g.DynCount = perp;
            g.Set(g.A, (float)dx, (float)dy, (float)minU, (float)minV);
            g.Set(g.B, size, perp, (float)band, (float)push);
            g.Set(g.C, (float)(scale * 0.03), (float)(scale * 0.012), (float)Math.Max(2.5, scale * 0.022), e * 26);
            g.Set(g.D, (int)(e * 900));
        }

        // ---------------- 입자 ----------------
        static void AddInst(GpuFrame g, int kind, int x0, int y0, int x1, int y1, float a0, float a1, float a2, float a3,
                            float b0, float b1, float b2, float b3, float c0, float c1, float c2, float c3)
        {
            List<float> l = g.Inst;
            l.Add(x0); l.Add(y0); l.Add(x1); l.Add(y1);
            l.Add(a0); l.Add(a1); l.Add(a2); l.Add(a3);
            l.Add(b0); l.Add(b1); l.Add(b2); l.Add(b3);
            l.Add(c0); l.Add(c1); l.Add(c2); l.Add(c3);
            g.Kinds.Add(kind);
        }

        // 칸 안으로 잘라서 넣음 (비면 안 넣음)
        void Clip(ref int x0, ref int y0, ref int x1, ref int y1)
        {
            if (x0 < 0) x0 = 0; if (y0 < 0) y0 = 0; if (x1 > W) x1 = W; if (y1 > H) y1 = H;
        }

        void IGlow(GpuFrame g, double cx, double cy, double rad, int r, int gg, int b, double alpha)
        {
            if (alpha <= 0.01 || rad < 0.5) return;
            int x0 = (int)(cx - rad * 2), x1 = (int)(cx + rad * 2) + 1, y0 = (int)(cy - rad * 2), y1 = (int)(cy + rad * 2) + 1;
            if (x1 < 0 || y1 < 0 || x0 >= W || y0 >= H) return;
            Clip(ref x0, ref y0, ref x1, ref y1);
            if (x1 <= x0 || y1 <= y0) return;
            AddInst(g, 1, x0, y0, x1, y1, (float)cx, (float)cy, (float)rad, (float)alpha, r, gg, b, 0, 0, 0, 0, 0);
        }

        void IDisc(GpuFrame g, double cx, double cy, double rad, int r, int gg, int b, double alpha)
        {
            if (alpha <= 0.01 || rad < 0.5) return;
            int x0 = (int)(cx - rad - 1), x1 = (int)(cx + rad + 2), y0 = (int)(cy - rad - 1), y1 = (int)(cy + rad + 2);
            if (x1 < 0 || y1 < 0 || x0 >= W || y0 >= H) return;
            Clip(ref x0, ref y0, ref x1, ref y1);
            if (x1 <= x0 || y1 <= y0) return;
            AddInst(g, 0, x0, y0, x1, y1, (float)cx, (float)cy, (float)rad, (float)alpha, r, gg, b, 0, 0, 0, 0, 0);
        }

        void IRect(GpuFrame g, double cx, double cy, double w, double h, double ang, int r, int gg, int b, double alpha)
        {
            if (alpha <= 0.01) return;
            double ext = Math.Sqrt(w * w + h * h) / 2 + 1;
            int x0 = (int)(cx - ext), x1 = (int)(cx + ext) + 1, y0 = (int)(cy - ext), y1 = (int)(cy + ext) + 1;
            if (x1 < 0 || y1 < 0 || x0 >= W || y0 >= H) return;
            Clip(ref x0, ref y0, ref x1, ref y1);
            if (x1 <= x0 || y1 <= y0) return;
            AddInst(g, 2, x0, y0, x1, y1, (float)cx, (float)cy, (float)w, (float)h, (float)ang, (float)alpha, 0, 0, r, gg, b, 0);
        }

        static double SmoothD(double q) { return Smooth(q) / 256.0; }

        void GBits(GpuFrame g, double e)
        {
            g.Ps = Effect == "Stars" ? "FxFadeDark" : "FxFade";
            g.Set(g.A, SmoothD((e - 0.15) / 0.7), Effect == "Stars" ? (int)(Math.Sin(Math.PI * e) * 55) : 0);
            double env = Math.Min(1.0, Math.Min(e * 7, (1 - e) * 7));
            int wind = Effect == "Stars" ? 0 : WindSign();
            foreach (Bit b in bits2)
            {
                double u = (e - b.T0) / b.Life;
                if (u < 0 || u > 1) continue;
                if (Effect == "Snow")
                {
                    double x = (b.X0 + b.Vx * u + wind * (u - 0.5) * 0.4 + Math.Sin(b.Phase + u * b.Freq * Math.PI * 2) * b.Sway) * W, y = (b.Y0 + b.Vy * u) * H;
                    IDisc(g, x, y, b.Size, 255, 255, 255, env * 0.92);
                }
                else if (Effect == "Stars")
                {
                    double x = (b.X0 + b.Vx * u) * W, y = (b.Y0 + b.Vy * u) * H;
                    double a = Math.Sin(Math.PI * u);
                    double len = H * 0.22, dxu = -b.Vx, dyu = -b.Vy, l = Math.Sqrt(dxu * dxu + dyu * dyu);
                    if (Dir == "Right") { x = W - x; dxu = -dxu; }
                    dxu /= l; dyu /= l;
                    int steps = 26;
                    for (int s = steps; s >= 0; s--)
                    {
                        double q = s / (double)steps;
                        IGlow(g, x + dxu * len * q, y + dyu * len * q, b.Size * (1 - q * 0.75), b.R, b.G, b.B, a * env * (1 - q) * 0.55);
                    }
                    IGlow(g, x, y, b.Size * 2.2, 255, 255, 255, a * env * 0.9);
                }
                else
                {
                    double x = (b.X0 + b.Vx * u + wind * (u - 0.5) * 0.45 + Math.Sin(b.Phase + u * b.Freq * Math.PI * 2) * b.Sway) * W, y = (b.Y0 + b.Vy * u) * H;
                    double flutter = Math.Abs(Math.Cos(b.Phase + u * b.Freq * 6));
                    int lit = (int)(160 + 96 * flutter);
                    IRect(g, x, y, b.Size * (0.25 + 0.75 * flutter), b.Size * 1.8, b.Rot + u * b.Spin, b.R * lit >> 8, b.G * lit >> 8, b.B * lit >> 8, env);
                }
            }
        }

        void GFireworks(GpuFrame g, double e)
        {
            g.Ps = "FxFade";
            g.Set(g.A, SmoothD((e - 0.15) / 0.7));
            double life = 0.32;
            double rad = Math.Max(1.5, H / 330.0);
            foreach (Burst b in bursts)
            {
                double s = (e - b.T0) / life;
                if (s < 0 || s > 1) continue;
                if (s < 0.18) IGlow(g, b.X, b.Y, H / 14.0, b.R, b.G, b.B, (1 - s / 0.18) * 0.35);
                for (int k = 0; k < b.Ang.Length; k++)
                {
                    double ca = Math.Cos(b.Ang[k]), sa = Math.Sin(b.Ang[k]);
                    for (int tr = 0; tr < 5; tr++)
                    {
                        double q = s - tr * 0.03;
                        if (q < 0) break;
                        double dist = b.Speed * b.Sp[k] * q * (1 - 0.35 * q);
                        double x = b.X + ca * dist, y = b.Y + sa * dist + q * q * H * 0.12;
                        double a = Math.Pow(1 - s, 1.2) * (1 - tr * 0.19);
                        IGlow(g, x, y, rad * (1 - tr * 0.18), b.R, b.G, b.B, a);
                    }
                }
            }
        }

        void GPetals(GpuFrame g, double e)
        {
            g.Ps = "FxFade";
            g.Set(g.A, SmoothD((e - 0.15) / 0.7));
            if (spriteX == null) GpuMapB();
            double env = Math.Min(1.0, Math.Min(e * 8, (1 - e) * 8));
            foreach (Particle p in parts)
            {
                double u = (e - p.T0) / p.Life;
                if (u < 0 || u > 1) continue;
                double xs0 = Dir == "Calm" ? (p.X0 + 0.25) / 1.1 * 1.1 - 0.05 : p.X0, vx = Dir == "Calm" ? 0 : p.Vx;
                double px = (xs0 + vx * u + Math.Sin(p.Phase + u * p.Freq * Math.PI * 2) * p.Sway) * W;
                if (Dir == "Left") px = W - px;
                double py = (p.Y0 + p.Vy * u) * H;
                int ro = ((p.Rot0 + (int)(u * p.Spin * Rots)) % Rots + Rots) % Rots;
                int si = (p.Kind * 3 + p.Size) * Rots + ro;
                Sprite sp = sprites[si];
                int alpha = (int)(env * 235);
                int sx0 = (int)px - sp.S / 2, sy0 = (int)py - sp.S / 2;
                int x0 = sx0, y0 = sy0, x1 = sx0 + sp.S, y1 = sy0 + sp.S;
                Clip(ref x0, ref y0, ref x1, ref y1);
                if (x1 <= x0 || y1 <= y0 || alpha <= 0) continue;
                AddInst(g, 3, x0, y0, x1, y1, sx0, sy0, sp.S, spriteX[si], spriteY[si], alpha, 0, 0, p.R, p.G, p.B, 0);
            }
        }

        void GBills(GpuFrame g, double e)
        {
            g.Ps = "FxFade";
            g.Set(g.A, SmoothD((e - 0.15) / 0.7));
            double env = BillEnv(e);
            foreach (MoneyNote b in notes)
            {
                double u = (e - b.T0) / b.Life;
                if (u < 0 || u > 1) continue;
                double x, y;
                if (b.Fountain)
                {
                    x = (b.X0 + b.Vx * u + WindSign() * u * 0.2) * W;
                    y = (b.Y0 + b.Vy * u + 2.6 * u * u) * H;
                }
                else
                {
                    x = (b.X0 + b.Vx * u + WindSign() * (u - 0.5) * 0.4 + Math.Sin(b.Phase + u * b.Freq * Math.PI * 2) * b.Sway) * W;
                    y = (b.Y0 + b.Vy * u) * H;
                }
                double ang = b.Rot + u * b.Spin;
                double flip = Math.Cos(b.Flip + u * b.FlipSpeed);
                double a = Math.Min(1.0, u * 12) * env;
                // DrawNote 와 같은 범위
                double w = texW * b.Scale, h = texH * b.Scale;
                double fw = Math.Max(1.5, w * Math.Abs(flip));
                double ext = Math.Sqrt(fw * fw + h * h) / 2 + 1;
                int x0 = (int)(x - ext), x1 = (int)(x + ext) + 1, y0 = (int)(y - ext), y1 = (int)(y + ext) + 1;
                if (x1 < 0 || y1 < 0 || x0 >= W || y0 >= H) continue;
                Clip(ref x0, ref y0, ref x1, ref y1);
                if (x1 <= x0 || y1 <= y0) continue;
                bool back = flip < 0;
                int lit = (int)((0.62 + 0.38 * Math.Abs(flip)) * (back ? 0.86 : 1.0) * 256);
                int am = (int)(a * 256);
                AddInst(g, 4, x0, y0, x1, y1, (float)x, (float)y, (float)fw, (float)h, (float)ang, back ? 1 : 0, lit, am, b.Kind * texH, texW, texH, 0);
            }
        }

        void GDust(GpuFrame g, double e)
        {
            g.Ps = "FxDust";
            g.Set(g.A, (float)e, dBs);
            const float life = 0.45f;
            float fe = (float)e;
            for (int cy = 0; cy < dRows; cy++)
                for (int cx = 0; cx < dCols; cx++)
                {
                    int k = cy * dCols + cx;
                    float t = (fe - dStart[k]) / life;
                    if (t <= 0 || t >= 1) continue;
                    double px = cx * dBs + dVx[k] * t + Math.Sin(dPhase[k] + t * 9) * dBs * 1.5;
                    double py = cy * dBs + dVy[k] * t + t * t * H * 0.04;
                    int size = Math.Max(1, (int)(dBs * (1 - 0.65 * t)));
                    int m = (int)(Math.Pow(1 - t, 1.3) * 240);
                    int x0 = (int)px, y0 = (int)py, x1 = x0 + size, y1 = y0 + size;
                    Clip(ref x0, ref y0, ref x1, ref y1);
                    if (x1 <= x0 || y1 <= y0) continue;
                    AddInst(g, 5, x0, y0, x1, y1, (int)px, (int)py, size, m, dColor[k * 3 + 2], dColor[k * 3 + 1], dColor[k * 3], 0, 0, 0, 0, 0);
                }
        }

        void GShatter(GpuFrame g, double e)
        {
            double crackT = 0.2;
            if (e < crackT)
            {
                double reach = e / crackT * Math.Sqrt(W * W + H * H) * 0.9;
                g.Ps = "FxCrack";
                g.Set(g.A, impX, impY, reach * reach, shQ);
                g.Set(g.B, shW, shH);
                return;
            }
            g.Ps = "FxTo";
            for (int k = 0; k < shards.Length; k++)
            {
                Shard s = shards[k];
                if (s.X1 < 0) continue;
                double t = (e - crackT - s.Delay) / 0.55;
                if (t >= 1) continue;
                if (t < 0) t = 0;
                double dy = t * t * H * 1.35, dx = s.Dir * t * W * 0.35;
                double sc = 1 - 0.3 * t;
                int fade = t > 0.65 ? (int)((1 - (t - 0.65) / 0.35) * 256) : 256;
                int xs = s.X0 * shQ, xe = Math.Min(W, (s.X1 + 1) * shQ), ys = s.Y0 * shQ, ye = Math.Min(H, (s.Y1 + 1) * shQ);
                int x0 = (int)Math.Floor(s.Cx + (xs - s.Cx) * sc + dx) - 1, x1 = (int)Math.Ceiling(s.Cx + (xe - s.Cx) * sc + dx) + 1;
                int y0 = (int)Math.Floor(s.Cy + (ys - s.Cy) * sc + dy) - 1, y1 = (int)Math.Ceiling(s.Cy + (ye - s.Cy) * sc + dy) + 1;
                Clip(ref x0, ref y0, ref x1, ref y1);
                if (x1 <= x0 || y1 <= y0) continue;
                AddInst(g, 6, x0, y0, x1, y1, (float)s.Cx, (float)s.Cy, (float)sc, fade, (float)dx, (float)dy, k, shQ, xs, ys, xe, ye);
            }
        }
    }
}
