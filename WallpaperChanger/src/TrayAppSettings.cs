// 6.11.0: 모아 안의 설정 화면이 하는 주문 — 설정·프로필·예약을 읽고 저장하기, 미리보기 그림
//  · 저장은 설정 창의 [저장]과 같은 코드 (AppController.SaveSettings), 프로필은 설정 창과 같은 Profiles 의 일
//  · 설정 창이 열려 있으면 바꾸지 않음 (창의 저장 안 한 값과 섞이거나, 창이 나중에 덮어쓰지 않게)
//  · rev = 읽었을 때의 설정 파일 지문. 저장할 때 다르면 그사이 다른 곳에서 바뀐 것이라 저장하지 않음
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Security.Cryptography;
using System.Text;

namespace WallpaperChanger
{
    public partial class TrayApp
    {
        void SetupSettingsOrders()
        {
            Desk.Add("settings.get", "설정 읽기", delegate { return SettingsNow(); });
            Desk.AddChange("settings.save", "설정 저장", SaveSettingsOrder);
            Desk.AddApart("settings.preview", "설정 미리보기 그림", PreviewOrder);
            Desk.AddApart("effect.preview", "전환 효과 미리보기", EffectOrder);   // 6.12.0
            Desk.AddChange("picture.add", "흑백 그림 전환에 쓸 그림 넣기", AddPicturesOrder);
            Desk.AddApart("settings.probe", "사진 인터넷 주소 확인", ProbeOrder);
            Desk.AddChange("profile.save", "지금 설정을 프로필로 저장", SaveProfileOrder);
            Desk.AddChange("profile.rename", "프로필 이름 바꾸기", RenameProfileOrder);
            Desk.AddChange("profile.delete", "프로필 지우기 ('지운 것' 폴더로)", DeleteProfileOrder);
            Desk.AddChange("plan.save", "프로필 예약 저장", SavePlanOrder);
            Desk.AddChange("hidden.clear", "다시 안 보기 목록 비우기", ClearHiddenOrder);
            Desk.Add("file.open", "목록·기록·폴더 열기", OpenFileOrder);
        }

        static string RevOf(string path)
        {
            try
            {
                if (!File.Exists(path)) return "none";
                byte[] data;
                lock (SafeFile.Gate)
                    using (FileStream f = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
                    using (MemoryStream m = new MemoryStream()) { f.CopyTo(m); data = m.ToArray(); }
                using (SHA1 sha = SHA1.Create()) return BitConverter.ToString(sha.ComputeHash(data), 0, 8).Replace("-", "").ToLowerInvariant();
            }
            catch (Exception ex) { throw new OrderError("failed", "설정 파일을 읽지 못했어요. 잠시 뒤에 다시 해 주세요. (" + ex.Message + ")"); }
        }

        void SameRev(Dictionary<string, object> args, string path)
        {
            string rev = SettingsJson.Text(args, "rev", "");
            if (rev.Length == 0) throw new OrderError("bad_args", "언제 읽은 설정인지(rev) 알려 주세요");
            if (rev != RevOf(path)) throw new OrderError("busy", "그사이 다른 곳에서 설정이 바뀌었어요. 다시 읽은 뒤에 고쳐 주세요.", "changed");
        }

        bool SettingsOpen { get { return ActiveSettings != null && !ActiveSettings.IsDisposed; } }

        void NotWhileOpen()
        {
            if (SettingsOpen) throw new OrderError("busy", "바탕화면 변경기의 설정 창이 열려 있어요. 그 창을 닫은 뒤에 해 주세요.", "settings_open");
        }

        static string By(OrderDesk.Guest who) { return who != null && who.Client.Length > 0 ? OrderDesk.NameOf(who.Client) + ": " : ""; }

        // ---------------- 설정 ----------------
        Dictionary<string, object> SettingsNow()
        {
            if (ConfigHandler == null) throw new OrderError("failed", "아직 준비 중이에요. 잠시 뒤에 다시 해 주세요.");
            Dictionary<string, object> d = new Dictionary<string, object>();
            d["rev"] = RevOf(AppInfo.SettingsPath);
            d["open"] = SettingsOpen;
            d["settings"] = SettingsJson.Of(ConfigHandler());
            d["video"] = Media.Video != null;
            d["effects"] = SettingsJson.Effects();   // 6.12.0: 이것이 있으면 모아에서 전환 효과도 고칠 수 있음
            d["favorites"] = PhotoPrefs.Favorites.Count;
            d["hidden"] = PhotoPrefs.Hidden.Count;
            List<object> l = new List<object>();
            string now = Engine.GetText("Profile");
            foreach (string name in Profiles.List())
            {
                Dictionary<string, object> p = new Dictionary<string, object>();
                p["name"] = name; p["interval"] = Profiles.IntervalOf(name); p["saved"] = Profiles.SavedAt(name);
                p["current"] = name == now; p["plans"] = Profiles.PlansOf(name);
                l.Add(p);
            }
            d["profiles"] = l;
            d["plan"] = PlanNow();
            return d;
        }

        object SaveSettingsOrder(OrderDesk.Guest who, Dictionary<string, object> args)
        {
            NotWhileOpen();
            object v;
            Dictionary<string, object> want = args.TryGetValue("settings", out v) ? v as Dictionary<string, object> : null;
            if (want == null) throw new OrderError("bad_args", "저장할 설정(settings)을 알려 주세요");
            bool now = SettingsJson.Yes(args, "now", false);
            SameRev(args, AppInfo.SettingsPath);
            AppConfig c = ConfigHandler();
            if (c.Monitors.Count == 0) throw new OrderError("busy", "지금은 모니터를 알아볼 수 없어요. 잠시 뒤에 다시 해 주세요.");
            SettingsJson.Read(c, want, SettingsJson.Text(args, "base", ""));
            WriteLog(By(who) + "설정 저장" + (now ? " (바로 바꾸기)" : ""));
            string note = SaveConfigHandler(c);
            if (now) NextNow();
            Dictionary<string, object> d = SettingsNow();
            d["note"] = note;
            return d;
        }

        // 화면 스레드 밖 (AddApart)
        object PreviewOrder(OrderDesk.Guest who, Dictionary<string, object> args)
        {
            return SettingsForm.Shot(LookOf(args), SettingsJson.Num(args, "seed", 1, 0, int.MaxValue), SettingsJson.Num(args, "size", 480, 100, 1000));
        }

        object EffectOrder(OrderDesk.Guest who, Dictionary<string, object> args)
        {
            MonitorSetting m = LookOf(args);
            if (m.Transition == "None") throw new OrderError("bad_args", "미리 볼 전환 효과를 선택해 주세요.");
            return SettingsForm.EffectShot(m, SettingsJson.Num(args, "seed", 1, 0, int.MaxValue), SettingsJson.Num(args, "size", 480, 100, 640), SettingsJson.Num(args, "index", -1, -1, 1000));
        }

        static MonitorSetting LookOf(Dictionary<string, object> args)
        {
            object v;
            Dictionary<string, object> md = args.TryGetValue("monitor", out v) ? v as Dictionary<string, object> : null;
            if (md == null) throw new OrderError("bad_args", "미리 볼 모니터 설정(monitor)을 알려 주세요");
            MonitorSetting m = MonitorSetting.CreateDefault();
            m.Width = SettingsJson.Num(md, "width", 1920, 100, 20000);
            m.Height = SettingsJson.Num(md, "height", 1080, 100, 20000);
            SettingsJson.Read(m, md);
            m.Normalize();
            return m;
        }

        // 6.12.0: 흑백 그림 전환에 쓸 그림 (설정 창의 '+ 흑백 그림 넣기...'와 같음). 원본은 그대로, 흑백으로 바꾼 사본을 '전환 그림' 폴더에
        object AddPicturesOrder(OrderDesk.Guest who, Dictionary<string, object> args)
        {
            object v;
            List<object> files = args.TryGetValue("files", out v) ? v as List<object> : null;
            if (files == null || files.Count == 0 || files.Count > 30) throw new OrderError("bad_args", "넣을 그림(files)을 30장까지 알려 주세요");
            List<string> done = new List<string>(), bad = new List<string>();
            foreach (object o in files)
            {
                string src = o as string, why = "", name = null;
                if (src == null || !LumaMasks.IsImage(src)) why = "png·jpg·bmp 그림이 아니에요";
                else if (!File.Exists(src)) why = "파일이 없어요";
                else name = LumaMasks.Import(src, out why);
                if (name != null) done.Add(name); else bad.Add((src == null ? "?" : Path.GetFileName(src)) + " (" + why + ")");
            }
            if (done.Count > 0) WriteLog(By(who) + "전환 그림 " + done.Count + "장을 넣었어요: " + string.Join(", ", done.ToArray()));
            if (done.Count == 0) throw new OrderError("failed", "넣지 못했어요: " + string.Join(", ", bad.ToArray()));
            Dictionary<string, object> d = SettingsNow();
            d["note"] = bad.Count > 0 ? "넣지 못한 그림: " + string.Join(", ", bad.ToArray()) : "";
            return d;
        }

        object ProbeOrder(OrderDesk.Guest who, Dictionary<string, object> args)
        {
            string url = SettingsJson.Text(args, "url", "").Trim();
            if (!WebSource.IsWebUrl(url)) throw new OrderError("bad_args", "http:// 나 https:// 로 시작하는 주소를 넣어 주세요.");
            WebSource.ProbeResult r = WebSource.Probe(url, 6);
            Dictionary<string, object> d = Said(r.Message);
            d["ok"] = r.Ok;
            return d;
        }

        // ---------------- 프로필 ----------------
        static string NameIn(Dictionary<string, object> args, string key)
        {
            string n = Profiles.SafeName(SettingsJson.Text(args, key, ""));
            if (n.Length == 0) throw new OrderError("bad_args", "프로필 이름을 넣어 주세요.");
            return n;
        }

        static string OldName(Dictionary<string, object> args)
        {
            string n = SettingsJson.Text(args, "name", "");
            if (n.Length == 0 || !Profiles.Exists(n)) throw new OrderError("not_found", "'" + n + "' 프로필이 없어요");
            return n;
        }

        object SaveProfileOrder(OrderDesk.Guest who, Dictionary<string, object> args)
        {
            NotWhileOpen();
            string name = NameIn(args, "name"), err;
            bool over = SettingsJson.Yes(args, "over", false), there = Profiles.Exists(name);
            if (there && !over) throw new OrderError("failed", "'" + name + "' 프로필이 이미 있어요.", "exists");
            if (!Profiles.Keep(name, there, out err)) throw new OrderError("failed", "프로필을 저장하지 못했어요: " + err);
            RefreshProfile();
            return SettingsNow();
        }

        object RenameProfileOrder(OrderDesk.Guest who, Dictionary<string, object> args)
        {
            NotWhileOpen();
            string name = OldName(args), to = NameIn(args, "to"), err;
            if (to == name) return SettingsNow();
            if (Profiles.Exists(to) && !string.Equals(to, name, StringComparison.OrdinalIgnoreCase)) throw new OrderError("failed", "'" + to + "' 프로필이 이미 있어요.", "exists");
            int plans;
            if (!Profiles.Rename(name, to, out plans, out err)) throw new OrderError("failed", "이름을 바꾸지 못했어요: " + err);
            RefreshProfile();
            return SettingsNow();
        }

        object DeleteProfileOrder(OrderDesk.Guest who, Dictionary<string, object> args)
        {
            NotWhileOpen();
            string name = OldName(args), err;
            if (!Profiles.Discard(name, out err)) throw new OrderError("failed", "지우지 못했어요: " + err);
            RefreshProfile();
            return SettingsNow();
        }

        // ---------------- 프로필 예약 ----------------
        static Dictionary<string, object> PlanNow()
        {
            bool on, failed;
            string rev = RevOf(ProfileSchedule.FilePath);
            List<ProfileSchedule.Rule> rules = ProfileSchedule.Load(out on, out failed);
            Dictionary<string, object> d = new Dictionary<string, object>();
            d["rev"] = rev;
            d["failed"] = failed;                       // 파일을 못 읽음 → 저장하면 안 됨
            d["on"] = on || (rules.Count == 0 && !failed);   // 설정 창과 같게: 아직 없으면 켜 둔 것으로
            List<object> l = new List<object>();
            foreach (ProfileSchedule.Rule r in rules)
            {
                Dictionary<string, object> m = new Dictionary<string, object>();
                m["days"] = r.Days; m["minute"] = r.Minute; m["profile"] = r.Profile; m["on"] = r.On;
                l.Add(m);
            }
            d["rules"] = l;
            DateTime at;
            ProfileSchedule.Rule next = ProfileSchedule.Next(rules, DateTime.Now, out at);
            if (on && next != null)
            {
                d["next"] = at.ToString("yyyy-MM-dd'T'HH:mm:ss");
                d["nextProfile"] = next.Profile;
            }
            return d;
        }

        object SavePlanOrder(OrderDesk.Guest who, Dictionary<string, object> args)
        {
            NotWhileOpen();
            SameRev(args, ProfileSchedule.FilePath);
            bool was, failed;
            ProfileSchedule.Load(out was, out failed);
            if (failed) throw new OrderError("failed", "예약 파일을 읽지 못한 상태라 저장하지 않았어요. 잠시 뒤에 다시 해 주세요.");
            object v;
            List<object> l = args.TryGetValue("rules", out v) ? v as List<object> : null;
            if (l == null || l.Count > 200) throw new OrderError("bad_args", "예약 목록(rules)을 알려 주세요");
            List<ProfileSchedule.Rule> rules = new List<ProfileSchedule.Rule>();
            foreach (object o in l)
            {
                Dictionary<string, object> m = o as Dictionary<string, object>;
                if (m == null) throw new OrderError("bad_args", "예약 목록이 잘못됐어요");
                ProfileSchedule.Rule r = new ProfileSchedule.Rule();
                r.Days = SettingsJson.Num(m, "days", 0, 0, ProfileSchedule.Everyday);
                r.Minute = SettingsJson.Num(m, "minute", 0, 0, 1439);
                r.Profile = SettingsJson.Text(m, "profile", "").Trim();
                r.On = SettingsJson.Yes(m, "on", true);
                if (r.Days == 0) throw new OrderError("bad_args", "요일을 하나 이상 선택해 주세요.");
                if (r.Profile.Length == 0) throw new OrderError("bad_args", "프로필을 선택해 주세요.");
                rules.Add(r);
            }
            bool on = SettingsJson.Yes(args, "on", was);
            ProfileSchedule.Save(rules, on);
            WriteLog(By(who) + "프로필 예약 저장: " + (on ? "켬" : "끔") + ", " + rules.Count + "개");
            Desk.Changed("settings");
            return SettingsNow();
        }

        // ---------------- 그 밖에 (일반 탭의 버튼) ----------------
        object ClearHiddenOrder(OrderDesk.Guest who, Dictionary<string, object> args)
        {
            if (!PhotoPrefs.ClearHidden()) throw new OrderError("failed", "목록을 비우지 못했어요. 잠시 뒤에 다시 해 주세요.");
            WriteLog(By(who) + "다시 안 보기 목록을 비웠어요.");
            Desk.Changed("settings");
            return SettingsNow();
        }

        object OpenFileOrder(OrderDesk.Guest who, Dictionary<string, object> args)
        {
            string what = SettingsJson.Text(args, "what", ""), text = null, dir = null;
            switch (what)
            {
                case "favorites": text = PhotoPrefs.FavoritesPath; break;
                case "hidden": text = PhotoPrefs.HiddenPath; break;
                case "log": text = AppInfo.LogPath; break;
                case "dir": dir = AppInfo.Dir; break;
                case "profiles": dir = Profiles.Folder; break;
                case "pictures": LumaMasks.EnsureSamples(); dir = LumaMasks.Folder; break;   // 6.12.0
                default: throw new OrderError("bad_args", "무엇을 열지(what) 알려 주세요");
            }
            try
            {
                if (dir != null) { Directory.CreateDirectory(dir); Process.Start("explorer.exe", "\"" + dir + "\""); return Said("폴더 열기"); }
                if (!File.Exists(text)) { Directory.CreateDirectory(Path.GetDirectoryName(text)); File.WriteAllText(text, "", new UTF8Encoding(true)); }
                Process.Start("notepad.exe", "\"" + text + "\"");
                return Said("메모장으로 열기");
            }
            catch (Exception ex) { throw new OrderError("failed", "열지 못했어요: " + ex.Message); }
        }
    }
}
