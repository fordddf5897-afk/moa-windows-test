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
    // 글자 → 그림: 반듯하게·기울여·곡선을 따라 쓰기, 색 이모지, 칠하기(빛 번짐·그림자·테두리·채우기)
    // 6.9.6: Overlay.cs 에서 옮김 (내용은 그대로). 필드는 Overlay.cs 에
    public partial class OverlayLayer
    {
        // 글귀 한 칸을 그리는 동안 같이 쓰는 것: 색 이모지 글꼴(필요할 때만 열고 다 쓰면 닫음), 덧칠(강조 색·색 이모지)
        internal sealed class Paint
        {
            public GraphicsPath Path; public Color Color;   // 강조 색: 이 모양을 이 색으로
            public bool Own;                               // 강조 글자를 따로 그림 (빛 번짐도 그 색). 이때 Path 는 글자 모양에 안 넣음
            public string Emoji; public Matrix M;          // 색 이모지: 글꼴 단위 → 그림 좌표
        }

        internal sealed class DrawCtx : IDisposable
        {
            public readonly bool ColorEmoji;
            public readonly bool TintGlow;
            public readonly Color Fg;
            public readonly List<Paint> Extras = new List<Paint>();
            ColorFont cf;
            bool tried;

            public DrawCtx(bool colorEmoji, Look look, bool tintGlow)
            {
                ColorEmoji = colorEmoji;
                TintGlow = tintGlow;
                Fg = look != null && look.Fill.Length > 0 ? look.Fill[0] : Color.White;
            }

            public ColorFont Font
            {
                get
                {
                    if (!tried) { tried = true; if (ColorEmoji) cf = ColorFont.Open(); }
                    return cf;
                }
            }

            // 이 글꼴로 그리는 이 글자를 원래 색으로 그릴지
            public bool Colored(FontFamily f, string el) { return ColorEmoji && ColorFont.IsColorFamily(f) && Font != null && Font.Has(el); }

            public void Transform(Matrix t)
            {
                foreach (Paint p in Extras)
                {
                    if (p.Path != null) p.Path.Transform(t);
                    if (p.M != null) p.M.Multiply(t, MatrixOrder.Append);
                }
            }

            public bool HasOwn { get { foreach (Paint p in Extras) if (p.Own) return true; return false; } }

            // 따로 그리는 강조 글자들의 자리 (그림 크기를 정할 때)
            public RectangleF OwnBounds()
            {
                RectangleF r = RectangleF.Empty;
                foreach (Paint p in Extras)
                    if (p.Own && p.Path != null && p.Path.PointCount > 0) { RectangleF b = p.Path.GetBounds(); r = r.IsEmpty ? b : RectangleF.Union(r, b); }
                return r;
            }

            // 강조 글자를 그 색의 스타일로 (빛 번짐·채우기 색만 바꿈)
            public static Look TintLook(Look k, Color c)
            {
                Look t = new Look();
                t.Fill = new Color[] { c };
                t.Horizontal = k.Horizontal;
                t.Edge = k.Edge; t.EdgeW = k.EdgeW; t.OuterEdge = k.OuterEdge;
                t.Glow = k.Glow.A > 0 ? Color.FromArgb(k.Glow.A, c) : k.Glow;
                t.GlowSize = k.GlowSize; t.ShadowAlpha = k.ShadowAlpha; t.Effect = k.Effect;
                return t;
            }

            public void PaintOwn(Graphics g, float outline, Look look, int phase)
            {
                foreach (Paint p in Extras)
                    if (p.Own && p.Path != null && p.Path.PointCount > 0)
                        try { PaintPhase(g, p.Path, outline, TintLook(look, p.Color), phase); } catch (Exception) { }
            }

            public void PaintAll(Graphics g)
            {
                foreach (Paint p in Extras)
                {
                    try
                    {
                        if (!p.Own && p.Path != null && p.Path.PointCount > 0) using (SolidBrush b = new SolidBrush(p.Color)) g.FillPath(b, p.Path);
                        if (p.Emoji != null && p.M != null && cf != null) cf.Draw(g, p.Emoji, p.M, Fg);
                    }
                    catch (Exception) { }
                }
            }

            public void Dispose()
            {
                foreach (Paint p in Extras) { if (p.Path != null) p.Path.Dispose(); if (p.M != null) p.M.Dispose(); }
                Extras.Clear();
                if (cf != null) { cf.Dispose(); cf = null; }
            }
        }

        // 여러 줄 글자 → 미리 곱한 BGRA 그림. angle: 기울이기(도). 기울이지 않았으면 layout 에 줄 자리
        Sprite RenderRuns(List<List<Run>> lines, FontFamily fam, string align, Look look, double angle, float refPx, out TextLayout layout) { return RenderRuns(lines, fam, align, look, angle, refPx, out layout, null); }

        Sprite RenderRuns(List<List<Run>> lines, FontFamily fam, string align, Look look, double angle, float refPx, out TextLayout layout, DrawCtx ctx)
        {
            int n = lines.Count;
            float[] lineW = new float[n], lineH = new float[n], lineMax = new float[n];
            List<float[]> runW = new List<float[]>();
            float maxPx = 1;
            using (Bitmap probe = new Bitmap(1, 1))
            using (Graphics g = Graphics.FromImage(probe))
            {
                for (int i = 0; i < n; i++)
                {
                    float[] ws = new float[lines[i].Count];
                    float big = 1;
                    bool joined = false;
                    foreach (Run run in lines[i]) if (run.Joined) joined = true;
                    for (int r = 0; r < lines[i].Count; r++)
                    {
                        Run run = lines[i][r];
                        FontFamily rf = run.Fam ?? fam;
                        using (Font f = new Font(rf, run.Px, StyleFor(rf, run.Bold), GraphicsUnit.Pixel))
                            ws[r] = joined ? SegWidth(g, run.Text, f) : g.MeasureString(run.Text.Length == 0 ? " " : run.Text, f, PointF.Empty, StringFormat.GenericTypographic).Width;
                        big = Math.Max(big, run.Px);
                    }
                    float gapW = big * 0.12f;
                    float total = 0;
                    for (int r = 0; r < ws.Length; r++) total += ws[r] + (r > 0 && !lines[i][r].Joined ? gapW : 0);
                    lineW[i] = total; lineMax[i] = big; lineH[i] = big * 1.3f;
                    maxPx = Math.Max(maxPx, big);
                    runW.Add(ws);
                }
            }
            float maxW = 1;
            foreach (float w in lineW) maxW = Math.Max(maxW, w);
            float outline = Math.Max(1.5f, refPx * 0.1f);
            GraphicsPath path = new GraphicsPath();
            float y = 0;
            float[] lx = new float[n], ly = new float[n];
            for (int i = 0; i < n; i++)
            {
                float x = align == "Left" ? 0 : align == "Right" ? maxW - lineW[i] : (maxW - lineW[i]) / 2f;
                lx[i] = x; ly[i] = y;
                float gapW = lineMax[i] * 0.12f;
                for (int r = 0; r < lines[i].Count; r++)
                {
                    Run run = lines[i][r];
                    if (r > 0 && !run.Joined) x += gapW;
                    FontStyle st = StyleFor(fam, run.Bold);
                    FontFamily rf = run.Fam ?? fam;
                    FontStyle rst = run.Fam == null ? st : StyleFor(rf, run.Bold);
                    float ry = y + lineMax[i] * Ascent(fam, st) - run.Px * Ascent(rf, rst);   // 바닥선 맞춤 (크기·글꼴이 달라도)
                    if (run.Text.Length > 0)
                    {
                        if (ctx != null && run.Fam != null && ctx.ColorEmoji && ColorFont.IsColorFamily(rf) && ctx.Font != null)
                            AddEmojiRun(path, run, rf, rst, x, ry, ctx);
                        else
                        {
                            bool tint = ctx != null && !run.Tint.IsEmpty;
                            GraphicsPath target = tint ? new GraphicsPath() : path;
                            if (run.Fam == null) target.AddString(run.Text, fam, (int)st, run.Px, new PointF(x, ry), StringFormat.GenericTypographic);
                            else AddRun(target, run.Text, rf, rst, run.Px, new PointF(x, ry));
                            if (tint)
                            {
                                if (target.PointCount > 0)
                                {
                                    Paint pt = new Paint(); pt.Path = target; pt.Color = run.Tint; pt.Own = ctx.TintGlow;
                                    if (!pt.Own) path.AddPath(target, false);
                                    ctx.Extras.Add(pt);
                                }
                                else target.Dispose();
                            }
                        }
                    }
                    x += runW[i][r];
                }
                y += lineH[i];
            }
            if (angle != 0)
            {
                using (Matrix m = new Matrix())
                {
                    m.RotateAt((float)angle, new PointF(maxW / 2f, y / 2f));
                    path.Transform(m);
                    if (ctx != null) ctx.Transform(m);
                }
            }
            PointF offset;
            int pad;
            Sprite s = PathToSprite(path, look, outline, out offset, out pad, ctx);
            path.Dispose();
            layout = null;
            if (angle == 0)
            {
                layout = new TextLayout();
                layout.Pad = pad;
                layout.X = new int[n]; layout.Y = new int[n]; layout.Widths = new int[n];
                for (int i = 0; i < n; i++)
                {
                    layout.X[i] = (int)(lx[i] + offset.X); layout.Y[i] = (int)(ly[i] + offset.Y);
                    layout.Widths[i] = (int)Math.Ceiling(lineW[i]);
                }
            }
            return s;
        }

        // 이모지 글꼴 덩어리: 색으로 그릴 수 있는 이모지는 바깥 모양만 글자 모양에 넣고(테두리·빛·그림자용) 색은 덧칠로
        static void AddEmojiRun(GraphicsPath path, Run run, FontFamily rf, FontStyle rst, float x, float ry, DrawCtx ctx)
        {
            // 글자마다 왼쪽 자리 = 앞 글자들까지 잰 폭 (덩어리 폭을 잰 방법과 같게)
            int[] el = Elements(run.Text);
            float[] lefts = new float[el.Length];
            using (Bitmap probe = new Bitmap(1, 1))
            using (Graphics g = Graphics.FromImage(probe))
            using (Font f = new Font(rf, run.Px, rst, GraphicsUnit.Pixel))
                for (int k = 1; k < el.Length; k++) lefts[k] = Math.Max(lefts[k - 1], SegWidth(g, run.Text.Substring(0, el[k]), f));
            float baseline = ry + run.Px * Ascent(rf, rst);
            float sc = run.Px / ctx.Font.UnitsPerEm;
            for (int k = 0; k < el.Length; k++)
            {
                int a = el[k];
                string e = run.Text.Substring(a, ElementLength(el, k, run.Text.Length));
                if (char.IsWhiteSpace(e, 0)) continue;
                float gx = x + lefts[k];
                if (!run.Tint.IsEmpty)
                {
                    // 색을 고른 이모지: 그 색 한 가지로 (글자처럼)
                    GraphicsPath gp = new GraphicsPath();
                    try { gp.AddString(e, rf, (int)rst, run.Px, new PointF(gx, ry), StringFormat.GenericTypographic); } catch (Exception) { }
                    if (gp.PointCount == 0) { gp.Dispose(); continue; }
                    Paint tp = new Paint(); tp.Path = gp; tp.Color = run.Tint; tp.Own = ctx.TintGlow;
                    if (!tp.Own) path.AddPath(gp, false);
                    ctx.Extras.Add(tp);
                    continue;
                }
                if (ctx.Font.Has(e))
                {
                    GraphicsPath sil = ctx.Font.Silhouette(e);
                    if (sil == null) continue;
                    Matrix m = new Matrix(sc, 0, 0, -sc, gx, baseline);
                    sil.Transform(m);
                    path.AddPath(sil, false);
                    sil.Dispose();
                    Paint pt = new Paint(); pt.Emoji = e; pt.M = m;
                    ctx.Extras.Add(pt);
                }
                else
                {
                    using (GraphicsPath gp = new GraphicsPath())
                    {
                        try { gp.AddString(e, rf, (int)rst, run.Px, new PointF(gx, ry), StringFormat.GenericTypographic); } catch (Exception) { }
                        if (gp.PointCount > 0) path.AddPath(gp, false);
                    }
                }
            }
        }

        // 곡선을 따라 쓴 글자 (부채꼴·동그라미·하트). bend: 부채꼴 휘는 정도 (-100~100)
        Sprite RenderOnCurve(string text, Color[] colors, FontFamily fam, float px, Look look, string shape, int bend, DrawCtx ctx)
        {
            FontStyle st = StyleFor(fam, false);
            float asc = Ascent(fam, st);
            float[] lefts, rights;
            FontFamily[] famAt;
            using (Bitmap probe = new Bitmap(1, 1))
            using (Graphics g = Graphics.FromImage(probe))
                LineSpans(g, text, fam, px, false, out lefts, out rights, out famAt);
            float L = text.Length > 0 ? rights[text.Length - 1] : px;
            if (float.IsNaN(L) || L <= 0 || L > px * (text.Length + 2) * 2) L = px * Math.Max(1, text.Length) * 0.9f;   // 잘못 잰 길이로 곡선이 끝없이 커지지 않게
            Func<double, double[]> pos;   // 따라간 거리 → {x, y, 기울기(라디안)}
            OverlayPacks.LayoutDef custom = shape.StartsWith("Pack:") ? OverlayPacks.Layout(shape.Substring(5)) : null;
            if (custom != null && custom.Points.Count >= 2)
            {
                // 직접 그린 곡선: 점들을 지나는 부드러운 곡선(Catmull-Rom)을 따라 잰 길이표
                double[] cx, cy, acc;
                CurveTable(custom.Points, custom.Closed, out cx, out cy, out acc);
                int N = cx.Length - 1;
                double k = L * (custom.Closed ? 1.12 : 1.04) / Math.Max(1e-6, acc[N]);
                double startS = custom.Closed ? L * 0.06 : 0;
                pos = delegate (double s)
                {
                    double target = (s + startS) / k;
                    if (target > acc[N]) target = custom.Closed ? target - acc[N] : acc[N];
                    int lo = 0, hi = N;
                    while (hi - lo > 1) { int mid = (lo + hi) / 2; if (acc[mid] < target) lo = mid; else hi = mid; }
                    double seg = Math.Max(1e-9, acc[hi] - acc[lo]), u = (target - acc[lo]) / seg;
                    double x = (cx[lo] + (cx[hi] - cx[lo]) * u) * k, y = (cy[lo] + (cy[hi] - cy[lo]) * u) * k;
                    return new double[] { x, y, Math.Atan2(cy[hi] - cy[lo], cx[hi] - cx[lo]) };
                };
            }
            else if (shape == "Heart")
            {
                // 하트 곡선을 따라 잰 길이표 (위쪽 오목한 곳에서 시작해 시계 방향)
                const int N = 2400;
                double[] hx = new double[N + 1], hy = new double[N + 1], acc = new double[N + 1];
                for (int i = 0; i <= N; i++)
                {
                    double tt = 2 * Math.PI * i / N;
                    double sn = Math.Sin(tt);
                    hx[i] = 16 * sn * sn * sn;
                    hy[i] = -(13 * Math.Cos(tt) - 5 * Math.Cos(2 * tt) - 2 * Math.Cos(3 * tt) - Math.Cos(4 * tt));
                    if (i > 0) acc[i] = acc[i - 1] + Math.Sqrt((hx[i] - hx[i - 1]) * (hx[i] - hx[i - 1]) + (hy[i] - hy[i - 1]) * (hy[i] - hy[i - 1]));
                }
                double k = L * 1.12 / acc[N];   // 글자 길이에 맞춰 하트 크기를 정함 (끝과 처음 사이 조금 띄움)
                double startS = L * 0.06;
                pos = delegate (double s)
                {
                    double target = (s + startS) / k;
                    int lo = 0, hi = N;
                    while (hi - lo > 1) { int mid = (lo + hi) / 2; if (acc[mid] < target) lo = mid; else hi = mid; }
                    double seg = Math.Max(1e-9, acc[hi] - acc[lo]), u = (target - acc[lo]) / seg;
                    double x = (hx[lo] + (hx[hi] - hx[lo]) * u) * k, y = (hy[lo] + (hy[hi] - hy[lo]) * u) * k;
                    return new double[] { x, y, Math.Atan2(hy[hi] - hy[lo], hx[hi] - hx[lo]) };
                };
            }
            else
            {
                // 부채꼴·동그라미: 원을 따라. 위로 볼록(무지개)이면 글자 머리가 바깥, 아래로 볼록이면 안쪽
                bool smile = shape == "Arc" && bend < 0;
                double theta = shape == "Circle" ? 2 * Math.PI * L / (L + px * 1.5) : Math.Abs(bend) / 100.0 * Math.PI;
                double R = L / Math.Max(0.05, theta);
                pos = delegate (double s)
                {
                    double psi = -theta / 2 + s / R;
                    if (smile) return new double[] { R * Math.Sin(psi), R * Math.Cos(psi), -psi };
                    return new double[] { R * Math.Sin(psi), -R * Math.Cos(psi), psi };
                };
            }
            GraphicsPath all = new GraphicsPath();
            int[] el = Elements(text);
            for (int ei = 0; ei < el.Length; ei++)
            {
                int i = el[ei];
                if (char.IsWhiteSpace(text[i])) continue;
                string glyph = text.Substring(i, ElementLength(el, ei, text.Length));   // 이모지처럼 두 칸짜리도 한 글자로
                float w = rights[i] - lefts[i];
                double[] p = pos((lefts[i] + rights[i]) / 2.0);
                using (GraphicsPath gp = new GraphicsPath())
                using (Matrix m = new Matrix())
                {
                    // 이 글꼴에 없는 글자(이모지 등)는 비어 있는 모양이 나옴 → 이모지·기호 글꼴로 한 번 더, 그래도 없으면 건너뜀
                    //  (빈 모양을 더하면 GDI+ 가 '매개 변수가 잘못되었습니다'를 냄)
                    FontFamily used;
                    FontFamily gf = famAt[i] ?? fam;
                    if (!AddGlyph(gp, glyph, gf, gf == fam ? st : StyleFor(gf, false), px, out used)) continue;
                    if (!SaneGlyph(gp, px))
                    {
                        // 가끔 글자 모양에 엉뚱한 점이 섞여 그림이 끝없이 커짐 → 한 번 더, 그래도 이상하면 그 글자는 건너뜀
                        gp.Reset();
                        if (!AddGlyph(gp, glyph, gf, gf == fam ? st : StyleFor(gf, false), px, out used) || !SaneGlyph(gp, px)) continue;
                    }
                    float ua = used == fam ? asc : Ascent(used, StyleFor(used, false));
                    Matrix local = null;
                    bool tinted = ctx != null && colors != null && i < colors.Length && !colors[i].IsEmpty;
                    if (ctx != null && !tinted && ctx.Colored(used, glyph))
                    {
                        // 색 이모지: 바깥 모양으로 바꾸고, 색은 나중에 덧칠
                        float sc = px / ctx.Font.UnitsPerEm;
                        local = new Matrix(sc, 0, 0, -sc, 0, px * ua);
                        GraphicsPath sil = ctx.Font.Silhouette(glyph);
                        if (sil != null) { gp.Reset(); sil.Transform(local); gp.AddPath(sil, false); sil.Dispose(); }
                        else { local.Dispose(); local = null; }
                    }
                    m.Translate((float)p[0], (float)p[1]);
                    m.Rotate((float)(p[2] * 180 / Math.PI));
                    m.Translate(-w / 2f, -px * ua);   // 글자 가운데 아래(바닥선)를 곡선 위에
                    gp.Transform(m);
                    if (tinted)
                    {
                        Paint pt = new Paint(); pt.Path = (GraphicsPath)gp.Clone(); pt.Color = colors[i]; pt.Own = ctx.TintGlow;
                        if (!pt.Own) all.AddPath(gp, false);
                        ctx.Extras.Add(pt);
                        continue;
                    }
                    all.AddPath(gp, false);
                    if (local != null)
                    {
                        local.Multiply(m, MatrixOrder.Append);
                        Paint pt = new Paint(); pt.Emoji = glyph; pt.M = local;
                        ctx.Extras.Add(pt);
                    }
                }
            }
            PointF offset;
            int pad;
            Sprite sp = PathToSprite(all, look, Math.Max(1.5f, px * 0.1f), out offset, out pad, ctx);
            all.Dispose();
            return sp;
        }

        // 점들 → 부드러운 곡선 위의 촘촘한 점과 따라 잰 길이 (점 좌표는 0~1, 가로세로 같은 배율)
        internal static void CurveTable(List<PointF> pts, bool closed, out double[] cx, out double[] cy, out double[] acc)
        {
            int n = pts.Count;
            int segs = closed ? n : n - 1;
            const int per = 48;
            int total = segs * per;
            cx = new double[total + 1]; cy = new double[total + 1]; acc = new double[total + 1];
            int k = 0;
            for (int sgi = 0; sgi < segs; sgi++)
            {
                PointF p0 = At(pts, sgi - 1, closed), p1 = At(pts, sgi, closed), p2 = At(pts, sgi + 1, closed), p3 = At(pts, sgi + 2, closed);
                for (int j = 0; j < per || (sgi == segs - 1 && j == per); j++)
                {
                    double t = (double)j / per, t2 = t * t, t3 = t2 * t;
                    double x = 0.5 * (2 * p1.X + (-p0.X + p2.X) * t + (2 * p0.X - 5 * p1.X + 4 * p2.X - p3.X) * t2 + (-p0.X + 3 * p1.X - 3 * p2.X + p3.X) * t3);
                    double y = 0.5 * (2 * p1.Y + (-p0.Y + p2.Y) * t + (2 * p0.Y - 5 * p1.Y + 4 * p2.Y - p3.Y) * t2 + (-p0.Y + 3 * p1.Y - 3 * p2.Y + p3.Y) * t3);
                    if (k > total) break;
                    cx[k] = x; cy[k] = y;
                    if (k > 0) acc[k] = acc[k - 1] + Math.Sqrt((cx[k] - cx[k - 1]) * (cx[k] - cx[k - 1]) + (cy[k] - cy[k - 1]) * (cy[k] - cy[k - 1]));
                    k++;
                }
            }
        }

        static PointF At(List<PointF> pts, int i, bool closed)
        {
            int n = pts.Count;
            if (closed) return pts[((i % n) + n) % n];
            if (i < 0)   // 끝 너머는 끝 방향으로 늘림
                return new PointF(2 * pts[0].X - pts[1].X, 2 * pts[0].Y - pts[1].Y);
            if (i >= n) return new PointF(2 * pts[n - 1].X - pts[n - 2].X, 2 * pts[n - 1].Y - pts[n - 2].Y);
            return pts[i];
        }

        // 글자 모양 경로 → 그림 (경로 바깥 여유 pad, 경로 좌표 → 그림 좌표 이동량 offset)
        Sprite PathToSprite(GraphicsPath path, Look look, float outline, out PointF offset, out int pad, DrawCtx ctx)
        {
            RectangleF b = path.PointCount > 0 ? path.GetBounds() : RectangleF.Empty;
            if (ctx != null)
            {
                RectangleF ob = ctx.OwnBounds();
                if (!ob.IsEmpty) b = b.IsEmpty || b.Width < 1 ? ob : RectangleF.Union(b, ob);
            }
            if (b.Width < 1 || b.Height < 1) b = new RectangleF(0, 0, 4, 4);
            pad = (int)Math.Ceiling(textPx * 0.15) + (int)Math.Ceiling(outline * (look.Glow.A > 0 ? 4.5 * Math.Max(1, look.GlowSize) : 2.2));
            offset = new PointF(pad - b.X, pad - b.Y);
            int bw = (int)Math.Ceiling(b.Width) + pad * 2, bh = (int)Math.Ceiling(b.Height) + pad * 2;
            bw = Math.Min(bw, Math.Max(64, W * 2)); bh = Math.Min(bh, Math.Max(64, H * 2));
            using (Matrix m = new Matrix())
            {
                m.Translate(offset.X, offset.Y);
                path.Transform(m);
                if (ctx != null) ctx.Transform(m);
            }
            using (Bitmap bmp = new Bitmap(bw, bh, PixelFormat.Format32bppPArgb))
            {
                using (Graphics g = Graphics.FromImage(bmp))
                {
                    g.SmoothingMode = SmoothingMode.AntiAlias;
                    g.Clear(Color.Transparent);
                    if (ctx != null && ctx.HasOwn)
                    {
                        // 빛 번짐 → 그림자·테두리 → 채우기 차례로, 강조 글자는 그 색 스타일로 같이
                        for (int phase = 0; phase < 3; phase++)
                        {
                            if (path.PointCount > 0) PaintPhase(g, path, outline, look, phase);
                            ctx.PaintOwn(g, outline, look, phase);
                        }
                    }
                    else PaintText(g, path, outline, look);
                    if (ctx != null) ctx.PaintAll(g);   // 강조 색·색 이모지 덧칠
                }
                return FromBitmap(bmp);
            }
        }

        internal static void PaintText(Graphics g, GraphicsPath path, float outline, Look k)
        {
            for (int phase = 0; phase < 3; phase++) PaintPhase(g, path, outline, k, phase);
        }

        // phase 0 = 빛 번짐, 1 = 그림자·테두리, 2 = 채우기
        internal static void PaintPhase(Graphics g, GraphicsPath path, float outline, Look k, int phase)
        {
            RectangleF box = path.GetBounds();
            if (box.Width < 1 || box.Height < 1) box = new RectangleF(0, 0, 10, 10);
            if (phase == 0 && k.Glow.A > 0)
            {
                // 바깥으로 갈수록 옅은 빛 → 가는 색 테두리
                float[] widths = { 9f, 6f, 3.8f, 2.2f };
                int[] alphas = { 28, 45, 80, 140 };
                for (int i = 0; i < widths.Length; i++)
                    using (Pen p = new Pen(Color.FromArgb(alphas[i] * k.Glow.A / 255, k.Glow), outline * widths[i] * k.GlowSize)) { p.LineJoin = LineJoin.Round; g.DrawPath(p, path); }
                using (Pen p = new Pen(k.Glow, outline * 0.9f)) { p.LineJoin = LineJoin.Round; g.DrawPath(p, path); }
            }
            if (phase == 0) return;
            if (phase == 1 && k.ShadowAlpha > 0)
            {
                using (Matrix m = new Matrix())
                using (GraphicsPath sh = (GraphicsPath)path.Clone())
                {
                    float off = Math.Max(1, outline * 0.6f);
                    m.Translate(off, off);
                    sh.Transform(m);
                    using (Pen p = new Pen(Color.FromArgb(k.ShadowAlpha, 0, 0, 0), outline * 2.4f)) { p.LineJoin = LineJoin.Round; g.DrawPath(p, sh); }
                }
            }
            if (phase == 1 && k.OuterEdge.A > 0)
                using (Pen p = new Pen(k.OuterEdge, outline * 1.9f)) { p.LineJoin = LineJoin.Round; g.DrawPath(p, path); }
            if (phase == 1 && k.Edge.A > 0 && k.EdgeW > 0)
                using (Pen p = new Pen(k.Edge, outline * k.EdgeW)) { p.LineJoin = LineJoin.Round; g.DrawPath(p, path); }
            if (phase == 1) return;
            if (k.Fill.Length <= 1)
                using (SolidBrush br = new SolidBrush(k.Fill.Length == 1 ? k.Fill[0] : Color.White)) g.FillPath(br, path);
            else
                using (LinearGradientBrush br = new LinearGradientBrush(box, Color.White, Color.White, k.Horizontal ? 0f : 90f))
                {
                    ColorBlend cb = new ColorBlend();
                    cb.Colors = k.Fill;
                    float[] pos = k.Stops;
                    if (pos == null || pos.Length != k.Fill.Length)
                    {
                        pos = new float[k.Fill.Length];
                        for (int i = 0; i < pos.Length; i++) pos[i] = i / (float)(pos.Length - 1);
                    }
                    cb.Positions = pos;
                    br.InterpolationColors = cb;
                    g.FillPath(br, path);
                }
        }

        internal static Sprite FromBitmap(Bitmap b)
        {
            Sprite s = new Sprite();
            s.W = b.Width; s.H = b.Height;
            s.Px = new byte[s.W * s.H * 4];
            BitmapData d = b.LockBits(new Rectangle(0, 0, s.W, s.H), ImageLockMode.ReadOnly, PixelFormat.Format32bppPArgb);
            try
            {
                for (int y = 0; y < s.H; y++)
                    Marshal.Copy(new IntPtr(d.Scan0.ToInt64() + (long)y * d.Stride), s.Px, y * s.W * 4, s.W * 4);
            }
            finally { b.UnlockBits(d); }
            return s;
        }
    }
}
