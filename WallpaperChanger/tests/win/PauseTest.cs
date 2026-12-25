// 6.9.5: 멈출 시간 직접 정하기 — 진짜 알림 메뉴를 채워서 항목을 누르고, 뜨는 창에 숫자를 넣어 봄
// 빌드: csc /r:WallpaperChanger2.exe /r:System.Drawing.dll /r:System.Windows.Forms.dll PauseTest.cs   실행: PauseTest.exe <작업 폴더>
using System; using System.Collections.Generic; using System.IO; using System.Reflection; using System.Text; using System.Threading; using System.Windows.Forms; using WallpaperChanger;
static class PT
{
    static int fails;
    static void Check(string n, bool ok) { Console.WriteLine((ok ? "  통과 " : "  실패 ") + n); if (!ok) fails++; }
    const BindingFlags Any = BindingFlags.Instance | BindingFlags.Static | BindingFlags.NonPublic | BindingFlags.Public;
    static object Get(object o, string f) { return o.GetType().GetField(f, Any).GetValue(o); }
    static void Pump(int ms) { DateTime end = DateTime.Now.AddMilliseconds(ms); while (DateTime.Now < end) { Application.DoEvents(); Thread.Sleep(5); } }
    static bool Near(DateTime? t, int minutes) { return t != null && Math.Abs((t.Value - DateTime.Now).TotalMinutes - minutes) < 0.2; }
    static T Find<T>(Control p, string name) where T : Control { return (T)p.Controls.Find(name, true)[0]; }

    static TrayApp tray; static ToolStripMenuItem menu;
    static ToolStripMenuItem Top(string start)
    {
        typeof(TrayApp).GetMethod("FillPauseMenu", Any).Invoke(tray, null);
        foreach (ToolStripItem i in menu.DropDownItems) if (i.Text.StartsWith(start)) return (ToolStripMenuItem)i;
        throw new Exception("메뉴 없음: " + start);
    }
    // 묶음(0 = 사진만, 1 = 방해 금지)의 항목들
    static List<ToolStripItem> Times(ToolStripMenuItem m, int group)
    {
        List<ToolStripItem> l = new List<ToolStripItem>(); int g = 0;
        foreach (ToolStripItem i in m.DropDownItems) { if (i is ToolStripSeparator) { g++; continue; } if (g == group && i.Enabled && i.Text.StartsWith("    ")) l.Add(i); }
        return l;
    }
    static string Names(ToolStripMenuItem m, int group) { List<string> s = new List<string>(); foreach (ToolStripItem i in Times(m, group)) s.Add(i.Text.Trim()); return string.Join("|", s.ToArray()); }
    static void Click(ToolStripMenuItem m, int group, string text)
    {
        foreach (ToolStripItem i in Times(m, group)) if (i.Text.Trim() == text) { i.PerformClick(); Pump(400); return; }
        throw new Exception("항목 없음: " + text + " / " + Names(m, group));
    }

    static Action<PauseTimeForm> answer; static int shown;
    static PauseTimeForm Open() { foreach (Form f in Application.OpenForms) if (f is PauseTimeForm) return (PauseTimeForm)f; return null; }

    [STAThread]
    static int Main(string[] args)
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        Thread dog = new Thread(delegate () { Thread.Sleep(120000); Console.WriteLine("  실패 2분 안에 안 끝남"); Environment.Exit(9); }); dog.IsBackground = true; dog.Start();
        string root = Path.GetFullPath(args.Length > 0 ? args[0] : "pause-run"); if (Directory.Exists(root)) Directory.Delete(root, true);
        AppInfo.Dir = Path.Combine(root, "data"); Directory.CreateDirectory(AppInfo.Dir);
        Application.EnableVisualStyles(); Theme.Init();
        string err = null; Application.ThreadException += delegate (object s, ThreadExceptionEventArgs e) { if (err == null) err = e.Exception.ToString(); };
        string tag = "pt" + System.Diagnostics.Process.GetCurrentProcess().Id;
        tray = new TrayApp(tag + "o", tag + "n", tag + "x");
        string[] ids = new string[] { "MON-A", "MON-B", "MON-C" };
        tray.MonitorIdsHandler = delegate { return ids; };
        tray.PicksHandler = delegate { List<KeyValuePair<string, string[]>> l = new List<KeyValuePair<string, string[]>>(); foreach (string i in ids) l.Add(new KeyValuePair<string, string[]>(i, new string[0])); return l; };
        menu = (ToolStripMenuItem)Get(tray, "pauseMenu");
        System.Windows.Forms.Timer t = new System.Windows.Forms.Timer(); t.Interval = 80;
        t.Tick += delegate { PauseTimeForm f = Open(); if (f == null || answer == null) return; Action<PauseTimeForm> a = answer; answer = null; shown++; a(f); };
        t.Start();

        string basic = "30분|1시간|3시간|직접 정하기...";
        ToolStripMenuItem all = Top("모든 모니터");   // (메뉴를 다시 채우면 옛 항목은 버려짐 → 누를 때마다 Top 으로 새로)
        Check("메뉴: 두 묶음 모두 " + basic, Names(all, 0) == basic && Names(all, 1) == basic && Names(Top("2번 모니터만"), 1) == basic);

        Click(Top("모든 모니터"), 1, "30분");
        Check("모든 모니터 방해 금지 30분은 전과 같음", Near((DateTime?)Get(tray, "pauseUntil"), 30) && Quiet.Hold);
        tray.Resume(true); Check("모두 다시 시작", Get(tray, "pauseUntil") == null && !Quiet.Hold);

        // 취소
        answer = delegate (PauseTimeForm f) { f.DialogResult = DialogResult.Cancel; };
        Click(Top("2번 모니터만"), 1, "직접 정하기...");
        Check("취소하면 아무 일 없음 (시간도 기억 안 함)", shown == 1 && MonitorHold.Held().Length == 0 && PauseTimeForm.Last == 0);

        // 2번 모니터만 · 방해 금지 · 90분, 창이 떠 있는 동안 1번 모니터가 꺼져 번호가 당겨짐
        string head = null, hint = null; int second = -1;
        answer = delegate (PauseTimeForm f)
        {
            head = f.Controls[0].Text;
            second = PauseTimeForm.Ask("또");   // 이미 떠 있으면 새로 안 뜸
            Find<ComboBox>(f, "unit").SelectedIndex = 0;
            NumericUpDown n = Find<NumericUpDown>(f, "num");
            foreach (Control c in n.Controls) if (c is TextBoxBase) c.Text = "";   // 사람이 지운 것처럼 안쪽 글자 칸에서
            Pump(1300);
            hint = Find<Label>(f, "until").Text + "/" + n.Text;   // 지우고 쓰는 중에는 숫자가 되살아나지 않음
            n.Text = "90"; Pump(50);
            ids = new string[] { "MON-B", "MON-C" };
            Top("모든 모니터");   // 창이 떠 있는 동안 메뉴를 또 엶 (누른 항목이 버려짐)
            ((Button)f.AcceptButton).PerformClick();
        };
        Click(Top("2번 모니터만"), 1, "직접 정하기...");
        Check("창 제목 줄에 무엇을 멈추는지: " + head, head == "2번 모니터만 · 방해 금지");
        Check("이미 떠 있으면 하나 더 안 뜸", second == 0);
        Check("쓰는 중에는 숫자를 건드리지 않음: " + hint, hint == "1부터 999까지 쓸 수 있어요/");
        Check("90분: 고른 그 모니터(B)에만, 움직임까지", Near(MonitorHold.Until("MON-B"), 90) && MonitorHold.MotionHeld("MON-B") && MonitorHold.Held().Length == 1);
        Check("마지막 시간을 기억: " + PauseTimeForm.Last + "분", PauseTimeForm.Last == 90);
        ids = new string[] { "MON-A", "MON-B", "MON-C" };

        // 지난번 시간
        string with = "30분|1시간|3시간|1시간 30분 (지난번)|직접 정하기...";
        Check("메뉴에 (지난번)이 나옴", Names(Top("모든 모니터"), 0) == with && Names(Top("3번 모니터만"), 1) == with);
        Click(Top("1번 모니터만"), 0, "1시간 30분 (지난번)");
        Check("(지난번)을 누르면 창 없이 바로, 사진만", shown == 2 && Near(MonitorHold.Until("MON-A"), 90) && !MonitorHold.MotionHeld("MON-A"));
        tray.Resume(true);

        // 모든 모니터 · 사진만 · 2시간 (Enter 로)
        answer = delegate (PauseTimeForm f)
        {
            Find<ComboBox>(f, "unit").SelectedIndex = 1; Find<NumericUpDown>(f, "num").Text = "2"; Pump(30);
            hint = Find<Label>(f, "until").Text; ((Button)f.AcceptButton).PerformClick();
        };
        Click(Top("모든 모니터"), 0, "직접 정하기...");
        Check("2시간: 모든 모니터 사진만 [" + hint + "]", Near((DateTime?)Get(tray, "pauseUntil"), 120) && !Quiet.Hold && hint == "지금 누르면 " + Quiet.Clock(DateTime.Now.AddHours(2)) + "까지 멈춰요");
        tray.Resume(true);

        // 창: 범위
        using (PauseTimeForm f = new PauseTimeForm("x", 0)) { f.Show(); Pump(50); Check("처음 값 45분", f.Minutes == 45); Find<NumericUpDown>(f, "num").Value = 999; Find<ComboBox>(f, "unit").SelectedIndex = 1; Check("분 999 → 시간으로 바꾸면 168시간까지", f.Minutes == 168 * 60); }
        using (PauseTimeForm f = new PauseTimeForm("x", 120)) { f.Show(); Pump(50); Check("120분은 2시간으로 보여 줌", f.Minutes == 120 && Find<ComboBox>(f, "unit").SelectedIndex == 1); }
        DateTime day = DateTime.Now.Date;
        Check("끝나는 때 글자: 오늘·내일·그 뒤", Quiet.Clock(day.AddHours(5)) == "05:00" && Quiet.Clock(day.AddDays(1).AddHours(3)) == "내일 03:00" && Quiet.Clock(new DateTime(2099, 12, 25, 3, 0, 0)) == "12월 25일 03:00");
        Check("오류 없음" + (err != null ? ": " + err : ""), err == null);
        try { ((NotifyIcon)Get(tray, "icon")).Visible = false; } catch (Exception) { }
        Console.WriteLine(fails == 0 ? "모두 통과" : "실패 " + fails + "개");
        Environment.Exit(fails == 0 ? 0 : 1); return 0;
    }
}
