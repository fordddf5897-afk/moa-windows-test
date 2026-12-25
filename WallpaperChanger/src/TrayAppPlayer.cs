// 6.8.0: 알림 영역 아이콘의 플레이어 · 앞 화면으로 · 프로필 예약 (TrayApp 의 나머지는 TrayApp.cs)
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Windows.Forms;

namespace WallpaperChanger
{
    public partial class TrayApp : IPlayerHost
    {
        public Func<int, bool> BackHandler;    // ⏮ 앞 화면으로 (0 = 전체, 별도 스레드)
        PlayerForm player;
        HotkeyWindow hotkeyPrev;
        System.Windows.Forms.Timer activateTimer;   // 6.8.2: 숨은 아이콘 창에서 눌렀을 때 두 번 누를 틈을 준 뒤 앞으로
        Rectangle lastFlyout;                         // 6.8.3: 마지막으로 누른 숨은 아이콘 창 자리 (두 번 누르기에서도 같은 자리로)
        DateTime clickHidAt = DateTime.MinValue;      // 6.8.3: 한 번 누름이 떠 있던 플레이어를 숨긴 때

        // ---------------- 아이콘 한 번 누르기 = 플레이어, 두 번 = 설정 창 + 플레이어 ----------------
        // 6.8.1: 한 번 누르면 바로 띄움 (예전엔 두 번 누름인지 0.5초 기다렸다가 띄움)
        //  6.8.2: 숨은 아이콘 창(^ 를 눌러 펼친 곳)에서 누르면, 플레이어를 바로 앞으로 가져오면 그 창이 닫혀서
        //  두 번 누르기가 안 됨 → 그 창을 가리지 않는 자리에 띄우고, 두 번 누를 틈(윈도우 더블클릭 시간)이 지난 뒤 앞으로
        void PlayerClick()
        {
            Rectangle flyout;
            bool taskbar = PlayerForm.ClickedOnTaskbar(Cursor.Position, out flyout);
            if (activateTimer != null) activateTimer.Stop();
            lastFlyout = taskbar ? Rectangle.Empty : flyout;
            if (player != null && !player.IsDisposed && player.Visible) clickHidAt = DateTime.Now;
            if (taskbar) { TogglePlayer(true, Rectangle.Empty); return; }
            bool shown = TogglePlayer(false, flyout);
            if (!shown) return;
            if (activateTimer == null)
            {
                activateTimer = new System.Windows.Forms.Timer();
                activateTimer.Tick += delegate
                {
                    activateTimer.Stop();
                    try { if (player != null && !player.IsDisposed && player.Visible) player.ActivateNow(); } catch (Exception) { }
                };
            }
            activateTimer.Interval = Math.Max(100, SystemInformation.DoubleClickTime + 50);
            activateTimer.Start();
        }

        // 두 번 누름: 첫 번째 누름으로 이미 플레이어가 떠 있음 → 그대로 두고 설정 창도.
        //  설정 창은 모달이라 아이콘 처리가 끝난 뒤에 엶 (안에서 열면 두 번째 손 뗌이 한 번 누름으로 처리돼 플레이어가 닫히거나 열림)
        void PlayerDoubleClick()
        {
            if (activateTimer != null) activateTimer.Stop();   // 설정 창이 앞으로 옴
            try
            {
                invoker.BeginInvoke((MethodInvoker)delegate
                {
                    // 6.8.3: 첫 누름이 떠 있던 플레이어를 숨겼으면 그 자리 그대로 되살림, 아니면 숨은 아이콘 창을 피한 자리
                    try
                    {
                        if (player == null || player.IsDisposed) player = new PlayerForm(this);
                        if ((DateTime.Now - clickHidAt).TotalMilliseconds < 1500) player.ShowAgain();
                        else if (!player.Visible) player.ShowNear(Cursor.Position, false, lastFlyout);
                    }
                    catch (Exception ex) { WriteLog("플레이어를 열지 못했어요: " + ex.Message); }
                    clickHidAt = DateTime.MinValue;
                    OpenSettings();
                });
            }
            catch (Exception) { }
        }

        // 아이콘 위에 마우스를 올리면 창을 미리 만들어 둠 (누르면 바로 뜨게)
        void WarmPlayer()
        {
            try
            {
                if (player == null || player.IsDisposed) player = new PlayerForm(this);
                if (!player.Visible && (DateTime.Now - warmedAt).TotalSeconds > 3) { warmedAt = DateTime.Now; player.Warm(); }
            }
            catch (Exception) { }
        }
        DateTime warmedAt = DateTime.MinValue;

        // 띄웠으면 true
        bool TogglePlayer(bool activate, Rectangle avoid)
        {
            // 플레이어가 떠 있을 때 아이콘을 누르면, 아이콘을 누르는 순간 플레이어가 먼저 숨음 → 다시 열지 않음
            if (player != null && !player.IsDisposed && (player.Visible || (DateTime.Now - player.HiddenAt).TotalMilliseconds < 600))
            {
                if (player.Visible) player.HideNow();
                return false;
            }
            try
            {
                if (player == null || player.IsDisposed) player = new PlayerForm(this);
                player.ShowNear(Cursor.Position, activate, avoid);
                return true;
            }
            catch (Exception ex) { WriteLog("플레이어를 열지 못했어요: " + ex.Message); return false; }
        }

        public void ShowPlayer() { ShowPlayer(true); }

        void ShowPlayer(bool activate)
        {
            try
            {
                if (player == null || player.IsDisposed) player = new PlayerForm(this);
                player.ShowNear(Cursor.Position, activate);
            }
            catch (Exception ex) { WriteLog("플레이어를 열지 못했어요: " + ex.Message); }
        }

        void PlayerChanged()
        {
            try { if (player != null && !player.IsDisposed) player.RefreshSoon(); } catch (Exception) { }
        }

        void DisposePlayer()
        {
            try { if (player != null && !player.IsDisposed) player.Dispose(); } catch (Exception) { }
            if (hotkeyPrev != null) hotkeyPrev.Dispose();
            if (activateTimer != null) activateTimer.Dispose();
        }

        // Ctrl+Alt+Q = 앞 화면으로 (모든 모니터)
        void SetupPrevHotkey()
        {
            try
            {
                hotkeyPrev = new HotkeyWindow(0x0001 /* Alt */ | 0x0002 /* Ctrl */, Keys.Q);
                hotkeyPrev.Pressed += delegate { DoPrev(0); };
                if (!hotkeyPrev.Registered) WriteLog("Ctrl+Alt+Q 단축키를 등록하지 못했어요. 다른 프로그램이 이미 쓰고 있을 수 있어요.");
            }
            catch (Exception ex) { hotkeyPrev = null; WriteLog("앞 화면 단축키를 만들지 못했어요: " + ex.Message); }
        }

        // ---------------- ⏮ · ⏭ ----------------
        // 모든 모니터면 다음 변경 시각도 처음부터 (음악의 이전 곡처럼), 모니터 하나면 시각은 그대로
        public void DoPrev(int monitor)
        {
            if (busy || BackHandler == null) return;
            Func<int, bool> h = BackHandler;
            if (monitor <= 0)
            {
                firstWaiting = false;
                DropQueued(null);
                timer.Stop();
                RunInBackground(delegate { return h(0); }, delegate (bool ok) { ScheduleNext(true); WriteStatusSoon(); });
            }
            else RunInBackground(delegate { return h(monitor); }, delegate (bool ok) { UpdateText(); WriteStatusSoon(); });
        }

        public void DoMonitor(int monitor)
        {
            if (busy || MonitorHandler == null) return;
            Func<int, bool> h = MonitorHandler;
            RunInBackground(delegate { return h(monitor); }, delegate (bool ok) { UpdateText(); WriteStatusSoon(); });
        }

        // ---------------- IPlayerHost ----------------
        ContextMenuStrip IPlayerHost.PlayerMenu() { menuForPlayer = true; return icon.ContextMenuStrip; }
        List<Dictionary<string, object>> IPlayerHost.PlayerMonitors()
        {
            return MonitorsWithSchedule();   // 6.9.0: 모니터마다 다음 시각·간격도
        }
        void IPlayerHost.PlayerOpenLog() { OpenLog(); }   // 6.9.0
        DateTime? IPlayerHost.PlayerNextFor(string monitorId, out int interval)
        {
            interval = nextInterval;
            if (paused || busy || !timer.Enabled) return null;
            foreach (ChangeClock.Slot sl in slots)
                if (string.Equals(sl.Id, monitorId, StringComparison.OrdinalIgnoreCase) || (sl.Id.Length == 0 && slots.Count == 1))
                {
                    interval = sl.Interval;
                    return sl.Next;
                }
            return null;
        }
        bool IPlayerHost.PlayerBusy { get { return busy; } }
        bool IPlayerHost.PlayerPaused { get { return paused; } }
        bool IPlayerHost.PlayerDnd { get { return quiet; } }
        string IPlayerHost.PlayerHeldBy { get { MonitorHold.Entry e = Holding; return e != null ? OrderDesk.NameOf(e.Owner) : ""; } }
        DateTime? IPlayerHost.PlayerNextChange
        {
            get { return !paused && !busy && timer.Enabled ? nextChange : (DateTime?)null; }
        }
        int IPlayerHost.PlayerInterval
        {
            get { return Math.Max(30, nextInterval); }   // 6.9.0: 다음에 바뀌는 모니터의 간격
        }
        string IPlayerHost.PlayerProfile { get { return profile; } }
        void IPlayerHost.PlayerPrev(int monitor) { DoPrev(monitor); }
        void IPlayerHost.PlayerNext(int monitor) { if (monitor <= 0) DoNext(); else DoMonitor(monitor); }

        void IPlayerHost.PlayerTogglePause(int monitor)
        {
            if (paused) { Resume(true); return; }
            if (monitor <= 0) { Pause(0, false); return; }
            if (MonitorHold.PhotoHeld(IdOf(monitor))) ResumeMonitor(monitor, true);
            else PauseMonitor(monitor, 0, false);
        }

        void IPlayerHost.PlayerToggleMotion(int monitor)
        {
            if (quiet) { Resume(true); return; }
            if (monitor <= 0) { Pause(0, true); return; }
            if (MonitorHold.MotionHeld(IdOf(monitor))) ResumeMonitor(monitor, true);
            else PauseMonitor(monitor, 0, true);
        }

        void IPlayerHost.PlayerFavorite(string item, bool on)
        {
            if (PhotoPrefs.SetFavorite(item, on)) WriteLog((on ? "즐겨찾기: " : "즐겨찾기 해제: ") + item);
        }

        void IPlayerHost.PlayerHide(string item, int monitor) { HidePhoto(item, monitor); }

        // ---------------- 프로필 예약 ----------------
        static int PlanTries = 36;             // 6.10.1: 프로필 파일을 못 읽으면 5초마다 이만큼(3분)까지 다시 해 봄
        DateTime planAt = DateTime.MinValue;   // 바꾸려고 하는 예약의 시각, 못 바꾼 횟수
        int planFails;
        DateTime planDone = DateTime.MinValue; // 끝낸 예약의 시각 ('했음'을 파일에 못 적었어도 또 하지 않게)

        // 5초마다: 예약한 시각이 지났으면 한 번 그 프로필로 (설정 창이 열려 있거나 바꾸는 중이면 다음에)
        void CheckSchedule()
        {
            try
            {
                if (busy || (ActiveSettings != null && !ActiveSettings.IsDisposed)) return;
                DateTime at;
                ProfileSchedule.Rule r = ProfileSchedule.Due(DateTime.Now, out at);
                if (r == null) return;
                if (at == planDone) { ProfileSchedule.MarkFired(at); return; }
                string when = ProfileSchedule.DaysText(r.Days) + " " + ProfileSchedule.TimeText(r.Minute);
                if (!Profiles.Exists(r.Profile)) { PlanDone(at); WriteLog("프로필 예약 (" + when + "): '" + r.Profile + "' 프로필이 없어요"); return; }
                if (string.Equals(Profiles.SafeName(r.Profile), profile, StringComparison.OrdinalIgnoreCase))
                {
                    PlanDone(at);
                    WriteLog("프로필 예약 (" + when + "): 이미 '" + profile + "' 프로필이에요");
                    return;
                }
                if (at != planAt)
                {
                    planAt = at; planFails = 0;
                    WriteLog("프로필 예약 (" + when + "): '" + r.Profile + "' 프로필로" + (paused ? " (멈춤 중이라 화면은 그대로)" : ""));
                }
                // 6.10.1: 실제로 바꾼 뒤에만 '했음'으로 (예전엔 먼저 적어서, 그 순간 파일을 못 읽으면 그 예약이 그냥 지나갔음)
                string err;
                if (SwitchProfile(r.Profile, !paused, out err)) { PlanDone(at); return; }
                if (++planFails == 1) WriteLog("프로필 예약 (" + when + "): 바꾸지 못해서 5초마다 다시 해 봐요 - " + err);
                if (planFails < PlanTries) return;
                PlanDone(at);
                WriteLog("프로필 예약 (" + when + "): 계속 바꾸지 못해서 이번 예약은 그만뒀어요 - " + err);
                ShowTip("예약한 '" + r.Profile + "' 프로필로 바꾸지 못했어요: " + err);
            }
            catch (Exception ex) { WriteLog("프로필 예약 오류: " + ex.Message); }
        }

        void PlanDone(DateTime at)
        {
            planDone = at;
            ProfileSchedule.MarkFired(at);
        }
    }
}
