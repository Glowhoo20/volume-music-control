$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$rootDir = Split-Path -Parent $scriptDir
$exePath = Join-Path $rootDir "VolumeMusicControl.exe"
$configPath = Join-Path $rootDir "config.json"
$cscPath = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"

$failures = New-Object System.Collections.Generic.List[string]

function Assert-Condition {
    param(
        [bool]$Condition,
        [string]$Message
    )
    if ($Condition) {
        Write-Host "[PASS] $Message" -ForegroundColor Green
    } else {
        Write-Host "[FAIL] $Message" -ForegroundColor Red
        $script:failures.Add($Message) | Out-Null
    }
}

Write-Host "=== VolumeMusicControl Verification ==="
Write-Host "Workspace: $rootDir"

# ---------------------------------------------------------------------------
# Part A: Compile CoreAudio + MusicVolumeController + Config and test live WASAPI
# ---------------------------------------------------------------------------
Write-Host "`n--- Part A: Live WASAPI MusicVolumeController Test ---"

$srcConfig = Join-Path $rootDir "src\Config.cs"
$srcInterop = Join-Path $rootDir "src\CoreAudioInterop.cs"
$srcController = Join-Path $rootDir "src\MusicVolumeController.cs"

$alreadyLoaded = ([System.Management.Automation.PSTypeName]"VolumeMusicControl.MusicVolumeController").Type
if ($null -eq $alreadyLoaded) {
    Add-Type -Path @($srcConfig, $srcInterop, $srcController) -ReferencedAssemblies @("System.Web.Extensions")
}
$loadedType = ([System.Management.Automation.PSTypeName]"VolumeMusicControl.MusicVolumeController").Type
Assert-Condition ($null -ne $loadedType) "Compiled and loaded Config.cs, CoreAudioInterop.cs, MusicVolumeController.cs via Add-Type"

if ($null -ne $loadedType) {
    $config = New-Object VolumeMusicControl.AppConfig
    $controller = New-Object VolumeMusicControl.MusicVolumeController

    $sessions = $controller.GetMatchedSessions($config)
    Write-Host ("Matched session count: " + $sessions.Length)
    foreach ($s in $sessions) {
        Write-Host ("  Session PID={0} Process={1} Label='{2}' Volume={3:P0} ({4:F4}) Muted={5} Active={6}" -f `
            $s.ProcessId, $s.ProcessName, $s.MatchedLabel, $s.Volume, $s.Volume, $s.IsMuted, $s.IsActive)
    }

    if ($sessions.Length -gt 0) {
        $activeSession = $sessions | Where-Object { $_.IsActive } | Select-Object -First 1
        if ($null -eq $activeSession) {
            $activeSession = $sessions | Select-Object -First 1
        }

        $origVol = [float]$activeSession.Volume
        $origMuted = [bool]$activeSession.IsMuted
        Write-Host ("Selected target session: '{0}' (PID {1}), Original Volume={2:F4}, Muted={3}" -f `
            $activeSession.MatchedLabel, $activeSession.ProcessId, $origVol, $origMuted)

        if ($origVol -ge [float]0.02) {
            $downResult = $controller.AdjustVolume($config, [float](-0.02))
            Write-Host ("After AdjustVolume(-0.02): FoundTarget={0}, NewVolume={1:F4}, TargetSummary='{2}'" -f `
                $downResult.FoundTarget, $downResult.NewVolume, $downResult.TargetSummary)

            $expectedDown = [float][Math]::Round($origVol - 0.02, 2, [MidpointRounding]::AwayFromZero)
            $deltaObserved = $downResult.NewVolume - $origVol
            $downOk = $downResult.FoundTarget -and ([Math]::Abs($downResult.NewVolume - $expectedDown) -lt 0.005)
            Assert-Condition $downOk ("Volume decreased by ~2%: {0:F4} -> {1:F4} (delta {2:F4})" -f $origVol, $downResult.NewVolume, $deltaObserved)

            $upResult = $controller.AdjustVolume($config, [float]0.02)
            Write-Host ("After AdjustVolume(+0.02): FoundTarget={0}, NewVolume={1:F4}, TargetSummary='{2}'" -f `
                $upResult.FoundTarget, $upResult.NewVolume, $upResult.TargetSummary)

            $verifySessions = $controller.GetMatchedSessions($config)
            $restoredSession = $verifySessions | Where-Object { $_.ProcessId -eq $activeSession.ProcessId } | Select-Object -First 1
            if ($null -eq $restoredSession) {
                $restoredSession = $verifySessions | Select-Object -First 1
            }
            $restoredVol = [float]$restoredSession.Volume
            $expectedRestored = [float][Math]::Round($origVol, 2, [MidpointRounding]::AwayFromZero)
            $restoreOk = $upResult.FoundTarget -and ([Math]::Abs($restoredVol - $expectedRestored) -lt 0.005)
            Assert-Condition $restoreOk ("Volume restored: {0:F4} (expected ~{1:F4}, original {2:F4})" -f $restoredVol, $expectedRestored, $origVol)
        } else {
            Write-Host "[INFO] Original volume < 0.02; testing +0.02 then -0.02 to avoid 0.00 clamp."
            $upResult = $controller.AdjustVolume($config, [float]0.02)
            $upOk = $upResult.FoundTarget -and ($upResult.NewVolume -gt $origVol)
            Assert-Condition $upOk ("Volume increased by ~2%: {0:F4} -> {1:F4}" -f $origVol, $upResult.NewVolume)
            $downResult = $controller.AdjustVolume($config, [float](-0.02))
            $restoreOk = $downResult.FoundTarget -and ([Math]::Abs($downResult.NewVolume - $origVol) -lt 0.005)
            Assert-Condition $restoreOk ("Volume restored back to {0:F4}" -f $downResult.NewVolume)
        }
    } else {
        Write-Host "[INFO] No matched music audio session currently open on default render endpoint(s)."
    }
}

# ---------------------------------------------------------------------------
# Part B & C: Live Exe Launch, Config, Single-Instance, Idle CPU/RAM, Cleanup
# ---------------------------------------------------------------------------
Write-Host "`n--- Part B: Live Executable Lifecycle & Idle Resource Test ---"

Assert-Condition (Test-Path -LiteralPath $exePath) "VolumeMusicControl.exe exists at $exePath"

$existing = @(Get-Process -Name "VolumeMusicControl" -ErrorAction SilentlyContinue)
if ($existing.Count -gt 0) {
    throw "VolumeMusicControl is already running before test start (PID(s): $($existing.Id -join ', ')). Please close it before running verification."
}

$hadConfigBefore = Test-Path -LiteralPath $configPath
$proc1 = $null

try {
    $psi1 = New-Object System.Diagnostics.ProcessStartInfo
    $psi1.FileName = $exePath
    $psi1.WorkingDirectory = $rootDir
    $psi1.UseShellExecute = $false
    $proc1 = [System.Diagnostics.Process]::Start($psi1)

    Start-Sleep -Seconds 4
    $proc1.Refresh()

    Assert-Condition (-not $proc1.HasExited) ("VolumeMusicControl.exe stayed alive after 4s (PID {0})" -f $proc1.Id)

    $configExists = Test-Path -LiteralPath $configPath
    Assert-Condition $configExists "config.json exists at $configPath"

    if ($configExists) {
        $parsedConfig = $null
        $jsonValid = $false
        try {
            $rawJson = Get-Content -LiteralPath $configPath -Raw -Encoding UTF8
            $parsedConfig = $rawJson | ConvertFrom-Json
            $jsonValid = ($null -ne $parsedConfig -and $parsedConfig.StepPercent -ge 1 -and $null -ne $parsedConfig.TargetProcesses)
        } catch {
            $jsonValid = $false
        }
        Assert-Condition $jsonValid ("config.json parses as valid JSON (StepPercent={0}, PassthroughModifier={1}, ShowOsd={2})" -f `
            $parsedConfig.StepPercent, $parsedConfig.PassthroughModifier, $parsedConfig.ShowOsd)
    }

    # Single-instance check
    $psi2 = New-Object System.Diagnostics.ProcessStartInfo
    $psi2.FileName = $exePath
    $psi2.WorkingDirectory = $rootDir
    $psi2.UseShellExecute = $false
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $proc2 = [System.Diagnostics.Process]::Start($psi2)
    $exitedQuickly = $proc2.WaitForExit(3000)
    $sw.Stop()

    $runningProcs = @(Get-Process -Name "VolumeMusicControl" -ErrorAction SilentlyContinue)
    Assert-Condition ($exitedQuickly -and $proc2.ExitCode -eq 0 -and $runningProcs.Count -eq 1) `
        ("Single-instance check passed (2nd instance exited in {0} ms with code {1}; active count={2})" -f `
            $sw.ElapsedMilliseconds, $proc2.ExitCode, $runningProcs.Count)

    # Idle CPU & Working Set memory check over a 3-second idle window
    $sample1 = Get-Process -Id $proc1.Id
    $cpuStart = $sample1.TotalProcessorTime.TotalSeconds
    Start-Sleep -Seconds 3
    $sample2 = Get-Process -Id $proc1.Id
    $cpuEnd = $sample2.TotalProcessorTime.TotalSeconds

    $cpuDelta = $cpuEnd - $cpuStart
    $wsBytes = $sample2.WorkingSet64
    $wsMb = [Math]::Round($wsBytes / 1MB, 2)
    $privMb = [Math]::Round($sample2.PrivateMemorySize64 / 1MB, 2)

    Write-Host ("Idle 3s CPU delta: {0:F4} s (~{1:F2}% of 1 core)" -f $cpuDelta, (($cpuDelta / 3.0) * 100.0))
    Write-Host ("Idle Working Set : {0:F2} MB ({1} bytes) | Private Bytes: {2:F2} MB" -f $wsMb, $wsBytes, $privMb)

    Assert-Condition ($cpuDelta -le 0.05) ("Idle CPU delta <= 0.05s over 3s window (observed {0:F4}s)" -f $cpuDelta)
}
finally {
    Write-Host "`n--- Part C: Cleanup ---"
    if ($null -ne $proc1) {
        try {
            if (-not $proc1.HasExited) {
                Stop-Process -Id $proc1.Id -Force
                $proc1.WaitForExit(3000) | Out-Null
            }
        } catch {
            Write-Host ("Warning during process cleanup: " + $_.Exception.Message) -ForegroundColor Yellow
        }
        $proc1.Dispose()
    }

    $leftover = @(Get-Process -Name "VolumeMusicControl" -ErrorAction SilentlyContinue)
    Assert-Condition ($leftover.Count -eq 0) "Test VolumeMusicControl.exe stopped cleanly (0 running instances remaining)"
}

Write-Host "`n=== Verification Summary ==="
if ($failures.Count -eq 0) {
    Write-Host "ALL CHECKS PASSED." -ForegroundColor Green
    exit 0
} else {
    Write-Host ("FAILED CHECKS ({0}):" -f $failures.Count) -ForegroundColor Red
    foreach ($f in $failures) {
        Write-Host "  - $f" -ForegroundColor Red
    }
    exit 1
}
