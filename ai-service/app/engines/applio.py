"""Ejecución de Applio (`core.py`) como subproceso aislado.

- Applio vive en su propio venv (engines/applio/.venv) y su código en engines/applio/runtime.
- Siempre se llama con una LISTA de argumentos (nunca un string de shell).
- Los argumentos usados son solo los que muestra el `--help` real (docs/ENGINE_DECISION.md).
- APPLIO_LOGS_DIR hace que Applio escriba sus resultados en la carpeta de datos de la
  usuaria (experiments/<id>/applio) y nunca dentro del código.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app.config import REPO_ROOT

APPLIO_VERSION = "3.7.2"
APPLIO_COMMIT = "445b0f628ad2481415871325b7012d01cc9b52bc"
# Nombre fijo del "modelo" dentro de cada experimento: el aislamiento lo da la carpeta.
APPLIO_MODEL_NAME = "model"
_TQDM_SPLIT = re.compile(r"[\r\n]+")


class ApplioNotInstalled(RuntimeError):
    """Falta Applio o su venv; el mensaje indica cómo instalarlo."""


@dataclass(frozen=True)
class ApplioRuntime:
    python: Path
    runtime_dir: Path

    @property
    def core(self) -> Path:
        return self.runtime_dir / "core.py"


def locate_applio() -> ApplioRuntime:
    """Ubicación de Applio. VOICELAB_APPLIO_DIR y VOICELAB_APPLIO_PYTHON permiten moverlo (y las pruebas)."""
    base = Path(os.getenv("VOICELAB_APPLIO_DIR") or REPO_ROOT / "engines" / "applio")
    default_python = base / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    python = Path(os.getenv("VOICELAB_APPLIO_PYTHON") or default_python)
    runtime = ApplioRuntime(python=python, runtime_dir=base / "runtime")
    if not runtime.python.is_file() or not runtime.core.is_file():
        raise ApplioNotInstalled(
            "Applio no está instalado. Ejecuta scripts/setup_applio.ps1 -Prerequisites desde la raíz del proyecto."
        )
    return runtime


class ApplioCancelled(Exception):
    pass


def run_core(
    runtime: ApplioRuntime,
    arguments: list[str],
    logs_dir: Path,
    *,
    on_line: Callable[[str], None],
    should_cancel: Callable[[], bool],
    poll_s: float = 0.2,
) -> int:
    """Ejecuta `python core.py <arguments>` y devuelve el código de salida.

    Cada línea de salida (incluidas las de tqdm, separadas por \\r) se pasa a `on_line`.
    Si `should_cancel()` devuelve True se termina el proceso y se lanza ApplioCancelled;
    los nietos que lance Applio los termina el Job Object del trabajo al cerrarse.
    """
    if not all(isinstance(arg, str) for arg in arguments):
        raise TypeError("Los argumentos de Applio deben ser texto")
    env = {
        **os.environ,
        "APPLIO_LOGS_DIR": str(logs_dir),
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUNBUFFERED": "1",
    }
    # No heredar el entorno Python del servicio (otro venv, otra versión).
    for key in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"):
        env.pop(key, None)
    creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    process = subprocess.Popen(
        [str(runtime.python), str(runtime.core), *arguments],
        cwd=runtime.runtime_dir,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=creationflags,
    )

    def pump() -> None:
        assert process.stdout is not None
        pending = ""
        while chunk := process.stdout.read1(4096):
            pending += chunk.decode("utf-8", errors="replace")
            *lines, pending = _TQDM_SPLIT.split(pending)
            for line in lines:
                if line.strip():
                    on_line(line.rstrip())
        if pending.strip():
            on_line(pending.rstrip())

    reader = threading.Thread(target=pump, daemon=True)
    reader.start()
    try:
        while process.poll() is None:
            if should_cancel():
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                raise ApplioCancelled()
            time.sleep(poll_s)
    finally:
        reader.join(timeout=5)
    return process.returncode
