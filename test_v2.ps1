# Sends one test message straight to the v2 chat workflow (bypasses Telegram and the helper).
param([Parameter(Mandatory=$true)][string]$Text, [string]$History = "", [string]$Profile = "(nothing yet)")
$sw = [Diagnostics.Stopwatch]::StartNew()
$body = @{ chatId = "test-v2"; text = $Text; history = $History; profile = $Profile } | ConvertTo-Json
try {
    $r = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:5679/webhook/secretary-chat-v2 -Body $body -ContentType 'application/json; charset=utf-8' -TimeoutSec 900
    Write-Output ">>> $Text  [route: $($r.route)]"
    Write-Output $r.reply
} catch { Write-Output ">>> $Text`nERROR: $($_.Exception.Message)" }
Write-Output ("({0}s)`n" -f [int]$sw.Elapsed.TotalSeconds)
