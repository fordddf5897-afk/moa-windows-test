using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.IO;
using System.Runtime.InteropServices;

namespace WallpaperChanger
{
    // ------------------------------------------------------------------
    // 이 프로그램의 메모리 (작업 관리자의 "메모리" = 개인 작업 집합). 가벼워서 자주 불러도 됨
    //  개인 작업 집합은 Windows 10/11 22H2(2023년 9월 업데이트) 이후. 그 전이면 확정된 개인 메모리로 대신
    // ------------------------------------------------------------------
    public static class MemInfo
    {
        [StructLayout(LayoutKind.Sequential)]
        struct Counters
        {
            public int cb; public int PageFaultCount;
            public IntPtr PeakWorkingSetSize, WorkingSetSize, QuotaPeakPagedPoolUsage, QuotaPagedPoolUsage,
                          QuotaPeakNonPagedPoolUsage, QuotaNonPagedPoolUsage, PagefileUsage, PeakPagefileUsage, PrivateUsage, PrivateWorkingSetSize;
            public ulong SharedCommitUsage;
        }
        [DllImport("psapi.dll")] static extern bool GetProcessMemoryInfo(IntPtr process, ref Counters c, int size);
        [DllImport("kernel32.dll")] static extern IntPtr GetCurrentProcess();

        static int mode;   // 0 = 아직 모름, 1 = 개인 작업 집합 됨, 2 = 안 됨(확정 개인 메모리로), 3 = 아예 못 읽음

        // shown: 작업 관리자와 비슷한 값 / committed: 확정된 개인 메모리 (바이트). 못 읽으면 false
        public static bool Read(out long shown, out long committed)
        {
            shown = committed = 0;
            if (mode == 3) return false;
            try
            {
                Counters c = new Counters();
                if (mode != 2)
                {
                    c.cb = Marshal.SizeOf(typeof(Counters));
                    if (GetProcessMemoryInfo(GetCurrentProcess(), ref c, c.cb))
                    {
                        mode = 1;
                        committed = c.PrivateUsage.ToInt64();
                        shown = c.PrivateWorkingSetSize.ToInt64();
                        if (shown <= 0) shown = committed;
                        return true;
                    }
                    mode = 2;
                }
                c = new Counters();
                c.cb = (int)Marshal.OffsetOf(typeof(Counters), "PrivateWorkingSetSize");
                if (!GetProcessMemoryInfo(GetCurrentProcess(), ref c, c.cb)) return false;
                committed = c.PrivateUsage.ToInt64();
                shown = committed;
                return true;
            }
            catch (Exception) { mode = 3; return false; }
        }

        // 지금 메모리 (MB). 못 읽으면 -1
        public static long CurrentMB()
        {
            long shown, committed;
            return Read(out shown, out committed) ? shown / 1048576 : -1;
        }

        // 확정 메모리 (MB). 무엇을 만들 때 얼마나 늘었는지 재는 데 씀
        public static long PrivateMB()
        {
            long shown, committed;
            return Read(out shown, out committed) ? committed / 1048576 : -1;
        }

        public static string GrowText(long before)
        {
            long now = PrivateMB();
            return before >= 0 && now >= 0 ? " (메모리 +" + Math.Max(0, now - before) + "MB)" : "";
        }

        public static long LastPeakMB = -1;     // 직전 전환 때 최고 (전환 효과가 적음)
        public static DateTime LastPeakAt;

        // 바꾸는 중(준비 포함)인지: 메모리 나눠 보기는 조용할 때만 (6.7.1)
        public static int Changing;
        public static DateTime LastChangeStart = DateTime.MinValue, LastChangeEnd = DateTime.MinValue;
        public static bool Quiet
        {
            get
            {
                DateTime now = DateTime.Now;
                return Changing == 0 && (now - LastChangeEnd).TotalSeconds >= 6 && (now - LastChangeStart).TotalSeconds >= 10;
            }
        }

        // 이 프로그램이 지금까지 쓴 CPU 시간 (모든 스레드)
        public static TimeSpan ProcessCpu()
        {
            try { using (System.Diagnostics.Process p = System.Diagnostics.Process.GetCurrentProcess()) return p.TotalProcessorTime; }
            catch (Exception) { return TimeSpan.Zero; }
        }

        // 두 시점 사이 CPU 평균 (PC 전체 대비 %)
        public static string CpuText(TimeSpan cpu0, double wallMs)
        {
            if (cpu0 == TimeSpan.Zero || wallMs <= 0) return "";
            double pct = (ProcessCpu() - cpu0).TotalMilliseconds / wallMs / Environment.ProcessorCount * 100;
            return pct >= 0 ? ", 프로그램 CPU 평균 " + pct.ToString("0") + "%" : "";
        }
    }

    // ------------------------------------------------------------------
    // 메모리 나눠 보기 (6.7.1): 10분마다(처음은 2분 뒤) 바꾸지 않는 조용한 때 기록에 한 줄.
    //  .NET(관리) · 윈도우 힙 · 그 밖(그래픽카드 드라이버·윈도우 영상 풀기 부품·스레드 등)으로 나누고,
    //  재생 중인 화면이 들고 있는 것(GIF 장면·영상 장면·화면 사본·꾸미기 판)과 그래픽카드 메모리를 같이
    // ------------------------------------------------------------------
    public static class MemReport
    {
        [StructLayout(LayoutKind.Sequential)] struct HeapSummaryInfo { public int cb; public UIntPtr cbAllocated, cbCommitted, cbReserved, cbMaxReserve; }
        [DllImport("kernel32.dll")] static extern int GetProcessHeaps(int count, IntPtr[] heaps);
        [DllImport("kernel32.dll")] static extern bool HeapSummary(IntPtr heap, int flags, ref HeapSummaryInfo s);

        static bool heapBroken, perfBroken;
        static System.Diagnostics.PerformanceCounter netCommitted, netHeaps, netLoh;

        static long MB(long b) { return b / 1048576; }

        // 윈도우 힙 (확정된 바이트). 못 읽으면 -1
        static long NativeHeaps(out int count)
        {
            count = 0;
            if (heapBroken) return -1;
            try
            {
                int n = GetProcessHeaps(0, null);
                if (n <= 0) return -1;
                IntPtr[] hs = new IntPtr[n + 8];
                n = GetProcessHeaps(hs.Length, hs);
                long sum = 0;
                for (int i = 0; i < n && i < hs.Length; i++)
                {
                    HeapSummaryInfo h = new HeapSummaryInfo();
                    h.cb = Marshal.SizeOf(typeof(HeapSummaryInfo));
                    if (HeapSummary(hs[i], 0, ref h)) { sum += (long)h.cbCommitted.ToUInt64(); count++; }
                }
                return sum;
            }
            catch (Exception) { heapBroken = true; return -1; }
        }

        // .NET 관리 메모리 (성능 카운터: 확정 · 힙 안 · 큰 객체 영역). 못 읽으면 false
        static bool NetCounters(out long committed, out long heaps, out long loh)
        {
            committed = heaps = loh = 0;
            if (perfBroken) return false;
            try
            {
                if (netCommitted == null)
                {
                    string inst = null;
                    int pid;
                    string name;
                    using (System.Diagnostics.Process me = System.Diagnostics.Process.GetCurrentProcess()) { pid = me.Id; name = me.ProcessName; }
                    System.Diagnostics.PerformanceCounterCategory cat = new System.Diagnostics.PerformanceCounterCategory(".NET CLR Memory");
                    foreach (string i in cat.GetInstanceNames())
                    {
                        if (i != name && !i.StartsWith(name + "#", StringComparison.OrdinalIgnoreCase)) continue;
                        using (System.Diagnostics.PerformanceCounter pc = new System.Diagnostics.PerformanceCounter(".NET CLR Memory", "Process ID", i, true))
                            if (pc.RawValue == pid) { inst = i; break; }
                    }
                    if (inst == null) { perfBroken = true; return false; }
                    netCommitted = new System.Diagnostics.PerformanceCounter(".NET CLR Memory", "# Total committed Bytes", inst, true);
                    netHeaps = new System.Diagnostics.PerformanceCounter(".NET CLR Memory", "# Bytes in all Heaps", inst, true);
                    netLoh = new System.Diagnostics.PerformanceCounter(".NET CLR Memory", "Large Object Heap size", inst, true);
                }
                committed = netCommitted.RawValue;
                heaps = netHeaps.RawValue;
                loh = netLoh.RawValue;
                return committed > 0;
            }
            catch (Exception) { perfBroken = true; return false; }
        }

        public static string Line(bool quiet)
        {
            long shown, priv;
            if (!MemInfo.Read(out shown, out priv)) return "메모리 나눠 보기: 메모리를 읽지 못함";
            long netC, netH, netL;
            bool net = NetCounters(out netC, out netH, out netL);
            long gcNow = GC.GetTotalMemory(false);
            int heapCount;
            long heaps = NativeHeaps(out heapCount);
            int threads = 0;
            try { using (System.Diagnostics.Process me = System.Diagnostics.Process.GetCurrentProcess()) threads = me.Threads.Count; } catch (Exception) { }
            long netPart = net ? netC : gcNow;
            long rest = priv - netPart - Math.Max(0, heaps);
            MemStat st = GifAnimator.Current != null ? GifAnimator.Current.Stats() : new MemStat();
            long vl = 0, vs = 0;
            IntPtr dev = GpuView.Device != IntPtr.Zero ? GpuView.Device : FxDev.Dev;
            long vb;
            bool vm = D3D.VideoMemory(dev, out vl, out vs, out vb);
            return "메모리 나눠 보기" + (quiet ? "" : " (바꾸는 중)") + ": 작업 관리자 " + MB(shown) + "MB · 확정 " + MB(priv) + "MB = " +
                   ".NET " + MB(netPart) + "MB" + (net ? "(쓰는 중 " + MB(netH) + " · 큰 객체 " + MB(netL) + ")" : "(쓰는 중 " + MB(gcNow) + ")") +
                   (heaps >= 0 ? " + 윈도우 힙 " + MB(heaps) + "MB(" + heapCount + "개)" : "") +
                   " + 그 밖 " + MB(Math.Max(0, rest)) + "MB(그래픽카드 드라이버·윈도우 영상 풀기 부품·스레드 " + threads + "개 등)" +
                   " / 화면들이 들고 있는 것: GIF 장면 " + MB(st.Gif) + "MB" + (st.GifGpu > 0 ? "(그래픽카드에 " + MB(st.GifGpu) + "MB)" : "") + " · 영상 미리 풀어 둔 장면 " + MB(st.Video) + "MB(영상 풀기 CPU " + VideoFeed.Live + "개 · 그래픽카드 " + GpuVideoFeed.OnGpuCount + "개)" +
                   " · 화면 사본 " + MB(st.Screen) + "MB · 꾸미기 판 " + MB(st.Overlay) + "MB" +
                   (vm ? " / 그래픽카드 메모리: 전용 " + MB(vl) + "MB(한도 " + MB(vb) + ") · 공유 " + MB(vs) + "MB" + (GpuVideo.Tight ? " · 빠듯해서 영상은 CPU" : "") : "") +
                   (st.States.Count > 0 ? " / " + string.Join(", ", st.States.ToArray()) : "");
        }
    }

    [StructLayout(LayoutKind.Sequential)]
    public struct RECT { public int Left; public int Top; public int Right; public int Bottom; }

    public enum DesktopWallpaperPosition { Center = 0, Tile = 1, Stretch = 2, Fit = 3, Fill = 4, Span = 5 }

    // Windows 8+ 의 모니터별 바탕화면 COM 인터페이스 (ShObjIdl_core.h 순서 그대로)
    [ComImport, Guid("B92B56A9-8B55-4E14-9A89-0199BBB6F93B"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    public interface IDesktopWallpaper
    {
        void SetWallpaper([MarshalAs(UnmanagedType.LPWStr)] string monitorID, [MarshalAs(UnmanagedType.LPWStr)] string wallpaper);
        [return: MarshalAs(UnmanagedType.LPWStr)]
        string GetWallpaper([MarshalAs(UnmanagedType.LPWStr)] string monitorID);
        [return: MarshalAs(UnmanagedType.LPWStr)]
        string GetMonitorDevicePathAt(uint monitorIndex);
        uint GetMonitorDevicePathCount();
        RECT GetMonitorRECT([MarshalAs(UnmanagedType.LPWStr)] string monitorID);
        void SetBackgroundColor(uint color);
        uint GetBackgroundColor();
        void SetPosition(DesktopWallpaperPosition position);
        DesktopWallpaperPosition GetPosition();
        void SetSlideshow(IntPtr items);
        IntPtr GetSlideshow();
        void SetSlideshowOptions(int options, uint slideshowTick);
        void GetSlideshowOptions(out int options, out uint slideshowTick);
        void AdvanceSlideshow([MarshalAs(UnmanagedType.LPWStr)] string monitorID, int direction);
        int GetStatus();
        void Enable([MarshalAs(UnmanagedType.Bool)] bool enable);
    }

    [ComImport, Guid("C2CF3110-460E-4fc1-B9D0-8A1C0C9CC4BD")]
    public class DesktopWallpaperCoClass { }

    public class MonitorInfo
    {
        public int Index;
        public string Id;
        public int X;
        public int Y;
        public int Width;
        public int Height;
    }

    public static class Desktop
    {
        [DllImport("user32.dll")]
        static extern bool SetProcessDPIAware();

        [DllImport("user32.dll")]
        static extern bool SetProcessDpiAwarenessContext(IntPtr value);

        [DllImport("user32.dll")]
        static extern bool AllowSetForegroundWindow(int processId);

        // 다른 프로세스(트레이)가 설정 창을 맨 앞으로 띄울 수 있게 허락
        public static void AllowAnyForeground()
        {
            try { AllowSetForegroundWindow(-1); } catch (Exception) { }
        }

        static bool dpiDone;

        // 고해상도(배율 125%, 150% 등) 모니터에서도 실제 픽셀 크기를 얻기 위해
        public static void EnableDpiAwareness()
        {
            if (dpiDone) return;
            dpiDone = true;
            try { if (SetProcessDpiAwarenessContext(new IntPtr(-4))) return; } catch (Exception) { }
            try { SetProcessDPIAware(); } catch (Exception) { }
        }

        static IDesktopWallpaper Create()
        {
            return (IDesktopWallpaper)new DesktopWallpaperCoClass();
        }

        // 연결된 모니터 목록. 왼쪽 -> 오른쪽, 위 -> 아래 순서로 1번부터 번호를 붙입니다.
        public static MonitorInfo[] GetMonitors()
        {
            EnableDpiAwareness();
            IDesktopWallpaper wp = Create();
            List<MonitorInfo> list = new List<MonitorInfo>();
            try
            {
                uint count = wp.GetMonitorDevicePathCount();
                for (uint i = 0; i < count; i++)
                {
                    string id;
                    RECT r;
                    try
                    {
                        id = wp.GetMonitorDevicePathAt(i);
                        r = wp.GetMonitorRECT(id);
                    }
                    catch (Exception) { continue; }   // 연결이 끊긴 모니터
                    int w = r.Right - r.Left;
                    int h = r.Bottom - r.Top;
                    if (string.IsNullOrEmpty(id) || w <= 0 || h <= 0) continue;
                    MonitorInfo m = new MonitorInfo();
                    m.Id = id; m.X = r.Left; m.Y = r.Top; m.Width = w; m.Height = h;
                    list.Add(m);
                }
            }
            finally { Marshal.ReleaseComObject(wp); }

            list.Sort(delegate (MonitorInfo a, MonitorInfo b)
            {
                return a.X != b.X ? a.X.CompareTo(b.X) : a.Y.CompareTo(b.Y);
            });
            for (int k = 0; k < list.Count; k++) list[k].Index = k + 1;
            return list.ToArray();
        }

        // monitorId 가 null 이면 모든 모니터
        public static void SetWallpaper(string monitorId, string path)
        {
            IDesktopWallpaper wp = Create();
            try
            {
                // 이미지를 모니터 크기에 딱 맞게 만들어 넣으므로 "채우기"로 고정
                if (wp.GetPosition() != DesktopWallpaperPosition.Fill)
                    wp.SetPosition(DesktopWallpaperPosition.Fill);
                wp.SetWallpaper(monitorId, path);
            }
            finally { Marshal.ReleaseComObject(wp); }
        }
    }

    public static class Renderer
    {
        const int ExifOrientationId = 0x0112;

        // EXIF 회전값(1~8)을 읽습니다. 휴대폰 사진이 옆으로 누워 보이는 문제를 막기 위해.
        static int GetExifOrientation(Image img)
        {
            foreach (int id in img.PropertyIdList)
            {
                if (id != ExifOrientationId) continue;
                PropertyItem p = img.GetPropertyItem(ExifOrientationId);
                if (p.Value == null || p.Value.Length < 2) return 1;
                int v = BitConverter.ToUInt16(p.Value, 0);
                if (v < 1 || v > 8) v = (p.Value[0] << 8) | p.Value[1];   // 바이트 순서가 반대인 경우
                return (v >= 1 && v <= 8) ? v : 1;
            }
            return 1;
        }

        static RotateFlipType ToRotateFlip(int orientation)
        {
            switch (orientation)
            {
                case 2: return RotateFlipType.RotateNoneFlipX;
                case 3: return RotateFlipType.Rotate180FlipNone;
                case 4: return RotateFlipType.Rotate180FlipX;
                case 5: return RotateFlipType.Rotate90FlipX;
                case 6: return RotateFlipType.Rotate90FlipNone;
                case 7: return RotateFlipType.Rotate270FlipX;
                case 8: return RotateFlipType.Rotate270FlipNone;
                default: return RotateFlipType.RotateNoneFlipNone;
            }
        }

        // 회전을 반영한 [가로, 세로]. 픽셀 전체를 읽지 않아서 빠릅니다.
        public static int[] GetOrientedSize(string path)
        {
            if (Photos.IsVideo(path))
            {
                int w, h; double sec; string err;
                if (Media.Video == null || !Media.Video.Probe(VideoClips.FileOf(path), out w, out h, out sec, out err))
                    throw new IOException("영상을 열 수 없음");
                return new int[] { w, h };
            }
            // 6.7.9: 전에 확인한 파일이면 기억한 크기 (경로·수정 시각·크기가 같을 때만)
            FileFacts.Stamp stamp = FileFacts.StampOf(path);
            int kw, kh, krot; double ksec;
            if (FileFacts.TryGet(stamp, out kw, out kh, out ksec, out krot)) return new int[] { kw, kh };
            int[] wh = GifHeaderSize(path);   // GIF 는 맨 앞 몇 바이트만 (전체를 풀지 않음)
            if (wh == null) wh = ReadOrientedSize(path);
            FileFacts.Put(stamp, wh[0], wh[1], 0, 0);
            return wh;
        }

        static int[] ReadOrientedSize(string path)
        {
            using (FileStream fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
            using (Image img = Image.FromStream(fs, false, false))
            {
                int o = GetExifOrientation(img);
                if (o >= 5) return new int[] { img.Height, img.Width };
                return new int[] { img.Width, img.Height };
            }
        }

        // 6.7.9: GIF 크기를 파일 맨 앞의 '화면 크기'(6~9번째 바이트)로. GDI+ 가 알려 주는 크기와 같은 값
        //  (예전엔 GDI+ 가 GIF 전체를 훑느라 한 장에 1~2초씩 걸리기도 했음)
        //  크기가 0이거나, 첫 장면이 그 크기를 넘거나, 모양이 이상하면 null → 예전처럼 GDI+ 로 읽음
        internal static int[] GifHeaderSize(string path)
        {
            if (!path.EndsWith(".gif", StringComparison.OrdinalIgnoreCase)) return null;
            try
            {
                using (FileStream fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete, 4096))
                {
                    byte[] b = new byte[13];
                    if (ReadFully(fs, b) < b.Length) return null;
                    if (b[0] != 'G' || b[1] != 'I' || b[2] != 'F' || b[3] != '8' || (b[4] != '7' && b[4] != '9') || b[5] != 'a') return null;
                    int w = b[6] | (b[7] << 8), h = b[8] | (b[9] << 8);
                    if (w <= 0 || h <= 0) return null;
                    if ((b[10] & 0x80) != 0) fs.Seek(3L << ((b[10] & 7) + 1), SeekOrigin.Current);   // 전체 색 표 건너뜀
                    for (int guard = 0; guard < 256; guard++)
                    {
                        int t = fs.ReadByte();
                        if (t == 0x21)   // 확장 블록 (반복 횟수·설명 등): 건너뜀
                        {
                            if (fs.ReadByte() < 0 || !SkipSubBlocks(fs)) return null;
                            continue;
                        }
                        if (t != 0x2C) return null;   // 첫 장면이 아니면(끝·이상한 값) 예전 방식으로
                        byte[] d = new byte[8];
                        if (ReadFully(fs, d) < d.Length) return null;
                        int left = d[0] | (d[1] << 8), top = d[2] | (d[3] << 8), fw = d[4] | (d[5] << 8), fh = d[6] | (d[7] << 8);
                        if (left + fw > w || top + fh > h) return null;
                        return new int[] { w, h };
                    }
                    return null;
                }
            }
            catch (Exception) { return null; }
        }

        static int ReadFully(Stream s, byte[] buf)
        {
            int got = 0;
            while (got < buf.Length)
            {
                int n = s.Read(buf, got, buf.Length - got);
                if (n <= 0) break;
                got += n;
            }
            return got;
        }

        static bool SkipSubBlocks(Stream s)
        {
            for (int guard = 0; guard < 1000000; guard++)
            {
                int n = s.ReadByte();
                if (n < 0) return false;
                if (n == 0) return true;
                s.Seek(n, SeekOrigin.Current);
            }
            return false;
        }

        // 6.7.10: 장면이 여럿인 GIF 에서 첫 장면까지만 떼어 낸 한 장짜리 GIF (머리 + 색 표 + 첫 장면 앞 확장 블록 + 첫 장면 + 끝 표시).
        //  윈도우 GDI+ 로 맞춰 보니 첫 장면이 화면 전체를 덮고 전체 색 표가 있을 때만 통째로 읽은 첫 장면과 픽셀이 같음
        //  (첫 장면이 화면 일부만 덮거나 전체 색 표가 없으면 GDI+ 가 남은 곳을 다르게 채움) → 그런 GIF·장면이 하나뿐인 GIF·
        //  모양이 이상한 GIF 는 null → 예전처럼 통째로 읽음
        internal static byte[] GifFirstFrameBytes(string path)
        {
            if (!path.EndsWith(".gif", StringComparison.OrdinalIgnoreCase)) return null;
            try
            {
                using (FileStream fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete, 65536))
                using (MemoryStream outp = new MemoryStream())
                {
                    byte[] b = new byte[13];
                    if (ReadFully(fs, b) < b.Length) return null;
                    if (b[0] != 'G' || b[1] != 'I' || b[2] != 'F' || b[3] != '8' || (b[4] != '7' && b[4] != '9') || b[5] != 'a') return null;
                    int w = b[6] | (b[7] << 8), h = b[8] | (b[9] << 8);
                    if (w <= 0 || h <= 0) return null;
                    if ((b[10] & 0x80) == 0) return null;   // 전체 색 표가 없음
                    outp.Write(b, 0, b.Length);
                    if (!CopyBytes(fs, outp, 3 << ((b[10] & 7) + 1))) return null;   // 전체 색 표
                    for (int guard = 0; guard < 256; guard++)
                    {
                        int t = fs.ReadByte();
                        if (t == 0x21)   // 확장 블록 (투명색·멈춤 시간 등): 첫 장면에 필요하니 그대로
                        {
                            int label = fs.ReadByte();
                            if (label < 0) return null;
                            outp.WriteByte(0x21);
                            outp.WriteByte((byte)label);
                            if (!CopySubBlocks(fs, outp)) return null;
                            continue;
                        }
                        if (t != 0x2C) return null;
                        byte[] d = new byte[9];
                        if (ReadFully(fs, d) < d.Length) return null;
                        int left = d[0] | (d[1] << 8), top = d[2] | (d[3] << 8), fw = d[4] | (d[5] << 8), fh = d[6] | (d[7] << 8);
                        if (left != 0 || top != 0 || fw != w || fh != h) return null;   // 첫 장면이 화면 전체를 덮어야 함
                        outp.WriteByte(0x2C);
                        outp.Write(d, 0, d.Length);
                        if ((d[8] & 0x80) != 0 && !CopyBytes(fs, outp, 3 << ((d[8] & 7) + 1))) return null;   // 이 장면 색 표
                        int lzw = fs.ReadByte();
                        if (lzw < 0) return null;
                        outp.WriteByte((byte)lzw);
                        if (!CopySubBlocks(fs, outp)) return null;
                        int next = fs.ReadByte();
                        if (next < 0 || next == 0x3B) return null;   // 장면이 하나뿐: 떼어 낼 것이 없음
                        outp.WriteByte(0x3B);
                        return outp.ToArray();
                    }
                    return null;
                }
            }
            catch (Exception) { return null; }
        }

        static bool CopyBytes(Stream s, Stream outp, int count)
        {
            byte[] buf = new byte[count];
            if (ReadFully(s, buf) < count) return false;
            outp.Write(buf, 0, count);
            return true;
        }

        static bool CopySubBlocks(Stream s, Stream outp)
        {
            byte[] buf = new byte[255];
            for (int guard = 0; guard < 10000000; guard++)
            {
                int n = s.ReadByte();
                if (n < 0) return false;
                outp.WriteByte((byte)n);
                if (n == 0) return true;
                int got = 0;
                while (got < n)
                {
                    int r = s.Read(buf, got, n - got);
                    if (r <= 0) return false;
                    got += r;
                }
                outp.Write(buf, 0, n);
            }
            return false;
        }

        public static Bitmap LoadOriented(string path)
        {
            // 6.7.10: 장면이 여럿인 GIF 는 첫 장면까지만 읽음 (그림에는 첫 장면만 씀).
            //  로그인 직후 큰 GIF(11~20MB) 를 통째로 디스크에서 읽느라 '그림' 이 6초 넘게 걸리던 것.
            //  GDI+ 가 못 읽으면 예전처럼 통째로
            byte[] first = GifFirstFrameBytes(path);
            if (first != null)
            {
                try { return LoadOrientedBytes(first); }
                catch (Exception) { }
            }
            return LoadOrientedBytes(File.ReadAllBytes(path));   // 원본 파일을 잠그지 않도록 메모리로 읽기
        }

        static Bitmap LoadOrientedBytes(byte[] bytes)
        {
            using (MemoryStream ms = new MemoryStream(bytes))
            using (Image img = Image.FromStream(ms))
            {
                int o = GetExifOrientation(img);
                Bitmap bmp = new Bitmap(img);
                RotateFlipType rf = ToRotateFlip(o);
                if (rf != RotateFlipType.RotateNoneFlipNone) bmp.RotateFlip(rf);
                return bmp;
            }
        }

        static double Clamp01(double v)
        {
            if (double.IsNaN(v)) return 0.5;
            return v < 0 ? 0 : (v > 1 ? 1 : v);
        }

        // 원본에서 화면 비율만큼 잘라낼 영역.
        // focusX/focusY(0~1) 지점이 가능한 한 가운데에 오도록 잡습니다. (0,0)=왼쪽 위, (0.5,0.5)=가운데
        public static Rectangle CropRect(int srcW, int srcH, int dstW, int dstH, double focusX, double focusY)
        {
            double fx = Clamp01(focusX), fy = Clamp01(focusY);
            double srcAspect = (double)srcW / srcH;
            double dstAspect = (double)dstW / dstH;
            int cw, ch;
            if (srcAspect > dstAspect) { ch = srcH; cw = (int)Math.Round(srcH * dstAspect); }
            else { cw = srcW; ch = (int)Math.Round(srcW / dstAspect); }
            cw = Math.Max(1, Math.Min(cw, srcW));
            ch = Math.Max(1, Math.Min(ch, srcH));
            int x = (int)Math.Round(fx * srcW - cw / 2.0);
            int y = (int)Math.Round(fy * srcH - ch / 2.0);
            x = Math.Max(0, Math.Min(x, srcW - cw));
            y = Math.Max(0, Math.Min(y, srcH - ch));
            return new Rectangle(x, y, cw, ch);
        }

        static void HighQuality(Graphics g)
        {
            g.InterpolationMode = InterpolationMode.HighQualityBicubic;
            g.SmoothingMode = SmoothingMode.HighQuality;
            g.PixelOffsetMode = PixelOffsetMode.HighQuality;
            g.CompositingQuality = CompositingQuality.HighQuality;
        }

        static void Draw(Graphics g, Image img, Rectangle dst, Rectangle src)
        {
            using (ImageAttributes attrs = new ImageAttributes())
            {
                attrs.SetWrapMode(WrapMode.TileFlipXY);   // 가장자리에 생기는 얇은 테두리 방지
                g.DrawImage(img, dst, src.X, src.Y, src.Width, src.Height, GraphicsUnit.Pixel, attrs);
            }
        }

        static void DrawBackground(Graphics g, Bitmap img, int w, int h, string background)
        {
            if (string.IsNullOrEmpty(background) || string.Equals(background, "Blur", StringComparison.OrdinalIgnoreCase))
            {
                // 아주 작게 줄였다가 다시 키우면 부드럽게 흐려진 배경이 됩니다.
                Rectangle crop = CropRect(img.Width, img.Height, w, h, 0.5, 0.5);
                int sw = Math.Max(4, w / 48), sh = Math.Max(4, h / 48);
                using (Bitmap small = new Bitmap(sw, sh, PixelFormat.Format24bppRgb))
                {
                    using (Graphics sg = Graphics.FromImage(small))
                    {
                        HighQuality(sg);
                        Draw(sg, img, new Rectangle(0, 0, sw, sh), crop);
                    }
                    Draw(g, small, new Rectangle(0, 0, w, h), new Rectangle(0, 0, sw, sh));
                }
                using (SolidBrush dim = new SolidBrush(Color.FromArgb(90, 0, 0, 0)))
                    g.FillRectangle(dim, 0, 0, w, h);
            }
            else
            {
                Color c;
                try { c = ColorTranslator.FromHtml(background); } catch (Exception) { c = Color.Black; }
                g.Clear(c);
            }
        }

        // 움직이는 GIF 용: 사진 없이 배경만 (투명한 부분 뒤에 깔림). Crop 은 검은 바탕
        public static Bitmap RenderBackground(Bitmap img, int width, int height, string mode, string background)
        {
            Bitmap canvas = new Bitmap(width, height, PixelFormat.Format24bppRgb);
            if (string.Equals(mode, "Fit", StringComparison.OrdinalIgnoreCase))
                using (Graphics g = Graphics.FromImage(canvas))
                {
                    HighQuality(g);
                    DrawBackground(g, img, width, height, background);
                }
            return canvas;
        }

        // 화면에서 사진이 차지하는 곳(dest)과 사진에서 쓰는 곳(src). RenderBitmap 과 같은 계산
        public static void Placement(int imgW, int imgH, int width, int height, string mode, double focusX, double focusY,
                                     out Rectangle dest, out Rectangle src)
        {
            if (string.Equals(mode, "Fit", StringComparison.OrdinalIgnoreCase))
            {
                double scale = Math.Min((double)width / imgW, (double)height / imgH);
                int w = Math.Max(1, (int)Math.Round(imgW * scale));
                int h = Math.Max(1, (int)Math.Round(imgH * scale));
                dest = new Rectangle((width - w) / 2, (height - h) / 2, w, h);
                src = new Rectangle(0, 0, imgW, imgH);
            }
            else
            {
                dest = new Rectangle(0, 0, width, height);
                src = CropRect(imgW, imgH, width, height, focusX, focusY);
            }
        }

        public static void SaveJpeg(Bitmap bmp, string path, int quality)
        {
            ImageCodecInfo codec = null;
            foreach (ImageCodecInfo c in ImageCodecInfo.GetImageEncoders())
                if (c.MimeType == "image/jpeg") codec = c;
            string tmp = path + ".tmp";
            using (EncoderParameters ps = new EncoderParameters(1))
            {
                ps.Param[0] = new EncoderParameter(System.Drawing.Imaging.Encoder.Quality, (long)quality);
                bmp.Save(tmp, codec, ps);
            }
            if (File.Exists(path)) File.Delete(path);
            File.Move(tmp, path);
        }

        // 미리보기용: 회전을 반영하고 긴 변을 maxSide 이하로 줄인 사진
        public static Bitmap LoadPreview(string path, int maxSide)
        {
            Bitmap full = LoadOriented(path);
            double s = Math.Min(1.0, (double)maxSide / Math.Max(full.Width, full.Height));
            if (s >= 1.0) return full;
            int w = Math.Max(1, (int)Math.Round(full.Width * s));
            int h = Math.Max(1, (int)Math.Round(full.Height * s));
            Bitmap small = new Bitmap(w, h, PixelFormat.Format24bppRgb);
            using (Graphics g = Graphics.FromImage(small))
            {
                HighQuality(g);
                Draw(g, full, new Rectangle(0, 0, w, h), new Rectangle(0, 0, full.Width, full.Height));
            }
            full.Dispose();
            return small;
        }

        // mode: "Crop" = 화면을 꽉 채우고 넘치는 부분을 자름 / "Fit" = 사진 전체를 보이고 남는 곳은 배경
        // background: "Blur" 또는 "#RRGGBB"
        public static Bitmap RenderBitmap(Bitmap img, int width, int height, string mode,
                                          double focusX, double focusY, string background)
        {
            Bitmap canvas = new Bitmap(width, height, PixelFormat.Format24bppRgb);
            using (Graphics g = Graphics.FromImage(canvas))
            {
                HighQuality(g);
                if (string.Equals(mode, "Fit", StringComparison.OrdinalIgnoreCase))
                {
                    DrawBackground(g, img, width, height, background);
                    double scale = Math.Min((double)width / img.Width, (double)height / img.Height);
                    int w = Math.Max(1, (int)Math.Round(img.Width * scale));
                    int h = Math.Max(1, (int)Math.Round(img.Height * scale));
                    Draw(g, img, new Rectangle((width - w) / 2, (height - h) / 2, w, h),
                         new Rectangle(0, 0, img.Width, img.Height));
                }
                else
                {
                    Rectangle crop = CropRect(img.Width, img.Height, width, height, focusX, focusY);
                    Draw(g, img, new Rectangle(0, 0, width, height), crop);
                }
            }
            return canvas;
        }

        public static void Render(string src, string dst, int width, int height, string mode,
                                  double focusX, double focusY, string background, int quality)
        {
            using (Bitmap img = LoadOriented(src))
            using (Bitmap canvas = RenderBitmap(img, width, height, mode, focusX, focusY, background))
            {
                SaveJpeg(canvas, dst, quality);
            }
        }

        // ---------------- 여러 장 나란히 ----------------
        // 모니터가 가로면 좌우로, 세로면 위아래로 count 칸. 칸 사이 간격 gap(px)
        public static Rectangle[] TileRects(int width, int height, int count, int gap)
        {
            bool horizontal = width >= height;
            int length = horizontal ? width : height;
            gap = Math.Max(0, Math.Min(gap, (length - count) / Math.Max(1, count - 1)));
            int total = length - gap * (count - 1);
            Rectangle[] rects = new Rectangle[count];
            for (int i = 0; i < count; i++)
            {
                int a = (int)Math.Round((double)total * i / count);
                int b = (int)Math.Round((double)total * (i + 1) / count);
                int pos = a + gap * i;
                rects[i] = horizontal ? new Rectangle(pos, 0, b - a, height) : new Rectangle(0, pos, width, b - a);
            }
            return rects;
        }

        // 칸마다 효과용: 화면을 빈틈없이 칸 수만큼 나눔 (칸 사이 틈은 양쪽 칸이 반씩 가짐)
        public static Rectangle[] CoverRects(int width, int height, int count, int gap)
        {
            Rectangle[] t = TileRects(width, height, count, gap);
            bool horizontal = width >= height;
            Rectangle[] r = new Rectangle[count];
            int prev = 0;
            for (int i = 0; i < count; i++)
            {
                int end = i == count - 1 ? (horizontal ? width : height)
                        : (horizontal ? (t[i].Right + t[i + 1].Left) / 2 : (t[i].Bottom + t[i + 1].Top) / 2);
                r[i] = horizontal ? new Rectangle(prev, 0, end - prev, height) : new Rectangle(0, prev, width, end - prev);
                prev = end;
            }
            return r;
        }

        // 사진 모양에 맞춰 자동으로 몇 장 넣을지 (2~5)
        public static int AutoTileCount(int monitorW, int monitorH, int photoW, int photoH)
        {
            bool horizontal = monitorW >= monitorH;
            double mon = horizontal ? (double)monitorW / monitorH : (double)monitorH / monitorW;
            double photo = horizontal ? (double)photoW / photoH : (double)photoH / photoW;
            int n = (int)Math.Round(mon / Math.Max(0.05, photo));
            return Math.Max(2, Math.Min(5, n));
        }

        public static Color GapColor(string background)
        {
            Color c = Color.Black;
            if (!string.IsNullOrEmpty(background) && background.Length == 7 && background[0] == '#')
            {
                try { c = ColorTranslator.FromHtml(background); } catch (Exception) { }
            }
            return c;
        }

        static void DrawCropped(Graphics g, Bitmap img, Rectangle rect, double focusX, double focusY)
        {
            if (rect.Width <= 0 || rect.Height <= 0) return;
            Draw(g, img, rect, CropRect(img.Width, img.Height, rect.Width, rect.Height, focusX, focusY));
        }

        public static Bitmap RenderCollageBitmap(IList<Bitmap> images, int width, int height, int gap,
                                                 double focusX, double focusY, string background)
        {
            Bitmap canvas = new Bitmap(width, height, PixelFormat.Format24bppRgb);
            using (Graphics g = Graphics.FromImage(canvas))
            {
                HighQuality(g);
                g.Clear(GapColor(background));
                Rectangle[] rects = TileRects(width, height, images.Count, gap);
                for (int i = 0; i < images.Count; i++) DrawCropped(g, images[i], rects[i], focusX, focusY);
            }
            return canvas;
        }

        // 큰 사진 여러 장을 한꺼번에 메모리에 올리지 않도록 한 장씩 그림
        public static void RenderCollage(string[] sources, string dst, int width, int height, int gap,
                                         double focusX, double focusY, string background, int quality)
        {
            using (Bitmap canvas = new Bitmap(width, height, PixelFormat.Format24bppRgb))
            {
                using (Graphics g = Graphics.FromImage(canvas))
                {
                    HighQuality(g);
                    g.Clear(GapColor(background));
                    Rectangle[] rects = TileRects(width, height, sources.Length, gap);
                    for (int i = 0; i < sources.Length; i++)
                    {
                        using (Bitmap img = LoadOriented(sources[i])) DrawCropped(g, img, rects[i], focusX, focusY);
                    }
                }
                SaveJpeg(canvas, dst, quality);
            }
        }
    }

    // "Top", "위쪽", "50,30" 같은 값을 (가로 0~1, 세로 0~1)로
    public static class FocusParser
    {
        static readonly string[] Names = {
            "center", "middle", "가운데", "top", "위", "위쪽", "bottom", "아래", "아래쪽",
            "left", "왼쪽", "right", "오른쪽", "topleft", "topright", "bottomleft", "bottomright" };
        static readonly double[] Xs = { 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0, 0, 1, 1, 0, 1, 0, 1 };
        static readonly double[] Ys = { 0.5, 0.5, 0.5, 0, 0, 0, 1, 1, 1, 0.5, 0.5, 0.5, 0.5, 0, 0, 1, 1 };

        public static bool TryParse(string value, out double fx, out double fy)
        {
            fx = 0.5; fy = 0.5;
            if (string.IsNullOrEmpty(value)) return false;
            string v = value.Trim().ToLowerInvariant().Replace(" ", "").Replace("_", "").Replace("-", "").Replace("%", "");
            for (int i = 0; i < Names.Length; i++)
                if (Names[i] == v) { fx = Xs[i]; fy = Ys[i]; return true; }
            string[] parts = v.Split(new char[] { ',' });
            double x, y;
            if (parts.Length == 2 &&
                double.TryParse(parts[0], System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out x) &&
                double.TryParse(parts[1], System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out y) &&
                x >= 0 && x <= 100 && y >= 0 && y <= 100)
            {
                fx = x / 100; fy = y / 100; return true;
            }
            return false;
        }
    }
}
