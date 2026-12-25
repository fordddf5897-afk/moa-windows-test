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
    // 일반 탭 (모든 모니터): 사진 · 켤 때 · 그래픽카드·게임 · 바깥에서 조종
    public partial class SettingsForm
    {
        // ---------------- 일반 (모든 모니터) ----------------
        void BuildAppTab(TabPage pApp)
        {
            // 6.9.1: 묶음 넷 — 사진 · 켤 때 · 그래픽카드·게임 · 바깥에서 조종
            //  (폴더 줄은 뺌: 꾸미기 팩·글꼴은 꾸미기 창 '글꼴·팩' 탭, 전환 그림은 꾸미기 탭, 설정 폴더는 창 아래)
            Label appHead = AddLabel(pApp, "모든 모니터에 같이 쓰는 설정이에요.", 12, 10, 470);
            appHead.ForeColor = Color.FromArgb(90, 90, 90);

            AddLabel(pApp, "사진", 12, 36, 200).Font = new Font(Font, FontStyle.Bold);
            bangjuCheck = new CheckBox();
            bangjuCheck.Name = "bangjuCheck";
            bangjuCheck.Text = "방주 사진 정보 쓰기 (bangju-photos.json)";
            bangjuCheck.Location = new Point(12, 58);
            bangjuCheck.Size = new Size(470, 24);
            bangjuCheck.CheckedChanged += delegate { if (!loading) { cfg.UseBangju = bangjuCheck.Checked; MarkDirty(); } };
            pApp.Controls.Add(bangjuCheck);
            Label bjHint = AddLabel(pApp, "사진 폴더(또는 그 위 두 단계)에 있으면 연사는 가장 선명한 것만,\n몇 년 전 오늘 찍은 사진은 더 자주 나와요.", 30, 82, 456, 40);
            bjHint.TextAlign = ContentAlignment.TopLeft;
            bjHint.ForeColor = Color.FromArgb(110, 110, 110);
            prefsLabel = AddLabel(pApp, "", 30, 126, 456);
            Button favBtn = AddButton(pApp, "즐겨찾기 목록", 30, 150, 120, 27);
            favBtn.Click += delegate { OpenText(PhotoPrefs.FavoritesPath); };
            Button hideBtn = AddButton(pApp, "다시 안 보기 목록", 156, 150, 120, 27);
            hideBtn.Click += delegate { OpenText(PhotoPrefs.HiddenPath); };
            // 6.9.0: 알림 메뉴 '지금 사진'에 있던 것
            Button clearBtn = AddButton(pApp, "다시 안 보기 비우기", 282, 150, 144, 27);
            clearBtn.Name = "clearHiddenBtn";
            clearBtn.Click += delegate
            {
                if (PhotoPrefs.Hidden.Count == 0) { MessageBox.Show(this, "다시 안 보기로 한 사진이 없어요.", Text); return; }
                if (MessageBox.Show(this, "다시 안 보기로 한 사진 " + PhotoPrefs.Hidden.Count + "장을 다시 나오게 할까요?", Text, MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return;
                if (PhotoPrefs.ClearHidden()) Log.Write("다시 안 보기 목록을 비웠어요.");
                else MessageBox.Show(this, "목록을 비우지 못했어요. 잠시 뒤에 다시 눌러 주세요.", Text);
                UpdatePrefsLabel();
            };
            Label prefHint = AddLabel(pApp, "플레이어에서 모니터를 선택하고 ♥ · ⊘ 를 누르면 여기에 쌓여요.", 30, 180, 456, 22);
            prefHint.ForeColor = Color.FromArgb(110, 110, 110);

            AddLabel(pApp, "켤 때", 12, 214, 200).Font = new Font(Font, FontStyle.Bold);
            // 6.9.1: 창 아래에서 옮김
            autoStart = new CheckBox();
            autoStart.Name = "autoStart";
            autoStart.Text = "로그인할 때 자동 실행";
            autoStart.Location = new Point(12, 236);
            autoStart.Size = new Size(470, 24);
            autoStart.CheckedChanged += delegate { if (!loading) MarkDirty(); };
            pApp.Controls.Add(autoStart);
            // 6.8.0: 켤 때 끄기 전 화면 이어서 보기 (로그인 때 가장 무거운 첫 전환이 없어짐)
            resumeCheck = new CheckBox();
            resumeCheck.Name = "resumeCheck";
            resumeCheck.Text = "끄기 전 화면 이어서 보기 (체크를 끄면 켤 때 새 사진으로)";
            resumeCheck.Location = new Point(12, 260);
            resumeCheck.Size = new Size(470, 24);
            resumeCheck.CheckedChanged += delegate { holdCheck.Enabled = resumeCheck.Checked; if (!loading) { cfg.ResumeOnStart = resumeCheck.Checked; MarkDirty(); } };
            pApp.Controls.Add(resumeCheck);
            // 6.9.0: 첫 바꾸기 미루기 — 이어서 본 뒤 1분 안에 오는 칸은 건너뜀 (30초 간격이면 켜고 1분쯤 같은 화면)
            holdCheck = new CheckBox();
            holdCheck.Name = "holdCheck";
            holdCheck.Text = "이어서 본 화면은 1분 동안 그대로 두기 (켜자마자 바로 바뀌지 않게)";
            holdCheck.Location = new Point(30, 284);
            holdCheck.Size = new Size(452, 24);
            holdCheck.CheckedChanged += delegate { if (!loading) { cfg.ResumeHold = holdCheck.Checked; MarkDirty(); } };
            pApp.Controls.Add(holdCheck);

            AddLabel(pApp, "그래픽카드 · 게임", 12, 320, 200).Font = new Font(Font, FontStyle.Bold);
            gpuCheck = new CheckBox();
            gpuCheck.Name = "gpuCheck";
            gpuCheck.Text = "움직이는 바탕화면·전환 효과를 그래픽카드로 그리기 (CPU를 덜 써요)";
            gpuCheck.Location = new Point(12, 342);
            gpuCheck.Size = new Size(470, 24);
            gpuCheck.CheckedChanged += delegate { gpuVideoCheck.Enabled = gpuCheck.Checked; if (!loading) { cfg.UseGpu = gpuCheck.Checked; MarkDirty(); } };
            pApp.Controls.Add(gpuCheck);
            gpuVideoCheck = new CheckBox();
            gpuVideoCheck.Name = "gpuVideoCheck";
            gpuVideoCheck.Text = "영상 재생도 그래픽카드로 (영상 전용 부품이라 AI 작업과 겹치지 않아요)";
            gpuVideoCheck.Location = new Point(12, 366);
            gpuVideoCheck.Size = new Size(470, 24);
            gpuVideoCheck.CheckedChanged += delegate { if (!loading) { cfg.UseGpuVideo = gpuVideoCheck.Checked; MarkDirty(); } };
            pApp.Controls.Add(gpuVideoCheck);
            Label gpuHint = AddLabel(pApp, "가려지면 멈추고, 그래픽카드 메모리가 부족하면 자동으로 CPU를 써요.", 30, 392, 456, 20);
            gpuHint.TextAlign = ContentAlignment.TopLeft;
            gpuHint.ForeColor = Color.FromArgb(110, 110, 110);
            // 6.7.6: 전용 전체 화면 게임일 때 모든 모니터가 쉬는 대신 게임 화면이 있는 모니터만 (나머지는 계속 움직임)
            gameOneCheck = new CheckBox();
            gameOneCheck.Name = "gameOneCheck";
            gameOneCheck.Text = "게임 중엔 게임 화면이 있는 모니터만 멈추기 (체크를 끄면 모든 모니터가 멈춤)";
            gameOneCheck.Location = new Point(12, 416);
            gameOneCheck.Size = new Size(470, 24);
            gameOneCheck.CheckedChanged += delegate { if (!loading) { cfg.GameOneMonitor = gameOneCheck.Checked; MarkDirty(); } };
            pApp.Controls.Add(gameOneCheck);

            // 6.9.1: 명령 목록 글 상자는 '명령 안내...' 창으로 (README 에도 같은 표)
            AddLabel(pApp, "다른 프로그램에서 조종", 12, 452, 200).Font = new Font(Font, FontStyle.Bold);
            Button helpBtn = AddButton(pApp, "명령 안내...", 12, 476, 130, 27);
            helpBtn.Name = "ctlHelpBtn";
            helpBtn.Click += delegate { ShowControlHelp(); };
            Button statusBtn = AddButton(pApp, "상태 파일 열기", 148, 476, 130, 27);
            statusBtn.Click += delegate { OpenText(StatusFile.Path_); };
            Label ctlHint = AddLabel(pApp, "실행기·스크립트·로컬 AI 용", 286, 480, 200, 22);
            ctlHint.ForeColor = Color.FromArgb(110, 110, 110);
        }

        // 6.9.1: 바깥에서 조종하는 명령 (예전 일반 탭 글 상자 그대로)
        void ShowControlHelp()
        {
            using (ThemedForm f = new ThemedForm())
            {
                f.Text = "다른 프로그램에서 조종 - 명령 안내";
                f.Font = Font;
                f.FormBorderStyle = FormBorderStyle.FixedDialog;
                f.MaximizeBox = f.MinimizeBox = false;
                f.ShowInTaskbar = false;
                f.StartPosition = FormStartPosition.CenterParent;
                f.ClientSize = new Size(560, 250);
                TextBox box = new TextBox();
                box.Name = "ctlBox";
                box.Multiline = true;
                box.ReadOnly = true;
                box.ScrollBars = ScrollBars.Vertical;
                box.Location = new Point(12, 12);
                box.Size = new Size(536, 186);
                box.Text =
                    "다른 프로그램(프로그램 실행기·스크립트·로컬 AI)이 조종할 수 있어요.\r\n" +
                    "· 명령줄: WallpaperChanger2.exe /pause 30 · /dnd on · /resume · /profile 게임 · /status\r\n" +
                    "· 파이프: \\\\.\\pipe\\" + ControlPipe.Name + " 에 한 줄 명령 → 한 줄 JSON 답\r\n" +
                    "  명령: " + ControlPipe.HelpText + "\r\n" +
                    "· 모아처럼 계속 붙어 있는 프로그램: \\\\.\\pipe\\" + OrderDesk.PipeName + " 에 JSON 한 줄 주문 → JSON 한 줄 답\r\n" +
                    "  (hello 를 보내면 할 수 있는 주문 목록이 와요. 그 프로그램이 멈춘 것은 그 프로그램만 풀어요)\r\n" +
                    "· 상태 파일: " + StatusFile.Path_ + "\r\n" +
                    "  (모니터마다 지금 바탕화면 그림 'image', 다음 변경 시각 'nextChange'·간격, 멈춤·방해 금지·프로필)";
                f.Controls.Add(box);
                Button close = new Button();
                close.Text = "닫기";
                close.Location = new Point(460, 208);
                close.Size = new Size(88, 30);
                close.DialogResult = DialogResult.OK;
                f.Controls.Add(close);
                f.AcceptButton = f.CancelButton = close;
                Theme.Apply(f);
                f.ShowDialog(this);
            }
        }

        void UpdatePrefsLabel()
        {
            prefsLabel.Text = "즐겨찾기 " + PhotoPrefs.Favorites.Count + "장 · 다시 안 보기 " + PhotoPrefs.Hidden.Count + "장";
        }

        void OpenFolder(string dir)
        {
            try { Directory.CreateDirectory(dir); Process.Start("explorer.exe", "\"" + dir + "\""); }
            catch (Exception ex) { MessageBox.Show(this, "폴더를 열지 못했어요: " + ex.Message, Text); }
        }

        void OpenText(string path)
        {
            try
            {
                if (!File.Exists(path)) { Directory.CreateDirectory(Path.GetDirectoryName(path)); File.WriteAllText(path, "", new System.Text.UTF8Encoding(true)); }
                Process.Start("notepad.exe", "\"" + path + "\"");
            }
            catch (Exception ex) { MessageBox.Show(this, "열지 못했어요: " + ex.Message, Text); }
        }
    }
}
