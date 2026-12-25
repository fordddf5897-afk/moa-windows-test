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
    // 시계·글귀: 그림 만들기, 놓을 자리, 나타나기·사라지기
    // 6.9.6: Overlay.cs 에서 옮김 (내용은 그대로). 필드는 Overlay.cs 에
    public partial class OverlayLayer
    {
        // ---------------- 글귀 ----------------
        const double FadeOutMs = 450;

        double AppearMs(Slot s, QuotePart q)
        {
            int chars = q.Chars != null ? q.Chars.Count : q.PlainLength;
            switch (EffectiveAppear(s, q))
            {
                case "Type": return Math.Max(600, Math.Min(3000, q.PlainLength * 70.0)) + 350;
                case "Pop": return 650 + 350;
                case "Bounce": return chars * 55.0 + 650 + 350;
                case "Scatter": return chars * 25.0 + 1100 + 350;
                default: return 1000 + 350;
            }
        }

        // 한 글자씩·타자 치듯은 반듯한 글귀에서만 (휘거나 기운 글귀는 서서히)
        static string EffectiveAppear(Slot s, QuotePart q)
        {
            string m = s.Item.Appear;
            if ((m == "Type" || m == "Bounce" || m == "Scatter") && (q == null || q.Layout == null || (m != "Type" && (q.Chars == null || q.Chars.Count == 0)))) return "Fade";
            return m;
        }

        // 뒤에서 미리 그려 둠 (GDI+). text = 칸마다 글을 QuotePick.Sep 로 이어 붙인 것 (칸이 하나면 그냥 글). 보여 줄 게 없으면 null
        public QuoteSprite MakeQuote(string text)
        {
            if (!Spec.HasQuote || string.IsNullOrEmpty(text)) return null;
            string[] texts = QuotePick.Split(text);
            QuoteSprite q = new QuoteSprite();
            q.Text = text;
            q.Parts = new QuotePart[slots.Length];
            bool any = false;
            for (int i = 0; i < slots.Length && i < texts.Length; i++)
            {
                if (!slots[i].Item.Shows || texts[i].Length == 0) continue;
                try { q.Parts[i] = MakePart(slots[i], texts[i]); }
                catch (Exception ex)
                {
                    // 한 칸이 못 그려져도 다른 칸·시계는 그대로 (기본 글꼴로 한 번 더)
                    Log.Write("글귀 " + (i + 1) + " 칸을 그리지 못했어요 (" + OverlaySpec.ShapeName(slots[i].Item.Shape).Split(' ')[0] + ", " + texts[i].Length + "자, 글꼴 " +
                              (slots[i].Item.Font.Length > 0 ? slots[i].Item.Font : "기본") + ") - " + ex.GetType().Name + ": " + ex.Message + " @ " + Where(ex));
                    try { Slot fb = new Slot(); fb.Index = i; fb.Item = slots[i].Item; fb.Look = slots[i].Look; fb.Px = slots[i].Px; fb.Family = DefaultFamily; q.Parts[i] = MakePart(fb, texts[i]); }
                    catch (Exception) { q.Parts[i] = null; }
                }
                if (q.Parts[i] != null) any = true;
            }
            return any ? q : null;
        }

        QuotePart MakePart(Slot slot, string text)
        {
            QuoteItem it = slot.Item;
            float px = slot.Px;
            QuotePart q = new QuotePart();
            q.Text = text;
            Color[] colors;
            string plain = QuoteMarkup.Parse(text, out colors);   // [#색]강조[/] → 글 + 글자마다 색
            q.Plain = plain;
            string shape = it.Shape;
            string em = QuoteMarkup.EmojiMode(text);   // 글귀마다 이모지 색 (없으면 칸 설정)
            using (DrawCtx ctx = new DrawCtx(em.Length > 0 ? em == "Color" : it.Emoji != "Style", slot.Look, it.TintGlow))
            {
                if (shape == "Arc" || shape == "Circle" || shape == "Heart" || shape.StartsWith("Pack:"))
                {
                    q.Sprite = Fade(RenderOnCurve(plain.Replace("\n", " "), colors, slot.Family, px, slot.Look, shape, it.Bend, ctx), it.Opacity);
                    return q;
                }
                double defW = it.Pos.EndsWith("Center") || it.Pos == "Custom" ? 0.7 : 0.45;
                double maxW = (it.Width > 0 ? it.Width / 100.0 : defW) * W;
                List<string> lines = Wrap(plain, slot.Family, px, false, (int)maxW);
                Color[][] lineColors = LineColors(plain, colors, lines);
                List<List<Run>> runs = new List<List<Run>>();
                for (int li = 0; li < lines.Count; li++) runs.Add(LineRuns(lines[li], slot.Family, px, false, lineColors[li]));
                double angle = shape == "Tilt" ? it.Angle : 0;
                q.Sprite = Fade(RenderRuns(runs, slot.Family, Align(it.Pos), slot.Look, angle, px, out q.Layout, ctx), it.Opacity);
                if (q.Layout != null)
                {
                    try { q.Chars = CharBoxes(lines, slot.Family, px, q.Layout, q.Sprite); }
                    catch (Exception) { q.Chars = null; }
                }
                return q;
            }
        }

        // 줄마다 글자 색 (줄 바꾸기에서 빠진 빈칸·줄 바꿈을 건너뛰며 맞춤). 색이 없으면 null
        static Color[][] LineColors(string plain, Color[] colors, List<string> lines)
        {
            Color[][] r = new Color[lines.Count][];
            if (colors == null) return r;
            int p = 0;
            for (int li = 0; li < lines.Count; li++)
            {
                string l = lines[li];
                int at = p;
                while (at < plain.Length && string.CompareOrdinal(plain, at, l, 0, l.Length) != 0 && (plain[at] == ' ' || plain[at] == '\n')) at++;
                if (l.Length == 0 || string.CompareOrdinal(plain, at, l, 0, l.Length) != 0) continue;
                Color[] c = new Color[l.Length];
                bool any = false;
                for (int k = 0; k < l.Length; k++) { c[k] = at + k < colors.Length ? colors[at + k] : Color.Empty; if (!c[k].IsEmpty) any = true; }
                if (any) r[li] = c;
                p = at + l.Length;
            }
            return r;
        }

        // 글귀 고치기 창 미리보기: 한 칸의 글귀 그림 (그 칸의 글꼴·크기·스타일·모양·이모지 색 그대로). 못 그리면 null
        public Bitmap QuotePreview(int index, string text)
        {
            if (index < 0 || index >= slots.Length || string.IsNullOrEmpty(text)) return null;
            QuotePart p;
            try { p = MakePart(slots[index], text); }
            catch (Exception) { return null; }
            if (p == null || p.Sprite == null || p.Sprite.W <= 0 || p.Sprite.H <= 0) return null;
            Bitmap b = new Bitmap(p.Sprite.W, p.Sprite.H, PixelFormat.Format32bppPArgb);
            BitmapData d = b.LockBits(new Rectangle(0, 0, b.Width, b.Height), ImageLockMode.WriteOnly, PixelFormat.Format32bppPArgb);
            try
            {
                for (int y = 0; y < b.Height; y++)
                    Marshal.Copy(p.Sprite.Px, y * b.Width * 4, new IntPtr(d.Scan0.ToInt64() + (long)y * d.Stride), b.Width * 4);
            }
            finally { b.UnlockBits(d); }
            return b;
        }

        // 오류가 난 곳 (기록용: 맨 안쪽 함수 이름 두 개)
        static string Where(Exception ex)
        {
            try
            {
                StackTrace st = new StackTrace(ex, false);
                List<string> l = new List<string>();
                for (int i = 0; i < st.FrameCount && l.Count < 3; i++)
                {
                    System.Reflection.MethodBase m = st.GetFrame(i).GetMethod();
                    if (m != null) l.Add(m.Name);
                }
                return string.Join("<", l.ToArray());
            }
            catch (Exception) { return "?"; }
        }

        static QuotePart PartOf(QuoteSprite q, int i) { return q != null && i < q.Parts.Length ? q.Parts[i] : null; }

        // 바뀐 글귀로 (바뀐 칸만: 이전 것은 서서히 사라지고 새것이 나타남)
        public void SetQuote(QuoteSprite q) { SetQuote(q, 0); }

        // 바로 다 보이게 (설정 창 미리보기: 지금 글귀 그대로)
        public void SetQuoteNow(QuoteSprite q) { SetQuote(q, 2); }

        // 화면 전환이 시작될 때: "화면 전환과 같이" 칸은 바로(전환 효과가 이미 보여 줌), 다른 칸은 평소처럼 나타남
        public void SetQuoteSynced(QuoteSprite q) { SetQuote(q, 1); }

        void SetQuote(QuoteSprite q, int mode)
        {
            lock (gate)
            {
                double now = Now;
                for (int i = 0; i < slots.Length; i++)
                {
                    Slot s = slots[i];
                    QuotePart p = PartOf(q, i);
                    bool instant = mode == 2 || (mode == 1 && s.Item.Appear == "Sync");
                    if (instant)
                    {
                        s.Cur = p; s.CurAt = now - 1e6; s.FxAt = now;
                        s.Old = null; s.OldAt = -1e9;
                        continue;
                    }
                    string cur = s.Cur != null ? s.Cur.Text : "", next = p != null ? p.Text : "";
                    if (cur == next) { if (p != null) s.Cur = p; continue; }
                    s.Old = s.Cur; s.OldAt = now;
                    s.Cur = p; s.CurAt = now; s.FxAt = now;
                }
                quote = q;
            }
        }

        public string QuoteText { get { QuoteSprite q = quote; return q != null ? q.Text : ""; } }
        public QuoteSprite CurrentQuote { get { return quote; } }

        // 칸마다 다 보일 때의 자리 (같은 모서리면 시계·앞 칸을 위아래로 비켜 놓음). parts 의 칸 크기로 계산
        Rectangle[] Placements(QuotePart[] partsNow, Rectangle clockBox)
        {
            Rectangle[] r = new Rectangle[slots.Length];
            Dictionary<string, Rectangle> taken = new Dictionary<string, Rectangle>();
            if (!clockBox.IsEmpty && Spec.ClockPos != "Custom") taken[Spec.ClockPos] = clockBox;
            for (int i = 0; i < slots.Length; i++)
            {
                QuotePart p = i < partsNow.Length ? partsNow[i] : null;
                if (p == null || p.Sprite == null) continue;
                QuoteItem it = slots[i].Item;
                Rectangle avoid;
                if (it.Pos == "Custom" || !taken.TryGetValue(it.Pos, out avoid)) avoid = Rectangle.Empty;
                Point pt = Place(it.Pos, p.Sprite.W, p.Sprite.H, avoid, it.X, it.Y);
                r[i] = new Rectangle(pt.X, pt.Y, p.Sprite.W, p.Sprite.H);
                if (it.Pos != "Custom") taken[it.Pos] = avoid.IsEmpty ? r[i] : Rectangle.Union(avoid, r[i]);
            }
            return r;
        }

        Rectangle ClockRect()
        {
            if (!Spec.Clock) return Rectangle.Empty;
            Sprite cs = ClockSprite();
            if (cs == null) return Rectangle.Empty;
            Point cp = Place(Spec.ClockPos, cs.W, cs.H, Rectangle.Empty, Spec.ClockX, Spec.ClockY);
            return new Rectangle(cp.X, cp.Y, cs.W, cs.H);
        }

        // "화면 전환과 같이" 칸들의 자리 (칸 번호, 자리). 전환 효과 창이 이전·새 그림에 넣어 둘 때
        public List<KeyValuePair<int, Rectangle>> SyncPlacements(QuoteSprite q)
        {
            List<KeyValuePair<int, Rectangle>> l = new List<KeyValuePair<int, Rectangle>>();
            if (q == null) return l;
            Rectangle[] r = Placements(q.Parts, ClockRect());
            for (int i = 0; i < slots.Length && i < q.Parts.Length; i++)
                if (q.Parts[i] != null && slots[i].Item.Appear == "Sync" && !r[i].IsEmpty) l.Add(new KeyValuePair<int, Rectangle>(i, r[i]));
            return l;
        }

        // 글귀 한 칸을 다 보이게 그림 (화면 전환과 같이: 이전·새 그림에 넣어 둘 때)
        public void DrawQuotePart(QuoteSprite q, int index, IntPtr dst, int stride, List<Rectangle> touched)
        {
            QuotePart p = PartOf(q, index);
            if (p == null) return;
            Rectangle[] r = Placements(q.Parts, ClockRect());
            if (index >= r.Length || r[index].IsEmpty) return;
            byte[] tmp = null;
            Blend(dst, stride, p.Sprite, r[index].X, r[index].Y, 255, -1, touched, ref tmp, null);
        }

        void DrawAppearing(IntPtr dst, int stride, Slot sl, QuotePart q, Point p, double since, List<Rectangle> touched, ref byte[] tmp)
        {
            string mode = EffectiveAppear(sl, q);
            if (mode == "Type") { DrawTyped(dst, stride, q, p, since, touched, ref tmp); return; }
            if (mode == "Bounce" || mode == "Scatter") { DrawLetters(dst, stride, sl, q, p, since, touched, ref tmp, mode); return; }
            if (mode == "Pop")
            {
                double k = Math.Min(1, since / 650.0);
                if (k >= 1) { Blend(dst, stride, q.Sprite, p.X, p.Y, 255, -1, touched, ref tmp, null); return; }
                // 살짝 넘쳤다가 제자리로 (easeOutBack)
                double c1 = 1.9, c3 = c1 + 1, x = k - 1;
                double sc = 0.55 + 0.45 * (1 + c3 * x * x * x + c1 * x * x);
                BlendScaled(dst, stride, q.Sprite, p.X + q.Sprite.W / 2.0, p.Y + q.Sprite.H / 2.0, sc, (int)(255 * Math.Min(1, k * 2.5)), touched, ref tmp);
                return;
            }
            double kk = Math.Min(1, since / 1000.0);
            double e = kk * kk * (3 - 2 * kk);
            int a = (int)(255 * e);
            int dx = 0, dy = 0;
            if (mode == "Rise") dy = (int)Math.Round((1 - e) * sl.Px * 1.2);
            if (mode == "Slide")
            {
                double o = 1 - kk; o = o * o * o;     // easeOutCubic
                int dist = (int)(W * 0.12);
                dx = (int)Math.Round(o * dist * (sl.Item.Pos.EndsWith("Right") ? 1 : -1));
                a = (int)(255 * Math.Min(1, kk * 1.8));
            }
            Blend(dst, stride, q.Sprite, p.X + dx, p.Y + dy, a, -1, touched, ref tmp, null);
        }

        // 한 글자씩: 통통 튀며 떨어지기 / 흩어졌다 모이기
        void DrawLetters(IntPtr dst, int stride, Slot sl, QuotePart q, Point p, double since, List<Rectangle> touched, ref byte[] tmp, string mode)
        {
            for (int i = 0; i < q.Chars.Count; i++)
            {
                Rectangle c = q.Chars[i];
                double local, ox = 0, oy = 0;
                int a;
                if (mode == "Bounce")
                {
                    local = (since - i * 55.0) / 650.0;
                    if (local <= 0) continue;
                    if (local > 1) local = 1;
                    oy = -sl.Px * 1.6 * (1 - BounceOut(local));
                    a = (int)(255 * Math.Min(1, local * 3));
                }
                else
                {
                    local = (since - i * 25.0) / 1100.0;
                    if (local <= 0) continue;
                    if (local > 1) local = 1;
                    double o = 1 - local; o = o * o * o;
                    uint h = Hash((uint)(i * 2654435761u) ^ (uint)q.Text.Length ^ (uint)(sl.Index * 7919));
                    double rx = ((h & 0xffff) / 65535.0 - 0.5) * 2, ry = (((h >> 16) & 0xffff) / 65535.0 - 0.5) * 2;
                    ox = rx * W * 0.35 * o; oy = ry * H * 0.35 * o;
                    a = (int)(255 * Math.Min(1, local * 1.6));
                }
                BlendPart(dst, stride, q.Sprite, p.X + (int)Math.Round(ox), p.Y + (int)Math.Round(oy), c.Left, c.Top, c.Right, c.Bottom, touched, ref tmp, a, null);
            }
        }

        static double BounceOut(double x)
        {
            const double n1 = 7.5625, d1 = 2.75;
            if (x < 1 / d1) return n1 * x * x;
            if (x < 2 / d1) { x -= 1.5 / d1; return n1 * x * x + 0.75; }
            if (x < 2.5 / d1) { x -= 2.25 / d1; return n1 * x * x + 0.9375; }
            x -= 2.625 / d1; return n1 * x * x + 0.984375;
        }

        void DrawTyped(IntPtr dst, int stride, QuotePart q, Point p, double since, List<Rectangle> touched, ref byte[] tmp)
        {
            double dur = Math.Max(600, Math.Min(3000, q.PlainLength * 70.0));
            double k = Math.Min(1, since / dur);
            TextLayout L = q.Layout;
            int total = 0;
            foreach (int w in L.Widths) total += w;
            int shown = (int)Math.Round(total * k);
            int n = L.Widths.Length;
            for (int i = 0; i < n && shown > 0; i++)
            {
                int w = Math.Min(shown, L.Widths[i]);
                shown -= L.Widths[i];
                // 줄 하나를 왼쪽부터 보인 만큼만 (외곽선 여유 포함)
                int x0 = Math.Max(0, L.X[i] - L.Pad), x1 = L.X[i] + w + (w >= L.Widths[i] ? L.Pad : 0);
                int y0 = i == 0 ? 0 : L.Y[i], y1 = i == n - 1 ? q.Sprite.H : L.Y[i + 1];
                BlendPart(dst, stride, q.Sprite, p.X, p.Y, x0, y0, x1, y1, touched, ref tmp, 255, null);
            }
        }

        static string Align(string pos)
        {
            return pos == "Custom" ? "Center" : pos.EndsWith("Left") ? "Left" : pos.EndsWith("Right") ? "Right" : "Center";
        }

        // 자리: 모서리·가운데·직접. avoid(같은 자리에 시계·앞 칸이 있으면) 위·아래로 비켜 감
        Point Place(string pos, int w, int h, Rectangle avoid, double cx, double cy)
        {
            if (pos == "Custom")
            {
                int x0 = (int)Math.Round(cx * W - w / 2.0), y0 = (int)Math.Round(cy * H - h / 2.0);
                return new Point(Math.Max(0, Math.Min(W - w, x0)), Math.Max(0, Math.Min(H - h, y0)));
            }
            int x = pos.EndsWith("Left") ? margin : pos.EndsWith("Right") ? W - margin - w : (W - w) / 2;
            bool top = pos.StartsWith("Top");
            int y = top ? margin : H - margin - h;
            if (!avoid.IsEmpty)
            {
                int gap = (int)(textPx * 0.4);
                y = top ? avoid.Bottom + gap : avoid.Top - gap - h;
            }
            return new Point(x, y);
        }

        // ---------------- 시계 ----------------
        Sprite ClockSprite()
        {
            DateTime now = DateTime.Now;
            string hour = Spec.ClockHour;
            int h12 = now.Hour % 12 == 0 ? 12 : now.Hour % 12;
            string time = hour == "24" ? now.ToString("HH:mm") : h12 + ":" + now.ToString("mm");
            string pre = hour == "12ko" ? (now.Hour < 12 ? "오전" : "오후") : "";
            string post = hour == "12en" ? (now.Hour < 12 ? "AM" : "PM") : "";
            string date = Spec.ClockDate ? OverlaySpec.FormatDate(now, Spec.DateFormat) : "";
            string text = pre + "|" + time + "|" + post + "|" + date;
            lock (gate)
            {
                if (text == clockText) return clockSprite;
            }
            List<List<Run>> lines = new List<List<Run>>();
            List<Run> first = new List<Run>();
            if (pre.Length > 0) first.Add(new Run(pre, clockPx * 0.95f, true));
            first.Add(new Run(time, clockPx * 2.6f, true));
            if (post.Length > 0) first.Add(new Run(post, clockPx * 0.95f, true));
            lines.Add(first);
            if (date.Length > 0) lines.Add(new List<Run> { new Run(date, clockPx * 0.95f, false) });
            TextLayout layout;
            Sprite s = null;
            try { s = Fade(RenderRuns(lines, clockFamily, Align(Spec.ClockPos), clockLook, 0, clockPx, out layout), Spec.ClockOpacity); }
            catch (Exception ex)
            {
                // 6.9.7: 시계 글꼴이 망가져도 글귀·장식은 그대로 그려지게 (글귀는 전부터 이렇게 했음)
                if (!clockFailed) { clockFailed = true; Log.Write("시계를 '" + (Spec.ClockFont.Length > 0 ? Spec.ClockFont : "기본") + "' 글꼴로 그리지 못해서 기본 글꼴로 그려요 - " + ex.Message); }
                try { s = Fade(RenderRuns(lines, DefaultFamily, Align(Spec.ClockPos), clockLook, 0, clockPx, out layout), Spec.ClockOpacity); }
                catch (Exception) { s = null; }
            }
            lock (gate) { clockSprite = s; clockText = text; }
            return s;
        }
    }
}
