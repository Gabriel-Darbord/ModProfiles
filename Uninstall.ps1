# Removes Monster Hunter Profiles: turns the mods off, then deletes the program.
# Started from Windows' list of installed apps. The game and its save are left
# as they are, and so are the save backups this program made.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
$title = 'Monster Hunter Profiles'
$app = Join-Path $env:LOCALAPPDATA 'MonsterHunterProfiles'
function Show-Message([string]$Text, [string]$Buttons = 'OK', [string]$Icon = 'Information') {
    [Windows.Forms.MessageBox]::Show($Text, $title, $Buttons, $Icon)
}
try {
    if ($PSScriptRoot -ne $app) { throw 'This is not the installed copy.' }
    if ((Show-Message "Remove $title and all the mods it installed?`n`nYour game and your save are not touched." 'YesNo' 'Question') -ne 'Yes') { exit 0 }
    if (Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith("$app\", 'OrdinalIgnoreCase') }) { throw "Close $title first, then try again." }

    if (Test-Path -LiteralPath "$app\registry.json") {
        $ErrorActionPreference = 'Continue'   # Python writes its reason on stderr
        $reason = & "$app\python\python.exe" "$app\manager.py" Off 2>&1 | ForEach-Object { "$_" } | Out-String
        $ErrorActionPreference = 'Stop'
        if ($LASTEXITCODE -ne 0) { throw "The mods could not be removed, so nothing was uninstalled. Open $title and click Turn mods off, then try again.`n`n$reason" }
    }

    foreach ($folder in 'Desktop', 'Programs') {
        Remove-Item -LiteralPath (Join-Path ([Environment]::GetFolderPath($folder)) "$title.lnk") -ErrorAction SilentlyContinue
    }
    Set-Location $env:TEMP
    $backups = Test-Path -Path "$app\data\save-store\*"
    if ($backups) {
        Get-ChildItem -LiteralPath $app -Force | Where-Object Name -ne 'data' | Remove-Item -Recurse -Force
        Get-ChildItem -LiteralPath "$app\data" -Force | Where-Object Name -notin 'save-store', 'sessions' | Remove-Item -Recurse -Force
    } else {
        Remove-Item -LiteralPath $app -Recurse -Force
    }
    Remove-Item -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\MonsterHunterProfiles' -ErrorAction SilentlyContinue
    $kept = if ($backups) { "`n`nThe backups of your save were kept in $app\data. Delete that folder if you do not want them." } else { '' }
    Show-Message "$title was removed.$kept" | Out-Null
} catch {
    Show-Message $_.Exception.Message 'OK' 'Error' | Out-Null
    exit 1
}
