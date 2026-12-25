// 6.11.0: 설정 값 ↔ JSON (모아 안의 설정 화면). 설정 창 '화면 설정'·'일반' 탭의 값, 6.12.0부터 전환 효과도
//  꾸미기처럼 여기 없는 값은 읽어 온 설정에 있던 그대로 남음. 저장은 설정 창과 같은 AppController.SaveSettings 로
using System;
using System.Collections.Generic;
using System.Text.RegularExpressions;

namespace WallpaperChanger
{
    public static class SettingsJson
    {
        // ---------------- 설정 → JSON ----------------
        public static Dictionary<string, object> Of(AppConfig c)
        {
            Dictionary<string, object> d = new Dictionary<string, object>();
            d["interval"] = c.IntervalSeconds;
            d["sameForAll"] = c.SameForAll;
            d["align"] = c.AlignToClock;
            d["bangju"] = c.UseBangju;
            d["autoStart"] = c.AutoStart;
            d["resume"] = c.ResumeOnStart;
            d["resumeHold"] = c.ResumeHold;
            d["gpu"] = c.UseGpu;
            d["gpuVideo"] = c.UseGpuVideo;
            d["gameOne"] = c.GameOneMonitor;
            d["flow"] = c.Flow;   // 6.12.0
            List<object> l = new List<object>();
            foreach (MonitorSetting m in c.Monitors) l.Add(Of(m));
            d["monitors"] = l;
            return d;
        }

        static Dictionary<string, object> Of(MonitorSetting m)
        {
            Dictionary<string, object> d = new Dictionary<string, object>();
            d["id"] = m.Id; d["index"] = m.Index; d["name"] = m.Name;
            d["width"] = m.Width; d["height"] = m.Height; d["x"] = m.X; d["y"] = m.Y;
            d["source"] = m.Source; d["folder"] = m.Folder; d["url"] = m.Url;
            d["orientation"] = m.Orientation; d["order"] = m.Order; d["layout"] = m.Layout;
            d["tileCount"] = m.TileCount; d["tileGap"] = m.TileGap;
            d["fit"] = m.Fit; d["focus"] = m.Focus; d["background"] = m.Background;
            d["animate"] = m.AnimateGif; d["sound"] = m.VideoSound;
            d["ownInterval"] = m.OwnInterval;
            // 6.12.0: 전환 효과
            d["fx"] = m.Transition; d["fxDir"] = m.Direction; d["fxMs"] = m.TransitionMs;
            d["fxList"] = m.Playlist; d["fxOrder"] = m.PlaylistOrder; d["tileFx"] = m.TileFx;
            return d;
        }

        // 6.12.0: 고를 수 있는 전환 효과와 방향 (이름·설명은 설정 창과 같은 것). 모아가 목록을 따로 갖지 않게 여기서 다 줌
        public static Dictionary<string, object> Effects()
        {
            List<object> list = new List<object>(), groups = new List<object>();
            for (int i = 0; i < TransitionFx.Values.Length; i++)
            {
                string v = TransitionFx.Values[i];
                Dictionary<string, object> e = new Dictionary<string, object>();
                e["id"] = v; e["name"] = TransitionFx.Labels[i]; e["group"] = TransitionFx.Group(v);
                List<object> dirs = new List<object>();
                if (v != "None" && TransitionFx.UsesDirection(v))
                {
                    string[] values, labels;
                    TransitionFx.DirMenu(v, out values, out labels);
                    for (int k = 0; k < values.Length; k++)
                    {
                        string[] text = labels[k].Split('|');
                        dirs.Add(Item(values[k], text[0], text.Length > 1 ? text[1] : ""));
                    }
                }
                e["dirs"] = dirs;
                list.Add(e);
            }
            for (int i = 0; i < TransitionFx.Groups.Length; i++) groups.Add(Item(TransitionFx.Groups[i], TransitionFx.GroupLabels[i], TransitionFx.GroupHints[i]));
            Dictionary<string, object> d = new Dictionary<string, object>();
            d["list"] = list;
            d["groups"] = groups;
            d["flows"] = Items(SettingsForm.FlowValues, SettingsForm.FlowLabels);
            d["tiles"] = Items(SettingsForm.TileFxValues, SettingsForm.TileFxLabels);
            return d;
        }

        static Dictionary<string, object> Item(string id, string name, string note)
        {
            Dictionary<string, object> d = new Dictionary<string, object>();
            d["id"] = id; d["name"] = name;
            if (note.Length > 0) d["note"] = note;
            return d;
        }

        static List<object> Items(string[] ids, string[] names)
        {
            List<object> l = new List<object>();
            for (int i = 0; i < ids.Length; i++) l.Add(Item(ids[i], names[i], ""));
            return l;
        }

        // ---------------- JSON → 설정 (적힌 것만 바꿈. 모양이 틀리면 아무것도 저장하지 않게 오류) ----------------
        // baseId: '모든 모니터에 같은 설정'일 때 기준이 되는 모니터 (화면에서 고치던 것)
        public static void Read(AppConfig c, Dictionary<string, object> d, string baseId)
        {
            c.IntervalSeconds = Num(d, "interval", c.IntervalSeconds, StoredConfig.MinInterval, StoredConfig.MaxInterval);
            c.SameForAll = Yes(d, "sameForAll", c.SameForAll);
            c.AlignToClock = Yes(d, "align", c.AlignToClock);
            c.UseBangju = Yes(d, "bangju", c.UseBangju);
            c.AutoStart = Yes(d, "autoStart", c.AutoStart);
            c.ResumeOnStart = Yes(d, "resume", c.ResumeOnStart);
            c.ResumeHold = Yes(d, "resumeHold", c.ResumeHold);
            c.UseGpu = Yes(d, "gpu", c.UseGpu);
            c.UseGpuVideo = Yes(d, "gpuVideo", c.UseGpuVideo);
            c.GameOneMonitor = Yes(d, "gameOne", c.GameOneMonitor);
            c.Flow = One(d, "flow", c.Flow, SettingsForm.FlowValues);
            object v;
            if (d.TryGetValue("monitors", out v) && v != null)
            {
                List<object> l = v as List<object>;
                if (l == null) throw Bad("monitors");
                foreach (object o in l)
                {
                    Dictionary<string, object> md = o as Dictionary<string, object>;
                    if (md == null) throw Bad("monitors");
                    string id = Text(md, "id", "");
                    MonitorSetting m = c.Monitors.Find(x => string.Equals(x.Id, id, StringComparison.OrdinalIgnoreCase));
                    if (m == null) throw new OrderError("busy", "그사이 연결된 모니터가 바뀌었어요. 설정을 다시 읽은 뒤에 고쳐 주세요.", "changed");
                    Read(m, md);
                }
            }
            if (!c.SameForAll || c.Monitors.Count < 2) return;
            // 설정 창(SyncShared)과 같게: 고치던 모니터의 설정을 나머지에도 (전환 효과·꾸미기까지)
            MonitorSetting from = c.Monitors.Find(x => string.Equals(x.Id, baseId ?? "", StringComparison.OrdinalIgnoreCase)) ?? c.Monitors[0];
            foreach (MonitorSetting m in c.Monitors) if (m != from) m.CopySettingsFrom(from);
        }

        public static void Read(MonitorSetting m, Dictionary<string, object> d)
        {
            m.Source = One(d, "source", m.Source, "Folder", "Url");
            m.Folder = Text(d, "folder", m.Folder);
            m.Url = Text(d, "url", m.Url);
            m.Orientation = One(d, "orientation", m.Orientation, "Auto", "Any", "Landscape", "Portrait");
            m.Order = One(d, "order", m.Order, "Random", "Sequential");
            m.Layout = One(d, "layout", m.Layout, "Single", "Mix", "Always");
            m.TileCount = Num(d, "tileCount", m.TileCount, 0, 5);
            if (m.TileCount == 1) throw Bad("tileCount");
            m.TileGap = Num(d, "tileGap", m.TileGap, 0, 200);
            m.Fit = One(d, "fit", m.Fit, "Crop", "Fit");
            m.Focus = Text(d, "focus", m.Focus);
            double x, y;
            if (!FocusParser.TryParse(m.Focus, out x, out y)) throw Bad("focus");
            m.Background = Text(d, "background", m.Background);
            if (m.Background != "Blur" && !Regex.IsMatch(m.Background, "^#[0-9A-Fa-f]{6}$")) throw Bad("background");
            m.AnimateGif = Yes(d, "animate", m.AnimateGif);
            m.VideoSound = Yes(d, "sound", m.VideoSound);
            int own = Num(d, "ownInterval", m.OwnInterval, 0, StoredConfig.MaxInterval);
            if (own > 0 && own < StoredConfig.MinInterval) throw Bad("ownInterval");
            m.OwnInterval = own;
            ReadEffect(m, d);
        }

        // 6.12.0: 전환 효과
        static void ReadEffect(MonitorSetting m, Dictionary<string, object> d)
        {
            m.Transition = One(d, "fx", m.Transition, TransitionFx.Values);
            string dir = Text(d, "fxDir", m.Direction);
            if (dir != m.Direction && Array.IndexOf(TransitionFx.AllDirs, dir) < 0 && !LumaMasks.List().Exists(x => x.Key == dir)) throw Bad("fxDir");
            m.Direction = dir;
            if (Has(d, "fx") || Has(d, "fxDir"))
            {
                // 설정 창과 같게: 이 효과에 없는 방향이면 자동
                string[] values, labels;
                TransitionFx.DirMenu(m.Transition, out values, out labels);
                if (Array.IndexOf(values, m.Direction) < 0) m.Direction = "Auto";
            }
            m.TransitionMs = Num(d, "fxMs", m.TransitionMs, 200, 5000);
            if (Has(d, "fxList"))
            {
                m.Playlist = Text(d, "fxList", "");
                foreach (string part in m.Playlist.Split(new char[] { ',' }, StringSplitOptions.RemoveEmptyEntries))
                    if (Array.IndexOf(TransitionFx.Playable, part) < 0) throw Bad("fxList");
            }
            m.PlaylistOrder = One(d, "fxOrder", m.PlaylistOrder, "Shuffle", "Sequential");
            m.TileFx = One(d, "tileFx", m.TileFx, SettingsForm.TileFxValues);
        }

        static bool Has(Dictionary<string, object> d, string key) { object v; return d.TryGetValue(key, out v) && v != null; }

        // ---------------- 값 하나 ----------------
        static OrderError Bad(string key) { return new OrderError("bad_args", "설정 값이 잘못됐어요: " + key); }

        public static string Text(Dictionary<string, object> d, string key, string now)
        {
            object v;
            if (!d.TryGetValue(key, out v) || v == null) return now;
            string s = v as string;
            if (s == null || s.Length > 2000 || s.IndexOfAny(new char[] { '\r', '\n', '\0' }) >= 0) throw Bad(key);   // 줄이 바뀌면 설정 파일이 깨짐
            return s;
        }

        static string One(Dictionary<string, object> d, string key, string now, params string[] allowed)
        {
            string s = Text(d, key, now);
            if (Array.IndexOf(allowed, s) < 0) throw Bad(key);
            return s;
        }

        public static bool Yes(Dictionary<string, object> d, string key, bool now)
        {
            object v;
            if (!d.TryGetValue(key, out v) || v == null) return now;
            if (!(v is bool)) throw Bad(key);
            return (bool)v;
        }

        public static int Num(Dictionary<string, object> d, string key, int now, int min, int max)
        {
            object v;
            if (!d.TryGetValue(key, out v) || v == null) return now;
            if (!(v is double) || (double)v != Math.Floor((double)v) || (double)v < min || (double)v > max) throw Bad(key);
            return (int)(double)v;
        }
    }
}
