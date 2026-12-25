using System;
using System.Collections.Generic;
using System.Drawing;
using System.Runtime.InteropServices;

namespace WallpaperChanger
{
    // ------------------------------------------------------------------
    // 움직이는 화면을 칸(원래 크기 장면)으로 받기: 그래픽카드 전환 효과용 (GifPlayer → LiveView)
    // ------------------------------------------------------------------
    public interface ILiveTiles
    {
        bool PullTiles(LiveTileSet set);   // 바뀐 칸이 있으면 true (처음에는 바탕 + 모든 칸)
    }

    public class LiveTileFrame
    {
        public int Index;
        public Rectangle Dest, Full;
        public RectangleF Src;
        public int SrcW, SrcH;
        public bool Alpha;
        public int[] Pixels;           // SrcW x SrcH BGRA (투명 칸은 미리 곱한 알파)
    }

    public class LiveTileSet
    {
        public bool All = true;            // 다음에 바탕부터 다 받음
        public int[] Seen;                 // 칸마다 마지막으로 받은 Ver
        public byte[] Base;                // All 일 때: 화면 크기 바탕 (투명 칸 자리는 뒤 바탕)
        public bool HasAlpha;
        public readonly List<LiveTileFrame> Changed = new List<LiveTileFrame>();
        public LiveTileFrame[] Cache;      // 칸마다 버퍼를 다시 씀
    }

    // COM 호출 도우미 (가상 함수 표 번호로 부름. 새로 등록하는 COM 은 없음). 바탕화면(Gpu.cs)·전환 효과가 같이 씀
    static class Com
    {
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate uint ReleaseFn(IntPtr self);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int QueryFn(IntPtr self, ref Guid iid, out IntPtr ppv);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int HrFn(IntPtr self);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int TargetFn(IntPtr self, IntPtr hwnd, int topmost, out IntPtr target);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int OutFn(IntPtr self, out IntPtr obj);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int SurfaceFn(IntPtr self, uint w, uint h, int format, int alphaMode, out IntPtr surface);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int PtrFn(IntPtr self, IntPtr p);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int FloatFn(IntPtr self, float v);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int IntFn(IntPtr self, int v);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int MatrixFn(IntPtr self, ref Matrix32 m);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int RectFFn(IntPtr self, ref RectF r);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int AddVisualFn(IntPtr self, IntPtr visual, int insertAbove, IntPtr reference);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int BeginDrawFn(IntPtr self, IntPtr updateRect, ref Guid iid, out IntPtr obj, out Pt offset);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate void UpdateFn(IntPtr self, IntPtr resource, uint sub, ref Box box, IntPtr data, uint rowPitch, uint depthPitch);

        [StructLayout(LayoutKind.Sequential)] public struct Matrix32 { public float M11, M12, M21, M22, M31, M32; }
        [StructLayout(LayoutKind.Sequential)] public struct RectF { public float Left, Top, Right, Bottom; }
        [StructLayout(LayoutKind.Sequential)] public struct Pt { public int X, Y; }
        [StructLayout(LayoutKind.Sequential)] public struct Box { public uint Left, Top, Front, Right, Bottom, Back; }

        static readonly Dictionary<IntPtr, Delegate> cache = new Dictionary<IntPtr, Delegate>();

        // obj 의 가상 함수 표 slot 번째 함수
        public static T Fn<T>(IntPtr obj, int slot) where T : class
        {
            IntPtr vt = Marshal.ReadIntPtr(obj);
            IntPtr f = Marshal.ReadIntPtr(vt, slot * IntPtr.Size);
            Delegate d;
            lock (cache)
            {
                if (!cache.TryGetValue(f, out d) || !(d is T))
                {
                    d = Marshal.GetDelegateForFunctionPointer(f, typeof(T));
                    cache[f] = d;
                }
            }
            return d as T;
        }

        public static void Release(ref IntPtr p)
        {
            if (p == IntPtr.Zero) return;
            IntPtr q = p;
            p = IntPtr.Zero;
            try { Fn<ReleaseFn>(q, 2)(q); } catch (Exception) { }
        }
    }

    // ------------------------------------------------------------------
    // Direct3D 11 호출 (가상 함수 표 번호. d3d11.h 순서)
    // ------------------------------------------------------------------
    static class D3D
    {
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int CreateBufferFn(IntPtr self, ref BufDesc d, IntPtr init, out IntPtr buf);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int CreateTexFn(IntPtr self, ref TexDesc d, IntPtr init, out IntPtr tex);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int CreateViewFn(IntPtr self, IntPtr res, IntPtr desc, out IntPtr view);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int CreateShaderFn(IntPtr self, IntPtr code, IntPtr len, IntPtr linkage, out IntPtr shader);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int CreateStateFn(IntPtr self, IntPtr desc, out IntPtr state);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate void SetArrFn(IntPtr self, uint start, uint num, IntPtr[] arr);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate void SetShaderFn(IntPtr self, IntPtr shader, IntPtr inst, uint num);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate void DrawFn(IntPtr self, uint count, uint start);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate void SetPtrFn(IntPtr self, IntPtr p);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate void SetIntFn(IntPtr self, int v);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate void SetRTFn(IntPtr self, uint num, IntPtr[] rtv, IntPtr dsv);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate void SetBlendFn(IntPtr self, IntPtr state, float[] factor, uint mask);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate void SetFloatsFn(IntPtr self, uint num, float[] v);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate void SetIntsFn(IntPtr self, uint num, int[] v);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate void CopyRegionFn(IntPtr self, IntPtr dst, uint dstSub, uint x, uint y, uint z, IntPtr src, uint srcSub, ref Com.Box box);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate void UpdateAllFn(IntPtr self, IntPtr res, uint sub, IntPtr box, IntPtr data, uint pitch, uint depth);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate IntPtr PtrRetFn(IntPtr self);

        [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int VideoMemFn(IntPtr self, uint node, int group, out VideoMemInfo info);
        [StructLayout(LayoutKind.Sequential)] public struct VideoMemInfo { public ulong Budget, CurrentUsage, AvailableForReservation, CurrentReservation; }
        static Guid IID_IDXGIDevice = new Guid("54ec77fa-1377-44e6-8c32-88fd5f44c84c");
        static Guid IID_IDXGIAdapter3 = new Guid("645967a4-1392-4310-a798-8053ce3e93fd");

        // 이 프로그램이 쓰는 그래픽카드 메모리 (6.7.1 기록용): 전용(그래픽카드 안) · 공유(PC 메모리). dxgi1_4.h 순서: GetAdapter 7, QueryVideoMemoryInfo 14
        // 장치를 만들 때 그래픽카드 드라이버가 장치마다 일꾼 스레드를 여럿 만들지 않게 (6.7.4 시험).
        //  D3D11_CREATE_DEVICE_PREVENT_INTERNAL_THREADING_OPTIMIZATIONS = 0x8. 이 프로그램은 그리는 양이 적어서 드라이버 일꾼이 거의 필요 없음.
        //  settings.ini 맨 위 GpuDriverThreads=true 면 예전처럼 (드라이버 마음대로)
        public static uint FewerThreads
        {
            get { return ConfigStore.RootValue("GpuDriverThreads", "false").Trim().ToLowerInvariant() == "true" ? 0u : 0x8u; }
        }

        // localBudget: 윈도우가 이 프로그램에 주는 그래픽카드 메모리 한도 (다른 프로그램이 많이 쓰면 줄어듦)
        public static bool VideoMemory(IntPtr device, out long local, out long shared, out long localBudget)
        {
            local = shared = localBudget = 0;
            if (device == IntPtr.Zero) return false;
            IntPtr dxgi = IntPtr.Zero, adapter = IntPtr.Zero, a3 = IntPtr.Zero;
            try
            {
                if (Com.Fn<Com.QueryFn>(device, 0)(device, ref IID_IDXGIDevice, out dxgi) < 0 || dxgi == IntPtr.Zero) return false;
                if (Com.Fn<Com.OutFn>(dxgi, 7)(dxgi, out adapter) < 0 || adapter == IntPtr.Zero) return false;
                if (Com.Fn<Com.QueryFn>(adapter, 0)(adapter, ref IID_IDXGIAdapter3, out a3) < 0 || a3 == IntPtr.Zero) return false;
                VideoMemInfo li, ni;
                if (Com.Fn<VideoMemFn>(a3, 14)(a3, 0, 0, out li) < 0) return false;
                if (Com.Fn<VideoMemFn>(a3, 14)(a3, 0, 1, out ni) < 0) return false;
                local = (long)li.CurrentUsage;
                shared = (long)ni.CurrentUsage;
                localBudget = (long)li.Budget;
                return true;
            }
            catch (Exception) { return false; }
            finally { Com.Release(ref a3); Com.Release(ref adapter); Com.Release(ref dxgi); }
        }

        [StructLayout(LayoutKind.Sequential)] public struct TexDesc { public uint Width, Height, MipLevels, ArraySize; public int Format; public uint SampleCount, SampleQuality; public int Usage; public uint BindFlags, CPUAccessFlags, MiscFlags; }
        [StructLayout(LayoutKind.Sequential)] public struct BufDesc { public uint ByteWidth; public int Usage; public uint BindFlags, CPUAccessFlags, MiscFlags, StructureByteStride; }

        // ID3D11Device
        public const int CreateBuffer = 3, CreateTexture2D = 5, CreateSRV = 7, CreateRTV = 9, CreateVS = 12, CreatePS = 15, CreateBlend = 20, CreateRaster = 22, CreateSampler = 23;
        // ID3D11DeviceContext
        public const int VSSetCB = 7, PSSetSRV = 8, PSSetShader = 9, PSSetSamplers = 10, VSSetShader = 11, Draw = 13, PSSetCB = 16, IASetLayout = 17,
                         IASetTopology = 24, VSSetSRV = 25, OMSetRT = 33, OMSetBlend = 35, RSSetState = 43, RSSetViewports = 44, RSSetScissor = 45,
                         CopyRegion = 46, Update = 48;
        // DXGI 형식
        public const int FmtRGBA32F = 2, FmtR32F = 41, FmtR16 = 56, FmtR8 = 61, FmtBGRA8 = 87;
        public const uint BindCB = 4, BindSRV = 8, BindRT = 0x20;

        [DllImport("d3dcompiler_47.dll", CharSet = CharSet.Ansi)]
        public static extern int D3DCompile(byte[] src, IntPtr size, string name, IntPtr defines, IntPtr include, string entry, string target, uint flags1, uint flags2, out IntPtr code, out IntPtr errors);
    }

    // ------------------------------------------------------------------
    // 전환 효과 스레드의 그래픽카드 장치 (켜 있는 동안 하나)
    // ------------------------------------------------------------------
    static class FxDev
    {
        [DllImport("d3d11.dll")] static extern int D3D11CreateDevice(IntPtr adapter, int driverType, IntPtr software, uint flags, IntPtr levels, uint numLevels, uint sdkVersion, out IntPtr device, out int level, out IntPtr context);
        [DllImport("dcomp.dll")] static extern int DCompositionCreateDevice(IntPtr dxgiDevice, ref Guid iid, out IntPtr device);

        public static IntPtr Dev, Ctx, DComp;
        public static IntPtr Sampler, Raster, BlendOpaque, BlendOver, BlendAdd, BlendPremul, CBuf;
        static string error;
        public static volatile bool Broken;
        static bool logged, fewThreads;
        static readonly Dictionary<string, byte[]> code = new Dictionary<string, byte[]>();   // 컴파일한 셰이더 (어느 스레드에서나)
        static readonly Dictionary<string, IntPtr> shaders = new Dictionary<string, IntPtr>();

        public static bool Wanted { get { return !Broken && ConfigStore.RootValue("UseGpu", "true").Trim().ToLowerInvariant() != "false"; } }

        public static bool Ensure(out string err)
        {
            err = null;
            if (CBuf != IntPtr.Zero) return true;
            if (error != null) { err = error; return false; }
            IntPtr dxgi = IntPtr.Zero;
            try
            {
                long mem0 = MemInfo.PrivateMB();
                int level;
                uint few = D3D.FewerThreads;
                int hr = D3D11CreateDevice(IntPtr.Zero, 1, IntPtr.Zero, 0x20 | few, IntPtr.Zero, 0, 7, out Dev, out level, out Ctx);
                if ((hr < 0 || Dev == IntPtr.Zero) && few != 0) { few = 0; hr = D3D11CreateDevice(IntPtr.Zero, 1, IntPtr.Zero, 0x20, IntPtr.Zero, 0, 7, out Dev, out level, out Ctx); }
                if (hr < 0) { error = "Direct3D 11 장치를 만들지 못함 (0x" + hr.ToString("X8") + ")"; err = error; return false; }
                fewThreads = few != 0;
                Guid iidDxgi = new Guid("54ec77fa-1377-44e6-8c32-88fd5f44c84c"), iidDComp = new Guid("C37EA93A-E7AA-450D-B16F-9746CB0407F3");
                hr = Com.Fn<Com.QueryFn>(Dev, 0)(Dev, ref iidDxgi, out dxgi);
                if (hr < 0) { error = "DXGI 장치 없음"; err = error; return false; }
                hr = DCompositionCreateDevice(dxgi, ref iidDComp, out DComp);
                if (hr < 0) { error = "DirectComposition 장치를 만들지 못함 (0x" + hr.ToString("X8") + ")"; err = error; return false; }
                // 샘플러 (선형, 가장자리 붙잡기)
                int[] sd = new int[13];
                sd[0] = 0x15; sd[1] = 3; sd[2] = 3; sd[3] = 3; sd[5] = 1; sd[6] = 1; sd[12] = BitConverter.ToInt32(BitConverter.GetBytes(float.MaxValue), 0);
                Sampler = State(D3D.CreateSampler, sd);
                // 래스터: 채우기, 뒤집기 안 버림, 깊이 자르기, 가위(자르기) 켬
                int[] rd = { 3, 1, 0, 0, 0, 0, 1, 1, 0, 0 };
                Raster = State(D3D.CreateRaster, rd);
                BlendOpaque = Blend(false, 2, 1);
                BlendOver = Blend(true, 5, 6);      // 색 덮기 (SRC_ALPHA, INV_SRC_ALPHA)
                BlendAdd = Blend(true, 2, 2);       // 더하기 (ONE, ONE)
                BlendPremul = Blend(true, 2, 6);    // 미리 곱한 알파 (ONE, INV_SRC_ALPHA)
                D3D.BufDesc bd = new D3D.BufDesc();
                bd.ByteWidth = 112; bd.BindFlags = D3D.BindCB;
                if (Com.Fn<D3D.CreateBufferFn>(Dev, D3D.CreateBuffer)(Dev, ref bd, IntPtr.Zero, out CBuf) < 0) { CBuf = IntPtr.Zero; error = "상수 버퍼를 만들지 못함"; err = error; return false; }
                if (Sampler == IntPtr.Zero || Raster == IntPtr.Zero || BlendOpaque == IntPtr.Zero || BlendOver == IntPtr.Zero || BlendAdd == IntPtr.Zero || BlendPremul == IntPtr.Zero)
                { error = "그리기 상태를 만들지 못함"; err = error; return false; }
                if (!logged) { logged = true; Log.Write("전환 효과도 그래픽카드로: Direct3D 11 (기능 수준 " + ((level >> 12) & 15) + "_" + ((level >> 8) & 15) + ") · DirectComposition" + (fewThreads ? " · 드라이버 스레드 줄임" : "") + MemInfo.GrowText(mem0)); }
                return true;
            }
            catch (Exception ex) { error = ex.GetType().Name + ": " + ex.Message; err = error; return false; }
            finally { Com.Release(ref dxgi); }
        }

        static IntPtr State(int slot, int[] desc)
        {
            IntPtr mem = Marshal.AllocHGlobal(desc.Length * 4);
            try
            {
                Marshal.Copy(desc, 0, mem, desc.Length);
                IntPtr s;
                return Com.Fn<D3D.CreateStateFn>(Dev, slot)(Dev, mem, out s) < 0 ? IntPtr.Zero : s;
            }
            finally { Marshal.FreeHGlobal(mem); }
        }

        static IntPtr Blend(bool on, int src, int dst)
        {
            int[] d = new int[2 + 8 * 8];
            d[2] = on ? 1 : 0; d[3] = src; d[4] = dst; d[5] = 1; d[6] = 2; d[7] = 1; d[8] = 1; d[9] = 0x0F;
            return State(D3D.CreateBlend, d);
        }

        // 셰이더 바이트코드 (뒤에서 미리 만들어 둘 수 있음)
        public static byte[] Compile(string entry, bool vertex, out string err)
        {
            err = null;
            lock (code)
            {
                byte[] b;
                if (code.TryGetValue(entry, out b)) return b;
            }
            string src = StripComments(FxShaders.Source(entry.StartsWith("PS_") ? entry.Substring(3) : entry));
            byte[] text = System.Text.Encoding.ASCII.GetBytes(src);
            IntPtr blob, errs;
            int hr;
            try { hr = D3D.D3DCompile(text, new IntPtr(text.Length), "fx", IntPtr.Zero, IntPtr.Zero, entry, vertex ? "vs_5_0" : "ps_5_0", 1 << 15, 0, out blob, out errs); }
            catch (Exception ex) { err = "셰이더 컴파일러를 쓸 수 없음 (" + ex.Message + ")"; return null; }
            try
            {
                if (hr < 0 || blob == IntPtr.Zero)
                {
                    err = entry + " 컴파일 실패 (0x" + hr.ToString("X8") + ")";
                    if (errs != IntPtr.Zero)
                    {
                        IntPtr p = Com.Fn<D3D.PtrRetFn>(errs, 3)(errs);
                        err += " " + Marshal.PtrToStringAnsi(p);
                    }
                    return null;
                }
                IntPtr ptr = Com.Fn<D3D.PtrRetFn>(blob, 3)(blob);
                int len = (int)Com.Fn<D3D.PtrRetFn>(blob, 4)(blob).ToInt64();
                byte[] bc = new byte[len];
                Marshal.Copy(ptr, bc, 0, len);
                lock (code) code[entry] = bc;
                return bc;
            }
            finally { Com.Release(ref blob); Com.Release(ref errs); }
        }

        static string StripComments(string s)
        {
            System.Text.StringBuilder sb = new System.Text.StringBuilder(s.Length);
            foreach (string line in s.Split('\n'))
            {
                int c = line.IndexOf("//", StringComparison.Ordinal);
                sb.Append(c >= 0 ? line.Substring(0, c) : line).Append('\n');
            }
            return sb.ToString();
        }

        // 장치에 만든 셰이더 (전환 효과 스레드)
        public static IntPtr Shader(string entry, bool vertex, out string err)
        {
            err = null;
            IntPtr s;
            if (shaders.TryGetValue(entry, out s)) return s;
            byte[] bc = Compile(entry, vertex, out err);
            if (bc == null) return IntPtr.Zero;
            GCHandle h = GCHandle.Alloc(bc, GCHandleType.Pinned);
            try
            {
                int hr = Com.Fn<D3D.CreateShaderFn>(Dev, vertex ? D3D.CreateVS : D3D.CreatePS)(Dev, h.AddrOfPinnedObject(), new IntPtr(bc.Length), IntPtr.Zero, out s);
                if (hr < 0) { err = entry + " 셰이더를 만들지 못함 (0x" + hr.ToString("X8") + ")"; return IntPtr.Zero; }
            }
            finally { h.Free(); }
            shaders[entry] = s;
            return s;
        }
    }

    // ------------------------------------------------------------------
    // 그래픽카드 텍스처 하나 (+ 보기)
    // ------------------------------------------------------------------
    class FxTex : IDisposable
    {
        public IntPtr Tex, Srv, Rtv;
        public int W, H;

        public static FxTex Create(int w, int h, int format, bool renderTarget, out string err)
        {
            err = null;
            FxTex t = new FxTex();
            t.W = w; t.H = h;
            D3D.TexDesc d = new D3D.TexDesc();
            d.Width = (uint)w; d.Height = (uint)h; d.MipLevels = 1; d.ArraySize = 1; d.Format = format; d.SampleCount = 1;
            d.BindFlags = D3D.BindSRV | (renderTarget ? D3D.BindRT : 0);
            IntPtr dev = FxDev.Dev;
            int hr = Com.Fn<D3D.CreateTexFn>(dev, D3D.CreateTexture2D)(dev, ref d, IntPtr.Zero, out t.Tex);
            if (hr < 0) { err = "텍스처 " + w + "x" + h + " 실패 (0x" + hr.ToString("X8") + ")"; return null; }
            hr = Com.Fn<D3D.CreateViewFn>(dev, D3D.CreateSRV)(dev, t.Tex, IntPtr.Zero, out t.Srv);
            if (hr < 0) { err = "텍스처 보기 실패"; t.Dispose(); return null; }
            if (renderTarget)
            {
                hr = Com.Fn<D3D.CreateViewFn>(dev, D3D.CreateRTV)(dev, t.Tex, IntPtr.Zero, out t.Rtv);
                if (hr < 0) { err = "그리기 대상 실패"; t.Dispose(); return null; }
            }
            return t;
        }

        public static int Bpp(int format) { return format == D3D.FmtR8 ? 1 : format == D3D.FmtR16 ? 2 : format == D3D.FmtRGBA32F ? 16 : 4; }

        // 전체 또는 rect 자리에 올림. data 는 rect 왼쪽 위부터 pitch 바이트씩
        public void Upload(IntPtr data, int pitch, Rectangle? rect)
        {
            IntPtr ctx = FxDev.Ctx;
            if (rect == null) { Com.Fn<D3D.UpdateAllFn>(ctx, D3D.Update)(ctx, Tex, 0, IntPtr.Zero, data, (uint)pitch, 0); return; }
            Rectangle r = rect.Value;
            Com.Box b; b.Left = (uint)r.X; b.Top = (uint)r.Y; b.Front = 0; b.Right = (uint)r.Right; b.Bottom = (uint)r.Bottom; b.Back = 1;
            Com.Fn<Com.UpdateFn>(ctx, D3D.Update)(ctx, Tex, 0, ref b, data, (uint)pitch, 0);
        }

        public void Upload(Array data, int pitch, Rectangle? rect)
        {
            GCHandle h = GCHandle.Alloc(data, GCHandleType.Pinned);
            try { Upload(h.AddrOfPinnedObject(), pitch, rect); }
            finally { h.Free(); }
        }

        public void Dispose() { Com.Release(ref Rtv); Com.Release(ref Srv); Com.Release(ref Tex); }
    }
}
