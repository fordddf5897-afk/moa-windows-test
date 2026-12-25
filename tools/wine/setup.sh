#!/bin/bash
# GitHub 없이 리눅스에서 윈도우용 exe 를 켜 보는 환경 (Wine + 진짜 WebView2 + 윈도우용 Node).
#   tools/wine/setup.sh [폴더=/tmp/moa-wine]
#   <폴더>/run.sh 'C:\moa\node.exe' 'tests\win\wallpaper.mjs' 'C:\moa\moa-launcher.exe' 'Z:\tmp\out' x
# 받는 곳: apt(wine · xvfb · 7zip), dl.winehq.org, Microsoft(WebView2), npm(node-win-x64).
# 우분투 24.04 에 든 Wine 9 는 WebView2 159 를 못 켠다 → WineHQ 의 12 를 /opt/wine-staging 에 풀어 쓴다.
set -e
HERE=$(cd "$(dirname "$0")" && pwd); D=${1:-/tmp/moa-wine}; mkdir -p "$D"; cd "$D"
apt-get install -y -q --no-install-recommends wine wine64 xvfb p7zip-full gcc >/dev/null
if [ ! -x /opt/wine-staging/bin/wine ]; then
  mkdir -p hq /etc/apt/keyrings
  curl -fsS https://dl.winehq.org/wine-builds/winehq.key | gpg --batch --yes --dearmor -o /etc/apt/keyrings/winehq.gpg
  echo "deb [arch=amd64 signed-by=/etc/apt/keyrings/winehq.gpg] https://dl.winehq.org/wine-builds/ubuntu/ noble main" > /etc/apt/sources.list.d/winehq.list
  apt-get update -q >/dev/null
  (cd hq && apt-get download wine-staging-amd64 wine-staging 2>/dev/null; for d in *.deb; do dpkg -x "$d" root; done; cp -r root/opt/wine-staging /opt/)
fi
if [ ! -d edge ]; then
  curl -fsSL -o wv2.exe "https://go.microsoft.com/fwlink/?linkid=2124701"
  gcc -O2 -w "$HERE/bcj2.c" -o bcj2
  mkdir -p pkg && (cd pkg && 7z x -y ../wv2.exe >/dev/null && ../bcj2 '102~' pkg.tar && 7z x -y pkg.tar >/dev/null)
  mkdir edge && (cd edge && 7z x -y ../pkg/MicrosoftEdge_X64* >/dev/null && 7z x -y MSEDGE.7z >/dev/null && rm MSEDGE.7z)
  rm -rf pkg wv2.exe
fi
EDGE=$(cd edge/Chrome-bin/*/ && pwd)
# 이 셸의 환경 변수가 너무 많으면 Wine 이 죽어서 env -i 로 비우고 켠다
cat > run.sh <<R
#!/bin/bash
pgrep -f 'Xvfb :98' >/dev/null || (Xvfb :98 -screen 0 1600x1500x24 >/dev/null 2>&1 &)
exec env -i HOME=/root USER=root LOGNAME=lwtest PATH=/opt/wine-staging/bin:/usr/bin:/bin LANG=ko_KR.UTF-8 LC_ALL=C.UTF-8 DISPLAY=:98 WINEPREFIX=$D/c WINEARCH=win64 WINEDLLOVERRIDES=mscoree,mshtml= WINEDEBUG=\${WINEDEBUG:--all} \${MOA_TEST_BANGJU_DIR:+MOA_TEST_BANGJU_DIR=\$MOA_TEST_BANGJU_DIR} \${MOA_OUT:+MOA_OUT=\$MOA_OUT} /opt/wine-staging/bin/wine "\$@"
R
chmod +x run.sh
timeout 200 ./run.sh wineboot -i >/dev/null 2>&1 </dev/null
K='HKLM\Software\Policies\Microsoft\Edge\WebView2'
./run.sh reg add "$K\\BrowserExecutableFolder" /v '*' /t REG_SZ /d "Z:${EDGE//\//\\}" /f >/dev/null
./run.sh reg add "$K\\AdditionalBrowserArguments" /v '*' /t REG_SZ /d '--no-sandbox --disable-gpu --remote-debugging-port=9333 --remote-allow-origins=*' /f >/dev/null
./run.sh reg add 'HKCU\Software\Wine\WineDbg' /v ShowCrashDialog /t REG_DWORD /d 0 /f >/dev/null
mkdir -p c/drive_c/moa npm
[ -f c/drive_c/moa/node.exe ] || (cd npm && npm pack --silent node-win-x64@22 >/dev/null && tar xzf node-win-x64-*.tgz && cp package/bin/node.exe ../c/drive_c/moa/)
echo "준비됨: $D/run.sh · exe 는 $D/c/drive_c/moa/moa-launcher.exe 로 복사하세요"
