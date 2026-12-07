<#
.SYNOPSIS
    Minimal-deploy an isolated Windows DDS target for DWG testing.

.DESCRIPTION
    Phases:
      1. Environment/path checks
      2. Optional minimal runtime deployment of a verified DDS release
      3. Runtime directory naming migration and strict layout control
      4. Production config/env update (only DWG paths)
      4. Service start + readiness
      5. Corpus inventory
      6. Sidecar smoke (audit/meta/scene)
      7. API/browser smoke hooks
      8. Optional full corpus audit

    Minimal deployment copies only run.py, requirements, dds_core,
    dds_web, dds_assets, dds_docs and the DWG sidecar. It does not
    copy docs/deploy/scripts/tools sources/tests.

    This script does NOT create a backup/snapshot and does NOT verify
    network isolation: those are assumed already done. It also does not
    create config.json backups.

.PARAMETER DdsRoot
    Production DDS root, for example C:\DDS\app.

.PARAMETER CorpusRoot
    Read-only DWG corpus root.

.PARAMETER ServiceName
    Optional DDS Windows service name. By default the script detects
    the running DDS service/task/process automatically.

.PARAMETER ReleaseZip
    Release zip produced by tools/dds_release.py build.

.PARAMETER MetricsRoot
    Writable directory outside the corpus.

.PARAMETER Port
    DDS HTTP port. 0 = read from config.

.PARAMETER DocId
    Optional DWG document id for API smoke.

.PARAMETER StartMode
    Auto | Service | Task | Process. Auto detects a service first,
    then a scheduled task, then a running process. Auto is default.

    Detection order:
      1. -ServiceName exact Name/DisplayName (if supplied)
      2. running DDS process -> Win32_Service.ProcessId
      3. service whose PathName/Name/DisplayName matches DDS root or DDS
      4. scheduled task whose action/task name matches DDS
      5. running manual process
      6. none -> after deploy start a manual process

.PARAMETER TaskName
    Optional scheduled task name if StartMode=Task.

.PARAMETER SkipDeploy
    Do not deploy; only prepare/inventory/smoke an already-updated target.

.PARAMETER FullAudit
    Run sidecar --audit for every DWG. Can take hours.

.PARAMETER AuditTimeoutSeconds
    Per-file sidecar audit timeout.

.PARAMETER OpenBrowser
    Start default browser with the DDS URL.

.EXAMPLE
    # Auto-detect service/task/process, no -ServiceName needed
    powershell -ExecutionPolicy Bypass -File .\target_prepare_windows.ps1 `
      -DdsRoot C:\DDS\app `
      -CorpusRoot D:\РД `
      -ReleaseZip C:\DDS\DDS_CUTOVER\dds-1.2.42.zip `
      -MetricsRoot C:\DDS-Test `
      -Port 8000

.EXAMPLE
    # Force task mode
    .\target_prepare_windows.ps1 `
      -DdsRoot C:\DDS\app -CorpusRoot D:\РД `
      -StartMode Task -TaskName dds_autorun `
      -SkipDeploy
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$DdsRoot,

    [Parameter(Mandatory = $true)]
    [string]$CorpusRoot,

    [string]$ServiceName = '',
    [ValidateSet('Auto', 'Service', 'Task', 'Process')]
    [string]$StartMode = 'Auto',
    [string]$TaskName = '',

    [string]$ReleaseZip = '',

    [string]$MetricsRoot = 'C:\DDS-Test',
    [int]$Port = 0,
    [string]$DocId = '',
    [string]$ExpectedSidecarSha256 = 'cbd9dfd15924552c49db57bc5986a00a44aeb81e8943653f5534e679d2e4df22',
    [string]$ExpectedReleaseSha256 = '',
    [switch]$SkipDeploy,
    [switch]$FullAudit,
    [int]$AuditTimeoutSeconds = 180,
    [switch]$OpenBrowser
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

$script:StartedAt = Get-Date
$script:Phase = 0
$script:ReleaseVersion = ''
$script:ReleaseSha = ''
$script:SidecarSha = ''
$script:AuditCsv = ''
$script:InventoryCsv = ''
$script:SummaryPath = ''

function Write-Phase {
    param([string]$Text)
    $script:Phase++
    Write-Host ''
    Write-Host ("[{0}] {1}" -f $script:Phase, $Text) -ForegroundColor Cyan
}

function Write-Ok {
    param([string]$Text)
    Write-Host ("  [OK] {0}" -f $Text) -ForegroundColor Green
}

function Write-Warn {
    param([string]$Text)
    Write-Host ("  [WARN] {0}" -f $Text) -ForegroundColor Yellow
}

function Fail {
    param([string]$Text)
    throw $Text
}

function Assert-Admin {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        Fail 'Run this script from an elevated PowerShell (Administrator).'
    }
}

function Assert-File {
    param([string]$Path, [string]$Label)
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        Fail ("{0} not found: {1}" -f $Label, $Path)
    }
}

function Assert-Dir {
    param([string]$Path, [string]$Label)
    if (-not (Test-Path -LiteralPath $Path -PathType Container)) {
        Fail ("{0} not found: {1}" -f $Label, $Path)
    }
}

function Get-Sha256 {
    param([string]$Path)
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Wait-HttpOk {
    param(
        [string]$Url,
        [int]$TimeoutSeconds = 90
    )
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    $lastError = $null
    while ((Get-Date) -lt $deadline) {
        try {
            $response = Invoke-RestMethod -Uri $Url -TimeoutSec 5
            return $response
        } catch {
            $lastError = $_.Exception.Message
            Start-Sleep -Seconds 2
        }
    }
    Fail ("HTTP did not become ready: {0} ({1})" -f $Url, $lastError)
}

function Write-Utf8NoBom {
    param([string]$Path, [string]$Content)
    $encoding = New-Object System.Text.UTF8Encoding($false)
    [IO.File]::WriteAllText($Path, $Content, $encoding)
}

function Get-ProcessPeakMb {
    param($Process)
    try {
        return [math]::Round($Process.PeakWorkingSet64 / 1MB, 1)
    } catch {
        return $null
    }
}

function Wait-ProcessWithPeak {
    param(
        $Process,
        [int]$TimeoutMilliseconds
    )
    $peak = 0
    $sw = [Diagnostics.Stopwatch]::StartNew()
    while (-not $Process.HasExited) {
        try {
            $Process.Refresh()
            if ($Process.WorkingSet64 -gt $peak) { $peak = $Process.WorkingSet64 }
        } catch { }
        if ($sw.ElapsedMilliseconds -ge $TimeoutMilliseconds) {
            try { $Process.Kill() } catch { }
            return [pscustomobject]@{
                TimedOut = $true
                PeakBytes = $peak
                ExitCode = $null
            }
        }
        Start-Sleep -Milliseconds 200
    }
    try {
        $Process.Refresh()
        if ($Process.WorkingSet64 -gt $peak) { $peak = $Process.WorkingSet64 }
        $exitCode = $Process.ExitCode
    } catch {
        $exitCode = $null
    }
    return [pscustomobject]@{
        TimedOut = $false
        PeakBytes = $peak
        ExitCode = $exitCode
    }
}

function Ensure-ConfigProperty {
    param(
        [object]$Object,
        [string]$Name,
        [object]$Value
    )
    if ($null -eq $Object.PSObject.Properties[$Name]) {
        $Object | Add-Member -NotePropertyName $Name -NotePropertyValue $Value -Force
    } else {
        $Object.$Name = $Value
    }
}

function Get-DdsProcesses {
    param([string]$Root)
    $all = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)
    foreach ($proc in $all) {
        if ($proc.ProcessId -eq $PID) { continue }
        $name = [string]$proc.Name
        $cmd = [string]$proc.CommandLine
        $exe = [string]$proc.ExecutablePath
        if ($name -notmatch '(?i)python|pythonw|uvicorn|waitress|dds') { continue }
        $matchesRoot = $false
        if ($Root -and $exe -and $exe.StartsWith($Root, [StringComparison]::OrdinalIgnoreCase)) {
            $matchesRoot = $true
        }
        $cmdContainsRoot = $false
        if ($Root -and $cmd -and $cmd.IndexOf($Root, [StringComparison]::OrdinalIgnoreCase) -ge 0) {
            $cmdContainsRoot = $true
        }
        if ($matchesRoot -or ($cmd -match '(?i)run\.py|uvicorn|waitress' -and $cmdContainsRoot)) {
            $proc
        }
    }
}

function Find-DdsService {
    param(
        [string]$Root,
        [string]$Preferred
    )
    $services = @(Get-CimInstance Win32_Service -ErrorAction SilentlyContinue)

    if ($Preferred) {
        $exact = $services | Where-Object { $_.Name -eq $Preferred } | Select-Object -First 1
        if ($null -ne $exact) { return $exact }
        $byDisplay = $services | Where-Object { $_.DisplayName -eq $Preferred } | Select-Object -First 1
        if ($null -ne $byDisplay) {
            Write-Warn ("service name '{0}' is a DisplayName; using Name '{1}'" -f $Preferred, $byDisplay.Name)
            return $byDisplay
        }
        Write-Warn ("service '{0}' not found; trying auto-detection" -f $Preferred)
    }

    $processes = @(Get-DdsProcesses -Root $Root)
    foreach ($proc in $processes) {
        $byProcess = $services | Where-Object { $_.ProcessId -eq $proc.ProcessId } | Select-Object -First 1
        if ($null -ne $byProcess) { return $byProcess }
    }

    $candidates = @($services | Where-Object {
        $path = [string]$_.PathName
        ($path -and $Root -and $path.IndexOf($Root, [StringComparison]::OrdinalIgnoreCase) -ge 0) -or
        ($path -match '(?i)run\.py|dds') -or
        ($_.Name -match '(?i)dds') -or
        ($_.DisplayName -match '(?i)dds')
    } | Sort-Object @{ Expression = { if ($_.State -eq 'Running') { 0 } else { 1 } } }, Name)

    if ($candidates.Count -gt 0) { return $candidates[0] }
    return $null
}

function Find-DdsTask {
    param(
        [string]$Root,
        [string]$PreferredTask
    )
    try {
        $tasks = @(Get-ScheduledTask -ErrorAction Stop)
    } catch {
        return $null
    }

    if ($PreferredTask) {
        $task = $tasks | Where-Object {
            $_.TaskName -eq $PreferredTask -or $_.TaskPath -eq $PreferredTask
        } | Select-Object -First 1
        if ($null -ne $task) { return $task }
    }

    $taskMatches = @()
    foreach ($task in $tasks) {
        if ($task.TaskName -match '(?i)dds|autorun|deep') {
            $taskMatches += $task
            continue
        }
        foreach ($action in @($task.Actions)) {
            if ($null -eq $action) { continue }
            $execute = ''
            $arguments = ''
            if ($null -ne $action.PSObject.Properties['Execute']) {
                $execute = [string]$action.Execute
            }
            if ($null -ne $action.PSObject.Properties['Arguments']) {
                $arguments = [string]$action.Arguments
            }
            $text = ('{0} {1}' -f $execute, $arguments)
            if ($text -match '(?i)run\.py|dds' -or
                ($Root -and $text.IndexOf($Root, [StringComparison]::OrdinalIgnoreCase) -ge 0)) {
                $taskMatches += $task
                break
            }
        }
    }
    if ($taskMatches.Count -eq 0) { return $null }
    return ($taskMatches | Sort-Object @{ Expression = { if ($_.State -eq 'Running') { 0 } else { 1 } } }, TaskName | Select-Object -First 1)
}

function Resolve-DdsRuntime {
    param(
        [string]$Root,
        [string]$PreferredService,
        [string]$PreferredTask,
        [string]$Mode
    )

    if ($Mode -ne 'Process') {
        if ($Mode -eq 'Task') {
            $task = Find-DdsTask -Root $Root -PreferredTask $PreferredTask
            if ($null -eq $task) { Fail 'DDS scheduled task not found.' }
            return [pscustomobject]@{
                Mode = 'Task'
                Name = $task.TaskName
                Path = $task.TaskPath
                State = [string]$task.State
                ProcessIds = @()
            }
        }

        $service = Find-DdsService -Root $Root -Preferred $PreferredService
        if ($null -eq $service -and $Mode -eq 'Service') {
            Fail 'DDS service was requested but not found.'
        }
        if ($null -ne $service) {
            return [pscustomobject]@{
                Mode = 'Service'
                Name = [string]$service.Name
                DisplayName = [string]$service.DisplayName
                State = [string]$service.State
                ProcessId = [int]$service.ProcessId
                Path = [string]$service.PathName
                ProcessIds = @()
            }
        }

        if ($Mode -ne 'Service') {
            $task = Find-DdsTask -Root $Root -PreferredTask $PreferredTask
            if ($null -ne $task) {
                return [pscustomobject]@{
                    Mode = 'Task'
                    Name = $task.TaskName
                    Path = $task.TaskPath
                    State = [string]$task.State
                    ProcessIds = @()
                }
            }
        }
    }

    $processes = @(Get-DdsProcesses -Root $Root)
    if ($processes.Count -gt 0) {
        return [pscustomobject]@{
            Mode = 'Process'
            Name = 'manual-process'
            DisplayName = 'Manual DDS process'
            State = 'Running'
            ProcessId = [int]$processes[0].ProcessId
            Path = [string]$processes[0].CommandLine
            ProcessIds = @($processes | ForEach-Object { [int]$_.ProcessId })
        }
    }

    return [pscustomobject]@{
        Mode = 'None'
        Name = ''
        DisplayName = ''
        State = 'Stopped'
        ProcessId = 0
        Path = ''
        ProcessIds = @()
    }
}

function Stop-DdsRuntime {
    param($Runtime)
    switch ($Runtime.Mode) {
        'Service' {
            $svc = Get-Service -Name $Runtime.Name -ErrorAction Stop
            if ($svc.Status -ne 'Stopped') {
                Stop-Service -Name $Runtime.Name -Force -ErrorAction Stop
                $svc.WaitForStatus('Stopped', [TimeSpan]::FromSeconds(60))
            }
        }
        'Task' {
            Stop-ScheduledTask -TaskName $Runtime.Name -TaskPath $Runtime.Path -ErrorAction Stop
            Start-Sleep -Seconds 2
        }
        'Process' {
            foreach ($idValue in @($Runtime.ProcessIds)) {
                Stop-Process -Id $idValue -Force -ErrorAction SilentlyContinue
            }
        }
        default { }
    }
}

function Repair-DdsTaskLogRedirect {
    param($Runtime, [string]$Root)
    $logFile = Join-Path $Root 'log.txt'
    if ($Runtime.Mode -eq 'Task') {
        try {
            $task = Get-ScheduledTask -TaskName $Runtime.Name -TaskPath $Runtime.Path -ErrorAction Stop
            $actions = @()
            $changed = $false
            foreach ($action in @($task.Actions)) {
                $execute = ''
                $arguments = ''
                $workingDir = ''
                if ($null -ne $action.PSObject.Properties['Execute']) { $execute = [string]$action.Execute }
                if ($null -ne $action.PSObject.Properties['Arguments']) { $arguments = [string]$action.Arguments }
                if ($null -ne $action.PSObject.Properties['WorkingDirectory']) { $workingDir = [string]$action.WorkingDirectory }
                $newArgs = $arguments
                if ($arguments -match '(?i)log\.txt') {
                    $newArgs = $newArgs -replace '(?i)\s*>\s*(?:"[^"]*log\.txt"|\S*log\.txt)\s*(?:2>&1)?', ''
                    $newArgs = $newArgs -replace '(?i)\s*2>\s*&1', ''
                    $changed = $true
                }
                $actionParams = @{
                    Execute = $execute
                    Argument = $newArgs
                }
                if ($workingDir) { $actionParams.WorkingDirectory = $workingDir }
                $actions += New-ScheduledTaskAction @actionParams
            }
            if ($changed) {
                Set-ScheduledTask -TaskName $Runtime.Name -TaskPath $Runtime.Path -Action $actions | Out-Null
                Write-Ok 'scheduled task stdout redirect to log.txt removed'
            }
        } catch {
            Write-Warn ("could not inspect/fix task stdout redirect: {0}" -f $_.Exception.Message)
        }
    }
    if (Test-Path -LiteralPath $logFile) {
        try {
            Remove-Item -LiteralPath $logFile -Force -ErrorAction Stop
            Write-Ok 'removed duplicate log.txt'
        } catch {
            Write-Warn 'log.txt is still busy; close the old DDS process/task and remove it manually'
        }
    }
}

function Stop-LeftoverDdsProcesses {
    param([string]$Root)
    foreach ($proc in @(Get-DdsProcesses -Root $Root)) {
        Write-Warn ("stopping leftover DDS process {0}" -f $proc.ProcessId)
        Stop-Process -Id $proc.ProcessId -Force -ErrorAction SilentlyContinue
    }
}

function Start-DdsRuntime {
    param(
        $Runtime,
        [string]$Root
    )
    switch ($Runtime.Mode) {
        'Service' {
            Start-Service -Name $Runtime.Name -ErrorAction Stop
            $svc = Get-Service -Name $Runtime.Name
            $svc.WaitForStatus('Running', [TimeSpan]::FromSeconds(60))
            return $null
        }
        'Task' {
            Start-ScheduledTask -TaskName $Runtime.Name -TaskPath $Runtime.Path -ErrorAction Stop
            return $null
        }
        default {
            $python = Join-Path $Root '.venv\Scripts\python.exe'
            $config = Join-Path $Root 'config.json'
            Assert-File $python 'python venv'
            Assert-File $config 'config.json'
            $proc = Start-Process -FilePath $python `
                -ArgumentList @('run.py', '--config', $config) `
                -WorkingDirectory $Root `
                -PassThru
            return $proc
        }
    }
}

function Get-DdsConfigSection {
    param($Config)
    if ($null -ne $Config.PSObject.Properties['dds'] -and $null -ne $Config.dds) {
        return $Config.dds
    }
    return $Config
}

function Stop-DdsProcessIfAny {
    $lockPath = $null
    try {
        $cfg = Get-Content -LiteralPath (Join-Path $DdsRoot 'config.json') -Raw | ConvertFrom-Json
        $ddsCfg = Get-DdsConfigSection $cfg
        if ($ddsCfg.db_path) { $lockPath = "$($ddsCfg.db_path).instance.lock" }
    } catch { }

    $processes = Get-CimInstance Win32_Process |
        Where-Object { $_.CommandLine -match 'run\.py|uvicorn' -and $_.ProcessId -ne $PID }

    foreach ($p in $processes) {
        Write-Warn ("stopping process {0}: {1}" -f $p.ProcessId, $p.Name)
        Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
    }

    if ($lockPath -and (Test-Path -LiteralPath $lockPath)) {
        Fail ("DDS instance lock still exists: {0}" -f $lockPath)
    }
}

function Test-CorpusFirstDwg {
    $first = Get-ChildItem -LiteralPath $CorpusRoot -Recurse -File -Filter '*.dwg' -ErrorAction Stop |
        Select-Object -First 1
    if ($null -eq $first) {
        Fail ("No DWG files under corpus: {0}" -f $CorpusRoot)
    }
    return $first
}

function Copy-ReleaseTree {
    param(
        [string]$Source,
        [string]$Destination,
        [string]$LogPath
    )
    if (-not (Test-Path -LiteralPath $Source -PathType Container)) {
        Fail ("release tree missing: {0}" -f $Source)
    }
    & robocopy $Source $Destination /E /R:2 /W:2 /NFL /NDL /NP "/LOG+:$LogPath" | Out-Null
    if ($LASTEXITCODE -ge 8) {
        Fail ("robocopy failed: {0} -> {1} (exit {2})" -f $Source, $Destination, $LASTEXITCODE)
    }
}

function Assert-RuntimeLayout {
    param([string]$Root)
    $errors = @()
    foreach ($legacy in @('assets', 'tools')) {
        if (Test-Path -LiteralPath (Join-Path $Root $legacy)) {
            $errors += ("legacy directory exists: {0}" -f $legacy)
        }
    }
    foreach ($required in @('dds_assets', 'dds_tools', 'dds_base', 'dds_logs')) {
        if (-not (Test-Path -LiteralPath (Join-Path $Root $required) -PathType Container)) {
            $errors += ("required runtime directory missing: {0}" -f $required)
        }
    }
    if ($errors.Count -gt 0) {
        $errors | ForEach-Object { Write-Warn $_ }
        Fail 'runtime directory naming policy violated'
    }
}

# ---------------------------------------------------------------- main
$logDir = Join-Path $MetricsRoot 'logs'
$auditDir = Join-Path $MetricsRoot 'audit'
$auditFilesDir = Join-Path $auditDir 'files'
$browserDir = Join-Path $MetricsRoot 'browser'
$beforeDir = Join-Path $MetricsRoot 'before'

New-Item -ItemType Directory -Force `
    $MetricsRoot, $logDir, $auditDir, $auditFilesDir, $browserDir, $beforeDir | Out-Null

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$logPath = Join-Path $logDir "target-prepare-$stamp.log"
Start-Transcript -Path $logPath -Force | Out-Null

try {
    Assert-Admin

    Write-Phase 'Checks'
    $DdsRoot = (Resolve-Path -LiteralPath $DdsRoot).Path
    $CorpusRoot = (Resolve-Path -LiteralPath $CorpusRoot).Path

    Assert-Dir $DdsRoot 'DDS root'
    Assert-Dir $CorpusRoot 'Corpus root'
    Assert-File (Join-Path $DdsRoot 'run.py') 'run.py'
    Assert-File (Join-Path $DdsRoot 'config.json') 'config.json'

    $runtime = Resolve-DdsRuntime `
        -Root $DdsRoot `
        -PreferredService $ServiceName `
        -PreferredTask $TaskName `
        -Mode $StartMode

    if ($runtime.Mode -eq 'None') {
        if ($StartMode -eq 'Service' -or $StartMode -eq 'Task') {
            Fail ("{0} runtime was requested but not found." -f $StartMode)
        }
        if ($SkipDeploy) {
            Fail 'No running DDS service/task/process found and -SkipDeploy was specified.'
        }
        Write-Warn 'DDS service/task not found; will start a manual DDS process after deploy.'
    } else {
        Write-Ok ("DDS runtime: {0} '{1}' ({2})" -f $runtime.Mode, $runtime.Name, $runtime.State)
        if ($runtime.Path) { Write-Host ("       {0}" -f $runtime.Path) }
    }

    $free = (Get-PSDrive -PSProvider FileSystem -Name ([IO.Path]::GetPathRoot($MetricsRoot).TrimEnd('\')) -ErrorAction SilentlyContinue)
    if ($null -ne $free) {
        Write-Ok ("free space on metrics drive: {0:N1} GB" -f ($free.Free / 1GB))
    }

    if ($DocId -match '^<.*>$') {
        Write-Warn 'DocId is a placeholder; API meta/bootstrap smoke will be skipped.'
        $DocId = ''
    }

    if (-not $SkipDeploy) {
        if (-not $ReleaseZip) { Fail 'ReleaseZip is required unless -SkipDeploy is used.' }
        Assert-File $ReleaseZip 'Release zip'
        $zipSha = Get-Sha256 (Resolve-Path -LiteralPath $ReleaseZip).Path
        $sidecarShaFile = "$ReleaseZip.sha256"
        Assert-File $sidecarShaFile 'Release sha256'

        $expected = $ExpectedReleaseSha256
        if (-not $expected) {
            $expected = ((Get-Content -LiteralPath $sidecarShaFile -TotalCount 1) -split '\s+')[0]
        }
        if ($zipSha -ne $expected.ToLowerInvariant()) {
            Fail ("release sha mismatch: expected {0}, got {1}" -f $expected, $zipSha)
        }
        $script:ReleaseSha = $zipSha
        Write-Ok ("release sha256: {0}" -f $zipSha)

        $stage = Join-Path (Split-Path -Parent $ReleaseZip) ("stage-" + [IO.Path]::GetFileNameWithoutExtension($ReleaseZip))
        if (Test-Path -LiteralPath $stage) {
            Remove-Item -LiteralPath $stage -Recurse -Force
        }
        Expand-Archive -LiteralPath $ReleaseZip -DestinationPath $stage -Force
        $manifestPath = Join-Path $stage 'release_manifest.json'
        Assert-File $manifestPath 'release_manifest.json'
        $manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
        $script:ReleaseVersion = [string]$manifest.version
        if (-not $script:ReleaseVersion) { Fail 'release manifest has no version' }
        Write-Ok ("release version: {0}" -f $script:ReleaseVersion)

        $stageSidecar = Join-Path $stage 'tools\dwg_extract\bin\dds-dwg-extract.exe'
        Assert-File $stageSidecar 'release sidecar'
        $stageSidecarSha = Get-Sha256 $stageSidecar
        if ($ExpectedSidecarSha256 -and $stageSidecarSha -ne $ExpectedSidecarSha256.ToLowerInvariant()) {
            Fail ("sidecar sha mismatch: expected {0}, got {1}" -f $ExpectedSidecarSha256, $stageSidecarSha)
        }
        $script:SidecarSha = $stageSidecarSha

        Write-Phase 'Stop DDS'
        Stop-DdsRuntime -Runtime $runtime
        Stop-LeftoverDdsProcesses -Root $DdsRoot
        Write-Ok 'DDS stopped'

        Write-Phase 'Remove duplicate stdout log'
        Repair-DdsTaskLogRedirect -Runtime $runtime -Root $DdsRoot

        $configPath = Join-Path $DdsRoot 'config.json'
        $ddsAssets = Join-Path $DdsRoot 'dds_assets'
        $ddsTools = Join-Path $DdsRoot 'dds_tools'
        $sidecar = Join-Path $ddsTools 'dwg_extract\bin\dds-dwg-extract.exe'

        Write-Phase 'Migrate runtime directory names'
        $legacyAssets = Join-Path $DdsRoot 'assets'
        $legacyTools = Join-Path $DdsRoot 'tools'
        if ((Test-Path -LiteralPath $legacyAssets) -and (Test-Path -LiteralPath $ddsAssets)) {
            Fail 'both assets and dds_assets exist; resolve manually'
        }
        if ((Test-Path -LiteralPath $legacyTools) -and (Test-Path -LiteralPath $ddsTools)) {
            Fail 'both tools and dds_tools exist; resolve manually'
        }
        if (Test-Path -LiteralPath $legacyAssets) {
            Move-Item -LiteralPath $legacyAssets -Destination $ddsAssets -Force
            Write-Ok 'assets -> dds_assets'
        }
        if (Test-Path -LiteralPath $legacyTools) {
            Move-Item -LiteralPath $legacyTools -Destination $ddsTools -Force
            Write-Ok 'tools -> dds_tools'
        }
        New-Item -ItemType Directory -Force -Path $ddsAssets, $ddsTools | Out-Null

        Write-Phase 'Deploy runtime only'
        $robolog = Join-Path $logDir "robocopy-$stamp.log"

        Copy-ReleaseTree (Join-Path $stage 'dds_core') (Join-Path $DdsRoot 'dds_core') $robolog
        Copy-ReleaseTree (Join-Path $stage 'dds_web') (Join-Path $DdsRoot 'dds_web') $robolog
        Copy-ReleaseTree (Join-Path $stage 'assets') $ddsAssets $robolog

        if (Test-Path -LiteralPath (Join-Path $stage 'dds_docs')) {
            Copy-ReleaseTree (Join-Path $stage 'dds_docs') (Join-Path $DdsRoot 'dds_docs') $robolog
        }

        Copy-Item -LiteralPath (Join-Path $stage 'run.py') -Destination (Join-Path $DdsRoot 'run.py') -Force
        Copy-Item -LiteralPath (Join-Path $stage 'requirements.txt') -Destination (Join-Path $DdsRoot 'requirements.txt') -Force

        $ddsToolsBin = Join-Path $ddsTools 'dwg_extract\bin'
        New-Item -ItemType Directory -Force -Path $ddsToolsBin | Out-Null
        Copy-Item -LiteralPath $stageSidecar -Destination $sidecar -Force

        # The app needs only the sidecar under dds_tools.
        Get-ChildItem -LiteralPath $ddsTools -Recurse -File |
            Where-Object { $_.FullName -ne $sidecar } |
            Remove-Item -Force -ErrorAction SilentlyContinue

        Assert-File $sidecar 'deployed sidecar'
        $deployedSidecarSha = Get-Sha256 $sidecar
        if ($deployedSidecarSha -ne $script:SidecarSha) {
            Fail ("deployed sidecar sha mismatch: {0}" -f $deployedSidecarSha)
        }
        Write-Ok 'runtime files copied; no tools source/docs/scripts'

        Write-Phase 'Update DWG config/env'
        $config = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json
        if ($null -eq $config.PSObject.Properties['dwg'] -or $null -eq $config.dwg) {
            Ensure-ConfigProperty $config 'dwg' (New-Object PSObject)
        }
        Ensure-ConfigProperty $config.dwg 'extractor_bin' $sidecar
        if ($null -eq $config.dwg.PSObject.Properties['cache_directory'] -or -not $config.dwg.cache_directory) {
            $cacheDir = Join-Path $DdsRoot 'dwg-cache'
            New-Item -ItemType Directory -Force -Path $cacheDir | Out-Null
            Ensure-ConfigProperty $config.dwg 'cache_directory' $cacheDir
        }
        if ($null -eq $config.PSObject.Properties['runtime'] -or $null -eq $config.runtime) {
            Ensure-ConfigProperty $config 'runtime' (New-Object PSObject)
        }
        Ensure-ConfigProperty $config.runtime 'strict_layout' $true
        Write-Utf8NoBom $configPath ($config | ConvertTo-Json -Depth 50)

        [Environment]::SetEnvironmentVariable('DDS_DWG_EXTRACTOR_BIN', $sidecar, 'Machine')
        [Environment]::SetEnvironmentVariable('DDS_DWG_CACHE_DIR', [string]$config.dwg.cache_directory, 'Machine')
        [Environment]::SetEnvironmentVariable('DDS_SHX_FONT_DIR', (Join-Path $ddsAssets 'fonts\shx'), 'Machine')
        [Environment]::SetEnvironmentVariable('DDS_STRICT_LAYOUT', '1', 'Machine')
        [Environment]::SetEnvironmentVariable('DDS_BUILD_HASH', $script:ReleaseVersion, 'Machine')
        $env:DDS_STRICT_LAYOUT = '1'
        $env:DDS_SHX_FONT_DIR = (Join-Path $ddsAssets 'fonts\shx')
        Write-Ok 'config/env updated'

        Assert-RuntimeLayout -Root $DdsRoot

        Write-Phase 'Validate config'
        $python = Join-Path $DdsRoot '.venv\Scripts\python.exe'
        Assert-File $python 'python venv'
        & $python (Join-Path $DdsRoot 'run.py') '--validate-config' '--config' $configPath
        if ($LASTEXITCODE -ne 0) {
            Fail ("config validation failed with exit code {0}" -f $LASTEXITCODE)
        }
        Write-Ok 'config valid'

        Write-Phase 'Verify deployed runtime files'
        $bad = @()
        foreach ($prop in $manifest.files.PSObject.Properties) {
            $rel = $prop.Name
            $targetRel = $null
            if ($rel -eq 'run.py' -or $rel -eq 'requirements.txt') {
                $targetRel = $rel
            } elseif ($rel.StartsWith('dds_core/') -or $rel.StartsWith('dds_web/') -or $rel.StartsWith('dds_docs/')) {
                $targetRel = $rel
            } elseif ($rel.StartsWith('assets/')) {
                $targetRel = 'dds_assets/' + $rel.Substring('assets/'.Length)
            } elseif ($rel -eq 'tools/dwg_extract/bin/dds-dwg-extract.exe') {
                $targetRel = 'dds_tools/dwg_extract/bin/dds-dwg-extract.exe'
            }
            if ($null -eq $targetRel) { continue }
            $expectedFile = [string]$prop.Value.sha256
            $targetFile = Join-Path $DdsRoot $targetRel
            if (-not (Test-Path -LiteralPath $targetFile -PathType Leaf)) {
                $bad += ("missing: {0}" -f $targetRel)
                continue
            }
            $actual = Get-Sha256 $targetFile
            if ($actual -ne $expectedFile.ToLowerInvariant()) {
                $bad += ("hash: {0}" -f $targetRel)
            }
        }
        if ($bad.Count -gt 0) {
            $bad | Select-Object -First 30 | ForEach-Object { Write-Warn $_ }
            Fail ("deployed runtime manifest mismatch: {0} problem(s)" -f $bad.Count)
        }
        Write-Ok 'runtime manifest verified'

        Write-Phase 'Start DDS'
        $startedProcess = Start-DdsRuntime -Runtime $runtime -Root $DdsRoot
        if ($runtime.Mode -eq 'None') {
            $runtime.Mode = 'Process'
            $runtime.Name = 'manual-process'
            $runtime.State = 'Running'
            if ($null -ne $startedProcess) {
                $runtime.ProcessId = [int]$startedProcess.Id
                $runtime.ProcessIds = @([int]$startedProcess.Id)
            }
        }
        Write-Ok ("DDS started ({0})" -f $runtime.Mode)
    } else {
        Write-Phase 'SkipDeploy selected'
        $sidecar = Join-Path $DdsRoot 'dds_tools\dwg_extract\bin\dds-dwg-extract.exe'
        Assert-File $sidecar 'sidecar'
        $script:SidecarSha = Get-Sha256 $sidecar
        Assert-RuntimeLayout -Root $DdsRoot
        Write-Ok ("checked existing sidecar: {0}" -f $script:SidecarSha)
    }

    $configPath = Join-Path $DdsRoot 'config.json'
    $config = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json
    $ddsConfig = Get-DdsConfigSection $config
    if ($Port -le 0) {
        if ($null -ne $ddsConfig.PSObject.Properties['port'] -and $ddsConfig.port) {
            $Port = [int]$ddsConfig.port
        } else {
            $Port = 8000
        }
    }
    $base = "http://127.0.0.1:$Port"
    Write-Ok ("DDS URL: {0}" -f $base)

    Write-Phase 'Health/readiness'
    $health = Wait-HttpOk "$base/api/healthz" 90
    Write-Ok 'healthz OK'
    try {
        $ready = Wait-HttpOk "$base/api/readyz" 120
        Write-Ok 'readyz OK'
    } catch {
        Write-Warn ("readyz not ready: {0}" -f $_.Exception.Message)
    }

    Write-Phase 'Corpus inventory'
    $script:InventoryCsv = Join-Path $MetricsRoot 'dwg-files.csv'
    $files = @(Get-ChildItem -LiteralPath $CorpusRoot -Recurse -File -Filter '*.dwg' -ErrorAction Stop)
    if ($files.Count -eq 0) { Fail 'No DWG files found in corpus' }
    $files |
        Select-Object FullName, Length, LastWriteTime |
        Export-Csv -LiteralPath $script:InventoryCsv -NoTypeInformation -Encoding UTF8
    $totalBytes = ($files | Measure-Object -Property Length -Sum).Sum
    $inventorySummary = [pscustomobject]@{
        files = $files.Count
        bytes = [int64]$totalBytes
        gb = [math]::Round($totalBytes / 1GB, 2)
        corpus = $CorpusRoot
        generated_at = (Get-Date).ToString('o')
    }
    $inventorySummary | ConvertTo-Json | Tee-Object -FilePath (Join-Path $MetricsRoot 'corpus-summary.json')
    Write-Ok ("inventory: {0} files / {1:N2} GB" -f $files.Count, ($totalBytes / 1GB))

    Write-Phase 'Sidecar smoke'
    $first = $files | Select-Object -First 1
    $sidecar = Join-Path $DdsRoot 'dds_tools\dwg_extract\bin\dds-dwg-extract.exe'
    Assert-File $sidecar 'sidecar'
    $smokeAudit = Join-Path $auditDir 'smoke-audit.json'
    $smokeMeta = Join-Path $auditDir 'smoke-meta.json'
    $smokeScene = Join-Path $auditDir 'smoke-scene.json'

    $sw = [Diagnostics.Stopwatch]::StartNew()
    $proc = Start-Process -FilePath $sidecar `
        -ArgumentList @('--audit', '--input', $first.FullName, '--output', $smokeAudit) `
        -PassThru
    $wait = Wait-ProcessWithPeak -Process $proc -TimeoutMilliseconds ([math]::Max(30000, $AuditTimeoutSeconds * 1000))
    $sw.Stop()
    if ($wait.TimedOut -or $wait.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $smokeAudit)) {
        Fail ("sidecar audit smoke failed (exit {0}, timeout={1})" -f $wait.ExitCode, $wait.TimedOut)
    }
    Write-Ok ("audit smoke: {0:N2}s, peak {1} MB" -f $sw.Elapsed.TotalSeconds, [math]::Round($wait.PeakBytes / 1MB, 1))

    & $sidecar @('--meta', '--input', $first.FullName, '--output', $smokeMeta)
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $smokeMeta)) {
        Fail ("sidecar meta smoke failed (exit {0})" -f $LASTEXITCODE)
    }
    & $sidecar @('--scene', '--layout', 'auto', '--input', $first.FullName, '--output', $smokeScene)
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $smokeScene)) {
        Fail ("sidecar scene smoke failed (exit {0})" -f $LASTEXITCODE)
    }
    Write-Ok 'meta/scene smoke OK'

    Write-Phase 'API smoke'
    $health | ConvertTo-Json -Depth 10 | Out-File -FilePath (Join-Path $MetricsRoot 'http-health.json') -Encoding UTF8
    if ($DocId) {
        $meta = Invoke-RestMethod -Uri "$base/api/documents/$DocId/dwg/meta" -TimeoutSec 60
        $meta | ConvertTo-Json -Depth 20 | Out-File -FilePath (Join-Path $MetricsRoot 'smoke-meta-api.json') -Encoding UTF8
        $bootstrap = Invoke-RestMethod -Uri "$base/api/documents/$DocId/dwg/bootstrap?layout=auto" -TimeoutSec 120
        $bootstrap | ConvertTo-Json -Depth 20 | Out-File -FilePath (Join-Path $MetricsRoot 'smoke-bootstrap-api.json') -Encoding UTF8
        Write-Ok 'meta/bootstrap API OK'
    } else {
        Write-Warn 'DocId not supplied: API meta/bootstrap smoke skipped'
    }

    Write-Phase 'Browser smoke hook'
    $checklist = @'
# Browser smoke checklist

URL: __URL__

- [ ] viewer opens
- [ ] canvas renders
- [ ] fit
- [ ] pan
- [ ] zoom
- [ ] layer toggle
- [ ] selection
- [ ] layout switch
- [ ] no JS errors
- [ ] no 500 responses
- [ ] network: bootstrap/tiles/underlay
'@
    $checklist = $checklist.Replace('__URL__', $base)
    Write-Utf8NoBom (Join-Path $browserDir 'smoke-checklist.md') $checklist
    if ($OpenBrowser) {
        Start-Process $base | Out-Null
        Write-Ok 'browser opened; complete the checklist manually'
    } else {
        Write-Ok ("browser checklist: {0}" -f (Join-Path $browserDir 'smoke-checklist.md'))
    }

    $script:AuditCsv = Join-Path $MetricsRoot 'audit-run.csv'
    if ($FullAudit) {
        Write-Phase 'Full corpus audit'
        $auditFilesDir = Join-Path $auditDir 'files'
        New-Item -ItemType Directory -Force -Path $auditFilesDir | Out-Null
        if (Test-Path -LiteralPath $script:AuditCsv) {
            Remove-Item -LiteralPath $script:AuditCsv -Force
        }

        $index = 0
        foreach ($file in $files) {
            $index++
            $sha = [Security.Cryptography.SHA256]::Create().ComputeHash(
                [Text.Encoding]::UTF8.GetBytes($file.FullName))
            $id = ([BitConverter]::ToString($sha)).Replace('-', '').Substring(0, 16)
            $outFile = Join-Path $auditFilesDir "$id.json"

            $status = 'skipped'
            $seconds = $null
            $peak = $null
            $exitCode = $null

            if (-not (Test-Path -LiteralPath $outFile)) {
                $sw = [Diagnostics.Stopwatch]::StartNew()
                $p = Start-Process -FilePath $sidecar `
                    -ArgumentList @('--audit', '--input', $file.FullName, '--output', $outFile) `
                    -PassThru
                $wait = Wait-ProcessWithPeak -Process $p -TimeoutMilliseconds ($AuditTimeoutSeconds * 1000)
                if ($wait.TimedOut) {
                    $status = 'timeout'
                } else {
                    $status = if ($wait.ExitCode -eq 0) { 'ok' } else { 'error' }
                    $exitCode = $wait.ExitCode
                }
                $sw.Stop()
                $seconds = [math]::Round($sw.Elapsed.TotalSeconds, 3)
                $peak = [math]::Round($wait.PeakBytes / 1MB, 1)
            }

            [pscustomobject]@{
                file_id = $id
                path = $file.FullName
                size = $file.Length
                seconds = $seconds
                exit = $exitCode
                peak_ws_mb = $peak
                status = $status
                output = $outFile
            } | Export-Csv -LiteralPath $script:AuditCsv -NoTypeInformation -Encoding UTF8 -Append

            if (($index % 10) -eq 0 -or $index -eq $files.Count) {
                Write-Host ("  audit {0}/{1}, last={2}" -f $index, $files.Count, $status)
            }
        }
        Write-Ok ("full audit CSV: {0}" -f $script:AuditCsv)
    } else {
        Write-Warn 'FullAudit not requested; only inventory/smoke prepared'
    }

    Write-Phase 'Integrity snapshot'
    $configSha = Get-Sha256 $configPath
    $dbPath = [string]$ddsConfig.db_path
    $dbSha = if ($dbPath -and (Test-Path -LiteralPath $dbPath)) { Get-Sha256 $dbPath } else { '' }
    $recent = @(Get-ChildItem -LiteralPath $CorpusRoot -Recurse -File |
        Where-Object { $_.LastWriteTime -gt $script:StartedAt } |
        Select-Object -First 20 FullName, LastWriteTime)

    $script:SummaryPath = Join-Path $MetricsRoot "prepare-summary-$stamp.json"
    $summary = [pscustomobject]@{
        started_at = $script:StartedAt.ToString('o')
        finished_at = (Get-Date).ToString('o')
        dds_root = $DdsRoot
        corpus_root = $CorpusRoot
        runtime_mode = $runtime.Mode
        service = $runtime.Name
        service_path = $runtime.Path
        port = $Port
        release_version = $script:ReleaseVersion
        release_sha256 = $script:ReleaseSha
        sidecar_sha256 = $script:SidecarSha
        config_sha256 = $configSha
        db_sha256 = $dbSha
        corpus_files = $files.Count
        corpus_gb = [math]::Round($totalBytes / 1GB, 2)
        inventory_csv = $script:InventoryCsv
        audit_csv = if ($FullAudit) { $script:AuditCsv } else { '' }
        full_audit = [bool]$FullAudit
        recent_corpus_writes = $recent
        log = $logPath
    }
    $summary | ConvertTo-Json -Depth 10 | Tee-Object -FilePath $script:SummaryPath
    Write-Ok ("summary: {0}" -f $script:SummaryPath)

    Write-Host ''
    Write-Host 'TARGET PREPARATION COMPLETE' -ForegroundColor Green
    Write-Host ("  release:  {0}" -f $script:ReleaseVersion)
    Write-Host ("  sidecar:  {0}" -f $script:SidecarSha)
    Write-Host ("  corpus:   {0} files / {1:N2} GB" -f $files.Count, ($totalBytes / 1GB))
    Write-Host ("  metrics:  {0}" -f $MetricsRoot)
    Write-Host ("  log:      {0}" -f $logPath)

    if ($recent.Count -gt 0) {
        Write-Warn 'Corpus files changed during preparation:'
        $recent | Format-Table -AutoSize
    } else {
        Write-Ok 'no corpus writes detected during preparation'
    }
}
catch {
    Write-Host ''
    Write-Host 'TARGET PREPARATION FAILED' -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host ("Log: {0}" -f $logPath)
    exit 1
}
finally {
    try { Stop-Transcript | Out-Null } catch { }
}
