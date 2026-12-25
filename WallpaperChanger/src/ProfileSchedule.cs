// 6.8.0: 프로필 예약 — 요일·시각마다 프로필을 저절로 바꿈
//  - '프로필 예약.txt' (메모장으로도 고칠 수 있는 글자 파일). 프로필은 settings.ini 를 통째로 바꾸므로 예약은 settings.ini 밖에 둠
//  - 시간표처럼: 지금 시각 기준으로 가장 최근에 시작된 예약이 새로 생기면(그 시각이 지나면) 한 번 바꿈
//  - 손으로 바꾸면 다음 예약 시각까지 그대로. PC 가 꺼져 있던 동안 지난 예약은 켤 때 따라감
//  - 예약을 저장하면 그때부터 (저장하기 전 시각의 예약은 따라가지 않음)
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Text;
using System.Windows.Forms;

namespace WallpaperChanger
{
    public static class ProfileSchedule
    {
        public sealed class Rule
        {
            public int Days;       // 1 = 월, 2 = 화, 4 = 수, … 64 = 일
            public int Minute;     // 0 ~ 1439 (하루 중 몇 분째)
            public string Profile = "";
            public bool On = true;
        }

        public const int Weekdays = 31, Weekend = 96, Everyday = 127;
        static readonly string[] DayNames = { "월", "화", "수", "목", "금", "토", "일" };
        const string OffMark = "# (꺼 둠) ";

        public static string FilePath { get { return Path.Combine(AppInfo.Dir, "프로필 예약.txt"); } }

        // 요일 글자 (DayOfWeek → 비트)
        public static int Bit(DayOfWeek d) { return 1 << (((int)d + 6) % 7); }

        public static string DaysText(int days)
        {
            days &= Everyday;
            if (days == Everyday) return "매일";
            if (days == Weekdays) return "평일";
            if (days == Weekend) return "주말";
            StringBuilder b = new StringBuilder();
            for (int i = 0; i < 7; i++) if ((days & (1 << i)) != 0) b.Append(DayNames[i]);
            return b.ToString();
        }

        public static bool TryParseDays(string s, out int days)
        {
            days = 0;
            s = (s ?? "").Trim();
            if (s == "매일") { days = Everyday; return true; }
            if (s == "평일") { days = Weekdays; return true; }
            if (s == "주말") { days = Weekend; return true; }
            foreach (char c in s)
            {
                int i = Array.IndexOf(DayNames, c.ToString());
                if (i < 0) { if (c == ',' || c == '·' || c == ' ') continue; days = 0; return false; }
                days |= 1 << i;
            }
            return days != 0;
        }

        public static string TimeText(int minute) { return (minute / 60).ToString("00") + ":" + (minute % 60).ToString("00"); }

        static bool TryParseTime(string s, out int minute)
        {
            minute = 0;
            string[] p = (s ?? "").Split(':');
            int h, m;
            if (p.Length != 2 || !int.TryParse(p[0], NumberStyles.Integer, CultureInfo.InvariantCulture, out h) ||
                !int.TryParse(p[1], NumberStyles.Integer, CultureInfo.InvariantCulture, out m)) return false;
            if (h < 0 || h > 23 || m < 0 || m > 59) return false;
            minute = h * 60 + m;
            return true;
        }

        public static List<Rule> Load(out bool enabled)
        {
            bool failed;
            return Load(out enabled, out failed);
        }

        // failed = 파일은 있는데 못 읽음 (6.9.7: 이때 저장하면 예약이 모두 지워지므로 저장하지 않게 알려 줌)
        public static List<Rule> Load(out bool enabled, out bool failed)
        {
            string error;
            List<Rule> rules = Read(out enabled, out error);
            failed = error != null;
            if (failed) Log.Write("프로필 예약을 읽지 못했어요: " + error);
            return rules;
        }

        // error = 못 읽은 까닭 (읽었으면 null, 파일이 없는 것은 빈 목록)
        static List<Rule> Read(out bool enabled, out string error)
        {
            enabled = false;
            error = null;
            List<Rule> rules = new List<Rule>();
            try
            {
                foreach (string raw in SafeFile.ReadLines(FilePath, Encoding.UTF8))
                {
                    string l = raw.Trim();
                    if (l.Length == 0) continue;
                    if (l.StartsWith("예약:", StringComparison.Ordinal)) { enabled = l.Substring(3).Trim() == "켜기"; continue; }
                    bool on = true;
                    if (l.StartsWith(OffMark.Trim(), StringComparison.Ordinal)) { on = false; l = l.Substring(OffMark.Trim().Length).Trim(); }
                    else if (l.StartsWith("#", StringComparison.Ordinal)) continue;
                    string[] w = l.Split(new char[] { ' ', '\t' }, 3, StringSplitOptions.RemoveEmptyEntries);
                    Rule r = new Rule();
                    if (w.Length < 3 || !TryParseDays(w[0], out r.Days) || !TryParseTime(w[1], out r.Minute)) continue;
                    r.Profile = w[2].Trim();
                    r.On = on;
                    if (r.Profile.Length > 0) rules.Add(r);
                }
            }
            catch (Exception ex) { error = ex.Message; }
            return rules;
        }

        public static void Save(List<Rule> rules, bool enabled)
        {
            List<string> lines = new List<string>();
            lines.Add("# 바탕화면 자동 변경기 - 프로필 예약");
            lines.Add("# 한 줄에 하나: 요일 시각 프로필   (요일: 매일 · 평일 · 주말 · 월화수목금토일 글자, 예: 월수금)");
            lines.Add("# 맨 앞이 '# (꺼 둠)' 이면 쉬는 줄. 아래 '예약: 켜기 / 끄기' 로 전체를 켜고 꺼요.");
            lines.Add("예약: " + (enabled ? "켜기" : "끄기"));
            foreach (Rule r in rules)
                lines.Add((r.On ? "" : OffMark) + DaysText(r.Days) + " " + TimeText(r.Minute) + " " + r.Profile);
            SafeFile.Write(FilePath, string.Join("\r\n", lines.ToArray()) + "\r\n", new UTF8Encoding(true), false, true);   // 6.9.7: 한 번에 바꿔치기
            // 저장한 때부터: 저장 전 시각의 예약은 따라가지 않음
            Engine.SetText("ScheduleFired", DateTime.Now.Ticks.ToString(CultureInfo.InvariantCulture));
        }

        // now 까지 가장 최근에 시작된 예약 (지난 8일 안). 없으면 null
        public static Rule Latest(List<Rule> rules, DateTime now, out DateTime at)
        {
            at = DateTime.MinValue;
            Rule best = null;
            foreach (Rule r in rules)
            {
                if (!r.On) continue;
                for (int back = 0; back <= 7; back++)
                {
                    DateTime day = now.Date.AddDays(-back);
                    if ((r.Days & Bit(day.DayOfWeek)) == 0) continue;
                    DateTime t = day.AddMinutes(r.Minute);
                    if (t > now) continue;
                    if (t > at) { at = t; best = r; }
                    break;
                }
            }
            return best;
        }

        // now 뒤에 처음 오는 예약. 없으면 null
        public static Rule Next(List<Rule> rules, DateTime now, out DateTime at)
        {
            at = DateTime.MaxValue;
            Rule best = null;
            foreach (Rule r in rules)
            {
                if (!r.On) continue;
                for (int ahead = 0; ahead <= 7; ahead++)
                {
                    DateTime day = now.Date.AddDays(ahead);
                    if ((r.Days & Bit(day.DayOfWeek)) == 0) continue;
                    DateTime t = day.AddMinutes(r.Minute);
                    if (t <= now) continue;
                    if (t < at) { at = t; best = r; }
                    break;
                }
            }
            return best;
        }

        public static string WhenText(DateTime at, DateTime now)
        {
            string d = at.Date == now.Date ? "오늘" : at.Date == now.Date.AddDays(1) ? "내일" : at.ToString("M월 d일") + "(" + DayNames[((int)at.DayOfWeek + 6) % 7] + ")";
            return d + " " + at.ToString("HH:mm");
        }

        // ---------------- 알림 영역이 5초마다 부름 ----------------
        static DateTime fileStamp = DateTime.MinValue;
        static List<Rule> cached = new List<Rule>();
        static bool cachedOn;
        static int readFails;          // 6.10.1: 예약 파일을 이어서 못 읽은 횟수
        const int QuickReads = 36;     //  이만큼(3분)은 5초마다, 그 뒤에는 1분마다 다시 읽어 봄

        // 지금 바꿔야 할 예약이 있으면 그 예약 (한 번만). 바꿀 수 없는 때(설정 창·바꾸는 중)면 null 을 돌려주고 다음에 다시
        public static Rule Due(DateTime now, out DateTime at)
        {
            at = DateTime.MinValue;
            try
            {
                DateTime st = File.Exists(FilePath) ? File.GetLastWriteTimeUtc(FilePath) : DateTime.MinValue;
                if (st != fileStamp)
                {
                    // 6.10.1: 못 읽었으면 읽은 것으로 치지 않고 다음에 다시 (예전엔 빈 목록으로 알아서, 다시 켤 때까지 예약이 모두 안 돌았음)
                    if (readFails > QuickReads && ++readFails % 12 != 0) return null;
                    bool on;
                    string error;
                    List<Rule> rules = Read(out on, out error);
                    if (error != null)
                    {
                        if (readFails++ == 0) Log.Write("프로필 예약을 읽지 못했어요 (5초마다 다시 읽어 봐요): " + error);
                        else if (readFails == QuickReads) Log.Write("프로필 예약을 3분째 읽지 못해서 예약이 멈춰 있어요 (1분마다 다시 읽어 봐요): " + error);
                        return null;
                    }
                    if (readFails > 0) Log.Write("프로필 예약을 다시 읽었어요");
                    readFails = 0;
                    fileStamp = st; cached = rules; cachedOn = on;
                }
            }
            catch (Exception) { }
            if (!cachedOn || cached.Count == 0) return null;
            Rule r = Latest(cached, now, out at);
            if (r == null) return null;
            long fired;
            if (!long.TryParse(Engine.GetText("ScheduleFired"), NumberStyles.Integer, CultureInfo.InvariantCulture, out fired))
            {
                // 처음: 지금부터 (지난 예약은 따라가지 않음)
                Engine.SetText("ScheduleFired", now.Ticks.ToString(CultureInfo.InvariantCulture));
                return null;
            }
            return at.Ticks > fired ? r : null;
        }

        public static void MarkFired(DateTime at)
        {
            Engine.SetText("ScheduleFired", at.Ticks.ToString(CultureInfo.InvariantCulture));
        }
    }

    // 6.9.1: 프로필 예약 고치기 — 설정 창 '프로필' 탭 안 (예전 '프로필 예약' 창과 탭의 보기 목록을 하나로)
    //  고치면 바로 저장 (프로필 탭의 다른 버튼처럼). 예약 켜기·다음 예약을 한 줄로, 목록에서 줄마다 켬/끔
    public class ScheduleEditor : UserControl
    {
        readonly CheckBox enabledCheck = new CheckBox();
        readonly Label nextLabel = new Label();
        readonly ListView list = new ListView();
        readonly CheckBox[] dayChecks = new CheckBox[7];
        readonly DateTimePicker timePick = new DateTimePicker();
        readonly ComboBox profileCombo = new ComboBox();
        readonly Button addBtn = new Button(), editBtn = new Button(), delBtn = new Button();
        bool filling, saveSoon;

        public ScheduleEditor()
        {
            Size = new Size(468, 290);

            enabledCheck.Name = "planOn";
            enabledCheck.Text = "프로필 예약 켜기";
            enabledCheck.Location = new Point(0, 0); enabledCheck.Size = new Size(150, 24);
            enabledCheck.Font = new Font(Font, FontStyle.Bold);
            Controls.Add(enabledCheck);
            nextLabel.Name = "planNext";
            nextLabel.Location = new Point(156, 3); nextLabel.Size = new Size(312, 22); nextLabel.UseMnemonic = false;
            Controls.Add(nextLabel);

            list.Name = "planList";
            list.View = View.Details;
            list.FullRowSelect = true;
            list.HideSelection = false;
            list.CheckBoxes = true;
            list.Location = new Point(0, 28); list.Size = new Size(468, 116);
            list.Columns.Add("요일", 130);
            list.Columns.Add("시각", 70);
            list.Columns.Add("프로필", 240);
            PickRows.Attach(list, delegate { LoadSelected(); UpdateButtons(); });   // 6.9.8: 드래그로 여러 줄
            // 줄의 켬/끔을 바꾸면 저장. 창이 처음 그려질 때도 윈도우가 같은 알림을 보내므로 저장해 둔 값과 다를 때만
            list.ItemChecked += delegate (object o, ItemCheckedEventArgs e)
            {
                if (filling || !list.Focused) return;   // 사용자가 누른 것만 (누르면 목록에 포커스가 옴)
                ProfileSchedule.Rule r = e.Item.Tag as ProfileSchedule.Rule;
                if (r != null && r.On == e.Item.Checked) return;
                if (saveSoon) return;   // 6.9.8: 여러 줄이 한꺼번에 바뀌면 다 바뀐 뒤에 한 번만 저장
                saveSoon = true;
                BeginInvoke((MethodInvoker)delegate { BeginInvoke((MethodInvoker)delegate { saveSoon = false; UpdateNext(); SaveAll(); }); });
            };
            Controls.Add(list);

            Label dl = new Label(); dl.Text = "요일"; dl.Location = new Point(0, 156); dl.Size = new Size(44, 22); Controls.Add(dl);
            string[] names = { "월", "화", "수", "목", "금", "토", "일" };
            for (int i = 0; i < 7; i++)
            {
                CheckBox c = new CheckBox();
                c.Name = "planDay" + i;
                c.Appearance = Appearance.Button;
                c.TextAlign = ContentAlignment.MiddleCenter;
                c.Text = names[i];
                c.Location = new Point(44 + i * 34, 152); c.Size = new Size(32, 28);
                dayChecks[i] = c;
                Controls.Add(c);
            }
            Button every = SmallButton("매일", 288, 152), week = SmallButton("평일", 348, 152), end = SmallButton("주말", 408, 152);
            every.Click += delegate { SetDays(ProfileSchedule.Everyday); };
            week.Click += delegate { SetDays(ProfileSchedule.Weekdays); };
            end.Click += delegate { SetDays(ProfileSchedule.Weekend); };

            Label tl = new Label(); tl.Text = "시각"; tl.Location = new Point(0, 190); tl.Size = new Size(44, 22); Controls.Add(tl);
            timePick.Name = "planTime";
            timePick.Format = DateTimePickerFormat.Custom;
            timePick.CustomFormat = "HH:mm";
            timePick.ShowUpDown = true;
            timePick.Location = new Point(44, 186); timePick.Size = new Size(80, 24);
            timePick.Value = DateTime.Today.AddHours(23);
            Controls.Add(timePick);
            Label pl = new Label(); pl.Text = "프로필"; pl.Location = new Point(136, 190); pl.Size = new Size(46, 22); Controls.Add(pl);
            profileCombo.Name = "planProfile";
            profileCombo.DropDownStyle = ComboBoxStyle.DropDownList;
            profileCombo.Location = new Point(184, 186); profileCombo.Size = new Size(284, 24);
            Controls.Add(profileCombo);

            addBtn.Name = "planAdd"; addBtn.Text = "추가"; addBtn.Location = new Point(184, 218); addBtn.Size = new Size(88, 28);
            editBtn.Name = "planEdit"; editBtn.Text = "선택한 줄 고치기"; editBtn.Location = new Point(276, 218); editBtn.Size = new Size(112, 28);
            delBtn.Name = "planDel"; delBtn.Text = "지우기"; delBtn.Location = new Point(392, 218); delBtn.Size = new Size(76, 28);
            addBtn.Click += delegate { AddOrEdit(null); };
            editBtn.Click += delegate { if (list.SelectedItems.Count == 1) AddOrEdit(list.SelectedItems[0]); };
            delBtn.Click += delegate { if (list.SelectedItems.Count < 2 || MessageBox.Show(FindForm(), RemoveQuestion(), "프로필 예약", MessageBoxButtons.YesNo, MessageBoxIcon.Question) == DialogResult.Yes) RemoveSelected(); };   // 여러 줄이면 한 번 물어봄
            DeleteKey.Attach(list, RemoveQuestion, RemoveSelected);   // 6.9.4
            Controls.AddRange(new Control[] { addBtn, editBtn, delBtn });

            Label hint = new Label();
            hint.Text = "정한 시각에 그 프로필로 바꾸고 새 화면으로. 직접 바꾸면 다음 예약까지 그대로.\n" +
                        "PC가 꺼져 있었으면 켤 때 지난 예약을 따라가요. 고치면 바로 저장돼요.";
            hint.Location = new Point(0, 254); hint.Size = new Size(468, 36);
            hint.ForeColor = Color.FromArgb(110, 110, 110);
            Controls.Add(hint);

            Reload();
            ListSorter.Attach(list);
            enabledCheck.CheckedChanged += delegate { if (!filling) { UpdateNext(); SaveAll(); } };
            SetDays(ProfileSchedule.Everyday);
        }

        bool loadFailed;   // 6.9.7: 목록을 못 읽은 채로 저장하지 않게

        // 파일에서 다시 읽음 (프로필 이름을 바꾼 뒤 등)
        public void Reload()
        {
            string keep = profileCombo.SelectedItem as string;
            profileCombo.Items.Clear();
            foreach (string n in Profiles.List()) profileCombo.Items.Add(n);
            int k = keep == null ? -1 : profileCombo.FindStringExact(keep);
            if (k >= 0) profileCombo.SelectedIndex = k;
            else if (profileCombo.Items.Count > 0) profileCombo.SelectedIndex = 0;
            bool on;
            List<ProfileSchedule.Rule> rules = ProfileSchedule.Load(out on, out loadFailed);
            filling = true;
            try
            {
                enabledCheck.Checked = on || rules.Count == 0;
                list.BeginUpdate();
                list.Items.Clear();
                foreach (ProfileSchedule.Rule r in rules) list.Items.Add(ItemOf(r));
                int i = 0;
                foreach (ListViewItem it in list.Items) { it.Name = i.ToString("D6"); i++; }   // 정렬 '원래 순서'
                list.EndUpdate();
            }
            finally { filling = false; }
            UpdateNext();
            UpdateButtons();
        }

        Button SmallButton(string text, int x, int y)
        {
            Button b = new Button(); b.Text = text; b.Location = new Point(x, y); b.Size = new Size(56, 28);
            Controls.Add(b);
            return b;
        }

        void SetDays(int days) { for (int i = 0; i < 7; i++) dayChecks[i].Checked = (days & (1 << i)) != 0; }

        int Days()
        {
            int d = 0;
            for (int i = 0; i < 7; i++) if (dayChecks[i].Checked) d |= 1 << i;
            return d;
        }

        static ListViewItem ItemOf(ProfileSchedule.Rule r)
        {
            ListViewItem it = new ListViewItem(new string[] { ProfileSchedule.DaysText(r.Days), ProfileSchedule.TimeText(r.Minute), r.Profile });
            it.Checked = r.On;
            it.Tag = r;
            return it;
        }

        void LoadSelected()
        {
            if (list.SelectedItems.Count != 1) return;   // 여러 줄이면 아래 칸은 그대로 둠
            ProfileSchedule.Rule r = list.SelectedItems[0].Tag as ProfileSchedule.Rule;
            if (r == null) return;
            SetDays(r.Days);
            timePick.Value = DateTime.Today.AddMinutes(r.Minute);
            int i = profileCombo.FindStringExact(r.Profile);
            if (i >= 0) profileCombo.SelectedIndex = i;
        }

        void AddOrEdit(ListViewItem target)
        {
            if (Days() == 0) { MessageBox.Show(FindForm(), "요일을 하나 이상 선택해 주세요.", "프로필 예약"); return; }
            if (profileCombo.SelectedItem == null) { MessageBox.Show(FindForm(), "프로필을 선택해 주세요. 먼저 위에서 '지금 설정으로 새로...'로 저장해 두면 돼요.", "프로필 예약"); return; }
            ProfileSchedule.Rule r = new ProfileSchedule.Rule();
            r.Days = Days();
            r.Minute = timePick.Value.Hour * 60 + timePick.Value.Minute;
            r.Profile = (string)profileCombo.SelectedItem;
            r.On = target == null || target.Checked;
            ListViewItem it = ItemOf(r);
            filling = true;
            try
            {
                if (target == null) list.Items.Add(it);
                else list.Items[target.Index] = it;
            }
            finally { filling = false; }
            list.SelectedItems.Clear();
            it.Selected = true;
            UpdateNext();
            UpdateButtons();
            SaveAll();
        }

        string RemoveQuestion()
        {
            int n = list.SelectedItems.Count;
            if (n > 1) return "선택한 예약 " + n + "개를 지울까요?\n(바로 저장돼요)";
            ProfileSchedule.Rule r = n == 0 ? null : list.SelectedItems[0].Tag as ProfileSchedule.Rule;
            return r == null ? null : "'" + ProfileSchedule.DaysText(r.Days) + " " + ProfileSchedule.TimeText(r.Minute) + " · " + r.Profile + "' 예약을 지울까요?\n(바로 저장돼요)";
        }

        void RemoveSelected()
        {
            if (list.SelectedItems.Count == 0) return;
            List<ListViewItem> gone = new List<ListViewItem>();
            foreach (ListViewItem it in list.SelectedItems) gone.Add(it);
            foreach (ListViewItem it in gone) list.Items.Remove(it);
            UpdateNext(); UpdateButtons(); SaveAll();
        }

        List<ProfileSchedule.Rule> Rules()
        {
            List<ProfileSchedule.Rule> l = new List<ProfileSchedule.Rule>();
            foreach (ListViewItem it in list.Items)
            {
                ProfileSchedule.Rule r = it.Tag as ProfileSchedule.Rule;
                if (r == null) continue;
                r.On = it.Checked;
                l.Add(r);
            }
            return l;
        }

        void UpdateButtons()
        {
            editBtn.Enabled = list.SelectedItems.Count == 1;
            delBtn.Enabled = list.SelectedItems.Count > 0;
            addBtn.Enabled = profileCombo.Items.Count > 0;
        }

        void UpdateNext()
        {
            if (!enabledCheck.Checked) { nextLabel.Text = "꺼져 있어요"; return; }
            DateTime at, now = DateTime.Now;
            ProfileSchedule.Rule r = ProfileSchedule.Next(Rules(), now, out at);
            nextLabel.Text = r == null ? "다음 예약: 없음" : "다음: " + ProfileSchedule.WhenText(at, now) + " → '" + r.Profile + "'";
        }

        bool SaveAll()
        {
            if (loadFailed)
            {
                MessageBox.Show(FindForm(), "예약 파일을 읽지 못한 상태라 저장하지 않았어요. 목록을 다시 읽을게요. 한 번 더 해 주세요.", "프로필 예약");
                Reload();
                return false;
            }
            try
            {
                List<ProfileSchedule.Rule> rules = Rules();
                ProfileSchedule.Save(rules, enabledCheck.Checked);
                Log.Write("프로필 예약 저장: " + (enabledCheck.Checked ? "켬" : "끔") + ", " + rules.Count + "개" + (rules.Count > 0 ? " (" + Describe(rules) + ")" : ""));
                return true;
            }
            catch (Exception ex)
            {
                MessageBox.Show(FindForm(), "예약을 저장하지 못했어요: " + ex.Message, "프로필 예약");
                return false;
            }
        }

        static string Describe(List<ProfileSchedule.Rule> rules)
        {
            List<string> p = new List<string>();
            foreach (ProfileSchedule.Rule r in rules)
                p.Add((r.On ? "" : "(꺼 둠) ") + ProfileSchedule.DaysText(r.Days) + " " + ProfileSchedule.TimeText(r.Minute) + " " + r.Profile);
            return string.Join(", ", p.ToArray());
        }
    }
}
