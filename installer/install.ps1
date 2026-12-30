# Tone Wizard installer for Windows. Start it with install.bat (double-click).
# Options:  install.bat -Dir D:\ToneWizard -Model small -Yes
param([string]$Dir = "", [string]$Model = "", [switch]$Yes)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}
$Repo   = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$PyTag  = '20261123'; $PyVer = '3.13.18'
$PyFile = "cpython-$PyVer+$PyTag-x86_64-pc-windows-msvc-install_only.tar.gz"
$PySha  = '15ed701bae38157e36fbbc9f1cfcb144dd2b49868e962a055235a3d72fa30212'
$PyUrl  = "https://github.com/astral-sh/python-build-standalone/releases/download/$PyTag/" + $PyFile.Replace('+', '%2B')

function Say($t)  { Write-Host "  $t" }
function Warn($t) { Write-Host "  ! $t" -ForegroundColor Yellow }
function Die($t)  { Write-Host "  x $t" -ForegroundColor Red; if (-not $Yes) { Read-Host "  Press Enter to close" | Out-Null }; exit 1 }

if (-not [Environment]::Is64BitOperatingSystem -or $env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { Die "Tone Wizard needs a 64-bit Intel or AMD PC." }
if ([Environment]::OSVersion.Version.Build -lt 17763) { Die "Windows 10 version 1809 or newer is needed." }
if (-not (Get-Command tar.exe -ErrorAction SilentlyContinue)) { Die "tar.exe is missing (it comes with Windows 10 and 11)." }
if (-not (Test-Path (Join-Path $Repo 'installer\setup.py'))) { Die "Files are missing. Unzip the whole download first, then double-click install.bat in the unzipped folder." }

# The AI engine is built with Microsoft's Visual C++ runtime
$vc = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64' -ErrorAction SilentlyContinue
if (-not ($vc -and $vc.Installed -eq 1 -and [int]$vc.Minor -ge 40)) {
    Say "The AI engine needs Microsoft's Visual C++ runtime, which is missing or old on this PC."
    $a = if ($Yes) { 'y' } else { Read-Host "  Install it from Microsoft now? Windows will ask for permission. (Y/n)" }
    if ($a -notmatch '^[nN]') {
        try {
            $exe = Join-Path $env:TEMP 'vc_redist.x64.exe'
            Invoke-WebRequest 'https://aka.ms/vs/17/release/vc_redist.x64.exe' -OutFile $exe -UseBasicParsing
            $sig = Get-AuthenticodeSignature $exe
            if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'Microsoft Corporation') { throw "its signature is not from Microsoft" }
            $p = Start-Process $exe -ArgumentList '/install', '/quiet', '/norestart' -Verb RunAs -Wait -PassThru
            if ($p.ExitCode -notin 0, 1638, 3010) { throw "exit code $($p.ExitCode)" }
            Say "+ Visual C++ runtime installed"
        } catch { Warn "The runtime was not installed ($_). The AI engine may not start without it." }
        finally { Remove-Item (Join-Path $env:TEMP 'vc_redist.x64.exe') -ErrorAction SilentlyContinue }
    }
}

$cache = Join-Path $env:LOCALAPPDATA 'ToneWizard-installer'
New-Item -ItemType Directory -Force $cache | Out-Null
$arch = Join-Path $cache $PyFile
if (-not ((Test-Path $arch) -and (Get-FileHash $arch -Algorithm SHA256).Hash -eq $PySha)) {
    Say "Getting a private copy of Python (nothing is installed on your system)..."
    try { Invoke-WebRequest $PyUrl -OutFile "$arch.part" -UseBasicParsing } catch { Die "Download failed: $_" }
    if ((Get-FileHash "$arch.part" -Algorithm SHA256).Hash -ne $PySha) { Remove-Item "$arch.part"; Die "The download arrived damaged. Run me again." }
    Move-Item "$arch.part" $arch -Force
}
$tmp = Join-Path $env:TEMP ('tonewizard-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Force $tmp | Out-Null
& tar.exe -xzf $arch -C $tmp
if ($LASTEXITCODE) { Die "Python could not be unpacked." }
New-Item -ItemType File (Join-Path $tmp 'PORTABLE') | Out-Null

$pyArgs = @('-I', '-B', '-X', 'utf8', (Join-Path $Repo 'installer\setup.py'), '--no-start')
if ($Dir)   { $pyArgs += @('--dir', $Dir.TrimEnd('\')) }
if ($Model) { $pyArgs += @('--model', $Model) }
if ($Yes)   { $pyArgs += '--yes' }
& (Join-Path $tmp 'python\python.exe') @pyArgs
$rc = $LASTEXITCODE
Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
if ($rc -eq 3) { exit 0 }          # quit or removed
if ($rc) { Die "The installation did not finish. Run install.bat again; it continues where it stopped." }
$last = Join-Path $cache 'last-install'
if (-not $Yes -and (Test-Path $last)) {
    $start = Join-Path (Get-Content $last -Raw -Encoding UTF8).Trim() 'Tone Wizard.bat'
    if ((Test-Path $start) -and (Read-Host "  Start Tone Wizard now? (Y/n)") -notmatch '^[nN]') { Start-Process -FilePath $start }
}
