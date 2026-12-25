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
    // 바탕화면 바꾸기의 뼈대: 필드 전부, 바꾸는 차례(ChangeAll), 이어서 흐르기, 꾸미기 바로 반영
    //  6.9.7: Core.cs 에서 옮김 (내용은 그대로). 필드는 처음 값이 정해지는 차례가 안 바뀌게 여기에만
    //   고르기는 EnginePick.cs, 상태(state.ini)는 EngineState.cs

    // ------------------------------------------------------------------
    // 바탕화면 바꾸기
    // ------------------------------------------------------------------
    public class MonitorState
    {
        public string LastPath = "";
        public string Rendered = "";
        public string Key = "";
        public int FxIndex = -1;   // 효과 목록에서 마지막으로 쓴 순서
        public int Tiles = 1;      // 지금 화면이 몇 칸인지 (칸마다 효과에 씀)
        public int Gap;
        public string Quotes = "";    // 글귀 칸마다 지금 보여 주는 줄 번호 ("3,0,-1")
        public string Picks = "";     // 지금 보이는 사진들 ("|" 로 구분)
    }

    // 6.8.0: 바꾸는 방식 — 보통(⏭·시간 됨: 화면 기록에 앞으로 갈 것이 있으면 그것, 없으면 새로 고름) · ⏮ 이전 · 켤 때 이어서 보기
    public enum StepMode { Normal, Back, Resume, Rejoin }   // Rejoin (6.8.1): 모니터 구성이 바뀐 뒤 지금 화면 그대로 다시 띄우기

    public partial class Engine
    {
        public IWallpaperTarget Target = new DesktopTarget();
        public ITransitioner Transitions;   // 없으면 효과 없이 바꿈
        public IAnimator Animator;          // 없으면 GIF 는 첫 장면만
        // 전환 효과가 도는 동안에도 GIF·영상 재생 (settings.ini 맨 위 LiveTransitions=false 면 예전처럼 멈췄다가 효과 뒤에 재생)
        static bool LiveTransitions
        {
            get { return !string.Equals(ConfigStore.RootValue("LiveTransitions", "true"), "false", StringComparison.OrdinalIgnoreCase); }
        }
        public int JpegQuality = 92;
        public long RenderCacheBytes = 800L * 1024 * 1024;
        public long WebCacheBytes = 1024L * 1024 * 1024;
        readonly Random rng = new Random();
        readonly object gate = new object();
        readonly FolderIndex folders = new FolderIndex();

        class Source
        {
            public List<string> Items = new List<string>();
            public Func<string, string> Resolve;   // 항목 -> 내 컴퓨터의 사진 파일 (실패하면 null)
            public bool DirectOnly;                // 사진 주소 하나 (여러 장 불가)
        }

        // 목록/페이지 사진을 필요할 때만 받기. 한 번 바꿀 때 새로 받는 건 최대 12장
        class ItemFetcher
        {
            public string SourceUrl;
            public int Budget = 12;
            readonly Dictionary<string, string> memo = new Dictionary<string, string>();

            public string Resolve(string item)
            {
                string p;
                if (memo.TryGetValue(item, out p)) return p;
                p = WebSource.CachedItem(SourceUrl, item);
                if (p == null && Budget > 0)
                {
                    Budget--;
                    p = WebSource.DownloadItem(SourceUrl, item);
                }
                memo[item] = p;
                return p;
            }
        }

        static string Same(string s) { return s; }

        // 하나라도 바꾸는 데 성공하면 true. 동시에 두 번 돌지 않음
        public bool ChangeAll(StoredConfig cfg, bool skipIfSame, int onlyMonitor)
        {
            return ChangeAll(cfg, skipIfSame, onlyMonitor, null);
        }

        // startAt: 정각 맞춤일 때 화면이 바뀌기 시작할 시각. 그 전에 사진 고르기·만들기·GIF 풀기를 끝내 두고 그 시각에 효과 시작
        public bool ChangeAll(StoredConfig cfg, bool skipIfSame, int onlyMonitor, DateTime? startAt)
        {
            return ChangeAll(cfg, skipIfSame, onlyMonitor, startAt, StepMode.Normal);
        }

        public bool ChangeAll(StoredConfig cfg, bool skipIfSame, int onlyMonitor, DateTime? startAt, StepMode mode)
        {
            return ChangeAll(cfg, skipIfSame, onlyMonitor, startAt, mode, null);
        }

        // 6.9.0: onlyIds = 이번에 바꿀 모니터 (모니터마다 간격이 다를 때 그 시각에 바뀌는 모니터만). null = 모두
        public bool ChangeAll(StoredConfig cfg, bool skipIfSame, int onlyMonitor, DateTime? startAt, StepMode mode, ICollection<string> onlyIds)
        {
            lock (gate)
            {
                onlyIdsNow = onlyIds;
                stepMode = mode;
                startAtNow = startAt;
                startWaited = false;
                prepClock = System.Diagnostics.Stopwatch.StartNew();
                Interlocked.Increment(ref MemInfo.Changing);
                MemInfo.LastChangeStart = DateTime.Now;
                try { return ChangeAllLocked(cfg, skipIfSame, onlyMonitor); }
                finally
                {
                    onlyIdsNow = null;
                    subsetNote = "";
                    stepMode = StepMode.Normal;
                    startAtNow = null;
                    MemInfo.LastChangeEnd = DateTime.Now;
                    Interlocked.Decrement(ref MemInfo.Changing);
                }
            }
        }

        // 6.8.1: 모니터 구성이 바뀐 뒤 (모니터 전원을 끄거나 켬·뺌·꽂음 — 윈도우는 끈 모니터를 빼 버림)
        //  새로 고르지 않고 지금 화면의 GIF·영상만 새 자리에 다시 띄움. 빠진 모니터의 재생은 치움
        public bool Rejoin(StoredConfig cfg)
        {
            lock (gate)
            {
                GifAnimator ga = Animator as GifAnimator;
                MonitorInfo[] nowMons = null;
                try { nowMons = Target.GetMonitors(); } catch (Exception) { nowMons = null; }
                if (ga != null && nowMons != null)
                {
                    try
                    {
                        HashSet<string> ids = new HashSet<string>();
                        foreach (MonitorInfo m in nowMons) ids.Add(m.Id);
                        int n = ga.StopMissing(ids);
                        if (n > 0) Log.Write("빠진 모니터 " + n + "개의 재생을 치웠어요");
                    }
                    catch (Exception ex) { Log.Write("빠진 모니터 정리 오류: " + ex.Message); }
                }
                // 6.9.0: 잠깐 모니터가 하나도 없을 때 (모두 끈 뒤 다시 켜는 사이) — 다시 들어오면 그때 이어서 띄움
                if (nowMons != null && nowMons.Length == 0) { Log.Write("모니터가 다시 들어오면 이어서 띄워요"); return true; }
                return ChangeAll(cfg, true, 0, null, StepMode.Rejoin);
            }
        }

        DateTime? startAtNow;
        bool startWaited;
        StepMode stepMode = StepMode.Normal;
        ICollection<string> onlyIdsNow;   // 6.9.0
        string subsetNote = "";           // 6.9.0: "정각 …에 바꿈 - 1·3번 모니터"

        // 화면 기록의 한 칸을 다시 보여 줄 수 있는지: 다시 안 보기로 한 것만 있거나, 내 PC 파일이 다 없어졌으면 건너뜀
        static bool CanShowAgain(ShowHistory.Entry e)
        {
            lock (skipUntil)
            {
                DateTime until;
                if (skipUntil.TryGetValue(e.Picks, out until)) { if (DateTime.UtcNow < until) return false; skipUntil.Remove(e.Picks); }
            }
            foreach (string it in VisibleItems(e))
            {
                string f = VideoClips.FileOf(it);
                if (Photos.IsVideo(f) && VideoClips.IsBad(f)) continue;   // 6.9.7: 못 연 영상
                if (!LooksLocal(f) || File.Exists(f)) return true;   // 인터넷 사진은 받아 둔 것이 있으면 보여 줌 (없으면 그때 건너뜀)
            }
            return false;
        }

        // 6.9.7: 보여 주려다 안 된 기록 칸 → 10분 동안 건너뜀
        static readonly Dictionary<string, DateTime> skipUntil = new Dictionary<string, DateTime>(StringComparer.OrdinalIgnoreCase);

        static List<string> VisibleItems(ShowHistory.Entry e)
        {
            List<string> l = new List<string>();
            HashSet<string> hidden = PhotoPrefs.Hidden;
            foreach (string it in e.Items) if (it.Length > 0 && !hidden.Contains(it)) l.Add(it);
            return l;
        }

        static bool LooksLocal(string p)
        {
            return p.Length > 2 && (p[1] == ':' || p.StartsWith("\\\\", StringComparison.Ordinal) || p[0] == '/');   // / 는 리눅스 시험용 (윈도우에선 안 나옴)
        }
        System.Diagnostics.Stopwatch prepClock = new System.Diagnostics.Stopwatch();
        static long lastPrepMs = 4000;

        // 정각 몇 ms 전에 준비를 시작하면 되는지 (지난번 준비 시간 + 여유, 3~20초)
        public static int SuggestedLeadMs
        {
            get { return (int)Math.Max(3000, Math.Min(20000, lastPrepMs * 1.3 + 1500)); }
        }

        static int MaxWaitMs = 60000;   // 6.9.7: 기다리는 사이 PC 시계가 뒤로 가도 1분까지만 (준비는 길어야 20초 전에 시작함)

        // 화면을 처음 바꾸기 직전에 한 번: 정각까지 기다림
        void WaitForStart()
        {
            if (startAtNow == null || startWaited) return;
            startWaited = true;
            lastPrepMs = prepClock.ElapsedMilliseconds;
            DateTime at = startAtNow.Value;
            // 6.7.6: 준비하며 생긴 버린 재료(사진 풀기·자르기 중간 버퍼)를 정각을 기다리는 틈에 돌려줌
            //  → 전환 효과 동안 그 위에 새 재료가 쌓이지 않아 최고치가 낮아짐. 틈이 짧으면(0.8초 안쪽) 하지 않음
            if ((at - DateTime.Now).TotalMilliseconds > 800) TidyBeforeStart();
            System.Diagnostics.Stopwatch waited = System.Diagnostics.Stopwatch.StartNew();
            while (true)
            {
                double left = (at - DateTime.Now).TotalMilliseconds;
                if (left <= 0) break;
                if (waited.ElapsedMilliseconds >= MaxWaitMs) { Log.Write("PC 시계가 바뀐 것 같아서 더 기다리지 않고 바꿔요"); break; }
                Thread.Sleep((int)Math.Max(1, Math.Min(left, 200)));
            }
            double late = (DateTime.Now - at).TotalSeconds;
            Log.Write("정각 " + at.ToString("HH:mm:ss") + "에 바꿈" + subsetNote + " (준비 " + (lastPrepMs / 1000.0).ToString("0.0") + "초" +
                      (late > 0.3 ? ", 준비가 늦어 " + late.ToString("0.0") + "초 늦음" : "") + ")");
        }

        public static long MemBefore;   // 바꾸기 시작할 때 프로그램 메모리 (작업 관리자 기준, 기록용)

        // 방주 정리기 사진 정보를 쓸지 (설정 맨 위 UseBangjuInfo, 기본 켬). 바꿀 때마다 한 번 읽음
        public bool UseBangju = true;

        // 큰 객체를 옮기지는 않음 (옮기면 오래 멈춰서 재생 중인 영상이 끊길 수 있음). 비운 자리를 전환 효과 재료가 다시 씀
        static void TidyBeforeStart()
        {
            try { GC.Collect(); }
            catch (Exception) { }
        }

        bool ChangeAllLocked(StoredConfig cfg, bool skipIfSame, int onlyMonitor)
        {
            UseBangju = cfg.UseBangju;
            long memShown, memCommitted;
            if (MemInfo.Read(out memShown, out memCommitted)) MemBefore = memShown;
            MonitorInfo[] monitors;
            try { monitors = Target.GetMonitors(); }
            catch (Exception ex) { Log.Write("모니터 목록을 읽지 못했습니다: " + ex.Message); return false; }
            if (monitors.Length == 0) { Log.Write("연결된 모니터를 찾지 못했습니다."); return false; }

            Directory.CreateDirectory(AppInfo.RenderDir);
            Dictionary<string, MonitorState> state = LoadState();
            List<string> used = new List<string>();
            bool anyOk = false;
            bool usedWeb = false;
            // 6.9.0: 이번 시각에 바뀌는 모니터만 (모니터마다 간격이 다를 때)
            List<int> subset = new List<int>();
            if (onlyIdsNow != null) foreach (MonitorInfo m in monitors) if (onlyIdsNow.Contains(m.Id)) subset.Add(m.Index);
            if (onlyIdsNow != null) subsetNote = " - " + (subset.Count > 0 ? ChangeClock.Numbers(subset) + " 모니터" : "바꿀 모니터 없음");
            // 모니터끼리 이어서 흐르기: 한꺼번에 바꿀 때만 (6.9.0: 같은 시각에 바뀌는 모니터가 둘 이상일 때). 효과는 다 모은 뒤 한 번에
            bool flow = Transitions != null && onlyMonitor <= 0 && cfg.Flow != "Off" && monitors.Length > 1 && (onlyIdsNow == null || subset.Count > 1);
            List<FlowJob> flowJobs = new List<FlowJob>();
            List<Action> deferredWalls = new List<Action>();
            List<object> readyStarts = new List<object>();   // 6.9.1: 켤 때·모니터 구성 바뀜 — 먼저 풀린 모니터부터 띄움
            bool gpuWarmed = false;                          // 6.9.2: 그 전에 그래픽카드 장치를 한 번 먼저

            bool anyHeld = false;
            foreach (MonitorInfo m in monitors)
            {
                if (onlyMonitor > 0 && m.Index != onlyMonitor) continue;
                if (onlyIdsNow != null && !onlyIdsNow.Contains(m.Id)) continue;   // 6.9.0: 이번엔 안 바뀌는 모니터
                System.Diagnostics.Stopwatch monAll = System.Diagnostics.Stopwatch.StartNew();   // 6.9.2: 이어서 보기 준비 시간 (기록용, 기록 읽기부터)
                // 이 모니터만 멈춤·방해 금지: 사진은 그대로 (이 모니터를 콕 집어 바꾸라고 하면 바꿈)
                if (onlyMonitor <= 0 && stepMode != StepMode.Rejoin && MonitorHold.PhotoHeld(m.Id)) { anyHeld = true; continue; }
                string label = m.Index + "번 모니터";
                MonitorSetting ms = cfg.For(m);
                MonitorState prev;
                if (!state.TryGetValue(m.Id, out prev)) prev = new MonitorState();
                // 6.8.0: 화면 기록 (⏮ 이전 · ⏭ 기록에서 다시 앞으로 · 켤 때 이어서 보기). 기록이 없으면 지금 화면으로 첫 칸
                ShowHistory.Seed(m.Id, prev.Picks, prev.Quotes);
                int histAt;
                ShowHistory.Entry forced;
                if (stepMode == StepMode.Back)
                {
                    forced = ShowHistory.FindBack(m.Id, CanShowAgain, out histAt);
                    if (forced == null) { Log.Write(label + ": 더 앞의 화면이 없어요"); continue; }
                }
                else if (stepMode == StepMode.Resume || stepMode == StepMode.Rejoin)
                {
                    forced = ShowHistory.Current(m.Id, out histAt);
                    if (forced != null && !CanShowAgain(forced)) forced = null;
                    // 6.8.1: 모니터 구성이 바뀐 뒤에는 새로 고르지 않음 (처음 보는 모니터는 다음 바꿀 때)
                    if (forced == null && stepMode == StepMode.Rejoin) { Log.Write(label + ": 이어서 볼 화면이 없어서 다음 바꿀 때 골라요"); continue; }
                }
                else forced = ShowHistory.FindForward(m.Id, CanShowAgain, out histAt);
                System.Diagnostics.Stopwatch monClock = System.Diagnostics.Stopwatch.StartNew();   // 6.7.6: 모니터마다 준비 시간 (기록용)
                long pickMs = 0, drawMs = 0, playMs = 0;
                long scanMs = 0, chooseMs = 0, stillMs = 0;   // 6.7.8: 고르기 안에서 폴더 읽기 · 고르기(방주 사진 정보 포함) · 영상 장면 사진
                long resumePrepMs = 0;                         // 6.9.2: 이어서 보기·다시 띄우기의 재생 준비(Prepare) 시간

                try
                {
                    if (ms.Source == "Url") usedWeb = true;
                    bool collage = false;
                    List<string> files = new List<string>();
                    List<string> okPicks = new List<string>();
                    List<VideoClip> clips = new List<VideoClip>();
                    List<string> stills = new List<string>();
                    bool noSource = false;
                    Source src = null;
                    bool gotSource = false;
                    // 못 여는 영상이 뽑히면 빼고 한 번 더 고름
                    for (int attempt = 0; attempt < 3; attempt++)
                    {
                        long t0 = monClock.ElapsedMilliseconds;
                        if (!gotSource || forced == null) src = GetSource(ms, label, prev.LastPath);
                        gotSource = true;
                        scanMs += monClock.ElapsedMilliseconds - t0;
                        if (src == null && forced == null) { noSource = true; break; }
                        Func<string, string> resolve = src != null ? src.Resolve : Same;
                        t0 = monClock.ElapsedMilliseconds;

                        List<string> picks;
                        if (forced != null)
                        {
                            picks = VisibleItems(forced);   // 기록에 있던 그 사진들 그대로 (칸 수도 그때처럼)
                            collage = picks.Count > 1;
                        }
                        else if (src.DirectOnly)
                        {
                            picks = new List<string>(src.Items);
                            collage = false;
                        }
                        else picks = Choose(src.Items, ms, m, prev.LastPath, used, label, src.Resolve, out collage);
                        chooseMs += monClock.ElapsedMilliseconds - t0;
                        t0 = monClock.ElapsedMilliseconds;

                        files = new List<string>();
                        okPicks = new List<string>();
                        foreach (string p in picks)
                        {
                            // 6.9.7: 기록에 있는 내 PC 파일은 지금 출처(인터넷 주소 등)와 상관없이 그 파일 그대로
                            string f = forced != null && LooksLocal(p) ? VideoClips.FileOf(p) : resolve(p);
                            if (f != null && File.Exists(f)) { files.Add(f); okPicks.Add(p); }
                        }
                        if (files.Count < 2) collage = false;
                        if (!collage && files.Count > 1) { files = files.GetRange(0, 1); okPicks = okPicks.GetRange(0, 1); }

                        // 영상: 구간 첫 장면을 사진처럼 씀 (바탕화면 그림·전환 효과용). 못 여는 영상은 빼고 다음부터 안 고름
                        clips = new List<VideoClip>();
                        stills = new List<string>();
                        bool dropped = false;
                        for (int i = 0; i < files.Count; i++)
                        {
                            if (!Photos.IsVideo(files[i])) { clips.Add(null); stills.Add(files[i]); continue; }
                            VideoClip vc = VideoClips.ClipOf(okPicks[i]);
                            string verr;
                            string still = VideoStills.Get(files[i], vc.Start, out verr);
                            if (still == null)
                            {
                                VideoClips.MarkBad(files[i], verr ?? "알 수 없는 오류");
                                files.RemoveAt(i); okPicks.RemoveAt(i); i--;
                                dropped = true;
                                continue;
                            }
                            clips.Add(vc);
                            stills.Add(still);
                        }
                        stillMs += monClock.ElapsedMilliseconds - t0;
                        if (files.Count == 0 && forced != null)
                        {
                            // 6.9.7: 기록의 이 칸은 지금 보여 줄 수 없음 (안 열리는 영상·못 받는 사진) → 같은 방향의 다음 칸, 더 없으면 새로 고름
                            //  (예전엔 바꿀 때마다 같은 칸만 다시 해 봐서, 그 모니터가 더는 안 바뀌고 ⏮ 도 거기서 막혔음)
                            Log.Write(label + ": 기록에 있던 화면을 지금은 보여 줄 수 없어서 건너뛰어요 - " + Names(VisibleItems(forced)));
                            lock (skipUntil) skipUntil[forced.Picks] = DateTime.UtcNow.AddMinutes(10);
                            bool more = monClock.ElapsedMilliseconds < 15000;   // 받기를 오래 기다렸으면 그만 찾음
                            if (stepMode == StepMode.Back) forced = more ? ShowHistory.FindBack(m.Id, CanShowAgain, out histAt) : null;
                            else if (stepMode == StepMode.Normal) forced = more ? ShowHistory.FindForward(m.Id, CanShowAgain, out histAt) : null;
                            else forced = null;
                            if (forced == null && (stepMode == StepMode.Back || stepMode == StepMode.Rejoin)) break;
                            attempt = -1;   // 다시 처음부터
                            continue;
                        }
                        if (files.Count > 0 || !dropped) break;
                    }
                    if (noSource) continue;
                    if (files.Count == 0)
                    {
                        Log.Write(label + (stepMode == StepMode.Back ? ": 더 앞의 화면이 없어요" :
                                           stepMode == StepMode.Rejoin ? ": 이어서 볼 화면이 없어서 다음 바꿀 때 골라요" : ": 쓸 수 있는 사진을 찾지 못했어요."));
                        continue;
                    }
                    if (files.Count < 2) collage = false;
                    pickMs = monClock.ElapsedMilliseconds;

                    double fx, fy;
                    FocusParser.TryParse(ms.Focus, out fx, out fy);
                    string key = RenderKey(files, clips, m, ms, collage);
                    bool gif = false;
                    if (Animator != null && ms.AnimateGif)
                        foreach (string fl in files) if (Animator.IsAnimated(fl)) { gif = true; break; }
                    bool overlayOn = Animator != null && ms.Overlay.Any;   // 꾸미기가 있으면 움직이는 게 없어도 재생 창을 씀
                    if (overlayOn) gif = true;
                    // 6.8.1: 모니터 구성이 바뀐 뒤: 크기가 그대로인 화면만 다시 띄움 (크기가 바뀌었으면 그리기는 다음 바꿀 때)
                    if (stepMode == StepMode.Rejoin && !(prev.Key == key && !string.IsNullOrEmpty(prev.Rendered) && File.Exists(prev.Rendered)))
                    {
                        Log.Write(label + ": 화면 크기가 달라져서 다음 바꿀 때 새로 그려요");
                        continue;
                    }
                    if (skipIfSame && prev.Key == key && SafeFile.ImageComplete(prev.Rendered))   // 6.9.7: 저장하다 꺼져 잘린 그림이면 다시 그림
                    {
                        // 그대로인 화면: GIF 재생만 맞춰 줌 (프로그램을 다시 켰을 때 등)
                        if (Animator != null)
                        {
                            string quoteNow = QuotePick.TextAt(ms.Overlay, QuotePick.Ensure(ms.Overlay, QuotePick.Parse(prev.Quotes)));
                            // Rejoin: 재생 중이어도 새 자리로 다시 띄움 (새 창이 뜬 다음에 옛 창을 치움)
                            if (gif && (!Animator.IsPlaying(m.Id) || stepMode == StepMode.Rejoin))
                            {
                                GifPlan gp0 = MakePlan(m, ms, files, clips, collage, prev.Rendered, fx, fy);
                                gp0.QuoteText = quoteNow;
                                if ((stepMode == StepMode.Resume || stepMode == StepMode.Rejoin) && !gpuWarmed)
                                {
                                    gpuWarmed = true;
                                    IGpuWarm warm = Animator as IGpuWarm;
                                    if (warm != null) warm.WarmGpu();
                                }
                                long prep0 = monClock.ElapsedMilliseconds;
                                object pre = Animator.Prepare(gp0);
                                resumePrepMs = monClock.ElapsedMilliseconds - prep0;
                                // 6.9.1: 이어서 보기·다시 띄우기는 모든 모니터 풀기를 먼저 시작해 두고 아래에서 풀린 차례로 띄움
                                if (pre != null && (stepMode == StepMode.Resume || stepMode == StepMode.Rejoin)) readyStarts.Add(pre);
                                else if (pre != null) Animator.Start(pre);
                            }
                            else if (gif && Animator.IsPlaying(m.Id))
                            {
                                if (!Animator.SetOverlay(m.Id, overlayOn ? ms.Overlay : null, quoteNow)) Animator.Stop(m.Id);
                            }
                            else if (!gif && Animator.IsPlaying(m.Id)) Animator.Stop(m.Id);
                        }
                        if (forced != null) ShowHistory.MoveTo(m.Id, histAt, null);
                        string resumeTimes = ResumeTimes(monAll.ElapsedMilliseconds, monAll.ElapsedMilliseconds - monClock.ElapsedMilliseconds, scanMs, chooseMs, stillMs, resumePrepMs);
                        if (stepMode == StepMode.Resume) Log.Write(label + ": 끄기 전 화면 이어서 보기 - " + (collage ? okPicks.Count + "장 나란히 - " + Names(okPicks) : okPicks[0]) + resumeTimes);
                        else if (stepMode == StepMode.Rejoin) Log.Write(label + ": 모니터 구성이 바뀌어서 지금 화면 다시 띄움 - " + (collage ? okPicks.Count + "장 나란히 - " + Names(okPicks) : okPicks[0]) + resumeTimes);
                        used.AddRange(okPicks);
                        anyOk = true;
                        continue;
                    }

                    // 같은 사진·같은 설정으로 전에 만든 화면이 있으면 그대로 다시 씀 (디스크 쓰기 줄이기)
                    string outPath = Path.Combine(AppInfo.RenderDir, WebSource.Hash(key) + ".jpg");
                    bool reused = SafeFile.ImageComplete(outPath);   // 6.9.7: 있기만 한 게 아니라 끝까지 저장된 것만
                    if (reused)
                    {
                        try { File.SetLastWriteTimeUtc(outPath, DateTime.UtcNow); } catch (Exception) { }
                    }
                    else if (collage)
                        Renderer.RenderCollage(stills.ToArray(), outPath, m.Width, m.Height, ms.TileGap, fx, fy, ms.Background, JpegQuality);
                    else
                        Renderer.Render(stills[0], outPath, m.Width, m.Height, ms.Fit, fx, fy, ms.Background, JpegQuality);
                    drawMs = monClock.ElapsedMilliseconds;

                    // GIF·영상이 움직이는 중이면 지금 보이는 장면에서 전환 시작 (효과가 도는 동안에도 계속 재생)
                    // (효과가 없거나 끈 경우엔 예전처럼 멈추고 장면을 먼저 버려서 메모리를 아낌)
                    string fromImg = prev.Rendered;
                    ILiveScreen liveFrom = null;
                    bool live = LiveTransitions && Transitions != null && ms.Transition != "None";
                    if (Animator != null && Animator.IsPlaying(m.Id))
                    {
                        // 정각 맞춤이면 정각까지 몇 초 동안 이전 화면이 계속 보이므로 멈추지 않음
                        string snap = Animator.Snapshot(m.Id, live || startAtNow != null);
                        if (snap != null) { fromImg = snap; if (live) liveFrom = Animator.Live(m.Id); }
                    }
                    string monitorId = m.Id, target = outPath;
                    IAnimator anim = Animator;
                    // 글귀: 그림이 바뀔 때마다 다음 글귀
                    int[] quoteIndex = QuotePick.Parse(prev.Quotes);
                    string quoteText = null;
                    if (overlayOn && ms.Overlay.HasQuote)
                    {
                        if (forced != null && !string.IsNullOrEmpty(forced.Quotes))
                            quoteIndex = QuotePick.Ensure(ms.Overlay, QuotePick.Parse(forced.Quotes));   // 기록에서 다시 보여 줄 땐 그때 글귀
                        else lock (rng) quoteIndex = QuotePick.Next(ms.Overlay, quoteIndex, rng);   // 칸마다 다음 줄
                        quoteText = QuotePick.TextAt(ms.Overlay, quoteIndex);
                    }
                    // 새 GIF·영상은 바로 뒤에서 풀기 시작 → 다 풀리면 전환 효과 안에서부터 재생
                    GifPlan plan = gif ? MakePlan(m, ms, files, clips, collage, outPath, fx, fy) : null;
                    if (plan != null) plan.QuoteText = quoteText;
                    object gifReady = gif ? anim.Prepare(plan) : null;
                    playMs = monClock.ElapsedMilliseconds;
                    Action setWall = delegate
                    {
                        // 새 재생 창을 효과 창 위에 먼저 띄우고(효과 마지막 장면과 같은 그림) 이전 재생을 치움 → 그다음 진짜 바탕화면
                        if (gifReady != null)
                        {
                            try { anim.Start(gifReady); }
                            catch (Exception ex) { Log.Write(label + ": GIF 재생 시작 오류 - " + ex.Message); try { anim.Stop(monitorId); } catch (Exception) { } }
                        }
                        else if (anim != null) anim.Stop(monitorId);
                        Target.SetWallpaper(monitorId, target);
                    };
                    // 무작위 = 효과 목록에서 고름
                    string effect = ms.Transition;
                    int fxIndex = prev.FxIndex;
                    if (effect == "Random") effect = TransitionFx.Pick(ms.Playlist, ms.PlaylistOrder, ref fxIndex);

                    bool shown = false;
                    bool canFx = Transitions != null && effect != "None" && !string.IsNullOrEmpty(fromImg) &&
                                 File.Exists(fromImg) && !string.Equals(fromImg, outPath, StringComparison.OrdinalIgnoreCase);

                    // 여러 장이면 칸마다 따로 (설정에 따라). 칸 수가 달라지면 칸이 많은 쪽 경계로 화면을 나눔
                    int newTiles = collage ? files.Count : 1;
                    FxTiles tiles = canFx ? PlanTiles(ms, m, newTiles, prev, effect, cfg.Flow, ref fxIndex) : null;
                    ILiveScreen liveTo = live && canFx && gifReady != null ? anim.Preview(gifReady) : null;
                    long readyMs = monClock.ElapsedMilliseconds;   // 여기까지가 준비 (아래는 정각 기다리기·전환 효과)
                    if (canFx && flow)
                    {
                        FlowJob job = new FlowJob();
                        job.Monitor = m; job.From = fromImg; job.To = outPath; job.Label = label;
                        job.Effect = effect; job.Direction = ms.Direction; job.DurationMs = ms.TransitionMs;
                        job.Tiles = tiles;
                        job.LiveFrom = liveFrom; job.LiveTo = liveTo;
                        job.SetWallpaper = setWall;
                        flowJobs.Add(job);
                        shown = true;   // 아래에서 한꺼번에
                    }
                    else if (canFx)
                    {
                        bool setDone = false;
                        WaitForStart();
                        try
                        {
                            shown = Transitions.Play(m, fromImg, outPath, effect, ms.Direction, ms.TransitionMs,
                                                     delegate { setDone = true; setWall(); }, tiles, liveFrom, liveTo);
                        }
                        catch (Exception ex)
                        {
                            Log.Write(label + ": 전환 효과 오류 - " + ex.Message);
                            shown = setDone;
                        }
                    }
                    if (!shown)
                    {
                        // 정각 맞춤 + 이어서 흐르기: 효과 없이 바꾸는 모니터도 정각에 같이 (다른 모니터 준비를 막지 않게 모아 둠)
                        if (startAtNow != null && flow) deferredWalls.Add(setWall);
                        else { WaitForStart(); setWall(); }
                    }

                    used.AddRange(okPicks);
                    MonitorState ns = new MonitorState();
                    ns.LastPath = okPicks[okPicks.Count - 1];
                    ns.Rendered = outPath;
                    ns.Key = key;
                    ns.FxIndex = fxIndex;
                    ns.Tiles = newTiles;
                    ns.Gap = ms.TileGap;
                    ns.Quotes = QuotePick.Join(quoteIndex);
                    ns.Picks = string.Join("|", okPicks.ToArray());
                    state[m.Id] = ns;
                    if (forced != null) ShowHistory.MoveTo(m.Id, histAt, ns.Quotes);
                    else ShowHistory.Push(m.Id, ns.Picks, ns.Quotes);
                    anyOk = true;
                    Log.Write(label + " (" + m.Width + "x" + m.Height + "): " +
                              (collage ? okPicks.Count + "장 나란히 - " + Names(okPicks) : okPicks[0]) +
                              (reused ? " [만들어 둔 화면 다시 씀]" : "") +
                              (forced == null ? "" : stepMode == StepMode.Back ? " [앞 화면으로]" : stepMode == StepMode.Resume ? " [끄기 전 화면]" : " [기록에서 다음 화면]") +
                              (tiles != null ? " · " + tiles.Describe() :
                               (ms.Transition == "Random" && canFx ? " · 효과 목록에서: " + TransitionFx.Name(effect) : "")) +
                              PrepText(pickMs, drawMs, playMs, readyMs, scanMs, chooseMs, stillMs));
                }
                catch (Exception ex)
                {
                    Log.Write(label + " 오류: " + ex.Message);
                }
            }

            if (readyStarts.Count > 0) StartInReadyOrder(readyStarts);
            if (flowJobs.Count > 0 || deferredWalls.Count > 0) WaitForStart();
            foreach (Action a in deferredWalls)
            {
                try { a(); }
                catch (Exception ex) { Log.Write("바탕화면 바꾸기 오류: " + ex.Message); }
            }
            if (flowJobs.Count > 0) RunFlow(flowJobs, cfg.Flow);

            SaveState(state);
            ShowHistory.Save();
            HashSet<string> keep = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (MonitorState s in state.Values) keep.Add(s.Rendered);
            TrimFolder(AppInfo.RenderDir, RenderCacheBytes, 600, keep);
            if (usedWeb) TrimFolder(AppInfo.WebDir, WebCacheBytes, 1500, null);
            return anyOk || anyHeld;
        }

        // 6.9.1: 켤 때 이어서 보기·모니터 구성 바뀜 — 모니터마다 풀기는 이미 함께 시작됨. 먼저 다 풀린 모니터부터 띄움
        //  (예전엔 모니터 차례대로 풀고 띄워서, 로그인 때 2번 GIF 가 12.8초 풀리는 동안 3번도 기다림 — 18일 22:07 기록)
        void StartInReadyOrder(List<object> list)
        {
            System.Diagnostics.Stopwatch sw = System.Diagnostics.Stopwatch.StartNew();
            while (list.Count > 0)
            {
                int pick = -1;
                for (int i = 0; i < list.Count; i++)
                {
                    IReadyCheck r = list[i] as IReadyCheck;
                    if (r == null || r.Ready) { pick = i; break; }
                }
                if (pick < 0)
                {
                    if (sw.ElapsedMilliseconds < 60000) { Thread.Sleep(30); continue; }
                    pick = 0;   // 너무 오래 걸리면 예전처럼 차례대로 (Start 가 다 풀릴 때까지 기다림)
                }
                object pre = list[pick];
                list.RemoveAt(pick);
                try { Animator.Start(pre); }
                catch (Exception ex) { Log.Write("재생 시작 오류: " + ex.Message); }
            }
        }

        // 설정 창에서 꾸미기를 바꿨을 때: 바탕화면은 그대로 두고 꾸미기만 바로 반영
        public void ApplyOverlays(StoredConfig cfg)
        {
            if (Animator == null) return;
            lock (gate)
            {
                MonitorInfo[] monitors;
                try { monitors = Target.GetMonitors(); } catch (Exception) { return; }
                Dictionary<string, MonitorState> state = LoadState();
                foreach (MonitorInfo m in monitors)
                {
                    try
                    {
                        MonitorSetting ms = cfg.For(m);
                        MonitorState prev;
                        if (!state.TryGetValue(m.Id, out prev)) prev = new MonitorState();
                        bool want = ms.Overlay.Any;
                        // 새로 켠 글귀 칸은 첫 줄부터
                        int[] qi = QuotePick.Ensure(ms.Overlay, QuotePick.Parse(prev.Quotes));
                        string quote = QuotePick.TextAt(ms.Overlay, qi);
                        string qs = QuotePick.Join(qi);
                        if (want && qs != prev.Quotes) { prev.Quotes = qs; state[m.Id] = prev; }
                        if (Animator.IsPlaying(m.Id))
                        {
                            if (!Animator.SetOverlay(m.Id, want ? ms.Overlay : null, quote)) Animator.Stop(m.Id);
                        }
                        else if (want && !string.IsNullOrEmpty(prev.Rendered) && File.Exists(prev.Rendered))
                        {
                            GifPlan p = new GifPlan();
                            p.Monitor = m; p.Rendered = prev.Rendered; p.Fit = ms.Fit; p.Background = ms.Background;
                            p.AnimateMedia = false;   // 지금 바탕화면 그대로 + 꾸미기 (GIF·영상은 다음 변경 때부터)
                            p.Overlay = ms.Overlay.Clone();
                            p.QuoteText = quote;
                            object pre = Animator.Prepare(p);
                            if (pre != null) Animator.Start(pre);
                        }
                        if (want) Log.Write(m.Index + "번 모니터: 꾸미기 바꿈 - " + ms.Overlay.Describe());
                    }
                    catch (Exception ex) { Log.Write(m.Index + "번 모니터: 꾸미기 오류 - " + ex.Message); }
                }
                SaveState(state);
            }
        }

        static GifPlan MakePlan(MonitorInfo m, MonitorSetting ms, List<string> files, List<VideoClip> clips, bool collage, string rendered, double fx, double fy)
        {
            GifPlan p = new GifPlan();
            p.Monitor = m; p.Files = new List<string>(files); p.Collage = collage; p.Rendered = rendered;
            p.Fit = ms.Fit; p.Background = ms.Background; p.FocusX = fx; p.FocusY = fy; p.Gap = ms.TileGap;
            p.Clips = new List<VideoClip>(clips);
            p.Sound = ms.VideoSound;
            p.AnimateMedia = ms.AnimateGif;
            p.Overlay = ms.Overlay.Any ? ms.Overlay.Clone() : null;
            return p;
        }

        // 칸마다 효과 계획. null = 화면 전체 하나
        FxTiles PlanTiles(MonitorSetting ms, MonitorInfo m, int newTiles, MonitorState prev, string effect, string flow, ref int fxIndex)
        {
            int prevTiles = Math.Max(1, prev.Tiles);
            int n = Math.Max(newTiles, prevTiles);
            string mode = ms.TileFx;
            if (mode == "Random") mode = new string[] { "Whole", "Together", "Cascade" }[rng.Next(3)];
            if (mode == "Whole" || n < 2 || n > 8) return null;
            int gap = newTiles >= prevTiles ? ms.TileGap : prev.Gap;
            FxTiles t = new FxTiles();
            t.Cascade = mode == "Cascade";
            t.Rects = Renderer.CoverRects(m.Width, m.Height, n, gap);
            bool horizontal = m.Width >= m.Height;
            bool reverse = t.Cascade && horizontal && flow == "Left";
            if (reverse) Array.Reverse(t.Rects);
            t.Effects = new string[n];
            t.Dirs = new string[n];
            for (int i = 0; i < n; i++)
            {
                t.Effects[i] = i == 0 || ms.Transition != "Random" ? effect : TransitionFx.Pick(ms.Playlist, ms.PlaylistOrder, ref fxIndex);
                // 차례로일 때 방향 "자동"은 도미노가 넘어가는 쪽으로
                t.Dirs[i] = t.Cascade && ms.Direction == "Auto" ? (horizontal ? (reverse ? "Left" : "Right") : "Down") : ms.Direction;
            }
            return t;
        }

        // 모은 효과를 한 번에. 모니터가 하나뿐이면 보통 효과, 실패한 곳은 그냥 바꿈
        void RunFlow(List<FlowJob> jobs, string flowDir)
        {
            try
            {
                if (jobs.Count == 1)
                {
                    FlowJob j = jobs[0];
                    bool shown = Transitions.Play(j.Monitor, j.From, j.To, j.Effect, j.Direction, j.DurationMs, delegate { j.Apply(); }, j.Tiles, j.LiveFrom, j.LiveTo);
                    if (!shown) j.Apply();
                }
                else Transitions.PlayFlow(jobs, flowDir);
            }
            catch (Exception ex) { Log.Write("이어서 흐르기 효과 오류 - " + ex.Message); }
            foreach (FlowJob j in jobs)
            {
                try { j.Apply(); }   // 이미 바꿨으면 아무것도 안 함
                catch (Exception ex) { Log.Write(j.Label + " 오류: " + ex.Message); }
            }
        }

        static string RenderKey(List<string> files, List<VideoClip> clips, MonitorInfo m, MonitorSetting ms, bool collage)
        {
            StringBuilder sb = new StringBuilder();
            string webDir = AppInfo.WebDir + Path.DirectorySeparatorChar;
            for (int i = 0; i < files.Count; i++)
            {
                string f = files[i];
                sb.Append(f).Append('|');
                if (clips != null && i < clips.Count && clips[i] != null) sb.Append("@3:").Append(clips[i].Tag()).Append('|');   // 2 = 진짜 크기(1088 → 1080) 고친 뒤, 3 = 돌린 영상 방향 고친 뒤 (6.7.6)
                // 받아 둔 사진은 파일 이름이 내용으로 정해져서 바뀌지 않음 (정리용으로 시간만 바뀜)
                if (f.StartsWith(webDir, StringComparison.OrdinalIgnoreCase)) continue;
                FileInfo fi = new FileInfo(f);
                sb.Append(fi.LastWriteTimeUtc.Ticks).Append('|').Append(fi.Length).Append('|');
            }
            sb.Append(m.Width).Append('x').Append(m.Height).Append('|').Append(ms.Fit).Append('|').Append(ms.Focus)
              .Append('|').Append(ms.Background).Append('|').Append(collage ? "C" + ms.TileGap : "S");
            return sb.ToString();
        }

        // 모니터 준비가 1초를 넘으면 어디서 걸렸는지 (고르기 = 사진·영상 고르고 영상 장면 사진, 그림 = 바탕화면 그림 만들기,
        //  재생 준비 = 꾸미기·GIF·영상 준비 시작, 나머지 = 전환 효과 준비)
        static string PrepText(long pick, long draw, long play, long total, long scan, long choose, long still)
        {
            if (total < 1000) return "";
            if (draw < pick) draw = pick;
            if (play < draw) play = draw;
            Func<long, string> s = ms => (ms / 1000.0).ToString("0.0", CultureInfo.InvariantCulture);
            // 고르기가 0.5초 넘으면 그 안도 나눠서 (폴더 = 폴더 훑기, 섞기 = 방주 사진 정보로 거르고 고르기, 영상 = 영상 확인·장면 사진) (6.7.8)
            string inside = pick >= 500 ? "(폴더 " + s(scan) + " · 섞기 " + s(choose) + " · 영상 " + s(still) + ")" : "";
            return " (준비 " + s(total) + "초: 고르기 " + s(pick) + inside + " · 그림 " + s(draw - pick) + " · 재생 준비 " + s(play - draw) + " · 나머지 " + s(total - play) + ")";
        }

        // 6.9.2: 이어서 보기·다시 띄우기에서 이 모니터가 재생 준비를 시작하기까지 (0.3초 넘을 때만). 기록 = 화면 기록 읽기 등, 재생 준비 = 꾸미기 준비·풀기 시작
        static string ResumeTimes(long total, long head, long scan, long choose, long still, long prep)
        {
            if (total < 300) return "";
            Func<long, string> s = ms => (ms / 1000.0).ToString("0.0", CultureInfo.InvariantCulture);
            long rest = Math.Max(0, total - head - scan - choose - still - prep);   // 그래픽카드 장치 먼저 만들기(첫 모니터)·그 밖
            return " (준비 " + s(total) + "초: 기록 " + s(head) + " · 폴더 " + s(scan) + " · 섞기 " + s(choose) + " · 영상 " + s(still) + " · 재생 준비 " + s(prep) + " · 나머지 " + s(rest) + ")";
        }

        static string Names(List<string> paths)
        {
            List<string> n = new List<string>();
            foreach (string p in paths) n.Add(Path.GetFileName(p));
            return string.Join(", ", n.ToArray());
        }
    }
}
