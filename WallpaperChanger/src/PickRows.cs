// 6.9.8: 목록에서 드래그로 여러 줄 선택하기 (pc 가꾸기 공통 규칙). Ctrl·Shift 클릭과 Ctrl+A 도 됨
//  - 목록 상자(ListBox)는 윈도우 기본 기능으로 됨. 표 목록(ListView)은 줄에서 드래그를 시작하면 윈도우가 '물건 옮기기'로 보고
//    아무 일도 안 하므로, 그 알림을 받아 시작한 줄부터 마우스가 있는 줄까지 직접 선택함
//  - 체크 상자가 있는 표에서 여러 줄을 선택하고 한 줄의 체크를 바꾸면(클릭·스페이스) 선택한 줄이 모두 같은 값이 됨
//  - 새 목록을 만들면 Attach 를 붙임. 한 줄만 선택하는 게 맞는 목록(프로필: 바꾸기·덮어쓰기가 하나에만 하는 일)은 붙이지 않고 까닭을 적어 둠
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Windows.Forms;

namespace WallpaperChanger
{
    public static class PickRows
    {
        // 목록 상자. 선택이 바뀐 알림은 그 목록의 SelectedIndexChanged 그대로
        public static void Attach(ListBox b)
        {
            b.SelectionMode = SelectionMode.MultiExtended;
            b.KeyDown += delegate (object s, KeyEventArgs e)
            {
                if (e.KeyData != (Keys.Control | Keys.A)) return;
                e.Handled = e.SuppressKeyPress = true;
                b.BeginUpdate();
                for (int i = 0; i < b.Items.Count; i++) b.SetSelected(i, true);
                b.EndUpdate();
            };
        }

        // 표 목록. changed = 선택이 바뀌었을 때 (드래그하는 동안은 줄마다 부르지 않고 손을 뗄 때 한 번). 할 일이 없으면 null
        public static void Attach(ListView v, Action changed) { new Drag(v, changed); }

        sealed class Drag
        {
            readonly ListView v;
            readonly Action changed;
            readonly Timer tick = new Timer();   // 목록 밖으로 끌고 있을 때 저절로 넘기기
            bool on, busy, keepChecks;
            ListViewItem from, last;
            readonly HashSet<ListViewItem> keep = new HashSet<ListViewItem>();   // Ctrl 을 누르고 시작: 전에 선택한 줄도 그대로

            public Drag(ListView v, Action changed)
            {
                this.v = v;
                this.changed = changed;
                v.MultiSelect = true;
                v.SelectedIndexChanged += delegate { if (!busy && changed != null) changed(); };
                v.ItemDrag += Begin;
                v.MouseMove += delegate { if (on) { v.Capture = true; Follow(); } };   // 윈도우 폼이 움직일 때마다 마우스를 놓아서 다시 잡음
                v.MouseUp += delegate { keepChecks = false; End(); };
                v.KeyDown += delegate (object s, KeyEventArgs e)
                {
                    keepChecks = v.CheckBoxes && e.Shift && e.KeyCode != Keys.Space;
                    if (e.KeyData == Keys.Space && v.CheckBoxes && v.SelectedItems.Count > 1)
                    {
                        // 여러 줄: 테두리가 있는 줄(선택한 줄일 때)의 반대로 모두 같게
                        e.Handled = e.SuppressKeyPress = true;
                        ListViewItem f = v.FocusedItem;
                        bool want = !(f != null && f.Selected ? f : v.SelectedItems[0]).Checked;
                        foreach (ListViewItem it in v.SelectedItems) if (it.Checked != want) it.Checked = want;
                        return;
                    }
                    if (e.KeyData != (Keys.Control | Keys.A)) return;
                    e.Handled = e.SuppressKeyPress = true;
                    All();
                };
                v.ItemChecked += OnChecked;
                // 윈도우 표는 체크 상자가 있으면 Shift 로 여러 줄을 선택할 때 체크까지 바꿔 버림 (선택만 하려던 예약이 꺼짐).
                // 줄을 더블클릭해도 바뀜 (누르고 바로 드래그하면 더블클릭이 됨). 체크는 체크 상자를 직접 누르거나 스페이스로만 바뀌게
                v.MouseDown += delegate (object s, MouseEventArgs e)
                {
                    keepChecks = v.CheckBoxes && (e.Clicks > 1 || (Control.ModifierKeys & (Keys.Shift | Keys.Control)) != 0) && v.HitTest(e.Location).Location != ListViewHitTestLocations.StateImage;
                };
                v.KeyUp += delegate { keepChecks = false; };
                v.LostFocus += delegate { keepChecks = false; };
                v.ItemCheck += delegate (object s, ItemCheckEventArgs e) { if (keepChecks) e.NewValue = e.CurrentValue; };
                tick.Interval = 60;
                tick.Tick += delegate { if ((Control.MouseButtons & MouseButtons.Left) == 0) End(); else Follow(); };
                v.Disposed += delegate { tick.Dispose(); };
            }

            // 선택한 줄 가운데 하나의 체크가 바뀌면 나머지 선택한 줄도 같게. 윈도우가 먼저 다 바꾼 뒤에 (알림 도중에 바꾸면 서로 뒤집힐 수 있음)
            ListViewItem lead;

            void OnChecked(object sender, ItemCheckedEventArgs e)
            {
                if (lead != null || !v.IsHandleCreated || !v.Focused || !e.Item.Selected || v.SelectedItems.Count < 2) return;
                lead = e.Item;
                v.BeginInvoke((MethodInvoker)delegate
                {
                    try
                    {
                        bool want = lead.Checked;
                        foreach (ListViewItem it in v.SelectedItems) if (it.Checked != want) it.Checked = want;
                    }
                    finally { lead = null; }
                });
            }

            void All()
            {
                busy = true;
                v.BeginUpdate();
                try { foreach (ListViewItem it in v.Items) it.Selected = true; }
                finally { v.EndUpdate(); busy = false; }
                if (changed != null) changed();
            }

            void Begin(object sender, ItemDragEventArgs e)
            {
                ListViewItem it = e.Item as ListViewItem;
                if (e.Button != MouseButtons.Left || it == null || on) return;
                keep.Clear();
                if ((Control.ModifierKeys & Keys.Control) != 0) foreach (ListViewItem s in v.SelectedItems) keep.Add(s);
                from = it; last = null;
                on = busy = true;
                v.Capture = true;
                tick.Start();
                Follow();
            }

            void End()
            {
                if (!on) return;
                on = busy = false;
                tick.Stop();
                v.Capture = false;
                from = last = null;
                keep.Clear();
                if (changed != null) changed();
            }

            // 보이는 차례대로의 줄들 (묶음이 있으면 묶음 차례)
            List<ListViewItem> Rows()
            {
                List<ListViewItem> l = new List<ListViewItem>(v.Items.Count);
                foreach (ListViewItem it in v.Items) l.Add(it);
                if (Grouped) l.Sort(delegate (ListViewItem a, ListViewItem b) { return a.Bounds.Top.CompareTo(b.Bounds.Top); });
                return l;
            }

            bool Grouped { get { return v.ShowGroups && v.Groups.Count > 0; } }

            // 마우스가 있는 줄. 목록 위·아래로 벗어났으면 보이는 줄의 바로 앞·뒤 (그래서 한 줄씩 넘어감)
            int RowAt(int y, List<ListViewItem> rows)
            {
                int bottom = v.ClientSize.Height;
                if (Grouped)
                {
                    // 묶음 제목이 줄 사이에 있어서 계산 대신 줄마다 자리를 봄
                    int at = 0, was = last == null ? 0 : rows.IndexOf(last);
                    for (int i = 0; i < rows.Count; i++)
                    {
                        Rectangle r = rows[i].Bounds;
                        if (y >= bottom ? r.Bottom > bottom : r.Top > (y < 0 ? 24 : y)) return y >= bottom ? Math.Max(i, was + 1) : y < 0 ? Math.Min(at, was - 1) : at;
                        at = i;
                    }
                    return y < 0 ? was - 1 : rows.Count - 1;
                }
                ListViewItem top = v.TopItem;
                if (top == null) return -1;
                Rectangle t = top.Bounds;
                int h = Math.Max(1, t.Height), first = top.Index, lastSeen = first + Math.Max(0, (bottom - t.Top) / h - 1);
                int row = first + (int)Math.Floor((y - t.Top) / (double)h);
                return Math.Max(first - 1, Math.Min(lastSeen + 1, row));
            }

            void Follow()
            {
                List<ListViewItem> rows = Rows();
                int a = rows.IndexOf(from);
                if (rows.Count == 0 || a < 0) { End(); return; }   // 끄는 사이에 목록이 바뀜
                int b = RowAt(v.PointToClient(Control.MousePosition).Y, rows);
                if (b < 0) b = 0;
                if (b >= rows.Count) b = rows.Count - 1;
                if (rows[b] == last) return;
                last = rows[b];
                int lo = Math.Min(a, b), hi = Math.Max(a, b);
                for (int i = 0; i < rows.Count; i++)
                {
                    bool want = (i >= lo && i <= hi) || keep.Contains(rows[i]);
                    if (rows[i].Selected != want) rows[i].Selected = want;
                }
                last.Focused = true;
                last.EnsureVisible();
            }
        }
    }
}
