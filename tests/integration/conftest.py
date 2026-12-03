"""Paso 17: arranca el servicio de verdad (uvicorn en 127.0.0.1, como lo hace Electron).

Cada prueba usa una carpeta de datos temporal; nunca la de la usuaria. Applio va simulado
(rápido) salvo con VOICELAB_E2E_REAL=1, que usa el Applio instalado (lento: entrena en CPU).
"""

from __future__ import annotations

import ast
import ctypes
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

REPO = Path(__file__).resolve().parents[2]
SERVICE_DIR = REPO / "ai-service"
FINAL = {"succeeded", "failed", "cancelled"}
REAL_APPLIO = os.getenv("VOICELAB_E2E_REAL") == "1"
FFMPEG = shutil.which("ffmpeg")


def fake_core_source() -> str:
    """El Applio simulado de las pruebas unitarias (FAKE_CORE en ai-service/tests/test_prepare.py)."""
    tree = ast.parse((SERVICE_DIR / "tests" / "test_prepare.py").read_text("utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "FAKE_CORE" for t in node.targets):
            call = node.value
            assert isinstance(call, ast.Call) and isinstance(call.args[0], ast.Constant)
            import textwrap

            return textwrap.dedent(call.args[0].value)
    raise AssertionError("No se encontró FAKE_CORE")


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def process_alive(pid: int) -> bool:
    """Windows: OpenProcess + GetExitCodeProcess (os.kill con señal 0 TERMINA el proceso en Windows)."""
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        return code.value == 259  # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def wait_dead(pids: list[int], timeout: float = 15) -> list[int]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        alive = [pid for pid in pids if process_alive(pid)]
        if not alive:
            return []
        time.sleep(0.2)
    return [pid for pid in pids if process_alive(pid)]


class Service:
    """Servicio Python real. `start()`, `close()` (como cerrar la app) y `kill()` (matarlo a mano)."""

    def __init__(self, data_dir: Path, applio_env: dict[str, str]) -> None:
        self.data_dir = data_dir
        self.applio_env = applio_env
        self.process: subprocess.Popen | None = None
        self.client: httpx.Client | None = None
        self.pid: int | None = None  # PID real (el python.exe del venv es un lanzador)

    def start(self, **extra_env: str) -> httpx.Client:
        port, token = free_port(), secrets.token_hex(16)
        env = {
            **os.environ,
            **self.applio_env,
            **extra_env,
            "VOICELAB_DATA_DIR": str(self.data_dir),
            "VOICELAB_SESSION_TOKEN": token,
            "VOICELAB_HOST": "127.0.0.1",
            "VOICELAB_PORT": str(port),
            "PYTHONPATH": str(SERVICE_DIR),
        }
        python = SERVICE_DIR / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        self.process = subprocess.Popen(
            [str(python), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=SERVICE_DIR,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        base = f"http://127.0.0.1:{port}"
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                health = httpx.get(f"{base}/health", timeout=1).json()
                self.pid = int(health["pid"])
                break
            except (httpx.HTTPError, ValueError, KeyError):
                assert self.process.poll() is None, "El servicio no arrancó"
                time.sleep(0.3)
        else:
            raise AssertionError("El servicio no respondió en 30 s")
        self.client = httpx.Client(base_url=base, headers={"X-VoiceLab-Token": token}, timeout=30)
        return self.client

    def _stop(self, tree: bool) -> None:
        assert self.process is not None and self.pid is not None
        if self.client:
            self.client.close()
        if sys.platform == "win32":
            # tree=True: como Electron al cerrar (lanzador + servicio). tree=False: solo el
            # proceso real del servicio, sin avisar a sus hijos (los debe matar el Job Object).
            target = self.process.pid if tree else self.pid
            subprocess.run(
                ["taskkill", "/F", *(["/T"] if tree else []), "/PID", str(target)],
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        else:
            self.process.kill()
        self.process.wait(timeout=15)
        assert wait_dead([self.pid]) == [], "El servicio sigue vivo"

    def close(self) -> None:
        self._stop(tree=True)

    def kill(self) -> None:
        self._stop(tree=False)


@pytest.fixture
def service(tmp_path):
    if not FFMPEG or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg no instalado")
    applio_env: dict[str, str] = {}
    if not REAL_APPLIO:
        base = tmp_path / "applio"
        (base / "runtime").mkdir(parents=True)
        (base / "runtime" / "core.py").write_text(fake_core_source(), encoding="utf-8")
        applio_env = {"VOICELAB_APPLIO_DIR": str(base), "VOICELAB_APPLIO_PYTHON": sys.executable}
    svc = Service(tmp_path / "datos", applio_env)
    yield svc
    if svc.process is not None and svc.process.poll() is None:
        svc.close()


def make_audio(path: Path, source: str, *args: str) -> Path:
    subprocess.run([FFMPEG, "-v", "error", "-y", "-f", "lavfi", "-i", source, *args, str(path)], check=True)
    return path


def wait_job(client: httpx.Client, job_id: str, predicate=lambda j: j["status"] in FINAL, timeout: float = 300):
    deadline = time.monotonic() + timeout
    job = None
    while time.monotonic() < deadline:
        job = client.get(f"/v1/jobs/{job_id}").json()
        if predicate(job):
            return job
        time.sleep(0.2)
    raise AssertionError(f"Tiempo agotado; último estado: {job}")
