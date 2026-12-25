// 옛 한 줄 명령을 차례로 보내고 답·상태를 적음 (6.9.9 와 6.10.0 이 같은지 견주려고)
using System; using System.Collections.Generic; using System.IO; using System.Reflection; using System.Text; using System.Text.RegularExpressions; using System.Threading; using System.Windows.Forms; using WallpaperChanger;
static class OldSame
{
    const BindingFlags Any = BindingFlags.Instance | BindingFlags.Static | BindingFlags.NonPublic | BindingFlags.Public;
    static object Get(object o, string f) { return o.GetType().GetField(f, Any).GetValue(o); }
    static void Pump(int ms) { DateTime end = DateTime.Now.AddMilliseconds(ms); while (DateTime.Now < end) { Application.DoEvents(); Thread.Sleep(5); } }
    static string Norm(string s) { s = Regex.Replace(s, @"(내일 |\d+월 \d+일 )?\d\d:\d\d(?=까지)", "HH:MM"); s = Regex.Replace(s, @"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d", "T"); s = Regex.Replace(s, "\"(memoryMB|cpuPercent)\": ?[^,}]*", "\"$1\":N"); return Regex.Replace(s, "\"app\": ?\"[^\"]*\"", "\"app\":V"); }
    [STAThread] static int Main(string[] a)
    {
        string root = Path.GetFullPath(a[0]); if (Directory.Exists(root)) Directory.Delete(root, true);
        AppInfo.Dir = Path.Combine(root, "data"); Directory.CreateDirectory(AppInfo.Dir); Application.EnableVisualStyles(); Theme.Init();
        TrayApp t = new TrayApp("so", "sn", "sx"); string[] ids = { "MON-A", "MON-B", "MON-C" };
        t.MonitorIdsHandler = delegate { return ids; }; t.IntervalHandler = delegate { return 3600; };
        t.MonitorIntervalsHandler = delegate { List<KeyValuePair<string, int>> l = new List<KeyValuePair<string, int>>(); foreach (string i in ids) l.Add(new KeyValuePair<string, int>(i, 3600)); return l; };
        int next = 0, one = 0, back = 0; t.NextHandler = delegate { next++; return true; }; t.MonitorHandler = delegate (int m) { one += m; return true; }; t.BackHandler = delegate (int m) { back += m + 10; return true; }; t.TickHandler = delegate { return true; };
        t.PicksHandler = delegate { List<KeyValuePair<string, string[]>> l = new List<KeyValuePair<string, string[]>>(); for (int i = 1; i < 4; i++) l.Add(new KeyValuePair<string, string[]>(i + "번", i == 3 ? new string[0] : new string[] { "C:\\사진\\" + i + ".jpg", "C:\\사진\\" + i + "b.jpg" })); return l; };
        ConfigStore.Save(ConfigStore.Load()); StringBuilder o = new StringBuilder(); System.Windows.Forms.Timer timer = (System.Windows.Forms.Timer)Get(t, "timer");
        string[] cmds = { "", "ping", "help", "HELP", "next", "next mon=2", "next 3번", "prev", "prev mon=1", "next mon=9", "next mon=x", "pause", "status", "resume", "pause 30", "pause 30분", "pause 0", "pause -5", "pause 삼십", "pause 30 mon=2", "status", "pause mon=2", "resume mon=2", "dnd", "status", "dnd off", "dnd on", "dnd on 60", "dnd 45", "dnd 45분 모니터=3", "dnd off mon=3", "dnd on mon=1", "pause 10 mon=1", "dnd on 20 mon=2", "resume", "status", "resume mon=9", "dnd off mon=0", "pause 2000", "dnd on 99999 1번", "dnd on 30", "pause 30", "dnd on 15", "resume mon=1", "resume", "resume", "favorite", "favorite 2", "favorite 3", "favorite 9", "favorite x", "hide 1", "hide", "hide 3", "profiles", "profile", "profile 없는 것", "save-profile", "save-profile 게임 용", "save-profile 밤/낮", "profiles", "profile 게임 용", "status", "{\"id\": 1, \"cmd\": \"hello\"}", "뭐라고", "dnd mon=2 30", "Pause 5 MON=1", "resume" };
        foreach (string c in cmds)
        {
            string r = t.Command(c); Pump(60);
            DateTime? pu = (DateTime?)Get(t, "pauseUntil"); int[] held = (int[])typeof(TrayApp).GetMethod("HeldNumbers", Any).Invoke(t, null);
            string when = pu == null ? "-" : pu == DateTime.MaxValue ? "계속" : Math.Round((pu.Value - DateTime.Now).TotalMinutes) + "분";
            o.AppendLine("> " + c + "\n  " + Norm(r) + "\n  멈춤 " + when + " 움직임 " + Quiet.Hold + " 모니터 " + string.Join(",", Array.ConvertAll(held, x => x + (MonitorHold.MotionHeld(ids[x - 1]) ? "d" : "p") + (MonitorHold.Until(ids[x - 1]) == DateTime.MaxValue ? "계속" : Math.Round((MonitorHold.Until(ids[x - 1]).Value - DateTime.Now).TotalMinutes) + "분"))) + " 타이머 " + timer.Enabled + " 바꿈 " + next + "/" + one + "/" + back + " 아이콘 " + Regex.Replace(((NotifyIcon)Get(t, "icon")).Text, @"\d\d:\d\d:\d\d|\d+MB", "N"));
            typeof(TrayApp).GetMethod("FillPauseMenu", Any).Invoke(t, null); ToolStripMenuItem pm = (ToolStripMenuItem)Get(t, "pauseMenu"); o.Append("  메뉴 " + Norm(pm.Text));
            foreach (ToolStripItem it in pm.DropDownItems) { ToolStripMenuItem mi = it as ToolStripMenuItem; if (mi != null) { o.Append(" | " + Norm(mi.Text) + (mi.Enabled ? "" : "(꺼짐)")); if (mi.DropDownItems.Count > 0) o.Append(mi.DropDownItems[mi.DropDownItems.Count - 1].Enabled ? "+" : "-"); } } o.AppendLine();
        }
        o.AppendLine("== 기록"); foreach (string l in File.ReadAllLines(AppInfo.LogPath)) o.AppendLine(Norm(Regex.Replace(l, @"^\S+ \S+ +", "")));
        File.WriteAllText(a[1], o.ToString().Replace(root, "ROOT")); Environment.Exit(0); return 0;
    }
}
