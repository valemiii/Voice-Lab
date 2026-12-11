"""Paso 21: guardar una copia de un resultado en WAV, MP3 o FLAC donde elija la usuaria.

El resultado interno solo se lee. La copia se prepara en un archivo provisional junto al destino
y solo lo sustituye cuando está completa: un fallo nunca deja a medias ni pierde lo que hubiera.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import uuid
from pathlib import Path

from app.audio_analysis import find_ffmpeg
from app.storage import AudioValidationError, probe_audio

EXPORT_FORMATS = (".wav", ".mp3", ".flac")
_TIMEOUT_S = 280
# MP3 no admite 40 kHz (la frecuencia habitual de los modelos).
_MP3_RATES = (8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000)
_WRITE_HELP = "Comprueba que puedes escribir en esa carpeta, que hay espacio y que el archivo no está abierto."


class ExportError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def mp3_rate(rate: int | None) -> int:
    """La misma frecuencia si MP3 la admite; si no, la siguiente más alta."""
    return next((r for r in _MP3_RATES if rate and r >= rate), _MP3_RATES[-1])


def _encode(source: Path, target: Path) -> None:
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise ExportError(503, "No se encontró FFmpeg. Instálalo y añádelo al PATH.")
    if target.suffix.lower() == ".mp3":
        codec = ["-c:a", "libmp3lame", "-q:a", "0", "-ar", str(mp3_rate(probe_audio(source).sample_rate))]
    else:
        codec = ["-c:a", "flac"]
    arguments = [ffmpeg, "-v", "error", "-nostdin", "-n", "-i", str(source), "-map", "0:a:0", *codec, str(target)]
    try:
        result = subprocess.run(arguments, capture_output=True, timeout=_TIMEOUT_S, check=False)
    except subprocess.TimeoutExpired:
        raise ExportError(500, "FFmpeg tardó demasiado en crear el archivo.") from None
    if result.returncode != 0:
        raise ExportError(500, f"FFmpeg no pudo crear el archivo. {_WRITE_HELP}")


def export_audio(source: Path, target: Path, data_dir: Path, *, overwrite: bool) -> Path:
    if not target.is_absolute():
        raise ExportError(422, "La ruta de destino debe ser absoluta.")
    extension = target.suffix.lower()
    if extension not in EXPORT_FORMATS:
        raise ExportError(422, "Formato no admitido. Guarda como WAV, MP3 o FLAC.")
    if not target.parent.is_dir():
        raise ExportError(404, "La carpeta de destino no existe.")
    target = target.resolve()
    if target.is_relative_to(data_dir.resolve()):
        raise ExportError(409, "Elige una carpeta fuera de la carpeta de datos de Voice Lab.")
    if target.is_dir():
        raise ExportError(409, "Ya existe una carpeta con ese nombre.")
    if target.exists() and not overwrite:
        raise ExportError(409, f"Ya existe «{target.name}» en esa carpeta. Elige otro nombre.")

    partial = target.with_name(f"voicelab-{uuid.uuid4().hex}{extension}")
    try:
        if extension == ".wav":
            shutil.copyfile(source, partial)  # los resultados ya son WAV: copia exacta
        else:
            _encode(source, partial)
        probe_audio(partial)
        os.replace(partial, target)
    except AudioValidationError as exc:
        raise ExportError(500, f"El archivo creado no es válido: {exc}") from None
    except OSError:
        raise ExportError(500, f"No se pudo guardar el archivo. {_WRITE_HELP}") from None
    finally:
        try:
            partial.unlink(missing_ok=True)
        except OSError:
            pass
    return target
