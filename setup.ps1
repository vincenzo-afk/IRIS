# IRIS setup for Windows. Run: powershell -ExecutionPolicy Bypass -File setup.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path "venv")) { python -m venv venv }
& ".\venv\Scripts\python.exe" -m pip install --quiet --prefer-binary -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "Installing dependencies failed" }
if (-not (Test-Path ".env")) { Copy-Item ".env.example" ".env" }
Write-Host "Done. Start IRIS with: .\venv\Scripts\python.exe main.py"
