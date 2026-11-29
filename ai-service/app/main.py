"""API local mínima y autenticada para el servicio de Voice Lab."""

from __future__ import annotations

import hmac
import logging
import os
import platform
import shutil
import sys
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import sessionmaker

from app.api_v1 import router as v1_router
from app.config import ensure_storage, load_settings
from app.db import create_db_engine, run_migrations
from app.jobs.manager import JobManager
from app.storage import cleanup_temp, safe_path


class HealthResponse(BaseModel):
    status: str
    service: str
    pid: int


class DiagnosticsResponse(BaseModel):
    python_version: str
    platform: str
    ffmpeg: str | None
    hardware: list[str]


def configure_logging() -> None:
    logging.basicConfig(
        level=os.getenv("VOICELAB_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S%z",
    )


configure_logging()
logger = logging.getLogger("voicelab.ai_service")


def require_session_token(
    request: Request,
    x_voice_lab_token: Annotated[str | None, Header(alias="X-VoiceLab-Token")] = None,
) -> None:
    expected = request.app.state.session_token
    if not expected or not x_voice_lab_token or not hmac.compare_digest(expected, x_voice_lab_token):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token local inválido")


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.session_token = os.getenv("VOICELAB_SESSION_TOKEN", "")
    if not app.state.session_token:
        logger.warning("VOICELAB_SESSION_TOKEN no está configurado; las rutas protegidas rechazarán solicitudes")
    settings = load_settings()
    ensure_storage(settings)
    engine = create_db_engine(settings)
    run_migrations(engine)
    app.state.settings = settings
    app.state.session_factory = sessionmaker(engine, expire_on_commit=False)
    job_manager = JobManager(
        app.state.session_factory,
        safe_path(settings.data_dir, "logs", "jobs"),
        max_heavy=int(os.getenv("VOICELAB_MAX_HEAVY_JOBS", "1")),
    )
    job_manager.recover_orphans()
    job_manager.start()
    app.state.job_manager = job_manager
    logger.info("Base de datos lista en %s", settings.db_path)
    # Al arrancar no hay trabajos vivos: lo que quede en temp/ es de una sesión anterior.
    logger.info("Temporales eliminados al iniciar: %s", cleanup_temp(settings))
    try:
        yield
    finally:
        job_manager.shutdown()
        engine.dispose()


app = FastAPI(title="Voice Lab AI Service", version="0.1.0", lifespan=lifespan)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    response = await call_next(request)
    logger.info("request method=%s path=%s status=%s", request.method, request.url.path, response.status_code)
    return response


_VALIDATION_MESSAGES = {
    "missing": "Campo obligatorio",
    "string_too_short": "No puede estar vacío",
    "string_too_long": "Es demasiado largo",
    "string_type": "Debe ser texto",
    "uuid_parsing": "Identificador inválido",
    "uuid_type": "Identificador inválido",
    "extra_forbidden": "Campo no permitido",
    "json_invalid": "JSON inválido",
}


@app.exception_handler(RequestValidationError)
async def explain_validation_error(_request: Request, exc: RequestValidationError):
    errors = [
        {
            "field": ".".join(str(part) for part in error["loc"] if part not in ("body", "query", "path")),
            "message": _VALIDATION_MESSAGES.get(error["type"], error["msg"]),
        }
        for error in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": "Datos inválidos", "errors": errors})


@app.exception_handler(Exception)
async def log_unhandled_exception(_request: Request, exc: Exception):
    logger.exception("Unhandled service error: %s", exc)
    return JSONResponse(status_code=500, content={"detail": "Error interno del servicio local"})


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(status="ok", service="voice-lab-ai", pid=os.getpid())


@app.get("/diagnostics", response_model=DiagnosticsResponse, dependencies=[Depends(require_session_token)])
async def diagnostics() -> DiagnosticsResponse:
    # Reporta los adaptadores visibles; no afirma que estén acelerando IA.
    try:
        import importlib.util

        has_torch = importlib.util.find_spec("torch") is not None
    except (ImportError, ValueError):
        has_torch = False
    hardware = ["CPU"]
    if has_torch:
        try:
            import torch

            if torch.cuda.is_available():
                hardware.append(f"CUDA visible: {torch.cuda.get_device_name(0)}")
            if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
                hardware.append("MPS visible")
        except Exception:
            logger.exception("No se pudo consultar el hardware de PyTorch")

    return DiagnosticsResponse(
        python_version=sys.version.split()[0],
        platform=f"{platform.system()} {platform.release()} ({platform.machine()})",
        ffmpeg=shutil.which("ffmpeg"),
        hardware=hardware,
    )


app.include_router(v1_router, dependencies=[Depends(require_session_token)])
