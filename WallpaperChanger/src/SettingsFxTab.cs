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
    // 전환 효과: 효과·방향·시간·효과 목록·미리 보기 (6.9.0: '꾸미기' 탭 안)
    public partial class SettingsForm
    {
        // ---------------- 전환 효과 ----------------
        void BuildFxTab(Control pFx)
        {
            AddLabel(pFx, "전환 효과", 12, 16, 90);
            effectCombo = AddCombo(pFx, "effectCombo", EffectLabels, 106, 13, 112);
            effectCombo.MaxDropDownItems = 24;
            effectCombo.DropDownWidth = 250;
            effectCombo.DrawMode = DrawMode.OwnerDrawFixed;
            effectCombo.ItemHeight = 18;
            effectCombo.DrawItem += OnDrawEffectItem;
            dirCombo = AddCombo(pFx, "dirCombo", new string[] { "자동" }, 222, 13, 96);
            dirCombo.DropDownWidth = 320;
            dirCombo.DrawMode = DrawMode.OwnerDrawFixed;
            dirCombo.ItemHeight = 18;
            dirCombo.DrawItem += OnDrawDirItem;
            effectSecLabel = AddLabel(pFx, "길이", 322, 16, 30);
            effectSec = new NumericUpDown();
            effectSec.Name = "effectSec";
            effectSec.DecimalPlaces = 1;
            effectSec.Increment = 0.1M;
            effectSec.Minimum = 0.2M;
            effectSec.Maximum = 5M;
            effectSec.Location = new Point(352, 13);
            effectSec.Size = new Size(50, 23);
            effectSec.ValueChanged += OnEdited;
            pFx.Controls.Add(effectSec);
            effectSecUnit = AddLabel(pFx, "초", 404, 16, 18);
            effectPreviewBtn = AddButton(pFx, "미리보기", 106, 46, 112, 27);
            effectPreviewBtn.Name = "effectPreviewBtn";
            effectPreviewBtn.Click += OnPreviewEffect;
            Button addPic = AddButton(pFx, "+ 흑백 그림 넣기...", 222, 46, 150, 27);
            // 6.9.1: 전환 그림 폴더 (예전엔 '일반' 탭에 따로 있었음)
            Button picDir = AddButton(pFx, "그림 폴더", 376, 46, 106, 27);
            picDir.Name = "picDirBtn";
            picDir.Click += delegate { LumaMasks.EnsureSamples(); OpenFolder(LumaMasks.Folder); };
            addPic.Click += delegate
            {
                OverlayForm.AddTransitionPictures(this);
                string keepDir = dirValues[Math.Max(0, Math.Min(dirValues.Length - 1, dirCombo.SelectedIndex))];
                loading = true;
                try { FillDirCombo(EffectValues[Math.Max(0, effectCombo.SelectedIndex)], keepDir); }
                finally { loading = false; }
            };

            listLabel = AddLabel(pFx, "효과 목록", 12, 88, 90);
            listSummary = AddLabel(pFx, "", 106, 88, 250);
            listBtn = AddButton(pFx, "효과 선택...", 362, 84, 120, 27);
            listBtn.Name = "listBtn";
            listBtn.Click += OnPickPlaylist;

            tileFxLabel = AddLabel(pFx, "칸 효과", 12, 124, 90);
            tileFxCombo = AddCombo(pFx, "tileFxCombo", TileFxLabels, 106, 121, 140);
            tileFxHint = AddLabel(pFx, "여러 장 나란히일 때 칸마다 다른 효과", 252, 124, 236);
            tileFxHint.ForeColor = Color.FromArgb(110, 110, 110);

            // 6.9.1: 여러 모니터 (예전엔 창 맨 위) — 모든 모니터에 같이 씀
            flowLabel = AddLabel(pFx, "여러 모니터", 12, 160, 90);
            flowCombo = new ComboBox();
            flowCombo.Name = "flowCombo";
            flowCombo.DropDownStyle = ComboBoxStyle.DropDownList;
            flowCombo.Items.AddRange(FlowLabels);
            flowCombo.Location = new Point(106, 157);
            flowCombo.Size = new Size(212, 23);
            flowCombo.SelectedIndexChanged += delegate { if (!loading) { cfg.Flow = FlowValues[Math.Max(0, flowCombo.SelectedIndex)]; MarkDirty(); } };
            pFx.Controls.Add(flowCombo);
            flowHint = AddLabel(pFx, "모든 모니터에 같이 써요", 326, 160, 160);
            flowHint.ForeColor = Color.FromArgb(110, 110, 110);

            // 6.9.1: 안내는 두 줄로 (효과마다 방향은 효과 목록을 펼치면 보임)
            Label fxGuide = AddLabel(pFx,
                "효과 목록을 펼치면 효과마다 오른쪽에 방향 종류가 보여요.\n" +
                "방향을 '무작위'로 두면 바뀔 때마다 그 효과에 맞는 방향 중 하나가 나와요.", 12, 196, 470, 40);
            fxGuide.TextAlign = ContentAlignment.TopLeft;
            fxGuide.ForeColor = Color.FromArgb(90, 90, 90);
        }

        // 방향 목록을 효과에 맞게 채움 (want 가 없으면 자동)
        void FillDirCombo(string effect, string want)
        {
            TransitionFx.DirMenu(effect, out dirValues, out dirLabels);
            dirCombo.BeginUpdate();
            dirCombo.Items.Clear();
            foreach (string l in dirLabels) dirCombo.Items.Add(l.Split('|')[0]);
            dirCombo.EndUpdate();
            dirCombo.SelectedIndex = Math.Max(0, Array.IndexOf(dirValues, want));
        }

        // 효과 목록: 펼친 목록에는 오른쪽에 방향 종류, 무리가 바뀌는 곳에 가는 줄
        void OnDrawEffectItem(object sender, DrawItemEventArgs e)
        {
            e.DrawBackground();
            if (e.Index < 0 || e.Index >= EffectValues.Length) return;
            string v = EffectValues[e.Index];
            bool edit = (e.State & DrawItemState.ComboBoxEdit) != 0;
            bool sel = (e.State & DrawItemState.Selected) != 0;
            Color fore = sel ? SystemColors.HighlightText : SystemColors.ControlText;
            Rectangle r = e.Bounds;
            TextRenderer.DrawText(e.Graphics, EffectLabels[e.Index], e.Font, new Rectangle(r.X + 2, r.Y, r.Width - 2, r.Height), fore,
                                  TextFormatFlags.VerticalCenter | TextFormatFlags.Left | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPrefix);
            if (!edit)
            {
                string tag = TransitionFx.GroupLabel(v);
                if (tag.Length > 0)
                    TextRenderer.DrawText(e.Graphics, tag, e.Font, new Rectangle(r.X, r.Y, r.Width - 6, r.Height), sel ? fore : Color.FromArgb(120, 120, 120),
                                          TextFormatFlags.VerticalCenter | TextFormatFlags.Right | TextFormatFlags.NoPrefix);
                if (e.Index > 0 && TransitionFx.Group(EffectValues[e.Index - 1]) != TransitionFx.Group(v))
                    using (Pen p = new Pen(Color.FromArgb(200, 200, 200))) e.Graphics.DrawLine(p, r.Left + 2, r.Top, r.Right - 2, r.Top);
            }
            e.DrawFocusRectangle();
        }

        // 방향 목록: 펼친 목록에는 설명도
        void OnDrawDirItem(object sender, DrawItemEventArgs e)
        {
            e.DrawBackground();
            if (e.Index < 0 || e.Index >= dirLabels.Length) return;
            string[] parts = dirLabels[e.Index].Split('|');
            bool edit = (e.State & DrawItemState.ComboBoxEdit) != 0;
            bool sel = (e.State & DrawItemState.Selected) != 0;
            Color fore = sel ? SystemColors.HighlightText : SystemColors.ControlText;
            Rectangle r = e.Bounds;
            Size sz = TextRenderer.MeasureText(e.Graphics, parts[0], e.Font, new Size(1000, r.Height), TextFormatFlags.NoPrefix | TextFormatFlags.NoPadding);
            TextRenderer.DrawText(e.Graphics, parts[0], e.Font, new Rectangle(r.X + 2, r.Y, r.Width - 2, r.Height), fore,
                                  TextFormatFlags.VerticalCenter | TextFormatFlags.Left | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPrefix);
            if (!edit && parts.Length > 1)
                TextRenderer.DrawText(e.Graphics, "· " + parts[1], e.Font, new Rectangle(r.X + 10 + sz.Width, r.Y, Math.Max(10, r.Width - 12 - sz.Width), r.Height),
                                      sel ? fore : Color.FromArgb(120, 120, 120), TextFormatFlags.VerticalCenter | TextFormatFlags.Left | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPrefix);
            e.DrawFocusRectangle();
        }

        // ---------------- 미리보기 ----------------
        void UpdateListSummary()
        {
            if (cur == null) return;
            int n = TransitionFx.PlaylistOf(cur.Playlist).Length, all = TransitionFx.Playable.Length;
            listSummary.Text = (n == all ? "전체 " + all + "개" : all + "개 중 " + n + "개") + " · " +
                               (cur.PlaylistOrder == "Sequential" ? "차례대로" : "섞어서");
        }

        void OnPickPlaylist(object sender, EventArgs e)
        {
            if (cur == null) return;
            using (PlaylistForm f = new PlaylistForm(cur.Playlist, cur.PlaylistOrder))
            {
                if (f.ShowDialog(this) != DialogResult.OK) return;
                cur.Playlist = f.Playlist;
                cur.PlaylistOrder = f.Order;
                SyncShared();
                UpdateListSummary();
                MarkDirty();
            }
        }

        // 전환 효과 미리보기: 지금 보이는 화면 → 다른 사진으로, 고른 효과·길이 그대로
        //  6.10.1: 다음 사진을 다 읽은 뒤에 시작 (StartEffect). 예전엔 읽기를 시작하자마자 효과를 시작해서 앞뒤가 같은 사진이었음
        class EffectWait { public Bitmap From; public string Effect, Direction; public int Ms; }
        EffectWait effectWait;

        void OnPreviewEffect(object sender, EventArgs e)
        {
            if (cur == null || effectCombo.SelectedIndex <= 0) return;
            EffectWait w = new EffectWait();
            w.Effect = EffectValues[effectCombo.SelectedIndex];
            w.Direction = dirValues[Math.Max(0, Math.Min(dirValues.Length - 1, dirCombo.SelectedIndex))];
            w.Ms = (int)(effectSec.Value * 1000);
            try { w.From = RenderView(preview.MonitorBox().Size); } catch (Exception) { }
            if (w.From == null) return;
            RefreshPreview(true);   // 다음 사진 읽기 (따로 도는 일꾼에서)
            effectWait = w;
            previewHint.Text = "다음 사진을 읽고 있어요. 다 읽으면 효과가 시작돼요.";
        }

        // 다음 사진이 준비됨: 누를 때 보이던 화면 → 새 사진
        void StartEffect()
        {
            EffectWait w = effectWait;
            effectWait = null;
            if (w == null) return;
            Bitmap from = w.From, to = null;
            try
            {
                to = RenderView(from.Size);
                if (to == null) return;
                Bitmap a = from, b = to;
                from = null; to = null;   // 이제 미리보기 칸이 정리함
                bool fromList = w.Effect == "Random";
                if (fromList) w.Effect = TransitionFx.Pick(cur.Playlist, cur.PlaylistOrder, ref previewIndex);
                preview.PlayEffect(a, b, w.Effect, w.Direction, w.Ms, cur.Height > cur.Width, fromList);
            }
            catch (Exception) { }
            finally
            {
                if (from != null) from.Dispose();
                if (to != null) to.Dispose();
            }
        }

        // 읽는 사이에 다른 것을 골랐거나(모니터·사진·표시 방식) 창을 닫음
        void DropEffect()
        {
            if (effectWait != null) effectWait.From.Dispose();
            effectWait = null;
        }
    }
}
