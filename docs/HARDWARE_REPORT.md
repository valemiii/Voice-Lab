# Informe de hardware

Generado por la usuaria al ejecutar `scripts/diagnose_hardware.ps1`:
2026-11-27 09:36:02 -05:00
PowerShell: 5.1.26100.9818

## Equipo

- Windows: Microsoft Windows 11 Home; version 10.0.26200; compilacion 26200; 64 bits
- CPU: AMD Ryzen 5 5500U with Radeon Graphics (6 nucleos, 12 procesadores logicos)
- RAM: 13.85 GB de memoria fisica instalada
- Driver AMD: 31.0.21024.2004

### Adaptadores graficos

| GPU (nombre informado por Windows) | VRAM informada | Driver |
|---|---:|---|
| AMD Radeon(TM) Graphics | 2.00 GB (Win32_VideoController.AdapterRAM) | 31.0.21024.2004 |

El valor de VRAM es el informado por WMI y puede ser limitado o incompleto;
confirmar con la herramienta del controlador AMD si no coincide con el valor
real de memoria grafica disponible.

### Espacio libre en discos fijos

| Unidad | Espacio |
|---|---:|
| C: | 97.83 GB libres de 474.72 GB |

## Herramientas encontradas

- Python: 3.15.0 (`python.exe` y `py.exe` detectados en WindowsApps)
- FFmpeg: 9.1-full_build-www.gyan.dev
- FFprobe: 9.1-full_build-www.gyan.dev

## Estado de backends (Paso 12, 2026-12-03)

GPU identificada por Voice Lab (WMI, `PNPDeviceID`): `PCI\VEN_1002&DEV_164C` = Radeon Vega integrada
del Ryzen 5 5500U (Lucienne), arquitectura **gfx90c** (GCN 5). Windows informa 2,00 GB de memoria.

| Backend | Estado | Evidencia |
|---|---|---|
| CPU | **Disponible (referencia)** | Diagnostico de la usuaria en la app (2026-12-03 07:44): 10 s de audio de prueba con "Ashley v1" convertidos en 39,9 s (25,7 s de Applio), 3,99 s por segundo de audio. Medicion previa de Claude: 56,5 s. Conversiones de la usuaria en la app: 24-42 s para 2-12 s de audio. Entrenamiento: ~4,5 min por epoca (79 segmentos, lote 4) |
| ROCm (PyTorch de AMD TheRock) | No admitido en esta GPU | Applio 3.7.2 lo contempla (`core.py`, `rvc/lib/zluda.py`), pero en `SUPPORTED_GPUS.md` de TheRock gfx90c solo figura como "Build Passing" en Windows (sin "Sanity Tested" ni "Release Ready") y no se publica PyTorch para gfx90c. No se instala |
| ZLUDA | No admitido en esta GPU | Applio 3.7.2 trae `assets/zluda/patch-zluda-hip*.bat`; ZLUDA necesita el HIP SDK de AMD, que no incluye gfx90c. Solo hay bibliotecas rocBLAS de terceros sin verificar: no se instalan (regla 6) |
| DirectML | No admitido | Applio 3.7.2 no lo usa (no aparece en su codigo) |

Conclusion: Voice Lab calcula en CPU. No se probo ninguna GPU porque ninguna via de Applio admite
gfx90c en Windows de forma oficial (la guia pide probar solo la que corresponda a esta GPU).
El diagnostico se puede repetir desde Configuracion -> Aceleracion; el resultado queda en
`<carpeta de datos>/hardware_report.json`.

Fuentes (consultadas 2026-12-03): https://github.com/ROCm/TheRock/blob/main/SUPPORTED_GPUS.md,
https://github.com/ROCm/TheRock/blob/main/RELEASES.md, https://github.com/lshqqytiger/ZLUDA.
