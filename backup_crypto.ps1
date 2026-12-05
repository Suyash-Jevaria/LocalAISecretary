# Encrypts / decrypts Secretary backups with Windows' built-in crypto (no install).
# Format (.ssbak): "SSBK1" | salt(16) | iv(16) | AES-256-CBC ciphertext | HMAC-SHA256(32) over everything before it.
# Keys: PBKDF2-SHA256, 200,000 rounds, from your backup password -> 32-byte AES key + 32-byte HMAC key.
# The password is read from stdin (never from the command line, so it doesn't show up in process lists).
param([Parameter(Mandatory)][ValidateSet('encrypt', 'decrypt')][string]$Mode,
      [Parameter(Mandatory)][string]$In, [Parameter(Mandatory)][string]$Out)
$ErrorActionPreference = 'Stop'
$password = [Console]::In.ReadLine()
if (-not $password) { Write-Error 'no password'; exit 2 }
$pw = [Text.Encoding]::UTF8.GetBytes($password)
$magic = [Text.Encoding]::ASCII.GetBytes('SSBK1')

function Get-Keys([byte[]]$salt) {
  $kdf = New-Object Security.Cryptography.Rfc2898DeriveBytes($pw, $salt, 200000, [Security.Cryptography.HashAlgorithmName]::SHA256)
  $k = $kdf.GetBytes(64); $kdf.Dispose()
  return , @($k[0..31], $k[32..63])
}

if ($Mode -eq 'encrypt') {
  $plain = [IO.File]::ReadAllBytes($In)
  $salt = New-Object byte[] 16; $iv = New-Object byte[] 16
  $rng = [Security.Cryptography.RandomNumberGenerator]::Create(); $rng.GetBytes($salt); $rng.GetBytes($iv)
  $keys = Get-Keys $salt
  $aes = [Security.Cryptography.Aes]::Create(); $aes.KeySize = 256; $aes.Mode = 'CBC'; $aes.Padding = 'PKCS7'
  $aes.Key = [byte[]]$keys[0]; $aes.IV = $iv
  $cipher = $aes.CreateEncryptor().TransformFinalBlock($plain, 0, $plain.Length)
  $body = New-Object IO.MemoryStream
  $body.Write($magic, 0, 5); $body.Write($salt, 0, 16); $body.Write($iv, 0, 16); $body.Write($cipher, 0, $cipher.Length)
  $hmac = New-Object Security.Cryptography.HMACSHA256(, [byte[]]$keys[1])
  $tag = $hmac.ComputeHash($body.ToArray())
  $body.Write($tag, 0, 32)
  [IO.File]::WriteAllBytes($Out, $body.ToArray())
  'ok'
} else {
  $all = [IO.File]::ReadAllBytes($In)
  if ($all.Length -lt 69 -or [Text.Encoding]::ASCII.GetString($all, 0, 5) -ne 'SSBK1') { Write-Error 'not a Secretary backup file'; exit 3 }
  $salt = $all[5..20]; $iv = $all[21..36]
  $keys = Get-Keys ([byte[]]$salt)
  $hmac = New-Object Security.Cryptography.HMACSHA256(, [byte[]]$keys[1])
  $tag = $hmac.ComputeHash($all, 0, $all.Length - 32)
  $given = $all[($all.Length - 32)..($all.Length - 1)]
  if ([Convert]::ToBase64String($tag) -ne [Convert]::ToBase64String([byte[]]$given)) { Write-Error 'wrong password, or the file is damaged'; exit 4 }
  $aes = [Security.Cryptography.Aes]::Create(); $aes.KeySize = 256; $aes.Mode = 'CBC'; $aes.Padding = 'PKCS7'
  $aes.Key = [byte[]]$keys[0]; $aes.IV = [byte[]]$iv
  $plain = $aes.CreateDecryptor().TransformFinalBlock($all, 37, $all.Length - 37 - 32)
  [IO.File]::WriteAllBytes($Out, $plain)
  'ok'
}
