using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Drawing.Text;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;

namespace WallpaperChanger
{
    // 꾸미기 글꼴: 글꼴 폴더(OverlayFonts)와 글꼴마다 들어 있는 글자 표(GlyphCover)
    //  6.9.6: Overlay.cs 에서 옮김 (내용은 그대로)

    // 설치하지 않고 쓰는 글꼴: 설정 폴더의 "글꼴" 폴더에 넣은 ttf·ttc·otf
    //  파일을 잠그지 않도록 내용을 메모리에 올려서 씀 (폴더에서 지우거나 바꿔도 됨). 폴더가 바뀌면 다시 읽음
    //  GDI+ 는 CFF 방식 otf 를 못 읽으므로 그런 파일은 Failed 에 들어감 (ttf 를 받으면 됨)
    public static class OverlayFonts
    {
        static string folder;
        // 6.9.7: 바뀌기 전 글꼴 모음도 버리지 않음. 예전엔 가리키는 곳이 없어져서 윈도우가 치웠고, 그 글꼴로 글귀를 그리던 꾸미기가
        //  그리는 순간 프로그램이 통째로 꺼질 수 있었음 (글꼴 폴더에 글꼴을 넣거나 뺀 뒤)
        static readonly List<PrivateFontCollection> kept = new List<PrivateFontCollection>();
        static FontFamily[] fams = new FontFamily[0];
        static string stamp;
        static double checkedAt = -1e9;
        static readonly object gate = new object();
        // 글꼴 모음이 쓰는 메모리 (모음이 살아 있는 동안 풀면 안 돼서 버리지 않음. 모음마다 따로 둠: 같은 메모리를 두 모음에 넣지 않음)
        static readonly List<IntPtr> memory = new List<IntPtr>();
        public static string[] Failed = new string[0];      // 정말 못 읽은 파일
        public static string[] Skipped = new string[0];     // 같은 글꼴이 이미 있어 건너뛴 파일 (오류 아님)

        public static string Folder
        {
            get { return folder ?? Path.Combine(AppInfo.Dir, "글꼴"); }
            set { folder = value; stamp = null; }
        }

        // 글꼴 폴더 + 꾸미기 팩의 fonts 폴더
        static List<string> FontFiles()
        {
            List<string> files = new List<string>();
            List<string> dirs = new List<string>();
            dirs.Add(Folder);
            try { dirs.AddRange(OverlayPacks.SubDirs("fonts")); } catch (Exception) { }
            foreach (string d in dirs)
            {
                try
                {
                    if (!Directory.Exists(d)) continue;
                    string[] all = Directory.GetFiles(d);
                    Array.Sort(all, StringComparer.OrdinalIgnoreCase);
                    HashSet<string> trueType = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                    foreach (string p in all)
                    {
                        string ext = Path.GetExtension(p).ToLowerInvariant();
                        if (ext == ".ttf" || ext == ".ttc") trueType.Add(Path.GetFileNameWithoutExtension(p));
                    }
                    // TTF를 먼저, 같은 이름의 TTF가 있으면 OTF는 건너뜀 (윈도우 그리기 엔진은 TTF가 더 잘 되고, OTF는 보통 훨씬 큼)
                    foreach (string p in all)
                    {
                        string ext = Path.GetExtension(p).ToLowerInvariant();
                        if (ext == ".ttf" || ext == ".ttc") files.Add(p);
                    }
                    foreach (string p in all)
                        if (Path.GetExtension(p).ToLowerInvariant() == ".otf" && !trueType.Contains(Path.GetFileNameWithoutExtension(p))) files.Add(p);
                }
                catch (Exception) { }
            }
            return files;
        }

        static string Stamp()
        {
            try
            {
                List<string> l = new List<string>();
                foreach (string p in FontFiles())
                {
                    FileInfo fi = new FileInfo(p);
                    l.Add(fi.FullName + ":" + fi.Length + ":" + fi.LastWriteTimeUtc.Ticks);
                }
                l.Sort(StringComparer.OrdinalIgnoreCase);
                return string.Join("|", l.ToArray());
            }
            catch (Exception) { return stamp ?? ""; }   // 6.9.7: 잠깐 못 읽으면 바뀐 게 없는 것으로 (예전엔 글꼴을 모두 내렸다가 다시 읽었음)
        }

        // 폴더가 바뀌었으면 다시 읽음 (1초에 한 번까지만 확인). force = 바로 확인. 바뀌었으면 true
        public static bool Refresh(bool force = false)
        {
            if (!RefreshLocked(force)) return false;
            // 6.9.3: 이 잠금 밖에서 (안에서 부르면 FamilyOf 와 서로 상대 잠금을 기다리다 멈출 수 있었음)
            OverlayLayer.ClearFontCache();
            return true;
        }

        static bool RefreshLocked(bool force)
        {
            lock (gate)
            {
                double now = OverlayLayer.Now;
                if (!force && stamp != null && now - checkedAt < 1000) return false;
                checkedAt = now;
                string st = Stamp();
                if (st == stamp) return false;
                stamp = st;
                PrivateFontCollection n = new PrivateFontCollection();
                List<string> bad = new List<string>(), skipped = new List<string>();
                Dictionary<string, GlyphCover> covers = new Dictionary<string, GlyphCover>(StringComparer.OrdinalIgnoreCase);
                HashSet<string> have = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                if (st.Length > 0)
                    foreach (string p in FontFiles())
                    {
                        try
                        {
                            byte[] data = File.ReadAllBytes(p);
                            if (data.Length == 0) { bad.Add(Path.GetFileName(p)); continue; }
                            // 파일 안의 글꼴 이름을 직접 읽어 봄 (GDI+ 로 따로 열어 보면 같은 글꼴이 망가질 수 있어서 쓰지 않음)
                            //  이미 있는 글꼴이면 건너뜀(오류 아님)
                            HashSet<string> names = FontFileNames(data);
                            if (names.Count > 0)
                            {
                                bool fresh = false;
                                foreach (string nm in names) if (!have.Contains(nm)) fresh = true;
                                if (!fresh) { skipped.Add(Path.GetFileName(p)); continue; }
                            }
                            int before = n.Families.Length;
                            HashSet<string> had = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                            foreach (FontFamily ff in n.Families) had.Add(ff.Name);
                            IntPtr mem = Marshal.AllocCoTaskMem(data.Length);
                            Marshal.Copy(data, 0, mem, data.Length);
                            memory.Add(mem);
                            n.AddMemoryFont(mem, data.Length);
                            if (n.Families.Length == before) { if (names.Count > 0) skipped.Add(Path.GetFileName(p)); else bad.Add(Path.GetFileName(p)); continue; }
                            foreach (string nm in names) have.Add(nm);
                            // 어떤 글자가 들어 있는지 (없는 글자는 이모지·기호 글꼴로 대신 그림)
                            GlyphCover cv = GlyphCover.FromFile(data);
                            if (cv != null)
                            {
                                foreach (string nm in names) if (!covers.ContainsKey(nm)) covers[nm] = cv;
                                foreach (FontFamily ff in n.Families) if (!had.Contains(ff.Name) && !covers.ContainsKey(ff.Name)) covers[ff.Name] = cv;
                            }
                        }
                        catch (Exception) { bad.Add(Path.GetFileName(p)); }
                    }
                kept.Add(n);   // 예전 모음은 그대로 둠 (이미 그린 꾸미기가 쓰고 있을 수 있음)
                fams = n.Families;
                Failed = bad.ToArray();
                Skipped = skipped.ToArray();
                GlyphCover.SetPrivate(covers);
                return true;
            }
        }

        // 글꼴 파일(ttf·otf·ttc)의 'name' 표에서 글꼴 이름들(가족 이름 1·16번)을 읽음. 못 읽으면 빈 목록
        internal static HashSet<string> FontFileNames(byte[] d)
        {
            HashSet<string> r = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            try
            {
                List<int> starts = new List<int>();
                if (d.Length >= 12 && d[0] == 't' && d[1] == 't' && d[2] == 'c' && d[3] == 'f')
                {
                    int num = (int)U32(d, 8);
                    for (int i = 0; i < num && i < 64; i++) starts.Add((int)U32(d, 12 + i * 4));
                }
                else starts.Add(0);
                foreach (int off in starts)
                {
                    int numTables = U16(d, off + 4);
                    for (int i = 0; i < numTables; i++)
                    {
                        int rec = off + 12 + i * 16;
                        if (d[rec] != 'n' || d[rec + 1] != 'a' || d[rec + 2] != 'm' || d[rec + 3] != 'e') continue;
                        int nt = (int)U32(d, rec + 8);
                        int count = U16(d, nt + 2), strOff = nt + U16(d, nt + 4);
                        for (int k = 0; k < count; k++)
                        {
                            int nr = nt + 6 + k * 12;
                            int platform = U16(d, nr), nameId = U16(d, nr + 6), len = U16(d, nr + 8), so = U16(d, nr + 10);
                            if (nameId != 1 && nameId != 16) continue;
                            int at = strOff + so;
                            if (at + len > d.Length) continue;
                            string v = platform == 1 ? System.Text.Encoding.ASCII.GetString(d, at, len) : System.Text.Encoding.BigEndianUnicode.GetString(d, at, len);
                            v = v.Trim('\0', ' ');
                            if (v.Length > 0) r.Add(v);
                        }
                    }
                }
            }
            catch (Exception) { r.Clear(); }
            return r;
        }

        static int U16(byte[] d, int i) { return (d[i] << 8) | d[i + 1]; }
        static uint U32(byte[] d, int i) { return ((uint)d[i] << 24) | ((uint)d[i + 1] << 16) | ((uint)d[i + 2] << 8) | d[i + 3]; }

        public static FontFamily[] Families { get { Refresh(); lock (gate) return fams; } }

        public static FontFamily Find(string name)
        {
            foreach (FontFamily f in Families) if (string.Equals(f.Name, name, StringComparison.OrdinalIgnoreCase)) return f;
            return null;
        }

        public static bool IsPrivate(string name) { return Find(name) != null; }
    }

    // 글꼴에 어떤 글자가 들어 있는지 (글꼴 파일의 'cmap' 표)
    //  글꼴에 없는 글자(이모지·특수문자)는 다른 글꼴로 대신 그리려고 씀
    //  글꼴 폴더 것은 파일 내용에서, 설치된 것은 윈도우(GDI)에서 표를 받아 읽음. 못 읽으면 null (그때는 그려 보고 판단)
    internal sealed class GlyphCover
    {
        readonly int[] starts, ends;   // 들어 있는 글자 범위 (정렬, 겹치지 않음)
        GlyphCover(int[] s, int[] e) { starts = s; ends = e; }

        public bool Has(int cp)
        {
            int lo = 0, hi = starts.Length - 1;
            while (lo <= hi)
            {
                int mid = (lo + hi) >> 1;
                if (cp < starts[mid]) hi = mid - 1;
                else if (cp > ends[mid]) lo = mid + 1;
                else return true;
            }
            return false;
        }

        static readonly object gate = new object();
        static Dictionary<string, GlyphCover> privateFonts = new Dictionary<string, GlyphCover>(StringComparer.OrdinalIgnoreCase);
        static readonly Dictionary<string, GlyphCover> known = new Dictionary<string, GlyphCover>(StringComparer.OrdinalIgnoreCase);

        // 글꼴 폴더를 다시 읽었을 때 (이름 → 표)
        internal static void SetPrivate(Dictionary<string, GlyphCover> map)
        {
            lock (gate) { privateFonts = map; known.Clear(); }
        }

        public static GlyphCover For(FontFamily fam)
        {
            if (fam == null) return null;
            string name;
            try { name = fam.Name; } catch (Exception) { return null; }
            lock (gate)
            {
                GlyphCover c;
                if (known.TryGetValue(name, out c)) return c;
                if (privateFonts.TryGetValue(name, out c)) { known[name] = c; return c; }
            }
            GlyphCover r = OverlayFonts.IsPrivate(name) ? null : FromGdi(fam);
            lock (gate) known[name] = r;
            return r;
        }

        // 글꼴 파일 내용 (ttf·otf·ttc: 묶음이면 모두 합침)
        internal static GlyphCover FromFile(byte[] d)
        {
            try
            {
                List<int> offs = new List<int>();
                if (d.Length >= 12 && d[0] == 't' && d[1] == 't' && d[2] == 'c' && d[3] == 'f')
                {
                    int num = (int)U32(d, 8);
                    for (int i = 0; i < num && i < 64; i++) offs.Add((int)U32(d, 12 + i * 4));
                }
                else offs.Add(0);
                List<long> all = new List<long>();
                foreach (int off in offs)
                {
                    int numTables = U16(d, off + 4);
                    for (int i = 0; i < numTables; i++)
                    {
                        int rec = off + 12 + i * 16;
                        if (d[rec] != 'c' || d[rec + 1] != 'm' || d[rec + 2] != 'a' || d[rec + 3] != 'p') continue;
                        ReadCmap(d, (int)U32(d, rec + 8), all);
                    }
                }
                return Make(all);
            }
            catch (Exception) { return null; }
        }

        // 'cmap' 표만 담긴 내용 (GDI 에서 받은 것)
        internal static GlyphCover FromCmap(byte[] d)
        {
            try { List<long> all = new List<long>(); ReadCmap(d, 0, all); return Make(all); }
            catch (Exception) { return null; }
        }

        // 범위들 (시작 << 32 | 끝) 을 정렬해 합침. 하나도 없으면 null
        static GlyphCover Make(List<long> all)
        {
            if (all.Count == 0) return null;
            all.Sort();
            List<int> s = new List<int>(), e = new List<int>();
            foreach (long v in all)
            {
                int a = (int)(v >> 32), b = (int)(v & 0xFFFFFFFF);
                if (s.Count > 0 && a <= e[e.Count - 1] + 1) { if (b > e[e.Count - 1]) e[e.Count - 1] = b; }
                else { s.Add(a); e.Add(b); }
            }
            return new GlyphCover(s.ToArray(), e.ToArray());
        }

        static void Add(List<long> all, int a, int b) { if (a <= b) all.Add(((long)a << 32) | (uint)b); }

        // 유니코드 표 (3,10 / 0,x 의 12번 형식 → 모든 글자, 3,1 / 0,x 의 4번 형식 → 기본 글자)
        static void ReadCmap(byte[] d, int t, List<long> all)
        {
            int num = U16(d, t + 2);
            int f12 = -1, f4 = -1, f4sym = -1;
            for (int i = 0; i < num; i++)
            {
                int rec = t + 4 + i * 8;
                int plat = U16(d, rec), enc = U16(d, rec + 2);
                int sub = t + (int)U32(d, rec + 4);
                if (sub + 2 > d.Length) continue;
                int fmt = U16(d, sub);
                bool uni = plat == 0 || (plat == 3 && (enc == 1 || enc == 10));
                if (fmt == 12 && uni && (f12 < 0 || plat == 3)) f12 = sub;
                if (fmt == 4 && uni && (f4 < 0 || plat == 3)) f4 = sub;
                if (fmt == 4 && plat == 3 && enc == 0) f4sym = sub;
            }
            if (f4 < 0 && f12 < 0) f4 = f4sym;
            if (f4 >= 0) ReadFormat4(d, f4, all);
            if (f12 >= 0) ReadFormat12(d, f12, all);
        }

        static void ReadFormat4(byte[] d, int s, List<long> all)
        {
            int segX2 = U16(d, s + 6), seg = segX2 / 2;
            int endAt = s + 14, startAt = endAt + segX2 + 2, deltaAt = startAt + segX2, rangeAt = deltaAt + segX2;
            if (rangeAt + segX2 > d.Length) return;
            for (int i = 0; i < seg; i++)
            {
                int end = U16(d, endAt + i * 2), start = U16(d, startAt + i * 2);
                int delta = U16(d, deltaAt + i * 2), ro = U16(d, rangeAt + i * 2);
                if (start > end) continue;
                int runStart = -1;
                for (int c = start; c <= end && c < 0xFFFF; c++)
                {
                    int gid;
                    if (ro == 0) gid = (c + delta) & 0xFFFF;
                    else
                    {
                        int addr = rangeAt + i * 2 + ro + 2 * (c - start);
                        gid = addr + 1 < d.Length ? U16(d, addr) : 0;
                        if (gid != 0) gid = (gid + delta) & 0xFFFF;
                    }
                    if (gid != 0) { if (runStart < 0) runStart = c; }
                    else if (runStart >= 0) { Add(all, runStart, c - 1); runStart = -1; }
                }
                if (runStart >= 0) Add(all, runStart, Math.Min(end, 0xFFFE));
            }
        }

        static void ReadFormat12(byte[] d, int s, List<long> all)
        {
            long groups = U32(d, s + 12);
            for (long g = 0; g < groups && g < 200000; g++)
            {
                int at = s + 16 + (int)g * 12;
                if (at + 12 > d.Length) break;
                long a = U32(d, at), b = U32(d, at + 4), gid = U32(d, at + 8);
                if (gid == 0) a++;
                if (a > 0x10FFFF) continue;
                Add(all, (int)a, (int)Math.Min(b, 0x10FFFF));
            }
        }

        static int U16(byte[] d, int i) { return (d[i] << 8) | d[i + 1]; }
        static uint U32(byte[] d, int i) { return ((uint)d[i] << 24) | ((uint)d[i + 1] << 16) | ((uint)d[i + 2] << 8) | d[i + 3]; }

        [DllImport("gdi32.dll")] static extern IntPtr CreateCompatibleDC(IntPtr hdc);
        [DllImport("gdi32.dll")] static extern bool DeleteDC(IntPtr hdc);
        [DllImport("gdi32.dll")] static extern IntPtr SelectObject(IntPtr hdc, IntPtr obj);
        [DllImport("gdi32.dll")] static extern bool DeleteObject(IntPtr obj);
        [DllImport("gdi32.dll")] static extern uint GetFontData(IntPtr hdc, uint table, uint offset, byte[] buffer, uint length);

        // 설치된 글꼴: 윈도우에서 'cmap' 표를 받아 읽음 (윈도우가 아니거나 못 받으면 null)
        static GlyphCover FromGdi(FontFamily fam)
        {
            if (Environment.OSVersion.Platform != PlatformID.Win32NT) return null;
            IntPtr dc = IntPtr.Zero, hf = IntPtr.Zero, old = IntPtr.Zero;
            try
            {
                FontStyle st = fam.IsStyleAvailable(FontStyle.Regular) ? FontStyle.Regular : fam.IsStyleAvailable(FontStyle.Bold) ? FontStyle.Bold : FontStyle.Italic;
                using (Font f = new Font(fam, 32f, st, GraphicsUnit.Pixel)) hf = f.ToHfont();
                dc = CreateCompatibleDC(IntPtr.Zero);
                if (dc == IntPtr.Zero || hf == IntPtr.Zero) return null;
                old = SelectObject(dc, hf);
                const uint cmapTag = 0x70616D63;   // 'cmap' (윈도우는 거꾸로 적음)
                uint size = GetFontData(dc, cmapTag, 0, null, 0);
                if (size == 0xFFFFFFFF || size < 4 || size > 32 * 1024 * 1024) return null;
                byte[] buf = new byte[size];
                if (GetFontData(dc, cmapTag, 0, buf, size) != size) return null;
                return FromCmap(buf);
            }
            catch (Exception) { return null; }
            finally
            {
                if (dc != IntPtr.Zero) { if (old != IntPtr.Zero) SelectObject(dc, old); DeleteDC(dc); }
                if (hf != IntPtr.Zero) DeleteObject(hf);
            }
        }
    }
}
