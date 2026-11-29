"""Rutas /v1 de proyectos y datasets. Todas exigen el token de sesión."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.config import STORAGE_SUBDIRS
from app.db import get_session
from app.jobs.manager import JobAlreadyFinished, JobManager, JobNotFound
from app.models import Dataset, DatasetFile, Job, Project
from app.schemas import (
    CleanupResult,
    DatasetCreate,
    DatasetRead,
    JobRead,
    ProjectCreate,
    ProjectRead,
    SleepJobCreate,
    StorageInfo,
)
from app.storage import cleanup_temp, temp_size_bytes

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
