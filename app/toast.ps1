# Secretary notification: shows as "Secretary" (its own name and icon) with buttons.
# Reads JSON from stdin: {"aumid", "title", "lines": [..], "launch": "secretary:open?t=..", "buttons": [{"label", "url"}],
#                         "tag", "sticky"}
$ErrorActionPreference = 'Stop'
$in = [Console]::In.ReadToEnd() | ConvertFrom-Json
function Esc([string]$s) { [System.Security.SecurityElement]::Escape($s) }
$lines = ($in.lines | Select-Object -First 2 | ForEach-Object { "<text>$(Esc $_)</text>" }) -join ''
$acts = ($in.buttons | Select-Object -First 5 | ForEach-Object {
    "<action content=`"$(Esc $_.label)`" activationType=`"protocol`" arguments=`"$(Esc $_.url)`"/>" }) -join ''
$scenario = if ($in.sticky) { ' scenario="reminder"' } else { '' }
$xml = @"
<toast activationType="protocol" launch="$(Esc $in.launch)"$scenario>
  <visual><binding template="ToastGeneric"><text>$(Esc $in.title)</text>$lines</binding></visual>
  <actions>$acts</actions>
</toast>
"@
$null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
$null = [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]
$doc = New-Object Windows.Data.Xml.Dom.XmlDocument
$doc.LoadXml($xml)
$t = [Windows.UI.Notifications.ToastNotification]::new($doc)
if ($in.tag) { $t.Tag = $in.tag; $t.Group = 'secretary' }
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($in.aumid).Show($t)
