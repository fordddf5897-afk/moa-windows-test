// 6.9.9: 전환 효과 32가지 × 방향마다
//  ① 첫 장면 = 이전 화면, 마지막 장면 = 새 화면과 똑같은지 (CPU 와 그래픽카드 셰이더 둘 다)
//  ② 가는 동안 그래픽카드 셰이더가 CPU 와 같은 장면을 그리는지
// 셰이더(FxShaders.Body)는 C# 으로도 돌아가게 쓰여 있어서, 실행할 때 C# 코드로 만들어 컴파일해 돌림 (mcs 필요)
// 빌드: mcs -r:App.dll -r:System.Core FxSame.cs   실행: mono FxSame.exe [빠르게]
using System; using System.CodeDom.Compiler; using System.Collections; using System.Collections.Generic; using System.Reflection; using System.Runtime.InteropServices; using System.Text; using System.Threading.Tasks; using WallpaperChanger;

public abstract class Fx0   // 셰이더가 쓰는 자료 (셰이더 레지스터 자리)
{
    public byte[] PxF, PxT; public int SW, SH;                 // BGRA 화면 그림
    public int MAW, MAH, MAF, MBW, MBH, MBF; public byte[] MA, MB; public float[] DynA;
    public float[] cA, cB, cC, cD; public int OrgX, OrgY, W, H;
    public abstract void Load();
    public abstract void Call(string fn, float x, float y, float[] o);
    public abstract void Pt(int kind, float x, float y, float[] i, int at, float[] o);
}

static class FxSame
{
    static int fails;
    static void Check(string n, bool ok) { if (!ok) { Console.WriteLine("  실패 " + n); fails++; } }

    const string Types = @"
public struct float2 { public float x, y; public float2(float a, float b) { x = a; y = b; }
 public static float2 operator +(float2 a, float2 b) { return new float2(a.x + b.x, a.y + b.y); } public static float2 operator -(float2 a, float2 b) { return new float2(a.x - b.x, a.y - b.y); }
 public static float2 operator -(float2 a, float b) { return new float2(a.x - b, a.y - b); } }
public struct float3 { public float x, y, z; public float3(float a, float b, float c) { x = a; y = b; z = c; }
 public static float3 operator +(float3 a, float3 b) { return new float3(a.x + b.x, a.y + b.y, a.z + b.z); } public static float3 operator -(float3 a, float3 b) { return new float3(a.x - b.x, a.y - b.y, a.z - b.z); }
 public static float3 operator +(float3 a, float b) { return new float3(a.x + b, a.y + b, a.z + b); } public static float3 operator -(float a, float3 b) { return new float3(a - b.x, a - b.y, a - b.z); }
 public static float3 operator *(float3 a, float b) { return new float3(a.x * b, a.y * b, a.z * b); } public static float3 operator /(float3 a, float b) { return new float3(a.x / b, a.y / b, a.z / b); } }
public struct float4 { public float x, y, z, w; public float4(float a, float b, float c, float d) { x = a; y = b; z = c; w = d; } }
public class FxRun : Fx0 {
 float2 Size; float4 A, B, C, D;
 static float2 F2(float a, float b) { return new float2(a, b); } static float3 F3(float a, float b, float c) { return new float3(a, b, c); } static float4 F4(float a, float b, float c, float d) { return new float4(a, b, c, d); }
 static float floor(float a) { return (float)Math.Floor(a); } static float3 floor(float3 a) { return F3(floor(a.x), floor(a.y), floor(a.z)); }
 static float trunc(float a) { return (float)Math.Truncate(a); } static float round(float a) { return (float)Math.Round(a); } static float abs(float a) { return Math.Abs(a); }
 static float min(float a, float b) { return a < b ? a : b; } static float max(float a, float b) { return a > b ? a : b; }
 static float3 min(float3 a, float b) { return F3(min(a.x, b), min(a.y, b), min(a.z, b)); }
 static float clamp(float a, float l, float h) { return a < l ? l : a > h ? h : a; } static float3 clamp(float3 a, float l, float h) { return F3(clamp(a.x, l, h), clamp(a.y, l, h), clamp(a.z, l, h)); }
 static float2 clamp(float2 a, float2 l, float2 h) { return F2(clamp(a.x, l.x, h.x), clamp(a.y, l.y, h.y)); }
 static float sin(float a) { return (float)Math.Sin(a); } static float cos(float a) { return (float)Math.Cos(a); } static float exp(float a) { return (float)Math.Exp(a); } static float sqrt(float a) { return (float)Math.Sqrt(a); }
 static float pow(float a, float b) { return (float)Math.Pow(a, b); } static float atan2(float a, float b) { return (float)Math.Atan2(a, b); } static float imod(float a, float b) { return a - b * floor(a / b); }
 float3 Tex(byte[] t, float2 p) { int x = OrgX + (int)clamp(floor(p.x), 0, W - 1), y = OrgY + (int)clamp(floor(p.y), 0, H - 1), i = (y * SW + x) * 4; return F3(t[i + 2], t[i + 1], t[i]); }
 float3 Lin(byte[] t, float2 s) { float x = clamp(OrgX + s.x, 0, SW - 1), y = clamp(OrgY + s.y, 0, SH - 1); int x0 = (int)x, y0 = (int)y, x1 = Math.Min(SW - 1, x0 + 1), y1 = Math.Min(SH - 1, y0 + 1); float fx = x - x0, fy = y - y0;
  float3 a = P(t, x0, y0) * (1 - fx) + P(t, x1, y0) * fx, b = P(t, x0, y1) * (1 - fx) + P(t, x1, y1) * fx; return a * (1 - fy) + b * fy; }
 float3 P(byte[] t, int x, int y) { int i = (y * SW + x) * 4; return F3(t[i + 2], t[i + 1], t[i]); }
 float3 From(float2 p) { return Tex(PxF, p); } float3 To(float2 p) { return Tex(PxT, p); } float3 FromLin(float2 s) { return Lin(PxF, s); } float3 ToLin(float2 s) { return Lin(PxT, s); }
 static float4 Map(byte[] d, int w, int h, int f, float2 p) { int x = (int)p.x, y = (int)p.y; if (x < 0 || y < 0 || x >= w || y >= h) return F4(0, 0, 0, 0); int i = y * w + x;
  return f == 0 ? F4(d[i] / 255f, 0, 0, 1) : f == 1 ? F4(BitConverter.ToUInt16(d, i * 2) / 65535f, 0, 0, 1) : f == 2 ? F4(BitConverter.ToSingle(d, i * 4), 0, 0, 1) : F4(d[i * 4 + 2] / 255f, d[i * 4 + 1] / 255f, d[i * 4] / 255f, d[i * 4 + 3] / 255f); }
 float MapA(float2 p) { return Map(MA, MAW, MAH, MAF, p).x; } float4 MapA4(float2 p) { return Map(MA, MAW, MAH, MAF, p); } float4 MapB4(float2 p) { return Map(MB, MBW, MBH, MBF, p); }
 float4 Dyn(float i) { int k = (int)i * 4; return F4(DynA[k], DynA[k + 1], DynA[k + 2], DynA[k + 3]); }
 static float4 V(float[] v, int i) { return F4(v[i], v[i + 1], v[i + 2], v[i + 3]); }
 public override void Load() { Size = F2(W, H); A = V(cA, 0); B = V(cB, 0); C = V(cC, 0); D = V(cD, 0); }
";

    static Fx0 Build()
    {
        string body = FxShaders.Body;
        StringBuilder call = new StringBuilder(" public override void Call(string fn, float x, float y, float[] o) { float2 p = F2(x, y); float3 c; switch (fn) {\n");
        foreach (System.Text.RegularExpressions.Match m in System.Text.RegularExpressions.Regex.Matches(body, @"float3 (Fx\w+)\(float2 p\)")) call.Append("  case \"" + m.Groups[1].Value + "\": c = " + m.Groups[1].Value + "(p); break;\n");
        call.Append("  default: throw new Exception(\"없는 셰이더: \" + fn); } o[0] = c.x; o[1] = c.y; o[2] = c.z; }\n public override void Pt(int kind, float x, float y, float[] i, int at, float[] o) { float2 p = F2(x, y); float4 a = V(i, at + 4), b = V(i, at + 8), c = V(i, at + 12), r; switch (kind) {\n");
        for (int k = 0; k < FxShaders.Particles.Length; k++) call.Append("  case " + k + ": r = " + FxShaders.Particles[k] + "(p, a, b, c); break;\n");
        call.Append("  default: throw new Exception(\"없는 입자\"); } o[0] = r.x; o[1] = r.y; o[2] = r.z; o[3] = r.w; }\n}");
        CompilerParameters cp = new CompilerParameters(new string[] { "System.dll", Assembly.GetExecutingAssembly().Location }); cp.GenerateInMemory = true; cp.CompilerOptions = "-optimize";
        CompilerResults cr = CodeDomProvider.CreateProvider("CSharp").CompileAssemblyFromSource(cp, "using System;" + Types + body + call);
        foreach (CompilerError e in cr.Errors) if (!e.IsWarning) throw new Exception("셰이더를 C# 으로 컴파일하지 못함: " + e);
        return (Fx0)Activator.CreateInstance(cr.CompiledAssembly.GetType("FxRun"));
    }

    const BindingFlags Any = BindingFlags.Instance | BindingFlags.NonPublic | BindingFlags.Public;
    static object G(object o, string f) { return o.GetType().GetField(f, Any).GetValue(o); }

    static byte Sat(float v) { v = v < 0 ? 0 : v > 255 ? 255 : v; return (byte)(v + 0.5f); }

    static byte[] Gpu(Fx0 r, Compositor c, byte[] f, byte[] n, int w, int h, double e)
    {
        object g = typeof(Compositor).GetMethod("Gpu", Any).Invoke(c, new object[] { e });
        r.PxF = f; r.PxT = n; r.SW = r.W = w; r.SH = r.H = h; r.OrgX = r.OrgY = 0;
        r.cA = (float[])G(g, "A"); r.cB = (float[])G(g, "B"); r.cC = (float[])G(g, "C"); r.cD = (float[])G(g, "D"); r.DynA = (float[])G(g, "Dyn");
        string ps = (string)G(g, "Ps"); r.Load();
        byte[] o = new byte[w * h * 4];
        Parallel.For(0, h, y => { float[] v = new float[4]; for (int x = 0; x < w; x++) { r.Call(ps, x, y, v); int i = (y * w + x) * 4; o[i] = Sat(v[2]); o[i + 1] = Sat(v[1]); o[i + 2] = Sat(v[0]); o[i + 3] = 255; } });
        List<float> il = (List<float>)G(g, "Inst"); List<int> kinds = (List<int>)G(g, "Kinds"); float[] inst = il.ToArray(); float[] q = new float[4];
        for (int k = 0; k < kinds.Count; k++)
        {
            int at = k * 16;
            for (int y = (int)inst[at + 1]; y < (int)inst[at + 3]; y++) for (int x = (int)inst[at]; x < (int)inst[at + 2]; x++)
                {
                    r.Pt(kinds[k], x, y, inst, at, q); if (q[3] <= 0) continue; int i = (y * w + x) * 4;
                    if (FxShaders.Additive(kinds[k])) { o[i] = Sat(o[i] + q[2]); o[i + 1] = Sat(o[i + 1] + q[1]); o[i + 2] = Sat(o[i + 2] + q[0]); }
                    else { float a = Math.Min(1, q[3]); o[i] = Sat(o[i] + (q[2] - o[i]) * a); o[i + 1] = Sat(o[i + 1] + (q[1] - o[i + 1]) * a); o[i + 2] = Sat(o[i + 2] + (q[0] - o[i + 2]) * a); }
                }
        }
        return o;
    }

    static void Maps(Fx0 r, Compositor c)
    {
        object a = typeof(Compositor).GetMethod("GpuMapA", Any).Invoke(c, null), b = typeof(Compositor).GetMethod("GpuMapB", Any).Invoke(c, null);
        if (a != null) { r.MAW = (int)G(a, "W"); r.MAH = (int)G(a, "H"); r.MAF = (int)G(a, "Format"); r.MA = (byte[])G(a, "Data"); }
        if (b != null) { r.MBW = (int)G(b, "W"); r.MBH = (int)G(b, "H"); r.MBF = (int)G(b, "Format"); r.MB = (byte[])G(b, "Data"); }
    }

    static byte[] Cpu(Compositor c, int w, int h, double e)
    {
        const int Guard = 256; byte[] o = new byte[w * h * 4 + Guard]; for (int i = w * h * 4; i < o.Length; i++) o[i] = 0xA5;
        GCHandle p = GCHandle.Alloc(o, GCHandleType.Pinned); try { c.Render(e, p.AddrOfPinnedObject(), w * 4); } finally { p.Free(); }
        for (int i = w * h * 4; i < o.Length; i++) if (o[i] != 0xA5) throw new Exception("그림 자리 밖에 썼음");
        return o;
    }

    // 다른 점(차이 3 이상)의 비율 %, 평균 차이
    static double Diff(byte[] a, byte[] b, int n, out double avg)
    {
        int bad = 0; long sum = 0;
        for (int p = 0; p < n; p++) { int i = p * 4; int d0 = Math.Abs(a[i] - b[i]), d1 = Math.Abs(a[i + 1] - b[i + 1]), d2 = Math.Abs(a[i + 2] - b[i + 2]); sum += d0 + d1 + d2; if (Math.Max(d0, Math.Max(d1, d2)) >= 3) bad++; }
        avg = sum / 3.0 / n; return 100.0 * bad / n;
    }

    // 사진처럼 부드러운 그림 (가장자리·밝기 변화가 있게)
    static byte[] Img(int w, int h, int s)
    {
        byte[] b = new byte[w * h * 4];
        for (int y = 0; y < h; y++) for (int x = 0; x < w; x++)
            {
                int i = (y * w + x) * 4; double u = x / 37.0 + s, v = y / 29.0 - s;
                bool box = ((x / 40 + y / 30 + s) % 5) == 0;
                b[i] = (byte)(127 + 90 * Math.Sin(u + s) * Math.Cos(v)); b[i + 1] = (byte)(box ? 230 : 120 + 80 * Math.Cos(u * 0.7 + v)); b[i + 2] = (byte)(127 + 100 * Math.Sin(v * 0.6 + s * 2)); b[i + 3] = 255;
            }
        return b;
    }

    static int Main(string[] args)
    {
        Console.OutputEncoding = new UTF8Encoding(false);
        bool quick = args.Length > 0;
        AppInfo.Dir = System.IO.Path.Combine(System.IO.Path.GetTempPath(), "fxsame-" + System.Diagnostics.Process.GetCurrentProcess().Id); System.IO.Directory.CreateDirectory(AppInfo.Dir);
        Fx0 run = Build();
        int[][] sizes = quick ? new int[][] { new int[] { 480, 270 } } : new int[][] { new int[] { 640, 360 }, new int[] { 240, 427 } };
        double[] mid = { 0.04, 0.17, 0.33, 0.49, 0.61, 0.78, 0.93 };
        int frames = 0;
        foreach (string fx in TransitionFx.Playable)
        {
            string[] dirs = TransitionFx.Choices(fx); if (dirs.Length == 0) dirs = new string[] { "" };
            double worst = 0, worstAvg = 0, end = 0; string at = "";
            foreach (string d in dirs) foreach (int[] z in sizes) for (int seed = 1; seed <= (fx == "Bill" || fx == "Shatter" ? 4 : 1); seed++)
                    {
                        int w = z[0], h = z[1], n = w * h; byte[] f = Img(w, h, 1), t = Img(w, h, 3);
                        Compositor c = new Compositor(f, t, w, h, fx, d, seed * 7919); Maps(run, c);
                        double avg; string where = TransitionFx.Name(fx) + " " + TransitionFx.Arrow(d) + " " + w + "x" + h + " #" + seed;
                        for (int side = 0; side < 2; side++)
                        {
                            byte[] want = side == 0 ? f : t; string s = side == 0 ? "첫 장면이 이전 화면과 " : "마지막 장면이 새 화면과 ";
                            double c1 = Diff(Cpu(c, w, h, side), want, n, out avg), g1 = Diff(Gpu(run, c, f, t, w, h, side), want, n, out avg); end = Math.Max(end, Math.Max(c1, g1));
                            Check(where + ": " + s + "다름 (CPU " + c1.ToString("0.00") + "%, 셰이더 " + g1.ToString("0.00") + "%)", c1 < 0.01 && g1 < 0.01); frames += 2;
                        }
                        foreach (double e in mid)
                        {
                            byte[] a = Cpu(c, w, h, e), b = Gpu(run, c, f, t, w, h, e); double p = Diff(a, b, n, out avg); frames += 2;
                            if (p > worst) { worst = p; at = where + " " + (e * 100).ToString("0") + "%"; } worstAvg = Math.Max(worstAvg, avg);
                            // 넘어도 되는 정도: 반올림 자리·입자 겹치는 순서 차이. 모양이나 방향이 다르면 훨씬 크게 나옴
                            Check(where + " " + (e * 100).ToString("0") + "%: CPU 와 셰이더 장면이 다름 (다른 점 " + p.ToString("0.0") + "%, 평균 차이 " + avg.ToString("0.00") + ")", avg < (fx == "Shatter" ? 6 : 2.5));   // 유리는 조각을 놓는 방법이 달라서(옮겨 찍기/거꾸로 찾기) 점 하나쯤 어긋남
                        }
                    }
            Console.WriteLine("  " + TransitionFx.Name(fx) + ": 시작·끝 다른 점 " + end.ToString("0.00") + "%, 가는 동안 CPU·셰이더 차이 평균 " + worstAvg.ToString("0.00") + " (다른 점 최대 " + worst.ToString("0.0") + "% " + at + ")");
        }
        try { System.IO.Directory.Delete(AppInfo.Dir, true); } catch (Exception) { }
        Console.WriteLine(fails == 0 ? "모두 통과 (장면 " + frames + "장)" : "실패 " + fails + "개");
        return fails == 0 ? 0 : 1;
    }
}
