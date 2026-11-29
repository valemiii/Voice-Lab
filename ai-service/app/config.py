"""Configuración del servicio: ubicación de los datos del usuario."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SERVICE_DIR.parent
STORAGE_SUBDIRS = ("datasets", "experiments", "models", "inputs", "outputs", "temp", "logs", "db")


@dataclass(frozen=True)
class Settings:
    data_dir: Path

    @property
    def db_path(self) -> Path:
        return self.data_dir / "db" / "voicelab.db"

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.db_path.as_posix()}"


def load_settings() -> Settings:
    """Lee VOICELAB_DATA_DIR; en desarrollo usa ./storage-dev en la raíz del repositorio.

    Electron pasa la carpeta definitiva (%APPDATA%/VoiceLab/storage en la app instalada).
    """
    configured = os.getenv("VOICELAB_DATA_DIR", "").strip()
    data_dir = Path(configured).expanduser() if configured else REPO_ROOT / "storage-dev"
    return Settings(data_dir=data_dir.resolve())


def ensure_storage(settings: Settings) -> None:
    for name in STORAGE_SUBDIRS:
        (settings.data_dir / name).mkdir(parents=True, exist_ok=True)
