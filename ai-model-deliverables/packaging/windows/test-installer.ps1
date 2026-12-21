<# Destructive only inside the supplied scratch directory on a Windows CI runner.
   Exercises install, installed dashboard, upgrade over user files, and uninstall.
   This is a pre-release check, not proof that all features work on Windows. #>
param(
  [Parameter(Mandatory=$true)] [string]$Installer,
  [Parameter(Mandatory=$true)] [string]$PreviousInstaller,
  [Parameter(Mandatory=$true)] [string]$Scratch
)
$ErrorActionPreference = 'Stop'
$Installer = (Resolve-Path $Installer).Path
$PreviousInstaller = (Resolve-Path $PreviousInstaller).Path
$Scratch = [IO.Path]::GetFullPath($Scratch)
if (Test-Path $Scratch) { throw "Scratch directory must not exist: $Scratch" }
New-Item -ItemType Directory -Path $Scratch | Out-Null
$install = Join-Path $Scratch 'Grove'
$app = Join-Path $install 'app'
$arguments = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-', "/DIR=`"$install`"")
function Install-Grove([string]$exe) {
  $p = Start-Process -FilePath $exe -ArgumentList $arguments -Wait -PassThru
  if ($p.ExitCode -ne 0) { throw "Installer exit code: $($p.ExitCode)" }
}
function Run-Dashboard {
  $proc = Start-Process -FilePath (Join-Path $install 'python\python.exe') -ArgumentList 'dashboard.py' `
    -WorkingDirectory $app -PassThru -RedirectStandardOutput (Join-Path $Scratch 'dashboard.out') `
    -RedirectStandardError (Join-Path $Scratch 'dashboard.err')
  try {
    $status = $null
    for ($n = 0; $n -lt 60; $n++) {
      if ($proc.HasExited) { throw "Dashboard exited. $(Get-Content (Join-Path $Scratch 'dashboard.err') -Raw)" }
      try { $status = Invoke-RestMethod -Uri 'http://127.0.0.1:8080/status' -TimeoutSec 2; break }
      catch { Start-Sleep -Seconds 1 }
    }
    if (-not $status) { throw "Dashboard did not start. $(Get-Content (Join-Path $Scratch 'dashboard.err') -Raw)" }
    if (-not $status.windows_limitations) { throw 'Windows capability flag not returned' }
    $page = Invoke-WebRequest -Uri 'http://127.0.0.1:8080/' -TimeoutSec 5
    if ($page.Content -notmatch 'windowsNotice') { throw 'Windows limitations notice missing' }
    # Exercise the installed HTTP upload path and the actual Windows parser job.
    $upload = [Text.Encoding]::UTF8.GetBytes(('A small garden grows in spring. ' * 50))
    $book = Invoke-RestMethod -Uri 'http://127.0.0.1:8080/book' -Method Post -ContentType 'application/octet-stream' `
      -Headers @{'X-Pi'='1'; 'X-Session'='installer-test'; 'X-Book'='garden.txt'} -Body $upload -TimeoutSec 15
    if (-not $book.job) { throw 'Book upload did not start a job' }
    $bookStatus = $null
    for ($n = 0; $n -lt 60; $n++) {
      $payload = @{action='bookJob'; session='installer-test'; job=$book.job} | ConvertTo-Json -Compress
      $bookStatus = Invoke-RestMethod -Uri 'http://127.0.0.1:8080/api' -Method Post -ContentType 'application/json' `
        -Headers @{'X-Pi'='1'} -Body $payload -TimeoutSec 5
      if ($bookStatus.state -eq 'done') { break }
      Start-Sleep -Seconds 1
    }
    if (-not $bookStatus -or $bookStatus.state -ne 'done' -or $bookStatus.error) {
      throw "Book import failed: $($bookStatus | ConvertTo-Json -Compress)"
    }
    try {
      Invoke-RestMethod -Uri 'http://127.0.0.1:8080/api' -Method Post -ContentType 'application/json' `
        -Headers @{'X-Pi'='1'} -Body '{"action":"codeInfo","session":"ci"}' | Out-Null
      throw 'Coding workspace unexpectedly accepted on Windows'
    } catch {
      if ($_.Exception.Response.StatusCode.value__ -ne 400) { throw }
    }
  } finally {
    if (-not $proc.HasExited) { Stop-Process -Id $proc.Id -Force; $proc.WaitForExit() }
  }
}
# Start with the actual previous public installer, not a synthetic old tree.
Install-Grove $PreviousInstaller
# Owner files are created after the first install, as in an existing install.
New-Item -ItemType Directory -Force -Path (Join-Path $app 'grove-data') | Out-Null
$db = Join-Path $app 'assistant.db'
& (Join-Path $install 'python\python.exe') -c "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); c.execute('create table upgrade_sentinel(value text)'); c.execute('insert into upgrade_sentinel values (?)', ('owner data',)); c.commit(); c.close()" $db
if ($LASTEXITCODE -ne 0) { throw 'Could not create owner database fixture' }
$settings = Join-Path $app 'settings.json'
$settingsBytes = [IO.File]::ReadAllBytes($settings)
[IO.File]::WriteAllText((Join-Path $app 'grove-data\owner-sentinel.txt'), 'owner document')
[IO.File]::WriteAllText((Join-Path $app 'conversations.jsonl'), 'owner conversation')
$hash = (Get-FileHash $db -Algorithm SHA256).Hash
Install-Grove $Installer
if ([Convert]::ToBase64String([IO.File]::ReadAllBytes($settings)) -ne [Convert]::ToBase64String($settingsBytes)) { throw 'Settings changed during upgrade' }
if ((Get-FileHash $db -Algorithm SHA256).Hash -ne $hash) { throw 'Database changed during upgrade' }
if ((Get-Content (Join-Path $app 'grove-data\owner-sentinel.txt') -Raw) -ne 'owner document') { throw 'Document changed during upgrade' }
if ((Get-Content (Join-Path $app 'conversations.jsonl') -Raw) -ne 'owner conversation') { throw 'Conversation changed during upgrade' }
Run-Dashboard
# A second pass checks reinstall as well as upgrade from the previous release.
$hash = (Get-FileHash $db -Algorithm SHA256).Hash
Install-Grove $Installer
if ((Get-FileHash $db -Algorithm SHA256).Hash -ne $hash) { throw 'Database changed during reinstall' }
if ([Convert]::ToBase64String([IO.File]::ReadAllBytes($settings)) -ne [Convert]::ToBase64String($settingsBytes)) { throw 'Settings changed during reinstall' }
Run-Dashboard
$uninstaller = Join-Path $install 'unins000.exe'
$p = Start-Process -FilePath $uninstaller -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART' -Wait -PassThru
if ($p.ExitCode -ne 0) { throw "Uninstaller exit code: $($p.ExitCode)" }
foreach ($path in @($settings, $db, (Join-Path $app 'grove-data\owner-sentinel.txt'), (Join-Path $app 'conversations.jsonl'))) {
  if (-not (Test-Path $path)) { throw "Uninstall removed owner data: $path" }
}
Write-Host 'Windows install, startup, upgrade preservation and uninstall checks passed.'
