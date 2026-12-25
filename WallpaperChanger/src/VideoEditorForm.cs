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
    // 영상 구간 편집: 재생할 부분(시작~끝, 속도)을 고름. 원본은 그대로, 설정(clips.ini)에만 저장
    // ------------------------------------------------------------------
    public partial class VideoEditorForm : ThemedForm
    {
        readonly ListView videoList = new ListView();   // 6.7.6: 이름·길이·구간·수정한 날 (머리글로 정렬)
        readonly SplitContainer split = new SplitContainer();   // 왼쪽 목록 | 오른쪽 편집 (경계를 끌어 목록 폭 조절)
        readonly Button batchBtn = new Button(), fitBtn = new Button();
        readonly PictureBox view = new PictureBox();
        readonly TrackBar seek = new TrackBar();
        readonly Label timeLabel = new Label(), info = new Label();
        readonly Button playBtn = new Button(), inBtn = new Button(), outBtn = new Button(), addBtn = new Button();
        readonly Button loopBtn = new Button(), delBtn = new Button(), saveBtn = new Button(), closeBtn = new Button(), openBtn = new Button();
        readonly Button splitBtn = new Button(), clearBtn = new Button(), fixBtn = new Button();
        readonly TextBox inBox = new TextBox(), outBox = new TextBox();
        readonly NumericUpDown splitNum = new NumericUpDown();
        readonly ComboBox splitUnit = new ComboBox();
        readonly CheckBox rangeCheck = new CheckBox();
        readonly ComboBox speedCombo = new ComboBox();
        readonly ListBox segList = new ListBox();
        readonly System.Windows.Forms.Timer playTimer = new System.Windows.Forms.Timer();
        readonly System.Windows.Forms.Timer grabTimer = new System.Windows.Forms.Timer();
        static readonly double[] Speeds = { 0.5, 0.75, 1, 1.25, 1.5, 2 };

        readonly List<string> videos = new List<string>();
        readonly Dictionary<string, List<VideoClip>> edits = new Dictionary<string, List<VideoClip>>(StringComparer.OrdinalIgnoreCase);
        readonly HashSet<string> dirty = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        string video;
        double duration, inSec, outSec;
        IVideoFeed feed;
        Stopwatch playClock;
        double playStart, playEnd, playSpeed = 1;
        Bitmap frame;
        int grabSerial;

        // 6.7.6: 왼쪽 목록 (VideoEditorList.cs)
        readonly Dictionary<string, VideoRow> rows = new Dictionary<string, VideoRow>(StringComparer.OrdinalIgnoreCase);
        int sortCol = -1, sortDir;    // sortDir: 0 = 처음 순서, 1 = 오름, -1 = 내림
        volatile bool closing;        // 창을 닫는 중 (뒤에서 길이 읽기 멈춤)
        Thread prober;                // 뒤에서 영상 길이 읽는 일꾼 (하나만)
        bool batchBusy;               // 여러 영상 나누는 중

        public VideoEditorForm(string folder)
        {
            Text = "영상 구간 편집";
            StartPosition = FormStartPosition.CenterParent;
            FormBorderStyle = FormBorderStyle.Sizable;   // 6.7.6: 창 크기를 바꿀 수 있음 (가운데 화면이 커짐)
            MaximizeBox = true; MinimizeBox = false;
            ShowIcon = false;
            AutoScaleMode = AutoScaleMode.Dpi;
            AutoScaleDimensions = new SizeF(96F, 96F);
            Font = new Font("맑은 고딕", 9F);
            ClientSize = new Size(1090, 690);

            // 왼쪽 | 오른쪽 나누기. 왼쪽 폭은 창 크기를 바꿔도 그대로, 경계를 끌면 바뀜
            split.Size = ClientSize;
            split.FixedPanel = FixedPanel.Panel1;
            split.SplitterWidth = 6;
            split.SplitterDistance = 380;
            split.BackColor = Theme.Border;
            split.TabStop = false;
            split.Dock = DockStyle.Fill;
            Controls.Add(split);
            Control left = split.Panel1, right = split.Panel2;
            left.Padding = new Padding(12, 10, 4, 10);

            // 왼쪽: 목록(남는 곳 전부) + 위 제목 + 아래 버튼 (Fill 을 먼저 넣어야 위·아래가 먼저 자리를 잡음)
            videoList.View = View.Details;
            videoList.FullRowSelect = true;
            videoList.HideSelection = false;
            videoList.ShowItemToolTips = true;
            videoList.HeaderStyle = ColumnHeaderStyle.Clickable;
            videoList.Columns.Add("이름", 150);
            videoList.Columns.Add("길이", 58, HorizontalAlignment.Right);
            videoList.Columns.Add("구간", 50, HorizontalAlignment.Right);
            videoList.Columns.Add("수정한 날", 86);
            videoList.Dock = DockStyle.Fill;
            PickRows.Attach(videoList, delegate   // 6.9.8: 드래그로 여러 줄 ('여러 영상 한 번에 나누기')
            {
                // 하나만 골랐을 때 그 영상을 엶 (Ctrl·Shift 로 여러 개 고르는 동안은 지금 영상 그대로)
                if (videoList.SelectedItems.Count == 1) LoadVideo(((VideoRow)videoList.SelectedItems[0].Tag).Path);
            });
            videoList.ColumnClick += delegate (object o, ColumnClickEventArgs ce) { SortBy(ce.Column); };
            videoList.Resize += delegate { FitNameColumn(); };
            left.Controls.Add(videoList);
            Label l = new Label();
            l.Text = "영상" + (string.IsNullOrEmpty(folder) ? "" : " (지금 모니터 폴더)") + " - 머리글을 누르면 정렬";
            l.Dock = DockStyle.Top; l.Height = 24;
            left.Controls.Add(l);
            Panel leftBottom = new Panel();
            leftBottom.Dock = DockStyle.Bottom;
            leftBottom.Size = new Size(left.Width - left.Padding.Horizontal, 82);
            openBtn.Text = "다른 영상 열기..."; openBtn.Location = new Point(0, 8); openBtn.Size = new Size(leftBottom.Width, 30);
            openBtn.Anchor = AnchorStyles.Top | AnchorStyles.Left | AnchorStyles.Right;
            openBtn.Click += OnOpenOther;
            leftBottom.Controls.Add(openBtn);
            batchBtn.Text = "여러 영상 한 번에 나누기...";
            batchBtn.Location = new Point(0, 44); batchBtn.Size = new Size(leftBottom.Width, 30);
            batchBtn.Anchor = AnchorStyles.Top | AnchorStyles.Left | AnchorStyles.Right;
            batchBtn.Click += OnBatchSplit;
            leftBottom.Controls.Add(batchBtn);
            left.Controls.Add(leftBottom);

            // 오른쪽: 예전 자리 그대로 (x 는 왼쪽 칸만큼 뺌). 가운데 화면은 창 크기를 따라 늘고, 오른쪽 버튼 줄은 오른쪽에 붙음
            const AnchorStyles TR = AnchorStyles.Top | AnchorStyles.Right, BR = AnchorStyles.Bottom | AnchorStyles.Right;
            view.Location = new Point(6, 34); view.Size = new Size(360, 560);
            view.BackColor = Color.Black; view.SizeMode = PictureBoxSizeMode.Zoom;
            view.Anchor = AnchorStyles.Top | AnchorStyles.Bottom | AnchorStyles.Left | AnchorStyles.Right;
            right.Controls.Add(view);
            seek.Location = new Point(0, 600); seek.Size = new Size(372, 30);
            seek.TickStyle = TickStyle.None; seek.Minimum = 0; seek.Maximum = 10;
            seek.Scroll += delegate { StopPlay(); ShowTime(); grabTimer.Stop(); grabTimer.Start(); };
            seek.Anchor = AnchorStyles.Bottom | AnchorStyles.Left | AnchorStyles.Right;
            right.Controls.Add(seek);
            timeLabel.Location = new Point(6, 632); timeLabel.Size = new Size(360, 40);
            timeLabel.TextAlign = ContentAlignment.MiddleCenter;
            timeLabel.Anchor = AnchorStyles.Bottom | AnchorStyles.Left | AnchorStyles.Right;
            right.Controls.Add(timeLabel);

            int x = 382;
            playBtn.Text = "▶ 여기서부터 재생"; playBtn.Location = new Point(x, 34); playBtn.Size = new Size(152, 32);
            playBtn.Click += delegate { if (feed != null) StopPlay(); else StartPlay(Pos(), 0, 1); };
            playBtn.Anchor = TR;
            right.Controls.Add(playBtn);
            Label th = new Label(); th.Text = "시간은 직접 써도 돼요 (예: 1:30, 90, 1분30초)";
            th.Location = new Point(x, 72); th.Size = new Size(310, 18); th.ForeColor = Color.FromArgb(110, 110, 110);
            th.Anchor = TR;
            right.Controls.Add(th);
            inBtn.Text = "여기를 시작으로"; inBtn.Location = new Point(x, 92); inBtn.Size = new Size(152, 28);
            inBtn.Click += delegate { inSec = Pos(); if (outSec > 0 && outSec <= inSec + 0.2) outSec = 0; ShowInOut(); };
            inBtn.Anchor = TR;
            right.Controls.Add(inBtn);
            inBox.Location = new Point(x + 160, 94); inBox.Size = new Size(148, 23);
            inBox.KeyDown += delegate (object o, KeyEventArgs ke) { if (ke.KeyCode == Keys.Enter) { ke.SuppressKeyPress = true; TypedTime(true); } };
            inBox.Leave += delegate { TypedTime(true); };
            inBox.Anchor = TR;
            right.Controls.Add(inBox);
            outBtn.Text = "여기를 끝으로"; outBtn.Location = new Point(x, 124); outBtn.Size = new Size(152, 28);
            outBtn.Click += delegate { double p = Pos(); if (p > inSec + 0.2) outSec = p; else MessageBox.Show(this, "끝은 시작보다 뒤여야 해요.", Text); ShowInOut(); };
            outBtn.Anchor = TR;
            right.Controls.Add(outBtn);
            outBox.Location = new Point(x + 160, 126); outBox.Size = new Size(148, 23);
            outBox.KeyDown += delegate (object o, KeyEventArgs ke) { if (ke.KeyCode == Keys.Enter) { ke.SuppressKeyPress = true; TypedTime(false); } };
            outBox.Leave += delegate { TypedTime(false); };
            outBox.Anchor = TR;
            right.Controls.Add(outBox);
            Label sl = new Label(); sl.Text = "속도"; sl.Location = new Point(x, 164); sl.Size = new Size(40, 20);
            sl.Anchor = TR;
            right.Controls.Add(sl);
            speedCombo.DropDownStyle = ComboBoxStyle.DropDownList;
            foreach (double sp in Speeds) speedCombo.Items.Add(sp.ToString("0.##") + "배");
            speedCombo.SelectedIndex = 2;
            speedCombo.Location = new Point(x + 44, 160); speedCombo.Size = new Size(78, 23);
            speedCombo.Anchor = TR;
            right.Controls.Add(speedCombo);
            addBtn.Text = "구간 추가"; addBtn.Location = new Point(x + 128, 158); addBtn.Size = new Size(88, 28);
            addBtn.Click += OnAdd;
            addBtn.Anchor = TR;
            right.Controls.Add(addBtn);
            // 목록에서 고른 구간을 위의 시작·끝·속도로 바꿈 (번호·순서 그대로)
            fixBtn.Text = "구간 고치기"; fixBtn.Location = new Point(x + 220, 158); fixBtn.Size = new Size(88, 28);
            fixBtn.Click += OnFix;
            fixBtn.Enabled = false;
            fixBtn.Anchor = TR;
            right.Controls.Add(fixBtn);

            // 일정한 길이로 한 번에 나누기 (몇 초 / 몇 분마다)
            Label ql = new Label(); ql.Text = "일정하게 나누기"; ql.Location = new Point(x, 200); ql.Size = new Size(150, 20);
            ql.Font = new Font(Font, FontStyle.Bold);
            ql.Anchor = TR;
            right.Controls.Add(ql);
            splitNum.Location = new Point(x, 224); splitNum.Size = new Size(64, 23);
            splitNum.Minimum = 1; splitNum.Maximum = 3600; splitNum.Value = 10;
            splitNum.Anchor = TR;
            right.Controls.Add(splitNum);
            splitUnit.DropDownStyle = ComboBoxStyle.DropDownList;
            splitUnit.Items.AddRange(new object[] { "초마다", "분마다" });
            splitUnit.SelectedIndex = 0;
            splitUnit.Location = new Point(x + 70, 224); splitUnit.Size = new Size(78, 23);
            splitUnit.Anchor = TR;
            right.Controls.Add(splitUnit);
            // 6.7.6: 바꾸는 간격(설정 창의 '바꾸는 간격')만큼씩 나누게 길이 칸을 채움
            fitBtn.Location = new Point(x + 160, 194); fitBtn.Size = new Size(148, 26);
            fitBtn.Click += delegate { FillInterval(); };
            fitBtn.Anchor = TR;
            right.Controls.Add(fitBtn);
            splitBtn.Text = "이 길이로 나누기"; splitBtn.Location = new Point(x + 160, 222); splitBtn.Size = new Size(148, 28);
            splitBtn.Click += OnSplit;
            splitBtn.Anchor = TR;
            right.Controls.Add(splitBtn);
            rangeCheck.Text = "위의 시작~끝 안에서만 나누기 (끄면 영상 전체)";
            rangeCheck.Location = new Point(x, 254); rangeCheck.Size = new Size(310, 22);
            rangeCheck.Anchor = TR;
            right.Controls.Add(rangeCheck);

            Label gl = new Label(); gl.Text = "구간 (구간마다 따로 바탕화면 후보가 돼요)"; gl.Location = new Point(x, 286); gl.Size = new Size(310, 20);
            gl.Anchor = TR;
            right.Controls.Add(gl);
            segList.Location = new Point(x, 308); segList.Size = new Size(308, 214);
            segList.DoubleClick += delegate { PlaySelected(); };
            PickRows.Attach(segList);   // 6.9.8: 드래그로 여러 줄
            segList.SelectedIndexChanged += delegate { OnPickSegment(); };
            DeleteKey.Attach(segList, DeleteQuestion, DeleteSegments);   // 6.9.4
            segList.Anchor = AnchorStyles.Top | AnchorStyles.Bottom | AnchorStyles.Right;
            right.Controls.Add(segList);
            loopBtn.Text = "반복 보기"; loopBtn.Location = new Point(x, 528); loopBtn.Size = new Size(100, 28);
            loopBtn.Click += delegate { PlaySelected(); };
            loopBtn.Anchor = BR;
            right.Controls.Add(loopBtn);
            delBtn.Text = "지우기"; delBtn.Location = new Point(x + 104, 528); delBtn.Size = new Size(100, 28);
            delBtn.Click += OnDelete;
            delBtn.Anchor = BR;
            right.Controls.Add(delBtn);
            clearBtn.Text = "모두 지우기"; clearBtn.Location = new Point(x + 208, 528); clearBtn.Size = new Size(100, 28);
            clearBtn.Click += OnClearAll;
            clearBtn.Anchor = BR;
            right.Controls.Add(clearBtn);
            info.Location = new Point(x, 564); info.Size = new Size(308, 78);
            info.ForeColor = Color.FromArgb(90, 90, 90);
            info.Text = "구간을 선택하고 위 칸을 고친 뒤 '구간 고치기'\n구간이 없으면 영상 전체를 반복해요.\n원본 파일은 바뀌지 않아요.\n'GIF·영상 재생'을 켠 모니터에서 쓰여요.";
            info.Anchor = BR;
            right.Controls.Add(info);
            saveBtn.Text = "저장"; saveBtn.Location = new Point(490, 648); saveBtn.Size = new Size(98, 32);
            Theme.Primary(saveBtn);
            saveBtn.Click += delegate { Save(); };
            saveBtn.Anchor = BR;
            right.Controls.Add(saveBtn);
            closeBtn.Text = "닫기"; closeBtn.Location = new Point(594, 648); closeBtn.Size = new Size(98, 32);
            closeBtn.Click += delegate { Close(); };
            closeBtn.Anchor = BR;
            right.Controls.Add(closeBtn);

            playTimer.Interval = 15;
            playTimer.Tick += OnPlayTick;
            grabTimer.Interval = 140;
            grabTimer.Tick += delegate { grabTimer.Stop(); Grab(Pos()); };

            if (!string.IsNullOrEmpty(folder) && Directory.Exists(folder))
                foreach (string f in Photos.List(folder, 3000, true)) if (Photos.IsVideo(f)) videos.Add(f);
            RefreshVideoList();
            EnableEdit(false);
            // 창이 뜬 뒤에 첫 영상을 엶 (장면을 뒤에서 읽어 와 창에 넣으려면 창이 있어야 함)
            Shown += delegate
            {
                FixLayout();
                UpdateFitButton();
                if (videoList.Items.Count > 0) { videoList.Items[0].Selected = true; videoList.Items[0].Focused = true; }
                else timeLabel.Text = "이 폴더에 영상이 없어요. '다른 영상 열기'로 열 수 있어요.";
                StartLengthProbe();
            };
        }

        // 바꾸는 간격(초). 설정 창이 열 때 넣어 줌 (0 이면 저장된 설정에서 읽음)
        public int IntervalSeconds;

        int Interval()
        {
            if (IntervalSeconds > 0) return IntervalSeconds;
            try { return ConfigStore.Load().IntervalSeconds; } catch (Exception) { return 0; }
        }

        // 목록 줄을 그 자리에서 고침 (새 영상만 줄을 더함). 고른 줄·정렬은 그대로
        void RefreshVideoList()
        {
            videoList.BeginUpdate();
            try
            {
                HashSet<string> have = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                foreach (ListViewItem it in videoList.Items) { UpdateRow(it); have.Add(((VideoRow)it.Tag).Path); }
                foreach (string v in videos)
                {
                    if (have.Contains(v)) continue;
                    have.Add(v);
                    ListViewItem it = new ListViewItem(new string[] { "", "", "", "" });
                    it.Tag = RowOf(v);
                    UpdateRow(it);
                    videoList.Items.Add(it);
                }
                if (sortDir != 0) videoList.Sort();
            }
            finally { videoList.EndUpdate(); }
        }

        List<VideoClip> ClipsOf(string v)
        {
            List<VideoClip> l;
            if (!edits.TryGetValue(v, out l)) { l = VideoClips.For(v); edits[v] = l; }
            return l;
        }

        void EnableEdit(bool on)
        {
            foreach (Control c in new Control[] { playBtn, inBtn, outBtn, addBtn, loopBtn, delBtn, seek, speedCombo, segList,
                                                  inBox, outBox, splitNum, splitUnit, splitBtn, rangeCheck, clearBtn, fitBtn }) c.Enabled = on;
            fixBtn.Enabled = loopBtn.Enabled = on && segList.SelectedIndices.Count == 1;
        }

        void OnOpenOther(object sender, EventArgs e)
        {
            using (OpenFileDialog d = new OpenFileDialog())
            {
                d.Filter = "영상 (*.mp4;*.mov;*.m4v;*.wmv;*.mkv)|*.mp4;*.mov;*.m4v;*.wmv;*.mkv";
                if (d.ShowDialog(this) != DialogResult.OK) return;
                int i = videos.FindIndex(v => string.Equals(v, d.FileName, StringComparison.OrdinalIgnoreCase));
                if (i < 0) { videos.Add(d.FileName); i = videos.Count - 1; }
                RefreshVideoList();
                SelectOnly(videos[i]);
                StartLengthProbe();
            }
        }

        void LoadVideo(string v)
        {
            if (v == video) return;
            StopPlay();
            video = v;
            int w, h; string err;
            Cursor = Cursors.WaitCursor;
            bool ok = Media.Video.Probe(v, out w, out h, out duration, out err);
            Cursor = Cursors.Default;
            EnableEdit(ok);
            if (!ok)
            {
                view.Image = null;
                timeLabel.Text = "열 수 없어요: " + err;
                segList.Items.Clear();
                return;
            }
            if (duration <= 0) duration = 1;
            KnowLength(v, duration);
            seek.Maximum = Math.Max(1, (int)Math.Round(duration * 10));
            seek.Value = 0;
            seek.LargeChange = 10; seek.SmallChange = 1;
            inSec = 0; outSec = 0;
            ShowInOut();
            ShowSegments();
            ShowTime();
            Grab(0);
            Text = "영상 구간 편집 - " + Path.GetFileName(v) + " (" + w + "x" + h + ", " + VideoClip.Time(duration) + ")";
        }

        double Pos() { return seek.Value / 10.0; }

        void ShowTime() { timeLabel.Text = VideoClip.Time(Pos()) + " / " + VideoClip.Time(duration); }

        void ShowInOut()
        {
            inBox.Text = VideoClip.Time(inSec);
            outBox.Text = outSec > 0 ? VideoClip.Time(outSec) : "끝까지";
        }

        // 직접 쓴 시간 (1:30 / 1:02:03 / 90 / 90.5 / 1분30초 / 45초). 못 읽으면 -1
        public static double ParseTime(string text)
        {
            string t = (text ?? "").Trim().Replace(" ", "");
            if (t.Length == 0) return -1;
            try
            {
                if (t.IndexOf('분') >= 0 || t.IndexOf('초') >= 0 || t.IndexOf("시간") >= 0)
                {
                    double total = 0;
                    System.Text.RegularExpressions.Match mh = System.Text.RegularExpressions.Regex.Match(t, @"([0-9.]+)시간");
                    System.Text.RegularExpressions.Match mm = System.Text.RegularExpressions.Regex.Match(t, @"([0-9.]+)분");
                    System.Text.RegularExpressions.Match ms = System.Text.RegularExpressions.Regex.Match(t, @"([0-9.]+)초");
                    if (!mh.Success && !mm.Success && !ms.Success) return -1;
                    if (mh.Success) total += double.Parse(mh.Groups[1].Value, CultureInfo.InvariantCulture) * 3600;
                    if (mm.Success) total += double.Parse(mm.Groups[1].Value, CultureInfo.InvariantCulture) * 60;
                    if (ms.Success) total += double.Parse(ms.Groups[1].Value, CultureInfo.InvariantCulture);
                    return total;
                }
                string[] parts = t.Split(':');
                if (parts.Length > 3) return -1;
                double sec = 0;
                foreach (string part in parts) sec = sec * 60 + double.Parse(part.Length == 0 ? "0" : part, CultureInfo.InvariantCulture);
                return sec < 0 ? -1 : sec;
            }
            catch (Exception) { return -1; }
        }

        void TypedTime(bool isIn)
        {
            if (video == null) return;
            TextBox box = isIn ? inBox : outBox;
            string t = box.Text.Trim();
            if (!isIn && (t.Length == 0 || t == "끝까지")) { outSec = 0; ShowInOut(); return; }
            double v = ParseTime(t);
            if (v < 0) { ShowInOut(); return; }   // 못 읽으면 원래대로
            v = Math.Max(0, Math.Min(duration, v));
            if (isIn)
            {
                if (Math.Abs(v - inSec) < 0.001) { ShowInOut(); return; }
                inSec = v;
                if (outSec > 0 && outSec <= inSec + 0.2) outSec = 0;
            }
            else
            {
                if (v >= duration - 0.05) v = 0;   // 영상 끝 = 끝까지
                else if (v <= inSec + 0.2) { MessageBox.Show(this, "끝은 시작보다 뒤여야 해요.", Text); ShowInOut(); return; }
                if (Math.Abs(v - outSec) < 0.001) { ShowInOut(); return; }
                outSec = v;
            }
            ShowInOut();
            // 그 시각 장면 보여 주기
            StopPlay();
            double at = isIn ? inSec : (outSec > 0 ? outSec : duration);
            int sv = (int)Math.Round(at * 10);
            seek.Value = Math.Max(seek.Minimum, Math.Min(seek.Maximum, sv));
            ShowTime();
            Grab(Pos());
        }

        // 일정한 길이로 나누기. 끝에 남는 조각이 길이의 3분의 1보다 짧으면 앞 구간에 붙임
        public static List<VideoClip> SplitEvenly(double from, double to, double length, double speed)
        {
            List<VideoClip> r = new List<VideoClip>();
            if (length <= 0 || to - from < 0.2) return r;
            double t = from;
            while (t < to - 0.05)
            {
                double end = Math.Min(to, t + length);
                if (to - end > 0 && to - end < Math.Max(0.5, length / 3)) end = to;   // 짧은 꼬리는 붙임
                VideoClip c = new VideoClip();
                c.Start = Math.Round(t, 1);
                c.End = Math.Round(end, 1);
                c.Speed = speed;
                r.Add(c);
                t = end;
                if (r.Count >= 500) break;
            }
            return r;
        }

        void OnSplit(object sender, EventArgs e)
        {
            if (video == null) return;
            double length = (double)splitNum.Value * (splitUnit.SelectedIndex == 1 ? 60 : 1);
            double from = rangeCheck.Checked ? inSec : 0;
            double to = rangeCheck.Checked && outSec > 0 ? outSec : duration;
            List<VideoClip> parts = SplitEvenly(from, to, length, Speeds[Math.Max(0, speedCombo.SelectedIndex)]);
            if (parts.Count == 0) { MessageBox.Show(this, "나눌 범위가 너무 짧아요.", Text); return; }
            if (parts.Count > 200 && MessageBox.Show(this, "구간이 " + parts.Count + "개나 생겨요. 그래도 나눌까요?", Text,
                    MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return;
            List<VideoClip> l = ClipsOf(video);
            if (l.Count > 0)
            {
                DialogResult r = MessageBox.Show(this, "지금 있는 구간 " + l.Count + "개를 지우고 새로 나눌까요?\n(아니요: 지금 구간 뒤에 이어서 추가)", Text,
                                                 MessageBoxButtons.YesNoCancel, MessageBoxIcon.Question);
                if (r == DialogResult.Cancel) return;
                if (r == DialogResult.Yes) l.Clear();
            }
            l.AddRange(parts);
            dirty.Add(video);
            ShowSegments();
            RefreshVideoList();
            timeLabel.Text = VideoClip.Time(from) + " ~ " + VideoClip.Time(to) + "을 " + parts.Count + "개 구간으로 나눴어요.";
        }

        void OnClearAll(object sender, EventArgs e)
        {
            if (video == null) return;
            List<VideoClip> l = ClipsOf(video);
            if (l.Count == 0) return;
            if (MessageBox.Show(this, "이 영상의 구간 " + l.Count + "개를 모두 지울까요?\n(저장하기 전까지는 되돌릴 수 있어요: 닫을 때 '아니요')", Text,
                    MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return;
            l.Clear();
            dirty.Add(video);
            ShowSegments();
            RefreshVideoList();
        }

        void ShowSegments()
        {
            segList.Items.Clear();
            if (video == null) return;
            List<VideoClip> l = ClipsOf(video);
            for (int i = 0; i < l.Count; i++) segList.Items.Add("구간" + (i + 1) + "   " + l[i].Describe());
            fixBtn.Enabled = loopBtn.Enabled = false;   // 새로 채우면 선택한 구간이 없음
        }

        void OnAdd(object sender, EventArgs e)
        {
            if (video == null) return;
            double end = outSec;
            if (end > 0 && end <= inSec + 0.2) { MessageBox.Show(this, "끝은 시작보다 0.2초 이상 뒤여야 해요.", Text); return; }
            if (end <= 0 && inSec >= duration - 0.2) { MessageBox.Show(this, "시작이 영상 끝에 너무 가까워요.", Text); return; }
            VideoClip c = new VideoClip();
            c.Start = Math.Round(inSec, 1);
            c.End = end > 0 ? Math.Round(end, 1) : 0;
            c.Speed = Speeds[Math.Max(0, speedCombo.SelectedIndex)];
            List<VideoClip> l = ClipsOf(video);
            l.Add(c);
            dirty.Add(video);
            ShowSegments();
            RefreshVideoList();
            pickingInCode = true;
            segList.SelectedIndex = l.Count - 1;
            pickingInCode = false;
        }

        // 목록에서 구간을 고르면 그 시작·끝·속도를 위 칸에 채우고 시작 장면을 보여 줌
        bool pickingInCode;   // 추가·고치기 뒤에 목록 선택을 코드가 바꾸는 중 (칸·장면은 그대로 둠)

        void OnPickSegment()
        {
            int i = segList.SelectedIndices.Count == 1 ? segList.SelectedIndex : -1;   // 여러 줄이면 위 칸과 장면은 그대로 둠
            fixBtn.Enabled = loopBtn.Enabled = video != null && i >= 0 && segList.Enabled;
            if (video == null || i < 0 || pickingInCode) return;
            List<VideoClip> l = ClipsOf(video);
            if (i >= l.Count) return;
            VideoClip c = l[i];
            inSec = c.Start;
            outSec = c.End;
            int best = 2;
            for (int k = 0; k < Speeds.Length; k++) if (Math.Abs(Speeds[k] - c.Speed) < Math.Abs(Speeds[best] - c.Speed)) best = k;
            speedCombo.SelectedIndex = best;
            ShowInOut();
            if (feed == null)
            {
                int v = (int)Math.Round(c.Start * 10);
                if (v >= seek.Minimum && v <= seek.Maximum) { seek.Value = v; ShowTime(); Grab(c.Start); }
            }
        }

        // 고른 구간을 위의 시작·끝·속도로 바꿈 (새로 만들지 않고 그 자리에서. 번호 그대로)
        void OnFix(object sender, EventArgs e)
        {
            int i = segList.SelectedIndices.Count == 1 ? segList.SelectedIndex : -1;
            if (video == null || i < 0) { MessageBox.Show(this, "고칠 구간 하나를 목록에서 먼저 선택해 주세요.", Text); return; }
            // 칸에 쓰고 엔터를 안 눌렀어도 쓴 값으로 (시작을 읽으면 칸을 다시 채우므로 끝에 쓴 글자는 먼저 챙겨 둠)
            string outTyped = outBox.Text;
            TypedTime(true);
            outBox.Text = outTyped;
            TypedTime(false);
            double end = outSec;
            if (end > 0 && end <= inSec + 0.2) { MessageBox.Show(this, "끝은 시작보다 0.2초 이상 뒤여야 해요.", Text); return; }
            if (end <= 0 && inSec >= duration - 0.2) { MessageBox.Show(this, "시작이 영상 끝에 너무 가까워요.", Text); return; }
            List<VideoClip> l = ClipsOf(video);
            if (i >= l.Count) return;
            VideoClip c = new VideoClip();
            c.Start = Math.Round(inSec, 1);
            c.End = end > 0 ? Math.Round(end, 1) : 0;
            c.Speed = Speeds[Math.Max(0, speedCombo.SelectedIndex)];
            c.Index = l[i].Index;
            l[i] = c;
            dirty.Add(video);
            ShowSegments();
            RefreshVideoList();
            pickingInCode = true;
            segList.SelectedIndex = i;
            pickingInCode = false;
        }

        void OnDelete(object sender, EventArgs e)
        {
            // 여러 줄이면 한 번 물어봄
            if (segList.SelectedIndices.Count > 1 && MessageBox.Show(this, DeleteQuestion(), Text, MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return;
            DeleteSegments();
        }

        string DeleteQuestion()
        {
            int n = segList.SelectedIndices.Count;
            if (video == null || n == 0 || !delBtn.Enabled) return null;
            return (n == 1 ? "선택한 구간(구간" + (segList.SelectedIndex + 1) + ")을" : "선택한 구간 " + n + "개를") + " 지울까요?\n(저장하기 전까지는 되돌릴 수 있어요: 닫을 때 '아니요')";
        }

        void DeleteSegments()
        {
            if (video == null || segList.SelectedIndex < 0) return;
            List<VideoClip> l = ClipsOf(video);
            for (int k = segList.SelectedIndices.Count - 1; k >= 0; k--) if (segList.SelectedIndices[k] < l.Count) l.RemoveAt(segList.SelectedIndices[k]);
            dirty.Add(video);
            ShowSegments();
            RefreshVideoList();
        }

        void PlaySelected()
        {
            if (video == null || segList.SelectedIndex < 0) return;
            VideoClip c = ClipsOf(video)[segList.SelectedIndex];
            StartPlay(c.Start, c.End, c.Speed);
        }

        void StartPlay(double start, double end, double speed)
        {
            StopPlay();
            if (video == null) return;
            feed = Media.Video.OpenFeed(video, start, end, speed);
            playStart = start; playEnd = end > 0 ? end : duration; playSpeed = speed;
            playClock = Stopwatch.StartNew();
            playBtn.Text = "■ 멈춤";
            playTimer.Start();
        }

        void StopPlay()
        {
            playTimer.Stop();
            if (feed != null) { feed.Dispose(); feed = null; }
            playBtn.Text = "▶ 여기서부터 재생";
        }

        void OnPlayTick(object sender, EventArgs e)
        {
            if (feed == null || WindowDrag.Active) return;   // 6.8.3: 창을 끄는 동안 그리기 쉼
            if (feed.Error != null && feed.Current == null) { StopPlay(); timeLabel.Text = "재생 못 함: " + feed.Error; return; }
            double ms = playClock.Elapsed.TotalMilliseconds, next;
            bool changed = feed.TryAdvance(ms, out next) || (frame == null && feed.Current != null);
            if (changed && feed.Current != null) ShowPixels(feed.Current, feed.Width, feed.Height);
            double len = Math.Max(0.1, playEnd - playStart);
            double pos = playStart + ((ms / 1000.0 * playSpeed) % len);
            int v = (int)Math.Round(pos * 10);
            if (v >= seek.Minimum && v <= seek.Maximum) seek.Value = v;
            ShowTime();
        }

        void ShowPixels(int[] px, int w, int h)
        {
            if (px == null || w <= 0 || h <= 0 || px.Length < w * h) return;
            if (frame == null || frame.Width != w || frame.Height != h)
            {
                view.Image = null;
                if (frame != null) frame.Dispose();
                frame = new Bitmap(w, h, PixelFormat.Format32bppRgb);
            }
            BitmapData d = frame.LockBits(new Rectangle(0, 0, w, h), ImageLockMode.WriteOnly, PixelFormat.Format32bppRgb);
            try
            {
                for (int y = 0; y < h; y++) Marshal.Copy(px, y * w, new IntPtr(d.Scan0.ToInt64() + (long)y * d.Stride), w);
            }
            finally { frame.UnlockBits(d); }
            view.Image = frame;
            view.Invalidate();
        }

        // 멈춰 있을 때: 그 시각 장면을 뒤에서 읽어 와서 보여 줌
        void Grab(double sec)
        {
            if (video == null) return;
            int serial = ++grabSerial;
            string v = video;
            ThreadPool.QueueUserWorkItem(delegate
            {
                string err;
                Bitmap b = Media.Video.Frame(v, sec, 720, 1280, out err);
                try
                {
                    BeginInvoke((Action)delegate
                    {
                        if (serial != grabSerial || v != video || feed != null) { if (b != null) b.Dispose(); return; }
                        if (b == null) { timeLabel.Text = VideoClip.Time(sec) + " - 장면을 못 읽었어요 (" + err + ")"; return; }
                        view.Image = null;
                        if (frame != null) frame.Dispose();
                        frame = b;
                        view.Image = frame;
                    });
                }
                catch (Exception) { if (b != null) b.Dispose(); }
            });
        }

        bool Save()
        {
            List<string> left = new List<string>();   // 6.9.7: 저장하지 못한 것은 '바뀜' 그대로 둠
            foreach (string v in dirty) if (!VideoClips.Set(v, ClipsOf(v))) left.Add(v);
            int n = dirty.Count - left.Count;
            dirty.Clear();
            foreach (string v in left) dirty.Add(v);
            RefreshVideoList();
            if (n > 0) Log.Write("영상 구간 저장: 영상 " + n + "개");
            if (left.Count == 0) return true;
            MessageBox.Show(this, "구간을 저장하지 못했어요. 잠시 뒤에 '저장'을 다시 눌러 주세요.\n(다른 프로그램이 구간 파일을 쓰고 있을 수 있어요)", Text, MessageBoxButtons.OK, MessageBoxIcon.Warning);
            return false;
        }

        protected override bool ProcessCmdKey(ref Message msg, Keys keyData)
        {
            if (keyData == Keys.Escape) { Close(); return true; }   // Esc 로 닫기 (바꾼 게 있으면 물어봄)
            return base.ProcessCmdKey(ref msg, keyData);
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            if (dirty.Count > 0)
            {
                DialogResult r = MessageBox.Show(this, "바꾼 구간을 저장할까요?", Text, MessageBoxButtons.YesNoCancel, MessageBoxIcon.Question);
                if (r == DialogResult.Cancel) { e.Cancel = true; return; }
                if (r == DialogResult.Yes && !Save()) { e.Cancel = true; return; }
            }
            StopPlay();
            grabTimer.Stop();
            closing = true;   // 뒤에서 영상 길이 읽던 것 멈춤
            base.OnFormClosing(e);
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing)
            {
                playTimer.Dispose();
                grabTimer.Dispose();
                view.Image = null;
                if (frame != null) frame.Dispose();
            }
            base.Dispose(disposing);
        }
    }

    // ------------------------------------------------------------------
    // 효과 목록 고르기 (무작위에 쓸 효과들)
    // ------------------------------------------------------------------
    public class PlaylistForm : ThemedForm
    {
        public string Playlist = "";
        public string Order = "Shuffle";
        readonly ListView list;
        readonly RadioButton shuffle, sequential;

        public PlaylistForm(string playlist, string order)
        {
            AutoScaleMode = AutoScaleMode.Dpi;
            Font = new Font("Malgun Gothic", 9F);
            Text = "효과 목록";
            ClientSize = new Size(420, 560);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = MinimizeBox = false;
            ShowInTaskbar = false;
            StartPosition = FormStartPosition.CenterParent;

            Label hint = new Label();
            hint.Text = "무작위일 때 쓸 효과를 선택하세요. 방향 종류끼리 모아 두었어요.";
            hint.Location = new Point(12, 10);
            hint.Size = new Size(396, 20);
            Controls.Add(hint);

            list = new ListView();
            list.Name = "playlist";
            list.CheckBoxes = true;
            list.View = View.Details;
            list.HeaderStyle = ColumnHeaderStyle.Clickable;   // 머리글 눌러 정렬, 경계 끌어 너비 조절
            list.FullRowSelect = true;
            list.ShowGroups = true;
            list.Location = new Point(12, 34);
            list.Size = new Size(396, 390);
            list.Columns.Add("효과", 140);
            list.Columns.Add("방향", 205);
            string[] chosen = TransitionFx.PlaylistOf(playlist);
            for (int g = 0; g < TransitionFx.Groups.Length; g++)
            {
                ListViewGroup grp = new ListViewGroup(TransitionFx.Groups[g], TransitionFx.GroupLabels[g] + "  -  " + TransitionFx.GroupHints[g]);
                list.Groups.Add(grp);
                foreach (string v in TransitionFx.Playable)
                {
                    if (TransitionFx.Group(v) != TransitionFx.Groups[g]) continue;
                    ListViewItem it = new ListViewItem(new string[] { TransitionFx.Name(v), ChoiceText(v) }, grp);
                    it.Tag = v;
                    it.Checked = Array.IndexOf(chosen, v) >= 0;
                    list.Items.Add(it);
                }
            }
            Controls.Add(list);
            ListSorter.Attach(list);
            PickRows.Attach(list, null);   // 6.9.8: 여러 줄을 선택하고 체크를 누르면 선택한 줄이 함께 바뀜

            Button all = new Button(); all.Text = "모두 선택"; all.Location = new Point(12, 430); all.Size = new Size(100, 27);
            all.Click += delegate { foreach (ListViewItem it in list.Items) it.Checked = true; };
            Controls.Add(all);
            Button none = new Button(); none.Text = "모두 해제"; none.Location = new Point(118, 430); none.Size = new Size(100, 27);
            none.Click += delegate { foreach (ListViewItem it in list.Items) it.Checked = false; };
            Controls.Add(none);

            shuffle = new RadioButton(); shuffle.Text = "섞어서 (무작위, 바로 전 효과는 피함)"; shuffle.Location = new Point(12, 466); shuffle.Size = new Size(396, 22);
            sequential = new RadioButton(); sequential.Text = "차례대로 (위에서부터 돌아가며)"; sequential.Location = new Point(12, 490); sequential.Size = new Size(396, 22);
            shuffle.Checked = order != "Sequential";
            sequential.Checked = order == "Sequential";
            Controls.Add(shuffle);
            Controls.Add(sequential);

            Button ok = new Button(); ok.Text = "확인"; ok.Location = new Point(224, 522); ok.Size = new Size(88, 28);
            Theme.Primary(ok);
            Button cancel = new Button(); cancel.Text = "취소"; cancel.Location = new Point(320, 522); cancel.Size = new Size(88, 28);
            cancel.DialogResult = DialogResult.Cancel;
            ok.Click += delegate
            {
                List<string> picked = new List<string>();
                // 정렬해도 '차례대로'는 효과 기본 순서 그대로
                HashSet<string> on = new HashSet<string>();
                foreach (ListViewItem it in list.Items) if (it.Checked) on.Add((string)it.Tag);
                foreach (string v in TransitionFx.Playable) if (on.Contains(v)) picked.Add(v);
                if (picked.Count == 0)
                {
                    MessageBox.Show(this, "효과를 하나 이상 선택해 주세요.", Text, MessageBoxButtons.OK, MessageBoxIcon.Information);
                    return;
                }
                Playlist = picked.Count == TransitionFx.Playable.Length ? "" : string.Join(",", picked.ToArray());
                Order = sequential.Checked ? "Sequential" : "Shuffle";
                DialogResult = DialogResult.OK;
                Close();
            };
            Controls.Add(ok);
            Controls.Add(cancel);
            AcceptButton = ok;
            CancelButton = cancel;
        }

        // 그 효과의 방향 고르기를 짧게 (예: "↻ 시계 방향 / ↺ 반시계 방향")
        static string ChoiceText(string fx)
        {
            string[] labels;
            TransitionFx.Choices(fx, out labels);
            if (labels.Length == 0) return "";
            if (TransitionFx.Group(fx) == "Move") return "← → ↑ ↓ ↖ ↗ ↙ ↘";
            List<string> l = new List<string>();
            foreach (string x in labels) l.Add(x.Split('|')[0]);
            return string.Join(" / ", l.ToArray());
        }
    }
}
