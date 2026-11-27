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
from pydantic import BaseModel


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
    yield


app = FastAPI(title="Voice Lab AI Service", version="0.1.0", lifespan=lifespan)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    response = await call_next(request)
    logger.info("request method=%s path=%s status=%s", request.method, request.url.path, response.status_code)
    return response


@app.exception_handler(Exception)
async def log_unhandled_exception(_request: Request, exc: Exception):
    from fastapi.responses import JSONResponse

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
