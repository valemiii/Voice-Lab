[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$reportPath = Join-Path $projectRoot 'docs\HARDWARE_REPORT.md'
$generatedAt = Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz'
$collectionErrors = New-Object System.Collections.Generic.List[string]

function ConvertTo-MarkdownCell {
    param([AllowNull()][object]$Value)

    if ($null -eq $Value -or [string]::IsNullOrWhiteSpace([string]$Value)) {
        return 'No disponible'
    }

    return ([string]$Value -replace '\|', '\|' -replace '\r?\n', ' ')
}

function Get-ToolVersion {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][string[]]$Arguments
    )

    $command = Get-Command -Name $Name -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($null -eq $command) {
        return 'No encontrado en PATH'
    }

    try {
        $output = @(& $command.Source @Arguments 2>&1)
        $exitCode = $LASTEXITCODE
        $firstLine = ($output | Select-Object -First 1 | ForEach-Object { [string]$_ })
        if ($exitCode -ne 0) {
            return "Detectado en $($command.Source); fallo al consultar version (codigo $exitCode): $(ConvertTo-MarkdownCell $firstLine)"
        }

        if ([string]::IsNullOrWhiteSpace($firstLine)) {
            return "Detectado en $($command.Source); version no informada"
        }

        return "$(ConvertTo-MarkdownCell $firstLine) (ruta: $($command.Source))"
    }
    catch {
        return "Detectado en $($command.Source); error al consultar version: $(ConvertTo-MarkdownCell $_.Exception.Message)"
    }
}

$windowsDescription = 'No disponible'
try {
    $windows = Get-CimInstance -ClassName Win32_OperatingSystem -ErrorAction Stop
    $windowsDescription = '{0}; version {1}; compilacion {2}; {3}' -f `
        $windows.Caption, $windows.Version, $windows.BuildNumber, $windows.OSArchitecture
}
catch {
    $collectionErrors.Add("Windows: $($_.Exception.Message)")
}

$cpuDescription = 'No disponible'
try {
    $processors = @(Get-CimInstance -ClassName Win32_Processor -ErrorAction Stop)
    if ($processors.Count -gt 0) {
        $cpuDescription = (($processors | ForEach-Object {
            '{0} ({1} nucleos, {2} procesadores logicos)' -f `
                $_.Name.Trim(), $_.NumberOfCores, $_.NumberOfLogicalProcessors
        }) -join '; ')
    }
    else {
        $cpuDescription = 'No detectado por Windows'
    }
}
catch {
    $cpuDescription = "Error al consultar: $($_.Exception.Message)"
}

$videoControllers = @()
$gpuRows = @()
try {
    $videoControllers = @(Get-CimInstance -ClassName Win32_VideoController -ErrorAction Stop)
    if ($videoControllers.Count -eq 0) {
        $gpuRows += '| No detectada por Windows | No disponible | No disponible |'
    }
    else {
        foreach ($gpu in $videoControllers) {
            $vram = 'No informada por Windows'
            if ($null -ne $gpu.AdapterRAM -and [double]$gpu.AdapterRAM -gt 0) {
                $vram = '{0:N2} GB (Win32_VideoController.AdapterRAM)' -f `
                    ([double]$gpu.AdapterRAM / 1GB)
            }

            $gpuRows += '| {0} | {1} | {2} |' -f `
                (ConvertTo-MarkdownCell $gpu.Name),
                (ConvertTo-MarkdownCell $vram),
                (ConvertTo-MarkdownCell $gpu.DriverVersion)
        }
    }
}
catch {
    $gpuRows += '| Error de consulta | No disponible | No disponible |'
    $collectionErrors.Add("GPU: $($_.Exception.Message)")
}

$amdAdapters = @($videoControllers | Where-Object {
    $_.Name -match '(?i)AMD|Radeon|Advanced Micro Devices'
})
$amdDriverVersions = @($amdAdapters | ForEach-Object {
    if ($_.DriverVersion) { [string]$_.DriverVersion }
} | Select-Object -Unique)
if ($amdDriverVersions.Count -gt 0) {
    $amdDriverDescription = $amdDriverVersions -join ', '
}
elseif ($videoControllers.Count -eq 0) {
    $amdDriverDescription = 'No disponible; no se pudo consultar la lista de GPU'
}
else {
    $amdDriverDescription = 'No se detecto adaptador AMD por su nombre en Win32_VideoController'
}

$ramDescription = 'No disponible'
try {
    $computerSystem = Get-CimInstance -ClassName Win32_ComputerSystem -ErrorAction Stop
    $ramDescription = '{0:N2} GB de memoria fisica instalada' -f `
        ([double]$computerSystem.TotalPhysicalMemory / 1GB)
}
catch {
    $collectionErrors.Add("RAM: $($_.Exception.Message)")
}

$diskRows = @()
try {
    $fixedDisks = @(Get-CimInstance -ClassName Win32_LogicalDisk -Filter 'DriveType = 3' -ErrorAction Stop)
    foreach ($disk in $fixedDisks) {
        $diskRows += '| {0} | {1:N2} GB libres de {2:N2} GB |' -f `
            $disk.DeviceID, ([double]$disk.FreeSpace / 1GB), ([double]$disk.Size / 1GB)
    }
    if ($diskRows.Count -eq 0) {
        $diskRows += '| No se detectaron discos fijos | No disponible |'
    }
}
catch {
    $diskRows += '| Error de consulta | No disponible |'
    $collectionErrors.Add("Discos: $($_.Exception.Message)")
}

$pythonVersion = Get-ToolVersion -Name 'python' -Arguments @('--version')
$pythonLauncherVersion = Get-ToolVersion -Name 'py' -Arguments @('--version')
$ffmpegVersion = Get-ToolVersion -Name 'ffmpeg' -Arguments @('-version')
$ffprobeVersion = Get-ToolVersion -Name 'ffprobe' -Arguments @('-version')
$gpuTable = $gpuRows -join [Environment]::NewLine
$diskTable = $diskRows -join [Environment]::NewLine

$errorSection = ''
if ($collectionErrors.Count -gt 0) {
    $errorLines = $collectionErrors | ForEach-Object { "- $(ConvertTo-MarkdownCell $_)" }
    $errorSection = "`r`n## Consultas con error`r`n`r`n$($errorLines -join [Environment]::NewLine)`r`n"
}

$report = @"
# Informe de hardware

Generado: $generatedAt
PowerShell: $($PSVersionTable.PSVersion)

## Equipo

- Windows: $(ConvertTo-MarkdownCell $windowsDescription)
- CPU: $(ConvertTo-MarkdownCell $cpuDescription)
- RAM: $(ConvertTo-MarkdownCell $ramDescription)
- Driver AMD: $(ConvertTo-MarkdownCell $amdDriverDescription)

### Adaptadores graficos

| GPU (nombre informado por Windows) | VRAM informada | Driver |
|---|---:|---|
$gpuTable

La VRAM se lee de Win32_VideoController.AdapterRAM. Windows puede informar
un valor limitado o incompleto, especialmente en tarjetas con mas de 4 GB.
Confirma el valor exacto si no coincide con la informacion del fabricante o
con la herramienta del controlador AMD.

### Espacio libre en discos fijos

| Unidad | Espacio |
|---|---:|
$diskTable

## Herramientas encontradas

- Python (python --version): $(ConvertTo-MarkdownCell $pythonVersion)
- Lanzador Python (py --version): $(ConvertTo-MarkdownCell $pythonLauncherVersion)
- FFmpeg (ffmpeg -version): $(ConvertTo-MarkdownCell $ffmpegVersion)
- FFprobe (ffprobe -version): $(ConvertTo-MarkdownCell $ffprobeVersion)

## Estado de backends

| Backend | Estado | Evidencia |
|---|---|---|
| CPU | pendiente de prueba | No se ha ejecutado una prueba de calculo |
| DirectML | pendiente de prueba | No se ha ejecutado una prueba |
| ROCm | pendiente de prueba | No se ha ejecutado una prueba |
| ZLUDA | pendiente de prueba | No se ha ejecutado una prueba |

No se declara compatibilidad de hardware o backend sin una prueba reproducible.
$errorSection
"@

Set-Content -LiteralPath $reportPath -Value $report -Encoding UTF8
Write-Output "Informe guardado en: $reportPath"
