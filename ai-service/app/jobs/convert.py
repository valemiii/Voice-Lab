"""Trabajo "convert_audio" (Paso 10): audio externo -> voz del modelo de «Mis modelos».

- La API ya copió el audio de la usuaria a inputs/<conversión>/ (el original solo se lee).
- Se comprueba que el modelo y su índice no cambiaron desde que se exportaron (SHA-256).
- FFmpeg pasa la copia a WAV (Applio lee con soundfile, que no abre M4A) y Applio
  (`core.py infer`) convierte. El resultado se valida con ffprobe.
- outputs/<conversión>/ queda con el audio convertido y conversion.json (parámetros, modelo,
  dispositivo, duraciones). Si algo falla o se cancela, esa carpeta no queda a medias.

Corre en el proceso hijo del trabajo: no usa la base de datos.
"""

from __future__ import annotations

import re
import shutil
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.engines.applio import APPLIO_COMMIT, APPLIO_VERSION, ApplioNotInstalled, locate_applio
from app.engines.conversion import ConversionCancelled, ConversionFailed, ConversionParams
from app.engines.conversion.applio_adapter import ApplioConversionEngine
from app.jobs.export import INDEX_FILE, METADATA_FILE, MODEL_FILE
from app.jobs.extract import read_json
from app.jobs.prepare import _convert_to_wav, _ffmpeg
from app.jobs.train import write_json
from app.jobs.worker import JobCancelled, JobContext, JobFailure
from app.storage import AudioValidationError, probe_audio, safe_path, sha256_of

RESULT_FILE = "conversion.json"
_UNSAFE = re.compile(r"[^\w\- ]+", re.UNICODE)


def output_name(original_name: str, model_name: str) -> str:
    """Nombre legible y seguro para Windows: «<audio> - <modelo>.wav»."""

    def clean(text: str, fallback: str) -> str:
        text = _UNSAFE.sub("", text).strip(" .-_")[:60].strip(" .-_")
        return text or fallback

    return f"{clean(Path(original_name).stem, 'audio')} - {clean(model_name, 'modelo')}.wav"


def check_exported_model(data_dir: Path, model_id: str) -> tuple[Path, dict[str, Any]]:
    """Carpeta y model.json de un modelo de «Mis modelos» si sus archivos no cambiaron (SHA-256)."""
    model_dir = safe_path(data_dir, "models", model_id)
    record = read_json(model_dir / METADATA_FILE)
    if not record or not isinstance(record.get("files"), dict):
        raise JobFailure("invalid_model", "Falta model.json del modelo o está dañado.")
    for file_name in (MODEL_FILE, INDEX_FILE):
        path = model_dir / file_name
        expected = record["files"].get(file_name, {}).get("sha256")
        if not path.is_file() or sha256_of(path) != expected:
            raise JobFailure("invalid_model", f"{file_name} falta o cambió desde que se exportó el modelo.")
    return model_dir, record


def model_summary(model_id: str, record: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": model_id,
        "name": record.get("name"),
        "model_sha256": record["files"][MODEL_FILE]["sha256"],
        "index_sha256": record["files"][INDEX_FILE]["sha256"],
    }


def convert_audio_job(context: JobContext, params: dict[str, Any]) -> None:
    data_dir = Path(params["data_dir"])
    conversion_id = str(params["conversion_id"])
    model_id = str(params["model_id"])
    settings = ConversionParams(**params["parameters"])
    try:
        applio = locate_applio()
    except ApplioNotInstalled as exc:
        raise JobFailure("applio_missing", str(exc)) from None
    ffmpeg = _ffmpeg()
    engine = ApplioConversionEngine(applio)

    # 1. El modelo, tal como se exportó.
    context.progress(None, "Comprobando", "Comprobando el modelo (SHA-256)")
    model_dir, record = check_exported_model(data_dir, model_id)
    context.check_cancelled()

    # 2. La copia del audio de entrada.
    source = safe_path(data_dir, *str(params["input_path"]).split("/"))
    if not source.is_file() or sha256_of(source) != params["input_sha256"]:
        raise JobFailure("input_changed", "La copia del audio de entrada falta o cambió.")

    target = safe_path(data_dir, "outputs", conversion_id)
    if target.exists():
        raise JobFailure("already_exists", "Ya existe una carpeta para esta conversión.")
    work = target / "work"
    work.mkdir(parents=True)
    started = time.monotonic()
    try:
        context.progress(None, "Preparando", "Pasando el audio a WAV con FFmpeg")
        input_wav = work / "input.wav"
        _convert_to_wav(ffmpeg, source, input_wav)
        context.check_cancelled()

        context.progress(None, "Convirtiendo", "Applio está convirtiendo el audio")
        try:
            result = engine.convert_audio(
                input_wav,
                work / "output.wav",
                model_dir / MODEL_FILE,
                model_dir / INDEX_FILE,
                settings,
                embedder=str(record.get("applio", {}).get("embedder") or "contentvec"),
                on_line=lambda line: context.log(f"[applio] {line}"),
                should_cancel=lambda: context.cancel_requested,
            )
        except ConversionCancelled:
            raise JobCancelled() from None
        except ConversionFailed as exc:
            raise JobFailure(exc.code, exc.message) from None

        context.progress(None, "Comprobando", "Comprobando el audio convertido")
        try:
            output_probe = probe_audio(result.output_path)
        except AudioValidationError as exc:
            raise JobFailure("invalid_output", f"El audio convertido no es válido: {exc}") from None
        input_probe = probe_audio(source)
        final = target / output_name(str(params["original_name"]), str(record.get("name", "")))
        result.output_path.replace(final)
        shutil.rmtree(work)
        summary = {
            "id": conversion_id,
            "engine": engine.name,
            "engine_version": APPLIO_VERSION,
            "engine_commit": APPLIO_COMMIT,
            "device": result.device,
            "parameters": {
                "pitch": settings.pitch,
                "f0_method": settings.f0_method,
                "index_rate": settings.index_rate,
                "protect": settings.protect,
                "volume_envelope": settings.volume_envelope,
                "embedder": record.get("applio", {}).get("embedder"),
            },
            "model": model_summary(model_id, record),
            "input": {
                "original_name": params["original_name"],
                "stored_path": params["input_path"],
                "sha256": params["input_sha256"],
                "duration_seconds": input_probe.duration_seconds,
            },
            "output": {
                "file": final.name,
                "sha256": sha256_of(final),
                "size_bytes": final.stat().st_size,
                "duration_seconds": output_probe.duration_seconds,
                "sample_rate": output_probe.sample_rate,
            },
            "engine_seconds": result.engine_seconds,
            "total_seconds": round(time.monotonic() - started, 2),
            "finished_at": datetime.now(UTC).isoformat(),
        }
        write_json(target / RESULT_FILE, summary)
    except BaseException:
        # Nada a medias en outputs/.
        shutil.rmtree(target, ignore_errors=True)
        raise
    seconds = summary["output"]["duration_seconds"] or 0
    device = "CPU" if result.device == "cpu" else "dispositivo sin confirmar"
    context.progress(100, "Terminado", f"Audio convertido ({seconds:.1f} s) en {summary['total_seconds']:.0f} s ({device})")
