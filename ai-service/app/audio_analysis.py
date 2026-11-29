"""Análisis de calidad de una grabación con FFmpeg (sin modificar el archivo).

Usa los filtros `volumedetect` (volumen medio, pico e histograma de muestras a 0 dB) y
`silencedetect` (tramos de silencio). Los umbrales son orientativos: generan avisos para
que la usuaria revise, no rechazan el archivo.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from app.storage import AudioProbe, AudioValidationError, probe_audio

SILENCE_THRESHOLD_DB = -45
SILENCE_MIN_SECONDS = 0.5
MAX_SILENCE_RATIO = 0.4
CLIPPED_SAMPLES_WARNING = 10
LOW_MEAN_DB = -35.0
HIGH_MEAN_DB = -10.0
MIN_SAMPLE_RATE = 16000
MIN_DURATION_SECONDS = 1.0
# Un pico por debajo de esto es ruido de fondo o silencio digital, no voz.
NO_SOUND_PEAK_DB = -60.0
_ANALYSIS_TIMEOUT_S = 600

_MEAN = re.compile(r"mean_volume:\s*(-?[\d.]+|-inf) dB")
_MAX = re.compile(r"max_volume:\s*(-?[\d.]+|-inf) dB")
_CLIPPED = re.compile(r"histogram_0db:\s*(\d+)")
_SILENCE_START = re.compile(r"silence_start:\s*(-?[\d.]+)")
_SILENCE_END = re.compile(r"silence_end:\s*(-?[\d.]+)\s*\|\s*silence_duration:\s*([\d.]+)")


@dataclass
class AudioAnalysis:
    probe: AudioProbe
    mean_volume_db: float | None
    max_volume_db: float | None
    clipped_samples: int
    silence_seconds: float
    warnings: list[str] = field(default_factory=list)


def find_ffmpeg() -> str | None:
    return os.getenv("VOICELAB_FFMPEG") or shutil.which("ffmpeg")


def _db(match: re.Match | None) -> float | None:
    if match is None or match.group(1) == "-inf":
        return None
    return float(match.group(1))


def analyze_audio(path: Path) -> AudioAnalysis:
    """Valida con ffprobe y mide la calidad. Lanza AudioValidationError si no es audio válido."""
    probe = probe_audio(path)
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise AudioValidationError("No se encontró ffmpeg; instala FFmpeg para analizar audio.")
    try:
        result = subprocess.run(
            [
                ffmpeg, "-hide_banner", "-nostats", "-v", "info", "-i", str(path), "-vn",
                "-af", f"silencedetect=noise={SILENCE_THRESHOLD_DB}dB:d={SILENCE_MIN_SECONDS},volumedetect",
                "-f", "null", "-",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_ANALYSIS_TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise AudioValidationError("El análisis tardó demasiado.") from exc
    if result.returncode != 0:
        raise AudioValidationError("FFmpeg no pudo decodificar el audio; puede estar dañado.")

    log = result.stderr
    duration = probe.duration_seconds or 0.0
    silence = sum(float(m.group(2)) for m in _SILENCE_END.finditer(log))
    starts = [float(m.group(1)) for m in _SILENCE_START.finditer(log)]
    ends = list(_SILENCE_END.finditer(log))
    if len(starts) > len(ends) and duration:  # silencio hasta el final sin silence_end
        silence += max(0.0, duration - starts[-1])
    clipped = sum(int(m.group(1)) for m in _CLIPPED.finditer(log))
    analysis = AudioAnalysis(
        probe=probe,
        mean_volume_db=_db(_MEAN.search(log)),
        max_volume_db=_db(_MAX.search(log)),
        clipped_samples=clipped,
        silence_seconds=round(min(silence, duration) if duration else silence, 2),
    )
    analysis.warnings = _warnings(analysis, duration)
    return analysis


def _warnings(analysis: AudioAnalysis, duration: float) -> list[str]:
    warnings: list[str] = []
    probe = analysis.probe
    if duration and duration < MIN_DURATION_SECONDS:
        warnings.append("Grabación muy corta (menos de 1 s).")
    if analysis.max_volume_db is None or analysis.max_volume_db < NO_SOUND_PEAK_DB or analysis.mean_volume_db is None:
        warnings.append("No se detectó sonido: la grabación parece estar en silencio.")
        return warnings
    if analysis.clipped_samples >= CLIPPED_SAMPLES_WARNING:
        warnings.append(
            f"Posible saturación (clipping): {analysis.clipped_samples} muestras al máximo. "
            "Graba con menos ganancia."
        )
    if duration and analysis.silence_seconds / duration > MAX_SILENCE_RATIO:
        percent = round(100 * analysis.silence_seconds / duration)
        warnings.append(f"Silencio excesivo: {percent} % de la grabación.")
    if analysis.mean_volume_db < LOW_MEAN_DB:
        warnings.append(f"Volumen muy bajo (media {analysis.mean_volume_db:.1f} dB).")
    elif analysis.mean_volume_db > HIGH_MEAN_DB:
        warnings.append(f"Volumen muy alto (media {analysis.mean_volume_db:.1f} dB).")
    if probe.sample_rate and probe.sample_rate < MIN_SAMPLE_RATE:
        warnings.append(f"Frecuencia de muestreo baja ({probe.sample_rate} Hz); se recomienda 32 kHz o más.")
    return warnings
