using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;

namespace WallpaperChanger
{

    // ------------------------------------------------------------------
    // 꾸미기 창: 스타일·색·외곽선·빛·강조·투명도 칸 묶음 (시계·글귀가 같이 씀)
    // ------------------------------------------------------------------
    public partial class OverlayForm
    {
        // 스타일 고르기 한 묶음 (스타일 · 글자 색 2개 · 테두리 색 · 빛 번짐·빛 색 · 강조 효과 · 투명도)
        //  정해진 스타일(네온 핑크 등)을 골라도 색 버튼에 그 스타일 색이 보이고, 색을 바꾸면 그 색 그대로 '직접 고른 색'이 됨
        class LookUi
        {
            readonly OverlayForm f;
            public readonly ComboBox Style = new ComboBox(), Effect = new ComboBox();
            public readonly Button Color1 = new Button(), Color2 = new Button(), Edge = new Button(), GlowColor = new Button();
            public readonly CheckBox Glow = new CheckBox();
            public readonly NumericUpDown Clear = new NumericUpDown();   // 투명도 % (0 = 그대로)
            readonly Label colorLabel, title, styleLabel, effectLabel, clearLabel, clearHint;
            readonly Button plus, effectPlus;
            string[] values = new string[0];
            string[] effectValues = (string[])OverlaySpec.EffectValues.Clone();
            public string Override;   // 강조 만들기 창이 열려 있는 동안 미리보기에 쓰는 강조 (Fx:...)
            bool quiet;   // 코드로 바꾸는 중 (바꿈 알림을 안 보냄)

            public LookUi(OverlayForm form, Control parent, int y, string name)
            {
                f = form;
                title = f.Lbl(name, 12, y, 400);
                title.Font = new Font(f.Font, FontStyle.Bold);
                y += 26;
                styleLabel = f.Lbl("스타일", 12, y + 3, 44);
                f.MakeEntry(Style, "+ 새 스타일 만들기...", delegate { f.OpenStyleMaker(this); });
                Style.SelectedIndexChanged += delegate { if (!f.loading && !quiet) ShowStyleColors(); };
                f.Combo(Style, new string[0], 56, y, 318);
                Style.DropDownWidth = 360;
                RefillStyles();
                plus = f.Plus(380, y, delegate { return f.StyleAddMenu(this); }, "스타일 만들기");
                y += 32;
                colorLabel = f.Lbl("색", 12, y + 4, 40);
                ColorBtn(Color1, "글자 색", 56, y);
                ColorBtn(Color2, "아래쪽 색", 150, y);
                ColorBtn(Edge, "테두리 색", 244, y);
                y += 32;
                Glow.CheckedChanged += delegate { if (!f.loading && !quiet) ToCustom(); UpdateButtons(); };
                f.Check(Glow, "빛 번짐 (테두리 대신)", 56, y, 180);
                ColorBtn(GlowColor, "빛 색", 244, y);
                y += 32;
                effectLabel = f.Lbl("강조", 12, y + 3, 40);
                f.MakeEntry(Effect, "+ 새 강조 만들기...", delegate { f.OpenEffectMaker(this); });
                f.Combo(Effect, new string[0], 56, y, 318);
                Effect.DropDownWidth = 360;
                RefillEffects();
                effectPlus = f.Plus(380, y, delegate { return f.EffectAddMenu(this); }, "강조 만들기");
                y += 32;
                clearLabel = f.Lbl("투명도", 12, y + 3, 44);
                Clear.Minimum = 0; Clear.Maximum = 90; Clear.Increment = 5;
                Clear.Location = new Point(56, y); Clear.Size = new Size(62, 23);
                Clear.ValueChanged += f.OnAnyChanged;
                f.Host.Controls.Add(Clear);
                clearHint = f.Lbl("%  (0 = 그대로, 클수록 비쳐 보임)", 122, y + 3, 290);
                clearHint.ForeColor = Color.FromArgb(110, 110, 110);
            }

            void ColorBtn(Button b, string text, int x, int y)
            {
                b.Text = text; b.Location = new Point(x, y); b.Size = new Size(90, 27);
                b.FlatStyle = FlatStyle.Flat;
                b.Tag = Color.White;
                b.Click += delegate
                {
                    using (ColorDialog d = new ColorDialog())
                    {
                        d.FullOpen = true;
                        d.Color = (Color)b.Tag;
                        if (d.ShowDialog(f) != DialogResult.OK) return;
                        ToCustom();
                        SetColor(b, d.Color);
                        f.Changed();
                    }
                };
                f.Host.Controls.Add(b);
            }

            static void SetColor(Button b, Color c)
            {
                b.Tag = c;
                b.BackColor = c;
                b.ForeColor = c.GetBrightness() > 0.55f ? Color.Black : Color.White;
            }

            // 정해진 스타일이면 '직접 고른 색'으로 바꿈 (지금 보이는 색 그대로)
            void ToCustom()
            {
                if (StyleValue == "Custom") return;
                int i = Array.IndexOf(values, "Custom");
                if (i < 0) return;
                quiet = true;
                try { Style.SelectedIndex = i; }
                finally { quiet = false; }
            }

            // 정해진 스타일의 색을 색 버튼에 보여 줌
            void ShowStyleColors()
            {
                string st = StyleValue;
                if (st == "Custom") return;
                string[] c = OverlayLayer.StyleColors(st);
                quiet = true;
                try
                {
                    SetColor(Color1, OverlaySpec.ParseColor(c[0], Color.White));
                    SetColor(Color2, OverlaySpec.ParseColor(c[1], Color.White));
                    SetColor(Edge, OverlaySpec.ParseColor(c[2], Color.Black));
                    Glow.Checked = c[3].Length > 0;
                    SetColor(GlowColor, OverlaySpec.ParseColor(c[3].Length > 0 ? c[3] : c[2], Color.White));
                }
                finally { quiet = false; }
                UpdateButtons();
            }

            public void RefillStyles()
            {
                List<string> v = new List<string>(OverlaySpec.StyleValues), l = new List<string>(OverlaySpec.StyleLabels);
                foreach (KeyValuePair<string, string> kv in OverlayPacks.StyleChoices()) { v.Add(kv.Key); l.Add("팩: " + kv.Value); }
                string keep = values.Length > 0 && Style.SelectedIndex >= 0 ? StyleValue : null;
                values = v.ToArray();
                quiet = true;
                try
                {
                    Style.Items.Clear();
                    Style.Items.AddRange(l.ToArray());
                    f.AppendMakeEntry(Style);
                    if (keep != null) Style.SelectedIndex = Math.Max(0, Array.IndexOf(values, keep));
                    Style.Tag = Style.SelectedIndex;
                }
                finally { quiet = false; }
            }

            public void RefillEffects()
            {
                List<string> v = new List<string>(OverlaySpec.EffectValues), l = new List<string>(OverlaySpec.EffectLabels);
                foreach (KeyValuePair<string, string> kv in OverlayPacks.EffectChoices()) { v.Add(kv.Key); l.Add("팩: " + kv.Value); }
                string keep = Effect.SelectedIndex >= 0 && Effect.SelectedIndex < effectValues.Length ? effectValues[Effect.SelectedIndex] : null;
                effectValues = v.ToArray();
                quiet = true;
                bool was = f.loading;
                f.loading = true;   // 목록을 다시 채우는 것은 바뀜이 아님
                try
                {
                    Effect.Items.Clear();
                    Effect.Items.AddRange(l.ToArray());
                    f.AppendMakeEntry(Effect);
                    Effect.SelectedIndex = keep != null ? Math.Max(0, Array.IndexOf(effectValues, keep)) : 0;
                    Effect.Tag = Effect.SelectedIndex;
                }
                finally { quiet = false; f.loading = was; }
            }

            // 고른 강조 (없는 팩 강조면 목록 끝에 '없음' 표시로 넣어 둠)
            void SetEffect(string effect)
            {
                int i = Array.IndexOf(effectValues, effect);
                if (i < 0 && effect != null && effect.StartsWith("Pack:"))
                {
                    Effect.Items.Insert(effectValues.Length, "팩 (없음): " + OverlaySpec.EffectName(effect));
                    List<string> v = new List<string>(effectValues); v.Add(effect); effectValues = v.ToArray();
                    i = effectValues.Length - 1;
                }
                Effect.SelectedIndex = Math.Max(0, i);
                Effect.Tag = Effect.SelectedIndex;
            }

            // 새로 만든 강조를 고름
            public void SelectEffect(string effect)
            {
                RefillEffects();
                int i = Array.IndexOf(effectValues, effect);
                if (i >= 0) Effect.SelectedIndex = i;   // 바뀜 알림 → 미리보기
            }

            // 지금 고른 강조의 내용 (만들기 창 시작 값)
            public OverlayPacks.EffectDef CurrentEffectDef()
            {
                string v = EffectValue;
                OverlayPacks.EffectDef d = null;
                if (v.StartsWith("Pack:")) { OverlayPacks.EffectDef p = OverlayPacks.Effect(v.Substring(5)); if (p != null) d = OverlayPacks.EffectDef.FromInline(p.Inline()); }
                if (d == null) { d = new OverlayPacks.EffectDef(); d.Base = v == "None" || v.StartsWith("Pack:") ? "Wave" : v; }
                return d;
            }

            // 새로 만든 스타일을 고름
            public void Select(string style)
            {
                RefillStyles();
                int i = Array.IndexOf(values, style);
                if (i < 0) return;
                Style.SelectedIndex = i;   // 바뀜 알림 → 색 버튼·미리보기
            }

            public void Load(string style, string c1, string c2, string edge, bool glow, string glowColor, string effect, int opacity)
            {
                quiet = true;
                try
                {
                    int i = Array.IndexOf(values, style);
                    if (i < 0 && style.StartsWith("Pack:")) { Style.Items.Insert(values.Length, "팩 (없음): " + OverlaySpec.StyleName(style)); List<string> v = new List<string>(values); v.Add(style); values = v.ToArray(); i = values.Length - 1; }
                    Style.SelectedIndex = Math.Max(0, i);
                    Style.Tag = Style.SelectedIndex;
                    SetColor(Color1, OverlaySpec.ParseColor(c1, Color.White));
                    SetColor(Color2, OverlaySpec.ParseColor(c2, Color.White));
                    SetColor(Edge, OverlaySpec.ParseColor(edge, Color.Black));
                    Glow.Checked = glow;
                    SetColor(GlowColor, OverlaySpec.ParseColor(string.IsNullOrEmpty(glowColor) ? edge : glowColor, Color.White));
                    SetEffect(effect);
                    Clear.Value = Math.Max(0, Math.Min(90, 100 - opacity));
                }
                finally { quiet = false; }
                if (StyleValue != "Custom") ShowStyleColors();
                UpdateButtons();
            }

            public string StyleValue { get { return values.Length == 0 ? "Basic" : values[Math.Max(0, Math.Min(values.Length - 1, Style.SelectedIndex))]; } }   // 맨 아래 '+ 새 ...' 칸은 고른 채로 남지 않음
            public string C1 { get { return OverlaySpec.Hex((Color)Color1.Tag); } }
            public string C2 { get { return OverlaySpec.Hex((Color)Color2.Tag); } }
            public string EdgeHex { get { return OverlaySpec.Hex((Color)Edge.Tag); } }
            public string GlowHex { get { return OverlaySpec.Hex((Color)GlowColor.Tag); } }
            public Color Col1 { get { return (Color)Color1.Tag; } }
            public Color Col2 { get { return (Color)Color2.Tag; } }
            public Color EdgeCol { get { return (Color)Edge.Tag; } }
            public Color GlowCol { get { return (Color)GlowColor.Tag; } }
            public string EffectValue { get { return Override ?? (effectValues.Length == 0 ? "None" : effectValues[Math.Max(0, Math.Min(effectValues.Length - 1, Effect.SelectedIndex))]); } }
            public int OpacityValue { get { return 100 - (int)Clear.Value; } }

            bool lookOn = true;

            // on: 이 묶음 전체, lookOn: 스타일·색·강조 (투명도는 on 만 따름)
            public void SetEnabled(bool on, bool lookOn)
            {
                this.lookOn = lookOn;
                title.Enabled = on;
                styleLabel.Enabled = Style.Enabled = plus.Enabled = Effect.Enabled = effectPlus.Enabled = effectLabel.Enabled = colorLabel.Enabled = Color1.Enabled = Color2.Enabled = Glow.Enabled = lookOn;
                clearLabel.Enabled = Clear.Enabled = clearHint.Enabled = on;
                UpdateButtons();
            }

            void UpdateButtons()
            {
                Edge.Enabled = lookOn && !Glow.Checked;      // 빛을 켜면 테두리 대신 빛
                GlowColor.Enabled = lookOn && Glow.Checked;
            }
        }
    }
}
