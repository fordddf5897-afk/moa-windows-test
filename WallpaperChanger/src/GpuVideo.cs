using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;

namespace WallpaperChanger
{
    // ------------------------------------------------------------------
    // 영상 풀기를 그래픽카드로 (6.7.3)
    //  윈도우 영상 부품(Media Foundation)이 그래픽카드 안의 영상 전용 부품으로 장면을 풀고(NV12),
    //  우리 셰이더가 색 바꾸기·돌리기·자르기를 해서 칸 그림(DirectComposition)에 바로 그림.
    //  색 계산은 CPU 풀기(VideoReader.CopyNv12)와 같은 정수 계산 → 같은 색.
    //  CPU 가 그림이 필요할 때(장면 저장·전환 효과·CPU 창)만 읽어 옴.
    //  못 열거나 도중에 오류가 나거나 그래픽카드 메모리가 빠듯하면 그 영상은 CPU 풀기로 넘어감 (보던 자리부터).
    //  장치는 GIF 재생 장치(GpuView)를 같이 씀: 장면을 칸 그림에 바로 복사·그릴 수 있게.
    // ------------------------------------------------------------------
    public static class GpuVideo
    {
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int SetBoolFn(IntPtr self, int value);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int ResetFn(IntPtr self, IntPtr device, uint token);

        public static IntPtr Dev, Ctx;                 // GIF 재생 장치 (GpuView 가 만든 것)
        static IntPtr mgr;                             // IMFDXGIDeviceManager
        static object mgrObj;                          // 윈도우 영상 부품에 넘길 때
        static IntPtr vs, ps, raster, cbuf;
        public static readonly object Pipe = new object();   // 그리기 상태를 바꾸는 동안 (여러 스레드가 같은 장치를 씀)
        static readonly int[] cbData = new int[12];
        static bool tried;
        public static volatile bool Tight;             // 그래픽카드 메모리가 빠듯함 → 영상은 CPU 로
        static readonly Stopwatch clock = Stopwatch.StartNew();
        static long checkedAt = -100000, relaxSince = -1;

        // 설정 (settings.ini 맨 위 GpuVideo, 기본 켬). 그래픽카드로 그리기를 끄면 같이 꺼짐
        public static bool Wanted { get { return GpuView.Wanted && ConfigStore.RootValue("GpuVideo", "true").Trim().ToLowerInvariant() != "false"; } }
        public static bool Usable { get { return mgrObj != null && !Tight && Wanted; } }
        public static object Manager { get { return mgrObj; } }

        // 셰이더 (HLSL, 글자는 ASCII 만): 화면 전체 삼각형 + NV12 → BGRA
        const string Source =
            "Texture2D<float> tY : register(t0);\n" +
            "Texture2D<float2> tUV : register(t1);\n" +
            "cbuffer C : register(b0) { int4 Crop; int4 Opt; float2 Org; float2 Pad; };\n" +
            "float4 VS(uint id : SV_VertexID) : SV_Position\n" +
            "{\n" +
            "    float2 p = float2((id << 1) & 2, id & 2);\n" +
            "    return float4(p.x * 2 - 1, 1 - p.y * 2, 0, 1);\n" +
            "}\n" +
            "float4 PS(float4 pos : SV_Position) : SV_Target\n" +
            "{\n" +
            "    int u = (int)(pos.x - Org.x), v = (int)(pos.y - Org.y);\n" +
            "    int cw = Crop.z, ch = Crop.w, x = u, y = v;\n" +
            "    if (Opt.x == 90) { x = cw - 1 - v; y = u; }\n" +
            "    else if (Opt.x == 180) { x = cw - 1 - u; y = ch - 1 - v; }\n" +
            "    else if (Opt.x == 270) { x = v; y = ch - 1 - u; }\n" +
            "    int sx = Crop.x + x, sy = Crop.y + y;\n" +
            "    int Y = (int)round(tY.Load(int3(sx, sy, 0)) * 255.0);\n" +
            "    float2 c2 = tUV.Load(int3(sx >> 1, sy >> 1, 0));\n" +
            "    int U = (int)round(c2.x * 255.0) - 128, V = (int)round(c2.y * 255.0) - 128;\n" +
            "    int cr = 409, cgu = 100, cgv = 208, cb = 516;\n" +
            "    if (Opt.y != 0) { cr = 459; cgu = 55; cgv = 136; cb = 541; }\n" +
            "    int c = 298 * (Y - 16) + 128;\n" +
            "    int r = clamp((c + cr * V) >> 8, 0, 255);\n" +
            "    int g = clamp((c - cgu * U - cgv * V) >> 8, 0, 255);\n" +
            "    int b = clamp((c + cb * U) >> 8, 0, 255);\n" +
            "    return float4(r / 255.0, g / 255.0, b / 255.0, 1.0);\n" +
            "}\n";

        // GpuView 가 장치를 만든 뒤 (GIF 재생 스레드에서 한 번). 설정이 꺼져 있어도 준비만 해 둠 (켜면 다음 영상부터)
        public static void Init(IntPtr dev, IntPtr ctx)
        {
            if (tried || dev == IntPtr.Zero) return;
            tried = true;
            long mem0 = MemInfo.PrivateMB();
            string err;
            try { err = Setup(dev, ctx); }
            catch (Exception ex) { err = ex.Message; }
            if (err != null)
            {
                Cleanup();
                Log.Write("영상 풀기는 CPU 로 해요 (그래픽카드로 풀 준비를 못 함: " + err + ")");
                return;
            }
            Log.Write("영상 풀기도 그래픽카드로 할 수 있어요" + MemInfo.GrowText(mem0) + (Wanted ? "" : " (설정에서 꺼 둠)"));
        }

        static string Setup(IntPtr dev, IntPtr ctx)
        {
            string e = MF.Start();
            if (e != null) return e;
            // 윈도우 영상 부품·전환 효과가 장면을 읽을 때 다른 스레드에서도 같은 장치를 씀 → 장치 잠금을 켬 (d3d10.h: SetMultithreadProtected 5)
            Guid iidMt = new Guid("9b7e4e00-342c-4106-a19f-4f2704f689f0");
            IntPtr mt;
            if (Com.Fn<Com.QueryFn>(dev, 0)(dev, ref iidMt, out mt) < 0 || mt == IntPtr.Zero) return "장치 잠금이 없음";
            try { Com.Fn<SetBoolFn>(mt, 5)(mt, 1); }
            finally { Com.Release(ref mt); }
            // 윈도우 영상 부품에 넘길 장치 관리자 (mfobjects.h: ResetDevice 7)
            uint token;
            IntPtr m;
            int hr = MF.MFCreateDXGIDeviceManager(out token, out m);
            if (hr < 0 || m == IntPtr.Zero) return "장치 관리자를 만들지 못함 (0x" + hr.ToString("X8") + ")";
            hr = Com.Fn<ResetFn>(m, 7)(m, dev, token);
            if (hr < 0) { Com.Release(ref m); return "장치 관리자에 장치를 넣지 못함 (0x" + hr.ToString("X8") + ")"; }
            mgr = m;
            // 셰이더·상태
            byte[] vc = Compile("VS", "vs_5_0", out e);
            if (vc == null) return e;
            byte[] pc = Compile("PS", "ps_5_0", out e);
            if (pc == null) return e;
            vs = MakeShader(dev, D3D.CreateVS, vc);
            ps = MakeShader(dev, D3D.CreatePS, pc);
            if (vs == IntPtr.Zero || ps == IntPtr.Zero) return "셰이더를 만들지 못함";
            int[] rd = { 3, 1, 0, 0, 0, 0, 1, 0, 0, 0 };   // 채우기, 뒷면도 그림, 깊이 자르기, 가위 끔
            raster = State(dev, D3D.CreateRaster, rd);
            if (raster == IntPtr.Zero) return "그리기 상태를 만들지 못함";
            D3D.BufDesc bd = new D3D.BufDesc();
            bd.ByteWidth = 48;
            bd.BindFlags = D3D.BindCB;
            if (Com.Fn<D3D.CreateBufferFn>(dev, D3D.CreateBuffer)(dev, ref bd, IntPtr.Zero, out cbuf) < 0) { cbuf = IntPtr.Zero; return "상수 버퍼를 만들지 못함"; }
            Dev = dev;
            Ctx = ctx;
            mgrObj = Marshal.GetObjectForIUnknown(m);   // 마지막에 (이게 있어야 쓸 수 있음)
            return null;
        }

        static void Cleanup()
        {
            mgrObj = null;
            Com.Release(ref cbuf);
            Com.Release(ref raster);
            Com.Release(ref ps);
            Com.Release(ref vs);
            Com.Release(ref mgr);
            Dev = Ctx = IntPtr.Zero;
        }

        static byte[] Compile(string entry, string target, out string err)
        {
            err = null;
            byte[] text = System.Text.Encoding.ASCII.GetBytes(Source);
            IntPtr blob, errs;
            int hr;
            try { hr = D3D.D3DCompile(text, new IntPtr(text.Length), "video", IntPtr.Zero, IntPtr.Zero, entry, target, 1 << 15, 0, out blob, out errs); }
            catch (Exception ex) { err = "셰이더 컴파일러를 쓸 수 없음 (" + ex.Message + ")"; return null; }
            try
            {
                if (hr < 0 || blob == IntPtr.Zero)
                {
                    err = "영상 셰이더 " + entry + " 컴파일 실패 (0x" + hr.ToString("X8") + ")";
                    if (errs != IntPtr.Zero) err += " " + Marshal.PtrToStringAnsi(Com.Fn<D3D.PtrRetFn>(errs, 3)(errs));
                    return null;
                }
                IntPtr ptr = Com.Fn<D3D.PtrRetFn>(blob, 3)(blob);
                int len = (int)Com.Fn<D3D.PtrRetFn>(blob, 4)(blob).ToInt64();
                byte[] bc = new byte[len];
                Marshal.Copy(ptr, bc, 0, len);
                return bc;
            }
            finally { Com.Release(ref blob); Com.Release(ref errs); }
        }

        static IntPtr MakeShader(IntPtr dev, int slot, byte[] code)
        {
            GCHandle h = GCHandle.Alloc(code, GCHandleType.Pinned);
            try
            {
                IntPtr sh;
                return Com.Fn<D3D.CreateShaderFn>(dev, slot)(dev, h.AddrOfPinnedObject(), new IntPtr(code.Length), IntPtr.Zero, out sh) < 0 ? IntPtr.Zero : sh;
            }
            finally { h.Free(); }
        }

        static IntPtr State(IntPtr dev, int slot, int[] desc)
        {
            GCHandle h = GCHandle.Alloc(desc, GCHandleType.Pinned);
            try
            {
                IntPtr st;
                return Com.Fn<D3D.CreateStateFn>(dev, slot)(dev, h.AddrOfPinnedObject(), out st) < 0 ? IntPtr.Zero : st;
            }
            finally { h.Free(); }
        }

        // NV12 장면(밝기 판·색 판) → rtv 의 (ox,oy) 자리에 w×h BGRA. 돌림·자르기 반영
        public static bool Convert(IntPtr srvY, IntPtr srvUV, IntPtr rtv, int ox, int oy, int w, int h, int cropX, int cropY, int cropW, int cropH, int rot, bool hd)
        {
            IntPtr c = Ctx;
            if (c == IntPtr.Zero || srvY == IntPtr.Zero || srvUV == IntPtr.Zero || rtv == IntPtr.Zero) return false;
            lock (Pipe)
            {
                int[] cb = cbData;
                cb[0] = cropX; cb[1] = cropY; cb[2] = cropW; cb[3] = cropH;
                cb[4] = rot; cb[5] = hd ? 1 : 0; cb[6] = 0; cb[7] = 0;
                cb[8] = BitConverter.ToInt32(BitConverter.GetBytes((float)ox), 0);
                cb[9] = BitConverter.ToInt32(BitConverter.GetBytes((float)oy), 0);
                cb[10] = 0; cb[11] = 0;
                GCHandle hc = GCHandle.Alloc(cb, GCHandleType.Pinned);
                try { Com.Fn<D3D.UpdateAllFn>(c, D3D.Update)(c, cbuf, 0, IntPtr.Zero, hc.AddrOfPinnedObject(), 0, 0); }
                finally { hc.Free(); }
                Com.Fn<D3D.SetPtrFn>(c, D3D.IASetLayout)(c, IntPtr.Zero);
                Com.Fn<D3D.SetIntFn>(c, D3D.IASetTopology)(c, 4);   // 삼각형 목록
                Com.Fn<D3D.SetShaderFn>(c, D3D.VSSetShader)(c, vs, IntPtr.Zero, 0);
                Com.Fn<D3D.SetShaderFn>(c, D3D.PSSetShader)(c, ps, IntPtr.Zero, 0);
                Com.Fn<D3D.SetArrFn>(c, D3D.PSSetCB)(c, 0, 1, new IntPtr[] { cbuf });
                Com.Fn<D3D.SetArrFn>(c, D3D.PSSetSRV)(c, 0, 2, new IntPtr[] { srvY, srvUV });
                Com.Fn<D3D.SetPtrFn>(c, D3D.RSSetState)(c, raster);
                Com.Fn<D3D.SetBlendFn>(c, D3D.OMSetBlend)(c, IntPtr.Zero, null, 0xFFFFFFFF);
                Com.Fn<D3D.SetFloatsFn>(c, D3D.RSSetViewports)(c, 1, new float[] { ox, oy, w, h, 0, 1 });
                Com.Fn<D3D.SetRTFn>(c, D3D.OMSetRT)(c, 1, new IntPtr[] { rtv }, IntPtr.Zero);
                Com.Fn<D3D.DrawFn>(c, D3D.Draw)(c, 3, 0);
                // 다음에 같은 텍스처를 다른 데서 쓸 때 걸리지 않게 풀어 둠
                Com.Fn<D3D.SetArrFn>(c, D3D.PSSetSRV)(c, 0, 2, new IntPtr[] { IntPtr.Zero, IntPtr.Zero });
                Com.Fn<D3D.SetRTFn>(c, D3D.OMSetRT)(c, 0, null, IntPtr.Zero);
            }
            return true;
        }

        // 그래픽카드 메모리가 빠듯한지 (윈도우가 이 프로그램에 주는 한도 기준). GIF 재생 스레드에서 자주 불러도 5초에 한 번만 봄
        //  한도의 90% 를 넘으면 영상은 CPU 로 물러나고, 75% 밑으로 1분 있으면 다음 영상부터 다시 그래픽카드로
        public static void CheckBudget()
        {
            if (Dev == IntPtr.Zero) return;
            long now = clock.ElapsedMilliseconds;
            if (now - Interlocked.Read(ref checkedAt) < 5000) return;
            Interlocked.Exchange(ref checkedAt, now);
            long used, shared, budget;
            if (!D3D.VideoMemory(Dev, out used, out shared, out budget) || budget <= 0) return;
            if (!Tight)
            {
                if (used > budget / 10 * 9)
                {
                    Tight = true;
                    relaxSince = -1;
                    Log.Write("그래픽카드 메모리가 빠듯해요 (이 프로그램 " + used / 1048576 + "MB / 윈도우가 준 한도 " + budget / 1048576 + "MB) - 영상 풀기는 CPU 로 물러나요");
                }
                return;
            }
            if (used < budget / 4 * 3)
            {
                if (relaxSince < 0) relaxSince = now;
                else if (now - relaxSince > 60000)
                {
                    Tight = false;
                    Log.Write("그래픽카드 메모리에 여유가 생겼어요 (이 프로그램 " + used / 1048576 + "MB / 한도 " + budget / 1048576 + "MB) - 다음 영상부터 다시 그래픽카드로 풀어요");
                }
            }
            else relaxSince = -1;
        }
    }

    // 영상 하나를 그래픽카드로 풀어 둠 (IVideoFeed). 못 하게 되면 안에서 CPU 풀기(VideoFeed)로 넘김
    public class GpuVideoFeed : IVideoFeed, IVideoPosition
    {
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void TexDescFn(IntPtr self, out D3D.TexDesc desc);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int MapFn(IntPtr self, IntPtr res, uint sub, int type, uint flags, out Mapped m);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void UnmapFn(IntPtr self, IntPtr res, uint sub);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void CopyAllFn(IntPtr self, IntPtr dst, IntPtr src);
        [StructLayout(LayoutKind.Sequential)] struct Mapped { public IntPtr Data; public uint RowPitch, DepthPitch; }
        const int TEX_GETDESC = 10, CTX_MAP = 14, CTX_UNMAP = 15, CTX_COPYRESOURCE = 47;
        const int FmtNV12 = 103, FmtR8G8 = 49;
        static Guid IID_Texture2D = new Guid("6f15aaf2-d208-4e89-9ab4-489535d34f9c");

        struct Frm { public int Slot; public double T, Pos; }
        struct Slot { public IntPtr Tex, SrvY, SrvUV; }
        const int Ring = 5;                       // 지금 장면 + 미리 풀어 둔 장면들 + 풀고 있는 장면 (그래픽카드 메모리, NV12)

        readonly string path;
        readonly double start, end, speed, resume;
        readonly Queue<Frm> q = new Queue<Frm>();
        readonly Stack<int> free = new Stack<int>();
        readonly ManualResetEvent first = new ManualResetEvent(false);
        readonly Thread thread;
        volatile bool stop;
        volatile VideoFeed cpu;                   // CPU 풀기로 넘겼으면 (모든 것을 그쪽으로)
        double cpuOffset = double.NaN;            // 넘긴 뒤 시계 맞춤 (재생 시간 → CPU 풀기의 구간 시각)
        bool cpuShown;
        readonly Slot[] slots = new Slot[Ring];
        int texW, texH;
        int current = -1, curVer;
        double currentPos;
        int w, h, cropX, cropY, cropW, cropH, rot;
        bool hd;
        string error;
        int disposed;
        static int onGpu;
        public static int OnGpuCount { get { return onGpu; } } // 지금 그래픽카드로 푸는 영상 수
        bool countedGpu;
        static readonly HashSet<string> told = new HashSet<string>();
        // CPU 로 읽어 오기 (장면 저장·전환 효과·CPU 창). 5초 안 쓰면 버림
        readonly object readLock = new object();
        IntPtr rbTex, rbRtv, staging;
        int[] cache;
        int cacheVer = -1;
        long lastRead;
        static readonly Stopwatch clock = Stopwatch.StartNew();

        public GpuVideoFeed(string path, double start, double end, double speed, double resumeMs)
        {
            this.path = path;
            this.start = Math.Max(0, start);
            this.end = end;
            this.speed = speed <= 0 ? 1 : speed;
            this.resume = Math.Max(0, resumeMs);
            thread = new Thread(delegate () { Guarded.Run("영상 풀기(그래픽카드)", Run); first.Set(); });
            thread.Name = "영상 풀기 (그래픽카드)";
            thread.IsBackground = true;
            thread.SetApartmentState(ApartmentState.MTA);
            thread.Start();
        }

        public bool OnGpu { get { return cpu == null && current >= 0; } }
        public int Width { get { VideoFeed c = cpu; return c != null ? c.Width : w; } }
        public int Height { get { VideoFeed c = cpu; return c != null ? c.Height : h; } }
        public string Error { get { VideoFeed c = cpu; return c != null ? c.Error : error; } }
        public int[] Current { get { VideoFeed c = cpu; return c != null ? c.Current : ReadBack(); } }
        public double PositionMs { get { VideoFeed c = cpu; if (c != null) return c.PositionMs; lock (q) return currentPos; } }
        public long BufferBytes
        {
            get
            {
                VideoFeed c = cpu;
                if (c != null) return c.BufferBytes;
                int[] k = cache;
                return k != null ? (long)k.Length * 4 : 0;   // 장면들은 그래픽카드 메모리에 있음
            }
        }

        public bool WaitFirst(int ms)
        {
            Stopwatch sw = Stopwatch.StartNew();
            first.WaitOne(ms);
            VideoFeed c = cpu;
            if (c != null) return c.WaitFirst(Math.Max(0, ms - (int)sw.ElapsedMilliseconds));
            return current >= 0;
        }

        void Run()
        {
            VideoReader r = null;
            string why = null;
            try
            {
                object mgr = GpuVideo.Manager;
                if (mgr == null) { why = "그래픽카드 준비가 안 됨"; return; }
                r = VideoReader.OpenGpu(path, mgr, out error);
                if (r == null) { why = error ?? "열지 못함"; return; }
                w = r.Width; h = r.Height;
                TakeArea(r);
                long startT = (long)(start * 1e7);
                long endT = end > 0 ? (long)(end * 1e7) : long.MaxValue;
                long seekT = resume > 0 ? startT + (long)(resume * 1e4 * speed) : startT;
                if (seekT >= endT) seekT = startT;
                if (seekT > 0) r.Seek(seekT);
                double loopBase = 0, lastDisp = -1, interval = 33;
                long lastTs = -1;
                int inLoop = 0;   // 이번 바퀴에 나온 장면 수 (VideoFeed 와 같게)
                while (!stop)
                {
                    if (GpuVideo.Tight) { why = "그래픽카드 메모리가 빠듯함"; break; }
                    uint idx, fl;
                    long ts;
                    IMFSample s;
                    int hr = r.R.ReadSample(MF.FIRST_VIDEO, 0, out idx, out fl, out ts, out s);
                    if (hr < 0 || (fl & MF.F_ERROR) != 0) { why = MF.Hr(hr < 0 ? hr : unchecked((int)0x80004005)); break; }
                    if ((fl & MF.F_TYPECHANGED) != 0) { r.ReadType(); TakeArea(r); }
                    bool loop = (fl & MF.F_ENDOFSTREAM) != 0;
                    if (s != null)
                    {
                        try
                        {
                            if (ts >= endT) loop = true;
                            else if (ts + 5000 >= startT)
                            {
                                double pos = Math.Max(0, ts - startT) / 1e4 / speed;
                                double disp = loopBase + pos;
                                if (lastTs >= 0 && ts > lastTs) interval = Math.Max(5, Math.Min(250, (ts - lastTs) / 1e4 / speed));
                                if (disp <= lastDisp) disp = lastDisp + 1;
                                lastTs = ts;
                                lastDisp = disp;
                                inLoop++;
                                string bad;
                                int slot = CopyIn(r, s, out bad);
                                if (slot == -2) break;                 // 그만 (닫는 중)
                                if (slot < 0) { why = bad; break; }
                                Push(slot, disp, pos);
                            }
                        }
                        finally { MF.Release(s); }
                    }
                    if (loop)
                    {
                        if (lastDisp < 0) { why = "구간에 장면이 없음"; break; }
                        if (inLoop == 0) { why = "처음으로 되감지 못함"; break; }
                        inLoop = 0;
                        loopBase = lastDisp + interval;
                        lastTs = -1;
                        r.Seek(startT);
                    }
                }
            }
            catch (Exception ex) { why = ex.Message; }
            finally
            {
                if (r != null) r.Dispose();
                if (why != null && !stop) SwitchToCpu(why);
                first.Set();
            }
        }

        void TakeArea(VideoReader r)
        {
            cropX = r.CropX; cropY = r.CropY;
            bool swap = r.Rotation == 90 || r.Rotation == 270;
            cropW = Math.Min(r.CropW, swap ? r.Height : r.Width);   // 내보내는 크기를 넘지 않게 (CPU 풀기와 같은 규칙)
            cropH = Math.Min(r.CropH, swap ? r.Width : r.Height);
            rot = r.Rotation;
            hd = r.CropW * r.CropH >= 1280 * 720;
        }

        // 윈도우 영상 부품이 준 장면(그래픽카드 텍스처)을 우리 자리(NV12)로 복사. -1 = 그래픽카드로 못 함(bad), -2 = 닫는 중
        int CopyIn(VideoReader r, IMFSample s, out string bad)
        {
            bad = null;
            IMFMediaBuffer b = null;
            IntPtr tex = IntPtr.Zero;
            try
            {
                if (s.GetBufferByIndex(0, out b) < 0 || b == null) { bad = "장면 버퍼가 없음"; return -1; }
                IMFDXGIBuffer db = b as IMFDXGIBuffer;
                if (db == null) { bad = "그래픽카드로 푼 장면이 아님 (이 영상은 CPU 디코더만 있음)"; return -1; }
                Guid iid = IID_Texture2D;
                if (db.GetResource(ref iid, out tex) < 0 || tex == IntPtr.Zero) { bad = "장면 텍스처를 받지 못함"; return -1; }
                int sub;
                if (db.GetSubresourceIndex(out sub) < 0) sub = 0;
                D3D.TexDesc d;
                Com.Fn<TexDescFn>(tex, TEX_GETDESC)(tex, out d);
                if (d.Format != FmtNV12) { bad = "NV12 장면이 아님 (형식 " + d.Format + ")"; return -1; }
                int cw = Math.Min(r.FrameW, (int)d.Width) & ~1, ch = Math.Min(r.FrameH, (int)d.Height) & ~1;
                if (cw <= 0 || ch <= 0) { bad = "장면 크기가 0"; return -1; }
                if (!EnsureSlots(cw, ch, out bad)) return -1;
                int slot = RentSlot();
                if (slot < 0) return -2;
                Com.Box box;
                box.Left = 0; box.Top = 0; box.Front = 0;
                box.Right = (uint)cw; box.Bottom = (uint)ch; box.Back = 1;
                IntPtr c = GpuVideo.Ctx;
                Com.Fn<D3D.CopyRegionFn>(c, D3D.CopyRegion)(c, slots[slot].Tex, 0, 0, 0, 0, tex, (uint)sub, ref box);
                return slot;
            }
            finally
            {
                Com.Release(ref tex);
                if (b != null) MF.Release(b);
            }
        }

        // NV12 자리들 (크기가 바뀌면 새로). SRV: 밝기 판 R8, 색 판 R8G8
        bool EnsureSlots(int cw, int ch, out string bad)
        {
            bad = null;
            if (texW == cw && texH == ch && slots[0].Tex != IntPtr.Zero) return true;
            lock (GpuVideo.Pipe)
            {
                lock (q)
                {
                    q.Clear();
                    free.Clear();
                    current = -1;
                    Monitor.PulseAll(q);
                }
                ReleaseSlots();
                IntPtr dev = GpuVideo.Dev;
                for (int i = 0; i < Ring; i++)
                {
                    D3D.TexDesc td = new D3D.TexDesc();
                    td.Width = (uint)cw; td.Height = (uint)ch; td.MipLevels = 1; td.ArraySize = 1;
                    td.Format = FmtNV12; td.SampleCount = 1; td.BindFlags = D3D.BindSRV;
                    IntPtr t;
                    int hr = Com.Fn<D3D.CreateTexFn>(dev, D3D.CreateTexture2D)(dev, ref td, IntPtr.Zero, out t);
                    if (hr < 0 || t == IntPtr.Zero) { ReleaseSlots(); bad = "장면 자리(NV12)를 만들지 못함 (0x" + hr.ToString("X8") + ")"; return false; }
                    slots[i].Tex = t;
                    slots[i].SrvY = View(dev, t, D3D.FmtR8);
                    slots[i].SrvUV = View(dev, t, FmtR8G8);
                    if (slots[i].SrvY == IntPtr.Zero || slots[i].SrvUV == IntPtr.Zero) { ReleaseSlots(); bad = "NV12 장면을 셰이더로 읽을 수 없음"; return false; }
                }
                texW = cw; texH = ch;
                lock (q) { for (int i = Ring - 1; i >= 0; i--) free.Push(i); }
            }
            return true;
        }

        static IntPtr View(IntPtr dev, IntPtr tex, int fmt)
        {
            int[] desc = { fmt, 4 /* TEXTURE2D */, 0, 1, 0, 0 };
            GCHandle h = GCHandle.Alloc(desc, GCHandleType.Pinned);
            try
            {
                IntPtr v;
                return Com.Fn<D3D.CreateViewFn>(dev, D3D.CreateSRV)(dev, tex, h.AddrOfPinnedObject(), out v) < 0 ? IntPtr.Zero : v;
            }
            finally { h.Free(); }
        }

        void ReleaseSlots()
        {
            lock (GpuVideo.Pipe)
                for (int i = 0; i < Ring; i++)
                {
                    Com.Release(ref slots[i].SrvY);
                    Com.Release(ref slots[i].SrvUV);
                    Com.Release(ref slots[i].Tex);
                }
            texW = texH = 0;
        }

        int RentSlot()
        {
            lock (q)
            {
                while (free.Count == 0 && !stop) Monitor.Wait(q, 250);
                if (stop) return -2;   // 닫는 중
                return free.Pop();
            }
        }

        void Push(int slot, double t, double pos)
        {
            lock (q)
            {
                if (current < 0)
                {
                    current = slot;   // 첫 장면은 바로 보이는 장면
                    currentPos = pos;
                    curVer++;
                    if (!countedGpu) { countedGpu = true; Interlocked.Increment(ref onGpu); }
                    first.Set();
                    return;
                }
                Frm f = new Frm();
                f.Slot = slot;
                f.T = t;
                f.Pos = pos;
                q.Enqueue(f);
            }
        }

        public bool TryAdvance(double clockMs, out double nextDueMs)
        {
            VideoFeed c = cpu;
            if (c != null)
            {
                if (double.IsNaN(cpuOffset)) cpuOffset = clockMs - c.PositionMs;   // 넘긴 순간: 재생 시간을 그쪽 구간 시각에 맞춤
                double n;
                bool ch = c.TryAdvance(clockMs - cpuOffset, out n);
                nextDueMs = n + cpuOffset;
                if (!cpuShown) { cpuShown = true; ch = true; }   // 넘긴 뒤 한 번은 CPU 장면으로 다시 그림
                return ch;
            }
            bool changed = false;
            lock (q)
            {
                while (q.Count > 0 && q.Peek().T <= clockMs + 1)
                {
                    Frm f = q.Dequeue();
                    if (current >= 0) free.Push(current);
                    current = f.Slot;
                    currentPos = f.Pos;
                    curVer++;
                    changed = true;
                }
                if (changed) Monitor.PulseAll(q);
                nextDueMs = q.Count > 0 ? q.Peek().T : clockMs + 10;
            }
            if (rbTex != IntPtr.Zero && clock.ElapsedMilliseconds - lastRead > 5000) ReleaseReadback();
            return changed;
        }

        // GIF 재생 스레드 (GpuView.UpdateTile): 지금 장면을 칸 그림(텍스처 tex 의 ox,oy 자리)에 바로 그림
        public bool DrawTo(IntPtr tex, int ox, int oy)
        {
            lock (GpuVideo.Pipe)
            {
                if (cpu != null) return false;
                int slot;
                lock (q) slot = current;
                if (slot < 0 || slots[slot].SrvY == IntPtr.Zero) return false;
                IntPtr dev = GpuVideo.Dev, rtv;
                if (Com.Fn<D3D.CreateViewFn>(dev, D3D.CreateRTV)(dev, tex, IntPtr.Zero, out rtv) < 0 || rtv == IntPtr.Zero) return false;
                try { return GpuVideo.Convert(slots[slot].SrvY, slots[slot].SrvUV, rtv, ox, oy, w, h, cropX, cropY, cropW, cropH, rot, hd); }
                finally { Com.Release(ref rtv); }
            }
        }

        // CPU 가 지금 장면이 필요할 때 (장면 저장·전환 효과·CPU 창): 그래픽카드에서 그린 뒤 읽어 옴. 같은 장면이면 지난번 것
        int[] ReadBack()
        {
            lock (readLock)
            {
                int slot, ver;
                lock (q) { slot = current; ver = curVer; }
                if (slot < 0) return cache;
                if (cache != null && cacheVer == ver) { lastRead = clock.ElapsedMilliseconds; return cache; }
                lock (GpuVideo.Pipe)
                {
                    if (cpu != null || slots[slot].SrvY == IntPtr.Zero) return cache;
                    if (!EnsureReadback()) return null;
                    IntPtr c = GpuVideo.Ctx;
                    if (!GpuVideo.Convert(slots[slot].SrvY, slots[slot].SrvUV, rbRtv, 0, 0, w, h, cropX, cropY, cropW, cropH, rot, hd)) return cache;
                    Com.Fn<CopyAllFn>(c, CTX_COPYRESOURCE)(c, staging, rbTex);
                    Mapped m;
                    if (Com.Fn<MapFn>(c, CTX_MAP)(c, staging, 0, 1 /* 읽기 */, 0, out m) < 0) return cache;
                    try
                    {
                        long p0 = m.Data.ToInt64();
                        for (int y = 0; y < h; y++) Marshal.Copy(new IntPtr(p0 + (long)y * m.RowPitch), cache, y * w, w);
                    }
                    finally { Com.Fn<UnmapFn>(c, CTX_UNMAP)(c, staging, 0); }
                }
                cacheVer = ver;
                lastRead = clock.ElapsedMilliseconds;
                return cache;
            }
        }

        bool EnsureReadback()
        {
            if (rbTex != IntPtr.Zero) return true;
            IntPtr dev = GpuVideo.Dev;
            D3D.TexDesc td = new D3D.TexDesc();
            td.Width = (uint)w; td.Height = (uint)h; td.MipLevels = 1; td.ArraySize = 1;
            td.Format = D3D.FmtBGRA8; td.SampleCount = 1; td.BindFlags = D3D.BindRT;
            if (Com.Fn<D3D.CreateTexFn>(dev, D3D.CreateTexture2D)(dev, ref td, IntPtr.Zero, out rbTex) < 0) { rbTex = IntPtr.Zero; return false; }
            if (Com.Fn<D3D.CreateViewFn>(dev, D3D.CreateRTV)(dev, rbTex, IntPtr.Zero, out rbRtv) < 0) { rbRtv = IntPtr.Zero; ReleaseReadback(); return false; }
            td.BindFlags = 0;
            td.Usage = 3;                 // STAGING
            td.CPUAccessFlags = 0x20000;  // 읽기
            if (Com.Fn<D3D.CreateTexFn>(dev, D3D.CreateTexture2D)(dev, ref td, IntPtr.Zero, out staging) < 0) { staging = IntPtr.Zero; ReleaseReadback(); return false; }
            cache = new int[w * h];
            cacheVer = -1;
            return true;
        }

        void ReleaseReadback()
        {
            lock (readLock)
                lock (GpuVideo.Pipe)
                {
                    Com.Release(ref rbRtv);
                    Com.Release(ref rbTex);
                    Com.Release(ref staging);
                    cache = null;
                    cacheVer = -1;
                }
        }

        // 그래픽카드로 못 하게 됨 → CPU 풀기로 (보던 자리부터). 이유는 종류마다 한 번만 기록
        void SwitchToCpu(string why)
        {
            double at;
            bool shown;
            lock (q) { shown = current >= 0; at = shown ? currentPos : resume; }
            VideoFeed c = new VideoFeed(path, start, end, speed, at);
            if (shown) c.WaitFirst(10000);   // 보던 중이면 CPU 쪽 첫 장면이 나올 때까지 그래픽카드 장면을 계속 보여 줌
            else cpuOffset = 0;              // 처음부터 CPU: 그냥 CPU 풀기와 똑같이
            if (stop) { c.Dispose(); return; }
            cpu = c;
            lock (q) { q.Clear(); free.Clear(); current = -1; Monitor.PulseAll(q); }
            ReleaseSlots();
            ReleaseReadback();
            if (countedGpu) { countedGpu = false; Interlocked.Decrement(ref onGpu); }
            bool isNew;
            lock (told) isNew = told.Add(why);
            if (isNew) Log.Write("영상 풀기를 그래픽카드로 못 해서 CPU 로 풀어요 (" + Path.GetFileName(path) + ": " + why + ")");
        }

        public void Dispose()
        {
            if (Interlocked.Exchange(ref disposed, 1) != 0) return;
            stop = true;
            lock (q) Monitor.PulseAll(q);
            // 6.9.3: 일꾼이 3초 안에 안 끝나면(NAS 가 멎음 등) 재료는 일꾼이 끝난 뒤에 버림 (쓰고 있는 자리를 먼저 버리지 않게)
            if (thread.Join(3000)) CleanUp();
            else
            {
                Log.Write("영상 풀기가 아직 안 끝나서 끝난 뒤에 정리할게요: " + Path.GetFileName(path));
                Thread w = new Thread(delegate () { thread.Join(); try { CleanUp(); } catch (Exception) { } });
                w.IsBackground = true;
                w.Name = "영상 뒤정리";
                w.Start();
            }
        }

        void CleanUp()
        {
            VideoFeed c = cpu;
            if (c != null) { try { c.Dispose(); } catch (Exception) { } }
            ReleaseSlots();
            ReleaseReadback();
            lock (q) { q.Clear(); free.Clear(); current = -1; }
            if (countedGpu) { countedGpu = false; Interlocked.Decrement(ref onGpu); }
        }
    }
}
