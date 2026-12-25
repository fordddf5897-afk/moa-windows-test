using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Threading;

namespace WallpaperChanger
{
    // GIF 재생 창: 그래픽카드 창(DirectComposition) 또는 CPU 창에 띄우기, 처음 한 번 보이는지 확인, 꾸미기 얹기
    partial class GifPlayer
    {
        // 꾸미기 판(모니터 크기)을 내려놓음. 보이면 Tick 이 처음부터 다시 그림 (그래픽카드로 그릴 때만)
        void DropOverlayBoard()
        {
            if (gpu == null || overlay == null) return;
            gpu.ClearOverlay();
            lastOv.Clear();
            nowOv.Clear();
        }

        static readonly HashSet<int> probeAnnounced = new HashSet<int>();

        bool AttachWindow()
        {
            if (GpuView.Wanted)
            {
                string err;
                lock (Sync) EnsureCpu();   // 지금 장면을 바탕에 그대로
                GpuView g = GpuView.Create(Monitor, bits, tiles, out err);
                List<Rectangle> drawnOv = new List<Rectangle>();
                if (g != null)
                {
                    if (overlay != null) g.DrawOverlay(overlay, new List<Rectangle>(), drawnOv);
                    g.Present();
                    if (g.Failed) { err = g.Error; GpuView.HostGone = !g.HostThere; g.Dispose(); g = null; }
                }
                if (g != null)
                {
                    gpu = g;
                    attached = true;
                    if (outBits != IntPtr.Zero) { Marshal.FreeHGlobal(outBits); outBits = IntPtr.Zero; }   // 꾸미기는 그래픽카드 쪽 화면에
                    lock (Sync) ReleaseBits();     // 화면 사본은 필요할 때만 (장면 저장·전환 효과)
                    lastOv = drawnOv;              // 꾸미기를 그린 자리 (다음에 지울 곳)
                    nowOv = new List<Rectangle>();
                    if (overlay != null) ovDue = clock.Elapsed.TotalMilliseconds + overlay.NextChangeMs(OverlayLayer.Now);
                    if (!GpuView.Verified(Monitor.Index))
                    {
                        probeAt = clock.Elapsed.TotalMilliseconds + 6000; probeStage = 0; probeWaits = 0; probeFails = 0;   // 전환 효과(5초)가 끝난 뒤에
                        lock (probeAnnounced)   // 같은 모니터는 한 번만 적음 (가려져서 확인을 기다리는 동안 그림이 바뀌어도)
                            if (probeAnnounced.Add(Monitor.Index)) Log.Write(Monitor.Index + "번 모니터: 그래픽카드로 그려요 (바탕화면에 보이는지 한 번 확인할게요)");
                    }
                    return true;
                }
                if (GpuView.HostGone)   // 6.9.3: 탐색기가 다시 켜지는 중 등 → 고장이 아님. 1초 뒤 다시 (Tick 이 부름)
                {
                    Error = "바탕화면 창을 찾지 못함";
                    if (!hostWaiting) { hostWaiting = true; Log.Write(Monitor.Index + "번 모니터: 바탕화면 창이 잠깐 없어서 다시 나타나면 붙일게요 (" + err + ")"); }
                    return false;
                }
                GpuView.Broken = true;   // 이번에 켜 있는 동안은 다시 해 보지 않음
                Log.Write(Monitor.Index + "번 모니터: 그래픽카드로 그리지 못해 CPU 로 그려요 (" + err + ")");
            }
            return AttachCpu();
        }

        void SwapOv() { List<Rectangle> t = lastOv; lastOv = nowOv; nowOv = t; }

        // 설정에서 그래픽카드로 그리기를 켜거나 껐을 때: 지금 장면 그대로 창만 바꿔 띄움
        public void Reattach()
        {
            if (!attached || Frozen) return;
            if (GpuView.Wanted == (gpu != null)) return;
            if (Rewire()) Log.Write(Monitor.Index + "번 모니터: " + (gpu != null ? "그래픽카드로" : "CPU 로") + " 그려요");
        }

        // 지금 창(그래픽카드 또는 CPU)을 닫고 Attach 로 다시 띄움. 꾸미기는 그대로 다시 얹음
        //  실패하면 1초마다 다시 붙여 봄 (탐색기가 다시 시작됐을 때와 같은 길)
        bool Rewire()
        {
            lock (Sync) EnsureCpu();
            OverlayLayer o = overlay;
            if (gpu != null) { gpu.Dispose(); gpu = null; }
            else if (Handle != IntPtr.Zero) { try { DestroyHandle(); } catch (Exception) { } }
            probeAt = -1; probeStage = 0; gpuDirty.Clear();
            overlay = null;
            lastOv.Clear();
            if (outBits != IntPtr.Zero) { Marshal.FreeHGlobal(outBits); outBits = IntPtr.Zero; }
            attached = false;
            bool ok = Attach();
            if (gpu == null) RestoreGifCpu();   // CPU 로 그리게 됨: 그래픽카드에만 있던 GIF 장면을 되찾음 (6.7.5)
            else gifMoved = false;
            SetOverlay(o);
            if (!ok)
            {
                attached = true;
                Log.Write(Monitor.Index + "번 모니터: GIF 창을 다시 만들지 못했어요 (" + Error + ") - 잠시 뒤 다시 해 봐요");
            }
            return ok;
        }

        // 그래픽카드 창이 화면에 안 보이면 예전 방식으로 바꿈
        void FallbackCpu(string why)
        {
            GpuView.Broken = true;
            Log.Write(Monitor.Index + "번 모니터: 그래픽카드로 그린 화면이 바탕화면에 안 보여서 CPU 로 그려요 (" + why + ")");
            Rewire();   // Broken 이라 이제 CPU 창으로 붙음
        }

        // 처음 한 번: 꾸미기 화면에 작은 점을 찍고 실제 화면을 찍어서 보이는지 확인
        void Probe(double now)
        {
            if (gpu == null) { probeAt = -1; return; }
            if (probeStage == 0)
            {
                if (hidden || WpfTransitioner.BusyReason(Monitor) != null)
                {
                    probeAt = ++probeWaits > 40 ? -1 : now + 3000;   // 가려져 있으면 나중에 (2분쯤 지나면 그만)
                    return;
                }
                gpu.ShowProbe(true);
                GpuPresent();
                if (gpu == null) return;
                probeStage = 1;
                probeAt = now + 450;
                return;
            }
            int looked;
            int hits = gpu.CountProbe(out looked);
            gpu.ShowProbe(false);
            GpuPresent();
            if (gpu == null) return;
            lastOv.Add(new Rectangle(0, 0, W, H));   // 꾸미기를 통째로 다시 그림 (점 자리 포함)
            ovDue = now;
            probeStage = 0;
            if (hits >= 0 && looked == 0)
            {
                probeAt = ++probeWaits > 40 ? -1 : now + 3000;   // 점 자리가 모두 다른 창에 덮임: 나중에 다시
                return;
            }
            if (hits > 0 || hits < 0)
            {
                GpuView.Confirm(Monitor.Index);
                probeAt = -1;
                Log.Write(Monitor.Index + "번 모니터: 그래픽카드로 그리기 - 바탕화면에 잘 보여요" + (hits > 0 ? " (확인 점 " + hits + "/5)" : " (화면을 읽지 못해 확인은 건너뜀)"));
                return;
            }
            if (++probeFails < 3) { probeAt = now + 2000; return; }   // 잠깐 다른 게 덮였을 수 있어서 몇 번 더
            FallbackCpu("확인 점이 화면에 안 보임 - 읽은 색" + gpu.ProbeColors);
        }

        bool AttachCpu()
        {
            lock (Sync) EnsureCpu();   // 미리 재생하는 동안 안 그린 장면
            DesktopHost.Host host = DesktopHost.Find(ConfigStore.RootValue("EffectHost", "auto").ToLowerInvariant());
            if (host == null) { Error = "바탕화면 창을 찾지 못함"; return false; }
            DesktopHost.POINT p = new DesktopHost.POINT();
            p.X = Monitor.X; p.Y = Monitor.Y;
            DesktopHost.ScreenToClient(host.Parent, ref p);
            System.Windows.Forms.CreateParams cp = new System.Windows.Forms.CreateParams();
            cp.Caption = "WallpaperChangerGif";
            cp.Parent = host.Parent;
            cp.Style = WS_CHILD | WS_CLIPSIBLINGS;
            cp.ExStyle = WS_EX_LAYERED | WS_EX_NOACTIVATE;
            cp.X = p.X; cp.Y = p.Y; cp.Width = W; cp.Height = H;
            CreateHandle(cp);
            if (Handle == IntPtr.Zero) { Error = "창 만들기 실패"; return false; }
            if ((GetWindowLong(Handle, -20) & WS_EX_LAYERED) == 0 || !SetLayeredWindowAttributes(Handle, 0, 255, 2))
            {
                Error = "겹침 창이 되지 않음";
                DestroyHandle();
                return false;
            }
            header = new BITMAPINFOHEADER();
            header.biSize = Marshal.SizeOf(typeof(BITMAPINFOHEADER));
            header.biWidth = W; header.biHeight = -H; header.biPlanes = 1; header.biBitCount = 32;
            // 아이콘 바로 아래 = 전환 효과 창보다도 위 (효과가 끝나는 순간 그 위에서 바로 움직임)
            SetWindowPos(Handle, host.InsertAfter, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
            DesktopHost.SinkWorker(host);   // 바탕화면을 그리는 WorkerW 는 우리 창들 전부보다 아래로
            ShowWindow(Handle, 8 /* SW_SHOWNA */);
            attached = true;
            if (overlay != null && outBits != IntPtr.Zero)
            {
                // 미리 재생하는 동안은 꾸미기를 얹지 않았음: 지금 장면에 통째로 다시 얹음
                OverlayLayer o = overlay;
                overlay = null;
                SetOverlay(o);
            }
            else Repaint();
            return true;
        }

        // 그래픽카드에 보낸 것을 화면에 반영. 오류면 예전 방식으로
        void GpuPresent()
        {
            if (gpu == null) return;
            gpu.Present();
            if (!gpu.Failed) return;
            if (!gpu.HostThere) { lastCheck = double.NegativeInfinity; return; }   // 6.9.3: 바탕화면 창이 없어져서 → 다음 Tick 이 다시 붙임 (고장 아님)
            FallbackCpu("그래픽카드 오류 - " + gpu.Error);
        }

        // ---------------- 꾸미기 ----------------
        // 꾸미기를 바꾸거나 끔 (GIF 재생 스레드에서). 바로 화면에도 반영
        public void SetOverlay(OverlayLayer o)
        {
            if (o == overlay) return;
            overlay = o;
            lastOv.Clear();
            if (gpu != null)
            {
                gpu.ClearOverlay();
                if (o != null && hidden && asleep) ovDue = clock.Elapsed.TotalMilliseconds;   // 쉬는 중: 판은 보일 때 만듦
                else if (o != null) { gpu.DrawOverlay(o, lastOv, nowOv); SwapOv(); ovDue = clock.Elapsed.TotalMilliseconds + o.NextChangeMs(OverlayLayer.Now); }
                GpuPresent();
                if (running) { timer.Stop(); Schedule(); }
                return;
            }
            if (o != null)
            {
                if (outBits == IntPtr.Zero) outBits = Marshal.AllocHGlobal(new IntPtr((long)W * H * 4));
                lock (Sync) EnsureCpu();
                if (bits != IntPtr.Zero) CopyArea(bits, outBits, new Rectangle(0, 0, W, H));
                ComposeOverlay();
                ovDue = clock.Elapsed.TotalMilliseconds + o.NextChangeMs(OverlayLayer.Now);
            }
            else if (outBits != IntPtr.Zero) { Marshal.FreeHGlobal(outBits); outBits = IntPtr.Zero; }
            dirty.Clear();
            Repaint();
            if (running) { timer.Stop(); Schedule(); }
        }

        // 지난번 꾸미기 자리와 이번에 다시 그린 칸을 깨끗한 그림으로 되돌리고 꾸미기를 다시 얹음
        void ComposeOverlay()
        {
            if (bits == IntPtr.Zero || outBits == IntPtr.Zero) return;
            foreach (Rectangle r in lastOv) CopyArea(bits, outBits, r);
            foreach (Rectangle r in drawnRects) CopyArea(bits, outBits, r);
            nowOv.Clear();
            try { overlay.Draw(outBits, W * 4, OverlayLayer.Now, nowOv); }
            catch (Exception ex) { OverlayLayer.DrawFailed(Monitor.Index, ex); }
            dirty.AddRange(lastOv);
            dirty.AddRange(drawnRects);
            dirty.AddRange(nowOv);
            List<Rectangle> t = lastOv; lastOv = nowOv; nowOv = t;
        }

        // src → dst 같은 자리 사각형 복사 (둘 다 W x H BGRA)
        void CopyArea(IntPtr src, IntPtr dst, Rectangle r)
        {
            r.Intersect(new Rectangle(0, 0, W, H));
            if (r.Width <= 0 || r.Height <= 0) return;
            long s0 = src.ToInt64(), d0 = dst.ToInt64();
            int rb = r.Width * 4;
            for (int y = r.Y; y < r.Bottom; y++)
            {
                long o = ((long)y * W + r.X) * 4;
                if (nativeMove)
                {
                    try { MoveMemory(new IntPtr(d0 + o), new IntPtr(s0 + o), new IntPtr(rb)); continue; }
                    catch (Exception) { nativeMove = false; }   // 시험 환경 등 (윈도우가 아니면)
                }
                if (rowBuf == null || rowBuf.Length < rb) rowBuf = new byte[rb];
                Marshal.Copy(new IntPtr(s0 + o), rowBuf, 0, rb);
                Marshal.Copy(rowBuf, 0, new IntPtr(d0 + o), rb);
            }
        }

        // 바뀐 사각형들만 화면에 올림: 64px 칸으로 묶어 줄마다 이어진 칸끼리 합침 (넓으면 전체)
        void RepaintRects(List<Rectangle> rects)
        {
            if (Handle == IntPtr.Zero || rects.Count == 0) return;
            const int C = 64;
            int cols = (W + C - 1) / C, rows = (H + C - 1) / C;
            bool[] cell = new bool[cols * rows];
            int marked = 0;
            foreach (Rectangle r0 in rects)
            {
                Rectangle r = Rectangle.Intersect(r0, new Rectangle(0, 0, W, H));
                if (r.Width <= 0 || r.Height <= 0) continue;
                for (int cy = r.Top / C; cy <= (r.Bottom - 1) / C; cy++)
                    for (int cx = r.Left / C; cx <= (r.Right - 1) / C; cx++)
                        if (!cell[cy * cols + cx]) { cell[cy * cols + cx] = true; marked++; }
            }
            if (marked == 0) return;
            if (marked * 2 > cols * rows) { Repaint(); return; }   // 반 넘게 바뀌면 통째로
            for (int cy = 0; cy < rows; cy++)
            {
                int cx = 0;
                while (cx < cols)
                {
                    if (!cell[cy * cols + cx]) { cx++; continue; }
                    int start = cx;
                    while (cx < cols && cell[cy * cols + cx]) cx++;
                    Rectangle run = Rectangle.Intersect(new Rectangle(start * C, cy * C, (cx - start) * C, C), new Rectangle(0, 0, W, H));
                    pending.Add(run);
                    RECT rc; rc.l = run.Left; rc.t = run.Top; rc.r = run.Right; rc.b = run.Bottom;
                    InvalidateArea(Handle, ref rc, false);
                }
            }
            UpdateWindow(Handle);
        }

        // 그림의 사각형 하나를 화면에 (그 줄들만 가리키는 작은 그림 정보로)
        void Blit(IntPtr dc, IntPtr src, Rectangle r)
        {
            r.Intersect(new Rectangle(0, 0, W, H));
            if (r.Width <= 0 || r.Height <= 0) return;
            BITMAPINFOHEADER h = header;
            h.biHeight = -r.Height;
            IntPtr rowsStart = new IntPtr(src.ToInt64() + (long)r.Y * W * 4);
            SetDIBitsToDevice(dc, r.X, r.Y, r.Width, r.Height, r.X, 0, 0, r.Height, rowsStart, ref h, 0);
        }

        void Repaint()
        {
            if (Handle == IntPtr.Zero) return;
            pendingAll = true;
            InvalidateRect(Handle, IntPtr.Zero, false);
            UpdateWindow(Handle);
        }

        protected override void WndProc(ref System.Windows.Forms.Message m)
        {
            if (m.Msg == WM_ERASEBKGND) { m.Result = new IntPtr(1); return; }
            if (m.Msg == WM_PAINT)
            {
                PAINTSTRUCT ps;
                IntPtr dc = BeginPaint(Handle, out ps);
                IntPtr src = overlay != null && outBits != IntPtr.Zero ? outBits : bits;
                if (src != IntPtr.Zero)
                {
                    Rectangle paint = Rectangle.FromLTRB(ps.l, ps.t, ps.r, ps.b);
                    bool covered = !pendingAll && pending.Count > 0;
                    if (covered)
                    {
                        Rectangle u = pending[0];
                        foreach (Rectangle r in pending) u = Rectangle.Union(u, r);
                        covered = u.Contains(paint);   // 우리가 부탁한 곳만이면 그 조각들만 올림
                    }
                    if (covered) foreach (Rectangle r in pending) Blit(dc, src, r);
                    else if (paint.Width >= W && paint.Height >= H) SetDIBitsToDevice(dc, 0, 0, W, H, 0, 0, 0, H, src, ref header, 0);
                    else Blit(dc, src, paint);
                }
                pending.Clear();
                pendingAll = false;
                EndPaint(Handle, ref ps);
                m.Result = IntPtr.Zero;
                return;
            }
            base.WndProc(ref m);
        }
    }
}
