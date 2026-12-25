# Moa Launcher 표지 확인 (0.5.0): 방주가 받아 둔 표지 그림(%APPDATA%\Bangju\covers)이
# 진짜 exe 의 게임 탭 타일에 보이는지, 화살표 + Delete 로 확인 창이 뜨는지 본다.
# 0.12.0: 지어낸 플레이 기록과 분류(다 한 것)도 놓아 두고, 타일의 초록 표시와 [플레이 기록] 화면을 본다.
# 인터넷도 방주도 안 쓴다: 지어낸 게임 하나와 분홍색 그림을 미리 놓아 두고 켠다.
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
public static class V {
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr FindWindowW(string c, string t);
    public struct RECT { public int L, T, R, B; }
}
"@
[V]::SetProcessDPIAware() | Out-Null
function MainWindow { [V]::FindWindowW([NullString]::Value, 'Moa Launcher') }
function Visible { $h = MainWindow; $h -ne [IntPtr]::Zero -and [V]::IsWindowVisible($h) }

Get-Process -Name 'moa-launcher' -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Milliseconds 700
$data = Join-Path $env:APPDATA 'com.moa.launcher'
$covers = Join-Path $env:APPDATA 'Bangju\covers'
New-Item -ItemType Directory -Force $data, $covers | Out-Null
$game = Join-Path $env:TEMP 'moa-cover-game'
New-Item -ItemType Directory -Force $game | Out-Null
$gexe = Join-Path $game 'Game.exe'
Set-Content $gexe 'x'
$pic = Join-Path $covers 'moa-test.png'
$bmp = New-Object System.Drawing.Bitmap 400, 300
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.Clear([System.Drawing.Color]::FromArgb(255, 0, 255))
$g.Dispose(); $bmp.Save($pic, [System.Drawing.Imaging.ImageFormat]::Png); $bmp.Dispose()

$old = Get-Content (Join-Path $data 'data.json') -Raw -Encoding utf8 -ErrorAction SilentlyContinue
$d = if ($old) { $old | ConvertFrom-Json -AsHashtable } else { @{} }
$d['manualEntries'] = @(@{ id = 'covertest'; name = '표지 시험 게임'; source = 'manual'; kind = 'game'; target = $gexe; location = $gexe })
$utf8 = New-Object System.Text.UTF8Encoding $false
[IO.File]::WriteAllText((Join-Path $data 'data.json'), ($d | ConvertTo-Json -Depth 12), $utf8)
$row = @{
    path = $game; name = '표지 시험 게임'; folder = 'moa-cover-game'; engine = 'RPG Maker'; platform = ''; exe = $gexe; size = 1; files = 1
    last_save = $null; installer = ''; steam_appid = ''; steam_managed = $false; saves = @(); state = 'folder'; archive = $null
    running = $false; can_archive = $true; why = ''; can_unpack = $false; info_state = 'found'; code = ''
    info = @{ site = 'own'; site_name = '내 그림'; id = 'moa-test.png'; title = '지어낸 제목'; maker = '지어낸 곳'; genres = @('시험'); date = '2024-01-01'; age = ''; url = ''; sure = 'person'; cover = $pic }
}
$list = @{
    games = @($row); scanned = $null; roots = @(); archive_dir = ''; archive_free = -1; archive_level = 'normal'; seven_zip = $true; running_checked = $true
    info = @{ on = $false; adult = $false; cover = $true; found = 1; maybe = 0; pick = 0; none = 0; todo = 0 }
}
[IO.File]::WriteAllText((Join-Path $data 'bangju_games.json'), ($list | ConvertTo-Json -Depth 12), $utf8)

# 플레이 기록 (어제부터 사흘, 하루 한 시간 반) · 분류
$key = 'folder:' + $game.ToLower()
$plays = foreach ($i in 1..3) {
    $s = [DateTimeOffset]::Now.AddDays(-$i).ToUnixTimeMilliseconds()
    @{ game = $key; name = '표지 시험 게임'; folder = $game; app = 'covertest'; start = $s; end = $s + 5400000; secs = 5400 } | ConvertTo-Json -Compress
}
[IO.File]::WriteAllText((Join-Path $data 'playtime.jsonl'), (($plays -join "`n") + "`n"), $utf8)
[IO.File]::WriteAllText((Join-Path $data 'marks.json'), (@{ $key = @{ mark = 'done'; name = '표지 시험 게임'; at = 1 } } | ConvertTo-Json -Depth 4), $utf8)

$p = Start-Process $Exe -PassThru
$sw = [Diagnostics.Stopwatch]::StartNew()
while (-not (Visible) -and $sw.Elapsed.TotalSeconds -lt 30) { Start-Sleep -Milliseconds 200 }
Start-Sleep -Seconds 5
$h = MainWindow
[V]::SetForegroundWindow($h) | Out-Null
Start-Sleep -Milliseconds 500
[System.Windows.Forms.SendKeys]::SendWait('{TAB}')   # 홈 → 전체 → 게임
Start-Sleep -Milliseconds 300
[System.Windows.Forms.SendKeys]::SendWait('{TAB}')
Start-Sleep -Seconds 2

function Snap([string]$name) {
    $r = New-Object V+RECT
    [V]::GetWindowRect((MainWindow), [ref]$r) | Out-Null
    $b = New-Object System.Drawing.Bitmap ($r.R - $r.L), ($r.B - $r.T)
    $gr = [System.Drawing.Graphics]::FromImage($b)
    $gr.CopyFromScreen($r.L, $r.T, 0, 0, $b.Size)
    $gr.Dispose()
    $b.Save((Join-Path $Out "cover-$name.png"), [System.Drawing.Imaging.ImageFormat]::Png)
    $script:green = 0   # 분류 '다 한 것' (#2f9e5b)
    for ($yy = 0; $yy -lt $b.Height; $yy += 2) { for ($xx = 0; $xx -lt $b.Width; $xx += 2) {
            $c = $b.GetPixel($xx, $yy)
            if ([Math]::Abs($c.R - 47) -lt 8 -and [Math]::Abs($c.G - 158) -lt 8 -and [Math]::Abs($c.B - 91) -lt 8) { $script:green += 4 }
        } }
    $n = 0
    for ($yy = 0; $yy -lt $b.Height; $yy += 4) { for ($xx = 0; $xx -lt $b.Width; $xx += 4) {
            $c = $b.GetPixel($xx, $yy)
            if ($c.R -gt 235 -and $c.G -lt 40 -and $c.B -gt 235) { $n++ }
        } }
    $b.Dispose()
    return $n * 16
}
$pink = Snap '1-games'
$mark = $script:green
# Delete 키: 고른 타일 → 확인 창(뒤가 어두워져서 분홍이 사라짐) → Esc 로 취소 → 타일이 그대로
[System.Windows.Forms.SendKeys]::SendWait('{RIGHT}')
Start-Sleep -Milliseconds 300
[System.Windows.Forms.SendKeys]::SendWait('{DEL}')
Start-Sleep -Milliseconds 900
$dim = Snap '2-delete'
[System.Windows.Forms.SendKeys]::SendWait('{ESC}')
Start-Sleep -Milliseconds 700
$back = Snap '3-esc'
# [플레이 기록 (4시간 30분)] 을 눌러 화면을 연다 (화면 읽기 기능으로 글을 찾아서)
$link = ''; $view = ''
try {
    Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
    $A = [System.Windows.Automation.AutomationElement]
    function Find([string]$part) {
        $root = $A::FromHandle((MainWindow))
        foreach ($e in $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)) {
            if ($e.Current.Name -like "*$part*") { return $e }
        }
    }
    $e = $null
    foreach ($try in 1..10) { $e = Find '플레이 기록 ('; if ($e) { break }; Start-Sleep -Milliseconds 700 }
    if ($e) {
        $link = $e.Current.Name
        $e.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
        Start-Sleep -Seconds 1
        $v = Find '하루 평균'
        if ($v) { $view = $v.Current.Name }
        Snap '4-plays' | Out-Null
    }
} catch { $view = "못 봄: $_" }
$alive = -not $p.HasExited -and (Visible)
Get-Process -Name 'moa-launcher' -ErrorAction SilentlyContinue | Stop-Process -Force
Remove-Item $pic, (Join-Path $data 'playtime.jsonl'), (Join-Path $data 'marks.json') -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force $game -ErrorAction SilentlyContinue

$ok1 = $pink -gt 6000
$ok2 = $dim -lt ($pink / 4) -and $back -gt 6000 -and $alive
$ok3 = $mark -gt 60 -and ($link -eq '' -or ($link -like '*4시간 30분*' -and $view -like '*하루 평균*'))
$m = { param($v) if ($v) { '✅' } else { '❌' } }
$md = @('## 9. 게임 표지 · Delete 키 (진짜 exe)', '', '| 확인 | 결과 |', '| --- | --- |',
    "| 방주 표지 폴더의 그림이 게임 탭 타일에 보임 | $(& $m $ok1) 분홍 점 약 $pink 개 |",
    "| 화살표로 고르고 Delete → 확인 창 → Esc 로 취소 (아무것도 안 바뀜) | $(& $m $ok2) 창이 떴을 때 $dim · 취소 뒤 $back |",
    "| 분류 표시와 [플레이 기록] 화면 (0.12.0) | $(& $m $ok3) 초록 점 약 $mark 개 · 버튼 '$link' · 화면 '$view' |",
    '', '화면 사진: cover-1-games · cover-2-delete · cover-3-esc · cover-4-plays', '')
Set-Content -Path (Join-Path $Out '9-cover.md') -Value ($md -join "`n") -Encoding utf8
$md | Write-Host
if (-not ($ok1 -and $ok2 -and $ok3)) { exit 1 }
exit 0
