<#
Build the Windows installer for Grove. Run on a Windows machine with internet access.

  powershell -ExecutionPolicy Bypass -File build-windows.ps1 -Archive grove-1.0.0.tar.gz -Version 1.0.0

Needs: Inno Setup 6 (ISCC.exe). Downloads: the official Python embeddable package and get-pip.py
(python.org, bootstrap.pypa.io), and the pinned Python packages from PyPI.

Output: dist\GroveSetup-<version>.exe

Limits (see README): voice output (aplay) and updates are not available on Windows yet. Pass -GroveExe
to bundle the native decoder built by CI; the bundled models need it.
#>
param(
  [Parameter(Mandatory=$true)] [string]$Archive,
  [Parameter(Mandatory=$true)] [string]$Version,
  [string]$PythonVersion = '3.11.9',
  [string]$GroveExe = '',
  [string]$Iscc = 'C:\Program Files (x86)\Inno Setup 6\ISCC.exe'
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$staging = Join-Path $here 'staging'
$dist = Join-Path $here 'dist'
# Preflight before replacing a previous staging tree.
if ($env:OS -ne 'Windows_NT' -or -not [Environment]::Is64BitOperatingSystem) { throw '64-bit Windows is required' }
if ($Version -notmatch '^\d+\.\d+\.\d+$') { throw 'Version must be MAJOR.MINOR.PATCH' }
if (-not (Test-Path $Iscc)) { throw "Inno Setup 6 not found at $Iscc" }
if (-not (Test-Path $Archive)) { throw "No such archive: $Archive" }
if (-not (Get-Command tar.exe -ErrorAction SilentlyContinue)) { throw 'Windows tar.exe is required' }
if ($GroveExe -and -not (Test-Path $GroveExe)) { throw "No decoder to bundle: $GroveExe" }
$drive = Get-PSDrive -Name ([System.IO.Path]::GetPathRoot($here).Substring(0,1))
if ($drive.Free -lt 6GB) { throw 'At least 6 GiB free space is required for the Windows build' }
foreach ($hostName in @('www.python.org','bootstrap.pypa.io','pypi.org','cdn.playwright.dev','registry.npmjs.org')) {
  [System.Net.Dns]::GetHostAddresses($hostName) | Out-Null
}
New-Item -ItemType Directory -Force -Path $dist | Out-Null
$buildLog = Join-Path $dist ('build-' + $Version + '-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.log')
Start-Transcript -Path $buildLog
try {
Remove-Item -Recurse -Force $staging -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force -Path "$staging\app", "$staging\python" | Out-Null

# 1. The app: extract the release archive (tar.gz; Windows 10+ includes tar.exe).
tar -xzf $Archive -C "$staging\app"
if ($LASTEXITCODE -ne 0) { throw "Release extraction failed" }
if (-not (Test-Path "$staging\app\dashboard.py")) { throw 'the archive does not contain dashboard.py' }
Set-Content -Path "$staging\app\VERSION" -Value $Version -Encoding ASCII
# 1b. The native decoder, when the build produced one. Without it the bundled
# .grove models cannot run and the app uses Ollama instead.
if ($GroveExe) {
  Copy-Item $GroveExe (Join-Path "$staging\app" 'grove.exe')
  if ((Get-Item (Join-Path "$staging\app" 'grove.exe')).Length -lt 100000) { throw 'The bundled decoder is implausibly small' }
}

# 2. Python: the official embeddable package (no system-wide install).
$pyZip = Join-Path $staging "python-$PythonVersion-embed.zip"
Invoke-WebRequest -Uri "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-embed-amd64.zip" -OutFile $pyZip
Expand-Archive -Path $pyZip -DestinationPath "$staging\python" -Force
$major = ($PythonVersion -split '\.')[0..1] -join ''
# Enable site-packages so pip-installed packages are found, and put the app folder on the path.
$pth = Get-ChildItem "$staging\python" -Filter "python$major._pth" | Select-Object -First 1
(Get-Content $pth.FullName) -replace '^#import site', 'import site' | Set-Content $pth.FullName -Encoding ASCII
Add-Content $pth.FullName -Value '..\app'

# 3. pip and the shared runtime requirements (including local OCR and Playwright).
Invoke-WebRequest -Uri 'https://bootstrap.pypa.io/get-pip.py' -OutFile "$staging\get-pip.py"
& "$staging\python\python.exe" "$staging\get-pip.py" --no-warn-script-location
if ($LASTEXITCODE -ne 0) { throw "pip bootstrap failed" }
& "$staging\python\python.exe" -m pip install --no-warn-script-location -r "$staging\app\requirements.txt"
if ($LASTEXITCODE -ne 0) { throw "Runtime dependency installation failed" }

# Embedded GGUF chat with no Ollama: pinned llama.cpp runtime (the GitHub
# release wheel — PyPI carries only the sdist, which cannot build in the
# embeddable tree), then the sha256-verified Qwen3-0.6B GGUF (fetch09
# reassembles the pinned npm parts with curl) that discover() registers
# when llama_cpp imports. The bundled .grove models remain the
# zero-dependency fallback.
if ($PythonVersion -notlike '3.11.*') { throw "Embedded GGUF wheel is cp311; build with Python 3.11.x (got $PythonVersion)" }
$llamaWheel = Join-Path $staging "llama_cpp_python-0.3.19-cp311-cp311-win_amd64.whl"
Invoke-WebRequest -Uri "https://github.com/abetlen/llama-cpp-python/releases/download/v0.3.19/llama_cpp_python-0.3.19-cp311-cp311-win_amd64.whl" -OutFile $llamaWheel
& "$staging\python\python.exe" -m pip install --no-warn-script-location $llamaWheel
if ($LASTEXITCODE -ne 0) { throw "llama-cpp-python installation failed" }
& "$staging\python\python.exe" "$staging\app\fetch09.py" 2>&1 | ForEach-Object { Write-Host $_ }
if ($LASTEXITCODE -ne 0) { throw "Embedded Qwen GGUF download failed (see output above)" }

# Bundle the matching browser so the installed app needs no first-run download.
# Keep it outside Python/app; the launcher selects the relocated installed path.
$previousBrowsersPath = $env:PLAYWRIGHT_BROWSERS_PATH
try {
  $env:PLAYWRIGHT_BROWSERS_PATH = "$staging\browsers"
  & "$staging\python\python.exe" -m playwright install chromium
  if ($LASTEXITCODE -ne 0) { throw "Chromium download failed" }
  & "$staging\python\python.exe" "$staging\app\research_runtime_setup.py"
  if ($LASTEXITCODE -ne 0) { throw "OCR/browser readiness check failed" }
} finally {
  $env:PLAYWRIGHT_BROWSERS_PATH = $previousBrowsersPath
}

# 4. Settings template, placed where the app reads it (app\settings.json). Installed only if missing.
Copy-Item "$here\settings.template.json" "$staging\settings.json"

# 5. Launchers: start the console, start it with the low-power profile, start
# it in its own app window, or run the resource report. Each is a plain .cmd
# next to the bundled Python.
Copy-Item "$here\Grove.cmd" "$staging\Grove.cmd"
Copy-Item "$here\Grove (low power).cmd" "$staging\Grove (low power).cmd"
Copy-Item "$here\Grove app.cmd" "$staging\Grove app.cmd"
Copy-Item "$here\Grove doctor.cmd" "$staging\Grove doctor.cmd"

# 6. Compile the installer.
& $Iscc "/DAppVersion=$Version" "/DStaging=$staging" (Join-Path $here 'grove.iss')
if ($LASTEXITCODE -ne 0) { throw "ISCC failed with exit code $LASTEXITCODE" }
Write-Host "Built $dist\GroveSetup-$Version.exe"

} finally {
  Stop-Transcript
  Write-Host "Build log: $buildLog"
}
