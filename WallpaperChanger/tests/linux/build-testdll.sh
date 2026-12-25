#!/bin/bash
# 리눅스(mono) 시험용 App.dll 만들기. Transition.cs·Gpu.cs 대신 시험용 대역(Stubs8.cs·GpuStub.cs)을 넣음.
# 쓰기: bash tests/linux/build-testdll.sh <src 폴더> <출력 App.dll>
# 시험 exe 들은 이 dll 이름이 App.dll 이어야 함 (tests/win/*.cs 를 -r:App.dll 로 컴파일).
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$(cd "$1" && pwd)"; OUT="$(realpath -m "$2")"; mkdir -p "$(dirname "$OUT")"
cd "$SRC" && mcs -langversion:5 -target:library -out:"$OUT" -r:System.Drawing -r:System.Windows.Forms -r:System.Core \
  $(ls *.cs | grep -v "^Transition.cs$\|^Gpu.cs$") "$HERE/Stubs8.cs" "$HERE/GpuStub.cs" 2>&1 | grep -E "error|Compilation" | head -5
# mono 에 없는 user32 함수의 대역 (6.10.0). 시험은 LD_LIBRARY_PATH=<App.dll 폴더> 로 돌림
D="$(dirname "$OUT")"
gcc -shared -fPIC -o "$D/libwcshim.so" "$HERE/shim.c"
{ echo '<configuration><dllmap dll="user32.dll">'
  for f in DestroyIcon RegisterHotKey UnregisterHotKey SendMessage GetForegroundWindow GetWindowThreadProcessId IsWindowEnabled; do echo "  <dllentry dll=\"libwcshim.so\" name=\"$f\" target=\"$f\"/>"; done
  echo '</dllmap></configuration>'; } > "$OUT.config"
