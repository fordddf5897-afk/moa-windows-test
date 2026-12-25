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
    // 꾸미기 창: 장식 탭 (장식 여러 개, 색, 탭 안 작은 미리보기)
    // ------------------------------------------------------------------
    public partial class OverlayForm
    {
        // ---- 장식 탭 (움직이는 장식: 여러 개를 같이 쓸 수 있음. 아래 칸들은 고른 장식의 설정)
        void BuildDecoTab()
        {
            host = Page("장식");
            int y = 12;
            Lbl("장식", 12, y + 3, 40);
            decoSlot.DropDownStyle = ComboBoxStyle.DropDownList;
            decoSlot.Location = new Point(56, y); decoSlot.Size = new Size(130, 23);
            decoSlot.DropDownWidth = 220;
            decoSlot.SelectedIndexChanged += delegate { if (!loading) SwitchDeco(decoSlot.SelectedIndex); };
            host.Controls.Add(decoSlot);
            DeleteKey.Attach(decoSlot, delegate { return decoCur < 0 || decoCur >= decoItems.Count ? null : "'" + decoSlot.Text + "' 칸을 지울까요?"; }, RemoveDeco);   // 6.9.4
            addDecoBtn = Btn("+ 장식 추가", 192, y - 2, 112, delegate { AddDeco(); });
            delDecoBtn = Btn("이 장식 지우기", 308, y - 2, 104, delegate { RemoveDeco(); });
            y += 36;
            Lbl("종류", 12, y + 3, 40);
            MakeEntry(decoKind, "+ 그림으로 새 장식 만들기...", delegate { OpenDecoMaker(); });
            Combo(decoKind, new string[0], 56, y, 318);
            decoKind.DropDownWidth = 360;
            decoKind.MaxDropDownItems = 20;
            RefillDecoKinds();
            Plus(380, y, delegate { return ParticleAddMenu(); }, "장식 만들기");
            y += 34;
            Lbl("양", 12, y + 3, 40);
            DecoNum(decoAmount, 10, 800, 25, 56, y);
            Lbl("%", 122, y + 3, 16);
            Lbl("크기", 160, y + 3, 40);
            DecoNum(decoSize, 30, 500, 25, 204, y);
            Lbl("%", 270, y + 3, 16);
            y += 32;
            Lbl("속도", 12, y + 3, 44);
            DecoNum(decoSpeed, 10, 500, 25, 56, y);
            Lbl("%", 122, y + 3, 16);
            Lbl("바람", 160, y + 3, 40);
            DecoNum(decoWind, -100, 100, 10, 204, y);
            Label wd = Lbl("(-) 왼쪽 · (+) 오른쪽", 270, y + 3, 142);
            wd.ForeColor = Color.FromArgb(110, 110, 110);
            y += 32;
            Lbl("투명도", 12, y + 3, 44);
            DecoNum(decoClear, 0, 90, 5, 56, y);
            Label ch = Lbl("%  (0 = 그대로, 클수록 비쳐 보임)", 122, y + 3, 290);
            ch.ForeColor = Color.FromArgb(110, 110, 110);
            y += 32;
            Lbl("색", 12, y + 4, 40);
            decoColorBtn.Location = new Point(56, y); decoColorBtn.Size = new Size(100, 27);
            decoColorBtn.FlatStyle = FlatStyle.Flat;
            Theme.Swatch(decoColorBtn);
            EventHandler themeDeco = delegate { if (!decoColorBtn.IsDisposed) ShowDecoColor(); };
            Theme.Changed += themeDeco;
            FormClosed += delegate { Theme.Changed -= themeDeco; };
            decoColorBtn.Click += delegate
            {
                using (ColorDialog d = new ColorDialog())
                {
                    d.FullOpen = true;
                    if (decoColor.Length > 0) d.Color = OverlaySpec.ParseColor(decoColor, Color.White);
                    if (d.ShowDialog(this) != DialogResult.OK) return;
                    decoColor = OverlaySpec.Hex(d.Color);
                    ShowDecoColor();
                    Changed();
                }
            };
            host.Controls.Add(decoColorBtn);
            Btn("기본 색으로", 162, y, 100, delegate { decoColor = ""; ShowDecoColor(); Changed(); });
            y += 40;
            Label ph = Lbl("눈 + 벚꽃잎 + 하트처럼 '+ 장식 추가'로 여러 개를 겹쳐 쓸 수 있어요 (최대 " + OverlaySpec.MaxDecos + "개).\n" +
                           "종류 목록 맨 아래 '+ 그림으로 새 장식 만들기...'로 png 그림을 장식으로 만들 수 있어요.", 12, y, 400);
            ph.Size = new Size(400, 74);
            ph.ForeColor = Color.FromArgb(100, 100, 100);
            y += 80;
            Label pv = Lbl("미리보기 (장식만, 이 모니터 가운데를 작게)", 12, y, 400);
            pv.ForeColor = Color.FromArgb(90, 90, 90);
            y += 22;
            decoPage = (TabPage)host;
            decoPreview.Location = new Point(12, y); decoPreview.Size = new Size(400, 225);
            decoPreview.BackColor = Color.Black;
            typeof(Panel).GetProperty("DoubleBuffered", System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic).SetValue(decoPreview, true, null);
            decoPreview.Paint += delegate (object sender, PaintEventArgs e)
            {
                if (decoBmp == null) return;
                // 가로 모니터는 전체, 세로 모니터는 가운데 띠 (장식 크기는 실제와 같은 비율)
                Rectangle dst = decoPreview.ClientRectangle;
                float k = dst.Width / (float)decoW;
                float sh = Math.Min(decoH, dst.Height / k);
                RectangleF src = new RectangleF(0, (decoH - sh) / 2f, decoW, sh);
                e.Graphics.InterpolationMode = InterpolationMode.HighQualityBilinear;
                e.Graphics.DrawImage(decoBmp, new RectangleF(0, (dst.Height - sh * k) / 2f, dst.Width, sh * k), src, GraphicsUnit.Pixel);
            };
            host.Controls.Add(decoPreview);
            decoTimer.Interval = 50;
            decoTimer.Tick += delegate { if (!WindowDrag.Active && !PreviewRest.Now(this, false)) RenderDecoPreview(); };   // 6.8.3: 창을 끄는 동안 쉼, 6.10.1: 다른 프로그램이 앞에 있을 때도
        }

        // ---------------- 움직이는 장식 ----------------
        void DecoNum(NumericUpDown n, int min, int max, int step, int x, int y)
        {
            n.Minimum = min; n.Maximum = max; n.Increment = step;
            n.Location = new Point(x, y); n.Size = new Size(62, 23);
            n.ValueChanged += OnAnyChanged;
            Host.Controls.Add(n);
        }

        void RefillDecoKinds()
        {
            string keep = decoValues.Length > 0 && decoKind.SelectedIndex >= 0 && decoKind.SelectedIndex < decoValues.Length ? decoValues[decoKind.SelectedIndex] : null;
            List<string> v = new List<string>(OverlaySpec.DecoValues), l = new List<string>(OverlaySpec.DecoLabels);
            foreach (KeyValuePair<string, string> kv in OverlayPacks.ParticleChoices()) { v.Add(kv.Key); l.Add("팩: " + kv.Value); }
            decoValues = v.ToArray();
            bool was = loading;
            loading = true;
            try
            {
                decoKind.Items.Clear();
                decoKind.Items.AddRange(l.ToArray());
                AppendMakeEntry(decoKind);
                if (keep != null) SelectDecoKind(keep);
            }
            finally { loading = was; }
        }

        void SelectDecoKind(string kind)
        {
            int i = Array.IndexOf(decoValues, kind);
            if (i < 0 && kind != null && kind.StartsWith("Pack:"))
            {
                // 팩이 없어졌어도 설정은 그대로 보여 줌 ('+ 새 ...' 칸 앞에 넣음)
                int at = Math.Max(0, decoKind.Items.Count - (makeEntries.ContainsKey(decoKind) ? 1 : 0));
                decoKind.Items.Insert(at, "팩 (없음): " + OverlaySpec.StyleName(kind));
                List<string> v = new List<string>(decoValues); v.Add(kind); decoValues = v.ToArray();
                i = decoValues.Length - 1;
            }
            decoKind.SelectedIndex = Math.Max(0, i);
            decoKind.Tag = decoKind.SelectedIndex;
        }

        string DecoSlotName(int i)
        {
            return "장식 " + (i + 1) + ": " + OverlaySpec.DecoName(i == decoCur && decoValues.Length > 0 ? DecoKindValue() : decoItems[i].Kind);
        }

        string DecoKindValue()
        {
            if (decoValues.Length == 0) return "Snow";
            return decoValues[Math.Max(0, Math.Min(decoValues.Length - 1, decoKind.SelectedIndex))];
        }

        void FillDecoSlots()
        {
            bool was = loading;
            loading = true;
            try
            {
                decoSlot.Items.Clear();
                if (decoItems.Count == 0) { decoSlot.Items.Add("(없음)"); decoSlot.SelectedIndex = 0; }
                else
                {
                    for (int i = 0; i < decoItems.Count; i++) decoSlot.Items.Add(DecoSlotName(i));
                    decoSlot.SelectedIndex = Math.Max(0, Math.Min(decoItems.Count - 1, decoCur));
                }
                addDecoBtn.Enabled = decoItems.Count < OverlaySpec.MaxDecos;
                bool any = decoItems.Count > 0;
                delDecoBtn.Enabled = decoSlot.Enabled = decoKind.Enabled = decoAmount.Enabled = decoSize.Enabled = decoSpeed.Enabled = decoWind.Enabled = decoClear.Enabled = decoColorBtn.Enabled = any;
            }
            finally { loading = was; }
        }

        void StoreDeco()
        {
            if (decoCur < 0 || decoCur >= decoItems.Count) return;
            DecoItem d = decoItems[decoCur];
            d.Kind = DecoKindValue();
            d.Amount = (int)decoAmount.Value; d.Size = (int)decoSize.Value; d.Speed = (int)decoSpeed.Value;
            d.Wind = (int)decoWind.Value; d.Opacity = 100 - (int)decoClear.Value; d.Color = decoColor;
        }

        void LoadDeco()
        {
            bool was = loading;
            loading = true;
            try
            {
                DecoItem d = decoCur >= 0 && decoCur < decoItems.Count ? decoItems[decoCur] : new DecoItem();
                SelectDecoKind(d.Kind);
                decoAmount.Value = Math.Max(10, Math.Min(800, d.Amount));
                decoSize.Value = Math.Max(30, Math.Min(500, d.Size));
                decoSpeed.Value = Math.Max(10, Math.Min(500, d.Speed));
                decoWind.Value = Math.Max(-100, Math.Min(100, d.Wind));
                decoClear.Value = Math.Max(0, Math.Min(90, 100 - d.Opacity));
                decoColor = d.Color ?? "";
                ShowDecoColor();
            }
            finally { loading = was; }
        }

        void ShowDecoColor()
        {
            if (decoColor.Length == 0)
            {
                decoColorBtn.Text = "기본 색";
                decoColorBtn.BackColor = Theme.Btn;
                decoColorBtn.ForeColor = Theme.Text;
            }
            else
            {
                Color c = OverlaySpec.ParseColor(decoColor, Color.White);
                decoColorBtn.Text = "선택한 색";
                decoColorBtn.BackColor = c;
                decoColorBtn.ForeColor = c.GetBrightness() > 0.55f ? Color.Black : Color.White;
            }
        }

        void SwitchDeco(int i)
        {
            if (decoItems.Count == 0 || i < 0 || i >= decoItems.Count) return;
            if (i == decoCur) { FillDecoSlots(); return; }
            StoreDeco();
            decoCur = i;
            LoadDeco();
            FillDecoSlots();
        }

        // 새 장식: 다른 장식과 다른 종류로 (눈 → 벚꽃잎 → 하트 → 반짝이 ...)
        void AddDeco()
        {
            if (decoItems.Count >= OverlaySpec.MaxDecos) return;
            StoreDeco();
            HashSet<string> used = new HashSet<string>();
            foreach (DecoItem x in decoItems) used.Add(x.Kind);
            DecoItem n = new DecoItem();
            foreach (string k in new string[] { "Petals", "Hearts", "Snow", "Sparkle", "Bubbles", "Confetti", "Fireflies", "Leaves" })
                if (!used.Contains(k)) { n.Kind = k; break; }
            decoItems.Add(n);
            decoCur = decoItems.Count - 1;
            LoadDeco();
            FillDecoSlots();
            Rebuild(false);
        }

        void RemoveDeco()
        {
            if (decoCur < 0 || decoCur >= decoItems.Count) return;
            decoItems.RemoveAt(decoCur);
            decoCur = Math.Min(decoCur, decoItems.Count - 1);
            LoadDeco();
            FillDecoSlots();
            Rebuild(false);
        }

        // 장식 미리보기 한 장: 바탕(사진을 작게) 위에 장식만
        void RenderDecoPreview()
        {
            if (!Visible || decoPage == null || leftTabs.SelectedTab != decoPage) { decoTimer.Stop(); return; }
            try
            {
                if (decoW == 0)
                {
                    double k = 400.0 / Math.Max(1, Math.Min(vw, vh));
                    decoW = Math.Max(64, (int)(vw * k)); decoH = Math.Max(64, (int)(vh * k));
                }
                int DecoW = decoW, DecoH = decoH;
                if (decoStale || decoLayer == null)
                {
                    decoStale = false;
                    OverlaySpec o = Read().Clone();
                    if (decoLayer != null) decoLayer.UpdateDecos(o.Decos, OverlayLayer.Now);   // 이어서 움직임
                    else
                    {
                        o.Clock = false;
                        foreach (QuoteItem qi in o.Quotes) qi.On = false;
                        decoLayer = new OverlayLayer(DecoW, DecoH, o);
                    }
                }
                if (decoBmp == null) decoBmp = new Bitmap(DecoW, DecoH, PixelFormat.Format32bppPArgb);
                if (decoBack == null)
                {
                    using (Bitmap bg = new Bitmap(DecoW, DecoH, PixelFormat.Format32bppPArgb))
                    {
                        using (Graphics g = Graphics.FromImage(bg))
                        {
                            Rectangle r = new Rectangle(0, 0, DecoW, DecoH);
                            using (LinearGradientBrush br = new LinearGradientBrush(r, Color.FromArgb(58, 70, 98), Color.FromArgb(24, 26, 38), 90f)) g.FillRectangle(br, r);
                            if (backdrop != null)
                            {
                                float k = Math.Max(DecoW / (float)backdrop.Width, DecoH / (float)backdrop.Height);
                                float w = backdrop.Width * k, h = backdrop.Height * k;
                                g.DrawImage(backdrop, (DecoW - w) / 2f, (DecoH - h) / 2f, w, h);
                                using (SolidBrush dim = new SolidBrush(Color.FromArgb(90, 0, 0, 0))) g.FillRectangle(dim, r);
                            }
                        }
                        BitmapData bd = bg.LockBits(new Rectangle(0, 0, DecoW, DecoH), ImageLockMode.ReadOnly, PixelFormat.Format32bppPArgb);
                        decoBack = new byte[DecoW * DecoH * 4];
                        for (int yy = 0; yy < DecoH; yy++) Marshal.Copy(new IntPtr(bd.Scan0.ToInt64() + (long)yy * bd.Stride), decoBack, yy * DecoW * 4, DecoW * 4);
                        bg.UnlockBits(bd);
                    }
                }
                BitmapData d = decoBmp.LockBits(new Rectangle(0, 0, DecoW, DecoH), ImageLockMode.ReadWrite, PixelFormat.Format32bppPArgb);
                try
                {
                    for (int yy = 0; yy < DecoH; yy++) Marshal.Copy(decoBack, yy * DecoW * 4, new IntPtr(d.Scan0.ToInt64() + (long)yy * d.Stride), DecoW * 4);
                    decoLayer.Draw(d.Scan0, d.Stride, OverlayLayer.Now, null);
                }
                finally { decoBmp.UnlockBits(d); }
                decoPreview.Invalidate();
            }
            catch (Exception) { decoLayer = null; }
        }
    }
}
