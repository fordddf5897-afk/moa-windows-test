# 진짜 마우스처럼 움직이고 누른다 (윈도우 시험기에서만, webview.mjs 의 hand() 가 부른다).
#   mouse.ps1 "move 100 200; down; glide 400 300; up; x1; x2; shake 40; wait 500; press 17 50; keys ^2"
#   press = 진짜 키보드처럼 (가상 키 번호를 차례로 누르고 거꾸로 뗀다), keys = SendKeys 의 글 (자리 번호 없이 글자만 가는 매크로처럼)
param([Parameter(Mandatory)] [string] $Do)
if (-not $env:GITHUB_ACTIONS) { throw '시험기에서만 돌려요 (마우스를 움직여요).' }
Add-Type -Namespace Moa -Name Hand -MemberDefinition @'
[DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
[DllImport("user32.dll")] public static extern bool GetCursorPos(out System.Drawing.Point p);
[DllImport("user32.dll")] public static extern void mouse_event(uint f, int x, int y, uint d, System.IntPtr e);
[DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, uint f, System.IntPtr e);
[DllImport("user32.dll")] public static extern uint MapVirtualKey(uint c, uint t);
'@ -ReferencedAssemblies System.Drawing, System.Drawing.Primitives -ErrorAction SilentlyContinue
Add-Type -AssemblyName System.Drawing, System.Windows.Forms
$z = [IntPtr]::Zero
# 한 칸씩 진짜로 움직인 것처럼 (SetCursorPos 는 이동 알림을 안 보낼 때가 있어 상대 이동 0 을 덧붙인다)
function Go($x, $y) { [Moa.Hand]::SetCursorPos($x, $y) | Out-Null; [Moa.Hand]::mouse_event(1, 0, 0, 0, $z); Start-Sleep -Milliseconds 12 }
$at = @(0, 0)
foreach ($s in $Do.Split(';')) {
    $w = $s.Trim().Split(' ')
    switch ($w[0]) {
        'move' { $at = @([int]$w[1], [int]$w[2]); Go $at[0] $at[1] }
        'glide' {
            $to = @([int]$w[1], [int]$w[2])
            for ($i = 1; $i -le 15; $i++) { Go ([int]($at[0] + ($to[0] - $at[0]) * $i / 15)) ([int]($at[1] + ($to[1] - $at[1]) * $i / 15)) }
            $at = $to
        }
        'down' { [Moa.Hand]::mouse_event(2, 0, 0, 0, $z) }
        'up' { [Moa.Hand]::mouse_event(4, 0, 0, 0, $z) }
        'x1' { [Moa.Hand]::mouse_event(0x80, 0, 0, 1, $z); Start-Sleep -Milliseconds 40; [Moa.Hand]::mouse_event(0x100, 0, 0, 1, $z) }
        'x2' { [Moa.Hand]::mouse_event(0x80, 0, 0, 2, $z); Start-Sleep -Milliseconds 40; [Moa.Hand]::mouse_event(0x100, 0, 0, 2, $z) }
        # 책상이 울릴 때처럼 1픽셀씩 떨림 (N 번, 0.08초마다)
        'shake' { for ($i = 0; $i -lt [int]$w[1]; $i++) { [Moa.Hand]::mouse_event(1, $(if ($i % 2) { -1 } else { 1 }), 0, 0, $z); Start-Sleep -Milliseconds 80 } }
        'press' {
            $keys = @($w[1..($w.Length - 1)] | ForEach-Object { [byte]$_ })
            foreach ($k in $keys) { [Moa.Hand]::keybd_event($k, [byte][Moa.Hand]::MapVirtualKey($k, 0), 0, $z); Start-Sleep -Milliseconds 40 }
            [array]::Reverse($keys)
            foreach ($k in $keys) { [Moa.Hand]::keybd_event($k, [byte][Moa.Hand]::MapVirtualKey($k, 0), 2, $z); Start-Sleep -Milliseconds 20 }
        }
        'keys' { [System.Windows.Forms.SendKeys]::SendWait($w[1]) }
        'wait' { Start-Sleep -Milliseconds ([int]$w[1]) }
    }
    Start-Sleep -Milliseconds 30
}
