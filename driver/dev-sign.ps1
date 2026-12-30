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
function Import-DevCert([string]$Store) {
    Import-Certificate -FilePath $cer -CertStoreLocation "Cert:\LocalMachine\$Store" | Out-Null
}
try {
    Import-DevCert TrustedPublisher
    Import-DevCert Root
}
catch {
    # Some debloated/custom Windows images ship broken ACLs on the
    # machine certificate stores, so imports fail with Access Denied
    # even for administrators (seen on a real machine). Repair the
    # ACLs best-effort, retry, then fall back to certutil.
    Write-Host "Trust import failed - repairing certificate-store ACLs and retrying..."
    $admins = New-Object System.Security.Principal.NTAccount('Administrators')
    foreach ($sub in @('SystemCertificates', 'SystemCertificates\Root', 'SystemCertificates\TrustedPublisher')) {
        $rp = "Registry::HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\$sub"
        if (Test-Path $rp) {
            try {
                $acl = Get-Acl $rp
                $acl.SetOwner($admins)
                $acl.AddAccessRule((New-Object System.Security.AccessControl.RegistryAccessRule(
                    $admins, [System.Security.AccessControl.RegistryRights]::FullControl,
                    [System.Security.AccessControl.InheritanceFlags]'ContainerInherit,ObjectInherit',
                    [System.Security.AccessControl.PropagationFlags]::None,
                    [System.Security.AccessControl.AccessControlType]::Allow)))
                Set-Acl -Path $rp -AclObject $acl
            }
            catch { Write-Warning "ACL repair skipped for ${sub}: $($_.Exception.Message)" }
        }
    }
    try {
        Import-DevCert TrustedPublisher
        Import-DevCert Root
    }
    catch {
        Write-Host "Import-Certificate still failing - trying certutil..."
        & certutil.exe -addstore -f TrustedPublisher $cer | Out-Null
        & certutil.exe -addstore -f Root $cer | Out-Null
    }
    $trusted = Get-ChildItem 'Cert:\LocalMachine\TrustedPublisher' -ErrorAction SilentlyContinue |
        Where-Object { $_.Thumbprint -eq $cert.Thumbprint }
    if (-not $trusted) {
        throw "Dev certificate could not be trusted on this machine (machine store import denied). Check cert-store permissions under HKLM\SOFTWARE\Microsoft\SystemCertificates."
    }
}

$signtool = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\signtool.exe" -ErrorAction SilentlyContinue |
            Sort-Object FullName -Descending | Select-Object -First 1
if (-not $signtool) { throw "signtool.exe not found - install the Windows SDK (comes with the WDK)." }

& $signtool.FullName sign /v /s My /n "ExtremeAppPlayer Dev Test" /fd SHA256 $SysPath
if ($LASTEXITCODE -ne 0) { throw "signtool failed with exit code $LASTEXITCODE" }
Write-Host "Signed (dev test certificate): $SysPath"
