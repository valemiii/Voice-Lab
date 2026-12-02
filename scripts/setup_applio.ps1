[CmdletBinding()]
param(
    # Descarga los modelos auxiliares (contentvec, RMVPE, preentrenados HiFi-GAN) desde
    # la fuente que usa el propio Applio (huggingface.co/IAHispano/Applio).
    [switch]$Prerequisites
)

# Instala Applio aislado en engines/applio/runtime con su propio venv (engines/applio/.venv).
# Modo CPU primero: torch desde el indice CPU de PyTorch y sin paquetes NVIDIA/CUDA.
# La version fijada esta registrada en docs/VERSIONS.md y docs/ENGINE_DECISION.md.

$ErrorActionPreference = 'Stop'
$ApplioRepo = 'https://github.com/IAHispano/Applio.git'
$ApplioTag = '3.7.2'
$ApplioCommit = '445b0f628ad2481415871325b7012d01cc9b52bc'
$PythonVersion = '3.12'  # la que usa run-install.bat de ese commit
$TorchIndex = 'https://download.pytorch.org/whl/cpu'
# Sustituye a onnxruntime-gpu (solo NVIDIA) en Windows; misma version que fija Applio.
$OnnxRuntimeCpu = 'onnxruntime==1.22.0'

$projectRoot = Split-Path -Parent $PSScriptRoot
$engineDir = Join-Path $projectRoot 'engines\applio'
$runtimeDir = Join-Path $engineDir 'runtime'
$venvDir = Join-Path $engineDir '.venv'
$pythonPath = Join-Path $venvDir 'Scripts\python.exe'
$filteredReq = Join-Path $engineDir 'requirements-cpu.generated.txt'

# 1. Codigo de Applio en el commit fijado
if (-not (Test-Path -LiteralPath (Join-Path $runtimeDir '.git'))) {
    & git clone --depth 1 --branch $ApplioTag $ApplioRepo $runtimeDir
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo clonar Applio.' }
}
$head = (& git -C $runtimeDir rev-parse HEAD).Trim()
if ($head -ne $ApplioCommit) {
    & git -C $runtimeDir fetch --depth 1 origin "refs/tags/${ApplioTag}:refs/tags/$ApplioTag"
    & git -C $runtimeDir checkout --detach $ApplioCommit
    $head = (& git -C $runtimeDir rev-parse HEAD).Trim()
    if ($head -ne $ApplioCommit) { throw "Applio no esta en el commit fijado $ApplioCommit (esta en $head)." }
}
Write-Host "Applio $ApplioTag en el commit $ApplioCommit."

# 2. Python 3.12 y venv propio
& py "-$PythonVersion" --version
if ($LASTEXITCODE -ne 0) {
    & py install $PythonVersion
    if ($LASTEXITCODE -ne 0) { throw "No se pudo instalar Python $PythonVersion con 'py install'." }
}
if (-not (Test-Path -LiteralPath $pythonPath)) {
    & py "-$PythonVersion" -m venv $venvDir
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo crear engines/applio/.venv.' }
}
& $pythonPath -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw 'No se pudo actualizar pip en el venv de Applio.' }

# 3. Dependencias del motor en modo CPU (sin la interfaz Gradio, que Voice Lab no usa)
$lines = Get-Content -LiteralPath (Join-Path $runtimeDir 'requirements-engine.txt') |
    Where-Object { $_ -notmatch '^\s*(nvidia-|onnxruntime-gpu)' }
$lines += $OnnxRuntimeCpu
Set-Content -LiteralPath $filteredReq -Value $lines -Encoding ascii
& $pythonPath -m pip install -r $filteredReq --extra-index-url $TorchIndex
if ($LASTEXITCODE -ne 0) { throw 'No se pudieron instalar las dependencias de Applio.' }

# 4. Modelos auxiliares (opcional)
if ($Prerequisites) {
    Push-Location $runtimeDir
    try {
        & $pythonPath core.py prerequisites --models --pretraineds-hifigan --no-exe
        if ($LASTEXITCODE -ne 0) { throw 'Fallo la descarga de los modelos auxiliares de Applio.' }
    }
    finally { Pop-Location }
}

Write-Host 'Applio listo. Prueba: engines\applio\.venv\Scripts\python.exe engines\applio\runtime\core.py --help'
