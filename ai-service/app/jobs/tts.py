"""Trabajo "synthesize_text" (Paso 18): texto -> WAV con una voz base de Piper.

- Comprueba la voz (SHA-256 contra engines/piper/voices.json) y llama al adaptador.
- outputs/tts/<síntesis>/ queda con speech.wav y tts.json (texto, voz, ajustes, motor,
  dispositivo y duración). Si algo falla o se cancela, esa carpeta no queda a medias.
- Es la voz base: el Paso 19 la convertirá con el modelo de la usuaria.

Corre en el proceso hijo del trabajo: no usa la base de datos.
"""

from __future__ import annotations

import shutil
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.engines.tts import TtsCancelled, TtsFailed, TtsSettings
from app.engines.tts.piper_adapter import PiperNotInstalled, PiperTtsEngine, locate_piper, normalize_text
from app.jobs.train import write_json
from app.jobs.worker import JobCancelled, JobContext, JobFailure
from app.storage import AudioValidationError, probe_audio, safe_path, sha256_of

SPEECH_FILE = "speech.wav"
RESULT_FILE = "tts.json"


def synthesize_text_job(context: JobContext, params: dict[str, Any]) -> None:
    data_dir = Path(params["data_dir"])
    synthesis_id = str(params["synthesis_id"])
    settings = TtsSettings(**params["settings"])
    try:
        engine = PiperTtsEngine(locate_piper())
    except PiperNotInstalled as exc:
        raise JobFailure("piper_missing", str(exc)) from None

    target = safe_path(data_dir, "outputs", "tts", synthesis_id)
    if target.exists():
        raise JobFailure("already_exists", "Ya existe una carpeta para esta síntesis.")
    target.mkdir(parents=True)
    started = time.monotonic()
    try:
        context.progress(None, "Generando", "Piper está leyendo el texto")
        try:
            result = engine.synthesize_text(
                str(params["text"]),
                str(params["voice_id"]),
                settings,
                target / SPEECH_FILE,
                on_line=lambda line: context.log(f"[piper] {line}"),
                should_cancel=lambda: context.cancel_requested,
            )
        except TtsCancelled:
            raise JobCancelled() from None
        except TtsFailed as exc:
            raise JobFailure(exc.code, exc.message) from None

        context.progress(None, "Comprobando", "Comprobando el audio generado")
        try:
            probe = probe_audio(result.output_path)
        except AudioValidationError as exc:
            raise JobFailure("invalid_output", f"El audio generado no es válido: {exc}") from None
        voice = next(v for v in engine.list_voices() if v.id == params["voice_id"])
        summary = {
            "id": synthesis_id,
            "engine": engine.name,
            "engine_version": engine.version,
            "device": result.device,
            "voice": {"id": voice.id, "label": voice.label, "language": voice.language, "license": voice.license},
            "text": normalize_text(str(params["text"])),
            "settings": {
                "speaker": settings.speaker,
                "length_scale": settings.length_scale,
                "sentence_silence": settings.sentence_silence,
            },
            "output": {
                "file": SPEECH_FILE,
                "sha256": sha256_of(result.output_path),
                "size_bytes": result.output_path.stat().st_size,
                "duration_seconds": probe.duration_seconds,
                "sample_rate": probe.sample_rate,
            },
            "engine_seconds": result.engine_seconds,
            "total_seconds": round(time.monotonic() - started, 2),
            "finished_at": datetime.now(UTC).isoformat(),
        }
        write_json(target / RESULT_FILE, summary)
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise
    seconds = summary["output"]["duration_seconds"] or 0
    context.progress(100, "Terminado", f"Audio generado ({seconds:.1f} s) en {summary['total_seconds']:.0f} s (CPU)")
