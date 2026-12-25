// 꾸미기 그림 지문: 장식·강조·스타일·글귀 모양·나타나기를 하나씩 그려서 지문을 적음 → 코드를 옮기기 전과 후가 같아야 함 (6.9.6)
// 쓰기: DrawHash.exe <작업 폴더>  → <폴더>/draw.txt
using System; using System.Collections.Generic; using System.Drawing; using System.IO; using System.Runtime.InteropServices; using System.Security.Cryptography; using System.Text; using WallpaperChanger;
static class DH
{
    const int W = 960, H = 540;
    static readonly List<string> lines = new List<string>(); static byte[] buf = new byte[W * H * 4];
    static int blank;
    static void Shot(string name, OverlaySpec spec, string text, bool now, params double[] ts)
    {
        spec.Normalize();
        OverlayLayer o = new OverlayLayer(W, H, spec);
        if (text != null) { QuoteSprite q = o.MakeQuote(text); if (now) o.SetQuoteNow(q); else o.SetQuote(q); }
        double t0 = OverlayLayer.Now; IntPtr p = Marshal.AllocHGlobal(W * H * 4); StringBuilder s = new StringBuilder(name + ":");
        try
        {
            foreach (double t in ts)
            {
                for (int i = 0; i < buf.Length; i++) buf[i] = (byte)(i % 4 == 3 ? 255 : 60 + i / 4 % W % 40);
                byte[] before = (byte[])buf.Clone(); Marshal.Copy(buf, 0, p, buf.Length);
                o.Draw(p, W * 4, now ? t : t0 + t, new List<Rectangle>()); Marshal.Copy(p, buf, 0, buf.Length);
                bool same = true; for (int i = 0; i < buf.Length && same; i++) same = buf[i] == before[i]; if (same) blank++;
                using (MD5 m = MD5.Create()) s.Append(" " + BitConverter.ToString(m.ComputeHash(buf), 0, 5).Replace("-", ""));
            }
        }
        finally { Marshal.FreeHGlobal(p); }
        lines.Add(s.ToString());
    }
    static OverlaySpec Base() { OverlaySpec s = new OverlaySpec(); s.Clock = false; return s; }
    static OverlaySpec Quote(Action<QuoteItem> f) { OverlaySpec s = Base(); QuoteItem q = s.Quotes[0]; q.On = true; q.File = "x.txt"; q.Pos = "TopCenter"; q.Size = 160; f(q); return s; }
    [STAThread]
    static int Main(string[] a)
    {
        AppInfo.Dir = Path.GetFullPath(a[0]); Directory.CreateDirectory(AppInfo.Dir);
        string text = "오늘도 [#FF80C0]좋은[/] 하루\nHello 123 \u2665";
        foreach (string k in OverlaySpec.DecoValues)
        {
            OverlaySpec s = Base(); s.Decos.Add(new DecoItem { Kind = k }); Shot("장식 " + k, s, null, true, 0, 1234, 98765);
            s = Base(); s.Decos.Add(new DecoItem { Kind = k, Amount = 200, Size = 150, Speed = 200, Wind = 60, Opacity = 70, Color = "#40C0FF" }); Shot("장식+ " + k, s, null, true, 500, 7777);
        }
        foreach (string e in OverlaySpec.EffectValues) foreach (string st in new string[] { "Basic", "NeonPink", "Rainbow" })
            Shot("강조 " + e + "/" + st, Quote(delegate (QuoteItem q) { q.Effect = e; q.Style = st; }), text, true, 100, 2300, 4700, 9100);
        foreach (string st in OverlaySpec.StyleValues) Shot("스타일 " + st, Quote(delegate (QuoteItem q) { q.Style = st; q.Color1 = "#FFE080"; q.Color2 = "#80E0FF"; q.Glow = st == "Custom"; }), text, true, 100);
        foreach (string sh in OverlaySpec.ShapeValues) foreach (int op in new int[] { 100, 50 }) Shot("모양 " + sh + op, Quote(delegate (QuoteItem q) { q.Shape = sh; q.Opacity = op; q.Pos = "Custom"; q.X = q.Y = 0.5; q.Effect = "Wave"; }), text, true, 100, 3000);
        foreach (string em in QuoteItem.EmojiValues) Shot("이모지 " + em, Quote(delegate (QuoteItem q) { q.Emoji = em; }), "하트 \u2764 별 \u2B50", true, 100);
        foreach (string pos in OverlaySpec.PosValues) Shot("자리 " + pos, Quote(delegate (QuoteItem q) { q.Pos = pos; q.Width = 30; }), "조금 긴 글이라 줄이 바뀌는 글귀예요", true, 100);
        File.WriteAllLines(Path.Combine(AppInfo.Dir, "draw.txt"), lines.ToArray(), new UTF8Encoding(false));
        Console.WriteLine(lines.Count + "가지, 아무것도 안 그려진 장면 " + blank);
        return 0;
    }
}
