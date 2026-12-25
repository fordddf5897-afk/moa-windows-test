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
    // 꾸미기 설정 창: 시계·날짜, 글귀, 장식. 오른쪽에서 움직이는 미리보기
    //  나눈 파일: OverlayQuoteTab · OverlayDecoTab · OverlayFontPackTab · OverlayMakers · OverlayLookUi · OverlayPreview
    // ------------------------------------------------------------------
    public partial class OverlayForm : ThemedForm
    {
        public OverlaySpec Result;

        // 이 모니터에서 작업 표시줄을 뺀 자리 (모니터 왼쪽 위 기준 px). 비어 있으면 표시 안 함
        public Rectangle WorkArea = Rectangle.Empty;

        readonly int monW, monH;

        readonly Bitmap backdrop;     // 미리보기 바탕 (이 창이 정리함)

        readonly CheckBox clockCheck = new CheckBox(), dateCheck = new CheckBox(), quoteCheck = new CheckBox(), snapCheck = new CheckBox();

        readonly ComboBox clockPos = new ComboBox(), quotePos = new ComboBox(), quoteOrder = new ComboBox(), quoteAppear = new ComboBox();

        readonly ComboBox hourCombo = new ComboBox(), dateCombo = new ComboBox(), shapeCombo = new ComboBox();

        readonly ComboBox decoSlot = new ComboBox(), decoKind = new ComboBox();

        readonly NumericUpDown decoAmount = new NumericUpDown(), decoSize = new NumericUpDown(), decoSpeed = new NumericUpDown(), decoWind = new NumericUpDown(), decoClear = new NumericUpDown();

        readonly Button decoColorBtn = new Button();   // 색 견본 (테마는 바탕색을 안 바꿈)

        Button addDecoBtn, delDecoBtn;

        readonly List<DecoItem> decoItems = new List<DecoItem>();   // 장식들 (편집 칸은 decoItems[decoCur])

        int decoCur = -1;

        string decoColor = "";

        string[] decoValues = new string[0];

        // 목록 맨 아래 '+ 새 ... 만들기...' 칸: 고르면 만드는 창을 열고 고른 칸은 그대로 둠
        readonly Dictionary<ComboBox, KeyValuePair<string, Action>> makeEntries = new Dictionary<ComboBox, KeyValuePair<string, Action>>();

        readonly NumericUpDown clockSizeNum = new NumericUpDown(), quoteSizeNum = new NumericUpDown(), quoteWidthNum = new NumericUpDown(), quoteAngleNum = new NumericUpDown();

        readonly CheckBox sameLookCheck = new CheckBox();

        readonly ComboBox quoteEmoji = new ComboBox();

        readonly CheckBox tintGlowCheck = new CheckBox();

        readonly ComboBox quoteSlot = new ComboBox();          // 글귀 칸 고르기

        Button addQuoteBtn, delQuoteBtn;

        readonly List<QuoteItem> items = new List<QuoteItem>(); // 글귀 칸들 (편집 칸은 items[cur] 를 보여 줌)

        int cur;

        string[] shapeValues = new string[0];                  // 모양 목록 값 (기본 + 꾸미기 팩 곡선)

        string[] fontNames = new string[0];

        int[] previewIdx = new int[0];                         // 미리보기에서 칸마다 보여 준 줄

        int packVersion;

        readonly TabControl leftTabs = new ModernTabs();

        // 장식 탭 미리보기 (장식만 작게, 탭이 보일 때만 움직임)
        readonly Panel decoPreview = new Panel();

        readonly System.Windows.Forms.Timer decoTimer = new System.Windows.Forms.Timer();

        TabPage decoPage;

        OverlayLayer decoLayer;

        Bitmap decoBmp;

        byte[] decoBack;

        bool decoStale = true;

        int decoW, decoH;   // 미리보기 그림 크기 (모니터 비율 그대로, 짧은 쪽 400 → 장식 크기가 실제와 같은 비율)

        Label shapeNumLabel, shapeNumUnit, linkLabel;

        LookUi clockLookUi, quoteLookUi;

        Control host;                 // 지금 컨트롤을 넣는 곳 (탭)

        readonly ComboBox clockFont = new ComboBox(), quoteFont = new ComboBox(), guideCombo = new ComboBox();

        readonly NumericUpDown clockXNum = new NumericUpDown(), clockYNum = new NumericUpDown(), quoteXNum = new NumericUpDown(), quoteYNum = new NumericUpDown();

        readonly TextBox fileBox = new TextBox();

        readonly PreviewPanel view = new PreviewPanel();

        readonly Label guideLabel, infoLabel, viewLabel;

        readonly Button okBtn, cancelBtn, applyBtn, seeBtn;

        // 적용: 창을 닫지 않고 설정을 저장해 바탕화면에 바로 반영 (설정 창이 넣어 줌). 성공하면 true
        public Func<OverlaySpec, bool> ApplyHandler;

        readonly System.Windows.Forms.Timer anim = new System.Windows.Forms.Timer();

        readonly System.Windows.Forms.Timer rebuildSoon = new System.Windows.Forms.Timer();

        readonly Dictionary<string, Font> fontCache = new Dictionary<string, Font>(StringComparer.OrdinalIgnoreCase);

        const string DefaultFontLabel = "기본 (맑은 고딕)";

        const int LeftW = 456, BottomH = 88;

        OverlayLayer layer;

        Bitmap frame;

        byte[] clean;

        int vw, vh;

        double lastQuoteAt;

        bool loading;

        // 직접 놓은 자리 (화면 비율). 미리보기에서 끌거나 숫자로 바꿈
        double clockX, clockY, quoteX, quoteY;

        string lastClockPos = "", lastQuotePos = "";

        string dragging;              // 끄는 중: "Clock" / "Quote" / null

        string selected;              // 고른 것 (방향키로 옮김)

        PointF dragOff;

        float snapLineX = -1, snapLineY = -1;   // 자석으로 붙은 선 (미리보기 좌표, 없으면 -1)

        public static readonly string[] GuideValues = { "None", "Thirds", "Center", "Grid4", "Grid8", "Golden" };

        public static readonly string[] GuideLabels = { "없음", "삼등분선", "가운데 십자", "격자 4칸", "격자 8칸", "황금비" };

        // 창 크기·눈금선은 다음에 열 때도 그대로
        static Size savedSize = Size.Empty;

        static bool savedMax;

        static string savedGuide = "Thirds";

        static bool savedSnap = true, savedLoaded;

        static int savedTab;   // 마지막에 본 탭 (시계·글귀·장식·글꼴·팩)

        // 창 크기에 맞춰: 왼쪽 설정은 그대로, 오른쪽 미리보기는 모니터 비율대로 가득
        float uiK = 1f;   // 화면 배율 (자동 크기 조절이 끝난 뒤 값)

        // 글귀 모양에 따라 숫자 칸: 기울이기 = 각도, 부채꼴 = 휘는 정도 (+ 무지개 / - 웃는 입)
        int quoteAngle = -12, quoteBend = 60;

        static readonly string[] SymbolFonts = { "Wingdings", "Webdings", "Symbol", "Marlett", "MT Extra", "Segoe MDL2", "Segoe Fluent", "HoloLens" };

        string builtKey;   // 미리보기를 만들 때의 설정 (장식 빼고)

        // 미리보기를 키보드로도 고를 수 있는 판 (방향키로 옮기기)
        public class PreviewPanel : Panel
        {
            public PreviewPanel()
            {
                SetStyle(ControlStyles.Selectable | ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer, true);
                TabStop = true;
            }
            protected override bool IsInputKey(Keys keyData)
            {
                Keys k = keyData & Keys.KeyCode;
                if (k == Keys.Left || k == Keys.Right || k == Keys.Up || k == Keys.Down) return true;
                return base.IsInputKey(keyData);
            }
        }

        // 미리보기는 모니터를 이 크기로 줄여서 그림 (글자·장식 비율은 실제와 같음)
        public static Size VirtualSize(int w, int h)
        {
            double k = Math.Min(1.0, 1600.0 / Math.Max(1, Math.Max(w, h)));
            return new Size(Math.Max(64, (int)(w * k)), Math.Max(64, (int)(h * k)));
        }

        static string StatePath { get { return Path.Combine(AppInfo.Dir, "꾸미기 창.txt"); } }

        static void LoadState()
        {
            if (savedLoaded) return;
            savedLoaded = true;
            try
            {
                if (!File.Exists(StatePath)) return;
                foreach (string line in File.ReadAllLines(StatePath))
                {
                    int eq = line.IndexOf('=');
                    if (eq < 0) continue;
                    string k = line.Substring(0, eq).Trim(), v = line.Substring(eq + 1).Trim();
                    if (k == "size")
                    {
                        string[] p = v.Split(',');
                        int w, h;
                        if (p.Length == 2 && int.TryParse(p[0], out w) && int.TryParse(p[1], out h)) savedSize = new Size(w, h);
                    }
                    else if (k == "max") savedMax = v == "1";
                    else if (k == "guide" && Array.IndexOf(GuideValues, v) >= 0) savedGuide = v;
                    else if (k == "snap") savedSnap = v != "0";
                    else if (k == "tab") int.TryParse(v, out savedTab);
                }
            }
            catch (Exception) { }
        }

        void SaveState()
        {
            try
            {
                savedMax = WindowState == FormWindowState.Maximized;
                if (WindowState == FormWindowState.Normal) savedSize = new Size((int)(ClientSize.Width / uiK), (int)(ClientSize.Height / uiK));   // 배율 빼고 저장 (다시 열면 배율이 또 곱해짐)
                savedGuide = GuideValues[Math.Max(0, guideCombo.SelectedIndex)];
                savedSnap = snapCheck.Checked;
                savedTab = Math.Max(0, leftTabs.SelectedIndex);
                Directory.CreateDirectory(AppInfo.Dir);
                File.WriteAllLines(StatePath, new string[] {
                    "size=" + savedSize.Width + "," + savedSize.Height, "max=" + (savedMax ? "1" : "0"),
                    "guide=" + savedGuide, "snap=" + (savedSnap ? "1" : "0"), "tab=" + savedTab });
            }
            catch (Exception) { }
        }

        public OverlayForm(OverlaySpec spec, int monitorW, int monitorH, Bitmap backdropImage)
        {
            LoadState();
            AutoScaleDimensions = new SizeF(96F, 96F);
            AutoScaleMode = AutoScaleMode.Dpi;   // 화면 배율(125%·150%)에 맞춰 커짐
            monW = Math.Max(1, monitorW); monH = Math.Max(1, monitorH);
            backdrop = backdropImage;
            Text = "바탕화면 꾸미기 (이 모니터)";
            Font = new Font("Malgun Gothic", 9f);
            FormBorderStyle = FormBorderStyle.Sizable;
            MaximizeBox = true;
            MinimizeBox = false;
            ShowIcon = false;
            StartPosition = FormStartPosition.CenterParent;
            ClientSize = new Size(1060, 720);
            MinimumSize = Size;
            if (savedSize.Width >= 1060 && savedSize.Height >= 720) ClientSize = savedSize;
            KeyPreview = true;
            OverlaySpec o = (spec ?? new OverlaySpec()).Clone();
            o.Normalize();
            clockX = o.ClockX; clockY = o.ClockY; quoteX = o.QuoteX; quoteY = o.QuoteY;

            string[] fonts = FontNames();
            fontNames = fonts;
            items.Clear();
            foreach (QuoteItem qi in o.Quotes) items.Add(qi.Clone());
            if (items.Count == 0) items.Add(new QuoteItem());
            cur = 0;
            decoItems.Clear();
            foreach (DecoItem di in o.Decos) decoItems.Add(di.Clone());
            decoCur = decoItems.Count > 0 ? 0 : -1;
            leftTabs.Location = new Point(8, 8);
            leftTabs.Size = new Size(LeftW - 16, 600);
            Controls.Add(leftTabs);
            leftTabs.SelectedIndexChanged += delegate
            {
                if (decoPage != null && leftTabs.SelectedTab == decoPage) { decoStale = true; decoTimer.Start(); }
                else decoTimer.Stop();
            };

            // 왼쪽 탭들 (탭마다 만드는 곳은 그 탭 파일에)
            BuildClockTab(o, fonts);
            BuildQuoteTab(fonts);
            BuildDecoTab();
            BuildFontPackTab();
            host = this;

            Size vs = VirtualSize(monW, monH);
            vw = vs.Width; vh = vs.Height;
            view.BackColor = Color.Black;
            view.Paint += OnViewPaint;
            view.MouseDown += OnViewDown;
            view.MouseMove += OnViewMove;
            view.MouseUp += OnViewUp;
            view.KeyDown += OnViewKey;
            view.LostFocus += delegate { view.Invalidate(); };
            Controls.Add(view);
            viewLabel = Lbl("", 0, 0, 100);
            viewLabel.TextAlign = ContentAlignment.MiddleLeft;
            viewLabel.ForeColor = Color.FromArgb(100, 100, 100);
            guideLabel = Lbl("눈금선", 0, 0, 46);
            Combo(guideCombo, GuideLabels, 0, 0, 110);
            guideCombo.SelectedIndexChanged -= OnAnyChanged;
            guideCombo.SelectedIndexChanged += delegate { view.Invalidate(); };
            Check(snapCheck, "자석 (선에 착 붙기)", 0, 0, 150);
            snapCheck.CheckedChanged -= OnAnyChanged;
            infoLabel = Lbl("", 0, 0, 100);
            infoLabel.ForeColor = Color.FromArgb(70, 70, 70);

            okBtn = Btn("확인", 0, 0, 90, delegate { Result = Read(); DialogResult = DialogResult.OK; Close(); });
            Theme.Primary(okBtn);
            applyBtn = Btn("바탕화면에 적용", 0, 0, 120, delegate { ApplyNow(); });
            try { new ToolTip().SetToolTip(applyBtn, "창을 닫지 않고 저장해서 실제 바탕화면에 바로 보여 줘요"); } catch (Exception) { }
            seeBtn = SeeThrough.MakeButton(this, 0, 0, 120, 25);
            cancelBtn = Btn("취소", 0, 0, 90, delegate { DialogResult = DialogResult.Cancel; Close(); });
            AcceptButton = okBtn;
            CancelButton = cancelBtn;

            loading = true;
            clockCheck.Checked = o.Clock; dateCheck.Checked = o.ClockDate;
            clockPos.SelectedIndex = Math.Max(0, Array.IndexOf(OverlaySpec.PosValues, o.ClockPos));
            clockSizeNum.Value = o.ClockSize;
            hourCombo.SelectedIndex = Math.Max(0, Array.IndexOf(OverlaySpec.HourValues, o.ClockHour));
            dateCombo.SelectedIndex = Math.Max(0, Array.IndexOf(OverlaySpec.DateValues, o.DateFormat));
            clockLookUi.Load(o.ClockStyle, o.ClockColor1, o.ClockColor2, o.ClockEdge, o.ClockGlow, o.ClockGlowColor, o.ClockEffect, o.ClockOpacity);
            LoadCurrent();
            FillQuoteSlots();
            LoadDeco();
            FillDecoSlots();
            guideCombo.SelectedIndex = Math.Max(0, Array.IndexOf(GuideValues, savedGuide));
            snapCheck.Checked = savedSnap;
            if (savedTab > 0 && savedTab < leftTabs.TabCount) leftTabs.SelectedIndex = savedTab;   // 마지막에 보던 탭
            lastClockPos = o.ClockPos;
            UpdateEnabled();
            loading = false;
            packVersion = OverlayPacks.Version;
            // 다른 프로그램(포토샵 클론 등)에서 만들고 돌아오면 목록을 새로
            Activated += delegate { RefreshFromOutside(); };

            LayoutAll();
            Resize += delegate { LayoutAll(); };
            if (savedMax) WindowState = FormWindowState.Maximized;
            PrepareBackdrop();
            Rebuild(false);
            rebuildSoon.Interval = 350;
            rebuildSoon.Tick += delegate { rebuildSoon.Stop(); Rebuild(true); };
            anim.Interval = 33;
            anim.Tick += delegate { if (!WindowDrag.Active && !PreviewRest.Now(this, false)) RenderFrame(); };   // 6.8.3: 창을 끄는 동안 쉼, 6.10.1: 다른 프로그램이 앞에 있을 때도
            anim.Start();
        }

        int K(int v) { return (int)Math.Round(v * uiK); }

        protected override void OnLoad(EventArgs e)
        {
            base.OnLoad(e);
            try { uiK = Math.Max(1f, CurrentAutoScaleDimensions.Width / 96f); } catch (Exception) { uiK = 1f; }
            LayoutAll();
        }

        void LayoutAll()
        {
            Size cs = ClientSize;
            int leftW = K(LeftW), bottomH = K(BottomH);
            leftTabs.Location = new Point(K(8), K(8));
            leftTabs.Size = new Size(leftW - K(16), Math.Max(K(300), cs.Height - K(16)));
            int boxX = leftW, boxY = K(12), boxW = Math.Max(100, cs.Width - leftW - K(12)), boxH = Math.Max(100, cs.Height - K(12) - bottomH);
            double k = Math.Min((double)boxW / vw, (double)boxH / vh);
            int pw = Math.Max(20, (int)(vw * k)), ph = Math.Max(20, (int)(vh * k));
            view.Bounds = new Rectangle(boxX + (boxW - pw) / 2, boxY + (boxH - ph) / 2, pw, ph);
            int by = cs.Height - bottomH + K(8);
            guideLabel.Location = new Point(boxX, by + K(4));
            guideCombo.Location = new Point(boxX + K(48), by);
            snapCheck.Location = new Point(boxX + K(168), by);
            viewLabel.Location = new Point(boxX + K(322), by + K(4));
            viewLabel.Size = new Size(Math.Max(50, cs.Width - boxX - K(334)), K(20));
            viewLabel.Text = monW + "×" + monH + "의 " + (int)Math.Round(100.0 * pw / monW) + "%";
            infoLabel.Location = new Point(boxX, by + K(30));
            infoLabel.Size = new Size(Math.Max(50, cs.Width - boxX - K(220)), K(40));
            okBtn.Location = new Point(cs.Width - K(200), cs.Height - K(40));
            cancelBtn.Location = new Point(cs.Width - K(102), cs.Height - K(40));
            applyBtn.Visible = ApplyHandler != null;
            applyBtn.Location = new Point(cs.Width - K(330), cs.Height - K(40));
            seeBtn.Location = new Point(cs.Width - seeBtn.Width - K(12), by - K(2));
            viewLabel.Size = new Size(Math.Max(50, cs.Width - boxX - K(334) - seeBtn.Width - K(8)), K(20));
            infoLabel.Size = new Size(Math.Max(50, cs.Width - boxX - K(350)), K(40));
            view.Invalidate();
        }

        void OnAnyChanged(object sender, EventArgs e) { Changed(); }

        // 바탕화면에 적용: 지금 꾸미기로 설정을 저장하고 바탕화면에 바로 반영 (창은 그대로)
        void ApplyNow()
        {
            if (ApplyHandler == null) return;
            Cursor = Cursors.WaitCursor;
            try
            {
                OverlaySpec o = Read();
                if (ApplyHandler(o))
                {
                    infoLabel.Text = DateTime.Now.ToString("HH:mm:ss") + " 바탕화면에 적용했어요. '비쳐 보기'를 켜고 마우스를 창 밖으로 빼면 실제 모습이 보여요.";
                    infoLabel.ForeColor = Theme.Good;
                }
            }
            catch (Exception ex) { infoLabel.Text = "적용하지 못했어요: " + ex.Message; infoLabel.ForeColor = Theme.Bad; }
            finally { Cursor = Cursors.Default; }
        }

        Control Host { get { return host ?? this; } }

        TabPage Page(string text)
        {
            TabPage p = new TabPage(text);
            p.UseVisualStyleBackColor = true;
            p.AutoScroll = true;
            leftTabs.TabPages.Add(p);
            return p;
        }

        Label Lbl(string text, int x, int y, int w)
        {
            Label l = new Label();
            l.Text = text; l.Location = new Point(x, y); l.Size = new Size(w, 20);
            Host.Controls.Add(l);
            return l;
        }

        void Check(CheckBox c, string text, int x, int y, int w)
        {
            c.Text = text; c.Location = new Point(x, y); c.Size = new Size(w, 24);
            c.CheckedChanged += OnAnyChanged;
            Host.Controls.Add(c);
        }

        void Combo(ComboBox c, string[] items, int x, int y, int w)
        {
            c.DropDownStyle = ComboBoxStyle.DropDownList;
            c.Items.AddRange(items);
            c.Location = new Point(x, y); c.Size = new Size(w, 23);
            c.SelectedIndexChanged += OnAnyChanged;
            Host.Controls.Add(c);
        }

        Button Btn(string text, int x, int y, int w, EventHandler click)
        {
            Button b = new Button();
            b.Text = text; b.Location = new Point(x, y); b.Size = new Size(w, 27);
            if (click != null) b.Click += click;
            Host.Controls.Add(b);
            return b;
        }

        void SizeNum(NumericUpDown n, int x, int y)
        {
            n.Minimum = 30; n.Maximum = 400; n.Increment = 5;
            n.Location = new Point(x, y); n.Size = new Size(62, 23);
            n.ValueChanged += OnAnyChanged;
            Host.Controls.Add(n);
        }

        void OpenFolder(string dir)
        {
            try { Directory.CreateDirectory(dir); System.Diagnostics.Process.Start("explorer.exe", "\"" + dir + "\""); }
            catch (Exception ex) { MessageBox.Show(this, "폴더를 열지 못했어요: " + ex.Message, Text); }
        }

        void OpenFile(string path)
        {
            try { System.Diagnostics.Process.Start("notepad.exe", "\"" + path + "\""); }
            catch (Exception ex) { MessageBox.Show(this, "파일을 열지 못했어요: " + ex.Message, Text); }
        }

        void OpenUrl(string url)
        {
            try { System.Diagnostics.Process.Start(url); }
            catch (Exception ex) { MessageBox.Show(this, "브라우저를 열지 못했어요: " + ex.Message + "\n" + url, Text); }
        }

        static string At(string[] values, ComboBox c) { return values[Math.Max(0, Math.Min(values.Length - 1, c.SelectedIndex))]; }

        OverlaySpec Read()
        {
            OverlaySpec o = new OverlaySpec();
            o.Clock = clockCheck.Checked; o.ClockDate = dateCheck.Checked; o.ClockPos = At(OverlaySpec.PosValues, clockPos);
            o.ClockX = clockX; o.ClockY = clockY; o.ClockFont = FontOf(clockFont);
            o.ClockSize = (int)clockSizeNum.Value;
            o.ClockHour = At(OverlaySpec.HourValues, hourCombo); o.DateFormat = At(OverlaySpec.DateValues, dateCombo);
            o.ClockStyle = clockLookUi.StyleValue; o.ClockColor1 = clockLookUi.C1; o.ClockColor2 = clockLookUi.C2; o.ClockEdge = clockLookUi.EdgeHex;
            o.ClockGlow = clockLookUi.Glow.Checked; o.ClockGlowColor = clockLookUi.GlowHex; o.ClockEffect = clockLookUi.EffectValue;
            o.ClockOpacity = clockLookUi.OpacityValue;
            StoreCurrent();
            o.Quotes = new List<QuoteItem>();
            foreach (QuoteItem qi in items) o.Quotes.Add(qi.Clone());
            StoreDeco();
            o.Decos = new List<DecoItem>();
            foreach (DecoItem di in decoItems) o.Decos.Add(di.Clone());
            o.Normalize();
            return o;
        }

        void UpdateEnabled()
        {
            bool c = clockCheck.Checked, q = quoteCheck.Checked;
            dateCheck.Enabled = clockPos.Enabled = clockFont.Enabled = clockXNum.Enabled = clockYNum.Enabled = clockSizeNum.Enabled = hourCombo.Enabled = c;
            dateCombo.Enabled = c && dateCheck.Checked;
            quoteXNum.Enabled = quoteYNum.Enabled = quoteSizeNum.Enabled = quoteWidthNum.Enabled = shapeCombo.Enabled = quoteAngleNum.Enabled = sameLookCheck.Enabled = quoteEmoji.Enabled = tintGlowCheck.Enabled = q;
            string sh = ShapeValue();
            quoteWidthNum.Enabled = q && (sh == "Straight" || sh == "Tilt");   // 곡선 글귀는 한 줄
            if (clockLookUi != null) clockLookUi.SetEnabled(c, c);
            if (quoteLookUi != null) quoteLookUi.SetEnabled(q, q && !sameLookCheck.Checked);   // 투명도는 '시계와 같은 스타일'이어도 따로
        }

        void Changed()
        {
            if (loading) return;
            decoStale = true;
            // 모양 숫자 칸: 기울이기 각도 / 부채꼴 휘기를 따로 기억
            string sh = ShapeValue();
            if (quoteAngleNum.Visible)
            {
                if (shapeNumLabel.Text == "각도" && sh == "Tilt") quoteAngle = (int)quoteAngleNum.Value;
                if (shapeNumLabel.Text == "휘기" && sh == "Arc") quoteBend = (int)quoteAngleNum.Value;
            }
            ShowShapeNumber();
            UpdateEnabled();
            // 목록에서 '직접'을 고르면 지금 보이는 자리에서 시작
            string cp = At(OverlaySpec.PosValues, clockPos), qp = At(OverlaySpec.PosValues, quotePos);
            if (layer != null && cp == "Custom" && lastClockPos != "Custom" && !layer.ClockBox.IsEmpty) SetFrac(true, layer.ClockBox);
            if (layer != null && qp == "Custom" && lastQuotePos != "Custom" && !QuoteBoxAt(cur).IsEmpty) SetFrac(false, QuoteBoxAt(cur));
            lastClockPos = cp; lastQuotePos = qp;
            if (quoteSlot.Items.Count > cur && (quoteSlot.Items[cur] as string) != SlotName(cur)) FillQuoteSlots();   // 보이기를 켜고 끄면 칸 이름도
            if (decoCur >= 0 && decoSlot.Items.Count > decoCur && (decoSlot.Items[decoCur] as string) != DecoSlotName(decoCur)) FillDecoSlots();
            // 장식만 바뀌었으면 장식만 바꿈 (글귀·시계는 그대로 → 바로 바뀌고 글귀가 다시 나타나지 않음)
            OverlaySpec now = Read();
            if (layer != null && builtKey != null && NonDecoKey(now) == builtKey)
            {
                try { layer.UpdateDecos(now.Decos, OverlayLayer.Now); RenderFrame(); return; }
                catch (Exception) { }
            }
            Rebuild(false);
        }

        protected override void OnShown(EventArgs e)
        {
            base.OnShown(e);
            UpdateInfo();
        }

        protected override void OnFormClosed(FormClosedEventArgs e)
        {
            SaveState();
            decoTimer.Stop();
            decoTimer.Dispose();
            if (decoBmp != null) { decoBmp.Dispose(); decoBmp = null; }
            anim.Stop();
            anim.Dispose();
            rebuildSoon.Stop();
            rebuildSoon.Dispose();
            if (frame != null) { frame.Dispose(); frame = null; }
            if (backdrop != null) backdrop.Dispose();
            foreach (Font f in fontCache.Values) if (f != Font) f.Dispose();
            fontCache.Clear();
            base.OnFormClosed(e);
        }
    }
}
