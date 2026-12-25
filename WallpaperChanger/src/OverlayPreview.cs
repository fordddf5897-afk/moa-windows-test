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
    // 꾸미기 창: 오른쪽 미리보기 (끌어서 옮기기·자석·눈금선·그리기)
    // ------------------------------------------------------------------
    public partial class OverlayForm
    {
        // 자리 숫자: 가로·세로 % (가운데 기준, 0.1 단위)
        void PosRow(NumericUpDown xn, NumericUpDown yn, int y)
        {
            Lbl("좌표", 12, y + 3, 40);
            Lbl("가로", 60, y + 3, 32);
            Lbl("%", 160, y + 3, 16);
            Lbl("세로", 186, y + 3, 32);
            Lbl("%", 286, y + 3, 16);
            Label tip = Lbl("가운데 기준", 306, y + 3, 100);
            tip.ForeColor = Color.FromArgb(120, 120, 120);
            foreach (NumericUpDown n in new NumericUpDown[] { xn, yn })
            {
                n.DecimalPlaces = 1; n.Increment = 0.1M; n.Minimum = 0; n.Maximum = 100;
                n.Size = new Size(64, 23);
                n.ValueChanged += OnPosNumber;
                Host.Controls.Add(n);
            }
            xn.Location = new Point(94, y);
            yn.Location = new Point(220, y);
        }

        static string NonDecoKey(OverlaySpec o)
        {
            OverlaySpec c = o.Clone();
            c.Decos.Clear();
            c.Normalize();
            return c.Key();
        }

        void SetFrac(bool isClock, Rectangle box)
        {
            double fx = (box.X + box.Width / 2.0) / vw, fy = (box.Y + box.Height / 2.0) / vh;
            if (isClock) { clockX = fx; clockY = fy; } else { quoteX = fx; quoteY = fy; }
        }

        // 시계나 글귀를 직접 자리로 옮김 (미리보기 그림만 바로 옮기고, 잠시 뒤 다시 그림)
        void MoveTo(string which, double fx, double fy, bool rebuildLater)
        {
            fx = Math.Max(0, Math.Min(1, fx)); fy = Math.Max(0, Math.Min(1, fy));
            int custom = Array.IndexOf(OverlaySpec.PosValues, "Custom");
            loading = true;
            try
            {
                if (which == "Clock")
                {
                    clockX = fx; clockY = fy;
                    clockPos.SelectedIndex = custom; lastClockPos = "Custom";
                    if (layer != null) { layer.Spec.ClockPos = "Custom"; layer.Spec.ClockX = fx; layer.Spec.ClockY = fy; }
                }
                else
                {
                    quoteX = fx; quoteY = fy;
                    quotePos.SelectedIndex = custom; lastQuotePos = "Custom";
                    if (layer != null && cur < layer.Spec.Quotes.Count) { QuoteItem lq = layer.Spec.Quotes[cur]; lq.Pos = "Custom"; lq.X = fx; lq.Y = fy; }
                }
            }
            finally { loading = false; }
            if (rebuildLater) { rebuildSoon.Stop(); rebuildSoon.Start(); }
            RenderFrame();
        }

        void OnPosNumber(object sender, EventArgs e)
        {
            if (loading) return;
            if (sender == clockXNum || sender == clockYNum) MoveTo("Clock", (double)clockXNum.Value / 100, (double)clockYNum.Value / 100, true);
            else MoveTo(QuoteKey(cur), (double)quoteXNum.Value / 100, (double)quoteYNum.Value / 100, true);
        }

        // 숫자 칸을 지금 자리로 (입력 중인 칸은 건드리지 않음)
        void SyncNumbers()
        {
            if (layer == null) return;
            loading = true;
            try
            {
                // 직접 놓은 자리면 저장된 값 그대로 (그림 칸에서 거꾸로 계산하면 0.1씩 어긋나 보임), 모서리 자리면 지금 그려진 가운데
                if (At(OverlaySpec.PosValues, clockPos) == "Custom") SetNum(clockXNum, clockYNum, clockX, clockY);
                else if (!layer.ClockBox.IsEmpty) SetNum(clockXNum, clockYNum, (layer.ClockBox.X + layer.ClockBox.Width / 2.0) / vw, (layer.ClockBox.Y + layer.ClockBox.Height / 2.0) / vh);
                Rectangle qb = QuoteBoxAt(cur);
                if (At(OverlaySpec.PosValues, quotePos) == "Custom") SetNum(quoteXNum, quoteYNum, quoteX, quoteY);
                else if (!qb.IsEmpty) SetNum(quoteXNum, quoteYNum, (qb.X + qb.Width / 2.0) / vw, (qb.Y + qb.Height / 2.0) / vh);
            }
            finally { loading = false; }
        }

        void SetNum(NumericUpDown xn, NumericUpDown yn, double fx, double fy)
        {
            decimal x = (decimal)Math.Round(100.0 * fx, 1), y = (decimal)Math.Round(100.0 * fy, 1);
            if (!xn.Focused && Math.Abs(xn.Value - x) >= 0.1M) xn.Value = Math.Max(0, Math.Min(100, x));
            if (!yn.Focused && Math.Abs(yn.Value - y) >= 0.1M) yn.Value = Math.Max(0, Math.Min(100, y));
        }

        // ---------------- 미리보기: 끌기·고르기·방향키·자석 ----------------
        PointF ToVirtual(Point p)
        {
            return new PointF(p.X * (float)vw / Math.Max(1, view.Width), p.Y * (float)vh / Math.Max(1, view.Height));
        }

        float ToView(double v, bool horizontal) { return (float)(v * (horizontal ? view.Width / (double)vw : view.Height / (double)vh)); }

        // 고른 것 이름: "Clock" / "Quote0", "Quote1" ... (글귀 칸 번호)
        static string QuoteKey(int i) { return "Quote" + i; }

        static int QuoteNo(string which)
        {
            int i;
            return which != null && which.StartsWith("Quote") && int.TryParse(which.Substring(5), out i) ? i : -1;
        }

        Rectangle QuoteBoxAt(int i)
        {
            if (layer == null) return Rectangle.Empty;
            Rectangle[] b = layer.QuoteBoxes;
            return i >= 0 && i < b.Length ? b[i] : Rectangle.Empty;
        }

        Rectangle BoxOf(string which)
        {
            if (layer == null || which == null) return Rectangle.Empty;
            if (which == "Clock") return clockCheck.Checked ? layer.ClockBox : Rectangle.Empty;
            int i = QuoteNo(which);
            if (i < 0 || i >= items.Count) return Rectangle.Empty;
            bool on = i == cur ? quoteCheck.Checked : items[i].On;
            return on ? QuoteBoxAt(i) : Rectangle.Empty;
        }

        string HitTest(PointF v)
        {
            Point p = Point.Round(v);
            for (int i = items.Count - 1; i >= 0; i--)
                if (BoxOf(QuoteKey(i)).Contains(p)) return QuoteKey(i);   // 글귀가 위에 그려짐 (뒤 칸이 위)
            if (BoxOf("Clock").Contains(p)) return "Clock";
            return null;
        }

        void OnViewDown(object sender, MouseEventArgs e)
        {
            view.Focus();
            if (e.Button == MouseButtons.Right)
            {
                // 오른쪽 클릭: 그 글귀 칸 지우기·숨기기
                string h = HitTest(ToVirtual(e.Location));
                int qi = QuoteNo(h);
                if (qi < 0) return;
                if (qi != cur) SwitchQuote(qi);
                selected = h; UpdateInfo(); view.Invalidate();
                ContextMenuStrip m = new ContextMenuStrip();
                m.Items.Add("글귀 고치기 (글귀·이모티콘)...", null, delegate { EditQuotes(); });
                m.Items.Add(new ToolStripSeparator());
                m.Items.Add("글귀 " + (qi + 1) + " 칸 지우기", null, delegate { RemoveQuote(); }).Enabled = items.Count > 1;
                m.Items.Add("글귀 " + (qi + 1) + " 칸 숨기기 (설정은 남김)", null, delegate { quoteCheck.Checked = false; });
                m.Items.Add(new ToolStripSeparator());
                m.Items.Add("+ 글귀 칸 추가", null, delegate { AddQuote(); }).Enabled = items.Count < OverlaySpec.MaxQuotes;
                m.Show(view, e.Location);
                return;
            }
            if (e.Button != MouseButtons.Left) return;
            PointF v = ToVirtual(e.Location);
            string hit = HitTest(v);
            int qn = QuoteNo(hit);
            if (qn >= 0 && qn != cur) SwitchQuote(qn);   // 그 글귀 칸을 편집 칸으로
            selected = hit;
            dragging = hit;
            UpdateInfo();
            view.Invalidate();
            if (dragging == null) return;
            Rectangle box = BoxOf(dragging);
            dragOff = new PointF(v.X - (box.X + box.Width / 2f), v.Y - (box.Y + box.Height / 2f));
            view.Capture = true;
        }

        void OnViewMove(object sender, MouseEventArgs e)
        {
            PointF v = ToVirtual(e.Location);
            if (dragging == null)
            {
                view.Cursor = HitTest(v) != null ? Cursors.SizeAll : Cursors.Default;
                return;
            }
            Rectangle box = BoxOf(dragging);
            double cx = v.X - dragOff.X, cy = v.Y - dragOff.Y;
            snapLineX = snapLineY = -1;
            if (snapCheck.Checked && (Control.ModifierKeys & Keys.Alt) == 0 && !box.IsEmpty)
            {
                double tol = 7.0 * vw / Math.Max(1, view.Width);   // 미리보기에서 7px 안이면 붙음
                cx = Snap(cx, box.Width, vw, GuideFracs(true), tol, out snapLineX);
                cy = Snap(cy, box.Height, vh, GuideFracs(false), tol, out snapLineY);
            }
            MoveTo(dragging, cx / vw, cy / vh, false);
            UpdateInfo();
        }

        void OnViewUp(object sender, MouseEventArgs e)
        {
            if (dragging == null) return;
            dragging = null;
            view.Capture = false;
            snapLineX = snapLineY = -1;
            Rebuild(true);   // 가운데 맞춤 등 자리에 맞게 다시 그림 (글귀는 그대로)
        }

        // 방향키: 실제 모니터 1px씩, Shift 와 같이 누르면 10px씩
        void OnViewKey(object sender, KeyEventArgs e)
        {
            if (selected == null || BoxOf(selected).IsEmpty) return;
            if (e.KeyCode == Keys.Delete && QuoteNo(selected) >= 0) { RemoveQuote(); e.Handled = true; return; }   // Delete: 고른 글귀 칸 지우기
            int dx = e.KeyCode == Keys.Left ? -1 : e.KeyCode == Keys.Right ? 1 : 0, dy = e.KeyCode == Keys.Up ? -1 : e.KeyCode == Keys.Down ? 1 : 0;
            if (dx == 0 && dy == 0) return;
            int step = e.Shift ? 10 : 1;
            Rectangle box = BoxOf(selected);
            double fx = (box.X + box.Width / 2.0) / vw, fy = (box.Y + box.Height / 2.0) / vh;
            if (selected == "Clock" && At(OverlaySpec.PosValues, clockPos) == "Custom") { fx = clockX; fy = clockY; }
            if (QuoteNo(selected) == cur && At(OverlaySpec.PosValues, quotePos) == "Custom") { fx = quoteX; fy = quoteY; }
            MoveTo(selected, fx + dx * step / (double)monW, fy + dy * step / (double)monH, true);
            UpdateInfo();
            e.Handled = true;
        }

        // 눈금선 자리 (화면 비율)
        double[] GuideFracs(bool horizontal)
        {
            switch (GuideValues[Math.Max(0, guideCombo.SelectedIndex)])
            {
                case "Thirds": return new double[] { 1 / 3.0, 2 / 3.0 };
                case "Center": return new double[] { 0.5 };
                case "Grid4": return new double[] { 0.25, 0.5, 0.75 };
                case "Grid8": return new double[] { 0.125, 0.25, 0.375, 0.5, 0.625, 0.75, 0.875 };
                case "Golden": return new double[] { 0.382, 0.618 };
            }
            return new double[0];
        }

        // 가운데·가장자리를 눈금선·화면 가운데·여백선에 붙임. 붙은 선 자리를 line 으로 (없으면 -1)
        double Snap(double center, int size, int total, double[] guides, double tol, out float line)
        {
            line = -1;
            double margin = Math.Round(Math.Min(vw, vh) * 0.035);
            List<double> centers = new List<double>(), edges = new List<double>();
            foreach (double g in guides) { centers.Add(g * total); edges.Add(g * total); }
            centers.Add(total / 2.0);
            edges.Add(margin); edges.Add(total - margin);
            double best = tol, result = center;
            foreach (double c in centers)
                if (Math.Abs(center - c) < best) { best = Math.Abs(center - c); result = c; line = (float)c; }
            foreach (double ed in edges)
            {
                double lo = center - size / 2.0, hi = center + size / 2.0;
                if (Math.Abs(lo - ed) < best) { best = Math.Abs(lo - ed); result = ed + size / 2.0; line = (float)ed; }
                if (Math.Abs(hi - ed) < best) { best = Math.Abs(hi - ed); result = ed - size / 2.0; line = (float)ed; }
            }
            return result;
        }

        void UpdateInfo()
        {
            infoLabel.ForeColor = Theme.Muted;
            Rectangle box = BoxOf(selected);
            if (selected == null || box.IsEmpty)
            {
                infoLabel.Text = "클릭해서 선택, 드래그해서 옮기기\n방향키: 1px · Delete: 칸 지우기";
                return;
            }
            double cx = (box.X + box.Width / 2.0) / vw, cy = (box.Y + box.Height / 2.0) / vh;
            if (selected == "Clock" && At(OverlaySpec.PosValues, clockPos) == "Custom") { cx = clockX; cy = clockY; }
            if (QuoteNo(selected) == cur && At(OverlaySpec.PosValues, quotePos) == "Custom") { cx = quoteX; cy = quoteY; }
            infoLabel.Text = (selected == "Clock" ? "시계" : "글귀 " + (QuoteNo(selected) + 1)) + ": 가로 " + (cx * 100).ToString("0.0") + "% · 세로 " + (cy * 100).ToString("0.0") + "%  (실제 " +
                             (int)Math.Round(cx * monW) + ", " + (int)Math.Round(cy * monH) + " px) · 방향키 1px, Shift+방향키 10px";
        }

        void OnViewPaint(object sender, PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            if (frame == null) return;
            g.InterpolationMode = InterpolationMode.HighQualityBilinear;
            g.DrawImage(frame, new Rectangle(0, 0, view.Width, view.Height));
            // 작업 표시줄 자리 (가려지는 곳)
            Rectangle full = new Rectangle(0, 0, monW, monH);
            if (!WorkArea.IsEmpty && WorkArea != full)
            {
                using (HatchBrush hb = new HatchBrush(HatchStyle.BackwardDiagonal, Color.FromArgb(90, 255, 255, 255), Color.FromArgb(110, 0, 0, 0)))
                using (SolidBrush tb = new SolidBrush(Color.FromArgb(220, 255, 255, 255)))
                {
                    float kx = view.Width / (float)monW, ky = view.Height / (float)monH;
                    RectangleF[] bands = {
                        RectangleF.FromLTRB(0, 0, view.Width, WorkArea.Top * ky), RectangleF.FromLTRB(0, WorkArea.Bottom * ky, view.Width, view.Height),
                        RectangleF.FromLTRB(0, 0, WorkArea.Left * kx, view.Height), RectangleF.FromLTRB(WorkArea.Right * kx, 0, view.Width, view.Height) };
                    foreach (RectangleF b in bands)
                    {
                        if (b.Width < 1 || b.Height < 1) continue;
                        g.FillRectangle(hb, b);
                        if (b.Width > 60 && b.Height > 10) g.DrawString("작업 표시줄", Font, tb, b.X + 4, b.Y + Math.Max(0, (b.Height - Font.Height) / 2));
                    }
                }
            }
            // 눈금선 (밝은 사진·어두운 사진 모두에서 보이게 어두운 줄 + 밝은 점선)
            using (Pen dark = new Pen(Color.FromArgb(90, 0, 0, 0), 1))
            using (Pen light = new Pen(Color.FromArgb(170, 255, 255, 255), 1))
            {
                light.DashStyle = DashStyle.Dash;
                foreach (double fx in GuideFracs(true)) { float x = (float)(fx * view.Width); g.DrawLine(dark, x + 1, 0, x + 1, view.Height); g.DrawLine(light, x, 0, x, view.Height); }
                foreach (double fy in GuideFracs(false)) { float y = (float)(fy * view.Height); g.DrawLine(dark, 0, y + 1, view.Width, y + 1); g.DrawLine(light, 0, y, view.Width, y); }
            }
            // 자석으로 붙은 선
            using (Pen snap = new Pen(Color.FromArgb(230, 0, 220, 255), 1.5f))
            {
                if (snapLineX >= 0) { float x = ToView(snapLineX, true); g.DrawLine(snap, x, 0, x, view.Height); }
                if (snapLineY >= 0) { float y = ToView(snapLineY, false); g.DrawLine(snap, 0, y, view.Width, y); }
            }
            // 고른 것 테두리
            Rectangle sb = BoxOf(selected);
            if (!sb.IsEmpty)
            {
                RectangleF r = new RectangleF(ToView(sb.X, true), ToView(sb.Y, false), ToView(sb.Width, true), ToView(sb.Height, false));
                using (Pen p1 = new Pen(Color.FromArgb(200, 0, 0, 0), 1))
                using (Pen p2 = new Pen(view.Focused ? Color.FromArgb(255, 255, 210, 0) : Color.FromArgb(200, 255, 255, 255), 1))
                {
                    p2.DashStyle = DashStyle.Dash;
                    g.DrawRectangle(p1, r.X - 1, r.Y - 1, r.Width + 2, r.Height + 2);
                    g.DrawRectangle(p2, r.X, r.Y, r.Width, r.Height);
                }
            }
        }

        // 미리보기 바탕 (설정 창 미리보기 그림, 없으면 어두운 그라데이션)
        void PrepareBackdrop()
        {
            using (Bitmap b = new Bitmap(vw, vh, PixelFormat.Format32bppArgb))
            {
                using (Graphics g = Graphics.FromImage(b))
                {
                    if (backdrop != null) { g.InterpolationMode = InterpolationMode.HighQualityBilinear; g.DrawImage(backdrop, new Rectangle(0, 0, vw, vh)); }
                    else using (LinearGradientBrush br = new LinearGradientBrush(new Rectangle(0, 0, vw, vh), Color.FromArgb(40, 60, 90), Color.FromArgb(20, 24, 36), 90f))
                        g.FillRectangle(br, 0, 0, vw, vh);
                }
                BitmapData d = b.LockBits(new Rectangle(0, 0, vw, vh), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
                try
                {
                    clean = new byte[vw * vh * 4];
                    for (int y = 0; y < vh; y++) Marshal.Copy(new IntPtr(d.Scan0.ToInt64() + (long)y * d.Stride), clean, y * vw * 4, vw * 4);
                }
                finally { b.UnlockBits(d); }
            }
            frame = new Bitmap(vw, vh, PixelFormat.Format32bppArgb);
        }

        // keepQuote: 지금 글귀를 그대로 다 보이게 (옮긴 뒤). 아니면 처음부터 나타나는 모습을 보여 줌
        void Rebuild(bool keepQuote)
        {
            OverlaySpec o = Read();
            builtKey = NonDecoKey(o);
            string keep = keepQuote && layer != null ? layer.QuoteText : "";
            try
            {
                OverlaySpec show = o.Clone();
                foreach (QuoteItem qi in show.Quotes) if (qi.On && qi.File.Length == 0) qi.File = "(예시)";   // 파일이 없어도 모습은 보여 줌
                layer = new OverlayLayer(vw, vh, show);
                string[] kept = QuotePick.Split(keep);
                bool same = kept.Length == show.Quotes.Count;
                if (same) for (int i = 0; i < kept.Length; i++) if (show.Quotes[i].Shows != (kept[i].Length > 0)) same = false;
                if (keep.Length > 0 && show.HasQuote && same) layer.SetQuoteNow(layer.MakeQuote(keep));
                else
                {
                    if (previewIdx.Length != show.Quotes.Count) previewIdx = new int[show.Quotes.Count];
                    for (int i = 0; i < previewIdx.Length; i++) previewIdx[i] = -1;
                    lastQuoteAt = -1e9;
                    NextQuote(show);
                }
            }
            catch (Exception) { layer = null; }
            RenderFrame();
        }

        // 미리보기에서는 4.5초마다 다음 글귀 (나타나는 모습을 보여 줌). 고른 채로 옮기는 중에는 그대로
        void NextQuote(OverlaySpec o)
        {
            if (layer == null || !layer.Spec.HasQuote) return;
            OverlaySpec sp = layer.Spec;
            if (previewIdx.Length != sp.Quotes.Count) { previewIdx = new int[sp.Quotes.Count]; for (int i = 0; i < previewIdx.Length; i++) previewIdx[i] = -1; }
            string[] parts = new string[sp.Quotes.Count];
            for (int i = 0; i < parts.Length; i++)
            {
                QuoteItem qi = sp.Quotes[i];
                parts[i] = "";
                if (!qi.Shows) continue;
                string[] lines = File.Exists(qi.File) ? QuoteFile.Lines(qi.File) : new string[0];
                if (lines.Length > 0)
                {
                    // 같은 파일을 쓰는 칸끼리는 다른 줄이 나오게 칸 번호만큼 비켜 시작
                    previewIdx[i] = previewIdx[i] < 0 ? i % lines.Length : (previewIdx[i] + 1) % lines.Length;
                    parts[i] = lines[previewIdx[i]].Replace(QuotePick.Sep, ' ');
                }
                else parts[i] = sp.Quotes.Count > 1 ? "글귀 " + (i + 1) + " 예시: 오늘도 수고했어요." : "글귀 예시: 오늘도 수고했어요.";
            }
            layer.SetQuote(layer.MakeQuote(string.Join(QuotePick.Sep.ToString(), parts)));
            lastQuoteAt = OverlayLayer.Now;
        }

        void RenderFrame()
        {
            if (frame == null || clean == null) return;
            if (layer != null && dragging == null && QuoteNo(selected) < 0 && layer.Spec.HasQuote && OverlayLayer.Now - lastQuoteAt > 4500) NextQuote(null);
            BitmapData d = frame.LockBits(new Rectangle(0, 0, vw, vh), ImageLockMode.WriteOnly, PixelFormat.Format32bppArgb);
            try
            {
                for (int y = 0; y < vh; y++) Marshal.Copy(clean, y * vw * 4, new IntPtr(d.Scan0.ToInt64() + (long)y * d.Stride), vw * 4);
                if (layer != null) layer.Draw(d.Scan0, d.Stride, OverlayLayer.Now, null);
            }
            catch (Exception) { }
            finally { frame.UnlockBits(d); }
            SyncNumbers();
            view.Invalidate();
        }
    }
}
