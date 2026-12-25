using System;
using System.Collections.Generic;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Threading.Tasks;

namespace WallpaperChanger
{
    // ------------------------------------------------------------------
    // 전환 효과 이름과 고르기 (설정 값 → 실제로 그릴 효과·방향)
    // ------------------------------------------------------------------
    public static class TransitionFx
    {
        // 설정에 저장되는 값. None/Random 은 실제 효과가 아님. 방향 종류(무리)끼리 모아 둠
        public static readonly string[] Values = { "None", "Random",
            "Slide", "Cover", "Reveal", "Wipe", "Scanner", "Wave", "Dust",
            "Spiral", "Vortex", "Shutter",
            "Zoom", "Heart", "Star", "Coin", "Ripple",
            "Curtain",
            "Ink", "Burn", "Shatter",
            "Snow", "Petals", "Confetti", "Bill", "Stars",
            "Luma",
            "Fade", "Black", "Gacha", "Tv", "Glitch", "Mosaic", "Fireworks" };
        public static readonly string[] Labels = { "없음", "무작위",
            "밀어내기", "덮기", "걷어내기", "닦아내기", "스캐너", "파도", "가루로 흩어지기",
            "게임 화면 전환", "소용돌이", "카메라 셔터",
            "확대 페이드", "하트", "별", "동전", "물결",
            "커튼",
            "잉크 번짐", "불타는 종이", "유리 깨짐",
            "눈 내리기", "꽃잎·하트 날리기", "색종이", "지폐", "별똥별",
            "흑백 그림",
            "페이드", "검게 넘기기", "가챠", "레트로 TV", "글리치", "모자이크", "폭죽" };
        public static readonly string[] Playable = {
            "Slide", "Cover", "Reveal", "Wipe", "Scanner", "Wave", "Dust",
            "Spiral", "Vortex", "Shutter",
            "Zoom", "Heart", "Star", "Coin", "Ripple",
            "Curtain",
            "Ink", "Burn", "Shatter",
            "Snow", "Petals", "Confetti", "Bill", "Stars",
            "Luma",
            "Fade", "Black", "Gacha", "Tv", "Glitch", "Mosaic", "Fireworks" };

        // ---------------- 방향 ----------------
        // 효과마다 고를 수 있는 "방향"이 다름 (움직이는 쪽 / 도는 쪽 / 펼치기·모으기 / 여닫는 쪽 / 시작 자리 / 바람)
        //  설정 값: Auto(효과마다 기본) / Random(그 효과가 가진 것 중 무작위) / 아래 값들
        public static readonly string[] Moves = { "Left", "Right", "Up", "Down", "UpLeft", "UpRight", "DownLeft", "DownRight" };
        static readonly string[] MoveLabels = { "← 왼쪽으로", "→ 오른쪽으로", "↑ 위로", "↓ 아래로", "↖ 왼쪽 위로", "↗ 오른쪽 위로", "↙ 왼쪽 아래로", "↘ 오른쪽 아래로" };

        // 효과의 방향 무리 (목록에 같이 보여 줌). 방향이 없으면 "None"
        public static string Group(string fx)
        {
            switch (fx)
            {
                case "Slide": case "Cover": case "Reveal": case "Wipe": case "Scanner": case "Wave": case "Dust": return "Move";
                case "Spiral": case "Vortex": case "Shutter": return "Spin";
                case "Zoom": case "Heart": case "Star": case "Coin": case "Ripple": return "Open";
                case "Curtain": return "Curtain";
                case "Ink": case "Burn": case "Shatter": return "Origin";
                case "Snow": case "Petals": case "Confetti": case "Bill": case "Stars": return "Wind";
                case "Luma": return "Picture";
                case "None": case "Random": return "";
                default: return "None";
            }
        }

        public static readonly string[] Groups = { "Move", "Spin", "Open", "Curtain", "Origin", "Wind", "Picture", "None" };
        public static readonly string[] GroupLabels = { "8방향", "회전", "펼침·모음", "여닫기", "시작점", "바람", "그림", "방향 없음" };
        public static readonly string[] GroupHints = {
            "움직이는 방향: ←→↑↓와 대각선 ↖↗↙↘",
            "도는 방향: 시계 방향 / 반시계 방향",
            "가운데서 펼치기 / 가운데로 모으기",
            "좌우에서 / 위에서",
            "시작하는 자리: 가운데 / 모서리 / 아래쪽 / 아무 곳",
            "옆으로 부는 바람 (별똥별은 떨어지는 방향)",
            "흑백 그림 모양대로 검은 곳부터 (설정 폴더 '전환 그림'·꾸미기 팩에 넣으면 늘어남)",
            "방향이 따로 없는 효과" };

        public static string GroupLabel(string fx)
        {
            int i = Array.IndexOf(Groups, Group(fx));
            return i >= 0 ? GroupLabels[i] : "";
        }

        // 이 효과에서 고를 수 있는 방향 값과 이름 (자동·무작위 빼고). 이름은 "짧은 이름|설명"
        public static string[] Choices(string fx, out string[] labels)
        {
            switch (Group(fx))
            {
                case "Move":
                    labels = MoveLabels;
                    return Moves;
                case "Spin":
                    labels = new string[] { "↻ 시계 방향", "↺ 반시계 방향" };
                    return new string[] { "CW", "CCW" };
                case "Open":
                    if (fx == "Zoom") labels = new string[] { "들어오기|새 사진이 줄어들며 자리 잡음", "나가기|이전 사진이 커지며 사라짐" };
                    else if (fx == "Ripple") labels = new string[] { "퍼지기|가운데서 밖으로", "모이기|가장자리에서 가운데로" };
                    else labels = new string[] { "펼치기|모양이 커지며 새 사진", "오므리기|이전 사진이 모양으로 작아지며" };
                    return new string[] { "Open", "Close" };
                case "Curtain":
                    labels = new string[] { "좌우에서|양옆에서 닫혔다 열림", "위에서|위에서 내려왔다 올라감" };
                    return new string[] { "Side", "Top" };
                case "Origin":
                    labels = new string[] { "가운데에서", "모서리에서", "아래쪽에서", "아무 곳에서" };
                    return new string[] { "Center", "Corner", "Bottom", "Spot" };
                case "Wind":
                    if (fx == "Stars")
                    {
                        labels = new string[] { "↙ 왼쪽 아래로", "↘ 오른쪽 아래로" };
                        return new string[] { "Left", "Right" };
                    }
                    labels = new string[] { "바람 없이|곧게 떨어짐", "← 바람|왼쪽으로 날림", "→ 바람|오른쪽으로 날림" };
                    return new string[] { "Calm", "Left", "Right" };
                case "Picture":
                    {
                        List<KeyValuePair<string, string>> masks = LumaMasks.List();
                        string[] v = new string[masks.Count];
                        labels = new string[masks.Count];
                        for (int i = 0; i < masks.Count; i++) { v[i] = masks[i].Key; labels[i] = masks[i].Value + "|그림"; }
                        return v;
                    }
            }
            labels = new string[0];
            return new string[0];
        }

        public static string[] Choices(string fx) { string[] l; return Choices(fx, out l); }

        // 설정에 저장될 수 있는 방향 값 전부
        public static readonly string[] AllDirs = { "Auto", "Random", "Left", "Right", "Up", "Down", "UpLeft", "UpRight", "DownLeft", "DownRight",
                                                    "CW", "CCW", "Open", "Close", "Side", "Top", "Center", "Corner", "Bottom", "Spot", "Calm" };

        // 설정 창 방향 목록: 효과에 맞게 (값, "짧은 이름|설명")
        public static void DirMenu(string effect, out string[] values, out string[] labels)
        {
            List<string> v = new List<string>(), l = new List<string>();
            v.Add("Auto"); l.Add("자동|효과마다 어울리는 방향");
            if (effect == "Random")
            {
                // 무작위 효과: 8방향 효과에만 쓰는 방향을 고를 수 있음 (나머지 효과는 자동)
                for (int i = 0; i < 4; i++) { v.Add(Moves[i]); l.Add(MoveLabels[i] + "|8방향 효과에만"); }
            }
            else
            {
                string[] cl;
                string[] c = Choices(effect, out cl);
                v.AddRange(c); l.AddRange(cl);
            }
            v.Add("Random"); l.Add("무작위|바뀔 때마다 효과에 맞게 아무거나");
            values = v.ToArray(); labels = l.ToArray();
        }

        static readonly Random rnd = new Random();

        public static bool UsesDirection(string effect)
        {
            return effect == "Random" || Choices(effect).Length > 0;
        }

        public static string Name(string effect)
        {
            int i = Array.IndexOf(Values, effect);
            return i >= 0 ? Labels[i] : effect;
        }

        // 모니터끼리 이어서 흐를 때 방향: 움직이는 효과는 흐르는 쪽으로. 파도·가루는 흐르는 쪽을 따르되 비스듬히도
        public static string FlowDir(string effect, string flowDir)
        {
            if (effect != "Wave" && effect != "Dust") return flowDir;
            lock (rnd)
            {
                int k = rnd.Next(3);
                return k == 0 ? flowDir : (k == 1 ? "Up" : "Down") + flowDir;
            }
        }

        // 기록용 짧은 표시
        public static string Arrow(string dir)
        {
            switch (dir)
            {
                case "UpLeft": return "↖";
                case "UpRight": return "↗";
                case "DownLeft": return "↙";
                case "DownRight": return "↘";
                case "Left": return "←";
                case "Right": return "→";
                case "Up": return "↑";
                case "Down": return "↓";
                case "CW": return "↻";
                case "CCW": return "↺";
                case "Open": return "펼침";
                case "Close": return "모음";
                case "Side": return "좌우";
                case "Top": return "위에서";
                case "Center": return "가운데";
                case "Corner": return "모서리";
                case "Bottom": return "아래";
                case "Spot": return "아무 곳";
                case "Calm": return "바람 없이";
            }
            if (dir != null && dir.StartsWith("Mask:")) return LumaMasks.NameOf(dir);
            return "";
        }

        // 자동일 때: 예전부터 쓰던 모양 그대로
        static string AutoDir(string fx, bool portrait)
        {
            switch (fx)
            {
                case "Wave": return Moves[rnd.Next(Moves.Length)];   // 파도는 자동이어도 8방향 중에서
                case "Wipe": return portrait ? "Down" : "Right";
                case "Scanner": return "Down";
                case "Dust": return "Right";
                case "Slide": case "Cover": case "Reveal": return portrait ? "Up" : "Left";
                case "Spiral": case "Shutter": return "CW";
                case "Vortex": return "CCW";
                case "Zoom": case "Heart": case "Star": case "Coin": case "Ripple": return "Open";
                case "Curtain": return "Side";
                case "Ink": case "Shatter": return "Center";
                case "Burn": return "Spot";
                case "Petals": return "Right";
                case "Snow": case "Confetti": case "Bill": return "Calm";
                case "Stars": return "Left";
                case "Luma":
                    {
                        string[] c = Choices(fx);
                        return c.Length > 0 ? c[rnd.Next(c.Length)] : "";
                    }
            }
            return "";
        }

        // 무작위·자동을 실제 효과와 방향으로 바꿈 (방향이 없는 효과는 dir = "")
        public static void Resolve(string effect, string direction, bool portrait, out string fx, out string dir)
        {
            lock (rnd)
            {
                fx = effect;
                if (fx == "Random") fx = Playable[rnd.Next(Playable.Length)];
                if (Array.IndexOf(Playable, fx) < 0) fx = "Fade";
                string[] c = Choices(fx);
                if (fx == "Luma" && c.Length == 0) { fx = "Fade"; dir = ""; return; }   // 전환 그림이 하나도 없으면
                if (c.Length == 0) { dir = ""; return; }
                if (direction == "Random") dir = c[rnd.Next(c.Length)];
                else if (Array.IndexOf(c, direction) >= 0) dir = direction;
                else dir = AutoDir(fx, portrait);
            }
        }

        public static int NextSeed() { lock (rnd) return rnd.Next(); }

        // 무작위 목록 (설정 값: 쉼표로 구분, 비어 있으면 전부)
        public static string[] PlaylistOf(string playlist)
        {
            List<string> l = new List<string>();
            foreach (string part in (playlist ?? "").Split(new char[] { ',' }, StringSplitOptions.RemoveEmptyEntries))
            {
                string v = part.Trim();
                foreach (string p in Playable)
                    if (string.Equals(p, v, StringComparison.OrdinalIgnoreCase) && !l.Contains(p)) l.Add(p);
            }
            return l.Count == 0 ? Playable : l.ToArray();
        }

        // 목록에서 이번에 쓸 효과. index = 지난번에 쓴 순서 (바뀐 값으로 돌려줌)
        //  Shuffle: 무작위 (바로 전과 같은 건 피함) / Sequential: 목록 순서대로 돌아가며
        public static string Pick(string playlist, string order, ref int index)
        {
            string[] l = PlaylistOf(playlist);
            if (order == "Sequential")
            {
                index = index < 0 ? 0 : (index + 1) % l.Length;
                return l[index];
            }
            lock (rnd)
            {
                int k = rnd.Next(l.Length);
                if (l.Length > 1 && k == index) k = (k + 1 + rnd.Next(l.Length - 1)) % l.Length;
                index = k;
                return l[k];
            }
        }
    }

    // ------------------------------------------------------------------
    // 이전 사진 → 새 사진 장면 만들기 (바탕화면 효과 창과 설정 창 미리보기가 같이 씀)
    // 사진은 BGRA 바이트, 크기는 둘 다 W x H. 진행도 e 는 0~1 (이미 부드럽게 바꾼 값)
    // ------------------------------------------------------------------
    public partial class Compositor
    {
        public readonly int W, H;
        byte[] f, n;   // 그래픽카드로 그리면 올린 뒤 버림 (DropPixels)
        public readonly string Effect, Dir;
        public string Note = "";   // 기록용 (가챠 등급 등)

        ushort[] shape;            // 하트·별·동전·지폐: 가운데서부터 "그 모양 기준 거리" (0~60000)
        readonly int seed;
        ushort[] rdist; byte[] rang; int maxDist;   // 물결: 가운데서 거리(픽셀), 각도
        byte[] fb;                 // 꽃잎: 장면을 먼저 그려 두는 곳
        Sprite[] sprites; Particle[] parts;
        byte[] dist, ang;          // 가챠: 가운데서 거리(0~255), 각도(0~255)
        byte[] luma;               // 흑백 그림 전환: 화면 크기 밝기 지도 (어두운 곳부터 바뀜)
        byte[] col = new byte[3 * 256];   // 가챠: 각도별 빛 색 (BGR)

        // 만들 때(효과 준비) 그림 픽셀을 읽는 효과: 가루로 흩어지기(조각 색). 나머지는 그릴 때만 읽음 (6.7.8)
        internal static bool BuildReadsPixels(string effect) { return effect == "Dust"; }

        // 나중에 만든 그림을 넘겨줌 (칸 조각을 CPU 로 그리게 될 때 만들 때)
        internal void SetPixels(byte[] from, byte[] to) { f = from; n = to; }

        public Compositor(byte[] from, byte[] to, int w, int h, string effect, string dir, int seed)
        {
            f = from; n = to; W = w; H = h; Effect = effect; Dir = dir;
            this.seed = seed;
            Random r = new Random(seed);
            if (Effect == "Heart" || Effect == "Star" || Effect == "Coin") BuildShape(Effect);
            if (Effect == "Gacha") BuildGacha(r);
            if (Effect == "Ripple") BuildRipple();
            if (Effect == "Petals") BuildPetals(r);
            if (Effect == "Luma") luma = LumaMasks.Load(Dir, W, H);
            BuildMore(r);
        }

        // CPU 로 그릴 때만 필요한 큰 재료 (그래픽카드로 그리면 만들지 않음): 장면 버퍼, 거리·각도 지도
        void EnsureCpuMaterials()
        {
            switch (Effect)
            {
                case "Petals": case "Shatter": case "Dust": case "Snow": case "Stars": case "Confetti": case "Fireworks": case "Bill":
                    if (fb == null) fb = new byte[W * H * 4];
                    break;
                case "Ripple": if (rdist == null) BuildRippleMaps(); break;
                case "Gacha": if (dist == null) BuildGachaMaps(); break;
                case "Shutter": case "Vortex": if (pdist == null) BuildPolarMaps(); break;
            }
        }

        // ---- 장면 만들기: dst 는 한 줄이 stride 바이트인 BGRA 버퍼
        public void Render(double e, IntPtr dst, int stride)
        {
            if (e < 0) e = 0; if (e > 1) e = 1;
            EnsureCpuMaterials();
            switch (Effect)
            {
                case "Slide": Shift(e, true, true, dst, stride); break;
                case "Cover": Shift(e, false, true, dst, stride); break;
                case "Reveal": Shift(e, true, false, dst, stride); break;
                case "Wipe": Wipe(e, dst, stride); break;
                case "Black": Black(e, dst, stride); break;
                case "Zoom": Zoom(e, dst, stride); break;
                case "Heart":
                case "Star":
                case "Coin": Shape(e, dst, stride); break;
                case "Tv": Tv(e, dst, stride); break;
                case "Glitch": Glitch(e, dst, stride); break;
                case "Mosaic": Mosaic(e, dst, stride); break;
                case "Petals": Petals(e, dst, stride); break;
                case "Ripple": Ripple(e, dst, stride); break;
                case "Gacha": Gacha(e, dst, stride); break;
                case "Luma": if (luma != null) Luma(e, dst, stride); else Blend((int)Math.Round(e * 256), dst, stride); break;
                default:
                    if (!RenderMore(e, dst, stride)) Blend((int)Math.Round(e * 256), dst, stride);
                    break;
            }
        }

        static IntPtr Row(IntPtr dst, int stride, int y) { return new IntPtr(dst.ToInt64() + (long)y * stride); }

        void Blend(int a, IntPtr dst, int stride)
        {
            int rb = W * 4;
            Parallel.For(0, H, () => new byte[rb], (y, s, row) =>
            {
                int o = y * rb;
                for (int i = 0; i < rb; i++) { int x = f[o + i]; row[i] = (byte)(x + (((n[o + i] - x) * a) >> 8)); }
                Marshal.Copy(row, 0, Row(dst, stride, y), rb);
                return row;
            }, row => { });
        }

        // 움직이는 쪽 → 가로(sx)·세로(sy) 각각 -1/0/1 (대각선이면 둘 다)
        protected void MoveVec(out int sx, out int sy)
        {
            string d = Dir ?? "";
            sx = d.EndsWith("Left") ? -1 : d.EndsWith("Right") ? 1 : 0;
            sy = d.StartsWith("Up") ? -1 : d.StartsWith("Down") ? 1 : 0;
            if (sx == 0 && sy == 0) sy = 1;
        }

        // 움직이는 쪽으로 "지나간 거리" 표: pos(x, y) = ax[x] + ay[y], 0 ~ size
        //  옆·위아래면 그 축의 픽셀 수, 대각선이면 모서리에서 모서리까지 (경계선은 화면 대각선과 나란함)
        double MoveAxes(out int[] ax, out int[] ay)
        {
            int sx, sy;
            MoveVec(out sx, out sy);
            bool diag = sx != 0 && sy != 0;
            double size = diag ? (W + H) / 2.0 : sx != 0 ? W : H;
            ax = new int[W]; ay = new int[H];
            for (int x = 0; x < W; x++)
            {
                int xx = sx > 0 ? x : W - 1 - x;
                ax[x] = sx == 0 ? 0 : diag ? (int)(xx / (double)Math.Max(1, W - 1) * size / 2) : xx;
            }
            for (int y = 0; y < H; y++)
            {
                int yy = sy > 0 ? y : H - 1 - y;
                ay[y] = sy == 0 ? 0 : diag ? (int)(yy / (double)Math.Max(1, H - 1) * size / 2) : yy;
            }
            return size;
        }

        // 밀어내기(둘 다 움직임) / 덮기(새 사진만) / 걷어내기(이전 사진만). Dir = 움직이는 쪽 (대각선도)
        void Shift(double e, bool moveOld, bool moveNew, IntPtr dst, int stride)
        {
            int sx, sy;
            MoveVec(out sx, out sy);
            int dx = (int)Math.Round(e * W), dy = (int)Math.Round(e * H);
            int oldX = moveOld ? sx * dx : 0, oldY = moveOld ? sy * dy : 0;                 // 이전 사진 위치
            int newX = moveNew ? sx * dx - sx * W : 0, newY = moveNew ? sy * dy - sy * H : 0; // 새 사진 위치 (반대편에서 들어옴)
            bool newOnTop = moveNew;                           // 덮기·밀어내기는 새 사진이 위, 걷어내기는 이전 사진이 위
            byte[] top = newOnTop ? n : f, bottom = newOnTop ? f : n;
            int tx = newOnTop ? newX : oldX, ty = newOnTop ? newY : oldY;
            int bx = newOnTop ? oldX : newX, by = newOnTop ? oldY : newY;
            int rb = W * 4;
            // 대각선 밀어내기: 두 사진이 비켜 가는 모서리는 어두운 바탕
            byte[] gap = null;
            if (moveOld && moveNew && sx != 0 && sy != 0)
            {
                gap = new byte[rb];
                for (int i = 0; i < rb; i += 4) { gap[i] = 20; gap[i + 1] = 18; gap[i + 2] = 18; gap[i + 3] = 255; }
            }
            Parallel.For(0, H, y =>
            {
                IntPtr r = Row(dst, stride, y);
                if (gap != null) Marshal.Copy(gap, 0, r, rb);
                int b2 = y - by, t2 = y - ty;
                if (b2 >= 0 && b2 < H) CopySeg(bottom, b2, bx, r);
                if (t2 >= 0 && t2 < H) CopySeg(top, t2, tx, r);
            });
        }

        // 그림의 y 줄을 off 만큼 옆으로 옮겨서 화면 줄에 복사 (화면 밖은 버림)
        void CopySeg(byte[] img, int y, int off, IntPtr dstRow)
        {
            int x0 = Math.Max(0, off), x1 = Math.Min(W, off + W);
            if (x1 <= x0) return;
            Marshal.Copy(img, y * W * 4 + (x0 - off) * 4, new IntPtr(dstRow.ToInt64() + x0 * 4), (x1 - x0) * 4);
        }

        // 닦아내기: Dir 쪽으로 경계가 지나가며 새 사진 (대각선이면 비스듬한 경계). 경계는 1/16 폭만큼 부드럽게
        void Wipe(double e, IntPtr dst, int stride)
        {
            int[] ax, ay;
            int size = (int)Math.Ceiling(MoveAxes(out ax, out ay));
            int band = Math.Max(2, size / 16);
            int edge = (int)Math.Round(e * (size + band)) - band;
            int[] wt = new int[size + 2];   // 지나간 거리별 새 사진 비율 (0~256)
            for (int p = 0; p < wt.Length; p++)
            {
                int k = p - edge;
                wt[p] = k < 0 ? 256 : k >= band ? 0 : 256 - (int)Math.Round(256.0 * (k + 0.5) / band);
            }
            int rb = W * 4, last = wt.Length - 1;
            Parallel.For(0, H, () => new byte[rb], (y, s2, row) =>
            {
                int o = y * rb;
                int py = ay[y];
                for (int x = 0; x < W; x++)
                {
                    int q = ax[x] + py; if (q > last) q = last;
                    int a = wt[q], i = o + x * 4, j = x * 4;
                    row[j] = (byte)(f[i] + (((n[i] - f[i]) * a) >> 8));
                    row[j + 1] = (byte)(f[i + 1] + (((n[i + 1] - f[i + 1]) * a) >> 8));
                    row[j + 2] = (byte)(f[i + 2] + (((n[i + 2] - f[i + 2]) * a) >> 8));
                    row[j + 3] = 255;
                }
                Marshal.Copy(row, 0, Row(dst, stride, y), rb);
                return row;
            }, row => { });
        }

        // 흑백 그림 전환: 밝기가 진행도보다 낮은 곳은 새 사진, 경계는 부드럽게 + 옅은 빛
        void Luma(double e, IntPtr dst, int stride)
        {
            const double band = 0.09;
            double edge = e * (1 + band) - band;
            int[] wt = new int[256], hl = new int[256];
            for (int g = 0; g < 256; g++)
            {
                double k = g / 255.0 - edge;   // 음수 = 이미 바뀜
                wt[g] = k <= 0 ? 256 : k >= band ? 0 : (int)Math.Round(256 * (1 - k / band));
                hl[g] = k > 0 && k < band ? (int)(Math.Sin(Math.PI * k / band) * 38) : 0;
            }
            byte[] map = luma;
            int rb = W * 4;
            Parallel.For(0, H, () => new byte[rb], (y, s2, row) =>
            {
                int o = y * rb, mb = y * W;
                for (int x = 0; x < W; x++)
                {
                    int g = map[mb + x], a = wt[g], h = hl[g], i = o + x * 4, j = x * 4;
                    int b = f[i] + (((n[i] - f[i]) * a) >> 8) + h, gg = f[i + 1] + (((n[i + 1] - f[i + 1]) * a) >> 8) + h, r = f[i + 2] + (((n[i + 2] - f[i + 2]) * a) >> 8) + h;
                    row[j] = (byte)(b > 255 ? 255 : b); row[j + 1] = (byte)(gg > 255 ? 255 : gg); row[j + 2] = (byte)(r > 255 ? 255 : r); row[j + 3] = 255;
                }
                Marshal.Copy(row, 0, Row(dst, stride, y), rb);
                return row;
            }, row => { });
        }

        // 검게 넘기기: 앞 절반은 이전 사진이 어두워지고, 뒤 절반은 새 사진이 밝아짐
        void Black(double e, IntPtr dst, int stride)
        {
            byte[] src = e < 0.5 ? f : n;
            double k = e < 0.5 ? 1 - e * 2 : e * 2 - 1;
            k = k * k * (3 - 2 * k);   // 끝부분 부드럽게
            int m = (int)Math.Round(k * 256);
            int rb = W * 4;
            Parallel.For(0, H, () => new byte[rb], (y, s, row) =>
            {
                int o = y * rb;
                for (int i = 0; i < rb; i++) row[i] = (byte)((src[o + i] * m) >> 8);
                for (int i = 3; i < rb; i += 4) row[i] = 255;
                Marshal.Copy(row, 0, Row(dst, stride, y), rb);
                return row;
            }, row => { });
        }

        // 확대 페이드: 들어오기(Open) = 새 사진이 110% 크기에서 제자리로 줄어들며 나타남
        //             나가기(Close) = 이전 사진이 커지며(115%) 흐려지고 뒤에서 새 사진이 보임
        void Zoom(double e, IntPtr dst, int stride)
        {
            bool outward = Dir == "Close";
            byte[] zs = outward ? f : n, zb = outward ? n : f;   // 크기가 바뀌는 사진 / 바탕 사진
            double sc = outward ? 1.0 + 0.15 * e : 1.0 + 0.10 * (1 - e);
            double vis = outward ? 1 - Math.Min(1.0, e * 1.15) : Math.Min(1.0, e * 1.25);   // 크기가 바뀌는 사진이 보이는 정도
            int a = (int)Math.Round(vis * 256);
            double cx = W / 2.0, cy = H / 2.0;
            int[] x0 = new int[W], x1 = new int[W], fx = new int[W];
            for (int x = 0; x < W; x++)
            {
                double sx = cx + (x + 0.5 - cx) / sc - 0.5;
                if (sx < 0) sx = 0; if (sx > W - 1) sx = W - 1;
                int xi = (int)sx;
                x0[x] = xi * 4; x1[x] = Math.Min(W - 1, xi + 1) * 4; fx[x] = (int)((sx - xi) * 256);
            }
            int rb = W * 4;
            Parallel.For(0, H, () => new byte[rb], (y, s, row) =>
            {
                double sy = cy + (y + 0.5 - cy) / sc - 0.5;
                if (sy < 0) sy = 0; if (sy > H - 1) sy = H - 1;
                int yi = (int)sy, fy = (int)((sy - yi) * 256);
                int r0 = yi * rb, r1 = Math.Min(H - 1, yi + 1) * rb, o = y * rb;
                for (int x = 0; x < W; x++)
                {
                    int gx = fx[x], hx = 256 - gx, j = x * 4;
                    int p00 = r0 + x0[x], p01 = r0 + x1[x], p10 = r1 + x0[x], p11 = r1 + x1[x];
                    for (int c = 0; c < 3; c++)
                    {
                        int t0 = zs[p00 + c] * hx + zs[p01 + c] * gx;
                        int t1 = zs[p10 + c] * hx + zs[p11 + c] * gx;
                        int v = (t0 * (256 - fy) + t1 * fy) >> 16;
                        int old = zb[o + j + c];
                        row[j + c] = (byte)(old + (((v - old) * a) >> 8));
                    }
                    row[j + 3] = 255;
                }
                Marshal.Copy(row, 0, Row(dst, stride, y), rb);
                return row;
            }, row => { });
        }

        // ---- 모양으로 펼치기: 하트(분홍빛) / 별(금빛) / 동전(금색 테두리)
        // 오각별 꼭짓점 10개 (6.7.6: 부를 때마다 sin·cos 를 다시 하지 않게 한 번만 계산. 계산식은 그대로라 값도 같음)
        static readonly double[] StarX = StarPoints(true), StarY = StarPoints(false);

        static double[] StarPoints(bool xs)
        {
            double[] r = new double[10];
            for (int i = 0; i < 10; i++)
            {
                double ai = Math.PI / 2 + i * Math.PI / 5;
                double ri = (i % 2 == 0) ? 1 : 0.45;
                r[i] = xs ? ri * Math.Cos(ai) : ri * Math.Sin(ai);
            }
            return r;
        }

        static bool InStar(double x, double y)
        {
            // 꼭짓점이 위로 향한 오각별 (바깥 1, 안쪽 0.45)
            bool inside = false;
            for (int i = 0, j = 9; i < 10; j = i++)
            {
                double xi = StarX[i], yi = StarY[i], xj = StarX[j], yj = StarY[j];
                if (((yi > y) != (yj > y)) && (x < (xj - xi) * (y - yi) / (yj - yi) + xi)) inside = !inside;
            }
            return inside;
        }

        static bool InShape(string kind, double x, double y)
        {
            if (kind == "Coin") return x * x + y * y <= 1;
            if (kind == "Star") return InStar(x, y + 0.08);
            y += 0.12;   // 하트 무게중심을 살짝 아래로. 곡선 (x²+y²-1)³ - x²y³ = 0
            double q = x * x + y * y - 1;
            return q * q * q - x * x * y * y * y <= 0;
        }

        // 각도별로 모양 테두리까지 거리 (가운데에서 한 방향으로 나가며 처음 밖으로 나가는 곳)
        //  화면 크기와 상관없어서 모양마다 한 번만 만들어 두고 다시 씀 (6.7.6, 16KB)
        const int ShapeBins = 2048;
        static readonly Dictionary<string, double[]> edgeTables = new Dictionary<string, double[]>();

        static double[] EdgeTable(string kind)
        {
            lock (edgeTables)
            {
                double[] edgeR;
                if (edgeTables.TryGetValue(kind, out edgeR)) return edgeR;
                const int bins = ShapeBins;
                edgeR = new double[bins];
                for (int b = 0; b < bins; b++)
                {
                    double th = (b + 0.5) / bins * 2 * Math.PI - Math.PI;
                    double c = Math.Cos(th), sn = Math.Sin(th), lo = 0, hi = 2.5;
                    for (int it = 0; it < 40; it++)
                    {
                        double mid = (lo + hi) / 2;
                        if (InShape(kind, mid * c, mid * sn)) lo = mid; else hi = mid;
                    }
                    edgeR[b] = Math.Max(0.05, lo);
                }
                edgeTables[kind] = edgeR;
                return edgeR;
            }
        }

        void BuildShape(string kind)
        {
            const int bins = ShapeBins;
            double[] edgeR = EdgeTable(kind);
            double unit = Math.Min(W, H) / 2.0;
            Func<int, int, double> hr = (x, y) =>
            {
                double u = (x + 0.5 - W / 2.0) / unit, v = -(y + 0.5 - H / 2.0) / unit;
                int b = (int)((Math.Atan2(v, u) + Math.PI) / (2 * Math.PI) * bins);
                if (b >= bins) b = bins - 1;
                return Math.Sqrt(u * u + v * v) / edgeR[b];
            };
            // 가장 먼 곳은 화면 가장자리 어딘가 → 테두리만 훑어서 최댓값
            double max = 0;
            for (int x = 0; x < W; x++) { max = Math.Max(max, hr(x, 0)); max = Math.Max(max, hr(x, H - 1)); }
            for (int y = 0; y < H; y++) { max = Math.Max(max, hr(0, y)); max = Math.Max(max, hr(W - 1, y)); }
            shape = new ushort[W * H];
            double k = 60000.0 / Math.Max(1e-6, max);
            Parallel.For(0, H, y =>
            {
                for (int x = 0; x < W; x++) shape[y * W + x] = (ushort)Math.Min(60000, hr(x, y) * k);
            });
        }

        void Shape(double e, IntPtr dst, int stride)
        {
            // 오므리기(Close): 이전 사진이 모양 안에 남아 작아지며 사라짐 (펼치기를 거꾸로 돌리고 두 사진을 바꿔 그림)
            bool close = Dir == "Close";
            byte[] f = close ? this.n : this.f, n = close ? this.f : this.n;
            if (close) e = 1 - e;
            const int band = 2400;      // 부드러운 가장자리 폭 (60000 중)
            int edge = (int)Math.Round(e * (60000 + band)) - band;   // 이 안쪽은 새 사진
            int mid = edge + band / 2;
            // 테두리 모양: 빛(더하기) 또는 띠(덮기)
            bool glowRim = Effect == "Heart" || Effect == "Star";
            int rim = Effect == "Coin" ? 2600 : 4200;
            int cb, cg, cr;
            if (Effect == "Heart") { cr = 255; cg = 105; cb = 180; }
            else if (Effect == "Star") { cr = 255; cg = 215; cb = 90; }
            else { cr = 222; cg = 172; cb = 52; }   // 동전
            double env = Math.Min(1.0, Math.Min(e * 6, (1 - e) * 6));
            int glow = (int)Math.Round((glowRim ? Math.Sin(Math.PI * e) * 150 : 230) * (glowRim ? 1 : env));
            int rb = W * 4;
            Parallel.For(0, H, () => new byte[rb], (y, s, row) =>
            {
                int o = y * rb, hb = y * W;
                for (int x = 0; x < W; x++)
                {
                    int h = shape[hb + x], k = h - edge;
                    int a = k <= 0 ? 256 : k >= band ? 0 : 256 - k * 256 / band;
                    int i = o + x * 4, j = x * 4;
                    int b = f[i] + (((n[i] - f[i]) * a) >> 8);
                    int gr = f[i + 1] + (((n[i + 1] - f[i + 1]) * a) >> 8);
                    int r = f[i + 2] + (((n[i + 2] - f[i + 2]) * a) >> 8);
                    int dd = h - mid; if (dd < 0) dd = -dd;
                    int g = 0;
                    if (dd < rim) g = (rim - dd) * glow / rim;
                    if (g > 0)
                    {
                        if (glowRim)
                        {
                            b += (cb * g) >> 8; gr += (cg * g) >> 8; r += (cr * g) >> 8;
                        }
                        else
                        {
                            // 동전 테두리는 바깥쪽이 조금 더 어두운 금속 느낌
                            int shade = Effect == "Coin" ? 200 + (h > mid ? -50 : 40) : 256;
                            int tb = (cb * shade) >> 8, tg = (cg * shade) >> 8, tr = (cr * shade) >> 8;
                            b += ((tb - b) * g) >> 8; gr += ((tg - gr) * g) >> 8; r += ((tr - r) * g) >> 8;
                        }
                    }
                    row[j] = (byte)(b > 255 ? 255 : b < 0 ? 0 : b);
                    row[j + 1] = (byte)(gr > 255 ? 255 : gr < 0 ? 0 : gr);
                    row[j + 2] = (byte)(r > 255 ? 255 : r < 0 ? 0 : r);
                    row[j + 3] = 255;
                }
                Marshal.Copy(row, 0, Row(dst, stride, y), rb);
                return row;
            }, row => { });
        }

        // ---- 레트로 TV: 이전 화면이 가로줄로 확 줄었다가 점으로 꺼지고, 새 화면이 점→줄→전체로 켜짐
        void Tv(double e, IntPtr dst, int stride)
        {
            bool first = e < 0.5;
            double p = first ? e / 0.5 : 1 - (e - 0.5) / 0.5;   // 0 = 다 켜짐, 1 = 점
            byte[] src = first ? f : n;
            double vh = p < 0.7 ? 1 - Math.Pow(p / 0.7, 1.7) * 0.996 : 0.004;
            double hw = p < 0.7 ? 1 : 1 - Math.Pow((p - 0.7) / 0.3, 1.3) * 0.985;
            int h = Math.Max(2, (int)Math.Round(H * vh)), w = Math.Max(2, (int)Math.Round(W * hw));
            int top = (H - h) / 2, left = (W - w) / 2;
            int bright = (int)(Math.Min(1.0, p * 1.4) * 215);
            int[] xs = new int[w];
            for (int x = 0; x < w; x++) xs[x] = Math.Min(W - 1, (int)((x + 0.5) * W / w)) * 4;
            int rb = W * 4;
            Parallel.For(0, H, () => new byte[rb], (y, s, row) =>
            {
                Array.Clear(row, 0, rb);
                for (int i = 3; i < rb; i += 4) row[i] = 255;
                if (y >= top && y < top + h)
                {
                    int sy = Math.Min(H - 1, (int)((y - top + 0.5) * H / h)), so = sy * rb;
                    for (int x = 0; x < w; x++)
                    {
                        int i = so + xs[x], j = (left + x) * 4;
                        for (int c = 0; c < 3; c++)
                        {
                            int v = src[i + c];
                            row[j + c] = (byte)(v + (((255 - v) * bright) >> 8));
                        }
                    }
                }
                Marshal.Copy(row, 0, Row(dst, stride, y), rb);
                return row;
            }, row => { });
        }

        // ---- 글리치: 화면이 가로로 찢어지고 색이 어긋나다가 조각조각 새 사진으로
        void Glitch(double e, IntPtr dst, int stride)
        {
            double inten = Math.Sin(Math.PI * e);
            Random r = new Random(seed * 31 + (int)(e * 24));   // 1/24 마다 찢어지는 모양이 바뀜 (지지직)
            int[] bandDx = new int[H];
            bool[] bandNew = new bool[H];
            int y0 = 0;
            while (y0 < H)
            {
                int bh = Math.Max(2, (int)(H * (0.01 + r.NextDouble() * 0.11)));
                int dx = r.NextDouble() < 0.45 ? (int)((r.NextDouble() * 2 - 1) * inten * W * 0.07) : 0;
                bool useNew = e > 0.92 || (e > 0.08 && r.NextDouble() < (e - 0.08) / 0.84);
                for (int y = y0; y < Math.Min(H, y0 + bh); y++) { bandDx[y] = dx; bandNew[y] = useNew; }
                y0 += bh;
            }
            int shift = (int)(inten * W * 0.007);
            int dark = (int)(inten * 60);
            int rb = W * 4;
            Parallel.For(0, H, () => new byte[rb], (y, s, row) =>
            {
                byte[] src = bandNew[y] ? n : f;
                int so = y * rb, dx = bandDx[y];
                bool scan = (y & 3) == 0;
                for (int x = 0; x < W; x++)
                {
                    int sx = x - dx; if (sx < 0) sx = 0; if (sx >= W) sx = W - 1;
                    int xr = sx + shift; if (xr >= W) xr = W - 1;
                    int xb = sx - shift; if (xb < 0) xb = 0;
                    int j = x * 4;
                    int bb = src[so + xb * 4], gg = src[so + sx * 4 + 1], rr = src[so + xr * 4 + 2];
                    if (scan) { bb = bb * (256 - dark) >> 8; gg = gg * (256 - dark) >> 8; rr = rr * (256 - dark) >> 8; }
                    row[j] = (byte)bb; row[j + 1] = (byte)gg; row[j + 2] = (byte)rr; row[j + 3] = 255;
                }
                Marshal.Copy(row, 0, Row(dst, stride, y), rb);
                return row;
            }, row => { });
        }

        // ---- 모자이크: 이전 사진이 점점 큰 픽셀로 깨졌다가, 새 사진이 픽셀에서 선명해짐
        void Mosaic(double e, IntPtr dst, int stride)
        {
            double p = e < 0.5 ? e / 0.5 : (1 - e) / 0.5;   // 0 → 1 → 0
            int maxB = Math.Max(8, Math.Min(W, H) / 18);
            int bs = Math.Max(1, (int)Math.Round(1 + (maxB - 1) * p * p));
            int a = e <= 0.4 ? 0 : e >= 0.6 ? 256 : (int)((e - 0.4) / 0.2 * 256);   // 가장 깨졌을 때 바꿔치기
            int[] xs = new int[W];
            for (int x = 0; x < W; x++) xs[x] = Math.Min(W - 1, (x / bs) * bs + bs / 2) * 4;
            int rb = W * 4;
            Parallel.For(0, H, () => new byte[rb], (y, s, row) =>
            {
                int sy = Math.Min(H - 1, (y / bs) * bs + bs / 2), so = sy * rb;
                for (int x = 0; x < W; x++)
                {
                    int i = so + xs[x], j = x * 4;
                    row[j] = (byte)(f[i] + (((n[i] - f[i]) * a) >> 8));
                    row[j + 1] = (byte)(f[i + 1] + (((n[i + 1] - f[i + 1]) * a) >> 8));
                    row[j + 2] = (byte)(f[i + 2] + (((n[i + 2] - f[i + 2]) * a) >> 8));
                    row[j + 3] = 255;
                }
                Marshal.Copy(row, 0, Row(dst, stride, y), rb);
                return row;
            }, row => { });
        }

        // ---- 물결: 가운데서 물결이 퍼지며 그 뒤로 새 사진
        void BuildRipple()
        {
            maxDist = (int)Math.Ceiling(Math.Sqrt(W * W / 4.0 + H * H / 4.0)) + 1;
        }

        void BuildRippleMaps()
        {
            rdist = new ushort[W * H];
            rang = new byte[W * H];
            Parallel.For(0, H, y =>
            {
                double v = y + 0.5 - H / 2.0;
                for (int x = 0; x < W; x++)
                {
                    double u = x + 0.5 - W / 2.0;
                    rdist[y * W + x] = (ushort)Math.Min(65535, Math.Sqrt(u * u + v * v));
                    rang[y * W + x] = (byte)((int)((Math.Atan2(v, u) + Math.PI) / (2 * Math.PI) * 256) & 255);
                }
            });
        }

        void Ripple(double e, IntPtr dst, int stride)
        {
            double wave = maxDist * 0.14;
            double front = e * (maxDist + 2 * wave) - wave;
            bool gather = Dir == "Close";   // 모이기: 가장자리에서 가운데로 (바깥부터 새 사진)
            double amp = Math.Min(W, H) * 0.022 * Math.Sin(Math.PI * Math.Min(1.0, e * 1.15));
            int[] disp = new int[maxDist + 1], wt = new int[maxDist + 1], hl = new int[maxDist + 1];
            for (int d = 0; d <= maxDist; d++)
            {
                double k = gather ? (maxDist - d) - front : d - front;
                if (Math.Abs(k) < wave)
                {
                    double env = 1 - Math.Abs(k) / wave;
                    double sv = Math.Sin(k / wave * Math.PI * 3);
                    disp[d] = (int)(amp * sv * env * 256);
                    hl[d] = (int)(Math.Max(0, Math.Cos(k / wave * Math.PI * 3)) * env * 40 * Math.Min(1.0, amp / 4));
                }
                wt[d] = k < -wave * 0.35 ? 256 : k > wave * 0.35 ? 0 : (int)((wave * 0.35 - k) / (wave * 0.7) * 256);
            }
            int[] cs = new int[256], sn = new int[256];
            for (int a = 0; a < 256; a++)
            {
                double th = a / 256.0 * 2 * Math.PI - Math.PI;
                cs[a] = (int)(Math.Cos(th) * 256); sn[a] = (int)(Math.Sin(th) * 256);
            }
            int rb = W * 4;
            Parallel.For(0, H, () => new byte[rb], (y, s, row) =>
            {
                int pb = y * W;
                for (int x = 0; x < W; x++)
                {
                    int d = rdist[pb + x], an = rang[pb + x];
                    int dp = disp[d];
                    int sx = x, sy = y;
                    if (dp != 0)
                    {
                        sx = x + ((dp * cs[an]) >> 16); sy = y + ((dp * sn[an]) >> 16);
                        if (sx < 0) sx = 0; if (sx >= W) sx = W - 1;
                        if (sy < 0) sy = 0; if (sy >= H) sy = H - 1;
                    }
                    int i = (sy * W + sx) * 4, j = x * 4, a = wt[d], h = hl[d];
                    for (int c = 0; c < 3; c++)
                    {
                        int v = f[i + c] + (((n[i + c] - f[i + c]) * a) >> 8) + h;
                        row[j + c] = (byte)(v > 255 ? 255 : v);
                    }
                    row[j + 3] = 255;
                }
                Marshal.Copy(row, 0, Row(dst, stride, y), rb);
                return row;
            }, row => { });
        }

        // ---- 꽃잎·하트 날리기: 사진이 서서히 바뀌는 동안 꽃잎과 하트가 흩날림
        class Sprite { public int S; public byte[] A; }   // S x S 크기 투명도
        class Particle { public int Kind, Size, Rot0, Spin, R, G, B; public double X0, Y0, Vx, Vy, Sway, Freq, Phase, T0, Life; }

        const int Rots = 16;

        static Sprite MakeSprite(int kind, int S, double angle)
        {
            Sprite sp = new Sprite();
            sp.S = S;
            sp.A = new byte[S * S];
            double c = Math.Cos(angle), sn = Math.Sin(angle);
            for (int y = 0; y < S; y++)
                for (int x = 0; x < S; x++)
                {
                    // 작은 칸 4개 평균으로 가장자리 부드럽게
                    int hit = 0;
                    for (int k = 0; k < 4; k++)
                    {
                        double px = (x + 0.25 + (k & 1) * 0.5) / S * 2 - 1, py = (y + 0.25 + (k >> 1) * 0.5) / S * 2 - 1;
                        double u = px * c + py * sn, v = -px * sn + py * c;
                        bool inside;
                        if (kind == 1)
                        {
                            double hx = u * 1.25, hy = -v * 1.25 + 0.15, q = hx * hx + hy * hy - 1;   // 하트
                            inside = q * q * q - hx * hx * hy * hy * hy <= 0;
                        }
                        else
                        {
                            double ex = u / 0.55, ey = v / 0.9;   // 꽃잎: 길쭉한 타원, 끝이 살짝 갈라짐
                            inside = ex * ex + ey * ey <= 1 && !(v < -0.7 && Math.Abs(u) < 0.08 + (-0.7 - v) * 0.3);
                        }
                        if (inside) hit++;
                    }
                    sp.A[y * S + x] = (byte)(hit * 255 / 4);
                }
            return sp;
        }

        void BuildPetals(Random r)
        {
            int baseS = Math.Max(10, H / 16);
            int[] sizes = { (int)(baseS * 0.55), (int)(baseS * 0.8), baseS };
            sprites = new Sprite[2 * 3 * Rots];
            for (int kind = 0; kind < 2; kind++)
                for (int si = 0; si < 3; si++)
                    for (int ro = 0; ro < Rots; ro++)
                        sprites[(kind * 3 + si) * Rots + ro] = MakeSprite(kind, Math.Max(6, sizes[si]), ro * 2 * Math.PI / Rots);
            int count = 70;
            parts = new Particle[count];
            for (int i = 0; i < count; i++)
            {
                Particle p = new Particle();
                p.Kind = r.NextDouble() < 0.35 ? 1 : 0;
                p.Size = r.Next(3);
                p.Rot0 = r.Next(Rots);
                p.Spin = r.Next(-3, 4);
                if (p.Kind == 1) { p.R = 255; p.G = 90 + r.Next(60); p.B = 150 + r.Next(50); }
                else { p.R = 255; p.G = 190 + r.Next(40); p.B = 205 + r.Next(35); }
                p.X0 = -0.25 + r.NextDouble() * 1.1;
                p.Y0 = -0.15 - r.NextDouble() * 0.15;
                p.Vx = 0.25 + r.NextDouble() * 0.35;
                p.Vy = 1.15 + r.NextDouble() * 0.45;
                p.Sway = 0.015 + r.NextDouble() * 0.03;
                p.Freq = 1.5 + r.NextDouble() * 2.5;
                p.Phase = r.NextDouble() * Math.PI * 2;
                p.T0 = -0.35 + r.NextDouble() * 0.9;    // 언제 출발하는지 (진행도 기준)
                p.Life = 0.55 + r.NextDouble() * 0.25;   // 화면을 지나가는 데 걸리는 진행도
                parts[i] = p;
            }
        }

        void Petals(double e, IntPtr dst, int stride)
        {
            // 바탕: 앞뒤를 조금 남기고 가운데서 바뀌는 페이드
            double q = Math.Max(0, Math.Min(1, (e - 0.15) / 0.7));
            int a = (int)Math.Round(q * q * (3 - 2 * q) * 256);
            int rb = W * 4;
            byte[] buf = fb;
            Parallel.For(0, H, y =>
            {
                int o = y * rb;
                for (int i = o; i < o + rb; i++) { int x = f[i]; buf[i] = (byte)(x + (((n[i] - x) * a) >> 8)); }
            });
            double env = Math.Min(1.0, Math.Min(e * 8, (1 - e) * 8));   // 시작·끝에는 꽃잎이 서서히 나타나고 사라짐
            foreach (Particle p in parts)
            {
                double u = (e - p.T0) / p.Life;
                if (u < 0 || u > 1) continue;
                // 바람: → (기본) / ← (좌우를 뒤집음) / 바람 없이 (옆으로 가지 않고 화면 전체에 고루)
                double x0 = Dir == "Calm" ? (p.X0 + 0.25) / 1.1 * 1.1 - 0.05 : p.X0, vx = Dir == "Calm" ? 0 : p.Vx;
                double px = (x0 + vx * u + Math.Sin(p.Phase + u * p.Freq * Math.PI * 2) * p.Sway) * W;
                if (Dir == "Left") px = W - px;
                double py = (p.Y0 + p.Vy * u) * H;
                int ro = ((p.Rot0 + (int)(u * p.Spin * Rots)) % Rots + Rots) % Rots;
                Sprite sp = sprites[(p.Kind * 3 + p.Size) * Rots + ro];
                int alpha = (int)(env * 235);
                int sx0 = (int)px - sp.S / 2, sy0 = (int)py - sp.S / 2;
                for (int y = 0; y < sp.S; y++)
                {
                    int yy = sy0 + y;
                    if (yy < 0 || yy >= H) continue;
                    for (int x = 0; x < sp.S; x++)
                    {
                        int xx = sx0 + x;
                        if (xx < 0 || xx >= W) continue;
                        int m = sp.A[y * sp.S + x] * alpha >> 8;
                        if (m == 0) continue;
                        int i = (yy * W + xx) * 4;
                        buf[i] = (byte)(buf[i] + (((p.B - buf[i]) * m) >> 8));
                        buf[i + 1] = (byte)(buf[i + 1] + (((p.G - buf[i + 1]) * m) >> 8));
                        buf[i + 2] = (byte)(buf[i + 2] + (((p.R - buf[i + 2]) * m) >> 8));
                    }
                }
            }
            Parallel.For(0, H, y => { Marshal.Copy(buf, y * rb, Row(dst, stride, y), rb); });
        }

        // ---- 가챠: 화면이 어두워지며 가운데로 빛이 모이고, 빛줄기가 돌다가 번쩍! 새 사진
        //  등급(빛 색)은 무작위: 금색 70% / 보라 20% / 무지개 10%
        void BuildGacha(Random r)
        {
            int roll = r.Next(100);
            string grade = roll < 10 ? "무지개" : roll < 30 ? "보라" : "금색";
            Note = grade;
            for (int a = 0; a < 256; a++)
            {
                double cr, cg, cb;
                if (grade == "무지개")
                {
                    double hue = a / 256.0 * 6;
                    int hi = (int)hue % 6; double fr = hue - Math.Floor(hue);
                    double[] rgb = hi == 0 ? new[] { 1, fr, 0 } : hi == 1 ? new[] { 1 - fr, 1, 0 } : hi == 2 ? new[] { 0, 1, fr } :
                                   hi == 3 ? new[] { 0, 1 - fr, 1 } : hi == 4 ? new[] { fr, 0, 1 } : new[] { 1, 0, 1 - fr };
                    cr = 0.35 + 0.65 * rgb[0]; cg = 0.35 + 0.65 * rgb[1]; cb = 0.35 + 0.65 * rgb[2];
                }
                else if (grade == "보라") { cr = 0.78; cg = 0.55; cb = 1.0; }
                else { cr = 1.0; cg = 0.84; cb = 0.45; }
                col[a * 3] = (byte)(cb * 255); col[a * 3 + 1] = (byte)(cg * 255); col[a * 3 + 2] = (byte)(cr * 255);
            }
        }

        void BuildGachaMaps()
        {
            dist = new byte[W * H];
            ang = new byte[W * H];
            double maxD = Math.Sqrt(W * W / 4.0 + H * H / 4.0);
            Parallel.For(0, H, y =>
            {
                double v = y + 0.5 - H / 2.0;
                for (int x = 0; x < W; x++)
                {
                    double u = x + 0.5 - W / 2.0;
                    dist[y * W + x] = (byte)Math.Min(255, Math.Sqrt(u * u + v * v) / maxD * 255);
                    ang[y * W + x] = (byte)((int)((Math.Atan2(v, u) + Math.PI) / (2 * Math.PI) * 256) & 255);
                }
            });
        }

        void Gacha(double e, IntPtr dst, int stride)
        {
            bool first = e < 0.5;
            double p = first ? e / 0.5 : (e - 0.5) / 0.5;            // 각 절반 안에서 0~1
            double inten = first ? p * p : Math.Pow(1 - p, 1.5);     // 빛 세기
            double radius = first ? 0.10 + 0.30 * p : 0.40 + 0.80 * p; // 빛 덩어리 크기 (화면 대각선 반 기준)
            int dark = first ? 256 - (int)(150 * p) : 256;           // 앞 절반: 이전 사진을 어둡게
            double fl = 1 - Math.Abs(e - 0.5) / 0.09;                 // 가운데서 번쩍
            int flash = fl > 0 ? (int)(fl * fl * 256) : 0;
            int[] glowT = new int[256], rayT = new int[256];
            for (int d = 0; d < 256; d++)
            {
                double q = d / 255.0 / radius;
                glowT[d] = (int)(255 * inten * Math.Exp(-q * q));
            }
            double rot = e * Math.PI * 1.2;
            for (int a = 0; a < 256; a++)
            {
                double c = 0.5 + 0.5 * Math.Cos(a / 256.0 * 2 * Math.PI * 9 + rot);
                rayT[a] = (int)(255 * Math.Pow(c, 6));
            }
            byte[] src = first ? f : n;
            int rb = W * 4;
            Parallel.For(0, H, () => new byte[rb], (y, s, row) =>
            {
                int o = y * rb, pb = y * W;
                for (int x = 0; x < W; x++)
                {
                    int d = dist[pb + x], an = ang[pb + x];
                    int ray = (rayT[an] * (255 - d)) >> 8;                          // 빛줄기는 가운데서 멀수록 약하게
                    int L = (glowT[d] * (150 + (ray * 105 >> 8))) >> 8;             // 0~255
                    int i = o + x * 4, j = x * 4, ci = an * 3;
                    for (int c = 0; c < 3; c++)
                    {
                        int v = (src[i + c] * dark) >> 8;
                        v += ((255 - v) * flash) >> 8;
                        v += (col[ci + c] * L) >> 8;
                        row[j + c] = (byte)(v > 255 ? 255 : v);
                    }
                    row[j + 3] = 255;
                }
                Marshal.Copy(row, 0, Row(dst, stride, y), rb);
                return row;
            }, row => { });
        }
    }

    // ------------------------------------------------------------------
    // 칸마다 따로 하는 전환: 칸마다 Compositor 하나를 두고, 화면 버퍼의 자기 자리에 그림
    //  동시에: 모든 칸이 같은 진행도 / 차례로: 칸마다 원래 길이, 다음 칸은 길이의 Stagger 만큼 뒤에 (진행도는 칸마다 부드럽게)
    // ------------------------------------------------------------------
    public class TileSet
    {
        readonly Compositor[] comps;
        readonly Rectangle[] rects;
        readonly byte[][] froms, tos;   // 칸마다 잘라 둔 이전·새 그림 (Compositor 가 같은 배열을 봄)
        readonly double[] last;
        readonly bool cascade;
        readonly int fullW;   // 자르기 전 그림의 폭 (칸 조각을 나중에 만들 때)
        public string Note = "";
        public readonly string[] Effects, Dirs;   // 실제로 쓴 효과·방향 (무작위를 풀어 놓은 것)

        public TileSet(byte[] from, byte[] to, int w, int h, FxTiles t) : this(from, to, w, h, t, false) { }

        // lazy = 그래픽카드로 그릴 것 같을 때 (6.7.8): 칸 조각(화면 두 장만큼)을 만들지 않음.
        //  그래픽카드는 화면 전체 그림만 올려 쓰므로 조각이 필요 없음. CPU 로 그리게 되면 그때 EnsureCrops 로 만듦.
        //  만들 때 그림을 읽는 효과(가루로 흩어지기: 칸 색 뽑기)만 잠깐 조각을 만들어 쓰고 버림
        public TileSet(byte[] from, byte[] to, int w, int h, FxTiles t, bool lazy)
        {
            fullW = w;
            int n = t.Rects.Length;
            comps = new Compositor[n];
            rects = new Rectangle[n];
            froms = new byte[n][];
            tos = new byte[n][];
            last = new double[n];
            Effects = new string[n];
            Dirs = new string[n];
            cascade = t.Cascade;
            List<string> notes = new List<string>();
            for (int i = 0; i < n; i++)
            {
                Rectangle r = Rectangle.Intersect(t.Rects[i], new Rectangle(0, 0, w, h));
                if (r.Width < 2 || r.Height < 2) r = new Rectangle(0, 0, 2, 2);
                rects[i] = r;
                string fx, dir;
                TransitionFx.Resolve(t.Effects[i], t.Dirs[i], r.Height > r.Width, out fx, out dir);
                Effects[i] = fx;
                Dirs[i] = dir;
                bool crop = !lazy || Compositor.BuildReadsPixels(fx);
                froms[i] = crop ? Crop(from, w, r) : null;
                tos[i] = crop ? Crop(to, w, r) : null;
                comps[i] = new Compositor(froms[i], tos[i], r.Width, r.Height, fx, dir, TransitionFx.NextSeed());
                if (lazy && crop) { froms[i] = null; tos[i] = null; comps[i].DropPixels(); }   // 만들 때만 씀
                if (comps[i].Note.Length > 0) notes.Add(comps[i].Note);
                last[i] = -1;
            }
            Note = string.Join(",", notes.ToArray());
        }

        // 다음 장면에서 모든 칸을 다시 그림 (위에 얹은 꾸미기를 지우기 위해)
        public void InvalidateAll()
        {
            for (int i = 0; i < last.Length; i++) last[i] = -1;
        }

        // 움직이는 화면에서 바뀐 곳(changed, 화면 기준)을 칸 재료에 반영하고 그 칸은 다시 그리게 함
        public void Refresh(byte[] full, int w, bool to, List<Rectangle> changed)
        {
            for (int i = 0; i < comps.Length; i++)
            {
                Rectangle r = rects[i];
                byte[] d = to ? tos[i] : froms[i];
                if (d == null) continue;   // 조각을 아직 안 만듦 (만들 때 화면 전체에서 새로 자름)
                foreach (Rectangle c in changed)
                {
                    Rectangle x = Rectangle.Intersect(c, r);
                    if (x.Width <= 0 || x.Height <= 0) continue;
                    for (int y = 0; y < x.Height; y++)
                        Buffer.BlockCopy(full, ((x.Y + y) * w + x.X) * 4, d, ((x.Y + y - r.Y) * r.Width + (x.X - r.X)) * 4, x.Width * 4);
                    last[i] = -1;
                }
            }
        }

        static byte[] Crop(byte[] src, int w, Rectangle r)
        {
            byte[] d = new byte[r.Width * r.Height * 4];
            for (int y = 0; y < r.Height; y++)
                Buffer.BlockCopy(src, ((r.Y + y) * w + r.X) * 4, d, y * r.Width * 4, r.Width * 4);
            return d;
        }

        // 그래픽카드 전환용
        internal Compositor[] Comps { get { return comps; } }
        internal Rectangle[] Rects { get { return rects; } }
        internal void DropPixels()
        {
            for (int i = 0; i < comps.Length; i++) { froms[i] = null; tos[i] = null; comps[i].DropPixels(); }
        }

        // CPU 로 그리기 전에: 없는 칸 조각을 화면 전체 그림에서 잘라 만듦 (이미 있으면 그대로). 그림이 없으면 false
        internal bool EnsureCrops(byte[] from, byte[] to)
        {
            for (int i = 0; i < comps.Length; i++)
            {
                if (froms[i] != null && tos[i] != null) continue;
                if (from == null || to == null) return false;
                if (froms[i] == null) froms[i] = Crop(from, fullW, rects[i]);
                if (tos[i] == null) tos[i] = Crop(to, fullW, rects[i]);
                comps[i].SetPixels(froms[i], tos[i]);
                last[i] = -1;
            }
            return true;
        }

        // 칸 i 의 진행도 (Render 와 같은 계산)
        internal double Progress(int i, double x)
        {
            int n = comps.Length;
            double total = cascade ? 1 + (n - 1) * FxTiles.Stagger : 1;
            double p;
            if (!cascade) p = x;
            else
            {
                double local = x * total - i * FxTiles.Stagger;
                p = local <= 0 ? 0 : (local >= 1 ? 1 : 0.5 - 0.5 * Math.Cos(Math.PI * local));
            }
            return p < 0 ? 0 : p > 1 ? 1 : p;
        }

        // x: 동시에 = 이미 부드럽게 바꾼 진행도, 차례로 = 시간 그대로(0~1)
        public void Render(double x, IntPtr dst, int stride)
        {
            int n = comps.Length;
            double total = cascade ? 1 + (n - 1) * FxTiles.Stagger : 1;
            for (int i = 0; i < n; i++)
            {
                double p;
                if (!cascade) p = x;
                else
                {
                    double local = x * total - i * FxTiles.Stagger;
                    p = local <= 0 ? 0 : (local >= 1 ? 1 : 0.5 - 0.5 * Math.Cos(Math.PI * local));
                }
                if (p < 0) p = 0; if (p > 1) p = 1;
                if (p == last[i]) continue;   // 아직 시작 전이거나 이미 끝난 칸은 다시 그리지 않음
                last[i] = p;
                comps[i].Render(p, new IntPtr(dst.ToInt64() + (long)rects[i].Y * stride + (long)rects[i].X * 4), stride);
            }
        }
    }
}
