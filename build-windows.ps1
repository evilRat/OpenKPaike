$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) {
    $python = Get-Command py -ErrorAction SilentlyContinue
}
if (-not $python) {
    throw "Python was not found."
}
Set-Location $root
& $python.Source -m pip install -r requirements.txt pyinstaller
& $python.Source -m PyInstaller --noconfirm --clean OpenKPaike.spec
Copy-Item -LiteralPath (Join-Path $root "排课模板.xlsx") -Destination (Join-Path $root "dist\OpenKPaike\排课模板.xlsx") -Force
Copy-Item -LiteralPath (Join-Path $root "login.example.json") -Destination (Join-Path $root "dist\OpenKPaike\login.example.json") -Force
Write-Host "Windows package: $root\dist\OpenKPaike"
