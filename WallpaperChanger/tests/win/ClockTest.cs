// 6.9.0 모니터마다 바꾸는 간격 · 켤 때 첫 바꾸기 미루기 (ChangeClock) — 시각 계산만
// 빌드: csc /r:WallpaperChanger2.exe ClockTest.cs   실행: ClockTest.exe
using System; using System.Collections.Generic; using System.Globalization; using System.Linq; using WallpaperChanger;
static class CT {
  static int fails;
  static void Check(string n, bool ok) { Console.WriteLine((ok ? "  통과 " : "  실패 ") + n); if (!ok) fails++; }
  static DateTime T(string s) { return DateTime.ParseExact("2026-12-18 " + s, "yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture); }
  static List<KeyValuePair<string, int>> M(params object[] a) { var l = new List<KeyValuePair<string, int>>(); for (int i = 0; i < a.Length; i += 2) l.Add(new KeyValuePair<string, int>((string)a[i], (int)a[i + 1])); return l; }
  static string Ids(List<string> ids) { return string.Join(",", ids.ToArray()); }
  // 정각 맞춤으로 now 부터 n 번: "HH:mm:ss=A,B" 목록
  static List<string> Run(DateTime now, List<KeyValuePair<string, int>> mons, int n, DateTime notBefore) {
    var r = new List<string>();
    for (int i = 0; i < n; i++) {
      List<string> ids; int iv;
      DateTime at = ChangeClock.Earliest(ChangeClock.Plan(now, mons, true, null, notBefore, 2.0), 0.5, out ids, out iv);
      r.Add(at.ToString("HH:mm:ss") + "=" + Ids(ids));
      now = at.AddSeconds(3);   // 바꾸기가 3초 걸렸다고 치고
    }
    return r;
  }
  static int Main() {
    Console.OutputEncoding = new System.Text.UTF8Encoding(false);
    List<string> ids; int iv; DateTime at;

    Console.WriteLine("1) 간격이 모두 같으면 예전과 같음 (모두 같이, ClockSchedule.Next 와 같은 시각)");
    var same = M("A", 30, "B", 30, "C", 30);
    at = ChangeClock.Earliest(ChangeClock.Plan(T("19:41:15"), same, true, null, DateTime.MinValue, 2.0), 0.5, out ids, out iv);
    Check("19:41:15 → 19:41:30 에 A,B,C (" + at.ToString("HH:mm:ss") + " " + Ids(ids) + ")", at == T("19:41:30") && Ids(ids) == "A,B,C" && iv == 30);
    Check("ClockSchedule.Next 와 같음", at == ClockSchedule.Next(T("19:41:15"), 30, 2.0));
    at = ChangeClock.Earliest(ChangeClock.Plan(T("19:41:29"), same, true, null, DateTime.MinValue, 2.0), 0.5, out ids, out iv);
    Check("2초 안쪽이면 다음 칸 (19:41:29 → 19:42:00, 예전과 같음)", at == T("19:42:00"));

    Console.WriteLine("2) 30초와 1분: 30초엔 30초 모니터만, 매분 0초엔 둘이 같이 (이어서 흐르기)");
    var r = Run(T("19:40:01"), M("A", 30, "B", 60, "C", 30), 4, DateTime.MinValue);
    Check(string.Join(" ", r.ToArray()), string.Join(" ", r.ToArray()) == "19:40:30=A,C 19:41:00=A,B,C 19:41:30=A,C 19:42:00=A,B,C");

    Console.WriteLine("3) 45초와 1분: 3분마다 같이");
    r = Run(T("19:39:01"), M("A", 45, "B", 60), 7, DateTime.MinValue);
    Check(string.Join(" ", r.ToArray()), string.Join(" ", r.ToArray()) == "19:39:45=A 19:40:00=B 19:40:30=A 19:41:00=B 19:41:15=A 19:42:00=A,B 19:42:45=A");

    Console.WriteLine("4) 첫 바꾸기 미루기: 켜고 1분 안에 오는 칸은 건너뜀");
    at = ChangeClock.Earliest(ChangeClock.Plan(T("19:40:10"), same, true, null, T("19:41:10"), 2.0), 0.5, out ids, out iv);
    Check("30초 간격, 19:40:10 에 이어서 봄 → 19:41:30 (" + at.ToString("HH:mm:ss") + ")", at == T("19:41:30"));
    var half = M("A", 1800);
    at = ChangeClock.Earliest(ChangeClock.Plan(T("09:59:30"), half, true, null, T("10:00:30"), 2.0), 0.5, out ids, out iv);
    Check("30분 간격, 09:59:30 → 10:00 건너뛰고 10:30", at == T("10:30:00"));
    at = ChangeClock.Earliest(ChangeClock.Plan(T("09:40:00"), half, true, null, T("09:41:00"), 2.0), 0.5, out ids, out iv);
    Check("30분 간격, 09:40:00 → 그대로 10:00", at == T("10:00:00"));
    var plan = ChangeClock.Plan(T("19:40:10"), M("A", 30, "B", 60), true, null, T("19:41:10"), 2.0);
    Check("미룬 모니터 표시 (Held)", plan[0].Held && plan[1].Held);
    plan = ChangeClock.Plan(T("19:40:10"), M("A", 30), true, null, T("19:40:20"), 2.0);
    Check("미루기 시각보다 칸이 뒤면 그대로 (19:40:30, Held 아님)", plan[0].Next == T("19:40:30") && !plan[0].Held);
    at = ChangeClock.Earliest(ChangeClock.Plan(T("19:40:10"), same, false, null, T("19:41:10"), 2.0), 1.5, out ids, out iv);
    Check("정각 맞춤이 아닐 때도 1분 뒤 (30초 간격 → 19:41:10)", at == T("19:41:10"));

    Console.WriteLine("5) 정각 맞춤이 아닐 때: 모니터마다 '지난번 + 간격'");
    var due = new Dictionary<string, DateTime>();
    var nm = M("A", 30, "B", 60);
    plan = ChangeClock.Plan(T("10:00:00"), nm, false, due, DateTime.MinValue, 2.0);
    at = ChangeClock.Earliest(plan, 1.5, out ids, out iv);
    Check("처음: A 10:00:30 만", at == T("10:00:30") && Ids(ids) == "A");
    due["A"] = T("10:00:30").AddSeconds(30); due["B"] = plan[1].Next;   // A 를 바꾼 뒤
    plan = ChangeClock.Plan(T("10:00:31"), nm, false, due, DateTime.MinValue, 2.0);
    at = ChangeClock.Earliest(plan, 1.5, out ids, out iv);
    Check("A 를 바꾼 뒤: 10:01:00 에 A,B 같이 (" + Ids(ids) + ")", at == T("10:01:00") && Ids(ids) == "A,B" && iv == 30);
    due["B"] = T("10:01:01");
    plan = ChangeClock.Plan(T("10:00:40"), nm, false, due, DateTime.MinValue, 2.0);
    at = ChangeClock.Earliest(plan, 1.5, out ids, out iv);
    Check("1.5초 안이면 같이 (A 10:01:00, B 10:01:01)", Ids(ids) == "A,B");

    Console.WriteLine("6) 기타");
    Check("간격은 30초 ~ 7일로", ChangeClock.Clamp(5) == 30 && ChangeClock.Clamp(99999999) == 7 * 24 * 3600);
    Check("모두 같은지", ChangeClock.AllSame(same) && !ChangeClock.AllSame(nm));
    Check("다른 일이 돌 때 기다리는 한도: 30초 → 15초, 1분 → 15초", ChangeClock.WaitLimitSec(30) == 15 && ChangeClock.WaitLimitSec(60) == 15);
    Check("모니터 번호 글자 1·3번", ChangeClock.Numbers(new int[] { 1, 3 }) == "1·3번");
    at = ChangeClock.Earliest(new List<ChangeClock.Slot>(), 0.5, out ids, out iv);
    Check("모니터가 없으면 MaxValue", at == DateTime.MaxValue && ids.Count == 0);
    Console.WriteLine(fails == 0 ? "모두 통과" : "실패 " + fails);
    return fails;
  }
}
