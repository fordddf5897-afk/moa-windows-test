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
    // 움직이는 장식(눈·꽃잎·반짝이·비눗방울…): 그림 만들기, 시각에 따른 자리, 꾸미기 팩 장식
    // 6.9.6: Overlay.cs 에서 옮김 (내용은 그대로). 필드는 Overlay.cs 에
    public partial class OverlayLayer
    {
        // ---------------- 입자 ----------------
        const int Rotations = 12;

        static int Count(string kind, int amount)
        {
            switch (kind)
            {
                case "Snow": return new int[] { 45, 100, 200 }[amount];
                case "Petals": return new int[] { 16, 34, 68 }[amount];
                case "Hearts": return new int[] { 12, 26, 52 }[amount];
                case "Leaves": return new int[] { 12, 26, 52 }[amount];
                case "Confetti": return new int[] { 25, 55, 110 }[amount];
                case "Rain": return new int[] { 60, 140, 280 }[amount];
                case "Bubbles": return new int[] { 8, 16, 32 }[amount];
                case "Fireflies": return new int[] { 14, 30, 60 }[amount];
                case "Meteors": return new int[] { 2, 4, 8 }[amount];
                default: return new int[] { 14, 30, 60 }[amount];   // Sparkle
            }
        }

        void BuildParticles()
        {
            decos.Clear();
            for (int i = 0; i < Spec.Decos.Count; i++)
            {
                try
                {
                    DecoLayer L = BuildLayer(Spec.Decos[i], i);
                    if (L != null && L.Parts.Length > 0) { L.Key = i + ":" + OverlaySpec.SeasonKind(Spec.Decos[i].Kind, DateTime.Now); decos.Add(L); }
                }
                catch (Exception ex) { Log.Write("장식 " + (i + 1) + "을(를) 만들지 못했어요 - " + ex.Message); }
            }
        }

        // 장식 하나: 그림(크기·색·진하기를 미리 넣어 둠) + 하나하나의 움직임
        DecoLayer BuildLayer(DecoItem it, int index)
        {
            DecoLayer L = new DecoLayer();
            string kind = OverlaySpec.SeasonKind(it.Kind, DateTime.Now);
            L.Kind = kind;
            L.SpeedK = it.Speed / 100.0;
            L.WindPx = it.Wind / 100.0 * 70 * scale;
            if (kind == "None") return null;
            if (kind.StartsWith("Pack:")) { if (!BuildPackParticles(L, it, kind.Substring(5), index)) return null; FinishSprites(L, it); return L; }
            Random r = new Random(W * 31 + H * 17 + kind.Length + index * 7919);
            double areaK = Math.Sqrt((double)W * H / (1920.0 * 1080.0));
            int n = Math.Max(1, Math.Min(800, (int)Math.Round(Count(kind, 1) * it.Amount / 100.0 * (kind == "Meteors" ? 1 : areaK))));
            float s = (float)scale;
            float ss = s * it.Size / 100f;   // 그림 크기
            Particle[] parts = new Particle[n];
            Sprite[][] pSprites;
            if (kind == "Snow")
                pSprites = new Sprite[][] { new Sprite[] { Dot(3.0 * ss, 0.95, Color.White) }, new Sprite[] { Dot(4.6 * ss, 0.9, Color.White) }, new Sprite[] { Dot(6.6 * ss, 0.85, Color.White) } };
            else if (kind == "Petals")
                pSprites = new Sprite[][] { Turned(PetalPath, 9 * ss, Color.FromArgb(255, 255, 214, 226), Color.FromArgb(255, 247, 160, 186)),
                                            Turned(PetalPath, 6.5 * ss, Color.FromArgb(255, 255, 228, 236), Color.FromArgb(255, 245, 175, 198)) };
            else if (kind == "Hearts")
                pSprites = new Sprite[][] { Turned(HeartPath, 6.5 * ss, Color.FromArgb(255, 255, 140, 170), Color.FromArgb(255, 232, 72, 112)),
                                            Turned(HeartPath, 5 * ss, Color.FromArgb(255, 255, 170, 195), Color.FromArgb(255, 238, 100, 140)) };
            else if (kind == "Leaves")
                pSprites = new Sprite[][] { Turned(MaplePath, 16 * ss, Color.FromArgb(255, 240, 90, 50), Color.FromArgb(255, 160, 30, 20)),
                                            Turned(MaplePath, 14 * ss, Color.FromArgb(255, 250, 160, 50), Color.FromArgb(255, 190, 90, 20)),
                                            Turned(MaplePath, 12 * ss, Color.FromArgb(255, 250, 215, 70), Color.FromArgb(255, 200, 150, 30)) };
            else if (kind == "Confetti")
            {
                Color[] cs = { Color.FromArgb(255, 255, 110, 150), Color.FromArgb(255, 255, 210, 70), Color.FromArgb(255, 90, 220, 170),
                               Color.FromArgb(255, 90, 170, 255), Color.FromArgb(255, 190, 130, 255), Color.FromArgb(255, 255, 140, 90) };
                pSprites = new Sprite[cs.Length][];
                for (int i = 0; i < cs.Length; i++) pSprites[i] = Turned(RectPath, 7.5 * ss, cs[i], Color.FromArgb(255, cs[i].R * 3 / 4, cs[i].G * 3 / 4, cs[i].B * 3 / 4));
            }
            else if (kind == "Rain")
                pSprites = new Sprite[][] { new Sprite[] { Streak(16 * ss, 1.1 * ss, 0.38, 0.26) }, new Sprite[] { Streak(22 * ss, 1.2 * ss, 0.48, 0.26) }, new Sprite[] { Streak(30 * ss, 1.4 * ss, 0.55, 0.26) } };
            else if (kind == "Bubbles")
                pSprites = new Sprite[][] { new Sprite[] { Bubble(9 * ss) }, new Sprite[] { Bubble(14 * ss) }, new Sprite[] { Bubble(21 * ss) } };
            else if (kind == "Fireflies")
                pSprites = new Sprite[][] { new Sprite[] { Glow(7 * ss, Color.FromArgb(255, 215, 255, 110)) }, new Sprite[] { Glow(9.5 * ss, Color.FromArgb(255, 240, 255, 150)) } };
            else if (kind == "Meteors")
                pSprites = new Sprite[][] { new Sprite[] { Meteor(150 * ss, 2.2 * ss) }, new Sprite[] { Meteor(210 * ss, 2.8 * ss) } };
            else
                pSprites = new Sprite[][] { new Sprite[] { Star(7 * ss), Star(11 * ss), Star(15 * ss), Star(20 * ss) } };

            for (int i = 0; i < n; i++)
            {
                Particle p = new Particle();
                p.X0 = (float)(r.NextDouble() * W);
                p.Y0 = (float)(r.NextDouble() * (H + 80 * s));
                p.Phase = (float)(r.NextDouble() * Math.PI * 2);
                p.Freq = (float)(0.1 + r.NextDouble() * 0.3);
                switch (kind)
                {
                    case "Snow":
                        p.Variant = r.Next(10) < 5 ? 0 : r.Next(10) < 7 ? 1 : 2;
                        p.Speed = (float)((22 + 18 * p.Variant + r.NextDouble() * 20) * s);     // px/초 (큰 눈송이가 더 빨리)
                        p.Drift = (float)(6 * s);
                        p.Amp = (float)((6 + r.NextDouble() * 18) * s);
                        break;
                    case "Petals":
                    case "Hearts":
                    case "Leaves":
                    case "Confetti":
                        int v = r.Next(10);
                        p.Variant = kind == "Confetti" ? r.Next(pSprites.Length) : (kind == "Leaves" ? (v < 5 ? 0 : v < 8 ? 1 : 2) : (v < 6 ? 0 : 1));
                        p.Speed = (float)((kind == "Confetti" ? 40 : 28) + r.NextDouble() * 30) * s;
                        p.Drift = (float)((kind == "Leaves" ? 8 : 14) + r.NextDouble() * 26) * s;
                        p.Amp = (float)((14 + r.NextDouble() * 26) * s);
                        p.Spin = (float)((30 + r.NextDouble() * 90) * (r.Next(2) == 0 ? -1 : 1));   // 도/초
                        p.Rot0 = (float)(r.NextDouble() * 360);
                        break;
                    case "Rain":
                        p.Variant = r.Next(3);
                        p.Speed = (float)((650 + r.NextDouble() * 350 + p.Variant * 120) * s);
                        p.Drift = (float)(p.Speed * 0.26);                    // 빗줄기 기울기와 같게
                        break;
                    case "Bubbles":
                        p.Variant = r.Next(10) < 5 ? 0 : r.Next(10) < 7 ? 1 : 2;
                        p.Speed = (float)((25 + r.NextDouble() * 25 - p.Variant * 4) * s);   // 위로
                        p.Amp = (float)((10 + r.NextDouble() * 22) * s);
                        p.Freq = (float)(0.15 + r.NextDouble() * 0.25);
                        break;
                    case "Fireflies":
                        p.Variant = r.Next(2);
                        p.Amp = (float)((40 + r.NextDouble() * 80) * s); p.Amp2 = (float)((30 + r.NextDouble() * 60) * s);
                        p.Freq = (float)(0.05 + r.NextDouble() * 0.08); p.Freq2 = (float)(0.04 + r.NextDouble() * 0.09);
                        p.Phase2 = (float)(r.NextDouble() * Math.PI * 2);
                        p.Speed = (float)((4 + r.NextDouble() * 8) * s);       // 아주 천천히 위로 떠오름
                        p.Period = (float)(1.6 + r.NextDouble() * 2.4);       // 깜빡이는 주기(초)
                        break;
                    case "Meteors":
                        p.Variant = r.Next(2);
                        p.Period = (float)(3.5 + r.NextDouble() * 5.5);       // 초
                        p.Offset = (float)(r.NextDouble() * 9);
                        break;
                    default:   // Sparkle
                        p.Period = (float)(2.2 + r.NextDouble() * 2.6);
                        p.Offset = (float)(r.NextDouble() * 10);
                        p.Variant = i;
                        break;
                }
                parts[i] = p;
            }
            L.Parts = parts;
            L.Sprites = pSprites;
            FinishSprites(L, it);
            return L;
        }

        // 고른 색·진하기를 그림에 넣어 둠
        static void FinishSprites(DecoLayer L, DecoItem it)
        {
            Color tint = string.IsNullOrEmpty(it.Color) ? Color.Empty : OverlaySpec.ParseColor(it.Color, Color.Empty);
            foreach (Sprite[] set in L.Sprites)
                foreach (Sprite sp in set)
                {
                    L.Tall = Math.Max(L.Tall, sp.H);
                    if (tint != Color.Empty) Tint(sp, tint);
                    Fade(sp, it.Opacity);
                }
        }

        // 색 바꾸기: 밝기는 그대로 두고 고른 색으로 (밝은 곳은 살짝 흰빛 남김)
        static void Tint(Sprite sp, Color c)
        {
            byte[] px = sp.Px;
            for (int i = 0; i < px.Length; i += 4)
            {
                int a = px[i + 3];
                if (a == 0) continue;
                double b = px[i] * 255.0 / a, g = px[i + 1] * 255.0 / a, rr = px[i + 2] * 255.0 / a;
                double l = (0.299 * rr + 0.587 * g + 0.114 * b) / 255.0;
                double k = 0.6 + 0.55 * l, hi = Math.Max(0, (l - 0.85) / 0.15) * 0.5;
                double nr = Math.Min(255, c.R * k), ng = Math.Min(255, c.G * k), nb = Math.Min(255, c.B * k);
                nr += (255 - nr) * hi; ng += (255 - ng) * hi; nb += (255 - nb) * hi;
                px[i] = (byte)(nb * a / 255); px[i + 1] = (byte)(ng * a / 255); px[i + 2] = (byte)(nr * a / 255);
            }
        }

        // 꾸미기 팩 장식: 팩의 PNG 를 크기에 맞춰 줄이고 (돌면) 12방향으로 돌려 둠
        bool BuildPackParticles(DecoLayer L, DecoItem it, string key, int index)
        {
            OverlayPacks.ParticleDef d = OverlayPacks.Particle(key);
            if (d == null) return false;
            float s = (float)scale;
            float ss = s * it.Size / 100f;
            List<Sprite[]> sets = new List<Sprite[]>();
            foreach (string name in d.Images)
            {
                string path = Path.Combine(d.Dir, name);
                if (!File.Exists(path)) continue;
                try
                {
                    using (FileStream fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
                    using (Image img = Image.FromStream(fs))
                    {
                        double size = d.Size * ss;
                        double k = size / Math.Max(1, Math.Max(img.Width, img.Height));
                        int w = Math.Max(2, (int)Math.Round(img.Width * k)), h = Math.Max(2, (int)Math.Round(img.Height * k));
                        int rots = Math.Abs(d.Spin) > 0.1 ? Rotations : 1;
                        int box = (int)Math.Ceiling(Math.Sqrt(w * w + h * h)) + 2;
                        Sprite[] set = new Sprite[rots];
                        for (int ri = 0; ri < rots; ri++)
                        {
                            using (Bitmap b = new Bitmap(rots > 1 ? box : w, rots > 1 ? box : h, PixelFormat.Format32bppPArgb))
                            {
                                using (Graphics g = Graphics.FromImage(b))
                                {
                                    g.Clear(Color.Transparent);
                                    g.InterpolationMode = InterpolationMode.HighQualityBicubic;
                                    g.PixelOffsetMode = PixelOffsetMode.Half;
                                    if (rots > 1)
                                    {
                                        g.TranslateTransform(box / 2f, box / 2f);
                                        g.RotateTransform(ri * 360f / rots);
                                        g.DrawImage(img, new RectangleF(-w / 2f, -h / 2f, w, h));
                                    }
                                    else g.DrawImage(img, new Rectangle(0, 0, w, h));
                                }
                                set[ri] = FromBitmap(b);
                            }
                        }
                        sets.Add(set);
                    }
                }
                catch (Exception ex) { Log.Write("꾸미기 팩 장식 그림을 읽지 못했어요 (" + name + ") - " + ex.Message); }
            }
            if (sets.Count == 0) return false;
            L.Pack = d;
            L.Kind = "Pack";
            L.Sprites = sets.ToArray();
            Random r = new Random(W * 31 + H * 17 + key.Length + index * 7919);
            double areaK = Math.Sqrt((double)W * H / (1920.0 * 1080.0));
            double am = it.Amount / 100.0;
            int n = Math.Max(1, Math.Min(800, (int)Math.Round(d.Count * am * (d.Motion == "twinkle" ? 1 : areaK))));
            Particle[] parts = new Particle[n];
            for (int i = 0; i < n; i++)
            {
                Particle p = new Particle();
                p.Variant = r.Next(sets.Count);
                p.X0 = (float)(r.NextDouble() * W);
                p.Y0 = (float)(r.NextDouble() * (H + 80 * s));
                p.Phase = (float)(r.NextDouble() * Math.PI * 2);
                p.Freq = (float)(0.1 + r.NextDouble() * 0.3);
                p.Speed = (float)(d.Speed * s * (0.6 + r.NextDouble() * 0.8));
                p.Drift = (float)(d.Wind * s * (0.5 + r.NextDouble()));
                p.Amp = (float)(d.Sway * s * (0.5 + r.NextDouble()));
                p.Spin = (float)(d.Spin * (0.5 + r.NextDouble()) * (r.Next(2) == 0 ? -1 : 1));
                p.Rot0 = (float)(r.NextDouble() * 360);
                p.Amp2 = (float)((30 + r.NextDouble() * 60) * s);
                p.Freq2 = (float)(0.04 + r.NextDouble() * 0.09);
                p.Phase2 = (float)(r.NextDouble() * Math.PI * 2);
                p.Period = (float)(1.6 + r.NextDouble() * 2.6);
                p.Offset = (float)(r.NextDouble() * 10);
                parts[i] = p;
            }
            L.Parts = parts;
            return true;
        }

        void DrawPackParticles(DecoLayer L, IntPtr dst, int stride, double t, List<Rectangle> touched, ref byte[] tmp)
        {
            OverlayPacks.ParticleDef d = L.Pack;
            Particle[] parts = L.Parts;
            Sprite[][] pSprites = L.Sprites;
            float s = (float)scale;
            float m2 = Math.Max(80 * s, L.Tall + 2), span = H + m2;   // 6.9.7: 그림이 크면 그만큼 더 나갔다가 넘어감 (끝에서 뚝 나타나거나 사라지지 않게)
            for (int i = 0; i < parts.Length; i++)
            {
                Particle p = parts[i];
                Sprite[] set = pSprites[p.Variant];
                Sprite sp = set.Length > 1 ? set[RotIndex(p.Rot0 + p.Spin * t)] : set[0];
                int alpha = 255;
                if (d.Glow) { double pulse = 0.5 + 0.5 * Math.Sin(2 * Math.PI * t / p.Period + p.Phase); alpha = (int)(255 * (0.25 + 0.75 * pulse)); }
                double x, y;
                switch (d.Motion)
                {
                    case "rise":
                        y = H + m2 * 0.5 - (p.Y0 + p.Speed * t) % span;
                        x = p.X0 + p.Drift * t + p.Amp * Math.Sin(2 * Math.PI * p.Freq * t + p.Phase);
                        break;
                    case "float":
                        x = p.X0 + p.Amp2 * Math.Sin(2 * Math.PI * p.Freq2 * t + p.Phase) + p.Drift * t;
                        y = p.Y0 + p.Amp2 * 0.6 * Math.Sin(2 * Math.PI * p.Freq2 * 1.3 * t + p.Phase2) - p.Speed * 0.15 * t;
                        y = WrapY(y, L.Tall);
                        break;
                    case "twinkle":
                        {
                            double c = (t + p.Offset) / p.Period;
                            long cycle = (long)Math.Floor(c);
                            double q = c - cycle;
                            if (q > 0.6) continue;
                            uint h = Hash((uint)i * 7919u + (uint)cycle * 104729u);
                            x = h % (uint)W; y = (h / (uint)W) % (uint)H;
                            alpha = (int)(alpha * Math.Sin(Math.PI * q / 0.6));
                            break;
                        }
                    default:   // fall
                        y = (p.Y0 + p.Speed * t) % span - m2 * 0.5;
                        x = p.X0 + p.Drift * t + p.Amp * Math.Sin(2 * Math.PI * p.Freq * t + p.Phase);
                        break;
                }
                Put(dst, stride, sp, x, y, alpha, touched, ref tmp);
            }
        }

        void DrawParticles(IntPtr dst, int stride, double tMs, List<Rectangle> touched, ref byte[] tmp)
        {
            List<DecoLayer> list = decos;
            foreach (DecoLayer L in list)
            {
                double tr = tMs / 1000.0;
                windNow = L.WBase + L.WindPx * (tr - L.T0);   // 바람은 실제 시간대로 밀림
                DrawLayer(L, dst, stride, L.TBase + (tr - L.T0) * L.SpeedK, touched, ref tmp);
            }
            windNow = 0;
        }

        // 장식만 바꿈 (설정 창 미리보기): 글귀·시계 그림은 그대로, 같은 종류 장식은 지금 자리에서 이어서 움직임
        public void UpdateDecos(List<DecoItem> items, double nowMs)
        {
            double tr = nowMs / 1000.0;
            List<DecoLayer> old = decos, made = new List<DecoLayer>();
            Spec.Decos = new List<DecoItem>();
            if (items != null) foreach (DecoItem d in items) { DecoItem c = d.Clone(); c.Normalize(); Spec.Decos.Add(c); }
            for (int i = 0; i < Spec.Decos.Count; i++)
            {
                try
                {
                    DecoLayer L = BuildLayer(Spec.Decos[i], i);
                    if (L == null || L.Parts.Length == 0) continue;
                    L.Key = i + ":" + OverlaySpec.SeasonKind(Spec.Decos[i].Kind, DateTime.Now);
                    DecoLayer was = null;
                    foreach (DecoLayer o in old) if (o.Key == L.Key) { was = o; break; }
                    if (was != null)
                    {
                        L.T0 = tr;
                        L.TBase = was.TBase + (tr - was.T0) * was.SpeedK;
                        L.WBase = was.WBase + (tr - was.T0) * was.WindPx;
                    }
                    made.Add(L);
                }
                catch (Exception ex) { Log.Write("장식 " + (i + 1) + "을(를) 만들지 못했어요 - " + ex.Message); }
            }
            decos.Clear();
            decos.AddRange(made);
        }

        void DrawLayer(DecoLayer L, IntPtr dst, int stride, double t, List<Rectangle> touched, ref byte[] tmp)
        {
            Particle[] parts = L.Parts;
            Sprite[][] pSprites = L.Sprites;
            string kind = L.Kind;
            if (parts.Length == 0) return;
            if (kind == "Pack") { DrawPackParticles(L, dst, stride, t, touched, ref tmp); return; }
            float s = (float)scale;
            switch (kind)
            {
                case "Snow":
                case "Petals":
                case "Hearts":
                case "Leaves":
                case "Confetti":
                case "Rain":
                    {
                        float m2 = Math.Max((kind == "Snow" ? 40 : 60) * s, L.Tall + 2);
                        float span = H + m2;
                        bool turn = kind == "Petals" || kind == "Hearts" || kind == "Leaves" || kind == "Confetti";
                        for (int i = 0; i < parts.Length; i++)
                        {
                            Particle p = parts[i];
                            double y = (p.Y0 + p.Speed * t) % span - m2 * 0.5;
                            double x = p.X0 + p.Drift * t + (kind == "Rain" ? 0 : p.Amp * Math.Sin(2 * Math.PI * p.Freq * t + p.Phase));
                            Sprite sp = turn ? pSprites[p.Variant][RotIndex(p.Rot0 + p.Spin * t)] : pSprites[p.Variant][0];
                            Put(dst, stride, sp, x, y, 255, touched, ref tmp);
                        }
                        break;
                    }
                case "Bubbles":
                    {
                        float m2 = Math.Max(90 * s, L.Tall + 2), span = H + m2;
                        for (int i = 0; i < parts.Length; i++)
                        {
                            Particle p = parts[i];
                            double y = H + m2 * 0.5 - (p.Y0 + p.Speed * t) % span;
                            double x = p.X0 + p.Amp * Math.Sin(2 * Math.PI * p.Freq * t + p.Phase);
                            Put(dst, stride, pSprites[p.Variant][0], x, y, 255, touched, ref tmp);
                        }
                        break;
                    }
                case "Fireflies":
                    {
                        for (int i = 0; i < parts.Length; i++)
                        {
                            Particle p = parts[i];
                            double x = p.X0 + p.Amp * Math.Sin(2 * Math.PI * p.Freq * t + p.Phase) + p.Amp2 * 0.4 * Math.Sin(2 * Math.PI * p.Freq2 * 2.3 * t + p.Phase2);
                            double y = p.Y0 - p.Speed * t + p.Amp2 * Math.Sin(2 * Math.PI * p.Freq2 * t + p.Phase2);
                            y = WrapY(y, L.Tall);
                            double pulse = 0.5 + 0.5 * Math.Sin(2 * Math.PI * t / p.Period + p.Phase);
                            int a = (int)(255 * (0.15 + 0.85 * pulse * pulse));
                            Put(dst, stride, pSprites[p.Variant][0], x, y, a, touched, ref tmp);
                        }
                        break;
                    }
                case "Meteors":
                    {
                        double ux = -Math.Cos(MeteorAngle), uy = Math.Sin(MeteorAngle);
                        for (int i = 0; i < parts.Length; i++)
                        {
                            Particle p = parts[i];
                            double c = (t + p.Offset) / p.Period;
                            long cycle = (long)Math.Floor(c);
                            double local = (c - cycle) * p.Period;   // 초
                            const double dur = 0.9;
                            if (local > dur) continue;
                            double q = local / dur;
                            uint h = Hash((uint)i * 7919u + (uint)cycle * 104729u);
                            double sx = W * (0.3 + 0.7 * ((h & 0xffff) / 65535.0)), sy = H * 0.55 * (((h >> 16) & 0xffff) / 65535.0);
                            double travel = W * 0.35;
                            double hx = sx + ux * travel * q, hy = sy + uy * travel * q;
                            int a = (int)(255 * Math.Min(1, Math.Min(q / 0.15, (1 - q) / 0.35)));
                            Sprite sp = pSprites[p.Variant][0];
                            // 그림의 오른쪽 위 끝이 꼬리, 왼쪽 아래 끝이 머리 → 머리를 지금 자리에
                            Blend(dst, stride, sp, (int)Math.Round(hx) - (int)(sp.H * 0.15), (int)Math.Round(hy) - sp.H + (int)(sp.H * 0.15), a, -1, touched, ref tmp, null);
                        }
                        break;
                    }
                default:   // Sparkle
                    {
                        Sprite[] st = pSprites[0];
                        for (int i = 0; i < parts.Length; i++)
                        {
                            Particle p = parts[i];
                            double c = (t + p.Offset) / p.Period;
                            long cycle = (long)Math.Floor(c);
                            double q = c - cycle;
                            if (q > 0.6) continue;                    // 꺼져 있는 동안
                            double bright = Math.Sin(Math.PI * q / 0.6);
                            // 자리는 순번과 몇 번째 깜빡임으로 정해짐 (어디서 그려도 같은 자리)
                            uint h = Hash((uint)i * 7919u + (uint)cycle * 104729u);
                            int x = (int)(h % (uint)W), y = (int)((h / (uint)W) % (uint)H);
                            int level = Math.Min(st.Length - 1, (int)(bright * st.Length));
                            Sprite sp = st[level];
                            Blend(dst, stride, sp, x - sp.W / 2, y - sp.H / 2, (int)(255 * Math.Min(1, bright * 1.3)), -1, touched, ref tmp, null);
                        }
                        break;
                    }
            }
        }

        // 떠다니는 것: 위(아래)로 다 나간 뒤에 반대쪽에서 들어옴 (6.9.7. 예전엔 반쯤 걸친 채 뚝 사라졌음)
        double WrapY(double y, int tall)
        {
            double m = tall / 2.0 + 1, span = H + 2 * m;
            y = (y + m) % span;
            return (y < 0 ? y + span : y) - m;
        }

        // 가운데 자리에 그림 (양옆 끝에 걸치면 반대쪽에도: 옆으로 흘러가는 입자가 끊기지 않게)
        void Put(IntPtr dst, int stride, Sprite sp, double x, double y, int alpha, List<Rectangle> touched, ref byte[] tmp)
        {
            x += windNow;
            x %= W; if (x < 0) x += W;
            int px = (int)Math.Round(x) - sp.W / 2, py = (int)Math.Round(y) - sp.H / 2;
            Blend(dst, stride, sp, px, py, alpha, -1, touched, ref tmp, null);
            if (px + sp.W > W) Blend(dst, stride, sp, px - W, py, alpha, -1, touched, ref tmp, null);
            else if (px < 0) Blend(dst, stride, sp, px + W, py, alpha, -1, touched, ref tmp, null);   // 6.9.7: 예전엔 왼쪽 끝으로 넘어가는 순간 오른쪽 끝의 반쪽이 사라졌음
        }

        static int RotIndex(double ang)
        {
            int ri = (int)Math.Floor(ang / (360.0 / Rotations)) % Rotations;
            return ri < 0 ? ri + Rotations : ri;
        }

        static uint Hash(uint x)
        {
            x ^= x >> 16; x *= 0x7feb352d; x ^= x >> 15; x *= 0x846ca68b; x ^= x >> 16;
            return x;
        }

        // 부드러운 점 (눈송이)
        static Sprite Dot(double radius, double alpha, Color c)
        {
            int r = (int)Math.Ceiling(radius) + 1, d = r * 2 + 1;
            Sprite s = new Sprite(); s.W = d; s.H = d; s.Px = new byte[d * d * 4];
            for (int y = 0; y < d; y++)
                for (int x = 0; x < d; x++)
                {
                    double dx = x - r, dy = y - r, k = 1 - (dx * dx + dy * dy) / (radius * radius);
                    if (k <= 0) continue;
                    int a = (int)(255 * alpha * Math.Pow(k, 1.3));
                    int o = (y * d + x) * 4;
                    s.Px[o] = (byte)(a * c.B / 255); s.Px[o + 1] = (byte)(a * c.G / 255); s.Px[o + 2] = (byte)(a * c.R / 255); s.Px[o + 3] = (byte)a;
                }
            return s;
        }

        // 반딧불: 밝은 속 + 넓게 번지는 빛
        static Sprite Glow(double radius, Color c)
        {
            int r = (int)Math.Ceiling(radius * 2.2) + 1, d = r * 2 + 1;
            Sprite s = new Sprite(); s.W = d; s.H = d; s.Px = new byte[d * d * 4];
            for (int y = 0; y < d; y++)
                for (int x = 0; x < d; x++)
                {
                    double q = Math.Sqrt((x - r) * (x - r) + (y - r) * (y - r)) / radius;
                    double a = Math.Exp(-q * q * 1.6) * 0.75 + (q < 0.28 ? 0.25 * (1 - q / 0.28) : 0);
                    if (a < 0.01) continue;
                    double core = Math.Max(0, 1 - q / 0.35);                    // 속은 거의 흰빛
                    int A = (int)(255 * Math.Min(1, a));
                    int o = (y * d + x) * 4;
                    double cb = c.B + (255 - c.B) * core, cg = c.G + (255 - c.G) * core, cr = c.R + (255 - c.R) * core;
                    s.Px[o] = (byte)(A * cb / 255); s.Px[o + 1] = (byte)(A * cg / 255); s.Px[o + 2] = (byte)(A * cr / 255); s.Px[o + 3] = (byte)A;
                }
            return s;
        }

        // 비눗방울: 투명한 속 + 가장자리 무지갯빛 + 반짝 점
        static Sprite Bubble(double radius)
        {
            int r = (int)Math.Ceiling(radius) + 2, d = r * 2 + 1;
            Sprite s = new Sprite(); s.W = d; s.H = d; s.Px = new byte[d * d * 4];
            for (int y = 0; y < d; y++)
                for (int x = 0; x < d; x++)
                {
                    double dx = (x - r) / radius, dy = (y - r) / radius, q = Math.Sqrt(dx * dx + dy * dy);
                    if (q > 1.06) continue;
                    double rim = q < 0.72 ? 0.07 : Math.Pow(Math.Min(1, (q - 0.72) / 0.28), 1.6) * 0.6;
                    if (q > 1) rim *= Math.Max(0, 1 - (q - 1) / 0.06);
                    double ang = Math.Atan2(dy, dx);
                    double cr = 200 + 55 * Math.Sin(ang * 2), cg = 210 + 45 * Math.Sin(ang * 2 + 2.1), cb = 230 + 25 * Math.Sin(ang * 2 + 4.2);
                    double hx = dx + 0.38, hy = dy + 0.38, hl = Math.Exp(-(hx * hx + hy * hy) / 0.012) * 0.9;   // 왼쪽 위 반짝 점
                    double a = Math.Min(1, rim + hl);
                    if (a < 0.01) continue;
                    double mixW = hl / Math.Max(0.001, a);
                    int A = (int)(255 * a);
                    int o = (y * d + x) * 4;
                    s.Px[o] = (byte)(A * (cb + (255 - cb) * mixW) / 255); s.Px[o + 1] = (byte)(A * (cg + (255 - cg) * mixW) / 255);
                    s.Px[o + 2] = (byte)(A * (cr + (255 - cr) * mixW) / 255); s.Px[o + 3] = (byte)A;
                }
            return s;
        }

        // 빗줄기: 아래로 갈수록 진한 가는 선 (오른쪽으로 살짝 기움)
        static Sprite Streak(double length, double width, double alpha, double slant)
        {
            int w = (int)Math.Ceiling(length * slant + width * 2) + 2, h = (int)Math.Ceiling(length) + 2;
            Sprite s = new Sprite(); s.W = w; s.H = h; s.Px = new byte[w * h * 4];
            for (int y = 0; y < h; y++)
            {
                double k = (double)y / h;                   // 0(꼬리) ~ 1(머리)
                double cx = 1 + width + y * slant;
                for (int x = 0; x < w; x++)
                {
                    double dist = Math.Abs(x - cx);
                    if (dist > width + 1) continue;
                    double a = alpha * (0.25 + 0.75 * k) * Math.Max(0, 1 - Math.Max(0, dist - width * 0.5) / (width * 0.5 + 1));
                    int A = (int)(255 * a);
                    int o = (y * w + x) * 4;
                    s.Px[o] = (byte)(A * 245 / 255); s.Px[o + 1] = (byte)(A * 230 / 255); s.Px[o + 2] = (byte)(A * 215 / 255); s.Px[o + 3] = (byte)A;
                }
            }
            return s;
        }

        // 별똥별: 왼쪽 아래 끝이 밝은 머리, 오른쪽 위로 갈수록 옅어지는 꼬리
        static Sprite Meteor(double length, double width)
        {
            double ux = -Math.Cos(MeteorAngle), uy = Math.Sin(MeteorAngle);
            int w = (int)Math.Ceiling(length * Math.Cos(MeteorAngle) + width * 6) + 2, h = (int)Math.Ceiling(length * Math.Sin(MeteorAngle) + width * 6) + 2;
            Sprite s = new Sprite(); s.W = w; s.H = h; s.Px = new byte[w * h * 4];
            double headX = width * 3, headY = h - width * 3;     // 머리 자리
            for (int y = 0; y < h; y++)
                for (int x = 0; x < w; x++)
                {
                    double rx = x - headX, ry = y - headY;
                    double along = -(rx * ux + ry * uy);             // 머리에서 꼬리 쪽으로 거리
                    double across = Math.Abs(rx * -uy + ry * ux);
                    double a;
                    if (along < 0) a = Math.Exp(-(rx * rx + ry * ry) / (width * width * 2.2));
                    else
                    {
                        double k = along / length;
                        if (k > 1) continue;
                        double wid = width * (1 - k * 0.8);
                        a = Math.Pow(1 - k, 1.8) * Math.Exp(-(across * across) / (wid * wid * 1.2));
                        a = Math.Max(a, Math.Exp(-(rx * rx + ry * ry) / (width * width * 2.2)));
                    }
                    if (a < 0.01) continue;
                    int A = (int)(255 * Math.Min(1, a));
                    int o = (y * w + x) * 4;
                    s.Px[o] = (byte)(A * 230 / 255); s.Px[o + 1] = (byte)(A * 245 / 255); s.Px[o + 2] = (byte)A; s.Px[o + 3] = (byte)A;
                }
            return s;
        }

        // 반짝이: 십자 빛줄기 + 둥근 빛
        static Sprite Star(double radius)
        {
            int r = (int)Math.Ceiling(radius) + 1, d = r * 2 + 1;
            Sprite s = new Sprite(); s.W = d; s.H = d; s.Px = new byte[d * d * 4];
            for (int y = 0; y < d; y++)
                for (int x = 0; x < d; x++)
                {
                    double dx = Math.Abs(x - r) / radius, dy = Math.Abs(y - r) / radius;
                    double ray = Math.Max(Math.Max(0, 1 - dx) * Math.Exp(-dy * dy * 160), Math.Max(0, 1 - dy) * Math.Exp(-dx * dx * 160));
                    double glow = Math.Exp(-(dx * dx + dy * dy) * 9) * 0.8;
                    double a = Math.Min(1, ray + glow);
                    if (a < 0.01) continue;
                    int A = (int)(255 * a);
                    int o = (y * d + x) * 4;
                    // 살짝 노란 흰빛 (B,G,R 미리 곱함)
                    s.Px[o] = (byte)(A * 215 / 255); s.Px[o + 1] = (byte)(A * 245 / 255); s.Px[o + 2] = (byte)A; s.Px[o + 3] = (byte)A;
                }
            return s;
        }

        static GraphicsPath PetalPath(float size)
        {
            GraphicsPath p = new GraphicsPath();
            // 끝이 살짝 파인 벚꽃잎
            p.AddBezier(0, size, -size * 0.9f, size * 0.2f, -size * 0.55f, -size * 0.95f, -size * 0.12f, -size);
            p.AddLine(-size * 0.12f, -size, 0, -size * 0.78f);
            p.AddLine(0, -size * 0.78f, size * 0.12f, -size);
            p.AddBezier(size * 0.12f, -size, size * 0.55f, -size * 0.95f, size * 0.9f, size * 0.2f, 0, size);
            p.CloseFigure();
            return p;
        }

        static GraphicsPath HeartPath(float size)
        {
            GraphicsPath p = new GraphicsPath();
            p.AddBezier(0, size * 0.9f, -size * 1.2f, 0, -size * 0.8f, -size * 1.0f, 0, -size * 0.35f);
            p.AddBezier(0, -size * 0.35f, size * 0.8f, -size * 1.0f, size * 1.2f, 0, 0, size * 0.9f);
            p.CloseFigure();
            return p;
        }

        // 단풍잎: 뾰족한 잎 다섯 갈래(아래 둘은 작게) + 가장자리 톱니 + 짧은 꼭지
        static GraphicsPath MaplePath(float size)
        {
            GraphicsPath p = new GraphicsPath();
            double[] amps = { 1.0, 0.9, 0.6, 0.6, 0.9 };
            const int N = 160;
            PointF[] pts = new PointF[N];
            for (int i = 0; i < N; i++)
            {
                double rel = i * 2 * Math.PI / N;                 // 위쪽이 0
                double ph = rel / (2 * Math.PI) * 5;
                double f = ph - Math.Round(ph);
                int idx = ((int)Math.Round(ph)) % 5;
                double tri = 1 - 2 * Math.Abs(f);                  // 갈래 끝 1, 갈래 사이 0
                double ph3 = ph * 3, f3 = ph3 - Math.Round(ph3), tri3 = 1 - 2 * Math.Abs(f3);
                double a = amps[idx];
                double r = size * (0.32 + 0.68 * a * Math.Pow(tri, 1.25)) + size * 0.07 * a * tri3 * tri3 * (1 - tri);
                double th = rel - Math.PI / 2;
                pts[i] = new PointF((float)(Math.Cos(th) * r), (float)(Math.Sin(th) * r));
            }
            p.FillMode = FillMode.Winding;   // 꼭지와 잎이 겹친 곳이 비지 않게
            p.AddPolygon(pts);
            p.AddRectangle(new RectangleF(-size * 0.045f, size * 0.2f, size * 0.09f, size * 0.55f));
            return p;
        }

        static GraphicsPath RectPath(float size)
        {
            GraphicsPath p = new GraphicsPath();
            p.AddRectangle(new RectangleF(-size, -size * 0.5f, size * 2, size));
            return p;
        }

        // 모양 하나를 여러 각도로 돌려 그림 (안쪽 밝게 → 가장자리 짙게)
        static Sprite[] Turned(Func<float, GraphicsPath> shape, double size, Color inner, Color outer)
        {
            Sprite[] r = new Sprite[Rotations];
            int d = (int)Math.Ceiling(size * 2.6) + 2;
            for (int k = 0; k < Rotations; k++)
            {
                using (Bitmap b = new Bitmap(d, d, PixelFormat.Format32bppPArgb))
                {
                    using (Graphics g = Graphics.FromImage(b))
                    using (GraphicsPath path = shape((float)size))
                    using (Matrix m = new Matrix())
                    {
                        g.SmoothingMode = SmoothingMode.AntiAlias;
                        g.Clear(Color.Transparent);
                        m.Translate(d / 2f, d / 2f);
                        m.Rotate(k * 360f / Rotations);
                        // 납작하게 돌아가는 느낌: 회전에 따라 가로 폭을 줄임
                        m.Scale((float)(0.55 + 0.45 * Math.Abs(Math.Cos(k * Math.PI * 2 / Rotations))), 1);
                        path.Transform(m);
                        using (PathGradientBrush br = new PathGradientBrush(path))
                        {
                            br.CenterColor = Color.FromArgb(235, inner);
                            br.SurroundColors = new Color[] { Color.FromArgb(235, outer) };
                            g.FillPath(br, path);
                        }
                    }
                    r[k] = FromBitmap(b);
                }
            }
            return r;
        }
    }
}
