namespace WallpaperChanger
{
    // ------------------------------------------------------------------
    // 그래픽카드 전환 효과 (6.7.0): 셰이더 소스
    //  Body 는 HLSL 이면서 시험할 때는 C# 으로도 돌아가게 쓴 공용 코드 (F2/F3/F4, 1.0f 처럼 f 붙인 숫자, 함수 이름 공통)
    //  색은 0~255 (CPU 효과 코드와 같은 단위), 좌표 p 는 칸 안의 정수 픽셀 (CPU 의 x, y)
    //  색 순서는 rgb (CPU 바이트는 B,G,R 순서라 옮길 때 상수를 뒤집어 씀)
    // ------------------------------------------------------------------
    public static class FxShaders
    {
        public const string Prelude = @"
#define F2 float2
#define F3 float3
#define F4 float4
Texture2D<float4> tFrom : register(t0);
Texture2D<float4> tTo : register(t1);
Texture2D<float4> tMapA : register(t2);
Texture2D<float4> tMapB : register(t3);
Texture2D<float4> tDyn : register(t4);
Buffer<float4> tInst : register(t5);
SamplerState sLin : register(s0);
cbuffer Fx : register(b0)
{
    float2 Org;      // 칸의 화면 그림 위 자리
    float2 Size;     // 칸 크기
    float2 Screen;   // 화면 그림 크기
    float2 RTOrg;    // 그리는 표면에서 칸의 왼쪽 위
    float4 A;
    float4 B;
    float4 C;
    float4 D;
    float4 Inst;     // x = 이번에 그리는 입자의 첫 번호
};
float3 From(float2 p) { float2 q = clamp(floor(p), 0, Size - 1) + Org; return tFrom.Load(int3((int)q.x, (int)q.y, 0)).rgb * 255.0f; }
float3 To(float2 p) { float2 q = clamp(floor(p), 0, Size - 1) + Org; return tTo.Load(int3((int)q.x, (int)q.y, 0)).rgb * 255.0f; }
float3 FromLin(float2 s) { return tFrom.SampleLevel(sLin, (Org + s + 0.5f) / Screen, 0).rgb * 255.0f; }
float3 ToLin(float2 s) { return tTo.SampleLevel(sLin, (Org + s + 0.5f) / Screen, 0).rgb * 255.0f; }
float MapA(float2 p) { return tMapA.Load(int3((int)p.x, (int)p.y, 0)).r; }
float4 MapA4(float2 p) { return tMapA.Load(int3((int)p.x, (int)p.y, 0)); }
float4 MapB4(float2 p) { return tMapB.Load(int3((int)p.x, (int)p.y, 0)); }
float4 Dyn(float i) { return tDyn.Load(int3((int)i, 0, 0)); }
float imod(float a, float b) { return a - b * floor(a / b); }
";

        // 공용 코드 (HLSL = C#)
        public const string Body = @"
float3 Src(float2 p, float useTo) { return useTo > 0.5f ? To(p) : From(p); }
float3 Mix(float2 p, float a) { float3 f = From(p); return f + (To(p) - f) * a; }
bool Inside(float2 q) { return q.x >= 0 && q.y >= 0 && q.x < Size.x && q.y < Size.y; }

// 움직이는 쪽으로 지나간 거리 (CPU MoveAxes: ax[x] + ay[y])
float AxisQ(float2 p, float sx, float sy, float sizeD)
{
    bool diag = sx != 0 && sy != 0;
    float xx = sx > 0 ? p.x : Size.x - 1 - p.x;
    float yy = sy > 0 ? p.y : Size.y - 1 - p.y;
    float ax = sx == 0 ? 0.0f : (diag ? floor(xx * sizeD / (2 * max(1.0f, Size.x - 1)) + 0.0005f) : xx);
    float ay = sy == 0 ? 0.0f : (diag ? floor(yy * sizeD / (2 * max(1.0f, Size.y - 1)) + 0.0005f) : yy);
    return ax + ay;
}

float Radius(float2 p) { float u = p.x + 0.5f - Size.x / 2; float v = p.y + 0.5f - Size.y / 2; return sqrt(u * u + v * v); }
float Angle01(float2 p) { float u = p.x + 0.5f - Size.x / 2; float v = p.y + 0.5f - Size.y / 2; return (atan2(v, u) + 3.14159265f) / (2 * 3.14159265f); }

// 페이드 (A.x = 새 사진 비율)
float3 FxFade(float2 p) { return Mix(p, A.x); }

// 페이드 + 어둡게 (별똥별 바탕). A.y = 어둡게 (0~255)
float3 FxFadeDark(float2 p) { float3 v = Mix(p, A.x); return v - floor(v * A.y / 256); }

// 새 사진만
float3 FxTo(float2 p) { return To(p); }

// 밀어내기·덮기·걷어내기. A = (아래 그림 x, y, 위 그림 x, y), B.x = 새 사진이 위, B.y = 대각선 틈
float3 FxShift(float2 p)
{
    float3 c = F3(18.0f, 18.0f, 20.0f);
    float2 qb = p - F2(A.x, A.y);
    if (Inside(qb)) c = B.x > 0.5f ? From(qb) : To(qb);
    float2 qt = p - F2(A.z, A.w);
    if (Inside(qt)) c = B.x > 0.5f ? To(qt) : From(qt);
    return c;
}

// 닦아내기. A = (sx, sy, sizeD, band), B = (edge, last)
float3 FxWipe(float2 p)
{
    float q = min(AxisQ(p, A.x, A.y, A.z), B.y);
    float k = q - B.x;
    float a = k < 0 ? 1.0f : (k >= A.w ? 0.0f : (256 - round(256 * (k + 0.5f) / A.w)) / 256);
    return Mix(p, a);
}

// 스캐너. A = (sx, sy, sizeD, glowW), B = (lineP, last)
float3 FxScanner(float2 p)
{
    float q = min(AxisQ(p, A.x, A.y, A.z), B.y);
    float k = q - B.x;
    float a = k < -1 ? 256.0f : (k > 1 ? 0.0f : floor((1 - k) / 2 * 256));
    float kg = k / A.w;
    float g = floor(exp(-kg * kg) * 230 + (abs(k) < 2 ? 25.0f : 0.0f));
    bool scan = k < 0 && k > -A.w * 5 && imod(q, 3.0f) == 0;
    float3 v = Mix(p, a / 256);
    if (scan) v = v - floor(v * 40 / 256);
    v = v + floor(F3(170.0f, 240.0f, 255.0f) * g / 256);
    return clamp(v, 0.0f, 255.0f);
}

// 검게 넘기기. A = (밝기 0~1, 새 사진)
float3 FxBlack(float2 p) { return Src(p, A.y) * A.x; }

// 확대 페이드. A = (배율, 보이는 정도, 크기가 바뀌는 것이 새 사진)
float3 FxZoom(float2 p)
{
    float cx = Size.x / 2;
    float cy = Size.y / 2;
    float sx = clamp(cx + (p.x + 0.5f - cx) / A.x - 0.5f, 0.0f, Size.x - 1);
    float sy = clamp(cy + (p.y + 0.5f - cy) / A.x - 0.5f, 0.0f, Size.y - 1);
    float3 v = A.z > 0.5f ? ToLin(F2(sx, sy)) : FromLin(F2(sx, sy));
    float3 old = A.z > 0.5f ? From(p) : To(p);
    return old + (v - old) * A.y;
}

// 하트·별·동전. 지도 = 모양 거리 (0~60000). A = (edge, mid, rim, glow), B = (빛 색 rgb, 빛 더하기), C = (오므리기, 동전)
float3 FxShape(float2 p)
{
    float h = round(MapA(p) * 65535);
    float k = h - A.x;
    float a = k <= 0 ? 1.0f : (k >= 2400 ? 0.0f : (256 - floor(k * 256 / 2400)) / 256);
    float3 f = C.x > 0.5f ? To(p) : From(p);
    float3 n = C.x > 0.5f ? From(p) : To(p);
    float3 v = f + (n - f) * a;
    float dd = abs(h - A.y);
    float g = dd < A.z ? floor((A.z - dd) * A.w / A.z) : 0.0f;
    if (g > 0)
    {
        if (B.w > 0.5f) v = v + floor(F3(B.x, B.y, B.z) * g / 256);
        else
        {
            float shade = C.y > 0.5f ? 200 + (h > A.y ? -50.0f : 40.0f) : 256.0f;
            float3 t = floor(F3(B.x, B.y, B.z) * shade / 256);
            v = v + (t - v) * g / 256;
        }
    }
    return clamp(v, 0.0f, 255.0f);
}

// 흑백 그림. 지도 = 밝기 (R8). A = (edge, band)
float3 FxLuma(float2 p)
{
    float g = round(MapA(p) * 255);
    float k = g / 255 - A.x;
    float a = k <= 0 ? 1.0f : (k >= A.y ? 0.0f : round(256 * (1 - k / A.y)) / 256);
    float hl = (k > 0 && k < A.y) ? floor(sin(3.14159265f * k / A.y) * 38) : 0.0f;
    return min(Mix(p, a) + hl, 255.0f);
}

// 레트로 TV. A = (top, left, h, w), B = (밝게, 새 사진)
float3 FxTv(float2 p)
{
    if (p.y < A.x || p.y >= A.x + A.z || p.x < A.y || p.x >= A.y + A.w) return F3(0.0f, 0.0f, 0.0f);
    float sy = min(Size.y - 1, floor((p.y - A.x + 0.5f) * Size.y / A.z));
    float sx = min(Size.x - 1, floor((p.x - A.y + 0.5f) * Size.x / A.w));
    float3 v = Src(F2(sx, sy), B.y);
    return v + floor((255 - v) * B.x / 256);
}

// 글리치. 줄마다 (밀림, 새 사진) = Dyn(y). A = (색 어긋남, 어둡게)
float3 FxGlitch(float2 p)
{
    float4 band = Dyn(p.y);
    float sx = clamp(p.x - band.x, 0.0f, Size.x - 1);
    float xr = min(sx + A.x, Size.x - 1);
    float xb = max(sx - A.x, 0.0f);
    float b = Src(F2(xb, p.y), band.y).z;
    float g = Src(F2(sx, p.y), band.y).y;
    float r = Src(F2(xr, p.y), band.y).x;
    float3 c = F3(r, g, b);
    if (imod(p.y, 4.0f) == 0) c = floor(c * (256 - A.y) / 256);
    return c;
}

// 모자이크. A = (블록 크기, 새 사진 비율)
float3 FxMosaic(float2 p)
{
    float bs = A.x;
    float sx = min(Size.x - 1, floor(p.x / bs) * bs + floor(bs / 2));
    float sy = min(Size.y - 1, floor(p.y / bs) * bs + floor(bs / 2));
    return Mix(F2(sx, sy), A.y);
}

// 물결. A = (front, wave, amp, maxDist), B.x = 모이기
float3 FxRipple(float2 p)
{
    float d = floor(min(65535.0f, Radius(p)));
    float an = imod(floor(Angle01(p) * 256), 256.0f);
    float k = B.x > 0.5f ? (A.w - d) - A.x : d - A.x;
    float dp = 0;
    float hl = 0;
    if (abs(k) < A.y)
    {
        float env = 1 - abs(k) / A.y;
        float sv = sin(k / A.y * 3.14159265f * 3);
        dp = trunc(A.z * sv * env * 256);
        hl = trunc(max(0.0f, cos(k / A.y * 3.14159265f * 3)) * env * 40 * min(1.0f, A.z / 4));
    }
    float wt = k < -A.y * 0.35f ? 256.0f : (k > A.y * 0.35f ? 0.0f : trunc((A.y * 0.35f - k) / (A.y * 0.7f) * 256));
    float2 s = p;
    if (dp != 0)
    {
        float th = an / 256 * 2 * 3.14159265f - 3.14159265f;
        float cs = trunc(cos(th) * 256);
        float sn = trunc(sin(th) * 256);
        s = clamp(F2(p.x + floor(dp * cs / 65536), p.y + floor(dp * sn / 65536)), F2(0.0f, 0.0f), Size - 1);
    }
    return min(Mix(s, wt / 256) + hl, 255.0f);
}

// 가챠. 지도 B = 각도별 빛 색 (256x1). A = (세기, 크기, 어둡게, 번쩍), B = (돌기, 새 사진, maxD)
float3 FxGacha(float2 p)
{
    float d = floor(min(255.0f, Radius(p) / B.z * 255));
    float an = imod(floor(Angle01(p) * 256), 256.0f);
    float q = d / 255 / A.y;
    float glowT = trunc(255 * A.x * exp(-q * q));
    float c = 0.5f + 0.5f * cos(an / 256 * 2 * 3.14159265f * 9 + B.x);
    float rayT = trunc(255 * pow(max(c, 0.0f), 6.0f));
    float ray = floor(rayT * (255 - d) / 256);
    float L = floor(glowT * (150 + floor(ray * 105 / 256)) / 256);
    float4 col = MapB4(F2(an, 0.0f));
    float3 s = floor(Src(p, B.y) * A.z / 256);
    s = s + floor((255 - s) * A.w / 256);
    s = s + floor(F3(col.x, col.y, col.z) * 255 * L / 256);
    return min(s, 255.0f);
}

float CurtShade(float u, float fold) { return trunc((0.58f + 0.30f * cos(u / fold * 2 * 3.14159265f) + 0.12f * cos(u / fold * 4.3f)) * 256); }

// 커튼 (좌우). A = (커튼 폭, 주름 간격, 가림막 높이, 그림자 폭), B = (닫힘, 새 사진, 금색 줄 시작)
float3 FxCurtain(float2 p)
{
    float cw = A.x;
    float u = -1;
    if (p.x < cw) u = cw - p.x;
    else if (p.x >= Size.x - cw) u = p.x - (Size.x - cw) + 1;
    if (p.y < A.z && B.x > 0.01f)
    {
        if (p.y >= B.z) return F3(215.0f, 170.0f, 40.0f);
        return F3(110.0f, 14.0f, 22.0f);
    }
    if (u >= 0)
    {
        float vy = 0.82f + 0.18f * (1 - p.y / Size.y);
        float sh = trunc(CurtShade(min(Size.x, u), A.y) * vy);
        float edge = u < 6 ? 150 + u * 17 : 256.0f;
        sh = floor(sh * edge / 256);
        return clamp(floor(F3(170.0f, 18.0f, 30.0f) * sh / 256), 0.0f, 255.0f);
    }
    float dl = cw > 0 ? p.x - cw : 1e9f;
    float dr = cw > 0 ? (Size.x - cw) - 1 - p.x : 1e9f;
    float dmin = min(dl, dr);
    float dark = dmin < A.w ? floor((A.w - dmin) * 110 / A.w) : 0.0f;
    float3 v = Src(p, B.y);
    return v - floor(v * dark / 256);
}

// 커튼 (위에서). A = (내려온 높이, 주름 간격, 술 높이, 그림자 높이), B.y = 새 사진
float3 FxCurtainTop(float2 p)
{
    if (p.y < A.x)
    {
        float fromBottom = A.x - 1 - p.y;
        if (fromBottom < A.z)
        {
            float lit = 170 + trunc(60 * sin((p.x / (A.y / 3)) * 3.14159265f));
            return clamp(floor(F3(225.0f, 170.0f, 40.0f) * lit / 256), 0.0f, 255.0f);
        }
        float vy = 0.82f + 0.18f * (1 - p.y / Size.y);
        float sh = trunc(CurtShade(p.x, A.y) * vy);
        return clamp(floor(F3(170.0f, 18.0f, 30.0f) * sh / 256), 0.0f, 255.0f);
    }
    float d = p.y - A.x;
    float dark = (A.x > 0 && d < A.w) ? floor((A.w - d) * 110 / A.w) : 0.0f;
    float3 v = Src(p, B.y);
    return v - floor(v * dark / 256);
}

// 카메라 셔터. A = (apo, 돌아간 각도, 한 날개 각도), B.y = 새 사진
float3 FxShutter(float2 p)
{
    float pd = floor(min(65535.0f, Radius(p)));
    float pa = imod(floor(Angle01(p) * 65536), 65536.0f);
    float bi = floor(pa / 16);
    float th = bi * 2 * 3.14159265f / 4096 + A.y;
    float m = th - A.z * trunc(th / A.z);
    if (m < 0) m += A.z;
    float rb2 = A.x / cos(m - A.z / 2);
    float blade = floor(th / A.z);
    float g = 38 + trunc(30 * m / A.z) + (imod(blade, 2.0f) != 0 ? 10.0f : 0.0f);
    float k = rb2 - pd;
    float a = k >= 1 ? 256.0f : (k <= -1 ? 0.0f : trunc((k + 1) / 2 * 256));
    float3 s = Src(p, B.y);
    float3 gg = F3(g + 4, g, g);
    return gg + floor((s - gg) * a / 256);
}

// 게임 화면 전환 (네모 소용돌이). 지도 = 칸 차례. A = (fill, 칸 수, 칸 크기, 앞 절반), B = (반시계, 새 사진, 가로 칸 수)
float3 FxSpiral(float2 p)
{
    float cell = A.z;
    float cy = floor(p.y / cell);
    float yIn = p.y - cy * cell;
    float cxi = floor(p.x / cell);
    float ord = round(MapA(F2(B.x > 0.5f ? B.z - 1 - cxi : cxi, cy)));
    float xIn = p.x - cxi * cell;
    float hc = floor(cell / 2);
    bool dark = false;
    if (A.w > 0.5f)
    {
        float part = A.x - ord;
        if (part >= 1) dark = true;
        else if (part <= 0) dark = false;
        else { float h2 = trunc(cell * part / 2); dark = abs(xIn - hc) <= h2 && abs(yIn - hc) <= h2; }
    }
    else
    {
        float part = A.x - (A.y - 1 - ord);
        if (part >= 1) dark = false;
        else if (part <= 0) dark = true;
        else { float h2 = trunc(cell * (1 - part) / 2); dark = abs(xIn - hc) <= h2 && abs(yIn - hc) <= h2; }
    }
    if (dark) return F3(4.0f, 4.0f, 8.0f);
    return Src(p, B.y);
}

// 소용돌이. A = (p, 배율, 어둡게, pmax), B = (시계 방향, 새 사진). 6.9.9: 각도를 칸으로 나누지 않고 자리를 바로 돌림 (CPU 와 같게)
float3 FxVortex(float2 p)
{
    float u = p.x + 0.5f - Size.x / 2;
    float v = p.y + 0.5f - Size.y / 2;
    float d = floor(min(65535.0f, Radius(p)));
    float q = 1 - min(A.w, d) / A.w;
    float a = A.x * A.x * 5 * 3.14159265f * q * q * (B.x > 0.5f ? -1.0f : 1.0f);
    float c = cos(a);
    float s = sin(a);
    float sx = floor(Size.x / 2 + (u * c - v * s) * A.y);
    float sy = floor(Size.y / 2 + (u * s + v * c) * A.y);
    if (sx < 0 || sy < 0 || sx >= Size.x || sy >= Size.y) return F3(8.0f, 2.0f, 6.0f);
    float k = 256 - floor(A.z * d / max(1.0f, A.w));
    return floor(Src(F2(sx, sy), B.y) * k / 256);
}

// 잉크 번짐. 지도 = 얼룩 (0~1). A = (front, band, rim)
float3 FxInk(float2 p)
{
    float d = MapA(p) - A.x;
    float a = d <= -A.y ? 256.0f : (d >= 0 ? 0.0f : trunc(-d / A.y * 256));
    float ink = (d >= 0 && d < A.z) ? trunc((1 - d / A.z) * 150) : ((d < 0 && d > -A.y) ? trunc((1 + d / A.y) * 150) : 0.0f);
    float3 v = Mix(p, a / 256);
    v = v + (F3(20.0f, 25.0f, 60.0f) - v) * ink / 256;
    return clamp(v, 0.0f, 255.0f);
}

// 불타는 종이. 지도 = 얼룩. A = (front, fire, ch)
float3 FxBurn(float2 p)
{
    float d = MapA(p) - A.x;
    if (d < -A.y) return To(p);
    if (d < 0)
    {
        float k = -d / A.y;
        float3 n = To(p);
        float3 c = F3(255.0f, 0.0f, 0.0f);
        if (k < 0.5f) { float q = k / 0.5f; c = F3(255.0f, trunc(235 - 130 * q), trunc(140 - 120 * q)); }
        else { float q = (k - 0.5f) / 0.5f; c = F3(trunc(255 + (n.x - 255) * q), trunc(105 + (n.y - 105) * q), trunc(20 + (n.z - 20) * q)); }
        return clamp(c, 0.0f, 255.0f);
    }
    float3 f = From(p);
    if (d < A.z)
    {
        float kk = trunc(d / A.z * 256);
        float3 b = F3(30.0f, 18.0f, 10.0f);
        return b + floor((f - b) * kk / 256);
    }
    return f;
}

// 파도 좌표 → 사진 자리
float2 WaveIdx(float u, float v)
{
    float uu = u + A.z;
    float vv = v + A.w;
    return F2(clamp(trunc(uu * A.x - vv * A.y), 0.0f, Size.x - 1), clamp(trunc(uu * A.y + vv * A.x), 0.0f, Size.y - 1));
}

// 파도. 지도 = 거품 (256x256), Dyn(v).x = 머리 자리. A = (dx, dy, minU, minV), B = (size, perp, band, push), C = (pushAmp, refr, crestW, waveT), D.x = drift
float3 FxWave(float2 p)
{
    float uf = p.x * A.x + p.y * A.y - A.z;
    float vf = -p.x * A.y + p.y * A.x - A.w;
    float u = clamp(trunc(uf), 0.0f, B.x - 1);
    float v = clamp(trunc(vf), 0.0f, B.y - 1);
    float d = Dyn(v).x - uf;
    if (d <= -B.w) return From(p);
    if (d >= B.z) return To(p);
    float fz = round(MapA(F2(imod(u + D.x, 256.0f), imod(floor(v / 2) + floor(D.x / 2), 256.0f))) * 255);
    float3 c = F3(0.0f, 0.0f, 0.0f);
    if (d < 0)
    {
        float k = 1 + d / B.w;
        k = k * k;
        float shade = 1 - 0.3f * k;
        c = From(WaveIdx(uf - k * C.x, vf)) * shade;
        if (fz > 165) { float a = (fz - 165) / 90.0f * k * 0.9f; c = c + (255 - c) * a; }
    }
    else
    {
        float w = d / B.z;
        float calm = 1 - w;
        float wt = C.w;
        float wob = sin(v * 0.045f + wt) * cos(u * 0.021f) + cos(v * 0.045f + wt) * sin(u * 0.021f)
                  + 0.6f * (sin(v * 0.11f - wt * 1.3f) * cos(-u * 0.034f) + cos(v * 0.11f - wt * 1.3f) * sin(-u * 0.034f));
        float2 si = WaveIdx(uf + wob * C.y * calm, vf + cos(u * 0.04f + wt) * C.y * 0.6f * calm);
        float mixNew = w < 0.1f ? 0.0f : (w > 0.4f ? 1.0f : (w - 0.1f) / 0.3f);
        mixNew = mixNew * mixNew * (3 - 2 * mixNew);
        float3 f = From(si);
        c = f + (To(si) - f) * mixNew;
        float face = w < 0.16f ? 1 - w / 0.16f : 0.0f;
        float tint = 0.55f * calm * calm;
        c = c + (F3(110 - 70 * face, 190 - 75 * face, 205 - 70 * face) - c) * tint;
        if (fz > 115) { float a = (fz - 115) / 140.0f * calm * calm * 0.95f; c = c + (255 - c) * a; }
    }
    float cr = d / C.z;
    if (cr > -3 && cr < 3)
    {
        float crest = exp(-cr * cr) * (0.45f + 0.55f * fz / 255);
        c = c + (F3(248.0f, 253.0f, 255.0f) - c) * crest;
    }
    return clamp(c, 0.0f, 255.0f);
}

// 가루: 바탕. 지도 = 칸마다 흩어지기 시작 (dCols x dRows). A = (e, 칸 크기)
float3 FxDust(float2 p)
{
    float st = MapA(F2(floor(p.x / A.y), floor(p.y / A.y)));
    return st > A.x ? From(p) : To(p);
}

// 유리 깨짐: 금 가는 중. 지도 = (조각 번호, 금). A = (impX, impY, reach², 지도 배율), B = (지도 가로, 세로)
float3 FxCrack(float2 p)
{
    float ly = min(B.y - 1, floor(p.y / A.w));
    float lx = min(B.x - 1, floor(p.x / A.w));
    bool crack = MapA4(F2(lx, ly)).y > 0.5f && (p.x - A.x) * (p.x - A.x) + (p.y - A.y) * (p.y - A.y) < A.z;
    float3 f = From(p);
    if (crack) return f + floor((255 - f) * 190 / 256);
    return f;
}

// ---------------- 입자 (한 개씩 사각형으로 그림). 돌려주는 값: (색 rgb 0~255, 덮는 정도 0~1). 0 이하면 안 그림
// 동그라미 (눈). q0 = (cx, cy, rad, alpha), q1 = 색
float4 PtDisc(float2 p, float4 q0, float4 q1, float4 q2)
{
    float d = sqrt((p.x - q0.x) * (p.x - q0.x) + (p.y - q0.y) * (p.y - q0.y));
    float w = q0.z + 0.5f - d;
    if (w <= 0) return F4(0.0f, 0.0f, 0.0f, 0.0f);
    w = min(w, 1.0f) * q0.w * (1 - 0.45f * d / max(1.0f, q0.z));
    return F4(q1.x, q1.y, q1.z, trunc(w * 256) / 256);
}

// 빛 (더하기). q0 = (cx, cy, rad, alpha), q1 = 색. 돌려주는 rgb 를 그대로 더함
float4 PtGlow(float2 p, float4 q0, float4 q1, float4 q2)
{
    float d2 = ((p.x - q0.x) * (p.x - q0.x) + (p.y - q0.y) * (p.y - q0.y)) / (q0.z * q0.z);
    if (d2 >= 4) return F4(0.0f, 0.0f, 0.0f, 0.0f);
    float w = 1 - d2 / 4;
    w = w * w * q0.w;
    return F4(trunc(q1.x * w), trunc(q1.y * w), trunc(q1.z * w), 1.0f);
}

// 돌아간 네모 (색종이). q0 = (cx, cy, w, h), q1 = (각도, alpha), q2 = 색
float4 PtRect(float2 p, float4 q0, float4 q1, float4 q2)
{
    float dx = p.x + 0.5f - q0.x;
    float dy = p.y + 0.5f - q0.y;
    float c = cos(q1.x);
    float s = sin(q1.x);
    float u = dx * c + dy * s;
    float v = -dx * s + dy * c;
    float eu = q0.z / 2 + 0.5f - abs(u);
    float ev = q0.w / 2 + 0.5f - abs(v);
    if (eu <= 0 || ev <= 0) return F4(0.0f, 0.0f, 0.0f, 0.0f);
    float k = min(1.0f, eu) * min(1.0f, ev) * q1.y;
    return F4(q2.x, q2.y, q2.z, trunc(k * 256) / 256);
}

// 그림 조각 (꽃잎·하트). 지도 B = 조각 모음 (R8). q0 = (왼쪽, 위, 크기, 모음 x), q1 = (모음 y, alpha 0~255), q2 = 색
float4 PtSprite(float2 p, float4 q0, float4 q1, float4 q2)
{
    float2 l = p - F2(q0.x, q0.y);
    float a = round(MapB4(F2(q0.w + l.x, q1.x + l.y)).x * 255);
    float m = floor(a * q1.y / 256);
    if (m <= 0) return F4(0.0f, 0.0f, 0.0f, 0.0f);
    return F4(q2.x, q2.y, q2.z, m / 256);
}

// 지폐. 지도 B = 지폐 그림 (두 장 위아래). q0 = (cx, cy, fw, h), q1 = (각도, 뒷면, 밝기, 진하기 0~256), q2 = (모음 y, texW, texH)
float4 PtNote(float2 p, float4 q0, float4 q1, float4 q2)
{
    float dx = p.x + 0.5f - q0.x;
    float dy = p.y + 0.5f - q0.y;
    float c = cos(q1.x);
    float s = sin(q1.x);
    float uu = dx * c + dy * s;
    float vv = -dx * s + dy * c;
    if (abs(uu) > q0.z / 2 || abs(vv) > q0.w / 2) return F4(0.0f, 0.0f, 0.0f, 0.0f);
    float tu = uu / q0.z + 0.5f;
    if (q1.y > 0.5f) tu = 1 - tu;
    float tx = min(q2.y - 1, trunc(tu * q2.y));
    float ty = min(q2.z - 1, trunc((vv / q0.w + 0.5f) * q2.z));
    float4 t = MapB4(F2(tx, ty + q2.x));
    float3 v = floor(F3(t.x, t.y, t.z) * 255 * q1.z / 256);
    return F4(v.x, v.y, v.z, q1.w / 256);
}

// 네모 가루. q0 = (x0, y0, size, m 0~256), q1 = 색
float4 PtSquare(float2 p, float4 q0, float4 q1, float4 q2)
{
    return F4(q1.x, q1.y, q1.z, q0.w / 256);
}

// 유리 조각 (떨어지는 자리에서 원래 자리를 거꾸로 찾음). 지도 A = (조각 번호, 금)
//  q0 = (Cx, Cy, sc, fade 0~256), q1 = (dx, dy, 번호, 지도 배율), q2 = 원래 자리 (xs, ys, xe, ye)
float4 PtShard(float2 p, float4 q0, float4 q1, float4 q2)
{
    float sx = floor(q0.x + (p.x + 0.5f - q1.x - q0.x) / q0.z);
    float sy = floor(q0.y + (p.y + 0.5f - q1.y - q0.y) / q0.z);
    if (sx < q2.x || sy < q2.y || sx >= q2.z || sy >= q2.w) return F4(0.0f, 0.0f, 0.0f, 0.0f);
    float4 m = MapA4(F2(floor(sx / q1.w), floor(sy / q1.w)));
    if (abs(round(m.x * 255) - q1.z) > 0.5f) return F4(0.0f, 0.0f, 0.0f, 0.0f);
    float3 f = From(F2(sx, sy));
    f = f + floor((255 - f) * (m.y > 0.5f ? 170.0f : 18.0f) / 256);
    return F4(f.x, f.y, f.z, q0.w / 256);
}
";

        // 입자 종류 (0~) → 함수 이름, 더하기인지
        public static readonly string[] Particles = { "PtDisc", "PtGlow", "PtRect", "PtSprite", "PtNote", "PtSquare", "PtShard" };
        public static bool Additive(int kind) { return kind == 1; }

        // 진입점들 (HLSL 전용)
        public const string Entries = @"
struct VFull { float4 pos : SV_Position; };
VFull VSFull(uint id : SV_VertexID)
{
    VFull o;
    float2 uv = float2((id << 1) & 2, id & 2);
    o.pos = float4(uv * float2(2, -2) + float2(-1, 1), 0, 1);
    return o;
}
float2 PixelOf(float4 pos) { return floor(pos.xy - RTOrg); }
float4 OutC(float3 c) { return float4(saturate(c / 255.0f), 1); }

struct VPt { float4 pos : SV_Position; nointerpolation float4 q0 : TEXCOORD0; nointerpolation float4 q1 : TEXCOORD1; nointerpolation float4 q2 : TEXCOORD2; };
VPt VSPt(uint id : SV_VertexID)
{
    uint i = (uint)Inst.x + id / 6;
    uint c = id % 6;
    float4 box = tInst.Load(i * 4);
    VPt o;
    o.q0 = tInst.Load(i * 4 + 1);
    o.q1 = tInst.Load(i * 4 + 2);
    o.q2 = tInst.Load(i * 4 + 3);
    float x = (c == 1 || c == 2 || c == 4) ? box.z : box.x;
    float y = (c == 2 || c == 4 || c == 5) ? box.w : box.y;
    o.pos = float4(x / Size.x * 2 - 1, 1 - y / Size.y * 2, 0, 1);
    return o;
}

// 칸 그림(GIF·영상 장면)을 화면 그림에: A = (Full.x, Full.y, 원래/화면 배율 x, y), B = (SrcRect.x, y, 1/SrcW, 1/SrcH)
float4 PSTile(float4 pos : SV_Position) : SV_Target
{
    float2 s = B.xy + (pos.xy - A.xy) * A.zw;
    return tFrom.SampleLevel(sLin, s * B.zw, 0);
}
// 작은 그림을 그대로 (글귀 조각): A.xy = 그림 왼쪽 위
float4 PSCopy(float4 pos : SV_Position) : SV_Target
{
    return tFrom.Load(int3((int)(pos.x - A.x), (int)(pos.y - A.y), 0));
}
";

        // HLSL 전체 소스: 효과 하나(또는 입자 하나)의 진입점만 붙임
        public static string Source(string entry)
        {
            string s = Prelude + Body + Entries;
            if (entry.StartsWith("Fx"))
                s += "\nfloat4 PS_" + entry + "(float4 pos : SV_Position) : SV_Target { return OutC(" + entry + "(PixelOf(pos))); }\n";
            else if (entry.StartsWith("Pt"))
                s += "\nfloat4 PS_" + entry + "(VPt v) : SV_Target { float4 r = " + entry + "(PixelOf(v.pos), v.q0, v.q1, v.q2); if (r.w <= 0) discard; " +
                     (entry == "PtGlow" ? "return float4(saturate(r.rgb / 255.0f), 0);" : "return float4(saturate(r.rgb / 255.0f), saturate(r.w));") + " }\n";
            return s;
        }
    }
}
