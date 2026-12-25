using System;
using System.Collections.Generic;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Net;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

namespace WallpaperChanger
{
    // 영상 구간(clips.ini)과 구간의 첫 장면 사진
    //  6.9.7: Core.cs 에서 옮김 (내용은 그대로)

    // 영상 한 구간. End <= 0 이면 끝까지
    public class VideoClip
    {
        public double Start, End, Speed = 1;
        public int Index;            // 구간 번호 (1부터, 0 = 영상 전체)

        public string Tag()
        {
            return Start.ToString("0.###", CultureInfo.InvariantCulture) + "-" + End.ToString("0.###", CultureInfo.InvariantCulture) +
                   "x" + Speed.ToString("0.##", CultureInfo.InvariantCulture);
        }

        public static string Time(double sec)
        {
            if (sec < 0) sec = 0;
            int m = (int)(sec / 60);
            return m.ToString("00") + ":" + (sec - m * 60).ToString("00.0", CultureInfo.InvariantCulture);
        }

        public string Describe()
        {
            return Time(Start) + " ~ " + (End > 0 ? Time(End) : "끝") + (Math.Abs(Speed - 1) > 0.01 ? " (" + Speed.ToString("0.##", CultureInfo.InvariantCulture) + "배)" : "");
        }

        public static VideoClip Parse(string text, int index)
        {
            // "12.5-24x1"
            try
            {
                string t = text.Trim();
                double speed = 1;
                int x = t.IndexOf('x');
                if (x >= 0) { speed = double.Parse(t.Substring(x + 1), CultureInfo.InvariantCulture); t = t.Substring(0, x); }
                int d = t.IndexOf('-', 1);
                VideoClip c = new VideoClip();
                c.Start = double.Parse(t.Substring(0, d), CultureInfo.InvariantCulture);
                c.End = double.Parse(t.Substring(d + 1), CultureInfo.InvariantCulture);
                c.Speed = Math.Max(0.25, Math.Min(4, speed));
                c.Index = index;
                if (c.Start < 0) c.Start = 0;
                if (c.End > 0 && c.End <= c.Start + 0.05) return null;
                return c;
            }
            catch (Exception) { return null; }
        }
    }

    // 영상마다 고른 구간 (clips.ini). 구간이 있으면 구간마다 따로 바탕화면 후보가 됨 ("경로?2" = 2번 구간)
    public static class VideoClips
    {
        static Dictionary<string, List<VideoClip>> map;
        static DateTime loadedStamp;
        static bool unread;         // 6.9.7: 아직 한 번도 못 읽음 (파일이 잠겨 있음) → 저장하면 다른 영상의 구간이 지워지므로 저장하지 않음
        static DateTime retryAt;    // 못 읽었으면 2초 뒤에 다시 읽음
        // 못 연 영상 (6.9.3: 파일이 바뀌면 바로, 그대로면 10분 → 1시간 → 6시간 뒤 다시 해 봄. 6.9.2 까지는 다시 켤 때까지 뺐음)
        class BadVideo { public string Stamp; public DateTime Until; public int Times; }
        static readonly Dictionary<string, BadVideo> bad = new Dictionary<string, BadVideo>(StringComparer.OrdinalIgnoreCase);
        static string StampOf(string video)
        {
            try { FileInfo fi = new FileInfo(video); return fi.Exists ? fi.LastWriteTimeUtc.Ticks + "|" + fi.Length : ""; }
            catch (Exception) { return ""; }
        }
        static readonly object gate = new object();

        public static string PathOf { get { return Path.Combine(AppInfo.Dir, "clips.ini"); } }

        // 6.9.7: 잠깐 못 읽으면 마지막으로 읽은 구간을 그대로 씀. 지금 내용을 확실히 알 때만 true
        //  (예전엔 '구간 없음'으로 알고 있다가, 다음에 구간을 저장할 때 다른 영상의 구간까지 모두 지웠음)
        static bool Ensure(bool must)
        {
            DateTime stamp = DateTime.MinValue;
            try { if (File.Exists(PathOf)) stamp = File.GetLastWriteTimeUtc(PathOf); } catch (Exception) { }
            if (map != null && !unread && stamp == loadedStamp) return true;
            if (!must && map != null && DateTime.UtcNow < retryAt) return false;
            Dictionary<string, List<VideoClip>> m = new Dictionary<string, List<VideoClip>>(StringComparer.OrdinalIgnoreCase);
            try
            {
                foreach (IniSection sec in Ini.Load(PathOf))
                {
                    if (sec.Name.Length == 0) continue;
                    List<VideoClip> l = new List<VideoClip>();
                    foreach (string part in sec.Get("Segments", "").Split(new char[] { ';' }, StringSplitOptions.RemoveEmptyEntries))
                    {
                        VideoClip c = VideoClip.Parse(part, l.Count + 1);
                        if (c != null) l.Add(c);
                    }
                    if (l.Count > 0) m[sec.Name] = l;
                }
            }
            catch (Exception ex)
            {
                retryAt = DateTime.UtcNow.AddSeconds(2);
                if (map == null) { map = m; map.Clear(); unread = true; }
                Log.Write("영상 구간 파일을 잠깐 읽지 못했어요 (다시 해 볼게요): " + ex.Message);
                return false;
            }
            map = m;
            loadedStamp = stamp;
            unread = false;
            return true;
        }

        public static List<VideoClip> For(string video)
        {
            lock (gate)
            {
                Ensure(false);
                List<VideoClip> l;
                return map.TryGetValue(video, out l) ? new List<VideoClip>(l) : new List<VideoClip>();
            }
        }

        // 저장했으면 true
        public static bool Set(string video, List<VideoClip> clips)
        {
            lock (gate)
            {
                if (!Ensure(true)) return false;
                if (clips == null || clips.Count == 0) map.Remove(video);
                else
                {
                    List<VideoClip> l = new List<VideoClip>();
                    foreach (VideoClip c in clips) { VideoClip k = VideoClip.Parse(c.Tag(), l.Count + 1); if (k != null) l.Add(k); }
                    map[video] = l;
                }
                List<IniSection> ini = new List<IniSection>();
                foreach (KeyValuePair<string, List<VideoClip>> kv in map)
                {
                    IniSection sec = new IniSection();
                    sec.Name = kv.Key;
                    List<string> parts = new List<string>();
                    foreach (VideoClip c in kv.Value) parts.Add(c.Tag());
                    sec.Set("Segments", string.Join(";", parts.ToArray()));
                    ini.Add(sec);
                }
                try
                {
                    Ini.Save(PathOf, ini, "; 영상마다 재생할 구간 (시작-끝x속도, 초). 설정 창의 '구간 편집'에서 바꿔요.");
                    loadedStamp = File.GetLastWriteTimeUtc(PathOf);
                    return true;
                }
                catch (Exception ex) { Log.Write("영상 구간 저장 실패: " + ex.Message); return false; }
            }
        }

        // 후보 목록: 구간이 있는 영상은 구간마다 "경로?번호"
        public static List<string> Expand(List<string> files, bool withVideo)
        {
            List<string> r = new List<string>(files.Count);
            foreach (string f in files)
            {
                if (!Photos.IsVideo(f)) { r.Add(f); continue; }
                if (!withVideo || IsBad(f)) continue;
                List<VideoClip> l = For(f);
                if (l.Count == 0) r.Add(f);
                else for (int i = 1; i <= l.Count; i++) r.Add(f + "?" + i);
            }
            return r;
        }

        public static string FileOf(string item)
        {
            int q = item.IndexOf('?');
            return q < 0 ? item : item.Substring(0, q);
        }

        // 후보 → 구간 (번호가 없거나 사라졌으면 영상 전체)
        public static VideoClip ClipOf(string item)
        {
            int q = item.IndexOf('?');
            if (q >= 0)
            {
                int n;
                if (int.TryParse(item.Substring(q + 1), out n))
                {
                    List<VideoClip> l = For(item.Substring(0, q));
                    if (n >= 1 && n <= l.Count) return l[n - 1];
                }
            }
            VideoClip whole = new VideoClip();
            return whole;
        }

        public static void MarkBad(string video, string why)
        {
            string stamp = StampOf(video);
            bool first = false;
            lock (bad)
            {
                BadVideo b;
                if (!bad.TryGetValue(video, out b) || b.Stamp != stamp) { b = new BadVideo(); b.Stamp = stamp; bad[video] = b; first = true; }
                b.Times++;
                b.Until = DateTime.UtcNow.AddMinutes(b.Times <= 1 ? 10 : b.Times == 2 ? 60 : 360);
            }
            if (first) Log.Write("영상을 열 수 없어서 빼고 고릅니다: " + Path.GetFileName(video) + " (" + why + ") - 나중에 다시 해 볼게요");
        }

        public static bool IsBad(string video)
        {
            BadVideo b;
            lock (bad) if (!bad.TryGetValue(video, out b)) return false;
            if (DateTime.UtcNow >= b.Until) return false;   // 다시 해 볼 때 (또 안 열리면 MarkBad 가 더 오래 미룸)
            return StampOf(video) == b.Stamp;               // 그 뒤로 파일이 바뀌었으면(복사가 끝남 등) 바로 다시
        }
    }

    // 영상 구간의 첫 장면을 사진 파일로 (바탕화면 그림·전환 효과·모양 판단에 씀)
    public static class VideoStills
    {
        public static string Get(string video, double sec, out string error)
        {
            error = null;
            if (Media.Video == null) { error = "동영상 기능 없음"; return null; }
            string key;
            try { FileInfo fi = new FileInfo(video); key = video + "|" + fi.LastWriteTimeUtc.Ticks + "|" + fi.Length + "|" + sec.ToString("0.###", CultureInfo.InvariantCulture) + "|3"; }   // 3 = 돌린 영상 방향 고친 뒤 (6.7.6)
            catch (Exception ex) { error = ex.Message; return null; }
            string path = Path.Combine(AppInfo.RenderDir, "vid-" + WebSource.Hash(key) + ".png");
            if (SafeFile.ImageComplete(path))   // 6.9.7: 저장하다 꺼져서 잘린 것은 다시 만듦 (예전엔 있기만 하면 계속 썼음)
            {
                try { File.SetLastWriteTimeUtc(path, DateTime.UtcNow); } catch (Exception) { }
                return path;
            }
            Bitmap b = Media.Video.Frame(video, sec, 0, 0, out error);
            if (b == null) return null;
            try
            {
                Directory.CreateDirectory(AppInfo.RenderDir);
                string tmp = path + SafeFile.TmpExt;   // 6.9.7: 다 쓴 다음에 이름을 바꿈
                b.Save(tmp, System.Drawing.Imaging.ImageFormat.Png);
                if (File.Exists(path)) File.Delete(path);
                File.Move(tmp, path);
                return path;
            }
            catch (Exception ex) { error = ex.Message; return null; }
            finally { b.Dispose(); }
        }
    }
}
