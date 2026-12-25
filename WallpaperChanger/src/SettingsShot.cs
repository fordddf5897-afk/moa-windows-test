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
            int tiles;
            string photo, message;
            using (Bitmap view = ViewOf(m, seed, size, out tiles, out photo, out message))
            {
                d["tiles"] = tiles;
                d["photo"] = photo;
                if (view == null) d["message"] = message; else d["image"] = Jpeg(view);
            }
            return d;
        }

        static string Jpeg(Bitmap b)
        {
            using (MemoryStream s = new MemoryStream())
            {
                b.Save(s, ImageFormat.Jpeg);
                return Convert.ToBase64String(s.ToArray());
            }
        }

        // 장면 한 장. limit 글자를 넘으면 화질을 낮춰서 (움직이는 동안 잠깐 보이는 것)
        static string Frame(Bitmap b, int limit)
        {
            string text = null;
            foreach (long quality in new long[] { 75, 55, 40, 28 })
                using (MemoryStream s = new MemoryStream())
                using (EncoderParameters how = new EncoderParameters(1))
                {
                    how.Param[0] = new EncoderParameter(System.Drawing.Imaging.Encoder.Quality, quality);
                    b.Save(s, Array.Find(ImageCodecInfo.GetImageEncoders(), x => x.FormatID == ImageFormat.Jpeg.Guid), how);
                    text = Convert.ToBase64String(s.ToArray());
                    if (text.Length <= limit) break;
                }
            return text;
        }

        // 이 설정으로 보이는 그림 (없으면 null 과 이유)
        static Bitmap ViewOf(MonitorSetting m, int seed, int size, out int tileCount, out string photo, out string message)
        {
            message = "";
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
                tileCount = tiles.Count >= 2 ? tiles.Count : 1;
                photo = job.Path ?? "";
                if (view == null) message = NothingText(m.Source, m.Folder, job.UseVideo);
                return view;
            }
            finally { job.DisposeAll(); }
        }

        // 6.12.0: 전환 효과 미리보기. 설정 창의 '미리보기'와 같은 일을 장면 여러 장(JPEG)으로 — 모아가 순서대로 넘기면 움직여 보임
        //  seed 의 사진 → 다음 사진. index = 효과 목록이 '차례대로'일 때 지난번 자리 (답으로 돌려줌)
        public static Dictionary<string, object> EffectShot(MonitorSetting m, int seed, int size, int index)
        {
            Dictionary<string, object> d = new Dictionary<string, object>();
            int tiles, next = seed;
            string photo, other = "", message;
            Bitmap from = null, to = null;
            try
            {
                from = ViewOf(m, seed, size, out tiles, out photo, out message);
                for (int i = 0; from != null && i < 6 && (to == null || other == photo); i++)   // 앞뒤가 같은 사진이면 다른 것으로
                {
                    if (to != null) to.Dispose();
                    next = next == int.MaxValue ? 0 : next + 1;
                    to = ViewOf(m, next, size, out tiles, out other, out message);
                    if (to == null) break;
                }
                if (from == null || to == null) { d["message"] = message; return d; }
                string effect = m.Transition, label;
                bool fromList = effect == "Random";
                if (fromList) effect = TransitionFx.Pick(m.Playlist, m.PlaylistOrder, ref index);
                Compositor c = FocusPreview.MakeEffect(from, to, effect, m.Direction, m.Height > m.Width, fromList, out label);
                int count = Math.Max(8, Math.Min(48, m.TransitionMs * 24 / 1000));   // 1초에 24장, 길면 48장까지
                List<object> frames = new List<object>();
                const int Whole = 900 * 1000;   // 답 한 줄은 1MB 아래로 (연결 규칙)
                int sum = 0;
                using (Bitmap b = new Bitmap(c.W, c.H, PixelFormat.Format32bppRgb))
                    for (int i = 0; i < count; i++)
                    {
                        double e = 0.5 - 0.5 * Math.Cos(Math.PI * i / (count - 1));   // 바탕화면과 같은 빠르기
                        BitmapData bits = b.LockBits(new Rectangle(0, 0, c.W, c.H), ImageLockMode.WriteOnly, PixelFormat.Format32bppRgb);
                        try { c.Render(e, bits.Scan0, bits.Stride); } finally { b.UnlockBits(bits); }
                        string text = Frame(b, Whole / count);
                        sum += text.Length;
                        frames.Add(text);
                    }
                if (sum > Whole)   // 그래도 크면 장면을 골고루 덜어 냄 (첫 장면과 마지막 장면은 남김)
                {
                    int few = Math.Max(8, (int)((long)count * Whole / sum) - 1);
                    List<object> some = new List<object>();
                    for (int i = 0; i < few; i++) some.Add(frames[(int)Math.Round(i * (count - 1) / (double)(few - 1))]);
                    frames = some;
                }
                d["frames"] = frames;
                d["ms"] = m.TransitionMs;
                d["name"] = label;
                d["seed"] = next;
                d["index"] = index;
                return d;
            }
            finally
            {
                if (from != null) from.Dispose();
                if (to != null) to.Dispose();
            }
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
