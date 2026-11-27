[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$servicePath = Join-Path $projectRoot 'ai-service'
$venvPath = Join-Path $servicePath '.venv'
$pythonPath = Join-Path $venvPath 'Scripts\python.exe'

Push-Location $projectRoot
try {
    & py -3.11 --version
    if ($LASTEXITCODE -ne 0) {
        throw 'Se requiere Python 3.11 de 64 bits. Instálalo y vuelve a ejecutar este script.'
    }

    if (-not (Test-Path -LiteralPath $pythonPath)) {
        & py -3.11 -m venv $venvPath
        if ($LASTEXITCODE -ne 0) { throw 'No se pudo crear ai-service/.venv.' }
    }

    & $pythonPath -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo actualizar pip en ai-service/.venv.' }

    & $pythonPath -m pip install -r (Join-Path $servicePath 'requirements-dev.txt')
    if ($LASTEXITCODE -ne 0) { throw 'No se pudieron instalar las dependencias del servicio.' }

    Write-Host 'Entorno Python listo en ai-service/.venv.'
}
finally {
    Pop-Location
}
