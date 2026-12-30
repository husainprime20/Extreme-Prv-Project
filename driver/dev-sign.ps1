# dev-sign.ps1 - create (once) a local dev code-signing certificate,
# trust it on THIS machine only, and test-sign the M0 driver.
# DEV ONLY: this is for test-signing mode on your own PC. It is NOT a
# production signature - end users need EV + WHQL (see README.md M4).
param([Parameter(Mandatory = $true)][string]$SysPath)

$ErrorActionPreference = 'Stop'
$subject = "CN=ExtremeAppPlayer Dev Test"

$cert = Get-ChildItem Cert:\CurrentUser\My -ErrorAction SilentlyContinue |
        Where-Object { $_.Subject -eq $subject } | Select-Object -First 1
if (-not $cert) {
    Write-Host "Creating dev certificate: $subject"
    $cert = New-SelfSignedCertificate -Type CodeSigningCert -Subject $subject `
        -KeyUsage DigitalSignature -CertStoreLocation Cert:\CurrentUser\My `
        -NotAfter (Get-Date).AddYears(3)
}

$cer = Join-Path $env:TEMP "extreme-dev.cer"
Export-Certificate -Cert $cert -FilePath $cer -Force | Out-Null
# Trust on this machine only (required for test-signed driver loading).
Import-Certificate -FilePath $cer -CertStoreLocation Cert:\LocalMachine\TrustedPublisher | Out-Null
Import-Certificate -FilePath $cer -CertStoreLocation Cert:\LocalMachine\Root | Out-Null

$signtool = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\signtool.exe" -ErrorAction SilentlyContinue |
            Sort-Object FullName -Descending | Select-Object -First 1
if (-not $signtool) { throw "signtool.exe not found - install the Windows SDK (comes with the WDK)." }

& $signtool.FullName sign /v /s My /n "ExtremeAppPlayer Dev Test" /fd SHA256 $SysPath
if ($LASTEXITCODE -ne 0) { throw "signtool failed with exit code $LASTEXITCODE" }
Write-Host "Signed (dev test certificate): $SysPath"
