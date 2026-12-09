# Arranque local en Windows.
# Uso:  .\scripts\run.ps1
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Error "No existe .venv. Crea el entorno e instala las dependencias (ver README)."
    exit 1
}

if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    Write-Warning "FFmpeg no está en PATH. La app arrancará, pero no podrá convertir audios."
}

Write-Host "Iniciando en http://127.0.0.1:8000 ..."
& $python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
