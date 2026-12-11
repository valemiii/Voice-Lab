"""Rutas /v1 (proyectos, datasets, grabaciones, almacenamiento y trabajos). Todas exigen el token."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import exists, literal_column, select
from sqlalchemy.orm import Session

from app.config import STORAGE_SUBDIRS
from app.db import get_session
from app.audio_analysis import AudioAnalysis, analyze_audio, find_ffmpeg
from app.audio_export import ExportError, export_audio
from app.jobs.manager import JobAlreadyFinished, JobManager, JobNotFound
from app.engines.applio import APPLIO_VERSION, ApplioNotInstalled, locate_applio
from app.engines.compute import BACKENDS, detect_hardware, list_supported_backends, ram_bytes
from app.engines.conversion.applio_adapter import ApplioConversionEngine
from app.engines.tts.piper_adapter import PiperNotInstalled, PiperTtsEngine, locate_piper, normalize_text
from app.jobs import tts as tts_job
from app.jobs.diagnostics import REPORT_FILE
from app.jobs.convert import RESULT_FILE
from app.jobs.export import INDEX_FILE, METADATA_FILE, MODEL_FILE
from app.jobs.extract import extraction_is_current, extraction_params, read_json
from app.jobs.train import estimated_training_bytes, resume_point
from app.models import (
    AppSetting,
    Conversion,
    Dataset,
    DatasetFile,
    Experiment,
    FileValidationStatus,
    Job,
    ModelStatus,
    Project,
    TrainingRun,
    TtsSynthesis,
    VoiceModel,
    new_id,
)
from app.schemas import (
    AudioAnalysisRead,
    CleanupResult,
    ComputeBackendChoice,
    ComputeInfo,
    ConversionCreate,
    ConversionRepeat,
    ConversionRead,
    DatasetCreate,
    DatasetFileRead,
    DatasetRead,
    ExperimentCreate,
    ExperimentFileSummary,
    ExperimentRead,
    ExportCreate,
    ExportRead,
    ExtractCreate,
    ExtractionRead,
    JobRead,
    ModelExport,
    ModelRead,
    PresetRead,
    PresetSave,
    ProjectCreate,
    ProjectRead,
    SleepJobCreate,
    SourceFile,
    StorageInfo,
    SystemComponent,
    SystemStatus,
    TrainingCreate,
    TrainingPlan,
    TrainingRead,
    TtsConversion,
    TtsCreate,
    TtsRead,
)
from app.storage import (
    AudioValidationError,
    cleanup_temp,
    find_ffprobe,
    from_relative,
    probe_audio,
    safe_path,
    store_copy,
    temp_size_bytes,
)

# Por debajo de esto se avisa: un entrenamiento necesita más de 1 GB solo en checkpoints.
LOW_SPACE_BYTES = 5 * 1024**3

router = APIRouter(prefix="/v1")
DbSession = Annotated[Session, Depends(get_session)]


def _get_or_404(session: Session, model: type, item_id: UUID, label: str):
    item = session.get(model, str(item_id))
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{label} no encontrado")
    return item


@router.get("/projects", response_model=list[ProjectRead])
def list_projects(session: DbSession) -> list[Project]:
    return list(session.scalars(select(Project).order_by(Project.created_at.desc())))


@router.post("/projects", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
def create_project(payload: ProjectCreate, session: DbSession) -> Project:
    project = Project(name=payload.name, description=payload.description or None)
    session.add(project)
    session.commit()
    session.refresh(project)
    return project


@router.get("/projects/{project_id}", response_model=ProjectRead)
def get_project(project_id: UUID, session: DbSession) -> Project:
    return _get_or_404(session, Project, project_id, "Proyecto")


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: UUID, session: DbSession) -> Response:
    project = _get_or_404(session, Project, project_id, "Proyecto")
    if session.scalar(select(exists().where(Dataset.project_id == project.id))):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El proyecto tiene datasets. Bórralos antes de borrar el proyecto.",
        )
    session.delete(project)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/datasets", response_model=list[DatasetRead])
def list_datasets(session: DbSession, project_id: Annotated[UUID | None, Query()] = None) -> list[Dataset]:
    query = select(Dataset).order_by(Dataset.created_at.desc())
    if project_id is not None:
        query = query.where(Dataset.project_id == str(project_id))
    return list(session.scalars(query))


@router.post("/datasets", response_model=DatasetRead, status_code=status.HTTP_201_CREATED)
def create_dataset(payload: DatasetCreate, session: DbSession) -> Dataset:
    _get_or_404(session, Project, payload.project_id, "Proyecto")
    dataset = Dataset(project_id=str(payload.project_id), name=payload.name)
    session.add(dataset)
    session.commit()
    session.refresh(dataset)
    return dataset


@router.get("/datasets/{dataset_id}", response_model=DatasetRead)
def get_dataset(dataset_id: UUID, session: DbSession) -> Dataset:
    return _get_or_404(session, Dataset, dataset_id, "Dataset")


@router.delete("/datasets/{dataset_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_dataset(dataset_id: UUID, session: DbSession) -> Response:
    dataset = _get_or_404(session, Dataset, dataset_id, "Dataset")
    # Hasta el Paso 8 no existe borrado de archivos; se impide dejar audios huérfanos.
    if session.scalar(select(exists().where(DatasetFile.dataset_id == dataset.id))):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El dataset tiene grabaciones. Quítalas antes de borrar el dataset.",
        )
    if session.scalar(select(exists().where(Experiment.dataset_id == dataset.id))):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El dataset tiene preparaciones para entrenar. No se puede borrar.",
        )
    session.delete(dataset)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/storage", response_model=StorageInfo)
def storage_info(request: Request) -> StorageInfo:
    settings = request.app.state.settings
    free = shutil.disk_usage(settings.data_dir).free
    return StorageInfo(
        data_dir=str(settings.data_dir),
        folders=list(STORAGE_SUBDIRS),
        temp_bytes=temp_size_bytes(settings),
        free_bytes=free,
        low_space=free < LOW_SPACE_BYTES,
    )


@router.get("/system", response_model=SystemStatus)
def system_status() -> SystemStatus:
    """Paso 21: qué componentes externos están instalados (para Inicio). No ejecuta los motores."""
    ffmpeg_ok = bool(find_ffmpeg() and find_ffprobe())
    components = [
        SystemComponent(
            id="ffmpeg",
            label="FFmpeg",
            ok=ffmpeg_ok,
            detail=None if ffmpeg_ok else "No se encontró FFmpeg. Instálalo y añádelo al PATH.",
        )
    ]
    try:
        locate_applio()
        components.append(SystemComponent(id="applio", label="Applio (tu voz)", ok=True))
    except ApplioNotInstalled as exc:
        components.append(SystemComponent(id="applio", label="Applio (tu voz)", ok=False, detail=str(exc)))
    try:
        voices = PiperTtsEngine(locate_piper()).list_voices()
        ready = any(voice.installed for voice in voices)
        detail = None if ready else "Piper está instalado, pero no hay ninguna voz base."
    except PiperNotInstalled as exc:
        ready, detail = False, str(exc)
    components.append(SystemComponent(id="piper", label="Piper (texto a voz)", ok=ready, detail=detail))
    return SystemStatus(components=components)


@router.post("/storage/temp/cleanup", response_model=CleanupResult)
def clean_temp(request: Request) -> CleanupResult:
    # Solo temp/; datasets, models y outputs quedan fuera del alcance de esta función.
    return CleanupResult(removed=cleanup_temp(request.app.state.settings))


def _jobs(request: Request) -> JobManager:
    return request.app.state.job_manager


@router.get("/jobs", response_model=list[JobRead])
def list_jobs(session: DbSession, limit: Annotated[int, Query(ge=1, le=200)] = 50) -> list[Job]:
    return list(session.scalars(select(Job).order_by(Job.created_at.desc()).limit(limit)))


@router.get("/jobs/{job_id}", response_model=JobRead)
def get_job(job_id: UUID, session: DbSession) -> Job:
    return _get_or_404(session, Job, job_id, "Trabajo")


@router.post("/jobs/{job_id}/cancel", response_model=JobRead)
def cancel_job(job_id: UUID, request: Request, session: DbSession) -> Job:
    try:
        _jobs(request).cancel(str(job_id))
    except JobNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trabajo no encontrado") from None
    except JobAlreadyFinished:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="El trabajo ya terminó") from None
    session.expire_all()
    return _get_or_404(session, Job, job_id, "Trabajo")


@router.post("/jobs/sleep", response_model=JobRead, status_code=status.HTTP_202_ACCEPTED)
def start_sleep_job(payload: SleepJobCreate, request: Request, session: DbSession) -> Job:
    """Trabajo de prueba: permite comprobar la cola, el progreso y la cancelación."""
    job_id = _jobs(request).submit("sleep", payload.model_dump())
    return _get_or_404(session, Job, UUID(job_id), "Trabajo")


def _source(payload: SourceFile) -> Path:
    path = Path(payload.path)
    if not path.is_absolute():
        raise HTTPException(status_code=422, detail="La ruta del archivo debe ser absoluta")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="No se encontró el archivo")
    return path


def _analysis_read(analysis: AudioAnalysis) -> AudioAnalysisRead:
    probe = analysis.probe
    return AudioAnalysisRead(
        container=probe.container,
        codec=probe.codec,
        duration_seconds=probe.duration_seconds,
        sample_rate=probe.sample_rate,
        channels=probe.channels,
        size_bytes=probe.size_bytes,
        mean_volume_db=analysis.mean_volume_db,
        max_volume_db=analysis.max_volume_db,
        clipped_samples=analysis.clipped_samples,
        silence_seconds=analysis.silence_seconds,
        warnings=analysis.warnings,
    )


@router.post("/audio/analyze", response_model=AudioAnalysisRead)
def analyze(payload: SourceFile) -> AudioAnalysisRead:
    """Analiza un archivo sin copiarlo ni modificarlo."""
    try:
        return _analysis_read(analyze_audio(_source(payload)))
    except AudioValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


def _refresh_total(session: Session, dataset: Dataset) -> None:
    durations = session.scalars(select(DatasetFile.duration_seconds).where(DatasetFile.dataset_id == dataset.id))
    dataset.total_duration_seconds = round(sum(d or 0.0 for d in durations), 3)


@router.get("/datasets/{dataset_id}/files", response_model=list[DatasetFileRead])
def list_dataset_files(dataset_id: UUID, session: DbSession) -> list[DatasetFile]:
    _get_or_404(session, Dataset, dataset_id, "Dataset")
    query = select(DatasetFile).where(DatasetFile.dataset_id == str(dataset_id)).order_by(literal_column("dataset_files.rowid"))
    return list(session.scalars(query))


@router.post("/datasets/{dataset_id}/files", response_model=DatasetFileRead, status_code=status.HTTP_201_CREATED)
def import_dataset_file(dataset_id: UUID, payload: SourceFile, request: Request, session: DbSession) -> DatasetFile:
    """Analiza el archivo, copia el original a datasets/<id>/originals y lo registra.

    El archivo de la usuaria solo se lee. Si no es un audio válido no se copia nada.
    """
    dataset = _get_or_404(session, Dataset, dataset_id, "Dataset")
    source = _source(payload)
    try:
        analysis = analyze_audio(source)
    except AudioValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None

    stored = store_copy(request.app.state.settings, source, "datasets", dataset.id, "originals")
    duplicate = session.scalar(
        select(DatasetFile).where(DatasetFile.dataset_id == dataset.id, DatasetFile.checksum == stored.sha256)
    )
    if duplicate is not None:
        stored.path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Este audio ya está en el dataset como «{duplicate.original_name}».",
        )

    probe = analysis.probe
    record = DatasetFile(
        dataset_id=dataset.id,
        original_name=source.name[:255],
        stored_path=stored.relative_path,
        format=source.suffix.lower().lstrip("."),
        duration_seconds=probe.duration_seconds,
        sample_rate=probe.sample_rate,
        channels=probe.channels,
        validation_status=FileValidationStatus.WARNING if analysis.warnings else FileValidationStatus.ACCEPTED,
        warnings=analysis.warnings,
        checksum=stored.sha256,
    )
    session.add(record)
    session.flush()
    _refresh_total(session, dataset)
    try:
        session.commit()
    except Exception:
        stored.path.unlink(missing_ok=True)
        raise
    session.refresh(record)
    return record


@router.delete("/datasets/{dataset_id}/files/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_dataset_file(dataset_id: UUID, file_id: UUID, request: Request, session: DbSession) -> Response:
    """Quita el archivo del dataset y borra SU COPIA interna. El original de la usuaria no se toca."""
    dataset = _get_or_404(session, Dataset, dataset_id, "Dataset")
    record = _get_or_404(session, DatasetFile, file_id, "Archivo")
    if record.dataset_id != dataset.id:
        raise HTTPException(status_code=404, detail="Archivo no encontrado")
    copy = from_relative(request.app.state.settings, record.stored_path)
    session.delete(record)
    session.flush()
    _refresh_total(session, dataset)
    session.commit()
    copy.unlink(missing_ok=True)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/datasets/{dataset_id}/files/{file_id}/location")
def dataset_file_location(dataset_id: UUID, file_id: UUID, request: Request, session: DbSession) -> dict[str, str]:
    """Ruta absoluta de la copia interna; la usa el proceso principal para reproducirla."""
    record = _get_or_404(session, DatasetFile, file_id, "Archivo")
    if record.dataset_id != str(dataset_id):
        raise HTTPException(status_code=404, detail="Archivo no encontrado")
    return {"path": str(from_relative(request.app.state.settings, record.stored_path))}


# --- preparación para entrenar (Paso 13) -------------------------------------


def _cpu_cores() -> int:
    # La mitad de los núcleos: el equipo sigue respondiendo mientras Applio trabaja.
    return max(1, (os.cpu_count() or 2) // 2)


def _experiment_read(request: Request, session: Session, experiment: Experiment) -> ExperimentRead:
    job = _get_or_404(session, Job, UUID(experiment.job_id), "Trabajo")
    result = ExperimentRead(
        id=experiment.id,
        dataset_id=experiment.dataset_id,
        engine=experiment.engine,
        engine_version=experiment.engine_version,
        sample_rate=experiment.sample_rate,
        excluded_file_ids=experiment.excluded_file_ids,
        created_at=experiment.created_at,
        job=JobRead.model_validate(job),
    )
    manifest_path = safe_path(request.app.state.settings.data_dir, "experiments", experiment.id, "manifest.json")
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        result.totals = manifest["totals"]
        result.files = [
            ExperimentFileSummary(
                file_id=entry["file_id"],
                original_name=entry["original_name"],
                segments=entry["segments"],
                segment_seconds=entry["segment_seconds"],
            )
            for entry in manifest["included"]
        ]
    if experiment.extract_job_id:
        extract_job = _get_or_404(session, Job, UUID(experiment.extract_job_id), "Trabajo")
        result.extract_job = JobRead.model_validate(extract_job)
    extraction = read_json(manifest_path.parent / "extraction.json")
    if extraction:
        result.extraction = ExtractionRead(
            f0_method=extraction["params"]["f0_method"],
            embedder_model=extraction["params"]["embedder_model"],
            segments=extraction["segments"],
            features=extraction["features"],
            device=extraction["device"],
            finished_at=extraction["finished_at"],
        )
    return result


@router.post(
    "/datasets/{dataset_id}/experiments", response_model=ExperimentRead, status_code=status.HTTP_202_ACCEPTED
)
def prepare_dataset(dataset_id: UUID, payload: ExperimentCreate, request: Request, session: DbSession) -> ExperimentRead:
    """Lanza el trabajo que copia, convierte y corta las grabaciones incluidas con Applio."""
    dataset = _get_or_404(session, Dataset, dataset_id, "Dataset")
    files = list(
        session.scalars(
            select(DatasetFile)
            .where(DatasetFile.dataset_id == dataset.id)
            .order_by(literal_column("dataset_files.rowid"))
        )
    )
    known = {record.id for record in files}
    excluded = {str(file_id) for file_id in payload.excluded_file_ids}
    if not excluded <= known:
        raise HTTPException(status_code=422, detail="Alguna grabación excluida no pertenece a este dataset")
    included = [record for record in files if record.id not in excluded]
    if not included:
        raise HTTPException(status_code=422, detail="Incluye al menos una grabación para preparar el entrenamiento")
    try:
        locate_applio()
    except ApplioNotInstalled as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from None

    experiment_id = new_id()
    params = {
        "data_dir": str(request.app.state.settings.data_dir),
        "experiment_id": experiment_id,
        "dataset_id": dataset.id,
        "sample_rate": payload.sample_rate,
        "cpu_cores": _cpu_cores(),
        "files": [
            {
                "id": record.id,
                "original_name": record.original_name,
                "stored_path": record.stored_path,
                "checksum": record.checksum,
            }
            for record in included
        ],
        "excluded": [
            {"file_id": record.id, "original_name": record.original_name, "reason": "Excluida por la usuaria"}
            for record in files
            if record.id in excluded
        ],
    }
    job_id = _jobs(request).submit("prepare_dataset", params)
    experiment = Experiment(
        id=experiment_id,
        dataset_id=dataset.id,
        engine="applio",
        engine_version=APPLIO_VERSION,
        sample_rate=payload.sample_rate,
        excluded_file_ids=sorted(excluded),
        job_id=job_id,
    )
    session.add(experiment)
    session.commit()
    session.refresh(experiment)
    return _experiment_read(request, session, experiment)


@router.get("/datasets/{dataset_id}/experiments", response_model=list[ExperimentRead])
def list_experiments(dataset_id: UUID, request: Request, session: DbSession) -> list[ExperimentRead]:
    _get_or_404(session, Dataset, dataset_id, "Dataset")
    query = select(Experiment).where(Experiment.dataset_id == str(dataset_id)).order_by(Experiment.created_at.desc())
    return [_experiment_read(request, session, experiment) for experiment in session.scalars(query)]


@router.get("/experiments/{experiment_id}", response_model=ExperimentRead)
def get_experiment(experiment_id: UUID, request: Request, session: DbSession) -> ExperimentRead:
    return _experiment_read(request, session, _get_or_404(session, Experiment, experiment_id, "Experimento"))


# --- extracción de características (Paso 14) ---------------------------------


@router.post("/experiments/{experiment_id}/extract", response_model=ExperimentRead)
def extract_features(
    experiment_id: UUID, payload: ExtractCreate, request: Request, response: Response, session: DbSession
) -> ExperimentRead:
    """Lanza `core.py extract` (202). Si ya se extrajo con los mismos segmentos y parámetros, no repite (200)."""
    experiment = _get_or_404(session, Experiment, experiment_id, "Experimento")
    prepare_job = _get_or_404(session, Job, UUID(experiment.job_id), "Trabajo")
    if prepare_job.status != "succeeded":
        raise HTTPException(status_code=409, detail="Primero hay que terminar de preparar las grabaciones.")
    if experiment.extract_job_id:
        previous = _get_or_404(session, Job, UUID(experiment.extract_job_id), "Trabajo")
        if previous.status in ("queued", "running"):
            raise HTTPException(status_code=409, detail="La extracción ya está en marcha.")
    data_dir = request.app.state.settings.data_dir
    params = extraction_params(experiment.sample_rate, payload.f0_method, payload.embedder_model)
    if extraction_is_current(data_dir, experiment.id, params):
        response.status_code = status.HTTP_200_OK
        return _experiment_read(request, session, experiment)
    try:
        locate_applio()
    except ApplioNotInstalled as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from None

    job_id = _jobs(request).submit(
        "extract_features",
        {
            "data_dir": str(data_dir),
            "experiment_id": experiment.id,
            "sample_rate": experiment.sample_rate,
            "f0_method": payload.f0_method,
            "embedder_model": payload.embedder_model,
            "cpu_cores": _cpu_cores(),
        },
    )
    experiment.extract_job_id = job_id
    session.commit()
    response.status_code = status.HTTP_202_ACCEPTED
    return _experiment_read(request, session, experiment)


# --- entrenamiento (Paso 15) ---------------------------------------------------


def _suggested_batch_size(ram: int | None) -> int:
    # En CPU el lote vive en la RAM: con 8 GB o menos, lotes pequeños.
    if ram is None or ram <= 8 * 1024**3:
        return 2
    return 4


def _job_busy(session: Session, job_id: str | None) -> bool:
    if not job_id:
        return False
    job = session.get(Job, job_id)
    return job is not None and job.status in ("queued", "running")


def _training_busy(session: Session, experiment_id: str) -> bool:
    jobs = list(session.scalars(select(TrainingRun.job_id).where(TrainingRun.experiment_id == experiment_id)))
    return any(_job_busy(session, job_id) for job_id in jobs)


def _training_read(request: Request, session: Session, run: TrainingRun) -> TrainingRead:
    job = _get_or_404(session, Job, UUID(run.job_id), "Trabajo")
    # El estado de verdad es el del trabajo; se copia para que la tabla no quede desfasada.
    if run.status != job.status or run.finished_at != job.finished_at:
        run.status, run.started_at, run.finished_at = job.status, job.started_at, job.finished_at
        session.commit()
    result = None
    if job.status == "succeeded":
        data_dir = request.app.state.settings.data_dir
        result = read_json(safe_path(data_dir, "experiments", run.experiment_id, "trainings", run.id, "training.json"))
    return TrainingRead(
        id=run.id,
        name=run.name,
        experiment_id=run.experiment_id,
        dataset_id=run.dataset_id,
        configuration=run.configuration_json,
        job=JobRead.model_validate(job),
        result=result,
        exported_model_id=session.scalar(select(VoiceModel.id).where(VoiceModel.training_run_id == run.id)),
    )


def _training_plan(
    request: Request, session: Session, experiment: Experiment, total_epoch: int, save_every: int
) -> TrainingPlan:
    data_dir = request.app.state.settings.data_dir
    experiment_dir = safe_path(data_dir, "experiments", experiment.id)
    manifest = read_json(experiment_dir / "manifest.json") or {}
    extraction = read_json(experiment_dir / "extraction.json")
    reason = None
    if not extraction or not extraction_is_current(data_dir, experiment.id, extraction["params"]):
        reason = "Primero hay que extraer las características de esta preparación."
    elif _job_busy(session, experiment.extract_job_id) or _training_busy(session, experiment.id):
        reason = "Ya hay un trabajo en marcha con esta preparación."
    ram = ram_bytes()
    state = resume_point(data_dir, experiment.id)
    totals = manifest.get("totals", {})
    return TrainingPlan(
        ready=reason is None,
        reason=reason,
        segments=int(totals.get("segments", 0)),
        segment_seconds=float(totals.get("segment_seconds", 0.0)),
        features=int(extraction["features"]) if extraction else 0,
        sample_rate=experiment.sample_rate,
        # Regla 4: Applio se ejecuta con --gpu - (CPU); no hay backend de GPU validado.
        backend="CPU",
        backend_detail="PyTorch en modo CPU (sin GPU validada en este equipo)",
        ram_bytes=ram,
        suggested_batch_size=_suggested_batch_size(ram),
        disk_free_bytes=shutil.disk_usage(data_dir).free,
        estimated_bytes=estimated_training_bytes(total_epoch, save_every),
        can_resume=state is not None,
        resume_from_epoch=int(state["last_saved_epoch"]) if state else None,
    )


@router.get("/experiments/{experiment_id}/training-plan", response_model=TrainingPlan)
def training_plan(
    experiment_id: UUID,
    request: Request,
    session: DbSession,
    total_epoch: Annotated[int, Query(ge=1, le=1000)] = 20,
    save_every_epoch: Annotated[int, Query(ge=1, le=100)] = 5,
) -> TrainingPlan:
    experiment = _get_or_404(session, Experiment, experiment_id, "Experimento")
    return _training_plan(request, session, experiment, total_epoch, save_every_epoch)


@router.post(
    "/experiments/{experiment_id}/trainings", response_model=TrainingRead, status_code=status.HTTP_202_ACCEPTED
)
def start_training(experiment_id: UUID, payload: TrainingCreate, request: Request, session: DbSession) -> TrainingRead:
    """Lanza `core.py train` como trabajo de la cola (después de que la usuaria confirme el resumen)."""
    experiment = _get_or_404(session, Experiment, experiment_id, "Experimento")
    plan = _training_plan(request, session, experiment, payload.total_epoch, payload.save_every_epoch)
    if not plan.ready:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=plan.reason)
    if payload.resume:
        if not plan.can_resume:
            raise HTTPException(status_code=409, detail="No hay un entrenamiento guardado que se pueda continuar.")
        if payload.total_epoch <= (plan.resume_from_epoch or 0):
            raise HTTPException(
                status_code=422,
                detail=f"Para continuar, el total de épocas debe ser mayor que {plan.resume_from_epoch}.",
            )
    if plan.estimated_bytes > plan.disk_free_bytes:
        raise HTTPException(status_code=409, detail="No hay espacio suficiente en el disco para entrenar.")
    try:
        locate_applio()
    except ApplioNotInstalled as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from None

    dataset = _get_or_404(session, Dataset, UUID(experiment.dataset_id), "Dataset")
    run_id = new_id()
    configuration = {
        "total_epoch": payload.total_epoch,
        "batch_size": payload.batch_size,
        "save_every_epoch": payload.save_every_epoch,
        "resume": payload.resume,
        "resume_from_epoch": plan.resume_from_epoch if payload.resume else None,
        "sample_rate": experiment.sample_rate,
        "device": "cpu",
    }
    job_id = _jobs(request).submit(
        "train_model",
        {
            "data_dir": str(request.app.state.settings.data_dir),
            "experiment_id": experiment.id,
            "run_id": run_id,
            "total_epoch": payload.total_epoch,
            "batch_size": payload.batch_size,
            "save_every_epoch": payload.save_every_epoch,
            "resume": payload.resume,
        },
    )
    run = TrainingRun(
        id=run_id,
        name=payload.name,
        experiment_id=experiment.id,
        job_id=job_id,
        project_id=dataset.project_id,
        dataset_id=dataset.id,
        engine="applio",
        engine_version=APPLIO_VERSION,
        configuration_json=configuration,
        log_path=f"logs/jobs/{job_id}.log",
    )
    session.add(run)
    session.commit()
    return _training_read(request, session, run)


@router.get("/experiments/{experiment_id}/trainings", response_model=list[TrainingRead])
def list_trainings(experiment_id: UUID, request: Request, session: DbSession) -> list[TrainingRead]:
    _get_or_404(session, Experiment, experiment_id, "Experimento")
    query = (
        select(TrainingRun)
        .where(TrainingRun.experiment_id == str(experiment_id))
        .order_by(literal_column("training_runs.rowid").desc())
    )
    return [_training_read(request, session, run) for run in list(session.scalars(query))]


@router.get("/trainings/{training_id}", response_model=TrainingRead)
def get_training(training_id: UUID, request: Request, session: DbSession) -> TrainingRead:
    return _training_read(request, session, _get_or_404(session, TrainingRun, training_id, "Entrenamiento"))


# --- Mis modelos (Paso 16) -----------------------------------------------------------


def _model_dir(request: Request, model: VoiceModel) -> Path:
    return safe_path(request.app.state.settings.data_dir, "models", model.id)


def _model_read(request: Request, session: Session, model: VoiceModel) -> ModelRead:
    """El estado sale del último trabajo (exportar o comprobar) y de que los archivos sigan ahí."""
    job = session.get(Job, model.job_id) if model.job_id else None
    folder = _model_dir(request, model)
    metadata = read_json(folder / METADATA_FILE)
    problem = None
    if job is not None and job.status in ("queued", "running"):
        state = "processing"
        stored = ModelStatus.TRAINING
    elif job is not None and job.status != "succeeded":
        state, stored = "invalid", ModelStatus.BROKEN
        problem = job.error_message or "El último trabajo sobre este modelo no terminó."
    elif metadata is None or not (folder / MODEL_FILE).is_file():
        state, stored = "invalid", ModelStatus.BROKEN
        problem = "Faltan archivos del modelo en su carpeta."
    else:
        state, stored = "ready", ModelStatus.READY
    changed = model.status != stored
    if metadata and stored == ModelStatus.READY and model.checksum is None:
        info = metadata.get("applio", {})
        model.sample_rate, model.embedder = info.get("sample_rate"), info.get("embedder")
        model.checksum = metadata["files"][MODEL_FILE]["sha256"]
        changed = True
    if changed:
        model.status = stored
        session.commit()
    return ModelRead(
        id=model.id,
        name=model.name,
        project_id=model.project_id,
        training_run_id=model.training_run_id,
        engine=model.engine,
        engine_version=model.engine_version,
        status=state,
        problem=problem,
        created_at=model.created_at,
        job=JobRead.model_validate(job) if job else None,
        sample_rate=model.sample_rate,
        embedder=model.embedder,
        metadata=metadata,
    )


@router.post("/trainings/{training_id}/export", response_model=ModelRead, status_code=status.HTTP_202_ACCEPTED)
def export_training(training_id: UUID, payload: ModelExport, request: Request, session: DbSession) -> ModelRead:
    """Copia el modelo de un entrenamiento terminado a models/<id>/ (trabajo de la cola)."""
    run = _get_or_404(session, TrainingRun, training_id, "Entrenamiento")
    job = session.get(Job, run.job_id) if run.job_id else None
    data_dir = request.app.state.settings.data_dir
    if job is None or job.status != "succeeded" or not read_json(
        safe_path(data_dir, "experiments", run.experiment_id, "trainings", run.id, "training.json")
    ):
        raise HTTPException(status_code=409, detail="Solo se puede exportar un entrenamiento terminado.")
    if session.scalar(select(exists().where(VoiceModel.training_run_id == run.id))):
        raise HTTPException(status_code=409, detail="Este entrenamiento ya está en «Mis modelos».")
    try:
        locate_applio()
    except ApplioNotInstalled as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from None

    model_id = new_id()
    job_id = _jobs(request).submit(
        "export_model",
        {
            "data_dir": str(data_dir),
            "experiment_id": run.experiment_id,
            "run_id": run.id,
            "model_id": model_id,
            "name": payload.name,
        },
    )
    model = VoiceModel(
        id=model_id,
        project_id=run.project_id,
        training_run_id=run.id,
        job_id=job_id,
        name=payload.name,
        engine="applio",
        engine_version=APPLIO_VERSION,
        architecture="RVC",
        model_path=f"models/{model_id}/{MODEL_FILE}",
        index_path=f"models/{model_id}/{INDEX_FILE}",
        metadata_path=f"models/{model_id}/{METADATA_FILE}",
        status=ModelStatus.TRAINING,
    )
    session.add(model)
    session.commit()
    return _model_read(request, session, model)


@router.get("/models", response_model=list[ModelRead])
def list_models(request: Request, session: DbSession) -> list[ModelRead]:
    query = select(VoiceModel).order_by(literal_column("voice_models.rowid").desc())
    return [_model_read(request, session, model) for model in list(session.scalars(query))]


@router.get("/models/{model_id}", response_model=ModelRead)
def get_model(model_id: UUID, request: Request, session: DbSession) -> ModelRead:
    return _model_read(request, session, _get_or_404(session, VoiceModel, model_id, "Modelo"))


@router.post("/models/{model_id}/verify", response_model=ModelRead, status_code=status.HTTP_202_ACCEPTED)
def verify_model(model_id: UUID, request: Request, session: DbSession) -> ModelRead:
    """Vuelve a comprobar los SHA-256 y que Applio lea el modelo (todavía no convierte audio)."""
    model = _get_or_404(session, VoiceModel, model_id, "Modelo")
    if _job_busy(session, model.job_id):
        raise HTTPException(status_code=409, detail="Ya hay un trabajo en marcha con este modelo.")
    try:
        locate_applio()
    except ApplioNotInstalled as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from None
    model.job_id = _jobs(request).submit(
        "verify_model", {"data_dir": str(request.app.state.settings.data_dir), "model_id": model.id}
    )
    model.status = ModelStatus.TRAINING
    session.commit()
    return _model_read(request, session, model)


@router.delete("/models/{model_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_model(model_id: UUID, request: Request, session: DbSession) -> Response:
    """Borra el modelo exportado (su carpeta en models/). El entrenamiento de origen no se toca."""
    model = _get_or_404(session, VoiceModel, model_id, "Modelo")
    conversion_jobs = session.scalars(select(Conversion.job_id).where(Conversion.voice_model_id == model.id))
    if _job_busy(session, model.job_id) or any(_job_busy(session, job_id) for job_id in conversion_jobs):
        raise HTTPException(status_code=409, detail="Espera a que termine el trabajo en marcha con este modelo.")
    shutil.rmtree(_model_dir(request, model), ignore_errors=True)
    session.delete(model)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Convertir audio (Paso 10) -------------------------------------------------------


def _applio_or_503():
    try:
        return locate_applio()
    except ApplioNotInstalled as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from None


@router.get("/conversion/capabilities")
def conversion_capabilities() -> dict:
    """Parámetros que admite el motor (con rangos) y el dispositivo que usará de verdad."""
    return ApplioConversionEngine(_applio_or_503()).get_capabilities()


def _conversion_read(request: Request, session: Session, conversion: Conversion) -> ConversionRead:
    job = _get_or_404(session, Job, UUID(conversion.job_id), "Trabajo")
    result = None
    if job.status == "succeeded":
        folder = safe_path(request.app.state.settings.data_dir, "outputs", conversion.id)
        result = read_json(folder / RESULT_FILE)
        # La verdad es conversion.json; se copia a la tabla una vez.
        if result and conversion.output_path is None:
            conversion.output_path = f"outputs/{conversion.id}/{result['output']['file']}"
            conversion.duration_seconds = result["output"]["duration_seconds"]
            conversion.device = result["device"]
            session.commit()
    parameters = dict(conversion.parameters_json)
    return ConversionRead(
        id=conversion.id,
        model_id=conversion.voice_model_id,
        model_name=parameters.pop("model_name", None),
        original_name=conversion.original_name,
        parameters=parameters,
        job=JobRead.model_validate(job),
        created_at=conversion.created_at,
        output_path=conversion.output_path,
        duration_seconds=conversion.duration_seconds,
        device=conversion.device,
        result=result,
    )


@router.post("/conversions", response_model=ConversionRead, status_code=status.HTTP_202_ACCEPTED)
def start_conversion(payload: ConversionCreate, request: Request, session: DbSession) -> ConversionRead:
    """Copia el audio elegido a inputs/<id>/ y lanza `core.py infer` como trabajo de la cola."""
    model = _ready_model(request, session, payload.model_id)
    source = _source(SourceFile(path=payload.source_path))
    return _start_conversion(request, session, model, source, source.name, payload)


def _ready_model(request: Request, session: Session, model_id: UUID) -> VoiceModel:
    model = _get_or_404(session, VoiceModel, model_id, "Modelo")
    state = _model_read(request, session, model)
    if state.status != "ready":
        raise HTTPException(status_code=409, detail=state.problem or "El modelo no está listo todavía.")
    _applio_or_503()
    return model


def _start_conversion(
    request: Request,
    session: Session,
    model: VoiceModel,
    source: Path,
    original_name: str,
    payload: ConversionCreate | ConversionRepeat,
) -> ConversionRead:
    try:
        probe_audio(source)
    except AudioValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None

    conversion_id = new_id()
    settings = request.app.state.settings
    stored = store_copy(settings, source, "inputs", conversion_id)
    parameters = payload.model_dump(include={"pitch", "f0_method", "index_rate", "protect", "volume_envelope"})
    try:
        job_id = _jobs(request).submit(
            "convert_audio",
            {
                "data_dir": str(settings.data_dir),
                "conversion_id": conversion_id,
                "model_id": model.id,
                "input_path": stored.relative_path,
                "input_sha256": stored.sha256,
                "original_name": original_name,
                "parameters": parameters,
            },
        )
        conversion = Conversion(
            id=conversion_id,
            job_id=job_id,
            input_path=stored.relative_path,
            voice_model_id=model.id,
            original_name=original_name[:255],
            parameters_json={**parameters, "model_name": model.name},
        )
        session.add(conversion)
        session.commit()
    except Exception:
        stored.path.unlink(missing_ok=True)
        raise
    return _conversion_read(request, session, conversion)


@router.get("/conversions", response_model=list[ConversionRead])
def list_conversions(request: Request, session: DbSession) -> list[ConversionRead]:
    query = select(Conversion).order_by(literal_column("conversions.rowid").desc())
    return [_conversion_read(request, session, item) for item in list(session.scalars(query))]


@router.get("/conversions/{conversion_id}", response_model=ConversionRead)
def get_conversion(conversion_id: UUID, request: Request, session: DbSession) -> ConversionRead:
    return _conversion_read(request, session, _get_or_404(session, Conversion, conversion_id, "Conversión"))


@router.post(
    "/conversions/{conversion_id}/repeat", response_model=ConversionRead, status_code=status.HTTP_202_ACCEPTED
)
def repeat_conversion(
    conversion_id: UUID, payload: ConversionRepeat, request: Request, session: DbSession
) -> ConversionRead:
    """Paso 20: convierte otra vez la copia guardada de la entrada, con otro modelo o parámetros."""
    previous = _get_or_404(session, Conversion, conversion_id, "Conversión")
    model = _ready_model(request, session, payload.model_id)
    source = from_relative(request.app.state.settings, previous.input_path)
    if not source.is_file():
        raise HTTPException(status_code=404, detail="La copia del audio de entrada ya no está en la carpeta de datos.")
    return _start_conversion(request, session, model, source, previous.original_name or source.name, payload)


def _forget_job_busy(session: Session, job_id: str, label: str) -> None:
    job = session.get(Job, job_id)
    if job is not None and job.status in ("queued", "running"):
        raise HTTPException(status_code=409, detail=f"{label} sigue en marcha: cancélala o espera a que termine.")


@router.delete("/conversions/{conversion_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversion(conversion_id: UUID, request: Request, session: DbSession) -> Response:
    """Paso 20: borra el registro y sus audios (copia de entrada y resultado); nunca el modelo."""
    conversion = _get_or_404(session, Conversion, conversion_id, "Conversión")
    _forget_job_busy(session, conversion.job_id, "La conversión")
    data_dir = request.app.state.settings.data_dir
    for folder in (safe_path(data_dir, "outputs", conversion.id), safe_path(data_dir, "inputs", conversion.id)):
        shutil.rmtree(folder, ignore_errors=True)
    session.delete(conversion)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/conversions/{conversion_id}/files/{which}")
def conversion_file_location(
    conversion_id: UUID, which: Literal["input", "output"], request: Request, session: DbSession
) -> dict[str, str]:
    """Ruta absoluta de la copia de entrada o del resultado (para escucharlos y abrir su carpeta)."""
    conversion = _get_or_404(session, Conversion, conversion_id, "Conversión")
    if which == "output":
        _conversion_read(request, session, conversion)  # copia el resultado a la tabla si ya terminó
        if conversion.output_path is None:
            raise HTTPException(status_code=404, detail="La conversión todavía no tiene resultado.")
    relative_path = conversion.input_path if which == "input" else conversion.output_path
    path = from_relative(request.app.state.settings, relative_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="El archivo ya no está en la carpeta de datos.")
    return {"path": str(path)}


def _export(request: Request, source: str, payload: ExportCreate) -> ExportRead:
    try:
        path = export_audio(
            Path(source), Path(payload.target_path), request.app.state.settings.data_dir, overwrite=payload.overwrite
        )
    except ExportError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from None
    return ExportRead(path=str(path), size_bytes=path.stat().st_size)


@router.post("/conversions/{conversion_id}/export", response_model=ExportRead)
def export_conversion(
    conversion_id: UUID, payload: ExportCreate, request: Request, session: DbSession
) -> ExportRead:
    """Paso 21: copia del audio convertido en WAV, MP3 o FLAC."""
    return _export(request, conversion_file_location(conversion_id, "output", request, session)["path"], payload)


# --- Perfiles de ajustes de conversión (Paso 21) ---------------------------------------

PRESETS_SETTING = "conversion_presets"
MAX_PRESETS = 100


def _presets(session: Session) -> list[dict]:
    setting = session.get(AppSetting, PRESETS_SETTING)
    return list(setting.value) if setting and isinstance(setting.value, list) else []


def _save_presets(session: Session, presets: list[dict]) -> None:
    session.merge(AppSetting(key=PRESETS_SETTING, value=presets))
    session.commit()


@router.get("/presets", response_model=list[PresetRead])
def list_presets(session: DbSession) -> list[dict]:
    return sorted(_presets(session), key=lambda preset: preset["name"].casefold())


@router.post("/presets", response_model=PresetRead)
def save_preset(payload: PresetSave, session: DbSession) -> dict:
    """Crea el perfil o actualiza el que ya tiene ese nombre (sin distinguir mayúsculas)."""
    presets = _presets(session)
    previous = next((p for p in presets if p["name"].casefold() == payload.name.casefold()), None)
    if previous is None and len(presets) >= MAX_PRESETS:
        raise HTTPException(status_code=409, detail=f"Ya hay {MAX_PRESETS} perfiles. Borra alguno antes.")
    preset = {"id": previous["id"] if previous else new_id(), **payload.model_dump()}
    _save_presets(session, [p for p in presets if p is not previous] + [preset])
    return preset


@router.delete("/presets/{preset_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_preset(preset_id: UUID, session: DbSession) -> Response:
    presets = _presets(session)
    remaining = [preset for preset in presets if preset["id"] != str(preset_id)]
    if len(remaining) == len(presets):
        raise HTTPException(status_code=404, detail="Perfil no encontrado")
    _save_presets(session, remaining)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Aceleración / backends de cálculo (Paso 12) --------------------------------------

BACKEND_SETTING = "compute_backend"


def _compute_info(request: Request, session: Session) -> ComputeInfo:
    data_dir = request.app.state.settings.data_dir
    report = read_json(data_dir / REPORT_FILE)
    failed = {m["backend"] for m in (report or {}).get("measurements", []) if not m.get("ok")}
    hardware = detect_hardware()
    backends = list_supported_backends(hardware, failed)
    setting = session.get(AppSetting, BACKEND_SETTING)
    selected = setting.value if setting and isinstance(setting.value, str) else "cpu"
    # Si el elegido dejó de estar disponible (falló o cambió el equipo), se vuelve a la CPU.
    if not any(b.id == selected and b.state == "available" for b in backends):
        selected = "cpu"
    job_id = session.get(AppSetting, "compute_diagnostics_job")
    job = session.get(Job, job_id.value) if job_id and isinstance(job_id.value, str) else None
    return ComputeInfo(
        hardware=hardware.to_dict(),
        backends=[b.to_dict() for b in backends],
        selected=selected,
        report=report,
        diagnostics_job=JobRead.model_validate(job) if job else None,
    )


@router.get("/compute", response_model=ComputeInfo)
def compute_info(request: Request, session: DbSession) -> ComputeInfo:
    """Hardware, backends con su estado y motivo, backend elegido y último diagnóstico."""
    return _compute_info(request, session)


@router.post("/compute/backend", response_model=ComputeInfo)
def choose_backend(payload: ComputeBackendChoice, request: Request, session: DbSession) -> ComputeInfo:
    """Solo se puede elegir un backend disponible y que no falló en el último diagnóstico."""
    if payload.backend not in {backend.id for backend in BACKENDS}:
        raise HTTPException(status_code=422, detail="Backend desconocido.")
    info = _compute_info(request, session)
    status_ = next(b for b in info.backends if b["id"] == payload.backend)
    if status_["state"] != "available":
        raise HTTPException(status_code=409, detail=f"No se puede usar {status_['label']}: {status_['detail']}")
    session.merge(AppSetting(key=BACKEND_SETTING, value=payload.backend))
    session.commit()
    return _compute_info(request, session)


@router.post("/compute/diagnostics", response_model=ComputeInfo, status_code=status.HTTP_202_ACCEPTED)
def run_diagnostics(request: Request, session: DbSession) -> ComputeInfo:
    """Lanza el diagnóstico: mide la misma conversión con cada backend disponible."""
    current = session.get(AppSetting, "compute_diagnostics_job")
    if current and isinstance(current.value, str) and _job_busy(session, current.value):
        raise HTTPException(status_code=409, detail="Ya hay un diagnóstico en marcha.")
    ready = [m for m in session.scalars(select(VoiceModel)) if _model_read(request, session, m).status == "ready"]
    job_id = _jobs(request).submit(
        "hardware_diagnostics",
        {"data_dir": str(request.app.state.settings.data_dir), "model_id": ready[-1].id if ready else None},
    )
    session.merge(AppSetting(key="compute_diagnostics_job", value=job_id))
    session.commit()
    return _compute_info(request, session)


# --- Texto a voz con una voz base (Paso 18) ---------------------------------------------


def _piper_or_503() -> PiperTtsEngine:
    try:
        return PiperTtsEngine(locate_piper())
    except PiperNotInstalled as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from None


@router.get("/tts/voices")
def tts_voices() -> dict:
    """Voces del catálogo de Piper con su licencia y si están instaladas."""
    engine = _piper_or_503()
    try:
        voices = [voice.to_dict() for voice in engine.list_voices()]
    except PiperNotInstalled as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from None
    return {"engine": engine.name, "engine_version": engine.version, "device": "cpu", "voices": voices}


def _tts_read(request: Request, session: Session, synthesis: TtsSynthesis) -> TtsRead:
    job = _get_or_404(session, Job, UUID(synthesis.job_id), "Trabajo")
    result = None
    if job.status == "succeeded":
        folder = safe_path(request.app.state.settings.data_dir, "outputs", "tts", synthesis.id)
        result = read_json(folder / tts_job.RESULT_FILE)
        if result and synthesis.output_path is None:
            synthesis.output_path = f"outputs/tts/{synthesis.id}/{result['output']['file']}"
            synthesis.duration_seconds = result["output"]["duration_seconds"]
            session.commit()
    parameters = dict(synthesis.parameters_json)
    model_name = parameters.pop("model_name", None)
    stage = (job.error_code or "").split(":", 1)[0] if job.status == "failed" else None
    return TtsRead(
        id=synthesis.id,
        engine=synthesis.engine,
        voice_id=synthesis.voice_id,
        text=synthesis.text,
        parameters=parameters,
        job=JobRead.model_validate(job),
        model_id=synthesis.voice_model_id,
        model_name=model_name,
        failed_stage=stage if stage in ("tts", "conversion") else None,
        created_at=synthesis.created_at,
        output_path=synthesis.output_path,
        duration_seconds=synthesis.duration_seconds,
        result=result,
    )


@router.post("/tts", response_model=TtsRead, status_code=status.HTTP_202_ACCEPTED)
def start_tts(payload: TtsCreate, request: Request, session: DbSession) -> TtsRead:
    """Lanza `synthesize_text` (solo voz base de Piper) o, con `model_id`, `synthesize_with_model`
    (Paso 19: voz base convertida con un modelo de «Mis modelos»)."""
    engine = _piper_or_503()
    model = None
    if payload.model_id is not None:
        model = _get_or_404(session, VoiceModel, payload.model_id, "Modelo")
        state = _model_read(request, session, model)
        if state.status != "ready":
            raise HTTPException(status_code=409, detail=state.problem or "El modelo no está listo todavía.")
        _applio_or_503()
    voice = next((v for v in engine.list_voices() if v.id == payload.voice_id), None)
    if voice is None:
        raise HTTPException(status_code=404, detail="Esa voz no está en el catálogo.")
    if not voice.installed:
        raise HTTPException(status_code=409, detail=voice.problem or "La voz no está instalada.")
    if payload.speaker >= voice.speakers:
        raise HTTPException(status_code=422, detail=f"La voz solo tiene {voice.speakers} hablante(s).")
    text = normalize_text(payload.text)
    if not text:
        raise HTTPException(status_code=422, detail="El texto está vacío.")
    settings = payload.model_dump(include={"speaker", "length_scale", "sentence_silence"})
    synthesis_id = new_id()
    job_params = {
        "data_dir": str(request.app.state.settings.data_dir),
        "synthesis_id": synthesis_id,
        "text": text,
        "voice_id": voice.id,
        "settings": settings,
    }
    stored = {**settings, "voice_label": voice.label}
    if model is None:
        job_id = _jobs(request).submit("synthesize_text", job_params)
    else:
        conversion = (payload.conversion or TtsConversion()).model_dump()
        job_id = _jobs(request).submit(
            "synthesize_with_model", {**job_params, "model_id": model.id, "conversion": conversion}
        )
        stored = {**stored, "conversion": conversion, "model_name": model.name}
    synthesis = TtsSynthesis(
        id=synthesis_id,
        job_id=job_id,
        engine=engine.name,
        voice_id=voice.id,
        text=text,
        parameters_json=stored,
        voice_model_id=model.id if model else None,
    )
    session.add(synthesis)
    session.commit()
    return _tts_read(request, session, synthesis)


@router.get("/tts", response_model=list[TtsRead])
def list_tts(request: Request, session: DbSession, limit: Annotated[int, Query(ge=1, le=200)] = 20) -> list[TtsRead]:
    query = select(TtsSynthesis).order_by(literal_column("tts_syntheses.rowid").desc()).limit(limit)
    return [_tts_read(request, session, item) for item in list(session.scalars(query))]


@router.get("/tts/{synthesis_id}", response_model=TtsRead)
def get_tts(synthesis_id: UUID, request: Request, session: DbSession) -> TtsRead:
    return _tts_read(request, session, _get_or_404(session, TtsSynthesis, synthesis_id, "Síntesis"))


@router.delete("/tts/{synthesis_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_tts(synthesis_id: UUID, request: Request, session: DbSession) -> Response:
    """Paso 20: borra el registro y sus audios (voz base y resultado); nunca el modelo ni la voz."""
    synthesis = _get_or_404(session, TtsSynthesis, synthesis_id, "Síntesis")
    _forget_job_busy(session, synthesis.job_id, "La síntesis")
    shutil.rmtree(safe_path(request.app.state.settings.data_dir, "outputs", "tts", synthesis.id), ignore_errors=True)
    session.delete(synthesis)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/tts/{synthesis_id}/file")
def tts_file_location(
    synthesis_id: UUID,
    request: Request,
    session: DbSession,
    which: Literal["output", "base"] = "output",
) -> dict[str, str]:
    """Ruta absoluta del audio generado (para escucharlo y abrir su carpeta).

    `which=base`: la voz base de Piper antes de convertirla (solo si se convirtió con un modelo).
    """
    synthesis = _get_or_404(session, TtsSynthesis, synthesis_id, "Síntesis")
    read = _tts_read(request, session, synthesis)
    if synthesis.output_path is None:
        raise HTTPException(status_code=404, detail="La síntesis todavía no tiene resultado.")
    relative_path = synthesis.output_path
    if which == "base":
        base = (read.result or {}).get("base")
        if not base:
            raise HTTPException(status_code=404, detail="Esta síntesis no se convirtió: no hay voz base aparte.")
        relative_path = f"outputs/tts/{synthesis.id}/{base['file']}"
    path = from_relative(request.app.state.settings, relative_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="El archivo ya no está en la carpeta de datos.")
    return {"path": str(path)}


@router.post("/tts/{synthesis_id}/export", response_model=ExportRead)
def export_tts(synthesis_id: UUID, payload: ExportCreate, request: Request, session: DbSession) -> ExportRead:
    """Paso 21: copia del audio generado en WAV, MP3 o FLAC."""
    return _export(request, tts_file_location(synthesis_id, request, session)["path"], payload)
