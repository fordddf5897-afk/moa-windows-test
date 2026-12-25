# 0.26.0: 모아 창에 바깥에서 하는 일 (윈도우 시험기에서만, quit.mjs 가 부른다).
#   window.ps1 close     작업 표시줄의 '창 닫기' · Alt+F4 와 같은 WM_CLOSE 를 보낸다 (숨어 있어도)
#   window.ps1 visible   창이 보이면 yes
param([Parameter(Mandatory)] [string] $Do)
if (-not $env:GITHUB_ACTIONS) { throw '시험기에서만 돌려요.' }
Add-Type -Namespace Moa -Name Win -MemberDefinition @'
[DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr FindWindowW(string c, string t);
[DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
[DllImport("user32.dll")] public static extern bool PostMessageW(IntPtr h, uint m, IntPtr w, IntPtr l);
'@
$h = [Moa.Win]::FindWindowW([NullString]::Value, 'Moa Launcher')
if ($h -eq [IntPtr]::Zero) { Write-Output 'none'; exit 0 }
if ($Do -eq 'close') { [Moa.Win]::PostMessageW($h, 0x10, [IntPtr]::Zero, [IntPtr]::Zero) | Out-Null; Write-Output 'sent' }
else { Write-Output $(if ([Moa.Win]::IsWindowVisible($h)) { 'yes' } else { 'no' }) }
