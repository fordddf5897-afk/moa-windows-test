# 0.17.0 갤러리·음악 시험을 켠다 (GitHub 윈도우 시험기에서만). 할 일은 media.mjs (또는 -Script 로 고른 것) 에 있다.
param(
    [Parameter(Mandatory)] [string] $Exe,
    [Parameter(Mandatory)] [string] $Out,
    [string] $Script = 'media.mjs'
)
if (-not $env:GITHUB_ACTIONS) { throw '시험기에서만 돌려요 (WebView2 정책을 잠깐 바꿔요).' }
python -m pip install --quiet imageio-ffmpeg
$ff = python -c "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())"
# 시험기는 관리자로 돌아서 환경 변수로는 디버그 통로가 안 열린다 → 이 exe 이름에만 정책으로 연다
$key = 'HKLM:\SOFTWARE\Policies\Microsoft\Edge\WebView2\AdditionalBrowserArguments'
New-Item -Path $key -Force | Out-Null
Set-ItemProperty -Path $key -Name (Split-Path $Exe -Leaf) -Value '--remote-debugging-port=9333 --remote-allow-origins=*'
try {
    node "tests/win/$Script" $Exe $Out $ff
    $code = $LASTEXITCODE
} finally {
    Remove-Item -Path $key -Recurse -Force -ErrorAction SilentlyContinue
}
exit $code
