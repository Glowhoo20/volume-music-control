$ErrorActionPreference = "Stop"

$cscPath = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if (-not (Test-Path -LiteralPath $cscPath)) {
    Write-Error "C# compiler not found at: $cscPath"
    exit 1
}

$rootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
if ([string]::IsNullOrWhiteSpace($rootDir)) {
    $rootDir = (Get-Location).Path
}

$outExe = Join-Path $rootDir "VolumeMusicControl.exe"
$srcPattern = Join-Path $rootDir "src\*.cs"

$cscArgs = @(
    "/nologo",
    "/target:winexe",
    "/optimize+",
    "/platform:anycpu",
    "/out:$outExe",
    "/r:System.dll",
    "/r:System.Core.dll",
    "/r:System.Drawing.dll",
    "/r:System.Windows.Forms.dll",
    "/r:System.Web.Extensions.dll",
    $srcPattern
)

& $cscPath @cscArgs
$exitCode = $LASTEXITCODE
if ($exitCode -ne 0) {
    Write-Error "Build failed with exit code $exitCode."
    exit $exitCode
}

if (-not (Test-Path -LiteralPath $outExe)) {
    Write-Error "Expected output executable not found: $outExe"
    exit 1
}

$fileInfo = Get-Item -LiteralPath $outExe
$sizeKb = [Math]::Round($fileInfo.Length / 1024.0, 2)
Write-Host "Build succeeded: $($fileInfo.FullName) ($sizeKb KB / $($fileInfo.Length) bytes)"
exit 0
