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

    // 만드는 창 공통: 이름 칸 + 저장·취소, Esc 로 닫기
    public class MakerForm : ThemedForm
    {
        public string Result;
        protected readonly TextBox NameBox = new TextBox();
        protected Button SaveBtn, CancelBtn;

        protected MakerForm(string title, int w, int h)
        {
            Text = title;
            Font = new Font("Malgun Gothic", 9f);
            AutoScaleDimensions = new SizeF(96F, 96F);
            AutoScaleMode = AutoScaleMode.Dpi;
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = MinimizeBox = false;
            ShowIcon = false;
            ShowInTaskbar = false;
            StartPosition = FormStartPosition.CenterParent;
            ClientSize = new Size(w, h);
        }

        protected Label L(string text, int x, int y, int w)
        {
            Label l = new Label();
            l.Text = text; l.Location = new Point(x, y); l.Size = new Size(w, 20);
            Controls.Add(l);
            return l;
        }

        protected Button B(string text, int x, int y, int w, EventHandler click)
        {
            Button b = new Button();
            b.Text = text; b.Location = new Point(x, y); b.Size = new Size(w, 27);
            if (click != null) b.Click += click;
            Controls.Add(b);
            return b;
        }

        // 아래쪽: 이름 + 저장·취소
        protected void NameRow(string defaultName, string hint)
        {
            int y = ClientSize.Height - 74;
            L("이름", 12, y + 3, 40);
            NameBox.Location = new Point(56, y); NameBox.Size = new Size(220, 23);
            NameBox.Text = defaultName;
            Controls.Add(NameBox);
            Label h = L(hint, 284, y + 3, ClientSize.Width - 296);
            h.ForeColor = Color.FromArgb(110, 110, 110);
            SaveBtn = B("저장", ClientSize.Width - 200, ClientSize.Height - 38, 90, delegate { TrySave(); });
            Theme.Primary(SaveBtn);
            CancelBtn = B("취소", ClientSize.Width - 102, ClientSize.Height - 38, 90, delegate { DialogResult = DialogResult.Cancel; Close(); });
            CancelButton = CancelBtn;
        }

        void TrySave()
        {
            string name = NameBox.Text.Trim();
            if (name.Length == 0) { MessageBox.Show(this, "이름을 입력해 주세요.", Text); NameBox.Focus(); return; }
            if (OverlayPacks.MyHas(ListName, name) &&
                MessageBox.Show(this, "'" + name + "' 이(가) 이미 있어요. 덮어쓸까요?", Text, MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return;
            try
            {
                string r = Save(name);
                if (r == null) return;
                Result = r;
                DialogResult = DialogResult.OK;
                Close();
            }
            catch (Exception ex) { MessageBox.Show(this, "저장하지 못했어요: " + ex.Message, Text, MessageBoxButtons.OK, MessageBoxIcon.Warning); }
        }

        protected virtual string ListName { get { return ""; } }
        protected virtual string Save(string name) { return null; }

        protected static void SetColor(Button b, Color c)
        {
            b.Tag = c;
            b.BackColor = c;
            b.ForeColor = c.GetBrightness() > 0.55f ? Color.Black : Color.White;
        }

        protected Button ColorBtn(string text, int x, int y, Color c, EventHandler changed)
        {
            Button b = B(text, x, y, 90, null);
            b.FlatStyle = FlatStyle.Flat;
            SetColor(b, c);
            b.Click += delegate
            {
                using (ColorDialog d = new ColorDialog())
                {
                    d.FullOpen = true; d.Color = (Color)b.Tag;
                    if (d.ShowDialog(this) != DialogResult.OK) return;
                    SetColor(b, d.Color);
                    if (changed != null) changed(b, EventArgs.Empty);
                }
            };
            return b;
        }
    }

    // 스타일 만들기: 색 1·2, 테두리, 빛 번짐(색·크기), 그림자 → '내 꾸미기' 팩
    public class StyleMakerForm : MakerForm
    {
        readonly Button c1, c2, edge, glowC;
        readonly CheckBox glow = new CheckBox();
        readonly NumericUpDown glowSize = new NumericUpDown(), shadow = new NumericUpDown();
        readonly SmoothPanel view = new SmoothPanel();

        public StyleMakerForm(Color a, Color b, Color ed, bool g, Color gc) : base("스타일 만들기", 470, 400)
        {
            view.Location = new Point(12, 12); view.Size = new Size(446, 140);
            view.Paint += OnPaintView;
            Controls.Add(view);
            int y = 166;
            L("색", 12, y + 4, 40);
            EventHandler redraw = delegate { UpdateEnabled(); view.Invalidate(); };
            c1 = ColorBtn("글자 색", 56, y, a, redraw);
            c2 = ColorBtn("아래쪽 색", 150, y, b, redraw);
            edge = ColorBtn("테두리 색", 244, y, ed, redraw);
            y += 34;
            glow.Text = "빛 번짐 (테두리 대신)"; glow.Location = new Point(56, y); glow.Size = new Size(180, 24); glow.Checked = g;
            glow.CheckedChanged += redraw;
            Controls.Add(glow);
            glowC = ColorBtn("빛 색", 244, y, gc, redraw);
            y += 34;
            L("번짐 크기", 12, y + 3, 64);
            glowSize.DecimalPlaces = 1; glowSize.Increment = 0.1M; glowSize.Minimum = 0.5M; glowSize.Maximum = 3M; glowSize.Value = 1M;
            glowSize.Location = new Point(80, y); glowSize.Size = new Size(60, 23); glowSize.ValueChanged += redraw;
            Controls.Add(glowSize);
            L("그림자 진하기", 160, y + 3, 84);
            shadow.Minimum = 0; shadow.Maximum = 255; shadow.Increment = 10; shadow.Value = 70;
            shadow.Location = new Point(248, y); shadow.Size = new Size(60, 23); shadow.ValueChanged += redraw;
            Controls.Add(shadow);
            NameRow("내 스타일", "스타일 목록에 생겨요.");
            UpdateEnabled();
        }

        void UpdateEnabled()
        {
            edge.Enabled = !glow.Checked;
            glowC.Enabled = glowSize.Enabled = glow.Checked;
            shadow.Enabled = !glow.Checked;
        }

        internal OverlayLayer.Look Current()
        {
            OverlayLayer.Look k = new OverlayLayer.Look();
            Color a = (Color)c1.Tag, b = (Color)c2.Tag;
            k.Fill = a.ToArgb() == b.ToArgb() ? new Color[] { a } : new Color[] { a, b };
            if (glow.Checked) { k.Glow = (Color)glowC.Tag; k.GlowSize = (float)glowSize.Value; k.Edge = Color.Empty; k.ShadowAlpha = 0; }
            else { k.Edge = Color.FromArgb(200, (Color)edge.Tag); k.EdgeW = 1.1f; k.ShadowAlpha = (int)shadow.Value; }
            return k;
        }

        void OnPaintView(object sender, PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            int w = view.Width, h = view.Height;
            // 어두운 바탕·밝은 바탕 둘 다에서 보이게 반반
            using (SolidBrush dark = new SolidBrush(Color.FromArgb(38, 42, 52))) g.FillRectangle(dark, 0, 0, w / 2, h);
            using (SolidBrush light = new SolidBrush(Color.FromArgb(226, 224, 216))) g.FillRectangle(light, w / 2, 0, w - w / 2, h);
            g.SmoothingMode = SmoothingMode.AntiAlias;
            float px = 46f;
            using (GraphicsPath p = new GraphicsPath())
            {
                FontFamily fam = OverlayLayer.FamilyOf("");
                FontStyle st = fam.IsStyleAvailable(FontStyle.Bold) ? FontStyle.Bold : FontStyle.Regular;
                p.AddString("15:44  오늘도 좋은 하루", fam, (int)st, px, new PointF(0, 0), StringFormat.GenericTypographic);
                RectangleF bb = p.GetBounds();
                float k = Math.Min(1f, Math.Min(w * 0.82f / Math.Max(1, bb.Width), h * 0.6f / Math.Max(1, bb.Height)));   // 빛까지 들어가게
                using (Matrix m = new Matrix())
                {
                    m.Translate(w / 2f, h / 2f);
                    m.Scale(k, k);
                    m.Translate(-bb.X - bb.Width / 2f, -bb.Y - bb.Height / 2f);
                    p.Transform(m);
                }
                try { OverlayLayer.PaintText(g, p, Math.Max(1.5f, px * k * 0.1f), Current()); } catch (Exception) { }
            }
        }

        protected override string ListName { get { return "styles"; } }
        protected override string Save(string name)
        {
            return OverlayPacks.SaveStyle(name, (Color)c1.Tag, (Color)c2.Tag, (Color)edge.Tag, glow.Checked, (Color)glowC.Tag, (double)glowSize.Value, (int)shadow.Value);
        }
    }

    // 모양 그리기: 점을 찍어 곡선을 그리면 글귀가 그 곡선을 따라 놓임 → '내 꾸미기' 팩
    public class LayoutMakerForm : MakerForm
    {
        readonly List<PointF> pts = new List<PointF>();   // 판 좌표 (px)
        readonly SmoothPanel canvas = new SmoothPanel();
        readonly CheckBox closed = new CheckBox();
        readonly TextBox sample = new TextBox();
        readonly string fontName;
        int dragIndex = -1;

        public LayoutMakerForm(string sampleText, string font) : base("글귀 모양 그리기 (글귀가 놓일 곡선)", 620, 500)
        {
            fontName = font ?? "";
            canvas.Location = new Point(12, 12); canvas.Size = new Size(596, 300);
            canvas.BackColor = Color.FromArgb(34, 38, 48);
            canvas.Paint += OnPaintCanvas;
            canvas.MouseDown += OnDown;
            canvas.MouseMove += OnMove;
            canvas.MouseUp += delegate { dragIndex = -1; canvas.Capture = false; };
            Controls.Add(canvas);
            int y = 320;
            Label tip = L("빈 곳 클릭: 점 추가 · 점 드래그: 옮기기 · 점 오른쪽 클릭: 지우기 (점 2개 이상)", 12, y, 596);
            tip.ForeColor = Color.FromArgb(90, 90, 90);
            y += 26;
            closed.Text = "처음과 끝 잇기 (닫힌 모양)"; closed.Location = new Point(12, y); closed.Size = new Size(200, 24);
            closed.CheckedChanged += delegate { canvas.Invalidate(); };
            Controls.Add(closed);
            B("처음부터", 220, y - 1, 90, delegate { pts.Clear(); canvas.Invalidate(); });
            B("예시: 물결", 314, y - 1, 90, delegate { Wave(); canvas.Invalidate(); });
            y += 32;
            L("미리 볼 글", 12, y + 3, 64);
            sample.Location = new Point(80, y); sample.Size = new Size(528, 23);
            sample.Text = (sampleText ?? "").Replace("\n", " ");
            sample.TextChanged += delegate { canvas.Invalidate(); };
            Controls.Add(sample);
            NameRow("내 모양", "글귀 탭 '모양' 목록에 생겨요.");
            Wave();
        }

        void Wave()
        {
            pts.Clear();
            float w = canvas.Width, h = canvas.Height;
            float[][] p = { new float[] { 0.08f, 0.62f }, new float[] { 0.29f, 0.30f }, new float[] { 0.5f, 0.6f }, new float[] { 0.71f, 0.82f }, new float[] { 0.92f, 0.45f } };
            foreach (float[] q in p) pts.Add(new PointF(q[0] * w, q[1] * h));
        }

        int Hit(Point p)
        {
            for (int i = pts.Count - 1; i >= 0; i--)
                if (Math.Abs(pts[i].X - p.X) <= 8 && Math.Abs(pts[i].Y - p.Y) <= 8) return i;
            return -1;
        }

        void OnDown(object sender, MouseEventArgs e)
        {
            int i = Hit(e.Location);
            if (e.Button == MouseButtons.Right) { if (i >= 0) { pts.RemoveAt(i); canvas.Invalidate(); } return; }
            if (e.Button != MouseButtons.Left) return;
            if (i < 0) { pts.Add(new PointF(e.X, e.Y)); i = pts.Count - 1; }
            dragIndex = i;
            canvas.Capture = true;
            canvas.Invalidate();
        }

        void OnMove(object sender, MouseEventArgs e)
        {
            if (dragIndex < 0) { canvas.Cursor = Hit(e.Location) >= 0 ? Cursors.SizeAll : Cursors.Cross; return; }
            pts[dragIndex] = new PointF(Math.Max(0, Math.Min(canvas.Width, e.X)), Math.Max(0, Math.Min(canvas.Height, e.Y)));
            canvas.Invalidate();
        }

        void OnPaintCanvas(object sender, PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            using (Pen grid = new Pen(Color.FromArgb(40, 255, 255, 255)))
            {
                for (int x = 0; x < canvas.Width; x += 50) g.DrawLine(grid, x, 0, x, canvas.Height);
                for (int y = 0; y < canvas.Height; y += 50) g.DrawLine(grid, 0, y, canvas.Width, y);
            }
            if (pts.Count >= 2)
            {
                double[] cx, cy, acc;
                OverlayLayer.CurveTable(pts, closed.Checked, out cx, out cy, out acc);
                PointF[] line = new PointF[cx.Length];
                for (int i = 0; i < cx.Length; i++) line[i] = new PointF((float)cx[i], (float)cy[i]);
                using (Pen p = new Pen(Color.FromArgb(150, 120, 200, 255), 1.5f)) { p.DashStyle = DashStyle.Dash; g.DrawLines(p, line); }
                DrawTextAlong(g, cx, cy, acc);
            }
            using (SolidBrush dot = new SolidBrush(Color.FromArgb(255, 70, 150, 240)))
            using (SolidBrush num = new SolidBrush(Color.White))
            using (Font f = new Font(Font.FontFamily, 7.5f))
                for (int i = 0; i < pts.Count; i++)
                {
                    g.FillEllipse(dot, pts[i].X - 6, pts[i].Y - 6, 12, 12);
                    string t = (i + 1).ToString();
                    SizeF ts = g.MeasureString(t, f);
                    g.DrawString(t, f, num, pts[i].X - ts.Width / 2f, pts[i].Y - ts.Height / 2f);
                }
            if (pts.Count < 2)
                using (SolidBrush b = new SolidBrush(Color.FromArgb(180, 255, 255, 255)))
                    g.DrawString("빈 곳을 클릭해 점을 찍어요 (2개 이상)", Font, b, 12, 12);
        }

        // 글자를 곡선 길이에 맞는 크기로 곡선 위에 (실제 바탕화면도 같은 모양: 그쪽은 곡선을 글 길이에 맞춰 늘이거나 줄임)
        void DrawTextAlong(Graphics g, double[] cx, double[] cy, double[] acc)
        {
            string text = sample.Text.Length > 0 ? sample.Text : "글귀 예시";
            int N = cx.Length - 1;
            double total = acc[N];
            if (total < 10) return;
            FontFamily fam = OverlayLayer.FamilyOf(fontName);
            FontStyle st = fam.IsStyleAvailable(FontStyle.Regular) ? FontStyle.Regular : FontStyle.Bold;
            float px = 40f;
            float[] adv = new float[text.Length];
            using (Font f = new Font(fam, px, st, GraphicsUnit.Pixel))
            {
                float sum = 0;
                for (int i = 0; i < text.Length; i++) { adv[i] = g.MeasureString(text[i].ToString(), f, PointF.Empty, StringFormat.GenericTypographic).Width; if (text[i] == ' ') adv[i] = px * 0.3f; sum += adv[i]; }
                float k = (float)(total / (closed.Checked ? 1.12 : 1.04) / Math.Max(1, sum));
                px = Math.Max(8f, Math.Min(72f, px * k));
                for (int i = 0; i < adv.Length; i++) adv[i] *= k;
            }
            using (Font f = new Font(fam, px, st, GraphicsUnit.Pixel))
            using (SolidBrush br = new SolidBrush(Color.White))
            {
                double s = closed.Checked ? total * 0.02 : 0;
                for (int i = 0; i < text.Length; i++)
                {
                    double mid = s + adv[i] / 2;
                    s += adv[i];
                    if (char.IsWhiteSpace(text[i])) continue;
                    double t = mid % total;
                    int lo = 0, hi = N;
                    while (hi - lo > 1) { int m = (lo + hi) / 2; if (acc[m] < t) lo = m; else hi = m; }
                    double seg = Math.Max(1e-9, acc[hi] - acc[lo]), u = (t - acc[lo]) / seg;
                    float x = (float)(cx[lo] + (cx[hi] - cx[lo]) * u), y = (float)(cy[lo] + (cy[hi] - cy[lo]) * u);
                    float ang = (float)(Math.Atan2(cy[hi] - cy[lo], cx[hi] - cx[lo]) * 180 / Math.PI);
                    GraphicsState gs = g.Save();
                    g.TranslateTransform(x, y);
                    g.RotateTransform(ang);
                    g.DrawString(text[i].ToString(), f, br, -adv[i] / 2f, -px * 0.85f, StringFormat.GenericTypographic);
                    g.Restore(gs);
                }
            }
        }

        protected override string ListName { get { return "layouts"; } }
        protected override string Save(string name)
        {
            if (pts.Count < 2) { MessageBox.Show(this, "점을 2개 이상 찍어 주세요.", Text); return null; }
            float size = Math.Max(canvas.Width, canvas.Height);
            List<PointF> n = new List<PointF>();
            foreach (PointF p in pts) n.Add(new PointF(p.X / size, p.Y / size));
            return OverlayPacks.SaveLayout(name, n, closed.Checked);
        }
    }


    // 강조 만들기: 정해진 움직임 하나 + 세기·빠르기·쉬는 시간·색 → '내 꾸미기' 팩
    //  고치는 동안 꾸미기 창 미리보기에 바로 보임 (preview 로 "Fx:..." 를 넘김)
    public class EffectMakerForm : MakerForm
    {
        static readonly string[] Bases = { "Shine", "Wave", "Pulse", "Sparkle", "Rainbow", "ColorFlow", "Pop", "Heartbeat", "Float", "Retype", "Jitter" };
        // 쉬는 시간을 쓰는 움직임과 기본 값(초)
        static readonly Dictionary<string, double> PauseDefault = new Dictionary<string, double> { { "Shine", 2.8 }, { "Wave", 1.5 }, { "Pop", 1.8 }, { "Heartbeat", 1.2 }, { "Retype", 8 } };
        static readonly Dictionary<string, string> Hints = new Dictionary<string, string> {
            { "Shine", "세기 = 빛줄기 밝기·폭 · 색 = 빛 색 · 쉬는 시간 = 다음 빛줄기까지" },
            { "Wave", "세기 = 글자가 들썩이는 높이 · 쉬는 시간 = 한 바퀴 돈 뒤 쉬는 시간" },
            { "Pulse", "세기 = 흐려지는 정도" },
            { "Sparkle", "세기 = 별빛 개수·크기 · 색 = 별빛 색 (가운데는 흰빛)" },
            { "Rainbow", "세기 = 무지개 색이 덮이는 정도" },
            { "ColorFlow", "세기 = 색이 덮이는 정도 · 색 1·2 = 오가는 두 색 (선택하지 않으면 스타일 색)" },
            { "Pop", "세기 = 글자가 커지는 정도 · 쉬는 시간 = 한 바퀴 돈 뒤 쉬는 시간" },
            { "Heartbeat", "세기 = 커지는 정도 · 쉬는 시간 = 두근두근 사이" },
            { "Float", "세기 = 떠다니는 폭" },
            { "Retype", "쉬는 시간 = 다 쓴 뒤 보여 주는 시간 (세기는 없어요)" },
            { "Jitter", "세기 = 떨리는 폭" } };

        readonly ComboBox baseBox = new ComboBox();
        readonly NumericUpDown strength = new NumericUpDown(), speed = new NumericUpDown(), pause = new NumericUpDown();
        readonly CheckBox pauseOn = new CheckBox(), colorOn = new CheckBox();
        readonly Button col1, col2;
        readonly Label hint, strengthLabel;
        readonly System.Windows.Forms.Timer wait = new System.Windows.Forms.Timer();
        bool loading = true;

        public EffectMakerForm(OverlayPacks.EffectDef start, Action<string> preview) : base("강조 만들기", 470, 318)
        {
            if (start == null) start = new OverlayPacks.EffectDef();
            int y = 14;
            L("바탕 움직임", 12, y + 3, 84);
            baseBox.DropDownStyle = ComboBoxStyle.DropDownList;
            foreach (string b in Bases) baseBox.Items.Add(OverlaySpec.EffectLabels[Array.IndexOf(OverlaySpec.EffectValues, b)]);
            baseBox.Location = new Point(100, y); baseBox.Size = new Size(300, 23);
            baseBox.SelectedIndex = Math.Max(0, Array.IndexOf(Bases, start.Base));
            Controls.Add(baseBox);
            y += 36;
            strengthLabel = L("세기", 12, y + 3, 84);
            Num(strength, 30, 300, 10, 100, y, start.Strength);
            L("%", 166, y + 3, 20);
            L("속도", 210, y + 3, 50);
            Num(speed, 30, 300, 10, 264, y, start.Speed);
            L("%  (100 = 기본)", 330, y + 3, 130);
            y += 34;
            pauseOn.Text = "쉬는 시간 직접"; pauseOn.Location = new Point(12, y); pauseOn.Size = new Size(120, 24);
            pauseOn.Checked = start.Pause >= 0;
            Controls.Add(pauseOn);
            pause.DecimalPlaces = 1; pause.Increment = 0.5M; pause.Minimum = 0; pause.Maximum = 30;
            pause.Location = new Point(136, y); pause.Size = new Size(62, 23);
            pause.Value = (decimal)Math.Max(0, Math.Min(30, start.Pause >= 0 ? start.Pause : PauseOf(start.Base)));
            Controls.Add(pause);
            L("초", 202, y + 3, 30);
            y += 34;
            colorOn.Text = "색 직접 선택"; colorOn.Location = new Point(12, y + 2); colorOn.Size = new Size(120, 24);
            colorOn.Checked = !start.Color1.IsEmpty;
            Controls.Add(colorOn);
            EventHandler changed = delegate { Changed(); };
            col1 = ColorBtn("색 1", 136, y, start.Color1.IsEmpty ? Color.FromArgb(255, 226, 122) : start.Color1, changed);
            col2 = ColorBtn("색 2", 232, y, start.Color2.IsEmpty ? Color.FromArgb(255, 95, 162) : start.Color2, changed);
            y += 38;
            hint = L("", 12, y, 446);
            hint.Size = new Size(446, 40);
            hint.ForeColor = Color.FromArgb(90, 90, 90);
            Label pv = L("바꾸는 대로 꾸미기 창 미리보기에 바로 보여요. 취소하면 원래대로 돌아가요.", 12, y + 42, 446);
            pv.ForeColor = Color.FromArgb(110, 110, 110);
            NameRow("내 강조", "강조 목록 아래에 생겨요.");
            baseBox.SelectedIndexChanged += delegate
            {
                if (loading) return;
                if (!pauseOn.Checked) pause.Value = (decimal)PauseOf(BaseValue);
                Changed();
            };
            strength.ValueChanged += changed; speed.ValueChanged += changed; pause.ValueChanged += changed;
            pauseOn.CheckedChanged += changed; colorOn.CheckedChanged += changed;
            wait.Interval = 150;
            wait.Tick += delegate { wait.Stop(); if (preview != null) try { preview(Current().Inline()); } catch (Exception) { } };
            loading = false;
            UpdateEnabled();
            Shown += delegate { if (preview != null) try { preview(Current().Inline()); } catch (Exception) { } };
            FormClosed += delegate { wait.Stop(); wait.Dispose(); };
        }

        void Num(NumericUpDown n, int min, int max, int step, int x, int y, int value)
        {
            n.Minimum = min; n.Maximum = max; n.Increment = step;
            n.Value = Math.Max(min, Math.Min(max, value));
            n.Location = new Point(x, y); n.Size = new Size(62, 23);
            Controls.Add(n);
        }

        static double PauseOf(string b) { double v; return PauseDefault.TryGetValue(b ?? "", out v) ? v : 1.5; }

        string BaseValue { get { return Bases[Math.Max(0, baseBox.SelectedIndex)]; } }

        void Changed()
        {
            if (loading) return;
            UpdateEnabled();
            wait.Stop(); wait.Start();
        }

        void UpdateEnabled()
        {
            string b = BaseValue;
            bool usesPause = PauseDefault.ContainsKey(b);
            bool usesColor = b == "Shine" || b == "Sparkle" || b == "ColorFlow";
            strength.Enabled = strengthLabel.Enabled = b != "Retype";
            pauseOn.Enabled = usesPause;
            pause.Enabled = usesPause && pauseOn.Checked;
            colorOn.Enabled = usesColor;
            col1.Enabled = usesColor && colorOn.Checked;
            col2.Enabled = b == "ColorFlow" && colorOn.Checked;
            string h;
            hint.Text = Hints.TryGetValue(b, out h) ? h : "";
        }

        internal OverlayPacks.EffectDef Current()
        {
            OverlayPacks.EffectDef d = new OverlayPacks.EffectDef();
            string b = BaseValue;
            d.Base = b;
            d.Strength = (int)strength.Value;
            d.Speed = (int)speed.Value;
            d.Pause = PauseDefault.ContainsKey(b) && pauseOn.Checked ? (double)pause.Value : -1;
            if (colorOn.Checked && (b == "Shine" || b == "Sparkle" || b == "ColorFlow"))
            {
                d.Color1 = (Color)col1.Tag;
                if (b == "ColorFlow") d.Color2 = (Color)col2.Tag;
            }
            d.Fix();
            return d;
        }

        protected override string ListName { get { return "effects"; } }
        protected override string Save(string name) { return OverlayPacks.SaveEffect(name, Current()); }
    }
    // 장식 만들기: png 그림 + 움직임·개수·크기 → '내 꾸미기' 팩
    public class ParticleMakerForm : MakerForm
    {
        readonly ListBox files = new ListBox();
        readonly ComboBox motion = new ComboBox();
        readonly NumericUpDown count = new NumericUpDown(), size = new NumericUpDown();
        readonly CheckBox glow = new CheckBox();
        readonly SmoothPanel view = new SmoothPanel();
        static readonly string[] MotionValues = { "fall", "rise", "float", "twinkle" };
        static readonly string[] MotionLabels = { "떨어짐 (눈·꽃잎처럼)", "떠오름 (비눗방울처럼)", "떠다님", "제자리에서 반짝 나타났다 사라짐" };

        public ParticleMakerForm() : base("움직이는 장식 만들기 (그림으로)", 500, 420)
        {
            L("그림 (투명 배경 png, 한 장에 장식 하나: 꽃잎 하나, 별 하나...)", 12, 12, 400);
            files.Location = new Point(12, 36); files.Size = new Size(300, 110);
            files.HorizontalScrollbar = true;
            Controls.Add(files);
            B("그림 선택...", 320, 36, 120, delegate { Pick(); });
            PickRows.Attach(files);   // 6.9.8: 드래그로 여러 줄
            Action drop = delegate { for (int i = files.SelectedIndices.Count - 1; i >= 0; i--) files.Items.RemoveAt(files.SelectedIndices[i]); view.Invalidate(); };
            B("목록에서 빼기", 320, 68, 120, delegate { drop(); });
            DeleteKey.Attach(files, delegate { int n = files.SelectedIndices.Count; return n == 0 ? null : (n == 1 ? "선택한 그림을" : "선택한 그림 " + n + "개를") + " 목록에서 뺄까요?\n(그림 파일은 그대로예요)"; }, drop);   // 6.9.4
            view.Location = new Point(12, 154); view.Size = new Size(476, 70);
            view.BackColor = Color.FromArgb(34, 38, 48);
            view.Paint += OnPaintView;
            Controls.Add(view);
            int y = 236;
            L("움직임", 12, y + 3, 56);
            motion.DropDownStyle = ComboBoxStyle.DropDownList;
            motion.Items.AddRange(MotionLabels);
            motion.SelectedIndex = 0;
            motion.Location = new Point(72, y); motion.Size = new Size(240, 23);
            Controls.Add(motion);
            y += 32;
            L("개수", 12, y + 3, 56);
            count.Minimum = 1; count.Maximum = 400; count.Value = 40;
            count.Location = new Point(72, y); count.Size = new Size(64, 23);
            Controls.Add(count);
            L("크기", 150, y + 3, 36);
            size.Minimum = 4; size.Maximum = 400; size.Value = 26;
            size.Location = new Point(190, y); size.Size = new Size(64, 23);
            Controls.Add(size);
            Label sh = L("px (1080p 기준), 개수는 '보통' 양일 때", 258, y + 3, 230);
            sh.ForeColor = Color.FromArgb(110, 110, 110);
            y += 32;
            glow.Text = "깜빡이며 빛남"; glow.Location = new Point(72, y); glow.Size = new Size(200, 24);
            Controls.Add(glow);
            NameRow("내 장식", "장식 탭 '종류' 목록에 생겨요.");
        }

        void Pick()
        {
            using (OpenFileDialog d = new OpenFileDialog())
            {
                d.Filter = "PNG 그림 (*.png)|*.png";
                d.Multiselect = true;
                if (d.ShowDialog(this) != DialogResult.OK) return;
                foreach (string f in d.FileNames) if (!files.Items.Contains(f)) files.Items.Add(f);
                if (NameBox.Text == "내 장식" && d.FileNames.Length > 0) NameBox.Text = Path.GetFileNameWithoutExtension(d.FileNames[0]);
                view.Invalidate();
            }
        }

        void OnPaintView(object sender, PaintEventArgs e)
        {
            int x = 8;
            foreach (object o in files.Items)
            {
                try
                {
                    using (Image img = Image.FromFile((string)o))
                    {
                        float k = Math.Min(54f / img.Width, 54f / img.Height);
                        int w = (int)(img.Width * k), h = (int)(img.Height * k);
                        e.Graphics.DrawImage(img, x, (view.Height - h) / 2, w, h);
                        x += w + 10;
                    }
                }
                catch (Exception) { }
                if (x > view.Width - 40) break;
            }
        }

        protected override string ListName { get { return "particles"; } }
        protected override string Save(string name)
        {
            if (files.Items.Count == 0) { MessageBox.Show(this, "그림을 하나 이상 선택해 주세요.", Text); return null; }
            List<string> l = new List<string>();
            foreach (object o in files.Items) l.Add((string)o);
            return OverlayPacks.SaveParticle(name, l.ToArray(), MotionValues[Math.Max(0, motion.SelectedIndex)], (int)count.Value, (double)size.Value, glow.Checked);
        }
    }
}
