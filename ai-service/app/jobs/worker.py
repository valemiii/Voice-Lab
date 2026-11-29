"""Código que corre DENTRO del proceso hijo de cada trabajo.

El hijo no toca la base de datos: envía mensajes por una cola y el JobManager (proceso
del servicio) es el único que escribe en la tabla jobs. Así no hay bloqueos de SQLite.
Este módulo se importa en un proceso nuevo (spawn), por eso no importa FastAPI ni la base.
"""

from __future__ import annotations

import logging
import traceback
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class JobCancelled(Exception):
    """El trabajo detectó la petición de cancelación y se detuvo de forma ordenada."""


class JobFailure(Exception):
    """Fallo esperado con código y mensaje aptos para la usuaria."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class JobContext:
    """Lo que un trabajo puede hacer: informar progreso, escribir log y comprobar cancelación."""

    def __init__(self, job_id: str, outbox, cancel_event, logger: logging.Logger) -> None:
        self.job_id = job_id
        self._outbox = outbox
        self._cancel_event = cancel_event
        self.logger = logger

    def progress(self, value: float | None, stage: str | None = None, message: str | None = None) -> None:
        """`value` en 0..100 si es medible; None si es indeterminado (nunca se inventa)."""
        if value is not None:
            value = max(0.0, min(100.0, float(value)))
        self._outbox.put(("progress", value, stage, message))

    def log(self, message: str) -> None:
        self.logger.info(message)

    @property
    def cancel_requested(self) -> bool:
        return self._cancel_event.is_set()

    def check_cancelled(self) -> None:
        if self._cancel_event.is_set():
            raise JobCancelled()

    def wait(self, seconds: float) -> None:
        """Espera interrumpible por cancelación."""
        if self._cancel_event.wait(seconds):
            raise JobCancelled()


JobFunction = Callable[[JobContext, dict[str, Any]], None]


def _job_logger(job_id: str, log_path: Path) -> logging.Logger:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(f"voicelab.job.{job_id}")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%dT%H:%M:%S%z"))
    logger.addHandler(handler)
    return logger


def run_job_process(job_id: str, job_type: str, params: dict[str, Any], log_path: str, outbox, cancel_event) -> None:
    """Punto de entrada del proceso hijo."""
    from app.jobs.registry import JOB_TYPES

    logger = _job_logger(job_id, Path(log_path))
    logger.info("Inicio del trabajo %s (%s) a las %s", job_id, job_type, datetime.now(UTC).isoformat())
    context = JobContext(job_id, outbox, cancel_event, logger)
    try:
        JOB_TYPES[job_type].function(context, params)
    except JobCancelled:
        logger.info("Trabajo cancelado a petición de la usuaria")
        outbox.put(("cancelled",))
    except JobFailure as failure:
        logger.error("Trabajo fallido [%s]: %s", failure.code, failure.message)
        outbox.put(("failed", failure.code, failure.message))
    except Exception as exc:  # noqa: BLE001 - cualquier error del trabajo se informa, no se oculta
        logger.error("Error inesperado:\n%s", traceback.format_exc())
        outbox.put(("failed", "unexpected_error", f"Error inesperado: {exc}"))
    else:
        logger.info("Trabajo completado")
        outbox.put(("succeeded",))
    finally:
        for handler in list(logger.handlers):
            handler.close()
            logger.removeHandler(handler)
