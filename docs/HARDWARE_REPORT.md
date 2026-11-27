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

## Estado de backends

| Backend | Estado | Evidencia |
|---|---|---|
| CPU | pendiente de prueba | Sin prueba de calculo ejecutada |
| DirectML | pendiente de prueba | Sin prueba ejecutada |
| ROCm | pendiente de prueba | Sin prueba ejecutada |
| ZLUDA | pendiente de prueba | Sin prueba ejecutada |

No se declara compatibilidad hasta contar con evidencia de una prueba real.
