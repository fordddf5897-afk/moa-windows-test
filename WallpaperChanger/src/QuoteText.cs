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
    // 글귀 글: 파일 읽기(QuoteFile)·칸마다 지금 몇 번째인지(QuotePick)·글귀 안 색 표시(QuoteMarkup)
    //  6.9.6: Overlay.cs 에서 옮김 (내용은 그대로)

    // 글귀 칸마다 지금 몇 번째 줄인지 → 꾸미기에 넘기는 글 (칸마다 \u001F 로 이어 붙임)
    public static class QuotePick
    {
        public const char Sep = '\u001F';

        public static int[] Parse(string s)
        {
            if (string.IsNullOrEmpty(s)) return new int[0];
            string[] p = s.Split(',');
            int[] a = new int[p.Length];
            for (int i = 0; i < p.Length; i++) { int v; a[i] = int.TryParse(p[i].Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out v) ? v : -1; }
            return a;
        }

        public static string Join(int[] a)
        {
            if (a == null) return "";
            string[] p = new string[a.Length];
            for (int i = 0; i < a.Length; i++) p[i] = a[i].ToString(CultureInfo.InvariantCulture);
            return string.Join(",", p);
        }

        static int At(int[] a, int i) { return a != null && i < a.Length ? a[i] : -1; }

        // 그림이 바뀔 때: 칸마다 다음 줄
        public static int[] Next(OverlaySpec o, int[] prev, Random rng)
        {
            int n = o.Quotes.Count;
            int[] r = new int[n];
            for (int i = 0; i < n; i++)
            {
                QuoteItem q = o.Quotes[i];
                if (!q.Shows) { r[i] = At(prev, i); continue; }
                string[] l = QuoteFile.Lines(q.File);
                r[i] = QuoteFile.Next(l.Length, At(prev, i), q.Order, rng);
            }
            return r;
        }

        // 번호가 없는 칸은 첫 줄로 (설정에서 칸을 새로 켰을 때)
        public static int[] Ensure(OverlaySpec o, int[] idx)
        {
            int n = o.Quotes.Count;
            int[] r = new int[n];
            for (int i = 0; i < n; i++)
            {
                r[i] = At(idx, i);
                if (!o.Quotes[i].Shows) continue;
                string[] l = QuoteFile.Lines(o.Quotes[i].File);
                if (l.Length > 0 && (r[i] < 0 || r[i] >= l.Length)) r[i] = 0;
            }
            return r;
        }

        // 칸마다 지금 글 (없는 칸은 빈 글). 보여 줄 게 하나도 없으면 null
        public static string TextAt(OverlaySpec o, int[] idx)
        {
            if (o == null || !o.HasQuote) return null;
            string[] parts = new string[o.Quotes.Count];
            bool any = false;
            for (int i = 0; i < parts.Length; i++)
            {
                parts[i] = "";
                QuoteItem q = o.Quotes[i];
                int k = At(idx, i);
                if (!q.Shows || k < 0) continue;
                string[] l = QuoteFile.Lines(q.File);
                if (l.Length == 0) continue;
                parts[i] = (k < l.Length ? l[k] : l[0]).Replace(Sep, ' ');
                any = true;
            }
            return any ? string.Join(Sep.ToString(), parts) : null;
        }

        public static string[] Split(string text)
        {
            return string.IsNullOrEmpty(text) ? new string[0] : text.Split(Sep);
        }
    }

    // 글귀 파일 읽기 (한 줄에 하나, 빈 줄과 # 로 시작하는 줄은 건너뜀). 바뀌었을 때만 다시 읽음
    public static class QuoteFile
    {
        static readonly Dictionary<string, KeyValuePair<long, string[]>> cache = new Dictionary<string, KeyValuePair<long, string[]>>(StringComparer.OrdinalIgnoreCase);

        public static string[] Lines(string path)
        {
            if (string.IsNullOrEmpty(path)) return new string[0];
            try
            {
                FileInfo fi = new FileInfo(path);
                if (!fi.Exists) return new string[0];
                long stamp = fi.LastWriteTimeUtc.Ticks ^ fi.Length;
                lock (cache)
                {
                    KeyValuePair<long, string[]> c;
                    if (cache.TryGetValue(path, out c) && c.Key == stamp) return c.Value;
                }
                List<string> l = new List<string>();
                foreach (string raw in File.ReadAllLines(path))   // UTF-8 (BOM 있어도 됨)
                {
                    string t = raw.Trim();
                    if (t.Length == 0 || t.StartsWith("#")) continue;
                    l.Add(t.Replace("\\n", "\n"));
                }
                string[] a = l.ToArray();
                lock (cache) cache[path] = new KeyValuePair<long, string[]>(stamp, a);
                return a;
            }
            catch (Exception)
            {
                // 6.9.7: 잠깐 못 읽으면(메모장으로 저장하는 중 등) 마지막으로 읽은 글귀 그대로 (예전엔 글귀가 한 번 사라졌음)
                KeyValuePair<long, string[]> c;
                lock (cache) return cache.TryGetValue(path, out c) ? c.Value : new string[0];
            }
        }

        // 다음 글귀 번호 (차례대로 / 섞어서: 바로 전 것은 피함). index 는 지난번 번호 (-1 = 처음)
        public static int Next(int count, int index, string order, Random rng)
        {
            if (count <= 0) return -1;
            if (order == "Shuffle")
            {
                if (count == 1) return 0;
                int k = rng.Next(count);
                if (k == index) k = (k + 1 + rng.Next(count - 1)) % count;
                return k;
            }
            return index < 0 ? 0 : (index + 1) % count;
        }
    }

    // 글귀 안 색 표시: [#RRGGBB]글자[/]  (메모장으로 봐도 알 수 있게. [/] 에서 원래 색으로)
    public static class QuoteMarkup
    {
        // 글귀마다 이모지 색: 글귀 안 어디에든 [이모지:원래색] / [이모지:글귀색] (없으면 칸 설정대로)
        public const string EmojiColorToken = "[이모지:원래색]", EmojiStyleToken = "[이모지:글귀색]";

        public static bool Has(string s) { return s != null && (s.IndexOf("[#", StringComparison.Ordinal) >= 0 || s.IndexOf("[/]", StringComparison.Ordinal) >= 0 || s.IndexOf("[이모지:", StringComparison.Ordinal) >= 0); }

        // 이 글귀의 이모지 색 표시: "Color" / "Style" / "" (칸 설정대로)
        public static string EmojiMode(string raw)
        {
            if (string.IsNullOrEmpty(raw)) return "";
            if (raw.IndexOf(EmojiStyleToken, StringComparison.Ordinal) >= 0) return "Style";
            if (raw.IndexOf(EmojiColorToken, StringComparison.Ordinal) >= 0) return "Color";
            return "";
        }

        // 이모지 색 표시를 바꿈 (mode "" = 표시 지움). 표시는 글귀 맨 앞에 둠
        public static string WithEmojiMode(string raw, string mode)
        {
            string r = (raw ?? "").Replace(EmojiColorToken, "").Replace(EmojiStyleToken, "");
            if (mode == "Color") return EmojiColorToken + r;
            if (mode == "Style") return EmojiStyleToken + r;
            return r;
        }

        static int HexVal(char c)
        {
            if (c >= '0' && c <= '9') return c - '0';
            if (c >= 'a' && c <= 'f') return c - 'a' + 10;
            if (c >= 'A' && c <= 'F') return c - 'A' + 10;
            return -1;
        }

        // 색 표시를 뺀 글과 글자마다 색 (Color.Empty = 원래 색). 색 표시가 없으면 colors = null
        public static string Parse(string raw, out Color[] colors)
        {
            colors = null;
            if (string.IsNullOrEmpty(raw) || !Has(raw)) return raw ?? "";
            raw = raw.Replace(EmojiColorToken, "").Replace(EmojiStyleToken, "");
            System.Text.StringBuilder sb = new System.Text.StringBuilder(raw.Length);
            List<Color> cl = new List<Color>(raw.Length);
            Color cur = Color.Empty;
            bool any = false;
            int i = 0;
            while (i < raw.Length)
            {
                if (raw[i] == '[')
                {
                    if (i + 9 <= raw.Length && raw[i + 1] == '#' && raw[i + 8] == ']')
                    {
                        int v = 0; bool ok = true;
                        for (int k = 0; k < 6; k++) { int h = HexVal(raw[i + 2 + k]); if (h < 0) { ok = false; break; } v = v * 16 + h; }
                        if (ok) { cur = Color.FromArgb(255, (v >> 16) & 255, (v >> 8) & 255, v & 255); i += 9; continue; }
                    }
                    if (i + 3 <= raw.Length && raw[i + 1] == '/' && raw[i + 2] == ']') { cur = Color.Empty; i += 3; continue; }
                }
                sb.Append(raw[i]);
                cl.Add(cur);
                if (cur != Color.Empty) any = true;
                i++;
            }
            if (any) colors = cl.ToArray();
            return sb.ToString();
        }

        public static string Strip(string raw) { Color[] c; return Parse(raw, out c); }

        public static string Hex(Color c) { return "#" + c.R.ToString("X2") + c.G.ToString("X2") + c.B.ToString("X2"); }

        // 글 + 글자마다 색 → 색 표시가 든 글
        public static string Build(string plain, Color[] colors)
        {
            if (string.IsNullOrEmpty(plain) || colors == null) return plain ?? "";
            System.Text.StringBuilder sb = new System.Text.StringBuilder();
            Color cur = Color.Empty;
            for (int i = 0; i < plain.Length; i++)
            {
                Color c = i < colors.Length ? colors[i] : Color.Empty;
                if (c.ToArgb() != cur.ToArgb() || c.IsEmpty != cur.IsEmpty)
                {
                    if (!cur.IsEmpty) sb.Append("[/]");
                    if (!c.IsEmpty) sb.Append("[").Append(Hex(c)).Append("]");
                    cur = c;
                }
                sb.Append(plain[i]);
            }
            if (!cur.IsEmpty) sb.Append("[/]");
            return sb.ToString();
        }
    }
}
