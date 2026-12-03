"""Backends de cálculo (Paso 12): qué hardware hay y con qué puede calcular Applio de verdad.

- `detect_hardware()`: CPU, RAM y GPU que informa Windows (WMI) y el PyTorch del venv de Applio.
- `list_supported_backends()`: CPU (siempre, referencia) y las vías de GPU que admite el commit
  fijado de Applio, cada una con su estado y el MOTIVO. Nunca se declara una GPU disponible sin
  que el PyTorch de Applio la soporte; la evidencia final es la medición de `run_diagnostics`.
- `run_diagnostics()` está en app/jobs/diagnostics.py (es un trabajo de la cola).

Investigación del Paso 12 (docs/DECISIONS.md, docs/HARDWARE_REPORT.md): Applio 3.7.2 en Windows
solo contempla PyTorch ROCm (TheRock) y ZLUDA (assets/zluda/*.bat); no usa DirectML.
"""

from __future__ import annotations

import ctypes
import json
import os
import platform
import re
import subprocess
import sys
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from typing import Any, Literal

from app.engines.applio import ApplioNotInstalled, locate_applio
from app.engines.conversion.applio_adapter import torch_device

BackendState = Literal["available", "unsupported", "failed"]

# Identificadores PCI de las GPU integradas Vega de Ryzen 4000/5000 (arquitectura gfx90c).
_GFX90C_DEVICES = {"1636": "Renoir", "1638": "Cezanne", "164C": "Lucienne", "15E7": "Barcelo"}
_PNP = re.compile(r"VEN_([0-9A-F]{4})&DEV_([0-9A-F]{4})", re.IGNORECASE)


@dataclass(frozen=True)
class GpuInfo:
    name: str
    vendor: str  # "amd", "nvidia", "intel" u "other"
    driver: str | None
    reported_memory_bytes: int | None
    pci_id: str | None
    architecture: str | None  # p. ej. "gfx90c" si se conoce con certeza por el id PCI


@dataclass(frozen=True)
class Hardware:
    os: str
    cpu: str
    logical_cpus: int | None
    ram_bytes: int | None
    gpus: list[GpuInfo] = field(default_factory=list)
    applio_torch: str = "desconocido"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class BackendStatus:
    id: str
    label: str
    state: BackendState
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def ram_bytes() -> int | None:
    """Memoria física total; None si no se puede leer."""
    if sys.platform == "win32":

        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        memory = MemoryStatus()
        memory.dwLength = ctypes.sizeof(MemoryStatus)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
            return int(memory.ullTotalPhys)
        return None
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (ValueError, OSError, AttributeError):
        return None


def parse_gpu(name: str, driver: str | None, memory: Any, pnp: str | None) -> GpuInfo:
    match = _PNP.search(pnp or "")
    vendor_id, device_id = (match.group(1).upper(), match.group(2).upper()) if match else (None, None)
    vendor = {"1002": "amd", "10DE": "nvidia", "8086": "intel"}.get(vendor_id or "", "other")
    architecture = "gfx90c" if vendor == "amd" and device_id in _GFX90C_DEVICES else None
    return GpuInfo(
        name=name,
        vendor=vendor,
        driver=driver,
        reported_memory_bytes=int(memory) if isinstance(memory, (int, float)) and memory > 0 else None,
        pci_id=f"{vendor_id}:{device_id}" if match else None,
        architecture=architecture,
    )


def _windows_wmi() -> tuple[str | None, list[GpuInfo]]:
    """CPU y GPU según WMI (Win32_Processor y Win32_VideoController)."""
    script = (
        "$c=(Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name);"
        "$g=@(Get-CimInstance Win32_VideoController | Select-Object Name,DriverVersion,AdapterRAM,PNPDeviceID);"
        "@{cpu=$c;gpus=$g} | ConvertTo-Json -Depth 3 -Compress"
    )
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        data = json.loads(result.stdout)
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return None, []
    gpus = data.get("gpus") or []
    if isinstance(gpus, dict):
        gpus = [gpus]
    return data.get("cpu"), [
        parse_gpu(str(g.get("Name") or "GPU"), g.get("DriverVersion"), g.get("AdapterRAM"), g.get("PNPDeviceID"))
        for g in gpus
    ]


def os_label(system: str | None = None, release: str | None = None, version: str | None = None) -> str:
    """Windows 11 se identifica como "10" en platform.release(): se distingue por la compilación."""
    system, release, version = system or platform.system(), release or platform.release(), version or platform.version()
    if system == "Windows" and release == "10":
        build = version.split(".")[-1]
        if build.isdigit() and int(build) >= 22000:
            release = "11"
    return f"{system} {release} ({version})"


@lru_cache(maxsize=1)
def detect_hardware() -> Hardware:
    cpu, gpus = _windows_wmi() if sys.platform == "win32" else (None, [])
    try:
        torch_label = torch_device(locate_applio())[1]
    except ApplioNotInstalled:
        torch_label = "Applio no instalado"
    return Hardware(
        os=os_label(),
        cpu=(cpu or platform.processor() or "CPU").strip(),
        logical_cpus=os.cpu_count(),
        ram_bytes=ram_bytes(),
        gpus=gpus,
        applio_torch=torch_label,
    )


class ComputeBackend(ABC):
    """Una forma de calcular con Applio. `status()` dice si se puede usar y por qué."""

    id: str
    label: str

    @abstractmethod
    def status(self, hardware: Hardware, applio_device: str) -> BackendStatus: ...


class CpuBackend(ComputeBackend):
    id = "cpu"
    label = "CPU (procesador)"

    def status(self, hardware: Hardware, applio_device: str) -> BackendStatus:
        threads = f", {hardware.logical_cpus} hilos" if hardware.logical_cpus else ""
        return BackendStatus(self.id, self.label, "available", f"{hardware.cpu}{threads}. Siempre disponible.")


class AmdGpuBackend(ComputeBackend):
    """PyTorch ROCm o ZLUDA: las dos vías AMD que contempla Applio 3.7.2 en Windows."""

    id = "amd_gpu"
    label = "GPU AMD (ROCm / ZLUDA)"

    def status(self, hardware: Hardware, applio_device: str) -> BackendStatus:
        amd = [gpu for gpu in hardware.gpus if gpu.vendor == "amd"]
        if not amd:
            return BackendStatus(self.id, self.label, "unsupported", "No se detectó ninguna GPU AMD.")
        gpu = amd[0]
        if gpu.architecture == "gfx90c":
            return BackendStatus(
                self.id,
                self.label,
                "unsupported",
                f"{gpu.name} es una GPU Vega integrada (gfx90c). AMD no la da por soportada en Windows: "
                "en ROCm TheRock solo «compila» (sin pruebas ni paquete de PyTorch) y el HIP SDK que necesita "
                "ZLUDA no la incluye. Applio calculará en la CPU.",
            )
        if applio_device == "cpu":
            return BackendStatus(
                self.id,
                self.label,
                "unsupported",
                f"{gpu.name}: el PyTorch de Applio es solo para CPU. Esta vía no se ha instalado ni validado.",
            )
        return BackendStatus(
            self.id, self.label, "unsupported", f"{gpu.name}: soporte sin validar en Voice Lab (ejecuta el diagnóstico)."
        )


class DirectMlBackend(ComputeBackend):
    id = "directml"
    label = "DirectML"

    def status(self, hardware: Hardware, applio_device: str) -> BackendStatus:
        return BackendStatus(
            self.id, self.label, "unsupported", "Applio 3.7.2 no usa DirectML (no aparece en su código)."
        )


BACKENDS: list[ComputeBackend] = [CpuBackend(), AmdGpuBackend(), DirectMlBackend()]


def list_supported_backends(hardware: Hardware, failed: set[str] | None = None) -> list[BackendStatus]:
    """Estado de cada backend; los que fallaron en el último diagnóstico quedan como "failed"."""
    try:
        applio_device = torch_device(locate_applio())[0]
    except ApplioNotInstalled:
        applio_device = "unknown"
    statuses = []
    for backend in BACKENDS:
        status = backend.status(hardware, applio_device)
        if failed and status.id in failed and status.state == "available":
            status = BackendStatus(status.id, status.label, "failed", "Falló en el último diagnóstico.")
        statuses.append(status)
    return statuses
