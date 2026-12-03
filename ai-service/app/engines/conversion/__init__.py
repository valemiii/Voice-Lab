"""Interfaz de los motores de conversión de voz (Paso 10).

Un motor sabe inspeccionar un modelo, decir qué parámetros admite y convertir un audio WAV
con un modelo. No toca la base de datos ni la cola: lo usan los trabajos (app/jobs/convert.py).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

LineCallback = Callable[[str], None]
CancelCheck = Callable[[], bool]


class ConversionFailed(RuntimeError):
    """El motor no produjo un audio válido; el mensaje es apto para la usuaria."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class ConversionCancelled(Exception):
    pass


@dataclass(frozen=True)
class ConversionParams:
    """Parámetros que Voice Lab ofrece (solo los que confirma el --help del motor)."""

    pitch: int = 0
    f0_method: str = "rmvpe"
    index_rate: float = 0.3
    protect: float = 0.33
    volume_envelope: float = 1.0


@dataclass(frozen=True)
class ConversionResult:
    output_path: Path
    device: str
    # Segundos que informa el motor para la conversión en sí (sin cargar el proceso), si los da.
    engine_seconds: float | None


class VoiceConversionEngine(ABC):
    name: str

    @abstractmethod
    def get_capabilities(self) -> dict[str, Any]:
        """Parámetros admitidos con su rango y valor por defecto, y dispositivo que se usará."""

    @abstractmethod
    def inspect_model(self, model_path: Path, *, on_line: LineCallback, should_cancel: CancelCheck) -> dict[str, Any]:
        """Metadatos reales que el motor lee del archivo del modelo. ConversionFailed si no lo puede leer."""

    @abstractmethod
    def convert_audio(
        self,
        input_wav: Path,
        output_wav: Path,
        model_path: Path,
        index_path: Path,
        params: ConversionParams,
        *,
        embedder: str,
        on_line: LineCallback,
        should_cancel: CancelCheck,
    ) -> ConversionResult:
        """Convierte `input_wav` con el modelo y escribe `output_wav` (WAV)."""
