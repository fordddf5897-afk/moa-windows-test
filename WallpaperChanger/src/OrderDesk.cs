using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.IO.Pipes;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace WallpaperChanger
{
    // ------------------------------------------------------------------
    // 6.10.0: 주문 받는 창구 (모든 프로그램 공통 '연결 규칙' v1 — 모아·AI 비서 등)
    //  통로 \\.\pipe\WallpaperChanger-main-<사용자>. JSON 한 줄 주문 → JSON 한 줄 답, 연결 하나로 여러 번
    //   {"id": 1, "cmd": "hello", "args": {"client": "moa", "client_version": "0.19.0", "protocol": 1}}
    //   {"id": 2, "cmd": "wallpaper.dnd", "args": {"monitor": 2, "minutes": 30}}
    //  '{' 로 시작하지 않는 줄은 옛 한 줄 명령(Control.cs)으로 처리. 옛 통로 WallpaperChanger.Control 은 그대로 따로 있음
    //  여기는 말을 주고받는 일만 함. 무슨 주문이 있고 어떻게 하는지는 TrayAppOrders.cs
    // ------------------------------------------------------------------

    // 주문을 못 했을 때. code 는 연결 규칙의 것(bad_args · unknown_cmd · busy · not_found · failed), message 는 사람에게 그대로 보여 줄 글
    public class OrderError : Exception
    {
        public readonly string Code, Reason;
        public OrderError(string code, string message) : this(code, message, null) { }
        public OrderError(string code, string message, string reason) : base(message) { Code = code; Reason = reason; }
    }

    public class OrderDesk
    {
        public const int Protocol = 1;
        const int MaxGuests = 16;          // 한꺼번에 붙을 수 있는 연결
        const int MaxLine = 1024 * 1024;   // 한 줄 1MB
        const int MaxDepth = 32;           // JSON 이 겹치는 깊이 (너무 깊으면 읽다가 프로그램이 꺼질 수 있음)
        const int QuietMs = 10000;         // hello 를 안 한 연결이 말이 없으면 끊음
        const int WriteMs = 5000;          // 답을 안 읽어 가면 끊음
        const int MaxWaiting = 200;        // 안 읽어 간 줄이 이만큼 쌓이면 끊음

        public delegate object Work(Guest who, Dictionary<string, object> args);
        class Item { public string Title; public Work Do; public bool Changes, Apart; }
        readonly SortedDictionary<string, Item> menu = new SortedDictionary<string, Item>(StringComparer.Ordinal);

        public Func<Func<string>, string> OnScreen = delegate (Func<string> f) { return f(); };   // 화면 스레드에서 하고 결과를 돌려줌
        public Func<string, string> OldCommand;     // 옛 한 줄 명령 → 답
        public Func<bool> WindowOpen;               // 자기 창(설정 창·플레이어)이 떠 있는지

        // 메뉴에 더하기. hello 의 메뉴판은 여기서 저절로 나옴
        //  바로 끝나고 확인 없이 해도 되는 것 (long: false, changes: none)
        public void Add(string cmd, string title, Work work) { menu.Add(cmd, new Item { Title = title, Do = work }); }

        // 6.11.0: 설정·프로필을 바꾸는 주문 (changes: system). 사람이 확인한 뒤에 보내는 "confirmed": true 가 있어야 함
        public void AddChange(string cmd, string title, Work work) { menu.Add(cmd, new Item { Title = title, Do = work, Changes = true }); }

        // 6.11.0: 몇 초 걸릴 수 있는 주문 (사진 읽기 등). 화면 스레드 밖에서 하고, 다 되면 답을 보냄. 그사이 온 다른 주문은 먼저 답함
        public void AddApart(string cmd, string title, Work work) { menu.Add(cmd, new Item { Title = title, Do = work, Apart = true }); }

        // ---------------- 이름 ----------------
        // 연결 규칙: 사용자 이름은 파이썬 getpass.getuser() 와 같은 차례, 영문·숫자·_·- 밖의 글자는 _
        public static string PipeName { get { return "WallpaperChanger-main-" + UserPart(Environment.GetEnvironmentVariable); } }

        public static string UserPart(Func<string, string> env)
        {
            string user = null;
            foreach (string k in new string[] { "LOGNAME", "USER", "LNAME", "USERNAME" })
                if (string.IsNullOrEmpty(user)) user = env(k);
            if (string.IsNullOrEmpty(user)) user = Environment.UserName;
            StringBuilder b = new StringBuilder();
            foreach (char c in user) b.Append((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_' || c == '-' ? c : '_');
            return b.ToString();
        }

        // 프로그램 이름표(client) → 화면에 보여 줄 이름
        public static string NameOf(string client)
        {
            switch (client ?? "")
            {
                case "moa": return "모아";
                case "bangju": return "방주";
                default: return client ?? "";
            }
        }

        // "모아가" / "방주가" / "비서봇이"
        public static string WithGa(string name)
        {
            char c = name.Length > 0 ? name[name.Length - 1] : ' ';
            return name + (c >= '가' && c <= '힣' && (c - '가') % 28 != 0 ? "이" : "가");
        }

        // 이름표 다듬기: 소문자, 보이는 글자만, 40자까지
        static string CleanClient(string s)
        {
            StringBuilder b = new StringBuilder();
            foreach (char c in (s ?? "").Trim().ToLowerInvariant()) if (!char.IsControl(c) && b.Length < 40) b.Append(c);
            return b.ToString();
        }

        // ---------------- 손님 (연결 하나) ----------------
        public class Guest
        {
            readonly OrderDesk desk;
            readonly Stream stream;
            readonly Action drain;                        // 상대가 다 읽어 갈 때까지 기다림 (파이프만)
            readonly Queue<byte[]> outbox = new Queue<byte[]>();
            bool sending, closed;
            public volatile string Client = "";           // hello 로 알려 준 이름표 (안 했으면 "")

            internal Guest(OrderDesk d, Stream s, Action waitDrain) { desk = d; stream = s; drain = waitDrain; }

            // 기다리지 않음 (화면 스레드에서도 부름). 보내는 일은 따로 도는 스레드가
            internal void Send(string line)
            {
                bool full;
                lock (outbox)
                {
                    if (closed) return;
                    full = outbox.Count >= MaxWaiting;
                    if (!full) { outbox.Enqueue(new UTF8Encoding(false).GetBytes(line + "\n")); Monitor.PulseAll(outbox); }
                }
                if (full) ThreadPool.QueueUserWorkItem(delegate { Close(); });
            }

            internal void Close()
            {
                lock (outbox) { if (closed) return; closed = true; outbox.Clear(); Monitor.PulseAll(outbox); }
                try { stream.Dispose(); } catch (Exception) { }
            }

            internal void Writer()
            {
                while (true)
                {
                    byte[] data;
                    lock (outbox)
                    {
                        sending = false;
                        Monitor.PulseAll(outbox);
                        while (outbox.Count == 0 && !closed) Monitor.Wait(outbox);
                        if (closed) return;
                        data = outbox.Dequeue();
                        sending = true;
                    }
                    bool ok = false;
                    try { ok = Done(stream.WriteAsync(data, 0, data.Length), WriteMs); } catch (Exception) { }
                    if (!ok) { Close(); return; }
                }
            }

            // 줄마다 desk 에 넘기고 답을 보냄. 상대가 끊거나 말이 없으면 끝
            internal void Reader()
            {
                byte[] buf = new byte[4096];
                MemoryStream line = new MemoryStream();
                while (true)
                {
                    Task<int> t = stream.ReadAsync(buf, 0, buf.Length);
                    if (!Done(t, Client.Length > 0 ? Timeout.Infinite : QuietMs)) return;
                    int n = t.Result;
                    if (n <= 0) return;
                    int from = 0;
                    for (int i = 0; i < n; i++)
                    {
                        if (buf[i] != (byte)'\n') continue;
                        line.Write(buf, from, i - from);
                        from = i + 1;
                        string s = Encoding.UTF8.GetString(line.GetBuffer(), 0, (int)line.Length).Trim('\r', '\uFEFF');
                        line.SetLength(0);
                        if (s.Trim().Length == 0) continue;
                        string answer = desk.Handle(this, s);
                        if (answer != null) Send(answer);   // null = 따로 하는 중 (다 되면 보냄)
                        if (s.TrimStart().StartsWith("{") || Client.Length > 0) continue;
                        Finish();   // 옛 한 줄 명령은 옛 통로처럼 답 하나를 주고 끊음
                        return;
                    }
                    line.Write(buf, from, n - from);
                    if (line.Length <= MaxLine) continue;
                    Send(Bad("null", "bad_args", "주문 한 줄이 너무 길어요 (1MB 까지)", null));
                    Finish();
                    return;
                }
            }

            // 보낼 것을 다 보내고, 상대가 읽어 갈 때까지 (길어야 5초씩)
            void Finish()
            {
                lock (outbox)
                {
                    Stopwatch sw = Stopwatch.StartNew();
                    while (!closed && (outbox.Count > 0 || sending) && sw.ElapsedMilliseconds < WriteMs) Monitor.Wait(outbox, 100);
                }
                if (drain != null) Done(Task.Factory.StartNew(delegate { try { drain(); } catch (Exception) { } }), WriteMs);
            }

            // ms 안에 끝났으면 true (오류로 끝났으면 그 오류를 던짐)
            static bool Done(Task t, int ms)
            {
                t.ContinueWith(delegate (Task x) { Exception ignore = x.Exception; }, TaskContinuationOptions.OnlyOnFaulted);   // 끊은 뒤에 난 오류는 넘김
                return t.Wait(ms);
            }
        }

        readonly object gate = new object();
        readonly List<Guest> guests = new List<Guest>();
        readonly Dictionary<string, Stopwatch> gone = new Dictionary<string, Stopwatch>();   // 이름표 → 마지막 연결이 끊긴 때
        readonly HashSet<string> greeted = new HashSet<string>();   // 기록에 한 번 적은 손님
        volatile bool stopping;

        // 연결 하나를 맡음 (바로 돌아옴). 시험에서는 파이프가 아닌 것도 넘김
        public void Attach(Stream s, Action drain)
        {
            Guest g = new Guest(this, s, drain);
            lock (gate) guests.Add(g);
            Run("주문 답하기", g.Writer);
            Run("주문 받기", delegate
            {
                try { g.Reader(); }
                catch (Exception) { }   // 상대가 끊음
                finally { Leave(g); g.Close(); }
            });
        }

        static void Run(string name, ThreadStart work)
        {
            Thread t = new Thread(work);
            t.Name = name;
            t.IsBackground = true;
            t.Start();
        }

        void Leave(Guest g)
        {
            lock (gate)
            {
                guests.Remove(g);
                if (g.Client.Length > 0 && !guests.Exists(x => x.Client == g.Client)) gone[g.Client] = Stopwatch.StartNew();
            }
        }

        // 그 프로그램의 연결이 모두 끊긴 지 몇 초인지 (붙어 있으면 0)
        public double GoneSeconds(string client)
        {
            lock (gate)
            {
                Stopwatch sw;
                if (guests.Exists(x => x.Client == client)) return 0;
                return gone.TryGetValue(client, out sw) ? sw.Elapsed.TotalSeconds : double.MaxValue;
            }
        }

        // 진동벨: 바뀌었으니 다시 읽으라고 hello 한 손님 모두에게
        public void Changed(string what)
        {
            string line = null;
            lock (gate)
                foreach (Guest g in guests)
                {
                    if (g.Client.Length == 0) continue;
                    if (line == null) line = "{\"event\": \"changed\", \"what\": " + MiniJson.Quote(what) + "}";
                    g.Send(line);
                }
        }

        // ---------------- 주문 한 줄 → 답 한 줄 (따로 하는 주문이면 null, 답은 who 에게 나중에) ----------------
        public string Handle(Guest who, string line)
        {
            string id = "null";
            try
            {
                if (!line.TrimStart().StartsWith("{")) return OldCommand(line);
                if (TooDeep(line)) throw new OrderError("bad_args", "주문 모양이 잘못됐어요 (너무 깊게 겹쳐 있어요)");
                Dictionary<string, object> d;
                try { d = MiniJson.Parse(line) as Dictionary<string, object>; }
                catch (Exception ex) { throw new OrderError("bad_args", "주문을 읽지 못했어요: " + ex.Message); }
                object v;
                id = IdText(d.TryGetValue("id", out v) ? v : null);
                string cmd = d.TryGetValue("cmd", out v) ? v as string : null;
                if (string.IsNullOrEmpty(cmd)) throw new OrderError("bad_args", "무엇을 할지(cmd)가 없어요");
                Dictionary<string, object> args = new Dictionary<string, object>();
                if (d.TryGetValue("args", out v) && v != null)
                {
                    args = v as Dictionary<string, object>;
                    if (args == null) throw new OrderError("bad_args", "args 는 {…} 모양이어야 해요");
                }
                Work work;
                Item item = null;
                if (cmd == "hello") work = Hello;
                else if (menu.TryGetValue(cmd, out item)) work = item.Do;
                else throw new OrderError("unknown_cmd", "바탕화면 변경기에 없는 주문이에요: " + cmd);
                if (item != null && item.Changes && !(args.TryGetValue("confirmed", out v) && v is bool && (bool)v))
                    throw new OrderError("needs_confirm", "설정을 바꾸는 주문이에요. 사용자가 확인한 뒤에 보내 주세요.");
                if (item != null && item.Apart)
                {
                    ThreadPool.QueueUserWorkItem(delegate { who.Send(Answer(id, cmd, work, who, args)); });
                    return null;
                }
                string reply = null;
                OnScreen(delegate { return reply = Answer(id, cmd, work, who, args); });
                return reply;
            }
            catch (OrderError ex) { return Bad(id, ex.Code, ex.Message, ex.Reason); }
            catch (Exception ex) { return Bad(id, "failed", "지금은 주문을 받을 수 없어요: " + ex.Message, null); }   // 끝나는 중 등
        }

        // 주문을 하고 답 한 줄로. 오류도 그 자리에서 답으로 바꿈 (화면 스레드를 건너가면 다른 오류로 싸임)
        static string Answer(string id, string cmd, Work work, Guest who, Dictionary<string, object> args)
        {
            try { return "{\"id\": " + id + ", \"ok\": true, \"result\": " + ControlPipe.Compact(work(who, args) ?? new Dictionary<string, object>()) + "}"; }
            catch (OrderError ex) { return Bad(id, ex.Code, ex.Message, ex.Reason); }
            catch (Exception ex) { Log.Write("주문을 하다 오류 (" + cmd + "): " + ex); return Bad(id, "failed", ex.Message, null); }
        }

        static string Bad(string id, string code, string message, string reason)
        {
            return "{\"id\": " + id + ", \"ok\": false, \"error\": {\"code\": " + MiniJson.Quote(code) + ", \"message\": " + MiniJson.Quote(message) +
                   (reason != null ? ", \"reason\": " + MiniJson.Quote(reason) : "") + "}}";
        }

        // 받은 id 를 그대로 (숫자는 소수점 없이)
        static string IdText(object v)
        {
            if (v is string) return MiniJson.Quote((string)v);
            if (!(v is double)) return "null";
            double d = (double)v;
            return Math.Floor(d) == d && Math.Abs(d) < 9007199254740992.0 ? ((long)d).ToString(CultureInfo.InvariantCulture) : d.ToString("R", CultureInfo.InvariantCulture);
        }

        static bool TooDeep(string s)
        {
            int depth = 0;
            bool inStr = false;
            for (int i = 0; i < s.Length; i++)
            {
                char c = s[i];
                if (inStr) { if (c == '\\') i++; else if (c == '"') inStr = false; }
                else if (c == '"') inStr = true;
                else if (c == '{' || c == '[') { if (++depth > MaxDepth) return true; }
                else if (c == '}' || c == ']') depth--;
            }
            return false;
        }

        // hello: 누구인지 듣고 메뉴판을 줌. 이때부터 진동벨을 보냄
        object Hello(Guest who, Dictionary<string, object> args)
        {
            object v;
            string client = CleanClient(args.TryGetValue("client", out v) ? v as string : null);
            if (client.Length == 0) throw new OrderError("bad_args", "어느 프로그램인지(client) 알려 주세요");
            if (client == "user") throw new OrderError("bad_args", "'user' 는 사용자를 뜻하는 말이라 쓸 수 없어요");
            string version = args.TryGetValue("client_version", out v) ? v as string ?? "" : "";
            bool first;
            lock (gate)
            {
                string old = who.Client;
                who.Client = client;
                if (old.Length > 0 && old != client && !guests.Exists(x => x.Client == old)) gone[old] = Stopwatch.StartNew();
                first = greeted.Add(client + " " + version);
            }
            if (first) Log.Write("연결: " + (NameOf(client) + " " + version).Trim());
            Dictionary<string, object> d = new Dictionary<string, object>();
            d["app"] = "WallpaperChanger";
            d["name"] = "바탕화면 변경기";
            d["version"] = typeof(OrderDesk).Assembly.GetName().Version.ToString(3);
            d["protocol"] = Protocol;
            d["window"] = WindowOpen != null && WindowOpen();
            d["pid"] = Process.GetCurrentProcess().Id;
            List<object> l = new List<object>();
            foreach (KeyValuePair<string, Item> kv in menu)
            {
                Dictionary<string, object> m = new Dictionary<string, object>();
                m["cmd"] = kv.Key; m["title"] = kv.Value.Title; m["long"] = false; m["changes"] = kv.Value.Changes ? "system" : "none";
                l.Add(m);
            }
            d["menu"] = l;
            return d;
        }

        // ---------------- 통로 (이름 있는 파이프) ----------------
        readonly CancellationTokenSource stop = new CancellationTokenSource();
        volatile string lastError;

        public void Start()
        {
            // 둘이 기다림: 한쪽이 손님을 막 받은 순간에 온 다른 손님도 바로 붙게
            for (int i = 0; i < 2; i++) Run("주문 통로", Listen);
        }

        void Listen()
        {
            while (!stopping)
            {
                NamedPipeServerStream s;
                try
                {
                    int now;
                    lock (gate) now = guests.Count;
                    if (now >= MaxGuests) { Thread.Sleep(200); continue; }
                    s = new NamedPipeServerStream(PipeName, PipeDirection.InOut, NamedPipeServerStream.MaxAllowedServerInstances,
                                                  PipeTransmissionMode.Byte, PipeOptions.Asynchronous, 65536, 65536, OnlyMe());
                }
                catch (Exception ex)
                {
                    if (ex.Message != lastError) Log.Write("주문 통로를 만들지 못했어요 (5초마다 다시 해 볼게요): " + ex.Message);   // 같은 오류는 한 번만 적음
                    lastError = ex.Message;
                    Thread.Sleep(5000);
                    continue;
                }
                try
                {
                    s.WaitForConnectionAsync(stop.Token).Wait();
                    if (stopping) s.Dispose(); else Attach(s, s.WaitForPipeDrain);
                }
                catch (Exception) { try { s.Dispose(); } catch (Exception) { } }   // 끝나는 중이거나, 붙자마자 끊은 상대 → 다음 손님을 기다림
            }
        }

        // 이 PC 의 이 사용자만 (다른 사용자·네트워크로 온 연결은 안 됨)
        static PipeSecurity OnlyMe()
        {
            PipeSecurity sec = new PipeSecurity();
            using (WindowsIdentity me = WindowsIdentity.GetCurrent())
                sec.AddAccessRule(new PipeAccessRule(me.User, PipeAccessRights.FullControl, AccessControlType.Allow));
            sec.AddAccessRule(new PipeAccessRule(new SecurityIdentifier(WellKnownSidType.NetworkSid, null), PipeAccessRights.FullControl, AccessControlType.Deny));
            return sec;
        }

        public void Stop()
        {
            stopping = true;
            try { stop.Cancel(); } catch (Exception) { }
            Guest[] all;
            lock (gate) all = guests.ToArray();
            foreach (Guest g in all) g.Close();
        }
    }
}
