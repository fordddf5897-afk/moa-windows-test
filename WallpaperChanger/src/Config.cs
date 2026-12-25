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
    // 설정 저장: 간단한 ini 읽고 쓰기, settings.ini
    //  6.9.7: Core.cs 에서 옮김 (내용은 그대로)

    // ------------------------------------------------------------------
    // 아주 단순한 ini 파일 (메모장으로 열어 고칠 수 있게)
    // ------------------------------------------------------------------
    public class IniSection
    {
        public string Name = "";
        public Dictionary<string, string> Values = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);

        public string Get(string key, string fallback)
        {
            string v;
            return Values.TryGetValue(key, out v) ? v : fallback;
        }

        public int GetInt(string key, int fallback)
        {
            int n;
            return int.TryParse(Get(key, ""), NumberStyles.Integer, CultureInfo.InvariantCulture, out n) ? n : fallback;
        }

        public bool GetBool(string key, bool fallback)
        {
            string v = Get(key, "").Trim().ToLowerInvariant();
            if (v == "true" || v == "1" || v == "yes") return true;
            if (v == "false" || v == "0" || v == "no") return false;
            return fallback;
        }

        public void Set(string key, object value)
        {
            Values[key] = Convert.ToString(value, CultureInfo.InvariantCulture);
        }
    }

    public static class Ini
    {
        public static List<IniSection> Load(string path)
        {
            List<IniSection> list = new List<IniSection>();
            IniSection cur = new IniSection();
            list.Add(cur);
            foreach (string raw in SafeFile.ReadLines(path, Encoding.UTF8))   // 없으면 빈 목록 (6.9.3: 저장하다 꺼졌으면 되살림)
            {
                string line = raw.Trim();
                if (line.Length == 0 || line[0] == ';' || line[0] == '#') continue;
                if (line[0] == '[' && line[line.Length - 1] == ']')
                {
                    cur = new IniSection();
                    cur.Name = line.Substring(1, line.Length - 2);
                    list.Add(cur);
                    continue;
                }
                int eq = line.IndexOf('=');
                if (eq <= 0) continue;
                cur.Values[line.Substring(0, eq).Trim()] = line.Substring(eq + 1).Trim();
            }
            return list;
        }

        public static void Save(string path, List<IniSection> sections, string header)
        {
            StringBuilder sb = new StringBuilder();
            if (!string.IsNullOrEmpty(header)) sb.AppendLine(header).AppendLine();
            foreach (IniSection s in sections)
            {
                if (s.Values.Count == 0 && s.Name.Length == 0) continue;
                if (s.Name.Length > 0) sb.AppendLine("[" + s.Name + "]");
                foreach (KeyValuePair<string, string> kv in s.Values)
                    sb.AppendLine(kv.Key + "=" + (kv.Value ?? "").Replace("\r", " ").Replace("\n", " "));
                sb.AppendLine();
            }
            SafeFile.Write(path, sb.ToString(), new UTF8Encoding(true), true, true);   // 6.9.3: 한 번에 바꿔치기 + 직전 것 .bak
        }
    }

    // ------------------------------------------------------------------
    // 저장되는 설정 (settings.ini)
    // ------------------------------------------------------------------
    public class StoredConfig
    {
        public bool Exists;
        public const int MinInterval = 30;          // 초
        public const int MaxInterval = 7 * 24 * 3600;
        public int IntervalSeconds = 1800;
        public bool SameForAll = true;
        public string Flow = "Off";   // 여러 모니터 전환: Off / Right(왼쪽부터 이어서) / Left(오른쪽부터 이어서)
        public bool AlignToClock = true;   // 간격의 배수 시각(정각)에 맞춰 바꿈 (1분이면 매분 0초)
        public bool UseBangju = true;      // 방주 정리기 사진 정보(bangju-photos.json)가 있으면 씀
        public bool UseGpu = true;         // 움직이는 바탕화면을 그래픽카드로 그리기 (6.6.0)
        public bool UseGpuVideo = true;    // 영상 풀기도 그래픽카드로 (6.7.3)
        public bool GameOneMonitor = false;   // 게임(전용 전체 화면) 중엔 게임 화면이 있는 모니터만 쉼 (6.7.6). 끄면 모든 모니터가 쉼
        public bool ResumeOnStart = true;     // 6.8.0: 켤 때 끄기 전 화면 이어서 보기 (끄면 켜자마자 새로 고름)
        public bool ResumeHold = true;        // 6.9.0: 이어서 본 뒤 1분 안에 오는 칸은 건너뜀 (켜자마자 바로 바뀌지 않게)
        public MonitorSetting Defaults = MonitorSetting.CreateDefault();
        public List<MonitorSetting> Monitors = new List<MonitorSetting>();   // Id 별 설정

        public MonitorSetting Find(string id)
        {
            foreach (MonitorSetting m in Monitors)
                if (string.Equals(m.Id, id, StringComparison.OrdinalIgnoreCase)) return m;
            return null;
        }

        // 이 모니터에 실제로 쓸 설정
        public MonitorSetting For(MonitorInfo mon)
        {
            MonitorSetting src = Defaults;
            if (!SameForAll)
            {
                MonitorSetting e = Find(mon.Id);
                if (e != null) src = e;
            }
            MonitorSetting r = src.Clone();
            r.Id = mon.Id; r.Index = mon.Index;
            r.X = mon.X; r.Y = mon.Y; r.Width = mon.Width; r.Height = mon.Height;
            return r;
        }
    }

    public static class ConfigStore
    {
        static volatile List<IniSection> lastRead;   // 마지막으로 읽은 내용 (읽기만 함)
        static volatile string lastReadPath;

        public static StoredConfig Load()
        {
            StoredConfig c = new StoredConfig();
            List<IniSection> ini;
            try { ini = Ini.Load(AppInfo.SettingsPath); lastRead = ini; lastReadPath = AppInfo.SettingsPath; }
            catch (Exception ex)
            {
                // 6.9.3: 다른 프로그램이 붙잡고 있는 등 잠깐 못 읽음 → 마지막으로 읽은 설정 그대로 (기본값으로 바뀌어 보이지 않게)
                ini = lastReadPath == AppInfo.SettingsPath ? lastRead : null;
                Log.Write("설정 파일을 읽지 못해 " + (ini != null ? "마지막으로 읽은 설정을" : "기본값을") + " 씁니다: " + ex.Message);
                if (ini == null) return c;
            }
            c.Exists = File.Exists(AppInfo.SettingsPath);
            IniSection root = ini[0];
            int secs = root.GetInt("IntervalSeconds", -1);
            if (secs < 0) secs = root.GetInt("IntervalMinutes", 30) * 60;   // 예전 설정(분)
            c.IntervalSeconds = ClampInterval(secs);
            c.SameForAll = root.GetBool("SameForAll", true);
            c.AlignToClock = root.GetBool("AlignToClock", true);
            c.UseBangju = root.GetBool("UseBangjuInfo", true);
            c.UseGpu = root.GetBool("UseGpu", true);
            c.UseGpuVideo = root.GetBool("GpuVideo", true);
            c.GameOneMonitor = root.GetBool("GameOneMonitor", false);
            c.ResumeOnStart = root.GetBool("ResumeOnStart", true);
            c.ResumeHold = root.GetBool("ResumeHold", true);
            string flow = root.Get("Flow", "Off").Trim();
            c.Flow = flow.Equals("Right", StringComparison.OrdinalIgnoreCase) ? "Right" :
                     flow.Equals("Left", StringComparison.OrdinalIgnoreCase) ? "Left" : "Off";
            foreach (IniSection s in ini)
            {
                if (string.Equals(s.Name, "Default", StringComparison.OrdinalIgnoreCase))
                    c.Defaults = MonitorSetting.FromIni(s);
                else if (s.Name.StartsWith("Monitor ", StringComparison.OrdinalIgnoreCase))
                {
                    MonitorSetting m = MonitorSetting.FromIni(s);
                    m.Id = s.Name.Substring("Monitor ".Length).Trim();
                    if (m.Id.Length > 0) c.Monitors.Add(m);
                }
            }
            return c;
        }

        // settings.ini 맨 위(섹션 없는 곳)의 값. 시험용 설정(EffectHost 등)에 씀
        public static string RootValue(string key, string fallback)
        {
            try { return Ini.Load(AppInfo.SettingsPath)[0].Get(key, fallback); }
            catch (Exception) { return fallback; }
        }

        public static int ClampInterval(int seconds)
        {
            return Math.Max(StoredConfig.MinInterval, Math.Min(StoredConfig.MaxInterval, seconds));
        }

        public static string IntervalText(int seconds)
        {
            if (seconds % 3600 == 0) return (seconds / 3600) + "시간";
            if (seconds % 60 == 0) return (seconds / 60) + "분";
            return seconds + "초";
        }

        public static void Save(StoredConfig c)
        {
            lock (SafeFile.Gate) SaveLocked(c);
        }

        static void SaveLocked(StoredConfig c)
        {
            List<IniSection> ini = new List<IniSection>();
            IniSection root = new IniSection();
            List<IniSection> was = lastReadPath == AppInfo.SettingsPath ? lastRead : null;
            try { was = Ini.Load(AppInfo.SettingsPath); }
            catch (Exception) { }   // 6.9.7: 잠깐 못 읽으면 마지막으로 읽은 것으로 (맨 위의 값을 잃지 않게)
            if (was != null && was.Count > 0)
                foreach (KeyValuePair<string, string> kv in was[0].Values)
                    if (kv.Key != "IntervalMinutes") root.Values[kv.Key] = kv.Value;   // 시험용 값 등은 그대로 둠
            root.Set("IntervalSeconds", ClampInterval(c.IntervalSeconds));
            root.Set("SameForAll", c.SameForAll ? "true" : "false");
            root.Set("Flow", c.Flow);
            root.Set("AlignToClock", c.AlignToClock ? "true" : "false");
            root.Set("UseBangjuInfo", c.UseBangju ? "true" : "false");
            root.Set("UseGpu", c.UseGpu ? "true" : "false");
            root.Set("GpuVideo", c.UseGpuVideo ? "true" : "false");
            root.Set("GameOneMonitor", c.GameOneMonitor ? "true" : "false");
            root.Set("ResumeOnStart", c.ResumeOnStart ? "true" : "false");
            root.Set("ResumeHold", c.ResumeHold ? "true" : "false");
            ini.Add(root);
            IniSection def = new IniSection();
            def.Name = "Default";
            c.Defaults.ToIni(def, false);
            ini.Add(def);
            foreach (MonitorSetting m in c.Monitors)
            {
                IniSection s = new IniSection();
                s.Name = "Monitor " + m.Id;
                m.ToIni(s, true);
                ini.Add(s);
            }
            Ini.Save(AppInfo.SettingsPath, ini,
                "; 바탕화면 자동 변경기 설정. 보통은 설정 창에서 바꾸세요. 여기서 고치면 다음 변경 때부터 반영됩니다.");
        }
    }
}
