using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;

namespace WallpaperChanger
{
    // ------------------------------------------------------------------
    // 색 이모지: 윈도우 이모지 글꼴(seguiemj.ttf)의 색 정보(COLR·CPAL)와 글자 모양(glyf)을 직접 읽어 GDI+ 로 칠함
    //  (GDI·GDI+ 는 글꼴을 한 색으로만 그려서, 색 조각을 하나하나 칠함)
    //  COLR 0판(색 조각 겹치기)과 1판(조각 + 그라데이션·변형)을 읽음. 1판의 둥근·돌아가는 그라데이션은 비슷하게만 그림
    //  글꼴 파일은 쓸 때만 열고(필요한 표와 쓰는 글자 모양만 읽음) 다 쓰면 닫아서 메모리에 남기지 않음
    // ------------------------------------------------------------------
    internal sealed class ColorFont : IDisposable
    {
        public static string FamilyName = "Segoe UI Emoji";   // 이 글꼴로 대신 그리는 글자를 색으로
        public static string PathOverride = null;               // 시험용 (null = 윈도우 글꼴 폴더의 seguiemj.ttf)
        static bool logged;

        public static bool IsColorFamily(FontFamily f)
        {
            try { return f != null && string.Equals(f.Name, FamilyName, StringComparison.OrdinalIgnoreCase); }
            catch (Exception) { return false; }
        }

        static string FontPath()
        {
            if (PathOverride != null) return File.Exists(PathOverride) ? PathOverride : null;
            try
            {
                string p = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Fonts), "seguiemj.ttf");
                if (File.Exists(p)) return p;
                p = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), "Fonts\\seguiemj.ttf");
                if (File.Exists(p)) return p;
            }
            catch (Exception) { }
            return null;
        }

        // 열기 (없거나 색 정보가 없으면 null)
        public static ColorFont Open()
        {
            string p = FontPath();
            if (p == null) return null;
            ColorFont c = new ColorFont();
            try
            {
                if (c.Load(p)) return c;
            }
            catch (Exception ex) { if (!logged) { logged = true; Log.Write("색 이모지 글꼴을 읽지 못했어요 - " + ex.Message); } }
            c.Dispose();
            return null;
        }

        FileStream fs;
        long fontStart;
        int upem = 2048, numGlyphs;
        bool longLoca;
        uint[] loca;
        long glyfOff;
        byte[] colr, cpal, cmap;
        Color[] palette = new Color[0];
        // COLR 0판
        int numBase0, baseOff0, layerOff0, numLayers0;
        // COLR 1판
        int baseList1, layerList1;
        // cmap
        int cmap12 = -1, cmap4 = -1, cmap14 = -1;
        readonly Dictionary<int, GraphicsPath> glyphs = new Dictionary<int, GraphicsPath>();
        readonly Dictionary<string, Entry> entries = new Dictionary<string, Entry>();

        class Entry { public int Kind; public int PaintOff; public GraphicsPath Silhouette; }

        public int UnitsPerEm { get { return upem; } }

        public void Dispose()
        {
            if (fs != null) { try { fs.Dispose(); } catch (Exception) { } fs = null; }
            foreach (GraphicsPath p in glyphs.Values) if (p != null) p.Dispose();
            glyphs.Clear();
            foreach (Entry e in entries.Values) if (e.Silhouette != null) e.Silhouette.Dispose();
            entries.Clear();
            colr = cpal = cmap = null; loca = null;
        }

        byte[] ReadAt(long off, int len)
        {
            if (len <= 0) return new byte[0];
            byte[] b = new byte[len];
            fs.Seek(off, SeekOrigin.Begin);
            int got = 0;
            while (got < len) { int n = fs.Read(b, got, len - got); if (n <= 0) break; got += n; }
            if (got < len) Array.Resize(ref b, got);
            return b;
        }

        static int U16(byte[] d, int i) { return (d[i] << 8) | d[i + 1]; }
        static short S16(byte[] d, int i) { return (short)((d[i] << 8) | d[i + 1]); }
        static uint U32(byte[] d, int i) { return ((uint)d[i] << 24) | ((uint)d[i + 1] << 16) | ((uint)d[i + 2] << 8) | d[i + 3]; }
        static int U24(byte[] d, int i) { return (d[i] << 16) | (d[i + 1] << 8) | d[i + 2]; }
        static float F2Dot14(byte[] d, int i) { return S16(d, i) / 16384f; }
        static float Fixed(byte[] d, int i) { return (int)U32(d, i) / 65536f; }

        bool Load(string path)
        {
            fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete, 4096, FileOptions.RandomAccess);
            byte[] head = ReadAt(0, 12);
            if (head.Length < 12) return false;
            fontStart = 0;
            if (head[0] == 't' && head[1] == 't' && head[2] == 'c' && head[3] == 'f')
            {
                byte[] t = ReadAt(12, 4);
                fontStart = U32(t, 0);
                head = ReadAt(fontStart, 12);
            }
            int numTables = U16(head, 4);
            byte[] dir = ReadAt(fontStart + 12, numTables * 16);
            Dictionary<string, long[]> tables = new Dictionary<string, long[]>();
            for (int r = 0; r < numTables && r * 16 + 16 <= dir.Length; r++)
            {
                int i = r * 16;
                string tag = new string(new char[] { (char)dir[i], (char)dir[i + 1], (char)dir[i + 2], (char)dir[i + 3] });
                tables[tag] = new long[] { U32(dir, i + 8), U32(dir, i + 12) };
            }
            foreach (string need in new string[] { "head", "maxp", "loca", "glyf", "cmap", "COLR", "CPAL" })
                if (!tables.ContainsKey(need)) return false;
            byte[] hd = ReadAt(tables["head"][0], 54);
            upem = Math.Max(16, U16(hd, 18));
            longLoca = S16(hd, 50) != 0;
            byte[] mx = ReadAt(tables["maxp"][0], 6);
            numGlyphs = U16(mx, 4);
            byte[] lc = ReadAt(tables["loca"][0], (int)tables["loca"][1]);
            loca = new uint[numGlyphs + 1];
            for (int i = 0; i <= numGlyphs; i++)
            {
                if (longLoca) loca[i] = i * 4 + 4 <= lc.Length ? U32(lc, i * 4) : 0;
                else loca[i] = i * 2 + 2 <= lc.Length ? (uint)U16(lc, i * 2) * 2 : 0;
            }
            glyfOff = tables["glyf"][0];
            cmap = ReadAt(tables["cmap"][0], (int)tables["cmap"][1]);
            colr = ReadAt(tables["COLR"][0], (int)tables["COLR"][1]);
            cpal = ReadAt(tables["CPAL"][0], (int)tables["CPAL"][1]);
            ReadCmap();
            ReadCpal();
            int version = U16(colr, 0);
            numBase0 = U16(colr, 2); baseOff0 = (int)U32(colr, 4); layerOff0 = (int)U32(colr, 8); numLayers0 = U16(colr, 12);
            if (version >= 1 && colr.Length >= 34)
            {
                baseList1 = (int)U32(colr, 14);
                layerList1 = (int)U32(colr, 18);
            }
            if (!logged)
            {
                logged = true;
                int n1 = baseList1 > 0 ? (int)U32(colr, baseList1) : 0;
                Log.Write("색 이모지 글꼴: " + Path.GetFileName(path) + " (COLR " + version + "판, 조각 겹치기 " + numBase0 + "개, 그라데이션형 " + n1 + "개, 글자 " + numGlyphs + "개)");
            }
            return (numBase0 > 0 || baseList1 > 0) && palette.Length > 0;
        }

        void ReadCpal()
        {
            int numEntries = U16(cpal, 2), numPalettes = U16(cpal, 4);
            int recOff = (int)U32(cpal, 8);
            if (numPalettes < 1) return;
            int first = U16(cpal, 12);   // 첫 팔레트의 시작 번호
            palette = new Color[numEntries];
            for (int i = 0; i < numEntries; i++)
            {
                int at = recOff + (first + i) * 4;
                if (at + 4 > cpal.Length) break;
                palette[i] = Color.FromArgb(cpal[at + 3], cpal[at + 2], cpal[at + 1], cpal[at]);   // B G R A
            }
        }

        void ReadCmap()
        {
            int num = U16(cmap, 2);
            for (int i = 0; i < num; i++)
            {
                int rec = 4 + i * 8;
                int plat = U16(cmap, rec), enc = U16(cmap, rec + 2);
                int sub = (int)U32(cmap, rec + 4);
                if (sub + 2 > cmap.Length) continue;
                int fmt = U16(cmap, sub);
                if (fmt == 12 && (plat == 0 || (plat == 3 && enc == 10)) && cmap12 < 0) cmap12 = sub;
                if (fmt == 4 && (plat == 0 || (plat == 3 && enc == 1)) && cmap4 < 0) cmap4 = sub;
                if (fmt == 14 && plat == 0 && enc == 5) cmap14 = sub;
            }
        }

        int GlyphOf(int cp)
        {
            if (cmap12 >= 0)
            {
                long n = U32(cmap, cmap12 + 12);
                int lo = 0, hi = (int)n - 1;
                while (lo <= hi)
                {
                    int mid = (lo + hi) >> 1;
                    int at = cmap12 + 16 + mid * 12;
                    uint a = U32(cmap, at), b = U32(cmap, at + 4);
                    if (cp < a) hi = mid - 1;
                    else if (cp > b) lo = mid + 1;
                    else return (int)(U32(cmap, at + 8) + (cp - a));
                }
                return 0;
            }
            if (cmap4 >= 0 && cp <= 0xFFFF)
            {
                int s = cmap4;
                int segX2 = U16(cmap, s + 6), seg = segX2 / 2;
                int endAt = s + 14, startAt = endAt + segX2 + 2, deltaAt = startAt + segX2, rangeAt = deltaAt + segX2;
                for (int i = 0; i < seg; i++)
                {
                    int end = U16(cmap, endAt + i * 2);
                    if (cp > end) continue;
                    int start = U16(cmap, startAt + i * 2);
                    if (cp < start) return 0;
                    int delta = U16(cmap, deltaAt + i * 2), ro = U16(cmap, rangeAt + i * 2);
                    if (ro == 0) return (cp + delta) & 0xFFFF;
                    int addr = rangeAt + i * 2 + ro + 2 * (cp - start);
                    int g = addr + 1 < cmap.Length ? U16(cmap, addr) : 0;
                    return g == 0 ? 0 : (g + delta) & 0xFFFF;
                }
            }
            return 0;
        }

        // 이모지 모양 고르기 표시(FE0F)가 붙었을 때 따로 정한 글자 (없으면 -1)
        int GlyphOfVS(int cp, int vs)
        {
            if (cmap14 < 0) return -1;
            int s = cmap14;
            long n = U32(cmap, s + 6);
            for (int i = 0; i < n; i++)
            {
                int rec = s + 10 + i * 11;
                if (rec + 11 > cmap.Length) break;
                int sel = U24(cmap, rec);
                if (sel != vs) continue;
                int nonDef = (int)U32(cmap, rec + 7);
                if (nonDef == 0) return -1;
                int at = s + nonDef;
                long m = U32(cmap, at);
                int lo = 0, hi = (int)m - 1;
                while (lo <= hi)
                {
                    int mid = (lo + hi) >> 1;
                    int r = at + 4 + mid * 5;
                    int u = U24(cmap, r);
                    if (cp < u) hi = mid - 1; else if (cp > u) lo = mid + 1; else return U16(cmap, r + 3);
                }
                return -1;
            }
            return -1;
        }

        // 색 정보: Kind 1 = 0판, 2 = 1판
        //  둘 다 있으면 0판(평면 색 조각)을 씀: 1판의 섞기(곱하기·겹치기 등)는 GDI+ 로 똑같이 그릴 수 없어서 색이 어둡게 나올 수 있음
        bool ColorOf(int gid, out int kind, out int paintOff)
        {
            kind = 0; paintOff = 0;
            if (gid <= 0) return false;
            if (numBase0 > 0)
            {
                int lo = 0, hi = numBase0 - 1;
                while (lo <= hi)
                {
                    int mid = (lo + hi) >> 1;
                    int at = baseOff0 + mid * 6;
                    int g = U16(colr, at);
                    if (gid < g) hi = mid - 1; else if (gid > g) lo = mid + 1;
                    else { kind = 1; paintOff = at; return true; }
                }
            }
            if (baseList1 > 0)
            {
                long n = U32(colr, baseList1);
                int lo = 0, hi = (int)n - 1;
                while (lo <= hi)
                {
                    int mid = (lo + hi) >> 1;
                    int at = baseList1 + 4 + mid * 6;
                    int g = U16(colr, at);
                    if (gid < g) hi = mid - 1; else if (gid > g) lo = mid + 1;
                    else { kind = 2; paintOff = baseList1 + (int)U32(colr, at + 2); return true; }
                }
            }
            return false;
        }

        Entry Find(string el)
        {
            Entry e;
            if (entries.TryGetValue(el, out e)) return e;
            e = new Entry();
            entries[el] = e;
            if (string.IsNullOrEmpty(el)) return e;
            int cp = char.IsSurrogatePair(el, 0) ? char.ConvertToUtf32(el, 0) : el[0];
            bool vs16 = el.IndexOf('️') >= 0;
            List<int> cands = new List<int>();
            int g16 = GlyphOfVS(cp, 0xFE0F);
            int g0 = GlyphOf(cp);
            if (vs16 && g16 > 0) cands.Add(g16);
            if (g0 > 0) cands.Add(g0);
            if (g16 > 0 && !cands.Contains(g16)) cands.Add(g16);
            foreach (int g in cands)
            {
                int kind, off;
                if (ColorOf(g, out kind, out off)) { e.Kind = kind; e.PaintOff = off; break; }
            }
            if (e.Kind == 0) return e;
            try
            {
                List<GraphicsPath> parts = new List<GraphicsPath>();
                using (Matrix id = new Matrix()) Walk(e, null, id, Color.Black, parts);
                GraphicsPath sil = new GraphicsPath(FillMode.Winding);
                foreach (GraphicsPath p in parts) { if (p.PointCount > 0) sil.AddPath(p, false); p.Dispose(); }
                if (sil.PointCount == 0) { sil.Dispose(); e.Kind = 0; }
                else e.Silhouette = sil;
            }
            catch (Exception) { e.Kind = 0; }
            if (entries.Count > 600) { TrimCache(); entries[el] = e; }
            return e;
        }

        void TrimCache()
        {
            foreach (Entry x in entries.Values) if (x.Silhouette != null) x.Silhouette.Dispose();
            entries.Clear();
            foreach (GraphicsPath p in glyphs.Values) if (p != null) p.Dispose();
            glyphs.Clear();
        }

        // 이 글자(한 덩어리)를 색으로 그릴 수 있는지
        public bool Has(string el) { return Find(el).Kind != 0; }

        // 색 조각 전체의 바깥 모양 (글꼴 단위, 위가 +y). 없으면 null. 돌려준 것은 복사본
        public GraphicsPath Silhouette(string el)
        {
            Entry e = Find(el);
            return e.Silhouette == null ? null : (GraphicsPath)e.Silhouette.Clone();
        }

        public RectangleF Bounds(string el)
        {
            Entry e = Find(el);
            return e.Silhouette == null ? RectangleF.Empty : e.Silhouette.GetBounds();
        }

        // 그리기: place = 글꼴 단위 → 그릴 곳 (위아래 뒤집기 포함). fg = 글꼴이 '글자 색'으로 둔 조각의 색
        public void Draw(Graphics g, string el, Matrix place, Color fg)
        {
            Entry e = Find(el);
            if (e.Kind == 0) return;
            GraphicsState st = g.Save();
            try { Walk(e, g, place, fg, null); }
            catch (Exception) { }
            finally { g.Restore(st); }
        }

        // 그리기(g) 또는 바깥 모양 모으기(collect)
        void Walk(Entry e, Graphics g, Matrix m, Color fg, List<GraphicsPath> collect)
        {
            if (e.Kind == 1)
            {
                int first = U16(colr, e.PaintOff + 2), count = U16(colr, e.PaintOff + 4);
                for (int i = 0; i < count; i++)
                {
                    if (first + i >= numLayers0) break;
                    int at = layerOff0 + (first + i) * 4;
                    if (at + 4 > colr.Length) break;
                    int gid = U16(colr, at), pi = U16(colr, at + 2);
                    GraphicsPath p = GlyphPath(gid, m);
                    if (p == null) continue;
                    if (collect != null) { collect.Add(p); continue; }
                    using (p)
                    using (SolidBrush b = new SolidBrush(PaletteColor(pi, 1f, fg))) g.FillPath(b, p);
                }
                return;
            }
            Render(e.PaintOff, g, m, fg, collect, 0);
        }

        Color PaletteColor(int index, float alpha, Color fg)
        {
            Color c = index == 0xFFFF ? fg : index < palette.Length ? palette[index] : Color.Black;
            int a = (int)Math.Round(c.A * Math.Max(0f, Math.Min(1f, alpha)));
            return Color.FromArgb(Math.Max(0, Math.Min(255, a)), c.R, c.G, c.B);
        }

        GraphicsPath GlyphPath(int gid, Matrix m)
        {
            GraphicsPath src = Glyph(gid, 0);
            if (src == null || src.PointCount == 0) return null;
            GraphicsPath p = (GraphicsPath)src.Clone();
            p.Transform(m);
            return p;
        }

        // ---- 1판 그림 나무
        void Render(int off, Graphics g, Matrix m, Color fg, List<GraphicsPath> collect, int depth)
        {
            if (depth > 40 || off <= 0 || off >= colr.Length) return;
            int fmt = colr[off];
            switch (fmt)
            {
                case 1:   // 여러 조각
                    {
                        int n = colr[off + 1];
                        int first = (int)U32(colr, off + 2);
                        for (int i = 0; i < n; i++) Render(LayerPaint(first + i), g, m, fg, collect, depth + 1);
                        return;
                    }
                case 10:  // 글자 모양 안을 칠함
                    {
                        int child = off + U24(colr, off + 1);
                        int gid = U16(colr, off + 4);
                        GraphicsPath p = GlyphPath(gid, m);
                        if (p == null) return;
                        if (collect != null) { collect.Add(p); return; }
                        using (p) Fill(child, g, m, fg, p, depth + 1);
                        return;
                    }
                case 11:  // 다른 색 글자
                    {
                        int kind, poff;
                        if (ColorOf(U16(colr, off + 1), out kind, out poff))
                        {
                            Entry sub = new Entry(); sub.Kind = kind; sub.PaintOff = poff;
                            Walk(sub, g, m, fg, collect);
                        }
                        return;
                    }
                case 32:  // 합치기 (보통 겹쳐 그리기로)
                    {
                        int src = off + U24(colr, off + 1), mode = colr[off + 4], back = off + U24(colr, off + 5);
                        if (mode != 1) Render(back, g, m, fg, collect, depth + 1);
                        if (mode != 2 && mode != 0) Render(src, g, m, fg, collect, depth + 1);
                        return;
                    }
                default:
                    {
                        Matrix t;
                        int child;
                        if (TransformOf(off, out t, out child))
                        {
                            using (t)
                            using (Matrix m2 = m.Clone())
                            {
                                m2.Multiply(t, MatrixOrder.Prepend);
                                Render(child, g, m2, fg, collect, depth + 1);
                            }
                        }
                        return;
                    }
            }
        }

        int LayerPaint(int index)
        {
            if (layerList1 <= 0) return 0;
            long n = U32(colr, layerList1);
            if (index < 0 || index >= n) return 0;
            return layerList1 + (int)U32(colr, layerList1 + 4 + index * 4);
        }

        // 변형 칠하기(12~31)면 변형과 아래 칠하기 위치
        bool TransformOf(int off, out Matrix t, out int child)
        {
            t = null; child = 0;
            int fmt = colr[off];
            if (fmt < 12 || fmt > 31) return false;
            child = off + U24(colr, off + 1);
            int a = off + 4;
            switch (fmt)
            {
                case 12: case 13:
                    {
                        int to = off + U24(colr, off + 4);
                        t = new Matrix(Fixed(colr, to), Fixed(colr, to + 4), Fixed(colr, to + 8), Fixed(colr, to + 12), Fixed(colr, to + 16), Fixed(colr, to + 20));
                        return true;
                    }
                case 14: case 15:
                    t = new Matrix(1, 0, 0, 1, S16(colr, a), S16(colr, a + 2)); return true;
                case 16: case 17:
                    t = new Matrix(F2Dot14(colr, a), 0, 0, F2Dot14(colr, a + 2), 0, 0); return true;
                case 18: case 19:
                    t = Around(new Matrix(F2Dot14(colr, a), 0, 0, F2Dot14(colr, a + 2), 0, 0), S16(colr, a + 4), S16(colr, a + 6)); return true;
                case 20: case 21:
                    { float s = F2Dot14(colr, a); t = new Matrix(s, 0, 0, s, 0, 0); return true; }
                case 22: case 23:
                    { float s = F2Dot14(colr, a); t = Around(new Matrix(s, 0, 0, s, 0, 0), S16(colr, a + 2), S16(colr, a + 4)); return true; }
                case 24: case 25:
                    t = Rot(F2Dot14(colr, a)); return true;
                case 26: case 27:
                    t = Around(Rot(F2Dot14(colr, a)), S16(colr, a + 2), S16(colr, a + 4)); return true;
                case 28: case 29:
                    t = Skew(F2Dot14(colr, a), F2Dot14(colr, a + 2)); return true;
                case 30: case 31:
                    t = Around(Skew(F2Dot14(colr, a), F2Dot14(colr, a + 2)), S16(colr, a + 4), S16(colr, a + 6)); return true;
            }
            return false;
        }

        static Matrix Rot(float halfTurns)
        {
            double r = halfTurns * Math.PI;
            float c = (float)Math.Cos(r), s = (float)Math.Sin(r);
            return new Matrix(c, s, -s, c, 0, 0);
        }

        static Matrix Skew(float xHalfTurns, float yHalfTurns)
        {
            float tx = (float)Math.Tan(xHalfTurns * Math.PI), ty = (float)Math.Tan(yHalfTurns * Math.PI);
            return new Matrix(1, ty, -tx, 1, 0, 0);
        }

        // 가운데(cx, cy)를 기준으로
        static Matrix Around(Matrix inner, float cx, float cy)
        {
            Matrix t = new Matrix(1, 0, 0, 1, cx, cy);
            t.Multiply(inner, MatrixOrder.Prepend);
            inner.Dispose();
            using (Matrix back = new Matrix(1, 0, 0, 1, -cx, -cy)) t.Multiply(back, MatrixOrder.Prepend);
            return t;
        }

        // 글자 모양(clip, 이미 그릴 곳 좌표) 안을 칠하기 off 로 칠함. m = 칠하기의 좌표 (그라데이션 위치용)
        void Fill(int off, Graphics g, Matrix m, Color fg, GraphicsPath clip, int depth)
        {
            if (depth > 40 || off <= 0 || off >= colr.Length) return;
            int fmt = colr[off];
            switch (fmt)
            {
                case 2: case 3:
                    using (SolidBrush b = new SolidBrush(PaletteColor(U16(colr, off + 1), F2Dot14(colr, off + 3), fg))) g.FillPath(b, clip);
                    return;
                case 4: case 5:
                    LinearFill(off, fmt == 5, g, m, fg, clip);
                    return;
                case 6: case 7:
                    RadialFill(off, fmt == 7, g, m, fg, clip);
                    return;
                case 8: case 9:
                    {
                        // 돌아가는 그라데이션: 색들의 가운데 색으로
                        ColorStop[] stops = ColorLine(off + U24(colr, off + 1), fmt == 9, fg);
                        if (stops.Length > 0) using (SolidBrush b = new SolidBrush(At(stops, 0.5f))) g.FillPath(b, clip);
                        return;
                    }
                default:
                    {
                        Matrix t;
                        int child;
                        if (TransformOf(off, out t, out child))
                        {
                            using (t)
                            using (Matrix m2 = m.Clone())
                            {
                                m2.Multiply(t, MatrixOrder.Prepend);
                                Fill(child, g, m2, fg, clip, depth + 1);
                            }
                            return;
                        }
                        // 글자 모양 안에 다시 조각들: 모양으로 잘라 그림
                        GraphicsState st = g.Save();
                        try
                        {
                            g.SetClip(clip, CombineMode.Intersect);
                            Render(off, g, m, fg, null, depth + 1);
                        }
                        finally { g.Restore(st); }
                        return;
                    }
            }
        }

        struct ColorStop { public float T; public Color C; }

        ColorStop[] ColorLine(int at, bool var, Color fg)
        {
            if (at <= 0 || at + 3 > colr.Length) return new ColorStop[0];
            int n = U16(colr, at + 1);
            int size = var ? 10 : 6;
            List<ColorStop> l = new List<ColorStop>();
            for (int i = 0; i < n; i++)
            {
                int s = at + 3 + i * size;
                if (s + 6 > colr.Length) break;
                ColorStop c;
                c.T = F2Dot14(colr, s);
                c.C = PaletteColor(U16(colr, s + 2), F2Dot14(colr, s + 4), fg);
                l.Add(c);
            }
            l.Sort(delegate (ColorStop a, ColorStop b) { return a.T.CompareTo(b.T); });
            return l.ToArray();
        }

        static Color At(ColorStop[] s, float t)
        {
            if (s.Length == 0) return Color.Transparent;
            if (t <= s[0].T) return s[0].C;
            if (t >= s[s.Length - 1].T) return s[s.Length - 1].C;
            for (int i = 1; i < s.Length; i++)
                if (t <= s[i].T)
                {
                    float span = s[i].T - s[i - 1].T;
                    float k = span <= 1e-6f ? 1f : (t - s[i - 1].T) / span;
                    Color a = s[i - 1].C, b = s[i].C;
                    return Color.FromArgb((int)(a.A + (b.A - a.A) * k), (int)(a.R + (b.R - a.R) * k), (int)(a.G + (b.G - a.G) * k), (int)(a.B + (b.B - a.B) * k));
                }
            return s[s.Length - 1].C;
        }

        static PointF Map(Matrix m, float x, float y)
        {
            PointF[] p = { new PointF(x, y) };
            m.TransformPoints(p);
            return p[0];
        }

        // 곧은 그라데이션 (p0→p1, p2 로 기울기). 끝 밖은 끝 색으로
        void LinearFill(int off, bool var, Graphics g, Matrix m, Color fg, GraphicsPath clip)
        {
            ColorStop[] stops = ColorLine(off + U24(colr, off + 1), var, fg);
            if (stops.Length == 0) return;
            float x0 = S16(colr, off + 4), y0 = S16(colr, off + 6), x1 = S16(colr, off + 8), y1 = S16(colr, off + 10), x2 = S16(colr, off + 12), y2 = S16(colr, off + 14);
            // p1 을 p0→p2 에 수직인 방향으로 (색이 같은 줄은 p0p2 와 나란함)
            float dx = x2 - x0, dy = y2 - y0;
            float px = -dy, py = dx;
            float len2 = px * px + py * py;
            float ex = x1, ey = y1;
            if (len2 > 1e-6f)
            {
                float k = ((x1 - x0) * px + (y1 - y0) * py) / len2;
                ex = x0 + px * k; ey = y0 + py * k;
            }
            PointF a = Map(m, x0, y0), b = Map(m, ex, ey);
            float vx = b.X - a.X, vy = b.Y - a.Y, vl = vx * vx + vy * vy;
            if (vl < 1e-6f || stops.Length == 1) { using (SolidBrush sb = new SolidBrush(stops[stops.Length - 1].C)) g.FillPath(sb, clip); return; }
            RectangleF box = clip.GetBounds();
            float tmin = float.MaxValue, tmax = float.MinValue;
            foreach (PointF c in new PointF[] { new PointF(box.Left, box.Top), new PointF(box.Right, box.Top), new PointF(box.Left, box.Bottom), new PointF(box.Right, box.Bottom) })
            {
                float t = ((c.X - a.X) * vx + (c.Y - a.Y) * vy) / vl;
                tmin = Math.Min(tmin, t); tmax = Math.Max(tmax, t);
            }
            tmin = Math.Min(tmin, stops[0].T) - 0.01f; tmax = Math.Max(tmax, stops[stops.Length - 1].T) + 0.01f;
            PointF pa = new PointF(a.X + vx * tmin, a.Y + vy * tmin), pb = new PointF(a.X + vx * tmax, a.Y + vy * tmax);
            const int N = 24;
            Color[] cols = new Color[N + 1];
            float[] pos = new float[N + 1];
            for (int i = 0; i <= N; i++) { pos[i] = i / (float)N; cols[i] = At(stops, tmin + (tmax - tmin) * pos[i]); }
            try
            {
                using (LinearGradientBrush br = new LinearGradientBrush(pa, pb, cols[0], cols[N]))
                {
                    ColorBlend cb = new ColorBlend(N + 1);
                    cb.Colors = cols; cb.Positions = pos;
                    br.InterpolationColors = cb;
                    br.WrapMode = WrapMode.TileFlipXY;
                    g.FillPath(br, clip);
                }
            }
            catch (Exception) { using (SolidBrush sb = new SolidBrush(At(stops, 0.5f))) g.FillPath(sb, clip); }
        }

        // 둥근 그라데이션: 바깥 원 밖은 끝 색, 안은 가운데(c0)에서 바깥으로
        void RadialFill(int off, bool var, Graphics g, Matrix m, Color fg, GraphicsPath clip)
        {
            ColorStop[] stops = ColorLine(off + U24(colr, off + 1), var, fg);
            if (stops.Length == 0) return;
            float x0 = S16(colr, off + 4), y0 = S16(colr, off + 6), r0 = U16(colr, off + 8);
            float x1 = S16(colr, off + 10), y1 = S16(colr, off + 12), r1 = U16(colr, off + 14);
            bool flip = r1 < r0;
            if (flip) { float t; t = x0; x0 = x1; x1 = t; t = y0; y0 = y1; y1 = t; t = r0; r0 = r1; r1 = t; }
            Func<float, float> tOf = delegate (float q)
            {
                // q: 0 = 바깥 원, 1 = 가운데
                float rho = r1 * (1 - q);
                float t = r1 - r0 < 1e-3f ? 1f : (rho - r0) / (r1 - r0);
                return flip ? 1 - t : t;
            };
            using (SolidBrush outer = new SolidBrush(At(stops, tOf(0)))) g.FillPath(outer, clip);
            if (r1 < 0.5f) return;
            using (GraphicsPath circle = new GraphicsPath())
            {
                const int seg = 48;
                PointF[] pts = new PointF[seg];
                for (int i = 0; i < seg; i++)
                {
                    double a = 2 * Math.PI * i / seg;
                    pts[i] = Map(m, x1 + (float)(r1 * Math.Cos(a)), y1 + (float)(r1 * Math.Sin(a)));
                }
                circle.AddPolygon(pts);
                const int N = 20;
                Color[] cols = new Color[N + 1];
                float[] pos = new float[N + 1];
                for (int i = 0; i <= N; i++) { pos[i] = i / (float)N; cols[i] = At(stops, tOf(pos[i])); }
                try
                {
                    using (PathGradientBrush br = new PathGradientBrush(circle))
                    {
                        br.CenterPoint = Map(m, x0, y0);
                        ColorBlend cb = new ColorBlend(N + 1);
                        cb.Colors = cols; cb.Positions = pos;
                        br.InterpolationColors = cb;
                        g.FillPath(br, clip);   // 원 밖은 칠하지 않음 (위에서 끝 색으로 칠해 둠)
                    }
                }
                catch (Exception) { }
            }
        }

        // ---- 글자 모양 (glyf, 2차 곡선). 글꼴 단위, 위가 +y
        GraphicsPath Glyph(int gid, int depth)
        {
            if (gid < 0 || gid >= numGlyphs || depth > 8) return null;
            GraphicsPath cached;
            if (glyphs.TryGetValue(gid, out cached)) return cached;
            GraphicsPath p = null;
            try
            {
                uint a = loca[gid], b = loca[gid + 1];
                if (b > a && b - a < 1 << 20)
                {
                    byte[] d = ReadAt(glyfOff + a, (int)(b - a));
                    if (d.Length >= 10)
                    {
                        int nc = S16(d, 0);
                        p = nc >= 0 ? SimpleGlyph(d, nc) : CompositeGlyph(d, depth);
                    }
                }
            }
            catch (Exception) { p = null; }
            if (glyphs.Count > 3000) { foreach (GraphicsPath x in glyphs.Values) if (x != null) x.Dispose(); glyphs.Clear(); }
            glyphs[gid] = p;
            return p;
        }

        static GraphicsPath SimpleGlyph(byte[] d, int nc)
        {
            GraphicsPath path = new GraphicsPath(FillMode.Winding);
            if (nc == 0) return path;
            int[] ends = new int[nc];
            for (int i = 0; i < nc; i++) ends[i] = U16(d, 10 + i * 2);
            int n = ends[nc - 1] + 1;
            int at = 10 + nc * 2;
            int instr = U16(d, at);
            at += 2 + instr;
            byte[] flags = new byte[n];
            for (int i = 0; i < n; )
            {
                byte f = d[at++];
                flags[i++] = f;
                if ((f & 8) != 0) { int rep = d[at++]; while (rep-- > 0 && i < n) flags[i++] = f; }
            }
            int[] xs = new int[n], ys = new int[n];
            int v = 0;
            for (int i = 0; i < n; i++)
            {
                byte f = flags[i];
                if ((f & 2) != 0) { int dv = d[at++]; v += (f & 16) != 0 ? dv : -dv; }
                else if ((f & 16) == 0) { v += S16(d, at); at += 2; }
                xs[i] = v;
            }
            v = 0;
            for (int i = 0; i < n; i++)
            {
                byte f = flags[i];
                if ((f & 4) != 0) { int dv = d[at++]; v += (f & 32) != 0 ? dv : -dv; }
                else if ((f & 32) == 0) { v += S16(d, at); at += 2; }
                ys[i] = v;
            }
            int start = 0;
            for (int c = 0; c < nc; c++)
            {
                int end = ends[c];
                int cnt = end - start + 1;
                if (cnt >= 2) AddContour(path, xs, ys, flags, start, cnt);
                start = end + 1;
            }
            return path;
        }

        static void AddContour(GraphicsPath path, int[] xs, int[] ys, byte[] flags, int s, int cnt)
        {
            Func<int, bool> on = delegate (int k) { return (flags[s + ((k % cnt) + cnt) % cnt] & 1) != 0; };
            Func<int, PointF> pt = delegate (int k) { int j = s + ((k % cnt) + cnt) % cnt; return new PointF(xs[j], ys[j]); };
            int first = -1;
            for (int k = 0; k < cnt; k++) if (on(k)) { first = k; break; }
            PointF startPt;
            int k0;
            if (first < 0)
            {
                // 모두 곡선 점: 첫 두 점의 가운데에서 시작
                PointF a = pt(0), b = pt(1);
                startPt = new PointF((a.X + b.X) / 2, (a.Y + b.Y) / 2);
                k0 = 1;
            }
            else { startPt = pt(first); k0 = first + 1; }
            path.StartFigure();
            PointF cur = startPt;
            PointF? ctrl = null;
            for (int i = 0; i < cnt; i++)
            {
                int k = k0 + i;
                PointF p = pt(k);
                if (on(k))
                {
                    if (ctrl.HasValue) { Quad(path, cur, ctrl.Value, p); ctrl = null; }
                    else path.AddLine(cur, p);
                    cur = p;
                }
                else
                {
                    if (ctrl.HasValue)
                    {
                        PointF mid = new PointF((ctrl.Value.X + p.X) / 2, (ctrl.Value.Y + p.Y) / 2);
                        Quad(path, cur, ctrl.Value, mid);
                        cur = mid;
                    }
                    ctrl = p;
                }
            }
            if (ctrl.HasValue) Quad(path, cur, ctrl.Value, startPt);   // 처음 자리로 돌아옴
            else if (cur != startPt) path.AddLine(cur, startPt);
            path.CloseFigure();
        }

        static void Quad(GraphicsPath path, PointF p0, PointF q, PointF p2)
        {
            PointF c1 = new PointF(p0.X + (q.X - p0.X) * 2f / 3f, p0.Y + (q.Y - p0.Y) * 2f / 3f);
            PointF c2 = new PointF(p2.X + (q.X - p2.X) * 2f / 3f, p2.Y + (q.Y - p2.Y) * 2f / 3f);
            path.AddBezier(p0, c1, c2, p2);
        }

        GraphicsPath CompositeGlyph(byte[] d, int depth)
        {
            GraphicsPath path = new GraphicsPath(FillMode.Winding);
            int at = 10;
            while (at + 4 <= d.Length)
            {
                int flags = U16(d, at), gi = U16(d, at + 2);
                at += 4;
                float dx = 0, dy = 0;
                if ((flags & 1) != 0) { dx = S16(d, at); dy = S16(d, at + 2); at += 4; }
                else { dx = (sbyte)d[at]; dy = (sbyte)d[at + 1]; at += 2; }
                if ((flags & 2) == 0) { dx = 0; dy = 0; }   // 점 맞추기 방식은 쓰지 않음
                float a = 1, b = 0, c = 0, e = 1;
                if ((flags & 8) != 0) { a = e = F2Dot14(d, at); at += 2; }
                else if ((flags & 0x40) != 0) { a = F2Dot14(d, at); e = F2Dot14(d, at + 2); at += 4; }
                else if ((flags & 0x80) != 0) { a = F2Dot14(d, at); b = F2Dot14(d, at + 2); c = F2Dot14(d, at + 4); e = F2Dot14(d, at + 6); at += 8; }
                GraphicsPath part = Glyph(gi, depth + 1);
                if (part != null && part.PointCount > 0)
                    using (GraphicsPath cp = (GraphicsPath)part.Clone())
                    using (Matrix m = new Matrix(a, b, c, e, dx, dy))
                    {
                        cp.Transform(m);
                        path.AddPath(cp, false);
                    }
                if ((flags & 0x20) == 0) break;
            }
            return path;
        }
    }
}
