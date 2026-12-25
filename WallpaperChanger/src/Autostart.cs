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
    // 로그인할 때 자동 실행 (작업 스케줄러)
    //  6.9.7: Core.cs 에서 옮김 (내용은 그대로)

    // ------------------------------------------------------------------
    // 로그인하자마자 켜기: 작업 스케줄러의 "로그온할 때" 작업 (이 사용자만, 관리자 권한 없이)
    //  윈도우는 '시작 프로그램'(레지스트리 Run)을 컴퓨터가 한가해질 때까지 미뤄서 1~2분 늦게 켜질 수 있음
    //  작업 스케줄러 작업은 로그인 바로 뒤에 실행됨. 6.9.3 부터 자동 실행은 이것 하나 (Autostart 설명)
    //  작업 스케줄러는 COM(Schedule.Service)으로 직접 등록 (schtasks.exe 를 따로 실행하지 않음)
    // ------------------------------------------------------------------
    public static class LogonTask
    {
        public const string TaskName = "바탕화면 자동 변경기 (로그인할 때)";
        public const string Marker = "/task";   // 작업으로 켜졌는지 기록에 남기려고 붙이는 인수

        static string Exe { get { return Application.ExecutablePath; } }
        static string User { get { try { return System.Security.Principal.WindowsIdentity.GetCurrent().Name; } catch (Exception) { return Environment.UserDomainName + "\\" + Environment.UserName; } } }

        static object Call(object o, string name, params object[] args) { return o.GetType().InvokeMember(name, BindingFlags.InvokeMethod, null, o, args); }
        static object Get(object o, string name) { return o.GetType().InvokeMember(name, BindingFlags.GetProperty, null, o, null); }
        static void Put(object o, string name, object v) { o.GetType().InvokeMember(name, BindingFlags.SetProperty, null, o, new object[] { v }); }

        static object Connect()
        {
            Type t = Type.GetTypeFromProgID("Schedule.Service");
            if (t == null) return null;
            object svc = Activator.CreateInstance(t);
            Call(svc, "Connect");
            return svc;
        }

        // 등록된 작업의 실행 파일 경로 (없으면 null)
        static string RegisteredPath()
        {
            object svc = null;
            try
            {
                svc = Connect();
                if (svc == null) return null;
                object folder = Call(svc, "GetFolder", "\\");
                object task;
                try { task = Call(folder, "GetTask", TaskName); } catch (Exception) { return null; }
                object actions = Get(Get(task, "Definition"), "Actions");
                if ((int)Get(actions, "Count") < 1) return "";
                object a = actions.GetType().InvokeMember("Item", BindingFlags.GetProperty, null, actions, new object[] { 1 });
                return (string)Get(a, "Path") ?? "";
            }
            catch (Exception) { return null; }
            finally { if (svc != null) try { Marshal.ReleaseComObject(svc); } catch (Exception) { } }
        }

        public static bool Registered { get { return Environment.OSVersion.Platform == PlatformID.Win32NT && RegisteredPath() != null; } }

        // 없거나 경로가 다르면 다시 등록. 등록되어 있으면 true
        public static bool Ensure(out string why)
        {
            why = "";
            if (Environment.OSVersion.Platform != PlatformID.Win32NT) { why = "윈도우가 아님"; return false; }
            string p = RegisteredPath();
            if (p != null && string.Equals(p, Exe, StringComparison.OrdinalIgnoreCase)) return true;
            return Set(true, out why);
        }

        public static bool Set(bool on, out string why)
        {
            why = "";
            if (Environment.OSVersion.Platform != PlatformID.Win32NT) { why = "윈도우가 아님"; return false; }
            object svc = null;
            try
            {
                svc = Connect();
                if (svc == null) { why = "작업 스케줄러를 쓸 수 없음"; Log.Write("작업 스케줄러를 쓸 수 없어요 (Schedule.Service 없음)"); return false; }
                object folder = Call(svc, "GetFolder", "\\");
                if (!on)
                {
                    try { Call(folder, "GetTask", TaskName); } catch (Exception) { return true; }   // 없음
                    Call(folder, "DeleteTask", TaskName, 0);
                    Log.Write("작업 스케줄러 등록을 지웠어요: " + TaskName);
                    return true;
                }
                object def = Call(svc, "NewTask", 0);
                object reg = Get(def, "RegistrationInfo");
                Put(reg, "Description", "바탕화면 자동 변경기를 로그인하자마자 켭니다. 설정 창에서 '로그인할 때 자동 실행'을 끄면 지워져요.");
                Put(reg, "Author", "바탕화면 자동 변경기");
                object st = Get(def, "Settings");
                Put(st, "DisallowStartIfOnBatteries", false);
                Put(st, "StopIfGoingOnBatteries", false);
                Put(st, "ExecutionTimeLimit", "PT0S");   // 시간 제한 없음
                Put(st, "MultipleInstances", 2);         // 이미 켜져 있으면 새로 켜지 않음
                Put(st, "Priority", 4);                  // 보통 우선순위 (작업 기본값은 '낮음'이라 영상이 느려질 수 있음)
                Put(st, "StartWhenAvailable", false);
                object trig = Call(Get(def, "Triggers"), "Create", 9);   // 로그온할 때
                Put(trig, "UserId", User);
                object pr = Get(def, "Principal");
                Put(pr, "UserId", User);
                Put(pr, "LogonType", 3);   // 로그인한 사용자로 (암호 저장 안 함)
                Put(pr, "RunLevel", 0);    // 관리자 권한 없이
                object act = Call(Get(def, "Actions"), "Create", 0);
                Put(act, "Path", Exe);
                Put(act, "Arguments", "/background " + Marker);
                Put(act, "WorkingDirectory", Path.GetDirectoryName(Exe));
                Call(folder, "RegisterTaskDefinition", TaskName, def, 6, null, null, 3, null);
                Log.Write("작업 스케줄러에 등록했어요: " + TaskName + " (로그인하자마자 켜짐)");
                return true;
            }
            catch (Exception ex)
            {
                Exception e = ex is TargetInvocationException && ex.InnerException != null ? ex.InnerException : ex;
                why = e.Message;
                Log.Write("작업 스케줄러 등록을 " + (on ? "하지" : "지우지") + " 못했어요 - " + e.GetType().Name + ": " + e.Message);
                return false;
            }
            finally { if (svc != null) try { Marshal.ReleaseComObject(svc); } catch (Exception) { } }
        }

        // 6.7.9: 켜진 뒤 단계마다 끝난 시각 (시작 기록에 붙여서 어디서 오래 걸리는지 봄)
        static readonly List<KeyValuePair<string, DateTime>> marks = new List<KeyValuePair<string, DateTime>>();

        public static void Mark(string stage)
        {
            lock (marks) marks.Add(new KeyValuePair<string, DateTime>(stage, DateTime.Now));
        }

        static string Sec1(double v) { return v.ToString("0.0", CultureInfo.InvariantCulture); }

        // 시작 기록용: 어떻게 켜졌는지, 켜진 뒤 준비에 걸린 시간 (이 프로그램 것만)
        //  "작업 스케줄러로 켜짐 · 켜진 뒤 준비 12.0초 = 시작 함수까지 3.1 + 화면 설정 0.2 + …"
        //  6.9.3: 로그인 세션 읽기·먼저 켜진 프로그램 훑기는 뺌 (느린 까닭 조사가 끝났고, 다른 프로그램을 살피는 일은 백신이 의심하기 쉬움)
        public static string StartNote()
        {
            List<string> parts = new List<string>();
            try
            {
                bool byTask = false, background = false;
                foreach (string a in Environment.GetCommandLineArgs())
                {
                    if (string.Equals(a, Marker, StringComparison.OrdinalIgnoreCase)) byTask = true;
                    if (string.Equals(a, "/background", StringComparison.OrdinalIgnoreCase)) background = true;
                }
                if (byTask) parts.Add("작업 스케줄러로 켜짐");
                else if (background) parts.Add("조용히 켜짐");
                DateTime prev;
                using (System.Diagnostics.Process me = System.Diagnostics.Process.GetCurrentProcess()) prev = me.StartTime;
                string s = "켜진 뒤 준비 " + Sec1((DateTime.Now - prev).TotalSeconds) + "초";
                List<string> steps = new List<string>();
                lock (marks)
                    foreach (KeyValuePair<string, DateTime> kv in marks)
                    {
                        steps.Add(kv.Key + " " + Sec1((kv.Value - prev).TotalSeconds));
                        prev = kv.Value;
                    }
                parts.Add(s + (steps.Count > 0 ? " = " + string.Join(" + ", steps.ToArray()) : ""));
            }
            catch (Exception) { }
            return parts.Count == 0 ? "" : " · " + string.Join(" · ", parts.ToArray());
        }
    }

    // ------------------------------------------------------------------
    // 로그인할 때 자동 실행: 작업 스케줄러의 작업 하나 (LogonTask)
    //  6.9.2 까지는 레지스트리 Run 에도 같이 등록하고, 막히면 시작프로그램 폴더 바로 가기로 돌아갔음
    //  → '막히면 다른 길로'는 백신이 악성으로 보기 쉬워서 뺌. 등록이 안 되면 돌아가지 않고 설정 창에 까닭을 보여 줌
    //  켜고 끈 것은 state.ini 의 AutoStart (1/0). 켜 두었는데 작업이 없어졌거나 exe 를 옮겼으면 켤 때 다시 등록
    // ------------------------------------------------------------------
    public static class Autostart
    {
        const string Flag = "AutoStart";
        public static string LastNote = "";   // 마지막 Set 결과 설명 (설정 창 안내용)

        public static bool IsEnabled() { return LogonTask.Registered || OldEntry(); }

        // 실패해도 예외를 던지지 않음. 결과는 LastNote 와 기록에 남김
        public static void Set(bool on)
        {
            LastNote = "";
            string why;
            if (!on)
            {
                Engine.SetText(Flag, "0");
                RemoveOld();
                if (!LogonTask.Set(false, out why)) LastNote = "자동 실행을 끄지 못했어요. (" + why + ")";
                return;
            }
            Engine.SetText(Flag, "1");
            if (LogonTask.Ensure(out why)) { RemoveOld(); return; }
            LastNote = OldEntry() ? "" : "자동 실행을 등록하지 못했어요. (" + why + ")";   // 예전 등록이 아직 있으면 그대로 켜짐
        }

        // 켤 때마다: 켜 두었으면 작업이 있는지·경로가 맞는지 봄
        public static void Check()
        {
            try
            {
                string flag = Engine.GetText(Flag);
                if (flag.Length == 0)   // 6.9.3 을 처음 켬: 지금까지 켜 두었는지
                {
                    if (!IsEnabled()) return;   // 처음 쓰는 PC (설정을 저장할 때 정해짐) 또는 꺼 둔 것
                    flag = "1";
                }
                if (flag == "1") Set(true);
            }
            catch (Exception ex) { Log.Write("자동 실행 확인 실패: " + ex.Message); }
        }

        // ---- 6.9.2 까지 쓰던 자리: 작업 스케줄러 등록이 된 것을 본 뒤에만 지움 (자동 실행이 빠지는 때가 없게)
        const string OldRunKey = @"Software\Microsoft\Windows\CurrentVersion\Run", OldValueName = "WallpaperChanger";
        static string OldShortcut { get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Startup), "바탕화면 자동 변경기.lnk"); } }

        static bool OldEntry()
        {
            try
            {
                using (RegistryKey k = Registry.CurrentUser.OpenSubKey(OldRunKey))
                    if (k != null && k.GetValue(OldValueName) != null) return true;
                return File.Exists(OldShortcut);
            }
            catch (Exception) { return false; }
        }

        static void RemoveOld()
        {
            if (!OldEntry()) return;
            try
            {
                using (RegistryKey k = Registry.CurrentUser.OpenSubKey(OldRunKey, true))
                    if (k != null) k.DeleteValue(OldValueName, false);
                if (File.Exists(OldShortcut)) File.Delete(OldShortcut);
                Log.Write("자동 실행은 이제 작업 스케줄러 하나만 써요 (예전 레지스트리 등록을 지웠어요)");
            }
            catch (Exception ex) { Log.Write("예전 자동 실행 등록을 지우지 못했어요: " + ex.Message); }
        }
    }
}
