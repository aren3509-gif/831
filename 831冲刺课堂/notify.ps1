param(
    [ValidateSet('Probe', 'Remind', 'History')][string]$Mode = 'Probe',
    [string]$Tag = '831probe',
    [string]$Receipt
)
$ErrorActionPreference = 'Stop'
$appId = 'Work.831Sprint.Classroom'
$key = 'HKCU:\Software\Classes\AppUserModelId\' + $appId
[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime]
[void][Windows.UI.Notifications.ToastNotification, Windows.UI.Notifications, ContentType=WindowsRuntime]
[void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType=WindowsRuntime]
if ($Mode -ne 'History') {
    if (-not (Test-Path -LiteralPath $key)) {
        New-Item -Path $key | Out-Null
        New-ItemProperty -LiteralPath $key -Name 'DisplayName' -Value '831 冲刺课堂' | Out-Null
    }
    $content = if ($Mode -eq 'Probe') { '本机提醒测试。课堂未启动。' } else { '到了约定的学习时间。准备好后打开桌面的 831 冲刺课堂。' }
    $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
    $xml.LoadXml("<toast><visual><binding template='ToastGeneric'><text>831 冲刺课堂</text><text>$content</text></binding></visual><audio silent='true'/></toast>")
    $toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
    $toast.Tag = $Tag
    $toast.Group = '831sprint'
    $toast.ExpirationTime = [DateTimeOffset]::Now.AddHours(4)
    $notifier = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId)
    $notifier.Show($toast)
    Start-Sleep -Milliseconds 700
}
$history = [Windows.UI.Notifications.ToastNotificationManager]::History.GetHistory($appId)
$seen = @($history | Where-Object { $_.Tag -eq $Tag -and $_.Group -eq '831sprint' }).Count -gt 0
$result = [ordered]@{ tag=$Tag; mode=$Mode; inNotificationCenter=$seen; at=[DateTimeOffset]::Now.ToString('o') }
if ($Receipt) {
    $file = [IO.File]::Open($Receipt,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write)
    try { $buf=[Text.Encoding]::UTF8.GetBytes(($result | ConvertTo-Json -Compress)); $file.Write($buf,0,$buf.Length); $file.Flush($true) }
    finally { $file.Dispose() }
}
$result | ConvertTo-Json -Compress
