// 6.8.0 프로필 예약: 요일 글자 · 시간표 · 파일 · 한 번만 바꾸기
// 빌드: csc /r:WallpaperChanger2.exe SchedTest.cs   실행: SchedTest.exe <작업 폴더>
using System; using System.IO; using System.Collections.Generic; using System.Globalization; using WallpaperChanger;
static class ST {
  static int fails;
  static void Check(string n, bool ok) { Console.WriteLine((ok ? "  통과 " : "  실패 ") + n); if (!ok) fails++; }
  static ProfileSchedule.Rule R(string days, string time, string prof) {
    ProfileSchedule.Rule r = new ProfileSchedule.Rule(); ProfileSchedule.TryParseDays(days, out r.Days);
    string[] p = time.Split(':'); r.Minute = int.Parse(p[0]) * 60 + int.Parse(p[1]); r.Profile = prof; return r; }
  static DateTime D(string s) { return DateTime.ParseExact(s, "yyyy-MM-dd HH:mm", CultureInfo.InvariantCulture); }
  static int Main(string[] args) {
    Console.OutputEncoding = new System.Text.UTF8Encoding(false);
    AppInfo.Dir = Path.GetFullPath(args.Length > 0 ? args[0] : "sched-run"); if (Directory.Exists(AppInfo.Dir)) Directory.Delete(AppInfo.Dir, true); Directory.CreateDirectory(AppInfo.Dir);
    Console.WriteLine("1) 요일 글자");
    int d;
    Check("매일·평일·주말", ProfileSchedule.TryParseDays("매일", out d) && d == 127 && ProfileSchedule.TryParseDays("평일", out d) && d == 31 && ProfileSchedule.TryParseDays("주말", out d) && d == 96);
    Check("월수금 → 다시 글자로 월수금", ProfileSchedule.TryParseDays("월수금", out d) && ProfileSchedule.DaysText(d) == "월수금");
    Check("월~금을 고르면 '평일'로", ProfileSchedule.TryParseDays("월화수목금", out d) && ProfileSchedule.DaysText(d) == "평일");
    Check("이상한 글자는 거부", !ProfileSchedule.TryParseDays("월x", out d) && !ProfileSchedule.TryParseDays("", out d));
    Check("2026-12-18 은 금요일 → 비트 16", ProfileSchedule.Bit(D("2026-12-18 10:00").DayOfWeek) == 16);

    Console.WriteLine("2) 시간표: 지금 따라야 할 예약");
    List<ProfileSchedule.Rule> rules = new List<ProfileSchedule.Rule> { R("평일", "08:30", "작업용"), R("매일", "23:00", "밤"), R("주말", "10:00", "주말") };
    DateTime at; ProfileSchedule.Rule r;
    r = ProfileSchedule.Latest(rules, D("2026-12-18 15:00"), out at);   // 금 15:00
    Check("금 15:00 → 금 08:30 작업용", r != null && r.Profile == "작업용" && at == D("2026-12-18 08:30"));
    r = ProfileSchedule.Latest(rules, D("2026-12-18 23:30"), out at);
    Check("금 23:30 → 금 23:00 밤", r != null && r.Profile == "밤" && at == D("2026-12-18 23:00"));
    r = ProfileSchedule.Latest(rules, D("2026-12-19 09:00"), out at);   // 토 09:00
    Check("토 09:00 → 금 23:00 밤 (주말 10:00 전)", r != null && r.Profile == "밤" && at == D("2026-12-18 23:00"));
    r = ProfileSchedule.Latest(rules, D("2026-12-21 08:00"), out at);   // 월 08:00
    Check("월 08:00 → 일 23:00 밤", r != null && r.Profile == "밤" && at == D("2026-12-20 23:00"));
    r = ProfileSchedule.Next(rules, D("2026-12-18 23:30"), out at);
    Check("다음: 토 10:00 주말", r != null && r.Profile == "주말" && at == D("2026-12-19 10:00"));
    Check("WhenText 내일", ProfileSchedule.WhenText(at, D("2026-12-18 23:30")) == "내일 10:00");
    rules[1].On = false;
    r = ProfileSchedule.Latest(rules, D("2026-12-18 23:30"), out at);
    Check("꺼 둔 줄은 빼고 → 금 08:30", r != null && r.Profile == "작업용");
    rules[1].On = true;

    Console.WriteLine("3) 파일 저장·읽기 (메모장으로 고쳐도)");
    ProfileSchedule.Save(rules, true);
    bool on; List<ProfileSchedule.Rule> back = ProfileSchedule.Load(out on);
    Check("켜기 + 3줄 그대로", on && back.Count == 3 && back[0].Profile == "작업용" && back[1].Minute == 23 * 60 && back[2].Days == 96);
    File.AppendAllText(ProfileSchedule.FilePath, "# (꺼 둠) 월수 07:00 아침 운동\n이상한 줄\n화 25:00 x\n토 06:05 여러 단어 프로필\n");
    back = ProfileSchedule.Load(out on);
    Check("꺼 둔 줄·띄어쓰기 프로필 읽음, 이상한 줄 건너뜀 (" + back.Count + "줄)", back.Count == 5 && !back[3].On && back[3].Profile == "아침 운동" && back[4].Profile == "여러 단어 프로필");

    Console.WriteLine("4) 언제 바꾸나 (한 번만, 저장한 때부터)");
    ProfileSchedule.Save(rules, true);   // 지금 시각이 기준
    DateTime now = DateTime.Now;
    r = ProfileSchedule.Due(now, out at);
    Check("저장한 직후엔 지난 예약을 따라가지 않음", r == null);
    Engine.SetText("ScheduleFired", D("2026-12-18 08:00").Ticks.ToString(CultureInfo.InvariantCulture));   // 08:00 에 마지막으로 봄
    r = ProfileSchedule.Due(D("2026-12-18 08:29"), out at);
    Check("08:29 → 아직", r == null);
    r = ProfileSchedule.Due(D("2026-12-18 08:30"), out at);
    Check("08:30 → 작업용", r != null && r.Profile == "작업용");
    ProfileSchedule.MarkFired(at);
    r = ProfileSchedule.Due(D("2026-12-18 12:00"), out at);
    Check("한 번 바꾸면 다음 예약까지 다시 안 함 (손으로 바꾼 것 유지)", r == null);
    r = ProfileSchedule.Due(D("2026-12-19 09:00"), out at);
    Check("PC 가 꺼져 있다 다음 날 켜면 지난 23:00 밤을 따라감", r != null && r.Profile == "밤" && at == D("2026-12-18 23:00"));
    // 6.10.1: 고친 직후 다른 프로그램이 파일을 잡고 있어도, 놓으면 읽음 (예전엔 다시 켤 때까지 예약이 모두 안 돌았음)
    System.Threading.Thread.Sleep(1100); ProfileSchedule.Save(rules, true);
    Engine.SetText("ScheduleFired", D("2026-12-18 08:00").Ticks.ToString(CultureInfo.InvariantCulture));
    using (new FileStream(ProfileSchedule.FilePath, FileMode.Open, FileAccess.Read, FileShare.None)) for (int i = 0; i < 3; i++) r = ProfileSchedule.Due(D("2026-12-18 08:30"), out at) ?? r;
    Check("예약 파일이 잡혀 있는 동안은 정하지 않음", r == null || r.Profile == "밤");
    r = ProfileSchedule.Due(D("2026-12-18 08:31"), out at);
    Check("놓으면 다시 읽어서 08:30 예약을 함", r != null && r.Profile == "작업용" && at == D("2026-12-18 08:30"));
    ProfileSchedule.MarkFired(D("2026-12-19 08:30"));
    // 아주 오래 잡혀 있어도 기록이 쌓이지 않고, 놓으면 1분(열두 번) 안에 읽음
    System.Threading.Thread.Sleep(1100); ProfileSchedule.Save(rules, true); Engine.SetText("ScheduleFired", D("2026-12-18 08:00").Ticks.ToString(CultureInfo.InvariantCulture));
    Func<int> said = delegate { int k = 0; foreach (string l in File.ReadAllLines(AppInfo.LogPath)) if (l.Contains("프로필 예약을")) k++; return k; }; int s0 = said();
    using (new FileStream(ProfileSchedule.FilePath, FileMode.Open, FileAccess.Read, FileShare.None)) for (int i = 0; i < 80; i++) ProfileSchedule.Due(D("2026-12-18 08:30"), out at);
    int s1 = said() - s0, tries = 0; r = null; while (r == null && tries < 13) { tries++; r = ProfileSchedule.Due(D("2026-12-18 08:30"), out at); }
    Check("80번 못 읽어도 기록은 두 줄 (" + s1 + "), 놓은 뒤 " + tries + "번 만에 읽음", s1 == 2 && r != null && tries <= 12);
    ProfileSchedule.MarkFired(D("2026-12-19 08:30"));
    ProfileSchedule.Save(rules, false);
    System.Threading.Thread.Sleep(1100);
    r = ProfileSchedule.Due(D("2026-12-25 09:00"), out at);
    Check("예약을 끄면 바꾸지 않음", r == null);
    File.Delete(ProfileSchedule.FilePath);
    r = ProfileSchedule.Due(D("2026-12-25 09:00"), out at);
    Check("예약 파일이 없으면 아무것도 안 함", r == null);
    Console.WriteLine(fails == 0 ? "모두 통과" : "실패 " + fails);
    return fails;
  }
}
