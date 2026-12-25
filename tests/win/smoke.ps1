# Moa Launcher 켜 보기 (GitHub '윈도우 시험'에서 pwsh 로 돎).
# 진짜 exe 를 켜서: 창이 뜨는지, 목록·아이콘이 만들어지는지, 숨은 프로그램(PowerShell·cmd)을
# 안 켜는지, 검색 입력, 단축키(Alt+Space)로 숨기기·보이기, 두 번째로 켜면 하나만 남는지 본다.
# 결과는 $Out\6-smoke.md 와 화면 사진(smoke-*.png).
param(
    [Parameter(Mandatory)] [string] $Exe,
    [Parameter(Mandatory)] [string] $Out
)
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force $Out | Out-Null
$Exe = (Resolve-Path $Exe).Path

Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class W {
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr FindWindowW(string c, string t);
    public struct RECT { public int L, T, R, B; }
}
"@
[W]::SetProcessDPIAware() | Out-Null

$rows = [System.Collections.Generic.List[string]]::new()
$fail = [System.Collections.Generic.List[string]]::new()
function Row([string]$what, [bool]$ok, [string]$detail) {
    $mark = if ($ok) { '✅' } else { '❌' }
    $rows.Add("| $what | $mark $($detail -replace '\|', '\|') |")
    if (-not $ok) { $fail.Add($what) }
}
function Info([string]$what, [string]$detail) { $rows.Add("| $what | $($detail -replace '\|', '\|') |") }

function Shot([string]$name) {
    $b = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.CopyFromScreen($b.Left, $b.Top, 0, 0, $bmp.Size)
    $bmp.Save((Join-Path $Out "smoke-$name.png"), [System.Drawing.Imaging.ImageFormat]::Png)
    $g.Dispose(); $bmp.Dispose()
}
# [NullString]::Value: PowerShell 은 $null 을 빈 글자 "" 로 넘겨서 FindWindow 가 못 찾는다.
function MainWindow { [W]::FindWindowW([NullString]::Value, 'Moa Launcher') }
function Visible { $h = MainWindow; $h -ne [IntPtr]::Zero -and [W]::IsWindowVisible($h) }
function WaitFor([scriptblock]$cond, [double]$seconds) {
    $sw = [Diagnostics.Stopwatch]::StartNew()
    while ($sw.Elapsed.TotalSeconds -lt $seconds) {
        if (& $cond) { return $sw.Elapsed.TotalSeconds }
        Start-Sleep -Milliseconds 200
    }
    return -1
}
function Moa { @(Get-Process -Name 'moa-launcher' -ErrorAction SilentlyContinue) }

$data = Join-Path $env:APPDATA 'com.moa.launcher'
$local = Join-Path $env:LOCALAPPDATA 'com.moa.launcher'
Remove-Item -Recurse -Force $data, $local -ErrorAction SilentlyContinue
# 앞 단계(win_check 실행 시험)가 켠 메모장이 사진에 섞이지 않게
Get-Process notepad -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue

$wv = (Get-ItemProperty 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}' -ErrorAction SilentlyContinue).pv
$screen = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
Info '시험기' "$([Environment]::OSVersion.VersionString) · 화면 $($screen.Width)x$($screen.Height) · WebView2 $wv"
Info 'exe 크기' ("{0:N0} 바이트 (사용자 PC 0.1.5 는 4,170,240 · 리눅스에서 만든 것)" -f (Get-Item $Exe).Length)

# 1) 켜기
$p = Start-Process $Exe -PassThru
$tWin = WaitFor { Visible } 30
Row '창이 뜸' ($tWin -ge 0) $(if ($tWin -ge 0) { "{0:N1}초" -f $tWin } else { '30초 안에 안 뜸' })
$tScan = WaitFor { Test-Path (Join-Path $local 'cache.json') } 60
$count = 0
if ($tScan -ge 0) {
    Start-Sleep -Milliseconds 500
    $count = @(Get-Content (Join-Path $local 'cache.json') -Raw -Encoding utf8 | ConvertFrom-Json).Count
}
Row '프로그램 목록 저장 (cache.json)' ($tScan -ge 0 -and $count -gt 0) ("{0:N1}초 · {1}개" -f $tScan, $count)

# 아이콘이 다 만들어질 때까지 (개수가 3초 동안 그대로면 끝)
$icons = Join-Path $local 'icons'
$last = -1; $stable = 0; $sw = [Diagnostics.Stopwatch]::StartNew()
while ($sw.Elapsed.TotalSeconds -lt 90 -and $stable -lt 15) {
    $n = @(Get-ChildItem $icons -File -ErrorAction SilentlyContinue | Where-Object Extension -in '.png', '.jpg').Count
    if ($n -eq $last) { $stable++ } else { $stable = 0; $last = $n }
    Start-Sleep -Milliseconds 200
}
Info '아이콘 파일' ("{0}개 (약 {1:N0}초)" -f $last, ($sw.Elapsed.TotalSeconds - 3))
Start-Sleep -Seconds 1
Shot '1-start'

$h = MainWindow
$r = New-Object W+RECT
[W]::GetWindowRect($h, [ref]$r) | Out-Null
Info '창 위치·크기' ("({0},{1}) {2}x{3}" -f $r.L, $r.T, ($r.R - $r.L), ($r.B - $r.T))
Row '켜진 채로 있음' (-not $p.HasExited) $(if ($p.HasExited) { "꺼짐 (코드 $($p.ExitCode))" } else { "PID $($p.Id)" })

# 2) 숨은 프로그램 확인: 바로 아래 자식은 WebView2 뿐이어야 함
$kids = @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$($p.Id)")
$names = ($kids | ForEach-Object Name | Sort-Object -Unique) -join ', '
$bad = @($kids | Where-Object { $_.Name -match '^(powershell|pwsh|cmd|conhost|wscript|cscript)\.exe$' })
Row '숨은 프로그램 안 켬 (자식 프로세스)' ($bad.Count -eq 0) $(if ($names) { $names } else { '(없음)' })
# 0.2.0: 방주는 필요할 때만 켠다 — 모아를 켰다고 방주(python)가 저절로 켜지면 안 됨
$py = @($kids | Where-Object { $_.Name -match '^pythonw?\.exe$' })
Row '방주를 저절로 안 켬' ($py.Count -eq 0) $(if ($py.Count) { "python $($py.Count)개" } else { '안 켬' })
$p.Refresh()
$wvMem = ($kids | Where-Object Name -eq 'msedgewebview2.exe' | ForEach-Object {
        Get-CimInstance Win32_Process -Filter "ParentProcessId=$($_.ProcessId)" } |
    ForEach-Object { $_.WorkingSetSize } | Measure-Object -Sum).Sum
$wvMem += ($kids | ForEach-Object { $_.WorkingSetSize } | Measure-Object -Sum).Sum
Info '메모리' ("Moa {0:N0}MB + WebView2 {1:N0}MB" -f ($p.WorkingSet64 / 1MB), ($wvMem / 1MB))

# 3) 검색: 창에 'note' 입력
[W]::SetForegroundWindow($h) | Out-Null
Start-Sleep -Milliseconds 500
$front = ([W]::GetForegroundWindow() -eq $h)
[System.Windows.Forms.SendKeys]::SendWait('note')
Start-Sleep -Seconds 1.5
Shot '2-search'
Info "검색 'note' 입력" $(if ($front) { '창이 앞에 있음 → 사진 smoke-2-search' } else { '창을 앞으로 못 가져옴 (사진으로 확인)' })
[System.Windows.Forms.SendKeys]::SendWait('{BACKSPACE 4}')

# 4) Esc 로 닫기, 단축키 Alt+Space 로 열기·닫기·열기
[W]::SetForegroundWindow((MainWindow)) | Out-Null
Start-Sleep -Milliseconds 300
[System.Windows.Forms.SendKeys]::SendWait('{ESC}')
$t = WaitFor { -not (Visible) } 5
Row 'Esc 로 닫기' ($t -ge 0) $(if ($t -ge 0) { "{0:N1}초" -f $t } else { '5초 동안 그대로 보임' })
Shot '3-esc'
[System.Windows.Forms.SendKeys]::SendWait('% ')
$t = WaitFor { Visible } 5
$front = ([W]::GetForegroundWindow() -eq (MainWindow))
Row '단축키로 열기' ($t -ge 0) $(if ($t -ge 0) { "{0:N1}초 · 맨 앞: $front" -f $t } else { '5초 동안 안 보임' })
Start-Sleep -Milliseconds 500
[System.Windows.Forms.SendKeys]::SendWait('% ')
$t = WaitFor { -not (Visible) } 5
Row '단축키로 닫기 (앞에 있을 때)' ($t -ge 0) $(if ($t -ge 0) { "{0:N1}초" -f $t } else { '5초 동안 그대로 보임' })
[System.Windows.Forms.SendKeys]::SendWait('% ')
$t = WaitFor { Visible } 5
Row '단축키로 다시 열기' ($t -ge 0) $(if ($t -ge 0) { "{0:N1}초" -f $t } else { '5초 동안 안 보임' })

# 5) 두 번째로 켜기: 새로 뜨지 않고 하나만 남아야 함
$p2 = Start-Process $Exe -PassThru
$gone = $p2.WaitForExit(15000)
Start-Sleep -Seconds 1
$left = (Moa).Count
Row '두 번째로 켜면 하나만 남음' ($gone -and $left -eq 1) ("두 번째 것 {0} · 남은 Moa {1}개" -f $(if ($gone) { "바로 꺼짐" } else { "15초 지나도 안 꺼짐" }), $left)
Shot '4-end'

# 설정 파일
$settings = Join-Path $data 'settings.json'
if (Test-Path $settings) {
    $s = Get-Content $settings -Raw -Encoding utf8 | ConvertFrom-Json
    Info '설정 파일' "있음 · 단축키 $($s.hotkey) · 테마 $($s.theme)"
} else { Row '설정 파일' $false '없음' }
Row '켜 본 동안 안 꺼짐' (-not $p.HasExited) ''

# 정리
Moa | Stop-Process -Force -ErrorAction SilentlyContinue
Get-Process notepad -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue

$md = @("## 6. exe 켜 보기", '', '| 확인 | 결과 |', '| --- | --- |') + $rows +
    @('', '화면 사진: 묶음 파일 moa-check 의 smoke-1-start · smoke-2-search · smoke-3-esc · smoke-4-end.', '')
Set-Content -Path (Join-Path $Out '6-smoke.md') -Value ($md -join "`n") -Encoding utf8
if ($fail.Count -gt 0) {
    Write-Host "실패: $($fail -join ', ')"
    exit 1
}
