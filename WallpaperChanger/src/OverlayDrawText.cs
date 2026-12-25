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
    // 글자를 그리기 전: 글꼴 고르기, 줄 바꾸기, 글자마다 자리 재기, 글꼴에 없는 글자를 대신 그릴 글꼴
    // 6.9.6: Overlay.cs 에서 옮김 (내용은 그대로). 필드는 Overlay.cs 에
    public partial class OverlayLayer
    {
        // ---------------- 글꼴 ----------------
        static FontFamily DefaultFamily
        {
            get
            {
                if (defaultFamily != null) return defaultFamily;
                foreach (string name in new string[] { "Malgun Gothic", "맑은 고딕", "Segoe UI", "Arial" })
                {
                    try { defaultFamily = new FontFamily(name); return defaultFamily; } catch (Exception) { }
                }
                defaultFamily = FontFamily.GenericSansSerif;
                return defaultFamily;
            }
        }

        // 이름으로 글꼴 (글꼴 폴더 것 먼저, 그다음 설치된 것, 없으면 기본)
        public static FontFamily FamilyOf(string name)
        {
            if (string.IsNullOrEmpty(name)) return DefaultFamily;
            OverlayFonts.Refresh();
            lock (families)
            {
                FontFamily f;
                if (families.TryGetValue(name, out f)) return f;
                f = OverlayFonts.Find(name);
                if (f == null)
                {
                    try { f = new FontFamily(name); } catch (Exception) { f = DefaultFamily; }
                }
                // 실제로 글꼴을 만들 수 있는지 (망가진 글꼴이면 기본 글꼴로)
                try { using (Font t = new Font(f, 12f, StyleFor(f, false), GraphicsUnit.Pixel)) { } }
                catch (Exception ex) { Log.Write("글꼴을 쓸 수 없어 기본 글꼴로 그려요 (" + name + ") - " + ex.Message); f = DefaultFamily; }
                families[name] = f;
                return f;
            }
        }

        internal static void ClearFontCache() { lock (families) families.Clear(); }

        static FontStyle StyleFor(FontFamily fam, bool bold)
        {
            if (bold && fam.IsStyleAvailable(FontStyle.Bold)) return FontStyle.Bold;
            if (fam.IsStyleAvailable(FontStyle.Regular)) return FontStyle.Regular;
            if (fam.IsStyleAvailable(FontStyle.Bold)) return FontStyle.Bold;
            return FontStyle.Italic;
        }

        // 글꼴의 윗부분 비율 (크기가 다른 글자를 같은 줄에 놓을 때 바닥선을 맞춤)
        static float Ascent(FontFamily fam, FontStyle st)
        {
            try { return fam.GetCellAscent(st) / (float)Math.Max(1, fam.GetEmHeight(st)); }
            catch (Exception) { return 0.8f; }
        }

        List<string> Wrap(string text, FontFamily fam, float px, bool bold, int maxW)
        {
            List<string> result = new List<string>();
            using (Bitmap b = new Bitmap(1, 1))
            using (Graphics g = Graphics.FromImage(b))
            using (Font f = new Font(fam, px, StyleFor(fam, bold), GraphicsUnit.Pixel))
            {
                foreach (string para in text.Split('\n'))
                {
                    string line = "";
                    foreach (string word in para.Split(' '))
                    {
                        string tryLine = line.Length == 0 ? word : line + " " + word;
                        if (line.Length > 0 && g.MeasureString(tryLine, f).Width > maxW) { result.Add(line); line = word; }
                        else line = tryLine;
                        // 띄어쓰기 없이 긴 글(한 단어)이 넘치면 글자 단위로 자름
                        while (g.MeasureString(line, f).Width > maxW && line.Length > 1)
                        {
                            int cut = line.Length - 1;
                            while (cut > 1 && g.MeasureString(line.Substring(0, cut), f).Width > maxW) cut--;
                            if (cut > 0 && cut < line.Length && char.IsLowSurrogate(line[cut]) && char.IsHighSurrogate(line[cut - 1])) cut--;   // 이모지 가운데서 자르지 않음
                            if (cut <= 0) cut = Math.Min(line.Length, 2);
                            result.Add(line.Substring(0, cut));
                            line = line.Substring(cut);
                        }
                    }
                    result.Add(line);
                }
            }
            return result;
        }

        // 글자마다 줄 안에서 왼쪽·오른쪽 자리 (반듯하게 썼을 때)
        // 글자 묶음의 시작 자리 (이모지 같은 두 칸짜리 글자·뒤에 붙는 표시는 한 글자로)
        internal static int[] Elements(string line)
        {
            try { return StringInfo.ParseCombiningCharacters(line); }
            catch (Exception) { int[] r = new int[line.Length]; for (int i = 0; i < r.Length; i++) r[i] = i; return r; }
        }

        // 글자 묶음의 길이
        internal static int ElementLength(int[] starts, int k, int total) { return (k + 1 < starts.Length ? starts[k + 1] : total) - starts[k]; }

        // 글자마다 왼쪽·오른쪽 (글자 묶음의 뒷부분은 폭 0, 앞 글자와 같은 자리). 잴 수 없는 글자가 있으면 앞에서부터 잰 길이로
        static void CharSpans(Graphics g, string line, Font f, out float[] lefts, out float[] rights)
        {
            lefts = new float[line.Length]; rights = new float[line.Length];
            int[] el = Elements(line);
            bool[] tail = new bool[line.Length];
            using (StringFormat sf = (StringFormat)StringFormat.GenericTypographic.Clone())
            {
                sf.FormatFlags |= StringFormatFlags.MeasureTrailingSpaces;
                for (int start = 0; start < el.Length; start += 32)
                {
                    int n = Math.Min(32, el.Length - start);
                    try
                    {
                        CharacterRange[] cr = new CharacterRange[n];
                        for (int k = 0; k < n; k++) cr[k] = new CharacterRange(el[start + k], ElementLength(el, start + k, line.Length));
                        sf.SetMeasurableCharacterRanges(cr);
                        Region[] rg = g.MeasureCharacterRanges(line, f, new RectangleF(0, 0, 100000, 100000), sf);
                        for (int k = 0; k < n; k++)
                        {
                            RectangleF r = rg[k].GetBounds(g);
                            rg[k].Dispose();
                            lefts[el[start + k]] = r.Left; rights[el[start + k]] = r.Right;
                        }
                    }
                    catch (Exception)
                    {
                        // 앞에서부터 그 글자까지 잰 폭으로 (조금 덜 정확하지만 그려짐)
                        for (int k = 0; k < n; k++)
                        {
                            int a = el[start + k], len = ElementLength(el, start + k, line.Length);
                            float l0 = a == 0 ? 0 : g.MeasureString(line.Substring(0, a), f, PointF.Empty, sf).Width;
                            float r0 = g.MeasureString(line.Substring(0, a + len), f, PointF.Empty, sf).Width;
                            lefts[a] = l0; rights[a] = Math.Max(l0, r0);
                        }
                    }
                }
            }
            // 잰 값이 말이 안 되면(글꼴에 없는 이모지 등은 '끝없는 영역'으로 나와 수백만 px 가 됨) 앞에서부터 잰 폭으로 다시
            float limit = f.Size * (line.Length + 4) * 3;
            bool bad = false;
            foreach (int a in el)
                if (float.IsNaN(lefts[a]) || float.IsNaN(rights[a]) || lefts[a] < -f.Size * 2 || rights[a] > limit || rights[a] < lefts[a]) { bad = true; break; }
            if (bad)
                using (StringFormat sf2 = (StringFormat)StringFormat.GenericTypographic.Clone())
                {
                    sf2.FormatFlags |= StringFormatFlags.MeasureTrailingSpaces;
                    float prev = 0;
                    for (int k = 0; k < el.Length; k++)
                    {
                        int a = el[k], len = ElementLength(el, k, line.Length);
                        float r0 = prev;
                        try { r0 = g.MeasureString(line.Substring(0, a + len), f, PointF.Empty, sf2).Width; } catch (Exception) { r0 = prev + f.Size * 0.6f; }
                        if (float.IsNaN(r0) || r0 > limit || r0 < prev) r0 = prev + f.Size * 0.6f;
                        lefts[a] = prev; rights[a] = r0;
                        prev = r0;
                    }
                }
            for (int k = 0; k < el.Length; k++)
            {
                int len = ElementLength(el, k, line.Length);
                for (int j = 1; j < len; j++) { tail[el[k] + j] = true; lefts[el[k] + j] = rights[el[k]]; rights[el[k] + j] = rights[el[k]]; }
            }
            // 빈칸은 폭이 0으로 나올 수 있어서 앞뒤 글자 사이로
            for (int i = 0; i < line.Length; i++)
                if (!tail[i] && rights[i] <= lefts[i])
                {
                    float l = i > 0 ? rights[i - 1] : 0;
                    float r = i + 1 < line.Length && rights[i + 1] > lefts[i + 1] ? lefts[i + 1] : l + f.Size * 0.3f;
                    lefts[i] = l; rights[i] = Math.Max(l, r);
                }
        }

        // 글자마다 그림 안 자리 (줄 안에서 이웃 글자와 가운데에서 나눠 겹치지 않게)
        List<Rectangle> CharBoxes(List<string> lines, FontFamily fam, float px, TextLayout L, Sprite s)
        {
            List<Rectangle> boxes = new List<Rectangle>();
            using (Bitmap b = new Bitmap(1, 1))
            using (Graphics g = Graphics.FromImage(b))
            using (Font f = new Font(fam, px, StyleFor(fam, false), GraphicsUnit.Pixel))
            {
                for (int li = 0; li < lines.Count; li++)
                {
                    string line = lines[li];
                    if (line.Length == 0) continue;
                    float[] lefts, rights;
                    FontFamily[] famAt;
                    LineSpans(g, line, fam, px, false, out lefts, out rights, out famAt);
                    int y0 = li == 0 ? 0 : L.Y[li], y1 = li == lines.Count - 1 ? s.H : L.Y[li + 1];
                    int baseX = L.X[li];
                    // 칸 경계 = 이웃 글자(띄어쓰기 건너뜀) 사이 한가운데 → 띄어쓰기 자리의 빛 번짐도 빠짐없이 어느 한 칸에 들어감
                    List<int> ks = new List<int>(line.Length);
                    foreach (int k in Elements(line)) if (!char.IsWhiteSpace(line[k])) ks.Add(k);   // 6.9.7: 이모지처럼 두 칸짜리도 한 글자로 (예전엔 뒷부분이 따로 움직였음)
                    for (int j = 0; j < ks.Count; j++)
                    {
                        int k = ks[j];
                        double left = j == 0 ? -L.Pad : (rights[ks[j - 1]] + lefts[k]) / 2;
                        double right = j == ks.Count - 1 ? rights[k] + L.Pad : (rights[k] + lefts[ks[j + 1]]) / 2;
                        int x0 = Math.Max(0, baseX + (int)Math.Floor(left)), x1 = Math.Min(s.W, baseX + (int)Math.Ceiling(right));
                        if (j == 0) x0 = Math.Max(0, baseX - L.Pad);
                        if (x1 > x0) boxes.Add(new Rectangle(x0, y0, x1 - x0, y1 - y0));
                    }
                }
            }
            // 이웃 글자 칸이 반올림으로 겹치면 오른쪽 칸을 줄여 한 번씩만 그려지게
            for (int i = 1; i < boxes.Count; i++)
            {
                Rectangle a = boxes[i - 1], c = boxes[i];
                if (a.Top == c.Top && c.Left < a.Right) boxes[i] = Rectangle.FromLTRB(a.Right, c.Top, Math.Max(a.Right, c.Right), c.Bottom);
            }
            return boxes;
        }

        // 글자 한 덩어리 (같은 줄에 크기가 다른 글자: "오후" + "3:05")
        internal class Run
        {
            public string Text; public float Px; public bool Bold;
            public FontFamily Fam;   // 다른 글꼴로 그리는 덩어리 (글꼴에 없는 이모지 등). null = 기본 글꼴
            public bool Joined;      // 앞 덩어리에 바로 붙임 (사이 띄움 없음)
            public Color Tint = Color.Empty;   // 강조 색 (글귀 안 색 표시)
            public Run(string text, float px, bool bold) { Text = text; Px = px; Bold = bold; }
        }

        // 한 줄 → 글꼴별 덩어리 (글꼴에 있는 글자는 그 글꼴, 없는 글자는 대신 그릴 글꼴). 모두 기본 글꼴이면 하나
        // colors: 글자마다 강조 색 (null = 없음). 글꼴이나 색이 바뀌는 곳에서 덩어리를 나눔
        internal static List<Run> LineRuns(string line, FontFamily fam, float px, bool bold, Color[] colors)
        {
            List<Run> r = new List<Run>();
            int pos = 0;
            foreach (KeyValuePair<string, FontFamily> sg in Segments(line, fam))
            {
                string t = sg.Key;
                if (colors == null)
                {
                    Run run = new Run(t, px, bold);
                    run.Fam = sg.Value;
                    run.Joined = r.Count > 0;
                    r.Add(run);
                }
                else
                {
                    int[] el = Elements(t);
                    int start = 0;
                    Color cur = pos < colors.Length ? colors[pos] : Color.Empty;
                    for (int k = 1; k <= el.Length; k++)
                    {
                        int at = k < el.Length ? el[k] : t.Length;
                        Color c = k < el.Length && pos + at < colors.Length ? colors[pos + at] : Color.Empty;
                        if (k < el.Length && c.ToArgb() == cur.ToArgb() && c.IsEmpty == cur.IsEmpty) continue;
                        Run run = new Run(t.Substring(start, at - start), px, bold);
                        run.Fam = sg.Value;
                        run.Tint = char.IsWhiteSpace(run.Text, 0) && run.Text.Trim().Length == 0 ? Color.Empty : cur;
                        run.Joined = r.Count > 0;
                        r.Add(run);
                        start = at; cur = c;
                    }
                }
                pos += t.Length;
            }
            if (r.Count == 0) r.Add(new Run(line, px, bold));
            return r;
        }

        // ---- 글꼴에 없는 글자 (이모지·특수문자) ----
        // 대신 그릴 글꼴들: 이모지·기호는 이모지 글꼴 먼저, 다른 글자는 글자 글꼴 먼저
        static FontFamily[] Fallbacks(int cp)
        {
            if (textFallbacks == null)
            {
                Func<string[], FontFamily[]> make = delegate (string[] names)
                {
                    List<FontFamily> l = new List<FontFamily>();
                    foreach (string n in names)
                        try { l.Add(new FontFamily(n)); } catch (Exception) { }
                    l.Add(DefaultFamily);
                    return l.ToArray();
                };
                symbolFallbacks = make(new string[] { "Segoe UI Emoji", "Segoe UI Symbol", "Malgun Gothic", "Segoe UI", "Yu Gothic", "MS Gothic", "Gadugi", "Segoe UI Historic", "Nirmala UI", "Leelawadee UI" });
                textFallbacks = make(new string[] { "Malgun Gothic", "Segoe UI", "Yu Gothic", "MS Gothic", "Segoe UI Symbol", "Segoe UI Emoji", "Gadugi", "Segoe UI Historic", "Nirmala UI", "Leelawadee UI" });
            }
            bool symbol = cp >= 0x1F000 || (cp >= 0x2190 && cp <= 0x2BFF) || (cp >= 0x3290 && cp <= 0x32FF);
            return symbol ? symbolFallbacks : textFallbacks;
        }

        static int FirstCodePoint(string el)
        {
            if (el.Length >= 2 && char.IsSurrogatePair(el[0], el[1])) return char.ConvertToUtf32(el[0], el[1]);
            return el.Length > 0 ? el[0] : 0;
        }

        // 이 글꼴로 이 글자(한 덩어리)를 그릴 수 있는지. 글꼴의 글자 표가 있으면 그것으로, 없으면 그려 봄 (빈 모양 = 없음)
        internal static bool Draws(FontFamily fam, string el)
        {
            if (fam == null || el.Length == 0) return true;
            int cp = FirstCodePoint(el);
            if (cp < 0x20 || char.IsWhiteSpace(el, 0)) return true;
            if (cp == 0x200D || (cp >= 0xFE00 && cp <= 0xFE0F)) return true;   // 홀로 남은 이음표·모양 고르기 표시
            GlyphCover c = GlyphCover.For(fam);
            if (c != null) return c.Has(cp);
            string key = fam.Name + "\u0001" + el;
            lock (drawCache) { bool b; if (drawCache.TryGetValue(key, out b)) return b; }
            bool ok = false;
            try
            {
                using (GraphicsPath gp = new GraphicsPath())
                {
                    gp.AddString(el, fam, (int)StyleFor(fam, false), 32f, PointF.Empty, StringFormat.GenericTypographic);
                    ok = gp.PointCount > 0;
                }
            }
            catch (Exception) { }
            lock (drawCache) { if (drawCache.Count > 4000) drawCache.Clear(); drawCache[key] = ok; }
            return ok;
        }

        // 기본 글꼴에 없는 글자를 대신 그릴 글꼴 (없으면 null)
        internal static FontFamily FallbackFor(string el, FontFamily main)
        {
            foreach (FontFamily f in Fallbacks(FirstCodePoint(el)))
            {
                if (main != null && string.Equals(f.Name, main.Name, StringComparison.OrdinalIgnoreCase)) continue;
                if (Draws(f, el)) return f;
            }
            return null;
        }

        // 한 줄 → (글자들, 그릴 글꼴) 덩어리. 글꼴: null = 기본 글꼴. 어느 글꼴에도 없는 글자는 기본 글꼴에 둠 (빈칸으로 보임)
        internal static List<KeyValuePair<string, FontFamily>> Segments(string line, FontFamily fam)
        {
            List<KeyValuePair<string, FontFamily>> r = new List<KeyValuePair<string, FontFamily>>();
            if (string.IsNullOrEmpty(line)) return r;
            int[] el = Elements(line);
            System.Text.StringBuilder sb = new System.Text.StringBuilder();
            FontFamily curF = null;
            for (int k = 0; k < el.Length; k++)
            {
                string e = line.Substring(el[k], ElementLength(el, k, line.Length));
                FontFamily f = null;
                if (!Draws(fam, e)) f = FallbackFor(e, fam);
                if (char.IsWhiteSpace(e, 0) && sb.Length > 0) f = curF;   // 빈칸은 앞 덩어리에 붙임
                if (sb.Length > 0 && f != curF) { r.Add(new KeyValuePair<string, FontFamily>(sb.ToString(), curF)); sb.Length = 0; }
                curF = f;
                sb.Append(e);
            }
            if (sb.Length > 0) r.Add(new KeyValuePair<string, FontFamily>(sb.ToString(), curF));
            return r;
        }

        // 덩어리 폭 (뒤 빈칸까지). 말이 안 되는 값이면 글자 수로 어림
        static float SegWidth(Graphics g, string text, Font f)
        {
            if (text.Length == 0) return 0;
            float w;
            using (StringFormat sf = (StringFormat)StringFormat.GenericTypographic.Clone())
            {
                sf.FormatFlags |= StringFormatFlags.MeasureTrailingSpaces;
                try { w = g.MeasureString(text, f, PointF.Empty, sf).Width; } catch (Exception) { w = float.NaN; }
            }
            if (float.IsNaN(w) || w < 0 || w > f.Size * (text.Length + 2) * 3) w = f.Size * 0.6f * text.Length;
            return w;
        }

        // 한 줄의 글자마다 왼쪽·오른쪽 자리와 그릴 글꼴 (글꼴에 없는 글자는 대신 그릴 글꼴로 잼)
        static void LineSpans(Graphics g, string line, FontFamily fam, float px, bool bold, out float[] lefts, out float[] rights, out FontFamily[] famAt)
        {
            famAt = new FontFamily[line.Length];
            List<KeyValuePair<string, FontFamily>> segs = Segments(line, fam);
            if (segs.Count <= 1 && (segs.Count == 0 || segs[0].Value == null))
            {
                using (Font f = new Font(fam, px, StyleFor(fam, bold), GraphicsUnit.Pixel)) CharSpans(g, line, f, out lefts, out rights);
                return;
            }
            lefts = new float[line.Length]; rights = new float[line.Length];
            float x = 0;
            int at = 0;
            foreach (KeyValuePair<string, FontFamily> sg in segs)
            {
                FontFamily sf = sg.Value ?? fam;
                using (Font f = new Font(sf, px, StyleFor(sf, bold), GraphicsUnit.Pixel))
                {
                    float[] l2, r2;
                    CharSpans(g, sg.Key, f, out l2, out r2);
                    for (int j = 0; j < sg.Key.Length; j++)
                    {
                        lefts[at + j] = x + l2[j]; rights[at + j] = x + r2[j];
                        famAt[at + j] = sg.Value;
                    }
                    x += SegWidth(g, sg.Key, f);
                }
                at += sg.Key.Length;
            }
        }

        // 다른 글꼴 덩어리를 모양으로 (안 되면 글자마다 대신 그릴 글꼴로)
        static void AddRun(GraphicsPath path, string text, FontFamily fam, FontStyle st, float px, PointF at)
        {
            using (GraphicsPath gp = new GraphicsPath())
            {
                try { gp.AddString(text, fam, (int)st, px, at, StringFormat.GenericTypographic); } catch (Exception) { }
                if (gp.PointCount > 0) path.AddPath(gp, false);
            }
        }

        // 글자 하나를 모양으로. 글꼴에 없으면 대신 그릴 글꼴들로. 하나도 안 되면 false. used = 실제로 그린 글꼴
        static bool AddGlyph(GraphicsPath gp, string glyph, FontFamily fam, FontStyle st, float px, out FontFamily used)
        {
            used = fam;
            if (glyph.Length == 0 || char.IsWhiteSpace(glyph, 0)) return false;
            if (Draws(fam, glyph))
            {
                try { gp.AddString(glyph, fam, (int)st, px, new PointF(0, 0), StringFormat.GenericTypographic); } catch (Exception) { }
                if (gp.PointCount > 0) return true;
            }
            foreach (FontFamily f in Fallbacks(FirstCodePoint(glyph)))
            {
                if (string.Equals(f.Name, fam.Name, StringComparison.OrdinalIgnoreCase) || !Draws(f, glyph)) continue;
                try
                {
                    gp.Reset();
                    gp.AddString(glyph, f, (int)StyleFor(f, false), px, new PointF(0, 0), StringFormat.GenericTypographic);
                    if (gp.PointCount > 0) { used = f; return true; }
                }
                catch (Exception) { }
            }
            gp.Reset();
            return false;
        }

        // 이 컴퓨터의 어느 글꼴로든 이 글자(한 덩어리)를 그릴 수 있는지 (이모티콘 고르기에서 못 그리는 새 이모지 숨기기용)
        public static bool CanDraw(string el)
        {
            if (string.IsNullOrEmpty(el)) return false;
            try
            {
                foreach (FontFamily f in Fallbacks(FirstCodePoint(el))) if (Draws(f, el)) return true;
            }
            catch (Exception) { }
            return false;
        }

        // 글자 하나의 모양이 말이 되는 크기·자리인지 (글자 크기의 몇 배 안)
        static bool SaneGlyph(GraphicsPath gp, float px)
        {
            try
            {
                RectangleF b = gp.GetBounds();
                float lim = Math.Max(8f, px) * 6f;
                return !float.IsNaN(b.X) && !float.IsNaN(b.Y) && Math.Abs(b.X) < lim && Math.Abs(b.Y) < lim && b.Width < lim && b.Height < lim;
            }
            catch (Exception) { return false; }
        }

        // 글귀 고치기 창용: 글꼴에 없는 글자들(missing)과 그중 어느 글꼴로도 못 그리는 글자들(undrawable)
        public static void GlyphReport(string fontName, string text, out string[] missing, out string[] undrawable)
        {
            List<string> m = new List<string>(), u = new List<string>();
            try
            {
                FontFamily fam = FamilyOf(fontName);
                string t = (text ?? "").Replace("\r", "").Replace("\n", " ");
                int[] el = Elements(t);
                for (int k = 0; k < el.Length; k++)
                {
                    string e = t.Substring(el[k], ElementLength(el, k, t.Length));
                    if (Draws(fam, e)) continue;
                    if (!m.Contains(e)) m.Add(e);
                    if (FallbackFor(e, fam) == null && !u.Contains(e)) u.Add(e);
                }
            }
            catch (Exception) { }
            missing = m.ToArray(); undrawable = u.ToArray();
        }
    }
}
