// 6.9.4: Delete 키 (공통 규칙) — 고른 것에만, 한 번 물어보고, '아니요'면 그대로, Shift+Delete 는 안 받음
// 진짜 키 알림(WM_KEYDOWN)을 목록에 보내고, 뜨는 확인 창에 대신 답함
// 빌드: csc /r:WallpaperChanger2.exe /r:System.Drawing.dll /r:System.Windows.Forms.dll DeleteTest.cs   실행: DeleteTest.exe <작업 폴더>
using System; using System.Collections.Generic; using System.Drawing; using System.IO; using System.Reflection; using System.Runtime.InteropServices; using System.Text; using System.Threading; using System.Windows.Forms; using WallpaperChanger;
class DFeed : IVideoFeed
{
    int[] px = new int[90 * 160];
    public int Width { get { return 90; } } public int Height { get { return 160; } } public int[] Current { get { return px; } } public string Error { get { return null; } }
    public bool WaitFirst(int ms) { return true; }
    public bool TryAdvance(double c, out double next) { next = c + 30; return true; }
    public void Dispose() { }
}
class DTools : IVideoTools
{
    public bool Probe(string p, out int w, out int h, out double s, out string e) { w = 90; h = 160; s = 60; e = null; return true; }
    public Bitmap Frame(string p, double sec, int mw, int mh, out string e) { e = null; return new Bitmap(90, 160); }
    public IVideoFeed OpenFeed(string p, double a, double b, double c) { return new DFeed(); }
}
static class DT
{
    delegate bool EnumProc(IntPtr h, IntPtr l);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc p, IntPtr l);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll")] static extern IntPtr GetDlgItem(IntPtr h, int id);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h, int m, IntPtr w, IntPtr l);

    static readonly bool Mono = Type.GetType("Mono.Runtime") != null;
    static int fails, asked; static bool yes; static string question;
    static void Check(string n, bool ok) { Console.WriteLine((ok ? "  통과 " : "  실패 ") + n); if (!ok) fails++; }
    const BindingFlags Any = BindingFlags.Instance | BindingFlags.NonPublic | BindingFlags.Public;
    static object Get(object o, string f) { for (Type t = o.GetType(); t != null; t = t.BaseType) { FieldInfo i = t.GetField(f, Any); if (i != null) return i.GetValue(o); } throw new Exception("없음: " + f); }

    // 확인 창이 뜨면 답함 (확인 창도 같은 스레드의 타이머를 돌림)
    static void Answer()
    {
        if (Mono)
        {
            foreach (Form f in Application.OpenForms)
                if (f.GetType().Name == "MessageBoxForm")
                {
                    asked++; question = Get(f, "msgbox_text") as string;
                    bool yn = (MessageBoxButtons)Get(f, "msgbox_buttons") == MessageBoxButtons.YesNo;
                    f.DialogResult = yes ? (yn ? DialogResult.Yes : DialogResult.OK) : (yn ? DialogResult.No : DialogResult.Cancel);
                    return;
                }
            return;
        }
        uint me = (uint)System.Diagnostics.Process.GetCurrentProcess().Id;
        EnumWindows(delegate (IntPtr h, IntPtr l)
        {
            uint pid; GetWindowThreadProcessId(h, out pid); if (pid != me) return true;
            StringBuilder c = new StringBuilder(64); GetClassName(h, c, 64); if (c.ToString() != "#32770") return true;
            StringBuilder t = new StringBuilder(1000); GetWindowText(GetDlgItem(h, 0xFFFF), t, 1000);
            asked++; question = t.ToString();
            int id = GetDlgItem(h, 6) != IntPtr.Zero ? (yes ? 6 : 7) : (yes ? 1 : 2);
            PostMessage(h, 0x0111, (IntPtr)id, GetDlgItem(h, id));
            return false;
        }, IntPtr.Zero);
    }

    static void Pump(int ms) { DateTime end = DateTime.Now.AddMilliseconds(ms); while (DateTime.Now < end) { Application.DoEvents(); Thread.Sleep(5); } }

    // 그 칸이 보이게 탭을 고르고 Delete 를 보냄. 몇 번 물어봤는지 돌려줌
    static int Press(Control c, bool answerYes, bool shift)
    {
        for (Control p = c; p != null; p = p.Parent) { TabPage tp = p as TabPage; if (tp != null) ((TabControl)tp.Parent).SelectedTab = tp; }
        Pump(60);
        c.Focus();
        yes = answerYes; asked = 0; question = null;
        if (Mono || shift) typeof(Control).GetMethod("OnKeyDown", Any).Invoke(c, new object[] { new KeyEventArgs(shift ? Keys.Shift | Keys.Delete : Keys.Delete) });
        else PostMessage(c.Handle, 0x0100, (IntPtr)0x2E, (IntPtr)0x01530001);
        Pump(500);
        return asked;
    }

    // 고르지 않음 → 안 물어봄, Shift → 안 받음, '아니요' → 그대로, '예' → 하나만 줄어듦
    static void Four(string name, Control c, Action pick, Action unpick, Func<int> count)
    {
        int n = count(), a;
        if (unpick != null) { unpick(); a = Press(c, true, false); Check(name + ": 고른 것이 없으면 아무 일 없음", a == 0 && count() == n); }
        pick();
        a = Press(c, true, true); Check(name + ": Shift+Delete 는 안 받음", a == 0 && count() == n);
        a = Press(c, false, false); Check(name + ": 한 번 물어봄, '아니요'면 그대로 [" + (question ?? "").Replace("\r", "").Replace("\n", " / ") + "]", a == 1 && count() == n);
        a = Press(c, true, false); Check(name + ": '예'면 하나만 지움 (" + n + " → " + count() + ")", a == 1 && count() == n - 1);
    }

    [STAThread]
    static int Main(string[] args)
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        Thread dog = new Thread(delegate () { Thread.Sleep(240000); Console.WriteLine("  실패 4분 안에 안 끝남"); Environment.Exit(9); }); dog.IsBackground = true; dog.Start();
        string root = Path.GetFullPath(args.Length > 0 ? args[0] : "delete-run"); if (Directory.Exists(root)) Directory.Delete(root, true);
        AppInfo.Dir = Path.Combine(root, "data"); Directory.CreateDirectory(AppInfo.Dir);
        string vids = Path.Combine(root, "vids"); Directory.CreateDirectory(vids);
        string video = Path.Combine(vids, "v.mp4"); File.WriteAllText(video, "x");
        Application.EnableVisualStyles(); Theme.Init(); Media.Video = new DTools();
        string err = null; Application.ThreadException += delegate (object s, ThreadExceptionEventArgs e) { if (err == null) err = e.Exception.ToString(); };
        System.Windows.Forms.Timer t = new System.Windows.Forms.Timer(); t.Interval = 60; t.Tick += delegate { Answer(); }; t.Start();

        // 1·2 프로필, 프로필 예약 (설정 창 '프로필' 탭)
        AppConfig cfg = new AppConfig(); MonitorSetting m = MonitorSetting.CreateDefault();
        m.Id = "M"; m.Index = 1; m.Name = "1"; m.Width = 2560; m.Height = 1440; m.Folder = vids; m.Source = "Folder"; cfg.Monitors.Add(m); cfg.SameForAll = true;
        Directory.CreateDirectory(Profiles.Folder);
        foreach (string p in new string[] { "가", "나" }) File.WriteAllText(Profiles.PathOf(p), "IntervalSeconds=60\r\n", new UTF8Encoding(true));
        List<ProfileSchedule.Rule> rules = new List<ProfileSchedule.Rule>();
        for (int i = 0; i < 3; i++) { ProfileSchedule.Rule r = new ProfileSchedule.Rule(); r.Days = 31; r.Minute = 480 + i * 60; r.Profile = i == 1 ? "나" : "가"; rules.Add(r); }
        ProfileSchedule.Save(rules, true);
        using (SettingsForm f = new SettingsForm(cfg))
        {
            f.Show(); Pump(400);
            ListView pl = (ListView)Get(f, "profList"); object ed = Get(f, "planEditor"); ListView sl = (ListView)Get(ed, "list");
            Func<int> saved = delegate { bool on; return ProfileSchedule.Load(out on).Count; };
            Four("프로필 예약", sl, delegate { sl.Items[1].Selected = true; }, delegate { sl.SelectedItems.Clear(); }, saved);
            bool o2; bool kept = true; foreach (ProfileSchedule.Rule r in ProfileSchedule.Load(out o2)) if (r.Profile == "나") kept = false;
            Check("프로필 예약: 고른 줄(나)이 지워짐", kept && sl.Items.Count == 2);
            Four("프로필", pl, delegate { foreach (ListViewItem it in pl.Items) if ((string)it.Tag == "나") it.Selected = true; }, delegate { pl.SelectedItems.Clear(); }, delegate { return Profiles.List().Count; });
            Check("프로필: '지운 것' 폴더로 옮김", File.Exists(Path.Combine(Path.Combine(Profiles.Folder, "지운 것"), "나.ini")) && Profiles.Exists("가"));
        }

        // 3 영상 구간
        List<VideoClip> clips = new List<VideoClip>();
        for (int i = 0; i < 3; i++) { VideoClip c = new VideoClip(); c.Start = i * 10; c.End = i * 10 + 5; c.Speed = 1; clips.Add(c); }
        VideoClips.Set(video, clips);
        using (VideoEditorForm f = new VideoEditorForm(vids))
        {
            f.Show(); Pump(1200);
            ListBox seg = (ListBox)Get(f, "segList");
            Four("영상 구간", seg, delegate { seg.SelectedIndex = 1; }, delegate { seg.SelectedIndex = -1; }, delegate { return seg.Items.Count; });
            Check("영상 구간: 저장 전에는 파일 그대로", VideoClips.For(video).Count == 3);
        }

        // 4 글귀
        string quotes = Path.Combine(root, "글귀.txt"); File.WriteAllText(quotes, "하나\r\n둘\r\n셋\r\n", new UTF8Encoding(true));
        using (QuoteEditorForm f = new QuoteEditorForm(quotes, "Arial", "1"))
        {
            f.Show(); Pump(400);
            ListView l = (ListView)Get(f, "list"); System.Collections.IList entries = (System.Collections.IList)Get(f, "entries");
            Four("글귀", l, delegate { l.Items[1].Selected = true; }, delegate { l.SelectedItems.Clear(); }, delegate { return entries.Count; });
            // 글자 칸에서는 글자만 지워짐
            l.Items[0].Selected = true; Pump(100);
            Control edit = (Control)Get(f, "edit"); int n = entries.Count, a = Press(edit, true, false);
            Check("글귀 쓰는 칸의 Delete 는 글귀를 지우지 않음", a == 0 && entries.Count == n);
        }

        // 5·6 꾸미기 창: 글귀 칸, 장식
        OverlaySpec o = new OverlaySpec(); o.Quotes.Clear();
        for (int i = 0; i < 2; i++) { QuoteItem q = new QuoteItem(); q.On = true; o.Quotes.Add(q); }
        o.Decos.Clear();
        foreach (string k in new string[] { "Snow", "Petals" }) { DecoItem d = new DecoItem(); d.Kind = k; o.Decos.Add(d); }
        WindowDrag.Begin();   // 미리보기 움직임은 쉬게 (느린 시험기에서 DoEvents 가 안 끝나지 않게)
        using (OverlayForm f = new OverlayForm(o, 1280, 720, null))
        {
            f.Show(); Pump(600);
            System.Collections.IList items = (System.Collections.IList)Get(f, "items"), decos = (System.Collections.IList)Get(f, "decoItems");
            ComboBox qs = (ComboBox)Get(f, "quoteSlot"), ds = (ComboBox)Get(f, "decoSlot");
            Four("글귀 칸", qs, delegate { qs.SelectedIndex = 1; }, null, delegate { return items.Count; });
            int a = Press(qs, true, false); Check("글귀 칸: 하나뿐이면 그대로", a == 0 && items.Count == 1);
            Four("장식", ds, delegate { ds.SelectedIndex = 1; }, null, delegate { return decos.Count; });
            Check("장식: 고른 것(벚꽃잎)이 지워짐", decos.Count == 1 && ((DecoItem)decos[0]).Kind == "Snow");
            Press(ds, true, false); a = Press(ds, true, false); Check("장식: 하나도 없으면 아무 일 없음", a == 0 && decos.Count == 0);
        }

        WindowDrag.End();

        // 7 장식 만들기의 그림 목록
        using (ParticleMakerForm f = new ParticleMakerForm())
        {
            f.Show(); Pump(200);
            ListBox l = (ListBox)Get(f, "files"); l.Items.Add("a.png"); l.Items.Add("b.png");
            Four("장식 그림", l, delegate { l.SelectedIndex = 0; }, delegate { l.SelectedIndex = -1; }, delegate { return l.Items.Count; });
        }
        Check("오류 없음" + (err != null ? ": " + err : ""), err == null);
        Console.WriteLine(fails == 0 ? "모두 통과" : "실패 " + fails + "개");
        Environment.Exit(fails == 0 ? 0 : 1); return 0;
    }
}
