#!/bin/bash
# 리눅스에서만: 진짜 바탕화면 변경기 코드를 mono 로 켠다 (Host.cs 맨 위 설명).
#   bash tools/wallpaper-host/run.sh <바탕화면 변경기 저장소> [간격 초]
# 준비: apt-get install -y mono-devel libgdiplus xvfb. 화면은 DISPLAY 가 없으면 Xvfb :99 를 쓴다.
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$1" && pwd)"; OUT="${TMPDIR:-/tmp}/wallpaper-host"
mkdir -p "$OUT"
[ -f "$OUT/App.dll" ] || bash "$REPO/tests/linux/build-testdll.sh" "$REPO/src" "$OUT/App.dll"
mcs -langversion:5 -out:"$OUT/Host.exe" -r:"$OUT/App.dll" -r:System.Drawing -r:System.Windows.Forms -r:System.Core -r:Mono.Posix "$HERE/Host.cs"
if [ -z "$DISPLAY" ]; then export DISPLAY=:99; [ -e /tmp/.X11-unix/X99 ] || { Xvfb :99 -screen 0 1920x1080x24 > /dev/null 2>&1 & sleep 1; }; fi
cd "$OUT"; exec env LANG=C.UTF-8 LD_LIBRARY_PATH="$OUT" mono Host.exe "${2:-30}"
