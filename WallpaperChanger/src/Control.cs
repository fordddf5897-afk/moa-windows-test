using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.IO.Pipes;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace WallpaperChanger
{
    // ------------------------------------------------------------------
    // 바깥에서 조종하는 통로 (프로그램 실행기·로컬 AI·스크립트용)
    //  이름 있는 파이프 \\.\pipe\WallpaperChanger.Control 에 한 줄 명령을 보내면 한 줄 JSON 으로 답함
    //  명령줄로도 됨: WallpaperChanger2.exe /pause 30, /dnd on, /resume, /profile 게임, /status ...
    //  명령: next · pause [분] · resume · dnd [on|off] [분] · profile <이름> · profiles · save-profile <이름>
    //        favorite [모니터 번호] · hide [모니터 번호] · status · open · help
    // ------------------------------------------------------------------
    public static class ControlPipe
    {
        public const string Name = "WallpaperChanger.Control";
        static Thread thread;
        static volatile bool stopping;

        public static readonly string[] Commands = { "next", "pause", "resume", "dnd", "profile", "profiles", "save-profile", "favorite", "hide", "status", "open", "help" };

        public const string HelpText =
            "next [mon=N] | prev [mon=N] | pause [분] [mon=N] | resume [mon=N] | dnd [on|off] [분] [mon=N] | profile <이름> | profiles | save-profile <이름> | " +
            "favorite [모니터] | hide [모니터] | player | status | open | help";

        // handler: 명령 한 줄 → 답 (JSON). 파이프를 기다리는 스레드에서 부름 (화면 쪽 일은 handler 가 넘김)
        public static void Start(Func<string, string> handler)
        {
            if (thread != null) return;
            stopping = false;
            thread = new Thread(delegate ()
            {
                while (!stopping)
                {
                    try
                    {
                        using (NamedPipeServerStream server = new NamedPipeServerStream(Name, PipeDirection.InOut, 1, PipeTransmissionMode.Byte, PipeOptions.Asynchronous))
                        {
                            server.WaitForConnection();
                            if (stopping) break;
                            StreamReader r = new StreamReader(server, new UTF8Encoding(false));
                            // 6.9.3: 붙기만 하고 5초 동안 말이 없거나 답을 안 읽어 가는 상대는 끊음 (그동안 다른 명령을 못 받지 않게)
                            Task<string> asked = r.ReadLineAsync();
                            if (!Within(asked, 5000)) { Drop(server); continue; }
                            string line = asked.Result ?? "";
                            string reply;
                            try { reply = handler(line); }
                            catch (Exception ex) { reply = Reply(false, "오류: " + ex.Message); }
                            byte[] data = new UTF8Encoding(false).GetBytes((reply ?? "") + "\n");
                            if (!Within(server.WriteAsync(data, 0, data.Length), 5000)) { Drop(server); continue; }
                            NamedPipeServerStream s = server;
                            if (!Within(Task.Factory.StartNew(delegate { try { s.WaitForPipeDrain(); } catch (Exception) { } }), 5000)) Drop(server);
                        }
                    }
                    catch (Exception ex)
                    {
                        if (stopping) break;
                        Log.Write("조종 통로 오류: " + ex.Message);
                        Thread.Sleep(1000);
                    }
                }
            });
            thread.Name = "조종 통로";
            thread.IsBackground = true;
            thread.Start();
        }

        // ms 안에 끝났으면 true. 오류로 끝났으면 그 오류를 던짐
        static bool Within(Task t, int ms)
        {
            t.ContinueWith(delegate (Task x) { Exception ignore = x.Exception; }, TaskContinuationOptions.OnlyOnFaulted);   // 끊은 뒤에 난 오류는 넘김
            try { return t.Wait(ms); }
            catch (AggregateException ex) { throw ex.InnerException ?? ex; }
        }

        static void Drop(NamedPipeServerStream server)
        {
            Log.Write("조종 통로: 붙은 상대가 5초 동안 답이 없어서 끊었어요");
            try { server.Disconnect(); } catch (Exception) { }
        }

        public static void Stop()
        {
            stopping = true;
            try { Send("ping", 300); } catch (Exception) { }
        }

        // 실행 중인 프로그램에 명령 보내기. 답(JSON) 또는 예외
        public static string Send(string line, int timeoutMs)
        {
            using (NamedPipeClientStream c = new NamedPipeClientStream(".", Name, PipeDirection.InOut))
            {
                c.Connect(timeoutMs);
                byte[] data = new UTF8Encoding(false).GetBytes(line.Replace("\r", " ").Replace("\n", " ") + "\n");
                c.Write(data, 0, data.Length);
                c.Flush();
                StreamReader r = new StreamReader(c, new UTF8Encoding(false));
                return r.ReadLine() ?? "";
            }
        }

        public static string Reply(bool ok, string message)
        {
            Dictionary<string, object> d = new Dictionary<string, object>();
            d["ok"] = ok;
            d["message"] = message ?? "";
            return Compact(d);
        }

        public static string Compact(object v)
        {
            string s = MiniJson.Write(v);
            StringBuilder b = new StringBuilder();
            bool inStr = false, esc = false;
            foreach (char c in s)
            {
                if (inStr)
                {
                    b.Append(c);
                    if (esc) esc = false;
                    else if (c == '\\') esc = true;
                    else if (c == '"') inStr = false;
                    continue;
                }
                if (c == '"') { inStr = true; b.Append(c); continue; }
                if (c == '\n' || c == '\r') continue;
                if (c == ' ' && b.Length > 0 && (b[b.Length - 1] == ' ' || b[b.Length - 1] == '{' || b[b.Length - 1] == '[' || b[b.Length - 1] == ',')) continue;
                b.Append(c);
            }
            return b.ToString();
        }

        // 명령줄 인자 → 명령 한 줄 (/pause 30 → "pause 30"). 조종 명령이 아니면 null
        public static string FromArgs(string[] args)
        {
            if (args == null || args.Length == 0) return null;
            string first = args[0].Trim();
            if (!first.StartsWith("/") && !first.StartsWith("-")) return null;
            string cmd = first.TrimStart('/', '-').ToLowerInvariant();
            if (cmd == "cmd") { string[] rest = new string[args.Length - 1]; Array.Copy(args, 1, rest, 0, rest.Length); return string.Join(" ", rest); }
            if (Array.IndexOf(Commands, cmd) < 0 || cmd == "next" || cmd == "open") return null;   // next·open 은 예전 방식 그대로
            List<string> parts = new List<string>();
            parts.Add(cmd);
            for (int i = 1; i < args.Length; i++) parts.Add(args[i]);
            return string.Join(" ", parts.ToArray());
        }

        [DllImport("kernel32.dll")] static extern bool AttachConsole(int pid);

        // 명령줄에서 불렀을 때 답을 그 콘솔에 보여 줌 (창 프로그램이라 콘솔이 없으면 조용히 넘어감)
        public static void PrintToParentConsole(string text)
        {
            try
            {
                if (!AttachConsole(-1)) return;
                StreamWriter w = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false));
                w.AutoFlush = true;
                w.WriteLine();
                w.WriteLine(text);
            }
            catch (Exception) { }
        }
    }

    // 방해 금지: 움직이는 바탕화면(GIF·영상·꾸미기)도 멈춤
    public static class Quiet
    {
        public static volatile bool Hold;

        // 멈춤이 끝나는 때: 오늘이면 "21:15", 다른 날이면 "내일 03:00" / "12월 25일 03:00" (6.9.5: 긴 시간도 정할 수 있어서)
        public static string Clock(DateTime t)
        {
            int days = (t.Date - DateTime.Now.Date).Days;
            return (days == 0 ? "" : days == 1 ? "내일 " : t.Month + "월 " + t.Day + "일 ") + t.ToString("HH:mm");
        }
    }

    // ------------------------------------------------------------------
    // 모니터별 멈춤·방해 금지 + 다른 프로그램(모아 등)이 건 멈춤
    //  멈춤 = 그 모니터 사진만 그대로, 방해 금지 = 그 모니터의 GIF·영상·꾸미기 움직임까지 쉼
    //  6.9.3: 번호가 아니라 모니터 id 로 기억 (1번을 끄면 번호가 하나씩 당겨져서 다른 모니터가 멈췄음). 번호 ↔ id 는 TrayApp 이 바꿈
    //  6.10.0: 누가 걸었는지(Owner)도 기억. 하나라도 남아 있으면 멈춘 것이고, 다른 프로그램은 자기가 건 것만 풂
    //   사용자(플레이어·알림 메뉴·옛 명령)가 모든 모니터에 건 것은 전처럼 TrayApp 의 pauseUntil·dnd 가 맡음
    // ------------------------------------------------------------------
    public static class MonitorHold
    {
        public const string All = "*";    // 모든 모니터 (다른 프로그램이 건 것만)
        public const string Me = "";      // 사용자

        public class Entry { public string Id, Owner; public DateTime Until; public bool Dnd; }
        static readonly List<Entry> holds = new List<Entry>();
        static readonly object gate = new object();

        static bool Same(string a, string b) { return string.Equals(a, b, StringComparison.OrdinalIgnoreCase); }

        // minutes <= 0 이면 다시 켤 때까지 (다른 프로그램이 건 것이면 그 프로그램이 풀 때까지)
        public static void Set(string id, int minutes, bool dnd) { Set(id, minutes, dnd, Me); }
        public static void Set(string id, int minutes, bool dnd, string owner)
        {
            lock (gate)
            {
                holds.RemoveAll(e => Same(e.Id, id) && e.Owner == owner);
                holds.Add(new Entry { Id = id, Owner = owner, Until = minutes > 0 ? DateTime.Now.AddMinutes(minutes) : DateTime.MaxValue, Dnd = dnd });
            }
        }

        static Entry[] Take(Predicate<Entry> which)
        {
            lock (gate) { List<Entry> l = holds.FindAll(which); holds.RemoveAll(which); return l.ToArray(); }
        }

        // 사용자가 푸는 것: 누가 걸었든 그 모니터 것 모두 / 전부 (다른 프로그램이 모든 모니터에 건 것도)
        public static bool Clear(string id) { return Take(e => Same(e.Id, id)).Length > 0; }
        public static bool ClearAll() { return Take(e => true).Length > 0; }

        // 다른 프로그램이 푸는 것: 자기가 건 것만 (id 가 null 이면 자기 것 전부). untimed = 시간을 정하지 않은 것만
        public static Entry[] ClearOwner(string owner, string id, bool untimed)
        {
            return Take(e => e.Owner == owner && (id == null || Same(e.Id, id)) && (!untimed || e.Until == DateTime.MaxValue));
        }

        // 여럿이 걸었을 때 보여 줄 하나: 방해 금지 먼저, 그다음 더 오래가는 것, 같으면 사용자 것
        public static bool Stronger(Entry a, Entry b)
        {
            if (b == null || a == null) return a != null;
            if (a.Dnd != b.Dnd) return a.Dnd;
            return a.Until != b.Until ? a.Until > b.Until : a.Owner == Me && b.Owner != Me;
        }

        static Entry Top(string id, bool late)
        {
            if (id == null) return null;
            Entry best = null;
            lock (gate) foreach (Entry e in holds) if (Same(e.Id, id) && (late || DateTime.Now < e.Until) && Stronger(e, best)) best = e;
            return best;
        }

        // 다른 프로그램이 모든 모니터에 건 것. 시간이 다 된 것도 Expire 가 치울 때까지는 남음 (그때 시간표를 다시 시작하므로)
        public static Entry TopAll { get { return Top(All, true); } }

        public static bool PhotoHeld(string id) { return Top(id, false) != null; }
        public static bool MotionHeld(string id) { Entry e = Top(id, false); return e != null && e.Dnd; }
        public static DateTime? Until(string id) { Entry e = Top(id, false); return e != null ? e.Until : (DateTime?)null; }
        public static Entry Of(string id) { return Top(id, false); }   // 그 모니터 하나에 건 것 중 보여 줄 하나 (없으면 null)

        // 하나만 멈춘 모니터들
        public static string[] Held()
        {
            List<string> l = new List<string>();
            foreach (Entry e in List()) if (e.Id != All && !l.Exists(x => Same(x, e.Id))) l.Add(e.Id);
            return l.ToArray();
        }

        public static Entry[] List() { lock (gate) return holds.FindAll(e => DateTime.Now < e.Until).ToArray(); }

        // 시간이 다 된 것을 지우고 돌려줌
        public static Entry[] Expire() { return Take(e => DateTime.Now >= e.Until); }

        // "멈춤 (15:30까지)" / "방해 금지 (다시 켤 때까지)" / "방해 금지 (모아가 풀 때까지)" / ""
        public static string Describe(string id)
        {
            Entry e = Of(id);
            return e == null ? "" : (e.Dnd ? "방해 금지" : "멈춤") + " " + When(e);
        }

        public static string When(Entry e)
        {
            string who = e.Owner == Me ? "" : OrderDesk.NameOf(e.Owner);
            if (e.Until == DateTime.MaxValue) return who.Length == 0 ? "(다시 켤 때까지)" : "(" + OrderDesk.WithGa(who) + " 풀 때까지)";
            return "(" + (who.Length == 0 ? "" : who + " · ") + Quiet.Clock(e.Until) + "까지)";
        }

        // 명령에서 모니터 번호 꺼내기: "mon=3" / "monitor=3" / "모니터=3" / "3번" (없으면 0, 6.9.9: 번호가 아니면 -1). 꺼낸 낱말은 지움
        public static int TakeMonitor(ref string[] words)
        {
            List<string> rest = new List<string>();
            int mon = 0;
            foreach (string w in words)
            {
                string t = w.ToLowerInvariant();
                int v;
                string num = null;
                bool named = false;
                foreach (string pre in new string[] { "mon=", "monitor=", "모니터=" }) if (t.StartsWith(pre)) { num = t.Substring(pre.Length); named = true; }
                if (num == null && t.EndsWith("번") && t.Length > 1) num = t.Substring(0, t.Length - 1);
                if (num != null && int.TryParse(num, out v) && v > 0) { mon = v; continue; }
                if (named) { mon = -1; continue; }
                rest.Add(w);
            }
            words = rest.ToArray();
            return mon;
        }
    }

    // ------------------------------------------------------------------
    // 사진 즐겨찾기 / 다시 안 보기 + 방주 정리기 사진 정보 (bangju-photos.json)
    // ------------------------------------------------------------------
    public static class PhotoPrefs
    {
        static HashSet<string> fav, hidden;
        static long favStamp = -1, hideStamp = -1;
        static readonly object gate = new object();

        public static string FavoritesPath { get { return Path.Combine(AppInfo.Dir, "즐겨찾기.txt"); } }
        public static string HiddenPath { get { return Path.Combine(AppInfo.Dir, "안 보기.txt"); } }

        static DateTime retryAt;   // 6.9.7: 못 읽었으면 2초 뒤에 다시 읽음

        // 지금 내용을 확실히 알 때만 true. 6.9.7: 잠깐 못 읽으면 마지막으로 읽은 목록을 그대로 씀
        //  (예전엔 빈 목록으로 알고 있다가, 다음에 ♥·⊘ 를 누를 때 나머지를 모두 지웠음)
        static bool Load(string path, ref HashSet<string> cache, ref long stamp, bool must)
        {
            long st = -2;
            try { if (File.Exists(path)) st = File.GetLastWriteTimeUtc(path).Ticks ^ new FileInfo(path).Length; } catch (Exception) { }
            if (cache != null && st == stamp) return true;
            if (!must && cache != null && DateTime.UtcNow < retryAt) return false;
            HashSet<string> s = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            try
            {
                foreach (string line in SafeFile.ReadLines(path, Encoding.UTF8))
                {
                    string t = line.Trim();
                    if (t.Length > 0 && !t.StartsWith("#")) s.Add(t);
                }
            }
            catch (Exception ex)
            {
                retryAt = DateTime.UtcNow.AddSeconds(2);
                if (cache == null) { cache = new HashSet<string>(StringComparer.OrdinalIgnoreCase); stamp = -1; }
                Log.Write("목록 파일을 잠깐 읽지 못했어요 (다시 해 볼게요): " + Path.GetFileName(path) + " - " + ex.Message);
                return false;
            }
            cache = s; stamp = st;
            return true;
        }

        static bool Save(string path, HashSet<string> set, string title)
        {
            try
            {
                List<string> lines = new List<string>();
                lines.Add("# " + title + " - 한 줄에 사진 하나 (지우면 목록에서 빠져요)");
                List<string> items = new List<string>(set);
                items.Sort(StringComparer.OrdinalIgnoreCase);
                lines.AddRange(items);
                // 6.9.7: 한 번에 바꿔치기 (저장하다 꺼져도 목록이 잘리지 않음)
                SafeFile.Write(path, string.Join("\r\n", lines.ToArray()) + "\r\n", new UTF8Encoding(true), false, true);
                return true;
            }
            catch (Exception ex) { Log.Write(title + " 목록을 저장하지 못했어요 - " + ex.Message); return false; }
        }

        // 돌려준 목록은 바뀌지 않음 (6.9.7: 고칠 때는 새 목록을 만들어 바꿔치기 → 다른 스레드가 보고 있어도 됨)
        public static HashSet<string> Favorites { get { lock (gate) { Load(FavoritesPath, ref fav, ref favStamp, false); return fav; } } }
        public static HashSet<string> Hidden { get { lock (gate) { Load(HiddenPath, ref hidden, ref hideStamp, false); return hidden; } } }

        public static bool IsFavorite(string item) { return item != null && Favorites.Contains(item); }

        // 저장했으면 true
        public static bool SetFavorite(string item, bool on)
        {
            lock (gate)
            {
                if (!Load(FavoritesPath, ref fav, ref favStamp, true)) return false;
                HashSet<string> s = new HashSet<string>(fav, StringComparer.OrdinalIgnoreCase);
                if (on) s.Add(item); else s.Remove(item);
                if (!Save(FavoritesPath, s, "즐겨찾기 (자주 나옴)")) return false;
                fav = s;
                favStamp = -1;
                return true;
            }
        }

        public static bool Hide(string item)
        {
            lock (gate)
            {
                if (!Load(HiddenPath, ref hidden, ref hideStamp, true)) return false;
                HashSet<string> s = new HashSet<string>(hidden, StringComparer.OrdinalIgnoreCase);
                s.Add(item);
                if (!Save(HiddenPath, s, "다시 안 보기")) return false;
                hidden = s;
                hideStamp = -1;
                return true;
            }
        }

        public static bool ClearHidden()
        {
            lock (gate)
            {
                HashSet<string> s = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                if (!Save(HiddenPath, s, "다시 안 보기")) return false;
                hidden = s;
                hideStamp = -1;
                return true;
            }
        }

        static string FileOf(string item)
        {
            int q = item.LastIndexOf('?');
            return q > 0 && File.Exists(item.Substring(0, q)) ? item.Substring(0, q) : item;   // 영상 구간 "파일?2"
        }

        // 고르기 전에: 다시 안 보기는 빼고(다 빠지면 그대로), 방주 정리기 정보가 있으면 연사 중 가장 선명한 것만
        public static List<string> Filter(List<string> items, string folder, bool useBangju)
        {
            HashSet<string> h = Hidden;
            BangjuInfo b = useBangju ? BangjuInfo.For(folder) : null;
            if (h.Count == 0 && b == null) return items;
            List<string> l = new List<string>();
            foreach (string it in items)
            {
                if (h.Contains(it) || h.Contains(FileOf(it))) continue;
                if (b != null && b.IsExtraBurstShot(FileOf(it))) continue;
                l.Add(it);
            }
            return l.Count > 0 ? l : items;
        }

        // 무작위 순서: 즐겨찾기(3배)·몇 년 전 오늘 찍은 사진(4배)이 앞쪽에 올 확률이 높게
        public static List<string> WeightedShuffle(List<string> items, Random rng, string folder, bool useBangju)
        {
            HashSet<string> f = Favorites;
            BangjuInfo b = useBangju ? BangjuInfo.For(folder) : null;
            List<KeyValuePair<double, string>> keyed = new List<KeyValuePair<double, string>>(items.Count);
            DateTime today = DateTime.Today;
            foreach (string it in items)
            {
                double w = 1;
                if (f.Count > 0 && (f.Contains(it) || f.Contains(FileOf(it)))) w *= 3;
                if (b != null && b.IsAnniversary(FileOf(it), today)) w *= 4;
                double u = Math.Max(1e-12, rng.NextDouble());
                keyed.Add(new KeyValuePair<double, string>(Math.Pow(u, 1.0 / w), it));
            }
            keyed.Sort(delegate (KeyValuePair<double, string> x, KeyValuePair<double, string> y) { return y.Key.CompareTo(x.Key); });
            List<string> l = new List<string>(keyed.Count);
            foreach (KeyValuePair<double, string> kv in keyed) l.Add(kv.Value);
            return l;
        }
    }

    // 방주 정리기가 내보낸 사진 정보 (bangju-photos.json, format "bangju-photos" version 1)
    //  사진 폴더나 그 위 두 단계 안에 있으면 씀
    public class BangjuInfo
    {
        class Entry { public DateTime? Taken; public string Burst; public bool Best; }
        readonly Dictionary<string, Entry> byPath = new Dictionary<string, Entry>(StringComparer.OrdinalIgnoreCase);
        static readonly Dictionary<string, KeyValuePair<long, BangjuInfo>> cache = new Dictionary<string, KeyValuePair<long, BangjuInfo>>(StringComparer.OrdinalIgnoreCase);
        static readonly Dictionary<string, KeyValuePair<DateTime, string>> found = new Dictionary<string, KeyValuePair<DateTime, string>>(StringComparer.OrdinalIgnoreCase);
        public int Count { get { return byPath.Count; } }

        public static BangjuInfo For(string folder)
        {
            if (string.IsNullOrEmpty(folder)) return null;
            string json = Find(folder);
            if (json == null) return null;
            long stamp;
            try { stamp = File.GetLastWriteTimeUtc(json).Ticks; } catch (Exception) { return null; }
            lock (cache)
            {
                KeyValuePair<long, BangjuInfo> c;
                if (cache.TryGetValue(json, out c) && c.Key == stamp) return c.Value;
            }
            BangjuInfo info = Load(json);
            lock (cache) cache[json] = new KeyValuePair<long, BangjuInfo>(stamp, info);
            if (info != null) Log.Write("방주 사진 정보를 씀: " + json + " (사진 " + info.Count + "장)");
            return info;
        }

        // 폴더 → json 위치 (1분 동안 기억)
        static string Find(string folder)
        {
            lock (found)
            {
                KeyValuePair<DateTime, string> f;
                if (found.TryGetValue(folder, out f) && (DateTime.Now - f.Key).TotalSeconds < 60) return f.Value;
            }
            string result = null;
            try
            {
                string d = folder;
                for (int i = 0; i < 3 && !string.IsNullOrEmpty(d); i++)
                {
                    string p = Path.Combine(d, "bangju-photos.json");
                    if (File.Exists(p)) { result = p; break; }
                    d = Path.GetDirectoryName(d.TrimEnd('\\', '/'));
                }
            }
            catch (Exception) { }
            if (result != null) lock (found) found[folder] = new KeyValuePair<DateTime, string>(DateTime.Now, result);   // 없으면 기억하지 않음 (새로 내보내면 바로 씀)
            return result;
        }

        static BangjuInfo Load(string json)
        {
            try
            {
                Dictionary<string, object> d = MiniJson.Parse(File.ReadAllText(json, Encoding.UTF8)) as Dictionary<string, object>;
                if (d == null || MiniJson.S(d, "format", "") != "bangju-photos") return null;
                string root = MiniJson.S(d, "root", "");
                if (root.Length == 0 || !Directory.Exists(root)) root = Path.GetDirectoryName(json);   // NAS 등 다른 곳에서 만들었으면 json 옆 기준
                BangjuInfo info = new BangjuInfo();
                List<object> photos = MiniJson.L(d, "photos");
                if (photos == null) return info;
                foreach (object o in photos)
                {
                    Dictionary<string, object> p = o as Dictionary<string, object>;
                    if (p == null) continue;
                    string file = MiniJson.S(p, "file", "");
                    if (file.Length == 0) continue;
                    Entry e = new Entry();
                    string taken = MiniJson.S(p, "taken_local", "");
                    DateTime t;
                    if (taken.Length >= 10 && DateTime.TryParse(taken.Substring(0, Math.Min(19, taken.Length)), CultureInfo.InvariantCulture, DateTimeStyles.None, out t)) e.Taken = t;
                    e.Burst = MiniJson.S(p, "burst", null);
                    e.Best = MiniJson.B(p, "best", false);
                    string full = Path.GetFullPath(Path.Combine(root, file.Replace('/', Path.DirectorySeparatorChar)));
                    info.byPath[full] = e;
                }
                return info;
            }
            catch (Exception ex) { Log.Write("방주 사진 정보를 읽지 못했어요 (" + json + ") - " + ex.Message); return null; }
        }

        Entry Get(string path)
        {
            Entry e;
            try { return byPath.TryGetValue(Path.GetFullPath(path), out e) ? e : null; } catch (Exception) { return null; }
        }

        // 연사 묶음에서 가장 선명한 사진이 아닌 것
        public bool IsExtraBurstShot(string path)
        {
            Entry e = Get(path);
            return e != null && !string.IsNullOrEmpty(e.Burst) && !e.Best;
        }

        // 몇 년 전 오늘 찍은 사진
        public bool IsAnniversary(string path, DateTime today)
        {
            Entry e = Get(path);
            return e != null && e.Taken.HasValue && e.Taken.Value.Month == today.Month && e.Taken.Value.Day == today.Day && e.Taken.Value.Year < today.Year;
        }
    }

    // ------------------------------------------------------------------
    // 프로필: 설정(settings.ini)을 이름 붙여 저장해 두고 바꿔 씀 (작업용·게임용·밤 ...)
    // ------------------------------------------------------------------
    public static class Profiles
    {
        public static string Folder { get { return Path.Combine(AppInfo.Dir, "프로필"); } }

        public static string SafeName(string name)
        {
            StringBuilder b = new StringBuilder();
            foreach (char c in (name ?? "").Trim())
            {
                if ("\\/:*?\"<>|".IndexOf(c) >= 0 || c < 32) b.Append('_'); else b.Append(c);
            }
            string s = b.ToString().Trim().TrimEnd('.');
            return s.Length > 60 ? s.Substring(0, 60) : s;
        }

        public static List<string> List()
        {
            List<string> l = new List<string>();
            try
            {
                if (Directory.Exists(Folder))
                    foreach (string f in Directory.GetFiles(Folder, "*.ini")) l.Add(Path.GetFileNameWithoutExtension(f));
            }
            catch (Exception) { }
            l.Sort(StringComparer.CurrentCultureIgnoreCase);
            return l;
        }

        public static string PathOf(string name) { return Path.Combine(Folder, SafeName(name) + ".ini"); }

        public static bool Exists(string name)
        {
            string n = SafeName(name);
            return n.Length > 0 && File.Exists(PathOf(n));
        }

        // 지금 설정을 프로필로 저장
        public static bool Save(string name, out string error)
        {
            error = "";
            string n = SafeName(name);
            if (n.Length == 0) { error = "이름이 비어 있어요"; return false; }
            try
            {
                Directory.CreateDirectory(Folder);
                if (!File.Exists(AppInfo.SettingsPath)) { error = "저장된 설정이 아직 없어요"; return false; }
                SafeFile.CopyTo(AppInfo.SettingsPath, PathOf(n), false);   // 6.9.3: 한 번에 바꿔치기
                return true;
            }
            catch (Exception ex) { error = ex.Message; return false; }
        }

        // ---- 6.11.0: 설정 창 '프로필' 탭과 모아가 같이 쓰는 일 (SettingsProfileTab.cs 에서 옮김, 하는 일은 그대로) ----
        // 바꾸는 간격 글: "30분" · "30초 (모니터마다)". 못 읽으면 ""
        public static string IntervalOf(string name)
        {
            string interval = "";
            try
            {
                int sec;
                string v;
                List<IniSection> ini = Ini.Load(PathOf(name));
                if (ini.Count > 0 && ini[0].Values.TryGetValue("IntervalSeconds", out v) && int.TryParse(v, out sec)) interval = ConfigStore.IntervalText(sec);
                // 6.9.0: 모니터마다 따로 정한 간격이 있으면 표시
                bool same = ini.Count > 0 && ini[0].Values.TryGetValue("SameForAll", out v) && v.Trim().ToLowerInvariant() == "true";
                bool own = false;
                if (!same) foreach (IniSection sec2 in ini) if (sec2.Name.StartsWith("Monitor ", StringComparison.OrdinalIgnoreCase) && sec2.GetInt("OwnInterval", 0) > 0) own = true;
                if (own) interval += " (모니터마다)";
            }
            catch (Exception) { }
            return interval;
        }

        public static string SavedAt(string name)
        {
            try { return File.GetLastWriteTime(PathOf(name)).ToString("yyyy-MM-dd HH:mm"); } catch (Exception) { return ""; }
        }

        // 지금 설정을 이 이름으로 (새로 또는 덮어쓰기). 지금 쓰는 프로필도 이것이 됨
        public static bool Keep(string name, bool over, out string error)
        {
            if (!Save(name, out error)) return false;
            Engine.SetText("Profile", SafeName(name));
            Log.Write((over ? "프로필 덮어씀: " : "프로필 저장: ") + SafeName(name));
            return true;
        }

        // 이름 바꾸기 (예약도 새 이름으로). plans = 같이 바꾼 예약 수
        public static bool Rename(string name, string to, out int plans, out string error)
        {
            plans = 0;
            error = "";
            try { File.Move(PathOf(name), PathOf(to)); }
            catch (Exception ex) { error = ex.Message; return false; }
            if (Engine.GetText("Profile") == name) Engine.SetText("Profile", to);
            try
            {
                bool enabled;
                List<ProfileSchedule.Rule> rules = ProfileSchedule.Load(out enabled);
                foreach (ProfileSchedule.Rule r in rules) if (r.Profile == name) { r.Profile = to; plans++; }
                if (plans > 0) ProfileSchedule.Save(rules, enabled);
            }
            catch (Exception) { }
            Log.Write("프로필 이름 바꿈: " + name + " → " + to + (plans > 0 ? " (예약 " + plans + "개도)" : ""));
            return true;
        }

        // 이 프로필을 쓰는 예약 수
        public static int PlansOf(string name)
        {
            int used = 0;
            try
            {
                bool enabled;
                foreach (ProfileSchedule.Rule r in ProfileSchedule.Load(out enabled)) if (r.Profile == name) used++;
            }
            catch (Exception) { }
            return used;
        }

        // 지운 프로필은 바로 없애지 않고 프로필 폴더의 '지운 것' 폴더로 옮김 (되살릴 수 있게)
        public static bool Discard(string name, out string error)
        {
            error = "";
            try
            {
                string bin = Path.Combine(Folder, "지운 것");
                Directory.CreateDirectory(bin);
                string dst = Path.Combine(bin, SafeName(name) + ".ini");
                if (File.Exists(dst)) File.Delete(dst);
                File.Move(PathOf(name), dst);
            }
            catch (Exception ex) { error = ex.Message; return false; }
            if (Engine.GetText("Profile") == name) Engine.SetText("Profile", "");
            Log.Write("프로필 지움: " + name + " ('지운 것' 폴더로)");
            return true;
        }

        // 프로필을 지금 설정으로 (지금 설정은 settings.bak.ini 로 남김)
        public static bool Apply(string name, out string error)
        {
            error = "";
            string n = SafeName(name);
            string p = PathOf(n);
            if (!File.Exists(p)) { error = "'" + name + "' 프로필이 없어요"; return false; }
            try
            {
                lock (SafeFile.Gate)   // 6.9.3: 바꾸는 사이에 다른 스레드가 반쯤 쓴 설정을 읽지 않게
                {
                    if (File.Exists(AppInfo.SettingsPath)) SafeFile.CopyTo(AppInfo.SettingsPath, Path.Combine(AppInfo.Dir, "settings.bak.ini"), false);
                    SafeFile.CopyTo(p, AppInfo.SettingsPath, true);
                }
                return true;
            }
            catch (Exception ex) { error = ex.Message; return false; }
        }
    }

    // 상태 파일 (status.json): 다른 프로그램이 지금 바탕화면 그림·멈춤 상태 등을 읽어 감
    public static class StatusFile
    {
        public static string Path_ { get { return Path.Combine(AppInfo.Dir, "status.json"); } }

        public static void Write(Dictionary<string, object> status)
        {
            try
            {
                SafeFile.Write(Path_, MiniJson.Write(status) + "\n", new UTF8Encoding(false), false, false);   // 6.9.3: 읽는 쪽에서 파일이 없는 순간이 없게
            }
            catch (Exception) { }
        }
    }
}
