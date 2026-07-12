param(
    [string]$Python = ""
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$OriginalLocation = Get-Location
Set-Location $Root
$OriginalTemp = $env:TEMP
$OriginalTmp = $env:TMP
$OriginalTmpDir = $env:TMPDIR
$BuildTemp = Join-Path $Root ".build-tmp"
New-Item -ItemType Directory -Force $BuildTemp | Out-Null
$env:TEMP = $BuildTemp
$env:TMP = $BuildTemp
$env:TMPDIR = $BuildTemp

function Invoke-External {
    param(
        [string]$Label,
        [scriptblock]$Command
    )
    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "$Label failed with exit code $LASTEXITCODE."
    }
}

function Resolve-PythonPath {
    param([string]$Requested)

    if (-not [string]::IsNullOrWhiteSpace($Requested)) {
        if (Test-Path -LiteralPath $Requested) {
            return (Resolve-Path -LiteralPath $Requested).Path
        }
        $RequestedCommand = Get-Command $Requested -ErrorAction SilentlyContinue
        if ($RequestedCommand) {
            return $RequestedCommand.Source
        }
        throw "Cannot find the requested Python executable: $Requested"
    }

    $Launcher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($Launcher) {
        $Resolved = & $Launcher.Source -3 -c "import sys; print(sys.executable)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $Resolved) {
            $ResolvedPath = "$($Resolved[-1])".Trim()
            if (Test-Path -LiteralPath $ResolvedPath) {
                return (Resolve-Path -LiteralPath $ResolvedPath).Path
            }
        }
    }

    $PythonCommand = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($PythonCommand) {
        $Resolved = & $PythonCommand.Source -c "import sys; print(sys.executable)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $Resolved) {
            $ResolvedPath = "$($Resolved[-1])".Trim()
            if (Test-Path -LiteralPath $ResolvedPath) {
                return (Resolve-Path -LiteralPath $ResolvedPath).Path
            }
        }
    }

    throw "Python 3 was not found. Install Python 3.10+ or pass -Python with a python.exe path."
}

try {
$Python = Resolve-PythonPath $Python
if (-not (Test-Path $Python)) {
    throw "Cannot find Python: $Python"
}

if ((Test-Path ".build-venv\Scripts\python.exe") -and -not (Test-Path ".build-venv\Scripts\pip.exe")) {
    Remove-Item -Recurse -Force .build-venv
}
if (-not (Test-Path ".build-venv\Scripts\python.exe")) {
    Invoke-External "Create build virtual environment" { & $Python -m venv .build-venv }
}
$BuildPython = Join-Path $Root ".build-venv\Scripts\python.exe"
Invoke-External "Install build dependencies" { & $BuildPython -m pip install --disable-pip-version-check -r requirements.txt }
Invoke-External "Run unit tests" { & $BuildPython -m unittest discover -s tests -v }
Invoke-External "Run source self-test" { & $BuildPython app.py --self-test }

Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue
Invoke-External "Build with PyInstaller" { & $BuildPython -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --windowed `
    --name GzhDesignPublisher `
    --version-file "version_info.txt" `
    --add-data "vendor\gzh-design-skill\SKILL.md;vendor\gzh-design-skill" `
    --add-data "vendor\gzh-design-skill\references;vendor\gzh-design-skill\references" `
    --add-data "vendor\gzh-design-skill\scripts;vendor\gzh-design-skill\scripts" `
    --add-data "vendor\gzh-design-skill\assets;vendor\gzh-design-skill\assets" `
    --hidden-import pypdf `
    app.py }

Remove-Item -Recurse -Force release -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force release | Out-Null
Copy-Item dist\GzhDesignPublisher.exe release\GzhDesignPublisher.exe
Copy-Item vendor\gzh-design-skill\LICENSE release\LICENSE-AGPL-3.0.txt
Copy-Item README.md, THIRD_PARTY_NOTICES.md release\

$PackagedExe = Join-Path $Root "release\GzhDesignPublisher.exe"
$PackagedTest = Start-Process `
    -FilePath $PackagedExe `
    -ArgumentList "--self-test" `
    -PassThru `
    -WindowStyle Hidden
if (-not $PackagedTest.WaitForExit(60000)) {
    $PackagedTest.Kill()
    throw "Packaged EXE self-test timed out."
}
if ($PackagedTest.ExitCode -ne 0) {
    throw "Packaged EXE self-test failed with exit code $($PackagedTest.ExitCode)."
}
Write-Host "Packaged EXE self-test passed."

$PackagedUiTest = Start-Process `
    -FilePath $PackagedExe `
    -ArgumentList "--ui-smoke-test" `
    -PassThru `
    -WindowStyle Hidden
if (-not $PackagedUiTest.WaitForExit(60000)) {
    $PackagedUiTest.Kill()
    throw "Packaged EXE UI smoke test timed out."
}
if ($PackagedUiTest.ExitCode -ne 0) {
    throw "Packaged EXE UI smoke test failed with exit code $($PackagedUiTest.ExitCode)."
}
Write-Host "Packaged EXE UI smoke test passed."

$SourceStage = Join-Path $env:TEMP "gzh-design-standalone-source"
Remove-Item -Recurse -Force $SourceStage -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $SourceStage | Out-Null
Copy-Item .gitignore, app.py, build.ps1, build-installer.ps1, installer.iss, version_info.txt, requirements.txt, README.md, THIRD_PARTY_NOTICES.md $SourceStage
Copy-Item -Recurse gzh_app, tests $SourceStage
New-Item -ItemType Directory -Force (Join-Path $SourceStage "vendor") | Out-Null
Copy-Item -Recurse vendor\gzh-design-skill (Join-Path $SourceStage "vendor\gzh-design-skill")
Remove-Item -Recurse -Force (Join-Path $SourceStage "vendor\gzh-design-skill\.git") -ErrorAction SilentlyContinue
Get-ChildItem -LiteralPath $SourceStage -Directory -Recurse -Filter "__pycache__" |
    Remove-Item -Recurse -Force
Get-ChildItem -LiteralPath $SourceStage -File -Recurse |
    Where-Object { $_.Extension -in ".pyc", ".pyo" } |
    Remove-Item -Force
$SourceArchive = Join-Path $Root "release\GzhDesignPublisher-source.zip"
Remove-Item -LiteralPath $SourceArchive -Force -ErrorAction SilentlyContinue
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$Archive = [System.IO.Compression.ZipFile]::Open(
    $SourceArchive,
    [System.IO.Compression.ZipArchiveMode]::Create
)
try {
    Get-ChildItem -LiteralPath $SourceStage -File -Recurse | ForEach-Object {
        $RelativePath = $_.FullName.Substring($SourceStage.Length).TrimStart("\", "/")
        $EntryName = $RelativePath.Replace("\", "/")
        [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
            $Archive,
            $_.FullName,
            $EntryName,
            [System.IO.Compression.CompressionLevel]::Optimal
        ) | Out-Null
    }
}
finally {
    $Archive.Dispose()
}
Remove-Item -Recurse -Force $SourceStage

$InstallerBuilder = Join-Path $Root "build-installer.ps1"
$InnoCandidates = @(
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
    (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
    (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe")
)
$Iscc = $InnoCandidates | Where-Object { $_ -and (Test-Path -LiteralPath $_) } | Select-Object -First 1
if ($Iscc) {
    & $InstallerBuilder -Iscc $Iscc
}
else {
    Write-Warning "Inno Setup 6 was not found; portable release built without installer."
}

Write-Host "Build complete: $Root\release\GzhDesignPublisher.exe"
}
finally {
    $env:TEMP = $OriginalTemp
    $env:TMP = $OriginalTmp
    $env:TMPDIR = $OriginalTmpDir
    Set-Location -LiteralPath $OriginalLocation.Path
    Remove-Item -LiteralPath $BuildTemp -Recurse -Force -ErrorAction SilentlyContinue
}

