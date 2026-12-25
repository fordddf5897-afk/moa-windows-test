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
    // 꾸미기 창: 글꼴·팩 탭 (글꼴 목록·받기, 꾸미기 팩, 흑백 그림 전환, 포토샵 클론 연결)
    // ------------------------------------------------------------------
    public partial class OverlayForm
    {
        // ---- 글꼴·팩 탭
        void BuildFontPackTab()
        {
            host = Page("글꼴·팩");
            int y = 12;
            Lbl("글꼴", 12, y + 3, 400).Font = new Font(Font, FontStyle.Bold);
            y += 28;
            Button getFonts = Btn("글꼴 받기 ▾", 12, y, 128, null);
            getFonts.Click += delegate { FontMenu().Show(getFonts, new Point(0, getFonts.Height)); };
            Btn("+ 글꼴 파일 넣기...", 146, y, 128, delegate { AddFontFiles(); });
            Btn("목록 새로 고침", 280, y, 132, delegate { ReloadFonts(true); });
            y += 34;
            Btn("글꼴 폴더 열기", 12, y, 128, delegate { OpenFontFolder(); });
            y += 34;
            Label fh = Lbl("받은 글꼴(ttf)은 설치하거나 '글꼴 폴더'에 넣으면 돼요.\n같은 글꼴이 ttf·otf 둘 다 있으면 ttf만 써요.", 12, y, 400);
            fh.Size = new Size(400, 40); fh.ForeColor = Color.FromArgb(100, 100, 100);
            y += 50;
            Lbl("꾸미기 팩 (스타일·모양·장식·글꼴·전환 그림 묶음)", 12, y + 3, 400).Font = new Font(Font, FontStyle.Bold);
            y += 28;
            Btn("팩 폴더 열기", 12, y, 128, delegate { OverlayPacks.EnsureExample(); OpenFolder(OverlayPacks.Root); });
            Btn("형식 안내", 146, y, 128, delegate { OverlayPacks.EnsureExample(); OpenFile(Path.Combine(OverlayPacks.Root, "형식 안내.txt")); });
            Btn("팩 새로 고침", 280, y, 132, delegate { ReloadPacks(true); });
            y += 34;
            Label kh = Lbl("다른 프로그램이 팩 폴더에 넣은 것도 스타일·모양·장식 목록에 나와요.\n+ 로 직접 만든 것은 '내 꾸미기' 팩에 저장돼요.", 12, y, 400);
            kh.Size = new Size(400, 40); kh.ForeColor = Color.FromArgb(100, 100, 100);
            y += 50;
            // 6.9.1: '흑백 그림 전환'(그림 넣기·폴더)은 설정 창 꾸미기 탭 전환 효과 옆으로 (전환 효과는 이 창과 상관없어서)
            Lbl("포토샵 클론 연결", 12, y + 3, 400).Font = new Font(Font, FontStyle.Bold);
            y += 28;
            linkLabel = Lbl("", 12, y + 3, 400);
            linkLabel.Size = new Size(400, 40);
            y += 44;
            Btn("연결할 프로그램 선택...", 12, y, 180, delegate { PhotoEditorLink.Choose(this); UpdateLinkLabel(); });
            Btn("연결 끊기", 198, y, 96, delegate { PhotoEditorLink.Exe = ""; UpdateLinkLabel(); });
            UpdateLinkLabel();
        }

        // 팩을 다시 읽고 스타일·모양·장식 목록을 새로 (고른 것은 그대로)
        void ReloadPacks(bool tell)
        {
            OverlayPacks.Refresh(true);
            OverlaySpec cur = Read();
            loading = true;
            try
            {
                clockLookUi.RefillStyles(); quoteLookUi.RefillStyles();
                clockLookUi.RefillEffects(); quoteLookUi.RefillEffects();
                RefillDecoKinds();
                LoadDeco();
                clockLookUi.Load(cur.ClockStyle, cur.ClockColor1, cur.ClockColor2, cur.ClockEdge, cur.ClockGlow, cur.ClockGlowColor, cur.ClockEffect, cur.ClockOpacity);
                RefillShapes();
                LoadCurrent();
            }
            finally { loading = false; }
            packVersion = OverlayPacks.Version;
            OverlayLayer.ClearFontCache();
            ReloadFonts(false);
            if (tell)
                MessageBox.Show(this, "꾸미기 팩 " + OverlayPacks.All.Count + "개 · 스타일 " + OverlayPacks.StyleChoices().Count + "개 · 모양 " + OverlayPacks.LayoutChoices().Count +
                                "개 · 장식 " + OverlayPacks.ParticleChoices().Count + "개", Text, MessageBoxButtons.OK, MessageBoxIcon.Information);
            else Rebuild(true);
        }

        // 글꼴 파일을 글꼴 폴더로 복사 (설치하지 않고 씀)
        void AddFontFiles()
        {
            using (OpenFileDialog d = new OpenFileDialog())
            {
                d.Filter = "글꼴 파일 (*.ttf;*.ttc;*.otf)|*.ttf;*.ttc;*.otf";
                d.Multiselect = true;
                if (d.ShowDialog(this) != DialogResult.OK) return;
                int n = 0;
                try
                {
                    Directory.CreateDirectory(OverlayFonts.Folder);
                    foreach (string src in d.FileNames)
                    {
                        string dst = Path.Combine(OverlayFonts.Folder, Path.GetFileName(src));
                        if (!string.Equals(Path.GetFullPath(src), Path.GetFullPath(dst), StringComparison.OrdinalIgnoreCase)) File.Copy(src, dst, true);
                        n++;
                    }
                }
                catch (Exception ex) { MessageBox.Show(this, "글꼴을 넣지 못했어요: " + ex.Message, Text); }
                if (n > 0) ReloadFonts(true);
            }
        }

        // 흑백 전환 그림 넣기 (흑백 PNG로 바꿔서 전환 그림 폴더에). 설정 창에서도 씀
        internal static void AddTransitionPictures(IWin32Window owner)
        {
            using (OpenFileDialog d = new OpenFileDialog())
            {
                d.Filter = "그림 (*.png;*.jpg;*.jpeg;*.bmp)|*.png;*.jpg;*.jpeg;*.bmp";
                d.Multiselect = true;
                if (d.ShowDialog(owner) != DialogResult.OK) return;
                List<string> done = new List<string>(), bad = new List<string>();
                foreach (string src in d.FileNames)
                {
                    string err;
                    string name = LumaMasks.Import(src, out err);
                    if (name != null) done.Add(name); else bad.Add(Path.GetFileName(src) + " (" + err + ")");
                }
                string msg = done.Count > 0 ? "전환 그림 " + done.Count + "장을 넣었어요: " + string.Join(", ", done.ToArray()) + "\n설정 → 전환 효과 → '흑백 그림'의 방향 목록에 생겨요." : "";
                if (bad.Count > 0) msg += (msg.Length > 0 ? "\n\n" : "") + "넣지 못한 그림: " + string.Join(", ", bad.ToArray());
                if (msg.Length > 0) MessageBox.Show(owner, msg, "전환 그림", MessageBoxButtons.OK, done.Count > 0 ? MessageBoxIcon.Information : MessageBoxIcon.Warning);
            }
        }

        void UpdateLinkLabel()
        {
            if (linkLabel == null) return;
            linkLabel.Text = PhotoEditorLink.Connected
                ? "연결됨: " + PhotoEditorLink.Name + "\n+ 메뉴에서 열면 '내 꾸미기' 팩으로 저장한 것이 바로 목록에 들어와요."
                : "아직 연결하지 않았어요. 포토샵 클론 프로그램(exe)을 선택하면\n+ 메뉴에서 바로 열 수 있어요.";
            linkLabel.ForeColor = Color.FromArgb(100, 100, 100);
        }

        // 다른 프로그램에서 팩·글꼴을 바꾸고 돌아왔을 때 목록을 새로 (말없이)
        void RefreshFromOutside()
        {
            try
            {
                OverlayPacks.Refresh();
                if (OverlayPacks.Version != packVersion) ReloadPacks(false);
                else if (OverlayFonts.Refresh()) ReloadFonts(false);
            }
            catch (Exception) { }
        }

        // ---------------- 글꼴 ----------------
        // 설치된 글꼴 + 글꼴 폴더 글꼴 (세로쓰기용 @글꼴은 뺌)
        static string[] FontNames()
        {
            List<string> names = new List<string>();
            HashSet<string> seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (FontFamily f in OverlayFonts.Families) if (seen.Add(f.Name)) names.Add(f.Name);
            List<string> installed = new List<string>();
            try
            {
                using (System.Drawing.Text.InstalledFontCollection fc = new System.Drawing.Text.InstalledFontCollection())
                    foreach (FontFamily f in fc.Families)
                    {
                        string n = f.Name;
                        if (n.Length == 0 || n.StartsWith("@")) continue;
                        if (!f.IsStyleAvailable(FontStyle.Regular) && !f.IsStyleAvailable(FontStyle.Bold)) continue;
                        if (seen.Add(n)) installed.Add(n);
                    }
            }
            catch (Exception) { }
            names.Sort(StringComparer.CurrentCultureIgnoreCase);
            installed.Sort(StringComparer.CurrentCultureIgnoreCase);
            names.AddRange(installed);   // 글꼴 폴더 것이 맨 위
            return names.ToArray();
        }

        void FillFontCombo(ComboBox c, string[] fonts, string current)
        {
            c.BeginUpdate();
            c.Items.Clear();
            c.Items.Add(DefaultFontLabel);
            bool found = string.IsNullOrEmpty(current);
            foreach (string f in fonts) { c.Items.Add(f); if (!found && string.Equals(f, current, StringComparison.OrdinalIgnoreCase)) found = true; }
            if (!found) c.Items.Insert(1, current);   // 지금은 없는 글꼴이어도 설정은 그대로 둠
            c.EndUpdate();
            c.SelectedIndex = string.IsNullOrEmpty(current) ? 0 : Math.Max(0, c.Items.IndexOf(current));
        }

        // 글꼴 고르기: 목록마다 그 글꼴 모양으로 보여 줌 (글꼴 폴더 것은 표시)
        void FontCombo(ComboBox c, string[] fonts, string current, int x, int y, int w)
        {
            c.DropDownStyle = ComboBoxStyle.DropDownList;
            c.DrawMode = DrawMode.OwnerDrawFixed;
            c.ItemHeight = 22;
            c.MaxDropDownItems = 16;
            FillFontCombo(c, fonts, current);
            c.Location = new Point(x, y); c.Size = new Size(w, 28);
            c.DrawItem += delegate (object s, DrawItemEventArgs e)
            {
                e.DrawBackground();
                if (e.Index < 0) return;
                string name = (string)c.Items[e.Index];
                Font f = e.Index == 0 ? Font : SampleFont(name);
                bool sel = (e.State & DrawItemState.Selected) != 0;
                Color fore = sel ? SystemColors.HighlightText : SystemColors.ControlText;
                string tag = e.Index > 0 && OverlayFonts.IsPrivate(name) ? "글꼴 폴더" : "";
                RectangleF r = new RectangleF(e.Bounds.X + 2, e.Bounds.Y, e.Bounds.Width - 4 - (tag.Length > 0 ? 70 : 0), e.Bounds.Height);
                using (StringFormat sf = new StringFormat())
                using (SolidBrush br = new SolidBrush(fore))
                {
                    sf.LineAlignment = StringAlignment.Center;
                    sf.Trimming = StringTrimming.EllipsisCharacter;
                    sf.FormatFlags = StringFormatFlags.NoWrap;
                    e.Graphics.TextRenderingHint = System.Drawing.Text.TextRenderingHint.AntiAliasGridFit;
                    e.Graphics.DrawString(name, f, br, r, sf);   // GDI+ 로 그려야 글꼴 폴더 글꼴도 보임
                    if (tag.Length > 0)
                        using (SolidBrush gb = new SolidBrush(sel ? fore : Color.FromArgb(120, 120, 120)))
                        {
                            sf.Alignment = StringAlignment.Far;
                            e.Graphics.DrawString(tag, Font, gb, new RectangleF(e.Bounds.X, e.Bounds.Y, e.Bounds.Width - 4, e.Bounds.Height), sf);
                        }
                }
                e.DrawFocusRectangle();
            };
            c.SelectedIndexChanged += OnAnyChanged;
            Host.Controls.Add(c);
        }

        Font SampleFont(string name)
        {
            Font f;
            if (fontCache.TryGetValue(name, out f)) return f;
            f = Font;
            bool symbol = false;
            foreach (string sname in SymbolFonts) if (name.StartsWith(sname, StringComparison.OrdinalIgnoreCase)) symbol = true;
            if (!symbol)
            {
                try
                {
                    FontFamily fam = OverlayLayer.FamilyOf(name);
                    FontStyle st = fam.IsStyleAvailable(FontStyle.Regular) ? FontStyle.Regular : FontStyle.Bold;
                    f = new Font(fam, 11f, st);
                }
                catch (Exception) { f = Font; }
            }
            fontCache[name] = f;
            return f;
        }

        string FontOf(ComboBox c) { return c.SelectedIndex <= 0 ? "" : (string)c.SelectedItem; }

        // 무료 글꼴 받는 곳 (브라우저로 열림) + 글꼴 폴더
        ContextMenuStrip FontMenu()
        {
            ContextMenuStrip m = new ContextMenuStrip();
            string[][] sites = {
                new string[] { "눈누 - 상업용 무료 한글 글꼴 모음", "https://noonnu.cc" },
                new string[] { "공유마당 - 안심글꼴 (저작권 걱정 없는 글꼴)", "https://gongu.copyright.or.kr/gongu/wrt/wrtPopular/list.do?menuNo=200313" },
                new string[] { "구글 폰트 - 한국어 글꼴", "https://fonts.google.com/?subset=korean" },
                new string[] { "네이버 나눔글꼴 (한글한글 아름답게)", "https://hangeul.naver.com" } };
            foreach (string[] site in sites)
            {
                string url = site[1];
                m.Items.Add(site[0], null, delegate { OpenUrl(url); });
            }
            m.Items.Add(new ToolStripSeparator());
            ToolStripMenuItem note = new ToolStripMenuItem("받을 때는 TTF 파일을 선택하세요 (OTF는 안 될 수 있어요)");
            note.Enabled = false;
            m.Items.Add(note);
            m.Items.Add("글꼴 폴더 열기 (설치하지 않고 쓰기)", null, delegate { OpenFontFolder(); });
            m.Items.Add("글꼴 목록 새로 고침", null, delegate { ReloadFonts(true); });
            return m;
        }

        void OpenFontFolder()
        {
            try
            {
                Directory.CreateDirectory(OverlayFonts.Folder);
                System.Diagnostics.Process.Start("explorer.exe", "\"" + OverlayFonts.Folder + "\"");
            }
            catch (Exception ex) { MessageBox.Show(this, "글꼴 폴더를 열지 못했어요: " + ex.Message, Text); }
        }

        // 글꼴 목록 다시 읽기 (새로 설치했거나 글꼴 폴더에 넣었을 때)
        void ReloadFonts(bool tell)
        {
            OverlayFonts.Refresh(true);
            OverlayLayer.ClearFontCache();
            foreach (Font f in fontCache.Values) if (f != Font) f.Dispose();
            fontCache.Clear();
            string[] fonts = FontNames();
            fontNames = fonts;
            string cf = FontOf(clockFont), qf = FontOf(quoteFont);
            loading = true;
            try { FillFontCombo(clockFont, fonts, cf); FillFontCombo(quoteFont, fonts, qf); }
            finally { loading = false; }
            Rebuild(true);
            if (tell)
            {
                string msg = "글꼴 " + fonts.Length + "개 (글꼴 폴더 " + OverlayFonts.Families.Length + "개)";
                if (OverlayFonts.Failed.Length > 0) msg += "\n못 읽은 파일: " + string.Join(", ", OverlayFonts.Failed) + "\n(OTF 대신 TTF 파일을 넣어 보세요)";
                if (OverlayFonts.Skipped.Length > 0) msg += "\n같은 글꼴이 이미 있어 하나만 써요: " + string.Join(", ", OverlayFonts.Skipped) + " 는 건너뜀";
                MessageBox.Show(this, msg, Text, MessageBoxButtons.OK, MessageBoxIcon.Information);
            }
        }
    }
}
