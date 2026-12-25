// 6.9.3: 설정·상태 파일을 안전하게 저장하기
//  - 새 내용을 옆 파일(.tmp)에 다 쓰고 디스크까지 내려보낸 다음 한 번에 이름을 바꿔 덮음 (파일이 없는 순간이 없음). 직전 것은 .bak 으로 하나 남김
//    (6.9.2 까지는 옛 파일을 지우고 새 파일을 옮겨서, 그 사이에 꺼지면 설정이 사라지고 그 사이에 읽으면 기본값으로 보였음)
//  - 읽기·고치기·쓰기는 한 번에 한 스레드만 (Gate)
//  - 저장하다 꺼진 흔적이 있으면 읽을 때 되살림. 사용자가 파일을 지운 것(.tmp 가 없음)은 되살리지 않음
using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;

namespace WallpaperChanger
{
    public static class SafeFile
    {
        // 읽고-고치고-쓰는 일은 이 잠금 안에서 (같은 스레드는 겹쳐 들어가도 됨). 안에서 다른 잠금은 기록(Log)만 씀
        public static readonly object Gate = new object();

        public const string TmpExt = ".tmp", BackupExt = ".bak";

        // 통째로 저장. keepPrevious = 직전 내용을 .bak 으로 남김, toDisk = 디스크까지 내려간 뒤에 바꿔치기 (정전에도)
        public static void Write(string path, string text, Encoding enc, bool keepPrevious, bool toDisk)
        {
            byte[] head = enc.GetPreamble(), body = enc.GetBytes(text);
            byte[] all = new byte[head.Length + body.Length];
            Buffer.BlockCopy(head, 0, all, 0, head.Length);
            Buffer.BlockCopy(body, 0, all, head.Length, body.Length);
            WriteBytes(path, all, keepPrevious, toDisk);
        }

        public static void WriteBytes(string path, byte[] data, bool keepPrevious, bool toDisk)
        {
            lock (Gate)
            {
                Directory.CreateDirectory(Path.GetDirectoryName(path));
                string tmp = path + TmpExt;
                using (FileStream fs = new FileStream(tmp, FileMode.Create, FileAccess.Write, FileShare.None))
                {
                    fs.Write(data, 0, data.Length);
                    if (toDisk) fs.Flush(true);
                }
                Swap(tmp, path, keepPrevious ? path + BackupExt : null);
            }
        }

        // 다른 파일의 내용으로 (프로필 → 지금 설정 등). 빈 파일이면 하지 않음
        public static void CopyTo(string from, string to, bool keepPrevious)
        {
            lock (Gate)
            {
                byte[] data = File.ReadAllBytes(from);
                if (Damaged(data)) throw new IOException("파일이 비어 있거나 깨졌어요: " + Path.GetFileName(from));
                WriteBytes(to, data, keepPrevious, true);
            }
        }

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        static extern bool MoveFileEx(string from, string to, int flags);

        // 이름 바꾸기 한 번으로 덮어씀. File.Replace 는 옛 파일을 먼저 치워서 아주 잠깐 파일이 없음 (윈도우 시험에서 확인)
        static void Rename(string tmp, string path)
        {
            if (!File.Exists(path)) { File.Move(tmp, path); return; }
            if (Environment.OSVersion.Platform != PlatformID.Win32NT) { File.Replace(tmp, path, null, true); return; }
            if (!MoveFileEx(tmp, path, 1 /* 있으면 덮어씀 */ | 8 /* 다 옮긴 뒤 돌아옴 */)) throw new IOException("바꿔치기 실패 (" + Marshal.GetLastWin32Error() + ")");
        }

        // 다른 프로그램(메모장·백신 검사 등)이 잠깐 열고 있으면 조금씩 기다렸다가 다시
        static void Swap(string tmp, string path, string bak)
        {
            for (int i = 0; i < 8; i++)
            {
                try
                {
                    if (bak != null && File.Exists(path)) { File.Copy(path, bak, true); bak = null; }
                    Rename(tmp, path);
                    return;
                }
                catch (IOException) { }
                catch (UnauthorizedAccessException) { }
                Thread.Sleep(10 + i * 10);
            }
            File.Copy(tmp, path, true);   // 바꿔치기가 안 되는 곳: 덮어씀 (안 되면 예외 → 부른 쪽이 기록)
            try { File.Delete(tmp); } catch (Exception) { }
        }

        // 줄마다 읽기. 없으면 빈 배열
        public static string[] ReadLines(string path, Encoding enc)
        {
            lock (Gate)
            {
                Recover(path);
                if (!File.Exists(path)) return new string[0];
                byte[] data = ReadRetry(path);
                if (Damaged(data) && RestorePrevious(path)) data = ReadRetry(path);
                string text;
                using (StreamReader r = new StreamReader(new MemoryStream(data), enc, true)) text = r.ReadToEnd();
                return text.Replace("\r\n", "\n").Replace('\r', '\n').Split('\n');
            }
        }

        static byte[] ReadRetry(string path)
        {
            for (int i = 0; ; i++)
            {
                try { return File.ReadAllBytes(path); }
                catch (IOException) { if (i >= 5) throw; }
                Thread.Sleep(10 + i * 10);
            }
        }

        // 바꿔치기 하던 중에 꺼진 흔적: 파일은 없고 .tmp 가 있음 → 새로 쓴 것, 그게 깨졌으면 직전 것
        public static void Recover(string path)
        {
            lock (Gate)
            {
                try
                {
                    if (File.Exists(path) || !File.Exists(path + TmpExt)) return;
                    if (!Damaged(File.ReadAllBytes(path + TmpExt)))
                    {
                        File.Move(path + TmpExt, path);
                        Log.Write("저장하다 꺼진 파일을 되살렸어요: " + Path.GetFileName(path));
                    }
                    else RestorePrevious(path);
                }
                catch (Exception ex) { Log.Write("저장하다 꺼진 파일을 되살리지 못했어요: " + Path.GetFileName(path) + " - " + ex.Message); }
            }
        }

        static bool RestorePrevious(string path)
        {
            string bak = path + BackupExt;
            try
            {
                if (!File.Exists(bak) || Damaged(File.ReadAllBytes(bak))) return false;
                File.Copy(bak, path, true);
                Log.Write("파일이 비었거나 깨져서 직전 것으로 되돌렸어요: " + Path.GetFileName(path));
                return true;
            }
            catch (Exception) { return false; }
        }

        // 6.9.7: 만들어 둔 그림(jpg·png)이 끝까지 저장된 것인지 — 끝 표시만 봄 (저장하다 꺼지면 잘리거나 뒤가 0 으로 채워짐)
        public static bool ImageComplete(string path)
        {
            try
            {
                if (string.IsNullOrEmpty(path) || !File.Exists(path)) return false;
                using (FileStream fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
                {
                    if (fs.Length < 32) return false;
                    int h0 = fs.ReadByte(), h1 = fs.ReadByte();
                    byte[] t = new byte[8];
                    fs.Seek(-8, SeekOrigin.End);
                    for (int n = 0; n < 8; ) { int k = fs.Read(t, n, 8 - n); if (k <= 0) return false; n += k; }
                    if (h0 == 0xFF && h1 == 0xD8) return t[6] == 0xFF && t[7] == 0xD9;
                    return h0 == 0x89 && h1 == 0x50 && t[0] == 'I' && t[1] == 'E' && t[2] == 'N' && t[3] == 'D';
                }
            }
            catch (Exception) { return File.Exists(path); }   // 잠깐 못 열면 예전처럼 있는 것으로 봄
        }

        // 정전 뒤에 남는 모양: 빈 파일이거나 0 으로 채워짐
        static bool Damaged(byte[] d)
        {
            if (d.Length == 0) return true;
            if (d.Length >= 2 && ((d[0] == 0xFF && d[1] == 0xFE) || (d[0] == 0xFE && d[1] == 0xFF))) return false;   // 메모장에서 '유니코드'로 저장한 것 (0 이 섞이는 게 정상)
            for (int i = 0; i < d.Length && i < 4096; i++) if (d[i] == 0) return true;
            return false;
        }
    }
}
