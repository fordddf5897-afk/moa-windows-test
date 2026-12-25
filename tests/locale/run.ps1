# 손으로 돌리는 시험(locale-check.yml): 공개 소스로 만든 로캘 리뮬레이터를 모아와 같은 명령줄로 켜 본다.
param([string]$Tool, [string]$Work)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$game = Join-Path $Work "勇者の夏 v1.0 (한글 폴더)"
New-Item -ItemType Directory -Force $game | Out-Null
Set-Content -LiteralPath (Join-Path $game "勇者.txt") "x"
$bad = 0
foreach ($bits in 32, 64) {
  $exe = Join-Path $game "game$bits.exe"
  Copy-Item (Join-Path $Work "probe$bits.exe") $exe
  foreach ($how in "그냥", "리뮬레이터") {
    $out = Join-Path $Work "out-$bits-$how.txt"
    if ($how -eq "그냥") { Start-Process $exe -ArgumentList "`"$out`"", "`"인자 하나`"" -WorkingDirectory $game }
    else { Start-Process $Tool -ArgumentList "00000000-0000-0000-0000-00000000ba17 `"$exe`" `"$out`" `"인자 하나`"" -WorkingDirectory $game }
    for ($i = 0; $i -lt 100 -and -not (Test-Path -LiteralPath $out); $i++) { Start-Sleep -Milliseconds 200 }
    Start-Sleep -Milliseconds 500
    Write-Host "::group::$bits비트 · $how"
    if (Test-Path -LiteralPath $out) { $t = Get-Content -LiteralPath $out -Encoding utf8; $t | ForEach-Object { Write-Host "$bits/$how | $_" } }
    else { Write-Host "$bits/$how | 안 켜짐"; $t = @() }
    Write-Host "::endgroup::"
    if ($how -eq "리뮬레이터") {
      foreach ($want in "bits=$bits", "acp=932", "text=1", "arg=인자 하나", "cwd=$game") { if ($t -notcontains $want) { Write-Host "$bits/$how | 다름: $want"; $bad++ } }
    }
  }
}
exit $bad
