// 6.8.0: 모니터마다 보여 준 화면 기록 (플레이어의 ⏮ 이전 · ⏭ 다음, 켤 때 이어서 보기)
//  - 화면 하나 = 그때 고른 사진들(파일·영상 구간, "|" 로 구분) + 글귀 칸 줄 번호
//  - 모니터마다 최근 50개, 지금 보는 자리(cursor). ⏮ 이면 앞으로, ⏭·시간이 되면 뒤에 기록이 남아 있으면 그쪽, 없으면 새로 고름
//  - history.txt 에 적어 둠 (다시 켜도 ⏮ 가 됨). 깨졌거나(끝 표시 없음) 버전이 다르면 통째로 무시하고 새로 시작
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;

namespace WallpaperChanger
{
    public static class ShowHistory
    {
        public sealed class Entry
        {
            public string Picks = "";    // 고른 사진들 ("|" 로 구분, state.ini 의 Picks 와 같은 꼴)
            public string Quotes = "";   // 글귀 칸마다 줄 번호 ("3,0,-1")
            public DateTime At;          // 처음 보여 준 시각

            public string[] Items { get { return Picks.Length == 0 ? new string[0] : Picks.Split('|'); } }
        }

        class Track
        {
            public List<Entry> List = new List<Entry>();
            public int Cursor = -1;   // 지금 보는 것 (-1 = 없음)
            public bool Seeded;       // 첫 칸이 Seed 로 채운 것 (6.10.1: 못 읽은 동안 만든 기록을 합칠 때)
        }

        public const int Keep = 50;
        const string Header = "# WallpaperChanger history 1";
        const string EndMark = "# end ";

        static readonly object gate = new object();
        static Dictionary<string, Track> tracks;   // 모니터 ID → 기록
        static bool unread;   // 6.10.1: history.txt 가 있는데 아직 못 읽음 → tracks 는 그동안 새로 생긴 것만. 읽힐 때까지 저장하지 않음

        public static string FilePath { get { return Path.Combine(AppInfo.Dir, "history.txt"); } }

        // 기록이 없는 모니터는 지금 보이는 것(state.ini)으로 첫 칸을 채움 (6.7 에서 올라온 경우, 처음 켠 경우)
        public static void Seed(string monitorId, string picks, string quotes)
        {
            lock (gate) if (tracks != null) ReadAgain();   // 바꾸기를 시작할 때 (찾은 칸 번호가 도중에 바뀌지 않게 여기와 Save 에서만)
            if (string.IsNullOrEmpty(monitorId) || string.IsNullOrEmpty(picks)) return;
            lock (gate)
            {
                Track t = Get(monitorId);
                if (t.List.Count > 0) return;
                Entry e = new Entry();
                e.Picks = picks; e.Quotes = quotes ?? ""; e.At = DateTime.Now;
                t.List.Add(e);
                t.Cursor = 0;
                t.Seeded = true;
            }
        }

        // 새로 고른 화면: 지금 자리 뒤에 붙임 (뒤에 남아 있던 기록은 버림 — 거기서 갈라졌으니까)
        public static void Push(string monitorId, string picks, string quotes)
        {
            if (string.IsNullOrEmpty(monitorId) || string.IsNullOrEmpty(picks)) return;
            lock (gate)
            {
                Track t = Get(monitorId);
                if (t.Cursor >= 0 && t.Cursor < t.List.Count && t.List[t.Cursor].Picks == picks) { t.List[t.Cursor].Quotes = quotes ?? ""; return; }
                if (t.Cursor < t.List.Count - 1) t.List.RemoveRange(t.Cursor + 1, t.List.Count - t.Cursor - 1);
                Entry e = new Entry();
                e.Picks = picks; e.Quotes = quotes ?? ""; e.At = DateTime.Now;
                t.List.Add(e);
                if (t.List.Count > Keep) { t.List.RemoveRange(0, t.List.Count - Keep); t.Seeded = false; }
                t.Cursor = t.List.Count - 1;
            }
        }

        // ⏮: 지금 자리보다 앞에서 보여 줄 수 있는 것 (canShow 가 false 인 것은 건너뜀). 없으면 null
        public static Entry FindBack(string monitorId, Func<Entry, bool> canShow, out int index)
        {
            index = -1;
            lock (gate)
            {
                Track t = Get(monitorId);
                for (int i = Math.Min(t.Cursor, t.List.Count) - 1; i >= 0; i--)
                    if (canShow == null || canShow(t.List[i])) { index = i; return Copy(t.List[i]); }
                return null;
            }
        }

        // ⏭·시간 됨: 지금 자리 뒤에 기록이 남아 있으면 그것 (⏮ 로 돌아갔다가 다시 앞으로). 없으면 null → 새로 고름
        public static Entry FindForward(string monitorId, Func<Entry, bool> canShow, out int index)
        {
            index = -1;
            lock (gate)
            {
                Track t = Get(monitorId);
                for (int i = Math.Max(-1, t.Cursor) + 1; i < t.List.Count; i++)
                    if (canShow == null || canShow(t.List[i])) { index = i; return Copy(t.List[i]); }
                return null;
            }
        }

        // 켤 때 이어서 보기: 지금 자리
        public static Entry Current(string monitorId, out int index)
        {
            lock (gate)
            {
                Track t = Get(monitorId);
                index = t.Cursor;
                return t.Cursor >= 0 && t.Cursor < t.List.Count ? Copy(t.List[t.Cursor]) : null;
            }
        }

        // FindBack·FindForward·Current 로 찾은 것을 실제로 보여 줬을 때
        public static void MoveTo(string monitorId, int index, string quotes)
        {
            lock (gate)
            {
                Track t = Get(monitorId);
                if (index < 0 || index >= t.List.Count) return;
                t.Cursor = index;
                if (quotes != null) t.List[index].Quotes = quotes;
            }
        }

        // 플레이어 표시용: (지금 몇 번째, 모두 몇 개). 없으면 (0, 0)
        public static void Position(string monitorId, out int cursor, out int count)
        {
            lock (gate)
            {
                Track t = Get(monitorId);
                cursor = t.Cursor; count = t.List.Count;
            }
        }

        static Entry Copy(Entry e)
        {
            Entry c = new Entry();
            c.Picks = e.Picks; c.Quotes = e.Quotes; c.At = e.At;
            return c;
        }

        // gate 안에서
        static Track Get(string monitorId)
        {
            Load();
            Track t;
            if (!tracks.TryGetValue(monitorId ?? "", out t)) { t = new Track(); tracks[monitorId ?? ""] = t; }
            return t;
        }

        // gate 안에서
        static void Load()
        {
            if (tracks != null) return;
            string error = null;
            for (int i = 0; i < 6; i++)   // 백신 검사 등이 잠깐 잡고 있으면 조금씩 기다렸다가 (SafeFile 과 같음, 길어야 0.15초)
            {
                if (i > 0) System.Threading.Thread.Sleep(i * 10);
                tracks = Read(out error);
                if (tracks != null) break;
            }
            unread = tracks == null;
            if (!unread) return;
            tracks = new Dictionary<string, Track>(StringComparer.OrdinalIgnoreCase);
            Log.Write("화면 기록을 읽지 못했어요 (읽힐 때까지 저장하지 않아요): " + error);
        }

        // gate 안에서. 못 읽었던 기록을 다시 읽고, 그동안 생긴 것을 뒤에 이어 붙임. 아직도 못 읽으면 false
        static bool ReadAgain()
        {
            if (!unread) return true;
            string error;
            Dictionary<string, Track> old = Read(out error);
            if (old == null) return false;
            foreach (KeyValuePair<string, Track> kv in tracks)
            {
                Track t = kv.Value, o;
                if (t.List.Count == 0) continue;
                if (!old.TryGetValue(kv.Key, out o) || o.List.Count == 0) { old[kv.Key] = t; continue; }
                // 첫 칸이 '지금 보이던 화면'(Seed)이면 기록에 이미 있는 그 자리
                int skip = t.Seeded || t.List[0].Picks == o.List[o.Cursor].Picks ? 1 : 0, at = o.Cursor;
                if (t.List.Count == skip) continue;
                if (o.Cursor < o.List.Count - 1) o.List.RemoveRange(o.Cursor + 1, o.List.Count - o.Cursor - 1);
                o.List.AddRange(t.List.GetRange(skip, t.List.Count - skip));
                o.Cursor = at + t.Cursor + 1 - skip;
                int cut = o.List.Count - Keep;
                if (cut > 0) { o.List.RemoveRange(0, cut); o.Cursor = Math.Max(0, o.Cursor - cut); }
            }
            tracks = old;
            unread = false;
            Log.Write("화면 기록을 다시 읽었어요");
            return true;
        }

        // history.txt 읽기 (없거나 맞지 않으면 빈 기록). 있는데 못 읽으면 null
        static Dictionary<string, Track> Read(out string error)
        {
            error = null;
            Dictionary<string, Track> tracks = new Dictionary<string, Track>(StringComparer.OrdinalIgnoreCase);
            try
            {
                string path = FilePath;
                if (!File.Exists(path)) return tracks;
                string[] lines = File.ReadAllLines(path, Encoding.UTF8);
                int expect = -1;
                if (lines.Length >= 2 && lines[lines.Length - 1].StartsWith(EndMark, StringComparison.Ordinal))
                    int.TryParse(lines[lines.Length - 1].Substring(EndMark.Length), NumberStyles.Integer, CultureInfo.InvariantCulture, out expect);
                if (lines.Length < 2 || lines[0] != Header || expect != lines.Length - 2)
                {
                    Log.Write("화면 기록이 맞지 않아서 새로 시작해요 (" + lines.Length + "줄)");
                    return tracks;
                }
                Track cur = null;
                for (int i = 1; i < lines.Length - 1; i++)
                {
                    string l = lines[i];
                    string[] f = l.Split('\t');
                    if (l.StartsWith("@", StringComparison.Ordinal) && f.Length == 2)
                    {
                        int c;
                        cur = new Track();
                        if (!int.TryParse(f[1], NumberStyles.Integer, CultureInfo.InvariantCulture, out c)) c = -1;
                        cur.Cursor = c;
                        tracks[f[0].Substring(1)] = cur;
                        continue;
                    }
                    long ticks;
                    if (cur == null || f.Length != 3 || f[1].Length == 0 || !long.TryParse(f[0], NumberStyles.Integer, CultureInfo.InvariantCulture, out ticks)) continue;
                    Entry e = new Entry();
                    try { e.At = new DateTime(ticks, DateTimeKind.Local); } catch (Exception) { e.At = DateTime.MinValue; }
                    e.Picks = f[1]; e.Quotes = f[2];
                    cur.List.Add(e);
                }
                foreach (Track t in tracks.Values)
                {
                    if (t.List.Count > Keep) { int cut = t.List.Count - Keep; t.List.RemoveRange(0, cut); t.Cursor -= cut; }
                    if (t.Cursor >= t.List.Count || t.Cursor < 0) t.Cursor = t.List.Count - 1;
                }
            }
            catch (IOException ex) { error = ex.Message; return null; }
            catch (UnauthorizedAccessException ex) { error = ex.Message; return null; }
            catch (Exception ex)
            {
                tracks.Clear();
                Log.Write("화면 기록이 이상해서 새로 시작해요: " + ex.Message);
            }
            return tracks;
        }

        // 바꾼 뒤마다 (작아서 바로 씀). 임시 파일에 쓰고 바꿔치기
        public static void Save()
        {
            List<string> lines = new List<string>();
            lock (gate)
            {
                if (tracks == null || !ReadAgain()) return;
                CultureInfo ic = CultureInfo.InvariantCulture;
                lines.Add(Header);
                foreach (KeyValuePair<string, Track> kv in tracks)
                {
                    if (kv.Value.List.Count == 0 || kv.Key.IndexOf('\t') >= 0 || kv.Key.IndexOf('\n') >= 0) continue;
                    lines.Add("@" + kv.Key + "\t" + kv.Value.Cursor.ToString(ic));
                    foreach (Entry e in kv.Value.List)
                    {
                        if (e.Picks.IndexOf('\t') >= 0 || e.Picks.IndexOf('\n') >= 0) continue;
                        lines.Add(e.At.Ticks.ToString(ic) + "\t" + e.Picks + "\t" + (e.Quotes ?? "").Replace('\t', ' ').Replace('\n', ' '));
                    }
                }
                lines.Add(EndMark + (lines.Count - 1).ToString(ic));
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
                    File.Copy(tmp, path, true);
                    try { File.Delete(tmp); } catch (Exception) { }
                }
            }
            catch (Exception ex) { Log.Write("화면 기록을 저장하지 못했어요: " + ex.Message); }
        }
    }
}
