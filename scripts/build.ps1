# Run in Windows PowerShell or PowerShell 7 on Windows x64.
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if ($env:OS -ne 'Windows_NT' -or [System.Runtime.InteropServices.RuntimeInformation]::OSArchitecture -ne 'X64') {
    throw 'Build on Windows x64.'
}

function Invoke-Checked {
    param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed with exit code $LASTEXITCODE." }
}

Push-Location $Root
try {
    if (-not (Test-Path 'uv.lock')) {
        Invoke-Checked uv @('lock', '--python', '3.12')
    }
    Invoke-Checked uv @('sync', '--locked', '--python', '3.12', '--no-dev', '--group', 'build')
    $Python = Join-Path $Root '.venv\Scripts\python.exe'
    Invoke-Checked $Python @('-m', 'PyInstaller', '--noconfirm', '--clean', 'packaging\app.spec')

    $AppDir = Join-Path $Root 'dist\ThaiTranscribe'
    $Exe = Join-Path $AppDir 'ThaiTranscribe.exe'
    Invoke-Checked $Python @('scripts\collect_notices.py', $AppDir)
    Copy-Item -LiteralPath 'README.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md' -Destination $AppDir
    $Smoke = Start-Process -FilePath $Exe -ArgumentList '--smoke-test' -WindowStyle Hidden -PassThru
    try {
        if (-not $Smoke.WaitForExit(45000)) {
            $Smoke.Kill()
            throw 'The packaged application did not pass its startup check within 45 seconds.'
        }
        if ($Smoke.ExitCode -ne 0) { throw "Packaged startup check failed ($($Smoke.ExitCode))." }
    } finally {
        $Smoke.Dispose()
    }

    $Zip = Join-Path $Root 'dist\ThaiTranscribe-windows-x64.zip'
    Compress-Archive -LiteralPath $AppDir -DestinationPath $Zip -Force
    Write-Host "Created $Zip"
} finally {
    Pop-Location
}
