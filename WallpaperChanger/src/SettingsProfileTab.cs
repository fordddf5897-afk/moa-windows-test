// 6.8.3: 설정 창 '프로필' 탭 — 프로필 저장·바꾸기·덮어쓰기·이름 바꾸기·지우기, 프로필 예약 (6.9.1: 탭 안에서 바로 고침)
//  (예전엔 알림 메뉴 → 프로필 과 일반 탭에 흩어져 있었음. 알림 메뉴의 프로필 목록은 빠르게 바꾸기용으로 남김)
//  프로필 = 그때의 settings.ini 사본. 바꾸면 설정 창을 닫고 그 프로필로 한 번 바꾼 뒤 다시 엶 (창의 칸을 새 설정으로 다시 채우려고)
using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Windows.Forms;

namespace WallpaperChanger
{
    public partial class SettingsForm
    {
        public string PendingProfile;   // 닫은 뒤 이 프로필로 바꾸고 설정 창을 다시 엶 (AppController.ShowSettings)
        ListView profList;
        ScheduleEditor planEditor;   // 6.9.1: 예약은 탭 안에서 바로 고침 (예전 '예약 고치기' 창)
        TabPage profPage;

        void BuildProfileTab(TabPage p)
        {
            profPage = p;
            Label head = AddLabel(p, "그때의 설정 전체를 이름 붙여 저장 (즐겨찾기·화면 기록·예약은 안 들어가요)", 12, 8, 470, 22);
            head.ForeColor = Color.FromArgb(90, 90, 90);

            profList = new ListView();
            profList.Name = "profList";
            profList.View = View.Details;
            profList.FullRowSelect = true;
            profList.MultiSelect = false;   // 한 줄만: 바꾸기·덮어쓰기·이름 바꾸기가 프로필 하나에 하는 일
            profList.HideSelection = false;
            profList.Location = new Point(12, 32);
            profList.Size = new Size(468, 132);
            profList.Columns.Add("이름", 170);
            profList.Columns.Add("바꾸는 간격", 110);
            profList.Columns.Add("저장한 때", 130);
            profList.Columns.Add("지금", 40);
            profList.DoubleClick += delegate { ApplyProfileNow(); };
            DeleteKey.Attach(profList, null, delegate { if (SelectedProfile() != null) DeleteProfile(); });   // 6.9.4 (DeleteProfile 이 물어봄)
            p.Controls.Add(profList);

            Button bNew = AddButton(p, "지금 설정으로 새로...", 12, 170, 150, 27);
            bNew.Click += delegate { SaveNewProfile(); };
            Button bApply = AddButton(p, "이 프로필로 바꾸기", 168, 170, 150, 27);
            Theme.Primary(bApply);
            bApply.Click += delegate { ApplyProfileNow(); };
            Button bOver = AddButton(p, "지금 설정으로 덮어쓰기", 324, 170, 156, 27);
            bOver.Click += delegate { OverwriteProfile(); };
            Button bRen = AddButton(p, "이름 바꾸기...", 12, 202, 110, 27);
            bRen.Click += delegate { RenameProfile(); };
            Button bDel = AddButton(p, "지우기", 128, 202, 80, 27);
            bDel.Click += delegate { DeleteProfile(); };
            Button bDir = AddButton(p, "프로필 폴더", 214, 202, 104, 27);
            bDir.Click += delegate { OpenFolder(Profiles.Folder); };
            Label hint = AddLabel(p, "바꾸면 창이 다시 열려요", 324, 206, 156, 22);
            hint.ForeColor = Color.FromArgb(110, 110, 110);

            // 6.9.1: 프로필 예약 (켜기·다음 예약·목록·요일·시각·더하기/고치기/빼기) — 고치면 바로 저장
            planEditor = new ScheduleEditor();
            planEditor.Name = "planEditor";
            planEditor.Location = new Point(12, 246);
            p.Controls.Add(planEditor);

            FillProfiles(null);
            ListSorter.Attach(profList);
        }

        // 다른 곳(일반 탭·알림 메뉴)에서 '프로필 탭 열기'
        public void ShowProfileTab()
        {
            if (profPage != null) tabs.SelectedTab = profPage;
        }

        void FillProfiles(string select)
        {
            if (profList == null) return;
            string now = Engine.GetText("Profile");
            profList.BeginUpdate();
            profList.Items.Clear();
            foreach (string name in Profiles.List())
            {
                ListViewItem it = new ListViewItem(new string[] { name, Profiles.IntervalOf(name), Profiles.SavedAt(name), name == now ? "✓" : "" });
                it.Tag = name;
                profList.Items.Add(it);
                if (name == (select ?? now)) it.Selected = true;
            }
            int i = 0;
            foreach (ListViewItem it in profList.Items) { it.Name = i.ToString("D6"); i++; }   // 정렬 '원래 순서'
            profList.EndUpdate();
        }

        void FillPlans()
        {
            if (planEditor != null) planEditor.Reload();
        }

        string SelectedProfile()
        {
            if (profList == null || profList.SelectedItems.Count == 0) return null;
            return profList.SelectedItems[0].Tag as string;
        }

        // 저장 안 한 바뀐 설정이 있으면 먼저 저장 (프로필은 저장된 설정을 복사하므로)
        bool SaveFirst()
        {
            return !dirty || DoSave();
        }

        void SaveNewProfile()
        {
            if (!SaveFirst()) return;
            string name = InputBox.Ask("새 프로필", "프로필 이름 (예: 작업용, 게임용, 밤):", "");
            if (string.IsNullOrEmpty(name)) return;
            string safe = Profiles.SafeName(name);
            if (Profiles.Exists(safe) &&
                MessageBox.Show(this, "'" + safe + "' 프로필이 이미 있어요. 지금 설정으로 덮어쓸까요?", Text, MessageBoxButtons.OKCancel, MessageBoxIcon.Question) != DialogResult.OK) return;
            string err;
            if (!Profiles.Keep(safe, false, out err)) { MessageBox.Show(this, "프로필을 저장하지 못했어요: " + err, Text); return; }
            FillProfiles(safe);
            FillPlans();   // 예약의 프로필 고르기 목록에도
            SetStatus("'" + safe + "' 프로필로 저장했어요.");
        }

        void OverwriteProfile()
        {
            string name = SelectedProfile();
            if (name == null) { SetStatus("덮어쓸 프로필을 목록에서 선택해 주세요.", false); return; }
            if (MessageBox.Show(this, "'" + name + "' 프로필을 지금 설정으로 덮어쓸까요?", Text, MessageBoxButtons.OKCancel, MessageBoxIcon.Question) != DialogResult.OK) return;
            if (!SaveFirst()) return;
            string err;
            if (!Profiles.Keep(name, true, out err)) { MessageBox.Show(this, "프로필을 저장하지 못했어요: " + err, Text); return; }
            FillProfiles(name);
            SetStatus("'" + name + "' 프로필을 지금 설정으로 덮어썼어요.");
        }

        void ApplyProfileNow()
        {
            string name = SelectedProfile();
            if (name == null) { SetStatus("바꿀 프로필을 목록에서 선택해 주세요.", false); return; }
            if (dirty && MessageBox.Show(this, "저장하지 않은 바뀐 설정이 있어요. 버리고 '" + name + "' 프로필로 바꿀까요?", Text,
                                         MessageBoxButtons.OKCancel, MessageBoxIcon.Question) != DialogResult.OK) return;
            PendingProfile = name;
            dirty = false;   // 닫을 때 다시 묻지 않게
            Close();
        }

        void RenameProfile()
        {
            string name = SelectedProfile();
            if (name == null) { SetStatus("이름을 바꿀 프로필을 목록에서 선택해 주세요.", false); return; }
            string to = InputBox.Ask("프로필 이름 바꾸기", "새 이름:", name);
            if (string.IsNullOrEmpty(to)) return;
            to = Profiles.SafeName(to);
            if (to.Length == 0 || to == name) return;
            if (Profiles.Exists(to)) { MessageBox.Show(this, "'" + to + "' 프로필이 이미 있어요.", Text); return; }
            int changed;   // 예약도 새 이름으로
            string err;
            if (!Profiles.Rename(name, to, out changed, out err)) { MessageBox.Show(this, "이름을 바꾸지 못했어요: " + err, Text); return; }
            FillProfiles(to);
            FillPlans();
            SetStatus("'" + name + "' → '" + to + "'" + (changed > 0 ? " (예약 " + changed + "개도 바꿈)" : ""));
        }

        void DeleteProfile()
        {
            string name = SelectedProfile();
            if (name == null) { SetStatus("지울 프로필을 목록에서 선택해 주세요.", false); return; }
            int used = Profiles.PlansOf(name);
            string ask = "'" + name + "' 프로필을 지울까요?\n(프로필 폴더의 '지운 것' 폴더로 옮겨 둬요)" +
                         (used > 0 ? "\n\n이 프로필을 쓰는 예약이 " + used + "개 있어요. 그 예약은 그 시각에 '프로필이 없어요'로 건너뛰어요." : "");
            if (MessageBox.Show(this, ask, Text, MessageBoxButtons.OKCancel, MessageBoxIcon.Question) != DialogResult.OK) return;
            string err;
            if (!Profiles.Discard(name, out err)) { MessageBox.Show(this, "지우지 못했어요: " + err, Text); return; }
            FillProfiles(null);
            FillPlans();
            SetStatus("'" + name + "' 프로필을 지웠어요 (프로필 폴더의 '지운 것' 폴더에 있어요).");
        }
    }
}
