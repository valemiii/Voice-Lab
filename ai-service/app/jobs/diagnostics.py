"""Trabajo "hardware_diagnostics" (Paso 12): `run_diagnostics()`.

Detecta el hardware, lista los backends y, para cada backend disponible, mide la MISMA conversión
real (audio de prueba de 10 s generado con FFmpeg, modelo Listo de la usuaria). El resultado se
guarda en <datos>/hardware_report.json. Sin modelo Listo, el informe dice que no se pudo medir.

Corre en el proceso hijo del trabajo: no usa la base de datos.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.engines.applio import APPLIO_VERSION, ApplioNotInstalled, locate_applio
from app.engines.compute import detect_hardware, list_supported_backends
from app.engines.conversion import ConversionCancelled, ConversionFailed, ConversionParams
from app.engines.conversion.applio_adapter import ApplioConversionEngine
from app.jobs.export import INDEX_FILE, METADATA_FILE, MODEL_FILE
from app.jobs.extract import read_json
from app.jobs.prepare import _ffmpeg
from app.jobs.train import write_json
from app.jobs.worker import JobCancelled, JobContext, JobFailure
from app.storage import AudioValidationError, probe_audio, safe_path

REPORT_FILE = "hardware_report.json"
TEST_SECONDS = 10


def _test_audio(ffmpeg: str, target: Path) -> None:
    """Tono con vibrato (tiene tono que extraer), 40 kHz mono, 10 s."""
    creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    result = subprocess.run(
        [
            ffmpeg, "-v", "error", "-nostdin", "-y", "-f", "lavfi",
            "-i", f"sine=frequency=220:duration={TEST_SECONDS}",
            "-af", "vibrato=f=5:d=0.5", "-ar", "40000", "-ac", "1", str(target),
        ],  # fmt: skip
        capture_output=True,
        creationflags=creationflags,
    )
    if result.returncode != 0 or not target.is_file():
        raise JobFailure("ffmpeg_failed", "FFmpeg no pudo crear el audio de prueba.")


def _measure(
    context: JobContext, engine: ApplioConversionEngine, backend_id: str, model_dir: Path, work: Path, embedder: str
) -> dict[str, Any]:
    output = work / f"{backend_id}.wav"
    started = time.monotonic()
    try:
        result = engine.convert_audio(
            work / "input.wav",
            output,
            model_dir / MODEL_FILE,
            model_dir / INDEX_FILE,
            ConversionParams(),
            embedder=embedder,
            on_line=lambda line: context.log(f"[applio] {line}"),
            should_cancel=lambda: context.cancel_requested,
        )
        seconds = round(time.monotonic() - started, 2)
        probe = probe_audio(result.output_path)
    except ConversionCancelled:
        raise JobCancelled() from None
    except (ConversionFailed, AudioValidationError) as exc:
        return {"backend": backend_id, "ok": False, "error": str(exc), "seconds": None}
    return {
        "backend": backend_id,
        "ok": True,
        "device": result.device,
        "seconds": seconds,
        "engine_seconds": result.engine_seconds,
        "audio_seconds": TEST_SECONDS,
        "output_seconds": probe.duration_seconds,
        # < 1 = más rápido que el tiempo real.
        "seconds_per_audio_second": round(seconds / TEST_SECONDS, 2),
        "error": None,
    }


def hardware_diagnostics_job(context: JobContext, params: dict[str, Any]) -> None:
    data_dir = Path(params["data_dir"])
    model_id = params.get("model_id")
    context.progress(None, "Detectando", "Detectando el hardware")
    detect_hardware.cache_clear()
    hardware = detect_hardware()
    backends = list_supported_backends(hardware)
    report: dict[str, Any] = {
        "created_at": datetime.now(UTC).isoformat(),
        "engine": f"Applio {APPLIO_VERSION}",
        "hardware": hardware.to_dict(),
        "backends": [status.to_dict() for status in backends],
        "measurements": [],
        "model": None,
        "note": None,
    }

    if not model_id:
        report["note"] = "No hay ningún modelo Listo: no se pudo medir la conversión."
    else:
        try:
            engine = ApplioConversionEngine(locate_applio())
        except ApplioNotInstalled as exc:
            raise JobFailure("applio_missing", str(exc)) from None
        model_dir = safe_path(data_dir, "models", str(model_id))
        record = read_json(model_dir / METADATA_FILE) or {}
        embedder = str(record.get("applio", {}).get("embedder") or "contentvec")
        report["model"] = {"id": model_id, "name": record.get("name")}
        work = safe_path(data_dir, "temp", "diagnostics", context.job_id)
        work.mkdir(parents=True, exist_ok=True)
        try:
            _test_audio(_ffmpeg(), work / "input.wav")
            available = [status for status in backends if status.state == "available"]
            for index, status in enumerate(available):
                context.progress(
                    index * 100 / len(available), f"Midiendo {status.label}", f"Convirtiendo {TEST_SECONDS} s de prueba"
                )
                report["measurements"].append(_measure(context, engine, status.id, model_dir, work, embedder))
        finally:
            shutil.rmtree(work, ignore_errors=True)

    write_json(data_dir / REPORT_FILE, report)
    measured = [m for m in report["measurements"] if m["ok"]]
    summary = ", ".join(f"{m['backend'].upper()} {m['seconds']:.0f} s" for m in measured) or "sin medición"
    context.progress(100, "Terminado", f"Diagnóstico guardado ({summary})")
