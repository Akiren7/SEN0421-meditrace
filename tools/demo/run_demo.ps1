# MediTrace demo launcher (Windows PowerShell) - see docs/demo/demo-script.md.
# Opens three windows: backend (port 8000), dashboard (Vite dev server, port 5173), simulator.
# Synthetic data only. The keys below are the dummy values of .env.example - never real keys.
#
#   powershell -ExecutionPolicy Bypass -File tools/demo/run_demo.ps1            # fresh demo database
#   powershell -ExecutionPolicy Bypass -File tools/demo/run_demo.ps1 -Keep      # keep the database
#
# A file database (not the in-memory development mode) is used on purpose: scene 7 stops and
# restarts the backend, and the active alarms must still be there afterwards (REQ-024).
param(
    [switch]$Keep,
    [int]$Patients = 8,
    [string]$Password = "dev-demo"
)
$ErrorActionPreference = "Stop"
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
$db = Join-Path $env:TEMP "meditrace-demo.db"
if (-not $Keep -and (Test-Path $db)) { Remove-Item $db }
$py = if (Test-Path "$root\.venv\Scripts\python.exe") { "$root\.venv\Scripts\python.exe" } else { "python" }

$envLines = @(
    "`$env:DATABASE_URL='sqlite:///$($db -replace '\\','/')'",
    "`$env:DATA_KEY='AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA='",
    "`$env:INDEX_KEY='AQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQE='",
    "`$env:JWT_SECRET='dummy-jwt-secret-for-the-local-demo-only-change-me-000000'",
    "`$env:DEMO_USERS='1'",
    "`$env:DEMO_PASSWORD='$Password'"
) -join "; "

$backend = "$envLines; Set-Location '$root\backend'; `$host.UI.RawUI.WindowTitle='MediTrace backend'; & '$py' -m uvicorn app.main:app --port 8000"
$frontend = "Set-Location '$root\frontend'; `$host.UI.RawUI.WindowTitle='MediTrace dashboard'; npm run dev"
$simulator = "Set-Location '$root'; `$host.UI.RawUI.WindowTitle='MediTrace simulator'; Start-Sleep 6; & '$py' simulator/simulator.py --patients $Patients --scenario normal --password '$Password'"

Start-Process powershell -ArgumentList "-NoExit", "-Command", $backend
Start-Process powershell -ArgumentList "-NoExit", "-Command", $frontend
Start-Process powershell -ArgumentList "-NoExit", "-Command", $simulator

Write-Host "Backend   http://localhost:8000  (window 'MediTrace backend')"
Write-Host "Dashboard http://localhost:5173  (users nurse / doctor / admin / auditor, password '$Password')"
Write-Host "Simulator $Patients patients, scenario normal (window 'MediTrace simulator')"
Write-Host "Database  $db"
