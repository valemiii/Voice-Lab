"""Rutas /v1 (proyectos, datasets, grabaciones, almacenamiento y trabajos). Todas exigen el token."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import exists, literal_column, select
from sqlalchemy.orm import Session

from app.config import STORAGE_SUBDIRS
from app.db import get_session
from app.audio_analysis import AudioAnalysis, analyze_audio
from app.jobs.manager import JobAlreadyFinished, JobManager, JobNotFound
from app.engines.applio import APPLIO_VERSION, ApplioNotInstalled, locate_applio
from app.jobs.extract import extraction_is_current, extraction_params, read_json
from app.models import Dataset, DatasetFile, Experiment, FileValidationStatus, Job, Project, new_id
from app.schemas import (
    AudioAnalysisRead,
    CleanupResult,
    DatasetCreate,
    DatasetFileRead,
    DatasetRead,
    ExperimentCreate,
    ExperimentFileSummary,
    ExperimentRead,
    ExtractCreate,
    ExtractionRead,
    JobRead,
    ProjectCreate,
    ProjectRead,
    SleepJobCreate,
    SourceFile,
    StorageInfo,
)
from app.storage import AudioValidationError, cleanup_temp, from_relative, safe_path, store_copy, temp_size_bytes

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
    return StorageInfo(
        data_dir=str(settings.data_dir), folders=list(STORAGE_SUBDIRS), temp_bytes=temp_size_bytes(settings)
    )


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
