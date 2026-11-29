"""Esquemas Pydantic de entrada y salida para /v1."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProjectCreate(_Input):
    name: Name
    description: Description | None = None


class ProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime


class DatasetCreate(_Input):
    project_id: UUID
    name: Name


class DatasetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    name: str
    status: str
    total_duration_seconds: float
    created_at: datetime


class StorageInfo(BaseModel):
    data_dir: str
    folders: list[str]
    temp_bytes: int


class CleanupResult(BaseModel):
    removed: int
