param(
    [string]$Iscc = ""
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

if ([string]::IsNullOrWhiteSpace($Iscc)) {
    $Candidates = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
        (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
        (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe")
    )
    $Iscc = $Candidates | Where-Object { $_ -and (Test-Path -LiteralPath $_) } | Select-Object -First 1
}

if (-not $Iscc -or -not (Test-Path -LiteralPath $Iscc)) {
    throw "Inno Setup 6 ISCC.exe was not found. Install JRSoftware.InnoSetup with winget or pass -Iscc."
}

$Required = @(
    "release\GzhDesignPublisher.exe",
    "release\GzhDesignPublisher-source.zip",
    "release\LICENSE-AGPL-3.0.txt",
    "release\README.md",
    "release\THIRD_PARTY_NOTICES.md"
)
foreach ($Relative in $Required) {
    if (-not (Test-Path -LiteralPath (Join-Path $Root $Relative))) {
        throw "Missing installer input: $Relative. Run build.ps1 first."
    }
}

Push-Location $Root
try {
    & $Iscc (Join-Path $Root "installer.iss")
    if ($LASTEXITCODE -ne 0) {
        throw "Inno Setup failed with exit code $LASTEXITCODE."
    }
}
finally {
    Pop-Location
}

Write-Host "Installer complete: $Root\release\GzhDesignPublisher-Setup-1.4.0.exe"

