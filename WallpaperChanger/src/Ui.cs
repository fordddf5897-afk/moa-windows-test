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
    // 설정 (설정 창에서 쓰는 형태)
    // ------------------------------------------------------------------
    public class MonitorSetting
    {
        public string Id = "";
        public string Name = "";
        public int Index = 1, X, Y, Width = 1920, Height = 1080;
        public string Source = "Folder";   // Folder = 내 폴더 / Url = 인터넷 주소
        public string Folder = "";
        public string Url = "";
        public string Order = "Random";
        public string Fit = "Crop";
        public string Focus = "Center";
        public string Orientation = "Auto";
        public string Background = "Blur";
        public string Layout = "Single";   // Single = 한 장씩 / Mix = 방향 다른 사진이 나오면 여러 장 / Always = 항상 여러 장
        public int TileCount;              // 0 = 자동, 2~5
        public int TileGap = 8;            // 사진 사이 간격(px)
        public string Transition = "None"; // TransitionFx.Values 중 하나 (None = 효과 없음, Random = 무작위)
        public string Direction = "Auto";  // 움직이는 쪽: Auto / Left / Right / Up / Down / Random
        public string Playlist = "";       // 무작위에 쓸 효과들 (쉼표로 구분, 비어 있으면 전부)
        public string PlaylistOrder = "Shuffle";   // Shuffle = 섞어서 / Sequential = 차례대로
        public bool AnimateGif;            // 움직이는 GIF·영상 재생 (여러 장이면 움직이는 칸만)
        public bool VideoSound;            // 영상 소리 (기본 끔)
        public string TileFx = "Whole";    // 여러 장일 때 효과: Whole = 화면 전체 하나 / Together = 칸마다 동시에 / Cascade = 칸마다 차례로 / Random
        public int TransitionMs = 1000;
        public OverlaySpec Overlay = new OverlaySpec();   // 꾸미기 (시계·글귀·장식)
        public int OwnInterval;            // 6.9.0: 이 모니터만 다른 바꾸는 간격 (초). 0 = 기본 간격 (모든 모니터에 같은 설정이면 안 씀)

        public static MonitorSetting CreateDefault()
        {
            MonitorSetting m = new MonitorSetting();
            m.Folder = AppInfo.DefaultFolder;
            return m;
        }

        public MonitorSetting Clone()
        {
            MonitorSetting c = (MonitorSetting)MemberwiseClone();
            c.Overlay = (Overlay ?? new OverlaySpec()).Clone();
            return c;
        }

        public void CopySettingsFrom(MonitorSetting o)
        {
            Source = o.Source; Folder = o.Folder; Url = o.Url; Order = o.Order; Fit = o.Fit;
            Focus = o.Focus; Orientation = o.Orientation; Background = o.Background;
            Layout = o.Layout; TileCount = o.TileCount; TileGap = o.TileGap;
            Transition = o.Transition; TransitionMs = o.TransitionMs; Direction = o.Direction;
            Playlist = o.Playlist; PlaylistOrder = o.PlaylistOrder; AnimateGif = o.AnimateGif;
            VideoSound = o.VideoSound; TileFx = o.TileFx;
            Overlay = (o.Overlay ?? new OverlaySpec()).Clone();
            // OwnInterval 은 옮기지 않음: '모든 모니터에 같은 설정'을 켰다 끄면 모니터마다 정해 둔 간격이 그대로 남게
        }

        static string Pick(string value, string fallback, params string[] allowed)
        {
            string v = (value ?? "").Trim();
            foreach (string a in allowed) if (string.Equals(a, v, StringComparison.OrdinalIgnoreCase)) return a;
            return fallback;
        }

        // 손으로 고친 설정 파일에 이상한 값이 있어도 동작하도록 정리
        public void Normalize()
        {
            Source = Pick(Source, "Folder", "Folder", "Url");   // 예전 Bing 은 내 폴더로
            Order = Pick(Order, "Random", "Random", "Sequential");
            Fit = Pick(Fit, "Crop", "Crop", "Fit");
            Orientation = Pick(Orientation, "Auto", "Auto", "Any", "Landscape", "Portrait");
            Layout = Pick(Layout, "Single", "Single", "Mix", "Always");
            double fx, fy;
            if (!FocusParser.TryParse(Focus, out fx, out fy)) Focus = "Center";
            Focus = Focus.Trim();
            string bg = (Background ?? "").Trim();
            Background = System.Text.RegularExpressions.Regex.IsMatch(bg, "^#[0-9A-Fa-f]{6}$") ? bg : "Blur";
            Folder = Environment.ExpandEnvironmentVariables((Folder ?? "").Trim().Trim(new char[] { '"' }));
            Url = (Url ?? "").Trim();
            if (TileCount != 0) TileCount = Math.Max(2, Math.Min(5, TileCount));
            TileGap = Math.Max(0, Math.Min(200, TileGap));
            Transition = Pick(Transition, "None", TransitionFx.Values);
            Direction = (Direction ?? "").StartsWith("Mask:") ? Direction : Pick(Direction, "Auto", TransitionFx.AllDirs);   // 흑백 그림 전환은 그림 이름
            PlaylistOrder = Pick(PlaylistOrder, "Shuffle", "Shuffle", "Sequential");
            TileFx = Pick(TileFx, "Whole", "Whole", "Together", "Cascade", "Random");
            string[] pl = TransitionFx.PlaylistOf(Playlist);
            Playlist = pl.Length == TransitionFx.Playable.Length ? "" : string.Join(",", pl);
            TransitionMs = Math.Max(200, Math.Min(5000, TransitionMs));
            OwnInterval = OwnInterval <= 0 ? 0 : Math.Max(StoredConfig.MinInterval, Math.Min(StoredConfig.MaxInterval, OwnInterval));
            if (Overlay == null) Overlay = new OverlaySpec();
            Overlay.Normalize();
        }

        public void ToIni(IniSection s, bool includeName)
        {
            if (includeName && !string.IsNullOrEmpty(Name)) s.Set("Name", Name);
            s.Set("Source", Source);
            s.Set("Folder", Folder);
            s.Set("Url", Url);
            s.Set("Order", Order);
            s.Set("Orientation", Orientation);
            s.Set("Fit", Fit);
            s.Set("Focus", Focus);
            s.Set("Background", Background);
            s.Set("Layout", Layout);
            s.Set("TileCount", TileCount);
            s.Set("TileGap", TileGap);
            s.Set("Transition", Transition);
            s.Set("Direction", Direction);
            s.Set("Playlist", Playlist);
            s.Set("PlaylistOrder", PlaylistOrder);
            s.Set("AnimateGif", AnimateGif ? "true" : "false");
            s.Set("VideoSound", VideoSound ? "true" : "false");
            s.Set("TileFx", TileFx);
            s.Set("TransitionMs", TransitionMs);
            if (OwnInterval > 0) s.Set("OwnInterval", OwnInterval);   // 6.9.0: 쓸 때만 (안 쓰면 설정 파일이 예전과 같음)
            (Overlay ?? new OverlaySpec()).ToIni(s);
        }

        public static MonitorSetting FromIni(IniSection s)
        {
            MonitorSetting m = CreateDefault();
            m.Name = s.Get("Name", "");
            m.Source = s.Get("Source", m.Source);
            m.Folder = s.Get("Folder", m.Folder);
            m.Url = s.Get("Url", "");
            m.Order = s.Get("Order", m.Order);
            m.Orientation = s.Get("Orientation", m.Orientation);
            m.Fit = s.Get("Fit", m.Fit);
            m.Focus = s.Get("Focus", m.Focus);
            m.Background = s.Get("Background", m.Background);
            m.Layout = s.Get("Layout", m.Layout);
            m.TileCount = s.GetInt("TileCount", 0);
            m.TileGap = s.GetInt("TileGap", 8);
            m.Transition = s.Get("Transition", "None");
            m.Direction = s.Get("Direction", "Auto");
            m.Playlist = s.Get("Playlist", "");
            m.PlaylistOrder = s.Get("PlaylistOrder", "Shuffle");
            m.AnimateGif = s.GetBool("AnimateGif", false);
            m.VideoSound = s.GetBool("VideoSound", false);
            m.TileFx = s.Get("TileFx", "Whole");
            m.TransitionMs = s.GetInt("TransitionMs", 1000);
            m.OwnInterval = s.GetInt("OwnInterval", 0);
            m.Overlay = OverlaySpec.FromIni(s);
            m.Normalize();
            return m;
        }
    }

    // ------------------------------------------------------------------
    // 포토샵 클론 같은 "꾸미기 만드는 프로그램"과 연결 (설정 폴더의 연결.json)
    //  + 메뉴에서 열 때 넘기는 것: "exe" --wallpaper-pack "<내 꾸미기 폴더>" --kind style|layout|particle|transition|font --out "<넣을 폴더>"
    //  그 프로그램은 style·layout·particle 이면 --wallpaper-pack 폴더의 pack.json(wallpaper-pack 형식)과 png 를,
    //  transition 이면 --out 폴더에 흑백 png 를, font 면 --out 폴더에 ttf 를 저장하면 됨 → 이 창으로 돌아오면 목록에 들어옴
    // ------------------------------------------------------------------
    public static class PhotoEditorLink
    {
        static string FilePath { get { return Path.Combine(AppInfo.Dir, "연결.json"); } }

        static Dictionary<string, object> Load()
        {
            try
            {
                if (File.Exists(FilePath))
                {
                    Dictionary<string, object> d = MiniJson.Parse(File.ReadAllText(FilePath, System.Text.Encoding.UTF8)) as Dictionary<string, object>;
                    if (d != null) return d;
                }
            }
            catch (Exception) { }
            return new Dictionary<string, object>();
        }

        static Dictionary<string, object> Editor()
        {
            Dictionary<string, object> d = Load();
            object e;
            return d.TryGetValue("photoEditor", out e) && e is Dictionary<string, object> ? (Dictionary<string, object>)e : new Dictionary<string, object>();
        }

        public static string Exe
        {
            get { return MiniJson.S(Editor(), "exe", ""); }
            set
            {
                try
                {
                    Dictionary<string, object> d = Load();
                    if (string.IsNullOrEmpty(value)) d.Remove("photoEditor");
                    else
                    {
                        Dictionary<string, object> e = new Dictionary<string, object>();
                        e["exe"] = value;
                        e["name"] = Path.GetFileNameWithoutExtension(value);
                        d["photoEditor"] = e;
                    }
                    d["format"] = "wallpaper-link"; d["version"] = 1.0;
                    Directory.CreateDirectory(AppInfo.Dir);
                    File.WriteAllText(FilePath, MiniJson.Write(d), new System.Text.UTF8Encoding(false));
                }
                catch (Exception ex) { Log.Write("연결 설정을 저장하지 못했어요 - " + ex.Message); }
            }
        }

        public static string Name
        {
            get
            {
                string n = MiniJson.S(Editor(), "name", "");
                if (n.Length == 0) n = Exe.Length > 0 ? Path.GetFileNameWithoutExtension(Exe) : "포토샵 클론";
                return n;
            }
        }

        public static bool Connected { get { string e = Exe; return e.Length > 0 && File.Exists(e); } }

        public static string OutFor(string kind)
        {
            if (kind == "transition") return LumaMasks.Folder;
            if (kind == "font") return OverlayFonts.Folder;
            return OverlayPacks.MyPackDir;
        }

        public static bool Choose(IWin32Window owner)
        {
            using (OpenFileDialog d = new OpenFileDialog())
            {
                d.Title = "연결할 프로그램 선택 (포토샵 클론 등)";
                d.Filter = "프로그램 (*.exe)|*.exe";
                if (d.ShowDialog(owner) != DialogResult.OK) return false;
                Exe = d.FileName;
                return true;
            }
        }

        public static void Open(IWin32Window owner, string kind)
        {
            if (!Connected)
            {
                DialogResult r = MessageBox.Show(owner,
                    "포토샵 클론이 아직 연결되지 않았어요.\n\n포토샵 클론 프로그램(exe)을 선택하면 연결돼요. 연결하면 이 메뉴에서 바로 열리고, " +
                    "거기서 저장한 것이 이 창으로 돌아올 때 목록에 들어와요.\n\n지금 프로그램을 선택할까요?",
                    "포토샵 클론 연결", MessageBoxButtons.YesNo, MessageBoxIcon.Information);
                if (r != DialogResult.Yes || !Choose(owner)) return;
            }
            try
            {
                string outDir = OutFor(kind);
                Directory.CreateDirectory(outDir);
                Directory.CreateDirectory(OverlayPacks.MyPackDir);
                string args = "--wallpaper-pack \"" + OverlayPacks.MyPackDir + "\" --kind " + kind + " --out \"" + outDir + "\"";
                Process.Start(new ProcessStartInfo(Exe, args));
                Log.Write(Name + " 열기: " + kind);
            }
            catch (Exception ex) { MessageBox.Show(owner, Name + "을(를) 열지 못했어요: " + ex.Message, "포토샵 클론 연결", MessageBoxButtons.OK, MessageBoxIcon.Warning); }
        }
    }

    // 깜빡이지 않게 그리는 판
    public class SmoothPanel : Panel
    {
        public SmoothPanel() { SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.ResizeRedraw, true); }
    }

    // ------------------------------------------------------------------
    // Delete 키 (6.9.4, pc 가꾸기 공통 규칙): 지우거나 뺄 수 있는 목록은 Delete 키로도. 고른 것에만, 한 번 물어보고.
    // Shift+Delete 등 다른 키와 같이 누른 것은 받지 않음. 글자 칸에는 붙이지 않음 (글자 지우기가 먼저)
    // ------------------------------------------------------------------
    public static class DeleteKey
    {
        // ask: 물어볼 글 (고른 것이 없거나 지울 수 없으면 null). ask 자체가 null 이면 act 가 스스로 물어봄
        public static void Attach(Control c, Func<string> ask, Action act)
        {
            c.KeyDown += delegate (object s, KeyEventArgs e)
            {
                if (e.KeyData != Keys.Delete) return;
                ComboBox combo = c as ComboBox;
                if (combo != null && combo.DroppedDown) return;   // 목록을 펼쳐 고르는 중
                e.Handled = e.SuppressKeyPress = true;
                if (ask != null)
                {
                    string q = ask();
                    if (q == null) return;
                    Form f = c.FindForm();
                    if (MessageBox.Show(f, q, f != null ? f.Text : "", MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return;
                }
                act();
            };
        }
    }

    // ------------------------------------------------------------------
    // 목록 정렬 (pc 가꾸기 공통 규칙): 머리글을 누르면 오름차순 → 내림차순 → 원래 순서
    // 숫자는 크기대로 (2 < 10), 글자는 한국어 순서
    // ------------------------------------------------------------------
    public class ListSorter : System.Collections.IComparer
    {
        readonly ListView lv;
        int col = -1, dir = 0;   // dir: 0 = 원래 순서, 1 = 오름, -1 = 내림

        ListSorter(ListView v) { lv = v; }

        public static void Attach(ListView v)
        {
            if (v.HeaderStyle == ColumnHeaderStyle.None) v.HeaderStyle = ColumnHeaderStyle.Clickable;
            int i = 0;
            foreach (ListViewItem it in v.Items) { it.Name = i.ToString("D6"); i++; }   // 원래 순서 기억
            ListSorter s = new ListSorter(v);
            v.ColumnClick += s.OnClick;
        }

        void OnClick(object sender, ColumnClickEventArgs e)
        {
            if (e.Column != col) { col = e.Column; dir = 1; }
            else dir = dir == 1 ? -1 : (dir == -1 ? 0 : 1);
            for (int i = 0; i < lv.Columns.Count; i++)
            {
                string t = lv.Columns[i].Text.TrimEnd(' ', '▲', '▼');
                if (i == col && dir != 0) t += dir > 0 ? " ▲" : " ▼";
                lv.Columns[i].Text = t;
            }
            lv.ListViewItemSorter = this;
            lv.Sort();
        }

        public int Compare(object x, object y)
        {
            ListViewItem a = (ListViewItem)x, b = (ListViewItem)y;
            if (dir == 0 || col < 0) return string.CompareOrdinal(a.Name, b.Name);
            string sa = col < a.SubItems.Count ? a.SubItems[col].Text : "";
            string sb = col < b.SubItems.Count ? b.SubItems[col].Text : "";
            int r = Natural(sa, sb);
            if (r == 0) r = string.CompareOrdinal(a.Name, b.Name);
            else r *= dir;
            return r;
        }

        static readonly System.Globalization.CompareInfo Ko = new System.Globalization.CultureInfo("ko-KR").CompareInfo;

        // 숫자 덩어리는 수로 비교
        public static int Natural(string a, string b)
        {
            int i = 0, j = 0;
            while (i < a.Length && j < b.Length)
            {
                if (char.IsDigit(a[i]) && char.IsDigit(b[j]))
                {
                    int i2 = i, j2 = j;
                    while (i2 < a.Length && char.IsDigit(a[i2])) i2++;
                    while (j2 < b.Length && char.IsDigit(b[j2])) j2++;
                    string na = a.Substring(i, i2 - i).TrimStart('0'), nb = b.Substring(j, j2 - j).TrimStart('0');
                    if (na.Length != nb.Length) return na.Length < nb.Length ? -1 : 1;
                    int c = string.CompareOrdinal(na, nb);
                    if (c != 0) return c;
                    i = i2; j = j2;
                }
                else
                {
                    int i2 = i, j2 = j;
                    while (i2 < a.Length && !char.IsDigit(a[i2])) i2++;
                    while (j2 < b.Length && !char.IsDigit(b[j2])) j2++;
                    int c = Ko.Compare(a.Substring(i, i2 - i), b.Substring(j, j2 - j), System.Globalization.CompareOptions.IgnoreCase);
                    if (c != 0) return c;
                    i = i2; j = j2;
                }
            }
            return (a.Length - i).CompareTo(b.Length - j);
        }
    }

    public class AppConfig
    {
        public int IntervalSeconds = 1800;
        public bool SameForAll = true;
        public bool AutoStart = true;
        public string Flow = "Off";   // 여러 모니터 전환: Off = 따로따로 / Right = 왼쪽부터 이어서 / Left = 오른쪽부터 이어서
        public bool AlignToClock = true;   // 정각에 맞춰 바꾸기
        public bool UseBangju = true;      // 방주 정리기 사진 정보 쓰기
        public bool UseGpu = true;         // 움직이는 바탕화면을 그래픽카드로 그리기
        public bool UseGpuVideo = true;    // 영상 풀기도 그래픽카드로 (6.7.3)
        public bool GameOneMonitor = false;   // 게임 중엔 그 모니터만 쉬기 (6.7.6)
        public bool ResumeOnStart = true;     // 켤 때 끄기 전 화면 이어서 보기 (6.8.0)
        public bool ResumeHold = true;        // 이어서 본 뒤 1분은 그대로 (6.9.0)
        public List<MonitorSetting> Monitors = new List<MonitorSetting>();
    }

    // ------------------------------------------------------------------
    // 앱 아이콘 (코드로 그린 하늘·해·언덕 그림)
    // ------------------------------------------------------------------
    public static class AppIcon
    {
        public static Bitmap Draw(int size)
        {
            Bitmap b = new Bitmap(size, size, PixelFormat.Format32bppArgb);
            using (Graphics g = Graphics.FromImage(b))
            {
                g.SmoothingMode = SmoothingMode.AntiAlias;
                g.Clear(Color.Transparent);
                float s = size / 32f;
                RectangleF frame = new RectangleF(1.5f * s, 4.5f * s, 29f * s, 23f * s);
                using (GraphicsPath p = RoundRect(frame, 3.5f * s))
                {
                    using (LinearGradientBrush sky = new LinearGradientBrush(frame,
                        Color.FromArgb(70, 150, 245), Color.FromArgb(185, 225, 255), 90f))
                        g.FillPath(sky, p);
                    g.SetClip(p);
                    using (SolidBrush sun = new SolidBrush(Color.FromArgb(255, 200, 50)))
                        g.FillEllipse(sun, 19.5f * s, 8f * s, 7f * s, 7f * s);
                    using (SolidBrush back = new SolidBrush(Color.FromArgb(95, 185, 110)))
                        g.FillPolygon(back, new PointF[] {
                            new PointF(12 * s, 28 * s), new PointF(21 * s, 16 * s), new PointF(31 * s, 28 * s) });
                    using (SolidBrush front = new SolidBrush(Color.FromArgb(45, 140, 80)))
                        g.FillPolygon(front, new PointF[] {
                            new PointF(1 * s, 28 * s), new PointF(10 * s, 14 * s), new PointF(19 * s, 28 * s) });
                    g.ResetClip();
                    using (Pen border = new Pen(Color.FromArgb(35, 65, 120), Math.Max(1f, 1.4f * s)))
                        g.DrawPath(border, p);
                }
            }
            return b;
        }

        static GraphicsPath RoundRect(RectangleF r, float rad)
        {
            GraphicsPath p = new GraphicsPath();
            float d = rad * 2;
            p.AddArc(r.X, r.Y, d, d, 180, 90);
            p.AddArc(r.Right - d, r.Y, d, d, 270, 90);
            p.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
            p.AddArc(r.X, r.Bottom - d, d, d, 90, 90);
            p.CloseFigure();
            return p;
        }

        public static Icon CreateIcon(int size)
        {
            using (Bitmap b = Draw(size))
            {
                IntPtr h = b.GetHicon();
                try { using (Icon t = Icon.FromHandle(h)) return (Icon)t.Clone(); }   // 6.9.3: 사본을 돌려주고 원래 핸들은 바로 정리 (설정 창을 열 때마다 하나씩 남았음)
                finally { DestroyIcon(h); }
            }
        }

        [DllImport("user32.dll")] static extern bool DestroyIcon(IntPtr h);
    }

    // ------------------------------------------------------------------
    // 모니터 배치 그림 (클릭해서 모니터 선택)
    // ------------------------------------------------------------------
    public class MonitorLayoutView : Control
    {
        public List<MonitorSetting> Monitors = new List<MonitorSetting>();
        public int SelectedIndex;
        public bool AllSelected;
        public event EventHandler SelectionChanged;
        Rectangle[] boxes = new Rectangle[0];

        public MonitorLayoutView()
        {
            DoubleBuffered = true;
            SetStyle(ControlStyles.ResizeRedraw, true);
            Cursor = Cursors.Hand;
        }

        void ComputeBoxes()
        {
            boxes = new Rectangle[Monitors.Count];
            if (Monitors.Count == 0) return;
            int minX = int.MaxValue, minY = int.MaxValue, maxX = int.MinValue, maxY = int.MinValue;
            foreach (MonitorSetting m in Monitors)
            {
                minX = Math.Min(minX, m.X); minY = Math.Min(minY, m.Y);
                maxX = Math.Max(maxX, m.X + m.Width); maxY = Math.Max(maxY, m.Y + m.Height);
            }
            const int pad = 10;
            double s = Math.Min((Width - 2.0 * pad) / Math.Max(1, maxX - minX), (Height - 2.0 * pad) / Math.Max(1, maxY - minY));
            int offX = (int)((Width - (maxX - minX) * s) / 2);
            int offY = (int)((Height - (maxY - minY) * s) / 2);
            for (int i = 0; i < Monitors.Count; i++)
            {
                MonitorSetting m = Monitors[i];
                boxes[i] = new Rectangle(offX + (int)((m.X - minX) * s) + 2, offY + (int)((m.Y - minY) * s) + 2,
                                         Math.Max(8, (int)(m.Width * s) - 4), Math.Max(8, (int)(m.Height * s) - 4));
            }
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.Clear(Parent != null ? Parent.BackColor : Theme.Back);
            using (GraphicsPath bg = Theme.Round(new RectangleF(0, 0, Width - 1, Height - 1), 8))
            {
                using (SolidBrush b = new SolidBrush(Theme.IsDark ? Theme.Field : Color.White)) g.FillPath(b, bg);
                using (Pen p = new Pen(Theme.Border)) g.DrawPath(p, bg);
            }
            ComputeBoxes();
            for (int i = 0; i < boxes.Length; i++)
            {
                bool sel = AllSelected || i == SelectedIndex;
                Rectangle r = boxes[i];
                using (GraphicsPath box = Theme.Round(r, 5))
                {
                    using (SolidBrush fill = new SolidBrush(sel ? Theme.Accent : (Theme.IsDark ? Color.FromArgb(78, 86, 98) : Color.FromArgb(140, 149, 159))))
                        g.FillPath(fill, box);
                    if (sel) using (Pen pen = new Pen(Theme.AccentHover, 2f)) g.DrawPath(pen, box);
                }
                MonitorSetting m = Monitors[i];
                float big = Math.Max(9f, Math.Min(22f, r.Height * 0.32f));
                using (Font f = new Font(Font.FontFamily, big, FontStyle.Bold, GraphicsUnit.Pixel))
                using (Font small = new Font(Font.FontFamily, 11f, FontStyle.Regular, GraphicsUnit.Pixel))
                using (StringFormat sf = new StringFormat())
                {
                    sf.Alignment = StringAlignment.Center;
                    sf.LineAlignment = StringAlignment.Center;
                    string res = m.Width + "x" + m.Height;
                    bool roomForRes = r.Height > big + 26 && g.MeasureString(res, small).Width <= r.Width - 4;
                    RectangleF top = new RectangleF(r.X, r.Y, r.Width, roomForRes ? r.Height - 14 : r.Height);
                    g.DrawString(m.Index.ToString(), f, Brushes.White, top, sf);
                    if (roomForRes)
                        g.DrawString(res, small, Brushes.White,
                            new RectangleF(r.X, r.Y + r.Height / 2f + big / 2f, r.Width, 16), sf);
                }
            }
        }

        protected override void OnMouseDown(MouseEventArgs e)
        {
            base.OnMouseDown(e);
            for (int i = 0; i < boxes.Length; i++)
            {
                if (!boxes[i].Contains(e.Location)) continue;
                SelectedIndex = i;
                Invalidate();
                if (SelectionChanged != null) SelectionChanged(this, EventArgs.Empty);
                return;
            }
        }
    }

    // ------------------------------------------------------------------
    // 설정 창 미리보기에서 영상 재생: 미리보기 그림을 그 자리에서 다음 장면으로 바꿔 그림
    // ------------------------------------------------------------------
    public class PreviewMotion : IDisposable
    {
        class Src { public Bitmap Target; public IVideoFeed Feed; public double PlayMs, Due; }
        readonly List<Src> srcs = new List<Src>();
        readonly System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer();
        readonly Stopwatch clock = Stopwatch.StartNew();
        double last;
        public event EventHandler Changed;
        public Func<bool> Resting;   // 6.10.1: 지금 쉴 때인지 (창이 앞에 없음). 장면을 안 가져가면 영상 풀기도 몇 장 앞에서 멈춤

        public PreviewMotion()
        {
            timer.Interval = 15;
            timer.Tick += delegate { Tick(); };
        }

        // 영상을 열고 첫 장면까지 기다림 (어느 스레드에서나). 못 열면 null
        public static IVideoFeed Prepare(string path, Random rng)
        {
            if (Media.Video == null || VideoClips.IsBad(path)) return null;
            List<VideoClip> clips = VideoClips.For(path);
            VideoClip c = clips.Count > 0 ? clips[rng.Next(clips.Count)] : new VideoClip();
            IVideoFeed f = Media.Video.OpenFeed(path, c.Start, c.End, c.Speed);
            if (f == null) return null;
            if (!f.WaitFirst(6000) || f.Current == null || f.Width <= 0 || f.Height <= 0) { f.Dispose(); return null; }
            return f;
        }

        // 준비한 영상을 미리보기 재생 목록에 붙임 (창 스레드에서)
        public Bitmap Attach(IVideoFeed f)
        {
            Src s = new Src();
            s.Feed = f;
            s.Target = new Bitmap(f.Width, f.Height, PixelFormat.Format32bppRgb);
            Copy(s);
            double now = clock.Elapsed.TotalMilliseconds, next;
            f.TryAdvance(0, out next);
            s.Due = now + Math.Max(1, next);
            srcs.Add(s);
            if (!timer.Enabled) { last = now; timer.Start(); }
            return s.Target;
        }

        void Tick()
        {
            double now = clock.Elapsed.TotalMilliseconds, dt = Math.Max(0, Math.Min(250, now - last));
            last = now;
            if (WindowDrag.Active || (Resting != null && Resting())) return;   // 6.8.3: 창을 끄는 동안 쉼 (장면 시각도 멈춤), 6.10.1: 창이 앞에 없을 때도
            bool any = false;
            foreach (Src s in srcs)
            {
                s.PlayMs += dt;
                if (s.Due > now) continue;
                double next;
                if (s.Feed.TryAdvance(s.PlayMs, out next)) { Copy(s); any = true; }
                s.Due = now + Math.Max(1, Math.Min(250, next - s.PlayMs));
            }
            if (any && Changed != null) Changed(this, EventArgs.Empty);
        }

        static void Copy(Src s)
        {
            int[] px = s.Feed.Current;
            int w = s.Target.Width, h = s.Target.Height;
            if (px == null || px.Length < w * h) return;
            BitmapData d = s.Target.LockBits(new Rectangle(0, 0, w, h), ImageLockMode.WriteOnly, PixelFormat.Format32bppRgb);
            try
            {
                for (int y = 0; y < h; y++)
                    Marshal.Copy(px, y * w, new IntPtr(d.Scan0.ToInt64() + (long)y * d.Stride), w);
            }
            finally { s.Target.UnlockBits(d); }
        }

        // 재생 멈춤 (그림은 미리보기가 정리함)
        public void Clear()
        {
            timer.Stop();
            foreach (Src s in srcs) { try { s.Feed.Dispose(); } catch (Exception) { } }
            srcs.Clear();
        }

        public void Dispose()
        {
            Clear();
            timer.Dispose();
        }
    }

    // ------------------------------------------------------------------
    // 미리보기: 사진 전체 위에 "화면에 보일 부분"을 밝게 표시. 클릭하면 그 지점 기준으로.
    // ------------------------------------------------------------------
    public class FocusPreview : Control
    {
        public Bitmap Image;
        public double TargetAspect = 16.0 / 9.0;
        public string Mode = "Crop";
        public string Background = "Blur";
        public double FocusX = 0.5, FocusY = 0.5;
        public string EmptyText = "";
        public List<Bitmap> Tiles;          // Mode == "Collage" 일 때
        public int TileGap;
        public int MonitorWidth = 1920;
        public event EventHandler FocusPicked;

        Bitmap fitCache;
        string fitKey;

        // 전환 효과 미리보기 (설정 창 안에서만, 바탕화면과 상관없음). 장면은 바탕화면 효과와 같은 Compositor 로 만듦
        Compositor fxComp;
        Bitmap fxFrame;
        string fxLabel;
        int fxMs;
        System.Diagnostics.Stopwatch fxClock;
        System.Windows.Forms.Timer fxTimer;

        public Rectangle MonitorBox() { return FitBox(TargetAspect); }

        // from/to 는 MonitorBox 크기로 만든 그림 (이 함수가 정리함)
        public void PlayEffect(Bitmap from, Bitmap to, string effect, string direction, int ms, bool portrait, bool fromList)
        {
            StopEffect();
            try
            {
                fxComp = MakeEffect(from, to, effect, direction, portrait, fromList, out fxLabel);
                fxFrame = new Bitmap(fxComp.W, fxComp.H, PixelFormat.Format32bppArgb);
            }
            finally { from.Dispose(); to.Dispose(); }
            fxMs = Math.Max(200, ms);
            fxClock = System.Diagnostics.Stopwatch.StartNew();
            fxTimer = new System.Windows.Forms.Timer();
            fxTimer.Interval = 15;
            fxTimer.Tick += delegate
            {
                if (WindowDrag.Active) return;   // 6.8.3: 창을 끄는 동안 쉼
                Invalidate();
                if (fxClock.ElapsedMilliseconds > fxMs + 600) StopEffect();   // 끝난 장면을 잠깐 보여 주고 원래 화면으로
            };
            fxTimer.Start();
            Invalidate();
        }

        // 두 그림 사이의 장면을 만들 것과 이름 (6.12.0: 모아 안의 미리보기도 같이 씀 — SettingsShot.cs)
        internal static Compositor MakeEffect(Bitmap from, Bitmap to, string effect, string direction, bool portrait, bool fromList, out string label)
        {
            string fx, dir;
            TransitionFx.Resolve(effect, direction, portrait, out fx, out dir);
            int w = Math.Min(from.Width, to.Width), h = Math.Min(from.Height, to.Height);
            Compositor c = new Compositor(Pixels(from, w, h), Pixels(to, w, h), w, h, fx, dir, TransitionFx.NextSeed());
            label = (fromList || effect == "Random" ? "목록 → " : "") + TransitionFx.Name(fx) +
                    (TransitionFx.UsesDirection(fx) ? " " + TransitionFx.Arrow(dir) : "") +
                    (c.Note.Length > 0 ? " (" + c.Note + ")" : "");
            return c;
        }

        public void StopEffect()
        {
            if (fxTimer != null) { fxTimer.Stop(); fxTimer.Dispose(); fxTimer = null; }
            if (fxFrame != null) { fxFrame.Dispose(); fxFrame = null; }
            fxComp = null;
            Invalidate();
        }

        static byte[] Pixels(Bitmap b, int w, int h)
        {
            using (Bitmap c = new Bitmap(w, h, PixelFormat.Format32bppArgb))
            {
                using (Graphics g = Graphics.FromImage(c)) g.DrawImage(b, new Rectangle(0, 0, w, h), 0, 0, w, h, GraphicsUnit.Pixel);
                BitmapData d = c.LockBits(new Rectangle(0, 0, w, h), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
                try
                {
                    byte[] px = new byte[w * h * 4];
                    for (int y = 0; y < h; y++)
                        Marshal.Copy(new IntPtr(d.Scan0.ToInt64() + (long)y * d.Stride), px, y * w * 4, w * 4);
                    return px;
                }
                finally { c.UnlockBits(d); }
            }
        }

        void PaintEffect(Graphics g)
        {
            Rectangle box = MonitorBox();
            double t = Math.Min(1.0, fxClock.ElapsedMilliseconds / (double)fxMs);
            double e = 0.5 - 0.5 * Math.Cos(Math.PI * t);
            BitmapData d = fxFrame.LockBits(new Rectangle(0, 0, fxFrame.Width, fxFrame.Height), ImageLockMode.WriteOnly, PixelFormat.Format32bppArgb);
            try { fxComp.Render(e, d.Scan0, d.Stride); }
            finally { fxFrame.UnlockBits(d); }
            g.InterpolationMode = InterpolationMode.Bilinear;
            g.DrawImage(fxFrame, box);
            using (Pen p = new Pen(Color.FromArgb(220, 220, 220), 1f))
                g.DrawRectangle(p, box.X, box.Y, box.Width - 1, box.Height - 1);
            if (!string.IsNullOrEmpty(fxLabel))
            {
                SizeF sz = g.MeasureString(fxLabel, Font);
                Rectangle lb = new Rectangle(box.X + 6, box.Y + 6, (int)sz.Width + 10, (int)sz.Height + 4);
                using (SolidBrush bg = new SolidBrush(Color.FromArgb(150, 0, 0, 0))) g.FillRectangle(bg, lb);
                using (SolidBrush fg = new SolidBrush(Color.White)) g.DrawString(fxLabel, Font, fg, lb.X + 5, lb.Y + 2);
            }
        }

        public FocusPreview()
        {
            DoubleBuffered = true;
            SetStyle(ControlStyles.ResizeRedraw, true);
            BackColor = Color.FromArgb(38, 38, 38);
        }

        bool IsFit { get { return string.Equals(Mode, "Fit", StringComparison.OrdinalIgnoreCase); } }
        bool IsCollage { get { return Mode == "Collage" && Tiles != null && Tiles.Count >= 2; } }

        Rectangle FitBox(double aspect)
        {
            const int pad = 8;
            int cw = Math.Max(1, Width - 2 * pad), ch = Math.Max(1, Height - 2 * pad);
            int w = cw, h = (int)Math.Round(cw / aspect);
            if (h > ch) { h = ch; w = (int)Math.Round(ch * aspect); }
            return new Rectangle((Width - w) / 2, (Height - h) / 2, Math.Max(1, w), Math.Max(1, h));
        }

        Rectangle ImageBox()
        {
            return Image == null ? Rectangle.Empty : FitBox((double)Image.Width / Image.Height);
        }

        // 영상 장면이 바뀜 (같은 그림을 그 자리에서 바꿨음) → 다시 그림
        // 6.8.2: 영상 장면으로 다시 그리기는 초당 30번까지 (영상 여러 칸이면 장면마다 합친 그림을 새로 그려서 화면 스레드가 바빠짐)
        readonly Stopwatch framePaint = Stopwatch.StartNew();
        public void FramesChanged()
        {
            if (fxTimer != null) return;   // 효과 미리보기 중에는 그대로
            if (framePaint.ElapsedMilliseconds < 33) return;   // 다음 장면 때 그림 (영상은 계속 장면이 바뀜)
            framePaint.Restart();
            if (IsFit || IsCollage) fitKey = null;
            Invalidate();
        }

        public void InvalidateFit()
        {
            fitKey = null;
            Cursor = (Image != null && !IsFit && !IsCollage) ? Cursors.Cross : Cursors.Default;
            Invalidate();
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.Clear(BackColor);
            if (fxTimer != null && fxComp != null && fxFrame != null) { PaintEffect(g); return; }
            if (Image == null)
            {
                using (StringFormat sf = new StringFormat())
                {
                    sf.Alignment = StringAlignment.Center;
                    sf.LineAlignment = StringAlignment.Center;
                    using (SolidBrush b = new SolidBrush(Color.FromArgb(200, 200, 200)))
                        g.DrawString(EmptyText, Font, b, new RectangleF(10, 0, Width - 20, Height), sf);
                }
                return;
            }
            g.InterpolationMode = InterpolationMode.HighQualityBilinear;

            if (IsCollage)
            {
                Rectangle cb = FitBox(TargetAspect);
                int gap = TileGap <= 0 ? 0 : Math.Max(1, (int)Math.Round(TileGap * (double)cb.Width / Math.Max(1, MonitorWidth)));
                string ckey = "C|" + cb.Width + "x" + cb.Height + "|" + gap + "|" + Background + "|" + FocusX + "," + FocusY + "|" + Tiles.Count;
                if (fitCache == null || ckey != fitKey)
                {
                    if (fitCache != null) fitCache.Dispose();
                    fitCache = Renderer.RenderCollageBitmap(Tiles, cb.Width, cb.Height, gap, FocusX, FocusY, Background);
                    fitKey = ckey;
                }
                g.DrawImage(fitCache, cb);
                using (Pen p = new Pen(Color.FromArgb(220, 220, 220), 1f))
                    g.DrawRectangle(p, cb.X, cb.Y, cb.Width - 1, cb.Height - 1);
                return;
            }

            if (IsFit)
            {
                Rectangle mb = FitBox(TargetAspect);
                string key = mb.Width + "x" + mb.Height + "|" + Background;
                if (fitCache == null || key != fitKey)
                {
                    if (fitCache != null) fitCache.Dispose();
                    fitCache = Renderer.RenderBitmap(Image, mb.Width, mb.Height, "Fit", 0.5, 0.5, Background);
                    fitKey = key;
                }
                g.DrawImage(fitCache, mb);
                using (Pen p = new Pen(Color.FromArgb(220, 220, 220), 1f))
                    g.DrawRectangle(p, mb.X, mb.Y, mb.Width - 1, mb.Height - 1);
                return;
            }

            Rectangle ib = ImageBox();
            g.DrawImage(Image, ib);
            Rectangle c = Renderer.CropRect(Image.Width, Image.Height,
                                            (int)Math.Round(TargetAspect * 1000), 1000, FocusX, FocusY);
            double s = (double)ib.Width / Image.Width;
            Rectangle cr = new Rectangle(ib.X + (int)Math.Round(c.X * s), ib.Y + (int)Math.Round(c.Y * s),
                                         (int)Math.Round(c.Width * s), (int)Math.Round(c.Height * s));
            using (Region outside = new Region(ib))
            {
                outside.Exclude(cr);
                using (SolidBrush dim = new SolidBrush(Color.FromArgb(165, 0, 0, 0)))
                    g.FillRegion(dim, outside);
            }
            using (Pen p = new Pen(Color.White, 2f))
                g.DrawRectangle(p, cr.X, cr.Y, Math.Max(1, cr.Width - 1), Math.Max(1, cr.Height - 1));

            // 기준점 표시
            g.SmoothingMode = SmoothingMode.AntiAlias;
            int fx = Math.Max(ib.Left + 7, Math.Min(ib.Right - 7, ib.X + (int)Math.Round(FocusX * ib.Width)));
            int fy = Math.Max(ib.Top + 7, Math.Min(ib.Bottom - 7, ib.Y + (int)Math.Round(FocusY * ib.Height)));
            using (Pen dark = new Pen(Color.FromArgb(160, 0, 0, 0), 4f))
                g.DrawEllipse(dark, fx - 6, fy - 6, 12, 12);
            using (Pen ring = new Pen(Color.FromArgb(255, 200, 50), 2f))
                g.DrawEllipse(ring, fx - 6, fy - 6, 12, 12);
        }

        void Pick(Point pt)
        {
            if (Image == null || IsFit || IsCollage) return;
            Rectangle ib = ImageBox();
            if (ib.Width <= 0 || ib.Height <= 0) return;
            FocusX = Math.Max(0, Math.Min(1, (pt.X - ib.X) / (double)ib.Width));
            FocusY = Math.Max(0, Math.Min(1, (pt.Y - ib.Y) / (double)ib.Height));
            Invalidate();
            if (FocusPicked != null) FocusPicked(this, EventArgs.Empty);
        }

        protected override void OnMouseDown(MouseEventArgs e)
        {
            base.OnMouseDown(e);
            if (e.Button == MouseButtons.Left) Pick(e.Location);
        }

        protected override void OnMouseMove(MouseEventArgs e)
        {
            base.OnMouseMove(e);
            if (e.Button == MouseButtons.Left) Pick(e.Location);
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing && fitCache != null) { fitCache.Dispose(); fitCache = null; }
            if (disposing) StopEffect();
            base.Dispose(disposing);
        }
    }
}
