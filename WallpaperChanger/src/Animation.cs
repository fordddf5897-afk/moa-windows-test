using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Threading;

namespace WallpaperChanger
{
    // 메모리 나눠 보기 (6.7.1): 재생 중인 화면들이 들고 있는 것
    public class MemStat
    {
        public long Gif, Video, Screen, Overlay;   // GIF 장면 · 영상 미리 풀어 둔 장면 · 화면 크기 사본 · 꾸미기 판
        public long GifGpu;                         // 그래픽카드에 올린 GIF 장면 (6.7.5)
        public List<string> States = new List<string>();
    }

    public class GifAnimator : IAnimator, IGpuWarm
    {
        public static GifAnimator Current;   // 기록용 (메모리 나눠 보기)
        public GifAnimator() { Current = this; }

        Dispatcher dispatcher;
        readonly Dictionary<string, GifPlayer> players = new Dictionary<string, GifPlayer>(StringComparer.OrdinalIgnoreCase);

        // 미리 풀어 두는 일 하나 (모니터 하나 몫)
        class Prepared : IReadyCheck
        {
            public GifPlan Plan;
            public Task<Built> Work;
            public bool Ready { get { return Work == null || Work.IsCompleted; } }   // 6.9.1: 다 풀렸는지 (기다리지 않고)
            public Stopwatch Clock;
            // 아래는 GIF 재생 스레드에서만 바꿈
            public GifPlayer Preview;      // 전환 효과용으로 창 없이 만든 재생 (Start 에서 창만 띄워 그대로 씀)
            public bool Claimed;           // Start 가 가져감 (또는 버림) → 더는 미리 재생을 만들지 않음
            public volatile bool WantBegin; // 전환이 시작됨 → 미리 재생도 장면 넘기기 시작
            public OverlayLayer Overlay;   // 꾸미기 (모니터마다 하나를 이어서 씀)
            public QuoteSprite Quote;      // 이번 그림의 글귀 (뒤에서 미리 그려 둠)
            public bool QuoteShown;
        }

        // 모니터마다 꾸미기 하나 (설정이 같으면 계속 같은 것: 입자가 끊기지 않게)
        readonly Dictionary<string, OverlayLayer> overlays = new Dictionary<string, OverlayLayer>(StringComparer.OrdinalIgnoreCase);

        OverlayLayer OverlayFor(MonitorInfo m, OverlaySpec spec)
        {
            if (spec == null || !spec.Any) { lock (overlays) overlays.Remove(m.Id); return null; }
            lock (overlays)
            {
                OverlayLayer o;
                if (overlays.TryGetValue(m.Id, out o) && o.W == m.Width && o.H == m.Height && o.Spec.Key() == spec.Key()) return o;
                OverlayLayer n = new OverlayLayer(m.Width, m.Height, spec);
                if (o != null && spec.HasQuote && o.QuoteText.Length > 0) n.SetQuote(n.MakeQuote(o.QuoteText));   // 지금 글귀 그대로 이어서
                overlays[m.Id] = n;
                return n;
            }
        }

        // 이번 그림의 글귀를 꾸미기에 (전환이 시작될 때 또는 재생을 시작할 때 한 번)
        static void ShowQuote(Prepared p)
        {
            if (p.Overlay == null || p.QuoteShown || !p.Work.IsCompleted) return;
            p.QuoteShown = true;
            if (!p.Overlay.Spec.HasQuote) return;
            // 못 그렸으면 지금 글귀 그대로. 6.9.7: 보여 줄 글귀가 없어진 것(파일을 비움)이면 사라지게 (예전엔 마지막 글귀가 계속 남았음)
            if (p.Quote == null && (!string.IsNullOrEmpty(p.Plan.QuoteText) || p.Overlay.QuoteText.Length == 0)) return;
            // 화면 전환과 같이: 전환 효과가 새 그림에 글귀를 넣어 같이 보여 주므로 바로 다 보이게 (전환 없이 바뀌면 서서히)
            if (p.WantBegin && p.Overlay.SyncQuotes) p.Overlay.SetQuoteSynced(p.Quote);   // 같이 나타나는 칸만 바로, 다른 칸은 평소처럼
            else p.Overlay.SetQuote(p.Quote);
        }

        // 전환 효과에 넘기는 움직이는 화면: 이전 화면(재생 중인 창) 또는 새 화면(미리 재생)
        class LiveView : ILiveScreen, ILiveTiles
        {
            readonly GifAnimator owner;
            readonly GifPlayer player;     // 이전 화면
            readonly Prepared prep;        // 새 화면
            int[] seen;
            bool all = true;

            public LiveView(GifAnimator owner, GifPlayer player, Prepared prep) { this.owner = owner; this.player = player; this.prep = prep; }

            public bool CopyChanged(byte[] dst, int width, int height, List<Rectangle> changed)
            {
                GifPlayer p = player ?? (prep != null ? prep.Preview : null);
                if (p == null) return false;
                try { return p.CopyChanged(dst, width, height, ref seen, ref all, changed); }
                catch (Exception) { return false; }
            }

            public bool PullTiles(LiveTileSet set)
            {
                GifPlayer p = player ?? (prep != null ? prep.Preview : null);
                if (p == null) return false;
                try { return p.PullTiles(set); }
                catch (Exception) { return false; }
            }

            public void Begin()
            {
                if (prep == null || prep.WantBegin) return;
                prep.WantBegin = true;
                ShowQuote(prep);   // 새 글귀는 이 모니터 전환이 시작될 때 나타남
                owner.Post(delegate { if (!prep.Claimed && prep.Preview != null) prep.Preview.Begin(); });
            }

            public OverlayLayer Overlay
            {
                get { return player != null ? player.Overlay : (prep != null ? prep.Overlay : null); }
            }

            public QuoteSprite Quote
            {
                get
                {
                    if (player != null) { OverlayLayer o = player.Overlay; return o != null ? o.CurrentQuote : null; }
                    return prep != null && prep.Work.IsCompleted ? prep.Quote : null;
                }
            }
        }

        void Post(Action a)
        {
            Dispatcher d = dispatcher;
            if (d == null) return;
            try { d.BeginInvoke((Action)delegate { try { a(); } catch (Exception ex) { Log.Write("GIF 재생 스레드 오류: " + ex.Message); } }); }
            catch (Exception) { }
        }
        class Built
        {
            public List<GifTile> Tiles = new List<GifTile>();
            public byte[] Base;
            public Color? UnderAlpha;   // 투명한 부분 뒤 색 (없으면 바탕 그림 그대로)
            public string Note = "";
            public string Shot;          // 자리만 잡았으면 만들어 둔 그림 (칸 장면이 없는 동안 화면 사본 대신)
        }

        void EnsureThread()
        {
            if (dispatcher != null) return;
            ManualResetEvent ready = new ManualResetEvent(false);
            Thread t = new Thread(delegate ()
            {
                dispatcher = Dispatcher.CurrentDispatcher;
                dispatcher.UnhandledException += delegate (object s, DispatcherUnhandledExceptionEventArgs e)   // 6.9.3: 놓친 오류가 있어도 프로그램은 그대로
                {
                    e.Handled = true;
                    Log.Write("GIF 재생 스레드 오류: " + e.Exception);
                };
                ready.Set();
                Dispatcher.Run();
            });
            t.Name = "GIF 재생";
            t.IsBackground = true;
            t.SetApartmentState(ApartmentState.STA);
            t.Start();
            ready.WaitOne();
        }

        // 6.9.2: 켤 때·다시 띄울 때 풀기를 시작하기 전에 그래픽카드 장치를 먼저 만듦 (재생 스레드에서, 재생 때와 같은 함수).
        // 6.9.1 은 모니터 풀기를 다 시작한 뒤에 재생을 시작해서 그때는 장치가 없어 영상을 CPU 로 풀었음. 못 만들면 지금처럼 CPU
        public void WarmGpu()
        {
            if (!GpuView.Wanted || GpuView.HasDevice) return;
            Stopwatch sw = Stopwatch.StartNew();
            bool ok = false;
            try
            {
                EnsureThread();
                dispatcher.Invoke((Action)delegate { ok = GpuView.Warm(); });
            }
            catch (Exception ex) { Log.Write("그래픽카드 장치를 먼저 만들지 못했어요 - " + ex.Message); return; }
            if (ok) Log.Write("영상도 처음부터 그래픽카드로 풀게 장치를 먼저 만들었어요 (" + sw.ElapsedMilliseconds + "ms)");
        }

        public bool IsAnimated(string path)
        {
            if (Photos.IsVideo(path)) return Media.Video != null;
            return Path.GetExtension(path).Equals(".gif", StringComparison.OrdinalIgnoreCase) && GifFrames.FrameCount(path) > 1;
        }

        // 아직 재생을 시작하지 않은 준비물 (같은 모니터에 새로 준비하면 이전 것은 버림: 영상 일꾼 스레드 정리)
        readonly Dictionary<string, Prepared> pending = new Dictionary<string, Prepared>(StringComparer.OrdinalIgnoreCase);

        public object Prepare(GifPlan plan)
        {
            Prepared p = new Prepared();
            p.Plan = plan;
            p.Clock = Stopwatch.StartNew();
            try { p.Overlay = OverlayFor(plan.Monitor, plan.Overlay); }
            catch (Exception ex) { Log.Write(plan.Monitor.Index + "번 모니터: 꾸미기를 준비하지 못했어요 - " + ex.Message); }
            OverlayLayer ov = p.Overlay;
            // 가려진 모니터(6.7.1): GIF·영상을 풀지 않고 자리만 (보이면 그때 풂). 바뀌는 순간 보이면 그 자리에서 풂
            bool light = false;
            try { light = LightOk(plan) && WpfTransitioner.BusyReason(plan.Monitor) != null; } catch (Exception) { }
            p.Work = Task.Factory.StartNew(() =>
            {
                Built b = null;
                if (light)
                {
                    try { b = BuildLight(plan); }
                    catch (Exception ex) { Log.Write(plan.Monitor.Index + "번 모니터: 자리만 잡기 실패, 그냥 풀어요 - " + ex.Message); }
                }
                if (b == null) b = Build(plan);
                if (ov != null && b != null)
                {
                    try { p.Quote = ov.MakeQuote(plan.QuoteText); }   // 글귀 그림도 뒤에서 미리
                    catch (Exception ex) { Log.Write(plan.Monitor.Index + "번 모니터: 글귀를 그리지 못했어요 - " + ex.Message); }
                }
                return b;
            }, TaskCreationOptions.LongRunning);
            Prepared old;
            lock (pending)
            {
                if (pending.TryGetValue(plan.Monitor.Id, out old)) Abandon(old);
                pending[plan.Monitor.Id] = p;
            }
            return p;
        }

        void Abandon(Prepared p)
        {
            p.Work.ContinueWith(t =>
            {
                if (t.Status != TaskStatus.RanToCompletion || t.Result == null) return;
                Built bt = t.Result;
                if (dispatcher == null) { foreach (GifTile tile in bt.Tiles) tile.DisposeMedia(); return; }
                Post(delegate
                {
                    if (p.Claimed) return;
                    p.Claimed = true;
                    if (p.Preview != null) { p.Preview.Dispose(); p.Preview = null; }
                    else foreach (GifTile tile in bt.Tiles) tile.DisposeMedia();
                });
            });
        }

        // 전환 효과의 새 화면: 다 풀리면 창 없이 재생을 만들어 둠 (장면 넘기기는 그 모니터 전환이 시작될 때부터)
        public ILiveScreen Preview(object prepared)
        {
            Prepared p = prepared as Prepared;
            if (p == null) return null;
            EnsureThread();
            p.Work.ContinueWith(t =>
            {
                if (t.Status != TaskStatus.RanToCompletion || t.Result == null) return;
                Built bt = t.Result;
                Post(delegate
                {
                    if (p.Claimed || p.Preview != null || bt.Base == null) return;
                    GifPlayer gp = new GifPlayer(p.Plan.Monitor, bt.Tiles, bt.Base, bt.UnderAlpha);
                    gp.Shot = bt.Shot;
                    p.Preview = gp;
                    bt.Base = null;
                    if (p.WantBegin) { gp.Begin(); ShowQuote(p); }
                });
            });
            return new LiveView(this, null, p);
        }

        // 재생 중인 화면의 꾸미기만 바꿈 (설정 창에서 저장했을 때). 보여 줄 게 남으면 true
        public bool SetOverlay(string monitorId, OverlaySpec spec, string quoteText)
        {
            GifPlayer p;
            lock (players) if (!players.TryGetValue(monitorId, out p)) return false;
            OverlayLayer o = null;
            try { o = OverlayFor(p.Monitor, spec); }
            catch (Exception ex) { Log.Write(p.Monitor.Index + "번 모니터: 꾸미기를 준비하지 못했어요 - " + ex.Message); }
            if (o != null && o.Spec.HasQuote && o.QuoteText != (quoteText ?? "")) { QuoteSprite q = o.MakeQuote(quoteText); if (q != null || string.IsNullOrEmpty(quoteText)) o.SetQuote(q); }
            bool keep = false;
            try
            {
                dispatcher.Invoke((Action)delegate
                {
                    p.SetOverlay(o);
                    keep = p.HasMedia || o != null;
                });
            }
            catch (Exception) { }
            return keep;
        }

        // 그래픽카드로 그리기를 켜거나 껐음 (설정 저장)
        public void RenderChanged()
        {
            List<GifPlayer> list;
            lock (players) list = new List<GifPlayer>(players.Values);
            foreach (GifPlayer p in list)
            {
                GifPlayer q = p;
                try { dispatcher.Invoke((Action)delegate { q.Reattach(); }); }
                catch (Exception ex) { Log.Write(q.Monitor.Index + "번 모니터: 그리는 방식을 바꾸지 못했어요 - " + ex.Message); }
            }
        }

        // 전환 효과의 이전 화면: 지금 재생 중인 것 (멈추지 않음)
        public ILiveScreen Live(string monitorId)
        {
            GifPlayer p;
            lock (players) if (!players.TryGetValue(monitorId, out p)) return null;
            if (p.Frozen || p.Asleep) return null;   // 쉬는 중이면 마지막 장면(사진)으로
            return new LiveView(this, p, null);
        }

        static Bitmap FromPixels(int[] px, int w, int h)
        {
            Bitmap b = new Bitmap(w, h, PixelFormat.Format32bppRgb);
            BitmapData d = b.LockBits(new Rectangle(0, 0, w, h), ImageLockMode.WriteOnly, PixelFormat.Format32bppRgb);
            try
            {
                for (int y = 0; y < h; y++)
                    Marshal.Copy(px, y * w, new IntPtr(d.Scan0.ToInt64() + (long)y * d.Stride), w);
            }
            finally { b.UnlockBits(d); }
            return b;
        }

        static byte[] ToBgra(Bitmap src, int w, int h)
        {
            using (Bitmap b32 = new Bitmap(w, h, PixelFormat.Format32bppArgb))
            {
                using (Graphics g = Graphics.FromImage(b32))
                {
                    g.CompositingMode = System.Drawing.Drawing2D.CompositingMode.SourceCopy;
                    g.DrawImage(src, new Rectangle(0, 0, w, h), 0, 0, src.Width, src.Height, GraphicsUnit.Pixel);
                }
                BitmapData d = b32.LockBits(new Rectangle(0, 0, w, h), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
                try
                {
                    byte[] px = new byte[w * h * 4];
                    for (int y = 0; y < h; y++)
                        Marshal.Copy(new IntPtr(d.Scan0.ToInt64() + (long)y * d.Stride), px, y * w * 4, w * 4);
                    return px;
                }
                finally { b32.UnlockBits(d); }
            }
        }

        // 재생용 영상 열기 (6.7.3): 그래픽카드로 풀 수 있으면 그쪽 (못 하게 되면 그 안에서 CPU 로 넘어감), 아니면 CPU
        internal static IVideoFeed OpenPlayFeed(string path, VideoClip c, double resumeMs)
        {
            IVideoGpu g = Media.Video as IVideoGpu;
            if (g != null && GpuVideo.Usable) return g.OpenGpuFeed(path, c.Start, c.End, c.Speed, resumeMs);
            IVideoResume rs = Media.Video as IVideoResume;
            if (rs != null && resumeMs > 0) return rs.OpenFeedAt(path, c.Start, c.End, c.Speed, resumeMs);
            return Media.Video.OpenFeed(path, c.Start, c.End, c.Speed);
        }

        // 자리만 잡아도 되는 화면: 만들어 둔 그림(첫 장면들)이 바탕이 되는 경우 (여러 칸 또는 영상 한 장). 소리를 켠 영상은 빼고
        static bool LightOk(GifPlan plan)
        {
            if (!plan.AnimateMedia || plan.Sound || string.IsNullOrEmpty(plan.Rendered) || plan.Files.Count == 0) return false;
            if (plan.Collage) return true;
            foreach (string f in plan.Files) if (!Photos.IsVideo(f)) return false;   // 한 장 GIF 는 바탕(흐린 배경)을 첫 장면으로 만들어야 해서 그냥 풂
            return true;
        }

        // 가려진 모니터 (6.7.1): 풀지 않고 칸 자리만. 크기는 Build 와 같게 (영상은 확인해 둔 크기, GIF 는 색 번호로 담을 때 크기)
        static Built BuildLight(GifPlan plan)
        {
            MonitorInfo m = plan.Monitor;
            int W = m.Width, H = m.Height;
            if (!LightOk(plan) || !File.Exists(plan.Rendered)) return null;
            Rectangle screen = new Rectangle(0, 0, W, H);
            int n = plan.Files.Count;
            List<string> gifs = new List<string>();
            HashSet<string> seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (string f in plan.Files)
                if (Path.GetExtension(f).Equals(".gif", StringComparison.OrdinalIgnoreCase) && seen.Add(f) && GifFrames.FrameCount(f) > 1)
                    gifs.Add(f);
            long gifBudget = gifs.Count > 0 ? GifFrames.MaxBytes / gifs.Count : GifFrames.MaxBytes;
            Built bt = new Built();
            Rectangle[] rects = plan.Collage ? Renderer.TileRects(W, H, n, plan.Gap) : null;
            List<string> parts = new List<string>();
            for (int i = 0; i < n; i++)
            {
                string f = plan.Files[i];
                VideoClip c = i < plan.Clips.Count ? plan.Clips[i] : null;
                bool video = c != null && Media.Video != null && Photos.IsVideo(f);
                bool gif = !video && gifs.Contains(f);
                if (!video && !gif) continue;
                int sw, sh, ow = 0, oh = 0;
                if (video)
                {
                    double sec; string err;
                    if (!Media.Video.Probe(f, out sw, out sh, out sec, out err)) return null;   // 못 열면 그냥 풀어 봄 (오류 기록은 Build 가)
                }
                else if (!GifFrames.Plan(f, gifBudget, out ow, out oh, out sw, out sh)) return null;
                Rectangle full, src;
                int pw = video ? sw : ow, ph = video ? sh : oh;
                if (plan.Collage)
                {
                    if (i >= rects.Length || rects[i].Width <= 0 || rects[i].Height <= 0) continue;
                    full = rects[i];
                    src = Renderer.CropRect(pw, ph, full.Width, full.Height, plan.FocusX, plan.FocusY);
                }
                else Renderer.Placement(pw, ph, W, H, plan.Fit, plan.FocusX, plan.FocusY, out full, out src);
                GifTile tile = GifTile.Empty(sw, sh, full, video ? (RectangleF)src : GifFrames.ToFrame(src, sw, sh, ow, oh), screen);
                tile.File = f;
                if (video)
                {
                    tile.Clip = c;
                    parts.Add("영상 " + Path.GetFileName(f) + " " + sw + "x" + sh + (c.Index > 0 ? " 구간" + c.Index + "(" + c.Describe() + ")" : " 전체"));
                }
                else
                {
                    tile.SrcOrig = src;
                    parts.Add(Path.GetFileName(f));
                }
                bt.Tiles.Add(tile);
                if (!plan.Collage) break;
            }
            if (bt.Tiles.Count == 0) return null;
            using (Bitmap rendered = new Bitmap(plan.Rendered))
                bt.Base = ToBgra(rendered, W, H);
            if (plan.Collage) bt.UnderAlpha = Renderer.GapColor(plan.Background);
            bt.Shot = plan.Rendered;
            bt.Note = string.Join(", ", parts.ToArray()) + ", 칸 " + bt.Tiles.Count + "개, 가려져 있어서 보일 때 풀어요";
            return bt;
        }

        // 기록용: 재생 중인 화면들이 들고 있는 것 (GIF 재생 스레드에서 모음, 바쁘면 건너뜀)
        public MemStat Stats()
        {
            MemStat st = new MemStat();
            Dispatcher d = dispatcher;
            if (d == null) return st;
            List<GifPlayer> list;
            lock (players) list = new List<GifPlayer>(players.Values);
            list.Sort(delegate (GifPlayer a, GifPlayer b) { return a.Monitor.Index.CompareTo(b.Monitor.Index); });
            ManualResetEvent done = new ManualResetEvent(false);
            try
            {
                d.BeginInvoke((Action)delegate
                {
                    try { foreach (GifPlayer p in list) p.AddStats(st); }
                    catch (Exception) { }
                    finally { done.Set(); }
                });
                if (!done.WaitOne(3000)) return new MemStat();
            }
            catch (Exception) { }
            return st;
        }

        // 뒤에서: GIF 들을 풀고(여러 개면 동시에), 영상은 첫 장면까지 풀어 두고, 칸 위치를 정하고, 바탕을 만듦
        static Built Build(GifPlan plan)
        {
            // 6.9.3: 준비하다 오류가 나면(그림 파일을 못 읽음 등) 먼저 연 영상·소리를 닫음 (일꾼 스레드가 남지 않게)
            List<IDisposable> opened = new List<IDisposable>();
            bool ok = false;
            try { Built b = BuildMedia(plan, opened); ok = true; return b; }
            finally { if (!ok) foreach (IDisposable d in opened) { try { d.Dispose(); } catch (Exception) { } } }
        }

        static Built BuildMedia(GifPlan plan, List<IDisposable> opened)
        {
            MonitorInfo m = plan.Monitor;
            int W = m.Width, H = m.Height;
            Rectangle screen = new Rectangle(0, 0, W, H);
            Built bt = new Built();
            int n = plan.Files.Count;

            // 영상: 칸마다 일꾼 하나 (각자 스레드라 동시에 풀림)
            IVideoFeed[] feeds = new IVideoFeed[n];
            for (int i = 0; i < n; i++)
            {
                VideoClip c = i < plan.Clips.Count ? plan.Clips[i] : null;
                if (!plan.AnimateMedia || c == null || Media.Video == null || !Photos.IsVideo(plan.Files[i])) continue;
                feeds[i] = OpenPlayFeed(plan.Files[i], c, 0);
                if (feeds[i] != null) opened.Add(feeds[i]);
            }

            // 움직이는 GIF 만 골라 메모리 한도를 나눔 (같은 파일은 한 번만 풀어서 같이 씀). 여러 개면 동시에 풂
            List<string> gifs = new List<string>();
            HashSet<string> seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (string f in plan.Files)
                if (plan.AnimateMedia && Path.GetExtension(f).Equals(".gif", StringComparison.OrdinalIgnoreCase) && seen.Add(f) && GifFrames.FrameCount(f) > 1)
                    gifs.Add(f);
            Dictionary<string, GifFrames> frames = new Dictionary<string, GifFrames>(StringComparer.OrdinalIgnoreCase);
            long gifBudget = gifs.Count > 0 ? GifFrames.MaxBytes / gifs.Count : GifFrames.MaxBytes;
            if (gifs.Count > 0)
            {
                long budget = gifBudget;
                Parallel.ForEach(gifs, new ParallelOptions { MaxDegreeOfParallelism = 3 }, f =>
                {
                    GifFrames fr = GifFrames.Load(f, budget);
                    if (fr != null) lock (frames) frames[f] = fr;
                });
            }

            List<string> parts = new List<string>();
            for (int i = 0; i < n; i++)
            {
                if (feeds[i] == null) continue;
                if (!feeds[i].WaitFirst(10000))
                {
                    string why = feeds[i].Error ?? "시간 초과";
                    if (why.Length == 0) why = "첫 장면 없음";
                    Log.Write(m.Index + "번 모니터: 영상을 재생하지 못했어요 - " + Path.GetFileName(plan.Files[i]) + " (" + why + ")");
                    feeds[i].Dispose();
                    feeds[i] = null;
                }
            }
            bool anyVideo = false;
            foreach (IVideoFeed f in feeds) if (f != null) anyVideo = true;
            bool overlayOnly = plan.Overlay != null && plan.Overlay.Any;
            if (frames.Count == 0 && !anyVideo && !overlayOnly) return null;

            Rectangle[] rects = plan.Collage ? Renderer.TileRects(W, H, n, plan.Gap) : null;
            bool soundTaken = false;
            for (int i = 0; i < n; i++)
            {
                Rectangle full, src;
                GifTile tile = null;
                if (feeds[i] != null)
                {
                    IVideoFeed f = feeds[i];
                    if (plan.Collage)
                    {
                        if (i >= rects.Length || rects[i].Width <= 0 || rects[i].Height <= 0) { f.Dispose(); continue; }
                        full = rects[i];
                        src = Renderer.CropRect(f.Width, f.Height, full.Width, full.Height, plan.FocusX, plan.FocusY);
                    }
                    else Renderer.Placement(f.Width, f.Height, W, H, plan.Fit, plan.FocusX, plan.FocusY, out full, out src);
                    tile = new GifTile(f, full, src, screen);
                    tile.Clip = plan.Clips[i];
                    tile.File = plan.Files[i];
                    VideoClip c = plan.Clips[i];
                    GpuVideoFeed gfeed = f as GpuVideoFeed;
                    string desc = "영상 " + Path.GetFileName(plan.Files[i]) + " " + f.Width + "x" + f.Height +
                                  (c.Index > 0 ? " 구간" + c.Index + "(" + c.Describe() + ")" : " 전체") +
                                  (gfeed != null && gfeed.OnGpu ? " · 그래픽카드로 풂" : "");
                    // 소리: 켠 모니터에서 첫 영상 하나만 (속도를 바꾼 구간은 소리 없음)
                    if (plan.Sound && !soundTaken)
                    {
                        if (Math.Abs(c.Speed - 1) > 0.01) desc += " · 속도를 바꾼 구간이라 소리 없음";
                        else
                        {
                            AudioFeed a = new AudioFeed(plan.Files[i], c.Start, c.End);
                            opened.Add(a);
                            if (a.WaitReady(5000)) { tile.Snd = a; soundTaken = true; desc += " · 소리 켬"; }
                            else { desc += " · 소리 없음(" + a.Error + ")"; a.Dispose(); }
                        }
                    }
                    parts.Add(desc);
                }
                else
                {
                    GifFrames fr;
                    if (!frames.TryGetValue(plan.Files[i], out fr)) continue;
                    if (plan.Collage)
                    {
                        if (i >= rects.Length || rects[i].Width <= 0 || rects[i].Height <= 0) continue;
                        full = rects[i];
                        src = Renderer.CropRect(fr.OrigWidth, fr.OrigHeight, full.Width, full.Height, plan.FocusX, plan.FocusY);
                    }
                    else Renderer.Placement(fr.OrigWidth, fr.OrigHeight, W, H, plan.Fit, plan.FocusX, plan.FocusY, out full, out src);
                    tile = new GifTile(fr, full, fr.ToFrame(src), screen);
                    tile.File = plan.Files[i];
                    tile.SrcOrig = src;
                }
                bt.Tiles.Add(tile);
                if (!plan.Collage) break;   // 한 장
            }
            if (bt.Tiles.Count == 0 && !overlayOnly) return null;

            // 바탕: 여러 장이거나 영상이면 바탕화면 그림 그대로 (움직이지 않는 칸·틈·흐린 배경)
            //       한 장 GIF 는 사진 없이 배경만 (투명한 부분 뒤에 깔림. Fit 이면 흐린 배경, Crop 이면 검정)
            //       움직이는 게 없고 꾸미기만이면 바탕화면 그림 그대로
            GifTile only = bt.Tiles.Count > 0 ? bt.Tiles[0] : null;
            if (only == null)
            {
                if (string.IsNullOrEmpty(plan.Rendered) || !File.Exists(plan.Rendered)) return null;
                using (Bitmap rendered = new Bitmap(plan.Rendered))
                    bt.Base = ToBgra(rendered, W, H);
            }
            else if (!plan.Collage && only.Fr != null)
            {
                using (Bitmap first = only.Fr.FirstFrame())
                using (Bitmap bg = Renderer.RenderBackground(first, W, H, plan.Fit, plan.Background))
                    bt.Base = ToBgra(bg, W, H);
            }
            else if (!string.IsNullOrEmpty(plan.Rendered) && File.Exists(plan.Rendered))
            {
                using (Bitmap rendered = new Bitmap(plan.Rendered))
                    bt.Base = ToBgra(rendered, W, H);
                if (plan.Collage) bt.UnderAlpha = Renderer.GapColor(plan.Background);
            }
            else
            {
                using (Bitmap first = FromPixels(only.Vid.Current, only.Vid.Width, only.Vid.Height))
                using (Bitmap bg = Renderer.RenderBackground(first, W, H, plan.Fit, plan.Background))
                    bt.Base = ToBgra(bg, W, H);
            }

            long mem = GpuView.Wanted ? 0 : (long)W * H * 4;   // 그래픽카드로 그리면 화면 사본은 필요할 때만
            foreach (KeyValuePair<string, GifFrames> kv in frames)
            {
                mem += kv.Value.Bytes;
                parts.Add(Path.GetFileName(kv.Key) + " " + kv.Value.Count + "장 " + kv.Value.Width + "x" + kv.Value.Height);
            }
            foreach (IVideoFeed f in feeds)
            {
                GpuVideoFeed gf = f as GpuVideoFeed;
                if (f != null && (gf == null || !gf.OnGpu)) mem += (long)f.Width * f.Height * 4 * 6;   // 미리 풀어 두는 장면들 (그래픽카드로 풀면 그래픽카드 메모리)
            }
            bt.Note = string.Join(", ", parts.ToArray()) + ", 칸 " + bt.Tiles.Count + "개, 메모리 약 " + (mem / 1048576) + "MB";
            return bt;
        }

        public void Start(object prepared)
        {
            Prepared p = prepared as Prepared;
            if (p == null) return;
            MonitorInfo m = p.Plan.Monitor;
            lock (pending)
            {
                Prepared cur;
                if (pending.TryGetValue(m.Id, out cur) && cur == p) pending.Remove(m.Id);
            }
            Built bt;
            double waited;
            Stopwatch sw = Stopwatch.StartNew();
            try { bt = p.Work.Result; }   // 덜 풀렸으면 여기서 기다림
            catch (Exception ex)
            {
                Exception inner = ex.InnerException ?? ex;
                Log.Write(m.Index + "번 모니터: GIF·영상을 읽지 못했어요 - " + inner.Message);
                Stop(m.Id);
                return;
            }
            waited = sw.ElapsedMilliseconds;
            if (bt == null || (bt.Tiles.Count == 0 && p.Overlay == null)) { Stop(m.Id); return; }
            EnsureThread();
            string error = null;
            GifPlayer player = null;
            bool fromPreview = false, began = false;
            dispatcher.Invoke((Action)delegate
            {
                try
                {
                    p.Claimed = true;
                    GifPlayer gp = p.Preview;
                    p.Preview = null;
                    ShowQuote(p);
                    if (gp != null)
                    {
                        // 전환 효과 안에서 이미 재생 중 → 창만 띄움 (효과 마지막 장면과 같은 그림)
                        fromPreview = true;
                        began = gp.Running;
                        gp.SetOverlay(p.Overlay);
                        if (gp.Attach()) { gp.Begin(); player = gp; }
                        else { error = gp.Error; gp.Dispose(); }
                    }
                    else if (bt.Base != null)
                    {
                        gp = new GifPlayer(m, bt.Tiles, bt.Base, bt.UnderAlpha);
                        gp.Shot = bt.Shot;
                        gp.SetOverlay(p.Overlay);
                        if (gp.Open()) player = gp;
                        else { error = gp.Error; gp.Dispose(); }
                    }
                    else error = "재생 재료가 없음";
                }
                catch (Exception ex) { error = ex.Message; }
            });
            bt.Base = null;
            // 새 창이 뜬 다음에 이전 재생을 치움 (사이에 옛 바탕화면이 번쩍 보이지 않게)
            GifPlayer old;
            lock (players)
            {
                players.TryGetValue(m.Id, out old);
                if (player != null) players[m.Id] = player;
                else players.Remove(m.Id);
            }
            if (old != null && old != player)
            {
                try { dispatcher.Invoke((Action)delegate { old.Dispose(); }); } catch (Exception) { }
            }
            if (player == null)
            {
                foreach (GifTile t in bt.Tiles) t.DisposeMedia();
                Log.Write(m.Index + "번 모니터: GIF·영상 재생 창을 만들지 못했어요" + (error != null ? " (" + error + ")" : ""));
                return;
            }
            Log.Write(m.Index + "번 모니터: " + (bt.Tiles.Count > 0 ? "움직이는 GIF·영상 재생 - " : "꾸미기만 - ") + bt.Note +
                      (p.Overlay != null ? " · 꾸미기: " + p.Overlay.Note : "") + " (미리 풀기 " + (p.Clock.ElapsedMilliseconds - waited) +
                      "ms 전에 시작, 재생 직전 기다림 " + waited + "ms" +
                      (fromPreview ? (began ? ", 전환 효과 안에서부터 재생" : ", 전환 효과 끝에 재생") : "") + ")");
        }

        public void Stop(string monitorId)
        {
            GifPlayer p;
            lock (players)
            {
                if (!players.TryGetValue(monitorId, out p)) return;
                players.Remove(monitorId);
            }
            try { dispatcher.Invoke((Action)delegate { p.Dispose(); }); } catch (Exception) { }
        }

        // 6.8.1: 없어진 모니터(전원을 끄거나 뺌)의 재생 창을 치움. 치운 수
        public int StopMissing(ICollection<string> present)
        {
            List<string> gone = new List<string>();
            lock (players) foreach (string id in players.Keys) if (!present.Contains(id)) gone.Add(id);
            foreach (string id in gone) Stop(id);
            return gone.Count;
        }

        public bool IsPlaying(string monitorId)
        {
            lock (players) return players.ContainsKey(monitorId);
        }

        public string Snapshot(string monitorId, bool keepPlaying)
        {
            GifPlayer p;
            lock (players) if (!players.TryGetValue(monitorId, out p)) return null;
            string path = Path.Combine(AppInfo.RenderDir, "gif-now-" + WebSource.Hash(monitorId) + ".jpg");
            string result = null;
            try
            {
                // 효과를 못 보여 줄 모니터(가려짐·게임 등)는 계속 재생할 필요가 없음
                if (keepPlaying && WpfTransitioner.BusyReason(p.Monitor) != null) keepPlaying = false;
                dispatcher.Invoke((Action)delegate
                {
                    if (!keepPlaying) p.Freeze();   // 장면을 넘기지 않고 GIF·영상 재료를 버림 (새 것을 풀기 전에 메모리 돌려줌)
                    p.SaveSnapshot(path);
                    result = path;
                });
            }
            catch (Exception ex) { Log.Write("GIF 장면 저장 실패: " + ex.Message); }
            GC.Collect();   // 지난번 만들고 남은 큰 재료(멈췄으면 버린 장면도)를 새 GIF·영상을 풀기 전에 돌려줌
            return result;
        }
    }
}
