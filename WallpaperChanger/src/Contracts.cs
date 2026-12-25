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
    // 부품끼리 맞춰 둔 모양(인터페이스)과 주고받는 값: 바탕화면 넣기·재생·전환 효과·영상
    //  6.9.7: Core.cs 에서 옮김 (내용은 그대로)

    // ------------------------------------------------------------------
    // 모니터에 바탕화면을 넣는 부분 (테스트에서는 가짜로 바꿔 끼움)
    // ------------------------------------------------------------------
    public interface IWallpaperTarget
    {
        MonitorInfo[] GetMonitors();
        void SetWallpaper(string monitorId, string path);
    }

    // 전환 효과 (Transition.cs 의 WPF 구현). 효과를 보여 주고 applyWallpaper 까지 불렀으면 true,
    // 효과를 못 쓰면 아무것도 안 하고 false (그러면 그냥 바꿈)
    // 움직이는 GIF 재생 (Animation.cs). 없으면 GIF 는 첫 장면만
    public class GifPlan
    {
        public MonitorInfo Monitor;
        public List<string> Files = new List<string>();   // 한 장이면 1개, 여러 장이면 칸 순서대로 (GIF 아닌 것도 섞임)
        public bool Collage;
        public string Rendered;      // 바탕화면으로 쓰는 그림 (여러 장일 때 움직이지 않는 칸·틈의 바탕)
        public string Fit, Background;
        public double FocusX, FocusY;
        public int Gap;
        public List<VideoClip> Clips = new List<VideoClip>();   // Files 와 같은 순서. 영상이 아니면 null
        public bool Sound;           // 영상 소리 (기본 끔)
        public bool AnimateMedia = true;   // GIF·영상을 움직임 (끄면 꾸미기만)
        public OverlaySpec Overlay;  // 꾸미기 (null = 없음)
        public string QuoteText;     // 이번 그림과 같이 보여 줄 글귀
    }

    public interface IAnimator
    {
        bool IsAnimated(string path);
        object Prepare(GifPlan plan);   // 뒤에서 미리 풀기 시작 (움직일 GIF 가 없으면 null)
        void Start(object prepared);     // 미리 푼 것으로 바로 재생 (덜 풀렸으면 끝날 때까지 기다림)
        void Stop(string monitorId);
        bool IsPlaying(string monitorId);
        // 지금 장면을 jpg 로. keepPlaying 이면 계속 재생(전환 효과의 움직이는 이전 화면), 아니면 멈추고 장면을 버림. 없으면 null
        string Snapshot(string monitorId, bool keepPlaying);
        ILiveScreen Live(string monitorId);  // 지금 재생 중인 화면 (전환 효과가 도는 동안 이전 화면으로 씀). 없거나 멈췄으면 null
        ILiveScreen Preview(object prepared); // 미리 푸는 새 화면 (다 풀리면 창 없이 재생 준비 → 전환 효과의 새 화면으로 씀)
        // 재생 중인 화면의 꾸미기만 바꿈 (spec null = 끔). 보여 줄 게 남아 있으면(GIF·영상·꾸미기) true
        bool SetOverlay(string monitorId, OverlaySpec spec, string quoteText);
        void RenderChanged();            // 그래픽카드로 그리기를 켜거나 껐음: 재생 중인 화면을 그 방식으로 다시 띄움
    }

    // 6.9.1: Prepare 가 돌려준 것이 다 풀렸는지 (기다리지 않고 봄). 없으면 다 풀린 것으로 침
    public interface IReadyCheck
    {
        bool Ready { get; }
    }

    // 6.9.2: 함께 풀기 전에 그래픽카드 장치를 먼저 만듦 (없으면 영상을 CPU 로 풂). 이미 있거나 못 만들면 그대로
    public interface IGpuWarm
    {
        void WarmGpu();
    }

    // 전환 효과가 도는 동안에도 움직이는 화면 (GIF·영상 재생 창의 지금 그림, 모니터 크기 BGRA)
    public interface ILiveScreen
    {
        // 지난번 뒤로 바뀐 곳만 dst 에 복사하고 그 영역을 changed 에 넣음 (처음엔 전체). 바뀐 게 없으면 false
        bool CopyChanged(byte[] dst, int width, int height, List<Rectangle> changed);
        void Begin();   // 새 화면: 자기 전환이 시작될 때 재생 시작 (이전 화면은 이미 재생 중이라 그대로)
        OverlayLayer Overlay { get; }   // 이 화면의 꾸미기 (전환 효과 위에도 얹음). 없으면 null
        QuoteSprite Quote { get; }      // 이 화면의 글귀 (이전 화면: 지금 보이는 것, 새 화면: 곧 나타날 것). 아직 없으면 null
    }

    // 모니터끼리 이어서 흐르기: 모니터 하나 몫의 일
    // ------------------------------------------------------------------
    // 동영상 (Video.cs 의 MfVideo 가 채움. 없으면 동영상은 쓰지 않음)
    // ------------------------------------------------------------------
    public interface IVideoFeed : IDisposable
    {
        int Width { get; }
        int Height { get; }
        int[] Current { get; }       // 지금 장면 (BGRA 를 int 로). TryAdvance 가 바꿈
        string Error { get; }
        bool WaitFirst(int ms);      // 첫 장면이 준비될 때까지
        bool TryAdvance(double clockMs, out double nextDueMs);   // clockMs 까지 나올 장면으로 넘김 (바뀌면 true)
    }

    public interface IVideoTools
    {
        // 크기(돌림 반영)와 길이(초). 못 열면 false + error
        bool Probe(string path, out int width, out int height, out double seconds, out string error);
        // sec 시각의 장면 (구간 시작과 같은 규칙: 그 시각 이후 첫 장면). maxW/maxH > 0 이면 그 안으로 줄임
        Bitmap Frame(string path, double sec, int maxW, int maxH, out string error);
        IVideoFeed OpenFeed(string path, double start, double end, double speed);
    }

    public static class Media
    {
        public static IVideoTools Video;
    }

    // 여러 장 나란히일 때 칸마다 따로 하는 전환 효과
    //  Rects: 화면을 빈틈없이 나눈 칸 (칸 사이 틈은 반씩 나눠 가짐), Effects/Dirs: 칸마다 효과·방향 (Random 은 그때 고름)
    //  Cascade: 도미노처럼 차례로 (칸마다 원래 길이, 다음 칸은 길이의 Stagger 만큼 뒤에 시작)
    public class FxTiles
    {
        public Rectangle[] Rects;
        public string[] Effects, Dirs;
        public bool Cascade;
        public const double Stagger = 0.25;

        public int TotalMs(int eachMs)
        {
            if (!Cascade || Rects == null || Rects.Length < 2) return eachMs;
            return (int)Math.Round(eachMs * (1 + (Rects.Length - 1) * Stagger));
        }

        public string Describe()
        {
            List<string> n = new List<string>();
            foreach (string e in Effects) n.Add(TransitionFx.Name(e));
            return (Cascade ? "칸마다 차례로: " : "칸마다 동시에: ") + string.Join(" · ", n.ToArray());
        }
    }

    public class FlowJob
    {
        public MonitorInfo Monitor;
        public string From, To, Effect, Direction, Label;
        public int DurationMs;
        public FxTiles Tiles;         // null = 화면 전체 하나
        public ILiveScreen LiveFrom, LiveTo;   // 움직이는 이전·새 화면 (없으면 null = 그림 그대로)
        public Action SetWallpaper;   // 진짜 바탕화면 바꾸기
        public bool Applied;
        public void Apply()
        {
            if (Applied) return;
            Applied = true;
            SetWallpaper();
        }
    }

    public interface ITransitioner
    {
        // 여러 모니터를 한 줄로 이어서 (flow = Right: 왼쪽부터 / Left: 오른쪽부터). 끝나면 job.Apply() 를 부름
        void PlayFlow(List<FlowJob> jobs, string flow);
        // effect: TransitionFx.Values (Random 포함), direction: TransitionFx.AllDirs, tiles: 칸마다 효과 (null = 화면 전체)
        bool Play(MonitorInfo m, string fromImage, string toImage, string effect, string direction, int durationMs, Action applyWallpaper, FxTiles tiles,
                  ILiveScreen liveFrom, ILiveScreen liveTo);
    }

    public class DesktopTarget : IWallpaperTarget
    {
        public MonitorInfo[] GetMonitors() { return Desktop.GetMonitors(); }
        public void SetWallpaper(string monitorId, string path) { Desktop.SetWallpaper(monitorId, path); }
    }
}
