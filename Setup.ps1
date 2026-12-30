# Installs Monster Hunter Profiles for this Windows user. No account or sign-in.
# Everything goes in %LOCALAPPDATA%\MonsterHunterProfiles, with its own copy of
# Python; only the .NET 8 Desktop Runtime, which the mods need, is installed on
# the PC (Windows asks first), and only when it is missing.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'    # downloads are far slower with the progress bar
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$app = Join-Path $env:LOCALAPPDATA 'MonsterHunterProfiles'
$python = Join-Path $app 'python'

function Get-Checked([string]$Url, [string]$Sha256, [string]$File) {
    Invoke-WebRequest -Uri $Url -OutFile $File -UseBasicParsing
    if ((Get-FileHash -LiteralPath $File -Algorithm SHA256).Hash -ne $Sha256) { throw "Download damaged: $Url" }
}

$work = Join-Path $env:TEMP ('mhw-setup-' + [Guid]::NewGuid().ToString('N'))
try {
    if (-not [Environment]::Is64BitOperatingSystem) { throw 'A 64-bit Windows is needed.' }
    if (Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith("$app\", 'OrdinalIgnoreCase') }) {
        throw 'Monster Hunter Profiles is open. Close its window, wait ten seconds, then run Setup again.'
    }
    New-Item -ItemType Directory -Force -Path $work, $app | Out-Null

    if (-not (Test-Path "$env:ProgramFiles\dotnet\shared\Microsoft.WindowsDesktop.App\8.*")) {
        Write-Host 'Installing the .NET 8 Desktop Runtime (Windows will ask for permission)...'
        $file = Join-Path $work 'dotnet.exe'
        Invoke-WebRequest -Uri 'https://aka.ms/dotnet/8.0/windowsdesktop-runtime-win-x64.exe' -OutFile $file -UseBasicParsing
        $signature = Get-AuthenticodeSignature -LiteralPath $file
        if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'O=Microsoft Corporation') { throw 'The .NET download is not signed by Microsoft.' }
        $done = Start-Process -FilePath $file -ArgumentList '/install', '/passive', '/norestart' -Wait -PassThru
        if ($done.ExitCode -notin 0, 1638, 3010) { throw "The .NET runtime was not installed (code $($done.ExitCode))." }
    }

    if (-not (Test-Path -LiteralPath (Join-Path $python 'ooz.pyd'))) {
        Write-Host 'Getting Python (kept inside the program folder)...'
        if (Test-Path -LiteralPath $python) { Remove-Item -LiteralPath $python -Recurse -Force }
        Get-Checked 'https://www.python.org/ftp/python/3.13.11/python-3.13.11-embed-amd64.zip' '1ec066fb61ba5e8c73e29e048cd07c26850f74585e3a116005135b31b8004890' (Join-Path $work 'python.zip')
        Expand-Archive -LiteralPath (Join-Path $work 'python.zip') -DestinationPath $python
        # This Python looks only where its ._pth file says: add the program folder.
        Add-Content -LiteralPath (Join-Path $python 'python313._pth') -Value '..' -Encoding ascii
        # Open-source decompressor (pyooz), to read the game's own archives.
        Get-Checked 'https://files.pythonhosted.org/packages/cf/5d/767b4cea8a864c558dad4df0ce3282abbc4d462dac415014bccd10605527/pyooz-0.0.8-cp38-abi3-win_amd64.whl' '9c0f22b8bec3277f807215a6256bdc6b77375e4d01067dfb580422c35b1d2d65' (Join-Path $work 'ooz.zip')
        Expand-Archive -LiteralPath (Join-Path $work 'ooz.zip') -DestinationPath (Join-Path $work 'ooz')
        Copy-Item -LiteralPath (Join-Path $work 'ooz\ooz.pyd') -Destination $python
    }

    if ((Resolve-Path $PSScriptRoot).Path -ne (Resolve-Path $app).Path) {
        # These files may be older than the installed ones: forget the build, so the latest is fetched.
        Remove-Item -LiteralPath (Join-Path $app 'app.json') -ErrorAction SilentlyContinue
        Copy-Item -Path (Join-Path $PSScriptRoot '*') -Destination $app -Recurse -Force
    }
    & (Join-Path $python 'python.exe') (Join-Path $app 'updates.py') setup
    if ($LASTEXITCODE -ne 0) { throw 'the mods could not be set up (see above).' }

    foreach ($folder in 'Desktop', 'Programs') {      # Programs: the Start menu
        $link = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath($folder)) 'Monster Hunter Profiles.lnk'))
        $link.TargetPath = Join-Path $python 'pythonw.exe'
        $link.Arguments = '"' + (Join-Path $app 'Profiles.py') + '"'
        $link.WorkingDirectory = $app
        $link.IconLocation = Join-Path $app 'ui\icon.ico'
        $link.Save()
    }
    # Listed in Windows' installed apps, for this user, with an Uninstall button.
    $entry = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\MonsterHunterProfiles'
    New-Item -Path $entry -Force | Out-Null
    foreach ($value in @{
        DisplayName = 'Monster Hunter Profiles'
        DisplayIcon = Join-Path $app 'ui\icon.ico'
        InstallLocation = $app
        URLInfoAbout = 'https://github.com/Gabriel-Darbord/MonsterHunterWorld-ModProfiles'
        UninstallString = "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$app\Uninstall.ps1`""
    }.GetEnumerator()) { Set-ItemProperty -Path $entry -Name $value.Key -Value $value.Value }
    foreach ($name in 'NoModify', 'NoRepair') { Set-ItemProperty -Path $entry -Name $name -Value 1 -Type DWord }

    Write-Host ''
    Write-Host 'Done. Monster Hunter Profiles is opening; it is also on the desktop and in the Start menu.' -ForegroundColor Green
    Start-Process -FilePath (Join-Path $python 'pythonw.exe') -ArgumentList ('"' + (Join-Path $app 'Profiles.py') + '"') -WorkingDirectory $app
} catch {
    Write-Host ''
    Write-Host "Setup stopped: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
} finally {
    if (Test-Path -LiteralPath $work) { Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue }
}
