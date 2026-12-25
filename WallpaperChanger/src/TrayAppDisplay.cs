// 6.8.1: 모니터 구성이 바뀌면 (모니터 전원을 끄거나 켬·뺌·꽂음·해상도) 지금 화면을 새 자리에 다시 띄움
//  윈도우는 전원을 끈 모니터를 빼 버리고, 다시 켜면 넣음. 예전에는 다음 바꾸기 때까지 멈춘 그림만 보였음
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using Microsoft.Win32;

namespace WallpaperChanger
{
    public partial class TrayApp
    {
        public Func<bool> RejoinHandler;     // 별도 스레드에서 실행
        System.Windows.Forms.Timer displayTimer;
        string displaySig;
        bool displayWatching, sessionWatching;

        void SetupDisplayWatch()
        {
            displaySig = DisplaySignature();
            displayTimer = new System.Windows.Forms.Timer();
            displayTimer.Tick += delegate { displayTimer.Stop(); CheckDisplays(); };
            try { SystemEvents.DisplaySettingsChanged += OnDisplayChanged; displayWatching = true; }
            catch (Exception ex) { WriteLog("모니터 구성 바뀜을 알아채지 못해요: " + ex.Message); }
            try { SystemEvents.SessionEnded += OnSessionEnded; sessionWatching = true; }
            catch (Exception ex) { WriteLog("윈도우가 꺼지는 것을 알아채지 못해요: " + ex.Message); }
        }

        void StopDisplayWatch()
        {
            if (displayWatching) try { SystemEvents.DisplaySettingsChanged -= OnDisplayChanged; } catch (Exception) { }
            displayWatching = false;
            if (sessionWatching) try { SystemEvents.SessionEnded -= OnSessionEnded; } catch (Exception) { }
            sessionWatching = false;
            if (displayTimer != null) displayTimer.Dispose();
        }

        // 6.9.6: 윈도우가 끌 때는 '종료' 줄까지 못 가고 바로 끝남 → 여기서 한 줄 남김.
        //  기록에 이 줄도 '종료' 도 없이 끊겼으면 프로그램이 혼자 꺼졌거나 PC 전원이 갑자기 나간 것
        void OnSessionEnded(object sender, SessionEndedEventArgs e)
        {
            WriteLog(e.Reason == SessionEndReasons.Logoff ? "종료 - 윈도우에서 로그아웃하는 중이에요"
                                                          : "종료 - 윈도우가 꺼지는 중이에요 (PC 끄기·다시 시작)");
        }

        // 모니터가 하나씩 돌아오기도 해서 마지막 알림 뒤 3초 기다렸다가 한 번에
        void OnDisplayChanged(object sender, EventArgs e)
        {
            try { invoker.BeginInvoke((MethodInvoker)delegate { DisplaySoon(3000); }); } catch (Exception) { }
        }

        void DisplaySoon(int ms)
        {
            if (displayTimer == null) return;
            displayTimer.Stop();
            displayTimer.Interval = ms;
            displayTimer.Start();
        }

        void CheckDisplays()
        {
            string sig = DisplaySignature();
            if (sig == null || sig == displaySig) return;
            if (busy) { DisplaySoon(2000); return; }   // 바꾸는 중이면 끝난 뒤에
            string before = displaySig;
            displaySig = sig;
            WriteLog("모니터 구성이 바뀌었어요: " + Describe(before) + " → " + Describe(sig));
            Func<bool> h = RejoinHandler;
            if (h == null) return;
            RunInBackground(h, delegate (bool ok) { UpdateText(); WriteStatusSoon(); });
        }

        // 모니터마다 "id@x,y,가로x세로" (번호 순서)
        static string DisplaySignature()
        {
            try
            {
                MonitorInfo[] ms = Desktop.GetMonitors();
                List<string> l = new List<string>();
                foreach (MonitorInfo m in ms) l.Add(m.Id + "@" + m.X + "," + m.Y + "," + m.Width + "x" + m.Height);
                return string.Join("|", l.ToArray());
            }
            catch (Exception) { return null; }
        }

        // "모니터 3개 (3840x2160, 2560x1440, 1440x2560)"
        static string Describe(string sig)
        {
            if (string.IsNullOrEmpty(sig)) return "모니터 없음";
            string[] parts = sig.Split('|');
            List<string> sizes = new List<string>();
            foreach (string p in parts)
            {
                int c = p.LastIndexOf(',');
                sizes.Add(c >= 0 ? p.Substring(c + 1) : p);
            }
            return "모니터 " + parts.Length + "개 (" + string.Join(", ", sizes.ToArray()) + ")";
        }
    }
}
