param([string]$Profile = 'Status')
$ErrorActionPreference = 'Stop'
& python (Join-Path $PSScriptRoot 'manager.py') $Profile
if ($LASTEXITCODE -ne 0) { throw 'Profile operation failed; see the message above.' }
