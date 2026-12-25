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
    // 꾸미기 창: 시계·글귀 탭 (글귀 칸 여러 개, 모양, 파일)
    // ------------------------------------------------------------------
    public partial class OverlayForm
    {
        // ---- 시계 탭
        void BuildClockTab(OverlaySpec o, string[] fonts)
        {
            host = Page("시계");
            int y = 12;
            Check(clockCheck, "시계 보이기", 12, y, 110);
            Check(dateCheck, "날짜도", 132, y, 80);
            Lbl("위치", 224, y + 3, 36);
            Combo(clockPos, OverlaySpec.PosLabels, 262, y, 150);
            clockPos.DropDownWidth = 190;
            y += 32;
            PosRow(clockXNum, clockYNum, y);
            y += 34;
            Lbl("글꼴", 12, y + 3, 40);
            FontCombo(clockFont, fonts, o.ClockFont, 56, y, 318);
            Plus(380, y, delegate { return FontAddMenu(); }, "글꼴 넣기·받기");
            y += 34;
            Lbl("크기", 12, y + 3, 40);
            SizeNum(clockSizeNum, 56, y);
            Lbl("%", 122, y + 3, 16);
            Lbl("시간", 150, y + 3, 36);
            Combo(hourCombo, OverlaySpec.HourLabels, 188, y, 224);
            y += 32;
            Lbl("날짜", 12, y + 3, 40);
            Combo(dateCombo, OverlaySpec.DateLabels(DateTime.Now), 56, y, 356);
            y += 38;
            clockLookUi = new LookUi(this, host, y, "시계 스타일");
        }

        // ---- 글귀 탭 (칸을 여러 개 둘 수 있음: 아래 칸들은 고른 칸의 설정)
        void BuildQuoteTab(string[] fonts)
        {
            host = Page("글귀");
            int y = 12;
            Lbl("칸", 12, y + 3, 40);
            quoteSlot.DropDownStyle = ComboBoxStyle.DropDownList;
            quoteSlot.Location = new Point(56, y); quoteSlot.Size = new Size(130, 23);
            quoteSlot.SelectedIndexChanged += delegate { if (!loading) SwitchQuote(quoteSlot.SelectedIndex); };
            host.Controls.Add(quoteSlot);
            DeleteKey.Attach(quoteSlot, null, RemoveQuote);   // 6.9.4 (RemoveQuote 가 물어봄, 한 칸뿐이면 그대로)
            addQuoteBtn = Btn("+ 글귀 칸 추가", 192, y - 2, 112, delegate { AddQuote(); });
            delQuoteBtn = Btn("글귀 칸 지우기", 308, y - 2, 104, delegate { RemoveQuote(); });
            y += 34;
            Check(quoteCheck, "이 칸 보이기", 12, y, 110);
            Lbl("나타나기", 132, y + 3, 60);
            Combo(quoteAppear, OverlaySpec.AppearLabels, 196, y, 216);
            y += 32;
            Lbl("파일", 12, y + 3, 40);
            fileBox.Location = new Point(56, y); fileBox.Size = new Size(264, 23);
            fileBox.TextChanged += delegate { Changed(); };
            host.Controls.Add(fileBox);
            Btn("찾아보기...", 326, y - 1, 86, delegate { Browse(); });
            y += 32;
            Btn("글귀 고치기...", 56, y, 124, delegate { EditQuotes(); });
            Btn("예시 파일 만들기", 184, y, 124, delegate { MakeSample(); });
            Combo(quoteOrder, OverlaySpec.OrderLabels, 314, y + 2, 98);
            y += 34;
            Lbl("위치", 12, y + 3, 40);
            Combo(quotePos, OverlaySpec.PosLabels, 56, y, 150);
            quotePos.DropDownWidth = 190;
            Lbl("칸 너비", 216, y + 3, 52);
            quoteWidthNum.Minimum = 0; quoteWidthNum.Maximum = 100; quoteWidthNum.Location = new Point(270, y); quoteWidthNum.Size = new Size(56, 23);
            quoteWidthNum.ValueChanged += OnAnyChanged;
            host.Controls.Add(quoteWidthNum);
            Label wHint = Lbl("% (0=자동)", 330, y + 3, 82);
            wHint.ForeColor = Color.FromArgb(110, 110, 110);
            y += 32;
            PosRow(quoteXNum, quoteYNum, y);
            y += 34;
            Lbl("모양", 12, y + 3, 40);
            MakeEntry(shapeCombo, "+ 새 모양 그리기...", delegate { OpenShapeMaker(); });
            Combo(shapeCombo, new string[0], 56, y, 140);
            shapeCombo.DropDownWidth = 300;
            RefillShapes();
            Plus(200, y, delegate { return LayoutAddMenu(); }, "글귀 모양 그리기");
            shapeNumLabel = Lbl("각도", 238, y + 3, 34);
            quoteAngleNum.Minimum = -100; quoteAngleNum.Maximum = 100; quoteAngleNum.Location = new Point(272, y); quoteAngleNum.Size = new Size(54, 23);
            quoteAngleNum.ValueChanged += OnAnyChanged;
            host.Controls.Add(quoteAngleNum);
            shapeNumUnit = Lbl("도", 330, y + 3, 82);
            shapeNumUnit.ForeColor = Color.FromArgb(110, 110, 110);
            y += 32;
            Lbl("글꼴", 12, y + 3, 40);
            FontCombo(quoteFont, fonts, items[0].Font, 56, y, 318);
            Plus(380, y, delegate { return FontAddMenu(); }, "글꼴 넣기·받기");
            y += 34;
            Lbl("크기", 12, y + 3, 40);
            SizeNum(quoteSizeNum, 56, y);
            Lbl("%", 122, y + 3, 16);
            Check(sameLookCheck, "시계와 같은 스타일·색·강조", 150, y, 262);
            y += 32;
            Lbl("이모지", 12, y + 3, 44);
            Combo(quoteEmoji, QuoteItem.EmojiLabels, 56, y, 150);
            Check(tintGlowCheck, "강조 글자는 빛도 그 색", 212, y, 200);
            y += 36;
            quoteLookUi = new LookUi(this, host, y, "글귀 스타일");
        }

        void ShowShapeNumber()
        {
            string sh = ShapeValue();
            bool tilt = sh == "Tilt", arc = sh == "Arc";
            shapeNumLabel.Visible = quoteAngleNum.Visible = shapeNumUnit.Visible = tilt || arc;
            bool was = loading;
            loading = true;
            try
            {
                if (tilt) { shapeNumLabel.Text = "각도"; quoteAngleNum.Minimum = -90; quoteAngleNum.Maximum = 90; quoteAngleNum.Value = quoteAngle; shapeNumUnit.Text = "도 (-는 오른쪽 위로)"; }
                if (arc) { shapeNumLabel.Text = "휘기"; quoteAngleNum.Minimum = -100; quoteAngleNum.Maximum = 100; quoteAngleNum.Value = quoteBend; shapeNumUnit.Text = "(+ ∩ / - ∪)"; }
            }
            finally { loading = was; }
        }

        // ---------------- 글귀 칸 ----------------
        string SlotName(int i)
        {
            bool on = i == cur ? quoteCheck.Checked : items[i].On;
            return "글귀 " + (i + 1) + (on ? "" : " (꺼짐)");
        }

        void FillQuoteSlots()
        {
            bool was = loading;
            loading = true;
            try
            {
                quoteSlot.Items.Clear();
                for (int i = 0; i < items.Count; i++) quoteSlot.Items.Add(SlotName(i));
                quoteSlot.SelectedIndex = Math.Max(0, Math.Min(items.Count - 1, cur));
                addQuoteBtn.Enabled = items.Count < OverlaySpec.MaxQuotes;
                delQuoteBtn.Enabled = items.Count > 1;
            }
            finally { loading = was; }
        }

        // 편집 칸 → 지금 글귀 칸
        void StoreCurrent()
        {
            if (cur < 0 || cur >= items.Count || quoteLookUi == null) return;
            QuoteItem q = items[cur];
            q.On = quoteCheck.Checked; q.File = fileBox.Text.Trim().Trim(new char[] { '"' });
            q.Pos = At(OverlaySpec.PosValues, quotePos); q.Order = At(OverlaySpec.OrderValues, quoteOrder);
            q.X = quoteX; q.Y = quoteY; q.Font = FontOf(quoteFont);
            q.Appear = At(OverlaySpec.AppearValues, quoteAppear);
            q.Size = (int)quoteSizeNum.Value; q.Width = (int)quoteWidthNum.Value;
            q.Shape = ShapeValue(); q.Angle = quoteAngle; q.Bend = quoteBend;
            q.SameLook = sameLookCheck.Checked;
            q.Emoji = At(QuoteItem.EmojiValues, quoteEmoji);
            q.TintGlow = tintGlowCheck.Checked;
            q.Style = quoteLookUi.StyleValue; q.Color1 = quoteLookUi.C1; q.Color2 = quoteLookUi.C2; q.Edge = quoteLookUi.EdgeHex;
            q.Glow = quoteLookUi.Glow.Checked; q.GlowColor = quoteLookUi.GlowHex; q.Effect = quoteLookUi.EffectValue;
            q.Opacity = quoteLookUi.OpacityValue;
        }

        // 지금 글귀 칸 → 편집 칸
        void LoadCurrent()
        {
            QuoteItem q = items[cur];
            bool was = loading;
            loading = true;
            try
            {
                quoteCheck.Checked = q.On; fileBox.Text = q.File;
                quotePos.SelectedIndex = Math.Max(0, Array.IndexOf(OverlaySpec.PosValues, q.Pos));
                quoteOrder.SelectedIndex = Math.Max(0, Array.IndexOf(OverlaySpec.OrderValues, q.Order));
                quoteAppear.SelectedIndex = Math.Max(0, Array.IndexOf(OverlaySpec.AppearValues, q.Appear));
                quoteSizeNum.Value = Math.Max(quoteSizeNum.Minimum, Math.Min(quoteSizeNum.Maximum, q.Size));
                quoteWidthNum.Value = Math.Max(0, Math.Min(100, q.Width));
                SelectShape(q.Shape);
                quoteAngle = q.Angle; quoteBend = q.Bend;
                ShowShapeNumber();
                sameLookCheck.Checked = q.SameLook;
                quoteEmoji.SelectedIndex = Math.Max(0, Array.IndexOf(QuoteItem.EmojiValues, q.Emoji));
                tintGlowCheck.Checked = q.TintGlow;
                FillFontCombo(quoteFont, fontNames, q.Font);
                quoteLookUi.Load(q.Style, q.Color1, q.Color2, q.Edge, q.Glow, q.GlowColor, q.Effect, q.Opacity);
                quoteX = q.X; quoteY = q.Y; lastQuotePos = q.Pos;
                UpdateEnabled();
            }
            finally { loading = was; }
        }

        void SwitchQuote(int i)
        {
            if (i < 0 || i >= items.Count) return;
            if (i == cur) { FillQuoteSlots(); return; }
            StoreCurrent();
            cur = i;
            LoadCurrent();
            FillQuoteSlots();
            if (QuoteNo(selected) >= 0) selected = QuoteKey(cur);
            UpdateInfo();
            view.Invalidate();
        }

        // 새 글귀 칸: 지금 칸의 글꼴·스타일을 이어받고, 비어 있는 자리에
        void AddQuote()
        {
            if (items.Count >= OverlaySpec.MaxQuotes) return;
            StoreCurrent();
            QuoteItem n = items[cur].Clone();
            n.On = true;
            HashSet<string> used = new HashSet<string>();
            foreach (QuoteItem q in items) if (q.On) used.Add(q.Pos);
            if (clockCheck.Checked) used.Add(At(OverlaySpec.PosValues, clockPos));
            n.Pos = "TopCenter";
            foreach (string p in new string[] { "TopLeft", "TopRight", "TopCenter", "BottomCenter", "BottomLeft", "BottomRight" })
                if (!used.Contains(p)) { n.Pos = p; break; }
            n.X = 0.5; n.Y = 0.5;
            foreach (QuoteItem q in items) if (q.File == n.File && n.File.Length > 0) { n.Order = "Shuffle"; break; }   // 같은 파일이면 섞어서 (같은 줄이 겹치지 않게)
            items.Add(n);
            cur = items.Count - 1;
            LoadCurrent();
            FillQuoteSlots();
            selected = QuoteKey(cur);
            Rebuild(false);
        }

        void RemoveQuote()
        {
            if (items.Count <= 1) return;
            if (MessageBox.Show(this, "글귀 " + (cur + 1) + " 칸을 지울까요?", Text, MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return;
            items.RemoveAt(cur);
            cur = Math.Min(cur, items.Count - 1);
            LoadCurrent();
            FillQuoteSlots();
            selected = null;
            previewIdx = new int[0];
            Rebuild(false);
        }

        // ---------------- 모양 목록 (기본 + 꾸미기 팩 곡선) ----------------
        string ShapeValue()
        {
            if (shapeValues.Length == 0) return "Straight";
            return shapeValues[Math.Max(0, Math.Min(shapeValues.Length - 1, shapeCombo.SelectedIndex))];
        }

        void RefillShapes()
        {
            string keep = shapeValues.Length > 0 ? ShapeValue() : null;
            List<string> v = new List<string>(OverlaySpec.ShapeValues), l = new List<string>(OverlaySpec.ShapeLabels);
            foreach (KeyValuePair<string, string> kv in OverlayPacks.LayoutChoices()) { v.Add(kv.Key); l.Add("팩: " + kv.Value); }
            shapeValues = v.ToArray();
            bool was = loading;
            loading = true;
            try
            {
                shapeCombo.Items.Clear();
                shapeCombo.Items.AddRange(l.ToArray());
                AppendMakeEntry(shapeCombo);
                if (keep != null) SelectShape(keep);
            }
            finally { loading = was; }
        }

        void SelectShape(string shape)
        {
            int i = Array.IndexOf(shapeValues, shape);
            if (i < 0 && shape != null && shape.StartsWith("Pack:"))
            {
                int at = Math.Max(0, shapeCombo.Items.Count - (makeEntries.ContainsKey(shapeCombo) ? 1 : 0));
                shapeCombo.Items.Insert(at, "팩 (없음): " + OverlaySpec.StyleName(shape));
                List<string> v = new List<string>(shapeValues); v.Add(shape); shapeValues = v.ToArray();
                i = shapeValues.Length - 1;
            }
            shapeCombo.SelectedIndex = Math.Max(0, i);
            shapeCombo.Tag = shapeCombo.SelectedIndex;
        }

        void Browse()
        {
            using (OpenFileDialog d = new OpenFileDialog())
            {
                d.Filter = "글귀 파일 (*.txt)|*.txt|모든 파일 (*.*)|*.*";
                if (File.Exists(fileBox.Text)) d.InitialDirectory = Path.GetDirectoryName(fileBox.Text);
                if (d.ShowDialog(this) != DialogResult.OK) return;
                fileBox.Text = d.FileName;
                quoteCheck.Checked = true;
            }
        }

        void MakeSample()
        {
            // 첫 칸은 글귀.txt, 둘째 칸부터 글귀 2.txt ... (칸마다 다른 글귀를 쓰기 좋게)
            string path = Path.Combine(AppInfo.Dir, cur == 0 ? "글귀.txt" : "글귀 " + (cur + 1) + ".txt");
            try
            {
                if (!File.Exists(path))
                {
                    Directory.CreateDirectory(AppInfo.Dir);
                    File.WriteAllLines(path, new string[] {
                        "# 바탕화면 글귀" + (cur == 0 ? "" : " (" + (cur + 1) + "번 칸)") + " - 한 줄에 하나씩. # 로 시작하는 줄은 건너뛰어요.",
                        "오늘도 수고했어요. 천천히 가도 괜찮아요.",
                        "작은 일에도 웃을 수 있는 하루",
                        "지금 이 순간도 충분히 좋아요.",
                        "쉬어 가는 것도 앞으로 가는 거예요."
                    }, new System.Text.UTF8Encoding(true));
                }
                fileBox.Text = path;
                quoteCheck.Checked = true;
            }
            catch (Exception ex) { MessageBox.Show(this, "예시 파일을 만들지 못했어요: " + ex.Message, Text); }
        }

        // 글귀 고치기 창 (메모장 없이 글귀를 고치고 이모티콘을 넣음). 파일이 없으면 이 칸의 기본 파일로 새로 만듦
        void EditQuotes()
        {
            StoreCurrent();
            string path = fileBox.Text.Trim().Trim(new char[] { '"' });
            bool fresh = path.Length == 0;
            if (fresh) path = Path.Combine(AppInfo.Dir, cur == 0 ? "글귀.txt" : "글귀 " + (cur + 1) + ".txt");
            List<string> users = new List<string>();
            for (int i = 0; i < items.Count; i++)
                if (i == cur || SamePath(items[i].File, path)) users.Add((i + 1).ToString());
            string info = users.Count > 1 ? "글귀 " + string.Join("·", users.ToArray()) + " 칸이 같이 쓰는 파일" : "글귀 " + (cur + 1) + " 칸";
            bool saved;
            OverlaySpec now = Read();
            using (QuoteEditorForm f = new QuoteEditorForm(path, items[cur].Font, info, now, cur, monW, monH, backdrop))
            {
                f.ShowDialog(this);
                saved = f.Saved;
            }
            if (!saved) return;
            if (fresh || !SamePath(fileBox.Text.Trim().Trim(new char[] { '"' }), path)) { fileBox.Text = path; quoteCheck.Checked = true; }
            previewIdx = new int[0];
            Rebuild(false);
        }

        static bool SamePath(string a, string b)
        {
            if (string.IsNullOrEmpty(a) || string.IsNullOrEmpty(b)) return false;
            try { return string.Equals(Path.GetFullPath(a.Trim().Trim('"')), Path.GetFullPath(b.Trim().Trim('"')), StringComparison.OrdinalIgnoreCase); }
            catch (Exception) { return string.Equals(a, b, StringComparison.OrdinalIgnoreCase); }
        }
    }
}
