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
    // 바탕화면 꾸미기 설정 값: 시계·글귀 칸(QuoteItem)·움직이는 장식(DecoItem). settings.ini 의 Ov… 키를 읽고 씀
    //  6.9.6: Overlay.cs 에서 옮김 (내용은 그대로)
    public class OverlaySpec
    {
        public bool Clock;                          // 시계
        public bool ClockDate = true;               // 날짜도
        public string ClockPos = "BottomRight";     // PosValues (Custom = 직접 끌어 놓은 자리)
        public double ClockX = 0.85, ClockY = 0.85; // Custom 일 때 가운데 자리 (화면 비율 0~1)
        public string ClockFont = "";               // 글꼴 이름 ("" = 맑은 고딕)
        public int ClockSize = 100;                 // 글자 크기 % (30~400)
        public string ClockHour = "24";             // HourValues
        public string DateFormat = "KoLong";        // DateValues
        public string ClockStyle = "Basic";         // StyleValues, Custom, Pack:팩/이름
        public string ClockEffect = "None";         // EffectValues
        public string ClockColor1 = "#FFFFFF", ClockColor2 = "#FFFFFF", ClockEdge = "#000000";   // 직접 고른 색
        public bool ClockGlow;                      // 직접 고른 색: 빛 번짐 (켜면 테두리 대신 빛)
        public string ClockGlowColor = "";          // 빛 색 ("" = 테두리 색)
        public int ClockOpacity = 100;              // 진하기 % (10~100). 화면에는 "투명도 = 100 - 진하기"로 보여 줌
        public List<QuoteItem> Quotes = new List<QuoteItem> { new QuoteItem() };   // 글귀 칸들 (첫 칸은 예전 설정 이름 그대로)
        public List<DecoItem> Decos = new List<DecoItem>();   // 움직이는 장식들 (눈·벚꽃잎·하트 ... 여러 개 같이)

        public const int MaxQuotes = 6;
        public const int MaxDecos = 4;

        // 예전 설정 (장식 하나 + 적게/보통/많이). 예전 "벚꽃잎·하트"는 벚꽃잎 + 하트 두 장식으로
        public string Particles
        {
            get { return Decos == null || Decos.Count == 0 ? "None" : Decos[0].Kind; }
        }
        public string Amount
        {
            get
            {
                if (Decos == null || Decos.Count == 0) return "Normal";
                int a = Decos[0].Kind == "Petals" && Decos.Count > 1 && Decos[1].Kind == "Hearts" ? Decos[0].Amount * 100 / 80 : Decos[0].Amount;
                return a <= 60 ? "Few" : a >= 160 ? "Many" : "Normal";
            }
        }

        void SetLegacyDecos(string kind, string amount)
        {
            Decos = new List<DecoItem>();
            kind = (kind ?? "").Trim();
            if (kind.Length == 0 || kind == "None") return;
            int am = amount == "Few" ? 50 : amount == "Many" ? 200 : 100;
            if (kind == "Petals" || kind == "PetalsHearts")
            {
                Decos.Add(new DecoItem { Kind = "Petals", Amount = am * 80 / 100 });
                Decos.Add(new DecoItem { Kind = "Hearts", Amount = am * 25 / 100 });
                return;
            }
            Decos.Add(new DecoItem { Kind = kind, Amount = am });
        }

        // 첫 글귀 칸 (예전 설정·코드와 맞춤)
        QuoteItem Q0 { get { if (Quotes == null) Quotes = new List<QuoteItem>(); if (Quotes.Count == 0) Quotes.Add(new QuoteItem()); return Quotes[0]; } }
        public double QuoteX { get { return Q0.X; } }
        public double QuoteY { get { return Q0.Y; } }

        // 예전 설정 이름 (시계·글귀 같이 바꿈). 옛 설정 파일을 읽을 때만 씀
        string TextSize { set { ClockSize = value == "Small" ? 75 : value == "Large" ? 135 : 100; Q0.Size = ClockSize; } }
        string TextStyle { set { ClockStyle = value; Q0.Style = value; } }
        bool TextShine { set { ClockEffect = value ? "Shine" : "None"; Q0.Effect = ClockEffect; } }

        public static readonly string[] PosValues = { "TopLeft", "TopCenter", "TopRight", "BottomLeft", "BottomCenter", "BottomRight", "Custom" };
        public static readonly string[] PosLabels = { "왼쪽 위", "가운데 위", "오른쪽 위", "왼쪽 아래", "가운데 아래", "오른쪽 아래", "직접 (미리보기에서 드래그)" };
        public static readonly string[] OrderValues = { "Sequential", "Shuffle" };
        public static readonly string[] OrderLabels = { "차례대로", "섞어서" };
        public static readonly string[] AppearValues = { "Fade", "Type", "Rise", "Slide", "Pop", "Bounce", "Scatter", "Sync" };
        public static readonly string[] AppearLabels = { "서서히", "타자 치듯", "아래에서 올라오기", "옆에서 미끄러져", "톡 튀어나오기", "한 글자씩 통통", "흩어졌다 모이기", "화면 전환과 같이" };
        public static readonly string[] StyleValues = { "Basic", "NeonPink", "NeonBlue", "Gold", "Rainbow", "Pastel", "Dark", "Custom" };
        public static readonly string[] StyleLabels = { "기본 (흰 글씨)", "네온 핑크", "네온 하늘", "금빛", "무지개", "파스텔", "검은 글씨", "직접 선택한 색" };
        // 6.5.0: 네온 깜빡임(Flicker) 뺌 (예전 설정은 '없음'으로). 물결은 한 글자씩 차례로 들썩이게
        public static readonly string[] EffectValues = { "None", "Shine", "Wave", "Pulse", "Sparkle", "Rainbow", "ColorFlow", "Pop", "Heartbeat", "Float", "Retype", "Jitter" };
        public static readonly string[] EffectLabels = { "없음", "빛이 지나가기", "물결 (한 글자씩 차례로 들썩)", "숨쉬기 (밝아졌다 흐려짐)", "반짝이 (작은 별빛이 반짝)", "무지개 흐름", "색 흐름 (스타일 두 색 사이)", "차례로 톡톡 (한 글자씩 커졌다 돌아옴)", "두근두근", "둥실둥실", "다시 쓰기 (지웠다가 한 글자씩 다시)", "오들오들 (살짝 떨림)" };
        public static readonly string[] HourValues = { "24", "12ko", "12en", "12" };
        public static readonly string[] HourLabels = { "24시간 (15:05)", "오전/오후 (오후 3:05)", "AM/PM (3:05 PM)", "12시간 (3:05)" };
        public static readonly string[] DateValues = { "KoLong", "KoShort", "NumWeek", "Num", "NumYear", "Iso", "EnLong", "EnShort", "EnNum" };
        public static readonly string[] ShapeValues = { "Straight", "Tilt", "Arc", "Circle", "Heart" };
        public static readonly string[] ShapeLabels = { "반듯하게 (줄 바꿈)", "기울이기", "부채꼴 (휘어지게)", "동그라미 따라", "하트 따라" };
        // 움직이는 장식 종류
        public static readonly string[] DecoValues = { "Snow", "Petals", "Hearts", "Sparkle", "Fireflies", "Bubbles", "Leaves", "Rain", "Meteors", "Confetti", "Season" };
        public static readonly string[] DecoLabels = { "눈", "벚꽃잎", "하트", "반짝이", "반딧불", "비눗방울", "단풍잎", "비", "별똥별", "색종이",
                                                       "계절 따라 (겨울 눈·봄 벚꽃잎·여름 반딧불·가을 단풍잎)" };
        public static string DecoName(string kind)
        {
            if (kind != null && kind.StartsWith("Pack:")) return StyleName(kind);
            if (kind == "Season") return "계절 장식";
            int i = Array.IndexOf(DecoValues, kind);
            return i >= 0 ? DecoLabels[i] : kind;
        }

        static readonly CultureInfo ko = new CultureInfo("ko-KR"), en = new CultureInfo("en-US");

        // 날짜 표기 (오늘 날짜로 예시를 보여 줌)
        public static string FormatDate(DateTime d, string fmt)
        {
            switch (fmt)
            {
                case "KoShort": return d.ToString("M월 d일 (ddd)", ko);
                case "NumWeek": return d.ToString("M'/'d (ddd)", ko);
                case "Num": return d.ToString("M.d", ko);
                case "NumYear": return d.ToString("yyyy.M.d", ko);
                case "Iso": return d.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
                case "EnLong": return d.ToString("dddd, MMMM d", en);
                case "EnShort": return d.ToString("ddd, MMM d", en);
                case "EnNum": return d.ToString("M'/'d ddd", en);
                default: return d.ToString("M월 d일 dddd", ko);
            }
        }

        public static string[] DateLabels(DateTime d)
        {
            string[] l = new string[DateValues.Length];
            for (int i = 0; i < l.Length; i++) l[i] = FormatDate(d, DateValues[i]);
            return l;
        }

        public bool HasQuote
        {
            get
            {
                if (Quotes == null) return false;
                foreach (QuoteItem q in Quotes) if (q.Shows) return true;
                return false;
            }
        }
        public int QuoteCount { get { int n = 0; if (Quotes != null) foreach (QuoteItem q in Quotes) if (q.Shows) n++; return n; } }
        public bool Any { get { return Clock || HasQuote || (Decos != null && Decos.Count > 0); } }

        // 계절 따라면 지금 계절의 장식
        public static string SeasonKind(string kind, DateTime now)
        {
            if (kind != "Season") return kind;
            int m = now.Month;
            return (m == 12 || m <= 2) ? "Snow" : m <= 5 ? "Petals" : m <= 8 ? "Fireflies" : "Leaves";
        }

        string DecosKey(DateTime now)
        {
            List<string> l = new List<string>();
            if (Decos != null) foreach (DecoItem d in Decos) l.Add(d.Key(now));
            return string.Join("#", l.ToArray());
        }

        public OverlaySpec Clone()
        {
            OverlaySpec o = (OverlaySpec)MemberwiseClone();
            o.Quotes = new List<QuoteItem>();
            if (Quotes != null) foreach (QuoteItem q in Quotes) o.Quotes.Add(q.Clone());
            if (o.Quotes.Count == 0) o.Quotes.Add(new QuoteItem());
            o.Decos = new List<DecoItem>();
            if (Decos != null) foreach (DecoItem d in Decos) o.Decos.Add(d.Clone());
            return o;
        }

        // 그림이 달라지는 설정 (같으면 같은 꾸미기를 계속 씀)
        public string Key()
        {
            CultureInfo ci = CultureInfo.InvariantCulture;
            return string.Join("|", new string[] {
                Clock.ToString(), ClockDate.ToString(), ClockPos, ClockX.ToString("0.###", ci), ClockY.ToString("0.###", ci), ClockFont, ClockSize.ToString(),
                ClockHour, DateFormat, ClockStyle, ClockEffect, ClockColor1, ClockColor2, ClockEdge, ClockGlow.ToString(), ClockGlowColor, ClockOpacity.ToString(),
                QuotesKey(), DecosKey(DateTime.Now) });
        }

        string QuotesKey()
        {
            List<string> l = new List<string>();
            if (Quotes != null) foreach (QuoteItem q in Quotes) l.Add(q.Key());
            return string.Join("#", l.ToArray());
        }

        internal static string Pick(string value, string fallback, string[] allowed)
        {
            string v = (value ?? "").Trim();
            foreach (string a in allowed) if (string.Equals(a, v, StringComparison.OrdinalIgnoreCase)) return a;
            return fallback;
        }

        // 글자 모양: 기본 목록 + 직접 고른 색 + 꾸미기 팩 것 (Pack:팩/이름)
        internal static string PickStyle(string v)
        {
            v = (v ?? "").Trim();
            if (v.StartsWith("Pack:", StringComparison.OrdinalIgnoreCase) && v.Length > 5) return "Pack:" + v.Substring(5);
            return Pick(v, "Basic", StyleValues);
        }

        // 강조: 정해진 것 + 꾸미기 팩 강조 (Pack:팩/이름)
        internal static string PickEffect(string v)
        {
            v = (v ?? "").Trim();
            if (v.StartsWith("Pack:", StringComparison.OrdinalIgnoreCase) && v.Length > 5) return "Pack:" + v.Substring(5);
            if (v.StartsWith("Fx:")) return v;   // 강조 만들기 창의 미리보기
            return Pick(v, "None", EffectValues);
        }

        public static string EffectName(string effect)
        {
            if (effect != null && effect.StartsWith("Pack:")) { int k = effect.LastIndexOf('/'); return k >= 0 ? effect.Substring(k + 1) : effect.Substring(5); }
            int i = Array.IndexOf(EffectValues, effect);
            return i >= 0 ? EffectLabels[i] : effect;
        }

        internal static double Clamp01(double v) { return double.IsNaN(v) ? 0.5 : Math.Max(0, Math.Min(1, v)); }
        internal static int Clamp(int v, int lo, int hi) { return Math.Max(lo, Math.Min(hi, v)); }

        public static string Hex(Color c) { return "#" + c.R.ToString("X2") + c.G.ToString("X2") + c.B.ToString("X2"); }

        public static Color ParseColor(string s, Color fallback)
        {
            s = (s ?? "").Trim().TrimStart('#');
            int v;
            if (s.Length == 6 && int.TryParse(s, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out v)) return Color.FromArgb(255, (v >> 16) & 255, (v >> 8) & 255, v & 255);
            if (s.Length == 8 && int.TryParse(s, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out v)) return Color.FromArgb((v >> 24) & 255, (v >> 16) & 255, (v >> 8) & 255, v & 255);
            return fallback;
        }

        internal static string NormColor(string s, string fallback) { return Hex(ParseColor(s, ParseColor(fallback, Color.White))); }
        internal static string OptColor(string s) { return string.IsNullOrEmpty((s ?? "").Trim()) ? "" : Hex(ParseColor(s, Color.White)); }

        // 배치 값: 기본 목록 + 꾸미기 팩 것 (Pack:팩/이름)
        internal static string PickShape(string v)
        {
            v = (v ?? "").Trim();
            if (v.StartsWith("Pack:", StringComparison.OrdinalIgnoreCase) && v.Length > 5) return "Pack:" + v.Substring(5);
            return Pick(v, "Straight", ShapeValues);
        }

        public static string ShapeName(string shape)
        {
            if (shape != null && shape.StartsWith("Pack:")) return StyleName(shape);
            int i = Array.IndexOf(ShapeValues, shape);
            return i >= 0 ? ShapeLabels[i] : shape;
        }

        public void Normalize()
        {
            ClockPos = Pick(ClockPos, "BottomRight", PosValues);
            ClockHour = Pick(ClockHour, "24", HourValues);
            DateFormat = Pick(DateFormat, "KoLong", DateValues);
            ClockStyle = PickStyle(ClockStyle);
            ClockEffect = PickEffect(ClockEffect);
            ClockColor1 = NormColor(ClockColor1, "#FFFFFF"); ClockColor2 = NormColor(ClockColor2, ClockColor1); ClockEdge = NormColor(ClockEdge, "#000000");
            ClockGlowColor = OptColor(ClockGlowColor);
            ClockSize = Clamp(ClockSize, 30, 400);
            ClockOpacity = Clamp(ClockOpacity, 10, 100);
            if (Quotes == null) Quotes = new List<QuoteItem>();
            if (Quotes.Count == 0) Quotes.Add(new QuoteItem());
            while (Quotes.Count > MaxQuotes) Quotes.RemoveAt(Quotes.Count - 1);
            foreach (QuoteItem q in Quotes) q.Normalize();
            if (Decos == null) Decos = new List<DecoItem>();
            Decos.RemoveAll(d => d == null);
            foreach (DecoItem d in Decos) d.Normalize();
            Decos.RemoveAll(d => d.Kind == "None");
            while (Decos.Count > MaxDecos) Decos.RemoveAt(Decos.Count - 1);
            ClockX = Clamp01(ClockX); ClockY = Clamp01(ClockY);
            ClockFont = (ClockFont ?? "").Trim();
        }

        public static string StyleName(string style)
        {
            if (style != null && style.StartsWith("Pack:")) { int k = style.LastIndexOf('/'); return k >= 0 ? style.Substring(k + 1) : style.Substring(5); }
            int i = Array.IndexOf(StyleValues, style);
            return i >= 0 ? StyleLabels[i] : style;
        }

        public string Describe()
        {
            List<string> p = new List<string>();
            if (Clock) p.Add(ClockDate ? "시계·날짜" : "시계");
            int nq = QuoteCount;
            if (nq > 1) p.Add("글귀 " + nq + "칸");
            else if (HasQuote)
            {
                QuoteItem q1 = null;
                foreach (QuoteItem q in Quotes) if (q.Shows) { q1 = q; break; }
                p.Add(q1.Shape == "Straight" ? "글귀" : "글귀(" + ShapeName(q1.Shape).Split(' ')[0] + ")");
            }
            if (Decos != null && Decos.Count > 0)
            {
                List<string> dn = new List<string>();
                foreach (DecoItem d in Decos) dn.Add(DecoName(d.Kind));
                p.Add(string.Join("·", dn.ToArray()) + " 장식");
            }
            if (Clock && ClockStyle != "Basic") p.Add("시계 " + StyleName(ClockStyle));
            if (nq == 1)
                foreach (QuoteItem q in Quotes) if (q.Shows && !q.SameLook && q.Style != "Basic") { p.Add("글귀 " + StyleName(q.Style)); break; }
            return p.Count == 0 ? "없음" : string.Join(" · ", p.ToArray());
        }

        public void ToIni(IniSection s)
        {
            CultureInfo ci = CultureInfo.InvariantCulture;
            s.Set("OvClock", Clock ? "true" : "false");
            s.Set("OvClockDate", ClockDate ? "true" : "false");
            s.Set("OvClockPos", ClockPos);
            s.Set("OvClockX", ClockX.ToString("0.####", ci));
            s.Set("OvClockY", ClockY.ToString("0.####", ci));
            s.Set("OvClockFont", ClockFont);
            s.Set("OvClockSize", ClockSize.ToString(ci));
            s.Set("OvClockHour", ClockHour);
            s.Set("OvDateFormat", DateFormat);
            s.Set("OvClockStyle", ClockStyle);
            s.Set("OvClockEffect", ClockEffect);
            s.Set("OvClockColor1", ClockColor1);
            s.Set("OvClockColor2", ClockColor2);
            s.Set("OvClockEdge", ClockEdge);
            s.Set("OvClockGlow", ClockGlow ? "true" : "false");
            s.Set("OvClockGlowColor", ClockGlowColor);
            s.Set("OvClockOpacity", ClockOpacity.ToString(ci));
            s.Set("OvQuoteCount", Quotes.Count.ToString(ci));
            for (int i = 0; i < Quotes.Count; i++) Quotes[i].ToIni(s, i);
            for (int i = Quotes.Count; i < MaxQuotes; i++) QuoteItem.Remove(s, i);   // 지운 칸의 예전 값
            s.Set("OvParticles", Particles);   // 예전 버전으로 돌아가도 읽게
            s.Set("OvAmount", Amount);
            s.Set("OvDecoCount", Decos.Count.ToString(ci));
            for (int i = 0; i < MaxDecos; i++)
            {
                if (i < Decos.Count) Decos[i].ToIni(s, i);
                else DecoItem.Remove(s, i);
            }
        }

        internal static double Num(IniSection s, string key, double fallback)
        {
            double v;
            return double.TryParse(s.Get(key, ""), NumberStyles.Float, CultureInfo.InvariantCulture, out v) ? v : fallback;
        }

        internal static int Int(IniSection s, string key, int fallback)
        {
            int v;
            return int.TryParse(s.Get(key, ""), NumberStyles.Integer, CultureInfo.InvariantCulture, out v) ? v : fallback;
        }

        public static OverlaySpec FromIni(IniSection s)
        {
            OverlaySpec o = new OverlaySpec();
            o.Clock = s.GetBool("OvClock", false);
            o.ClockDate = s.GetBool("OvClockDate", true);
            o.ClockPos = s.Get("OvClockPos", o.ClockPos);
            o.ClockX = Num(s, "OvClockX", o.ClockX);
            o.ClockY = Num(s, "OvClockY", o.ClockY);
            o.ClockFont = s.Get("OvClockFont", "");
            // 예전 설정 (시계·글귀 같이): 새 값이 없으면 이걸로
            o.TextSize = s.Get("OvTextSize", "Medium");
            o.TextStyle = s.Get("OvTextStyle", "Basic");
            o.TextShine = s.GetBool("OvTextShine", false);
            o.ClockSize = Int(s, "OvClockSize", o.ClockSize);
            o.ClockStyle = s.Get("OvClockStyle", o.ClockStyle);
            o.ClockEffect = s.Get("OvClockEffect", o.ClockEffect);
            o.ClockHour = s.Get("OvClockHour", o.ClockHour);
            o.DateFormat = s.Get("OvDateFormat", o.DateFormat);
            o.ClockColor1 = s.Get("OvClockColor1", o.ClockColor1);
            o.ClockColor2 = s.Get("OvClockColor2", o.ClockColor2);
            o.ClockEdge = s.Get("OvClockEdge", o.ClockEdge);
            o.ClockGlow = s.GetBool("OvClockGlow", false);
            o.ClockGlowColor = s.Get("OvClockGlowColor", "");
            o.ClockOpacity = Int(s, "OvClockOpacity", 100);
            // 글귀 칸들: 첫 칸은 예전 이름 (예전 설정의 글자 크기·모양·강조가 기본값)
            int count = Math.Max(1, Math.Min(MaxQuotes, Int(s, "OvQuoteCount", 1)));
            QuoteItem first = o.Quotes[0];   // 예전 설정 값이 들어 있음
            o.Quotes = new List<QuoteItem>();
            for (int i = 0; i < count; i++) o.Quotes.Add(QuoteItem.FromIni(s, i, first));
            if (s.Values.ContainsKey("OvDecoCount"))
            {
                int dc = Math.Max(0, Math.Min(MaxDecos, Int(s, "OvDecoCount", 0)));
                o.Decos = new List<DecoItem>();
                for (int i = 0; i < dc; i++) o.Decos.Add(DecoItem.FromIni(s, i));
            }
            else o.SetLegacyDecos(s.Get("OvParticles", "None"), s.Get("OvAmount", "Normal"));
            o.Normalize();
            return o;
        }
    }

    // 움직이는 장식 하나 (종류·양·크기·빠르기·바람·투명도·색)
    public class DecoItem
    {
        public string Kind = "Snow";      // OverlaySpec.DecoValues, Pack:팩/이름
        public int Amount = 100;          // 양 % (10~800)
        public int Size = 100;            // 크기 % (30~500)
        public int Speed = 100;           // 빠르기 % (10~500)
        public int Wind;                  // 바람 (-100 왼쪽 ~ 100 오른쪽)
        public int Opacity = 100;         // 진하기 % (10~100)
        public string Color = "";         // 색 ("" = 기본 색)

        public DecoItem Clone() { return (DecoItem)MemberwiseClone(); }

        public string Key(DateTime now)
        {
            return string.Join("/", new string[] { OverlaySpec.SeasonKind(Kind, now), Amount.ToString(), Size.ToString(), Speed.ToString(), Wind.ToString(), Opacity.ToString(), Color });
        }

        public void Normalize()
        {
            string k = (Kind ?? "").Trim();
            if (k.StartsWith("Pack:", StringComparison.OrdinalIgnoreCase) && k.Length > 5) Kind = "Pack:" + k.Substring(5);
            else Kind = Array.IndexOf(OverlaySpec.DecoValues, k) >= 0 ? k : "None";
            Amount = OverlaySpec.Clamp(Amount, 10, 800);
            Size = OverlaySpec.Clamp(Size, 30, 500);
            Speed = OverlaySpec.Clamp(Speed, 10, 500);
            Wind = OverlaySpec.Clamp(Wind, -100, 100);
            Opacity = OverlaySpec.Clamp(Opacity, 10, 100);
            Color = OverlaySpec.OptColor(Color);
        }

        static string K(int i, string name) { return "OvD" + (i + 1) + name; }
        static readonly string[] Names = { "Kind", "Amount", "Size", "Speed", "Wind", "Opacity", "Color" };

        public void ToIni(IniSection s, int i)
        {
            CultureInfo ci = CultureInfo.InvariantCulture;
            s.Set(K(i, "Kind"), Kind);
            s.Set(K(i, "Amount"), Amount.ToString(ci));
            s.Set(K(i, "Size"), Size.ToString(ci));
            s.Set(K(i, "Speed"), Speed.ToString(ci));
            s.Set(K(i, "Wind"), Wind.ToString(ci));
            s.Set(K(i, "Opacity"), Opacity.ToString(ci));
            s.Set(K(i, "Color"), Color);
        }

        public static void Remove(IniSection s, int i) { foreach (string n in Names) s.Values.Remove(K(i, n)); }

        public static DecoItem FromIni(IniSection s, int i)
        {
            DecoItem d = new DecoItem();
            d.Kind = s.Get(K(i, "Kind"), d.Kind);
            d.Amount = OverlaySpec.Int(s, K(i, "Amount"), 100);
            d.Size = OverlaySpec.Int(s, K(i, "Size"), 100);
            d.Speed = OverlaySpec.Int(s, K(i, "Speed"), 100);
            d.Wind = OverlaySpec.Int(s, K(i, "Wind"), 0);
            d.Opacity = OverlaySpec.Int(s, K(i, "Opacity"), 100);
            d.Color = s.Get(K(i, "Color"), "");
            return d;
        }
    }

    // 글귀 칸 하나 (파일·자리·글꼴·크기·모양·스타일·강조·투명도)
    public class QuoteItem
    {
        public bool On;                             // 보이기
        public string File = "";                    // txt (한 줄에 하나)
        public string Pos = "BottomLeft";           // OverlaySpec.PosValues
        public double X = 0.25, Y = 0.88;           // Custom 일 때 가운데 자리
        public string Font = "";
        public int Size = 100;
        public string Order = "Sequential";         // Sequential / Shuffle
        public string Appear = "Fade";              // OverlaySpec.AppearValues
        public int Width;                           // 칸 너비 (화면 폭 %, 0 = 자동)
        public string Shape = "Straight";           // 배치: ShapeValues, Pack:팩/이름(직접 그린 곡선)
        public int Angle = -12;                     // 기울이기 각도 (-90~90)
        public int Bend = 60;                       // 부채꼴 휘는 정도 (-100~100)
        public string Style = "Basic";
        public string Effect = "None";
        public string Color1 = "#FFFFFF", Color2 = "#FFFFFF", Edge = "#000000";
        public bool Glow;
        public string GlowColor = "";               // "" = 테두리 색
        public int Opacity = 100;                   // 진하기 % (10~100)
        public bool SameLook;                       // 시계와 같은 스타일·색·강조
        public string Emoji = "Color";              // 이모지 색: Color = 원래 색, Style = 글귀 스타일 색 (글귀마다 [이모지:…] 로 바꿀 수 있음)
        public bool TintGlow = true;                // 강조 색 글자는 빛 번짐도 그 색으로

        public static readonly string[] EmojiValues = { "Color", "Style" };
        public static readonly string[] EmojiLabels = { "원래 색", "글귀 색 (스타일 따라)" };

        public bool Shows { get { return On && !string.IsNullOrEmpty(File); } }

        public QuoteItem Clone() { return (QuoteItem)MemberwiseClone(); }

        public string Key()
        {
            CultureInfo ci = CultureInfo.InvariantCulture;
            return string.Join("|", new string[] { Shows.ToString(), Pos, X.ToString("0.###", ci), Y.ToString("0.###", ci), Font, Size.ToString(), Appear,
                Width.ToString(), Shape, Angle.ToString(), Bend.ToString(), Style, Effect, Color1, Color2, Edge, Glow.ToString(), GlowColor, Opacity.ToString(), SameLook.ToString(), Emoji, TintGlow.ToString() });
        }

        public void Normalize()
        {
            Pos = OverlaySpec.Pick(Pos, "BottomLeft", OverlaySpec.PosValues);
            Order = OverlaySpec.Pick(Order, "Sequential", OverlaySpec.OrderValues);
            Appear = OverlaySpec.Pick(Appear, "Fade", OverlaySpec.AppearValues);
            Shape = OverlaySpec.PickShape(Shape);
            Style = OverlaySpec.PickStyle(Style);
            Effect = OverlaySpec.PickEffect(Effect);
            Color1 = OverlaySpec.NormColor(Color1, "#FFFFFF"); Color2 = OverlaySpec.NormColor(Color2, Color1); Edge = OverlaySpec.NormColor(Edge, "#000000");
            GlowColor = OverlaySpec.OptColor(GlowColor);
            Size = OverlaySpec.Clamp(Size, 30, 400);
            Opacity = OverlaySpec.Clamp(Opacity, 10, 100);
            Emoji = OverlaySpec.Pick(Emoji, "Color", EmojiValues);
            Width = Width <= 0 ? 0 : OverlaySpec.Clamp(Width, 10, 100);
            Angle = OverlaySpec.Clamp(Angle, -90, 90);
            Bend = OverlaySpec.Clamp(Bend, -100, 100);
            if (Math.Abs(Bend) < 10) Bend = Bend < 0 ? -10 : 10;
            X = OverlaySpec.Clamp01(X); Y = OverlaySpec.Clamp01(Y);
            Font = (Font ?? "").Trim();
            File = Environment.ExpandEnvironmentVariables((File ?? "").Trim().Trim(new char[] { '"' }));
        }

        // 설정 이름: 첫 칸은 예전 이름 (OvQuote, OvQuoteFile ...), 둘째 칸부터 OvQ2File ...
        static string K(int index, string name)
        {
            if (index == 0) return name == "On" ? "OvQuote" : name == "SameLook" ? "OvSameLook" : "OvQuote" + name;
            return "OvQ" + (index + 1) + name;
        }

        static readonly string[] Names = { "On", "File", "Pos", "X", "Y", "Font", "Size", "Order", "Appear", "Width", "Shape", "Angle", "Bend",
                                           "Style", "Effect", "Color1", "Color2", "Edge", "Glow", "GlowColor", "Opacity", "SameLook", "Emoji", "TintGlow" };

        public void ToIni(IniSection s, int index)
        {
            CultureInfo ci = CultureInfo.InvariantCulture;
            s.Set(K(index, "On"), On ? "true" : "false");
            s.Set(K(index, "File"), File);
            s.Set(K(index, "Pos"), Pos);
            s.Set(K(index, "X"), X.ToString("0.####", ci));
            s.Set(K(index, "Y"), Y.ToString("0.####", ci));
            s.Set(K(index, "Font"), Font);
            s.Set(K(index, "Size"), Size.ToString(ci));
            s.Set(K(index, "Order"), Order);
            s.Set(K(index, "Appear"), Appear);
            s.Set(K(index, "Width"), Width.ToString(ci));
            s.Set(K(index, "Shape"), Shape);
            s.Set(K(index, "Angle"), Angle.ToString(ci));
            s.Set(K(index, "Bend"), Bend.ToString(ci));
            s.Set(K(index, "Style"), Style);
            s.Set(K(index, "Effect"), Effect);
            s.Set(K(index, "Color1"), Color1);
            s.Set(K(index, "Color2"), Color2);
            s.Set(K(index, "Edge"), Edge);
            s.Set(K(index, "Glow"), Glow ? "true" : "false");
            s.Set(K(index, "GlowColor"), GlowColor);
            s.Set(K(index, "Opacity"), Opacity.ToString(ci));
            s.Set(K(index, "SameLook"), SameLook ? "true" : "false");
            s.Set(K(index, "Emoji"), Emoji);
            s.Set(K(index, "TintGlow"), TintGlow ? "true" : "false");
        }

        public static void Remove(IniSection s, int index)
        {
            if (index == 0) return;
            foreach (string n in Names) s.Values.Remove(K(index, n));
        }

        // basis: 값이 없을 때 쓸 기본 (첫 칸은 예전 설정의 글자 크기·모양·강조)
        public static QuoteItem FromIni(IniSection s, int index, QuoteItem basis)
        {
            QuoteItem q = index == 0 && basis != null ? basis.Clone() : new QuoteItem();
            if (index > 0 && basis != null) { q.Size = basis.Size; q.Style = basis.Style; q.Effect = basis.Effect; }
            q.On = s.GetBool(K(index, "On"), index > 0);
            q.File = s.Get(K(index, "File"), "");
            q.Pos = s.Get(K(index, "Pos"), q.Pos);
            q.X = OverlaySpec.Num(s, K(index, "X"), q.X);
            q.Y = OverlaySpec.Num(s, K(index, "Y"), q.Y);
            q.Font = s.Get(K(index, "Font"), "");
            q.Size = OverlaySpec.Int(s, K(index, "Size"), q.Size);
            q.Order = s.Get(K(index, "Order"), q.Order);
            q.Appear = s.Get(K(index, "Appear"), q.Appear);
            q.Width = OverlaySpec.Int(s, K(index, "Width"), 0);
            q.Shape = s.Get(K(index, "Shape"), q.Shape);
            q.Angle = OverlaySpec.Int(s, K(index, "Angle"), q.Angle);
            q.Bend = OverlaySpec.Int(s, K(index, "Bend"), q.Bend);
            q.Style = s.Get(K(index, "Style"), q.Style);
            q.Effect = s.Get(K(index, "Effect"), q.Effect);
            q.Color1 = s.Get(K(index, "Color1"), q.Color1);
            q.Color2 = s.Get(K(index, "Color2"), q.Color2);
            q.Edge = s.Get(K(index, "Edge"), q.Edge);
            q.Glow = s.GetBool(K(index, "Glow"), false);
            q.GlowColor = s.Get(K(index, "GlowColor"), "");
            q.Opacity = OverlaySpec.Int(s, K(index, "Opacity"), 100);
            q.SameLook = s.GetBool(K(index, "SameLook"), false);   // 기본은 시계·글귀 따로
            q.Emoji = s.Get(K(index, "Emoji"), "Color");
            q.TintGlow = s.GetBool(K(index, "TintGlow"), true);
            return q;
        }
    }
}
