# 移除自動啟動的工作排程；不會刪除程式或資料。
[CmdletBinding(SupportsShouldProcess)]
param()
$ErrorActionPreference = 'Stop'
$name = 'P1S Discord Monitor'
if (-not (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue)) {
    Write-Output "沒有找到「$name」。"
}
elseif ($PSCmdlet.ShouldProcess($name, '移除工作排程')) {
    Unregister-ScheduledTask -TaskName $name -Confirm:$false
    Write-Output "已移除「$name」。"
}
