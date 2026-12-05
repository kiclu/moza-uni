$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
py -3 -m PyInstaller --noconfirm --clean .\moza-uni.spec
Write-Host "Built $($PSScriptRoot)\dist\moza-uni.exe"
