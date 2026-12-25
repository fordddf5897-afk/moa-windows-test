using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Windows.Forms;

namespace WallpaperChanger
{
    // ------------------------------------------------------------------
    // 여러 영상 한 번에 나누기 (6.7.6): 고른 영상들을 같은 길이로 나눔
    //  길이 = 바꾸는 간격에 맞춰 (기본) / 직접. 구간이 이미 있는 영상은 건너뛰거나 새로 나눔
    //  여기서는 고르기만 하고, 실제로 나누는 것은 구간 편집 창이 함 (저장해야 쓰임)
    // ------------------------------------------------------------------
    public class BatchSplitForm : ThemedForm
    {
        public class Entry
        {
            public string Path;
            public double Length;   // 초 (모르면 음수)
            public int Clips;
            public bool Checked;
        }

        public List<string> Chosen = new List<string>();
        public double LengthSec;
        public bool Replace;

        readonly ListView list = new ListView();
        readonly RadioButton byInterval = new RadioButton(), byNumber = new RadioButton();
        readonly NumericUpDown num = new NumericUpDown();
        readonly ComboBox unit = new ComboBox();
        readonly RadioButton skipOld = new RadioButton(), replaceOld = new RadioButton();
        readonly Label countLabel = new Label();
        readonly int interval;

        public BatchSplitForm(List<Entry> entries, int intervalSeconds)
        {
            interval = intervalSeconds;
            Text = "여러 영상 한 번에 나누기";
            StartPosition = FormStartPosition.CenterParent;
            FormBorderStyle = FormBorderStyle.Sizable;
            MaximizeBox = false; MinimizeBox = false;
            ShowIcon = false; ShowInTaskbar = false;
            AutoScaleMode = AutoScaleMode.Dpi;
            AutoScaleDimensions = new SizeF(96F, 96F);
            Font = new Font("맑은 고딕", 9F);
            ClientSize = new Size(560, 600);
            const AnchorStyles TL = AnchorStyles.Top | AnchorStyles.Left, BL = AnchorStyles.Bottom | AnchorStyles.Left,
                               BR = AnchorStyles.Bottom | AnchorStyles.Right;

            Label hint = new Label();
            hint.Text = "체크한 영상을 같은 길이로 나눠요. 구간마다 따로 바탕화면 후보가 돼요.\n(머리글을 누르면 정렬)";
            hint.Location = new Point(12, 10); hint.Size = new Size(536, 36);
            hint.Anchor = TL | AnchorStyles.Right;
            Controls.Add(hint);

            list.View = View.Details;
            list.CheckBoxes = true;
            list.FullRowSelect = true;
            list.ShowItemToolTips = true;
            PickRows.Attach(list, null);   // 6.9.8: 여러 줄을 선택하고 체크를 누르면 선택한 줄이 함께 바뀜
            list.HeaderStyle = ColumnHeaderStyle.Clickable;
            list.Location = new Point(12, 50); list.Size = new Size(536, 300);
            list.Anchor = AnchorStyles.Top | AnchorStyles.Bottom | AnchorStyles.Left | AnchorStyles.Right;
            list.Columns.Add("이름", 360);
            list.Columns.Add("길이", 70, HorizontalAlignment.Right);
            list.Columns.Add("구간", 60, HorizontalAlignment.Right);
            foreach (Entry en in entries)
            {
                ListViewItem it = new ListViewItem(new string[] { Path.GetFileName(en.Path), VideoEditorForm.LengthText(en.Length), en.Clips > 0 ? en.Clips.ToString() : "" });
                it.Tag = en.Path;
                it.Checked = en.Checked;
                it.ToolTipText = en.Path;
                list.Items.Add(it);
            }
            list.ItemChecked += delegate { UpdateCount(); };
            Controls.Add(list);
            ListSorter.Attach(list);

            Button all = new Button(); all.Text = "모두 선택"; all.Location = new Point(12, 356); all.Size = new Size(100, 27); all.Anchor = BL;
            all.Click += delegate { SetAll(true); };
            Controls.Add(all);
            Button none = new Button(); none.Text = "모두 해제"; none.Location = new Point(118, 356); none.Size = new Size(100, 27); none.Anchor = BL;
            none.Click += delegate { SetAll(false); };
            Controls.Add(none);
            countLabel.Location = new Point(228, 360); countLabel.Size = new Size(320, 20); countLabel.Anchor = BL;
            countLabel.ForeColor = Color.FromArgb(90, 90, 90);
            Controls.Add(countLabel);

            Label lenHead = new Label(); lenHead.Text = "나눌 길이"; lenHead.Location = new Point(12, 396); lenHead.Size = new Size(200, 20); lenHead.Anchor = BL;
            lenHead.Font = new Font(Font, FontStyle.Bold);
            Controls.Add(lenHead);
            byInterval.Text = interval > 0 ? "바꾸는 간격에 맞춰 (" + ConfigStore.IntervalText(interval) + "마다)" : "바꾸는 간격에 맞춰 (간격을 못 읽음)";
            byInterval.Location = new Point(12, 418); byInterval.Size = new Size(536, 24); byInterval.Anchor = BL;
            byInterval.Enabled = interval > 0;
            Controls.Add(byInterval);
            byNumber.Text = "직접:";
            byNumber.Location = new Point(12, 446); byNumber.Size = new Size(64, 24); byNumber.Anchor = BL;
            Controls.Add(byNumber);
            num.Location = new Point(80, 446); num.Size = new Size(70, 23); num.Anchor = BL;
            num.Minimum = 1; num.Maximum = 3600; num.Value = 10;
            num.ValueChanged += delegate { byNumber.Checked = true; };
            Controls.Add(num);
            unit.DropDownStyle = ComboBoxStyle.DropDownList;
            unit.Items.AddRange(new object[] { "초마다", "분마다" });
            unit.SelectedIndex = 0;
            unit.Location = new Point(156, 446); unit.Size = new Size(80, 23); unit.Anchor = BL;
            unit.SelectedIndexChanged += delegate { byNumber.Checked = true; };
            Controls.Add(unit);
            if (interval > 0) byInterval.Checked = true; else byNumber.Checked = true;

            Label oldHead = new Label(); oldHead.Text = "구간이 이미 있는 영상"; oldHead.Location = new Point(12, 482); oldHead.Size = new Size(200, 20); oldHead.Anchor = BL;
            oldHead.Font = new Font(Font, FontStyle.Bold);
            Controls.Add(oldHead);
            skipOld.Text = "그대로 두기 (건너뛰기)";
            skipOld.Location = new Point(12, 504); skipOld.Size = new Size(260, 24); skipOld.Anchor = BL;
            skipOld.Checked = true;
            Controls.Add(skipOld);
            replaceOld.Text = "지우고 새로 나누기";
            replaceOld.Location = new Point(276, 504); replaceOld.Size = new Size(260, 24); replaceOld.Anchor = BL;
            Controls.Add(replaceOld);

            Label note = new Label();
            note.Text = "나눌 길이보다 짧은 영상은 그대로 둬요. 구간 편집 창에서 '저장'을 눌러야 쓰여요.";
            note.Location = new Point(12, 534); note.Size = new Size(536, 20); note.Anchor = BL | AnchorStyles.Right;
            note.ForeColor = Color.FromArgb(110, 110, 110);
            Controls.Add(note);

            Button ok = new Button(); ok.Text = "나누기"; ok.Location = new Point(352, 562); ok.Size = new Size(94, 30); ok.Anchor = BR;
            Theme.Primary(ok);
            ok.Click += OnOk;
            Controls.Add(ok);
            Button cancel = new Button(); cancel.Text = "취소"; cancel.Location = new Point(454, 562); cancel.Size = new Size(94, 30); cancel.Anchor = BR;
            cancel.DialogResult = DialogResult.Cancel;
            Controls.Add(cancel);
            AcceptButton = ok;
            CancelButton = cancel;
            UpdateCount();
            Shown += delegate
            {
                float k = CurrentAutoScaleDimensions.Width / 96f;
                if (k < 0.5f || k > 6) k = 1;
                MinimumSize = new Size((int)Math.Round(480 * k), (int)Math.Round(480 * k));
            };
        }

        void SetAll(bool on)
        {
            list.BeginUpdate();
            foreach (ListViewItem it in list.Items) it.Checked = on;
            list.EndUpdate();
            UpdateCount();
        }

        void UpdateCount()
        {
            int n = 0;
            foreach (ListViewItem it in list.Items) if (it.Checked) n++;
            countLabel.Text = "선택한 영상 " + n + "개 / " + list.Items.Count + "개";
        }

        void OnOk(object sender, EventArgs e)
        {
            Chosen.Clear();
            foreach (ListViewItem it in list.Items) if (it.Checked) Chosen.Add((string)it.Tag);
            if (Chosen.Count == 0) { MessageBox.Show(this, "나눌 영상을 하나 이상 체크해 주세요.", Text); return; }
            LengthSec = byInterval.Checked && interval > 0 ? interval : (double)num.Value * (unit.SelectedIndex == 1 ? 60 : 1);
            Replace = replaceOld.Checked;
            if (Replace)
            {
                int had = 0;
                foreach (ListViewItem it in list.Items) if (it.Checked && it.SubItems[2].Text.Length > 0) had++;
                if (had > 0 && MessageBox.Show(this, "구간이 이미 있는 영상 " + had + "개는 지금 구간을 지우고 새로 나눠요.\n(저장하기 전까지는 구간 편집 창을 닫을 때 '아니요'로 되돌릴 수 있어요)\n계속할까요?", Text,
                        MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return;
            }
            DialogResult = DialogResult.OK;
            Close();
        }
    }
}
