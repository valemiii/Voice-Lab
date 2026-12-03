"""Trabajos "export_model" y "verify_model" (Paso 16).

Exportar = registrar en models/<id>/ el modelo de inferencia que Applio generó al entrenar:

- `model_<época>e_<paso>s.pth` es el peso de inferencia que produce Applio (no un checkpoint
  G_/D_ renombrado). Se comprueba su SHA-256 contra training.json antes de copiarlo.
- El índice es el que creó `core.py train`; si falta, se crea con el comando oficial
  `core.py index` sobre la carpeta del experimento.
- model.json guarda los metadatos REALES que devuelve `core.py model-information` sobre la copia
  exportada, más el SHA-256 de cada archivo. README.txt explica el contenido.

Comprobar = volver a calcular los SHA-256 y que Applio siga leyendo el modelo. Aún no convierte
audio: la conversión (Pasos 10-12) no está integrada.

Corre en el proceso hijo del trabajo: no usa la base de datos.
"""

from __future__ import annotations

import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.engines.applio import (
    APPLIO_COMMIT,
    APPLIO_MODEL_NAME,
    APPLIO_VERSION,
    ApplioCancelled,
    ApplioNotInstalled,
    ApplioRuntime,
    locate_applio,
    run_core,
)
from app.jobs.extract import experiment_paths, read_json
from app.jobs.train import INDEX_ALGORITHM, write_json
from app.jobs.worker import JobCancelled, JobContext, JobFailure
from app.storage import safe_path, sha256_of

MODEL_FILE = "model.pth"
INDEX_FILE = "model.index"
METADATA_FILE = "model.json"
README_FILE = "README.txt"

# Etiquetas que imprime rvc/train/process/model_information.py (Applio 3.7.2).
_TEXT_FIELDS = {
    "Model Name": "model_name",
    "Model Creator": "author",
    "Vocoder": "vocoder",
    "Dataset Length": "dataset_length",
    "Creation Date": "creation_date",
    "Embedder Model": "embedder",
}
_INT_FIELDS = {"Epochs": "epochs", "Steps": "steps", "Sampling Rate": "sample_rate"}


def parse_model_information(text: str) -> dict[str, Any]:
    """Convierte la salida de `core.py model-information` en un diccionario.

    Applio 3.7.2 imprime "Max Speakers ID: 1Hash: <hash>" en la misma línea (falta un salto),
    por eso esos dos campos se buscan aparte. "None" se guarda como None.
    """
    info: dict[str, Any] = {}
    for label, key in {**_TEXT_FIELDS, **_INT_FIELDS}.items():
        match = re.search(rf"^{re.escape(label)}: (.*)$", text, re.MULTILINE)
        value = match.group(1).strip() if match else None
        if value in (None, "", "None"):
            info[key] = None
        elif key in _INT_FIELDS.values():
            info[key] = int(value) if value.isdigit() else None
        else:
            info[key] = value
    speakers = re.search(r"Max Speakers ID: (\d+)", text)
    info["speakers"] = int(speakers.group(1)) if speakers else None
    model_hash = re.search(r"Hash: ([0-9a-fA-F]+)", text)
    info["applio_hash"] = model_hash.group(1).lower() if model_hash else None
    return info


def read_model_information(applio: ApplioRuntime, model_path: Path, context: JobContext) -> dict[str, Any]:
    """Ejecuta `core.py model-information` y devuelve los metadatos que lee Applio del archivo."""
    lines: list[str] = []

    def on_line(line: str) -> None:
        lines.append(line)
        context.log(f"[applio] {line}")

    try:
        code = run_core(
            applio,
            ["model-information", "--pth-path", str(model_path)],
            model_path.parent,
            on_line=on_line,
            should_cancel=lambda: context.cancel_requested,
        )
    except ApplioCancelled:
        raise JobCancelled() from None
    info = parse_model_information("\n".join(lines))
    if code != 0 or info["epochs"] is None or info["sample_rate"] is None or info["vocoder"] is None:
        raise JobFailure("invalid_model", "Applio no puede leer este archivo como un modelo de voz (RVC).")
    return info


def _copy(source: Path, target: Path) -> None:
    """Copia completa o nada: primero a un temporal y luego se renombra."""
    temporary = target.with_name(target.name + ".tmp")
    shutil.copyfile(source, temporary)
    temporary.replace(target)


def _file_entry(path: Path) -> dict[str, Any]:
    return {"sha256": sha256_of(path), "size_bytes": path.stat().st_size}


def _readme(record: dict[str, Any]) -> str:
    info = record["applio"]
    return (
        f"Voice Lab - modelo de voz \"{record['name']}\"\n"
        "\n"
        f"model.pth    Modelo de inferencia RVC generado por Applio {record['engine_version']}\n"
        f"             ({info['epochs']} epocas, {info['steps']} pasos, {info['sample_rate']} Hz,\n"
        f"             vocoder {info['vocoder']}, embedder {info['embedder']}).\n"
        "model.index  Indice de caracteristicas (mejora el parecido con la voz al convertir).\n"
        "model.json   Metadatos leidos del modelo con `core.py model-information` y SHA-256\n"
        "             de cada archivo.\n"
        "\n"
        f"Entrenado en: {record['training']['device'].upper()}. Exportado: {record['exported_at']}.\n"
        "Usa solo modelos de tu propia voz o con permiso de la persona.\n"
    )


def export_model_job(context: JobContext, params: dict[str, Any]) -> None:
    data_dir = Path(params["data_dir"])
    experiment_id = str(params["experiment_id"])
    run_id = str(params["run_id"])
    model_id = str(params["model_id"])
    name = str(params["name"])
    try:
        applio = locate_applio()
    except ApplioNotInstalled as exc:
        raise JobFailure("applio_missing", str(exc)) from None

    # 1. El modelo que dejó el entrenamiento, sin cambios desde entonces.
    context.progress(None, "Comprobando", "Comprobando el resultado del entrenamiento")
    run_dir = safe_path(data_dir, "experiments", experiment_id, "trainings", run_id)
    training = read_json(run_dir / "training.json")
    if not training:
        raise JobFailure("not_trained", "Este entrenamiento no terminó o no se encuentra su resultado.")
    source = safe_path(run_dir, str(training["model_file"]))
    if not source.is_file() or sha256_of(source) != training["model_sha256"]:
        raise JobFailure("model_changed", "El modelo del entrenamiento falta o cambió desde que se creó.")

    # 2. El índice: el de Applio al entrenar o, si falta, el comando oficial `core.py index`.
    index_source = run_dir / INDEX_FILE
    if not index_source.is_file():
        experiment_dir, model_dir = experiment_paths(data_dir, experiment_id)
        context.progress(None, "Índice", "Applio está creando el índice")
        arguments = ["index", "--model-name", APPLIO_MODEL_NAME, "--index-algorithm", INDEX_ALGORITHM]
        context.log("Applio: core.py " + " ".join(arguments))
        try:
            code = run_core(
                applio,
                arguments,
                experiment_dir / "applio",
                on_line=lambda line: context.log(f"[applio] {line}"),
                should_cancel=lambda: context.cancel_requested,
            )
        except ApplioCancelled:
            raise JobCancelled() from None
        index_source = model_dir / INDEX_FILE
        if code != 0 or not index_source.is_file():
            raise JobFailure("index_failed", "Applio no pudo crear el índice del modelo.")

    # 3. Copias en models/<id>/ y metadatos leídos del archivo exportado.
    target = safe_path(data_dir, "models", model_id)
    if target.exists():
        raise JobFailure("already_exists", "Ya existe una carpeta para este modelo.")
    target.mkdir(parents=True)
    try:
        context.progress(None, "Copiando", "Copiando el modelo y el índice a «Mis modelos»")
        _copy(source, target / MODEL_FILE)
        _copy(index_source, target / INDEX_FILE)
        context.progress(None, "Leyendo", "Applio está leyendo los datos del modelo")
        info = read_model_information(applio, target / MODEL_FILE, context)
        if info["epochs"] != training["final_epoch"] or info["sample_rate"] != training["sample_rate"]:
            raise JobFailure(
                "metadata_mismatch",
                "Los datos del modelo no coinciden con el entrenamiento (épocas o frecuencia).",
            )
        record = {
            "id": model_id,
            "name": name,
            "engine": "applio",
            "engine_version": APPLIO_VERSION,
            "engine_commit": APPLIO_COMMIT,
            "architecture": "RVC",
            "applio": info,
            "files": {MODEL_FILE: _file_entry(target / MODEL_FILE), INDEX_FILE: _file_entry(target / INDEX_FILE)},
            "training": {
                "run_id": run_id,
                "experiment_id": experiment_id,
                "source_file": training["model_file"],
                "device": training["device"],
                "total_epoch": training["total_epoch"],
                "batch_size": training["batch_size"],
                "finished_at": training["finished_at"],
            },
            "exported_at": datetime.now(UTC).isoformat(),
        }
        write_json(target / METADATA_FILE, record)
        (target / README_FILE).write_text(_readme(record), encoding="utf-8")
    except BaseException:
        # Nada a medias en «Mis modelos».
        shutil.rmtree(target, ignore_errors=True)
        raise
    context.progress(100, "Terminado", f"Modelo exportado: {info['epochs']} épocas, {info['sample_rate']} Hz")


def verify_model_job(context: JobContext, params: dict[str, Any]) -> None:
    data_dir = Path(params["data_dir"])
    target = safe_path(data_dir, "models", str(params["model_id"]))
    try:
        applio = locate_applio()
    except ApplioNotInstalled as exc:
        raise JobFailure("applio_missing", str(exc)) from None

    context.progress(None, "Comprobando", "Comprobando los archivos del modelo (SHA-256)")
    record = read_json(target / METADATA_FILE)
    if not record or not isinstance(record.get("files"), dict):
        raise JobFailure("invalid_model", "Falta model.json o está dañado.")
    for file_name, expected in record["files"].items():
        path = safe_path(target, file_name)
        if not path.is_file():
            raise JobFailure("invalid_model", f"Falta {file_name}.")
        if sha256_of(path) != expected.get("sha256"):
            raise JobFailure("invalid_model", f"{file_name} cambió o está dañado (su SHA-256 no coincide).")

    context.progress(None, "Leyendo", "Applio está leyendo el modelo")
    info = read_model_information(applio, target / MODEL_FILE, context)
    saved = record.get("applio", {})
    if info["applio_hash"] != saved.get("applio_hash") or info["epochs"] != saved.get("epochs"):
        raise JobFailure("invalid_model", "Applio lee datos distintos de los registrados al exportar.")
    context.progress(100, "Terminado", "Modelo válido: Applio lo lee y los archivos coinciden")
