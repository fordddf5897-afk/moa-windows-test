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
    // 화면 설정 탭: 바꾸는 간격 · 사진 출처·방향·순서·여러 장·맞춤·움직이는 GIF·영상 · 자세히(장수·초점·바탕)
    public partial class SettingsForm
    {
        // ---------------- 사진 ----------------
        void BuildPhotoTab(TabPage page)
        {
            // 6.9.1: 맨 위에 바꾸는 간격 (예전엔 창 아래와 여기 두 군데). 그 아래는 예전 자리 그대로 한 칸 내림
            BuildIntervalRow(page, 13);
            Panel pPhoto = AddPanel(page, 0, 66, 492, 496);
            AddLabel(pPhoto, "사진 출처", 12, 16, 90);
            Panel pSrc = AddPanel(pPhoto, 106, 13, 380, 26);
            srcFolder = AddRadio(pSrc, "srcFolder", "내 폴더", 0, 2, 100);
            srcUrl = AddRadio(pSrc, "srcUrl", "인터넷 주소 (NAS 웹 주소 등)", 105, 2, 260);

            folderLabel = AddLabel(pPhoto, "폴더", 12, 49, 90);
            folderBox = new TextBox();
            folderBox.Name = "folderBox";
            folderBox.Location = new Point(106, 47);
            folderBox.Size = new Size(282, 23);
            folderBox.TextChanged += OnEdited;
            folderBox.Leave += delegate { RefreshPreview(false); };
            pPhoto.Controls.Add(folderBox);
            browseBtn = AddButton(pPhoto, "찾아보기...", 394, 45, 88, 27);
            browseBtn.Click += delegate { if (srcUrl.Checked) StartProbe(); else OnBrowse(); };

            orientLabel = AddLabel(pPhoto, "사진 방향", 12, 83, 90);
            orientCombo = AddCombo(pPhoto, "orientCombo", OrientLabels, 106, 80, 200);

            orderLabel = AddLabel(pPhoto, "순서", 12, 115, 90);
            orderCombo = AddCombo(pPhoto, "orderCombo", OrderLabels, 106, 112, 200);

            multiLabel = AddLabel(pPhoto, "여러 장", 12, 149, 90);
            multiCombo = AddCombo(pPhoto, "multiCombo", LayoutLabelsWide, 106, 146, 376);

            AddLabel(pPhoto, "표시 방식", 12, 185, 90);
            Panel pFit = AddPanel(pPhoto, 106, 181, 380, 26);
            fitCrop = AddRadio(pFit, "fitCrop", "꽉 채우기 (넘치면 자름)", 0, 2, 190);
            fitFit = AddRadio(pFit, "fitFit", "사진 전체 보이기", 195, 2, 180);

            // 6.9.0: 예전 '움직이는 바탕' 탭 (SettingsMotionTab.cs)
            BuildMotionTab(AddPanel(pPhoto, 0, 208, 492, 70));

            moreBtn = AddButton(pPhoto, "", 12, 284, 150, 27);
            moreBtn.Name = "moreBtn";
            moreBtn.Click += delegate { showMore = !showMore; UpdateMore(); };
            Label moreHint = AddLabel(pPhoto, "장수·사이 간격 · 보여줄 부분 · 여백 배경", 170, 286, 312);
            moreHint.ForeColor = Color.FromArgb(110, 110, 110);

            photoMore = AddPanel(pPhoto, 0, 316, 492, 176);
            countLabel = AddLabel(photoMore, "장수", 12, 4, 90);
            countCombo = AddCombo(photoMore, "countCombo", CountLabels, 106, 1, 80);
            gapLabel = AddLabel(photoMore, "사이 간격", 210, 4, 64);
            gapNum = new NumericUpDown();
            gapNum.Name = "gapNum";
            gapNum.Minimum = 0;
            gapNum.Maximum = 200;
            gapNum.Location = new Point(278, 1);
            gapNum.Size = new Size(60, 23);
            gapNum.ValueChanged += OnEdited;
            photoMore.Controls.Add(gapNum);
            gapUnit = AddLabel(photoMore, "px", 342, 4, 30);

            focusLabel = AddLabel(photoMore, "보여줄 부분", 12, 40, 90);
            Panel pFocus = AddPanel(photoMore, 106, 37, 112, 94);
            for (int i = 0; i < 9; i++)
            {
                RadioButton b = new RadioButton();
                b.Name = "focus" + FocusNames[i];
                b.Appearance = Appearance.Button;
                b.TextAlign = ContentAlignment.MiddleCenter;
                b.Text = FocusGlyphs[i];
                b.Location = new Point((i % 3) * 37, (i / 3) * 31);
                b.Size = new Size(35, 29);
                b.Tag = i;
                b.FlatStyle = FlatStyle.Flat;
                b.FlatAppearance.BorderColor = Theme.Border;
                b.FlatAppearance.CheckedBackColor = Theme.Accent;
                b.BackColor = Theme.Field;
                b.CheckedChanged += delegate (object o, EventArgs ev)
                {
                    RadioButton rb = (RadioButton)o;
                    rb.BackColor = rb.Checked ? Theme.Accent : Theme.Field;
                    rb.ForeColor = rb.Checked ? Theme.AccentText : Theme.Text;
                };
                b.CheckedChanged += OnFocusButton;
                pFocus.Controls.Add(b);
                focusBtns[i] = b;
            }
            focusNote = AddLabel(photoMore, "", 228, 37, 258, 94);
            focusNote.TextAlign = ContentAlignment.TopLeft;
            focusNote.ForeColor = Color.FromArgb(90, 90, 90);

            bgLabel = AddLabel(photoMore, "여백 배경", 12, 146, 90);
            Panel pBg = AddPanel(photoMore, 106, 142, 380, 30);
            bgBlur = AddRadio(pBg, "bgBlur", "흐린 사진", 0, 4, 100);
            bgColor = AddRadio(pBg, "bgColor", "단색", 105, 4, 60);
            colorBtn = AddButton(pBg, "", 170, 2, 44, 25);
            colorBtn.FlatStyle = FlatStyle.Flat;
            colorBtn.Click += OnPickColor;
        }

        // 사진 탭 '자세히': 장수·사이 간격 · 보여줄 부분 · 여백 배경
        void UpdateMore()
        {
            photoMore.Visible = showMore;
            moreBtn.Text = showMore ? "간단히 ▴" : "자세히 ▾";
        }

        void UpdateFocusNote()
        {
            bool tiles = cur.Layout != "Single";
            if (cur.Fit == "Fit" && !tiles)
            {
                focusNote.Text = "사진 전체 보이기에서는 잘리는 부분이 없어요.";
                return;
            }
            string extra = tiles ? "\n여러 장일 때는 사진마다 같은 위치가 적용돼요." : "";
            if (FocusPresetIndex(cur.Focus) >= 0)
            {
                focusNote.Text = "사진이 화면(칸)보다 길쭉해서 잘릴 때 남길 부분이에요.\n미리보기를 클릭하거나 드래그해서 직접 정해도 돼요." + extra;
                return;
            }
            double fx, fy;
            FocusParser.TryParse(cur.Focus, out fx, out fy);
            focusNote.Text = string.Format("직접 정한 위치: 가로 {0}% · 세로 {1}%\n버튼을 누르면 정해진 위치로 돌아가요.",
                                           Math.Round(fx * 100), Math.Round(fy * 100)) + extra;
        }

        static int FocusPresetIndex(string focus)
        {
            double fx, fy;
            if (!FocusParser.TryParse(focus, out fx, out fy)) return 4;
            for (int i = 0; i < FocusNames.Length; i++)
            {
                double px, py;
                FocusParser.TryParse(FocusNames[i], out px, out py);
                if (Math.Abs(px - fx) < 0.001 && Math.Abs(py - fy) < 0.001) return i;
            }
            return -1;
        }

        void OnFocusButton(object sender, EventArgs e)
        {
            RadioButton b = (RadioButton)sender;
            if (loading || cur == null || !b.Checked) return;
            cur.Focus = FocusNames[(int)b.Tag];
            SyncShared();
            MarkDirty();
            UpdateFocusNote();
            RefreshPreview(false);
        }

        void OnPreviewPicked(object sender, EventArgs e)
        {
            if (cur == null) return;
            int x = (int)Math.Round(preview.FocusX * 100), y = (int)Math.Round(preview.FocusY * 100);
            cur.Focus = x + "," + y;
            int fi = FocusPresetIndex(cur.Focus);
            if (fi >= 0) cur.Focus = FocusNames[fi];
            loading = true;
            for (int i = 0; i < 9; i++) focusBtns[i].Checked = i == fi;
            loading = false;
            SyncShared();
            MarkDirty();
            UpdateFocusNote();
        }

        void LoadSourceText()
        {
            bool was = loading;
            loading = true;
            textIsUrl = cur.Source == "Url";
            folderBox.Text = textIsUrl ? cur.Url : cur.Folder;
            loading = was;
        }

        // '주소 확인': 인터넷 주소를 열어 보고 미리보기용 사진을 받음 (창이 멈추지 않게 따로 실행)
        void StartProbe()
        {
            if (probing) return;
            ReadControls();
            string url = cur.Url;
            probing = true;
            UpdateEnabled();
            SetStatus("주소를 확인하는 중이에요...", true);
            Thread t = new Thread(delegate ()
            {
                WebSource.ProbeResult r;
                try { r = WebSource.Probe(url, 6); }
                catch (Exception ex) { r = new WebSource.ProbeResult(); r.Message = ex.Message; }
                try { BeginInvoke((MethodInvoker)delegate { ProbeDone(r); }); } catch (Exception) { }
            });
            t.IsBackground = true;
            t.Start();
        }

        void ProbeDone(WebSource.ProbeResult r)
        {
            probing = false;
            UpdateEnabled();
            SetStatus(r.Message, r.Ok);
            filesFolder = null;
            RefreshPreview(true);
        }

        void OnBrowse()
        {
            using (FolderBrowserDialog dlg = new FolderBrowserDialog())
            {
                dlg.Description = "바탕화면으로 쓸 사진이 들어 있는 폴더를 선택하세요";
                dlg.ShowNewFolderButton = true;
                if (Directory.Exists(folderBox.Text)) dlg.SelectedPath = folderBox.Text;
                if (dlg.ShowDialog(this) != DialogResult.OK) return;
                folderBox.Text = dlg.SelectedPath;   // TextChanged -> OnEdited
                RefreshPreview(true);
            }
        }

        void OnPickColor(object sender, EventArgs e)
        {
            using (ColorDialog dlg = new ColorDialog())
            {
                dlg.Color = colorBtn.BackColor;
                dlg.FullOpen = true;
                if (dlg.ShowDialog(this) != DialogResult.OK) return;
                colorBtn.BackColor = dlg.Color;
                if (bgColor.Checked) OnEdited(bgColor, EventArgs.Empty);
                else bgColor.Checked = true;
            }
        }
    }
}
