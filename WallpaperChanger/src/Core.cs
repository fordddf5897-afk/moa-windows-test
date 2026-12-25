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

[assembly: AssemblyTitle("바탕화면 자동 변경기")]
[assembly: AssemblyDescription("모니터마다 바탕화면 사진을 자동으로 바꿔 주는 프로그램")]
[assembly: AssemblyProduct("WallpaperChanger")]
[assembly: AssemblyVersion("6.11.0.0")]
[assembly: AssemblyFileVersion("6.11.0.0")]

namespace WallpaperChanger
{
    // 6.9.7: 한 파일이던 것을 나눔 — 여기는 버전·경로·시작점(Program)
    //  앱 전체 흐름 AppController · 기록 Log · 설정 Config · 바꾸기 Engine(+EnginePick·EngineState) · 부품끼리 맞춘 모양 Contracts
    //  사진 목록 Photos · 인터넷 사진 WebSource · 영상 구간 VideoClips · 자동 실행 Autostart · 정각 계산은 ChangeClock 에

    // ------------------------------------------------------------------
    // 경로와 이름
    // ------------------------------------------------------------------
    public static class AppInfo
    {
        public const string Title = "바탕화면 자동 변경기";
        public const string MutexName = "Local\\WallpaperChanger.App";
        public const string OpenSignal = "Local\\WallpaperChanger.Open";
        public const string NextSignal = "Local\\WallpaperChanger.Next";
        public const string ExitSignal = "Local\\WallpaperChanger.Exit";

        // 테스트에서 바꿀 수 있도록 필드로 둠
        public static string Dir = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "WallpaperChanger");

        public static string SettingsPath { get { return Path.Combine(Dir, "settings.ini"); } }
        public static string StatePath { get { return Path.Combine(Dir, "state.ini"); } }
        public static string LogPath { get { return Log.Current; } }   // 6.9.3: 날짜마다 파일 하나 (기록\2026-12-22.txt)
        public static string WebDir { get { return Path.Combine(Dir, "web"); } }
        public static string RenderDir { get { return Path.Combine(Dir, "render"); } }

        public static string DefaultFolder
        {
            get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyPictures), "Wallpapers"); }
        }
    }

    public static class MonitorText
    {
        public static string Describe(MonitorInfo m, MonitorInfo[] all)
        {
            string shape = m.Height > m.Width ? "세로" : "가로";
            return m.Index + "번 모니터 · " + m.Width + "x" + m.Height + " " + shape + Position(m, all);
        }

        static string Position(MonitorInfo m, MonitorInfo[] all)
        {
            if (all.Length <= 1) return "";
            if (m.X == 0 && m.Y == 0) return " · 주 모니터";
            MonitorInfo primary = null;
            foreach (MonitorInfo p in all) if (p.X == 0 && p.Y == 0) primary = p;
            if (primary == null) return "";
            double dx = (m.X + m.Width / 2.0) - (primary.X + primary.Width / 2.0);
            double dy = (m.Y + m.Height / 2.0) - (primary.Y + primary.Height / 2.0);
            if (Math.Abs(dx) >= Math.Abs(dy)) return dx < 0 ? " · 왼쪽" : " · 오른쪽";
            return dy < 0 ? " · 위쪽" : " · 아래쪽";
        }
    }

    // ------------------------------------------------------------------
    // 시작점
    // ------------------------------------------------------------------
    public static class Program
    {
        // 인수: (없음) 설정 창 열기 / /background 조용히 시작(자동 실행) / /next 지금 다음 사진 / /exit 종료
        [STAThread]
        public static int Main(string[] args)
        {
            LogonTask.Mark("시작 함수까지");   // 6.7.9: 켜질 때 단계별 시간 (시작 기록에 붙음)
            Desktop.EnableDpiAwareness();
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            try { Theme.Init(); } catch (Exception) { }   // 메뉴 모양·윈도우 밝기 따라가기
            LogonTask.Mark("화면 설정");
            string mode = args.Length > 0 ? args[0].Trim().ToLowerInvariant() : "";
            string control = ControlPipe.FromArgs(args);   // /pause 30, /dnd on, /profile 게임, /status ...

            bool created;
            Mutex mutex = new Mutex(true, AppInfo.MutexName, out created);
            try
            {
                if (!created)
                {
                    // 이미 실행 중 -> 그쪽에 부탁하고 끝
                    if (control != null)
                    {
                        string reply;
                        try { reply = ControlPipe.Send(control, 4000); }
                        catch (Exception ex) { reply = ControlPipe.Reply(false, "실행 중인 프로그램에 보내지 못했어요: " + ex.Message); }
                        ControlPipe.PrintToParentConsole(reply);
                        return 0;
                    }
                    if (mode == "/background") return 0;
                    Desktop.AllowAnyForeground();
                    Signal(mode == "/next" ? AppInfo.NextSignal : mode == "/exit" ? AppInfo.ExitSignal : AppInfo.OpenSignal);
                    return 0;
                }
                if (mode == "/exit") return 0;
                if (mode == "/next") return new Engine().ChangeAll(ConfigStore.Load(), false, 0) ? 0 : 1;
                if (control != null && (control.StartsWith("status") || control.StartsWith("help")))
                {
                    ControlPipe.PrintToParentConsole(control.StartsWith("help") ? ControlPipe.HelpText : ControlPipe.Reply(false, "실행 중이 아니에요"));
                    return 0;
                }

                Application.ThreadException += delegate (object s, ThreadExceptionEventArgs e) { Report(e.Exception); };
                // 뒤쪽 스레드에서 처리 못 한 오류로 프로그램이 꺼질 때도 이유를 남김
                AppDomain.CurrentDomain.UnhandledException += delegate (object s, UnhandledExceptionEventArgs e)
                {
                    try { Log.Write("프로그램 오류로 멈춤: " + e.ExceptionObject); } catch (Exception) { }
                };
                Autostart.Check();
                SafeFile.Recover(AppInfo.SettingsPath);   // 6.9.3: 저장하다 꺼졌으면 먼저 되살림 (처음 켠 것으로 보지 않게)
                bool firstRun = !File.Exists(AppInfo.SettingsPath);
                LogonTask.Mark("자동 실행 확인");
                // 조종 명령으로 켜졌으면 조용히 켜고 명령 실행 (멈춤·프로필 등)
                new AppController().Run(control == null && (mode != "/background" || firstRun), control);
                return 0;
            }
            catch (Exception ex)
            {
                Report(ex);
                return 1;
            }
            finally
            {
                if (created) mutex.ReleaseMutex();
                mutex.Dispose();
            }
        }

        static void Signal(string name)
        {
            EventWaitHandle ev;
            if (EventWaitHandle.TryOpenExisting(name, out ev))
            {
                ev.Set();
                ev.Dispose();
            }
        }

        static void Report(Exception ex)
        {
            Log.Write("오류: " + ex);
            try
            {
                MessageBox.Show("문제가 생겼어요.\n\n" + ex.Message + "\n\n기록: " + AppInfo.LogPath, AppInfo.Title,
                                MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
            catch (Exception) { }
        }
    }
}
