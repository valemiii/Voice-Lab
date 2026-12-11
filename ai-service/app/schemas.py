"""Esquemas Pydantic de entrada y salida para /v1."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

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
    free_bytes: int
    low_space: bool


class CleanupResult(BaseModel):
    removed: int


class JobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    type: str
    status: str
    progress: float | None
    current_stage: str | None
    message: str | None
    error_code: str | None
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class SleepJobCreate(_Input):
    seconds: float = Field(ge=0.1, le=120)
    fail: bool = False


class SourceFile(_Input):
    """Ruta absoluta de un archivo de la usuaria. Solo la envía el proceso principal de Electron."""

    path: Annotated[str, StringConstraints(min_length=1, max_length=4096)]


class AudioAnalysisRead(BaseModel):
    container: str
    codec: str
    duration_seconds: float | None
    sample_rate: int | None
    channels: int | None
    size_bytes: int
    mean_volume_db: float | None
    max_volume_db: float | None
    clipped_samples: int
    silence_seconds: float
    warnings: list[str]


class DatasetFileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    dataset_id: str
    original_name: str
    format: str
    duration_seconds: float | None
    sample_rate: int | None
    channels: int | None
    validation_status: str
    warnings: list[str]
    checksum: str


class ExperimentCreate(_Input):
    """Preparar un dataset para entrenar. Las frecuencias son las que acepta `core.py preprocess`."""

    sample_rate: Literal[32000, 40000, 48000] = 40000
    excluded_file_ids: list[UUID] = Field(default_factory=list, max_length=500)


class ExtractCreate(_Input):
    """Parámetros de `core.py extract` que ofrece Voice Lab (ver docs/ENGINE_DECISION.md)."""

    f0_method: Literal["rmvpe", "crepe", "fcpe"] = "rmvpe"
    embedder_model: Literal["contentvec"] = "contentvec"


class ExtractionRead(BaseModel):
    f0_method: str
    embedder_model: str
    segments: int
    features: int
    device: str
    finished_at: datetime


class ExperimentFileSummary(BaseModel):
    file_id: str
    original_name: str
    segments: int
    segment_seconds: float


class ExperimentRead(BaseModel):
    id: str
    dataset_id: str
    engine: str
    engine_version: str
    sample_rate: int
    excluded_file_ids: list[str]
    created_at: datetime
    job: JobRead
    # Solo cuando el manifiesto existe (preparación terminada).
    totals: dict[str, Any] | None = None
    files: list[ExperimentFileSummary] | None = None
    # Paso 14: último trabajo de extracción y, si terminó bien, su resultado.
    extract_job: JobRead | None = None
    extraction: ExtractionRead | None = None


class TrainingCreate(_Input):
    """Parámetros de `core.py train` que ofrece Voice Lab (ver docs/ENGINE_DECISION.md)."""

    name: Name
    total_epoch: int = Field(default=20, ge=1, le=1000)
    # Applio admite hasta 50; en CPU con poca memoria más de 16 no tiene sentido.
    batch_size: int = Field(default=4, ge=1, le=16)
    save_every_epoch: int = Field(default=5, ge=1, le=100)
    # True = continuar desde el último checkpoint guardado de este experimento.
    resume: bool = False


class TrainingPlan(BaseModel):
    """Resumen que la usuaria revisa y confirma antes de entrenar."""

    ready: bool
    reason: str | None
    segments: int
    segment_seconds: float
    features: int
    sample_rate: int
    backend: str
    backend_detail: str
    ram_bytes: int | None
    suggested_batch_size: int
    disk_free_bytes: int
    estimated_bytes: int
    can_resume: bool
    resume_from_epoch: int | None


class TrainingRead(BaseModel):
    id: str
    name: str | None
    experiment_id: str
    dataset_id: str
    configuration: dict[str, Any]
    job: JobRead
    # Solo si terminó bien: contenido de training.json.
    result: dict[str, Any] | None = None
    # Modelo de «Mis modelos» exportado desde este entrenamiento, si existe (Paso 16).
    exported_model_id: str | None = None


class ModelExport(_Input):
    name: Name


class ModelRead(BaseModel):
    """Modelo en «Mis modelos». status: processing (exportando o comprobando), ready o invalid."""

    id: str
    name: str
    project_id: str
    training_run_id: str | None
    engine: str
    engine_version: str
    status: Literal["processing", "ready", "invalid"]
    # Motivo si es invalid (error del último trabajo o archivo que falta).
    problem: str | None
    created_at: datetime
    job: JobRead | None
    sample_rate: int | None
    embedder: str | None
    # Contenido de model.json cuando existe (metadatos leídos con core.py model-information).
    metadata: dict[str, Any] | None = None


class ConversionCreate(_Input):
    """Convertir un audio de la usuaria con un modelo de «Mis modelos» (Paso 10).

    Rangos del `core.py infer --help` de Applio 3.7.2 (docs/ENGINE_DECISION.md).
    """

    model_id: UUID
    # Ruta absoluta del audio elegido; solo la envía el proceso principal de Electron.
    source_path: Annotated[str, StringConstraints(min_length=1, max_length=4096)]
    pitch: int = Field(default=0, ge=-24, le=24)
    f0_method: Literal["rmvpe", "fcpe", "crepe"] = "rmvpe"
    index_rate: float = Field(default=0.3, ge=0, le=1)
    protect: float = Field(default=0.33, ge=0, le=0.5)
    volume_envelope: float = Field(default=1.0, ge=0, le=1)


class ConversionRepeat(_Input):
    """Paso 20: repetir una conversión del historial con otro modelo o parámetros."""

    model_id: UUID
    pitch: int = Field(default=0, ge=-24, le=24)
    f0_method: Literal["rmvpe", "fcpe", "crepe"] = "rmvpe"
    index_rate: float = Field(default=0.3, ge=0, le=1)
    protect: float = Field(default=0.33, ge=0, le=0.5)
    volume_envelope: float = Field(default=1.0, ge=0, le=1)


class ExportCreate(_Input):
    """Paso 21: guardar una copia del resultado. El formato lo da la extensión."""

    # Ruta absoluta elegida en el diálogo nativo; solo la envía el proceso principal de Electron.
    target_path: Annotated[str, StringConstraints(min_length=1, max_length=4096)]
    # True solo si la usuaria confirmó en el diálogo que quiere sustituir ese archivo.
    overwrite: bool = False


class ExportRead(BaseModel):
    path: str
    size_bytes: int


class ConversionRead(BaseModel):
    id: str
    model_id: str | None
    model_name: str | None
    original_name: str | None
    parameters: dict[str, Any]
    job: JobRead
    created_at: datetime
    # Cuando terminó bien:
    output_path: str | None = None
    duration_seconds: float | None = None
    device: str | None = None
    # Contenido de conversion.json cuando existe.
    result: dict[str, Any] | None = None


class ComputeBackendChoice(_Input):
    backend: Annotated[str, StringConstraints(min_length=1, max_length=40)]


class ComputeInfo(BaseModel):
    """Paso 12: hardware detectado, backends (available/unsupported/failed + motivo) y diagnóstico."""

    hardware: dict[str, Any]
    backends: list[dict[str, Any]]
    selected: str
    # Contenido de <datos>/hardware_report.json (último diagnóstico), si existe.
    report: dict[str, Any] | None
    diagnostics_job: JobRead | None


class TtsConversion(_Input):
    """Parámetros de la conversión con tu modelo (mismos rangos que ConversionCreate)."""

    pitch: int = Field(default=0, ge=-24, le=24)
    f0_method: Literal["rmvpe", "fcpe", "crepe"] = "rmvpe"
    index_rate: float = Field(default=0.3, ge=0, le=1)
    protect: float = Field(default=0.33, ge=0, le=0.5)
    volume_envelope: float = Field(default=1.0, ge=0, le=1)


class PresetSave(_Input):
    """Paso 21: perfil de ajustes de conversión. Guardar con un nombre existente lo actualiza."""

    name: Name
    parameters: TtsConversion


class PresetRead(BaseModel):
    id: str
    name: str
    parameters: TtsConversion


class SystemComponent(BaseModel):
    id: str
    label: str
    ok: bool
    detail: str | None = None


class SystemStatus(BaseModel):
    components: list[SystemComponent]


class TtsCreate(_Input):
    """Leer un texto con una voz base de Piper (Paso 18). Rangos elegidos por Voice Lab."""

    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]
    voice_id: Annotated[str, StringConstraints(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9_\-]+$")]
    speaker: int = Field(default=0, ge=0, le=999)
    # None = el valor que trae la voz. Mayor que 1 = más lento.
    length_scale: float | None = Field(default=None, ge=0.5, le=2.0)
    sentence_silence: float = Field(default=0.0, ge=0, le=2)
    # Paso 19: si se indica, la voz base se convierte con este modelo de «Mis modelos».
    model_id: UUID | None = None
    conversion: TtsConversion | None = None


class TtsRead(BaseModel):
    id: str
    engine: str
    voice_id: str
    text: str
    parameters: dict[str, Any]
    job: JobRead
    # Paso 19: modelo destino (None si fue solo voz base o si se borró el modelo).
    model_id: str | None = None
    model_name: str | None = None
    # Si el trabajo falló: "tts" (voz base) o "conversion" (tu modelo); None si no se sabe.
    failed_stage: Literal["tts", "conversion"] | None = None
    created_at: datetime
    output_path: str | None = None
    duration_seconds: float | None = None
    # Contenido de tts.json cuando existe.
    result: dict[str, Any] | None = None
