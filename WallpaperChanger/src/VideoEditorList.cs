using System;
using System.Collections.Generic;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Threading;
using System.Windows.Forms;

namespace WallpaperChanger
{
    // 영상 구간 편집 창의 왼쪽 목록 (6.7.6)
    //  - 이름·길이·구간 수·수정한 날, 머리글을 누르면 정렬 (한 번 더 누르면 반대로, 세 번째는 처음 순서)
    //  - 영상 길이는 창이 뜬 뒤 뒤에서 하나씩 읽어 채움
    //  - 여러 영상 한 번에 나누기 (바꾸는 간격에 맞춰 / 직접 정한 길이)
    sealed class VideoRow
    {
        public string Path;
        public int Order;              // 처음 순서 (정렬을 풀면 이 순서)
        public DateTime Modified;      // 파일을 고친 날
        public double Length = -2;     // 초. -2 = 아직 모름, -1 = 못 읽음
    }

    public partial class VideoEditorForm
    {
        VideoRow RowOf(string v)
        {
            VideoRow r;
            if (rows.TryGetValue(v, out r)) return r;
            r = new VideoRow();
            r.Path = v;
            r.Order = rows.Count;
            try { r.Modified = File.GetLastWriteTime(v); } catch (Exception) { r.Modified = DateTime.MinValue; }
            rows[v] = r;
            return r;
        }

        static void SetText(ListViewItem it, int col, string text)
        {
            if (it.SubItems[col].Text != text) it.SubItems[col].Text = text;
        }

        // 길이 칸: 1시간 안쪽은 분:초, 넘으면 시:분:초
        public static string LengthText(double sec)
        {
            if (sec == -2) return "…";
            if (sec < 0) return "못 읽음";
            int t = (int)Math.Round(sec);
            if (t >= 3600) return (t / 3600) + ":" + (t / 60 % 60).ToString("00") + ":" + (t % 60).ToString("00");
            return (t / 60) + ":" + (t % 60).ToString("00");
        }

        void UpdateRow(ListViewItem it)
        {
            VideoRow r = (VideoRow)it.Tag;
            int n = ClipsOf(r.Path).Count;
            SetText(it, 0, Path.GetFileName(r.Path) + (dirty.Contains(r.Path) ? " *" : ""));
            SetText(it, 1, LengthText(r.Length));
            SetText(it, 2, n > 0 ? n.ToString() : "");
            SetText(it, 3, r.Modified == DateTime.MinValue ? "" : r.Modified.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture));
            string tip = r.Path + (r.Modified == DateTime.MinValue ? "" : "\n수정한 날 " + r.Modified.ToString("yyyy-MM-dd HH:mm", CultureInfo.InvariantCulture));
            if (it.ToolTipText != tip) it.ToolTipText = tip;
        }

        ListViewItem ItemOf(string v)
        {
            foreach (ListViewItem it in videoList.Items)
                if (string.Equals(((VideoRow)it.Tag).Path, v, StringComparison.OrdinalIgnoreCase)) return it;
            return null;
        }

        void SelectOnly(string v)
        {
            ListViewItem pick = ItemOf(v);
            if (pick == null) return;
            videoList.BeginUpdate();
            foreach (ListViewItem it in videoList.SelectedItems) if (it != pick) it.Selected = false;
            videoList.EndUpdate();
            pick.Selected = true;
            pick.Focused = true;
            pick.EnsureVisible();
        }

        // 이름 칸이 목록 폭을 채우게 (경계를 끌어 목록을 넓히면 이름이 더 보임)
        void FitNameColumn()
        {
            if (videoList.Columns.Count < 4) return;
            int others = videoList.Columns[1].Width + videoList.Columns[2].Width + videoList.Columns[3].Width;
            int w = videoList.ClientSize.Width - others - 2;
            int min = (int)(110 * DpiScale());
            if (w < min) w = min;
            if (Math.Abs(videoList.Columns[0].Width - w) > 1) videoList.Columns[0].Width = w;
        }

        float DpiScale()
        {
            float k = CurrentAutoScaleDimensions.Width / 96f;
            return k > 0.5f && k < 6 ? k : 1;
        }

        // 화면 배율(DPI)이 큰 PC 에서도 왼쪽 폭·최소 크기가 맞게 (창이 뜬 뒤 한 번)
        void FixLayout()
        {
            float k = DpiScale();
            try
            {
                int want = (int)Math.Round(380 * k);
                if (Math.Abs(split.SplitterDistance - want) > 2) split.SplitterDistance = want;
                split.Panel1MinSize = (int)Math.Round(180 * k);
                split.Panel2MinSize = (int)Math.Round(560 * k);
            }
            catch (Exception) { }
            MinimumSize = new Size((int)Math.Round(820 * k), (int)Math.Round(560 * k));
            FitNameColumn();
        }

        // ---------------- 정렬 ----------------
        void SortBy(int col)
        {
            if (col != sortCol) { sortCol = col; sortDir = 1; }
            else sortDir = sortDir == 1 ? -1 : (sortDir == -1 ? 0 : 1);
            for (int i = 0; i < videoList.Columns.Count; i++)
            {
                string t = videoList.Columns[i].Text.TrimEnd(' ', '▲', '▼');
                if (i == sortCol && sortDir != 0) t += sortDir > 0 ? " ▲" : " ▼";
                videoList.Columns[i].Text = t;
            }
            videoList.ListViewItemSorter = new RowSorter(this);
            videoList.Sort();
            if (videoList.FocusedItem != null) videoList.FocusedItem.EnsureVisible();
        }

        sealed class RowSorter : System.Collections.IComparer
        {
            readonly VideoEditorForm f;
            public RowSorter(VideoEditorForm owner) { f = owner; }

            public int Compare(object x, object y)
            {
                VideoRow a = (VideoRow)((ListViewItem)x).Tag, b = (VideoRow)((ListViewItem)y).Tag;
                int r = 0;
                if (f.sortDir != 0)
                {
                    switch (f.sortCol)
                    {
                        case 0: r = ListSorter.Natural(Path.GetFileName(a.Path), Path.GetFileName(b.Path)); break;
                        case 1: r = Known(a.Length, b.Length); break;
                        case 2: r = f.ClipsOf(a.Path).Count.CompareTo(f.ClipsOf(b.Path).Count); break;
                        case 3: r = a.Modified.CompareTo(b.Modified); break;
                    }
                    r *= f.sortDir;
                }
                return r != 0 ? r : a.Order.CompareTo(b.Order);
            }

            // 길이: 모르는 것·못 읽은 것은 늘 맨 뒤
            int Known(double a, double b)
            {
                bool ka = a >= 0, kb = b >= 0;
                if (ka && kb) return a.CompareTo(b);
                if (ka == kb) return 0;
                return (ka ? -1 : 1) * f.sortDir;   // 곱해서 뒤집혀도 맨 뒤에 남게
            }
        }

        // ---------------- 영상 길이 (뒤에서 읽기) ----------------
        void KnowLength(string v, double sec)
        {
            VideoRow r = RowOf(v);
            if (Math.Abs(r.Length - sec) < 0.001) return;
            r.Length = sec;
            ListViewItem it = ItemOf(v);
            if (it != null) UpdateRow(it);
            if (sortDir != 0 && sortCol == 1) videoList.Sort();
        }

        // 아직 길이를 모르는 영상을 하나씩 확인 (이미 확인한 영상은 기억해 둔 값이라 바로 나옴). 창을 닫으면 멈춤
        void StartLengthProbe()
        {
            if (Media.Video == null || (prober != null && prober.IsAlive)) return;
            List<string> todo = new List<string>();
            foreach (string v in videos) if (RowOf(v).Length == -2) todo.Add(v);
            if (todo.Count == 0) return;
            Thread t = new Thread(delegate ()
            {
                foreach (string v in todo)
                {
                    if (closing) return;
                    int w, h; double sec; string err;
                    bool ok = false;
                    try { ok = Media.Video.Probe(v, out w, out h, out sec, out err); } catch (Exception) { sec = 0; }
                    double got = ok && sec > 0 ? sec : -1;
                    if (closing) return;
                    try { BeginInvoke((Action)delegate { if (!closing && !IsDisposed) KnowLength(v, got); }); }
                    catch (Exception) { return; }
                }
            });
            t.IsBackground = true;
            t.Priority = ThreadPriority.BelowNormal;
            t.Name = "영상 길이 읽기";
            prober = t;
            t.Start();
        }

        // ---------------- 바꾸는 간격에 맞춰 나누기 ----------------
        void UpdateFitButton()
        {
            int sec = Interval();
            fitBtn.Visible = sec > 0;
            fitBtn.Text = "간격에 맞춤 (" + ConfigStore.IntervalText(sec) + ")";
        }

        // 길이 칸을 바꾸는 간격으로 (분으로 딱 떨어지면 분)
        void FillInterval()
        {
            int sec = Interval();
            if (sec <= 0) return;
            if (sec % 60 == 0 && sec / 60 <= (int)splitNum.Maximum) { splitNum.Value = Math.Max(splitNum.Minimum, sec / 60); splitUnit.SelectedIndex = 1; }
            else if (sec <= (int)splitNum.Maximum) { splitNum.Value = Math.Max(splitNum.Minimum, sec); splitUnit.SelectedIndex = 0; }
            else { MessageBox.Show(this, "바꾸는 간격이 너무 길어서 칸에 못 넣어요.", Text); return; }
            timeLabel.Text = "바꾸는 간격(" + ConfigStore.IntervalText(sec) + ")만큼씩 나눠요. '이 길이로 나누기'를 눌러 주세요.";
        }

        // ---------------- 여러 영상 한 번에 나누기 ----------------
        void OnBatchSplit(object sender, EventArgs e)
        {
            if (batchBusy) return;
            if (Media.Video == null || videos.Count == 0) { MessageBox.Show(this, "나눌 영상이 없어요.", Text); return; }
            // 목록에서 여러 개를 골라 두었으면 그것만 처음에 체크
            HashSet<string> picked = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            if (videoList.SelectedItems.Count > 1)
                foreach (ListViewItem it in videoList.SelectedItems) picked.Add(((VideoRow)it.Tag).Path);
            List<BatchSplitForm.Entry> list = new List<BatchSplitForm.Entry>();
            foreach (ListViewItem it in videoList.Items)   // 지금 보이는 순서대로
            {
                VideoRow r = (VideoRow)it.Tag;
                BatchSplitForm.Entry en = new BatchSplitForm.Entry();
                en.Path = r.Path;
                en.Length = r.Length;
                en.Clips = ClipsOf(r.Path).Count;
                en.Checked = picked.Count == 0 || picked.Contains(r.Path);
                list.Add(en);
            }
            List<string> chosen;
            double len;
            bool replace;
            using (BatchSplitForm f = new BatchSplitForm(list, Interval()))
            {
                if (f.ShowDialog(this) != DialogResult.OK) return;
                chosen = f.Chosen;
                len = f.LengthSec;
                replace = f.Replace;
            }
            if (chosen.Count == 0 || len <= 0) return;

            // 길이를 모르는 영상은 뒤에서 확인한 뒤 나눔 (그동안 창은 잠깐 못 씀)
            StopPlay();
            batchBusy = true;
            split.Enabled = false;
            UseWaitCursor = true;
            timeLabel.Text = "영상 길이 확인하는 중...";
            Dictionary<string, double> known = new Dictionary<string, double>(StringComparer.OrdinalIgnoreCase);
            foreach (string v in chosen) known[v] = RowOf(v).Length;
            Thread t = new Thread(delegate ()
            {
                int i = 0;
                foreach (string v in chosen)
                {
                    i++;
                    if (closing) return;
                    if (known[v] >= 0) continue;
                    int w, h; double sec; string err;
                    bool ok = false;
                    try { ok = Media.Video.Probe(v, out w, out h, out sec, out err); } catch (Exception) { sec = 0; }
                    known[v] = ok && sec > 0 ? sec : -1;
                    int n = i;
                    try { BeginInvoke((Action)delegate { if (!closing) timeLabel.Text = "영상 길이 확인하는 중... " + n + " / " + chosen.Count; }); } catch (Exception) { return; }
                }
                try { BeginInvoke((Action)delegate { if (!closing && !IsDisposed) FinishBatch(chosen, known, len, replace); }); }
                catch (Exception) { }
            });
            t.IsBackground = true;
            t.Name = "여러 영상 나누기";
            t.Start();
        }

        void FinishBatch(List<string> chosen, Dictionary<string, double> known, double len, bool replace)
        {
            int done = 0, segs = 0, shortOnes = 0, kept = 0, failed = 0;
            try
            {
                foreach (string v in chosen)
                {
                    double dur = known[v];
                    if (dur >= 0) KnowLength(v, dur);
                    if (dur <= 0) { failed++; continue; }
                    List<VideoClip> parts = SplitEvenly(0, dur, len, 1);
                    if (parts.Count <= 1) { shortOnes++; continue; }   // 한 구간 = 영상 전체와 같음 → 그대로 둠
                    List<VideoClip> l = ClipsOf(v);
                    if (l.Count > 0 && !replace) { kept++; continue; }
                    l.Clear();
                    l.AddRange(parts);
                    dirty.Add(v);
                    done++;
                    segs += parts.Count;
                }
            }
            finally
            {
                batchBusy = false;
                split.Enabled = true;
                UseWaitCursor = false;
            }
            RefreshVideoList();
            if (video != null) ShowSegments();
            ShowTime();
            List<string> lines = new List<string>();
            lines.Add(done > 0 ? "영상 " + done + "개를 " + ConfigStore.IntervalText((int)Math.Round(len)) + "씩, 구간 " + segs + "개로 나눴어요." : "새로 나눈 영상이 없어요.");
            if (shortOnes > 0) lines.Add("나눌 길이보다 짧아서 그대로 둔 영상: " + shortOnes + "개");
            if (kept > 0) lines.Add("구간이 이미 있어서 건너뛴 영상: " + kept + "개");
            if (failed > 0) lines.Add("길이를 못 읽은 영상: " + failed + "개");
            if (done > 0) lines.Add("\n'저장'을 눌러야 바탕화면에 쓰여요.");
            MessageBox.Show(this, string.Join("\n", lines.ToArray()), Text, MessageBoxButtons.OK, MessageBoxIcon.Information);
        }
    }
}
