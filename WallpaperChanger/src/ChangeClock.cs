// 6.9.0: 모니터마다 바꾸는 간격 — 모니터마다 다음 시각을 정하고, 가장 이른 시각에 그때 같이 바뀌는 모니터만 바꿈
//  정각 맞춤이면 모니터마다 자기 간격의 정각 (30초 · 1분이면 매분 0초에 둘이 같이 → 이어서 흐르기, 30초엔 30초 모니터만)
//  정각 맞춤이 아니면 모니터마다 '지난번 바꾼 때 + 간격'
//  켤 때 이어서 본 뒤에는 notBefore 전에 오는 칸을 건너뜀 (첫 바꾸기 미루기)
using System;
using System.Collections.Generic;

namespace WallpaperChanger
{
    public static class ChangeClock
    {
        public class Slot
        {
            public string Id;
            public int Interval;     // 초
            public DateTime Next;
            public bool Held;        // notBefore 때문에 뒤로 밀림
        }

        public static int Clamp(int seconds)
        {
            return Math.Max(StoredConfig.MinInterval, Math.Min(StoredConfig.MaxInterval, seconds));
        }

        // monitors: (모니터 id, 간격 초). due: 정각 맞춤이 아닐 때 모니터마다 정해 둔 다음 시각 (없는 모니터는 now + 간격)
        public static List<Slot> Plan(DateTime now, IList<KeyValuePair<string, int>> monitors, bool aligned,
                                      IDictionary<string, DateTime> due, DateTime notBefore, double minAheadSec)
        {
            List<Slot> l = new List<Slot>();
            foreach (KeyValuePair<string, int> kv in monitors)
            {
                Slot s = new Slot();
                s.Id = kv.Key ?? "";
                s.Interval = Clamp(kv.Value);
                DateTime t, d;
                if (aligned) t = ClockSchedule.Next(now, s.Interval, minAheadSec);
                else t = due != null && due.TryGetValue(s.Id, out d) ? d : now.AddSeconds(s.Interval);
                if (t < notBefore)
                {
                    t = aligned ? ClockSchedule.Next(notBefore, s.Interval, 0) : notBefore;
                    s.Held = true;
                }
                s.Next = t;
                l.Add(s);
            }
            return l;
        }

        // 가장 이른 시각과 그때 같이 바뀌는 모니터 (togetherSec 안에 드는 것까지). 그 모니터들 중 가장 짧은 간격도
        public static DateTime Earliest(List<Slot> slots, double togetherSec, out List<string> ids, out int interval)
        {
            ids = new List<string>();
            interval = 0;
            if (slots == null || slots.Count == 0) return DateTime.MaxValue;
            DateTime first = DateTime.MaxValue;
            foreach (Slot s in slots) if (s.Next < first) first = s.Next;
            foreach (Slot s in slots)
                if ((s.Next - first).TotalSeconds <= togetherSec)
                {
                    ids.Add(s.Id);
                    interval = interval == 0 ? s.Interval : Math.Min(interval, s.Interval);
                }
            return first;
        }

        // 간격이 모두 같은지 (플레이어 '모든 모니터를 같이 바꿔요')
        public static bool AllSame(IList<KeyValuePair<string, int>> monitors)
        {
            for (int i = 1; i < monitors.Count; i++) if (Clamp(monitors[i].Value) != Clamp(monitors[0].Value)) return false;
            return true;
        }

        // 바꿀 시각에 다른 일(모니터 구성 바뀜·한 모니터만 바꾸기 등)이 돌고 있으면: 이만큼 늦어질 때까지는 기다렸다가 바꿈
        //  (예전엔 바로 다음 칸으로 넘겨서 한 번 건너뜀). 간격의 절반, 길어도 15초
        public static double WaitLimitSec(int interval)
        {
            return Math.Min(15.0, Math.Max(1.0, interval / 2.0));
        }

        // "1·3번" 처럼
        public static string Numbers(IEnumerable<int> indexes)
        {
            List<string> l = new List<string>();
            foreach (int i in indexes) l.Add(i.ToString());
            return string.Join("·", l.ToArray()) + "번";
        }
    }

    // 정각 맞춤: 간격의 배수 시각 (30초 → :00·:30, 1분 → 매분 0초, 5분 → :00·:05…, 1시간 → 정시)
    //  하루보다 짧은 간격은 그날 자정부터 셈 (하루를 딱 나누지 않는 간격은 자정에 다시 맞춤), 하루 이상은 2000-01-01 자정부터
    public static class ClockSchedule
    {
        // now 보다 minAheadSec 초 이상 뒤인 첫 정각
        public static DateTime Next(DateTime now, int intervalSec, double minAheadSec)
        {
            if (intervalSec <= 0) intervalSec = 60;
            DateTime origin = intervalSec < 86400 ? now.Date : new DateTime(2000, 1, 1);
            double from = (now - origin).TotalSeconds + Math.Max(0, minAheadSec);
            long k = (long)Math.Ceiling(from / intervalSec - 1e-9);
            DateTime t = origin.AddSeconds(k * (double)intervalSec);
            if (intervalSec < 86400)
            {
                DateTime midnight = now.Date.AddDays(1);
                if (t > midnight) t = midnight;
                if ((t - now).TotalSeconds < minAheadSec) t = midnight.AddSeconds(intervalSec);
            }
            return new DateTime(t.Ticks - t.Ticks % TimeSpan.TicksPerSecond, t.Kind);
        }
    }
}
