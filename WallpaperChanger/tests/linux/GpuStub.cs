using System; using System.Collections.Generic; using System.Drawing;
namespace WallpaperChanger {
  // 테스트용 가짜 그래픽카드 창: 호출 기록
  public class GpuView : IDisposable {
    public static volatile bool Broken;
    public static bool Allow = true;          // 테스트가 조절
    public static int ProbeAnswer = 5, ProbeLooked = 5;
    public static List<string> Calls = new List<string>();
    static readonly HashSet<int> verified = new HashSet<int>();
    public static bool Verified(int m) { return verified.Contains(m); }
    public static void Confirm(int m) { verified.Add(m); }
    public static void ResetAll() { verified.Clear(); Broken = false; Calls.Clear(); HasDevice = false; }
    public static bool HasDevice; public static int Warms;   // 6.9.2: 장치 먼저 만들기
    public static bool Warm() { Warms++; if (!Wanted) return false; HasDevice = true; return true; }
    public static bool Wanted { get { return Allow && !Broken; } }
    // 6.9.3: 탐색기가 다시 켜지는 흉내 — HostDown 동안은 만들기가 실패하고(바탕화면 창 없음), KillAll 은 떠 있던 창을 없앰
    public static bool HostGone, HostDown; public static int ThrowOnTile;
    static readonly List<GpuView> all = new List<GpuView>();
    public static void KillAll() { foreach (var v in all) v.dead = true; }
    bool dead; public bool HostThere { get { return !HostDown && !dead; } }
    public bool Disposed; public bool Failed; public string Error = ""; public void Present() { Calls.Add("present " + mon); }
    int mon;
    internal static GpuView Create(MonitorInfo m, IntPtr bits, List<GifTile> tiles, out string error) {
      error = null; HostGone = false;
      if (HostDown) { HostGone = true; error = "바탕화면 창을 찾지 못함"; Calls.Add("nohost " + m.Index); return null; }
      Calls.Add("create " + m.Index + " tiles=" + tiles.Count + " bits=" + (bits != IntPtr.Zero));
      var v = new GpuView(); v.mon = m.Index; all.Add(v); return v;
    }
    public bool Alive { get { return !Disposed && !dead; } }
    internal void UpdateTile(GifTile t) { Calls.Add("tile " + mon); }
    internal bool Resurface(GifTile t) { Calls.Add("resurface " + mon); return true; }
    public static IntPtr Device { get { return IntPtr.Zero; } }
    public long OverlayBytes { get { return ovOn ? 1000 : 0; } }
    bool ovOn;
    public void DrawOverlay(OverlayLayer o, List<Rectangle> last, List<Rectangle> now) { ovOn = true; now.Clear(); now.Add(new Rectangle(0,0,1,1)); Calls.Add("ov " + mon + " last=" + last.Count); }
    public void ClearOverlay() { ovOn = false; Calls.Add("clear " + mon); }
    public void ShowProbe(bool on) { Calls.Add("probe " + mon + " " + on); }
    public string ProbeColors = "";
    public int CountProbe(out int looked) { looked = ProbeLooked; Calls.Add("count " + mon); return ProbeAnswer; }
    public void Dispose() { Disposed = true; Calls.Add("dispose " + mon); }
  }
}
