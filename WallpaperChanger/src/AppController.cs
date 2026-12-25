using System;
using System.Collections.Generic;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Net;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

namespace WallpaperChanger
{
    // 앱 전체 흐름: 알림 아이콘 + 설정 창 + 바꾸기를 이어 줌
    //  6.9.7: Core.cs 에서 옮김 (내용은 그대로)

    // ------------------------------------------------------------------
    // 앱 전체 흐름: 트레이 + 설정 창 + 엔진
    // ------------------------------------------------------------------
    public class AppController
    {
        public readonly Engine Engine = new Engine();
        TrayApp tray;

        // pendingCommand: 명령줄로 받은 조종 명령 (켜진 뒤 실행)
        public void Run(bool openSettings, string pendingCommand)
        {
            try
            {
                Type t = Type.GetType("WallpaperChanger.WpfTransitioner");
                if (t != null) Engine.Transitions = (ITransitioner)Activator.CreateInstance(t);
                Type ga = Type.GetType("WallpaperChanger.GifAnimator");
                if (ga != null) Engine.Animator = (IAnimator)Activator.CreateInstance(ga);
                Type mv = Type.GetType("WallpaperChanger.MfVideo");
                if (mv != null) Media.Video = (IVideoTools)Activator.CreateInstance(mv);
            }
            catch (Exception ex) { Log.Write("전환 효과를 준비하지 못했어요: " + ex.Message); }
            LogonTask.Mark("효과 준비");
            tray = new TrayApp(AppInfo.OpenSignal, AppInfo.NextSignal, AppInfo.ExitSignal);
            // 바탕화면 바꾸기는 트레이가 별도 스레드에서 실행 (아이콘·설정 창이 멈추지 않게)
            // 6.8.0: 켤 때 첫 바꾸기는 끄기 전 화면 이어서 보기 (설정으로 끌 수 있음). 그다음부터는 평소대로
            bool resumeFirst = ConfigStore.Load().ResumeOnStart;
            // 6.9.0: ids = 이번 시각에 바뀌는 모니터 (모니터마다 간격이 다를 때, null = 모두)
            tray.TickHandler = delegate (DateTime? at, ICollection<string> ids)
            {
                if (resumeFirst)
                {
                    resumeFirst = false;
                    StoredConfig rc = ConfigStore.Load();
                    bool ok = Engine.ChangeAll(rc, true, 0, null, StepMode.Resume);
                    if (ok && rc.ResumeHold) tray.HoldChanges(60);   // 6.9.0: 첫 바꾸기 미루기 (이어서 본 화면을 1분은 그대로)
                    return ok;
                }
                return Engine.ChangeAll(ConfigStore.Load(), true, 0, at, StepMode.Normal, ids);
            };
            tray.BackHandler = delegate (int index) { return Engine.ChangeAll(ConfigStore.Load(), false, index, null, StepMode.Back); };
            tray.RejoinHandler = delegate { return Engine.Rejoin(ConfigStore.Load()); };   // 6.8.1: 모니터 구성이 바뀐 뒤
            tray.AlignHandler = delegate { return ConfigStore.Load().AlignToClock; };
            tray.LeadMsHandler = delegate { return Engine.SuggestedLeadMs; };
            tray.NextHandler = delegate { resumeFirst = false; return Engine.ChangeAll(ConfigStore.Load(), false, 0); };   // 6.9.9: 켜자마자 ⏭ 를 누르면 그다음 차례는 평소대로
            tray.SettingsHandler = ShowSettings;
            tray.IntervalHandler = delegate { return ConfigStore.Load().IntervalSeconds; };
            tray.MonitorIntervalsHandler = MonitorIntervals;   // 6.9.0
            tray.MonitorIdsHandler = delegate { return Array.ConvertAll(Monitors(), delegate (MonitorInfo m) { return m.Id; }); };   // 6.9.3
            tray.MonitorHandler = delegate (int index) { return Engine.ChangeAll(ConfigStore.Load(), false, index); };
            tray.PicksHandler = CurrentPicks;
            tray.MonitorStatusHandler = MonitorStatus;
            tray.AfterProfile = delegate { tray.Reschedule(); };
            tray.ConfigHandler = delegate { bool exists; return ReadSettings(out exists); };   // 6.11.0: 모아 안의 설정 화면
            tray.SaveConfigHandler = SaveSettings;
            ControlPipe.Start(delegate (string line) { return tray.CommandFromOtherThread(line); });
            tray.Desk.Start();   // 6.10.0: 모아 등 다른 프로그램의 JSON 주문 (OrderDesk.cs)
            LogonTask.Mark("조종 통로");   // 6.7.10: 알림 아이콘 안은 TrayApp 에서 나눠 잼 (알림 준비 · 메뉴 · 아이콘 표시 · 단축키)
            Log.Write("시작 - " + IntervalSummary(ConfigStore.Load()) + " 간격 (v" +
                      typeof(AppController).Assembly.GetName().Version.ToString(3) + ", " + Application.ExecutablePath + ")" + LogonTask.StartNote());
            tray.Start(1500);
            if (openSettings) tray.OpenSettingsSoon();
            if (!string.IsNullOrEmpty(pendingCommand))
            {
                System.Windows.Forms.Timer once = new System.Windows.Forms.Timer();
                once.Interval = 2500;
                once.Tick += delegate { once.Stop(); once.Dispose(); Log.Write("명령: " + pendingCommand + " → " + tray.Command(pendingCommand)); };
                once.Start();
            }
            Application.Run(tray);
            FileFacts.Flush();   // 6.7.9: 아직 안 적은 파일 정보
            Log.Write("종료");
        }

        MonitorInfo[] Monitors()
        {
            try { return Engine.Target.GetMonitors(); } catch (Exception) { return new MonitorInfo[0]; }
        }

        // 6.9.0: 모니터마다 바꾸는 간격 (모니터 번호 순서). '모든 모니터에 같은 설정'이면 모두 기본 간격
        List<KeyValuePair<string, int>> MonitorIntervals()
        {
            StoredConfig cfg = ConfigStore.Load();
            List<KeyValuePair<string, int>> l = new List<KeyValuePair<string, int>>();
            foreach (MonitorInfo m in Monitors())
            {
                int sec = cfg.IntervalSeconds;
                if (!cfg.SameForAll)
                {
                    MonitorSetting ms = cfg.Find(m.Id);
                    if (ms != null && ms.OwnInterval > 0) sec = ms.OwnInterval;
                }
                l.Add(new KeyValuePair<string, int>(m.Id, sec));
            }
            return l;
        }

        // 알림 영역 '지금 사진' 메뉴용: 모니터 번호 순서대로 (이름, 사진들)
        List<KeyValuePair<string, string[]>> CurrentPicks()
        {
            List<KeyValuePair<string, string[]>> l = new List<KeyValuePair<string, string[]>>();
            Dictionary<string, MonitorState> st = Engine.LoadState();
            foreach (MonitorInfo m in Monitors())
            {
                MonitorState s;
                string[] picks = st.TryGetValue(m.Id, out s) && !string.IsNullOrEmpty(s.Picks) ? s.Picks.Split('|') : new string[0];
                l.Add(new KeyValuePair<string, string[]>(m.Index + "번", picks));
            }
            return l;
        }

        // 상태 파일용 모니터 정보 (프로그램 실행기가 지금 바탕화면 그림을 배경으로 쓸 수 있게)
        List<Dictionary<string, object>> MonitorStatus()
        {
            List<Dictionary<string, object>> l = new List<Dictionary<string, object>>();
            Dictionary<string, MonitorState> st = Engine.LoadState();
            foreach (MonitorInfo m in Monitors())
            {
                Dictionary<string, object> d = new Dictionary<string, object>();
                d["index"] = m.Index; d["id"] = m.Id;
                d["x"] = m.X; d["y"] = m.Y; d["width"] = m.Width; d["height"] = m.Height;
                MonitorState s;
                if (st.TryGetValue(m.Id, out s))
                {
                    d["image"] = s.Rendered;   // 화면에 깔린 그림 (모니터 크기 JPEG)
                    d["photos"] = string.IsNullOrEmpty(s.Picks) ? new string[0] : s.Picks.Split('|');
                }
                bool playing = false;
                try { playing = Engine.Animator != null && Engine.Animator.IsPlaying(m.Id); } catch (Exception) { }
                d["animated"] = playing;
                // 이 모니터만 멈춤·방해 금지
                MonitorHold.Entry held = MonitorHold.Of(m.Id);
                d["held"] = held == null ? null : (held.Dnd ? "dnd" : "pause");
                d["heldUntil"] = held == null || held.Until == DateTime.MaxValue ? null : held.Until.ToString("yyyy-MM-dd'T'HH:mm:ss");
                d["heldBy"] = held == null ? null : held.Owner == MonitorHold.Me ? "user" : held.Owner;   // 6.10.0
                l.Add(d);
            }
            return l;
        }

        public static AppConfig ToFormConfig(StoredConfig stored, MonitorInfo[] mons, bool autoStart)
        {
            AppConfig c = new AppConfig();
            c.IntervalSeconds = stored.IntervalSeconds;
            c.SameForAll = stored.SameForAll;   // 6.9.7: 모니터를 하나만 켰어도 '따로 설정'은 그대로 (처음 쓰는 PC 는 기본이 '모두 같은 설정')
            c.Flow = stored.Flow;
            c.AlignToClock = stored.AlignToClock;
            c.UseBangju = stored.UseBangju;
            c.UseGpu = stored.UseGpu;
            c.UseGpuVideo = stored.UseGpuVideo;
            c.GameOneMonitor = stored.GameOneMonitor;
            c.ResumeOnStart = stored.ResumeOnStart;
            c.ResumeHold = stored.ResumeHold;
            c.AutoStart = autoStart;
            foreach (MonitorInfo m in mons)
            {
                MonitorSetting s = stored.For(m);
                s.Name = MonitorText.Describe(m, mons);
                c.Monitors.Add(s);
            }
            return c;
        }

        public static void SaveFormConfig(AppConfig c)
        {
            StoredConfig stored = ConfigStore.Load();
            stored.IntervalSeconds = ConfigStore.ClampInterval(c.IntervalSeconds);
            stored.SameForAll = c.SameForAll;
            stored.Flow = c.Flow;
            stored.AlignToClock = c.AlignToClock;
            stored.UseBangju = c.UseBangju;
            stored.UseGpu = c.UseGpu;
            stored.UseGpuVideo = c.UseGpuVideo;
            stored.GameOneMonitor = c.GameOneMonitor;
            stored.ResumeOnStart = c.ResumeOnStart;
            stored.ResumeHold = c.ResumeHold;
            // 6.9.7: 모니터를 하나만 켜고 저장해도 꺼 둔 모니터의 설정을 건드리지 않음
            //  (예전엔 '모두 같은 설정'이 켜지고 기본값이 그 모니터 것으로 바뀌어서, 다시 켠 모니터가 모두 그 설정으로 나왔음)
            //  모니터가 하나도 안 잡힌 순간에 연 창의 빈 칸(Id 없음)도 저장하지 않음
            bool partOnly = stored.Exists && c.Monitors.Count <= 1 && (!c.SameForAll || c.Monitors.Count == 0 || string.IsNullOrEmpty(c.Monitors[0].Id));
            if (c.Monitors.Count > 0 && !partOnly)
            {
                stored.Defaults = c.Monitors[0].Clone();
                stored.Defaults.OwnInterval = 0;   // 6.9.0: 따로 정한 간격은 그 모니터에만
                stored.Defaults.Normalize();
            }
            foreach (MonitorSetting m in c.Monitors)
            {
                if (partOnly && string.IsNullOrEmpty(m.Id)) continue;
                MonitorSetting copy = m.Clone();
                copy.Normalize();
                MonitorSetting old = stored.Find(m.Id);
                if (old != null) stored.Monitors.Remove(old);
                stored.Monitors.Add(copy);   // 연결 안 된 모니터의 설정은 그대로 남음
            }
            ConfigStore.Save(stored);
        }

        // 6.9.0: "30초" 또는 "1번 30초 · 2번 1분 · 3번 30초" (기록용)
        string IntervalSummary(StoredConfig cfg)
        {
            List<KeyValuePair<string, int>> l = new List<KeyValuePair<string, int>>();
            foreach (MonitorInfo m in Monitors())
            {
                int sec = cfg.IntervalSeconds;
                MonitorSetting ms = cfg.SameForAll ? null : cfg.Find(m.Id);
                if (ms != null && ms.OwnInterval > 0) sec = ms.OwnInterval;
                l.Add(new KeyValuePair<string, int>(m.Index + "번", sec));
            }
            if (l.Count == 0 || ChangeClock.AllSame(l)) return ConfigStore.IntervalText(cfg.IntervalSeconds);
            List<string> parts = new List<string>();
            foreach (KeyValuePair<string, int> kv in l) parts.Add(kv.Key + " " + ConfigStore.IntervalText(kv.Value));
            return string.Join(" · ", parts.ToArray());
        }

        // 6.11.0: 지금 설정을 창에 넘기는 모양으로 (설정 창과 모아가 같이)
        AppConfig ReadSettings(out bool exists)
        {
            StoredConfig stored = ConfigStore.Load();
            exists = stored.Exists;
            MonitorInfo[] mons;
            try { mons = Engine.Target.GetMonitors(); }
            catch (Exception ex) { Log.Write("모니터 목록을 읽지 못했습니다: " + ex.Message); mons = new MonitorInfo[0]; }
            return ToFormConfig(stored, mons, stored.Exists ? Autostart.IsEnabled() : true);
        }

        // 설정 창의 [저장] (6.11.0: 모아에서 저장할 때도 이것). 답 = 사용자에게 알려 줄 말 (없으면 "")
        string SaveSettings(AppConfig c)
        {
            StoredConfig before = ConfigStore.Load();
            bool gpuBefore = before.UseGpu, videoBefore = before.UseGpuVideo, gameBefore = before.GameOneMonitor, resumeBefore = before.ResumeOnStart, holdBefore = before.ResumeHold;
            string ivBefore = IntervalSummary(before);
            SaveFormConfig(c);
            if (gpuBefore != c.UseGpu)
            {
                Log.Write("그래픽카드로 그리기: " + (c.UseGpu ? "켬" : "끔"));
                if (Engine.Animator != null) Engine.Animator.RenderChanged();   // 재생 중인 화면도 바로 바꿈
            }
            if (videoBefore != c.UseGpuVideo) Log.Write("영상 풀기를 그래픽카드로: " + (c.UseGpuVideo ? "켬" : "끔") + " (다음에 바뀌는 그림부터)");
            if (gameBefore != c.GameOneMonitor)
            {
                WpfTransitioner.GameSettingChanged();
                Log.Write("게임 중엔 " + (c.GameOneMonitor ? "게임 화면이 있는 모니터만" : "모든 모니터가") + " 쉬어요");
            }
            if (resumeBefore != c.ResumeOnStart) Log.Write("켤 때: " + (c.ResumeOnStart ? "끄기 전 화면 이어서 보기" : "새로 고르기"));
            if (holdBefore != c.ResumeHold) Log.Write("켤 때 이어서 본 화면 1분 그대로 두기: " + (c.ResumeHold ? "켬" : "끔"));
            string ivAfter = IntervalSummary(ConfigStore.Load());
            if (ivAfter != ivBefore) Log.Write("바꾸는 간격: " + ivAfter);   // 6.9.0
            Autostart.Set(c.AutoStart);   // 실패해도 설정 저장은 그대로
            Log.Write("설정을 저장했습니다.");
            string note = Autostart.LastNote;
            tray.Reschedule();
            tray.RunQuietly(delegate { Engine.ApplyOverlays(ConfigStore.Load()); return true; });   // 꾸미기는 바로 반영
            tray.Desk.Changed("settings");   // 6.11.0: 모아가 설정을 보고 있으면 다시 읽게
            return note;
        }

        void ShowSettings()
        {
            string pendingProfile = null;
            bool exists;
            AppConfig form = ReadSettings(out exists);

            using (SettingsForm f = new SettingsForm(form))
            {
                f.StartDirty = !exists;
                f.SaveHandler = delegate (AppConfig c)
                {
                    string note = SaveSettings(c);
                    if (note.Length > 0) f.ShowNote(note);
                };
                f.ApplyNowHandler = delegate (AppConfig c) { tray.NextNow(); };   // 별도 스레드에서 바꿈
                tray.ActiveSettings = f;
                Log.Write("설정 창 열림 · 메모리 " + MemInfo.CurrentMB() + "MB");   // 6.9.3: 창 때문에 메모리가 오르는지 보려고
                try { f.ShowDialog(NoOwnerWindow.Instance); }   // 6.8.3: 플레이어가 앞에 있어도 그 창이 주인이 되지 않게
                finally { tray.ActiveSettings = null; Log.Write("설정 창 닫힘 · 메모리 " + MemInfo.CurrentMB() + "MB"); }
                pendingProfile = f.PendingProfile;
            }
            tray.RefreshProfile();   // 6.8.3: 프로필 탭에서 저장·이름 바꾸기 등을 했을 수 있음
            // 6.8.3: 프로필 탭에서 '이 프로필로 바꾸기' → 바꾸고 설정 창을 다시 엶 (새 설정으로 칸을 다시 채움, 프로필 탭 그대로)
            if (!string.IsNullOrEmpty(pendingProfile))
            {
                if (tray.ApplyProfile(pendingProfile, true)) tray.OpenSettingsSoon();
                return;
            }

            if (!Engine.GetFlag("TrayTipShown"))
            {
                tray.ShowTip("창을 닫아도 여기(알림 영역)에서 계속 실행돼요. 아이콘을 더블클릭하면 설정이 열려요.");
                Engine.SetFlag("TrayTipShown");
            }
        }
    }
}
