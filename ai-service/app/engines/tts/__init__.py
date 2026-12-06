"""Interfaz de los motores de texto a voz (Paso 18).

Un motor sabe qué voces tiene y convierte un texto en un WAV con una de ellas. No toca la base
de datos ni la cola: lo usa el trabajo `synthesize_text` (app/jobs/tts.py). Las pantallas solo
hablan con la API, así que cambiar de motor no obliga a tocarlas.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

LineCallback = Callable[[str], None]
CancelCheck = Callable[[], bool]


class TtsFailed(RuntimeError):
    """El motor no produjo un audio válido; el mensaje es apto para la usuaria."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class TtsCancelled(Exception):
    pass


@dataclass(frozen=True)
class TtsVoice:
    id: str
    label: str
    language: str
    license: str
    # Leídos de la configuración de la voz instalada (None si no está instalada).
    quality: str | None
    sample_rate: int | None
    speakers: int
    installed: bool
    problem: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TtsSettings:
    """Ajustes que ofrece Voice Lab (solo los que confirma el --help del motor).

    length_scale None = el valor que trae la voz. Mayor que 1 = más lento.
    """

    speaker: int = 0
    length_scale: float | None = None
    sentence_silence: float = 0.0


@dataclass(frozen=True)
class TtsResult:
    output_path: Path
    device: str
    engine_seconds: float


class TextToSpeechEngine(ABC):
    name: str
    version: str

    @abstractmethod
    def list_voices(self) -> list[TtsVoice]:
        """Voces del catálogo, con si están instaladas y por qué no se pueden usar."""

    @abstractmethod
    def synthesize_text(
        self,
        text: str,
        voice: str,
        settings: TtsSettings,
        output_wav: Path,
        *,
        on_line: LineCallback,
        should_cancel: CancelCheck,
    ) -> TtsResult:
        """Escribe en `output_wav` el texto leído con la voz `voice` (id del catálogo)."""
