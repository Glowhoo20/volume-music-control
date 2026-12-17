$ErrorActionPreference = "Stop"

$workspace = Split-Path -Parent $MyInvocation.MyCommand.Path
$pythonCmd = Get-Command python -ErrorAction Stop
$pythonDir = Split-Path $pythonCmd.Source
$pythonwPath = Join-Path $pythonDir "pythonw.exe"

if (-not (Test-Path -LiteralPath $pythonwPath)) {
    throw "pythonw.exe bulunamadi: $pythonwPath"
}

$launcherPath = Join-Path $workspace "volume_music_control.pyw"
if (-not (Test-Path -LiteralPath $launcherPath)) {
    throw "volume_music_control.pyw bulunamadi: $launcherPath"
}

$shortcutPath = Join-Path $workspace "VolumeMusicControl.lnk"
$wsh = New-Object -ComObject WScript.Shell
$shortcut = $wsh.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $pythonwPath
$shortcut.Arguments = "`"$launcherPath`""
$shortcut.WorkingDirectory = $workspace
$shortcut.Description = "VolumeMusicControl (Smart App Control uyumlu pythonw baslaticisi)"
$shortcut.Save()

Write-Host "Kisayol olusturuldu: $shortcutPath"
Write-Host "Hedef: $pythonwPath `"$launcherPath`""
