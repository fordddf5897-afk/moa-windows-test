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
    // 움직이는 GIF·영상 재생, 영상 구간 (6.9.0: '화면 설정' 탭 안) · 바꾸는 간격 (6.9.1: 한 줄)
    public partial class SettingsForm
    {
        // ---------------- 움직이는 바탕 ----------------
        void BuildMotionTab(Control pMotion)
        {
            gifLabel = AddLabel(pMotion, "GIF·영상", 12, 16, 90);
            gifCheck = new CheckBox();
            gifCheck.Name = "gifCheck";
            gifCheck.Text = "움직이는 GIF·영상 재생 (여러 장이면 움직이는 칸만)";
            gifCheck.Location = new Point(106, 12);
            gifCheck.Size = new Size(380, 24);
            gifCheck.CheckedChanged += OnEdited;
            pMotion.Controls.Add(gifCheck);

            videoLabel = AddLabel(pMotion, "영상", 12, 46, 90);
            soundCheck = new CheckBox();
            soundCheck.Name = "soundCheck";
            soundCheck.Text = "소리 켜기";
            soundCheck.Location = new Point(106, 42);
            soundCheck.Size = new Size(96, 24);
            soundCheck.CheckedChanged += OnEdited;
            pMotion.Controls.Add(soundCheck);
            clipBtn = AddButton(pMotion, "구간 편집...", 206, 40, 132, 27);
            clipBtn.Name = "clipBtn";
            clipBtn.Click += OnEditClips;
            specBtn = AddButton(pMotion, "권장 사양", 344, 40, 138, 27);
            specBtn.Name = "specBtn";
            specBtn.Click += delegate { using (SpecForm f = new SpecForm()) f.ShowDialog(this); };
            // 6.9.0: 예전 탭 아래의 안내는 말풍선으로 (한 탭에 합쳐서 자리가 모자람)
            ToolTip motionTip = new ToolTip();
            motionTip.AutoPopDelay = 15000;
            string hint =
                "· 영상은 mp4 · mov · m4v · wmv · mkv (H.264 권장, HEVC는 윈도우 확장 필요).\n" +
                "· 창에 가려지거나 게임 중이면 멈춰요. 플레이어의 '방해 금지'로 잠깐 멈출 수도 있어요.\n" +
                "· 전환 효과가 도는 동안에도 계속 움직여요.";
            motionTip.SetToolTip(gifCheck, hint);
            motionTip.SetToolTip(gifLabel, hint);
            motionTip.SetToolTip(clipBtn, "영상을 30초 같은 구간으로 나눠 구간마다 따로 나오게 해요");
            Disposed += delegate { motionTip.Dispose(); };
        }

        void OnEditClips(object sender, EventArgs e)
        {
            if (Media.Video == null) { MessageBox.Show(this, "이 컴퓨터에서는 동영상 기능을 쓸 수 없어요.", AppInfo.Title); return; }
            string folder = cur != null && cur.Source != "Url" ? folderBox.Text.Trim().Trim(new char[] { '"' }) : "";
            using (VideoEditorForm f = new VideoEditorForm(folder))
            {
                f.IntervalSeconds = cur != null && cur.OwnInterval > 0 && !cfg.SameForAll ? cur.OwnInterval : IntervalSeconds();   // 지금 설정 창에 보이는 이 모니터의 간격 (저장 전이어도)
                f.ShowDialog(this);
            }
        }

        // ---------------- 바꾸는 간격 (6.9.1: 한 줄로 합침 — '화면 설정' 탭 맨 위) ----------------
        //  "바꾸는 간격 [N][단위] 마다 ☐ 이 모니터만 따로" + "☑ 정각에 맞추기"
        //  따로가 아니면 칸이 모든 모니터 공통 간격(interval·unitCombo), 따로면 이 모니터 간격(ownNum·ownUnit) — 같은 자리에 하나만 보임
        CheckBox ownCheck;
        NumericUpDown ownNum;
        ComboBox ownUnit;
        Label ownHint;

        void BuildIntervalRow(Control parent, int top)
        {
            Label head = AddLabel(parent, "바꾸는 간격", 12, top + 3, 90);
            interval = new NumericUpDown();
            interval.Name = "interval";
            interval.Minimum = 1;
            interval.Maximum = 10080;
            interval.Location = new Point(106, top);
            interval.Size = new Size(64, 23);
            interval.ValueChanged += delegate { if (!loading) { MarkDirty(); ShowGlobalInOwn(); } };
            parent.Controls.Add(interval);
            unitCombo = new ComboBox();
            unitCombo.Name = "unitCombo";
            unitCombo.DropDownStyle = ComboBoxStyle.DropDownList;
            unitCombo.Items.AddRange(UnitLabels);
            unitCombo.Location = new Point(174, top);
            unitCombo.Size = new Size(58, 23);
            unitCombo.SelectedIndex = 1;
            unitCombo.SelectedIndexChanged += delegate { ApplyUnitLimits(); if (!loading) { MarkDirty(); ShowGlobalInOwn(); } };
            parent.Controls.Add(unitCombo);

            ownNum = new NumericUpDown();
            ownNum.Name = "ownNum";
            ownNum.Minimum = 1;
            ownNum.Maximum = 10080;
            ownNum.Location = new Point(106, top);
            ownNum.Size = new Size(64, 23);
            ownNum.Visible = false;
            ownNum.ValueChanged += OnEdited;
            parent.Controls.Add(ownNum);
            ownUnit = new ComboBox();
            ownUnit.Name = "ownUnit";
            ownUnit.DropDownStyle = ComboBoxStyle.DropDownList;
            ownUnit.Items.AddRange(UnitLabels);
            ownUnit.Location = new Point(174, top);
            ownUnit.Size = new Size(58, 23);
            ownUnit.SelectedIndex = 1;
            ownUnit.Visible = false;
            ownUnit.SelectedIndexChanged += delegate (object s, EventArgs e) { OwnUnitLimits(); OnEdited(s, e); };
            parent.Controls.Add(ownUnit);

            AddLabel(parent, "마다", 236, top + 3, 36);
            ownCheck = new CheckBox();
            ownCheck.Name = "ownCheck";
            ownCheck.Text = "이 모니터만 따로";
            ownCheck.Location = new Point(276, top);
            ownCheck.Size = new Size(206, 24);
            ownCheck.CheckedChanged += OnEdited;
            parent.Controls.Add(ownCheck);

            alignCheck = new CheckBox();
            alignCheck.Name = "alignCheck";
            alignCheck.Text = "정각에 맞추기";
            alignCheck.Location = new Point(106, top + 28);
            alignCheck.Size = new Size(124, 24);
            alignCheck.CheckedChanged += delegate { if (!loading) MarkDirty(); };
            parent.Controls.Add(alignCheck);
            ownHint = AddLabel(parent, "", 236, top + 31, 250, 22);
            ownHint.ForeColor = Color.FromArgb(110, 110, 110);

            ToolTip tip = new ToolTip();
            tip.AutoPopDelay = 15000;
            string t = "가장 짧은 간격은 30초.\n'이 모니터만 따로'를 끄면 모든 모니터가 이 간격을 같이 써요.";
            tip.SetToolTip(head, t);
            tip.SetToolTip(ownCheck, t);
            tip.SetToolTip(alignCheck, "모든 모니터: 정각에 맞추면 1분 → 매분 0초, 30분 → 00분·30분에 효과가 시작돼요.");
            Disposed += delegate { tip.Dispose(); };
        }

        void OwnUnitLimits()
        {
            int u = Math.Max(0, ownUnit.SelectedIndex);
            decimal max = u == 0 ? 3600 : (u == 1 ? 10080 : 168);
            decimal min = u == 0 ? 30 : 1;
            ownNum.Maximum = max;
            if (ownNum.Value < min) ownNum.Value = min;
            ownNum.Minimum = min;
        }

        // 이 모니터의 값 → 칸 (따로가 아니면 지금 창 아래 간격을 흐리게 보여 줌)
        void LoadOwnInterval()
        {
            int sec = cur.OwnInterval > 0 ? cur.OwnInterval : IntervalSeconds();
            ownCheck.Checked = cur.OwnInterval > 0;
            int unit = sec % 3600 == 0 ? 2 : (sec % 60 == 0 ? 1 : 0);
            ownUnit.SelectedIndex = unit;
            OwnUnitLimits();
            ownNum.Value = Math.Max(ownNum.Minimum, Math.Min(ownNum.Maximum, sec / UnitSeconds[unit]));
        }

        // 창 아래 간격을 바꾸면 '따로'가 아닌 모니터 칸에도 같은 값 (흐리게)
        void ShowGlobalInOwn()
        {
            if (cur == null || ownCheck == null || ownCheck.Checked) return;
            bool was = loading;
            loading = true;
            try { LoadOwnInterval(); }
            finally { loading = was; }
        }

        // 칸 → 이 모니터의 값 (0 = 창 아래 간격을 따름)
        int ReadOwnInterval()
        {
            if (!ownCheck.Checked) return 0;
            int s = (int)ownNum.Value * UnitSeconds[Math.Max(0, ownUnit.SelectedIndex)];
            return ChangeClock.Clamp(s);
        }

        void UpdateOwnEnabled()
        {
            bool many = cfg.Monitors.Count > 1;
            bool apart = !many && !cfg.SameForAll;   // 6.9.7: 따로 설정해 두고 지금은 하나만 켬
            bool can = !cfg.SameForAll;
            ownCheck.Visible = many || apart;
            ownCheck.Enabled = can;
            bool own = can && ownCheck.Checked;
            interval.Visible = unitCombo.Visible = !own;   // 같은 자리: 공통 간격 칸 또는 이 모니터 칸
            ownNum.Visible = ownUnit.Visible = own;
            ownHint.Text = apart ? "꺼져 있는 모니터의 설정은 그대로 남아요"
                         : !many ? ""
                         : cfg.SameForAll ? "모든 모니터가 같이 써요 (같은 설정)"
                         : own ? "같이 바뀌는 모니터끼리만 이어서 흘러요"
                         : "모든 모니터가 같이 써요";
        }
    }
}
