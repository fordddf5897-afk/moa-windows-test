using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;

namespace WallpaperChanger
{

    // ------------------------------------------------------------------
    // 작업 표시줄 알림 영역 아이콘 + 타이머 + 단축키
    // ------------------------------------------------------------------
    class HotkeyWindow : NativeWindow, IDisposable
    {
        [DllImport("user32.dll")]
        static extern bool RegisterHotKey(IntPtr hWnd, int id, uint modifiers, uint vk);

        [DllImport("user32.dll")]
        static extern bool UnregisterHotKey(IntPtr hWnd, int id);

        const int WM_HOTKEY = 0x0312;
        public event EventHandler Pressed;
        public readonly bool Registered;

        public HotkeyWindow(uint modifiers, Keys key)
        {
            CreateParams cp = new CreateParams();
            cp.Parent = new IntPtr(-3);   // HWND_MESSAGE: 화면에 안 보이는 메시지 전용 창
            CreateHandle(cp);
            try { Registered = RegisterHotKey(Handle, 1, modifiers | 0x4000 /* MOD_NOREPEAT */, (uint)key); }
            catch (Exception) { Registered = false; }
        }

        protected override void WndProc(ref Message m)
        {
            if (m.Msg == WM_HOTKEY && Pressed != null) Pressed(this, EventArgs.Empty);
            base.WndProc(ref m);
        }

        public void Dispose()
        {
            try { if (Registered) UnregisterHotKey(Handle, 1); } catch (Exception) { }
            DestroyHandle();
        }
    }

    public partial class TrayApp : ApplicationContext
    {
        public Func<DateTime?, ICollection<string>, bool> TickHandler;   // 별도 스레드에서 실행됨. 인자 = 정각 맞춤일 때 화면을 바꿀 시각 (아니면 null), 바꿀 모니터 id (null = 모두)
        public Func<string[]> MonitorIdsHandler;   // 6.9.3: 지금 연결된 모니터 id (번호 순서)
        public Func<List<KeyValuePair<string, int>>> MonitorIntervalsHandler;   // 6.9.0: (모니터 id, 간격 초) 모니터 번호 순서
        public Func<bool> AlignHandler;      // 정각에 맞춰 바꾸기 켬?
        public Func<int> LeadMsHandler;      // 정각 몇 ms 전에 준비를 시작할지
        public Func<bool> NextHandler;       // 별도 스레드에서 실행됨
        public Func<int, bool> MonitorHandler;   // 그 모니터만 바꿈 (별도 스레드)
        public Action SettingsHandler;
        public Func<int> IntervalHandler;    // 초
        public Func<List<KeyValuePair<string, string[]>>> PicksHandler;   // 모니터 이름 → 지금 보이는 사진들 (모니터 번호 순서)
        public Func<List<Dictionary<string, object>>> MonitorStatusHandler;   // 상태 파일용 모니터 정보
        public Action AfterProfile;          // 프로필을 바꾼 뒤 (꾸미기 다시 반영 등)
        public Func<AppConfig> ConfigHandler;              // 6.11.0: 지금 설정 (설정 창에 넘기는 모양)
        public Func<AppConfig, string> SaveConfigHandler;  // 6.11.0: 설정 창의 [저장]과 같은 일. 답 = 알려 줄 말
        public Form ActiveSettings;

        const string Title = "바탕화면 자동 변경기";
        readonly NotifyIcon icon;
        readonly System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer();
        readonly System.Windows.Forms.Timer signalTimer = new System.Windows.Forms.Timer();
        readonly EventWaitHandle openSignal, nextSignal, exitSignal;
        readonly ToolStripMenuItem pauseMenu, profileMenu, resumeItem, playerItem;
        readonly ToolStripSeparator playerSep;
        bool menuForPlayer;             // 6.9.0: 플레이어의 ⚙ 로 연 메뉴 ('플레이어 열기'는 숨김)
        readonly HotkeyWindow hotkey;   // 만들지 못하면 null (단축키만 빠지고 나머지는 동작)
        readonly Control invoker;       // 별도 스레드 작업이 끝나면 화면 쪽으로 돌아오는 통로
        bool busy;
        bool nextWanted;                // 6.9.9: 바꾸는 중에 '저장하고 지금 바꾸기'·프로필 바꾸기를 했음 → 끝나면 한 번 바꿈
        DateTime? pauseUntil;           // 사용자가 모든 모니터에 건 멈춤 (null = 아님, MaxValue = 다시 켤 때까지)
        bool dnd;                       //  그것이 방해 금지인지: 움직임까지 멈춤
        string profile = "";
        DateTime nextChange;
        DateTime? pendingStart;          // 다음 변경이 화면에 보일 정각 (정각 맞춤일 때)
        DateTime? busyStart;             // 지금 준비 중인 변경이 보일 정각
        // 6.9.0: 모니터마다 간격 (ChangeClock.cs)
        readonly Dictionary<string, DateTime> monDue = new Dictionary<string, DateTime>(StringComparer.OrdinalIgnoreCase);   // 정각 맞춤이 아닐 때 모니터마다 다음 시각
        List<ChangeClock.Slot> slots = new List<ChangeClock.Slot>();   // 마지막으로 정한 모니터마다 다음 시각 (플레이어·상태 파일)
        List<string> pendingIds;         // 다음 변경 때 바꿀 모니터 (null = 모두)
        int nextInterval = 1800;         // 다음 변경의 간격 (플레이어 막대)
        DateTime holdUntil = DateTime.MinValue;   // 켤 때 이어서 본 뒤 이 시각 전에는 저절로 안 바꿈
        bool holdLogged;
        bool firstWaiting;               // 6.10.1: 켠 뒤 첫 바꾸기(끄기 전 화면 이어서 보기)가 아직 안 옴
        readonly System.Windows.Forms.Timer textTimer = new System.Windows.Forms.Timer();   // 툴팁의 메모리 새로 고침·멈춤 끝 확인
        readonly ToolStripMenuItem memItem;

        // 6.10.0: 지금 모든 모니터를 멈춘 것 (없으면 null). 사용자가 건 것(pauseUntil·dnd)과 다른 프로그램이 건 것 중 보여 줄 하나
        MonitorHold.Entry Holding
        {
            get
            {
                MonitorHold.Entry other = MonitorHold.TopAll;
                if (pauseUntil == null) return other;
                MonitorHold.Entry mine = new MonitorHold.Entry { Id = MonitorHold.All, Owner = MonitorHold.Me, Until = pauseUntil.Value, Dnd = dnd };
                return MonitorHold.Stronger(other, mine) ? other : mine;
            }
        }
        bool paused { get { return Holding != null; } }
        bool quiet { get { MonitorHold.Entry e = Holding; return e != null && e.Dnd; } }

        public TrayApp(string openSignalName, string nextSignalName, string exitSignalName)
        {
            openSignal = new EventWaitHandle(false, EventResetMode.AutoReset, openSignalName);
            nextSignal = new EventWaitHandle(false, EventResetMode.AutoReset, nextSignalName);
            exitSignal = new EventWaitHandle(false, EventResetMode.AutoReset, exitSignalName);
            profile = Engine.GetText("Profile");

            invoker = new Control();
            IntPtr forceHandle = invoker.Handle;
            LogonTask.Mark("알림 준비");   // 6.7.10: 알림 아이콘 단계를 나눠 잼 (로그인 때 3.4초)

            ContextMenuStrip menu = new ContextMenuStrip();
            // 6.9.0: 플레이어와 겹치는 것(앞 화면으로·다음 사진으로·지금 사진의 ♥·다시 안 보기, 다시 켤 때까지 멈춤)은 뺌
            //  단축키 Ctrl+Alt+W·Q 는 그대로. 플레이어의 ⚙ 도 이 메뉴라 거기서는 '플레이어 열기'를 숨김
            playerItem = new ToolStripMenuItem("플레이어 열기 (아이콘 클릭)");
            playerItem.Click += delegate { ShowPlayer(); };
            playerSep = new ToolStripSeparator();

            pauseMenu = new ToolStripMenuItem("시간 정해 멈춤");
            pauseMenu.DropDownItems.Add("(불러오는 중)");
            resumeItem = new ToolStripMenuItem("모두 다시 시작", null, delegate { Resume(true); });

            profileMenu = new ToolStripMenuItem("프로필");
            profileMenu.DropDownItems.Add("(불러오는 중)");

            ToolStripMenuItem settingsItem = new ToolStripMenuItem("설정 열기...");
            settingsItem.Font = new Font(settingsItem.Font, FontStyle.Bold);
            settingsItem.Click += delegate { OpenSettings(); };
            ToolStripMenuItem logItem = new ToolStripMenuItem("기록 보기");
            logItem.Click += delegate { OpenLog(); };
            ToolStripMenuItem exitItem = new ToolStripMenuItem("종료");
            exitItem.Click += delegate { ExitThread(); };
            memItem = new ToolStripMenuItem("메모리");
            memItem.Enabled = false;   // 보기만
            menu.Opening += delegate
            {
                bool fromPlayer = menuForPlayer;
                menuForPlayer = false;
                playerItem.Visible = playerSep.Visible = !fromPlayer;
                memItem.Text = MemoryLine();
                FillPauseMenu();
                FillProfileMenu();
                SetSubmenuDirection(menu.Items);
            };
            menu.Items.AddRange(new ToolStripItem[] { playerItem, playerSep, pauseMenu, profileMenu, new ToolStripSeparator(), settingsItem, logItem,
                                                      new ToolStripSeparator(), memItem, new ToolStripSeparator(), exitItem });
            LogonTask.Mark("메뉴");

            icon = new NotifyIcon();
            icon.Icon = AppIcon.CreateIcon(32);
            icon.ContextMenuStrip = menu;
            icon.DoubleClick += delegate { PlayerDoubleClick(); };   // 6.8.1: 설정 창 + 플레이어 (TrayAppPlayer.cs)
            icon.MouseClick += delegate (object s2, MouseEventArgs e2) { if (e2.Button == MouseButtons.Left) PlayerClick(); };
            icon.MouseMove += delegate { WarmPlayer(); };
            icon.Visible = true;
            UpdateText();
            LogonTask.Mark("아이콘 표시");

            try
            {
                hotkey = new HotkeyWindow(0x0001 /* Alt */ | 0x0002 /* Ctrl */, Keys.W);
                hotkey.Pressed += delegate { DoNext(); };
            }
            catch (Exception ex) { hotkey = null; WriteLog("단축키 창을 만들지 못했어요: " + ex.Message); }
            if (hotkey == null || !hotkey.Registered)
                WriteLog("Ctrl+Alt+W 단축키를 등록하지 못했어요. 다른 프로그램이 이미 쓰고 있을 수 있어요.");
            SetupPrevHotkey();
            SetupOrders();         // 6.10.0: 다른 프로그램의 주문 (TrayAppOrders.cs)
            SetupDisplayWatch();   // 6.8.1: 모니터를 다시 켜면 바로 이어서 움직이게 (TrayAppDisplay.cs)
            LogonTask.Mark("단축키");

            timer.Tick += OnTick;
            textTimer.Interval = 5000;
            textTimer.Tick += delegate
            {
                if (pauseUntil != null && pauseUntil.Value != DateTime.MaxValue && DateTime.Now >= pauseUntil.Value) Resume(false);
                CatchUp();
                ReleaseGone();     // 6.10.0: 연결이 끊긴 프로그램이 건 멈춤 (TrayAppOrders.cs)
                ExpireHolds();
                CheckSchedule();   // 6.8.0: 프로필 예약
                CpuMeter.Sample();
                UpdateText();
            };
            textTimer.Start();
            signalTimer.Interval = 400;
            signalTimer.Tick += delegate
            {
                try
                {
                    if (exitSignal.WaitOne(0)) { signalTimer.Stop(); ExitThread(); return; }
                    if (openSignal.WaitOne(0)) OpenSettings();
                    if (nextSignal.WaitOne(0)) DoNext();
                }
                catch (ObjectDisposedException) { signalTimer.Stop(); }   // 끝나는 중 (신호를 이미 정리함)
            };
            signalTimer.Start();
        }

        static string MinutesText(int m)
        {
            return m <= 0 ? "다시 켤 때까지" : m % 60 == 0 ? (m / 60) + "시간" : m < 60 ? m + "분" : (m / 60) + "시간 " + (m % 60) + "분";
        }

        string UntilText()
        {
            if (pauseUntil == null) return "";
            return pauseUntil.Value == DateTime.MaxValue ? "(다시 켤 때까지)" : "(" + Quiet.Clock(pauseUntil.Value) + "까지)";
        }

        // firstDelayMs 뒤에 첫 변경
        public void Start(int firstDelayMs)
        {
            firstWaiting = true;
            timer.Interval = Math.Max(1, firstDelayMs);
            nextChange = DateTime.Now.AddMilliseconds(firstDelayMs);
            timer.Start();
            UpdateText();
            WriteStatusSoon();
        }

        public void OpenSettingsSoon()
        {
            System.Windows.Forms.Timer once = new System.Windows.Forms.Timer();
            once.Interval = 300;
            once.Tick += delegate { once.Stop(); once.Dispose(); OpenSettings(); };
            once.Start();
        }

        public void ShowTip(string text)
        {
            try { icon.ShowBalloonTip(6000, Title, text, ToolTipIcon.Info); } catch (Exception) { }
        }

        public void Reschedule()
        {
            timer.Stop();
            ScheduleNext(true);
            WriteStatusSoon();   // 6.10.1: 간격을 고쳐 저장한 것·프로필이 바뀐 것도 바로 알려 줌 (예전엔 다음 바꾸기까지 옛 시각이 남았음)
        }

        // ---------------- 멈춤·방해 금지 ----------------
        // minutes <= 0 이면 다시 켤 때까지. dndMode = 움직이는 바탕·꾸미기도 멈춤
        public void Pause(int minutes, bool dndMode)
        {
            pauseUntil = minutes > 0 ? DateTime.Now.AddMinutes(minutes) : DateTime.MaxValue;
            dnd = dndMode;
            WriteLog((dnd ? "방해 금지" : "사진 바꾸기 멈춤") + " " + MinutesText(minutes));
            HoldStarted();
        }

        // 모든 모니터를 멈춘 뒤 (사용자든 다른 프로그램이든)
        void HoldStarted()
        {
            Quiet.Hold = quiet;
            timer.Stop();
            pendingStart = null;
            nextWanted = false;
            UpdateText();
            WriteStatusSoon();
        }

        public void Resume(bool byUser)
        {
            bool was = pauseUntil != null;
            pauseUntil = null;
            dnd = false;
            // 6.9.9: 모든 모니터의 멈춤 시간이 끝난 것이면 모니터 하나만 따로 멈춰 둔 것은 그대로 (그 모니터의 시간이 끝나거나 직접 풀 때까지)
            //  6.10.0: 사용자가 풀면 다른 프로그램이 건 것까지 모두
            bool monWas = byUser && MonitorHold.ClearAll();
            Quiet.Hold = quiet;
            if (was || monWas) WriteLog(byUser ? "다시 시작" : "멈춤 시간이 끝나 다시 시작" + StillHeld(Holding));
            Reschedule();
            WriteStatusSoon();
        }

        // 6.9.3: 멈춤은 모니터 id 로 기억하고, 보여 주는 번호는 그때그때 지금 번호로
        string[] MonitorIds()
        {
            try { return MonitorIdsHandler != null ? MonitorIdsHandler() : new string[0]; } catch (Exception) { return new string[0]; }
        }

        // 번호 → id (없는 번호면 null)
        string IdOf(int monitor)
        {
            string[] ids = MonitorIds();
            return monitor >= 1 && monitor <= ids.Length ? ids[monitor - 1] : null;
        }

        string NameOf(string id)
        {
            int i = Array.FindIndex(MonitorIds(), x => string.Equals(x, id, StringComparison.OrdinalIgnoreCase));
            return i >= 0 ? (i + 1) + "번 모니터" : "꺼진 모니터";
        }

        // id → 지금 번호 (꺼져 있으면 0)
        int NumberOf(string id)
        {
            return id == null ? 0 : Array.FindIndex(MonitorIds(), x => string.Equals(x, id, StringComparison.OrdinalIgnoreCase)) + 1;
        }

        // 멈춘 모니터의 지금 번호들 (꺼져 있는 모니터는 빠짐)
        int[] HeldNumbers()
        {
            List<int> l = new List<int>();
            if (MonitorHold.Held().Length == 0) return l.ToArray();
            string[] ids = MonitorIds();
            for (int i = 0; i < ids.Length; i++) if (MonitorHold.PhotoHeld(ids[i])) l.Add(i + 1);
            return l.ToArray();
        }

        // 모니터 하나만 멈춤·방해 금지 (minutes <= 0 이면 다시 켤 때까지). 없는 번호면 false
        public bool PauseMonitor(int monitor, int minutes, bool dndMode)
        {
            string id = IdOf(monitor);
            if (id == null) return false;
            MonitorHold.Set(id, minutes, dndMode);
            WriteLog(monitor + "번 모니터만 " + (dndMode ? "방해 금지" : "사진 바꾸기 멈춤") + " " + MinutesText(minutes));
            UpdateText();
            WriteStatusSoon();
            return true;
        }

        public void ResumeMonitor(int monitor, bool byUser)
        {
            string id = IdOf(monitor);
            if (id != null && MonitorHold.Clear(id)) WriteLog(monitor + "번 모니터 " + (byUser ? "다시 시작" : "멈춤 시간이 끝나 다시 시작"));
            UpdateText();
            WriteStatusSoon();
        }

        // 멈춤 ▸ 모든 모니터 / 1번 모니터 / 2번 모니터 ... / 모두 다시 시작
        void FillPauseMenu()
        {
            ClearItems(pauseMenu, resumeItem);
            int[] held = HeldNumbers();
            MonitorHold.Entry now = Holding;
            pauseMenu.Text = now != null ? (now.Dnd ? "방해 금지 중 " : "멈춤 중 ") + MonitorHold.When(now)
                           : held.Length > 0 ? "멈춤 (" + string.Join(", ", Array.ConvertAll(held, i => i + "번")) + " 모니터)" : "시간 정해 멈춤";
            ToolStripMenuItem all = new ToolStripMenuItem("모든 모니터" + (now != null ? "  — " + (now.Dnd ? "방해 금지 " : "멈춤 ") + MonitorHold.When(now) : ""));
            AddPauseItems(all, "모든 모니터", delegate (int m, bool d) { Pause(m, d); }, now != null, delegate { Resume(true); });
            pauseMenu.DropDownItems.Add(all);
            List<KeyValuePair<string, string[]>> picks = null;
            try { if (PicksHandler != null) picks = PicksHandler(); } catch (Exception) { }
            int count = picks != null ? picks.Count : 0;
            string[] ids = MonitorIds();
            if (count > 1)
            {
                pauseMenu.DropDownItems.Add(new ToolStripSeparator());
                for (int i = 1; i <= count; i++)
                {
                    int mon = i;
                    string state = mon <= ids.Length ? MonitorHold.Describe(ids[mon - 1]) : "";
                    ToolStripMenuItem one = new ToolStripMenuItem(mon + "번 모니터만" + (state.Length > 0 ? "  — " + state : ""));
                    string id = mon <= ids.Length ? ids[mon - 1] : null;   // 6.9.5: 시간을 정하는 사이에 번호가 바뀌어도 그 모니터에
                    AddPauseItems(one, mon + "번 모니터만", delegate (int m, bool d)
                    {
                        if (!PauseMonitor(NumberOf(id), m, d)) WriteLog(mon + "번 모니터가 꺼져 있어서 멈추지 못했어요");
                    }, state.Length > 0, delegate { ResumeMonitor(mon, true); });
                    pauseMenu.DropDownItems.Add(one);
                }
            }
            pauseMenu.DropDownItems.Add(new ToolStripSeparator());
            resumeItem.Enabled = now != null || MonitorHold.Held().Length > 0;   // 꺼 둔 모니터의 멈춤도 풀 수 있게
            pauseMenu.DropDownItems.Add(resumeItem);
        }

        // 6.9.3: 메뉴를 다시 채울 때 옛 항목을 정리함 (keep 은 계속 쓰는 항목)
        static void ClearItems(ToolStripMenuItem menu, ToolStripItem keep)
        {
            ToolStripItem[] old = new ToolStripItem[menu.DropDownItems.Count];
            menu.DropDownItems.CopyTo(old, 0);
            menu.DropDownItems.Clear();
            foreach (ToolStripItem it in old) if (it != keep) it.Dispose();
        }

        // 알림 영역은 주 모니터 오른쪽 아래라, 하위 메뉴가 오른쪽으로 열리면 옆 모니터로 넘어감 → 마우스가 화면 오른쪽 가까이면 왼쪽으로 열기
        static void SetSubmenuDirection(ToolStripItemCollection items)
        {
            ToolStripDropDownDirection dir = ToolStripDropDownDirection.Default;
            try
            {
                Point p = Cursor.Position;
                Rectangle wa = Screen.FromPoint(p).WorkingArea;
                if (wa.Right - p.X < 700) dir = ToolStripDropDownDirection.Left;
            }
            catch (Exception) { }
            SetDirection(items, dir);
        }

        static void SetDirection(ToolStripItemCollection items, ToolStripDropDownDirection dir)
        {
            foreach (ToolStripItem it in items)
            {
                ToolStripMenuItem mi = it as ToolStripMenuItem;
                if (mi == null || !mi.HasDropDownItems) continue;
                mi.DropDownDirection = dir;
                SetDirection(mi.DropDownItems, dir);
            }
        }

        void AddPauseItems(ToolStripMenuItem parent, string who, Action<int, bool> pause, bool isHeld, Action resume)
        {
            ToolStripMenuItem pHead = new ToolStripMenuItem("사진 바꾸기만 멈춤"); pHead.Enabled = false;
            parent.DropDownItems.Add(pHead);
            AddPauseTimes(parent, who + " · 사진 바꾸기만 멈춤", delegate (int m) { pause(m, false); });
            parent.DropDownItems.Add(new ToolStripSeparator());
            ToolStripMenuItem dHead = new ToolStripMenuItem("방해 금지 (움직이는 바탕·꾸미기도 멈춤)"); dHead.Enabled = false;
            parent.DropDownItems.Add(dHead);
            AddPauseTimes(parent, who + " · 방해 금지", delegate (int m) { pause(m, true); });
            parent.DropDownItems.Add(new ToolStripSeparator());
            ToolStripMenuItem r = new ToolStripMenuItem("다시 시작", null, delegate { resume(); });
            r.Enabled = isHeld;
            parent.DropDownItems.Add(r);
        }

        // 30분·1시간·3시간 · (지난번에 정한 시간) · 직접 정하기... (6.9.5). '다시 켤 때까지'는 플레이어 ⏯·모두 멈춤·방해 금지 (6.9.0)
        static readonly int[] PauseTimes = new int[] { 30, 60, 180 };
        void AddPauseTimes(ToolStripMenuItem parent, string what, Action<int> pause)
        {
            foreach (int min in PauseTimes)
            {
                int m = min;
                parent.DropDownItems.Add("    " + MinutesText(m), null, delegate { pause(m); });
            }
            int last = PauseTimeForm.Last;
            if (last > 0 && Array.IndexOf(PauseTimes, last) < 0) parent.DropDownItems.Add("    " + MinutesText(last) + " (지난번)", null, delegate { pause(last); });
            // 메뉴 처리가 끝난 뒤에 창을 띄움 (창이 떠 있는 동안 메뉴를 또 열면 이 항목은 버려지므로)
            parent.DropDownItems.Add("    직접 정하기...", null, delegate
            {
                invoker.BeginInvoke((MethodInvoker)delegate
                {
                    int m = PauseTimeForm.Ask(what);
                    if (m > 0) pause(m);
                });
            });
        }

        // ---------------- 프로필 메뉴 · 기록 ----------------
        // 6.9.0: '지금 사진' 메뉴는 뺌 (♥·다시 안 보기·파일 위치 열기는 플레이어, 즐겨찾기·안 보기 목록은 설정 창 '일반')
        public void OpenLog()
        {
            try { string p = AppInfo.LogPath; if (File.Exists(p)) Process.Start("notepad.exe", "\"" + p + "\""); } catch (Exception) { }
        }

        void HidePhoto(string item, int monitorNo)
        {
            if (PhotoPrefs.Hide(item)) WriteLog("다시 안 보기: " + item);
            if (busy || MonitorHandler == null) return;
            Func<int, bool> h = MonitorHandler;
            RunInBackground(delegate { return h(monitorNo); }, delegate (bool ok) { UpdateText(); WriteStatusSoon(); });
        }

        void FillProfileMenu()
        {
            ClearItems(profileMenu, null);
            List<string> names = Profiles.List();
            foreach (string n in names)
            {
                string name = n;
                ToolStripMenuItem it = new ToolStripMenuItem(name.Replace("&", "&&"), null, delegate { ApplyProfile(name); });   // & 는 두 번 써야 보임 (6.9.9)
                it.Checked = string.Equals(name, profile, StringComparison.OrdinalIgnoreCase);
                profileMenu.DropDownItems.Add(it);
            }
            if (names.Count == 0) { ToolStripMenuItem none = new ToolStripMenuItem("(저장한 프로필 없음)"); none.Enabled = false; profileMenu.DropDownItems.Add(none); }
            profileMenu.DropDownItems.Add(new ToolStripSeparator());
            // 6.8.3: 저장·이름 바꾸기·지우기·예약은 설정 창 '프로필' 탭에서 (여기는 빠르게 바꾸기만)
            profileMenu.DropDownItems.Add("프로필 관리 (설정 창)...", null, delegate { OpenProfileTab(); });
        }

        // 6.8.3: 설정 창 '프로필' 탭 열기
        public void OpenProfileTab()
        {
            SettingsForm open = ActiveSettings as SettingsForm;
            if (open != null && !open.IsDisposed) { open.ShowProfileTab(); OpenSettings(); return; }
            Engine.SetText("SettingsPage", "프로필");
            OpenSettings();
        }

        // 6.8.3: 설정 창에서 프로필을 저장·이름 바꾸기·지운 뒤 (알림 메뉴의 ✓·플레이어·상태 파일)
        public void RefreshProfile()
        {
            profile = Engine.GetText("Profile");
            WriteStatusSoon();
            Desk.Changed("settings");   // 6.11.0
        }

        // 프로필로 바꾸고 바로 새 설정으로 바꿈. 설정 창이 열려 있으면 하지 않음 (저장 안 한 내용이 덮어써질 수 있어서)
        public bool ApplyProfile(string name)
        {
            return ApplyProfile(name, true);
        }

        // changeNow = false: 프로필만 바꿔 두고 화면은 다음 변경 때 (예약이 멈춤 중에 돌 때)
        public bool ApplyProfile(string name, bool changeNow)
        {
            if (ActiveSettings != null && !ActiveSettings.IsDisposed)
            {
                ShowTip("설정 창을 닫은 뒤에 프로필을 바꿀 수 있어요.");
                return false;
            }
            string err;
            if (SwitchProfile(name, changeNow, out err)) return true;
            ShowTip("프로필을 바꾸지 못했어요: " + err);
            return false;
        }

        // 실제로 바꾸는 부분 (6.10.1: 예약은 못 바꾸면 5초마다 다시 해 보므로 풍선 없이). 못 바꾸면 false
        bool SwitchProfile(string name, bool changeNow, out string err)
        {
            if (!Profiles.Apply(name, out err)) return false;
            profile = Profiles.SafeName(name);
            Engine.SetText("Profile", profile);
            WriteLog("프로필 바꿈: " + profile);
            if (AfterProfile != null) RunAction(AfterProfile);
            WriteStatusSoon();
            Desk.Changed("settings");   // 6.11.0
            if (changeNow) NextNow();
            return true;
        }

        // ---------------- 바깥 명령 (파이프·명령줄) ----------------
        // 화면 스레드에서 실행. 답은 한 줄 JSON
        public string Command(string line)
        {
            string[] w = (line ?? "").Trim().Split(new char[] { ' ' }, StringSplitOptions.RemoveEmptyEntries);
            if (w.Length == 0) return ControlPipe.Reply(false, "명령이 비어 있어요. " + ControlPipe.HelpText);
            string cmd = w[0].ToLowerInvariant();
            int num;
            switch (cmd)
            {
                case "ping": return ControlPipe.Reply(true, "pong");
                case "help": return ControlPipe.Reply(true, ControlPipe.HelpText);
                case "next":
                case "prev":
                    {
                        if (busy) return ControlPipe.Reply(false, "지금 바꾸는 중이에요");
                        int mon = MonitorHold.TakeMonitor(ref w);
                        string bad = NoMonitor(mon);
                        if (bad != null) return bad;
                        if (cmd == "prev") DoPrev(mon);
                        else if (mon > 0) DoMonitor(mon);
                        else DoNext();
                        return ControlPipe.Reply(true, (cmd == "prev" ? "앞 화면으로" : "다음 화면으로") + (mon > 0 ? " (" + mon + "번 모니터)" : ""));
                    }
                case "player":
                    ShowPlayer();
                    return ControlPipe.Reply(true, "플레이어");
                case "pause":
                    {
                        int mon = MonitorHold.TakeMonitor(ref w), min;
                        string bad = NoMonitor(mon);
                        if (bad != null) return bad;
                        bad = Minutes(w.Length > 1 ? w[1] : "0", out min);
                        if (bad != null) return bad;
                        if (mon > 0) { PauseMonitor(mon, min, false); return ControlPipe.Reply(true, mon + "번 모니터 " + MonitorHold.Describe(IdOf(mon))); }
                        Pause(min, false);
                        return ControlPipe.Reply(true, "사진 바꾸기 멈춤 " + UntilText());
                    }
                case "dnd":
                    {
                        int mon = MonitorHold.TakeMonitor(ref w), min;
                        string bad = NoMonitor(mon);
                        if (bad != null) return bad;
                        string arg = w.Length > 1 ? w[1].ToLowerInvariant() : "on";
                        if (arg == "off")
                        {
                            if (mon > 0) { ResumeMonitor(mon, true); return ControlPipe.Reply(true, mon + "번 모니터 방해 금지 끔"); }
                            Resume(true); return ControlPipe.Reply(true, "방해 금지 끔");
                        }
                        bad = Minutes(arg == "on" ? (w.Length > 2 ? w[2] : "0") : arg, out min);
                        if (bad != null) return bad;
                        if (mon > 0) { PauseMonitor(mon, min, true); return ControlPipe.Reply(true, mon + "번 모니터 " + MonitorHold.Describe(IdOf(mon))); }
                        Pause(min, true);
                        return ControlPipe.Reply(true, "방해 금지 " + UntilText());
                    }
                case "resume":
                    {
                        int mon = MonitorHold.TakeMonitor(ref w);
                        string bad = NoMonitor(mon);
                        if (bad != null) return bad;
                        if (mon > 0) { ResumeMonitor(mon, true); return ControlPipe.Reply(true, mon + "번 모니터 다시 시작"); }
                        Resume(true);
                        return ControlPipe.Reply(true, "다시 시작");
                    }
                case "profiles":
                    {
                        Dictionary<string, object> d = new Dictionary<string, object>();
                        d["ok"] = true; d["profiles"] = Profiles.List(); d["current"] = profile;
                        return ControlPipe.Compact(d);
                    }
                case "profile":
                    if (w.Length < 2) return ControlPipe.Reply(false, "프로필 이름을 주세요");
                    {
                        string name = string.Join(" ", w, 1, w.Length - 1);
                        return ApplyProfile(name) ? ControlPipe.Reply(true, "프로필 바꿈: " + profile) : ControlPipe.Reply(false, "프로필을 바꾸지 못했어요");
                    }
                case "save-profile":
                    if (w.Length < 2) return ControlPipe.Reply(false, "프로필 이름을 주세요");
                    {
                        string name = string.Join(" ", w, 1, w.Length - 1), err;
                        if (!Profiles.Save(name, out err)) return ControlPipe.Reply(false, err);
                        profile = Profiles.SafeName(name); Engine.SetText("Profile", profile); WriteStatusSoon();
                        return ControlPipe.Reply(true, "프로필 저장: " + profile);
                    }
                case "favorite":
                case "hide":
                    {
                        int mon = w.Length > 1 && int.TryParse(w[1], out num) ? num : 1;
                        string[] photos = PhotosOn(mon);
                        if (photos.Length == 0) return ControlPipe.Reply(false, mon + "번 모니터 사진을 모르겠어요");
                        if (!(cmd == "favorite" ? MarkFavorite(photos, true) : MarkHidden(photos, mon))) return ControlPipe.Reply(false, "목록 파일을 저장하지 못했어요. 잠시 뒤에 다시 해 주세요");   // 6.9.7
                        return ControlPipe.Reply(true, (cmd == "favorite" ? "즐겨찾기: " : "다시 안 보기: ") + string.Join(", ", photos));
                    }
                case "status":
                    return ControlPipe.Compact(Status());
                case "open":
                    // 6.9.9: 답을 먼저 보냄 (설정 창은 닫을 때까지 돌아오지 않아서, 그동안 다른 명령도 모두 막혔음)
                    invoker.BeginInvoke((MethodInvoker)OpenSettings);
                    return ControlPipe.Reply(true, "설정 창");
                case "exit":
                    ExitThread();
                    return ControlPipe.Reply(true, "끝냄");
            }
            return ControlPipe.Reply(false, "모르는 명령이에요: " + cmd + " (" + ControlPipe.HelpText + ")");
        }

        // 그 모니터에 지금 나오는 사진들 (모르면 빈 배열)
        string[] PhotosOn(int mon)
        {
            List<KeyValuePair<string, string[]>> picks = PicksHandler != null ? PicksHandler() : null;
            return picks == null || mon < 1 || mon > picks.Count ? new string[0] : picks[mon - 1].Value;
        }

        // 저장했으면 true
        static bool MarkFavorite(string[] photos, bool on)
        {
            bool saved = true;
            foreach (string it in photos) saved &= PhotoPrefs.SetFavorite(it, on);
            return saved;
        }

        bool MarkHidden(string[] photos, int mon)
        {
            bool saved = true;
            foreach (string it in photos) saved &= PhotoPrefs.Hide(it);
            if (saved) HidePhoto(photos[0], mon);   // 바로 다음 사진으로
            return saved;
        }

        // 6.9.9: 명령에 적은 모니터 번호가 없는 번호면 안 된다고 답함 (예전엔 됐다고 답하거나, 잘못 쓰면 모든 모니터를 멈췄음). 괜찮으면 null
        string NoMonitor(int mon)
        {
            if (mon == 0 || (mon > 0 && IdOf(mon) != null)) return null;
            return ControlPipe.Reply(false, mon > 0 ? mon + "번 모니터가 없어요" : "모니터 번호를 1부터 써 주세요 (예: mon=2)");
        }

        // 멈출 시간(분): "30" / "30분". 0 이하면 다시 켤 때까지. 숫자가 아니면 안 된다는 답, 괜찮으면 null
        static string Minutes(string s, out int min)
        {
            if (s.EndsWith("분")) s = s.Substring(0, s.Length - 1);
            return int.TryParse(s, out min) ? null : ControlPipe.Reply(false, "멈출 시간을 분으로 써 주세요 (예: 30)");
        }

        // 파이프 스레드 → 화면 스레드
        public string CommandFromOtherThread(string line)
        {
            try { return (string)invoker.Invoke((Func<string>)delegate { return Command(line); }); }
            catch (Exception ex) { return ControlPipe.Reply(false, ex.Message); }
        }

        // 상태 (status.json · status 명령)
        public Dictionary<string, object> Status()
        {
            Dictionary<string, object> d = new Dictionary<string, object>();
            d["format"] = "wallpaper-status";
            d["version"] = 1;
            d["app"] = typeof(TrayApp).Assembly.GetName().Version.ToString(3);
            d["updated"] = DateTime.Now.ToString("yyyy-MM-dd'T'HH:mm:ss");
            MonitorHold.Entry now = Holding;
            d["paused"] = now != null;
            d["pausedUntil"] = now == null || now.Until == DateTime.MaxValue ? null : now.Until.ToString("yyyy-MM-dd'T'HH:mm:ss");
            d["dnd"] = now != null && now.Dnd;
            d["profile"] = profile;
            d["busy"] = busy;
            d["nextChange"] = !paused && timer.Enabled ? nextChange.ToString("yyyy-MM-dd'T'HH:mm:ss") : null;
            long mb = MemInfo.CurrentMB();
            d["memoryMB"] = mb >= 0 ? (object)mb : null;
            d["cpuPercent"] = CpuMeter.RecentPercent >= 0 ? (object)Math.Round(CpuMeter.RecentPercent, 1) : null;   // 최근 5초, PC 전체 대비
            d["monitors"] = MonitorsWithSchedule();   // 6.9.0: 모니터마다 nextChange · intervalSeconds
            d["pipe"] = "\\\\.\\pipe\\" + ControlPipe.Name;
            d["orders"] = "\\\\.\\pipe\\" + OrderDesk.PipeName;   // 6.10.0: JSON 주문을 받는 통로
            d["holds"] = HoldList();                          // 6.10.0: 누가 무엇을 멈췄는지
            return d;
        }

        System.Windows.Forms.Timer statusTimer;
        public void WriteStatusSoon()
        {
            if (statusTimer == null)
            {
                statusTimer = new System.Windows.Forms.Timer();
                statusTimer.Interval = 300;
                statusTimer.Tick += delegate { statusTimer.Stop(); try { StatusFile.Write(Status()); } catch (Exception) { } Desk.Changed("status"); };
            }
            statusTimer.Stop();
            statusTimer.Start();
        }

        Func<bool> queued;
        System.Windows.Forms.Timer quietTimer;

        // 바탕화면을 바꾸지 않는 짧은 일 (꾸미기 반영 등): 잠깐 뒤에, 다른 일이 도는 중이면 끝난 뒤에.
        //  그사이 바탕화면을 바꾸면(지금 바꾸기 등) 그때 같이 반영되므로 이 일은 버림
        public void RunQuietly(Func<bool> work)
        {
            queued = work;
            if (quietTimer == null)
            {
                quietTimer = new System.Windows.Forms.Timer();
                quietTimer.Interval = 500;
                quietTimer.Tick += delegate
                {
                    quietTimer.Stop();
                    if (queued == null) return;
                    if (busy) { quietTimer.Start(); return; }
                    Func<bool> q = queued;
                    queued = null;
                    RunInBackground(q, delegate (bool ok) { UpdateText(); });
                };
            }
            quietTimer.Stop();
            quietTimer.Start();
        }

        // 설정 창의 '저장하고 지금 바꾸기', 프로필 바꾸기
        //  6.9.9: 이미 바꾸는 중이면 그것이 끝난 뒤에 한 번 더 바꿈 (예전엔 옛 설정으로 바뀐 화면이 다음 차례까지 남았음)
        public void NextNow()
        {
            if (busy) { nextWanted = true; return; }
            DoNext();
        }

        // 바탕화면을 바꾸면 꾸미기도 같이 반영되니 기다리던 꾸미기 반영은 버림
        //  6.9.9: 모든 모니터가 바뀔 때만. 일부만 바뀌거나 멈춘 모니터가 있으면 남겨 뒀다가 끝난 뒤에 (예전엔 안 바뀌는 모니터에는 새 꾸미기가 안 나왔음)
        void DropQueued(ICollection<string> ids)
        {
            if (ids == null && MonitorHold.Held().Length == 0) queued = null;
        }

        // 6.9.9: 바꿀 시각이 한참 지났는데 안 바뀌었으면 바로 (PC 가 절전에서 깨면 타이머가 남은 만큼 더 기다림)
        void CatchUp()
        {
            if (busy || paused || !timer.Enabled || DateTime.Now < nextChange.AddSeconds(5)) return;
            OnTick(this, EventArgs.Empty);
        }

        // 사진 고르기·받기·만들기는 시간이 걸릴 수 있어서 별도 스레드에서 (아이콘·설정 창이 멈추지 않게)
        void RunInBackground(Func<bool> work, Action<bool> done)
        {
            busy = true;
            UpdateText();
            Thread t = new Thread(delegate ()
            {
                bool ok = false;
                try { if (work != null) ok = work(); }
                catch (Exception ex) { WriteLog("오류: " + ex.Message); }
                try
                {
                    invoker.BeginInvoke((MethodInvoker)delegate
                    {
                        busy = false;
                        done(ok);
                        if (nextWanted && !busy) DoNext();
                        PlayerChanged();
                    });
                }
                catch (Exception) { busy = false; }
            });
            t.IsBackground = true;
            t.SetApartmentState(ApartmentState.STA);   // Windows 바탕화면 기능(COM)용
            t.Start();
        }

        void DoNext()
        {
            if (busy) return;
            nextWanted = false;
            firstWaiting = false;
            DropQueued(null);
            timer.Stop();
            RunInBackground(NextHandler, delegate (bool ok)
            {
                if (!ok) ShowTip("바탕화면을 바꾸지 못했어요. 아이콘 오른쪽 클릭 → 기록 보기에서 이유를 확인할 수 있어요.");
                ScheduleNext(true);
                WriteStatusSoon();
            });
        }

        void OnTick(object sender, EventArgs e)
        {
            timer.Stop();
            if (paused) { UpdateText(); return; }
            if (busy)
            {
                // 6.9.0: 다른 일(모니터 구성 바뀜·한 모니터만 바꾸기 등)이 끝나길 잠깐 기다렸다가 바꿈
                //  (예전엔 바로 다음 칸으로 넘겨서 한 번 건너뜀 — 18일 19:42:00 기록)
                if (DateTime.Now < nextChange.AddSeconds(ChangeClock.WaitLimitSec(nextInterval)))
                {
                    timer.Interval = 250;
                    timer.Start();
                    return;
                }
                WriteLog("다른 일을 하는 중이라 " + nextChange.ToString("HH:mm:ss") + " 바꾸기는 건너뛰어요");
                List<string> skipped = pendingIds;
                ScheduleNext(true, skipped, skipped == null);
                return;
            }
            DateTime? at = pendingStart;
            List<string> ids = pendingIds;
            pendingStart = null;
            pendingIds = null;
            busyStart = at;
            firstWaiting = false;
            DropQueued(ids);
            Func<DateTime?, ICollection<string>, bool> h = TickHandler;
            RunInBackground(delegate { return h != null && h(at, ids); }, delegate (bool ok) { busyStart = null; ScheduleNext(ok, ids, ids == null); WriteStatusSoon(); });
        }

        // 6.9.0: 켤 때 이어서 본 뒤 seconds 동안은 저절로 안 바꿈 (별도 스레드에서 불림 — 바로 뒤 ScheduleNext 가 씀)
        public void HoldChanges(int seconds)
        {
            holdUntil = DateTime.Now.AddSeconds(seconds);
            holdLogged = false;
        }

        // 모니터마다 간격 (못 읽으면 기본 간격 하나 = 모두)
        List<KeyValuePair<string, int>> MonitorIntervals(int fallback)
        {
            List<KeyValuePair<string, int>> l = null;
            try { if (MonitorIntervalsHandler != null) l = MonitorIntervalsHandler(); } catch (Exception) { l = null; }
            if (l == null || l.Count == 0)
            {
                l = new List<KeyValuePair<string, int>>();
                l.Add(new KeyValuePair<string, int>("", fallback));
            }
            return l;
        }

        void ScheduleNext(bool ok) { ScheduleNext(ok, null, true); }

        // 6.9.0: 모니터마다 다음 시각을 정하고 가장 이른 시각에 그때 같이 바뀌는 모니터만 (간격이 모두 같으면 예전처럼 모두 같이)
        //  changed: 방금 바꾼 모니터 (null = 모두). resetAll: 정각 맞춤이 아닐 때 모든 모니터를 지금부터 다시 셈
        void ScheduleNext(bool ok, ICollection<string> changed, bool resetAll)
        {
            pendingStart = null;
            pendingIds = null;
            if (paused) { UpdateText(); return; }
            if (firstWaiting)
            {
                // 6.10.1: 켜지자마자 멈춰서 첫 바꾸기를 못 했으면 풀리는 대로 바로 (예전엔 다음 바꾸기 시각까지 멈춘 그림만 보였음)
                nextChange = DateTime.Now;
                timer.Interval = 100;
                timer.Start();
                UpdateText();
                return;
            }
            int seconds = 1800;
            try { if (IntervalHandler != null) seconds = IntervalHandler(); } catch (Exception) { }
            seconds = ChangeClock.Clamp(seconds);
            List<KeyValuePair<string, int>> mons = MonitorIntervals(seconds);
            if (!ok)   // 실패하면 5분 안에 다시 (정각 맞춤 없이)
            {
                List<KeyValuePair<string, int>> retry = new List<KeyValuePair<string, int>>();
                foreach (KeyValuePair<string, int> kv in mons) retry.Add(new KeyValuePair<string, int>(kv.Key, Math.Min(300, ChangeClock.Clamp(kv.Value))));
                mons = retry;
            }
            bool align = false;
            try { align = ok && AlignHandler != null && AlignHandler(); } catch (Exception) { }
            DateTime now = DateTime.Now;
            // 정각 맞춤이 아니면 모니터마다 '지난번 바꾼 때 + 간격': 방금 바꾼 모니터(또는 모두)만 지금부터 다시
            if (align || resetAll || !ok || changed == null) monDue.Clear();
            else foreach (string id in changed) monDue.Remove(id);
            List<ChangeClock.Slot> plan = ChangeClock.Plan(now, mons, align, monDue, holdUntil, 2.0);
            List<string> ids;
            int iv;
            DateTime at = ChangeClock.Earliest(plan, align ? 0.5 : 1.5, out ids, out iv);
            slots = plan;
            monDue.Clear();
            if (!align) foreach (ChangeClock.Slot sl in plan) monDue[sl.Id] = sl.Next;
            nextInterval = iv > 0 ? iv : seconds;
            pendingIds = ids.Count >= mons.Count ? null : ids;
            if (!holdLogged && holdUntil > now)
            {
                bool held = false;
                foreach (ChangeClock.Slot sl in plan) if (sl.Held && ids.Contains(sl.Id)) held = true;
                if (held)
                {
                    holdLogged = true;
                    WriteLog("켤 때 이어서 본 화면은 1분 동안 그대로 둬요 - 첫 바꾸기 " + at.ToString("HH:mm:ss"));
                }
            }
            nextChange = at;
            if (align)
            {
                // 정각에 효과가 시작되게: 정각에서 준비 시간만큼 앞서 시작 (준비가 일찍 끝나면 정각까지 기다림)
                int lead = 6000;
                try { if (LeadMsHandler != null) lead = LeadMsHandler(); } catch (Exception) { }
                lead = Math.Max(1000, Math.Min(20000, lead));
                DateTime fire = at.AddMilliseconds(-lead);
                if (fire < now) fire = now.AddMilliseconds(100);   // 정각이 가까우면 바로 준비 (조금 늦을 수 있음)
                pendingStart = at;
                timer.Interval = (int)Math.Max(1, Math.Min(int.MaxValue, (fire - now).TotalMilliseconds));
            }
            else timer.Interval = (int)Math.Max(1, Math.Min(int.MaxValue, (at - now).TotalMilliseconds));
            timer.Start();
            UpdateText();
        }

        // 6.9.0: 상태 파일·플레이어용 모니터 정보 + 모니터마다 다음 시각·간격
        List<Dictionary<string, object>> MonitorsWithSchedule()
        {
            List<Dictionary<string, object>> mons = null;
            try { if (MonitorStatusHandler != null) mons = MonitorStatusHandler(); } catch (Exception) { }
            if (mons == null) mons = new List<Dictionary<string, object>>();
            bool running = !paused && timer.Enabled;
            foreach (Dictionary<string, object> d in mons)
            {
                object o;
                string id = d.TryGetValue("id", out o) && o != null ? o.ToString() : "";
                ChangeClock.Slot sl = null;
                foreach (ChangeClock.Slot x in slots) if (string.Equals(x.Id, id, StringComparison.OrdinalIgnoreCase) || (x.Id.Length == 0 && slots.Count == 1)) sl = x;
                d["intervalSeconds"] = sl != null ? (object)sl.Interval : null;
                d["nextChange"] = running && sl != null ? sl.Next.ToString("yyyy-MM-dd'T'HH:mm:ss") : null;
            }
            return mons;
        }

        static string MemoryLine()
        {
            long now = MemInfo.CurrentMB();
            string t = now >= 0 ? "메모리 지금 " + now + "MB" : "메모리를 읽지 못함";
            if (MemInfo.LastPeakMB >= 0) t += " · 직전 전환 때 최고 " + MemInfo.LastPeakMB + "MB (" + MemInfo.LastPeakAt.ToString("HH:mm") + ")";
            return t;
        }

        void OpenSettings()
        {
            if (ActiveSettings != null && !ActiveSettings.IsDisposed)
            {
                if (ActiveSettings.WindowState == FormWindowState.Minimized) ActiveSettings.WindowState = FormWindowState.Normal;
                ActiveSettings.Activate();
                return;
            }
            if (SettingsHandler == null) return;
            try { SettingsHandler(); }
            catch (Exception ex)
            {
                WriteLog("설정 창 오류: " + ex);
                MessageBox.Show("설정 창을 열지 못했어요.\n\n" + ex.Message + "\n\n기록: " + AppInfo.LogPath, Title,
                                MessageBoxButtons.OK, MessageBoxIcon.Error);
            }
        }

        void RunAction(Action a)
        {
            if (a == null) return;
            try { a(); }
            catch (Exception ex) { WriteLog("오류: " + ex.Message); }
        }

        void UpdateText()
        {
            string t = Title;
            if (profile.Length > 0) t += " [" + profile + "]";
            int[] held = HeldNumbers();
            if (!paused && held.Length > 0) t += " (" + string.Join(",", Array.ConvertAll(held, i => i.ToString())) + "번 멈춤)";
            MonitorHold.Entry now = Holding;
            if (now != null) t += " (" + (now.Dnd ? "방해 금지" : "멈춤") + (now.Owner == MonitorHold.Me ? "" : " · " + OrderDesk.NameOf(now.Owner)) + ")";
            else if (busy && busyStart != null && busyStart.Value > DateTime.Now) t += " · " + busyStart.Value.ToString("HH:mm:ss") + "에 바뀜";
            else if (busy) t += " · 바꾸는 중...";
            else if (timer.Enabled) t += " · 다음 " + nextChange.ToString("HH:mm:ss");
            long mb = MemInfo.CurrentMB();
            if (mb >= 0) t += " · " + mb + "MB";
            icon.Text = t.Length > 63 ? t.Substring(0, 63) : t;
        }

        static void WriteLog(string msg)
        {
            WallpaperChanger.Log.Write(msg);
        }

        protected override void ExitThreadCore()
        {
            timer.Stop();
            signalTimer.Stop();
            textTimer.Stop();
            if (statusTimer != null) statusTimer.Stop();
            Quiet.Hold = false;
            ControlPipe.Stop();
            Desk.Stop();
            if (hotkey != null) hotkey.Dispose();
            DisposePlayer();
            StopDisplayWatch();
            invoker.Dispose();
            icon.Visible = false;
            icon.Dispose();
            openSignal.Dispose();
            nextSignal.Dispose();
            exitSignal.Dispose();
            base.ExitThreadCore();
        }
    }

    // 한 줄 입력 창 (프로필 이름 등)
    // 6.9.5: 멈출 시간 직접 정하기 (알림 메뉴 → 시간 정해 멈춤 → 직접 정하기...). 1분 ~ 7일, 마지막에 정한 시간은 state.ini 에
    public class PauseTimeForm : ThemedForm
    {
        const int MaxMinutes = 999, MaxHours = 168;
        readonly NumericUpDown num = new NumericUpDown();
        readonly ComboBox unit = new ComboBox();
        readonly Label until = new Label();
        readonly System.Windows.Forms.Timer clock = new System.Windows.Forms.Timer();
        static PauseTimeForm open;

        // 마지막에 직접 정한 시간 (분, 없으면 0)
        public static int Last
        {
            get { int m; return int.TryParse(Engine.GetText("PauseCustom"), out m) && m > 0 && m <= MaxHours * 60 ? m : 0; }
        }

        // 정한 시간(분). 취소하면 0. 이미 떠 있으면 그 창을 앞으로
        public static int Ask(string what)
        {
            if (open != null && !open.IsDisposed) { open.Activate(); return 0; }
            using (PauseTimeForm f = new PauseTimeForm(what, Last))
            {
                open = f;
                try
                {
                    if (f.ShowDialog(NoOwnerWindow.Instance) != DialogResult.OK) return 0;
                    Engine.SetText("PauseCustom", f.Minutes.ToString());
                    return f.Minutes;
                }
                finally { open = null; }
            }
        }

        public PauseTimeForm(string what, int minutes)
        {
            if (minutes <= 0) minutes = 45;
            Text = "멈출 시간";
            Font = new Font("Malgun Gothic", 9f);
            FormBorderStyle = FormBorderStyle.FixedDialog;
            MaximizeBox = MinimizeBox = false;
            StartPosition = FormStartPosition.CenterScreen;
            TopMost = true;
            ClientSize = new Size(320, 142);
            Label head = new Label(); head.Text = what; head.Location = new Point(12, 12); head.Size = new Size(296, 20); Controls.Add(head);
            num.Name = "num"; num.Minimum = 1; num.Maximum = MaxHours; num.Location = new Point(14, 40); num.Size = new Size(70, 23); Controls.Add(num);
            unit.Name = "unit"; unit.DropDownStyle = ComboBoxStyle.DropDownList; unit.Items.AddRange(new object[] { "분", "시간" });
            unit.Location = new Point(90, 40); unit.Size = new Size(62, 23); Controls.Add(unit);
            Label tail = new Label(); tail.Text = "동안"; tail.Location = new Point(158, 43); tail.Size = new Size(60, 20); Controls.Add(tail);
            until.Name = "until"; until.Location = new Point(12, 72); until.Size = new Size(296, 20); Controls.Add(until);
            Theme.MakeMuted(until);
            Button ok = new Button(); ok.Text = "멈춤"; ok.Location = new Point(130, 102); ok.Size = new Size(86, 28); ok.DialogResult = DialogResult.OK; Controls.Add(ok);
            Theme.Primary(ok);
            Button cancel = new Button(); cancel.Text = "취소"; cancel.Location = new Point(222, 102); cancel.Size = new Size(86, 28); cancel.DialogResult = DialogResult.Cancel; Controls.Add(cancel);
            AcceptButton = ok; CancelButton = cancel;

            unit.SelectedIndexChanged += delegate { num.Maximum = unit.SelectedIndex == 1 ? MaxHours : MaxMinutes; ShowUntil(); };
            bool hours = minutes % 60 == 0 || minutes > MaxMinutes;
            unit.SelectedIndex = hours ? 1 : 0;
            num.Value = Math.Max(1, Math.Min(num.Maximum, hours ? minutes / 60 : minutes));
            num.TextChanged += delegate { ShowUntil(); };
            num.ValueChanged += delegate { ShowUntil(); };
            clock.Interval = 1000; clock.Tick += delegate { ShowUntil(); }; clock.Start();
            Shown += delegate { Activate(); num.Focus(); num.Select(0, num.Text.Length); };
            ShowUntil();
        }

        public int Minutes { get { return (int)num.Value * (unit.SelectedIndex == 1 ? 60 : 1); } }

        // 쓰는 중에는 칸의 글자만 읽음 (Value 를 읽으면 쓰다 만 숫자가 바뀜)
        void ShowUntil()
        {
            int v;
            string t = int.TryParse(num.Text.Trim(), out v) && v >= 1 && v <= num.Maximum
                     ? "지금 누르면 " + Quiet.Clock(DateTime.Now.AddMinutes(v * (unit.SelectedIndex == 1 ? 60 : 1))) + "까지 멈춰요"
                     : "1부터 " + num.Maximum + "까지 쓸 수 있어요";
            if (until.Text != t) until.Text = t;
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing) clock.Dispose();
            base.Dispose(disposing);
        }
    }

    public static class InputBox
    {
        public static string Ask(string title, string prompt, string value)
        {
            using (Form f = new ThemedForm())
            {
                f.Text = title;
                f.Font = new Font("Malgun Gothic", 9f);
                f.FormBorderStyle = FormBorderStyle.FixedDialog;
                f.MaximizeBox = f.MinimizeBox = false;
                f.StartPosition = FormStartPosition.CenterScreen;
                f.ShowInTaskbar = true;
                f.TopMost = true;
                f.ClientSize = new Size(360, 120);
                Label l = new Label(); l.Text = prompt; l.Location = new Point(12, 12); l.Size = new Size(336, 20); f.Controls.Add(l);
                TextBox t = new TextBox(); t.Text = value ?? ""; t.Location = new Point(12, 38); t.Size = new Size(336, 23); f.Controls.Add(t);
                Button ok = new Button(); ok.Text = "확인"; ok.Location = new Point(170, 76); ok.Size = new Size(86, 28); ok.DialogResult = DialogResult.OK; f.Controls.Add(ok);
                Theme.Primary(ok);
                Button cancel = new Button(); cancel.Text = "취소"; cancel.Location = new Point(262, 76); cancel.Size = new Size(86, 28); cancel.DialogResult = DialogResult.Cancel; f.Controls.Add(cancel);
                f.AcceptButton = ok; f.CancelButton = cancel;
                return f.ShowDialog() == DialogResult.OK ? t.Text.Trim() : null;
            }
        }
    }
}
