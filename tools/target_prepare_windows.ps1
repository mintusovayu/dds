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

    Minimal deployment copies only runtime files from the release:
    run.py, requirements, dds_core, dds_web, dds_assets, default
    references and the DWG sidecar. It does not copy docs/deploy/
    scripts/tools sources/tests.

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

.PARAMETER AuditTimeoutSeconds
    Per-file sidecar audit timeout.

.PARAMETER OpenBrowser
    Start default browser with the DDS URL.

.EXAMPLE
    # Auto-detect service/task/process, no -ServiceName needed
    powershell -ExecutionPolicy Bypass -File .\target_prepare_windows.ps1 `
      -DdsRoot C:\DDS\app `
      -CorpusRoot D:\РД `
      -ReleaseZip C:\DDS\DDS_CUTOVER\dds-<version>.zip `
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

    [int]$Port = 0,
    [string]$DocId = '',
    [string]$AdminPassword = '',
    [switch]$SkipDependencies,
    [string]$ExpectedSidecarSha256 = '58beaf976d88a0152fa5aa4034bbd66ed03db36d35dfad37337ba713de874acb',
    [string]$ExpectedReleaseSha256 = 'f1a837e5cd9b4240938a0585d3de074d13d199fa12166f6f7233745b4b7e1768',
    [switch]$SkipDeploy,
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


function Get-PasswordHash {
    param([string]$Password)
    $saltBytes = New-Object byte[] 16
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($saltBytes) } finally { $rng.Dispose() }
    $salt = (($saltBytes | ForEach-Object { $_.ToString('x2') }) -join '')
    $derive = [Security.Cryptography.Rfc2898DeriveBytes]::new(
        $Password, $saltBytes, 100000,
        [Security.Cryptography.HashAlgorithmName]::SHA256)
    try { $hashBytes = $derive.GetBytes(32) } finally { $derive.Dispose() }
    $hash = (($hashBytes | ForEach-Object { $_.ToString('x2') }) -join '')
    return [pscustomobject]@{ Hash = $hash; Salt = $salt }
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
                $actionParams = @{ Execute = $execute }
                if ($newArgs) { $actionParams.Argument = $newArgs }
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
$tempRoot = Join-Path ([IO.Path]::GetTempPath()) ("dds-target-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force -Path $tempRoot | Out-Null

try {
    Assert-Admin

    Write-Phase 'Checks'
    if (Test-Path -LiteralPath $DdsRoot -PathType Container) {
        $DdsRoot = (Resolve-Path -LiteralPath $DdsRoot).Path
    } else {
        $DdsRoot = [IO.Path]::GetFullPath($DdsRoot)
        New-Item -ItemType Directory -Force -Path $DdsRoot | Out-Null
        Write-Warn ("DDS root created: {0}" -f $DdsRoot)
    }
    $CorpusRoot = (Resolve-Path -LiteralPath $CorpusRoot).Path
    Assert-Dir $DdsRoot 'DDS root'
    Assert-Dir $CorpusRoot 'Corpus root'
    $hasRun = Test-Path -LiteralPath (Join-Path $DdsRoot 'run.py') -PathType Leaf
    $hasConfig = Test-Path -LiteralPath (Join-Path $DdsRoot 'config.json') -PathType Leaf
    if (-not $hasRun -or -not $hasConfig) {
        if ($SkipDeploy) {
            Fail ("clean target requires deployment; missing run.py or config.json in {0}" -f $DdsRoot)
        }
        if (-not $ReleaseZip) {
            Fail 'clean target requires -ReleaseZip'
        }
        Write-Warn 'clean installation: previous DDS runtime not found; deploying release'
    } else {
        Assert-File (Join-Path $DdsRoot 'run.py') 'run.py'
        Assert-File (Join-Path $DdsRoot 'config.json') 'config.json'
    }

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

    if ($DocId -match '^<.*>$') {
        Write-Warn 'DocId is a placeholder; API meta/bootstrap smoke will be skipped.'
        $DocId = ''
    }

    if (-not $SkipDeploy) {
        if (-not $ReleaseZip) { Fail 'ReleaseZip is required unless -SkipDeploy is used.' }
        Assert-File $ReleaseZip 'Release zip'
        $zipSha = Get-Sha256 (Resolve-Path -LiteralPath $ReleaseZip).Path
        $expected = $ExpectedReleaseSha256
        $controlSha = Join-Path (Split-Path -Parent $ReleaseZip) 'RELEASE-SHA256.txt'
        if (-not $expected -and (Test-Path -LiteralPath $controlSha)) {
            $expected = ((Get-Content -LiteralPath $controlSha -TotalCount 1) -split '\s+')[0]
        }
        if (-not $expected) {
            Fail 'ExpectedReleaseSha256 is empty and RELEASE-SHA256.txt was not found next to ReleaseZip.'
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
        $ddsBase = Join-Path $DdsRoot 'dds_base'
        $ddsLogs = Join-Path $DdsRoot 'dds_logs'
        $ddsModules = Join-Path $DdsRoot 'dds_modules'
        $sidecar = Join-Path $ddsTools 'dwg_extract\bin\dds-dwg-extract.exe'
        $configCreated = $false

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
        New-Item -ItemType Directory -Force -Path $ddsAssets, $ddsTools, $ddsBase, $ddsLogs, $ddsModules | Out-Null

        Write-Phase 'Deploy runtime only'
        $robolog = Join-Path $tempRoot "robocopy.log"

        Copy-ReleaseTree (Join-Path $stage 'dds_core') (Join-Path $DdsRoot 'dds_core') $robolog
        Copy-ReleaseTree (Join-Path $stage 'dds_web') (Join-Path $DdsRoot 'dds_web') $robolog
        if (Test-Path -LiteralPath (Join-Path $stage 'assets')) {
            Copy-ReleaseTree (Join-Path $stage 'assets') $ddsAssets $robolog
        } else {
            New-Item -ItemType Directory -Force -Path $ddsAssets | Out-Null
        }
        $stageDocs = Join-Path $stage 'docs'
        if (Test-Path -LiteralPath (Join-Path $stageDocs 'default_references.json')) {
            foreach ($docsDirName in @('docs', 'dds_docs')) {
                $runtimeDocs = Join-Path $DdsRoot $docsDirName
                New-Item -ItemType Directory -Force -Path $runtimeDocs | Out-Null
                Copy-Item -LiteralPath (Join-Path $stageDocs 'default_references.json') -Destination (Join-Path $runtimeDocs 'default_references.json') -Force
            }
        }

        if (Test-Path -LiteralPath (Join-Path $stage 'dds_docs')) {
            Copy-ReleaseTree (Join-Path $stage 'dds_docs') (Join-Path $DdsRoot 'dds_docs') $robolog
        }

        Copy-Item -LiteralPath (Join-Path $stage 'run.py') -Destination (Join-Path $DdsRoot 'run.py') -Force
        Copy-Item -LiteralPath (Join-Path $stage 'requirements.txt') -Destination (Join-Path $DdsRoot 'requirements.txt') -Force
        if (-not (Test-Path -LiteralPath $configPath -PathType Leaf)) {
            $configExample = Join-Path $stage 'config.json.example'
            Assert-File $configExample 'config.json.example'
            Copy-Item -LiteralPath $configExample -Destination $configPath -Force
            $configCreated = $true
            Write-Warn 'config.json created from example for clean install'
        }

        $ddsToolsBin = Join-Path $ddsTools 'dwg_extract\bin'
        New-Item -ItemType Directory -Force -Path $ddsToolsBin | Out-Null
        Copy-Item -LiteralPath $stageSidecar -Destination $sidecar -Force
        $backupJobSource = Join-Path $stage 'tools\dds_backup_job.py'
        $backupJob = Join-Path $ddsTools 'dds_backup_job.py'
        if (Test-Path -LiteralPath $backupJobSource -PathType Leaf) {
            Copy-Item -LiteralPath $backupJobSource -Destination $backupJob -Force
        }

        # The app needs the sidecar and the scheduled-backup entrypoint.
        Get-ChildItem -LiteralPath $ddsTools -Recurse -File |
            Where-Object { $_.FullName -ne $sidecar -and $_.FullName -ne $backupJob } |
            Remove-Item -Force -ErrorAction SilentlyContinue

        Assert-File $sidecar 'deployed sidecar'
        $deployedSidecarSha = Get-Sha256 $sidecar
        if ($deployedSidecarSha -ne $script:SidecarSha) {
            Fail ("deployed sidecar sha mismatch: {0}" -f $deployedSidecarSha)
        }
        Write-Ok 'runtime files copied; no tools source/docs/scripts'

        Write-Phase 'Update DWG config/env'
        $config = Get-Content -LiteralPath $configPath -Raw | ConvertFrom-Json
        if ($configCreated) {
            if ($null -eq $config.PSObject.Properties['dds'] -or $null -eq $config.dds) {
                Ensure-ConfigProperty $config 'dds' (New-Object PSObject)
            }
            Ensure-ConfigProperty $config.dds 'db_path' (Join-Path $ddsBase 'dds_database.db')
            Ensure-ConfigProperty $config.dds 'rd_directory' $CorpusRoot
            Ensure-ConfigProperty $config.dds 'modules_directory' $ddsModules
            Ensure-ConfigProperty $config.dds 'log_directory' $ddsLogs
            if ($Port -gt 0) { Ensure-ConfigProperty $config.dds 'port' $Port }
            if ($null -eq $config.PSObject.Properties['auth'] -or $null -eq $config.auth.users -or @($config.auth.users).Count -eq 0) {
                Fail 'config.json.example has no auth.users[0] entry'
            }
            if (-not $AdminPassword) {
                $AdminPassword = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N').Substring(0, 8)
            }
            $hashed = Get-PasswordHash $AdminPassword
            $user = $config.auth.users[0]
            $user | Add-Member -NotePropertyName password_hash -NotePropertyValue $hashed.Hash -Force
            $user | Add-Member -NotePropertyName salt -NotePropertyValue $hashed.Salt -Force
            if ($null -ne $user.PSObject.Properties['password']) { $user.PSObject.Properties.Remove('password') }
        }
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
        [Environment]::SetEnvironmentVariable('DDS_RD_TRUSTED_PREFIXES', '3D Модели', 'Machine')
        $env:DDS_STRICT_LAYOUT = '1'
        $env:DDS_RD_TRUSTED_PREFIXES = '3D Модели'
        $env:DDS_SHX_FONT_DIR = (Join-Path $ddsAssets 'fonts\shx')
        Write-Ok 'config/env updated'

        Assert-RuntimeLayout -Root $DdsRoot

        Write-Phase 'Validate config'
        $python = Join-Path $DdsRoot '.venv\Scripts\python.exe'
        if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
            $py = Get-Command py -ErrorAction SilentlyContinue
            $pythonArgs = @()
            if ($null -ne $py) {
                $launcher = $py.Source
                $pythonArgs = @('-3')
            } else {
                $pythonCmd = Get-Command python -ErrorAction SilentlyContinue
                if ($null -eq $pythonCmd) { Fail 'Python 3.12+ was not found; install it or pass a venv' }
                $launcher = $pythonCmd.Source
            }
            & $launcher @pythonArgs -m venv (Join-Path $DdsRoot '.venv')
            if ($LASTEXITCODE -ne 0) { Fail 'python -m venv failed' }
            if (-not $SkipDependencies) {
                & $python -m pip install -r (Join-Path $DdsRoot 'requirements.txt')
                if ($LASTEXITCODE -ne 0) { Fail 'dependency installation failed' }
            }
        }
        Assert-File $python 'python venv'
        & $python (Join-Path $DdsRoot 'run.py') '--validate-config' '--config' $configPath
        if ($LASTEXITCODE -ne 0) {
            Fail ("config validation failed with exit code {0}" -f $LASTEXITCODE)
        }
        Write-Ok 'config valid'
        if ($configCreated -and $AdminPassword) {
            Write-Warn ("initial admin password: see {0}" -f $configPath)
        }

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

    Write-Phase 'LibreOffice readiness'
    try {
        $office = Invoke-RestMethod -Uri "$base/api/system/office-renderer" -TimeoutSec 10
        if ($office.available) {
            Write-Ok ("LibreOffice preview: {0}" -f $office.version)
        } else {
            Write-Warn 'LibreOffice preview is not configured; native fallback is active'
            Write-Warn 'Run tools\prepare_libreoffice_windows.ps1 and restart DDS before enabling it'
        }
    } catch {
        Write-Warn ("LibreOffice readiness endpoint unavailable: {0}" -f $_.Exception.Message)
    }

    Write-Phase 'Corpus inventory'
    $files = @(Get-ChildItem -LiteralPath $CorpusRoot -Recurse -File -Filter '*.dwg' -ErrorAction Stop)
    if ($files.Count -eq 0) { Fail 'No DWG files found in corpus' }
    $totalBytes = ($files | Measure-Object -Property Length -Sum).Sum
    Write-Ok ("inventory: {0} files / {1:N2} GB" -f $files.Count, ($totalBytes / 1GB))

    Write-Phase 'Sidecar smoke'
    $first = $files | Select-Object -First 1
    $sidecar = Join-Path $DdsRoot 'dds_tools\dwg_extract\bin\dds-dwg-extract.exe'
    Assert-File $sidecar 'sidecar'
    $smokeAudit = Join-Path $tempRoot 'smoke-audit.json'
    $smokeMeta = Join-Path $tempRoot 'smoke-meta.json'
    $smokeScene = Join-Path $tempRoot 'smoke-scene.json'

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
    if ($DocId) {
        $null = Invoke-RestMethod -Uri "$base/api/documents/$DocId/dwg/meta" -TimeoutSec 60
        $null = Invoke-RestMethod -Uri "$base/api/documents/$DocId/dwg/bootstrap?layout=auto" -TimeoutSec 120
        Write-Ok 'meta/bootstrap API OK'
    } else {
        Write-Warn 'DocId not supplied: API meta/bootstrap smoke skipped'
    }

    Write-Phase 'Browser smoke hook'
    if ($OpenBrowser) {
        Start-Process $base | Out-Null
        Write-Ok 'browser opened; complete smoke manually'
    } else {
        Write-Ok ("browser URL: {0}" -f $base)
    }

    Write-Phase 'Integrity snapshot'
    $configSha = Get-Sha256 $configPath
    $dbPath = [string]$ddsConfig.db_path
    $dbSha = if ($dbPath -and (Test-Path -LiteralPath $dbPath)) { Get-Sha256 $dbPath } else { '' }
    Write-Ok ("config sha256: {0}" -f $configSha)
    if ($dbSha) { Write-Ok ("db sha256: {0}" -f $dbSha) }
    Write-Host ''
    Write-Host 'TARGET PREPARATION COMPLETE' -ForegroundColor Green
    Write-Host ("  release:  {0}" -f $script:ReleaseVersion)
    Write-Host ("  sidecar:  {0}" -f $script:SidecarSha)
    Write-Host ("  corpus:   {0} files / {1:N2} GB" -f $files.Count, ($totalBytes / 1GB))
    Write-Host ("  URL:      {0}" -f $base)

}
catch {
    Write-Host ''
    Write-Host 'TARGET PREPARATION FAILED' -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    exit 1
}
finally {
    if (Test-Path -LiteralPath $tempRoot) {
        Remove-Item -LiteralPath $tempRoot -Recurse -Force -ErrorAction SilentlyContinue
    }
}
