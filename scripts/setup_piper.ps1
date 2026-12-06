[CmdletBinding()]
param()

# Instala Piper (texto a voz) aislado en engines/piper con su propio venv (engines/piper/.venv)
# y descarga dos voces en espanol desde el repositorio oficial de voces de Piper en Hugging Face,
# en una revision fija y comprobando el SHA-256 de cada archivo.
# Versiones y licencias: docs/VERSIONS.md y THIRD_PARTY_NOTICES.md.

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'  # Invoke-WebRequest es mucho mas lento con la barra
$PythonVersion = '3.12'
# Paquete oficial (github.com/OHF-Voice/piper1-gpl). onnxruntime: la misma version CPU que Applio.
$Packages = @('piper-tts==1.8.0', 'onnxruntime==1.22.0', 'pathvalidate==3.3.1')
$projectRoot = Split-Path -Parent $PSScriptRoot
$engineDir = Join-Path $projectRoot 'engines\piper'
# Catalogo versionado (fuente, revision fija, licencia y SHA-256 de cada archivo); el servicio
# comprueba los mismos hashes antes de cada sintesis.
$catalog = Get-Content -LiteralPath (Join-Path $engineDir 'voices.json') -Raw -Encoding utf8 | ConvertFrom-Json
$VoicesRepo = "$($catalog.source)/resolve"
$VoicesRevision = $catalog.revision
$Voices = @()
foreach ($entry in $catalog.voices) {
    foreach ($file in @($entry.files.model, $entry.files.config)) {
        $Voices += @{ Path = $file.path; Sha256 = $file.sha256.ToUpperInvariant() }
    }
}
$voicesDir = Join-Path $engineDir 'runtime\voices'
$venvDir = Join-Path $engineDir '.venv'
$pythonPath = Join-Path $venvDir 'Scripts\python.exe'

# 1. Python 3.12 y venv propio
& py "-$PythonVersion" --version
if ($LASTEXITCODE -ne 0) {
    & py install $PythonVersion
    if ($LASTEXITCODE -ne 0) { throw "No se pudo instalar Python $PythonVersion con 'py install'." }
}
if (-not (Test-Path -LiteralPath $pythonPath)) {
    & py "-$PythonVersion" -m venv $venvDir
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo crear engines/piper/.venv.' }
}
& $pythonPath -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw 'No se pudo actualizar pip en el venv de Piper.' }
& $pythonPath -m pip install @Packages
if ($LASTEXITCODE -ne 0) { throw 'No se pudo instalar Piper.' }

# 2. Voces (se descargan a un temporal y solo se mueven si el SHA-256 coincide)
New-Item -ItemType Directory -Force -Path $voicesDir | Out-Null
foreach ($voice in $Voices) {
    $name = Split-Path -Leaf $voice.Path
    $target = Join-Path $voicesDir $name
    if ((Test-Path -LiteralPath $target) -and ((Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash -eq $voice.Sha256)) {
        Write-Host "$name ya descargada."
        continue
    }
    $partial = "$target.part"
    Invoke-WebRequest -Uri "$VoicesRepo/$VoicesRevision/$($voice.Path)" -OutFile $partial -UseBasicParsing
    $hash = (Get-FileHash -LiteralPath $partial -Algorithm SHA256).Hash
    if ($hash -ne $voice.Sha256) {
        Remove-Item -LiteralPath $partial -Force
        throw "SHA-256 distinto en $name (esperado $($voice.Sha256), obtenido $hash). No se instala."
    }
    Move-Item -LiteralPath $partial -Destination $target -Force
    Write-Host "$name descargada y comprobada."
}

Write-Host 'Piper listo. Prueba: engines\piper\.venv\Scripts\python.exe -m piper --help'
