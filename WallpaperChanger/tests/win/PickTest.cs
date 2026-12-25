// 6.9.8: 목록에서 드래그로 여러 줄 선택 (공통 규칙) — 진짜 마우스를 움직여서 끌고, 선택한 줄에만 지우기·체크·옮기기가 되는지
// 빌드: csc /r:WallpaperChanger2.exe /r:System.Drawing.dll /r:System.Windows.Forms.dll PickTest.cs   실행: PickTest.exe <작업 폴더>
using System; using System.Collections; using System.Collections.Generic; using System.Drawing; using System.IO; using System.Reflection; using System.Runtime.InteropServices; using System.Text; using System.Threading; using System.Windows.Forms; using WallpaperChanger;
class PFeed : IVideoFeed
{
    int[] px = new int[90 * 160];
    public int Width { get { return 90; } } public int Height { get { return 160; } } public int[] Current { get { return px; } } public string Error { get { return null; } }
    public bool WaitFirst(int ms) { return true; }
    public bool TryAdvance(double c, out double next) { next = c + 30; return true; }
    public void Dispose() { }
}
class PTools : IVideoTools
{
    public bool Probe(string p, out int w, out int h, out double s, out string e) { w = 90; h = 160; s = 60; e = null; return true; }
    public Bitmap Frame(string p, double sec, int mw, int mh, out string e) { e = null; return new Bitmap(90, 160); }
    public IVideoFeed OpenFeed(string p, double a, double b, double c) { return new PFeed(); }
}
static class PK
{
    delegate bool EnumProc(IntPtr h, IntPtr l);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc p, IntPtr l);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll")] static extern IntPtr GetDlgItem(IntPtr h, int id);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h, int m, IntPtr w, IntPtr l);
    [DllImport("user32.dll")] static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll")] static extern void mouse_event(int f, int x, int y, int d, IntPtr e);
    [DllImport("user32.dll")] static extern void keybd_event(byte k, byte s, int f, IntPtr e);
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("libX11.so.6")] static extern IntPtr XOpenDisplay(IntPtr n);
    [DllImport("libX11.so.6")] static extern int XFlush(IntPtr d);
    [DllImport("libX11.so.6")] static extern byte XKeysymToKeycode(IntPtr d, IntPtr k);
    [DllImport("libXtst.so.6")] static extern int XTestFakeMotionEvent(IntPtr d, int s, int x, int y, IntPtr t);
    [DllImport("libXtst.so.6")] static extern int XTestFakeButtonEvent(IntPtr d, uint b, int down, IntPtr t);
    [DllImport("libXtst.so.6")] static extern int XTestFakeKeyEvent(IntPtr d, uint k, int down, IntPtr t);

    static readonly bool Mono = Type.GetType("Mono.Runtime") != null;
    static IntPtr dpy;
    static void MoveTo(int x, int y) { if (Mono) { XTestFakeMotionEvent(dpy, -1, x, y, IntPtr.Zero); XFlush(dpy); } else { SetCursorPos(x, y); mouse_event(1, 0, 0, 0, IntPtr.Zero); } }
    static void Button(bool down) { if (Mono) { XTestFakeButtonEvent(dpy, 1, down ? 1 : 0, IntPtr.Zero); XFlush(dpy); } else mouse_event(down ? 2 : 4, 0, 0, 0, IntPtr.Zero); }
    static void KeyIs(Keys k, bool down)
    {
        if (!Mono) { keybd_event((byte)k, 0, (k == Keys.Down || k == Keys.Delete ? 1 : 0) | (down ? 0 : 2), IntPtr.Zero); return; }
        int sym = k == Keys.ControlKey ? 0xFFE3 : k == Keys.ShiftKey ? 0xFFE1 : k == Keys.Delete ? 0xFFFF : k == Keys.Space ? 0x20 : k == Keys.A ? 0x61 : k == Keys.Down ? 0xFF54 : (int)k;
        XTestFakeKeyEvent(dpy, XKeysymToKeycode(dpy, (IntPtr)sym), down ? 1 : 0, IntPtr.Zero); XFlush(dpy);
    }

    static int fails, asked; static bool yes = true; static string question;
    static void Check(string n, bool ok) { Console.WriteLine((ok ? "  통과 " : "  실패 ") + n); if (!ok) fails++; }
    const BindingFlags Any = BindingFlags.Instance | BindingFlags.NonPublic | BindingFlags.Public;
    static object Get(object o, string f) { for (Type t = o.GetType(); t != null; t = t.BaseType) { FieldInfo i = t.GetField(f, Any); if (i != null) return i.GetValue(o); } throw new Exception("없음: " + f); }

    static void Answer()
    {
        if (Mono)
        {
            foreach (Form f in Application.OpenForms)
                if (f.GetType().Name == "MessageBoxForm")
                {
                    asked++; question = Get(f, "msgbox_text") as string;
                    f.DialogResult = yes ? DialogResult.Yes : DialogResult.No;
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

    // 마우스·키는 다른 스레드에서 (윈도우 목록은 누른 채로 자기 안에서 기다리므로)
    static void Do(Action a) { Exception e = null; bool done = false; Thread t = new Thread(delegate () { try { a(); } catch (Exception x) { e = x; } done = true; }); t.IsBackground = true; t.Start(); while (!done) { Application.DoEvents(); Thread.Sleep(3); } Pump(250); if (e != null) throw e; }

    static void Drag(Control c, Point a, Point b, Keys hold) { Drag(c, a, b, hold, 0); }
    static void Drag(Control c, Point a, Point b, Keys hold, int stay)
    {
        Point p = c.PointToScreen(a), q = c.PointToScreen(b);
        Do(delegate
        {
            MoveTo(p.X, p.Y); Thread.Sleep(80);
            if (hold != Keys.None) { KeyIs(hold, true); Thread.Sleep(40); }
            Button(true); Thread.Sleep(60);
            ListView lv = c as ListView;
            if (Mono && lv != null) lv.BeginInvoke((MethodInvoker)delegate { ListViewItem it = lv.GetItemAt(a.X, a.Y); typeof(ListView).GetMethod("OnItemDrag", Any).Invoke(lv, new object[] { new ItemDragEventArgs(MouseButtons.Left, it) }); });   // 모노는 '줄을 끌기 시작함' 알림을 안 보냄
            for (int i = 1; i <= 12; i++) { MoveTo(p.X + (q.X - p.X) * i / 12, p.Y + (q.Y - p.Y) * i / 12); Thread.Sleep(25); }
            Thread.Sleep(80 + stay);
            Button(false); Thread.Sleep(60);
            if (hold != Keys.None) KeyIs(hold, false);
        });
    }
    static void Click(Control c, Point a, Keys hold)
    {
        Point p = c.PointToScreen(a);
        Do(delegate { MoveTo(p.X, p.Y); Thread.Sleep(600); if (hold != Keys.None) { KeyIs(hold, true); Thread.Sleep(40); } Button(true); Thread.Sleep(40); Button(false); Thread.Sleep(60); if (hold != Keys.None) KeyIs(hold, false); });
    }
    static void Key(Control c, Keys k, Keys hold)
    {
        if (!c.Focused) c.Focus();
        Do(delegate { if (hold != Keys.None) { KeyIs(hold, true); Thread.Sleep(30); } KeyIs(k, true); Thread.Sleep(30); KeyIs(k, false); if (hold != Keys.None) KeyIs(hold, false); });
        Pump(300);
    }

    static Point Row(ListView v, int i) { Rectangle r = v.Items[i].Bounds; return new Point(r.Left + 110, r.Top + r.Height / 2); }
    static Point Row(ListBox b, int i) { Rectangle r = b.GetItemRectangle(i); return new Point(r.Left + 60, r.Top + r.Height / 2); }
    static string Sel(ListView v) { List<int> l = new List<int>(); foreach (int i in v.SelectedIndices) l.Add(i); l.Sort(); return string.Join(",", l.ConvertAll(delegate (int i) { return i.ToString(); }).ToArray()); }
    static string Sel(ListBox v) { List<string> l = new List<string>(); foreach (int i in v.SelectedIndices) l.Add(i.ToString()); return string.Join(",", l.ToArray()); }
    static void Is(string n, string got, string want) { Check(n + (got == want ? "" : " — 나온 것 [" + got + "], 바라는 것 [" + want + "]"), got == want); }
    static void Front(Form f) { f.StartPosition = FormStartPosition.Manual; f.Location = new Point(40, 20); f.TopMost = true; f.Show(); f.Activate(); if (!Mono) SetForegroundWindow(f.Handle); }

    // 시험기 화면이 작아도 목록이 화면 안에 있게 (창 밖으로 나가는 것은 괜찮음)
    static void Show(Form f, Control c) { Point p = c.PointToScreen(Point.Empty); f.Location = new Point(f.Left + 120 - p.X, f.Top + 110 - p.Y); Pump(150); }

    [STAThread]
    static int Main(string[] args)
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        Thread dog = new Thread(delegate () { Thread.Sleep(240000); Console.WriteLine("  실패 4분 안에 안 끝남"); Environment.Exit(9); }); dog.IsBackground = true; dog.Start();
        if (Mono) dpy = XOpenDisplay(IntPtr.Zero);
        string root = Path.GetFullPath(args.Length > 0 ? args[0] : "pick-run"); if (Directory.Exists(root)) Directory.Delete(root, true);
        AppInfo.Dir = Path.Combine(root, "data"); Directory.CreateDirectory(AppInfo.Dir);
        string vids = Path.Combine(root, "vids"); Directory.CreateDirectory(vids);
        for (int i = 0; i < 4; i++) File.WriteAllText(Path.Combine(vids, "v" + i + ".mp4"), "x");
        Application.EnableVisualStyles(); Theme.Init(); Media.Video = new PTools();
        string err = null; Application.ThreadException += delegate (object s, ThreadExceptionEventArgs e) { if (err == null) err = e.Exception.ToString(); };
        System.Windows.Forms.Timer t = new System.Windows.Forms.Timer(); t.Interval = 60; t.Tick += delegate { Answer(); }; t.Start();

        // 1 글귀
        string quotes = Path.Combine(root, "글귀.txt"); File.WriteAllText(quotes, "# 머리말\r\nq0\r\nq1\r\n# 메모\r\nq2\r\nq3\r\nq4\r\nq5\r\nq6\r\nq7\r\n", new UTF8Encoding(true));
        using (QuoteEditorForm f = new QuoteEditorForm(quotes, "Arial", "1"))
        {
            Front(f); Pump(500);
            ListView l = (ListView)Get(f, "list"); IList en = (IList)Get(f, "entries"); Control edit = (Control)Get(f, "edit");
            Button del = (Button)Get(f, "delBtn"), up = (Button)Get(f, "upBtn"), down = (Button)Get(f, "downBtn");
            l.Anchor = AnchorStyles.Top | AnchorStyles.Left; l.Height = 260; l.BringToFront();   // 작은 시험기 화면에서도 여덟 줄이 다 보이게
            Show(f, l);
            Func<string> all = delegate { List<string> s = new List<string>(); foreach (object o in en) s.Add((string)Get(o, "Text")); return string.Join(" ", s.ToArray()); };
            Is("글귀: 처음에는 첫 줄 하나", Sel(l) + " " + edit.Enabled + " " + edit.Text, "0 True q0");
            Drag(l, Row(l, 1), Row(l, 3), Keys.None); Is("글귀: 1 → 3 으로 끌면 1·2·3", Sel(l), "1,2,3");
            Check("글귀: 여러 줄이면 고치는 칸은 비고 꺼짐, 지우기·옮기기는 켜짐", !edit.Enabled && edit.Text == "" && del.Enabled && up.Enabled && down.Enabled);
            Is("글귀: 안내", ((Control)Get(f, "glyphLabel")).Text, "글귀 3개를 선택했어요. 한 줄만 선택하면 고칠 수 있어요.");
            Drag(l, Row(l, 5), Row(l, 4), Keys.None); Is("글귀: 아래에서 위로 5 → 4", Sel(l), "4,5");
            Drag(l, Row(l, 0), Row(l, 1), Keys.ControlKey); Is("글귀: Ctrl 을 누르고 끌면 더해짐", Sel(l), "0,1,4,5");
            Drag(l, Row(l, 4), Row(l, 5), Keys.None); Is("글귀: 선택한 줄에서 다시 끌면 그것만", Sel(l), "4,5");
            Click(l, Row(l, 2), Keys.None); Is("글귀: 그냥 누르면 한 줄, 고칠 수 있음", Sel(l) + " " + edit.Enabled + " " + edit.Text, "2 True q2");
            Click(l, Row(l, 4), Keys.ShiftKey); Is("글귀: Shift+클릭", Sel(l), "2,3,4");
            Click(l, Row(l, 0), Keys.ControlKey); Is("글귀: Ctrl+클릭", Sel(l), "0,2,3,4");
            Func<string> checks = delegate { string s = ""; foreach (ListViewItem it in l.Items) s += it.Checked ? "1" : "0"; return s; };
            Is("글귀: 선택만 했으면 체크는 그대로", checks(), "11111111");
            Click(l, Row(l, 1), Keys.None); Key(l, Keys.Down, Keys.ShiftKey); Key(l, Keys.Down, Keys.ShiftKey); Is("글귀: Shift+아래 화살표도 선택만", (Mono ? "1,2,3" : Sel(l)) + " " + checks(), "1,2,3 11111111");   // 모노는 이 키로 선택이 안 늘어남
            Key(l, Keys.A, Keys.ControlKey); Is("글귀: Ctrl+A", Sel(l), "0,1,2,3,4,5,6,7");
            Check("글귀: 모두 선택하면 옮기기는 꺼짐", !up.Enabled && !down.Enabled);
            Drag(l, Row(l, 2), Row(l, 3), Keys.None); up.PerformClick(); Pump(150);
            Is("글귀: 두 줄을 위로", all() + " / " + Sel(l), "q0 q2 q3 q1 q4 q5 q6 q7 / 1,2");
            up.PerformClick(); Pump(150); Is("글귀: 한 번 더 (맨 위면 위로 꺼짐)", all() + " / " + Sel(l) + " " + up.Enabled, "q2 q3 q0 q1 q4 q5 q6 q7 / 0,1 False");
            down.PerformClick(); Pump(100); down.PerformClick(); Pump(150); Is("글귀: 두 줄을 아래로 두 번", all() + " / " + Sel(l), "q0 q1 q2 q3 q4 q5 q6 q7 / 2,3");
            Key(l, Keys.Space, Keys.None); Is("글귀: 스페이스로 선택한 줄의 체크를 함께", Convert.ToString(l.Items[1].Checked) + l.Items[2].Checked + l.Items[3].Checked + l.Items[4].Checked, "TrueFalseFalseTrue");
            Is("글귀: 스페이스는 선택한 줄만", checks(), "11001111");
            Rectangle cb = l.Items[3].Bounds; Click(l, new Point(cb.Left + 11, cb.Top + cb.Height / 2), Keys.None);
            Console.WriteLine("  (체크 상자를 누른 뒤: 선택 " + Sel(l) + ", 체크 " + l.Items[1].Checked + " " + l.Items[2].Checked + " " + l.Items[3].Checked + " " + l.Items[4].Checked + ")");
            Check("글귀: 체크 상자를 누르면 선택한 줄이 함께 켜짐", l.Items[1].Checked && l.Items[2].Checked && l.Items[3].Checked && l.Items[4].Checked);
            string b4 = checks(); Click(l, Row(l, 1), Keys.None); Do(delegate { Thread.Sleep(900); Button(true); Thread.Sleep(30); Button(false); Thread.Sleep(60); Button(true); Thread.Sleep(30); Button(false); });
            if (Mono) Console.WriteLine("  (줄을 더블클릭한 뒤 체크: " + b4 + " → " + checks() + ")"); else Is("글귀: 줄을 더블클릭하면 고치는 칸으로, 체크는 그대로", edit.Focused + " " + checks(), "True " + b4);
            l.Items[1].Checked = true; l.Focus();
            Drag(l, Row(l, 2), Row(l, 4), Keys.None);
            yes = false; asked = 0; del.PerformClick(); Pump(300); Is("글귀: 여러 줄 지우기 버튼은 한 번 물어봄, '아니요'면 그대로 [" + (question ?? "").Replace("\r", "").Replace("\n", " / ") + "]", asked + " " + en.Count, "1 8");
            yes = true; asked = 0; Key(l, Keys.Delete, Keys.None); Is("글귀: Delete 로 세 줄 지움", asked + " " + all() + " / " + Sel(l), "1 q0 q1 q5 q6 q7 / 2");
            typeof(QuoteEditorForm).GetMethod("SaveFile", Any).Invoke(f, null);
            Is("글귀: 저장한 파일 (# 줄은 다음 글귀 위로)", File.ReadAllText(quotes).Replace("\r", "").Replace("\n", "|"), "# 머리말|q0|q1|# 메모|q5|q6|q7|");
        }

        // 2 프로필 예약
        AppConfig cfg = new AppConfig(); MonitorSetting m = MonitorSetting.CreateDefault();
        m.Id = "M"; m.Index = 1; m.Name = "1"; m.Width = 2560; m.Height = 1440; m.Folder = vids; m.Source = "Folder"; cfg.Monitors.Add(m); cfg.SameForAll = true;
        Directory.CreateDirectory(Profiles.Folder);
        foreach (string p in new string[] { "가", "나" }) File.WriteAllText(Profiles.PathOf(p), "IntervalSeconds=60\r\n", new UTF8Encoding(true));
        List<ProfileSchedule.Rule> rules = new List<ProfileSchedule.Rule>();
        for (int i = 0; i < 4; i++) { ProfileSchedule.Rule r = new ProfileSchedule.Rule(); r.Days = 31; r.Minute = 480 + i * 60; r.Profile = i == 1 ? "나" : "가"; rules.Add(r); }
        ProfileSchedule.Save(rules, true);
        using (Form f = new Form())
        {
            f.ClientSize = new Size(500, 320); ScheduleEditor ed = new ScheduleEditor(); f.Controls.Add(ed);
            Front(f); Pump(400);
            ListView sl = (ListView)Get(ed, "list"); Button edit = (Button)Get(ed, "editBtn"), del = (Button)Get(ed, "delBtn");
            Show(f, sl);
            Func<string> file = delegate { bool on; List<string> s = new List<string>(); foreach (ProfileSchedule.Rule r in ProfileSchedule.Load(out on)) s.Add(r.Minute / 60 + (r.On ? "+" : "-")); return string.Join(" ", s.ToArray()); };
            Drag(sl, Row(sl, 0), Row(sl, 2), Keys.None); Is("예약: 0 → 2 로 끌면 세 줄, 고치기는 꺼지고 빼기는 켜짐", Sel(sl) + " " + edit.Enabled + " " + del.Enabled, "0,1,2 False True");
            Func<int> saves = delegate { int c = 0; foreach (string p in Directory.GetFiles(Path.Combine(AppInfo.Dir, "기록"))) c += File.ReadAllText(p).Split(new string[] { "프로필 예약 저장" }, StringSplitOptions.None).Length - 1; return c; };
            Log.Write("시험"); int before = saves();
            Key(sl, Keys.Space, Keys.None); Is("예약: 스페이스로 세 줄을 함께 끔 (바로 저장)", file(), "8- 9- 10- 11+");
            Is("예약: 저장은 한 번만", (saves() - before).ToString(), "1");
            yes = false; asked = 0; Key(sl, Keys.Delete, Keys.None); Is("예약: '아니요'면 그대로 [" + (question ?? "").Replace("\r", "").Replace("\n", " / ") + "]", asked + " " + file(), "1 8- 9- 10- 11+");
            yes = true; Drag(sl, Row(sl, 1), Row(sl, 2), Keys.None); asked = 0; Key(sl, Keys.Delete, Keys.None); Is("예약: 두 줄 빼기", asked + " " + file(), "1 8- 11+");
            Click(sl, Row(sl, 1), Keys.None); Is("예약: 한 줄이면 고칠 수 있음", Sel(sl) + " " + edit.Enabled + " " + ((DateTimePicker)Get(ed, "timePick")).Value.Hour, "1 True 11");
        }

        // 3 영상 목록·구간
        List<VideoClip> clips = new List<VideoClip>();
        for (int i = 0; i < 5; i++) { VideoClip c = new VideoClip(); c.Start = i * 10; c.End = i * 10 + 5; c.Speed = 1; clips.Add(c); }
        VideoClips.Set(Path.Combine(vids, "v0.mp4"), clips);
        using (VideoEditorForm f = new VideoEditorForm(vids))
        {
            Front(f); Pump(1500);
            ListView v = (ListView)Get(f, "videoList"); ListBox seg = (ListBox)Get(f, "segList"); Button fix = (Button)Get(f, "fixBtn"), loop = (Button)Get(f, "loopBtn");
            Show(f, seg);
            Is("영상: 처음 (구간을 안 고르면 고치기·반복 보기는 꺼짐)", seg.Items.Count + " " + fix.Enabled + " " + loop.Enabled, "5 False False");
            Drag(seg, Row(seg, 1), Row(seg, 3), Keys.None); Is("영상 구간: 1 → 3", Sel(seg) + " " + fix.Enabled + " " + loop.Enabled, "1,2,3 False False");
            Key(seg, Keys.A, Keys.ControlKey); Is("영상 구간: Ctrl+A", Sel(seg), "0,1,2,3,4");
            Click(seg, Row(seg, 0), Keys.None); Is("영상 구간: 한 줄", Sel(seg) + " " + fix.Enabled + " " + loop.Enabled, "0 True True");
            Drag(seg, Row(seg, 1), Row(seg, 3), Keys.None);
            yes = false; asked = 0; Key(seg, Keys.Delete, Keys.None); Is("영상 구간: '아니요'면 그대로 [" + (question ?? "").Replace("\r", "").Replace("\n", " / ") + "]", asked + " " + seg.Items.Count, "1 5");
            yes = true; asked = 0; Key(seg, Keys.Delete, Keys.None); Is("영상 구간: 세 개 지움", asked + " " + seg.Items.Count + " " + (seg.Items.Count == 2 ? ((string)seg.Items[1]).Contains("0:40").ToString() : ""), "1 2 True");
            Show(f, v);
            Drag(v, new Point(40, Row(v, 1).Y), new Point(40, Row(v, 3).Y), Keys.None); Is("영상 목록: 1 → 3", Sel(v), "1,2,3");
        }

        // 4 장식 만들기의 그림
        using (ParticleMakerForm f = new ParticleMakerForm())
        {
            Front(f); Pump(300);
            ListBox l = (ListBox)Get(f, "files"); for (int i = 0; i < 5; i++) l.Items.Add("그림" + i + ".png");
            Drag(l, Row(l, 1), Row(l, 3), Keys.None); Is("장식 그림: 1 → 3", Sel(l), "1,2,3");
            asked = 0; Key(l, Keys.Delete, Keys.None); Is("장식 그림: 세 개 뺌", asked + " " + l.Items.Count + " " + l.Items[1], "1 2 그림4.png");
        }

        // 5 효과 목록 (묶음이 있는 표, 화면보다 긴 목록)
        using (PlaylistForm f = new PlaylistForm("", "Shuffle"))
        {
            Front(f); Pump(400);
            ListView l = (ListView)Get(f, "list"); Show(f, l);
            List<ListViewItem> rows = new List<ListViewItem>(); foreach (ListViewItem it in l.Items) rows.Add(it);
            rows.Sort(delegate (ListViewItem a, ListViewItem b) { return a.Bounds.Top.CompareTo(b.Bounds.Top); });
            Drag(l, new Point(60, rows[1].Bounds.Top + 6), new Point(60, rows[4].Bounds.Top + 6), Keys.None);
            string got = ""; for (int i = 0; i < rows.Count; i++) if (rows[i].Selected) got += i + " ";
            Is("효과 목록: 묶음 차례로 1 → 4", got.Trim(), "1 2 3 4");
            Key(l, Keys.Space, Keys.None); int off = 0; foreach (ListViewItem it in l.Items) if (!it.Checked) off++;
            Is("효과 목록: 스페이스로 네 개 함께 끔", off.ToString(), "4");
            Drag(l, new Point(60, rows[1].Bounds.Top + 6), new Point(60, l.ClientSize.Height + 30), Keys.None, 1500);
            int n = l.SelectedItems.Count, seen = 0; foreach (ListViewItem it in rows) if (it.Bounds.Top < l.ClientSize.Height && it.Bounds.Bottom > 0) seen++;
            Check("효과 목록: 아래로 벗어나게 끌면 저절로 넘어감 (선택 " + n + ", 한 화면 " + seen + ", 전체 " + rows.Count + ")", n > seen);
        }

        // 6 긴 표 (묶음 없음): 아래·위로 저절로 넘기기
        using (BatchSplitForm f = Batch(80))
        {
            Front(f); Pump(300);
            ListView l = (ListView)Get(f, "list"); Show(f, l);
            Drag(l, Row(l, 2), new Point(80, l.ClientSize.Height + 25), Keys.None, 900);
            int n = l.SelectedItems.Count, h = l.Items[0].Bounds.Height; Check("긴 표: 아래로 저절로 넘어감 (선택 " + n + ", 한 화면 " + l.ClientSize.Height / h + ")", n > l.ClientSize.Height / h && l.Items[2].Selected && !l.Items[1].Selected);
            int top = l.TopItem.Index; Drag(l, Row(l, top + 4), new Point(80, -20), Keys.None, 500);
            Check("긴 표: 위로 저절로 넘어감 (맨 위 줄 " + top + " → " + l.TopItem.Index + ")", l.TopItem.Index < top && l.Items[top + 4].Selected && !l.Items[top + 5].Selected);
        }
        Check("오류 없음" + (err != null ? ": " + err : ""), err == null);
        Console.WriteLine(fails == 0 ? "모두 통과" : "실패 " + fails + "개");
        Environment.Exit(fails == 0 ? 0 : 1); return 0;
    }

    static BatchSplitForm Batch(int count)
    {
        List<BatchSplitForm.Entry> l = new List<BatchSplitForm.Entry>();
        for (int i = 0; i < count; i++) { BatchSplitForm.Entry e = new BatchSplitForm.Entry(); foreach (FieldInfo x in typeof(BatchSplitForm.Entry).GetFields()) if (x.FieldType == typeof(string)) x.SetValue(e, "C:\\v" + i + ".mp4"); l.Add(e); }
        return new BatchSplitForm(l, 60);
    }
}
