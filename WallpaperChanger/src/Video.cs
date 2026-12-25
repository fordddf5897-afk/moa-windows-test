using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.IO;
using System.Runtime.ExceptionServices;
using System.Runtime.InteropServices;
using System.Security;
using System.Threading;
using System.Threading.Tasks;

namespace WallpaperChanger
{
    // ------------------------------------------------------------------
    // 동영상 읽기: 윈도우에 들어 있는 Media Foundation 으로 (따로 설치할 것 없음)
    //  - H.264(대부분의 mp4/mov)는 기본으로 됨. HEVC(H.265)는 윈도우의 "HEVC 비디오 확장"이 있어야 함
    //  - 장면은 BGRA(int) 로 받아서 GIF 재생 창이 그대로 그림
    // ------------------------------------------------------------------
    [StructLayout(LayoutKind.Explicit, Size = 24)]
    struct PropVariant
    {
        [FieldOffset(0)] public ushort vt;
        [FieldOffset(8)] public long val;
    }

    [ComImport, Guid("2cd2d921-c447-44a7-a13c-4adabfc247e3"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IMFAttributes
    {
        void GetItem(); void GetItemType(); void CompareItem(); void Compare();
        [PreserveSig] int GetUINT32([In] ref Guid key, out int value);
        [PreserveSig] int GetUINT64([In] ref Guid key, out long value);
        void GetDouble(); void GetGUID(); void GetStringLength(); void GetString(); void GetAllocatedString(); void GetBlobSize();
        [PreserveSig] int GetBlob([In] ref Guid key, [Out, MarshalAs(UnmanagedType.LPArray, SizeParamIndex = 2)] byte[] buf, int size, out int blobSize);
        void GetAllocatedBlob(); void GetUnknown(); void SetItem(); void DeleteItem(); void DeleteAllItems();
        [PreserveSig] int SetUINT32([In] ref Guid key, int value);
        void SetUINT64(); void SetDouble();
        [PreserveSig] int SetGUID([In] ref Guid key, [In] ref Guid value);
        void SetString(); void SetBlob();
        [PreserveSig] int SetUnknown([In] ref Guid key, [In, MarshalAs(UnmanagedType.IUnknown)] object value);
        void LockStore(); void UnlockStore(); void GetCount(); void GetItemByIndex(); void CopyAllItems();
    }

    [ComImport, Guid("44ae0fa8-ea31-4109-8d2e-4cae4997c555"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IMFMediaType
    {
        void GetItem(); void GetItemType(); void CompareItem(); void Compare();
        [PreserveSig] int GetUINT32([In] ref Guid key, out int value);
        [PreserveSig] int GetUINT64([In] ref Guid key, out long value);
        void GetDouble(); void GetGUID(); void GetStringLength(); void GetString(); void GetAllocatedString(); void GetBlobSize();
        [PreserveSig] int GetBlob([In] ref Guid key, [Out, MarshalAs(UnmanagedType.LPArray, SizeParamIndex = 2)] byte[] buf, int size, out int blobSize);
        void GetAllocatedBlob(); void GetUnknown(); void SetItem(); void DeleteItem(); void DeleteAllItems();
        [PreserveSig] int SetUINT32([In] ref Guid key, int value);
        void SetUINT64(); void SetDouble();
        [PreserveSig] int SetGUID([In] ref Guid key, [In] ref Guid value);
        void SetString(); void SetBlob(); void SetUnknown(); void LockStore(); void UnlockStore(); void GetCount(); void GetItemByIndex(); void CopyAllItems();
        void GetMajorType(); void IsCompressedFormat(); void IsEqual(); void GetRepresentation(); void FreeRepresentation();
    }

    [ComImport, Guid("045fa593-8799-42b8-bc8d-8968c6453507"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IMFMediaBuffer
    {
        [PreserveSig] int Lock(out IntPtr buffer, out int maxLength, out int currentLength);
        [PreserveSig] int Unlock();
        [PreserveSig] int GetCurrentLength(out int length);
        void SetCurrentLength(); void GetMaxLength();
    }

    // 그래픽카드로 푼 장면이 든 버퍼 (mfobjects.h: GetResource 3, GetSubresourceIndex 4)
    [ComImport, Guid("e7174cfa-1c9e-48b1-8866-626226bfc258"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IMFDXGIBuffer
    {
        [PreserveSig] int GetResource([In] ref Guid riid, out IntPtr obj);
        [PreserveSig] int GetSubresourceIndex(out int index);
        void GetUnknown(); void SetUnknown();
    }

    [ComImport, Guid("c40a00f2-b93a-4d80-ae8c-5a1c634f58e4"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IMFSample
    {
        void GetItem(); void GetItemType(); void CompareItem(); void Compare(); void GetUINT32(); void GetUINT64();
        void GetDouble(); void GetGUID(); void GetStringLength(); void GetString(); void GetAllocatedString(); void GetBlobSize();
        void GetBlob(); void GetAllocatedBlob(); void GetUnknown(); void SetItem(); void DeleteItem(); void DeleteAllItems();
        void SetUINT32(); void SetUINT64(); void SetDouble(); void SetGUID(); void SetString(); void SetBlob(); void SetUnknown();
        void LockStore(); void UnlockStore(); void GetCount(); void GetItemByIndex(); void CopyAllItems();
        void GetSampleFlags(); void SetSampleFlags(); void GetSampleTime(); void SetSampleTime();
        [PreserveSig] int GetSampleDuration(out long duration);
        void SetSampleDuration();
        [PreserveSig] int GetBufferCount(out int count);
        [PreserveSig] int GetBufferByIndex(int index, out IMFMediaBuffer buffer);
        [PreserveSig] int ConvertToContiguousBuffer(out IMFMediaBuffer buffer);
        void AddBuffer(); void RemoveBufferByIndex(); void RemoveAllBuffers(); void GetTotalLength(); void CopyToBuffer();
    }

    [ComImport, Guid("70ae66f2-c809-4e4f-8915-bdcb406b7993"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IMFSourceReader
    {
        [PreserveSig] int GetStreamSelection(uint stream, [MarshalAs(UnmanagedType.Bool)] out bool selected);
        [PreserveSig] int SetStreamSelection(uint stream, [MarshalAs(UnmanagedType.Bool)] bool selected);
        [PreserveSig] int GetNativeMediaType(uint stream, uint index, out IMFMediaType type);
        [PreserveSig] int GetCurrentMediaType(uint stream, out IMFMediaType type);
        [PreserveSig] int SetCurrentMediaType(uint stream, IntPtr reserved, IMFMediaType type);
        [PreserveSig] int SetCurrentPosition([In] ref Guid format, [In] ref PropVariant position);
        [PreserveSig] int ReadSample(uint stream, uint flags, out uint actualStream, out uint streamFlags, out long timestamp, out IMFSample sample);
        [PreserveSig] int Flush(uint stream);
        [PreserveSig] int GetServiceForStream(uint stream, [In] ref Guid service, [In] ref Guid riid, out IntPtr obj);
        [PreserveSig] int GetPresentationAttribute(uint stream, [In] ref Guid attr, out PropVariant value);
    }

    // 디코더 (앞부분만: 속성 읽기까지)
    [ComImport, Guid("bf94c121-5b05-4e6f-8000-ba598961414d"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IMFTransform
    {
        void GetStreamLimits(); void GetStreamCount(); void GetStreamIDs(); void GetInputStreamInfo(); void GetOutputStreamInfo();
        [PreserveSig] int GetAttributes(out IMFAttributes attrs);
    }

    static class MF
    {
        public const uint FIRST_VIDEO = 0xFFFFFFFC, FIRST_AUDIO = 0xFFFFFFFD, ALL_STREAMS = 0xFFFFFFFE, MEDIASOURCE = 0xFFFFFFFF;
        public const uint F_ERROR = 0x1, F_ENDOFSTREAM = 0x2, F_TYPECHANGED = 0x20;

        public static Guid MT_MAJOR_TYPE = new Guid("48eba18e-f8c9-4687-bf11-0a74c9f96a8f");
        public static Guid MT_SUBTYPE = new Guid("f7e34c9a-42e8-4714-b74b-cb29d72c35e5");
        public static Guid MT_FRAME_SIZE = new Guid("1652c33d-d6b2-4012-b834-72030849a37d");
        public static Guid MT_DEFAULT_STRIDE = new Guid("644b4e48-1e02-4516-b0eb-c01ca9d49ac6");
        public static Guid MT_MIN_APERTURE = new Guid("d7388766-18fe-48c6-a177-ee894867c8c4");
        public static Guid MT_GEO_APERTURE = new Guid("66758743-7e5f-400d-980a-aa8596c85696");
        public static Guid MT_VIDEO_ROTATION = new Guid("c380465d-2271-428c-9b83-ecea3b4a85c1");
        public static Guid MT_AUDIO_CHANNELS = new Guid("37e48bf5-645e-4c5b-89de-ada9e29b696a");
        public static Guid MT_AUDIO_RATE = new Guid("5faeeae7-0290-4c31-9e8a-c534f68d9dba");
        public static Guid MT_AUDIO_BITS = new Guid("f2deb57f-40fa-4764-aa33-ed4f2d1ff669");
        public static Guid MT_AUDIO_ALIGN = new Guid("322de230-9eeb-43bd-ab7a-ff412251541d");
        public static Guid PD_DURATION = new Guid("6c990d33-bb8e-477a-8598-0d5d96fcd88a");
        public static Guid READER_VIDEO_PROCESSING = new Guid("fb394f3d-ccf1-42ee-bbb3-f9b845d5681d");
        public static Guid READER_D3D_MANAGER = new Guid("ec822da2-e1e9-4b29-a0d8-563c719f5269");          // MF_SOURCE_READER_D3D_MANAGER
        public static Guid READWRITE_HW_TRANSFORMS = new Guid("a634a91c-822b-41b9-a494-4de4643612b0");     // MF_READWRITE_ENABLE_HARDWARE_TRANSFORMS
        public static Guid DEC_WORKER_THREADS = new Guid("9561c3e8-ea9e-4435-9b1e-a93e691894d8");   // CODECAPI_AVDecNumWorkerThreads
        public static Guid Video = new Guid("73646976-0000-0010-8000-00aa00389b71");
        public static Guid Audio = new Guid("73647561-0000-0010-8000-00aa00389b71");
        public static Guid RGB32 = new Guid("00000016-0000-0010-8000-00aa00389b71");
        public static Guid NV12 = new Guid("3231564e-0000-0010-8000-00aa00389b71");
        public static Guid PCM = new Guid("00000001-0000-0010-8000-00aa00389b71");

        [DllImport("mfplat.dll", ExactSpelling = true)] static extern int MFStartup(int version, int flags);
        [DllImport("mfplat.dll", ExactSpelling = true)] public static extern int MFCreateAttributes(out IMFAttributes attrs, int size);
        [DllImport("mfplat.dll", ExactSpelling = true)] public static extern int MFCreateMediaType(out IMFMediaType type);
        [DllImport("mfplat.dll", ExactSpelling = true)] public static extern int MFCreateDXGIDeviceManager(out uint resetToken, out IntPtr manager);
        [DllImport("mfreadwrite.dll", ExactSpelling = true)]
        public static extern int MFCreateSourceReaderFromURL([MarshalAs(UnmanagedType.LPWStr)] string url, IMFAttributes attrs, out IMFSourceReader reader);

        static readonly object gate = new object();
        static bool started;
        static string startError;
        // 단계별 기록: settings.ini 맨 위에 VideoTrace=true 일 때만 (문제를 찾을 때)
        static int traces = -1;

        public static void Trace(string what)
        {
            if (traces < 0)
            {
                bool on = false;
                try { on = string.Equals(ConfigStore.RootValue("VideoTrace", ""), "true", StringComparison.OrdinalIgnoreCase); } catch (Exception) { }
                traces = on ? 80 : 0;
            }
            if (traces <= 0) return;
            traces--;
            Log.Write("[영상] " + what);
        }

        public static string Start()
        {
            lock (gate)
            {
                if (!started)
                {
                    started = true;
                    try
                    {
                        Trace("Media Foundation 시작");
                        int hr = MFStartup(0x00020070, 0);
                        Trace("Media Foundation 시작 결과 " + hr.ToString("X8"));
                        if (hr < 0) startError = "Media Foundation 시작 실패 (" + hr.ToString("X8") + ")";
                    }
                    catch (Exception ex) { startError = "Media Foundation 없음 (" + ex.Message + ")"; }
                }
                return startError;
            }
        }

        public static void Release(object o)
        {
            if (o != null) { try { Marshal.ReleaseComObject(o); } catch (Exception) { } }
        }

        public static string Hr(int hr)
        {
            switch ((uint)hr)
            {
                case 0xC00D36C4: return "지원하지 않는 형식 (HEVC 영상이면 윈도우의 'HEVC 비디오 확장'이 필요해요)";
                case 0xC00D5212:
                case 0xC00D36B4: return "이 영상을 풀 디코더가 없음 (HEVC 영상이면 윈도우의 'HEVC 비디오 확장'이 필요해요)";
                case 0x80070002: return "파일을 찾지 못함";
                case 0x80070020: return "다른 프로그램이 파일을 쓰는 중";
                default: return "오류 " + hr.ToString("X8");
            }
        }
    }

    // 영상 스레드 안의 오류는 (메모리 접근 오류까지) 기록만 하고 프로그램은 살려 둠
    static class Guarded
    {
        [HandleProcessCorruptedStateExceptions, SecurityCritical]
        public static void Run(string what, ThreadStart body)
        {
            try { body(); }
            catch (Exception ex) { try { Log.Write("[영상] " + what + " 중 오류: " + ex.GetType().Name + " - " + ex.Message); } catch (Exception) { } }
        }
    }

    // 영상 하나를 여는 읽기 도구 (한 스레드에서만 씀)
    class VideoReader : IDisposable
    {
        public IMFSourceReader R;
        public int Width, Height;        // 내보내는 장면 크기 (돌림 반영)
        public int FrameW, FrameH;       // 디코더가 주는 버퍼 크기
        public int Stride;               // 0 = 모름 (버퍼 길이로 계산)
        public int CropX, CropY, CropW, CropH;
        public int Rotation;             // 0/90/180/270: 바로 세우려고 장면을 반시계로 돌릴 각도
                                         //  (6.7.6: Media Foundation 값은 "내용이 반시계로 돌아가 있음"이라 세울 때는 반대(시계)로 돌림.
                                         //   예전엔 같은 방향으로 돌려 아이폰 세로 영상이 위아래 거꾸로 나왔음)
        public int MfRotation;           // 파일에 적힌 값 그대로 (기록용)
        public int NativeW, NativeH;     // 파일에 적힌 진짜 화면 크기 (디코더가 16 배수로 늘린 크기가 아니라)
        bool sizeFixed;                  // 한번 정한 내보내는 크기는 끝까지 그대로 (중간에 형식이 바뀌어도)
        public bool HasArea;             // 형식에 보이는 영역이 적혀 있음
        public bool Nv12;                // 디코더가 주는 NV12 그대로 (색 바꾸기는 여기서)
        public double Seconds;
        int[] row;

        // 먼저 디코더가 바로 주는 NV12 로 받고 색 바꾸기는 직접 함 (윈도우 색 변환기가 이 PC 에서 오류를 내서).
        // NV12 를 못 주는 영상만 윈도우 색 변환(RGB32)으로
        // 그래픽카드로 풀기 (6.7.3): 윈도우 영상 부품이 그래픽카드 영상 부품으로 NV12 장면을 풂 (색 바꾸기는 우리 셰이더가)
        public static VideoReader OpenGpu(string path, object d3dManager, out string error)
        {
            VideoReader v = Open(path, false, d3dManager, out error);
            if (error != null && error.StartsWith("!")) error = error.Substring(1);
            return v;
        }

        public static VideoReader Open(string path, out string error)
        {
            VideoReader v = Open(path, false, out error);
            if (v != null || error == null || error.StartsWith("!")) { if (error != null && error.StartsWith("!")) error = error.Substring(1); return v; }
            string first = error;
            v = Open(path, true, out error);
            if (v == null) error = first;
            return v;
        }

        static VideoReader Open(string path, bool rgb, out string error)
        {
            return Open(path, rgb, null, out error);
        }

        static VideoReader Open(string path, bool rgb, object d3dManager, out string error)
        {
            error = MF.Start();
            if (error != null) { error = "!" + error; return null; }
            IMFAttributes attrs = null;
            IMFSourceReader r = null;
            try
            {
                string name = Path.GetFileName(path);
                MF.Trace(name + ": 열기 (" + (rgb ? "RGB32" : "NV12") + ")");
                int hr;
                if (rgb)
                {
                    hr = MF.MFCreateAttributes(out attrs, 2);
                    if (hr < 0) { error = "!" + MF.Hr(hr); return null; }
                    Guid g = MF.READER_VIDEO_PROCESSING;
                    attrs.SetUINT32(ref g, 1);   // YUV → RGB32 바꿔서 줌
                }
                else if (d3dManager != null)
                {
                    hr = MF.MFCreateAttributes(out attrs, 2);
                    if (hr < 0) { error = "!" + MF.Hr(hr); return null; }
                    Guid gm = MF.READER_D3D_MANAGER, gh = MF.READWRITE_HW_TRANSFORMS;
                    hr = attrs.SetUnknown(ref gm, d3dManager);
                    if (hr < 0) { error = "!그래픽카드 장치를 넘기지 못함 (" + hr.ToString("X8") + ")"; return null; }
                    attrs.SetUINT32(ref gh, 1);
                }
                hr = MF.MFCreateSourceReaderFromURL(path, attrs, out r);
                MF.Trace(name + ": 읽기 도구 " + hr.ToString("X8"));
                if (hr < 0) { error = "!" + MF.Hr(hr); return null; }
                r.SetStreamSelection(MF.ALL_STREAMS, false);
                hr = r.SetStreamSelection(MF.FIRST_VIDEO, true);
                if (hr < 0) { error = "!영상 트랙이 없음"; MF.Release(r); r = null; return null; }

                VideoReader v = new VideoReader();
                v.R = r;
                v.Nv12 = !rgb;
                IMFMediaType native;
                if (r.GetNativeMediaType(MF.FIRST_VIDEO, 0, out native) >= 0)
                {
                    int rot;
                    Guid k = MF.MT_VIDEO_ROTATION;
                    if (native.GetUINT32(ref k, out rot) >= 0)
                    {
                        v.MfRotation = ((rot % 360) + 360) % 360;
                        v.Rotation = (360 - v.MfRotation) % 360;
                    }
                    long ns;
                    Guid nk = MF.MT_FRAME_SIZE;
                    if (native.GetUINT64(ref nk, out ns) >= 0) { v.NativeW = (int)(ns >> 32); v.NativeH = (int)(ns & 0xFFFFFFFF); }
                    MF.Release(native);
                }
                IMFMediaType want;
                MF.MFCreateMediaType(out want);
                Guid mk = MF.MT_MAJOR_TYPE, mv = MF.Video, sk = MF.MT_SUBTYPE, sv = rgb ? MF.RGB32 : MF.NV12;
                want.SetGUID(ref mk, ref mv);
                want.SetGUID(ref sk, ref sv);
                MF.Trace(name + ": 돌림 " + v.MfRotation + " (세울 때 반시계 " + v.Rotation + ")");
                hr = r.SetCurrentMediaType(MF.FIRST_VIDEO, IntPtr.Zero, want);
                MF.Release(want);
                MF.Trace(name + ": " + (rgb ? "RGB32" : "NV12") + " 형식 " + hr.ToString("X8"));
                if (hr < 0)
                {
                    // 디코더가 없으면(HEVC 등) 다른 방식으로 해도 소용없음
                    error = ((uint)hr == 0xC00D5212 || (uint)hr == 0xC00D36B4) && !rgb ? MF.Hr(hr) + "|" : MF.Hr(hr);
                    if (error.EndsWith("|")) error = "!" + error.TrimEnd('|');
                    MF.Release(r); r = null; return null;
                }
                LimitDecoderThreads(r, name);
                if (!v.ReadType()) { error = "영상 크기를 읽지 못함"; MF.Release(r); r = null; return null; }
                // HEVC 등은 첫 장면을 풀어 봐야 진짜 크기(예: 1088 → 1080)를 알려 줌 → 한 장 미리 풀어 크기를 정하고 처음으로 되감기
                if (!v.HasArea && (v.FrameW % 16 == 0 || v.FrameH % 16 == 0)) v.Prime(name);
                MF.Trace(name + ": 장면 " + v.FrameW + "x" + v.FrameH + " 보이는 곳 " + v.CropX + "," + v.CropY + " " + v.CropW + "x" + v.CropH + " 줄 " + v.Stride);

                PropVariant pv;
                Guid dk = MF.PD_DURATION;
                if (r.GetPresentationAttribute(MF.MEDIASOURCE, ref dk, out pv) >= 0) v.Seconds = pv.val / 1e7;
                MF.Trace(name + ": 길이 " + v.Seconds.ToString("0.0") + "초, 열기 끝");
                r = null;
                return v;
            }
            catch (Exception ex) { error = ex.Message; return null; }
            finally { MF.Release(attrs); if (r != null) MF.Release(r); }
        }

        // 디코더 일꾼 수 줄이기: 기본은 CPU 코어 수만큼이라 코어가 많은 PC 에서는 장면 버퍼를 그만큼 더 잡아 메모리를 많이 씀
        //  바탕화면 영상(보통 HD 30장)은 몇 개로 충분. settings.ini 맨 위 VideoThreads (0 = 디코더에 맡김, 기본 4)
        static bool threadsLogged;
        static void LimitDecoderThreads(IMFSourceReader r, string name)
        {
            int n = 4;
            int.TryParse(ConfigStore.RootValue("VideoThreads", "4"), out n);
            if (n <= 0) return;
            IntPtr p = IntPtr.Zero;
            object o = null;
            IMFAttributes a = null;
            try
            {
                Guid none = Guid.Empty, iid = typeof(IMFTransform).GUID;
                int hr = r.GetServiceForStream(MF.FIRST_VIDEO, ref none, ref iid, out p);
                if (hr < 0 || p == IntPtr.Zero) { MF.Trace(name + ": 디코더 찾기 " + hr.ToString("X8")); return; }
                o = Marshal.GetObjectForIUnknown(p);
                IMFTransform t = o as IMFTransform;
                if (t == null || t.GetAttributes(out a) < 0 || a == null) { MF.Trace(name + ": 디코더 속성 없음"); return; }
                Guid k = MF.DEC_WORKER_THREADS;
                hr = a.SetUINT32(ref k, n);
                MF.Trace(name + ": 디코더 일꾼 " + n + "개 " + hr.ToString("X8"));
                if (!threadsLogged) { threadsLogged = true; Log.Write("영상 디코더 일꾼 수: " + n + "개로 " + (hr >= 0 ? "정함" : "못 정함(" + hr.ToString("X8") + ")")); }
            }
            catch (Exception ex) { MF.Trace(name + ": 디코더 일꾼 설정 실패 " + ex.Message); }
            finally
            {
                MF.Release(a);
                MF.Release(o);
                if (p != IntPtr.Zero) Marshal.Release(p);
            }
        }

        public bool ReadType()
        {
            IMFMediaType t;
            if (R.GetCurrentMediaType(MF.FIRST_VIDEO, out t) < 0) return false;
            try
            {
                long size;
                Guid fk = MF.MT_FRAME_SIZE;
                if (t.GetUINT64(ref fk, out size) < 0) return false;
                FrameW = (int)(size >> 32);
                FrameH = (int)(size & 0xFFFFFFFF);
                int stride;
                Guid sk = MF.MT_DEFAULT_STRIDE;
                Stride = t.GetUINT32(ref sk, out stride) >= 0 ? stride : 0;
                CropX = 0; CropY = 0; CropW = FrameW; CropH = FrameH;
                // 보이는 영역: 최소 표시 영역 → 기하 영역 → 파일에 적힌 크기 순서로
                bool area = ReadArea(t, MF.MT_MIN_APERTURE) || ReadArea(t, MF.MT_GEO_APERTURE);
                HasArea = area;
                if (!area && NativeW > 0 && NativeH > 0)
                {
                    CropW = Math.Min(CropW, NativeW);   // 디코더가 16 배수로 늘린 줄(예: 1080 → 1088)은 잘라 냄
                    CropH = Math.Min(CropH, NativeH);
                }
                if (!sizeFixed)
                {
                    bool swap = Rotation == 90 || Rotation == 270;
                    Width = swap ? CropH : CropW;
                    Height = swap ? CropW : CropH;
                    sizeFixed = true;
                }
                return FrameW > 0 && FrameH > 0;
            }
            finally { MF.Release(t); }
        }

        void Prime(string name)
        {
            int w0 = Width, h0 = Height;
            for (int i = 0; i < 20; i++)
            {
                uint idx, fl;
                long ts;
                IMFSample s;
                int hr = R.ReadSample(MF.FIRST_VIDEO, 0, out idx, out fl, out ts, out s);
                if (hr < 0) break;
                if (s != null) MF.Release(s);
                if ((fl & MF.F_TYPECHANGED) != 0 || s != null)
                {
                    sizeFixed = false;
                    if (!ReadType()) { Width = w0; Height = h0; sizeFixed = true; }
                }
                if (s != null || (fl & (MF.F_ENDOFSTREAM | MF.F_ERROR)) != 0) break;
            }
            if (Width <= 0 || Height <= 0) { Width = w0; Height = h0; }
            Seek(0);
            if (Width != w0 || Height != h0) MF.Trace(name + ": 첫 장면 뒤 진짜 크기 " + w0 + "x" + h0 + " → " + Width + "x" + Height);
        }

        bool ReadArea(IMFMediaType t, Guid key)
        {
            byte[] area = new byte[16];
            int got;
            if (t.GetBlob(ref key, area, 16, out got) < 0 || got < 16) return false;
            int ox = BitConverter.ToInt16(area, 2), oy = BitConverter.ToInt16(area, 6);
            int cw = BitConverter.ToInt32(area, 8), ch = BitConverter.ToInt32(area, 12);
            if (cw <= 0 || ch <= 0 || ox < 0 || oy < 0 || ox + cw > FrameW || oy + ch > FrameH) return false;
            CropX = ox; CropY = oy; CropW = cw; CropH = ch;
            return true;
        }

        // 지금 장면에서 실제로 복사할 크기 (내보내는 크기를 넘지 않게. 형식이 중간에 바뀌어도 안전)
        void CopySize(out int cw, out int ch)
        {
            bool swap = Rotation == 90 || Rotation == 270;
            cw = Math.Min(CropW, swap ? Height : Width);
            ch = Math.Min(CropH, swap ? Width : Height);
        }

        public void Seek(long ticks)
        {
            PropVariant pv = new PropVariant();
            pv.vt = 20;   // VT_I8
            pv.val = ticks;
            Guid g = Guid.Empty;
            R.SetCurrentPosition(ref g, ref pv);
        }

        // 장면 하나를 dst(Width x Height, BGRA int) 로. 돌림·잘라냄 반영
        public bool Copy(IMFSample s, int[] dst)
        {
            IMFMediaBuffer b;
            if (s.ConvertToContiguousBuffer(out b) < 0 || b == null) return false;
            try
            {
                IntPtr p;
                int max, cur;
                if (b.Lock(out p, out max, out cur) < 0) return false;
                try
                {
                    if (Nv12) return CopyNv12(p, cur, dst);
                    int stride = Stride != 0 ? Stride : (FrameH > 0 ? cur / FrameH : FrameW * 4);
                    if (Math.Abs(stride) < FrameW * 4) stride = FrameW * 4;
                    long top = p.ToInt64();
                    if (stride < 0) top += (long)(-stride) * (FrameH - 1);   // 아래에서 위로 쌓인 그림
                    long limit = p.ToInt64() + cur;
                    int cwc, chc;
                    CopySize(out cwc, out chc);
                    if (dst.Length < Width * Height) return false;
                    if (row == null || row.Length < cwc) row = new int[cwc];
                    int W = Width;
                    for (int y = 0; y < chc; y++)
                    {
                        long a = top + (long)(y + CropY) * stride + CropX * 4L;
                        if (a < p.ToInt64() || a + cwc * 4L > limit) break;
                        if (Rotation == 0)
                        {
                            Marshal.Copy(new IntPtr(a), dst, y * W, cwc);
                            continue;
                        }
                        Marshal.Copy(new IntPtr(a), row, 0, cwc);
                        for (int x = 0; x < cwc; x++)
                        {
                            int o;
                            if (Rotation == 90) o = (cwc - 1 - x) * W + y;            // 반시계 90도
                            else if (Rotation == 180) o = (chc - 1 - y) * W + (cwc - 1 - x);
                            else o = x * W + (chc - 1 - y);                         // 270 = 시계 90도
                            dst[o] = row[x];
                        }
                    }
                    return true;
                }
                finally { b.Unlock(); }
            }
            finally { MF.Release(b); }
        }

        // NV12(밝기 한 판 + 색 반쪽 판) → BGRA. HD 이상은 BT.709, 그 아래는 BT.601 (좁은 범위)
        bool CopyNv12(IntPtr p, int cur, int[] dst)
        {
            int pitch = Stride != 0 ? Math.Abs(Stride) : 0;
            if (pitch == 0 && FrameH > 0) pitch = (int)(cur / (FrameH * 3L / 2));
            if (pitch < FrameW) pitch = FrameW;
            if ((long)pitch * FrameH * 3 / 2 > cur) return false;
            if (CropY + CropH > FrameH || CropX + CropW > FrameW) return false;
            if (dst.Length < Width * Height) return false;
            long yBase = p.ToInt64(), uvBase = yBase + (long)pitch * FrameH;
            bool hd = CropW * CropH >= 1280 * 720;
            int cr = hd ? 459 : 409, cgu = hd ? 55 : 100, cgv = hd ? 136 : 208, cb = hd ? 541 : 516;
            int cw, ch;
            CopySize(out cw, out ch);
            int cx = CropX, cy = CropY, cx0 = CropX & ~1;
            int uvLen = Math.Min(((cx + cw - 1) & ~1) + 2 - cx0, pitch - cx0);
            int W = Width, rot = Rotation;
            Parallel.For(0, ch, () => new byte[cw + uvLen + 2], (y, st, buf) =>
            {
                int sy = y + cy;
                Marshal.Copy(new IntPtr(yBase + (long)sy * pitch + cx), buf, 0, cw);
                Marshal.Copy(new IntPtr(uvBase + (long)(sy >> 1) * pitch + cx0), buf, cw, uvLen);
                for (int x = 0; x < cw; x++)
                {
                    int c = 298 * (buf[x] - 16) + 128;
                    int ui = cw + (((x + cx) & ~1) - cx0);
                    int u = buf[ui] - 128, v = buf[ui + 1] - 128;
                    int r = (c + cr * v) >> 8, g = (c - cgu * u - cgv * v) >> 8, bl = (c + cb * u) >> 8;
                    if (r < 0) r = 0; else if (r > 255) r = 255;
                    if (g < 0) g = 0; else if (g > 255) g = 255;
                    if (bl < 0) bl = 0; else if (bl > 255) bl = 255;
                    int px = unchecked((int)0xFF000000) | (r << 16) | (g << 8) | bl;
                    int o;
                    if (rot == 0) o = y * W + x;
                    else if (rot == 90) o = (cw - 1 - x) * W + y;
                    else if (rot == 180) o = (ch - 1 - y) * W + (cw - 1 - x);
                    else o = x * W + (ch - 1 - y);
                    dst[o] = px;
                }
                return buf;
            }, buf => { });
            return true;
        }

        public void Dispose()
        {
            MF.Release(R);
            R = null;
        }
    }

    // 동영상 도구 (Core 의 Media.Video)
    public class MfVideo : IVideoTools, IVideoResume, IVideoGpu
    {
        class ProbeInfo { public int W, H, Rot; public double Sec; public string Error; public DateTime At; }
        readonly Dictionary<string, ProbeInfo> probes = new Dictionary<string, ProbeInfo>(StringComparer.OrdinalIgnoreCase);

        public bool Probe(string path, out int width, out int height, out double seconds, out string error)
        {
            width = height = 0; seconds = 0; error = null;
            string key;
            FileFacts.Stamp stamp;
            try { FileInfo fi = new FileInfo(path); key = path + "|" + fi.LastWriteTimeUtc.Ticks + "|" + fi.Length; stamp = new FileFacts.Stamp(path, fi.LastWriteTimeUtc.Ticks, fi.Length); }
            catch (Exception ex) { error = ex.Message; return false; }
            ProbeInfo pi;
            lock (probes) probes.TryGetValue(key, out pi);
            if (pi != null && pi.Error != null && (DateTime.UtcNow - pi.At).TotalMinutes >= 5) pi = null;   // 6.9.3: 못 열었던 것은 5분 뒤 다시 확인
            if (pi == null)
            {
                // 6.7.9: 전에 켜졌을 때 확인해 둔 영상이면 다시 열지 않음 (파일이 바뀌면 다시 확인)
                int kw, kh, krot; double ksec;
                if (FileFacts.TryGet(stamp, out kw, out kh, out ksec, out krot))
                {
                    pi = new ProbeInfo();
                    pi.W = kw; pi.H = kh; pi.Sec = ksec; pi.Rot = krot;
                    lock (probes) probes[key] = pi;
                }
            }
            if (pi == null)
            {
                pi = new ProbeInfo();
                string err = null;
                Stopwatch sw = Stopwatch.StartNew();
                Thread t = new Thread(delegate ()
                {
                    Guarded.Run("영상 확인", delegate
                    {
                        VideoReader r = VideoReader.Open(path, out err);
                        if (r != null) { pi.W = r.Width; pi.H = r.Height; pi.Sec = r.Seconds; pi.Rot = r.MfRotation; r.Dispose(); }
                        else if (err == null) err = "열지 못함";
                    });
                    if (pi.W == 0 && err == null) err = "열다가 오류";
                });
                t.IsBackground = true;
                t.SetApartmentState(ApartmentState.MTA);
                t.Start();
                if (!t.Join(15000)) err = "열기 시간 초과";
                pi.Error = err;
                pi.At = DateTime.UtcNow;
                Log.Write("영상 확인: " + Path.GetFileName(path) + " - " + (err == null ? pi.W + "x" + pi.H + ", " + pi.Sec.ToString("0.0") + "초" +
                          (pi.Rot != 0 ? ", 돌려서 저장됨 " + pi.Rot + "도(시계 방향으로 세움)" : "") : err) +
                          " (" + sw.ElapsedMilliseconds + "ms)");
                lock (probes) probes[key] = pi;
                if (pi.Error == null && pi.W > 0 && pi.H > 0) FileFacts.Put(stamp, pi.W, pi.H, pi.Sec, pi.Rot);
            }
            width = pi.W; height = pi.H; seconds = pi.Sec; error = pi.Error;
            return pi.Error == null && pi.W > 0;
        }

        public Bitmap Frame(string path, double sec, int maxW, int maxH, out string error)
        {
            Bitmap result = null;
            string err = null;
            Thread t = new Thread(delegate ()
            {
                Guarded.Run("장면 읽기", delegate { FrameBody(path, sec, ref result, ref err); });
                if (result == null && err == null) err = "장면 읽기 오류";
            });
            t.IsBackground = true;
            t.SetApartmentState(ApartmentState.MTA);
            t.Start();
            if (!t.Join(20000)) err = "장면 읽기 시간 초과";
            error = err;
            if (result != null && maxW > 0 && maxH > 0 && (result.Width > maxW || result.Height > maxH))
            {
                double sc = Math.Min((double)maxW / result.Width, (double)maxH / result.Height);
                Bitmap small = new Bitmap(Math.Max(1, (int)(result.Width * sc)), Math.Max(1, (int)(result.Height * sc)), PixelFormat.Format32bppRgb);
                using (Graphics g = Graphics.FromImage(small))
                {
                    g.InterpolationMode = InterpolationMode.HighQualityBilinear;
                    g.DrawImage(result, new Rectangle(0, 0, small.Width, small.Height));
                }
                result.Dispose();
                result = small;
            }
            return result;
        }

        static void FrameBody(string path, double sec, ref Bitmap result, ref string err)
        {
                VideoReader r = VideoReader.Open(path, out err);
                if (r == null) return;
                try
                {
                    long target = (long)(sec * 1e7);
                    if (target > 0) r.Seek(target);
                    int[] px = null;
                    for (int guard = 0; guard < 3000; guard++)
                    {
                        uint idx, fl;
                        long ts;
                        IMFSample s;
                        if (guard < 3) MF.Trace(Path.GetFileName(path) + ": 장면 요청");
                        int hr = r.R.ReadSample(MF.FIRST_VIDEO, 0, out idx, out fl, out ts, out s);
                        if (guard < 3) MF.Trace(Path.GetFileName(path) + ": 장면 받음 " + hr.ToString("X8") + " 표시 " + fl.ToString("X") + " " + (s == null ? "없음" : (ts / 1e7).ToString("0.00") + "초"));
                        if (hr < 0) { err = MF.Hr(hr); break; }
                        if ((fl & MF.F_TYPECHANGED) != 0) r.ReadType();
                        if (s == null) { if ((fl & MF.F_ENDOFSTREAM) != 0) break; continue; }
                        try
                        {
                            if (ts + 5000 < target) continue;   // 구간 시작 전 장면 (재생할 때와 같은 규칙)
                            px = new int[r.Width * r.Height];
                            MF.Trace(Path.GetFileName(path) + ": 장면 복사 (" + (ts / 1e7).ToString("0.00") + "초)");
                            if (!r.Copy(s, px)) { px = null; err = "장면을 읽지 못함"; }
                            MF.Trace(Path.GetFileName(path) + ": 장면 복사 끝");
                            break;
                        }
                        finally { MF.Release(s); }
                    }
                    if (px == null) { if (err == null) err = "그 시각에 장면이 없음"; return; }
                    Bitmap b = new Bitmap(r.Width, r.Height, PixelFormat.Format32bppRgb);
                    BitmapData d = b.LockBits(new Rectangle(0, 0, r.Width, r.Height), ImageLockMode.WriteOnly, PixelFormat.Format32bppRgb);
                    try
                    {
                        for (int y = 0; y < r.Height; y++)
                            Marshal.Copy(px, y * r.Width, new IntPtr(d.Scan0.ToInt64() + (long)y * d.Stride), r.Width);
                    }
                    finally { b.UnlockBits(d); }
                    result = b;
                }
                catch (Exception ex) { err = ex.Message; }
                finally { r.Dispose(); }
        }

        public IVideoFeed OpenFeed(string path, double start, double end, double speed)
        {
            return new VideoFeed(path, start, end, speed, 0);
        }

        // 쉬었다가 이어 볼 때: 구간 안 resumeMs 자리부터 (반복은 구간 처음으로)
        public IVideoFeed OpenFeedAt(string path, double start, double end, double speed, double resumeMs)
        {
            return new VideoFeed(path, start, end, speed, resumeMs);
        }

        public IVideoFeed OpenGpuFeed(string path, double start, double end, double speed, double resumeMs)
        {
            return new GpuVideoFeed(path, start, end, speed, resumeMs);
        }
    }

    // 영상 풀기가 더 알려 주는 것 (6.7.1): 지금 장면의 구간 안 자리, 들고 있는 장면 메모리
    public interface IVideoPosition
    {
        double PositionMs { get; }     // 지금 보이는 장면의 구간 안 시각 (ms, 속도 반영)
        long BufferBytes { get; }      // 미리 풀어 둔 장면들 (지금 장면 포함)
    }

    public interface IVideoResume
    {
        IVideoFeed OpenFeedAt(string path, double start, double end, double speed, double resumeMs);
    }

    // 그래픽카드로 푸는 영상 (6.7.3). 못 열면 저절로 CPU 로 풂
    public interface IVideoGpu
    {
        IVideoFeed OpenGpuFeed(string path, double start, double end, double speed, double resumeMs);
    }

    // ------------------------------------------------------------------
    // 영상 장면을 차례로 풀어 두는 일꾼 (스레드 하나). 구간 끝에 가면 시작으로 돌아가 끊김 없이 반복
    //  장면 시각(ms)은 재생 시작 = 0 기준, 속도 반영, 반복할 때마다 이어서 늘어남
    // ------------------------------------------------------------------
    public class VideoFeed : IVideoFeed, IVideoPosition
    {
        struct Frm { public int[] Px; public double T, Pos; }
        const int Cap = 4;                     // 미리 풀어 두는 장면 수

        readonly string path;
        readonly double start, end, speed, resume;
        double currentPos;
        int disposed;
        static int live;
        public static int Live { get { return live; } }   // 지금 열려 있는 영상 풀기 수 (기록용)
        readonly Queue<Frm> q = new Queue<Frm>();
        readonly Stack<int[]> pool = new Stack<int[]>();
        readonly ManualResetEvent first = new ManualResetEvent(false);
        readonly Thread thread;
        volatile bool stop;
        int w, h;
        int[] current;
        string error;
        public int Loops;

        public VideoFeed(string path, double start, double end, double speed, double resumeMs)
        {
            this.path = path;
            this.start = Math.Max(0, start);
            this.end = end;
            this.speed = speed <= 0 ? 1 : speed;
            this.resume = Math.Max(0, resumeMs);
            Interlocked.Increment(ref live);
            thread = new Thread(delegate () { Guarded.Run("영상 풀기", Run); first.Set(); });
            thread.Name = "영상 풀기";
            thread.IsBackground = true;
            thread.SetApartmentState(ApartmentState.MTA);
            thread.Start();
        }

        public int Width { get { return w; } }
        public int Height { get { return h; } }
        public int[] Current { get { return current; } }
        public string Error { get { return error; } }
        public double PositionMs { get { lock (q) return currentPos; } }
        public long BufferBytes
        {
            get { lock (q) return (long)(q.Count + pool.Count + (current != null ? 1 : 0)) * w * h * 4; }
        }

        public bool WaitFirst(int ms)
        {
            first.WaitOne(ms);
            return current != null;
        }

        void Run()
        {
            VideoReader r = null;
            try
            {
                r = VideoReader.Open(path, out error);
                if (r == null) return;
                w = r.Width; h = r.Height;
                long startT = (long)(start * 1e7);
                long endT = end > 0 ? (long)(end * 1e7) : long.MaxValue;
                // 이어 보기 (6.7.2): 그 자리 앞 키 장면부터 바로 보여 줌 (그 자리까지 풀며 기다리지 않음). 반복은 구간 처음부터
                long seekT = resume > 0 ? startT + (long)(resume * 1e4 * speed) : startT;
                if (seekT >= endT) seekT = startT;
                if (seekT > 0) r.Seek(seekT);
                double loopBase = 0, lastDisp = -1, interval = 33;
                long lastTs = -1;
                int inLoop = 0;   // 이번 바퀴에 나온 장면 수
                while (!stop)
                {
                    uint idx, fl;
                    long ts;
                    IMFSample s;
                    int hr = r.R.ReadSample(MF.FIRST_VIDEO, 0, out idx, out fl, out ts, out s);
                    if (hr < 0 || (fl & MF.F_ERROR) != 0) { error = MF.Hr(hr < 0 ? hr : unchecked((int)0x80004005)); break; }
                    if ((fl & MF.F_TYPECHANGED) != 0) r.ReadType();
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
                                int[] buf = Rent(r.Width * r.Height);
                                if (current == null) MF.Trace(Path.GetFileName(path) + ": 재생 첫 장면 (" + (ts / 1e7).ToString("0.00") + "초)");
                                if (r.Copy(s, buf)) Push(buf, disp, pos);
                                else lock (q) pool.Push(buf);
                            }
                        }
                        finally { MF.Release(s); }
                    }
                    if (loop)
                    {
                        if (lastDisp < 0) { error = "구간에 장면이 없음"; break; }
                        // 6.9.9: 처음으로 되감아지지 않는 영상 (한 바퀴에 장면이 하나도 없음) → 마지막 장면에서 멈춤. 전에는 쉬지 않고 되감아서 CPU 를 계속 썼음
                        if (inLoop == 0) { error = "처음으로 되감지 못함"; break; }
                        inLoop = 0;
                        loopBase = lastDisp + interval;   // 마지막 장면 다음 시각부터 다시 처음 장면
                        lastTs = -1;
                        Loops++;
                        r.Seek(startT);
                    }
                }
            }
            catch (Exception ex) { error = ex.Message; }
            finally
            {
                if (r != null) r.Dispose();
                first.Set();
            }
        }

        int[] Rent(int n)
        {
            lock (q)
            {
                while (pool.Count > 0)
                {
                    int[] a = pool.Pop();
                    if (a.Length == n) return a;
                }
            }
            return new int[n];
        }

        void Push(int[] buf, double t, double pos)
        {
            lock (q)
            {
                if (current == null)
                {
                    current = buf;   // 첫 장면은 바로 보이는 장면
                    currentPos = pos;
                    first.Set();
                    return;
                }
                while (q.Count >= Cap && !stop) Monitor.Wait(q, 250);
                if (stop) { pool.Push(buf); return; }
                Frm f = new Frm();
                f.Px = buf;
                f.T = t;
                f.Pos = pos;
                q.Enqueue(f);
            }
        }

        public bool TryAdvance(double clockMs, out double nextDueMs)
        {
            lock (q)
            {
                bool changed = false;
                while (q.Count > 0 && q.Peek().T <= clockMs + 1)
                {
                    Frm f = q.Dequeue();
                    if (current != null) pool.Push(current);
                    current = f.Px;
                    currentPos = f.Pos;
                    changed = true;
                }
                if (changed) Monitor.PulseAll(q);
                nextDueMs = q.Count > 0 ? q.Peek().T : clockMs + 10;
                return changed;
            }
        }

        public void Dispose()
        {
            if (Interlocked.Exchange(ref disposed, 1) != 0) return;
            stop = true;
            lock (q) Monitor.PulseAll(q);
            thread.Join(3000);
            lock (q) { q.Clear(); pool.Clear(); }
            Interlocked.Decrement(ref live);
        }
    }

    // ------------------------------------------------------------------
    // 영상 소리 (기본은 끔). 영상과 같은 구간을 같이 반복. 속도를 바꾼 구간은 소리 없음
    // ------------------------------------------------------------------
    public class AudioFeed : IDisposable
    {
        [StructLayout(LayoutKind.Sequential, Pack = 2)]
        struct WAVEFORMATEX
        {
            public ushort wFormatTag; public ushort nChannels; public int nSamplesPerSec; public int nAvgBytesPerSec;
            public ushort nBlockAlign; public ushort wBitsPerSample; public ushort cbSize;
        }
        [StructLayout(LayoutKind.Sequential)]
        struct WAVEHDR
        {
            public IntPtr lpData; public int dwBufferLength; public int dwBytesRecorded; public IntPtr dwUser;
            public int dwFlags; public int dwLoops; public IntPtr lpNext; public IntPtr reserved;
        }
        [DllImport("winmm.dll")] static extern int waveOutOpen(out IntPtr hwo, int device, ref WAVEFORMATEX fmt, IntPtr cb, IntPtr inst, int flags);
        [DllImport("winmm.dll")] static extern int waveOutPrepareHeader(IntPtr hwo, IntPtr hdr, int size);
        [DllImport("winmm.dll")] static extern int waveOutUnprepareHeader(IntPtr hwo, IntPtr hdr, int size);
        [DllImport("winmm.dll")] static extern int waveOutWrite(IntPtr hwo, IntPtr hdr, int size);
        [DllImport("winmm.dll")] static extern int waveOutPause(IntPtr hwo);
        [DllImport("winmm.dll")] static extern int waveOutRestart(IntPtr hwo);
        [DllImport("winmm.dll")] static extern int waveOutReset(IntPtr hwo);
        [DllImport("winmm.dll")] static extern int waveOutClose(IntPtr hwo);

        const int Buffers = 4;
        readonly string path;
        readonly double start, end;
        readonly Thread thread;
        readonly ManualResetEvent ready = new ManualResetEvent(false);
        readonly ManualResetEvent go = new ManualResetEvent(false);
        volatile bool stop;
        public volatile bool Hold;   // 6.9.9: 방해 금지 — 소리도 멈춤 (풀리면 멈춘 자리부터 이어서)
        public string Error;

        public AudioFeed(string path, double start, double end)
        {
            this.path = path;
            this.start = Math.Max(0, start);
            this.end = end;
            thread = new Thread(delegate () { Guarded.Run("영상 소리", Run); ready.Set(); });
            thread.Name = "영상 소리";
            thread.IsBackground = true;
            thread.SetApartmentState(ApartmentState.MTA);
            thread.Start();
        }

        public bool WaitReady(int ms) { ready.WaitOne(ms); return Error == null; }
        public void Play() { go.Set(); }

        void Run()
        {
            IMFSourceReader r = null;
            IntPtr hwo = IntPtr.Zero;
            IntPtr[] hdrs = new IntPtr[Buffers];
            IntPtr[] data = new IntPtr[Buffers];
            bool[] queued = new bool[Buffers];
            int hdrSize = Marshal.SizeOf(typeof(WAVEHDR));
            int flagsOff = (int)Marshal.OffsetOf(typeof(WAVEHDR), "dwFlags");
            int lenOff = (int)Marshal.OffsetOf(typeof(WAVEHDR), "dwBufferLength");
            try
            {
                Error = MF.Start();
                if (Error != null) return;
                int hr = MF.MFCreateSourceReaderFromURL(path, null, out r);
                if (hr < 0) { Error = MF.Hr(hr); return; }
                r.SetStreamSelection(MF.ALL_STREAMS, false);
                if (r.SetStreamSelection(MF.FIRST_AUDIO, true) < 0) { Error = "소리 트랙이 없음"; return; }
                IMFMediaType want;
                MF.MFCreateMediaType(out want);
                Guid mk = MF.MT_MAJOR_TYPE, ma = MF.Audio, sk = MF.MT_SUBTYPE, sp = MF.PCM, bk = MF.MT_AUDIO_BITS;
                want.SetGUID(ref mk, ref ma);
                want.SetGUID(ref sk, ref sp);
                want.SetUINT32(ref bk, 16);
                hr = r.SetCurrentMediaType(MF.FIRST_AUDIO, IntPtr.Zero, want);
                MF.Release(want);
                if (hr < 0) { Error = MF.Hr(hr); return; }
                IMFMediaType cur;
                r.GetCurrentMediaType(MF.FIRST_AUDIO, out cur);
                int ch, rate, bits, align;
                Guid ck = MF.MT_AUDIO_CHANNELS, rk = MF.MT_AUDIO_RATE, ak = MF.MT_AUDIO_ALIGN;
                cur.GetUINT32(ref ck, out ch); cur.GetUINT32(ref rk, out rate); cur.GetUINT32(ref bk, out bits);
                if (cur.GetUINT32(ref ak, out align) < 0) align = ch * bits / 8;
                MF.Release(cur);
                if (ch <= 0 || rate <= 0 || bits != 16) { Error = "소리 형식을 바꾸지 못함"; return; }

                WAVEFORMATEX fmt = new WAVEFORMATEX();
                fmt.wFormatTag = 1; fmt.nChannels = (ushort)ch; fmt.nSamplesPerSec = rate; fmt.wBitsPerSample = 16;
                fmt.nBlockAlign = (ushort)align; fmt.nAvgBytesPerSec = rate * align;
                if (waveOutOpen(out hwo, -1, ref fmt, IntPtr.Zero, IntPtr.Zero, 0) != 0) { Error = "소리 장치를 열지 못함"; hwo = IntPtr.Zero; return; }
                waveOutPause(hwo);   // 영상이 시작될 때 같이 시작

                int bufBytes = Math.Max(align, (rate / 5) * align);   // 0.2초씩
                for (int i = 0; i < Buffers; i++)
                {
                    data[i] = Marshal.AllocHGlobal(bufBytes);
                    hdrs[i] = Marshal.AllocHGlobal(hdrSize);
                    WAVEHDR h = new WAVEHDR();
                    h.lpData = data[i]; h.dwBufferLength = bufBytes;
                    Marshal.StructureToPtr(h, hdrs[i], false);
                    waveOutPrepareHeader(hwo, hdrs[i], hdrSize);
                }

                long startT = (long)(start * 1e7);
                long endT = end > 0 ? (long)(end * 1e7) : long.MaxValue;
                if (startT > 0) SeekTo(r, startT);
                byte[] pending = new byte[0];
                int pendingPos = 0;
                bool started = false, held = false;
                while (!stop)
                {
                    if (started && held != Hold)
                    {
                        held = !held;
                        if (held) waveOutPause(hwo); else waveOutRestart(hwo);
                    }
                    bool wrote = false;
                    for (int i = 0; i < Buffers && !stop; i++)
                    {
                        if (queued[i] && (Marshal.ReadInt32(hdrs[i], flagsOff) & 1) == 0) continue;   // 아직 재생 중
                        int filled = 0;
                        while (filled < bufBytes && !stop)
                        {
                            if (pendingPos >= pending.Length)
                            {
                                pending = NextChunk(r, startT, endT);
                                pendingPos = 0;
                                if (pending == null) { stop = true; break; }
                                continue;
                            }
                            int n = Math.Min(bufBytes - filled, pending.Length - pendingPos);
                            n -= n % align;
                            if (n <= 0) { pendingPos = pending.Length; continue; }
                            Marshal.Copy(pending, pendingPos, new IntPtr(data[i].ToInt64() + filled), n);
                            filled += n;
                            pendingPos += n;
                        }
                        if (filled == 0) continue;
                        Marshal.WriteInt32(hdrs[i], lenOff, filled);
                        // 6.9.9: 못 보냈으면(소리 장치가 빠짐 등) 그 조각은 버리고 그만큼 쉬었다가 다시 (영상과 맞게, CPU 를 계속 쓰지 않게)
                        if (waveOutWrite(hwo, hdrs[i], hdrSize) != 0) { queued[i] = false; if (started) Thread.Sleep(200); continue; }
                        queued[i] = true;
                        wrote = true;
                    }
                    if (!started)
                    {
                        ready.Set();
                        while (!stop && !go.WaitOne(100)) { }
                        if (stop) break;
                        waveOutRestart(hwo);
                        started = true;
                    }
                    if (!wrote) Thread.Sleep(20);
                }
            }
            catch (Exception ex) { Error = ex.Message; }
            finally
            {
                ready.Set();
                if (hwo != IntPtr.Zero)
                {
                    waveOutReset(hwo);
                    for (int i = 0; i < Buffers; i++) if (hdrs[i] != IntPtr.Zero) waveOutUnprepareHeader(hwo, hdrs[i], hdrSize);
                    waveOutClose(hwo);
                }
                for (int i = 0; i < Buffers; i++)
                {
                    if (hdrs[i] != IntPtr.Zero) Marshal.FreeHGlobal(hdrs[i]);
                    if (data[i] != IntPtr.Zero) Marshal.FreeHGlobal(data[i]);
                }
                MF.Release(r);
            }
        }

        static void SeekTo(IMFSourceReader r, long ticks)
        {
            PropVariant pv = new PropVariant();
            pv.vt = 20;
            pv.val = ticks;
            Guid g = Guid.Empty;
            r.SetCurrentPosition(ref g, ref pv);
        }

        // 다음 소리 조각 (구간 끝이면 처음으로). 오류면 null
        byte[] NextChunk(IMFSourceReader r, long startT, long endT)
        {
            int loops = 0;
            for (int guard = 0; guard < 200 && !stop; guard++)
            {
                uint idx, fl;
                long ts;
                IMFSample s;
                int hr = r.ReadSample(MF.FIRST_AUDIO, 0, out idx, out fl, out ts, out s);
                if (hr < 0 || (fl & MF.F_ERROR) != 0) { Error = MF.Hr(hr); return null; }
                bool loop = (fl & MF.F_ENDOFSTREAM) != 0;
                if (s != null)
                {
                    try
                    {
                        if (ts >= endT) loop = true;
                        else if (ts + 10000 >= startT || startT == 0)
                        {
                            IMFMediaBuffer b;
                            if (s.ConvertToContiguousBuffer(out b) >= 0 && b != null)
                            {
                                try
                                {
                                    IntPtr p; int max, cur;
                                    if (b.Lock(out p, out max, out cur) >= 0)
                                    {
                                        try
                                        {
                                            byte[] a = new byte[cur];
                                            Marshal.Copy(p, a, 0, cur);
                                            return a;
                                        }
                                        finally { b.Unlock(); }
                                    }
                                }
                                finally { MF.Release(b); }
                            }
                        }
                    }
                    finally { MF.Release(s); }
                }
                if (loop)
                {
                    // 6.9.3: 처음부터 끝까지 두 번 돌아도 나올 소리가 없음 (소리 트랙이 구간보다 짧음) → 끝냄. 전에는 CPU 코어 하나를 계속 썼음
                    if (++loops >= 3) { Error = "이 구간에는 소리가 없음"; return null; }
                    SeekTo(r, startT);
                }
            }
            return new byte[0];
        }

        public void Dispose()
        {
            stop = true;
            go.Set();
            thread.Join(3000);
        }
    }
}
