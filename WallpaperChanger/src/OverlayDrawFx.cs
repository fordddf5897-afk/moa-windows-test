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
    // 글자 모양(색·테두리·빛·그림자)과 강조 효과(빛줄기·물결·톡톡·무지개·반짝이…)
    // 6.9.6: Overlay.cs 에서 옮김 (내용은 그대로). 필드는 Overlay.cs 에
    public partial class OverlayLayer
    {
        // ---------------- 글자 모양 ----------------
        // glowColor: 직접 고른 색의 빛 색 ("" = 테두리 색)
        internal static Look MakeLook(string style, string c1, string c2, string edge, bool glow, string glowColor, string effect)
        {
            Look k = MakeLookBody(style, c1, c2, edge, glow, glowColor, effect);
            ApplyEffect(k, effect);
            return k;
        }

        // 강조 값 → 움직임 + 세기·빠르기·쉬는 시간·색. 팩 강조(Pack:)·미리보기 강조(Fx:)를 풀어 둠
        internal static void ApplyEffect(Look k, string effect)
        {
            k.Effect = "None"; k.FxStrength = 1; k.FxSpeed = 1; k.FxPause = -1; k.FxColor1 = Color.Empty; k.FxColor2 = Color.Empty;
            if (string.IsNullOrEmpty(effect) || effect == "None") return;
            OverlayPacks.EffectDef d = null;
            if (effect.StartsWith("Pack:")) { try { d = OverlayPacks.Effect(effect.Substring(5)); } catch (Exception) { d = null; } }
            else if (effect.StartsWith("Fx:")) d = OverlayPacks.EffectDef.FromInline(effect);
            else { k.Effect = effect; return; }
            if (d == null) return;   // 팩이 없어짐 → 강조 없음
            k.Effect = d.Base;
            k.FxStrength = d.Strength / 100.0; k.FxSpeed = d.Speed / 100.0;
            k.FxPause = d.Pause >= 0 ? d.Pause * 1000 : -1;
            k.FxColor1 = d.Color1; k.FxColor2 = d.Color2;
        }

        static Look MakeLookBody(string style, string c1, string c2, string edge, bool glow, string glowColor, string effect)
        {
            Look k = new Look();
            k.Effect = effect ?? "None";
            switch (style)
            {
                case "NeonPink":
                case "NeonBlue":
                    k.Glow = style == "NeonPink" ? Color.FromArgb(255, 255, 60, 200) : Color.FromArgb(255, 40, 200, 255);
                    k.Fill = new Color[] { style == "NeonPink" ? Color.FromArgb(255, 255, 238, 250) : Color.FromArgb(255, 235, 252, 255) };
                    k.Edge = Color.Empty; k.ShadowAlpha = 0;
                    break;
                case "Gold":
                    k.Fill = new Color[] { Color.FromArgb(255, 255, 248, 200), Color.FromArgb(255, 245, 205, 90), Color.FromArgb(255, 214, 160, 30), Color.FromArgb(255, 250, 220, 120), Color.FromArgb(255, 170, 110, 10) };
                    k.Stops = new float[] { 0f, 0.35f, 0.55f, 0.75f, 1f };
                    k.Edge = Color.FromArgb(210, 70, 40, 0);
                    break;
                case "Rainbow":
                    k.Fill = new Color[] { Color.FromArgb(255, 255, 90, 90), Color.FromArgb(255, 255, 175, 60), Color.FromArgb(255, 250, 235, 80),
                                           Color.FromArgb(255, 90, 220, 120), Color.FromArgb(255, 80, 170, 255), Color.FromArgb(255, 175, 110, 255) };
                    k.Horizontal = true;
                    k.Edge = Color.FromArgb(230, 255, 255, 255); k.OuterEdge = Color.FromArgb(120, 0, 0, 0);
                    break;
                case "Pastel":
                    k.Fill = new Color[] { Color.FromArgb(255, 255, 200, 225), Color.FromArgb(255, 225, 205, 255), Color.FromArgb(255, 190, 225, 255) };
                    k.Edge = Color.FromArgb(230, 255, 255, 255); k.OuterEdge = Color.FromArgb(120, 0, 0, 0);
                    break;
                case "Dark":
                    k.Fill = new Color[] { Color.FromArgb(255, 28, 28, 32) };
                    k.Edge = Color.FromArgb(210, 255, 255, 255); k.EdgeW = 1.6f; k.ShadowAlpha = 40;
                    break;
                case "Custom":
                    Color a = OverlaySpec.ParseColor(c1, Color.White), b = OverlaySpec.ParseColor(c2, a), ed = OverlaySpec.ParseColor(edge, Color.Black);
                    k.Fill = a.ToArgb() == b.ToArgb() ? new Color[] { a } : new Color[] { a, b };
                    if (glow) { k.Glow = OverlaySpec.ParseColor(glowColor, ed); k.Edge = Color.Empty; k.ShadowAlpha = 0; }
                    else { k.Edge = Color.FromArgb(200, ed); k.EdgeW = 1.1f; }
                    break;
                default:
                    if (style != null && style.StartsWith("Pack:"))
                    {
                        Look p = OverlayPacks.StyleLook(style.Substring(5));
                        if (p != null) { p.Effect = k.Effect; return p; }
                    }
                    break;   // Basic: 흰 글씨 + 어두운 테두리·그림자
            }
            return k;
        }

        // 정해진 스타일의 대표 색 (직접 고른 색으로 바꿀 때 그대로 옮겨 감): 색 1, 색 2, 테두리, 빛 색("" = 빛 없음)
        public static string[] StyleColors(string style)
        {
            Look k = MakeLook(style, "#FFFFFF", "#FFFFFF", "#000000", false, "", "None");
            Color c1 = k.Fill.Length > 0 ? k.Fill[0] : Color.White;
            Color c2 = k.Fill.Length > 1 ? k.Fill[k.Fill.Length - 1] : c1;
            if (k.Fill.Length > 2 && !k.Horizontal) c2 = k.Fill[k.Fill.Length / 2];
            Color ed = k.Edge.A > 0 ? Color.FromArgb(255, k.Edge) : (k.Glow.A > 0 ? Color.FromArgb(255, k.Glow) : Color.Black);
            string glow = k.Glow.A > 0 ? OverlaySpec.Hex(k.Glow) : "";
            return new string[] { OverlaySpec.Hex(c1), OverlaySpec.Hex(c2), OverlaySpec.Hex(ed), glow };
        }

        // 진하기 % 를 그림에 바로 넣어 둠 (미리 곱한 BGRA 라 네 값 모두 곱함)
        static Sprite Fade(Sprite s, int opacity)
        {
            if (s == null || opacity >= 100) return s;
            int k = Math.Max(1, Math.Min(256, opacity * 256 / 100));
            byte[] px = s.Px;
            for (int i = 0; i < px.Length; i++) px[i] = (byte)((px[i] * k) >> 8);
            return s;
        }

        // ---------------- 강조 효과 ----------------
        const double SaltMs = 617.0;

        // look 의 강조 효과를 넣어 그림. chars = 글자마다 그림 안 자리 (반듯한 글귀만, 없으면 null), layout = 줄 자리 (다시 쓰기용)
        //  salt = 시계·글귀 칸이 같은 박자로 움직이지 않게
        void DrawLook(IntPtr dst, int stride, Sprite s, int x, int y, Look look, double t, int salt, List<Rectangle> touched, ref byte[] tmp, List<Rectangle> chars, TextLayout layout)
        {
            if (s == null) return;
            bool letters = chars != null && chars.Count > 0;
            t += salt * SaltMs;   // 칸마다 박자를 조금씩 어긋나게
            double K = look.FxStrength;   // 세기 (1 = 기본)
            t *= look.FxSpeed;            // 빠르기
            switch (look.Effect)
            {
                case "Shine": Blend(dst, stride, s, x, y, 255, -1, touched, ref tmp, ShineAt(t, s, look)); return;
                case "Pulse":
                    {
                        double depth = Math.Min(0.92, 0.45 * K);
                        Blend(dst, stride, s, x, y, (int)(255 * (1 - depth * (0.5 - 0.5 * Math.Cos(2 * Math.PI * t / 2600.0)))), -1, touched, ref tmp, null);
                        return;
                    }
                case "Wave":
                    if (letters) DrawHopLetters(dst, stride, s, x, y, t, chars, look, touched, ref tmp);
                    else BlendHop(dst, stride, s, x, y, t, look, touched, ref tmp);
                    return;
                case "Sparkle":
                    Blend(dst, stride, s, x, y, 255, -1, touched, ref tmp, null);
                    DrawSparkles(dst, stride, s, x, y, t, salt, look, touched);
                    return;
                case "Rainbow": BlendColorMap(dst, stride, s, x, y, t, RainbowTable(), Math.Min(1, 0.9 * K), touched, ref tmp); return;
                case "ColorFlow": BlendColorMap(dst, stride, s, x, y, t, FlowTable(look), Math.Min(1, 0.85 * K), touched, ref tmp); return;
                case "Pop":
                    if (letters) DrawPopLetters(dst, stride, s, x, y, t, chars, look, touched, ref tmp);
                    else
                    {
                        double u = (t % (420 + Rest(look, 2780))) / 420.0;
                        double sc = u < 1 ? 1 + 0.08 * K * Math.Sin(Math.PI * u) : 1;
                        if (sc < 1.002) Blend(dst, stride, s, x, y, 255, -1, touched, ref tmp, null);   // 쉬는 동안은 그냥 (가벼움)
                        else BlendScaled(dst, stride, s, x + s.W / 2.0, y + s.H / 2.0, sc, 255, touched, ref tmp);
                    }
                    return;
                case "Heartbeat":
                    {
                        // 1.6초마다 '톡톡' 두 번
                        double u = (t % (420 + Rest(look, 1180))) / 1000.0;
                        double b1 = Beat((u - 0.00) / 0.16), b2 = Beat((u - 0.24) / 0.18);
                        double sc = 1 + (0.075 * b1 + 0.055 * b2) * K;
                        if (sc < 1.002) Blend(dst, stride, s, x, y, 255, -1, touched, ref tmp, null);   // 뛰지 않는 동안은 그냥 (가벼움)
                        else BlendScaled(dst, stride, s, x + s.W / 2.0, y + s.H / 2.0, sc, 255, touched, ref tmp);
                        return;
                    }
                case "Float":
                    {
                        double amp = Math.Max(2, Math.Min(s.H * 0.12, textPx * 0.22)) * K;
                        int dy = (int)Math.Round(amp * Math.Sin(2 * Math.PI * t / 3400.0));
                        int dx = (int)Math.Round(amp * 0.45 * Math.Sin(2 * Math.PI * t / 5300.0 + 1.3));
                        Blend(dst, stride, s, x + dx, y + dy, 255, -1, touched, ref tmp, null);
                        return;
                    }
                case "Retype": DrawRetype(dst, stride, s, x, y, t, layout, letters ? chars : null, look, touched, ref tmp); return;
                case "Jitter":
                    if (letters) DrawJitterLetters(dst, stride, s, x, y, t, salt, chars, look, touched, ref tmp);
                    else
                    {
                        long f = (long)(t / 70.0);
                        uint h = Hash((uint)f * 2654435761u ^ (uint)salt);
                        int a = Math.Max(1, (int)Math.Round(textPx * 0.035 * K));
                        Blend(dst, stride, s, x + (int)(h % (uint)(2 * a + 1)) - a, y + (int)((h >> 8) % (uint)(2 * a + 1)) - a, 255, -1, touched, ref tmp, null);
                    }
                    return;
            }
            Blend(dst, stride, s, x, y, 255, -1, touched, ref tmp, null);
        }

        // 0~1 동안 한 번 '톡' (0 → 1 → 0), 밖에서는 0
        static double Beat(double u) { return u <= 0 || u >= 1 ? 0 : Math.Sin(Math.PI * u); }

        // 한 번 움직인 뒤 쉬는 시간 (ms): 직접 만든 강조면 그 값, 아니면 기본
        static double Rest(Look look, double def) { return look != null && look.FxPause >= 0 ? look.FxPause : def; }

        // 4초마다 비스듬한 빛줄기가 1.2초 동안 글자 위를 지나감. 지금 지나가는 중이 아니면 null
        //  [자리, 폭, 밝기, 빨강, 초록, 파랑] (색이 없으면 흰빛)
        double[] ShineAt(double t, Sprite s, Look look)
        {
            if (s == null) return null;
            double phase = (t % (1200 + Rest(look, 2800))) / 1200.0;
            if (phase >= 1) return null;
            double K = look != null ? look.FxStrength : 1;
            double w = Math.Max(6, s.H * 0.35 * Math.Max(0.5, Math.Min(2, Math.Sqrt(K))));
            double span = s.W + s.H * 0.6 + 2 * w;
            Color c = look != null ? look.FxColor1 : Color.Empty;
            if (c.IsEmpty) c = Color.White;
            return new double[] { -w + phase * span, w, Math.Min(1.3, 0.75 * K), c.R, c.G, c.B };
        }

        // 물결(파도타기): 한 글자씩 차례로 위로 들썩였다 내려옴. 한 바퀴 돈 뒤 잠깐 쉼
        //  줄마다 세로 줄(열)을 들어 올리고, 글자 칸 경계는 몇 픽셀에 걸쳐 이어지게 → 빛 번짐이 끊기거나 빈틈이 안 생김
        void DrawHopLetters(IntPtr dst, int stride, Sprite s, int x, int y, double t, List<Rectangle> chars, Look look, List<Rectangle> touched, ref byte[] tmp)
        {
            int n = chars.Count;
            const double step = 85, hop = 480;
            double K = look.FxStrength;
            double cycle = n * step + hop + Rest(look, 1500);
            double u = t % cycle;
            if (u >= n * step + hop) { Blend(dst, stride, s, x, y, 255, -1, touched, ref tmp, null); return; }   // 쉬는 동안
            int r = Math.Max(2, (int)Math.Round(textPx * 0.07));
            int done = 0;   // 여기까지(세로) 그렸음
            int i = 0;
            while (i < n)
            {
                int top = chars[i].Top, bottom = chars[i].Bottom;
                if (top > done) BlendPart(dst, stride, s, x, y, 0, done, s.W, top, touched, ref tmp, 255, null);   // 줄 사이 (빈 줄 등)
                double[] col = null;
                int amp = 0;
                for (; i < n && chars[i].Top == top; i++)
                {
                    Rectangle c = chars[i];
                    double a = Math.Max(3, Math.Min(c.Height * 0.16, textPx * 0.45)) * K;
                    double k = (u - i * step) / hop;
                    if (k <= 0 || k >= 1) continue;
                    double d = -a * Math.Sin(Math.PI * k);
                    if (col == null) col = new double[s.W];
                    for (int cx = Math.Max(0, c.Left); cx < Math.Min(s.W, c.Right); cx++) col[cx] = d;
                    amp = Math.Max(amp, (int)Math.Ceiling(a));
                }
                if (col == null) BlendPart(dst, stride, s, x, y, 0, top, s.W, bottom, touched, ref tmp, 255, null);
                else
                {
                    // 경계를 부드럽게 (상자 흐림)
                    double[] pre = new double[s.W + 1];
                    for (int cx = 0; cx < s.W; cx++) pre[cx + 1] = pre[cx] + col[cx];
                    int[] dy = new int[s.W];
                    for (int cx = 0; cx < s.W; cx++)
                    {
                        int a0 = Math.Max(0, cx - r), a1 = Math.Min(s.W, cx + r + 1);
                        dy[cx] = (int)Math.Round((pre[a1] - pre[a0]) / (a1 - a0));
                    }
                    BlendColumns(dst, stride, s, x, y, dy, amp, top, bottom, touched, ref tmp);
                }
                done = Math.Max(done, bottom);
            }
            if (done < s.H) BlendPart(dst, stride, s, x, y, 0, done, s.W, s.H, touched, ref tmp, 255, null);
        }

        // 글자 자리를 모를 때(시계·곡선 글귀): 혹 하나가 왼쪽에서 오른쪽으로 지나가며 그 자리 글자를 들어 올림
        void BlendHop(IntPtr dst, int stride, Sprite s, int x, int y, double t, Look look, List<Rectangle> touched, ref byte[] tmp)
        {
            int amp = Math.Max(2, (int)Math.Round(Math.Min(s.H * 0.12, textPx * 0.4) * look.FxStrength));
            double bw = Math.Max(16, textPx * 0.9);
            double travel = s.W + 2 * bw;
            double rest = Rest(look, 1500);
            double period = Math.Max(100 + rest, travel / Math.Max(1, textPx) * 90 + rest);
            double crest = (t % period) / (period - rest) * travel - bw;
            int[] dy = new int[s.W];
            for (int c = 0; c < s.W; c++)
            {
                double d = (c - crest) / bw;
                if (d > -1 && d < 1) { double v = Math.Cos(Math.PI * d / 2); dy[c] = -(int)Math.Round(amp * v * v); }
            }
            BlendColumns(dst, stride, s, x, y, dy, amp, touched, ref tmp);
        }

        // 세로 줄마다 dy 만큼 밀어 얹기
        void BlendColumns(IntPtr dst, int stride, Sprite s, int x, int y, int[] dy, int amp, List<Rectangle> touched, ref byte[] tmp)
        {
            BlendColumns(dst, stride, s, x, y, dy, amp, 0, s.H, touched, ref tmp);
        }

        // 그림의 sy0~sy1 줄(가로 띠)만
        void BlendColumns(IntPtr dst, int stride, Sprite s, int x, int y, int[] dy, int amp, int sy0, int sy1, List<Rectangle> touched, ref byte[] tmp)
        {
            sy0 = Math.Max(0, sy0); sy1 = Math.Min(s.H, sy1);
            if (sy1 <= sy0) return;
            int ax0 = Math.Max(0, x), ax1 = Math.Min(W, x + s.W);
            int ay0 = Math.Max(0, y + sy0 - amp), ay1 = Math.Min(H, y + sy1 + amp);
            int w = ax1 - ax0;
            if (w <= 0 || ay1 <= ay0) return;
            int rb = w * 4;
            if (tmp == null || tmp.Length < rb) tmp = new byte[Math.Max(rb, 4096)];
            byte[] px = s.Px;
            long baseAddr = dst.ToInt64();
            for (int yy = ay0; yy < ay1; yy++)
            {
                IntPtr p = new IntPtr(baseAddr + (long)yy * stride + (long)ax0 * 4);
                Marshal.Copy(p, tmp, 0, rb);
                bool any = false;
                for (int k = 0; k < rb; k += 4)
                {
                    int c = ax0 + k / 4 - x;
                    int sr = yy - y - dy[c];
                    if (sr < sy0 || sr >= sy1) continue;
                    int so = (sr * s.W + c) * 4;
                    int sa = px[so + 3];
                    if (sa == 0) continue;
                    any = true;
                    int inv = 255 - sa;
                    tmp[k] = (byte)Math.Min(255, px[so] + tmp[k] * inv / 255);
                    tmp[k + 1] = (byte)Math.Min(255, px[so + 1] + tmp[k + 1] * inv / 255);
                    tmp[k + 2] = (byte)Math.Min(255, px[so + 2] + tmp[k + 2] * inv / 255);
                    tmp[k + 3] = (byte)Math.Min(255, sa + tmp[k + 3] * inv / 255);   // 투명한 화면(그래픽카드)에도 맞게. 꽉 찬 화면은 255 그대로
                }
                if (any) Marshal.Copy(tmp, 0, p, rb);
            }
            if (touched != null) touched.Add(new Rectangle(ax0, ay0, w, ay1 - ay0));
        }

        // 차례로 톡톡: 한 글자씩 차례로 살짝 커졌다 돌아옴
        void DrawPopLetters(IntPtr dst, int stride, Sprite s, int x, int y, double t, List<Rectangle> chars, Look look, List<Rectangle> touched, ref byte[] tmp)
        {
            int n = chars.Count;
            const double step = 110, dur = 360;
            double cycle = n * step + dur + Rest(look, 1800);
            double u = t % cycle;
            // 바탕으로 전부 그리고, 지금 커지는 글자(두세 글자가 겹쳐 움직임)만 커진 모습을 위에 얹음 (가장자리는 점점 옅게)
            Blend(dst, stride, s, x, y, 255, -1, touched, ref tmp, null);
            for (int i = 0; i < n; i++)
            {
                double k = (u - i * step) / dur;
                if (k <= 0 || k >= 1) continue;
                Rectangle c = chars[i];
                double sc = 1 + Math.Min(0.38, 0.22 * look.FxStrength) * Math.Sin(Math.PI * k);   // 너무 커지면 칸 둘레가 보여서 1.38배까지
                BlendScaledPart(dst, stride, s, c.Left, c.Top, c.Right, c.Bottom, x + (c.Left + c.Right) / 2.0, y + (c.Top + c.Bottom) / 2.0, sc, 255, touched, ref tmp, true);
            }
        }

        // 오들오들: 글자마다 아주 조금씩 흔들림 (70ms 마다 바뀜)
        void DrawJitterLetters(IntPtr dst, int stride, Sprite s, int x, int y, double t, int salt, List<Rectangle> chars, Look look, List<Rectangle> touched, ref byte[] tmp)
        {
            long f = (long)(t / 70.0);
            int a = Math.Max(1, (int)Math.Round(textPx * 0.03 * look.FxStrength));
            for (int i = 0; i < chars.Count; i++)
            {
                uint h = Hash((uint)(f * 2654435761L) ^ (uint)(i * 40503) ^ (uint)salt);
                int dx = (int)(h % (uint)(2 * a + 1)) - a, dy = (int)((h >> 8) % (uint)(2 * a + 1)) - a;
                Rectangle c = chars[i];
                BlendPart(dst, stride, s, x + dx, y + dy, c.Left, c.Top, c.Right, c.Bottom, touched, ref tmp, 255, null);
            }
        }

        // 다시 쓰기: 한참 보이다가 살짝 사라지고, 한 글자씩 다시 써짐
        void DrawRetype(IntPtr dst, int stride, Sprite s, int x, int y, double t, TextLayout L, List<Rectangle> chars, Look look, List<Rectangle> touched, ref byte[] tmp)
        {
            const double erase = 450;
            double hold = Math.Max(500, Rest(look, 8000));
            double type = 2200;
            if (L != null) { int total = 0; foreach (int w in L.Widths) total += w; type = Math.Max(900, Math.Min(3200, total / Math.Max(1.0, textPx) * 160)); }
            double cycle = hold + erase + 250 + type;
            double u = t % cycle;
            if (u < hold) { Blend(dst, stride, s, x, y, 255, -1, touched, ref tmp, null); return; }
            u -= hold;
            if (u < erase) { Blend(dst, stride, s, x, y, (int)(255 * (1 - u / erase)), -1, touched, ref tmp, null); return; }
            u -= erase + 250;
            if (u < 0) return;
            double k = Math.Min(1, u / type);
            if (chars != null)
            {
                // 글자 자리를 알면 한 글자씩 톡톡 (잘린 글자 없이, 살짝 밝아지며)
                double per = type / Math.Max(1, chars.Count);
                for (int i = 0; i < chars.Count; i++)
                {
                    double a = (u - i * per) / 140.0;
                    if (a <= 0) break;
                    Rectangle c = chars[i];
                    BlendPart(dst, stride, s, x, y, c.Left, c.Top, c.Right, c.Bottom, touched, ref tmp, (int)(255 * Math.Min(1, a)), null);
                }
                return;
            }
            if (L == null) { Blend(dst, stride, s, x, y, 255, (int)(s.W * k), touched, ref tmp, null); return; }
            int all = 0;
            foreach (int w in L.Widths) all += w;
            int shown = (int)Math.Round(all * k);
            int n = L.Widths.Length;
            for (int i = 0; i < n && shown > 0; i++)
            {
                int w = Math.Min(shown, L.Widths[i]);
                shown -= L.Widths[i];
                int x0 = Math.Max(0, L.X[i] - L.Pad), x1 = L.X[i] + w + (w >= L.Widths[i] ? L.Pad : 0);
                int y0 = i == 0 ? 0 : L.Y[i], y1 = i == n - 1 ? s.H : L.Y[i + 1];
                BlendPart(dst, stride, s, x, y, x0, y0, x1, y1, touched, ref tmp, 255, null);
            }
        }

        // 반짝이: 글자 위 여기저기에서 작은 별빛이 잠깐씩 반짝
        void DrawSparkles(IntPtr dst, int stride, Sprite s, int x, int y, double t, int salt, Look look, List<Rectangle> touched)
        {
            double K = look.FxStrength;
            int count = Math.Max(2, Math.Min(40, (int)Math.Round(Math.Max(3, Math.Min(14, s.W * s.H / 9000)) * K)));
            double rMax = Math.Max(4, Math.Min(textPx * 0.9, Math.Max(textPx * 0.32, s.H * 0.16))) * (0.6 + 0.4 * K);   // 글귀 크기에 맞춰
            Color sc = look.FxColor1.IsEmpty ? Color.White : look.FxColor1;
            for (int i = 0; i < count; i++)
            {
                uint hs = Hash((uint)(i * 2654435761u) ^ (uint)(salt * 977));
                double period = 1500 + (hs % 1300);
                double tt = t + (hs >> 8) % 3000;
                long cyc = (long)(tt / period);
                double u = (tt - cyc * period) / period;
                if (u > 0.42) continue;
                double inten = Math.Sin(Math.PI * u / 0.42);
                // 이번 자리: 글자가 진한 곳에서 고름 (몇 번 찍어 봄)
                uint h = Hash((uint)cyc * 2246822519u ^ hs);
                int px = -1, py = -1;
                for (int tries = 0; tries < 10; tries++)
                {
                    int cx = (int)(h % (uint)s.W), cy = (int)((h >> 12) % (uint)s.H);
                    if (s.Px[(cy * s.W + cx) * 4 + 3] > 170) { px = cx; py = cy; break; }
                    h = Hash(h + 0x9E3779B9u);
                }
                if (px < 0) continue;
                DrawStar(dst, stride, x + px, y + py, rMax * (0.55 + 0.45 * inten), inten, sc, touched);
            }
        }

        // 십자 모양 별빛 하나 (가운데가 밝고 끝으로 갈수록 흐림). 더하기(밝게) 섞기
        void DrawStar(IntPtr dst, int stride, int cx, int cy, double r, double inten, Color col, List<Rectangle> touched)
        {
            int R = (int)Math.Ceiling(r);
            int x0 = Math.Max(0, cx - R), x1 = Math.Min(W - 1, cx + R), y0 = Math.Max(0, cy - R), y1 = Math.Min(H - 1, cy + R);
            if (x1 < x0 || y1 < y0) return;
            int w = x1 - x0 + 1;
            byte[] row = new byte[w * 4];
            long baseAddr = dst.ToInt64();
            for (int yy = y0; yy <= y1; yy++)
            {
                IntPtr p = new IntPtr(baseAddr + (long)yy * stride + (long)x0 * 4);
                Marshal.Copy(p, row, 0, row.Length);
                double dy = (yy - cy) / r;
                for (int xx = x0; xx <= x1; xx++)
                {
                    double dx = (xx - cx) / r;
                    double ax = Math.Abs(dx), ay = Math.Abs(dy);
                    // 가로·세로 빛줄기 + 가운데 둥근 빛
                    double ray = Math.Max(Math.Max(0, 1 - ax) * Math.Exp(-ay * ay * 90), Math.Max(0, 1 - ay) * Math.Exp(-ax * ax * 90));
                    double core = Math.Exp(-(dx * dx + dy * dy) * 14);
                    double v = Math.Min(1, (ray * 0.9 + core) * inten);
                    if (v < 0.02) continue;
                    int k = (xx - x0) * 4;
                    // 가운데는 흰빛, 바깥은 고른 색
                    double wv = core * inten, cv = v;
                    row[k] = (byte)Math.Min(255, row[k] + (int)(col.B * cv + (255 - col.B) * Math.Min(1, wv)));
                    row[k + 1] = (byte)Math.Min(255, row[k + 1] + (int)(col.G * cv + (255 - col.G) * Math.Min(1, wv)));
                    row[k + 2] = (byte)Math.Min(255, row[k + 2] + (int)(col.R * cv + (255 - col.R) * Math.Min(1, wv)));
                    // 알파는 그대로: 더하는 빛이라 투명한 화면(그래픽카드, 미리 곱한 알파)에서도 바탕에 그대로 더해짐
                }
                Marshal.Copy(row, 0, p, row.Length);
            }
            if (touched != null) touched.Add(new Rectangle(x0, y0, w, y1 - y0 + 1));
        }

        // 색 다시 칠하기 (무지개·색 흐름): 글자의 밝기는 그대로 두고 색만 표(1024칸)에서, 옆으로 흘러가게
        static int[] RainbowTable()
        {
            if (rainbow != null) return rainbow;
            int[] tb = new int[1024];
            for (int i = 0; i < 1024; i++)
            {
                double h = i / 1024.0 * 6;
                int sx = (int)h; double f = h - sx;
                double r = 0, g = 0, b = 0, q = 1 - f;
                switch (sx % 6) { case 0: r = 1; g = f; break; case 1: r = q; g = 1; break; case 2: g = 1; b = f; break; case 3: g = q; b = 1; break; case 4: r = f; b = 1; break; default: r = 1; b = q; break; }
                // 너무 진하지 않게 살짝 밝게
                r = 0.25 + 0.75 * r; g = 0.25 + 0.75 * g; b = 0.25 + 0.75 * b;
                tb[i] = ((int)(r * 255) << 16) | ((int)(g * 255) << 8) | (int)(b * 255);
            }
            rainbow = tb;
            return tb;
        }

        int[] FlowTable(Look look)
        {
            Color a = look.Fill.Length > 0 ? look.Fill[0] : Color.White;
            Color b = look.Fill.Length > 1 ? look.Fill[look.Fill.Length - 1] : !look.Glow.IsEmpty ? look.Glow : Color.FromArgb(Math.Max(0, a.R - 90), Math.Max(0, a.G - 60), Math.Min(255, a.B + 80));
            if (!look.FxColor1.IsEmpty) { a = look.FxColor1; if (!look.FxColor2.IsEmpty) b = look.FxColor2; }
            string key = a.ToArgb() + ":" + b.ToArgb();
            lock (flowTables)
            {
                int[] tb;
                if (flowTables.TryGetValue(key, out tb)) return tb;
                tb = new int[1024];
                for (int i = 0; i < 1024; i++)
                {
                    double k = 0.5 - 0.5 * Math.Cos(2 * Math.PI * i / 1024.0);   // a → b → a
                    int r = (int)(a.R + (b.R - a.R) * k), g = (int)(a.G + (b.G - a.G) * k), bl = (int)(a.B + (b.B - a.B) * k);
                    tb[i] = (r << 16) | (g << 8) | bl;
                }
                flowTables[key] = tb;
                return tb;
            }
        }

        void BlendColorMap(IntPtr dst, int stride, Sprite s, int x, int y, double t, int[] table, double mix, List<Rectangle> touched, ref byte[] tmp)
        {
            int sx0 = Math.Max(0, -x), sy0 = Math.Max(0, -y);
            int sx1 = Math.Min(s.W, W - x), sy1 = Math.Min(s.H, H - y);
            int w = sx1 - sx0;
            if (w <= 0 || sy1 <= sy0) return;
            int rb = w * 4;
            if (tmp == null || tmp.Length < rb) tmp = new byte[Math.Max(rb, 4096)];
            byte[] px = s.Px;
            long baseAddr = dst.ToInt64();
            double span = Math.Max(200, textPx * 9);       // 색 한 바퀴의 폭 (px)
            double shift = t / 4200.0 * span;               // 4.2초에 한 바퀴 흘러감
            int m = (int)(mix * 256);
            for (int sy = sy0; sy < sy1; sy++)
            {
                IntPtr p = new IntPtr(baseAddr + (long)(y + sy) * stride + (long)(x + sx0) * 4);
                Marshal.Copy(p, tmp, 0, rb);
                int so = (sy * s.W + sx0) * 4;
                bool any = false;
                double rowShift = sy * 0.35 - shift;
                for (int k = 0; k < rb; k += 4)
                {
                    int sa = px[so + k + 3];
                    if (sa == 0) continue;
                    any = true;
                    int sb = px[so + k], sg = px[so + k + 1], sr = px[so + k + 2];
                    int v = Math.Max(sr, Math.Max(sg, sb));
                    double pos = (sx0 + k / 4 + rowShift) / span;
                    int idx = (int)((pos - Math.Floor(pos)) * 1024) & 1023;
                    int c = table[idx];
                    int nr = ((c >> 16) & 255) * v / 255, ng = ((c >> 8) & 255) * v / 255, nb = (c & 255) * v / 255;
                    sr = sr + (nr - sr) * m / 256; sg = sg + (ng - sg) * m / 256; sb = sb + (nb - sb) * m / 256;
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
    }
}
