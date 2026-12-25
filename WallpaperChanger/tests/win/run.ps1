# GitHub Actions(windows-latest)에서: build.bat 과 같은 csc 명령으로 빌드 → 시험용 GIF → 시험
# PC 에서 돌릴 것은 아님 (build.bat 은 빌드 뒤 프로그램을 다시 켜서, 여기서는 그 줄만 빼서 씀)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Set-Location $root
$fw = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$tmp = if ($env:RUNNER_TEMP) { $env:RUNNER_TEMP } else { $env:TEMP }

# 1) build.bat 의 csc 줄을 그대로 (파일 목록이 build.bat 과 늘 같게)
$line = Get-Content build.bat | Where-Object { $_.TrimStart().StartsWith('"%FW%\csc.exe"') } | Select-Object -First 1
if (-not $line) { throw 'build.bat 에서 csc 줄을 못 찾음' }
$cmd = $line.Replace('%FW%', $fw).Replace('%EXE%', 'WallpaperChanger2.exe')
$cmd = $cmd -replace '\s*>\s*"build\.log"\s*2>&1\s*$', ''
$bat = Join-Path $tmp 'wc-build.bat'
Set-Content -Path $bat -Value ("@echo off`r`ncd /d `"$root`"`r`n" + $cmd) -Encoding ascii
& cmd /c $bat
if ($LASTEXITCODE -ne 0) { throw "빌드 실패 ($LASTEXITCODE)" }
$exe = Get-Item WallpaperChanger2.exe
Write-Host ("빌드됨: " + $exe.Length + " 바이트")

# 2) 시험 프로그램
& "$fw\csc.exe" /nologo /target:exe /codepage:65001 /out:tests\win\WinTests.exe /r:System.Drawing.dll "/r:$fw\WPF\PresentationCore.dll" "/r:$fw\WPF\WindowsBase.dll" "/r:$fw\System.Xaml.dll" tests\win\WinTests.cs
if ($LASTEXITCODE -ne 0) { throw "시험 프로그램 빌드 실패 ($LASTEXITCODE)" }

# 3) 시험용 GIF
$gifs = Join-Path $tmp 'wc-gifs'
python -m pip install --quiet pillow
if ($LASTEXITCODE -ne 0) { throw 'pillow 설치 실패' }
python tests\win\make_gifs.py $gifs
if ($LASTEXITCODE -ne 0) { throw 'GIF 만들기 실패' }

# 4) 시험
$summary = if ($env:GITHUB_STEP_SUMMARY) { $env:GITHUB_STEP_SUMMARY } else { Join-Path $tmp 'wc-summary.md' }
& .\tests\win\WinTests.exe $exe.FullName $gifs $summary
$fails = 0
if ($LASTEXITCODE -ne 0) { $fails++ }

# 5) 6.8.0: 프로그램을 직접 참조하는 시험 (화면 기록·이전·이어서 보기, 프로필 예약, 6.9.0 모니터마다 간격) + 새 창 모습 찍기
Copy-Item WallpaperChanger2.exe tests\win\WallpaperChanger2.exe -Force
foreach ($t in @('HistTest', 'SchedTest', 'ClockTest', 'SafeTest', 'PrevTest', 'DeleteTest', 'PauseTest', 'EndTest', 'CoreTest', 'DrawTest', 'PickTest', 'TrayTest', 'OrderTest', 'SetOrderTest', 'ExplorerTest', 'UiShots')) {
    # app.manifest: 바탕화면 안에 겹침 창을 만들려면 필요 (없으면 ExplorerTest 의 재생 창이 안 뜸)
    $extra = @()
    if ($t -eq 'ExplorerTest') { $extra = @('/win32manifest:src\app.manifest') }
    & "$fw\csc.exe" /nologo /target:exe /codepage:65001 @extra "/out:tests\win\$t.exe" /r:tests\win\WallpaperChanger2.exe /r:System.Drawing.dll /r:System.Windows.Forms.dll /r:System.Core.dll "tests\win\$t.cs"
    if ($LASTEXITCODE -ne 0) { throw "$t 빌드 실패 ($LASTEXITCODE)" }
}
$shots = Join-Path $tmp 'wc-shots'
function Run-Test($t) {
    $out = & ".\tests\win\$t.exe" (Join-Path $tmp "wc-$t") $gifs 2>&1
    $code = $LASTEXITCODE
    $out | ForEach-Object { Write-Host $_ }
    $last = ($out | Select-Object -Last 1)
    Add-Content -Path $summary -Encoding utf8 -Value ("`n### " + $t + "`n`n" + (($out | Where-Object { $_ -match '실패' }) -join "`n") + "`n`n- 결과: " + $last + "`n")
    if ($code -ne 0) { $script:fails++ }
}
foreach ($t in @('HistTest', 'SchedTest', 'ClockTest', 'SafeTest', 'PrevTest', 'DeleteTest', 'PauseTest', 'EndTest', 'CoreTest', 'DrawTest', 'PickTest', 'TrayTest', 'OrderTest', 'SetOrderTest')) { Run-Test $t }   # 6.9.3: SafeTest(저장·기록·글꼴·멈춤·자동 실행) · PrevTest(미리보기) · 6.9.4: DeleteTest(Delete 키) · 6.9.5: PauseTest(멈출 시간) · 6.9.6: EndTest(윈도우가 꺼질 때 기록) · 6.9.7: CoreTest(설정·기록·구간 잃지 않기)·DrawTest(꾸미기 그리기)
# 6.9.1: 창 시험은 5분 안에 안 끝나면 (확인 창 등이 떠서 기다리는 것) 화면을 찍어 남기고 멈춤 — 20분 내내 걸려 있지 않게
New-Item -ItemType Directory -Force -Path $shots | Out-Null
$p = Start-Process -FilePath (Resolve-Path .\tests\win\UiShots.exe) -ArgumentList "`"$shots`"" -NoNewWindow -PassThru
if (-not $p.WaitForExit(300000)) {
    Write-Host "UiShots 가 5분 안에 안 끝남 - 떠 있는 창을 찍어 둠 (hung-screen.png)"
    try {
        Add-Type -AssemblyName System.Windows.Forms, System.Drawing
        $b = [System.Windows.Forms.SystemInformation]::VirtualScreen
        $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
        $g = [System.Drawing.Graphics]::FromImage($bmp)
        $g.CopyFromScreen($b.Left, $b.Top, 0, 0, $bmp.Size)
        $bmp.Save((Join-Path $shots 'hung-screen.png'))
        $g.Dispose(); $bmp.Dispose()
    } catch { Write-Host "화면을 못 찍음: $_" }
    try { $p.Kill() } catch { }
    $fails++
} elseif ($p.ExitCode -ne 0) { $fails++ }
# 6.9.3: 탐색기를 껐다 켜는 시험은 맨 뒤에 (창 시험 화면을 흔들지 않게)
Run-Test 'ExplorerTest'
# 6.9.3: 사용자에게 주는 exe 는 여기서 만들고 시험한 바로 그 파일
$sum = (Get-FileHash $exe.FullName -Algorithm SHA256).Hash.ToLower()
Write-Host ("exe " + $exe.Length + " 바이트, sha256 " + $sum)
Add-Content -Path $summary -Encoding utf8 -Value ("`n### exe`n`n- WallpaperChanger2.exe " + $exe.Length + " 바이트`n- sha256 ``" + $sum + "```n")
if ($env:GITHUB_OUTPUT) { Add-Content -Path $env:GITHUB_OUTPUT -Value "shots=$shots" }
exit $fails
