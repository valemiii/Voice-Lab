"""Trabajo "train_model" (Paso 15): `core.py train` sobre una extracción terminada.

Applio entrena en experiments/<id>/applio/model: guarda checkpoints G_/D_ (solo el último,
`--save-only-latest`) y pesos de inferencia `model_<época>e_<paso>s.pth` cada
`--save-every-epoch` épocas; al terminar construye `model.index`.

- El progreso sale del log real de Applio: la barra de cada época («epoch=N | step=S | ...
  batch=n/total») y la línea de resumen al cerrar cada época. Si no aparece, es indeterminado.
- training_state.json (en la carpeta del experimento) recuerda con qué extracción se creó el
  checkpoint y la última época guardada: así se puede continuar donde se quedó.
- Al terminar bien, los pesos generados y el índice se mueven a
  experiments/<id>/trainings/<run_id>/ junto con training.json. El Paso 16 los exportará.

Corre en el proceso hijo del trabajo: no usa la base de datos.
"""

from __future__ import annotations

import json
import re
import shutil
import time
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
from app.jobs.extract import experiment_paths, extraction_is_current, read_json
from app.jobs.worker import JobCancelled, JobContext, JobFailure
from app.storage import safe_path, sha256_of

VOCODER = "HiFi-GAN"  # preentrenados HiFi-GAN descargados y verificados (THIRD_PARTY_NOTICES.md)
INDEX_ALGORITHM = "Auto"
MAX_EPOCHS = 1000
MAX_BATCH_SIZE = 16

_BATCH = re.compile(r"epoch=(\d+) \| step=\d+ \|.*batch=(\d+)/(\d+)")
_EPOCH_DONE = re.compile(r"\| epoch=(\d+) \| step=(\d+) \| time=")
_WEIGHTS = re.compile(r"^" + re.escape(APPLIO_MODEL_NAME) + r"_(\d+)e_(\d+)s\.pth$")


def write_json(path: Path, data: dict[str, Any]) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


MB = 1024 * 1024
# Tamaños medidos con Applio 3.7.2 a 40 kHz en CPU (2026-12-02, test_train_with_real_applio):
# G_ 437.811.811 + D_ 857.116.427 bytes; cada model_<e>e_<s>s.pth 55.164.649 bytes.
CHECKPOINT_BYTES = 1240 * MB  # G_ + D_ (solo el último: --save-only-latest)
WEIGHTS_BYTES = 53 * MB  # cada model_<época>e_<paso>s.pth
EXTRA_BYTES = 100 * MB  # margen: índice (crece con los segmentos), eventos y evaluación


def estimated_training_bytes(total_epoch: int, save_every: int) -> int:
    """Espacio aproximado: un checkpoint, los pesos de cada guardado y extras."""
    saves = total_epoch // save_every + (0 if total_epoch % save_every == 0 else 1)
    return CHECKPOINT_BYTES + saves * WEIGHTS_BYTES + EXTRA_BYTES


def weight_files(model_dir: Path) -> list[tuple[int, int, Path]]:
    """Pesos de inferencia que generó Applio: (época, paso, ruta), ordenados por época."""
    found = []
    for path in model_dir.glob(f"{APPLIO_MODEL_NAME}_*e_*s.pth"):
        match = _WEIGHTS.match(path.name)
        if match:
            found.append((int(match.group(1)), int(match.group(2)), path))
    return sorted(found)


def has_checkpoint(model_dir: Path) -> bool:
    return any(model_dir.glob("G_*.pth")) and any(model_dir.glob("D_*.pth"))


def resume_point(data_dir: Path, experiment_id: str) -> dict[str, Any] | None:
    """Estado del último entrenamiento si se puede continuar: misma extracción y checkpoint presente."""
    experiment_dir, model_dir = experiment_paths(data_dir, experiment_id)
    state = read_json(experiment_dir / "training_state.json")
    extraction = read_json(experiment_dir / "extraction.json")
    if not state or not extraction or state.get("extraction_fingerprint") != extraction.get("fingerprint"):
        return None
    if not state.get("last_saved_epoch") or not has_checkpoint(model_dir):
        return None
    return state


def format_minutes(seconds: float) -> str:
    minutes = round(seconds / 60)
    if minutes < 1:
        return "menos de 1 min"
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h {minutes % 60:02d} min"


def train_model_job(context: JobContext, params: dict[str, Any]) -> None:
    data_dir = Path(params["data_dir"])
    experiment_id = str(params["experiment_id"])
    run_id = str(params["run_id"])
    total_epoch = int(params["total_epoch"])
    batch_size = int(params["batch_size"])
    save_every = int(params["save_every_epoch"])
    resume = bool(params["resume"])
    if not (1 <= total_epoch <= MAX_EPOCHS and 1 <= batch_size <= MAX_BATCH_SIZE and 1 <= save_every <= 100):
        raise JobFailure("invalid_params", "Parámetros de entrenamiento fuera de rango.")
    try:
        applio = locate_applio()
    except ApplioNotInstalled as exc:
        raise JobFailure("applio_missing", str(exc)) from None

    experiment_dir, model_dir = experiment_paths(data_dir, experiment_id)
    context.progress(None, "Comprobando", "Comprobando la extracción de características")
    extraction = read_json(experiment_dir / "extraction.json")
    if not extraction or not extraction_is_current(data_dir, experiment_id, extraction["params"]):
        raise JobFailure("not_extracted", "Primero hay que extraer las características (o cambiaron). Vuelve a extraer.")
    sample_rate = int(extraction["params"]["sample_rate"])

    # 1. Continuar o empezar de cero.
    state_path = experiment_dir / "training_state.json"
    if resume:
        state = resume_point(data_dir, experiment_id)
        if state is None:
            raise JobFailure("no_checkpoint", "No hay un entrenamiento guardado que se pueda continuar.")
        if total_epoch <= int(state["last_saved_epoch"]):
            raise JobFailure(
                "invalid_params", f"Para continuar, el total de épocas debe ser mayor que {state['last_saved_epoch']}."
            )
        start_epoch = int(state["last_saved_epoch"]) + 1
    else:
        # Restos de un intento anterior que no terminó (Applio con --cleanup borra G_/D_ y eventos).
        state_path.unlink(missing_ok=True)
        for _, _, path in weight_files(model_dir):
            path.unlink()
        (model_dir / f"{APPLIO_MODEL_NAME}.index").unlink(missing_ok=True)
        start_epoch = 1
        state = {"last_saved_epoch": 0}
    state.update(
        run_id=run_id,
        extraction_fingerprint=extraction["fingerprint"],
        sample_rate=sample_rate,
        save_every_epoch=save_every,
    )
    write_json(state_path, state)

    # 2. Applio.
    arguments = [
        "train",
        "--model-name", APPLIO_MODEL_NAME,
        "--vocoder", VOCODER,
        "--save-every-epoch", str(save_every),
        "--save-only-latest",
        "--total-epoch", str(total_epoch),
        "--sample-rate", str(sample_rate),
        "--batch-size", str(batch_size),
        "--gpu", "-",  # "-" = CPU: aún no hay backend de GPU validado (docs/HARDWARE_REPORT.md)
        "--pretrained",
        "--index-algorithm", INDEX_ALGORITHM,
    ]
    if not resume:
        arguments.append("--cleanup")
    context.log("Applio: core.py " + " ".join(arguments))
    context.progress(None, "Cargando", "Applio está cargando el modelo base (puede tardar un minuto)")

    timing: dict[str, Any] = {"first_batch_at": None, "epochs_done": 0, "last_epoch": start_epoch - 1}
    outcome = {"completed": False, "failed": False}

    def remaining_text(epoch: int) -> str:
        done = timing["epochs_done"]
        if not done or timing["first_batch_at"] is None:
            return "el tiempo restante se calcula al terminar la primera época"
        per_epoch = (time.monotonic() - timing["first_batch_at"]) / done
        return f"quedan ~{format_minutes(per_epoch * (total_epoch - epoch))} (velocidad medida)"

    def on_line(line: str) -> None:
        if "batch=" not in line:  # la barra se refresca cada 0,5 s: no se copia entera al log
            context.log(f"[applio] {line}")
        if "Training failed" in line or line.startswith("Error:"):
            outcome["failed"] = True
        if "Training has been successfully completed" in line:
            outcome["completed"] = True
            context.progress(None, "Índice", "Épocas terminadas; Applio está creando el índice")
            return
        done = _EPOCH_DONE.search(line)
        if done:
            epoch = int(done.group(1))
            timing["epochs_done"] += 1
            timing["last_epoch"] = epoch
            if epoch % save_every == 0:
                state["last_saved_epoch"] = epoch
                write_json(state_path, state)
            context.progress(epoch * 100 / total_epoch, f"Época {epoch} de {total_epoch}", remaining_text(epoch))
            return
        batch = _BATCH.search(line)
        if batch and not outcome["completed"]:
            epoch, current, batches = (int(value) for value in batch.groups())
            if timing["first_batch_at"] is None:
                timing["first_batch_at"] = time.monotonic()
            value = ((epoch - 1) + current / max(1, batches)) * 100 / total_epoch
            context.progress(
                value,
                f"Época {epoch} de {total_epoch}",
                f"Lote {current}/{batches} · {remaining_text(timing['last_epoch'])}",
            )

    started = datetime.now(UTC)
    try:
        code = run_core(
            applio, arguments, experiment_dir / "applio", on_line=on_line, should_cancel=lambda: context.cancel_requested
        )
    except ApplioCancelled:
        context.log(f"Cancelado. Última época guardada: {state['last_saved_epoch']}")
        raise JobCancelled() from None

    # 3. core.py sale con 0 aunque el entrenamiento falle: se comprueba lo que produjo.
    weights = weight_files(model_dir)
    final = [item for item in weights if item[0] == total_epoch]
    if code != 0 or outcome["failed"] or not outcome["completed"] or not final:
        raise JobFailure("train_failed", "Applio no pudo terminar el entrenamiento. Revisa el registro del trabajo.")
    final_epoch, final_step, final_path = final[-1]

    # 4. Resultado en trainings/<run_id>/ (el índice se copia: Applio lo reutiliza si se continúa).
    result_dir = safe_path(data_dir, "experiments", experiment_id, "trainings", run_id)
    result_dir.mkdir(parents=True, exist_ok=True)
    saved = []
    for epoch, step, path in weights:
        target = result_dir / path.name
        shutil.move(str(path), target)
        saved.append({"epoch": epoch, "step": step, "file": path.name, "size_bytes": target.stat().st_size})
    index = model_dir / f"{APPLIO_MODEL_NAME}.index"
    index_name = None
    if index.is_file():
        shutil.copy2(index, result_dir / index.name)
        index_name = index.name
    else:
        context.log("Aviso: Applio no generó el índice; se podrá crear al exportar (Paso 16).")
    model_file = result_dir / final_path.name
    record = {
        "run_id": run_id,
        "experiment_id": experiment_id,
        "engine": "applio",
        "engine_commit": APPLIO_COMMIT,
        "device": "cpu",
        "vocoder": VOCODER,
        "sample_rate": sample_rate,
        "total_epoch": total_epoch,
        "start_epoch": start_epoch,
        "batch_size": batch_size,
        "save_every_epoch": save_every,
        "resumed": resume,
        "final_epoch": final_epoch,
        "final_step": final_step,
        "model_file": model_file.name,
        "model_sha256": sha256_of(model_file),
        "model_size_bytes": model_file.stat().st_size,
        "index_file": index_name,
        "weights": saved,
        "extraction_fingerprint": extraction["fingerprint"],
        "started_at": started.isoformat(),
        "finished_at": datetime.now(UTC).isoformat(),
    }
    write_json(result_dir / "training.json", record)
    elapsed = (datetime.now(UTC) - started).total_seconds()
    context.progress(
        100, "Terminado", f"Entrenamiento terminado: {final_epoch} épocas en {format_minutes(elapsed)} (CPU)"
    )
