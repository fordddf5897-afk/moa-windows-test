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
    // 사진·영상 파일 목록과 모양(가로·세로), 폴더 목록 기억
    //  6.9.7: Core.cs 에서 옮김 (내용은 그대로)

    // ------------------------------------------------------------------
    // 사진 목록 / 모양
    // ------------------------------------------------------------------
    public static class Photos
    {
        static readonly string[] Exts = { ".jpg", ".jpeg", ".png", ".bmp", ".gif" };
        static readonly string[] VideoExts = { ".mp4", ".mov", ".m4v", ".wmv", ".mkv" };
        static readonly Dictionary<string, string> shapeCache = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        static readonly Dictionary<string, DateTime> shapeRetry = new Dictionary<string, DateTime>(StringComparer.OrdinalIgnoreCase);

        public static bool IsImage(string path)
        {
            return Array.IndexOf(Exts, Path.GetExtension(path).ToLowerInvariant()) >= 0;
        }

        public static bool IsVideo(string path)
        {
            int q = path.IndexOf('?');
            if (q >= 0) path = path.Substring(0, q);
            return Array.IndexOf(VideoExts, Path.GetExtension(path).ToLowerInvariant()) >= 0;
        }

        // 하위 폴더까지, 숨김 파일 제외, 이름순. withVideo: 동영상도 (mp4/mov/m4v/wmv/mkv)
        public static List<string> List(string folder, int max, bool withVideo)
        {
            List<string> files = new List<string>();
            if (string.IsNullOrEmpty(folder) || !Directory.Exists(folder)) return files;
            Walk(new DirectoryInfo(folder), files, 0, max, withVideo);
            files.Sort(StringComparer.OrdinalIgnoreCase);
            return files;
        }

        static void Walk(DirectoryInfo dir, List<string> files, int depth, int max, bool withVideo)
        {
            try
            {
                foreach (FileInfo f in dir.GetFiles())
                {
                    if (files.Count >= max) return;
                    if ((f.Attributes & (FileAttributes.Hidden | FileAttributes.System)) != 0) continue;
                    if (IsImage(f.Name) || (withVideo && IsVideo(f.Name))) files.Add(f.FullName);
                }
            }
            catch (Exception) { }
            if (depth >= 20) return;
            try
            {
                foreach (DirectoryInfo d in dir.GetDirectories())
                {
                    if ((d.Attributes & (FileAttributes.Hidden | FileAttributes.System | FileAttributes.ReparsePoint)) != 0) continue;
                    Walk(d, files, depth + 1, max, withVideo);
                }
            }
            catch (Exception) { }
        }

        // "Portrait" / "Landscape" / "Square" / "" (못 읽음). 휴대폰 사진 회전 정보 반영
        public static string Shape(string path)
        {
            string key;
            try { key = path + "|" + File.GetLastWriteTimeUtc(path).Ticks; }
            catch (Exception) { return ""; }
            lock (shapeCache)
            {
                string s;
                DateTime again;
                // 6.9.3: 못 읽은 것("")은 10분 뒤 다시 읽어 봄 (복사 중이던 영상 등)
                if (shapeCache.TryGetValue(key, out s) && (s.Length > 0 || !shapeRetry.TryGetValue(key, out again) || DateTime.UtcNow < again)) return s;
            }
            string shape = "";
            try
            {
                int[] wh = Renderer.GetOrientedSize(path);
                double r = (double)wh[0] / wh[1];
                shape = r < 0.9 ? "Portrait" : (r > 1.1 ? "Landscape" : "Square");
            }
            catch (Exception) { }
            lock (shapeCache)
            {
                shapeCache[key] = shape;
                if (shape.Length == 0) shapeRetry[key] = DateTime.UtcNow.AddMinutes(10); else shapeRetry.Remove(key);
            }
            return shape;
        }

        public static bool Matches(string path, string want)
        {
            if (want == "Any") return true;
            string s = Shape(path);
            return s == want || s == "Square";
        }

        public static int[] SizeOrDefault(string path)
        {
            try { return Renderer.GetOrientedSize(path); } catch (Exception) { return new int[] { 2, 3 }; }
        }
    }

    // ------------------------------------------------------------------
    // 폴더 사진 목록 기억 (매번 다시 훑지 않도록)
    //  - 폴더 안이 바뀌면(사진 추가/삭제) Windows 가 알려 줘서 다음 변경 때 다시 훑음
    //  - 알림이 안 되는 곳(일부 NAS)도 10분마다 다시 훑음
    // ------------------------------------------------------------------
    public class FolderIndex
    {
        class Entry
        {
            public List<string> Files = new List<string>();
            public DateTime Scanned;
            public volatile bool Dirty;
            public volatile bool Lost;   // 6.9.7: 폴더 지켜보기가 끊김 (폴더를 지웠다 다시 만듦·드라이브를 뺐다 꽂음) → 다음에 다시 지켜봄
            public FileSystemWatcher Watcher;
        }

        readonly Dictionary<string, Entry> entries = new Dictionary<string, Entry>(StringComparer.OrdinalIgnoreCase);
        public TimeSpan MaxAge = TimeSpan.FromMinutes(10);

        public List<string> Get(string folder)
        {
            if (string.IsNullOrEmpty(folder)) return new List<string>();
            Entry e;
            if (entries.TryGetValue(folder, out e) && !e.Dirty && e.Files.Count > 0 && DateTime.UtcNow - e.Scanned < MaxAge)
                return e.Files;
            if (e == null)
            {
                if (entries.Count > 20) Clear();
                e = new Entry();
                entries[folder] = e;
            }
            if (e.Lost)
            {
                e.Lost = false;
                try { if (e.Watcher != null) e.Watcher.Dispose(); } catch (Exception) { }
                e.Watcher = null;
            }
            if (e.Watcher == null) e.Watcher = TryWatch(folder, e);
            e.Dirty = false;   // 훑는 동안 바뀌면 다음에 또 훑도록 먼저 내림
            e.Files = Photos.List(folder, 100000, true);   // 동영상도 (쓸지는 모니터 설정에 따라)
            e.Scanned = DateTime.UtcNow;
            return e.Files;
        }

        public void Clear()
        {
            foreach (Entry e in entries.Values)
                if (e.Watcher != null) { try { e.Watcher.Dispose(); } catch (Exception) { } }
            entries.Clear();
        }

        static FileSystemWatcher TryWatch(string folder, Entry e)
        {
            try
            {
                if (!Directory.Exists(folder)) return null;
                FileSystemWatcher w = new FileSystemWatcher(folder);
                w.IncludeSubdirectories = true;
                w.NotifyFilter = NotifyFilters.FileName | NotifyFilters.DirectoryName | NotifyFilters.LastWrite;
                FileSystemEventHandler changed = delegate { e.Dirty = true; };
                w.Created += changed;
                w.Deleted += changed;
                w.Changed += changed;
                w.Renamed += delegate { e.Dirty = true; };
                w.Error += delegate { e.Lost = true; e.Dirty = true; };
                w.EnableRaisingEvents = true;
                return w;
            }
            catch (Exception) { return null; }
        }
    }
}
