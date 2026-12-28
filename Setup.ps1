# Installs Monster Hunter Profiles for this user: tools it needs, GitHub sign-in,
# the program in %LOCALAPPDATA%\MonsterHunterProfiles, the mods, a desktop shortcut.
$ErrorActionPreference = 'Stop'
$home_ = Join-Path $env:LOCALAPPDATA 'MonsterHunterProfiles'

function Install-Tool([string]$Id, [string]$Name) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { throw "winget is missing: install $Name by hand, then run Setup again." }
    Write-Host "Installing $Name..."
    winget install --id $Id --exact --source winget --accept-source-agreements --accept-package-agreements | Out-Host
    # New tools are on the PATH of new windows only: read it again.
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
}

# The real interpreter's folder; the Microsoft Store placeholder answers nothing.
function Find-Python {
    foreach ($try in @(@('py', '-3'), @('python'))) {
        if (-not (Get-Command $try[0] -ErrorAction SilentlyContinue)) { continue }
        $rest = @($try | Select-Object -Skip 1)
        $code = "import sys,os; print(os.path.dirname(sys.executable) if sys.version_info >= (3,11) else '')"
        # A native program's error text must not stop the script here.
        $ErrorActionPreference = 'Continue'
        $found = & $try[0] @rest -c $code 2>$null
        $ErrorActionPreference = 'Stop'
        if ($found -and (Test-Path -LiteralPath (Join-Path $found 'pythonw.exe'))) { return $found }
    }
}

try {
    $python = Find-Python
    if (-not $python) { Install-Tool 'Python.Python.3.13' 'Python'; $python = Find-Python }
    if (-not $python) { throw 'Python was installed but not found: close this window and run Setup again.' }

    if (-not (Test-Path "$env:ProgramFiles\dotnet\shared\Microsoft.WindowsDesktop.App\8.*")) {
        Install-Tool 'Microsoft.DotNet.DesktopRuntime.8' '.NET 8 Desktop Runtime'
    }

    if (-not (Get-Command gh -ErrorAction SilentlyContinue)) { Install-Tool 'GitHub.cli' 'GitHub CLI' }
    if (-not (Get-Command gh -ErrorAction SilentlyContinue)) { throw 'GitHub CLI was installed but not found: close this window and run Setup again.' }
    $ErrorActionPreference = 'Continue'
    gh auth status --hostname github.com 2>$null | Out-Null
    $signedIn = $LASTEXITCODE -eq 0
    if (-not $signedIn) {
        Write-Host 'Sign in to GitHub as Gabriel-Darbord: copy the code shown, then press Enter to open the browser.'
        gh auth login --hostname github.com --git-protocol https --web
        $signedIn = $LASTEXITCODE -eq 0
    }
    $ErrorActionPreference = 'Stop'
    if (-not $signedIn) { throw 'GitHub sign-in did not finish.' }

    New-Item -ItemType Directory -Force -Path $home_ | Out-Null
    if ((Resolve-Path $PSScriptRoot).Path -ne (Resolve-Path $home_).Path) {
        # These files may be older than the installed ones: forget the build, so the latest is fetched.
        Remove-Item -LiteralPath (Join-Path $home_ 'app.json') -ErrorAction SilentlyContinue
        Copy-Item -Path (Join-Path $PSScriptRoot '*') -Destination $home_ -Recurse -Force
    }
    & (Join-Path $python 'python.exe') (Join-Path $home_ 'updates.py') setup
    if ($LASTEXITCODE -ne 0) { throw 'The mods could not be set up (see above).' }

    $link = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'Monster Hunter Profiles.lnk'))
    $link.TargetPath = Join-Path $python 'pythonw.exe'
    $link.Arguments = '"' + (Join-Path $home_ 'Profiles.py') + '"'
    $link.WorkingDirectory = $home_
    $link.IconLocation = Join-Path $home_ 'ui\icon.ico'
    $link.Save()
    Write-Host ''
    Write-Host 'Done. Open "Monster Hunter Profiles" on the desktop.' -ForegroundColor Green
} catch {
    Write-Host ''
    Write-Host "Setup stopped: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
