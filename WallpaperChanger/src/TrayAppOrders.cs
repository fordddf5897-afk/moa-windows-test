// 6.10.0: 다른 프로그램(모아 등)이 하는 주문과, 다른 프로그램이 건 멈춤 (말을 주고받는 일은 OrderDesk.cs)
using System;
using System.Collections.Generic;
using System.Windows.Forms;

namespace WallpaperChanger
{
    public partial class TrayApp
    {
        public readonly OrderDesk Desk = new OrderDesk();
        public static double GoneLimitSec = 30;   // 연결이 끊긴 프로그램이 건 멈춤을 푸는 때 (시간을 정한 것은 그 시간까지)
        const int MaxOrderMinutes = 7 * 24 * 60;

        // 메뉴 등록. hello 의 메뉴판이 여기서 저절로 나오므로 이름·제목은 여기만 고치면 됨
        void SetupOrders()
        {
            Desk.OnScreen = delegate (Func<string> f) { return (string)invoker.Invoke(f); };
            Desk.OldCommand = CommandFromOtherThread;
            Desk.WindowOpen = delegate { return (ActiveSettings != null && !ActiveSettings.IsDisposed) || (player != null && !player.IsDisposed && player.Visible); };

            Desk.Add("ping", "살아 있는지 확인", delegate { return Said("pong"); });
            Desk.Add("wallpaper.status", "지금 상태 보기", delegate { return Status(); });
            Desk.Add("wallpaper.next", "다음 화면으로", delegate (OrderDesk.Guest who, Dictionary<string, object> args) { return Turn(args, false); });
            Desk.Add("wallpaper.prev", "앞 화면으로", delegate (OrderDesk.Guest who, Dictionary<string, object> args) { return Turn(args, true); });
            Desk.Add("wallpaper.pause", "사진 바꾸기만 멈춤", delegate (OrderDesk.Guest who, Dictionary<string, object> args) { return Hold(who, args, false); });
            Desk.Add("wallpaper.dnd", "방해 금지 (움직임까지 멈춤)", delegate (OrderDesk.Guest who, Dictionary<string, object> args) { return Hold(who, args, true); });
            Desk.Add("wallpaper.resume", "자기가 멈춘 것 풀기", Release);
            Desk.Add("photo.favorite", "지금 사진 즐겨찾기", Favorite);
            Desk.Add("photo.hide", "지금 사진 다시 안 보기", Hide);
            Desk.Add("profile.list", "프로필 목록", delegate
            {
                Dictionary<string, object> d = new Dictionary<string, object>();
                d["profiles"] = Profiles.List(); d["current"] = profile;
                return d;
            });
            Desk.Add("profile.apply", "프로필 바꾸기", UseProfile);
            // 답을 먼저 보내고 엶 (설정 창은 닫을 때까지 돌아오지 않음, 6.9.9 의 'open' 과 같음)
            Desk.Add("window.settings", "설정 창 열기", delegate { invoker.BeginInvoke((MethodInvoker)OpenSettings); return Said("설정 창"); });
            Desk.Add("window.player", "플레이어 열기", delegate { invoker.BeginInvoke((MethodInvoker)ShowPlayer); return Said("플레이어"); });
            SetupSettingsOrders();   // 6.11.0 (TrayAppSettings.cs)
        }

        static Dictionary<string, object> Said(string message)
        {
            Dictionary<string, object> d = new Dictionary<string, object>();
            d["message"] = message;
            return d;
        }

        // ---------------- 주문에 적힌 것 읽기 ----------------
        // monitor: 번호(1부터) 또는 상태의 monitors[].id. 안 적었으면 0 (모든 모니터). 모르는 모니터면 안 된다고 답함
        int MonitorIn(Dictionary<string, object> args)
        {
            object v;
            if (!args.TryGetValue("monitor", out v) || v == null) return 0;
            if (v is string)
            {
                int n = NumberOf((string)v);
                if (n == 0) throw new OrderError("not_found", "그 모니터가 지금 없어요");
                return n;
            }
            if (!(v is double) || (double)v != Math.Floor((double)v) || (double)v < 1 || (double)v > 1000) throw new OrderError("bad_args", "모니터는 1부터 세는 번호나 id 로 알려 주세요");
            int mon = (int)(double)v;
            if (IdOf(mon) == null) throw new OrderError("not_found", mon + "번 모니터가 없어요");
            return mon;
        }

        int OneMonitorIn(Dictionary<string, object> args)
        {
            int mon = MonitorIn(args);
            if (mon == 0) throw new OrderError("bad_args", "어느 모니터인지(monitor) 알려 주세요");
            return mon;
        }

        // minutes: 1분 ~ 7일. 안 적었으면 0 (풀 때까지)
        static int MinutesIn(Dictionary<string, object> args)
        {
            object v;
            if (!args.TryGetValue("minutes", out v) || v == null) return 0;
            if (!(v is double) || (double)v != Math.Floor((double)v) || (double)v < 1 || (double)v > MaxOrderMinutes)
                throw new OrderError("bad_args", "멈출 시간은 1분부터 7일(" + MaxOrderMinutes + "분)까지 분으로 알려 주세요");
            return (int)(double)v;
        }

        // ---------------- 주문 ----------------
        object Turn(Dictionary<string, object> args, bool back)
        {
            int mon = MonitorIn(args);
            if (busy) throw new OrderError("busy", "지금 바꾸는 중이에요.");
            if (back) DoPrev(mon);
            else if (mon > 0) DoMonitor(mon);
            else DoNext();
            return Said((back ? "앞 화면으로" : "다음 화면으로") + (mon > 0 ? " (" + mon + "번 모니터)" : ""));
        }

        object Hold(OrderDesk.Guest who, Dictionary<string, object> args, bool dndMode)
        {
            if (who.Client.Length == 0) throw new OrderError("bad_args", "hello 로 어느 프로그램인지 먼저 알려 주세요");   // 누가 걸었는지 알아야 그것만 풀 수 있음
            int mon = MonitorIn(args), minutes = MinutesIn(args);
            MonitorHold.Set(mon > 0 ? IdOf(mon) : MonitorHold.All, minutes, dndMode, who.Client);
            WriteLog(OrderDesk.NameOf(who.Client) + ": " + (mon > 0 ? mon + "번 모니터만 " : "") + (dndMode ? "방해 금지" : "사진 바꾸기 멈춤") + " " + (minutes > 0 ? MinutesText(minutes) : "(풀 때까지)"));
            if (mon == 0) HoldStarted(); else { UpdateText(); WriteStatusSoon(); }
            return HoldReply();
        }

        // monitor 를 안 적으면 그 프로그램이 건 것 전부. 사용자나 다른 프로그램이 건 것은 그대로
        object Release(OrderDesk.Guest who, Dictionary<string, object> args)
        {
            if (who.Client.Length == 0) throw new OrderError("bad_args", "hello 로 어느 프로그램인지 먼저 알려 주세요");
            int mon = MonitorIn(args);
            bool was = paused;
            bool any = MonitorHold.ClearOwner(who.Client, mon > 0 ? IdOf(mon) : null, false).Length > 0;
            if (any)
            {
                WriteLog(OrderDesk.NameOf(who.Client) + ": " + (mon > 0 ? mon + "번 모니터 " : "") + "다시 시작" + StillHeld(mon > 0 ? Holding ?? MonitorHold.Of(IdOf(mon)) : Holding));
                HoldEnded(was);
            }
            Dictionary<string, object> d = HoldReply();
            d["released"] = any;
            return d;
        }

        // 지금 멈춤 상태 (멈춤·풀기 주문의 답)
        Dictionary<string, object> HoldReply()
        {
            MonitorHold.Entry now = Holding;
            Dictionary<string, object> d = new Dictionary<string, object>();
            d["paused"] = now != null;
            d["dnd"] = now != null && now.Dnd;
            d["holds"] = HoldList();
            return d;
        }

        // 누가 무엇을 멈췄는지: by = "user"(사용자) 또는 이름표, monitor = 지금 번호 (모든 모니터면 null, 꺼진 모니터면 0)
        List<object> HoldList()
        {
            List<MonitorHold.Entry> l = new List<MonitorHold.Entry>(MonitorHold.List());
            if (pauseUntil != null) l.Insert(0, new MonitorHold.Entry { Id = MonitorHold.All, Owner = MonitorHold.Me, Until = pauseUntil.Value, Dnd = dnd });
            List<object> r = new List<object>();
            foreach (MonitorHold.Entry e in l)
            {
                Dictionary<string, object> d = new Dictionary<string, object>();
                d["by"] = e.Owner == MonitorHold.Me ? "user" : e.Owner;
                d["monitor"] = e.Id == MonitorHold.All ? null : (object)NumberOf(e.Id);
                d["id"] = e.Id == MonitorHold.All ? null : e.Id;
                d["kind"] = e.Dnd ? "dnd" : "pause";
                d["until"] = e.Until == DateTime.MaxValue ? null : e.Until.ToString("yyyy-MM-dd'T'HH:mm:ss");
                r.Add(d);
            }
            return r;
        }

        object Favorite(OrderDesk.Guest who, Dictionary<string, object> args)
        {
            object v;
            bool on = true;
            if (args.TryGetValue("on", out v) && v != null) { if (!(v is bool)) throw new OrderError("bad_args", "on 은 true 나 false 로 알려 주세요"); on = (bool)v; }
            string[] photos = PhotosIn(args);
            if (!MarkFavorite(photos, on)) throw new OrderError("failed", "목록 파일을 저장하지 못했어요. 잠시 뒤에 다시 해 주세요.");
            WriteLog((who.Client.Length > 0 ? OrderDesk.NameOf(who.Client) + ": " : "") + (on ? "즐겨찾기: " : "즐겨찾기 해제: ") + string.Join(", ", photos));
            return PhotosReply(on ? "즐겨찾기" : "즐겨찾기 해제", photos);
        }

        object Hide(OrderDesk.Guest who, Dictionary<string, object> args)
        {
            string[] photos = PhotosIn(args);
            if (!MarkHidden(photos, OneMonitorIn(args))) throw new OrderError("failed", "목록 파일을 저장하지 못했어요. 잠시 뒤에 다시 해 주세요.");
            return PhotosReply("다시 안 보기", photos);
        }

        string[] PhotosIn(Dictionary<string, object> args)
        {
            int mon = OneMonitorIn(args);
            string[] photos = PhotosOn(mon);
            if (photos.Length == 0) throw new OrderError("not_found", mon + "번 모니터에 지금 나오는 사진이 없어요");
            return photos;
        }

        static Dictionary<string, object> PhotosReply(string message, string[] photos)
        {
            Dictionary<string, object> d = Said(message);
            d["photos"] = photos;
            return d;
        }

        object UseProfile(OrderDesk.Guest who, Dictionary<string, object> args)
        {
            object v;
            string name = args.TryGetValue("name", out v) ? v as string : null;
            if (string.IsNullOrEmpty(name)) throw new OrderError("bad_args", "프로필 이름(name)을 알려 주세요");
            if (!Profiles.Exists(name)) throw new OrderError("not_found", "'" + name + "' 프로필이 없어요");
            if (ActiveSettings != null && !ActiveSettings.IsDisposed) throw new OrderError("busy", "설정 창을 닫은 뒤에 프로필을 바꿀 수 있어요.", "settings_open");
            if (!ApplyProfile(name)) throw new OrderError("failed", "프로필을 바꾸지 못했어요");
            return Said("프로필 바꿈: " + profile);
        }

        // ---------------- 다른 프로그램이 건 멈춤이 끝날 때 ----------------
        // 사용자가 푼 때(Resume)처럼 시간표를 다시 시작. 아직 누가 멈춰 두었으면 그대로
        void HoldEnded(bool was)
        {
            Quiet.Hold = quiet;
            if (was && !paused) Reschedule(); else UpdateText();
            WriteStatusSoon();
        }

        // 기록에 붙이는 말: 풀었는데 남아 있는 멈춤이 있을 때
        static string StillHeld(MonitorHold.Entry left)
        {
            if (left == null) return "";
            return " (" + OrderDesk.WithGa(left.Owner == MonitorHold.Me ? "사용자" : OrderDesk.NameOf(left.Owner)) + " 멈춘 것은 그대로)";
        }

        // 5초마다: 연결이 끊긴 지 30초 넘은 프로그램이 시간을 안 정하고 건 것을 풂 (모아가 오류로 꺼져도 바탕화면이 계속 멈춰 있지 않게)
        void ReleaseGone()
        {
            List<string> checkedNames = new List<string>();
            foreach (MonitorHold.Entry e in MonitorHold.List())
            {
                if (e.Owner == MonitorHold.Me || e.Until != DateTime.MaxValue || checkedNames.Contains(e.Owner)) continue;
                checkedNames.Add(e.Owner);
                if (Desk.GoneSeconds(e.Owner) < GoneLimitSec) continue;
                bool was = paused;
                MonitorHold.ClearOwner(e.Owner, null, true);
                WriteLog(OrderDesk.NameOf(e.Owner) + " 연결이 끊겨서 다시 시작" + StillHeld(Holding));
                HoldEnded(was);
            }
        }

        // 5초마다: 시간이 다 된 멈춤 (모니터 하나에 건 것, 다른 프로그램이 건 것)
        void ExpireHolds()
        {
            bool was = paused;
            MonitorHold.Entry[] over = MonitorHold.Expire();
            if (over.Length == 0) return;
            foreach (MonitorHold.Entry e in over)
            {
                bool all = e.Id == MonitorHold.All;
                WriteLog((e.Owner == MonitorHold.Me ? "" : OrderDesk.NameOf(e.Owner) + ": ") + (all ? "" : NameOf(e.Id) + " ") + "멈춤 시간이 끝나 다시 시작" + StillHeld(all ? Holding : Holding ?? MonitorHold.Of(e.Id)));
            }
            HoldEnded(was);
        }
    }
}
