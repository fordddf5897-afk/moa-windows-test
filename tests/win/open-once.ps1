# Moa Launcher 열림 확인 (0.4.1): 단축키로 열 때 창이 한 번만 나타나는지.
# 창이 뜨는 동안 화면을 빠르게 찍어서(약 1초), 다 열린 모습과 얼마나 다른지 본다.
# 한 번 나타난 뒤 다시 사라졌다 나타나면(0.4.0까지의 문제) '다시 흐려짐'이 크게 나온다.
param(
    [Parameter(Mandatory)] [string] $Exe,
    [Parameter(Mandatory)] [string] $Out,
    [string] $Label = '새 exe',
    [string] $Name = '8-open',
    [switch] $InfoOnly
)
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force $Out | Out-Null
$Exe = (Resolve-Path $Exe).Path
Add-Type -AssemblyName System.Windows.Forms
# System.Drawing 을 안 쓰고 GDI 를 바로 부른다 (PowerShell 판마다 참조할 부품 이름이 달라서).
Add-Type @"
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Threading;
public static class Cap {
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr FindWindowW(string c, string t);
    [DllImport("user32.dll")] static extern IntPtr GetDC(IntPtr h);
    [DllImport("user32.dll")] static extern int ReleaseDC(IntPtr h, IntPtr dc);
    [DllImport("gdi32.dll")] static extern IntPtr CreateCompatibleDC(IntPtr dc);
    [DllImport("gdi32.dll")] static extern bool DeleteDC(IntPtr dc);
    [DllImport("gdi32.dll")] static extern IntPtr SelectObject(IntPtr dc, IntPtr o);
    [DllImport("gdi32.dll")] static extern bool DeleteObject(IntPtr o);
    [DllImport("gdi32.dll")] static extern bool BitBlt(IntPtr d, int x, int y, int w, int h, IntPtr s, int sx, int sy, int rop);
    [DllImport("gdi32.dll")] static extern IntPtr CreateDIBSection(IntPtr dc, ref BMI bi, uint use, out IntPtr bits, IntPtr sec, uint off);
    [StructLayout(LayoutKind.Sequential)] struct BMI {
        public int Size, Width, Height; public short Planes, BitCount;
        public int Compression, SizeImage, XPels, YPels, ClrUsed, ClrImportant, Color;
    }
    public struct RECT { public int L, T, R, B; }
    public static List<double> Ms = new List<double>();
    public static List<byte[]> Shots = new List<byte[]>();
    static Thread worker;
    public static void Start(int x, int y, int w, int h, int ms) {
        Ms.Clear(); Shots.Clear();
        worker = new Thread(() => Run(x, y, w, h, ms));
        worker.Start();
    }
    public static void Wait() { worker.Join(); }
    static void Run(int x, int y, int w, int h, int ms) {
        IntPtr screen = GetDC(IntPtr.Zero), dc = CreateCompatibleDC(screen), bits;
        var bi = new BMI { Size = 40, Width = w, Height = -h, Planes = 1, BitCount = 32 };
        IntPtr bmp = CreateDIBSection(dc, ref bi, 0, out bits, IntPtr.Zero, 0), old = SelectObject(dc, bmp);
        var sw = Stopwatch.StartNew();
        while (sw.ElapsedMilliseconds < ms) {
            double t = sw.Elapsed.TotalMilliseconds;
            BitBlt(dc, 0, 0, w, h, screen, x, y, 0x40CC0020); // SRCCOPY | CAPTUREBLT
            var buf = new byte[w * h * 4];
            Marshal.Copy(bits, buf, 0, buf.Length);
            Ms.Add(t); Shots.Add(buf);
            Thread.Sleep(5);
        }
        SelectObject(dc, old); DeleteObject(bmp); DeleteDC(dc); ReleaseDC(IntPtr.Zero, screen);
    }
    public static double Diff(int i, int j) {
        byte[] a = Shots[i], b = Shots[j]; long s = 0; long n = 0;
        for (int k = 0; k + 3 < a.Length; k += 4) { s += Math.Abs(a[k]-b[k]) + Math.Abs(a[k+1]-b[k+1]) + Math.Abs(a[k+2]-b[k+2]); n += 3; }
        return n == 0 ? 0 : (double)s / n;
    }
}
"@
[Cap]::SetProcessDPIAware() | Out-Null
function MainWindow { [Cap]::FindWindowW([NullString]::Value, 'Moa Launcher') }
function Visible { $h = MainWindow; $h -ne [IntPtr]::Zero -and [Cap]::IsWindowVisible($h) }
function WaitFor([scriptblock]$cond, [double]$seconds) {
    $sw = [Diagnostics.Stopwatch]::StartNew()
    while ($sw.Elapsed.TotalSeconds -lt $seconds) { if (& $cond) { return $true }; Start-Sleep -Milliseconds 100 }
    return $false
}
Get-Process -Name 'moa-launcher', 'moa-old' -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Milliseconds 500
$p = Start-Process $Exe -PassThru
$ok = WaitFor { Visible } 30
Start-Sleep -Seconds 6
$h = MainWindow
$r = New-Object Cap+RECT
[Cap]::GetWindowRect($h, [ref]$r) | Out-Null
# 찾기 칸(깜박이는 커서)을 뺀 가운데 부분
$x = $r.L + 30; $y = $r.T + 100
$w = [Math]::Max(50, [Math]::Min(420, $r.R - $r.L - 60)); $ht = [Math]::Max(50, [Math]::Min(300, $r.B - $r.T - 180))
$lines = @(); $worst = 0.0; $rounds = 0
foreach ($round in 1..3) {
    [Cap]::SetForegroundWindow((MainWindow)) | Out-Null
    Start-Sleep -Milliseconds 300
    if (Visible) { [System.Windows.Forms.SendKeys]::SendWait('% ') }
    WaitFor { -not (Visible) } 5 | Out-Null
    Start-Sleep -Milliseconds 700
    [Cap]::Start($x, $y, $w, $ht, 1300)   # 누르기 전부터 찍기 시작
    Start-Sleep -Milliseconds 60
    [System.Windows.Forms.SendKeys]::SendWait('% ')
    [Cap]::Wait()
    $n = [Cap]::Shots.Count
    if ($n -lt 5 -or -not (Visible)) { continue }
    $end = $n - 1
    $d = 0..$end | ForEach-Object { [Cap]::Diff($_, $end) }
    $peak = ($d | Measure-Object -Maximum).Maximum
    # 처음으로 거의 다 열린 모습이 된 때
    $first = -1
    for ($i = 0; $i -le $end; $i++) { if ($d[$i] -lt 4) { $first = $i; break } }
    $again = 0.0; $at = 0
    for ($i = $first + 1; $i -le $end; $i++) { if ($d[$i] -gt $again) { $again = $d[$i]; $at = [Cap]::Ms[$i] } }
    $rounds++
    if ($again -gt $worst) { $worst = $again }
    $lines += "| $Label · $round 번째 | 사진 $n 장 · 다 열린 때 $([Math]::Round([Cap]::Ms[$first]))ms · 그 뒤 다시 달라진 정도 $([Math]::Round($again, 1)) ($([Math]::Round($at))ms) · 처음 차이 $([Math]::Round($peak, 1)) |"
}
Get-Process -Name 'moa-launcher', 'moa-old' -ErrorAction SilentlyContinue | Stop-Process -Force
$good = $ok -and $rounds -ge 2 -and $worst -lt 6
$mark = if ($good) { '✅ 한 번만 나타남' } elseif ($InfoOnly) { 'ℹ️ 다시 나타남(예전 문제)' } else { '❌ 다시 나타나거나 재지 못함' }
$md = @("## 8. 단축키로 열 때 한 번만 나타나는지 — $Label", '', '| 확인 | 본 것 |', '| --- | --- |') + $lines + @("| 결과 | $mark (가장 크게 다시 달라진 정도 $([Math]::Round($worst, 1)), 기준 6) |", '')
Set-Content -Path (Join-Path $Out "$Name.md") -Value ($md -join "`n") -Encoding utf8
$md | Write-Host
if (-not $good -and -not $InfoOnly) { exit 1 }
exit 0
