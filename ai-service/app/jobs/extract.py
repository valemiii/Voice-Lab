"""Trabajo "extract_features" (Paso 14): `core.py extract` sobre una preparación terminada.

Applio lee experiments/<id>/applio/model/sliced_audios y escribe f0/, f0_voiced/, extracted/,
config.json y filelist.txt en la misma carpeta. Al terminar, Voice Lab guarda
experiments/<id>/extraction.json con los parámetros y una huella (fingerprint) de segmentos y
parámetros: si nada cambia, la extracción no se repite.

Corre en el proceso hijo del trabajo: no usa la base de datos.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.engines.applio import (
    APPLIO_COMMIT,
    APPLIO_MODEL_NAME,
    ApplioCancelled,
    ApplioNotInstalled,
    locate_applio,
    run_core,
)
from app.jobs.worker import JobCancelled, JobContext, JobFailure
from app.storage import safe_path, sha256_of

# Valores de `core.py extract --help` (Applio 3.7.2) que Voice Lab ofrece.
F0_METHODS = ("rmvpe", "crepe", "fcpe")
# Solo contentvec está descargado y verificado (THIRD_PARTY_NOTICES.md).
EMBEDDER_MODELS = ("contentvec",)
INCLUDE_MUTES = 2  # valor por defecto de Applio
_OUTPUT_DIRS = ("f0", "f0_voiced", "extracted")
_TQDM_COUNT = re.compile(r"(\d+)/(\d+) \[")


def fingerprint(segment_hashes: list[str], params: dict[str, Any]) -> str:
    payload = json.dumps(
        {"segments": sorted(segment_hashes), "params": params, "applio": APPLIO_COMMIT}, sort_keys=True
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def extraction_params(sample_rate: int, f0_method: str, embedder_model: str) -> dict[str, Any]:
    return {
        "sample_rate": sample_rate,
        "f0_method": f0_method,
        "embedder_model": embedder_model,
        "include_mutes": INCLUDE_MUTES,
    }


def experiment_paths(data_dir: Path, experiment_id: str) -> tuple[Path, Path]:
    experiment_dir = safe_path(data_dir, "experiments", experiment_id)
    return experiment_dir, experiment_dir / "applio" / APPLIO_MODEL_NAME


def read_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def extraction_is_current(data_dir: Path, experiment_id: str, params: dict[str, Any]) -> dict[str, Any] | None:
    """Devuelve extraction.json si corresponde a los mismos segmentos y parámetros y sus archivos siguen ahí."""
    experiment_dir, model_dir = experiment_paths(data_dir, experiment_id)
    manifest = read_json(experiment_dir / "manifest.json")
    previous = read_json(experiment_dir / "extraction.json")
    if not manifest or not previous:
        return None
    expected = fingerprint([s["sha256"] for s in manifest["segments"]], params)
    if previous.get("fingerprint") != expected:
        return None
    features = model_dir / "extracted"
    if not (model_dir / "filelist.txt").is_file() or not features.is_dir():
        return None
    if len(list(features.glob("*.npy"))) != previous.get("features"):
        return None
    return previous


def extract_features_job(context: JobContext, params: dict[str, Any]) -> None:
    data_dir = Path(params["data_dir"])
    experiment_id = str(params["experiment_id"])
    settings = extraction_params(int(params["sample_rate"]), params["f0_method"], params["embedder_model"])
    if settings["f0_method"] not in F0_METHODS or settings["embedder_model"] not in EMBEDDER_MODELS:
        raise JobFailure("invalid_params", "Método de tono o extractor no admitido.")
    try:
        applio = locate_applio()
    except ApplioNotInstalled as exc:
        raise JobFailure("applio_missing", str(exc)) from None

    experiment_dir, model_dir = experiment_paths(data_dir, experiment_id)
    manifest = read_json(experiment_dir / "manifest.json")
    if not manifest:
        raise JobFailure("not_prepared", "Primero hay que preparar las grabaciones.")

    # 1. Los segmentos deben ser exactamente los del manifiesto.
    context.progress(None, "Comprobando", "Comprobando los segmentos preparados")
    for segment in manifest["segments"]:
        context.check_cancelled()
        path = safe_path(experiment_dir, *segment["path"].split("/"))
        if not path.is_file() or sha256_of(path) != segment["sha256"]:
            raise JobFailure("segments_changed", "Los segmentos preparados cambiaron o faltan. Vuelve a preparar.")

    # 2. Sin restos de una extracción anterior (otros parámetros o cancelada).
    (experiment_dir / "extraction.json").unlink(missing_ok=True)
    for name in _OUTPUT_DIRS:
        shutil.rmtree(model_dir / name, ignore_errors=True)
    (model_dir / "filelist.txt").unlink(missing_ok=True)

    # 3. Applio.
    cpu_cores = int(params["cpu_cores"])
    arguments = [
        "extract",
        "--model-name", APPLIO_MODEL_NAME,
        "--f0-method", settings["f0_method"],
        "--cpu-cores", str(cpu_cores),
        "--sample-rate", str(settings["sample_rate"]),
        "--embedder-model", settings["embedder_model"],
        "--include-mutes", str(settings["include_mutes"]),
    ]
    context.log("Applio: core.py " + " ".join(arguments))
    context.progress(None, "Tono", "Applio está extrayendo el tono (pitch)")
    stage = {"name": "Tono", "text": "Extrayendo el tono (pitch)"}

    def on_line(line: str) -> None:
        context.log(f"[applio] {line}")
        if "Starting embedding extraction" in line:
            stage.update(name="Rasgos de voz", text="Extrayendo los rasgos de la voz")
            context.progress(None, stage["name"], stage["text"])
        match = _TQDM_COUNT.search(line)
        if match:
            done, total = match.groups()
            context.progress(None, stage["name"], f"{stage['text']} ({done}/{total} segmentos)")

    started = datetime.now(UTC)
    try:
        code = run_core(applio, arguments, experiment_dir / "applio", on_line=on_line, should_cancel=lambda: context.cancel_requested)
    except ApplioCancelled:
        raise JobCancelled() from None

    # 4. Applio puede salir con 0 aunque falle: se comprueba lo que produjo.
    features = sorted((model_dir / "extracted").glob("*.npy")) if (model_dir / "extracted").is_dir() else []
    pitches = sorted((model_dir / "f0").glob("*.npy")) if (model_dir / "f0").is_dir() else []
    if code != 0 or not features or not (model_dir / "filelist.txt").is_file():
        raise JobFailure("extract_failed", "Applio no pudo extraer las características. Revisa el registro del trabajo.")
    total = len(manifest["segments"])
    missing = total - min(len(features), len(pitches))
    if missing:
        context.log(f"Aviso: {missing}/{total} segmentos sin características (Applio los descarta).")

    record = {
        "experiment_id": experiment_id,
        "fingerprint": fingerprint([s["sha256"] for s in manifest["segments"]], settings),
        "params": settings,
        "cpu_cores": cpu_cores,
        "device": "cpu",
        "engine_commit": APPLIO_COMMIT,
        "segments": total,
        "features": len(features),
        "pitches": len(pitches),
        "started_at": started.isoformat(),
        "finished_at": datetime.now(UTC).isoformat(),
    }
    temporary = experiment_dir / "extraction.tmp"
    temporary.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(experiment_dir / "extraction.json")
    context.progress(100, "Terminado", f"Características listas para {len(features)} de {total} segmentos")
