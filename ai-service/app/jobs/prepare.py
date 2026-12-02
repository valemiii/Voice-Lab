"""Trabajo "prepare_dataset" (Paso 13): preparar un dataset para entrenar con Applio.

Todo ocurre sobre COPIAS dentro de experiments/<id>/:
  input/NNNN.wav   conversión a WAV de cada grabación incluida (FFmpeg; la copia interna no se toca)
  applio/model/    salida de `core.py preprocess` (sliced_audios/<sid>_<idx0>_<idx1>.wav)
  manifest.json    archivos incluidos/excluidos, configuración, hashes y origen de cada segmento

Corre en el proceso hijo del trabajo: no usa la base de datos.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from app.engines.applio import (
    APPLIO_COMMIT,
    APPLIO_MODEL_NAME,
    APPLIO_VERSION,
    ApplioCancelled,
    ApplioNotInstalled,
    locate_applio,
    run_core,
)
from app.jobs.worker import JobCancelled, JobContext, JobFailure
from app.storage import safe_path, sha256_of

# Opciones de `core.py preprocess --help` (Applio 3.7.2). Se pasan explícitas para que el
# manifiesto registre exactamente lo que se usó.
PREPROCESS_DEFAULTS = {
    "cut_preprocess": "Automatic",
    "chunk_len": "3.0",
    "overlap_len": "0.3",
    "normalization_mode": "none",
}
# Extensiones que recorre rvc/train/preprocess/preprocess.py del commit fijado.
_APPLIO_AUDIO_EXTENSIONS = (".wav", ".mp3", ".flac", ".ogg")
_SEGMENT_NAME = re.compile(r"^(\d+)_(\d+)_(\d+)\.wav$")
_TQDM_COUNT = re.compile(r"(\d+)/(\d+) \[")


def wav_duration_seconds(path: Path) -> float | None:
    """Duración de un WAV leyendo la cabecera RIFF (admite PCM y float, que usa Applio)."""
    try:
        with path.open("rb") as handle:
            header = handle.read(12)
            if header[:4] != b"RIFF" or header[8:12] != b"WAVE":
                return None
            byte_rate = None
            while chunk := handle.read(8):
                if len(chunk) < 8:
                    return None
                chunk_id, size = chunk[:4], int.from_bytes(chunk[4:], "little")
                if chunk_id == b"fmt ":
                    fmt = handle.read(size)
                    byte_rate = int.from_bytes(fmt[8:12], "little")
                    continue
                if chunk_id == b"data":
                    return round(size / byte_rate, 3) if byte_rate else None
                handle.seek(size + (size % 2), os.SEEK_CUR)
    except OSError:
        return None
    return None


def _ffmpeg() -> str:
    found = os.getenv("VOICELAB_FFMPEG") or shutil.which("ffmpeg")
    if not found:
        raise JobFailure("ffmpeg_missing", "No se encontró FFmpeg. Instálalo y añádelo al PATH.")
    return found


def _convert_to_wav(ffmpeg: str, source: Path, target: Path) -> None:
    creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    result = subprocess.run(
        [ffmpeg, "-v", "error", "-nostdin", "-i", str(source), "-vn", "-c:a", "pcm_f32le", str(target)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=creationflags,
    )
    if result.returncode != 0 or not target.is_file():
        raise JobFailure("convert_failed", f"No se pudo convertir «{source.name}» a WAV: {result.stderr.strip()[:300]}")


def _write_json(path: Path, data: dict[str, Any]) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def prepare_dataset_job(context: JobContext, params: dict[str, Any]) -> None:
    data_dir = Path(params["data_dir"])
    experiment_id = str(params["experiment_id"])
    sample_rate = int(params["sample_rate"])
    cpu_cores = int(params["cpu_cores"])
    files: list[dict[str, Any]] = params["files"]
    if not files:
        raise JobFailure("no_files", "No hay grabaciones incluidas para preparar.")

    try:
        applio = locate_applio()
    except ApplioNotInstalled as exc:
        raise JobFailure("applio_missing", str(exc)) from None
    ffmpeg = _ffmpeg()

    experiment_dir = safe_path(data_dir, "experiments", experiment_id)
    input_dir = experiment_dir / "input"
    applio_dir = experiment_dir / "applio"
    model_dir = applio_dir / APPLIO_MODEL_NAME
    if input_dir.exists() or applio_dir.exists():
        raise JobFailure("experiment_exists", "Este experimento ya tiene datos preparados.")
    input_dir.mkdir(parents=True)

    # 1. Copias en WAV. Se comprueba que la copia interna no cambió desde la importación.
    included: list[dict[str, Any]] = []
    for number, item in enumerate(files):
        context.check_cancelled()
        context.progress(None, "Convirtiendo", f"Convirtiendo grabaciones a WAV ({number + 1}/{len(files)})")
        source = safe_path(data_dir, *PurePosixPath(item["stored_path"]).parts)
        if not source.is_file():
            raise JobFailure("file_missing", f"No se encontró la copia interna de «{item['original_name']}».")
        if sha256_of(source) != item["checksum"]:
            raise JobFailure("checksum_mismatch", f"La copia interna de «{item['original_name']}» cambió desde que se importó.")
        input_name = f"{number:04d}.wav"
        _convert_to_wav(ffmpeg, source, input_dir / input_name)
        context.log(f"{item['original_name']} -> input/{input_name}")
        included.append(
            {
                "file_id": item["id"],
                "original_name": item["original_name"],
                "stored_path": item["stored_path"],
                "sha256": item["checksum"],
                "input_name": input_name,
                "input_sha256": sha256_of(input_dir / input_name),
            }
        )

    # Mismo recorrido que preprocess.py: el índice idx0 es el orden de os.walk sobre input/.
    walk_order = [
        name for name in next(os.walk(input_dir))[2] if name.lower().endswith(_APPLIO_AUDIO_EXTENSIONS)
    ]
    by_input = {entry["input_name"]: entry for entry in included}
    for idx0, name in enumerate(walk_order):
        by_input[name]["applio_index"] = idx0

    # 2. Cortar con Applio.
    config = {"sample_rate": sample_rate, "cpu_cores": cpu_cores, **PREPROCESS_DEFAULTS, "noise_reduction": False}
    arguments = [
        "preprocess",
        "--model-name", APPLIO_MODEL_NAME,
        "--dataset-path", str(input_dir),
        "--sample-rate", str(sample_rate),
        "--cpu-cores", str(cpu_cores),
        "--cut-preprocess", PREPROCESS_DEFAULTS["cut_preprocess"],
        "--chunk-len", PREPROCESS_DEFAULTS["chunk_len"],
        "--overlap-len", PREPROCESS_DEFAULTS["overlap_len"],
        "--normalization-mode", PREPROCESS_DEFAULTS["normalization_mode"],
    ]
    context.log("Applio: core.py " + " ".join(arguments))
    context.progress(None, "Cortando", "Applio está cortando las grabaciones en segmentos")

    def on_line(line: str) -> None:
        context.log(f"[applio] {line}")
        match = _TQDM_COUNT.search(line)
        if match:
            done, total = match.groups()
            context.progress(None, "Cortando", f"Applio está cortando las grabaciones ({done}/{total})")

    try:
        code = run_core(applio, arguments, applio_dir, on_line=on_line, should_cancel=lambda: context.cancel_requested)
    except ApplioCancelled:
        raise JobCancelled() from None
    # Applio puede terminar con código 0 aunque falle: se comprueba lo que produjo.
    sliced_dir = model_dir / "sliced_audios"
    segment_files = sorted(sliced_dir.glob("*.wav")) if sliced_dir.is_dir() else []
    if code != 0 or not segment_files:
        raise JobFailure("preprocess_failed", "Applio no generó segmentos. Revisa el registro del trabajo.")

    # 3. Manifiesto: cada segmento apunta a su grabación original.
    context.progress(None, "Manifiesto", "Registrando segmentos")
    by_index = {entry["applio_index"]: entry for entry in included}
    segments = []
    for segment in segment_files:
        match = _SEGMENT_NAME.match(segment.name)
        source = by_index.get(int(match.group(2))) if match else None
        if source is None:
            raise JobFailure("untraceable_segment", f"No se pudo rastrear el segmento {segment.name} hasta su original.")
        duration = wav_duration_seconds(segment)
        source.setdefault("segments", 0)
        source["segments"] += 1
        source.setdefault("segment_seconds", 0.0)
        source["segment_seconds"] = round(source["segment_seconds"] + (duration or 0.0), 3)
        segments.append(
            {
                "path": segment.relative_to(experiment_dir).as_posix(),
                "source_file_id": source["file_id"],
                "sha256": sha256_of(segment),
                "duration_seconds": duration,
            }
        )
    for entry in included:
        entry.setdefault("segments", 0)
        entry.setdefault("segment_seconds", 0.0)

    manifest = {
        "manifest_version": 1,
        "experiment_id": experiment_id,
        "dataset_id": params["dataset_id"],
        "created_at": datetime.now(UTC).isoformat(),
        "engine": {"name": "applio", "version": APPLIO_VERSION, "commit": APPLIO_COMMIT},
        "preprocess": config,
        "included": included,
        "excluded": params.get("excluded", []),
        "segments": segments,
        "totals": {
            "included_files": len(included),
            "excluded_files": len(params.get("excluded", [])),
            "segments": len(segments),
            "segment_seconds": round(sum(s["duration_seconds"] or 0.0 for s in segments), 3),
        },
    }
    _write_json(experiment_dir / "manifest.json", manifest)
    empty = [entry["original_name"] for entry in included if entry["segments"] == 0]
    if empty:
        context.log("Sin segmentos (demasiado cortas o silenciosas): " + ", ".join(empty))
    context.progress(100, "Terminado", f"{len(segments)} segmentos listos")
