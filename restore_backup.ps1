# Restore a Secretary backup (.ssbak) into a folder you can look through.
# Run:  powershell -ExecutionPolicy Bypass -File tools\restore_backup.ps1
# It asks for the backup file, your backup password and where to unpack. It never overwrites your live data:
# copy back what you need yourself (with the Secretary turned off).
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$folder = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'Secretary Backups'
$latest = Get-ChildItem $folder -Filter *.ssbak -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
$file = Read-Host "Backup file (Enter for the newest: $($latest.Name))"
if (-not $file) { $file = $latest.FullName }
$dest = Read-Host 'Unpack into (Enter for Documents\Secretary Restore)'
if (-not $dest) { $dest = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'Secretary Restore' }
$sec = Read-Host 'Backup password' -AsSecureString
$plainPw = [Runtime.InteropServices.Marshal]::PtrToStringUni([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
$zip = Join-Path $env:TEMP ("secretary-restore-" + [guid]::NewGuid() + ".zip")
$p = New-Object Diagnostics.Process
$p.StartInfo.FileName = 'powershell.exe'
$p.StartInfo.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$here\backup_crypto.ps1`" -Mode decrypt -In `"$file`" -Out `"$zip`""
$p.StartInfo.UseShellExecute = $false; $p.StartInfo.RedirectStandardInput = $true; $p.StartInfo.RedirectStandardError = $true
$p.Start() | Out-Null; $p.StandardInput.WriteLine($plainPw); $p.StandardInput.Close(); $err = $p.StandardError.ReadToEnd(); $p.WaitForExit()
$plainPw = $null
if ($p.ExitCode -ne 0) { Write-Host "Could not open the backup: $err" -ForegroundColor Red; exit 1 }
Expand-Archive -Path $zip -DestinationPath $dest -Force
Remove-Item $zip -Force
Write-Host "Restored into $dest" -ForegroundColor Green
Write-Host 'To put files back: turn the Secretary off, then copy the files you want into LocalSecretary\data and your Documents folders.'
