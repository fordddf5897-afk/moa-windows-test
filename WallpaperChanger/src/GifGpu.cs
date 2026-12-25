using System;
using System.Runtime.InteropServices;

namespace WallpaperChanger
{
    // ------------------------------------------------------------------
    // GIF 장면을 그래픽카드에 (6.7.5)
    //  장면마다 색 번호(1바이트) 판을 그래픽카드 메모리에 한 번만 올려 두고, CPU 쪽 사본은 버림 (PC 메모리 절약).
    //  화면에 그릴 때는 셰이더가 색 번호 → 색표 색으로 바꿔 칸 그림(DirectComposition)에 바로 그림.
    //  CPU 가 장면이 필요할 때(장면 저장·전환 효과·CPU 창)만 색 번호 판을 읽어 옴 (색표는 CPU 에 그대로 있음 → 예전과 같은 값).
    //  색이 256개를 넘는 장면(BGRA 그대로)은 예전처럼 CPU 에 두고 올림.
    //  장치는 GIF 재생 장치(GpuView)를 같이 씀. 그리기 상태를 바꾸는 동안은 GpuVideo.Pipe 잠금 (영상과 같은 장치·같은 잠금)
    // ------------------------------------------------------------------
    public static class GifGpu
    {
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int SetBoolFn(IntPtr self, int value);

        static IntPtr dev, ctx, vs, ps, raster, cbuf;
        static bool tried;
        static readonly int[] cbData = new int[4];
        public static bool Ready { get { return ps != IntPtr.Zero; } }
        // 새 GIF 장면을 올려도 되는지 (설정 맨 위 GpuGif, 기본 켬. 그래픽카드 메모리가 빠듯하면 새로 올리지 않음)
        //  설정 파일은 2초에 한 번만 읽음 (장면마다 부름)
        static readonly System.Diagnostics.Stopwatch clock = System.Diagnostics.Stopwatch.StartNew();
        static long wantedAt = -100000;
        static volatile bool wanted;
        public static bool CanUpload
        {
            get
            {
                if (!Ready || GpuVideo.Tight) return false;
                long now = clock.ElapsedMilliseconds;
                if (now - wantedAt > 2000)
                {
                    wantedAt = now;
                    wanted = GpuView.Wanted && ConfigStore.RootValue("GpuGif", "true").Trim().ToLowerInvariant() != "false";
                }
                return wanted;
            }
        }
        internal static IntPtr Dev { get { return dev; } }
        internal static IntPtr Ctx { get { return ctx; } }

        const string Source =
            "Texture2DArray<float> tIdx : register(t0);\n" +
            "Texture2D<float4> tPal : register(t1);\n" +
            "cbuffer C : register(b0) { float2 Org; int Slice; int AlphaMode; };\n" +
            "float4 VS(uint id : SV_VertexID) : SV_Position\n" +
            "{\n" +
            "    float2 p = float2((id << 1) & 2, id & 2);\n" +
            "    return float4(p.x * 2 - 1, 1 - p.y * 2, 0, 1);\n" +
            "}\n" +
            "float4 PS(float4 pos : SV_Position) : SV_Target\n" +
            "{\n" +
            "    int x = (int)(pos.x - Org.x), y = (int)(pos.y - Org.y);\n" +
            "    int i = (int)round(tIdx.Load(int4(x, y, Slice, 0)) * 255.0);\n" +
            "    float4 c = tPal.Load(int3(i, Slice, 0));\n" +
            "    if (AlphaMode != 0) { if (c.a == 0) return float4(0, 0, 0, 0); c.a = 1; }\n" +
            "    return c;\n" +
            "}\n";

        // GpuView 가 장치를 만든 뒤 한 번 (GIF 재생 스레드)
        public static void Init(IntPtr d, IntPtr c)
        {
            if (tried || d == IntPtr.Zero) return;
            tried = true;
            string err;
            try { err = Setup(d, c); }
            catch (Exception ex) { err = ex.Message; }
            if (err != null)
            {
                Com.Release(ref cbuf); Com.Release(ref raster); Com.Release(ref ps); Com.Release(ref vs);
                Log.Write("GIF 장면은 PC 메모리에 둬요 (그래픽카드에 올릴 준비를 못 함: " + err + ")");
                return;
            }
            dev = d; ctx = c;
        }

        static string Setup(IntPtr d, IntPtr c)
        {
            // 전환 효과·장면 저장이 다른 스레드에서 장면을 읽어 감 → 장치 잠금 (영상 쪽과 같음, 두 번 켜도 됨)
            Guid iidMt = new Guid("9b7e4e00-342c-4106-a19f-4f2704f689f0");
            IntPtr mt;
            if (Com.Fn<Com.QueryFn>(d, 0)(d, ref iidMt, out mt) < 0 || mt == IntPtr.Zero) return "장치 잠금이 없음";
            try { Com.Fn<SetBoolFn>(mt, 5)(mt, 1); }
            finally { Com.Release(ref mt); }
            string e;
            byte[] vc = Compile("VS", "vs_5_0", out e);
            if (vc == null) return e;
            byte[] pc = Compile("PS", "ps_5_0", out e);
            if (pc == null) return e;
            IntPtr v = Shader(d, D3D.CreateVS, vc), p = Shader(d, D3D.CreatePS, pc);
            if (v == IntPtr.Zero || p == IntPtr.Zero) { Com.Release(ref v); Com.Release(ref p); return "셰이더를 만들지 못함"; }
            vs = v;
            int[] rd = { 3, 1, 0, 0, 0, 0, 1, 0, 0, 0 };   // 채우기, 뒷면도 그림, 깊이 자르기
            GCHandle h = GCHandle.Alloc(rd, GCHandleType.Pinned);
            try { if (Com.Fn<D3D.CreateStateFn>(d, D3D.CreateRaster)(d, h.AddrOfPinnedObject(), out raster) < 0) { raster = IntPtr.Zero; Com.Release(ref p); return "그리기 상태를 만들지 못함"; } }
            finally { h.Free(); }
            D3D.BufDesc bd = new D3D.BufDesc();
            bd.ByteWidth = 16;
            bd.BindFlags = D3D.BindCB;
            if (Com.Fn<D3D.CreateBufferFn>(d, D3D.CreateBuffer)(d, ref bd, IntPtr.Zero, out cbuf) < 0) { cbuf = IntPtr.Zero; Com.Release(ref p); return "상수 버퍼를 만들지 못함"; }
            ps = p;   // 마지막에 (이게 있어야 Ready)
            return null;
        }

        static byte[] Compile(string entry, string target, out string err)
        {
            err = null;
            byte[] text = System.Text.Encoding.ASCII.GetBytes(Source);
            IntPtr blob, errs;
            int hr;
            try { hr = D3D.D3DCompile(text, new IntPtr(text.Length), "gif", IntPtr.Zero, IntPtr.Zero, entry, target, 1 << 15, 0, out blob, out errs); }
            catch (Exception ex) { err = "셰이더 컴파일러를 쓸 수 없음 (" + ex.Message + ")"; return null; }
            try
            {
                if (hr < 0 || blob == IntPtr.Zero)
                {
                    err = "GIF 셰이더 " + entry + " 컴파일 실패 (0x" + hr.ToString("X8") + ")";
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

        static IntPtr Shader(IntPtr d, int slot, byte[] code)
        {
            GCHandle h = GCHandle.Alloc(code, GCHandleType.Pinned);
            try
            {
                IntPtr sh;
                return Com.Fn<D3D.CreateShaderFn>(d, slot)(d, h.AddrOfPinnedObject(), new IntPtr(code.Length), IntPtr.Zero, out sh) < 0 ? IntPtr.Zero : sh;
            }
            finally { h.Free(); }
        }

        // 장면 slice 를 tex(칸 그림)의 (ox,oy) 자리에 w×h 로. alpha: 투명한 칸 (CPU 쪽과 같은 규칙: 투명은 0, 아니면 불투명)
        internal static bool Draw(IntPtr tex, int ox, int oy, int w, int h, IntPtr idxSrv, IntPtr palSrv, int slice, bool alpha)
        {
            IntPtr c = ctx;
            if (c == IntPtr.Zero || ps == IntPtr.Zero || tex == IntPtr.Zero) return false;
            lock (GpuVideo.Pipe)
            {
                IntPtr rtv;
                if (Com.Fn<D3D.CreateViewFn>(dev, D3D.CreateRTV)(dev, tex, IntPtr.Zero, out rtv) < 0 || rtv == IntPtr.Zero) return false;
                try
                {
                    int[] cb = cbData;
                    cb[0] = BitConverter.ToInt32(BitConverter.GetBytes((float)ox), 0);
                    cb[1] = BitConverter.ToInt32(BitConverter.GetBytes((float)oy), 0);
                    cb[2] = slice;
                    cb[3] = alpha ? 1 : 0;
                    GCHandle hc = GCHandle.Alloc(cb, GCHandleType.Pinned);
                    try { Com.Fn<D3D.UpdateAllFn>(c, D3D.Update)(c, cbuf, 0, IntPtr.Zero, hc.AddrOfPinnedObject(), 0, 0); }
                    finally { hc.Free(); }
                    Com.Fn<D3D.SetPtrFn>(c, D3D.IASetLayout)(c, IntPtr.Zero);
                    Com.Fn<D3D.SetIntFn>(c, D3D.IASetTopology)(c, 4);
                    Com.Fn<D3D.SetShaderFn>(c, D3D.VSSetShader)(c, vs, IntPtr.Zero, 0);
                    Com.Fn<D3D.SetShaderFn>(c, D3D.PSSetShader)(c, ps, IntPtr.Zero, 0);
                    Com.Fn<D3D.SetArrFn>(c, D3D.PSSetCB)(c, 0, 1, new IntPtr[] { cbuf });
                    Com.Fn<D3D.SetArrFn>(c, D3D.PSSetSRV)(c, 0, 2, new IntPtr[] { idxSrv, palSrv });
                    Com.Fn<D3D.SetPtrFn>(c, D3D.RSSetState)(c, raster);
                    Com.Fn<D3D.SetBlendFn>(c, D3D.OMSetBlend)(c, IntPtr.Zero, null, 0xFFFFFFFF);
                    Com.Fn<D3D.SetFloatsFn>(c, D3D.RSSetViewports)(c, 1, new float[] { ox, oy, w, h, 0, 1 });
                    Com.Fn<D3D.SetRTFn>(c, D3D.OMSetRT)(c, 1, new IntPtr[] { rtv }, IntPtr.Zero);
                    Com.Fn<D3D.DrawFn>(c, D3D.Draw)(c, 3, 0);
                    Com.Fn<D3D.SetArrFn>(c, D3D.PSSetSRV)(c, 0, 2, new IntPtr[] { IntPtr.Zero, IntPtr.Zero });
                    Com.Fn<D3D.SetRTFn>(c, D3D.OMSetRT)(c, 0, null, IntPtr.Zero);
                }
                finally { Com.Release(ref rtv); }
            }
            return true;
        }
    }

    // GIF 하나의 장면들 (그래픽카드 쪽): 색 번호 판 묶음(R8 텍스처 배열) + 장면마다 색표 한 줄(BGRA 256×장면 수)
    sealed class GifGpuFrames : IDisposable
    {
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int MapFn(IntPtr self, IntPtr res, uint sub, int type, uint flags, out Mapped m);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void UnmapFn(IntPtr self, IntPtr res, uint sub);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void UpdateBoxFn(IntPtr self, IntPtr dst, uint sub, ref Com.Box box, IntPtr data, uint rowPitch, uint depthPitch);
        [StructLayout(LayoutKind.Sequential)] struct Mapped { public IntPtr Data; public uint RowPitch, DepthPitch; }
        const int CTX_MAP = 14, CTX_UNMAP = 15;

        public readonly int W, H, Count;
        IntPtr idxTex, idxSrv, palTex, palSrv, staging;
        readonly bool[] has;
        bool disposed;
        readonly int[] palRow = new int[256];

        GifGpuFrames(int w, int h, int count) { W = w; H = h; Count = count; has = new bool[count]; }

        public long Bytes { get { return (long)W * H * Count + 1024L * Count; } }   // 그래픽카드 메모리 (처음에 다 잡음)

        public static GifGpuFrames Create(int w, int h, int count, out string err)
        {
            err = null;
            IntPtr dev = GifGpu.Dev;
            if (dev == IntPtr.Zero) { err = "장치 없음"; return null; }
            if (count < 1 || count > 2048 || w < 1 || h < 1 || w > 16384 || h > 16384) { err = "크기가 맞지 않음 (" + w + "x" + h + " · " + count + "장)"; return null; }
            GifGpuFrames g = new GifGpuFrames(w, h, count);
            lock (GpuVideo.Pipe)
            {
                D3D.TexDesc td = new D3D.TexDesc();
                td.Width = (uint)w; td.Height = (uint)h; td.MipLevels = 1; td.ArraySize = (uint)count;
                td.Format = D3D.FmtR8; td.SampleCount = 1; td.BindFlags = D3D.BindSRV;
                int hr = Com.Fn<D3D.CreateTexFn>(dev, D3D.CreateTexture2D)(dev, ref td, IntPtr.Zero, out g.idxTex);
                if (hr < 0 || g.idxTex == IntPtr.Zero) { g.idxTex = IntPtr.Zero; err = "장면 판을 만들지 못함 (0x" + hr.ToString("X8") + ")"; return null; }
                int[] sd = { D3D.FmtR8, 5 /* TEXTURE2DARRAY */, 0, 1, 0, count };
                if (!View(dev, g.idxTex, sd, out g.idxSrv)) { g.Dispose(); err = "장면 판을 셰이더로 읽을 수 없음"; return null; }
                td = new D3D.TexDesc();
                td.Width = 256; td.Height = (uint)count; td.MipLevels = 1; td.ArraySize = 1;
                td.Format = D3D.FmtBGRA8; td.SampleCount = 1; td.BindFlags = D3D.BindSRV;
                hr = Com.Fn<D3D.CreateTexFn>(dev, D3D.CreateTexture2D)(dev, ref td, IntPtr.Zero, out g.palTex);
                if (hr < 0 || g.palTex == IntPtr.Zero) { g.palTex = IntPtr.Zero; g.Dispose(); err = "색표를 만들지 못함 (0x" + hr.ToString("X8") + ")"; return null; }
                if (!View(dev, g.palTex, null, out g.palSrv)) { g.Dispose(); err = "색표를 셰이더로 읽을 수 없음"; return null; }
            }
            return g;
        }

        static bool View(IntPtr dev, IntPtr tex, int[] desc, out IntPtr srv)
        {
            srv = IntPtr.Zero;
            if (desc == null) return Com.Fn<D3D.CreateViewFn>(dev, D3D.CreateSRV)(dev, tex, IntPtr.Zero, out srv) >= 0 && srv != IntPtr.Zero;
            GCHandle h = GCHandle.Alloc(desc, GCHandleType.Pinned);
            try { return Com.Fn<D3D.CreateViewFn>(dev, D3D.CreateSRV)(dev, tex, h.AddrOfPinnedObject(), out srv) >= 0 && srv != IntPtr.Zero; }
            finally { h.Free(); }
        }

        public bool Has(int k) { return k >= 0 && k < Count && has[k]; }

        // 장면 k 의 색 번호 판과 색표를 올림 (GIF 재생 스레드)
        public bool Upload(int k, byte[] ix, int[] pal)
        {
            if (k < 0 || k >= Count || ix == null || pal == null || ix.Length < W * H) return false;
            IntPtr c = GifGpu.Ctx;
            lock (GpuVideo.Pipe)
            {
                if (disposed || c == IntPtr.Zero) return false;
                if (has[k]) return true;
                Array.Clear(palRow, 0, palRow.Length);
                Array.Copy(pal, palRow, Math.Min(pal.Length, 256));
                GCHandle hi = GCHandle.Alloc(ix, GCHandleType.Pinned), hp = GCHandle.Alloc(palRow, GCHandleType.Pinned);
                try
                {
                    Com.Box b;
                    b.Left = 0; b.Top = 0; b.Front = 0; b.Right = (uint)W; b.Bottom = (uint)H; b.Back = 1;
                    Com.Fn<UpdateBoxFn>(c, D3D.Update)(c, idxTex, (uint)k, ref b, hi.AddrOfPinnedObject(), (uint)W, 0);   // 배열의 k 번째 (밉 1장이라 하위 리소스 번호 = k)
                    Com.Box pb;
                    pb.Left = 0; pb.Top = (uint)k; pb.Front = 0; pb.Right = 256; pb.Bottom = (uint)(k + 1); pb.Back = 1;
                    Com.Fn<UpdateBoxFn>(c, D3D.Update)(c, palTex, 0, ref pb, hp.AddrOfPinnedObject(), 1024, 0);
                }
                finally { hi.Free(); hp.Free(); }
                System.Threading.Thread.MemoryBarrier();
                has[k] = true;
            }
            return true;
        }

        public bool Draw(IntPtr tex, int ox, int oy, int k, bool alpha)
        {
            lock (GpuVideo.Pipe)
            {
                if (disposed || !Has(k)) return false;
                return GifGpu.Draw(tex, ox, oy, W, H, idxSrv, palSrv, k, alpha);
            }
        }

        // 장면 k 의 색 번호 판을 CPU 로 읽어 옴 (dst 는 W*H 바이트). 예전에 CPU 에 있던 것과 같은 값
        public bool ReadIndex(int k, byte[] dst)
        {
            if (dst == null || dst.Length < W * H) return false;
            IntPtr c = GifGpu.Ctx, dev = GifGpu.Dev;
            lock (GpuVideo.Pipe)
            {
                if (disposed || !Has(k) || c == IntPtr.Zero) return false;
                if (staging == IntPtr.Zero)
                {
                    D3D.TexDesc td = new D3D.TexDesc();
                    td.Width = (uint)W; td.Height = (uint)H; td.MipLevels = 1; td.ArraySize = 1;
                    td.Format = D3D.FmtR8; td.SampleCount = 1; td.Usage = 3 /* STAGING */; td.CPUAccessFlags = 0x20000 /* READ */;
                    if (Com.Fn<D3D.CreateTexFn>(dev, D3D.CreateTexture2D)(dev, ref td, IntPtr.Zero, out staging) < 0) { staging = IntPtr.Zero; return false; }
                }
                Com.Box b;
                b.Left = 0; b.Top = 0; b.Front = 0; b.Right = (uint)W; b.Bottom = (uint)H; b.Back = 1;
                Com.Fn<D3D.CopyRegionFn>(c, D3D.CopyRegion)(c, staging, 0, 0, 0, 0, idxTex, (uint)k, ref b);
                Mapped m;
                if (Com.Fn<MapFn>(c, CTX_MAP)(c, staging, 0, 1 /* READ */, 0, out m) < 0) return false;
                try
                {
                    long p0 = m.Data.ToInt64();
                    for (int y = 0; y < H; y++) Marshal.Copy(new IntPtr(p0 + (long)y * m.RowPitch), dst, y * W, W);
                }
                finally { Com.Fn<UnmapFn>(c, CTX_UNMAP)(c, staging, 0); }
            }
            return true;
        }

        // 읽어 오기용 판만 버림 (전환·저장이 끝난 뒤)
        public void DropStaging() { lock (GpuVideo.Pipe) Com.Release(ref staging); }

        public void Dispose()
        {
            lock (GpuVideo.Pipe)
            {
                disposed = true;
                Com.Release(ref staging);
                Com.Release(ref idxSrv);
                Com.Release(ref idxTex);
                Com.Release(ref palSrv);
                Com.Release(ref palTex);
            }
            GC.SuppressFinalize(this);
        }

        // 혹시 놓친 경우 (COM 해제는 아무 스레드에서나 됨)
        ~GifGpuFrames()
        {
            Com.Release(ref staging);
            Com.Release(ref idxSrv);
            Com.Release(ref idxTex);
            Com.Release(ref palSrv);
            Com.Release(ref palTex);
        }
    }
}
