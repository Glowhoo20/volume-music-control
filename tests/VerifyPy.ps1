$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$shortcutPath = Join-Path $repoRoot "VolumeMusicControl.lnk"
$launcherPath = Join-Path $repoRoot "volume_music_control.pyw"
$configPath = Join-Path $repoRoot "config.json"

function Get-RunningVolumePyProcesses {
    Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe'" |
        Where-Object { $_.CommandLine -and $_.CommandLine -like "*volume_music_control.pyw*" }
}

Write-Host "=== Pre-check: Files, Shortcut & Authenticode Signature ==="
$requiredFiles = @(
    "py\__init__.py",
    "py\wasapi.py",
    "py\tray_app.py",
    "volume_music_control.pyw",
    "create_shortcut.ps1",
    "README.md"
)
foreach ($rel in $requiredFiles) {
    $full = Join-Path $repoRoot $rel
    if (-not (Test-Path -LiteralPath $full)) {
        throw "Missing required file: $full"
    }
}

& (Join-Path $repoRoot "create_shortcut.ps1")
if (-not (Test-Path -LiteralPath $shortcutPath)) {
    throw "Shortcut was not created: $shortcutPath"
}

$wsh = New-Object -ComObject WScript.Shell
$lnk = $wsh.CreateShortcut($shortcutPath)
$pythonwPath = $lnk.TargetPath
if (-not (Test-Path -LiteralPath $pythonwPath)) {
    throw "Shortcut target pythonw.exe does not exist: $pythonwPath"
}

$sig = Get-AuthenticodeSignature -LiteralPath $pythonwPath
if ($sig.Status -ne "Valid") {
    throw "pythonw.exe Authenticode signature is NOT Valid: $($sig.Status) ($($sig.StatusMessage))"
}
Write-Host "PASS: Shortcut targets signed pythonw.exe ($pythonwPath), Signature=$($sig.Status), Subject=$($sig.SignerCertificate.Subject)"

Write-Host "`n=== Test 1: Live WASAPI Mixer ==="
$pyTest = @'
import json
import sys
from py.wasapi import MusicVolumeController, co_initialize, co_uninitialize

config_path = sys.argv[1]
with open(config_path, "r", encoding="utf-8-sig") as f:
    config = json.load(f)

com_init = co_initialize()
try:
    ctrl = MusicVolumeController()
    sessions = ctrl.get_matched_sessions(config)
    if not sessions:
        raise RuntimeError("No matched live music sessions found (expected e.g. Chrome YouTube Music or Spotify).")

    before_vols = [(s["pid"], s["matched_label"], round(s["volume"], 4), s["is_muted"], s["is_active"]) for s in sessions]
    print(f"Detected {len(sessions)} session(s): {sessions}")

    res_down = ctrl.adjust_volume(config, -0.02)
    print(f"After adjust(-0.02): {res_down}")
    if not res_down.get("found_target"):
        raise RuntimeError("adjust_volume(-0.02) returned found_target=False")

    res_up = ctrl.adjust_volume(config, +0.02)
    print(f"After adjust(+0.02): {res_up}")
    if not res_up.get("found_target"):
        raise RuntimeError("adjust_volume(+0.02) returned found_target=False")

    sessions_after = ctrl.get_matched_sessions(config)
    after_vols = [(s["pid"], s["matched_label"], round(s["volume"], 4), s["is_muted"], s["is_active"]) for s in sessions_after]
    if before_vols != after_vols:
        raise RuntimeError(f"Volume restoration mismatch! Before={before_vols} After={after_vols}")

    print(f"Exact restoration verified: {after_vols}")
finally:
    co_uninitialize(com_init)
'@

$pythonCmd = (Get-Command python -ErrorAction Stop).Source
$test1Output = $pyTest | & $pythonCmd - $configPath 2>&1
if ($LASTEXITCODE -ne 0) {
    $test1Output | ForEach-Object { Write-Host $_ }
    throw "Test 1 (Live WASAPI Mixer) failed with exit code $LASTEXITCODE"
}
$test1Output | ForEach-Object { Write-Host $_ }
Write-Host "PASS: Test 1 (Live WASAPI Mixer)"

Write-Host "`n=== Test 2: Smart App Control-Safe Launch via Shortcut ==="
$stale = @(Get-RunningVolumePyProcesses)
if ($stale.Count -gt 0) {
    Write-Host "Stopping $($stale.Count) stale volume_music_control.pyw process(es)..."
    foreach ($p in $stale) {
        Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
    }
    Start-Sleep -Milliseconds 500
}

Start-Process -FilePath $shortcutPath -WorkingDirectory $repoRoot
Start-Sleep -Seconds 4

$running = @(Get-RunningVolumePyProcesses)
if ($running.Count -ne 1) {
    throw "Expected exactly 1 running pythonw.exe process with volume_music_control.pyw after shortcut launch, found $($running.Count)."
}
$mainPid = [int]$running[0].ProcessId
Write-Host "PASS: Test 2 - Running PID=$mainPid Cmd=$($running[0].CommandLine)"

Write-Host "`n=== Test 3: Single-Instance Mutex ==="
$sw = [System.Diagnostics.Stopwatch]::StartNew()
$secondProc = Start-Process -FilePath $pythonwPath -ArgumentList "`"$launcherPath`"" -WorkingDirectory $repoRoot -Wait -PassThru
$sw.Stop()

if ($secondProc.ExitCode -ne 0) {
    throw "Second instance exited with code $($secondProc.ExitCode) instead of 0."
}
if ($sw.Elapsed.TotalSeconds -gt 5.0) {
    throw "Second instance took too long to exit: $([Math]::Round($sw.Elapsed.TotalSeconds, 3))s"
}

$afterSecond = @(Get-RunningVolumePyProcesses)
if ($afterSecond.Count -ne 1 -or [int]$afterSecond[0].ProcessId -ne $mainPid) {
    throw "Single-instance mutex check failed! Running count=$($afterSecond.Count), original PID=$mainPid"
}
Write-Host "PASS: Test 3 - Second instance exited in $([Math]::Round($sw.Elapsed.TotalMilliseconds, 1)) ms with ExitCode=0; PID=$mainPid remains sole instance."

Write-Host "`n=== Test 4: Idle CPU & Memory (3-second idle window) ==="
$pBefore = Get-Process -Id $mainPid -ErrorAction Stop
$cpuBefore = [double]$pBefore.CPU
Start-Sleep -Seconds 3
$pAfter = Get-Process -Id $mainPid -ErrorAction Stop
$cpuAfter = [double]$pAfter.CPU

$cpuDelta = $cpuAfter - $cpuBefore
$cpuPct = ($cpuDelta / 3.0) * 100.0
$wsMb = $pAfter.WorkingSet64 / 1MB
$privMb = $pAfter.PrivateMemorySize64 / 1MB

Write-Host ("PID={0} | Idle3s CPU Delta={1:F4}s (~{2:F2}%) | WorkingSet={3:F2} MB | PrivateBytes={4:F2} MB" -f $mainPid, $cpuDelta, $cpuPct, $wsMb, $privMb)

if ($cpuDelta -gt 0.05) {
    throw ("Idle CPU delta exceeded 0.05s threshold: {0:F4}s" -f $cpuDelta)
}

Write-Host "PASS: Test 4 (Idle CPU & Memory)"
Write-Host "`nALL TESTS PASSED. Clean verified instance PID=$mainPid remains running in system tray."
