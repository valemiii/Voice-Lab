"""JobManager: cola de trabajos en procesos aparte.

- Cada trabajo corre en un proceso hijo (multiprocessing spawn), fuera del hilo de la API.
- Un hilo despachador es el único escritor de la tabla jobs para el progreso.
- Como máximo `max_heavy` trabajos pesados a la vez; el resto espera en cola.
- Cancelar: en cola se cancela al momento; en curso se avisa al hijo y, si no se detiene
  en `cancel_grace_s`, se termina el proceso.
"""

from __future__ import annotations

import logging
import multiprocessing
import queue
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from app.jobs.process_group import ProcessGroup
from app.jobs.registry import JOB_TYPES
from app.jobs.worker import run_job_process
from app.models import Job, RunStatus

logger = logging.getLogger("voicelab.jobs")
FINAL_STATES = {RunStatus.SUCCEEDED, RunStatus.FAILED, RunStatus.CANCELLED}
_MP = multiprocessing.get_context("spawn")


class JobNotFound(LookupError):
    pass


class JobAlreadyFinished(RuntimeError):
    pass


@dataclass
class _Pending:
    job_id: str
    job_type: str
    params: dict[str, Any]


@dataclass
class _Running:
    job_id: str
    heavy: bool
    process: Any
    outbox: Any
    cancel_event: Any
    log_path: Path
    group: ProcessGroup
    cancel_requested_at: float | None = None
    outcome: tuple | None = field(default=None)


def _now() -> datetime:
    return datetime.now(UTC)


class JobManager:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        logs_dir: Path,
        *,
        max_heavy: int = 1,
        poll_interval_s: float = 0.1,
        cancel_grace_s: float = 5.0,
    ) -> None:
        self._sessions = session_factory
        self._logs_dir = logs_dir
        self._max_heavy = max(1, max_heavy)
        self._poll = poll_interval_s
        self._grace = cancel_grace_s
        self._lock = threading.Lock()
        self._pending: deque[_Pending] = deque()
        self._running: dict[str, _Running] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # --- ciclo de vida ---------------------------------------------------------

    def recover_orphans(self) -> int:
        """Al arrancar no hay hijos vivos: lo que quedó en curso o en cola de otra sesión falla."""
        with self._sessions() as session:
            running = session.execute(
                update(Job)
                .where(Job.status == RunStatus.RUNNING)
                .values(
                    status=RunStatus.FAILED,
                    error_code="interrupted",
                    error_message="La aplicación se cerró mientras el trabajo estaba en curso.",
                    finished_at=_now(),
                )
            ).rowcount
            queued = session.execute(
                update(Job)
                .where(Job.status == RunStatus.QUEUED)
                .values(
                    status=RunStatus.FAILED,
                    error_code="not_started",
                    error_message="La aplicación se cerró antes de que el trabajo empezara.",
                    finished_at=_now(),
                )
            ).rowcount
            session.commit()
        if running or queued:
            logger.warning("Trabajos huérfanos marcados como fallidos: %s en curso, %s en cola", running, queued)
        return running + queued

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="voicelab-jobs", daemon=True)
        self._thread.start()

    def shutdown(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
        with self._lock:
            running = list(self._running.values())
            self._running.clear()
            self._pending.clear()
        for job in running:
            job.cancel_event.set()
            job.process.join(timeout=2)
            if job.process.is_alive():
                job.group.terminate()
                job.process.join(timeout=2)
            job.group.close()
        # Lo que no terminó queda en running/queued y recover_orphans lo explica al reiniciar.

    # --- API pública -----------------------------------------------------------

    def submit(self, job_type: str, params: dict[str, Any]) -> str:
        if job_type not in JOB_TYPES:
            raise ValueError(f"Tipo de trabajo desconocido: {job_type}")
        # El bloqueo cubre la inserción y la cola: una cancelación no puede colarse en medio.
        with self._lock:
            with self._sessions() as session:
                job = Job(type=job_type, status=RunStatus.QUEUED, progress=None, message="En cola")
                session.add(job)
                session.commit()
                job_id = job.id
            self._pending.append(_Pending(job_id, job_type, params))
        return job_id

    def cancel(self, job_id: str) -> None:
        with self._lock:
            for pending in list(self._pending):
                if pending.job_id == job_id:
                    self._pending.remove(pending)
                    self._finish(job_id, RunStatus.CANCELLED, message="Cancelado antes de empezar")
                    return
            running = self._running.get(job_id)
            if running is not None:
                if running.cancel_requested_at is None:
                    running.cancel_requested_at = time.monotonic()
                    running.cancel_event.set()
                    self._update(job_id, message="Cancelando…")
                return
        with self._sessions() as session:
            job = session.get(Job, job_id)
            if job is None:
                raise JobNotFound(job_id)
            if job.status in FINAL_STATES:
                raise JobAlreadyFinished(job_id)
        # Existe en la base pero no en memoria: solo pasa con huérfanos ya recuperados.
        self._finish(job_id, RunStatus.CANCELLED, message="Cancelado")

    def log_path(self, job_id: str) -> Path:
        return self._logs_dir / f"{job_id}.log"

    # --- despachador -----------------------------------------------------------

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._tick()
            except Exception:  # noqa: BLE001 - el despachador nunca debe morir en silencio
                logger.exception("Error en el despachador de trabajos")
            self._stop.wait(self._poll)

    def _tick(self) -> None:
        with self._lock:
            for job in list(self._running.values()):
                self._drain(job)
                if not job.process.is_alive():
                    job.process.join()
                    self._drain(job)
                    self._close(job)
                elif job.cancel_requested_at is not None and time.monotonic() - job.cancel_requested_at > self._grace:
                    logger.warning("El trabajo %s no se detuvo a tiempo; se termina el proceso", job.job_id)
                    job.group.terminate()
            self._start_eligible()

    def _drain(self, job: _Running) -> None:
        while True:
            try:
                message = job.outbox.get_nowait()
            except queue.Empty:
                return
            except (EOFError, OSError):
                return
            if message[0] == "progress":
                _, value, stage, text = message
                fields: dict[str, Any] = {"progress": value}
                if stage is not None:
                    fields["current_stage"] = stage
                if text is not None and job.cancel_requested_at is None:
                    fields["message"] = text
                self._update(job.job_id, **fields)
            else:
                job.outcome = message

    def _close(self, job: _Running) -> None:
        del self._running[job.job_id]
        job.group.close()
        outcome = job.outcome
        if outcome and outcome[0] == "succeeded":
            self._finish(job.job_id, RunStatus.SUCCEEDED, message="Completado")
        elif (outcome and outcome[0] == "cancelled") or job.cancel_requested_at is not None:
            self._finish(job.job_id, RunStatus.CANCELLED, message="Cancelado por la usuaria")
        elif outcome and outcome[0] == "failed":
            self._finish(job.job_id, RunStatus.FAILED, error_code=outcome[1], error_message=outcome[2])
        else:
            self._finish(
                job.job_id,
                RunStatus.FAILED,
                error_code="process_crashed",
                error_message=f"El proceso del trabajo terminó inesperadamente (código {job.process.exitcode}).",
            )

    def _start_eligible(self) -> None:
        heavy_running = sum(1 for job in self._running.values() if job.heavy)
        for pending in list(self._pending):
            heavy = JOB_TYPES[pending.job_type].heavy
            if heavy and heavy_running >= self._max_heavy:
                continue
            self._pending.remove(pending)
            self._launch(pending, heavy)
            heavy_running += int(heavy)

    def _launch(self, pending: _Pending, heavy: bool) -> None:
        outbox = _MP.Queue()
        cancel_event = _MP.Event()
        log_path = self.log_path(pending.job_id)
        process = _MP.Process(
            target=run_job_process,
            args=(pending.job_id, pending.job_type, pending.params, str(log_path), outbox, cancel_event),
            name=f"voicelab-job-{pending.job_id}",
            daemon=True,
        )
        self._update(pending.job_id, status=RunStatus.RUNNING, started_at=_now(), message="Iniciando…")
        group = ProcessGroup()
        process.start()
        group.add(process)
        self._running[pending.job_id] = _Running(pending.job_id, heavy, process, outbox, cancel_event, log_path, group)
        logger.info("Trabajo %s (%s) iniciado en el proceso %s", pending.job_id, pending.job_type, process.pid)

    # --- base de datos ---------------------------------------------------------

    def _update(self, job_id: str, **fields: Any) -> None:
        with self._sessions() as session:
            session.execute(update(Job).where(Job.id == job_id).values(**fields))
            session.commit()

    def _finish(self, job_id: str, status: RunStatus, **fields: Any) -> None:
        values: dict[str, Any] = {"status": status, "finished_at": _now(), **fields}
        if status == RunStatus.SUCCEEDED:
            values["progress"] = 100.0
        self._update(job_id, **values)
        logger.info("Trabajo %s terminó con estado %s", job_id, status.value)
