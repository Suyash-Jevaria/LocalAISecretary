# Sends test messages straight to the chat workflow (no Telegram, no memory saved).
# Usage:  powershell -File tools\test_chat.ps1 "What's on my to-do list?"
param([Parameter(Mandatory=$true)][string[]]$Messages)
foreach ($m in $Messages) {
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $body = @{ chatId = "test-console"; text = $m; history = ""; profile = "(nothing yet)" } | ConvertTo-Json
    try {
        $r = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:5679/webhook/secretary-chat-v2 -Body $body -ContentType 'application/json; charset=utf-8' -TimeoutSec 900
        $reply = "[$($r.route)] " + $r.reply
    } catch { $reply = "ERROR: " + $_.Exception.Message }
    Write-Output ">>> $m"
    Write-Output $reply
    Write-Output ("({0}s)`n" -f [int]$sw.Elapsed.TotalSeconds)
}
