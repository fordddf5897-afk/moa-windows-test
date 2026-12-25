// 6.7.9: 파일 정보 기억 (가로·세로, 영상이면 길이·회전)
//  - 프로그램을 다시 켤 때마다 처음 보는 파일처럼 하나하나 열어 보지 않도록 작은 파일(fileinfo.txt)에 적어 둠
//    (로그인 직후 첫 바꾸기에서 '섞기'가 몇 초씩 걸리던 까닭)
//  - 경로 + 수정 시각 + 파일 크기가 모두 같을 때만 씀. 파일이 바뀌면 다시 열어 확인
//  - 기억 파일이 깨졌거나(끝 표시 없음) 버전이 다르면 통째로 무시: 처음부터 다시 확인할 뿐
//  - 90일 동안 한 번도 안 쓴 항목은 저장할 때 지움
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Text;
using System.Threading;

namespace WallpaperChanger
{
    public static class FileFacts
    {
        // 파일 하나의 '지금 모습' (경로·수정 시각·크기)
        public sealed class Stamp
        {
            public readonly string Path;
            public readonly long Ticks, Length;
            public Stamp(string path, long ticks, long length) { Path = path; Ticks = ticks; Length = length; }
        }

        class Entry
        {
            public long Ticks, Length;
            public int W, H, Rot, Seen, Frames;   // Frames: GIF 장면 수 (6.9.3, 0 = 아직 모름)
            public double Sec;
        }

        const string Header = "# WallpaperChanger fileinfo 2", OldHeader = "# WallpaperChanger fileinfo 1";   // 2 = 장면 수 칸이 더 있음 (1 도 그대로 읽음)
        const string EndMark = "# end ";
        const int KeepDays = 90;
        const int SaveDelayMs = 5000;

        static readonly object gate = new object();
        static readonly object saveGate = new object();
        static Dictionary<string, Entry> map;   // 처음 쓸 때 파일에서 읽음
        static bool dirty, scheduled;
        static int added;
        static Timer saveTimer;

        public static string FilePath { get { return Path.Combine(AppInfo.Dir, "fileinfo.txt"); } }

        static int Today { get { return (int)(DateTime.UtcNow.Ticks / TimeSpan.TicksPerDay); } }

        public static Stamp StampOf(string path)
        {
            try
            {
                FileInfo fi = new FileInfo(path);
                if (!fi.Exists) return null;
                return new Stamp(path, fi.LastWriteTimeUtc.Ticks, fi.Length);
            }
            catch (Exception) { return null; }
        }

        public static bool TryGet(Stamp s, out int w, out int h, out double sec, out int rot)
        {
            w = h = rot = 0; sec = 0;
            if (s == null) return false;
            lock (gate)
            {
                Load();
                Entry e;
                if (!map.TryGetValue(s.Path, out e) || e.Ticks != s.Ticks || e.Length != s.Length) return false;
                w = e.W; h = e.H; sec = e.Sec; rot = e.Rot;
                int today = Today;
                if (e.Seen != today) { e.Seen = today; MarkDirty(); }
                return true;
            }
        }

        public static void Put(Stamp s, int w, int h, double sec, int rot)
        {
            if (s == null || w <= 0 || h <= 0 || double.IsNaN(sec) || double.IsInfinity(sec) || sec < 0) return;
            lock (gate)
            {
                Load();
                Entry e;
                if (map.TryGetValue(s.Path, out e) && e.Ticks == s.Ticks && e.Length == s.Length &&
                    e.W == w && e.H == h && e.Sec == sec && e.Rot == rot) return;
                int frames = e != null && e.Ticks == s.Ticks && e.Length == s.Length ? e.Frames : 0;   // 같은 파일이면 장면 수는 이어 감
                e = new Entry();
                e.Frames = frames;
                e.Ticks = s.Ticks; e.Length = s.Length; e.W = w; e.H = h; e.Sec = sec; e.Rot = rot; e.Seen = Today;
                map[s.Path] = e;
                added++;
                MarkDirty();
            }
        }

        // 6.9.3: GIF 장면 수 (전에는 바꿀 때마다 GIF 를 통째로 읽어서 셌음). w·h 는 GIF 화면 크기
        public static bool TryGetFrames(Stamp s, out int w, out int h, out int frames)
        {
            w = h = frames = 0;
            if (s == null) return false;
            lock (gate)
            {
                Load();
                Entry e;
                if (!map.TryGetValue(s.Path, out e) || e.Ticks != s.Ticks || e.Length != s.Length || e.Frames <= 0) return false;
                w = e.W; h = e.H; frames = e.Frames;
                int today = Today;
                if (e.Seen != today) { e.Seen = today; MarkDirty(); }
                return true;
            }
        }

        public static void PutFrames(Stamp s, int w, int h, int frames)
        {
            if (s == null || w <= 0 || h <= 0 || frames <= 0) return;
            Put(s, w, h, 0, 0);
            lock (gate)
            {
                Entry e;
                if (!map.TryGetValue(s.Path, out e) || e.Ticks != s.Ticks || e.Length != s.Length || e.Frames == frames) return;
                e.Frames = frames;
                MarkDirty();
            }
        }

        // 끝낼 때: 아직 안 적은 게 있으면 바로 적기
        public static void Flush()
        {
            bool need;
            lock (gate) need = dirty;
            if (need) Save();
        }

        // gate 안에서 부름
        static void MarkDirty()
        {
            dirty = true;
            if (scheduled) return;
            scheduled = true;
            try
            {
                if (saveTimer == null) saveTimer = new Timer(delegate { Save(); }, null, Timeout.Infinite, Timeout.Infinite);
                saveTimer.Change(SaveDelayMs, Timeout.Infinite);
            }
            catch (Exception) { scheduled = false; }
        }

        // gate 안에서 부름
        static void Load()
        {
            if (map != null) return;
            map = new Dictionary<string, Entry>(StringComparer.OrdinalIgnoreCase);
            Stopwatch sw = Stopwatch.StartNew();
            string path = FilePath;
            try
            {
                if (!File.Exists(path)) return;
                string[] lines = File.ReadAllLines(path, Encoding.UTF8);
                int expect = -1;
                if (lines.Length >= 2 && lines[lines.Length - 1].StartsWith(EndMark, StringComparison.Ordinal))
                    int.TryParse(lines[lines.Length - 1].Substring(EndMark.Length), NumberStyles.Integer, CultureInfo.InvariantCulture, out expect);
                if (lines.Length == 0 || (lines[0] != Header && lines[0] != OldHeader) || expect != lines.Length - 2)
                {
                    Log.Write("파일 정보 기억이 맞지 않아서 새로 시작해요 (" + lines.Length + "줄)");
                    return;
                }
                int bad = 0;
                for (int i = 1; i < lines.Length - 1; i++)
                {
                    string p; Entry e;
                    if (Parse(lines[i], out p, out e)) map[p] = e; else bad++;
                }
                Log.Write("파일 정보 기억: " + map.Count + "개 읽음" + (bad > 0 ? " (못 읽은 줄 " + bad + "개)" : "") + " (" + sw.ElapsedMilliseconds + "ms)");
            }
            catch (Exception ex)
            {
                map.Clear();
                Log.Write("파일 정보 기억을 읽지 못했어요: " + ex.Message);
            }
        }

        static bool Parse(string line, out string path, out Entry e)
        {
            path = null; e = null;
            string[] f = line.Split('\t');
            if ((f.Length != 8 && f.Length != 9) || f[0].Length == 0) return false;
            Entry x = new Entry();
            CultureInfo ic = CultureInfo.InvariantCulture;
            if (!long.TryParse(f[1], NumberStyles.Integer, ic, out x.Ticks)) return false;
            if (!long.TryParse(f[2], NumberStyles.Integer, ic, out x.Length)) return false;
            if (!int.TryParse(f[3], NumberStyles.Integer, ic, out x.W) || x.W <= 0) return false;
            if (!int.TryParse(f[4], NumberStyles.Integer, ic, out x.H) || x.H <= 0) return false;
            if (!double.TryParse(f[5], NumberStyles.Float, ic, out x.Sec) || double.IsNaN(x.Sec) || double.IsInfinity(x.Sec) || x.Sec < 0) return false;
            if (!int.TryParse(f[6], NumberStyles.Integer, ic, out x.Rot)) return false;
            if (!int.TryParse(f[7], NumberStyles.Integer, ic, out x.Seen)) return false;
            if (f.Length == 9 && (!int.TryParse(f[8], NumberStyles.Integer, ic, out x.Frames) || x.Frames < 0)) return false;
            path = f[0];
            e = x;
            return true;
        }

        static void Save()
        {
            lock (saveGate)
            {
                List<string> lines = new List<string>();
                int count, newOnes, dropped = 0;
                lock (gate)
                {
                    scheduled = false;
                    if (!dirty || map == null) return;
                    dirty = false;
                    newOnes = added;
                    added = 0;
                    int today = Today;
                    List<string> old = new List<string>();
                    CultureInfo ic = CultureInfo.InvariantCulture;
                    lines.Add(Header);
                    foreach (KeyValuePair<string, Entry> kv in map)
                    {
                        Entry e = kv.Value;
                        if (today - e.Seen > KeepDays) { old.Add(kv.Key); continue; }
                        lines.Add(kv.Key + "\t" + e.Ticks.ToString(ic) + "\t" + e.Length.ToString(ic) + "\t" + e.W.ToString(ic) + "\t" +
                                  e.H.ToString(ic) + "\t" + e.Sec.ToString("R", ic) + "\t" + e.Rot.ToString(ic) + "\t" + e.Seen.ToString(ic) + "\t" + e.Frames.ToString(ic));
                    }
                    foreach (string k in old) map.Remove(k);
                    dropped = old.Count;
                    count = lines.Count - 1;
                    lines.Add(EndMark + count.ToString(ic));
                }
                string path = FilePath, tmp = path + ".tmp";
                try
                {
                    Directory.CreateDirectory(AppInfo.Dir);
                    File.WriteAllLines(tmp, lines.ToArray(), new UTF8Encoding(false));
                    try
                    {
                        if (File.Exists(path)) File.Replace(tmp, path, null);
                        else File.Move(tmp, path);
                    }
                    catch (Exception)
                    {
                        File.Copy(tmp, path, true);   // 바꿔치기가 안 되는 곳: 그냥 덮어씀 (중간에 끊기면 끝 표시가 없어서 다음에 무시됨)
                        try { File.Delete(tmp); } catch (Exception) { }
                    }
                    if (newOnes > 0 || dropped > 0)
                        Log.Write("파일 정보 기억 저장: " + count + "개 (새로 " + newOnes + "개" + (dropped > 0 ? ", 오래 안 쓴 것 " + dropped + "개 지움" : "") + ")");
                }
                catch (Exception ex)
                {
                    Log.Write("파일 정보 기억을 저장하지 못했어요: " + ex.Message);
                    lock (gate) { added += newOnes; dirty = true; }   // 다음에 다시 (끝낼 때나 다음 새 항목 때)
                }
            }
        }
    }
}
