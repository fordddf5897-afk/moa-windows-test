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
    // 설정 창
    // ------------------------------------------------------------------
    // (바탕·불러오기·저장·공용 도우미. 탭마다: Settings*Tab.cs, 미리보기: SettingsPreview.cs)
    public partial class SettingsForm : ThemedForm
    {
        public Action<AppConfig> SaveHandler;

        public Action<AppConfig> ApplyNowHandler;

        public bool StartDirty;

        static readonly string[] OrientValues = { "Auto", "Any", "Landscape", "Portrait" };

        static readonly string[] OrientLabels = { "모니터 방향에 맞춤", "방향 상관없이", "가로 사진만", "세로 사진만" };

        static readonly string[] OrderValues = { "Random", "Sequential" };

        static readonly string[] OrderLabels = { "무작위", "파일 이름순" };

        static readonly string[] LayoutValues = { "Single", "Mix", "Always" };

        static readonly string[] LayoutLabelsWide = { "한 장씩", "세로 사진이 나오면 여러 장 나란히", "항상 세로 사진 여러 장 나란히" };

        static readonly string[] LayoutLabelsTall = { "한 장씩", "가로 사진이 나오면 여러 장 위아래로", "항상 가로 사진 여러 장 위아래로" };

        static readonly int[] CountValues = { 0, 2, 3, 4, 5 };

        static readonly string[] CountLabels = { "자동", "2장", "3장", "4장", "5장" };

        static readonly string[] FocusNames = { "TopLeft", "Top", "TopRight", "Left", "Center", "Right", "BottomLeft", "Bottom", "BottomRight" };

        static readonly string[] FocusGlyphs = { "↖", "↑", "↗", "←", "●", "→", "↙", "↓", "↘" };

        static readonly string[] UnitLabels = { "초", "분", "시간" };

        static readonly int[] UnitSeconds = { 1, 60, 3600 };

        readonly AppConfig cfg;

        readonly Random rng = new Random();

        MonitorSetting cur;

        bool loading, dirty, textIsUrl, probing;

        string previewPath, sampleKey, filesFolder;

        List<string> files = new List<string>();

        Bitmap previewImg;

        List<Bitmap> tileImgs = new List<Bitmap>();

        PreviewMotion motion;          // 미리보기 영상 재생

        MonitorLayoutView layoutView;

        Label layoutLabel;

        CheckBox sameForAll;

        TabControl tabs;

        Label groupTitle, prefsLabel;

        Button moreBtn;

        Panel photoMore;

        static bool showMore;          // '자세히' 펼침 (창을 다시 열어도 그대로)

        CheckBox bangjuCheck, gpuCheck, gpuVideoCheck, gameOneCheck, resumeCheck, holdCheck;

        RadioButton srcFolder, srcUrl, fitCrop, fitFit, bgBlur, bgColor;

        TextBox folderBox;

        Button browseBtn, colorBtn, anotherBtn, applyBtn, saveBtn, closeBtn, effectPreviewBtn;

        ComboBox orientCombo, orderCombo, multiCombo, countCombo, unitCombo, effectCombo, dirCombo, flowCombo;

        Label flowLabel, flowHint;

        internal static readonly string[] FlowValues = { "Off", "Right", "Left" };

        internal static readonly string[] FlowLabels = { "모니터마다 따로", "이어서 흐르기 → (왼쪽부터)", "이어서 흐르기 ← (오른쪽부터)" };

        NumericUpDown effectSec;

        Label listLabel, listSummary, gifLabel;

        Button listBtn;

        CheckBox gifCheck, soundCheck;

        ComboBox tileFxCombo;

        Label tileFxLabel, tileFxHint, videoLabel;

        Button clipBtn, specBtn, overlayBtn;

        Label overlaySummary;

        internal static readonly string[] TileFxValues = { "Whole", "Together", "Cascade", "Random" };

        internal static readonly string[] TileFxLabels = { "화면 전체 하나", "칸마다 동시에", "칸마다 차례로", "무작위 (셋 중)" };

        Label effectSecLabel, effectSecUnit;

        static readonly string[] EffectValues = TransitionFx.Values;

        static readonly string[] EffectLabels = TransitionFx.Labels;

        NumericUpDown gapNum, interval;

        RadioButton[] focusBtns = new RadioButton[9];

        Label folderLabel, orientLabel, orderLabel, focusLabel, focusNote, bgLabel, multiLabel, countLabel, gapLabel, gapUnit;

        Label previewHint, status;

        FocusPreview preview;

        CheckBox autoStart, alignCheck;

        public SettingsForm(AppConfig config)
        {
            cfg = config;
            if (cfg.Monitors.Count == 0)
            {
                MonitorSetting m = MonitorSetting.CreateDefault();
                m.Name = "1번 모니터";
                cfg.Monitors.Add(m);
            }
            BuildUi();

            loading = true;
            sameForAll.Checked = cfg.SameForAll;
            flowCombo.SelectedIndex = Math.Max(0, Array.IndexOf(FlowValues, cfg.Flow));
            LoadInterval(cfg.IntervalSeconds);
            autoStart.Checked = cfg.AutoStart;
            alignCheck.Checked = cfg.AlignToClock;
            bangjuCheck.Checked = cfg.UseBangju;
            gpuCheck.Checked = cfg.UseGpu;
            gpuVideoCheck.Checked = cfg.UseGpuVideo;
            gpuVideoCheck.Enabled = cfg.UseGpu;
            gameOneCheck.Checked = cfg.GameOneMonitor;
            resumeCheck.Checked = cfg.ResumeOnStart;
            holdCheck.Checked = cfg.ResumeHold;
            holdCheck.Enabled = cfg.ResumeOnStart;
            loading = false;
            UpdateMore();
            UpdatePrefsLabel();

            layoutView.Monitors = cfg.Monitors;
            layoutView.AllSelected = cfg.SameForAll;
            // 마지막에 고치던 모니터·탭부터
            int start = 0;
            string lastMon = Engine.GetText("SettingsMonitor");
            for (int i = 0; i < cfg.Monitors.Count; i++) if (lastMon.Length > 0 && cfg.Monitors[i].Id == lastMon) start = i;
            SelectMonitor(start);
            // 6.9.0: 마지막 탭은 이름으로 기억 (탭 수가 바뀌어서. 예전 번호는 버림)
            string lastTab = Engine.GetText("SettingsPage");
            foreach (TabPage p in tabs.TabPages) if (lastTab.Length > 0 && p.Text == lastTab) tabs.SelectedTab = p;
            FormClosed += delegate
            {
                try
                {
                    if (cur != null) Engine.SetText("SettingsMonitor", cur.Id ?? "");
                    if (tabs.SelectedTab != null) Engine.SetText("SettingsPage", tabs.SelectedTab.Text);
                }
                catch (Exception) { }
            };
        }

        // ---------------- 화면 구성 ----------------
        void BuildUi()
        {
            SuspendLayout();
            AutoScaleDimensions = new SizeF(96F, 96F);
            AutoScaleMode = AutoScaleMode.Dpi;
            Font = new Font("Malgun Gothic", 9F);
            Text = "바탕화면 자동 변경기 - 설정";
            ClientSize = new Size(880, 900);
            FormBorderStyle = FormBorderStyle.FixedSingle;
            MaximizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            try { Icon = AppIcon.CreateIcon(32); } catch (Exception) { }

            layoutLabel = AddLabel(this, "모니터 - 클릭해서 선택하세요", 12, 8, 500);
            layoutView = new MonitorLayoutView();
            layoutView.Name = "layoutView";
            layoutView.Location = new Point(12, 30);
            layoutView.Size = new Size(500, 110);
            layoutView.SelectionChanged += delegate { SelectMonitor(layoutView.SelectedIndex); };
            Controls.Add(layoutView);

            sameForAll = new CheckBox();
            sameForAll.Name = "sameForAll";
            sameForAll.Text = "모든 모니터에 같은 설정 사용";
            sameForAll.Location = new Point(14, 145);
            sameForAll.Size = new Size(210, 24);
            sameForAll.CheckedChanged += OnSameForAllChanged;
            Controls.Add(sameForAll);
            // 6.9.1: '여러 모니터'(이어서 흐르기)는 꾸미기 탭 전환 효과 밑으로 (SettingsFxTab.cs)

            groupTitle = AddLabel(this, "", 12, 172, 500);
            groupTitle.Font = new Font(Font, FontStyle.Bold);
            tabs = new ModernTabs();
            tabs.Name = "tabs";
            tabs.Location = new Point(12, 196);
            tabs.Size = new Size(500, 650);   // 6.9.1: 아래 '바꾸는 간격' 줄이 '화면 설정' 탭으로 가서 탭이 커짐
            Controls.Add(tabs);
            // 6.9.0: 탭 합치기 — 사진 + 움직이는 바탕 = '화면 설정', 꾸미기 + 전환 효과 = '꾸미기'
            TabPage pScreen = AddTab("화면 설정"), pDeco = AddTab("꾸미기"), pApp = AddTab("일반"), pProf = AddTab("프로필");
            pScreen.ToolTipText = "사진 출처·표시 방식·움직이는 GIF·영상·이 모니터의 바꾸는 간격";
            pDeco.ToolTipText = "시계·글귀·장식, 전환 효과";
            pApp.ToolTipText = "모든 모니터에 같이 쓰는 것";
            pProf.ToolTipText = "설정 전체를 이름 붙여 저장·바꾸기, 요일·시각마다 바꾸기";

            // 탭마다 따로 (SettingsPhotoTab.cs + SettingsMotionTab.cs · SettingsDecoTab.cs + SettingsFxTab.cs · SettingsAppTab.cs)
            BuildPhotoTab(pScreen);
            BuildDecoTab(pDeco);
            BuildAppTab(pApp);
            BuildProfileTab(pProf);   // 6.8.3 (SettingsProfileTab.cs)

            AddLabel(this, "미리보기", 530, 8, 120);
            // 오른쪽 위: 비쳐 보기 · 화면 밝기 (방주 정리기와 같은 작은 그림 버튼)
            SeeThrough.MakeButton(this, 656, 3, 120, 25);
            ThemeButtons tb = new ThemeButtons();
            tb.Location = new Point(782, 3); tb.Size = new Size(84, 25);
            Controls.Add(tb);
            preview = new FocusPreview();
            preview.Name = "preview";
            preview.Location = new Point(530, 30);
            preview.Size = new Size(338, 504);
            preview.FocusPicked += OnPreviewPicked;
            Controls.Add(preview);
            motion = new PreviewMotion();
            motion.Changed += delegate { preview.FramesChanged(); };
            motion.Resting = delegate { return PreviewRest.Now(this, true); };   // 6.10.1
            previewHint = AddLabel(this, "", 530, 540, 338, 70);
            previewHint.TextAlign = ContentAlignment.TopLeft;
            previewHint.ForeColor = Color.FromArgb(90, 90, 90);
            anotherBtn = AddButton(this, "다른 사진으로 보기", 530, 614, 150, 28);
            anotherBtn.Click += delegate { RefreshPreview(true); };

            // 6.9.1: '바꾸는 간격'·'정각에 맞추기'는 '화면 설정' 탭 맨 위 (SettingsMotionTab.cs), '로그인할 때 자동 실행'은 '일반' 탭

            // 6.9.0: 기록 파일 열기 (어느 탭에서나). 6.9.1: 설정 폴더도 옆에 (일반 탭에서 옮김)
            Button logBtn = AddButton(this, "기록 보기", 14, 854, 92, 32);
            logBtn.Name = "logBtn";
            logBtn.Click += delegate { OpenText(AppInfo.LogPath); };
            Button dirBtn = AddButton(this, "설정 폴더", 110, 854, 92, 32);
            dirBtn.Name = "dirBtn";
            dirBtn.Click += delegate { OpenFolder(AppInfo.Dir); };
            status = AddLabel(this, "", 210, 848, 252, 46);
            status.ForeColor = Color.FromArgb(0, 120, 60);
            applyBtn = AddButton(this, "저장하고 지금 바꾸기", 470, 854, 176, 32);
            applyBtn.Click += delegate { if (DoSave()) { if (RunHandler(ApplyNowHandler)) SetStatus("저장했어요. 곧 바탕화면이 바뀌어요."); } };
            saveBtn = AddButton(this, "저장", 654, 854, 104, 32);
            Theme.Primary(saveBtn);
            saveBtn.Click += delegate { DoSave(); };
            closeBtn = AddButton(this, "닫기", 766, 854, 104, 32);
            closeBtn.Click += delegate { Close(); };
            AcceptButton = saveBtn;

            ResumeLayout(false);
            PerformLayout();
        }

        Label AddLabel(Control parent, string text, int x, int y, int w) { return AddLabel(parent, text, x, y, w, 22); }

        TabPage AddTab(string text)
        {
            TabPage p = new TabPage(text);
            p.UseVisualStyleBackColor = true;
            p.AutoScroll = true;
            tabs.TabPages.Add(p);
            return p;
        }

        Label AddLabel(Control parent, string text, int x, int y, int w, int h)
        {
            Label l = new Label();
            l.Text = text;
            l.Location = new Point(x, y);
            l.Size = new Size(w, h);
            l.TextAlign = ContentAlignment.MiddleLeft;
            l.UseMnemonic = false;   // 사진 이름의 & 가 그대로 보이게 (6.9.9)
            parent.Controls.Add(l);
            return l;
        }

        Panel AddPanel(Control parent, int x, int y, int w, int h)
        {
            Panel p = new Panel();
            p.Location = new Point(x, y);
            p.Size = new Size(w, h);
            parent.Controls.Add(p);
            return p;
        }

        RadioButton AddRadio(Control parent, string name, string text, int x, int y, int w)
        {
            RadioButton r = new RadioButton();
            r.Name = name;
            r.Text = text;
            r.Location = new Point(x, y);
            r.Size = new Size(w, 22);
            r.CheckedChanged += OnEdited;
            parent.Controls.Add(r);
            return r;
        }

        Button AddButton(Control parent, string text, int x, int y, int w, int h)
        {
            Button b = new Button();
            b.Text = text;
            b.Location = new Point(x, y);
            b.Size = new Size(w, h);
            b.UseVisualStyleBackColor = true;
            parent.Controls.Add(b);
            return b;
        }

        ComboBox AddCombo(Control parent, string name, string[] items, int x, int y, int w)
        {
            ComboBox c = new ComboBox();
            c.Name = name;
            c.DropDownStyle = ComboBoxStyle.DropDownList;
            c.Items.AddRange(items);
            c.Location = new Point(x, y);
            c.Size = new Size(w, 23);
            c.SelectedIndexChanged += OnEdited;
            parent.Controls.Add(c);
            return c;
        }

        // ---------------- 모니터 선택 / 값 채우기 ----------------
        public void SelectMonitor(int index)
        {
            if (index < 0 || index >= cfg.Monitors.Count) index = 0;
            if (cur != null && !loading) ReadControls();
            cur = cfg.Monitors[index];
            layoutView.SelectedIndex = index;
            layoutView.Invalidate();
            LoadControls();
            RefreshPreview(true);
        }

        bool CurIsWide { get { return cur.Width >= cur.Height; } }

        void LoadControls()
        {
            loading = true;
            groupTitle.Text = cfg.SameForAll && cfg.Monitors.Count > 1
                ? "모든 모니터 (" + cfg.Monitors.Count + "대) 설정"
                : cur.Name + " 설정";
            srcUrl.Checked = cur.Source == "Url";
            srcFolder.Checked = !srcUrl.Checked;
            LoadSourceText();
            orientCombo.SelectedIndex = Math.Max(0, Array.IndexOf(OrientValues, cur.Orientation));
            orderCombo.SelectedIndex = Math.Max(0, Array.IndexOf(OrderValues, cur.Order));

            string[] labels = CurIsWide ? LayoutLabelsWide : LayoutLabelsTall;
            for (int i = 0; i < labels.Length; i++) multiCombo.Items[i] = labels[i];
            multiCombo.SelectedIndex = Math.Max(0, Array.IndexOf(LayoutValues, cur.Layout));
            countCombo.SelectedIndex = Math.Max(0, Array.IndexOf(CountValues, cur.TileCount));
            gapNum.Value = Math.Max(0, Math.Min(200, cur.TileGap));

            fitFit.Checked = cur.Fit == "Fit";
            fitCrop.Checked = !fitFit.Checked;
            effectCombo.SelectedIndex = Math.Max(0, Array.IndexOf(EffectValues, cur.Transition));
            FillDirCombo(cur.Transition, cur.Direction);
            effectSec.Value = Math.Max(0.2M, Math.Min(5M, cur.TransitionMs / 1000M));
            gifCheck.Checked = cur.AnimateGif;
            soundCheck.Checked = cur.VideoSound;
            overlaySummary.Text = cur.Overlay.Describe();
            tileFxCombo.SelectedIndex = Math.Max(0, Array.IndexOf(TileFxValues, cur.TileFx));
            LoadOwnInterval();   // 6.9.0
            UpdateListSummary();
            int fi = FocusPresetIndex(cur.Focus);
            for (int i = 0; i < 9; i++) focusBtns[i].Checked = i == fi;
            Color c;
            bool solid = TryHex(cur.Background, out c);
            bgColor.Checked = solid;
            bgBlur.Checked = !solid;
            colorBtn.BackColor = solid ? c : Color.Black;
            loading = false;
            UpdateEnabled();
            UpdateFocusNote();
        }

        void ReadControls()
        {
            string text = folderBox.Text.Trim().Trim(new char[] { '"' });
            if (textIsUrl) cur.Url = text; else cur.Folder = text;   // 글상자에 지금 들어 있는 쪽에 저장
            cur.Source = srcUrl.Checked ? "Url" : "Folder";
            cur.Orientation = OrientValues[Math.Max(0, orientCombo.SelectedIndex)];
            cur.Order = OrderValues[Math.Max(0, orderCombo.SelectedIndex)];
            cur.Layout = LayoutValues[Math.Max(0, multiCombo.SelectedIndex)];
            cur.TileCount = CountValues[Math.Max(0, countCombo.SelectedIndex)];
            cur.TileGap = (int)gapNum.Value;
            cur.Fit = fitFit.Checked ? "Fit" : "Crop";
            cur.Background = bgColor.Checked ? ToHex(colorBtn.BackColor) : "Blur";
            cur.Transition = EffectValues[Math.Max(0, effectCombo.SelectedIndex)];
            cur.Direction = dirValues[Math.Max(0, Math.Min(dirValues.Length - 1, dirCombo.SelectedIndex))];
            cur.TransitionMs = (int)(effectSec.Value * 1000);
            cur.AnimateGif = gifCheck.Checked;
            cur.VideoSound = soundCheck.Checked;
            cur.TileFx = TileFxValues[Math.Max(0, tileFxCombo.SelectedIndex)];
            cur.OwnInterval = ReadOwnInterval();   // 6.9.0
            // Focus, 효과 목록은 버튼/미리보기 클릭에서 바로 바꿉니다.
        }

        void SyncShared()
        {
            if (!cfg.SameForAll) return;
            foreach (MonitorSetting m in cfg.Monitors)
                if (m != cur) m.CopySettingsFrom(cur);
        }

        void UpdateEnabled()
        {
            bool folder = true;   // 내 폴더, 인터넷 주소 모두 사진 여러 장을 고를 수 있음
            bool single = multiCombo.SelectedIndex <= 0;
            folderLabel.Text = srcUrl.Checked ? "주소" : "폴더";
            browseBtn.Text = probing ? "확인 중..." : (srcUrl.Checked ? "주소 확인" : "찾아보기...");
            browseBtn.Enabled = !probing;
            orderLabel.Enabled = orderCombo.Enabled = folder;
            multiLabel.Enabled = multiCombo.Enabled = folder;
            orientLabel.Enabled = orientCombo.Enabled = folder && single;   // 여러 장 모드는 방향을 스스로 정함
            countLabel.Enabled = countCombo.Enabled = gapLabel.Enabled = gapNum.Enabled = gapUnit.Enabled = folder && !single;
            bool crop = fitCrop.Checked;
            bool tiles = folder && !single;
            focusLabel.Enabled = focusNote.Enabled = crop || tiles;
            foreach (RadioButton b in focusBtns) b.Enabled = crop || tiles;
            bgLabel.Enabled = bgBlur.Enabled = bgColor.Enabled = !crop || tiles;
            colorBtn.Enabled = (!crop || tiles) && bgColor.Checked;
            effectSecLabel.Enabled = effectSec.Enabled = effectSecUnit.Enabled = effectPreviewBtn.Enabled = effectCombo.SelectedIndex > 0;
            dirCombo.Enabled = effectCombo.SelectedIndex > 0 && TransitionFx.UsesDirection(EffectValues[effectCombo.SelectedIndex]);
            bool random = EffectValues[Math.Max(0, effectCombo.SelectedIndex)] == "Random";
            listLabel.Enabled = listSummary.Enabled = listBtn.Enabled = random;
            gifLabel.Enabled = gifCheck.Enabled = folder;
            tileFxLabel.Enabled = tileFxCombo.Enabled = tileFxHint.Enabled = effectCombo.SelectedIndex > 0 && !single;
            videoLabel.Enabled = soundCheck.Enabled = gifCheck.Checked;
            sameForAll.Visible = cfg.Monitors.Count > 1;
            flowLabel.Visible = flowCombo.Visible = flowHint.Visible = cfg.Monitors.Count > 1;
            layoutLabel.Text = cfg.Monitors.Count > 1
                ? (cfg.SameForAll ? "모니터 (모두 같은 설정)" : "모니터 - 클릭해서 선택하세요")
                : "모니터";
            UpdateOwnEnabled();   // 6.9.0
        }

        // ---------------- 전환 효과 목록 ----------------
        string[] dirValues = { "Auto" };

        string[] dirLabels = { "자동" };

        // ---------------- 이벤트 ----------------
        void OnEdited(object sender, EventArgs e)
        {
            if (loading || cur == null) return;
            RadioButton rb = sender as RadioButton;
            if (rb != null && !rb.Checked) return;   // 라디오 버튼은 켜진 쪽에서만 처리
            if (sender == effectCombo)
            {
                // 효과가 바뀌면 방향 목록도 그 효과에 맞게 (고른 방향이 없으면 자동)
                string keep = dirValues[Math.Max(0, Math.Min(dirValues.Length - 1, dirCombo.SelectedIndex))];
                loading = true;
                try { FillDirCombo(EffectValues[Math.Max(0, effectCombo.SelectedIndex)], keep); }
                finally { loading = false; }
            }
            ReadControls();
            if (sender == srcFolder || sender == srcUrl) LoadSourceText();
            SyncShared();
            MarkDirty();
            UpdateEnabled();
            UpdateFocusNote();
            if (sender == folderBox || sender == effectCombo || sender == dirCombo || sender == effectSec ||
                sender == tileFxCombo || sender == soundCheck ||
                sender == ownCheck || sender == ownNum || sender == ownUnit) return;   // 미리보기와 상관없음 / 폴더는 입력을 마치면 갱신
            bool newSample = sender == srcFolder || sender == srcUrl || sender == orientCombo;
            RefreshPreview(newSample);
        }

        void OnSameForAllChanged(object sender, EventArgs e)
        {
            if (loading) return;
            if (cur != null) ReadControls();
            cfg.SameForAll = sameForAll.Checked;
            SyncShared();
            layoutView.AllSelected = cfg.SameForAll;
            layoutView.Invalidate();
            MarkDirty();
            LoadControls();
            RefreshPreview(false);
        }

        void LoadInterval(int seconds)
        {
            int unit = seconds % 3600 == 0 ? 2 : (seconds % 60 == 0 ? 1 : 0);
            bool was = loading;
            loading = true;
            unitCombo.SelectedIndex = unit;
            ApplyUnitLimits();
            interval.Value = Math.Max(interval.Minimum, Math.Min(interval.Maximum, seconds / UnitSeconds[unit]));
            loading = was;
        }

        void ApplyUnitLimits()
        {
            int u = Math.Max(0, unitCombo.SelectedIndex);
            decimal max = u == 0 ? 3600 : (u == 1 ? 10080 : 168);
            decimal min = u == 0 ? 30 : 1;   // 가장 짧은 간격 30초
            interval.Maximum = max;
            if (interval.Value < min) interval.Value = min;
            interval.Minimum = min;
        }

        int IntervalSeconds()
        {
            int s = (int)interval.Value * UnitSeconds[Math.Max(0, unitCombo.SelectedIndex)];
            return Math.Max(30, Math.Min(7 * 24 * 3600, s));
        }

        int previewIndex = -1;

        // 이 모니터에서 영상도 쓰는지 (GIF·영상 재생을 켰을 때만 영상을 고름)
        bool UseVideo { get { return cur != null && cur.AnimateGif && Media.Video != null && cur.Source != "Url"; } }

        // 미리보기 사진 고르기·읽기는 따로 (창이 바로 뜨고 안 멈추게). 그사이 다른 것을 고르면 앞의 결과는 버림
        int sampleGen;
        // 6.9.4: 창이 뜨기 전에 다 읽힌 미리보기는 맡아 뒀다가 창이 만들어지면 넘김 (예전엔 버려서 "불러오는 중..."으로 남을 수 있었음)
        readonly object sampleLock = new object();
        bool sampleReady, sampleClosed;
        SampleJob sampleKept;
        int sampleKeptGen;

        bool sampleLoading;

        // ---------------- 저장 ----------------
        void MarkDirty()
        {
            dirty = true;
            status.Text = "";
        }

        void SetStatus(string text)
        {
            SetStatus(text, true);
        }

        // 저장 처리 중에 생긴 안내 (저장이 끝난 뒤 한 번 보여 줌)
        string pendingNote;

        public void ShowNote(string text) { pendingNote = text; }

        void SetStatus(string text, bool ok)
        {
            status.ForeColor = ok ? Theme.Good : Theme.Bad;
            status.Text = (ok ? "✓ " : "✗ ") + text;
        }

        bool DoSave()
        {
            if (cur != null) ReadControls();
            SyncShared();
            cfg.IntervalSeconds = IntervalSeconds();
            cfg.AutoStart = autoStart.Checked;
            cfg.AlignToClock = alignCheck.Checked;
            cfg.SameForAll = sameForAll.Checked;   // 모니터가 하나면 칸은 안 보이고 저장돼 있던 값 그대로 (6.9.7)
            pendingNote = null;
            if (!RunHandler(SaveHandler)) return false;
            dirty = false;
            SetStatus("저장했어요.");
            if (!string.IsNullOrEmpty(pendingNote))
            {
                MessageBox.Show(this, pendingNote, Text, MessageBoxButtons.OK, MessageBoxIcon.Information);
                pendingNote = null;
            }
            return true;
        }

        bool RunHandler(Action<AppConfig> handler)
        {
            if (handler == null) return true;
            Cursor = Cursors.WaitCursor;
            try
            {
                handler(cfg);
                return true;
            }
            catch (Exception ex)
            {
                Exception inner = ex;
                while (inner.InnerException != null) inner = inner.InnerException;
                Log.Write("설정 창 작업 실패: " + inner.GetType().Name + " - " + inner.Message + " @ " + (inner.StackTrace ?? "").Trim().Split('\n')[0]);
                MessageBox.Show(this, "문제가 생겼어요.\n\n" + inner.Message, Text, MessageBoxButtons.OK, MessageBoxIcon.Error);
                return false;
            }
            finally { Cursor = Cursors.Default; }
        }

        protected override void OnShown(EventArgs e)
        {
            base.OnShown(e);
            if (StartDirty) dirty = true;
            // 트레이에서 열었을 때 다른 창 뒤에 숨지 않도록
            TopMost = true;
            TopMost = false;
            Activate();
        }

        protected override bool ProcessCmdKey(ref Message msg, Keys keyData)
        {
            if (keyData == Keys.Escape) { Close(); return true; }   // Esc 로 닫기 (바꾼 게 있으면 물어봄)
            return base.ProcessCmdKey(ref msg, keyData);
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            if (dirty && e.CloseReason == CloseReason.UserClosing)
            {
                DialogResult r = MessageBox.Show(this, "바꾼 설정을 저장할까요?", Text,
                                                 MessageBoxButtons.YesNoCancel, MessageBoxIcon.Question);
                if (r == DialogResult.Cancel || (r == DialogResult.Yes && !DoSave())) { e.Cancel = true; return; }
            }
            base.OnFormClosing(e);
        }

        protected override void OnFormClosed(FormClosedEventArgs e)
        {
            CloseSample();
            DropEffect();
            if (motion != null) { motion.Dispose(); motion = null; }
            preview.Image = null;
            preview.Tiles = null;
            if (previewImg != null) { previewImg.Dispose(); previewImg = null; }
            foreach (Bitmap b in tileImgs) b.Dispose();
            tileImgs.Clear();
            base.OnFormClosed(e);
        }

        static bool TryHex(string s, out Color c)
        {
            c = Color.Black;
            if (string.IsNullOrEmpty(s) || s.Length != 7 || s[0] != '#') return false;
            try { c = ColorTranslator.FromHtml(s); return true; } catch (Exception) { return false; }
        }

        static string ToHex(Color c)
        {
            return string.Format("#{0:X2}{1:X2}{2:X2}", c.R, c.G, c.B);
        }
    }
}
