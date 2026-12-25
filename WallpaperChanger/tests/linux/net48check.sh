#!/bin/bash
# .NET Framework 4.8 참조로 PC 와 같은 파일 목록(build.bat)을 C# 5 로 컴파일해 봄 (윈도우 csc 대신 확인용).
# 쓰기: bash tests/linux/net48check.sh [src 폴더]   (기본: 저장소 src)
# 정상: "컴파일 됨" 한 줄만. 경고가 나오면 안 쓰는 변수 등이 새로 생긴 것 (6.9.8 에서 있던 2개를 없앰)
HERE="$(cd "$(dirname "$0")" && pwd)"; ROOT="$(cd "$HERE/../.." && pwd)"
SRC="${1:-$ROOT/src}"
R="$HOME/.cache/net48ref/build/.NETFramework/v4.8"
if [ ! -f "$R/mscorlib.dll" ]; then
  mkdir -p "$HOME/.cache/net48ref" && cd "$HOME/.cache/net48ref" && \
  curl -sSL -o net48.nupkg https://www.nuget.org/api/v2/package/Microsoft.NETFramework.ReferenceAssemblies.net48/1.0.3 && \
  unzip -q -o net48.nupkg || { echo "참조 어셈블리를 못 받음 (nuget.org)"; exit 1; }
fi
FILES="$(grep -o '"src\\[A-Za-z0-9]*\.cs"' "$ROOT/build.bat" | sed 's/"src\\\(.*\)"/\1/')"
rm -f /tmp/net48check.exe
cd "$SRC" && mcs -langversion:5 -nostdlib -target:winexe -out:/tmp/net48check.exe -r:$R/mscorlib.dll -r:$R/System.dll -r:$R/System.Core.dll \
  -r:$R/System.Drawing.dll -r:$R/System.Windows.Forms.dll -r:$R/PresentationCore.dll -r:$R/PresentationFramework.dll -r:$R/WindowsBase.dll \
  -r:$R/System.Xaml.dll -r:$R/System.Xml.dll $FILES 2>&1 | grep -v "^$" | tail -25
[ -f /tmp/net48check.exe ] && echo "컴파일 됨" || { echo "컴파일 안 됨"; exit 1; }
