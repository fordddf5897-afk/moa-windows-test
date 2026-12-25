using System;
using System.Collections.Generic;

namespace WallpaperChanger
{
    // ------------------------------------------------------------------
    // 여러 창이 모여서 모니터를 덮는지 (6.7.7)
    //  창 하나로는 다 안 덮어도, 나란히 띄운 창들(분할로 띄운 영상·사진 창 등)이 합쳐서 덮으면 가려진 것
    //  계산: 작업 영역에서 창 사각형을 하나씩 빼 나감. 남은 자리가 작업 영역의 1% 이하면 덮인 것
    //   (창 사이 얇은 틈은 봐 줌). 창이 수십 개여도 사각형 빼기 몇백 번이라 가벼움
    // ------------------------------------------------------------------
    public static class Cover
    {
        public struct Box
        {
            public int L, T, R, B;
            public Box(int l, int t, int r, int b) { L = l; T = t; R = r; B = b; }
            public long Area { get { return R > L && B > T ? (long)(R - L) * (B - T) : 0; } }
        }

        public const double Slack = 0.01;   // 덮이지 않은 자리가 이만큼(1%)까지면 덮인 것으로 봄

        // area 를 boxes 가 합쳐서 (slack 만큼 빼고) 덮는지
        public static bool Covers(Box area, List<Box> boxes, double slack)
        {
            long total = area.Area;
            if (total <= 0 || boxes == null || boxes.Count == 0) return false;
            long allowed = (long)(total * slack);
            List<Box> open = new List<Box>();
            open.Add(area);
            long openArea = total;
            foreach (Box c in boxes)
            {
                if (c.Area <= 0) continue;
                List<Box> next = new List<Box>(open.Count + 4);
                long nextArea = 0;
                foreach (Box o in open)
                {
                    // 겹치지 않으면 그대로
                    if (c.R <= o.L || c.L >= o.R || c.B <= o.T || c.T >= o.B) { next.Add(o); nextArea += o.Area; continue; }
                    // 겹치면 o 에서 c 를 뺀 나머지 (위·아래 띠, 가운데 줄의 왼쪽·오른쪽)
                    int it = Math.Max(o.T, c.T), ib = Math.Min(o.B, c.B);
                    if (c.T > o.T) Add(next, ref nextArea, new Box(o.L, o.T, o.R, it));
                    if (c.B < o.B) Add(next, ref nextArea, new Box(o.L, ib, o.R, o.B));
                    if (c.L > o.L) Add(next, ref nextArea, new Box(o.L, it, c.L, ib));
                    if (c.R < o.R) Add(next, ref nextArea, new Box(c.R, it, o.R, ib));
                }
                open = next;
                openArea = nextArea;
                if (openArea <= allowed) return true;
                if (open.Count > 4000) return false;   // 너무 잘게 쪼개지면 덮이지 않은 것으로 봄 (안전한 쪽)
            }
            return openArea <= allowed;
        }

        static void Add(List<Box> list, ref long area, Box b)
        {
            long a = b.Area;
            if (a <= 0) return;
            list.Add(b);
            area += a;
        }
    }
}
