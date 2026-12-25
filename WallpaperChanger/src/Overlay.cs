using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Drawing.Text;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;

namespace WallpaperChanger
{
    // ------------------------------------------------------------------
    // 바탕화면 꾸미기: 시계·날짜, 글귀, 입자(눈·꽃잎·반짝이·반딧불·비눗방울·단풍잎·비·별똥별·색종이)
    //  창 없이 동작하는 부품: 모니터 크기의 BGRA 그림 위에 그려 줌 (다른 프로그램에서도 그대로 씀)
    //  입자 위치는 시각만으로 정해짐 → 여러 곳(재생 창·전환 효과 창)에서 그려도 같은 자리
    //  6.9.6: 한 파일이던 것을 나눔 — 여기는 뼈대(필드·그리는 차례·섞기). 시계·글귀 OverlayDrawQuote · 글자 모양·강조 OverlayDrawFx ·
    //   글꼴·글자 자리 OverlayDrawText · 글자 그리기 OverlayDrawGlyph · 장식 OverlayDrawDeco · 설정 값 OverlaySpec · 글귀 글 QuoteText · 글꼴 폴더 OverlayFonts
    //   (OverlayForm·Overlay…Tab·OverlayMakers·OverlayLookUi·OverlayPreview 는 꾸미기 창)
    // ------------------------------------------------------------------
    // 미리 그려 둔 글귀 (바꿀 때 바로 갈아 끼움)
    // 글귀 칸 하나의 그림
    public class QuotePart
    {
        internal OverlayLayer.Sprite Sprite;
        internal OverlayLayer.TextLayout Layout;   // 줄마다 자리·너비
        internal List<Rectangle> Chars;            // 글자마다 그림 안 자리 (겹치지 않게 나눔. 한 글자씩 나타나기용)
        public string Text = "";                   // 파일에 적힌 그대로 (색 표시 포함)
        public string Plain = "";                  // 색 표시를 뺀 글
        public int PlainLength { get { return Plain.Length > 0 ? Plain.Length : Text.Length; } }
    }

    // 글귀 한 벌 (칸마다 그림. 칸 순서 = OverlaySpec.Quotes 순서, 빈 칸은 null)
    public class QuoteSprite
    {
        internal QuotePart[] Parts = new QuotePart[0];
        public string Text = "";   // 칸마다 글을 QuotePick.Sep 로 이어 붙인 것
    }

    public partial class OverlayLayer
    {
        public readonly int W, H;
        public readonly OverlaySpec Spec;
        static readonly Stopwatch clock = Stopwatch.StartNew();
        public static double Now { get { return clock.Elapsed.TotalMilliseconds; } }

        internal class Sprite { public int W, H; public byte[] Px; }   // 미리 곱한 BGRA
        internal class TextLayout { public int[] X, Y, Widths; public int Pad; }   // 그림 안에서 줄마다 왼쪽·위 자리와 너비

        // 글자 모양 (칠하기·테두리·빛·그림자) + 강조 효과
        internal class Look
        {
            public Color[] Fill = { Color.White };
            public float[] Stops;              // 색 자리 (null = 고르게)
            public bool Horizontal;            // 색이 옆으로 바뀜 (무지개)
            public Color Edge = Color.FromArgb(150, 0, 0, 0);
            public float EdgeW = 1f;           // 테두리 굵기 (기본 굵기의 배)
            public Color OuterEdge = Color.Empty;   // 바깥 어두운 테두리 (밝은 글씨용)
            public Color Glow = Color.Empty;   // 네온처럼 번지는 빛
            public float GlowSize = 1f;
            public int ShadowAlpha = 70;       // 0 = 그림자 없음
            public string Effect = "None";     // 움직임 (팩 강조는 바탕 움직임으로 풀어 둠)
            public double FxStrength = 1, FxSpeed = 1;   // 강조 세기·빠르기 (1 = 기본)
            public double FxPause = -1;                  // 쉬는 시간 ms (-1 = 기본)
            public Color FxColor1 = Color.Empty, FxColor2 = Color.Empty;
        }

        // 글귀 칸 하나의 상태 (지금 것·사라지는 것)
        class Slot
        {
            public int Index;
            public QuoteItem Item;
            public FontFamily Family;
            public Look Look;
            public float Px;
            public QuotePart Cur, Old;
            public double CurAt = -1e9, OldAt = -1e9;
            public double FxAt;   // 6.9.7: 지금 글귀로 바뀐 때 (다시 쓰기 강조가 처음부터 시작하게)
        }

        readonly object gate = new object();
        readonly double scale;           // 1080 세로 기준 배율
        readonly float textPx;           // 기본 글자 크기 (px, 크기 100%)
        readonly float clockPx;          // 시계 글자 크기
        readonly int margin;
        readonly FontFamily clockFamily;
        readonly Look clockLook;
        readonly Slot[] slots;           // OverlaySpec.Quotes 와 같은 순서

        // 시계
        Sprite clockSprite;
        string clockText;
        bool clockFailed;   // 6.9.7: 시계 글꼴로 그리지 못함 (기록은 한 번만)
        // 지금 글귀 한 벌
        QuoteSprite quote;

        // 마지막으로 그린 자리 (설정 창 미리보기에서 끌기용)
        public Rectangle ClockBox;
        public Rectangle[] QuoteBoxes = new Rectangle[0];

        // 움직이는 장식들 (그리는 순서 = 목록 순서)
        class DecoLayer
        {
            public string Kind = "None";
            public Particle[] Parts = new Particle[0];
            public Sprite[][] Sprites = new Sprite[0][];   // [종류][회전·크기 단계]
            public OverlayPacks.ParticleDef Pack;          // 꾸미기 팩 장식 (있으면)
            public double SpeedK = 1;                      // 빠르기 (시간을 그만큼 빨리 돌림)
            public double WindPx;                          // 바람 (초당 px, + 오른쪽)
            // 설정 창에서 값을 바꿨을 때 이어서 움직이게: 장식 시간 = TBase + (지금 - T0) × 빠르기, 바람 밀림도 같은 식
            public double T0, TBase, WBase;
            public int Tall;                               // 6.9.7: 그림 가운데 가장 큰 높이 (위아래 끝에서 다 숨은 뒤에 넘어가게)
            public string Key = "";                        // 종류 (같은 종류면 자리를 이어 감)
        }
        readonly List<DecoLayer> decos = new List<DecoLayer>();
        [ThreadStatic] static double windNow;   // 지금 그리는 장식의 바람 밀림 (px). 6.9.3: 스레드마다 따로 (전환 효과와 재생이 같은 꾸미기를 함께 그림)

        struct Particle
        {
            public float X0, Y0, Speed, Drift, Amp, Freq, Phase, Spin, Rot0, Period, Offset, Amp2, Freq2, Phase2;
            public int Variant;
        }

        // 다른 파일의 함수가 쓰는 것들 (6.9.6: 처음 값이 정해지는 차례가 바뀌지 않게 필드는 모두 이 파일에)
        static int[] rainbow;
        readonly Dictionary<string, int[]> flowTables = new Dictionary<string, int[]>();
        static FontFamily defaultFamily;
        static readonly Dictionary<string, FontFamily> families = new Dictionary<string, FontFamily>(StringComparer.OrdinalIgnoreCase);
        static FontFamily[] symbolFallbacks, textFallbacks;
        static readonly Dictionary<string, bool> drawCache = new Dictionary<string, bool>();
        static readonly double MeteorAngle = 28 * Math.PI / 180;   // 별똥별: 왼쪽 아래로 비스듬히

        public OverlayLayer(int width, int height, OverlaySpec spec)
        {
            W = Math.Max(1, width); H = Math.Max(1, height);
            Spec = (spec ?? new OverlaySpec()).Clone();
            Spec.Normalize();
            scale = Math.Max(0.35, Math.Min(3.0, Math.Min(W, H) / 1080.0));
            textPx = (float)(Math.Min(W, H) * 0.03);
            clockPx = textPx * Spec.ClockSize / 100f;
            margin = (int)Math.Round(Math.Min(W, H) * 0.035);
            clockFamily = FamilyOf(Spec.ClockFont);
            clockLook = MakeLook(Spec.ClockStyle, Spec.ClockColor1, Spec.ClockColor2, Spec.ClockEdge, Spec.ClockGlow, Spec.ClockGlowColor, Spec.ClockEffect);
            slots = new Slot[Spec.Quotes.Count];
            for (int i = 0; i < slots.Length; i++)
            {
                QuoteItem q = Spec.Quotes[i];
                Slot s = new Slot();
                s.Index = i; s.Item = q;
                s.Family = FamilyOf(q.Font);
                s.Px = textPx * 1.05f * q.Size / 100f;
                s.Look = q.SameLook ? clockLook : MakeLook(q.Style, q.Color1, q.Color2, q.Edge, q.Glow, q.GlowColor, q.Effect);
                slots[i] = s;
            }
            QuoteBoxes = new Rectangle[slots.Length];
            BuildParticles();
        }

        public string Note { get { return Spec.Describe(); } }

        // 화면 전환과 같이 나타나는 글귀 칸이 있는지 (전환 효과 창이 이전·새 그림에 그 칸을 넣어 둠)
        public bool SyncQuotes
        {
            get
            {
                foreach (Slot s in slots) if (s.Item.Shows && s.Item.Appear == "Sync") return true;
                return false;
            }
        }

        // 시간에 따라 바뀌는 게 있는지 (입자·글귀 나타나는 중·강조 효과) → 초당 30장, 아니면 1분에 한 번(시계)
        public bool Animating(double t)
        {
            if (decos.Count > 0) return true;
            if (Spec.Clock && clockLook.Effect != "None") return true;
            foreach (Slot s in slots)
            {
                QuotePart c = s.Cur;
                if (c != null && s.Look.Effect != "None") return true;
                if (c != null && t - s.CurAt < AppearMs(s, c) + 100) return true;
                if (s.Old != null && t - s.OldAt < FadeOutMs + 100) return true;
            }
            return false;
        }

        // 다음에 다시 그려야 할 때까지 (ms)
        public double NextChangeMs(double t)
        {
            if (Animating(t)) return 33;
            if (!Spec.Clock) return 60000;
            DateTime now = DateTime.Now;
            return Math.Max(50, 60000 - (now.Second * 1000 + now.Millisecond) + 20);
        }

        // ---------------- 그리기 ----------------
        // dst: 모니터 크기(W x H) BGRA, 한 줄 stride 바이트. 지금 화면 위에 꾸미기를 얹음. touched 에 그린 곳을 넣음(null 이면 안 넣음)
        public void Draw(IntPtr dst, int stride, double t, List<Rectangle> touched)
        {
            Draw(dst, stride, t, touched, true);
        }

        // quotes = false: "화면 전환과 같이" 칸은 빼고 (그 칸은 전환 효과가 그림 안에 넣어 그리는 중)
        public void Draw(IntPtr dst, int stride, double t, List<Rectangle> touched, bool quotes)
        {
            byte[] tmp = null;
            DrawParticles(dst, stride, t, touched, ref tmp);
            Rectangle clockBox = Rectangle.Empty;
            if (Spec.Clock)
            {
                Sprite s = ClockSprite();
                if (s != null)
                {
                    Point p = Place(Spec.ClockPos, s.W, s.H, Rectangle.Empty, Spec.ClockX, Spec.ClockY);
                    clockBox = new Rectangle(p.X, p.Y, s.W, s.H);
                    DrawLook(dst, stride, s, p.X, p.Y, clockLook, t, 1, touched, ref tmp, null, null);
                }
            }
            ClockBox = clockBox;
            QuotePart[] cur = new QuotePart[slots.Length], old = new QuotePart[slots.Length];
            double[] curAt = new double[slots.Length], oldAt = new double[slots.Length], fxAt = new double[slots.Length];
            lock (gate)
                for (int i = 0; i < slots.Length; i++) { cur[i] = slots[i].Cur; old[i] = slots[i].Old; curAt[i] = slots[i].CurAt; oldAt[i] = slots[i].OldAt; fxAt[i] = slots[i].FxAt; }
            Rectangle[] place = Placements(cur, clockBox);
            // 6.9.7: 사라지는 글귀는 바뀌기 전 자리 그대로 (예전엔 같은 자리의 앞 칸 줄 수가 바뀌면 사라지면서 한 번 튀었음)
            Rectangle[] placeOld = place;
            QuotePart[] before = null;
            for (int i = 0; i < slots.Length; i++)
                if (t - oldAt[i] < FadeOutMs) { if (before == null) before = (QuotePart[])cur.Clone(); before[i] = old[i]; }
            if (before != null) placeOld = Placements(before, clockBox);
            Rectangle[] boxes = new Rectangle[slots.Length];
            for (int i = 0; i < slots.Length; i++)
            {
                Slot sl = slots[i];
                if (!quotes && sl.Item.Appear == "Sync") { boxes[i] = place[i]; continue; }
                QuotePart oq = old[i], q = cur[i];
                if (oq != null && oq.Sprite != null && t - oldAt[i] < FadeOutMs)
                {
                    Point p = placeOld[i].Location;
                    int a = (int)(255 * (1 - (t - oldAt[i]) / FadeOutMs));
                    Blend(dst, stride, oq.Sprite, p.X, p.Y, a, -1, touched, ref tmp, null);
                }
                if (q == null || q.Sprite == null) continue;
                Point qp = place[i].Location;
                boxes[i] = place[i];
                // 이전 글귀가 거의 사라진 뒤 나타남. 6.9.7: 늦춘 만큼을 끝까지 그대로 (예전엔 0.9초 되는 순간 0.27초치를 건너뛰어 확 밝아졌음)
                double since = t - curAt[i] - (oq != null && oldAt[i] == curAt[i] ? FadeOutMs * 0.6 : 0);
                if (since <= 0) continue;
                if (since >= AppearMs(sl, q) - 300)   // 다 나타났으면 강조 효과와 같이
                {
                    // 6.9.7: 다시 쓰기는 글귀가 바뀐 때부터 셈 (예전엔 막 나타난 글귀가 바로 지워지기도 했음)
                    double ft = sl.Look.Effect == "Retype" ? t - fxAt[i] - (2 + i) * SaltMs : t;
                    DrawLook(dst, stride, q.Sprite, qp.X, qp.Y, sl.Look, ft, 2 + i, touched, ref tmp, q.Chars, q.Layout);
                }
                else DrawAppearing(dst, stride, sl, q, qp, since, touched, ref tmp);
            }
            QuoteBoxes = boxes;
        }

        // 그리다 난 오류 (6.9.7: 1분에 한 번만 적음. 예전엔 장면마다, 1초에 서른 줄씩 적었음)
        static double drawFailAt = -1e9;
        public static void DrawFailed(int monitorNo, Exception ex)
        {
            if (Now - drawFailAt < 60000) return;
            drawFailAt = Now;
            Log.Write(monitorNo + "번 모니터: 꾸미기 그리기 오류 - " + ex.Message);
        }

        // ---------------- 섞기 ----------------
        // 미리 곱한 BGRA 그림을 dst 에 얹음. alpha = 전체 투명도(0~255). clipW >= 0 이면 그 폭까지만. shine = 빛줄기 {자리, 폭} (없으면 null)
        internal void Blend(IntPtr dst, int stride, Sprite s, int x, int y, int alpha, int clipW, List<Rectangle> touched, ref byte[] tmp, double[] shine)
        {
            if (s == null) return;
            BlendPart(dst, stride, s, x, y, 0, 0, clipW >= 0 ? clipW : s.W, s.H, touched, ref tmp, alpha, shine);
        }

        void BlendPart(IntPtr dst, int stride, Sprite s, int x, int y, int sx0, int sy0, int sx1, int sy1, List<Rectangle> touched, ref byte[] tmp, int alpha, double[] shine)
        {
            if (alpha <= 0 || s == null) return;
            if (alpha > 255) alpha = 255;
            sx0 = Math.Max(sx0, Math.Max(0, -x)); sy0 = Math.Max(sy0, Math.Max(0, -y));
            sx1 = Math.Min(sx1, Math.Min(s.W, W - x)); sy1 = Math.Min(sy1, Math.Min(s.H, H - y));
            int w = sx1 - sx0;
            if (w <= 0 || sy1 <= sy0) return;
            int rb = w * 4;
            if (tmp == null || tmp.Length < rb) tmp = new byte[Math.Max(rb, 4096)];
            byte[] px = s.Px;
            long baseAddr = dst.ToInt64();
            double sc = shine != null ? shine[0] : 0, sw = shine != null ? shine[1] : 1;
            for (int sy = sy0; sy < sy1; sy++)
            {
                IntPtr p = new IntPtr(baseAddr + (long)(y + sy) * stride + (long)(x + sx0) * 4);
                Marshal.Copy(p, tmp, 0, rb);
                int so = (sy * s.W + sx0) * 4;
                bool any = false;
                for (int k = 0; k < rb; k += 4)
                {
                    int sa = px[so + k + 3];
                    if (sa == 0) continue;
                    any = true;
                    int sb = px[so + k], sg = px[so + k + 1], sr = px[so + k + 2];
                    if (shine != null)
                    {
                        // 비스듬한 빛줄기: 글자 안쪽만 밝게
                        double dd = (sx0 + k / 4 + sy * 0.6 - sc) / sw;
                        if (dd > -1.5 && dd < 1.5)
                        {
                            double l = Math.Min(1, Math.Exp(-dd * dd * 2.2) * (shine.Length > 2 ? shine[2] : 0.75));
                            int tb = shine.Length > 5 ? (int)(sa * shine[5] / 255) : sa, tg = shine.Length > 5 ? (int)(sa * shine[4] / 255) : sa, tr = shine.Length > 5 ? (int)(sa * shine[3] / 255) : sa;
                            sb += (int)((tb - sb) * l); sg += (int)((tg - sg) * l); sr += (int)((tr - sr) * l);
                        }
                    }
                    if (alpha < 255) { sa = sa * alpha / 255; sb = sb * alpha / 255; sg = sg * alpha / 255; sr = sr * alpha / 255; }
                    int inv = 255 - sa;
                    tmp[k] = (byte)Math.Min(255, sb + tmp[k] * inv / 255);
                    tmp[k + 1] = (byte)Math.Min(255, sg + tmp[k + 1] * inv / 255);
                    tmp[k + 2] = (byte)Math.Min(255, sr + tmp[k + 2] * inv / 255);
                    tmp[k + 3] = (byte)Math.Min(255, sa + tmp[k + 3] * inv / 255);
                }
                if (any) Marshal.Copy(tmp, 0, p, rb);
            }
            if (touched != null) touched.Add(new Rectangle(x + sx0, y + sy0, w, sy1 - sy0));
        }

        // 크기를 바꿔 얹기 (톡 튀어나오기). (cx, cy) = 가운데, sc = 배율
        void BlendScaled(IntPtr dst, int stride, Sprite s, double cx, double cy, double sc, int alpha, List<Rectangle> touched, ref byte[] tmp)
        {
            if (s == null) return;
            BlendScaledPart(dst, stride, s, 0, 0, s.W, s.H, cx, cy, sc, alpha, touched, ref tmp, false);
        }

        // 그림의 한 부분(sx0..sx1, sy0..sy1)만 크기를 바꿔 얹기. (cx, cy) = 화면에서 그 부분의 가운데
        // feather = 가운데는 그대로, 가장자리로 갈수록 옅게 (밑에 그려 둔 원래 글자 위에 얹을 때 네모 칸이 안 보이게)
        void BlendScaledPart(IntPtr dst, int stride, Sprite s, int sx0, int sy0, int sx1, int sy1, double cx, double cy, double sc, int alpha, List<Rectangle> touched, ref byte[] tmp, bool feather)
        {
            if (s == null || sc <= 0.01 || alpha <= 0) return;
            if (alpha > 255) alpha = 255;
            sx0 = Math.Max(0, sx0); sy0 = Math.Max(0, sy0); sx1 = Math.Min(s.W, sx1); sy1 = Math.Min(s.H, sy1);
            if (sx1 <= sx0 || sy1 <= sy0) return;
            int dw = (int)Math.Ceiling((sx1 - sx0) * sc), dh = (int)Math.Ceiling((sy1 - sy0) * sc);
            int x0 = (int)Math.Round(cx - dw / 2.0), y0 = (int)Math.Round(cy - dh / 2.0);
            int ax0 = Math.Max(0, x0), ay0 = Math.Max(0, y0), ax1 = Math.Min(W, x0 + dw), ay1 = Math.Min(H, y0 + dh);
            int w = ax1 - ax0;
            if (w <= 0 || ay1 <= ay0) return;
            int rb = w * 4;
            if (tmp == null || tmp.Length < rb) tmp = new byte[Math.Max(rb, 4096)];
            byte[] px = s.Px;
            long baseAddr = dst.ToInt64();
            double hw = Math.Max(1.0, dw / 2.0), hh = Math.Max(1.0, dh / 2.0);
            // 그대로 두는 가운데 부분: 기본 가로 70%·세로 55%, 많이 커지면 원래 칸 크기까지 (커져서 밖으로 나온 부분은 옅게)
            double fx0 = Math.Min(0.7, 1 / Math.Max(1, sc)), fy0 = Math.Min(0.55, 1 / Math.Max(1, sc) - 0.1);
            for (int y = ay0; y < ay1; y++)
            {
                IntPtr p = new IntPtr(baseAddr + (long)y * stride + (long)ax0 * 4);
                Marshal.Copy(p, tmp, 0, rb);
                double ey = feather ? (Math.Abs(y + 0.5 - cy) / hh - fy0) / (1 - fy0) : 0;   // 세로: 가운데(원래 칸 안쪽)는 그대로
                double fy = (y - y0 + 0.5) / sc - 0.5 + sy0;
                int iy = (int)Math.Floor(fy); double ty = fy - iy;
                bool any = false;
                for (int k = 0; k < rb; k += 4)
                {
                    double fx = (ax0 + k / 4 - x0 + 0.5) / sc - 0.5 + sx0;
                    int ix = (int)Math.Floor(fx); double tx = fx - ix;
                    double b = 0, g = 0, r = 0, a = 0;
                    for (int q = 0; q < 4; q++)
                    {
                        int xx = ix + (q & 1), yy = iy + (q >> 1);
                        if (xx < sx0 || yy < sy0 || xx >= sx1 || yy >= sy1) continue;
                        double wgt = ((q & 1) == 1 ? tx : 1 - tx) * ((q >> 1) == 1 ? ty : 1 - ty);
                        int o = (yy * s.W + xx) * 4;
                        b += px[o] * wgt; g += px[o + 1] * wgt; r += px[o + 2] * wgt; a += px[o + 3] * wgt;
                    }
                    if (a < 0.5) continue;
                    any = true;
                    double k2 = alpha / 255.0;
                    if (feather)
                    {
                        double ex = (Math.Abs(ax0 + k / 4 + 0.5 - cx) / hw - fx0) / (1 - fx0);   // 가로: 가운데(원래 칸 안쪽)는 그대로
                        double e = Math.Max(ex, ey);
                        if (e > 0) { e = Math.Min(1, e); k2 *= 1 - e * e * (3 - 2 * e); }
                    }
                    a *= k2; b *= k2; g *= k2; r *= k2;
                    double inv = (255 - a) / 255;
                    tmp[k] = (byte)Math.Min(255, b + tmp[k] * inv);
                    tmp[k + 1] = (byte)Math.Min(255, g + tmp[k + 1] * inv);
                    tmp[k + 2] = (byte)Math.Min(255, r + tmp[k + 2] * inv);
                    tmp[k + 3] = (byte)Math.Min(255, a + tmp[k + 3] * inv + 0.5);
                }
                if (any) Marshal.Copy(tmp, 0, p, rb);
            }
            if (touched != null) touched.Add(new Rectangle(ax0, ay0, w, ay1 - ay0));
        }
    }
}
