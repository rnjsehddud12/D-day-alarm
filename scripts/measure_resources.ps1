# Measures idle resource use of the running app. Targets: docs/SPEC.md section 10.
# Runs with pythonw.exe, the same way autostart does (no console window).
# The venv pythonw.exe is a launcher that spawns the real interpreter, so the whole process tree is summed.
# Uses a temporary data folder, so real data is never touched.
# This file stays ASCII because Windows PowerShell 5.1 misreads UTF-8 scripts without a BOM.
#
# Usage: .\scripts\measure_resources.ps1 [-Seconds 60] [-SettleSeconds 10] [-DataFile sample.json]
param(
    [int]$Seconds = 60,
    [int]$SettleSeconds = 10,
    [string]$DataFile = ""
)

$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\pythonw.exe"
$dataDir = Join-Path ([IO.Path]::GetTempPath()) ("dday-measure-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $dataDir | Out-Null
if ($DataFile) { Copy-Item $DataFile (Join-Path $dataDir "data.json") }

function Get-Tree([int]$rootId) {
    $all = Get-CimInstance Win32_Process
    $ids = @($rootId)
    $grew = $true
    while ($grew) {
        $children = $all | Where-Object { $ids -contains $_.ParentProcessId -and $ids -notcontains $_.ProcessId }
        $grew = [bool]$children
        if ($children) { $ids += @($children | ForEach-Object { [int]$_.ProcessId }) }
    }
    return $ids | ForEach-Object { Get-Process -Id $_ -ErrorAction SilentlyContinue }
}

function Get-Sample([int]$rootId) {
    $tree = @(Get-Tree $rootId)
    return [pscustomobject]@{
        Tree    = $tree
        Ws      = ($tree | Measure-Object WorkingSet64 -Sum).Sum / 1MB
        Private = ($tree | Measure-Object PrivateMemorySize64 -Sum).Sum / 1MB
        Cpu     = ($tree | ForEach-Object { $_.TotalProcessorTime.TotalMilliseconds } | Measure-Object -Sum).Sum
        Threads = ($tree | ForEach-Object { $_.Threads.Count } | Measure-Object -Sum).Sum
        Handles = ($tree | Measure-Object Handles -Sum).Sum
    }
}

$env:DDAY_ALARM_DATA_DIR = $dataDir
$process = Start-Process -FilePath $python -ArgumentList "-m", "dday_alarm" -PassThru
try {
    Start-Sleep -Seconds $SettleSeconds
    $before = Get-Sample $process.Id
    Start-Sleep -Seconds $Seconds
    $after = Get-Sample $process.Id

    $cpuMs = $after.Cpu - $before.Cpu
    $cpuPercent = $cpuMs / ($Seconds * 1000 * [Environment]::ProcessorCount) * 100
    foreach ($item in $after.Tree) {
        "  {0,-10} private {1,6:N1} MB  working set {2,6:N1} MB" -f $item.ProcessName, ($item.PrivateMemorySize64 / 1MB), ($item.WorkingSet64 / 1MB)
    }
    "Total working set : {0:N1} MB" -f $after.Ws
    "Total private     : {0:N1} MB" -f $after.Private
    "Idle CPU          : {0:N0} ms in {1}s = {2:N4}% of {3} cores" -f $cpuMs, $Seconds, $cpuPercent, [Environment]::ProcessorCount
    "Threads / handles : $($after.Threads) / $($after.Handles)"
    "Private change    : {0:N2} MB" -f ($after.Private - $before.Private)
}
finally {
    Get-Tree $process.Id | Stop-Process -Force -ErrorAction SilentlyContinue
    Remove-Item $dataDir -Recurse -Force -ErrorAction SilentlyContinue
}
