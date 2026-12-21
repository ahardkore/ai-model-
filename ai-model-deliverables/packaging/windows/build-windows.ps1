<#
Build the Windows installer for Grove. Run on a Windows machine with internet access.

  powershell -ExecutionPolicy Bypass -File build-windows.ps1 -Archive grove-1.0.0.tar.gz -Version 1.0.0

Needs: Inno Setup 6 (ISCC.exe). Downloads: the official Python embeddable package and get-pip.py
(python.org, bootstrap.pypa.io), and the pinned Python packages from PyPI.

Output: dist\GroveSetup-<version>.exe

Limits (see README): voice output (aplay) and updates are not available on Windows yet, and the native
engine is not built here. The app runs with the Python engine.
#>
param(
  [Parameter(Mandatory=$true)] [string]$Archive,
  [Parameter(Mandatory=$true)] [string]$Version,
  [string]$PythonVersion = '3.11.9',
  [string]$Iscc = 'C:\Program Files (x86)\Inno Setup 6\ISCC.exe'
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$staging = Join-Path $here 'staging'
$dist = Join-Path $here 'dist'
Remove-Item -Recurse -Force $staging -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path "$staging\app", "$staging\python", $dist | Out-Null

if (-not (Test-Path $Iscc)) { throw "Inno Setup 6 not found at $Iscc (install it, or pass -Iscc)" }
if (-not (Test-Path $Archive)) { throw "no such archive: $Archive" }

# 1. The app: extract the release archive (tar.gz; Windows 10+ includes tar.exe).
tar -xzf $Archive -C "$staging\app"
if ($LASTEXITCODE -ne 0) { throw "Archive extraction failed: $LASTEXITCODE" }
if (-not (Test-Path "$staging\app\dashboard.py")) { throw 'the archive does not contain dashboard.py' }
# No owner data may be embedded in the code tree: the installer overwrites
# staged files on upgrade and registers them for uninstall.
foreach ($item in @('settings.json', 'assistant.db', 'packs.db', 'grove-data', 'models', 'data', 'training.log', 'conversations.jsonl', 'settings_changes.log')) {
  if (Test-Path (Join-Path "$staging\app" $item)) { throw "Archive contains user-data path: $item" }
}
foreach ($item in @('windows_support.py', 'dashboard.html', 'grove_update.py')) {
  if (-not (Test-Path (Join-Path "$staging\app" $item))) { throw "Archive missing required file: $item" }
}
Set-Content -Path "$staging\app\VERSION" -Value $Version -Encoding ASCII

# 2. Python: the official embeddable package (no system-wide install).
$pyZip = Join-Path $staging "python-$PythonVersion-embed.zip"
Invoke-WebRequest -Uri "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-embed-amd64.zip" -OutFile $pyZip
Expand-Archive -Path $pyZip -DestinationPath "$staging\python" -Force
$major = ($PythonVersion -split '\.')[0..1] -join ''
# Enable site-packages so pip-installed packages are found, and put the app folder on the path.
$pth = Get-ChildItem "$staging\python" -Filter "python$major._pth" | Select-Object -First 1
(Get-Content $pth.FullName) -replace '^#import site', 'import site' | Set-Content $pth.FullName -Encoding ASCII
Add-Content $pth.FullName -Value '..\app'

# 3. pip and the pinned packages (same pins as install-pi.sh).
Invoke-WebRequest -Uri 'https://bootstrap.pypa.io/get-pip.py' -OutFile "$staging\get-pip.py"
& "$staging\python\python.exe" "$staging\get-pip.py" --no-warn-script-location
if ($LASTEXITCODE -ne 0) { throw "pip bootstrap failed: $LASTEXITCODE" }
$pins = @('numpy<2', 'pypdf>=6,<8', 'sympy==1.14.0', 'periodictable==2.0.2', 'pint==0.25.2')
& "$staging\python\python.exe" -m pip install --no-warn-script-location @pins
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed: $LASTEXITCODE" }

# 4. Settings template, placed where the app reads it (app\settings.json). Installed only if missing.
Copy-Item "$here\settings.template.json" "$staging\settings.json"

# 5. Launcher: start the console and open it in the browser.
Copy-Item "$here\Grove.cmd" "$staging\Grove.cmd"

# 6. Compile the installer.
& $Iscc "/DAppVersion=$Version" "/DStaging=$staging" (Join-Path $here 'grove.iss')
if ($LASTEXITCODE -ne 0) { throw "ISCC failed with exit code $LASTEXITCODE" }
Write-Host "Built $dist\GroveSetup-$Version.exe"
