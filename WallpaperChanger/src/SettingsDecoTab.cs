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
    // 꾸미기 탭: 꾸미기 창 열기 (6.9.0: 아래에 예전 '전환 효과' 탭 — SettingsFxTab.cs)
    public partial class SettingsForm
    {
        // ---------------- 꾸미기 ----------------
        void BuildDecoTab(TabPage pDeco)
        {
            AddLabel(pDeco, "꾸미기", 12, 18, 90);
            overlayBtn = AddButton(pDeco, "시계·글귀·장식...", 106, 13, 150, 29);
            overlayBtn.Name = "overlayBtn";
            overlayBtn.Click += OnEditOverlay;
            overlaySummary = AddLabel(pDeco, "없음", 262, 18, 224);
            overlaySummary.ForeColor = Color.FromArgb(90, 90, 90);
            Label decoHint = AddLabel(pDeco,
                "· 시계, 글귀(직접 그린 모양도), 움직이는 장식(눈·벚꽃잎 등)을 바탕화면에 얹어요.\n" +
                "· 모양·색·강조를 따로 정하고, 미리보기에서 드래그해서 옮겨요.", 12, 50, 470, 50);
            decoHint.TextAlign = ContentAlignment.TopLeft;
            decoHint.ForeColor = Color.FromArgb(90, 90, 90);

            // 6.9.0: 전환 효과 (예전 탭 그대로, 아래로 내림)
            BuildFxTab(AddPanel(pDeco, 0, 104, 492, 240));
        }

        // 꾸미기 (시계·글귀·입자): 미리보기 그림 위에서 움직이는 모습을 보며 고름
        void OnEditOverlay(object sender, EventArgs e)
        {
            if (cur == null) return;
            Size vs = OverlayForm.VirtualSize(cur.Width, cur.Height);
            Bitmap bd = null;
            try { bd = RenderView(vs); } catch (Exception) { bd = null; }
            using (OverlayForm f = new OverlayForm(cur.Overlay, cur.Width, cur.Height, bd))
            {
                // 작업 표시줄 자리 (이 모니터의 작업 영역)
                foreach (Screen sc in Screen.AllScreens)
                    if (sc.Bounds.X == cur.X && sc.Bounds.Y == cur.Y && sc.Bounds.Width == cur.Width && sc.Bounds.Height == cur.Height)
                    {
                        Rectangle wa = sc.WorkingArea;
                        wa.Offset(-cur.X, -cur.Y);
                        f.WorkArea = wa;
                    }
                f.ApplyHandler = delegate (OverlaySpec o)
                {
                    cur.Overlay = o;
                    SyncShared();
                    overlaySummary.Text = cur.Overlay.Describe();
                    return DoSave();   // 저장 → 꾸미기는 바탕화면에 바로 반영
                };
                Log.Write("꾸미기 창 열림 · 메모리 " + MemInfo.CurrentMB() + "MB");
                DialogResult dr = f.ShowDialog(this);
                Log.Write("꾸미기 창 닫힘 · 메모리 " + MemInfo.CurrentMB() + "MB");
                if (dr != DialogResult.OK) return;
                cur.Overlay = f.Result;
                SyncShared();
                MarkDirty();
                overlaySummary.Text = cur.Overlay.Describe();
            }
        }
    }
}
