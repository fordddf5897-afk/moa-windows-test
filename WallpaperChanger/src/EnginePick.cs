using System;
using System.Collections.Generic;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Net;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

namespace WallpaperChanger
{
    // 바탕화면 바꾸기 — 고르기: 폴더·인터넷 주소에서 후보 모으기, 순서, 방향, 여러 장 나란히
    //  6.9.7: Core.cs 에서 옮김 (내용은 그대로). 필드는 Engine.cs 에
    public partial class Engine
    {
        Source GetSource(MonitorSetting ms, string label, string last)
        {
            Source s = new Source();
            if (ms.Source != "Url")
            {
                bool withVideo = ms.AnimateGif && Animator != null && Media.Video != null;
                List<string> files = VideoClips.Expand(folders.Get(ms.Folder), withVideo);
                if (files.Count == 0) { Log.Write(label + ": 사진(jpg/png/bmp/gif" + (withVideo ? "/영상" : "") + ")이 없습니다 - " + ms.Folder); return null; }
                s.Items = files;
                s.Resolve = VideoClips.FileOf;
                return s;
            }

            if (!WebSource.IsWebUrl(ms.Url))
            {
                Log.Write(label + ": 인터넷 주소가 비어 있거나 올바르지 않아요 - " + ms.Url);
                return null;
            }
            WebPool pool = WebSource.GetPool(ms.Url);
            if (pool.Note != null) Log.Write(label + ": " + pool.Note);

            if (pool.Kind == WebKind.Image)
            {
                // 사진 주소 하나. 여러 장 모드면 (매번 다른 사진을 주는 주소일 때) 몇 장 더 받아 봄
                List<string> got = new List<string>();
                int want = ms.Layout == "Single" ? 1 : (ms.TileCount > 0 ? ms.TileCount : 5) + 1;
                int dupes = 0;
                for (int i = 0; i < want + 3 && got.Count < want; i++)
                {
                    string f = WebSource.FetchDirect(ms.Url);
                    if (!got.Contains(f)) { got.Add(f); dupes = 0; }
                    else if (++dupes >= 2) break;   // 두 번 연속 같은 사진 = 늘 같은 사진을 주는 주소
                }
                s.Items = got;
                s.Resolve = Same;
                s.DirectOnly = got.Count < 2;
                return s;
            }

            if (pool.Items.Count == 0)
            {
                Log.Write(label + ": 주소에서 사진을 찾지 못했어요 - " + ms.Url);
                return null;
            }
            s.Items = pool.Items;
            if (pool.Kind == WebKind.Offline) s.Resolve = Same;
            else
            {
                ItemFetcher fetcher = new ItemFetcher();
                fetcher.SourceUrl = ms.Url.Trim();
                s.Resolve = fetcher.Resolve;
            }
            return s;
        }

        // ---------------- 사진 고르기 ----------------
        public List<string> Choose(List<string> items, MonitorSetting ms, MonitorInfo m, string last,
                                   List<string> used, string label, Func<string, string> resolve, out bool collage)
        {
            collage = false;
            List<string> result = new List<string>();
            List<string> ordered = Ordered(items, ms.Order, last, ms.Source == "Url" ? "" : ms.Folder);
            string opposite = m.Width >= m.Height ? "Portrait" : "Landscape";

            if (ms.Layout == "Always")
            {
                List<string> group = Collect(ordered, 0, opposite, last, used, ms.TileCount > 0 ? ms.TileCount : 5, resolve);
                group = TrimToCount(group, ms, m, resolve);
                if (group.Count >= 2) { collage = true; return group; }
                Log.Write(label + ": " + (opposite == "Portrait" ? "세로" : "가로") + " 사진이 2장 이상 없어 한 장으로 보여 줍니다.");
            }

            string want = ms.Layout == "Single" ? ResolveWant(ms.Orientation, m) : "Any";
            string first = PickOne(ordered, want, last, used, resolve);
            if (first == null) return result;
            result.Add(first);

            if (ms.Layout == "Mix" && ShapeOf(first, resolve) == opposite)
            {
                List<string> excl = new List<string>(used);
                excl.Add(first);
                int start = ordered.IndexOf(first) + 1;
                int max = ms.TileCount > 0 ? ms.TileCount : 5;
                result.AddRange(Collect(ordered, start, opposite, last, excl, max - 1, resolve));
                result = TrimToCount(result, ms, m, resolve);
                collage = result.Count >= 2;
                return result;
            }

            if (want != "Any" && !Matches(first, want, resolve))
                Log.Write(label + ": 맞는 " + (want == "Portrait" ? "세로" : "가로") + " 사진이 없어 방향과 상관없이 선택했어요.");
            return result;
        }

        static string ShapeOf(string item, Func<string, string> resolve)
        {
            string f = resolve(item);
            return f == null ? "" : Photos.Shape(f);
        }

        static bool Matches(string item, string want, Func<string, string> resolve)
        {
            if (want == "Any") return resolve(item) != null;
            string s = ShapeOf(item, resolve);
            return s == want || s == "Square";
        }

        static List<string> TrimToCount(List<string> group, MonitorSetting ms, MonitorInfo m, Func<string, string> resolve)
        {
            if (group.Count == 0) return group;
            int n = ms.TileCount;
            if (n <= 0)
            {
                string f = resolve(group[0]);
                int[] wh = f == null ? new int[] { 2, 3 } : Photos.SizeOrDefault(f);
                n = Renderer.AutoTileCount(m.Width, m.Height, wh[0], wh[1]);
            }
            if (group.Count > n) group = group.GetRange(0, n);
            return group;
        }

        static string ResolveWant(string orientation, MonitorInfo m)
        {
            if (orientation == "Auto") return m.Height > m.Width ? "Portrait" : "Landscape";
            return orientation;
        }

        List<string> Ordered(List<string> items, string order, string last, string folder)
        {
            List<string> kept = PhotoPrefs.Filter(items, folder, UseBangju);   // 다시 안 보기·연사 중 덜 선명한 사진 빼기
            if (order != "Sequential") return PhotoPrefs.WeightedShuffle(kept, rng, folder, UseBangju);   // 즐겨찾기·몇 년 전 오늘은 자주

            // 차례대로: 목록에서 지난번 것이 있던 자리의 다음부터 (6.9.7. 예전엔 글자로만 견줘서 구간이 10개 이상이면 뒤 구간이,
            //  이름순이 아닌 인터넷 목록이면 일부 사진이 끝내 안 나왔음)
            int at = -1;
            for (int i = 0; i < items.Count && at < 0; i++) if (string.Equals(items[i], last, StringComparison.OrdinalIgnoreCase)) at = i;
            // 지난번 것이 목록에서 없어졌으면(지움 등) 그 이름이 있었을 자리부터. 인터넷 목록은 이름순이 아니므로 처음부터
            if (at < 0 && folder.Length > 0 && !string.IsNullOrEmpty(last))
                for (int i = 0; i < items.Count; i++) if (ByName(items[i], last) < 0) at = i;
            HashSet<string> keep = kept.Count == items.Count ? null : new HashSet<string>(kept, StringComparer.OrdinalIgnoreCase);
            List<string> list = new List<string>(kept.Count);
            for (int k = 1; k <= items.Count; k++)
            {
                string p = items[(at + k) % items.Count];
                if (keep == null || keep.Contains(p)) list.Add(p);
            }
            return list;
        }

        // 파일 이름순, 같은 영상이면 구간 번호순
        static int ByName(string a, string b)
        {
            int c = StringComparer.OrdinalIgnoreCase.Compare(VideoClips.FileOf(a), VideoClips.FileOf(b));
            return c != 0 ? c : ClipNo(a).CompareTo(ClipNo(b));
        }

        static int ClipNo(string item)
        {
            int q = item.IndexOf('?'), n;
            return q >= 0 && int.TryParse(item.Substring(q + 1), out n) ? n : 0;
        }

        // 1차: 방향이 맞고 다른 모니터와 겹치지 않는 사진 / 2차: 방향 무시 / 3차: 겹쳐도 됨. 방금 보던 사진은 피함
        static string PickOne(List<string> ordered, string want, string last, List<string> used, Func<string, string> resolve)
        {
            if (ordered.Count == 0) return null;
            if (ordered.Count == 1) return ordered[0];
            for (int pass = 1; pass <= 3; pass++)
            {
                foreach (string p in ordered)
                {
                    if (string.Equals(p, last, StringComparison.OrdinalIgnoreCase)) continue;
                    if (pass < 3 && used.Contains(p)) continue;
                    if (pass == 1 && !Matches(p, want, resolve)) continue;
                    if (pass > 1 && resolve(p) == null) continue;
                    return p;
                }
            }
            return ordered[0];
        }

        // start 위치부터 한 바퀴 돌며 shape 모양 사진을 max 장까지.
        // 처음엔 방금 보던 사진과 다른 모니터 사진을 빼고, 모자라면 조금씩 허용
        static List<string> Collect(List<string> ordered, int start, string shape, string last, List<string> exclude,
                                    int max, Func<string, string> resolve)
        {
            List<string> got = new List<string>();
            if (max <= 0 || ordered.Count == 0) return got;
            for (int pass = 1; pass <= 3 && got.Count < max; pass++)
            {
                for (int k = 0; k < ordered.Count && got.Count < max; k++)
                {
                    string p = ordered[(start + k) % ordered.Count];
                    if (got.Contains(p)) continue;
                    if (pass < 3 && exclude.Contains(p)) continue;
                    if (pass < 2 && string.Equals(p, last, StringComparison.OrdinalIgnoreCase)) continue;
                    if (ShapeOf(p, resolve) != shape) continue;
                    got.Add(p);
                }
            }
            return got;
        }
    }
}
