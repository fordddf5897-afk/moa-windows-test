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
    // 글귀 고치기: 글귀 파일을 메모장 없이 프로그램 안에서 고침 + 이모티콘 고르기
    //  파일 형식은 그대로 (한 줄에 글귀 하나, # 로 시작하는 줄은 건너뜀, \n = 글귀 안에서 줄 바꿈)
    //  꺼 둔 글귀는 맨 앞에 "# (꺼 둠) " 을 붙여 저장 (메모장으로 봐도 알 수 있게). 다른 # 줄은 그대로 둠
    // ------------------------------------------------------------------
    public class QuoteEditorForm : ThemedForm
    {
        public const string OffMark = "# (꺼 둠) ";
        const string NewHeader = "# 바탕화면 글귀 - 한 줄에 하나씩. # 로 시작하는 줄은 건너뛰어요.";

        class Entry
        {
            public string Text = "";
            public bool On = true;
            public List<string> Before = new List<string>();   // 이 글귀 바로 위의 # 줄·빈 줄 (그대로 둠)
        }

        readonly string path, fontName;
        readonly bool existed;
        readonly List<string> header = new List<string>(), tail = new List<string>();
        readonly List<Entry> entries = new List<Entry>();
        readonly ListView list = new ListView();
        readonly RichTextBox edit = new RichEdit50();     // 글자마다 색을 보여 주는 칸 (윈도우 서식 입력칸)
        readonly Panel preview = new Panel();
        readonly System.Windows.Forms.Timer syncTimer = new System.Windows.Forms.Timer(), previewTimer = new System.Windows.Forms.Timer();
        OverlayLayer previewLayer;
        int previewSlot;
        bool emojiColor = true;   // 이 칸의 이모지를 원래 색으로 그리는지 (알림 글용)
        readonly ComboBox emojiMode = new ComboBox();   // 이 글귀의 이모지 색 (칸 설정대로 / 원래 색 / 글귀 색)
        static readonly string[] EmojiModeValues = { "", "Color", "Style" };
        Bitmap previewBmp;
        readonly Image previewBack;
        ColorFont gridFont;   // 이모티콘 판의 색 이모지 (창을 닫으면 닫음)
        bool editDirty;
        static readonly Color TextFore = Color.FromArgb(214, 218, 228), TextBack = Color.FromArgb(38, 40, 52);
        static readonly Color[] Palette = {
            Color.FromArgb(255, 95, 162), Color.FromArgb(255, 77, 77), Color.FromArgb(255, 159, 67), Color.FromArgb(255, 216, 77),
            Color.FromArgb(76, 217, 138), Color.FromArgb(76, 201, 255), Color.FromArgb(91, 124, 255), Color.FromArgb(176, 124, 255), Color.White };
        static readonly string[] PaletteNames = { "핑크", "빨강", "주황", "노랑", "초록", "하늘", "파랑", "보라", "흰색" };

        [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr h, int msg, IntPtr w, IntPtr l);
        readonly Label countLabel = new Label(), glyphLabel = new Label();
        readonly TabControl tabs = new ModernTabs();
        readonly TextBox searchBox = new TextBox();
        readonly System.Windows.Forms.Timer searchTimer = new System.Windows.Forms.Timer();
        readonly ToolTip tip = new ToolTip();
        CharGrid recentGrid, searchGrid;
        TabPage searchPage, lastPage;
        readonly List<string> recent = new List<string>();
        Entry curEntry;                                       // 고치는 글귀 (한 줄만 선택했을 때)
        readonly List<Entry> picked = new List<Entry>();      // 선택한 글귀 모두 (파일에 있는 차례)
        ListViewItem curItem;
        bool loading, dirty;
        Button upBtn, downBtn, delBtn;
        public bool Saved;   // 한 번이라도 저장했는지

        static string RecentPath { get { return Path.Combine(AppInfo.Dir, "이모티콘 최근.txt"); } }

        public QuoteEditorForm(string path, string fontName, string slotInfo) : this(path, fontName, slotInfo, null, 0, 0, 0, null) { }

        // spec·slot·monW·monH: 미리보기를 그 칸의 글꼴·크기·스타일·모양 그대로 (spec 이 없으면 미리보기 없음)
        public QuoteEditorForm(string path, string fontName, string slotInfo, OverlaySpec spec, int slot, int monW, int monH, Image backdrop)
        {
            this.path = path;
            previewBack = backdrop;
            previewSlot = slot;
            if (spec != null && monW > 0 && monH > 0)
            {
                try
                {
                    OverlaySpec o = spec.Clone();
                    if (slot >= 0 && slot < o.Quotes.Count) emojiColor = o.Quotes[slot].Emoji != "Style";
                    o.Decos.Clear();
                    o.Normalize();
                    previewLayer = new OverlayLayer(monW, monH, o);
                }
                catch (Exception) { previewLayer = null; }
            }
            this.fontName = fontName ?? "";
            existed = File.Exists(path);
            Text = "글귀 고치기 - " + Path.GetFileName(path);
            Font = new Font("Malgun Gothic", 9f);
            AutoScaleDimensions = new SizeF(96F, 96F);
            AutoScaleMode = AutoScaleMode.Dpi;
            FormBorderStyle = FormBorderStyle.Sizable;
            MaximizeBox = true; MinimizeBox = false;
            ShowIcon = false; ShowInTaskbar = false;
            StartPosition = FormStartPosition.CenterParent;
            ClientSize = new Size(640, 790);
            MinimumSize = new Size(580, 720);
            KeyPreview = true;

            Label info = new Label();
            info.Text = "파일: " + Path.GetFileName(path) + (existed ? "" : " (저장하면 새로 만들어요)") + (string.IsNullOrEmpty(slotInfo) ? "" : "  ·  " + slotInfo);
            info.Location = new Point(12, 10); info.Size = new Size(500, 20); info.AutoEllipsis = true; info.UseMnemonic = false;
            info.Anchor = AnchorStyles.Top | AnchorStyles.Left | AnchorStyles.Right;
            Controls.Add(info);
            LinkLabel np = new LinkLabel();
            np.Text = "메모장으로 열기";
            np.AutoSize = true;
            np.Anchor = AnchorStyles.Top | AnchorStyles.Right;
            np.Location = new Point(628 - np.PreferredWidth, 10);
            np.LinkClicked += delegate { OpenInNotepad(); };
            Controls.Add(np);

            list.View = View.Details; list.FullRowSelect = true; list.CheckBoxes = true;
            list.HideSelection = false; list.GridLines = false;
            list.Location = new Point(12, 34); list.Size = new Size(616, 156);
            list.Anchor = AnchorStyles.Top | AnchorStyles.Bottom | AnchorStyles.Left | AnchorStyles.Right;
            list.Columns.Add("번호", 52, HorizontalAlignment.Right);
            list.Columns.Add("글귀", 540);
            PickRows.Attach(list, OnSelect);   // 6.9.8: 드래그로 여러 줄
            list.ItemChecked += delegate (object s, ItemCheckedEventArgs e)
            {
                if (loading || !Visible) return;   // 목록을 채울 때 생기는 알림은 무시
                Entry en = e.Item.Tag as Entry;
                if (en == null || en.On == e.Item.Checked) return;
                en.On = e.Item.Checked;
                e.Item.ForeColor = en.On ? Theme.Text : Theme.Muted;
                dirty = true; UpdateCount();
            };
            DeleteKey.Attach(list, DeleteQuestion, DeleteEntry);   // 6.9.4: 다른 목록처럼 한 번 물어봄 (예전엔 바로 지움)
            list.DoubleClick += delegate { edit.Focus(); };
            list.Resize += delegate { FitColumn(); };
            Controls.Add(list);
            ListSorter.Attach(list);

            int y = 196;
            AtBottom(MakeBtn("+ 새 글귀", 12, y, 92, delegate { AddEntry(); }));
            delBtn = AtBottom(MakeBtn("지우기", 108, y, 70, delegate { if (picked.Count < 2 || MessageBox.Show(this, DeleteQuestion(), Text, MessageBoxButtons.YesNo, MessageBoxIcon.Question) == DialogResult.Yes) DeleteEntry(); }));   // 여러 줄이면 한 번 물어봄
            upBtn = AtBottom(MakeBtn("▲ 위로", 182, y, 72, delegate { MoveEntry(-1); }));
            downBtn = AtBottom(MakeBtn("▼ 아래로", 258, y, 80, delegate { MoveEntry(1); }));
            countLabel.Location = new Point(344, y + 5); countLabel.Size = new Size(284, 20);
            countLabel.TextAlign = ContentAlignment.TopRight; countLabel.ForeColor = Color.FromArgb(100, 100, 100);
            countLabel.Anchor = AnchorStyles.Bottom | AnchorStyles.Right;
            Controls.Add(countLabel);

            y = 228;
            Label el = new Label();
            el.Text = "선택한 글귀  (Enter: 글귀 안에서 줄 바꿈 · Ctrl+Enter: 새 글귀 · 체크를 끄면 바탕화면에 안 나와요)";
            el.Location = new Point(12, y); el.Size = new Size(616, 18); el.AutoEllipsis = true;
            el.ForeColor = Color.FromArgb(90, 90, 90);
            el.Anchor = AnchorStyles.Bottom | AnchorStyles.Left | AnchorStyles.Right;
            Controls.Add(el);
            edit.Multiline = true; edit.AcceptsTab = false; edit.DetectUrls = false;
            edit.ScrollBars = RichTextBoxScrollBars.Vertical;
            edit.BackColor = TextBack; edit.ForeColor = TextFore;
            edit.Font = new Font("Malgun Gothic", 11f);
            edit.Location = new Point(12, y + 19); edit.Size = new Size(616, 58);
            edit.Anchor = AnchorStyles.Bottom | AnchorStyles.Left | AnchorStyles.Right;
            edit.TextChanged += delegate { OnEdit(); };
            edit.KeyDown += delegate (object s, KeyEventArgs e)
            {
                if (e.Control && e.KeyCode == Keys.Enter) { e.SuppressKeyPress = true; AddEntry(); }
                // 붙여넣기는 글자만 (다른 곳의 글꼴·크기는 가져오지 않음)
                if ((e.Control && e.KeyCode == Keys.V) || (e.Shift && e.KeyCode == Keys.Insert))
                {
                    e.SuppressKeyPress = true; e.Handled = true;
                    try { if (Clipboard.ContainsText()) edit.SelectedText = Clipboard.GetText().Replace("\r\n", "\n").Replace('\r', '\n'); } catch (Exception) { }
                }
            };
            Controls.Add(edit);
            syncTimer.Interval = 250;
            syncTimer.Tick += delegate { syncTimer.Stop(); SyncEntry(); };
            previewTimer.Interval = 300;
            previewTimer.Tick += delegate { previewTimer.Stop(); RenderPreview(); };

            // 글자 색: 글자를 골라(끌어서) 누르면 그 글자만 색이 바뀜
            y = 310;
            Label cl = new Label();
            cl.Text = "글자 색"; cl.Location = new Point(12, y + 4); cl.Size = new Size(50, 20);
            cl.Anchor = AnchorStyles.Bottom | AnchorStyles.Left;
            Controls.Add(cl);
            ToolTip colorTip = new ToolTip();
            for (int k = 0; k < Palette.Length; k++)
            {
                Color c = Palette[k];
                Button b = new Button();
                b.FlatStyle = FlatStyle.Flat; b.FlatAppearance.BorderColor = Color.FromArgb(150, 150, 150);
                b.BackColor = c; b.Location = new Point(62 + k * 26, y + 1); b.Size = new Size(22, 22);
                b.Anchor = AnchorStyles.Bottom | AnchorStyles.Left;
                b.TabStop = false;
                b.Click += delegate { ApplyColor(c); };
                colorTip.SetToolTip(b, PaletteNames[k]);
                Controls.Add(b);
            }
            Button plain = MakeBtn("원래 색", 300, y, 66, delegate { ApplyColor(Color.Empty); });
            plain.Height = 24; plain.Anchor = AnchorStyles.Bottom | AnchorStyles.Left;
            colorTip.SetToolTip(plain, "선택한 글자를 글귀 스타일 색으로 되돌려요");
            Button more = MakeBtn("다른 색...", 370, y, 76, delegate
            {
                using (ColorDialog d = new ColorDialog())
                {
                    d.FullOpen = true;
                    if (d.ShowDialog(this) == DialogResult.OK) ApplyColor(Color.FromArgb(255, d.Color));
                }
            });
            more.Height = 24; more.Anchor = AnchorStyles.Bottom | AnchorStyles.Left;
            Label ch = new Label();
            ch.Text = "글자를 선택하고 눌러요";
            ch.Location = new Point(452, y + 4); ch.Size = new Size(176, 20); ch.AutoEllipsis = true;
            ch.ForeColor = Color.FromArgb(110, 110, 110);
            ch.Anchor = AnchorStyles.Bottom | AnchorStyles.Left | AnchorStyles.Right;
            Controls.Add(ch);

            // 이 글귀만 이모지 색 따로 (파일에는 글귀 앞에 [이모지:원래색] / [이모지:글귀색])
            Label eml = new Label();
            eml.Text = "이 글귀 이모지"; eml.Location = new Point(12, 341); eml.Size = new Size(104, 20);
            eml.Anchor = AnchorStyles.Bottom | AnchorStyles.Left;
            Controls.Add(eml);
            emojiMode.DropDownStyle = ComboBoxStyle.DropDownList;
            emojiMode.Items.AddRange(new object[] { "칸 설정대로 (" + (emojiColor ? "원래 색" : "글귀 색") + ")", "원래 색", "글귀 색" });
            emojiMode.SelectedIndex = 0;
            emojiMode.Location = new Point(118, 338); emojiMode.Size = new Size(150, 23);
            emojiMode.Anchor = AnchorStyles.Bottom | AnchorStyles.Left;
            emojiMode.SelectedIndexChanged += delegate
            {
                if (loading || curEntry == null) return;
                SyncEntry();
                string nt = QuoteMarkup.WithEmojiMode(curEntry.Text, EmojiModeValues[Math.Max(0, emojiMode.SelectedIndex)]);
                if (nt == curEntry.Text) return;
                curEntry.Text = nt;
                dirty = true;
                ShowGlyphs();
                SchedulePreview();
            };
            Controls.Add(emojiMode);
            glyphLabel.Location = new Point(276, 341); glyphLabel.Size = new Size(352, 18); glyphLabel.AutoEllipsis = true;
            glyphLabel.Anchor = AnchorStyles.Bottom | AnchorStyles.Left | AnchorStyles.Right;
            Controls.Add(glyphLabel);

            // 미리보기 (이 칸의 글꼴·크기·스타일·모양·이모지 색 그대로)
            preview.Location = new Point(12, 366); preview.Size = new Size(616, 112);
            preview.Anchor = AnchorStyles.Bottom | AnchorStyles.Left | AnchorStyles.Right;
            preview.BackColor = TextBack;
            typeof(Panel).GetProperty("DoubleBuffered", System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic).SetValue(preview, true, null);
            preview.Paint += delegate (object s, PaintEventArgs e) { PaintPreview(e.Graphics); };
            preview.Resize += delegate { preview.Invalidate(); };
            Controls.Add(preview);

            Label sl = new Label();
            sl.Text = "이모티콘 검색"; sl.Location = new Point(12, 489); sl.Size = new Size(84, 20);
            sl.Anchor = AnchorStyles.Bottom | AnchorStyles.Left;
            Controls.Add(sl);
            searchBox.Location = new Point(98, 486); searchBox.Size = new Size(200, 23);
            searchBox.Anchor = AnchorStyles.Bottom | AnchorStyles.Left;
            searchTimer.Interval = 250;
            searchTimer.Tick += delegate { searchTimer.Stop(); DoSearch(); };
            searchBox.TextChanged += delegate { searchTimer.Stop(); searchTimer.Start(); };
            searchBox.KeyDown += delegate (object s, KeyEventArgs e)
            {
                if (e.KeyCode == Keys.Enter) { e.SuppressKeyPress = true; searchTimer.Stop(); DoSearch(); }
                if (e.KeyCode == Keys.Escape && searchBox.TextLength > 0) { e.SuppressKeyPress = true; searchBox.Text = ""; }
            };
            Controls.Add(searchBox);
            Label sh = new Label();
            sh.Text = "이름으로 검색해요 (예: 고양이, 별, 케이크, 18금)";
            sh.Location = new Point(304, 489); sh.Size = new Size(324, 20); sh.AutoEllipsis = true;
            sh.ForeColor = Color.FromArgb(110, 110, 110);
            sh.Anchor = AnchorStyles.Bottom | AnchorStyles.Left | AnchorStyles.Right;
            Controls.Add(sh);
            tabs.Location = new Point(12, 514); tabs.Size = new Size(616, 210);
            tabs.Multiline = true;
            tabs.Anchor = AnchorStyles.Bottom | AnchorStyles.Left | AnchorStyles.Right;
            tabs.SelectedIndexChanged += delegate { EnsureFilled(tabs.SelectedTab); };
            Controls.Add(tabs);
            LoadRecent();
            try { gridFont = ColorFont.Open(); } catch (Exception) { gridFont = null; }
            BuildEmojiTabs();

            Label hint = new Label();
            hint.Text = "저장하면 바탕화면에도 반영돼요 (다음 글귀부터).";
            hint.Location = new Point(12, 756); hint.Size = new Size(400, 20);
            hint.ForeColor = Color.FromArgb(110, 110, 110);
            hint.Anchor = AnchorStyles.Bottom | AnchorStyles.Left;
            Controls.Add(hint);
            Button save = MakeBtn("저장", 440, 752, 90, delegate { if (SaveFile()) { DialogResult = DialogResult.OK; Close(); } });
            Theme.Primary(save);
            save.Anchor = AnchorStyles.Bottom | AnchorStyles.Right;
            Button cancel = MakeBtn("취소", 538, 752, 90, delegate { Close(); });
            cancel.Anchor = AnchorStyles.Bottom | AnchorStyles.Right;
            AcceptButton = null;
            CancelButton = cancel;

            LoadFile();
            Fill(entries.Count > 0 ? entries[0] : null);
            if (entries.Count == 0) AddEntry();
            FitColumn();
        }

        Button MakeBtn(string text, int x, int y, int w, EventHandler click)
        {
            Button b = new Button();
            b.Text = text; b.Location = new Point(x, y); b.Size = new Size(w, 27);
            b.Click += click;
            Controls.Add(b);
            return b;
        }

        static Button AtBottom(Button b) { b.Anchor = AnchorStyles.Bottom | AnchorStyles.Left; return b; }

        void FitColumn()
        {
            if (list.Columns.Count < 2) return;
            int w = list.ClientSize.Width - list.Columns[0].Width - 4;
            if (w > 120) list.Columns[1].Width = w;
        }

        protected override void OnShown(EventArgs e)
        {
            base.OnShown(e);
            edit.Focus();
            edit.SelectionStart = edit.TextLength;
        }

        protected override void OnKeyDown(KeyEventArgs e)
        {
            if (e.Control && e.KeyCode == Keys.S) { e.SuppressKeyPress = true; SyncEntry(); if (SaveFile()) Text = "글귀 고치기 - " + Path.GetFileName(path) + " (저장했어요)"; return; }
            base.OnKeyDown(e);
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            SyncEntry();
            if (DialogResult != DialogResult.OK && dirty)
            {
                DialogResult r = MessageBox.Show(this, "고친 글귀를 저장할까요?", "글귀 고치기", MessageBoxButtons.YesNoCancel, MessageBoxIcon.Question);
                if (r == DialogResult.Cancel) { e.Cancel = true; return; }
                if (r == DialogResult.Yes && !SaveFile()) { e.Cancel = true; return; }
            }
            base.OnFormClosing(e);
        }

        // ---- 파일 읽기·쓰기
        bool readFailed;   // 6.9.7: 못 읽은 채로 저장하면 있던 글귀가 모두 지워지므로 저장하지 않음

        void LoadFile()
        {
            if (!existed) return;
            string[] lines;
            try { lines = File.ReadAllLines(path); }
            catch (Exception ex) { readFailed = true; MessageBox.Show(this, "글귀 파일을 읽지 못했어요: " + ex.Message, Text); return; }
            List<string> pending = new List<string>();
            bool seen = false;
            foreach (string raw in lines)
            {
                string t = raw.Trim();
                Entry e = null;
                if (t.StartsWith(OffMark.TrimEnd())) { e = new Entry(); e.On = false; e.Text = Unescape(t.Substring(OffMark.TrimEnd().Length).Trim()); }
                else if (t.Length == 0 || t.StartsWith("#")) { if (seen) pending.Add(raw); else header.Add(raw); continue; }
                else { e = new Entry(); e.Text = Unescape(t); }
                e.Before = pending; pending = new List<string>();
                entries.Add(e);
                seen = true;
            }
            tail.AddRange(pending);
        }

        static string Unescape(string t) { return t.Replace("\\n", "\n"); }

        // 글귀 → 파일 한 줄 (줄 바꿈은 \n, 앞뒤 빈칸·빈 줄 정리, # 로 시작하면 ＃ 로)
        static string Escape(string text)
        {
            List<string> parts = new List<string>();
            foreach (string p in text.Replace("\r\n", "\n").Replace('\r', '\n').Split('\n')) parts.Add(p.Trim());
            while (parts.Count > 0 && parts[0].Length == 0) parts.RemoveAt(0);
            while (parts.Count > 0 && parts[parts.Count - 1].Length == 0) parts.RemoveAt(parts.Count - 1);
            string s = string.Join("\\n", parts.ToArray());
            if (s.StartsWith("#")) s = "＃" + s.Substring(1);
            return s;
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing)
            {
                syncTimer.Dispose(); previewTimer.Dispose(); searchTimer.Dispose();
                if (previewBmp != null) { previewBmp.Dispose(); previewBmp = null; }
                if (gridFont != null) { gridFont.Dispose(); gridFont = null; }
            }
            base.Dispose(disposing);
        }

        bool SaveFile()
        {
            if (readFailed)
            {
                MessageBox.Show(this, "글귀 파일을 읽지 못한 상태라 저장하지 않았어요 (있던 글귀가 지워져요).\n이 창을 닫고 다시 열어 주세요.", Text, MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return false;
            }
            SyncEntry();
            List<string> lines = new List<string>(header);
            if (!existed && lines.Count == 0) lines.Add(NewHeader);
            foreach (Entry e in entries)
            {
                lines.AddRange(e.Before);
                string t = Escape(e.Text);
                if (t.Length == 0) continue;
                lines.Add((e.On ? "" : OffMark) + t);
            }
            lines.AddRange(tail);
            try
            {
                SafeFile.Write(Path.GetFullPath(path), string.Join("\r\n", lines.ToArray()) + "\r\n", new System.Text.UTF8Encoding(true), false, true);   // 6.9.7: 한 번에 바꿔치기
            }
            catch (Exception ex) { MessageBox.Show(this, "저장하지 못했어요: " + ex.Message, Text); return false; }
            dirty = false;
            Saved = true;
            return true;
        }

        void OpenInNotepad()
        {
            SyncEntry();
            if (dirty)
            {
                DialogResult r = MessageBox.Show(this, "고친 것을 먼저 저장하고 메모장으로 열까요?", "글귀 고치기", MessageBoxButtons.YesNoCancel, MessageBoxIcon.Question);
                if (r == DialogResult.Cancel) return;
                if (r == DialogResult.Yes && !SaveFile()) return;
                if (r == DialogResult.No) dirty = false;
            }
            else if (!File.Exists(path) && !SaveFile()) return;
            try { Process.Start("notepad.exe", "\"" + path + "\""); } catch (Exception) { }
            DialogResult = Saved ? DialogResult.OK : DialogResult.Cancel;
            Close();
        }

        // ---- 목록
        static string Display(string text) { return QuoteMarkup.Strip(text).Replace("\r\n", "\n").Replace("\n", " ↵ "); }

        void Fill(Entry select) { Fill(select == null ? new List<Entry>() : new List<Entry> { select }); }

        void Fill(List<Entry> select)
        {
            loading = true;
            list.BeginUpdate();
            try
            {
                list.Items.Clear();
                curItem = null;
                for (int i = 0; i < entries.Count; i++)
                {
                    Entry e = entries[i];
                    ListViewItem it = new ListViewItem((i + 1).ToString());
                    it.SubItems.Add(Display(e.Text));
                    it.Name = i.ToString("D6");   // 원래 순서 (정렬을 풀면 이 순서)
                    it.Tag = e;
                    it.Checked = e.On;
                    if (!e.On) it.ForeColor = Color.Gray;
                    list.Items.Add(it);
                }
                if (list.ListViewItemSorter != null) list.Sort();
            }
            finally { list.EndUpdate(); }
            if (select.Count == 0 && entries.Count > 0) select = new List<Entry> { entries[0] };
            curEntry = null;
            ListViewItem first = null;
            foreach (ListViewItem it in list.Items)
                if (select.Contains(it.Tag as Entry)) { it.Selected = true; if (first == null) first = it; }
            if (first != null) { first.Focused = true; first.EnsureVisible(); }
            loading = false;
            OnSelect();
            UpdateCount();
        }

        void OnSelect()
        {
            if (loading) return;
            SyncEntry();   // 앞에서 고치던 글귀를 먼저 담아 둠
            picked.Clear();
            foreach (ListViewItem s in list.SelectedItems) if (s.Tag is Entry) picked.Add((Entry)s.Tag);
            if (picked.Count > 1) picked.Sort(delegate (Entry a, Entry b) { return entries.IndexOf(a).CompareTo(entries.IndexOf(b)); });
            ListViewItem it = list.SelectedItems.Count == 1 ? list.SelectedItems[0] : null;   // 여러 줄이면 고치는 칸은 비워 둠
            curItem = it;
            curEntry = it == null ? null : it.Tag as Entry;
            SetRich(curEntry == null ? "" : curEntry.Text);
            edit.Enabled = curEntry != null;
            loading = true;
            try { emojiMode.SelectedIndex = Math.Max(0, Array.IndexOf(EmojiModeValues, curEntry == null ? "" : QuoteMarkup.EmojiMode(curEntry.Text))); emojiMode.Enabled = curEntry != null; }
            finally { loading = false; }
            SchedulePreview();
            delBtn.Enabled = picked.Count > 0;
            upBtn.Enabled = picked.Count > 0 && entries.IndexOf(picked[0]) > 0;
            downBtn.Enabled = picked.Count > 0 && entries.IndexOf(picked[picked.Count - 1]) < entries.Count - 1;
            ShowGlyphs();
        }

        void OnEdit()
        {
            if (loading || curEntry == null) return;
            editDirty = true;
            syncTimer.Stop(); syncTimer.Start();
        }

        // 입력칸(글자 + 글자마다 색) → 지금 글귀 (색 표시 [#색]...[/] 로)
        void SyncEntry()
        {
            if (!editDirty || curEntry == null) return;
            editDirty = false;
            syncTimer.Stop();
            string nr = QuoteMarkup.WithEmojiMode(ReadRich(), QuoteMarkup.EmojiMode(curEntry.Text));   // 이모지 색 표시는 그대로
            if (nr == curEntry.Text) return;   // 실제로 바뀐 것이 없음
            curEntry.Text = nr;
            dirty = true;
            if (curItem != null && curItem.SubItems.Count > 1) curItem.SubItems[1].Text = Display(curEntry.Text);
            UpdateCount();
            ShowGlyphs();
            SchedulePreview();
        }

        static bool SameColor(Color a, Color b) { return a.R == b.R && a.G == b.G && a.B == b.B; }

        // 글귀(색 표시 포함) → 입력칸
        void SetRich(string raw)
        {
            Color[] cols;
            string plain = QuoteMarkup.Parse(raw ?? "", out cols);
            loading = true;
            SendMessage(edit.Handle, 0x000B, IntPtr.Zero, IntPtr.Zero);   // 그리기 멈춤
            try
            {
                edit.Text = plain;
                edit.SelectAll();
                edit.SelectionColor = TextFore;
                if (cols != null)
                {
                    int i = 0;
                    while (i < plain.Length)
                    {
                        int j = i + 1;
                        while (j < plain.Length && cols[j].ToArgb() == cols[i].ToArgb() && cols[j].IsEmpty == cols[i].IsEmpty) j++;
                        if (!cols[i].IsEmpty) { edit.Select(i, j - i); edit.SelectionColor = cols[i]; }
                        i = j;
                    }
                }
                edit.Select(edit.TextLength, 0);   // 이모티콘은 글귀 끝에 들어가게
                edit.SelectionColor = TextFore;
            }
            finally
            {
                SendMessage(edit.Handle, 0x000B, new IntPtr(1), IntPtr.Zero);
                edit.Invalidate();
                loading = false;
            }
            editDirty = false;
        }

        // 입력칸 → 글귀 (색 표시 포함)
        string ReadRich()
        {
            string plain = edit.Text.Replace("\r\n", "\n").Replace('\r', '\n');
            if (plain.Length == 0) return "";
            int ss = edit.SelectionStart, sl = edit.SelectionLength;
            Color[] cols = new Color[plain.Length];
            bool any = false;
            bool was = loading;
            loading = true;
            SendMessage(edit.Handle, 0x000B, IntPtr.Zero, IntPtr.Zero);
            try
            {
                int[] el;
                try { el = System.Globalization.StringInfo.ParseCombiningCharacters(plain); }
                catch (Exception) { el = new int[plain.Length]; for (int i = 0; i < el.Length; i++) el[i] = i; }
                for (int k = 0; k < el.Length; k++)
                {
                    int a = el[k], len = (k + 1 < el.Length ? el[k + 1] : plain.Length) - a;
                    if (plain[a] == '\n') continue;
                    edit.Select(a, len);
                    Color c = edit.SelectionColor;
                    if (c.IsEmpty || c.A == 0 || SameColor(c, TextFore)) continue;
                    for (int j = 0; j < len; j++) cols[a + j] = Color.FromArgb(255, c.R, c.G, c.B);
                    any = true;
                }
            }
            finally
            {
                edit.Select(ss, sl);
                SendMessage(edit.Handle, 0x000B, new IntPtr(1), IntPtr.Zero);
                edit.Invalidate();
                loading = was;
            }
            return QuoteMarkup.Build(plain, any ? cols : null);
        }

        // 고른 글자 색 (Color.Empty = 원래 색). 고른 글자가 없으면 이제부터 쓸 글자 색
        void ApplyColor(Color c)
        {
            if (curEntry == null) return;
            edit.SelectionColor = c.IsEmpty ? TextFore : c;
            edit.Focus();
            editDirty = true;
            if (edit.SelectionLength > 0) SyncEntry();
        }

        // ---- 미리보기
        void SchedulePreview()
        {
            if (previewLayer == null) { preview.Invalidate(); return; }
            previewTimer.Stop(); previewTimer.Start();
        }

        void RenderPreview()
        {
            Bitmap b = null;
            string raw = curEntry == null ? "" : curEntry.Text;
            if (previewLayer != null && raw.Trim().Length > 0)
            {
                try { b = previewLayer.QuotePreview(previewSlot, raw.Replace("\r\n", "\n")); }
                catch (Exception) { b = null; }
            }
            if (previewBmp != null) previewBmp.Dispose();
            previewBmp = b;
            preview.Invalidate();
        }

        void PaintPreview(Graphics g)
        {
            Rectangle r = preview.ClientRectangle;
            if (previewBack != null)
            {
                // 바탕 사진을 꽉 차게 (가운데) + 조금 어둡게
                float k = Math.Max(r.Width / (float)previewBack.Width, r.Height / (float)previewBack.Height);
                float w = previewBack.Width * k, h = previewBack.Height * k;
                g.InterpolationMode = InterpolationMode.HighQualityBilinear;
                g.DrawImage(previewBack, (r.Width - w) / 2f, (r.Height - h) / 2f, w, h);
                using (SolidBrush dim = new SolidBrush(Color.FromArgb(70, 0, 0, 0))) g.FillRectangle(dim, r);
            }
            else using (LinearGradientBrush br = new LinearGradientBrush(r, Color.FromArgb(52, 64, 92), Color.FromArgb(26, 28, 40), 90f)) g.FillRectangle(br, r);
            string note = previewLayer == null ? "미리보기는 꾸미기 창에서 열었을 때 나와요" : previewBmp == null ? "미리보기" : "미리보기 (이 칸의 글꼴·스타일·모양 그대로)";
            TextRenderer.DrawText(g, note, Font, new Point(6, 4), Color.FromArgb(200, 255, 255, 255), TextFormatFlags.NoPrefix);
            if (previewBmp == null) return;
            float sc = Math.Min(1f, Math.Min((r.Width - 16) / (float)previewBmp.Width, (r.Height - 24) / (float)previewBmp.Height));
            float pw = previewBmp.Width * sc, ph = previewBmp.Height * sc;
            g.InterpolationMode = InterpolationMode.HighQualityBicubic;
            g.DrawImage(previewBmp, (r.Width - pw) / 2f, 20 + (r.Height - 20 - ph) / 2f, pw, ph);
        }

        void UpdateCount()
        {
            int n = 0, on = 0;
            foreach (Entry e in entries) if (Escape(e.Text).Length > 0) { n++; if (e.On) on++; }
            countLabel.Text = "글귀 " + n + "개" + (on < n ? " · 켜 둔 것 " + on + "개" : "");
        }

        void AddEntry()
        {
            SyncEntry();
            Entry e = new Entry();
            int at = picked.Count > 0 ? entries.IndexOf(picked[picked.Count - 1]) + 1 : entries.Count;   // 선택한 줄(여러 줄이면 맨 아래) 다음에
            entries.Insert(Math.Max(0, Math.Min(entries.Count, at)), e);
            dirty = true;
            Fill(e);
            edit.Focus();
        }

        string DeleteQuestion()
        {
            return picked.Count == 0 ? null : (picked.Count == 1 ? "선택한 글귀를" : "선택한 글귀 " + picked.Count + "개를") + " 지울까요?\n(저장하기 전까지는 되돌릴 수 있어요)";
        }

        void DeleteEntry()
        {
            SyncEntry();
            if (picked.Count == 0) return;
            int at = Math.Max(0, entries.IndexOf(picked[0]));
            foreach (Entry e in new List<Entry>(picked))
            {
                int idx = entries.IndexOf(e);
                if (idx < 0) continue;
                // 위에 붙어 있던 # 줄은 다음 글귀(없으면 끝)로 옮겨 남김
                if (e.Before.Count > 0)
                {
                    if (idx + 1 < entries.Count) entries[idx + 1].Before.InsertRange(0, e.Before);
                    else tail.InsertRange(0, e.Before);
                }
                entries.RemoveAt(idx);
            }
            dirty = true;
            Fill(entries.Count == 0 ? null : entries[Math.Min(at, entries.Count - 1)]);
        }

        // 선택한 줄을 한 칸씩 위·아래로 (여러 줄이면 사이 간격 그대로 함께)
        void MoveEntry(int dir)
        {
            SyncEntry();
            if (picked.Count == 0) return;
            List<Entry> move = new List<Entry>(picked);
            if (dir > 0) move.Reverse();
            int edge = entries.IndexOf(move[0]) + dir;
            if (edge < 0 || edge >= entries.Count) return;
            foreach (Entry e in move)
            {
                int i = entries.IndexOf(e), j = i + dir;
                Entry t = entries[j]; entries[j] = entries[i]; entries[i] = t;
            }
            dirty = true;
            Fill(new List<Entry>(picked));
        }

        // 바탕화면 글꼴에 없는 글자 알림
        void ShowGlyphs()
        {
            if (picked.Count > 1)
            {
                glyphLabel.ForeColor = Color.FromArgb(100, 100, 100);
                glyphLabel.Text = "글귀 " + picked.Count + "개를 선택했어요. 한 줄만 선택하면 고칠 수 있어요.";
                return;
            }
            string t = curEntry == null ? "" : QuoteMarkup.Strip(curEntry.Text);
            string[] missing, undrawable;
            OverlayLayer.GlyphReport(fontName, t, out missing, out undrawable);
            if (undrawable.Length > 0)
            {
                glyphLabel.ForeColor = Color.FromArgb(200, 40, 40);
                glyphLabel.Text = "바탕화면에서 빈칸으로 보일 글자: " + string.Join(" ", undrawable) + "  (어느 글꼴에도 없어요)";
            }
            else if (missing.Length > 0)
            {
                glyphLabel.ForeColor = Color.FromArgb(100, 100, 100);
                string em = curEntry == null ? "" : QuoteMarkup.EmojiMode(curEntry.Text);
                bool colorNow = em.Length > 0 ? em == "Color" : emojiColor;
                glyphLabel.Text = "글꼴에 없는 " + string.Join(" ", missing) + " 는 다른 글꼴로 " + (colorNow ? "(이모지는 원래 색)" : "(이모지도 글귀 색)");
            }
            else if (t.TrimStart().StartsWith("#"))
            {
                glyphLabel.ForeColor = Color.FromArgb(100, 100, 100);
                glyphLabel.Text = "맨 앞 # 은 ＃ 로 바꿔 저장해요 (# 로 시작하는 줄은 건너뛰는 줄이라서)";
            }
            else glyphLabel.Text = "";
        }

        // ---- 이모티콘
        void Insert(string s)
        {
            if (picked.Count > 1) return;   // 어느 글귀에 넣을지 알 수 없음 (아래 줄에 안내가 보임)
            if (curEntry == null) AddEntry();
            if (curEntry == null) return;
            edit.SelectedText = s;
            edit.Focus();
            AddRecent(s);
        }

        void LoadRecent()
        {
            try
            {
                if (File.Exists(RecentPath))
                    foreach (string l in File.ReadAllLines(RecentPath))
                        if (l.Length > 0 && !recent.Contains(l) && recent.Count < 32) recent.Add(l);
            }
            catch (Exception) { }
        }

        void AddRecent(string s)
        {
            recent.Remove(s);
            recent.Insert(0, s);
            while (recent.Count > 32) recent.RemoveAt(recent.Count - 1);
            try { Directory.CreateDirectory(AppInfo.Dir); File.WriteAllLines(RecentPath, recent.ToArray(), new System.Text.UTF8Encoding(true)); } catch (Exception) { }
            if (recentGrid != null) recentGrid.SetItems(ListOf(recent), "선택한 이모티콘이 여기에 모여요.");
        }

        static Font emojiFont, kaoFont;

        static Font EmojiFont
        {
            get
            {
                if (emojiFont == null)
                {
                    foreach (string n in new string[] { "Segoe UI Emoji", "Segoe UI Symbol", "Malgun Gothic" })
                        try { emojiFont = new Font(n, 14f); if (emojiFont.Name == n || n == "Malgun Gothic") break; } catch (Exception) { }
                }
                return emojiFont;
            }
        }

        static Font KaoFont { get { if (kaoFont == null) kaoFont = new Font("Malgun Gothic", 10f); return kaoFont; } }

        static readonly string[][] EmojiSets = {
            new string[] { "하트", "❤ 🧡 💛 💚 💙 💜 🤎 🖤 🤍 💕 💞 💓 💗 💖 💘 💝 💟 ❣ 💔 ♥ ♡ ❥ 💌 💋 😍 🥰 😘 😻 💑 💐" },
            new string[] { "자주 쓰는 기호", "♡ ♥ ❤ ❥ ☆ ★ ✦ ✧ ✩ ✪ ✫ ✬ ✭ ✮ ✯ ⋆ ❀ ✿ ❁ ✾ ❃ ❋ ♪ ♫ ♬ ♩ ☁ ☀ ☼ ☾ ☽ ☂ ☃ ✈ ☏ ✉ ✎ ✐ ✂ ♣ ♠ ♦ ♧ ♤ ◇ ◆ ○ ● ◎ ◐ ◑ □ ■ △ ▲ ▽ ▼ ▷ ◁ → ← ↑ ↓ ↔ ⇒ ※ ° ˚ · • … ‥ 〃 ∞ ✓ ✔ ✗ ✘ ｡ ﾟ ゜ 「 」 『 』 【 】 〈 〉 《 》 〔 〕 ～ ♂ ♀ ☻ ✌ ☝" },
        };

        // ---- 이모티콘 판 (탭을 처음 열 때 채움)
        class PanelSource { public Func<List<CharGrid.Cell>> Make; public bool Filled; }

        static CharGrid.Cell Item(string text, string name)
        {
            CharGrid.Cell c = new CharGrid.Cell();
            c.Text = text; c.Name = name; c.Wide = Elements(text) > 1;
            return c;
        }

        static CharGrid.Cell Header(string text)
        {
            CharGrid.Cell c = new CharGrid.Cell();
            c.Text = text; c.Header = true;
            return c;
        }

        // 그릴 수 있는 것만 (글자 이모티콘은 모든 글자가 그려져야)
        static bool Showable(string text)
        {
            if (Elements(text) <= 1) return CanShow(text);
            int[] el;
            try { el = System.Globalization.StringInfo.ParseCombiningCharacters(text); } catch (Exception) { return true; }
            for (int k = 0; k < el.Length; k++)
            {
                string e = text.Substring(el[k], (k + 1 < el.Length ? el[k + 1] : text.Length) - el[k]);
                if (char.IsWhiteSpace(e, 0)) continue;
                if (!CanShow(e)) return false;
            }
            return true;
        }

        static List<CharGrid.Cell> ListOf(IEnumerable<string> items)
        {
            List<CharGrid.Cell> l = new List<CharGrid.Cell>();
            foreach (string s in items)
            {
                if (string.IsNullOrEmpty(s) || !Showable(s)) continue;
                string nm;
                l.Add(Item(s, Names.TryGetValue(s, out nm) ? nm : null));
            }
            return l;
        }

        // 글자 하나씩 (특수문자 묶음)
        static IEnumerable<string> EachChar(string s)
        {
            int[] el;
            try { el = System.Globalization.StringInfo.ParseCombiningCharacters(s); }
            catch (Exception) { el = new int[s.Length]; for (int i = 0; i < el.Length; i++) el[i] = i; }
            for (int k = 0; k < el.Length; k++)
            {
                string e = s.Substring(el[k], (k + 1 < el.Length ? el[k + 1] : s.Length) - el[k]);
                if (e.Trim().Length > 0) yield return e;
            }
        }

        static List<CharGrid.Cell> SymbolCells()
        {
            List<CharGrid.Cell> l = new List<CharGrid.Cell>();
            l.Add(Header("자주 쓰는 기호"));
            l.AddRange(ListOf(EmojiSets[1][1].Split(new char[] { ' ' }, StringSplitOptions.RemoveEmptyEntries)));
            foreach (string sec in EmojiData.SymbolSections)
            {
                int t = sec.IndexOf('\t');
                if (t < 0) continue;
                List<CharGrid.Cell> items = ListOf(EachChar(sec.Substring(t + 1)));
                if (items.Count == 0) continue;
                l.Add(Header(sec.Substring(0, t)));
                l.AddRange(items);
            }
            return l;
        }

        static List<CharGrid.Cell> KaomojiCells()
        {
            List<CharGrid.Cell> l = new List<CharGrid.Cell>();
            foreach (string sec in EmojiData.KaomojiSections)
            {
                string[] p = sec.Split('\n');
                List<string> items = new List<string>();
                for (int k = 1; k < p.Length; k++) items.Add(p[k]);
                List<CharGrid.Cell> cells = ListOf(items);
                foreach (CharGrid.Cell c in cells) c.Wide = true;
                if (cells.Count == 0) continue;
                l.Add(Header(p[0]));
                l.AddRange(cells);
            }
            return l;
        }

        void BuildEmojiTabs()
        {
            tabs.TabPages.Clear();
            recentGrid = AddGrid("최근", null);
            recentGrid.SetItems(ListOf(recent), "선택한 이모티콘이 여기에 모여요.");
            ((PanelSource)recentGrid.Tag).Filled = true;
            string[] hearts = EmojiSets[0][1].Split(new char[] { ' ' }, StringSplitOptions.RemoveEmptyEntries);
            AddGrid("하트", delegate { return ListOf(hearts); });
            for (int g = 0; g < EmojiData.Groups.Length; g++)
            {
                string[] grp = EmojiData.Groups[g];
                AddGrid(EmojiData.GroupNames[g], delegate
                {
                    List<string> l = new List<string>();
                    foreach (string e in grp) { int t = e.IndexOf('\t'); l.Add(t > 0 ? e.Substring(0, t) : e); }
                    return ListOf(l);
                });
            }
            AddGrid("특수문자", SymbolCells);
            AddGrid("이모티콘", KaomojiCells);
            tabs.SelectedIndex = recent.Count > 0 ? 0 : 1;
            EnsureFilled(tabs.SelectedTab);
        }

        CharGrid AddGrid(string title, Func<List<CharGrid.Cell>> make)
        {
            TabPage p = new TabPage(title);
            CharGrid f = new CharGrid(tip, EmojiFont, KaoFont);
            f.ColorEmoji = gridFont;
            f.Dock = DockStyle.Fill;
            PanelSource src = new PanelSource();
            src.Make = make;
            f.Tag = src;
            f.Picked += Insert;
            p.Controls.Add(f);
            tabs.TabPages.Add(p);
            return f;
        }

        void EnsureFilled(TabPage p)
        {
            if (p == null || p.Controls.Count == 0) return;
            if (p != searchPage) lastPage = p;
            CharGrid f = p.Controls[0] as CharGrid;
            PanelSource src = f == null ? null : f.Tag as PanelSource;
            if (src == null || src.Filled || src.Make == null) return;
            src.Filled = true;
            Cursor was = Cursor.Current;
            Cursor.Current = Cursors.WaitCursor;
            try { f.SetItems(src.Make(), "이 컴퓨터 글꼴로 그릴 수 있는 것이 없어요."); }
            finally { Cursor.Current = was; }
        }

        // 이모지 이름 (풍선 도움말·찾기)
        static Dictionary<string, string> names;

        static Dictionary<string, string> Names
        {
            get
            {
                if (names == null)
                {
                    Dictionary<string, string> d = new Dictionary<string, string>();
                    foreach (string[] g in EmojiData.Groups)
                        foreach (string e in g)
                        {
                            string[] p = e.Split('\t');
                            if (p.Length >= 2 && !d.ContainsKey(p[0])) d[p[0]] = p[1];
                        }
                    names = d;
                }
                return names;
            }
        }

        // 이 컴퓨터 글꼴로 그릴 수 있는 글자만 (새 이모지·드문 기호는 윈도우 글꼴에 없을 수 있음)
        static readonly Dictionary<string, bool> drawable = new Dictionary<string, bool>();

        static bool CanShow(string e)
        {
            bool b;
            if (drawable.TryGetValue(e, out b)) return b;
            b = OverlayLayer.CanDraw(e);
            drawable[e] = b;
            return b;
        }

        // 이름으로 찾기: 이모지 이름·찾기 말, 그리고 특수문자·글자 이모티콘 묶음 이름 (예: 화살표, 슬픔)
        void DoSearch()
        {
            string q = searchBox.Text.Trim();
            if (q.Length == 0)
            {
                if (tabs.SelectedTab == searchPage && lastPage != null && tabs.TabPages.Contains(lastPage)) tabs.SelectedTab = lastPage;
                return;
            }
            List<CharGrid.Cell> found = new List<CharGrid.Cell>();
            HashSet<string> have = new HashSet<string>();
            List<string> hits = new List<string>();
            foreach (string[] g in EmojiData.Groups)
                foreach (string e in g)
                {
                    string[] p = e.Split('\t');
                    bool hit = p[0] == q;
                    for (int k = 1; k < p.Length && !hit; k++) hit = p[k].IndexOf(q, StringComparison.OrdinalIgnoreCase) >= 0;
                    if (hit && have.Add(p[0])) hits.Add(p[0]);
                }
            if (hits.Count > 0) { found.Add(Header("이모지 " + hits.Count + "개")); found.AddRange(ListOf(hits)); }
            foreach (string sec in EmojiData.SymbolSections)
            {
                int t = sec.IndexOf('\t');
                if (t > 0 && sec.Substring(0, t).IndexOf(q, StringComparison.OrdinalIgnoreCase) >= 0)
                {
                    found.Add(Header("특수문자: " + sec.Substring(0, t)));
                    found.AddRange(ListOf(EachChar(sec.Substring(t + 1))));
                }
            }
            foreach (string sec in EmojiData.KaomojiSections)
            {
                string[] p = sec.Split('\n');
                List<string> items = new List<string>();
                bool all = p[0].IndexOf(q, StringComparison.OrdinalIgnoreCase) >= 0;
                for (int k = 1; k < p.Length; k++) if (all || p[k].Contains(q)) items.Add(p[k]);
                if (items.Count == 0) continue;
                List<CharGrid.Cell> cells = ListOf(items);
                foreach (CharGrid.Cell c in cells) c.Wide = true;
                if (cells.Count == 0) continue;
                found.Add(Header("이모티콘: " + p[0]));
                found.AddRange(cells);
            }
            if (searchPage == null)
            {
                searchGrid = AddGrid("검색", null);
                searchPage = (TabPage)searchGrid.Parent;
            }
            searchPage.Text = "검색: " + (q.Length > 8 ? q.Substring(0, 8) + "…" : q);
            ((PanelSource)searchGrid.Tag).Filled = true;
            searchGrid.SetItems(found, "\"" + q + "\" 이(가) 들어간 이모티콘이 없어요.");
            tabs.SelectedTab = searchPage;
        }

        static int Elements(string s)
        {
            try { return System.Globalization.StringInfo.ParseCombiningCharacters(s).Length; } catch (Exception) { return s.Length; }
        }
    }

    // ------------------------------------------------------------------
    // 윈도우의 새 서식 입력칸 (RichEdit 4.1 이상, msftedit.dll): 이모지 같은 두 칸짜리 글자를 □ 없이 보여 줌
    //  (.NET 기본 RichTextBox 는 옛 RichEdit 를 써서 이모지가 □ 로 보임)
    // ------------------------------------------------------------------
    public class RichEdit50 : RichTextBox
    {
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern IntPtr LoadLibrary(string name);
        static bool tried, ok;

        protected override CreateParams CreateParams
        {
            get
            {
                CreateParams cp = base.CreateParams;
                if (!tried)
                {
                    tried = true;
                    try { ok = Environment.OSVersion.Platform == PlatformID.Win32NT && LoadLibrary("msftedit.dll") != IntPtr.Zero; } catch (Exception) { ok = false; }
                }
                if (ok) cp.ClassName = "RICHEDIT50W";
                return cp;
            }
        }
    }

    // ------------------------------------------------------------------
    // 글자 고르기 판: 이모지·특수문자·글자 이모티콘 수천 개를 창 하나에 그림
    //  (버튼을 글자마다 만들지 않아서 가볍고 빠름. 마우스를 올리면 이름, 누르면 Picked)
    // ------------------------------------------------------------------
    public class CharGrid : Panel
    {
        public class Cell
        {
            public string Text = "", Name;
            public bool Wide, Header;
            public Rectangle Box;
        }

        public event Action<string> Picked;
        internal ColorFont ColorEmoji;   // 있으면 이모지를 색으로 (창 쪽에서 닫음)
        readonly List<Cell> cells = new List<Cell>();
        readonly ToolTip tip;
        readonly Font emojiFont, textFont, headerFont;
        readonly System.Windows.Forms.Timer tipTimer = new System.Windows.Forms.Timer();
        int hover = -1, laidWidth = -1;
        string empty = "";

        const TextFormatFlags CenterFlags = TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPrefix | TextFormatFlags.SingleLine | TextFormatFlags.NoPadding;

        public CharGrid(ToolTip tip, Font emojiFont, Font textFont)
        {
            this.tip = tip;
            this.emojiFont = emojiFont;
            this.textFont = textFont;
            headerFont = new Font(textFont.FontFamily, Math.Max(8f, textFont.Size - 1f), FontStyle.Bold);
            SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.ResizeRedraw, true);
            BackColor = Color.White;
            AutoScroll = true;
            tipTimer.Interval = 450;
            tipTimer.Tick += delegate
            {
                tipTimer.Stop();
                if (hover < 0 || hover >= cells.Count || string.IsNullOrEmpty(cells[hover].Name)) return;
                Rectangle r = cells[hover].Box;
                r.Offset(AutoScrollPosition);
                try { tip.Show(cells[hover].Name, this, r.Left, r.Bottom + 2, 2500); } catch (Exception) { }
            };
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing) { tipTimer.Dispose(); headerFont.Dispose(); }
            base.Dispose(disposing);
        }


        public void SetItems(List<Cell> items, string emptyText)
        {
            cells.Clear();
            cells.AddRange(items);
            empty = emptyText ?? "";
            hover = -1;
            laidWidth = -1;
            AutoScrollPosition = Point.Empty;
            Relayout();
            Invalidate();
        }

        void Relayout()
        {
            int w = Math.Max(60, ClientSize.Width - (VerticalScroll.Visible ? 0 : SystemInformation.VerticalScrollBarWidth));
            laidWidth = ClientSize.Width;
            int pad = 4, gap = 2;
            int ch = emojiFont.Height + 12, cw = ch + 4;
            int x = pad, y = pad;
            bool rowUsed = false;
            foreach (Cell c in cells)
            {
                if (c.Header)
                {
                    if (rowUsed) { y += ch + gap; rowUsed = false; }
                    if (y > pad) y += 6;
                    c.Box = new Rectangle(pad, y, w - pad * 2, headerFont.Height + 8);
                    y = c.Box.Bottom + 2;
                    x = pad;
                    continue;
                }
                int cwid = cw;
                if (c.Wide)
                {
                    Size sz = TextRenderer.MeasureText(c.Text, textFont, new Size(int.MaxValue, int.MaxValue), TextFormatFlags.NoPrefix | TextFormatFlags.SingleLine);
                    cwid = Math.Min(w - pad * 2, Math.Max(cw, sz.Width + 14));
                }
                if (x + cwid > w - pad && x > pad) { x = pad; y += ch + gap; }
                c.Box = new Rectangle(x, y, cwid, ch);
                x += cwid + gap;
                rowUsed = true;
            }
            int total = y + (rowUsed ? ch : 0) + pad;
            AutoScrollMinSize = new Size(0, total);
        }

        protected override void OnResize(EventArgs e)
        {
            base.OnResize(e);
            if (ClientSize.Width != laidWidth && ClientSize.Width > 0) { Relayout(); Invalidate(); }
        }

        protected override void OnScroll(ScrollEventArgs se) { base.OnScroll(se); Invalidate(); }
        protected override void OnMouseWheel(MouseEventArgs e) { base.OnMouseWheel(e); Invalidate(); }

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            BackColor = Theme.Field;   // 화면 밝기 따라
            g.Clear(BackColor);
            if (cells.Count == 0)
            {
                TextRenderer.DrawText(g, empty, textFont, new Point(8, 8), Theme.Muted, TextFormatFlags.NoPrefix);
                return;
            }
            Point off = AutoScrollPosition;
            Rectangle clip = e.ClipRectangle;
            bool dark = Theme.IsDark;
            using (SolidBrush hot = new SolidBrush(dark ? Color.FromArgb(40, 60, 90) : Color.FromArgb(220, 232, 252)))
            using (Pen edge = new Pen(Theme.Border))
            using (Pen line = new Pen(Theme.Border))
            {
                for (int i = 0; i < cells.Count; i++)
                {
                    Cell c = cells[i];
                    Rectangle r = c.Box;
                    r.Offset(off);
                    if (r.Bottom < clip.Top || r.Top > clip.Bottom) continue;
                    if (c.Header)
                    {
                        TextRenderer.DrawText(g, c.Text, headerFont, r, Theme.Muted, TextFormatFlags.Left | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPrefix | TextFormatFlags.EndEllipsis);
                        g.DrawLine(line, r.Left, r.Bottom - 1, r.Right, r.Bottom - 1);
                        continue;
                    }
                    if (i == hover) g.FillRectangle(hot, r);
                    if (c.Wide) g.DrawRectangle(edge, r.X, r.Y, r.Width - 1, r.Height - 1);
                    if (!c.Wide && DrawColor(g, c.Text, r)) continue;
                    TextRenderer.DrawText(g, c.Text, c.Wide ? textFont : emojiFont, r, Theme.Text, CenterFlags);
                }
            }
        }

        // 색 이모지로 그리기 (못 그리면 false → 글자로)
        bool DrawColor(Graphics g, string text, Rectangle r)
        {
            if (ColorEmoji == null) return false;
            try
            {
                if (!ColorEmoji.Has(text)) return false;
                RectangleF b = ColorEmoji.Bounds(text);
                if (b.Width <= 0 || b.Height <= 0) return false;
                float target = Math.Min(r.Width, r.Height) * 0.7f;
                float s = target / Math.Max(b.Width, b.Height);
                float cx = r.X + r.Width / 2f, cy = r.Y + r.Height / 2f;
                SmoothingMode was = g.SmoothingMode;
                g.SmoothingMode = SmoothingMode.AntiAlias;
                using (Matrix m = new Matrix(s, 0, 0, -s, cx - (b.X + b.Width / 2f) * s, cy + (b.Y + b.Height / 2f) * s))
                    ColorEmoji.Draw(g, text, m, Theme.Text);
                g.SmoothingMode = was;
                return true;
            }
            catch (Exception) { return false; }
        }

        int HitTest(Point p)
        {
            p.Offset(-AutoScrollPosition.X, -AutoScrollPosition.Y);
            for (int i = 0; i < cells.Count; i++)
                if (!cells[i].Header && cells[i].Box.Contains(p)) return i;
            return -1;
        }

        void SetHover(int h)
        {
            if (h == hover) return;
            hover = h;
            tipTimer.Stop();
            try { tip.Hide(this); } catch (Exception) { }
            Cursor = h >= 0 ? Cursors.Hand : Cursors.Default;
            Invalidate();
            if (h >= 0 && !string.IsNullOrEmpty(cells[h].Name)) tipTimer.Start();
        }

        protected override void OnMouseMove(MouseEventArgs e) { base.OnMouseMove(e); SetHover(HitTest(e.Location)); }
        protected override void OnMouseLeave(EventArgs e) { base.OnMouseLeave(e); SetHover(-1); }

        protected override void OnMouseClick(MouseEventArgs e)
        {
            base.OnMouseClick(e);
            if (e.Button != MouseButtons.Left) return;
            int h = HitTest(e.Location);
            if (h >= 0 && Picked != null) Picked(cells[h].Text);
        }
    }
}
