# Analyse the three extra real street videos ONCE with the real pipeline (YOLO, tracking,
# congestion and incident rules) and save the results in recordings\CAM04..CAM06.
# tools\demo.py then replays them with live view. Takes a few minutes per video.
#
#   powershell -ExecutionPolicy Bypass -File tools\record_cameras.ps1
#
# Videos (see clips\ATTRIBUTION.md): download them again from Wikimedia Commons if clips\ is empty.
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$py = ".venv\Scripts\python.exe"
$jobs = @(
    @("CAM04", "clips/cuttack_junction.webm", "sites/cuttack_junction.yaml"),
    @("CAM05", "clips/north_beach_roadworks.mp4", "sites/north_beach_roadworks.yaml"),
    @("CAM06", "clips/adare_roundabout.ogv", "sites/adare_roundabout.yaml")
)
foreach ($j in $jobs) {
    Write-Host "Recording $($j[0]) from $($j[1]) ..."
    & $py run_camera.py --video $j[1] --camera $j[0] --site $j[2] --fast-alerts --record "recordings/$($j[0])"
}
