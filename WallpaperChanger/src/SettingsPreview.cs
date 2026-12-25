using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;

namespace WallpaperChanger
{
    // 오른쪽 미리보기 (사진 샘플·도움말)
    public partial class SettingsForm
    {
        // 미리보기 칸 크기로 "모니터에 실제로 보일 화면" 만들기
        Bitmap RenderView(Size size)
        {
            int w = Math.Max(1, size.Width), h = Math.Max(1, size.Height);
            double fx, fy;
            FocusParser.TryParse(cur.Focus, out fx, out fy);
            if (tileImgs.Count >= 2)
            {
                return Renderer.RenderCollageBitmap(tileImgs, w, h, ScaledGap(cur.TileGap, cur.Width, w), fx, fy, cur.Background);
            }
            if (previewImg == null) return null;
            return Renderer.RenderBitmap(previewImg, w, h, cur.Fit, fx, fy, cur.Background);
        }

        void RefreshPreview(bool newSample)
        {
            if (cur == null) return;
            preview.StopEffect();
            DropEffect();
            preview.TargetAspect = cur.Width > 0 && cur.Height > 0 ? (double)cur.Width / cur.Height : 16.0 / 9.0;
            preview.MonitorWidth = cur.Width;
            preview.Background = cur.Background;
            preview.TileGap = cur.TileGap;
            double fx, fy;
            FocusParser.TryParse(cur.Focus, out fx, out fy);
            preview.FocusX = fx;
            preview.FocusY = fy;

            string key = cur.Source + "|" + cur.Folder + "|" + cur.Url + "|" + cur.Orientation + "|" + cur.Layout + "|" +
                         cur.TileCount + "|" + cur.Width + "x" + cur.Height + "|" + UseVideo;
            if (newSample || key != sampleKey || (previewImg == null && !sampleLoading))
            {
                bool another = newSample && key == sampleKey && previewImg != null;
                sampleKey = key;
                LoadSample(another);   // 따로 불러옴 (창은 바로 뜨고, 다 읽으면 미리보기가 채워짐)
            }
            ShowSample();
        }

        void ShowSample()
        {
            bool collage = tileImgs.Count >= 2;
            preview.Tiles = collage ? tileImgs : null;
            preview.Mode = collage ? "Collage" : cur.Fit;
            preview.InvalidateFit();
            UpdateHint();
        }

        void LoadSample(bool another)
        {
            int gen = ++sampleGen;
            if (motion != null) motion.Clear();   // 이전 영상 재생은 멈춤 (그림은 다 읽은 뒤 바꿈)
            SampleJob job = new SampleJob();
            job.Source = cur.Source; job.Folder = cur.Folder; job.Url = cur.Url; job.Layout = cur.Layout; job.Orientation = cur.Orientation;
            job.TileCount = cur.TileCount; job.Width = cur.Width; job.Height = cur.Height; job.UseVideo = UseVideo;
            job.Avoid = another ? previewPath : null;
            job.CachedKey = filesFolder; job.CachedFiles = files;
            job.Seed = rng.Next();
            sampleLoading = true;
            ThreadPool.QueueUserWorkItem(delegate
            {
                try { job.Run(); } catch (Exception) { }
                DeliverSample(gen, job);
            });
        }

        // 다 읽은 미리보기를 화면 스레드로 (일꾼에서 부름). 창이 아직 없으면 가장 새것 하나를 맡아 둠 → OnHandleCreated
        void DeliverSample(int gen, SampleJob job)
        {
            SampleJob drop = job;
            lock (sampleLock)
            {
                if (!sampleClosed && !IsDisposed)
                {
                    if (sampleReady)
                    {
                        try { BeginInvoke((MethodInvoker)delegate { SampleDone(gen, job); }); drop = null; } catch (Exception) { }
                    }
                    else if (sampleKept == null || gen > sampleKeptGen) { drop = sampleKept; sampleKept = job; sampleKeptGen = gen; }
                }
            }
            if (drop != null) drop.DisposeAll();
        }

        protected override void OnHandleCreated(EventArgs e)
        {
            base.OnHandleCreated(e);
            SampleJob job;
            int gen;
            lock (sampleLock) { sampleReady = true; job = sampleKept; gen = sampleKeptGen; sampleKept = null; }
            if (job != null) BeginInvoke((MethodInvoker)delegate { SampleDone(gen, job); });
        }

        protected override void OnHandleDestroyed(EventArgs e)
        {
            lock (sampleLock) sampleReady = false;
            base.OnHandleDestroyed(e);
        }

        // 창을 닫음: 맡아 둔 것을 버리고, 이제 오는 것도 받지 않음
        void CloseSample()
        {
            SampleJob job;
            lock (sampleLock) { sampleClosed = true; job = sampleKept; sampleKept = null; }
            if (job != null) job.DisposeAll();
        }

        void SampleDone(int gen, SampleJob job)
        {
            if (IsDisposed || gen != sampleGen || cur == null) { job.DisposeAll(); return; }
            sampleLoading = false;
            if (job.FilesKey != null) { files = job.Files; filesFolder = job.FilesKey; }
            Bitmap img = job.Image;
            if (job.Feed != null) { img = motion != null ? motion.Attach(job.Feed) : null; job.Feed = null; }
            Bitmap old = previewImg;
            preview.Image = img;
            previewImg = img;
            previewPath = img != null ? job.Path : null;
            if (old != null) old.Dispose();

            List<Bitmap> oldTiles = tileImgs;
            List<Bitmap> newTiles = new List<Bitmap>();
            // 6.9.3: 한 장뿐이면 나란히 보여 줄 수 없음 → 재생 목록에 붙이지 않고 버림 (6.9.2 까지는 붙인 뒤 그림만 버려서, 버린 그림에 계속 그리려다 오류 창이 반복됐음)
            if (job.Tiles.Count >= 2 && motion != null)
            {
                foreach (object t in job.Tiles)
                {
                    IVideoFeed tf = t as IVideoFeed;
                    newTiles.Add(tf != null ? motion.Attach(tf) : (Bitmap)t);
                }
                job.Tiles.Clear();
            }
            job.DisposeTiles();
            preview.Tiles = null;
            tileImgs = newTiles;
            foreach (Bitmap b in oldTiles) b.Dispose();
            ShowSample();
            StartEffect();   // 6.10.1: 전환 효과 '미리보기'를 눌러 읽은 것이면 (SettingsFxTab.cs)
        }

        // 미리보기 한 번 고르기·읽기 (따로 도는 일꾼에서). 영상은 첫 장면까지만 준비하고 재생은 창에서 붙임
        class SampleJob
        {
            public string Source, Folder, Url, Layout, Orientation, Avoid, CachedKey;
            public int TileCount, Width, Height, Seed;
            public bool UseVideo;
            public bool Still;   // 6.11.0: 영상은 재생할 것을 여는 대신 한 장면만 (SettingsShot.cs)
            public List<string> CachedFiles;
            // 결과
            public string FilesKey, Path;
            public List<string> Files;
            public Bitmap Image;
            public IVideoFeed Feed;
            public List<object> Tiles = new List<object>();   // Bitmap 또는 IVideoFeed
            Random rng;

            bool Wide { get { return Width >= Height; } }
            string Opposite { get { return Wide ? "Portrait" : "Landscape"; } }

            public void Run()
            {
                rng = new Random(Seed);
                List<string> list = FolderFiles();
                string path = null;
                try { path = PickSample(list); } catch (Exception) { }
                List<string> tilePaths = new List<string>();
                if (path != null && Layout != "Single") { try { tilePaths = PickTiles(path, list); } catch (Exception) { } }
                if (path != null)
                {
                    object o = null;
                    try { o = Load(path, 1400); } catch (Exception) { o = null; }
                    if (o is Bitmap) Image = (Bitmap)o; else Feed = o as IVideoFeed;
                    if (o != null) Path = path;
                }
                foreach (string t in tilePaths)
                {
                    object o = null;
                    try { o = Load(t, 900); } catch (Exception) { }
                    if (o != null) Tiles.Add(o);
                }
            }

            object Load(string path, int maxSide)
            {
                if (Photos.IsVideo(path)) return Still ? (object)StillOf(path, maxSide) : PreviewMotion.Prepare(path, rng);
                return Renderer.LoadPreview(path, maxSide);
            }

            Bitmap StillOf(string path, int maxSide)
            {
                if (Media.Video == null || VideoClips.IsBad(path)) return null;
                List<VideoClip> clips = VideoClips.For(path);
                string error;
                return Media.Video.Frame(path, clips.Count > 0 ? clips[rng.Next(clips.Count)].Start : 0, maxSide, maxSide, out error);
            }

            List<string> FolderFiles()
            {
                if (Source == "Url") { FilesKey = null; return WebSource.CachedFiles(Url); }
                string fk = Folder + "|" + UseVideo;
                if (CachedKey == fk && CachedFiles != null) { FilesKey = fk; Files = CachedFiles; return CachedFiles; }
                Files = Photos.List(Folder, 3000, UseVideo);
                FilesKey = fk;
                return Files;
            }

            string PickSample(List<string> list)
            {
                if (list.Count == 0) return null;
                string want;
                if (Layout == "Always") want = Opposite;
                else if (Layout == "Mix") want = "Any";
                else want = Orientation == "Auto" ? (Wide ? "Landscape" : "Portrait") : Orientation;
                for (int i = 0; i < 60; i++)
                {
                    string f = list[rng.Next(list.Count)];
                    if (list.Count > 1 && f == Avoid) continue;
                    if (want == "Any" || (Layout == "Always" ? Photos.Shape(f) == want : Photos.Matches(f, want))) return f;
                }
                return list[rng.Next(list.Count)];
            }

            // 미리보기용 여러 장: 첫 장 + 같은 모양 사진들
            List<string> PickTiles(string first, List<string> all)
            {
                List<string> result = new List<string>();
                if (Photos.Shape(first) != Opposite) return result;
                result.Add(first);
                int n = TileCount;
                if (n <= 0)
                {
                    int[] wh = Photos.SizeOrDefault(first);
                    n = Renderer.AutoTileCount(Width, Height, wh[0], wh[1]);
                }
                List<string> list = new List<string>(all);
                for (int i = list.Count - 1; i > 0; i--) { int j = rng.Next(i + 1); string t = list[i]; list[i] = list[j]; list[j] = t; }
                foreach (string f in list)
                {
                    if (result.Count >= n) break;
                    if (result.Contains(f)) continue;
                    if (Photos.Shape(f) == Opposite) result.Add(f);
                }
                return result;
            }

            public void DisposeAll()
            {
                if (Image != null) { Image.Dispose(); Image = null; }
                if (Feed != null) { Feed.Dispose(); Feed = null; }
                DisposeTiles();
            }

            public void DisposeTiles()
            {
                foreach (object t in Tiles) { IDisposable d = t as IDisposable; if (d != null) d.Dispose(); }
                Tiles.Clear();
            }
        }

        void UpdateHint()
        {
            if (previewImg == null && sampleLoading)
            {
                preview.EmptyText = "미리보기를 불러오는 중...";
                previewHint.Text = "";
                preview.Invalidate();
                return;
            }
            if (previewImg == null)
            {
                preview.EmptyText = NothingText(cur.Source, cur.Folder, UseVideo);
                if (cur.Source == "Url")
                {
                    previewHint.Text = "쓸 수 있는 주소: 사진 파일 주소 · 열 때마다 다른 사진을 주는 주소 · " +
                                       "사진 주소 목록(.txt, 한 줄에 하나) · 사진 링크가 있는 페이지(NAS 웹 폴더 목록 등)";
                    anotherBtn.Enabled = false;
                    preview.Invalidate();
                    return;
                }
                previewHint.Text = "";
                anotherBtn.Enabled = false;
                preview.Invalidate();
                return;
            }
            anotherBtn.Enabled = true;
            string oppText = CurIsWide ? "세로" : "가로";
            string way = CurIsWide ? "나란히" : "위아래로";
            if (tileImgs.Count >= 2)
            {
                previewHint.Text = oppText + " 사진 " + tileImgs.Count + "장이 이렇게 " + way + " 보여요.\n" +
                                   "사이 간격 색은 '여백 배경'의 단색을 써요 (흐린 사진이면 검정).";
                return;
            }
            string name = Path.GetFileName(previewPath);
            string sample = Photos.IsVideo(previewPath) ? "예시 영상(재생 중)" : "예시 사진";
            if (cur.Layout == "Mix")
            {
                previewHint.Text = "이 사진은 한 장으로 보여요. '다른 사진으로 보기'로 " + oppText +
                                   " 사진이 나왔을 때 모습도 볼 수 있어요.\n" + sample + ": " + name;
                return;
            }
            if (cur.Layout == "Always")
            {
                previewHint.Text = (cur.Source == "Url" ? "받아 둔 사진 중에 " : "폴더에 ") + oppText +
                                   " 사진이 2장 이상 없어서 한 장으로 보여요.\n" + sample + ": " + name;
                return;
            }
            previewHint.Text = cur.Fit == "Fit"
                ? "이 모니터에서 이렇게 보여요.\n" + sample + ": " + name
                : "밝은 부분이 화면에 보여요. 사진을 클릭하거나 드래그해서 위치를 정할 수 있어요.\n" + sample + ": " + name;
        }
    }
}
