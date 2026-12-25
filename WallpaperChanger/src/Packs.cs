using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;

namespace WallpaperChanger
{
    // ------------------------------------------------------------------
    // 작은 JSON 읽기·쓰기 (꾸미기 팩, 방주 정리기 사진 정보, 상태 파일)
    //  객체 → Dictionary<string, object>, 배열 → List<object>, 수 → double, 참거짓 → bool, null → null
    // ------------------------------------------------------------------
    public static class MiniJson
    {
        public static object Parse(string text)
        {
            int i = 0;
            object v = Value(text, ref i);
            return v;
        }

        static void Skip(string s, ref int i)
        {
            while (i < s.Length)
            {
                char c = s[i];
                if (c == ' ' || c == '\t' || c == '\r' || c == '\n' || c == '﻿') { i++; continue; }
                if (c == '/' && i + 1 < s.Length && s[i + 1] == '/') { while (i < s.Length && s[i] != '\n') i++; continue; }   // 주석도 봐줌
                break;
            }
        }

        static object Value(string s, ref int i)
        {
            Skip(s, ref i);
            if (i >= s.Length) throw new FormatException("JSON이 중간에 끝났어요");
            char c = s[i];
            if (c == '{')
            {
                Dictionary<string, object> d = new Dictionary<string, object>(StringComparer.OrdinalIgnoreCase);
                i++;
                Skip(s, ref i);
                if (i < s.Length && s[i] == '}') { i++; return d; }
                while (true)
                {
                    Skip(s, ref i);
                    string key = Str(s, ref i);
                    Skip(s, ref i);
                    if (i >= s.Length || s[i] != ':') throw new FormatException("':'가 있어야 해요 (" + i + ")");
                    i++;
                    d[key] = Value(s, ref i);
                    Skip(s, ref i);
                    if (i < s.Length && s[i] == ',') { i++; Skip(s, ref i); if (i < s.Length && s[i] == '}') { i++; return d; } continue; }
                    if (i < s.Length && s[i] == '}') { i++; return d; }
                    throw new FormatException("',' 또는 '}'가 있어야 해요 (" + i + ")");
                }
            }
            if (c == '[')
            {
                List<object> l = new List<object>();
                i++;
                Skip(s, ref i);
                if (i < s.Length && s[i] == ']') { i++; return l; }
                while (true)
                {
                    l.Add(Value(s, ref i));
                    Skip(s, ref i);
                    if (i < s.Length && s[i] == ',') { i++; Skip(s, ref i); if (i < s.Length && s[i] == ']') { i++; return l; } continue; }
                    if (i < s.Length && s[i] == ']') { i++; return l; }
                    throw new FormatException("',' 또는 ']'가 있어야 해요 (" + i + ")");
                }
            }
            if (c == '"') return Str(s, ref i);
            if (s.Length - i >= 4 && string.CompareOrdinal(s, i, "true", 0, 4) == 0) { i += 4; return true; }
            if (s.Length - i >= 5 && string.CompareOrdinal(s, i, "false", 0, 5) == 0) { i += 5; return false; }
            if (s.Length - i >= 4 && string.CompareOrdinal(s, i, "null", 0, 4) == 0) { i += 4; return null; }
            int st = i;
            while (i < s.Length && "+-0123456789.eE".IndexOf(s[i]) >= 0) i++;
            double v;
            if (i > st && double.TryParse(s.Substring(st, i - st), NumberStyles.Float, CultureInfo.InvariantCulture, out v)) return v;
            throw new FormatException("알 수 없는 값 (" + st + ")");
        }

        static string Str(string s, ref int i)
        {
            if (i >= s.Length || s[i] != '"') throw new FormatException("'\"'가 있어야 해요 (" + i + ")");
            i++;
            StringBuilder b = new StringBuilder();
            while (i < s.Length)
            {
                char c = s[i++];
                if (c == '"') return b.ToString();
                if (c != '\\') { b.Append(c); continue; }
                if (i >= s.Length) break;
                char e = s[i++];
                switch (e)
                {
                    case 'n': b.Append('\n'); break;
                    case 'r': b.Append('\r'); break;
                    case 't': b.Append('\t'); break;
                    case 'b': b.Append('\b'); break;
                    case 'f': b.Append('\f'); break;
                    case 'u':
                        if (i + 4 <= s.Length) { b.Append((char)int.Parse(s.Substring(i, 4), NumberStyles.HexNumber)); i += 4; }
                        break;
                    default: b.Append(e); break;
                }
            }
            throw new FormatException("글자가 끝나지 않았어요");
        }

        // 쓰기
        public static string Write(object v)
        {
            StringBuilder b = new StringBuilder();
            WriteValue(b, v, 0);
            return b.ToString();
        }

        static void WriteValue(StringBuilder b, object v, int depth)
        {
            if (v == null) { b.Append("null"); return; }
            if (v is string) { b.Append(Quote((string)v)); return; }
            if (v is bool) { b.Append((bool)v ? "true" : "false"); return; }
            if (v is int || v is long || v is double || v is float)
            {
                b.Append(Convert.ToDouble(v).ToString("0.###", CultureInfo.InvariantCulture));
                return;
            }
            System.Collections.IDictionary d = v as System.Collections.IDictionary;
            if (d != null)
            {
                b.Append("{");
                bool first = true;
                foreach (System.Collections.DictionaryEntry e in d)
                {
                    if (!first) b.Append(",");
                    first = false;
                    b.Append("\n").Append(new string(' ', (depth + 1) * 2)).Append(Quote(e.Key.ToString())).Append(": ");
                    WriteValue(b, e.Value, depth + 1);
                }
                if (!first) b.Append("\n").Append(new string(' ', depth * 2));
                b.Append("}");
                return;
            }
            System.Collections.IEnumerable l = v as System.Collections.IEnumerable;
            if (l != null)
            {
                b.Append("[");
                bool first = true;
                foreach (object x in l)
                {
                    if (!first) b.Append(", ");
                    first = false;
                    WriteValue(b, x, depth + 1);
                }
                b.Append("]");
                return;
            }
            b.Append(Quote(v.ToString()));
        }

        public static string Quote(string s)
        {
            StringBuilder b = new StringBuilder("\"");
            foreach (char c in s ?? "")
            {
                switch (c)
                {
                    case '"': b.Append("\\\""); break;
                    case '\\': b.Append("\\\\"); break;
                    case '\n': b.Append("\\n"); break;
                    case '\r': b.Append("\\r"); break;
                    case '\t': b.Append("\\t"); break;
                    default:
                        if (c < 0x20) b.Append("\\u").Append(((int)c).ToString("x4")); else b.Append(c);
                        break;
                }
            }
            return b.Append('"').ToString();
        }

        // 읽기 도우미
        public static string S(Dictionary<string, object> d, string key, string fallback)
        {
            object v;
            return d != null && d.TryGetValue(key, out v) && v != null ? Convert.ToString(v, CultureInfo.InvariantCulture) : fallback;
        }

        public static double N(Dictionary<string, object> d, string key, double fallback)
        {
            object v;
            if (d == null || !d.TryGetValue(key, out v) || v == null) return fallback;
            if (v is double) return (double)v;
            double r;
            return double.TryParse(Convert.ToString(v, CultureInfo.InvariantCulture), NumberStyles.Float, CultureInfo.InvariantCulture, out r) ? r : fallback;
        }

        public static bool B(Dictionary<string, object> d, string key, bool fallback)
        {
            object v;
            if (d == null || !d.TryGetValue(key, out v) || v == null) return fallback;
            if (v is bool) return (bool)v;
            return fallback;
        }

        public static List<object> L(Dictionary<string, object> d, string key)
        {
            object v;
            return d != null && d.TryGetValue(key, out v) ? v as List<object> : null;
        }
    }

    // ------------------------------------------------------------------
    // 꾸미기 팩: 설정 폴더의 "꾸미기 팩" 안 폴더 하나가 팩 하나
    //   pack.json   글자 모양(styles)·입자(particles) 정의 (형식은 FormatText)
    //   *.png       입자 그림 (투명 배경)
    //   fonts\      글꼴 (ttf) - 설치하지 않고 씀
    //   transitions\ 흑백 그림 전환 (검은 곳부터 바뀜)
    // 포토샵 클론 같은 다른 프로그램이 이 폴더에 내보내면 바로 목록에 생김
    // ------------------------------------------------------------------
    public static class OverlayPacks
    {
        public class StyleDef { public string Key, Name; internal OverlayLayer.Look Look; }
        public class ParticleDef
        {
            public string Key, Name, Dir;
            public string[] Images = new string[0];
            public int Count = 40;
            public double Size = 26, Speed = 40, Sway = 18, Spin = 60, Wind = 8;
            public string Motion = "fall";    // fall / rise / float / twinkle
            public bool Glow;
        }
        // 글귀 배치 (직접 그린 곡선): 점들(0~1, 가로세로 같은 배율)을 지나는 부드러운 곡선을 따라 글자를 놓음
        public class LayoutDef
        {
            public string Key, Name;
            public List<PointF> Points = new List<PointF>();
            public bool Closed;      // 처음과 끝을 이음 (동그라미·하트처럼)
        }
        // 강조 (6.5.1): 정해진 움직임 하나를 바탕으로 세기·빠르기·쉬는 시간·색을 바꾼 것
        public class EffectDef
        {
            public string Key, Name;
            public string Base = "Wave";          // OverlaySpec.EffectValues (None 빼고)
            public int Strength = 100;            // 세기 % (30~300)
            public int Speed = 100;               // 빠르기 % (30~300)
            public double Pause = -1;             // 쉬는 시간 (초, -1 = 그 움직임 기본)
            public Color Color1 = Color.Empty, Color2 = Color.Empty;   // 빛·별빛 색, 색 흐름 두 색 (Empty = 기본)

            // 미리보기용 한 줄 값 "Fx:바탕/세기/빠르기/쉬는 시간/색1/색2"
            public string Inline()
            {
                CultureInfo ci = CultureInfo.InvariantCulture;
                return "Fx:" + Base + "/" + Strength + "/" + Speed + "/" + Pause.ToString("0.##", ci) + "/" +
                       (Color1.IsEmpty ? "" : OverlaySpec.Hex(Color1)) + "/" + (Color2.IsEmpty ? "" : OverlaySpec.Hex(Color2));
            }

            public static EffectDef FromInline(string v)
            {
                if (v == null || !v.StartsWith("Fx:")) return null;
                string[] a = v.Substring(3).Split('/');
                EffectDef d = new EffectDef();
                CultureInfo ci = CultureInfo.InvariantCulture;
                try
                {
                    d.Base = a[0];
                    if (a.Length > 1) d.Strength = int.Parse(a[1], ci);
                    if (a.Length > 2) d.Speed = int.Parse(a[2], ci);
                    if (a.Length > 3) d.Pause = double.Parse(a[3], ci);
                    if (a.Length > 4 && a[4].Length > 0) d.Color1 = OverlaySpec.ParseColor(a[4], Color.Empty);
                    if (a.Length > 5 && a[5].Length > 0) d.Color2 = OverlaySpec.ParseColor(a[5], Color.Empty);
                }
                catch (Exception) { }
                d.Fix();
                return d;
            }

            public void Fix()
            {
                if (Array.IndexOf(OverlaySpec.EffectValues, Base) <= 0) Base = "Wave";
                Strength = Math.Max(30, Math.Min(300, Strength));
                Speed = Math.Max(30, Math.Min(300, Speed));
                if (Pause >= 0) Pause = Math.Min(60, Pause);
            }
        }

        public class Pack
        {
            public string Id, Name, Dir;
            public List<StyleDef> Styles = new List<StyleDef>();
            public List<EffectDef> Effects = new List<EffectDef>();
            public List<ParticleDef> Particles = new List<ParticleDef>();
            public List<LayoutDef> Layouts = new List<LayoutDef>();
        }

        static List<Pack> packs = new List<Pack>();
        static string stamp;
        static int version;
        // 다시 읽을 때마다 1씩 (목록을 새로 채울지 볼 때)
        public static int Version { get { lock (gate) return version; } }
        static double checkedAt = -1e9;
        static readonly object gate = new object();

        public static string Root
        {
            get { return Path.Combine(AppInfo.Dir, "꾸미기 팩"); }
        }

        public const string FormatText =
            "{\n" +
            "  \"format\": \"wallpaper-pack\", \"version\": 1,\n" +
            "  \"name\": \"팩 이름\",\n" +
            "  \"styles\": [\n" +
            "    { \"id\": \"sakura\", \"name\": \"벚꽃 글씨\",\n" +
            "      \"fill\": [\"#FFE6F0\", \"#FF8FB5\"],      // 글자 색 (여러 개면 그라데이션)\n" +
            "      \"direction\": \"vertical\",             // vertical(위→아래) / horizontal(왼쪽→오른쪽)\n" +
            "      \"edge\": \"#7A2045\", \"edgeWidth\": 1.0, // 테두리 (없애려면 edgeWidth 0)\n" +
            "      \"outerEdge\": \"#00000078\",            // 바깥 어두운 테두리 (#AARRGGBB 도 됨, 없으면 생략)\n" +
            "      \"glow\": \"#FF6FA0\", \"glowSize\": 1.0,  // 네온처럼 번지는 빛 (없으면 생략)\n" +
            "      \"shadow\": 70 }                       // 그림자 진하기 0~255\n" +
            "  ],\n" +
            "  \"particles\": [\n" +
            "    { \"id\": \"petal\", \"name\": \"벚꽃잎\",\n" +
            "      \"images\": [\"petal1.png\", \"petal2.png\"], // 이 폴더의 투명 PNG\n" +
            "      \"motion\": \"fall\",   // fall(떨어짐) / rise(떠오름) / float(떠다님) / twinkle(반짝 나타났다 사라짐)\n" +
            "      \"count\": 40, \"size\": 26,             // 보통 양일 때 개수, 1080p 기준 크기(px)\n" +
            "      \"speed\": 40, \"sway\": 18, \"spin\": 60, \"wind\": 8,  // 속도·흔들림(px), 회전(도/초), 옆바람(px/초)\n" +
            "      \"glow\": false }                     // true 면 깜빡이며 빛남\n" +
            "  ],\n" +
            "  \"layouts\": [\n" +
            "    { \"id\": \"wave\", \"name\": \"물결\",           // 글귀 배치: 점들을 지나는 부드러운 곡선을 따라 글자를 놓음\n" +
            "      \"points\": [[0, 0.6], [0.25, 0.2], [0.5, 0.6], [0.75, 1], [1, 0.6]],  // 0~1 (왼쪽 위가 0,0)\n" +
            "      \"closed\": false }                   // true 면 처음과 끝을 이음\n" +
            "  ],\n" +
            "  \"effects\": [\n" +
            "    { \"id\": \"big-wave\", \"name\": \"큰 물결\",      // 강조: 정해진 움직임을 바탕으로 세기·속도만 바꿈\n" +
            "      \"base\": \"Wave\",     // Shine 빛이 지나가기 / Wave 물결 / Pulse 숨쉬기 / Sparkle 반짝이 / Rainbow 무지개 흐름 / ColorFlow 색 흐름\n" +
            "                         // Pop 차례로 톡톡 / Heartbeat 두근두근 / Float 둥실둥실 / Retype 다시 쓰기 / Jitter 오들오들\n" +
            "      \"strength\": 180, \"speed\": 120,     // 세기·속도 % (30~300, 100 = 기본)\n" +
            "      \"pause\": 1.0,                        // 한 번 움직인 뒤 쉬는 시간(초). 생략하면 기본\n" +
            "      \"colors\": [\"#FFE27A\"] }            // 빛·별빛 색, 색 흐름은 두 색 (생략하면 기본)\n" +
            "  ]\n" +
            "}\n";

        static string Stamp()
        {
            try
            {
                if (!Directory.Exists(Root)) return "";
                List<string> l = new List<string>();
                foreach (string d in Directory.GetDirectories(Root))
                {
                    string pj = Path.Combine(d, "pack.json");
                    long t = File.Exists(pj) ? File.GetLastWriteTimeUtc(pj).Ticks : 0;
                    l.Add(Path.GetFileName(d) + ":" + t + ":" + Directory.GetLastWriteTimeUtc(d).Ticks);
                }
                l.Sort(StringComparer.OrdinalIgnoreCase);
                return string.Join("|", l.ToArray());
            }
            catch (Exception) { return ""; }
        }

        // 폴더가 바뀌었으면 다시 읽음 (1초에 한 번까지만 확인)
        public static void Refresh(bool force = false)
        {
            lock (gate)
            {
                double now = OverlayLayer.Now;
                if (!force && stamp != null && now - checkedAt < 1000) return;
                checkedAt = now;
                string st = Stamp();
                if (st == stamp) return;
                stamp = st;
                List<Pack> list = new List<Pack>();
                if (st.Length > 0)
                    foreach (string d in Directory.GetDirectories(Root))
                    {
                        Pack p = new Pack();
                        p.Id = Path.GetFileName(d); p.Name = p.Id; p.Dir = d;
                        string pj = Path.Combine(d, "pack.json");
                        if (File.Exists(pj))
                        {
                            try { Read(p, File.ReadAllText(pj, Encoding.UTF8)); }
                            catch (Exception ex) { Log.Write("꾸미기 팩 '" + p.Id + "' pack.json을 읽지 못했어요 - " + ex.Message); }
                        }
                        list.Add(p);
                    }
                packs = list;
                version++;
            }
        }

        static void Read(Pack p, string json)
        {
            Dictionary<string, object> d = MiniJson.Parse(json) as Dictionary<string, object>;
            if (d == null) throw new FormatException("맨 바깥이 { } 가 아니에요");
            p.Name = MiniJson.S(d, "name", p.Id);
            List<object> styles = MiniJson.L(d, "styles");
            if (styles != null)
                foreach (object o in styles)
                {
                    Dictionary<string, object> s = o as Dictionary<string, object>;
                    if (s == null) continue;
                    StyleDef sd = new StyleDef();
                    string id = MiniJson.S(s, "id", "style" + p.Styles.Count);
                    sd.Key = p.Id + "/" + id;
                    sd.Name = MiniJson.S(s, "name", id);
                    OverlayLayer.Look k = new OverlayLayer.Look();
                    List<object> fill = MiniJson.L(s, "fill");
                    List<Color> cols = new List<Color>();
                    if (fill != null) foreach (object c in fill) cols.Add(OverlaySpec.ParseColor(Convert.ToString(c), Color.White));
                    else cols.Add(OverlaySpec.ParseColor(MiniJson.S(s, "fill", "#FFFFFF"), Color.White));
                    if (cols.Count == 0) cols.Add(Color.White);
                    k.Fill = cols.ToArray();
                    k.Horizontal = MiniJson.S(s, "direction", "vertical").ToLowerInvariant().StartsWith("h");
                    string edge = MiniJson.S(s, "edge", "");
                    k.Edge = edge.Length > 0 ? OverlaySpec.ParseColor(edge, Color.Black) : Color.Empty;
                    k.EdgeW = (float)MiniJson.N(s, "edgeWidth", edge.Length > 0 ? 1 : 0);
                    string outer = MiniJson.S(s, "outerEdge", "");
                    k.OuterEdge = outer.Length > 0 ? OverlaySpec.ParseColor(outer, Color.Empty) : Color.Empty;
                    string glow = MiniJson.S(s, "glow", "");
                    k.Glow = glow.Length > 0 ? OverlaySpec.ParseColor(glow, Color.Empty) : Color.Empty;
                    k.GlowSize = (float)Math.Max(0.2, Math.Min(4, MiniJson.N(s, "glowSize", 1)));
                    k.ShadowAlpha = (int)Math.Max(0, Math.Min(255, MiniJson.N(s, "shadow", k.Glow.A > 0 ? 0 : 70)));
                    sd.Look = k;
                    p.Styles.Add(sd);
                }
            List<object> parts = MiniJson.L(d, "particles");
            if (parts != null)
                foreach (object o in parts)
                {
                    Dictionary<string, object> s = o as Dictionary<string, object>;
                    if (s == null) continue;
                    ParticleDef pd = new ParticleDef();
                    string id = MiniJson.S(s, "id", "particle" + p.Particles.Count);
                    pd.Key = p.Id + "/" + id;
                    pd.Name = MiniJson.S(s, "name", id);
                    pd.Dir = p.Dir;
                    List<string> imgs = new List<string>();
                    List<object> il = MiniJson.L(s, "images");
                    if (il != null) foreach (object x in il) imgs.Add(Convert.ToString(x));
                    else { string one = MiniJson.S(s, "image", ""); if (one.Length > 0) imgs.Add(one); }
                    pd.Images = imgs.ToArray();
                    pd.Motion = MiniJson.S(s, "motion", "fall").ToLowerInvariant();
                    pd.Count = (int)Math.Max(1, Math.Min(400, MiniJson.N(s, "count", 40)));
                    pd.Size = Math.Max(4, Math.Min(400, MiniJson.N(s, "size", 26)));
                    pd.Speed = MiniJson.N(s, "speed", 40);
                    pd.Sway = MiniJson.N(s, "sway", 18);
                    pd.Spin = MiniJson.N(s, "spin", 60);
                    pd.Wind = MiniJson.N(s, "wind", 8);
                    pd.Glow = MiniJson.B(s, "glow", false);
                    if (pd.Images.Length > 0) p.Particles.Add(pd);
                }
            List<object> effs = MiniJson.L(d, "effects");
            if (effs != null)
                foreach (object o in effs)
                {
                    Dictionary<string, object> s = o as Dictionary<string, object>;
                    if (s == null) continue;
                    EffectDef ed = new EffectDef();
                    string id = MiniJson.S(s, "id", "effect" + p.Effects.Count);
                    ed.Key = p.Id + "/" + id;
                    ed.Name = MiniJson.S(s, "name", id);
                    ed.Base = MiniJson.S(s, "base", "Wave");
                    ed.Strength = (int)Math.Round(MiniJson.N(s, "strength", 100));
                    ed.Speed = (int)Math.Round(MiniJson.N(s, "speed", 100));
                    ed.Pause = s.ContainsKey("pause") ? MiniJson.N(s, "pause", -1) : -1;
                    List<object> cl = MiniJson.L(s, "colors");
                    if (cl != null && cl.Count > 0) ed.Color1 = OverlaySpec.ParseColor(Convert.ToString(cl[0]), Color.Empty);
                    if (cl != null && cl.Count > 1) ed.Color2 = OverlaySpec.ParseColor(Convert.ToString(cl[1]), Color.Empty);
                    ed.Fix();
                    p.Effects.Add(ed);
                }
            List<object> lays = MiniJson.L(d, "layouts");
            if (lays != null)
                foreach (object o in lays)
                {
                    Dictionary<string, object> s = o as Dictionary<string, object>;
                    if (s == null) continue;
                    LayoutDef ld = new LayoutDef();
                    string id = MiniJson.S(s, "id", "layout" + p.Layouts.Count);
                    ld.Key = p.Id + "/" + id;
                    ld.Name = MiniJson.S(s, "name", id);
                    ld.Closed = MiniJson.B(s, "closed", false);
                    List<object> pts = MiniJson.L(s, "points");
                    if (pts != null)
                        foreach (object x in pts)
                        {
                            List<object> xy = x as List<object>;
                            if (xy == null || xy.Count < 2) continue;
                            try { ld.Points.Add(new PointF((float)Convert.ToDouble(xy[0], CultureInfo.InvariantCulture), (float)Convert.ToDouble(xy[1], CultureInfo.InvariantCulture))); }
                            catch (Exception) { }
                        }
                    if (ld.Points.Count >= 2) p.Layouts.Add(ld);
                }
        }

        public static List<Pack> All { get { Refresh(); lock (gate) return new List<Pack>(packs); } }

        internal static OverlayLayer.Look StyleLook(string key)
        {
            foreach (Pack p in All)
                foreach (StyleDef s in p.Styles)
                    if (string.Equals(s.Key, key, StringComparison.OrdinalIgnoreCase))
                    {
                        OverlayLayer.Look k = s.Look, c = new OverlayLayer.Look();
                        c.Fill = (Color[])k.Fill.Clone(); c.Horizontal = k.Horizontal; c.Edge = k.Edge; c.EdgeW = k.EdgeW;
                        c.OuterEdge = k.OuterEdge; c.Glow = k.Glow; c.GlowSize = k.GlowSize; c.ShadowAlpha = k.ShadowAlpha;
                        return c;
                    }
            return null;
        }

        public static ParticleDef Particle(string key)
        {
            foreach (Pack p in All)
                foreach (ParticleDef d in p.Particles)
                    if (string.Equals(d.Key, key, StringComparison.OrdinalIgnoreCase)) return d;
            return null;
        }

        // 목록용 (값 "Pack:팩/이름", 이름 "팩 · 이름")
        public static List<KeyValuePair<string, string>> StyleChoices()
        {
            List<KeyValuePair<string, string>> l = new List<KeyValuePair<string, string>>();
            foreach (Pack p in All) foreach (StyleDef s in p.Styles) l.Add(new KeyValuePair<string, string>("Pack:" + s.Key, p.Name + " · " + s.Name));
            return l;
        }

        public static EffectDef Effect(string key)
        {
            foreach (Pack p in All)
                foreach (EffectDef d in p.Effects)
                    if (string.Equals(d.Key, key, StringComparison.OrdinalIgnoreCase)) return d;
            return null;
        }

        public static List<KeyValuePair<string, string>> EffectChoices()
        {
            List<KeyValuePair<string, string>> l = new List<KeyValuePair<string, string>>();
            foreach (Pack p in All) foreach (EffectDef d in p.Effects) l.Add(new KeyValuePair<string, string>("Pack:" + d.Key, p.Name + " · " + d.Name));
            return l;
        }

        // 강조 저장
        public static string SaveEffect(string name, EffectDef d)
        {
            Dictionary<string, object> e = new Dictionary<string, object>();
            e["id"] = IdOf(name); e["name"] = name.Trim();
            e["base"] = d.Base;
            e["strength"] = (double)d.Strength; e["speed"] = (double)d.Speed;
            if (d.Pause >= 0) e["pause"] = Math.Round(d.Pause, 2);
            if (!d.Color1.IsEmpty) e["colors"] = d.Color2.IsEmpty ? Colors(d.Color1) : Colors(d.Color1, d.Color2);
            return Put("effects", e);
        }

        public static LayoutDef Layout(string key)
        {
            foreach (Pack p in All)
                foreach (LayoutDef d in p.Layouts)
                    if (string.Equals(d.Key, key, StringComparison.OrdinalIgnoreCase)) return d;
            return null;
        }

        public static List<KeyValuePair<string, string>> LayoutChoices()
        {
            List<KeyValuePair<string, string>> l = new List<KeyValuePair<string, string>>();
            foreach (Pack p in All) foreach (LayoutDef d in p.Layouts) l.Add(new KeyValuePair<string, string>("Pack:" + d.Key, p.Name + " · " + d.Name));
            return l;
        }

        // ---------------- 내 꾸미기 (프로그램 안에서 직접 만든 것을 넣는 팩) ----------------
        public const string MyPackId = "내 꾸미기";
        public static string MyPackDir { get { return Path.Combine(Root, MyPackId); } }

        static Dictionary<string, object> LoadMy()
        {
            Directory.CreateDirectory(MyPackDir);
            string pj = Path.Combine(MyPackDir, "pack.json");
            Dictionary<string, object> d = null;
            if (File.Exists(pj))
            {
                d = MiniJson.Parse(File.ReadAllText(pj, Encoding.UTF8)) as Dictionary<string, object>;
                if (d == null) throw new FormatException("내 꾸미기 pack.json 맨 바깥이 { } 가 아니에요");
            }
            if (d == null) d = new Dictionary<string, object>();
            d["format"] = "wallpaper-pack"; d["version"] = 1.0;
            if (!d.ContainsKey("name")) d["name"] = MyPackId;
            return d;
        }

        static void SaveMy(Dictionary<string, object> d)
        {
            SafeFile.Write(Path.Combine(MyPackDir, "pack.json"), MiniJson.Write(d), new UTF8Encoding(false), false, true);   // 6.9.7: 파일이 없는 순간이 없게
            Refresh(true);
        }

        // 이름에서 id 를 만듦 (윈도우 경로에 못 쓰는 글자·쉼표·슬래시는 뺌)
        public static string IdOf(string name)
        {
            StringBuilder b = new StringBuilder();
            foreach (char c in (name ?? "").Trim())
                if ("\\/:*?\"<>|,#".IndexOf(c) < 0 && c >= 32) b.Append(c);
            string id = b.ToString().Trim();
            return id.Length == 0 ? "이름 없음" : id.Length > 40 ? id.Substring(0, 40) : id;
        }

        // 같은 id 가 있으면 바꿔 씀. 돌려주는 값: 설정에 쓰는 값 (Pack:내 꾸미기/id)
        static string Put(string listName, Dictionary<string, object> entry)
        {
            Dictionary<string, object> d = LoadMy();
            List<object> list = MiniJson.L(d, listName);
            if (list == null) { list = new List<object>(); d[listName] = list; }
            string id = (string)entry["id"];
            int at = -1;
            for (int i = 0; i < list.Count; i++)
            {
                Dictionary<string, object> e = list[i] as Dictionary<string, object>;
                if (e != null && string.Equals(MiniJson.S(e, "id", ""), id, StringComparison.OrdinalIgnoreCase)) { at = i; break; }
            }
            if (at >= 0) list[at] = entry; else list.Add(entry);
            SaveMy(d);
            return "Pack:" + MyPackId + "/" + id;
        }

        public static bool MyHas(string listName, string name)
        {
            try
            {
                string pj = Path.Combine(MyPackDir, "pack.json");
                if (!File.Exists(pj)) return false;
                Dictionary<string, object> d = MiniJson.Parse(File.ReadAllText(pj, Encoding.UTF8)) as Dictionary<string, object>;
                List<object> list = d != null ? MiniJson.L(d, listName) : null;
                if (list == null) return false;
                string id = IdOf(name);
                foreach (object o in list)
                {
                    Dictionary<string, object> e = o as Dictionary<string, object>;
                    if (e != null && string.Equals(MiniJson.S(e, "id", ""), id, StringComparison.OrdinalIgnoreCase)) return true;
                }
            }
            catch (Exception) { }
            return false;
        }

        static List<object> Colors(params Color[] cs)
        {
            List<object> l = new List<object>();
            foreach (Color c in cs) l.Add(OverlaySpec.Hex(c));
            return l;
        }

        // 스타일 저장: 글자 색 1·2, 테두리(빛을 켜면 없음), 빛 색·번짐 크기, 그림자
        public static string SaveStyle(string name, Color c1, Color c2, Color edge, bool glow, Color glowColor, double glowSize, int shadow)
        {
            Dictionary<string, object> e = new Dictionary<string, object>();
            e["id"] = IdOf(name); e["name"] = name.Trim();
            e["fill"] = c1.ToArgb() == c2.ToArgb() ? Colors(c1) : Colors(c1, c2);
            if (glow) { e["glow"] = OverlaySpec.Hex(glowColor); e["glowSize"] = Math.Round(glowSize, 2); e["shadow"] = 0.0; }
            else { e["edge"] = OverlaySpec.Hex(edge); e["edgeWidth"] = 1.1; e["shadow"] = (double)shadow; }
            return Put("styles", e);
        }

        // 배치 저장: 점들 (0~1)
        public static string SaveLayout(string name, List<PointF> points, bool closed)
        {
            Dictionary<string, object> e = new Dictionary<string, object>();
            e["id"] = IdOf(name); e["name"] = name.Trim();
            List<object> pts = new List<object>();
            foreach (PointF p in points) pts.Add(new List<object> { Math.Round(p.X, 4), Math.Round(p.Y, 4) });
            e["points"] = pts;
            e["closed"] = closed;
            return Put("layouts", e);
        }

        // 입자 저장: 그림 파일들을 내 꾸미기 폴더로 복사해서 씀
        public static string SaveParticle(string name, string[] images, string motion, int count, double size, bool glow)
        {
            Directory.CreateDirectory(MyPackDir);
            List<object> files = new List<object>();
            foreach (string src in images)
            {
                string fn = Path.GetFileName(src);
                string dst = Path.Combine(MyPackDir, fn);
                if (!string.Equals(Path.GetFullPath(src), Path.GetFullPath(dst), StringComparison.OrdinalIgnoreCase))
                {
                    int n = 2;
                    while (File.Exists(dst) && new FileInfo(dst).Length != new FileInfo(src).Length)
                        dst = Path.Combine(MyPackDir, Path.GetFileNameWithoutExtension(fn) + " (" + (n++) + ")" + Path.GetExtension(fn));
                    if (!File.Exists(dst)) File.Copy(src, dst);
                }
                files.Add(Path.GetFileName(dst));
            }
            Dictionary<string, object> e = new Dictionary<string, object>();
            e["id"] = IdOf(name); e["name"] = name.Trim();
            e["images"] = files;
            e["motion"] = motion;
            e["count"] = (double)count; e["size"] = size;
            e["glow"] = glow;
            return Put("particles", e);
        }

        public static List<KeyValuePair<string, string>> ParticleChoices()
        {
            List<KeyValuePair<string, string>> l = new List<KeyValuePair<string, string>>();
            foreach (Pack p in All) foreach (ParticleDef d in p.Particles) l.Add(new KeyValuePair<string, string>("Pack:" + d.Key, p.Name + " · " + d.Name));
            return l;
        }

        public static IEnumerable<string> SubDirs(string name)
        {
            foreach (Pack p in All)
            {
                string d = Path.Combine(p.Dir, name);
                if (Directory.Exists(d)) yield return d;
            }
        }

        static void WriteGuide(string path)
        {
            File.WriteAllText(path,
                "꾸미기 팩 형식 (wallpaper-pack 버전 1)\r\n\r\n" +
                "이 폴더 안의 폴더 하나가 팩 하나예요. 팩 폴더에는:\r\n" +
                "  pack.json      스타일·배치·입자 정의 (아래 형식, UTF-8)\r\n" +
                "  *.png          입자 그림 (투명 배경, 한 장에 입자 하나)\r\n" +
                "  fonts\\        글꼴 ttf (설치하지 않고 씀)\r\n" +
                "  transitions\\  흑백 그림 전환 (검은 곳부터 새 사진으로 바뀜. png·jpg)\r\n\r\n" +
                "'내 꾸미기' 팩은 꾸미기 창의 + 버튼으로 직접 만든 것이 저장되는 곳이에요.\r\n" +
                "포토샵 클론 같은 프로그램은 실행될 때 --wallpaper-pack \"<내 꾸미기 폴더>\" --kind style|layout|particle|transition|font --out \"<넣을 폴더>\" 를 받아요.\r\n\r\n" +
                "pack.json 형식 (// 뒤는 설명이라 지워도 돼요):\r\n\r\n" + FormatText.Replace("\n", "\r\n"), new UTF8Encoding(true));
        }

        // 처음 쓸 때: 팩 폴더와 예시 팩 (형식 보기용) 만들기
        public static void EnsureExample()
        {
            try
            {
                string guide = Path.Combine(Root, "형식 안내.txt");
                if (Directory.Exists(Root))
                {
                    // 예전 안내(배치가 없던 때)면 새 안내로
                    if (File.Exists(guide) && !File.ReadAllText(guide, Encoding.UTF8).Contains("\"effects\"")) WriteGuide(guide);
                    return;
                }
                string d = Path.Combine(Root, "예시 팩");
                Directory.CreateDirectory(Path.Combine(d, "fonts"));
                Directory.CreateDirectory(Path.Combine(d, "transitions"));
                WriteGuide(guide);
                string json =
                    "{\n  \"format\": \"wallpaper-pack\", \"version\": 1,\n  \"name\": \"예시 팩\",\n" +
                    "  \"styles\": [\n" +
                    "    { \"id\": \"mint\", \"name\": \"민트 그라데이션\", \"fill\": [\"#E8FFF6\", \"#6FE3C0\"], \"edge\": \"#1F5E4F\", \"edgeWidth\": 1.0, \"shadow\": 60 },\n" +
                    "    { \"id\": \"violet-neon\", \"name\": \"보라 네온\", \"fill\": [\"#F6EEFF\"], \"glow\": \"#A45CFF\", \"glowSize\": 1.2 }\n" +
                    "  ],\n" +
                    "  \"particles\": [\n" +
                    "    { \"id\": \"stars\", \"name\": \"노란 별\", \"images\": [\"star.png\"], \"motion\": \"fall\", \"count\": 30, \"size\": 22, \"speed\": 35, \"sway\": 20, \"spin\": 90, \"wind\": 6 },\n" +
                    "    { \"id\": \"glowdots\", \"name\": \"빛 방울\", \"images\": [\"dot.png\"], \"motion\": \"float\", \"count\": 24, \"size\": 18, \"glow\": true }\n" +
                    "  ]\n}\n";
                File.WriteAllText(Path.Combine(d, "pack.json"), json, new UTF8Encoding(false));
                SaveStar(Path.Combine(d, "star.png"), 64);
                SaveDot(Path.Combine(d, "dot.png"), 48);
            }
            catch (Exception ex) { Log.Write("꾸미기 팩 폴더를 만들지 못했어요 - " + ex.Message); }
        }

        static void SaveStar(string path, int size)
        {
            using (Bitmap b = new Bitmap(size, size, PixelFormat.Format32bppArgb))
            {
                using (Graphics g = Graphics.FromImage(b))
                using (GraphicsPath p = new GraphicsPath())
                {
                    g.SmoothingMode = SmoothingMode.AntiAlias;
                    g.Clear(Color.Transparent);
                    PointF[] pts = new PointF[10];
                    for (int i = 0; i < 10; i++)
                    {
                        double a = -Math.PI / 2 + i * Math.PI / 5, r = (i % 2 == 0 ? 0.48 : 0.2) * size;
                        pts[i] = new PointF((float)(size / 2.0 + Math.Cos(a) * r), (float)(size / 2.0 + Math.Sin(a) * r));
                    }
                    p.AddPolygon(pts);
                    using (PathGradientBrush br = new PathGradientBrush(p))
                    {
                        br.CenterColor = Color.FromArgb(255, 255, 250, 200);
                        br.SurroundColors = new Color[] { Color.FromArgb(255, 255, 190, 40) };
                        g.FillPath(br, p);
                    }
                }
                b.Save(path, ImageFormat.Png);
            }
        }

        static void SaveDot(string path, int size)
        {
            using (Bitmap b = new Bitmap(size, size, PixelFormat.Format32bppArgb))
            {
                for (int y = 0; y < size; y++)
                    for (int x = 0; x < size; x++)
                    {
                        double q = Math.Sqrt((x - size / 2.0) * (x - size / 2.0) + (y - size / 2.0) * (y - size / 2.0)) / (size / 2.0);
                        int a = (int)(255 * Math.Max(0, Math.Exp(-q * q * 3) - 0.05));
                        b.SetPixel(x, y, Color.FromArgb(Math.Max(0, a), 200, 235, 255));
                    }
                b.Save(path, ImageFormat.Png);
            }
        }
    }

    // ------------------------------------------------------------------
    // 흑백 그림 전환: 그림의 검은 곳부터 흰 곳 순서로 새 사진이 됨
    //  설정 폴더의 "전환 그림" + 꾸미기 팩의 transitions 폴더. 처음 쓸 때 예시 그림을 만들어 둠
    //  효과 방향 값: "Mask:" + 설정 폴더 기준 상대 경로
    // ------------------------------------------------------------------
    public static class LumaMasks
    {
        static List<KeyValuePair<string, string>> cache;
        static double cachedAt = -1e9;
        static readonly object gate = new object();

        public static string Folder
        {
            get { return Path.Combine(AppInfo.Dir, "전환 그림"); }
        }

        internal static bool IsImage(string p)
        {
            string e = Path.GetExtension(p).ToLowerInvariant();
            return e == ".png" || e == ".jpg" || e == ".jpeg" || e == ".bmp";
        }

        // (값, 이름) 목록. 2초 동안은 다시 읽지 않음
        public static List<KeyValuePair<string, string>> List()
        {
            lock (gate)
            {
                double now = OverlayLayer.Now;
                if (cache != null && now - cachedAt < 2000) return cache;
                EnsureSamples();
                List<KeyValuePair<string, string>> l = new List<KeyValuePair<string, string>>();
                try
                {
                    if (Directory.Exists(Folder))
                    {
                        string[] files = Directory.GetFiles(Folder);
                        Array.Sort(files, StringComparer.CurrentCultureIgnoreCase);
                        foreach (string f in files) if (IsImage(f)) l.Add(new KeyValuePair<string, string>("Mask:" + f, Path.GetFileNameWithoutExtension(f)));
                    }
                    foreach (OverlayPacks.Pack p in OverlayPacks.All)
                    {
                        string d = Path.Combine(p.Dir, "transitions");
                        if (!Directory.Exists(d)) continue;
                        foreach (string f in Directory.GetFiles(d)) if (IsImage(f)) l.Add(new KeyValuePair<string, string>("Mask:" + f, p.Name + " · " + Path.GetFileNameWithoutExtension(f)));
                    }
                }
                catch (Exception) { }
                // 값은 설정 폴더 기준 상대 경로로 (설정 폴더를 옮겨도 그대로)
                List<KeyValuePair<string, string>> rel = new List<KeyValuePair<string, string>>();
                foreach (KeyValuePair<string, string> kv in l) rel.Add(new KeyValuePair<string, string>(ToValue(kv.Key.Substring(5)), kv.Value));
                cache = rel;
                cachedAt = now;
                return rel;
            }
        }

        // 그림 파일을 흑백 PNG 로 바꿔 전환 그림 폴더에 넣음 (긴 쪽 1920px 까지). 돌려주는 값: 이름 (못 넣으면 null)
        public static string Import(string src, out string error)
        {
            error = "";
            try
            {
                Directory.CreateDirectory(Folder);
                string name = Path.GetFileNameWithoutExtension(src);
                foreach (char c in Path.GetInvalidFileNameChars()) name = name.Replace(c, ' ');
                name = name.Trim();
                if (name.Length == 0) name = "전환 그림";
                string dst = Path.Combine(Folder, name + ".png");
                int n = 2;
                while (File.Exists(dst)) dst = Path.Combine(Folder, name + " (" + (n++) + ").png");
                using (Image img = Image.FromFile(src))
                {
                    double k = Math.Min(1.0, 1920.0 / Math.Max(img.Width, img.Height));
                    int w = Math.Max(2, (int)Math.Round(img.Width * k)), h = Math.Max(2, (int)Math.Round(img.Height * k));
                    using (Bitmap b = new Bitmap(w, h, PixelFormat.Format32bppArgb))
                    {
                        using (Graphics g = Graphics.FromImage(b))
                        {
                            g.Clear(Color.White);   // 투명한 곳은 흰색 (가장 늦게 바뀜)
                            g.InterpolationMode = InterpolationMode.HighQualityBicubic;
                            g.DrawImage(img, new Rectangle(0, 0, w, h));
                        }
                        BitmapData d = b.LockBits(new Rectangle(0, 0, w, h), ImageLockMode.ReadWrite, PixelFormat.Format32bppArgb);
                        try
                        {
                            byte[] px = new byte[d.Stride * h];
                            Marshal.Copy(d.Scan0, px, 0, px.Length);
                            for (int y = 0; y < h; y++)
                                for (int x = 0; x < w; x++)
                                {
                                    int o = y * d.Stride + x * 4;
                                    byte l = (byte)((px[o + 2] * 77 + px[o + 1] * 150 + px[o] * 29) >> 8);
                                    px[o] = px[o + 1] = px[o + 2] = l; px[o + 3] = 255;
                                }
                            Marshal.Copy(px, 0, d.Scan0, px.Length);
                        }
                        finally { b.UnlockBits(d); }
                        b.Save(dst, ImageFormat.Png);
                    }
                }
                lock (gate) cache = null;
                return Path.GetFileNameWithoutExtension(dst);
            }
            catch (Exception ex) { error = ex.Message; return null; }
        }

        static string ToValue(string path)
        {
            string dir = AppInfo.Dir.TrimEnd('\\', '/') + Path.DirectorySeparatorChar;
            if (path.StartsWith(dir, StringComparison.OrdinalIgnoreCase)) return "Mask:" + path.Substring(dir.Length);
            return "Mask:" + path;
        }

        public static string PathOf(string value)
        {
            if (string.IsNullOrEmpty(value) || !value.StartsWith("Mask:")) return null;
            string p = value.Substring(5);
            return Path.IsPathRooted(p) ? p : Path.Combine(AppInfo.Dir, p);
        }

        public static string NameOf(string value)
        {
            string p = PathOf(value);
            return p == null ? "" : Path.GetFileNameWithoutExtension(p);
        }

        // 그림 → 화면 크기 밝기 지도 (0 = 먼저 바뀜). 못 읽으면 null
        public static byte[] Load(string value, int w, int h)
        {
            string p = PathOf(value);
            if (p == null || !File.Exists(p)) return null;
            try
            {
                using (FileStream fs = new FileStream(p, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
                using (Image img = Image.FromStream(fs))
                using (Bitmap b = new Bitmap(w, h, PixelFormat.Format32bppArgb))
                {
                    using (Graphics g = Graphics.FromImage(b))
                    {
                        g.InterpolationMode = InterpolationMode.HighQualityBilinear;
                        g.PixelOffsetMode = PixelOffsetMode.Half;
                        g.DrawImage(img, new Rectangle(0, 0, w, h));
                    }
                    BitmapData d = b.LockBits(new Rectangle(0, 0, w, h), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
                    try
                    {
                        byte[] row = new byte[w * 4], map = new byte[w * h];
                        for (int y = 0; y < h; y++)
                        {
                            Marshal.Copy(new IntPtr(d.Scan0.ToInt64() + (long)y * d.Stride), row, 0, w * 4);
                            for (int x = 0; x < w; x++)
                            {
                                int i = x * 4;
                                map[y * w + x] = (byte)((row[i] * 29 + row[i + 1] * 150 + row[i + 2] * 77) >> 8);
                            }
                        }
                        return map;
                    }
                    finally { b.UnlockBits(d); }
                }
            }
            catch (Exception ex) { Log.Write("전환 그림을 읽지 못했어요 (" + Path.GetFileName(p) + ") - " + ex.Message); return null; }
        }

        // 처음 쓸 때 예시 그림 몇 장
        public static void EnsureSamples()
        {
            try
            {
                if (Directory.Exists(Folder)) return;
                Directory.CreateDirectory(Folder);
                const int W = 640, H = 360;
                Random r = new Random(12345);
                float[] noise = Noise(W, H, r);
                Save("구름", W, H, (x, y) => noise[y * W + x]);
                Save("가운데서 퍼짐", W, H, (x, y) =>
                {
                    double dx = (x - W / 2.0) / (W / 2.0), dy = (y - H / 2.0) / (H / 2.0);
                    return Math.Min(1, Math.Sqrt(dx * dx + dy * dy) / 1.42 * 0.88 + noise[y * W + x] * 0.12);
                });
                Save("소용돌이", W, H, (x, y) =>
                {
                    double dx = (x - W / 2.0) / (H / 2.0), dy = (y - H / 2.0) / (H / 2.0);
                    double rr = Math.Sqrt(dx * dx + dy * dy), a = (Math.Atan2(dy, dx) + Math.PI) / (2 * Math.PI);
                    double v = a + rr * 0.9;
                    return (v - Math.Floor(v)) * 0.75 + Math.Min(1, rr / 2.1) * 0.25;
                });
                Save("블라인드", W, H, (x, y) =>
                {
                    double band = H / 9.0, v = y / band;
                    return (v - Math.Floor(v)) * 0.8 + x / (double)W * 0.2;
                });
                Save("물방울", W, H, (x, y) =>
                {
                    double cell = H / 6.0;
                    int cy = (int)Math.Floor(y / cell);
                    double ox = (cy & 1) == 1 ? cell / 2 : 0;
                    int cx = (int)Math.Floor((x + ox) / cell);
                    double ccx = cx * cell - ox + cell / 2, ccy = cy * cell + cell / 2;
                    double d = Math.Sqrt((x - ccx) * (x - ccx) + (y - ccy) * (y - ccy)) / (cell * 0.72);
                    uint hh = (uint)(cx * 73856093) ^ (uint)(cy * 19349663);
                    hh ^= hh >> 13; hh *= 0x5bd1e995; hh ^= hh >> 15;
                    double delay = (hh & 1023) / 1023.0;
                    return Math.Min(1, delay * 0.55 + Math.Min(1, d) * 0.45);
                });
                Save("체크무늬", W, H, (x, y) =>
                {
                    double cell = H / 5.0;
                    int cx = (int)(x / cell), cy = (int)(y / cell);
                    double base0 = ((cx + cy) & 1) == 0 ? 0 : 0.5;
                    double inX = x / cell - cx - 0.5, inY = y / cell - cy - 0.5;
                    double d = Math.Max(Math.Abs(inX), Math.Abs(inY)) * 2;   // 칸 가운데서 퍼짐
                    return base0 + Math.Min(1, d) * 0.5;
                });
                Save("하트", W, H, (x, y) =>
                {
                    double u = (x - W / 2.0) / (H * 0.5), v = -(y - H * 0.52) / (H * 0.5);
                    double best = 3;
                    for (double s = 0.05; s <= 3; s += 0.05)
                    {
                        double hx = u / s * 1.1, hy = v / s * 1.1 + 0.1, q = hx * hx + hy * hy - 1;
                        if (q * q * q - hx * hx * hy * hy * hy <= 0) { best = s; break; }
                    }
                    return Math.Min(1, best / 2.4);
                });
            }
            catch (Exception ex) { Log.Write("전환 그림 예시를 만들지 못했어요 - " + ex.Message); }
        }

        static float[] Noise(int w, int h, Random r)
        {
            float[] m = new float[w * h];
            double amp = 1, total = 0;
            for (int oct = 0; oct < 4; oct++)
            {
                int cell = Math.Max(4, (int)(h / (2.5 * (1 << oct))));
                int gw = w / cell + 2, gh = h / cell + 2;
                double[] g = new double[gw * gh];
                for (int i = 0; i < g.Length; i++) g[i] = r.NextDouble();
                for (int y = 0; y < h; y++)
                    for (int x = 0; x < w; x++)
                    {
                        double fx = x / (double)cell, fy = y / (double)cell;
                        int ix = (int)fx, iy = (int)fy;
                        double tx = fx - ix, ty = fy - iy;
                        tx = tx * tx * (3 - 2 * tx); ty = ty * ty * (3 - 2 * ty);
                        double a = g[iy * gw + ix], b = g[iy * gw + ix + 1], c = g[(iy + 1) * gw + ix], d = g[(iy + 1) * gw + ix + 1];
                        m[y * w + x] += (float)(amp * ((a * (1 - tx) + b * tx) * (1 - ty) + (c * (1 - tx) + d * tx) * ty));
                    }
                total += amp;
                amp *= 0.5;
            }
            float lo = float.MaxValue, hi = float.MinValue;
            foreach (float v in m) { lo = Math.Min(lo, v); hi = Math.Max(hi, v); }
            for (int i = 0; i < m.Length; i++) m[i] = (m[i] - lo) / Math.Max(1e-6f, hi - lo);
            return m;
        }

        static void Save(string name, int w, int h, Func<int, int, double> f)
        {
            using (Bitmap b = new Bitmap(w, h, PixelFormat.Format32bppArgb))
            {
                BitmapData d = b.LockBits(new Rectangle(0, 0, w, h), ImageLockMode.WriteOnly, PixelFormat.Format32bppArgb);
                try
                {
                    byte[] row = new byte[w * 4];
                    for (int y = 0; y < h; y++)
                    {
                        for (int x = 0; x < w; x++)
                        {
                            int v = (int)Math.Round(Math.Max(0, Math.Min(1, f(x, y))) * 255);
                            row[x * 4] = row[x * 4 + 1] = row[x * 4 + 2] = (byte)v;
                            row[x * 4 + 3] = 255;
                        }
                        Marshal.Copy(row, 0, new IntPtr(d.Scan0.ToInt64() + (long)y * d.Stride), w * 4);
                    }
                }
                finally { b.UnlockBits(d); }
                b.Save(Path.Combine(Folder, name + ".png"), ImageFormat.Png);
            }
        }
    }
}
