# Sends ONE text through Phone Link (your paired phone). Called by the Secretary app only after you replied YES.
# Input (stdin, JSON): {"number": "+15551234567", "body": "text"}   Output (stdout, JSON): {"ok": true} or {"ok": false, "error": "..."}
# Safety: brings Phone Link to the front, refuses to type unless the To box has focus, checks recipient and text before
# pressing Send, and confirms the message box emptied afterwards.
$ErrorActionPreference = 'Stop'
function Out-Result($ok, $err) { @{ ok = $ok; error = $err } | ConvertTo-Json -Compress; exit 0 }
try {
  $req = [Console]::In.ReadToEnd() | ConvertFrom-Json
  $digits = ($req.number -replace '\D', '')
  if ($digits.Length -lt 7 -or -not $req.body) { Out-Result $false 'missing number or text' }
  if ($digits.Length -eq 11 -and $digits.StartsWith('1')) { $digits = $digits.Substring(1) }  # Phone Link shows US numbers without +1
  Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Windows.Forms
  Add-Type -Namespace W -Name U -MemberDefinition '[DllImport("user32.dll")] public static extern bool SetForegroundWindow(System.IntPtr h); [DllImport("user32.dll")] public static extern bool ShowWindow(System.IntPtr h, int c);'
  $A = [System.Windows.Automation.AutomationElement]; $TS = [System.Windows.Automation.TreeScope]
  function Get-Win { $A::RootElement.FindFirst($TS::Children, (New-Object System.Windows.Automation.PropertyCondition($A::NameProperty, 'Phone Link'))) }
  function Find-Id($win, $id) { $win.FindFirst($TS::Descendants, (New-Object System.Windows.Automation.PropertyCondition($A::AutomationIdProperty, $id))) }
  function Wait-For($sb, $secs) { $t = [DateTime]::Now.AddSeconds($secs); while ([DateTime]::Now -lt $t) { $r = & $sb; if ($r) { return $r }; Start-Sleep -Milliseconds 250 }; return $null }

  $win = Get-Win
  if (-not $win) { Start-Process 'shell:AppsFolder\Microsoft.YourPhone_8wekyb3d8bbwe!App'; $win = Wait-For { Get-Win } 25 }
  if (-not $win) { Out-Result $false 'Phone Link did not open' }
  $h = [IntPtr]$win.Current.NativeWindowHandle; [W.U]::ShowWindow($h, 9) | Out-Null; [W.U]::SetForegroundWindow($h) | Out-Null
  Start-Sleep -Milliseconds 500
  $intro = Find-Id $win 'AlternateCloseButton'   # first-run "messaging limitations" overlay
  if ($intro) { try { $intro.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke(); Start-Sleep -Milliseconds 500 } catch {} }
  $new = Wait-For { Find-Id $win 'NewMessageButton' } 10
  if (-not $new) { Out-Result $false 'Messages screen not found in Phone Link (is the phone connected?)' }
  $new.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
  $to = Wait-For { Find-Id $win 'TextBox' } 8
  if (-not $to) { Out-Result $false 'the To box did not appear' }
  [W.U]::SetForegroundWindow($h) | Out-Null; $to.SetFocus(); Start-Sleep -Milliseconds 400
  if ($A::FocusedElement.Current.AutomationId -ne 'TextBox') { Out-Result $false 'Phone Link did not get keyboard focus; nothing was typed' }
  [System.Windows.Forms.SendKeys]::SendWait($digits); Start-Sleep -Milliseconds 900
  if ($A::FocusedElement.Current.AutomationId -ne 'TextBox') { Out-Result $false 'focus moved while typing the number; stopped' }
  function Get-Texts { @($win.FindAll($TS::Descendants, [System.Windows.Automation.Condition]::TrueCondition) | Where-Object { $_.Current.ControlType.ProgrammaticName -eq 'ControlType.Text' } | ForEach-Object { $_.Current.Name }) }
  $before = Get-Texts
  [System.Windows.Forms.SendKeys]::SendWait('{ENTER}'); Start-Sleep -Milliseconds 900
  # The recipient chip that NEWLY appeared must show the same digits, or (if the number is in your phone's contacts)
  # the contact's name. Only new text counts, so a name elsewhere in the window (conversation list) can't fool it.
  $first = (([string]$req.name) -split '\s+')[0]
  function Get-New($old, $now) {  # texts in $now that weren't in $old (counting duplicates)
    $left = @{}; foreach ($o in $old) { $left[$o] = 1 + [int]$left[$o] }
    $out = @(); foreach ($n in $now) { if ([int]$left[$n] -gt 0) { $left[$n] = [int]$left[$n] - 1 } else { $out += $n } }
    return , $out
  }
  $chip = Wait-For {
    foreach ($t in (Get-New $before (Get-Texts))) {
      if (-not $t) { continue }
      if (($t -replace '\D', '').EndsWith($digits)) { return $t }
      if ($first -and $t -match ('(?i)\b' + [regex]::Escape($first) + '\b')) { return $t }
    }
  } 6
  if (-not $chip) { Out-Result $false ('Phone Link showed a different recipient than ' + $req.number + '; nothing was sent') }
  $box = Wait-For { Find-Id $win 'InputTextBox' } 6
  if (-not $box) { Out-Result $false 'the message box did not appear' }
  $vp = $box.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern); $vp.SetValue([string]$req.body); Start-Sleep -Milliseconds 600
  # compare the words, ignoring spacing/line-break differences Phone Link may introduce
  $norm = { param($s) (([string]$s) -replace '\s+', ' ').Trim() }
  if ((& $norm $vp.Current.Value) -ne (& $norm $req.body)) { $vp.SetValue(''); Out-Result $false 'the text did not go in exactly; nothing was sent' }
  $send = Wait-For { $b = Find-Id $win 'SendMessageButton'; if ($b -and $b.Current.IsEnabled) { $b } } 6
  if (-not $send) { $vp.SetValue(''); Out-Result $false 'the Send button stayed disabled; nothing was sent' }
  if ($req.dry) { $vp.SetValue(''); @{ ok = $true; error = 'dry run: stopped before pressing Send'; recipient = [string]$chip } | ConvertTo-Json -Compress; exit 0 }
  $send.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
  $gone = Wait-For { $bx = Find-Id $win 'InputTextBox'; if ($bx -and $bx.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value -eq '') { 1 } } 8
  if (-not $gone) { Out-Result $false 'pressed Send but could not confirm it left; check Phone Link' }
  @{ ok = $true; error = $null; recipient = [string]$chip } | ConvertTo-Json -Compress; exit 0
} catch { Out-Result $false ("error: " + $_.Exception.Message) }
