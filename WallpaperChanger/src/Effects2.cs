using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
using System.Threading.Tasks;

namespace WallpaperChanger
{
    // ------------------------------------------------------------------
    // 전환 효과 2: 스캐너·커튼·셔터·게임 화면 전환·소용돌이·잉크·불타는 종이·유리 깨짐·가루·눈·별똥별·색종이·폭죽
    // ------------------------------------------------------------------
    public partial class Compositor
    {
        float[] noiseMap;          // 잉크·불타는 종이·가루: 0~1 불규칙 지도
        ushort[] pdist, pang;      // 셔터·소용돌이: 가운데서 거리(픽셀), 각도(0~65535)
        int pmax;
        int[] spiralOrder; int spCols, spRows, spCell;
        // 유리 깨짐
        int shQ, shW, shH;          // 저해상도 지도 크기 (원래 크기 / shQ)
        byte[] shardOf; bool[] shEdge;
        Shard[] shards;
        double impX, impY;
        // 가루
        int dBs, dCols, dRows;
        float[] dStart; float[] dVx, dVy, dPhase; byte[] dColor;
        // 입자 (눈·별똥별·색종이·폭죽)
        Bit[] bits2;
        Burst[] bursts;
        // 지폐 비
        MoneyNote[] notes; byte[][] noteTex; int texW, texH;

        class Shard { public int X0, Y0, X1, Y1; public double Cx, Cy, Delay, Dir; }
        class Bit { public double X0, Y0, Vx, Vy, Size, Sway, Freq, Phase, T0, Life, Rot, Spin; public int R, G, B; }
        class Burst { public double X, Y, T0, Speed; public int R, G, B; public double[] Ang, Sp; }
        class MoneyNote { public bool Fountain; public int Kind; public double X0, Y0, Vx, Vy, Sway, Freq, Phase, T0, Life, Rot, Spin, Flip, FlipSpeed, Scale; }

        void BuildMore(Random r)
        {
            switch (Effect)
            {
                case "Ink": { double ox, oy; Origin(r, false, out ox, out oy); BuildBlob(r, ox, oy, 0.55); break; }
                case "Burn": { double ox, oy; Origin(r, false, out ox, out oy); BuildBlob(r, ox, oy, 0.35); break; }
                case "Shutter":
                case "Vortex": BuildPolar(); break;
                case "Spiral": BuildSpiral(); break;
                case "Shatter": BuildShatter(r); break;
                case "Dust": BuildDust(r); break;
                case "Snow": BuildBits(r, 170, "Snow"); break;
                case "Stars": BuildBits(r, 16, "Stars"); break;
                case "Confetti": BuildBits(r, 150, "Confetti"); break;
                case "Fireworks": BuildFireworks(r); break;
                case "Bill": BuildBills(r); break;
                case "Wave": BuildFoam(r); break;
            }
        }

        bool RenderMore(double e, IntPtr dst, int stride)
        {
            switch (Effect)
            {
                case "Scanner": Scanner(e, dst, stride); return true;
                case "Curtain": Curtain(e, dst, stride); return true;
                case "Shutter": Shutter(e, dst, stride); return true;
                case "Spiral": Spiral(e, dst, stride); return true;
                case "Vortex": Vortex(e, dst, stride); return true;
                case "Ink": Ink(e, dst, stride); return true;
                case "Burn": Burn(e, dst, stride); return true;
                case "Shatter": Shatter(e, dst, stride); return true;
                case "Dust": Dust(e, dst, stride); return true;
                case "Snow":
                case "Stars":
                case "Confetti": Bits(e, dst, stride); return true;
                case "Fireworks": Fireworks(e, dst, stride); return true;
                case "Bill": Bills(e, dst, stride); return true;
                case "Wave": Wave(e, dst, stride); return true;
            }
            return false;
        }

        // ---------------- 파도 ----------------
        // 물결치는 파도 머리가 화면을 휩쓸고 지나가며 그 뒤로 새 사진이 드러남. Dir = 파도가 가는 쪽
        //  파도 머리 앞: 이전 사진이 살짝 밀려 눌림 / 머리: 흰 물보라 / 물 띠: 청록빛 물 아래로 새 사진이 일렁이다가 맑아짐
        byte[] foam;               // 거품 무늬 256x256 (이어 붙여도 티 안 남)
        const int FoamN = 256;

        void BuildFoam(Random r)
        {
            float[] acc = new float[FoamN * FoamN];
            int[] cells = { 32, 12, 5 };
            float[] weights = { 0.55f, 0.3f, 0.15f };
            for (int o = 0; o < cells.Length; o++)
            {
                int cell = cells[o], g = (FoamN + cell - 1) / cell;
                float[] grid = new float[g * g];
                for (int i = 0; i < grid.Length; i++) grid[i] = (float)r.NextDouble();
                for (int y = 0; y < FoamN; y++)
                {
                    double gy = (double)y / cell; int y0 = (int)gy; double fy = gy - y0; fy = fy * fy * (3 - 2 * fy);
                    int ya = y0 % g, yb = (y0 + 1) % g;
                    for (int x = 0; x < FoamN; x++)
                    {
                        double gx = (double)x / cell; int x0 = (int)gx; double fx = gx - x0; fx = fx * fx * (3 - 2 * fx);
                        int xa = x0 % g, xb = (x0 + 1) % g;
                        double top = grid[ya * g + xa] * (1 - fx) + grid[ya * g + xb] * fx;
                        double bot = grid[yb * g + xa] * (1 - fx) + grid[yb * g + xb] * fx;
                        acc[y * FoamN + x] += (float)((top * (1 - fy) + bot * fy) * weights[o]);
                    }
                }
            }
            foam = new byte[FoamN * FoamN];
            for (int i = 0; i < acc.Length; i++) foam[i] = (byte)Clamp255((int)(acc[i] * 255));
        }

        // 파도가 가는 쪽 (단위 벡터). 대각선도 됨
        static void WaveVector(string dir, out double dx, out double dy)
        {
            dx = 0; dy = 0;
            if (dir.Contains("Left")) dx = -1; else if (dir.Contains("Right")) dx = 1;
            if (dir.StartsWith("Up")) dy = -1; else if (dir.StartsWith("Down")) dy = 1;
            if (dx == 0 && dy == 0) dx = 1;
            double len = Math.Sqrt(dx * dx + dy * dy);
            dx /= len; dy /= len;
        }

        void Wave(double e, IntPtr dst, int stride)
        {
            // u: 파도가 가는 쪽 거리, v: 가로지르는 쪽 (회전한 좌표). 시작하는 모서리가 u=0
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
            double band = size * 0.18;                       // 물 띠 폭 (파도 머리 뒤)
            double push = size * 0.06;                       // 머리 앞에서 눌리고 물보라가 튀는 폭
            double amp1 = scale * 0.05, amp2 = scale * 0.02;   // 머리가 굽이치는 정도
            double lam1 = perp / 1.6, lam2 = perp / 4.7;
            double travel = size + band + push + 2 * (amp1 + amp2);
            double head = -(amp1 + amp2) - push + e * travel;   // 파도 머리가 온 거리 (평균)
            double ph = e * 7.0;
            float[] front = new float[perp];
            for (int v = 0; v < perp; v++)
                front[v] = (float)(head + amp1 * Math.Sin(2 * Math.PI * v / lam1 + ph) + amp2 * Math.Sin(2 * Math.PI * v / lam2 - ph * 1.6));
            // 일렁임: sin(a(v)+b(u)) 를 미리 계산한 표로 (픽셀마다 삼각함수를 부르지 않게)
            double waveT = e * 26;
            float[] sAv = new float[perp], cAv = new float[perp], sCv = new float[perp], cCv = new float[perp];
            for (int v = 0; v < perp; v++)
            {
                sAv[v] = (float)Math.Sin(v * 0.045 + waveT); cAv[v] = (float)Math.Cos(v * 0.045 + waveT);
                sCv[v] = (float)Math.Sin(v * 0.11 - waveT * 1.3); cCv[v] = (float)Math.Cos(v * 0.11 - waveT * 1.3);
            }
            float[] sBu = new float[size], cBu = new float[size], sDu = new float[size], cDu = new float[size], cosU = new float[size];
            for (int u = 0; u < size; u++)
            {
                sBu[u] = (float)Math.Sin(u * 0.021); cBu[u] = (float)Math.Cos(u * 0.021);
                sDu[u] = (float)Math.Sin(-u * 0.034); cDu[u] = (float)Math.Cos(-u * 0.034);
                cosU[u] = (float)Math.Cos(u * 0.04 + waveT);
            }
            float crestW = (float)Math.Max(2.5, scale * 0.022);
            float bandF = (float)band, pushF = (float)push, pushAmp = (float)(scale * 0.03), refr = (float)(scale * 0.012);
            int drift = (int)(e * 900);
            float fdx = (float)dx, fdy = (float)dy, fminU = (float)minU, fminV = (float)minV;
            int rb = W * 4;
            Parallel.For(0, H, () => new byte[rb], (y, st, row) =>
            {
                int o = y * rb;
                for (int x = 0; x < W; x++)
                {
                    float uf = x * fdx + y * fdy - fminU, vf = -x * fdy + y * fdx - fminV;
                    int u = (int)uf, v = (int)vf;
                    if (u < 0) u = 0; else if (u >= size) u = size - 1;
                    if (v < 0) v = 0; else if (v >= perp) v = perp - 1;
                    float d = front[v] - uf;         // 양수 = 파도가 지나감 (머리 뒤), 음수 = 아직 앞
                    int j = x * 4, i = o + j;
                    if (d <= -pushF) { row[j] = f[i]; row[j + 1] = f[i + 1]; row[j + 2] = f[i + 2]; row[j + 3] = 255; continue; }
                    if (d >= bandF) { row[j] = n[i]; row[j + 1] = n[i + 1]; row[j + 2] = n[i + 2]; row[j + 3] = 255; continue; }
                    // 거품 무늬: 머리와 나란한 쪽으로 길쭉하게
                    int fz = foam[(((v >> 1) + (drift >> 1)) & (FoamN - 1)) * FoamN + ((u + drift) & (FoamN - 1))];
                    float b, g, r;
                    if (d < 0)
                    {
                        // 머리 앞: 이전 사진이 머리 쪽으로 살짝 끌려 눌리고 그늘짐 + 앞으로 튀는 물보라
                        float k = 1 + d / pushF;             // 0(먼 쪽) ~ 1(머리)
                        k *= k;
                        int si = IndexUV(uf - k * pushAmp, vf, fdx, fdy, fminU, fminV);
                        float shade = 1 - 0.3f * k;
                        b = f[si] * shade; g = f[si + 1] * shade; r = f[si + 2] * shade;
                        if (fz > 165) { float a = (fz - 165) / 90f * k * 0.9f; b += (255 - b) * a; g += (255 - g) * a; r += (255 - r) * a; }
                    }
                    else
                    {
                        float w = d / bandF;                 // 0(머리) ~ 1(물 띠 끝)
                        float calm = 1 - w;
                        // 물속: 일렁이며 비침 (sin(a+b) = sin a cos b + cos a sin b)
                        float wob = sAv[v] * cBu[u] + cAv[v] * sBu[u] + 0.6f * (sCv[v] * cDu[u] + cCv[v] * sDu[u]);
                        int si = IndexUV(uf + wob * refr * calm, vf + cosU[u] * refr * 0.6f * calm, fdx, fdy, fminU, fminV);
                        float mixNew = w < 0.1f ? 0 : w > 0.4f ? 1 : (w - 0.1f) / 0.3f;   // 머리 바로 뒤는 휩쓸린 이전 사진
                        mixNew = mixNew * mixNew * (3 - 2 * mixNew);
                        b = f[si] + (n[si] - f[si]) * mixNew;
                        g = f[si + 1] + (n[si + 1] - f[si + 1]) * mixNew;
                        r = f[si + 2] + (n[si + 2] - f[si + 2]) * mixNew;
                        // 물빛: 머리 바로 뒤(파도 면)는 짙은 청록, 뒤로 갈수록 옅은 물빛 → 맑아짐
                        float face = w < 0.16f ? 1 - w / 0.16f : 0;
                        float tint = 0.55f * calm * calm;
                        float tb = 205 - 70 * face, tg = 190 - 75 * face, tr = 110 - 70 * face;
                        b += (tb - b) * tint; g += (tg - g) * tint; r += (tr - r) * tint;
                        // 거품 자국 (뒤로 갈수록 옅어짐)
                        if (fz > 115) { float a = (fz - 115) / 140f * calm * calm * 0.95f; b += (255 - b) * a; g += (255 - g) * a; r += (255 - r) * a; }
                    }
                    // 머리의 흰 물보라 (거품 무늬로 들쭉날쭉)
                    float cr = d / crestW;
                    if (cr > -3 && cr < 3)
                    {
                        float crest = (float)Math.Exp(-cr * cr) * (0.45f + 0.55f * fz / 255f);
                        b += (255 - b) * crest; g += (253 - g) * crest; r += (248 - r) * crest;
                    }
                    row[j] = (byte)Clamp255((int)b); row[j + 1] = (byte)Clamp255((int)g); row[j + 2] = (byte)Clamp255((int)r); row[j + 3] = 255;
                }
                Marshal.Copy(row, 0, Row(dst, stride, y), rb);
                return row;
            }, row => { });
        }

        // 파도 좌표(u: 가는 쪽, v: 가로지르는 쪽) → 사진 바이트 위치 (화면 밖은 가장자리로)
        int IndexUV(float u, float v, float dx, float dy, float minU, float minV)
        {
            float uu = u + minU, vv = v + minV;
            int x = (int)(uu * dx - vv * dy), y = (int)(uu * dy + vv * dx);
            if (x < 0) x = 0; else if (x >= W) x = W - 1;
            if (y < 0) y = 0; else if (y >= H) y = H - 1;
            return (y * W + x) * 4;
        }

        // ---------------- 공용 도구 ----------------
        static int Clamp255(int v) { return v < 0 ? 0 : v > 255 ? 255 : v; }

        // 시작 자리 (잉크·불·유리): 화면 비율 0~1. glass = 유리 깨짐 (가장자리에 너무 붙지 않게)
        void Origin(Random r, bool glass, out double px, out double py)
        {
            switch (Dir)
            {
                case "Corner":
                    double inset = glass ? 0.12 : 0.0;
                    px = r.Next(2) == 0 ? inset : 1 - inset; py = r.Next(2) == 0 ? inset : 1 - inset;
                    break;
                case "Bottom":
                    px = 0.3 + r.NextDouble() * 0.4; py = glass ? 0.85 : 1.0;
                    break;
                case "Spot":
                    px = 0.2 + r.NextDouble() * 0.6; py = 0.2 + r.NextDouble() * 0.6;
                    break;
                default:   // Center
                    if (glass) { px = 0.38 + r.NextDouble() * 0.24; py = 0.38 + r.NextDouble() * 0.24; }
                    else { px = 0.5; py = 0.5; }
                    break;
            }
        }

        // 바람: 왼쪽 -1 / 없음 0 / 오른쪽 1
        int WindSign() { return Dir == "Left" ? -1 : Dir == "Right" ? 1 : 0; }

        void FadeInto(byte[] buf, int a)
        {
            int rb = W * 4;
            Parallel.For(0, H, y =>
            {
                int o = y * rb;
                for (int i = o; i < o + rb; i++) { int x = f[i]; buf[i] = (byte)(x + (((n[i] - x) * a) >> 8)); }
            });
        }

        void Flush(byte[] buf, IntPtr dst, int stride)
        {
            int rb = W * 4;
            Parallel.For(0, H, y => { Marshal.Copy(buf, y * rb, Row(dst, stride, y), rb); });
        }

        static int Smooth(double q)
        {
            if (q < 0) q = 0; if (q > 1) q = 1;
            return (int)Math.Round(q * q * (3 - 2 * q) * 256);
        }

        // 부드럽게 퍼지는 빛 점 (더하기)
        void AddGlow(byte[] buf, double cx, double cy, double rad, int r, int g, int b, double alpha)
        {
            if (alpha <= 0.01 || rad < 0.5) return;
            int x0 = (int)(cx - rad * 2), x1 = (int)(cx + rad * 2) + 1, y0 = (int)(cy - rad * 2), y1 = (int)(cy + rad * 2) + 1;
            if (x1 < 0 || y1 < 0 || x0 >= W || y0 >= H) return;
            double inv = 1.0 / (rad * rad);
            for (int y = Math.Max(0, y0); y < Math.Min(H, y1); y++)
                for (int x = Math.Max(0, x0); x < Math.Min(W, x1); x++)
                {
                    double d2 = ((x - cx) * (x - cx) + (y - cy) * (y - cy)) * inv;
                    if (d2 >= 4) continue;
                    double w = (1 - d2 / 4); w = w * w * alpha;
                    int i = (y * W + x) * 4;
                    buf[i] = (byte)Clamp255(buf[i] + (int)(b * w));
                    buf[i + 1] = (byte)Clamp255(buf[i + 1] + (int)(g * w));
                    buf[i + 2] = (byte)Clamp255(buf[i + 2] + (int)(r * w));
                }
        }

        // 가장자리가 부드러운 동그라미 (덮어 칠하기)
        void BlendDisc(byte[] buf, double cx, double cy, double rad, int r, int g, int b, double alpha)
        {
            if (alpha <= 0.01 || rad < 0.5) return;
            int x0 = (int)(cx - rad - 1), x1 = (int)(cx + rad + 2), y0 = (int)(cy - rad - 1), y1 = (int)(cy + rad + 2);
            if (x1 < 0 || y1 < 0 || x0 >= W || y0 >= H) return;
            for (int y = Math.Max(0, y0); y < Math.Min(H, y1); y++)
                for (int x = Math.Max(0, x0); x < Math.Min(W, x1); x++)
                {
                    double d = Math.Sqrt((x - cx) * (x - cx) + (y - cy) * (y - cy));
                    double w = rad + 0.5 - d; if (w <= 0) continue; if (w > 1) w = 1;
                    // 눈송이는 가운데가 더 진하게
                    w *= alpha * (1 - 0.45 * d / Math.Max(1, rad));
                    int m = (int)(w * 256);
                    int i = (y * W + x) * 4;
                    buf[i] = (byte)(buf[i] + (((b - buf[i]) * m) >> 8));
                    buf[i + 1] = (byte)(buf[i + 1] + (((g - buf[i + 1]) * m) >> 8));
                    buf[i + 2] = (byte)(buf[i + 2] + (((r - buf[i + 2]) * m) >> 8));
                }
        }

        // 돌아간 직사각형 (색종이)
        void BlendRect(byte[] buf, double cx, double cy, double w, double h, double ang, int r, int g, int b, double alpha)
        {
            if (alpha <= 0.01) return;
            double ext = Math.Sqrt(w * w + h * h) / 2 + 1;
            int x0 = (int)(cx - ext), x1 = (int)(cx + ext) + 1, y0 = (int)(cy - ext), y1 = (int)(cy + ext) + 1;
            if (x1 < 0 || y1 < 0 || x0 >= W || y0 >= H) return;
            double c = Math.Cos(ang), s = Math.Sin(ang), hw = w / 2, hh = h / 2;
            for (int y = Math.Max(0, y0); y < Math.Min(H, y1); y++)
                for (int x = Math.Max(0, x0); x < Math.Min(W, x1); x++)
                {
                    double dx = x + 0.5 - cx, dy = y + 0.5 - cy;
                    double u = dx * c + dy * s, v = -dx * s + dy * c;
                    double eu = hw + 0.5 - Math.Abs(u), ev = hh + 0.5 - Math.Abs(v);
                    if (eu <= 0 || ev <= 0) continue;
                    double k = Math.Min(1, eu) * Math.Min(1, ev) * alpha;
                    int m = (int)(k * 256);
                    int i = (y * W + x) * 4;
                    buf[i] = (byte)(buf[i] + (((b - buf[i]) * m) >> 8));
                    buf[i + 1] = (byte)(buf[i + 1] + (((g - buf[i + 1]) * m) >> 8));
                    buf[i + 2] = (byte)(buf[i + 2] + (((r - buf[i + 2]) * m) >> 8));
                }
        }

        // 불규칙한 얼룩 지도 (여러 크기의 무작위 격자를 부드럽게 이어 붙임) → 0~1
        float[] ValueNoise(Random r, double baseCell, int octaves)
        {
            float[] acc = new float[W * H];
            float amp = 1;
            for (int o = 0; o < octaves; o++)
            {
                double cell = Math.Max(3, baseCell / (1 << o));
                int gw = (int)(W / cell) + 3, gh = (int)(H / cell) + 3;
                float[] grid = new float[gw * gh];
                for (int i = 0; i < grid.Length; i++) grid[i] = (float)r.NextDouble();
                int[] cx = new int[W]; float[] fx = new float[W];
                for (int x = 0; x < W; x++)
                {
                    double gx = x / cell; cx[x] = (int)gx; double t = gx - cx[x];
                    fx[x] = (float)(t * t * (3 - 2 * t));
                }
                float a = amp;
                Parallel.For(0, H, y =>
                {
                    double gy = y / cell; int cy = (int)gy; double t = gy - cy;
                    float fy = (float)(t * t * (3 - 2 * t));
                    int r0 = cy * gw, r1 = (cy + 1) * gw, o2 = y * W;
                    for (int x = 0; x < W; x++)
                    {
                        int c = cx[x];
                        float top = grid[r0 + c] + (grid[r0 + c + 1] - grid[r0 + c]) * fx[x];
                        float bot = grid[r1 + c] + (grid[r1 + c + 1] - grid[r1 + c]) * fx[x];
                        acc[o2 + x] += a * (top + (bot - top) * fy);
                    }
                });
                amp *= 0.5f;
            }
            Normalize(acc);
            return acc;
        }

        void Normalize(float[] a)
        {
            float mn = float.MaxValue, mx = float.MinValue;
            object gate = new object();
            Parallel.For(0, H, () => new float[] { float.MaxValue, float.MinValue }, (y, s, l) =>
            {
                for (int i = y * W; i < (y + 1) * W; i++) { if (a[i] < l[0]) l[0] = a[i]; if (a[i] > l[1]) l[1] = a[i]; }
                return l;
            }, l => { lock (gate) { if (l[0] < mn) mn = l[0]; if (l[1] > mx) mx = l[1]; } });
            float k = mx > mn ? 1f / (mx - mn) : 1f;
            Parallel.For(0, H, y => { for (int i = y * W; i < (y + 1) * W; i++) a[i] = (a[i] - mn) * k; });
        }

        // 점 (px,py)(화면 비율)에서 시작해 얼룩 모양으로 퍼지는 지도: 작을수록 먼저
        void BuildBlob(Random r, double px, double py, double radialWeight)
        {
            float[] nz = ValueNoise(r, Math.Min(W, H) / 3.0, 5);
            double sx = px * W, sy = py * H;
            double maxD = 0;
            foreach (double cxv in new[] { 0.0, W }) foreach (double cyv in new[] { 0.0, H })
                    maxD = Math.Max(maxD, Math.Sqrt((cxv - sx) * (cxv - sx) + (cyv - sy) * (cyv - sy)));
            float nw = (float)(1 - radialWeight), rw = (float)radialWeight;
            Parallel.For(0, H, y =>
            {
                for (int x = 0; x < W; x++)
                {
                    double d = Math.Sqrt((x - sx) * (x - sx) + (y - sy) * (y - sy)) / maxD;
                    nz[y * W + x] = nw * nz[y * W + x] + rw * (float)d;
                }
            });
            Normalize(nz);
            noiseMap = nz;
        }

        void BuildPolar()
        {
            pmax = (int)Math.Ceiling(Math.Sqrt(W * W / 4.0 + H * H / 4.0)) + 1;
        }

        void BuildPolarMaps()
        {
            pdist = new ushort[W * H];
            pang = new ushort[W * H];
            Parallel.For(0, H, y =>
            {
                double v = y + 0.5 - H / 2.0;
                for (int x = 0; x < W; x++)
                {
                    double u = x + 0.5 - W / 2.0;
                    pdist[y * W + x] = (ushort)Math.Min(65535, Math.Sqrt(u * u + v * v));
                    pang[y * W + x] = (ushort)((int)((Math.Atan2(v, u) + Math.PI) / (2 * Math.PI) * 65536) & 65535);
                }
            });
        }

        // ---------------- 스캐너 ----------------
        // 빛나는 줄이 Dir 쪽으로 지나가며 사진을 바꿈 (대각선이면 비스듬한 줄). 지나간 바로 뒤에는 옅은 줄무늬
        //  6.9.9: 줄이 화면 밖으로 줄무늬 폭(glowW*5)만큼 더 나감 (예전엔 끝 장면에 줄무늬가 남아 있다가 뚝 없어졌음)
        const double ScanTravel = 8;
        void Scanner(double e, IntPtr dst, int stride)
        {
            int[] ax, ay;
            double sizeD = MoveAxes(out ax, out ay);
            int size = (int)Math.Ceiling(sizeD) + 2;
            double glowW = sizeD / 40.0;
            double lineP = e * (sizeD + glowW * ScanTravel) - glowW * 3;   // 줄의 위치 (지나간 거리)
            int[] wt = new int[size], gl = new int[size];
            bool[] scan = new bool[size];
            for (int p = 0; p < size; p++)
            {
                double k = p - lineP;   // 음수 = 이미 지나감
                wt[p] = k < -1 ? 256 : k > 1 ? 0 : (int)((1 - k) / 2 * 256);
                gl[p] = (int)(Math.Exp(-(k / glowW) * (k / glowW)) * 230 + (Math.Abs(k) < 2 ? 25 : 0));
                scan[p] = k < 0 && k > -glowW * 5 && (p % 3 == 0);
            }
            int rb = W * 4, last = size - 1;
            Parallel.For(0, H, () => new byte[rb], (y, s2, row) =>
            {
                int o = y * rb;
                int py = ay[y];
                for (int x = 0; x < W; x++)
                {
                    int q = ax[x] + py; if (q > last) q = last;
                    int a = wt[q], g = gl[q], i = o + x * 4, j = x * 4;
                    int dark = scan[q] ? 40 : 0;
                    for (int c = 0; c < 3; c++)
                    {
                        int v = f[i + c] + (((n[i + c] - f[i + c]) * a) >> 8);
                        v -= (v * dark) >> 8;
                        int tint = c == 0 ? 255 : c == 1 ? 240 : 170;   // 청록빛 흰색 (B,G,R)
                        v += (tint * g) >> 8;
                        row[j + c] = (byte)Clamp255(v);
                    }
                    row[j + 3] = 255;
                }
                Marshal.Copy(row, 0, Row(dst, stride, y), rb);
                return row;
            }, row => { });
        }

        // ---------------- 커튼 ----------------
        void Curtain(double e, IntPtr dst, int stride)
        {
            if (Dir == "Top") { CurtainTop(e, dst, stride); return; }
            double close = e < 0.45 ? e / 0.45 : e < 0.55 ? 1 : (1 - e) / 0.45;
            double c = close * close * (3 - 2 * close);
            byte[] src = e < 0.5 ? f : n;
            int half = W / 2 + Math.Max(2, W / 60);
            int cw = (int)Math.Round(c * half);                // 한쪽 커튼 폭
            double fold = Math.Max(12, W / 26.0);              // 주름 간격
            int[] shade = new int[W + 1];
            for (int u = 0; u <= W; u++)
                shade[u] = (int)((0.58 + 0.30 * Math.Cos(u / fold * 2 * Math.PI) + 0.12 * Math.Cos(u / fold * 4.3)) * 256);
            int valH = (int)(H * 0.07 * c);                     // 위쪽 가림막 (커튼과 함께 내려옴)
            int shadowW = Math.Max(4, W / 40);
            int rb = W * 4;
            Parallel.For(0, H, () => new byte[rb], (y, s, row) =>
            {
                int o = y * rb;
                double vy = 0.82 + 0.18 * (1 - (double)y / H);  // 위가 조금 더 밝음
                for (int x = 0; x < W; x++)
                {
                    int j = x * 4, i = o + j;
                    int u = -1;
                    if (x < cw) u = cw - x;                        // 왼쪽 커튼 (안쪽 끝에서 거리)
                    else if (x >= W - cw) u = x - (W - cw) + 1;   // 오른쪽 커튼
                    if (y < valH && c > 0.01)
                    {
                        // 가림막: 짙은 빨강 + 아래쪽 금색 줄
                        bool trim = y >= valH - Math.Max(2, H / 180);
                        row[j] = (byte)(trim ? 40 : 22); row[j + 1] = (byte)(trim ? 170 : 14); row[j + 2] = (byte)(trim ? 215 : 110); row[j + 3] = 255;
                        continue;
                    }
                    if (u >= 0)
                    {
                        int sh = (int)(shade[Math.Min(W, u)] * vy);
                        int edge = u < 6 ? 150 + u * 17 : 256;   // 안쪽 끝은 조금 어둡게
                        sh = sh * edge >> 8;
                        row[j] = (byte)Clamp255((30 * sh) >> 8);
                        row[j + 1] = (byte)Clamp255((18 * sh) >> 8);
                        row[j + 2] = (byte)Clamp255((170 * sh) >> 8);
                        row[j + 3] = 255;
                        continue;
                    }
                    // 사진 + 커튼 그림자
                    int dl = cw > 0 ? x - cw : int.MaxValue, dr = cw > 0 ? (W - cw) - 1 - x : int.MaxValue;
                    int dmin = Math.Min(dl, dr);
                    int dark = dmin < shadowW ? (shadowW - dmin) * 110 / shadowW : 0;
                    for (int k = 0; k < 3; k++)
                    {
                        int v = src[i + k];
                        row[j + k] = (byte)(v - ((v * dark) >> 8));
                    }
                    row[j + 3] = 255;
                }
                Marshal.Copy(row, 0, Row(dst, stride, y), rb);
                return row;
            }, row => { });
        }

        // 위에서 내려오는 막 (무대 막처럼): 세로 주름, 아래 끝에 금색 술. 다 내려오면 사진을 바꾸고 다시 올라감
        void CurtainTop(double e, IntPtr dst, int stride)
        {
            double close = e < 0.45 ? e / 0.45 : e < 0.55 ? 1 : (1 - e) / 0.45;
            double c = close * close * (3 - 2 * close);
            byte[] src = e < 0.5 ? f : n;
            int ch = (int)Math.Round(c * (H + Math.Max(2, H / 60)));   // 막이 내려온 높이
            double fold = Math.Max(12, W / 26.0);
            int[] shade = new int[W];
            for (int x = 0; x < W; x++)
            {
                // 아래로 갈수록 주름이 조금 넓게 벌어지는 느낌 대신 일정한 세로 주름
                shade[x] = (int)((0.58 + 0.30 * Math.Cos(x / fold * 2 * Math.PI) + 0.12 * Math.Cos(x / fold * 4.3)) * 256);
            }
            int hem = Math.Max(3, H / 70);                       // 아래 끝 금색 술
            int shadowH = Math.Max(4, H / 40);
            int rb = W * 4;
            Parallel.For(0, H, () => new byte[rb], (y, s2, row) =>
            {
                int o = y * rb;
                for (int x = 0; x < W; x++)
                {
                    int j = x * 4, i = o + j;
                    if (y < ch)
                    {
                        int fromBottom = ch - 1 - y;
                        if (fromBottom < hem)
                        {
                            // 금색 술: 위아래로 조금 밝기가 다름
                            int lit = 170 + (int)(60 * Math.Sin((x / (fold / 3.0)) * Math.PI));
                            row[j] = (byte)Clamp255((40 * lit) >> 8); row[j + 1] = (byte)Clamp255((170 * lit) >> 8); row[j + 2] = (byte)Clamp255((225 * lit) >> 8);
                        }
                        else
                        {
                            double vy = 0.82 + 0.18 * (1 - (double)y / H);
                            int sh = (int)(shade[x] * vy);
                            row[j] = (byte)Clamp255((30 * sh) >> 8);
                            row[j + 1] = (byte)Clamp255((18 * sh) >> 8);
                            row[j + 2] = (byte)Clamp255((170 * sh) >> 8);
                        }
                        row[j + 3] = 255;
                        continue;
                    }
                    int d = y - ch;
                    int dark = ch > 0 && d < shadowH ? (shadowH - d) * 110 / shadowH : 0;
                    for (int k = 0; k < 3; k++)
                    {
                        int v = src[i + k];
                        row[j + k] = (byte)(v - ((v * dark) >> 8));
                    }
                    row[j + 3] = 255;
                }
                Marshal.Copy(row, 0, Row(dst, stride, y), rb);
                return row;
            }, row => { });
        }

        // ---------------- 카메라 셔터 ----------------
        void Shutter(double e, IntPtr dst, int stride)
        {
            double close = e < 0.45 ? e / 0.45 : e < 0.55 ? 1 : (1 - e) / 0.45;
            double c = close * close * (3 - 2 * close);
            byte[] src = e < 0.5 ? f : n;
            const int N = 7, bins = 4096;
            double sector = 2 * Math.PI / N;
            double apo = (1 - c) * pmax * 1.15;           // 가운데서 날개까지 거리
            double rot = c * 0.9;                         // 닫힐수록 돌아감
            float[] rb2 = new float[bins];
            byte[] shadeT = new byte[bins];
            for (int b = 0; b < bins; b++)
            {
                double th = b * 2 * Math.PI / bins + (Dir == "CCW" ? rot : -rot);   // 날개가 도는 쪽
                double m = th % sector; if (m < 0) m += sector;
                rb2[b] = (float)(apo / Math.Cos(m - sector / 2));
                int blade = (int)Math.Floor(th / sector);
                shadeT[b] = (byte)(38 + (int)(30 * m / sector) + ((blade & 1) != 0 ? 10 : 0));
            }
            int rb = W * 4;
            Parallel.For(0, H, () => new byte[rb], (y, s, row) =>
            {
                int o = y * rb, pb = y * W;
                for (int x = 0; x < W; x++)
                {
                    int bi = pang[pb + x] >> 4;
                    double k = rb2[bi] - pdist[pb + x];
                    int a = k >= 1 ? 256 : k <= -1 ? 0 : (int)((k + 1) / 2 * 256);   // 안쪽 = 사진
                    int g = shadeT[bi], i = o + x * 4, j = x * 4;
                    row[j] = (byte)(g + (((src[i] - g) * a) >> 8));
                    row[j + 1] = (byte)(g + (((src[i + 1] - g) * a) >> 8));
                    row[j + 2] = (byte)(g + 4 + (((src[i + 2] - g - 4) * a) >> 8));
                    row[j + 3] = 255;
                }
                Marshal.Copy(row, 0, Row(dst, stride, y), rb);
                return row;
            }, row => { });
        }

        // ---------------- 게임 화면 전환 (네모 블록 소용돌이) ----------------
        void BuildSpiral()
        {
            spCell = Math.Max(4, Math.Max(W, H) / 16);
            spCols = (W + spCell - 1) / spCell; spRows = (H + spCell - 1) / spCell;
            spiralOrder = new int[spCols * spRows];
            int top = 0, bottom = spRows - 1, left = 0, right = spCols - 1, k = 0;
            while (top <= bottom && left <= right)
            {
                for (int x = left; x <= right; x++) spiralOrder[top * spCols + x] = k++;
                for (int y = top + 1; y <= bottom; y++) spiralOrder[y * spCols + right] = k++;
                if (top < bottom) for (int x = right - 1; x >= left; x--) spiralOrder[bottom * spCols + x] = k++;
                if (left < right) for (int y = bottom - 1; y > top; y--) spiralOrder[y * spCols + left] = k++;
                top++; bottom--; left++; right--;
            }
        }

        void Spiral(double e, IntPtr dst, int stride)
        {
            int N = spiralOrder.Length;
            bool first = e < 0.5;
            double p = first ? e / 0.5 : (e - 0.5) / 0.5;
            double fill = p * N;                 // 앞 절반: 바깥부터 채움 / 뒤 절반: 가운데부터 열림
            byte[] src = first ? f : n;
            bool ccw = Dir == "CCW";   // 반시계: 좌우를 뒤집은 순서
            int rb = W * 4;
            Parallel.For(0, H, () => new byte[rb], (y, s, row) =>
            {
                int o = y * rb, cy = y / spCell, yIn = y - cy * spCell;
                for (int x = 0; x < W; x++)
                {
                    int cxi = x / spCell, ord = spiralOrder[cy * spCols + (ccw ? spCols - 1 - cxi : cxi)];
                    bool dark;
                    if (first)
                    {
                        // 채워지는 중인 칸은 가운데서부터 커지는 네모
                        double part = fill - ord;
                        if (part >= 1) dark = true;
                        else if (part <= 0) dark = false;
                        else
                        {
                            int xIn = x - cxi * spCell, h2 = (int)(spCell * part / 2);
                            dark = Math.Abs(xIn - spCell / 2) <= h2 && Math.Abs(yIn - spCell / 2) <= h2;
                        }
                    }
                    else
                    {
                        double part = fill - (N - 1 - ord);
                        if (part >= 1) dark = false;
                        else if (part <= 0) dark = true;
                        else
                        {
                            int xIn = x - cxi * spCell, h2 = (int)(spCell * (1 - part) / 2);
                            dark = Math.Abs(xIn - spCell / 2) <= h2 && Math.Abs(yIn - spCell / 2) <= h2;
                        }
                    }
                    int i = o + x * 4, j = x * 4;
                    if (dark) { row[j] = 8; row[j + 1] = 4; row[j + 2] = 4; }
                    else { row[j] = src[i]; row[j + 1] = src[i + 1]; row[j + 2] = src[i + 2]; }
                    row[j + 3] = 255;
                }
                Marshal.Copy(row, 0, Row(dst, stride, y), rb);
                return row;
            }, row => { });
        }

        // ---------------- 소용돌이 ----------------
        void Vortex(double e, IntPtr dst, int stride)
        {
            bool first = e < 0.5;
            double p = first ? e / 0.5 : (1 - e) / 0.5;   // 0 → 1 → 0
            byte[] src = first ? f : n;
            double scale = 1 + 3.5 * p * p;               // 가운데로 빨려 들어감
            // 6.9.9: 가운데에서 거리마다 돌아간 각도의 cos·sin. 자리를 돌려서 찾음
            //  (예전엔 각도를 4096칸으로 나눠 찾아서 시작·끝 장면이 원래 사진과 다르고 자글자글했음)
            float[] tc = new float[pmax + 1], ts = new float[pmax + 1];
            double turn = Dir == "CW" ? -1 : 1;   // 기본은 반시계로 빨려 들어감
            for (int d = 0; d <= pmax; d++)
            {
                double q = 1 - (double)d / pmax, a = turn * p * p * 5 * Math.PI * q * q;
                tc[d] = (float)Math.Cos(a); ts[d] = (float)Math.Sin(a);
            }
            int dim = (int)(p * 140);
            double cx = W / 2.0, cy = H / 2.0;
            int rb = W * 4;
            Parallel.For(0, H, () => new byte[rb], (y, s, row) =>
            {
                int pb = y * W;
                double v = y + 0.5 - cy;
                for (int x = 0; x < W; x++)
                {
                    int d = pdist[pb + x], t = Math.Min(pmax, d);
                    double u = x + 0.5 - cx;
                    double sx = cx + (u * tc[t] - v * ts[t]) * scale, sy = cy + (u * ts[t] + v * tc[t]) * scale;
                    int j = x * 4;
                    if (sx < 0 || sy < 0 || sx >= W || sy >= H) { row[j] = 6; row[j + 1] = 2; row[j + 2] = 8; }
                    else
                    {
                        int i = ((int)sy * W + (int)sx) * 4;
                        int k = 256 - dim * d / Math.Max(1, pmax);   // 바깥쪽이 더 어둡게
                        row[j] = (byte)((src[i] * k) >> 8); row[j + 1] = (byte)((src[i + 1] * k) >> 8); row[j + 2] = (byte)((src[i + 2] * k) >> 8);
                    }
                    row[j + 3] = 255;
                }
                Marshal.Copy(row, 0, Row(dst, stride, y), rb);
                return row;
            }, row => { });
        }

        // ---------------- 잉크 번짐 ----------------
        void Ink(double e, IntPtr dst, int stride)
        {
            const float band = 0.06f, rim = 0.05f;
            float front = (float)(e * (1 + band + rim)) - rim;   // 이 값보다 작은 곳은 번짐이 지나감
            int rb = W * 4;
            float[] nz = noiseMap;
            Parallel.For(0, H, () => new byte[rb], (y, s, row) =>
            {
                int o = y * rb, pb = y * W;
                for (int x = 0; x < W; x++)
                {
                    float d = nz[pb + x] - front;      // 음수 = 번진 곳
                    int a = d <= -band ? 256 : d >= 0 ? 0 : (int)(-d / band * 256);
                    int ink = d >= 0 && d < rim ? (int)((1 - d / rim) * 150) : (d < 0 && d > -band ? (int)((1 + d / band) * 150) : 0);
                    int i = o + x * 4, j = x * 4;
                    for (int c = 0; c < 3; c++)
                    {
                        int v = f[i + c] + (((n[i + c] - f[i + c]) * a) >> 8);
                        int tint = c == 0 ? 60 : c == 1 ? 25 : 20;   // 짙은 남색 잉크 (B,G,R)
                        v += ((tint - v) * ink) >> 8;
                        row[j + c] = (byte)Clamp255(v);
                    }
                    row[j + 3] = 255;
                }
                Marshal.Copy(row, 0, Row(dst, stride, y), rb);
                return row;
            }, row => { });
        }

        // ---------------- 불타는 종이 ----------------
        void Burn(double e, IntPtr dst, int stride)
        {
            const float fire = 0.035f, ch = 0.05f;
            float front = (float)(e * (1 + fire + ch)) - ch;
            int rb = W * 4;
            float[] nz = noiseMap;
            Parallel.For(0, H, () => new byte[rb], (y, s, row) =>
            {
                int o = y * rb, pb = y * W;
                for (int x = 0; x < W; x++)
                {
                    float d = nz[pb + x] - front;
                    int i = o + x * 4, j = x * 4;
                    if (d < -fire)
                    {
                        row[j] = n[i]; row[j + 1] = n[i + 1]; row[j + 2] = n[i + 2];
                    }
                    else if (d < 0)
                    {
                        // 불꽃: 앞쪽 끝은 밝은 노랑 → 주황 → 새 사진
                        float k = -d / fire;   // 0 = 불의 앞, 1 = 다 탐
                        int fb2, fg, fr;
                        if (k < 0.5f) { float q = k / 0.5f; fr = 255; fg = (int)(235 - 130 * q); fb2 = (int)(140 - 120 * q); }
                        else
                        {
                            float q = (k - 0.5f) / 0.5f;
                            fr = (int)(255 + (n[i + 2] - 255) * q); fg = (int)(105 + (n[i + 1] - 105) * q); fb2 = (int)(20 + (n[i] - 20) * q);
                        }
                        row[j] = (byte)Clamp255(fb2); row[j + 1] = (byte)Clamp255(fg); row[j + 2] = (byte)Clamp255(fr);
                    }
                    else if (d < ch)
                    {
                        // 그을린 테두리: 불에 가까울수록 검은 갈색
                        int k = (int)(d / ch * 256);
                        int br = 30, bg2 = 18, bb = 10;
                        row[j] = (byte)(bb + (((f[i] - bb) * k) >> 8));
                        row[j + 1] = (byte)(bg2 + (((f[i + 1] - bg2) * k) >> 8));
                        row[j + 2] = (byte)(br + (((f[i + 2] - br) * k) >> 8));
                    }
                    else { row[j] = f[i]; row[j + 1] = f[i + 1]; row[j + 2] = f[i + 2]; }
                    row[j + 3] = 255;
                }
                Marshal.Copy(row, 0, Row(dst, stride, y), rb);
                return row;
            }, row => { });
        }

        // ---------------- 유리 깨짐 ----------------
        void BuildShatter(Random r)
        {
            shQ = Math.Max(1, (int)Math.Round(Math.Min(W, H) / 360.0));
            shW = (W + shQ - 1) / shQ; shH = (H + shQ - 1) / shQ;
            double ox, oy;
            Origin(r, true, out ox, out oy);
            impX = W * ox; impY = H * oy;
            int count = 72;
            double[] sx = new double[count], sy = new double[count];
            for (int k = 0; k < count; k++)
            {
                if (k < count * 0.4)
                {
                    // 부딪힌 곳 가까이는 잘게
                    double ang = r.NextDouble() * 2 * Math.PI, rr = Math.Abs(NextGauss(r)) * Math.Min(W, H) * 0.12;
                    sx[k] = impX + Math.Cos(ang) * rr; sy[k] = impY + Math.Sin(ang) * rr;
                }
                else { sx[k] = r.NextDouble() * W; sy[k] = r.NextDouble() * H; }
            }
            shardOf = new byte[shW * shH];
            Parallel.For(0, shH, y =>
            {
                double py = (y + 0.5) * shQ;
                for (int x = 0; x < shW; x++)
                {
                    double px = (x + 0.5) * shQ, best = double.MaxValue; int bi = 0;
                    for (int k = 0; k < count; k++)
                    {
                        double dd = (px - sx[k]) * (px - sx[k]) + (py - sy[k]) * (py - sy[k]);
                        if (dd < best) { best = dd; bi = k; }
                    }
                    shardOf[y * shW + x] = (byte)bi;
                }
            });
            shEdge = new bool[shW * shH];
            for (int y = 0; y < shH; y++)
                for (int x = 0; x < shW; x++)
                {
                    int v = shardOf[y * shW + x];
                    shEdge[y * shW + x] = (x + 1 < shW && shardOf[y * shW + x + 1] != v) || (y + 1 < shH && shardOf[(y + 1) * shW + x] != v);
                }
            shards = new Shard[count];
            double maxD = Math.Sqrt(W * W + H * H);
            for (int k = 0; k < count; k++) shards[k] = new Shard { X0 = int.MaxValue, Y0 = int.MaxValue, X1 = -1, Y1 = -1 };
            long[] sumX = new long[count], sumY = new long[count], cnt = new long[count];
            for (int y = 0; y < shH; y++)
                for (int x = 0; x < shW; x++)
                {
                    int k = shardOf[y * shW + x];
                    Shard s = shards[k];
                    if (x < s.X0) s.X0 = x; if (x > s.X1) s.X1 = x; if (y < s.Y0) s.Y0 = y; if (y > s.Y1) s.Y1 = y;
                    sumX[k] += x; sumY[k] += y; cnt[k]++;
                }
            for (int k = 0; k < count; k++)
            {
                Shard s = shards[k];
                if (cnt[k] == 0) { s.X1 = -1; continue; }
                s.Cx = (sumX[k] / (double)cnt[k] + 0.5) * shQ; s.Cy = (sumY[k] / (double)cnt[k] + 0.5) * shQ;
                double dist = Math.Sqrt((s.Cx - impX) * (s.Cx - impX) + (s.Cy - impY) * (s.Cy - impY));
                s.Delay = dist / maxD * 0.32 + r.NextDouble() * 0.05;
                s.Dir = (s.Cx - impX) / W * 0.6 + (r.NextDouble() - 0.5) * 0.1;
            }
        }

        static double NextGauss(Random r)
        {
            double u1 = 1 - r.NextDouble(), u2 = r.NextDouble();
            return Math.Sqrt(-2 * Math.Log(u1)) * Math.Cos(2 * Math.PI * u2);
        }

        void Shatter(double e, IntPtr dst, int stride)
        {
            byte[] buf = fb;
            int rb = W * 4;
            double crackT = 0.2;
            if (e < crackT)
            {
                // 금이 가는 중: 부딪힌 곳에서부터 퍼지는 금
                double reach = e / crackT * Math.Sqrt(W * W + H * H) * 0.9;
                double reach2 = reach * reach;
                Parallel.For(0, H, y =>
                {
                    int o = y * rb, ly = Math.Min(shH - 1, y / shQ);
                    for (int x = 0; x < W; x++)
                    {
                        int i = o + x * 4;
                        bool crack = shEdge[ly * shW + Math.Min(shW - 1, x / shQ)] &&
                                     (x - impX) * (x - impX) + (y - impY) * (y - impY) < reach2;
                        if (crack) { buf[i] = (byte)(f[i] + ((255 - f[i]) * 190 >> 8)); buf[i + 1] = (byte)(f[i + 1] + ((255 - f[i + 1]) * 190 >> 8)); buf[i + 2] = (byte)(f[i + 2] + ((255 - f[i + 2]) * 190 >> 8)); }
                        else { buf[i] = f[i]; buf[i + 1] = f[i + 1]; buf[i + 2] = f[i + 2]; }
                        buf[i + 3] = 255;
                    }
                });
                Flush(buf, dst, stride);
                return;
            }
            Array.Copy(n, buf, n.Length);   // 뒤에 있던 새 사진
            Parallel.For(0, shards.Length, k =>
            {
                Shard s = shards[k];
                if (s.X1 < 0) return;
                double t = (e - crackT - s.Delay) / 0.55;
                if (t >= 1) return;
                if (t < 0) t = 0;
                double dy = t * t * H * 1.35, dx = s.Dir * t * W * 0.35;
                double sc = 1 - 0.3 * t;                 // 떨어지며 살짝 기울어 작아 보임
                int fade = t > 0.65 ? (int)((1 - (t - 0.65) / 0.35) * 256) : 256;
                int xs = s.X0 * shQ, xe = Math.Min(W, (s.X1 + 1) * shQ), ys = s.Y0 * shQ, ye = Math.Min(H, (s.Y1 + 1) * shQ);
                for (int y = ys; y < ye; y++)
                {
                    int ly = y / shQ;
                    int ty = (int)(s.Cy + (y - s.Cy) * sc + dy);
                    if (ty < 0 || ty >= H) continue;
                    for (int x = xs; x < xe; x++)
                    {
                        int lx = x / shQ;
                        if (shardOf[ly * shW + lx] != k) continue;
                        int tx = (int)(s.Cx + (x - s.Cx) * sc + dx);
                        if (tx < 0 || tx >= W) continue;
                        int si = (y * W + x) * 4, di = (ty * W + tx) * 4;
                        bool edge = shEdge[ly * shW + lx];
                        for (int c = 0; c < 3; c++)
                        {
                            int v = f[si + c];
                            if (edge) v += (255 - v) * 170 >> 8;
                            else v += (255 - v) * 18 >> 8;   // 유리 느낌으로 아주 살짝 밝게
                            buf[di + c] = (byte)(buf[di + c] + (((v - buf[di + c]) * fade) >> 8));
                        }
                    }
                }
            });
            Flush(buf, dst, stride);
        }

        // ---------------- 가루로 흩어지기 ----------------
        void BuildDust(Random r)
        {
            dBs = Math.Max(2, (int)Math.Round(Math.Min(W, H) / 180.0));
            dCols = (W + dBs - 1) / dBs; dRows = (H + dBs - 1) / dBs;
            int nCells = dCols * dRows;
            float[] nz = ValueNoise(r, Math.Min(W, H) / 4.0, 4);
            dStart = new float[nCells]; dVx = new float[nCells]; dVy = new float[nCells]; dPhase = new float[nCells];
            dColor = new byte[nCells * 3];
            int msx, msy;
            MoveVec(out msx, out msy);
            for (int cy = 0; cy < dRows; cy++)
                for (int cx = 0; cx < dCols; cx++)
                {
                    int k = cy * dCols + cx;
                    int px = Math.Min(W - 1, cx * dBs + dBs / 2), py = Math.Min(H - 1, cy * dBs + dBs / 2);
                    float v = nz[py * W + px];
                    // 바람 반대쪽부터 얼룩지게 부서지고, 바람 쪽으로 날아감 (대각선도)
                    double along = ((msx > 0 ? px : msx < 0 ? W - 1 - px : 0) / (double)W + (msy > 0 ? py : msy < 0 ? H - 1 - py : 0) / (double)H) / (Math.Abs(msx) + Math.Abs(msy));
                    dStart[k] = (float)(0.55 * (0.55 * v + 0.45 * along));
                    dVx[k] = (float)(msx != 0 ? msx * (0.12 + r.NextDouble() * 0.25) * W : (r.NextDouble() - 0.5) * 0.08 * W);
                    dVy[k] = (float)(msy != 0 ? msy * (0.10 + r.NextDouble() * 0.22) * H : -(0.03 + r.NextDouble() * 0.12) * H);
                    dPhase[k] = (float)(r.NextDouble() * Math.PI * 2);
                    int si = (py * W + px) * 4;
                    dColor[k * 3] = f[si]; dColor[k * 3 + 1] = f[si + 1]; dColor[k * 3 + 2] = f[si + 2];
                }
        }

        void Dust(double e, IntPtr dst, int stride)
        {
            byte[] buf = fb;
            int rb = W * 4;
            const float life = 0.45f;
            float fe = (float)e;
            // 아직 안 흩어진 곳은 이전 사진, 흩어진 곳은 새 사진
            Parallel.For(0, H, y =>
            {
                int o = y * rb, cy = y / dBs;
                for (int x = 0; x < W; x++)
                {
                    int i = o + x * 4;
                    byte[] src = dStart[cy * dCols + x / dBs] > fe ? f : n;
                    buf[i] = src[i]; buf[i + 1] = src[i + 1]; buf[i + 2] = src[i + 2]; buf[i + 3] = 255;
                }
            });
            // 날아가는 가루
            Parallel.For(0, dRows, cy =>
            {
                for (int cx = 0; cx < dCols; cx++)
                {
                    int k = cy * dCols + cx;
                    float t = (fe - dStart[k]) / life;
                    if (t <= 0 || t >= 1) continue;
                    double px = cx * dBs + dVx[k] * t + Math.Sin(dPhase[k] + t * 9) * dBs * 1.5;
                    double py = cy * dBs + dVy[k] * t + t * t * H * 0.04;
                    int size = Math.Max(1, (int)(dBs * (1 - 0.65 * t)));
                    int m = (int)(Math.Pow(1 - t, 1.3) * 240);
                    int x0 = (int)px, y0 = (int)py;
                    for (int y = Math.Max(0, y0); y < Math.Min(H, y0 + size); y++)
                        for (int x = Math.Max(0, x0); x < Math.Min(W, x0 + size); x++)
                        {
                            int i = (y * W + x) * 4;
                            buf[i] = (byte)(buf[i] + (((dColor[k * 3] - buf[i]) * m) >> 8));
                            buf[i + 1] = (byte)(buf[i + 1] + (((dColor[k * 3 + 1] - buf[i + 1]) * m) >> 8));
                            buf[i + 2] = (byte)(buf[i + 2] + (((dColor[k * 3 + 2] - buf[i + 2]) * m) >> 8));
                        }
                }
            });
            Flush(buf, dst, stride);
        }

        // ---------------- 눈 내리기 / 별똥별 / 색종이 ----------------
        void BuildBits(Random r, int count, string kind)
        {
            bits2 = new Bit[count];
            int[][] confetti = { new[] { 235, 64, 52 }, new[] { 250, 200, 40 }, new[] { 70, 190, 90 }, new[] { 60, 130, 240 },
                                 new[] { 240, 100, 180 }, new[] { 150, 90, 230 }, new[] { 255, 140, 40 } };
            for (int i = 0; i < count; i++)
            {
                Bit b = new Bit();
                b.Phase = r.NextDouble() * Math.PI * 2;
                b.Freq = 1 + r.NextDouble() * 2.5;
                if (kind == "Snow")
                {
                    b.Size = H * (0.0025 + r.NextDouble() * r.NextDouble() * 0.006);
                    b.X0 = r.NextDouble() * 1.1 - 0.05; b.Y0 = -0.05 - r.NextDouble() * 0.1;
                    b.Vx = (r.NextDouble() - 0.3) * 0.12; b.Vy = 0.6 + b.Size / H * 60;   // 큰 눈송이가 조금 더 빨리
                    b.Sway = 0.008 + r.NextDouble() * 0.02;
                    b.T0 = -0.6 + r.NextDouble() * 1.2; b.Life = 0.75 + r.NextDouble() * 0.3;
                    b.R = 255; b.G = 255; b.B = 255;
                }
                else if (kind == "Stars")
                {
                    b.Size = H * (0.0022 + r.NextDouble() * 0.0025);
                    b.X0 = 0.35 + r.NextDouble() * 0.85; b.Y0 = -0.1 + r.NextDouble() * 0.45;
                    double sp = 0.9 + r.NextDouble() * 0.6;
                    b.Vx = -sp * 0.75; b.Vy = sp * 0.42;
                    b.T0 = -0.05 + r.NextDouble() * 0.75; b.Life = 0.22 + r.NextDouble() * 0.12;
                    b.R = 255; b.G = 245; b.B = 205;
                }
                else
                {
                    b.Size = H * (0.011 + r.NextDouble() * 0.008);
                    b.X0 = r.NextDouble() * 1.1 - 0.05; b.Y0 = -0.06 - r.NextDouble() * 0.08;
                    b.Vx = (r.NextDouble() - 0.5) * 0.25; b.Vy = 1.0 + r.NextDouble() * 0.5;
                    b.Sway = 0.01 + r.NextDouble() * 0.03;
                    b.Rot = r.NextDouble() * Math.PI; b.Spin = (r.NextDouble() - 0.5) * 14;
                    b.T0 = -0.45 + r.NextDouble() * 0.95; b.Life = 0.55 + r.NextDouble() * 0.2;
                    int[] c = confetti[r.Next(confetti.Length)];
                    b.R = c[0]; b.G = c[1]; b.B = c[2];
                }
                bits2[i] = b;
            }
        }

        void Bits(double e, IntPtr dst, int stride)
        {
            byte[] buf = fb;
            FadeInto(buf, Smooth((e - 0.15) / 0.7));
            double env = Math.Min(1.0, Math.Min(e * 7, (1 - e) * 7));
            int wind = Effect == "Stars" ? 0 : WindSign();
            if (Effect == "Stars")
            {
                // 밤하늘 느낌으로 가운데쯤 살짝 어둡게
                int dark = (int)(Math.Sin(Math.PI * e) * 55);
                Parallel.For(0, H, y => { for (int i = y * W * 4; i < (y + 1) * W * 4; i++) buf[i] = (byte)(buf[i] - ((buf[i] * dark) >> 8)); });
            }
            foreach (Bit b in bits2)
            {
                double u = (e - b.T0) / b.Life;
                if (u < 0 || u > 1) continue;
                if (Effect == "Snow")
                {
                    double x = (b.X0 + b.Vx * u + wind * (u - 0.5) * 0.4 + Math.Sin(b.Phase + u * b.Freq * Math.PI * 2) * b.Sway) * W, y = (b.Y0 + b.Vy * u) * H;
                    BlendDisc(buf, x, y, b.Size, 255, 255, 255, env * 0.92);
                }
                else if (Effect == "Stars")
                {
                    double x = (b.X0 + b.Vx * u) * W, y = (b.Y0 + b.Vy * u) * H;
                    double a = Math.Sin(Math.PI * u);   // 나타났다 사라짐
                    double len = H * 0.22, dxu = -b.Vx, dyu = -b.Vy, l = Math.Sqrt(dxu * dxu + dyu * dyu);
                    if (Dir == "Right") { x = W - x; dxu = -dxu; }   // ↘ 오른쪽 아래로 (좌우를 뒤집음)
                    dxu /= l; dyu /= l;
                    int steps = 26;
                    for (int s = steps; s >= 0; s--)
                    {
                        double q = s / (double)steps;
                        AddGlow(buf, x + dxu * len * q, y + dyu * len * q, b.Size * (1 - q * 0.75), b.R, b.G, b.B, a * env * (1 - q) * 0.55);
                    }
                    AddGlow(buf, x, y, b.Size * 2.2, 255, 255, 255, a * env * 0.9);
                }
                else
                {
                    double x = (b.X0 + b.Vx * u + wind * (u - 0.5) * 0.45 + Math.Sin(b.Phase + u * b.Freq * Math.PI * 2) * b.Sway) * W, y = (b.Y0 + b.Vy * u) * H;
                    double flutter = Math.Abs(Math.Cos(b.Phase + u * b.Freq * 6));
                    int lit = (int)(160 + 96 * flutter);   // 뒤집히며 빛을 받음
                    BlendRect(buf, x, y, b.Size * (0.25 + 0.75 * flutter), b.Size * 1.8, b.Rot + u * b.Spin,
                              b.R * lit >> 8, b.G * lit >> 8, b.B * lit >> 8, env);
                }
            }
            Flush(buf, dst, stride);
        }

        // ---------------- 폭죽 ----------------
        void BuildFireworks(Random r)
        {
            int[][] cols = { new[] { 255, 215, 90 }, new[] { 255, 90, 160 }, new[] { 90, 220, 255 }, new[] { 140, 255, 120 }, new[] { 200, 130, 255 }, new[] { 255, 140, 60 } };
            int count = 8;
            bursts = new Burst[count];
            for (int i = 0; i < count; i++)
            {
                Burst b = new Burst();
                b.X = W * (0.12 + r.NextDouble() * 0.76); b.Y = H * (0.12 + r.NextDouble() * 0.45);
                b.T0 = 0.03 + i * 0.085 + r.NextDouble() * 0.04;
                b.Speed = H * (0.24 + r.NextDouble() * 0.12);
                int[] c = cols[r.Next(cols.Length)];
                b.R = c[0]; b.G = c[1]; b.B = c[2];
                int sparks = 70;
                b.Ang = new double[sparks];
                b.Sp = new double[sparks];
                for (int k = 0; k < sparks; k++)
                {
                    b.Ang[k] = k * 2 * Math.PI / sparks + (r.NextDouble() - 0.5) * 0.25;
                    b.Sp[k] = 0.45 + r.NextDouble() * 0.55;   // 빠른 불꽃·느린 불꽃이 섞여 속이 찬 꽃 모양
                }
                bursts[i] = b;
            }
        }

        void Fireworks(double e, IntPtr dst, int stride)
        {
            byte[] buf = fb;
            FadeInto(buf, Smooth((e - 0.15) / 0.7));
            double life = 0.32;
            double rad = Math.Max(1.5, H / 330.0);
            foreach (Burst b in bursts)
            {
                double s = (e - b.T0) / life;
                if (s < 0 || s > 1) continue;
                if (s < 0.18) AddGlow(buf, b.X, b.Y, H / 14.0, b.R, b.G, b.B, (1 - s / 0.18) * 0.35);   // 터지는 순간 번쩍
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
                        AddGlow(buf, x, y, rad * (1 - tr * 0.18), b.R, b.G, b.B, a);
                    }
                }
            }
            Flush(buf, dst, stride);
        }
            // ---------------- 지폐 (인터넷 방송 후원처럼 돈이 쏟아짐) ----------------
        //  시작할 때 아래 가운데서 지폐가 분수처럼 튀어 오르고, 위에서는 계속 지폐 비가 내림. 그동안 사진이 바뀜
        void BuildBills(Random r)
        {
            texW = Math.Max(40, (int)(H * 0.13));
            texH = Math.Max(20, (int)(texW * 0.47));
            noteTex = new byte[][] { MakeNote(0), MakeNote(1) };
            int count = 110;
            notes = new MoneyNote[count];
            for (int i = 0; i < count; i++)
            {
                MoneyNote b = new MoneyNote();
                b.Fountain = i < count * 0.35;
                b.Kind = r.NextDouble() < 0.7 ? 0 : 1;   // 만원 70% / 오만원 30%
                b.Scale = 0.8 + r.NextDouble() * 0.45;
                b.Phase = r.NextDouble() * Math.PI * 2;
                b.Freq = 1 + r.NextDouble() * 2;
                b.Rot = r.NextDouble() * Math.PI * 2;
                b.Spin = (r.NextDouble() - 0.5) * 7;
                b.Flip = r.NextDouble() * Math.PI * 2;
                b.FlipSpeed = 5 + r.NextDouble() * 9;
                if (b.Fountain)
                {
                    b.X0 = 0.5 + (r.NextDouble() - 0.5) * 0.08; b.Y0 = 1.12;
                    double ang = -Math.PI / 2 + (r.NextDouble() - 0.5) * 1.3;   // 위쪽으로 부채꼴
                    double sp = 1.7 + r.NextDouble() * 0.7;
                    b.Vx = Math.Cos(ang) * sp * 0.55; b.Vy = Math.Sin(ang) * sp;
                    b.T0 = r.NextDouble() * 0.16; b.Life = 0.62 + r.NextDouble() * 0.2;
                }
                else
                {
                    b.X0 = r.NextDouble() * 1.1 - 0.05; b.Y0 = -0.12 - r.NextDouble() * 0.1;
                    b.Vx = (r.NextDouble() - 0.5) * 0.2; b.Vy = 1.15 + r.NextDouble() * 0.45;
                    b.Sway = 0.015 + r.NextDouble() * 0.035;
                    b.T0 = -0.25 + r.NextDouble() * 0.8; b.Life = 0.5 + r.NextDouble() * 0.2;
                }
                notes[i] = b;
            }
        }

        // 지폐 그림 한 장 (BGRA). kind 0 = 초록 만원, 1 = 노랑 오만원
        byte[] MakeNote(int kind)
        {
            using (Bitmap bmp = new Bitmap(texW, texH, PixelFormat.Format32bppArgb))
            {
                using (Graphics g = Graphics.FromImage(bmp))
                {
                    g.SmoothingMode = SmoothingMode.AntiAlias;
                    g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.AntiAlias;
                    Color paper = kind == 0 ? Color.FromArgb(150, 196, 140) : Color.FromArgb(236, 200, 112);
                    Color ink = kind == 0 ? Color.FromArgb(40, 95, 60) : Color.FromArgb(150, 92, 30);
                    Color light = kind == 0 ? Color.FromArgb(196, 226, 186) : Color.FromArgb(250, 228, 168);
                    g.Clear(paper);
                    float m = texH * 0.07f;
                    using (Pen p = new Pen(ink, Math.Max(1f, texH * 0.035f)))
                        g.DrawRectangle(p, m, m, texW - 2 * m, texH - 2 * m);
                    using (Pen p = new Pen(Color.FromArgb(120, ink), Math.Max(1f, texH * 0.015f)))
                        g.DrawRectangle(p, m * 2, m * 2, texW - 4 * m, texH - 4 * m);
                    // 오른쪽: 인물 자리 (밝은 타원 + 실루엣)
                    float ow = texH * 0.62f, ox = texW - m * 3 - ow, oy = (texH - ow) / 2;
                    using (SolidBrush b = new SolidBrush(light)) g.FillEllipse(b, ox, oy, ow, ow);
                    using (SolidBrush b = new SolidBrush(Color.FromArgb(150, ink)))
                    {
                        g.FillEllipse(b, ox + ow * 0.33f, oy + ow * 0.18f, ow * 0.34f, ow * 0.38f);
                        g.FillPie(b, ox + ow * 0.18f, oy + ow * 0.55f, ow * 0.64f, ow * 0.7f, 180, 180);
                    }
                    // 왼쪽: 금액
                    string amount = kind == 0 ? "10000" : "50000";
                    using (Font fnt = new Font(FontFamily.GenericSansSerif, Math.Max(6f, texH * 0.26f), FontStyle.Bold, GraphicsUnit.Pixel))
                    using (SolidBrush b = new SolidBrush(ink))
                    {
                        g.DrawString(amount, fnt, b, m * 2.6f, m * 2.2f);
                        g.DrawString("₩", fnt, b, m * 2.6f, texH - m * 2.4f - texH * 0.3f);
                    }
                    // 가운데 무늬
                    using (Pen p = new Pen(Color.FromArgb(90, ink), Math.Max(1f, texH * 0.012f)))
                        for (int k = 0; k < 5; k++)
                        {
                            float cx = texW * 0.47f, cy = texH * 0.5f, rr = texH * (0.08f + k * 0.045f);
                            g.DrawEllipse(p, cx - rr, cy - rr, rr * 2, rr * 2);
                        }
                }
                BitmapData d = bmp.LockBits(new Rectangle(0, 0, texW, texH), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
                try
                {
                    byte[] px = new byte[texW * texH * 4];
                    for (int y = 0; y < texH; y++)
                        Marshal.Copy(new IntPtr(d.Scan0.ToInt64() + (long)y * d.Stride), px, y * texW * 4, texW * 4);
                    return px;
                }
                finally { bmp.UnlockBits(d); }
            }
        }

        // 6.9.9: 시작·끝에 서서히 (예전엔 첫 장면부터 떨어지던 지폐가 떠 있었음 — 모니터끼리 이어서 흐를 때 차례를 기다리는 모니터에 멈춘 지폐가 보임)
        static double BillEnv(double e) { return Math.Min(1.0, Math.Min(e * 12, (1 - e) * 8)); }

        void Bills(double e, IntPtr dst, int stride)
        {
            byte[] buf = fb;
            FadeInto(buf, Smooth((e - 0.15) / 0.7));
            double env = BillEnv(e);
            Parallel.ForEach(notes, b =>
            {
                double u = (e - b.T0) / b.Life;
                if (u < 0 || u > 1) return;
                double x, y;
                if (b.Fountain)
                {
                    x = (b.X0 + b.Vx * u + WindSign() * u * 0.2) * W;
                    y = (b.Y0 + b.Vy * u + 2.6 * u * u) * H;   // 위로 솟았다가 떨어짐
                }
                else
                {
                    x = (b.X0 + b.Vx * u + WindSign() * (u - 0.5) * 0.4 + Math.Sin(b.Phase + u * b.Freq * Math.PI * 2) * b.Sway) * W;
                    y = (b.Y0 + b.Vy * u) * H;
                }
                double ang = b.Rot + u * b.Spin;
                double flip = Math.Cos(b.Flip + u * b.FlipSpeed);    // 팔랑팔랑 뒤집힘
                double a = Math.Min(1.0, u * 12) * env;
                DrawNote(buf, b.Kind, x, y, b.Scale, ang, flip, a);
            });
            Flush(buf, dst, stride);
        }

        void DrawNote(byte[] buf, int kind, double cx, double cy, double scale, double ang, double flip, double alpha)
        {
            double w = texW * scale, h = texH * scale;
            double fw = Math.Max(1.5, w * Math.Abs(flip));
            double ext = Math.Sqrt(fw * fw + h * h) / 2 + 1;
            int x0 = (int)(cx - ext), x1 = (int)(cx + ext) + 1, y0 = (int)(cy - ext), y1 = (int)(cy + ext) + 1;
            if (x1 < 0 || y1 < 0 || x0 >= W || y0 >= H) return;
            double c = Math.Cos(ang), s = Math.Sin(ang);
            byte[] tex = noteTex[kind];
            bool back = flip < 0;
            int lit = (int)((0.62 + 0.38 * Math.Abs(flip)) * (back ? 0.86 : 1.0) * 256);   // 옆으로 설수록 어둡게
            int am = (int)(alpha * 256);
            for (int y = Math.Max(0, y0); y < Math.Min(H, y1); y++)
                for (int x = Math.Max(0, x0); x < Math.Min(W, x1); x++)
                {
                    double dx = x + 0.5 - cx, dy = y + 0.5 - cy;
                    double uu = dx * c + dy * s, vv = -dx * s + dy * c;
                    if (Math.Abs(uu) > fw / 2 || Math.Abs(vv) > h / 2) continue;
                    double tu = uu / fw + 0.5; if (back) tu = 1 - tu;
                    int tx = Math.Min(texW - 1, (int)(tu * texW)), ty = Math.Min(texH - 1, (int)((vv / h + 0.5) * texH));
                    int ti = (ty * texW + tx) * 4, i = (y * W + x) * 4;
                    for (int k = 0; k < 3; k++)
                    {
                        int v = (tex[ti + k] * lit) >> 8;
                        buf[i + k] = (byte)(buf[i + k] + (((v - buf[i + k]) * am) >> 8));
                    }
                }
        }
    }
}
