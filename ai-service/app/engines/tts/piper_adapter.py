"""TextToSpeechEngine con Piper 1.8.0 (`python -m piper`, paquete piper-tts, GPL-3.0).

- Piper vive en su propio venv (engines/piper/.venv) y las voces en engines/piper/runtime/voices.
- Se llama como subproceso con lista de argumentos. Solo se usan opciones de su `--help` real
  (docs/ENGINE_DECISION.md): Piper lee como TEXTO cualquier argumento que no reconoce, así que
  el texto nunca va en la línea de órdenes sino en un archivo UTF-8 (`-i`).
- Antes de cada síntesis se comprueba el SHA-256 de la voz contra engines/piper/voices.json.
- Se ejecuta en CPU (onnxruntime CPU, sin `--cuda`).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.config import REPO_ROOT
from app.engines.tts import (
    CancelCheck,
    LineCallback,
    TextToSpeechEngine,
    TtsCancelled,
    TtsFailed,
    TtsResult,
    TtsSettings,
    TtsVoice,
)
from app.storage import sha256_of

PIPER_VERSION = "1.8.0"
# Rangos que elige Voice Lab (el --help de Piper no los limita).
LENGTH_SCALE_RANGE = (0.5, 2.0)
SENTENCE_SILENCE_RANGE = (0.0, 2.0)
MAX_TEXT_CHARS = 5000
_SPACES = re.compile(r"\s+")


class PiperNotInstalled(RuntimeError):
    """Falta Piper, su venv o el catálogo de voces; el mensaje indica cómo instalarlo."""


@dataclass(frozen=True)
class PiperRuntime:
    python: Path
    base_dir: Path

    @property
    def voices_dir(self) -> Path:
        return self.base_dir / "runtime" / "voices"

    @property
    def catalog_path(self) -> Path:
        return self.base_dir / "voices.json"


def locate_piper() -> PiperRuntime:
    """Ubicación de Piper. VOICELAB_PIPER_DIR y VOICELAB_PIPER_PYTHON permiten moverlo (y las pruebas)."""
    base = Path(os.getenv("VOICELAB_PIPER_DIR") or REPO_ROOT / "engines" / "piper")
    default_python = base / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    runtime = PiperRuntime(python=Path(os.getenv("VOICELAB_PIPER_PYTHON") or default_python), base_dir=base)
    if not runtime.python.is_file() or not runtime.catalog_path.is_file():
        raise PiperNotInstalled("Piper no está instalado. Ejecuta scripts/setup_piper.ps1 desde la raíz del proyecto.")
    return runtime


def normalize_text(text: str) -> str:
    """Una sola línea: Piper sintetiza línea a línea y solo pone la pausa entre frases de una línea."""
    return _SPACES.sub(" ", text).strip()


class PiperTtsEngine(TextToSpeechEngine):
    name = "piper"
    version = PIPER_VERSION

    def __init__(self, runtime: PiperRuntime) -> None:
        self.runtime = runtime

    def _catalog(self) -> list[dict[str, Any]]:
        try:
            data = json.loads(self.runtime.catalog_path.read_text(encoding="utf-8"))
            return list(data["voices"])
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise PiperNotInstalled(f"El catálogo de voces de Piper está dañado: {exc}") from None

    def _files(self, entry: dict[str, Any]) -> tuple[Path, Path]:
        model = self.runtime.voices_dir / Path(entry["files"]["model"]["path"]).name
        config = self.runtime.voices_dir / Path(entry["files"]["config"]["path"]).name
        return model, config

    def _voice(self, entry: dict[str, Any]) -> TtsVoice:
        model, config = self._files(entry)
        installed = model.is_file() and config.is_file()
        quality = sample_rate = None
        speakers = 1
        problem = None if installed else "Voz no descargada: ejecuta scripts/setup_piper.ps1."
        if installed:
            try:
                info = json.loads(config.read_text(encoding="utf-8"))
                quality = info.get("audio", {}).get("quality")
                sample_rate = info.get("audio", {}).get("sample_rate")
                speakers = int(info.get("num_speakers") or 1)
            except (OSError, ValueError, TypeError):
                installed, problem = False, "La configuración de la voz está dañada."
        return TtsVoice(
            id=str(entry["id"]),
            label=str(entry.get("label") or entry["id"]),
            language=str(entry.get("language") or ""),
            license=str(entry.get("license") or "desconocida"),
            quality=quality,
            sample_rate=sample_rate,
            speakers=speakers,
            installed=installed,
            problem=problem,
        )

    def list_voices(self) -> list[TtsVoice]:
        return [self._voice(entry) for entry in self._catalog()]

    def check_voice(self, voice_id: str) -> tuple[Path, Path, TtsVoice]:
        """Archivos de la voz si está instalada y sin cambios (SHA-256); TtsFailed si no."""
        entry = next((item for item in self._catalog() if item.get("id") == voice_id), None)
        if entry is None:
            raise TtsFailed("unknown_voice", f"La voz «{voice_id}» no está en el catálogo.")
        voice = self._voice(entry)
        if not voice.installed:
            raise TtsFailed("voice_missing", voice.problem or "La voz no está instalada.")
        model, config = self._files(entry)
        for path, key in ((model, "model"), (config, "config")):
            if sha256_of(path) != str(entry["files"][key]["sha256"]).lower():
                raise TtsFailed("voice_changed", f"{path.name} no coincide con el SHA-256 publicado. Reinstala con scripts/setup_piper.ps1.")
        return model, config, voice

    def synthesize_text(
        self,
        text: str,
        voice: str,
        settings: TtsSettings,
        output_wav: Path,
        *,
        on_line: LineCallback,
        should_cancel: CancelCheck,
    ) -> TtsResult:
        line = normalize_text(text)
        if not line:
            raise TtsFailed("empty_text", "El texto está vacío.")
        if len(line) > MAX_TEXT_CHARS:
            raise TtsFailed("text_too_long", f"El texto supera {MAX_TEXT_CHARS} caracteres.")
        model, config, info = self.check_voice(voice)
        if not 0 <= settings.speaker < info.speakers:
            raise TtsFailed("invalid_speaker", f"La voz solo tiene {info.speakers} hablante(s).")
        low, high = LENGTH_SCALE_RANGE
        if settings.length_scale is not None and not low <= settings.length_scale <= high:
            raise TtsFailed("invalid_settings", f"La velocidad (length_scale) debe estar entre {low} y {high}.")
        low, high = SENTENCE_SILENCE_RANGE
        if not low <= settings.sentence_silence <= high:
            raise TtsFailed("invalid_settings", f"La pausa entre frases debe estar entre {low} y {high} s.")

        text_file = output_wav.with_suffix(".txt")
        text_file.write_text(line + "\n", encoding="utf-8")
        arguments = [
            "-m", str(model),
            "-c", str(config),
            "-i", str(text_file),
            "-f", str(output_wav),
            "-s", str(settings.speaker),
            "--sentence-silence", f"{settings.sentence_silence:g}",
        ]  # fmt: skip
        if settings.length_scale is not None:
            arguments += ["--length-scale", f"{settings.length_scale:g}"]
        started = time.monotonic()
        try:
            code = self._run(arguments, on_line=on_line, should_cancel=should_cancel)
        finally:
            text_file.unlink(missing_ok=True)
        if code != 0:
            output_wav.unlink(missing_ok=True)
            raise TtsFailed("engine_failed", f"Piper terminó con el código {code}; revisa el log del trabajo.")
        if not output_wav.is_file() or output_wav.stat().st_size <= 44:
            output_wav.unlink(missing_ok=True)
            raise TtsFailed("no_output", "Piper no generó audio (¿el texto solo tiene signos?).")
        return TtsResult(output_path=output_wav, device="cpu", engine_seconds=round(time.monotonic() - started, 2))

    def _run(self, arguments: list[str], *, on_line: LineCallback, should_cancel: CancelCheck) -> int:
        if not all(isinstance(arg, str) for arg in arguments):
            raise TypeError("Los argumentos de Piper deben ser texto")
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
        for key in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"):
            env.pop(key, None)
        process = subprocess.Popen(
            [str(self.runtime.python), "-m", "piper", *arguments],
            cwd=self.runtime.base_dir,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )

        def pump() -> None:
            assert process.stdout is not None
            for raw in process.stdout:
                text = raw.decode("utf-8", errors="replace").rstrip()
                if text:
                    on_line(text)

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
                    raise TtsCancelled()
                time.sleep(0.1)
        finally:
            reader.join(timeout=5)
        return process.returncode
