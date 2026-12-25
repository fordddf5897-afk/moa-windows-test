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
    // 기록
    //  6.9.7: Core.cs 에서 옮김 (내용은 그대로)

    // 기록 (6.9.3: 날짜마다 파일 하나, 14일 지난 것은 지움. 6.9.2 까지는 log.txt 하나를 1MB 마다 통째로 지웠음)
    public static class Log
    {
        public const int KeepDays = 14;
        const long MaxBytes = 20L * 1024 * 1024;   // 하루 치가 이보다 크면 앞부분을 따로 (같은 오류가 끝없이 반복될 때 디스크를 채우지 않게)
        static readonly object gate = new object();
        static string opened = "";                  // 정리까지 끝낸 오늘 파일

        public static string Folder { get { return Path.Combine(AppInfo.Dir, "기록"); } }
        static string FileOf(DateTime day) { return Path.Combine(Folder, day.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture) + ".txt"); }

        // 보여 줄 기록: 오늘 것, 아직 없으면(막 자정이 지남) 가장 최근 것
        public static string Current
        {
            get
            {
                string today = FileOf(DateTime.Now);
                try
                {
                    if (File.Exists(today) || !Directory.Exists(Folder)) return today;
                    string best = null;
                    DateTime day, bestDay = DateTime.MinValue;
                    foreach (string f in Directory.GetFiles(Folder, "*.txt"))
                        if (DayOf(f, out day) && day >= bestDay) { best = f; bestDay = day; }
                    return best ?? today;
                }
                catch (Exception) { return today; }
            }
        }

        // "2026-12-22.txt", "2026-12-22 앞부분.txt" → 날짜. 사용자가 둔 다른 파일은 false (건드리지 않음)
        static bool DayOf(string file, out DateTime day)
        {
            string n = Path.GetFileNameWithoutExtension(file);
            day = DateTime.MinValue;
            if (n.Length < 10 || (n.Length > 10 && n[10] != ' ')) return false;
            return DateTime.TryParseExact(n.Substring(0, 10), "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out day);
        }

        public static void Write(string message)
        {
            lock (gate)
            {
                try
                {
                    DateTime now = DateTime.Now;
                    string path = FileOf(now);
                    Directory.CreateDirectory(Folder);
                    if (opened != path)   // 켠 뒤 처음, 또는 날짜가 바뀜
                    {
                        opened = path;
                        KeepOldLog();
                        int gone = Clean(now.Date);
                        if (gone > 0) Append(path, now, KeepDays + "일 지난 기록 " + gone + "개를 지웠어요");
                    }
                    FileInfo fi = new FileInfo(path);
                    if (fi.Exists && fi.Length > MaxBytes)
                    {
                        string head = Path.Combine(Folder, Path.GetFileNameWithoutExtension(path) + " 앞부분.txt");
                        if (File.Exists(head)) File.Delete(head);
                        File.Move(path, head);
                    }
                    Append(path, now, message);
                }
                catch (Exception) { }
            }
        }

        static void Append(string path, DateTime now, string message)
        {
            File.AppendAllText(path, now.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture) + "  " + message + Environment.NewLine,
                               new UTF8Encoding(true));
        }

        // 6.9.2 까지 쓰던 log.txt 를 기록 폴더로 옮겨 둠 (이름에 날짜가 있어서 이것도 14일 뒤에 지워짐)
        static void KeepOldLog()
        {
            try
            {
                string old = Path.Combine(AppInfo.Dir, "log.txt");
                if (!File.Exists(old)) return;
                string name = File.GetLastWriteTime(old).ToString("yyyy-MM-dd", CultureInfo.InvariantCulture) + " 예전 log";
                string to = Path.Combine(Folder, name + ".txt");
                for (int i = 2; File.Exists(to); i++) to = Path.Combine(Folder, name + " " + i + ".txt");
                File.Move(old, to);
            }
            catch (Exception) { }
        }

        static int Clean(DateTime today)
        {
            int n = 0;
            try
            {
                foreach (string f in Directory.GetFiles(Folder, "*.txt"))
                {
                    DateTime day;
                    if (!DayOf(f, out day) || day >= today.AddDays(-KeepDays)) continue;
                    try { File.Delete(f); n++; } catch (Exception) { }
                }
            }
            catch (Exception) { }
            return n;
        }
    }
}
