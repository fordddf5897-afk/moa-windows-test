// 6.11.0: 설정 미리보기 그림 한 장 (모아 안의 설정 화면). 사진 고르기·그리기는 설정 창 미리보기와 같은 코드 (SettingsPreview.cs)
//  창 없이, 아무 스레드에서나. 영상은 재생하지 않고 한 장면만
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;

namespace WallpaperChanger
{
    public partial class SettingsForm
    {
        // 폴더 목록은 잠깐 기억 (설정을 하나 바꿀 때마다 폴더를 다시 훑지 않게)
        static readonly object shotGate = new object();
        static string shotKey;
        static List<string> shotFiles;
        static DateTime shotAt;

        // seed 가 같으면 같은 사진 (다른 값만 바꾸며 볼 때). size = 긴 변(px)
        public static Dictionary<string, object> Shot(MonitorSetting m, int seed, int size)
        {
            Dictionary<string, object> d = new Dictionary<string, object>();
            SampleJob job = new SampleJob();
            job.Still = true;
            job.Source = m.Source; job.Folder = m.Folder; job.Url = m.Url; job.Layout = m.Layout; job.Orientation = m.Orientation;
            job.TileCount = m.TileCount; job.Width = m.Width; job.Height = m.Height;
            job.UseVideo = m.AnimateGif && Media.Video != null && m.Source != "Url";
            job.Seed = seed;
            lock (shotGate) if ((DateTime.UtcNow - shotAt).TotalSeconds < 60) { job.CachedKey = shotKey; job.CachedFiles = shotFiles; }
            try
            {
                job.Run();
                if (job.FilesKey != null && job.Files != job.CachedFiles) lock (shotGate) { shotKey = job.FilesKey; shotFiles = job.Files; shotAt = DateTime.UtcNow; }
                double k = (double)size / Math.Max(m.Width, m.Height);
                int w = Math.Max(1, (int)Math.Round(m.Width * k)), h = Math.Max(1, (int)Math.Round(m.Height * k));
                double fx, fy;
                FocusParser.TryParse(m.Focus, out fx, out fy);
                List<Bitmap> tiles = new List<Bitmap>();
                foreach (object t in job.Tiles) if (t is Bitmap) tiles.Add((Bitmap)t);
                Bitmap view = tiles.Count >= 2 ? Renderer.RenderCollageBitmap(tiles, w, h, ScaledGap(m.TileGap, m.Width, w), fx, fy, m.Background)
                            : job.Image != null ? Renderer.RenderBitmap(job.Image, w, h, m.Fit, fx, fy, m.Background) : null;
                d["tiles"] = tiles.Count >= 2 ? tiles.Count : 1;
                d["photo"] = job.Path ?? "";
                if (view == null) { d["message"] = NothingText(m.Source, m.Folder, job.UseVideo); return d; }
                using (view)
                using (MemoryStream s = new MemoryStream())
                {
                    view.Save(s, ImageFormat.Jpeg);
                    d["image"] = Convert.ToBase64String(s.ToArray());
                }
                return d;
            }
            finally { job.DisposeAll(); }
        }

        static int ScaledGap(int gap, int width, int w) { return gap <= 0 ? 0 : Math.Max(1, (int)Math.Round(gap * (double)w / Math.Max(1, width))); }

        // 보여 줄 사진이 없을 때의 말 (설정 창과 같이)
        static string NothingText(string source, string folder, bool useVideo)
        {
            if (source == "Url") return "주소를 입력하고 '주소 확인'을 누르면\n사진을 받아서 미리 보여 줘요.";
            if (string.IsNullOrEmpty(folder) || !Directory.Exists(folder)) return "사진 폴더를 선택해 주세요.";
            if (!useVideo && Media.Video != null && Photos.List(folder, 1, true).Count > 0) return "이 폴더에는 영상만 있어요.\n'움직이는 GIF·영상 재생'을 켜면 영상을 써요.";
            return useVideo ? "이 폴더에 사진·GIF·영상이 없어요." : "이 폴더에 사진(jpg, png, bmp, gif)이 없어요.";
        }
    }
}
