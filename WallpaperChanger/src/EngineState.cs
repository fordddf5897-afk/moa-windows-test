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
    // 바탕화면 바꾸기 — 상태: 모니터마다 마지막 화면(state.ini) 읽고 쓰기, 만든 화면 폴더 정리
    //  6.9.7: Core.cs 에서 옮김 (내용은 그대로). 필드는 Engine.cs 에
    public partial class Engine
    {
        // ---------------- 상태 (state.ini) ----------------
        public static Dictionary<string, MonitorState> LoadState()
        {
            Dictionary<string, MonitorState> d = new Dictionary<string, MonitorState>(StringComparer.OrdinalIgnoreCase);
            try
            {
                foreach (IniSection s in Ini.Load(AppInfo.StatePath))
                {
                    if (!s.Name.StartsWith("Monitor ", StringComparison.OrdinalIgnoreCase)) continue;
                    MonitorState st = new MonitorState();
                    st.LastPath = s.Get("LastPath", "");
                    st.Rendered = s.Get("Rendered", "");
                    st.Key = s.Get("Key", "");
                    st.FxIndex = s.GetInt("FxIndex", -1);
                    st.Tiles = Math.Max(1, s.GetInt("Tiles", 1));
                    st.Gap = s.GetInt("Gap", 0);
                    st.Quotes = s.Get("Quotes", s.GetInt("QuoteIndex", -1).ToString(CultureInfo.InvariantCulture));
                    st.Picks = s.Get("Picks", st.LastPath);
                    d[s.Name.Substring("Monitor ".Length)] = st;
                }
            }
            catch (Exception) { }
            return d;
        }

        public static void SaveState(Dictionary<string, MonitorState> state)
        {
            try
            {
                lock (SafeFile.Gate)
                {
                List<IniSection> old = Ini.Load(AppInfo.StatePath);
                List<IniSection> ini = new List<IniSection>();
                ini.Add(old[0]);   // [앱] 정보(안내 표시 여부 등)는 그대로
                foreach (KeyValuePair<string, MonitorState> kv in state)
                {
                    IniSection s = new IniSection();
                    s.Name = "Monitor " + kv.Key;
                    s.Set("LastPath", kv.Value.LastPath);
                    s.Set("Rendered", kv.Value.Rendered);
                    s.Set("Key", kv.Value.Key);
                    s.Set("FxIndex", kv.Value.FxIndex);
                    s.Set("Tiles", kv.Value.Tiles);
                    s.Set("Gap", kv.Value.Gap);
                    s.Set("Quotes", kv.Value.Quotes ?? "");
                    int[] q0 = QuotePick.Parse(kv.Value.Quotes);
                    s.Set("QuoteIndex", q0.Length > 0 ? q0[0] : -1);   // 예전 버전으로 돌아가도 읽게
                    s.Set("Picks", kv.Value.Picks ?? "");
                    ini.Add(s);
                }
                // 6.9.7: 처음에 상태를 못 읽었더라도 지금 꺼져 있는 모니터의 기억을 지우지 않게
                foreach (IniSection s in old)
                    if (s.Name.StartsWith("Monitor ", StringComparison.OrdinalIgnoreCase) && !state.ContainsKey(s.Name.Substring("Monitor ".Length))) ini.Add(s);
                Ini.Save(AppInfo.StatePath, ini, "; 프로그램이 쓰는 기록입니다. 고칠 필요 없어요.");
                }
            }
            catch (Exception ex) { Log.Write("상태 저장 실패: " + ex.Message); }
        }

        public static bool GetFlag(string name)
        {
            try { return Ini.Load(AppInfo.StatePath)[0].GetBool(name, false); } catch (Exception) { return false; }
        }

        public static void SetFlag(string name) { SetText(name, "true"); }

        // state.ini 맨 위의 글자 값 (지금 프로필 이름 등)
        public static string GetText(string name)
        {
            try { return Ini.Load(AppInfo.StatePath)[0].Get(name, ""); } catch (Exception) { return ""; }
        }

        public static void SetText(string name, string value)
        {
            try
            {
                lock (SafeFile.Gate)   // 6.9.3: 엔진 스레드와 화면 스레드가 같이 써서 서로의 값을 지우지 않게
                {
                    List<IniSection> ini = Ini.Load(AppInfo.StatePath);
                    ini[0].Set(name, value ?? "");
                    Ini.Save(AppInfo.StatePath, ini, "; 프로그램이 쓰는 기록입니다. 고칠 필요 없어요.");
                }
            }
            catch (Exception) { }
        }

        // 폴더가 maxBytes / maxFiles 를 넘으면 오래 안 쓴 파일부터 지움 (keep 에 있는 건 남김)
        public static void TrimFolder(string dir, long maxBytes, int maxFiles, HashSet<string> keep)
        {
            try
            {
                if (!Directory.Exists(dir)) return;
                List<FileInfo> files = new List<FileInfo>(new DirectoryInfo(dir).GetFiles());
                files.Sort(delegate (FileInfo a, FileInfo b) { return b.LastWriteTimeUtc.CompareTo(a.LastWriteTimeUtc); });
                long total = 0;
                int count = 0;
                foreach (FileInfo f in files)
                {
                    if (f.Name.EndsWith(".part", StringComparison.OrdinalIgnoreCase) || f.Name.EndsWith(".tmp", StringComparison.OrdinalIgnoreCase))
                    {
                        // 지금 쓰는 중인 것. 6.9.7: 하루가 지났으면 저장하다 꺼진 찌꺼기 → 지움
                        if ((DateTime.UtcNow - f.LastWriteTimeUtc).TotalDays > 1) try { f.Delete(); } catch (Exception) { }
                        continue;
                    }
                    bool protectedFile = keep != null && keep.Contains(f.FullName);
                    total += f.Length;
                    count++;
                    if (protectedFile || (total <= maxBytes && count <= maxFiles)) continue;
                    try { f.Delete(); } catch (Exception) { }
                }
            }
            catch (Exception) { }
        }
    }
}
