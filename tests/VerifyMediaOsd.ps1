$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$configPath = Join-Path $repoRoot "config.json"
$verifyPyPath = Join-Path $PSScriptRoot "VerifyPy.ps1"

Write-Host "=== Pre-check: Syntax & Config Compatibility ==="
$pythonCmd = (Get-Command python -ErrorAction Stop).Source

& $pythonCmd -m py_compile (Join-Path $repoRoot "py\media_info.py") (Join-Path $repoRoot "py\tray_app.py") (Join-Path $repoRoot "py\wasapi.py")
if ($LASTEXITCODE -ne 0) {
    throw "py_compile failed with exit code $LASTEXITCODE"
}
Write-Host "PASS: py_compile succeeded for py/media_info.py, py/tray_app.py, py/wasapi.py"

Write-Host "`n=== Test 1: SMTC + MTA + Cache + Same-Thread WASAPI ==="
$pyTest = @'
import json
import os
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from py.media_info import MediaInfoProvider, ro_initialize_mta, ro_uninitialize
from py.tray_app import default_config, normalize_config
from py.wasapi import MusicVolumeController

config_path = sys.argv[1]
if os.path.isfile(config_path):
    with open(config_path, "r", encoding="utf-8-sig") as f:
        raw_cfg = json.load(f)
else:
    raw_cfg = {}

cfg = normalize_config(raw_cfg)
assert default_config().get("ShowTrackInOsd") is True, "ShowTrackInOsd default must be True"
assert cfg.get("ShowTrackInOsd") is True or isinstance(cfg.get("ShowTrackInOsd"), bool)
assert normalize_config({}).get("ShowTrackInOsd") is True, "normalize_config backward-compat ShowTrackInOsd must default True"

ro_init = ro_initialize_mta()
if not ro_init:
    raise RuntimeError("ro_initialize_mta() returned False on a fresh thread (expected True for S_OK/S_FALSE)")

provider = MediaInfoProvider(cache_ttl_seconds=1.5)
try:
    t0 = time.perf_counter()
    track1 = provider.get_active_track(cfg)
    cold_ms = (time.perf_counter() - t0) * 1000.0

    t1 = time.perf_counter()
    track2 = provider.get_active_track(cfg)
    cache_ms = (time.perf_counter() - t1) * 1000.0

    if not isinstance(track1, str):
        raise RuntimeError(f"get_active_track returned non-str: {type(track1)}")
    if track1 != track2:
        raise RuntimeError(f"Cached track mismatch: first={track1!r}, second={track2!r}")
    if cache_ms >= 5.0:
        raise RuntimeError(f"Cache hit too slow: {cache_ms:.4f} ms (expected < 5.0 ms)")

    print(f"SMTC Live Track: {track1!r}")
    print(f"SMTC Timing: cold={cold_ms:.3f} ms | cache_hit={cache_ms:.4f} ms (< 5 ms PASS)")

    ctrl = MusicVolumeController()
    sessions = ctrl.get_matched_sessions(cfg)
    if not isinstance(sessions, list):
        raise RuntimeError(f"get_matched_sessions returned non-list on MTA thread: {type(sessions)}")
    print(f"Same-Thread MTA WASAPI Matched Sessions ({len(sessions)}): {sessions}")
finally:
    provider.close()
    ro_uninitialize(ro_init)
'@

$env:PYTHONUTF8 = "1"
$test1Output = $pyTest | & $pythonCmd - $configPath 2>&1
if ($LASTEXITCODE -ne 0) {
    $test1Output | ForEach-Object { Write-Host $_ }
    throw "Test 1 (SMTC + MTA + Cache) failed with exit code $LASTEXITCODE"
}
$test1Output | ForEach-Object { Write-Host $_ }
Write-Host "PASS: Test 1 (SMTC + MTA + Cache + Same-Thread WASAPI)"

Write-Host "`n=== Test 2: Full Regression & Resource Benchmark (VerifyPy.ps1) ==="
& $verifyPyPath
if ($LASTEXITCODE -ne 0) {
    throw "Test 2 (VerifyPy.ps1) failed with exit code $LASTEXITCODE"
}
Write-Host "`nPASS: ALL MEDIA + OSD VERIFICATION TESTS PASSED."
