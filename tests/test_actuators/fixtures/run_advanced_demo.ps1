param(
    [string]$Port = "",
    [switch]$Simulate,
    [string]$Trajectory = "advanced_trajectory.json",
    [string]$Calibration = "advanced_calibration.yaml"
)

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$calibrationPath = Join-Path $root $Calibration
$trajectoryPath = Join-Path $root $Trajectory

if (-not (Test-Path $calibrationPath)) {
    throw "No existe la calibración: $calibrationPath"
}

if (-not (Test-Path $trajectoryPath)) {
    throw "No existe la trayectoria: $trajectoryPath"
}

if ($Simulate) {
    Write-Host "=== Modo simulado ==="
    uv run chess-actuators --simulate --calibration $calibrationPath --trajectory $trajectoryPath
    exit 0
}

if (-not $Port) {
    Write-Error "Debes indicar -Port COM3 o usar -Simulate."
    exit 1
}

Write-Host "=== Modo hardware real en $Port ==="
uv run chess-actuators --port $Port --calibration $calibrationPath --trajectory $trajectoryPath
