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
    // 꾸미기 창: 목록 옆 + 버튼과 '+ 새 … 만들기...' 칸 (만드는 창 열기)
    // ------------------------------------------------------------------
    public partial class OverlayForm
    {
        // ---------------- + 버튼 (만들기·가져오기·포토샵 클론) ----------------
        Button Plus(int x, int y, Func<ContextMenuStrip> menu, string tip)
        {
            Button b = new Button();
            b.Text = "+"; b.Location = new Point(x, y - 1); b.Size = new Size(32, 27);
            b.Font = new Font(Font, FontStyle.Bold);
            b.Click += delegate { ContextMenuStrip m = menu(); m.Show(b, new Point(0, b.Height)); };
            try { new ToolTip().SetToolTip(b, tip); } catch (Exception) { }
            Host.Controls.Add(b);
            return b;
        }

        ToolStripMenuItem LinkItem(string kind, string what)
        {
            string name = PhotoEditorLink.Name;
            ToolStripMenuItem it = new ToolStripMenuItem(PhotoEditorLink.Connected ? name + "(으)로 " + what + "..." : "포토샵 클론으로 " + what + " (연결 안 됨)...");
            it.Click += delegate { PhotoEditorLink.Open(this, kind); UpdateLinkLabel(); };
            return it;
        }

        ContextMenuStrip StyleAddMenu(LookUi target)
        {
            ContextMenuStrip m = new ContextMenuStrip();
            m.Items.Add("직접 만들기... (지금 색에서 시작)", null, delegate { OpenStyleMaker(target); });
            m.Items.Add(LinkItem("style", "스타일 만들기"));
            m.Items.Add(new ToolStripSeparator());
            m.Items.Add("팩 폴더 열기", null, delegate { OverlayPacks.EnsureExample(); OpenFolder(OverlayPacks.Root); });
            return m;
        }

        ContextMenuStrip EffectAddMenu(LookUi target)
        {
            ContextMenuStrip m = new ContextMenuStrip();
            m.Items.Add("직접 만들기... (지금 강조에서 시작)", null, delegate { OpenEffectMaker(target); });
            m.Items.Add(new ToolStripSeparator());
            m.Items.Add("팩 폴더 열기", null, delegate { OverlayPacks.EnsureExample(); OpenFolder(OverlayPacks.Root); });
            return m;
        }

        // 강조 만들기: 고치는 동안 이 창 미리보기에 바로 보여 줌 (닫으면 원래대로)
        void OpenEffectMaker(LookUi target)
        {
            OverlayPacks.EffectDef start = target.CurrentEffectDef();
            using (EffectMakerForm d = new EffectMakerForm(start, delegate (string fx) { target.Override = fx; Rebuild(true); }))
            {
                // 미리보기가 가리지 않게 왼쪽(설정 칸 위)에 띄움
                d.StartPosition = FormStartPosition.Manual;
                Point at = PointToScreen(new Point(8, 40));
                Rectangle wa = Screen.FromControl(this).WorkingArea;
                d.Location = new Point(Math.Max(wa.Left, Math.Min(at.X, wa.Right - d.Width)), Math.Max(wa.Top, Math.Min(at.Y, wa.Bottom - d.Height)));
                DialogResult r = d.ShowDialog(this);
                target.Override = null;
                if (r != DialogResult.OK || d.Result == null) { Rebuild(true); return; }
                packVersion = OverlayPacks.Version;
                clockLookUi.RefillEffects(); quoteLookUi.RefillEffects();
                target.SelectEffect(d.Result);
                Rebuild(true);
            }
        }

        // ---------------- 만드는 창 열기 ----------------
        void OpenShapeMaker()
        {
            string sample = "오늘도 천천히, 내 속도로 가면 돼";
            try { if (layer != null) { string[] t = QuotePick.Split(layer.QuoteText); if (cur < t.Length && t[cur].Length > 0) sample = QuoteMarkup.Strip(t[cur]); } } catch (Exception) { }
            using (LayoutMakerForm d = new LayoutMakerForm(sample, FontOf(quoteFont)))
            {
                if (d.ShowDialog(this) != DialogResult.OK || d.Result == null) return;
                OverlayPacks.Refresh(true);
                packVersion = OverlayPacks.Version;
                RefillShapes();
                SelectShape(d.Result);   // 바뀜 알림 → 미리보기
            }
        }

        void OpenStyleMaker(LookUi target)
        {
            using (StyleMakerForm d = new StyleMakerForm(target.Col1, target.Col2, target.EdgeCol, target.Glow.Checked, target.GlowCol))
            {
                if (d.ShowDialog(this) != DialogResult.OK || d.Result == null) return;
                packVersion = OverlayPacks.Version;
                clockLookUi.RefillStyles(); quoteLookUi.RefillStyles();
                target.Select(d.Result);
            }
        }

        void OpenDecoMaker()
        {
            using (ParticleMakerForm d = new ParticleMakerForm())
            {
                if (d.ShowDialog(this) != DialogResult.OK || d.Result == null) return;
                OverlayPacks.Refresh(true);
                packVersion = OverlayPacks.Version;
                RefillDecoKinds();
                if (decoCur < 0) { AddDeco(); }
                int i = Array.IndexOf(decoValues, d.Result);
                if (i >= 0) decoKind.SelectedIndex = i;   // 바뀜 알림 → 미리보기
            }
        }

        // 목록 맨 아래에 '+ 새 ... 만들기...' 칸을 둠 (콤보를 만들기 전에 불러야 함: 바뀜 알림보다 먼저 받음)
        void MakeEntry(ComboBox c, string text, Action open)
        {
            makeEntries[c] = new KeyValuePair<string, Action>(text, open);
            c.Tag = -1;
            c.SelectedIndexChanged += delegate
            {
                KeyValuePair<string, Action> me = makeEntries[c];
                int i = c.SelectedIndex;
                if (i >= 0 && i == c.Items.Count - 1 && (c.Items[i] as string) == me.Key)
                {
                    int back = c.Tag is int ? (int)c.Tag : 0;
                    bool was = loading;
                    loading = true;
                    try { c.SelectedIndex = back >= 0 && back < c.Items.Count - 1 ? back : (c.Items.Count > 1 ? 0 : -1); }
                    finally { loading = was; }
                    if (!loading) BeginInvoke(new MethodInvoker(delegate { me.Value(); }));
                    return;
                }
                c.Tag = i;
            };
        }

        void AppendMakeEntry(ComboBox c)
        {
            KeyValuePair<string, Action> me;
            if (makeEntries.TryGetValue(c, out me)) c.Items.Add(me.Key);
        }

        ContextMenuStrip LayoutAddMenu()
        {
            ContextMenuStrip m = new ContextMenuStrip();
            m.Items.Add("직접 그리기... (점을 찍어 곡선)", null, delegate { OpenShapeMaker(); });
            m.Items.Add(LinkItem("layout", "모양 그리기"));
            m.Items.Add(new ToolStripSeparator());
            m.Items.Add("팩 폴더 열기", null, delegate { OverlayPacks.EnsureExample(); OpenFolder(OverlayPacks.Root); });
            return m;
        }

        ContextMenuStrip ParticleAddMenu()
        {
            ContextMenuStrip m = new ContextMenuStrip();
            m.Items.Add("그림(png)으로 만들기...", null, delegate { OpenDecoMaker(); });
            m.Items.Add(LinkItem("particle", "장식 만들기"));
            m.Items.Add(new ToolStripSeparator());
            m.Items.Add("팩 폴더 열기", null, delegate { OverlayPacks.EnsureExample(); OpenFolder(OverlayPacks.Root); });
            return m;
        }

        ContextMenuStrip FontAddMenu()
        {
            ContextMenuStrip m = new ContextMenuStrip();
            m.Items.Add("글꼴 파일 넣기... (ttf, 설치 안 해도 됨)", null, delegate { AddFontFiles(); });
            ToolStripMenuItem get = new ToolStripMenuItem("무료 글꼴 받기");
            foreach (ToolStripItem it in FontMenu().Items) { if (it is ToolStripSeparator) break; ToolStripItem src = it; get.DropDownItems.Add(src.Text, null, delegate { src.PerformClick(); }); }
            m.Items.Add(get);
            m.Items.Add(LinkItem("font", "글꼴 만들기"));
            m.Items.Add(new ToolStripSeparator());
            m.Items.Add("글꼴 폴더 열기", null, delegate { OpenFontFolder(); });
            m.Items.Add("글꼴 목록 새로 고침", null, delegate { ReloadFonts(true); });
            return m;
        }
    }
}
