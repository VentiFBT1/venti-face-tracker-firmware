# Builds dist\VentiFaceTrackerFlasher-Windows\VentiFaceTrackerFlasher.exe
# Run from this folder in PowerShell:  powershell -ExecutionPolicy Bypass -File build-flasher.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$bin = "firmware\venti-face-esp32s3-n4r2.bin"
if (-not (Test-Path $bin)) {
    throw "Missing $bin. Copy the test-G BIN here and rename it to venti-face-esp32s3-n4r2.bin (BINs are not stored in git)."
}
$manifest = Get-Content firmware\manifest.json -Raw | ConvertFrom-Json
$hash = (Get-FileHash $bin -Algorithm SHA256).Hash.ToLower()
if ($hash -ne $manifest.sha256) {
    throw "BIN hash $hash does not match firmware\manifest.json. Update the manifest's sha256 and version if you changed the firmware."
}
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\pyinstaller --noconfirm VentiFaceTrackerFlasher.spec
.\.venv\Scripts\python -c "import subprocess,sys; r=subprocess.run([r'dist\VentiFaceTrackerFlasher-Windows\VentiFaceTrackerFlasher.exe','--smoke-test','smoke.txt']); sys.exit(r.returncode)"
if ((Get-Content smoke.txt -ErrorAction SilentlyContinue) -ne "OK") { throw "Smoke test failed" }
Remove-Item smoke.txt
Write-Host "Built dist\VentiFaceTrackerFlasher-Windows\VentiFaceTrackerFlasher.exe"
