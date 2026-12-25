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
    // 안 보이는 동안 쉬기 (6.7.1): 재료를 내려놓고, 보이면 뒤에서 다시 풀어 이어서 재생
    partial class GifPlayer
    {
        // ---------------- 안 보이는 동안 쉬기 (6.7.1) ----------------
        // 계속 안 보이면 영상 풀기·GIF 장면을 내려놓고, 보이면 뒤에서 다시 풀어 이어서 재생.
        //  내려놓은 동안 화면에는 마지막 장면(그래픽카드 쪽 그림·bits)이 그대로 있음
        void SleepOrWake(double now)
        {
            if (Frozen || disposed) return;
            if (hidden)
            {
                if (double.IsNaN(hiddenSince)) hiddenSince = now;
                if (!asleep && !waking && now - hiddenSince >= SleepAfterMs && CanSleep()) Sleep();
            }
            else
            {
                hiddenSince = double.NaN;
                if (asleep && !waking && now >= wakeAfter) Wake(now);
            }
        }

        bool CanSleep()
        {
            if (probeStage != 0 || tiles.Count == 0) return false;
            bool any = false;
            foreach (GifTile t in tiles)
            {
                if (t.Snd != null) return false;   // 소리를 켠 영상은 가려져도 계속
                if (t.HasMedia && t.File != null) any = true;
            }
            return any;
        }

        void Sleep()
        {
            long before = MemInfo.CurrentMB();
            lock (Sync)
            {
                EnsureCpu();   // 지금 장면 (다음 전환의 '이전 그림'·장면 저장용)
                if (gpu != null)
                {
                    // 그래픽카드로 그리면 화면 사본 대신 사진 한 장으로 (쉬는 동안 필요하면 그걸로)
                    string path = Path.Combine(AppInfo.RenderDir, "gif-sleep-" + WebSource.Hash(Monitor.Id) + ".jpg");
                    try
                    {
                        using (Bitmap b = new Bitmap(W, H, W * 4, PixelFormat.Format32bppRgb, bits)) Renderer.SaveJpeg(b, path, 92);
                        shot = path;
                    }
                    catch (Exception) { }
                }
                foreach (GifTile t in tiles) if (t.File != null) t.Unload();
                if (shot != null) ReleaseBits();
            }
            asleep = true;
            gpuDirty.Clear();
            DropOverlayBoard();   // 꾸미기 판도 (보이면 다시 그림)
            Collect();
            Log.Write(Monitor.Index + "번 모니터: 안 보여서 움직이는 재료를 내려놓았어요 (메모리 " + before + " → " + MemInfo.CurrentMB() + "MB)");
        }

        // GIF 장면이 모두 그래픽카드로 올라갔으면 (한 바퀴 돈 뒤) CPU 쪽에서 버린 판을 바로 돌려받음 (6.7.5)
        void CheckGifMoved()
        {
            int n = 0;
            long gpuMb = 0;
            HashSet<GifFrames> seen = new HashSet<GifFrames>();
            foreach (GifTile t in tiles)
            {
                if (t.Fr == null) { if (!t.IsVideo && t.File != null) return; continue; }   // 아직 안 푼 GIF 칸이 있으면 나중에
                if (!seen.Add(t.Fr)) continue;
                if (!t.Fr.GpuSettled) return;
                if (t.Fr.GpuBytes > 0) { n++; gpuMb += t.Fr.GpuBytes; }
            }
            gifMoved = true;
            if (n == 0) return;
            long before = MemInfo.CurrentMB();
            Collect();
            Log.Write(Monitor.Index + "번 모니터: GIF 장면을 그래픽카드로 옮겼어요 (GIF " + n + "개 · " + gpuMb / 1048576 + "MB, 메모리 " + before + " → " + MemInfo.CurrentMB() + "MB)");
        }

        // CPU 로 그리게 됐을 때: 그래픽카드에만 있는 GIF 장면을 CPU 로 되찾음. 못 되찾은 칸은 파일에서 다시 풂 (6.7.5)
        void RestoreGifCpu()
        {
            List<GifTile> lost = new List<GifTile>();
            lock (Sync)
            {
                Dictionary<GifFrames, bool> done = new Dictionary<GifFrames, bool>();
                foreach (GifTile t in tiles)
                {
                    if (t.Fr == null) continue;
                    bool ok;
                    if (!done.TryGetValue(t.Fr, out ok)) { ok = t.Fr.RestoreCpu(); done[t.Fr] = ok; }
                    if (!ok && t.File != null) lost.Add(t);
                }
                foreach (GifTile t in lost) t.Unload();
            }
            if (lost.Count > 0)
            {
                asleep = true;   // 보이면 Wake 가 파일에서 다시 풂
                Log.Write(Monitor.Index + "번 모니터: 그래픽카드에 있던 GIF 장면을 되찾지 못해 파일에서 다시 풀어요 (" + lost.Count + "칸)");
            }
        }

        // 큰 버퍼를 바로 돌려줌 (큰 객체 영역도 한 번 정리해야 작업 관리자 숫자가 줄어듦)
        static void Collect()
        {
            try
            {
                System.Runtime.GCSettings.LargeObjectHeapCompactionMode = System.Runtime.GCLargeObjectHeapCompactionMode.CompactOnce;
                GC.Collect();
            }
            catch (Exception) { }
        }

        class Loaded { public GifFrames Fr; public IVideoFeed Vid; public string Error; }

        void Wake(double now)
        {
            ovDue = now;   // 꾸미기도 바로 다시 (판을 내려놓았으면 새로)
            List<GifTile> todo = new List<GifTile>();
            foreach (GifTile t in tiles) if (!t.HasMedia && t.File != null) todo.Add(t);
            if (todo.Count == 0) { asleep = false; return; }
            waking = true;
            int gen = ++wakeGen;
            Dispatcher d = disp;
            Stopwatch sw = Stopwatch.StartNew();
            wakeMem0 = MemInfo.PrivateMB();
            Task.Factory.StartNew(delegate
            {
                Loaded[] got = null;
                try { got = LoadMedia(todo); }
                catch (Exception ex) { Log.Write(Monitor.Index + "번 모니터: GIF·영상을 다시 풀지 못했어요 - " + ex.Message); }
                Action done = delegate { FinishWakeSafe(gen, todo, got, sw.ElapsedMilliseconds); };
                try { if (d != null) d.BeginInvoke(done); else done(); }
                catch (Exception) { DisposeLoaded(got); }
            }, TaskCreationOptions.LongRunning);
        }

        // 뒤에서: 영상은 이어 볼 자리부터 (칸마다 일꾼), GIF 는 처음과 같은 한도로 (같은 파일은 한 번만)
        static Loaded[] LoadMedia(List<GifTile> todo)
        {
            Loaded[] got = new Loaded[todo.Count];
            for (int i = 0; i < got.Length; i++) got[i] = new Loaded();
            for (int i = 0; i < todo.Count; i++)
            {
                GifTile t = todo[i];
                if (!t.IsVideo) continue;
                if (Media.Video == null) { got[i].Error = "영상 부품 없음"; continue; }
                try { got[i].Vid = GifAnimator.OpenPlayFeed(t.File, t.Clip, t.ResumeMs); }
                catch (Exception ex) { got[i].Error = ex.Message; }
            }
            // GIF (6.7.3): 첫 장면만 풀리면 바로 재생, 나머지는 뒤에서 이어서. 크기는 칸이 아는 크기 그대로 (같은 파일은 한 번만)
            Dictionary<string, GifTile> gifs = new Dictionary<string, GifTile>(StringComparer.OrdinalIgnoreCase);
            foreach (GifTile t in todo) if (!t.IsVideo && !gifs.ContainsKey(t.File)) gifs[t.File] = t;
            Dictionary<string, GifFrames> frames = new Dictionary<string, GifFrames>(StringComparer.OrdinalIgnoreCase);
            if (gifs.Count > 0)
                Parallel.ForEach(gifs, new ParallelOptions { MaxDegreeOfParallelism = 3 }, kv =>
                {
                    GifFrames fr = null;
                    try { fr = GifFrames.LoadProgressive(kv.Key, kv.Value.SrcW, kv.Value.SrcH, 5000); } catch (Exception) { }
                    lock (frames) frames[kv.Key] = fr;
                });
            for (int i = 0; i < todo.Count; i++)
            {
                GifTile t = todo[i];
                if (t.IsVideo)
                {
                    IVideoFeed f = got[i].Vid;
                    if (f != null && !f.WaitFirst(10000))
                    {
                        got[i].Error = string.IsNullOrEmpty(f.Error) ? "첫 장면 시간 초과" : f.Error;
                        try { f.Dispose(); } catch (Exception) { }
                        got[i].Vid = null;
                    }
                    continue;
                }
                GifFrames fr;
                frames.TryGetValue(t.File, out fr);
                got[i].Fr = fr;
                if (fr == null) got[i].Error = "GIF 를 풀지 못함";
            }
            return got;
        }

        static void DisposeLoaded(Loaded[] got)
        {
            if (got == null) return;
            foreach (Loaded l in got)
            {
                if (l != null && l.Vid != null) { try { l.Vid.Dispose(); } catch (Exception) { } l.Vid = null; }
                if (l != null && l.Fr != null) l.Fr.Cancel();   // 붙이지 않은 GIF: 뒤에서 풀던 것을 멈춤
            }
        }

        double wakeAfter;   // 깨우다 오류가 났으면 이때까지 기다렸다가 다시

        // 6.9.3: 깨우는 중 오류도 프로그램을 끄지 않게. 칸에 못 넣은 것은 버리고 10초 뒤 다시 풀어 봄
        void FinishWakeSafe(int gen, List<GifTile> todo, Loaded[] got, long ms)
        {
            try { FinishWake(gen, todo, got, ms); }
            catch (Exception ex)
            {
                LogError("다시 풀기 오류", ex);
                if (got != null)
                    foreach (Loaded l in got)
                    {
                        if (l == null) continue;
                        bool used = false;
                        foreach (GifTile t in tiles) if ((l.Vid != null && t.Vid == l.Vid) || (l.Fr != null && t.Fr == l.Fr)) used = true;
                        if (!used) DisposeLoaded(new Loaded[] { l });
                    }
                if (gen != wakeGen || disposed || Frozen) return;
                waking = false;
                asleep = true;
                wakeAfter = clock.Elapsed.TotalMilliseconds + 10000;
                if (running && timer != null) { timer.Stop(); Schedule(); }
            }
        }

        // GIF 재생 스레드에서: 다시 푼 것을 칸에 넣고 이어서 재생
        void FinishWake(int gen, List<GifTile> todo, Loaded[] got, long ms)
        {
            if (gen != wakeGen || disposed || Frozen || got == null)
            {
                DisposeLoaded(got);
                if (gen == wakeGen) { waking = false; asleep = false; }   // 풀지 못함: 바탕 그림 그대로 둠 (다시 시도하지 않음)
                return;
            }
            waking = false;
            asleep = false;
            double now = clock.Elapsed.TotalMilliseconds;
            int ok = 0, bad = 0;
            string why = null;
            lock (Sync)
            {
                for (int i = 0; i < todo.Count; i++)
                {
                    GifTile t = todo[i];
                    Loaded l = got[i];
                    if (!tiles.Contains(t) || t.HasMedia)
                    {
                        if (l.Vid != null) { try { l.Vid.Dispose(); } catch (Exception) { } }
                        continue;
                    }
                    if (l.Vid != null)
                    {
                        if (l.Vid.Width != t.SrcW || l.Vid.Height != t.SrcH)
                        {
                            try { l.Vid.Dispose(); } catch (Exception) { }
                            bad++; why = "영상 크기가 달라짐";
                            continue;
                        }
                        t.Vid = l.Vid;
                        IVideoPosition vp = l.Vid as IVideoPosition;
                        t.PlayMs = vp != null ? vp.PositionMs : t.ResumeMs;   // 이어 볼 자리 앞 키 장면부터
                        double next;
                        t.Vid.TryAdvance(t.PlayMs, out next);
                        t.Due = now + Math.Max(1, Math.Min(250, next - t.PlayMs));
                    }
                    else if (l.Fr != null)
                    {
                        GifFrames fr = l.Fr;
                        t.Retarget(fr.Width, fr.Height, fr.ToFrame(t.SrcOrig));
                        t.SetFrames(fr);
                        gifMoved = false;   // 새로 푼 장면: 그래픽카드로 다 옮겨지면 다시 정리
                        if (fr.HasAlpha && (!t.Alpha || t.Bg == null)) { t.Alpha = true; t.Bg = BgFor(t); }
                        t.AlphaChecked = fr.Complete;
                        if (t.Index < 0 || t.Index >= fr.Ready) t.Index = 0;   // 아직 안 풀린 장면이면 처음부터
                        t.Due = now + fr.Delays[t.Index];
                    }
                    else { bad++; why = l.Error; continue; }
                    ok++;
                    Shown(t);
                }
            }
            if (gpu != null)
            {
                foreach (GifTile t in todo) if (t.HasMedia) { try { gpu.Resurface(t); } catch (Exception) { } }
                foreach (GifTile t in gpuDirty) { try { gpu.UpdateTile(t); } catch (Exception) { } }
                gpuDirty.Clear();
                GpuPresent();
            }
            else if (Handle != IntPtr.Zero)
            {
                if (overlay != null && outBits != IntPtr.Zero) { ComposeOverlay(); RepaintRects(dirty); dirty.Clear(); drawnRects.Clear(); }
                else Repaint();
            }
            // 늘어난 메모리 중 장면(GIF·영상 미리 풀어 둔 것)이 아닌 몫 = 윈도우 영상 부품 등
            long own = 0;
            HashSet<GifFrames> seenFr = new HashSet<GifFrames>();
            foreach (GifTile t in todo)
            {
                if (t.Fr != null && seenFr.Add(t.Fr)) own += t.Fr.Bytes;
                IVideoPosition vp = t.Vid as IVideoPosition;
                if (vp != null) own += vp.BufferBytes;
            }
            long grow = wakeMem0 >= 0 ? MemInfo.PrivateMB() - wakeMem0 : -1;
            Log.Write(Monitor.Index + "번 모니터: 다시 보여서 GIF·영상을 다시 풀었어요 (" + ok + "칸, " + ms + "ms, 메모리 " + MemInfo.CurrentMB() + "MB" +
                      (grow >= 0 ? ", 확정 +" + grow + "MB 중 장면 " + (own / 1048576) + "MB" : "") + ")" +
                      (bad > 0 ? " - 못 푼 칸 " + bad + "개: " + why : ""));
            if (running && timer != null) { timer.Stop(); Schedule(); }
        }

        // 이어서 푼 GIF 가 다 풀린 뒤에야 투명한 장면이 있다는 걸 알았을 때
        void LateAlpha(GifTile t)
        {
            t.AlphaChecked = true;
            if (!t.Fr.HasAlpha || t.Alpha) return;
            t.Alpha = true;
            t.Bg = BgFor(t);
            if (gpu != null) { try { gpu.Resurface(t); } catch (Exception) { } }
        }

        // 투명한 GIF 칸 뒤 바탕 (가려진 채 만들어져 처음 풀 때만)
        byte[] BgFor(GifTile t)
        {
            int dw = t.Dest.Width, dh = t.Dest.Height;
            byte[] bg = new byte[dw * dh * 4];
            if (underAlpha != null)
            {
                Color c = underAlpha.Value;
                for (int k = 0; k < bg.Length; k += 4) { bg[k] = c.B; bg[k + 1] = c.G; bg[k + 2] = c.R; bg[k + 3] = 255; }
            }
            else if (bits != IntPtr.Zero)   // (없으면 검정: 자리만 잡는 GIF 는 여러 칸일 때뿐이라 틈 색이 있음)
                for (int y = 0; y < dh; y++)
                    Marshal.Copy(new IntPtr(bits.ToInt64() + ((long)(t.Dest.Y + y) * W + t.Dest.X) * 4), bg, y * dw * 4, dw * 4);
            return bg;
        }

        // 기록용 (메모리 나눠 보기): GIF 재생 스레드에서
        internal void AddStats(MemStat st)
        {
            HashSet<GifFrames> seenFr = new HashSet<GifFrames>();
            foreach (GifTile t in tiles)
            {
                if (t.Fr != null && seenFr.Add(t.Fr)) { st.Gif += t.Fr.CpuBytes; st.GifGpu += t.Fr.GpuBytes; }
                IVideoPosition vp = t.Vid as IVideoPosition;
                if (vp != null) st.Video += vp.BufferBytes;
            }
            long screen = (long)W * H * 4;
            if (bits != IntPtr.Zero) st.Screen += screen;
            if (outBits != IntPtr.Zero) st.Overlay += screen;
            if (gpu != null) st.Overlay += gpu.OverlayBytes;
            st.States.Add(Monitor.Index + "번 " + (Asleep ? "쉬는 중" : hidden ? "안 보임" : "재생 중") + (attached && gpu == null ? "(CPU)" : ""));
        }
    }
}
