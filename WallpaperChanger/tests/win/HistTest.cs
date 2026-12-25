// 6.8.0 화면 기록 · ⏮ 이전 · ⏭ 기록에서 다음 · 켤 때 이어서 보기 (엔진을 가짜 바탕화면으로 돌림)
// 빌드: csc /r:WallpaperChanger2.exe /r:System.Drawing.dll HistTest.cs   실행: HistTest.exe <작업 폴더>
using System; using System.IO; using System.Collections.Generic; using System.Drawing; using System.Reflection; using System.Linq; using WallpaperChanger;
class FT : IWallpaperTarget { public MonitorInfo[] M; public List<string> Set = new List<string>();
  public MonitorInfo[] GetMonitors() { return M; } public void SetWallpaper(string id, string p) { Set.Add(id + ">" + p); } }
// 6.9.1: 미리 풀기가 모니터마다 다른 때 끝나는 가짜 재생 (Start 차례를 봄)
class ReadyAnim : IAnimator, IGpuWarm {
  public Dictionary<string, int> Delay = new Dictionary<string, int>(); public List<string> Order = new List<string>(); HashSet<string> playing = new HashSet<string>();
  public List<string> Events = new List<string>();   // 6.9.2: 장치 먼저 만들기(W)와 풀기 시작(P-…) 차례
  public void WarmGpu() { Events.Add("W"); }
  class P : IReadyCheck { public GifPlan Plan; public System.Diagnostics.Stopwatch W = System.Diagnostics.Stopwatch.StartNew(); public int Ms; public bool Ready { get { return W.ElapsedMilliseconds >= Ms; } } }
  public bool IsAnimated(string p) { return true; }
  public object Prepare(GifPlan plan) { Events.Add("P-" + plan.Monitor.Id); P p = new P(); p.Plan = plan; int d; p.Ms = Delay.TryGetValue(plan.Monitor.Id, out d) ? d : 0; return p; }
  public void Start(object o) { P p = (P)o; while (!p.Ready) System.Threading.Thread.Sleep(5); Order.Add(p.Plan.Monitor.Id); playing.Add(p.Plan.Monitor.Id); }
  public void Stop(string id) { playing.Remove(id); }
  public void StopAll() { playing.Clear(); }
  public bool IsPlaying(string id) { return playing.Contains(id); }
  public string Snapshot(string id, bool keep) { return null; }
  public ILiveScreen Live(string id) { return null; } public ILiveScreen Preview(object o) { return null; }
  public bool SetOverlay(string id, OverlaySpec spec, string q) { return true; }
  public void RenderChanged() { }
}
class FX : ITransitioner { public int N, Flows, FlowMonitors;
  public bool Play(MonitorInfo m, string from, string to, string effect, string direction, int ms, Action apply, FxTiles tiles, ILiveScreen lf, ILiveScreen lt) { N++; apply(); return true; }
  public void PlayFlow(List<FlowJob> jobs, string flow) { N++; Flows++; FlowMonitors = jobs.Count; foreach (FlowJob j in jobs) j.Apply(); } }
static class HT {
  static int fails;
  static void Check(string n, bool ok) { Console.WriteLine((ok ? "  통과 " : "  실패 ") + n); if (!ok) fails++; }
  static string Picks(string id) { MonitorState s; return Engine.LoadState().TryGetValue(id, out s) ? s.Picks : ""; }
  static void ForgetHistory() { typeof(ShowHistory).GetField("tracks", BindingFlags.Static | BindingFlags.NonPublic).SetValue(null, null); }
  static string LogText() { string p = AppInfo.LogPath; return File.Exists(p) ? File.ReadAllText(p) : ""; }
  static int Main(string[] args) {
    Console.OutputEncoding = new System.Text.UTF8Encoding(false);
    string root = Path.GetFullPath(args.Length > 0 ? args[0] : "hist-run"); if (Directory.Exists(root)) Directory.Delete(root, true);
    AppInfo.Dir = Path.Combine(root, "data"); Directory.CreateDirectory(AppInfo.Dir);
    string pics = Path.Combine(root, "pics"); Directory.CreateDirectory(pics);
    for (int i = 0; i < 12; i++) using (Bitmap b = new Bitmap(320, 180)) { using (Graphics g = Graphics.FromImage(b)) g.Clear(Color.FromArgb(i * 20, 100, 200 - i * 10)); b.Save(Path.Combine(pics, "p" + i.ToString("00") + ".jpg")); }
    FT t = new FT(); MonitorInfo a = new MonitorInfo(); a.Index = 1; a.Id = "MON-A"; a.Width = 640; a.Height = 360;
    MonitorInfo bm = new MonitorInfo(); bm.Index = 2; bm.Id = "MON-B"; bm.X = 640; bm.Width = 640; bm.Height = 360; t.M = new MonitorInfo[] { a, bm };
    FX fx = new FX(); Engine e = new Engine(); e.Target = t; e.Transitions = fx;
    StoredConfig c = new StoredConfig(); c.Defaults.Folder = pics; c.Defaults.Orientation = "Any"; c.Defaults.Transition = "Fade"; c.Defaults.Order = "Random";

    Console.WriteLine("1) 보통으로 다섯 번 → 기록 다섯 칸");
    List<string> seen = new List<string>();
    for (int i = 0; i < 5; i++) { e.ChangeAll(c, false, 0); seen.Add(Picks("MON-A")); }
    int cur, n; ShowHistory.Position("MON-A", out cur, out n);
    Check("A 기록 5칸, 지금 5번째 (" + (cur + 1) + "/" + n + ")", n == 5 && cur == 4);
    Check("history.txt 저장됨", File.Exists(ShowHistory.FilePath));

    Console.WriteLine("2) ⏮ 두 번 → 4번째, 3번째 화면");
    int sets = t.Set.Count;
    e.ChangeAll(c, false, 0, null, StepMode.Back);
    Check("⏮ 1: A 가 4번째 화면 그대로", Picks("MON-A") == seen[3]);
    e.ChangeAll(c, false, 0, null, StepMode.Back);
    Check("⏮ 2: A 가 3번째 화면 그대로", Picks("MON-A") == seen[2]);
    ShowHistory.Position("MON-A", out cur, out n);
    Check("자리 3/5 (기록은 안 줄어듦)", cur == 2 && n == 5);
    Check("기록 줄에 [앞 화면으로]", LogText().Contains("[앞 화면으로]"));
    Check("바탕화면을 실제로 바꿈 + 전환 효과", t.Set.Count > sets && fx.N > 0);

    Console.WriteLine("3) ⏭(보통) → 기록에서 4번째, 5번째, 그다음은 새로");
    e.ChangeAll(c, false, 0);
    Check("⏭ 1: 4번째 화면", Picks("MON-A") == seen[3]);
    e.ChangeAll(c, false, 0);
    Check("⏭ 2: 5번째 화면", Picks("MON-A") == seen[4]);
    Check("기록 줄에 [기록에서 다음 화면]", LogText().Contains("[기록에서 다음 화면]"));
    e.ChangeAll(c, false, 0);
    ShowHistory.Position("MON-A", out cur, out n);
    Check("⏭ 3: 새로 골라 6칸째 (" + (cur + 1) + "/" + n + ")", n == 6 && cur == 5);
    seen.Add(Picks("MON-A"));

    Console.WriteLine("4) 돌아간 자리에서 새로 고르면 뒤 기록은 버림");
    e.ChangeAll(c, false, 0, null, StepMode.Back); e.ChangeAll(c, false, 0, null, StepMode.Back);   // 4/6
    ShowHistory.Position("MON-A", out cur, out n);
    Check("⏮ 두 번 → 4/6", cur == 3 && n == 6);
    ShowHistory.Push("MON-A", "새것|", "");   // 새로 고른 것처럼
    ShowHistory.Position("MON-A", out cur, out n);
    Check("새로 고르면 5/5 (뒤 2칸 버림)", cur == 4 && n == 5);
    // 원래대로 (엔진 기록과 맞춤)
    ForgetHistory(); File.Delete(ShowHistory.FilePath);

    Console.WriteLine("5) 모니터 하나만 ⏮");
    for (int i = 0; i < 3; i++) e.ChangeAll(c, false, 0);
    string aNow = Picks("MON-A"), bNow = Picks("MON-B");
    e.ChangeAll(c, false, 2, null, StepMode.Back);
    Check("2번만 앞 화면, 1번 그대로", Picks("MON-A") == aNow && Picks("MON-B") != bNow);

    Console.WriteLine("6) 맨 앞에서 ⏮ → 그대로");
    for (int i = 0; i < 10; i++) e.ChangeAll(c, false, 1, null, StepMode.Back);
    string first = Picks("MON-A");
    bool r = e.ChangeAll(c, false, 1, null, StepMode.Back);
    Check("더 앞이 없으면 바꾸지 않고 false", !r && Picks("MON-A") == first);
    Check("기록 줄 '더 앞의 화면이 없어요'", LogText().Contains("1번 모니터: 더 앞의 화면이 없어요"));

    Console.WriteLine("7) 다시 안 보기·지운 파일은 건너뜀");
    ForgetHistory(); File.Delete(ShowHistory.FilePath);
    string seeded = Picks("MON-A");   // 기록을 지워도 state.ini 의 지금 화면이 첫 칸으로 들어감 (6.7 에서 올라온 경우와 같음)
    List<string> s2 = new List<string>();
    for (int i = 0; i < 4; i++) { e.ChangeAll(c, false, 1); s2.Add(Picks("MON-A")); }
    PhotoPrefs.Hide(s2[2]);
    e.ChangeAll(c, false, 1, null, StepMode.Back);
    Check("⏮: 안 보기로 한 3번째는 건너뛰고 2번째", Picks("MON-A") == s2[1]);
    PhotoPrefs.ClearHidden();
    File.Move(s2[0], s2[0] + ".gone");
    r = e.ChangeAll(c, false, 1, null, StepMode.Back);
    if (seeded.Length == 0 || seeded == s2[0])
      Check("⏮: 파일이 없어진 1번째는 건너뜀 → 더 앞 없음", !r && Picks("MON-A") == s2[1]);
    else
      Check("⏮: 파일이 없어진 1번째는 건너뛰고 그 앞(기록을 지우기 전 화면)", r && Picks("MON-A") == seeded);
    Check("⏮: 없어진 파일은 보여 주지 않음", Picks("MON-A") != s2[0]);
    File.Move(s2[0] + ".gone", s2[0]);

    Console.WriteLine("8) 다시 켰을 때 이어서 보기");
    e.ChangeAll(c, false, 0);
    string lastA = Picks("MON-A"), lastB = Picks("MON-B");
    ForgetHistory();   // 프로그램을 다시 켠 것처럼 (파일에서 다시 읽음)
    Engine e2 = new Engine(); FT t2 = new FT(); t2.M = t.M; FX fx2 = new FX(); e2.Target = t2; e2.Transitions = fx2;
    e2.ChangeAll(c, true, 0, null, StepMode.Resume);
    Check("고르지 않고 끄기 전 화면 그대로", Picks("MON-A") == lastA && Picks("MON-B") == lastB);
    Check("바탕화면을 다시 깔지 않고 효과도 없음 (가장 가벼움)", t2.Set.Count == 0 && fx2.N == 0);
    Check("기록 줄 '끄기 전 화면 이어서 보기'", LogText().Contains("1번 모니터: 끄기 전 화면 이어서 보기"));
    e2.ChangeAll(c, true, 0, null);
    Check("그다음 시간이 되면 새로 고름", Picks("MON-A") != lastA && t2.Set.Count == 2);

    Console.WriteLine("9) 6.7 에서 올라온 경우 (history.txt 없음, state.ini 만)");
    string before = Picks("MON-A");
    ForgetHistory(); File.Delete(ShowHistory.FilePath);
    Engine e3 = new Engine(); FT t3 = new FT(); t3.M = t.M; e3.Target = t3; e3.Transitions = new FX();
    e3.ChangeAll(c, true, 0, null, StepMode.Resume);
    Check("state.ini 의 지금 화면으로 이어서", Picks("MON-A") == before && t3.Set.Count == 0);
    e3.ChangeAll(c, false, 0);
    e3.ChangeAll(c, false, 1, null, StepMode.Back);
    Check("그 뒤 ⏮ 하면 그 화면으로", Picks("MON-A") == before);

    Console.WriteLine("10) 그때 화면의 그림 파일을 지웠어도 (캐시 정리) 다시 만들어 보여 줌");
    e3.ChangeAll(c, false, 0);
    MonitorState ms; Engine.LoadState().TryGetValue("MON-A", out ms);
    string prevPicks = before;
    foreach (string f in Directory.GetFiles(AppInfo.RenderDir)) File.Delete(f);
    e3.ChangeAll(c, false, 1, null, StepMode.Back);
    Check("그림을 다시 만들어 ⏮", Picks("MON-A") == prevPicks && Directory.GetFiles(AppInfo.RenderDir).Length > 0);

    Console.WriteLine("11) 기록 파일: 50칸까지, 깨지면 새로");
    ForgetHistory(); File.Delete(ShowHistory.FilePath);
    for (int i = 0; i < 70; i++) ShowHistory.Push("X", "a" + i, "");
    ShowHistory.Save(); ForgetHistory();
    ShowHistory.Position("X", out cur, out n);
    Check("50칸, 맨 뒤 자리", n == 50 && cur == 49);
    string[] lines = File.ReadAllLines(ShowHistory.FilePath);
    File.WriteAllLines(ShowHistory.FilePath, lines.Take(lines.Length - 1).ToArray());   // 끝 표시 없음
    ForgetHistory();
    ShowHistory.Position("X", out cur, out n);
    Check("끝 표시 없으면 통째로 새로", n == 0);
    Check("기록 줄 '화면 기록이 맞지 않아서'", LogText().Contains("화면 기록이 맞지 않아서 새로 시작해요"));

    Console.WriteLine("11-2) 못 읽은 것은 비어 있는 것이 아님 (6.10.1. 예전엔 켤 때 잠깐 잠겨 있으면 있던 기록을 덮어썼음)");
    ForgetHistory(); File.Delete(ShowHistory.FilePath);
    List<string> old = new List<string>(); for (int i = 0; i < 8; i++) { e3.ChangeAll(c, false, 0); old.Add(Picks("MON-A")); }
    int n0; ShowHistory.Position("MON-A", out cur, out n0);   // 9칸 (첫 칸은 state.ini 의 지금 화면)
    ForgetHistory(); byte[] kept = File.ReadAllBytes(ShowHistory.FilePath);
    Engine eL = new Engine(); FT tL = new FT(); tL.M = t.M; eL.Target = tL; eL.Transitions = new FX();
    using (new FileStream(ShowHistory.FilePath, FileMode.Open, FileAccess.Read, FileShare.None)) {
      eL.ChangeAll(c, true, 0, null, StepMode.Resume);
      Check("잠겨 있어도 켤 때 끄기 전 화면 그대로", Picks("MON-A") == old[7] && tL.Set.Count == 0);
      eL.ChangeAll(c, false, 0); old.Add(Picks("MON-A"));
    }
    Check("잠긴 동안에는 저장하지 않음", File.ReadAllBytes(ShowHistory.FilePath).SequenceEqual(kept));
    eL.ChangeAll(c, false, 0); old.Add(Picks("MON-A"));
    ShowHistory.Position("MON-A", out cur, out n);
    Check("풀리면 있던 " + n0 + "칸에 이어 붙임 (" + (cur + 1) + "/" + n + ")", n0 >= 8 && n == n0 + 2 && cur == n - 1);
    ForgetHistory(); ShowHistory.Position("MON-B", out cur, out n);
    Check("파일에도 (2번 모니터 " + (cur + 1) + "/" + n + ")", n == n0 + 2 && cur == n - 1);
    bool walk = true; for (int i = 8; i >= 0; i--) { eL.ChangeAll(c, false, 0, null, StepMode.Back); walk &= Picks("MON-A") == old[i]; }
    Check("⏮ 로 끝까지 차례대로 돌아감", walk);
    // 앞 화면을 보던 중(뒤에 기록이 남아 있음)에 껐다 켰는데 잠겨 있던 경우: 뒤에 남은 기록도 그대로
    eL.ChangeAll(c, false, 0); eL.ChangeAll(c, false, 0); ForgetHistory();   // 맨 앞에서 두 칸 뒤 (old[2])
    using (new FileStream(ShowHistory.FilePath, FileMode.Open, FileAccess.Read, FileShare.None)) eL.ChangeAll(c, true, 0, null, StepMode.Resume);
    eL.ChangeAll(c, false, 0); ShowHistory.Position("MON-A", out cur, out n);
    Check("이어서 본 뒤 ⏭ 는 기록의 다음 칸 (" + (cur + 1) + "/" + n + ")", n == n0 + 2 && cur < n - 1 && Picks("MON-A") == old[3]); int at3 = cur; Check("그 자리는 네 번째로 고른 화면", at3 == n0 - 8 + 3);
    // 잠긴 동안 두 번 바꾸고 한 번 돌아간 자리
    ForgetHistory();
    using (new FileStream(ShowHistory.FilePath, FileMode.Open, FileAccess.Read, FileShare.None)) { eL.ChangeAll(c, false, 0); eL.ChangeAll(c, false, 0); eL.ChangeAll(c, false, 0, null, StepMode.Back); }
    string here = Picks("MON-A"); ShowHistory.Save(); ShowHistory.Position("MON-A", out cur, out n);
    Check("잠긴 동안 ⏮ 한 자리도 맞음 (" + (cur + 1) + "/" + n + ")", n == at3 + 3 && cur == at3 + 1 && Picks("MON-A") == here);
    eL.ChangeAll(c, false, 0, null, StepMode.Back); Check("거기서 ⏮ 하면 잠기기 전 화면", Picks("MON-A") == old[3]);

    Console.WriteLine("12) 모니터 구성이 바뀐 뒤 (6.8.1: 모니터 전원을 끄고 켬 — 윈도우가 뺐다가 넣음)");
    ForgetHistory(); File.Delete(ShowHistory.FilePath);
    Engine e4 = new Engine(); FT t4 = new FT(); FX fx4 = new FX(); e4.Target = t4; e4.Transitions = fx4;
    t4.M = new MonitorInfo[] { a, bm };
    e4.ChangeAll(c, false, 0); e4.ChangeAll(c, false, 0);
    string ra = Picks("MON-A"), rb = Picks("MON-B");
    int sets4 = t4.Set.Count, fxn4 = fx4.N;
    ShowHistory.Position("MON-A", out cur, out n); int curA = cur, nA = n;
    t4.M = new MonitorInfo[] { a };   // 2번을 끔
    bool ok4 = e4.Rejoin(c);
    Check("하나만 남아도 그 화면 그대로 다시 띄움 (새로 안 고름·안 깖·효과 없음)", ok4 && Picks("MON-A") == ra && t4.Set.Count == sets4 && fx4.N == fxn4);
    Check("기록 줄 '모니터 구성이 바뀌어서 지금 화면 다시 띄움'", LogText().Contains("1번 모니터: 모니터 구성이 바뀌어서 지금 화면 다시 띄움"));
    ShowHistory.Position("MON-A", out cur, out n);
    Check("기록 자리 그대로 (" + (cur + 1) + "/" + n + ")", cur == curA && n == nA);
    t4.M = new MonitorInfo[] { a, bm };   // 다시 켬
    e4.Rejoin(c);
    Check("다시 켠 2번도 끄기 전 화면 그대로", Picks("MON-B") == rb && t4.Set.Count == sets4 && fx4.N == fxn4);
    MonitorInfo b2 = new MonitorInfo(); b2.Index = 2; b2.Id = "MON-B"; b2.X = 640; b2.Width = 800; b2.Height = 600;
    t4.M = new MonitorInfo[] { a, b2 };
    e4.Rejoin(c);
    Check("크기가 바뀐 모니터는 그리지 않고 다음 바꿀 때", Picks("MON-B") == rb && t4.Set.Count == sets4 && LogText().Contains("2번 모니터: 화면 크기가 달라져서 다음 바꿀 때 새로 그려요"));
    MonitorInfo m3 = new MonitorInfo(); m3.Index = 3; m3.Id = "MON-C"; m3.X = 1280; m3.Width = 640; m3.Height = 360;
    t4.M = new MonitorInfo[] { a, bm, m3 };
    e4.Rejoin(c);
    Check("처음 보는 모니터는 고르지 않음", Picks("MON-C") == "" && t4.Set.Count == sets4 && LogText().Contains("3번 모니터: 이어서 볼 화면이 없어서 다음 바꿀 때 골라요"));
    MonitorHold.Set("MON-A", 0, false);
    int logLen = LogText().Length;
    e4.Rejoin(c);
    Check("이 모니터만 사진 멈춤이어도 다시 띄움 (사진은 그대로)", Picks("MON-A") == ra && LogText().Substring(logLen).Contains("1번 모니터: 모니터 구성이 바뀌어서"));
    MonitorHold.Clear("MON-A");
    t4.M = new MonitorInfo[] { a, bm };
    e4.ChangeAll(c, true, 0, null);
    Check("그다음 시간이 되면 평소처럼 새로 고름", Picks("MON-A") != ra && t4.Set.Count > sets4);

    Console.WriteLine("13) 6.9.0 모니터마다 간격: 그 시각에 바뀌는 모니터만 · 둘 이상이면 이어서 흐르기");
    MonitorInfo m3b = new MonitorInfo(); m3b.Index = 3; m3b.Id = "MON-C"; m3b.X = 1280; m3b.Width = 640; m3b.Height = 360;
    t4.M = new MonitorInfo[] { a, bm, m3b };
    c.Flow = "Right";
    e4.ChangeAll(c, true, 0, null);   // 셋 다 한 번 (C 처음)
    string pa = Picks("MON-A"), pb = Picks("MON-B"), pc = Picks("MON-C");
    int flows = fx4.Flows, plays = fx4.N;
    logLen = LogText().Length;
    e4.ChangeAll(c, true, 0, DateTime.Now.AddMilliseconds(300), StepMode.Normal, new List<string> { "MON-B" });
    Check("B 만 바뀜 (A·C 그대로)", Picks("MON-B") != pb && Picks("MON-A") == pa && Picks("MON-C") == pc);
    Check("하나만 바뀔 땐 이어서 흐르기 아님 (보통 효과)", fx4.Flows == flows && fx4.N == plays + 1);
    Check("기록 줄 '바꿈 - 2번 모니터'", LogText().Substring(logLen).Contains("에 바꿈 - 2번 모니터"));
    pb = Picks("MON-B");
    logLen = LogText().Length;
    e4.ChangeAll(c, true, 0, DateTime.Now.AddMilliseconds(300), StepMode.Normal, new List<string> { "MON-A", "MON-C" });
    Check("A·C 만 바뀜 (B 그대로)", Picks("MON-A") != pa && Picks("MON-C") != pc && Picks("MON-B") == pb);
    Check("둘이 같이 바뀌면 이어서 흐르기 (둘만)", fx4.Flows == flows + 1 && fx4.FlowMonitors == 2);
    Check("기록 줄 '바꿈 - 1·3번 모니터'", LogText().Substring(logLen).Contains("에 바꿈 - 1·3번 모니터"));
    e4.ChangeAll(c, true, 0, null, StepMode.Normal, null);
    Check("null 이면 예전처럼 모두 + 셋이 이어서 흐르기", fx4.FlowMonitors == 3);
    e4.ChangeAll(c, true, 0, null, StepMode.Normal, new List<string> { "MON-Z" });
    Check("없는 모니터만이면 아무것도 안 바꿈 (오류 없음)", true);
    t4.M = new MonitorInfo[0];
    logLen = LogText().Length;
    bool ok0 = e4.Rejoin(c);
    Check("모니터가 하나도 없을 때 Rejoin: 오류 줄 없이 기다림", ok0 && !LogText().Substring(logLen).Contains("연결된 모니터를 찾지 못했습니다") && LogText().Substring(logLen).Contains("모니터가 다시 들어오면 이어서 띄워요"));
    c.Flow = "Off";

    Console.WriteLine("14) 6.9.0 설정 파일: 이 모니터만 다른 간격");
    MonitorSetting own = MonitorSetting.CreateDefault(); own.OwnInterval = 60;
    IniSection sec = new IniSection(); own.ToIni(sec, false);
    Check("OwnInterval=60 저장", sec.Get("OwnInterval", "") == "60" && MonitorSetting.FromIni(sec).OwnInterval == 60);
    MonitorSetting none = MonitorSetting.CreateDefault(); IniSection sec0 = new IniSection(); none.ToIni(sec0, false);
    Check("안 쓰면 줄이 안 생김 (예전 설정 파일과 같음)", !sec0.Values.ContainsKey("OwnInterval"));
    own.OwnInterval = 5; own.Normalize();
    Check("30초보다 짧으면 30초", own.OwnInterval == 30);
    MonitorSetting cp = MonitorSetting.CreateDefault(); cp.OwnInterval = 120; cp.CopySettingsFrom(own);
    Check("'모든 모니터 같은 설정' 복사에도 자기 간격은 그대로", cp.OwnInterval == 120);

    Console.WriteLine("15) 6.9.1 켤 때 이어서 보기: 모니터마다 풀기를 함께 시작하고 먼저 풀린 모니터부터 띄움");
    {
      FT t5 = new FT();
      MonitorInfo r1 = new MonitorInfo(); r1.Index = 1; r1.Id = "R-1"; r1.Width = 640; r1.Height = 360;
      MonitorInfo r2 = new MonitorInfo(); r2.Index = 2; r2.Id = "R-2"; r2.X = 640; r2.Width = 640; r2.Height = 360;
      MonitorInfo r3 = new MonitorInfo(); r3.Index = 3; r3.Id = "R-3"; r3.X = 1280; r3.Width = 640; r3.Height = 360;
      t5.M = new MonitorInfo[] { r1, r2, r3 };
      ReadyAnim rdy = new ReadyAnim();
      Engine e5 = new Engine(); e5.Target = t5; e5.Transitions = new FX(); e5.Animator = rdy;
      StoredConfig c5 = new StoredConfig(); c5.Defaults.Folder = pics; c5.Defaults.Orientation = "Any"; c5.Defaults.Transition = "None"; c5.Defaults.AnimateGif = true;
      e5.ChangeAll(c5, false, 0);
      Check("처음: 세 모니터 재생", rdy.Order.Count == 3);
      Check("6.9.2 보통 바꾸기는 장치 먼저 만들기를 부르지 않음", !rdy.Events.Contains("W"));
      rdy.StopAll(); rdy.Order.Clear(); rdy.Events.Clear();   // 프로그램을 다시 켠 것처럼 (재생 없음)
      rdy.Delay["R-1"] = 600; rdy.Delay["R-2"] = 0; rdy.Delay["R-3"] = 200;   // 1번이 가장 늦게 풀림 (로그인 때 GIF 처럼)
      System.Diagnostics.Stopwatch sw5 = System.Diagnostics.Stopwatch.StartNew();
      e5.ChangeAll(c5, true, 0, null, StepMode.Resume);
      long took = sw5.ElapsedMilliseconds;
      Check("띄운 차례: 먼저 풀린 2번 → 3번 → 1번 (" + string.Join(",", rdy.Order.ToArray()) + ")", string.Join(",", rdy.Order.ToArray()) == "R-2,R-3,R-1");
      Check("함께 풀어서 가장 늦은 것만큼 걸림 (" + took + "ms, 차례대로면 800ms 넘음)", took < 780);
      Check("6.9.2 켤 때: 풀기 전에 그래픽카드 장치를 한 번 먼저 (" + string.Join(",", rdy.Events.ToArray()) + ")", string.Join(",", rdy.Events.ToArray()) == "W,P-R-1,P-R-2,P-R-3");
      // 모니터 구성 바뀜(다시 띄우기)도 같게
      rdy.Order.Clear(); rdy.Events.Clear();
      rdy.Delay["R-1"] = 300; rdy.Delay["R-2"] = 300; rdy.Delay["R-3"] = 0;
      e5.Rejoin(c5);
      Check("다시 띄우기도 먼저 풀린 3번부터 (" + string.Join(",", rdy.Order.ToArray()) + ")", rdy.Order.Count == 3 && rdy.Order[0] == "R-3");
      Check("6.9.2 다시 띄우기도 장치 먼저 한 번 (" + string.Join(",", rdy.Events.ToArray()) + ")", rdy.Events.Count == 4 && rdy.Events[0] == "W" && rdy.Events.LastIndexOf("W") == 0);
    }

    Console.WriteLine(fails == 0 ? "모두 통과" : "실패 " + fails);
    return fails;
  }
}
