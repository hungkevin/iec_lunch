# Store iService account password (DPAPI CurrentUser encrypted) for the 20:00 shooter.
#
# Run this YOURSELF once in a PowerShell window:
#   cd C:\work\iec_lunch
#   pwsh -File .\set_credentials.ps1
#
# The password is typed into a hidden prompt (never echoed, never logged, never on
# a command line). It is stored AES-encrypted via Windows DPAPI scoped to YOUR user
# account, so the file is useless if copied to another machine / another Windows user.
#
# Output: config\credentials.dpapi.json  { uid, pwd_dpapi_b64, created_at, host, user }

[CmdletBinding()]
param(
    [string]$Uid = "IEC840864"
)

$ErrorActionPreference = "Stop"
try { Add-Type -AssemblyName System.Security -ErrorAction SilentlyContinue } catch { }

Write-Host ""
Write-Host "=== iService 訂餐憑證設定 ===" -ForegroundColor Cyan
Write-Host "帳號 (uid): $Uid"
Write-Host "請輸入密碼 (輸入時不會顯示):" -ForegroundColor Yellow
$sec = Read-Host -AsSecureString
if ($null -eq $sec -or $sec.Length -eq 0) {
    Write-Host "[X] 未輸入密碼，中止。" -ForegroundColor Red
    exit 1
}

$bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
try {
    $plain = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)

    # sanity: reject accidental leading/trailing spaces
    if ($plain -ne $plain.Trim()) {
        Write-Host "[!] 警告: 密碼前後有空白字元，可能是誤貼。仍照原樣儲存。" -ForegroundColor Yellow
    }

    $bytes = [Text.Encoding]::UTF8.GetBytes($plain)
    $enc = [Security.Cryptography.ProtectedData]::Protect(
        $bytes, $null, [Security.Cryptography.DataProtectionScope]::CurrentUser)
    $b64 = [Convert]::ToBase64String($enc)
}
finally {
    if ($bstr -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
    if ($plain) { $plain = $null }
    [GC]::Collect()
}

$obj = [ordered]@{
    uid             = $Uid.ToUpper()
    pwd_dpapi_b64   = $b64
    created_at      = (Get-Date).ToString("o")
    host            = $env:COMPUTERNAME
    user            = $env:USERNAME
    scheme          = "DPAPI-CurrentUser"
}
$out = Join-Path $PSScriptRoot "config\credentials.dpapi.json"
New-Item -ItemType Directory -Force -Path (Split-Path $out -Parent) | Out-Null
$obj | ConvertTo-Json | Set-Content -Path $out -Encoding UTF8

# lock the file down to the current user only
try {
    icacls $out /inheritance:r /grant:r "$($env:USERNAME):(F)" | Out-Null
} catch { }

Write-Host ""
Write-Host "[OK] 已加密儲存: $out" -ForegroundColor Green
Write-Host "     只有 Windows 使用者 '$($env:USERNAME)' 能解密。" -ForegroundColor Gray
Write-Host "     刪除方式: Remove-Item '$out'" -ForegroundColor Gray